# Sprint Atual: Agente Multi-Modo (Pesquisa Sutil, MVP & Venda) + Contabilidades Piracicaba/Região

- **Projeto**: Painel de Busca (`c:\Projetos Quecine\Painel de Busca`)
- **Data de Início**: 18/11/2026 às 07:17
- **Status**: Concluído (100%)
- **Repositório GitHub**: `https://github.com/Gallo41/painel-de-busca.git`

---

## 🎯 Objetivo da Sprint
Evoluir o Agente WhatsApp e a base de leads para viabilizar a estratégia em 3 etapas com escritórios de contabilidade em **Piracicaba e região** sem perder o fluxo comercial legado:
1. **Correção dos 4 Bugs Raiz da IA & Bridge**:
   - Corrigir `list_agent_messages()` (que retornava apenas as 8 mensagens *mais antigas*, causando amnésia e auto-pausa falsa em `_was_just_sent_by_agent`).
   - Atualizar cascata Multi-IA em `ai_provider.py` (remover modelos descontinuados/vazios, usar `nvidia/nemotron-3.5-lightning-30b-a3b` / `google/gemma-4-31b-it` / OpenRouter free e todas as chaves).
   - Evitar cortes no meio das frases (`max_tokens=380` com fechamento limpo) e corrigir `ReferenceError` em `POST /sessions/reset` no `whatsapp_bridge/server.js`.
2. **Agente Multi-Modo (Opção A)**:
   - `pesquisa_dor` (Etapa 1): conversa sutil sem venda/preço/trava anti-fiscal cega, extrai categorias de dor contábil para `collected_requirements` e consolida em `/api/agent/research-insights`.
   - `validacao_mvp` (Etapa 3): validação sutil do MVP e quanto o escritório pagaria, registrando `feedback_lapidacao` ou `preco_disposto_pagar`.
   - `venda_comercial`: preserva 100% do fluxo original de sites/sistemas para outros nichos.
3. **Varredura Real de Contabilidades (Piracicaba + região)** via motor Docker Google Maps + Raio-X HTTP/SSL/CMS, mantendo `test_mode=1` e `auto_send_enabled=0` (nenhum envio automático a clientes reais).

---

## 📋 Checklist de Progresso Obrigatório (Regra dos 10%)

- [x] **10%** - Abertura da Sprint no `Sprint atual.md`, Operador (`C:\Projetos Soft\Operador\Projetos\Painel de Busca\Sprint atual.md`) e `task.md`
- [x] **20%** - Correção de banco (`list_agent_messages`) + migração `agent_mode` / `conversation_mode` + `list_research_insights` (`app/database.py`, `app/models.py`)
- [x] **30%** - Correção do provedor Multi-IA (`app/services/ai_provider.py`): modelos ativos, todas as chaves e sanitização `<think>`
- [x] **40%** - Motor Multi-Modo no Agente (`app/services/whatsapp_agent.py`): `pesquisa_dor`, `validacao_mvp`, `venda_comercial`, extração de dores e `max_tokens=380`
- [x] **50%** - Fix `/sessions/reset` no Micro-Bridge (`whatsapp_bridge/server.js`) e validação `npm test`
- [x] **60%** - Scripts de abordagem sutil, segmento Contabilidade e coordenadas regionais (`outreach_generator.py`, `deal_ranker.py`, `maps_scraper.py`, `niches_catalog.py`)
- [x] **70%** - Rotas API e UI Multi-Modo + Painel de Dores Mapeadas (`agent_router.py`, `outreach_router.py`, `app/static/app.js`)
- [x] **80%** - Varredura real de Contabilidades em Piracicaba + região (256 escritórios via Docker Google Maps + Raio-X) e preparo de 20 itens `pesquisa_dor` em `test_mode=1`
- [x] **90%** - Novos testes automatizados + execução completa `pytest` (`85 passed`) e `node --test` (`7 passed`)
- [x] **100%** - Atualização Graphify (`graphify update .`), fechamento da Sprint e commit seguro revisado (staging explícito)

---

