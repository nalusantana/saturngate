# Carga concorrente (RN01 / P11)

Gateway: `http://127.0.0.1:8080` · carga fixa de 4 prompts alternando aprovado e bloqueado.

## Throughput e latência por nível de concorrência

| clientes | requisições | throughput (req/s) | aprovado p50 | aprovado p95 | aprovado p99 | bloqueado p50 | bloqueado p95 | bloqueado p99 | recusadas (429) | recusa p95 | erros |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | 400 | 124.3 | 32.1 ms | 34.7 ms | 35.9 ms | 31.7 ms | 34.1 ms | 37.5 ms | 0 | — | 0 |
| 16 | 1600 | 124.6 | 126.6 ms | 144.4 ms | 154.7 ms | 126.0 ms | 142.8 ms | 154.0 ms | 0 | — | 0 |
| 32 | 3200 | 236.9 | 161.5 ms | 165.8 ms | 169.7 ms | 160.7 ms | 165.2 ms | 166.9 ms | 1517 | 101.2 ms | 0 |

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
- 32 cliente(s): {"200": 805, "403": 878, "429": 1517}

