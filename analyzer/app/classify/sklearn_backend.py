"""backend supervisionado: TF-IDF + regressao logistica multirrotulo."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Sequence
from pathlib import Path

from app.classify.base import (
    CATEGORY_SEVERITY,
    DEFAULT_RISK_THRESHOLD,
    Classifier,
    Score,
)
from app.classify.normalizacao import normalizar_texto
from app.schemas import CATEGORY_IDS, CategoryFinding, RegexFinding

BACKEND_NAME = "sklearn"
MODEL_VERSION_PADRAO = "sklearn-1.0.0"

MODELO_PADRAO = Path(__file__).resolve().parents[2] / "models" / "sklearn-v1.joblib"

CHAVES_ARTEFATO: tuple[str, ...] = (
    "versao",
    "vetorizador",
    "cabecalho_binario",
    "cabecalhos_categoria",
    "limiar_binario",
    "limiares_categoria",
)


class ModeloIndisponivel(RuntimeError):
    pass


def caminho_padrao() -> Path:
    configurado = os.environ.get("CLASSIFIER_MODEL_PATH", "").strip()
    return Path(configurado) if configurado else MODELO_PADRAO


def _sha256(caminho: Path) -> str:
    resumo = hashlib.sha256()
    with caminho.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1 << 16), b""):
            resumo.update(bloco)
    return resumo.hexdigest()


def _conferir_manifesto(caminho: Path) -> None:
    """confere o sha256 do artefato contra o manifesto gravado ao lado

    o treino grava ``<modelo>.json`` com o hash do artefato, e conferir na carga fecha a
    possibilidade de subir um modelo trocado em disco. artefato sem manifesto (modelo
    trazido de fora, ou artefato de teste) não é recusado: não há com o que comparar
    """
    manifesto = caminho.with_suffix(".json")
    if not manifesto.exists():
        return

    try:
        dados = json.loads(manifesto.read_text(encoding="utf-8"))
    except (OSError, ValueError) as erro:
        raise ModeloIndisponivel(
            f"manifesto {manifesto} ilegível: {type(erro).__name__}"
        ) from erro

    esperado = str((dados.get("artefato") or {}).get("sha256") or "")
    if not esperado:
        raise ModeloIndisponivel(f"manifesto {manifesto} não traz o sha256 do artefato")

    obtido = _sha256(caminho)
    if obtido != esperado:
        raise ModeloIndisponivel(
            f"artefato {caminho} não confere com {manifesto}: "
            f"esperado {esperado[:16]}…, obtido {obtido[:16]}…"
        )


class SklearnClassifier(Classifier):
    name = BACKEND_NAME

    def __init__(self, modelo: str | Path | None = None, *, explicador: bool = False) -> None:
        caminho = Path(modelo) if modelo is not None else caminho_padrao()
        self.modelo_path = caminho
        # a explicação por categoria provável é opt-in: medida nos casos anotados do
        # conjunto congelado, ela errou 5 de 5 (ver harness/relatorios/m4-comparacao.md)
        self.explicador = explicador
        self.model_version = MODEL_VERSION_PADRAO
        self._artefato = self._carregar(caminho)
        self._vetorizador = self._artefato["vetorizador"]
        self._cabecalho_binario = self._artefato["cabecalho_binario"]
        self._cabecalhos_categoria: dict[str, object] = dict(
            self._artefato["cabecalhos_categoria"]
        )
        self._limiar_binario = float(self._artefato["limiar_binario"])
        self._limiares_categoria: dict[str, float] = {
            categoria: float(limiar)
            for categoria, limiar in dict(self._artefato["limiares_categoria"]).items()
        }
        self.model_version = str(self._artefato["versao"])

    @staticmethod
    def _carregar(caminho: Path) -> dict:
        if not caminho.exists():
            raise ModeloIndisponivel(
                f"artefato do backend sklearn não encontrado em {caminho}. "
                "Treine antes: python analyzer/training/treinar.py"
            )

        try:
            import joblib
        except ImportError as erro:  # pragma: no cover - dependencia do requirements
            raise ModeloIndisponivel(
                "joblib não instalado; instale analyzer/requirements.txt"
            ) from erro

        # o hash é conferido antes de desserializar o artefato
        _conferir_manifesto(caminho)

        try:
            artefato = joblib.load(caminho)
        except Exception as erro:  # noqa: BLE001 - artefato corrompido ou de versao incompativel
            raise ModeloIndisponivel(
                f"artefato {caminho} ilegível: {type(erro).__name__}"
            ) from erro

        if not isinstance(artefato, dict):
            raise ModeloIndisponivel(f"artefato {caminho} não é um dicionário")

        ausentes = [chave for chave in CHAVES_ARTEFATO if chave not in artefato]
        if ausentes:
            raise ModeloIndisponivel(
                f"artefato {caminho} sem as chaves: {', '.join(ausentes)}"
            )

        desconhecidas = set(artefato["cabecalhos_categoria"]) - set(CATEGORY_IDS)
        if desconhecidas:
            raise ModeloIndisponivel(
                "artefato com categorias fora da taxonomia do contrato: "
                + ", ".join(sorted(desconhecidas))
            )

        return artefato

    def _probabilidades(self, matriz) -> tuple[float, dict[str, float]]:
        binario = float(self._cabecalho_binario.predict_proba(matriz)[0, 1])
        categorias = {
            categoria: float(cabecalho.predict_proba(matriz)[0, 1])
            for categoria, cabecalho in self._cabecalhos_categoria.items()
        }
        return binario, categorias

    def score(
        self,
        text: str,
        regex_findings: Sequence[RegexFinding] = (),
        locale: str = "pt-BR",
    ) -> Sequence[CategoryFinding]:
        return self.evaluate(text, regex_findings, locale).findings

    def evaluate(
        self,
        text: str,
        regex_findings: Sequence[RegexFinding] = (),
        locale: str = "pt-BR",
        risk_threshold: float = DEFAULT_RISK_THRESHOLD,
    ) -> Score:
        normalizado = normalizar_texto(text)
        if not normalizado:
            return Score()

        matriz = self._vetorizador.transform([normalizado])
        risco_binario, riscos = self._probabilidades(matriz)

        achados: list[CategoryFinding] = []
        for categoria, probabilidade in riscos.items():
            # limiar aprendido e RISK_THRESHOLD combinam por max(): o sistema so endurece
            limite = max(self._limiares_categoria.get(categoria, DEFAULT_RISK_THRESHOLD), risk_threshold)
            if probabilidade >= limite:
                achados.append(
                    CategoryFinding(
                        id=categoria,  # type: ignore[arg-type] - validado no artefato
                        confidence=round(probabilidade, 4),
                        severity=CATEGORY_SEVERITY[categoria],
                    )
                )

        limite_binario = max(self._limiar_binario, risk_threshold)

        # explicação do RF07: quando nenhuma cabeça de categoria passa do limiar, a de
        # maior probabilidade nomeia o motivo. não entra em `findings` nem na decisão —
        # `classify` só a usa quando o veredito é INSEGURO sem categoria atribuída
        explicacao: CategoryFinding | None = None
        if self.explicador and not achados and riscos:
            categoria, probabilidade = max(riscos.items(), key=lambda par: (par[1], par[0]))
            explicacao = CategoryFinding(
                id=categoria,  # type: ignore[arg-type] - validado no artefato
                confidence=round(probabilidade, 4),
                severity=CATEGORY_SEVERITY.get(categoria, "LOW"),
            )

        return Score(
            findings=tuple(achados),
            request_risk=round(risco_binario, 4),
            request_threshold=limite_binario,
            explicacao=explicacao,
        )
