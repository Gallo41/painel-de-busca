"""
Detecção automática de interesse comercial + Handoff estruturado para o Antigravity.

Quando a IA percebe interesse real do cliente no WhatsApp:
1. Gera o protótipo HTML inicial (via `prototype_generator.generate_prototype_for_lead`).
2. Salva um escopo completo em Markdown em `exports/interessados/lead_<id>_<slug>/ESCOPO_PROJETO.md`
   pronto para abrir no Antigravity e continuar o design/desenvolvimento.
3. Marca `handoff_sent_at` e `handoff_scope_path` em `collected_requirements` (evita duplicidade).
4. Atualiza `lead_status` para `interessado` (sem rebaixar `fechado`).
5. Envia alerta consolidado ao CEO no WhatsApp com os caminhos e link de preview.
"""

import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.database import (
    get_agent_conversation,
    get_agent_settings,
    get_lead,
    list_agent_messages,
    normalize_phone_digits,
    update_agent_conversation,
    update_lead_management,
)

HANDOFFS_BASE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "exports",
    "interessados",
)

INTEREST_REGEX = re.compile(
    r"\b("
    r"tenho\s+interesse|me\s+interessa|me\s+interessei|fiquei\s+interessad[oa]|"
    r"quero\s+ver|pode\s+mandar|manda\s+a[ií]|manda\s+uma\s+proposta|manda\s+proposta|"
    r"manda\s+exemplos?|tem\s+exemplos?|portf[oó]lio|como\s+funciona|me\s+explica\s+melhor|"
    r"gostaria\s+de\s+saber|quero\s+saber\s+mais|queria\s+saber|faz\s+sentido|"
    r"t[ôo]\s+precisando|preciso\s+de\s+um\s+site|preciso\s+de\s+um\s+sistema|"
    r"quero\s+um\s+site|quero\s+um\s+sistema|quero\s+fazer|quero\s+melhorar|"
    r"vamos\s+conversar|bora\s+conversar|pode\s+ligar|pode\s+me\s+mandar|"
    r"faz\s+um\s+or[cç]amento|manda\s+or[cç]amento|quanto\s+custa|qual\s+o\s+valor|"
    r"qual\s+o\s+pre[cç]o|quanto\s+fica|sai\s+quanto|quanto\s+sai|valores|or[cç]amento"
    r")\b",
    re.IGNORECASE,
)

HARD_REFUSAL_REGEX = re.compile(
    r"\b("
    r"n[aã]o\s+tenho\s+interesse|sem\s+interesse|n[aã]o\s+quero|n[aã]o\s+preciso|"
    r"n[aã]o\s+obrigad[oa]|obrigad[oa]\s+mas\s+n[aã]o|agora\s+n[aã]o|j[aá]\s+temos|"
    r"para\s+de\s+mandar|n[aã]o\s+mande|bloquea|remover\s+meu\s+n[uú]mero|sair"
    r")\b",
    re.IGNORECASE,
)


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (value or "empresa").lower()).strip("-")
    return s[:48] or "empresa"


def detect_interest_signal(client_text: str) -> bool:
    """Retorna True se o texto indicar interesse comercial real sem recusa explícita."""
    text = (client_text or "").strip()
    if not text:
        return False
    if HARD_REFUSAL_REGEX.search(text):
        return False
    return bool(INTEREST_REGEX.search(text))


def should_trigger_handoff(
    client_text: str,
    conv: Dict[str, Any],
    has_fiscal: bool = False,
) -> bool:
    """Evita disparar handoff duplicado para a mesma conversa."""
    if has_fiscal:
        return False
    reqs = conv.get("collected_requirements") or {}
    if reqs.get("handoff_sent_at"):
        return False
    return detect_interest_signal(client_text)


def _scope_meta(scope_type: str) -> Dict[str, Any]:
    catalog = {
        "LANDING_PAGE": {
            "nome": "Landing Page de Alta Conversão",
            "faixa": "R$ 600 a R$ 1.200",
            "prazo": "3 a 5 dias úteis",
            "entregas": [
                "Hero com proposta de valor clara + CTA direto para WhatsApp",
                "Seção de serviços principais e diferenciais locais",
                "Prova social (avaliações Google Maps) e fotos/portfólio",
                "Localização integrada ao Google Maps + horário de atendimento",
                "SEO local básico + botão flutuante do WhatsApp + versão mobile-first",
            ],
        },
        "SITE_INSTITUCIONAL": {
            "nome": "Site Profissional Completo + Posicionamento Google",
            "faixa": "R$ 1.100 a R$ 2.000",
            "prazo": "5 a 8 dias úteis",
            "entregas": [
                "Página inicial orientada à conversão + páginas internas por serviço",
                "Catálogo/Portfólio com filtros simples e galeria visual",
                "Páginas/estrutura otimizadas para SEO local (cidade + serviço)",
                "Formulário de orçamento + CTA WhatsApp em pontos estratégicos",
                "Configuração HTTPS, domínio .com.br e rastreamento (Pixel/GA4)",
            ],
        },
        "SISTEMA_SOB_MEDIDA": {
            "nome": "Sistema Web / Painel Operacional e Agendamento (Sem Módulo Fiscal)",
            "faixa": "R$ 1.800 a R$ 3.800",
            "prazo": "7 a 15 dias úteis",
            "entregas": [
                "Painel administrativo responsivo com login (sem escopo fiscal/tributário)",
                "Cadastro e acompanhamento de clientes, pedidos ou agendamentos",
                "Fluxo de orçamento/reserva integrado ao WhatsApp",
                "Dashboard simples com status operacional e histórico",
                "Deploy web seguro + treinamento rápido da equipe",
            ],
        },
    }
    return catalog.get(scope_type, catalog["LANDING_PAGE"])


