"""Start or exercise the HelpDesk microservices locally without Docker."""
from __future__ import annotations

import argparse
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = Path(__file__).resolve().parent
HOST = "127.0.0.1"
SAMPLE_EMAILS = {
    "tecnico": "carla@empresa.com",
    "solicitante": "ana@empresa.com",
}
MODULES = {
    "usuarios": "services.usuarios.main:app",
    "inventario": "services.inventario.main:app",
    "chamados": "services.chamados.main:app",
    "gateway": "gateway.main:app",
}


def porta_livre() -> int:
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return int(sock.getsockname()[1])


def portas_backend(porta_gateway: int) -> dict[str, int]:
    reservadas = {porta_gateway}
    resultado = {}
    for nome in ("usuarios", "inventario", "chamados"):
        porta = porta_livre()
        while porta in reservadas:
            porta = porta_livre()
        resultado[nome] = porta
        reservadas.add(porta)
    resultado["gateway"] = porta_gateway
    return resultado


class Servidores:
    def __init__(self, gateway_port: int, data_dir: Path, mostrar_logs: bool = False):
        self.gateway_port = gateway_port
        self.ports = portas_backend(gateway_port)
        self.data_dir = data_dir
        self.mostrar_logs = mostrar_logs
        self.secret = secrets.token_urlsafe(48)
        self.processes: dict[str, subprocess.Popen] = {}
        self.logs: dict[str, deque[str]] = {name: deque(maxlen=40) for name in MODULES}
        self.log_threads: list[threading.Thread] = []

    def _environment(self, name: str) -> dict[str, str]:
        env = os.environ.copy()
        env.update({"JWT_SEGREDO": self.secret, "DADOS_EXEMPLO": "1", "DOCS": "1"})
        if name != "gateway":
            env["DATABASE_URL"] = "sqlite:///" + (self.data_dir / f"{name}.db").resolve().as_posix()
        if name == "chamados":
            env["USUARIOS_URL"] = f"http://{HOST}:{self.ports['usuarios']}"
            env["INVENTARIO_URL"] = f"http://{HOST}:{self.ports['inventario']}"
            env["TIMEOUT_SERVICOS"] = "1.0"
        if name == "gateway":
            env["USUARIOS_URL"] = f"http://{HOST}:{self.ports['usuarios']}"
            env["INVENTARIO_URL"] = f"http://{HOST}:{self.ports['inventario']}"
            env["CHAMADOS_URL"] = f"http://{HOST}:{self.ports['chamados']}"
        return env

    def _drain_logs(self, name: str, stream) -> None:
        for line in iter(stream.readline, ""):
            self.logs[name].append(line.rstrip())
            if self.mostrar_logs:
                print(f"[{name}] {line}", end="", flush=True)
        stream.close()

    def start(self, name: str) -> None:
        command = [sys.executable, "-m", "uvicorn", MODULES[name], "--host", HOST, "--port", str(self.ports[name])]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=self._environment(name),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            creationflags=creationflags,
        )
        self.processes[name] = process
        thread = threading.Thread(target=self._drain_logs, args=(name, process.stdout), daemon=True)
        thread.start()
        self.log_threads.append(thread)

    def _failure_message(self, name: str, reason: str) -> str:
        recent = "\n".join(self.logs[name])
        suffix = f"\nÚltimas mensagens:\n{recent}" if recent else ""
        return f"Falha no serviço {name}: {reason}.{suffix}"

    def wait_healthy(self, name: str, timeout: float = 25) -> None:
        until = time.monotonic() + timeout
        url = f"http://{HOST}:{self.ports[name]}/saude"
        while time.monotonic() < until:
            process = self.processes[name]
            if process.poll() is not None:
                raise RuntimeError(self._failure_message(name, f"processo terminou com código {process.returncode}"))
            try:
                with urlopen(url, timeout=1) as response:
                    if response.status == 200:
                        return
            except URLError as erro:
                if isinstance(erro.reason, PermissionError):
                    raise RuntimeError(
                        "O ambiente bloqueou a conexão local com o serviço. Execute esta tarefa no terminal "
                        "do VS Code no seu computador, fora de um ambiente restrito."
                    ) from erro
            except (HTTPError, TimeoutError, OSError):
                pass
            time.sleep(0.25)
        raise RuntimeError(self._failure_message(name, "tempo limite aguardando a rota /saude"))

    def start_stack(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for name in ("usuarios", "inventario", "chamados"):
            self.start(name)
            self.wait_healthy(name)
        self.start("gateway")
        self.wait_healthy("gateway")

    def stop_one(self, name: str) -> None:
        process = self.processes.pop(name, None)
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)

    def stop_all(self) -> None:
        for name in reversed(list(self.processes)):
            self.stop_one(name)
        for thread in self.log_threads:
            thread.join(timeout=1)


