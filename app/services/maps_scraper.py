import csv
import io
import json
import os
import re
import subprocess
import unicodedata
import urllib.request
from typing import Any, Dict, List, Optional, Set, Tuple

from app.services.niches_catalog import get_niches_by_slugs
import scripts.scrape as kit_scraper


def normalize_whatsapp_br(phone: str) -> str:
    """Converte telefone brasileiro em formato limpo 55DDDNUMERO para links wa.me."""
    if not phone:
        return ""
    digits = re.sub(r"\D+", "", str(phone))
    if not digits:
        return ""
    if digits.startswith("0") and len(digits) in (11, 12):
        digits = digits[1:]
    if digits.startswith("55") and len(digits) in (12, 13):
        return digits
    if len(digits) in (10, 11):
        return "55" + digits
    return ""


def check_scraper_engine_health(timeout: float = 1.2) -> Dict[str, Any]:
    """Verifica rapidamente se o motor Docker gosom/google-maps-scraper está ativo em 127.0.0.1:8080 e lista jobs ativos."""
    import urllib.request
    base = kit_scraper.BASE.replace("localhost", "127.0.0.1")
    try:
        req = urllib.request.Request(f"{base}/api/v1/jobs", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.status
            raw = resp.read().decode("utf-8", errors="ignore")
            try:
                jobs_data = json.loads(raw) if raw.strip() else []
            except Exception:
                jobs_data = []
        jobs_list = jobs_data if isinstance(jobs_data, list) else []
        return {
            "online": status == 200,
            "base_url": kit_scraper.BASE,
            "engine_image": "gosom/google-maps-scraper:v1.18.1",
            "active_jobs_count": len(jobs_list),
            "jobs": jobs_list[:10],
            "message": f"Motor Google Maps Scraper (Docker) ONLINE em {kit_scraper.BASE} ({len(jobs_list)} jobs no motor).",
        }
    except Exception as exc:
        return {
            "online": False,
            "base_url": kit_scraper.BASE,
            "engine_image": "gosom/google-maps-scraper:v1.18.1",
            "active_jobs_count": 0,
            "jobs": [],
            "message": f"Motor Docker offline em {kit_scraper.BASE}. Use o botão 'Iniciar Container Docker' no painel.",
            "error": str(exc),
        }


def list_engine_jobs(timeout: float = 2.0) -> Dict[str, Any]:
    """Retorna a lista de jobs diretamente de dentro do container gosom/google-maps-scraper."""
    health = check_scraper_engine_health(timeout=timeout)
    return {
        "online": health["online"],
        "base_url": health["base_url"],
        "jobs": health.get("jobs", []),
        "count": health.get("active_jobs_count", 0),
        "message": health.get("message", ""),
    }


def delete_engine_job(engine_job_id: str, timeout: float = 2.0) -> Dict[str, Any]:
    """Remove um job do container Docker gosom/google-maps-scraper sem precisar sair do painel."""
    import urllib.request
    base = kit_scraper.BASE.replace("localhost", "127.0.0.1")
    try:
        req = urllib.request.Request(f"{base}/api/v1/jobs/{engine_job_id}", method="DELETE")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"deleted": resp.status in (200, 204), "job_id": engine_job_id}
    except Exception as exc:
        return {"deleted": False, "job_id": engine_job_id, "error": str(exc)}


