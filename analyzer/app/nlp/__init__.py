"""camada de NLP do Motor de Analise (M1: apenas o stub de NER)"""

from app.nlp.ner import (
    DisabledNerEngine,
    NerEngine,
    NerResult,
    PlaceholderNerEngine,
    get_ner_engine,
)

__all__ = [
    "DisabledNerEngine",
    "NerEngine",
    "NerResult",
    "PlaceholderNerEngine",
    "get_ner_engine",
]
