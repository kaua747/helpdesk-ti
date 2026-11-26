import os
from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

JWT_SEGREDO = os.getenv("JWT_SEGREDO", "")
JWT_EMISSOR = "helpdesk-ti"
JWT_ALGORITMO = "HS256"
TOKEN_MINUTOS = int(os.getenv("TOKEN_MINUTOS", "60"))
bearer = HTTPBearer(auto_error=False)

if len(JWT_SEGREDO) < 32:
    raise RuntimeError("Defina JWT_SEGREDO com pelo menos 32 caracteres em todos os serviços.")


@dataclass(frozen=True)
class Principal:
    id: int
    perfil: str


def criar_token(usuario_id: int, perfil: str) -> tuple[str, object]:
    from datetime import datetime, timedelta, timezone

    agora = datetime.now(timezone.utc)
    expira = agora + timedelta(minutes=TOKEN_MINUTOS)
    dados = {"sub": str(usuario_id), "perfil": perfil, "iat": agora, "exp": expira, "iss": JWT_EMISSOR}
    return jwt.encode(dados, JWT_SEGREDO, algorithm=JWT_ALGORITMO), expira


def validar_token(token: str) -> Principal:
    if len(JWT_SEGREDO) < 32:
        raise RuntimeError("JWT_SEGREDO deve ter pelo menos 32 caracteres.")
    try:
        dados = jwt.decode(
            token, JWT_SEGREDO, algorithms=[JWT_ALGORITMO], issuer=JWT_EMISSOR,
            options={"require": ["exp", "iat", "sub", "iss", "perfil"]},
        )
        usuario_id = int(dados["sub"])
        perfil = dados["perfil"]
        if usuario_id <= 0 or perfil not in {"solicitante", "tecnico", "admin"}:
            raise ValueError("claims inválidos")
        return Principal(usuario_id, perfil)
    except (jwt.PyJWTError, ValueError, TypeError, KeyError) as erro:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Faça login para continuar.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from erro


def usuario_atual(credenciais: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Principal:
    if credenciais is None or credenciais.scheme.lower() != "bearer":
        raise HTTPException(401, "Faça login para continuar.", headers={"WWW-Authenticate": "Bearer"})
    return validar_token(credenciais.credentials)


def exigir_perfil(*perfis: str):
    def verificar(usuario: Principal = Depends(usuario_atual)) -> Principal:
        if usuario.perfil not in perfis:
            raise HTTPException(403, "Você não tem permissão para esta ação.")
        return usuario
    return verificar
