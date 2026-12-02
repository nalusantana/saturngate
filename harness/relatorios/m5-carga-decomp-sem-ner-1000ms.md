# Carga concorrente (RN01 / P11)

Gateway: `http://127.0.0.1:8080` · carga fixa de 4 prompts alternando aprovado e bloqueado.

## Throughput e latência por nível de concorrência

| clientes | requisições | throughput (req/s) | aprovado p50 | aprovado p95 | aprovado p99 | bloqueado p50 | bloqueado p95 | bloqueado p99 | recusadas (429) | recusa p95 | erros |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | 120 | 7.4 | 1007.0 ms | 1009.6 ms | 1021.5 ms | 5.9 ms | 9.4 ms | 16.9 ms | 0 | — | 0 |
| 16 | 480 | 29.3 | 1007.7 ms | 1031.5 ms | 1076.2 ms | 6.7 ms | 26.9 ms | 66.6 ms | 0 | — | 0 |
| 32 | 960 | 58.1 | 1010.2 ms | 1042.0 ms | 1122.0 ms | 10.1 ms | 46.1 ms | 140.5 ms | 0 | — | 0 |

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

