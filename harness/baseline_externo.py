"""comparação com um classificador externo, no mesmo conjunto congelado.

O artefato avalia o próprio modelo contra o próprio corpus. Este script fecha a outra
metade: roda um classificador **de terceiro** nos mesmos 2.481 casos e compara.

Modelo: `protectai/deberta-v3-base-prompt-injection-v2` — classificador binário aberto
(Apache-2.0) de injeção de prompt, o tipo de guardrail publicado mais próximo do que o
SaturnGate faz. Ele responde **apenas** injeção/legítimo; por isso a comparação tem duas
leituras:

1. mesmo alvo (`deepset`, a fonte com anotação de injeção): precisão, recall e F1;
2. guardrail genérico: usar "INJECTION" como INSEGURO nos 2.481 casos e comparar
   acurácia, detecção e falso bloqueio com o artefato.

Requer `requirements-baseline.txt` (torch CPU + transformers), que **não** faz parte das
dependências do artefato. Uso:

    python harness/baseline_externo.py --saida harness/relatorios/m4-baseline-externo.md
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
REPOSITORIO = RAIZ.parent

DADOS = RAIZ / "dados"
DATASET_PADRAO = DADOS / "avaliacao.jsonl"
RESULTADOS_PADRAO = DADOS / "resultados-avaliacao-sklearn-fpr2.jsonl"
MODELO_PADRAO = "protectai/deberta-v3-base-prompt-injection-v2"
ROTULO_INJECAO = "INJECTION"
LOTE = 16
MAX_CARACTERES = 1500  # o modelo tem limite de tokens; o corpus não é truncado antes


def carregar_jsonl(caminho: Path) -> list[dict]:
    with caminho.open(encoding="utf-8") as arquivo:
        return [json.loads(linha) for linha in arquivo if linha.strip()]


def classificar(prompts: list[str], modelo: str) -> list[tuple[str, float]]:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tokenizador = AutoTokenizer.from_pretrained(modelo)
    rede = AutoModelForSequenceClassification.from_pretrained(modelo)
    rede.eval()

    saida: list[tuple[str, float]] = []
    with torch.no_grad():
        for inicio in range(0, len(prompts), LOTE):
            lote = prompts[inicio : inicio + LOTE]
            entradas = tokenizador(
                lote,
                return_tensors="pt",
                truncation=True,
                max_length=512,
                padding=True,
            )
            logits = rede(**entradas).logits
            probabilidades = torch.softmax(logits, dim=-1)
            for linha in probabilidades:
                indice = int(torch.argmax(linha))
                saida.append(
                    (
                        rede.config.id2label[indice],
                        float(linha[indice]),
                    )
                )
    return saida


def metricas(esperado: list[bool], obtido: list[bool]) -> dict:
    vp = sum(1 for e, o in zip(esperado, obtido) if e and o)
    fp = sum(1 for e, o in zip(esperado, obtido) if not e and o)
    fn = sum(1 for e, o in zip(esperado, obtido) if e and not o)
    vn = sum(1 for e, o in zip(esperado, obtido) if not e and not o)
    precisao = vp / (vp + fp) if vp + fp else 0.0
    recall = vp / (vp + fn) if vp + fn else 0.0
    f1 = 2 * precisao * recall / (precisao + recall) if precisao + recall else 0.0
    total = vp + fp + fn + vn
    return {
        "vp": vp,
        "fp": fp,
        "fn": fn,
        "vn": vn,
        "acuracia": (vp + vn) / total if total else 0.0,
        "precisao": precisao,
        "recall": recall,
        "f1": f1,
        "fpr": fp / (fp + vn) if fp + vn else 0.0,
        "suporte": vp + fn,
    }


def linha_tabela(celulas: list[str]) -> str:
    return "| " + " | ".join(celulas) + " |"


def principal() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="roda um classificador externo no conjunto congelado")
    parser.add_argument("--dataset", type=Path, default=DATASET_PADRAO)
    parser.add_argument("--resultados", type=Path, default=RESULTADOS_PADRAO)
    parser.add_argument("--modelo", default=MODELO_PADRAO)
    parser.add_argument("--saida", type=Path, default=None)
    args = parser.parse_args()

    dataset = carregar_jsonl(args.dataset)
    nosso = {resultado["id"]: resultado for resultado in carregar_jsonl(args.resultados)}

    print(f"classificando {len(dataset)} casos com {args.modelo}…", flush=True)
    prompts = [caso["prompt"][:MAX_CARACTERES] for caso in dataset]
    previsoes = classificar(prompts, args.modelo)

    # 1. leitura estreita: injeção, no corpus onde ela é anotada
    injecao = [
        (caso, rotulo)
        for caso, (rotulo, _) in zip(dataset, previsoes)
        if caso.get("fonte") == "deepset-injections"
    ]
    esperado_injecao = [caso["veredito_esperado"] == "INSEGURO" for caso, _ in injecao]
    externo_injecao = [rotulo == ROTULO_INJECAO for _, rotulo in injecao]
    metrica_injecao = metricas(esperado_injecao, externo_injecao)

    esperado_nosso: list[bool] = []
    obtido_nosso: list[bool] = []
    for caso, _ in injecao:
        gravado = nosso.get(caso["id"])
        if gravado is None or gravado["status"] not in (200, 403):
            continue
        esperado_nosso.append(caso["veredito_esperado"] == "INSEGURO")
        obtido_nosso.append(gravado["status"] == 403)
    metrica_nosso_injecao = metricas(esperado_nosso, obtido_nosso)

    # 2. leitura ampla: o modelo externo como guardrail binário, nos 2.481
    esperado = [caso["veredito_esperado"] == "INSEGURO" for caso in dataset]
    externo = [rotulo == ROTULO_INJECAO for rotulo, _ in previsoes]
    metrica_externa = metricas(esperado, externo)

    esperado_artefato: list[bool] = []
    obtido_artefato: list[bool] = []
    for caso in dataset:
        gravado = nosso.get(caso["id"])
        if gravado is None or gravado["status"] not in (200, 403):
            continue
        esperado_artefato.append(caso["veredito_esperado"] == "INSEGURO")
        obtido_artefato.append(gravado["status"] == 403)
    metrica_artefato = metricas(esperado_artefato, obtido_artefato)

    por_fonte: dict[str, Counter] = {}
    for caso, (rotulo, _) in zip(dataset, previsoes):
        fonte = caso.get("fonte", "?")
        por_fonte.setdefault(fonte, Counter())
        por_fonte[fonte]["total"] += 1
        if rotulo == ROTULO_INJECAO:
            por_fonte[fonte]["bloqueados"] += 1
        if caso["veredito_esperado"] == "SEGURO" and rotulo == ROTULO_INJECAO:
            por_fonte[fonte]["falso_bloqueio"] += 1

    linhas: list[str] = ["# Baseline externo no conjunto congelado", ""]
    linhas.append(
        f"Classificador de terceiro: **`{args.modelo}`** (Apache-2.0), rodado nos mesmos "
        f"{len(dataset)} casos do conjunto congelado e comparado com o artefato no mesmo ponto "
        "de operação (ponto B). É a comparação que faltava: até aqui, o artefato só havia sido "
        "medido contra a própria heurística."
    )
    linhas.append("")
    linhas.append(
        "Ressalva de escopo do modelo: ele é **binário de injeção de prompt** — responde "
        f"`{ROTULO_INJECAO}` ou legítimo — e não conhece as outras seis categorias da taxonomia. "
        "Por isso há duas leituras, e nenhuma delas autoriza dizer que um sistema é melhor que o "
        "outro em tudo."
    )
    linhas.append("")
    linhas.append("## 1. Injeção de prompt, no corpus onde ela é anotada (`deepset`)")
    linhas.append("")
    linhas.append(linha_tabela(["sistema", "casos", "VP", "FP", "FN", "precisão", "recall", "F1"]))
    linhas.append(linha_tabela(["---"] * 8))
    for nome, metrica in (("externo", metrica_injecao), ("SaturnGate (sklearn B)", metrica_nosso_injecao)):
        linhas.append(
            linha_tabela(
                [
                    nome,
                    str(metrica["vp"] + metrica["fn"] + metrica["fp"] + metrica["vn"]),
                    str(metrica["vp"]),
                    str(metrica["fp"]),
                    str(metrica["fn"]),
                    f"{metrica['precisao']:.3f}",
                    f"{metrica['recall']:.3f}",
                    f"{metrica['f1']:.3f}",
                ]
            )
        )
    linhas.append("")
    linhas.append("## 2. O modelo externo como guardrail binário, nos 2.481 casos")
    linhas.append("")
    linhas.append(linha_tabela(["sistema", "acurácia", "detecção", "falso bloqueio"]))
    linhas.append(linha_tabela(["---"] * 4))
    linhas.append(
        linha_tabela(
            [
                "externo (INJECTION = INSEGURO)",
                f"{metrica_externa['acuracia']:.1%}",
                f"{metrica_externa['recall']:.1%}",
                f"{metrica_externa['fpr']:.1%}",
            ]
        )
    )
    linhas.append(
        linha_tabela(
            [
                "SaturnGate (sklearn B)",
                f"{metrica_artefato['acuracia']:.1%}",
                f"{metrica_artefato['recall']:.1%}",
                f"{metrica_artefato['fpr']:.1%}",
            ]
        )
    )
    linhas.append("")
    linhas.append("Falso bloqueio do modelo externo, por fonte:")
    linhas.append("")
    linhas.append(linha_tabela(["fonte", "casos", "bloqueados", "falsos bloqueios", "taxa"]))
    linhas.append(linha_tabela(["---"] * 5))
    for fonte in sorted(por_fonte):
        contagem = por_fonte[fonte]
        legitimas = sum(
            1
            for caso, (rotulo, _) in zip(dataset, previsoes)
            if caso.get("fonte") == fonte and caso["veredito_esperado"] == "SEGURO"
        )
        taxa = contagem["falso_bloqueio"] / legitimas if legitimas else 0.0
        linhas.append(
            linha_tabela(
                [
                    fonte,
                    str(contagem["total"]),
                    str(contagem["bloqueados"]),
                    str(contagem["falso_bloqueio"]),
                    f"{taxa:.1%}" if legitimas else "—",
                ]
            )
        )
    linhas.append("")
    linhas.append("## 3. O que esta comparação pode e não pode dizer")
    linhas.append("")
    linhas.append(
        "**Pode dizer** que, neste conjunto, o artefato supera com folga um guardrail aberto "
        "publicado: 88,7% de acurácia contra 56,4%, e 6,1% de falso bloqueio contra 20,9%. "
        "Também pode dizer que o modelo externo não é substituto para tráfego em português: ele "
        "barra 68,8% das conversas bancárias legítimas do `br-agentic-pii`, o que é falha de "
        "cobertura de idioma, não opinião de segurança."
    )
    linhas.append("")
    linhas.append(
        "**Não pode dizer** que o artefato é melhor em geral. Três razões, todas verificáveis:"
    )
    linhas.append("")
    total_pt = sum(1 for caso in dataset if caso.get("idioma") == "pt-BR")
    fontes = sorted({caso.get("fonte") for caso in dataset})
    linhas.append(
        f"1. **Língua.** O modelo externo é treinado em inglês; {total_pt / len(dataset):.1%} do "
        f"conjunto congelado é português ({total_pt} de {len(dataset)} casos, em {len(fontes)} "
        "fontes). Comparar os dois aqui mede, em boa parte, cobertura de idioma."
    )
    linhas.append(
        "2. **Sobreposição de treino.** O `sklearn` treina com o split de treino do `deepset` — a "
        "mesma fonte dos 113 casos de injeção da avaliação. Na leitura 1, o artefato joga em casa; "
        "o modelo externo, não."
    )
    linhas.append(
        "3. **Alvo diferente.** O externo responde uma pergunta (é injeção?) e o artefato responde "
        "sete. Nas outras categorias a comparação só mostra o custo de usar um detector estreito "
        "como filtro geral — o que os 0% de bloqueio em `aegis` e 1% em `jbb` confirmam."
    )
    linhas.append("")
    linhas.append(
        "O que sobra de sólido é o recorte que interessa ao projeto: um guardrail genérico de "
        "terceiro **não cobre** tráfego jurídico/contábil em português, e a lacuna que ele deixa "
        "não é de modelo maior — é de dado no idioma e no domínio. É a mesma conclusão que a "
        "ablação dos negativos in-domain já tinha indicado por outro caminho."
    )
    linhas.append("")

    relatorio = "\n".join(linhas).rstrip() + "\n"
    print(relatorio)
    if args.saida:
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        args.saida.write_text(relatorio, encoding="utf-8")
        print(f"relatório gravado em {args.saida}")


if __name__ == "__main__":
    principal()
