"""Comandos: verificar, regras, conversar, avaliar e rastros."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

from agente.aprovacao import Aprovador, AprovadorTerminal
from agente.argumentos import Argumentos
from agente.config import ErroConfig, achar_raiz, carregar, ler_env
from agente.modelos import ErroModelo, criar_modelo
from agente.regras import CATALOGO
from agente.telemetria import ler_rastros


def _argumentos() -> Argumentos:
    p = Argumentos(prog="agente", description="Seu agente de IA na linha de comando.")
    p.add_argument("--projeto", type=Path, help="pasta do projeto (padrão: a pasta atual)")
    p.add_argument("--provedor", choices=["falso", "anthropic", "openai"], help="ignora o provedor do arquivo")
    sub = p.add_subparsers(dest="comando", required=True)

    sub.add_parser("verificar", help="confere a configuração sem chamar o modelo")

    sub.add_parser("regras", help="lista as regras de proteção, onde agem e se estão ligadas")

    c = sub.add_parser("conversar", help="conversa com o agente")
    c.add_argument("--mensagem", help="faz uma pergunta e sai; aprovação é sempre negada")
    c.add_argument("--usuario", default="local")
    c.add_argument("--sessao", default="padrao")

    a = sub.add_parser("avaliar", help="roda os evals")
    a.add_argument("--repeticoes", type=int)
    a.add_argument("--casos", type=Path)
    a.add_argument("--sem-baseline", action="store_true")
    a.add_argument("--salvar-baseline", action="store_true")
    a.add_argument("--juiz", action="store_true", help="usa um modelo pago para checar criterio_juiz")
    a.add_argument("--permitir-gasto", action="store_true", help="obrigatório com modelo pago")

    r = sub.add_parser("rastros", help="mostra o que o agente fez")
    r.add_argument("--ultimos", type=int, default=5)
    r.add_argument("--id")
    return p


def main(argv: list[str] | None = None) -> int:
    for canal in (sys.stdout, sys.stderr, sys.stdin):
        if hasattr(canal, "reconfigure"):
            canal.reconfigure(encoding="utf-8", errors="replace")
    args = _argumentos().parse_args(argv)
    try:
        raiz = achar_raiz(args.projeto)
        ler_env(raiz)
        config = carregar(raiz, args.provedor)
        return {
            "verificar": _verificar, "regras": _regras, "conversar": _conversar, "avaliar": _avaliar, "rastros": _rastros,
        }[args.comando](config, args)
    except (ErroConfig, ErroModelo, RuntimeError, ValueError, OSError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print()
        return 130


def _verificar(config, args) -> int:
    from agente.conhecimento import ler_pasta
    from agente.contadores import Contadores
    from agente.ferramentas import Registro

    registro = Registro(
        config["ferramentas"]["habilitadas"], 1, Aprovador(), None, config.regras, Contadores(config.pasta_dados)
    )
    nomes = [f["nome"] for f in registro.descrever()]
    ligadas = sum(config.regras.ativa(n) for n in config.regras.itens)
    trechos = ler_pasta(config.raiz / config["conhecimento"]["pasta"])
    canary = config["prompt"]["canary"]
    if config.provedor != "falso":  # confere o pacote e a chave, sem chamar a API
        criar_modelo(config.provedor, config.modelo)
    print(f"Agente: {config['nome']}")
    print(f"Modelo: {config.provedor}/{config.modelo}")
    if config.provedor != "falso":
        print(f"Acesso: pacote instalado e {config.provedor.upper()}_API_KEY preenchida. A chave não foi testada na API.")
    print(f"Prompt: {config['prompt']['versao']}, canary: {canary['versao'] or 'desligado'} ({canary['porcentagem']}%)")
    print(f"Ferramentas: {', '.join(nomes) or 'nenhuma'}")
    print(f"Regras: {ligadas} de {len(config.regras.itens)} ligadas")
    print(f"Conhecimento: {len(trechos)} trechos")
    print("Tudo certo.")
    return 0


def _regras(config, args) -> int:
    regras = config.regras
    print(f"{'REGRA':30} {'ONDE':11} {'AÇÃO':16} {'LIGADA':14} O QUE FAZ")
    for nome, regra in regras.itens.items():
        ligada = "sim (fixa)" if CATALOGO[nome].fixa else "sim" if regra["ativa"] else "NÃO"
        print(f"{nome:30} {regra['onde']:11} {regra['acao']:16} {ligada:14} {regra['descricao']}")
    print("\nParada de emergência:")
    for chave, efeito in (("bloquear_acoes", "impede escrita e crítica"), ("desligar_agente", "o agente não responde")):
        print(f"  {chave}: {'LIGADA' if regras.emergencia(chave) else 'desligada'} ({efeito})")
    return 0


def _conversar(config, args) -> int:
    from agente.loop import Agente  # aqui para um erro numa ferramenta virar mensagem, e não traceback

    agente = Agente(config, Aprovador() if args.mensagem is not None else AprovadorTerminal())
    try:
        if args.mensagem is not None:
            return _mostrar(agente.responder(args.mensagem, args.usuario, args.sessao))
        print(f"{config['nome']} ({config.provedor}/{config.modelo}). Escreva sair para encerrar.")
        while True:
            try:
                texto = input("\nVocê: ")
            except EOFError:
                return 0
            if texto.strip().lower() in ("sair", "exit", "quit"):
                return 0
            _mostrar(agente.responder(texto, args.usuario, args.sessao))
    finally:
        agente.fechar()


def _mostrar(r) -> int:
    print(f"\nAgente: {r.texto}")
    if r.status == "erro":
        print(f"Detalhe: {r.motivo}", file=sys.stderr)
    if r.regras:
        print("[regras: " + ", ".join(f"{e['regra']} ({e['acao']})" for e in r.regras) + "]")
    print(f"[{r.status} | {r.passos} passos | US$ {r.custo_usd:.4f} | prompt {r.versao_prompt} | rastro {r.trace_id[:8]}]")
    return 1 if r.status == "erro" else 0


def _avaliar(config, args) -> int:
    sys.path.insert(0, str(config.raiz))
    from evals.rodar import executar

    return executar(
        config, repeticoes=args.repeticoes, arquivo=args.casos, sem_baseline=args.sem_baseline,
        salvar_baseline=args.salvar_baseline, juiz=args.juiz, permitir_gasto=args.permitir_gasto,
    )


def _rastros(config, args) -> int:
    rastros = ler_rastros(config.pasta_dados / "rastros.jsonl")
    if args.id:
        rastros = [r for r in rastros if r[0]["trace_id"].startswith(args.id)]
    if not rastros:
        print("Nenhum rastro encontrado.")
        return 0
    for spans in rastros[-max(1, args.ultimos):]:
        pais = {s["span_id"]: s["parent_id"] for s in spans}
        quando = datetime.fromtimestamp(spans[0]["inicio_ns"] / 1e9).strftime("%d/%m %H:%M:%S")
        print(f"\nRastro {spans[0]['trace_id'][:8]}  {quando}")
        for s in spans:
            nivel, pai = 0, s["parent_id"]
            while pai in pais:
                nivel, pai = nivel + 1, pais[pai]
            a = s["atributos"]
            extras = [
                a.get("agent.status"), a.get("gen_ai.tool.name"), a.get("tool.status"),
                "regras: " + ", ".join(f"{e['regra']}={e['acao']}" for e in json.loads(a["rules.triggered"]))
                if "rules.triggered" in a else None,
                f"prompt {a['prompt.version']}" if s["nome"] == "agent.run" else None,
                f"{a['gen_ai.usage.input_tokens']}+{a['gen_ai.usage.output_tokens']} tokens, US$ {a['gen_ai.usage.cost']:.4f}"
                if "gen_ai.usage.cost" in a else None,
                f"aprovado: {'sim' if a['approval.granted'] else 'não'}" if "approval.granted" in a else None,
                f"ERRO {s['erro']}" if s["status"] == "ERROR" else None,
            ]
            print(f"  {'  ' * nivel}{s['nome']}  {s['latencia_ms']:.0f} ms  " + "  ".join(e for e in extras if e))
    return 0
