"""Configuracao do Motor de Analise

Variaveis suportadas, com os padroes do M1:

    CLASSIFIER_BACKEND  rules | sklearn | transformer      (padrao: rules)
    NER_ENABLED         true | false                       (padrao: false)
    MASK_STYLE          generic | token | partial          (padrao: generic)
    LOG_LEVEL           debug | info | warning | error     (padrao: info)
    PORT                porta HTTP do servico              (padrao: 8000)
    RISK_THRESHOLD      float entre 0.0 e 1.0              (padrao: 0.5)
"""

from __future__ import annotations

import logging
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LOGGER_NAME = "saturngate.analyzer"


class Settings(BaseSettings):
    """configuracao do servico. 
        nenhum valor sensivel ou segredo é usado no M1."""

    model_config = SettingsConfigDict(
        case_sensitive=False,
        extra="ignore",
    )

    classifier_backend: str = "rules"
    ner_enabled: bool = False
    mask_style: str = "generic"
    log_level: str = "info"
    port: int = Field(default=8000, ge=1, le=65535)
    risk_threshold: float = Field(default=0.5, ge=0.0, le=1.0)

    @property
    def log_level_value(self) -> int:
        """LOG_LEVEL tolerante: valor desconhecido cai para INFO."""
        level = logging.getLevelNamesMapping().get(str(self.log_level).upper())
        return level if isinstance(level, int) else logging.INFO


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """instancia unica de configuracao, lida do ambiente na primeira chamada"""
    return Settings()


def reset_settings_cache() -> None:
    """limpa o cache de configuracao. Usado pelos testes"""
    get_settings.cache_clear()
