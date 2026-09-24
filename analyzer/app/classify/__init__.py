"""camada de classificacao de conteudo"""

from app.classify.base import (
    CATEGORY_MOTIVO,
    CATEGORY_SEVERITY,
    DEFAULT_RISK_THRESHOLD,
    ClassificationResult,
    Classifier,
    decide,
)
from app.classify.registry import (
    AVAILABLE_BACKENDS,
    RulesClassifier,
    SklearnClassifier,
    TransformerClassifier,
    get_classifier,
    reset_classifier_cache,
)

__all__ = [
    "AVAILABLE_BACKENDS",
    "CATEGORY_MOTIVO",
    "CATEGORY_SEVERITY",
    "DEFAULT_RISK_THRESHOLD",
    "ClassificationResult",
    "Classifier",
    "RulesClassifier",
    "SklearnClassifier",
    "TransformerClassifier",
    "decide",
    "get_classifier",
    "reset_classifier_cache",
]
