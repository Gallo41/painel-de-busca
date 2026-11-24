import os
import tempfile
import pytest

from app.database import (
    init_db,
    upsert_niches,
    list_niches,
    create_search_job,
    update_search_job,
    get_search_job,
    list_search_jobs,
    upsert_lead,
    update_lead_xray_and_score,
    update_lead_management,
    get_lead,
    list_leads,
    get_dashboard_stats,
    enqueue_outreach,
    list_outreach_queue,
    list_outreach_queue_days,
    claim_next_outreach,
    update_outreach_status,
    deduplicate_existing_leads_db,
    migrate_humanized_scripts_db,
    get_connection,
)


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test_painel.db")
    init_db(path)
    return path


def test_niches_crud(db_path):
    sample_niches = [
        {
            "slug": "clinicas-odontologicas",
            "name": "Clínicas Odontológicas e Dentistas",
            "category_group": "Saúde & Estética",
            "search_terms": ["dentista", "clínica odontológica"],
            "cnae_codes": ["8630-5/04"],
            "recommended_offer": "SISTEMA_COMPLEXO",
            "description": "Alto ticket, precisam de landing page e sistema de agendamento.",
        }
    ]
    upsert_niches(sample_niches, db_path=db_path)
    niches = list_niches(db_path=db_path)
    assert len(niches) == 1
    assert niches[0]["slug"] == "clinicas-odontologicas"
    assert "dentista" in niches[0]["search_terms"]
    assert niches[0]["recommended_offer"] == "SISTEMA_COMPLEXO"


def test_search_jobs_lifecycle(db_path):
    job_id = create_search_job(
        city="Campinas",
        state="SP",
        niche_slugs=["clinicas-odontologicas"],
        keywords=["dentista em Campinas SP"],
        depth=5,
        grid_size=1,
        include_socials=True,
        source_mode="google_maps",
        db_path=db_path,
    )
    job = get_search_job(job_id, db_path=db_path)
    assert job is not None
    assert job["city"] == "Campinas"
    assert job["status"] == "pending"

    update_search_job(job_id, status="completed", total_found=14, db_path=db_path)
    updated = get_search_job(job_id, db_path=db_path)
    assert updated["status"] == "completed"
    assert updated["total_found"] == 14

    jobs = list_search_jobs(db_path=db_path)
    assert len(jobs) == 1


def test_leads_deduplication_and_filtering(db_path):
    lead1_id = upsert_lead(
        {
            "place_id": "place_123",
            "title": "Odonto Prime Campinas",
            "category": "Dentista",
            "phone": "(19) 99876-5432",
            "whatsapp_clean": "5519998765432",
            "emails": "contato@odontoprime.com.br",
            "website": "",
            "address": "Av. Brasil, 100 - Campinas, SP",
            "city": "Campinas",
            "state": "SP",
            "niche_slug": "clinicas-odontologicas",
            "review_rating": 4.9,
            "review_count": 85,
            "instagram": "https://instagram.com/odontoprime",
            "source": "google_maps",
        },
        db_path=db_path,
    )
    # Second upsert with same place_id should update existing record, not duplicate
    lead1_id_again = upsert_lead(
        {
            "place_id": "place_123",
            "title": "Odonto Prime Campinas",
            "category": "Dentista",
            "phone": "(19) 99876-5432",
            "whatsapp_clean": "5519998765432",
            "emails": "contato@odontoprime.com.br",
            "website": "",
            "address": "Av. Brasil, 100 - Campinas, SP",
            "city": "Campinas",
            "state": "SP",
            "niche_slug": "clinicas-odontologicas",
            "review_rating": 4.9,
            "review_count": 90,
            "instagram": "https://instagram.com/odontoprime",
            "source": "google_maps",
        },
        db_path=db_path,
    )
    assert lead1_id == lead1_id_again

    update_lead_xray_and_score(
        lead1_id,
        xray_data={
            "has_website": False,
            "is_social_only_url": False,
            "site_in_air": False,
            "http_status": 0,
            "has_ssl": False,
            "suggested_domain": "odontoprimecampinas.com.br",
            "domain_available_br": True,
            "detected_cms": "Sem Site",
            "tech_stack": [],
            "has_whatsapp_widget": False,
            "has_analytics_pixel": False,
            "is_mobile_friendly": False,
            "has_complex_system": False,
            "wayback_first_seen": None,
            "wayback_last_seen": None,
            "external_tools_links": {"registro_br": "https://registro.br"},
        },
        score_data={
            "opportunity_score": 95,
            "primary_pain": "SEM_SITE",
            "recommended_service": "SITE_NOVO",
            "pain_summary": "Sem site próprio e domínio odontoprimecampinas.com.br livre no Registro.br",
        },
        outreach_scripts={
            "whatsapp": "Olá Odonto Prime!",
            "email_subject": "Domínio odontoprimecampinas.com.br",
            "email_body": "Corpo do email",
            "instagram_dm": "Oi pessoal da Odonto Prime!",
        },
        db_path=db_path,
    )

    update_lead_management(
        lead1_id,
        assigned_to="eu",
        lead_status="contatado",
        notes="Mandei WhatsApp às 14h",
        db_path=db_path,
    )

    lead = get_lead(lead1_id, db_path=db_path)
    assert lead["opportunity_score"] == 95
    assert lead["primary_pain"] == "SEM_SITE"
    assert lead["domain_available_br"] is True
    assert lead["assigned_to"] == "eu"
    assert lead["lead_status"] == "contatado"
    assert lead["outreach_scripts"]["whatsapp"] == "Olá Odonto Prime!"

    filtered = list_leads(primary_pain="SEM_SITE", assigned_to="eu", min_score=80, db_path=db_path)
    assert len(filtered) == 1

    stats = get_dashboard_stats(db_path=db_path)
    assert stats["total_leads"] == 1
    assert stats["without_site"] == 1
    assert stats["domain_available"] == 1


