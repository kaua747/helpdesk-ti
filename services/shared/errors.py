from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError



class NaoEncontrado(Exception):
    pass


class RegraDeNegocio(Exception):
    pass


class SemPermissao(Exception):
    pass


def registrar_erros(app: FastAPI) -> None:
    @app.exception_handler(NaoEncontrado)
    def nao_encontrado(request: Request, erro: NaoEncontrado):
        return JSONResponse(status_code=404, content={"detail": str(erro)})

    @app.exception_handler(RegraDeNegocio)
    def regra(request: Request, erro: RegraDeNegocio):
        return JSONResponse(status_code=422, content={"detail": str(erro)})

    @app.exception_handler(SemPermissao)
    def sem_permissao(request: Request, erro: SemPermissao):
        return JSONResponse(status_code=403, content={"detail": str(erro)})

    @app.exception_handler(IntegrityError)
    def conflito(request: Request, erro: IntegrityError):
        return JSONResponse(status_code=409, content={"detail": "O registro conflita com outro já existente."})
