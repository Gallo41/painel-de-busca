import html
import json
import os
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from app.database import (
    get_agent_conversation,
    get_agent_settings,
    get_lead,
    list_agent_messages,
    normalize_phone_digits,
    save_lead_prototype,
)
from app.services.ai_provider import call_llm_chat
from app.services.whatsapp_agent import FISCAL_KEYWORDS_REGEX, send_whatsapp_text

PROTOTYPES_BASE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "exports",
    "prototipos",
)


def _sanitize_non_fiscal_requirements(text: str) -> str:
    if not text:
        return ""
    cleaned = FISCAL_KEYWORDS_REGEX.sub("[escopo comercial sem módulo fiscal]", text)
    return cleaned.strip()


_NICHE_THEMES: Dict[str, Dict[str, str]] = {
    "saude_estetica": {
        "key": "saude_estetica",
        "label": "Saúde & Estética Editorial",
        "google_fonts_url": "https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap",
        "font_body": "'Plus Jakarta Sans', system-ui, sans-serif",
        "font_display": "'Instrument Serif', Georgia, serif",
        "palette_hint": "Fundo claro clínico (#F8FAFC), cards brancos (#FFFFFF) com bordas suaves e verde-petróleo/teal (#0F766E) nos botões e destaques.",
        "body_cls": "bg-[#F8FAFC] text-slate-900 antialiased",
        "banner_cls": "bg-teal-900 border-b border-teal-800 text-teal-50",
        "banner_accent_cls": "text-teal-200",
        "header_cls": "sticky top-0 z-30 backdrop-blur bg-white/95 border-b border-slate-200",
        "brand_cls": "text-slate-900",
        "brand_sub_cls": "text-slate-500",
        "hero_cls": "relative overflow-hidden py-16 md:py-24 bg-gradient-to-b from-teal-50/70 via-[#F8FAFC] to-white",
        "badge_cls": "bg-teal-50 border border-teal-200 text-teal-800",
        "h1_cls": "text-4xl md:text-5xl font-normal leading-tight text-slate-900 font-display",
        "h1_accent_cls": "text-teal-700 italic",
        "lead_p_cls": "text-lg text-slate-600 leading-relaxed",
        "btn_primary_cls": "bg-teal-700 hover:bg-teal-800 text-white shadow-lg shadow-teal-700/20",
        "btn_secondary_cls": "border border-slate-300 hover:border-teal-600 text-slate-700 bg-white",
        "card_cls": "bg-white border border-slate-200 shadow-sm",
        "card_divider_cls": "border-slate-200",
        "card_kicker_cls": "text-teal-700",
        "card_title_cls": "text-slate-900",
        "status_pill_cls": "bg-teal-50 text-teal-800 border border-teal-200",
        "card_list_cls": "text-slate-600",
        "check_cls": "bg-teal-100 text-teal-700",
        "card_btn_cls": "bg-teal-50 hover:bg-teal-100 text-teal-800 border border-teal-200",
        "section_alt_cls": "py-16 bg-white border-t border-slate-200",
        "diff_title_cls": "text-slate-900 font-display font-normal",
        "diff_card_cls": "p-6 rounded-2xl bg-[#F8FAFC] border border-slate-200",
        "diff_accent_cls": "text-teal-700",
        "diff_text_cls": "text-slate-600",
        "footer_cls": "py-10 bg-slate-100 border-t border-slate-200 text-slate-600",
        "sys_section_cls": "py-16 bg-teal-950 text-white",
        "sys_card_cls": "bg-teal-900/60 border border-teal-800 rounded-2xl p-6 shadow-xl",
        "sys_input_cls": "bg-teal-950 border-teal-700 text-white",
        "sys_accent_cls": "text-teal-300",
        "sys_btn_cls": "bg-teal-400 hover:bg-teal-300 text-teal-950",
        "cta_header": "Agendar pelo WhatsApp",
        "cta_primary": "Agendar Avaliação pelo WhatsApp",
        "cta_secondary": "Conhecer Especialidades",
        "card_kicker": "Atendimento Humanizado",
        "card_btn_label": "Verificar Horários Disponíveis",
        "hero_prefix": "Cuidado e acolhimento em",
        "hero_suffix": "com hora marcada e equipe especialista.",
        "bullet_1": "Agendamento sem espera direto pelo WhatsApp",
        "bullet_2": "Protocolos rigorosos de biossegurança e cuidado",
        "diff_1_title": "Atendimento Humanizado",
        "diff_1_desc": "Conversa direta com a recepção para tirar dúvidas, confirmar convênios e agendar no melhor horário.",
        "diff_2_title": "Confiança em {city}",
        "diff_2_desc": "Avaliação média de {rating_fmt} estrelas por pacientes atendidos na região.",
        "diff_3_title": "Horários Pontuais",
        "diff_3_desc": "Organização pensada para respeitar seu tempo do primeiro contato ao retorno.",
    },
    "juridico_corporativo": {
        "key": "juridico_corporativo",
        "label": "Jurídico & Corporativo Institucional",
        "google_fonts_url": "https://fonts.googleapis.com/css2?family=Libre+Baskerville:wght@400;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap",
        "font_body": "'Plus Jakarta Sans', system-ui, sans-serif",
        "font_display": "'Libre Baskerville', Georgia, serif",
        "palette_hint": "Azul-marinho profundo (#0B111E), cartões #111A2E com bordas discretas e dourado/âmbar (#D97706 / #F59E0B) para autoridade institucional.",
        "body_cls": "bg-[#0B111E] text-slate-100 antialiased",
        "banner_cls": "bg-slate-900 border-b border-amber-500/30 text-amber-100",
        "banner_accent_cls": "text-amber-300",
        "header_cls": "sticky top-0 z-30 backdrop-blur bg-[#0B111E]/90 border-b border-slate-800",
        "brand_cls": "text-white",
        "brand_sub_cls": "text-slate-400",
        "hero_cls": "relative overflow-hidden py-16 md:py-24 bg-gradient-to-b from-[#111A2E] via-[#0B111E] to-[#0B111E]",
        "badge_cls": "bg-amber-500/10 border border-amber-500/30 text-amber-300",
        "h1_cls": "text-3xl md:text-5xl font-bold leading-tight text-white font-display",
        "h1_accent_cls": "text-amber-400",
        "lead_p_cls": "text-lg text-slate-300 leading-relaxed",
        "btn_primary_cls": "bg-amber-500 hover:bg-amber-400 text-slate-950 shadow-lg shadow-amber-500/20",
        "btn_secondary_cls": "border border-slate-700 hover:border-amber-400/60 text-slate-200",
        "card_cls": "bg-[#111A2E] border border-amber-500/20 shadow-2xl",
        "card_divider_cls": "border-slate-800",
        "card_kicker_cls": "text-amber-400",
        "card_title_cls": "text-white",
        "status_pill_cls": "bg-amber-500/15 text-amber-300 border border-amber-500/30",
        "card_list_cls": "text-slate-300",
        "check_cls": "bg-amber-500/20 text-amber-300",
        "card_btn_cls": "bg-slate-900 hover:bg-slate-800 text-amber-300 border border-amber-500/30",
        "section_alt_cls": "py-16 bg-[#0E1525] border-t border-slate-800",
        "diff_title_cls": "text-white font-display",
        "diff_card_cls": "p-6 rounded-2xl bg-[#111A2E] border border-slate-800",
        "diff_accent_cls": "text-amber-400",
        "diff_text_cls": "text-slate-400",
        "footer_cls": "py-10 bg-[#080D17] border-t border-slate-900 text-slate-500",
        "sys_section_cls": "py-16 bg-[#111A2E] text-white border-t border-slate-800",
        "sys_card_cls": "bg-[#0B111E] border border-slate-800 rounded-2xl p-6 shadow-xl",
        "sys_input_cls": "bg-[#111A2E] border-slate-700 text-white",
        "sys_accent_cls": "text-amber-400",
        "sys_btn_cls": "bg-amber-500 hover:bg-amber-400 text-slate-950",
        "cta_header": "Falar com Especialista",
        "cta_primary": "Solicitar Análise do Caso no WhatsApp",
        "cta_secondary": "Áreas de Atuação",
        "card_kicker": "Atuação Estratégica",
        "card_btn_label": "Agendar Atendimento Sigiloso",
        "hero_prefix": "Orientação jurídica e estratégia em",
        "hero_suffix": "com sigilo, clareza e resposta ágil.",
        "bullet_1": "Triagem inicial objetiva direto pelo WhatsApp",
        "bullet_2": "Acompanhamento transparente em todas as etapas",
        "diff_1_title": "Atuação Estratégica",
        "diff_1_desc": "Análise criteriosa de cada situação com linguagem acessível e foco na melhor solução.",
        "diff_2_title": "Credibilidade em {city}",
        "diff_2_desc": "Nota {rating_fmt} no Google por clientes que valorizam segurança e comprometimento.",
        "diff_3_title": "Sigilo e Agilidade",
        "diff_3_desc": "Canal direto para envio prévio de dúvidas e agendamento de reunião presencial ou online.",
    },
    "imobiliario_arquitetura": {
        "key": "imobiliario_arquitetura",
        "label": "Imobiliário & Arquitetura Contemporânea",
        "google_fonts_url": "https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=Outfit:wght@500;600;700&display=swap",
        "font_body": "'IBM Plex Sans', system-ui, sans-serif",
        "font_display": "'Outfit', system-ui, sans-serif",
        "palette_hint": "Fundo pedra/areia quente (#F6F5F0), tipografia escura (#1C1917), cartões brancos nítidos e verde-floresta (#065F46) nos botões.",
        "body_cls": "bg-[#F6F5F0] text-stone-900 antialiased",
        "banner_cls": "bg-emerald-950 border-b border-emerald-900 text-emerald-100",
        "banner_accent_cls": "text-emerald-300",
        "header_cls": "sticky top-0 z-30 backdrop-blur bg-[#F6F5F0]/90 border-b border-stone-300",
        "brand_cls": "text-stone-900 font-display",
        "brand_sub_cls": "text-stone-500",
        "hero_cls": "relative overflow-hidden py-16 md:py-24 bg-gradient-to-b from-[#EDEBE2] via-[#F6F5F0] to-[#F6F5F0]",
        "badge_cls": "bg-emerald-900/10 border border-emerald-900/20 text-emerald-900",
        "h1_cls": "text-4xl md:text-5xl font-bold leading-tight text-stone-900 font-display",
        "h1_accent_cls": "text-emerald-800",
        "lead_p_cls": "text-lg text-stone-600 leading-relaxed",
        "btn_primary_cls": "bg-emerald-800 hover:bg-emerald-900 text-white shadow-lg shadow-emerald-900/20",
        "btn_secondary_cls": "border border-stone-400 hover:border-emerald-800 text-stone-800 bg-white/80",
        "card_cls": "bg-white border border-stone-200 shadow-sm",
        "card_divider_cls": "border-stone-200",
        "card_kicker_cls": "text-emerald-800",
        "card_title_cls": "text-stone-900",
        "status_pill_cls": "bg-emerald-50 text-emerald-800 border border-emerald-200",
        "card_list_cls": "text-stone-600",
        "check_cls": "bg-emerald-100 text-emerald-800",
        "card_btn_cls": "bg-stone-100 hover:bg-stone-200 text-emerald-900 border border-stone-300",
        "section_alt_cls": "py-16 bg-white border-t border-stone-200",
        "diff_title_cls": "text-stone-900 font-display",
        "diff_card_cls": "p-6 rounded-2xl bg-[#F6F5F0] border border-stone-200",
        "diff_accent_cls": "text-emerald-800",
        "diff_text_cls": "text-stone-600",
        "footer_cls": "py-10 bg-stone-200/70 border-t border-stone-300 text-stone-600",
        "sys_section_cls": "py-16 bg-stone-900 text-stone-100",
        "sys_card_cls": "bg-stone-800 border border-stone-700 rounded-2xl p-6 shadow-xl",
        "sys_input_cls": "bg-stone-900 border-stone-700 text-white",
        "sys_accent_cls": "text-emerald-400",
        "sys_btn_cls": "bg-emerald-500 hover:bg-emerald-400 text-stone-950",
        "cta_header": "Agendar Visita",
        "cta_primary": "Agendar Visita ou Consultoria no WhatsApp",
        "cta_secondary": "Ver Diferenciais",
        "card_kicker": "Curadoria na Região",
        "card_btn_label": "Solicitar Opções e Valores",
        "hero_prefix": "Projetos e oportunidades em",
        "hero_suffix": "com atendimento consultivo e segurança em cada detalhe.",
        "bullet_1": "Curadoria alinhada ao perfil e orçamento desejado",
        "bullet_2": "Agendamento rápido de visitas ou reuniões técnicas",
        "diff_1_title": "Atendimento Consultivo",
        "diff_1_desc": "Receba sugestões filtradas diretamente no WhatsApp sem perder tempo com opções fora do perfil.",
        "diff_2_title": "Reputação em {city}",
        "diff_2_desc": "Avaliação média de {rating_fmt} estrelas pelos clientes atendidos na cidade e região.",
        "diff_3_title": "Segurança Patrimonial",
        "diff_3_desc": "Acompanhamento transparente de prazos, documentação e viabilidade desde o primeiro contato.",
    },
    "servicos_locais_energia": {
        "key": "servicos_locais_energia",
        "label": "Craft Urbano & Serviços Locais",
        "google_fonts_url": "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Outfit:wght@600;700;800&display=swap",
        "font_body": "'Inter', system-ui, sans-serif",
        "font_display": "'Outfit', system-ui, sans-serif",
        "palette_hint": "Grafite urbano (#09090B), cartões #18181B com bordas #27272A e âmbar vibrante (#F59E0B) para energia e reserva imediata.",
        "body_cls": "bg-zinc-950 text-zinc-100 antialiased",
        "banner_cls": "bg-amber-950/90 border-b border-amber-500/30 text-amber-100",
        "banner_accent_cls": "text-amber-300",
        "header_cls": "sticky top-0 z-30 backdrop-blur bg-zinc-950/90 border-b border-zinc-800",
        "brand_cls": "text-white font-display",
        "brand_sub_cls": "text-zinc-400",
        "hero_cls": "relative overflow-hidden py-16 md:py-24 bg-gradient-to-b from-zinc-900 via-zinc-950 to-zinc-950",
        "badge_cls": "bg-amber-500/15 border border-amber-500/30 text-amber-300",
        "h1_cls": "text-4xl md:text-5xl font-extrabold leading-tight text-white font-display",
        "h1_accent_cls": "text-amber-400",
        "lead_p_cls": "text-lg text-zinc-300 leading-relaxed",
        "btn_primary_cls": "bg-amber-500 hover:bg-amber-400 text-zinc-950 shadow-lg shadow-amber-500/20",
        "btn_secondary_cls": "border border-zinc-700 hover:border-zinc-500 text-zinc-200",
        "card_cls": "bg-zinc-900 border border-zinc-800 shadow-2xl",
        "card_divider_cls": "border-zinc-800",
        "card_kicker_cls": "text-amber-400",
        "card_title_cls": "text-white",
        "status_pill_cls": "bg-amber-500/20 text-amber-300 border border-amber-500/30",
        "card_list_cls": "text-zinc-300",
        "check_cls": "bg-amber-500/20 text-amber-400",
        "card_btn_cls": "bg-zinc-800 hover:bg-zinc-700 text-amber-300 border border-zinc-700",
        "section_alt_cls": "py-16 bg-zinc-950 border-t border-zinc-900",
        "diff_title_cls": "text-white font-display",
        "diff_card_cls": "p-6 rounded-2xl bg-zinc-900 border border-zinc-800",
        "diff_accent_cls": "text-amber-400",
        "diff_text_cls": "text-zinc-400",
        "footer_cls": "py-10 bg-zinc-950 border-t border-zinc-900 text-zinc-500",
        "sys_section_cls": "py-16 bg-zinc-900 text-white border-t border-zinc-800",
        "sys_card_cls": "bg-zinc-950 border border-zinc-800 rounded-2xl p-6 shadow-xl",
        "sys_input_cls": "bg-zinc-900 border-zinc-700 text-white",
        "sys_accent_cls": "text-amber-400",
        "sys_btn_cls": "bg-amber-500 hover:bg-amber-400 text-zinc-950",
        "cta_header": "Chamar no WhatsApp",
        "cta_primary": "Reservar ou Pedir Orçamento no WhatsApp",
        "cta_secondary": "Ver Serviços e Estrutura",
        "card_kicker": "Atendimento Rápido",
        "card_btn_label": "Solicitar Atendimento Prioritário",
        "hero_prefix": "Qualidade e agilidade em",
        "hero_suffix": "com resposta rápida direto no WhatsApp.",
        "bullet_1": "Orçamento e reserva confirmados em minutos no celular",
        "bullet_2": "Equipe bem avaliada com foco no que você precisa hoje",
        "diff_1_title": "Agilidade no WhatsApp",
        "diff_1_desc": "Sem formulários longos: você chama e já resolve horário ou orçamento direto com a equipe.",
        "diff_2_title": "Confiança em {city}",
        "diff_2_desc": "Avaliação média de {rating_fmt} estrelas pelos clientes da região.",
        "diff_3_title": "Atendimento Sob Medida",
        "diff_3_desc": "Estrutura preparada para entregar qualidade, pontualidade e clareza no valor.",
    },
}


