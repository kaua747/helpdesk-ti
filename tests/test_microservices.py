"""Testes de contrato das APIs divididas e das regras do domínio."""
import os

os.environ["JWT_SEGREDO"] = "test-only-secret-with-at-least-32-characters"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["DADOS_EXEMPLO"] = "0"

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from services.chamados import main as chamados
from services.chamados.modelos import Chamado
from services.inventario import main as inventario
from services.usuarios import main as usuarios
from services.usuarios.modelos import Usuario
from services.shared import passwords
from services.shared.database import Base, get_db


@pytest.fixture
def arquitetura(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Sessao = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def db_teste():
        db = Sessao()
        try:
            yield db
        finally:
            db.close()

    for api in (usuarios.app, inventario.app, chamados.app):
        api.dependency_overrides[get_db] = db_teste
    with Sessao() as db:
        for nome, email, perfil in [
            ("Admin", "admin@x.com", "admin"),
            ("Ana", "ana@x.com", "solicitante"),
            ("Carla", "carla@x.com", "tecnico"),
        ]:
            db.add(Usuario(nome=nome, email=email, perfil=perfil, senha_hash=passwords.gerar_hash("Senha123")))
        db.commit()
    with TestClient(usuarios.app) as u, TestClient(inventario.app) as i, TestClient(chamados.app) as c:
        yield {"usuarios": u, "inventario": i, "chamados": c}
    for api in (usuarios.app, inventario.app, chamados.app):
        api.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def tokens(arquitetura):
    resultado = {}
    for nome in ("admin", "ana", "carla"):
        resposta = arquitetura["usuarios"].post("/auth/login", json={"email": f"{nome}@x.com", "senha": "Senha123"})
        assert resposta.status_code == 200
        resultado[nome] = {"Authorization": f"Bearer {resposta.json()['access_token']}"}
    return resultado


def test_cada_servico_rejeita_requisicao_sem_token(arquitetura):
    assert arquitetura["usuarios"].get("/usuarios").status_code == 401
    assert arquitetura["inventario"].get("/ativos").status_code == 401
    assert arquitetura["chamados"].get("/chamados").status_code == 401


def test_recuperacao_de_senha_com_codigo_de_email(arquitetura, monkeypatch):
    enviados = []
    monkeypatch.setattr(usuarios, "enviar_codigo_recuperacao", lambda email, codigo: enviados.append((email, codigo)))
    usuarios.recuperacoes.clear()
    usuarios.ultimo_envio_recuperacao.clear()

    pedido = arquitetura["usuarios"].post("/auth/recuperar-senha", json={"email": "ana@x.com"})
    assert pedido.status_code == 202
    assert enviados and enviados[0][0] == "ana@x.com"

    dados = {"email": "ana@x.com", "codigo": enviados[0][1], "nova_senha": "NovaSenha456"}
    assert arquitetura["usuarios"].post("/auth/redefinir-senha", json=dados).status_code == 204
    assert arquitetura["usuarios"].post("/auth/login", json={"email": "ana@x.com", "senha": "NovaSenha456"}).status_code == 200
    assert arquitetura["usuarios"].post("/auth/login", json={"email": "ana@x.com", "senha": "Senha123"}).status_code == 401


def test_codigo_de_recuperacao_invalido_e_rejeitado(arquitetura, monkeypatch):
    monkeypatch.setattr(usuarios, "enviar_codigo_recuperacao", lambda *_: None)
    usuarios.recuperacoes.clear()
    usuarios.ultimo_envio_recuperacao.clear()
    assert arquitetura["usuarios"].post("/auth/recuperar-senha", json={"email": "ana@x.com"}).status_code == 202
    resposta = arquitetura["usuarios"].post("/auth/redefinir-senha", json={
        "email": "ana@x.com", "codigo": "000000", "nova_senha": "NovaSenha456",
    })
    assert resposta.status_code == 400


def test_inventario_preserva_permissoes(arquitetura, tokens):
    payload = {"patrimonio": "PAT-TESTE", "tipo": "computador", "descricao": "Desktop", "setor": "TI"}
    assert arquitetura["inventario"].post("/ativos", json=payload, headers=tokens["ana"]).status_code == 403
    criado = arquitetura["inventario"].post("/ativos", json=payload, headers=tokens["carla"])
    assert criado.status_code == 201
    assert arquitetura["inventario"].get("/ativos", headers=tokens["ana"]).json()[0]["patrimonio"] == "PAT-TESTE"


def test_fluxo_de_chamado_e_notificacoes(arquitetura, tokens, monkeypatch):
    chamadas_http = []

    def get_json(base, path, authorization):
        chamadas_http.append((base, path, authorization))
        if path == "/ativos/7":
            return {"id": 7, "tipo": "computador"}
        if path == "/usuarios/3":
            return {"id": 3, "perfil": "tecnico"}
        raise AssertionError(path)

    monkeypatch.setattr(chamados, "get_json", get_json)
    criado = arquitetura["chamados"].post("/chamados", json={
        "titulo": "Computador sem imagem", "descricao": "O monitor permanece apagado.",
        "prioridade": "critica", "ativo_id": 7,
    }, headers=tokens["ana"])
    assert criado.status_code == 201
    ticket = criado.json()
    assert ticket["solicitante_id"] == 2 and ticket["ativo_id"] == 7
    assert (arquitetura["chamados"].patch(f"/chamados/{ticket['id']}/atribuir", json={"tecnico_id": 3},
                                          headers=tokens["carla"])).json()["status"] == "em_atendimento"
    assert arquitetura["chamados"].patch(f"/chamados/{ticket['id']}/status", json={"status": "resolvido"},
                                        headers=tokens["carla"]).status_code == 200
    comentario = arquitetura["chamados"].post(f"/chamados/{ticket['id']}/comentarios", json={"texto": "Resolvido."},
                                               headers=tokens["ana"])
    assert comentario.status_code == 201 and comentario.json()["autor_id"] == 2
    fechado = arquitetura["chamados"].patch(f"/chamados/{ticket['id']}/status", json={"status": "fechado"},
                                            headers=tokens["ana"])
    assert fechado.json()["status"] == "fechado"
    assert [n[0] for n in chamadas_http] == [chamados.INVENTARIO_URL, chamados.USUARIOS_URL]
    assert all(n[2] in (tokens["ana"]["Authorization"], tokens["carla"]["Authorization"]) for n in chamadas_http)
    avisos = arquitetura["chamados"].get("/notificacoes", headers=tokens["ana"]).json()
    assert [a["tipo"] for a in avisos] == ["ChamadoAberto", "ChamadoResolvido"]


def test_chamados_responde_503_quando_inventario_indisponivel(arquitetura, tokens, monkeypatch):
    def indisponivel(*args, **kwargs):
        raise HTTPException(503, "Um serviço necessário está indisponível. Tente novamente.")

    monkeypatch.setattr(chamados, "get_json", indisponivel)
    resposta = arquitetura["chamados"].post("/chamados", json={
        "titulo": "Falha de equipamento", "descricao": "Não inicia.", "prioridade": "alta", "ativo_id": 999,
    }, headers=tokens["ana"])
    assert resposta.status_code == 503
    assert "indisponível" in resposta.json()["detail"]


def test_banco_de_chamados_nao_tem_fk_para_outros_servicos():
    fks = inspect(Chamado).local_table.foreign_keys
    assert not fks