FALLBACK_CITY_COORDS: Dict[str, tuple] = {
    "campinas": (-22.9099, -47.0626, (-23.05, -22.75, -47.22, -46.90)),
    "piracicaba": (-22.7253, -47.6492, (-22.82, -22.62, -47.75, -47.55)),
    "limeira": (-22.5641, -47.4014, (-22.65, -22.48, -47.48, -47.32)),
    "americana": (-22.7374, -47.3336, (-22.80, -22.68, -47.40, -47.26)),
    "santa barbara d'oeste": (-22.7556, -47.4143, (-22.82, -22.70, -47.48, -47.34)),
    "santa bárbara d'oeste": (-22.7556, -47.4143, (-22.82, -22.70, -47.48, -47.34)),
    "rio claro": (-22.4149, -47.5651, (-22.48, -22.35, -47.63, -47.50)),
    "capivari": (-22.9974, -47.5076, (-23.05, -22.95, -47.56, -47.45)),
    "sao pedro": (-22.5486, -47.9140, (-22.60, -22.50, -47.97, -47.86)),
    "são pedro": (-22.5486, -47.9140, (-22.60, -22.50, -47.97, -47.86)),
    "saltinho": (-22.8465, -47.6769, (-22.88, -22.81, -47.71, -47.64)),
    "charqueada": (-22.5097, -47.7781, (-22.55, -22.47, -47.82, -47.73)),
    "rio das pedras": (-22.8427, -47.6061, (-22.88, -22.80, -47.65, -47.56)),
    "indaiatuba": (-23.0903, -47.2181, (-23.16, -23.02, -47.30, -47.14)),
    "jundiai": (-23.1857, -46.8978, (-23.26, -23.10, -46.98, -46.80)),
    "jundiaí": (-23.1857, -46.8978, (-23.26, -23.10, -46.98, -46.80)),
    "sao paulo": (-23.5505, -46.6333, (-23.80, -23.35, -46.82, -46.36)),
    "são paulo": (-23.5505, -46.6333, (-23.80, -23.35, -46.82, -46.36)),
    "curitiba": (-25.4284, -49.2733, (-25.60, -25.30, -49.40, -49.15)),
    "belo horizonte": (-19.9167, -43.9345, (-20.05, -19.78, -44.06, -43.85)),
    "rio de janeiro": (-22.9068, -43.1729, (-23.08, -22.75, -43.70, -43.10)),
    "porto alegre": (-30.0346, -51.2177, (-30.20, -29.95, -51.30, -51.08)),
    "goiania": (-16.6869, -49.2648, (-16.82, -16.55, -49.40, -49.12)),
    "goiânia": (-16.6869, -49.2648, (-16.82, -16.55, -49.40, -49.12)),
    "ribeirao preto": (-21.1704, -47.8103, (-21.28, -21.08, -47.92, -47.70)),
    "ribeirão preto": (-21.1704, -47.8103, (-21.28, -21.08, -47.92, -47.70)),
    "sorocaba": (-23.5015, -47.4526, (-23.60, -23.40, -47.55, -47.35)),
    "santos": (-23.9608, -46.3336, (-24.00, -23.92, -46.38, -46.28)),
    "sao jose dos campos": (-23.1791, -45.8872, (-23.26, -23.10, -45.96, -45.80)),
    "são josé dos campos": (-23.1791, -45.8872, (-23.26, -23.10, -45.96, -45.80)),
}


def geocode_city_embedded(city: str, state: str = "SP", grid_size: int = 1) -> Dict[str, Any]:
    """Executa geocodificação embutida instantânea (Cache Cidades BR + Nominatim) + cálculo de malha (grid)."""
    place_query = f"{city.strip()}, {state.strip()}, Brasil"
    key = city.strip().lower()
    lat, lon, bbox = None, None, None
    source = "embedded_coords_cache"

    if key in FALLBACK_CITY_COORDS:
        lat, lon, bbox = FALLBACK_CITY_COORDS[key]
    else:
        try:
            geo = kit_scraper.geocode(place_query, with_bbox=True)
            if geo:
                lat, lon, bbox = geo
                source = "nominatim_live"
        except Exception:
            pass

    if lat is None or lon is None:
        lat, lon, bbox = (-22.9099, -47.0626, (-23.05, -22.75, -47.22, -46.90))

    cells = []
    if bbox and grid_size and grid_size > 1:
        cells = kit_scraper.grid_cells(bbox, min(int(grid_size), 5))

    return {
        "city": city.strip(),
        "state": state.strip().upper(),
        "query": place_query,
        "lat": round(float(lat), 6),
        "lon": round(float(lon), 6),
        "bbox": list(bbox) if bbox else None,
        "grid_size": max(1, min(int(grid_size or 1), 5)),
        "cells_count": len(cells) if cells else 1,
        "cells": cells[:9],
        "source": source,
    }


