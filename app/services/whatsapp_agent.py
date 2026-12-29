import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from app.database import (
    append_agent_message,
    br_phone_variants,
    create_or_activate_agent_conversation,
    create_price_consultation,
    delete_agent_messages_after,
    get_active_conversation_by_chatid,
    get_agent_conversation,
    get_agent_settings,
    get_lead,
    get_pending_price_consultation,
    list_agent_messages,
    list_outreach_queue,
    normalize_agent_mode,
    normalize_phone_digits,
    phones_match_br,
    resolve_price_consultation,
    update_agent_conversation,
    update_lead_management,
    update_outreach_status,
)
from app.services.ai_provider import call_llm_chat

# Log em memória dos envios realizados na sessão (útil para auditoria no Painel e testes)
OUTBOX_LOG: List[Dict[str, Any]] = []

# Buffers de agrupamento (Cicatriz #2: cliente escreve picado no WhatsApp)
_BUFFERS: Dict[str, Dict[str, Any]] = {}
_BUFFER_LOCK = threading.Lock()

DIAS_SEMANA = [
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
]

CATALOGO_SOLUCOES: Dict[str, Dict[str, Any]] = {
    "LANDING_PAGE": {
        "codigo": "LANDING_PAGE",
        "nome": "Landing Page de Alta Conversão",
        "faixa_preco": "R$ 600 a R$ 1.200",
        "preco_sugerido_cents": 89000,
        "prazo_medio": "3 a 5 dias úteis",
        "resultado": (
            "transformar quem pesquisa no Google ou visita o Instagram em cliente chamando direto no WhatsApp, "
            "com apresentação profissional, prova social, catálogo enxuto e botão de ação rápida"
        ),
    },
    "SITE_INSTITUCIONAL": {
        "codigo": "SITE_INSTITUCIONAL",
        "nome": "Site Profissional Completo + Posicionamento Google",
        "faixa_preco": "R$ 1.100 a R$ 2.000",
        "preco_sugerido_cents": 149000,
        "prazo_medio": "5 a 8 dias úteis",
        "resultado": (
            "posicionar a empresa no Google na cidade para múltiplos serviços, gerando autoridade e captação "
            "constante de orçamentos no WhatsApp"
        ),
    },
    "SISTEMA_SOB_MEDIDA": {
        "codigo": "SISTEMA_SOB_MEDIDA",
        "nome": "Sistema Web / Painel Operacional e Agendamento (Sem Módulo Fiscal)",
        "faixa_preco": "R$ 1.800 a R$ 3.800",
        "preco_sugerido_cents": 249000,
        "prazo_medio": "7 a 15 dias úteis",
        "resultado": (
            "automatizar agendamentos, organizar pedidos/clientes e ter um painel comercial sob medida na web, "
            "100% focado em vendas e operação (sem parte fiscal/tributária)"
        ),
    },
}

FISCAL_KEYWORDS_REGEX = re.compile(
    r"\b(nota\s+fiscal|notas\s+fiscais|nf-?e|nfc-?e|nfs-?e|cupom\s+fiscal|sat\s+fiscal|sefaz|"
    r"sped|imposto|impostos|tribut[aá]ri[oa]|emissor\s+fiscal|contabilidade\s+fiscal|danfe)\b",
    re.IGNORECASE,
)

PRICE_INQUIRY_REGEX = re.compile(
    r"\b(quanto\s+custa|qual\s+o\s+valor|qual\s+o\s+pre[cç]o|pre[cç]o|valor|valores|or[cç]amento|"
    r"investimento|fica\s+quanto|quanto\s+fica|sai\s+quanto|quanto\s+sai|cobram\s+quanto|parcela|condi[cç][aã]o)\b",
    re.IGNORECASE,
)

BEYOND_LP_REGEX = re.compile(
    r"\b(sistema|painel|agendamento|agenda\s+online|cadastro\s+de\s+clientes|controle\s+de\s+pedidos|"
    r"area\s+do\s+cliente|[aá]rea\s+restrita|login|cat[aá]logo\s+completo|portal|plataforma|dashboard)\b",
    re.IGNORECASE,
)

_INVISIBLE_CHARS_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]+")

AUTO_GREETING_AWAY_REGEX = re.compile(
    r"("
    r"deixe\s+sua\s+mensagem|assim\s+que\s+poss[ií]vel|em\s+breve\s+retornaremos|"
    r"estaremos\s+retornando|logo\s+mais\s+respondemos|responderemos\s+em\s+breve|"
    r"ficamos\s+felizes\s+com\s+o\s+seu\s+contato|seja\s+bem[- ]?vind[oa]|"
    r"nossa\s+equipe\s+est[aá]\s+[aà]\s+disposi[cç][aã]o|em\s+caso\s+de\s+emerg[eê]ncia|"
    r"estamos\s+ausentes|fora\s+do\s+hor[aá]rio|hor[aá]rio\s+de\s+atendimento|"
    r"digite\s+\d|digite\s+a\s+op[cç][aã]o|menu\s+principal|selecione\s+uma\s+op[cç][aã]o|"
    r"escolha\s+uma\s+op[cç][aã]o|atendimento\s+autom[aá]tico|assistente\s+virtual|"
    r"mensagem\s+autom[aá]tica|j[aá]\s+te\s+responderemos"
    r")",
    re.IGNORECASE,
)

AI_HANDOFF_CLOSER_REGEX = re.compile(
    r"("
    r"encaminhar\s+(?:para\s+o|ao)\s+setor|repassar\s+(?:para\s+o|ao)\s+setor|"
    r"deixei\s+seu\s+contato\s+registrado|vou\s+registrar\s+(?:sua\s+mensagem|essa\s+informa[cç][aã]o)|"
    r"se\s+surgir\s+alguma\s+demanda|podem\s+te\s+procurar\s+por\s+aqui|"
    r"pessoal\s+do\s+marketing|deve\s+te\s+procurar\s+por\s+aqui|"
    r"agrade[cç]o\s+mais\s+uma\s+vez|setor\s+respons[aá]vel|"
    r"sou\s+(?:um\s+)?(?:assistente|atendente)\s+virtual|sou\s+(?:uma\s+)?ia\b"
    r")",
    re.IGNORECASE,
)

POLITE_CLOSER_REGEX = re.compile(
    r"\b(obrigad[oa]|agrade[cç]o|combinado|perfeito|valeu|abra[cç]o|bom\s+dia|boa\s+tarde)\b",
    re.IGNORECASE,
)


def strip_invisible_chars(text: str) -> str:
    if not text:
        return ""
    return _INVISIBLE_CHARS_RE.sub("", text).strip()


def classify_inbound_automation(text: str) -> str:
    """
    Classifica se a mensagem recebida parece automação/outra IA:
    - 'ai_handoff': outra IA / bot encaminhando pro setor (responder 1x curto e pausar 24h)
    - 'auto_greeting': saudação ou ausência automática do WhatsApp Business (ficar em silêncio e aguardar humano)
    - 'human': mensagem normal
    """
    cleaned = strip_invisible_chars(text)
    if not cleaned:
        return "empty"
    if AI_HANDOFF_CLOSER_REGEX.search(cleaned):
        return "ai_handoff"
    if AUTO_GREETING_AWAY_REGEX.search(cleaned):
        return "auto_greeting"
    return "human"


CLOSE_DEAL_REGEX = re.compile(
    r"\b(fechado|pode\s+fazer|vamos\s+fechar|bora\s+fechar|quero\s+fechar|aprovo|aprovado|"
    r"manda\s+o\s+prot[oó]tipo|faz\s+o\s+prot[oó]tipo|pode\s+montar|vamos\s+fazer|topo\s+fazer|"
    r"fechou)\b",
    re.IGNORECASE,
)


def moeda_br(valor_centavos: int) -> str:
    """
    Cicatriz #5: Formata dinheiro SEMPRE no código, nunca no modelo.
    Ex: 139000 (centavos) -> 'R$ 1.390'
    """
    reais = int(round(valor_centavos / 100.0))
    formatado = f"{reais:,}".replace(",", ".")
    return f"R$ {formatado}"


def bloco_de_datas(tz_name: str = "America/Sao_Paulo") -> str:
    """
    Cicatriz #7: Container em UTC erra o dia da semana.
    Calcula hoje e os próximos 7 dias no timezone correto a cada turno.
    """
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = timezone(timedelta(hours=-3))
    agora = datetime.now(tz)
    linhas = []
    for i in range(7):
        d = agora + timedelta(days=i)
        dia_sem = DIAS_SEMANA[d.weekday()]
        data_str = d.strftime("%d/%m")
        prefixo = "hoje" if i == 0 else ("amanhã" if i == 1 else dia_sem)
        linhas.append(f"- {prefixo} ({dia_sem}, {data_str})")
    hora_str = agora.strftime("%H:%M")
    return f"Agora são {hora_str}. Próximos dias:\n" + "\n".join(linhas)


_AI_OPENER_RE = re.compile(
    r"^(?:hahaha[,!\s]*beleza|hahaha|perfeito|claro|que\s+legal|com\s+certeza|sem\s+problema|"
    r"show\s+de\s+bola|excelente|ótimo|otimo|maravilha|entend[io]\s+perfeitamente)[!,. ]*"
    r"(?:[\U0001F300-\U0001FAFF\u2600-\u27BF]+\s*)*",
    re.IGNORECASE,
)
_ROBOTIC_EMOJIS_RE = re.compile(r"[😂👍😊👌🚀👏🔥💡✅😉]+")
_ALL_EMOJIS_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def limpar_texto_whatsapp(texto: str, max_chars: int = 360) -> str:
    """
    Cicatriz #4/Saída: Remove formatação de documento, clichês de IA, jargão técnico
    e listas numeradas para soar como um jovem de 20 anos escrevendo no WhatsApp.
    """
    if not texto:
        return ""
    limpo = texto.replace("\r\n", "\n")
    limpo = re.sub(r"\*\*([^*]+)\*\*", r"\1", limpo)
    limpo = re.sub(r"__([^_]+)__", r"\1", limpo)
    limpo = re.sub(r"`([^`]+)`", r"\1", limpo)
    limpo = re.sub(r"^\s*[-*•]\s+", "", limpo, flags=re.MULTILINE)
    # Remove numeração de lista (1. ..., 2. ...) sem afetar valores ou notas (ex: R$ 1.290, 5.0)
    limpo = re.sub(r"^\s*\d+[.)]\s+", "", limpo, flags=re.MULTILINE)
    limpo = re.sub(r"(?:(?<=[:;])|(?<=[.!?]))\s+\d+[.)]\s+", " ", limpo)
    limpo = re.sub(r"\n+", " ", limpo)
    limpo = re.sub(r"[ \t]{2,}", " ", limpo).strip()

    # Remove emojis típicos de bot de atendimento
    limpo = _ROBOTIC_EMOJIS_RE.sub("", limpo)
    limpo = re.sub(r"\bT\s*\+!?", "", limpo, flags=re.IGNORECASE)
    limpo = re.sub(r"[ \t]{2,}", " ", limpo).strip()

    # Remove aberturas engessadas de ChatGPT quando há continuação real na frase
    stripped_opener = _AI_OPENER_RE.sub("", limpo).strip()
    if len(stripped_opener) >= 20:
        limpo = stripped_opener[0].upper() + stripped_opener[1:]

    # Remove clichês corporativos e jargões técnicos caso o modelo deixe vazar
    for cliche in (
        "Prezado cliente,",
        "Prezado(a),",
        "Como posso ajudá-lo hoje?",
        "Fico feliz em informar que",
        "Agradecemos o seu contato.",
        "Estou à disposição para",
    ):
        limpo = re.sub(re.escape(cliche), "", limpo, flags=re.IGNORECASE).strip()

    jargon_map = (
        (r"\s*\(livre\s+no\s+Registro\.br\)", ""),
        (r"\bno\s+Registro\.br\b", ""),
        (r"\bRegistro\.br\b", ""),
        (r"\bHeader\b", "topo da página"),
        (r"\bSection\s+(?:de|do|da)\s+", "parte de "),
        (r"\bSection\b", "parte"),
        (r"\bFooter\b", "rodapé"),
        (r"\bCTA\b", "botão"),
        (r"\branque\w*", "aparecer bem"),
        (r"\bprévia\s+visual\s+interativa\b", "rascunho da página"),
        (r"\ba\s+gente\s+monta\s+a\s+estrutura\s+com\s*:\s*", "a gente coloca "),
    )
    for pattern, repl in jargon_map:
        limpo = re.sub(pattern, repl, limpo, flags=re.IGNORECASE)
    limpo = re.sub(r"\s+([,.;!?])", r"\1", limpo)
    limpo = re.sub(r"[ \t]{2,}", " ", limpo).strip()

    # Mantém no máximo 1 emoji sutil se sobrou algum
    emojis = list(_ALL_EMOJIS_RE.finditer(limpo))
    if len(emojis) > 1:
        for m in reversed(emojis[1:]):
            limpo = limpo[: m.start()] + limpo[m.end() :]
        limpo = re.sub(r"[ \t]{2,}", " ", limpo).strip()

    # Evita textão ("Ler mais"): corta no último fim de frase dentro do limite
    if max_chars and len(limpo) > max_chars:
        slice_txt = limpo[:max_chars]
        matches = list(re.finditer(r"[.!?](?:\s|$)", slice_txt))
        last_end = matches[-1].start() if matches else -1
        if last_end >= 80:
            limpo = slice_txt[: last_end + 1].strip()
        else:
            last_space = slice_txt.rfind(" ")
            limpo = (slice_txt[:last_space] if last_space >= 80 else slice_txt).strip()
    return limpo