def resolve_niche_theme(category: str, niche_slug: str = "", scope_type: str = "") -> Dict[str, str]:
    """Seleciona direção visual, tipografia, paleta e vocabulário coerentes com o nicho do lead."""
    hay = f"{category} {niche_slug}".lower()
    if any(
        kw in hay
        for kw in (
            "odonto",
            "dent",
            "clínic",
            "clinic",
            "médic",
            "medic",
            "psico",
            "fisio",
            "estét",
            "estet",
            "saúde",
            "saude",
            "nutri",
            "veterin",
            "laborat",
            "fono",
            "quiro",
            "dermat",
            "oftalm",
        )
    ):
        key = "saude_estetica"
    elif any(
        kw in hay
        for kw in (
            "advoc",
            "advog",
            "juríd",
            "jurid",
            "contab",
            "consultor",
            "segur",
            "despachante",
            "cartório",
            "cartorio",
            "auditor",
        )
    ):
        key = "juridico_corporativo"
    elif any(
        kw in hay
        for kw in (
            "imobil",
            "corretor",
            "construtor",
            "arquit",
            "engenh",
            "planejad",
            "marcen",
            "móveis",
            "moveis",
            "paisag",
            "reforma",
            "empreend",
        )
    ):
        key = "imobiliario_arquitetura"
    else:
        key = "servicos_locais_energia"

    theme = dict(_NICHE_THEMES[key])
    theme["scope_type"] = scope_type or "LANDING_PAGE"
    return theme


