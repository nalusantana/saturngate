"""stub do motor de NER, previsto para o marco M3
a interface ja esta definida e estavel para que o M3 (spaCy/Presidio ou equivalente) entre sem alterar a camada de API nem o contrato com o gateway
no M1: ``NER_ENABLED=false`` (padrao) seleciona ``DisabledNerEngine``, que devolve o texto exatamente como recebido e nenhum achado, portanto
``prompt_higienizado`` e identico ao ``text`` enviado pelo gateway
com ``NER_ENABLED=true`` o servico falha na inicializacao, o que e preferivel a aceitar a flag e nao proteger nada em silencio
nenhum achado carrega o valor original do dado sensivel, apenas ``entity_type`` e ``count``
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.config import Settings, get_settings
from app.schemas import NerFinding

NER_STUB_MODEL_VERSION = "ner-stub-0.0.0"

_PLACEHOLDER_MESSAGE = (
    "NER_ENABLED=true, mas o motor de NER ainda nao esta implementado (marco M3). "
    "Mantenha NER_ENABLED=false no M1."
)


@dataclass(frozen=True)
class NerResult:
    """saida do NER texto higienizado e achados agregados, sem valores originais"""

    text: str
    findings: tuple[NerFinding, ...] = field(default_factory=tuple)


class NerEngine(ABC):
    """interface do motor de NER
    as implementacoes devem ser puras e deterministicas, mesma entrada, mesma saida, sem efeitos colaterais, o que mantem os testes e o contrato reproduziveis
    """

    name: str = "unset"
    model_version: str = NER_STUB_MODEL_VERSION
    enabled: bool = False
    mask_style: str = "generic"

    @abstractmethod
    def redact(self, text: str) -> NerResult:
        """retorna o texto higienizado e os achados agregados
        o texto recebido pode conter PII e nao pode ser logado nem persistido
        """

    def __repr__(self) -> str:  # pragma: no cover - conveniencia de debug
        return (
            f"<{type(self).__name__} name={self.name!r} enabled={self.enabled} "
            f"model_version={self.model_version!r}>"
        )


class DisabledNerEngine(NerEngine):
    """M1: NER desligado. O texto passa intacto e nenhum achado e emitido"""

    name = "disabled"
    model_version = NER_STUB_MODEL_VERSION
    enabled = False

    def __init__(self, mask_style: str = "generic") -> None:
        self.mask_style = mask_style

    def redact(self, text: str) -> NerResult:
        return NerResult(text=text, findings=())


class PlaceholderNerEngine(NerEngine):
    """stub do M3: interface pronta, implementacao pendente"""

    name = "placeholder"
    model_version = NER_STUB_MODEL_VERSION
    enabled = True

    def __init__(self, mask_style: str = "generic") -> None:
        self.mask_style = mask_style

    def redact(self, text: str) -> NerResult:
        raise NotImplementedError(_PLACEHOLDER_MESSAGE)


def get_ner_engine(settings: Settings | None = None) -> NerEngine:
    """retorna o motor de NER adequado a configuracao corrente"""
    config = settings if settings is not None else get_settings()
    if not config.ner_enabled:
        return DisabledNerEngine(mask_style=config.mask_style)
    raise NotImplementedError(_PLACEHOLDER_MESSAGE)
