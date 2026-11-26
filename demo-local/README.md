# Teste e demonstração local

Esta pasta permite testar Gateway e microsserviços sem Docker. Os processos usam portas locais, os serviços continuam separados e as chamadas entre eles seguem HTTP.

## Abrir no VS Code

Abra esta pasta (`demo-local`) no VS Code. Se ainda não instalou as dependências do projeto, execute no terminal integrado:

```powershell
.\setup.ps1
```

Depois use `Terminal → Run Task` e escolha uma das tarefas:

- **Helpdesk: Testar tudo** — executa `pytest` e depois sobe os quatro processos em portas temporárias para testar login, JWT, abertura/atribuição/resolução/fechamento, permissões, notificações e falha de Inventário; encerra os processos ao terminar.
- **Helpdesk: Executar testes pytest** — executa os testes automatizados do repositório.
- **Helpdesk: Testar arquitetura local** — executa apenas o teste integrado HTTP entre os quatro processos.
- **Helpdesk: Iniciar demonstração local** — sobe os quatro processos para você explorar. Abra <http://localhost:8000>. Para encerrar, pressione `Ctrl+C` no terminal da tarefa.

Também é possível executar os comandos diretamente:

```powershell
..\.venv\Scripts\python.exe .\demo.py test
..\.venv\Scripts\python.exe .\demo.py all
..\.venv\Scripts\python.exe .\demo.py serve
```

## Contas de demonstração

As contas de exemplo usam a senha `Helpdesk2026`:

- `admin@empresa.com` — administrador
- `carla@empresa.com` — técnica
- `ana@empresa.com` — solicitante

O modo `serve` usa `demo-local/data/` para guardar os bancos de demonstração entre execuções. Esses arquivos são ignorados pelo Git. O modo `test` usa bancos temporários separados e os remove ao terminar.

O script gera um segredo JWT aleatório só para os processos locais; ele não grava o segredo em arquivo. O Gateway usa a porta 8000 e os serviços usam portas internas livres escolhidas no início. Se a porta 8000 já estiver ocupada, feche a aplicação que a utiliza ou execute `python .\demo.py serve --gateway-port 8080` e abra <http://localhost:8080>.

## O que o teste confirma

1. Os três serviços iniciam e respondem à saúde.
2. O Gateway entrega a interface e encaminha login e rotas.
3. Chamados valida o JWT e consulta o ativo e o técnico por HTTP, repassando o bearer token.
4. O fluxo completo mantém SLA, transições de status, comentários e notificações.
5. Rotas protegidas sem token respondem 401.
6. Com Inventário parado, usuários e chamados continuam acessíveis; abrir chamado com ativo responde 503. O teste reinicia Inventário e confirma a recuperação.

Os bancos deste teste são descartáveis e não substituem os testes `pytest` do projeto nem a validação final com Docker Compose.
