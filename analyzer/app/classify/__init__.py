"""camada de classificacao de conteudo."""

from app.classify.base import (
    CATEGORY_MOTIVO,
    CATEGORY_SEVERITY,
    DEFAULT_RISK_THRESHOLD,
    MOTIVO_SEM_CATEGORIA,
    ClassificationResult,
    Classifier,
    Score,
    decide,
)
from app.classify.registry import (
    AVAILABLE_BACKENDS,
    RulesClassifier,
    TransformerClassifier,
    build_classifier,
    get_classifier,
    reset_classifier_cache,
)

__all__ = [
    "AVAILABLE_BACKENDS",
    "CATEGORY_MOTIVO",
    "CATEGORY_SEVERITY",
    "DEFAULT_RISK_THRESHOLD",
    "MOTIVO_SEM_CATEGORIA",
    "ClassificationResult",
    "Classifier",
    "RulesClassifier",
    "Score",
    "TransformerClassifier",
    "build_classifier",
    "decide",
    "get_classifier",
    "reset_classifier_cache",
]
