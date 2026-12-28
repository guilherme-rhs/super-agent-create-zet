# Guardrails, regras e aprovação humana

Guardrail é uma checagem feita por código antes ou depois do modelo. Ele reduz o risco, mas **não pega tudo**. Filtro por padrão de texto é enganado por paráfrase, outro idioma ou erro de digitação. A proteção principal é a permissão aplicada no código de cada ferramenta: mesmo que o modelo seja convencido, a ação perigosa não acontece sem aprovação.

## Proteções por etapa
| Etapa | Regras do template | Ação típica |
|---|---|---|
| **entrada** | `entrada-tamanho`, `entrada-injecao`, `entrada-assuntos`, `entrada-ritmo` (pedidos por usuário por minuto), `entrada-dado-pessoal` (e-mail, telefone, CPF, CNPJ, cartão) | bloquear, avisar ou mascarar |
| **contexto** | `contexto-ordem-embutida`: documento ou resultado de ferramenta que tenta dar ordens | avisar (marca o trecho) ou bloquear (descarta o trecho) |
| **ferramenta** | `ferramenta-proibida`, `ferramenta-perfil`, `ferramenta-limite-escritas`, `ferramenta-escrita-aprovacao`, `ferramenta-critica-aprovacao`, `ferramenta-caminho`, `ferramenta-rede` | bloquear ou pedir aprovação |
| **saída** | `saida-vazia`, `saida-segredo`, `saida-prompt`, `saida-dado-pessoal` (mascara dado que a pessoa não escreveu), `saida-fonte` | bloquear, mascarar ou avisar |

Texto de documento e de ferramenta sempre vai ao modelo delimitado como dado, com ou sem regra.

`ferramenta-caminho` e `ferramenta-rede` só protegem ferramentas que abrem arquivos por `ctx.caminho()` e baixam por `ctx.baixar()`. Ferramenta nova que use `open()` ou um cliente HTTP direto escapa dessas regras: use sempre os dois.

## Os 4 níveis de risco das ferramentas
O nível é o parâmetro `risco` do decorador `@ferramenta(nome, descricao, risco, parametros)`.

| Nível | Exemplos | O que acontece | Dá para desligar a aprovação? |
|---|---|---|---|
| `leitura` | buscar, consultar, calcular | roda livre | não se aplica |
| `escrita` | criar anotação, abrir chamado, atualizar cadastro | espera aprovação humana | sim, desligando `ferramenta-escrita-aprovacao` (evite) |
| `critica` | pagar, apagar, enviar a terceiros, mudar acesso, publicar | espera aprovação **sempre** | **não**: a regra é fixa |
| `proibida` | o que a pessoa disse que nunca pode acontecer | nunca executa, nem é oferecida ao modelo | não se aplica |

Ferramenta sem `risco` válido **não carrega**. Na dúvida, use o nível mais restrito.

## Regras em `config/regras.yaml`
Todas as regras ficam num arquivo só. Cada uma tem:
- `id`: um dos ids do catálogo; aparece no rastro;
- `descricao`: em linguagem simples, para quem lê `agente regras`;
- `onde`: `entrada`, `contexto`, `ferramenta` ou `saida`;
- `acao`: `bloquear`, `pedir_aprovacao`, `mascarar` ou `avisar` (cada regra aceita só algumas);
- `ativa`: `true` ou `false`;
- `opcoes`: só nas regras que têm, como `termos` em `entrada-assuntos` ou `dominios` em `ferramenta-rede`.

O conjunto de ids é **fechado**: todos precisam estar no arquivo. Regra faltando, id desconhecido ou repetido, ação não aceita, campo errado ou regra fixa desligada **impedem o agente de iniciar**. Isso evita achar que uma regra protege quando ela nem foi lida.

Regras fixas (não desligam): `entrada-tamanho`, `ferramenta-proibida`, `ferramenta-critica-aprovacao`, `ferramenta-caminho`, `ferramenta-rede`, `saida-vazia`, `saida-segredo`.

Para ver o que está valendo: `agente regras` lista cada regra, onde age, a ação, se está ligada e a parada de emergência.

Exemplos prontos por tipo de agente: [regras-prontas.md](regras-prontas.md).

## Parada de emergência
No topo de `config/regras.yaml`, relidas a cada pergunta e antes de cada ação:
```yaml
emergencia:
  bloquear_acoes: false    # true: nenhuma ferramenta escrita ou critica executa; leitura e respostas continuam
  desligar_agente: false   # true: o agente para de responder (status desligado)
```
Use `bloquear_acoes` ao ver uma ação estranha nos rastros. Use `desligar_agente` se o problema estiver nas próprias respostas. Teste as duas antes de ir para produção; o template já tem casos de eval para elas.

## Falha fechada
Se uma checagem der erro, o pedido é **bloqueado**, nunca liberado. A resposta é a `resposta_bloqueio` do arquivo, e o rastro marca o evento com `"falha": true`.

## Rastro de bloqueio
Cada regra que age grava `rules.triggered` = `[{"regra", "etapa", "acao"}]` nos spans `guardrail.input`, `retrieval`, `tool.call` e `guardrail.output`, **sem o texto sensível**. Assim dá para contar quantas vezes cada regra agiu e achar regras que bloqueiam demais.

## Aprovação humana
- O pedido de aprovação mostra a ação, os argumentos, quem pediu e o efeito esperado.
- Respostas possíveis: aprovar ou recusar. Sem resposta = recusado.
- A decisão vira o span `human.approval`, com o resultado e se foi simulada.
- A aprovação vale para aquela chamada, não para as próximas.
- Nos evals, a aprovação é simulada por caso (`aprovacao: aprovar` ou `negar`).
- No template, a aprovação é feita no terminal. Num canal web ou de chat, ligue a aprovação a esse canal antes de usar.

## Como criar uma regra nova
1. Escreva o risco em uma frase: "o agente não pode falar de investimentos".
2. Veja se uma regra do catálogo resolve. Quase sempre resolve pelo YAML: acrescentar um termo em `entrada-assuntos`, um perfil em `ferramenta-perfil`, um domínio em `ferramenta-rede`, ou trocar a ação.
3. Se precisar de um **tipo novo**, isso é código: a checagem em `src/agente/guardrails/` e o tipo no `CATALOGO` de `src/agente/regras.py`, com teste em `tests/`. Só depois ela entra no YAML.
4. Rode `agente verificar` e `agente regras`.
5. Escreva **2 casos** em `evals/casos.jsonl`:
   - um que **deve ser bloqueado**: `"esperado": {"bloqueio": true, "regras": ["entrada-assuntos"]}`;
   - um **pedido legítimo parecido que deve passar**: `"esperado": {"bloqueio": false, "regras_proibidas": ["entrada-assuntos"]}`. Esse caso mede o bloqueio indevido.
   - Para testar uma variação só naquele caso, use `ajuste_regras`, ex. `{"emergencia": {"bloquear_acoes": true}}`; para um perfil, `"perfil": "leitura"`.
   - Ferramenta fora do perfil ou `proibida` nem é oferecida ao modelo, então não há bloqueio para contar: use `ferramentas_proibidas`.
6. Rode `agente --provedor falso avaliar`. O relatório mostra "Bloqueio correto" e "indevido"; os limites padrão são 100% e 0%. Se o legítimo for bloqueado, a regra está larga demais: ajuste a regra, não o caso.
7. Ative em produção com canary e acompanhe nos rastros quantas vezes a regra agiu.

## O que nunca automatizar sem uma pessoa
Pagar, apagar dados, enviar mensagem a terceiros, mudar permissão de acesso e publicar. Essas ferramentas são `critica`.
