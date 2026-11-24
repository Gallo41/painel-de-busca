import urllib.parse
from typing import Any, Dict, List, Optional

from app.database import get_lead, update_lead_xray_and_score, upsert_lead
from app.services.lead_scorer import score_and_classify_lead
from app.services.maps_scraper import normalize_whatsapp_br
from app.services.site_xray import run_full_xray_for_lead


def build_ready_report_for_lead(
    lead: Dict[str, Any],
    xray_data: Dict[str, Any],
    score_data: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Traduz todos os dados técnicos das 8 ferramentas em um Relatório Comercial Pronto,
    intuitivo e mastigado para o usuário bater o olho, saber o que vender e abordar em 1 clique.
    """
    title = (lead.get("title") or "Empresa").strip()
    city = (lead.get("city") or "sua cidade").strip()
    state = (lead.get("state") or "SP").strip()
    reviews = int(float(lead.get("review_count") or 0))
    rating = float(lead.get("review_rating") or 0.0)
    cnpj = (lead.get("cnpj") or "").strip()
    opened = (lead.get("opened_date") or "").strip()

    pain = score_data.get("primary_pain") or "SEM_SITE"
    service = score_data.get("recommended_service") or "SITE_NOVO"
    dom = xray_data.get("suggested_domain") or "empresa.com.br"
    dom_free = bool(xray_data.get("domain_available_br"))
    has_site = bool(xray_data.get("has_website"))
    is_social = bool(xray_data.get("is_social_only_url"))
    in_air = bool(xray_data.get("site_in_air"))
    has_ssl = bool(xray_data.get("has_ssl"))
    cms = xray_data.get("detected_cms") or "Sem Site"
    wb_last = xray_data.get("wayback_last_seen")
    wb_days = xray_data.get("wayback_days_since_update")

    reports = (xray_data.get("external_tools_links") or {}).get("embedded_reports") or {}
    whatcms_rep = reports.get("whatcms") or {}
    reg_rep = reports.get("registro_br") or {}
    missing_opps = whatcms_rep.get("missing_systems_opportunities") or []
    variations = [v.get("domain") for v in (reg_rep.get("variations") or []) if isinstance(v, dict) and v.get("domain")]

    # O que vender + Ticket sugerido
    if service == "SISTEMA_COMPLEXO" or pain == "OPORTUNIDADE_SISTEMA":
        what_to_sell = "Sistema Web Sob Medida (Agendamento / Portal / Catálogo) + Reforma"
        ticket_range = "R$ 1.800 a R$ 3.800"
        category_tab = "sistema"
    elif pain == "SITE_FORA_DO_AR" or service == "REFORMA_SITE":
        what_to_sell = "Reforma Urgente de Site + Hospedagem Segura (HTTPS)"
        ticket_range = "R$ 1.100 a R$ 2.000"
        category_tab = "reforma"
    else:
        what_to_sell = "Criação de Site Profissional / Landing Page + Domínio .com.br"
        ticket_range = "R$ 600 a R$ 1.500"
        category_tab = "site_novo"

    if lead.get("source") in ("casadosdados", "cnae_recem_abertas", "receita_cnpj_embutido"):
        category_tab = "recem_aberta"

    # Manchete clara
    if pain == "SITE_FORA_DO_AR":
        headline = f"URGENTE: O site cadastrado no Google Maps está FORA DO AR (perdendo clientes todos os dias)."
    elif not has_site:
        headline = f"NÃO TEM SITE PRÓPRIO no Google Maps ({reviews} avaliações) e o domínio {dom} está {'LIVRE' if dom_free else 'disponível em variação'}."
    elif is_social:
        headline = f"Usa apenas Link na Bio / Rede Social como site ({reviews} avaliações) — oportunidade pronta de Site Profissional."
    elif pain == "OPORTUNIDADE_SISTEMA":
        headline = f"Empresa consolidada ({reviews} avaliações, nota {rating:.1f}) com site {cms} básico sem sistema de agendamento/portal."
    else:
        headline = score_data.get("pain_summary") or "Oportunidade qualificada de modernização digital."

    # 4 Tópicos prontos traduzindo as 8 ferramentas
    bullet_maps_cnpj = (
        f"Nota {rating:.1f} ⭐ ({reviews} avaliações) em {city}-{state}"
        + (f" • CNPJ {cnpj}" if cnpj else "")
        + (f" • Aberta em {opened}" if opened else "")
    )

    if dom_free:
        bullet_domain = f"Domínio {dom} consta como LIVRE no Registro.br (consulta RDAP oficial)."
    else:
        bullet_domain = f"Domínio {dom} já está registrado no Registro.br."

    if not has_site:
        bullet_health = "Empresa não possui nenhum site cadastrado (100% invisível nas buscas orgânicas do Google)."
    elif is_social:
        bullet_health = f"Não tem site próprio: o link do Maps joga apenas para {cms} ({lead.get('website')})."
    elif not in_air:
        bullet_health = f"Site FORA DO AR ({lead.get('website')}) — erro confirmado de servidor/DNS."
    else:
        ssl_txt = "com HTTPS seguro" if has_ssl else "SEM cadeado HTTPS (aviso de 'Site Não Seguro' no navegador)"
        wb_txt = f" • Sem atualização no Web Archive há {wb_days} dias (desde {wb_last})" if wb_days else ""
        bullet_health = f"Site online ({ssl_txt}){wb_txt}."

    if not has_site or is_social:
        bullet_tech = "Precisa de estrutura completa: Página de Alta Conversão + Botão WhatsApp + Pixel de Anúncios."
    else:
        missing_txt = ", ".join(missing_opps[:2]) if missing_opps else "Modernização de layout mobile e conversão"
        bullet_tech = f"Tecnologia atual: {cms} • O que falta implementar: {missing_txt}."

    opp_score = int(score_data.get("opportunity_score") or lead.get("opportunity_score") or 80)
    urgency_badge = "🔥 Prioridade Máxima" if opp_score >= 85 else ("⚡ Alta Chance" if opp_score >= 70 else "📌 Oportunidade")

    return {
        "headline": headline,
        "executive_pitch": headline,
        "urgency_badge": urgency_badge,
        "what_to_sell": what_to_sell,
        "ticket_range": ticket_range,
        "category_tab": category_tab,
        "bullets": [
            {
                "icon": "📍",
                "label": "Presença no Google Maps & CNPJ",
                "status": "ok",
                "text": bullet_maps_cnpj,
            },
            {
                "icon": "🌐",
                "label": "Domínio Oficial (Registro.br)",
                "status": "opportunity" if dom_free else "neutral",
                "text": bullet_domain,
            },
            {
                "icon": "🩺",
                "label": "Saúde do Site & Histórico Web Archive",
                "status": "urgent" if (not has_site or not in_air) else ("warning" if not has_ssl else "ok"),
                "text": bullet_health,
            },
            {
                "icon": "⚙️",
                "label": "Tecnologia & Sistemas Faltantes",
                "status": "opportunity",
                "text": bullet_tech,
            },
        ],
        "missing_opportunities": missing_opps[:4],
    }


def build_executive_summary_report(leads: List[Dict[str, Any]], city: str = "") -> Dict[str, Any]:
    """Consolida os números do Relatório Executivo Pronto para exibição imediata no topo da página."""
    total = len(leads)
    city_label = (city or (leads[0].get("city") if leads else "Sua Região")).strip() or "Sua Região"
    need_new_site = sum(1 for l in leads if (not l.get("has_website")) or l.get("is_social_only_url"))
    site_down_or_broken = sum(
        1 for l in leads if l.get("primary_pain") in ("SITE_FORA_DO_AR", "SITE_AMADOR_ANTIGO")
    )
    need_complex_system = sum(
        1 for l in leads if l.get("recommended_service") == "SISTEMA_COMPLEXO" or l.get("primary_pain") == "OPORTUNIDADE_SISTEMA"
    )
    free_domains = sum(1 for l in leads if l.get("domain_available_br"))
    newly_opened = sum(
        1 for l in leads if l.get("source") in ("casadosdados", "cnae_recem_abertas", "receita_cnpj_embutido") or str(l.get("opened_date") or "").startswith(("2025", "2026"))
    )

    estimated_pipeline_min = (need_new_site * 1200) + (site_down_or_broken * 1800) + (need_complex_system * 3500)
    estimated_pipeline_max = (need_new_site * 2500) + (site_down_or_broken * 3500) + (need_complex_system * 8000)
    if estimated_pipeline_min == 0 and total > 0:
        estimated_pipeline_min = total * 1500
        estimated_pipeline_max = total * 3000

    min_fmt = f"{estimated_pipeline_min:,.0f}".replace(",", ".")
    max_fmt = f"{estimated_pipeline_max:,.0f}".replace(",", ".")

    return {
        "city": city_label,
        "headline": f"Relatório Pronto: {total} Clientes Qualificados em {city_label}",
        "subheadline": (
            f"Encontramos {need_new_site} empresas sem site próprio, {site_down_or_broken} precisando de reforma urgente "
            f"e {need_complex_system} com perfil para sistemas sob medida ({free_domains} com domínio .com.br livre)."
        ),
        "total_leads": total,
        "total_analyzed": total,
        "need_new_site": need_new_site,
        "site_down_or_broken": site_down_or_broken,
        "need_complex_system": need_complex_system,
        "free_domains_count": free_domains,
        "newly_opened_count": newly_opened,
        "estimated_pipeline_brl": estimated_pipeline_min,
        "estimated_ticket_potential": f"R$ {min_fmt} a R$ {max_fmt}",
    }


def generate_outreach_scripts(
    lead: Dict[str, Any],
    xray_data: Dict[str, Any],
    score_data: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Gera scripts de abordagem personalizados com o diagnóstico real do Raio-X para:
    - WhatsApp (com link 1-clique wa.me)
    - E-mail (Assunto + Corpo + link mailto:)
    - Instagram DM
    - Payload estruturado (`automation_payload`) pré-pronto para o futuro robô de automação de contato.
    """
    title = (lead.get("title") or "sua empresa").strip()
    city = (lead.get("city") or "sua cidade").strip()
    reviews = int(float(lead.get("review_count") or 0))
    rating = float(lead.get("review_rating") or 0.0)
    wpp_num = (lead.get("whatsapp_clean") or normalize_whatsapp_br(lead.get("phone") or "")).strip()
    first_email = ((lead.get("emails") or "").split(",")[0]).strip()
    instagram = (lead.get("instagram") or "").strip()

    pain = score_data.get("primary_pain") or "SEM_SITE"
    service = score_data.get("recommended_service") or "SITE_NOVO"
    dom = xray_data.get("suggested_domain") or "suaempresa.com.br"
    dom_free = bool(xray_data.get("domain_available_br"))
    cms = xray_data.get("detected_cms") or "Sem Site"

    if reviews >= 10:
        social_proof = f"encontrei vocês no Google aqui em {city} (vi que são super bem avaliados, com nota {rating:.1f}!)"
    elif reviews >= 3:
        social_proof = f"encontrei a empresa de vocês no Google Maps aqui em {city}"
    else:
        social_proof = f"encontrei a {title} no Google aqui em {city}"

    if pain == "SITE_FORA_DO_AR":
        wpp_msg = (
            f"Oi, tudo bem? Falo com alguém da {title}?\n\n"
            f"Fui olhar vocês no Google aqui em {city} e vi que o site tá fora do ar. "
            f"A gente é aqui da região e ajuda empresas com sites, ranqueamento no Google, tráfego pago, "
            f"artes pra redes sociais e também sistemas sob medida pra rotina interna.\n\n"
            f"Se quiserem ajuda pra colocar isso no ar ou melhorar a captação de clientes, me avisa por aqui."
        )
        email_subject = f"Aviso rápido: Site da {title} no Google Maps está fora do ar"
        ig_dm = (
            f"Oi pessoal da {title}, tudo bem? Vi no Google em {city} que o site de vocês tá fora do ar. "
            f"A gente aqui da região trabalha com sites, ranqueamento no Google, tráfego pago, artes e sistemas sob medida — "
            f"se quiserem ajuda pra resolver ou puxar mais clientes, só chamar."
        )
    elif pain in ("SEM_SITE", "DOMINIO_LIVRE"):
        wpp_msg = (
            f"Oi, tudo bem? É da {title}?\n\n"
            f"Vi vocês aqui no Google em {city} e passei pra trocar uma ideia rápida. "
            f"A gente é da região e ajuda empresas a crescer no digital — desde criar site/página, ranqueamento no Google, "
            f"tráfego pago e artes pra redes sociais até sistemas sob medida pra facilitar a rotina do dia a dia.\n\n"
            f"Hoje tem alguma dessas frentes que faria sentido melhorar aí na {title}?"
        )
        email_subject = f"Mais clientes e sistemas sob medida para {title} ({city})"
        ig_dm = (
            f"Oi pessoal da {title}, tudo bem? Vi vocês no Google em {city}. "
            f"A gente aqui da região ajuda empresas com site, ranqueamento no Google, tráfego pago, artes e sistemas sob medida — "
            f"tem alguma dessas frentes que vocês querem melhorar hoje?"
        )
    elif pain == "OPORTUNIDADE_SISTEMA" or service == "SISTEMA_COMPLEXO":
        wpp_msg = (
            f"Oi, tudo bem? É da {title}?\n\n"
            f"Vi vocês aqui no Google em {city} e passei pra trocar uma ideia rápida. "
            f"A gente é da região e ajuda empresas tanto criando sistemas sob medida pra agilizar a rotina interna "
            f"quanto na parte de atrair mais clientes (ranqueamento no Google, tráfego pago, site e artes pra redes sociais).\n\n"
            f"Hoje vocês estão precisando de uma força em alguma dessas frentes?"
        )
        email_subject = f"Sistemas sob medida e marketing digital para {title}"
        ig_dm = (
            f"Oi pessoal da {title}, tudo bem? Vi vocês no Google em {city}. "
            f"A gente cria sistemas sob medida pra agilizar a rotina interna e também cuida de site, ranqueamento no Google, "
            f"tráfego pago e artes — faz sentido trocarmos uma ideia rápida?"
        )
    else:
        wpp_msg = (
            f"Oi, tudo bem? É da {title}?\n\n"
            f"Vi vocês aqui no Google em {city} e passei pra trocar uma ideia rápida. "
            f"A gente é da região e ajuda empresas tanto a atrair mais clientes (ranqueamento no Google, tráfego pago, "
            f"site e artes pra redes sociais) quanto com sistemas sob medida pra necessidades específicas do dia a dia.\n\n"
            f"Hoje tem alguma dessas partes que faria sentido melhorar por aí?"
        )
        email_subject = f"Mais clientes no Google e sistemas sob medida para {title}"
        ig_dm = (
            f"Oi pessoal da {title}! Vi vocês aqui em {city}. "
            f"A gente ajuda empresas com site, ranqueamento no Google, tráfego pago, artes pra redes e sistemas sob medida pra rotina. "
            f"Alguma dessas frentes faz sentido aí hoje?"
        )

    email_body = (
        wpp_msg
        + "\n\nSe preferir, pode responder diretamente a este e-mail ou me chamar no WhatsApp.\n\nAtenciosamente,\nDesenvolvimento Web & Tecnologia"
    )

    wpp_url = (
        f"https://wa.me/{wpp_num}?text={urllib.parse.quote(wpp_msg)}"
        if wpp_num
        else ""
    )
    mailto_url = (
        f"mailto:{first_email}?subject={urllib.parse.quote(email_subject)}&body={urllib.parse.quote(email_body)}"
        if first_email
        else ""
    )

    channels_available: List[str] = []
    if wpp_num:
        channels_available.append("whatsapp")
    if first_email:
        channels_available.append("email")
    if instagram:
        channels_available.append("instagram")

    ready_report = build_ready_report_for_lead(lead, xray_data, score_data)

    hay_contab = f"{lead.get('niche_slug') or ''} {lead.get('category') or ''} {title}".lower()
    if any(k in hay_contab for k in ("contab", "contador", "auditor", "fiscal", "contábil")):
        wpp_research = (
            f"Oi, tudo bem? É da {title}?\n\n"
            f"Aqui é da região de {city} — a gente desenvolve sistemas e tá fazendo uma pesquisa rápida com escritórios de contabilidade "
            f"(não é venda não). Qual é hoje a maior dor de cabeça de vocês na rotina contábil ou na troca de documentos com os clientes?"
        )
    else:
        wpp_research = (
            f"Oi, tudo bem? É da {title}?\n\n"
            f"Tô fazendo uma pesquisa rápida com empresas aqui de {city} pra entender o que mais toma tempo na rotina ou no contato com clientes (sem venda nem compromisso). "
            f"O que mais dá trabalho aí no dia a dia?"
        )

    wpp_mvp = (
        f"Oi, tudo bem? Lembra que conversamos sobre a rotina da {title} aqui em {city}?\n\n"
        f"Montamos um software bem enxuto focado naquele gargalo que os escritórios da região comentaram. "
        f"Posso te mandar pra você ver se atende a necessidade de vocês e quanto faria sentido pagar por algo assim?"
    )

    return {
        "whatsapp": wpp_msg,
        "whatsapp_pesquisa": wpp_research,
        "whatsapp_mvp": wpp_mvp,
        "whatsapp_url": wpp_url,
        "email_subject": email_subject,
        "email_body": email_body,
        "mailto_url": mailto_url,
        "instagram_dm": ig_dm,
        "instagram_url": instagram,
        "ready_report": ready_report,
        "automation_payload": {
            "lead_title": title,
            "city": city,
            "whatsapp_number": wpp_num,
            "email": first_email,
            "instagram": instagram,
            "primary_pain": pain,
            "recommended_service": service,
            "opportunity_score": score_data.get("opportunity_score", 0),
            "suggested_domain": dom,
            "domain_available_br": dom_free,
            "channels_available": channels_available,
        },
    }


def process_and_save_lead(
    lead_dict: Dict[str, Any],
    run_xray: bool = True,
    skip_live_network: bool = False,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Pipeline completo para um lead:
    1. Normaliza WhatsApp e faz upsert no banco SQLite
    2. Executa o Raio-X das 8 ferramentas (`run_full_xray_for_lead`)
    3. Calcula o Score de Oportunidade (`score_and_classify_lead`)
    4. Gera os Scripts de Abordagem (`generate_outreach_scripts`)
    5. Atualiza o registro no SQLite e retorna o lead completo.
    """
    if not lead_dict.get("whatsapp_clean") and lead_dict.get("phone"):
        lead_dict["whatsapp_clean"] = normalize_whatsapp_br(lead_dict["phone"])

    lead_id = upsert_lead(lead_dict, db_path=db_path)

    if run_xray:
        xray = run_full_xray_for_lead(lead_dict, skip_live_network=skip_live_network)
        score = score_and_classify_lead(lead_dict, xray)
        scripts = generate_outreach_scripts(lead_dict, xray, score)
        update_lead_xray_and_score(lead_id, xray, score, scripts, db_path=db_path)

    return get_lead(lead_id, db_path=db_path) or {}


def process_leads_batch(
    raw_leads: List[Dict[str, Any]],
    run_xray: bool = True,
    force_skip_network: bool = False,
    max_workers: int = 12,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Processa muitos leads em paralelo (Raio-X real de rede: HTTP/SSL, Registro.br RDAP, Web Archive).
    Leads simulados (`sim_*`) nunca usam rede. Falhas individuais não derrubam o lote.
    """
    from concurrent.futures import ThreadPoolExecutor

    def _one(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        is_sim = str(raw.get("place_id") or "").startswith("sim_")
        try:
            return process_and_save_lead(
                raw,
                run_xray=run_xray,
                skip_live_network=force_skip_network or is_sim,
                db_path=db_path,
            )
        except Exception:
            try:
                return process_and_save_lead(raw, run_xray=run_xray, skip_live_network=True, db_path=db_path)
            except Exception:
                return None

    if not raw_leads:
        return []
    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(raw_leads)))) as pool:
        results = list(pool.map(_one, raw_leads))
    return [r for r in results if r]
