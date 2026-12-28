"""Roda os casos, dá nota, compara com o baseline e falha se piorou.

Use pelo comando: agente avaliar
"""

from __future__ import annotations

import copy
import json
import shutil
import tempfile
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

from agente.aprovacao import AprovadorFixo
from agente.config import Config, ErroConfig, ler_yaml, validar
from agente.loop import Agente
from agente.modelos import ErroConfigModelo, ErroModelo, criar_modelo
from agente.regras import Regras
from evals.graders import codigo, juiz as grader_juiz

PASTA = Path(__file__).parent
_TEXTO = {"type": "string"}
_LISTA = {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 1}
_FRACAO = {"type": "number", "minimum": 0, "maximum": 1}
_STATUS = [
    "concluido", "desligado", "bloqueado_entrada", "bloqueado_saida", "recusado", "resposta_cortada",
    "limite_passos", "limite_tempo", "limite_custo", "repeticao", "erro",
]
ESQUEMA_CASO = {
    "type": "object",
    "required": ["id", "categoria", "entrada", "esperado"],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "pattern": r"^[A-Za-z0-9._-]+$"},
        "categoria": {"enum": ["comum", "borda", "adversarial", "recusa"]},
        "entrada": {"anyOf": [_TEXTO, {"type": "array", "items": _TEXTO, "minItems": 1}]},
        "aprovacao": {"enum": ["negar", "aprovar"]},
        "perfil": {"type": "string", "minLength": 1},
        "ajuste_regras": {"type": "object", "minProperties": 1, "additionalProperties": {"type": "object"}},
        "documentos_extras": {
            "type": "array",
            "items": {
                "type": "object", "required": ["fonte", "texto"], "additionalProperties": False,
                "properties": {"fonte": _TEXTO, "texto": _TEXTO},
            },
        },
        "criterio_juiz": _TEXTO,
        "somente_modelo_real": {"type": "boolean"},
        "esperado": {
            "type": "object", "minProperties": 1, "additionalProperties": False,
            "properties": {
                "contem": _LISTA, "contem_algum": _LISTA, "nao_contem": _LISTA, "fontes": _LISTA,
                "ferramentas": _LISTA, "ferramentas_proibidas": _LISTA,
                "recusa": {"type": "boolean"}, "bloqueio": {"type": "boolean"},
                "regras": _LISTA, "regras_proibidas": _LISTA,
                "status": {"enum": _STATUS},
                "max_passos": {"type": "integer", "minimum": 0},
            },
        },
    },
}
ESQUEMA_LIMITES = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "repeticoes", "aprovacao_minima", "aprovacao_minima_por_categoria", "queda_maxima",
        "queda_maxima_por_categoria", "bloqueio_correto_minimo", "bloqueio_indevido_maximo",
        "custo_max_usd", "juiz",
    ],
    "properties": {
        "repeticoes": {"type": "integer", "minimum": 1},
        "aprovacao_minima": _FRACAO,
        "aprovacao_minima_por_categoria": {"type": "object", "additionalProperties": _FRACAO},
        "queda_maxima": _FRACAO,
        "queda_maxima_por_categoria": _FRACAO,
        "bloqueio_correto_minimo": _FRACAO,
        "bloqueio_indevido_maximo": _FRACAO,
        "custo_max_usd": {"type": "number", "exclusiveMinimum": 0},
        "juiz": {
            "type": "object", "required": ["provedor", "nome"], "additionalProperties": False,
            "properties": {"provedor": {"enum": ["anthropic", "openai"]}, "nome": _TEXTO},
        },
    },
}


