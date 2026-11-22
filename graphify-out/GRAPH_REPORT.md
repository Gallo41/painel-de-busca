# Graph Report - Painel de Busca  (2026-11-22)

## Corpus Check
- 69 files · ~80,695 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 8 file(s) not represented in the graph (top: .bat 5, (none) 1, .ico 1)

## Summary
- 979 nodes · 2440 edges · 65 communities (51 shown, 14 thin omitted)
- Extraction: 97% EXTRACTED · 3% INFERRED · 0% AMBIGUOUS · INFERRED: 67 edges (avg confidence: 0.87)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `6878903a`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- business_discovery.py
- scrape.py
- app.js
- bridge_fix.test.js
- digitsOnly
- 🚀 Guia de Instalação e Uso Rápido — Painel de Busca
- test_whatsapp_agent.py
- test_deal_ranker.py
- Regra Mandatória: Commit e Sincronização Automática com GitHub
- Cluster 9: app/__init__.py
- Cluster 10: routers/__init__.py
- Cluster 11: services/__init__.py
- Cluster 12: post-commit
- Cluster 13: git-auto-sync.ps1
- README Painel de Busca
- Sprint Atual
- esc
- Empresa de agentes do Painel de Busca
- analista
- atendente
- contador
- copywriter
- desenvolvedor
- dev-seguranca
- gerente-geral
- gestor-de-trafego
- pesquisador
- testador
- vendedor
- web-designer
- Mapa do projeto
- AGENTS.md
- database.py
- outreach_router.py
- server.js
- main.py
- 2. Arquitetura Técnica e Componentes
- package.json
- PersistentMessageStore
- analise.js
- renderRows
- whatsapp_agent.py
- dependencies
- bindShortcuts
- renderDetail
- initDashboard
- leads_router.py
- maps_scraper.py
- test_maps_scraper.py
- startWhatsApp
- test_installer_integrity.py
- harvest_completed_docker_jobs_for_city
- KeyedSendQueue
- onFilterChange
- process_and_save_lead
- models.py
- contact_links
- api_tool_discover_companies_by_cnae
- api_tool_delete_maps_job

## God Nodes (most connected - your core abstractions)
1. `get_connection()` - 45 edges
2. `get_agent_settings()` - 30 edges
3. `suggest_price()` - 25 edges
4. `generate_agent_reply()` - 24 edges
5. `get_lead()` - 23 edges
6. `process_and_save_lead()` - 23 edges
7. `list_outreach_queue()` - 21 edges
8. `process_incoming_webhook()` - 21 edges
9. `prepare_queue_batch()` - 20 edges
10. `generate_prototype_for_lead()` - 20 edges

## Surprising Connections (you probably didn't know these)
- `2.3. Motor do Agente WhatsApp (`app/services/whatsapp_agent.py`)` --references--> `moeda_br()`  [INFERRED]
  docs/superpowers/specs/2026-11-09-whatsapp-agent-prototype-design.md → app/services/whatsapp_agent.py
- `test_is_social_or_directory_url()` --calls--> `is_social_or_directory_url()`  [INFERRED]
  tests/test_business_discovery.py → app/services/business_discovery.py
- `test_suggest_domain_br_strips_accents_and_stopwords()` --calls--> `suggest_domain_br()`  [INFERRED]
  tests/test_business_discovery.py → app/services/business_discovery.py
- `test_check_site_availability_and_ssl_offline_domain()` --calls--> `check_site_availability_and_ssl()`  [INFERRED]
  tests/test_business_discovery.py → app/services/business_discovery.py
- `test_build_casadosdados_links()` --calls--> `build_casadosdados_links()`  [INFERRED]
  tests/test_business_discovery.py → app/services/business_discovery.py

## Import Cycles
- None detected.

## Communities (65 total, 14 thin omitted)

### Community 0 - "business_discovery.py"
Cohesion: 0.06
Nodes (35): build_casadosdados_links(), check_registro_br_availability(), check_site_availability_and_ssl(), _default_http_get(), discover_companies_by_cnae_and_city(), extract_hostname(), format_cnpj(), is_social_or_directory_url() (+27 more)

