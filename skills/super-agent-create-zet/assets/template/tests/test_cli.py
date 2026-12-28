"""O que a pessoa vê no terminal: mensagem clara, em português, e nunca um traceback."""

import os
import shutil
import subprocess
import sys
from types import SimpleNamespace as N

import pytest
import yaml

from agente import cli

from conftest import RAIZ

CHAVE = "chave-de-mentira-123"
VARIAVEIS = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}


@pytest.fixture
def projeto(tmp_path, dados, regras):
    """Projeto mínimo em outra pasta. Devolve uma função que grava mudanças e roda o comando."""
    for pasta in ("config", "prompts/system", "knowledge"):
        (tmp_path / pasta).mkdir(parents=True)
    (tmp_path / "prompts/system/v1.md").write_text("Você é um teste.", encoding="utf-8")
    (tmp_path / "config/regras.yaml").write_text(yaml.safe_dump(regras(), allow_unicode=True), encoding="utf-8")

    def _rodar(*comando, ajustar=None):
        if ajustar:
            ajustar(dados)
        (tmp_path / "config/agente.yaml").write_text(yaml.safe_dump(dados, allow_unicode=True), encoding="utf-8")
        return cli.main(["--projeto", str(tmp_path), *comando])

    _rodar.pasta = tmp_path
    return _rodar


@pytest.fixture(params=["anthropic", "openai"])
def pago(request, monkeypatch):
    """SDK de mentira no lugar do verdadeiro: qualquer chamada à API é anotada."""
    chamadas = []

    class ErroSDK(Exception):
        pass

    class Cliente:
        def __init__(self, **opcoes):
            self.messages = self.responses = self

        def create(self, **pedido):
            chamadas.append(pedido)
            raise ErroSDK

    monkeypatch.setitem(sys.modules, request.param, N(
        AnthropicError=ErroSDK, OpenAIError=ErroSDK, Anthropic=Cliente, OpenAI=Cliente,
    ))
    return N(provedor=request.param, variavel=VARIAVEIS[request.param], chamadas=chamadas)


@pytest.mark.parametrize("comando", [
    ["verificar"], ["conversar", "--mensagem", "oi"], ["avaliar", "--permitir-gasto"],
])
def test_sem_chave_diz_qual_variavel_falta(projeto, pago, comando, capsys):
    assert projeto("--provedor", pago.provedor, *comando) == 2
    saida = capsys.readouterr()
    assert pago.variavel in saida.err
    assert "Tudo certo" not in saida.out and "REPROVADO" not in saida.out
    assert pago.chamadas == []


@pytest.mark.parametrize("provedor", ["anthropic", "openai"])
def test_verificar_sem_o_pacote_diz_o_que_instalar(projeto, monkeypatch, provedor, capsys):
    monkeypatch.setitem(sys.modules, provedor, None)
    monkeypatch.setenv(VARIAVEIS[provedor], CHAVE)
    assert projeto("--provedor", provedor, "verificar") == 2
    assert f".[{provedor}]" in capsys.readouterr().err


def test_verificar_com_chave_nao_mostra_a_chave_nem_chama_a_api(projeto, pago, monkeypatch, capsys):
    monkeypatch.setenv(pago.variavel, CHAVE)
    assert projeto("--provedor", pago.provedor, "verificar") == 0
    saida = capsys.readouterr()
    assert pago.variavel in saida.out and "Tudo certo" in saida.out
    assert CHAVE not in saida.out + saida.err
    assert pago.chamadas == []


@pytest.mark.parametrize("comando", [["verificar"], ["conversar", "--mensagem", "oi"], ["avaliar"]])
def test_ferramenta_sem_risco_da_erro_sem_traceback(tmp_path, comando):
    """Copia o código, acrescenta uma ferramenta errada e roda como a pessoa rodaria."""
    shutil.copytree(RAIZ / "src" / "agente", tmp_path / "agente")
    with (tmp_path / "agente" / "ferramentas" / "basicas.py").open("a", encoding="utf-8") as arquivo:
        arquivo.write('\n\n@ferramenta("consultar_pedido", "Consulta um pedido.")\ndef consultar_pedido(ctx):\n    return {}\n')
    r = subprocess.run(
        [sys.executable, "-m", "agente", "--projeto", str(RAIZ), "--provedor", "falso", *comando],
        capture_output=True, encoding="utf-8", cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(tmp_path)},
    )
    assert r.returncode == 2, r.stderr
    assert r.stderr.startswith("Erro: consultar_pedido: falta o risco")
    assert "Traceback" not in r.stderr


def test_ferramenta_nao_importada_da_a_dica(projeto, capsys):
    assert projeto("verificar", ajustar=lambda d: d["ferramentas"]["habilitadas"].append("consultar_pedido")) == 2
    erro = capsys.readouterr().err
    assert "consultar_pedido" in erro and "__init__.py" in erro


@pytest.mark.parametrize("arquivo", ["config/agente.yaml", "config/regras.yaml"])
@pytest.mark.parametrize("conteudo,trecho", [("", "vazio"), ("# só comentário\n", "vazio"), ("a: [1\nb: 2", "linha")])
def test_yaml_vazio_ou_quebrado(projeto, arquivo, conteudo, trecho, capsys):
    projeto("verificar")
    capsys.readouterr()
    (projeto.pasta / arquivo).write_text(conteudo, encoding="utf-8")
    assert cli.main(["--projeto", str(projeto.pasta), "verificar"]) == 2
    erro = capsys.readouterr().err
    assert arquivo in erro and trecho in erro
    assert "None" not in erro and "expected" not in erro


@pytest.mark.parametrize("comando,trecho", [
    ([], "falta informar: comando"),
    (["voar"], "'voar' não é aceito"),
    (["conversar", "--mensagem"], "--mensagem precisa de um valor"),
    (["rastros", "--ultimos", "dois"], "--ultimos precisa ser um número inteiro"),
    (["verificar", "--inventado"], "não conheço: --inventado"),
    (["avaliar", "--s"], "--s é ambíguo"),
])
def test_erro_de_argumento_em_portugues(comando, trecho, capsys):
    with pytest.raises(SystemExit) as saida:
        cli.main(comando)
    erro = capsys.readouterr().err
    assert saida.value.code == 2
    assert trecho in erro
    assert not any(ingles in erro for ingles in ("usage", "invalid", "argument ", "required", "expected", "could match"))
