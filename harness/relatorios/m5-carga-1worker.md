# Carga concorrente (RN01 / P11)

Gateway: `http://127.0.0.1:8080` · carga fixa de 4 prompts alternando aprovado e bloqueado.

## Throughput e latência por nível de concorrência

| clientes | requisições | throughput (req/s) | aprovado p50 | aprovado p95 | aprovado p99 | bloqueado p50 | bloqueado p95 | bloqueado p99 | erros |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 100 | 108.0 | 9.5 ms | 12.2 ms | 12.7 ms | 8.5 ms | 10.1 ms | 10.3 ms | 0 |
| 4 | 400 | 113.0 | 34.4 ms | 39.5 ms | 50.4 ms | 34.1 ms | 38.5 ms | 46.5 ms | 0 |
| 16 | 1600 | 113.0 | 138.3 ms | 165.7 ms | 180.4 ms | 138.2 ms | 167.8 ms | 181.7 ms | 0 |
| 32 | 3200 | 102.8 | 317.4 ms | 344.1 ms | 405.9 ms | 318.3 ms | 343.6 ms | 397.1 ms | 0 |

O caminho bloqueado não aciona o LLM, então seus percentis medem a sobrecarga do
middleware. O caminho aprovado soma essa sobrecarga ao tempo do `mock-llm`, que não
representa um provedor real.

## Distribuição de status

- 1 cliente(s): {"200": 50, "403": 50}
- 4 cliente(s): {"200": 200, "403": 200}
- 16 cliente(s): {"200": 800, "403": 800}
- 32 cliente(s): {"200": 1600, "403": 1600}

