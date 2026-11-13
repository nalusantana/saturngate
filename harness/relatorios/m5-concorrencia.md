# Latência sob concorrência (RN01 / P11)

Medição feita com `harness/carga.py`, que mantém a mesma carga fixa em todos os
níveis — dois prompts que devem ser aprovados e dois que devem ser bloqueados,
alternados — e mede latência por caminho e throughput agregado. Pilha nativa:
Gateway (`gateway.exe`), Motor de Análise (`uvicorn`, 1 worker, `CLASSIFIER_BACKEND=sklearn`)
e `mock-llm`. Máquina: 12 processadores lógicos, Windows.

O `cliente.py` mede uma requisição por vez, o que basta para comparar backends, mas
não responde ao RN01: um assistente virtual atende vários usuários ao mesmo tempo.
E a pendência **P11** registrava que o `AnalyzerEngine` do Presidio é protegido por
*lock* no Motor de Análise. Esta é a medição que a P11 pedia.

## 1. NER ligado (configuração dos relatórios de avaliação)

| clientes | requisições | throughput | aprovado p50 | aprovado p95 | bloqueado p95 | erros |
|---|---|---|---|---|---|---|
| 1 | 100 | **111,5 req/s** | 8,7 ms | 10,9 ms | 10,5 ms | 0 |
| 4 | 400 | **112,7 req/s** | 35,6 ms | 39,2 ms | 39,1 ms | 0 |
| 16 | 1.600 | **115,0 req/s** | 138,0 ms | 146,9 ms | 148,2 ms | 0 |
| 32 | 3.200 | **103,0 req/s** | 312,7 ms | 332,1 ms | 331,7 ms | 0 |

## 2. NER desligado (mesma pilha, mesmo backend)

| clientes | requisições | throughput | aprovado p50 | aprovado p95 | bloqueado p95 | erros |
|---|---|---|---|---|---|---|
| 1 | 100 | **268,8 req/s** | 3,7 ms | 5,1 ms | 4,7 ms | 0 |
| 4 | 400 | **373,2 req/s** | 10,8 ms | 12,9 ms | 12,9 ms | 0 |
| 16 | 1.600 | **380,2 req/s** | 41,4 ms | 49,1 ms | 52,3 ms | 0 |
| 32 | 3.200 | **367,7 req/s** | 83,0 ms | 104,5 ms | 110,0 ms | 0 |

## 3. Diagnóstico da P11

Com o NER ligado o throughput é **constante** (~110 req/s) de 1 a 32 clientes, e a
latência cresce linearmente com a concorrência: os clientes passam a esperar na fila
de um único *lock*. Com o NER desligado o throughput sobe 3,4× e a latência p95 em
32 clientes cai de 332 ms para 105 ms.

O teto de ~110 req/s com NER equivale a ~9 ms por requisição — o mesmo tempo que uma
requisição serial mede. Ou seja: o *lock* do Presidio serializa a etapa de
mascaramento contextual, e o custo do classificador (`sklearn`, ~2–4 ms) fica dentro
desse mesmo patamar. A conclusão é que **o gargalo não é o modelo, é o NER**, e o
número que o RN01 pede depende de quantas instâncias do Motor de Análise existem:

| concorrência | latência p95 aprovado | leitura para o RN01 |
|---|---|---|
| 1 cliente | 10,9 ms | sobrecarga desprezível |
| 4 clientes | 39,2 ms | aceitável para uso interativo |
| 16 clientes | 146,9 ms | degradação perceptível |
| 32 clientes | 332,1 ms | fila dominante |

## 4. O que não foi medido — e por quê

A mitigação natural é mais de uma instância do Motor de Análise: cada processo tem o
próprio `AnalyzerEngine` e, portanto, o próprio *lock*. A tentativa de medir
`uvicorn --workers 4` **não foi possível neste ambiente**: o supervisor de múltiplos
processos do uvicorn usa `multiprocessing.Pipe`, e a política de execução local
bloqueia a criação de *named pipes* (`PermissionError: [WinError 5]`). O artefato
registra a limitação em vez de reportar um número que não foi medido.

Alternativas para o M5, em ordem de custo:

1. **réplicas do Motor de Análise** (`docker compose up --scale analyzer=N`), cada uma
   com o próprio *lock* — a via mais barata e a que o Compose já suporta;
2. **pool de analisadores** dentro do processo, um por thread, se o Presidio se
   confirmar seguro para instâncias independentes;
3. **tirar o NER do caminho crítico** do veredito (mascarar antes de encaminhar ao
   LLM, em paralelo à classificação), o que muda o contrato do Motor de Análise;
4. backend de NER alternativo com inferência sem *lock* global.

O artigo deve declarar o teto medido (~110 req/s por instância, fila a partir de
16 clientes) junto com o desenho: o número é do artefato como medido, não do
Presidio em si.

## 5. Como reproduzir

```powershell
# pilha nativa com NER
python harness/carga.py --niveis 1,4,16,32 --requisicoes 100

# mesma medição sem NER, para isolar o gargalo
# (Motor de Análise com NER_ENABLED=false, reiniciado)
python harness/carga.py --niveis 1,4,16,32 --requisicoes 100
```
