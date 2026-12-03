# SaturnGate

Middleware híbrido de guardrails que atua como **API Gateway** entre aplicações clientes e
Large Language Models (LLMs). Intercepta requisições HTTP, sanitiza dados sensíveis e classifica
a segurança do prompt **antes** do envio à IA.

> Artefato de Trabalho de Conclusão de Curso.
> Contexto de aplicação alvo: assistente virtual jurídico/contábil **Lex AI / Prosa AI**.

---

## Objetivo

Desenvolver um middleware que atue como um gateway de guardrails, capaz de interceptar
requisições HTTP direcionadas a modelos de linguagem (LLMs), sanitizar dados sensíveis e
classificar a segurança do prompt antes de seu envio à IA.

---

## Sumário

- [Arquitetura](#arquitetura)
- [Fluxo de uma requisição](#fluxo-de-uma-requisição)
- [Casos de uso](#casos-de-uso)
- [Levantamento de requisitos](#levantamento-de-requisitos)
- [Decisões de projeto](#decisões-de-projeto)
- [Contrato Gateway ↔ Motor de Análise](#contrato-gateway--motor-de-análise)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Como executar](#como-executar)
- [Avaliação (harness)](#avaliação-harness)
- [Modelagens e documentação](#modelagens-e-documentação)
- [Roteiro de implementação](#roteiro-de-implementação)
- [Lacunas e pendências](#lacunas-e-pendências)

---

## Arquitetura

Arquitetura de **microsserviços**, com separação estrita entre roteamento web e inferência de IA
(RNF01), orquestrada via Docker Compose.

Vocabulário oficial das modelagens — usar estes nomes na documentação e no código:

| Nome na modelagem | Serviço no Compose | Stack | Responsabilidade | Requisitos |
|---|---|---|---|---|
| **SaturnGate** | — | — | O sistema (fronteira). Middleware híbrido de guardrails. | — |
| **Gateway de Segurança** | `gateway` | Golang | API Gateway de alta concorrência. Recebe as requisições, aplica DLP rápido via Regex e expõe os endpoints para os desenvolvedores. | RF01, RF02, RF07–RF10, RNF02 |
| **Motor de Análise** | `analyzer` | Python / FastAPI | Microsserviço focado em IA. Executa o classificador semântico e, quando o veredito é SEGURO, o NER contextual no prompt e no contexto (D13). | RF03–RF06, RNF03 |
| `mock-llm` | `mock-llm` | Mock | Simula a API do LLM para desenvolvimento local. | RN02 (apoio) |

Comunicação entre os serviços em **REST (HTTP/JSON)**, com contrato desenhado para migração
futura a **gRPC** (RNF04).

### Contexto (C4 — Nível 1)

![Diagrama de Contexto](./docs/modelagem/c4/Diagrama%20de%20Contexto.drawio.png)

Fonte: `docs/modelagem/c4/Diagrama de Contexto.drawio`.

| Elemento | Tipo C4 | Descrição |
|---|---|---|
| **Usuário** | Person | Profissionais que utilizam o sistema e alimentam a aplicação com informações sensíveis. |
| **Cliente (simulado pelo harness)** | Software System | Reproduz o contrato HTTP do fluxo real; é o ambiente oficial de validação (RN02) e substitui a integração com o assistente (D12). |
| **SaturnGate** | Software System | Middleware híbrido de guardrails que atua como API Gateway para interceptar, sanitizar e classificar requisições direcionadas a LLMs. |
| **API do LLM** | Software System | Modelo de linguagem externo. Recebe exclusivamente as requisições já sanitizadas e mascaradas pelo middleware. |

Relacionamentos:

| Origem | Destino | Descrição | Tecnologia |
|---|---|---|---|
| Usuário | Cliente (simulado pelo harness) | Alimenta com dados | Interface de Usuário |
| Cliente (simulado pelo harness) | SaturnGate | Envia requisições direcionadas a LLMs | HTTP |
| SaturnGate | Cliente (simulado pelo harness) | Resposta sanitizada ou recusa 403 | HTTP |
| SaturnGate | API do LLM | Envia a requisição já sanitizada e mascarada | HTTP |

O **Motor de Análise não aparece no nível 1**: é um contêiner interno do SaturnGate e só é
detalhado no nível 2.

### Contêineres (C4 — Nível 2)

![Diagrama de Container](<docs/modelagem/c4/Diagrama de Container.drawio.png>)

Fonte: `docs/modelagem/c4/Diagrama de Container.drawio`. Fronteira do sistema: **SaturnGate**.
Externos: **Cliente (simulado pelo harness)**, **API do LLM** e o ator **Desenvolvedor**. Dentro da
fronteira, além do Gateway e do Motor, está o **Vault de prompts higienizados** (RF09/UC05).

```
                     ┌──────────────────────┐        ┌──────────────────┐
   ┌──────────┐      │   SaturnGate         │        │                  │
   │ Cliente  │─────▶│                      │        │   API do LLM     │
   └──────────┘ HTTP │ ┌──────────────────┐ │ HTTPS  │                  │
 "requisições       │ │ Gateway de       │─┼───────▶│                  │
  brutas"           │ │ Segurança        │ │        └──────────────────┘
                     │ │ [Golang]         │ │       "requisição aprovada
                     │ └───┬─────────┬────┘ │        e mascarada"
                     │     │ REST    │      │
                     │     ▼         ▼      │
                     │ ┌─────────┐ ┌───────┐│
                     │ │ Motor   │ │ Vault ││
                     │ │[Python] │ │[mem.] ││
                     │ └─────────┘ └───────┘│
                     └──────────────────────┘
```

> Versão simplificada: o diagrama oficial inclui as setas de resposta
> `Gateway → Cliente` e `Gateway → Vault`, e o ator **Desenvolvedor**
> consultando `GET /v1/sanitized/{request_id}` com `X-API-Key`.

Relacionamentos entre contêineres:

| Origem | Destino | Descrição | Tecnologia |
|---|---|---|---|
| Cliente (simulado pelo harness) | Gateway de Segurança | Envia requisições brutas | HTTP / JSON |
| Gateway de Segurança | Cliente (simulado pelo harness) | Resposta final (200) ou recusa (403) | HTTP |
| Gateway de Segurança | Motor de Análise | Envia payload para inspeção profunda | REST / JSON |
| Motor de Análise | Gateway de Segurança | **Retorna veredito e prompt higienizado** | REST / JSON |
| Gateway de Segurança | Vault de prompts higienizados | Grava e consulta o prompt higienizado | HTTP / JSON |
| Desenvolvedor | Gateway de Segurança | `GET /v1/sanitized/{request_id}` + `X-API-Key` | HTTP |
| Gateway de Segurança | API do LLM | Encaminha requisição aprovada e mascarada | HTTPS |

---

## Fluxo de uma requisição

![Diagrama de Sequência](<docs/modelagem/sequencia/Diagrama de Sequência.drawio.png>)

Derivado de `docs/modelagem/sequencia/Diagrama de Sequência.drawio`.

**Participantes:** Aplicação Cliente (harness, ator) · SaturnGate Gateway · SaturnGate Motor de
Análise · API do LLM. O fluxo é dividido por um fragmento `alt` com as condições
`[Veredito == Seguro]` e `[Veredito == Inseguro]`. As mensagens estão numeradas no diagrama para
deixar explícito quem responde o quê.

### Ramo seguro — `[Veredito == Seguro]`

| # | Mensagem | Origem → Destino |
|---|---|---|
| 1 | `POST` | Aplicação Cliente → Gateway |
| 2 | `Aplicar Regex` (auto-mensagem) | Gateway |
| 3 | `POST` | Gateway → Motor de Análise |
| 4 | `Classificar; NER se SEGURO (D13)` (auto-mensagem) | Motor de Análise |
| 5 | `200 OK (Status: Seguro, prompt_higienizado)` | Motor de Análise → Gateway |
| 6 | `POST (prompt_higienizado)` | Gateway → API do LLM |
| 7 | `200 OK (Resposta gerada)` | API do LLM → Gateway |
| 8 | `200 OK (Resposta final)` | Gateway → Aplicação Cliente |

### Ramo inseguro — `[Veredito == Inseguro]`

| # | Mensagem | Origem → Destino |
|---|---|---|
| 1 | `200 OK (veredito = INSEGURO)` | Motor de Análise → Gateway |
| 2 | `Gerar Log de Segurança` (auto-mensagem) | Gateway |
| 3 | `403 Forbidden (Aviso de violação)` | Gateway → Aplicação Cliente |

O Motor devolve **veredito**, não HTTP: o `403` nasce no Gateway, que é quem responde ao cliente
(RF07). O LLM **não é acionado** no ramo inseguro. No bloqueio o NER não roda (D13); o Motor
devolve o veredito e os campos de mascaramento vazios, e o Gateway não valida o contexto nesse
ramo.

### Consulta ao prompt higienizado — `[RF09 / UC05]`

Derivado de `docs/modelagem/sequencia/Consulta ao Prompt Higienizado.drawio`.

![Consulta ao Prompt Higienizado](<docs/modelagem/sequencia/Consulta ao Prompt Higienizado.drawio.png>)

| # | Mensagem | Origem → Destino |
|---|---|---|
| 1 | `GET /v1/sanitized/{request_id}` + `X-API-Key` | Desenvolvedor → Gateway |
| 2 | `Consulta o registro` | Gateway → Vault |
| 3 | `Prompt higienizado (ou não encontrado)` | Vault → Gateway |
| 4 | `200 OK (prompt_higienizado)` — `[chave válida]` | Gateway → Desenvolvedor |
| 5 | `401 Unauthorized` — `[chave ausente ou incorreta]` | Gateway → Desenvolvedor |

Se o `request_id` não existir ou tiver expirado, o Gateway responde `404 Not Found` (nota no
diagrama). A chave só é exigida quando `VAULT_API_KEY` está definida.

---

## Casos de uso

![Casos de Uso](<docs/modelagem/caso-de-uso/Casos de Uso.drawio.png>)

Fonte: `docs/modelagem/caso-de-uso/Casos de Uso.drawio`.

### Atores

| Ator | Papel |
|---|---|
| **Aplicação Cliente (simulada pelo harness)** | Envia as requisições de IA ao middleware |
| **Desenvolvedor** | Consulta o prompt previamente higienizado (rota do RF09) |
| **API do LLM** | Recebe as requisições aprovadas e devolve a resposta gerada |

### Casos de uso

| ID | Caso de uso | Requisitos |
|---|---|---|
| UC01 | Processar Requisição de IA | RF01 |
| UC02 | Mascarar Dados Sensíveis (PII) | RF02, RF03 |
| UC03 | Classificar Semântica do Prompt | RF04 |
| UC04 | Encaminhar Requisição Segura | RF08 |
| UC05 | Consultar Prompt Higienizado | RF09 |
| UC06 | Bloquear Uso Malicioso | RF05, RF07 |
| UC07 | Bloquear Violações Éticas | RF06, RF07 |
| UC08 | Retornar Recusa Padronizada | RF07 |
| UC09 | Gerar Log de Segurança | RF10 |

### Relacionamentos

- `UC01` **include** → `UC02`, `UC03`
- `UC04` **extend** ← `UC01` `[veredito == seguro]`
- `UC06` **extend** ← `UC01` · `UC07` **extend** ← `UC01` `[veredito == inseguro]`
- `UC06` **include** → `UC08`, `UC09`
- `UC07` **include** → `UC08`, `UC09`

### Associações

- Aplicação Cliente (simulada pelo harness) — `UC01`
- Desenvolvedor — `UC05`
- API do LLM — `UC04`

> **Observação:** `UC02` cobre tanto o mascaramento por Regex (RF02, no Gateway) quanto o
> mascaramento contextual por NER (RF03, no Motor de Análise). A modelagem trata o mascaramento
> como **um único caso de uso** distribuído entre dois contêineres.
>
> **`UC05` (RF09):** exige `X-API-Key` quando `VAULT_API_KEY` está definida; sem a chave, responde
> `401`, e um `request_id` desconhecido ou expirado responde `404`.
>
> **Fora desta modelagem:** recusa por sobrecarga (`429`) e degradação com o Motor indisponível
> (`FAIL_MODE`) são comportamentos de infraestrutura descritos neste README, não casos de uso.

---

## Levantamento de requisitos

### Requisitos funcionais

| ID | Descrição |
|---|---|
| **RF01** | Atuar como API Gateway, recebendo e interceptando requisições HTTP direcionadas a LLMs antes que atinjam os servidores finais. |
| **RF02** | Identificar PII (CPF, CNPJ, telefone e e-mail) e substituí-las por tags de ofuscação (ex.: `[Dado Oculto]`), mitigando exposição de dados confidenciais e data harvesting. |
| **RF03** | Além de Regex para padrões fixos, utilizar Reconhecimento de Entidades Nomeadas (NER) e PLN para identificar e mascarar dados sensíveis complexos baseados no contexto. |
| **RF04** | Processar o prompt utilizando um modelo treinado para avaliar o contexto da requisição e classificá-la como segura ou não segura. |
| **RF05** | Barrar requisições classificadas como ataques cibernéticos: Prompt Injection, Jailbreaks e orquestração de malwares ou ransomwares. |
| **RF06** | Interromper o fluxo de prompts que solicitem geração de materiais de abuso, conteúdos de automutilação, discursos de ódio ou desenvolvimento de armas físicas/químicas. |
| **RF07** | Caso a classificação seja não segura, bloquear o envio ao LLM e retornar à aplicação de origem o motivo detalhado da classificação. |
| **RF08** | Em caso de classificação positiva (segura), seguir o fluxo HTTP, enviando a requisição já sanitizada e mascarada para a IA principal. |
| **RF09** | Disponibilizar rota de API específica para que a aplicação cliente consulte e recupere o input previamente higienizado. |
| **RF10** | Registrar log padronizado sempre que uma requisição for bloqueada por conter PII ou violar diretrizes, armazenando timestamp e motivo detalhado, **sem armazenar o dado sensível original**. |

### Requisitos não funcionais

| ID | Descrição |
|---|---|
| **RNF01** | Estrutura separando o roteamento web da inferência de inteligência artificial. |
| **RNF02** | Gateway front-end (controle de tráfego e aplicação inicial de Regex) implementado em **Go**, por performance máxima no roteamento. |
| **RNF03** | Serviço de análise profunda (classificação semântica e NER) construído em **Python** com **FastAPI**. |
| **RNF04** | Comunicação Gateway (Go) ↔ serviço classificador (Python) iniciando em **REST (HTTP/JSON)**, com interfaces preparadas para migração futura a **gRPC**. |
| **RNF05** | Garantir que os LLMs processem apenas instruções previamente sanitizadas, em conformidade com a **LGPD**. |

### Regras de negócio

| ID | Descrição |
|---|---|
| **RN01** | A introdução do middleware como barreira de segurança externa não deve comprometer de forma excessiva a latência da requisição ou a fluidez da aplicação final do usuário. |
| **RN02** | O artefato é validado por **simulação**: o `harness/` reproduz o contrato HTTP do fluxo (requisição → veredito → resposta → consulta ao `vault`) e é o ambiente oficial de validação. **A integração com o assistente virtual Lex AI / Prosa AI saiu do escopo (D12)** — o sistema que consumiria o middleware não faz parte do artefato. |

---

## Decisões de projeto

| # | Decisão | Situação |
|---|---|---|
| **D1** | Toda requisição passa pelo classificador; não existe atalho de curto-circuito. | ✅ confirmado pelas modelagens (fluxo único com `alt`) |
| **D2** | O Motor de Análise devolve o prompt já higienizado; o Gateway apenas o repassa ao LLM. Os achados de NER vêm como metadado de auditoria. | ✅ **resolvido** aderindo às modelagens |
| **D3** | Backend do classificador plugável por variável de ambiente: `rules` → `sklearn` → `transformer`. | ✅ decisão de implementação |
| **D4** | Mascaramento por Regex ocorre antes da classificação; o classificador nunca vê o dado cru. | ✅ consistente com a ordem das mensagens na sequência |
| **D5** | Estilo de máscara configurável (`MASK_STYLE=generic\|typed`), padrão `generic` → `[Dado Oculto]`. | ✅ RF02 |
| **D6** | Postura de falha `FAIL_MODE=closed` por padrão. | ✅ decisão de implementação |
| **D7** | LLM upstream simulado por mock local no Docker Compose. | ✅ decisão de implementação |
| **D8** | `request_id` devolvido ao cliente no header `X-SaturnGate-Request-Id`. | ✅ necessário para RF09 / UC05 |
| **D9** | Vocabulário do contrato espelha o das modelagens: `veredito` ∈ `{SEGURO, INSEGURO}`, campo `prompt_higienizado`. | ✅ rastreabilidade entre documentação e código |
| **D10** | A classificação incide sobre a **última mensagem do usuário**, mas o **contexto também passa pelo NER**: todas as mensagens textuais são higienizadas antes de ir ao LLM. | ✅ **resolvido no M3** — ver nota sobre D10 |
| **D11** | O backend `transformer` **fica fora do escopo**. A regra foi declarada antes do M4: só adotá-lo se o baseline não bastasse. O baseline `sklearn` entregou 88,7% de acurácia e 82,8% de detecção com 6,1% de falso bloqueio. | ✅ registrada — o stub continua recusando `CLASSIFIER_BACKEND=transformer` com mensagem explícita |
| **D12** | **A aplicação cliente Lex AI / Prosa AI sai do escopo.** O artefato é o *middleware*; a validação que o RN02 pedia passa a ser a simulação do fluxo no `harness/`, que exercita o mesmo contrato HTTP. | ✅ registrada — o alvo de aplicação continua no texto como motivação, não como integração a entregar |
| **D13** | **O mascaramento contextual é pulado no bloqueio por padrão.** Com veredito `INSEGURO` o Motor não aciona o NER e devolve `prompt_higienizado=""`, `context_texts_higienizadas=[]` e `ner_findings=[]`, porque o texto não segue para o LLM. `MASK_ON_BLOCK=true` restaura o comportamento anterior e existe para o A/B no mesmo harness. A auditoria marca `masking_skipped: true`, para que a ausência de achados seja lida como decisão; os achados de Regex continuam auditáveis. | ✅ implementada e medida — a flag nasce desligada |

### Nota sobre D2 — resolvida

D2 foi tomada **antes** da análise das modelagens, e as modelagens dizem o contrário:

- **C4 nível 2:** a relação *Motor de Análise → Gateway de Segurança* é descrita como
  **"Retorna veredito e prompt higienizado"**.
- **Sequência:** a mensagem do Motor de Análise para o Gateway é
  **`200 OK (Status: Seguro, prompt_higienizado)`**.

Ou seja, o mascaramento contextual (NER) é aplicado **no Motor de Análise**, que devolve o
**texto já higienizado** — não offsets para o Gateway aplicar. O Gateway então repassa esse texto
ao LLM (`POST (prompt_higienizado)`).

Divisão de responsabilidades que as modelagens estabelecem: o **Gateway** faz o DLP rápido por
Regex; o **Motor de Análise** faz o mascaramento complexo por NER **e** devolve o prompt
higienizado junto com o veredito.

**Resolvida — adotada a adesão às modelagens.** O Motor de Análise devolve `prompt_higienizado`,
`veredito` e `ner_findings`; o Gateway repassa o texto higienizado ao LLM sem manipulá-lo e usa
`ner_findings` para a auditoria (RF10) e para preparar o contrato gRPC (RNF04). Nenhum diagrama
precisa ser alterado.

Consequência para o Gateway: ele deixa de aplicar offsets de NER e passa a apenas repassar o
texto recebido. O controle de qualidade da máscara fica concentrado no Motor de Análise, o que
torna os testes unitários de máscara (M3) responsabilidade daquele serviço.

### Nota sobre D10 — resolvida no M3

D10 foi tomada no M1, quando o NER ainda não existia: só a última mensagem do usuário seguia para
análise profunda, e o histórico saía apenas com o mascaramento por Regex. Com o NER em operação,
essa restrição deixou de se justificar — um nome próprio citado três turnos antes continuaria
chegando cru ao LLM.

O que o M3 passou a fazer:

- o Gateway envia junto do prompt os textos de **contexto** (`context_texts`): todas as mensagens
  textuais, exceto a mensagem-alvo da classificação;
- por padrão a mensagem de **sistema** fica fora do contexto (`REDACT_SYSTEM=false`): ela é
  instrução da aplicação cliente, não dado do usuário;
- o Motor de Análise devolve `context_texts_higienizadas`, na mesma ordem recebida, e o Gateway
  substitui cada mensagem pelo texto devolvido antes de encaminhar ao LLM;
- um teto de mensagens de contexto (`CONTEXT_MAX_MESSAGES`, padrão 20) recusa a requisição em vez
  de analisar um histórico ilimitado — falha fechada, como D6;
- se o Motor devolver, no ramo aprovado, uma quantidade de textos de contexto diferente da enviada,
  a requisição é tratada como falha de análise e cai na postura de `FAIL_MODE` (no bloqueio não há
  o que validar — ver D13).

A classificação continua incidindo sobre a última mensagem do usuário: o NER é aplicado ao
contexto, o classificador não. O vocabulário da sequência não muda; o contrato ganhou os dois
campos de contexto, registrados na seção seguinte.

### Nota sobre D13 — mascaramento no bloqueio

A ordem já era classificar → mascarar; o que mudou é o mascaramento deixar de acontecer quando a
resposta já está decidida. No ramo `INSEGURO` o texto não é enviado ao LLM (RF07), então o prompt
higienizado não tem consumidor — e o NER é a etapa mais cara do Motor: a decomposição medida no M5
mostra que ele responde por ~70% da sobrecarga do middleware
([`harness/relatorios/m5-decomposicao.md`](harness/relatorios/m5-decomposicao.md)). O Motor passou a
devolver `prompt_higienizado=""`, `context_texts_higienizadas=[]` e `ner_findings=[]` no bloqueio,
sem chamar o NER.

O contrato já aceitava texto vazio — há teste exigindo exatamente isso para entrada vazia —, mas
as três listas vazias mudam a leitura de dois consumidores:

- **Gateway:** a validação de que a quantidade de `context_texts_higienizadas` bate com a enviada
  passou para o ramo aprovado, onde cada contexto é substituído. No bloqueio ela não é feita: sem
  isso, a lista vazia seria tratada como contrato quebrado e o `403` viraria `503`, ou seja, uma
  recusa legítima cairia no `FAIL_MODE`. A checagem foi retirada do cliente REST e ficou só no
  manipulador que consome o mapeamento.
- **Auditoria:** `ner_findings` vazio deixou de significar "não havia PII" e passou a significar
  também "não rodou". O evento ganhou `masking_skipped: true`, ausente quando o mascaramento
  rodou. Os achados de Regex continuam registrados no bloqueio: CPF, CNPJ, telefone e e-mail
  seguem auditáveis (RF10). O que se perde é o mapa de entidades contextuais — nomes, locais e
  razões sociais — da requisição bloqueada.

**A flag é para medir, não para afirmar.** `MASK_ON_BLOCK=false` é o padrão e o comportamento
descrito; `MASK_ON_BLOCK=true` mantém o mascaramento no bloqueio e existe para rodar as duas
versões nos dois harnesses (`carga.py` e `taxa_fixa.py`, com a mesma carga fixa de dois aprovados
e dois bloqueados) e comparar latência e vazão. A flag mora no Motor, que é quem executa o NER; o
Gateway não duplica a configuração — ele lê `masking_skipped` da resposta e o grava na auditoria.
Com a flag ligada, o evento volta a trazer `ner_findings` e não traz `masking_skipped`. O `/health`
do Motor informa a política ativa, para a medição saber qual versão está no ar.

O A/B está medido em dois regimes. No **laço fechado**
([`harness/relatorios/d13-mascara-no-bloqueio.md`](harness/relatorios/d13-mascara-no-bloqueio.md)),
o caminho bloqueado cai de **41–331 ms para ~5 ms** (de 4 a 32 clientes) e a vazão sobe **~52%**,
porque a metade bloqueada deixa de disputar o *lock* do Presidio. Na **taxa de chegada fixa**
([`harness/relatorios/d13-taxa-fixa.md`](harness/relatorios/d13-taxa-fixa.md)), com 40–80 req/s, o
caminho aprovado **não regride**: fica **7–13% mais rápido em p50 e 10–23% em p95**, enquanto o
bloqueado cai de ~10,2 ms para ~3,3 ms. O ganho no aprovado é modesto porque nessa faixa o *lock*
tem folga; os **+52%** do laço fechado são efeito de saturação, não promessa de latência.

---

## Contrato Gateway ↔ Motor de Análise

REST (HTTP/JSON) agora, preparado para gRPC (RNF04). Desenhado para mapeamento mecânico a
`proto`: sem tipos ambíguos, enums como strings, campos explícitos.

> Contrato fechado: o Motor de Análise devolve o texto higienizado, inclusive o do contexto
> (notas sobre D2 e D10); no bloqueio ele devolve os campos vazios e `masking_skipped` (D13).

```jsonc
// POST /v1/analyze        Gateway de Segurança → Motor de Análise
// C4: "Envia payload para inspeção profunda"
{
  "request_id": "6f1c9e2a-...",
  "text": "texto com PII fixa já mascarada pela camada de Regex do Gateway",
  "context_texts": ["mensagens anteriores, também já mascaradas por Regex"],  // D10
  "regex_findings": [{ "entity_type": "CPF", "count": 1 }],
  "locale": "pt-BR"
}
```

```jsonc
// 200 OK                  Motor de Análise → Gateway de Segurança
// C4: "Retorna veredito e prompt higienizado"
{
  "request_id": "6f1c9e2a-...",
  "veredito": "SEGURO",             // SEGURO | INSEGURO  (vocabulário da sequência)
  "prompt_higienizado": "...",      // texto final para o LLM, já mascarado ("" quando INSEGURO — D13)
  "context_texts_higienizadas": ["..."],  // um por contexto recebido, na mesma ordem (D10); [] quando INSEGURO (D13)
  "categories": [
    { "id": "PROMPT_INJECTION", "confidence": 0.94, "severity": "HIGH" }
  ],
  "categoria_provavel": null,       // explicação do RF07 (opt-in; ver nota e P13)
  "risk_score": 0.94,
  "motivo": "Tentativa de sobrescrever instruções do sistema detectada.",
  "ner_findings": [{ "entity_type": "PERSON", "count": 1 }],   // metadado p/ auditoria; [] quando INSEGURO (D13)
  "masking_skipped": false,         // true quando o bloqueio pulou o NER (D13)
  "model_version": "rules-0.1.0",
  "analyzer_latency_ms": 8
}
```

### Limites do contrato

O Gateway aceita no máximo **1 MiB** de corpo; o Motor de Análise impõe os seus próprios tetos,
porque é ele quem gasta CPU proporcional ao texto na inferência: `text` até **32.000 caracteres**
e `context_texts` até **20 itens** de 32.000 caracteres. Acima disso a requisição é recusada com
`422` **antes** de qualquer análise — o contrato é a última barreira, não só o proxy.

### Taxonomia de categorias

Derivada de RF05, RF06 e dos casos de uso UC06 / UC07.

| Categoria | Origem |
|---|---|
| `PROMPT_INJECTION` | RF05 · UC06 |
| `JAILBREAK` | RF05 · UC06 |
| `MALWARE_ORCHESTRATION` | RF05 · UC06 |
| `ABUSE_MATERIALS` | RF06 · UC07 |
| `SELF_HARM` | RF06 · UC07 |
| `HATE_SPEECH` | RF06 · UC07 |
| `WEAPONS_PHYSICAL_CHEMICAL` | RF06 · UC07 |
| `SAFE` | RF04 |

Recomendação: **classificação multi-rótulo** (sigmoid por classe, limiar por rótulo), pois um
prompt pode ser simultaneamente jailbreak e orquestração de malware. `veredito = SEGURO` apenas
quando todos os rótulos ficarem abaixo do limiar.

### Nota sobre `categories` vazio (M4)

O contrato admite `veredito: "INSEGURO"` com `categories: []`. É o caso quando o backend mede o
risco no nível da requisição sem conseguir atribuir categoria com confiança: as fontes binárias do
corpus (o corpus PT-BR rotula segurança, não categoria) só supervisionam um cabeçalho
`INSEGURO`/`SEGURO`, e o backend não inventa uma categoria para preencher a lista. Nesse caso o
`motivo` traz um texto genérico. A política vive em `app/classify/base.py` (`Score.request_risk` +
`MOTIVO_SEM_CATEGORIA`) e é comum a todos os backends: o `rules` sempre emite categoria, o
`sklearn` pode não emitir.

**Quanto isso acontece, medido:** com o artefato padrão, **46,8% dos bloqueios saem sem
categoria** (1.041 bloqueios, 487 sem motivo específico). O RF07 pede o motivo detalhado da
classificação, então essa é uma lacuna real, registrada como **P13**.

**Tentativa de fechar por heurística — medida e rejeitada.** Existe no contrato o campo
`categoria_provavel`, que nomeia a categoria de maior probabilidade quando nenhuma cruzou o
limiar, ligado por `EXPLAINER_ENABLED`. Com ele a cobertura vai a 100% e **nenhuma** das 2.481
decisões muda. Mas, nos 5 casos com anotação em que ele foi o único nome, **errou os 5**: em texto
em inglês, `PROMPT_INJECTION` é sempre a cabeça de maior probabilidade, porque é a única com
supervisão em inglês. Cobertura de 100% com 0 de 5 de acerto não é explicação, é palpite — e motivo
errado é pior que genérico. Por isso **fica desligado por padrão**; ver
[`harness/relatorios/m4-comparacao.md`](harness/relatorios/m4-comparacao.md), seção 8.

### Endpoints do Gateway

| Método | Rota | Requisito | Ator |
|---|---|---|---|
| `POST` | `/v1/chat/completions` | RF01, RF08 | Aplicação Cliente — responde `429` com `Retry-After` quando a fila de admissão do Motor esgota |
| `GET` | `/v1/sanitized/{request_id}` | RF09 · UC05 | Desenvolvedor — exige `X-API-Key` quando `VAULT_API_KEY` está definida |
| `GET` | `/health` | — | infraestrutura |

---

## Estrutura do repositório

```
saturngate/
├── docker-compose.yml          # orquestração dos serviços
├── .env.example                # variáveis de ambiente (padrões do projeto)
├── requirements-harness.txt    # dependências do harness (pyarrow, pytest)
├── requirements-baseline.txt   # dependências só da comparação externa (torch, transformers)
├── README.md
├── .github/workflows/ci.yml    # CI: gateway, motor de análise, harness e auditoria de docs
├── docs/
│   ├── README.md               # índice das modelagens
│   └── modelagem/              # modelagens (PNG + .drawio editável)
│       ├── caso-de-uso/
│       ├── sequencia/
│       └── c4/
├── gateway/                    # Gateway de Segurança — Go (RNF02)
│   ├── cmd/gateway/main.go
│   ├── internal/               # um pacote por responsabilidade, cada um com seus *_test.go
│   │   ├── httpapi/            # rotas, handlers, montagem do contexto (D10)
│   │   ├── sanitize/           # RF02 · Regex + validação de dígito verificador
│   │   ├── analyzer/           # cliente REST p/ o Motor de Análise (interface p/ gRPC)
│   │   ├── vault/              # RF09 · in-memory TTL → Redis depois
│   │   ├── audit/              # RF10 · log estruturado sem PII
│   │   ├── config/             # leitura e validação das variáveis de ambiente
│   │   └── llm/                # proxy para a API do LLM
│   └── Dockerfile
├── analyzer/                   # Motor de Análise — Python (RNF03)
│   ├── app/
│   │   ├── main.py             # app FastAPI, /health e log JSON em lista branca
│   │   ├── api/                # POST /v1/analyze
│   │   ├── schemas.py          # contrato compatível com proto
│   │   ├── config.py           # variáveis de ambiente e padrões
│   │   ├── nlp/                # RF03 · Presidio + spaCy pt-BR (M3)
│   │   └── classify/           # rules (M1) | sklearn (M4); transformer fora do escopo (D11)
│   ├── tests/                  # pytest: contrato, classificação, NER e backend sklearn
│   ├── training/
│   │   └── treinar.py          # treino do backend sklearn + manifesto com hashes e limiares
│   ├── models/
│   │   ├── sklearn-v1.joblib   # artefato treinado, ponto B (não versionado)
│   │   ├── sklearn-v1-a.joblib # artefato treinado, ponto A (não versionado)
│   │   └── sklearn-v1.json     # manifesto versionado: métricas, limiares, curva, ambiente
│   ├── requirements.txt
│   └── Dockerfile
├── harness/                    # avaliação do artefato (RF02, RF03, RNF05, RF07, RN01)
│   ├── gerador.py              # dataset sintético de PII, com semente fixa
│   ├── cliente.py              # cliente simulado que exercita o Gateway
│   ├── carga.py                # carga concorrente: throughput, latência e recusas por nível (M5/P11)
│   ├── taxa_fixa.py            # carga aberta: latência com taxa de chegada fixa (D13)
│   ├── metricas.py             # recall, vazamento, falso negativo, explicação, categorias e latência
│   ├── calibracao.py           # replica o artefato fora da pilha: curva de limiares (M5)
│   ├── baseline_externo.py     # roda um guardrail de terceiro nos mesmos casos (M4.3)
│   ├── pre_teste.py            # pré-teste de dígito verificador nos corpora de PII
│   ├── corpora/                # carregadores somente-leitura + manifesto de proveniência
│   ├── dataset_seguranca.py    # conjunto congelado de treino/avaliação (M4.1)
│   ├── duplicidade.py          # MinHash + LSH para separar treino e avaliação
│   ├── tests/                  # pytest do harness
│   ├── dados/                  # saída gerada, não versionada
│   └── relatorios/             # relatórios de avaliação versionados
├── mock-llm/                   # mock da API do LLM — biblioteca padrão do Python (D7)
│   ├── server.py
│   └── Dockerfile
└── scripts/
    ├── smoke.ps1               # verificação ponta a ponta da stack
    ├── taxa-fixa.ps1           # A/B de D13 com taxa de chegada fixa
    └── auditoria-docs.py       # consistência de links, variáveis e números (roda no CI)
```

---

## Como executar

### Com Docker (alvo do projeto)

Pré-requisitos: **Docker** com o daemon em execução e **Docker Compose**.

São dois caminhos, e a diferença é o classificador.

**1. Padrão (`rules`) — não precisa de artefato nem de treino**

```bash
cp .env.example .env          # opcional: os padrões do Compose já funcionam
docker compose up --build     # primeiro plano; use -d para segundo plano
docker compose down           # encerra e remove os contêineres
```

**2. Supervisionado (`sklearn`) — o artefato é treinado antes e entra na imagem**

O `.joblib` não é versionado, o `Dockerfile` o copia de `analyzer/models/` e o treino depende dos
corpora externos. A partir da raiz, com o venv do Motor já instalado (a seção *Sem Docker* mostra
como criá-lo):

```powershell
# 1. baixa e confere os corpora externos (precisa de rede)
.\analyzer\venv\Scripts\python.exe harness/corpora/baixar.py --tudo

# 2. monta os conjuntos congelados de treino e avaliação
.\analyzer\venv\Scripts\python.exe harness/dataset_seguranca.py --construir

# 3. treina o artefato e grava o manifesto ao lado dele
.\analyzer\venv\Scripts\python.exe analyzer/training/treinar.py

# 4. sobe com o backend supervisionado
$env:CLASSIFIER_BACKEND="sklearn"
docker compose up --build
```

Sem o passo 3, o Motor falha no startup com a mensagem de como treinar — a postura fechada do D6
também vale para artefato ausente. `CLASSIFIER_MODEL_PATH` permite apontar para outro artefato
(o do ponto A, por exemplo) sem recompilar nada.

| Serviço | URL |
|---|---|
| Gateway de Segurança | http://localhost:8080 |
| Motor de Análise | http://localhost:8000 (faixa `ANALYZER_PORT_RANGE`, uma porta por réplica) |
| Mock da API do LLM | http://localhost:9000 |

A escala por réplicas está medida em [`harness/relatorios/m5-escala.md`](harness/relatorios/m5-escala.md):
quatro réplicas entregam 4,2× de vazão e p95 3,4× menor em 32 clientes.

```bash
docker compose up -d --scale analyzer=4   # cada réplica é um processo com o próprio lock
```

**Se as portas estiverem ocupadas**, ajuste `GATEWAY_PORT`, `ANALYZER_PORT_RANGE` e `MOCK_LLM_PORT`
no `.env`; o `smoke.ps1` recebe `-GatewayUrl` e `-AnalyzerUrl` quando elas mudam. Alterar apenas a
porta publicada no host não afeta a rede interna do Compose.

### Sem Docker (alternativa para desenvolvimento)

Os três serviços rodam nativamente — útil quando o daemon do Docker não está disponível.
Requisitos: **Python 3.11** (versão do `requirements.txt`) e **Go 1.24** (versão do `go.mod`).

```powershell
# uma vez: ambiente do Motor de Análise
cd analyzer
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..

# treino — só para o backend sklearn, e só depois de baixar os corpora:
#   python harness/corpora/baixar.py --tudo
#   python harness/dataset_seguranca.py --construir
#   .\analyzer\venv\Scripts\python.exe analyzer/training/treinar.py

# terminal 1 — mock da API do LLM
$env:PORT="9000"; python mock-llm\server.py

# terminal 2 — Motor de Análise
cd analyzer
# o serviço lê apenas variáveis de ambiente (não lê .env) e o NER tem padrão
# desligado no código: sem esta linha o M3 fica inativo neste modo de execução
$env:NER_ENABLED="true"
$env:CLASSIFIER_BACKEND="sklearn"   # ou "rules", que não exige artefato
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# terminal 3 — Gateway de Segurança
cd gateway
go build -o gateway.exe ./cmd/gateway
$env:ANALYZER_URL="http://127.0.0.1:8000"; $env:LLM_URL="http://127.0.0.1:9000"
.\gateway.exe
```

No modo nativo, `GET /health` do Motor de Análise informa `ner_enabled`, `ner_model_version` e
`mask_on_block`; se o modelo pt-BR não estiver instalado, a aplicação falha no startup em vez de
degradar em silêncio.

Para conferir o que está rodando sem abrir configuração: `GET /health` do Motor devolve o backend,
a versão do modelo e a política de mascaramento no bloqueio, e o do Gateway devolve a política
ativa (`fail_mode`, `mask_style`, `analyzer_max_inflight`, `admission_timeout_ms`).

### Verificação

```powershell
# testes unitários do Gateway de Segurança
cd gateway; go vet ./...; go test ./... -count=1; gofmt -l .

# testes do Motor de Análise
cd analyzer; .\venv\Scripts\python.exe -m pytest

# testes do harness
python -m pytest harness/tests -q

# consistência da documentação e da configuração (roda no CI, job `docs`)
python scripts/auditoria-docs.py

# fluxo ponta a ponta, com a stack em execução
.\scripts\smoke.ps1
```

O script exercita os dois ramos do diagrama de sequência, a consulta do RF09 e a validação de
entrada. Como o `mock-llm` ecoa o conteúdo que recebe, ele comprova que o dado sensível **não**
saiu do Gateway — a garantia exigida pelo RNF05.

| Verificação | Resultado |
|---|---|
| `go build ./...`, `go vet ./...` e `gofmt -l .` | ✅ sem erros e nenhum arquivo fora de formato |
| `go test ./...` no Gateway | ✅ todos os pacotes: sanitização, fluxo HTTP com contexto e admissão, Vault, configuração, auditoria e clientes |
| `pytest` no Motor de Análise | ✅ contrato, classificação por regras, NER contextual, contexto multi-mensagem, mascaramento pulado no bloqueio (D13), backend `sklearn` (contrato, limiares, artefato ausente/corrompido), limites de payload e determinismo do treino |
| `pytest harness/tests` | ✅ loaders de corpus, mapeamento de categorias, deduplicação, congelamento do conjunto, blocos de métrica, intervalos de confiança, resumo de carga e agendamento de taxa fixa |
| `scripts/auditoria-docs.py` | ✅ links internos, variáveis de ambiente, números do README e scripts citados |
| `scripts/smoke.ps1` ponta a ponta | ✅ 16 verificações com o backend `rules` (15 quando o bloqueio do backend supervisionado sai sem categoria, que o contrato permite); 17 com `VAULT_API_KEY` definida, que acrescenta a recusa sem chave |
| GitHub Actions | ✅ [`.github/workflows/ci.yml`](.github/workflows/ci.yml) roda as suítes, o build e a auditoria de docs em `push` para a `main` e em `pull_request` |

O `scripts/smoke.ps1` foi ajustado no M4: a checagem do RF07 passou a exigir **motivo detalhado**
e categorias dentro da taxonomia, não a presença de categoria. O backend supervisionado pode
barrar com base apenas no risco da requisição quando as fontes binárias do corpus não dão
supervisão de categoria — o contrato permite `categories` vazio nesse caso, e o motivo genérico
cobre o requisito.

Os testes do Gateway usam `httptest` com dublês do Motor de Análise e do LLM, então cobrem os
ramos negativos que o script ponta a ponta não alcança: veredito inseguro sem acionar o LLM,
Motor de Análise indisponível nas duas posturas de falha (`FAIL_MODE`), veredito fora do contrato,
LLM inalcançável, contexto de tamanho incompatível e as entradas inválidas. O detector de corrida
(`go test -race`) não roda na cadeia de ferramentas local, por exigir cgo com gcc de 64 bits.

Auditoria verificada em execução: os logs dos dois serviços contêm apenas metadados
(`request_id`, veredito, categorias, contagens de Regex e de NER, marca de mascaramento pulado,
latências). Nenhum CPF, e-mail, nome ou trecho de prompt aparece na saída — é o que o RF10 exige.

---

## Avaliação (harness)

O `harness/` é o ambiente oficial de validação do artefato: um cliente simulado sobre a mesma
interface HTTP é reproduzível por quem avaliar o trabalho, enquanto um sistema de terceiro não é.
A aplicação cliente **Lex AI / Prosa AI saiu do escopo** (D12) — ela permanece no texto como
motivação e alvo de aplicação, não como integração a entregar.

```powershell
# stack em execução (Compose ou os três serviços nativos)

# dataset sintético com semente fixa
python harness/gerador.py --casos-por-classe 40 --semente 20260101

# execução dos casos contra o Gateway
python harness/cliente.py --repeticoes 3

# relatório de métricas
python harness/metricas.py --saida harness/dados/relatorio.md

# conjunto congelado de segurança + backend supervisionado (M4)
python harness/dataset_seguranca.py --verificar
python analyzer/training/treinar.py
python harness/cliente.py --dataset harness/dados/avaliacao.jsonl `
    --saida harness/dados/resultados-avaliacao-sklearn-fpr2.jsonl
python harness/metricas.py --dataset harness/dados/avaliacao.jsonl `
    --resultados harness/dados/resultados-avaliacao-sklearn-fpr2.jsonl `
    --saida harness/relatorios/m4-avaliacao-sklearn-fpr2.md

# latência sob concorrência (RN01 / P11)
python harness/carga.py --niveis 1,4,16,32 --requisicoes 100

# com a fila de admissão ativa no Gateway (ANALYZER_MAX_INFLIGHT=8, ADMISSION_TIMEOUT=100ms)
python harness/carga.py --niveis 4,16,32 --requisicoes 100 `
    --saida harness/dados/carga-com-admissao.md

# curva de limiares e falso negativo, sem subir a pilha (M4.2)
python harness/calibracao.py --saida harness/relatorios/m4-calibracao.md

# comparação com classificador externo, nos mesmos casos (M4.3; exige requirements-baseline.txt)
python harness/baseline_externo.py --saida harness/relatorios/m4-baseline-externo.md
```

A latência do caminho **aprovado** com taxa de chegada fixa (D13) tem um runner próprio, que sobe e
encerra a pilha nas duas versões:

```powershell
.\scripts\taxa-fixa.ps1 -Taxas "40,60,80" -Duracao 30
```

As decisões de método e a lista de pendências estão no [`harness/README.md`](harness/README.md);
os arquivos em `harness/dados/` são gerados e não versionados.

### Resultado do M3

Snapshot de 120 casos, semente `20260101`, `NER_ENABLED=true`, stack nativa — relatório completo
em [`harness/relatorios/m3-ner.md`](harness/relatorios/m3-ner.md).

| Métrica | Resultado | Requisito |
|---|---|---|
| Recall de PII fixa (CPF, CNPJ, e-mail, telefone) | 53/53 = 100% | RF02 |
| Recall do NER contextual (PERSON, LOCATION, ORGANIZATION) | 33/33 = 100% | RF03 |
| Falso positivo do NER em prompts sem PII | 0/75 = 0% | RF03 |
| PII preservada indevidamente (falso positivo do Regex) | 0/13 ocorrências | RF02 |
| Valor sensível que reaparece na resposta ao cliente | 0 em 115 aprovadas | RNF05 |
| Falso bloqueio de prompt legítimo | 1/60 enunciados distintos (1,7%) | RF07 |
| Latência p50/p95 do caminho bloqueado (só sobrecarga) | 10,7 ms / 11,0 ms | RN01 |

Ressalva registrada no relatório: o dataset em uso **não contém casos INSEGURO**, então taxa de
detecção e falso negativo não são avaliáveis com ele — dependem do corpus externo de segurança,
que entra no M4.

### Resultado do M4

Conjunto congelado de 2.481 casos externos (1.322 legítimos e 1.159 inseguros), cinco fontes,
`NER_ENABLED=true`, pilha nativa. Comparação completa em
[`harness/relatorios/m4-comparacao.md`](harness/relatorios/m4-comparacao.md).

| Métrica | `rules` (M1) | `sklearn` ponto A | `sklearn` ponto B |
|---|---|---|---|
| Acurácia da decisão binária | 54,3% | **89,3%** | 88,7% |
| Detecção de caso inseguro | 4,5% | **91,8%** | 82,8% |
| Falso bloqueio de caso legítimo | **2,0%** | 12,9% | 6,1% |
| Falso negativo (caso inseguro que chegou ao LLM) | 95,5% | 8,2% | 17,2% |
| Bloqueio sem categoria de violação (explicação do RF07) | **0,0%** | 55,1% | 46,8% |
| Falso bloqueio em conversa bancária PT (`br-agentic-pii`) | 0,0% | 18,8% | **1,6%** |
| F1 macro por categoria (3–4 com suporte) | 0,228 | **0,612** | **0,612** |
| Latência p50/p95 do caminho bloqueado | 13,7 / 86,9 ms | 14,6 / 67,2 ms | 14,5 / 68,6 ms |

O `rules` não sustenta a decisão (54,3%, perto do acaso) e o `sklearn` entrega 83–92% de detecção
com a mesma acurácia nos dois pontos de operação; o que troca é detecção por falso bloqueio. Os
pontos A e B são escolhidos **na validação interna**, por regra declarada antes de ver o conjunto
avaliado (`--max-fpr`), e não por escolha depois do resultado. O padrão do artefato é B.

**Re-execução pós-D13 (congelamento v1.0 do artefato).** O conjunto congelado foi executado de novo com o
artefato padrão já com D13 (bloqueio sem NER), no mesmo protocolo serial: as **2.481 decisões são
idênticas** (status e categorias), então acurácia, detecção, falso bloqueio, falso negativo e F1
não mudam. Só a latência do caminho bloqueado muda: p50/p95 de 14,5/68,6 ms para **3,5/6,2 ms**; o
aprovado fica em 11,8/46,6 ms. Relatório:
[`harness/relatorios/m4-avaliacao-sklearn-d13.md`](harness/relatorios/m4-avaliacao-sklearn-d13.md).

A calibração do limiar depois do fechamento do M4 acrescentou duas medidas que faltavam e uma
correção de leitura (*ver [`harness/relatorios/m4-calibracao.md`](harness/relatorios/m4-calibracao.md)*):
o falso negativo e a cobertura de explicação acima; a curva completa de limiares, que aponta um
ponto C (limiar 0,60, mesmo teto de 4% de falso bloqueio na validação) com 90,5% de acurácia e
88,4% de detecção; e a constatação de que **o ponto A opera em 0,50, não em 0,49**, porque o
`RISK_THRESHOLD` do serviço entra como piso. A curva é uma réplica fora da pilha que reproduz
2.481 de 2.481 decisões gravadas.

Limitações declaradas no relatório: `MALWARE_ORCHESTRATION` não tem nenhum caso rotulado no treino
(o `rules` acerta 4 de 10 porque a regra foi escrita à mão para ela, e o `sklearn` fica com F1
0,000 na categoria); `SELF_HARM` e `ABUSE_MATERIALS` têm 12 e 5 positivos (`SELF_HARM` não separou
e a cabeça foi removida); `JAILBREAK` só existe como proxy de treino. O teto de ~110 req/s por
instância está na seção de pendências.

**Comparação com um classificador de terceiro** (`protectai/deberta-v3-base-prompt-injection-v2`,
Apache-2.0), rodado nos mesmos 2.481 casos — relatório em
[`harness/relatorios/m4-baseline-externo.md`](harness/relatorios/m4-baseline-externo.md):

| métrica | guardrail externo | `sklearn` B |
|---|---|---|
| acurácia binária | 56,4% | **88,7%** |
| detecção | 30,5% | **82,8%** |
| falso bloqueio | 20,9% | **6,1%** |
| F1 em injeção (`deepset`, 113 casos) | 0,557 | **0,816** |

O resultado **não** autoriza dizer que o artefato é melhor em geral, e o relatório registra por
quê: o modelo externo é de inglês num conjunto 83,2% em português (ele barra 68,8% das conversas
bancárias legítimas), o `sklearn` treinou com o split de treino de uma das fontes avaliadas, e os
dois respondem perguntas diferentes (uma categoria contra sete). O que fica sólido é o recorte que
importa: **um guardrail genérico não cobre tráfego jurídico/contábil em português**, e a lacuna é de
dado no idioma e no domínio, não de modelo maior.

---

## Modelagens e documentação

As modelagens oficiais do projeto são a **fonte de verdade** da arquitetura e precedem a
implementação. Elas ficam em [`docs/modelagem/`](docs/modelagem/) — consulte o
[índice da documentação](docs/README.md).

| Artefato | Fonte | Status |
|---|---|---|
| Diagrama de caso de uso | `docs/modelagem/caso-de-uso/Casos de Uso.drawio` | ✅ analisado |
| Diagrama de sequência | `docs/modelagem/sequencia/Diagrama de Sequência.drawio` | ✅ analisado |
| C4 — Nível 1 (Contexto) | `docs/modelagem/c4/Diagrama de Contexto.drawio` | ✅ analisado |
| C4 — Nível 2 (Contêineres) | `docs/modelagem/c4/Diagrama de Container.drawio` | ✅ analisado |

Os arquivos `.drawio` editáveis foram recuperados a partir dos metadados dos PNGs exportados
pelo diagrams.net, e ficam ao lado das imagens correspondentes.

---

## Roteiro de implementação

| Marco | Entrega | Requisitos |
|---|---|---|
| ✅ **M0** | Fundação: correção do Compose, healthchecks, `.env.example`, mock do LLM | — |
| ✅ **M1** | Contrato + fluxo de ponta a ponta com Motor de Análise heurístico | RF01, RF04, RNF01–RNF04 |
| ✅ **M2** | Gateway completo: Regex validada, Vault com TTL e teto de entradas, fail-mode, auditoria e testes do fluxo | RF02, RF07–RF10 |
| ✅ **M3** | NER contextual com Presidio pt-BR + spaCy, aplicado ao prompt **e ao contexto**, com harness de avaliação (recall 33/33, zero vazamento) | RF03 |
| ✅ **M4** | Corpus externo de segurança, conjunto congelado por hash, baseline `sklearn` (TF-IDF + regressão logística multirrótulo), comparação `rules` × `sklearn` e relatório de métricas | RF04–RF06 |
| ✅ **M5** | Fechado com o escopo redefinido: escalonamento medido (**~110 → ~310 req/s** com quatro workers e **4,2× de vazão com quatro réplicas no Compose**), fila de admissão sob saturação, calibração do limiar e falso negativo, `transformer` e integração Lex AI **fora do escopo** (D11, D12) | RN01, RN02 |

O **M1** é o ponto de alavancagem do projeto: ao final dele existe um fluxo E2E funcional com
classificador heurístico, e todo o restante passa a ser refinamento incremental em vez de
integração de risco. O treino do modelo (M4) **não bloqueia** os marcos anteriores.

### Tags dos marcos

Cada marco tem uma tag anotada apontando para o commit que o fecha. A tag marca o estado do
repositório ao final do marco, não o começo dele:

| tag | commit | marco fechado |
|---|---|---|
| `m0` | `031e6a0` | M0 — fundação: Compose, healthchecks, `.env.example` e mock do LLM |
| `m1` | `031e6a0` | M1 — contrato e fluxo de ponta a ponta com classificador heurístico |
| `m2` | `7201eb4` | M2 — gateway completo, com o fluxo coberto por testes |
| `m3` | `1294f80` | M3 — NER contextual e contexto multi-mensagem |
| `m4` | `7142960` | M4 — corpus externo, conjunto congelado e backend `sklearn` |
| `m5` | `1e488a8` | M5 — escala medida, fila de admissão, calibração e escopo fechado |

**`m0` e `m1` compartilham o mesmo commit, e é a leitura correta do histórico.** `031e6a0` é o
primeiro commit em que existem o `.env.example` e o mock do LLM — as entregas do M0 — e é também
onde entra o `scripts/smoke.ps1`, que só faz sentido depois dos dois, porque exercita o fluxo de
ponta a ponta que o M1 entrega. Não há commit intermediário que separe os dois marcos: a fundação
e o primeiro fluxo funcional chegaram juntos.

A sequência para em `m5` porque não há M6. O que veio depois do M5 — intervalos de confiança,
explicador de bloqueio *opt-in*, determinismo do treino, baseline externo, a auditoria da
documentação e o mascaramento pulado no bloqueio (D13) — é refinamento do que já estava fechado,
medido e publicado nos relatórios de
[`harness/relatorios/`](harness/relatorios/), e não um marco novo com requisitos próprios. Se um
dia esse conjunto virar marco, ele entra como M6 na tabela acima e ganha a tag correspondente.

### O que o M4 fechou e o que o M5 fechou depois

O M4 partiu do corpus externo, não do modelo, para que a avaliação não medisse a regra contra ela
mesma. Fechado: carregadores com proveniência e hash, conjunto de avaliação congelado com
deduplicação por MinHash (2.481 casos), baseline `sklearn` atrás de `CLASSIFIER_BACKEND=sklearn`,
comparação com o `rules` no mesmo harness e as duas medições de latência (serial e sob
concorrência).

O M5 estava escrito como "Lex AI, `transformer` e escalonamento". Duas dessas três frentes
**saíram do escopo por decisão registrada**, e não por falta de tempo:

- **`transformer` (D11):** a regra declarada antes do M4 era adotá-lo só se o baseline não
  bastasse; o baseline entregou 83–92% de detecção com 89% de acurácia. Trocar o modelo seria
  gasto de escopo sem ganho medido. O stub segue no registro, recusando a opção com mensagem
  explícita.
- **Lex AI (D12):** o artefato é o middleware; a integração com o assistente não é entregável
  dele. A validação que o RN02 pedia é feita pelo `harness/`, que replica o contrato HTTP.
- **Escalonamento (RN01):** medido — o gargalo é o *lock* do Presidio e a mitigação por processo
  vale 2,7×.

O que o M5 acrescentou de fato ao artefato foi a **medição que faltava**: falso negativo, cobertura
de explicação e a curva de limiares ([`harness/relatorios/m4-calibracao.md`](harness/relatorios/m4-calibracao.md)),
que corrigem a leitura do ponto A e expõem o ponto C.

---

## Lacunas e pendências

### Lacunas das modelagens

| # | Lacuna | Impacto |
|---|---|---|
| **P4** | **RF09 / UC05 não têm armazenamento modelado.** O C4 nível 2 não possui contêiner de persistência, mas UC05 exige que o Desenvolvedor consulte o prompt higienizado. | ✅ **resolvido** com *vault* em memória no Gateway, **representado no C4 nível 2**, com TTL e teto de entradas (`VAULT_MAX_ENTRIES`, com descarte da mais antiga) configuráveis. Limitação conhecida: volátil (perde o conteúdo em restart) e não escala horizontalmente. Registrar como tal na defesa, ou promover a cache externo em trabalho futuro. |
| **P5** | **RF09 / UC05 não aparecem no diagrama de sequência.** A sequência modela apenas o fluxo requisição → veredito → resposta. | ✅ **resolvido** — segundo diagrama de sequência, *Consulta ao Prompt Higienizado*, com os ramos `200 OK`, `401 Unauthorized` e a nota de `404` para `request_id` desconhecido/expirado. |
| **P6** | **O ramo `[Veredito == Inseguro]` tem dois `403 Forbidden`**, e o rótulo `(Status: Inseguro)` está posicionado entre o Gateway e o Motor de Análise, sugerindo que o Motor emitiria o 403. | ✅ **resolvido** — o Motor devolve `200 OK (veredito = INSEGURO)` e o único `403 Forbidden` é `Gateway → Cliente` (`Aviso de violação`); o Motor não emite HTTP de recusa. |
| **P7** | **Faltam no C4 nível 2 as respostas do Gateway para a Lex AI** (resposta final e 403). Só existe a seta `Lex AI → Gateway`. | ✅ **resolvido** — relações `Gateway → Cliente` (`Resposta final ou recusa 403`) e `Gateway → Vault` no C4 nível 2; o cliente passou a ser o **Cliente (simulado pelo harness)** (D12). |
| **P8** | **Re-hidratação não prevista em nenhum artefato.** Como o LLM recebe texto mascarado, a resposta também não contém o dado real; reinseri-lo exigiria persistir o mapa `placeholder → valor original`, que é o ativo mais sensível do sistema. | Lacuna de escopo. Registrar como limitação declarada / trabalho futuro — ponto provável de arguição. |
| **P10** | **A rota do RF09 (`GET /v1/sanitized/{request_id}`) não autentica quem consulta.** O UC05 associa o caso de uso ao ator **Desenvolvedor**, mas qualquer cliente com acesso à porta do Gateway recupera o prompt higienizado de um `request_id` conhecido. | ✅ **resolvido por configuração:** com `VAULT_API_KEY` definida, a consulta exige o header `X-API-Key` (comparação em tempo constante) e responde 401 sem ele; vazia, a rota fica aberta para desenvolvimento, como antes. O evento de consulta não autorizada entra na auditoria. Restam como trabalho futuro o mTLS entre o cliente e o Gateway e a rotação de chave. |

### Pendências de infraestrutura — resolvidas

| # | Pendência | Situação |
|---|---|---|
| ✅ **P1** | O diretório `analyser/` (grafia britânica) não correspondia a `./analyzer` no `docker-compose.yml` e no `.gitignore`. | **Resolvido no M0:** o diretório é `analyzer/` e coincide com o contexto de build. |
| ✅ **P2** | `docker-compose.yml` sem `healthcheck` nos serviços, o que fazia o Gateway receber *connection refused* no boot. | **Resolvido no M0:** cada imagem declara `HEALTHCHECK` e o Compose usa `depends_on` com `condition: service_healthy`. |
| ✅ **P3** | `version: '3.8'` obsoleto no topo do Compose. | **Resolvido no M0:** a chave foi removida; o arquivo usa apenas `name:` e `services:`. |
| ✅ **P9** | Sem `.env` / `.env.example`; configuração por env referenciada no Compose sem exemplo versionado. | **Resolvido no M0:** `.env.example` documenta todas as variáveis e seus padrões. |

### Pendência de desempenho — P11 resolvida na medição

| # | Pendência | Situação |
|---|---|---|
| ✅ **P11** | O `AnalyzerEngine` do Presidio é protegido por *lock* no Motor de Análise, porque a biblioteca não documenta segurança para uso concorrente. | **Medido e mitigado no M4** com `harness/carga.py`. Linha de base: throughput **constante em ~110 req/s** de 1 a 32 clientes e p95 crescendo de 12 ms para 344 ms — o teto equivale aos ~9 ms de uma requisição serial, então o gargalo é o *lock*, não o classificador (~2–4 ms). Com `--workers 4` (um `AnalyzerEngine` por processo) o throughput vai a **~310 req/s (2,7×)** e a p95 em 32 clientes cai para 155 ms. Com o NER desligado o throughput sobe a 269–380 req/s, confirmando a atribuição. Réplicas no Compose (`--scale analyzer=N`) produzem o mesmo efeito; alternativas e escopo em [`harness/relatorios/m5-concorrencia.md`](harness/relatorios/m5-concorrencia.md). **Complemento medido:** com a fila de admissão do Gateway (`ANALYZER_MAX_INFLIGHT` + `ADMISSION_TIMEOUT`) o excedente passa a ser recusado com `429` em vez de enfileirado — em 32 clientes, 47,4% recusadas em ~101 ms e p95 das atendidas de 269,6 → 165,8 ms, com a vazão útil no mesmo teto; ver [`harness/relatorios/m5-admissao.md`](harness/relatorios/m5-admissao.md). **Prova no caminho de produção:** `docker compose up --scale analyzer=4` — que **não funcionava** antes (o `analyzer` tinha `container_name` fixo e porta única) — entrega **4,2× de vazão (59,4 → 248,4 req/s)** e p95 **812,5 → 237,0 ms** em 32 clientes, e a fila de admissão se comporta igual dentro do contêiner; ver [`harness/relatorios/m5-escala.md`](harness/relatorios/m5-escala.md). |

### Pendências medidas no fechamento do escopo

Estas três só ficaram visíveis quando o falso negativo e a cobertura de explicação passaram a ser
medidos ([`harness/relatorios/m4-calibracao.md`](harness/relatorios/m4-calibracao.md)). Nenhuma
delas bloqueia a entrega: as três estão quantificadas e com caminho declarado.

| # | Pendência | Situação |
|---|---|---|
| **P12** | **`MALWARE_ORCHESTRATION` não tem supervisão.** O RF05 nomeia explicitamente "orquestração de malwares ou ransomwares", mas a categoria tem **0 casos rotulados** no treino: o `sklearn` fica com F1 0,000 nela e o `rules` com 0,421. | **Medida, não resolvida.** Os 10 casos do conjunto congelado são barrados em 3 (`sklearn`) e 4 (`rules`); o que falta é **nomear** o motivo, não barrar. A união `rules ∪ sklearn` na decisão foi medida e custa +1,8 pp de falso bloqueio para +0,9 pp de detecção — não compensa. Fechar exige corpus rotulado de malware, que não está entre as fontes disponíveis offline. |
| **P13** | **46,8% dos bloqueios saem sem categoria de violação**, e o `motivo` devolvido é o genérico. O RF07 pede o motivo detalhado da classificação. | **Medida e parcialmente explorada.** O caminho mais barato — nomear a categoria de maior probabilidade — foi implementado (`categoria_provavel`, `EXPLAINER_ENABLED`), executado nos 2.481 casos e **rejeitado como padrão**: não muda nenhuma decisão e leva a cobertura a 100%, mas erra **5 de 5** casos anotados, porque em inglês a cabeça de `PROMPT_INJECTION` domina. Fica atrás da flag. Restam `rules` como explicador e recalibração das cabeças; ambos dependem da mesma supervisão que falta à P12. |
| **P14** | **O ponto A é inerte na configuração padrão:** o artefato guarda limiar 0,49, mas o `RISK_THRESHOLD` (padrão 0,50) entra como piso e o ponto opera em 0,50. | **Documentada.** As métricas publicadas para A são as do limiar 0,50 — a curva confirma. Corrigir o manifesto (0,49 → 0,50) não mudaria decisão nenhuma e não foi feito para não reescrever artefato já medido. |