def test_outreach_queue_idempotency_and_claim(db_path):
    lead_id = upsert_lead(
        {
            "place_id": "place_999",
            "title": "Advocacia Silva",
            "phone": "11988887777",
            "whatsapp_clean": "5511988887777",
            "city": "São Paulo",
        },
        db_path=db_path,
    )
    q1 = enqueue_outreach(
        lead_id=lead_id,
        channel="whatsapp",
        recipient="5511988887777",
        subject="",
        message_body="Olá Dr. Silva, vi que o site está fora do ar.",
        diagnostic_context={"primary_pain": "SITE_FORA_DO_AR"},
        db_path=db_path,
    )
    q2 = enqueue_outreach(
        lead_id=lead_id,
        channel="whatsapp",
        recipient="5511988887777",
        subject="",
        message_body="Mensagem atualizada.",
        diagnostic_context={"primary_pain": "SITE_FORA_DO_AR"},
        db_path=db_path,
    )
    assert q1 == q2

    queue = list_outreach_queue(status="ready", db_path=db_path)
    assert len(queue) == 1
    assert queue[0]["message_body"] == "Mensagem atualizada."

    claimed = claim_next_outreach(channel="whatsapp", worker_id="bot-wpp-1", db_path=db_path)
    assert claimed is not None
    assert claimed["id"] == q1
    assert claimed["status"] == "sending"

    update_outreach_status(
        q1,
        status="sent",
        external_message_id="wamid.12345",
        webhook_response={"ack": 1},
        db_path=db_path,
    )
    sent_items = list_outreach_queue(status="sent", db_path=db_path)
    assert len(sent_items) == 1
    assert sent_items[0]["external_message_id"] == "wamid.12345"


