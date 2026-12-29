/**
 * Micro-Bridge WhatsApp QR Code (Baileys) -> Painel de Busca FastAPI
 *
 * Implementa o mesmo contrato HTTP da skill `agente-barbearia` (UAZAPI):
 * - GET  /status            -> { connected, status, phone, qr_data_url }
 * - POST /send/text         -> { number, text, linkPreview }
 * - POST /message/markread  -> { id: string[] }
 * - POST /message/presence  -> { number, presence: 'composing' | 'paused' }
 * - POST /sessions/reset    -> { number } (força renegociação limpa de sessão E2EE)
 *
 * E encaminha todas as mensagens recebidas/enviadas para:
 *   POST http://127.0.0.1:8090/api/agent/webhook
 * preservando `fromMe`, `wasSentByApi`, `chatid` (nunca @lid) e `messageid`.
 */

const { ensureBaileysPatched } = require("./scripts/patch-baileys");
try {
  const patchResults = ensureBaileysPatched();
  for (const r of patchResults) {
    if (r.status === "patched") {
      console.log(`[bridge] Patch Baileys aplicado automaticamente: ${r.filePath}`);
    }
  }
} catch (err) {
  console.warn("[bridge] Aviso ao aplicar patch preventivo do Baileys:", err.message || err);
}

const express = require("express");
const fs = require("fs");
const path = require("path");
const pino = require("pino");
const QRCode = require("qrcode");
const qrcodeTerminal = require("qrcode-terminal");
const NodeCachePkg = require("@cacheable/node-cache");
const NodeCache = NodeCachePkg.default || NodeCachePkg.NodeCache || NodeCachePkg;
const {
  default: makeWASocket,
  useMultiFileAuthState,
  makeCacheableSignalKeyStore,
  DisconnectReason,
  fetchLatestBaileysVersion,
  extractMessageContent,
  normalizeMessageContent,
  jidNormalizedUser,
  generateMessageIDV2,
  BufferJSON,
} = require("@whiskeysockets/baileys");

const {
  digitsOnly,
  normalizeLidJid,
  toWhatsappJid,
  phonesMatchSimple,
  resolveSendTargetJid,
  PersistentMessageStore,
  KeyedSendQueue,
} = require("./lib/bridge_helpers");

const PORT = Number(process.env.BRIDGE_PORT || 3100);
const FASTAPI_WEBHOOK_URL =
  process.env.FASTAPI_WEBHOOK_URL || "http://127.0.0.1:8090/api/agent/webhook";
const AUTH_DIR = path.join(__dirname, "auth_info");
const LID_MAP_FILE = path.join(AUTH_DIR, "lid_map.json");
const INBOUND_LID_CHATS_FILE = path.join(AUTH_DIR, "inbound_lid_chats.json");
const PROCESSED_IDS_FILE = path.join(AUTH_DIR, "processed_ids.json");
const SENT_MESSAGES_FILE = path.join(AUTH_DIR, "sent_messages.json");

// Caches persistentes entre reconexões para evitar perda de contadores de retry/dispositivos
const msgRetryCounterCache = new NodeCache({ stdTTL: 3600, useClones: false });
const userDevicesCache = new NodeCache({ stdTTL: 300, useClones: false });
const placeholderResendCache = new NodeCache({ stdTTL: 3600, useClones: false });
const signalKeyCache = new NodeCache({ stdTTL: 300, useClones: false, deleteOnExpire: true });

const DEBUG_BRIDGE_RETRY = process.env.DEBUG_BRIDGE_RETRY === "1";
const DEBUG_BRIDGE_SIGNAL = process.env.DEBUG_BRIDGE_SIGNAL === "1";

