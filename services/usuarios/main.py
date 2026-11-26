import os
import secrets
import smtplib
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from threading import Lock

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from services.shared import passwords as senhas
from services.shared.auth import criar_token, exigir_perfil, usuario_atual
from services.shared.database import Base, SessionLocal, engine, get_db
from services.shared.errors import NaoEncontrado, RegraDeNegocio, registrar_erros
from services.shared.security import SecurityHeaders
from services.usuarios.modelos import Usuario
from services.usuarios.schemas import (Login, RecuperacaoConcluir, RecuperacaoSolicitar, SenhaAlterar,
                                       TokenSaida, UsuarioCriar, UsuarioPublico, UsuarioSaida)

falhas: dict[str, list[float]] = defaultdict(list)
trava = Lock()
recuperacoes: dict[str, tuple[str, float, int]] = {}
ultimo_envio_recuperacao: dict[str, float] = {}


def limpar_falhas(chave: str) -> list[float]:
    agora = time.monotonic()
    falhas[chave] = [instante for instante in falhas[chave] if agora - instante < int(os.getenv("LOGIN_JANELA_SEGUNDOS", "300"))]
    return falhas[chave]


def carregar_exemplos(db: Session) -> None:
    if db.scalar(select(Usuario.id).limit(1)):
        return
    senha = os.getenv("SENHA_EXEMPLO", "Helpdesk2026")
    for nome, email, perfil in [
        ("Admin TI", "admin@empresa.com", "admin"), ("Ana Souza", "ana@empresa.com", "solicitante"),
        ("Bruno Lima", "bruno@empresa.com", "solicitante"), ("Carla Dias", "carla@empresa.com", "tecnico"),
        ("Diego Rocha", "diego@empresa.com", "tecnico"),
    ]:
        db.add(Usuario(nome=nome, email=email, perfil=perfil, senha_hash=senhas.gerar_hash(senha)))
    db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    if os.getenv("DADOS_EXEMPLO", "1") == "1":
        with SessionLocal() as db:
            carregar_exemplos(db)
    yield


app = FastAPI(title="HelpDesk - Serviço de Usuários", lifespan=lifespan,
              docs_url="/docs/usuarios" if os.getenv("DOCS", "1") == "1" else None,
              openapi_url="/openapi/usuarios.json" if os.getenv("DOCS", "1") == "1" else None,
              redoc_url=None)
app.add_middleware(SecurityHeaders)
registrar_erros(app)


@app.get("/saude", tags=["Saúde"])
def saude():
    return {"status": "ok", "servico": "usuarios"}


@app.post("/auth/login", response_model=TokenSaida)
def login(dados: Login, request: Request, db: Session = Depends(get_db)):
    email = dados.email.lower()
    origem = request.headers.get("x-forwarded-for") or (request.client.host if request.client else "-")
    chave = f"{email}|{origem.split(',')[0].strip()}"
    with trava:
        historico = limpar_falhas(chave)
        if len(historico) >= int(os.getenv("LOGIN_MAX_FALHAS", "5")):
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Muitas tentativas. Tente de novo em alguns minutos.")

    usuario = db.scalar(select(Usuario).where(Usuario.email == email))
    senha_ok = senhas.conferir(dados.senha, usuario.senha_hash if usuario else senhas.HASH_FALSO)
    if not usuario or not senha_ok or not usuario.ativo:
        with trava:
            limpar_falhas(chave).append(time.monotonic())
        raise HTTPException(401, "E-mail ou senha inválidos.")

    with trava:
        falhas.pop(chave, None)
    token, expira = criar_token(usuario.id, usuario.perfil)
    return TokenSaida(access_token=token, expira_em=expira, usuario=UsuarioSaida.model_validate(usuario))


def enviar_codigo_recuperacao(destinatario: str, codigo: str) -> None:
    host = os.getenv("SMTP_HOST", "").strip()
    remetente = os.getenv("SMTP_FROM", "").strip()
    if not host or not remetente:
        raise HTTPException(503, "Recuperação por e-mail não está configurada. Peça ajuda ao administrador.")
    mensagem = EmailMessage()
    mensagem["Subject"] = "Código para redefinir sua senha do HelpDesk TI"
    mensagem["From"] = remetente
    mensagem["To"] = destinatario
    mensagem.set_content(f"Seu código de redefinição é {codigo}. Ele expira em 10 minutos. Se você não pediu esta alteração, ignore este e-mail.")
    porta = int(os.getenv("SMTP_PORT", "587"))
    timeout = float(os.getenv("SMTP_TIMEOUT", "8"))
    try:
        if os.getenv("SMTP_SSL", "0") == "1":
            with smtplib.SMTP_SSL(host, porta, timeout=timeout) as servidor:
                usuario, senha = os.getenv("SMTP_USER", ""), os.getenv("SMTP_PASSWORD", "")
                if usuario: servidor.login(usuario, senha)
                servidor.send_message(mensagem)
        else:
            with smtplib.SMTP(host, porta, timeout=timeout) as servidor:
                servidor.starttls()
                usuario, senha = os.getenv("SMTP_USER", ""), os.getenv("SMTP_PASSWORD", "")
                if usuario: servidor.login(usuario, senha)
                servidor.send_message(mensagem)
    except (OSError, smtplib.SMTPException) as erro:
        raise HTTPException(503, "Não foi possível enviar o e-mail agora. Tente novamente mais tarde.") from erro


