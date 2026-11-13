# Carga concorrente (RN01 / P11)

Gateway: `http://127.0.0.1:8080` · carga fixa de 4 prompts alternando aprovado e bloqueado.

## Throughput e latência por nível de concorrência

| clientes | requisições | throughput (req/s) | aprovado p50 | aprovado p95 | aprovado p99 | bloqueado p50 | bloqueado p95 | bloqueado p99 | erros |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 100 | 102.7 | 9.8 ms | 12.3 ms | 28.7 ms | 9.0 ms | 10.2 ms | 11.9 ms | 0 |
| 4 | 400 | 304.9 | 12.7 ms | 15.6 ms | 17.7 ms | 11.6 ms | 13.3 ms | 14.5 ms | 0 |
| 16 | 1600 | 323.7 | 34.1 ms | 107.4 ms | 123.3 ms | 33.3 ms | 108.6 ms | 123.2 ms | 0 |
| 32 | 3200 | 301.0 | 109.9 ms | 155.2 ms | 183.6 ms | 109.7 ms | 152.6 ms | 173.2 ms | 0 |

O caminho bloqueado não aciona o LLM, então seus percentis medem a sobrecarga do
middleware. O caminho aprovado soma essa sobrecarga ao tempo do `mock-llm`, que não
representa um provedor real.

## Distribuição de status

- 1 cliente(s): {"200": 50, "403": 50}
- 4 cliente(s): {"200": 200, "403": 200}
- 16 cliente(s): {"200": 800, "403": 800}
- 32 cliente(s): {"200": 1600, "403": 1600}