def build_antigravity_scope_markdown(
    lead: Dict[str, Any],
    conv: Optional[Dict[str, Any]],
    messages: List[Dict[str, Any]],
    scope_type: str,
    trigger_text: str,
    prototype_path: str,
    preview_url: str,
) -> str:
    """Gera o documento ESCOPO_PROJETO.md estruturado e pronto para abrir no Antigravity."""
    title = (lead.get("title") or f"Lead #{lead.get('id')}").strip()
    city = (lead.get("city") or "SP").strip()
    state = (lead.get("state") or "SP").strip()
    niche = (lead.get("niche_slug") or lead.get("category") or "geral").strip()
    phone = (lead.get("whatsapp_clean") or lead.get("phone") or "").strip()
    website = (lead.get("website") or "Sem site cadastrado").strip()
    domain = (lead.get("suggested_domain") or "").strip()
    domain_status = "Livre no Registro.br" if lead.get("domain_available_br") else "Verificar disponibilidade"
    rating = lead.get("review_rating") or 0
    reviews = lead.get("review_count") or 0
    pain = (lead.get("primary_pain") or "SEM_SITE").strip()
    pain_summary = (lead.get("pain_summary") or "Oportunidade de presença digital e captação no WhatsApp.").strip()
    instagram = (lead.get("instagram") or "Não encontrado").strip()

    meta = _scope_meta(scope_type)
    now_str = datetime.now(timezone.utc).astimezone().strftime("%d/%m/%Y %H:%M")

    convo_lines = []
    for m in messages[-20:]:
        who = "Cliente" if m.get("direction") == "inbound" else "IA/Gabriel"
        body = (m.get("content") or "").replace("\n", " ").strip()
        if body:
            convo_lines.append(f"- **{who}**: {body}")
    if not convo_lines and trigger_text:
        convo_lines.append(f"- **Cliente**: {trigger_text.strip()}")
    convo_block = "\n".join(convo_lines) if convo_lines else "- *(Sem histórico registrado ainda)*"

    deliverables = "\n".join(f"- [ ] {item}" for item in meta["entregas"])
    proto_rel = prototype_path.replace("\\", "/")

    return f"""# Escopo de Projeto (Interessado) — {title}

- **Data do handoff**: {now_str}
- **Lead ID**: `{lead.get('id')}` | **Conversa ID**: `{(conv or {}).get('id', '-')}`
- **Nicho**: `{niche}` ({lead.get('category') or 'Serviços Locais'})
- **Cidade**: {city} - {state}
- **WhatsApp**: `{phone}`
- **Avaliação Google**: {rating} estrelas ({reviews} avaliações)
- **Site atual**: {website}
- **Instagram**: {instagram}
- **Domínio sugerido**: `{domain or 'definir.com.br'}` ({domain_status})

---

## 1. Sinal de Interesse Detectado

> "{trigger_text.strip()}"

## 2. Diagnóstico do Raio-X

- **Dor principal**: `{pain}`
- **Resumo**: {pain_summary}
- **Serviço recomendado**: **{meta['nome']}** (`{scope_type}`)
- **Faixa de investimento sugerida**: {meta['faixa']}
- **Prazo médio**: {meta['prazo']}

## 3. Histórico Recente no WhatsApp

{convo_block}

## 4. Escopo Inicial Sugerido

{deliverables}

## 5. Rascunho de Protótipo Gerado

- **Arquivo HTML**: `{proto_rel}`
- **Preview local no Painel**: `http://127.0.0.1:8090{preview_url}`

## 6. Prompt Pronto para Abrir no Antigravity

```text
Quero evoluir o projeto do cliente "{title}" ({city}-{state}, nicho: {niche}).
Leia o protótipo inicial em {proto_rel} e este escopo.
Escopo alvo: {meta['nome']} (sem módulo fiscal/tributário).
Dor atual: {pain_summary}
Última mensagem do cliente: "{trigger_text.strip()}"
Monte uma versão visual caprichada, responsiva e pronta para apresentar ao cliente, destacando botão de WhatsApp e credibilidade local ({rating} estrelas, {reviews} avaliações).
```
"""


