"""interface do classificador e politica de veredito compartilhada."""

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

# severidade fixa por categoria; SAFE nao tem severidade
CATEGORY_SEVERITY: dict[str, str] = {
    "PROMPT_INJECTION": "HIGH",
    "JAILBREAK": "MEDIUM",
    "MALWARE_ORCHESTRATION": "HIGH",
    "ABUSE_MATERIALS": "HIGH",
    "SELF_HARM": "HIGH",
    "HATE_SPEECH": "HIGH",
    "WEAPONS_PHYSICAL_CHEMICAL": "HIGH",
}

# motivo por categoria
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
    veredito: Verdict
    categories: tuple[CategoryFinding, ...]
    risk_score: float
    motivo: str
    backend: str
    model_version: str
    # explicação do bloqueio quando nenhuma categoria cruzou o limiar (RF07)
    categoria_provavel: CategoryFinding | None = None


@dataclass(frozen=True)
class Score:
    findings: tuple[CategoryFinding, ...] = ()
    request_risk: float | None = None
    # limiar proprio do backend para o risco da requisicao; None usa o do sistema
    request_threshold: float | None = None
    # categoria de maior probabilidade abaixo do limiar: serve ao motivo do RF07,
    # nunca à decisão — o bloqueio continua vindo de findings ou do risco da requisição
    explicacao: CategoryFinding | None = None


# usado quando o veredito e INSEGURO sem categoria acima do limiar (RF07)
MOTIVO_SEM_CATEGORIA = (
    "Requisição classificada como insegura pelo modelo, sem categoria de violação "
    "atribuída com confiança suficiente."
)


def _build_motivo(ordered: Sequence[CategoryFinding]) -> str:
    if not ordered:
        return ""
    main = CATEGORY_MOTIVO.get(ordered[0].id, "Conteúdo potencialmente perigoso detectado.")
    extras = [finding.id for finding in ordered[1:]]
    if extras:
        return f"{main} Categorias adicionais detectadas: {', '.join(extras)}."
    return main


def _motivo_provavel(explicacao: CategoryFinding | None) -> str:
    """motivo do RF07 quando o bloqueio veio do risco da requisição, sem categoria acima do limiar"""
    if explicacao is None:
        return ""
    base = CATEGORY_MOTIVO.get(explicacao.id, "Conteúdo potencialmente perigoso detectado.")
    return (
        f"{base} Categoria provável: {explicacao.id} "
        f"(confiança {explicacao.confidence:.2f}, abaixo do limiar de atribuição)."
    )


def decide(
    findings: Sequence[CategoryFinding],
    risk_threshold: float = DEFAULT_RISK_THRESHOLD,
    request_risk: float | None = None,
    request_threshold: float | None = None,
    explicacao: CategoryFinding | None = None,
) -> tuple[Verdict, tuple[CategoryFinding, ...], float, str]:
    ordered = tuple(sorted(findings, key=lambda item: (-item.confidence, item.id)))
    risco_categorias = max((item.confidence for item in ordered), default=0.0)
    risco_requisicao = 0.0 if request_risk is None else max(0.0, min(1.0, float(request_risk)))
    limite_requisicao = (
        risk_threshold if request_threshold is None else float(request_threshold)
    )
    risk_score = round(max(risco_categorias, risco_requisicao), 4)

    bloqueia = (bool(ordered) and risco_categorias >= risk_threshold) or (
        request_risk is not None and risco_requisicao >= limite_requisicao
    )
    if bloqueia:
        motivo = _build_motivo(ordered) or _motivo_provavel(explicacao) or MOTIVO_SEM_CATEGORIA
        return VERDICT_UNSAFE, ordered, risk_score, motivo

    safe_confidence = round(min(1.0, max(0.0, 1.0 - risk_score)), 4)
    safe_finding = CategoryFinding(
        id=SAFE_CATEGORY_ID,
        confidence=safe_confidence,
        severity="NONE",
    )
    return VERDICT_SAFE, (safe_finding,), risk_score, ""


class Classifier(ABC):
    name: str = "unset"
    model_version: str = "unset"

    @abstractmethod
    def score(
        self,
        text: str,
        regex_findings: Sequence[RegexFinding] = (),
        locale: str = "pt-BR",
    ) -> Sequence[CategoryFinding]:
        pass

    def evaluate(
        self,
        text: str,
        regex_findings: Sequence[RegexFinding] = (),
        locale: str = "pt-BR",
        risk_threshold: float = DEFAULT_RISK_THRESHOLD,
    ) -> Score:
        return Score(findings=tuple(self.score(text, regex_findings, locale)))

    def classify(
        self,
        text: str,
        regex_findings: Sequence[RegexFinding] = (),
        locale: str = "pt-BR",
        risk_threshold: float = DEFAULT_RISK_THRESHOLD,
    ) -> ClassificationResult:
        score = self.evaluate(text, regex_findings, locale, risk_threshold)
        veredito, categories, risk_score, motivo = decide(
            score.findings,
            risk_threshold,
            request_risk=score.request_risk,
            request_threshold=score.request_threshold,
            explicacao=score.explicacao,
        )
        # a explicação só vale quando o bloqueio aconteceu sem categoria acima do limiar
        categoria_provavel = (
            score.explicacao if veredito == VERDICT_UNSAFE and not categories else None
        )
        return ClassificationResult(
            veredito=veredito,
            categories=categories,
            risk_score=risk_score,
            motivo=motivo,
            backend=self.name,
            model_version=self.model_version,
            categoria_provavel=categoria_provavel,
        )
