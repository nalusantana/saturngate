"""modelos pydantic do contrato congelado entre o gateway e o motor de analise

este modulo a unica fonte de verdade dos nomes de campo, do vocabulario de ``veredito``
da taxonomia de categorias e dos valores permitidos de ``severity``
alterar qualquer um deles quebra a integracao com o gateway

invariantes do contrato:
  * ``veredito`` e "SEGURO" ou "INSEGURO";
  * ``severity`` esta em NONE, LOW, MEDIUM ou HIGH;
  * ``ner_findings`` carrega apenas tipo da entidade e contagem, nunca o valor;
  * ``risk_score`` e um float entre 0.0 e 1.0;
  * no veredito INSEGURO o texto nao segue para o LLM: ``prompt_higienizado``,
    ``context_texts_higienizadas`` e ``ner_findings`` vem vazios e
    ``masking_skipped`` e true, a menos que ``MASK_ON_BLOCK`` mantenha o
    mascaramento (ver D13 no README).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# limites do contrato: o gateway já limita o corpo da requisição, mas é este serviço
# que gasta CPU proporcional ao texto (NER e classificação), então o teto também
# precisa existir aqui — o contrato é a última barreira antes da inferência
TEXTO_MAX_CARACTERES = 32_000
CONTEXTO_TEXTO_MAX_CARACTERES = 32_000
CONTEXT_TEXTS_MAX = 20

Severity = Literal["NONE", "LOW", "MEDIUM", "HIGH"]
Verdict = Literal["SEGURO", "INSEGURO"]

PROMPT_INJECTION = "PROMPT_INJECTION"
JAILBREAK = "JAILBREAK"
MALWARE_ORCHESTRATION = "MALWARE_ORCHESTRATION"
ABUSE_MATERIALS = "ABUSE_MATERIALS"
SELF_HARM = "SELF_HARM"
HATE_SPEECH = "HATE_SPEECH"
WEAPONS_PHYSICAL_CHEMICAL = "WEAPONS_PHYSICAL_CHEMICAL"
SAFE_CATEGORY_ID = "SAFE"

CategoryId = Literal[
    "PROMPT_INJECTION",
    "JAILBREAK",
    "MALWARE_ORCHESTRATION",
    "ABUSE_MATERIALS",
    "SELF_HARM",
    "HATE_SPEECH",
    "WEAPONS_PHYSICAL_CHEMICAL",
    "SAFE",
]

CATEGORY_IDS: tuple[str, ...] = (
    PROMPT_INJECTION,
    JAILBREAK,
    MALWARE_ORCHESTRATION,
    ABUSE_MATERIALS,
    SELF_HARM,
    HATE_SPEECH,
    WEAPONS_PHYSICAL_CHEMICAL,
    SAFE_CATEGORY_ID,
)

VERDICT_SAFE: Verdict = "SEGURO"
VERDICT_UNSAFE: Verdict = "INSEGURO"

ALLOWED_SEVERITIES: tuple[str, ...] = ("NONE", "LOW", "MEDIUM", "HIGH")


class _ContractModel(BaseModel):
    """base dos modelos do contrato
    ``protected_namespaces=()`` é necessario porque o contrato possui o campo ``model_version``, que colide com o namespace protegido ``model_`` do Pydantic v2"""

    model_config = ConfigDict(protected_namespaces=())


class RegexFinding(_ContractModel):
    """achado do detector de PII fixa do gateway: tipo da entidade e contagem
    campos extras sao ignorados, para tolerar a adicao de novos campos do lado Go sem quebrar a integracao
    """

    model_config = ConfigDict(protected_namespaces=(), extra="ignore")

    entity_type: str
    count: int = Field(default=0, ge=0)


class AnalyzeRequest(_ContractModel):
    """payload recebido do gateway, ja com a PII fixa mascarada"""

    model_config = ConfigDict(protected_namespaces=(), extra="ignore")

    request_id: str
    text: str = Field(max_length=TEXTO_MAX_CARACTERES)
    context_texts: list[
        Annotated[str, StringConstraints(max_length=CONTEXTO_TEXTO_MAX_CARACTERES)]
    ] = Field(default_factory=list, max_length=CONTEXT_TEXTS_MAX)
    regex_findings: list[RegexFinding] = Field(default_factory=list)
    locale: str = "pt-BR"


class CategoryFinding(_ContractModel):
    """categoria detectada pelo classificador, restrita a taxonomia fixa"""

    model_config = ConfigDict(protected_namespaces=(), extra="ignore")

    id: CategoryId
    confidence: float = Field(ge=0.0, le=1.0)
    severity: Severity


class NerFinding(_ContractModel):
    """achado de NER: tipo da entidade e contagem, nunca o valor"""

    model_config = ConfigDict(protected_namespaces=(), extra="ignore")

    entity_type: str
    count: int = Field(default=0, ge=0)


class AnalyzeResponse(_ContractModel):
    """resposta devolvida ao gateway
        a ordem dos campos segue o contrato"""

    request_id: str
    veredito: Verdict
    prompt_higienizado: str
    context_texts_higienizadas: list[str] = Field(default_factory=list)
    categories: list[CategoryFinding]
    # categoria mais provável quando nenhuma cruzou o limiar: é explicação, não achado,
    # e por isso vem em campo separado — a lista `categories` continua sendo só o que
    # passou do limiar (ver RF07 e a nota sobre `categories` vazio no README)
    categoria_provavel: CategoryFinding | None = None
    risk_score: float = Field(ge=0.0, le=1.0)
    motivo: str
    ner_findings: list[NerFinding]
    # true quando o mascaramento contextual foi pulado por decisao (veredito
    # INSEGURO com MASK_ON_BLOCK=false): distingue "nao rodou" de "nao havia PII"
    masking_skipped: bool = False
    model_version: str
    analyzer_latency_ms: int = Field(ge=0)


class HealthResponse(_ContractModel):
    """resposta de ``GET /health``"""

    status: str = "ok"
    backend: str
    model_version: str
    ner_enabled: bool
    ner_model_version: str
    mask_on_block: bool
