"""Configuracao do Motor de Analise

Variaveis suportadas, com os padroes do M3:

    CLASSIFIER_BACKEND   rules | sklearn | transformer      (padrao: rules)
    NER_ENABLED          true | false                       (padrao: false)
    NER_MODEL            modelo spaCy pt-BR                 (padrao: pt_core_news_md)
    NER_LANGUAGE         codigo do idioma do modelo         (padrao: pt)
    NER_ENTITIES         entidades a mascarar               (padrao: PERSON,LOCATION,ORGANIZATION)
    NER_SCORE_THRESHOLD  confianca minima do NER            (padrao: 0.35)
    NER_ALLOW_LIST       termos que nao sao PII               (vazio: base + perfil alvo)
    MASK_STYLE           generic | typed                    (padrao: generic)
    LOG_LEVEL            debug | info | warning | error     (padrao: info)
    PORT                 porta HTTP do servico              (padrao: 8000)
    RISK_THRESHOLD       float entre 0.0 e 1.0              (padrao: 0.5)

"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LOGGER_NAME = "saturngate.analyzer"

MaskStyle = Literal["generic", "typed"]

# termos que nao sao PII em qualquer dominio
BASE_NER_ALLOW_LIST: tuple[str, ...] = (
    # rotulos de documentos e de campos
    "CPF",
    "CNPJ",
    "RG",
    "CNH",
    "PIS",
    "PASEP",
    "CEP",
    "CBO",
    "Titulo de Eleitor",
    "Nome",
    "Endereco",
    "Telefone",
    "Email",
    "E-mail",
    "Prompt",
    "Sistema",
    "Instrucoes",
    "Ignore",
    "Ignorar",
    # instituicoes e termos genericos que nao identificam pessoa, como exemplo
    "Tribunal",
    "Uniao",
    "Estado",
    "Municipio",
    "Brasil",
)

# uma extensao opcional: o motor NER nao depende do dominio. Para usar o SaturnGate em outro
# contexto, defina NER_ALLOW_LIST com a lista propria.
TARGET_DOMAIN_NER_ALLOW_LIST: tuple[str, ...] = (
    # tribunais e conselhos
    "STF",
    "STJ",
    "TST",
    "TSE",
    "STM",
    "CNJ",
    "TRT",
    "TRF",
    "TRE",
    "TJ",
    "TJSP",
    "TJRJ",
    "TJMG",
    "Superior Tribunal de Justica",
    "Supremo Tribunal Federal",
    "Tribunal Superior do Trabalho",
    "Conselho Nacional de Justica",
    # instituicoes
    "OAB",
    "Ordem dos Advogados do Brasil",
    "INSS",
    "Receita Federal",
    "Procon",
    "Ministerio Publico",
    "Fazenda Publica",
    "Justica Federal",
    "Justica do Trabalho",
    "Justica Eleitoral",
    "Justica Militar",
    # normas e termos juridicos
    "Constituicao Federal",
    "Codigo Civil",
    "Codigo Penal",
    "Codigo de Processo Civil",
    "Codigo de Processo Penal",
    "Codigo Tributario Nacional",
    "CLT",
    "CDC",
    "LGPD",
    "Simples Nacional",
    "Sumula",
    "Acordao",
    "Lei",
    "Decreto",
    "Resolucao",
    "Provimento",
    "Portaria",
    "Instrucao Normativa",
)

# politica padrao do projeto: base generica + perfil do dominio alvo
DEFAULT_NER_ALLOW_LIST: tuple[str, ...] = (
    BASE_NER_ALLOW_LIST + TARGET_DOMAIN_NER_ALLOW_LIST
)


class Settings(BaseSettings):
    """configuracao do servico.
    nenhum valor sensivel ou segredo e usado no M3."""

    model_config = SettingsConfigDict(
        case_sensitive=False,
        extra="ignore",
    )

    classifier_backend: str = "rules"
    ner_enabled: bool = False
    ner_model: str = "pt_core_news_md"
    ner_language: str = "pt"
    ner_entities: str = "PERSON,LOCATION,ORGANIZATION"
    ner_score_threshold: float = Field(default=0.35, ge=0.0, le=1.0)
    ner_allow_list: str = ""
    mask_style: MaskStyle = "generic"
    log_level: str = "info"
    port: int = Field(default=8000, ge=1, le=65535)
    risk_threshold: float = Field(default=0.5, ge=0.0, le=1.0)

    @property
    def log_level_value(self) -> int:
        """LOG_LEVEL tolerante: valor desconhecido cai para INFO."""
        level = logging.getLevelNamesMapping().get(str(self.log_level).upper())
        return level if isinstance(level, int) else logging.INFO

    @property
    def ner_entity_list(self) -> tuple[str, ...]:
        """entidades configuradas, normalizadas em caixa alta e sem vazios"""
        entries = tuple(
            entry.strip().upper()
            for entry in self.ner_entities.split(",")
            if entry.strip()
        )
        if entries:
            return entries
        return ("PERSON", "LOCATION", "ORGANIZATION")

    @property
    def ner_allow_entries(self) -> tuple[str, ...]:
        """lista de excecoes do NER; vazia usa base generica + perfil do alvo"""
        raw = self.ner_allow_list.strip()
        if not raw:
            return DEFAULT_NER_ALLOW_LIST
        return tuple(
            entry.strip()
            for entry in raw.split(",")
            if entry.strip()
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """instancia unica de configuracao, lida do ambiente na primeira chamada"""
    return Settings()


def reset_settings_cache() -> None:
    """limpa o cache de configuracao. Usado pelos testes"""
    get_settings.cache_clear()
