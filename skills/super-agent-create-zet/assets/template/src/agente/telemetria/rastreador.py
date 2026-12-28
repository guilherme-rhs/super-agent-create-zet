"""Rastros com OpenTelemetry. Por padrão ficam em .dados/rastros.jsonl.

Todo valor passa por `definir`, que mascara dados pessoais antes de entrar no
span. Assim o arquivo local e o destino OTLP recebem o mesmo texto mascarado.
O provider é só deste agente: spans de outras bibliotecas não entram aqui.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Status, StatusCode

from agente.guardrails.dados_pessoais import mascarar

MAX_CONTEUDO = 4000


class ExportadorJSONL(SpanExporter):
    def __init__(self, arquivo: Path):
        self.arquivo = arquivo
        self._trava = threading.Lock()

    def export(self, spans) -> SpanExportResult:
        linhas = "".join(json.dumps(_para_dict(s), ensure_ascii=False) + "\n" for s in spans)
        try:
            with self._trava:
                self.arquivo.parent.mkdir(parents=True, exist_ok=True)
                with self.arquivo.open("a", encoding="utf-8") as saida:
                    saida.write(linhas)
        except OSError:
            return SpanExportResult.FAILURE  # rastro com problema não derruba o agente
        return SpanExportResult.SUCCESS


def _para_dict(span) -> dict:
    return {
        "trace_id": f"{span.context.trace_id:032x}",
        "span_id": f"{span.context.span_id:016x}",
        "parent_id": f"{span.parent.span_id:016x}" if span.parent else None,
        "nome": span.name,
        "inicio_ns": span.start_time,
        "latencia_ms": round((span.end_time - span.start_time) / 1e6, 3),
        "status": span.status.status_code.name,
        "erro": span.status.description,
        "atributos": dict(span.attributes or {}),
    }


class Span:
    def __init__(self, bruto, gravar_conteudo: bool):
        self._bruto = bruto
        self._gravar = gravar_conteudo

    @property
    def trace_id(self) -> str:
        return f"{self._bruto.get_span_context().trace_id:032x}"

    def definir(self, chave: str, valor) -> None:
        if valor is None:
            return
        if not isinstance(valor, (bool, int, float)):
            valor = mascarar(valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False, default=str))
        self._bruto.set_attribute(chave, valor)

    def conteudo(self, lado: str, valor) -> None:
        """lado: "entrada" ou "saida". Mascara antes de cortar, para não sobrar meio dado."""
        texto = valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False, default=str)
        self.definir(f"{lado}.caracteres", len(texto))
        if self._gravar:
            campo = "input" if lado == "entrada" else "output"
            self._bruto.set_attribute(f"langfuse.observation.{campo}", mascarar(texto)[:MAX_CONTEUDO])

    def regras(self, eventos: list) -> None:
        """Só id, etapa e ação de cada regra que agiu. O texto nunca entra aqui."""
        if eventos:
            self.definir("rules.triggered", [e.como_dict() for e in eventos])

    def erro(self, descricao: str) -> None:
        self._bruto.set_status(Status(StatusCode.ERROR, mascarar(descricao)[:300]))


class Rastreador:
    def __init__(self, arquivo: Path, servico: str, gravar_conteudo: bool = True, otlp: bool = False):
        self._gravar = gravar_conteudo
        self._provider = TracerProvider(
            resource=Resource({"service.name": servico}), shutdown_on_exit=False
        )
        self._provider.add_span_processor(SimpleSpanProcessor(ExportadorJSONL(arquivo)))
        if otlp:
            try:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            except ImportError:
                raise RuntimeError('Falta o pacote. Rode: pip install -e ".[otlp]"') from None
            # Endereço e cabeçalhos vêm das variáveis padrão OTEL_EXPORTER_OTLP_*.
            self._provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        self._tracer = self._provider.get_tracer("agente")

    @contextmanager
    def span(self, nome: str, tipo: str = "span") -> Iterator[Span]:
        # record_exception=False: a mensagem de um erro pode trazer dado pessoal sem máscara.
        with self._tracer.start_as_current_span(
            nome, record_exception=False, set_status_on_exception=False
        ) as bruto:
            span = Span(bruto, self._gravar)
            span.definir("langfuse.observation.type", tipo)
            try:
                yield span
            except BaseException as erro:
                span.erro(type(erro).__name__)
                raise

    def fechar(self) -> None:
        self._provider.shutdown()


def ler_rastros(arquivo: Path) -> list[list[dict]]:
    """Agrupa os spans por rastro, do mais antigo para o mais novo."""
    grupos: dict[str, list[dict]] = {}
    if arquivo.is_file():
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            try:
                span = json.loads(linha)
            except json.JSONDecodeError:
                continue  # linha cortada por uma queda
            grupos.setdefault(span["trace_id"], []).append(span)
    for spans in grupos.values():
        spans.sort(key=lambda s: s["inicio_ns"])
    return sorted(grupos.values(), key=lambda spans: spans[0]["inicio_ns"])
