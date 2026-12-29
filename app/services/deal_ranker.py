"""
Ranking de chance de fechamento, segmentação real por nicho e sugestão de preço por lead.

- `detect_segment`: reclassifica o nicho pelo nome/categoria (o `niche_slug` salvo no banco
  nem sempre reflete o negócio real: psicólogas caíram em "academias", construtoras em "imobiliárias").
- `score_close_chance`: nota 0-100 explicável (alcance, dor, capacidade de pagar, decisor, encaixe).
  É um ranking de prioridade, NÃO uma probabilidade calibrada.
- `suggest_price`: preço-alvo/piso/faixa por lead, sempre dentro das faixas oficiais do catálogo do agente.
- `rank_leads`, `group_by_segment`, `build_outreach_plan`: organização para a campanha de disparos.
"""

import csv
import re
import unicodedata
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Set

# ---------------------------------------------------------------------------
# Segmentos reais
# ---------------------------------------------------------------------------

# (slug, rótulo, regex, multiplicador de ticket, pontos de encaixe com a oferta "lotar o WhatsApp")
_SEGMENTS = [
    ("marcenaria_vidro", "Marcenarias, Marmorarias e Vidraçarias", r"marcenar|moveis\s+planejad|movelaria|marmorar|granito|vidracar|esquadria", 1.08, 8),
    ("arquitetura_solar", "Arquitetura, Engenharia e Energia Solar", r"arquitet|energia\s+solar|fotovolta|placa\s+solar", 1.12, 8),
    ("educacao", "Escolas de Idiomas, Cursos e Autoescolas", r"escola\s+de\s+idioma|curso\s+de\s+ingles|autoescola|auto\s*escola|formacao\s+de\s+condutor|curso\s+profissional", 1.00, 8),
    ("gastronomia_eventos", "Restaurantes, Buffets e Eventos", r"restaurante|buffet|espaco\s+(?:de|para)\s+evento|chacara\s+para\s+evento|pizzaria|churrascaria", 0.95, 7),
    ("construtoras", "Construtoras e Engenharia", r"constru|incorporad|engenharia|empreendimento|loteamento|\bobras?\b", 1.10, 4),
    ("imobiliarias", "Imobiliárias e Corretores", r"imobili|corretor|corretora|\bimoveis\b", 1.05, 5),
    ("contabilidade", "Contabilidade e Consultoria", r"contab|contador|auditor|assessoria fiscal|bpo financeiro", 1.05, 8),
    ("advocacia", "Advocacia e Jurídico", r"advoca|advog|juridic|\bdireito\b", 1.08, 6),
    ("automotivo", "Oficinas e Estética Automotiva", r"estetic\w*\s+automot|oficina|mecanic|auto\s*center|autocenter|auto\s*eletric|automot|funilar|martelinho|polimento|lava\s*jato|lavajato|troca\s+de\s+oleo|alinhamento|car\s*detail", 1.00, 8),
    ("climatizacao_reparos", "Climatização, Dedetização e Reparos", r"ar[\s-]*condicionado|climatiz|refrigerac|dedetiz|desentup|assistencia\s+tecnica|manutencao\s+de\s+ar", 0.95, 8),
    ("odontologia", "Odontologia", r"dent|odonto|ortodon|implante|sorriso", 1.10, 8),
    ("psicologia", "Psicologia e Terapias", r"psic|psi(?=\W|$)|terapeut|psicanal", 0.85, 7),
    ("estetica", "Estética e Dermatologia", r"estetic|harmoniza|dermato|cosmet|beleza|depila|botox", 1.10, 8),
    ("veterinaria", "Veterinária e Pet", r"veterin|\bpet\b|petshop", 1.00, 6),
    ("academias", "Academias e Studios", r"academia|crossfit|fitness|muscula", 0.95, 6),
    ("fisio_pilates", "Fisioterapia e Pilates", r"fisio|pilates|reabilit|quiropra|osteopat", 0.95, 7),
    ("saude", "Clínicas e Saúde Geral", r"medic|clinic|saude|nutri|cardio|oftalm|consultorio", 1.00, 6),
]
_OTHER_SEGMENT = ("outros", "Outros Segmentos", 0.90, 3)
_SEGMENT_META = {s[0]: {"label": s[1], "ticket": s[3], "fit": s[4]} for s in _SEGMENTS}
_SEGMENT_META[_OTHER_SEGMENT[0]] = {"label": _OTHER_SEGMENT[1], "ticket": _OTHER_SEGMENT[2], "fit": _OTHER_SEGMENT[3]}
_SEGMENT_REGEX = [(s[0], re.compile(s[2])) for s in _SEGMENTS]

HEALTH_EXCLUDED_SEGMENTS = ("odontologia", "saude", "psicologia", "fisio_pilates", "estetica")
LOCAL_SERVICES_SEGMENTS = ("automotivo", "climatizacao_reparos")
NEW_CAMPAIGN_SEGMENTS = ("veterinaria", "arquitetura_solar", "gastronomia_eventos", "marcenaria_vidro", "educacao")

_HIGH_TICKET_SEGMENTS = {"odontologia", "advocacia", "construtoras", "estetica", "contabilidade", "marcenaria_vidro", "arquitetura_solar"}
_COMPLEX_NEED_SEGMENTS = {"odontologia", "veterinaria", "advocacia", "construtoras", "imobiliarias", "saude", "contabilidade", "automotivo", "climatizacao_reparos", "educacao", "gastronomia_eventos", "arquitetura_solar"}

_INSTITUTION_REGEX = re.compile(
    r"\.gov\.br|\.edu\.br|prefeitura|universidade|faculdade|\bunimep\b|posto de saude|\bupa\b|santa casa|\bubs\b",
    re.IGNORECASE,
)
_PERSONAL_BRAND_REGEX = re.compile(
    r"^(dr|dra|doutor|doutora|psicologo|psicologa|fisioterapeuta|nutricionista|advogado|advogada|dentista)\b",
    re.IGNORECASE,
)
_BIG_ORG_REGEX = re.compile(r"\b(grupo|rede|hospital|franquia|holding)\b", re.IGNORECASE)

