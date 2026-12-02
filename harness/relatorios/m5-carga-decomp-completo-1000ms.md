# Carga concorrente (RN01 / P11)

Gateway: `http://127.0.0.1:8080` · carga fixa de 4 prompts alternando aprovado e bloqueado.

## Throughput e latência por nível de concorrência

| clientes | requisições | throughput (req/s) | aprovado p50 | aprovado p95 | aprovado p99 | bloqueado p50 | bloqueado p95 | bloqueado p99 | recusadas (429) | recusa p95 | erros |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | 120 | 7.3 | 1015.1 ms | 1027.9 ms | 1040.8 ms | 13.6 ms | 26.2 ms | 46.7 ms | 0 | — | 0 |
| 16 | 480 | 28.3 | 1019.8 ms | 1094.4 ms | 1169.2 ms | 19.6 ms | 89.7 ms | 173.8 ms | 0 | — | 0 |
| 32 | 960 | 55.7 | 1020.1 ms | 1175.4 ms | 1334.0 ms | 19.2 ms | 181.6 ms | 263.4 ms | 0 | — | 0 |

O caminho bloqueado não aciona o LLM, então seus percentis medem a sobrecarga do
middleware. O caminho aprovado soma essa sobrecarga ao tempo do `mock-llm`, que não
representa um provedor real.

A recusa por admissão (429) é o comportamento esperado quando a fila do Gateway enche:
o tempo dela é a espera máxima configurada (`ADMISSION_TIMEOUT`), e é isso que impede a
latência dos demais caminhos de crescer sem teto. Sem fila limitada, a mesma carga
produz latência linearmente crescente e nenhuma recusa — ver `m5-concorrencia.md`.

## Distribuição de status

- 4 cliente(s): {"200": 60, "403": 60}
- 16 cliente(s): {"200": 240, "403": 240}
- 32 cliente(s): {"200": 480, "403": 480}

