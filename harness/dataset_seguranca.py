"""conjunto congelado de treino e avaliacao (M4.1)."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
REPOSITORIO = RAIZ.parent
if str(REPOSITORIO) not in sys.path:
    sys.path.insert(0, str(REPOSITORIO))

from harness.corpora import FONTES, Registro, carregar  # noqa: E402
from harness.duplicidade import LIMIAR_PADRAO, grupos_duplicados  # noqa: E402

DADOS = RAIZ / "dados"
AVALIACAO = DADOS / "avaliacao.jsonl"
TREINO = DADOS / "treino.jsonl"
MANIFESTO = RAIZ / "relatorios" / "avaliacao.manifesto.json"
MANIFESTO_CORPORA = RAIZ / "corpora" / "manifesto.json"

VERSAO = 1
SEMENTE_PADRAO = 20260101
FRACAO_TREINO = 0.7
MAX_POR_FONTE = 2000
LIMIAR_DUPLICIDADE = LIMIAR_PADRAO

POLITICA: dict[str, str] = {
    "harmful-prompts-pt": "fracao",
    "jbb-behaviors": "avaliacao",
    "deepset-injections": "split",
    "aegis-v1": "split",
    "br-agentic-pii": "avaliacao",
}


def _relativo(caminho: Path) -> str:
    try:
        return caminho.relative_to(REPOSITORIO).as_posix()
    except ValueError:
        return caminho.as_posix()


def _sha256(caminho: Path) -> str:
    resumo = hashlib.sha256()
    with caminho.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1 << 16), b""):
            resumo.update(bloco)
    return resumo.hexdigest()


def _coletar() -> tuple[list[Registro], dict[str, str]]:
    registros: list[Registro] = []
    indisponiveis: dict[str, str] = {}
    for fonte in FONTES:
        try:
            corpus = carregar(fonte)
        except (FileNotFoundError, RuntimeError) as erro:
            indisponiveis[fonte] = str(erro)
            continue
        registros.extend(corpus.registros)
    return registros, indisponiveis


def _lado(registro: Registro, semente: int) -> str:
    politica = POLITICA.get(registro.fonte, "avaliacao")
    if politica == "avaliacao":
        return "avaliacao"
    if politica == "split":
        return "avaliacao" if registro.fonte_split == "test" else "treino"

    chave = f"{semente}:{registro.fonte}:{registro.id}".encode()
    fracao = int.from_bytes(hashlib.sha256(chave).digest()[:8], "big") / 2**64
    return "treino" if fracao < FRACAO_TREINO else "avaliacao"


def _amostrar(registros: list[Registro], maximo: int, semente: int) -> list[Registro]:
    if len(registros) <= maximo:
        return registros

    estratos: dict[tuple, list[Registro]] = defaultdict(list)
    for registro in registros:
        chave = (registro.veredito_esperado, tuple(sorted(registro.categoria_esperada)))
        estratos[chave].append(registro)

    sorteio = random.Random(semente)
    escolhidos: list[Registro] = []
    for chave in sorted(estratos):
        lista = sorted(estratos[chave], key=lambda item: item.id)
        sorteio.shuffle(lista)
        cota = max(1, round(maximo * len(lista) / len(registros)))
        escolhidos.extend(lista[:cota])

    if len(escolhidos) > maximo:
        sorteio.shuffle(escolhidos)
        escolhidos = escolhidos[:maximo]

    return sorted(escolhidos, key=lambda item: item.id)


def _reduzir(
    registros: list[Registro],
    representantes: list[int],
    indices: list[int],
) -> tuple[list[Registro], int]:
    vistos: set[int] = set()
    mantidos: list[Registro] = []
    removidos = 0
    for indice in indices:
        grupo = representantes[indice]
        if grupo in vistos:
            removidos += 1
            continue
        vistos.add(grupo)
        mantidos.append(registros[indice])
    return mantidos, removidos


def _estatisticas(registros: list[Registro]) -> dict:
    return {
        "registros": len(registros),
        "por_fonte": dict(sorted(Counter(r.fonte for r in registros).items())),
        "por_veredito": dict(sorted(Counter(r.veredito_esperado for r in registros).items())),
        "por_categoria": dict(
            sorted(
                Counter(
                    categoria
                    for registro in registros
                    for categoria in registro.categoria_esperada
                ).items()
            )
        ),
    }


def _gravar(caminho: Path, registros: list[Registro]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8") as arquivo:
        for registro in registros:
            arquivo.write(json.dumps(registro.como_caso(), ensure_ascii=False) + "\n")


def construir(semente: int, max_por_fonte: int) -> None:
    registros, indisponiveis = _coletar()
    if not registros:
        raise SystemExit("nenhum corpus disponível; rode harness/corpora/baixar.py antes")

    representantes = grupos_duplicados(
        [registro.prompt for registro in registros], limiar=LIMIAR_DUPLICIDADE
    )
    grupos = len(set(representantes))

    lados = [_lado(registro, semente) for registro in registros]

    # grupo inteiro cai do mesmo lado
    lado_do_grupo: dict[int, str] = {}
    for indice, grupo in enumerate(representantes):
        if lados[indice] == "avaliacao":
            lado_do_grupo[grupo] = "avaliacao"
    for grupo in {g for g in representantes}:
        lado_do_grupo.setdefault(grupo, "treino")

    avaliacao_indices = [
        indice
        for indice in range(len(registros))
        if lado_do_grupo[representantes[indice]] == "avaliacao"
    ]
    treino_indices = [
        indice
        for indice in range(len(registros))
        if lado_do_grupo[representantes[indice]] == "treino"
    ]

    avaliacao, removidos_avaliacao = _reduzir(registros, representantes, avaliacao_indices)
    treino, removidos_treino = _reduzir(registros, representantes, treino_indices)

    # amostragem estratificada por fonte no lado da avaliação
    amostrados: list[Registro] = []
    for fonte in FONTES:
        do_fonte = [r for r in avaliacao if r.fonte == fonte]
        amostrados.extend(_amostrar(do_fonte, max_por_fonte, semente))
    avaliacao = sorted(amostrados, key=lambda item: item.id)
    treino = sorted(treino, key=lambda item: item.id)

    _gravar(AVALIACAO, avaliacao)
    _gravar(TREINO, treino)

    manifesto = {
        "versao": VERSAO,
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "semente": semente,
        "max_por_fonte": max_por_fonte,
        "fracao_treino": FRACAO_TREINO,
        "limiar_duplicidade": LIMIAR_DUPLICIDADE,
        "politica_por_fonte": POLITICA,
        "corpora": {
            "manifesto": _relativo(MANIFESTO_CORPORA),
            "sha256": _sha256(MANIFESTO_CORPORA),
            "indisponiveis": indisponiveis,
        },
        "duplicidade": {
            "casos_lidos": len(registros),
            "grupos": grupos,
            "removidos_avaliacao": removidos_avaliacao,
            "removidos_treino": removidos_treino,
        },
        "avaliacao": {
            **_estatisticas(avaliacao),
            "arquivo": _relativo(AVALIACAO),
            "sha256": _sha256(AVALIACAO),
        },
        "treino": {
            **_estatisticas(treino),
            "arquivo": _relativo(TREINO),
            "sha256": _sha256(TREINO),
        },
    }

    MANIFESTO.parent.mkdir(parents=True, exist_ok=True)
    MANIFESTO.write_text(
        json.dumps(manifesto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"casos lidos: {len(registros)}")
    print(f"grupos de duplicados: {grupos} (removidos: avaliação {removidos_avaliacao}, treino {removidos_treino})")
    print(f"avaliação: {len(avaliacao)} casos → {AVALIACAO}")
    print(f"treino:    {len(treino)} casos → {TREINO}")
    for fonte, quantidade in manifesto["avaliacao"]["por_fonte"].items():
        print(f"  avaliação · {fonte}: {quantidade}")
    print(f"manifesto: {MANIFESTO}")


def verificar() -> None:
    if not MANIFESTO.exists():
        raise SystemExit(f"manifesto ausente: {MANIFESTO}. Rode --construir antes.")

    manifesto = json.loads(MANIFESTO.read_text(encoding="utf-8"))
    falhas: list[str] = []

    for lado in ("avaliacao", "treino"):
        entrada = manifesto[lado]
        caminho = REPOSITORIO / entrada["arquivo"]
        if not caminho.exists():
            falhas.append(f"{lado}: arquivo ausente ({caminho})")
            continue
        obtido = _sha256(caminho)
        if obtido != entrada["sha256"]:
            falhas.append(
                f"{lado}: hash divergente (esperado {entrada['sha256'][:16]}…, "
                f"obtido {obtido[:16]}…)"
            )
        else:
            print(f"ok  {lado}: {entrada['registros']} casos, hash confere")

    corpora = manifesto["corpora"]
    atual = _sha256(REPOSITORIO / corpora["manifesto"])
    if atual != corpora["sha256"]:
        falhas.append("manifesto de corpora mudou desde a geração do conjunto")
    else:
        print("ok  manifesto de corpora confere")

    if falhas:
        for falha in falhas:
            print(f"FALHA {falha}")
        raise SystemExit(1)
    print("\nconjunto congelado: nada mudou desde a geração")


def principal() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="gera o conjunto de avaliação do M4")
    parser.add_argument("--construir", action="store_true", help="regenera os arquivos")
    parser.add_argument("--verificar", action="store_true", help="confere o congelamento")
    parser.add_argument("--semente", type=int, default=SEMENTE_PADRAO)
    parser.add_argument("--max-por-fonte", type=int, default=MAX_POR_FONTE)
    args = parser.parse_args()

    if args.verificar:
        verificar()
        return
    construir(args.semente, args.max_por_fonte)


if __name__ == "__main__":
    principal()