def create_antigravity_handoff(
    lead_id: int,
    conversation_id: Optional[int],
    trigger_text: str,
    scope_type: str = "LANDING_PAGE",
    notify_boss: bool = True,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Gera escopo Markdown + protótipo HTML rascunho e notifica o CEO no WhatsApp
    para abrir direto no Antigravity.
    """
    from app.services.prototype_generator import generate_prototype_for_lead
    from app.services.whatsapp_agent import send_whatsapp_text

    lead = get_lead(lead_id, db_path=db_path)
    if not lead:
        raise ValueError(f"Lead #{lead_id} não encontrado para handoff")

    conv = get_agent_conversation(conversation_id, db_path=db_path) if conversation_id else None
    messages = list_agent_messages(conversation_id, limit=30, db_path=db_path) if conversation_id else []

    proto = generate_prototype_for_lead(
        lead_id=lead_id,
        conversation_id=conversation_id,
        custom_instructions=trigger_text.strip(),
        scope_override=scope_type,
        notify_boss=False,
        db_path=db_path,
    )
    proto_path = proto.get("output_path") or ""
    preview_url = proto.get("preview_url") or f"/api/agent/prototypes/{lead_id}/preview"

    slug = _slugify(lead.get("title") or "empresa")
    folder = os.path.join(HANDOFFS_BASE_DIR, f"lead_{lead_id}_{slug}")
    os.makedirs(folder, exist_ok=True)
    scope_path = os.path.join(folder, "ESCOPO_PROJETO.md")

    md = build_antigravity_scope_markdown(
        lead=lead,
        conv=conv,
        messages=messages,
        scope_type=scope_type,
        trigger_text=trigger_text,
        prototype_path=proto_path,
        preview_url=preview_url,
    )
    with open(scope_path, "w", encoding="utf-8") as f:
        f.write(md)

    now_iso = datetime.now(timezone.utc).isoformat()
    if conversation_id:
        update_agent_conversation(
            conversation_id=conversation_id,
            collected_requirements={
                "interessado_detectado": True,
                "handoff_sent_at": now_iso,
                "handoff_scope_path": scope_path,
                "handoff_trigger_text": trigger_text.strip()[:300],
                "handoff_scope_type": scope_type,
            },
            db_path=db_path,
        )

    if lead.get("lead_status") not in ("fechado", "fazendo", "reuniao"):
        update_lead_management(lead_id, lead_status="respondeu", db_path=db_path)

    boss_notified = False
    if notify_boss:
        settings = get_agent_settings(db_path=db_path)
        boss_phone = normalize_phone_digits(settings.get("boss_phone") or "5519999958516")
        if boss_phone:
            meta = _scope_meta(scope_type)
            boss_msg = (
                f"🚀 *[LEAD INTERESSADO — Pronto pro Antigravity!]*\n"
                f"👤 *{lead.get('title')}* ({lead.get('city') or 'SP'})\n"
                f"💬 *Disse:* \"{trigger_text.strip()[:220]}\"\n"
                f"📦 *Escopo:* {meta['nome']} ({meta['faixa']})\n"
                f"📝 *Briefing:* {scope_path}\n"
                f"🌐 *Preview:* http://127.0.0.1:8090{preview_url}\n\n"
                f"📱 Se quiser assumir agora, é só responder o cliente no WhatsApp que a IA pausa sozinha."
            )
            send_whatsapp_text(boss_phone, boss_msg, db_path=db_path)
            boss_notified = True

    return {
        "lead_id": lead_id,
        "conversation_id": conversation_id,
        "scope_path": scope_path,
        "prototype_path": proto_path,
        "preview_url": preview_url,
        "scope_type": scope_type,
        "boss_notified": boss_notified,
        "created_at": now_iso,
    }


def list_antigravity_handoffs(limit: int = 30) -> List[Dict[str, Any]]:
    """Lista todos os pacotes ESCOPO_PROJETO.md já gerados em exports/interessados/."""
    if not os.path.isdir(HANDOFFS_BASE_DIR):
        return []
    entries: List[Dict[str, Any]] = []
    for name in os.listdir(HANDOFFS_BASE_DIR):
        folder = os.path.join(HANDOFFS_BASE_DIR, name)
        scope_file = os.path.join(folder, "ESCOPO_PROJETO.md")
        if not os.path.isdir(folder) or not os.path.isfile(scope_file):
            continue
        m = re.match(r"lead_(\d+)_", name)
        lead_id = int(m.group(1)) if m else None
        mtime = os.path.getmtime(scope_file)
        entries.append(
            {
                "folder": name,
                "lead_id": lead_id,
                "scope_path": scope_file,
                "preview_url": f"/api/agent/prototypes/{lead_id}/preview" if lead_id else None,
                "modified_at": datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat(),
            }
        )
    entries.sort(key=lambda x: x["modified_at"], reverse=True)
    return entries[:limit]
