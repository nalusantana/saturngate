"""selecao do backend de classificacao por CLASSIFIER_BACKEND."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.classify.base import Classifier
from app.classify.rules import RulesClassifier

BACKEND_RULES = "rules"
BACKEND_SKLEARN = "sklearn"
BACKEND_TRANSFORMER = "transformer"

AVAILABLE_BACKENDS: tuple[str, ...] = (
    BACKEND_RULES,
    BACKEND_SKLEARN,
    BACKEND_TRANSFORMER,
)

_STUB_MESSAGE = (
    "O backend CLASSIFIER_BACKEND={name!r} esta fora do escopo do artefato (decisao D11): "
    "a regra declarada antes do M4 era adotar o transformer apenas se o baseline nao bastasse, "
    "e o baseline sklearn entregou 88,7% de acuracia com 82,8% de deteccao no conjunto "
    "congelado. Use CLASSIFIER_BACKEND=rules ou sklearn."
)


class TransformerClassifier(Classifier):
    name = BACKEND_TRANSFORMER
    model_version = "transformer-0.0.0"

    def __init__(self) -> None:
        raise NotImplementedError(_STUB_MESSAGE.format(name=BACKEND_TRANSFORMER))

    def score(self, text, regex_findings=(), locale="pt-BR"):  # pragma: no cover - stub
        raise NotImplementedError(_STUB_MESSAGE.format(name=BACKEND_TRANSFORMER))


def build_classifier(
    backend: str,
    model_path: str | Path | None = None,
    explicador: bool = False,
) -> Classifier:
    key = (backend or "").strip().lower()
    if key == BACKEND_RULES:
        return RulesClassifier()
    if key == BACKEND_SKLEARN:
        # import tardio: o backend rules nao carrega sklearn
        from app.classify.sklearn_backend import SklearnClassifier

        return SklearnClassifier(model_path, explicador=explicador)
    if key == BACKEND_TRANSFORMER:
        return TransformerClassifier()

    raise ValueError(
        f"CLASSIFIER_BACKEND invalido: {backend!r}. "
        f"Valores aceitos: {', '.join(AVAILABLE_BACKENDS)}."
    )


@lru_cache(maxsize=8)
def get_classifier(
    backend: str = BACKEND_RULES,
    model_path: str | None = None,
    explicador: bool = False,
) -> Classifier:
    return build_classifier(backend, model_path, explicador)


def reset_classifier_cache() -> None:
    get_classifier.cache_clear()


__all__ = [
    "AVAILABLE_BACKENDS",
    "BACKEND_RULES",
    "BACKEND_SKLEARN",
    "BACKEND_TRANSFORMER",
    "RulesClassifier",
    "TransformerClassifier",
    "build_classifier",
    "get_classifier",
    "reset_classifier_cache",
]