def start_scraper_engine_docker() -> Dict[str, Any]:
    """Tenta iniciar o container Docker do google-maps-scraper-kit."""
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        proc = subprocess.run(
            ["docker", "compose", "up", "-d"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=45,
        )
        health = check_scraper_engine_health()
        return {
            "started": proc.returncode == 0,
            "online": health["online"],
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    except Exception as exc:
        return {"started": False, "online": False, "error": str(exc)}


def build_keywords_for_job(
    city: str,
    state: str,
    niche_slugs: List[str],
    custom_keywords: Optional[List[str]] = None,
) -> List[str]:
    place = f"{city.strip()} {state.strip()}".strip()
    niches = get_niches_by_slugs(niche_slugs)
    keywords: List[str] = []
    terms_limit = 4 if len(niches) == 1 else 2
    for n in niches:
        # Quando apenas 1 nicho é escolhido, cobre até 4 termos de busca; em vários nichos usa os 2 principais
        for term in n.get("search_terms", [])[:terms_limit]:
            kw = f"{term} em {place}"
            if kw not in keywords:
                keywords.append(kw)

    for custom in custom_keywords or []:
        c = custom.strip()
        if not c:
            continue
        kw = c if place.lower() in c.lower() else f"{c} em {place}"
        if kw not in keywords:
            keywords.append(kw)

    return keywords


def parse_csv_content_to_leads(
    csv_text: str,
    city: str = "",
    state: str = "SP",
    niche_slug: str = "geral",
    job_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(csv_text))
    leads: List[Dict[str, Any]] = []
    for r in reader:
        title = (r.get("title") or r.get("name") or "").strip()
        if not title:
            continue
        phone = (r.get("phone") or "").strip()
        leads.append(
            {
                "job_id": job_id,
                "place_id": (r.get("place_id") or r.get("cid") or "").strip(),
                "niche_slug": niche_slug,
                "title": title,
                "category": (r.get("category") or "").strip(),
                "phone": phone,
                "whatsapp_clean": normalize_whatsapp_br(phone),
                "emails": (r.get("emails") or r.get("email") or "").strip(),
                "website": (r.get("website") or "").strip(),
                "address": (r.get("address") or "").strip(),
                "city": city or (r.get("city") or "").strip(),
                "state": state,
                "review_rating": float(r.get("review_rating") or 0.0),
                "review_count": int(float(r.get("review_count") or 0)),
                "instagram": (r.get("instagram") or "").strip(),
                "facebook": (r.get("facebook") or "").strip(),
                "linkedin": (r.get("linkedin") or "").strip(),
                "cnpj": (r.get("cnpj") or "").strip(),
                "opened_date": (r.get("opened_date") or "").strip(),
                "source": "google_maps",
            }
        )
    return leads


def _strip_accents_lower(val: Any) -> str:
    norm = unicodedata.normalize("NFKD", str(val or ""))
    return "".join(c for c in norm if not unicodedata.combining(c)).lower()


def infer_niche_slug_from_row(row: Dict[str, Any], default_slug: str = "geral") -> str:
    text = _strip_accents_lower(
        " ".join(
            [
                str(row.get("category") or ""),
                str(row.get("title") or ""),
                str(row.get("input_id") or ""),
            ]
        )
    )
    if any(
        k in text
        for k in (
            "estetica automot",
            "oficina",
            "mecanic",
            "automot",
            "auto center",
            "autocenter",
            "auto eletric",
            "funilar",
            "martelinho",
            "polimento",
            "lava jato",
            "lavajato",
            "troca de oleo",
            "alinhamento",
            "car detail",
            "centro automot",
        )
    ):
        return "oficinas-estetica-automotiva"
    if any(
        k in text
        for k in (
            "ar condicionado",
            "ar-condicionado",
            "climatiz",
            "refrigerac",
            "dedetiz",
            "desentup",
            "assistencia tecnica",
            "reparo",
        )
    ):
        return "climatizacao-dedetizacao-reparos"
    if any(k in text for k in ("dent", "odonto", "ortodont", "implant")):
        return "clinicas-odontologicas"
    if any(k in text for k in ("advog", "advocacia", "juridic")):
        return "escritorios-advocacia"
    if any(k in text for k in ("imobil", "corretor", "construt", "imove")):
        return "imobiliarias-corretores"
    if any(k in text for k in ("psicolog", "fisioter", "nutri", "fono", "terap")):
        return "psicologia-fisioterapia"
    if any(k in text for k in ("estetic", "harmoniz", "dermat", "medic")):
        return "clinicas-medicas-estetica"
    if any(k in text for k in ("veterin", "pet shop", "petshop")):
        return "clinicas-veterinarias-pet"
    if any(k in text for k in ("contab", "contador", "auditor", "bpo financeiro", "assessoria fiscal", "tribut", "fiscal", "consultor")):
        return "contabilidade-consultoria"
    if any(k in text for k in ("arquitet", "engenhar", "energia solar", "placa solar", "fotovolta")):
        return "arquitetura-engenharia-solar"
    if any(k in text for k in ("marcenar", "moveis planejad", "movelaria", "marmorar", "granito", "vidracar", "esquadria", "box para banheiro")):
        return "marcenarias-marmorarias-vidracarias"
    if any(k in text for k in ("escola de idioma", "curso de ingles", "ingles", "autoescola", "auto escola", "auto-escola", "cfc ", "formacao de condutor", "curso profissional", "cursos profissional")):
        return "escolas-cursos-autoescolas"
    if any(k in text for k in ("academia", "pilates", "studio", "crossfit")):
        return "academias-studios-pilates"
    if any(k in text for k in ("restaurante", "buffet", "evento", "espaco para festa", "chacara para evento", "pizzaria", "churrascaria")):
        return "restaurantes-buffets-eventos"
    if any(k in text for k in ("barbear", "salao de beleza")):
        return "geral"
    return default_slug


def harvest_completed_docker_jobs_for_city(
    city: str,
    base_url: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Set[str]]:
    """
    Coleta todas as linhas CSV reais de jobs com Status='ok' no container Docker gmaps-scraper
    para a cidade informada, evitando perder capturas reais já concluídas pelo Chromium.
    """
    base_url = (base_url or kit_scraper.BASE).replace("localhost", "127.0.0.1")
    city_norm = city.strip().lower()
    target_job_name = f"painel-{city_norm}"
    harvested_rows: List[Dict[str, Any]] = []
    covered_keywords: Set[str] = set()

    try:
        req = urllib.request.Request(f"{base_url}/api/v1/jobs", headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            jobs = json.loads(resp.read().decode("utf-8", errors="replace"))
        if not isinstance(jobs, list):
            return [], set()

        for j in jobs:
            status = str(j.get("Status") or j.get("status") or "").lower()
            name = str(j.get("Name") or j.get("name") or "").strip().lower()
            jid = j.get("ID") or j.get("id")
            kws = (j.get("Data") or {}).get("keywords") or []
            kw_match = any(city_norm in str(k).lower() for k in kws)
            if status == "ok" and jid and (name == target_job_name or kw_match):
                for k in kws:
                    covered_keywords.add(str(k).strip().lower())
                try:
                    dl_req = urllib.request.Request(f"{base_url}/api/v1/jobs/{jid}/download")
                    with urllib.request.urlopen(dl_req, timeout=6.0) as dl_resp:
                        raw_csv = dl_resp.read().decode("utf-8-sig", errors="replace")
                    rows = list(csv.DictReader(io.StringIO(raw_csv)))
                    harvested_rows.extend(rows)
                except Exception:
                    continue
    except Exception:
        return [], set()

    return kit_scraper.dedupe(harvested_rows), covered_keywords


def _clean_maps_address(title: str, address: str) -> str:
    addr = (address or "").strip()
    t = (title or "").strip()
    if t and addr.startswith(t):
        addr = addr[len(t):].lstrip(" -–—|")
    return addr


def run_live_maps_scrape(
    city: str,
    state: str,
    niche_slugs: List[str],
    custom_keywords: Optional[List[str]] = None,
    depth: int = 5,
    grid_size: int = 1,
    include_socials: bool = True,
    job_id: Optional[int] = None,
    max_poll_seconds: int = 120,
) -> List[Dict[str, Any]]:
    """
    Executa a busca REAL usando o motor Docker gosom/google-maps-scraper (porta 8080):
    1. Coleta imediatamente todos os resultados reais já concluídos no container para a cidade.
    2. Se houver termos/nichos ainda não varridos no container para aquela cidade (ou grade N x N solicitada),
       dispara o job no Docker e aguarda a conclusão real do Chromium headless.
    3. Filtra estritamente pelos nichos/termos solicitados para evitar mistura de caches antigos.
    """
    keywords = build_keywords_for_job(city, state, niche_slugs, custom_keywords)
    geo_info = geocode_city_embedded(city=city, state=state, grid_size=grid_size)
    lat = geo_info["lat"]
    lon = geo_info["lon"]
    cells = geo_info.get("cells") or []

    existing_rows, covered_kws = harvest_completed_docker_jobs_for_city(city)
    missing_kws = [k for k in keywords if k.strip().lower() not in covered_kws]

    rows: List[Dict[str, Any]] = list(existing_rows)

    # Se não houver linhas reais da cidade ou se o usuário pediu termos novos (ou grade multi-célula):
    if not rows or missing_kws or (grid_size and grid_size > 1):
        target_kws = (missing_kws if missing_kws else keywords)[:6]
        attempts = max(2, int(max_poll_seconds / 2))
        if cells and grid_size and grid_size > 1:
            cell_targets = cells[:4]
        else:
            cell_targets = [{"lat": str(lat), "lon": str(lon), "radius": 12000, "zoom": 14}]

        for idx, cell in enumerate(cell_targets):
            body = {
                "name": f"painel-{city.strip().lower()}-{idx + 1}" if len(cell_targets) > 1 else f"painel-{city.strip().lower()}",
                "keywords": target_kws,
                "lang": "pt",
                "zoom": int(cell.get("zoom") or 14),
                "lat": str(cell.get("lat") or lat),
                "lon": str(cell.get("lon") or lon),
                "fast_mode": True,
                "radius": int(cell.get("radius") or 12000),
                "depth": max(1, min(int(depth or 5), 10)),
                "email": True,
                "max_time": max(120, int(max_poll_seconds)),
            }
            try:
                _, new_rows = kit_scraper.run_job(body, max_poll_attempts=attempts, poll_interval=2.0)
                for nr in new_rows:
                    nr["_is_fresh_job"] = True
                rows = kit_scraper.dedupe(rows + new_rows)
            except Exception:
                latest_rows, _ = harvest_completed_docker_jobs_for_city(city)
                rows = kit_scraper.dedupe(rows + latest_rows)

    default_niche = niche_slugs[0] if niche_slugs else "geral"
    allowed_niches = set(niche_slugs) if niche_slugs else set()
    custom_tokens = [_strip_accents_lower(k).strip() for k in (custom_keywords or []) if str(k).strip()]
    leads: List[Dict[str, Any]] = []

    for r in rows:
        title = (r.get("title") or "").strip()
        if not title:
            continue
        row_default = default_niche if r.get("_is_fresh_job") else "geral"
        inferred_niche = infer_niche_slug_from_row(r, default_slug=row_default)
        row_hay = _strip_accents_lower(f"{title} {r.get('category') or ''} {r.get('input_id') or ''}")
        matches_custom = any(tok in row_hay for tok in custom_tokens) if custom_tokens else False
        if allowed_niches and inferred_niche not in allowed_niches and not matches_custom:
            # Garante isolamento rigoroso: resultados de jobs antigos de outros nichos nunca vazam
            continue

        phone = (r.get("phone") or "").strip()
        website = (r.get("website") or "").strip()
        instagram = (r.get("instagram") or "").strip()
        facebook = (r.get("facebook") or "").strip()
        if not instagram and "instagram.com" in website.lower():
            instagram = website
        if not facebook and "facebook.com" in website.lower():
            facebook = website

        leads.append(
            {
                "job_id": job_id,
                "place_id": (r.get("place_id") or r.get("cid") or "").strip(),
                "niche_slug": inferred_niche,
                "title": title,
                "category": (r.get("category") or "").strip(),
                "phone": phone,
                "whatsapp_clean": normalize_whatsapp_br(phone),
                "emails": (r.get("emails") or "").strip(),
                "website": website,
                "address": _clean_maps_address(title, r.get("address") or ""),
                "city": city,
                "state": state,
                "review_rating": round(float(r.get("review_rating") or 0.0), 1),
                "review_count": int(float(r.get("review_count") or 0)),
                "instagram": instagram,
                "facebook": facebook,
                "linkedin": (r.get("linkedin") or "").strip(),
                "source": "google_maps",
            }
        )

    # Só usa fallback simulado se o container Docker estiver OFFLINE e não retornar absolutamente nada
    if not leads and not check_scraper_engine_health().get("online", False):
        leads = generate_sample_leads_for_niches(
            city=city,
            state=state,
            niche_slugs=niche_slugs,
            job_id=job_id,
        )

    return leads


def generate_sample_leads_for_niches(
    city: str,
    state: str = "SP",
    niche_slugs: Optional[List[str]] = None,
    job_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Gera leads realistas baseados nos nichos selecionados para validação imediata quando o Docker estiver desligado."""
    selected = get_niches_by_slugs(niche_slugs or ["clinicas-odontologicas", "escritorios-advocacia", "imobiliarias-corretores"])
    city_clean = city.strip() or "Campinas"
    state_clean = state.strip().upper() or "SP"

    templates = [
        # Cenário 1: Sem site nenhum + muitas avaliações + domínio livre (Oportunidade máxima de Site Novo)
        {
            "suffix": f"Prime {city_clean}",
            "phone": "(19) 99812-3401",
            "emails": "",
            "website": "",
            "rating": 4.9,
            "reviews": 87,
            "instagram": "https://instagram.com/prime_atendimento",
            "source": "google_maps",
            "opened_date": "2024-03-15",
            "cnpj": "48.192.301/0001-10",
        },
        # Cenário 2: Usa apenas Linktree ou Instagram como "site" no Google Maps
        {
            "suffix": f"conceito & Cia {city_clean}",
            "phone": "(19) 99745-8821",
            "emails": "contato@conceitoecia.com",
            "website": "https://linktr.ee/conceitoecia",
            "rating": 4.8,
            "reviews": 64,
            "instagram": "https://instagram.com/conceitoecia",
            "source": "google_maps",
            "opened_date": "2025-01-20",
            "cnpj": "51.400.219/0001-88",
        },
        # Cenário 3: Tem site cadastrado no Maps, mas está FORA DO AR (DownForEveryoneOrJustMe)
        {
            "suffix": f"Central {city_clean}",
            "phone": "(19) 99611-0092",
            "emails": "atendimento@centralnegocios-offline.com.br",
            "website": "http://www.centralnegocios-offline-inexistente-999.com.br",
            "rating": 4.6,
            "reviews": 53,
            "instagram": "https://instagram.com/centralnegocios",
            "source": "google_maps",
            "opened_date": "2019-08-10",
            "cnpj": "31.882.104/0001-42",
        },
        # Cenário 4: Empresa consolidada (>140 avaliações), site Wix/antigo sem sistema -> Oportunidade de Sistema Complexo / Reforma
        {
            "suffix": f"Master Group {city_clean}",
            "phone": "(19) 99123-4500",
            "emails": "diretoria@mastergroup.com.br",
            "website": "http://mastergroup-wix-demo.com.br",
            "rating": 4.9,
            "reviews": 165,
            "instagram": "https://instagram.com/mastergroupoficial",
            "source": "google_maps",
            "opened_date": "2017-05-12",
            "cnpj": "24.501.992/0001-05",
        },
        # Cenário 5: Empresa recém-aberta (Casa dos Dados / CNPJ recente) ainda sem presença web
        {
            "suffix": f"Nova Geração {city_clean} LTDA",
            "phone": "(19) 99440-1122",
            "emails": "socios@novageracao.com.br",
            "website": "",
            "rating": 5.0,
            "reviews": 6,
            "instagram": "",
            "source": "casadosdados",
            "opened_date": "2026-09-18",
            "cnpj": "58.910.442/0001-77",
        },
    ]

    leads: List[Dict[str, Any]] = []
    idx = 1
    for niche in selected:
        base_term = (niche.get("search_terms") or [niche["name"]])[0].title()
        for t in templates[:3] if len(selected) > 2 else templates:
            title = f"{base_term} {t['suffix']}"
            phone_unique = t["phone"][:-2] + f"{idx:02d}"
            leads.append(
                {
                    "job_id": job_id,
                    "place_id": f"sim_{niche['slug']}_{city_clean.lower()}_{idx}",
                    "niche_slug": niche["slug"],
                    "title": title,
                    "category": base_term,
                    "phone": phone_unique,
                    "whatsapp_clean": normalize_whatsapp_br(phone_unique),
                    "emails": t["emails"],
                    "website": t["website"],
                    "address": f"Av. Principal, {100 + idx * 15} - Centro, {city_clean} - {state_clean}",
                    "city": city_clean,
                    "state": state_clean,
                    "review_rating": t["rating"],
                    "review_count": t["reviews"],
                    "instagram": t["instagram"],
                    "facebook": "",
                    "linkedin": "",
                    "cnpj": t["cnpj"],
                    "opened_date": t["opened_date"],
                    "source": t["source"],
                }
            )
            idx += 1
    return leads
