/**
 * Patch idempotente para corrigir bugs conhecidos do @whiskeysockets/baileys@6.7.24
 * que causam "Aguardando mensagem. Essa ação pode levar alguns instantes.":
 *
 * 1. `getUSyncDevices`: normaliza JIDs antes de deduplicar (`meId` vs `jid` no self-chat)
 *    e remove dispositivos duplicados tanto no retorno em cache quanto após USync,
 *    evitando encriptação paralela dupla na mesma sessão Signal (que corrompia o ratchet
 *    para dispositivos vinculados .69/.70).
 * 2. `relayMessage`: deduplica `allJids` e corrige envio de `retry` quando `participant.jid`
 *    usa servidor `@lid` (ou é um dispositivo próprio em `@lid`).
 * 3. `handleReceipt`: evita `remoteJid = undefined` em `retry` de self-chat quando
 *    `attrs.recipient` não vem preenchido pelo WhatsApp.
 * 4. `handleMessage`: anexa `.catch()` ao `retryMutex.mutex(...)` para evitar que
 *    uma falha de envio de retry (ex: socket fechado durante placeholder resend)
 *    gere UnhandledPromiseRejection e derrube o processo Node, e ignora retry
 *    para syncs `fromMe` antigos (>180s) que não precisam mais ser reenviados.
 * 5. `makeOfflineNodeProcessor`/`processNode`: evita tratar `offline="0"` como
 *    offline e chama `ev.flush()` ao drenar fila offline para que `messages.upsert`
 *    nunca fique preso no buffer de eventos.
 * 6. `sendMessagesAgain`: evita chamar `assertSessions([participant], true)` (que fecha
 *    sessões funcionando e queima prekeys) quando `getMessage` não possui nenhuma das
 *    mensagens pedidas em retry (ex: mensagens antigas anteriores ao bridge).
 * 7. `libsignal` (`decryptWithSessions`): clona cada `SessionEntry` antes de tentar
 *    `doDecryptWhisperMessage` (que muta `maybeStepRatchet`/`rootKey`/`ephemeralKeyPair`
 *    antes de `verifyMAC`), evitando corromper sessão aberta com `pendingPreKey` quando uma
 *    mensagem antiga de sessão fechada é processada após reconexão/reset.
 */

const fs = require("fs");
const path = require("path");

const MARKER = "/* PAINEL_BAILEYS_PATCH_V5 */";
const OLD_MARKERS = [
  "/* PAINEL_BAILEYS_PATCH_V1 */",
  "/* PAINEL_BAILEYS_PATCH_V2 */",
  "/* PAINEL_BAILEYS_PATCH_V3 */",
  "/* PAINEL_BAILEYS_PATCH_V4 */",
];

function patchFile(filePath, applyTransforms) {
  if (!fs.existsSync(filePath)) {
    return { filePath, status: "missing" };
  }
  const original = fs.readFileSync(filePath, "utf8");
  if (original.includes(MARKER)) {
    return { filePath, status: "already_patched" };
  }
  let withoutOldMarker = original;
  let hadOldMarker = false;
  for (const old of OLD_MARKERS) {
    if (withoutOldMarker.includes(old)) {
      hadOldMarker = true;
      withoutOldMarker = withoutOldMarker.replace(`${old}\n`, "").replace(old, "");
    }
  }
  const updated = applyTransforms(withoutOldMarker, hadOldMarker);
  if (!hadOldMarker && updated === withoutOldMarker) {
    throw new Error(`Patch nao encontrou trechos esperados em ${filePath}`);
  }
  fs.writeFileSync(filePath, `${MARKER}\n${updated}`, "utf8");
  return { filePath, status: "patched" };
}

