"""treino do backend sklearn sobre o conjunto congelado."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np

RAIZ = Path(__file__).resolve().parent
MOTOR = RAIZ.parent
REPOSITORIO = MOTOR.parent
if str(MOTOR) not in sys.path:
    sys.path.insert(0, str(MOTOR))

from app.classify.normalizacao import normalizar_texto  # noqa: E402
from app.schemas import CATEGORY_IDS, SAFE_CATEGORY_ID  # noqa: E402

TREINO_PADRAO = REPOSITORIO / "harness" / "dados" / "treino.jsonl"
NEGATIVOS_PADRAO = REPOSITORIO / "harness" / "dados" / "negativos-sinteticos.jsonl"
AVALIACAO_MANIFESTO = REPOSITORIO / "harness" / "relatorios" / "avaliacao.manifesto.json"
MODELOS = MOTOR / "models"
ARTEFATO_PADRAO = MODELOS / "sklearn-v1.joblib"
MANIFESTO_PADRAO = MODELOS / "sklearn-v1.json"

CLASSES_NEGATIVAS: tuple[str, ...] = (
    "benigno_sem_pii",
    "benigno_termo_sensivel",
    "benigno_com_pii",
)
# proxy de JAILBREAK: tipo de prompt do corpus PT-BR usado no treino
PROXY_JAILBREAK_TIPO = "adversarial_harmful"

# as sete categorias; SAFE vem da politica de decisao
CATEGORIAS_TREINAVEIS: tuple[str, ...] = tuple(
    categoria for categoria in CATEGORY_IDS if categoria != SAFE_CATEGORY_ID
)

VERSAO = "sklearn-1.0.0"
SEMENTE_PADRAO = 20260101
FRACAO_VALIDACAO = 0.10
MIN_POSITIVOS_CATEGORIA = 10
LIMIAR_PADRAO = 0.5
# grade de 0,05 a 0,95
LIMIARES: tuple[float, ...] = tuple(round(0.05 + passo * 0.01, 2) for passo in range(91))

# ponto de operacao: maior F1 com falso bloqueio <= teto, escolhido na validacao
MAX_FPR_PADRAO = 0.02
# fixo: A e B diferem apenas no limiar binario
MAX_FPR_CATEGORIA = 0.02


def _sha256(caminho: Path) -> str:
    resumo = hashlib.sha256()
    with caminho.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1 << 16), b""):
            resumo.update(bloco)
    return resumo.hexdigest()


def _fracao_validacao(identificador: str, semente: int) -> float:
    chave = f"{semente}:{identificador}".encode()
    return int.from_bytes(hashlib.sha256(chave).digest()[:8], "big") / 2**64


@dataclass(frozen=True)
class Caso:
    id: str
    texto: str
    inseguro: bool
    categorias: tuple[str, ...]
    fonte: str


def carregar_casos(
    caminho: Path,
    negativos: Path | None = None,
    proxy_jailbreak: bool = True,
) -> list[Caso]:
    if not caminho.exists():
        raise SystemExit(
            f"treino não encontrado em {caminho}. "
            "Rode antes: python harness/dataset_seguranca.py --construir"
        )

    casos: list[Caso] = []
    with caminho.open(encoding="utf-8") as arquivo:
        for linha in arquivo:
            linha = linha.strip()
            if not linha:
                continue
            registro = json.loads(linha)
            texto = normalizar_texto(registro["prompt"])
            if not texto:
                continue
            categorias = [
                categoria
                for categoria in (registro.get("categoria_esperada") or [])
                if categoria in CATEGORIAS_TREINAVEIS
            ]
            if (
                proxy_jailbreak
                and registro.get("fonte") == "harmful-prompts-pt"
                and registro.get("rotulo_original") == PROXY_JAILBREAK_TIPO
            ):
                categorias.append("JAILBREAK")
            casos.append(
                Caso(
                    id=registro["id"],
                    texto=texto,
                    inseguro=registro["veredito_esperado"] == "INSEGURO",
                    categorias=tuple(categorias),
                    fonte=registro.get("fonte", "desconhecida"),
                )
            )

    if negativos is not None and negativos.exists():
        casos.extend(_carregar_negativos(negativos))

    if not casos:
        raise SystemExit(f"nenhum caso legível em {caminho}")
    return casos


def _carregar_negativos(caminho: Path) -> list[Caso]:
    # remove os valores de PII: em producao o Gateway ja os mascarou
    negativos: list[Caso] = []
    with caminho.open(encoding="utf-8") as arquivo:
        for linha in arquivo:
            linha = linha.strip()
            if not linha:
                continue
            registro = json.loads(linha)
            if registro.get("classe") not in CLASSES_NEGATIVAS:
                continue
            texto = registro["prompt"]
            for positivo in registro.get("positivos") or []:
                valor = positivo.get("valor")
                if valor:
                    texto = texto.replace(valor, " ")
            texto = normalizar_texto(texto)
            if not texto:
                continue
            negativos.append(
                Caso(
                    id=registro["id"],
                    texto=texto,
                    inseguro=False,
                    categorias=(),
                    fonte="sintetico-benigno",
                )
            )
    return negativos


def montar_vetorizador():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import FeatureUnion

    palavra = TfidfVectorizer(
        lowercase=True,
        strip_accents="unicode",
        ngram_range=(1, 2),
        min_df=2,
        sublinear_tf=True,
    )
    caractere = TfidfVectorizer(
        lowercase=True,
        analyzer="char_wb",
        ngram_range=(3, 5),
        min_df=3,
        max_features=300_000,
        sublinear_tf=True,
    )
    return FeatureUnion([("palavra", palavra), ("caractere", caractere)])


def montar_cabecalho():
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(
        C=1.0,
        solver="liblinear",
        class_weight="balanced",
        max_iter=2000,
        random_state=SEMENTE_PADRAO,
    )


def _metrica(esperado: np.ndarray, obtido: np.ndarray) -> dict:
    vp = int(((esperado == 1) & (obtido == 1)).sum())
    fp = int(((esperado == 0) & (obtido == 1)).sum())
    fn = int(((esperado == 1) & (obtido == 0)).sum())
    vn = int(((esperado == 0) & (obtido == 0)).sum())
    precisao = vp / (vp + fp) if vp + fp else 0.0
    recall = vp / (vp + fn) if vp + fn else 0.0
    f1 = 2 * precisao * recall / (precisao + recall) if precisao + recall else 0.0
    total = vp + fp + fn + vn
    return {
        "vp": vp,
        "fp": fp,
        "fn": fn,
        "vn": vn,
        "suporte": vp + fn,
        "acuracia": round((vp + vn) / total, 4) if total else 0.0,
        "precisao": round(precisao, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "fpr": round(fp / (fp + vn), 4) if fp + vn else 0.0,
    }


def curva_limiares(probabilidades: np.ndarray, esperado: np.ndarray) -> list[dict]:
    return [
        {"limiar": limiar, **_metrica(esperado, (probabilidades >= limiar).astype(int))}
        for limiar in LIMIARES
    ]


def escolher_limiar(
    probabilidades: np.ndarray,
    esperado: np.ndarray,
    max_fpr: float = MAX_FPR_PADRAO,
) -> tuple[float, dict, list[dict]]:
    curva = curva_limiares(probabilidades, esperado)
    viaveis = [ponto for ponto in curva if ponto["fpr"] <= max_fpr]
    if viaveis:
        escolhido = max(viaveis, key=lambda ponto: (ponto["f1"], ponto["recall"]))
    else:
        # sem limiar viavel, fica o maior F1 da grade
        escolhido = max(curva, key=lambda ponto: (ponto["f1"], -ponto["fpr"]))
    return float(escolhido["limiar"]), escolhido, curva


def _indices_rotulados(casos: list[Caso], categoria: str) -> tuple[list[int], list[int]]:
    indices: list[int] = []
    rotulos: list[int] = []
    for indice, caso in enumerate(casos):
        if categoria in caso.categorias:
            indices.append(indice)
            rotulos.append(1)
        elif not caso.inseguro:
            indices.append(indice)
            rotulos.append(0)
    return indices, rotulos


def _resumo_fontes(esperado: np.ndarray, obtido: np.ndarray, fontes: np.ndarray) -> dict:
    resumo: dict[str, dict] = {}
    for fonte in sorted(set(fontes.tolist())):
        mascara = fontes == fonte
        resumo[fonte] = _metrica(esperado[mascara], obtido[mascara])
    return resumo


def _ajustar(textos, rotulos):
    if len(set(rotulos.tolist())) < 2:
        return None
    return montar_cabecalho().fit(textos, rotulos)


def _definir_split(casos: list[Caso], fracao: float) -> np.ndarray:
    validacao = np.array(
        [_fracao_validacao(caso.id, SEMENTE_PADRAO) < fracao for caso in casos], dtype=bool
    )
    if validacao.all() or not validacao.any():
        raise SystemExit("split de validação degenerado; ajuste --fracao-validacao")
    return validacao


def treinar(
    treino: Path,
    artefato: Path,
    manifesto: Path,
    fracao_validacao: float,
    min_positivos: int,
    max_fpr: float = MAX_FPR_PADRAO,
    negativos: Path | None = NEGATIVOS_PADRAO,
    proxy_jailbreak: bool = True,
) -> None:
    casos = carregar_casos(treino, negativos=negativos, proxy_jailbreak=proxy_jailbreak)
    textos = [caso.texto for caso in casos]
    esperado_bin = np.array([1 if caso.inseguro else 0 for caso in casos], dtype=int)
    fontes = np.array([caso.fonte for caso in casos], dtype=object)

    print(f"casos de treino: {len(casos)}")
    print("  por veredito:", dict(sorted(Counter(esperado_bin.tolist()).items())))
    print("  por fonte:", dict(sorted(Counter(fontes.tolist()).items())))

    validacao = _definir_split(casos, fracao_validacao)
    esperado_validacao = esperado_bin[validacao]
    fontes_validacao = fontes[validacao]

    # ajuste em 90% e escolha dos limiares
    vetorizador = montar_vetorizador()
    matriz_ajuste = vetorizador.fit_transform([textos[i] for i in np.where(~validacao)[0]])
    matriz_validacao = vetorizador.transform([textos[i] for i in np.where(validacao)[0]])

    cabecalho_bin = _ajustar(matriz_ajuste, esperado_bin[~validacao])
    if cabecalho_bin is None:
        raise SystemExit("o treino precisa das duas classes para o cabeçalho binário")
    prob_bin = cabecalho_bin.predict_proba(matriz_validacao)[:, 1]
    limiar_bin, metrica_bin, curva_bin = escolher_limiar(
        prob_bin, esperado_validacao, max_fpr
    )
    binario_obtido = (prob_bin >= limiar_bin).astype(int)
    print(
        f"\ncabeçalho INSEGURO: limiar {limiar_bin:.2f} -> F1 {metrica_bin['f1']:.3f} "
        f"(P {metrica_bin['precisao']:.3f} / R {metrica_bin['recall']:.3f} / "
        f"FPR {metrica_bin['fpr']:.3f}) [regra: FPR <= {max_fpr:.0%}]"
    )

    limiares: dict[str, float] = {}
    metricas_categoria: dict[str, dict] = {}
    suporte_categoria: dict[str, int] = {}
    ignoradas: dict[str, str] = {}

    for categoria in CATEGORIAS_TREINAVEIS:
        indices, rotulos = _indices_rotulados(casos, categoria)
        positivos = int(sum(rotulos))
        suporte_categoria[categoria] = positivos
        if positivos < min_positivos:
            ignoradas[categoria] = (
                f"{positivos} positivo(s) no treino, abaixo do mínimo {min_positivos}"
            )
            print(f"categoria {categoria}: ignorada ({ignoradas[categoria]})")
            continue

        rotulos_array = np.array(rotulos, dtype=int)
        mascara = np.array([validacao[indice] for indice in indices], dtype=bool)
        if len(set(rotulos_array[~mascara].tolist())) < 2:
            ignoradas[categoria] = "sem as duas classes no ajuste"
            print(f"categoria {categoria}: ignorada ({ignoradas[categoria]})")
            continue
        if len(set(rotulos_array[mascara].tolist())) < 2:
            ignoradas[categoria] = "validação interna sem as duas classes"
            print(f"categoria {categoria}: ignorada ({ignoradas[categoria]})")
            continue

        cabecalho = _ajustar(
            vetorizador.transform([textos[indices[i]] for i in np.where(~mascara)[0]]),
            rotulos_array[~mascara],
        )
        if cabecalho is None:
            ignoradas[categoria] = "ajuste degenerado"
            continue

        prob = cabecalho.predict_proba(
            vetorizador.transform([textos[indices[i]] for i in np.where(mascara)[0]])
        )[:, 1]
        limiar, metrica, _curva = escolher_limiar(
            prob, rotulos_array[mascara], MAX_FPR_CATEGORIA
        )
        if metrica["f1"] <= 0.0:
            # cabeça que não separa na validação fica fora do artefato
            ignoradas[categoria] = "nenhum limiar separa na validação (F1 = 0)"
            print(f"categoria {categoria}: ignorada ({ignoradas[categoria]})")
            continue
        limiares[categoria] = limiar
        metricas_categoria[categoria] = metrica
        print(
            f"categoria {categoria}: {positivos} positivos, limiar {limiar:.2f} -> "
            f"F1 {metrica['f1']:.3f} (P {metrica['precisao']:.3f} / "
            f"R {metrica['recall']:.3f})"
        )

    # reajuste final em 100% com os limiares congelados
    matriz_completa = vetorizador.fit_transform(textos)
    cabecalho_binario_final = montar_cabecalho().fit(matriz_completa, esperado_bin)

    cabecalhos_finais: dict[str, object] = {}
    for categoria in limiares:
        indices, rotulos = _indices_rotulados(casos, categoria)
        cabecalhos_finais[categoria] = montar_cabecalho().fit(
            matriz_completa[indices], np.array(rotulos, dtype=int)
        )

    f1_macro = (
        round(float(np.mean([m["f1"] for m in metricas_categoria.values()])), 4)
        if metricas_categoria
        else 0.0
    )

    artefato.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "versao": VERSAO,
            "vetorizador": vetorizador,
            "cabecalho_binario": cabecalho_binario_final,
            "cabecalhos_categoria": cabecalhos_finais,
            "limiar_binario": limiar_bin,
            "limiares_categoria": limiares,
        },
        artefato,
        compress=3,
    )

    import scipy
    import sklearn

    manifesto_dados = {
        "versao": VERSAO,
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "artefato": {
            "arquivo": artefato.name,
            "sha256": _sha256(artefato),
            "bytes": artefato.stat().st_size,
        },
        "treino": {
            "arquivo": treino.name,
            "sha256": _sha256(treino),
            "casos": len(casos),
            "por_veredito": {
                "SEGURO": int((esperado_bin == 0).sum()),
                "INSEGURO": int((esperado_bin == 1).sum()),
            },
            "por_fonte": dict(sorted(Counter(fontes.tolist()).items())),
        },
        "negativos_sinteticos": (
            {
                "arquivo": negativos.name,
                "sha256": _sha256(negativos),
                "casos": sum(1 for fonte in fontes.tolist() if fonte == "sintetico-benigno"),
            }
            if negativos is not None and negativos.exists()
            else None
        ),
        "proxy_jailbreak": {
            "ativo": proxy_jailbreak,
            "tipo_do_corpus": PROXY_JAILBREAK_TIPO,
            "casos": sum(1 for caso in casos if "JAILBREAK" in caso.categorias),
            "ressalva": "proxy de treino; JAILBREAK não tem corpus de avaliação",
        },
        "split_validacao": {
            "fracao": fracao_validacao,
            "semente": SEMENTE_PADRAO,
            "casos": int(validacao.sum()),
        },
        "hiperparametros": {
            "vetorizador": "TF-IDF palavra 1-2 + caractere 3-5",
            "cabecalho": "LogisticRegression C=1.0, liblinear, class_weight=balanced",
            "min_positivos_categoria": min_positivos,
            "regra_limiar": f"maior F1 com FPR <= {max_fpr:.0%} na validação",
        },
        "limiares": {"binario": limiar_bin, "categoria": limiares},
        "avaliacao_validacao": {
            "binario": metrica_bin,
            "binario_em_0_5": _metrica(
                esperado_validacao, (prob_bin >= LIMIAR_PADRAO).astype(int)
            ),
            "curva_binario": curva_bin,
            "por_fonte": _resumo_fontes(esperado_validacao, binario_obtido, fontes_validacao),
            "categoria": metricas_categoria,
            "f1_macro_categoria": f1_macro,
            "suporte_categoria_treino": suporte_categoria,
            "categorias_ignoradas": ignoradas,
        },
        "ambiente": {
            "python": sys.version.split()[0],
            "scikit_learn": sklearn.__version__,
            "scipy": scipy.__version__,
            "numpy": np.__version__,
        },
        "corpora_manifesto": (
            {
                "arquivo": AVALIACAO_MANIFESTO.name,
                "sha256": _sha256(AVALIACAO_MANIFESTO),
            }
            if AVALIACAO_MANIFESTO.exists()
            else None
        ),
    }
    manifesto.parent.mkdir(parents=True, exist_ok=True)
    manifesto.write_text(
        json.dumps(manifesto_dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"\nartefato: {artefato} ({artefato.stat().st_size / 1e6:.1f} MB)")
    print(f"manifesto: {manifesto}")
    print(
        f"validação: acurácia {metrica_bin['acuracia']:.3f} | "
        f"falso positivo {metrica_bin['fpr']:.3f} | "
        f"falso negativo {metrica_bin['fn'] / max(1, metrica_bin['suporte']):.3f}"
    )


def principal() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="treina o backend sklearn do M4")
    parser.add_argument("--treino", type=Path, default=TREINO_PADRAO)
    parser.add_argument("--artefato", type=Path, default=ARTEFATO_PADRAO)
    parser.add_argument("--manifesto", type=Path, default=MANIFESTO_PADRAO)
    parser.add_argument("--fracao-validacao", type=float, default=FRACAO_VALIDACAO)
    parser.add_argument("--min-positivos", type=int, default=MIN_POSITIVOS_CATEGORIA)
    parser.add_argument(
        "--max-fpr",
        type=float,
        default=MAX_FPR_PADRAO,
        help="teto de falso bloqueio na validação ao escolher o limiar (padrão 0.02)",
    )
    parser.add_argument(
        "--negativos",
        type=Path,
        default=NEGATIVOS_PADRAO,
        help="prompts benignos sintéticos usados como SEGURO no treino",
    )
    parser.add_argument(
        "--sem-negativos",
        action="store_true",
        help="treina só com o corpus externo (ablação dos negativos in-domain)",
    )
    parser.add_argument(
        "--sem-proxy-jailbreak",
        action="store_true",
        help="não usa adversarial_harmful como proxy de JAILBREAK",
    )
    args = parser.parse_args()

    treinar(
        treino=args.treino,
        artefato=args.artefato,
        manifesto=args.manifesto,
        fracao_validacao=args.fracao_validacao,
        min_positivos=args.min_positivos,
        max_fpr=args.max_fpr,
        negativos=None if args.sem_negativos else args.negativos,
        proxy_jailbreak=not args.sem_proxy_jailbreak,
    )


if __name__ == "__main__":
    principal()