SCOPE_SHORT = {
    "LANDING_PAGE": "Landing Page",
    "SITE_INSTITUCIONAL": "Site Completo",
    "SISTEMA_SOB_MEDIDA": "Sistema",
}

_TIER_LABELS = {
    "A": "Disparar primeiro",
    "B": "Segunda leva",
    "C": "Terceira leva",
    "D": "Baixa prioridade",
    "EXCLUIDO": "Não abordar",
}


def _norm(text: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(c for c in raw if not unicodedata.combining(c)).lower().strip()


def detect_segment(lead: Dict[str, Any]) -> Dict[str, str]:
    """Segmento real do negócio: nome/categoria primeiro, `niche_slug` só como último recurso."""
    haystack = f"{_norm(lead.get('title'))} {_norm(lead.get('category'))}"
    for slug, rx in _SEGMENT_REGEX:
        if rx.search(haystack):
            return {"slug": slug, "label": _SEGMENT_META[slug]["label"]}
    # 2ª passada: perfil/site (ex.: instagram.com/valfreitaspsi)
    social = f"{_norm(lead.get('instagram'))} {_norm(lead.get('website'))}"
    social = re.sub(r"https?://(www\.)?|[?&].*$", " ", social)
    for slug, rx in _SEGMENT_REGEX:
        if rx.search(social):
            return {"slug": slug, "label": _SEGMENT_META[slug]["label"]}
    slug_text = _norm(lead.get("niche_slug")).replace("-", " ")
    for slug, rx in _SEGMENT_REGEX:
        if rx.search(slug_text):
            # "Dr./Dra." num nicho de academia/pilates é profissional de saúde, não academia
            if slug in ("academias", "fisio_pilates") and re.match(r"^(dr|dra|doutor|doutora)\b", _norm(lead.get("title"))):
                return {"slug": "saude", "label": _SEGMENT_META["saude"]["label"]}
            return {"slug": slug, "label": _SEGMENT_META[slug]["label"]}
    return {"slug": _OTHER_SEGMENT[0], "label": _OTHER_SEGMENT[1]}


# ---------------------------------------------------------------------------
# Canal de contato
# ---------------------------------------------------------------------------


def normalize_phone(lead: Dict[str, Any]) -> str:
    digits = re.sub(r"\D", "", str(lead.get("whatsapp_clean") or lead.get("phone") or ""))
    if len(digits) in (10, 11):
        digits = "55" + digits
    return digits


def contact_channel(lead: Dict[str, Any]) -> str:
    """
    'whatsapp' só para celular (DDD + 9 dígitos). Fixo com `whatsapp_clean` preenchido
    (comum no banco) NÃO conta: a mensagem não chega a ninguém.
    """
    digits = normalize_phone(lead)
    if len(digits) == 13 and digits.startswith("55") and digits[4] == "9":
        return "whatsapp"
    if digits:
        return "telefone"
    if lead.get("instagram"):
        return "instagram"
    if lead.get("emails"):
        return "email"
    return "nenhum"


# ---------------------------------------------------------------------------
# Chance de fechar
# ---------------------------------------------------------------------------

_PAIN_POINTS = {
    "SITE_FORA_DO_AR": (30, "Site fora do ar: perde cliente hoje"),
    "DOMINIO_LIVRE": (28, "Usa só rede social e o domínio está livre"),
    "SEM_SITE": (26, "Sem site próprio"),
    "SITE_AMADOR_ANTIGO": (22, "Site antigo/fraco"),
    "OPORTUNIDADE_SISTEMA": (12, "Já tem site: venda é upgrade/sistema"),
}

_REACH_POINTS = {"whatsapp": 26, "telefone": 6, "instagram": 8, "email": 8, "nenhum": 0}
_REACH_LABEL = {
    "whatsapp": "Celular com WhatsApp direto",
    "telefone": "Só telefone fixo (recepção)",
    "instagram": "Só Instagram (DM)",
    "email": "Só e-mail",
    "nenhum": "Sem canal de contato",
}


def _reviews(lead: Dict[str, Any]) -> int:
    try:
        return int(float(lead.get("review_count") or 0))
    except (TypeError, ValueError):
        return 0


_TIER_CUTS = [("A", 82), ("B", 68), ("C", 54), ("D", 0)]


def _tier_for(score: int) -> str:
    for tier, minimum in _TIER_CUTS:
        if score >= minimum:
            return tier
    return "D"


def is_institution(lead: Dict[str, Any]) -> bool:
    return bool(_INSTITUTION_REGEX.search(f"{_norm(lead.get('title'))} {_norm(lead.get('website'))}"))


def score_close_chance(lead: Dict[str, Any]) -> Dict[str, Any]:
    flags: List[str] = []
    channel = contact_channel(lead)

    if lead.get("lead_status") == "nao_fazer":
        return {"score": 0, "tier": "EXCLUIDO", "tier_label": _TIER_LABELS["EXCLUIDO"], "channel": channel,
                "factors": [], "flags": ["DESCARTADO_MANUALMENTE"]}
    if str(lead.get("place_id") or "").startswith("sim_") or lead.get("source") == "cnae_recem_abertas":
        return {"score": 0, "tier": "EXCLUIDO", "tier_label": _TIER_LABELS["EXCLUIDO"], "channel": channel,
                "factors": [], "flags": ["LEAD_SIMULADO"]}
    if is_institution(lead):
        return {"score": 0, "tier": "EXCLUIDO", "tier_label": _TIER_LABELS["EXCLUIDO"], "channel": channel,
                "factors": [], "flags": ["INSTITUICAO_PUBLICA_OU_ENSINO"]}

    factors: List[Dict[str, Any]] = []

    # 1) Alcance (máx 30)
    reach = _REACH_POINTS[channel]
    factors.append({"label": _REACH_LABEL[channel], "points": reach})
    if channel in ("whatsapp", "telefone") and (lead.get("instagram") or lead.get("emails")):
        factors.append({"label": "Segundo ponto de contato (Instagram/e-mail)", "points": 4})

    # 2) Dor / urgência (máx 30)
    pain_pts, pain_label = _PAIN_POINTS.get(lead.get("primary_pain") or "", (10, "Dor não classificada"))
    if lead.get("primary_pain") == "SEM_SITE" and lead.get("domain_available_br"):
        pain_pts += 2
        pain_label += " (domínio livre)"
    factors.append({"label": pain_label, "points": pain_pts})

    # 3) Capacidade de pagar / prova social (máx 20)
    reviews = _reviews(lead)
    if reviews >= 100:
        cap = 20
    elif reviews >= 40:
        cap = 17
    elif reviews >= 15:
        cap = 12
    elif reviews >= 5:
        cap = 7
    else:
        cap = 3
    factors.append({"label": f"Negócio estabelecido ({reviews} avaliações)", "points": cap})

    # 4) Decisor acessível (máx 12)
    title = _norm(lead.get("title"))
    if _BIG_ORG_REGEX.search(title) or reviews >= 300:
        decisor, dlabel = 2, "Estrutura grande: decisão lenta"
    elif _PERSONAL_BRAND_REGEX.search(title):
        decisor, dlabel = 12, "Profissional autônomo: decide sozinho"
    else:
        decisor, dlabel = 7, "Pequena empresa/clínica"
    factors.append({"label": dlabel, "points": decisor})

    # 5) Encaixe do nicho com a oferta (máx 8)
    seg = detect_segment(lead)
    factors.append({"label": f"Encaixe do nicho ({seg['label']})", "points": _SEGMENT_META[seg["slug"]]["fit"]})

    score = max(0, min(100, sum(f["points"] for f in factors)))
    tier = _tier_for(score)
    if lead.get("lead_status") in ("fazendo", "fechado"):
        flags.append("EM_ANDAMENTO")
    if channel != "whatsapp":
        flags.append("SEM_WHATSAPP_DIRETO")
    return {"score": score, "tier": tier, "tier_label": _TIER_LABELS[tier], "channel": channel,
            "factors": factors, "flags": flags}


# ---------------------------------------------------------------------------
# Preço
# ---------------------------------------------------------------------------


def _catalog() -> Dict[str, Dict[str, Any]]:
    # import tardio: whatsapp_agent também importa este módulo
    from app.services.whatsapp_agent import CATALOGO_SOLUCOES

    return CATALOGO_SOLUCOES


def _band_reais(faixa_preco: str) -> tuple:
    nums = [int(n.replace(".", "")) for n in re.findall(r"R\$\s*([\d.]+)", faixa_preco)]
    return nums[0], nums[1]


def _fmt_reais(reais: int) -> str:
    return "R$ " + f"{int(reais):,}".replace(",", ".")


def _size_factor(reviews: int) -> float:
    if reviews >= 200:
        return 1.12
    if reviews >= 100:
        return 1.06
    if reviews >= 40:
        return 1.00
    if reviews >= 15:
        return 0.93
    if reviews >= 5:
        return 0.87
    return 0.82


def pick_scope(lead: Dict[str, Any]) -> str:
    seg = detect_segment(lead)["slug"]
    reviews = _reviews(lead)
    service = lead.get("recommended_service") or ""
    pain = lead.get("primary_pain") or ""

    if service == "SISTEMA_COMPLEXO" or pain == "OPORTUNIDADE_SISTEMA":
        if reviews >= 40 or (seg in _COMPLEX_NEED_SEGMENTS and reviews >= 15):
            return "SISTEMA_SOB_MEDIDA"
        return "SITE_INSTITUCIONAL"
    if service == "REFORMA_SITE":
        return "SITE_INSTITUCIONAL"
    if reviews >= 60 or (seg in _HIGH_TICKET_SEGMENTS and reviews >= 25):
        return "SITE_INSTITUCIONAL"
    return "LANDING_PAGE"


def suggest_price(lead: Dict[str, Any], scope_type: Optional[str] = None, complex_request: bool = False) -> Dict[str, Any]:
    """Preço-alvo por lead dentro da faixa oficial do escopo (nunca inventa fora do catálogo)."""
    catalog = _catalog()
    scope = scope_type if scope_type in catalog else pick_scope(lead)
    sol = catalog[scope]
    band_min, band_max = _band_reais(sol["faixa_preco"])
    anchor = sol["preco_sugerido_cents"] / 100.0

    seg = detect_segment(lead)
    factor = _SEGMENT_META[seg["slug"]]["ticket"] * _size_factor(_reviews(lead))
    if complex_request:
        factor *= 1.15
    raw = anchor * factor
    alvo = int(round(raw / 50.0) * 50 - 10)
    alvo = max(band_min + 90, min(band_max - 10, alvo))

    piso = max(10, int(round(alvo * 0.75 / 10.0) * 10))
    faixa_min = max(band_min, int(round(alvo * 0.8 / 100.0) * 100))
    faixa_max = min(band_max, int(round(alvo * 1.3 / 100.0) * 100))
    if faixa_max <= alvo:
        faixa_max = band_max
    parcela = int(round(alvo / 3.0))

    return {
        "scope_type": scope,
        "scope_name": sol["nome"],
        "prazo": sol["prazo_medio"],
        "piso_cents": piso * 100,
        "alvo_cents": alvo * 100,
        "faixa_min_cents": faixa_min * 100,
        "faixa_max_cents": faixa_max * 100,
        "faixa_text": f"{_fmt_reais(faixa_min)} a {_fmt_reais(faixa_max)}",
        "alvo_text": _fmt_reais(alvo),
        "piso_text": _fmt_reais(piso),
        "condicao": f"{_fmt_reais(alvo)} à vista ou 3x sem juros (~{_fmt_reais(parcela)}/mês)",
        "justificativa": (
            f"{seg['label']} (ticket x{_SEGMENT_META[seg['slug']]['ticket']:.2f}) e porte de "
            f"{_reviews(lead)} avaliações; escopo {sol['nome']}."
        ),
    }


# ---------------------------------------------------------------------------
# Ranking, grupos e plano de disparo
# ---------------------------------------------------------------------------


def rank_leads(leads: Iterable[Dict[str, Any]], contacted_lead_ids: Optional[Set[int]] = None) -> List[Dict[str, Any]]:
    contacted_lead_ids = contacted_lead_ids or set()
    items: List[Dict[str, Any]] = []
    for lead in leads:
        items.append({
            "lead": lead,
            "segment": detect_segment(lead),
            "close_chance": score_close_chance(lead),
            "price": suggest_price(lead),
        })

    def sort_key(it: Dict[str, Any]):
        lead = it["lead"]
        return (-it["close_chance"]["score"], -_reviews(lead), int(lead.get("id") or 0))

    items.sort(key=sort_key)

    seen_phones: Set[str] = set()
    for it in items:
        cc = it["close_chance"]
        lead = it["lead"]
        phone = normalize_phone(lead)
        if cc["tier"] != "EXCLUIDO" and phone:
            if phone in seen_phones:
                cc["flags"].append("TELEFONE_DUPLICADO")
            seen_phones.add(phone)
        if lead.get("id") in contacted_lead_ids:
            cc["flags"].append("JA_NA_FILA")
        blocking = {"TELEFONE_DUPLICADO", "JA_NA_FILA", "EM_ANDAMENTO", "DESCARTADO_MANUALMENTE", "INSTITUICAO_PUBLICA_OU_ENSINO", "LEAD_SIMULADO"}
        it["outreach_ready"] = (
            cc["channel"] == "whatsapp" and cc["tier"] != "EXCLUIDO" and not (blocking & set(cc["flags"]))
        )

    # excluídos sempre no fim, mantendo a ordem relativa
    items.sort(key=lambda it: it["close_chance"]["tier"] == "EXCLUIDO")
    for pos, it in enumerate(items, start=1):
        it["rank"] = pos
    return items


def group_by_segment(ranked: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    buckets: Dict[str, Dict[str, Any]] = {}
    for it in ranked:
        seg = it["segment"]
        b = buckets.setdefault(seg["slug"], {"slug": seg["slug"], "label": seg["label"], "leads": []})
        b["leads"].append(it)

    groups: List[Dict[str, Any]] = []
    for b in buckets.values():
        b["leads"].sort(key=lambda it: (it["close_chance"]["tier"] == "EXCLUIDO", it["rank"]))
        valid = [x for x in b["leads"] if x["close_chance"]["tier"] != "EXCLUIDO"]
        b["total"] = len(b["leads"])
        b["ready"] = sum(1 for x in b["leads"] if x["outreach_ready"])
        b["tier_a"] = sum(1 for x in valid if x["close_chance"]["tier"] == "A")
        b["avg_score"] = round(sum(x["close_chance"]["score"] for x in valid) / len(valid), 1) if valid else 0.0
        groups.append(b)

    groups.sort(key=lambda g: (-g["leads"][0]["close_chance"]["score"], -g["tier_a"], -g["avg_score"]))
    return groups


def build_outreach_plan(
    ranked: List[Dict[str, Any]],
    per_day: int = 20,
    start_date: Optional[date] = None,
    tiers: Optional[Iterable[str]] = None,
) -> List[Dict[str, Any]]:
    """Fatia os leads prontos (celular, sem duplicata) em dias de disparo, melhores primeiro."""
    allowed = set(tiers) if tiers else None
    ready = [
        it for it in ranked
        if it["outreach_ready"] and (allowed is None or it["close_chance"]["tier"] in allowed)
    ]
    per_day = max(1, per_day)
    plan: List[Dict[str, Any]] = []
    current = start_date
    for i in range(0, len(ready), per_day):
        day_date = None
        if current is not None:
            while current.weekday() >= 5:  # pula sábado/domingo
                current += timedelta(days=1)
            day_date = current.isoformat()
            current += timedelta(days=1)
        plan.append({"day": len(plan) + 1, "date": day_date, "leads": ready[i:i + per_day]})
    return plan


_PAIN_LABELS = {
    "SITE_FORA_DO_AR": "Site fora do ar",
    "DOMINIO_LIVRE": "Só rede social (domínio livre)",
    "SEM_SITE": "Sem site",
    "SITE_AMADOR_ANTIGO": "Site antigo/fraco",
    "OPORTUNIDADE_SISTEMA": "Já tem site (upgrade/sistema)",
}

METHODOLOGY: Dict[str, Any] = {
    "components": [
        {"key": "alcance", "label": "Alcance", "max_points": 30,
         "description": "Celular com WhatsApp direto vale 26 pts; telefone fixo só 6 (cai na recepção). +4 se houver Instagram ou e-mail."},
        {"key": "dor", "label": "Dor / urgência", "max_points": 30,
         "description": "Site fora do ar 30, só rede social 28, sem site 26 (+2 com domínio livre), site antigo 22, já tem site 12."},
        {"key": "capacidade", "label": "Capacidade de pagar", "max_points": 20,
         "description": "Pelas avaliações no Google: 100+ = 20, 40+ = 17, 15+ = 12, 5+ = 7, menos = 3."},
        {"key": "decisor", "label": "Decisor acessível", "max_points": 12,
         "description": "Profissional autônomo (Dr./Dra./Psicóloga...) decide sozinho = 12; clínica pequena 7; estrutura grande 2."},
        {"key": "encaixe", "label": "Encaixe do nicho", "max_points": 8,
         "description": "Quão bem a oferta 'lotar o WhatsApp de clientes particulares' serve ao nicho (odontologia/estética 8, construtoras 4)."},
    ],
    "tiers": [
        {"tier": t, "min_score": m, "label": _TIER_LABELS[t]} for t, m in _TIER_CUTS
    ],
    "exclusions": [
        "Leads simulados/demonstração", "Instituições públicas e de ensino (.gov.br, .edu.br, UNIMEP)",
        "Descartados manualmente (Não fazer)",
    ],
    "price": (
        "Âncora do escopo no catálogo do agente × ticket do nicho × porte (avaliações), sempre dentro da faixa "
        "oficial. Piso interno = 75% do alvo. Faixa para o cliente = 80% a 130% do alvo."
    ),
    "disclaimer": "A nota ordena prioridade de abordagem; não é probabilidade calibrada de fechar.",
}


def build_analytics(ranked: List[Dict[str, Any]], plan: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Agregados prontos para gráficos do painel de análise."""
    valid = [r for r in ranked if r["close_chance"]["tier"] != "EXCLUIDO"]
    ready = [r for r in ranked if r["outreach_ready"]]

    def alvo(it: Dict[str, Any]) -> int:
        return int(it["price"]["alvo_cents"])

    histogram = []
    for start in range(0, 100, 10):
        end = start + 10
        in_bin = [r for r in valid if start <= r["close_chance"]["score"] < end or (start == 90 and r["close_chance"]["score"] == 100)]
        histogram.append({
            "from": start, "to": end - 1 if start < 90 else 100, "count": len(in_bin),
            "tiers": {t: sum(1 for r in in_bin if r["close_chance"]["tier"] == t) for t in "ABCD"},
        })

    funnel = [
        {"key": "total", "label": "Leads na base", "count": len(ranked)},
        {"key": "valid", "label": "Abordáveis (sem excluídos)", "count": len(valid)},
        {"key": "contact", "label": "Com algum canal de contato", "count": sum(1 for r in valid if r["close_chance"]["channel"] != "nenhum")},
        {"key": "whatsapp", "label": "Com celular/WhatsApp direto", "count": sum(1 for r in valid if r["close_chance"]["channel"] == "whatsapp")},
        {"key": "ready", "label": "Prontos para disparo", "count": len(ready)},
        {"key": "tier_a", "label": "Prontos e tier A", "count": sum(1 for r in ready if r["close_chance"]["tier"] == "A")},
    ]

    by_pain = []
    for pain in list(_PAIN_LABELS) + [None]:
        rows = [r for r in valid if (r["lead"].get("primary_pain") or None) == pain] if pain else [
            r for r in valid if (r["lead"].get("primary_pain") or "") not in _PAIN_LABELS
        ]
        if rows:
            by_pain.append({
                "pain": pain or "OUTRA", "label": _PAIN_LABELS.get(pain or "", "Não classificada"),
                "count": len(rows), "avg_score": round(sum(r["close_chance"]["score"] for r in rows) / len(rows), 1),
            })

    by_segment = []
    for g in group_by_segment(ranked):
        rows = [x for x in g["leads"] if x["close_chance"]["tier"] != "EXCLUIDO"]
        if not rows:
            continue
        prices = [alvo(x) for x in rows]
        rdy = [x for x in rows if x["outreach_ready"]]
        by_segment.append({
            "slug": g["slug"], "label": g["label"], "total": len(rows), "ready": len(rdy),
            "tier_a": g["tier_a"], "avg_score": g["avg_score"],
            "avg_price_cents": int(sum(prices) / len(prices)), "min_price_cents": min(prices), "max_price_cents": max(prices),
            "ready_value_cents": sum(alvo(x) for x in rdy),
        })

    pipeline = {
        "ready_value_cents": sum(alvo(r) for r in ready),
        "tier_a_value_cents": sum(alvo(r) for r in ready if r["close_chance"]["tier"] == "A"),
        "by_tier": {t: {"count": sum(1 for r in ready if r["close_chance"]["tier"] == t),
                        "value_cents": sum(alvo(r) for r in ready if r["close_chance"]["tier"] == t)} for t in "ABCD"},
    }

    reach: Dict[str, int] = {}
    for r in valid:
        ch = r["close_chance"]["channel"]
        reach[ch] = reach.get(ch, 0) + 1

    plan_days = [
        {"day": d["day"], "date": d["date"], "count": len(d["leads"]),
         "value_cents": sum(alvo(x) for x in d["leads"]),
         "tiers": {t: sum(1 for x in d["leads"] if x["close_chance"]["tier"] == t) for t in "ABCD"}}
        for d in plan
    ]

    return {
        "score_histogram": histogram, "funnel": funnel, "by_pain": by_pain, "by_segment": by_segment,
        "pipeline": pipeline, "reach": reach, "plan_days": plan_days, "methodology": METHODOLOGY,
    }


def compact_item(it: Dict[str, Any]) -> Dict[str, Any]:
    """Versão enxuta (JSON-friendly) de um item ranqueado para a API."""
    lead, cc = it["lead"], it["close_chance"]
    return {
        "rank": it["rank"],
        "lead_id": lead.get("id"),
        "title": lead.get("title"),
        "city": lead.get("city"),
        "whatsapp": normalize_phone(lead),
        "segment": it["segment"],
        "primary_pain": lead.get("primary_pain"),
        "review_count": _reviews(lead),
        "tier": cc["tier"],
        "tier_label": cc["tier_label"],
        "score": cc["score"],
        "channel": cc["channel"],
        "flags": cc["flags"],
        "factors": cc["factors"],
        "outreach_ready": it["outreach_ready"],
        "price": it["price"],
    }


# ---------------------------------------------------------------------------
# Preparo de Fila em Lote (Semi-automático, nunca envia sem aprovação humana)
# ---------------------------------------------------------------------------


def _is_no_website_lead(lead: Dict[str, Any]) -> bool:
    website = (lead.get("website") or "").strip()
    return (not bool(lead.get("has_website"))) or (not website)


def prepare_queue_batch(
    day: int = 1,
    per_day: int = 10,
    segment: Optional[str] = None,
    segments: Optional[Iterable[str]] = None,
    exclude_segments: Optional[Iterable[str]] = None,
    tiers: Optional[Iterable[str]] = None,
    only_missing_to_target: bool = False,
    only_no_website: bool = False,
    include_landline_fallback: bool = False,
    accounting_research_quota: int = 0,
    mode: Optional[str] = None,
    scheduled_for: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Prepara um lote de leads elegíveis (`outreach_ready`) na fila `outreach_queue` com
    `status='ready'`. Não dispara mensagens: aguarda confirmação na aba Agente & Fila.
    Quando `accounting_research_quota > 0` (ex: 3 em lote de 10), combina em cada dia:
      - (per_day - quota) leads dos nichos liberados para divulgação multi-serviço
      - (quota) escritórios de contabilidade com o script sutil de pesquisa de dor contábil
    """
    from app.database import (
        _extract_local_day,
        br_phone_variants,
        enqueue_outreach,
        get_agent_settings,
        list_leads,
        list_outreach_queue,
        normalize_agent_mode,
    )

    settings = get_agent_settings(db_path=db_path)
    effective_mode = normalize_agent_mode(
        mode or settings.get("agent_mode"),
        default="venda_comercial",
    )

    explicit_scheduled = _extract_local_day(scheduled_for) if scheduled_for else None

    queue = list_outreach_queue(limit=100000, db_path=db_path)
    ready_items = [
        q for q in queue
        if q.get("status") == "ready"
        and q.get("channel") == "whatsapp"
        and (not explicit_scheduled or q.get("queue_day") == explicit_scheduled)
    ]
    ready_now = len(ready_items)
    per_day = max(1, min(100, int(per_day or 10)))
    acc_quota = max(0, min(per_day, int(accounting_research_quota or 0)))

    allowed_segments = {str(s).strip().lower() for s in (segments or []) if str(s).strip()}
    blocked_segments = {str(s).strip().lower() for s in (exclude_segments or []) if str(s).strip()}

    if only_missing_to_target:
        needed = max(0, per_day - ready_now)
        if needed == 0:
            return {
                "enqueued_count": 0,
                "queue_ids": [],
                "lead_ids": [],
                "ready_in_queue": ready_now,
                "already_full": True,
                "day": day,
                "scheduled_for": explicit_scheduled,
            }
    else:
        needed = per_day

    queued_lead_ids: Set[int] = {int(q["lead_id"]) for q in queue if q.get("lead_id")}
    queued_phones: Set[str] = set()
    for q in queue:
        if q.get("recipient"):
            queued_phones.update(br_phone_variants(str(q["recipient"])))

    leads = list_leads(limit=100000, db_path=db_path)
    ranked = rank_leads(leads, contacted_lead_ids=queued_lead_ids)
    allowed_tiers = [t.upper() for t in (tiers or ("A", "B", "C", "D"))]
    blocking = {
        "TELEFONE_DUPLICADO",
        "JA_NA_FILA",
        "EM_ANDAMENTO",
        "DESCARTADO_MANUALMENTE",
        "INSTITUICAO_PUBLICA_OU_ENSINO",
        "LEAD_SIMULADO",
    }

    def _eligible_ordered(items_pool: List[Dict[str, Any]], allow_landline: bool) -> List[Dict[str, Any]]:
        mob = [
            r for r in items_pool
            if r["outreach_ready"] and r["close_chance"]["tier"] in set(allowed_tiers)
        ]
        if not allow_landline:
            return mob
        land = [
            r for r in items_pool
            if (not r["outreach_ready"])
            and r["close_chance"]["channel"] == "telefone"
            and r["close_chance"]["tier"] != "EXCLUIDO"
            and r["close_chance"]["tier"] in set(allowed_tiers)
            and not (blocking & set(r["close_chance"]["flags"]))
        ]
        return mob + land

    if acc_quota > 0 and not segment:
        non_acc_raw = [
            r for r in ranked
            if r["segment"]["slug"] != "contabilidade"
            and r["segment"]["slug"] not in blocked_segments
            and (not allowed_segments or r["segment"]["slug"] in allowed_segments)
            and (not only_no_website or _is_no_website_lead(r["lead"]))
        ]
        # Contabilidades: prioriza primeiro as sem site com celular direto, depois as demais com celular direto, depois fixo
        acc_no_site = [r for r in ranked if r["segment"]["slug"] == "contabilidade" and _is_no_website_lead(r["lead"])]
        acc_with_site = [r for r in ranked if r["segment"]["slug"] == "contabilidade" and not _is_no_website_lead(r["lead"])]

        site_candidates = _eligible_ordered(non_acc_raw, allow_landline=include_landline_fallback)
        acc_candidates = (
            _eligible_ordered(acc_no_site, allow_landline=False)
            + _eligible_ordered(acc_with_site, allow_landline=False)
            + (
                [r for r in _eligible_ordered(acc_no_site, allow_landline=True) if r["close_chance"]["channel"] == "telefone"]
                if include_landline_fallback
                else []
            )
        )
        for a in acc_candidates:
            a["_use_research_script"] = True

        site_per_day = max(0, per_day - acc_quota)
        combined_ready = []
        s_idx, a_idx = 0, 0
        while s_idx < len(site_candidates) or a_idx < len(acc_candidates):
            day_chunk = []
            while len(day_chunk) < site_per_day and s_idx < len(site_candidates):
                day_chunk.append(site_candidates[s_idx])
                s_idx += 1
            while len(day_chunk) < per_day and a_idx < len(acc_candidates):
                day_chunk.append(acc_candidates[a_idx])
                a_idx += 1
            while len(day_chunk) < per_day and s_idx < len(site_candidates):
                day_chunk.append(site_candidates[s_idx])
                s_idx += 1
            if not day_chunk:
                break
            combined_ready.extend(day_chunk)

        plan = []
        cur_date = date.today() + timedelta(days=1)
        for i in range(0, len(combined_ready), per_day):
            while cur_date.weekday() >= 5:
                cur_date += timedelta(days=1)
            plan.append({
                "day": len(plan) + 1,
                "date": cur_date.isoformat(),
                "leads": combined_ready[i:i + per_day],
            })
            cur_date += timedelta(days=1)
    else:
        pool = [
            r for r in ranked
            if (not segment or r["segment"]["slug"] == segment)
            and r["segment"]["slug"] not in blocked_segments
            and (not allowed_segments or r["segment"]["slug"] in allowed_segments)
            and (not only_no_website or _is_no_website_lead(r["lead"]))
        ]
        if include_landline_fallback or only_no_website:
            combined_ready = _eligible_ordered(pool, allow_landline=True)
            plan = []
            cur_date = date.today() + timedelta(days=1)
            for i in range(0, len(combined_ready), per_day):
                while cur_date.weekday() >= 5:
                    cur_date += timedelta(days=1)
                plan.append({
                    "day": len(plan) + 1,
                    "date": cur_date.isoformat(),
                    "leads": combined_ready[i:i + per_day],
                })
                cur_date += timedelta(days=1)
        else:
            plan = build_outreach_plan(
                pool,
                per_day=per_day,
                start_date=date.today() + timedelta(days=1),
                tiers=allowed_tiers,
            )
            combined_ready = [
                r for r in pool
                if r["outreach_ready"] and r["close_chance"]["tier"] in set(allowed_tiers)
            ]

    if only_missing_to_target:
        candidates = combined_ready
        scheduled_for_out = explicit_scheduled or date.today().isoformat()
    elif 1 <= day <= len(plan):
        candidates = plan[day - 1]["leads"]
        scheduled_for_out = explicit_scheduled or plan[day - 1]["date"]
    else:
        candidates = []
        scheduled_for_out = explicit_scheduled

    queue_ids: List[int] = []
    lead_ids: List[int] = []
    for it in candidates:
        if len(queue_ids) >= needed:
            break
        lead = it["lead"]
        phone = normalize_phone(lead)
        variants = set(br_phone_variants(phone))
        if not phone or variants.intersection(queued_phones):
            continue

        scripts = lead.get("outreach_scripts") or {}
        if not isinstance(scripts, dict):
            scripts = {}
        title = (lead.get("title") or "sua empresa").strip()
        city = (lead.get("city") or "sua região").strip()
        use_research_script = bool(it.get("_use_research_script")) or effective_mode == "pesquisa_dor"
        if use_research_script:
            body = (scripts.get("whatsapp_pesquisa") or "").strip()
            if not body:
                body = (
                    f"Oi, tudo bem? É da {title}?\n\n"
                    f"Aqui é da região de {city} — a gente desenvolve sistemas e tá fazendo uma pesquisa rápida "
                    f"com escritórios de contabilidade (não é venda não). Qual é hoje a maior dor de cabeça "
                    f"de vocês na rotina contábil ou na troca de documentos com os clientes?"
                )
        elif effective_mode == "validacao_mvp":
            body = (scripts.get("whatsapp_mvp") or "").strip()
            if not body:
                body = (
                    f"Oi, tudo bem? Lembra que conversamos sobre a rotina da {title}?\n\n"
                    f"Montamos uma primeira versão simples focada naquele gargalo. Posso te mostrar pra você me "
                    f"dizer se atende vocês e quanto pagaria por algo assim?"
                )
        else:
            body = (scripts.get("whatsapp") or "").strip()
            if not body:
                body = (
                    f"Oi, tudo bem? É da {title}?\n\n"
                    f"Vi vocês aqui no Google em {city} e passei pra trocar uma ideia rápida. "
                    f"A gente é da região e ajuda empresas a crescer no digital — desde criar site/página, ranqueamento no Google, "
                    f"tráfego pago e artes pra redes sociais até sistemas sob medida pra facilitar a rotina do dia a dia.\n\n"
                    f"Hoje tem alguma dessas frentes que faria sentido melhorar aí na {title}?"
                )

        diag_ctx = dict(scripts.get("automation_payload") or {})
        diag_ctx["agent_mode"] = effective_mode
        diag_ctx["campaign_track"] = (
            "pesquisa_contabilidade"
            if use_research_script
            else ("venda_site_sem_site" if only_no_website else "divulgacao_servicos_completo")
        )
        diag_ctx.setdefault("primary_pain", lead.get("primary_pain"))
        diag_ctx.setdefault("recommended_service", lead.get("recommended_service"))
        diag_ctx.setdefault("opportunity_score", lead.get("opportunity_score"))
        diag_ctx["ranking"] = {
            "rank": it["rank"],
            "tier": it["close_chance"]["tier"],
            "score": it["close_chance"]["score"],
            "segment": it["segment"]["label"],
            "price_alvo": it["price"]["alvo_text"],
            "price_faixa": it["price"]["faixa_text"],
        }

        qid = enqueue_outreach(
            lead_id=int(lead["id"]),
            channel="whatsapp",
            recipient=phone,
            subject="",
            message_body=body,
            diagnostic_context=diag_ctx,
            scheduled_for=scheduled_for_out,
            db_path=db_path,
        )
        queue_ids.append(qid)
        lead_ids.append(int(lead["id"]))
        queued_phones.update(variants)

    return {
        "enqueued_count": len(queue_ids),
        "queue_ids": queue_ids,
        "lead_ids": lead_ids,
        "ready_in_queue": ready_now + len(queue_ids),
        "already_full": False,
        "day": day,
        "scheduled_for": scheduled_for_out,
        "mode": effective_mode,
    }


def auto_replenish_queue(db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Se `auto_prepare_queue` estiver ativo nas configurações, completa a fila de aprovação
    até `auto_prepare_batch_size` (padrão 10: 7 serviços locais/automotivo + 3 contabilidade pesquisa)
    com os melhores leads ainda não abordados.
    """
    from app.database import get_agent_settings

    settings = get_agent_settings(db_path=db_path)
    if not settings.get("auto_prepare_queue", True):
        return {"enabled": False, "enqueued_count": 0}
    batch_size = int(settings.get("auto_prepare_batch_size") or 10)
    mode = settings.get("agent_mode") or "apenas_disparo"
    is_dispatch_only = mode == "apenas_disparo"
    acc_quota = 3 if (is_dispatch_only and batch_size >= 5) else 0
    res = prepare_queue_batch(
        day=1,
        per_day=batch_size,
        only_missing_to_target=True,
        only_no_website=False,
        include_landline_fallback=False,
        segments=list(LOCAL_SERVICES_SEGMENTS) if is_dispatch_only else None,
        exclude_segments=list(HEALTH_EXCLUDED_SEGMENTS) if is_dispatch_only else None,
        accounting_research_quota=acc_quota,
        mode=mode,
        db_path=db_path,
    )
    res["enabled"] = True
    return res


# ---------------------------------------------------------------------------
# Exportações
# ---------------------------------------------------------------------------

_CSV_FIELDS = [
    "rank", "tier", "chance", "segmento", "nome", "cidade", "whatsapp", "canal", "dor", "avaliacoes",
    "escopo", "preco_alvo", "preco_piso", "faixa_para_cliente", "pronto_para_disparo", "alertas", "id",
]


def export_ranking_csv(ranked: List[Dict[str, Any]], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=_CSV_FIELDS, delimiter=";")
        writer.writeheader()
        for it in ranked:
            lead, cc, pr = it["lead"], it["close_chance"], it["price"]
            writer.writerow({
                "rank": it["rank"], "tier": cc["tier"], "chance": cc["score"], "segmento": it["segment"]["label"],
                "nome": lead.get("title"), "cidade": lead.get("city"), "whatsapp": normalize_phone(lead),
                "canal": cc["channel"], "dor": lead.get("primary_pain"), "avaliacoes": _reviews(lead),
                "escopo": pr["scope_name"], "preco_alvo": pr["alvo_text"], "preco_piso": pr["piso_text"],
                "faixa_para_cliente": pr["faixa_text"], "pronto_para_disparo": "sim" if it["outreach_ready"] else "nao",
                "alertas": ",".join(cc["flags"]), "id": lead.get("id"),
            })


def _cell(value: Any) -> str:
    return str(value if value is not None else "").replace("|", "/").replace("\n", " ")


def render_markdown_report(ranked: List[Dict[str, Any]], groups: List[Dict[str, Any]], plan: List[Dict[str, Any]], top_per_group: int = 10) -> str:
    valid = [r for r in ranked if r["close_chance"]["tier"] != "EXCLUIDO"]
    tiers = {t: sum(1 for r in valid if r["close_chance"]["tier"] == t) for t in "ABCD"}
    ready = sum(1 for r in ranked if r["outreach_ready"])
    out: List[str] = [
        "# Ranking de leads: chance de fechar e preço sugerido",
        "",
        f"- Total: **{len(ranked)}** | prontos para disparo no WhatsApp: **{ready}** | excluídos: **{len(ranked) - len(valid)}**",
        f"- Tiers: A={tiers['A']} · B={tiers['B']} · C={tiers['C']} · D={tiers['D']}",
        "- A nota é prioridade de abordagem (0-100), não probabilidade calibrada. Fixo com `whatsapp_clean` não conta como WhatsApp.",
        "",
        "## Resumo por nicho (melhor oportunidade primeiro)",
        "",
        "| # | Nicho | Leads | Prontos | Tier A | Nota média | Melhor lead |",
        "|:-:|---|:-:|:-:|:-:|:-:|---|",
    ]
    for i, g in enumerate(groups, start=1):
        best = g["leads"][0]
        out.append(f"| {i} | {g['label']} | {g['total']} | {g['ready']} | {g['tier_a']} | {g['avg_score']} | {_cell(best['lead'].get('title'))} ({best['close_chance']['score']}) |")

    for g in groups:
        out += ["", f"## {g['label']} ({g['total']} lead(s))", "",
                "| Rank | Tier | Chance | Lead | WhatsApp | Dor | Oferta | Alvo | Faixa p/ cliente | Obs |",
                "|:-:|:-:|:-:|---|---|---|---|:-:|---|---|"]
        for it in g["leads"][:top_per_group]:
            lead, cc, pr = it["lead"], it["close_chance"], it["price"]
            obs = ",".join(cc["flags"]) or ("ok" if it["outreach_ready"] else "")
            out.append(
                f"| {it['rank']} | {cc['tier']} | {cc['score']} | {_cell(lead.get('title'))} | {normalize_phone(lead)} | "
                f"{lead.get('primary_pain')} | {SCOPE_SHORT.get(pr['scope_type'], pr['scope_type'])} | "
                f"{pr['alvo_text']} | {pr['faixa_text']} | {obs} |"
            )
        if g["total"] > top_per_group:
            out.append(f"\n_+{g['total'] - top_per_group} leads no CSV._")

    out += ["", "## Plano de disparo", ""]
    if not plan:
        out.append("Nenhum lead pronto.")
    for d in plan:
        counts = {t: sum(1 for x in d["leads"] if x["close_chance"]["tier"] == t) for t in "ABCD"}
        when = f" ({d['date']})" if d["date"] else ""
        out.append(f"- **Dia {d['day']}{when}**: {len(d['leads'])} leads (A={counts['A']}, B={counts['B']}, C={counts['C']}, D={counts['D']}), ranks {d['leads'][0]['rank']} a {d['leads'][-1]['rank']}")
    return "\n".join(out) + "\n"
