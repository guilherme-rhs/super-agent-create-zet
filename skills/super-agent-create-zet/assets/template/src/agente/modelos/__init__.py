from agente.modelos.base import Chamada, ErroConfigModelo, ErroModelo, Modelo, Resposta, Uso


def criar_modelo(provedor: str, nome: str, esforco: str | None = None) -> Modelo:
    if provedor == "falso":
        from agente.modelos.falso import ModeloFalso
        return ModeloFalso(nome)
    if provedor == "anthropic":
        from agente.modelos.anthropic import ModeloAnthropic
        return ModeloAnthropic(nome, esforco)
    if provedor == "openai":
        from agente.modelos.openai import ModeloOpenAI
        return ModeloOpenAI(nome, esforco)
    raise ErroModelo(f"Provedor desconhecido: {provedor}")


__all__ = ["Chamada", "ErroConfigModelo", "ErroModelo", "Modelo", "Resposta", "Uso", "criar_modelo"]
