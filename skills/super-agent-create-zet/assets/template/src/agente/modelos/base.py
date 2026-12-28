"""Formato único de conversa. Cada provedor traduz daqui para a sua API.

Mensagens:
  {"papel": "usuario", "texto": str}
  {"papel": "assistente", "texto": str, "chamadas": [Chamada], "bruto": list | None}
  {"papel": "ferramenta", "id": str, "nome": str, "conteudo": str, "erro": bool}
"bruto" guarda os blocos originais do provedor (raciocínio, por exemplo), que
precisam voltar intactos na chamada seguinte do mesmo turno.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Protocol


class ErroModelo(Exception):
    """O modelo falhou. Pode ser passageiro, como uma queda de rede."""


class ErroConfigModelo(ErroModelo):
    """Falta pacote, chave ou acesso. Tentar de novo não resolve: a pessoa precisa corrigir."""


def exigir_chave(variavel: str) -> str:
    """Só vale a chave da variável. Um login que o SDK ache no computador nunca é usado sem a pessoa saber."""
    chave = os.environ.get(variavel, "").strip()
    if not chave:
        raise ErroConfigModelo(f"Falta a chave do modelo. Escreva {variavel}=sua-chave no arquivo .env do projeto.")
    return chave


def erro_da_api(empresa: str, variavel: str, modelo: str, erro: Exception) -> ErroModelo:
    """Traduz o erro do SDK sem copiar o texto do provedor."""
    codigo = getattr(erro, "status_code", None)
    if codigo == 401:
        return ErroConfigModelo(f"{empresa} recusou a chave. Confira {variavel}.")
    if codigo == 402 or getattr(erro, "code", None) == "insufficient_quota":
        return ErroConfigModelo(f"A conta da {empresa} está sem crédito.")
    if codigo == 403:
        return ErroConfigModelo(f"A chave em {variavel} não tem permissão para usar {modelo}.")
    if codigo == 404:
        return ErroConfigModelo(f"{empresa} não achou o modelo {modelo}. Confira modelo.nomes em config/agente.yaml.")
    return ErroModelo(f"Falha na API da {empresa}: {type(erro).__name__}")


@dataclass
class Chamada:
    id: str
    nome: str
    argumentos: dict | None  # None: o modelo mandou um JSON inválido


@dataclass
class Uso:
    entrada: int = 0  # sem contar o que veio do cache
    saida: int = 0
    cache_leitura: int = 0
    cache_escrita: int = 0

    def custo(self, preco: dict) -> float:
        entrada = preco["entrada"]
        return (
            self.entrada * entrada
            + self.saida * preco["saida"]
            + self.cache_leitura * preco.get("cache_leitura", entrada)
            + self.cache_escrita * preco.get("cache_escrita", entrada)
        ) / 1_000_000


@dataclass
class Resposta:
    texto: str
    chamadas: list[Chamada] = field(default_factory=list)
    uso: Uso = field(default_factory=Uso)
    parada: str = "fim"  # fim | ferramenta | corte | recusa
    bruto: list | None = None


class Modelo(Protocol):
    provedor: str
    nome: str

    def responder(
        self, prompt: str, mensagens: list[dict], ferramentas: list[dict], max_tokens: int, timeout: float
    ) -> Resposta: ...
