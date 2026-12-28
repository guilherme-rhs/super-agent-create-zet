"""Confere o que mandamos às APIs e o que lemos delas, sem rede e sem chave."""

from types import SimpleNamespace as N

import pytest

from agente.modelos import Chamada, Uso
from agente.modelos.base import ErroConfigModelo, ErroModelo

FERRAMENTA = [{"nome": "calcular", "descricao": "conta", "parametros": {"type": "object"}}]


class Falso:
    """Guarda o pedido e devolve a resposta combinada."""

    def __init__(self, resposta):
        self.resposta, self.pedido = resposta, None
        self.messages = self.responses = self

    def create(self, **pedido):
        self.pedido = pedido
        return self.resposta


class Bloco(N):
    def to_dict(self):
        return dict(vars(self))


def conversa(bruto):
    return [
        {"papel": "usuario", "texto": "1+1 e 2+2?"},
        {"papel": "assistente", "texto": "", "chamadas": [Chamada("a", "calcular", {}), Chamada("b", "calcular", {})],
         "bruto": bruto},
        {"papel": "ferramenta", "id": "a", "nome": "calcular", "conteudo": "2", "erro": False},
        {"papel": "ferramenta", "id": "b", "nome": "calcular", "conteudo": "x", "erro": True},
    ]


def test_custo_separa_cache():
    preco = {"entrada": 4, "saida": 20, "cache_leitura": 0.2, "cache_escrita": 5}
    uso = Uso(entrada=1_000_000, saida=100_000, cache_leitura=1_000_000, cache_escrita=100_000)
    assert uso.custo(preco) == pytest.approx(4 + 2 + 0.2 + 0.5)


def test_anthropic():
    pytest.importorskip("anthropic")
    from agente.modelos.anthropic import ModeloAnthropic

    blocos = [
        Bloco(type="thinking", thinking="", signature="s"),
        Bloco(type="text", text="Vou calcular."),
        Bloco(type="tool_use", id="t1", name="calcular", input={"expressao": "1+1"}),
    ]
    cliente = Falso(N(content=blocos, stop_reason="tool_use", usage=N(
        input_tokens=10, output_tokens=5, cache_read_input_tokens=3, cache_creation_input_tokens=None)))
    bruto = [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "tool_use", "id": "a"}]
    r = ModeloAnthropic("m", "low", cliente).responder("P", conversa(bruto), FERRAMENTA, 500, 30)

    assert r.parada == "ferramenta" and r.chamadas == [Chamada("t1", "calcular", {"expressao": "1+1"})]
    assert r.uso == Uso(10, 5, 3, 0)
    assert r.bruto[0]["type"] == "thinking"
    p = cliente.pedido
    assert p["tools"][0]["strict"] is True and p["output_config"] == {"effort": "low"}
    assert p["messages"][1]["content"] == bruto
    assert [b["tool_use_id"] for b in p["messages"][2]["content"]] == ["a", "b"]
    assert p["messages"][2]["content"][1]["is_error"] is True

    cliente.resposta.stop_reason = "schema_enforcement_failed"
    with pytest.raises(ErroModelo):
        ModeloAnthropic("m", None, cliente).responder("P", conversa(bruto), [], 500, 30)


def test_openai():
    pytest.importorskip("openai")
    from agente.modelos.openai import ModeloOpenAI

    itens = [
        Bloco(type="reasoning", id="r", encrypted_content="x"),
        Bloco(type="function_call", call_id="c1", name="calcular", arguments='{"expressao": "1+1"}'),
        Bloco(type="function_call", call_id="c2", name="calcular", arguments="{quebrado"),
    ]
    cliente = Falso(N(output=itens, output_text="", status="completed", incomplete_details=None, usage=N(
        input_tokens=10, output_tokens=5, input_tokens_details=N(cached_tokens=4, cache_write_tokens=1))))
    bruto = [{"type": "reasoning", "id": "r"}, {"type": "function_call", "call_id": "a"}]
    r = ModeloOpenAI("m", None, cliente).responder("P", conversa(bruto), FERRAMENTA, 500, 30)

    assert [c.argumentos for c in r.chamadas] == [{"expressao": "1+1"}, None]
    assert r.uso == Uso(5, 5, 4, 1)
    p = cliente.pedido
    assert p["store"] is False and p["tools"][0]["strict"] is True
    assert p["input"][1:3] == bruto
    assert p["input"][3] == {"type": "function_call_output", "call_id": "a", "output": "2"}

    cliente.resposta.status, cliente.resposta.incomplete_details = "incomplete", N(reason="max_output_tokens")
    assert ModeloOpenAI("m", None, cliente).responder("P", conversa(bruto), [], 500, 30).parada == "corte"


@pytest.mark.parametrize("provedor,variavel", [("anthropic", "ANTHROPIC_API_KEY"), ("openai", "OPENAI_API_KEY")])
def test_sem_chave_o_erro_explica(provedor, variavel, monkeypatch):
    pytest.importorskip(provedor)
    from agente.modelos import criar_modelo

    for valor in (None, "  "):
        if valor:
            monkeypatch.setenv(variavel, valor)
        with pytest.raises(ErroConfigModelo, match=variavel):
            criar_modelo(provedor, "m")
    monkeypatch.setenv(variavel, "chave-de-mentira")
    criar_modelo(provedor, "m")  # criar não chama a API


@pytest.mark.parametrize("provedor", ["anthropic", "openai"])
@pytest.mark.parametrize("classe,codigo,configuracao", [
    ("AuthenticationError", 401, True), ("PermissionDeniedError", 403, True), ("NotFoundError", 404, True),
    ("BadRequestError", 400, False),
    ("RateLimitError", 429, False), ("InternalServerError", 500, False), ("APIConnectionError", None, False),
])
def test_erro_da_api_separa_configuracao_de_erro_passageiro(provedor, classe, codigo, configuracao):
    sdk = pytest.importorskip(provedor)
    httpx = getattr(sdk._exceptions, "httpx2", None) or sdk._exceptions.httpx  # muda com a versão do SDK
    from agente.modelos.anthropic import ModeloAnthropic
    from agente.modelos.openai import ModeloOpenAI

    pedido = httpx.Request("POST", "https://exemplo.invalid")
    erro = getattr(sdk, classe)(request=pedido) if codigo is None else getattr(sdk, classe)(
        "texto do provedor", response=httpx.Response(codigo, request=pedido), body=None)

    class Cliente:
        def create(self, **_):
            raise erro

    cliente = Cliente()
    cliente.messages = cliente.responses = cliente
    modelo = {"anthropic": ModeloAnthropic, "openai": ModeloOpenAI}[provedor]("m", None, cliente)
    with pytest.raises(ErroModelo) as pego:
        modelo.responder("P", [{"papel": "usuario", "texto": "oi"}], [], 300, 1)
    assert isinstance(pego.value, ErroConfigModelo) is configuracao
    assert "texto do provedor" not in str(pego.value)