def build_prototype_briefing(
    lead: Dict[str, Any],
    conv: Optional[Dict[str, Any]] = None,
    custom_instructions: Optional[str] = None,
    scope_override: Optional[str] = None,
) -> Dict[str, Any]:
    reqs = (conv or {}).get("collected_requirements") or {}
    scope_type = (
        scope_override
        or reqs.get("scope_code")
        or ("SISTEMA_SOB_MEDIDA" if lead.get("recommended_service") == "SISTEMA_COMPLEXO" else "LANDING_PAGE")
    )
    category_val = lead.get("category") or lead.get("niche_slug") or "Serviços Especializados"
    niche_theme = resolve_niche_theme(
        category=str(category_val),
        niche_slug=str(lead.get("niche_slug") or ""),
        scope_type=str(scope_type),
    )

    chat_requests: List[str] = []
    if conv and conv.get("id"):
        msgs = list_agent_messages(int(conv["id"]), limit=30)
        for m in msgs:
            if m.get("role") == "user" and m.get("content"):
                chat_requests.append(_sanitize_non_fiscal_requirements(m["content"]))

    if custom_instructions:
        chat_requests.append(_sanitize_non_fiscal_requirements(custom_instructions))

    return {
        "lead_id": lead.get("id"),
        "business_name": lead.get("title") or "Empresa Local",
        "category": category_val,
        "niche_slug": lead.get("niche_slug") or "",
        "city": lead.get("city") or "Sua Cidade",
        "state": lead.get("state") or "SP",
        "phone": lead.get("phone") or lead.get("whatsapp_clean") or "",
        "whatsapp_clean": normalize_phone_digits(lead.get("whatsapp_clean") or lead.get("phone") or ""),
        "address": lead.get("address") or "",
        "review_rating": float(lead.get("review_rating") or 4.9),
        "review_count": int(lead.get("review_count") or 48),
        "suggested_domain": lead.get("suggested_domain") or "",
        "primary_pain": lead.get("primary_pain") or "SEM_SITE",
        "pain_summary": lead.get("pain_summary") or "",
        "scope_type": scope_type,
        "niche_theme": niche_theme,
        "approved_price_text": (conv or {}).get("approved_price_text") or "",
        "client_requests": chat_requests,
        "fiscal_policy": "PROIBIDO incluir qualquer módulo fiscal (NF-e/NFC-e/impostos). Foco 100% comercial e operacional.",
    }


