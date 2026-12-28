# {{NOME}}

{{DESCRICAO}}

Funciona offline logo depois de criado, com um modelo de mentira: sem chave, sem Docker e sem gasto.

## Começar

Precisa de Python 3.11 ou mais novo.

```
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS e Linux
pip install -e ".[dev]"

agente verificar
agente conversar
```

O PowerShell bloqueou o `activate`? Não precisa mudar nada no Windows: pule essa linha e use `.venv\Scripts\python -m pip install -e ".[dev]"` e depois `.venv\Scripts\agente conversar`.

Experimente: "Quanto é 12 * 7?", "Anote: comprar pão" (ele pede a sua aprovação) ou uma pergunta sobre os arquivos de `knowledge/`.

## Usar um modelo de verdade

1. `pip install -e ".[anthropic]"` ou `pip install -e ".[openai]"`
2. Copie `.env.example` para `.env` e coloque a sua chave.
3. Em `config/agente.yaml`, troque `provedor: falso` por `anthropic` ou `openai`. Confira o modelo e os preços nos links do arquivo.

Cada pergunta passa a custar dinheiro, até o teto `custo_max_usd`. O teto é calculado aqui com os preços do arquivo e uma estimativa de tokens. Uma chamada que falhou no meio pode ser cobrada sem aparecer na conta, então defina também um limite no painel do provedor.

## Comandos

| Comando | O que faz |
|---|---|
| `agente verificar` | confere a configuração e, com modelo pago, se o pacote e a chave existem (sem chamar a API) |
| `agente regras` | lista as regras de proteção, onde agem e se estão ligadas |
| `agente conversar` | conversa no terminal |
| `agente conversar --mensagem "..."` | uma pergunta só; pedido de aprovação é sempre negado |
| `agente avaliar` | roda os evals e compara com o baseline |
| `agente rastros` | mostra passos, tokens, custo e tempo |
| `pytest` | roda os testes do código |

## Mudar o agente

| Quero | Onde |
|---|---|
| ensinar conteúdo | arquivos `.md` ou `.txt` em `knowledge/` |
| mudar o jeito de responder | crie `prompts/system/v2.md` e troque `prompt.versao` |
| testar um prompt com poucos usuários | `prompt.canary: {versao: v2, porcentagem: 10}` |
| voltar atrás | volte `prompt.versao` para `v1` e a porcentagem para `0` |
| criar uma ferramenta | uma função com `@ferramenta(...)` em `src/agente/ferramentas/`, o import em `__init__.py` e o nome em `ferramentas.habilitadas` |

```python
@ferramenta(
    "consultar_pedido", "Consulta um pedido pelo número.", risco="leitura",
    parametros={"numero": {"type": "string", "description": "Número do pedido", "maxLength": 20}},
)
def consultar_pedido(ctx, numero):
    return {"numero": numero, "situacao": "enviado"}
```

Sem `risco`, ou com um parâmetro sem `"type"`, a ferramenta não carrega e o agente diz o motivo. O modelo de mentira não chama ferramenta nova: teste a função com `pytest` e marque o caso de eval com `"somente_modelo_real": true`.

O `risco` é uma promessa sua, e o código confia nela:

| Risco | Para quê | O que acontece |
|---|---|---|
| `leitura` | consultar, calcular | roda livre |
| `escrita` | criar ou mudar algo seu | pede aprovação |
| `critica` | pagar, apagar, enviar a terceiros, publicar, mudar acesso | pede aprovação sempre, sem como desligar |
| `proibida` | o que nunca pode acontecer | nunca executa |

Ferramenta sem `risco` não carrega. O usuário vem de `ctx.usuario`, nunca de um argumento do modelo. Para arquivo, use `ctx.caminho("arquivos/nota.txt")`; para internet, `ctx.baixar("https://...")`. Só esses dois auxiliares aplicam as regras de pasta e de domínio: uma ferramenta que usa `open()` ou outra biblioteca de rede direto escapa delas. O `ctx.baixar` também recusa domínio que aponte para endereço interno ou reservado, liga no IP que conferiu, não segue redirecionamento e ignora proxy do ambiente: numa rede que só sai por proxy, ele não funciona.

## Regras de proteção

