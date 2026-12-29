import os
import tempfile
from unittest.mock import patch

from app.database import init_db, upsert_lead, upsert_niches, create_or_activate_agent_conversation
from app.services.antigravity_handoff import (
    create_antigravity_handoff,
    detect_interest_signal,
    list_antigravity_handoffs,
    should_trigger_handoff,
)
from app.services.deal_ranker import detect_segment
from app.services.maps_scraper import infer_niche_slug_from_row
from app.services.niches_catalog import DEFAULT_NICHES


def test_new_niches_and_segments_classification():
    assert infer_niche_slug_from_row({"title": "Móveis Planejados Silva", "category": "Marcenaria"}) == "marcenarias-marmorarias-vidracarias"
    assert infer_niche_slug_from_row({"title": "Marmoraria Piracicaba", "category": "Granitos"}) == "marcenarias-marmorarias-vidracarias"
    assert infer_niche_slug_from_row({"title": "Vidraçaria Central", "category": "Vidros e Esquadrias"}) == "marcenarias-marmorarias-vidracarias"
    assert infer_niche_slug_from_row({"title": "Autoescola União", "category": "Centro de formação de condutores"}) == "escolas-cursos-autoescolas"
    assert infer_niche_slug_from_row({"title": "Wizard Escola de Idiomas", "category": "Escola de inglês"}) == "escolas-cursos-autoescolas"
    assert infer_niche_slug_from_row({"title": "SolarTech Energia Solar", "category": "Energia renovável"}) == "arquitetura-engenharia-solar"

    assert detect_segment({"title": "Marmoraria Piracicaba"})["slug"] == "marcenaria_vidro"
    assert detect_segment({"title": "Autoescola União"})["slug"] == "educacao"
    assert detect_segment({"title": "SolarTech Energia Solar"})["slug"] == "arquitetura_solar"
    assert detect_segment({"title": "Buffet Infantil Alegria"})["slug"] == "gastronomia_eventos"
    assert detect_segment({"title": "Pet Shop Patas & Cia"})["slug"] == "veterinaria"


def test_interest_detection_and_refusal():
    assert detect_interest_signal("Oi, tenho interesse sim, quanto custa?") is True
    assert detect_interest_signal("Me explica melhor como funciona o site") is True
    assert detect_interest_signal("Pode mandar uma proposta?") is True
    assert detect_interest_signal("Não tenho interesse, obrigado") is False
    assert detect_interest_signal("Agora não, já temos site") is False
    assert detect_interest_signal("Ok") is False


def test_create_antigravity_handoff_writes_scope_and_prototype(tmp_path):
    db_file = str(tmp_path / "test_handoff.db")
    init_db(db_file)
    upsert_niches(DEFAULT_NICHES, db_path=db_file)
    lead_id = upsert_lead(
        {
            "title": "Marcenaria Modelo",
            "city": "Piracicaba",
            "state": "SP",
            "niche_slug": "marcenarias-marmorarias-vidracarias",
            "phone": "(19) 99999-1111",
            "whatsapp_clean": "5519999991111",
            "review_rating": 4.9,
            "review_count": 42,
            "primary_pain": "SEM_SITE",
            "recommended_service": "SITE_NOVO",
            "source": "google_maps",
        },
        db_path=db_file,
    )
    conv = create_or_activate_agent_conversation(
        lead_id=lead_id,
        queue_id=None,
        chatid="5519999991111",
        real_lead_phone="5519999991111",
        conversation_mode="venda_comercial",
        db_path=db_file,
    )
    conv_id = conv["id"]

    handoffs_dir = str(tmp_path / "interessados")
    protos_dir = str(tmp_path / "prototipos")
    with patch("app.services.antigravity_handoff.HANDOFFS_BASE_DIR", handoffs_dir), \
         patch("app.services.prototype_generator.PROTOTYPES_BASE_DIR", protos_dir), \
         patch("app.services.whatsapp_agent.send_whatsapp_text") as mock_send, \
         patch("app.services.prototype_generator.call_llm_chat", return_value=(None, "specialist_engine")):
        res = create_antigravity_handoff(
            lead_id=lead_id,
            conversation_id=conv_id,
            trigger_text="Tenho interesse, quanto fica um site pra gente?",
            scope_type="SITE_INSTITUCIONAL",
            notify_boss=True,
            db_path=db_file,
        )
        assert os.path.isfile(res["scope_path"])
        assert os.path.isfile(res["prototype_path"])
        assert res["boss_notified"] is True
        mock_send.assert_called_once()
        with open(res["scope_path"], "r", encoding="utf-8") as f:
            content = f.read()
        assert "Marcenaria Modelo" in content
        assert "Tenho interesse, quanto fica um site pra gente?" in content
        assert "Prompt Pronto para Abrir no Antigravity" in content

        items = list_antigravity_handoffs(limit=10)
        assert len(items) == 1
        assert items[0]["lead_id"] == lead_id

    assert should_trigger_handoff("Tenho interesse", {"collected_requirements": {"handoff_sent_at": "2026-12-29"}}) is False