def test_multicriteria_deduplication_and_enrichment(db_path):
    from app.database import (
        normalize_business_title,
        upsert_lead,
        get_lead,
        deduplicate_existing_leads_db,
        get_connection,
    )

    # 1. Normalização de título
    assert normalize_business_title("Ello Próteses e Implantes") == "ello proteses e implantes"
    assert normalize_business_title("Encanttá Odontologia | Implante Dentário - Alto") == "encantta odontologia implante dentario alto"

    # 2. Inserção inicial sem place_id
    id1 = upsert_lead(
        {
            "title": "Ello Próteses e Implantes",
            "city": "Piracicaba",
            "phone": "(19)99716-6254",
            "whatsapp_clean": "5519997166254",
            "place_id": "",
            "category": "",
            "review_count": 1250,
        },
        db_path=db_path,
    )

    # 3. Segunda inserção com place_id e telefone formatado com espaço
    id2 = upsert_lead(
        {
            "title": "Ello Próteses e Implantes",
            "city": "Piracicaba",
            "phone": "(19) 99716-6254",
            "whatsapp_clean": "5519997166254",
            "place_id": "ChIJ386f9FMwxpQRevR19E-D3Ts",
            "category": "Dentista",
            "review_count": 1253,
        },
        db_path=db_path,
    )
    assert id1 == id2

    saved = get_lead(id1, db_path=db_path)
    assert saved["place_id"] == "ChIJ386f9FMwxpQRevR19E-D3Ts"
    assert saved["category"] == "Dentista"
    assert saved["review_count"] == 1253

    # 4. Inserção manual de duplicata forçada para testar deduplicate_existing_leads_db
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO leads (title, city, state, phone, whatsapp_clean, dedupe_key, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
            """,
            ("Ello Próteses e Implantes", "Piracicaba", "SP", "(19) 99716-6254", "5519997166254", "dup:test:123"),
        )
    
    deleted = deduplicate_existing_leads_db(db_path=db_path)
    assert deleted >= 1
    with get_connection(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM leads WHERE title LIKE '%Ello%'").fetchone()[0]
        assert count == 1


def test_migrate_humanized_scripts_db(db_path):
    lid = upsert_lead(
        {
            "title": "Clínica Antiga SP",
            "city": "Piracicaba",
            "phone": "(19) 99888-7766",
            "whatsapp_clean": "551998887766",
        },
        db_path=db_path,
    )
    # Grava script no formato robótico antigo
    old_script_json = '{"whatsapp": "Olá, equipe da Clínica Antiga SP! Tudo bem? Sou desenvolvedor web..."}'
    with get_connection(db_path) as conn:
        conn.execute("UPDATE leads SET outreach_scripts_json = ? WHERE id = ?", (old_script_json, lid))

    migrated_count = migrate_humanized_scripts_db(db_path=db_path)
    assert migrated_count >= 1

    updated = get_lead(lid, db_path=db_path)
    sc = updated["outreach_scripts"]
    assert "Oi, tudo bem? É da Clínica Antiga SP?" in sc["whatsapp"]
    assert "Olá, equipe da" not in sc["whatsapp"]


def test_outreach_queue_day_filter_and_summary(db_path):
    from datetime import datetime

    lead_ids = []
    for idx in range(1, 8):
        lid = upsert_lead(
            {
                "place_id": f"day_filter_{idx}",
                "title": f"Empresa Dia {idx}",
                "phone": f"(19) 99000-100{idx}",
                "whatsapp_clean": f"551999000100{idx}",
                "city": "Piracicaba",
            },
            db_path=db_path,
        )
        lead_ids.append(lid)

    # 3 itens antigos em 2026-11-10 (para garantir que limit=2 no dia 24 não seja truncado por itens antigos)
    for lid in lead_ids[:3]:
        qid = enqueue_outreach(
            lead_id=lid,
            channel="whatsapp",
            recipient=f"551999000100{lid}",
            subject="",
            message_body="Antiga",
            scheduled_for="2026-11-10",
            db_path=db_path,
        )
        update_outreach_status(qid, status="sent", db_path=db_path)

    # 1 item skipped em 2026-11-12 (não deve aparecer em list_outreach_queue_days padrão)
    q_skip = enqueue_outreach(
        lead_id=lead_ids[3],
        channel="whatsapp",
        recipient="5519990001004",
        subject="",
        message_body="Pulada",
        scheduled_for="2026-11-12",
        db_path=db_path,
    )
    update_outreach_status(q_skip, status="skipped", db_path=db_path)

    # 1 item legado sem scheduled_for, usando sent_at UTC
    q_legacy = enqueue_outreach(
        lead_id=lead_ids[4],
        channel="whatsapp",
        recipient="5519990001005",
        subject="",
        message_body="Legado",
        scheduled_for=None,
        db_path=db_path,
    )
    legacy_sent_iso = "2026-11-20T15:30:00+00:00"
    expected_legacy_day = datetime.fromisoformat(legacy_sent_iso).astimezone().date().isoformat()
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE outreach_queue SET status = 'sent', sent_at = ?, created_at = ? WHERE id = ?",
            (legacy_sent_iso, "2026-11-18T12:00:00+00:00", q_legacy),
        )

    # 2 itens em 2026-11-24 (1 ready + 1 sent) e 1 item em 2026-11-25 (ready)
    q_24_a = enqueue_outreach(
        lead_id=lead_ids[5],
        channel="whatsapp",
        recipient="5519990001006",
        subject="",
        message_body="Dia 24 A",
        scheduled_for="2026-11-24",
        db_path=db_path,
    )
    q_24_b = enqueue_outreach(
        lead_id=lead_ids[6],
        channel="whatsapp",
        recipient="5519990001007",
        subject="",
        message_body="Dia 24 B",
        scheduled_for="2026-11-24",
        db_path=db_path,
    )
    update_outreach_status(q_24_b, status="sent", db_path=db_path)

    lid_25 = upsert_lead(
        {
            "place_id": "day_filter_25",
            "title": "Empresa Dia 25",
            "phone": "(19) 99000-2025",
            "whatsapp_clean": "5519990002025",
            "city": "Piracicaba",
        },
        db_path=db_path,
    )
    enqueue_outreach(
        lead_id=lid_25,
        channel="whatsapp",
        recipient="5519990002025",
        subject="",
        message_body="Dia 25",
        scheduled_for="2026-11-25",
        db_path=db_path,
    )

    q24 = list_outreach_queue(day="2026-11-24", limit=2, db_path=db_path)
    assert [it["id"] for it in q24] == [q_24_a, q_24_b]
    assert all(it["queue_day"] == "2026-11-24" for it in q24)

    q_leg = list_outreach_queue(day=expected_legacy_day, limit=10, db_path=db_path)
    assert len(q_leg) == 1
    assert q_leg[0]["id"] == q_legacy
    assert q_leg[0]["queue_day"] == expected_legacy_day

    days = list_outreach_queue_days(db_path=db_path)
    day_keys = [d["day"] for d in days]
    assert "2026-11-12" not in day_keys  # skipped ignorado
    assert day_keys == sorted(day_keys, reverse=True)
    by_day = {d["day"]: d for d in days}
    assert by_day["2026-11-24"]["total"] == 2
    assert by_day["2026-11-24"]["ready"] == 1
    assert by_day["2026-11-24"]["sent"] == 1
    assert by_day["2026-11-25"]["ready"] == 1
    assert by_day["2026-11-10"]["sent"] == 3
