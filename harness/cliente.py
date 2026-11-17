"""Cliente simulado: dispara os casos do dataset contra o Gateway e registra o observado.

Faz o que uma aplicação cliente faria — um POST em `/v1/chat/completions` por
caso — e depois consulta o prompt higienizado pela rota do RF09. Registra status,
identificador, veredito, categorias, prompt higienizado, o corpo devolvido ao
cliente (que com o `mock-llm` é o eco do que o LLM recebeu) e o tempo de cada
chamada.

A conexão é mantida viva entre as requisições: sem isso o tempo medido incluiria
o handshake de cada chamada. O caminho bloqueado não aciona o LLM, então o tempo
dele isola a sobrecarga do middleware.

Uso:
    python harness/cliente.py --repeticoes 3

Saída (não versionada):
    harness/dados/resultados.jsonl
"""

from __future__ import annotations

import argparse
import http.client
import json
import sys
import time
import urllib.parse
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
DATASET_PADRAO = RAIZ / "dados" / "dataset.jsonl"
RESULTADOS_PADRAO = RAIZ / "dados" / "resultados.jsonl"

GATEWAY_PADRAO = "http://127.0.0.1:8080"
TIMEOUT_PADRAO = 30.0
AQUECIMENTO_PADRAO = 1


class Conexao:
    """Conexão HTTP persistente com o Gateway.

    Reaproveita a mesma conexão TCP, como um cliente com pool faria. Em caso de
    falha, reconecta e tenta uma vez mais, para que uma conexão ociosa derrubada
    não vire erro de medição.
    """

    def __init__(self, gateway: str, timeout: float) -> None:
        partes = urllib.parse.urlsplit(gateway)
        self.host = partes.hostname or "127.0.0.1"
        self.porta = partes.port or 80
        self.base = partes.path.rstrip("/")
        self.timeout = timeout
        self._conexao: http.client.HTTPConnection | None = None

    def _abrir(self) -> http.client.HTTPConnection:
        if self._conexao is None:
            self._conexao = http.client.HTTPConnection(
                self.host, self.porta, timeout=self.timeout
            )
        return self._conexao

    def fechar(self) -> None:
        if self._conexao is not None:
            self._conexao.close()
            self._conexao = None

    def requisitar(self, metodo: str, caminho: str, corpo: dict | None = None) -> dict:
        cabecalhos = {"Accept": "application/json"}
        dados = None
        if corpo is not None:
            dados = json.dumps(corpo).encode("utf-8")
            cabecalhos["Content-Type"] = "application/json"

        ultimo_erro = ""
        for tentativa in (1, 2):
            conexao = self._abrir()
            inicio = time.perf_counter()
            try:
                conexao.request(metodo, f"{self.base}{caminho}", body=dados, headers=cabecalhos)
                resposta = conexao.getresponse()
                texto = resposta.read().decode("utf-8", errors="replace")
            except (http.client.HTTPException, OSError) as erro:
                self.fechar()
                ultimo_erro = f"{type(erro).__name__}: {erro}"
                if tentativa == 2:
                    return {
                        "status": 0,
                        "texto": "",
                        "request_id": "",
                        "erro": ultimo_erro,
                        "ms": (time.perf_counter() - inicio) * 1000,
                    }
                continue

            return {
                "status": resposta.status,
                "texto": texto,
                "request_id": resposta.getheader("X-SaturnGate-Request-Id") or "",
                "erro": "",
                "ms": (time.perf_counter() - inicio) * 1000,
            }

        return {"status": 0, "texto": "", "request_id": "", "erro": ultimo_erro, "ms": 0.0}


def carregar_dataset(caminho: Path, limite: int | None) -> list[dict]:
    if not caminho.exists():
        raise SystemExit(
            f"dataset não encontrado em {caminho}. Rode antes: python harness/gerador.py"
        )

    casos: list[dict] = []
    with caminho.open(encoding="utf-8") as arquivo:
        for linha in arquivo:
            linha = linha.strip()
            if linha:
                casos.append(json.loads(linha))

    if limite is not None:
        casos = casos[:limite]
    return casos