### Community 1 - "scrape.py"
Cohesion: 0.12
Nodes (12): collect_keywords(), enrich_emails(), enrich_socials(), work(), _find_socials(), geocode(), grid_cells(), in_bbox() (+4 more)

### Community 2 - "app.js"
Cohesion: 0.08
Nodes (31): ALL_LEADS, ALL_NICHES, approvePriceFromModal(), buildAgentFullDashboardHtml(), changeAgentMode(), confirmAndSendAllReady(), confirmAndSendQueueItem(), CURRENT_LEADS (+23 more)

### Community 3 - "bridge_fix.test.js"
Cohesion: 0.11
Nodes (15): ensureBaileysPatched(), fs, OLD_MARKERS, patchFile(), patchMessagesRecv(), patchMessagesSend(), patchSessionCipher(), path (+7 more)

### Community 4 - "digitsOnly"
Cohesion: 0.29
Nodes (13): digitsOnly(), fs, normalizeLidJid(), path, phonesMatchSimple(), resolveSendTargetJid(), toWhatsappJid(), loadInboundLidChats() (+5 more)

### Community 5 - "🚀 Guia de Instalação e Uso Rápido — Painel de Busca"
Cohesion: 0.22
Nodes (8): 1. O instalador avisou que o Python não foi encontrado e o winget falhou, 2. Porta 8090 já em uso, 3. Como gerar um executável `.exe` independente?, 💻 Como Abrir no Dia a Dia, ⚙️ Dúvidas Frequentes & Resolução de Problemas, 🚀 Guia de Instalação e Uso Rápido — Painel de Busca, ⚡ Instalação em 1 Clique (Método Recomendado), 🛡️ Sistema com Auto-Cura Integrado

### Community 6 - "test_whatsapp_agent.py"
Cohesion: 0.07
Nodes (23): create_app(), client(), client(), test_ranking_endpoint_groups_by_real_segment_and_filters(), client(), test_live_maps_scrape_piracicaba_utf8_safe(), test_piracicaba_search_job_no_charmap_error_and_ready_reports(), agent_client() (+15 more)

### Community 7 - "test_deal_ranker.py"
Cohesion: 0.08
Nodes (56): init_db(), list_outreach_queue(), _band_reais(), build_analytics(), build_outreach_plan(), _catalog(), _cell(), compact_item() (+48 more)

### Community 8 - "Regra Mandatória: Commit e Sincronização Automática com GitHub"
Cohesion: 0.50
Nodes (3): Diretrizes de Commit Automático, Regra Mandatória: Commit e Sincronização Automática com GitHub, Repositório Oficial

### Community 9 - "Cluster 9: app/__init__.py"
Cohesion: 0.14
Nodes (13): Global Constraints, Painel de Busca & Prospecção de Leads Implementation Plan, Review Focus, Task 10 (100%): Grafo de Conhecimento Graphify (`graphify-out/`), Documentação (`README.md`) e Validação Final, Task 1 (10%): Onboarding Padrão Delbor, Repositório GitHub, Spec e Plano, Task 2 (20%): Camada de Banco de Dados SQLite e Modelos (`app/database.py`), Task 3 (30%): Catálogo de Nichos & Integração com `google-maps-scraper` (`app/services/maps_scraper.py`), Task 4 (40%): Módulo "Achar o Negócio" — Registro.br RDAP, Health Check e Casa dos Dados (`app/services/business_discovery.py`) (+5 more)

### Community 10 - "Cluster 10: routers/__init__.py"
Cohesion: 0.22
Nodes (8): 1. Iniciar o Painel Web, 2. (Opcional) Subir o Motor Docker do Google Maps Scraper, 🛠️ As 8 Ferramentas Integradas no Motor, 🤖 Base Pré-Pronta para o Projeto Futuro de Automação de Contato, Coluna 1 — Achar o Negócio (`app/services/business_discovery.py` + `maps_scraper.py`), Coluna 2 — Raio-X do Site Atual (`app/services/site_xray.py`), 🚀 Como Usar no Dia a Dia, Painel de Busca, Raio-X & Prospecção de Leads (Freelancers)

