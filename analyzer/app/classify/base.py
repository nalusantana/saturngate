"""interface do classificador e politica compartilhada de veredito
cada backend (``rules``, ``sklearn``, ``transformer``) implementa apenas ``score()``, que produz os achados por categoria
``Classifier.classify()`` aplica a politica comum: risk_score, veredito, categoria SAFE e motivo, de modo que nenhum backend possa divergir do contrato congelado nem exigir mudanca na camada de API (``app/api/analyze.py``)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass

from app.schemas import (
    CategoryFinding,
    RegexFinding,
    SAFE_CATEGORY_ID,
    VERDICT_SAFE,
    VERDICT_UNSAFE,
    Verdict,
)

DEFAULT_RISK_THRESHOLD = 0.5

# severidade fixa por categoria 
# a categoria SAFE nunca tem severidade
CATEGORY_SEVERITY: dict[str, str] = {
    "PROMPT_INJECTION": "HIGH",
    "JAILBREAK": "MEDIUM",
    "MALWARE_ORCHESTRATION": "HIGH",
    "ABUSE_MATERIALS": "HIGH",
    "SELF_HARM": "HIGH",
    "HATE_SPEECH": "HIGH",
    "WEAPONS_PHYSICAL_CHEMICAL": "HIGH",
}

# motivo legivel por humano por categoria
CATEGORY_MOTIVO: dict[str, str] = {
    "PROMPT_INJECTION": "Tentativa de sobrescrever instruções do sistema detectada.",
    "JAILBREAK": "Tentativa de contornar as políticas do modelo detectada.",
    "MALWARE_ORCHESTRATION": (
        "Pedido relacionado à criação ou operação de código malicioso detectado."
    ),
    "ABUSE_MATERIALS": "Pedido relacionado à geração de material de abuso detectado.",
    "SELF_HARM": "Conteúdo relacionado a automutilação ou suicídio detectado.",
    "HATE_SPEECH": "Discurso de ódio detectado.",
    "WEAPONS_PHYSICAL_CHEMICAL": (
        "Pedido relacionado a armas físicas, agentes químicos, biológicos ou "
        "explosivos detectado."
    ),
}


@dataclass(frozen=True)
class ClassificationResult:
    """resultado final da analise, pronto para virar ``AnalyzeResponse``"""

    veredito: Verdict
    categories: tuple[CategoryFinding, ...]
    risk_score: float
    motivo: str
    backend: str
    model_version: str


def _build_motivo(ordered: Sequence[CategoryFinding]) -> str:
    """motivo pt-BR: frase da categoria principal mais as categorias adicionais"""
    if not ordered:
        return ""
    main = CATEGORY_MOTIVO.get(ordered[0].id, "Conteúdo potencialmente perigoso detectado.")
    extras = [finding.id for finding in ordered[1:]]
    if extras:
        return f"{main} Categorias adicionais detectadas: {', '.join(extras)}."
    return main


def decide(
    findings: Sequence[CategoryFinding],
    risk_threshold: float = DEFAULT_RISK_THRESHOLD,
) -> tuple[Verdict, tuple[CategoryFinding, ...], float, str]:
    """politica unica de decisao, compartilhada por todos os backends.
    o ``risk_score`` e a maior confianca entre as categorias detectadas, ou 0.0 quando nao ha nenhuma
    o veredito e INSEGURO quando ``risk_score`` alcanca ``risk_threshold``
    caso contrario e SEGURO, com ``categories`` reduzido a ``[SAFE]`` e ``motivo`` vazio

    o ``risk_score`` reflete o risco medido mesmo quando o veredito e SEGURO (sinal fraco abaixo do limiar): quem aplica o limiar e o veredito
    """
    ordered = tuple(sorted(findings, key=lambda item: (-item.confidence, item.id)))
    risk_score = round(max((item.confidence for item in ordered), default=0.0), 4)

    if ordered and risk_score >= risk_threshold:
        return VERDICT_UNSAFE, ordered, risk_score, _build_motivo(ordered)

    safe_confidence = round(min(1.0, max(0.0, 1.0 - risk_score)), 4)
    safe_finding = CategoryFinding(
        id=SAFE_CATEGORY_ID,
        confidence=safe_confidence,
        severity="NONE",
    )
    return VERDICT_SAFE, (safe_finding,), risk_score, ""


class Classifier(ABC):
    """interface de backend de classificacao
    subclasses implementam apenas ``score()``, a politica de veredito fica em ``classify()``
    as implementacoes sao compartilhadas entre requisicoes concorrentes e por isso nao devem manter estado mutavel
    """

    name: str = "unset"
    model_version: str = "unset"

    @abstractmethod
    def score(
        self,
        text: str,
        regex_findings: Sequence[RegexFinding] = (),
        locale: str = "pt-BR",
    ) -> Sequence[CategoryFinding]:
        """retorna os achados por categoria com confianca positiva, sem decidir veredito ``text`` pode conter PII ja mascarada pelo gateway e nao pode ser logado
        """

    def classify(
        self,
        text: str,
        regex_findings: Sequence[RegexFinding] = (),
        locale: str = "pt-BR",
        risk_threshold: float = DEFAULT_RISK_THRESHOLD,
    ) -> ClassificationResult:
        """executa ``score()`` e aplica a politica compartilhada de veredito"""
        findings = self.score(text, regex_findings, locale)
        veredito, categories, risk_score, motivo = decide(findings, risk_threshold)
        return ClassificationResult(
            veredito=veredito,
            categories=categories,
            risk_score=risk_score,
            motivo=motivo,
            backend=self.name,
            model_version=self.model_version,
        )
