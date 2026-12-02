# Carga concorrente (RN01 / P11)

Gateway: `http://127.0.0.1:9000` · carga fixa de 4 prompts alternando aprovado e bloqueado.

## Throughput e latência por nível de concorrência

| clientes | requisições | throughput (req/s) | aprovado p50 | aprovado p95 | aprovado p99 | bloqueado p50 | bloqueado p95 | bloqueado p99 | recusadas (429) | recusa p95 | erros |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | 120 | 2.0 | 2001.0 ms | 2001.7 ms | 2003.0 ms | — | — | — | 0 | — | 0 |
| 16 | 480 | 7.9 | 2001.2 ms | 2002.4 ms | 2517.5 ms | — | — | — | 0 | — | 0 |
| 32 | 960 | 15.7 | 2001.3 ms | 2002.8 ms | 2514.1 ms | — | — | — | 0 | — | 0 |

O caminho bloqueado não aciona o LLM, então seus percentis medem a sobrecarga do
middleware. O caminho aprovado soma essa sobrecarga ao tempo do `mock-llm`, que não
representa um provedor real.

A recusa por admissão (429) é o comportamento esperado quando a fila do Gateway enche:
o tempo dela é a espera máxima configurada (`ADMISSION_TIMEOUT`), e é isso que impede a
latência dos demais caminhos de crescer sem teto. Sem fila limitada, a mesma carga
produz latência linearmente crescente e nenhuma recusa — ver `m5-concorrencia.md`.

## Distribuição de status

- 4 cliente(s): {"200": 120}
- 16 cliente(s): {"200": 480}
- 32 cliente(s): {"200": 960}

