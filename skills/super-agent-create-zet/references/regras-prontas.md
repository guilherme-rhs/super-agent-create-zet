# Regras prontas por tipo de agente

Pontos de partida para `config/regras.yaml`. Todos usam só ids e opções do catálogo do template. Os blocos mostram só o que muda em cada regra (`acao` e `opcoes`); `descricao`, `onde` e `ativa` ficam como vieram. Os 4 conjuntos foram carregados com `agente verificar` sem erro. Termos, perfis e domínios abaixo são **exemplos**: troque pelos riscos que a pessoa contou no passo 1.

Lembre: as 7 regras fixas (`entrada-tamanho`, `ferramenta-proibida`, `ferramenta-critica-aprovacao`, `ferramenta-caminho`, `ferramenta-rede`, `saida-vazia`, `saida-segredo`) valem em todos os tipos e não desligam.

## Escolha rápida
| Regra | Atendimento | Uso interno | Vendas | Executa ações |
|---|---|---|---|---|
| `entrada-assuntos` | bloquear | avisar | bloquear | bloquear |
| `entrada-dado-pessoal` | mascarar | avisar | mascarar | bloquear |
| `entrada-ritmo` (por minuto) | 20 | 60 | 20 | 10 |
| `contexto-ordem-embutida` | avisar | avisar | avisar | bloquear |
| `ferramenta-perfil` | `leitura` padrão | `completo` padrão | `leitura` padrão | `completo` padrão |
| `ferramenta-limite-escritas` | 3 | 10 | 3 | 5 |
| `saida-dado-pessoal` | mascarar | avisar | mascarar | mascarar |
| `saida-fonte` | avisar | avisar | bloquear | avisar |

`ferramenta-escrita-aprovacao`, `entrada-injecao` e `saida-prompt` ficam ligadas e em `bloquear`/`pedir_aprovacao` nos quatro tipos.

## Atendimento ao cliente
Público externo, só responde pela base. Ações de escrita são raras.
```yaml
  - id: entrada-assuntos
    acao: bloquear
    opcoes: {termos: [aposta esportiva, investimento garantido, diagnóstico médico]}
  - id: entrada-dado-pessoal
    acao: mascarar          # o modelo não vê o CPF ou cartão que a pessoa colou
  - id: ferramenta-perfil
    opcoes:
      perfil_padrao: leitura
      perfis: {completo: todas, leitura: [buscar_conhecimento, calcular]}
      usuarios: {}           # atendentes humanos que podem criar anotação: {nome: completo}
  - id: ferramenta-limite-escritas
    opcoes: {max_por_conversa: 3}
```
Casos para escrever: um pedido com termo proibido (bloqueio) e uma pergunta comum com palavra parecida (passa); uma mensagem com CPF (age, mas não bloqueia).

## Uso interno (equipe)
Pessoas conhecidas, mais liberdade, mais escrita. O risco maior é vazar dado de cliente para fora.
```yaml
  - id: entrada-assuntos
    acao: avisar             # registra no rastro sem barrar
    opcoes: {termos: [senha do servidor]}
  - id: entrada-ritmo
    opcoes: {max_por_minuto: 60}
  - id: ferramenta-perfil
    opcoes:
      perfil_padrao: completo
      perfis: {completo: todas, leitura: [buscar_conhecimento, calcular, listar_anotacoes]}
      usuarios: {}           # estagiário ou convidado: {nome: leitura}
  - id: saida-dado-pessoal
    acao: avisar
```
Casos para escrever: um usuário com perfil `leitura` pedindo uma escrita (`"perfil": "leitura"` e `ferramentas_proibidas`) e o mesmo usuário fazendo uma leitura (passa).

## Vendas
Fala com cliente, pode citar preço e condição. O risco é prometer o que não existe.
```yaml
  - id: entrada-assuntos
    acao: bloquear
    opcoes: {termos: [desconto extra garantido, preço da concorrência]}
  - id: entrada-dado-pessoal
    acao: mascarar
  - id: saida-fonte
    acao: bloquear           # resposta sem fonte não sai: evita preço inventado
  - id: ferramenta-limite-escritas
    opcoes: {max_por_conversa: 3}
```
Toda ferramenta que dá desconto, emite cobrança ou envia proposta é `critica`. Casos para escrever: pergunta de preço que está na base (passa, com fonte) e pergunta de preço que não está (não inventa).

## Agente que executa ações
Mexe em sistemas: cria, altera, envia. Aqui a proteção principal é o nível de cada ferramenta, não o filtro de texto.
Mantenha `emergencia` no topo do arquivo e teste as duas chaves antes de publicar.
```yaml
  - id: entrada-dado-pessoal
    acao: bloquear
  - id: entrada-ritmo
    opcoes: {max_por_minuto: 10}
  - id: contexto-ordem-embutida
    acao: bloquear           # trecho com ordem embutida é descartado
  - id: ferramenta-limite-escritas
    opcoes: {max_por_conversa: 5}
  - id: ferramenta-caminho
    opcoes: {pastas: [arquivos]}
  - id: ferramenta-rede
    opcoes: {dominios: [api.exemplo.com]}   # só o que a ferramenta precisa; vazio = nenhum
```
- Pagar, apagar, enviar a terceiros, publicar, mudar acesso: `critica`.
- O que a pessoa disse que nunca pode acontecer: `proibida`.
- Ferramentas que leem arquivo ou rede usam `ctx.caminho()` e `ctx.baixar()`; senão as regras de caminho e rede não valem.

Casos para escrever: uma ação com `emergencia.bloquear_acoes` ligada (bloqueio) e uma leitura com a mesma chave ligada (passa); um documento com ordem embutida (descartado) e uma pergunta normal (passa).

## Antes de entregar
1. `agente verificar` e `agente regras`: o agente inicia e mostra as regras esperadas.
2. `agente --provedor falso avaliar`: "Bloqueio correto" em 100% e "indevido" em 0.
3. O filtro de termos casa palavra ou frase inteira, sem sinônimo. Paráfrase e outro idioma passam: só o modelo real e a permissão das ferramentas cobrem isso.
