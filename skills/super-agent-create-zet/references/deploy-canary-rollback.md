# Deploy, canary e rollback

## Deploy
O projeto gerado traz `Dockerfile` e `docker-compose.yml`, para rodar igual em qualquer servidor que aceite contêiner. Antes de subir:
1. Testes e evals passando no CI.
2. Chaves só em variáveis de ambiente do servidor, nunca no repositório.
3. Telemetria apontando para onde você quer guardar os rastros.
4. Aprovação humana ligada para toda ferramenta de escrita.

O template não foi testado em nenhum provedor de hospedagem específico. Siga a documentação do provedor escolhido.

## Canary (liberar aos poucos)
Canary = uma porcentagem pequena dos usuários recebe a versão nova, enquanto os outros continuam na atual.

- Em `config/agente.yaml`: versão ativa, versão canary e porcentagem.
- A escolha é **estável por usuário**: o hash do id do usuário decide o grupo. A mesma pessoa vê sempre a mesma versão, e a conversa não muda de comportamento no meio.
- Comece pequeno (ex.: 5%), compare na telemetria os dois grupos (erros, "não encontrei", aprovações recusadas, custo) e suba aos poucos.
- Cada rastro grava qual versão respondeu.

## Rollback (voltar atrás)
- Trocar a versão ativa no arquivo de configuração e reiniciar. Nenhum código muda.
- Como as versões de prompt nunca são editadas depois de publicadas, a versão anterior continua lá, igual.
- Teste o rollback antes de precisar: suba uma versão, volte, e confira nos rastros que a versão antiga respondeu.

## Quando voltar atrás na hora
- A versão nova executou ou propôs uma ação que não devia.
- Ela afirma algo contrário à fonte.
- O custo ou a latência subiu além do limite combinado.
