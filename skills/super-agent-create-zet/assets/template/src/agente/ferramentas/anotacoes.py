"""Exemplo de leitura e escrita. Cada usuário só enxerga o próprio arquivo."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from agente.config import id_estavel
from agente.ferramentas.contexto import Contexto
from agente.ferramentas.registro import ferramenta


def _arquivo(ctx: Contexto):
    # O usuário vem do contexto, nunca de um argumento escolhido pelo modelo.
    return ctx.pasta_dados / "anotacoes" / f"{id_estavel(ctx.usuario)}.jsonl"


@ferramenta("listar_anotacoes", "Lista as anotações do usuário atual.", risco="leitura")
def listar_anotacoes(ctx: Contexto) -> list[dict]:
    arquivo = _arquivo(ctx)
    if not arquivo.is_file():
        return []
    linhas = arquivo.read_text(encoding="utf-8").splitlines()
    return [json.loads(linha) for linha in linhas if linha][-50:]


@ferramenta(
    "criar_anotacao",
    "Cria uma anotação para o usuário atual. Exige aprovação da pessoa.",
    risco="escrita",
    parametros={
        "titulo": {"type": "string", "description": "Título curto", "minLength": 1, "maxLength": 100},
        "texto": {"type": "string", "description": "Conteúdo da anotação", "minLength": 1, "maxLength": 4000},
    },
)
def criar_anotacao(ctx: Contexto, titulo: str, texto: str) -> dict:
    arquivo = _arquivo(ctx)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    nota = {"titulo": titulo, "texto": texto, "criada_em": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with arquivo.open("a", encoding="utf-8") as saida:
        saida.write(json.dumps(nota, ensure_ascii=False) + "\n")
    return {"criada": True, "titulo": titulo}
