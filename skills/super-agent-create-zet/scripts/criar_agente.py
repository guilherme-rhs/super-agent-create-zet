#!/usr/bin/env python3
"""Cria um projeto de agente de IA a partir do template. Só usa a biblioteca padrão."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "template"
IGNORAR = shutil.ignore_patterns(
    "__pycache__", "*.pyc", ".venv", ".dados", ".env", "*.egg-info", ".pytest_cache", "build", "dist"
)
COM_ASPAS = {".yaml", ".yml", ".toml", ".json", ".jsonl"}  # aqui o valor fica dentro de "..."


class Erro(Exception):
    pass


class Argumentos(argparse.ArgumentParser):
    """Erros de digitação em português. O agente gerado tem a versão dele em src/agente/argumentos.py."""

    def error(self, message: str):
        for ingles, portugues in (
            (r"the following arguments are required: (.+)", r"falta informar: \1"),
            (r"unrecognized arguments: (.+)", r"não conheço: \1"),
            (r"argument (.+?): invalid choice: (.+?) \(choose from (.+)\)", r"\1: \2 não é aceito. Use: \3"),
            (r"argument (.+?): expected one argument", r"\1 precisa de um valor"),
        ):
            message = re.sub(f"^{ingles}$", portugues, message, flags=re.S)
        self.exit(2, f"Erro: {message}\nVeja as opções com: python {self.prog} --help\n")


def criar_slug(nome: str) -> str:
    texto = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", texto).strip("-")[:60].strip("-")


def limpar(texto: str, campo: str, maximo: int) -> str:
    texto = texto.strip()
    if not texto:
        raise Erro(f"{campo} está vazio.")
    if len(texto) > maximo:
        raise Erro(f"{campo} passou de {maximo} caracteres.")
    if not texto.isprintable():
        raise Erro(f"{campo} precisa ter uma linha só, sem caracteres especiais invisíveis.")
    if "{{" in texto or "}}" in texto:
        raise Erro(f"{campo} não pode ter chaves duplas.")
    return texto


def criar(nome: str, destino: Path | None, descricao: str, provedor: str) -> Path:
    nome = limpar(nome, "O nome", 80)
    descricao = limpar(descricao, "A descrição", 300)
    if descricao[-1] not in ".!?…":
        descricao += "."
    slug = criar_slug(nome)
    if not slug:
        raise Erro("O nome precisa ter ao menos uma letra de a a z ou um número.")
    destino = (destino or Path.cwd() / slug).expanduser().resolve()
    arquivo = next((p for p in (destino, *destino.parents) if p.exists() and not p.is_dir()), None)
    if arquivo:
        raise Erro(f"{arquivo} é um arquivo, não uma pasta. Escolha outro destino; nada foi alterado.")
    if destino.exists() and any(destino.iterdir()):
        raise Erro(f"A pasta já existe e não está vazia: {destino}. Escolha outra; nada foi alterado.")
    if destino.is_relative_to(TEMPLATE):
        raise Erro("O destino não pode ficar dentro do template.")
    if not (TEMPLATE / "pyproject.toml").is_file():
        raise Erro(f"Template não encontrado em {TEMPLATE}.")

    shutil.copytree(TEMPLATE, destino, ignore=IGNORAR, dirs_exist_ok=True)
    marcadores = {"{{NOME}}": nome, "{{SLUG}}": slug, "{{DESCRICAO}}": descricao}
    for arquivo in destino.rglob("*"):
        if not arquivo.is_file():
            continue
        try:
            original = arquivo.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        texto = original
        for marcador, valor in marcadores.items():
            if arquivo.suffix in COM_ASPAS:
                valor = json.dumps(valor, ensure_ascii=False)[1:-1]
            texto = texto.replace(marcador, valor)
        if arquivo.name == "agente.yaml":
            texto = re.sub(r"(?m)^(  provedor: )falso\b", rf"\g<1>{provedor}", texto, count=1)
        if texto != original:
            arquivo.write_bytes(texto.encode("utf-8"))
    return destino


def testar(projeto: Path) -> None:
    python = projeto / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    ambiente = {**os.environ, "PYTHONUTF8": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    passos = [
        ("Criando .venv", [sys.executable, "-m", "venv", str(projeto / ".venv")]),
        ("Instalando dependências no .venv", [str(python), "-m", "pip", "install", "-q", "-e", ".[dev]"]),
        ("Conferindo a configuração", [str(python), "-m", "agente", "--provedor", "falso", "verificar"]),
        ("Rodando os testes", [str(python), "-m", "pytest"]),
        ("Rodando os evals offline", [str(python), "-m", "agente", "--provedor", "falso", "avaliar"]),
    ]
    for titulo, comando in passos:
        print(f"\n> {titulo}", flush=True)
        if subprocess.run(comando, cwd=projeto, env=ambiente).returncode:
            raise subprocess.SubprocessError(f"Falhou em: {titulo}")


def main() -> int:
    for canal in (sys.stdout, sys.stderr):
        if hasattr(canal, "reconfigure"):
            canal.reconfigure(encoding="utf-8", errors="replace")
    p = Argumentos(description=__doc__)
    p.add_argument("nome", help='nome do agente, ex.: "Atendente da Loja"')
    p.add_argument("--destino", type=Path, help="pasta do projeto (padrão: ./nome-do-agente)")
    p.add_argument("--descricao", default="Agente de IA que responde com base nos seus documentos.")
    p.add_argument("--provedor", choices=["falso", "anthropic", "openai"], default="falso")
    p.add_argument("--testar", action="store_true", help="cria .venv no projeto, instala e roda testes e evals")
    args = p.parse_args()
    if sys.version_info < (3, 11):
        print("Erro: precisa de Python 3.11 ou mais novo.", file=sys.stderr)
        return 2
    try:
        projeto = criar(args.nome, args.destino, args.descricao, args.provedor)
    except (Erro, OSError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 2
    print(f"Projeto criado em: {projeto}")
    if args.testar:
        try:
            testar(projeto)
        except (subprocess.SubprocessError, OSError) as erro:
            print(f"Erro: {erro}. O projeto ficou em {projeto} para você olhar.", file=sys.stderr)
            return 1
        print("\nTestes e evals passaram, offline e sem custo.")

    ativar = r".venv\Scripts\activate" if os.name == "nt" else "source .venv/bin/activate"
    print("\nPróximos passos:")
    print(f'  cd "{projeto}"')
    if not args.testar:
        print("  python -m venv .venv" if os.name == "nt" else "  python3 -m venv .venv")
    print(f"  {ativar}")
    extras = "dev" if args.provedor == "falso" else f"dev,{args.provedor}"
    if not args.testar or args.provedor != "falso":
        print(f'  pip install -e ".[{extras}]"')
    if args.provedor != "falso":
        print("  copie .env.example para .env e coloque a sua chave")
    print("  agente conversar")
    if os.name == "nt":
        print("\nSe o PowerShell bloquear o activate, pule essa linha e use os programas da .venv direto:")
        if not args.testar or args.provedor != "falso":
            print(f'  .venv\\Scripts\\python -m pip install -e ".[{extras}]"')
        print("  .venv\\Scripts\\agente conversar")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