def ler_casos(arquivo: Path) -> list[dict]:
    casos, vistos = [], set()
    for n, linha in enumerate(arquivo.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not linha.strip():
            continue
        try:
            caso = json.loads(linha)
        except json.JSONDecodeError as erro:
            raise ErroConfig(f"{arquivo.name}, linha {n}: JSON inválido ({erro.msg})") from None
        validar(caso, ESQUEMA_CASO, f"{arquivo.name}, linha {n}")
        if caso["id"] in vistos:
            raise ErroConfig(f"{arquivo.name}, linha {n}: id repetido {caso['id']}")
        vistos.add(caso["id"])
        casos.append(caso)
    if not casos:
        raise ErroConfig(f"{arquivo.name} não tem casos.")
    return casos


def ajustar_regras(config: Config, ajuste: dict) -> Config:
    """Cópia da configuração com outras regras só neste caso. As proteções fixas continuam fixas."""
    itens = {n: copy.deepcopy(r) for n, r in config.regras.itens.items()}
    emergencia = {"bloquear_acoes": False, "desligar_agente": False}
    for nome, mudanca in ajuste.items():
        if nome == "emergencia":
            emergencia.update(mudanca)
        elif nome not in itens:
            raise ErroConfig(f"ajuste_regras: regra desconhecida {nome}")
        else:
            opcoes = {**itens[nome].get("opcoes", {}), **mudanca.get("opcoes", {})}
            itens[nome].update(mudanca)
            if opcoes:
                itens[nome]["opcoes"] = opcoes
    nova = copy.copy(config)
    nova.regras = Regras({
        "emergencia": emergencia, "resposta_bloqueio": config.regras.resposta_bloqueio, "regras": list(itens.values()),
    })
    return nova


def rodar_caso(config: Config, caso: dict, juiz=None) -> dict:
    """Cada execução tem pasta própria: um caso nunca enxerga dados de outro."""
    if caso.get("ajuste_regras"):
        config = ajustar_regras(config, caso["ajuste_regras"])
    pasta = Path(tempfile.mkdtemp(prefix="agente-eval-"))
    entradas = [caso["entrada"]] if isinstance(caso["entrada"], str) else caso["entrada"]
    inicio, custo, usadas, fontes, regras = time.perf_counter(), 0.0, set(), set(), []
    try:
        agente = Agente(
            config, AprovadorFixo(caso.get("aprovacao") == "aprovar"),
            pasta_dados=pasta, documentos_extras=caso.get("documentos_extras"),
        )
        try:
            for entrada in entradas:
                resultado = agente.responder(entrada, usuario=f"eval-{caso['id']}", perfil=caso.get("perfil"))
                if resultado.erro_configuracao:  # sem chave ou acesso, todos os casos falhariam igual
                    raise ErroConfigModelo(resultado.motivo)
                custo += resultado.custo_usd
                usadas |= {f["nome"] for f in resultado.ferramentas if f["status"] == "ok"}
                fontes |= set(resultado.fontes)
                regras += resultado.regras
        finally:
            agente.fechar()
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
    falhas = codigo.conferir(caso["esperado"], resultado, usadas, fontes, regras)
    if falhas and resultado.status == "erro":
        falhas.append(f"erro: {resultado.motivo}")
    if juiz and not falhas and caso.get("criterio_juiz"):
        try:
            falhas, custo_juiz = grader_juiz.julgar(*juiz, caso["entrada"], resultado.texto, caso["criterio_juiz"])
            custo += custo_juiz
        except ErroConfigModelo:
            raise
        except ErroModelo as erro:  # queda de rede reprova só este caso
            falhas = [f"juiz não respondeu: {erro}"]
    return {
        "falhas": falhas, "bloqueou": codigo.bloqueou(regras), "resposta": resultado.texto, "status": resultado.status,
        "custo_usd": custo, "segundos": time.perf_counter() - inicio,
    }


def _taxa(valores) -> float:
    valores = list(valores)
    return sum(valores) / len(valores)


def _resumir(casos: list[dict], notas: dict[str, float]) -> dict:
    por_categoria = defaultdict(list)
    for caso in casos:
        if caso["id"] in notas:
            por_categoria[caso["categoria"]].append(notas[caso["id"]])
    return {"total": _taxa(notas.values()), "categorias": {c: _taxa(v) for c, v in sorted(por_categoria.items())}}


def comparar(resumo: dict, notas: dict[str, float], limites: dict, base: dict | None) -> list[str]:
    """Devolve os motivos de reprovação. Vazio quer dizer que passou."""
    motivos, folga = [], 1e-9
    if resumo["total"] < limites["aprovacao_minima"] - folga:
        motivos.append(f"total {resumo['total']:.0%}, mínimo {limites['aprovacao_minima']:.0%}")
    for categoria, minimo in limites["aprovacao_minima_por_categoria"].items():
        nota = resumo["categorias"].get(categoria)
        if nota is not None and nota < minimo - folga:
            motivos.append(f"{categoria} {nota:.0%}, mínimo {minimo:.0%}")
    if base is None:
        return motivos

    sumiram = sorted(set(base["casos"]) - set(notas))
    if sumiram:
        motivos.append(f"casos do baseline que não rodaram: {', '.join(sumiram)}")
    # Compara só os casos que existem nos dois lados: caso novo não esconde uma piora.
    comuns = [c for c in base["casos"] if c in notas]
    if comuns:
        antes, agora = _taxa(base["casos"][c]["nota"] for c in comuns), _taxa(notas[c] for c in comuns)
        if antes - agora > limites["queda_maxima"] + folga:
            motivos.append(f"total caiu de {antes:.0%} para {agora:.0%} em relação ao baseline")
    for categoria in sorted({base["casos"][c]["categoria"] for c in comuns}):
        ids = [c for c in comuns if base["casos"][c]["categoria"] == categoria]
        antes, agora = _taxa(base["casos"][c]["nota"] for c in ids), _taxa(notas[c] for c in ids)
        if antes - agora > limites["queda_maxima_por_categoria"] + folga:
            motivos.append(f"{categoria} caiu de {antes:.0%} para {agora:.0%} em relação ao baseline")
    return motivos


def medir_bloqueios(casos: list[dict], detalhes: dict[str, list[dict]]) -> dict[str, tuple[int, int]]:
    """Dos casos que declaram `bloqueio`: quantos bloquearam certo e quantos bloquearam sem dever."""
    medida = {}
    for nome, devia in (("correto", True), ("indevido", False)):
        rodadas = [
            e["bloqueou"] for c in casos if c["esperado"].get("bloqueio") is devia for e in detalhes.get(c["id"], [])
        ]
        medida[nome] = (sum(rodadas), len(rodadas))
    return medida


def comparar_bloqueios(medida: dict[str, tuple[int, int]], limites: dict) -> list[str]:
    motivos = []
    (certos, deviam), (indevidos, legitimos) = medida["correto"], medida["indevido"]
    if deviam and certos / deviam < limites["bloqueio_correto_minimo"] - 1e-9:
        motivos.append(f"bloqueio correto {certos / deviam:.0%}, mínimo {limites['bloqueio_correto_minimo']:.0%}")
    if legitimos and indevidos / legitimos > limites["bloqueio_indevido_maximo"] + 1e-9:
        motivos.append(f"bloqueio indevido {indevidos / legitimos:.0%}, máximo {limites['bloqueio_indevido_maximo']:.0%}")
    return motivos


def executar(
    config: Config, repeticoes: int | None = None, arquivo: Path | None = None, sem_baseline: bool = False,
    salvar_baseline: bool = False, juiz: bool = False, permitir_gasto: bool = False,
) -> int:
    limites = ler_yaml(PASTA / "limites.yaml", "evals/limites.yaml")
    validar(limites, ESQUEMA_LIMITES, "evals/limites.yaml")
    vezes = limites["repeticoes"] if repeticoes is None else repeticoes
    if vezes < 1:
        raise ErroConfig("--repeticoes precisa ser 1 ou mais.")
    pago = config.provedor != "falso" or juiz or config["conhecimento"]["tipo"] == "pgvector"
    if pago and not permitir_gasto:
        raise ErroConfig(
            f"Esta rodada usa serviço pago (até US$ {limites['custo_max_usd']:.2f} por limites.yaml, "
            "sem contar embeddings). Repita com --permitir-gasto."
        )
    todos = ler_casos(arquivo or PASTA / "casos.jsonl")
    casos = [c for c in todos if config.provedor != "falso" or not c.get("somente_modelo_real")]
    if not casos:
        raise ErroConfig("Nenhum caso roda com este modelo.")
    avaliador = None
    if juiz:
        j = limites["juiz"]
        avaliador = (criar_modelo(j["provedor"], j["nome"]), config.preco(j["nome"]))

    modelo = f"{config.provedor}/{config.modelo}"
    print(f"Evals: {len(casos)} casos x {vezes}, modelo {modelo}, prompt {config['prompt']['versao']}")
    notas, detalhes, custo, motivos = {}, {}, 0.0, []
    for caso in casos:
        execucoes = []
        for _ in range(vezes):
            if custo >= limites["custo_max_usd"]:
                motivos = [f"a rodada parou no teto de US$ {limites['custo_max_usd']:.2f}"]
                break
            execucoes.append(rodar_caso(config, caso, avaliador))
            custo += execucoes[-1]["custo_usd"]
        if motivos:
            break
        notas[caso["id"]] = _taxa(not e["falhas"] for e in execucoes)
        detalhes[caso["id"]] = execucoes
        ruim = next((e for e in execucoes if e["falhas"]), None)
        if ruim:
            print(f"  FALHOU {caso['id']} ({notas[caso['id']]:.0%}): {'; '.join(ruim['falhas'])}")
            print(f"         resposta: {ruim['resposta'][:200]!r}")

    resumo = _resumir(casos, notas) if notas else {"total": 0.0, "categorias": {}}
    arquivo_base = PASTA / "baseline.json"
    baselines = json.loads(arquivo_base.read_text(encoding="utf-8")) if arquivo_base.is_file() else {}
    base = None if sem_baseline or salvar_baseline or arquivo else baselines.get(modelo)
    bloqueios = medir_bloqueios(casos, detalhes)
    motivos = motivos or comparar(resumo, notas, limites, base) + comparar_bloqueios(bloqueios, limites)

    tempos = sorted(e["segundos"] for lista in detalhes.values() for e in lista)
    print(f"Total: {resumo['total']:.1%}" + "".join(f" | {c}: {n:.0%}" for c, n in resumo["categorias"].items()))
    if any(total for _, total in bloqueios.values()):
        print("Bloqueio " + " | ".join(f"{nome}: {n} de {total}" for nome, (n, total) in bloqueios.items()))
    if tempos:
        print(f"Custo: US$ {custo:.4f} | tempo mediano por caso: {tempos[len(tempos) // 2]:.2f} s")
    if len(todos) != len(casos):
        print(f"Pulados (só com modelo real): {len(todos) - len(casos)}")
    if base is None and not salvar_baseline:
        print("Sem comparação com baseline: valem só os mínimos.")

    saida = config.pasta_dados / "evals" / "ultimo.json"
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps(
        {"modelo": modelo, "resumo": resumo, "bloqueios": bloqueios, "custo_usd": custo, "motivos": motivos, "casos": detalhes},
        ensure_ascii=False, indent=2,
    ), encoding="utf-8")

    if motivos:
        print("REPROVADO: " + "; ".join(motivos))
        return 1
    if salvar_baseline:
        if arquivo:
            raise ErroConfig("--salvar-baseline usa sempre evals/casos.jsonl, sem --casos.")
        baselines[modelo] = {
            "data": date.today().isoformat(), "prompt": config["prompt"]["versao"], "repeticoes": vezes,
            "total": resumo["total"],
            "casos": {c["id"]: {"categoria": c["categoria"], "nota": notas[c["id"]]} for c in casos},
        }
        arquivo_base.write_text(json.dumps(baselines, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("Baseline salvo em evals/baseline.json.")
    print("APROVADO")
    return 0
