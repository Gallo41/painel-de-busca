/**
 * Helpers modulares do Micro-Bridge WhatsApp (persistência de mensagens para retry,
 * roteamento PN vs @lid e fila serializada por destinatário).
 */

const fs = require("fs");
const path = require("path");

function digitsOnly(val) {
  return String(val || "")
    .split("@")[0]
    .split(":")[0]
    .replace(/\D/g, "");
}

function normalizeLidJid(val) {
  const d = digitsOnly(val);
  return d ? `${d}@lid` : "";
}

function toWhatsappJid(number) {
  let d = digitsOnly(number);
  if (!d) throw new Error(`Numero invalido: ${number}`);
  // Normalização automática do 9º dígito para celulares do Brasil (DDD 11 a 99)
  if (d.startsWith("55") && d.length === 12) {
    const firstNum = d.substring(4, 5);
    if (["6", "7", "8", "9"].includes(firstNum)) {
      d = d.substring(0, 4) + "9" + d.substring(4);
    }
  } else if (!d.startsWith("55") && d.length === 10) {
    const firstNum = d.substring(2, 3);
    if (["6", "7", "8", "9"].includes(firstNum)) {
      d = "55" + d.substring(0, 2) + "9" + d.substring(2);
    } else {
      d = "55" + d;
    }
  } else if (!d.startsWith("55") && d.length === 11) {
    d = "55" + d;
  }
  return `${d}@s.whatsapp.net`;
}

function phonesMatchSimple(a, b) {
  const da = digitsOnly(a);
  const db = digitsOnly(b);
  if (!da || !db) return false;
  if (da === db) return true;
  if (da.length >= 10 && db.length >= 10) {
    return da.slice(-8) === db.slice(-8) && da.slice(0, 4) === db.slice(0, 4);
  }
  return false;
}

/**
 * Resolve o JID de envio mais seguro no Baileys 6.7.24 para evitar mismatch/estagnação E2EE:
 * - Self-chat (`connectedPhone`) sempre usa `@s.whatsapp.net`.
 * - Contatos com telefone conhecido SEMPRE priorizam `${pn}@s.whatsapp.net` (`pn_primary` / `default_pn`),
 *   porque enviar 1:1 direto para `@lid` no Baileys 6.7.24 causa bloqueio de entrega (1 check) e
 *   desync de `deviceSentMessage` em aparelhos vinculados (ex: "Aguardando mensagem").
 * - Se o destinatário vier explicitamente em `@lid`, converte para PN se houver mapeamento conhecido,
 *   mantendo `@lid` apenas como último recurso quando não há telefone mapeado (`raw_lid_only`).
 */
function resolveSendTargetJid({
  number,
  connectedPhone,
  activeInboundLidByPhone,
  lidToPhoneMap,
}) {
  const raw = String(number || "").trim();
  const isRawLid = raw.endsWith("@lid");
  if (isRawLid) {
    const normLid = normalizeLidJid(raw);
    const mappedPhone =
      (lidToPhoneMap && (lidToPhoneMap.get(normLid) || lidToPhoneMap.get(raw))) || "";
    if (mappedPhone) {
      const pnJid = toWhatsappJid(mappedPhone);
      const pnDigits = digitsOnly(pnJid);
      const isSelf = connectedPhone && phonesMatchSimple(pnDigits, connectedPhone);
      return {
        targetJid: pnJid,
        pnDigits,
        reason: isSelf ? "self_chat_pn" : "lid_mapped_to_pn",
        fallbackLidJid: normLid,
      };
    }
    return {
      targetJid: normLid,
      pnDigits: "",
      reason: "raw_lid_only",
      fallbackLidJid: null,
    };
  }

  const pnJid = toWhatsappJid(number);
  const pnDigits = digitsOnly(pnJid);
  if (connectedPhone && phonesMatchSimple(pnDigits, connectedPhone)) {
    return {
      targetJid: pnJid,
      pnDigits,
      reason: "self_chat_pn",
      fallbackLidJid: null,
    };
  }
  const activeLid =
    activeInboundLidByPhone && activeInboundLidByPhone.has(pnDigits)
      ? activeInboundLidByPhone.get(pnDigits)
      : null;
  const validLid = activeLid && activeLid.endsWith("@lid") ? activeLid : null;
  return {
    targetJid: pnJid,
    pnDigits,
    reason: validLid ? "pn_primary" : "default_pn",
    fallbackLidJid: validLid,
  };
}

