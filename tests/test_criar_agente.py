"""Testes do gerador. Só biblioteca padrão: python -m unittest discover tests"""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "skills" / "super-agent-create-zet"


class Gerador(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="gerador ação ")
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)

    def rodar(self, *argumentos):
        return subprocess.run(
            [sys.executable, "-B", str(SKILL / "scripts" / "criar_agente.py"), *map(str, argumentos)],
            capture_output=True, encoding="utf-8",
        )

    def prompt(self, descricao):
        destino = self.pasta / f"p{len(list(self.pasta.iterdir()))}"
        r = self.rodar("Guia de Trilhas", "--destino", destino, "--descricao", descricao)
        self.assertEqual(r.returncode, 0, r.stderr)
        return (destino / "prompts" / "system" / "v1.md").read_text(encoding="utf-8")

    def test_destino_que_e_arquivo(self):
        arquivo = self.pasta / "nota.txt"
        arquivo.write_text("importante", encoding="utf-8")
        for destino in (arquivo, arquivo / "dentro"):
            r = self.rodar("X", "--destino", destino)
            self.assertEqual(r.returncode, 2)
            self.assertIn("é um arquivo, não uma pasta", r.stderr)
            self.assertNotIn("não está vazia", r.stderr)
        self.assertEqual(arquivo.read_text(encoding="utf-8"), "importante")

    def test_pasta_com_arquivos_e_recusada(self):
        (self.pasta / "a.txt").write_text("a", encoding="utf-8")
        r = self.rodar("X", "--destino", self.pasta)
        self.assertEqual(r.returncode, 2)
        self.assertIn("não está vazia", r.stderr)
        self.assertEqual([p.name for p in self.pasta.iterdir()], ["a.txt"])

    def test_erro_de_argumento_em_portugues(self):
        for argumentos, trecho in (
            ([], "falta informar: nome"),
            (["X", "--provedor", "outro"], "'outro' não é aceito"),
            (["X", "--destino"], "--destino precisa de um valor"),
            (["X", "--inventado"], "não conheço: --inventado"),
        ):
            r = self.rodar(*argumentos)
            self.assertEqual(r.returncode, 2)
            self.assertIn(trecho, r.stderr)
            for ingles in ("usage", "invalid", "required", "expected", "unrecognized"):
                self.assertNotIn(ingles, r.stderr)

    def test_descricao_termina_com_ponto_no_prompt(self):
        self.assertIn("Você é Guia de Trilhas. Ajuda a escolher trilhas.\n", self.prompt("Ajuda a escolher trilhas"))
        self.assertIn("Ajuda a escolher trilhas.\n", self.prompt("Ajuda a escolher trilhas."))
        self.assertIn("Quer uma trilha?\n", self.prompt("Quer uma trilha?"))

    def test_prompt_de_outro_tema_nao_fala_em_loja(self):
        texto = self.prompt("Ajuda a escolher trilhas")
        self.assertIsNone(re.search(r"\b(lojas?|clientes?|parcela\w*|bicicletas?|entregas?|reembolsos?)\b", texto, re.I))
        self.assertNotIn("{{", texto)

    def test_proximos_passos_tem_alternativa_ao_activate(self):
        r = self.rodar("X", "--destino", self.pasta / "x")
        self.assertIn("agente conversar", r.stdout)
        if sys.platform == "win32":
            self.assertIn(r".venv\Scripts\agente conversar", r.stdout)
        self.assertNotIn("ExecutionPolicy", r.stdout)


if __name__ == "__main__":
    unittest.main()