def executar_teste() -> None:
    try:
        import httpx
    except ImportError as erro:
        raise RuntimeError("Instale as dependências de desenvolvimento: python -m pip install -r requirements-dev.txt") from erro

    with tempfile.TemporaryDirectory(prefix="helpdesk-ti-demo-test-") as temporary:
        stack = Servidores(porta_livre(), Path(temporary))
        try:
            stack.start_stack()
            base = f"http://{HOST}:{stack.gateway_port}"
            with httpx.Client(base_url=base, timeout=6) as client:
                assert client.get("/").status_code == 200, "Gateway não entregou a interface"
                assert client.get("/docs/usuarios").status_code == 200, "Swagger de Usuários não respondeu"
                assert client.get("/ativos").status_code == 401, "Inventário deveria exigir JWT"

                logins = {}
                for key in ("solicitante", "tecnico"):
                    response = client.post("/auth/login", json={"email": SAMPLE_EMAILS[key], "senha": "Helpdesk2026"})
                    assert response.status_code == 200, f"Login de {key} falhou: {response.text}"
                    logins[key] = {"Authorization": f"Bearer {response.json()['access_token']}"}

                ticket = client.post("/chamados", headers=logins["solicitante"], json={
                    "titulo": "Verificação local", "descricao": "Chamado de integração entre serviços.",
                    "prioridade": "critica", "ativo_id": 1,
                })
                assert ticket.status_code == 201, f"Abertura falhou: {ticket.text}"
                ticket_id = ticket.json()["id"]

                response = client.patch(f"/chamados/{ticket_id}/atribuir", headers=logins["tecnico"], json={"tecnico_id": 4})
                assert response.status_code == 200 and response.json()["status"] == "em_atendimento", f"Atribuição falhou: {response.text}"
                response = client.patch(f"/chamados/{ticket_id}/status", headers=logins["tecnico"], json={"status": "resolvido"})
                assert response.status_code == 200, f"Resolução falhou: {response.text}"
                response = client.post(f"/chamados/{ticket_id}/comentarios", headers=logins["solicitante"], json={"texto": "Confirmo o atendimento."})
                assert response.status_code == 201, f"Comentário falhou: {response.text}"
                response = client.patch(f"/chamados/{ticket_id}/status", headers=logins["solicitante"], json={"status": "fechado"})
                assert response.status_code == 200 and response.json()["status"] == "fechado", f"Fechamento falhou: {response.text}"
                avisos = client.get("/notificacoes", headers=logins["solicitante"]).json()
                assert {"ChamadoAberto", "ChamadoResolvido"}.issubset({item["tipo"] for item in avisos}), "Notificações esperadas não foram registradas"

                stack.stop_one("inventario")
                time.sleep(0.5)
                assert client.get("/usuarios", headers=logins["solicitante"]).status_code == 200, "Usuários caiu junto com Inventário"
                assert client.get("/chamados", headers=logins["solicitante"]).status_code == 200, "Chamados caiu junto com Inventário"
                response = client.post("/chamados", headers=logins["solicitante"], json={
                    "titulo": "Falha parcial", "descricao": "Teste de Inventário fora do ar.",
                    "prioridade": "alta", "ativo_id": 1,
                })
                assert response.status_code == 503, f"Esperava 503 com Inventário parado, recebi {response.status_code}: {response.text}"
                stack.start("inventario")
                stack.wait_healthy("inventario")
                assert client.get("/saude").status_code == 200, "Gateway não recuperou a saúde após reiniciar Inventário"

            print("PASSOU: Gateway, Swagger, JWT, permissões, HTTP entre serviços, fluxo do chamado e notificações.")
            print("PASSOU: 401 sem token, 503 com Inventário parado, serviços restantes disponíveis e recuperação após reinício.")
            print("Os bancos temporários de teste serão removidos ao encerrar este comando.")
        finally:
            stack.stop_all()


def executar_pytest() -> None:
    resultado = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT, check=False)
    if resultado.returncode != 0:
        raise RuntimeError(f"A suíte pytest terminou com código {resultado.returncode}.")


def iniciar_demo(gateway_port: int) -> None:
    data_dir = DEMO_DIR / "data"
    stack = Servidores(gateway_port, data_dir, mostrar_logs=True)
    try:
        stack.start_stack()
        print("\nHelpDesk local está no ar.")
        print(f"Tela: http://localhost:{gateway_port}")
        print(f"Saúde: http://localhost:{gateway_port}/saude")
        print(f"Documentação: http://localhost:{gateway_port}/docs")
        print("Login técnico: carla@empresa.com / Helpdesk2026")
        print("Login solicitante: ana@empresa.com / Helpdesk2026")
        print("Pressione Ctrl+C neste terminal para encerrar os serviços.")
        while True:
            for name, process in stack.processes.items():
                if process.poll() is not None:
                    raise RuntimeError(stack._failure_message(name, f"processo terminou com código {process.returncode}"))
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nEncerrando os processos da demonstração local.")
    finally:
        stack.stop_all()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("test", help="Sobe os serviços em bancos temporários e valida o fluxo integrado")
    commands.add_parser("pytest", help="Executa a suíte automatizada do repositório")
    commands.add_parser("all", help="Executa pytest e depois o teste HTTP integrado")
    serve = commands.add_parser("serve", help="Sobe os serviços para exploração manual no navegador")
    serve.add_argument("--gateway-port", type=int, default=8000, help="Porta local do Gateway (padrão: 8000)")
    args = parser.parse_args()
    try:
        if args.command == "test":
            executar_teste()
        elif args.command == "pytest":
            executar_pytest()
        elif args.command == "all":
            executar_pytest()
            executar_teste()
        else:
            iniciar_demo(args.gateway_port)
    except Exception as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