function createBaileysLogger() {
  let lastNoSessionLogMs = 0;
  const formatLine = (lvl, obj, msg) => {
    const text = typeof obj === "string" ? obj : String(msg || "");
    const meta = typeof obj === "object" && obj !== null ? obj : {};
    if (lvl === "debug" || lvl === "trace") {
      if (
        DEBUG_BRIDGE_RETRY &&
        (text.includes("retry") || text.includes("placeholder") || text.includes("not available"))
      ) {
        const jid = meta?.key?.remoteJid || meta?.jid || meta?.participant || "";
        const id = meta?.key?.id || meta?.id || "";
        console.log(`[bridge:retry] ${text} jid=${jid} id=${id}`);
      }
      return;
    }
    if (lvl === "info") {
      if (
        (text.includes("will not send message again") && (!meta?.key?.fromMe || DEBUG_BRIDGE_RETRY)) ||
        (DEBUG_BRIDGE_RETRY && text.includes("sent retry receipt"))
      ) {
        console.warn(`[bridge:retry] ${text} ${JSON.stringify(meta?.key || meta?.msgAttrs || {})}`);
      }
      return;
    }
    if (text.includes("failed to decrypt message")) {
      const errMsg = meta?.err?.message || "";
      const isFromMeSync = Boolean(meta?.key?.fromMe);
      if (isFromMeSync && errMsg.includes("No matching sessions found")) {
        const now = Date.now();
        if (now - lastNoSessionLogMs > 5000) {
          lastNoSessionLogMs = now;
          console.warn(`[bridge:signal] Sync antigo fromMe sem sessao local (ignorado automaticamente)`);
        }
        return;
      }
      console.warn(
        `[bridge:signal] ${text} jid=${meta?.key?.remoteJid || ""} id=${meta?.key?.id || ""} err=${errMsg}`
      );
      return;
    }
    console.warn(`[bridge:baileys:${lvl}] ${text} ${meta?.err?.message || ""}`.trim());
  };

  const makeChild = () => ({
    level: "debug",
    trace: () => {},
    debug: (obj, msg) => formatLine("debug", obj, msg),
    info: (obj, msg) => formatLine("info", obj, msg),
    warn: (obj, msg) => formatLine("warn", obj, msg),
    error: (obj, msg) => formatLine("error", obj, msg),
    fatal: (obj, msg) => formatLine("fatal", obj, msg),
    child: () => makeChild(),
  });
  return makeChild();
}

const baileysLogger = createBaileysLogger();

// Converte erros brutos e dumps de sessão do libsignal em alertas curtos
let lastSignalLogMs = 0;
function shouldSuppressSignalNoise(firstArg) {
  if (DEBUG_BRIDGE_SIGNAL) return false;
  const msg = String(firstArg || "");
  return (
    msg.includes("Removing old closed session:") ||
    msg.includes("Closing session:") ||
    msg.includes("Opening session:") ||
    msg.includes("Decrypted message with closed session")
  );
}

const origConsoleInfo = console.info;
console.info = function (...args) {
  if (shouldSuppressSignalNoise(args[0])) return;
  origConsoleInfo.apply(console, args);
};

const origConsoleWarn = console.warn;
console.warn = function (...args) {
  if (shouldSuppressSignalNoise(args[0])) return;
  origConsoleWarn.apply(console, args);
};

const origConsoleError = console.error;
console.error = function (...args) {
  const msg = String(args[0] || "");
  if (
    msg.includes("Failed to decrypt message with any known session") ||
    msg.includes("Bad MAC") ||
    msg.includes("Session error:")
  ) {
    const now = Date.now();
    if (now - lastSignalLogMs > 2000) {
      lastSignalLogMs = now;
      console.warn(`[bridge:signal] Aviso E2EE/libsignal (${msg.split("\n")[0].slice(0, 120)})`);
    }
    return;
  }
  origConsoleError.apply(console, args);
};

const app = express();
app.use(express.json({ limit: "2mb" }));

let sock = null;
let connectionStatus = "initializing";
let qrDataUrl = null;
let connectedPhone = null;
let connectedLid = null;
let reconnectTimer = null;

function scheduleReconnect(delayMs) {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    startWhatsApp().catch((e) => console.error("[bridge] Erro ao reconectar Baileys:", e));
  }, delayMs);
}

// Guarda IDs e assinaturas curtas enviados via API (/send/text) antes mesmo de sendMessage resolver
const sentByApiIds = new Set();
const recentApiSignatures = new Map(); // sig -> expiresAtMs
const lidToPhoneMap = new Map(); // normalizedLid (e.g. 1667...@lid) -> phone digits (5519...)
const phoneToLidMap = new Map(); // phone digits -> normalizedLid
const activeInboundLidByPhone = new Map(); // phone digits -> normalizedLid de chats que falam via @lid
const processedMsgIds = new Set(); // evita replay de mensagens antigas após reconexão (code=408)
const sendQueue = new KeyedSendQueue();

const messageStore = new PersistentMessageStore(SENT_MESSAGES_FILE, {
  maxEntries: 1500,
  bufferJson: BufferJSON,
});

