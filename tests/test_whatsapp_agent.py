import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def agent_client(tmp_path, monkeypatch):
    db_file = str(tmp_path / "test_agent.db")
    monkeypatch.setenv("PAINEL_DB_PATH", db_file)
    monkeypatch.setenv("PAINEL_AI_OFFLINE", "1")

    from app.main import create_app
    from app.services.whatsapp_agent import OUTBOX_LOG

    OUTBOX_LOG.clear()
    app = create_app(db_path=db_file)
    with TestClient(app) as client:
        yield client


def _create_sample_lead(client: TestClient) -> int:
    r = client.post(
        "/api/leads",
        json={
            "title": "Barbearia Dom Pedro",
            "category": "Barbearia",
            "phone": "(19) 98877-6655",
            "city": "Piracicaba",
            "state": "SP",
            "niche_slug": "barbearia",
            "review_rating": 4.9,
            "review_count": 84,
            "run_xray": False,
        },
    )
    assert r.status_code == 200
    return int(r.json()["id"])


def test_agent_default_settings_and_ai_keys(agent_client: TestClient):
    res = agent_client.get("/api/agent/settings")
    assert res.status_code == 200
    data = res.json()
    st = data["settings"]
    assert st["test_mode"] is True
    assert st["boss_phone"] == "5519999958516"
    assert st["test_client_phone"] == "5519999958516"
    assert data["ai_status"]["ready"] is True


def test_queue_confirmation_redirects_to_test_number_and_authorizes_negotiation(agent_client: TestClient):
    lead_id = _create_sample_lead(agent_client)

    # 1. Enfileira o lead selecionado
    r_enq = agent_client.post(
        "/api/outreach/enqueue",
        json={"lead_ids": [lead_id], "channels": ["whatsapp"]},
    )
    assert r_enq.status_code == 200
    queue_id = r_enq.json()["queue_ids"][0]

    # 2. Confirma na fila -> deve enviar 1ª mensagem para o número de teste (+55 19 99610-9028)
    r_conf = agent_client.post(f"/api/outreach/{queue_id}/confirm-send", json={})
    assert r_conf.status_code == 200
    conf_data = r_conf.json()
    assert conf_data["ok"] is True
    assert conf_data["is_test_mode"] is True
    assert conf_data["target_chatid"] == "5519999958516"
    assert conf_data["queue_item"]["status"] == "sent"
    conv_id = conf_data["conversation"]["id"]

    # 3. Cliente de teste responde -> Agente negocia vendendo o resultado da LP
    r_turn = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Já tenho Instagram, por que eu precisaria de uma página?",
                "senderName": "Pedro",
            },
        },
    )
    assert r_turn.status_code == 200
    turn_data = r_turn.json()
    assert turn_data["ok"] is True
    assert turn_data["conversation_id"] == conv_id
    assert "whatsapp" in turn_data["reply"].lower() or "google" in turn_data["reply"].lower()


def test_fiscal_scope_is_strictly_refused(agent_client: TestClient):
    lead_id = _create_sample_lead(agent_client)
    queue_id = agent_client.post(
        "/api/outreach/enqueue", json={"lead_ids": [lead_id], "channels": ["whatsapp"]}
    ).json()["queue_ids"][0]
    agent_client.post(f"/api/outreach/{queue_id}/confirm-send", json={})

    # Cliente pede sistema com agendamento + emissão de Nota Fiscal (NF-e / cupom fiscal)
    r_fiscal = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Vocês fazem um sistema de agendamento que também emita nota fiscal NF-e e calcule imposto?",
            },
        },
    )
    assert r_fiscal.status_code == 200
    data = r_fiscal.json()
    assert data["ok"] is True
    assert data["action"] == "fiscal_guardrail"
    reply_lower = data["reply"].lower()
    assert "não fazemos" in reply_lower or "nao fazemos" in reply_lower
    assert "tribut" in reply_lower or "fiscal" in reply_lower


