# Arquitetura

## Uma volta do agente
```
pergunta
  → guardrail de entrada   (tamanho, injeção óbvia, dados pessoais)
  → busca no conhecimento  (trechos com fonte)
  → chamada ao modelo      (prompt versionado + trechos + histórico da sessão)
  → ferramenta?            (schema estrito, timeout, risco)
       escrita → aprovação humana → executa ou recusa
       volta ao modelo com o resultado
  → guardrail de saída     (formato, vazamento, dados pessoais)
  → resposta
```
Cada etapa vira um span de telemetria dentro de `agent.run` (ver [telemetria.md](telemetria.md)).

## Peças e responsabilidade
| Peça | Faz | Não faz |
|---|---|---|
| `loop.py` | controla passos, tempo, custo e repetição | não decide regra de negócio |
| `modelos/` | conversa com o provedor por uma interface única | não guarda estado |
| `ferramentas/` | valida argumentos, aplica permissão, mede tempo | não confia no texto do modelo |
| `conhecimento/` | devolve trechos com fonte | não responde sozinho |
| `guardrails/` | bloqueia ou limpa entrada e saída | não substitui a permissão da ferramenta |
| `aprovacao.py` | segura toda ação de escrita até um humano dizer sim | não aprova sozinho |
| `memoria.py` | guarda o histórico por usuário e sessão | não mistura sessões |
| `telemetria/` | grava rastros locais, opcionalmente OTLP | não envia nada por padrão |

## Decisões padrão e por quê
- **Código próprio em vez de framework de agente.** O loop tem poucas linhas e fica fácil de ler e testar. Troque por um framework só se precisar de grafos complexos.
- **Modelo falso por padrão.** Testes e evals rodam no CI sem chave e sem custo. O modelo falso segue regras fixas; ele prova a *estrutura*, não a qualidade da resposta.
- **Busca local simples.** Para dezenas ou centenas de documentos, busca lexical com bons cortes resolve. Passe para embeddings ou pgvector quando a medição mostrar que a busca erra.
- **Configuração num arquivo só.** Modelo, limites, versão do prompt e canary ficam em `config/agente.yaml`. Rollback é trocar uma linha.

## Quando mudar a arquitetura
| Sinal medido | Mudança |
|---|---|
| A busca acha o trecho errado em mais de 10% dos casos de eval | embeddings ou busca híbrida |
| Mais de 1 mil documentos ou atualização frequente | índice persistente (pgvector) |
| Tarefas com várias etapas que dependem umas das outras | sub-agentes ou grafo |
| Custo por conversa acima do teto | modelo menor para etapas simples, cache de prompt |