def detect_fiscal_request(texto: str) -> bool:
    return bool(FISCAL_KEYWORDS_REGEX.search(texto or ""))


def detect_scope_from_text(texto: str, current_scope: str = "LANDING_PAGE") -> str:
    if BEYOND_LP_REGEX.search(texto or ""):
        return "SISTEMA_SOB_MEDIDA"
    if re.search(r"\b(site\s+completo|v[aá]rias\s+p[aá]ginas|institucional)\b", texto or "", re.IGNORECASE):
        return "SITE_INSTITUCIONAL"
    return current_scope or "LANDING_PAGE"


# ---------------------------------------------------------------------------
# Cliente HTTP para o Micro-Bridge QR Code (Baileys) ou UAZAPI
# ---------------------------------------------------------------------------


def _resolve_transport_endpoint(settings: Dict[str, Any]) -> Tuple[str, Dict[str, str], str]:
    uazapi_url = (settings.get("uazapi_url") or "").strip().rstrip("/")
    uazapi_token = (settings.get("uazapi_token") or "").strip()
    if uazapi_url and uazapi_token:
        return uazapi_url, {"Content-Type": "application/json", "token": uazapi_token}, "uazapi"

    bridge_url = (settings.get("bridge_url") or "http://127.0.0.1:3100").strip().rstrip("/")
    return bridge_url, {"Content-Type": "application/json"}, "qr_bridge"


def get_bridge_status(db_path: Optional[str] = None) -> Dict[str, Any]:
    settings = get_agent_settings(db_path)
    base_url, headers, mode = _resolve_transport_endpoint(settings)
    if os.environ.get("PAINEL_AI_OFFLINE") == "1":
        return {
            "connected": False,
            "status": "test_offline_mode",
            "transport_mode": mode,
            "bridge_url": base_url,
            "qr_data_url": None,
        }
    try:
        req = urllib.request.Request(f"{base_url}/status", headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=1.2) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            data["transport_mode"] = mode
            data["bridge_url"] = base_url
            return data
    except Exception as e:
        return {
            "connected": False,
            "status": "bridge_offline",
            "transport_mode": mode,
            "bridge_url": base_url,
            "qr_data_url": None,
            "detail": f"Micro-bridge QR Code ainda não iniciado em {base_url} ({e}). O Agente opera normalmente em modo simulado/painel até conectar.",
        }


