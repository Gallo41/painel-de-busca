import os
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_file = str(tmp_path / "test_api.db")
    monkeypatch.setenv("PAINEL_DB_PATH", db_file)
    from app.main import create_app

    app = create_app(db_path=db_file)
    with TestClient(app) as c:
        yield c


def test_get_niches_and_health(client):
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    data = r_health.json()
    assert "stats" in data
    assert "scraper_engine" in data

    r_niches = client.get("/api/niches")
    assert r_niches.status_code == 200
    niches = r_niches.json()
    assert len(niches) >= 10


def test_run_search_job_and_filter_leads(client):
    r_job = client.post(
        "/api/jobs",
        json={
            "city": "Campinas",
            "state": "SP",
            "niche_slugs": ["clinicas-odontologicas", "imobiliarias-corretores"],
            "depth": 5,
            "grid_size": 1,
            "include_socials": True,
            "run_xray": True,
            "source_mode": "demo",
        },
    )
    assert r_job.status_code == 200
    job_res = r_job.json()
    assert job_res["job"]["status"] == "completed"
    assert job_res["total_leads_processed"] >= 6

    r_leads = client.get("/api/leads?city=Campinas")
    assert r_leads.status_code == 200
    leads = r_leads.json()
    assert len(leads) >= 6

    first_id = leads[0]["id"]
    # Atribuir lead para 'amigo' e mudar status para 'vou_fazer'
    r_patch = client.patch(
        f"/api/leads/{first_id}",
        json={"assigned_to": "amigo", "lead_status": "vou_fazer", "notes": "Excelente clínica sem site"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["assigned_to"] == "amigo"
    assert r_patch.json()["lead_status"] == "vou_fazer"

    # Atualizar para 'nao_fazer'
    r_patch2 = client.patch(
        f"/api/leads/{first_id}",
        json={"lead_status": "nao_fazer"},
    )
    assert r_patch2.status_code == 200
    assert r_patch2.json()["lead_status"] == "nao_fazer"


def test_outreach_automation_endpoints(client):
    # Cria um lead manual
    r_create = client.post(
        "/api/leads",
        json={
            "title": "Clínica Vida Nova",
            "category": "Clínica Médica",
            "phone": "(19) 99888-7766",
            "emails": "contato@vidanova.com.br",
            "website": "",
            "city": "Campinas",
            "state": "SP",
            "niche_slug": "clinicas-odontologicas",
            "review_rating": 4.9,
            "review_count": 48,
            "run_xray": True,
        },
    )
    assert r_create.status_code == 200
    lead = r_create.json()
    lead_id = lead["id"]

    # Enfileira para o bot futuro de WhatsApp
    r_enq = client.post(
        "/api/outreach/enqueue",
        json={"lead_ids": [lead_id], "channels": ["whatsapp"]},
    )
    assert r_enq.status_code == 200
    assert r_enq.json()["enqueued_count"] == 1

    # Worker reclama o próximo disparo da fila
    r_claim = client.post(
        "/api/outreach/claim",
        json={"channel": "whatsapp", "worker_id": "bot-evolution-01"},
    )
    assert r_claim.status_code == 200
    claimed = r_claim.json()["item"]
    assert claimed["lead_id"] == lead_id
    assert claimed["status"] == "sending"

    # Webhook confirma envio
    r_status = client.patch(
        f"/api/outreach/{claimed['id']}/status",
        json={"status": "sent", "external_message_id": "evo_msg_001"},
    )
    assert r_status.status_code == 200
    assert r_status.json()["status"] == "sent"

    # Verifica que o lead mudou automaticamente para 'contatado'
    r_lead_after = client.get(f"/api/leads/{lead_id}")
    assert r_lead_after.json()["lead_status"] == "contatado"


def test_outreach_queue_day_endpoints_and_batch_isolation(client, monkeypatch):
    from app.services.whatsapp_agent import OUTBOX_LOG

    monkeypatch.setenv("PAINEL_AI_OFFLINE", "1")
    OUTBOX_LOG.clear()

    created_ids = []
    for idx in range(1, 5):
        r_lead = client.post(
            "/api/leads",
            json={
                "title": f"Auto Center Teste {idx}",
                "category": "Oficina Mecânica",
                "phone": f"(19) 99100-000{idx}",
                "city": "Piracicaba",
                "state": "SP",
                "niche_slug": "oficinas-mecanicas",
                "review_rating": 4.8,
                "review_count": 30 + idx,
                "run_xray": False,
            },
        )
        assert r_lead.status_code == 200
        created_ids.append(r_lead.json()["id"])

    # Prepara lote para o dia 2026-11-24
    r_b1 = client.post(
        "/api/outreach/prepare-batch",
        json={
            "day": 1,
            "per_day": 2,
            "only_missing_to_target": True,
            "segments": ["automotivo"],
            "mode": "apenas_disparo",
            "scheduled_for": "2026-11-24",
        },
    )
    assert r_b1.status_code == 200
    b1 = r_b1.json()
    assert b1["enqueued_count"] == 2
    assert b1["scheduled_for"] == "2026-11-24"

    # Prepara lote para outro dia (2026-11-25): não deve ser bloqueado pelos ready do dia 24 nem repetir leads
    r_b2 = client.post(
        "/api/outreach/prepare-batch",
        json={
            "day": 1,
            "per_day": 2,
            "only_missing_to_target": True,
            "segments": ["automotivo"],
            "mode": "apenas_disparo",
            "scheduled_for": "2026-11-25",
        },
    )
    assert r_b2.status_code == 200
    b2 = r_b2.json()
    assert b2["enqueued_count"] == 2
    assert b2["scheduled_for"] == "2026-11-25"
    assert set(b1["lead_ids"]).isdisjoint(set(b2["lead_ids"]))

    # Listagem filtrada por dia
    q24 = client.get("/api/outreach/queue?day=2026-11-24").json()
    q25 = client.get("/api/outreach/queue?day=2026-11-25").json()
    assert len(q24) == 2
    assert len(q25) == 2
    assert all(it["queue_day"] == "2026-11-24" for it in q24)
    assert all(it["queue_day"] == "2026-11-25" for it in q25)

    # Resumo de dias
    r_days = client.get("/api/outreach/queue/days")
    assert r_days.status_code == 200
    days_payload = r_days.json()
    assert "today" in days_payload
    assert [d["day"] for d in days_payload["days"]] == ["2026-11-25", "2026-11-24"]
    assert days_payload["days"][0]["ready"] == 2
    assert days_payload["days"][1]["ready"] == 2

    # Disparo em massa restrito apenas ao dia 2026-11-24
    r_send = client.post("/api/outreach/confirm-send-all?day=2026-11-24")
    assert r_send.status_code == 200
    send_data = r_send.json()
    assert send_data["processed_count"] == 2
    assert send_data["day"] == "2026-11-24"

    assert len(client.get("/api/outreach/queue?day=2026-11-24&status=sent").json()) == 2
    assert len(client.get("/api/outreach/queue?day=2026-11-25&status=ready").json()) == 2