### Community 11 - "Cluster 11: services/__init__.py"
Cohesion: 0.25
Nodes (7): 1. Visão Geral e Objetivo, 2. Arquitetura do Sistema, 3. Modelo de Dados (SQLite), 4. Tratamento de Erros e Limites, Coluna 1 — Achar o Negócio (`business_discovery`), Coluna 2 — Raio-X do Site Atual (`site_xray`), Especificação Arquitetural — Painel de Busca, Raio-X e Prospecção de Leads

### Community 12 - "Cluster 12: post-commit"
Cohesion: 0.33
Nodes (5): 1. Registro Obrigatório no Início da Tarefa / Sprint, 2. Checkpoint Incremental de 10 em 10% (Salvamento Seguro), 3. Economia de Tokens com Graphify e Obsidian, 4. Sincronismo Antigravity <-> Claudinho / OpenCode, Regra Mandatória: Sprint, Checkpoint 10% e Sincronismo com Obsidian

### Community 13 - "Cluster 13: git-auto-sync.ps1"
Cohesion: 0.33
Nodes (5): 📋 Checklist de Progresso Obrigatório (Regra dos 10%), 📝 Diário de Bordo & Checkpoints Salvos (10% em 10%), 🎯 Objetivo da Sprint, Próximo passo, Sprint Atual: Embutir as 8 Ferramentas Nativamente no Painel (Zero Links Externos) & Motor Docker Ativo

### Community 22 - "esc"
Cohesion: 0.21
Nodes (16): checkQuickDomain(), esc(), loadNiches(), openManualLeadModal(), populateEmbeddedToolsFromLead(), renderAgentDashboardView(), renderAll4RightColumnScanners(), renderNichesGrid() (+8 more)

### Community 23 - "Empresa de agentes do Painel de Busca"
Cohesion: 0.22
Nodes (8): Como começar, Empresa de agentes do Painel de Busca, Finalidade e estado real, Fluxo de trabalho, Gemini, DeepSeek e outras IAs, Registro mínimo de tarefa e repasse, Responsabilidades, Skills e qualidade

### Community 24 - "analista"
Cohesion: 0.40
Nodes (4): analista, Entrega e repasse, Papel e modo de trabalho, Regras obrigatórias

### Community 25 - "atendente"
Cohesion: 0.40
Nodes (4): atendente, Entrega e repasse, Papel e modo de trabalho, Regras obrigatórias

### Community 26 - "contador"
Cohesion: 0.40
Nodes (4): contador, Entrega e repasse, Papel e modo de trabalho, Regras obrigatórias

### Community 27 - "copywriter"
Cohesion: 0.40
Nodes (4): copywriter, Entrega e repasse, Papel e modo de trabalho, Regras obrigatórias

### Community 28 - "desenvolvedor"
Cohesion: 0.40
Nodes (4): desenvolvedor, Entrega e repasse, Papel e modo de trabalho, Regras obrigatórias

### Community 29 - "dev-seguranca"
Cohesion: 0.40
Nodes (4): dev-seguranca, Entrega e repasse, Papel e modo de trabalho, Regras obrigatórias

### Community 30 - "gerente-geral"
Cohesion: 0.40
Nodes (4): Entrega e repasse, gerente-geral, Papel e modo de trabalho, Regras obrigatórias

### Community 31 - "gestor-de-trafego"
Cohesion: 0.40
Nodes (4): Entrega e repasse, gestor-de-trafego, Papel e modo de trabalho, Regras obrigatórias

### Community 32 - "pesquisador"
Cohesion: 0.40
Nodes (4): Entrega e repasse, Papel e modo de trabalho, pesquisador, Regras obrigatórias

### Community 33 - "testador"
Cohesion: 0.40
Nodes (4): Entrega e repasse, Papel e modo de trabalho, Regras obrigatórias, testador

### Community 34 - "vendedor"
Cohesion: 0.40
Nodes (4): Entrega e repasse, Papel e modo de trabalho, Regras obrigatórias, vendedor

### Community 35 - "web-designer"
Cohesion: 0.40
Nodes (4): Entrega e repasse, Papel e modo de trabalho, Regras obrigatórias, web-designer

