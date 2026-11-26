import asyncio
import os
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from services.shared.security import SecurityHeaders

USUARIOS_URL = os.getenv("USUARIOS_URL", "http://usuarios:8000")
INVENTARIO_URL = os.getenv("INVENTARIO_URL", "http://inventario:8000")
CHAMADOS_URL = os.getenv("CHAMADOS_URL", "http://chamados:8000")
WEB = Path(__file__).resolve().parents[1] / "app" / "web"
DOCS_ATIVA = os.getenv("DOCS", "1") == "1"
SERVICOS = {
    "usuarios": USUARIOS_URL,
    "inventario": INVENTARIO_URL,
    "chamados": CHAMADOS_URL,
}
METODOS = ["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS", "HEAD"]

app = FastAPI(title="HelpDesk TI - API Gateway", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SecurityHeaders)


def destino(path: str) -> tuple[str, str] | None:
    if path.startswith("auth/") or path == "auth" or path.startswith("usuarios"):
        return USUARIOS_URL, "/" + path
    if path.startswith("ativos"):
        return INVENTARIO_URL, "/" + path
    if (path.startswith("chamados") or path.startswith("notificacoes")
            or (DOCS_ATIVA and (path.startswith("docs/chamados") or path.startswith("openapi/chamados.json")))):
        return CHAMADOS_URL, "/" + path
    if DOCS_ATIVA and (path.startswith("docs/usuarios") or path.startswith("openapi/usuarios.json")):
        return USUARIOS_URL, "/" + path
    if DOCS_ATIVA and (path.startswith("docs/inventario") or path.startswith("openapi/inventario.json")):
        return INVENTARIO_URL, "/" + path
    return None


@app.get("/", include_in_schema=False)
def tela_inicial():
    return Response((WEB / "index.html").read_bytes(), media_type="text/html; charset=utf-8")


@app.get("/app.js", include_in_schema=False)
def script():
    return Response((WEB / "app.js").read_bytes(), media_type="text/javascript; charset=utf-8")


@app.get("/estilo.css", include_in_schema=False)
def estilo():
    return Response((WEB / "estilo.css").read_bytes(), media_type="text/css; charset=utf-8")


@app.get("/docs", response_class=HTMLResponse, include_in_schema=False)
def documentacao():
    if not DOCS_ATIVA:
        return Response(status_code=404)
    return """<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>HelpDesk TI API</title>
    <h1>Documentação da API</h1><ul><li><a href="/docs/usuarios">Usuários e autenticação</a></li>
    <li><a href="/docs/inventario">Inventário</a></li><li><a href="/docs/chamados">Chamados e notificações</a></li></ul></html>"""


@app.get("/saude", tags=["Saúde"])
async def saude():
    async def verificar(nome: str, url: str):
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resposta = await client.get(f"{url}/saude")
            return nome, "ok" if resposta.status_code == 200 else "indisponivel"
        except (httpx.TimeoutException, httpx.NetworkError):
            return nome, "indisponivel"

    resultados = await asyncio.gather(*(verificar(nome, url) for nome, url in SERVICOS.items()))
    servicos = dict(resultados)
    online = all(estado == "ok" for estado in servicos.values())
    return JSONResponse(status_code=200 if online else 503,
                        content={"status": "ok" if online else "degradado", "servicos": servicos})


@app.api_route("/{path:path}", methods=METODOS, include_in_schema=False)
async def encaminhar(path: str, request: Request):
    alvo = destino(path)
    if alvo is None:
        return JSONResponse(status_code=404, content={"detail": "Rota não encontrada."})
    base_url, upstream_path = alvo
    headers = dict(request.headers)
    for header in ("host", "content-length", "connection", "transfer-encoding"):
        headers.pop(header, None)
    headers["x-forwarded-for"] = request.client.host if request.client else "-"
    headers["x-forwarded-proto"] = request.url.scheme
    body = await request.body()
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            upstream = await client.request(
                request.method, f"{base_url.rstrip('/')}{upstream_path}",
                params=request.query_params, content=body, headers=headers,
            )
    except (httpx.TimeoutException, httpx.NetworkError):
        return JSONResponse(status_code=503, content={"detail": "O serviço solicitado está indisponível. Tente novamente."})
    response_headers = {}
    for header in ("content-type", "cache-control", "www-authenticate", "content-disposition"):
        if header in upstream.headers:
            response_headers[header] = upstream.headers[header]
    return Response(content=upstream.content, status_code=upstream.status_code, headers=response_headers)