def test_price_consultation_with_boss_5519999958516_and_forwarding(agent_client: TestClient):
    lead_id = _create_sample_lead(agent_client)
    queue_id = agent_client.post(
        "/api/outreach/enqueue", json={"lead_ids": [lead_id], "channels": ["whatsapp"]}
    ).json()["queue_ids"][0]
    agent_client.post(f"/api/outreach/{queue_id}/confirm-send", json={})

    # 1. Cliente pergunta quanto custa
    r_price = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Gostei da ideia da Landing Page com catálogo. Quanto custa pra fazer?",
            },
        },
    )
    assert r_price.status_code == 200
    pdata = r_price.json()
    assert pdata["ok"] is True
    assert pdata["action"] == "price_consulted_boss"
    assert "R$" in pdata["reply"]
    consultation = pdata["price_consultation"]
    assert consultation is not None
    cid = consultation["id"]

    # Verifica que o WhatsApp do Chefe (+5519999958516) recebeu a consulta no OUTBOX
    outbox = agent_client.get("/api/agent/outbox").json()
    boss_msgs = [m for m in outbox if m["number"] == "5519999958516" and f"#{cid}" in m["text"]]
    assert len(boss_msgs) >= 1

    # 2. Chefe (+5519999958516) responde aprovando o preço pelo WhatsApp
    r_boss = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": f"#{cid} pode fazer R$ 1.290 em 3x sem juros",
            },
        },
    )
    assert r_boss.status_code == 200
    bdata = r_boss.json()
    assert bdata["ok"] is True
    assert bdata["from_boss"] is True
    assert bdata["action"] == "price_forwarded_to_client"
    assert "R$ 1.290 em 3x sem juros" in bdata["client_message"]


def test_human_handoff_pauses_agent_automatically(agent_client: TestClient):
    lead_id = _create_sample_lead(agent_client)
    queue_id = agent_client.post(
        "/api/outreach/enqueue", json={"lead_ids": [lead_id], "channels": ["whatsapp"]}
    ).json()["queue_ids"][0]
    conf = agent_client.post(f"/api/outreach/{queue_id}/confirm-send", json={}).json()
    conv_id = conf["conversation"]["id"]

    # 1. Humano digita manualmente no aparelho (fromMe=True, wasSentByApi=False)
    r_handoff = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": True,
                "wasSentByApi": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Oi Pedro, aqui é o dono, vou fechar direto com você!",
            },
        },
    )
    assert r_handoff.status_code == 200
    assert r_handoff.json()["handoff"] is True

    # 2. Cliente manda nova mensagem -> Agente deve ficar em silêncio (ignorado)
    r_ignored = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Combinado, me passa o PIX!",
            },
        },
    )
    assert r_ignored.status_code == 200
    assert r_ignored.json()["ignored"] is True
    assert r_ignored.json()["reason"] == "conversation_paused_by_human"

    # 3. Retoma conversa pelo Painel -> volta a responder
    r_res = agent_client.post(f"/api/agent/conversations/{conv_id}/resume")
    assert r_res.status_code == 200
    assert r_res.json()["conversation"]["status"] == "active"


def test_close_deal_triggers_ai_prototype_and_notifies_boss(agent_client: TestClient):
    lead_id = _create_sample_lead(agent_client)
    queue_id = agent_client.post(
        "/api/outreach/enqueue", json={"lead_ids": [lead_id], "channels": ["whatsapp"]}
    ).json()["queue_ids"][0]
    agent_client.post(f"/api/outreach/{queue_id}/confirm-send", json={})

    # Cliente fecha negócio na conversa
    r_close = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Fechado! Pode montar o protótipo com agendamento e catálogo de cortes.",
            },
        },
    )
    assert r_close.status_code == 200
    cdata = r_close.json()
    assert cdata["ok"] is True
    assert cdata["action"] == "deal_closed_prototype_generated"
    assert cdata["prototype"] is not None

    # Verifica se o preview HTML do protótipo está acessível no Painel
    r_prev = agent_client.get(f"/api/agent/prototypes/{lead_id}/preview")
    assert r_prev.status_code == 200
    assert "Barbearia Dom Pedro" in r_prev.text
    assert "<!DOCTYPE html>" in r_prev.text

    # Verifica que o Chefe (+5519999958516) recebeu aviso de protótipo pronto
    outbox = agent_client.get("/api/agent/outbox").json()
    proto_boss_msgs = [m for m in outbox if m["number"] == "5519999958516" and "Protótipo IA Pronto" in m["text"]]
    assert len(proto_boss_msgs) >= 1


