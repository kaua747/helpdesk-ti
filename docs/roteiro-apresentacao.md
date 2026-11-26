# Roteiro de apresentação — HelpDesk TI

Tempo alvo: 5 minutos. Gravar a tela com narração; publicar o vídeo como não listado ou com acesso por link e inserir o endereço no início do README.

| Tempo | Demonstração | Fala sugerida |
|---|---|---|
| 0:00–0:45 | Diagrama do README | “O sistema saiu de um único processo e banco. O Gateway recebe as chamadas; Usuários, Inventário e Chamados têm dados e contêineres independentes. Chamados verifica técnico e ativo por HTTP.” |
| 0:45–1:20 | `docker compose up --build`, depois `docker compose ps` | “O Compose constrói e inicia os três serviços, seus bancos e o Gateway. Só a porta 8000 do Gateway é publicada na máquina.” |
| 1:20–2:35 | Interface pelo endereço do Gateway | Entrar como `carla@empresa.com`; abrir chamado, atribuir à Carla, resolver e fechar como a pessoa solicitante. Mostrar que o endereço continua sendo `localhost:8000`. |
| 2:35–3:10 | API sem token e login como solicitante | Fazer um `GET /chamados` sem bearer e mostrar 401. Entrar como Ana, tentar abrir o chamado de Bruno e mostrar 404/lista vazia. |
| 3:10–3:35 | Volumes dos bancos | Mostrar os três volumes: Usuários, Inventário e Chamados. Explicar que cada banco é escrito apenas pelo serviço dono. |
| 3:35–4:15 | Interrupção de Inventário | `docker compose stop inventario`; mostrar lista de usuários e chamados funcionando; tentar abrir chamado com ativo e mostrar 503. Depois `docker compose start inventario`. |
| 4:15–5:00 | README e testes | Explicar o que melhorou (implantação independente, fronteiras claras) e o custo (rede, timeout e indisponibilidade parcial). Se houver tempo, executar `pytest -q`. |

Antes da gravação, configure `.env`, deixe o Docker Engine ativo e feche outros programas que mostrem dados privados. Não mostre o valor de `JWT_SEGREDO`. O vídeo ainda precisa ser gravado e publicado; o link será acrescentado aqui e no início do README quando estiver disponível.
