"""selecao do backend de classificacao pela variavel CLASSIFIER_BACKEND
backends disponiveis:
    rules        -> implementado no M1 (app.classify.rules)
    sklearn      -> stub do M4
    transformer  -> stub do M4
os stubs levantam ``NotImplementedError`` na construcao e em ``score()``, demodo que um CLASSIFIER_BACKEND invalido falhe no startup em vez de produzir um
veredito silenciosamente incorreto
"""

from __future__ import annotations

from functools import lru_cache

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
    "O backend CLASSIFIER_BACKEND={name!r} ainda nao esta implementado neste "
    "marco (M1). Ele sera entregue no M4; use CLASSIFIER_BACKEND=rules."
)


class SklearnClassifier(Classifier):
    """stub do M4: classificador supervisionado com scikit-learn"""

    name = BACKEND_SKLEARN
    model_version = "sklearn-0.0.0"

    def __init__(self) -> None:
        raise NotImplementedError(_STUB_MESSAGE.format(name=BACKEND_SKLEARN))

    def score(self, text, regex_findings=(), locale="pt-BR"):  # pragma: no cover - stub
        raise NotImplementedError(_STUB_MESSAGE.format(name=BACKEND_SKLEARN))


class TransformerClassifier(Classifier):
    """stub do M4: classificador neural com transformers"""

    name = BACKEND_TRANSFORMER
    model_version = "transformer-0.0.0"

    def __init__(self) -> None:
        raise NotImplementedError(_STUB_MESSAGE.format(name=BACKEND_TRANSFORMER))

    def score(self, text, regex_findings=(), locale="pt-BR"):  # pragma: no cover - stub
        raise NotImplementedError(_STUB_MESSAGE.format(name=BACKEND_TRANSFORMER))


_BACKEND_FACTORIES: dict[str, type[Classifier]] = {
    BACKEND_RULES: RulesClassifier,
    BACKEND_SKLEARN: SklearnClassifier,
    BACKEND_TRANSFORMER: TransformerClassifier,
}


def build_classifier(backend: str) -> Classifier:
    """instancia o backend pedido, nome desconhecido levanta ``ValueError``"""
    key = (backend or "").strip().lower()
    concrete = _BACKEND_FACTORIES.get(key)
    if concrete is None:
        raise ValueError(
            f"CLASSIFIER_BACKEND invalido: {backend!r}. "
            f"Valores aceitos: {', '.join(AVAILABLE_BACKENDS)}."
        )
    return concrete()


@lru_cache(maxsize=8)
def get_classifier(backend: str = BACKEND_RULES) -> Classifier:
    """instancia unica, cacheada, do backend ativo"""
    return build_classifier(backend)


def reset_classifier_cache() -> None:
    """limpa o cache de backends, usado pelos testes"""
    get_classifier.cache_clear()


__all__ = [
    "AVAILABLE_BACKENDS",
    "BACKEND_RULES",
    "BACKEND_SKLEARN",
    "BACKEND_TRANSFORMER",
    "RulesClassifier",
    "SklearnClassifier",
    "TransformerClassifier",
    "build_classifier",
    "get_classifier",
    "reset_classifier_cache",
]
