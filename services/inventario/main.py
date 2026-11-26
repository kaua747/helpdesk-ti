import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from services.shared.auth import exigir_perfil, usuario_atual
from services.shared.database import Base, SessionLocal, engine, get_db
from services.shared.errors import NaoEncontrado, RegraDeNegocio, registrar_erros
from services.shared.security import SecurityHeaders
from services.inventario.modelos import Ativo
from services.inventario.schemas import AtivoCriar, AtivoSaida


def carregar_exemplos(db: Session) -> None:
    if db.scalar(select(Ativo.id).limit(1)):
        return
    db.add_all([
        Ativo(patrimonio="PAT-0001", tipo="computador", descricao="Desktop Dell OptiPlex", setor="Financeiro"),
        Ativo(patrimonio="PAT-0002", tipo="impressora", descricao="Impressora HP LaserJet", setor="RH"),
        Ativo(patrimonio="PAT-0003", tipo="notebook", descricao="Notebook Lenovo ThinkPad", setor="TI"),
    ])
    db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    if os.getenv("DADOS_EXEMPLO", "1") == "1":
        with SessionLocal() as db:
            carregar_exemplos(db)
    yield


app = FastAPI(title="HelpDesk - Serviço de Inventário", lifespan=lifespan,
              docs_url="/docs/inventario" if os.getenv("DOCS", "1") == "1" else None,
              openapi_url="/openapi/inventario.json" if os.getenv("DOCS", "1") == "1" else None,
              redoc_url=None)
app.add_middleware(SecurityHeaders)
registrar_erros(app)


@app.get("/saude", tags=["Saúde"])
def saude():
    return {"status": "ok", "servico": "inventario"}


@app.post("/ativos", response_model=AtivoSaida, status_code=201)
def criar(dados: AtivoCriar, db: Session = Depends(get_db), _=Depends(exigir_perfil("tecnico", "admin"))):
    if db.scalar(select(Ativo.id).where(Ativo.patrimonio == dados.patrimonio)):
        raise RegraDeNegocio("Já existe um ativo com este patrimônio.")
    ativo = Ativo(**dados.model_dump())
    db.add(ativo)
    db.commit()
    db.refresh(ativo)
    return ativo


@app.get("/ativos", response_model=list[AtivoSaida])
def listar(setor: str | None = Query(None, max_length=80), db: Session = Depends(get_db), _=Depends(usuario_atual)):
    consulta = select(Ativo).order_by(Ativo.id)
    if setor:
        consulta = consulta.where(Ativo.setor == setor)
    return list(db.scalars(consulta))


@app.get("/ativos/{ativo_id}", response_model=AtivoSaida)
def obter(ativo_id: int, db: Session = Depends(get_db), _=Depends(usuario_atual)):
    ativo = db.get(Ativo, ativo_id)
    if not ativo:
        raise NaoEncontrado(f"Ativo {ativo_id} não encontrado.")
    return ativo