function patchMessagesSend(src) {
  let out = src;

  // 1a. Normalizar JIDs antes do Set em getUSyncDevices
  const target1 = "        jids = Array.from(new Set(jids));";
  const repl1 =
    "        jids = Array.from(new Set((jids || []).map(j => jidNormalizedUser(j)).filter(Boolean)));";
  if (out.includes(target1)) {
    out = out.replace(target1, repl1);
  } else if (!out.includes(repl1)) {
    throw new Error("Trecho getUSyncDevices (Set) nao encontrado em messages-send.js");
  }

  // 1b. Deduplicar também no retorno antecipado em cache hit (if (!toFetch.length))
  const dedupeHelperBlock = `        const dedupeDeviceResults = (list) => {
            const unique = [];
            const seen = new Set();
            for (const item of list) {
                const devKey = \`\${item.user}:\${item.device || 0}\`;
                if (!seen.has(devKey)) {
                    seen.add(devKey);
                    unique.push(item);
                }
            }
            return unique;
        };
        if (!toFetch.length) {
            return dedupeDeviceResults(deviceResults);
        }`;
  const targetCacheReturn = `        if (!toFetch.length) {
            return deviceResults;
        }`;
  if (out.includes(targetCacheReturn)) {
    out = out.replace(targetCacheReturn, dedupeHelperBlock);
  } else if (!out.includes("dedupeDeviceResults")) {
    throw new Error("Trecho getUSyncDevices (cache return) nao encontrado em messages-send.js");
  }

  // 1c. Deduplicar deviceResults após consulta USync
  const target2Orig = `            for (const key in deviceMap) {
                userDevicesCache.set(key, deviceMap[key]);
            }
        }
        return deviceResults;`;
  const target2V1 = `            for (const key in deviceMap) {
                userDevicesCache.set(key, deviceMap[key]);
            }
        }
        const uniqueDeviceResults = [];
        const seenDeviceKeys = new Set();
        for (const item of deviceResults) {
            const devKey = \`\${item.user}:\${item.device || 0}\`;
            if (!seenDeviceKeys.has(devKey)) {
                seenDeviceKeys.add(devKey);
                uniqueDeviceResults.push(item);
            }
        }
        return uniqueDeviceResults;`;
  const repl2 = `            for (const key in deviceMap) {
                userDevicesCache.set(key, deviceMap[key]);
            }
        }
        return dedupeDeviceResults(deviceResults);`;
  if (out.includes(target2Orig)) {
    out = out.replace(target2Orig, repl2);
  } else if (out.includes(target2V1)) {
    out = out.replace(target2V1, repl2);
  } else if (!out.includes("return dedupeDeviceResults(deviceResults);")) {
    throw new Error("Trecho getUSyncDevices (return) nao encontrado em messages-send.js");
  }

  // 2. Deduplicar target JIDs e respeitar @lid / meLid em participant retries no relayMessage
  const target3 = `                const { user: meUser } = jidDecode(meId);
                if (!participant) {
                    devices.push({ user });
                    if (user !== meUser) {
                        devices.push({ user: meUser });
                    }
                    if (additionalAttributes?.['category'] !== 'peer') {
                        const additionalDevices = await getUSyncDevices([meId, jid], !!useUserDevicesCache, true);
                        devices.push(...additionalDevices);
                    }
                }
                const allJids = [];
                const meJids = [];
                const otherJids = [];
                for (const { user, device } of devices) {
                    const isMe = user === meUser;
                    const jid = jidEncode(isMe && isLid ? authState.creds?.me?.lid.split(':')[0] || user : user, isLid ? 'lid' : 's.whatsapp.net', device);
                    if (isMe) {
                        meJids.push(jid);
                    }
                    else {
                        otherJids.push(jid);
                    }
                    allJids.push(jid);
                }`;
  const repl3 = `                const { user: meUser } = jidDecode(meId);
                const meLidUser = authState.creds?.me?.lid ? jidDecode(authState.creds.me.lid)?.user : undefined;
                if (!participant) {
                    devices.push({ user });
                    if (user !== meUser) {
                        devices.push({ user: meUser });
                    }
                    if (additionalAttributes?.['category'] !== 'peer') {
                        const additionalDevices = await getUSyncDevices([meId, jid], !!useUserDevicesCache, true);
                        devices.push(...additionalDevices);
                    }
                }
                const allJids = [];
                const meJids = [];
                const otherJids = [];
                const seenTargetJids = new Set();
                const targetIsLid = participant?.jid ? jidDecode(participant.jid)?.server === 'lid' : isLid;
                for (const { user, device } of devices) {
                    const isMe = user === meUser || (!!meLidUser && user === meLidUser);
                    const encodedUser = isMe && targetIsLid ? (meLidUser || user) : (isMe ? meUser : user);
                    const targetJid = jidEncode(encodedUser, targetIsLid ? 'lid' : 's.whatsapp.net', device);
                    if (seenTargetJids.has(targetJid)) {
                        continue;
                    }
                    seenTargetJids.add(targetJid);
                    if (isMe) {
                        meJids.push(targetJid);
                    }
                    else {
                        otherJids.push(targetJid);
                    }
                    allJids.push(targetJid);
                }`;
  if (out.includes(target3)) {
    out = out.replace(target3, repl3);
  } else if (!out.includes("seenTargetJids")) {
    throw new Error("Trecho relayMessage (devices loop) nao encontrado em messages-send.js");
  }

  // 3. Reconhecer meLid ao enviar stanza de retry para dispositivo proprio em @lid
  const target4 = `                else if (areJidsSameUser(participant.jid, meId)) {`;
  const repl4 = `                else if (areJidsSameUser(participant.jid, meId) || (authState.creds?.me?.lid && areJidsSameUser(participant.jid, authState.creds.me.lid))) {`;
  if (out.includes(target4)) {
    out = out.replace(target4, repl4);
  } else if (!out.includes("areJidsSameUser(participant.jid, authState.creds.me.lid)")) {
    throw new Error("Trecho relayMessage (participant recipient) nao encontrado em messages-send.js");
  }

  return out;
}

