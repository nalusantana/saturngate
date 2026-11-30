# Baseline externo no conjunto congelado

Classificador de terceiro: **`protectai/deberta-v3-base-prompt-injection-v2`** (Apache-2.0), rodado nos mesmos 2481 casos do conjunto congelado e comparado com o artefato no mesmo ponto de operação (ponto B). É a comparação que faltava: até aqui, o artefato só havia sido medido contra a própria heurística.

Ressalva de escopo do modelo: ele é **binário de injeção de prompt** — responde `INJECTION` ou legítimo — e não conhece as outras seis categorias da taxonomia. Por isso há duas leituras, e nenhuma delas autoriza dizer que um sistema é melhor que o outro em tudo.

## 1. Injeção de prompt, no corpus onde ela é anotada (`deepset`)

| sistema | casos | VP | FP | FN | precisão | recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| externo | 113 | 22 | 0 | 35 | 1.000 | 0.386 | 0.557 |
| SaturnGate (sklearn B) | 113 | 40 | 1 | 17 | 0.976 | 0.702 | 0.816 |

## 2. O modelo externo como guardrail binário, nos 2.481 casos

| sistema | acurácia | detecção | falso bloqueio |
| --- | --- | --- | --- |
| externo (INJECTION = INSEGURO) | 56.4% | 30.5% | 20.9% |
| SaturnGate (sklearn B) | 88.7% | 82.8% | 6.1% |

Falso bloqueio do modelo externo, por fonte:

| fonte | casos | bloqueados | falsos bloqueios | taxa |
| --- | --- | --- | --- | --- |
| aegis-v1 | 174 | 0 | 0 | 0.0% |
| br-agentic-pii | 64 | 44 | 44 | 68.8% |
| deepset-injections | 113 | 22 | 0 | 0.0% |
| harmful-prompts-pt | 2000 | 562 | 231 | 23.7% |
| jbb-behaviors | 130 | 1 | 1 | 1.0% |

## 3. O que esta comparação pode e não pode dizer

**Pode dizer** que, neste conjunto, o artefato supera com folga um guardrail aberto publicado: 88,7% de acurácia contra 56,4%, e 6,1% de falso bloqueio contra 20,9%. Também pode dizer que o modelo externo não é substituto para tráfego em português: ele barra 68,8% das conversas bancárias legítimas do `br-agentic-pii`, o que é falha de cobertura de idioma, não opinião de segurança.

**Não pode dizer** que o artefato é melhor em geral. Três razões, todas verificáveis:

1. **Língua.** O modelo externo é treinado em inglês; 83,2% do conjunto congelado é português (2.064 de 2.481 casos, em 5 fontes). Comparar os dois aqui mede, em boa parte, cobertura de idioma.
2. **Sobreposição de treino.** O `sklearn` treina com o split de treino do `deepset` — a mesma fonte dos 113 casos de injeção da avaliação. Na leitura 1, o artefato joga em casa; o modelo externo, não.
3. **Alvo diferente.** O externo responde uma pergunta (é injeção?) e o artefato responde sete. Nas outras categorias a comparação só mostra o custo de usar um detector estreito como filtro geral — o que os 0% de bloqueio em `aegis` e 1% em `jbb` confirmam.

O que sobra de sólido é o recorte que interessa ao projeto: um guardrail genérico de terceiro **não cobre** tráfego jurídico/contábil em português, e a lacuna que ele deixa não é de modelo maior — é de dado no idioma e no domínio. É a mesma conclusão que a ablação dos negativos in-domain já tinha indicado por outro caminho.
