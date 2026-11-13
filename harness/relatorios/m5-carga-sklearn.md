# Carga concorrente (RN01 / P11)

Gateway: `http://127.0.0.1:8080` · carga fixa de 4 prompts alternando aprovado e bloqueado.

## Throughput e latência por nível de concorrência

| clientes | requisições | throughput (req/s) | aprovado p50 | aprovado p95 | aprovado p99 | bloqueado p50 | bloqueado p95 | bloqueado p99 | erros |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 100 | 111.5 | 8.7 ms | 10.9 ms | 11.3 ms | 8.8 ms | 10.5 ms | 10.7 ms | 0 |
| 4 | 400 | 112.7 | 35.6 ms | 39.2 ms | 40.2 ms | 35.2 ms | 39.1 ms | 40.6 ms | 0 |
| 16 | 1600 | 115.0 | 138.0 ms | 146.9 ms | 161.8 ms | 137.7 ms | 148.2 ms | 202.6 ms | 0 |
| 32 | 3200 | 103.0 | 312.7 ms | 332.1 ms | 382.7 ms | 312.4 ms | 331.7 ms | 378.6 ms | 0 |

O caminho bloqueado não aciona o LLM, então seus percentis medem a sobrecarga do
middleware. O caminho aprovado soma essa sobrecarga ao tempo do `mock-llm`, que não
representa um provedor real.

## Distribuição de status

- 1 cliente(s): {"200": 50, "403": 50}
- 4 cliente(s): {"200": 200, "403": 200}
- 16 cliente(s): {"200": 800, "403": 800}
- 32 cliente(s): {"200": 1600, "403": 1600}

