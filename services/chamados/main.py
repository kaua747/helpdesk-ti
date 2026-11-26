import os
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from services.shared.auth import Principal, exigir_perfil, usuario_atual
from services.shared.database import Base, SessionLocal, engine, get_db
from services.shared.errors import NaoEncontrado, RegraDeNegocio, SemPermissao, registrar_erros
from services.shared.http import get_json
from services.shared.security import SecurityHeaders
from services.chamados.modelos import Chamado, Comentario, Notificacao
from services.chamados.schemas import (
    Atribuicao, ChamadoCriar, ChamadoSaida, ComentarioCriar, ComentarioSaida,
    MudancaStatus, NotificacaoSaida, Painel, Status,
)

USUARIOS_URL = os.getenv("USUARIOS_URL", "http://usuarios:8000")
INVENTARIO_URL = os.getenv("INVENTARIO_URL", "http://inventario:8000")
HORAS_SLA = {"critica": 4, "alta": 8, "media": 24, "baixa": 72}
TRANSICOES = {
    "aberto": {"em_atendimento"}, "em_atendimento": {"resolvido"},
    "resolvido": {"fechado", "em_atendimento"}, "fechado": set(),
}
EQUIPE = ("tecnico", "admin")


def salvar(db: Session, objeto):
    db.add(objeto)
    db.commit()
    db.refresh(objeto)
    return objeto


def notificar(db: Session, tipo: str, destinatario_id: int, mensagem: str):
    return salvar(db, Notificacao(tipo=tipo, destinatario_id=destinatario_id, mensagem=mensagem, criada_em=datetime.now()))


def carregar_exemplos(db: Session) -> None:
    if db.scalar(select(Chamado.id).limit(1)):
        return
    agora = datetime.now()
    c1 = Chamado(titulo="Computador não liga", descricao="Apertei o botão e nada acontece.", prioridade="alta",
                 status="em_atendimento", solicitante_id=2, tecnico_id=4, ativo_id=1,
                 criado_em=agora, prazo_sla=agora + timedelta(hours=8))
    c2 = Chamado(titulo="Impressora atolando papel", descricao="Atola a cada 3 folhas.", prioridade="media",
                 status="aberto", solicitante_id=3, ativo_id=2, criado_em=agora, prazo_sla=agora + timedelta(hours=24))
    c3 = Chamado(titulo="Acesso ao sistema de RH", descricao="Preciso de acesso para a nova estagiária.", prioridade="baixa",
                 status="aberto", solicitante_id=3, criado_em=agora, prazo_sla=agora + timedelta(hours=72))
    db.add_all([c1, c2, c3])
    db.commit()
    for tipo, destinatario, mensagem in [
        ("ChamadoAberto", 2, f"Seu chamado #1 foi aberto. Prazo: {c1.prazo_sla:%d/%m %H:%M}."),
        ("ChamadoAberto", 3, f"Seu chamado #2 foi aberto. Prazo: {c2.prazo_sla:%d/%m %H:%M}."),
        ("ChamadoAberto", 3, f"Seu chamado #3 foi aberto. Prazo: {c3.prazo_sla:%d/%m %H:%M}."),
        ("ChamadoAtribuido", 4, "O chamado #1 foi atribuído a você."),
    ]:
        notificar(db, tipo, destinatario, mensagem)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    if os.getenv("DADOS_EXEMPLO", "1") == "1":
        with SessionLocal() as db:
            carregar_exemplos(db)
    yield


app = FastAPI(title="HelpDesk - Serviço de Chamados", lifespan=lifespan,
              docs_url="/docs/chamados" if os.getenv("DOCS", "1") == "1" else None,
              openapi_url="/openapi/chamados.json" if os.getenv("DOCS", "1") == "1" else None,
              redoc_url=None)
app.add_middleware(SecurityHeaders)
registrar_erros(app)


@app.get("/saude", tags=["Saúde"])
def saude():
    return {"status": "ok", "servico": "chamados"}


def _obter(db: Session, chamado_id: int, usuario: Principal) -> Chamado:
    chamado = db.get(Chamado, chamado_id)
    if chamado is None or not (usuario.perfil in EQUIPE or chamado.solicitante_id == usuario.id):
        raise NaoEncontrado(f"Chamado {chamado_id} não encontrado.")
    return chamado


@app.post("/chamados", response_model=ChamadoSaida, status_code=201)
def abrir(dados: ChamadoCriar, db: Session = Depends(get_db), usuario: Principal = Depends(usuario_atual),
          authorization: str = Header(..., alias="Authorization")):
    if dados.ativo_id is not None:
        get_json(INVENTARIO_URL, f"/ativos/{dados.ativo_id}", authorization)
    agora = datetime.now()
    chamado = Chamado(**dados.model_dump(), solicitante_id=usuario.id, status="aberto", criado_em=agora,
                      prazo_sla=agora + timedelta(hours=HORAS_SLA[dados.prioridade]))
    salvar(db, chamado)
    notificar(db, "ChamadoAberto", usuario.id,
              f"Seu chamado #{chamado.id} foi aberto. Prazo: {chamado.prazo_sla:%d/%m %H:%M}.")
    return chamado


