"""Motor de NER do M3: mascaramento contextual com Presidio + spaCy pt-BR.

O Gateway de Seguranca ja mascarou a PII de formato fixo (CPF, CNPJ, e-mail e
telefone) por regex. Este modulo cobre o que depende de contexto: nomes de
pessoas, cidades/enderecos e razoes sociais.

O motor e **generico**: o dominio juridico/contabil e apenas um exemplo de
aplicacao do middleware, nao uma dependencia do SaturnGate. O nucleo usa por
padrao apenas a base generica (rotulos, siglas de documentos, verbos de comando);
o Motor de Analise, via ``Settings``, compoe base + perfil do exemplo
juridico/contabil quando ``NER_ALLOW_LIST`` esta vazio. Para outro contexto, a
variavel substitui a lista.

Decisoes de implementacao:

* o motor e deterministico e puro: a mesma entrada produz a mesma saida, sem
  guardar o texto recebido;
* nenhum achado carrega o valor original, apenas ``entity_type`` e ``count``;
* referencias publicas e rotulos que nao sao PII ficam de fora. O modelo spaCy
  classifica como entidade tanto o STJ quanto o rotulo "CPF"; mascarar isso
  degradaria a resposta do LLM sem ganho de privacidade. A lista e configuravel
  por ``NER_ALLOW_LIST``; a supressao de nomes de leis/artigos e parte do perfil
  do alvo (``legal_terms``), nao do nucleo generico;
* nome de pessoa exige ao menos duas palavras, ou um marcador de papel/titulo.
  O marcador nao e juridico: vale "cliente Joao", "Dr. Joao", "paciente Joao",
  "aluno Joao", "funcionario Joao", "gerente Joao", entre outros. O modelo marca
  verbos isolados ("Ignore") e rotulos ("CPF") como PERSON; sem a regra, o
  mascaramento comeria o texto util;
* sobreposicoes sao resolvidas pelo maior intervalo, para que "Joao Silva" seja
  mascarado por inteiro quando o modelo tambem marcar "Joao";
* com ``MASK_STYLE=typed`` o marcador identifica o tipo (``[PERSON_1]``), no
  mesmo formato que o Gateway usa para ``[CPF_1]``.

Limitacao conhecida (decisao D10): o Gateway envia ao Motor de Analise apenas a
ultima mensagem do usuario. As mensagens anteriores do historico continuam
recebendo somente o mascaramento por regex.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass
from importlib import metadata as importlib_metadata
from typing import Any, Sequence

from app.config import BASE_NER_ALLOW_LIST, Settings, get_settings
from app.schemas import NerFinding

NER_LANGUAGE = "pt"
NER_DISABLED_MODEL_VERSION = "disabled"
SUPPORTED_NER_ENTITIES: tuple[str, ...] = ("PERSON", "LOCATION", "ORGANIZATION")

_PRESIDIO_PACKAGE = "presidio-analyzer"
_DEFAULT_ENTITIES: tuple[str, ...] = ("PERSON", "LOCATION", "ORGANIZATION")
_ENTITY_ORDER: tuple[str, ...] = ("PERSON", "LOCATION", "ORGANIZATION")
_MASK_STYLES: tuple[str, ...] = ("generic", "typed")

# marcadores de ofuscacao ja aplicados pelo Gateway; nenhum deles pode ser
# mascarado de novo, o que duplicaria o marcador e perderia a rastreabilidade
_PLACEHOLDER_RE = re.compile(r"\[(?:Dado Oculto|[A-Z][A-Z0-9_]*_\d+)\]")

# preposicoes e artigos que o modelo as vezes inclui no inicio do intervalo
_LEADING_STOPWORDS_RE = re.compile(
    r"(?i)(?:de|da|do|das|dos|em|no|na|nos|nas|para|por|com|entre|sobre|"
    r"ao|aos|a|o|as|os)\s+"
)
_TRAILING_PUNCTUATION = set(".,;:!?)]}\"'")
_LEADING_PUNCTUATION = set("([{\"'")

# siglas institucionais curtas; "RECIFE" e "CURITIBA" nao entram porque o
# limite de tamanho e cinco e o intervalo nao pode conter espaco
_ACRONYM_RE = re.compile(r"[A-Z0-9][A-Z0-9./-]{0,4}")

# o modelo pt-BR marca verbos isolados no imperativo ("Ignore") e rotulos
# ("CPF") como PERSON. Um nome de pessoa tem ao menos duas palavras, ou vem
# precedido de um papel/titulo. A lista e de dominio geral, nao juridica.
_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
_PERSON_MARKERS: tuple[str, ...] = (
    # titulos
    "sr",
    "sra",
    "dr",
    "dra",
    "prof",
    "profa",
    "dom",
    "dona",
    "senhor",
    "senhora",
    # papeis de cliente, paciente, aluno e afins
    "cliente",
    "clientes",
    "paciente",
    "pacientes",
    "aluno",
    "aluna",
    "professor",
    "professora",
    "funcionario",
    "funcionaria",
    "colaborador",
    "colaboradora",
    "usuario",
    "usuaria",
    "titular",
    "beneficiario",
    "beneficiaria",
    "segurado",
    "segurada",
    "correntista",
    "hospede",
    "passageiro",
    "passageira",
    "morador",
    "moradora",
    "solicitante",
    "requerente",
    "interessado",
    "interessada",
    "representante",
    "procurador",
    "procuradora",
    "dependente",
    "empregado",
    "empregada",
    "prestador",
    "prestadora",
    "comprador",
    "compradora",
    "vendedor",
    "vendedora",
    "locatario",
    "locataria",
    "locador",
    "locadora",
    "avalista",
    "fiador",
    "fiadora",
    "devedor",
    "devedora",
    "credor",
    "credora",
    "contato",
    "responsavel",
    "socio",
    "socia",
    "diretor",
    "diretora",
    "gerente",
    "coordenador",
    "coordenadora",
    "medico",
    "medica",
    "engenheiro",
    "engenheira",
    "advogado",
    "advogada",
    # papeis processuais, eleitorais e de consumo
    "reu",
    "re",
    "autor",
    "autora",
    "testemunha",
    "candidato",
    "candidata",
    "eleitor",
    "eleitora",
    "contribuinte",
    "consumidor",
    "consumidora",
    "investidor",
    "investidora",
    "acionista",
    "sindico",
    "sindica",
    "inquilino",
    "inquilina",
    "proprietario",
    "proprietaria",
    "tutor",
    "tutora",
)
_PERSON_MARKER_RE = re.compile(
    r"(?:^|[\s(])(?:" + "|".join(_PERSON_MARKERS) + r")\.?\s+$"
)

# Perfil do exemplo juridico/contabil: nomes de leis e artigos nao sao PII.
# Nao e uma regra do nucleo; em outro dominio, o que vale e a allow-list.
_LEGAL_MARKERS: tuple[str, ...] = (
    "lei",
    "decreto",
    "resolucao",
    "provimento",
    "portaria",
    "sumula",
    "emenda",
    "medida provisoria",
    "artigo",
    "art",
    "codigo",
    "constituicao",
    "instrucao normativa",
)

_LEGAL_PREFIX_RE = re.compile(
    r"(?:^|[\s(])(?:"
    + "|".join(re.escape(marker) for marker in _LEGAL_MARKERS)
    + r")\.?\s+(?:n[ºo°.]?\s*)?(?:[\d.,/º°-]+\s*)?$"
)


@dataclass(frozen=True)
class NerResult:
    """saida do NER: texto higienizado e achados agregados, sem valores originais"""

    text: str
    findings: tuple[NerFinding, ...] = ()


@dataclass(frozen=True)
class _Span:
    """intervalo aceito, ja normalizado e sem sobreposicao"""

    start: int
    end: int
    entity_type: str
    score: float


class NerEngine(ABC):
    """interface do motor de NER.

    as implementacoes devem ser puras e deterministicas: mesma entrada, mesma
    saida, sem efeitos colaterais, o que mantem testes e contrato reproduziveis.
    """

    name: str = "unset"
    model_version: str = NER_DISABLED_MODEL_VERSION
    enabled: bool = False
    mask_style: str = "generic"

    @abstractmethod
    def redact(self, text: str) -> NerResult:
        """retorna o texto higienizado e os achados agregados.

        o texto recebido pode conter PII e nao pode ser logado nem persistido.
        """

    def __repr__(self) -> str:  # pragma: no cover - conveniencia de debug
        return (
            f"<{type(self).__name__} name={self.name!r} enabled={self.enabled} "
            f"model_version={self.model_version!r}>"
        )


class DisabledNerEngine(NerEngine):
    """NER desligado: o texto passa intacto e nenhum achado e emitido"""

    name = "disabled"
    model_version = NER_DISABLED_MODEL_VERSION
    enabled = False

    def __init__(self, mask_style: str = "generic") -> None:
        if mask_style not in _MASK_STYLES:
            raise ValueError(f"MASK_STYLE invalido: {mask_style!r}")
        self.mask_style = mask_style

    def redact(self, text: str) -> NerResult:
        return NerResult(text=text)


class PresidioNerEngine(NerEngine):
    """NER contextual com Presidio e um modelo spaCy pt-BR"""

    name = "presidio"
    enabled = True

    def __init__(
        self,
        *,
        model_name: str = "pt_core_news_md",
        language: str = NER_LANGUAGE,
        score_threshold: float = 0.35,
        entities: Sequence[str] = _DEFAULT_ENTITIES,
        allow_list: Sequence[str] = BASE_NER_ALLOW_LIST,
        mask_style: str = "generic",
        legal_terms: bool = False,
        analyzer: Any | None = None,
    ) -> None:
        if mask_style not in _MASK_STYLES:
            raise ValueError(f"MASK_STYLE invalido: {mask_style!r}")
        if not 0.0 <= score_threshold <= 1.0:
            raise ValueError("NER_SCORE_THRESHOLD deve estar entre 0.0 e 1.0")

        normalized_entities = tuple(
            entity.strip().upper() for entity in entities if entity.strip()
        )
        unknown = set(normalized_entities) - set(SUPPORTED_NER_ENTITIES)
        if not normalized_entities:
            raise ValueError("NER_ENTITIES nao pode ser vazio")
        if unknown:
            raise ValueError(
                "NER_ENTITIES invalido: "
                f"{', '.join(sorted(unknown))}. "
                f"Aceitos: {', '.join(SUPPORTED_NER_ENTITIES)}."
            )

        self.model_name = model_name
        self.language = language
        self.score_threshold = score_threshold
        self.entities = normalized_entities
        self.mask_style = mask_style
        self.legal_terms = bool(legal_terms)
        self.allow_list = tuple(
            _normalize(entry).strip() for entry in allow_list if entry.strip()
        )
        self.model_version = _model_version(model_name)
        self._lock = threading.Lock()
        self._analyzer = (
            analyzer
            if analyzer is not None
            else _build_presidio_analyzer(model_name, language)
        )

    def redact(self, text: str) -> NerResult:
        if not text or not text.strip():
            return NerResult(text=text)

        # o AnalyzerEngine do Presidio nao documenta seguranca para uso
        # concorrente; o endpoint sincrono do FastAPI roda em threadpool, entao
        # a serializacao aqui evita corrida entre requisicoes
        with self._lock:
            results = self._analyzer.analyze(
                text=text,
                language=self.language,
                entities=list(self.entities),
                score_threshold=self.score_threshold,
            )

        spans = _select_spans(
            text,
            results or (),
            entities=self.entities,
            score_threshold=self.score_threshold,
            allow_list=self.allow_list,
            legal_terms=self.legal_terms,
        )
        if not spans:
            return NerResult(text=text)

        parts: list[str] = []
        counts: Counter[str] = Counter()
        sequence: Counter[str] = Counter()
        cursor = 0

        for span in spans:
            parts.append(text[cursor : span.start])
            sequence[span.entity_type] += 1
            counts[span.entity_type] += 1
            parts.append(_placeholder(span.entity_type, sequence[span.entity_type], self.mask_style))
            cursor = span.end

        parts.append(text[cursor:])
        findings = tuple(
            NerFinding(entity_type=entity_type, count=counts[entity_type])
            for entity_type in _ordered_entity_types(counts)
        )
        return NerResult(text="".join(parts), findings=findings)


def _build_presidio_analyzer(model_name: str, language: str):
    """constroi o AnalyzerEngine; falha no startup se o modelo nao estiver instalado"""
    try:
        import spacy
        from presidio_analyzer import AnalyzerEngine
        from presidio_analyzer.nlp_engine import NlpEngineProvider
    except ImportError as exc:  # pragma: no cover - depende do ambiente
        raise RuntimeError(
            "NER_ENABLED=true exige presidio-analyzer e spacy instalados; "
            "instale as dependencias de analyzer/requirements.txt"
        ) from exc

    if not spacy.util.is_package(model_name):
        raise RuntimeError(
            f"modelo spaCy {model_name!r} nao instalado; "
            "instale o modelo pt-BR ou use NER_ENABLED=false"
        )

    configuration = {
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": language, "model_name": model_name}],
    }
    provider = NlpEngineProvider(nlp_configuration=configuration)
    nlp_engine = provider.create_engine()
    return AnalyzerEngine(nlp_engine=nlp_engine, supported_languages=[language])


def _model_version(model_name: str) -> str:
    try:
        version = importlib_metadata.version(_PRESIDIO_PACKAGE)
    except importlib_metadata.PackageNotFoundError:  # pragma: no cover
        version = "unknown"
    return f"presidio-{version}+{model_name}"


def _normalize(text: str) -> str:
    """minusculas sem acento, para comparar termos e prefixos juridicos"""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _trim_span(text: str, start: int, end: int) -> tuple[int, int]:
    """remove pontuacao e preposicoes das bordas do intervalo"""
    while start < end and (text[start].isspace() or text[start] in _LEADING_PUNCTUATION):
        start += 1
    while end > start and (text[end - 1].isspace() or text[end - 1] in _TRAILING_PUNCTUATION):
        end -= 1

    while start < end:
        match = _LEADING_STOPWORDS_RE.match(text, start, end)
        if match is None:
            break
        start = match.end()
        while start < end and text[start].isspace():
            start += 1

    return start, end


def _looks_like_acronym(chunk: str) -> bool:
    """sigla curta sem espaco; evita mascarar STJ, TJSP, OAB e INSS"""
    compact = chunk.strip()
    return " " not in compact and _ACRONYM_RE.fullmatch(compact) is not None


def _looks_like_person_name(chunk: str, text: str, start: int) -> bool:
    """nome de pessoa tem ao menos duas palavras, ou um marcador antes"""
    if len(_WORD_RE.findall(chunk)) >= 2:
        return True
    prefix = _normalize(text[max(0, start - 30) : start])
    return _PERSON_MARKER_RE.search(prefix) is not None


def _is_allowlisted(chunk: str, allow_list: Sequence[str]) -> bool:
    normalized = _normalize(chunk).strip()
    if not normalized:
        return False
    return any(
        normalized == entry or normalized.startswith(entry + " ")
        for entry in allow_list
    )


def _is_legal_reference(chunk: str) -> bool:
    normalized = _normalize(chunk).strip()
    return any(
        normalized == marker or normalized.startswith(marker + " ")
        for marker in _LEGAL_MARKERS
    )


def _has_legal_prefix(text: str, start: int) -> bool:
    """detecta 'Lei Maria da Penha' e 'Sumula 331': o nome nao e PII ali"""
    prefix = _normalize(text[max(0, start - 60) : start])
    return _LEGAL_PREFIX_RE.search(prefix) is not None


def _intersects_placeholder(start: int, end: int, placeholders: Sequence[tuple[int, int]]) -> bool:
    return any(start < placeholder_end and end > placeholder_start for placeholder_start, placeholder_end in placeholders)


def _select_spans(
    text: str,
    results: Sequence[Any],
    *,
    entities: Sequence[str],
    score_threshold: float,
    allow_list: Sequence[str],
    legal_terms: bool,
) -> tuple[_Span, ...]:
    """filtra, normaliza e resolve sobreposicoes dos achados do Presidio"""
    placeholders = [
        (match.start(), match.end()) for match in _PLACEHOLDER_RE.finditer(text)
    ]
    candidates: list[_Span] = []

    for result in results:
        entity_type = str(getattr(result, "entity_type", "") or "")
        if entity_type not in entities:
            continue
        try:
            score = float(getattr(result, "score", 0.0))
            start = int(getattr(result, "start", 0))
            end = int(getattr(result, "end", 0))
        except (TypeError, ValueError):  # pragma: no cover - defesa
            continue
        if score < score_threshold:
            continue
        if not 0 <= start < end <= len(text):
            continue

        start, end = _trim_span(text, start, end)
        if end <= start:
            continue

        chunk = text[start:end]
        if not any(char.isalpha() for char in chunk):
            continue
        if _intersects_placeholder(start, end, placeholders):
            continue
        if _is_allowlisted(chunk, allow_list):
            continue
        if entity_type == "PERSON" and not _looks_like_person_name(chunk, text, start):
            continue
        if entity_type in ("LOCATION", "ORGANIZATION") and _looks_like_acronym(chunk):
            continue
        if legal_terms and (
            _is_legal_reference(chunk) or _has_legal_prefix(text, start)
        ):
            continue

        candidates.append(_Span(start=start, end=end, entity_type=entity_type, score=score))

    if not candidates:
        return ()

    # agrupa intervalos que se sobrepoem e fica com o maior de cada grupo; assim
    # "Joao Silva" vence "Joao" e nenhum trecho fica parcialmente mascarado
    candidates.sort(key=lambda span: (span.start, -(span.end - span.start), -span.score))
    selected: list[_Span] = []
    cluster: list[_Span] = []
    cluster_end = -1

    for candidate in candidates:
        if cluster and candidate.start >= cluster_end:
            selected.append(_longest(cluster))
            cluster = []
            cluster_end = -1
        cluster.append(candidate)
        cluster_end = max(cluster_end, candidate.end)

    if cluster:
        selected.append(_longest(cluster))

    selected.sort(key=lambda span: span.start)
    return tuple(selected)


def _longest(cluster: Sequence[_Span]) -> _Span:
    return max(cluster, key=lambda span: (span.end - span.start, span.score))


def _placeholder(entity_type: str, index: int, mask_style: str) -> str:
    if mask_style == "typed":
        return f"[{entity_type}_{index}]"
    return "[Dado Oculto]"


def _ordered_entity_types(counts: Counter[str]) -> tuple[str, ...]:
    known = tuple(entity for entity in _ENTITY_ORDER if counts[entity] > 0)
    extra = tuple(sorted(entity for entity in counts if entity not in _ENTITY_ORDER))
    return known + extra


def merge_findings(groups: Sequence[Sequence[NerFinding]]) -> tuple[NerFinding, ...]:
    """agrega achados de varios textos, sem valores e em ordem deterministica"""
    counts: Counter[str] = Counter()
    for group in groups:
        for finding in group:
            counts[finding.entity_type] += finding.count
    return tuple(
        NerFinding(entity_type=entity_type, count=counts[entity_type])
        for entity_type in _ordered_entity_types(counts)
    )


def get_ner_engine(settings: Settings | None = None) -> NerEngine:
    """retorna o motor de NER adequado a configuracao corrente"""
    config = settings if settings is not None else get_settings()

    if not config.ner_enabled:
        return DisabledNerEngine(mask_style=config.mask_style)

    unknown = set(config.ner_entity_list) - set(SUPPORTED_NER_ENTITIES)
    if unknown:
        raise ValueError(
            "NER_ENTITIES invalido: "
            f"{', '.join(sorted(unknown))}. "
            f"Aceitos: {', '.join(SUPPORTED_NER_ENTITIES)}."
        )

    return PresidioNerEngine(
        model_name=config.ner_model,
        language=config.ner_language,
        score_threshold=config.ner_score_threshold,
        entities=config.ner_entity_list,
        allow_list=config.ner_allow_entries,
        mask_style=config.mask_style,
        # o perfil do dominio alvo inclui a supressao de nomes de leis; uma
        # allow-list propria indica outro dominio e desliga esse perfil
        legal_terms=not bool(config.ner_allow_list.strip()),
    )
