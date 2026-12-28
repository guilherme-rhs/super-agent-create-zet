"""Lê e confere config/agente.yaml. Campo errado ou desconhecido para tudo na hora."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ARQUIVO = Path("config") / "agente.yaml"


class ErroConfig(Exception):
    pass


def _objeto(campos: dict, opcionais: tuple = ()) -> dict:
    return {
        "type": "object",
        "properties": campos,
        "required": [c for c in campos if c not in opcionais],
        "additionalProperties": False,
    }


_TEXTO = {"type": "string", "minLength": 1}
_VERSAO = {"type": "string", "pattern": r"^[A-Za-z0-9._-]+$"}
_INTEIRO = {"type": "integer", "minimum": 1}
_POSITIVO = {"type": "number", "exclusiveMinimum": 0}
_PRECO = {"type": "number", "minimum": 0}
_SIM_NAO = {"type": "boolean"}

ESQUEMA = _objeto({
    "nome": _TEXTO,
    "descricao": {"type": "string"},
    "modelo": _objeto({
        "provedor": {"enum": ["falso", "anthropic", "openai"]},
        "nomes": {"type": "object", "additionalProperties": _TEXTO},
        "max_tokens_saida": {"type": "integer", "minimum": 256},
        "esforco": {"type": ["string", "null"]},
        "timeout_segundos": _POSITIVO,
    }),
    "precos_usd_por_milhao": {
        "type": "object",
        "additionalProperties": _objeto(
            {"entrada": _PRECO, "saida": _PRECO, "cache_leitura": _PRECO, "cache_escrita": _PRECO},
            opcionais=("cache_leitura", "cache_escrita"),
        ),
    },
    "limites": _objeto({
        "max_passos": _INTEIRO,
        "tempo_total_segundos": _POSITIVO,
        "custo_max_usd": _POSITIVO,
        "max_repeticoes": _INTEIRO,
        "max_caracteres_entrada": _INTEIRO,
    }),
    "prompt": _objeto({
        "versao": _VERSAO,
        "canary": _objeto({
            "versao": {"anyOf": [_VERSAO, {"type": "null"}]},
            "porcentagem": {"type": "number", "minimum": 0, "maximum": 100},
        }),
    }),
    "ferramentas": _objeto({
        "habilitadas": {"type": "array", "items": _TEXTO, "uniqueItems": True},
        "timeout_segundos": _POSITIVO,
    }),
    "conhecimento": _objeto({
        "tipo": {"enum": ["local", "pgvector"]},
        "pasta": _TEXTO,
        "max_trechos": _INTEIRO,
        "cobertura_minima": {"type": "number", "minimum": 0, "maximum": 1},
    }),
    "memoria": _objeto({"max_mensagens": _INTEIRO}),
    "telemetria": _objeto({"gravar_conteudo": _SIM_NAO, "otlp": _SIM_NAO}),
})


_TIPOS = {
    "string": "texto", "integer": "número inteiro", "number": "número", "boolean": "true ou false",
    "array": "lista", "object": "um grupo de campos", "null": "null",
}


def explicar(erro) -> str:
    """Troca a mensagem em inglês do jsonschema por uma frase simples em português."""
    regra, limite, valor = erro.validator, erro.validator_value, erro.instance
    recebido = json.dumps(valor, ensure_ascii=False, default=str)
    recebido = recebido if len(recebido) <= 60 else recebido[:60] + "..."
    if regra == "type":
        tipos = [limite] if isinstance(limite, str) else limite
        return f"precisa ser {' ou '.join(_TIPOS[t] for t in tipos)} (recebi {recebido})"
    if regra == "required":
        return f"falta {', '.join(c for c in limite if c not in valor)}"
    if regra == "additionalProperties":
        return f"campo desconhecido: {', '.join(str(c) for c in valor if c not in erro.schema.get('properties', {}))}"
    if regra == "enum":
        return f"{recebido} não é aceito. Use: {', '.join(str(v) for v in limite)}"
    if regra in ("minLength", "minItems", "minProperties") and limite == 1:
        return "não pode ficar vazio"
    frases = {
        "minimum": f"precisa ser {limite} ou mais (recebi {recebido})",
        "maximum": f"precisa ser {limite} ou menos (recebi {recebido})",
        "exclusiveMinimum": f"precisa ser maior que {limite} (recebi {recebido})",
        "exclusiveMaximum": f"precisa ser menor que {limite} (recebi {recebido})",
        "minLength": f"precisa ter ao menos {limite} caracteres",
        "maxLength": f"pode ter no máximo {limite} caracteres",
        "minItems": f"precisa ter ao menos {limite} itens",
        "maxItems": f"pode ter no máximo {limite} itens",
        "minProperties": f"precisa ter ao menos {limite} campos",
        "uniqueItems": "tem item repetido",
        "pattern": f"{recebido} está num formato que não é aceito",
    }
    return frases.get(regra, f"{recebido} não é um valor aceito")


def ler_yaml(arquivo: Path, nome: str):
    try:
        dados = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    except yaml.YAMLError as erro:
        marca = getattr(erro, "problem_mark", None)
        onde = f" perto da linha {marca.line + 1}" if marca else ""
        raise ErroConfig(f"{nome} tem um erro de escrita{onde}. Confira os espaços, as aspas e os colchetes dessa linha.") from None
    except UnicodeDecodeError:
        raise ErroConfig(f"{nome} precisa ser salvo em UTF-8.") from None
    if dados is None:
        raise ErroConfig(f"{nome} está vazio. Copie o conteúdo de um projeto novo ou de uma versão anterior.")
    return dados


def validar(dados, esquema: dict, origem: str) -> None:
    erros = sorted(Draft202012Validator(esquema).iter_errors(dados), key=lambda e: str(e.path))
    if erros:
        detalhes = dict.fromkeys(
            ": ".join(filter(None, [".".join(str(p) for p in e.absolute_path), explicar(e)])) for e in erros
        )
        raise ErroConfig(f"{origem}: {'; '.join(list(detalhes)[:5])}")


def achar_raiz(inicio: Path | None = None) -> Path:
    atual = (inicio or Path.cwd()).resolve()
    for pasta in (atual, *atual.parents):
        if (pasta / ARQUIVO).is_file():
            return pasta
    raise ErroConfig(f"Não achei {ARQUIVO.as_posix()}. Rode dentro da pasta do projeto ou use --projeto.")


def ler_env(raiz: Path) -> None:
    """Carrega .env simples (NOME=valor). Variável já definida no sistema vale mais."""
    arquivo = raiz / ".env"
    if not arquivo.is_file():
        return
    for linha in arquivo.read_text(encoding="utf-8-sig").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            nome, valor = linha.split("=", 1)
            valor = valor.strip().strip("\"'")
            if valor:
                os.environ.setdefault(nome.strip(), valor)


class Config:
    def __init__(self, raiz: Path, dados: dict, provedor: str | None = None, regras: dict | None = None):
        from agente.regras import Regras, carregar_regras  # aqui para evitar import circular

        validar(dados, ESQUEMA, ARQUIVO.as_posix())
        self.raiz = raiz
        self.dados = dados
        self.provedor = provedor or dados["modelo"]["provedor"]
        self.modelo = dados["modelo"]["nomes"].get(self.provedor)
        if not self.modelo:
            raise ErroConfig(f"modelo.nomes não tem um modelo para o provedor {self.provedor}.")
        self.pasta_dados = raiz / ".dados"
        self.preco(self.modelo)
        self.texto_prompt(dados["prompt"]["versao"])
        canary = dados["prompt"]["canary"]
        if canary["versao"]:
            self.texto_prompt(canary["versao"])
        elif canary["porcentagem"]:
            raise ErroConfig("prompt.canary tem porcentagem, mas não tem versao.")
        self.regras = carregar_regras(raiz) if regras is None else Regras(regras)

    def __getitem__(self, chave: str):
        return self.dados[chave]

    def preco(self, modelo: str) -> dict:
        preco = self.dados["precos_usd_por_milhao"].get(modelo)
        if preco is None:
            raise ErroConfig(f"Falta o preço de {modelo} em precos_usd_por_milhao.")
        return preco

    def texto_prompt(self, versao: str) -> str:
        arquivo = self.raiz / "prompts" / "system" / f"{versao}.md"
        if not arquivo.is_file():
            raise ErroConfig(f"Prompt não encontrado: prompts/system/{versao}.md")
        texto = arquivo.read_text(encoding="utf-8").strip()
        if not texto:
            raise ErroConfig(f"Prompt vazio: prompts/system/{versao}.md")
        return texto

    def versao_prompt(self, usuario: str) -> str:
        """O mesmo usuário recebe sempre a mesma versão enquanto a porcentagem não mudar."""
        prompt = self.dados["prompt"]
        canary = prompt["canary"]
        if canary["versao"]:
            resumo = hashlib.sha256(f"{canary['versao']}:{usuario}".encode()).hexdigest()
            if int(resumo[:8], 16) % 10_000 < canary["porcentagem"] * 100:
                return canary["versao"]
        return prompt["versao"]


def carregar(raiz: Path, provedor: str | None = None) -> Config:
    return Config(raiz, ler_yaml(raiz / ARQUIVO, ARQUIVO.as_posix()), provedor)


def id_estavel(texto: str) -> str:
    """Identificador curto que não mostra o texto original (usuário, sessão)."""
    return hashlib.sha256(texto.encode()).hexdigest()[:16]


