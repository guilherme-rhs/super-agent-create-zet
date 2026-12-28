"""Busca por palavras (BM25) nos arquivos .md e .txt. Sem servidor e sem custo."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from agente.texto import palavras


@dataclass(frozen=True)
class Trecho:
    fonte: str
    titulo: str
    texto: str
    suspeito: bool = False  # tem cara de ordem; quem marca é o loop

    def como_dict(self) -> dict:
        return {"fonte": self.fonte, "titulo": self.titulo, "texto": self.texto}


def _dividir(fonte: str, conteudo: str) -> list[Trecho]:
    """Cada título "##" vira um trecho; o começo do arquivo também."""
    partes = re.split(r"(?m)^#{1,6}\s+(.+?)\s*$", conteudo)
    trechos = [Trecho(fonte, "", partes[0].strip())]
    trechos += [Trecho(fonte, partes[i], partes[i + 1].strip()) for i in range(1, len(partes), 2)]
    return [t for t in trechos if t.texto]


def ler_pasta(pasta: Path, extras: list[dict] | None = None) -> list[Trecho]:
    trechos: list[Trecho] = []
    if pasta.is_dir():
        for arquivo in sorted(pasta.rglob("*")):
            if arquivo.suffix.lower() in (".md", ".txt") and arquivo.is_file():
                fonte = f"{pasta.name}/{arquivo.relative_to(pasta).as_posix()}"
                trechos += _dividir(fonte, arquivo.read_text(encoding="utf-8-sig"))
    for extra in extras or []:
        trechos += _dividir(extra["fonte"], extra["texto"])
    return trechos


class BuscaLocal:
    def __init__(self, trechos: list[Trecho], max_trechos: int = 3, cobertura_minima: float = 0.4):
        self.max_trechos = max_trechos
        self.cobertura_minima = cobertura_minima
        self._itens = [(t, Counter(palavras(f"{t.titulo} {t.texto}"))) for t in trechos]
        self._media = sum(sum(c.values()) for _, c in self._itens) / max(1, len(self._itens))
        self._frequencia = Counter(p for _, contagem in self._itens for p in contagem)

    def buscar(self, consulta: str) -> list[Trecho]:
        termos = set(palavras(consulta))
        if not termos:
            return []
        achados = []
        for trecho, contagem in self._itens:
            presentes = [t for t in termos if t in contagem]
            if not presentes or len(presentes) / len(termos) < self.cobertura_minima:
                continue
            tamanho = sum(contagem.values())
            nota = 0.0
            for termo in presentes:
                raro = math.log(1 + (len(self._itens) - self._frequencia[termo] + 0.5) / (self._frequencia[termo] + 0.5))
                vezes = contagem[termo]
                nota += raro * vezes * 2.5 / (vezes + 1.5 * (0.25 + 0.75 * tamanho / self._media))
            achados.append((nota, trecho))
        achados.sort(key=lambda par: (-par[0], par[1].fonte, par[1].titulo))
        return [trecho for _, trecho in achados[: self.max_trechos]]
