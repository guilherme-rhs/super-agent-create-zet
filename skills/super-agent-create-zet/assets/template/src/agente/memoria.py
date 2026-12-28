"""Histórico em arquivo, separado por usuário e por sessão.

O texto fica em claro no seu computador, em .dados/sessoes (fora do git).
Guarda só pergunta e resposta: documentos e resultados de ferramentas não ficam.
Dois processos na mesma sessão ao mesmo tempo: vale a última gravação.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from agente.config import id_estavel


def gravar_json(arquivo: Path, dados) -> None:
    """Grava ao lado e troca de uma vez, para nunca deixar um arquivo pela metade."""
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    descritor, temporario = tempfile.mkstemp(dir=arquivo.parent, suffix=".tmp")
    with os.fdopen(descritor, "w", encoding="utf-8") as saida:
        json.dump(dados, saida, ensure_ascii=False)
    os.replace(temporario, arquivo)


class Memoria:
    def __init__(self, pasta_dados: Path, max_mensagens: int):
        self.pasta = pasta_dados / "sessoes"
        self.max = max(2, max_mensagens - max_mensagens % 2)  # sempre pares pergunta/resposta

    def _arquivo(self, usuario: str, sessao: str) -> Path:
        # Os ids viram hash: não vazam no nome do arquivo e não escapam da pasta.
        return self.pasta / id_estavel(usuario) / f"{id_estavel(sessao)}.json"

    def ler(self, usuario: str, sessao: str) -> list[dict]:
        arquivo = self._arquivo(usuario, sessao)
        if not arquivo.is_file():
            return []
        return json.loads(arquivo.read_text(encoding="utf-8"))[-self.max:]

    def acrescentar(self, usuario: str, sessao: str, pergunta: str, resposta: str) -> None:
        historico = self.ler(usuario, sessao)
        historico += [{"papel": "usuario", "texto": pergunta}, {"papel": "assistente", "texto": resposta}]
        gravar_json(self._arquivo(usuario, sessao), historico[-self.max:])
