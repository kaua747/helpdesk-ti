# HelpDesk TI — microsserviços

Projeto acadêmico de Arquitetura de Software. Esta versão continua a aplicação HelpDesk existente e separa os domínios de usuários, inventário e chamados. O antigo monólito segue em `app/` como referência e pode ser iniciado separadamente.

> **Demonstração em vídeo:*https://drive.google.com/file/d/14Fm3wslDtJ16-eiqgyMcliRVikU1ysdP/view?usp=drive_link* a gravar. O roteiro de 4 a 6 minutos está em [docs/roteiro-apresentacao.md](docs/roteiro-apresentacao.md).

## Arquitetura

```mermaid
flowchart LR
    Navegador[Interface web / cliente] -->|HTTP :8000| Gateway[API Gateway]
    Gateway -->|/auth, /usuarios| Usuarios[Serviço de Usuários]
    Gateway -->|/ativos| Inventario[Serviço de Inventário]
    Gateway -->|/chamados, /notificacoes| Chamados[Serviço de Chamados]
    Chamados -->|HTTP + bearer token| Usuarios
    Chamados -->|HTTP + bearer token| Inventario
    Usuarios --> DBU[(usuarios.db)]
    Inventario --> DBI[(inventario.db)]
    Chamados --> DBC[(chamados.db)]
```

Antes, uma aplicação FastAPI carregava todos os módulos no mesmo processo e gravava num único SQLite. Chamados invocava funções de Usuários, Inventário e Notificações, e o banco tinha FKs entre esses domínios. Agora cada serviço tem aplicação, contêiner, arquivo SQLite e volume próprios. Chamados consulta Usuários e Inventário pela rede; não há FKs entre bancos. Comentários e notificações permanecem no banco de Chamados, pois pertencem ao ciclo de vida do chamado. Uma fila de eventos/notificações independente é um bônus possível, não necessário ao fluxo principal.

| Serviço | Rotas encaminhadas | Dados que possui |
|---|---|---|
| Gateway | `/`, `/app.js`, `/estilo.css`, `/saude` e encaminhamento HTTP | Sem banco |
| Usuários | `/auth/*`, `/usuarios*` | Usuários e autenticação |
| Inventário | `/ativos*` | Ativos |
| Chamados | `/chamados*`, `/notificacoes` | Chamados, comentários e notificações |

Somente o Gateway publica a porta `127.0.0.1:8000`. Os serviços ficam na rede interna do Compose. A rota `/saude` do Gateway resume a saúde dos três serviços.

## Requisitos

- Docker Desktop com Docker Compose.
- Para executar os testes locais: Python 3.12 ou compatível com as dependências fixadas.

## Configuração e execução

1. Copie `.env.example` para `.env`.
2. Gere um segredo aleatório com pelo menos 32 caracteres para `JWT_SEGREDO` e use o mesmo valor em todos os serviços. Nunca publique `.env`.
3. Execute `docker compose up --build` na raiz.
4. Acesse a tela em <http://localhost:8000>, a saúde agregada em <http://localhost:8000/saude> e a documentação em <http://localhost:8000/docs>.

O Compose cria um banco independente por serviço. Por padrão `DADOS_EXEMPLO=1` cria os mesmos usuários e ativos didáticos; eles usam `Helpdesk2026`. Para uma implantação sem contas de aula, defina `DADOS_EXEMPLO=0` e crie os usuários pelo fluxo administrativo.

As credenciais didáticas são `admin@empresa.com`, `carla@empresa.com`, `diego@empresa.com`, `ana@empresa.com` e `bruno@empresa.com`. Consulte a coluna de perfil no endpoint `/usuarios` após entrar.

### Recuperação de senha

Na tela de login, **Esqueci minha senha** envia um código de seis dígitos ao e-mail cadastrado. Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USER` e `SMTP_PASSWORD` no `.env` antes de usar; `SMTP_SSL=0` usa STARTTLS e `SMTP_SSL=1` usa SSL. O código expira em 10 minutos e só pode ser usado uma vez. Sem SMTP configurado, a solicitação não envia mensagem; peça ao administrador para configurar o e-mail.

### Documentação da API

- <http://localhost:8000/docs/usuarios>
- <http://localhost:8000/docs/inventario>
- <http://localhost:8000/docs/chamados>

Em cada Swagger, use **Authorize** com o token retornado por `POST /auth/login`.

### Bancos e preservação de dados

Os volumes novos são `helpdesk-ti_usuarios_dados`, `helpdesk-ti_inventario_dados` e `helpdesk-ti_chamados_dados`. `docker compose down` mantém esses volumes; não use `docker compose down -v` se quiser preservar os dados.

O volume `helpdesk-ti_dados` do monólito não é apagado pelo Compose novo. A migração automática de registros existentes não foi incluída: os IDs relacionados passam a cruzar serviços via HTTP, portanto copiar as tabelas diretamente poderia associar chamados a pessoas ou ativos errados. Antes da primeira execução com dados reais, faça backup e defina um mapeamento/importador. Para voltar ao monólito usando o volume antigo, pare a arquitetura nova e execute `docker compose -f docker-compose.monolito.yml up --build`.

### Iniciar um serviço isolado

Os serviços têm Dockerfiles separados. `docker compose up --build usuarios` inicia o contêiner de Usuários e seu banco; Inventário é iniciado com `docker compose up --build inventario`. Chamados precisa que Usuários e Inventário estejam disponíveis para as operações que validam referências. A rede do Compose e a ausência de portas públicas são mantidas.

## Segurança e comunicação

- O serviço de Usuários emite JWT HS256 com emissor `helpdesk-ti` e validade padrão de 60 minutos. Cada serviço de domínio verifica assinatura, emissor, algoritmo, validade, id e perfil usando o mesmo segredo de ambiente.
- Rotas mantêm as permissões existentes: solicitantes só veem seus chamados; técnico/admin atribuem e tratam; só admin cadastra usuários.
- Chamados repassa o bearer token recebido nas consultas HTTP a Usuários e Inventário. O timeout é 2 segundos por padrão (`TIMEOUT_SERVICOS`); timeout, falha de rede e erro 5xx viram HTTP 503 com mensagem clara.
- Cabeçalhos de segurança e limite de corpo de 64 KB permanecem nos serviços e Gateway. Contêineres não rodam como root, têm sistema de arquivos somente leitura, sem capacidades extras, e usam `no-new-privileges`.
- O bloqueio de tentativas de login permanece em memória no serviço de Usuários. Com várias réplicas, seria necessário compartilhá-lo via Redis.

## Testes

Instale as dependências e execute:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

O workflow do GitHub Actions executa os testes e o `pip-audit` ao enviar alterações.

### Demonstração local sem Docker

Abra a pasta `demo-local` no VS Code para explorar e testar a arquitetura sem Docker. Consulte o [guia local](demo-local/README.md) para iniciar a interface, executar o teste integrado e encerrar os processos. O modo de teste usa bancos temporários; a demonstração manual grava apenas em `demo-local/data/`.

## Arquitetura de referência

O monólito original continua em `app/`, com seus testes originais, Dockerfile e banco compartilhado. `docker-compose.monolito.yml` mantém a forma de executá-lo usando o volume antigo. Os novos serviços estão em `services/usuarios`, `services/inventario` e `services/chamados`; o Gateway está em `gateway/`.