@app.get("/chamados", response_model=list[ChamadoSaida])
def listar(status: Status | None = None, tecnico_id: int | None = None, db: Session = Depends(get_db),
           usuario: Principal = Depends(usuario_atual)):
    consulta = select(Chamado).order_by(Chamado.id)
    if usuario.perfil not in EQUIPE:
        consulta = consulta.where(Chamado.solicitante_id == usuario.id)
    if status:
        consulta = consulta.where(Chamado.status == status)
    if tecnico_id:
        consulta = consulta.where(Chamado.tecnico_id == tecnico_id)
    return list(db.scalars(consulta))


@app.get("/chamados/painel", response_model=Painel)
def painel(db: Session = Depends(get_db), usuario: Principal = Depends(usuario_atual)):
    consulta = select(Chamado)
    if usuario.perfil not in EQUIPE:
        consulta = consulta.where(Chamado.solicitante_id == usuario.id)
    chamados = list(db.scalars(consulta))
    agora = datetime.now()
    atrasados = sum(1 for c in chamados if c.status in ("aberto", "em_atendimento") and c.prazo_sla < agora)
    return {"total": len(chamados), "por_status": dict(Counter(c.status for c in chamados)), "atrasados": atrasados}


@app.get("/chamados/{chamado_id}", response_model=ChamadoSaida)
def obter(chamado_id: int, db: Session = Depends(get_db), usuario: Principal = Depends(usuario_atual)):
    return _obter(db, chamado_id, usuario)


@app.patch("/chamados/{chamado_id}/atribuir", response_model=ChamadoSaida)
def atribuir(chamado_id: int, dados: Atribuicao, db: Session = Depends(get_db),
             usuario: Principal = Depends(exigir_perfil(*EQUIPE)),
             authorization: str = Header(..., alias="Authorization")):
    chamado = _obter(db, chamado_id, usuario)
    if chamado.status in ("resolvido", "fechado"):
        raise RegraDeNegocio("Não é possível atribuir um chamado resolvido ou fechado.")
    tecnico = get_json(USUARIOS_URL, f"/usuarios/{dados.tecnico_id}", authorization)
    if tecnico.get("perfil") != "tecnico":
        raise RegraDeNegocio(f"Usuário {dados.tecnico_id} não é técnico.")
    chamado.tecnico_id = dados.tecnico_id
    if chamado.status == "aberto":
        chamado.status = "em_atendimento"
    salvar(db, chamado)
    notificar(db, "ChamadoAtribuido", dados.tecnico_id, f"O chamado #{chamado.id} foi atribuído a você.")
    return chamado


@app.patch("/chamados/{chamado_id}/status", response_model=ChamadoSaida)
def mudar_status(chamado_id: int, dados: MudancaStatus, db: Session = Depends(get_db),
                 usuario: Principal = Depends(usuario_atual)):
    chamado = _obter(db, chamado_id, usuario)
    pode_solicitante = chamado.status == "resolvido" and dados.status in ("fechado", "em_atendimento")
    if not (usuario.perfil in EQUIPE or pode_solicitante):
        raise SemPermissao("Você não pode mudar o status deste chamado.")
    if dados.status not in TRANSICOES[chamado.status]:
        raise RegraDeNegocio(f"Não é possível ir de '{chamado.status}' para '{dados.status}'.")
    if dados.status == "em_atendimento" and chamado.tecnico_id is None:
        raise RegraDeNegocio("Atribua um técnico antes de iniciar o atendimento.")
    chamado.status = dados.status
    salvar(db, chamado)
    if dados.status == "resolvido":
        notificar(db, "ChamadoResolvido", chamado.solicitante_id,
                  f"Seu chamado #{chamado.id} foi resolvido. Confirme se está tudo certo.")
    return chamado


@app.post("/chamados/{chamado_id}/comentarios", response_model=ComentarioSaida, status_code=201)
def comentar(chamado_id: int, dados: ComentarioCriar, db: Session = Depends(get_db),
             usuario: Principal = Depends(usuario_atual)):
    chamado = _obter(db, chamado_id, usuario)
    if chamado.status == "fechado":
        raise RegraDeNegocio("Chamados fechados não recebem comentários.")
    return salvar(db, Comentario(chamado_id=chamado.id, autor_id=usuario.id, texto=dados.texto, criado_em=datetime.now()))


@app.get("/notificacoes", response_model=list[NotificacaoSaida])
def notificacoes(db: Session = Depends(get_db), usuario: Principal = Depends(usuario_atual)):
    return list(db.scalars(select(Notificacao).where(Notificacao.destinatario_id == usuario.id).order_by(Notificacao.id)))