def send_whatsapp_text(
    chatid: str,
    text: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Envia mensagem de texto pelo Bridge QR Code ou UAZAPI (`POST /send/text`).
    Registra sempre no `OUTBOX_LOG` para auditoria no Painel e resiliência em testes.
    """
    numero = normalize_phone_digits(chatid)
    if not numero:
        raise ValueError(f"chatid inválido: {chatid}")

    settings = get_agent_settings(db_path)
    base_url, headers, mode = _resolve_transport_endpoint(settings)
    payload = {"number": numero, "text": text, "linkPreview": False}

    delivered_live = False
    external_id = f"local-{int(datetime.now(timezone.utc).timestamp() * 1000)}"
    error_detail = ""

    if os.environ.get("PAINEL_AI_OFFLINE") != "1":
        for attempt in range(3):
            try:
                req = urllib.request.Request(
                    f"{base_url}/send/text",
                    data=json.dumps(payload).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=12.0) as resp:
                    raw = resp.read().decode("utf-8", errors="ignore")
                    body = json.loads(raw) if raw.strip().startswith("{") else {}
                    delivered_live = True
                    external_id = str(body.get("messageid") or body.get("id") or external_id)
                    error_detail = ""
                    break
            except urllib.error.HTTPError as e:
                error_detail = str(e)
                if e.code == 503 and attempt < 2:
                    time.sleep(2.0)
                    continue
                print(f"[agent] Erro ao enviar WhatsApp para {numero}: {error_detail}")
                break
            except Exception as e:
                error_detail = str(e)
                if attempt < 2:
                    time.sleep(2.0)
                    continue
                print(f"[agent] Erro ao enviar WhatsApp para {numero}: {error_detail}")
                break

    entry = {
        "number": numero,
        "text": text,
        "delivered_live": delivered_live,
        "transport_mode": mode,
        "external_message_id": external_id,
        "error": error_detail,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    OUTBOX_LOG.append(entry)
    return entry


def mark_whatsapp_read(message_ids: List[str], db_path: Optional[str] = None) -> None:
    """Enfeite de humanização: 2 tiques azuis. Falha em silêncio (Cicatriz whatsapp.ts)."""
    if not message_ids or os.environ.get("PAINEL_AI_OFFLINE") == "1":
        return
    settings = get_agent_settings(db_path)
    base_url, headers, _ = _resolve_transport_endpoint(settings)
    try:
        req = urllib.request.Request(
            f"{base_url}/message/markread",
            data=json.dumps({"id": message_ids}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        urllib.request.urlopen(req, timeout=1.0).read()
    except Exception:
        pass


def send_whatsapp_presence(chatid: str, presence: str = "composing", db_path: Optional[str] = None) -> None:
    """
    Cicatriz #6: O endpoint /message/presence exige o campo `number` (apenas dígitos), não `chatId`.
    Falha em silêncio se o bridge estiver desconectado.
    """
    numero = normalize_phone_digits(chatid)
    if not numero or os.environ.get("PAINEL_AI_OFFLINE") == "1":
        return
    settings = get_agent_settings(db_path)
    base_url, headers, _ = _resolve_transport_endpoint(settings)
    try:
        req = urllib.request.Request(
            f"{base_url}/message/presence",
            data=json.dumps({"number": numero, "presence": presence}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        urllib.request.urlopen(req, timeout=1.0).read()
    except Exception:
        pass


def responder_como_humano(
    chatid: str,
    texto: str,
    ids_recebidos: Optional[List[str]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    mark_whatsapp_read(ids_recebidos or [], db_path=db_path)
    send_whatsapp_presence(chatid, "composing", db_path=db_path)
    return send_whatsapp_text(chatid, texto, db_path=db_path)


# ---------------------------------------------------------------------------
# Controle de Pausa / Handoff Humano (90% dos casos)
# ---------------------------------------------------------------------------


def pause_conversation(
    conversation_id: int,
    minutes: int = 60,
    reason: str = "humano_assumiu_conversa",
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    ate = (datetime.now(timezone.utc) + timedelta(minutes=max(1, minutes))).isoformat()
    conv = get_agent_conversation(conversation_id, db_path)
    if conv and conv.get("paused_until") and conv["paused_until"] > ate:
        ate = conv["paused_until"]
    return update_agent_conversation(
        conversation_id=conversation_id,
        status="paused_by_human",
        paused_until=ate,
        pause_reason=reason,
        increment_turn=True,
        db_path=db_path,
    )


def resume_conversation(conversation_id: int, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return update_agent_conversation(
        conversation_id=conversation_id,
        status="active",
        paused_until=None,
        pause_reason="",
        increment_turn=True,
        db_path=db_path,
    )


def is_conversation_paused(conv: Dict[str, Any], db_path: Optional[str] = None) -> bool:
    if not conv:
        return False
    paused_until = conv.get("paused_until")
    if conv.get("status") == "paused_by_human" and paused_until:
        now_iso = datetime.now(timezone.utc).isoformat()
        if now_iso < paused_until:
            return True
        # Expirou a pausa: reativa conversa
        update_agent_conversation(
            conv["id"],
            status="active",
            paused_until=None,
            pause_reason="",
            db_path=db_path,
        )
        return False
    return conv.get("status") == "paused_by_human"


# ---------------------------------------------------------------------------
# Confirmação na Fila -> Disparo da 1ª Mensagem e Autorização de Negociação
# ---------------------------------------------------------------------------


def confirm_and_send_queue_item(
    queue_id: int,
    custom_message: Optional[str] = None,
    conversation_mode: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Acionado quando o usuário confirma o lead na fila do Painel.
    - Se `test_mode=True` nas configurações, redireciona o envio para `test_client_phone` (+55 19 99995-8516),
      mantendo todos os dados e diagnóstico do lead real para simulação fiel.
    - Se `test_mode=False`, envia para o número real do lead.
    - Cria/ativa a conversa em `agent_conversations`, envia a 1ª mensagem e autoriza o agente a negociar.
    """
    items = list_outreach_queue(limit=500, db_path=db_path)
    item = next((x for x in items if int(x["id"]) == int(queue_id)), None)
    if not item:
        raise ValueError(f"Item #{queue_id} não encontrado na fila de outreach")

    lead_id = int(item["lead_id"])
    lead = get_lead(lead_id, db_path=db_path)
    if not lead:
        raise ValueError(f"Lead #{lead_id} não encontrado")

    settings = get_agent_settings(db_path)
    diag_ctx = item.get("diagnostic_context") or {}
    effective_mode = normalize_agent_mode(
        conversation_mode or diag_ctx.get("agent_mode") or settings.get("agent_mode"),
        default="venda_comercial",
    )

    is_test = bool(settings.get("test_mode", True))
    real_phone = normalize_phone_digits(item.get("recipient") or lead.get("whatsapp_clean") or lead.get("phone") or "")
    target_chatid = (
        normalize_phone_digits(settings.get("test_client_phone") or "5519999958516")
        if is_test
        else real_phone
    )
    if not target_chatid:
        raise ValueError("Nenhum número de WhatsApp válido encontrado para disparo.")

    body = (custom_message or item.get("message_body") or "").strip()
    if not body:
        scripts = lead.get("outreach_scripts") or {}
        if effective_mode == "pesquisa_dor":
            body = (scripts.get("whatsapp_pesquisa") or scripts.get("whatsapp") or "").strip()
        elif effective_mode == "validacao_mvp":
            body = (scripts.get("whatsapp_mvp") or scripts.get("whatsapp") or "").strip()
        else:
            body = (scripts.get("whatsapp") or "").strip()
    if not body:
        if effective_mode == "pesquisa_dor":
            body = (
                f"Oi, tudo bem? Aqui é o {settings.get('attendant_name') or 'Léo'}, tô fazendo uma pesquisa rápida "
                f"com escritórios aqui de {lead.get('city') or 'sua região'}. Não tô vendendo nada não — qual é hoje "
                f"a maior dor de cabeça de vocês na rotina ou no contato com os clientes?"
            )
        elif effective_mode == "validacao_mvp":
            body = (
                f"Oi, tudo bem? Aqui é o {settings.get('attendant_name') or 'Léo'}. Lembra que conversamos sobre a rotina "
                f"da {lead.get('title')}? Subi uma versão inicial simples focada naquele gargalo — posso te mandar aqui "
                f"pra você dizer se atende vocês e quanto faria sentido pagar por algo assim?"
            )
        else:
            body = (
                f"Oi, tudo bem? Vi a {lead.get('title')} aqui em {lead.get('city') or 'sua região'} e notei uma "
                f"oportunidade prática para vocês captarem mais clientes pelo Google com uma página rápida no WhatsApp. "
                f"Com quem eu falo sobre essa parte comercial?"
            )

    conv = create_or_activate_agent_conversation(
        lead_id=lead_id,
        chatid=target_chatid,
        real_lead_phone=real_phone,
        queue_id=queue_id,
        is_test_session=is_test,
        conversation_mode=effective_mode,
        db_path=db_path,
    )

    send_res = responder_como_humano(target_chatid, body, db_path=db_path)
    delivered_live = bool(send_res.get("delivered_live", False))
    offline_mode = os.environ.get("PAINEL_AI_OFFLINE") == "1"

    if not delivered_live and not offline_mode:
        update_outreach_status(
            queue_id=queue_id,
            status="failed",
            external_message_id="",
            webhook_response={
                "target_chatid": target_chatid,
                "is_test_mode": is_test,
                "delivered_live": False,
                "error": send_res.get("error") or "Falha no envio via WhatsApp bridge",
            },
            db_path=db_path,
        )
        return {
            "ok": False,
            "error": send_res.get("error") or "Falha no envio via WhatsApp bridge",
            "queue_item": next((x for x in list_outreach_queue(limit=500, db_path=db_path) if int(x["id"]) == int(queue_id)), item),
            "conversation": get_agent_conversation(conv["id"], db_path=db_path),
            "target_chatid": target_chatid,
            "is_test_mode": is_test,
            "sent_message": body,
            "delivery": send_res,
        }

    append_agent_message(
        conversation_id=conv["id"],
        role="model",
        direction="outbound",
        content=body,
        external_message_id=send_res.get("external_message_id", ""),
        db_path=db_path,
    )

    if effective_mode == "apenas_disparo":
        update_agent_conversation(
            conversation_id=conv["id"],
            status="paused_by_human",
            paused_until=None,
            pause_reason="apenas_1a_mensagem_humano_negocia",
            conversation_mode="apenas_disparo",
            db_path=db_path,
        )

    updated_queue = update_outreach_status(
        queue_id=queue_id,
        status="sent",
        external_message_id=send_res.get("external_message_id", ""),
        webhook_response={
            "target_chatid": target_chatid,
            "is_test_mode": is_test,
            "delivered_live": delivered_live,
        },
        db_path=db_path,
    )

    return {
        "ok": True,
        "queue_item": updated_queue,
        "conversation": get_agent_conversation(conv["id"], db_path=db_path),
        "target_chatid": target_chatid,
        "is_test_mode": is_test,
        "sent_message": body,
        "delivery": send_res,
    }


# ---------------------------------------------------------------------------
# System Prompt Estruturado (11 Seções da Skill agente-whatsapp)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Modos de Conversa: Pesquisa de Dor, Validação MVP e Venda Comercial
# ---------------------------------------------------------------------------

_HEALTH_HINT_RE = re.compile(
    r"(odonto|dent|cl[ií]nic|medic|m[eé]dic|psic|fisio|est[eé]tic|sa[uú]de|nutri|veterin|consult[oó]rio)",
    re.IGNORECASE,
)

_PAIN_CATEGORY_PATTERNS: List[Tuple[str, re.Pattern]] = [
    (
        "Atraso/falta de documentos e notas do cliente",
        re.compile(
            r"(documento|extrato|xml|nota\s*fiscal|notas\s*fiscais|nf-?e|nfse|papel|comprovante|"
            r"cliente\s+(n[aã]o\s+manda|atrasa|demora|manda\s+tarde)|cobrar\s+(cliente|documento))",
            re.IGNORECASE,
        ),
    ),
    (
        "Atendimento repetitivo e dúvidas no WhatsApp",
        re.compile(
            r"(whatsapp|whats|zap|mensagem|mensagens|d[uú]vida|atendimento|perguntam|responde|"
            r"interrup|toda\s+hora|telefone)",
            re.IGNORECASE,
        ),
    ),
    (
        "Cobrança de guias, impostos e vencimentos",
        re.compile(
            r"(guia|das|darf|imposto|impostos|vencimento|recalcular|multa|juros|boleto|tribut|parcelamento)",
            re.IGNORECASE,
        ),
    ),
    (
        "Fechamento fiscal, contábil ou folha apertado",
        re.compile(
            r"(fechamento|sped|folha|holerite|admiss|rescis|esocial|prazo|retrabalho|balanc|apur)",
            re.IGNORECASE,
        ),
    ),
    (
        "Integração / conciliação bancária e BPO",
        re.compile(
            r"(concilia|banco|planilha|excel|sistema\s+(lento|travado|ruim)|manual|digita|importa|integra)",
            re.IGNORECASE,
        ),
    ),
    (
        "Captação ou retenção de clientes",
        re.compile(
            r"(captar|cliente\s+novo|concorr|honor[aá]rio|inadimpl|prospec|indica[cç][aã]o)",
            re.IGNORECASE,
        ),
    ),
]

_GREETING_ONLY_RE = re.compile(
    r"^(oi+|ol[aá]+|bom\s+dia|boa\s+tarde|boa\s+noite|tudo\s+bem|tudo\s+certo|opa|e\s+a[ií]|"
    r"quem\s+(fala|[eé])|sim|n[aã]o|nao|ok|beleza|blz|valeu|obrigad[oa])[!?. ]*$",
    re.IGNORECASE,
)


def resolve_effective_conversation_mode(
    conv: Optional[Dict[str, Any]],
    settings: Optional[Dict[str, Any]],
) -> str:
    return normalize_agent_mode(
        (conv or {}).get("conversation_mode") or (settings or {}).get("agent_mode"),
        default="venda_comercial",
    )


def extract_research_pain_signals(
    client_text: str,
    prev_reqs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Extrai e acumula categorias de dor, relatos e abertura futura ao MVP sem depender de chamada extra de LLM."""
    reqs = dict(prev_reqs or {})
    reqs["modo"] = "pesquisa_dor"
    clean = (client_text or "").strip()

    categories = list(reqs.get("dores_categorias") or [])
    matched_now = []
    for label, rx in _PAIN_CATEGORY_PATTERNS:
        if rx.search(clean):
            matched_now.append(label)
            if label not in categories:
                categories.append(label)
    reqs["dores_categorias"] = categories

    is_greeting_only = bool(_GREETING_ONLY_RE.match(clean))
    is_substantive = bool(clean and (matched_now or (len(clean) >= 14 and not is_greeting_only)))

    relatos = list(reqs.get("relatos_cliente") or [])
    if is_substantive and clean not in relatos:
        relatos.append(clean)
        reqs["relatos_cliente"] = relatos[-6:]
    else:
        reqs["relatos_cliente"] = relatos

    turnos = int(reqs.get("turnos_pesquisa") or 0)
    if is_substantive:
        turnos += 1
    reqs["turnos_pesquisa"] = turnos

    if re.search(
        r"\b(n[aã]o\s+(tenho|temos)\s+interesse|n[aã]o\s+quero|para\s+de\s+mandar|sem\s+tempo|ocupad[oa]|agora\s+n[aã]o)\b",
        clean,
        re.IGNORECASE,
    ):
        reqs["abertura_mvp"] = "negativa"
    elif re.search(
        r"\b(pode\s+mandar|quero\s+ver|me\s+avisa|avisa\s+sim|mostra|interessante|ajudaria|seria\s+[oó]timo|seria\s+bom|manda\s+sim|topo\s+testar)\b",
        clean,
        re.IGNORECASE,
    ) or (
        turnos >= 2
        and re.search(r"\b(sim|claro|com\s+certeza|pode\s+sim|bora)\b", clean, re.IGNORECASE)
    ):
        reqs["abertura_mvp"] = "positiva"

    return reqs


def extract_mvp_validation_signals(
    client_text: str,
    prev_reqs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Registra disposição de pagamento e críticas de lapidação durante a Etapa 3 (Validação MVP)."""
    reqs = dict(prev_reqs or {})
    reqs["modo"] = "validacao_mvp"
    clean = (client_text or "").strip()

    has_price_willing = bool(
        re.search(
            r"(?:r\$\s*\d[\d.,]*|\b\d{2,4}\s*(?:reais|conto|por\s+m[eê]s|/m[eê]s)|"
            r"(?:pagaria|pago|vale)\s+(?:at[eé]|uns|cerca\s+de)?\s*(?:r\$\s*)?\d)",
            clean,
            re.IGNORECASE,
        )
    )
    has_refinement_feedback = bool(
        re.search(
            r"\b(n[aã]o\s+atende|nao\s+atende|falta|precisaria|n[aã]o\s+resolve|nao\s+resolve|"
            r"complicado|caro|j[aá]\s+uso|j[aá]\s+temos|n[aã]o\s+serve|nao\s+serve)\b",
            clean,
            re.IGNORECASE,
        )
    )
    has_positive_fit = bool(
        re.search(
            r"\b(atende|resolveria|gostei|bom\s+demais|faz\s+sentido|quero\s+testar|quero\s+usar|pode\s+liberar|interessou)\b",
            clean,
            re.IGNORECASE,
        )
    )

    if has_price_willing:
        reqs["preco_disposto_pagar"] = clean
        reqs["mvp_validado"] = True

    if has_refinement_feedback:
        feedbacks = list(reqs.get("feedback_lapidacao") or [])
        if clean and clean not in feedbacks:
            feedbacks.append(clean)
        reqs["feedback_lapidacao"] = feedbacks[-6:]
        if not has_price_willing:
            reqs["mvp_validado"] = False
    elif has_positive_fit:
        reqs["mvp_validado"] = True

    return reqs


def build_research_system_prompt(
    lead: Dict[str, Any],
    conv: Dict[str, Any],
    settings: Dict[str, Any],
) -> str:
    attendant = settings.get("attendant_name") or "Léo"
    title = lead.get("title") or "o escritório"
    city = lead.get("city") or "sua região"
    reqs = conv.get("collected_requirements") or {}
    turnos = int(reqs.get("turnos_pesquisa") or 0)
    dores = ", ".join(reqs.get("dores_categorias") or []) or "ainda descobrindo"

    return f"""1. QUEM VOCÊ É E SEU OBJETIVO ÚNICO
Você é {attendant}, tem 20 anos, desenvolve tecnologia com seu sócio em {city} e está fazendo uma pesquisa de campo rápida com escritórios de contabilidade da região.
REGRA DE OURO: Você NÃO está vendendo nada agora ("não vender igual alguém no sinal"). Não ofereça site, não ofereça sistema, não fale de preço e não mande link.
Seu único objetivo é conversar de igual pra igual para descobrir qual é a maior dor do escritório na rotina contábil ou na relação com os clientes deles (ex: cliente que atrasa documentos/notas, mil dúvidas repetidas no WhatsApp, recálculo de guia/imposto, fechamento apertado).

2. CONTEXTO ATUAL
- Escritório: {title} ({city})
- Turnos de dor já coletados: {turnos}
- Dores já identificadas até aqui: {dores}
- {bloco_de_datas()}

3. COMO CONDUZIR (SUTIL E NATURAL)
- Se a pessoa só deu oi ou perguntou quem fala: diga que é o {attendant}, daí de {city}, explique em 1 frase que não é venda — só tá ouvindo alguns contadores da região pra entender onde mais trava a rotina — e faça 1 pergunta aberta leve.
- Se a pessoa trouxe a 1ª dor (turnos <= 1): valide com empatia real e faça 1 pergunta curta de aprofundamento (ex: como resolvem hoje, ou se isso pesa mais no fechamento mensal).
- Se já relatou bem a dor (turnos >= 2): agradeça de verdade por compartilhar e plante a semente de forma sutil: diga que vocês tão estudando criar algo bem enxuto focado nisso, e pergunte se quando tiver um rascunho pronto você pode mandar só pra ela dizer se ajudaria na prática.
- Se disser que está ocupada ou não quer participar: agradeça a atenção com educação e encerre sem insistir.
- IMPORTANTE SOBRE TERMOS CONTÁBEIS/FISCAIS: se o contador citar nota fiscal, imposto, DAS, SPED, folha ou tributário, NUNCA recuse nem diga "não fazemos isso". Ouça porque isso é o insumo da pesquisa.

4. REGRAS DE ESCRITA NO WHATSAPP
- MENSAGEM CURTA: 1 a 3 frases curtas (ideal até 240 caracteres). Nunca deixe frase cortada no meio.
- PROIBIDO listas numeradas (`1.`, `2.`) ou bullets (`-`).
- PROIBIDO aberturas de robô ("Perfeito!", "Claro!", "Que legal!", "Show de bola!", "Com certeza!", "Hahaha") e emojis exagerados (no dúvida, zero emojis).
- Termine com no máximo 1 pergunta curta e humana."""


def _specialist_research_reply(
    lead: Dict[str, Any],
    client_text: str,
    reqs: Dict[str, Any],
    settings: Dict[str, Any],
) -> str:
    attendant = settings.get("attendant_name") or "Léo"
    city = lead.get("city") or "sua região"
    turnos = int(reqs.get("turnos_pesquisa") or 0)
    dores = reqs.get("dores_categorias") or []
    abertura = reqs.get("abertura_mvp")

    if abertura == "negativa":
        return "Sem problema nenhum, agradeço pela atenção e bom trabalho por aí!"

    if re.search(r"\b(quem\s+(fala|[eé])|do\s+que\s+se\s+trata|como\s+funciona|venda|quer\s+vender)\b", client_text or "", re.IGNORECASE):
        return (
            f"Aqui é o {attendant}, de {city}. Fica tranquilo que não tô oferecendo nada não, tô só ouvindo "
            f"alguns escritórios daqui pra entender o que mais consome tempo na rotina com os clientes. "
            f"O que mais dá dor de cabeça aí no dia a dia?"
        )

    if abertura == "positiva" and turnos >= 2:
        return (
            "Combinado então! Vou estudar esses pontos com calma aqui e assim que tiver um modelo simples rodando "
            "te dou um toque pra você avaliar sem compromisso. Valeu mesmo pela força!"
        )

    if turnos >= 2:
        dor_foco = dores[0].lower() if dores else "esse gargalo na rotina"
        return (
            f"Ajudou demais ter essa visão de {dor_foco}. A gente tá estudando montar uma ferramenta simples "
            f"justamente pra aliviar isso nos escritórios daqui. Quando tiver um rascunho pronto, posso te mandar só "
            f"pra você me dizer se resolveria no dia a dia?"
        )

    if turnos == 1 and dores:
        primeira_dor = dores[0]
        if "documento" in primeira_dor.lower():
            return "Puxa, cobrar documento e nota atrasada todo mês suga o tempo da equipe mesmo. Hoje vocês ficam cobrando um por um no WhatsApp ou já usam algum portal?"
        if "whatsapp" in primeira_dor.lower():
            return "Entendi total, dúvida repetida no WhatsApp quebra a concentração de quem tá fechando guia. Isso acontece mais perto dos vencimentos ou é o mês inteiro?"
        if "guia" in primeira_dor.lower() or "fechamento" in primeira_dor.lower():
            return "Imagino o peso disso no fechamento e recálculo de guia. Hoje o que toma mais tempo nesse processo aí dentro?"
        return "Faz todo sentido, isso trava bastante a operação. Como vocês lidam com esse ponto hoje no escritório?"

    return (
        f"Aqui é o {attendant}, de {city}. Tô fazendo um levantamento rápido com contadores da região pra entender "
        f"qual é hoje a maior dor de cabeça na rotina ou no contato com os clientes — o que mais toma tempo de vocês?"
    )


def build_mvp_validation_system_prompt(
    lead: Dict[str, Any],
    conv: Dict[str, Any],
    settings: Dict[str, Any],
) -> str:
    attendant = settings.get("attendant_name") or "Léo"
    title = lead.get("title") or "o escritório"
    city = lead.get("city") or "sua região"
    reqs = conv.get("collected_requirements") or {}
    dores = ", ".join(reqs.get("dores_categorias") or []) or "gargalo operacional do escritório"

    return f"""1. QUEM VOCÊ É E SEU OBJETIVO NA ETAPA 3 (VALIDAÇÃO DE MVP)
Você é {attendant}, 20 anos, desenvolvedor em {city}. Você montou um software enxuto (MVP) baseado nas dores reais que escritórios de contabilidade contaram.
Seu objetivo é abordar de forma sutil e consultiva: mostrar como o MVP resolve {dores} na rotina da {title} e perguntar duas coisas com naturalidade:
1) Esse software atende a necessidade de vocês hoje?
2) Quanto faria sentido pagar por mês se resolvesse isso no dia a dia?

2. COMO REAGIR À RESPOSTA
- Se o cliente disser que NÃO atende ou apontar o que falta: agradeça a sinceridade sem tentar empurrar, e pergunte o que precisaria mudar pra resolver de verdade (isso vai lapidar o produto).
- Se o cliente gostar e disser um valor ou pedir pra testar: anote com entusiasmo natural e diga que você e seu sócio vão liberar um acesso de teste pra ele validar na prática.
- Regra fiscal: a parte tributária e transmissão oficial (SEFAZ/SPED/NF-e) continua no sistema contábil que o escritório já usa; nosso foco é automação operacional e fluxo com o cliente.

3. REGRAS DE ESCRITA NO WHATSAPP
- 1 a 3 frases curtas (até ~260 caracteres), sem listas numeradas, sem clichês de IA e no máximo 1 pergunta por mensagem."""


def _specialist_mvp_reply(
    lead: Dict[str, Any],
    client_text: str,
    reqs: Dict[str, Any],
    settings: Dict[str, Any],
) -> str:
    if reqs.get("preco_disposto_pagar"):
        return (
            "Show, faz bastante sentido essa faixa pra gente estruturar aqui. "
            "Quer que eu e meu sócio já preparemos um acesso de teste pra vocês verem funcionando na rotina do escritório?"
        )
    if reqs.get("feedback_lapidacao") and reqs.get("mvp_validado") is False:
        return (
            "Valeu mesmo pela sinceridade, é exatamente isso que ajuda a lapidar o sistema. "
            "O que precisaria ter ou mudar nele pra resolver esse ponto pra vocês no dia a dia?"
        )
    if reqs.get("mvp_validado") is True:
        return (
            "Que bom que encaixou bem na rotina! Pra gente calibrar o plano pro escritório de vocês, "
            "quanto faria sentido pagar por mês num sistema que resolvesse isso direto?"
        )
    return (
        f"A ideia do painel é justamente tirar esse trabalho manual da frente da equipe da {lead.get('title') or 'vocês'}. "
        f"Olhando pra rotina atual, isso atenderia a necessidade de vocês e quanto faria sentido investir por mês?"
    )


def build_agent_system_prompt(
    lead: Dict[str, Any],
    conv: Dict[str, Any],
    settings: Dict[str, Any],
) -> str:
    attendant = settings.get("attendant_name") or "Léo"
    title = lead.get("title") or "sua empresa"
    city = lead.get("city") or "sua região"
    pain_summary = lead.get("pain_summary") or "Ausência de página própria de alta conversão no Google"
    suggested_domain = lead.get("suggested_domain") or ""
    reqs = conv.get("collected_requirements") or {}
    approved_price = conv.get("approved_price_text") or ""
    is_health = bool(_HEALTH_HINT_RE.search(f"{lead.get('category', '')} {lead.get('niche_slug', '')} {title}"))
    audience_word = "pacientes ou clientes particulares" if is_health else "clientes"

    from app.services.deal_ranker import suggest_price

    price_hint = suggest_price(lead)

    return f"""1. QUEM VOCÊ É
Você é {attendant}, tem 20 anos, desenvolve sites e sistemas em {city} com seu sócio.
Você conversa no WhatsApp igual a um jovem de 20 anos real trocando ideia no celular: leve, direto, educado, sem formalidade de empresa e sem parecer robô tentando ser simpático.
Seu foco nunca é explicar código ou layout, e sim o resultado pro cliente:
- Mais {audience_word} chamando direto no WhatsApp.
- Passar confiança quando pesquisarem o nome da {title} no Google.
- Não perder gente que tá procurando agora pro concorrente que já tem botão rápido pro WhatsApp.
- Economizar tempo da equipe se precisarem de agendamento ou painel simples.
Na maior parte das vezes, quando o cliente quiser fechar preço ou detalhes finais, você ou seu sócio entram na conversa. Seu papel é gerar interesse e entender o que ele precisa sem encher o saco.

2. QUANDO É AGORA
{bloco_de_datas()}

3. CONTEXTO DO CLIENTE
- Empresa: {title} ({city})
- Cenário: {pain_summary}
- Domínio livre pra usar (só cite se fizer sentido): {suggested_domain or 'definir com o cliente'}
- O que ele já pediu/falou: {json.dumps(reqs, ensure_ascii=False)}
- Preço aprovado pelo sócio até agora: {approved_price or 'Ainda não definido'}
- Faixa de referência deste caso ({price_hint['scope_name']}): {price_hint['faixa_text']} | prazo médio: {price_hint['prazo']} (só fale de valor se o cliente perguntar; nunca revele piso interno)

4. REGRAS DE ESCRITA (HUMANO DE 20 ANOS NO WHATSAPP)
- MENSAGEM CURTA SEMPRE: responda em **1 a 3 frases curtas** (ideal até ~240 caracteres). Nunca mande textão com "Ler mais" nem deixe frase cortada.
- PROIBIDO listas: NUNCA use `1.`, `2.`, `3.` nem `-` / `•`. Escreva em texto corrido normal.
- PROIBIDO abertura e despedida de robô/antiga: nunca comece com "Perfeito!", "Claro!", "Que legal!", "Sem problema!", "Hahaha, beleza!", "Show de bola!", "Com certeza!" e nunca termine com "T+!", "Um momento", "Aguarde" ou "Fico à disposição".
- Se perguntarem seu nome, responda direto ("aqui é o {attendant}"). Se disserem que outra pessoa/sócio decide, diga seu nome ({attendant}) + o que vocês fazem em 1 frase pra ela repassar, ou pergunte se quer que você chame ele. NUNCA invente número de telefone, WhatsApp, e-mail ou link.
- Se pedirem pra chamar depois (em atendimento/ocupado), deseje bom atendimento e diga que manda oi mais tarde — sem enrolar.
- PROIBIDO emoji exagerado: não use 😂, 👍, 😊, 👌. Na dúvida, mande **sem emoji** (no máximo 1 bem sutil).
- PROIBIDO jargão técnico: nunca fale "Header", "Section", "Footer", "CTA", "SEO", "ranquear", "Registro.br", "wireframe", "prévia visual interativa" ou "estrutura de alta conversão". Fale simples: "topo da página", "parte dos serviços", "aparecer no Google", "rascunho".
- NÃO faça formulário nem despeje resumo do cadastro: nunca repita o telefone da própria pessoa nem liste o que a página vai ter seção por seção.
- REGRA CRÍTICA SOBRE LINKS: nunca mande link pronto nem diga "vou te mandar o link". Explique que você monta um rascunho já com a cara da empresa pra pessoa ver antes de aprovar.
- REGRA ANTI-GUERRA-DE-IA: se perceber que está falando com outra IA, mensagem automática, menu de opções ou atendente que vai repassar ao setor responsável, NÃO insista nem repita sua apresentação inicial — diga no máximo 1 frase curta que aguarda um humano.
- UMA PERGUNTA POR VEZ: termine com no máximo 1 pergunta curta e natural.

5. EXEMPLOS DE CONVERSA REAL
Cliente: Tenho interesse
Você: Boa! Hoje o foco aí na {title} é puxar mais {audience_word} novos pelo Google ou vocês trabalham mais por indicação?

Cliente: nao tenho fotos, quero que crie
Você: Tranquilo, eu gero umas imagens boas pro visual inicial e depois se quiserem trocar por foto real de vocês é bem fácil. Prefere um visual mais claro e clean ou algo mais moderno escuro?

Cliente: Sim, é o contato da empresa. Me envie o link
Você: Prazer, aqui é o {attendant}. A gente não usa link de modelo pronto não — eu monto um rascunho já com a cara e os serviços de vocês pra aprovarem antes. Qual serviço vocês mais querem puxar cliente agora?

Cliente: Já tenho Instagram, pra que preciso de uma página?
Você: O Insta ajuda bastante pra quem já conhece vocês. Só que quem tá com urgência vai direto no Google, e se não achar botão pro Whats acaba chamando outro lugar. Hoje vem mais gente do Insta ou indicação?

Cliente: E se eu precisar de sistema com agendamento e nota fiscal?
Você: A parte de agenda online e organização de atendimento a gente monta tranquilo. Só nota fiscal e imposto que nós não fazemos pra não entrar na parte tributária, fechou? Vocês precisam mais da página pra puxar cliente ou da agenda online?

Cliente: Quanto custa?
Você: Uma página nesse padrão costuma ficar entre {price_hint['faixa_text']}, dependendo do que entrar. Já passei pro meu sócio ver uma condição boa pra vocês — querem só o botão pro Whats ou agendamento também?

6. PROIBIÇÃO FISCAL ABSOLUTA
- NUNCA aceite, prometa ou inclua Nota Fiscal (NF-e, NFC-e, NFS-e), cupom fiscal, SAT, impostos ou contabilidade fiscal.
- Nunca invente preço fora da faixa acima ou do valor aprovado pelo sócio.
"""


# ---------------------------------------------------------------------------
# Ponte de Consulta de Preço em Tempo Real com o Chefe (+551999958516)
# ---------------------------------------------------------------------------


def calculate_suggested_price(
    scope_type: str,
    client_text: str,
    lead: Optional[Dict[str, Any]] = None,
) -> Tuple[int, str, Dict[str, Any]]:
    sol = CATALOGO_SOLUCOES.get(scope_type) or CATALOGO_SOLUCOES["LANDING_PAGE"]
    if lead:
        # Preço por lead (segmento + porte), sempre dentro da faixa oficial do escopo.
        from app.services.deal_ranker import suggest_price

        complex_request = bool(
            re.search(r"\b(agendamento|cat[aá]logo|painel|login|integra[cç][aã]o)\b", client_text or "", re.IGNORECASE)
        )
        price = suggest_price(lead, scope_type=sol["codigo"], complex_request=complex_request)
        return price["alvo_cents"], price["faixa_text"], sol
    base_cents = int(sol["preco_sugerido_cents"])
    # Pequeno ajuste inteligente conforme complexidade pedida
    if re.search(r"\b(agendamento|cat[aá]logo|painel|login|integra[cç][aã]o)\b", client_text or "", re.IGNORECASE):
        if scope_type == "LANDING_PAGE":
            base_cents = 109000
        elif scope_type == "SISTEMA_SOB_MEDIDA":
            base_cents = 279000
    return base_cents, str(sol["faixa_preco"]), sol


def trigger_boss_price_consultation(
    conv: Dict[str, Any],
    lead: Dict[str, Any],
    client_text: str,
    scope_type: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Cria o registro em `price_consultations` e envia WhatsApp imediato para o Chefe (+551999958516)
    com o resumo do lead, faixa informada e sugestão de preço para aprovação rápida.
    """
    settings = get_agent_settings(db_path)
    boss_phone = normalize_phone_digits(settings.get("boss_phone") or "5519999958516")
    suggested_cents, faixa_str, sol = calculate_suggested_price(scope_type, client_text, lead=lead)
    sugestao_fmt = moeda_br(suggested_cents)

    consultation = create_price_consultation(
        conversation_id=conv["id"],
        lead_id=lead["id"],
        client_summary=client_text.strip(),
        scope_type=scope_type,
        suggested_price_cents=suggested_cents,
        price_range_text=faixa_str,
        db_path=db_path,
    )

    update_agent_conversation(
        conversation_id=conv["id"],
        status="waiting_boss_price",
        suggested_price_cents=suggested_cents,
        collected_requirements={"escopo_detectado": sol["nome"], "ultimo_pedido_cliente": client_text.strip()},
        db_path=db_path,
    )

    cid = consultation.get("id", 1)
    msg_chefe = (
        f"💰 *[Consulta de Preço #{cid} - {lead.get('title')} ({lead.get('city')})]*\n"
        f"• *Solução*: {sol['nome']}\n"
        f"• *Mensagem do cliente*: \"{client_text.strip()}\"\n"
        f"• *Faixa de referência*: {faixa_str}\n"
        f"💡 *Sugestão do Agente*: {sugestao_fmt} (ou 3x sem juros)\n\n"
        f"Responda aqui com o valor/condição aprovada (ex: `#{cid} pode fazer {sugestao_fmt} à vista ou 3x`) "
        f"para eu enviar agora ao cliente, ou mande `#{cid} assumo` para entrar na conversa."
    )

    delivery = send_whatsapp_text(boss_phone, msg_chefe, db_path=db_path)
    append_agent_message(
        conversation_id=conv["id"],
        role="system",
        direction="outbound",
        content=f"[Consulta #{cid} enviada ao Chefe ({boss_phone}) sugerindo {sugestao_fmt}]",
        external_message_id=delivery.get("external_message_id", ""),
        db_path=db_path,
    )

    return {
        "consultation": consultation,
        "suggested_price_formatted": sugestao_fmt,
        "price_range": faixa_str,
        "solution": sol,
        "boss_delivery": delivery,
    }


def handle_boss_incoming_message(
    boss_chatid: str,
    text: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Processa uma mensagem enviada pelo número do Chefe (+551999958516).
    Permite:
    - Aprovar/definir preço para o cliente (ex: `#1 1350 em 3x` ou apenas `1400 em 3x`)
    - Assumir/pausar a conversa (`#1 assumo` ou `pausar`)
    - Disparar geração de protótipo (`#1 prototipo`)
    """
    clean_text = (text or "").strip()
    m_id = re.search(r"#(\d+)", clean_text)
    explicit_id = int(m_id.group(1)) if m_id else None
    body_without_id = re.sub(r"^#\d+\s*[-:]?\s*", "", clean_text).strip()

    pending = get_pending_price_consultation(consultation_id=explicit_id, db_path=db_path)
    if not pending:
        # Tenta localizar a conversa mais recente se não houver consulta pendente aberta
        from app.database import list_agent_conversations

        convs = list_agent_conversations(limit=1, db_path=db_path)
        if not convs:
            reply = "Nenhuma consulta de preço ou conversa ativa encontrada no momento."
            send_whatsapp_text(boss_chatid, reply, db_path=db_path)
            return {"handled": True, "action": "no_active_consultation", "reply": reply}
        conv = convs[0]
        lead = get_lead(conv["lead_id"], db_path=db_path) or {}
        consultation_id = None
    else:
        consultation_id = int(pending["id"])
        conv = get_agent_conversation(int(pending["conversation_id"]), db_path=db_path) or {}
        lead = get_lead(int(pending["lead_id"]), db_path=db_path) or {}

    if not conv:
        return {"handled": False, "action": "conversation_not_found"}

    # Caso 1: Chefe pediu para assumir/pausar o agente
    if re.search(r"\b(assumo|assumir|pausa|pausar|deixa\s+comigo|eu\s+falo)\b", body_without_id, re.IGNORECASE):
        pause_conversation(conv["id"], minutes=120, reason="chefe_assumiu_via_whatsapp", db_path=db_path)
        ack = f"⏸️ Agente pausado para *{lead.get('title')}*. Pode falar direto com o cliente sem interferência."
        send_whatsapp_text(boss_chatid, ack, db_path=db_path)
        return {"handled": True, "action": "paused_by_boss", "conversation_id": conv["id"]}

    # Caso 2: Chefe pediu para gerar protótipo diretamente
    if re.search(r"\b(gerar\s+prot[oó]tipo|faz\s+o\s+prot[oó]tipo|prot[oó]tipo)\b", body_without_id, re.IGNORECASE):
        from app.services.prototype_generator import generate_prototype_for_lead

        proto = generate_prototype_for_lead(
            lead_id=lead["id"],
            conversation_id=conv["id"],
            custom_instructions=body_without_id,
            notify_boss=True,
            db_path=db_path,
        )
        return {"handled": True, "action": "prototype_generated", "prototype": proto}

    # Caso 3: Chefe enviou o preço/condição aprovada
    # Se digitou apenas um número (ex: "1350"), formata como R$ 1.350
    if re.fullmatch(r"r?\$?\s*\d{3,5}([.,]\d{2})?", body_without_id, flags=re.IGNORECASE):
        digits_only = int(re.sub(r"\D", "", body_without_id.split(",")[0].split(".")[0]))
        formatted_offer = moeda_br(digits_only * 100)
    else:
        formatted_offer = body_without_id

    if consultation_id is not None:
        resolve_price_consultation(consultation_id, formatted_offer, db_path=db_path)

    append_agent_message(
        conversation_id=conv["id"],
        role="boss",
        direction="inbound",
        content=f"[Chefe aprovou condição]: {formatted_offer}",
        db_path=db_path,
    )

    update_agent_conversation(
        conversation_id=conv["id"],
        status="active",
        approved_price_text=formatted_offer,
        db_path=db_path,
    )

    scope_code = (pending or {}).get("scope_type") or "LANDING_PAGE"
    sol = CATALOGO_SOLUCOES.get(scope_code) or CATALOGO_SOLUCOES["LANDING_PAGE"]

    msg_cliente = (
        f"Acabei de confirmar aqui com a direção uma condição especial pro projeto da {lead.get('title')}: "
        f"conseguimos fechar a {sol['nome']} por {formatted_offer}, já deixando tudo pronto pra captar clientes no WhatsApp. "
        f"Fica bom assim pra gente já montar o seu protótipo?"
    )

    client_delivery = responder_como_humano(conv["chatid"], msg_cliente, db_path=db_path)
    append_agent_message(
        conversation_id=conv["id"],
        role="model",
        direction="outbound",
        content=msg_cliente,
        external_message_id=client_delivery.get("external_message_id", ""),
        db_path=db_path,
    )

    ack_boss = (
        f"✅ Proposta enviada agora para *{lead.get('title')}* ({conv['chatid']}):\n"
        f"\"{msg_cliente}\""
    )
    send_whatsapp_text(boss_chatid, ack_boss, db_path=db_path)

    return {
        "handled": True,
        "action": "price_forwarded_to_client",
        "conversation_id": conv["id"],
        "approved_price_text": formatted_offer,
        "client_message": msg_cliente,
    }


# ---------------------------------------------------------------------------
# Motor de Resposta Comercial + Guardrail Anti-Fiscal + Fechamento -> Protótipo
# ---------------------------------------------------------------------------


def _specialist_commercial_reply(
    lead: Dict[str, Any],
    conv: Dict[str, Any],
    client_text: str,
    scope_type: str,
    has_fiscal: bool,
    price_info: Optional[Dict[str, Any]] = None,
) -> str:
    title = lead.get("title") or "vocês"
    city = lead.get("city") or "sua cidade"
    sol = CATALOGO_SOLUCOES.get(scope_type) or CATALOGO_SOLUCOES["LANDING_PAGE"]

    if has_fiscal:
        return (
            f"A parte de nota fiscal e imposto nós não fazemos pra não assumir responsabilidade tributária, beleza? "
            f"Mas toda a parte de atrair cliente pelo Google, agendamento e jogar direto pro WhatsApp a gente monta tranquilo. "
            f"Hoje o foco maior aí na {title} é puxar mais cliente ou organizar os horários?"
        )

    if price_info:
        faixa = price_info["price_range"]
        return (
            f"Pra página da {title} gerar cliente direto no WhatsApp costuma ficar entre {faixa}, dependendo do que entrar. "
            f"Já passei aqui pro meu sócio ver uma condição boa pra vocês — vocês querem só o botão direto pro Whats ou precisa de agendamento também?"
        )

    if scope_type == "SISTEMA_SOB_MEDIDA":
        return (
            f"Além de trazer cliente do Google pro WhatsApp, dá pra montar um painel simples pra {title} "
            f"organizar agenda e atendimento (sem parte fiscal). "
            f"O que mais toma tempo de vocês aí hoje?"
        )

    if re.search(r"\b(instagram|insta|rede\s+social|j[aá]\s+tenho)\b", client_text or "", re.IGNORECASE):
        return (
            f"O Insta ajuda bastante pra quem já conhece vocês. Só que quem tá procurando na hora vai direto no Google em {city} e chama quem já aparece com botão pro WhatsApp. "
            f"Hoje chega mais cliente pelo Insta ou por indicação?"
        )

    if re.search(r"\b(link|modelo|exemplo|manda|envia|envie|quero\s+ver)\b", client_text or "", re.IGNORECASE):
        return (
            f"Prazer, aqui é o Léo! A gente não trabalha com modelo pronto de link não — eu monto um rascunho já com a cara da {title} pra vocês verem antes de aprovar qualquer coisa. "
            f"Qual serviço vocês mais querem puxar cliente?"
        )

    return (
        f"A ideia pra {title} aqui em {city} é simples: quem pesquisar pelo serviço no Google já cair direto no seu WhatsApp em vez de ir pro concorrente. "
        f"Hoje vocês sentem que falta movimento novo no Whats ou o foco é filtrar melhor quem chama?"
    )


def _build_llm_history(
    conv_id: int,
    client_text: str,
    limit: int = 12,
    db_path: Optional[str] = None,
) -> List[Dict[str, str]]:
    history_rows = list_agent_messages(conv_id, limit=limit, db_path=db_path)
    llm_messages: List[Dict[str, str]] = []
    for h in history_rows:
        if h["role"] in ("user", "model"):
            content = (h["content"] or "").strip()
            if not content:
                continue
            if llm_messages and llm_messages[-1]["role"] == h["role"] and llm_messages[-1]["content"] == content:
                continue
            llm_messages.append({"role": h["role"], "content": content})
    if not llm_messages or llm_messages[-1]["content"] != client_text:
        llm_messages.append({"role": "user", "content": client_text})
    return llm_messages


def generate_agent_reply(
    conv: Dict[str, Any],
    lead: Dict[str, Any],
    client_text: str,
    sender_name: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executa um turno completo de raciocínio do agente respeitando o modo ativo:
    - `pesquisa_dor`: pesquisa sutil sem vendas/preço/trava fiscal cega, extrai categorias de dor.
    - `validacao_mvp`: apresenta/valida MVP sutilmente, captura feedback de lapidação ou quanto pagaria.
    - `venda_comercial`: fluxo comercial padrão (trava anti-fiscal, ponte de preço, fechamento/protótipo).
    """
    settings = get_agent_settings(db_path)
    mode = resolve_effective_conversation_mode(conv, settings)
    reqs = dict(conv.get("collected_requirements") or {})
    reqs["ultima_fala_cliente"] = client_text.strip()
    if sender_name:
        reqs["nome_contato"] = sender_name.strip()

    # ------------------------------------------------------------------
    # MODO 1: PESQUISA SUTIL DE DORES (Etapa 1 - Sem venda / Sem trava fiscal)
    # ------------------------------------------------------------------
    if mode == "pesquisa_dor":
        reqs = extract_research_pain_signals(client_text, reqs)
        updated_conv = update_agent_conversation(
            conversation_id=conv["id"],
            conversation_mode="pesquisa_dor",
            collected_requirements=reqs,
            db_path=db_path,
        ) or conv

        llm_messages = _build_llm_history(conv["id"], client_text, limit=12, db_path=db_path)
        sys_prompt = build_research_system_prompt(lead, updated_conv, settings)
        llm_reply, provider = call_llm_chat(
            sys_prompt, llm_messages, temperature=0.45, max_tokens=380, timeout_sec=10.0
        )

        cleaned = limpar_texto_whatsapp(llm_reply, max_chars=380) if llm_reply else ""
        # Garante que em modo pesquisa a IA nunca vaze pitch de venda/preço ou recusa fiscal
        if not cleaned or re.search(
            r"(n[aã]o\s+fazemos\s+(nota|parte)\s+fiscal|R\$\s*\d|landing\s+page|or[cç]amento\s+de\s+site|posso\s+(te\s+)?mandar\s+o\s+link)",
            cleaned,
            re.IGNORECASE,
        ):
            cleaned = limpar_texto_whatsapp(
                _specialist_research_reply(lead, client_text, reqs, settings),
                max_chars=380,
            )
            provider = "specialist_research_engine"

        return {
            "reply": cleaned,
            "action": "research_turn",
            "mode": mode,
            "provider": provider,
            "research_signals": reqs,
        }

    # ------------------------------------------------------------------
    # MODO 2: VALIDAÇÃO DE MVP & QUANTO PAGARIA (Etapa 3)
    # ------------------------------------------------------------------
    if mode == "validacao_mvp":
        reqs = extract_mvp_validation_signals(client_text, reqs)
        explicit_fiscal_emission = bool(
            detect_fiscal_request(client_text)
            and re.search(r"\b(emitir|emissor|gerar|transmitir)\b", client_text or "", re.IGNORECASE)
        )
        if explicit_fiscal_emission:
            reqs["restricao_fiscal_informada"] = True

        updated_conv = update_agent_conversation(
            conversation_id=conv["id"],
            conversation_mode="validacao_mvp",
            collected_requirements=reqs,
            db_path=db_path,
        ) or conv

        if explicit_fiscal_emission:
            reply_text = (
                "A emissão oficial de nota e transmissão na SEFAZ continua direto no sistema contábil de vocês pra não "
                "mexer na parte fiscal. Nosso painel entra só pra automatizar o fluxo com o cliente e tirar trabalho manual. "
                "Tirando a parte fiscal, o resto atenderia vocês?"
            )
            return {
                "reply": limpar_texto_whatsapp(reply_text, max_chars=380),
                "action": "mvp_fiscal_boundary",
                "mode": mode,
                "provider": "specialist_mvp_engine",
                "research_signals": reqs,
            }

        llm_messages = _build_llm_history(conv["id"], client_text, limit=12, db_path=db_path)
        sys_prompt = build_mvp_validation_system_prompt(lead, updated_conv, settings)
        llm_reply, provider = call_llm_chat(
            sys_prompt, llm_messages, temperature=0.45, max_tokens=380, timeout_sec=10.0
        )
        cleaned = limpar_texto_whatsapp(llm_reply, max_chars=380) if llm_reply else ""
        if not cleaned:
            cleaned = limpar_texto_whatsapp(
                _specialist_mvp_reply(lead, client_text, reqs, settings),
                max_chars=380,
            )
            provider = "specialist_mvp_engine"

        return {
            "reply": cleaned,
            "action": "mvp_validation_turn",
            "mode": mode,
            "provider": provider,
            "research_signals": reqs,
        }

    # ------------------------------------------------------------------
    # MODO 3: VENDA COMERCIAL (Sites, LPs & Sistemas - Fluxo Legado)
    # ------------------------------------------------------------------
    current_scope = reqs.get("scope_code") or (
        "SISTEMA_SOB_MEDIDA"
        if lead.get("recommended_service") == "SISTEMA_COMPLEXO"
        else "LANDING_PAGE"
    )
    scope_type = detect_scope_from_text(client_text, current_scope)
    reqs["scope_code"] = scope_type

    has_fiscal = detect_fiscal_request(client_text)
    if has_fiscal:
        reqs["restricao_fiscal_informada"] = True

    update_agent_conversation(
        conversation_id=conv["id"],
        collected_requirements=reqs,
        db_path=db_path,
    )

    # 1. Cliente fechou negócio ou pediu para montar o protótipo (sem escopo fiscal bloqueante pendente)
    if CLOSE_DEAL_REGEX.search(client_text or "") and not has_fiscal:
        update_agent_conversation(
            conversation_id=conv["id"],
            status="closed_won",
            collected_requirements={"fechamento_confirmado": True, "pedido_final": client_text.strip()},
            db_path=db_path,
        )
        update_lead_management(lead["id"], lead_status="fechado", db_path=db_path)

        from app.services.prototype_generator import generate_prototype_for_lead

        proto = generate_prototype_for_lead(
            lead_id=lead["id"],
            conversation_id=conv["id"],
            custom_instructions=client_text.strip(),
            scope_override=scope_type,
            notify_boss=True,
            db_path=db_path,
        )

        reply = (
            f"Fechado! Já tô montando aqui um rascunho da página da {lead.get('title')} com o que a gente alinhou "
            f"e meu sócio já entra aqui com você pra te mostrar e fechar os detalhes."
        )
        return {
            "reply": reply,
            "action": "deal_closed_prototype_generated",
            "mode": mode,
            "prototype": proto,
            "scope_type": scope_type,
        }

    # 2. Cliente perguntou preço / orçamento / valores -> informa faixa e consulta Chefe (+551999958516)
    price_info = None
    if PRICE_INQUIRY_REGEX.search(client_text or ""):
        price_info = trigger_boss_price_consultation(
            conv=conv,
            lead=lead,
            client_text=client_text,
            scope_type=scope_type,
            db_path=db_path,
        )

    # 2b. Interesse real detectado -> gera escopo Markdown + protótipo HTML pro Antigravity
    handoff_info = None
    try:
        from app.services.antigravity_handoff import (
            create_antigravity_handoff,
            should_trigger_handoff,
        )

        if should_trigger_handoff(client_text=client_text, conv=conv, has_fiscal=has_fiscal):
            handoff_info = create_antigravity_handoff(
                lead_id=lead["id"],
                conversation_id=conv["id"],
                trigger_text=client_text,
                scope_type=scope_type,
                notify_boss=True,
                db_path=db_path,
            )
    except Exception as e:
        print(f"[agent] Aviso ao gerar handoff Antigravity para lead #{lead.get('id')}: {e}")

    # 3. Se houve pedido fiscal ou consulta de preço, usamos resposta controlada com guardrail
    if has_fiscal or price_info:
        reply_text = _specialist_commercial_reply(
            lead=lead,
            conv=conv,
            client_text=client_text,
            scope_type=scope_type,
            has_fiscal=has_fiscal,
            price_info=price_info,
        )
        return {
            "reply": limpar_texto_whatsapp(reply_text, max_chars=380),
            "action": "fiscal_guardrail" if has_fiscal else "price_consulted_boss",
            "mode": mode,
            "price_consultation": price_info["consultation"] if price_info else None,
            "handoff": handoff_info,
            "scope_type": scope_type,
        }

    # 4. Conversa consultiva via LLM (chave.env) + fallback especialista
    llm_messages = _build_llm_history(conv["id"], client_text, limit=12, db_path=db_path)
    sys_prompt = build_agent_system_prompt(lead, conv, settings)
    llm_reply, provider = call_llm_chat(sys_prompt, llm_messages, temperature=0.45, max_tokens=380, timeout_sec=10.0)

    if llm_reply:
        cleaned = limpar_texto_whatsapp(llm_reply, max_chars=380)
        # Guardrail mecânico pós-LLM: se o modelo mencionar nota fiscal sem negar, substitui pelo especialista
        if detect_fiscal_request(cleaned) and "não fazemos" not in cleaned.lower() and "nao fazemos" not in cleaned.lower():
            cleaned = _specialist_commercial_reply(lead, conv, client_text, scope_type, True, None)
        # Guardrail anti-link genérico pós-LLM: nunca oferecer ou mandar placeholder de link
        elif re.search(r"(\[link[^\]]*\]|aqui\s+(est[aá]|vai)\s+o\s+link|posso\s+(te\s+)?mandar\s+o\s+link)", cleaned, re.IGNORECASE):
            cleaned = _specialist_commercial_reply(lead, conv, client_text, scope_type, False, None)
        return {
            "reply": cleaned,
            "action": "negotiation_turn",
            "mode": mode,
            "provider": provider,
            "handoff": handoff_info,
            "scope_type": scope_type,
        }

    fallback_reply = _specialist_commercial_reply(
        lead=lead,
        conv=conv,
        client_text=client_text,
        scope_type=scope_type,
        has_fiscal=False,
        price_info=None,
    )
    return {
        "reply": limpar_texto_whatsapp(fallback_reply, max_chars=380),
        "action": "negotiation_turn",
        "mode": mode,
        "provider": "specialist_engine",
        "handoff": handoff_info,
        "scope_type": scope_type,
    }


def process_conversation_turn(
    chatid: str,
    text: str,
    message_ids: Optional[List[str]] = None,
    sender_name: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executa o turno de uma conversa com todas as proteções de `agente-barbearia`:
    - Localiza a conversa ativa pelo `chatid`
    - Marca o histórico antes de pensar (`max_msg_id` e `turn_version`)
    - Checa DEPOIS do modelo se o humano assumiu ou se chegou mensagem nova (Cicatriz #3: anti-resposta-velha)
    - Envia com `responder_como_humano`
    """
    conv = get_active_conversation_by_chatid(chatid, db_path=db_path)
    if not conv:
        return {"ok": False, "ignored": True, "reason": "no_authorized_conversation_for_chatid"}

    if is_conversation_paused(conv, db_path=db_path):
        return {"ok": False, "ignored": True, "reason": "conversation_paused_by_human"}

    lead = get_lead(conv["lead_id"], db_path=db_path)
    if not lead:
        return {"ok": False, "ignored": True, "reason": "lead_not_found"}

    clean_text = strip_invisible_chars(text)
    if not clean_text:
        return {"ok": True, "ignored": True, "reason": "empty_invisible_text"}

    turn_before = int(conv.get("turn_version", 0))
    inbound_msg_id = append_agent_message(
        conversation_id=conv["id"],
        role="user",
        direction="inbound",
        content=clean_text,
        external_message_id=(message_ids or [""])[0],
        db_path=db_path,
    )

    # Guardrail anti-guerra-de-IA / mensagens automáticas do WhatsApp Business
    auto_kind = classify_inbound_automation(clean_text)
    if auto_kind == "auto_greeting":
        update_agent_conversation(
            conversation_id=conv["id"],
            collected_requirements={
                "ultimo_bot_ignorado_at": datetime.now(timezone.utc).isoformat(),
                "ultimo_bot_tipo": "auto_greeting",
            },
            db_path=db_path,
        )
        return {
            "ok": True,
            "ignored": True,
            "reason": "auto_greeting_waiting_human",
            "conversation_id": conv["id"],
            "lead_id": lead["id"],
        }

    # Checa se já mandamos encerramento ("fico no aguardo" / "quando o setor") e o outro lado só agradeceu/fechou
    recent_msgs = list_agent_messages(conv["id"], limit=6, db_path=db_path)
    last_out = next((m.get("content") or "" for m in reversed(recent_msgs) if m.get("direction") == "outbound"), "")
    already_closed = bool(re.search(r"(fico\s+no\s+aguardo|aguardo\s+algu[eé]m|quando\s+o\s+setor)", last_out, re.IGNORECASE))
    if auto_kind == "ai_handoff" or (already_closed and POLITE_CLOSER_REGEX.search(clean_text) and not PRICE_INQUIRY_REGEX.search(clean_text)):
        reqs_now = conv.get("collected_requirements") or {}
        should_send_ack = auto_kind == "ai_handoff" and not reqs_now.get("bot_handoff_ack_sent") and not already_closed
        ack_text = ""
        delivery = None
        if should_send_ack:
            ack_text = "Tranquilo, fico no aguardo de alguém da equipe então. Obrigado!"
            delivery = responder_como_humano(conv["chatid"], ack_text, ids_recebidos=message_ids, db_path=db_path)
            append_agent_message(
                conversation_id=conv["id"],
                role="model",
                direction="outbound",
                content=ack_text,
                external_message_id=delivery.get("external_message_id", ""),
                db_path=db_path,
            )
        update_agent_conversation(
            conversation_id=conv["id"],
            collected_requirements={
                "outra_ia_detectada": True,
                "bot_handoff_ack_sent": True,
                "ultimo_bot_tipo": auto_kind,
            },
            db_path=db_path,
        )
        pause_conversation(
            conversation_id=conv["id"],
            minutes=24 * 60,
            reason="outra_ia_ou_encaminhamento_setor",
            db_path=db_path,
        )
        return {
            "ok": True,
            "ignored": not should_send_ack,
            "paused_for_bot": True,
            "reason": "ai_handoff_paused_waiting_human",
            "reply": ack_text,
            "delivery": delivery,
            "conversation_id": conv["id"],
            "lead_id": lead["id"],
        }

    # Atualiza status do lead para 'respondeu' se estava 'contatado'
    if lead.get("lead_status") in ("novo", "analisado", "contatado"):
        update_lead_management(lead["id"], lead_status="respondeu", db_path=db_path)

    result = generate_agent_reply(
        conv=conv,
        lead=lead,
        client_text=clean_text,
        sender_name=sender_name,
        db_path=db_path,
    )

    # Cicatriz #3: Revalida estado DEPOIS que o modelo pensou
    conv_after = get_agent_conversation(conv["id"], db_path=db_path) or {}
    if is_conversation_paused(conv_after, db_path=db_path):
        delete_agent_messages_after(conv["id"], inbound_msg_id - 1, db_path=db_path)
        return {"ok": False, "ignored": True, "reason": "human_assumed_during_generation"}

    with _BUFFER_LOCK:
        has_newer_buffer = bool(_BUFFERS.get(normalize_phone_digits(chatid)))
    if has_newer_buffer or int(conv_after.get("turn_version", 0)) != turn_before:
        delete_agent_messages_after(conv["id"], inbound_msg_id, db_path=db_path)
        return {"ok": False, "ignored": True, "reason": "stale_reply_client_sent_more"}

    reply_text = result["reply"]
    delivery = responder_como_humano(conv["chatid"], reply_text, ids_recebidos=message_ids, db_path=db_path)
    append_agent_message(
        conversation_id=conv["id"],
        role="model",
        direction="outbound",
        content=reply_text,
        external_message_id=delivery.get("external_message_id", ""),
        db_path=db_path,
    )

    # Notificação imediata para o Chefe no WhatsApp (+551999958516)
    try:
        settings = get_agent_settings(db_path)
        boss_phone = normalize_phone_digits(settings.get("boss_phone") or "5519999958516")
        if boss_phone and not phones_match_br(conv["chatid"], boss_phone):
            lead_name = lead.get("title") or f"Lead #{lead['id']}"
            mode = result.get("mode") or resolve_effective_conversation_mode(conv, settings)
            signals = result.get("research_signals") or {}
            if mode == "pesquisa_dor":
                dores_txt = ", ".join(signals.get("dores_categorias") or []) or "coletando ainda"
                abertura_txt = signals.get("abertura_mvp") or "em aberto"
                boss_alert = (
                    f"🔬 *[Pesquisa de Dor - {lead_name} ({lead.get('city') or 'SP'})]*\n"
                    f"💬 *Relato:* \"{text}\"\n"
                    f"📌 *Dores detectadas:* {dores_txt}\n"
                    f"🌱 *Abertura MVP:* {abertura_txt}\n"
                    f"🤖 *Agente Respondeu:* \"{reply_text}\""
                )
            elif mode == "validacao_mvp":
                preco_txt = signals.get("preco_disposto_pagar") or ""
                lapid_txt = "; ".join(signals.get("feedback_lapidacao") or [])
                extra_line = (
                    f"🎯 *Valor citado:* {preco_txt}"
                    if preco_txt
                    else (f"🛠️ *Feedback p/ lapidar:* {lapid_txt}" if lapid_txt else "📊 *Status:* validando aderência")
                )
                boss_alert = (
                    f"🧪 *[Validação MVP - {lead_name} ({lead.get('city') or 'SP'})]*\n"
                    f"💬 *Cliente:* \"{text}\"\n"
                    f"{extra_line}\n"
                    f"🤖 *Agente Respondeu:* \"{reply_text}\""
                )
            else:
                boss_alert = (
                    f"🔔 *[Lead Respondeu no WhatsApp]*\n"
                    f"👤 *{lead_name}* ({lead.get('city') or 'SP'})\n"
                    f"💬 *Cliente:* \"{text}\"\n"
                    f"🤖 *Agente Respondeu:* \"{reply_text}\"\n\n"
                    f"📱 _(Se quiser assumir a conversa pelo WhatsApp, basta mandar uma mensagem pro cliente que a IA pausa automaticamente)_"
                )
            send_whatsapp_text(boss_phone, boss_alert, db_path=db_path)
    except Exception as e:
        print(f"[agent] Aviso ao notificar Chefe sobre resposta do lead: {e}")

    return {
        "ok": True,
        "conversation_id": conv["id"],
        "lead_id": lead["id"],
        "reply": reply_text,
        "action": result.get("action"),
        "mode": result.get("mode"),
        "research_signals": result.get("research_signals"),
        "price_consultation": result.get("price_consultation"),
        "prototype": result.get("prototype"),
        "delivery": delivery,
    }


def _flush_buffer(chatid_clean: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    with _BUFFER_LOCK:
        buf = _BUFFERS.pop(chatid_clean, None)
    if not buf:
        return None
    timer = buf.get("timer")
    if timer:
        timer.cancel()
    combined_text = "\n".join(buf["parts"])
    try:
        return process_conversation_turn(
            chatid=chatid_clean,
            text=combined_text,
            message_ids=buf["ids"],
            sender_name=buf.get("sender_name"),
            db_path=db_path,
        )
    except Exception as e:
        import traceback
        print(f"[agent] Erro ao processar turno agrupado para {chatid_clean}: {e}")
        traceback.print_exc()
        return {"ok": False, "error": str(e)}


_BOT_NOTIFICATION_PREFIXES = ("🔔", "💰", "🚀", "✅", "⏸️", "▶️", "🤖", "⚠️", "[Consulta")


def _was_just_sent_by_agent(conversation_id: int, texto: str, db_path: Optional[str] = None) -> bool:
    norm = (texto or "").strip()
    if not norm:
        return False
    recent = list_agent_messages(conversation_id, limit=8, db_path=db_path)
    for m in recent:
        if m.get("direction") == "outbound" and (m.get("content") or "").strip() == norm:
            return True
    return False


def process_incoming_webhook(
    payload: Dict[str, Any],
    immediate: bool = False,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Pipeline de entrada do Webhook (UAZAPI / Micro-Bridge QR Code):
    Segue exatamente a ordem de filtros de `agente-barbearia/src/index.ts`, com proteções
    extras contra syncs internos vazios, ecos de mensagens da API e self-chat do Chefe.
    """
    msg = payload.get("message") if isinstance(payload.get("message"), dict) else payload
    if not isinstance(msg, dict):
        return {"ok": False, "ignored": True, "reason": "empty_message"}

    # 1. Grupo / Broadcast / Newsletter? Sai.
    if msg.get("isGroup") is True:
        return {"ok": False, "ignored": True, "reason": "group_message"}

    raw_chatid = (msg.get("chatid") or msg.get("rawRemoteJid") or "").strip()
    if not raw_chatid:
        return {"ok": False, "ignored": True, "reason": "empty_chatid"}
    if "@g.us" in raw_chatid or "@broadcast" in raw_chatid or "@newsletter" in raw_chatid:
        return {"ok": False, "ignored": True, "reason": "non_direct_chat"}

    # 2. Se foi enviado pela própria API, ignora imediatamente
    if msg.get("fromMe") is True and msg.get("wasSentByApi") is True:
        return {"ok": True, "ignored": True, "reason": "from_me_api"}

    texto = (msg.get("text") or "").strip()
    msg_type = (msg.get("type") or "text").lower()

    # Syncs internos do Baileys (text vazio ou notificações próprias do bot) nunca pausam a conversa
    if msg.get("fromMe") is True:
        if not texto:
            return {"ok": True, "ignored": True, "reason": "empty_from_me_sync"}
        if texto.startswith(_BOT_NOTIFICATION_PREFIXES):
            return {"ok": True, "ignored": True, "reason": "from_me_bot_prefix"}

    settings = get_agent_settings(db_path)
    chatid_clean = normalize_phone_digits(raw_chatid)
    boss_phone = settings.get("boss_phone") or "5519999958516"
    test_phone = normalize_phone_digits(settings.get("test_client_phone") or "5519999958516")
    is_test_mode = bool(settings.get("test_mode", True))

    # 3. Resolução segura de @lid apenas quando a ponte não souber o telefone e NÃO for fromMe
    if "@lid" in raw_chatid and msg.get("fromMe") is not True:
        if is_test_mode:
            if get_active_conversation_by_chatid(test_phone, db_path=db_path):
                chatid_clean = test_phone

    if not chatid_clean:
        return {"ok": False, "ignored": True, "reason": "unresolved_chatid"}
    if "@lid" in raw_chatid and not phones_match_br(chatid_clean, boss_phone):
        if not get_active_conversation_by_chatid(chatid_clean, db_path=db_path):
            return {"ok": False, "ignored": True, "reason": "unresolved_lid_chatid"}

    # 4. Mensagem no chat do Chefe? Verifica ANTES do handoff humano,
    # pois quando o mesmo aparelho opera bot + Chefe, o Chefe responde em self-chat (`fromMe=True`).
    # NOTA: se o número de teste for o mesmo do Chefe e houver sessão ativa de teste,
    # só tratamos como comando do Chefe se iniciar por # ou comandos explícitos (assumo, protótipo, etc.).
    # Caso contrário, permitimos que a mensagem seja processada como resposta do cliente na conversa de teste.
    is_same_as_test = is_test_mode and phones_match_br(chatid_clean, test_phone)
    has_test_conv = bool(is_same_as_test and get_active_conversation_by_chatid(chatid_clean, db_path=db_path))
    is_boss_command = bool(
        re.search(r"^#\d+", (texto or "").strip())
        or re.search(
            r"\b(assumo|assumir|pausa|pausar|deixa\s+comigo|eu\s+falo|gerar\s+prot[oó]tipo|faz\s+o\s+prot[oó]tipo)\b",
            (texto or "").strip(),
            re.IGNORECASE,
        )
    )

    if phones_match_br(chatid_clean, boss_phone) and (not has_test_conv or is_boss_command):
        if msg_type != "text" or not texto:
            return {"ok": False, "ignored": True, "reason": "empty_or_nontext_boss"}
        boss_res = handle_boss_incoming_message(chatid_clean, texto, db_path=db_path)
        return {"ok": True, "from_boss": True, **boss_res}

    # 5. Mensagem enviada pelo humano diretamente no celular para um lead (`fromMe === true` e `wasSentByApi !== true`)
    if msg.get("fromMe") is True:
        conv = get_active_conversation_by_chatid(chatid_clean, db_path=db_path)
        if conv:
            if _was_just_sent_by_agent(conv["id"], texto, db_path=db_path):
                return {"ok": True, "ignored": True, "reason": "from_me_recent_echo"}
            with _BUFFER_LOCK:
                existing_buf = _BUFFERS.pop(chatid_clean, None)
                if existing_buf and existing_buf.get("timer"):
                    existing_buf["timer"].cancel()
            pause_min = int(settings.get("pause_minutes_on_human") or 60)
            pause_conversation(
                conv["id"],
                minutes=pause_min,
                reason="humano_digitou_no_whatsapp",
                db_path=db_path,
            )
            return {
                "ok": True,
                "handoff": True,
                "conversation_id": conv["id"],
                "paused_minutes": pause_min,
            }
        return {"ok": True, "ignored": True, "reason": "from_me_non_lead_chat"}

    # 6. Tipo diferente de texto ou vazio (incluindo caracteres invisíveis como \u200e)? Sai.
    texto = strip_invisible_chars(texto)
    if msg_type != "text":
        return {"ok": False, "ignored": True, "reason": f"non_text_type:{msg_type}"}
    if not texto:
        return {"ok": False, "ignored": True, "reason": "empty_text"}

    # 7. Conversa autorizada e ativa? (Se humano pausou manualmente ou modo apenas_disparo, respeita silêncio)
    conv = get_active_conversation_by_chatid(chatid_clean, db_path=db_path)
    if not conv:
        return {"ok": False, "ignored": True, "reason": "no_authorized_conversation"}
    if resolve_effective_conversation_mode(conv, settings) == "apenas_disparo":
        append_agent_message(
            conversation_id=conv["id"],
            role="user",
            direction="inbound",
            content=texto,
            external_message_id=str(msg.get("messageid") or ""),
            db_path=db_path,
        )
        lead = get_lead(conv["lead_id"], db_path=db_path)
        if lead and lead.get("lead_status") in ("novo", "analisado", "contatado"):
            update_lead_management(lead["id"], lead_status="respondeu", db_path=db_path)
        return {
            "ok": True,
            "ignored": True,
            "reason": "first_message_only_human_negotiates",
            "conversation_id": conv["id"],
            "lead_id": conv["lead_id"],
        }
    if is_conversation_paused(conv, db_path=db_path):
        return {"ok": False, "ignored": True, "reason": "conversation_paused_by_human"}

    # 7. Agrupamento (Debounce Cicatriz #2) ou execução imediata
    debounce_sec = 0.0 if immediate else float(settings.get("debounce_seconds") or 0.0)
    msg_id = str(msg.get("messageid") or "")
    sender_name = msg.get("senderName")

    if debounce_sec <= 0.05:
        return process_conversation_turn(
            chatid=chatid_clean,
            text=texto,
            message_ids=[msg_id] if msg_id else [],
            sender_name=sender_name,
            db_path=db_path,
        )

    with _BUFFER_LOCK:
        existing = _BUFFERS.get(chatid_clean)
        if existing:
            existing["parts"].append(texto)
            if msg_id:
                existing["ids"].append(msg_id)
            if sender_name:
                existing["sender_name"] = sender_name
            if existing.get("timer"):
                existing["timer"].cancel()
            t = threading.Timer(debounce_sec, _flush_buffer, args=(chatid_clean, db_path))
            t.daemon = True
            existing["timer"] = t
            t.start()
        else:
            t = threading.Timer(debounce_sec, _flush_buffer, args=(chatid_clean, db_path))
            t.daemon = True
            _BUFFERS[chatid_clean] = {
                "parts": [texto],
                "ids": [msg_id] if msg_id else [],
                "sender_name": sender_name,
                "timer": t,
            }
            t.start()

    return {
        "ok": True,
        "buffered": True,
        "chatid": chatid_clean,
        "debounce_seconds": debounce_sec,
    }
