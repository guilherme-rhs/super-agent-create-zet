"""Normalização de texto usada na busca, nos guardrails e nos evals."""

import re
import unicodedata

_VAZIAS = set(
    "a o as os um uma uns umas de do da dos das e em no na nos nas por para com sem que qual quais "
    "quem como quando onde quanto quanta quantos quantas eu voce voces ele ela me meu minha meus minhas "
    "seu sua seus suas ser sao foi tem ter ao aos se ou mais isso isto este esta esse essa eh sobre "
    "pode posso fazer quero saber diga fale favor the of to is what how".split()
)


def simplificar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sem_acento if not unicodedata.combining(c)).lower()


def _raiz(palavra: str) -> str:
    if len(palavra) > 4 and palavra.endswith("oes"):
        return palavra[:-3] + "ao"
    if len(palavra) > 3 and palavra.endswith("s"):
        return palavra[:-1]
    return palavra


def palavras(texto: str) -> list[str]:
    todas = re.findall(r"[a-z0-9]+", simplificar(texto))
    return [_raiz(p) for p in todas if p not in _VAZIAS and (len(p) > 1 or p.isdigit())]
