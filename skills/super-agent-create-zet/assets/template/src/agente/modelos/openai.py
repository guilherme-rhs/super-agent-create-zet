"""OpenAI pela Responses API. Docs: https://developers.openai.com/api/docs"""

from __future__ import annotations

import json

from agente.modelos.base import Chamada, ErroConfigModelo, ErroModelo, Resposta, Uso, erro_da_api, exigir_chave


class ModeloOpenAI:
    provedor = "openai"

    def __init__(self, nome: str, esforco: str | None = None, cliente=None):
        try:
            import openai
        except ImportError:
            raise ErroConfigModelo('Falta o pacote. Rode: pip install -e ".[openai]"') from None
        self.nome = nome
        self.esforco = esforco
        self._erro = openai.OpenAIError
        self._cliente = cliente or openai.OpenAI(api_key=exigir_chave("OPENAI_API_KEY"), max_retries=1)

    def responder(self, prompt, mensagens, ferramentas, max_tokens, timeout) -> Resposta:
        pedido = {
            "model": self.nome,
            "instructions": prompt,
            "input": traduzir(mensagens),
            "max_output_tokens": max_tokens,
            "store": False,  # a conversa não fica guardada no provedor para reuso
        }
        if ferramentas:
            pedido["tools"] = [
                {
                    "type": "function", "name": f["nome"], "description": f["descricao"],
                    "parameters": f["parametros"], "strict": True,
                }
                for f in ferramentas
            ]
        if self.esforco:
            pedido["reasoning"] = {"effort": self.esforco}
        try:
            # Metade do prazo por tentativa, porque o SDK pode tentar 2 vezes.
            r = self._cliente.responses.create(**pedido, timeout=timeout / 2)
        except self._erro as erro:
            raise erro_da_api("OpenAI", "OPENAI_API_KEY", self.nome, erro) from erro
        if r.status not in ("completed", "incomplete"):
            raise ErroModelo(f"Resposta com status {r.status}")

        chamadas, recusa = [], ""
        for item in r.output:
            if item.type == "function_call":
                chamadas.append(Chamada(item.call_id, item.name, _ler_json(item.arguments)))
            elif item.type == "message":
                recusa += "".join(p.refusal for p in item.content if p.type == "refusal")
        if recusa:
            parada = "recusa"
        elif r.status == "incomplete":
            motivo = r.incomplete_details.reason if r.incomplete_details else None
            parada = "recusa" if motivo == "content_filter" else "corte"
        else:
            parada = "ferramenta" if chamadas else "fim"
        detalhes = r.usage.input_tokens_details if r.usage else None
        lidos = getattr(detalhes, "cached_tokens", 0) or 0
        escritos = getattr(detalhes, "cache_write_tokens", 0) or 0
        return Resposta(
            texto=r.output_text or recusa,
            chamadas=chamadas,
            uso=Uso(
                entrada=max(0, r.usage.input_tokens - lidos - escritos),
                saida=r.usage.output_tokens,
                cache_leitura=lidos,
                cache_escrita=escritos,
            ) if r.usage else Uso(),
            parada=parada,
            bruto=[item.to_dict() for item in r.output],
        )


def _ler_json(texto: str) -> dict | None:
    try:
        valor = json.loads(texto)
    except json.JSONDecodeError:
        return None
    return valor if isinstance(valor, dict) else None


def traduzir(mensagens: list[dict]) -> list[dict]:
    saida: list[dict] = []
    for m in mensagens:
        if m["papel"] == "usuario":
            saida.append({"role": "user", "content": m["texto"]})
        elif m["papel"] == "assistente":
            if m.get("bruto"):
                saida.extend(m["bruto"])
            else:
                saida.append({"role": "assistant", "content": m["texto"]})
        else:
            saida.append({"type": "function_call_output", "call_id": m["id"], "output": m["conteudo"]})
    return saida
