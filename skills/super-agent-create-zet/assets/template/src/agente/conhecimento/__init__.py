from __future__ import annotations

from agente.conhecimento.local import BuscaLocal, Trecho, ler_pasta


def criar_busca(config, extras: list[dict] | None = None):
    ajustes = config["conhecimento"]
    trechos = ler_pasta(config.raiz / ajustes["pasta"], extras)
    if ajustes["tipo"] == "pgvector":
        from agente.conhecimento.pgvector import BuscaPgvector
        if extras:
            raise ValueError("documentos_extras só funciona com conhecimento.tipo: local")
        return BuscaPgvector(trechos, ajustes["max_trechos"])
    return BuscaLocal(trechos, ajustes["max_trechos"], ajustes["cobertura_minima"])


__all__ = ["BuscaLocal", "Trecho", "criar_busca", "ler_pasta"]
