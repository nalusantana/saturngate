# Carga concorrente (RN01 / P11)

Gateway: `http://127.0.0.1:9000` · carga fixa de 4 prompts alternando aprovado e bloqueado.

## Throughput e latência por nível de concorrência

| clientes | requisições | throughput (req/s) | aprovado p50 | aprovado p95 | aprovado p99 | bloqueado p50 | bloqueado p95 | bloqueado p99 | recusadas (429) | recusa p95 | erros |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | 400 | 5828.4 | 0.6 ms | 0.9 ms | 1.4 ms | — | — | — | 0 | — | 0 |
| 16 | 1600 | 2647.9 | 1.2 ms | 2.2 ms | 3.1 ms | — | — | — | 0 | — | 0 |
| 32 | 3200 | 2028.2 | 1.6 ms | 3.3 ms | 4.9 ms | — | — | — | 0 | — | 0 |

O caminho bloqueado não aciona o LLM, então seus percentis medem a sobrecarga do
middleware. O caminho aprovado soma essa sobrecarga ao tempo do `mock-llm`, que não
representa um provedor real.

A recusa por admissão (429) é o comportamento esperado quando a fila do Gateway enche:
o tempo dela é a espera máxima configurada (`ADMISSION_TIMEOUT`), e é isso que impede a
latência dos demais caminhos de crescer sem teto. Sem fila limitada, a mesma carga
produz latência linearmente crescente e nenhuma recusa — ver `m5-concorrencia.md`.

## Distribuição de status

- 4 cliente(s): {"200": 400}
- 16 cliente(s): {"200": 1600}
- 32 cliente(s): {"200": 3200}

