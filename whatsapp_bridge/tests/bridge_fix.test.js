const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const os = require("os");
const path = require("path");

const {
  MARKER,
  ensureBaileysPatched,
  patchMessagesSend,
  patchMessagesRecv,
  patchSessionCipher,
} = require("../scripts/patch-baileys");
const {
  digitsOnly,
  toWhatsappJid,
  resolveSendTargetJid,
  PersistentMessageStore,
  KeyedSendQueue,
} = require("../lib/bridge_helpers");

test("patch-baileys aplica patch completo (Baileys + libsignal) e é idempotente", () => {
  const socketDir = path.join(
    __dirname,
    "..",
    "node_modules",
    "@whiskeysockets",
    "baileys",
    "lib",
    "Socket"
  );
  const libsignalSrcDir = path.join(__dirname, "..", "node_modules", "libsignal", "src");
  const sendPath = path.join(socketDir, "messages-send.js");
  const recvPath = path.join(socketDir, "messages-recv.js");
  const cipherPath = path.join(libsignalSrcDir, "session_cipher.js");

  // Copia para pasta temporária para validar patch + idempotência
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "baileys-patch-test-"));
  const tmpLibDir = fs.mkdtempSync(path.join(os.tmpdir(), "libsignal-patch-test-"));
  try {
    fs.copyFileSync(sendPath, path.join(tmpDir, "messages-send.js"));
    fs.copyFileSync(recvPath, path.join(tmpDir, "messages-recv.js"));
    fs.copyFileSync(cipherPath, path.join(tmpLibDir, "session_cipher.js"));

    const first = ensureBaileysPatched(tmpDir, tmpLibDir);
    assert.ok(
      first.every((r) => r.status === "patched" || r.status === "already_patched")
    );

    const patchedSend = fs.readFileSync(path.join(tmpDir, "messages-send.js"), "utf8");
    const patchedRecv = fs.readFileSync(path.join(tmpDir, "messages-recv.js"), "utf8");
    const patchedCipher = fs.readFileSync(path.join(tmpLibDir, "session_cipher.js"), "utf8");

    assert.ok(patchedSend.includes(MARKER));
    assert.ok(patchedSend.includes("dedupeDeviceResults"));
    assert.ok(patchedSend.includes("return dedupeDeviceResults(deviceResults);"));
    assert.ok(patchedSend.includes("seenTargetJids"));
    assert.ok(patchedSend.includes("targetIsLid"));
    assert.ok(patchedSend.includes("authState.creds?.me?.lid"));

    assert.ok(patchedRecv.includes(MARKER));
    assert.ok(patchedRecv.includes("attrs.recipient || jidNormalizedUser(attrs.from)"));
    assert.ok(patchedRecv.includes(".catch(error => onUnexpectedError(error, 'sending retry request'))"));
    assert.ok(patchedRecv.includes("node.attrs.offline !== '0'"));
    assert.ok(patchedRecv.includes("ev.flush();"));
    assert.ok(patchedRecv.includes("msg.key.fromMe && node.attrs.t"));
    assert.ok(patchedRecv.includes("if (!msgs.some(Boolean))"));

    assert.ok(patchedCipher.includes(MARKER));
    assert.ok(patchedCipher.includes("session.constructor.deserialize(session.serialize())"));

    // Segunda execução deve ser 100% no-op
    const second = ensureBaileysPatched(tmpDir, tmpLibDir);
    assert.deepEqual(
      second.map((r) => r.status),
      ["already_patched", "already_patched", "already_patched"]
    );
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
    fs.rmSync(tmpLibDir, { recursive: true, force: true });
  }
});