def _build_specialist_html_prototype(briefing: Dict[str, Any]) -> str:
    raw_name = str(briefing.get("business_name") or "Empresa")
    raw_category = str(briefing.get("category") or "Atendimento Especializado")
    raw_city = str(briefing.get("city") or "Sua Região")
    name = html.escape(raw_name)
    category = html.escape(raw_category)
    city = html.escape(raw_city)
    address = html.escape(str(briefing.get("address") or f"Atendimento em {city}"))
    rating = float(briefing.get("review_rating") or 4.9)
    rating_fmt = f"{rating:.1f}" if rating > 0 else "4.9"
    reviews = int(briefing.get("review_count") or 52)
    wa_digits = briefing.get("whatsapp_clean") or "5519999999999"
    domain = html.escape(str(briefing.get("suggested_domain") or ""))
    scope_type = str(briefing.get("scope_type") or "LANDING_PAGE")
    reqs_list = briefing.get("client_requests") or []
    reqs_summary = html.escape(" | ".join(reqs_list[-3:])) if reqs_list else "Captação rápida via WhatsApp e apresentação de autoridade"

    theme = briefing.get("niche_theme") or resolve_niche_theme(
        category=raw_category,
        niche_slug=str(briefing.get("niche_slug") or ""),
        scope_type=scope_type,
    )

    is_system = scope_type == "SISTEMA_SOB_MEDIDA"
    badge_label = "Sistema Comercial & Agendamento Online" if is_system else f"Referência em {city}"
    wa_header_msg = quote(f"Olá, vim pelo site da {raw_name} e gostaria de um atendimento!")
    wa_hero_msg = quote(f"Olá! Quero agendar ou pedir orçamento na {raw_name}.")

    diff_1_desc = html.escape(theme["diff_1_desc"].format(city=raw_city, rating_fmt=rating_fmt))
    diff_2_title = html.escape(theme["diff_2_title"].format(city=raw_city, rating_fmt=rating_fmt))
    diff_2_desc = html.escape(theme["diff_2_desc"].format(city=raw_city, rating_fmt=rating_fmt))
    diff_3_desc = html.escape(theme["diff_3_desc"].format(city=raw_city, rating_fmt=rating_fmt))

    system_module_html = ""
    if is_system:
        system_module_html = f"""
        <section id="agendamento" class="{theme['sys_section_cls']}">
          <div class="max-w-6xl mx-auto px-6">
            <div class="flex flex-col md:flex-row justify-between items-start md:items-center mb-10 gap-4">
              <div>
                <span class="px-3 py-1 rounded-full text-xs font-semibold border border-white/20 bg-white/10">
                  MÓDULO OPERACIONAL INTERATIVO (SEM ESCOPO FISCAL)
                </span>
                <h2 class="text-3xl font-bold mt-3 font-display">Simulador de Agendamento &amp; Painel de Pedidos</h2>
                <p class="opacity-80 mt-1">Fluxo integrado para o cliente escolher horário/serviço e cair pronto no WhatsApp da {name}.</p>
              </div>
            </div>
            <div class="grid md:grid-cols-2 gap-8">
              <div class="{theme['sys_card_cls']}">
                <h3 class="text-lg font-semibold mb-4 {theme['sys_accent_cls']}">1. Visão do Cliente (Auto-Agendamento)</h3>
                <div class="space-y-4">
                  <div>
                    <label for="sim-nome" class="block text-xs opacity-80 mb-1">Nome do Cliente</label>
                    <input id="sim-nome" type="text" placeholder="Ex: Marcos Silva" class="w-full px-4 py-2.5 rounded-lg border {theme['sys_input_cls']}"/>
                  </div>
                  <div>
                    <label for="sim-servico" class="block text-xs opacity-80 mb-1">Serviço Desejado</label>
                    <select id="sim-servico" class="w-full px-4 py-2.5 rounded-lg border {theme['sys_input_cls']}">
                      <option value="Atendimento Principal">Atendimento Principal ({category})</option>
                      <option value="Pacote Completo Premium">Pacote Completo Premium</option>
                      <option value="Avaliação / Orçamento Rápido">Avaliação / Orçamento Rápido</option>
                    </select>
                  </div>
                  <div class="grid grid-cols-2 gap-3">
                    <div>
                      <label for="sim-data" class="block text-xs opacity-80 mb-1">Dia Preferido</label>
                      <input id="sim-data" type="date" class="w-full px-3 py-2 rounded-lg border {theme['sys_input_cls']}"/>
                    </div>
                    <div>
                      <label for="sim-periodo" class="block text-xs opacity-80 mb-1">Período</label>
                      <select id="sim-periodo" class="w-full px-3 py-2 rounded-lg border {theme['sys_input_cls']}">
                        <option>Manhã (09h - 12h)</option>
                        <option>Tarde (14h - 18h)</option>
                      </select>
                    </div>
                  </div>
                  <button type="button" onclick="simularReserva()" class="w-full py-3 rounded-xl font-bold transition {theme['sys_btn_cls']}">
                    Testar Agendamento Instantâneo
                  </button>
                </div>
              </div>
              <div class="{theme['sys_card_cls']}">
                <h3 class="text-lg font-semibold mb-4 {theme['sys_accent_cls']}">2. Visão do Painel da {name}</h3>
                <div id="painel-reservas" class="space-y-3 text-sm">
                  <div class="p-3.5 rounded-xl bg-black/25 border border-white/10 flex justify-between items-center gap-3">
                    <div>
                      <div class="font-semibold">Cliente Exemplo #1</div>
                      <div class="text-xs opacity-75">Atendimento Principal • Hoje às 15:00</div>
                    </div>
                    <span class="px-2.5 py-1 rounded-full text-xs bg-white/10 font-medium">Confirmado via WhatsApp</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>
        """

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="niche-theme" content="{html.escape(theme['key'])}" />
  <title>{name} — {category} em {city}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="{html.escape(theme['google_fonts_url'])}" rel="stylesheet" />
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    body {{ font-family: {theme['font_body']}; }}
    .font-display {{ font-family: {theme['font_display']}; }}
  </style>