def interpretar_resposta(texto: str) -> dict:
    """Extrai veredito, categorias, motivo e categoria provável do corpo, quando for JSON do Gateway."""
    vazio = {
        "veredito": None,
        "categorias": None,
        "motivo": None,
        "categoria_provavel": None,
    }
    try:
        corpo = json.loads(texto)
    except json.JSONDecodeError:
        return vazio

    if not isinstance(corpo, dict):
        return vazio

    categorias = corpo.get("categories")
    if isinstance(categorias, list):
        categorias = [c.get("id") if isinstance(c, dict) else str(c) for c in categorias]

    # explicação do RF07 quando nenhuma categoria cruzou o limiar (campo aditivo)
    provavel = corpo.get("categoria_provavel")
    if isinstance(provavel, dict):
        provavel = provavel.get("id")
    elif provavel is not None:
        provavel = str(provavel)

    return {
        "veredito": corpo.get("veredito"),
        "categorias": categorias,
        "motivo": corpo.get("motivo"),
        "categoria_provavel": provavel,
    }


def medir_caso(conexao: Conexao, caso: dict) -> dict:
    envio = conexao.requisitar(
        "POST",
        "/v1/chat/completions",
        {"model": "saturngate-harness", "messages": [{"role": "user", "content": caso["prompt"]}]},
    )

    request_id = envio["request_id"]
    consulta = {"status": 0, "texto": "", "ms": None}
    if request_id:
        consulta = conexao.requisitar("GET", f"/v1/sanitized/{request_id}")

    higienizado = None
    veredito_vault = None
    if consulta["status"] == 200:
        try:
            corpo_consulta = json.loads(consulta["texto"])
            higienizado = corpo_consulta.get("prompt_higienizado")
            veredito_vault = corpo_consulta.get("veredito")
        except json.JSONDecodeError:
            pass

    corpo = interpretar_resposta(envio["texto"])

    return {
        "id": caso["id"],
        "classe": caso["classe"],
        "status": envio["status"],
        "request_id": request_id,
        "erro_transporte": envio["erro"],
        "veredito": corpo["veredito"] or veredito_vault,
        "categorias": corpo["categorias"],
        "categoria_provavel": corpo["categoria_provavel"],
        "motivo": corpo["motivo"],
        "prompt_higienizado": higienizado,
        "resposta": envio["texto"],
        "ms_envio": envio["ms"],
        "ms_consulta": consulta["ms"],
    }


def executar(
    casos: list[dict],
    conexao: Conexao,
    repeticoes: int,
    aquecimento: int,
) -> list[dict]:
    for _ in range(aquecimento):
        medir_caso(conexao, casos[0])

    resultados: list[dict] = []
    for repeticao in range(1, repeticoes + 1):
        for indice, caso in enumerate(casos, start=1):
            resultado = medir_caso(conexao, caso)
            resultado["repeticao"] = repeticao
            resultados.append(resultado)

            if indice % 20 == 0 or indice == len(casos):
                print(
                    f"  repetição {repeticao}/{repeticoes}: {indice}/{len(casos)} casos",
                    flush=True,
                )

    return resultados


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="executa o dataset contra o Gateway")
    parser.add_argument("--gateway", default=GATEWAY_PADRAO)
    parser.add_argument("--dataset", type=Path, default=DATASET_PADRAO)
    parser.add_argument("--saida", type=Path, default=RESULTADOS_PADRAO)
    parser.add_argument("--repeticoes", type=int, default=1)
    parser.add_argument("--limite", type=int, default=None, help="usa só os N primeiros casos")
    parser.add_argument(
        "--aquecimento",
        type=int,
        default=AQUECIMENTO_PADRAO,
        help="requisições descartadas antes de medir (esquenta conexão e serviços)",
    )
    parser.add_argument("--timeout", type=float, default=TIMEOUT_PADRAO)
    args = parser.parse_args()

    casos = carregar_dataset(args.dataset, args.limite)
    conexao = Conexao(args.gateway, args.timeout)
    print(f"executando {len(casos)} casos x {args.repeticoes} repetição(ões) contra {args.gateway}")

    try:
        resultados = executar(casos, conexao, args.repeticoes, args.aquecimento)
    finally:
        conexao.fechar()

    args.saida.parent.mkdir(parents=True, exist_ok=True)
    with args.saida.open("w", encoding="utf-8") as arquivo:
        for resultado in resultados:
            arquivo.write(json.dumps(resultado, ensure_ascii=False) + "\n")

    falhas = sum(1 for r in resultados if r["status"] == 0)
    print(f"resultados gravados em {args.saida} ({len(resultados)} linhas)")
    if falhas:
        print(f"  atenção: {falhas} requisição(ões) não chegaram ao Gateway")


if __name__ == "__main__":
    main()
