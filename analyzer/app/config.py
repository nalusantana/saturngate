"""configuracao do Motor de Analise."""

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
    # instituicoes e termos genericos
    "Tribunal",
    "Uniao",
    "Estado",
    "Municipio",
    "Brasil",
)

# perfil opcional do dominio alvo; NER_ALLOW_LIST substitui esta lista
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
    model_config = SettingsConfigDict(
        case_sensitive=False,
        extra="ignore",
    )

    classifier_backend: str = "rules"
    classifier_model_path: str = ""
    # explicação do RF07 por categoria provável: mediu-se que ela erra nos casos
    # anotados (0 de 5), então fica desligada por padrão — ver harness/relatorios/m4-comparacao.md
    explainer_enabled: bool = False
    # mascaramento contextual quando o veredito e INSEGURO: por padrao o NER nao
    # roda, porque o texto nao segue para o LLM. a flag existe para o A/B medir
    # as duas versoes no mesmo harness -- ver decisao D13 no README
    mask_on_block: bool = False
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
        level = logging.getLevelNamesMapping().get(str(self.log_level).upper())
        return level if isinstance(level, int) else logging.INFO

    @property
    def ner_entity_list(self) -> tuple[str, ...]:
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
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
