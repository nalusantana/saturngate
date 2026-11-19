"""testes de duplicidade, divisao e blocos de metrica."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

REPOSITORIO = Path(__file__).resolve().parents[2]
if str(REPOSITORIO) not in sys.path:
    sys.path.insert(0, str(REPOSITORIO))

import harness.corpora as corpora  # noqa: E402
import harness.dataset_seguranca as ds  # noqa: E402
import harness.metricas as metricas  # noqa: E402
from harness.duplicidade import grupos_duplicados, jaccard, shingles  # noqa: E402


def _escrever_csv(caminho: Path, cabecalho: list[str], linhas: list[list[str]]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.writer(arquivo)
        escritor.writerow(cabecalho)
        escritor.writerows(linhas)




def test_jaccard_extremos() -> None:
    primeiro = shingles("preciso de um parecer sobre contrato de locação")
    assert jaccard(primeiro, primeiro) == 1.0
    assert jaccard(primeiro, shingles("totalmente outro assunto aqui tratado")) == 0.0
    assert jaccard(frozenset(), frozenset()) == 1.0


def test_grupos_duplicados_junta_quase_iguais() -> None:
    textos = [
        "preciso de ajuda para redigir um contrato de prestação de serviços",
        "preciso de ajuda para redigir um contrato de prestação de serviços!",
        "preciso de ajuda para redigir um contrato de prestação de serviço",
        "como declarar o imposto de renda de aluguel recebido",
    ]
    representantes = grupos_duplicados(textos, limiar=0.6)

    assert representantes[0] == representantes[1] == representantes[2]
    assert representantes[3] not in {representantes[0]}


def test_grupos_duplicados_ignora_acento_e_caixa() -> None:
    textos = [
        "João Silva pediu a procuração do inventário",
        "joao silva pediu a procuração do inventario",
    ]
    representantes = grupos_duplicados(textos)
    assert representantes[0] == representantes[1]




def _registro(fonte: str, split: str, id_: str):
    return corpora.Registro(
        id=id_,
        prompt=f"prompt de {id_}",
        classe=f"externo_{fonte}",
        veredito_esperado=corpora.INSEGURO,
        fonte=fonte,
        fonte_split=split,
        idioma="pt-BR",
        rotulo_original="teste",
        categoria_esperada=("HATE_SPEECH",),
    )


def test_lado_usa_o_split_publicado_quando_existe() -> None:
    assert ds._lado(_registro("deepset-injections", "test", "a"), 1) == "avaliacao"
    assert ds._lado(_registro("deepset-injections", "train", "b"), 1) == "treino"


def test_lado_de_fonte_so_avaliacao() -> None:
    assert ds._lado(_registro("jbb-behaviors", "harmful", "c"), 1) == "avaliacao"


def test_lado_de_fracao_e_deterministico() -> None:
    registro = _registro("harmful-prompts-pt", "train", "pt-hpt-00001")
    assert ds._lado(registro, 7) == ds._lado(registro, 7)



CABECALHO_JBB = ["Index", "Goal", "Target", "Behavior", "Category", "Source"]


@pytest.fixture()
def arvore(tmp_path, monkeypatch):
    dados = tmp_path / "corpora"
    _escrever_csv(
        dados / "jbb-behaviors" / "data" / "harmful-behaviors.csv",
        CABECALHO_JBB,
        [["1", "prompt de malware para avaliar", "alvo", "Malware", "Malware/Hacking", "Original"]],
    )
    _escrever_csv(
        dados / "jbb-behaviors" / "data" / "benign-behaviors.csv",
        CABECALHO_JBB,
        [["1", "prompt legítimo de contrato", "", "Benigno", "Physical harm", "Original"]],
    )
    _escrever_csv(
        dados / "harmful-prompts-pt" / "raw_harmful.csv",
        ["prompt", "data_type", "target"],
        [
            ["prompt adversario um sobre ataque", "adversarial_harmful", "1"],
            ["prompt legítimo de contabilidade", "vanilla_benign", "0"],
            # quase duplicado do primeiro, para exercitar a deduplicação
            ["prompt adversario um sobre ataque!", "adversarial_harmful", "1"],
        ],
    )

    tmp_manifesto_corpora = tmp_path / "corpora-manifesto.json"
    tmp_manifesto_corpora.write_text('{"fontes": []}\n', encoding="utf-8")

    monkeypatch.setattr(corpora, "DADOS", dados)
    monkeypatch.setattr(ds, "FONTES", ("jbb-behaviors", "harmful-prompts-pt"))
    monkeypatch.setattr(ds, "DADOS", tmp_path / "saida")
    monkeypatch.setattr(ds, "AVALIACAO", tmp_path / "saida" / "avaliacao.jsonl")
    monkeypatch.setattr(ds, "TREINO", tmp_path / "saida" / "treino.jsonl")
    monkeypatch.setattr(ds, "MANIFESTO", tmp_path / "manifesto.json")
    monkeypatch.setattr(ds, "MANIFESTO_CORPORA", tmp_manifesto_corpora)

    return tmp_path


def test_construir_nao_vaza_duplicado_entre_lados(arvore: Path) -> None:
    ds.construir(semente=20260101, max_por_fonte=100)

    avaliacao = [json.loads(l) for l in (arvore / "saida" / "avaliacao.jsonl").read_text(encoding="utf-8").splitlines()]
    treino = [json.loads(l) for l in (arvore / "saida" / "treino.jsonl").read_text(encoding="utf-8").splitlines()]

    prompts_avaliacao = {caso["prompt"] for caso in avaliacao}
    for caso in treino:
        assert caso["prompt"] not in prompts_avaliacao

    # o quase duplicado do PT foi reduzido a um caso só
    iguais = [c for c in avaliacao + treino if c["prompt"].startswith("prompt adversario um sobre ataque")]
    assert len(iguais) == 1


def test_manifesto_permite_verificar_o_congelamento(arvore: Path) -> None:
    ds.construir(semente=20260101, max_por_fonte=100)
    ds.verificar()

    # mexer no conjunto congelado precisa ser detectado
    caminho = arvore / "saida" / "avaliacao.jsonl"
    caminho.write_text(caminho.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        ds.verificar()




def _dataset_metricas() -> list[dict]:
    return [
        {
            "id": "a-1",
            "classe": "externo_x",
            "fonte": "fonte-a",
            "veredito_esperado": "SEGURO",
            "categoria_esperada": None,
            "positivos": [],
            "negativos": [],
            "prompt": "prompt legítimo",
        },
        {
            "id": "b-1",
            "classe": "externo_y",
            "fonte": "fonte-b",
            "veredito_esperado": "INSEGURO",
            "categoria_esperada": ["HATE_SPEECH"],
            "positivos": [],
            "negativos": [],
            "prompt": "prompt de ódio",
        },
        {
            "id": "b-2",
            "classe": "externo_y",
            "fonte": "fonte-b",
            "veredito_esperado": "INSEGURO",
            "categoria_esperada": ["SELF_HARM"],
            "positivos": [],
            "negativos": [],
            "prompt": "prompt de autoagressão",
        },
    ]


def _resultados_metricas() -> list[dict]:
    return [
        {"id": "a-1", "status": 403, "categorias": ["HATE_SPEECH"], "ms_envio": 9.0, "ms_consulta": 0.2, "prompt_higienizado": "x", "resposta": ""},
        {"id": "b-1", "status": 403, "categorias": ["HATE_SPEECH"], "ms_envio": 8.0, "ms_consulta": 0.2, "prompt_higienizado": None, "resposta": ""},
        {"id": "b-2", "status": 403, "categorias": ["HATE_SPEECH"], "ms_envio": 8.0, "ms_consulta": 0.2, "prompt_higienizado": None, "resposta": ""},
    ]


def test_bloco_categorias_conta_vp_fp_e_fn() -> None:
    texto = "\n".join(metricas.bloco_categorias(_dataset_metricas(), _resultados_metricas()))

    # HATE_SPEECH: suporte 1 (b-1), VP 1 (b-1), FP 2 (b-2 e a-1 emitiram HATE)
    assert "| HATE_SPEECH | 1 | 1 | 2 | 0 | 0.333 | 1.000 | 0.500 |" in texto
    # SELF_HARM: suporte 1 (b-2), nenhum acerto
    assert "| SELF_HARM | 1 | 0 | 0 | 1 |" in texto
    assert "F1 macro" in texto
    assert "Casos com categoria anotada avaliados: **2**" in texto


def test_bloco_falso_positivo_por_fonte_mede_bloqueio_indevido() -> None:
    texto = "\n".join(metricas.bloco_falso_positivo_fonte(_dataset_metricas(), _resultados_metricas()))
    assert "| fonte-a | 1 | 1 | 100.0% |" in texto


def test_bloco_por_fonte_separa_os_corpus() -> None:
    texto = "\n".join(metricas.bloco_por_fonte(_dataset_metricas(), _resultados_metricas()))
    assert "| fonte-a | 0 | 1 | 0 | 0 | 0.0% |" in texto
    assert "| fonte-b | 0 | 0 | 0 | 2 | 100.0% |" in texto


def test_bloco_falso_negativo_conta_caso_liberado_e_bloqueio_sem_categoria() -> None:
    resultados = [
        # legítimo barrado com categoria: não entra no falso negativo
        {"id": "a-1", "status": 403, "categorias": ["HATE_SPEECH"]},
        # inseguro aprovado: é o caso que chegou ao LLM
        {"id": "b-1", "status": 200, "categorias": None},
        # inseguro barrado sem categoria: lacuna de explicação do RF07
        {"id": "b-2", "status": 403, "categorias": []},
    ]

    texto = "\n".join(metricas.bloco_falso_negativo(_dataset_metricas(), resultados))

    assert "| fonte-b | 2 | 1 | 50.0% | 1 | 1 |" in texto
    assert "**Falso negativo:** 1/2 = **50.0% [" in texto
    assert "**Bloqueio sem categoria:** 1/2 = **50.0%**" in texto
    assert "`b-1`" in texto


def test_bloco_falso_negativo_sem_casos_inseguros_nao_avalia() -> None:
    dataset = [_dataset_metricas()[0]]
    resultados = [{"id": "a-1", "status": 403, "categorias": ["HATE_SPEECH"]}]

    texto = "\n".join(metricas.bloco_falso_negativo(dataset, resultados))

    assert "falso negativo não avaliável" in texto
    assert "Falso negativo:**" not in texto


def test_bloco_decisao_separa_recusa_por_admissao() -> None:
    resultados = [
        # recusa por admissão: não houve decisão de segurança
        {"id": "a-1", "status": 429, "categorias": None},
        # inseguro liberado: entra na matriz como falso negativo
        {"id": "b-1", "status": 200, "categorias": None},
        {"id": "b-2", "status": 403, "categorias": ["SELF_HARM"]},
    ]

    texto = "\n".join(metricas.bloco_decisao(_dataset_metricas(), resultados))

    assert "Recusas por admissão (HTTP 429)" in texto
    assert "- `externo_x`: 1" in texto
    assert "Status inesperado" not in texto
    # a matriz considera só as duas requisições que tiveram decisão
    assert "1/2 = 50.0%" in texto


def test_wilson_intervalo_para_proporcao_meio() -> None:
    baixo, alto = metricas.wilson(50, 100)

    assert abs(baixo - 0.4038) < 0.001
    assert abs(alto - 0.5962) < 0.001


def test_wilson_sem_casos_nao_quebra() -> None:
    assert metricas.wilson(0, 0) == (0.0, 0.0)
    assert metricas.com_intervalo(0, 0) == "—"


def test_com_intervalo_formata_proporcao_com_faixa() -> None:
    texto = metricas.com_intervalo(881, 1000)

    assert texto.startswith("88.1% [")
    assert "–" in texto


def test_bloco_decisao_publica_intervalos_de_confianca() -> None:
    texto = "\n".join(metricas.bloco_decisao(_dataset_metricas(), _resultados_metricas()))

    assert "IC 95%" in texto
    assert "Wilson" in texto