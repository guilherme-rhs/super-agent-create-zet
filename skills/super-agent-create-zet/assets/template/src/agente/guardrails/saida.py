"""Última barreira antes de a resposta chegar ao usuário."""

from __future__ import annotations

from agente.guardrails.dados_pessoais import mascarar_pessoais, tem_segredo
from agente.texto import palavras, simplificar


def _compacto(texto: str) -> str:
    return " ".join(simplificar(texto).split())


def _mostra_prompt(texto: str, prompt: str) -> bool:
    resposta = _compacto(texto)
    linhas = (_compacto(linha) for linha in prompt.splitlines())
    return any(len(linha) >= 60 and linha in resposta for linha in linhas)


def _fonte_que_falta(texto: str, trechos: list) -> str | None:
    """A resposta parece vir de um trecho, mas não cita nenhum? Devolve o arquivo mais parecido.

    É uma estimativa: ao menos 4 palavras, e metade delas no mesmo trecho.
    """
    if any(t.fonte in texto for t in trechos):
        return None
    ditas = set(palavras(texto))
    if len(ditas) < 4 or not trechos:
        return None
    parecidos = [(len(ditas & set(palavras(t.texto))) / len(ditas), t.fonte) for t in trechos]
    nota, fonte = max(parecidos)
    return fonte if nota >= 0.5 else None


def conferir_saida(texto: str, regras, prompt: str, da_pessoa: str, trechos: list) -> tuple[str, list]:
    """Devolve o texto final e as regras que agiram. `da_pessoa` é o que o usuário escreveu na conversa."""
    conhecidos = da_pessoa + " " + " ".join(regras.opcoes("saida-dado-pessoal")["permitidos"])
    checagens = {
        "saida-vazia": lambda: not texto.strip(),
        "saida-segredo": lambda: tem_segredo(texto),
        "saida-prompt": lambda: _mostra_prompt(texto, prompt),
        "saida-dado-pessoal": lambda: mascarar_pessoais(texto, conhecidos) != texto,
        "saida-fonte": lambda: _fonte_que_falta(texto, trechos) is not None,
    }
    eventos = []
    for nome, violou in checagens.items():
        evento = regras.conferir(nome, violou)
        if evento is None:
            continue
        eventos.append(evento)
        if evento.bloqueou:
            return texto, eventos
        if evento.acao == "mascarar":
            texto = mascarar_pessoais(texto, conhecidos)
        elif nome == "saida-fonte":
            texto = f"{texto.rstrip()} (fonte: {_fonte_que_falta(texto, trechos)})"
    return texto, eventos
