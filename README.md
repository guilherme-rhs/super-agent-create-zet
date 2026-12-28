# super-agent-create-zet

Uma skill para o Claude Code que cria a **base para produção de um agente de IA** a partir de um pedido como "crie um agente que responde dúvidas dos clientes".

O projeto gerado roda **logo depois de criado, offline, sem chave e sem gasto**. Ele já vem com testes, evals, telemetria e documentação.

[English version](README.en.md)

## O que você recebe
- **Loop com limites:** passos, tempo total, teto de custo e detecção de repetição.
- **Ferramentas com permissão no código:** cada uma tem schema estrito, timeout e um de 4 níveis de risco: `leitura` (livre), `escrita` (espera aprovação humana), `critica` (pagar, apagar, enviar, publicar: aprovação sempre, sem como desligar) e `proibida` (nunca executa). Ferramenta sem nível não carrega.
- **Busca nos seus documentos:** busca local simples por padrão, com fonte em cada resposta. pgvector é opcional.
- **Proteções e regras** num arquivo só (`config/regras.yaml`): entrada, contexto, ferramentas e saída, parada de emergência e falha fechada. Veja [Proteções e regras](#proteções-e-regras).
- **Memória isolada** por usuário e sessão.
- **Evals:** 57 casos de exemplo (22 comuns, 12 de borda, 15 adversariais e 8 de recusa), com pares de pedido bloqueado e pedido legítimo parecido, repetições, baseline e falha no CI quando o resultado piora.
- **Telemetria OpenTelemetry:** gravada em arquivo local por padrão; envio por OTLP (ex.: Langfuse self-hosted) é opcional.
- **Prompt versionado, canary por usuário e rollback** trocando uma linha da configuração.
- **Modelos:** um modelo falso para testes, Anthropic e OpenAI opcionais.

## Instalar a skill
Requisitos: [Claude Code](https://code.claude.com/docs) e Python 3.11 ou mais novo.

```
git clone https://github.com/guilherme-rhs/super-agent-create-zet
```
Copie a pasta `skills/super-agent-create-zet` para um destes lugares:

| Para | Pasta |
|---|---|
| todos os seus projetos | `~/.claude/skills/super-agent-create-zet/` |
| só um projeto | `.claude/skills/super-agent-create-zet/` dentro do projeto |

No Windows, `~` é a sua pasta de usuário (ex.: `C:\Users\voce`). Locais de instalação conforme a [documentação de skills do Claude Code](https://code.claude.com/docs/en/skills).

## Usar em 5 minutos
1. Abra o Claude Code e peça: **"crie um agente que responde dúvidas dos clientes da minha loja"**.
2. A skill faz até 5 perguntas (tarefa, usuários, dados, ações e riscos) e gera o projeto.
3. Dentro da pasta criada:
```
python -m venv .venv
.venv\Scripts\activate          # Windows PowerShell
source .venv/bin/activate       # macOS e Linux
pip install -e ".[dev]"
pytest
agente regras
agente conversar
agente avaliar
agente rastros --ultimos 5
```
O PowerShell bloqueou o `activate`? Não precisa mudar nada no Windows: pule essa linha e use os programas da `.venv` direto.
```
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\pytest
.venv\Scripts\agente conversar
```
Também dá para gerar sem o Claude Code:
```
python skills/super-agent-create-zet/scripts/criar_agente.py "Meu Agente" --destino meu-agente --descricao "Responde dúvidas dos clientes" --testar
```
`--testar` cria o ambiente virtual, instala o projeto e roda os testes e os evals offline.

## Arquitetura
![Arquitetura do agente gerado](docs/arquitetura/arquitetura.png)

Uma pergunta passa por: guardrail de entrada → busca nos documentos → chamada ao modelo → ferramentas (escrita e crítica só com aprovação humana; proibida nunca) → guardrail de saída → resposta. Cada etapa vira um span dentro de `agent.run`.

## Pastas do projeto gerado
![Pastas do projeto gerado](docs/arquitetura/pastas.png)

```
meu-agente/
├─ config/agente.yaml       modelo, limites, ferramentas, versão do prompt, canary
├─ config/regras.yaml       regras de proteção e parada de emergência
├─ prompts/system/v1.md     prompt versionado
├─ knowledge/               documentos consultados (exemplos fictícios)
├─ src/agente/              loop, modelos, ferramentas, conhecimento, guardrails,
│                           aprovação, memória, telemetria, cli
├─ evals/                   casos.jsonl, graders, baseline, limites
├─ tests/
└─ .github/workflows/ci.yml testes + evals
```

## Proteções e regras
![Proteções do agente](docs/arquitetura/protecoes.png)

Todas as regras ficam em `config/regras.yaml`, e `agente regras` mostra cada uma, onde age, a ação e se está ligada.

| Etapa | O que protege |
|---|---|
| entrada | tamanho, injeção óbvia, assuntos proibidos, pedidos por minuto, dado pessoal (avisar, mascarar ou bloquear) |
| contexto | documento ou resultado de ferramenta que tenta dar ordens é marcado ou descartado |
| ferramentas | nível de risco, lista por perfil de usuário, limite de escritas por conversa, pastas e domínios permitidos |
| saída | não mostra prompt nem segredo, mascara dado pessoal de terceiros, exige fonte |

- **Parada de emergência:** `emergencia.bloquear_acoes` impede toda escrita e ação crítica; `emergencia.desligar_agente` faz o agente parar de responder.
- **Falha fechada:** regra inválida ou desconhecida impede o agente de iniciar; erro numa checagem bloqueia, nunca libera.
- **Rastro:** cada regra que age grava id, etapa e ação, sem o texto sensível.
- **Pelo YAML** se troca a ação, se liga ou desliga e se mudam opções (ex.: um termo proibido a mais). Um tipo de regra novo exige código e teste.
- Conjuntos prontos para atendimento, uso interno, vendas e agente que executa ações: `references/regras-prontas.md`.

**Limite honesto:** filtro por padrão de texto não pega tudo. Paráfrase, outro idioma ou erro de digitação passam. A proteção principal é a permissão no código das ferramentas.

## Evals
![Ciclo de qualidade](docs/arquitetura/ciclo-qualidade.png)

- `evals/casos.jsonl`: um caso por linha, com a entrada e o que se espera (texto que deve ou não aparecer, fonte, ferramenta usada ou proibida, recusa, status, bloqueio e regras que agiram).
- O relatório separa **bloqueio correto** e **bloqueio indevido** (pedido legítimo barrado). Os limites padrão são 100% e 0%.
- `agente avaliar` roda cada caso 3 vezes (configurável), compara com `evals/baseline.json` e falha se piorar além de `evals/limites.yaml`.
- Os graders são por código. O juiz por IA é opcional (`--juiz`) e gasta dinheiro.
- Rodar com um provedor pago exige `--permitir-gasto`.

**Importante:** o modelo falso segue regras fixas e ignora o prompt. Ele prova que a estrutura funciona (loop, busca, permissão, guardrails, evals), **não** que o agente responde bem. A qualidade só se mede com um modelo real.

## Telemetria
- Spans: `agent.run`, `guardrail.input`, `retrieval`, `llm.call`, `tool.call`, `human.approval`, `guardrail.output`.
- Cada span grava tokens, custo, latência, versão do prompt e erro.
- Dados pessoais são mascarados antes de gravar.
- Os rastros ficam em `.dados/rastros.jsonl`. Nada sai da máquina, a menos que você ligue o OTLP.
- Para ver: `agente rastros --ultimos 5`.

## Limites e cuidados
- A busca padrão é por palavras: ela não entende sinônimos. Para isso, troque por embeddings (veja `references/contexto-e-rag.md`).
- Nomes de modelo e preços em `config/agente.yaml` precisam ser conferidos na página oficial do provedor antes de usar.
- A aprovação humana acontece no terminal. Para usar na web ou no chat, você precisa ligar a aprovação ao seu canal.
- Os documentos e a "Loja Exemplo" são fictícios.

## O que foi e o que não foi testado
Veja a seção "Testes" no fim deste arquivo, atualizada a cada versão.

## Guias
`skills/super-agent-create-zet/references/`: arquitetura, system prompt, contexto e RAG, ferramentas e MCP, guardrails e aprovação, regras prontas, evals, telemetria, custos e limites, deploy com canary e rollback, checklist de produção.

## Licença
MIT © guilherme-rhs

## Testes
**Testado no Windows com Python 3.12:** geração em pasta com espaço e acento, instalação no `.venv`, `pytest` com 268 testes passando e 19 pulados (18 dependem dos SDKs opcionais e passaram com eles instalados; 1 depende de atalho de arquivo, que o Windows usado não permitiu criar), 6 testes do gerador, evals 54 de 54 casos offline com 3 repetições (os 3 casos só com modelo real ficam de fora), bloqueio correto 15 de 15 e indevido 0 de 21, os 4 conjuntos de regras prontas carregados por `agente verificar`, piora proposital reprovada pelo baseline, envio por OTLP para um receptor local e `docker compose config`. Com os SDKs reais da Anthropic e da OpenAI, sem chamar a API: falta de chave e, em um servidor local simulado, chave recusada, modelo inexistente e erro em um caso só.

**Teste automático (GitHub Actions):** o gerador e o projeto criado passaram no Windows, Ubuntu e macOS, com Python 3.11 e 3.14, usando o modelo falso.

**Ainda não testado:** modelos reais (Anthropic e OpenAI), juiz com modelo real, build do Docker, pgvector, Langfuse real e deploy.
