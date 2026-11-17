"""rota ``POST /v1/analyze``, ponto de entrada usado pelo Gateway de Seguranca
o texto do prompt nao e logado, nem em caso de erro, o log estruturado emite apenas ``request_id``, veredito, ids de categorias, contagens e latencia
!!ver ``app.main.JsonLogFormatter``, que aplica a lista branca de campos
"""

from __future__ import annotations

import logging
import time

from fastapi import APIRouter, HTTPException, Request, status

from app.config import LOGGER_NAME, Settings
from app.nlp.ner import merge_findings
from app.schemas import AnalyzeRequest, AnalyzeResponse

logger = logging.getLogger(f"{LOGGER_NAME}.api")

router = APIRouter(tags=["analysis"])

INTERNAL_ERROR_DETAIL = (
    "falha interna no motor, nenhum conteudo do prompt foi registrado"
)


def _total_regex_findings(payload: AnalyzeRequest) -> int:
    """soma as contagens de PII fixa reportadas pelo gateway, nunca os valores"""
    return sum(max(0, finding.count) for finding in payload.regex_findings)


@router.post(
    "/v1/analyze",
    response_model=AnalyzeResponse,
    status_code=status.HTTP_200_OK,
    summary="Analisa o prompt higienizado e devolve o veredito de seguranca",
    response_description="Veredito, categorias, risco e prompt higienizado",
)
def analyze(request: Request, payload: AnalyzeRequest) -> AnalyzeResponse:
    """executa classificacao e NER e devolve a resposta do contrato
    endpoint sincrono de proposito: o FastAPI o executa em threadpool, o que evita bloquear o event loop quando os backends de M4 (sklearn/transformer) forem plugados.
    """
    started = time.perf_counter()

    classifier = request.app.state.classifier
    ner_engine = request.app.state.ner
    settings: Settings = request.app.state.settings

    try:
        classification = classifier.classify(
            payload.text,
            regex_findings=payload.regex_findings,
            locale=payload.locale,
            risk_threshold=settings.risk_threshold,
        )
        ner_result = ner_engine.redact(payload.text)
        context_results = [
            ner_engine.redact(context_text) for context_text in payload.context_texts
        ]
    except Exception as exc:  # noqa: BLE001 - barreira de seguranca do servico
        # apenas o tipo do erro e registrado: a mensagem poderia conter conteudo do prompt, como nos erros de validacao que ecoam a entrada
        logger.error(
            "analysis_failed",
            extra={
                "event": "analysis_failed",
                "request_id": payload.request_id,
                "error_type": type(exc).__name__,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=INTERNAL_ERROR_DETAIL,
        ) from exc

    latency_ms = max(0, int(round((time.perf_counter() - started) * 1000)))

    # M1: com o NER desligado, o prompt higienizado e identico ao texto recebido
    prompt_higienizado = ner_result.text
    context_texts_higienizadas = [result.text for result in context_results]
    ner_findings = list(
        merge_findings(
            [ner_result.findings]
            + [result.findings for result in context_results]
        )
    )

    logger.info(
        "analysis_completed",
        extra={
            "event": "analysis_completed",
            "request_id": payload.request_id,
            "veredito": classification.veredito,
            "categories": [finding.id for finding in classification.categories],
            "categories_count": len(classification.categories),
            "risk_score": classification.risk_score,
            "regex_findings_count": _total_regex_findings(payload),
            "ner_findings_count": sum(finding.count for finding in ner_findings),
            "context_texts_count": len(payload.context_texts),
            "analyzer_latency_ms": latency_ms,
            "model_version": classification.model_version,
            "ner_model_version": ner_engine.model_version,
        },
    )

    return AnalyzeResponse(
        request_id=payload.request_id,
        veredito=classification.veredito,
        prompt_higienizado=prompt_higienizado,
        context_texts_higienizadas=context_texts_higienizadas,
        categories=list(classification.categories),
        categoria_provavel=classification.categoria_provavel,
        risk_score=classification.risk_score,
        motivo=classification.motivo,
        ner_findings=ner_findings,
        model_version=classification.model_version,
        analyzer_latency_ms=latency_ms,
    )