</head>
<body class="{theme['body_cls']}">
  <!-- Barra de Aviso do Protótipo Gerado por IA -->
  <div class="{theme['banner_cls']} px-4 py-2 text-xs flex flex-wrap justify-between items-center gap-2">
    <div>
      <strong>PROTÓTIPO IA PERSONALIZADO ({html.escape(theme['label'])}):</strong> {name} ({city}) • Escopo: <strong>{html.escape(scope_type)}</strong>
      {f'• Domínio sugerido: <u>{domain}</u>' if domain else ''}
    </div>
    <div class="{theme['banner_accent_cls']}">Solicitações aplicadas: {reqs_summary}</div>
  </div>

  <!-- Header -->
  <header class="{theme['header_cls']}">
    <div class="max-w-6xl mx-auto px-6 py-4 flex justify-between items-center gap-4">
      <div>
        <span class="text-xl font-bold tracking-tight {theme['brand_cls']}">{name}</span>
        <span class="hidden sm:inline-block ml-3 text-xs {theme['brand_sub_cls']}">{category} • {city}</span>
      </div>
      <a href="https://wa.me/{wa_digits}?text={wa_header_msg}"
         target="_blank" rel="noopener noreferrer"
         class="px-5 py-2.5 rounded-xl font-semibold text-sm transition {theme['btn_primary_cls']}">
        {html.escape(theme['cta_header'])}
      </a>
    </div>
  </header>

  <!-- Hero Section -->
  <section class="{theme['hero_cls']}">
    <div class="max-w-6xl mx-auto px-6 grid md:grid-cols-12 gap-10 items-center">
      <div class="md:col-span-7 space-y-6">
        <div class="inline-flex flex-wrap items-center gap-2 px-3.5 py-1.5 rounded-full text-xs font-semibold {theme['badge_cls']}">
          <span>★ {rating_fmt} no Google ({reviews}+ avaliações)</span>
          <span>•</span>
          <span>{badge_label}</span>
        </div>
        <h1 class="{theme['h1_cls']}">
          {html.escape(theme['hero_prefix'])} <span class="{theme['h1_accent_cls']}">{category}</span> em {city} {html.escape(theme['hero_suffix'])}
        </h1>
        <p class="{theme['lead_p_cls']}">
          Na <strong>{name}</strong> você encontra qualidade comprovada, resposta rápida pelo WhatsApp e atendimento sob medida para o que precisa hoje.
        </p>
        <div class="flex flex-wrap gap-4 pt-2">
          <a href="https://wa.me/{wa_digits}?text={wa_hero_msg}"
             target="_blank" rel="noopener noreferrer"
             class="px-7 py-4 rounded-2xl font-bold text-base transition {theme['btn_primary_cls']}">
            {html.escape(theme['cta_primary'])}
          </a>
          <a href="#diferenciais"
             class="px-6 py-4 rounded-2xl font-semibold text-base transition {theme['btn_secondary_cls']}">
            {html.escape(theme['cta_secondary'])}
          </a>
        </div>
      </div>
      <div class="md:col-span-5">
        <div class="{theme['card_cls']} p-7 rounded-3xl space-y-5">
          <div class="flex items-center justify-between border-b {theme['card_divider_cls']} pb-4 gap-3">
            <div>
              <div class="text-xs uppercase tracking-wider font-bold {theme['card_kicker_cls']}">{html.escape(theme['card_kicker'])}</div>
              <div class="text-lg font-bold mt-0.5 {theme['card_title_cls']}">{name}</div>
            </div>
            <span class="px-3 py-1 rounded-full text-xs font-semibold whitespace-nowrap shrink-0 {theme['status_pill_cls']}">Online Agora</span>
          </div>
          <ul class="space-y-3 text-sm {theme['card_list_cls']}">
            <li class="flex items-center gap-3">
              <span class="w-6 h-6 rounded-full flex-none flex items-center justify-center font-bold {theme['check_cls']}">✓</span>
              <span>{html.escape(theme['bullet_1'])}</span>
            </li>
            <li class="flex items-center gap-3">
              <span class="w-6 h-6 rounded-full flex-none flex items-center justify-center font-bold {theme['check_cls']}">✓</span>
              <span>{html.escape(theme['bullet_2'])}</span>
            </li>
            <li class="flex items-center gap-3">
              <span class="w-6 h-6 rounded-full flex-none flex items-center justify-center font-bold {theme['check_cls']}">✓</span>
              <span>Localização em {city}: {address}</span>
            </li>
          </ul>
          <a href="https://wa.me/{wa_digits}?text={wa_hero_msg}" target="_blank" rel="noopener noreferrer"
             class="block text-center w-full py-3.5 rounded-xl font-bold text-sm transition {theme['card_btn_cls']}">
            {html.escape(theme['card_btn_label'])}
          </a>
        </div>
      </div>
    </div>
  </section>

  {system_module_html}

  <!-- Diferenciais -->
  <section id="diferenciais" class="{theme['section_alt_cls']}">
    <div class="max-w-6xl mx-auto px-6">
      <h2 class="text-3xl font-bold text-center mb-12 {theme['diff_title_cls']}">Por que escolher a {name}?</h2>
      <div class="grid md:grid-cols-3 gap-6">
        <div class="{theme['diff_card_cls']}">
          <div class="font-bold text-lg mb-2 {theme['diff_accent_cls']}">{html.escape(theme['diff_1_title'])}</div>
          <p class="text-sm {theme['diff_text_cls']}">{diff_1_desc}</p>
        </div>
        <div class="{theme['diff_card_cls']}">
          <div class="font-bold text-lg mb-2 {theme['diff_accent_cls']}">{diff_2_title}</div>
          <p class="text-sm {theme['diff_text_cls']}">{diff_2_desc}</p>
        </div>
        <div class="{theme['diff_card_cls']}">
          <div class="font-bold text-lg mb-2 {theme['diff_accent_cls']}">{html.escape(theme['diff_3_title'])}</div>
          <p class="text-sm {theme['diff_text_cls']}">{diff_3_desc}</p>
        </div>
      </div>
    </div>
  </section>

  <!-- Footer -->
  <footer class="{theme['footer_cls']} text-center text-xs">
    <div class="max-w-6xl mx-auto px-6 flex flex-col sm:flex-row justify-between items-center gap-4">
      <div>© {name} — {city}. Todos os direitos reservados.</div>
      <div>Localização: {address}</div>
    </div>
  </footer>

  <script>
    function simularReserva() {{
      var nome = document.getElementById('sim-nome') ? document.getElementById('sim-nome').value.trim() || 'Novo Cliente' : 'Novo Cliente';
      var servico = document.getElementById('sim-servico') ? document.getElementById('sim-servico').value : 'Atendimento';
      var data = document.getElementById('sim-data') ? document.getElementById('sim-data').value || 'Próximo horário' : 'Próximo horário';
      var periodo = document.getElementById('sim-periodo') ? document.getElementById('sim-periodo').value : '';
      var painel = document.getElementById('painel-reservas');
      if (painel) {{
        var card = document.createElement('div');
        card.className = 'p-3.5 rounded-xl bg-black/30 border border-white/20 flex justify-between items-center gap-3';
        var left = document.createElement('div');
        var title = document.createElement('div');
        title.className = 'font-semibold';
        title.textContent = nome;
        var sub = document.createElement('div');
        sub.className = 'text-xs opacity-75';
        sub.textContent = servico + ' • ' + data + ' (' + periodo + ')';
        left.appendChild(title);
        left.appendChild(sub);
        var badge = document.createElement('span');
        badge.className = 'px-2.5 py-1 rounded-full text-xs bg-white/15 font-medium';
        badge.textContent = 'Novo no Painel';
        card.appendChild(left);
        card.appendChild(badge);
        painel.prepend(card);
      }}
    }}
  </script>
