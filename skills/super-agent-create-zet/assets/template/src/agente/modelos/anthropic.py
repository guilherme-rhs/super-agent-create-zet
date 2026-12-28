"""Claude pela Messages API. Docs: https://platform.claude.com/docs"""

from __future__ import annotations

from agente.modelos.base import Chamada, ErroConfigModelo, ErroModelo, Resposta, Uso, erro_da_api, exigir_chave

_PARADAS = {
    "end_turn": "fim",
    "stop_sequence": "fim",
    "tool_use": "ferramenta",
    "max_tokens": "corte",
    "model_context_window_exceeded": "corte",
    "refusal": "recusa",
}


class ModeloAnthropic:
    provedor = "anthropic"

    def __init__(self, nome: str, esforco: str | None = None, cliente=None):
        try:
            import anthropic
        except ImportError:
            raise ErroConfigModelo('Falta o pacote. Rode: pip install -e ".[anthropic]"') from None
        self.nome = nome
        self.esforco = esforco
        self._erro = anthropic.AnthropicError
        self._cliente = cliente or anthropic.Anthropic(api_key=exigir_chave("ANTHROPIC_API_KEY"), max_retries=1)

    def responder(self, prompt, mensagens, ferramentas, max_tokens, timeout) -> Resposta:
        pedido = {
            "model": self.nome,
            "max_tokens": max_tokens,
            "system": [{"type": "text", "text": prompt, "cache_control": {"type": "ephemeral"}}],
            "messages": traduzir(mensagens),
        }
        if ferramentas:
            pedido["tools"] = [
                {"name": f["nome"], "description": f["descricao"], "input_schema": f["parametros"], "strict": True}
                for f in ferramentas
            ]
        if self.esforco:
            pedido["output_config"] = {"effort": self.esforco}
        try:
            # Metade do prazo por tentativa, porque o SDK pode tentar 2 vezes.
            r = self._cliente.messages.create(**pedido, timeout=timeout / 2)
        except self._erro as erro:
            raise erro_da_api("Anthropic", "ANTHROPIC_API_KEY", self.nome, erro) from erro
        parada = _PARADAS.get(r.stop_reason)
        if parada is None:
            raise ErroModelo(f"Parada não tratada: {r.stop_reason}")
        return Resposta(
            texto="".join(b.text for b in r.content if b.type == "text"),
            chamadas=[Chamada(b.id, b.name, dict(b.input)) for b in r.content if b.type == "tool_use"],
            uso=Uso(
                entrada=r.usage.input_tokens,
                saida=r.usage.output_tokens,
                cache_leitura=r.usage.cache_read_input_tokens or 0,
                cache_escrita=r.usage.cache_creation_input_tokens or 0,
            ),
            parada=parada,
            bruto=[b.to_dict() for b in r.content],
        )


def traduzir(mensagens: list[dict]) -> list[dict]:
    saida: list[dict] = []
    for m in mensagens:
        if m["papel"] == "usuario":
            saida.append({"role": "user", "content": m["texto"]})
        elif m["papel"] == "assistente":
            saida.append({"role": "assistant", "content": m.get("bruto") or m["texto"]})
        else:
            bloco = {
                "type": "tool_result", "tool_use_id": m["id"], "content": m["conteudo"], "is_error": m["erro"],
            }
            # Resultados da mesma rodada vão juntos em uma única mensagem.
            if saida and saida[-1]["role"] == "user" and isinstance(saida[-1]["content"], list):
                saida[-1]["content"].append(bloco)
            else:
                saida.append({"role": "user", "content": [bloco]})
    return saida