def test_empty_sync_and_unrelated_chats_never_pause_and_boss_selfchat_works(agent_client: TestClient):
    lead_id = _create_sample_lead(agent_client)
    queue_id = agent_client.post(
        "/api/outreach/enqueue", json={"lead_ids": [lead_id], "channels": ["whatsapp"]}
    ).json()["queue_ids"][0]
    conf = agent_client.post(f"/api/outreach/{queue_id}/confirm-send", json={}).json()
    conv_id = conf["conversation"]["id"]

    # 1. Sync vazio do Baileys (fromMe=True, wasSentByApi=False, text="") com @lid não pode pausar a conversa
    r_sync = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": True,
                "wasSentByApi": False,
                "isGroup": False,
                "type": "other",
                "chatid": "16673281208408@lid",
                "text": "",
            },
        },
    )
    assert r_sync.status_code == 200
    assert r_sync.json()["ignored"] is True
    assert r_sync.json()["reason"] == "empty_from_me_sync"

    # 2. Mensagem para ou de outro contato aleatório não relacionado não pode sequestrar test_client_phone
    r_other_out = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": True,
                "wasSentByApi": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519988881111@s.whatsapp.net",
                "text": "Oi mãe, cheguei!",
            },
        },
    )
    assert r_other_out.status_code == 200
    assert r_other_out.json()["ignored"] is True
    assert r_other_out.json()["reason"] == "from_me_non_lead_chat"

    r_other_in = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519988881111@s.whatsapp.net",
                "text": "Beleza filho!",
            },
        },
    )
    assert r_other_in.status_code == 200
    assert r_other_in.json()["ignored"] is True
    assert r_other_in.json()["reason"] == "no_authorized_conversation"

    # 3. Conversa continua ACTIVE e cliente de teste é respondido normalmente
    conv_detail = agent_client.get(f"/api/agent/conversations/{conv_id}").json()
    assert conv_detail["conversation"]["status"] == "active"

    r_client = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Quanto fica pra fazer uma página?",
            },
        },
    )
    assert r_client.status_code == 200
    assert r_client.json()["ok"] is True
    cid = r_client.json()["price_consultation"]["id"]

    # 4. Chefe aprova preço digitando no próprio aparelho/self-chat (fromMe=True)
    r_boss_self = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": True,
                "wasSentByApi": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": f"#{cid} 1150",
            },
        },
    )
    assert r_boss_self.status_code == 200
    assert r_boss_self.json()["from_boss"] is True
    assert r_boss_self.json()["action"] == "price_forwarded_to_client"


def test_limpar_texto_whatsapp_removes_robotic_ai_style_and_jargon():
    from app.services.whatsapp_agent import limpar_texto_whatsapp

    robotic = (
        "Hahaha, beleza! 😂 Entendi, esses aí são só testes mesmo. 👍 "
        "Pra gente montar a página com o domínio clinica.com.br (livre no Registro.br), "
        "a gente monta a estrutura com:\n"
        "1. Header com o nome da doutora e CTA verde.\n"
        "2. Section de serviços destacando Limpeza.\n"
        "3. Section de depoimentos.\n"
        "4. Footer com endereço. Agora, pra fechar, preciso saber: Vocês já têm fotos?"
    )
    cleaned = limpar_texto_whatsapp(robotic)
    low = cleaned.lower()
    assert "hahaha" not in low
    assert "😂" not in cleaned and "👍" not in cleaned
    assert "header" not in low
    assert "section" not in low
    assert "footer" not in low
    assert "registro.br" not in low
    assert "1." not in cleaned and "2." not in cleaned and "3." not in cleaned
    assert len(cleaned) <= 380