/**
 * Armazenamento persistente de mensagens para responder `<receipt type="retry">`
 * mesmo após reinícios/reconexões do bridge. Nunca retorna `{}` vazio.
 */
class PersistentMessageStore {
  constructor(filePath, { maxEntries = 1500, bufferJson = null } = {}) {
    this.filePath = filePath;
    this.maxEntries = maxEntries;
    this.bufferJson = bufferJson;
    this.map = new Map();
    this._saveTimer = null;
    this.load();
  }

  _serialize(obj) {
    if (this.bufferJson && this.bufferJson.replacer) {
      return JSON.stringify(obj, this.bufferJson.replacer);
    }
    return JSON.stringify(obj);
  }

  _deserialize(raw) {
    if (this.bufferJson && this.bufferJson.reviver) {
      return JSON.parse(raw, this.bufferJson.reviver);
    }
    return JSON.parse(raw);
  }

  load() {
    try {
      if (!this.filePath || !fs.existsSync(this.filePath)) return;
      const raw = fs.readFileSync(this.filePath, "utf8");
      const parsed = this._deserialize(raw);
      if (Array.isArray(parsed)) {
        for (const entry of parsed.slice(-this.maxEntries)) {
          if (
            Array.isArray(entry) &&
            entry[0] &&
            entry[1] &&
            typeof entry[1] === "object" &&
            Object.keys(entry[1]).length > 0
          ) {
            this.map.set(String(entry[0]), entry[1]);
          }
        }
      }
    } catch (_) {}
  }

  saveNow() {
    if (!this.filePath) return;
    try {
      fs.mkdirSync(path.dirname(this.filePath), { recursive: true });
      const entries = Array.from(this.map.entries()).slice(-this.maxEntries);
      const tmpPath = `${this.filePath}.tmp`;
      fs.writeFileSync(tmpPath, this._serialize(entries), "utf8");
      fs.renameSync(tmpPath, this.filePath);
    } catch (_) {}
  }

  scheduleSave(delayMs = 250) {
    if (!this.filePath) return;
    if (this._saveTimer) return;
    this._saveTimer = setTimeout(() => {
      this._saveTimer = null;
      this.saveNow();
    }, delayMs);
    if (this._saveTimer.unref) this._saveTimer.unref();
  }

  set(msgId, messageObj, { flush = false } = {}) {
    if (
      !msgId ||
      !messageObj ||
      typeof messageObj !== "object" ||
      Object.keys(messageObj).length === 0
    ) {
      return false;
    }
    this.map.set(String(msgId), messageObj);
    while (this.map.size > this.maxEntries) {
      const oldest = this.map.keys().next().value;
      this.map.delete(oldest);
    }
    if (flush) {
      if (this._saveTimer) {
        clearTimeout(this._saveTimer);
        this._saveTimer = null;
      }
      this.saveNow();
    } else {
      this.scheduleSave();
    }
    return true;
  }

  get(msgId) {
    if (!msgId) return undefined;
    const msg = this.map.get(String(msgId));
    if (!msg || typeof msg !== "object" || Object.keys(msg).length === 0) {
      return undefined;
    }
    return msg;
  }

  get size() {
    return this.map.size;
  }
}

/**
 * Serializa envios por destinatário para evitar corrida no Signal ratchet
 * quando múltiplas mensagens (ex: alerta ao chefe logo após resposta ao cliente)
 * são disparadas com milissegundos de diferença.
 */
class KeyedSendQueue {
  constructor() {
    this.tails = new Map();
  }

  enqueue(key, fn) {
    const normKey = String(key || "default");
    const prev = this.tails.get(normKey) || Promise.resolve();
    const run = prev.catch(() => {}).then(() => fn());
    const wrapped = run.finally(() => {
      if (this.tails.get(normKey) === wrapped) {
        this.tails.delete(normKey);
      }
    });
    this.tails.set(normKey, wrapped);
    return run;
  }
}

module.exports = {
  digitsOnly,
  normalizeLidJid,
  toWhatsappJid,
  phonesMatchSimple,
  resolveSendTargetJid,
  PersistentMessageStore,
  KeyedSendQueue,
};
