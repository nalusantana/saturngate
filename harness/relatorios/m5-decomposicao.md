# Decomposição do custo do middleware (RN01 / Seção 5)

Duas perguntas diferentes, medidas separadamente:

- **Observação pura** — com o `mock-llm` respondendo de imediato (`MOCK_LLM_DELAY_MS=0`),
  mede-se o **custo aditivo** de cada estágio do middleware, sem latência de provedor para
  esconder nada.
- **Observação realista** — com o mock em 1000 ms e 2000 ms, mede-se a **fração do tempo fim a
  fim** que a proteção consome, que é o que o usuário percebe.

As duas são necessárias porque respondem a perguntas diferentes: a primeira diz *onde* o custo
está; a segunda diz *quanto ele pesa* para quem espera a resposta.

## 1. Desenho da medição

Carga fixa de sempre (dois prompts aprovados e dois bloqueados, alternados), a mesma em todas as
configurações e níveis. O que muda é **apenas o que existe entre o cliente e o `mock-llm`**:

| configuração | caminho |
|---|---|
| `direto` | cliente → `mock-llm` |
| `so-go` | cliente → Gateway (**Motor inalcançável**, `FAIL_MODE=open`) |
| `sem-ner` | cliente → Gateway → Motor (Regex + classificador `sklearn`) |
| `completo` | cliente → Gateway → Motor (Regex + **NER** + classificador) |

Pilha nativa (Gateway, `uvicorn` com **uma** instância, `mock-llm`), sem fila de admissão
(`ANALYZER_MAX_INFLIGHT=0`): mede-se **capacidade**, não política de recusa. Máquina: 12
processadores lógicos, Windows. Observação pura com 100 requisições por cliente; observação
realista com 30 por cliente (a vazão passa a ser limitada pelo provedor, não pelo gerador).

Relatórios brutos: `m5-carga-decomp-{direto,so-go,sem-ner,completo}.md` (puros) e
`m5-carga-decomp-{direto,sem-ner,completo}-{1000,2000}ms.md` (realistas).

## 2. Observação pura: latência (rota aprovada)

| clientes | `direto` p50 / p95 / p99 | `so-go` | `sem-ner` | `completo` |
|---|---|---|---|---|
| 4 | 0,6 / 0,9 / 1,4 ms | 1,0 / 1,8 / 2,4 ms | 12,4 / 15,3 / 18,8 ms | 38,8 / 43,3 / 46,8 ms |
| 16 | 1,2 / 2,2 / 3,1 ms | 2,9 / 9,2 / 10,7 ms | 50,1 / 61,3 / 81,2 ms | 166,4 / 185,4 / 242,8 ms |
| 32 | 1,6 / 3,3 / 4,9 ms | 5,9 / 14,4 / 18,3 ms | 100,5 / 133,0 / 171,9 ms | 324,6 / 351,5 / 411,4 ms |

## 3. Observação pura: vazão

| clientes | `direto` | `so-go` | `sem-ner` | `completo` |
|---|---|---|---|---|
| 4 | 5.828,4 req/s | 3.455,3 req/s | 321,2 req/s | 97,7 req/s |
| 16 | 2.647,9 req/s | 4.081,9 req/s | 311,0 req/s | 94,3 req/s |
| 32 | 2.028,2 req/s | 4.673,3 req/s | 304,5 req/s | 97,4 req/s |

Em 32 clientes, o filtro em Go sozinho entrega **48×** a vazão do pipeline completo.

## 4. Decomposição do custo (p50 da rota aprovada, observação pura)

Cada coluna é a diferença entre duas configurações consecutivas, no mesmo nível de concorrência:

| clientes | filtro Go (`so-go` − `direto`) | classificador (`sem-ner` − `so-go`) | NER (`completo` − `sem-ner`) | total |
|---|---|---|---|---|
| 4 | 0,4 ms (**1,0%**) | 11,4 ms (**29,8%**) | 26,4 ms (**69,1%**) | 38,2 ms |
| 16 | 1,7 ms (**1,0%**) | 47,2 ms (**28,6%**) | 116,3 ms (**70,4%**) | 165,2 ms |
| 32 | 4,3 ms (**1,3%**) | 94,6 ms (**29,3%**) | 224,1 ms (**69,4%**) | 323,0 ms |

A proporção é estável em qualquer concorrência: **~1% do custo é o filtro em Go, ~29% é o
classificador em Python e ~70% é o NER**.

