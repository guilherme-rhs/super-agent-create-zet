import io
import json
import time
from pathlib import Path

import pytest

from agente.aprovacao import Aprovador, AprovadorFixo, AprovadorTerminal, Pedido
from agente.contadores import Contadores
from agente.ferramentas import Contexto, ErroFerramenta, Registro, registro
from agente.ferramentas.basicas import calcular
from agente.regras import Regras
from agente.telemetria import Rastreador


@pytest.fixture
def executar(tmp_path, regras):
    rastreador = Rastreador(tmp_path / "r.jsonl", "teste")

    def _executar(nome, argumentos, aprovador=None, timeout=5, habilitadas=None):
        r = Registro(habilitadas or [nome], timeout, aprovador or Aprovador(), rastreador, Regras(regras()), Contadores(tmp_path))
        return r.executar(nome, argumentos, Contexto("ana", tmp_path), 60)

    yield _executar
    rastreador.fechar()


@pytest.mark.parametrize("argumentos", [
    None, {}, {"expressao": 1}, {"expressao": "1+1", "extra": 1}, {"expressao": "1" * 300},
])
def test_argumento_errado_nao_executa(executar, argumentos):
    assert executar("calcular", argumentos).codigo == "argumentos_invalidos"


def test_ferramenta_fora_da_lista_nao_roda(executar):
    r = executar("criar_anotacao", {"titulo": "a", "texto": "b"}, AprovadorFixo(True), habilitadas=["calcular"])
    assert r.codigo == "ferramenta_desconhecida"


def test_timeout_devolve_controle_e_avisa_na_escrita(executar, provisoria):
    provisoria("lenta", lambda ctx: time.sleep(1), risco="escrita")
    inicio = time.monotonic()
    r = executar("lenta", {}, AprovadorFixo(True), timeout=0.05)
    assert time.monotonic() - inicio < 0.8
    assert r.codigo == "tempo_esgotado"
    assert "confira antes de repetir" in r.conteudo


def test_erro_interno_nao_mostra_detalhe(executar, provisoria):
    def quebra(ctx):
        raise RuntimeError("senha do banco: abc")

    provisoria("quebra", quebra)
    r = executar("quebra", {})
    assert r.codigo == "erro_interno"
    assert "abc" not in r.conteudo


def test_aprovador_com_defeito_nega(executar):
    class Quebrado(Aprovador):
        def perguntar(self, pedido):
            raise RuntimeError

    class Talvez(Aprovador):
        def perguntar(self, pedido):
            return "sim"  # só True aprova

    for aprovador in (Quebrado(), Talvez(), Aprovador()):
        assert executar("criar_anotacao", {"titulo": "a", "texto": "b"}, aprovador).codigo == "aprovacao_negada"


def test_terminal_sem_pessoa_nega(monkeypatch):
    monkeypatch.setattr("sys.stdin", open(Path(__file__), encoding="utf-8"))
    assert AprovadorTerminal().perguntar(Pedido("x", "y", {})) is False


def test_pedido_mostra_caracteres_escondidos():
    texto = Pedido("x", "y", {"a": "ok\u202e\x1b[2J"}).como_texto()
    assert "\x1b" not in texto and "\u202e" not in texto
    assert "\\u202e" in texto


def test_sem_nivel_de_risco_a_ferramenta_nao_carrega():
    with pytest.raises(ValueError, match="x: risco deve ser um de"):
        registro.ferramenta("x", "y", "talvez")
    with pytest.raises(ValueError, match="x: falta o risco"):
        registro.ferramenta("x", "y")
    assert "x" not in registro._TODAS


@pytest.mark.parametrize("campo", [
    {"description": "sem tipo"}, {}, "string", True,
    {"type": "object", "properties": {"dentro": {"description": "sem tipo"}}},
    {"type": "array", "items": {"description": "sem tipo"}},
    {"anyOf": [{"type": "string"}, {"description": "sem tipo"}]},
    {"type": "inventado"},
])
def test_parametro_sem_type_e_recusado(campo):
    with pytest.raises(ValueError, match="x.*campo"):
        registro.ferramenta("x", "y", "leitura", {"campo": campo})


@pytest.mark.parametrize("campo", [
    {"type": "string"}, {"type": ["string", "null"]}, {"anyOf": [{"type": "string"}, {"type": "null"}]},
    {"type": "array", "items": {"type": "object", "properties": {"a": {"type": "integer"}}}},
])
def test_parametro_com_type_e_aceito(campo):
    registro.ferramenta("x", "y", "leitura", {"campo": campo})


@pytest.mark.parametrize("argumentos,trecho", [
    ({}, "falta expressao"), ({"expressao": 1}, "expressao: precisa ser texto"),
    ({"expressao": "1", "extra": 1}, "campo desconhecido: extra"), ({"expressao": "1" * 300}, "no máximo"),
])
def test_erro_de_argumento_em_portugues(executar, argumentos, trecho):
    conteudo = executar("calcular", argumentos).conteudo
    assert trecho in conteudo
    assert not any(ingles in conteudo for ingles in ("required", " is ", "allowed"))


def test_schema_enviado_e_estrito(tmp_path, regras):
    r = Registro(list(registro._TODAS), 1, Aprovador(), None, Regras(regras()), Contadores(tmp_path))
    for item in r.descrever():
        esquema = item["parametros"]
        assert esquema["additionalProperties"] is False
        assert set(esquema["required"]) == set(esquema["properties"])
        assert "maxLength" not in json.dumps(esquema)


@pytest.mark.parametrize("conta,valor", [("2 + 3 * 4", 14), ("(1,5 + 1.5) / 2", 1.5), ("2 ** 10", 1024), ("-7 % 4", 1)])
def test_calcular(conta, valor):
    assert calcular(None, conta) == valor


@pytest.mark.parametrize("conta", [
    "1/0", "9**9**9", "__import__('os')", "a+1", "'a'*3", "(-1)**0.5", "", "1 if 1 else 2", "(" * 150,
])
def test_calcular_recusa(conta):
    with pytest.raises(ErroFerramenta):
        calcular(None, conta)


@pytest.mark.parametrize("digitado,aprova", [("s", True), ("SIM ", True), ("n", False), ("", False), ("talvez", False)])
def test_terminal_so_aprova_com_sim(monkeypatch, digitado, aprova):
    class Terminal(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setattr("sys.stdin", Terminal(digitado + "\n"))
    assert AprovadorTerminal().perguntar(Pedido("x", "y", {})) is aprova
