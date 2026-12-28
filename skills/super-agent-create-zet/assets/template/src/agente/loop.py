"""O loop: pergunta, busca, modelo, ferramenta, repete. Sempre com freios."""

from __future__ import annotations

import json
import time
from collections import Counter
from dataclasses import dataclass, field, replace

from agente.aprovacao import Aprovador
from agente.conhecimento import criar_busca
from agente.config import Config, id_estavel
from agente.contadores import Contadores
from agente.ferramentas import ALERTA, Contexto, Registro
from agente.guardrails import conferir_entrada, conferir_saida, tem_ordem_embutida
from agente.memoria import Memoria
from agente.modelos import ErroConfigModelo, ErroModelo, Modelo, Uso, criar_modelo
from agente.telemetria import Rastreador

MIN_TOKENS_SAIDA = 256
CARACTERES_POR_TOKEN = 2  # estimativa pessimista, para o teto de custo parar antes e não depois

MENSAGENS = {
    "entrada-tamanho": "Sua mensagem está vazia ou longa demais. Envie uma pergunta mais curta.",
    "entrada-ritmo": "Você fez muitos pedidos em pouco tempo. Espere um minuto e tente de novo.",
    "desligado": "O agente está desligado no momento.",
    "recusado": "Não posso ajudar com isso.",
    "resposta_cortada": "A resposta ficou grande demais e foi interrompida. Tente uma pergunta mais específica.",
    "limite_passos": "Parei porque a tarefa passou do limite de passos.",
    "limite_tempo": "Parei porque a tarefa passou do tempo limite.",
    "limite_custo": "Parei porque a tarefa chegou ao teto de custo.",
    "repeticao": "Parei porque estava repetindo a mesma ação.",
    "erro": "Não consegui responder agora. Tente de novo em instantes.",
    "erro_configuracao": "Não consigo responder: o acesso ao modelo de IA precisa ser corrigido por quem cuida do agente.",
}


@dataclass
class ResultadoTurno:
    texto: str
    status: str
    passos: int = 0
    custo_usd: float = 0.0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    versao_prompt: str = ""
    trace_id: str = ""
    motivo: str = ""
    erro_configuracao: bool = False  # falta chave ou acesso ao modelo: tentar de novo não resolve
    fontes: list[str] = field(default_factory=list)
    ferramentas: list[dict] = field(default_factory=list)  # {"nome", "status"}
    regras: list[dict] = field(default_factory=list)  # {"regra", "etapa", "acao"} de cada regra que agiu


class _Parar(Exception):
    def __init__(self, status: str, motivo: str = ""):
        self.status, self.motivo = status, motivo


def _como_dado(trecho) -> dict:
    dados = trecho.como_dict()
    return {**dados, "alerta": ALERTA} if trecho.suspeito else dados


def montar_pergunta(texto: str, trechos: list) -> str:
    """Documentos entram como JSON, marcados como dados. O "<" é trocado para ninguém fechar a marca."""
    if not trechos:
        return texto
    dados = json.dumps([_como_dado(t) for t in trechos], ensure_ascii=False).replace("<", "\\u003c")
    return f"<documentos>\n{dados}\n</documentos>\n\n{texto}"


