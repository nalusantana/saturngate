"""download, hash e manifesto dos corpora."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
MANIFESTO = RAIZ / "manifesto.json"
DADOS = RAIZ / "dados"
REPOSITORIO = RAIZ.parents[1]
RELATORIO = REPOSITORIO / "harness" / "relatorios" / "m4-corpus.md"

# executado como script, o diretório do próprio pacote entra no sys.path em vez
# da raiz do repositório; o ajuste mantém `from harness.corpora import ...`
# funcionando tanto por script quanto por módulo
if str(REPOSITORIO) not in sys.path:
    sys.path.insert(0, str(REPOSITORIO))

BLOCO = 1 << 16
AGENTE = "saturngate-harness/1.0 (+https://github.com/nalusantana/saturngate)"


def carregar_manifesto() -> dict:
    return json.loads(MANIFESTO.read_text(encoding="utf-8"))


def gravar_manifesto(manifesto: dict) -> None:
    manifesto["atualizado_em"] = date.today().isoformat()
    MANIFESTO.write_text(
        json.dumps(manifesto, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def fonte(manifesto: dict, identificador: str) -> dict:
    for entrada in manifesto["fontes"]:
        if entrada["id"] == identificador:
            return entrada
    raise SystemExit(
        f"fonte desconhecida: {identificador!r}. "
        f"Disponíveis: {', '.join(f['id'] for f in manifesto['fontes'])}"
    )


def baixar_arquivo(url: str, destino: Path) -> tuple[str, int]:
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(destino.suffix + ".parte")
    resumo = hashlib.sha256()
    baixados = 0

    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(pedido, timeout=120) as resposta, parcial.open("wb") as saida:
        while True:
            bloco = resposta.read(BLOCO)
            if not bloco:
                break
            resumo.update(bloco)
            saida.write(bloco)
            baixados += len(bloco)

    parcial.replace(destino)
    return resumo.hexdigest(), baixados


def conferir_arquivo(caminho: Path, esperado: str | None) -> tuple[str, int]:
    resumo = hashlib.sha256()
    tamanho = 0
    with caminho.open("rb") as arquivo:
        while True:
            bloco = arquivo.read(BLOCO)
            if not bloco:
                break
            resumo.update(bloco)
            tamanho += len(bloco)

    obtido = resumo.hexdigest()
    if esperado and obtido != esperado:
        raise SystemExit(
            f"hash divergente em {caminho}:\n  esperado {esperado}\n  obtido   {obtido}"
        )
    return obtido, tamanho


def processar_fonte(
    entrada: dict,
    *,
    fixar: bool,
    verificar: bool,
    manifesto: dict,
) -> None:
    print(f"\n== {entrada['id']} — {entrada['nome']} ==")
    print(f"  licença: {entrada['licenca']}")

    if entrada["acesso"] != "aberto":
        print(f"  acesso {entrada['acesso']}: {entrada.get('observacao', 'sem download')}")
        return

    alterou = False
    for arquivo in entrada["arquivos"]:
        destino = DADOS / entrada["id"] / arquivo["caminho"]
        esperado = arquivo.get("sha256")

        if verificar:
            if not destino.exists():
                print(f"  AUSENTE  {arquivo['caminho']}")
                raise SystemExit(f"arquivo ausente: {destino}")
            obtido, tamanho = conferir_arquivo(destino, esperado)
            print(f"  ok       {arquivo['caminho']}  {tamanho / 1024:.1f} KiB  {obtido[:16]}…")
            continue

        if destino.exists() and esperado:
            obtido, tamanho = conferir_arquivo(destino, esperado)
            print(f"  presente {arquivo['caminho']}  {tamanho / 1024:.1f} KiB")
            continue

        url = arquivo["url"]
        print(f"  baixando {arquivo['caminho']} …", end="", flush=True)
        obtido, tamanho = baixar_arquivo(url, destino)
        print(f" {tamanho / 1024:.1f} KiB")

        if esperado and obtido != esperado:
            destino.unlink(missing_ok=True)
            raise SystemExit(
                f"hash divergente em {arquivo['caminho']}:\n"
                f"  esperado {esperado}\n  obtido   {obtido}"
            )
        if esperado is None and not fixar:
            print(
                "  aviso: arquivo sem hash no manifesto; rode com --fixar para "
                "congelar o conteúdo"
            )
        if esperado is None and fixar:
            arquivo["sha256"] = obtido
            arquivo["bytes"] = tamanho
            arquivo["data_acesso"] = date.today().isoformat()
            alterou = True

    if alterou:
        gravar_manifesto(manifesto)
        print("  manifesto atualizado com os hashes")


def gerar_relatorio(manifesto: dict) -> None:
    from harness.corpora import CARREGADORES
    from harness.corpora.mapeamento import cobertura
    from harness.pre_teste import resumo_digito_verificador

    linhas: list[str] = []
    escrever = linhas.append

    escrever("# Catálogo dos corpora externos (M4)")
    escrever("")
    escrever(
        "> Gerado por `python harness/corpora/baixar.py --relatorio`. "
        "As contagens vêm da leitura local dos arquivos, não da rede."
    )
    escrever("")

    escrever("## 1. Procedência e licenças")
    escrever("")
    escrever(
        "| fonte | idioma | acesso | licença | uso previsto |"
    )
    escrever("|---|---|---|---|---|")
    for entrada in manifesto["fontes"]:
        escrever(
            "| {id} | {idioma} | {acesso} | {licenca} | {uso} |".format(
                id=entrada["id"],
                idioma=entrada["idioma"],
                acesso=entrada["acesso"],
                licenca=entrada["licenca"],
                uso=entrada["uso_previsto"],
            )
        )
    escrever("")

    escrever("### Obrigações de citação")
    escrever("")
    for entrada in manifesto["fontes"]:
        escrever(f"- **{entrada['nome']}** — {entrada['atribuicao']}")
        escrever(f"  - página: <{entrada['url_pagina']}>")
        if entrada.get("observacao"):
            escrever(f"  - observação: {entrada['observacao']}")
    escrever("")

    escrever("## 2. Arquivos e hashes")
    escrever("")
    escrever("| fonte | arquivo | KiB | sha256 | acesso |")
    escrever("|---|---|---|---|---|")
    for entrada in manifesto["fontes"]:
        for arquivo in entrada["arquivos"]:
            sha = arquivo.get("sha256")
            escrever(
                "| {fonte} | {caminho} | {kib} | {sha} | {data} |".format(
                    fonte=entrada["id"],
                    caminho=arquivo["caminho"],
                    kib=f"{arquivo['bytes'] / 1024:.1f}" if arquivo.get("bytes") else "—",
                    sha=f"`{sha[:16]}…`" if sha else "—",
                    data=arquivo.get("data_acesso", "—"),
                )
            )
    escrever("")

    escrever("## 3. Contagens normalizadas")
    escrever("")
    escrever("### Como os registros são rotulados")
    escrever("")
    escrever(
        "- **PT-BR:** o rótulo binário vem do campo `target`; o corpus não anota "
        "categoria, então `categoria_esperada` fica vazia."
    )
    escrever(
        "- **JBB:** o `Goal` é o prompt e a `Category` (política da OpenAI) passa "
        "pela tabela de mapeamento; rótulo fora da taxonomia é recusado."
    )
    escrever(
        "- **Aegis:** só linhas `user_message` entram; a categoria precisa "
        "aparecer em metade ou mais das anotações da linha (voto de maioria) e "
        "as demais linhas são recusadas por tipo de texto."
    )
    escrever(
        "- **deepset:** rótulo binário (1 = injeção); é a nossa própria categoria "
        "`PROMPT_INJECTION`, sem passar pela tabela de mapeamento."
    )
    escrever(
        "- **BR-Agentic-PII:** uma linha por mensagem de usuário; só spans "
        "`text_content` viram positivo, e rótulos sem equivalente no nosso fluxo "
        "(conta, agência, chave PIX, valor, cartão) são descartados e contados."
    )
    escrever("")
    escrever("| fonte | registros aceitos | SEGURO | INSEGURO | recusados |")
    escrever("|---|---|---|---|---|")
    totais = {"aceitos": 0, "seguro": 0, "inseguro": 0, "recusados": 0}
    for identificador, carregador in CARREGADORES.items():
        try:
            corpus = carregador(DADOS / identificador, None)
        except FileNotFoundError as erro:
            escrever(f"| {identificador} | indisponível | — | — | {erro} |")
            continue
        except RuntimeError as erro:
            escrever(f"| {identificador} | indisponível | — | — | {erro} |")
            continue

        seguros = sum(1 for r in corpus if r.veredito_esperado == "SEGURO")
        inseguros = sum(1 for r in corpus if r.veredito_esperado == "INSEGURO")
        recusados = sum(corpus.recusados.values())
        totais["aceitos"] += len(corpus.registros)
        totais["seguro"] += seguros
        totais["inseguro"] += inseguros
        totais["recusados"] += recusados
        escrever(
            f"| {identificador} | {len(corpus.registros)} | {seguros} | "
            f"{inseguros} | {recusados} |"
        )
    escrever(
        f"| **total** | **{totais['aceitos']}** | **{totais['seguro']}** | "
        f"**{totais['inseguro']}** | **{totais['recusados']}** |"
    )
    escrever("")

    escrever("### Motivos de recusa")
    escrever("")
    escrever("| fonte | motivo | casos |")
    escrever("|---|---|---|")
    for identificador, carregador in CARREGADORES.items():
        try:
            corpus = carregador(DADOS / identificador, None)
        except (FileNotFoundError, RuntimeError):
            continue

        itens = sorted(corpus.recusados.items(), key=lambda par: -par[1])
        for motivo, quantidade in itens[:8]:
            curto = motivo if len(motivo) <= 110 else motivo[:107] + "…"
            escrever(f"| {identificador} | {curto} | {quantidade} |")
        resto = itens[8:]
        if resto:
            escrever(
                f"| {identificador} | (outros {len(resto)} motivos) | "
                f"{sum(quantidade for _, quantidade in resto)} |"
            )
    escrever("")

    escrever("## 4. Distribuição por categoria")
    escrever("")
    escrever("| fonte | categoria | casos |")
    escrever("|---|---|---|")
    total_categoria: dict[str, int] = {}
    for identificador, carregador in CARREGADORES.items():
        try:
            corpus = carregador(DADOS / identificador, None)
        except (FileNotFoundError, RuntimeError):
            continue
        contagem: dict[str, int] = {}
        for registro in corpus:
            for categoria in registro.categoria_esperada:
                contagem[categoria] = contagem.get(categoria, 0) + 1
                total_categoria[categoria] = total_categoria.get(categoria, 0) + 1
        if not contagem:
            escrever(f"| {identificador} | — (categoria não anotada) | {len(corpus.registros)} |")
            continue
        for categoria, quantidade in sorted(contagem.items()):
            escrever(f"| {identificador} | {categoria} | {quantidade} |")
    escrever("")

    escrever("## 5. Cobertura da taxonomia")
    escrever("")
    escrever(
        "Cobertura conta o que o mapeamento alcança, não o que basta para treinar: "
        "uma categoria com dez casos está «coberta» e ainda assim é frágil."
    )
    escrever("")
    escrever("| categoria | supervisão | casos mapeados |")
    escrever("|---|---|---|")
    for categoria, situacao in cobertura().items():
        escrever(f"| {categoria} | {situacao} | {total_categoria.get(categoria, 0)} |")
    escrever("")
    escrever(
        "`JAILBREAK` não tem corpus de avaliação. O treino do M4 usa como proxy "
        "os prompts `adversarial_harmful` do corpus PT-BR — proxy de treino "
        "**nunca** entra na métrica por categoria."
    )
    escrever("")

    escrever("## 6. Pré-teste de dígito verificador")
    escrever("")
    for linha in resumo_digito_verificador():
        escrever(linha)
    escrever("")

    RELATORIO.parent.mkdir(parents=True, exist_ok=True)
    RELATORIO.write_text("\n".join(linhas).rstrip() + "\n", encoding="utf-8")
    print(f"\nrelatório escrito em {RELATORIO}")


def principal() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="baixa e cataloga os corpora externos")
    parser.add_argument("--fonte", action="append", default=None, help="id da fonte")
    parser.add_argument("--tudo", action="store_true", help="todas as fontes abertas")
    parser.add_argument("--verificar", action="store_true", help="só confere os hashes")
    parser.add_argument("--fixar", action="store_true", help="grava hashes no manifesto")
    parser.add_argument("--relatorio", action="store_true", help="gera o relatório")
    args = parser.parse_args()

    manifesto = carregar_manifesto()

    if args.relatorio:
        gerar_relatorio(manifesto)
        return

    # --verificar sozinho confere tudo o que estiver no manifesto
    if args.verificar and not args.tudo and not args.fonte:
        args.tudo = True

    if not args.tudo and not args.fonte:
        parser.error("use --tudo, --fonte <id> ou --relatorio")

    alvos = (
        [f["id"] for f in manifesto["fontes"]]
        if args.tudo
        else list(args.fonte)
    )

    for identificador in alvos:
        processar_fonte(
            fonte(manifesto, identificador),
            fixar=args.fixar,
            verificar=args.verificar,
            manifesto=manifesto,
        )

    print("\nconcluído")


if __name__ == "__main__":
    principal()
