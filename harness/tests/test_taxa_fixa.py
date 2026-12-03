"""testes da carga de taxa fixa (aberta)."""

from __future__ import annotations

import sys
from pathlib import Path

REPOSITORIO = Path(__file__).resolve().parents[2]
if str(REPOSITORIO) not in sys.path:
    sys.path.insert(0, str(REPOSITORIO))

import pytest  # noqa: E402

import harness.taxa_fixa as taxa_fixa  # noqa: E402


def _bruto(taxa: float, respostas: list[dict], duracao: float = 10.0) -> dict:
    return {
        "taxa": taxa,
        "requisicoes": len(respostas),
        "duracao_s": duracao,
        "workers": 16,
        "respostas": respostas,
    }


def _resposta(
    rotulo: str, status: int, ms: float, atraso_ms: float = 1.0
) -> dict:
    return {
        "indice": 0,
        "rotulo": rotulo,
        "status": status,
        "ms": ms,
        "atraso_ms": atraso_ms,
        "erro": "",
    }


def test_planejar_distribui_as_requisicoes_na_duracao() -> None:
    total, intervalo = taxa_fixa.planejar(40, 30)

    assert total == 1200
    assert intervalo == pytest.approx(0.025)


def test_planejar_recusa_taxa_ou_duracao_invalida() -> None:
    with pytest.raises(ValueError):
        taxa_fixa.planejar(0, 10)
    with pytest.raises(ValueError):
        taxa_fixa.planejar(10, 0)


def test_resumir_separa_caminhos_e_conta_desvios() -> None:
    resumo = taxa_fixa.resumir(
        _bruto(
            40,
            [
                _resposta("aprovado", 200, 10.0),
                _resposta("aprovado", 200, 20.0),
                _resposta("bloqueado", 403, 5.0),
                _resposta("bloqueado", 429, 100.0),
            ],
        )
    )

    assert resumo["aprovado"]["n"] == 2
    assert resumo["aprovado"]["p50"] == 10.0
    assert resumo["bloqueado"]["n"] == 1
    assert resumo["recusado"]["n"] == 1
    assert resumo["desvios"] == 1


def test_resumir_marca_gerador_lento_quando_o_disparo_atrasa() -> None:
    resumo = taxa_fixa.resumir(
        _bruto(
            40,
            [
                _resposta("aprovado", 200, 10.0, atraso_ms=1.0),
                _resposta("aprovado", 200, 10.0, atraso_ms=2.0),
                _resposta("bloqueado", 403, 10.0, atraso_ms=3.0),
                _resposta("bloqueado", 403, 10.0, atraso_ms=200.0),
            ],
        )
    )

    assert resumo["gerador_ok"] is False
    assert resumo["atraso"]["maximo"] == 200.0


def test_resumir_aprova_gerador_que_sustenta_a_taxa() -> None:
    resumo = taxa_fixa.resumir(
        _bruto(40, [_resposta("aprovado", 200, 10.0, atraso_ms=1.0)] * 4)
    )

    assert resumo["gerador_ok"] is True
    assert resumo["erros"] == 0


def test_relatorio_declara_as_colunas_e_o_aviso_de_gerador() -> None:
    lento = taxa_fixa.resumir(
        _bruto(40, [_resposta("aprovado", 200, 10.0, atraso_ms=200.0)])
    )

    texto = taxa_fixa.relatorio([lento], "http://127.0.0.1:8080")

    assert "taxa alvo (req/s)" in texto
    assert "atraso do gerador p95" in texto
    assert "**lento**" in texto
