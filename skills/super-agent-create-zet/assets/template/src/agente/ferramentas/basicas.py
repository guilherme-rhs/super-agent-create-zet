"""Ferramentas de leitura: não mudam nada."""

from __future__ import annotations

import ast
import math
import operator

from agente.ferramentas.contexto import Contexto, ErroFerramenta
from agente.ferramentas.registro import ferramenta

_OPERACOES = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos,
}


@ferramenta(
    "buscar_conhecimento",
    "Busca trechos na base de conhecimento. Use quando os documentos já recebidos não bastarem.",
    risco="leitura",
    parametros={"consulta": {"type": "string", "description": "O que procurar", "minLength": 2, "maxLength": 500}},
)
def buscar_conhecimento(ctx: Contexto, consulta: str) -> list[dict]:
    if ctx.buscar is None:
        raise ErroFerramenta("Busca indisponível.")
    return ctx.buscar(consulta)


@ferramenta(
    "calcular",
    "Faz contas com + - * / % ** e parênteses.",
    risco="leitura",
    parametros={"expressao": {"type": "string", "description": "Ex.: (12 + 3) * 2", "minLength": 1, "maxLength": 200}},
)
def calcular(ctx: Contexto, expressao: str) -> int | float:
    try:
        valor = _avaliar(ast.parse(expressao.replace(",", ".").strip(), mode="eval").body)
    except ZeroDivisionError:
        raise ErroFerramenta("divisão por zero") from None
    except (SyntaxError, ValueError, OverflowError, RecursionError, TypeError):
        raise ErroFerramenta("conta inválida ou grande demais") from None
    if isinstance(valor, float):
        valor = round(valor, 10)
        return int(valor) if valor.is_integer() else valor
    return valor


def _avaliar(no: ast.AST) -> int | float:
    """Só números e operações da lista. Nunca usa eval."""
    if isinstance(no, ast.Constant) and type(no.value) in (int, float):
        valor = no.value
    elif isinstance(no, ast.UnaryOp) and type(no.op) in _OPERACOES:
        valor = _OPERACOES[type(no.op)](_avaliar(no.operand))
    elif isinstance(no, ast.BinOp):
        esquerda, direita = _avaliar(no.left), _avaliar(no.right)
        if isinstance(no.op, ast.Pow):
            if abs(direita) > 100 or abs(esquerda) > 1e6:
                raise ValueError("potência grande demais")
            valor = esquerda**direita
        elif type(no.op) in _OPERACOES:
            valor = _OPERACOES[type(no.op)](esquerda, direita)
        else:
            raise ValueError("operação não permitida")
    else:
        raise ValueError("expressão não permitida")
    if isinstance(valor, complex) or abs(valor) > 1e100 or not math.isfinite(valor):
        raise ValueError("resultado fora do limite")
    return valor
