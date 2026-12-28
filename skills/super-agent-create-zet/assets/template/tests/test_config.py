import pytest

from agente.conhecimento import BuscaLocal, Trecho
from agente.config import Config, ErroConfig, carregar

from conftest import RAIZ


def test_arquivo_do_projeto_e_valido():
    carregar(RAIZ)


@pytest.mark.parametrize("ajuste", [
    lambda d: d.update(inventado=1),
    lambda d: d["limites"].update(max_passos=0),
    lambda d: d["prompt"].update(versao="../../.env"),
    lambda d: d["prompt"].update(versao="v999"),
    lambda d: d["prompt"].update(canary={"versao": None, "porcentagem": 10}),
    lambda d: d["precos_usd_por_milhao"].pop("falso-1"),
])
def test_config_errada_para_na_hora(dados, ajuste):
    ajuste(dados)
    with pytest.raises(ErroConfig):
        Config(RAIZ, dados)


@pytest.fixture
def com_v2(dados, regras, tmp_path):
    pasta = tmp_path / "prompts" / "system"
    pasta.mkdir(parents=True)
    for versao in ("v1", "v2"):
        (pasta / f"{versao}.md").write_text(f"prompt {versao}", encoding="utf-8")

    def _config(porcentagem, versao="v1"):
        dados["prompt"] = {"versao": versao, "canary": {"versao": "v2", "porcentagem": porcentagem}}
        return Config(tmp_path, dados, regras=regras())

    return _config


def test_canary_e_estavel_e_respeita_a_porcentagem(com_v2):
    usuarios = [f"u{n}" for n in range(2000)]

    def com_o_novo(porcentagem):
        config = com_v2(porcentagem)
        return {u for u in usuarios if config.versao_prompt(u) == "v2"}

    dez = com_o_novo(10)
    assert 140 < len(dez) < 260
    assert dez == com_o_novo(10)
    # Aumentar a porcentagem só acrescenta gente, ninguém troca de lado.
    assert dez <= com_o_novo(30)
    assert com_o_novo(0) == set()
    assert com_o_novo(100) == set(usuarios)


def test_rollback_e_trocar_a_versao(com_v2):
    assert com_v2(0, "v2").versao_prompt("ana") == "v2"
    assert com_v2(0, "v1").versao_prompt("ana") == "v1"


def test_busca_ignora_acento_e_se_abstem():
    busca = BuscaLocal([Trecho("a.md", "Horários", "Aberto de manhã."), Trecho("b.md", "Trocas", "Aceitamos trocas.")])
    assert [t.fonte for t in busca.buscar("qual o HORARIO?")] == ["a.md"]
    assert busca.buscar("receita de bolo de cenoura") == []
    assert busca.buscar("???") == []
    assert BuscaLocal([]).buscar("nada") == []
