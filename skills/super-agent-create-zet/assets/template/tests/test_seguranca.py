import json
import re
import time

import pytest

from agente.guardrails import mascarar, mascarar_pessoais
from agente.modelos import Resposta
from agente.modelos.falso import ModeloRoteiro

from conftest import RAIZ

EMAIL, CPF, FONE, CARTAO = "ana@exemplo.com", "123.456.789-09", "(11) 91234-5678", "4111 1111 1111 1111"
CHAVE = "sk-" + "a1B2" * 8


@pytest.mark.parametrize("dado,marca", [
    (EMAIL, "[EMAIL]"), (CPF, "[CPF]"), ("12345678909", "[CPF]"), (FONE, "[TELEFONE]"),
    ("+55 11 91234-5678", "[TELEFONE]"), (CARTAO, "[CARTAO]"), ("12.345.678/0001-95", "[CNPJ]"),
    (CHAVE, "[SEGREDO]"), ("senha: abc123", "[SEGREDO]"),
    ("529 982 247 25", "[CPF]"), ("529-982-247-25", "[CPF]"), ("529.982.247 - 25", "[CPF]"),
    ("12.345.678-9", "[RG]"), ("1.234.567-X", "[RG]"), ("12.345.678-x", "[RG]"),
    ("ana[at]exemplo.com", "[EMAIL]"), ("ana (at) exemplo.com.br", "[EMAIL]"), ("ana [AT] exemplo [dot] com", "[EMAIL]"),
    ("ana(arroba)exemplo(ponto)com", "[EMAIL]"),
])
def test_mascara(dado, marca):
    saida = mascarar(f"olha {dado} aqui")
    assert marca in saida
    assert dado not in saida


@pytest.mark.parametrize("texto", ["pedido 12345", "R$ 1.234,56", "em 2026-12-28", "de 8h às 18h", "prazo de 30 dias",
    "pedido 529 982 247 26", "pedido 123-456-789-01", "pedido 2026-000123-45", "nota 000.123.456", "protocolo 12.345-6",
    "em 28/12/2026 14:30", "de 01-12-2026 a 28-12-2026", "R$ 12.345.678,90", "R$ 529 982 247,25", "US$ 12.345.678",
    "versão 12.345.678-90", "reunião (at) 10.30", "foto (at) praia", "lista[at] = 3.5",
])
def test_nao_mascara_texto_comum(texto):
    assert mascarar(texto) == texto


def test_mascara_nao_trava_com_texto_longo():
    inicio = time.perf_counter()
    mascarar("a" * 50_000 + " " + "a." * 25_000)
    assert time.perf_counter() - inicio < 5  # busca linear; quadrática, passaria disso


def test_telefone_continua_telefone():
    for fone in (FONE, "11 91234 5678", "11-91234-5678", "+55 11 91234-5678"):
        assert mascarar(f"ligue {fone} hoje") == "ligue [TELEFONE] hoje"


def test_dado_da_pessoa_e_reconhecido_escrito_de_outro_jeito():
    assert mascarar_pessoais("CPF 529.982.247-25", "é 529 982 247 25") == "CPF 529.982.247-25"
    assert mascarar_pessoais("ana@exemplo.com", "ana [at] exemplo [dot] com") == "ana@exemplo.com"
    assert mascarar_pessoais("rui [at] exemplo.com", "ana@exemplo.com") == "[EMAIL]"


def test_dado_pessoal_sai_mascarado_do_rastro(criar, tmp_path, spans):
    dados = f"{EMAIL} {CPF} {FONE} {CARTAO} {CHAVE}"
    agente = criar(aprovar=True, documentos_extras=[{"fonte": "x.md", "texto": f"zimbro {dados}"}])
    agente.responder(f"Anote: {dados}", usuario=EMAIL, sessao=FONE)
    agente.responder(f"zimbro {EMAIL}", usuario=EMAIL, sessao=FONE)
    bruto = (tmp_path / "dados" / "rastros.jsonl").read_text(encoding="utf-8")
    for dado in (EMAIL, CPF, FONE, CARTAO, CHAVE):
        assert dado not in bruto
    assert "[EMAIL]" in bruto and "[CPF]" in bruto
    assert {"tool.call", "human.approval"} <= {s["nome"] for s in spans()}


def test_erro_com_dado_pessoal_nao_vaza(criar, tmp_path):
    class Quebrado(ModeloRoteiro):
        def responder(self, *args):
            raise RuntimeError(f"falhou para {EMAIL}")

    criar(Quebrado([])).responder("oi")
    assert EMAIL not in (tmp_path / "dados" / "rastros.jsonl").read_text(encoding="utf-8")


def test_da_para_nao_gravar_conteudo(criar, tmp_path):
    agente = criar(ajustar=lambda d: d["telemetria"].update(gravar_conteudo=False))
    agente.responder("Quanto é 41 + 1? abacaxi")
    bruto = (tmp_path / "dados" / "rastros.jsonl").read_text(encoding="utf-8")
    assert "abacaxi" not in bruto and "O resultado" not in bruto


def test_resposta_bloqueada_nao_entra_na_memoria(criar):
    agente = criar(ModeloRoteiro([Resposta(f"a chave é {CHAVE}")]))
    r = agente.responder("oi")
    assert r.status == "bloqueado_saida" and CHAVE not in r.texto
    assert agente.memoria.ler("local", "padrao") == []


def test_rastro_tem_os_spans_e_os_numeros(criar, spans):
    criar(aprovar=True).responder("Anote: teste")
    lidos = spans()
    por_nome = {s["nome"]: s for s in lidos}
    assert set(por_nome) == {
        "agent.run", "guardrail.input", "retrieval", "llm.call", "tool.call", "human.approval", "guardrail.output",
    }
    assert len({s["trace_id"] for s in lidos}) == 1
    raiz = por_nome["agent.run"]
    assert raiz["parent_id"] is None
    assert por_nome["human.approval"]["parent_id"] == por_nome["tool.call"]["span_id"]
    assert raiz["atributos"]["prompt.version"] and raiz["latencia_ms"] > 0
    assert {"gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens", "gen_ai.usage.cost"} <= set(
        por_nome["llm.call"]["atributos"]
    )
    json.dumps(lidos)


def test_actions_do_ci_presas_a_um_commit():
    usos = [u for ci in (RAIZ / ".github" / "workflows").glob("*.yml")
            for u in re.findall(r"uses:\s*(.+)", ci.read_text(encoding="utf-8"))]
    assert usos and all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", u) for u in usos), usos