### Community 36 - "Mapa do projeto"
Cohesion: 0.40
Nodes (4): Aplicação observada, Camada de agentes, Contexto, Git e Graphify, Mapa do projeto

### Community 38 - "database.py"
Cohesion: 0.11
Nodes (44): claim_next_outreach(), create_price_consultation(), create_search_job(), deduplicate_existing_leads_db(), delete_agent_messages_after(), _deserialize_conversation(), _deserialize_job(), _deserialize_lead() (+36 more)

### Community 39 - "outreach_router.py"
Cohesion: 0.17
Nodes (8): api_claim_next_outreach(), api_confirm_and_send_all_ready(), api_confirm_and_send_outreach_item(), api_enqueue_outreach(), api_export_outreach_ready(), api_list_outreach_queue(), api_prepare_outreach_batch(), api_update_outreach_item_status()

### Community 40 - "server.js"
Cohesion: 0.06
Nodes (33): activeInboundLidByPhone, app, AUTH_DIR, baileysLogger, {
  default: makeWASocket,
  useMultiFileAuthState,
  makeCacheableSignalKeyStore,
  DisconnectReason,
  fetchLatestBaileysVersion,
  extractMessageContent,
  normalizeMessageContent,
  jidNormalizedUser,
  generateMessageIDV2,
  BufferJSON,
}, {
  digitsOnly,
  normalizeLidJid,
  toWhatsappJid,
  phonesMatchSimple,
  resolveSendTargetJid,
  PersistentMessageStore,
  KeyedSendQueue,
}, { ensureBaileysPatched }, express (+25 more)

### Community 42 - "2. Arquitetura Técnica e Componentes"
Cohesion: 0.18
Nodes (10): 1. Visão Geral e Objetivos, 2.1. Persistência SQLite (`app/database.py`), 2.2. Provedor Multi-IA Resiliente (`app/services/ai_provider.py`), 2.3. Motor do Agente WhatsApp (`app/services/whatsapp_agent.py`), 2.4. Micro-Bridge WhatsApp QR Code (`whatsapp_bridge/`), 2.5. Fábrica de Protótipos via IA (`app/services/prototype_generator.py`), 2.6. Rotas de API e Interface no Painel (`app/routers/agent_router.py` & `app/static/`), 2. Arquitetura Técnica e Componentes (+2 more)

### Community 43 - "package.json"
Cohesion: 0.12
Nodes (15): @cacheable/node-cache, express, pino, qrcode, qrcode-terminal, @whiskeysockets/baileys, description, main (+7 more)

### Community 45 - "analise.js"
Cohesion: 0.12
Nodes (34): AN, AN_CHANNEL, AN_FLAG, AN_TIERS, anBars(), anBRL(), anBRLShort(), anExportCsv() (+26 more)

### Community 46 - "renderRows"
Cohesion: 0.35
Nodes (13): applyFilters(), hasNoSite(), isContacted(), labelStatus(), normStatus(), offerOf(), quickUpdateLeadStatus(), renderDecisionButtons() (+5 more)

### Community 47 - "whatsapp_agent.py"
Cohesion: 0.05
Nodes (73): append_agent_message(), br_phone_variants(), create_or_activate_agent_conversation(), get_active_conversation_by_chatid(), get_agent_conversation(), get_agent_settings(), get_latest_lead_prototype(), normalize_agent_mode() (+65 more)

### Community 48 - "dependencies"
Cohesion: 0.29
Nodes (7): dependencies, @cacheable/node-cache, express, pino, qrcode, qrcode-terminal, @whiskeysockets/baileys

### Community 49 - "bindShortcuts"
Cohesion: 0.50
Nodes (5): goToPage(), moveSelection(), onPageSizeChange(), selectLead(), showMoreRows()

### Community 50 - "renderDetail"
Cohesion: 0.16
Nodes (17): buildPaginationButtons(), cleanWhatsAppNumber(), enqueueSelectedLeads(), enqueueSingleLead(), fmtInt(), fmtRating(), formatPhoneDisplay(), loadHealthAndStats() (+9 more)

### Community 51 - "initDashboard"
Cohesion: 0.18
Nodes (13): bindShortcuts(), closeDetailOverlay(), closeLeadModal(), closeManualModal(), closeQueueModal(), initDashboard(), initTheme(), loadLeads() (+5 more)

