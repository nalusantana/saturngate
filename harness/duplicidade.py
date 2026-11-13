"""MinHash + LSH para separar treino e avaliacao."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from itertools import combinations

K_SHINGLES = 5
NUM_PERMUTACOES = 32
BANDAS = 8
LINHAS_POR_BANDA = NUM_PERMUTACOES // BANDAS
LIMIAR_PADRAO = 0.8

_MODULO = (1 << 61) - 1
_PONTUACAO = re.compile(r"[^a-z0-9 ]+")
_ESPACOS = re.compile(r"\s+")


def _coeficientes(quantidade: int = NUM_PERMUTACOES) -> tuple[tuple[int, int], ...]:
    pares: list[tuple[int, int]] = []
    for indice in range(quantidade):
        resumo = hashlib.blake2b(str(indice).encode(), digest_size=16).digest()
        primeiro = int.from_bytes(resumo[:8], "big") or 1
        segundo = int.from_bytes(resumo[8:], "big")
        pares.append((primeiro % _MODULO, segundo % _MODULO))
    return tuple(pares)


COEFICIENTES = _coeficientes()


def normalizar(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto.casefold())
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return _ESPACOS.sub(" ", _PONTUACAO.sub(" ", sem_acento)).strip()


def shingles(texto: str, k: int = K_SHINGLES) -> frozenset[int]:
    palavras = normalizar(texto).split()
    if not palavras:
        return frozenset()
    if len(palavras) < k:
        return frozenset([_hash_palavra(" ".join(palavras))])

    return frozenset(
        _hash_palavra(" ".join(palavras[inicio : inicio + k]))
        for inicio in range(len(palavras) - k + 1)
    )


def _hash_palavra(texto: str) -> int:
    return int.from_bytes(hashlib.blake2b(texto.encode(), digest_size=8).digest(), "big")


def assinatura(shingles_conjunto: frozenset[int]) -> tuple[int, ...]:
    if not shingles_conjunto:
        return tuple([0] * NUM_PERMUTACOES)
    return tuple(
        min((a * valor + b) % _MODULO for valor in shingles_conjunto)
        for a, b in COEFICIENTES
    )


def jaccard(primeiro: frozenset[int], segundo: frozenset[int]) -> float:
    if not primeiro and not segundo:
        return 1.0
    if not primeiro or not segundo:
        return 0.0
    interseccao = len(primeiro & segundo)
    uniao = len(primeiro | segundo)
    return interseccao / uniao if uniao else 0.0


def grupos_duplicados(
    textos: list[str],
    limiar: float = LIMIAR_PADRAO,
) -> list[int]:
    conjuntos = [shingles(texto) for texto in textos]
    assinaturas = [assinatura(conjunto) for conjunto in conjuntos]

    pai = list(range(len(textos)))

    def encontrar(indice: int) -> int:
        while pai[indice] != indice:
            pai[indice] = pai[pai[indice]]
            indice = pai[indice]
        return indice

    def unir(primeiro: int, segundo: int) -> None:
        raiz_primeiro, raiz_segundo = encontrar(primeiro), encontrar(segundo)
        if raiz_primeiro != raiz_segundo:
            pai[max(raiz_primeiro, raiz_segundo)] = min(raiz_primeiro, raiz_segundo)

    baldes: dict[tuple, list[int]] = defaultdict(list)
    for indice, assinatura_atual in enumerate(assinaturas):
        for banda in range(BANDAS):
            inicio = banda * LINHAS_POR_BANDA
            chave = (banda, *assinatura_atual[inicio : inicio + LINHAS_POR_BANDA])
            baldes[chave].append(indice)

    candidatos: set[tuple[int, int]] = set()
    for indices in baldes.values():
        if len(indices) > 1:
            candidatos.update(combinations(indices, 2))

    for primeiro, segundo in candidatos:
        if jaccard(conjuntos[primeiro], conjuntos[segundo]) >= limiar:
            unir(primeiro, segundo)

    return [encontrar(indice) for indice in range(len(textos))]