@app.post("/auth/recuperar-senha", status_code=202)
def solicitar_recuperacao(dados: RecuperacaoSolicitar, db: Session = Depends(get_db)):
    email = str(dados.email).lower()
    usuario = db.scalar(select(Usuario).where(Usuario.email == email, Usuario.ativo.is_(True)))
    # Resposta uniforme para não revelar quais e-mails estão cadastrados.
    agora = time.monotonic()
    if usuario and agora - ultimo_envio_recuperacao.get(email, 0) >= 60:
        codigo = f"{secrets.randbelow(1_000_000):06d}"
        try:
            enviar_codigo_recuperacao(email, codigo)
            recuperacoes[email] = (senhas.gerar_hash(codigo), agora + 600, 0)
            ultimo_envio_recuperacao[email] = agora
        except HTTPException:
            # Não revelar se o e-mail existe nem detalhes de configuração SMTP.
            pass
    return {"detail": "Se o e-mail estiver cadastrado, enviaremos um código de recuperação."}


@app.post("/auth/redefinir-senha", status_code=204)
def concluir_recuperacao(dados: RecuperacaoConcluir, db: Session = Depends(get_db)):
    email = str(dados.email).lower()
    recuperacao = recuperacoes.get(email)
    if not recuperacao or time.monotonic() > recuperacao[1] or recuperacao[2] >= 5:
        raise HTTPException(400, "Código inválido ou expirado. Solicite outro código.")
    if not senhas.conferir(dados.codigo, recuperacao[0]):
        recuperacoes[email] = (recuperacao[0], recuperacao[1], recuperacao[2] + 1)
        raise HTTPException(400, "Código inválido ou expirado. Solicite outro código.")
    usuario = db.scalar(select(Usuario).where(Usuario.email == email, Usuario.ativo.is_(True)))
    if not usuario:
        recuperacoes.pop(email, None)
        raise HTTPException(400, "Código inválido ou expirado. Solicite outro código.")
    usuario.senha_hash = senhas.gerar_hash(dados.nova_senha)
    db.commit()
    recuperacoes.pop(email, None)
    return None


@app.get("/auth/eu", response_model=UsuarioSaida)
def eu(principal=Depends(usuario_atual), db: Session = Depends(get_db)):
    usuario = db.get(Usuario, principal.id)
    if not usuario or not usuario.ativo:
        raise HTTPException(401, "Faça login para continuar.", headers={"WWW-Authenticate": "Bearer"})
    return usuario


@app.patch("/auth/senha", status_code=204)
def alterar_senha(dados: SenhaAlterar, principal=Depends(usuario_atual), db: Session = Depends(get_db)):
    usuario = db.get(Usuario, principal.id)
    if not usuario or not usuario.ativo:
        raise HTTPException(401, "Faça login para continuar.", headers={"WWW-Authenticate": "Bearer"})
    if not senhas.conferir(dados.senha_atual, usuario.senha_hash):
        raise HTTPException(400, "A senha atual não confere.")
    usuario.senha_hash = senhas.gerar_hash(dados.nova_senha)
    db.commit()
    return None


@app.post("/usuarios", response_model=UsuarioSaida, status_code=201)
def criar(dados: UsuarioCriar, db: Session = Depends(get_db), _=Depends(exigir_perfil("admin"))):
    email = dados.email.lower()
    if db.scalar(select(Usuario.id).where(Usuario.email == email)):
        raise RegraDeNegocio("Já existe um usuário com este e-mail.")
    usuario = Usuario(nome=dados.nome, email=email, perfil=dados.perfil, senha_hash=senhas.gerar_hash(dados.senha))
    db.add(usuario)
    db.commit()
    db.refresh(usuario)
    return usuario


@app.get("/usuarios", response_model=list[UsuarioPublico])
def listar(perfil: str | None = Query(None), db: Session = Depends(get_db), _=Depends(usuario_atual)):
    consulta = select(Usuario).order_by(Usuario.id)
    if perfil:
        consulta = consulta.where(Usuario.perfil == perfil)
    return list(db.scalars(consulta))


@app.get("/usuarios/{usuario_id}", response_model=UsuarioPublico)
def obter(usuario_id: int, db: Session = Depends(get_db), _=Depends(usuario_atual)):
    usuario = db.get(Usuario, usuario_id)
    if not usuario or not usuario.ativo:
        raise NaoEncontrado(f"Usuário {usuario_id} não encontrado.")
    return usuario
