# Latência sob concorrência (RN01 / P11)

Medição feita com `harness/carga.py`, que mantém a mesma carga fixa em todos os
níveis — dois prompts aprovados e dois bloqueados pelos dois backends, alternados —
e mede latência por caminho e throughput agregado. Pilha nativa: Gateway
(`gateway.exe`), Motor de Análise (`uvicorn`, `CLASSIFIER_BACKEND=sklearn`, NER
ligado) e `mock-llm`. Máquina: 12 processadores lógicos, Windows.

O `cliente.py` mede uma requisição por vez, o que basta para comparar backends, mas
não responde ao RN01: um assistente virtual atende vários usuários ao mesmo tempo. E
a pendência **P11** registrava que o `AnalyzerEngine` do Presidio é protegido por
*lock* no Motor de Análise. Estas são as duas medições que a P11 pedia: o gargalo e a
mitigação.

## 1. Uma instância do Motor de Análise (linha de base)

[`m5-carga-1worker.md`](m5-carga-1worker.md)

| clientes | requisições | throughput | aprovado p50 | aprovado p95 | bloqueado p95 | erros |
|---|---|---|---|---|---|---|
| 1 | 100 | **108,0 req/s** | 9,5 ms | 12,2 ms | 10,1 ms | 0 |
| 4 | 400 | **113,0 req/s** | 34,4 ms | 39,5 ms | 38,5 ms | 0 |
| 16 | 1.600 | **113,0 req/s** | 138,3 ms | 165,7 ms | 167,8 ms | 0 |
| 32 | 3.200 | **102,8 req/s** | 317,4 ms | 344,1 ms | 343,6 ms | 0 |

## 2. Quatro workers (mitigação da P11)

[`m5-carga-4workers.md`](m5-carga-4workers.md)

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 4
```

| clientes | requisições | throughput | aprovado p50 | aprovado p95 | bloqueado p95 | erros |
|---|---|---|---|---|---|---|
| 1 | 100 | 102,7 req/s | 9,8 ms | 12,3 ms | 10,2 ms | 0 |
| 4 | 400 | **304,9 req/s** | 12,7 ms | 15,6 ms | 13,3 ms | 0 |
| 16 | 1.600 | **323,7 req/s** | 34,1 ms | 107,4 ms | 108,6 ms | 0 |
| 32 | 3.200 | **301,0 req/s** | 109,9 ms | 155,2 ms | 152,6 ms | 0 |

## 3. Diagnóstico

Com uma instância, o throughput é **constante** (~110 req/s) de 1 a 32 clientes, e a
latência p95 cresce linearmente: os clientes esperam na fila de um único *lock*. O
teto de ~110 req/s equivale aos ~9 ms que uma requisição serial gasta — o custo do
classificador (~2–4 ms) fica dentro do patamar do NER, então **o gargalo é o lock do
Presidio, não o modelo**.

Com quatro workers — quatro processos, cada um com o próprio `AnalyzerEngine` e,
portanto, o próprio *lock* — o throughput sobe para ~310 req/s (**2,7×**) e a p95 em
32 clientes cai de 344 ms para 155 ms. O ganho é sublinear por dois motivos medidos
aqui: o NER é trabalho de CPU (12 núcleos compartilhados com Gateway, `mock-llm` e
gerador de carga) e cada requisição ainda passa por regex, vetorização e inferência.

| concorrência | p95 aprovado, 1 instância | p95 aprovado, 4 workers | leitura para o RN01 |
|---|---|---|---|
| 1 cliente | 12,2 ms | 12,3 ms | sem diferença: o custo por requisição não muda |
| 4 clientes | 39,5 ms | 15,6 ms | a fila desaparece |
| 16 clientes | 165,7 ms | 107,4 ms | degradação cai para a metade |
| 32 clientes | 344,1 ms | 155,2 ms | fila dominante em ambos, mas 2,2× menor |

## 4. Escopo da medição

- **Réplicas no Compose.** O caminho de produção é `docker compose up --scale
  analyzer=N`: cada réplica é um processo com o próprio *lock*. Executado depois desta
  medição, com o `container_name` e a porta única corrigidos no `docker-compose.yml` (o
  arquivo não permitia escalar): quatro réplicas entregam **4,2×** de vazão e p95 3,4× menor
  em 32 clientes — ver [`m5-escala.md`](m5-escala.md).
- **Alternativas não medidas**, em ordem de custo: pool de `AnalyzerEngine` por
  thread no mesmo processo (se o Presidio se confirmar seguro para instâncias
  independentes), NER fora do caminho crítico do veredito e backend de NER sem
  *lock* global.
- **Carga fixa validada.** O `carga.py` confere no aquecimento se cada prompt cai no
  ramo esperado e avisa quando um caso muda de lado. Foi o que aconteceu antes da
  correção: um dos prompts bloqueados passou a ser aprovado depois do retreino com
  negativos in-domain, e o mix virou 3:1 — os números desta página são da carga
  corrigida, 2 aprovados e 2 bloqueados em todos os níveis.

## 5. Fila de admissão (RN01)

O diagnóstico acima descreve o sintoma, não a correção: com o *lock* como teto, aumentar a
concorrência não aumenta a vazão, só o tempo de espera — e nada é recusado, o que deixa a
negação de serviço barata. O Gateway passou a limitar a fila de consulta ao Motor de Análise
(`ANALYZER_MAX_INFLIGHT` e `ADMISSION_TIMEOUT`) e a recusar com `429` + `Retry-After` em vez de
enfileirar sem limite.

Medição dedicada, mesma carga e mesma pilha, com e sem a fila:
[`m5-admissao.md`](m5-admissao.md). Em 32 clientes: vazão útil inalterada (~125 req/s, o teto do
Motor), **47,4% das requisições recusadas em ~101 ms** e p95 das atendidas de
**269,6 ms → 165,8 ms**. Abaixo da saturação não houve recusa e a latência ficou igual.

## 6. Como reproduzir

```powershell
# pilha nativa com o Motor de Análise em uma instância
python harness/carga.py --niveis 1,4,16,32 --requisicoes 100

# mesma medição com quatro workers (o supervisor do uvicorn usa multiprocessing)
cd analyzer
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 4
python harness/carga.py --niveis 1,4,16,32 --requisicoes 100

# com fila de admissão: 8 vagas e orçamento de 100 ms no Gateway
$env:ANALYZER_MAX_INFLIGHT="8"; $env:ADMISSION_TIMEOUT="100ms"
python harness/carga.py --niveis 4,16,32 --requisicoes 100
```