def test_close_deal_reply_sounds_human_not_ai(agent_client: TestClient):
    lead_id = _create_sample_lead(agent_client)
    queue_id = agent_client.post(
        "/api/outreach/enqueue", json={"lead_ids": [lead_id], "channels": ["whatsapp"]}
    ).json()["queue_ids"][0]
    agent_client.post(f"/api/outreach/{queue_id}/confirm-send", json={})
    r = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Fechado, pode montar o rascunho!",
            },
        },
    )
    assert r.status_code == 200
    reply = r.json()["reply"]
    assert "inteligência" not in reply.lower()
    assert "rascunho" in reply.lower() or "prévia" in reply.lower()


def test_prototype_generator_uses_distinct_visual_themes_per_niche(agent_client: TestClient):
    from app.services.prototype_generator import resolve_niche_theme

    assert resolve_niche_theme("Clínica Odontológica")["key"] == "saude_estetica"
    assert resolve_niche_theme("Escritório de Advocacia")["key"] == "juridico_corporativo"
    assert resolve_niche_theme("Imobiliária e Corretora")["key"] == "imobiliario_arquitetura"
    assert resolve_niche_theme("Barbearia")["key"] == "servicos_locais_energia"

    r_odonto = agent_client.post(
        "/api/leads",
        json={
            "title": "Clínica Sorriso Real",
            "category": "Clínica Odontológica",
            "phone": "(19) 99123-4567",
            "city": "Piracicaba",
            "state": "SP",
            "niche_slug": "clinicas-odontologicas",
            "run_xray": False,
        },
    )
    assert r_odonto.status_code == 200
    odonto_id = int(r_odonto.json()["id"])

    r_adv = agent_client.post(
        "/api/leads",
        json={
            "title": "Silva & Mendes Advocacia",
            "category": "Escritório de Advocacia",
            "phone": "(19) 99777-8899",
            "city": "Piracicaba",
            "state": "SP",
            "niche_slug": "escritorios-advocacia",
            "run_xray": False,
        },
    )
    assert r_adv.status_code == 200
    adv_id = int(r_adv.json()["id"])

    p_odonto = agent_client.post(
        f"/api/agent/leads/{odonto_id}/generate-prototype",
        json={"scope_override": "SISTEMA_SOB_MEDIDA"},
    )
    p_adv = agent_client.post(
        f"/api/agent/leads/{adv_id}/generate-prototype",
        json={},
    )
    assert p_odonto.status_code == 200
    assert p_adv.status_code == 200

    prev_odonto = agent_client.get(f"/api/agent/prototypes/{odonto_id}/preview").text
    prev_adv = agent_client.get(f"/api/agent/prototypes/{adv_id}/preview").text

    assert 'name="niche-theme" content="saude_estetica"' in prev_odonto
    assert 'name="niche-theme" content="juridico_corporativo"' in prev_adv
    assert "bg-[#F8FAFC]" in prev_odonto
    assert "bg-[#0B111E]" in prev_adv
    assert 'id="agendamento"' in prev_odonto
    assert "simularReserva()" in prev_odonto
    assert "nota fiscal" not in prev_odonto.lower()
    assert "nota fiscal" not in prev_adv.lower()


def test_list_agent_messages_returns_latest_and_echo_never_false_pauses_after_many_turns(agent_client: TestClient):
    from app.database import append_agent_message, list_agent_messages

    lead_id = _create_sample_lead(agent_client)
    queue_id = agent_client.post(
        "/api/outreach/enqueue", json={"lead_ids": [lead_id], "channels": ["whatsapp"]}
    ).json()["queue_ids"][0]
    conf = agent_client.post(f"/api/outreach/{queue_id}/confirm-send", json={}).json()
    conv_id = conf["conversation"]["id"]

    for idx in range(1, 16):
        append_agent_message(conv_id, role="user", direction="inbound", content=f"msg cliente {idx}")
        append_agent_message(conv_id, role="model", direction="outbound", content=f"msg agente {idx}")

    latest_8 = list_agent_messages(conv_id, limit=8)
    assert len(latest_8) == 8
    assert latest_8[-1]["content"] == "msg agente 15"
    assert [m["id"] for m in latest_8] == sorted(m["id"] for m in latest_8)

    # Eco da 15ª mensagem não pode causar falsa auto-pausa
    r_echo = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": True,
                "wasSentByApi": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "msg agente 15",
            },
        },
    )
    assert r_echo.status_code == 200
    assert r_echo.json()["ignored"] is True
    assert r_echo.json()["reason"] == "from_me_recent_echo"
    assert agent_client.get(f"/api/agent/conversations/{conv_id}").json()["conversation"]["status"] == "active"


