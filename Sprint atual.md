# Sprint Atual: Fila 10/Dia para os 146 Leads Sem Site (Apenas 1ª Mensagem — Sem IA no WhatsApp)

- **Projeto**: Painel de Busca (`c:\Projetos Quecine\Painel de Busca`)
- **Data de Início**: 22/11/2026 às 15:56
- **Status**: Concluído (100%)
- **Repositório GitHub**: `https://github.com/Gallo41/painel-de-busca.git`

---

## 🎯 Objetivo da Sprint
Organizar a campanha comercial focada exclusivamente nos **146 leads sem site** em lotes de **10 por dia**, desativando as respostas automáticas da IA no WhatsApp para que o sistema dispare **apenas a 1ª mensagem de abertura** e o usuário conduza toda a conversa e negociação:
1. **Modo `apenas_disparo` (Apenas 1ª Mensagem — IA Desligada)**:
   - Dispara somente a 1ª mensagem comercial focada em empresas sem site no Google.
   - Já cria a conversa como `paused_by_human` (`pause_reason='apenas_1a_mensagem_humano_negocia'`).
   - Quando o cliente responde no WhatsApp, o webhook apenas registra a mensagem e marca o lead como `respondeu`, sem acionar o LLM nem enviar respostas automáticas.
2. **Filtro `only_no_website` e Lote Diário de 10 por Dia**:
   - Prioriza os **62 leads sem site com celular WhatsApp direto** (Dias 1 a 7, 10/dia) seguidos pelos **72 leads sem site com telefone comercial** (Dias 7 a 14, 10/dia).
   - Limpa os itens antigos da fila e já deixa o **Dia 1 (10 melhores leads sem site)** carregado como `ready` na fila.
   - Exporta o cronograma completo em `exports/fila_146_sem_site_10_por_dia.md` e `.csv`.

---

## 📋 Checklist de Progresso Obrigatório (Regra dos 10%)

- [x] **10%** - Abertura da Sprint no `Sprint atual.md`, Operador e `task.md`
- [x] **20%** - Adicionar modo `apenas_disparo` em `app/database.py` e `app/models.py` (`auto_prepare_batch_size=10`)
- [x] **30%** - Ajustar `app/services/whatsapp_agent.py` para enviar somente a 1ª mensagem no modo `apenas_disparo` e nunca responder automaticamente no webhook
- [x] **40%** - Evoluir `app/services/deal_ranker.py` e `app/routers/outreach_router.py` com filtro `only_no_website` e lotes de 10/dia
- [x] **50%** - Atualizar UI (`app/static/app.js` e `app/static/analise.js`) com modo `apenas_disparo`, lote de 10/dia e botão rápido `🌐 Puxar +10 Sem Site (10/dia)`
- [x] **60%** - Reorganizar `data/painel_busca.db`: limpar itens antigos, ativar `agent_mode='apenas_disparo'`, `auto_prepare_batch_size=10` e enfileirar o Dia 1 (10 leads sem site)
- [x] **70%** - Gerar cronograma completo dos 146 leads sem site divididos em 10 por dia (`exports/fila_146_sem_site_10_por_dia.md` e `.csv`)
- [x] **80%** - Adicionar testes automatizados para `apenas_disparo` e `only_no_website` em `tests/test_whatsapp_agent.py` e `tests/test_deal_ranker.py`
- [x] **90%** - Executar suíte completa de testes (`87 passed` no `pytest` e `7 passed` no `node --test`)
- [x] **100%** - Atualizar Graphify (`graphify update .`), sincronizar `Sprint atual.md` no Operador e concluir entrega

---

## 📝 Diário de Bordo & Checkpoints Salvos (10% em 10%)
| % Concluído | Data / Hora | Descrição do Progresso / Entrega Parcial | Arquivos Modificados |
| :---: | :---: | :--- | :--- |
| **10%–50%** | 22/11/2026 16:04 | Implementado modo `apenas_disparo` (envia só 1ª mensagem comercial e desliga auto-reply de IA), filtro `only_no_website` com lotes de 10/dia e botão no painel. | `app/database.py`, `app/models.py`, `app/services/whatsapp_agent.py`, `app/services/deal_ranker.py`, `app/routers/outreach_router.py`, `app/static/app.js`, `app/static/analise.js` |
| **60%–70%** | 22/11/2026 16:06 | Banco configurado com `agent_mode='apenas_disparo'`, `auto_prepare_batch_size=10`, Dia 1 (10 leads sem site) enfileirado em `ready` e cronograma de 14 dias gerado em `exports/fila_146_sem_site_10_por_dia.md` e `.csv`. | `data/painel_busca.db`, `exports/fila_146_sem_site_10_por_dia.md`, `exports/fila_146_sem_site_10_por_dia.csv` |
| **80%–100%** | 22/11/2026 16:08 | Testes automatizados (`87 passed` no `pytest`, `7 passed` no `node --test`) e atualização AST Graphify (979 nós, 2440 arestas). | `tests/test_whatsapp_agent.py`, `tests/test_deal_ranker.py`, `graphify-out/` |
