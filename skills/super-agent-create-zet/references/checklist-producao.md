# Checklist de produção

Marque só o que foi conferido. O que não foi conferido vai para a lista "o que falta" na entrega.

## Comportamento
- [ ] O prompt descreve tarefa, fonte de verdade, regras, formato e casos difíceis.
- [ ] O agente diz "não encontrei" quando a resposta não está nas fontes.
- [ ] As respostas citam a fonte.
- [ ] Os evals têm pelo menos 30 casos reais da tarefa, nos 4 grupos (comum, borda, adversarial, recusa).
- [ ] Os evals passaram com o modelo real que vai para produção, com 3 repetições, e o resultado foi gravado no baseline.

## Segurança
- [ ] Toda ferramenta tem nível declarado (`leitura`, `escrita`, `critica`, `proibida`), e as que pagam, apagam, enviam a terceiros, mudam acesso ou publicam são `critica`.
- [ ] Toda ferramenta de escrita pede aprovação humana no código.
- [ ] Cada risco que a pessoa citou virou uma regra em `config/regras.yaml`, e `agente regras` mostra todas ativas.
- [ ] Cada regra tem um caso que deve ser bloqueado e um pedido legítimo parecido que deve passar, e os dois passaram.
- [ ] A taxa de bloqueio indevido foi medida nos evals e é aceitável para a tarefa.
- [ ] As duas chaves de parada de emergência foram testadas.
- [ ] Um guardrail com erro bloqueia o pedido (falha fechada), e isso foi testado.
- [ ] Lista de domínios de rede permitidos revisada (vazia, se o agente não precisa de rede).
- [ ] Cada ferramenta confere se o usuário da sessão pode mexer naquele registro.
- [ ] Os casos de injeção (documento e ferramenta com ordem embutida) passaram.
- [ ] Nenhum segredo está no repositório; `.env` está no `.gitignore`.
- [ ] Os dados pessoais são mascarados antes de ir para logs e telemetria.
- [ ] Cada sessão vê só o próprio histórico.

## Operação
- [ ] Passos, tempo e custo máximos estão definidos e foram testados.
- [ ] O preço do modelo veio da página oficial, com a data da consulta.
- [ ] A telemetria grava onde deve, e existe um prazo para apagar os rastros.
- [ ] O canary e o rollback foram testados uma vez de verdade.
- [ ] O CI falha quando os evals pioram além do limite.

## Pessoas e regras
- [ ] Alguém responde pelas aprovações e tem prazo para responder.
- [ ] Os usuários sabem que estão falando com uma IA.
- [ ] O uso de dados está de acordo com a lei de proteção de dados do país (ex.: LGPD no Brasil, GDPR na União Europeia).
- [ ] A licença do modelo e dos documentos permite o uso pretendido.
- [ ] Existe um jeito de o usuário chegar a uma pessoa.