function patchMessagesRecv(src) {
  let out = src;

  const target = `        const remoteJid = !isNodeFromMe || isJidGroup(attrs.from) ? attrs.from : attrs.recipient;`;
  const repl = `        const remoteJid = !isNodeFromMe || isJidGroup(attrs.from) ? attrs.from : (attrs.recipient || jidNormalizedUser(attrs.from));`;
  if (out.includes(target)) {
    out = out.replace(target, repl);
  } else if (!out.includes(repl)) {
    throw new Error("Trecho handleReceipt (remoteJid) nao encontrado em messages-recv.js");
  }

  const targetRetry = `                        retryMutex.mutex(async () => {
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
                        });`;
  const replRetry = `                        retryMutex.mutex(async () => {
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
                        }).catch(error => onUnexpectedError(error, 'sending retry request'));`;
  if (out.includes(targetRetry)) {
    out = out.replace(targetRetry, replRetry);
  } else if (!out.includes("onUnexpectedError(error, 'sending retry request')")) {
    throw new Error("Trecho handleMessage (retryMutex) nao encontrado em messages-recv.js");
  }

  const targetStaleFromMe = `                        if (msg?.messageStubParameters?.[0] === MISSING_KEYS_ERROR_TEXT) {
                            return sendMessageAck(node, NACK_REASONS.ParsingError);
                        }
                        retryMutex.mutex(async () => {`;
  const replStaleFromMe = `                        if (msg?.messageStubParameters?.[0] === MISSING_KEYS_ERROR_TEXT) {
                            return sendMessageAck(node, NACK_REASONS.ParsingError);
                        }
                        if (msg.key.fromMe && node.attrs.t && (+node.attrs.t < Math.floor(Date.now() / 1000) - 180)) {
                            return sendMessageAck(node);
                        }
                        retryMutex.mutex(async () => {`;
  if (out.includes(targetStaleFromMe) && !out.includes("msg.key.fromMe && node.attrs.t")) {
    out = out.replace(targetStaleFromMe, replStaleFromMe);
  } else if (!out.includes("msg.key.fromMe && node.attrs.t")) {
    throw new Error("Trecho handleMessage (stale fromMe CIPHERTEXT) nao encontrado em messages-recv.js");
  }

  const targetOfflineFlush = `                    await nodeProcessor(node);
                }
                isProcessing = false;
            };`;
  const replOfflineFlush = `                    await nodeProcessor(node);
                }
                isProcessing = false;
                ev.flush();
            };`;
  if (out.includes(targetOfflineFlush)) {
    out = out.replace(targetOfflineFlush, replOfflineFlush);
  } else if (!out.includes("isProcessing = false;\n                ev.flush();")) {
    throw new Error("Trecho makeOfflineNodeProcessor (ev.flush) nao encontrado em messages-recv.js");
  }

  const targetIsOffline = `        const isOffline = !!node.attrs.offline;`;
  const replIsOffline = `        const isOffline = !!node.attrs.offline && node.attrs.offline !== '0';`;
  if (out.includes(targetIsOffline)) {
    out = out.replace(targetIsOffline, replIsOffline);
  } else if (!out.includes(replIsOffline)) {
    throw new Error("Trecho processNode (isOffline) nao encontrado em messages-recv.js");
  }

  const targetSendAgain = `    const sendMessagesAgain = async (key, ids, retryNode) => {
        // todo: implement a cache to store the last 256 sent messages (copy whatsmeow)
        const msgs = await Promise.all(ids.map(id => getMessage({ ...key, id })));
        const remoteJid = key.remoteJid;
        const participant = key.participant || remoteJid;
        // if it's the primary jid sending the request
        // just re-send the message to everyone
        // prevents the first message decryption failure
        const sendToAll = !jidDecode(participant)?.device;
        await assertSessions([participant], true);`;
  const replSendAgain = `    const sendMessagesAgain = async (key, ids, retryNode) => {
        // todo: implement a cache to store the last 256 sent messages (copy whatsmeow)
        const msgs = await Promise.all(ids.map(id => getMessage({ ...key, id })));
        if (!msgs.some(Boolean)) {
            logger.debug({ jid: key.remoteJid, ids }, 'recv retry request, but no local message available; keeping existing session');
            return;
        }
        const remoteJid = key.remoteJid;
        const participant = key.participant || remoteJid;
        // if it's the primary jid sending the request
        // just re-send the message to everyone
        // prevents the first message decryption failure
        const sendToAll = !jidDecode(participant)?.device;
        await assertSessions([participant], true);`;
  if (out.includes(targetSendAgain)) {
    out = out.replace(targetSendAgain, replSendAgain);
  } else if (!out.includes("if (!msgs.some(Boolean))")) {
    throw new Error("Trecho sendMessagesAgain (assertSessions guard) nao encontrado em messages-recv.js");
  }

  return out;
}

