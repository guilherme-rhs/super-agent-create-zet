# Telemetria

Telemetria = registro de cada execução (rastro), para saber o que o agente fez, quanto custou e onde errou.

## Spans
Uma execução é um span `agent.run` com filhos:

| Span | Atributos mínimos |
|---|---|
| `agent.run` | id da sessão (com hash), versão do prompt, versão do canary, passos, custo total, latência total, resultado |
| `guardrail.input` | aprovado ou bloqueado, motivo |
| `retrieval` | consulta (mascarada), quantidade de trechos, fontes, nota do melhor trecho |
| `llm.call` | provedor, modelo, tokens de entrada e de saída, custo estimado, latência |
| `tool.call` | nome, risco, sucesso ou erro, latência |
| `human.approval` | ação, decisão, quem decidiu, se foi simulada |
| `guardrail.output` | aprovado ou bloqueado, motivo |

Os nomes seguem a ideia das convenções do OpenTelemetry para IA generativa. Confira os nomes de atributo oficiais em https://opentelemetry.io/docs/specs/semconv/gen-ai/ antes de integrar com outra ferramenta.

## Onde grava
- **Padrão:** arquivo JSONL local, um rastro por linha. Nada sai da máquina.
- **Opcional:** exportação OTLP para um coletor, como Langfuse self-hosted ou outro. Só liga por configuração explícita.

## Privacidade
- Mascare dados pessoais **antes** de gravar, não depois.
- Grave o id do usuário com hash, não em texto puro.
- Defina por quanto tempo os rastros ficam guardados e apague depois.
- Texto completo da conversa só com motivo e acesso restrito.

## Custo
O custo de cada `llm.call` = tokens × preço por token do modelo. O preço fica em `config/agente.yaml` e precisa vir da página oficial do provedor, com a data da consulta. Sem preço conferido, grave o custo como desconhecido, não como zero.

## O que olhar toda semana
- Taxa de "não encontrei" (alta demais = busca ruim ou documento faltando).
- Ações recusadas na aprovação (o agente propõe coisas erradas?).
- Execuções que bateram no limite de passos, tempo ou custo.
- Custo e latência por conversa (média e as piores 5%).
