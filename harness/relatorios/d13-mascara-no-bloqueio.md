# Mascaramento no bloqueio: A/B com o mesmo harness (D13)

A decisão D13 pulou o mascaramento contextual no veredito `INSEGURO`: o texto não segue para o
LLM, então o prompt higienizado não tem consumidor. A flag `MASK_ON_BLOCK` existe para medir as
duas versões em vez de afirmar o ganho — esta página é a medição no **laço fechado**, com a mesma
carga e o mesmo harness de [`m5-decomposicao.md`](m5-decomposicao.md). A pergunta do caminho
aprovado com **taxa de chegada fixa** está em [`d13-taxa-fixa.md`](d13-taxa-fixa.md).

## 1. Desenho

- **Carga fixa do harness** (`harness/carga.py`): dois prompts aprovados e dois bloqueados,
  alternados, 100 requisições por cliente nos níveis 4, 16 e 32 — a mesma carga das medições de
  RN01/P11.
- **Pilha nativa**: uma instância do Motor (`sklearn`, `NER_ENABLED=true`, spaCy `pt_core_news_md`),
  Gateway e `mock-llm` com atraso 0, sem fila de admissão (`ANALYZER_MAX_INFLIGHT=0`). Mede-se
  capacidade, não a política de recusa.
- **Duas execuções**: `MASK_ON_BLOCK=false` (padrão, D13) e `MASK_ON_BLOCK=true` (comportamento
  anterior). Só a flag muda; o resto da pilha é idêntico.
- **Controle**: a execução com a flag ligada reproduz a medição anterior de `completo` dentro de
  ~8% (p50 aprovado de 42,2 ms contra 38,8 ms em 4 clientes; vazão de 90,8 contra 97,7 req/s), o
  que confirma que a sessão é comparável. A dispersão declarada da máquina é dessa ordem, então
  **a razão entre as duas versões é o resultado; os valores absolutos não são portáveis**.

Relatórios brutos: [`m5-carga-mascara-bloqueio-off.md`](m5-carga-mascara-bloqueio-off.md) e
[`m5-carga-mascara-bloqueio-on.md`](m5-carga-mascara-bloqueio-on.md).

## 2. Caminho bloqueado (não aciona o `mock-llm`)

| clientes | `MASK_ON_BLOCK=false` p50 / p95 / p99 | `MASK_ON_BLOCK=true` p50 / p95 / p99 | Δ p50 |
|---|---|---|---|
| 4 | **5,1 / 6,7 / 7,1 ms** | 41,2 / 45,6 / 53,6 ms | −87,6% |
| 16 | **5,3 / 6,5 / 30,1 ms** | 164,8 / 170,6 / 173,0 ms | −96,8% |
| 32 | **5,3 / 6,6 / 44,7 ms** | 331,5 / 341,5 / 426,9 ms | −98,4% |

Sem o NER, a requisição barrada custa ~5 ms — Regex no Gateway, classificação no Motor e o
`403` —, contra os 41–331 ms que ela pagava para ser mascarada antes de ser descartada. A partir de
16 clientes a diferença é a própria fila do `lock` do Presidio, que já era o gargalo medido: a
requisição bloqueada não apenas ficou mais barata, ela **deixou de disputar o recurso serializado**
com as requisições que realmente seguem para o LLM.

## 3. Vazão

| clientes | `MASK_ON_BLOCK=false` | `MASK_ON_BLOCK=true` | Δ |
|---|---|---|---|
| 4 | **138,8 req/s** | 90,8 req/s | +52,9% |
| 16 | **147,9 req/s** | 96,8 req/s | +52,8% |
| 32 | **145,6 req/s** | 95,8 req/s | +52,0% |

A carga é 50% aprovada: metade do tráfego deixa de pagar NER, e a vazão sobe ~52%. O ganho é
da **metade bloqueada** — uma requisição aprovada continua sendo mascarada e continua pagando o
`lock`.

## 4. Caminho aprovado no mesmo laço — e por que ele não é o ganho

| clientes | `MASK_ON_BLOCK=false` p50 / p95 | `MASK_ON_BLOCK=true` p50 / p95 | aprovadas/s (off → on) |
|---|---|---|---|
| 4 | 48,0 / 54,4 ms | 42,2 / 46,4 ms | 69,4 → 45,4 |
| 16 | 209,7 / 232,8 ms | 165,2 / 170,8 ms | 74,0 → 48,4 |
| 32 | 429,1 / 477,2 ms | 331,9 / 341,9 ms | 72,8 → 47,9 |