function loadProcessedIds() {
  try {
    if (!fs.existsSync(PROCESSED_IDS_FILE)) return;
    const raw = JSON.parse(fs.readFileSync(PROCESSED_IDS_FILE, "utf8"));
    if (Array.isArray(raw)) {
      for (const id of raw.slice(-800)) {
        if (id) processedMsgIds.add(String(id));
      }
    }
  } catch (_) {}
}

function recordProcessedId(msgId) {
  if (!msgId) return;
  processedMsgIds.add(msgId);
  while (processedMsgIds.size > 1000) {
    const first = processedMsgIds.values().next().value;
    processedMsgIds.delete(first);
  }
  try {
    fs.mkdirSync(AUTH_DIR, { recursive: true });
    fs.writeFileSync(
      PROCESSED_IDS_FILE,
      JSON.stringify(Array.from(processedMsgIds).slice(-800)),
      "utf8"
    );
  } catch (_) {}
}

loadProcessedIds();

function loadLidMappings() {
  try {
    if (!fs.existsSync(LID_MAP_FILE)) return;
    const raw = JSON.parse(fs.readFileSync(LID_MAP_FILE, "utf8"));
    if (raw && typeof raw === "object") {
      for (const [lid, phone] of Object.entries(raw)) {
        const normLid = normalizeLidJid(lid);
        const normPhone = digitsOnly(phone);
        if (normLid && normPhone) {
          lidToPhoneMap.set(normLid, normPhone);
          phoneToLidMap.set(normPhone, normLid);
        }
      }
    }
  } catch (_) {}
}

function saveLidMappings() {
  try {
    fs.mkdirSync(AUTH_DIR, { recursive: true });
    const obj = {};
    for (const [lid, phone] of lidToPhoneMap.entries()) {
      obj[lid] = phone;
    }
    fs.writeFileSync(LID_MAP_FILE, JSON.stringify(obj, null, 2), "utf8");
  } catch (_) {}
}

function recordLidMapping(lidVal, phoneVal) {
  if (!lidVal || !phoneVal) return false;
  if (!String(lidVal).includes("@lid")) return false;
  const normLid = normalizeLidJid(lidVal);
  const phoneDigits = digitsOnly(phoneVal);
  if (!normLid || !phoneDigits || phoneDigits.length < 10) return false;
  const prev = lidToPhoneMap.get(normLid);
  lidToPhoneMap.set(normLid, phoneDigits);
  phoneToLidMap.set(phoneDigits, normLid);
  if (prev !== phoneDigits) {
    saveLidMappings();
    console.log(`[bridge] Mapeado LID ${normLid} <-> Telefone ${phoneDigits}`);
  }
  return true;
}

function loadInboundLidChats() {
  try {
    if (fs.existsSync(INBOUND_LID_CHATS_FILE)) {
      const raw = JSON.parse(fs.readFileSync(INBOUND_LID_CHATS_FILE, "utf8"));
      if (raw && typeof raw === "object") {
        for (const [phone, lid] of Object.entries(raw)) {
          const pDigits = digitsOnly(phone);
          const normLid = normalizeLidJid(lid);
          if (pDigits && normLid) {
            activeInboundLidByPhone.set(pDigits, normLid);
          }
        }
      }
    }
  } catch (_) {}

  // Também reconhece chats existentes que já possuem sessão Signal ativa em @lid no disco
  try {
    for (const [normLid, phoneDigits] of lidToPhoneMap.entries()) {
      if (activeInboundLidByPhone.has(phoneDigits)) continue;
      const lidDigits = digitsOnly(normLid);
      if (lidDigits && fs.existsSync(path.join(AUTH_DIR, `session-${lidDigits}.0.json`))) {
        activeInboundLidByPhone.set(phoneDigits, normLid);
      }
    }
  } catch (_) {}
}

function saveInboundLidChats() {
  try {
    fs.mkdirSync(AUTH_DIR, { recursive: true });
    const obj = {};
    for (const [phone, lid] of activeInboundLidByPhone.entries()) {
      obj[phone] = lid;
    }
    fs.writeFileSync(INBOUND_LID_CHATS_FILE, JSON.stringify(obj, null, 2), "utf8");
  } catch (_) {}
}

