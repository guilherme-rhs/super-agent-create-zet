"""Mascara dados pessoais e segredos antes de gravar rastros.

Cobre formatos conhecidos. Nome e endereço em texto livre NÃO são reconhecidos.
Para dado sensível, use telemetria.gravar_conteudo: false.
"""

from __future__ import annotations

import re

SEGREDOS = [
    re.compile(r"\b(?:sk|pk|rk)[-_][A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"),
]
_ATRIBUICAO = re.compile(r"(?i)\b(senha|password|token|api[_-]?key|secret)(\s*(?:[:=]|é|is)\s*)(\S+)")
_EMAIL = re.compile(r"(?<![\w.%+-])[\w.%+-]+@[\w-]+(?:\.[\w-]+)+")
# E-mail disfarçado: "ana [at] exemplo.com", "ana (arroba) exemplo (ponto) com".
_AT, _DOT = r"\s?[\[(]\s?(?:at|arroba)\s?[\])]\s?", r"\s?[\[(]\s?(?:dot|ponto)\s?[\])]\s?"
_ARROBA, _PONTO = re.compile(_AT, re.I), re.compile(_DOT, re.I)
_EMAIL_DISFARCADO = re.compile(rf"(?<![\w.%+-])[\w.%+-]+{_AT}(?:[\w-]+(?:\.|{_DOT}))+[a-z]{{2,}}\b", re.I)
_CNPJ = re.compile(r"(?<!\d)\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}(?!\d)")
_CPF = re.compile(r"(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)")
# Com espaço ou hífen parece número de pedido, então só vale se os dígitos verificadores baterem.
_CPF_SOLTO = re.compile(r"(?<!\d)\d{3}[ .-]{0,3}\d{3}[ .-]{0,3}\d{3}[ .-]{0,3}\d{2}(?!\d)")
_RG = re.compile(r"(?<![\w.])\d{1,2}\.\d{3}\.\d{3}-[\dXx](?!\w)")
_CARTAO = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,}")
_TELEFONE = re.compile(
    r"(?<![\d.])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,3}\)|\d{2,3})[\s.-]?\d{4,5}[\s.-]?\d{4}(?!\d)"
    r"|(?<![\d.])\+\d{1,3}(?:[\s.-]?\d{2,4}){3,4}(?!\d)"
)


def _luhn(texto: str) -> bool:
    digitos = [int(c) for c in texto if c.isdigit()][::-1]
    soma = sum(digitos[0::2]) + sum(sum(divmod(2 * d, 10)) for d in digitos[1::2])
    return soma % 10 == 0


def _tem_cartao(sequencia: str) -> bool:
    """Procura também dentro da sequência: o cartão pode estar colado em outro número."""
    digitos = "".join(c for c in sequencia if c.isdigit())
    return any(
        _luhn(digitos[i : i + tamanho])
        for tamanho in range(13, 20)
        for i in range(len(digitos) - tamanho + 1)
    )


def _cpf_valido(texto: str) -> bool:
    d = [int(c) for c in texto if c.isdigit()]
    return all(sum(d[i] * (n + 1 - i) for i in range(n)) * 10 % 11 % 10 == d[n] for n in (9, 10))


def tem_segredo(texto: str) -> bool:
    return any(padrao.search(texto) for padrao in SEGREDOS)


def _chave(dado: str) -> str:
    """Compara dados iguais escritos de formas diferentes: só os números, ou o e-mail em minúsculas."""
    dado = _PONTO.sub(".", _ARROBA.sub("@", dado))
    return dado.lower() if "@" in dado else "".join(c for c in dado if c.isdigit())


def _trocar(texto: str, guardar=None) -> str:
    def troca(marca, vale=lambda dado: True):
        def _um(m):
            dado = m.group()
            if not vale(dado) or (guardar and guardar(_chave(dado))):
                return dado
            return marca
        return _um

    texto = _EMAIL.sub(troca("[EMAIL]"), texto)
    texto = _EMAIL_DISFARCADO.sub(troca("[EMAIL]"), texto)
    texto = _CARTAO.sub(troca("[CARTAO]", _tem_cartao), texto)
    texto = _CNPJ.sub(troca("[CNPJ]"), texto)
    texto = _CPF.sub(troca("[CPF]"), texto)
    texto = _CPF_SOLTO.sub(troca("[CPF]", _cpf_valido), texto)
    texto = _RG.sub(troca("[RG]"), texto)
    return _TELEFONE.sub(troca("[TELEFONE]"), texto)


def mascarar_pessoais(texto: str, conhecidos: str = "") -> str:
    """Mascara dado pessoal, menos o que já aparece em `conhecidos` (ex.: o que a pessoa escreveu)."""
    vistos: set[str] = set()
    if conhecidos:
        _trocar(conhecidos, lambda chave: bool(vistos.add(chave)))
    return _trocar(texto, vistos.__contains__)


def mascarar(texto: str) -> str:
    """Mascara segredos e todo dado pessoal. É o que protege os rastros."""
    for padrao in SEGREDOS:
        texto = padrao.sub("[SEGREDO]", texto)
    return _trocar(_ATRIBUICAO.sub(r"\1\2[SEGREDO]", texto))