## 5. Observação realista: quanto pesa no tempo fim a fim

`direto` é o tempo do provedor sozinho; `completo` é o mesmo caminho passando pela proteção.

### Provedor de 1000 ms

| clientes | `direto` p50 | `completo` p50 | sobrecarga | `completo` p95 | ∆ p95 |
|---|---|---|---|---|---|
| 4 | 1.001,5 ms | 1.015,1 ms | **13,7 ms (1,36%)** | 1.027,9 ms | +2,6% |
| 16 | 1.001,1 ms | 1.019,8 ms | **18,6 ms (1,86%)** | 1.094,4 ms | +9,2% |
| 32 | 1.001,1 ms | 1.020,1 ms | **18,9 ms (1,89%)** | 1.175,4 ms | +17,3% |

### Provedor de 2000 ms

| clientes | `direto` p50 | `completo` p50 | sobrecarga | `completo` p95 | ∆ p95 |
|---|---|---|---|---|---|
| 4 | 2.001,0 ms | 2.016,9 ms | **16,0 ms (0,80%)** | 2.023,5 ms | +1,1% |
| 16 | 2.001,2 ms | 2.018,1 ms | **16,9 ms (0,84%)** | 2.100,9 ms | +4,9% |
| 32 | 2.001,3 ms | 2.016,8 ms | **15,5 ms (0,77%)** | 2.141,4 ms | +6,9% |

### Caminho bloqueado (não aciona o provedor)

| atraso do provedor | 4 clientes | 16 clientes | 32 clientes |
|---|---|---|---|
| 1000 ms | 13,6 / 26,2 ms | 19,6 / 89,7 ms | 19,2 / 181,6 ms |
| 2000 ms | 17,1 / 33,1 ms | 16,6 / 64,2 ms | 14,4 / 137,3 ms |

(valores em p50 / p95)

## 6. Leituras necessárias

- **O custo amortiza quando o provedor leva tempo.** A sobrecarga medida na observação pura
  (38,2 ms em 4 clientes) cai para **13,7 ms** na mesma concorrência com provedor de 1 s, e para
  **0,8% do tempo fim a fim** com 2 s. A razão é mecânica: com provedor lento, cada cliente fica
  esperando o provedor e a análise de outra requisição acontece durante essa espera. A observação
  pura mostra o custo quando o provedor é instantâneo — que é o **pior caso**, não a realidade.
- **O caminho bloqueado troca 1–2 segundos por 13–20 ms.** Uma requisição que a barreira recusa
  custa ~14–19 ms em vez de esperar o provedor. Para o tráfego que ela barra, a proteção não
  adiciona latência: ela **remove** de 98% a 99% dela.
- **Sob saturação, o custo reaparece na cauda.** Com 32 clientes e provedor de 1 s, o p95 sobe
  17,3% sobre o `direto`, porque o Motor serializa e a fila aparece. Com provedor de 2 s, a mesma
  carga cai para 6,9%: quanto mais lento o provedor, mais o gargalo do Motor se dilui. É o
  argumento para a fila de admissão existir — e ela está medida em
  [`m5-admissao.md`](m5-admissao.md).
- **O custo é do NER, não do classificador nem do transporte.** ~70% e ~29% na observação pura, em
  todos os níveis. Concorda com o diagnosticado em [`m5-concorrencia.md`](m5-concorrencia.md): o
  `lock` do `AnalyzerEngine` do Presidio é o gargalo.
- **O estágio em Go não é gargalo — nem perto.** Só com Regex, dígito verificador, vault e
  auditoria, o Gateway sustenta 3.455–4.673 req/s com p50 de 1,0 a 5,9 ms. Colocar a barreira
  barata em uma linguagem de alta concorrência está medido, não apenas argumentado.
- **Desligar o NER entrega o mesmo teto que quadruplicar os processos.** Uma instância sem NER
  chega a ~305–321 req/s; quatro instâncias **com** NER entregam 301–324 req/s em
  [`m5-concorrencia.md`](m5-concorrencia.md). Só uma das duas alavancas preserva o mascaramento
  contextual — e é a que a [`m5-escala.md`](m5-escala.md) mede no caminho de produção (4,2×).
