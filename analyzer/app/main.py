"""app FastAPI, /health e log JSON em lista branca."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import router as analyze_router
from app.classify.registry import get_classifier
from app.config import LOGGER_NAME, Settings, get_settings
from app.nlp.ner import get_ner_engine
from app.schemas import HealthResponse

SERVICE_NAME = "saturngate-analyzer"
SERVICE_VERSION = "0.1.0"

# whitelist do log: nada fora daqui e serializado
LOG_EXTRA_KEYS: tuple[str, ...] = (
    "event",
    "request_id",
    "veredito",
    "categories",
    "categories_count",
    "risk_score",
    "regex_findings_count",
    "ner_findings_count",
    "masking_skipped",
    "context_texts_count",
    "analyzer_latency_ms",
    "model_version",
    "ner_model_version",
    "backend",
    "error_type",
    "method",
    "path",
    "status_code",
)


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": SERVICE_NAME,
            "logger": record.name,
            "message": record.getMessage(),
        }

        for key in LOG_EXTRA_KEYS:
            if key in record.__dict__:
                payload[key] = record.__dict__[key]

        if record.exc_info and record.exc_info[0] is not None:
            payload["error_type"] = record.exc_info[0].__name__

        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)

    handler = next(
        (
            existing
            for existing in logger.handlers
            if getattr(existing, "saturngate_json", False)
        ),
        None,
    )
    if handler is None:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonLogFormatter())
        handler.saturngate_json = True  # type: ignore[attr-defined]
        logger.addHandler(handler)

    handler.setLevel(level)
    # propaga para o root; nenhum handler no root, para nao duplicar linha
    logger.propagate = True
    return logger


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else get_settings()
    logger = configure_logging(settings.log_level_value)

    # resolvidos no startup: backend ou NER invalidos quebram aqui, e nao na primeira requisicao
    classifier = get_classifier(
        settings.classifier_backend,
        settings.classifier_model_path or None,
        settings.explainer_enabled,
    )
    ner_engine = get_ner_engine(settings)

    application = FastAPI(
        title="SaturnGate - Motor de Analise",
        description=(
            "Middleware de guardrails: classifica o prompt higienizado enviado "
            "pelo Gateway de Seguranca e devolve veredito SEGURO/INSEGURO."
        ),
        version=SERVICE_VERSION,
    )
    application.state.settings = settings
    application.state.classifier = classifier
    application.state.ner = ner_engine
    application.state.logger = logger

    application.include_router(analyze_router)

    @application.get(
        "/health",
        response_model=HealthResponse,
        summary="Healthcheck do Motor de Analise",
    )
    def health(request: Request) -> HealthResponse:
        state = request.app.state
        return HealthResponse(
            status="ok",
            backend=state.classifier.name,
            model_version=state.classifier.model_version,
            ner_enabled=bool(state.ner.enabled),
            ner_model_version=state.ner.model_version,
            mask_on_block=settings.mask_on_block,
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        safe_errors = [
            {
                "loc": [str(part) for part in error.get("loc", ())],
                "msg": str(error.get("msg", "")),
                "type": str(error.get("type", "")),
            }
            for error in exc.errors()
        ]
        logger.warning(
            "request_validation_failed",
            extra={
                "event": "request_validation_failed",
                "error_type": "RequestValidationError",
                "method": request.method,
                "path": request.url.path,
                "status_code": 422,
            },
        )
        return JSONResponse(status_code=422, content={"detail": safe_errors})

    @application.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "unhandled_error",
            extra={
                "event": "unhandled_error",
                "error_type": type(exc).__name__,
                "method": request.method,
                "path": request.url.path,
                "status_code": 500,
            },
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Erro interno no Motor de Analise."},
        )

    logger.info(
        "service_started",
        extra={
            "event": "service_started",
            "backend": classifier.name,
            "model_version": classifier.model_version,
            "ner_model_version": ner_engine.model_version,
        },
    )
    return application


app = create_app()
