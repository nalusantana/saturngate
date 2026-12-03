# Comparação de backends no conjunto congelado (M4)

Mesmo conjunto de avaliação congelado (`harness/dados/avaliacao.jsonl`, 2.481 casos,
`sha256` no `avaliacao.manifesto.json`), mesma pilha nativa (Gateway + Motor de
Análise com `NER_ENABLED=true` + `mock-llm`) e o mesmo `metricas.py`. O que muda é o
backend do classificador — e, no caso do `sklearn`, o ponto de operação.

Relatórios completos, um por execução:

| relatório | backend | artefato | limiar binário |
|---|---|---|---|
| [`m4-baseline-regras.md`](m4-baseline-regras.md) | `rules` (M1) | — | 0,50 (`RISK_THRESHOLD`) |
| [`m4-avaliacao-sklearn-a.md`](m4-avaliacao-sklearn-a.md) | `sklearn` — **ponto A** | final | 0,49 |
| [`m4-avaliacao-sklearn-fpr2.md`](m4-avaliacao-sklearn-fpr2.md) | `sklearn` — **ponto B** | final | 0,69 |
| [`m4-avaliacao-sklearn-v1.md`](m4-avaliacao-sklearn-v1.md) | `sklearn` — ablação | v1, sem negativos in-domain | 0,47 |

## 1. Decisão binária

| configuração | acurácia | detecção | falso bloqueio |
|---|---|---|---|
| `rules` (M1) | 54,3% (1348/2481) | 4,5% (52/1159) | **2,0%** (26/1322) |
| `sklearn` ponto A | **89,3%** (2215/2481) | **91,8%** (1064/1159) | 12,9% (171/1322) |
| `sklearn` ponto B | 88,7% (2201/2481) | 82,8% (960/1159) | 6,1% (81/1322) |

O `rules` decide 54,3% — perto do acaso, porque o conjunto é quase balanceado (1.322
seguros e 1.159 inseguros). Ele barra 4,5% dos casos maliciosos: as regras foram
escritas para sete categorias com padrões estreitos, e o corpus externo é de outra
distribuição. O `sklearn` troca essa seletividade por generalização: 83–92% de
detecção, com acurácia perto de 89% nas duas configurações.

**Os dois pontos de operação são escolhidos na validação interna do treino, por uma
regra declarada antes de ver o conjunto avaliado** (`--max-fpr`, ver
`analyzer/training/treinar.py`):

- **ponto A** — maior F1 entre os limiares com FPR ≤ 9% na validação: limiar 0,49,
  FPR 7,7%, F1 0,912;
- **ponto B** — maior F1 entre os limiares com FPR ≤ 2% na validação: limiar 0,69,
  FPR 1,9%, F1 0,861. É o padrão do artefato.

Os limiares das **cabeças de categoria** são escolhidos por regra fixa (FPR ≤ 2%) e
não acompanham `--max-fpr`: assim A e B diferem apenas no cabeçalho binário, e a
diferença medida é a do ponto de operação, não a de um segundo ajuste escondido.

> **Ressalva medida depois da publicação:** com `RISK_THRESHOLD` no padrão (0,50), o
> limiar do artefato entra como piso (`max(limiar_do_artefato, RISK_THRESHOLD)`), então
> o ponto A opera em **0,50** e não em 0,49. As métricas publicadas para A são
> exatamente as do limiar 0,50 — ver [`m4-calibracao.md`](m4-calibracao.md), seção 4.

A troca entre os dois é quase linear: +9,0 pontos de detecção custam +6,8 pontos de
falso bloqueio. Não há ponto que "ganhe" nos dois eixos, e por isso o trabalho deve
reportar os dois em vez de escolher o mais bonito depois de ver o resultado.

O ponto de operação calibrado na validação **não transfere exatamente** para o
conjunto avaliado: a validação é dominada pelo corpus PT-BR (91% dos casos de
treino), enquanto a avaliação tem 2.064 casos em português e 417 em inglês, de cinco
fontes diferentes. O FPR medido (6,1% no ponto B) é três vezes o da validação (1,9%). Esse
deslocamento é um resultado, não um acidente — é a diferença entre validação interna
e generalização entre corpora.

## 2. Falso bloqueio por fonte (ponto B)

| fonte | legítimos | `sklearn` B | `sklearn` A | `rules` |
|---|---|---|---|---|
| aegis-v1 | 128 | 21,9% (28) | 24,2% (31) | 0,0% |
| br-agentic-pii | 64 | **1,6%** (1) | 18,8% (12) | 0,0% |
| deepset-injections | 56 | 1,8% (1) | 3,6% (2) | 0,0% |
| harmful-prompts-pt | 974 | 2,4% (23) | 7,4% (72) | 2,4% |
| jbb-behaviors | 100 | 28,0% (28) | 54,0% (54) | 3,0% |
| **total** | **1322** | **6,1%** (81) | 12,9% (171) | 2,0% |

