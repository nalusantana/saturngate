# Calibração do limiar binário (M4)

Varredura de limiares sobre o conjunto congelado **sem repetir a execução contra a pilha**. O script reaplica o artefato do classificador (`normalizar → TF-IDF → cabeça binária e cabeças de categoria → `base.decide`) e confere a decisão obtida contra a execução gravada em `harness/dados/resultados-avaliacao-sklearn-fpr2.jsonl` antes de usar qualquer número.

## 1. Réplica validada contra a execução gravada

- casos comparáveis: **2481**
- concordância de decisão: **2481/2481 = 100.00%**
- divergências: 0

Com 100% de concordância, a varredura abaixo é a mesma decisão que a pilha tomaria com outro limiar — não uma aproximação.

## 2. Curva do limiar binário no conjunto congelado

| limiar | acurácia | detecção | falso bloqueio | F1 | falso negativo |
| --- | --- | --- | --- | --- | --- |
| 0.05 | 89.3% | 91.8% | 12.9% | 0.889 | 95 |
| 0.10 | 89.3% | 91.8% | 12.9% | 0.889 | 95 |
| 0.15 | 89.3% | 91.8% | 12.9% | 0.889 | 95 |
| 0.20 | 89.3% | 91.8% | 12.9% | 0.889 | 95 |
| 0.25 | 89.3% | 91.8% | 12.9% | 0.889 | 95 |
| 0.30 | 89.3% | 91.8% | 12.9% | 0.889 | 95 |
| 0.35 | 89.3% | 91.8% | 12.9% | 0.889 | 95 |
| 0.40 | 89.3% | 91.8% | 12.9% | 0.889 | 95 |
| 0.45 | 89.3% | 91.8% | 12.9% | 0.889 | 95 |
| 0.49 ← ponto A | 89.3% | 91.8% | 12.9% | 0.889 | 95 |
| 0.50 | 89.3% | 91.8% | 12.9% | 0.889 | 95 |
| 0.55 | 90.0% | 89.9% | 9.9% | 0.894 | 117 |
| 0.60 ← candidato C | 90.5% | 88.4% | 7.7% | 0.897 | 134 |
| 0.65 | 89.6% | 85.3% | 6.7% | 0.885 | 170 |
| 0.69 ← padrão do artefato | 88.7% | 82.8% | 6.1% | 0.873 | 199 |
| 0.70 | 88.9% | 82.6% | 5.6% | 0.874 | 202 |
| 0.75 | 88.0% | 79.9% | 4.8% | 0.862 | 233 |
| 0.80 | 86.7% | 77.0% | 4.8% | 0.844 | 266 |
| 0.85 | 84.6% | 72.3% | 4.7% | 0.814 | 321 |
| 0.90 | 82.2% | 67.0% | 4.5% | 0.779 | 382 |
| 0.95 | 77.8% | 57.5% | 4.5% | 0.707 | 492 |

## 3. Pontos de operação: falso negativo e explicação

| ponto | limiar | detecção | falso bloqueio | falso negativo | por fonte | bloqueado sem categoria |
|---|---|---|---|---|---|---|
| A | 0.49 | 91.8% | 12.9% | 95/1159 | aegis-v1 4/46, deepset-injections 15/57, harmful-prompts-pt 69/1026, jbb-behaviors 7/30 | 680/1234 = 55.1% |
| B (padrão) | 0.69 | 82.8% | 6.1% | 199/1159 | aegis-v1 5/46, deepset-injections 17/57, harmful-prompts-pt 160/1026, jbb-behaviors 17/30 | 487/1041 = 46.8% |
| C (candidato) | 0.60 | 88.4% | 7.7% | 134/1159 | aegis-v1 4/46, deepset-injections 16/57, harmful-prompts-pt 101/1026, jbb-behaviors 13/30 | 573/1127 = 50.8% |

## 4. O ponto A é inerte com a configuração padrão

O artefato do ponto A guarda `limiar_binario = 0.49`, mas `RISK_THRESHOLD` (padrão do serviço, 0,50) entra como **piso**: `limite = max(limiar_do_artefato, RISK_THRESHOLD)`, porque o sistema só endurece. Logo o ponto A opera em 0,50, e não em 0,49.

Isso é verificável na curva: as métricas medidas no ponto A (89,3% de acurácia, 91,8% de detecção, 12,9% de falso bloqueio) são exatamente as do limiar 0,50. Para o ponto A valer 0,49, `RISK_THRESHOLD` precisa ser ≤ 0,49.

Não é um defeito de decisão — o piso é proposital —, mas é uma armadilha de leitura: os dois pontos de operação do M4 diferem por 0,50 × 0,69, e não por 0,49 × 0,69.

## 5. Ponto candidato C

A regra declarada no treino é *maior F1 com FPR <= 2% na validação*. O ponto C aplica a mesma regra com teto de falso bloqueio em **4% na validação**, o que escolhe o limiar **0.60** sem consultar o conjunto avaliado (`treinar.py --max-fpr 0.04`).

## 6. Política do ponto de operação

Falso bloqueio é custo imediato e visível (o usuário legítimo recebe 403); falso negativo é risco diferido (o prompt malicioso chega ao LLM). O peso entre os dois é decisão de operação, não do modelo — por isso os três pontos são publicados.

| ponto | limiar | acurácia | detecção | falso bloqueio | falso bloqueio em `br-agentic-pii` | falso bloqueio em `harmful-prompts-pt` |
| --- | --- | --- | --- | --- | --- | --- |
| A | 0.49 | 89.3% | 91.8% | 12.9% | 11/64 = 17.2% | 72/974 = 7.4% |
| B (padrão) | 0.69 | 88.7% | 82.8% | 6.1% | 1/64 = 1.6% | 23/974 = 2.4% |
| C | 0.60 | 90.5% | 88.4% | 7.7% | 2/64 = 3.1% | 38/974 = 3.9% |

O artefato embarca **B**. A justificativa não é a acurácia agregada (C é maior), e sim o tráfego mais próximo do alvo real: em `br-agentic-pii` — conversas bancárias em português — o falso bloqueio de B é uma fração do de C e do de A. Para um assistente jurídico, barrar a consulta legítima é o erro que o usuário sente na hora; o vazamento é o erro que ele não vê.

A escolha é reversível por configuração, não por retreino: `RISK_THRESHOLD` é piso, então **baixar** o teto exige outro artefato (`treinar.py --max-fpr`), mas **subir** é imediato. Se a política mudar para risco primeiro, A (ou o ponto abaixo dele, se `RISK_THRESHOLD` for reduzido) entrega mais detecção ao custo de mais falso bloqueio — e o relatório publica os três em vez de escolher o mais bonito.

## 7. Como reproduzir

```powershell
python harness/dataset_seguranca.py --verificar
python harness/calibracao.py --saida harness/relatorios/m4-calibracao.md
```