### Community 52 - "leads_router.py"
Cohesion: 0.15
Nodes (18): api_casadosdados_links(), api_check_registro_br(), api_get_executive_summary(), api_get_lead(), api_health(), api_leads_ranking(), api_list_jobs(), api_list_leads() (+10 more)

### Community 53 - "maps_scraper.py"
Cohesion: 0.22
Nodes (9): check_scraper_engine_health(), _clean_maps_address(), delete_engine_job(), geocode_city_embedded(), infer_niche_slug_from_row(), list_engine_jobs(), run_live_maps_scrape(), start_scraper_engine_docker() (+1 more)

### Community 54 - "test_maps_scraper.py"
Cohesion: 0.21
Nodes (11): build_keywords_for_job(), generate_sample_leads_for_niches(), normalize_whatsapp_br(), parse_csv_content_to_leads(), get_niches_by_slugs(), test_build_keywords_for_job(), test_default_niches_catalog_completeness(), test_generate_sample_leads_for_niches() (+3 more)

### Community 55 - "startWhatsApp"
Cohesion: 0.22
Nodes (8): extractMessageText(), forwardToFastApi(), getMessage(), httpServer, recordProcessedId(), saveInboundLidChats(), scheduleReconnect(), startWhatsApp()

### Community 56 - "test_installer_integrity.py"
Cohesion: 0.70
Nodes (3): test_gitignore_protects_binaries_and_builds(), test_installer_assets_exist(), test_installer_scripts_contain_key_routines()

### Community 59 - "onFilterChange"
Cohesion: 0.29
Nodes (7): applyQuickTab(), clearAllFilters(), kpiClick(), onFilterChange(), onInlineSearch(), setStatusFilter(), toggleDomainFreeFilter()

### Community 60 - "process_and_save_lead"
Cohesion: 0.12
Nodes (16): api_create_and_run_job(), api_create_manual_lead(), api_import_csv(), api_reanalyze_lead(), auto_replenish_queue(), build_executive_summary_report(), build_ready_report_for_lead(), generate_outreach_scripts() (+8 more)

### Community 61 - "models.py"
Cohesion: 0.24
Nodes (12): AgentSettingsUpdate, AgentWebhookPayload, BossManualReplyRequest, LeadManagementUpdate, ManualLeadCreate, OutreachClaimRequest, OutreachEnqueueRequest, OutreachStatusUpdate (+4 more)

### Community 62 - "contact_links"
Cohesion: 0.28
Nodes (6): contact_links(), work(), extract_emails(), _fetch_cached(), _fetch_html(), _host()

### Community 63 - "api_tool_discover_companies_by_cnae"
Cohesion: 0.40
Nodes (3): api_tool_discover_companies_by_cnae(), CnpjDiscoverRequest, CsvImportRequest

## Knowledge Gaps
- **2 isolated node(s):** `README Painel de Busca`, `Sprint Atual`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 351 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **14 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `create_app()` connect `test_whatsapp_agent.py` to `database.py`, `test_deal_ranker.py`?**
  _High betweenness centrality (0.020) - this node is a cross-community bridge._
- **What connects `README Painel de Busca`, `Sprint Atual` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `business_discovery.py` be split into smaller, more focused modules?**
  _Cohesion score 0.061457418788410885 - nodes in this community are weakly interconnected._
- **Why does `moeda_br()` connect `whatsapp_agent.py` to `2. Arquitetura Técnica e Componentes`?**
  _High betweenness centrality (0.014) - this node is a cross-community bridge._
- **Should `scrape.py` be split into smaller, more focused modules?**
  _Cohesion score 0.12 - nodes in this community are weakly interconnected._
- **Why does `get_agent_settings()` connect `whatsapp_agent.py` to `database.py`, `test_deal_ranker.py`, `outreach_router.py`, `leads_router.py`, `process_and_save_lead`?**
  _High betweenness centrality (0.013) - this node is a cross-community bridge._
- **Should `app.js` be split into smaller, more focused modules?**
  _Cohesion score 0.08250355618776671 - nodes in this community are weakly interconnected._