- **Estabilidade.** A configuração `completo` na observação pura foi medida três vezes em 4
  clientes: **38,8 / 40,3 / 42,2 ms** de p50, e 97,7 / 91,7 / 90,5 req/s de vazão — dispersão de
  ~8% dentro da mesma sessão, o que é a ordem de grandeza do ruído desta máquina.

## 7. Custo em tokens

O middleware **não consome tokens**: a barreira inteira é local — Regex, aritmética de dígito
verificador, TF-IDF com regressão logística e NER com spaCy/Presidio. Nenhum modelo é chamado para
decidir, e é isso que separa este artefato de soluções que consultam um segundo modelo
(*LLM-as-judge*, guardrails baseados em modelo classificador).

O efeito no consumo do provedor, no conjunto congelado de 2.481 casos, no ponto de operação B:

| parcela | casos | leitura |
|---|---|---|
| maliciosos bloqueados, nunca chegam ao provedor | 960 de 1.159 | 82,8% do tráfego malicioso não gera token |
| legítimos bloqueados por engano (também não chegam) | 81 | custo do falso bloqueio, não ganho |
| total resolvido sem acionar o provedor | **1.041 de 2.481 (42,0%)** | a barreira decide 42% do tráfego sozinha |
| maliciosos que passaram (falso negativo) | 199 | **é o risco declarado, não um ganho** |

O que a medição sustenta com números é o tempo; o consumo zero de tokens é **estrutural**
(nenhuma chamada de modelo no caminho), verificável por inspeção do código e pelo contrato do C4.

## 8. Escopo da medição

- **O atraso do provedor é sintético e sem variância.** `MOCK_LLM_DELAY_MS` introduz um atraso fixo
  (`time.sleep`) por resposta. Um provedor real tem cauda, variação entre requisições e erros
  ocasionais; nada disso está modelado, e a medição não deve ser lida como previsão de produção.
- **`so-go` é uma aproximação do filtro Go, não um modo do artefato.** Não há *bypass* do Motor: o
  que se mediu foi o Gateway com o Motor inalcançável e `FAIL_MODE=open`, caminho em que os testes
  garantem que o texto encaminhado é o mascarado por Regex, nunca o cru
  (`TestMotorIndisponivelComFailOpenLiberaSemAnalise`). Cada requisição paga uma tentativa de
  conexão recusada e grava um `security_event` de `analyzer_unavailable`, ou seja, há uma escrita
  de auditoria que um modo de filtro puro não teria. Os números de `so-go` são um **teto
  conservador** do custo do filtro em Go.
- **`so-go` não exerce o classificador**, então os dois prompts maliciosos da carga também voltam
  `200`: a coluna de bloqueio é vazia por construção.
- **Vazão absoluta ~15% abaixo da de `m5-concorrencia.md`.** A máquina é a mesma, a sessão não: nas
  medições desta página o `mock-llm`, o Gateway e o gerador de carga disputam os mesmos 12 núcleos.
  **As razões entre configurações são o resultado confiável; os valores absolutos, não.**
- **Vazão do `direto` não é monotônica** com o nível de clientes (5.828 → 2.648 → 2.028 req/s).
  Contra um `ThreadingHTTPServer` em Python, a duração curta e o GIL do próprio mock dominam.
  Serve como piso, não como teto.
- **100 requisições por cliente na observação pura e 30 nas realistas**, uma execução por
  configuração, com as portas verificadas antes de cada uma (o script recusa medir se houver
  processo órfão escutando).

## 9. Como reproduzir

Observação pura (mock imediato):

```powershell
.\scripts\decomposicao.ps1 -Configuracao direto
.\scripts\decomposicao.ps1 -Configuracao so-go
.\scripts\decomposicao.ps1 -Configuracao sem-ner
.\scripts\decomposicao.ps1 -Configuracao completo
```

Observação realista (provedor simulado) e as duas famílias em sequência:

```powershell
.\scripts\decomposicao-familias.ps1
# ou, uma configuração por vez:
.\scripts\decomposicao.ps1 -Configuracao completo -AtrasoMs 1000
```

Pré-requisitos: `gateway/bin/gateway.exe` compilado
(`cd gateway; go build -o bin\gateway.exe .\cmd\gateway`), o artefato
`analyzer/models/sklearn-v1.joblib` treinado e a `venv` do Motor com Presidio e spaCy `pt`.
Cada script sobe e encerra os próprios serviços, e recusa medir se alguma das portas
(8000, 8080, 9000) já estiver ocupada.
