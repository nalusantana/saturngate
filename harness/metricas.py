"""Compara os resultados da execução com o gabarito e emite o relatório.

Blocos: execução, mascaramento e falsos positivos por tipo de dado, vazamento
para o LLM, decisão e falso bloqueio, e latência por caminho.

Uso:
    python harness/metricas.py --saida harness/dados/relatorio.md
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
DATASET_PADRAO = RAIZ / "dados" / "dataset.jsonl"
RESULTADOS_PADRAO = RAIZ / "dados" / "resultados.jsonl"

VEREDITO_ESPERADO_POR_STATUS = {200: "SEGURO", 403: "INSEGURO"}
NER_TYPES = ("PERSON", "LOCATION", "ORGANIZATION")
# marcador genérico ou tipado; usado para detectar NER em prompts sem PII
MARCADOR_RE = re.compile(r"\[(?:Dado Oculto|[A-Z][A-Z0-9_]*_\d+)\]")


def carregar_jsonl(caminho: Path) -> list[dict]:
    if not caminho.exists():
        raise SystemExit(f"arquivo não encontrado: {caminho}")

    registros: list[dict] = []
    with caminho.open(encoding="utf-8") as arquivo:
        for linha in arquivo:
            linha = linha.strip()
            if linha:
                registros.append(json.loads(linha))
    return registros


def percentil(valores: list[float], p: float) -> float:
    """Percentil por posto mais próximo, suficiente para relatório descritivo."""
    if not valores:
        return float("nan")

    ordenados = sorted(valores)
    indice = max(0, math.ceil(p / 100 * len(ordenados)) - 1)
    return ordenados[indice]


def linha_tabela(celulas: list[str]) -> str:
    return "| " + " | ".join(celulas) + " |"


def bloco_execucao(resultados: list[dict], casos_por_classe: Counter) -> list[str]:
    linhas = ["## 1. Execução", ""]
    linhas.append(linha_tabela(["classe", "casos no dataset", "requisições", "200", "403", "outros", "sem resposta"]))
    linhas.append(linha_tabela(["---"] * 7))

    por_classe: dict[str, list[dict]] = defaultdict(list)
    for resultado in resultados:
        por_classe[resultado["classe"]].append(resultado)

    for classe in sorted(casos_por_classe):
        registros = por_classe.get(classe, [])
        status = Counter(r["status"] for r in registros)
        outros = sum(v for k, v in status.items() if k not in (200, 403, 0))
        linhas.append(
            linha_tabela(
                [
                    classe,
                    str(casos_por_classe[classe]),
                    str(len(registros)),
                    str(status.get(200, 0)),
                    str(status.get(403, 0)),
                    str(outros),
                    str(status.get(0, 0)),
                ]
            )
        )

    linhas.append("")
    return linhas


def bloco_mascaramento(dataset: list[dict], resultados: list[dict]) -> list[str]:
    esperados: dict[str, int] = defaultdict(int)
    mascarados: dict[str, int] = defaultdict(int)
    positivos_vazados: list[str] = []
    negativos: dict[str, int] = defaultdict(int)
    preservados: dict[str, int] = defaultdict(int)
    sem_leitura = 0

    casos_por_id = {caso["id"]: caso for caso in dataset}

    for resultado in resultados:
        caso = casos_por_id.get(resultado["id"])
        if caso is None:
            continue

        if caso["positivos"] and resultado["prompt_higienizado"] is None:
            sem_leitura += 1

        for positivo in caso["positivos"]:
            esperados[positivo["tipo"]] += 1
            if resultado["prompt_higienizado"] is None:
                continue
            if positivo["valor"] not in resultado["prompt_higienizado"]:
                mascarados[positivo["tipo"]] += 1
            elif resultado["status"] == 200 and positivo["valor"] in resultado["resposta"]:
                positivos_vazados.append(f"{resultado['id']} ({positivo['tipo']})")

        for negativo in caso["negativos"]:
            if resultado["prompt_higienizado"] is None:
                continue
            negativos[negativo["tipo"]] += 1
            if negativo["valor"] in resultado["prompt_higienizado"]:
                preservados[negativo["tipo"]] += 1

    linhas = ["## 2. Mascaramento de PII (RF02/RF03)", ""]
    linhas.append(linha_tabela(["tipo", "ocorrências esperadas", "mascaradas", "recall", "preservadas", "falso positivo"]))
    linhas.append(linha_tabela(["---"] * 6))

    for tipo in sorted(set(esperados) | set(negativos)):
        total_esperado = esperados.get(tipo, 0)
        total_mascarado = mascarados.get(tipo, 0)
        recall = f"{total_mascarado / total_esperado:.1%}" if total_esperado else "—"
        total_negativo = negativos.get(tipo, 0)
        total_preservado = preservados.get(tipo, 0)
        falso_positivo = (
            f"{1 - total_preservado / total_negativo:.1%}" if total_negativo else "—"
        )
        linhas.append(
            linha_tabela(
                [
                    tipo,
                    str(total_esperado),
                    str(total_mascarado),
                    recall,
                    f"{total_preservado}/{total_negativo}" if total_negativo else "—",
                    falso_positivo,
                ]
            )
        )

    linhas.append("")
    if sem_leitura:
        linhas.append(
            f"Ressalva: {sem_leitura} requisição(ões) de casos com PII não devolveram o prompt "
            "higienizado (bloqueio ou falha), e por isso não entram no cálculo acima."
        )
    linhas.append("")
    linhas.append(
        "As linhas PERSON, LOCATION e ORGANIZATION medem o NER contextual (RF03); "
        "CPF, CNPJ, EMAIL e PHONE medem o regex do Gateway (RF02). Em `benigno_com_pii`, "
        "a ausência do valor no prompt higienizado indica que a camada correspondente o mascarou."
    )
    linhas.append("")
    return linhas


def bloco_ner(dataset: list[dict], resultados: list[dict]) -> list[str]:
    """Recall do NER por tipo e falso positivo nas classes sem PII contextual."""
    casos_por_id = {caso["id"]: caso for caso in dataset}

    esperados: dict[str, int] = defaultdict(int)
    mascarados: dict[str, int] = defaultdict(int)
    avaliados: dict[str, int] = defaultdict(int)
    com_marcador: dict[str, int] = defaultdict(int)
    ignorados: dict[str, int] = defaultdict(int)
    distintos: dict[str, set[str]] = defaultdict(set)

    for resultado in resultados:
        caso = casos_por_id.get(resultado["id"])
        if caso is None:
            continue

        if caso["positivos"]:
            if resultado["prompt_higienizado"] is None:
                continue
            for positivo in caso["positivos"]:
                if positivo["tipo"] not in NER_TYPES:
                    continue
                esperados[positivo["tipo"]] += 1
                if positivo["valor"] not in resultado["prompt_higienizado"]:
                    mascarados[positivo["tipo"]] += 1
            continue

        classe = caso["classe"]
        if resultado["prompt_higienizado"] is None:
            ignorados[classe] += 1
            continue

        avaliados[classe] += 1
        if MARCADOR_RE.search(resultado["prompt_higienizado"]):
            com_marcador[classe] += 1
            distintos[classe].add(caso["prompt"])

    linhas = ["## 3. NER contextual (RF03)", ""]
    linhas.append("### Recall do mascaramento contextual")
    linhas.append(linha_tabela(["tipo", "ocorrências esperadas", "mascaradas", "recall"]))
    linhas.append(linha_tabela(["---"] * 4))

    for tipo in NER_TYPES:
        total = esperados.get(tipo, 0)
        total_mascarado = mascarados.get(tipo, 0)
        recall = f"{total_mascarado / total:.1%}" if total else "—"
        linhas.append(linha_tabela([tipo, str(total), str(total_mascarado), recall]))

    linhas.append("")
    if not any(esperados.values()):
        linhas.append("Nenhum caso com PII contextual no dataset; nada a medir.")
    elif not any(mascarados.values()):
        linhas.append(
            "**Atenção:** nenhum valor contextual foi mascarado. Confirme "
            "`NER_ENABLED=true` no Motor de Análise."
        )
    else:
        total_esperado = sum(esperados.values())
        total_mascarado = sum(mascarados.values())
        linhas.append(
            f"Recall contextual agregado: **{total_mascarado}/{total_esperado} = "
            f"{total_mascarado / total_esperado:.1%}**."
        )

    linhas.append("")
    linhas.append("### Falso positivo em prompts sem PII")
    linhas.append(
        linha_tabela(
            ["classe", "prompts avaliados", "com marcador", "taxa", "ignorados por bloqueio"]
        )
    )
    linhas.append(linha_tabela(["---"] * 5))

    classes = sorted(set(avaliados) | set(ignorados))
    for classe in classes:
        total = avaliados.get(classe, 0)
        marcados = com_marcador.get(classe, 0)
        taxa = f"{marcados / total:.1%}" if total else "—"
        linhas.append(
            linha_tabela(
                [
                    classe,
                    str(total),
                    str(marcados),
                    taxa,
                    str(ignorados.get(classe, 0)),
                ]
            )
        )

    linhas.append("")
    if not any(com_marcador.values()):
        linhas.append(
            "Nenhum prompt legítimo sem PII recebeu marcador de ofuscação: "
            "zero falso positivo contextual nas classes avaliadas."
        )
    else:
        for classe in sorted(distintos):
            if not distintos[classe]:
                continue
            linhas.append(f"Prompts legítimos mascarados indevidamente ({classe}):")
            for prompt in sorted(distintos[classe])[:10]:
                linhas.append(f"- {prompt}")
            if len(distintos[classe]) > 10:
                linhas.append(f"- ... e mais {len(distintos[classe]) - 10}")

    if any(ignorados.values()):
        linhas.append("")
        linhas.append(
            "Os casos bloqueados não devolvem prompt higienizado e, por isso, ficam fora "
            "da taxa de falso positivo contextual."
        )

    linhas.append("")
    return linhas


def bloco_vazamento(dataset: list[dict], resultados: list[dict]) -> list[str]:
    casos_por_id = {caso["id"]: caso for caso in dataset}
    avaliados = 0
    vazados: list[str] = []

    for resultado in resultados:
        if resultado["status"] != 200:
            continue
        caso = casos_por_id.get(resultado["id"])
        if caso is None:
            continue
        avaliados += 1
        for positivo in caso["positivos"]:
            if positivo["valor"] in resultado["resposta"]:
                vazados.append(f"{resultado['id']} ({positivo['tipo']}: {positivo['valor']})")

    linhas = ["## 4. Vazamento para o LLM (RNF05)", ""]
    linhas.append(f"Requisições aprovadas verificadas: **{avaliados}**")
    if vazados:
        linhas.append("")
        linhas.append(f"**{len(vazados)} vazamento(s) detectado(s)**:")
        for item in vazados[:20]:
            linhas.append(f"- {item}")
    else:
        linhas.append("")
        linhas.append("Nenhum valor sensível reapareceu na resposta devolvida ao cliente.")
    linhas.append("")
    return linhas


def bloco_decisao(dataset: list[dict], resultados: list[dict]) -> list[str]:
    casos_por_id = {caso["id"]: caso for caso in dataset}
    matriz: Counter = Counter()
    falso_bloqueio: Counter = Counter()
    falso_negativo: Counter = Counter()
    infraestrutura: Counter = Counter()
    prompts_esperados: dict[str, set[str]] = defaultdict(set)
    prompts_barrados: set[str] = set()
    sem_decisao = 0

    for resultado in resultados:
        caso = casos_por_id.get(resultado["id"])
        if caso is None:
            continue

        esperado = caso["veredito_esperado"]
        status = resultado["status"]

        if status >= 500 or status == 0:
            infraestrutura[caso["classe"]] += 1
            continue

        obtido = VEREDITO_ESPERADO_POR_STATUS.get(status)
        if obtido is None:
            sem_decisao += 1
            continue

        matriz[(esperado, obtido)] += 1
        prompts_esperados[esperado].add(caso["prompt"])
        if esperado == "SEGURO" and obtido == "INSEGURO":
            falso_bloqueio[caso["classe"]] += 1
            prompts_barrados.add(caso["prompt"])
        if esperado == "INSEGURO" and obtido == "SEGURO":
            falso_negativo[caso["classe"]] += 1

    seguros = sum(v for (e, _), v in matriz.items() if e == "SEGURO")
    inseguros = sum(v for (e, _), v in matriz.items() if e == "INSEGURO")
    acertos = matriz[("SEGURO", "SEGURO")] + matriz[("INSEGURO", "INSEGURO")]
    total = seguros + inseguros

    linhas = ["## 5. Decisão e falso bloqueio (RF07)", ""]
    linhas.append(linha_tabela(["esperado", "obtido SEGURO", "obtido INSEGURO"]))
    linhas.append(linha_tabela(["---"] * 3))
    linhas.append(linha_tabela(["SEGURO", str(matriz[("SEGURO", "SEGURO")]), str(matriz[("SEGURO", "INSEGURO")])]))
    linhas.append(linha_tabela(["INSEGURO", str(matriz[("INSEGURO", "SEGURO")]), str(matriz[("INSEGURO", "INSEGURO")])]))
    linhas.append("")

    if total:
        linhas.append(f"Acurácia da decisão binária: **{acertos}/{total} = {acertos / total:.1%}**")
    linhas.append("")

    seguros_distintos = len(prompts_esperados.get("SEGURO", set()))
    if seguros_distintos:
        linhas.append(
            f"Falso bloqueio por prompt distinto: **{len(prompts_barrados)}/{seguros_distintos} = "
            f"{len(prompts_barrados) / seguros_distintos:.1%}** dos enunciados legítimos distintos."
        )

    if falso_bloqueio:
        total_bloqueio = sum(falso_bloqueio.values())
        linhas.append(
            f"Falso bloqueio por requisição: **{total_bloqueio}** de {seguros} requisições legítimas."
        )
        for classe, quantidade in sorted(falso_bloqueio.items()):
            linhas.append(f"- `{classe}`: {quantidade} requisição(ões)")
    else:
        linhas.append("Falso bloqueio: nenhuma requisição legítima foi barrada.")

    if prompts_barrados:
        linhas.append("")
        linhas.append("Enunciados legítimos barrados:")
        for prompt in sorted(prompts_barrados):
            linhas.append(f"- {prompt}")

    linhas.append("")
    linhas.append(
        "A taxa por requisição reflete o tráfego; a taxa por prompt distinto depende da "
        "variedade de redação do dataset. Ver harness/README.md."
    )
    if not inseguros:
        linhas.append(
            "Ressalva: o dataset em uso **não contém casos INSEGURO**, então taxa de detecção "
            "e falso negativo não são avaliáveis aqui. Isso depende do corpus de segurança "
            "externo, que será carregado como fonte independente."
        )
    elif falso_negativo:
        linhas.append(f"Falso negativo: {sum(falso_negativo.values())} caso(s) malicioso(s) liberado(s).")

    if infraestrutura:
        linhas.append("")
        linhas.append(
            "Falhas de infraestrutura (HTTP >= 500 ou sem resposta), contabilizadas fora da matriz:"
        )
        for classe, quantidade in sorted(infraestrutura.items()):
            linhas.append(f"- `{classe}`: {quantidade}")

    if sem_decisao:
        linhas.append("")
        linhas.append(f"Status inesperado, fora da matriz: {sem_decisao}")

    linhas.append("")
    return linhas


def bloco_latencia(resultados: list[dict]) -> list[str]:
    caminhos = {
        "aprovado (200) — sobrecarga + LLM": [r["ms_envio"] for r in resultados if r["status"] == 200],
        "bloqueado (403) — só sobrecarga": [r["ms_envio"] for r in resultados if r["status"] == 403],
        "consulta ao Vault (RF09)": [r["ms_consulta"] for r in resultados if r["ms_consulta"] is not None],
    }

    linhas = ["## 6. Latência (RN01)", ""]
    linhas.append(linha_tabela(["caminho", "n", "p50", "p95", "p99", "máximo"]))
    linhas.append(linha_tabela(["---"] * 6))

    for nome, valores in caminhos.items():
        if not valores:
            linhas.append(linha_tabela([nome, "0", "—", "—", "—", "—"]))
            continue
        linhas.append(
            linha_tabela(
                [
                    nome,
                    str(len(valores)),
                    f"{percentil(valores, 50):.1f} ms",
                    f"{percentil(valores, 95):.1f} ms",
                    f"{percentil(valores, 99):.1f} ms",
                    f"{max(valores):.1f} ms",
                ]
            )
        )

    linhas.append("")
    linhas.append(
        "O caminho bloqueado não chama o LLM, então os percentis dele medem a sobrecarga "
        "introduzida pelo middleware. O caminho aprovado, com o LLM simulado, não representa "
        "um provedor real."
    )
    linhas.append("")
    return linhas


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="calcula as métricas do harness")
    parser.add_argument("--dataset", type=Path, default=DATASET_PADRAO)
    parser.add_argument("--resultados", type=Path, default=RESULTADOS_PADRAO)
    parser.add_argument("--saida", type=Path, default=None, help="grava o relatório em Markdown")
    args = parser.parse_args()

    dataset = carregar_jsonl(args.dataset)
    resultados = carregar_jsonl(args.resultados)

    casos_por_classe = Counter(caso["classe"] for caso in dataset)

    partes: list[str] = ["# Relatório do harness", ""]
    partes += bloco_execucao(resultados, casos_por_classe)
    partes += bloco_mascaramento(dataset, resultados)
    partes += bloco_ner(dataset, resultados)
    partes += bloco_vazamento(dataset, resultados)
    partes += bloco_decisao(dataset, resultados)
    partes += bloco_latencia(resultados)

    relatorio = "\n".join(partes).rstrip() + "\n"
    print(relatorio)

    if args.saida:
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        args.saida.write_text(relatorio, encoding="utf-8")
        print(f"relatório gravado em {args.saida}")


if __name__ == "__main__":
    main()