O caminho aprovado aparece **mais lento** com a flag desligada, o que não é custo acrescentado: o
gerador é um laço fechado. Com metade das requisições ficando baratas, os mesmos clientes giram
mais rápido e geram **mais requisições aprovadas por segundo** (69 → 45 em 4 clientes; 73 → 48 em
32), e a requisição aprovada é justamente a que ainda segura o `lock` do NER. A carga de trabalho
do caminho caro aumentou; a latência dele responde a isso.

A pergunta que este laço não responde — *com a mesma taxa de chegada, o aprovado ficou mais
rápido?* — foi medida em [`d13-taxa-fixa.md`](d13-taxa-fixa.md): em 40–80 req/s, o caminho
aprovado fica **7–13% mais rápido em p50 e 10–23% em p95** com a flag desligada, sem regressão. O
efeito deste laço, portanto, é de **saturação**: a vazão sobe porque o gerador aproveita a folga
que o bloqueio deixou. O que esta página sustenta é o custo do caminho bloqueado e a vazão total
do laço; a latência do aprovado com chegada fixa está na outra página.

## 5. O que muda na auditoria

| | `MASK_ON_BLOCK=false` | `MASK_ON_BLOCK=true` |
|---|---|---|
| `prompt_higienizado` no bloqueio | `""` | texto mascarado |
| `context_texts_higienizadas` | `[]` | um por contexto recebido |
| `ner_findings` | `[]` | contagem por tipo de entidade |
| `masking_skipped` no evento | `true` | ausente |
| `pii_findings` (Regex) no evento | contagem por tipo | contagem por tipo |

Os achados de Regex continuam registrados nos dois modos: CPF, CNPJ, telefone e e-mail seguem
auditáveis no bloqueio (RF10). O que a flag desligada deixa de registrar é o mapa de entidades
contextuais — nomes, locais e razões sociais — da requisição que não chegaria ao LLM de qualquer
forma. Como `ner_findings` vazio passaria a ser ambíguo, o evento carrega `masking_skipped: true`,
e é por isso que a ausência é lida como decisão, não como resultado.

## 6. Limites

- **Uma execução por modo**, na mesma máquina e sessão, com a dispersão de ~8% já declarada em
  [`m5-decomposicao.md`](m5-decomposicao.md). A razão de ~8× no custo do bloqueio está muito acima
  do ruído; os percentis individuais do caminho aprovado, não.
- **Laço fechado**: a vazão sobe porque o gerador aproveita a folga. Em taxa de chegada fixa o
  efeito é outro, e está medido em [`d13-taxa-fixa.md`](d13-taxa-fixa.md): o aprovado fica 7–13%
  mais rápido em p50 e o bloqueado ~67% mais rápido; o +52% de vazão é o regime saturado, não uma
  promessa de latência.
- **Só o tráfego bloqueado se beneficia**. O caminho aprovado mantém o mascaramento, que continua
  sendo a etapa mais cara do Motor (~70% da sobrecarga na decomposição).
- **O piso de ~5 ms** inclui o custo fixo do Gateway, do transporte e do classificador; não é o
  custo do Regex isolado.

## 7. Como reproduzir

```powershell
# D13 desligada (padrão): o bloqueio não mascara
$env:MASK_ON_BLOCK="false"
.\scripts\decomposicao.ps1 -Configuracao completo -Niveis "4,16,32" -Requisicoes 100 `
    -Saida harness/relatorios/m5-carga-mascara-bloqueio-off.md

# D13 ligada: o bloqueio volta a mascarar (A/B)
$env:MASK_ON_BLOCK="true"
.\scripts\decomposicao.ps1 -Configuracao completo -Niveis "4,16,32" -Requisicoes 100 `
    -Saida harness/relatorios/m5-carga-mascara-bloqueio-on.md
```

O script sobe e encerra os próprios serviços e recusa medir com as portas 8000, 8080 e 9000
ocupadas. O `/health` do Motor informa `mask_on_block`, o que permite conferir qual versão está no
ar antes de cada execução.
