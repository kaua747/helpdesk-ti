from fastapi import HTTPException
import httpx

TIMEOUT_SERVICOS = float(__import__("os").getenv("TIMEOUT_SERVICOS", "2.0"))


def get_json(base_url: str, path: str, authorization: str) -> dict:
    try:
        response = httpx.get(
            f"{base_url.rstrip('/')}{path}",
            headers={"Authorization": authorization},
            timeout=TIMEOUT_SERVICOS,
        )
    except (httpx.TimeoutException, httpx.NetworkError) as erro:
        raise HTTPException(503, "Um serviço necessário está indisponível. Tente novamente.") from erro
    if response.status_code == 404:
        raise HTTPException(404, "O registro relacionado não foi encontrado.")
    if response.status_code in (401, 403):
        raise HTTPException(response.status_code, "A validação do acesso ao serviço relacionado falhou.")
    if response.status_code >= 500:
        raise HTTPException(503, "Um serviço necessário está indisponível. Tente novamente.")
    if response.is_error:
        raise HTTPException(503, "Não foi possível validar o registro relacionado.")
    return response.json()
