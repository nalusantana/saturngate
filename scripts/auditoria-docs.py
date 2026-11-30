"""Auditoria de consistência da documentação e da configuração.

Verifica o que se pode provar por leitura do repositório:

1. todo link interno de Markdown aponta para um arquivo que existe;
2. toda variável de ambiente lida pelo código está documentada no `.env.example`, e
   nenhuma variável documentada ficou órfã;
3. todo número que o README cita tem respaldo em algum relatório publicado;
4. todo script citado em bloco de comando existe.

Roda no CI (`.github/workflows/ci.yml`, job `docs`) e localmente:

    python scripts/auditoria-docs.py

Sai com código 1 quando há inconsistência, para quebrar o CI.
"""

from __future__ import annotations

import re
import sys
import urllib.parse
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
IGNORAR_DIRETORIOS = {"venv", ".git", ".tools", "node_modules", "__pycache__", ".pytest_cache"}

LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
ENV_GO = re.compile(r'env(?:Int|Duration|Bool)?\("([A-Z][A-Z0-9_]+)"')
ENV_PY = re.compile(r'(?:environ\.get|getenv)\("([A-Z][A-Z0-9_]+)"')
ENV_COMPOSE = re.compile(r"\$\{([A-Z][A-Z0-9_]+)")
CAMPO_SETTINGS = re.compile(r"^    ([a-z][a-z0-9_]*): ", re.MULTILINE)
VARIAVEL_DOCUMENTADA = re.compile(r"^([A-Z][A-Z0-9_]*)=", re.MULTILINE)
SCRIPT_CITADO = re.compile(r"python\s+(harness/[\w/.\-]+\.py)")

# definidas pela imagem do mock (Compose/Dockerfile), não pelo operador
VARIAVEIS_INTERNAS = {"PORT", "MODEL_NAME"}

# números que o README afirma e que precisam existir em algum relatório
# 83,2% é a fração de português no conjunto congelado: estava escrita à mão em
# três lugares e sobreviveu a uma correção que mudou o valor nos relatórios,
# então passa a ser verificada como as demais.
NUMEROS_DO_README = ("88,7%", "82,8%", "6,1%", "17,2%", "46,8%", "0,612", "83,2%")


def arquivos(padrao: str, base: Path = RAIZ) -> list[Path]:
    return sorted(
        caminho
        for caminho in base.rglob(padrao)
        if not IGNORAR_DIRETORIOS & set(parte for parte in caminho.parts)
    )


def _relativo(caminho: Path) -> str:
    return caminho.relative_to(RAIZ).as_posix()


def _normalizar_numeros(texto: str) -> str:
    """compara proporções sem depender de vírgula ou ponto decimal"""
    return texto.replace(",", ".")


def auditar_links(markdowns: list[Path]) -> list[str]:
    problemas: list[str] = []
    for arquivo in markdowns:
        texto = arquivo.read_text(encoding="utf-8")
        # trecho entre crases é exemplo de sintaxe, não link
        texto = re.sub(r"`[^`]*`", "", texto)
        for alvo in LINK.findall(texto):
            alvo = alvo.strip()
            if alvo.startswith("<") and alvo.endswith(">"):
                alvo = alvo[1:-1]
            if alvo.startswith(("http://", "https://", "#", "mailto:")):
                continue
            alvo_limpo = urllib.parse.unquote(alvo.split("#")[0])
            if not alvo_limpo:
                continue
            if not (arquivo.parent / alvo_limpo).resolve().exists():
                problemas.append(f"{_relativo(arquivo)}: link quebrado -> {alvo}")
    return problemas


def _variaveis_lidas() -> set[str]:
    lidas: set[str] = set()
    for arquivo in arquivos("*.go"):
        lidas.update(ENV_GO.findall(arquivo.read_text(encoding="utf-8", errors="ignore")))
    for arquivo in arquivos("*.py"):
        lidas.update(ENV_PY.findall(arquivo.read_text(encoding="utf-8", errors="ignore")))

    # o Motor de Análise lê o ambiente pelo pydantic-settings: o campo vira a variável em caixa alta
    settings = RAIZ / "analyzer" / "app" / "config.py"
    if settings.exists():
        for campo in CAMPO_SETTINGS.findall(settings.read_text(encoding="utf-8")):
            lidas.add(campo.upper())

    return lidas


def auditar_variaveis() -> list[str]:
    exemplo = RAIZ / ".env.example"
    documentadas = set(VARIAVEL_DOCUMENTADA.findall(exemplo.read_text(encoding="utf-8")))
    lidas = _variaveis_lidas() - VARIAVEIS_INTERNAS

    compose = (RAIZ / "docker-compose.yml").read_text(encoding="utf-8")
    definidas_no_compose = set(ENV_COMPOSE.findall(compose)) | set(
        re.findall(r"^\s{6}([A-Z][A-Z0-9_]+):", compose, flags=re.MULTILINE)
    )

    problemas = [
        f".env.example: {nome} é lida pelo código e não está documentada"
        for nome in sorted(lidas - documentadas)
    ]
    problemas += [
        f".env.example: {nome} está documentada e não é lida em lugar nenhum"
        for nome in sorted(documentadas - lidas - definidas_no_compose)
    ]
    return problemas


def auditar_numeros() -> list[str]:
    readme = (RAIZ / "README.md").read_text(encoding="utf-8")
    relatorios = "\n".join(
        _normalizar_numeros(caminho.read_text(encoding="utf-8"))
        for caminho in arquivos("*.md", RAIZ / "harness" / "relatorios")
    )

    problemas: list[str] = []
    for numero in NUMEROS_DO_README:
        if numero not in readme:
            problemas.append(f"README: o número {numero} desapareceu")
        elif _normalizar_numeros(numero) not in relatorios:
            problemas.append(f"README cita {numero} e nenhum relatório publica o equivalente")
    return problemas


def auditar_scripts() -> list[str]:
    problemas: list[str] = []
    for arquivo in (RAIZ / "README.md", RAIZ / "harness" / "README.md"):
        for caminho in SCRIPT_CITADO.findall(arquivo.read_text(encoding="utf-8")):
            if not (RAIZ / caminho).exists():
                problemas.append(f"{arquivo.name}: script inexistente -> {caminho}")
    return problemas


def principal() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    markdowns = arquivos("*.md")
    grupos = {
        "links internos": auditar_links(markdowns),
        "variáveis de ambiente": auditar_variaveis(),
        "números do README": auditar_numeros(),
        "scripts citados": auditar_scripts(),
    }

    total = 0
    for titulo, problemas in grupos.items():
        print(f"### {titulo}: {len(problemas)} inconsistência(s)")
        for problema in problemas:
            print(f"  - {problema}")
        total += len(problemas)

    print(f"\n{len(markdowns)} arquivos Markdown auditados · total de inconsistências: {total}")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    raise SystemExit(principal())
