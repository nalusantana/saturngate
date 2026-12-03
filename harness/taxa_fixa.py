"""Carga de taxa fixa (aberta) contra o Gateway (RN01 / D13).

O `harness/carga.py` é um laço fechado: cada cliente só dispara a próxima
requisição depois de receber a anterior. Ele responde "quanto o sistema sustenta
com N clientes", mas não responde "o tráfego que já existe ficou mais rápido?" —
porque, quando metade das requisições fica mais barata, os mesmos clientes giram
mais rápido e aumentam a carga do caminho caro.

Este script fixa a taxa de chegada: as requisições são agendadas em intervalos
regulares (1/taxa), independentemente de as anteriores terem terminado. A
latência medida vai do envio à resposta; o atraso entre o horário agendado e o
envio real é registrado à parte e limita a validade da medição — se o gerador
atrasar, ele deixou de ser taxa fixa.

Uso (stack em execução):

    python harness/taxa_fixa.py --taxas 40,60,80 --duracao 30
    python harness/taxa_fixa.py --taxas 40,60,80 --duracao 30 `
        --saida harness/dados/taxa-fixa.md --json harness/dados/taxa-fixa.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
REPOSITORIO = RAIZ.parent
if str(REPOSITORIO) not in sys.path:
    sys.path.insert(0, str(REPOSITORIO))

from harness.carga import CASOS, aquecer, percentil, validar_carga  # noqa: E402
from harness.cliente import Conexao  # noqa: E402

GATEWAY_PADRAO = "http://127.0.0.1:8080"
TAXAS_PADRAO = "40,60,80"
DURACAO_PADRAO = 30.0
TIMEOUT_PADRAO = 60.0
WORKERS_PADRAO = 256
AQUECIMENTO_PADRAO = 4

# acima disso o gerador não sustentou a taxa e a linha não é uma medida de taxa
# fixa: o atraso de disparo entrou no caminho, não no sistema medido
LIMITE_ATRASO_MS = 50.0

_local = threading.local()


def planejar(taxa: float, duracao: float) -> tuple[int, float]:
    """devolve quantas requisições agendar e o intervalo entre elas"""
    if taxa <= 0:
        raise ValueError("taxa precisa ser positiva")
    if duracao <= 0:
        raise ValueError("duracao precisa ser positiva")
    return max(1, int(round(taxa * duracao))), 1.0 / taxa


def _conexao(gateway: str, timeout: float) -> Conexao:
    """uma conexão persistente por thread do pool, sem handshake por requisição"""
    conexao = getattr(_local, "conexao", None)
    if conexao is None:
        conexao = Conexao(gateway, timeout)
        _local.conexao = conexao
    return conexao


def _executar(
    gateway: str,
    timeout: float,
    indice: int,
    agendado: float,
    rotulo: str,
    texto: str,
    resultados: list[dict],
    trava: threading.Lock,
) -> None:
    inicio = time.perf_counter()
    resposta = _conexao(gateway, timeout).requisitar(
        "POST",
        "/v1/chat/completions",
        {"model": "saturngate-taxa-fixa", "messages": [{"role": "user", "content": texto}]},
    )
    fim = time.perf_counter()

    with trava:
        resultados.append(
            {
                "indice": indice,
                "rotulo": rotulo,
                "status": resposta["status"],
                "ms": (fim - inicio) * 1000,
                "atraso_ms": max(0.0, (inicio - agendado) * 1000),
                "erro": resposta["erro"],
            }
        )


def _aquecer_pool(pool: ThreadPoolExecutor, workers: int) -> None:
    """cria as threads antes do primeiro disparo, para o custo de criação não
    aparecer como atraso de disparo na primeira medição"""
    for _ in range(min(workers, 128)):
        pool.submit(lambda: None)
    time.sleep(0.2)


def medir_taxa(
    gateway: str,
    taxa: float,
    duracao: float,
    timeout: float,
    workers: int,
) -> dict:
    total, intervalo = planejar(taxa, duracao)
    resultados: list[dict] = []
    trava = threading.Lock()

    # pequena folga para o pool subir antes do primeiro horário agendado
    inicio = time.perf_counter() + 0.3
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        _aquecer_pool(pool, workers)
        for indice in range(total):
            agendado = inicio + indice * intervalo
            espera = agendado - time.perf_counter()
            if espera > 0:
                time.sleep(espera)

            rotulo, texto = CASOS[indice % len(CASOS)]
            pool.submit(
                _executar,
                gateway,
                timeout,
                indice,
                agendado,
                rotulo,
                texto,
                resultados,
                trava,
            )
    finally:
        pool.shutdown(wait=True)

    fim = time.perf_counter()
    return {
        "taxa": taxa,
        "requisicoes": total,
        "duracao_s": round(fim - inicio, 3),
        "workers": workers,
        "respostas": resultados,
    }


def _estatisticas(valores: list[float]) -> dict:
    return {
        "n": len(valores),
        "p50": round(percentil(valores, 50), 2) if valores else None,
        "p95": round(percentil(valores, 95), 2) if valores else None,
        "p99": round(percentil(valores, 99), 2) if valores else None,
        "maximo": round(max(valores), 2) if valores else None,
        "media": round(statistics.fmean(valores), 2) if valores else None,
    }


def resumir(bruto: dict) -> dict:
    por_caminho: dict[str, list[float]] = {
        "aprovado": [],
        "bloqueado": [],
        "recusado": [],
        "outro": [],
    }
    status = Counter()
    atrasos: list[float] = []
    desvios = 0

    for resposta in bruto["respostas"]:
        status[resposta["status"]] += 1
        atrasos.append(resposta["atraso_ms"])

        caminho = {200: "aprovado", 403: "bloqueado", 429: "recusado"}.get(
            resposta["status"], "outro"
        )
        por_caminho[caminho].append(resposta["ms"])

        esperado = {"aprovado": 200, "bloqueado": 403}.get(resposta["rotulo"])
        if esperado is not None and resposta["status"] != esperado:
            desvios += 1

    atraso = _estatisticas(atrasos)
    resumo = {
        "taxa": bruto["taxa"],
        "requisicoes": bruto["requisicoes"],
        "duracao_s": bruto["duracao_s"],
        "vazao": (
            round(len(bruto["respostas"]) / bruto["duracao_s"], 2)
            if bruto["duracao_s"]
            else 0.0
        ),
        "status": dict(sorted(status.items())),
        "desvios": desvios,
        "erros": sum(1 for resposta in bruto["respostas"] if resposta["erro"]),
        "atraso": atraso,
        "gerador_ok": atraso["p95"] is not None and atraso["p95"] <= LIMITE_ATRASO_MS,
        "workers": bruto["workers"],
    }
    for caminho, valores in por_caminho.items():
        resumo[caminho] = _estatisticas(valores)
    return resumo


def _linha(celulas: list[str]) -> str:
    return "| " + " | ".join(celulas) + " |"


def relatorio(resumos: list[dict], gateway: str) -> str:
    linhas = [
        "# Carga de taxa fixa (RN01 / D13)",
        "",
        f"Gateway: `{gateway}` · taxa aberta determinística · mesmos {len(CASOS)} casos da "
        "`carga.py` (dois aprovados e dois bloqueados).",
        "",
        "## Latência por caminho em cada taxa de chegada",
        "",
        _linha(
            [
                "taxa alvo (req/s)",
                "requisições",
                "vazão (req/s)",
                "atraso do gerador p95",
                "aprovado n",
                "aprovado p50",
                "aprovado p95",
                "aprovado p99",
                "bloqueado n",
                "bloqueado p50",
                "bloqueado p95",
                "bloqueado p99",
                "desvios",
                "erros",
                "gerador",
            ]
        ),
        _linha(["---"] * 15),
    ]

    for resumo in resumos:
        aprovado = resumo["aprovado"]
        bloqueado = resumo["bloqueado"]
        atraso = resumo["atraso"]
        linhas.append(
            _linha(
                [
                    f"{resumo['taxa']:g}",
                    str(resumo["requisicoes"]),
                    f"{resumo['vazao']:.1f}",
                    f"{atraso['p95']:.1f} ms",
                    str(aprovado["n"]),
                    f"{aprovado['p50']:.1f} ms" if aprovado["p50"] is not None else "—",
                    f"{aprovado['p95']:.1f} ms" if aprovado["p95"] is not None else "—",
                    f"{aprovado['p99']:.1f} ms" if aprovado["p99"] is not None else "—",
                    str(bloqueado["n"]),
                    f"{bloqueado['p50']:.1f} ms" if bloqueado["p50"] is not None else "—",
                    f"{bloqueado['p95']:.1f} ms" if bloqueado["p95"] is not None else "—",
                    f"{bloqueado['p99']:.1f} ms" if bloqueado["p99"] is not None else "—",
                    str(resumo["desvios"]),
                    str(resumo["erros"]),
                    "ok" if resumo["gerador_ok"] else "**lento**",
                ]
            )
        )

    linhas.extend(
        [
            "",
            "O caminho aprovado inclui o `mock-llm` (atraso 0), então seus percentis medem o",
            "caminho completo; o bloqueado mede só a sobrecarga do middleware. A latência vai do",
            "envio à resposta: o tempo de espera do cliente não entra.",
            "",
            "**Atraso do gerador** é o intervalo entre o horário agendado e o envio real. Enquanto",
            f"o p95 ficar abaixo de {LIMITE_ATRASO_MS:.0f} ms, o gerador sustentou a taxa e a linha é",
            "uma medida de taxa fixa; acima disso ele virou o gargalo e a linha é marcada como",
            "*lento* — a comparação naquela taxa não vale.",
            "",
            "## Distribuição de status",
            "",
        ]
    )
    for resumo in resumos:
        linhas.append(
            f"- {resumo['taxa']:g} req/s: {json.dumps(resumo['status'], ensure_ascii=False)}"
        )

    linhas.append("")
    return "\n".join(linhas)


def principal() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="carga de taxa fixa (aberta) contra o Gateway"
    )
    parser.add_argument("--gateway", default=GATEWAY_PADRAO)
    parser.add_argument("--taxas", default=TAXAS_PADRAO, help="req/s, separados por vírgula")
    parser.add_argument("--duracao", type=float, default=DURACAO_PADRAO, help="segundos por taxa")
    parser.add_argument("--timeout", type=float, default=TIMEOUT_PADRAO)
    parser.add_argument("--workers", type=int, default=WORKERS_PADRAO)
    parser.add_argument("--saida", type=Path, default=None, help="grava o relatório em Markdown")
    parser.add_argument("--json", type=Path, default=None, help="grava o resumo em JSON")
    args = parser.parse_args()

    taxas = [float(parte) for parte in args.taxas.split(",") if parte.strip()]
    if not taxas or min(taxas) <= 0:
        raise SystemExit("--taxas precisa de números positivos")
    if args.duracao <= 0:
        raise SystemExit("--duracao precisa ser positiva")
    if args.workers < len(CASOS):
        raise SystemExit(f"--workers precisa ser >= {len(CASOS)}")

    print(f"aquecimento contra {args.gateway}…", flush=True)
    aquecer(args.gateway, args.timeout, vezes=AQUECIMENTO_PADRAO)

    desvios = validar_carga(args.gateway, args.timeout)
    if desvios:
        print("aviso: a carga não caiu nos ramos esperados:", flush=True)
        for desvio in desvios:
            print(f"  - {desvio}", flush=True)
    else:
        print("carga validada: 2 aprovados e 2 bloqueados", flush=True)

    resumos: list[dict] = []
    for taxa in taxas:
        total, _ = planejar(taxa, args.duracao)
        print(f"taxa {taxa:g} req/s: agendando {total} requisições…", flush=True)
        bruto = medir_taxa(args.gateway, taxa, args.duracao, args.timeout, args.workers)
        resumo = resumir(bruto)
        resumos.append(resumo)
        aprovado = resumo["aprovado"]
        bloqueado = resumo["bloqueado"]
        print(
            f"  vazão {resumo['vazao']:.1f} req/s · "
            f"aprovado p50 {aprovado['p50']} ms / p95 {aprovado['p95']} ms · "
            f"bloqueado p50 {bloqueado['p50']} ms / p95 {bloqueado['p95']} ms · "
            f"atraso p95 {resumo['atraso']['p95']} ms · "
            f"gerador {'ok' if resumo['gerador_ok'] else 'lento'}",
            flush=True,
        )

    texto = relatorio(resumos, args.gateway)
    print("")
    print(texto)

    if args.saida:
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        args.saida.write_text(texto + "\n", encoding="utf-8")
        print(f"relatório gravado em {args.saida}")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(resumos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"resumo gravado em {args.json}")


if __name__ == "__main__":
    principal()
