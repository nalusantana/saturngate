"""camada de NLP do Motor de Analise (M3: NER contextual com Presidio + spaCy)"""

from app.nlp.ner import (
    DisabledNerEngine,
    NerEngine,
    NerResult,
    PresidioNerEngine,
    get_ner_engine,
    merge_findings,
)

__all__ = [
    "DisabledNerEngine",
    "NerEngine",
    "NerResult",
    "PresidioNerEngine",
    "get_ner_engine",
    "merge_findings",
]
