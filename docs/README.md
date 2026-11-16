# Documentação e Modelagens

Índice da documentação do projeto **SaturnGate**.

## Modelagens — fonte de verdade da arquitetura

As modelagens oficiais **precedem a implementação**. Qualquer divergência entre o código e o que
está documentado aqui deve ser tratada como bug no código, ou como necessidade explícita de
revisão da modelagem — nunca resolvida silenciosamente.

Cada diagrama está disponível em **PNG** (visualização) e em **`.drawio`** (fonte editável). Os
`.drawio` foram recuperados a partir dos metadados `mxfile` embutidos nos PNGs exportados pelo
diagrams.net, então são a fonte original e podem ser reabertos e editados normalmente.

### 1. Caso de uso

`docs/modelagem/caso-de-uso/`

| Arquivo | Descrição | Status |
|---|---|---|
| `Casos de Uso.drawio.png` | Diagrama de casos de uso | ✅ presente |
| `Casos de Uso.drawio` | Fonte editável | ✅ recuperado |

**Conteúdo:** 3 atores (Aplicação Cliente / Lex AI, Desenvolvedor, API do LLM), 9 casos de uso
(UC01–UC09) e a fronteira do sistema **SaturnGate**.

### 2. Diagrama de sequência

`docs/modelagem/sequencia/`

| Arquivo | Descrição | Status |
|---|---|---|
| `Diagrama de Sequência.drawio.png` | Diagrama de sequência | ✅ presente |
| `Diagrama de Sequência.drawio` | Fonte editável | ✅ recuperado |

**Conteúdo:** 4 participantes (Aplicação Cliente / Lex AI, SaturnGate Gateway, SaturnGate Motor
de Análise, API do LLM) e um fragmento `alt` com os ramos `[Veredito == Seguro]` e
`[Veredito == Inseguro]`.

### 3. Modelo C4

`docs/modelagem/c4/`

| Arquivo | Nível | Descrição | Status |
|---|---|---|---|
| `Diagrama de Contexto.drawio.png` / `.drawio` | 1 | Sistema, atores externos e fronteiras | ✅ presente |
| `Diagrama de Container.drawio.png` / `.drawio` | 2 | Contêineres, tecnologias e protocolos | ✅ presente |

**Conteúdo nível 1:** Usuário (Person), Lex AI (Software System), SaturnGate (Software System),
API do LLM (Software System).
**Conteúdo nível 2:** fronteira **SaturnGate** com 2 contêineres — *Gateway de Segurança*
[Golang] e *Motor de Análise* [Python/FastAPI] — e os externos *Lex AI* e *API do LLM*.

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
| Nenhum contêiner de persistência | C4 nível 2 | `UC05` (Consultar Prompt Higienizado) não tem onde armazenar o dado — lacuna **P4**, resolvida com *vault* em memória no Gateway. |
| `UC05` não aparece na sequência | Diagrama de sequência | O fluxo de consulta não tem modelagem comportamental — lacuna **P5**. |
| Dois `403 Forbidden` no ramo inseguro | Diagrama de sequência | Ambiguidade sobre quem emite o 403 — lacuna **P6**. |
| `UC05` está associado ao **Desenvolvedor** | Caso de uso | A rota de consulta do RF09 é uma API para desenvolvedores, não um endpoint consumido pela Lex AI. Autenticação dessa rota é a lacuna **P10**. |
| `UC03` **include** `UC04` | Caso de uso | O encaminhamento ao LLM é modelado como inclusão da classificação, e não como ramo condicional. Vale conferir se é intencional. |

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
[README principal](../README.md#decisões-de-projeto). Das lacunas das modelagens: **P10** (consulta
do RF09 sem autenticação) passou a ser fechável por variável de ambiente (`VAULT_API_KEY`, header
`X-API-Key`); **P11** (lock do Presidio) foi medida — ~110 req/s por instância do Motor de Análise e
~310 req/s com quatro workers. Continuam dependendo de revisão das modelagens: **P5**, **P6**,
**P7** e **P8**.

> **Revisão pendente nos diagramas (D12):** a aplicação cliente **Lex AI** saiu do escopo do
> projeto — o artefato é o middleware e a validação é feita por simulação no `harness/`. Os quatro
> diagramas ainda a mostram como ator/sistema externo e precisam perder essa referência: no C4
> nível 1 ela deixa de ser sistema externo, no nível 2 a seta de entrada passa a vir do
> "Cliente (simulado pelo harness)", e no caso de uso o ator da aplicação cliente muda de nome. A
> revisão dos `.drawio` está a cargo da autora.