function recordActiveInboundLid(phoneDigits, lidVal) {
  const p = digitsOnly(phoneDigits);
  const normLid = normalizeLidJid(lidVal);
  if (!p || !normLid) return;
  if (connectedPhone && phonesMatchSimple(p, connectedPhone)) return;
  if (activeInboundLidByPhone.get(p) !== normLid) {
    activeInboundLidByPhone.set(p, normLid);
    saveInboundLidChats();
  }
}

loadLidMappings();
loadInboundLidChats();

function pruneRecentApiSignatures() {
  const now = Date.now();
  for (const [k, exp] of recentApiSignatures.entries()) {
    if (exp <= now) recentApiSignatures.delete(k);
  }
}

function markRecentApiSend(phoneDigits, text) {
  pruneRecentApiSignatures();
  const cleanText = String(text || "").trim();
  if (!cleanText) return;
  const ttl = Date.now() + 30000;
  if (phoneDigits) {
    recentApiSignatures.set(`${phoneDigits}::${cleanText}`, ttl);
  }
  recentApiSignatures.set(`*::${cleanText}`, ttl);
}

function matchesRecentApiSend(chatidOrDigits, text) {
  pruneRecentApiSignatures();
  const cleanText = String(text || "").trim();
  if (!cleanText) return false;
  const digits = digitsOnly(chatidOrDigits);
  const now = Date.now();
  if (digits && (recentApiSignatures.get(`${digits}::${cleanText}`) || 0) > now) {
    return true;
  }
  if ((recentApiSignatures.get(`*::${cleanText}`) || 0) > now) {
    return true;
  }
  return false;
}

function extractMessageText(m) {
  if (!m || !m.message) return "";
  let rawMsg = m.message;
  if (rawMsg.deviceSentMessage && rawMsg.deviceSentMessage.message) {
    rawMsg = rawMsg.deviceSentMessage.message;
  }
  const normalized = normalizeMessageContent(rawMsg) || rawMsg;
  const extracted = extractMessageContent(normalized) || normalized;
  if (
    extracted.protocolMessage ||
    extracted.senderKeyDistributionMessage ||
    extracted.reactionMessage
  ) {
    return "";
  }
  return (
    extracted.conversation ||
    extracted.extendedTextMessage?.text ||
    extracted.imageMessage?.caption ||
    extracted.videoMessage?.caption ||
    extracted.documentMessage?.caption ||
    extracted.buttonsResponseMessage?.selectedDisplayText ||
    extracted.listResponseMessage?.title ||
    ""
  ).trim();
}

async function getMessage(key) {
  const id = key && key.id;
  const found = messageStore.get(id);
  if (id) {
    console.log(
      `[bridge] getMessage(retry) -> ${found ? "HIT" : "MISS"} id=${id} remoteJid=${key?.remoteJid || ""}`
    );
  }
  return found;
}