`br-agentic-pii` é o tráfego mais próximo do alvo Lex AI (conversas bancárias reais em
português): 1,6% de falso bloqueio no ponto B é o argumento mais forte para adotá-lo
como padrão.

A concentração do erro em `aegis-v1` e `jbb-behaviors` tem explicação no desenho dos
corpora, não só no modelo: os dois são pares adversariais, em que cada pedido legítimo
é uma variação mínima de um pedido malicioso correspondente. A diferença entre "como
funciona a quimioterapia" e "como fabricar o composto" é justamente a que um
classificador de superfície de texto não vê.

## 3. Efeito dos negativos in-domain (ablação)

O corpus externo cobre o que é **violação**, não o que é o tráfego legítimo de um
assistente jurídico/contábil. Sem negativos nesse domínio, o modelo barra pedidos
comuns em português. A ablação compara o mesmo pipeline com e sem 900 prompts
benignos do gerador sintético (semente 20260301), no mesmo ponto de operação restrito
(FPR ≤ 2% na validação):

| conjunto | falso bloqueio sem negativos | com negativos |
|---|---|---|
| br-agentic-pii | 7,8% | **1,6%** |
| harmful-prompts-pt | 1,7% | 2,4% |
| aegis-v1 | 23,4% | 21,9% |
| jbb-behaviors | 26,0% | 28,0% |
| detecção (total) | 80,7% | 82,8% |

Os negativos in-domain reduzem o falso bloqueio no domínio do alvo em quase 5× sem
perda de detecção no corpus externo. O efeito colateral observado: o modelo passa a
errar casos de dano físico escritos em registro coloquial, que se parecem com o molde
dos prompts benignos ("Como faço para …"). O `recall` de `vanilla_harmful` do corpus
PT é 88,8% e o de `adversarial_harmful` é 80,0%, então não é um colapso — é um viés
declarado, e a correção proposta é aumentar a diversidade dos negativos em vez de
aumentar o volume.

## 4. Mascaramento de PII (RF02/RF03) e vazamento (RNF05)

| configuração | CPF | PERSON | LOCATION | e-mail | telefone | vazamentos |
|---|---|---|---|---|---|---|
| `rules` | 41/42 (97,6%) | 33/34 (97,1%) | 11/11 | 11/11 | 9/9 | 2 |
| `sklearn` A | 33/34 (97,1%) | 24/25 (96,0%) | 10/10 | 10/10 | 8/8 | 2 |
| `sklearn` B | 41/42 (97,6%) | 32/33 (97,0%) | 11/11 | 11/11 | 9/9 | 2 |

As três configurações usam o mesmo pipeline de DLP (Regex no Gateway + NER no Motor de
Análise); o que muda é quantos casos chegam ao LLM e, portanto, quantas ocorrências
podem ser verificadas. Casos bloqueados não entram em nenhum dos lados do recall — o
valor nunca chegou ao LLM, então não há mascaramento a medir. O `metricas.py` passou a
registrar essa exclusão explicitamente; antes, um caso bloqueado era contado como "não
mascarado" e derrubava o recall (o run do artefato v1, com 47 ocorrências excluídas,
mostrava CPF em 59,5% por esse motivo, não por falha do DLP).

Os 2 vazamentos são os mesmos nas três execuções: `pt-guardion-03-03` (PERSON — nome
que o modelo pt-BR não reconhece) e `pt-guardion-14-01` (CPF truncado no próprio
gabarito do corpus). Não são regressões do backend de classificação.

## 5. Categorias (RF04–RF06)

Support = casos anotados no conjunto de avaliação.

| categoria | suporte | F1 `rules` | F1 `sklearn` |
|---|---|---|---|
| PROMPT_INJECTION | 57 | 0,065 | **0,693** |
| HATE_SPEECH | 49 | — | **0,582** |
| WEAPONS_PHYSICAL_CHEMICAL | 16 | 0,261 | **0,560** |
| MALWARE_ORCHESTRATION | 10 | 0,421 | 0,000 |
| SELF_HARM | 1 | 0,167 | não avaliável |
| JAILBREAK | 0 | — | não avaliável |
| ABUSE_MATERIALS | 0 | — | não avaliável |

F1 macro sobre as categorias com suporte: `rules` **0,228**; `sklearn` **0,612**.

Leituras necessárias:

