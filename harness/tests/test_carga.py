"""testes do resumo da carga concorrente."""

from __future__ import annotations

import sys
from pathlib import Path

REPOSITORIO = Path(__file__).resolve().parents[2]
if str(REPOSITORIO) not in sys.path:
    sys.path.insert(0, str(REPOSITORIO))

import harness.carga as carga  # noqa: E402


def _nivel(respostas: list[dict]) -> dict:
    return {
        "nivel": len(respostas),
        "requisicoes": len(respostas),
        "duracao_s": 1.0,
        "throughput": float(len(respostas)),
        "erros": [],
        "respostas": respostas,
    }


def test_resumir_separa_aprovado_bloqueado_e_recusado() -> None:
    resumo = carga.resumir(
        _nivel(
            [
                {"status": 200, "ms": 10.0},
                {"status": 200, "ms": 20.0},
                {"status": 403, "ms": 9.0},
                {"status": 429, "ms": 101.0},
                {"status": 429, "ms": 102.0},
            ]
        )
    )

    assert resumo["aprovado"]["n"] == 2
    assert resumo["aprovado"]["p50"] == 10.0
    assert resumo["bloqueado"]["n"] == 1
    assert resumo["recusado"]["n"] == 2
    assert resumo["recusado"]["p95"] == 102.0


def test_resumir_sem_recusa_nao_inventa_valor() -> None:
    resumo = carga.resumir(_nivel([{"status": 200, "ms": 5.0}]))

    assert resumo["recusado"]["n"] == 0
    assert resumo["recusado"]["p95"] is None


def test_relatorio_declara_a_coluna_de_recusa() -> None:
    resumos = [carga.resumir(_nivel([{"status": 429, "ms": 101.0}]))]

    texto = carga.relatorio(resumos, "http://127.0.0.1:8080")

    assert "recusadas (429)" in texto
    assert "recusa p95" in texto
    assert "ADMISSION_TIMEOUT" in texto