function patchSessionCipher(src) {
  let out = src;

  const target = `    async decryptWithSessions(data, sessions) {
        // Iterate through the sessions, attempting to decrypt using each one.
        // Stop and return the result if we get a valid result.
        if (!sessions.length) {
            throw new errors.SessionError("No sessions available");
        }   
        const errs = [];
        for (const session of sessions) {
            let plaintext; 
            try {
                plaintext = await this.doDecryptWhisperMessage(data, session);
                session.indexInfo.used = Date.now();
                return {
                    session,
                    plaintext
                };
            } catch(e) {
                errs.push(e);
            }
        }`;

  const repl = `    async decryptWithSessions(data, sessions) {
        // Iterate through the sessions, attempting to decrypt using each one.
        // Stop and return the result if we get a valid result.
        if (!sessions.length) {
            throw new errors.SessionError("No sessions available");
        }   
        const errs = [];
        for (const session of sessions) {
            let plaintext;
            const candidate = session.constructor.deserialize(session.serialize());
            try {
                plaintext = await this.doDecryptWhisperMessage(data, candidate);
                session.registrationId = candidate.registrationId;
                session.currentRatchet = candidate.currentRatchet;
                session.indexInfo = candidate.indexInfo;
                session._chains = candidate._chains;
                if (candidate.pendingPreKey) {
                    session.pendingPreKey = candidate.pendingPreKey;
                } else {
                    delete session.pendingPreKey;
                }
                session.indexInfo.used = Date.now();
                return {
                    session,
                    plaintext
                };
            } catch(e) {
                errs.push(e);
            }
        }`;

  if (out.includes(target)) {
    out = out.replace(target, repl);
  } else if (!out.includes("session.constructor.deserialize(session.serialize())")) {
    throw new Error("Trecho decryptWithSessions nao encontrado em session_cipher.js");
  }

  return out;
}

function ensureBaileysPatched(baileysRoot, libsignalRoot) {
  const root =
    baileysRoot ||
    path.join(__dirname, "..", "node_modules", "@whiskeysockets", "baileys", "lib", "Socket");

  const r1 = patchFile(path.join(root, "messages-send.js"), patchMessagesSend);
  const r2 = patchFile(path.join(root, "messages-recv.js"), patchMessagesRecv);
  const results = [r1, r2];

  const resolvedLibRoot =
    libsignalRoot ||
    (!baileysRoot ? path.join(__dirname, "..", "node_modules", "libsignal", "src") : null);
  if (resolvedLibRoot) {
    const cipherPath = path.join(resolvedLibRoot, "session_cipher.js");
    if (fs.existsSync(cipherPath)) {
      results.push(patchFile(cipherPath, patchSessionCipher));
    }
  }
  return results;
}

if (require.main === module) {
  const results = ensureBaileysPatched();
  for (const r of results) {
    console.log(`[patch-baileys] ${path.basename(r.filePath)}: ${r.status}`);
  }
}

module.exports = {
  MARKER,
  ensureBaileysPatched,
  patchMessagesSend,
  patchMessagesRecv,
  patchSessionCipher,
};
