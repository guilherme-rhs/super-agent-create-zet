# Ferramentas e MCP

## Desenho de uma ferramenta
- **Uma ação por ferramenta.** `consultar_pedido` e `cancelar_pedido`, não `pedido(acao=...)`.
- **Schema estrito:** tipos, campos obrigatórios, valores permitidos e nenhum campo extra. Argumento inválido é recusado antes de executar.
- **Risco declarado:** `leitura` (não muda nada), `escrita` (cria ou altera), `critica` (paga, apaga, envia a terceiros, publica ou muda acesso) ou `proibida` (nunca executa). Escrita pede [aprovação humana](guardrails-e-aprovacao.md) por padrão; crítica pede sempre, sem como desligar.
- **Timeout** em toda ferramenta que fala com outro sistema.
- **Resultado curto e estruturado.** Devolva só o que o modelo precisa. Resultado grande gasta contexto e esconde o importante.
- **Erro legível:** devolva ao modelo uma mensagem de erro clara em vez de quebrar o loop. Ele pode tentar de outro jeito; o limite de passos impede que tente para sempre.

## A permissão fica no código
O prompt pode dizer "não cancele pedidos sem confirmar", mas um texto malicioso pode convencer o modelo do contrário. Por isso:
- a ferramenta confere o risco e pede aprovação ela mesma;
- a ferramenta confere se o usuário da sessão pode mexer naquele registro;
- o resultado da ferramenta é dado, não ordem para o agente.

## Ordem para ligar ferramentas novas
1. Comece só com leitura e meça nos evals.
2. Adicione escrita com aprovação humana obrigatória.
3. Só depois de semanas de rastros sem problema, avalie aprovar automaticamente ações pequenas e reversíveis, com limite de valor e de quantidade.

## MCP (Model Context Protocol)
MCP é um jeito padrão de expor ferramentas, recursos e prompts para modelos. Use quando:
- a ferramenta já existe como servidor MCP confiável, ou
- você quer reusar a mesma ferramenta em vários agentes e clientes.

Cuidados:
- Trate cada servidor MCP como código de terceiro: leia o que ele faz e quais permissões pede.
- Ferramentas vindas de MCP passam pelo mesmo registro: risco, schema, timeout e aprovação.
- Teste primeiro com chamadas de leitura e listagem.
- Fonte oficial: https://modelcontextprotocol.io
