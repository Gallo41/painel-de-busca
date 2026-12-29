# Diário de Treinamento da IA Comercial (WhatsApp)

Regras aprendidas com conversas reais da prospecção em DDD 19.

## 29/12/2026 — Regra Anti-Guerra-de-IA & Mensagens Automáticas

**O que aconteceu na prática:**
- **Volten Empresarial (`conv=61`, bot "Alfredo")**: respondeu 5 vezes agradecendo e dizendo que ia encaminhar para o setor responsável; nossa IA respondeu todas, entrou em loop e chegou a repetir a abertura e disparar consulta de preço falsa (`#1`).
- **Volten (`#112`)**: enviou caractere invisível (`\u200e`) e nossa IA respondeu `"Tranquilo, sem pressa!"`.
- **Central Vet (`conv=57`), La Vita Pet (`conv=58`) e Japão Granitos (`conv=65`)**: mandaram saudação/ausência automática do WhatsApp Business (`"Seja bem-vindo"`, `"deixe sua mensagem"`, `"assim que possível já te responderemos"`).

**Regra implementada em `app/services/whatsapp_agent.py`:**
1. **Caracteres invisíveis (`\u200e`, `\u200f`, `\u200b`, `\ufeff`)**: removidos antes de processar; se o texto ficar vazio, ignora em silêncio.
2. **Saudação / Ausência automática (`auto_greeting`)**: registra a mensagem no banco, **fica em silêncio** e **não trava** a conversa (se um humano responder depois, a IA retoma normalmente).
3. **Outra IA / Encaminhamento pro setor (`ai_handoff`)**: responde **no máximo 1 vez** (`"Tranquilo, fico no aguardo de alguém da equipe então. Obrigado!"`) e **pausa por 24h** para evitar guerra de IA.
4. **Fechamento repetido**: se a última mensagem enviada já foi `"fico no aguardo"` / `"quando o setor"` e a pessoa/bot só agradece de novo (sem pergunta nem pedido de preço), fica em silêncio e pausa por 24h.
