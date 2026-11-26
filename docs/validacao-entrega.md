# Evidências de validação — HelpDesk TI

Registro das verificações feitas em 25/11/2026 para os requisitos de arquitetura do projeto. Este documento diferencia testes executados de verificações que ainda dependem do Docker Desktop.

## Testes automatizados

Comando:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Resultado observado:

```text
43 passed, 1 warning in 18.89s
```

O aviso é uma depreciação do uso de `httpx` pelo `starlette.testclient`; não causou falha nos testes.

Também foram adicionados testes para o fluxo de recuperação de senha: envio do código (com SMTP simulado no teste), redefinição bem-sucedida e rejeição de código inválido.

## Teste integrado dos quatro processos

Comando:

```powershell
..\.venv\Scripts\python.exe .\demo.py test
```

Resultado observado:

```text
PASSOU: Gateway, Swagger, JWT, permissões, HTTP entre serviços, fluxo do chamado e notificações.
PASSOU: 401 sem token, 503 com Inventário parado, serviços restantes disponíveis e recuperação após reinício.
Os bancos temporários de teste serão removidos ao encerrar este comando.
```

Esse teste inicia Usuários, Inventário, Chamados e Gateway como processos separados, usa HTTP entre eles e descarta os bancos temporários ao terminar.

## Docker Compose

`docker compose config --quiet` terminou sem erro, validando a configuração e a interpolação do Compose.

A execução completa com Docker **não foi validada** nesta sessão. O Docker Desktop foi iniciado, mas o daemon Linux permaneceu indisponível e `docker info` retornou:

```text
failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine
```

Quando o Docker Desktop estiver operacional, ainda é necessário executar `docker compose up --build`, verificar `/saude`, abrir a tela e repetir os fluxos principais no navegador. Esse passo é necessário para confirmar o build e a execução dos contêineres, além do teste integrado local.

## Recuperação de senha

O caminho de redefinição por código tem teste de integração do endpoint com envio de e-mail simulado. A entrega real depende de configurar SMTP no `.env`; nenhum envio para uma caixa postal real foi feito durante os testes.

## Apresentação

O roteiro está em [roteiro-apresentacao.md](roteiro-apresentacao.md). As imagens e a demonstração visual disponíveis estão em `docs/`; a gravação final do vídeo permanece pendente.