def test_pesquisa_dor_mode_accepts_tax_pain_extracts_insights_and_never_sells(agent_client: TestClient):
    # Ativa modo pesquisa_dor
    assert agent_client.put("/api/agent/settings", json={"agent_mode": "pesquisa_dor"}).status_code == 200

    r_lead = agent_client.post(
        "/api/leads",
        json={
            "title": "Contabilidade Silva & Associados",
            "category": "Escritório de Contabilidade",
            "phone": "(19) 99123-9988",
            "city": "Piracicaba",
            "state": "SP",
            "niche_slug": "contabilidade-consultoria",
            "run_xray": False,
        },
    )
    assert r_lead.status_code == 200
    lead_id = int(r_lead.json()["id"])

    queue_id = agent_client.post(
        "/api/outreach/enqueue", json={"lead_ids": [lead_id], "channels": ["whatsapp"]}
    ).json()["queue_ids"][0]
    conf = agent_client.post(f"/api/outreach/{queue_id}/confirm-send", json={}).json()
    assert conf["conversation"]["conversation_mode"] == "pesquisa_dor"
    assert "pesquisa" in conf["sent_message"].lower()

    # Contador responde citando dor com nota fiscal, DAS e SPED (não deve disparar recusa fiscal nem venda)
    r1 = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Nossa maior dor hoje é cliente atrasando nota fiscal XML, guia DAS de imposto e SPED em cima da hora no WhatsApp",
            },
        },
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["ok"] is True
    assert d1["action"] == "research_turn"
    assert d1["mode"] == "pesquisa_dor"
    assert "não fazemos" not in d1["reply"].lower()
    assert "R$" not in d1["reply"]

    # 2º turno de aprofundamento + 3º turno aceitando ver rascunho futuro
    r2 = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "A equipe perde quase dois dias por semana cobrando documento no WhatsApp um por um",
            },
        },
    )
    assert r2.status_code == 200 and r2.json()["action"] == "research_turn"

    r3 = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Pode mandar sim quando tiver pronto",
            },
        },
    )
    assert r3.status_code == 200

    insights = agent_client.get("/api/agent/research-insights").json()
    assert insights["summary"]["total_conversations"] >= 1
    assert insights["summary"]["abertura_positiva"] >= 1
    row = insights["insights"][0]
    assert row["lead_id"] == lead_id
    assert "Atraso/falta de documentos e notas do cliente" in row["dores_categorias"]
    assert "Cobrança de guias, impostos e vencimentos" in row["dores_categorias"]
    assert "Atendimento repetitivo e dúvidas no WhatsApp" in row["dores_categorias"]


def test_validacao_mvp_mode_captures_refinement_and_price_willingness(agent_client: TestClient):
    r_lead = agent_client.post(
        "/api/leads",
        json={
            "title": "Contábil Horizonte",
            "category": "Contabilidade",
            "phone": "(19) 99555-4433",
            "city": "Limeira",
            "state": "SP",
            "niche_slug": "contabilidade-consultoria",
            "run_xray": False,
        },
    )
    lead_id = int(r_lead.json()["id"])
    queue_id = agent_client.post(
        "/api/outreach/enqueue", json={"lead_ids": [lead_id], "channels": ["whatsapp"], "mode": "validacao_mvp"}
    ).json()["queue_ids"][0]
    conf = agent_client.post(f"/api/outreach/{queue_id}/confirm-send", json={}).json()
    conv_id = conf["conversation"]["id"]
    assert conf["conversation"]["conversation_mode"] == "validacao_mvp"

    r_neg = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Ainda não atende porque falta alerta automático para cliente atrasado",
            },
        },
    )
    assert r_neg.status_code == 200
    assert r_neg.json()["action"] == "mvp_validation_turn"
    assert r_neg.json()["research_signals"]["mvp_validado"] is False
    assert len(r_neg.json()["research_signals"]["feedback_lapidacao"]) == 1

    r_pos = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Se tiver esse alerta automático eu pagaria uns R$ 250 por mês tranquilo",
            },
        },
    )
    assert r_pos.status_code == 200
    assert r_pos.json()["research_signals"]["mvp_validado"] is True
    assert "250" in r_pos.json()["research_signals"]["preco_disposto_pagar"]
    conv_detail = agent_client.get(f"/api/agent/conversations/{conv_id}").json()["conversation"]
    assert conv_detail["collected_requirements"]["mvp_validado"] is True