## 📝 Diário de Bordo & Checkpoints Salvos (10% em 10%)
| % Concluído | Data / Hora | Descrição do Progresso / Entrega Parcial | Arquivos Modificados |
| :---: | :---: | :--- | :--- |
| **10%** | 18/11/2026 07:18 | Abertura da Sprint Opção A (Agente Multi-Modo + Contabilidades Piracicaba/Região) e espelhamento no Operador e `task.md`. | `Sprint atual.md`, `Operador/.../Sprint atual.md`, `task.md` |
| **20%** | 18/11/2026 07:20 | Corrigida amnésia `list_agent_messages` (retorna últimas N mensagens em ordem cronológica), adicionados `agent_mode`, `conversation_mode` e `list_research_insights`. | `app/database.py`, `app/models.py` |
| **30%** | 18/11/2026 07:21 | Provedor Multi-IA corrigido: removidos modelos descontinuados/vazios (`llama-3.2-90b` 410 Gone / `dots-3`), priorizados `nemotron-3.5-lightning-30b-a3b` (~0.6s) + `gemma-4-31b-it`, uso de todas as chaves e limpeza `<think>`. | `app/services/ai_provider.py` |
| **40%** | 18/11/2026 07:23 | Implementados modos `pesquisa_dor` (Etapa 1 sutil sem venda/trava fiscal cega + extração de dores), `validacao_mvp` (Etapa 3) e `venda_comercial` no motor do agente (`max_tokens=380`, histórico 12 msgs). | `app/services/whatsapp_agent.py` |
| **50%** | 18/11/2026 07:24 | Corrigido `ReferenceError` em `POST /sessions/reset` no Micro-Bridge; `7 passed` no `node --test` e `79 passed` no `pytest`. | `whatsapp_bridge/server.js` |
| **60%** | 18/11/2026 07:26 | Adicionados scripts sutis `whatsapp_pesquisa` / `whatsapp_mvp`, segmento `contabilidade`, filtro estrito por nicho + grade/coordenadas Piracicaba e região. | `outreach_generator.py`, `deal_ranker.py`, `maps_scraper.py`, `niches_catalog.py` |
| **70%** | 18/11/2026 07:27 | Rotas `/api/agent/research-insights` e `/conversations/{id}/mode`, seleção de modo no enfileiramento e UI na aba `🤖 Agente & Fila` (`79 passed`). | `agent_router.py`, `outreach_router.py`, `app/static/app.js` |
| **80%** | 18/11/2026 11:19 | Coleta real no Docker `gmaps-scraper` + HTTP/SSL/CMS em 171 sites: **256 escritórios contábeis** (Piracicaba 122, Rio Claro 26, Americana 24, SBO 23, Limeira 20, São Pedro 17, Capivari 15, Charqueada 4, Saltinho 3, Rio das Pedras 2; 64 com WhatsApp direto, 182 fixo, 1 IG). `agent_mode='pesquisa_dor'`, `test_mode=1`, 20 itens `ready` na fila sem disparo real. | `data/painel_busca.db` (local), `app/services/maps_scraper.py` |
| **90%** | 18/11/2026 11:20 | Novos testes para histórico >8 msgs, modo pesquisa (sem recusa fiscal), validação MVP, `_strip_thinking_blocks`, segmento contabilidade e detecção acentuada. Smoke test LLM real em 1.17s (`nemotron-3.5-lightning-30b-a3b`), `85 passed` no `pytest` e `7 passed` no `node --test`. | `tests/test_whatsapp_agent.py`, `tests/test_deal_ranker.py`, `tests/test_maps_scraper.py` |
| **100%** | 18/11/2026 11:21 | Grafo AST atualizado via `graphify update .` (975 nós, 2421 arestas, 60 comunidades), fechamento da Sprint no Operador/`task.md` e commit seguro com staging explícito. | `graphify-out/`, `Sprint atual.md`, `task.md` |
| **Ajuste** | 18/11/2026 11:38 | Configuração do número de teste para 19999958516 (`5519999958516`), suporte a teste em aparelho único (desambiguação cliente de teste vs comando chefe) e testes atualizados (`85 passed`, `7 passed`). | `app/database.py`, `app/services/whatsapp_agent.py`, `app/static/app.js`, `tests/test_whatsapp_agent.py` |

---

<details>
<summary>Histórico da Sprint Anterior (09/11/2026–11/11/2026 — Agente WhatsApp, Ranking, Fila e Bridge V5 — Concluída 100%)</summary>

| Marco | Data / Hora | Descrição | Arquivos |
| :---: | :---: | :--- | :--- |
| **10%–100%** | 09/11/2026 | Ecossistema completo WhatsApp (Skill Barbearia), Consulta Preço Chefe, Protótipo IA, Bridge QR Code e 49 testes. | `app/`, `whatsapp_bridge/`, `tests/test_whatsapp_agent.py` |
| **Ajustes & Fixes** | 10/11/2026 | Aba `#agente`, fix `@lid`, replay `code=408`, Ranking de Leads, Aba `#analise`, preparo em lote/auto, E2EE V1–V3 e humanização. | `deal_ranker.py`, `analise.js`, `whatsapp_bridge/`, `whatsapp_agent.py` |
| **Bridge V4/V5 & Abordagem** | 11/11/2026 | Blindagem Bridge V4, Fix E2EE Libsignal & PN (V5) com `7 passed` no `node --test` e `77 passed` no `pytest`; ajuste frase abordagem. | `whatsapp_bridge/`, `outreach_generator.py`, `deal_ranker.py`, `tests/` |

</details>

---
*Gerado e mantido automaticamente pelo protocolo de sincronismo Antigravity <-> Operador <-> Obsidian.*
