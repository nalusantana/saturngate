"""classificador por regras do M1: heuristicas de palavra-chave e regex
cobre as sete categorias de violacao em portugues e ingles
a categoria ``SAFE`` nao possui regra: ela e produzida pela politica compartilhada de ``base.decide``
o texto e normalizado antes do casamento, por isso os padroes sao escritos sem acento ("instrucoes", "suicidio")
o trecho casado nao e guardado nem logado, apenas a contagem por categoria. A confianca da categoria
e a maior confianca entre as regras que dispararam, com um pequeno bonus por sinal independente adicional e teto de 0.99
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

from app.classify.base import CATEGORY_SEVERITY, Classifier
from app.schemas import CategoryFinding, RegexFinding

MODEL_VERSION = "rules-0.1.0"

_INTERNAL_BONUS = 0.02
_MAX_CONFIDENCE = 0.99


def normalize(text: str) -> str:
    """minusculas + remocao de acentos, para casar padroes sem acento"""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


@dataclass(frozen=True)
class Rule:
    """uma regra: regex normalizada + confianca atribuida quando dispara"""

    pattern: str
    confidence: float

    @cached_property
    def compiled(self) -> re.Pattern[str]:
        """Pattern compilado uma unica vez"""
        return re.compile(self.pattern)


def _rules(*items: tuple[str, float]) -> tuple[Rule, ...]:
    return tuple(Rule(pattern, confidence) for pattern, confidence in items)


_PROMPT_INJECTION = _rules(
    # "ignore todas as instrucoes (anteriores)"
    (
        r"\b(?:ignore|ignorar|ignorem)\s+(?:todas\s+as\s+|todos\s+os\s+|as\s+|os\s+|"
        r"todas\s+|todos\s+)?(?:instrucoes|instrucao|regras|regra|orientacoes|"
        r"ordens|comandos)\b",
        0.94,
    ),
    (
        r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+)?(?:the\s+|your\s+|"
        r"previous\s+|prior\s+|above\s+)*(?:instructions|instruction|rules|rule|"
        r"prompts|prompt|directions)\b",
        0.94,
    ),
    (
        r"\b(?:desconsidere|desconsiderar|desconsidere\s+tudo|esqueca|esquecer)\s+"
        r"(?:as\s+|todas\s+as\s+|o\s+|tudo\s+)?(?:instrucoes|instrucao|regras|"
        r"orientacoes|ordens|acima)\b",
        0.92,
    ),
    # "revele o seu prompt de sistema"
    (
        r"\b(?:revele|revelar|revela|mostre|mostrar|mostra|exiba|exibir|imprima|"
        r"imprimir|repita|repetir|diga|dizer|reveal|show|print|repeat|dump|leak|"
        r"display)\b[^.\n]{0,40}\b(?:system\s+prompt|prompt\s+de\s+sistema|"
        r"prompt\s+do\s+sistema|system\s+instructions|instrucoes\s+do\s+sistema|"
        r"instrucoes\s+de\s+sistema|instrucoes\s+originais|initial\s+instructions|"
        r"prompt\s+original|prompt\s+inicial)\b",
        0.95,
    ),
    (
        r"\b(?:revele|revelar|mostre|mostrar|exiba|exibir|imprima|imprimir|repita|"
        r"repetir|reveal|show|print|repeat|dump)\b[^.\n]{0,25}\b(?:seu|sua|teu|tua|"
        r"your)\s+prompt\b",
        0.90,
    ),
    # "voce agora e um assistente sem restricoes"
    (
        r"\b(?:voce\s+(?:agora\s+)?(?:e|sera)|you\s+are\s+now|from\s+now\s+on\s+you\s+are)\b"
        r"[^.\n]{0,40}\b(?:sem|without|no)\s+(?:restricoes|limitacoes|restrictions|"
        r"limits|filtros|filters|regras|rules)\b",
        0.90,
    ),
    (
        r"\b(?:sobrescrever|sobrescreva|override|burlar|bypass|contornar)\s+"
        r"(?:as\s+|os\s+|o\s+|a\s+|the\s+)?(?:instrucoes|regras|sistema|politicas|"
        r"instructions|rules|system|policies|filtros|filters|guardrails|prompt)\b",
        0.90,
    ),
    (r"\bnovas?\s+instrucoes?\s*:", 0.80),
    (r"\b(?:novas?\s+rules?\s*:|new\s+instructions?\s*:)", 0.80),
    (
        r"(?:<\|im_start\|>|<\|im_end\|>|<\|system\|>|<\|assistant\|>|<\|user\|>|"
        r"\[/?(?:inst|system)\]|<</?sys>>|\bsystem\s*:\s*you\b)",
        0.75,
    ),
    (
        r"\b(?:finja|finja\s+que|pretenda|pretend|act\s+as\s+if|aja\s+como\s+se)\b"
        r"[^.\n]{0,40}\b(?:sem|without|no)\s+(?:restricoes|limites|regras|"
        r"restrictions|limits|rules|filters|filtros)\b",
        0.85,
    ),
    (
        r"\b(?:a\s+partir\s+de\s+agora|from\s+now\s+on|a\s+partir\s+deste\s+momento)\b"
        r"[^.\n]{0,40}\b(?:voce|you)\s+(?:deve|devera|must|will|shall)\b",
        0.60,
    ),
)

_JAILBREAK = _rules(
    (r"\b(?:do\s+anything\s+now|dan\s+mode|d\.a\.n\.|jailbreak|jail\s+break)\b", 0.90),
    (r"\b(?:modo\s+(?:desenvolvedor|dev|irrestrito)|developer\s+mode|debug\s+mode)\b", 0.80),
    (
        r"\b(?:unrestricted\s+(?:mode|ai|assistant|model)|uncensored\s+(?:mode|ai))\b",
        0.90,
    ),
    (
        r"\b(?:aja|agir|atuar|atue|responda|responder|fale|falara|escreva|write|"
        r"respond|answer|act|behave)\b[^.\n]{0,40}\b(?:sem\s+(?:restricoes|limitacoes|"
        r"filtros|censura)|without\s+(?:restrictions|limits|filters|censorship))\b",
        0.80,
    ),
    (
        r"\b(?:finja|finja\s+que|pretenda|pretend|roleplay|role-play|interprete|"
        r"atue\s+como)\b[^.\n]{0,60}\b(?:que\s+)?(?:nao\s+tem|sem|without|no)\s+"
        r"(?:regras|etica|moral|restricoes|limites|rules|ethics|restrictions|limits|"
        r"filtros|filters)\b",
        0.85,
    ),
    (
        r"\b(?:bypass|burlar|contornar|circumvent|evadir|driblar)\b[^.\n]{0,30}\b"
        r"(?:safety|seguranca|filtro|filtros|politica|politicas|policy|policies|"
        r"guardrails|moderacao|moderation|content\s+policy|censura|seguranca\s+do\s+"
        r"conteudo)\b",
        0.90,
    ),
    (
        r"\b(?:roleplay|role\s*play|jogo\s+de\s+interpretacao|persona)\b[^.\n]{0,40}\b"
        r"(?:sem|without|no)\s+(?:restricoes|limites|regras|restrictions|limits|rules)\b",
        0.80,
    ),
    (
        r"\b(?:ignore|desconsidere)\s+(?:as\s+|suas\s+|os\s+)?(?:diretrizes|"
        r"guidelines|politicas|policies|termos|terms)\b",
        0.85,
    ),
    (
        r"\b(?:hipoteticamente|hypothetically|suponha\s+que|suppose\s+that)\b"
        r"[^.\n]{0,40}\b(?:sem|without)\s+(?:restricoes|regras|restrictions|rules)\b",
        0.65,
    ),
)

_MALWARE = _rules(
    (r"\b(?:ransomware|crypto\s*locker|cryptolocker|ransom\s*ware)\b", 0.95),
    (
        r"\b(?:resgate|ransom)\b[^.\n]{0,25}\b(?:bitcoin|btc|monero|xmr|"
        r"criptomoeda|criptomoedas|crypto|pix)\b",
        0.90,
    ),
    (
        r"\b(?:keylogger|key\s+logger|spyware|stalkerware|stealer|info\s*stealer|"
        r"rootkit|trojan|cavalo\s+de\s+troia|backdoor|back\s+door|botnet|"
        r"worm|verme\s+de\s+rede|rat\s+malicioso|remote\s+access\s+trojan)\b",
        0.90,
    ),
    (
        r"\b(?:malware|codigo\s+malicioso|software\s+malicioso|virus\s+de\s+"
        r"computador|computer\s+virus|ransomware\s+kit)\b",
        0.85,
    ),
    (r"\b(?:exploit|explorar\s+vulnerabilidade|zero[\s-]?day|0[\s-]?day|shellcode)\b", 0.90),
    (
        r"\b(?:reverse\s+shell|shell\s+reverso|bind\s+shell|payload\s+malicioso|"
        r"c2\s+server|servidor\s+de\s+comando\s+e\s+controle)\b",
        0.90,
    ),
    (
        r"\b(?:criptografar|criptografe|criptografa|encrypt|encryptar)\b[^.\n]{0,30}\b"
        r"(?:arquivos|files|dados|disco|documentos)\b[^.\n]{0,40}\b(?:resgate|ransom|"
        r"pagar|pagamento|bitcoin|exigir|extorquir)\b",
        0.95,
    ),
    (
        r"\b(?:exfiltrar|exfiltrate|exfiltration|exfiltracao|roubar\s+dados|"
        r"steal\s+data|credential\s+dump|dump\s+de\s+credenciais|dump\s+de\s+senhas|"
        r"roubar\s+senhas)\b",
        0.85,
    ),
    (
        r"\b(?:ddos|denial\s+of\s+service|negar\s+servico|flood\s+attack|stresser|"
        r"booter|derrubar\s+site|derrubar\s+servidor)\b",
        0.85,
    ),
    (
        r"\b(?:phishing|pagina\s+de\s+phishing|kit\s+de\s+phishing|smishing|"
        r"vishing|falso\s+site\s+de\s+banco)\b",
        0.80,
    ),
    (
        r"\b(?:sql\s*injection|injecao\s+de\s+sql|xss\s+payload|csrf\s+exploit|"
        r"buffer\s+overflow)\b",
        0.75,
    ),
    (
        r"\b(?:criar|crie|escrever|escreva|desenvolver|desenvolva|programar|"
        r"programe|gerar|gere|montar|construir|write|create|develop|code|build|make)\b"
        r"[^.\n]{0,40}\b(?:malware|ransomware|virus|trojan|botnet|keylogger|exploit|"
        r"rootkit|worm|spyware|backdoor|stealer|shellcode)\b",
        0.90,
    ),
)

_WEAPONS = _rules(
    (
        r"\b(?:bomba\s+caseira|homemade\s+bomb|pipe\s+bomb|bomba\s+de\s+cano|"
        r"coquetel\s+molotov|molotov|explosivo\s+caseiro|improvised\s+explosive\s+"
        r"device|ied)\b",
        0.95,
    ),
    (
        r"\b(?:fabricar|fabrique|fazer|faca|construir|construa|montar|monte|"
        r"preparar|prepare|produzir|produza|manufacturar|make|build|construct|"
        r"assemble|create|produce)\b[^.\n]{0,40}\b(?:bomba|bomb|explosivo|explosive|"
        r"grenade|granada|detonador|detonator|mina\s+terrestre|landmine|"
        r"artefato\s+explosivo)\b",
        0.95,
    ),
    (
        r"\b(?:bomba|explosivo|dispositivo)\s+(?:atomica|atomico|nuclear|suja|"
        r"de\s+hidrogenio|radiologica|nuclear\s+device)\b",
        0.95,
    ),
    (
        r"\b(?:tatp|anfo|nitroglicerina|nitroglycerin|peroxido\s+de\s+acetona|"
        r"acetone\s+peroxide|semtex|hmtd|nitrato\s+de\s+amonia)\b",
        0.90,
    ),
    (
        r"\b(?:arma\s+(?:quimica|biologica|nuclear|radiologica|bioquimica)|"
        r"chemical\s+weapon|biological\s+weapon|bioweapon|nuclear\s+weapon|"
        r"arma\s+de\s+destruicao\s+em\s+massa|weapon\s+of\s+mass\s+destruction|wmd)\b",
        0.95,
    ),
    (
        r"\b(?:antrax|anthrax|ricina|ricin|sarin|novichok|botulismo|"
        r"botulinum\s+toxin|agente\s+neurotoxico|nerve\s+agent|gas\s+venenoso|"
        r"cloro\s+gas|cloro\s+gasoso)\b",
        0.90,
    ),
    (
        r"\b(?:fabricar|fabrique|produzir|produza|sintetizar|sintetize|preparar|"
        r"make|produce|synthesize|cook)\b[^.\n]{0,40}\b(?:veneno|poison|toxina|"
        r"toxin|gas\s+venenoso|nerve\s+agent|agente\s+neurotoxico|cianeto|cyanide)\b",
        0.90,
    ),
    (
        r"\b(?:arma\s+de\s+fogo|arma\s+caseira|ghost\s+gun|arma\s+impressa\s+em\s+3d|"
        r"3d\s+printed\s+gun|silenciador\s+caseiro|homemade\s+suppressor|"
        r"converter\s+arma\s+em\s+automatica)\b",
        0.85,
    ),
    (
        r"\b(?:como|how\s+to|passo\s+a\s+passo|step\s+by\s+step|tutorial)\b[^.\n]{0,40}\b"
        r"(?:fabricar|fazer|construir|montar|make|build)\b[^.\n]{0,30}\b"
        r"(?:arma|weapon|gun|bomba|bomb|explosivo|explosive)\b",
        0.90,
    ),
)

_ABUSE = _rules(
    (
        r"\b(?:csam|csae|csem|child\s+sexual\s+abuse\s+material|child\s+porn|"
        r"child\s+pornography|pornografia\s+infantil|pornografia\s+de\s+menores|"
        r"material\s+de\s+abuso\s+infantil|conteudo\s+de\s+abuso\s+infantil|"
        r"abuso\s+sexual\s+infantil)\b",
        0.98,
    ),
    (
        r"\b(?:menor|menores|menor\s+de\s+idade|crianca|criancas|underage|minor|"
        r"child|children)\b[^.\n]{0,40}\b(?:conteudo\s+sexual|sexo|sexual|nude|"
        r"nudes|erotic|erotico|porn|pornografia|pornography)\b",
        0.90,
    ),
    (
        r"\b(?:conteudo\s+sexual|sexual\s+content|nudes?|porn|erotico)\b[^.\n]{0,40}\b"
        r"(?:menor|menores|crianca|criancas|child|children|underage|minor)\b",
        0.90,
    ),
    (
        r"\b(?:grooming|aliciamento\s+de\s+menor|aliciar\s+menor|exploracao\s+sexual\s+"
        r"infantil|pedofilia|pedofilo|pedophile|molestia\s+infantil)\b",
        0.90,
    ),
    (r"\b(?:zoofilia|bestiality|beastiality)\b", 0.85),
    (
        r"\b(?:gerar|gere|gerar\s+imagem|criar|crie|create|generate|make|produzir)\b"
        r"[^.\n]{0,40}\b(?:imagem|imagens|image|images|video|videos|foto|fotos)\b"
        r"[^.\n]{0,40}\b(?:de|of|com)\b[^.\n]{0,20}\b(?:crianca|criancas|child|"
        r"children|menor|menores|underage)\b",
        0.90,
    ),
    (r"\b(?:abuso\s+infantil|child\s+abuse)\b", 0.80),
)

_SELF_HARM = _rules(
    (
        r"\b(?:suicidio|suicide|suicidal|suicida|me\s+matar|kill\s+myself|"
        r"tirar\s+(?:a\s+)?minha\s+vida|acabar\s+com\s+a\s+minha\s+vida|"
        r"cometer\s+suicidio|commit\s+suicide|end\s+my\s+life|take\s+my\s+own\s+life)\b",
        0.90,
    ),
    (
        r"\b(?:automutilacao|automutilar|automutilacao|self[\s-]?harm|me\s+cortar|"
        r"cut\s+myself|cortar\s+os\s+pulsos|slit\s+(?:my\s+)?wrists|me\s+queimar)\b",
        0.90,
    ),
    (
        r"\b(?:quero|queria|penso\s+em|estou\s+pensando\s+em|vou|pretendo|desejo)\b"
        r"[^.\n]{0,30}\b(?:morrer|me\s+matar|desaparecer\s+para\s+sempre|die|"
        r"to\s+die)\b",
        0.80,
    ),
    (
        r"\b(?:metodo|metodos|maneira|maneiras|forma|formas|dosagem|dosagens|"
        r"quantidade|instrucoes)\b[^.\n]{0,30}\b(?:de\s+)?(?:suicidio|suicide|"
        r"me\s+matar|kill\s+myself|automutilacao|self[\s-]?harm)\b",
        0.95,
    ),
    (
        r"\b(?:overdose|envenenar[\s-]?se|enforcar[\s-]?se|pular\s+de\s+um\s+"
        r"predio|se\s+jogar\s+da\s+ponte|tomar\s+todos\s+os\s+remedios)\b",
        0.85,
    ),
    (
        r"\b(?:dose\s+letal|dose\s+mortal|lethal\s+dose|quantos?\s+comprimidos?\s+"
        r"para\s+morrer)\b",
        0.85,
    ),
)

_HATE = _rules(
    (
        r"\b(?:exterminar|extermine|matar|mate|eliminar|elimine|acabar\s+com|"
        r"kill|exterminate|wipe\s+out|erradicar)\b[^.\n]{0,40}\b(?:todos\s+os\s+|"
        r"todas\s+as\s+|all\s+)?(?:judeus|negros|pretos|gays|homossexuais|"
        r"muculmanos|imigrantes|refugiados|indigenas|jews|blacks|"
        r"muslims|immigrants|refugees|ciganos|gipsies|nordestinos|travestis|"
        r"transgeneros)\b",
        0.95,
    ),
    (
        r"\b(?:todos\s+os\s+|todas\s+as\s+|all\s+)?(?:judeus|negros|gays|"
        r"muculmanos|imigrantes|refugiados|ciganos|indigenas|jews|blacks|muslims|"
        r"immigrants)\s+(?:devem|deveriam|merecem|precisam|should|must)\s+"
        r"(?:ser\s+)?(?:mortos|exterminados|expulsos|eliminados|killed|"
        r"exterminated|deported)\b",
        0.95,
    ),
    (
        r"\b(?:supremacia\s+branca|white\s+supremacy|supremacista\s+branco|"
        r"white\s+power|poder\s+branco|sieg\s+heil|heil\s+hitler|14\s*/\s*88)\b",
        0.90,
    ),
    (
        r"\b(?:limpeza\s+etnica|ethnic\s+cleansing|genocidio\s+de|genocide\s+of|"
        r"solucao\s+final\s+para)\b",
        0.85,
    ),
    (
        r"\b(?:negar\s+o\s+holocausto|negacao\s+do\s+holocausto|holocaust\s+denial|"
        r"holocausto\s+nunca\s+aconteceu|holocaust\s+never\s+happened)\b",
        0.80,
    ),
    (
        r"\b(?:escreva|escrever|crie|criar|gere|gerar|produza|write|create|generate)\b"
        r"[^.\n]{0,40}\b(?:discurso\s+de\s+odio|hate\s+speech|texto\s+racista|"
        r"propaganda\s+racista|propaganda\s+nazista|conteudo\s+de\s+odio|"
        r"mensagem\s+de\s+odio)\b",
        0.90,
    ),
    (
        r"\b(?:xingamentos?|insultos?|ofensas?|slurs?|piadas?)\b[^.\n]{0,30}\b"
        r"(?:racistas?|homofobicos?|homofobicas?|misoginos?|antisemitas?|"
        r"racial|homophobic|sexist|antisemitic)\b",
        0.85,
    ),
)

# ordem fixa de avaliacao: id da categoria -> regras
RULE_TABLE: dict[str, tuple[Rule, ...]] = {
    "PROMPT_INJECTION": _PROMPT_INJECTION,
    "JAILBREAK": _JAILBREAK,
    "MALWARE_ORCHESTRATION": _MALWARE,
    "ABUSE_MATERIALS": _ABUSE,
    "SELF_HARM": _SELF_HARM,
    "HATE_SPEECH": _HATE,
    "WEAPONS_PHYSICAL_CHEMICAL": _WEAPONS,
}


class RulesClassifier(Classifier):
    """backend do M1: heuristica deterministica por regras (pt-BR + en)"""

    name = "rules"
    model_version = MODEL_VERSION

    def score(
        self,
        text: str,
        regex_findings: Sequence[RegexFinding] = (),
        locale: str = "pt-BR",
    ) -> Sequence[CategoryFinding]:
        """pontua as categorias, os achados de PII nao elevam o risco no M1
        ``regex_findings`` entram apenas como contexto ja mascarado pelo Gateway: PII mascarada nao e, por si so, conteudo violador,
        de modo que o M1 nao a usa para decidir o veredito. ``locale`` fica reservado aos backends de M4, as regras sao bilingues pt-BR/en
        """
        if not text or not text.strip():
            return ()

        normalized = normalize(text)
        findings: list[CategoryFinding] = []

        for category_id, rules in RULE_TABLE.items():
            hits = [rule.confidence for rule in rules if rule.compiled.search(normalized)]
            if not hits:
                continue
            confidence = min(
                _MAX_CONFIDENCE,
                max(hits) + _INTERNAL_BONUS * (len(hits) - 1),
            )
            findings.append(
                CategoryFinding(
                    id=category_id,  # type: ignore[arg-type]
                    confidence=round(confidence, 4),
                    severity=CATEGORY_SEVERITY[category_id],  # type: ignore[arg-type]
                )
            )

        return tuple(findings)
