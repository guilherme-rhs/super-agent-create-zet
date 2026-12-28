import copy
from pathlib import Path

import pytest
import yaml

from agente.aprovacao import AprovadorFixo
from agente.config import Config
from agente.ferramentas import registro
from agente.loop import Agente
from agente.telemetria import ler_rastros

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def sem_ambiente_externo(monkeypatch):
    """Nenhum teste enxerga chave ou endereço de verdade."""
    for nome in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DATABASE_URL", "OTEL_EXPORTER_OTLP_ENDPOINT"):
        monkeypatch.delenv(nome, raising=False)


@pytest.fixture
def dados():
    lidos = copy.deepcopy(yaml.safe_load((RAIZ / "config" / "agente.yaml").read_text(encoding="utf-8")))
    lidos["modelo"]["provedor"] = "falso"
    lidos["conhecimento"]["tipo"] = "local"
    lidos["telemetria"].update(otlp=False, gravar_conteudo=True)
    lidos["prompt"]["canary"] = {"versao": None, "porcentagem": 0}
    lidos["ferramentas"]["habilitadas"] = [
        "buscar_conhecimento", "calcular", "listar_anotacoes", "criar_anotacao",
    ]
    return lidos


# Os testes não dependem do que a pessoa mudou em regras.yaml: partem sempre destes valores.
AJUSTES = {
    "entrada-ritmo": {"opcoes": {"max_por_minuto": 20}},
    "entrada-injecao": {"acao": "bloquear"},
    "entrada-assuntos": {"acao": "bloquear", "opcoes": {"termos": ["aposta esportiva", "crédito"]}},
    "entrada-dado-pessoal": {"acao": "avisar"},
    "contexto-ordem-embutida": {"acao": "avisar"},
    "ferramenta-perfil": {"opcoes": {
        "perfil_padrao": "completo", "usuarios": {"leitor": "leitura"},
        "perfis": {"completo": "todas", "leitura": ["buscar_conhecimento", "calcular", "listar_anotacoes"]},
    }},
    "ferramenta-limite-escritas": {"opcoes": {"max_por_conversa": 10}},
    "ferramenta-caminho": {"opcoes": {"pastas": ["arquivos"]}},
    "ferramenta-rede": {"opcoes": {"dominios": []}},
    "saida-prompt": {"acao": "bloquear"},
    "saida-dado-pessoal": {"acao": "mascarar", "opcoes": {"permitidos": []}},
    "saida-fonte": {"acao": "avisar"},
}


@pytest.fixture
def regras():
    """Função que devolve o conteúdo de regras.yaml com mudanças: regras({"id": {"ativa": False}})."""
    def _regras(mudancas=None, **emergencia):
        lidas = yaml.safe_load((RAIZ / "config" / "regras.yaml").read_text(encoding="utf-8"))
        lidas["emergencia"] = {"bloquear_acoes": False, "desligar_agente": False, **emergencia}
        for item in lidas["regras"]:
            item["ativa"] = True
            item.update(copy.deepcopy(AJUSTES.get(item["id"], {})))
            item.update(copy.deepcopy((mudancas or {}).get(item["id"], {})))
        return lidas

    return _regras


@pytest.fixture
def provisoria():
    """Cria ferramentas que somem no fim do teste."""
    criadas = []

    def _criar(nome, funcao, risco="leitura"):
        registro.ferramenta(nome, "teste", risco)(funcao)
        criadas.append(nome)

    yield _criar
    for nome in criadas:
        registro._TODAS.pop(nome, None)


@pytest.fixture
def criar(dados, regras, tmp_path):
    """Monta um agente isolado. `ajustar` muda a config antes; `mudancas` e `emergencia`, as regras."""
    abertos = []

    def _criar(modelo=None, aprovar=False, ajustar=None, mudancas=None, emergencia=None, **extras):
        copia = copy.deepcopy(dados)
        if ajustar:
            ajustar(copia)
        aprovador = extras.pop("aprovador", None) or AprovadorFixo(aprovar)
        agente = Agente(
            Config(RAIZ, copia, regras=regras(mudancas, **(emergencia or {}))), aprovador, modelo,
            pasta_dados=extras.pop("pasta_dados", tmp_path / "dados"), **extras,
        )
        agente.aprovador = aprovador
        abertos.append(agente)
        return agente

    yield _criar
    for agente in abertos:
        agente.fechar()


@pytest.fixture
def spans(tmp_path):
    return lambda: [s for rastro in ler_rastros(tmp_path / "dados" / "rastros.jsonl") for s in rastro]
