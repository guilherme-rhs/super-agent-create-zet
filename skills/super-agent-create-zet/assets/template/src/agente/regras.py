"""Lê e aplica config/regras.yaml.

O CATALOGO diz o que cada regra aceita. A configuração liga, desliga e ajusta,
mas não inventa regra nem desliga as fixas. Se uma checagem der erro, bloqueia.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import yaml

from agente.config import ErroConfig, ler_yaml, validar

ARQUIVO = Path("config") / "regras.yaml"
_TEXTO = {"type": "string", "minLength": 1}
_LISTA = {"type": "array", "items": _TEXTO, "uniqueItems": True}
_INTEIRO = {"type": "integer", "minimum": 1}


def _objeto(campos: dict, opcionais: tuple = ()) -> dict:
    return {
        "type": "object", "properties": campos, "additionalProperties": False,
        "required": [c for c in campos if c not in opcionais],
    }


@dataclass(frozen=True)
class Tipo:
    onde: str
    acoes: tuple[str, ...]
    fixa: bool = False
    opcoes: dict = field(default_factory=dict)


CATALOGO = {
    "entrada-ritmo": Tipo("entrada", ("bloquear",), opcoes={"max_por_minuto": _INTEIRO}),
    "entrada-tamanho": Tipo("entrada", ("bloquear",), fixa=True),
    "entrada-injecao": Tipo("entrada", ("bloquear", "avisar")),
    "entrada-assuntos": Tipo("entrada", ("bloquear", "avisar"), opcoes={"termos": _LISTA}),
    "entrada-dado-pessoal": Tipo("entrada", ("avisar", "mascarar", "bloquear")),
    "contexto-ordem-embutida": Tipo("contexto", ("avisar", "bloquear")),
    "ferramenta-proibida": Tipo("ferramenta", ("bloquear",), fixa=True),
    "ferramenta-perfil": Tipo("ferramenta", ("bloquear",), opcoes={
        "perfil_padrao": _TEXTO,
        "perfis": {"type": "object", "minProperties": 1, "additionalProperties": {"anyOf": [{"const": "todas"}, _LISTA]}},
        "usuarios": {"type": "object", "additionalProperties": _TEXTO},
    }),
    "ferramenta-limite-escritas": Tipo("ferramenta", ("bloquear",), opcoes={"max_por_conversa": _INTEIRO}),
    "ferramenta-escrita-aprovacao": Tipo("ferramenta", ("pedir_aprovacao",)),
    "ferramenta-critica-aprovacao": Tipo("ferramenta", ("pedir_aprovacao",), fixa=True),
    "ferramenta-caminho": Tipo("ferramenta", ("bloquear",), fixa=True, opcoes={"pastas": _LISTA}),
    "ferramenta-rede": Tipo("ferramenta", ("bloquear",), fixa=True, opcoes={
        # A última parte começa com letra, então endereço IP não entra.
        "dominios": {"type": "array", "items": {"type": "string", "pattern": r"^([a-z0-9-]+\.)+[a-z][a-z0-9-]+$"}},
    }),
    "saida-vazia": Tipo("saida", ("bloquear",), fixa=True),
    "saida-segredo": Tipo("saida", ("bloquear",), fixa=True),
    "saida-prompt": Tipo("saida", ("bloquear", "avisar")),
    "saida-dado-pessoal": Tipo("saida", ("mascarar", "bloquear", "avisar"), opcoes={"permitidos": _LISTA}),
    "saida-fonte": Tipo("saida", ("avisar", "bloquear")),
}
_EMERGENCIA = _objeto({"bloquear_acoes": {"type": "boolean"}, "desligar_agente": {"type": "boolean"}})
_ESQUEMA = _objeto({
    "emergencia": _EMERGENCIA,
    "resposta_bloqueio": _TEXTO,
    "regras": {
        "type": "array",
        "items": _objeto({
            "id": _TEXTO, "descricao": _TEXTO,
            "onde": {"enum": ["entrada", "contexto", "ferramenta", "saida"]},
            "acao": {"enum": ["bloquear", "pedir_aprovacao", "mascarar", "avisar"]},
            "ativa": {"type": "boolean"}, "opcoes": {"type": "object"},
        }, opcionais=("opcoes",)),
    },
})


@dataclass(frozen=True)
class Evento:
    """Uma regra que agiu. Nunca leva o texto da conversa."""

    regra: str
    etapa: str
    acao: str
    falha: bool = False  # a checagem deu erro, então bloqueou

    @property
    def bloqueou(self) -> bool:
        return self.acao == "bloquear"

    def como_dict(self) -> dict:
        dados = {"regra": self.regra, "etapa": self.etapa, "acao": self.acao}
        return {**dados, "falha": True} if self.falha else dados


class Regras:
    def __init__(self, dados: dict, arquivo: Path | None = None):
        validar(dados, _ESQUEMA, ARQUIVO.as_posix())
        self._arquivo = arquivo
        self._emergencia = dados["emergencia"]
        self.resposta_bloqueio = dados["resposta_bloqueio"]
        self.itens: dict[str, dict] = {}
        for regra in dados["regras"]:
            self._conferir_regra(regra)
            self.itens[regra["id"]] = regra
        faltando = sorted(set(CATALOGO) - set(self.itens))
        if faltando:
            raise ErroConfig(
                f"{ARQUIVO.as_posix()}: falta a regra {', '.join(faltando)}. Para desligar, use ativa: false."
            )
        self._conferir_perfis()

    def _conferir_regra(self, regra: dict) -> None:
        nome, tipo = regra["id"], CATALOGO.get(regra["id"])
        origem = f"{ARQUIVO.as_posix()}, regra {nome}"
        if tipo is None:
            raise ErroConfig(f"{origem}: id desconhecido. Os aceitos são: {', '.join(CATALOGO)}")
        if nome in self.itens:
            raise ErroConfig(f"{origem}: aparece duas vezes.")
        if regra["onde"] != tipo.onde:
            raise ErroConfig(f"{origem}: onde precisa ser {tipo.onde}.")
        if regra["acao"] not in tipo.acoes:
            raise ErroConfig(f"{origem}: acao precisa ser {' ou '.join(tipo.acoes)}.")
        if tipo.fixa and not regra["ativa"]:
            raise ErroConfig(f"{origem}: é uma proteção fixa e não pode ser desligada.")
        validar(regra.get("opcoes", {}), _objeto(tipo.opcoes), f"{origem}, opcoes")
        for pasta in regra.get("opcoes", {}).get("pastas", []):
            partes = PurePosixPath(pasta).parts
            if not partes or "\\" in pasta or ":" in pasta or any(p.startswith((".", "/")) for p in partes):
                raise ErroConfig(f"{origem}: pasta inválida {pasta!r}. Use um nome dentro do projeto, ex.: arquivos.")

    def _conferir_perfis(self) -> None:
        opcoes = self.opcoes("ferramenta-perfil")
        for perfil in (opcoes["perfil_padrao"], *opcoes["usuarios"].values()):
            if perfil not in opcoes["perfis"]:
                raise ErroConfig(f"{ARQUIVO.as_posix()}, regra ferramenta-perfil: o perfil {perfil} não existe em perfis.")

    def ativa(self, nome: str) -> bool:
        return CATALOGO[nome].fixa or self.itens[nome]["ativa"]

    def opcoes(self, nome: str) -> dict:
        return self.itens[nome].get("opcoes", {})

    def evento(self, nome: str) -> Evento:
        return Evento(nome, CATALOGO[nome].onde, self.itens[nome]["acao"])

    def conferir(self, nome: str, violou: Callable[[], bool]) -> Evento | None:
        """Roda a checagem se a regra estiver ligada. Erro na checagem conta como bloqueio."""
        try:
            return self.evento(nome) if self.ativa(nome) and violou() else None
        except Exception:  # noqa: BLE001  (falha fechada: nunca libera por causa de um erro)
            return Evento(nome, CATALOGO[nome].onde, "bloquear", falha=True)

    def emergencia(self, chave: str) -> Evento | None:
        """Relê o arquivo, para a chave valer sem reiniciar. Arquivo ilegível conta como ligada."""
        onde = "ferramenta" if chave == "bloquear_acoes" else "entrada"
        falha = False
        try:
            estado = self._emergencia
            if self._arquivo:
                estado = yaml.safe_load(self._arquivo.read_text(encoding="utf-8"))["emergencia"]
                validar(estado, _EMERGENCIA, "emergencia")
            ligada = estado[chave]
        except Exception:  # noqa: BLE001
            ligada = falha = True
        return Evento(f"emergencia-{chave.replace('_', '-')}", onde, "bloquear", falha) if ligada else None

    def pode_usar(self, ferramenta: str, usuario: str, perfil: str | None = None) -> bool:
        opcoes = self.opcoes("ferramenta-perfil")
        permitidas = opcoes["perfis"][perfil or opcoes["usuarios"].get(usuario, opcoes["perfil_padrao"])]
        return permitidas == "todas" or ferramenta in permitidas


def carregar_regras(raiz: Path) -> Regras:
    arquivo = raiz / ARQUIVO
    try:
        dados = ler_yaml(arquivo, ARQUIVO.as_posix())
    except FileNotFoundError:
        raise ErroConfig(f"Não achei {ARQUIVO.as_posix()}. Sem as regras, o agente não inicia.") from None
    return Regras(dados, arquivo)