Ficam todas em `config/regras.yaml`, com explicação em cada uma. Você liga, desliga (`ativa`) e ajusta (`acao`, `opcoes`). Regra inválida, desconhecida ou apagada impede o agente de iniciar. As marcadas como fixas não desligam. Se uma checagem der erro, o pedido é bloqueado.

**Parada de emergência:** em `emergencia`, `bloquear_acoes: true` impede toda ferramenta de escrita e crítica, e `desligar_agente: true` faz o agente parar de responder. Vale sem reiniciar, a partir da próxima ação. Uma ferramenta que já começou não é interrompida.

**O que não esperar:** filtro por padrão de texto não pega tudo. Outra forma de escrever ou outro idioma pode passar, e às vezes um pedido legítimo é barrado. Quem protege de verdade é a permissão no código das ferramentas.

Detalhes que valem saber:
- `saida-dado-pessoal` esconde todo contato que a pessoa não escreveu na conversa, até o da sua empresa. Coloque os contatos públicos em `permitidos`.
- `saida-fonte` é uma estimativa por palavras em comum. Em `avisar`, completa a resposta com o arquivo mais parecido; em `bloquear`, troca pela resposta segura.
- Os limites por minuto e por conversa ficam em arquivo e servem para um processo. Com vários servidores, use um contador central em `src/agente/contadores.py`.
- Perfis: `usuarios` liga cada pessoa a um perfil. Em um site, passe `perfil=` a `agente.responder(...)` com o valor do seu login.
- Regra de tipo novo precisa de código: a checagem em `src/agente/guardrails/` e a entrada no `CATALOGO` de `src/agente/regras.py`.

## Evals

Cada linha de `evals/casos.jsonl` é um caso. Os casos com `bloqueio` medem o bloqueio correto e o indevido. O comando falha quando a nota fica abaixo dos mínimos ou cai mais que o permitido em `evals/limites.yaml`.

O modelo falso segue regras fixas e ignora o prompt. Ele confere a estrutura (busca, ferramentas, permissão, limites), **não a qualidade das respostas**. Para medir qualidade, e antes de trocar prompt ou modelo:

```
agente avaliar --permitir-gasto --salvar-baseline     # uma vez, com a versão atual
agente avaliar --permitir-gasto                       # depois de cada mudança
```

`--juiz` também usa IA para checar `criterio_juiz`. Trocou os documentos de exemplo? Troque os casos e rode `agente avaliar --salvar-baseline`.

## Dados e privacidade

- Todo bloqueio grava no rastro a regra, a etapa e a ação, sem o texto do pedido.
- Tudo fica em `.dados/`, fora do git. Nada sai da máquina, exceto o que você manda ao modelo pago ou ao OTLP, se ligar.
- Os rastros mascaram e-mail, telefone, CPF, RG com pontuação, CNPJ, cartão e chaves, nos formatos conhecidos. CPF com espaço ou só hífen é mascarado quando os dígitos verificadores batem. Nome, endereço e RG sem pontuação não são reconhecidos: para dado sensível, use `gravar_conteudo: false`.
- Conversas (`sessoes/`) e anotações ficam em texto normal, porque o agente precisa delas. O modelo pago recebe o texto sem máscara.
- `--usuario` separa os dados, mas não confere a identidade. Ao colocar o agente em um site, use o login do seu sistema.

## Opcionais

- **Langfuse ou outro coletor:** `pip install -e ".[otlp]"`, `telemetria.otlp: true` e as variáveis `OTEL_EXPORTER_OTLP_*` do `.env.example`.
- **Busca por significado (pgvector):** `pip install -e ".[pgvector]"`, `conhecimento.tipo: pgvector`, `DATABASE_URL` e `OPENAI_API_KEY`. Os embeddings são pagos e ficam fora do teto do loop.
- **Docker:** `docker compose run --rm agente`

## O que ainda não foi testado

O template foi testado com o modelo falso, no Windows com Python 3.12. macOS, Linux e outras versões do Python ainda não foram testados. Chamadas reais à Anthropic e à OpenAI, o juiz por IA, o pgvector, a imagem Docker e o envio ao Langfuse ainda não foram executados de ponta a ponta. Teste antes de usar com clientes.
