# Carga concorrente (RN01 / P11)

Gateway: `http://127.0.0.1:8080` · carga fixa de 4 prompts alternando aprovado e bloqueado.

## Throughput e latência por nível de concorrência

| clientes | requisições | throughput (req/s) | aprovado p50 | aprovado p95 | aprovado p99 | bloqueado p50 | bloqueado p95 | bloqueado p99 | recusadas (429) | recusa p95 | erros |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | 400 | 90.8 | 42.2 ms | 46.4 ms | 49.8 ms | 41.2 ms | 45.6 ms | 53.6 ms | 0 | — | 0 |
| 16 | 1600 | 96.8 | 165.2 ms | 170.8 ms | 173.7 ms | 164.8 ms | 170.6 ms | 173.0 ms | 0 | — | 0 |
| 32 | 3200 | 95.8 | 331.9 ms | 341.9 ms | 417.8 ms | 331.5 ms | 341.5 ms | 426.9 ms | 0 | — | 0 |

O caminho bloqueado não aciona o LLM, então seus percentis medem a sobrecarga do
middleware. O caminho aprovado soma essa sobrecarga ao tempo do `mock-llm`, que não
representa um provedor real.

A recusa por admissão (429) é o comportamento esperado quando a fila do Gateway enche:
o tempo dela é a espera máxima configurada (`ADMISSION_TIMEOUT`), e é isso que impede a
latência dos demais caminhos de crescer sem teto. Sem fila limitada, a mesma carga
produz latência linearmente crescente e nenhuma recusa — ver `m5-concorrencia.md`.

## Distribuição de status

- 4 cliente(s): {"200": 200, "403": 200}
- 16 cliente(s): {"200": 800, "403": 800}
- 32 cliente(s): {"200": 1600, "403": 1600}

