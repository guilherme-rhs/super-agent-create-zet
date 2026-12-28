"""O argparse do Python só fala inglês. Aqui os erros de digitação saem em português."""

from __future__ import annotations

import argparse
import re

_TRADUCOES = (
    (r"the following arguments are required: (.+)", r"falta informar: \1"),
    (r"unrecognized arguments: (.+)", r"não conheço: \1"),
    (r"argument (.+?): invalid choice: (.+?) \((?:choose from )(.+)\)", r"\1: \2 não é aceito. Use: \3"),
    (r"argument (.+?): invalid int value: (.+)", r"\1 precisa ser um número inteiro, e não \2"),
    (r"argument (.+?): expected (?:one|at least one) argument", r"\1 precisa de um valor"),
    (r"ambiguous option: (.+?) could match (.+)", r"\1 é ambíguo. Escreva inteiro: \2"),
)


def traduzir(mensagem: str) -> str:
    for ingles, portugues in _TRADUCOES:
        if re.fullmatch(ingles, mensagem, re.S):
            return re.sub(ingles, portugues, mensagem, flags=re.S)
    return mensagem


class Argumentos(argparse.ArgumentParser):
    def error(self, message: str):
        self.exit(2, f"Erro: {traduzir(message)}\nVeja as opções com: {self.prog} --help\n")