def test_ai_provider_strips_thinking_and_uses_active_models(monkeypatch):
    import io
    import json as pyjson
    from app.services import ai_provider

    monkeypatch.delenv("PAINEL_AI_OFFLINE", raising=False)
    monkeypatch.setattr(
        ai_provider,
        "load_ai_keys",
        lambda _p=None: {
            "file_found": True,
            "source_path": "mock",
            "openrouter_keys": ["sk-or-v1-test"],
            "nvidia_keys": ["nvapi-test"],
            "gemini_keys": [],
        },
    )

    called_models = []

    class FakeResp:
        def __init__(self, body_dict):
            self._data = pyjson.dumps(body_dict).encode("utf-8")

        def read(self):
            return self._data

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=10.0):
        payload = pyjson.loads(req.data.decode("utf-8"))
        called_models.append(payload["model"])
        return FakeResp(
            {"choices": [{"message": {"content": "<think>pensamento interno</think>\nOpa, tudo certo por aqui!"}}]}
        )

    monkeypatch.setattr(ai_provider.urllib.request, "urlopen", fake_urlopen)
    reply, provider = ai_provider.call_llm_chat("sys", [{"role": "user", "content": "oi"}])
    assert reply == "Opa, tudo certo por aqui!"
    assert provider == "nvidia:nvidia/nemotron-3.5-lightning-30b-a3b"
    assert called_models == ["nvidia/nemotron-3.5-lightning-30b-a3b"]


def test_apenas_disparo_mode_sends_first_message_and_never_auto_replies(agent_client: TestClient):
    from app.services.whatsapp_agent import OUTBOX_LOG

    OUTBOX_LOG.clear()
    agent_client.put("/api/agent/settings", json={"agent_mode": "apenas_disparo", "auto_prepare_batch_size": 10})
    lead_id = _create_sample_lead(agent_client)
    queue_id = agent_client.post(
        "/api/outreach/enqueue",
        json={"lead_ids": [lead_id], "channels": ["whatsapp"], "mode": "apenas_disparo"},
    ).json()["queue_ids"][0]

    r_send = agent_client.post(f"/api/outreach/{queue_id}/confirm-send", json={})
    assert r_send.status_code == 200
    data_send = r_send.json()
    assert data_send["ok"] is True
    assert data_send["conversation"]["conversation_mode"] == "apenas_disparo"
    assert data_send["conversation"]["status"] == "paused_by_human"
    assert len(OUTBOX_LOG) == 1

    # Quando o cliente responde no WhatsApp, o sistema registra a mensagem e atualiza o status do lead,
    # mas NÃO aciona a IA e NÃO envia nenhuma resposta automática.
    r_reply = agent_client.post(
        "/api/agent/webhook?immediate=true",
        json={
            "EventType": "messages",
            "message": {
                "fromMe": False,
                "isGroup": False,
                "type": "text",
                "chatid": "5519999958516@s.whatsapp.net",
                "text": "Oi! Tenho interesse sim, como funciona?",
            },
        },
    )
    assert r_reply.status_code == 200
    rep = r_reply.json()
    assert rep["ok"] is True
    assert rep["ignored"] is True
    assert rep["reason"] == "first_message_only_human_negotiates"
    # Nenhuma mensagem extra foi enviada pela IA
    assert len(OUTBOX_LOG) == 1
    lead_after = agent_client.get(f"/api/leads/{lead_id}").json()
    assert lead_after["lead_status"] == "respondeu"



