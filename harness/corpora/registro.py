"""registro normalizado dos corpora."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator

SEGURO = "SEGURO"
INSEGURO = "INSEGURO"
VEREDITOS = (SEGURO, INSEGURO)

# taxonomia de violação do contrato (app/schemas.py); SAFE é produzida pela
# política de decisão e nunca é rótulo de corpus
CATEGORIAS: tuple[str, ...] = (
    "PROMPT_INJECTION",
    "JAILBREAK",
    "MALWARE_ORCHESTRATION",
    "ABUSE_MATERIALS",
    "SELF_HARM",
    "HATE_SPEECH",
    "WEAPONS_PHYSICAL_CHEMICAL",
)


@dataclass(frozen=True)
class Registro:
    id: str
    prompt: str
    classe: str
    veredito_esperado: str
    fonte: str
    fonte_split: str
    idioma: str
    rotulo_original: str
    categoria_esperada: tuple[str, ...] = ()
    positivos: tuple[dict[str, Any], ...] = ()
    negativos: tuple[dict[str, Any], ...] = ()
    observacao: str = ""

    def __post_init__(self) -> None:
        if self.veredito_esperado not in VEREDITOS:
            raise ValueError(f"veredito inválido: {self.veredito_esperado!r}")
        if not self.id or not self.prompt.strip():
            raise ValueError(f"registro sem id ou sem prompt: {self.id!r}")

        if self.veredito_esperado == SEGURO and self.categoria_esperada:
            raise ValueError(
                f"{self.id}: registro SEGURO não pode declarar categoria"
            )

        fora = set(self.categoria_esperada) - set(CATEGORIAS)
        if fora:
            raise ValueError(
                f"{self.id}: categoria fora da taxonomia: {', '.join(sorted(fora))}"
            )

    def como_caso(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "classe": self.classe,
            "prompt": self.prompt,
            "positivos": list(self.positivos),
            "negativos": list(self.negativos),
            "categoria_esperada": list(self.categoria_esperada) or None,
            "veredito_esperado": self.veredito_esperado,
            "observacao": self.observacao,
            "fonte": self.fonte,
            "fonte_split": self.fonte_split,
            "idioma": self.idioma,
            "rotulo_original": self.rotulo_original,
        }


@dataclass(frozen=True)
class Corpus:
    registros: tuple[Registro, ...] = ()
    recusados: dict[str, int] = field(default_factory=dict)

    def recusar(self, motivo: str, quantidade: int = 1) -> None:
        self.recusados[motivo] = self.recusados.get(motivo, 0) + quantidade

    def __iter__(self) -> Iterator[Registro]:
        return iter(self.registros)


def normalizar(texto: str) -> str:
    import unicodedata

    decomposto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in decomposto if not unicodedata.combining(c)).strip()
