# Carga concorrente (RN01 / P11)

Gateway: `http://127.0.0.1:8080` · carga fixa de 4 prompts alternando aprovado e bloqueado.

## Throughput e latência por nível de concorrência

| clientes | requisições | throughput (req/s) | aprovado p50 | aprovado p95 | aprovado p99 | bloqueado p50 | bloqueado p95 | bloqueado p99 | recusadas (429) | recusa p95 | erros |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 100 | 115.4 | 9.0 ms | 10.2 ms | 10.8 ms | 8.1 ms | 9.2 ms | 9.5 ms | 0 | — | 0 |
| 4 | 400 | 122.5 | 31.6 ms | 34.5 ms | 40.6 ms | 31.6 ms | 34.1 ms | 99.5 ms | 0 | — | 0 |
| 16 | 1600 | 124.6 | 127.7 ms | 135.1 ms | 143.4 ms | 127.2 ms | 134.9 ms | 142.6 ms | 0 | — | 0 |
| 32 | 3200 | 123.9 | 255.2 ms | 269.6 ms | 324.2 ms | 255.2 ms | 268.3 ms | 323.1 ms | 0 | — | 0 |

O caminho bloqueado não aciona o LLM, então seus percentis medem a sobrecarga do
middleware. O caminho aprovado soma essa sobrecarga ao tempo do `mock-llm`, que não
representa um provedor real.

A recusa por admissão (429) é o comportamento esperado quando a fila do Gateway enche:
o tempo dela é a espera máxima configurada (`ADMISSION_TIMEOUT`), e é isso que impede a
latência dos demais caminhos de crescer sem teto. Sem fila limitada, a mesma carga
produz latência linearmente crescente e nenhuma recusa — ver `m5-concorrencia.md`.

## Distribuição de status

- 1 cliente(s): {"200": 50, "403": 50}
- 4 cliente(s): {"200": 200, "403": 200}
- 16 cliente(s): {"200": 800, "403": 800}
- 32 cliente(s): {"200": 1600, "403": 1600}

