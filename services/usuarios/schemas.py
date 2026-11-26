import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Perfil = Literal["solicitante", "tecnico", "admin"]


class UsuarioCriar(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    nome: str = Field(min_length=2, max_length=120)
    email: EmailStr
    perfil: Perfil
    senha: str = Field(min_length=8, max_length=128)

    @field_validator("senha")
    @classmethod
    def senha_forte(cls, senha: str) -> str:
        if not (re.search(r"[A-Za-z]", senha) and re.search(r"\d", senha)):
            raise ValueError("A senha precisa ter letras e números.")
        return senha


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    senha: str = Field(min_length=1, max_length=128)


class SenhaAlterar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    senha_atual: str = Field(min_length=1, max_length=128)
    nova_senha: str = Field(min_length=8, max_length=128)

    @field_validator("nova_senha")
    @classmethod
    def senha_forte(cls, senha: str) -> str:
        if not (re.search(r"[A-Za-z]", senha) and re.search(r"\d", senha)):
            raise ValueError("A nova senha precisa ter letras e números.")
        return senha


class RecuperacaoSolicitar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr


class RecuperacaoConcluir(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    codigo: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    nova_senha: str = Field(min_length=8, max_length=128)

    @field_validator("nova_senha")
    @classmethod
    def senha_recuperada_forte(cls, senha: str) -> str:
        if not (re.search(r"[A-Za-z]", senha) and re.search(r"\d", senha)):
            raise ValueError("A nova senha precisa ter letras e números.")
        return senha


class UsuarioSaida(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nome: str
    email: str
    perfil: Perfil


class UsuarioPublico(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nome: str
    perfil: Perfil


class TokenSaida(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expira_em: datetime
    usuario: UsuarioSaida
