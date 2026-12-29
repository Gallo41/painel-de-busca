from unittest.mock import patch

from app.database import (
    create_or_activate_agent_conversation,
    get_agent_conversation,
    init_db,
    list_agent_messages,
    upsert_lead,
)
from app.services.whatsapp_agent import (
    classify_inbound_automation,
    process_conversation_turn,
    strip_invisible_chars,
)


def test_strip_invisible_chars():
    assert strip_invisible_chars("\u200e\u200f ") == ""
    assert strip_invisible_chars("\u200bOi tudo bem?") == "Oi tudo bem?"


def test_classify_real_ddd19_bot_messages():
    assert (
        classify_inbound_automation(
            "Olá! Seja bem-vindo(a) à *MedCão – Saúde Animal!* Nossa equipe está à disposição"
        )
        == "auto_greeting"
    )
    assert (
        classify_inbound_automation(
            "Olá, deixe sua mensagem e o mais breve estaremos retornando ⏰."
        )
        == "auto_greeting"
    )
    assert (
        classify_inbound_automation(
            "Olá, tudo bem? Ficamos felizes com o seu contato. Assim que possível já te responderemos, tabom?"
        )
        == "auto_greeting"
    )
    assert (
        classify_inbound_automation(
            "Vou registrar sua mensagem e encaminhar para o setor responsável, tá bom?"
        )
        == "ai_handoff"
    )
    assert classify_inbound_automation("Oi, quanto custa um site pra nossa loja?") == "human"


def test_auto_greeting_stays_silent_and_ai_handoff_pauses_once(tmp_path):
    db_file = str(tmp_path / "bot_guard.db")
    init_db(db_file)
    lead_id = upsert_lead(
        {
            "title": "Volten Teste",
            "city": "Rio Claro",
            "state": "SP",
            "phone": "(19) 99108-8577",
            "whatsapp_clean": "5519991088577",
            "source": "google_maps",
        },
        db_path=db_file,
    )
    conv = create_or_activate_agent_conversation(
        lead_id=lead_id,
        queue_id=None,
        chatid="5519991088577",
        real_lead_phone="5519991088577",
        conversation_mode="venda_comercial",
        db_path=db_file,
    )

    with patch(
        "app.services.whatsapp_agent.responder_como_humano",
        return_value={"external_message_id": "3EB0TEST", "delivered_live": True},
    ) as mock_send:
        r_inv = process_conversation_turn("5519991088577", "\u200e", db_path=db_file)
        assert r_inv["ignored"] is True
        mock_send.assert_not_called()

        r_greet = process_conversation_turn(
            "5519991088577",
            "Olá, deixe sua mensagem e o mais breve estaremos retornando!",
            db_path=db_file,
        )
        assert r_greet["ignored"] is True
        assert r_greet["reason"] == "auto_greeting_waiting_human"
        mock_send.assert_not_called()

        r_bot = process_conversation_turn(
            "5519991088577",
            "Obrigado! Vou encaminhar para o setor responsável.",
            db_path=db_file,
        )
        assert r_bot["paused_for_bot"] is True
        mock_send.assert_called_once()
        assert "aguardo de alguém da equipe" in r_bot["reply"]

        conv_after = get_agent_conversation(conv["id"], db_path=db_file)
        assert conv_after["status"] == "paused_by_human"
        assert conv_after["pause_reason"] == "outra_ia_ou_encaminhamento_setor"
        msgs = list_agent_messages(conv["id"], db_path=db_file)
        assert len(msgs) == 3  # greeting + ai_handoff + 1 single ack
