"""O que uma ferramenta pode usar, com os auxiliares seguros de arquivo e de rede."""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

MAX_BYTES = 1_000_000


class ErroFerramenta(Exception):
    """Erro esperado. A mensagem é mostrada ao modelo, então não ponha segredo nela."""


class Bloqueio(ErroFerramenta):
    """Uma regra impediu a ação."""

    def __init__(self, regra: str, mensagem: str):
        super().__init__(mensagem)
        self.regra = regra


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):  # um redirecionamento poderia sair dos domínios permitidos
        return None


def _publico(ip: str) -> bool:
    """Falso para rede interna, a própria máquina, link-local, reservado, multicast e IPv4 embutido em IPv6."""
    endereco = ipaddress.ip_address(ip)
    if not endereco.is_global or endereco.is_multicast or endereco.is_reserved:
        return False
    return endereco.version == 4 or not (endereco.is_site_local or endereco.sixtofour or endereco.ipv4_mapped)


def _ips_conferidos(nome: str, porta: int) -> list[str]:
    ips = list(dict.fromkeys(item[4][0] for item in socket.getaddrinfo(nome, porta, type=socket.SOCK_STREAM)))
    try:
        publicos = bool(ips) and all(_publico(ip) for ip in ips)
    except ValueError:  # na dúvida, nega
        publicos = False
    if not publicos:
        raise Bloqueio("ferramenta-rede", "Esse domínio aponta para um endereço interno ou reservado.")
    return ips


class _ConexaoConferida(http.client.HTTPSConnection):
    """Liga no IP já conferido: o DNS não pode mudar entre a conferência e a conexão."""

    def connect(self):
        erro = None
        for ip in _ips_conferidos(self.host, self.port):
            try:
                soquete = socket.create_connection((ip, self.port), self.timeout)
                break
            except OSError as falha:
                erro = falha
        else:
            raise erro
        try:  # o certificado é conferido pelo nome, não pelo IP
            self.sock = ssl.create_default_context().wrap_socket(soquete, server_hostname=self.host)
        except BaseException:
            soquete.close()
            raise


class _HTTPSConferido(urllib.request.HTTPSHandler):
    def https_open(self, pedido):
        return self.do_open(_ConexaoConferida, pedido)


def _montar_abridor():
    # Sem proxy: com ele, quem resolve o nome é o proxy e a conferência do IP não valeria.
    sem_proxy = urllib.request.ProxyHandler({})
    return urllib.request.build_opener(sem_proxy, _HTTPSConferido, _SemRedirecionar).open


_abrir = _montar_abridor()


@dataclass
class Contexto:
    """Quem preenche é o loop, nunca o modelo."""

    usuario: str
    pasta_dados: Path
    buscar: Callable[[str], list] | None = None
    sessao: str = "padrao"
    perfil: str | None = None
    raiz: Path | None = None
    regras: object = None

    def caminho(self, relativo: str) -> Path:
        """Transforma o nome pedido pelo modelo em um caminho dentro das pastas permitidas."""
        negado = Bloqueio("ferramenta-caminho", "Esse arquivo fica fora das pastas permitidas.")
        try:
            pastas = self.regras.opcoes("ferramenta-caminho")["pastas"]
            raiz = self.raiz.resolve()
            # ":" fora: no Windows, abre outra unidade ou um fluxo escondido do arquivo.
            escondido = any(p.startswith(".") for p in relativo.replace("\\", "/").split("/"))
            if ":" in relativo or "\0" in relativo or escondido:
                raise negado
            alvo = (raiz / relativo).resolve()  # segue atalhos antes de conferir
            liberadas = [(raiz / p).resolve() for p in pastas]
            if any(p.is_relative_to(raiz) and alvo.is_relative_to(p) for p in liberadas):
                return alvo
        except Bloqueio:
            raise
        except Exception:  # noqa: BLE001  (na dúvida, nega)
            raise negado from None
        raise negado

    def baixar(self, url: str, timeout: float = 10) -> bytes:
        """GET por HTTPS, só nos domínios de ferramenta-rede e em IP público, sem seguir redirecionamento."""
        try:
            partes = urlsplit(url)
            permitido = (
                partes.scheme == "https" and partes.port in (None, 443) and "@" not in partes.netloc
                and partes.hostname in self.regras.opcoes("ferramenta-rede")["dominios"]
            )
        except Exception:  # noqa: BLE001  (na dúvida, nega)
            permitido = False
        if not permitido:
            raise Bloqueio("ferramenta-rede", "Esse endereço não está nos domínios permitidos.")
        try:
            with _abrir(url, timeout=timeout) as resposta:
                corpo = resposta.read(MAX_BYTES + 1)
        except (urllib.error.URLError, OSError, ValueError) as erro:
            raise ErroFerramenta(f"Não consegui baixar o endereço ({type(erro).__name__}).") from None
        if len(corpo) > MAX_BYTES:
            raise ErroFerramenta("O arquivo é grande demais.")
        return corpo