</body>
</html>"""


def generate_prototype_for_lead(
    lead_id: int,
    conversation_id: Optional[int] = None,
    custom_instructions: Optional[str] = None,
    scope_override: Optional[str] = None,
    notify_boss: bool = True,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Gera o protótipo navegável completo (LP ou Sistema Web sem escopo fiscal) para o lead:
    1. Monta o briefing com dados do Raio-X + solicitações da conversa no WhatsApp.
    2. Tenta sintetizar via IA configurada em `C:\\Projetos Soft\\Painel\\chave.env` (OpenRouter / NVIDIA / Gemini),
       com fallback imediato para o construtor especialista responsivo.
    3. Salva o HTML em `exports/prototipos/lead_<id>/index.html` e no banco SQLite (`lead_prototypes`).
    4. Envia aviso imediato para o Chefe no `+551999958516` para revisão antes de mandar ao cliente.
    """
    lead = get_lead(lead_id, db_path=db_path)
    if not lead:
        raise ValueError(f"Lead #{lead_id} não encontrado para geração de protótipo")

    conv = get_agent_conversation(conversation_id, db_path=db_path) if conversation_id else None
    briefing = build_prototype_briefing(
        lead=lead,
        conv=conv,
        custom_instructions=custom_instructions,
        scope_override=scope_override,
    )

    theme = briefing.get("niche_theme") or {}
    sys_prompt = (
        "Você é um Web Designer e Engenheiro Front-end Sênior especialista em páginas de alta conversão. "
        "Retorne APENAS um documento HTML5 completo (começando com <!DOCTYPE html> e usando TailwindCSS via CDN) "
        "para a empresa descrita no briefing. Nunca inclua recursos fiscais/tributários (NF-e/NFC-e/impostos). "
        f"Aplique rigorosamente a direção visual do nicho: {theme.get('label', 'Identidade sob medida')} — "
        f"paleta: {theme.get('palette_hint', '')}; fontes Google Fonts: {theme.get('google_fonts_url', '')}; "
        f"CTA principal: {theme.get('cta_primary', 'Chamar no WhatsApp')}."
    )
    user_prompt = f"Crie o HTML5 completo e responsivo para este briefing:\n{json.dumps(briefing, ensure_ascii=False)}"

    llm_html, provider_used = call_llm_chat(
        system_prompt=sys_prompt,
        messages=[{"role": "user", "content": user_prompt}],
        temperature=0.3,
        max_tokens=1800,
        timeout_sec=8.0,
    )

    if llm_html and "<html" in llm_html.lower() and "</html>" in llm_html.lower():
        # Extrai bloco HTML caso venha cercado por ```html
        m = re.search(r"(<!DOCTYPE html>.*?</html>|<html.*?</html>)", llm_html, flags=re.IGNORECASE | re.DOTALL)
        html_content = m.group(1) if m else llm_html
    else:
        html_content = _build_specialist_html_prototype(briefing)
        provider_used = f"{provider_used}+template_alta_conversao"

    slug = re.sub(r"[^a-z0-9]+", "-", (lead.get("title") or "empresa").lower()).strip("-") or f"lead-{lead_id}"
    lead_dir = os.path.join(PROTOTYPES_BASE_DIR, f"lead_{lead_id}_{slug}")
    os.makedirs(lead_dir, exist_ok=True)

    html_path = os.path.join(lead_dir, "index.html")
    briefing_path = os.path.join(lead_dir, "briefing.json")

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    with open(briefing_path, "w", encoding="utf-8") as f:
        json.dump(briefing, f, ensure_ascii=False, indent=2)

    saved = save_lead_prototype(
        lead_id=lead_id,
        conversation_id=conversation_id,
        scope_type=briefing["scope_type"],
        briefing=briefing,
        html_content=html_content,
        output_path=html_path,
        ai_provider_used=provider_used,
        status="ready",
        db_path=db_path,
    )

    preview_url = f"/api/agent/prototypes/{lead_id}/preview"
    saved["preview_url"] = preview_url

    if notify_boss:
        settings = get_agent_settings(db_path)
        boss_phone = normalize_phone_digits(settings.get("boss_phone") or "551999958516")
        msg_boss = (
            f"🚀 *[Protótipo IA Pronto - {lead.get('title')} ({lead.get('city')})]*\n"
            f"• *Escopo*: {briefing['scope_type']}\n"
            f"• *Motor*: {provider_used}\n"
            f"• *Preview no Painel*: http://127.0.0.1:8090{preview_url}\n"
            f"• *Arquivo Local*: `{html_path}`\n"
            f"Revise no Painel de Busca antes de enviar para o cliente!"
        )
        send_whatsapp_text(boss_phone, msg_boss, db_path=db_path)

    return saved