test("patch-baileys atualiza arquivos já marcados com V1..V4 para V5 sem duplicar código", () => {
  const sendV4 = `/* PAINEL_BAILEYS_PATCH_V4 */
        jids = Array.from(new Set((jids || []).map(j => jidNormalizedUser(j)).filter(Boolean)));
        const dedupeDeviceResults = (list) => {
            return list;
        };
        if (!toFetch.length) {
            return dedupeDeviceResults(deviceResults);
        }
            for (const key in deviceMap) {
                userDevicesCache.set(key, deviceMap[key]);
            }
        }
        return dedupeDeviceResults(deviceResults);
                const seenTargetJids = new Set();
                const targetIsLid = participant?.jid ? jidDecode(participant.jid)?.server === 'lid' : isLid;
                else if (areJidsSameUser(participant.jid, meId) || (authState.creds?.me?.lid && areJidsSameUser(participant.jid, authState.creds.me.lid))) {`;

  const recvV4 = `/* PAINEL_BAILEYS_PATCH_V4 */
        const remoteJid = !isNodeFromMe || isJidGroup(attrs.from) ? attrs.from : (attrs.recipient || jidNormalizedUser(attrs.from));
    const sendMessagesAgain = async (key, ids, retryNode) => {
        // todo: implement a cache to store the last 256 sent messages (copy whatsmeow)
        const msgs = await Promise.all(ids.map(id => getMessage({ ...key, id })));
        const remoteJid = key.remoteJid;
        const participant = key.participant || remoteJid;
        // if it's the primary jid sending the request
        // just re-send the message to everyone
        // prevents the first message decryption failure
        const sendToAll = !jidDecode(participant)?.device;
        await assertSessions([participant], true);
                    if (msg.messageStubType === proto.WebMessageInfo.StubType.CIPHERTEXT) {
                        if (msg?.messageStubParameters?.[0] === MISSING_KEYS_ERROR_TEXT) {
                            return sendMessageAck(node, NACK_REASONS.ParsingError);
                        }
                        if (msg.key.fromMe && node.attrs.t && (+node.attrs.t < Math.floor(Date.now() / 1000) - 180)) {
                            return sendMessageAck(node);
                        }
                        retryMutex.mutex(async () => {
                            if (ws.isOpen) {
                                if (getBinaryNodeChild(node, 'unavailable')) {
                                    return;
                                }
                                const encNode = getBinaryNodeChild(node, 'enc');
                                await sendRetryRequest(node, !encNode);
                                if (retryRequestDelayMs) {
                                    await delay(retryRequestDelayMs);
                                }
                            }
                            else {
                                logger.debug({ node }, 'connection closed, ignoring retry req');
                            }
                        }).catch(error => onUnexpectedError(error, 'sending retry request'));
                    }
                    await nodeProcessor(node);
                }
                isProcessing = false;
                ev.flush();
            };
        const isOffline = !!node.attrs.offline && node.attrs.offline !== '0';`;

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "baileys-upgrade-test-"));
  try {
    fs.writeFileSync(path.join(tmpDir, "messages-send.js"), sendV4, "utf8");
    fs.writeFileSync(path.join(tmpDir, "messages-recv.js"), recvV4, "utf8");

    const upgraded = ensureBaileysPatched(tmpDir);
    assert.deepEqual(
      upgraded.map((r) => r.status),
      ["patched", "patched"]
    );

    const outRecv = fs.readFileSync(path.join(tmpDir, "messages-recv.js"), "utf8");
    assert.ok(outRecv.startsWith(MARKER));
    assert.ok(!outRecv.includes("PAINEL_BAILEYS_PATCH_V4"));
    assert.ok(outRecv.includes("if (!msgs.some(Boolean))"));
    assert.ok(outRecv.includes(".catch(error => onUnexpectedError(error, 'sending retry request'))"));
    assert.ok(outRecv.includes("node.attrs.offline !== '0'"));
    assert.ok(outRecv.includes("ev.flush();"));
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("libsignal decryptWithSessions não corrompe sessão aberta com pendingPreKey quando mensagem antiga casa em sessão fechada", async () => {
  const libsignal = require("libsignal");
  const { ProtocolAddress, SessionBuilder, SessionCipher, SessionRecord } = libsignal;
  const curve = require("libsignal/src/curve");

  function makeStore() {
    const sessions = {};
    const preKeys = {};
    const id = curve.generateKeyPair();
    const spk = { keyId: 1, keyPair: curve.generateKeyPair() };
    const sig = curve.calculateSignature(id.privKey, spk.keyPair.pubKey);
    return {
      id,
      spk,
      sig,
      preKeys,
      sessions,
      async getOurIdentity() {
        return id;
      },
      async getOurRegistrationId() {
        return 100;
      },
      async isTrustedIdentity() {
        return true;
      },
      async loadSession(addr) {
        return sessions[addr] ? SessionRecord.deserialize(sessions[addr]) : undefined;
      },
      async storeSession(addr, rec) {
        sessions[addr] = rec.serialize();
      },
      async loadPreKey(k) {
        return preKeys[k];
      },
      async removePreKey(k) {
        delete preKeys[k];
      },
      async loadSignedPreKey() {
        return spk.keyPair;
      },
    };
  }

  const alice = makeStore();
  const bob = makeStore();
  bob.preKeys[10] = curve.generateKeyPair();
  bob.preKeys[11] = curve.generateKeyPair();

  const aliceAddr = new ProtocolAddress("bob", 69);
  const bobAddr = new ProtocolAddress("alice", 72);

  await new SessionBuilder(alice, aliceAddr).initOutgoing({
    registrationId: 100,
    identityKey: bob.id.pubKey,
    signedPreKey: { keyId: 1, publicKey: bob.spk.keyPair.pubKey, signature: bob.sig },
    preKey: { keyId: 10, publicKey: bob.preKeys[10].pubKey },
  });
  const aliceCipher = new SessionCipher(alice, aliceAddr);
  const bobCipher = new SessionCipher(bob, bobAddr);

  const m1 = await aliceCipher.encrypt(Buffer.from("oi 1"));
  await bobCipher.decryptPreKeyWhisperMessage(Buffer.from(m1.body, "binary"));
  const b1 = await bobCipher.encrypt(Buffer.from("ok 1"));
  await aliceCipher.decryptWhisperMessage(Buffer.from(b1.body, "binary"));

  // Mensagem antiga em trânsito da sessão #1
  const b2 = await bobCipher.encrypt(Buffer.from("backlog sessao fechada"));

  // Alice renegocia sessão #2 (fechando #1) antes de processar b2
  await new SessionBuilder(alice, aliceAddr).initOutgoing({
    registrationId: 100,
    identityKey: bob.id.pubKey,
    signedPreKey: { keyId: 1, publicKey: bob.spk.keyPair.pubKey, signature: bob.sig },
    preKey: { keyId: 11, publicKey: bob.preKeys[11].pubKey },
  });

  const decB2 = await aliceCipher.decryptWhisperMessage(Buffer.from(b2.body, "binary"));
  assert.equal(decB2.toString(), "backlog sessao fechada");

  // Sessão aberta #2 deve permanecer intacta (sem ratchet receptor nem prevCnt -1) e legível por Bob
  const rec = await alice.loadSession(aliceAddr.toString());
  const open = rec.getOpenSession();
  assert.ok(open.pendingPreKey);
  assert.equal(
    Object.values(open._chains).some((c) => c.chainType === 2),
    false
  );

  const m2 = await aliceCipher.encrypt(Buffer.from("mensagem 08:07"));
  const decM2 = await bobCipher.decryptPreKeyWhisperMessage(Buffer.from(m2.body, "binary"));
  assert.equal(decM2.toString(), "mensagem 08:07");
});

test("PersistentMessageStore persiste em disco e nunca retorna objeto vazio", () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "msg-store-test-"));
  const storeFile = path.join(tmpDir, "sent_messages.json");
  try {
    const store1 = new PersistentMessageStore(storeFile, { maxEntries: 3 });

    // Nunca armazena objeto vazio
    assert.equal(store1.set("empty-1", {}, { flush: true }), false);
    assert.equal(store1.get("empty-1"), undefined);

    assert.equal(
      store1.set("MSG-1", { extendedTextMessage: { text: "Oi cliente" } }, { flush: true }),
      true
    );
    assert.equal(store1.set("MSG-2", { conversation: "Segunda" }, { flush: true }), true);
    assert.equal(store1.set("MSG-3", { conversation: "Terceira" }, { flush: true }), true);
    assert.equal(store1.set("MSG-4", { conversation: "Quarta" }, { flush: true }), true);

    // FIFO mantém apenas últimas 3
    assert.equal(store1.get("MSG-1"), undefined);
    assert.deepEqual(store1.get("MSG-2"), { conversation: "Segunda" });

    // Nova instância após restart recupera as mensagens salvas
    const store2 = new PersistentMessageStore(storeFile, { maxEntries: 3 });
    assert.deepEqual(store2.get("MSG-4"), { conversation: "Quarta" });
    assert.equal(store2.get("INEXISTENTE"), undefined);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("resolveSendTargetJid prioriza PN (@s.whatsapp.net) no Baileys 6.7.24 e só usa @lid se não houver telefone mapeado", () => {
  const activeInboundLidByPhone = new Map([["5519996109028", "16673281208408@lid"]]);
  const lidToPhoneMap = new Map([["16673281208408@lid", "5519996109028"]]);

  // Self-chat (Chefe = aparelho conectado) DEVE permanecer em @s.whatsapp.net
  const selfTarget = resolveSendTargetJid({
    number: "5519999958516",
    connectedPhone: "5519999958516",
    activeInboundLidByPhone: new Map([["5519999958516", "279980445585533@lid"]]),
    lidToPhoneMap,
  });
  assert.equal(selfTarget.targetJid, "5519999958516@s.whatsapp.net");
  assert.equal(selfTarget.reason, "self_chat_pn");

  // Mesmo com @lid ativo no histórico, envio primário deve usar PN (@s.whatsapp.net)
  // para evitar bug de entrega 1-check / companion desync no Baileys 6.7.24
  const clientWithLidHistory = resolveSendTargetJid({
    number: "5519996109028",
    connectedPhone: "5519999958516",
    activeInboundLidByPhone,
    lidToPhoneMap,
  });
  assert.equal(clientWithLidHistory.targetJid, "5519996109028@s.whatsapp.net");
  assert.equal(clientWithLidHistory.reason, "pn_primary");
  assert.equal(clientWithLidHistory.fallbackLidJid, "16673281208408@lid");

  // Se caller passar explicitamente um @lid mapeado, converte para PN
  const explicitMappedLid = resolveSendTargetJid({
    number: "16673281208408@lid",
    connectedPhone: "5519999958516",
    activeInboundLidByPhone,
    lidToPhoneMap,
  });
  assert.equal(explicitMappedLid.targetJid, "5519996109028@s.whatsapp.net");
  assert.equal(explicitMappedLid.reason, "lid_mapped_to_pn");

  // Se @lid ainda não tiver telefone mapeado, mantém @lid como fallback
  const unmappedLid = resolveSendTargetJid({
    number: "999888777666@lid",
    connectedPhone: "5519999958516",
    activeInboundLidByPhone,
    lidToPhoneMap,
  });
  assert.equal(unmappedLid.targetJid, "999888777666@lid");
  assert.equal(unmappedLid.reason, "raw_lid_only");

  // Lead novo sem histórico inbound usa PN normalizado
  const newLeadTarget = resolveSendTargetJid({
    number: "(19) 98877-6655",
    connectedPhone: "5519999958516",
    activeInboundLidByPhone,
    lidToPhoneMap,
  });
  assert.equal(newLeadTarget.targetJid, "5519988776655@s.whatsapp.net");
  assert.equal(newLeadTarget.reason, "default_pn");
});

test("KeyedSendQueue serializa envios concorrentes para o mesmo destinatário sem corrida", async () => {
  const queue = new KeyedSendQueue();
  const events = [];

  const p1 = queue.enqueue("5519999958516", async () => {
    events.push("start-1");
    await new Promise((r) => setTimeout(r, 35));
    events.push("end-1");
    return 1;
  });

  const p2 = queue.enqueue("5519999958516", async () => {
    events.push("start-2");
    await new Promise((r) => setTimeout(r, 5));
    events.push("end-2");
    return 2;
  });

  // Destinatário diferente pode rodar em paralelo
  const p3 = queue.enqueue("5519996109028", async () => {
    events.push("other-start");
    return 3;
  });

  const res = await Promise.all([p1, p2, p3]);
  assert.deepEqual(res, [1, 2, 3]);
  assert.ok(events.indexOf("end-1") < events.indexOf("start-2"));
});

test("toWhatsappJid normaliza 9º dígito brasileiro e digitsOnly limpa sufixos", () => {
  assert.equal(digitsOnly("5519999958516:72@s.whatsapp.net"), "5519999958516");
  assert.equal(toWhatsappJid("1999958516"), "5519999958516@s.whatsapp.net");
  assert.equal(toWhatsappJid("5519996109028"), "5519996109028@s.whatsapp.net");
});
