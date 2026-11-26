# Segurança

O HelpDesk é didático e deve ser configurado antes de qualquer uso além de aula.

## Controles da arquitetura distribuída

| Área | Controle |
|---|---|
| JWT | Usuários emite token HS256 com emissor fixo `helpdesk-ti`, `sub`, perfil, `iat` e `exp` (60 minutos por padrão). Usuários, Inventário e Chamados validam assinatura, algoritmo, emissor, expiração, identificador e perfil. Todos precisam receber o mesmo `JWT_SEGREDO` por variável de ambiente. |
| Autorização | Solicitantes só consultam seus chamados; técnicos/admin veem todos e podem atribuir ou resolver; apenas admin cadastra usuários; apenas técnico/admin cadastra ativos. |
| Chamadas internas | Chamados encaminha o bearer token original ao serviço que valida ativo ou técnico. Timeout configurável; falha de rede, timeout ou 5xx responde 503. |
| Rede | Só o Gateway publica `127.0.0.1:8000`. Serviços e arquivos SQLite estão na rede/volumes internos do Compose. |
| Dados | Cada serviço acessa apenas o banco do próprio domínio. As relações entre domínios guardam IDs e são verificadas por HTTP. |
| Senhas | Hash scrypt com salt aleatório; resposta de login não revela se e-mail existe. |
| Tentativas | Limite temporário de login por e-mail e origem. O estado é em memória; múltiplas réplicas precisariam de Redis/armazenamento compartilhado. |
| Entrada | Campos extras são rejeitados, campos têm tamanho máximo e corpos são limitados a 64 KB. |
| Navegador | CSP, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy` e `Cross-Origin-Opener-Policy`. A interface escapa os valores da API antes de inserir HTML. |
| Contêiner | Usuário sem privilégios, filesystem somente leitura, `/tmp` temporário, sem capabilities e `no-new-privileges`. |
| Dependências | Versões fixadas; GitHub Actions executa `pip-audit`. |

## Antes de usar

- Configure um valor aleatório de ao menos 32 caracteres em `JWT_SEGREDO` no `.env`. O mesmo valor precisa chegar aos três serviços. Não reutilize a chave de exemplo da documentação ou de outra instalação.
- Defina `DADOS_EXEMPLO=0` para evitar as contas didáticas (senha padrão `Helpdesk2026`).
- Defina `DOCS=0` para desabilitar a documentação OpenAPI.
- Use HTTPS se o Gateway for publicado fora de `localhost`.
- Faça backup individual dos três volumes. A cópia direta das tabelas do banco monolítico não é uma migração segura porque os IDs deixam de ser chaves estrangeiras entre serviços.
- Avalie Redis para limitar login ao executar múltiplas réplicas.

O `.env` não deve ser commitado. Relate falhas ao professor em canal privado, não em issue pública.
