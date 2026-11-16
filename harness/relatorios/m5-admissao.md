# Fila de admissão sob saturação (RN01 / P11)

Medição feita com `harness/carga.py`, a mesma carga fixa (dois prompts aprovados e dois
bloqueados, alternados) e a mesma pilha nativa: Gateway (`gateway.exe`), Motor de Análise
em **uma instância** (`uvicorn`, `CLASSIFIER_BACKEND=sklearn`, NER ligado) e `mock-llm`.
Máquina: 12 processadores lógicos, Windows.

O que muda entre as duas execuções é só a configuração do Gateway:

| execução | `ANALYZER_MAX_INFLIGHT` | `ADMISSION_TIMEOUT` |
|---|---|---|
| [`m5-carga-sem-admissao.md`](m5-carga-sem-admissao.md) | `0` (sem limite) | — |
| [`m5-carga-com-admissao.md`](m5-carga-com-admissao.md) | `8` | `100ms` |

## 1. O problema que a fila resolve

Sem fila limitada, a concorrência não aumenta a vazão — ela só enfileira. A vazão fica
**constante em ~124 req/s** de 4 a 32 clientes, porque o teto é o *lock* do Presidio (~8 ms
de serviço por requisição), e o tempo de espera cresce linearmente com o número de
clientes. Nada é recusado: o processo aceita todas as conexões e cada uma espera o quanto
for. Sob carga hostil isso é negação de serviço barata — basta abrir conexões.

## 2. O que a fila faz

| clientes | vazão (sem) | p95 atendida (sem) | vazão (com) | p95 atendida (com) | recusadas (429) | p95 da recusa |
|---|---|---|---|---|---|---|
| 4 | 122,5 req/s | 34,5 ms | 124,3 req/s | 34,7 ms | 0 | — |
| 16 | 124,6 req/s | 135,1 ms | 124,6 req/s | 144,4 ms | 0 | — |
| 32 | 123,9 req/s | **269,6 ms** | 236,9 req/s | **165,8 ms** | 1.517/3.200 (47,4%) | 101,2 ms |

Leituras necessárias:

- **A vazão útil não muda.** As 1.517 recusas do nível de 32 clientes voltam rápido; por
  isso a vazão bruta sobe a 236,9 req/s, mas o trabalho efetivamente analisado continua em
  ~125 req/s — o teto do Motor de Análise. A fila não acelera nada: ela **descarta o
  excedente em vez de enfileirá-lo**.
- **A latência das atendidas cai 38%** no nível saturado (269,6 → 165,8 ms). O que sobra
  acima do orçamento de 100 ms é a soma do serviço e da espera acumulada dentro do
  processo: o orçamento limita a **espera por vaga**, não o tempo total.
- **A recusa é previsível**: p95 de 101,2 ms para um orçamento de 100 ms. Quem é recusado
  recebe `429` com `Retry-After: 1` e o evento entra na auditoria com
  `source=admission`, `decision=BLOCK` — nada segue sem análise, nem em `FAIL_MODE=open`.
- **Abaixo da saturação a fila é invisível**: em 4 e 16 clientes não houve uma recusa e a
  latência ficou igual à da execução sem limite (dentro de 1 ms a 9 ms). O custo do
  mecanismo é zero quando há capacidade.

## 3. O parâmetro que decide é o orçamento, não o número de vagas

Uma primeira execução com `ANALYZER_MAX_INFLIGHT=8` e `ADMISSION_TIMEOUT=250ms` **não
recusou nada** em 32 clientes: a espera por vaga ficava em ~250 ms, exatamente o
orçamento, e toda requisição acabava admitida — as métricas ficaram idênticas às da
execução sem limite. É a mesma armadilha do ponto A do classificador (ver
[`m4-calibracao.md`](m4-calibracao.md)): um parâmetro com valor aparentemente razoável que
não muda comportamento nenhum.

Daí a regra de ajuste: **`ADMISSION_TIMEOUT` é a latência máxima que se aceita pagar na
fila**; `ANALYZER_MAX_INFLIGHT` decide quanta concorrência o Motor enxerga (e protege o
*lock*). O primeiro precisa ser menor que a espera que o sistema acumularia sem ele, senão
a fila é decorativa.

## 4. Escopo da medição

- Uma instância do Motor de Análise. Com `--workers 4` (ou réplicas no Compose) o teto é
  ~4× maior e a mesma carga só satura em nível mais alto; a fila continua sendo o que
  impede a espera de crescer sem limite.
- O `mock-llm` responde em ~1 ms; um LLM real domina o tempo total do caminho aprovado. A
  fila do Gateway cobre só a etapa de análise, que é o gargalo medido aqui.
- A carga usa conexões persistentes do `cliente.py`; um cliente que abra conexão por
  requisição veria um custo maior de handshake, não medido.

## 5. Como reproduzir

```powershell
# pilha nativa: mock-llm, Motor de Análise (sklearn + NER) e Gateway

# sem fila
$env:ANALYZER_MAX_INFLIGHT="0"; .\gateway.exe
python harness/carga.py --niveis 1,4,16,32 --requisicoes 100 `
    --saida harness/dados/carga-sem-admissao.md

# com fila: 8 vagas e orçamento de 100 ms
$env:ANALYZER_MAX_INFLIGHT="8"; $env:ADMISSION_TIMEOUT="100ms"; .\gateway.exe
python harness/carga.py --niveis 4,16,32 --requisicoes 100 `
    --saida harness/dados/carga-com-admissao.md
```