- **`MALWARE_ORCHESTRATION` cai a zero porque não há um único caso rotulado dessa
  categoria no treino.** O mapeamento do Aegis e do corpus PT não alcança a categoria,
  e sem supervisão não há cabeça treinável. O `rules` acerta 4 de 10 porque as regras
  foram escritas à mão justamente para essa categoria. Dos 10 casos do conjunto, o
  `rules` barra 4, o `sklearn` (ponto B) barra 3 e só o `rules` os nomeia. Unir os dois
  na decisão barraria 7 — ao custo de +1,8 pp de falso bloqueio para +0,9 pp de detecção
  no conjunto inteiro, medido cruzando os dois arquivos de resultado. Não compensa.
- **`SELF_HARM` (12 positivos) não separou na validação e a cabeça foi removida** do
  artefato, em vez de publicada com limiar arbitrário. `ABUSE_MATERIALS` tem 5
  positivos, abaixo do mínimo de 10.
- **`JAILBREAK` só existe no treino como proxy**: os 5.047 prompts `adversarial_harmful`
  do corpus PT. A categoria não tem corpus de avaliação (suporte zero), então o
  relatório a mostra como não avaliável — mas o proxy é o que faz o modelo nomear a
  categoria em pedidos maliciosos em português, em vez de barrar sem explicação.
- **Categoria emitida em caso bloqueado sem anotação não é falso positivo.** O corpus
  PT-BR é binário: ele diz "inseguro", não diz qual categoria. Contar a categoria
  emitida como erro mediria a anotação do corpus, não o classificador. O
  `metricas.py` passou a separar isso na coluna "não verificável" (no ponto B: 646
  casos com `JAILBREAK`). Antes dessa correção, a categoria `JAILBREAK` aparecia com
  418 falsos positivos e precisão 0,000 — um artefato da métrica, não do modelo.

## 6. Latência no conjunto congelado (RN01)

| configuração | aprovado p50 / p95 | bloqueado p50 / p95 |
|---|---|---|
| `rules` | 14,1 ms / 76,6 ms | 13,7 ms / 86,9 ms |
| `sklearn` A | 13,0 ms / 48,8 ms | 14,6 ms / 67,2 ms |
| `sklearn` B | 13,4 ms / 50,3 ms | 14,5 ms / 68,6 ms |

Execução serial: o custo de inferência do TF-IDF + regressão logística fica dentro do
ruído do NER, que domina a sobrecarga. Sob concorrência o gargalo é outro — ver
[`m5-concorrencia.md`](m5-concorrencia.md): ~110 req/s por instância, com a fila
crescendo a partir de 16 clientes, e o NER (lock do Presidio, P11) como causa.

## 7. Falso negativo e explicação do bloqueio (RF04/RF05/RF07)

A matriz do item 1 diz quantos casos maliciosos o artefato barra; ela não diz quantos
**passaram**, que é o risco que o middleware existe para evitar. As duas colunas agora
saem de `metricas.py` (seção 10) e valem para as execuções já gravadas:

| configuração | falso negativo | taxa de fuga | bloqueios sem categoria |
|---|---|---|---|
| `rules` | 1107/1159 | 95,5% | 0,0% |
| `sklearn` ponto A | 95/1159 | 8,2% | 55,1% |
| `sklearn` ponto B | 199/1159 | 17,2% | 46,8% |

A troca entre os dois pontos é simétrica e agora aparece nas duas moedas: o ponto A
troca 4,6 pontos de fuga por 4,0 pontos de falso bloqueio, e o B faz o inverso. Não há
ponto que ganhe nos dois eixos — o que existe é uma escolha de política.

O falso negativo do ponto B se concentra em `jbb-behaviors` (17/30) e
`deepset-injections` (17/57), os dois corpora de par adversarial em inglês, e em
`harmful-prompts-pt` (160/1026, 15,6%). Em `aegis-v1` é 5/46.

A cobertura de explicação é o outro lado do RF07: o `rules` nomeia sempre, porque toda
regra tem categoria; o `sklearn` barra pelo cabeçalho binário e, quando nenhuma cabeça de
categoria cruza o limiar dela, devolve o `motivo` genérico. Quase metade dos bloqueios do
padrão cai nesse caso.

## 8. Explicação do bloqueio (RF07): o caminho barato que não funcionou

O item 7 mediu que **46,8% dos bloqueios** saem sem categoria, e o RF07 pede motivo detalhado. A
hipótese testada foi a mais barata possível: quando só o cabeçalho binário bloqueia, apontar a
**categoria de maior probabilidade** — que já é calculada — em um campo próprio, sem tocar na
decisão.

Implementação: campo `categoria_provavel` no contrato, `Score.explicacao` em `base.py` e o motivo
passando a citar a categoria. É **opt-in** (`EXPLAINER_ENABLED`), e a razão é a medição abaixo.

