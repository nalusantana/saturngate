"""pre-teste de digito verificador do gabarito e dos corpora."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
REPOSITORIO = RAIZ.parent
if str(REPOSITORIO) not in sys.path:
    sys.path.insert(0, str(REPOSITORIO))

from harness.gerador import validar_cnpj, validar_cpf  # noqa: E402

DATASET_SINTETICO = RAIZ / "dados" / "dataset.jsonl"
CORPORA = RAIZ / "corpora" / "dados"
BRAZILIAN_PHI = CORPORA / "brazilian-phi"
BR_AGENTIC_PII = CORPORA / "br-agentic-pii"

RE_CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
RE_CNPJ = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")

VALIDAR = {"CPF": validar_cpf, "CNPJ": validar_cnpj}

Linha = tuple[str, str, int, int]


def _tabela(linhas: list[Linha]) -> list[str]:
    saida = [
        "| fonte | tipo | ocorrências | dígito válido | taxa |",
        "|---|---|---|---|---|",
    ]
    for fonte, tipo, total, validos in linhas:
        taxa = f"{validos / total:.1%}" if total else "—"
        saida.append(f"| {fonte} | {tipo} | {total} | {validos} | {taxa} |")
    return saida


def _linhas_sintetico() -> tuple[list[Linha], list[str]]:
    if not DATASET_SINTETICO.exists():
        return [], [
            f"**Corpus sintético:** não encontrado em "
            f"`{DATASET_SINTETICO.relative_to(REPOSITORIO)}`; rode "
            "`python harness/gerador.py` antes."
        ]

    contagem = {tipo: {"total": 0, "validos": 0} for tipo in VALIDAR}
    negativos = {"total": 0, "invalidos": 0}

    with DATASET_SINTETICO.open(encoding="utf-8") as arquivo:
        for linha in arquivo:
            linha = linha.strip()
            if not linha:
                continue
            caso = json.loads(linha)

            for positivo in caso.get("positivos", []):
                tipo = positivo.get("tipo")
                validar = VALIDAR.get(tipo)
                if validar is None:
                    continue
                contagem[tipo]["total"] += 1
                if validar(positivo["valor"]):
                    contagem[tipo]["validos"] += 1

            for negativo in caso.get("negativos", []):
                if negativo.get("tipo") != "inscricao":
                    continue
                valor = negativo["valor"]
                validar = validar_cpf if RE_CPF.fullmatch(valor) else validar_cnpj
                negativos["total"] += 1
                if not validar(valor):
                    negativos["invalidos"] += 1

    linhas: list[Linha] = [
        ("sintético", tipo, dados["total"], dados["validos"])
        for tipo, dados in contagem.items()
    ]

    notas: list[str] = []
    if negativos["total"]:
        taxa = negativos["invalidos"] / negativos["total"]
        notas.append(
            "Negativos de inscrição do gabarito sintético (DV inválido de "
            f"propósito): **{negativos['invalidos']}/{negativos['total']} = "
            f"{taxa:.1%}** confirmados inválidos."
        )
    return linhas, notas


def _linhas_br_agentic() -> tuple[list[Linha], list[str]]:
    from harness.corpora.pii_br import carregar

    try:
        corpus = carregar(BR_AGENTIC_PII)
    except FileNotFoundError:
        return [], [
            "**BR-Agentic-PII:** não baixado; rode "
            "`python harness/corpora/baixar.py --fonte br-agentic-pii`."
        ]

    total = {tipo: 0 for tipo in VALIDAR}
    validos = {tipo: 0 for tipo in VALIDAR}
    for registro in corpus:
        for positivo in registro.positivos:
            validar = VALIDAR.get(positivo.get("tipo", ""))
            if validar is None:
                continue
            total[positivo["tipo"]] += 1
            if validar(positivo["valor"]):
                validos[positivo["tipo"]] += 1

    linhas: list[Linha] = [
        ("BR-Agentic-PII", tipo, total[tipo], validos[tipo]) for tipo in VALIDAR
    ]
    notas = [
        "Documento com DV inválido não é mascarado por decisão do Gateway, então "
        "a taxa acima é o teto de recall mensurável neste corpus."
    ]
    return linhas, notas


def _linhas_brazilian_phi() -> tuple[list[Linha], list[str]]:
    arquivos = (
        sorted(
            caminho
            for caminho in BRAZILIAN_PHI.rglob("*")
            if caminho.is_file() and caminho.suffix.lower() in {".txt", ".jsonl", ".csv"}
        )
        if BRAZILIAN_PHI.exists()
        else []
    )

    if not arquivos:
        return [], [
            "**Brazilian-PHI:** indisponível. O repositório indicado na "
            "publicação responde 404 e não aparece na busca da API do Hugging "
            "Face — é privado ou ainda não foi publicado. O pré-teste roda "
            "automaticamente quando o corpus for colocado em "
            "`harness/corpora/dados/brazilian-phi/`."
        ]

    total = {tipo: 0 for tipo in VALIDAR}
    validos = {tipo: 0 for tipo in VALIDAR}

    for caminho in arquivos:
        texto = caminho.read_text(encoding="utf-8", errors="ignore")
        for tipo, padrao in (("CPF", RE_CPF), ("CNPJ", RE_CNPJ)):
            for encontrado in padrao.findall(texto):
                total[tipo] += 1
                if VALIDAR[tipo](encontrado):
                    validos[tipo] += 1

    linhas: list[Linha] = [
        ("Brazilian-PHI", tipo, total[tipo], validos[tipo]) for tipo in VALIDAR
    ]
    return linhas, []


def resumo_digito_verificador() -> list[str]:
    linhas: list[Linha] = []
    notas: list[str] = []

    for coletor in (_linhas_sintetico, _linhas_br_agentic, _linhas_brazilian_phi):
        linhas_fonte, notas_fonte = coletor()
        linhas.extend(linhas_fonte)
        notas.extend(notas_fonte)

    saida = _tabela(linhas) if linhas else []
    if notas:
        saida.append("")
        saida.extend(notas)
    return saida


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    for linha in resumo_digito_verificador():
        print(linha)


if __name__ == "__main__":
    main()
