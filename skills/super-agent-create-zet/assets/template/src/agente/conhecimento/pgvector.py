"""Busca por significado com Postgres + pgvector. Opcional.

Precisa de DATABASE_URL, OPENAI_API_KEY e pip install -e ".[pgvector]".
Gera custo de embeddings, que NÃO entra no teto custo_max_usd do loop.
"""

from __future__ import annotations

import hashlib
import json
import os

from agente.conhecimento.local import Trecho

MODELO = "text-embedding-3-small"
DIMENSOES = 1536
DISTANCIA_MAXIMA = 0.65  # ajuste com os seus evals


class BuscaPgvector:
    def __init__(self, trechos: list[Trecho], max_trechos: int = 3):
        import openai
        import psycopg

        self.max_trechos = max_trechos
        self._openai = openai.OpenAI(max_retries=1, timeout=30)
        self._banco = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, connect_timeout=10)
        self._banco.execute("CREATE EXTENSION IF NOT EXISTS vector")
        self._banco.execute(
            f"CREATE TABLE IF NOT EXISTS agente_trechos (id text PRIMARY KEY, fonte text NOT NULL, "
            f"titulo text NOT NULL, texto text NOT NULL, vetor vector({DIMENSOES}) NOT NULL)"
        )
        self._sincronizar(trechos)

    def _vetores(self, textos: list[str]) -> list[str]:
        r = self._openai.embeddings.create(model=MODELO, input=textos)
        return [json.dumps(item.embedding) for item in r.data]

    def _sincronizar(self, trechos: list[Trecho]) -> None:
        """Só calcula o que mudou. Trecho que saiu da pasta sai da tabela."""
        por_id = {
            hashlib.sha256(f"{MODELO}\0{t.fonte}\0{t.titulo}\0{t.texto}".encode()).hexdigest(): t for t in trechos
        }
        atuais = {linha[0] for linha in self._banco.execute("SELECT id FROM agente_trechos")}
        novos = [i for i in por_id if i not in atuais]
        for inicio in range(0, len(novos), 100):
            lote = novos[inicio : inicio + 100]
            vetores = self._vetores([f"{por_id[i].titulo}\n{por_id[i].texto}" for i in lote])
            for i, vetor in zip(lote, vetores, strict=True):
                t = por_id[i]
                self._banco.execute(
                    "INSERT INTO agente_trechos VALUES (%s, %s, %s, %s, %s::vector) ON CONFLICT (id) DO NOTHING",
                    (i, t.fonte, t.titulo, t.texto, vetor),
                )
        self._banco.execute("DELETE FROM agente_trechos WHERE NOT (id = ANY(%s))", (list(por_id),))

    def buscar(self, consulta: str) -> list[Trecho]:
        if not consulta.strip():
            return []
        vetor = self._vetores([consulta])[0]
        linhas = self._banco.execute(
            "SELECT fonte, titulo, texto FROM agente_trechos WHERE vetor <=> %s::vector < %s "
            "ORDER BY vetor <=> %s::vector LIMIT %s",
            (vetor, DISTANCIA_MAXIMA, vetor, self.max_trechos),
        )
        return [Trecho(*linha) for linha in linhas]
