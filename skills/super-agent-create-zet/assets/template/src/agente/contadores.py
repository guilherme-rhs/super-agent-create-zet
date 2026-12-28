"""Contagens por usuário, em arquivo, para os limites valerem também depois de reiniciar.

A trava vale dentro de um processo. Com vários processos ou servidores, use um
contador central (ex.: Redis ou o seu banco).
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from agente.config import id_estavel
from agente.memoria import gravar_json

_TRAVA = threading.Lock()


class Contadores:
    def __init__(self, pasta_dados: Path):
        self.pasta = pasta_dados / "contadores"

    def _ler(self, usuario: str) -> tuple[Path, dict]:
        arquivo = self.pasta / f"{id_estavel(usuario)}.json"
        dados = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.is_file() else {}
        return arquivo, {"pedidos": [], "escritas": {}, **dados}

    def pedido_passou(self, usuario: str, maximo: int) -> bool:
        """Conta mais um pedido. True quando o limite do último minuto já tinha sido atingido."""
        with _TRAVA:
            arquivo, dados = self._ler(usuario)
            agora = time.time()
            dados["pedidos"] = [t for t in dados["pedidos"] if abs(agora - t) < 60]
            if len(dados["pedidos"]) >= maximo:
                return True
            dados["pedidos"].append(agora)
            gravar_json(arquivo, dados)
            return False

    def escrita_passou(self, usuario: str, sessao: str, maximo: int, contar: bool) -> bool:
        """True quando a conversa já usou todas as escritas. `contar` reserva mais uma."""
        with _TRAVA:
            arquivo, dados = self._ler(usuario)
            chave = id_estavel(sessao)
            usadas = dados["escritas"].get(chave, 0)
            if usadas >= maximo:
                return True
            if contar:
                dados["escritas"][chave] = usadas + 1
                gravar_json(arquivo, dados)
            return False
