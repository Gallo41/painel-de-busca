# Sprint Atual: Reset Comercial DDD 19 + 5 Novos Nichos + IA `venda_comercial` + Handoff Antigravity

- **Projeto**: Painel de Busca (`c:\Projetos Quecine\Painel de Busca`)
- **Data**: 29/12/2026
- **Status**: Infraestrutura e Fila Prontas (aguardando leitura do QR Code do WhatsApp para iniciar disparos)
- **Repositório GitHub**: `https://github.com/Gallo41/painel-de-busca.git`

---

## 🎯 Objetivo da Sprint
1. **Backup e limpeza completa do histórico antigo**:
   - Backup integral salvo em `data/backups/painel_busca_backup_2026-12-29_102936.db`.
   - Limpeza de 660 leads antigos, filas e conversas anteriores, preservando apenas os 2 leads em `fazendo` (`Dra. Ana Beatriz Volpato` e `Peres Martines Advogado`).
2. **5 novos nichos na região de Piracicaba / DDD 19**:
   - Adicionados `marcenarias-marmorarias-vidracarias` e `escolas-cursos-autoescolas` ao catálogo (`niches_catalog.py`), classificador (`maps_scraper.py`) e segmentador (`deal_ranker.py`).
   - Varredura real no Docker `gmaps-scraper` (Jobs #14 a #23) em **Piracicaba, Saltinho, Rio Claro, Rio das Pedras e Santa Bárbara d'Oeste**: **622 leads** no banco (330 elegíveis verificados com WhatsApp celular DDD 19).
3. **IA `venda_comercial` + Handoff automático para o Antigravity**:
   - Modo do agente alterado para `venda_comercial` e `auto_prepare_batch_size = 15`.
   - Criado `app/services/antigravity_handoff.py` e conectado ao `whatsapp_agent.py` + `GET /api/agent/handoffs` (`agent_router.py`). Ao detectar interesse real, gera `ESCOPO_PROJETO.md` em `exports/interessados/` + protótipo HTML rascunho e notifica o CEO no WhatsApp (`5519999958516`).
   - Pausa automática ativa caso o CEO responda manualmente pelo celular (`fromMe === true`).
4. **Fila diária de 15 leads pronta**:
   - 15 leads DDD 19 limpos na fila (`Q#113` a `Q#128`, 3 de cada nicho), com cronograma exportado em `exports/fila_novos_nichos_15_por_dia.md` e `.csv`.
   - `auto_send_enabled = 0` por segurança até o CEO escanear o QR Code e autorizar o início dos disparos.

---

## 📋 Checklist de Progresso (Regra dos 10%)

- [x] **10%** - Backup SQLite e limpeza dos leads/conversas antigas (preservando os 2 `fazendo`)
- [x] **20%** - Novos nichos e segmentos (`marcenarias-marmorarias-vidracarias`, `escolas-cursos-autoescolas`)
- [x] **40%** - Serviço `antigravity_handoff.py` + integração em `whatsapp_agent.py` e `agent_router.py` + testes unitários
- [x] **50%** - Docker `gmaps-scraper` (8080), FastAPI (8090) e `whatsapp_bridge` (3100, QR Code gerado) online
- [x] **70%** - Varredura real rodada 1 (356 leads) + rodada 2 (267 leads) = 622 leads reais em 5 cidades DDD 19
- [x] **85%** - Fila diária de 15 leads DDD 19 (3/nicho) revisada sem falsos positivos + exportação `.md`/`.csv`
- [x] **100%** - Verificação final (testes, Graphify e status dos serviços)
