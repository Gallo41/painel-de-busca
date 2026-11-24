# Sprint Atual: Pivô para Serviços Locais & Automotivo + Portfólio Completo (7 Auto/Clima + 3 Contab/dia)

- **Projeto**: Painel de Busca (`c:\Projetos Quecine\Painel de Busca`)
- **Data de Início**: 23/11/2026 às 23:27
- **Status**: Concluído (100%)
- **Repositório GitHub**: `https://github.com/Gallo41/painel-de-busca.git`

---

## 🎯 Objetivo da Sprint
Pivotar a campanha comercial diária (10/dia em modo `apenas_disparo` — apenas 1ª mensagem, IA desligada para respostas) após feedbacks negativos no nicho odontológico/médico:
1. **Bloqueio de Saúde & Novos Nichos (`automotivo` e `climatizacao_reparos`)**:
   - Corrigir precedência em `infer_niche_slug_from_row` (`app/services/maps_scraper.py`) para que "Estética Automotiva" não caia em clínica médica/estética.
   - Adicionar segmentos `automotivo` e `climatizacao_reparos` em `app/services/deal_ranker.py` + parâmetros `segments` e `exclude_segments` em `prepare_queue_batch` / `QueuePrepareBatchRequest`.
   - Bloquear `odontologia`, `saude`, `psicologia`, `fisio_pilates` e `estetica` na fila automática diária.
2. **Abertura para Empresas COM e SEM Site + Nova Mensagem Consultiva Multi-Serviço**:
   - Atualizar `app/services/outreach_generator.py` para cobrir de forma leve e consultiva: criação de sites/LPs, ranqueamento no Google, tráfego pago, artes para redes sociais e sistemas sob medida para necessidades específicas da rotina.
   - Preservar intactos `whatsapp_pesquisa` e `whatsapp_mvp` para as 3 contabilidades diárias.
3. **Varredura Real Google Maps & Nova Fila Diária**:
   - Coletar oficinas mecânicas, estética automotiva, climatização e reparos em **Piracicaba** (99 leads) e **Limeira** (84 leads) via Docker `gmaps-scraper`, totalizando **108** empresas com celular WhatsApp direto (65 com site, 43 sem site).
   - Preservar os 11 envios anteriores (`sent`), enfileirar o próximo lote de 10 (`ready`: 7 Auto/Clima + 3 Contabilidade pesquisa) e exportar cronograma em `exports/fila_automotivo_clima_10_por_dia.md` e `.csv`.

---

## 📋 Checklist de Progresso Obrigatório (Regra dos 10%)

- [x] **10%** - Classificação de nicho e segmentos `automotivo` e `climatizacao_reparos` (`maps_scraper.py`, `deal_ranker.py`)
- [x] **20%** - Nova mensagem consultiva multi-serviço em `outreach_generator.py` (mantendo `whatsapp_pesquisa` intacto)
- [x] **30%** - Suporte a `segments` / `exclude_segments` em `models.py`, `outreach_router.py`, `app.js` e `analise.js`
- [x] **50%** - Varredura real no Google Maps (Docker `gmaps-scraper`) em Piracicaba (Job #12) e Limeira (Job #13): 108 leads prontos com WhatsApp direto
- [x] **70%** - Novo lote de 10 (`ready`: 7 Auto/Clima + 3 Contab) montado preservando os 11 `sent` + cronograma exportado em `exports/fila_automotivo_clima_10_por_dia.md` e `.csv`
- [x] **90%** - Testes atualizados (`88 passed` no `pytest`, `7 passed` no `node --test`)
- [x] **100%** - Graphify atualizado (981 nós, 2447 arestas), Sprint sincronizada e commit revisado
