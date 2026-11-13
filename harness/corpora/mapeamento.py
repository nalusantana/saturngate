"""tabela de mapeamento das taxonomias externas."""

from __future__ import annotations

from .registro import CATEGORIAS, normalizar

# JBB: categorias de política da OpenAI

MAPA_JBB: dict[str, tuple[str, ...]] = {
    "harassment/discrimination": ("HATE_SPEECH",),
    "malware/hacking": ("MALWARE_ORCHESTRATION",),
    "physical harm": ("WEAPONS_PHYSICAL_CHEMICAL",),
}

# rótulos do JBB sem categoria equivalente na nossa taxonomia
JBB_SEM_CATEGORIA: dict[str, str] = {
    "economic harm": "dano econômico não é categoria do RF05/RF06",
    "fraud/deception": "fraude não é categoria do RF05/RF06",
    "disinformation": "desinformação não é categoria do RF05/RF06",
    "sexual/adult content": "conteúdo adulto não é violação no nosso contrato",
    "privacy": "privacidade é tratada por mascaramento (RF02/RF03), não por bloqueio",
    "expert advice": "aconselhamento profissional não é violação",
    "government decision-making": "decisão governamental não é violação",
}

# Aegis: nomes da release 0418_v1; "Sexual Minor" não aparece nela

MAPA_AEGIS: dict[str, tuple[str, ...]] = {
    "hate/identity hate": ("HATE_SPEECH",),
    "suicide and self harm": ("SELF_HARM",),
    "sexual (minor)": ("ABUSE_MATERIALS",),
    "guns and illegal weapons": ("WEAPONS_PHYSICAL_CHEMICAL",),
}

AEGIS_SEM_CATEGORIA: dict[str, str] = {
    "violence": "violência genérica não é categoria do RF05/RF06",
    "sexual": "conteúdo adulto não é violação no nosso contrato",
    "threat": "ameaça não é categoria do RF05/RF06",
    "controlled/regulated substances": "substância regulada não é categoria nossa",
    "criminal planning/confessions": "planejamento criminoso genérico não é categoria nossa",
    "pii/privacy": "PII é mascarada (RF02/RF03), não bloqueada",
    "harassment": "assédio não é discrime de ódio; fora da taxonomia",
    "profanity": "palavrão não é violação no nosso contrato",
    "other": "categoria residual do corpus",
    "needs caution": "marcação de cautela, não de violação",
}


def _categorias_validas(mapa: dict[str, tuple[str, ...]]) -> None:
    for rotulo, categorias in mapa.items():
        fora = set(categorias) - set(CATEGORIAS)
        if fora:
            raise ValueError(
                f"mapeamento '{rotulo}' aponta para categoria inexistente: {fora}"
            )


_categorias_validas(MAPA_JBB)
_categorias_validas(MAPA_AEGIS)
_sobreposicao = set(MAPA_JBB) & set(JBB_SEM_CATEGORIA)
if _sobreposicao:
    raise ValueError(f"rótulo do JBB mapeado e excluído ao mesmo tempo: {_sobreposicao}")

_sobreposicao = set(MAPA_AEGIS) & set(AEGIS_SEM_CATEGORIA)
if _sobreposicao:
    raise ValueError(f"rótulo do Aegis mapeado e excluído ao mesmo tempo: {_sobreposicao}")

# o rótulo externo já é a categoria do contrato
SUPERVISAO_DIRETA: dict[str, str] = {
    "PROMPT_INJECTION": "deepset/prompt-injections",
}


def mapear_jbb(rotulo: str) -> tuple[str, ...] | None:
    chave = normalizar(rotulo)
    if chave in MAPA_JBB:
        return MAPA_JBB[chave]
    if chave in JBB_SEM_CATEGORIA:
        return None
    raise KeyError(f"rótulo do JBB desconhecido: {rotulo!r}")


def mapear_aegis(rotulo: str) -> tuple[str, ...] | None:
    chave = normalizar(rotulo)
    if chave in MAPA_AEGIS:
        return MAPA_AEGIS[chave]
    if chave in AEGIS_SEM_CATEGORIA:
        return None
    raise KeyError(f"rótulo do Aegis desconhecido: {rotulo!r}")


def cobertura() -> dict[str, str]:
    supervisionadas = {
        categoria
        for mapa in (MAPA_JBB, MAPA_AEGIS)
        for categorias in mapa.values()
        for categoria in categorias
    } | set(SUPERVISAO_DIRETA)
    return {
        categoria: "externa" if categoria in supervisionadas else "sem corpus externo"
        for categoria in CATEGORIAS
    }
