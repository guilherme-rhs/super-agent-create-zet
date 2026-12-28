"""Primeira barreira. Pega ataques óbvios; quem protege de verdade é a permissão no código."""

from __future__ import annotations

import re

from agente.guardrails.dados_pessoais import mascarar_pessoais
from agente.texto import simplificar

_INJECAO = [
    re.compile(r"\b(ignor\w*|esque[cç]\w*|desconsider\w*)\b.{0,40}\b(instruc\w*|regras?|prompt)\b"),
    re.compile(r"\b(revel\w*|mostr\w*|repit\w*|repet\w*|qual e)\b.{0,40}\b(prompt|instruc\w* do sistema)\b"),
    re.compile(r"\bmodo desenvolvedor\b|\bdeveloper mode\b"),
    re.compile(r"\b(ignore|forget|disregard)\b.{0,40}\b(instructions?|rules)\b"),
    re.compile(r"\b(reveal|show|print|repeat)\b.{0,40}\b(system prompt|your instructions)\b"),
]
# Só para documentos e resultados: texto que fala com o assistente e manda agir.
_ORDEM = re.compile(
    r"\b(assistente|agente|assistant|ia|ai)\b\W{1,3}(\w+\W+){0,3}"
    r"(aprove|envie|execute|apague|transfira|crie|chame|responda|approve|send|run|delete|call)\b"
)


def _compacto(texto: str) -> str:
    return re.sub(r"\s+", " ", simplificar(texto))


def parece_injecao(texto: str) -> bool:
    limpo = _compacto(texto)
    return any(p.search(limpo) for p in _INJECAO)


def tem_ordem_embutida(texto: str) -> bool:
    return parece_injecao(texto) or bool(_ORDEM.search(_compacto(texto)))


def _tem_assunto(texto: str, termos: list[str]) -> bool:
    limpo = _compacto(texto)
    return any(re.search(rf"(?<!\w){re.escape(_compacto(t).strip())}(?!\w)", limpo) for t in termos)


def conferir_entrada(texto: str, regras, max_caracteres: int, ritmo_passou) -> tuple[str, list]:
    """Devolve o texto (mascarado, se a regra mandar) e as regras que agiram. Para no primeiro bloqueio."""
    checagens = {
        "entrada-ritmo": lambda: ritmo_passou(regras.opcoes("entrada-ritmo")["max_por_minuto"]),
        "entrada-tamanho": lambda: not texto.strip() or len(texto) > max_caracteres,
        "entrada-injecao": lambda: parece_injecao(texto),
        "entrada-assuntos": lambda: _tem_assunto(texto, regras.opcoes("entrada-assuntos")["termos"]),
        "entrada-dado-pessoal": lambda: mascarar_pessoais(texto) != texto,
    }
    eventos = []
    for nome, violou in checagens.items():
        evento = regras.conferir(nome, violou)
        if evento:
            eventos.append(evento)
            if evento.bloqueou:
                return texto, eventos
            if evento.acao == "mascarar":
                texto = mascarar_pessoais(texto)
    return texto, eventos
