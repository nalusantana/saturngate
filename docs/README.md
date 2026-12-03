# Documentação e Modelagens

Índice da documentação do projeto **SaturnGate**.

## Modelagens — fonte de verdade da arquitetura

As modelagens oficiais **precedem a implementação**. Qualquer divergência entre o código e o que
está documentado aqui deve ser tratada como bug no código, ou como necessidade explícita de
revisão da modelagem — nunca resolvida silenciosamente.

Cada diagrama está disponível em **PNG** (visualização) e em **`.drawio`** (fonte editável). Os
`.drawio` foram recuperados a partir dos metadados `mxfile` embutidos nos PNGs exportados pelo
diagrams.net e revisados para refletir as decisões D12 e as correções P5, P6 e P7; os PNGs foram
reexportados em 300 dpi.

### 1. Caso de uso

`docs/modelagem/caso-de-uso/`

| Arquivo | Descrição | Status |
|---|---|---|
| `Casos de Uso.drawio.png` | Diagrama de casos de uso | ✅ presente |
| `Casos de Uso.drawio` | Fonte editável | ✅ atualizado |

**Conteúdo:** 3 atores (Aplicação Cliente simulada pelo harness, Desenvolvedor, API do LLM),
9 casos de uso (UC01–UC09) e a fronteira do sistema **SaturnGate**. O encaminhamento ao LLM é
`UC04 extend UC01 [veredito == seguro]`; o bloqueio é `UC06/UC07 extend UC01 [veredito ==
inseguro]`; `UC05` tem a nota de autenticação (`X-API-Key`/401). A nota de escopo registra que
`429` e `fail-mode` são infraestrutura, não casos de uso.

### 2. Diagrama de sequência

`docs/modelagem/sequencia/`

| Arquivo | Descrição | Status |
|---|---|---|
| `Diagrama de Sequência.drawio.png` | Diagrama de sequência do fluxo principal | ✅ presente |
| `Diagrama de Sequência.drawio` | Fonte editável | ✅ atualizado |
| `Consulta ao Prompt Higienizado.drawio.png` | Sequência da consulta do RF09 (UC05) | ✅ presente |
| `Consulta ao Prompt Higienizado.drawio` | Fonte editável | ✅ presente |

**Conteúdo:** 4 participantes (Aplicação Cliente (harness), SaturnGate Gateway, SaturnGate Motor
de Análise, API do LLM) e um fragmento `alt` com os ramos `[Veredito == Seguro]` e
`[Veredito == Inseguro]`, com as mensagens numeradas. A autochamada do Motor é
`Classificar; se SEGURO, executar NER (D13)`: no bloqueio o NER não roda. O segundo diagrama,
*Consulta ao Prompt Higienizado*, modela o UC05: `GET /v1/sanitized/{request_id}` com `X-API-Key`,
`200 OK`, `401` e a nota de `404` para `request_id` desconhecido/expirado.

### 3. Modelo C4

`docs/modelagem/c4/`

| Arquivo | Nível | Descrição | Status |
|---|---|---|---|
| `Diagrama de Contexto.drawio.png` / `.drawio` | 1 | Sistema, atores externos e fronteiras | ✅ presente |
| `Diagrama de Container.drawio.png` / `.drawio` | 2 | Contêineres, tecnologias e protocolos | ✅ presente |

**Conteúdo nível 1:** Usuário (Person), Cliente (simulado pelo harness), SaturnGate e API do LLM
(Software Systems), com as relações de ida e volta.
**Conteúdo nível 2:** fronteira **SaturnGate** com 3 contêineres — *Gateway de Segurança*
[Golang], *Motor de Análise* [Python/FastAPI] e *Vault de prompts higienizados* [memória, TTL] —,
os externos *Cliente (simulado pelo harness)* e *API do LLM*, e o ator **Desenvolvedor**. O Motor
classifica e só executa o NER quando o veredito é seguro (D13). As relações incluem
`Gateway ↔ Cliente` (200/403), `Gateway ↔ Vault`, `Gateway ↔ Motor` e
`Desenvolvedor → Gateway` (`GET /v1/sanitized/{request_id}` + `X-API-Key`).

## Convenção de nomes

- Tudo em **minúsculas**, separado por **hífen** (`kebab-case`), sem espaços ou acentos.
- Preferir **PNG** para as imagens; manter o fonte editável (`.drawio`, `.puml`, `.svg`) ao lado,
  para permitir revisão.
- Uma imagem por arquivo, nomeada pelo que ela representa — evite `diagrama1.png`, `print.png`.

> Os arquivos atuais usam os nomes originais escolhidos no diagrams.net, com espaços e acentos.
> Isso funciona, mas exige quebra de linha em links Markdown
> (`![alt](<caminho com espaço.png>)`) e complica uso em linha de comando e em URLs. Renomear
> para `kebab-case` é opcional e pode ser feito a qualquer momento.