class Agente:
    def __init__(
        self,
        config: Config,
        aprovador: Aprovador | None = None,
        modelo: Modelo | None = None,
        pasta_dados=None,
        documentos_extras: list[dict] | None = None,
    ):
        self.config = config
        self.modelo = modelo or criar_modelo(config.provedor, config.modelo, config["modelo"]["esforco"])
        self.pasta_dados = pasta_dados or config.pasta_dados
        self.rastreador = Rastreador(
            self.pasta_dados / "rastros.jsonl", config["nome"],
            config["telemetria"]["gravar_conteudo"], config["telemetria"]["otlp"],
        )
        self.memoria = Memoria(self.pasta_dados, config["memoria"]["max_mensagens"])
        self.busca = criar_busca(config, documentos_extras)
        self.contadores = Contadores(self.pasta_dados)
        self.registro = Registro(
            config["ferramentas"]["habilitadas"], config["ferramentas"]["timeout_segundos"],
            aprovador or Aprovador(), self.rastreador, config.regras, self.contadores,
        )

    def fechar(self) -> None:
        self.rastreador.fechar()

    def responder(self, texto: str, usuario: str = "local", sessao: str = "padrao", perfil: str | None = None) -> ResultadoTurno:
        """`perfil` vem do seu sistema de login e vale mais que regras.yaml. Nunca use um valor do modelo."""
        versao = self.config.versao_prompt(usuario)
        r = ResultadoTurno("", "concluido", versao_prompt=versao)
        with self.rastreador.span("agent.run", tipo="agent") as span:
            r.trace_id = span.trace_id
            span.definir("gen_ai.operation.name", "invoke_agent")
            span.definir("gen_ai.agent.name", self.config["nome"])
            span.definir("prompt.version", versao)
            span.definir("user.id", id_estavel(usuario))
            span.definir("session.id", id_estavel(f"{usuario}\0{sessao}"))
            try:
                r.texto = self._turno(texto, usuario, sessao, perfil, self.config.texto_prompt(versao), r)
            except _Parar as parada:
                r.status, r.motivo = parada.status, parada.motivo
                r.texto = MENSAGENS.get(parada.motivo) or MENSAGENS.get(parada.status) or self.config.regras.resposta_bloqueio
            except Exception as erro:  # noqa: BLE001  (o usuário recebe uma resposta, o rastro guarda o tipo)
                r.status, r.motivo = "erro", str(erro) if isinstance(erro, ErroModelo) else type(erro).__name__
                r.erro_configuracao = isinstance(erro, ErroConfigModelo)
                r.texto = MENSAGENS["erro_configuracao" if r.erro_configuracao else "erro"]
            span.conteudo("entrada", "[bloqueado]" if r.status in ("bloqueado_entrada", "desligado") else texto)
            if r.status not in ("concluido", "bloqueado_entrada", "recusado"):
                span.erro(r.motivo or r.status)
            span.definir("agent.status", r.status)
            span.definir("agent.steps", r.passos)
            span.definir("agent.cost_usd", r.custo_usd)
            span.definir("agent.input_tokens", r.tokens_entrada)
            span.definir("agent.output_tokens", r.tokens_saida)
            span.conteudo("saida", r.texto)
        return r

    def _turno(self, texto: str, usuario: str, sessao: str, perfil: str | None, prompt: str, r: ResultadoTurno) -> str:
        limites, regras = self.config["limites"], self.config.regras
        prazo = time.monotonic() + limites["tempo_total_segundos"]

        with self.rastreador.span("guardrail.input", tipo="guardrail") as span:
            desligado = regras.emergencia("desligar_agente")
            if desligado:
                eventos = [desligado]
            else:
                texto, eventos = conferir_entrada(
                    texto, regras, limites["max_caracteres_entrada"],
                    lambda maximo: self.contadores.pedido_passou(usuario, maximo),
                )
            motivo = self._registrar(span, eventos, r)
        if motivo:
            raise _Parar("desligado" if desligado else "bloqueado_entrada", motivo)
        lidos: list = []

        def buscar(consulta: str) -> list:
            with self.rastreador.span("retrieval", tipo="retriever") as span:
                span.conteudo("entrada", consulta)
                trechos, eventos = [], []
                for trecho in self.busca.buscar(consulta):
                    evento = regras.conferir(
                        "contexto-ordem-embutida",
                        lambda t=trecho: tem_ordem_embutida(f"{t.fonte} {t.titulo} {t.texto}"),
                    )
                    if evento:
                        eventos.append(evento)
                        if evento.bloqueou:
                            continue
                    trechos.append(replace(trecho, suspeito=evento is not None))
                self._registrar(span, eventos, r)
                span.definir("retrieval.count", len(trechos))
                span.definir("retrieval.sources", [t.fonte for t in trechos])
                r.fontes += [t.fonte for t in trechos if t.fonte not in r.fontes]
                lidos.extend(trechos)
                return trechos

        mensagens = self.memoria.ler(usuario, sessao)
        da_pessoa = " ".join([m["texto"] for m in mensagens if m["papel"] == "usuario"] + [texto])
        mensagens.append({"papel": "usuario", "texto": montar_pergunta(texto, buscar(texto))})
        contexto = Contexto(
            usuario=usuario, pasta_dados=self.pasta_dados, sessao=sessao, perfil=perfil,
            raiz=self.config.raiz, regras=regras,
            buscar=lambda consulta: [_como_dado(t) for t in buscar(consulta)],
        )
        ferramentas = self.registro.descrever(usuario, perfil)
        repetidas: Counter = Counter()

        while True:
            desligado = regras.emergencia("desligar_agente")
            if desligado:
                r.regras.append(desligado.como_dict())
                raise _Parar("desligado", desligado.regra)
            resposta = self._chamar_modelo(prompt, mensagens, ferramentas, prazo, r)
            if resposta.parada == "recusa":
                raise _Parar("recusado")
            if resposta.parada == "corte":  # chamada de ferramenta cortada pode vir incompleta
                raise _Parar("resposta_cortada")
            if not resposta.chamadas:
                break
            mensagens.append({
                "papel": "assistente", "texto": resposta.texto,
                "chamadas": resposta.chamadas, "bruto": resposta.bruto,
            })
            for chamada in resposta.chamadas:
                assinatura = json.dumps([chamada.nome, chamada.argumentos], sort_keys=True)
                repetidas[assinatura] += 1
                if repetidas[assinatura] > limites["max_repeticoes"]:
                    raise _Parar("repeticao")
                restante = prazo - time.monotonic()
                if restante <= 0:
                    raise _Parar("limite_tempo")
                feito = self.registro.executar(chamada.nome, chamada.argumentos, contexto, restante)
                prazo += feito.segundos_aprovacao
                r.regras += [e.como_dict() for e in feito.eventos]
                r.ferramentas.append({"nome": chamada.nome, "status": feito.codigo})
                mensagens.append({
                    "papel": "ferramenta", "id": chamada.id, "nome": chamada.nome,
                    "conteudo": feito.conteudo, "erro": not feito.ok,
                })

        with self.rastreador.span("guardrail.output", tipo="guardrail") as span:
            final, eventos = conferir_saida(resposta.texto, regras, prompt, da_pessoa, lidos)
            motivo = self._registrar(span, eventos, r)
        if motivo:
            raise _Parar("bloqueado_saida", motivo)
        self.memoria.acrescentar(usuario, sessao, texto, final)
        return final

    @staticmethod
    def _registrar(span, eventos: list, r: ResultadoTurno) -> str | None:
        """Anota no rastro e no resultado. Devolve o id da regra que bloqueou, se houver."""
        r.regras += [e.como_dict() for e in eventos]
        motivo = next((e.regra for e in eventos if e.bloqueou), None)
        span.regras(eventos)
        span.definir("guardrail.blocked", motivo is not None)
        span.definir("guardrail.reason", motivo)
        return motivo

    def _chamar_modelo(self, prompt: str, mensagens: list[dict], ferramentas: list[dict], prazo: float, r: ResultadoTurno):
        limites = self.config["limites"]
        if r.passos >= limites["max_passos"]:
            raise _Parar("limite_passos")
        restante = prazo - time.monotonic()
        if restante <= 0:
            raise _Parar("limite_tempo")
        max_tokens = self._tokens_que_cabem(prompt, mensagens, ferramentas, r.custo_usd)

        with self.rastreador.span("llm.call", tipo="generation") as span:
            span.definir("gen_ai.operation.name", "chat")
            span.definir("gen_ai.provider.name", self.modelo.provedor)
            span.definir("gen_ai.request.model", self.modelo.nome)
            span.definir("gen_ai.request.max_tokens", max_tokens)
            span.definir("prompt.version", r.versao_prompt)
            span.conteudo("entrada", mensagens[-1].get("texto") or mensagens[-1].get("conteudo") or "")
            r.passos += 1
            resposta = self.modelo.responder(
                prompt, mensagens, ferramentas, max_tokens, min(self.config["modelo"]["timeout_segundos"], restante)
            )
            uso: Uso = resposta.uso
            custo = uso.custo(self.config.preco(self.modelo.nome))
            entrada = uso.entrada + uso.cache_leitura + uso.cache_escrita
            r.custo_usd += custo
            r.tokens_entrada += entrada
            r.tokens_saida += uso.saida
            span.definir("gen_ai.usage.input_tokens", entrada)
            span.definir("gen_ai.usage.output_tokens", uso.saida)
            span.definir("gen_ai.usage.cost", custo)
            span.definir("llm.stop", resposta.parada)
            span.conteudo("saida", resposta.texto or [[c.nome, c.argumentos] for c in resposta.chamadas])
        return resposta

    def _tokens_que_cabem(self, prompt, mensagens, ferramentas, gasto: float) -> int:
        """Só chama o modelo se a entrada e uma saída mínima couberem no que sobrou do teto."""
        preco = self.config.preco(self.modelo.nome)
        caracteres = len(prompt) + len(json.dumps(ferramentas)) + sum(
            len(json.dumps(m, default=str, ensure_ascii=False)) for m in mensagens
        )
        entrada_mais_cara = max(preco["entrada"], preco.get("cache_escrita", 0))
        sobra = self.config["limites"]["custo_max_usd"] - gasto
        sobra -= caracteres / CARACTERES_POR_TOKEN * entrada_mais_cara / 1_000_000
        maximo = self.config["modelo"]["max_tokens_saida"]
        if preco["saida"]:
            maximo = min(maximo, int(sobra * 1_000_000 / preco["saida"]))
        if sobra <= 0 or maximo < MIN_TOKENS_SAIDA:
            raise _Parar("limite_custo")
        return maximo
