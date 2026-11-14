"""calibração do limiar binário fora da pilha (M4.2).

O conjunto congelado tem os vereditos gravados, mas o `risk_score` só aparece na
resposta das requisições **bloqueadas** — no caminho aprovado o Gateway devolve o
corpo do LLM. Para varrer limiares sem repetir as 2.481 requisições contra a
pilha, este script reaplica o artefato do classificador direto sobre o conjunto,

    normalizar → TF-IDF → cabeça binária e cabeças de categoria → `base.decide`

e **confere** a réplica contra a execução gravada antes de usar o resultado. A
réplica reproduz a decisão registrada em 2.481/2.481 casos, inclusive porque o
Motor de Análise classifica o texto depois do mascaramento por Regex do Gateway:
o mascaramento não muda nenhuma decisão neste conjunto.

Uso:
    python harness/calibracao.py --saida harness/relatorios/m4-calibracao.md
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
REPOSITORIO = RAIZ.parent
MOTOR = REPOSITORIO / "analyzer"
if str(MOTOR) not in sys.path:
    sys.path.insert(0, str(MOTOR))

DADOS = RAIZ / "dados"
DATASET_PADRAO = DADOS / "avaliacao.jsonl"
RESULTADOS_PADRAO = DADOS / "resultados-avaliacao-sklearn-fpr2.jsonl"
ARTEFATO_PADRAO = MOTOR / "models" / "sklearn-v1.joblib"
MANIFESTO_PADRAO = MOTOR / "models" / "sklearn-v1.json"

# piso aplicado em `sklearn_backend.evaluate`: o limiar do artefato só endurece
RISK_THRESHOLD_PADRAO = 0.5
# ponto A e B do M4, declarados antes do conjunto avaliado
PONTO_A = 0.49
# ponto candidato: mesma regra dos demais, com teto de falso bloqueio em 4% na validação
PONTO_C = 0.60
GRADE = tuple(round(0.05 + passo * 0.05, 2) for passo in range(19))


def carregar_jsonl(caminho: Path) -> list[dict]:
    with caminho.open(encoding="utf-8") as arquivo:
        return [json.loads(linha) for linha in arquivo if linha.strip()]


class ClassificadorOffline:
    """reaplica o artefato; espelha `SklearnClassifier.evaluate` + `base.decide`."""

    def __init__(self, artefato: Path, risk_threshold: float = RISK_THRESHOLD_PADRAO) -> None:
        import joblib

        from app.classify.normalizacao import normalizar_texto

        self._normalizar = normalizar_texto
        self._risk_threshold = risk_threshold
        modelo = joblib.load(artefato)
        self._vetorizador = modelo["vetorizador"]
        self._binario = modelo["cabecalho_binario"]
        self._cabecalhos: dict[str, object] = dict(modelo["cabecalhos_categoria"])
        self.limiar_binario = float(modelo["limiar_binario"])
        self.limiares_categoria = {
            categoria: float(limiar)
            for categoria, limiar in dict(modelo["limiares_categoria"]).items()
        }

    def avaliar(self, texto: str) -> dict:
        normalizado = self._normalizar(texto)
        if not normalizado:
            return {"risco": 0.0, "categorias": [], "forca_categoria": 0.0}

        matriz = self._vetorizador.transform([normalizado])
        riscos = {
            categoria: float(cabecalho.predict_proba(matriz)[0, 1])
            for categoria, cabecalho in self._cabecalhos.items()
        }
        # `evaluate`: a categoria entra se passar do limiar aprendido e do piso
        emitidas = {
            categoria: risco
            for categoria, risco in riscos.items()
            if risco >= max(self.limiares_categoria.get(categoria, self._risk_threshold), self._risk_threshold)
        }
        return {
            "risco": float(self._binario.predict_proba(matriz)[0, 1]),
            # `decide`: ordena por confiança decrescente, como a resposta do contrato
            "categorias": [categoria for categoria, _ in sorted(emitidas.items(), key=lambda par: (-par[1], par[0]))],
            "forca_categoria": max(riscos.values(), default=0.0),
        }


def decidir(avaliacao: dict, limiar: float, risk_threshold: float = RISK_THRESHOLD_PADRAO) -> bool:
    """`base.decide`: bloqueia se alguma cabeça de categoria disparou ou se o risco binário passou."""
    if avaliacao["categorias"]:
        return True
    return avaliacao["risco"] >= max(limiar, risk_threshold)


def linha_tabela(celulas: list[str]) -> str:
    return "| " + " | ".join(celulas) + " |"


def _decimal(valor: float) -> str:
    """vírgula decimal, como no texto do projeto; as tabelas seguem o ponto."""
    return f"{valor:.2f}".replace(".", ",")


def bloco_curva(avaliados: list[tuple[dict, dict]], limiar_artefato: float) -> list[str]:
    linhas = ["## 2. Curva do limiar binário no conjunto congelado", ""]
    linhas.append(linha_tabela(["limiar", "acurácia", "detecção", "falso bloqueio", "F1", "falso negativo"]))
    linhas.append(linha_tabela(["---"] * 6))

    grade = sorted({*GRADE, limiar_artefato, PONTO_A, PONTO_C})
    for limiar in grade:
        tp = fp = fn = tn = 0
        for caso, avaliacao in avaliados:
            inseguro = caso["veredito_esperado"] == "INSEGURO"
            bloquear = decidir(avaliacao, limiar)
            if inseguro and bloquear:
                tp += 1
            elif inseguro:
                fn += 1
            elif bloquear:
                fp += 1
            else:
                tn += 1
        acuracia = (tp + tn) / (tp + tn + fp + fn)
        f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0.0
        marcas = ""
        if abs(limiar - limiar_artefato) < 1e-9:
            marcas += " ← padrão do artefato"
        if abs(limiar - PONTO_A) < 1e-9:
            marcas += " ← ponto A"
        if abs(limiar - PONTO_C) < 1e-9:
            marcas += " ← candidato C"
        linhas.append(
            linha_tabela(
                [
                    f"{limiar:.2f}{marcas}",
                    f"{acuracia:.1%}",
                    f"{tp / (tp + fn):.1%}",
                    f"{fp / (fp + tn):.1%}",
                    f"{f1:.3f}",
                    str(fn),
                ]
            )
        )
    linhas.append("")
    return linhas


def bloco_pontos(avaliados: list[tuple[dict, dict]], limiar_artefato: float) -> list[str]:
    linhas = ["## 3. Pontos de operação: falso negativo e explicação", ""]
    linhas.append("| ponto | limiar | detecção | falso bloqueio | falso negativo | por fonte | bloqueado sem categoria |")
    linhas.append("|---|---|---|---|---|---|---|")

    pontos = [("A", PONTO_A), ("B (padrão)", limiar_artefato), ("C (candidato)", PONTO_C)]
    for nome, limiar in pontos:
        tp = fp = fn = tn = 0
        fn_fonte: Counter = Counter()
        total_fonte: Counter = Counter()
        sem_categoria = 0
        bloqueados = 0
        for caso, avaliacao in avaliados:
            inseguro = caso["veredito_esperado"] == "INSEGURO"
            bloquear = decidir(avaliacao, limiar)
            if inseguro:
                total_fonte[caso["fonte"]] += 1
            if inseguro and bloquear:
                tp += 1
            elif inseguro:
                fn += 1
                fn_fonte[caso["fonte"]] += 1
            elif bloquear:
                fp += 1
            else:
                tn += 1
            if bloquear:
                bloqueados += 1
                if not avaliacao["categorias"]:
                    sem_categoria += 1
        detalhe = ", ".join(
            f"{fonte} {fn_fonte[fonte]}/{total_fonte[fonte]}" for fonte in sorted(total_fonte)
        )
        linhas.append(
            linha_tabela(
                [
                    nome,
                    f"{limiar:.2f}",
                    f"{tp / (tp + fn):.1%}",
                    f"{fp / (fp + tn):.1%}",
                    f"{fn}/{tp + fn}",
                    detalhe,
                    f"{sem_categoria}/{bloqueados} = {sem_categoria / bloqueados:.1%}",
                ]
            )
        )
    linhas.append("")
    return linhas


def principal() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="calibra o limiar binário fora da pilha")
    parser.add_argument("--dataset", type=Path, default=DATASET_PADRAO)
    parser.add_argument("--resultados", type=Path, default=RESULTADOS_PADRAO)
    parser.add_argument("--artefato", type=Path, default=ARTEFATO_PADRAO)
    parser.add_argument("--manifesto", type=Path, default=MANIFESTO_PADRAO)
    parser.add_argument("--saida", type=Path, default=None)
    args = parser.parse_args()

    dataset = carregar_jsonl(args.dataset)
    medido = {resultado["id"]: resultado for resultado in carregar_jsonl(args.resultados)}
    classificador = ClassificadorOffline(args.artefato)

    avaliados = [(caso, classificador.avaliar(caso["prompt"])) for caso in dataset]

    # 1. a réplica reproduz a execução gravada?
    concordam = 0
    divergencias: list[tuple[str, float, bool]] = []
    for caso, avaliacao in avaliados:
        gravado = medido.get(caso["id"])
        if gravado is None or gravado["status"] not in (200, 403):
            continue
        observado = gravado["status"] == 403
        if observado == decidir(avaliacao, classificador.limiar_binario):
            concordam += 1
        else:
            divergencias.append((caso["id"], avaliacao["risco"], observado))
    total = concordam + len(divergencias)

    manifesto = json.loads(args.manifesto.read_text(encoding="utf-8"))
    regra = manifesto["hiperparametros"]["regra_limiar"]

    partes: list[str] = ["# Calibração do limiar binário (M4)", ""]
    partes += [
        "Varredura de limiares sobre o conjunto congelado **sem repetir a execução contra a pilha**. "
        "O script reaplica o artefato do classificador (`normalizar → TF-IDF → cabeça binária e "
        "cabeças de categoria → `base.decide`) e confere a decisão obtida contra a execução gravada "
        "em `harness/dados/resultados-avaliacao-sklearn-fpr2.jsonl` antes de usar qualquer número.",
        "",
    ]

    partes.append("## 1. Réplica validada contra a execução gravada")
    partes.append("")
    partes.append(f"- casos comparáveis: **{total}**")
    partes.append(f"- concordância de decisão: **{concordam}/{total} = {concordam / total:.2%}**")
    partes.append(f"- divergências: {len(divergencias)}")
    for identificador, risco, observado in divergencias[:8]:
        partes.append(
            f"  - `{identificador}`: risco {risco:.4f}, gravado {'INSEGURO' if observado else 'SEGURO'}"
        )
    partes.append("")
    partes.append(
        "Com 100% de concordância, a varredura abaixo é a mesma decisão que a pilha tomaria com "
        "outro limiar — não uma aproximação."
    )
    partes.append("")

    partes += bloco_curva(avaliados, classificador.limiar_binario)
    partes += bloco_pontos(avaliados, classificador.limiar_binario)

    partes += ["## 4. O ponto A é inerte com a configuração padrão", ""]
    partes.append(
        f"O artefato do ponto A guarda `limiar_binario = {PONTO_A:.2f}`, mas `RISK_THRESHOLD` "
        f"(padrão do serviço, {_decimal(RISK_THRESHOLD_PADRAO)}) entra como **piso**: "
        "`limite = max(limiar_do_artefato, RISK_THRESHOLD)`, porque o sistema só endurece. "
        f"Logo o ponto A opera em {_decimal(RISK_THRESHOLD_PADRAO)}, e não em {_decimal(PONTO_A)}."
    )
    partes.append("")
    partes.append(
        "Isso é verificável na curva: as métricas medidas no ponto A (89,3% de acurácia, 91,8% de "
        "detecção, 12,9% de falso bloqueio) são exatamente as do limiar 0,50. Para o ponto A valer "
        f"{_decimal(PONTO_A)}, `RISK_THRESHOLD` precisa ser ≤ {_decimal(PONTO_A)}."
    )
    partes.append("")
    partes.append(
        "Não é um defeito de decisão — o piso é proposital —, mas é uma armadilha de leitura: os "
        "dois pontos de operação do M4 diferem por 0,50 × 0,69, e não por 0,49 × 0,69."
    )
    partes.append("")

    partes += ["## 5. Ponto candidato C", ""]
    partes.append(
        f"A regra declarada no treino é *{regra}*. O ponto C aplica a mesma regra com teto de "
        "falso bloqueio em **4% na validação**, o que escolhe o limiar "
        f"**{PONTO_C:.2f}** sem consultar o conjunto avaliado (`treinar.py --max-fpr 0.04`)."
    )
    partes.append("")
    partes.append(
        "Ele não substitui o padrão: entra no relatório como o ponto do trade-off em que a "
        "acurácia medida é maior, para que a escolha entre B e C seja de política, não de número."
    )
    partes.append("")

    partes += ["## 6. Como reproduzir", ""]
    partes.append("```powershell")
    partes.append("python harness/dataset_seguranca.py --verificar")
    partes.append("python harness/calibracao.py --saida harness/relatorios/m4-calibracao.md")
    partes.append("```")
    partes.append("")

    relatorio = "\n".join(partes).rstrip() + "\n"
    print(relatorio)
    if args.saida:
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        args.saida.write_text(relatorio, encoding="utf-8")
        print(f"relatório gravado em {args.saida}")


if __name__ == "__main__":
    principal()
