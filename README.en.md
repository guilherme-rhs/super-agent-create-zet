# super-agent-create-zet

A Claude Code skill that creates a **production foundation for an AI agent** from a request like "create an agent that answers customer questions".

The generated project **runs right away, offline, with no API key and no cost**. Tests, evals, telemetry and docs come included.

[Versão em português](README.md)

> The generated project uses Portuguese names for folders, commands and config keys (`agente`, `avaliar`, `conversar`). This table maps them:
>
> | Name | Meaning |
> |---|---|
> | `agente conversar` | chat with the agent |
> | `agente avaliar` | run the evals |
> | `agente rastros` | show traces |
> | `agente verificar` | check config, prompt, tools and knowledge |
> | `agente regras` | list the protection rules |
> | `config/agente.yaml` | model, limits, tools, prompt version, canary |
> | `config/regras.yaml` | protection rules and emergency stop |
> | `knowledge/` | documents the agent searches |
> | `evals/casos.jsonl` | eval cases |

## What you get
- **Bounded loop:** max steps, total time, cost ceiling and repetition detection.
- **Tools with permissions enforced in code:** each tool has a strict schema, a timeout and one of 4 risk levels: `leitura` (read, free), `escrita` (write, waits for human approval), `critica` (pay, delete, send, publish: always needs approval, cannot be turned off) and `proibida` (forbidden, never runs). A tool without a level does not load.
- **Search over your documents:** simple local search by default, with the source in every answer. pgvector is optional.
- **Protections and rules** in one file (`config/regras.yaml`): input, context, tools and output, an emergency stop and fail-closed behavior. See [Protections and rules](#protections-and-rules).
- **Memory isolated** per user and session.
- **Evals:** 57 example cases (22 common, 12 edge, 15 adversarial and 8 refusal), including pairs of a blocked request and a similar legitimate one, repetitions, a baseline, and a CI failure when results get worse.
- **OpenTelemetry telemetry:** written to a local file by default; OTLP export (e.g. self-hosted Langfuse) is optional.
- **Versioned prompt, per-user canary and rollback** by changing one config line.
- **Models:** a fake model for tests, with Anthropic and OpenAI as options.

## Install the skill
Requires [Claude Code](https://code.claude.com/docs) and Python 3.11 or newer.

```
git clone https://github.com/guilherme-rhs/super-agent-create-zet
```
Copy the `skills/super-agent-create-zet` folder to one of these places:

| For | Folder |
|---|---|
| all your projects | `~/.claude/skills/super-agent-create-zet/` |
| one project | `.claude/skills/super-agent-create-zet/` inside that project |

On Windows, `~` is your user folder (e.g. `C:\Users\you`). Locations follow the [Claude Code skills docs](https://code.claude.com/docs/en/skills).

## Use it in 5 minutes
1. Open Claude Code and ask: **"create an agent that answers my store's customer questions"**.
2. The skill asks up to 5 questions (task, users, data, actions, risks) and generates the project.
3. Inside the new folder:
```
python -m venv .venv
.venv\Scripts\activate          # Windows PowerShell
source .venv/bin/activate       # macOS and Linux
pip install -e ".[dev]"
pytest
agente regras
agente conversar
agente avaliar
agente rastros --ultimos 5
```
Did PowerShell block `activate`? No Windows setting needs to change: skip that line and call the programs in `.venv` directly.
```
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\pytest
.venv\Scripts\agente conversar
```
You can also generate it without Claude Code:
```
python skills/super-agent-create-zet/scripts/criar_agente.py "My Agent" --destino my-agent --descricao "Answers customer questions" --testar
```
`--testar` creates the virtual environment, installs the project and runs the tests and evals offline.

## Architecture
![Generated agent architecture](docs/arquitetura/arquitetura.png)

A question goes through: input guardrail → document search → model call → tools (writes and critical actions only with human approval; forbidden ones never) → output guardrail → answer. Each step is a span inside `agent.run`.

## Generated project folders
![Generated project folders](docs/arquitetura/pastas.png)

```
my-agent/
├─ config/agente.yaml       model, limits, tools, prompt version, canary
├─ config/regras.yaml       protection rules and emergency stop
├─ prompts/system/v1.md     versioned prompt
├─ knowledge/               searched documents (fictional examples)
├─ src/agente/              loop, models, tools, knowledge, guardrails,
│                           approval, memory, telemetry, cli
├─ evals/                   cases, graders, baseline, limits
├─ tests/
└─ .github/workflows/ci.yml tests + evals
```

## Protections and rules
![Agent protections](docs/arquitetura/protecoes.png)

All rules live in `config/regras.yaml`, and `agente regras` shows each one, where it acts, its action and whether it is on.

| Stage | What it protects |
|---|---|
| input | length, obvious injection, forbidden topics, requests per minute, personal data (warn, mask or block) |
| context | a document or tool result that tries to give orders is flagged or dropped |
| tools | risk level, per-profile allow list, write limit per conversation, allowed folders and domains |
| output | never shows the prompt or secrets, masks third-party personal data, requires a source |

- **Emergency stop:** `emergencia.bloquear_acoes` blocks every write and critical action; `emergencia.desligar_agente` makes the agent stop answering.
- **Fail closed:** an invalid or unknown rule stops the agent from starting; an error in a check blocks, never allows.
- **Trace:** each rule that acts records its id, stage and action, without the sensitive text.
- **Through the YAML** you can change the action, turn a rule on or off and change options (e.g. one more forbidden term). A new rule type needs code and a test.
- Ready-made sets for customer support, internal use, sales and an agent that takes actions: `references/regras-prontas.md`.

**Honest limit:** a text-pattern filter does not catch everything. Paraphrases, other languages and typos get through. The main protection is the permission check in the tools' code.

## Evals
![Quality cycle](docs/arquitetura/ciclo-qualidade.png)

- `evals/casos.jsonl`: one case per line, with the input and what is expected (text that must or must not appear, source, tool used or forbidden, refusal, status, blocking and which rules acted).
- The report separates **correct blocking** and **wrongful blocking** (a legitimate request stopped). The default limits are 100% and 0%.
- `agente avaliar` runs each case 3 times (configurable), compares with `evals/baseline.json` and fails if results drop beyond `evals/limites.yaml`.
- Graders are code-based. The AI judge is optional (`--juiz`) and costs money.
- Running against a paid provider requires `--permitir-gasto`.

**Important:** the fake model follows fixed rules and ignores the prompt. It proves the structure works (loop, search, permissions, guardrails, evals), **not** that the agent answers well. Quality can only be measured with a real model.

## Telemetry
- Spans: `agent.run`, `guardrail.input`, `retrieval`, `llm.call`, `tool.call`, `human.approval`, `guardrail.output`.
- Each span records tokens, cost, latency, prompt version and errors.
- Personal data is masked before writing.
- Traces live in `.dados/rastros.jsonl`. Nothing leaves your machine unless you turn on OTLP.
- To view: `agente rastros --ultimos 5`.

## Limits and caveats
- The default search matches words: it does not understand synonyms. Switch to embeddings for that (see `references/contexto-e-rag.md`).
- Check model names and prices in `config/agente.yaml` against the provider's official page before use.
- Human approval happens in the terminal. To use the agent on the web or in a chat app, connect approval to that channel.
- The documents and the "Loja Exemplo" store are fictional, and written in Portuguese.

## What was and was not tested
See the "Tests" section at the end of this file, updated for each release.

## Guides
`skills/super-agent-create-zet/references/` (in Portuguese): architecture, system prompt, context and RAG, tools and MCP, guardrails and approval, ready-made rules, evals, telemetry, cost and limits, deploy with canary and rollback, production checklist.

## License
MIT © guilherme-rhs

## Tests
**Tested on Windows with Python 3.12:** generation in a folder with a space and an accent, installation into `.venv`, `pytest` with 268 tests passing and 19 skipped (18 need the optional SDKs and passed with them installed; 1 needs a file symlink, which the Windows machine used did not allow), 6 generator tests, evals 54 of 54 offline cases with 3 repetitions (the 3 real-model-only cases are skipped), correct blocking 15 of 15 and wrongful blocking 0 of 21, the 4 ready-made rule sets loaded by `agente verificar`, an intentional regression rejected by the baseline, OTLP export to a local receiver and `docker compose config`. With the real Anthropic and OpenAI SDKs, without calling the API: missing key and, against a simulated local server, rejected key, unknown model and an error in a single case.

**Automated test (GitHub Actions):** the generator and the generated project passed on Windows, Ubuntu and macOS, with Python 3.11 and 3.14, using the fake model.

**Not tested yet:** real models (Anthropic and OpenAI), the judge with a real model, the Docker build, pgvector, real Langfuse and deployment.
