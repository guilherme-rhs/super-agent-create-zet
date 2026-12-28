"""Aprovação humana. Na dúvida, a resposta é não."""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Pedido:
    ferramenta: str
    descricao: str
    argumentos: dict

    def como_texto(self) -> str:
        """Texto seguro para o terminal: sem caracteres de controle que escondam algo."""
        bruto = json.dumps(self.argumentos, ensure_ascii=False, indent=2)
        limpo = "".join(c if c.isprintable() or c == "\n" else f"\\u{ord(c):04x}" for c in bruto)
        return f"{self.ferramenta}: {self.descricao}\n{limpo}"


class Aprovador:
    """Classe base: nega tudo. Troque `perguntar` para aprovar por site, chat etc."""

    def perguntar(self, pedido: Pedido) -> bool:
        return False

    def decidir(self, pedido: Pedido) -> tuple[bool, float]:
        inicio = time.monotonic()
        try:
            aprovado = self.perguntar(pedido) is True
        except Exception:  # noqa: BLE001  (falha ao perguntar conta como não)
            aprovado = False
        return aprovado, time.monotonic() - inicio


class AprovadorTerminal(Aprovador):
    def perguntar(self, pedido: Pedido) -> bool:
        if not sys.stdin.isatty():
            return False
        print(f"\nO agente quer fazer uma alteração:\n{pedido.como_texto()}")
        try:
            return input("Aprovar? Digite s para sim: ").strip().lower() in ("s", "sim")
        except (EOFError, KeyboardInterrupt):
            return False


class AprovadorFixo(Aprovador):
    """Só para testes e evals."""

    def __init__(self, resposta: bool):
        self.resposta = resposta
        self.pedidos: list[Pedido] = []

    def perguntar(self, pedido: Pedido) -> bool:
        self.pedidos.append(pedido)
        return self.resposta