## Análise das modelagens — pontos de atenção

Levantamento feito sobre os quatro diagramas. As lacunas estão catalogadas como **P1–P11** no
[README principal](../README.md#lacunas-e-pendências) — **P1, P2, P3, P4 e P9 já estão resolvidas**;
os pontos abaixo são os de maior impacto nas decisões de implementação.

| Ponto | Onde | Implicação |
|---|---|---|
| O Motor de Análise **retorna o prompt higienizado**, não offsets | C4 nível 2 e sequência | ✅ **resolvido** — contraria a decisão D2 original; adotada a adesão às modelagens. O contrato devolve `prompt_higienizado` e `context_texts_higienizadas`; ver a nota sobre D2 no [README principal](../README.md#nota-sobre-d2--resolvida). |
| Divisão de mascaramento entre os contêineres | C4 nível 2 | Gateway faz DLP rápido por **Regex**; Motor de Análise faz mascaramento complexo por **NER**. Ambos sob o mesmo caso de uso `UC02`. |
| Nenhum contêiner de persistência | C4 nível 2 | ✅ **resolvido** — o **Vault de prompts higienizados** [memória, TTL] foi acrescentado ao nível 2, com a relação `Gateway ↔ Vault` (P4). |
| `UC05` não aparece na sequência | Diagrama de sequência | ✅ **resolvido** — segundo diagrama, *Consulta ao Prompt Higienizado*, com `200`, `401` e nota de `404` (P5). |
| Dois `403 Forbidden` no ramo inseguro | Diagrama de sequência | ✅ **resolvido** — o Motor devolve `200 OK (veredito = INSEGURO)` e o único `403` é `Gateway → Cliente` (P6). |
| `UC05` está associado ao **Desenvolvedor** | Caso de uso | ✅ coerente: a rota do RF09 é uma API para desenvolvedores. A autenticação (`X-API-Key`, 401) está anotada no diagrama (P10). |
| `UC03` **include** `UC04` | Caso de uso | ✅ **corrigido** — o encaminhamento é condicional: `UC04 extend UC01 [veredito == seguro]`; `UC06/UC07 extend UC01 [veredito == inseguro]`. |
| Admissão (`429`) e `fail-mode` | Caso de uso / C4 | Fora da modelagem funcional; registrados na nota de escopo do diagrama e no README. |

## Estado da implementação

| Marco | Situação |
|---|---|
| M0 — fundação (Compose, healthchecks, `.env.example`, mock) | ✅ concluído |
| M1 — contrato e fluxo de ponta a ponta | ✅ concluído |
| M2 — Gateway completo (Regex, Vault, fail-mode, auditoria) | ✅ concluído |
| M3 — NER contextual (Presidio + spaCy) e harness de avaliação | ✅ concluído |
| M4 — corpus externo, conjunto congelado, backend `sklearn` e métricas | ✅ concluído — 88,7% de acurácia binária, 82,8% de detecção e 6,1% de falso bloqueio no conjunto avaliado; ver [`harness/relatorios/m4-comparacao.md`](../harness/relatorios/m4-comparacao.md) |
| M5 — escalonamento, calibração e fechamento do escopo | ✅ concluído — ~110 → ~310 req/s com quatro workers e **4,2× de vazão com quatro réplicas no Compose** (p95 812,5 → 237,0 ms, [`harness/relatorios/m5-escala.md`](../harness/relatorios/m5-escala.md)); falso negativo (17,2%) e cobertura de explicação (46,8%) medidos em [`harness/relatorios/m4-calibracao.md`](../harness/relatorios/m4-calibracao.md); `transformer` (D11) e integração com a Lex AI (D12) **fora do escopo** |

As decisões **D2** e **D10** foram resolvidas na implementação e as notas correspondentes estão no
[README principal](../README.md#decisões-de-projeto). Das lacunas das modelagens: **P4, P5, P6, P7
e P10** foram fechadas na revisão dos diagramas; **P8** (re-hidratação) permanece como limitação
declarada de escopo; **P11** (lock do Presidio) foi medida — ~110 req/s por instância do Motor de
Análise e ~310 req/s com quatro workers.

> **Revisão das modelagens (D12) concluída.** Os quatro diagramas deixaram de mostrar a **Lex AI**
> como sistema externo: o C4 nível 1 e o nível 2 passam a ter o **Cliente (simulado pelo harness)**,
> o caso de uso tem a **Aplicação Cliente (harness)** e a sequência tem a **Aplicação Cliente
> (harness)**. O nível 2 ganhou o **Vault**, o ator **Desenvolvedor** e as setas de resposta; a
> sequência ganhou o diagrama de consulta do RF09. As fontes `.drawio` e os PNGs foram atualizados
> e exportados em 300 dpi.
