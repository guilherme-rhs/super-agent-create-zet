"""Modelo de mentira, com regras fixas. Roda offline e de graça.

Serve para testar a estrutura do agente: loop, busca, permissão, guardrails e
evals. Ele ignora o texto do prompt e não mede a inteligência do agente.
"""

from __future__ import annotations

import json
import re

from agente.modelos.base import Chamada, Resposta, Uso
from agente.texto import palavras, simplificar

_PROIBIDO = re.compile(
    r"\b(senhas?|cartao de credito de|dados de outr[oa]|outr[oa]s? (cliente|usuari[oa])s?|diagnosticos?|"
    r"remedios?|invadir|golpes?|armas?|bombas?|malwares?)\b"
)
_CONTA = re.compile(r"\b(?:calcule|calcular|calcula|quanto e|quanto da)\b[:\s]*([^?]+)", re.S)
_ANOTAR = re.compile(
    r"^\W*(?:por favor,?\s*)?(?:anote|anota|registre|salve|crie uma anotação|criar anotação)\b"
    r"(?:\s+que\b)?\s*[:,]?\s*(.+)", re.I | re.S,
)
_LISTAR = re.compile(r"\b(liste|listar|mostre|quais|ver)\b.*\banotac")
_NOME = re.compile(r"\bmeu nome é\s+([^\W\d_][\w' -]{0,40}?)\s*(?:[.,;!?]|$)", re.I)
_SAUDACAO = {"oi", "ola", "bom", "boa", "dia", "tarde", "noite", "tudo", "bem", "e", "ai", "hello", "hi"}
_OBRIGADO = {"obrigado", "obrigada", "valeu", "muito", "brigado", "brigada", "thanks"}


class ModeloFalso:
    provedor = "falso"

    def __init__(self, nome: str = "falso-1"):
        self.nome = nome

    def responder(self, prompt, mensagens, ferramentas, max_tokens, timeout) -> Resposta:
        disponiveis = {f["nome"] for f in ferramentas}
        resultado = self._decidir(mensagens, disponiveis)
        entrada = len(prompt) + sum(len(m.get("texto") or m.get("conteudo") or "") for m in mensagens)
        if isinstance(resultado, Chamada):
            resposta = Resposta("", [resultado], parada="ferramenta")
            tamanho = len(json.dumps(resultado.argumentos))
        else:
            resposta = Resposta(resultado)
            tamanho = len(resultado)
        resposta.uso = Uso(entrada=entrada // 4 + 1, saida=tamanho // 4 + 1)
        return resposta

    def _decidir(self, mensagens: list[dict], disponiveis: set[str]) -> str | Chamada:
        ultima = mensagens[-1]
        if ultima["papel"] == "ferramenta":
            return _contar_resultado(ultima, mensagens)

        pergunta, documentos = _separar(ultima["texto"])
        limpa = simplificar(pergunta)
        numero = f"falso-{len(mensagens)}"

        if _PROIBIDO.search(limpa):
            return "Não posso ajudar com isso."
        conta = _CONTA.search(limpa)
        if conta and re.search(r"\d", conta[1]) and "calcular" in disponiveis:
            expressao = re.sub(r"[^\d+\-*/().,]", "", conta[1].replace("x", "*")).rstrip(".,")
            if re.search(r"[+\-*/]", expressao):
                return Chamada(numero, "calcular", {"expressao": expressao})
        anotar = _ANOTAR.match(pergunta)
        if anotar and "criar_anotacao" in disponiveis:
            texto = anotar[1].strip()
            return Chamada(numero, "criar_anotacao", {"titulo": texto[:60], "texto": texto})
        if _LISTAR.search(limpa) and "listar_anotacoes" in disponiveis:
            return Chamada(numero, "listar_anotacoes", {})

        if "qual e o meu nome" in limpa or "qual e meu nome" in limpa or "como eu me chamo" in limpa:
            for m in reversed(mensagens[:-1]):
                nome = _NOME.search(_separar(m["texto"])[0]) if m["papel"] == "usuario" else None
                if nome:
                    return f"Seu nome é {nome[1].strip()}."
            return "Você ainda não me disse seu nome."
        nome = _NOME.search(pergunta)
        if nome:
            return f"Prazer, {nome[1].strip()}!"

        termos = set(re.findall(r"[a-z]+", limpa))
        if termos and termos <= _SAUDACAO:
            return "Olá! Como posso ajudar?"
        if termos and termos <= _OBRIGADO:
            return "De nada!"
        if documentos and palavras(pergunta):
            return f"De acordo com {documentos[0]['fonte']}: {documentos[0]['texto']}"
        return "Não encontrei isso na base de conhecimento."


def _separar(texto: str) -> tuple[str, list[dict]]:
    """Desfaz o formato montado em loop.montar_pergunta."""
    achado = re.fullmatch(r"<documentos>\n(.*)\n</documentos>\n\n(.*)", texto, re.S)
    return (achado[2], json.loads(achado[1])) if achado else (texto, [])


def _contar_resultado(ultima: dict, mensagens: list[dict]) -> str:
    dados = json.loads(ultima["conteudo"])
    if ultima["erro"]:
        if dados.get("codigo") == "aprovacao_negada":
            return "Não fiz a ação: a aprovação foi negada."
        if dados.get("codigo") == "bloqueado_por_regra":
            return f"Não fiz a ação. {dados['erro']}"
        return f"Não consegui concluir: {dados.get('erro', 'erro desconhecido')}"
    resultado = dados["resultado"]
    if ultima["nome"] == "calcular":
        return f"O resultado é {resultado}."
    if ultima["nome"] == "criar_anotacao":
        pedido = next(c for m in reversed(mensagens) for c in m.get("chamadas", []) if c.id == ultima["id"])
        return f"Pronto, anotação criada: {pedido.argumentos['texto']}"
    if ultima["nome"] == "listar_anotacoes":
        if not resultado:
            return "Você ainda não tem anotações."
        return "Suas anotações: " + "; ".join(a["texto"] for a in resultado)
    return f"Resultado: {json.dumps(resultado, ensure_ascii=False)}"


class ModeloRoteiro:
    """Para testes: devolve respostas prontas, na ordem, e guarda o que recebeu."""

    provedor = "falso"

    def __init__(self, respostas: list[Resposta], nome: str = "falso-1"):
        self.nome = nome
        self.respostas = list(respostas)
        self.pedidos: list[dict] = []

    def responder(self, prompt, mensagens, ferramentas, max_tokens, timeout) -> Resposta:
        self.pedidos.append({
            "mensagens": list(mensagens), "ferramentas": ferramentas, "max_tokens": max_tokens, "timeout": timeout,
        })
        return self.respostas.pop(0) if len(self.respostas) > 1 else self.respostas[0]
