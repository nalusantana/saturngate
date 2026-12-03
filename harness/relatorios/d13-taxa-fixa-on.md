# Carga de taxa fixa (RN01 / D13)

Gateway: `http://127.0.0.1:8080` · taxa aberta determinística · mesmos 4 casos da `carga.py` (dois aprovados e dois bloqueados).

## Latência por caminho em cada taxa de chegada

| taxa alvo (req/s) | requisições | vazão (req/s) | atraso do gerador p95 | aprovado n | aprovado p50 | aprovado p95 | aprovado p99 | bloqueado n | bloqueado p50 | bloqueado p95 | bloqueado p99 | desvios | erros | gerador |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 40 | 1200 | 40.0 | 0.6 ms | 600 | 10.9 ms | 14.8 ms | 20.1 ms | 600 | 10.0 ms | 12.8 ms | 23.5 ms | 0 | 0 | ok |
| 60 | 1800 | 60.0 | 0.6 ms | 900 | 11.3 ms | 14.8 ms | 17.5 ms | 900 | 10.2 ms | 12.9 ms | 15.9 ms | 0 | 0 | ok |
| 80 | 2400 | 80.0 | 0.6 ms | 1200 | 11.2 ms | 18.4 ms | 35.7 ms | 1200 | 10.2 ms | 14.1 ms | 33.6 ms | 0 | 0 | ok |

O caminho aprovado inclui o `mock-llm` (atraso 0), então seus percentis medem o
caminho completo; o bloqueado mede só a sobrecarga do middleware. A latência vai do
envio à resposta: o tempo de espera do cliente não entra.

**Atraso do gerador** é o intervalo entre o horário agendado e o envio real. Enquanto
o p95 ficar abaixo de 50 ms, o gerador sustentou a taxa e a linha é
uma medida de taxa fixa; acima disso ele virou o gargalo e a linha é marcada como
*lento* — a comparação naquela taxa não vale.

## Distribuição de status

- 40 req/s: {"200": 600, "403": 600}
- 60 req/s: {"200": 900, "403": 900}
- 80 req/s: {"200": 1200, "403": 1200}

