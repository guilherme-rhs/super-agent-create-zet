# Custos e limites

Um agente sem limite pode girar em loop e gastar sem parar. Os limites ficam em `config/agente.yaml` e são aplicados no `loop.py`, não no prompt.

## Limites do loop
| Limite | Para quê | Ao bater |
|---|---|---|
| passos máximos | evita loop infinito de ferramentas | para e responde com o que tem |
| tempo total | evita esperar para sempre | para e avisa que demorou |
| teto de custo por execução | evita conta surpresa | para antes da próxima chamada |
| detecção de repetição | mesma ferramenta com os mesmos argumentos várias vezes | para e registra |

Toda parada por limite aparece na telemetria com o motivo.

## Como estimar o custo (estimativa, não medição)
```
custo por conversa ≈ chamadas ao modelo × (tokens de entrada × preço de entrada + tokens de saída × preço de saída)
```
- Tokens de entrada crescem a cada passo, porque o histórico e os trechos são enviados de novo.
- Meça com os rastros de verdade depois de rodar os evals com um modelo real. Use a estimativa só antes disso.
- Preços: só da página oficial do provedor, com a data. Se não conferiu, escreva "não conferido".

## Como gastar menos
1. Mande menos contexto: só os trechos melhores, histórico resumido.
2. Use um modelo menor nas etapas simples (classificar, extrair) e o maior só onde precisa.
3. Use cache de prompt quando o provedor oferecer, mantendo o início do prompt sempre igual.
4. Rode evals com o modelo falso no dia a dia e com o modelo real só antes de liberar uma versão.
5. Corte ferramentas que o agente nunca usa: cada definição de ferramenta ocupa tokens em toda chamada.

## Limites por usuário
Em produção, adicione um limite de conversas ou de custo por usuário por dia, para que um abuso não gaste o orçamento de todos.