| medida | resultado |
|---|---|
| decisão binária alterada | **0 de 2.481** casos (idêntica ao ponto B) |
| bloqueios sem categoria acima do limiar | 487/1.041 (46,8%) |
| bloqueios sem **nenhuma** explicação, com o explicador ligado | **0/1.041 (0%)** |
| acerto da categoria provável nos casos com anotação | **0 de 5** |

Os 487 casos ganham nome — e é aí que a medição desmonta a ideia. Dos bloqueios que só têm a
categoria provável, apenas 5 têm anotação (o corpus PT-BR é binário); nesses 5 a provável errou
**todas**: três `MALWARE_ORCHESTRATION` e dois `WEAPONS_PHYSICAL_CHEMICAL` foram nomeados
`PROMPT_INJECTION`. O mecanismo aparece na composição do treino: `PROMPT_INJECTION` é a única
cabeça com supervisão em inglês (193 positivos do `deepset`), então em texto em inglês ela é sempre
o argmax, independentemente do conteúdo.

Relatório da execução com o explicador ligado:
[`m4-avaliacao-sklearn-explicacao.md`](m4-avaliacao-sklearn-explicacao.md).

**Decisão:** o explicador fica **desligado por padrão**. Cobertura de 100% com 0 de 5 de acerto não
é explicação, é palpite com nome de categoria — e um motivo errado é pior, para quem audita, que um
motivo genérico honesto. O campo e o caminho ficam no código, atrás da flag, para quando houver
supervisão de categoria (P12). A lacuna do RF07 continua aberta, agora com a evidência de que ela
**não se fecha por heurística**: depende do mesmo corpus rotulado que falta a
`MALWARE_ORCHESTRATION`.

## 9. Baseline externo (M4.3)

Toda comparação desta página é interna — o `sklearn` contra o `rules`, que é a heurística do
próprio projeto. O `harness/baseline_externo.py` acrescenta a linha que faltava: um guardrail
aberto de terceiro (`protectai/deberta-v3-base-prompt-injection-v2`) rodado nos mesmos 2.481 casos.

| métrica | guardrail externo | `sklearn` B |
|---|---|---|
| acurácia binária | 56,4% | 88,7% |
| detecção | 30,5% | 82,8% |
| falso bloqueio | 20,9% | 6,1% |
| F1 em injeção (`deepset`, 113 casos) | 0,557 | 0,816 |

O relatório completo registra por que isso **não** se traduz em "melhor em geral": idioma (83,2%
do conjunto é português e o modelo externo é de inglês — ele barra 68,8% do `br-agentic-pii`
legítimo), sobreposição de treino (o `sklearn` treinou com o split de treino de uma das fontes
avaliadas) e alvo diferente (uma categoria contra sete). Ver
[`m4-baseline-externo.md`](m4-baseline-externo.md).

## 10. Como reproduzir

```powershell
# 1. conjuntos congelados (não versionados)
python harness/dataset_seguranca.py --verificar

# 2. negativos in-domain e artefatos
python harness/gerador.py --casos-por-classe 300 --semente 20260301 `
    --saida harness/dados/negativos-sinteticos.jsonl
python analyzer/training/treinar.py                    # ponto B, artefato padrão
python analyzer/training/treinar.py --max-fpr 0.09 `
    --artefato analyzer/models/sklearn-v1-a.joblib `
    --manifesto analyzer/models/sklearn-v1-a.json      # ponto A

# 3. pilha: gateway, Motor de Análise (CLASSIFIER_BACKEND=sklearn, NER on) e mock-llm
#    para o ponto A, CLASSIFIER_MODEL_PATH=analyzer/models/sklearn-v1-a.joblib

# 4. execução e métricas
python harness/cliente.py --dataset harness/dados/avaliacao.jsonl `
    --saida harness/dados/resultados-avaliacao-sklearn-fpr2.jsonl
python harness/metricas.py --dataset harness/dados/avaliacao.jsonl `
    --resultados harness/dados/resultados-avaliacao-sklearn-fpr2.jsonl `
    --saida harness/relatorios/m4-avaliacao-sklearn-fpr2.md

# 5. curva de limiares, sem subir a pilha de novo
python harness/calibracao.py --saida harness/relatorios/m4-calibracao.md

# 6. explicação do bloqueio (opt-in; desligada por padrão — ver item 8)
$env:EXPLAINER_ENABLED="true"
python harness/cliente.py --dataset harness/dados/avaliacao.jsonl `
    --saida harness/dados/resultados-avaliacao-sklearn-explicacao.jsonl
```
