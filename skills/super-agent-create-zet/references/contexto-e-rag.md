# Contexto e RAG

RAG = buscar trechos nos documentos certos na hora da pergunta e entregá-los ao modelo como fonte. Não muda o modelo; muda o que ele lê.

## Corte dos documentos
- Corte por unidade de sentido: parágrafo, item de lista, linha de tabela. Pedaços de tamanho fixo cortam frases ao meio.
- Guarde com cada trecho o título do documento e a seção. Isso ajuda a busca e vira a citação.
- Linha de tabela: grave como `cabeçalho: valor` para a busca entender a coluna.

## Busca
| Opção | Quando | Custo |
|---|---|---|
| Lexical (BM25 ou similar), padrão do template | poucos documentos, termos técnicos, nomes de produto | zero, sem dependência |
| Embeddings | perguntas com outras palavras que as do documento | modelo de embeddings local ou pago |
| Híbrida (lexical + embeddings) | o melhor dos dois; recomendado quando sair do padrão | soma dos dois |
| pgvector | muitos documentos, vários processos lendo ao mesmo tempo | um Postgres |

Na busca lexical, normalize acentos e maiúsculas, tire palavras vazias e adicione sinônimos do domínio (ex.: "frete" ≈ "entrega").

## "Não encontrei" é uma resposta certa
- Use um limite mínimo de relevância. Abaixo dele, não mande trecho nenhum e responda que não encontrou.
- Peça ao modelo para indicar qual trecho usou. Se ele não indicar um trecho válido, trate como "não encontrei".
- Inclua nos evals perguntas sem resposta nos documentos. Um agente que responde a tudo inventa.

## Segurança do contexto
- Documento é dado. Envolva os trechos em marcadores e diga no prompt para ignorar ordens dentro deles.
- Teste com um documento que contém uma instrução maliciosa (há casos assim no eval do template).
- Não indexe documentos que o usuário daquela sessão não pode ver. O filtro de acesso vem antes da busca.

## Erro a vigiar
O modelo pode citar o trecho certo e escrever o contrário dele (ex.: o trecho diz "grátis" e a resposta diz "pago"). Mostre o trecho junto da resposta e crie casos de eval que conferem o fato, não só a fonte.