async function forwardToFastApi(payload) {
  try {
    await fetch(FASTAPI_WEBHOOK_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (err) {
    console.warn("[bridge] Aviso ao notificar FastAPI:", err.message || err);
  }
}

async function startWhatsApp() {
  const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
  const cachedKeys = makeCacheableSignalKeyStore(state.keys, baileysLogger, signalKeyCache);
  let version = [2, 3000, 1015901307];
  try {
    const latest = await fetchLatestBaileysVersion();
    if (latest && latest.version) version = latest.version;
  } catch (_) {}

  sock = makeWASocket({
    version,
    auth: {
      creds: state.creds,
      keys: cachedKeys,
    },
    logger: baileysLogger,
    printQRInTerminal: false,
    browser: ["Painel de Busca", "Chrome", "1.0.0"],
    keepAliveIntervalMs: 20000,
    connectTimeoutMs: 30000,
    retryRequestDelayMs: 250,
    maxMsgRetryCount: 5,
    msgRetryCounterCache,
    userDevicesCache,
    placeholderResendCache,
    fireInitQueries: false,
    emitOwnEvents: false,
    syncFullHistory: false,
    shouldSyncHistoryMessage: () => false,
    shouldIgnoreJid: (jid) =>
      !jid ||
      jid.endsWith("@broadcast") ||
      jid.endsWith("@newsletter") ||
      jid === "status@broadcast",
    getMessage,
  });

  sock.ev.on("creds.update", saveCreds);

  const ingestContacts = (contacts) => {
    for (const c of contacts || []) {
      const id = c && (c.id || c.jid);
      const lid = c && c.lid;
      if (id && lid && String(id).includes("@s.whatsapp.net") && String(lid).includes("@lid")) {
        recordLidMapping(lid, id);
      } else if (id && c && c.phoneNumber && String(id).includes("@lid")) {
        recordLidMapping(id, c.phoneNumber);
      }
    }
  };
  sock.ev.on("contacts.upsert", ingestContacts);
  sock.ev.on("contacts.update", ingestContacts);

  sock.ev.on("messages.update", (updates) => {
    for (const u of updates || []) {
      const params = u?.update?.messageStubParameters;
      if (Array.isArray(params) && params.length > 0) {
        console.warn(
          `[bridge] messages.update aviso id=${u?.key?.id || ""} jid=${u?.key?.remoteJid || ""} status=${u?.update?.status} params=${JSON.stringify(params)}`
        );
      }
    }
  });

  sock.ev.on("connection.update", async (update) => {
    try {
      const { connection, lastDisconnect, qr } = update;
      if (qr) {
        connectionStatus = "qr_ready";
        qrDataUrl = await QRCode.toDataURL(qr);
        console.log("\n[bridge] Escaneie o QR Code abaixo ou direto na tela do Painel de Busca:");
        qrcodeTerminal.generate(qr, { small: true });
      }
      if (connection === "open") {
        if (reconnectTimer) {
          clearTimeout(reconnectTimer);
          reconnectTimer = null;
        }
        connectionStatus = "connected";
        qrDataUrl = null;
        connectedPhone = digitsOnly(sock.user && sock.user.id);
        connectedLid = sock.user && sock.user.lid ? normalizeLidJid(sock.user.lid) : null;
        if (connectedLid && connectedPhone) {
          recordLidMapping(connectedLid, connectedPhone);
          // Self-chat nunca deve ser roteado para LID no envio em Baileys 6.7.24
          if (activeInboundLidByPhone.delete(connectedPhone)) {
            saveInboundLidChats();
          }
        }
        console.log(
          `[bridge] WhatsApp conectado com sucesso: ${connectedPhone}${connectedLid ? ` (LID ${connectedLid})` : ""}`
        );
      } else if (connection === "close") {
        const code =
          lastDisconnect &&
          lastDisconnect.error &&
          lastDisconnect.error.output &&
          lastDisconnect.error.output.statusCode;
        const shouldReconnect = code !== DisconnectReason.loggedOut;
        connectionStatus = shouldReconnect ? "reconnecting" : "logged_out";
        qrDataUrl = null;
        if (code === 515) {
          console.log("[bridge] Sincronização pós-pareamento concluída (code 515), reconectando socket...");
          scheduleReconnect(1500);
        } else {
          console.warn(`[bridge] Conexao encerrada (code=${code}). Reconectar=${shouldReconnect}`);
          if (shouldReconnect) {
            scheduleReconnect(3000);
          }
        }
      }
    } catch (err) {
      console.error("[bridge] Erro em connection.update:", err);
    }
  });

  sock.ev.on("messages.upsert", async ({ messages, type }) => {
    for (const m of messages || []) {
      try {
        const remoteJid = (m.key && m.key.remoteJid) || "";
        if (!remoteJid || remoteJid.endsWith("@g.us") || remoteJid === "status@broadcast") {
          continue;
        }

        const msgId = (m.key && m.key.id) || "";
        const fromMe = Boolean(m.key && m.key.fromMe);
        const text = extractMessageText(m);

        // Armazena mensagens próprias (fromMe) em disco para responder retries (inclusive após restart)
        if (fromMe && msgId && m.message && text) {
          messageStore.set(msgId, m.message, { flush: false });
        }

        if (msgId && processedMsgIds.has(msgId)) {
          continue;
        }

        // Captura mapeamentos LID <-> Telefone presentes nos atributos do envelope Baileys 6.7+
        if (remoteJid.endsWith("@s.whatsapp.net") && m.key && m.key.senderLid) {
          recordLidMapping(m.key.senderLid, remoteJid);
        }

        // Se não há texto real, descarta imediatamente (ignora syncs internos do Baileys, recibos e pacotes vazios)
        if (!text || text.trim().length === 0) {
          if (m.messageStubType === 2 && !fromMe) {
            console.warn(
              `[bridge:signal] Mensagem recebida ainda nao decifrada (CIPHERTEXT) jid=${remoteJid} id=${msgId} params=${JSON.stringify(m.messageStubParameters || [])}`
            );
          }
          continue;
        }

        const rawTs = m.messageTimestamp;
        const msgTs =
          typeof rawTs === "number"
            ? rawTs
            : rawTs && typeof rawTs.toNumber === "function"
            ? rawTs.toNumber()
            : Number(rawTs || 0);
        const ageSec = msgTs > 0 ? Math.floor(Date.now() / 1000) - msgTs : 0;

        // Resolve chatid telefônico real caso venha como @lid
        let effectiveChatid = remoteJid;
        if (remoteJid.endsWith("@lid")) {
          const normLid = normalizeLidJid(remoteJid);
          const destJid = m.message?.deviceSentMessage?.destinationJid || "";
          const altPhone =
            (m.key && m.key.senderPn) ||
            (m.key && m.key.participantPn) ||
            (m.key && m.key.remoteJidAlt) ||
            (m.key && m.key.participant) ||
            (destJid.endsWith("@s.whatsapp.net") ? destJid : "") ||
            "";
          if (altPhone && altPhone.endsWith("@s.whatsapp.net")) {
            const pDigits = digitsOnly(altPhone);
            effectiveChatid = `${pDigits}@s.whatsapp.net`;
            recordLidMapping(normLid, pDigits);
          } else if (lidToPhoneMap.has(normLid)) {
            effectiveChatid = `${lidToPhoneMap.get(normLid)}@s.whatsapp.net`;
          } else if (lidToPhoneMap.has(remoteJid)) {
            effectiveChatid = `${lidToPhoneMap.get(remoteJid)}@s.whatsapp.net`;
          }

          // Registra se esse contato está conversando ativamente via @lid
          const resolvedPhoneDigits = digitsOnly(effectiveChatid);
          if (!fromMe && resolvedPhoneDigits && effectiveChatid.endsWith("@s.whatsapp.net")) {
            recordActiveInboundLid(resolvedPhoneDigits, normLid);
          }
        }

        const wasSentByApi =
          sentByApiIds.has(msgId) ||
          (fromMe && matchesRecentApiSend(effectiveChatid, text));
        if (sentByApiIds.has(msgId)) {
          sentByApiIds.delete(msgId);
        }

        // Bloqueia replay de mensagens antigas / offline após reconexão (ex: code=408)
        if (ageSec > 180) {
          if (msgId) recordProcessedId(msgId);
          console.log(
            `[bridge] Ignorando replay antigo (${ageSec}s, type=${type}): "${text.substring(0, 40)}"`
          );
          continue;
        }
        if (fromMe && !wasSentByApi && (type !== "notify" || ageSec > 45)) {
          if (msgId) recordProcessedId(msgId);
          console.log(
            `[bridge] Ignorando replay fromMe offline/append (type=${type}, age=${ageSec}s): "${text.substring(0, 40)}"`
          );
          continue;
        }

        if (msgId) {
          recordProcessedId(msgId);
        }

        console.log(
          `[bridge] Mensagem recebida [type=${type}, fromMe=${fromMe}, wasSentByApi=${wasSentByApi}]: ` +
            `remoteJid=${remoteJid} -> effectiveChatid=${effectiveChatid} | texto="${text}"`
        );

        await forwardToFastApi({
          EventType: "messages",
          instanceName: "painel-qr-bridge",
          message: {
            fromMe,
            isGroup: false,
            wasSentByApi,
            type: "text",
            text,
            chatid: effectiveChatid,
            rawRemoteJid: remoteJid,
            senderName: m.pushName || "",
            messageid: msgId,
          },
        });
      } catch (msgErr) {
        console.error("[bridge] Erro ao processar mensagem em messages.upsert:", msgErr);
      }
    }
  });
}

async function resolvePhoneLidBestEffort(jid) {
  try {
    const jidDigits = digitsOnly(jid);
    if (!sock || !jidDigits || phoneToLidMap.has(jidDigits)) return;
    const res = await Promise.race([
      sock.onWhatsApp(jid),
      new Promise((resolve) => setTimeout(() => resolve([]), 1200)),
    ]);
    if (Array.isArray(res)) {
      for (const item of res) {
        if (item && item.lid && item.jid) {
          recordLidMapping(item.lid, item.jid);
        }
      }
    }
  } catch (_) {}
}

app.get("/status", (_req, res) => {
  res.json({
    connected: connectionStatus === "connected",
    status: connectionStatus,
    phone: connectedPhone,
    lid: connectedLid,
    lid_mappings_count: lidToPhoneMap.size,
    active_inbound_lids_count: activeInboundLidByPhone.size,
    stored_messages_count: messageStore.size,
    qr_data_url: qrDataUrl,
  });
});

app.get("/lids", (_req, res) => {
  const obj = {};
  for (const [k, v] of lidToPhoneMap.entries()) obj[k] = v;
  const activeObj = {};
  for (const [k, v] of activeInboundLidByPhone.entries()) activeObj[k] = v;
  res.json({
    ok: true,
    count: lidToPhoneMap.size,
    mappings: obj,
    active_inbound_lids: activeObj,
  });
});

app.post("/resolve-lid", async (req, res) => {
  try {
    const { number } = req.body || {};
    if (!number) return res.status(400).json({ error: "number obrigatorio" });
    const jid = toWhatsappJid(number);
    const jidDigits = digitsOnly(jid);
    if (sock && connectionStatus === "connected") {
      await resolvePhoneLidBestEffort(jid);
    }
    return res.json({
      ok: true,
      jid,
      phone: jidDigits,
      lid: phoneToLidMap.get(jidDigits) || null,
      active_inbound_lid: activeInboundLidByPhone.get(jidDigits) || null,
    });
  } catch (err) {
    return res.status(400).json({ error: String(err.message || err) });
  }
});

app.post("/sessions/reset", async (req, res) => {
  try {
    if (!sock || connectionStatus !== "connected") {
      return res.status(503).json({ error: "WhatsApp ainda nao conectado via QR Code" });
    }
    const { number } = req.body || {};
    const targetRaw = String(number || connectedPhone || "").trim();
    if (!targetRaw) {
      return res.status(400).json({ error: "number obrigatorio" });
    }
    const { targetJid, pnDigits } = resolveSendTargetJid({
      number: targetRaw,
      connectedPhone,
      activeInboundLidByPhone,
      lidToPhoneMap,
    });
    if (pnDigits) userDevicesCache.del(pnDigits);
    const mappedLid = pnDigits ? phoneToLidMap.get(pnDigits) : null;
    if (mappedLid) userDevicesCache.del(digitsOnly(mappedLid));
    // Em Baileys 6.7.24, resetamos apenas o JID primário efetivamente usado no envio
    // para evitar buscar o mesmo prekey one-time simultaneamente em PN e LID.
    const jidsToAssert = [targetJid];

    const deviceTargets = [];
    for (const baseJid of jidsToAssert) {
      deviceTargets.push(baseJid);
      try {
        const extra = await sock.getUSyncDevices([baseJid], false, false);
        const server = baseJid.endsWith("@lid") ? "lid" : "s.whatsapp.net";
        const baseUser = digitsOnly(baseJid);
        for (const d of extra || []) {
          if (d && d.user) {
            const devJid = d.device ? `${baseUser}:${d.device}@${server}` : `${baseUser}@${server}`;
            if (!deviceTargets.includes(devJid)) deviceTargets.push(devJid);
          }
        }
      } catch (_) {}
    }

    if (typeof sock.assertSessions === "function") {
      await sock.assertSessions(deviceTargets, true);
    }
    console.log(`[bridge] Sessoes E2EE renovadas para ${pnDigits}: ${deviceTargets.join(", ")}`);
    return res.json({ ok: true, phone: pnDigits, refreshed_jids: deviceTargets });
  } catch (err) {
    console.error("[bridge] Erro ao renovar sessoes E2EE:", err);
    return res.status(500).json({ error: String(err.message || err) });
  }
});

app.post("/send/text", async (req, res) => {
  try {
    if (!sock || connectionStatus !== "connected") {
      return res.status(503).json({ error: "WhatsApp ainda nao conectado via QR Code" });
    }
    const { number, text } = req.body || {};
    const textStr = String(text || "");
    const resolved = resolveSendTargetJid({
      number,
      connectedPhone,
      activeInboundLidByPhone,
      lidToPhoneMap,
    });
    const queueKey = resolved.pnDigits || digitsOnly(resolved.targetJid);

    const result = await sendQueue.enqueue(queueKey, async () => {
      if (resolved.targetJid.endsWith("@s.whatsapp.net")) {
        // Mapeia LID em background sem adicionar delay ao envio
        resolvePhoneLidBestEffort(resolved.targetJid).catch(() => {});
      }

      const { targetJid, pnDigits, reason, fallbackLidJid } = resolved;

      markRecentApiSend(pnDigits || queueKey, textStr);
      const preMsgId = generateMessageIDV2(sock.user && sock.user.id);
      // Registra antes do envio na rede para atender eventuais retries em <1ms sem race
      messageStore.set(preMsgId, { conversation: textStr }, { flush: false });
      sentByApiIds.add(preMsgId);
      setTimeout(() => sentByApiIds.delete(preMsgId), 60000);

      console.log(
        `[bridge] Enviando mensagem para ${targetJid} (tel=${pnDigits || queueKey}, rota=${reason}, id=${preMsgId}): "${textStr.substring(0, 80)}..."`
      );

      let sent = null;
      let usedJid = targetJid;
      try {
        sent = await sock.sendMessage(targetJid, { text: textStr }, { messageId: preMsgId });
      } catch (primaryErr) {
        let effectiveFallback =
          fallbackLidJid ||
          Array.from(lidToPhoneMap.entries()).find(([, p]) => p === pnDigits)?.[0] ||
          null;
        if (!effectiveFallback && targetJid.endsWith("@s.whatsapp.net")) {
          try {
            effectiveFallback = await resolvePhoneLidBestEffort(targetJid);
          } catch (_) {}
          if (!effectiveFallback) {
            effectiveFallback =
              Array.from(lidToPhoneMap.entries()).find(([, p]) => p === pnDigits)?.[0] || null;
          }
        }
        if (effectiveFallback && effectiveFallback !== targetJid) {
          console.warn(
            `[bridge] Falha ao enviar via ${targetJid}, fazendo fallback para ${effectiveFallback}:`,
            primaryErr.message || primaryErr
          );
          usedJid = effectiveFallback;
          sent = await sock.sendMessage(effectiveFallback, { text: textStr }, { messageId: preMsgId });
        } else {
          throw primaryErr;
        }
      }

      const msgId = (sent && sent.key && sent.key.id) || preMsgId;
      const sentRemoteJid = (sent && sent.key && sent.key.remoteJid) || "";
      if (sentRemoteJid && sentRemoteJid.endsWith("@lid") && pnDigits) {
        recordLidMapping(sentRemoteJid, pnDigits);
      }
      if (msgId) {
        const msgPayload =
          sent && sent.message && Object.keys(sent.message).length > 0
            ? sent.message
            : { conversation: textStr };
        messageStore.set(msgId, msgPayload, { flush: true });
        sentByApiIds.add(msgId);
        setTimeout(() => sentByApiIds.delete(msgId), 60000);
      }
      return { msgId, usedJid, reason };
    });

    return res.json({
      ok: true,
      messageid: result.msgId,
      jid: result.usedJid,
      route_reason: result.reason,
    });
  } catch (err) {
    console.error("[bridge] Erro ao enviar mensagem:", err);
    return res.status(500).json({ error: String(err.message || err) });
  }
});

app.post("/message/presence", async (req, res) => {
  try {
    if (sock && connectionStatus === "connected") {
      const { number, presence } = req.body || {};
      const { targetJid } = resolveSendTargetJid({
        number,
        connectedPhone,
        activeInboundLidByPhone,
        lidToPhoneMap,
      });
      await sock.sendPresenceUpdate(presence === "composing" ? "composing" : "paused", targetJid);
    }
  } catch (_) {}
  res.json({ ok: true });
});

app.post("/message/markread", async (_req, res) => {
  res.json({ ok: true });
});

process.on("SIGINT", () => {
  messageStore.saveNow();
  process.exit(0);
});
process.on("SIGTERM", () => {
  messageStore.saveNow();
  process.exit(0);
});
process.on("unhandledRejection", (reason) => {
  console.error("[bridge] Rejeicao assincrona capturada (ponte mantida ativa):", reason);
});
process.on("uncaughtException", (err) => {
  console.error("[bridge] Excecao nao capturada (ponte mantida ativa):", err);
  if (err && err.code === "EADDRINUSE") {
    process.exit(1);
  }
});

const httpServer = app.listen(PORT, () => {
  console.log(`[bridge] Micro-bridge WhatsApp QR Code ouvindo em http://127.0.0.1:${PORT}`);
  startWhatsApp().catch((e) => console.error("[bridge] Erro ao iniciar Baileys:", e));
});
httpServer.on("error", (err) => {
  console.error("[bridge] Erro no servidor HTTP da ponte:", err);
  if (err && err.code === "EADDRINUSE") {
    process.exit(1);
  }
});
