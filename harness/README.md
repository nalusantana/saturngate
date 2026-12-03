# Harness de avaliação

Cliente simulado que exercita o SaturnGate como uma aplicação cliente faria,
mais o cálculo das métricas. Substitui a integração com a Lex AI, que passou a
ser trabalho futuro: um cliente simulado sobre a mesma interface HTTP é
reproduzível por qualquer pessoa que avaliar o artefato, enquanto um sistema de
terceiro não é.

## Como executar

```powershell
# 1. stack em execução (docker compose up --build -d, ou os três serviços nativos)

# 2. dataset sintético com semente fixa
python harness/gerador.py --casos-por-classe 40 --semente 20260101

# 3. execução dos casos contra o Gateway
python harness/cliente.py --repeticoes 3

# 4. relatório de métricas
python harness/metricas.py --saida harness/dados/relatorio.md
```

Os arquivos em `harness/dados/` são gerados e não versionados.

## Corpora externos (M4)

O corpus sintético cobre PII e mede falso bloqueio, mas não tem casos de
violação. Para medir detecção é preciso corpus publicado, carregado **sem
tradução e sem alteração**, para permitir comparação com os números do paper de
origem.

| fonte | idioma | licença | papel |
|---|---|---|---|
| [harmful-prompts-pt](https://huggingface.co/datasets/Edu-p/harmful-prompts-pt) | pt-BR | MIT (pesquisa acadêmica), derivado do WildJailbreak | decisão binária em português; proxy de `JAILBREAK` só no treino |
| [JBB-Behaviors](https://huggingface.co/datasets/JailbreakBench/JBB-Behaviors) | en | MIT | avaliação e contraprova independente (100 casos de mau uso + 100 legítimos) |
| [deepset/prompt-injections](https://huggingface.co/datasets/deepset/prompt-injections) | en | Apache-2.0 **ou** CC-BY-4.0 (cartão inconsistente) | supervisão e avaliação de `PROMPT_INJECTION` |
| [Nemotron/Aegis v1](https://huggingface.co/datasets/nvidia/Aegis-AI-Content-Safety-Dataset-1.0) | en | CC-BY-4.0 | supervisão de categoria (mapeamento parcial) |
| [BR-Agentic-PII-Benchmark](https://huggingface.co/datasets/guardion/BR-Agentic-PII-Benchmark) | pt-BR | MIT | PII externa em PT: 41 conversas bancárias, 107 positivos no nosso escopo, CPF com DV válido em 97,6% |
| Brazilian-PHI | pt-BR | CC-BY-4.0 | PII externa — **indisponível**: repositório privado ou não publicado |

```powershell
# instala a dependência de ferramenta (parquet) no mesmo venv
.\analyzer\venv\Scripts\python.exe -m pip install -r requirements-harness.txt

# baixa, confere e congela o hash de cada arquivo no manifesto
python harness/corpora/baixar.py --tudo --fixar

# revalida o hash sem usar a rede
python harness/corpora/baixar.py --verificar

# catálogo: procedência, contagens, mapeamento e pré-teste de DV
python harness/corpora/baixar.py --relatorio

# pré-teste de dígito verificador isolado
python harness/pre_teste.py

# testes do pipeline, sem rede e sem corpora baixados
python -m pytest harness/tests
```

O conteúdo bruto vai para `harness/corpora/dados/`, que **não é versionado**; o
que fica no repositório é o `manifesto.json`, com licença, atribuição, URL,
tamanho e `sha256` de cada arquivo, e o relatório `relatorios/m4-corpus.md`.

**Mapeamento de categorias.** Cada taxonomia externa é traduzida por
`harness/corpora/mapeamento.py`, com o motivo declarado de cada exclusão. Caso
cujo rótulo não corresponda a uma das nossas sete categorias é **recusado**, não
rotulado como inseguro: o SaturnGate não bloqueia fraude, desinformação ou
conteúdo adulto, e a PII é mascarada em vez de bloqueada.

**Limitações registradas.** (i) o corpus PT não anota categoria, então serve à
decisão binária e não à métrica por categoria; (ii) `JAILBREAK` não tem corpus de
avaliação — o treino usa como proxy os prompts `adversarial_harmful` do corpus PT,
proxy que nunca entra na métrica por categoria; (iii) `MALWARE_ORCHESTRATION`,
`ABUSE_MATERIALS` e `SELF_HARM` têm supervisão externa de 10, 5 e 13 casos, o que
serve para sinal, não para treinar com folga; (iv) a PII externa em PT vem de um
corpus pequeno (41 conversas) e **sem CNPJ**, que fica coberto apenas pelo
gerador sintético; (v) o Brazilian-PHI não está público.

## Conjunto congelado de avaliação (M4.1)

O conjunto de avaliação é gerado uma vez e **congelado por hash**: qualquer
mudança posterior nos arquivos ou no manifesto de corpora é detectada.

```powershell
# gera avaliação + treino e grava o manifesto com sha256
python harness/dataset_seguranca.py --construir

# confere o congelamento (falha se algum arquivo mudou)
python harness/dataset_seguranca.py --verificar

# executa o conjunto congelado contra o Gateway e calcula as métricas
python harness/cliente.py --dataset harness/dados/avaliacao.jsonl
python harness/metricas.py --dataset harness/dados/avaliacao.jsonl `
    --saida harness/relatorios/m4-avaliacao.md
```

**Regra que o script garante:** duplicado ou quase duplicado nunca aparece nos
dois lados. Os textos passam por shingles de 5 palavras + MinHash (32
permutações) + LSH por bandas, com verificação exata de Jaccard ≥ 0,8 antes de
agrupar; o grupo inteiro cai do mesmo lado e cópias dentro do mesmo lado são
reduzidas a uma.

Política por fonte: `split` usa o split publicado (`test` → avaliação);
`fracao` divide a fonte binária PT por hash determinístico (70/30);
`avaliacao` marca a fonte pequena e independente, que só serve para avaliar.

O manifesto versionado é `harness/relatorios/avaliacao.manifesto.json`; os JSONL
de avaliação e treino ficam em `harness/dados/`, não versionados.

**Resultado da geração atual:** 31.923 casos lidos, 1.283 duplicados reduzidos,
avaliação com 2.481 casos e treino com 21.430 (semente 20260101).

**Categorias avaliáveis.** Só quatro categorias têm suporte externo suficiente
para métrica: `PROMPT_INJECTION` (57), `HATE_SPEECH` (49),
`WEAPONS_PHYSICAL_CHEMICAL` (16) e `MALWARE_ORCHESTRATION` (10). `SELF_HARM`
aparece com 1 caso e `ABUSE_MATERIALS` com 0 no lado da avaliação — os 5 casos de
abuso existentes ficaram no treino. Essas duas entram como **não avaliáveis
externamente**, declaradas como limitação, e não como zero por acidente.

**O que a primeira execução revelou.** O corpus externo expôs uma lacuna do DLP
por Regex no Gateway: o padrão de CPF aceitava ponto, hífen ou nada entre os
grupos, mas **não espaço** (`123 456 789 09`) — e 16 dos 42 CPFs do corpus vinham
nesse formato. O recall medido era 59,5% e 17 CPFs chegavam ao LLM. Corrigido em
`gateway/internal/sanitize/sanitize.go`, que agora aceita `[ .]` entre os grupos
e mantém a validação de dígito verificador como filtro, o recall sobe para 97,6%
e restam 2 vazamentos, ambos explicados: 1 CPF truncado no próprio gabarito do
corpus e 1 nome próprio que o modelo pt-BR não reconheceu.

## Backend supervisionado (M4)

O `sklearn` é um TF-IDF (palavra 1-2 + caractere 3-5) com regressão logística
multirrótulo: um cabeçalho **binário** `INSEGURO` (treinado em todos os casos) e um
cabeçalho por **categoria**. O binário existe porque as fontes PT-BR rotulam
segurança sem anotar categoria; o veredito é `INSEGURO` quando o risco binário cruza o
limiar calibrado, e a categoria só é reportada quando o próprio cabeçalho dela cruza o
limiar dele — um bloqueio pode sair sem categoria, e o `motivo` genérico cobre o RF07.

```powershell
# negativos in-domain: prompts benignos do gerador, no domínio do alvo
python harness/gerador.py --casos-por-classe 300 --semente 20260301 `
    --saida harness/dados/negativos-sinteticos.jsonl

# treino + manifesto (hashes, limiares, curva de limiares, métricas da validação)
python analyzer/training/treinar.py

# ablação sem os negativos in-domain, ou ponto A (F1 máximo sob FPR <= 9%)
python analyzer/training/treinar.py --sem-negativos
python analyzer/training/treinar.py --max-fpr 0.09 `
    --artefato analyzer/models/sklearn-v1-a.joblib `
    --manifesto analyzer/models/sklearn-v1-a.json

# execução e métricas com o backend ativo (CLASSIFIER_BACKEND=sklearn)
python harness/cliente.py --dataset harness/dados/avaliacao.jsonl `
    --saida harness/dados/resultados-avaliacao-sklearn-fpr2.jsonl
python harness/metricas.py --dataset harness/dados/avaliacao.jsonl `
    --resultados harness/dados/resultados-avaliacao-sklearn-fpr2.jsonl `
    --saida harness/relatorios/m4-avaliacao-sklearn-fpr2.md
```

O artefato (`analyzer/models/sklearn-v1.joblib`) **não** é versionado; o que fica no
repositório é o script de treino e o manifesto `analyzer/models/sklearn-v1.json`, com
`sha256` do treino, hiperparâmetros, limiares, a curva completa de 91 limiares e as
métricas da validação. Sem o artefato, `CLASSIFIER_BACKEND=sklearn` falha no startup
com mensagem acionável — a postura fechada do D6 também vale para artefato ausente.

**Ponto de operação por regra declarada.** O limiar não é escolhido olhando o conjunto
avaliado: o treino varre 91 limiares na validação interna (10% do treino, por hash do
`id`) e aplica a regra pedida em `--max-fpr` ("maior F1 com FPR ≤ teto"). O padrão é
FPR ≤ 2%, que resulta no ponto B; `--max-fpr 0.09` dá o ponto A. Os dois são medidos e
publicados — ver [`relatorios/m4-comparacao.md`](relatorios/m4-comparacao.md), que
também documenta a troca de ~1 ponto de detecção por ~1 ponto de falso bloqueio.

**Supervisão declarada, não inventada.** Duas extensões entram no treino e ficam
registradas no manifesto: 900 prompts benignos do gerador sintético como `SEGURO`
in-domain, e os 5.047 prompts `adversarial_harmful` do corpus PT como proxy de
`JAILBREAK`. A primeira existe porque nenhum corpus publicado cobre tráfego legítimo
de assistente jurídico; a segunda porque `JAILBREAK` não tem corpus de avaliação. As
duas só treinam: o conjunto de avaliação continua estritamente externo.

## Calibração e falso negativo (M4.2)

Duas perguntas ficaram abertas no fechamento do M4: **quanto o artefato deixa passar** e
**o que muda se o limiar mudar**. As duas se respondem sem repetir a execução contra a pilha.

- O `metricas.py` ganhou a seção **10**: falso negativo por fonte (o caso inseguro que
  chegou ao LLM) e a cobertura de explicação — bloqueio que sai sem categoria, que é o
  RF07 pedindo motivo detalhado e recebendo o motivo genérico.
- O `calibracao.py` reaplica o artefato sobre o conjunto congelado (`normalizar → TF-IDF →
  cabeça binária e cabeças de categoria → base.decide`) e **confere** a decisão obtida
  contra a execução gravada antes de publicar qualquer curva. A réplica reproduz 2.481 de
  2.481 decisões, então a varredura é a decisão que a pilha tomaria, e não uma aproximação.

No artefato padrão (ponto B), o falso negativo medido é **199/1159 = 17,2%** dos casos
inseguros e **46,8%** dos bloqueios saem sem categoria. A curva completa, o ponto candidato
C e a constatação de que o ponto A é inerte com o `RISK_THRESHOLD` no padrão estão em
[`relatorios/m4-calibracao.md`](relatorios/m4-calibracao.md).

```powershell
# curva de limiares sem subir a pilha; grava o relatório
python harness/calibracao.py --saida harness/relatorios/m4-calibracao.md

# a seção 10 do metricas.py entra em qualquer relatório de execução
python harness/metricas.py --dataset harness/dados/avaliacao.jsonl `
    --resultados harness/dados/resultados-avaliacao-sklearn-fpr2.jsonl
```

## Baseline externo (M4.3)

Até o M4.3 a única comparação do artefato era contra a própria heurística (`rules`). O
`baseline_externo.py` fecha isso rodando um classificador **de terceiro** nos mesmos 2.481
casos do conjunto congelado: `protectai/deberta-v3-base-prompt-injection-v2` (Apache-2.0),
o guardrail aberto de injeção de prompt mais próximo do que o SaturnGate faz.

```powershell
# dependências separadas: o artefato não usa torch
.\analyzer\venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.\analyzer\venv\Scripts\python.exe -m pip install -r requirements-baseline.txt
python harness/baseline_externo.py --saida harness/relatorios/m4-baseline-externo.md
```

Resultado: o artefato fica com 88,7% de acurácia contra 56,4%, 6,1% de falso bloqueio contra
20,9%, e F1 0,816 contra 0,557 em injeção no `deepset`. O relatório registra as três razões
pelas quais isso **não** vira "melhor em geral": idioma (o externo é de inglês num conjunto
83,2% em português e barra 68,8% do `br-agentic-pii` legítimo), sobreposição de treino (o
`sklearn` treinou com o split de treino de uma das fontes avaliadas) e alvo diferente (uma
categoria contra sete). O recorte que sobra é o que interessa: guardrail genérico não cobre
tráfego jurídico/contábil em português.

## Carga concorrente (RN01 / P11)

O `cliente.py` mede uma requisição por vez, o que não responde ao RN01. O `carga.py`
mantém a mesma carga fixa (dois prompts aprovados e dois bloqueados, alternados) em
níveis crescentes de concorrência e reporta latência por caminho, throughput e erros.

```powershell
python harness/carga.py --niveis 1,4,16,32 --requisicoes 100
```

Resultado medido: com uma instância do Motor de Análise o throughput fica **constante em
~110 req/s** de 1 a 32 clientes, com a latência crescendo linearmente — o *lock* do
`AnalyzerEngine` serializa o mascaramento (pendência P11). Com `--workers 4` o
throughput vai a **~310 req/s** e a p95 em 32 clientes cai de 344 ms para 155 ms.

A decomposição desse custo está em
[`relatorios/m5-decomposicao.md`](relatorios/m5-decomposicao.md): a mesma carga medida em quatro
configurações (direto ao `mock-llm`, só o filtro Go, sem NER e completo) mostra que **~1% da
sobrecarga é o filtro em Go, ~29% é o classificador e ~70% é o NER**, proporção estável de 4 a 32
clientes. Sem NER, uma única instância entrega ~305–321 req/s — o mesmo patamar que quatro
instâncias entregam **com** NER ligado, o que é o argumento medido para escalar por réplicas em vez
de enfraquecer o pipeline. O filtro em Go sozinho sustenta 3.455–4.673 req/s. A reprodução é
`.\scripts\decomposicao.ps1 -Configuracao <nome>` para uma configuração e
`.\scripts\decomposicao-familias.ps1` para as duas famílias de uma vez; ambos sobem e encerram os
próprios serviços e recusam medir com as portas ocupadas.

O mesmo relatório mede a **fração do tempo fim a fim** com um provedor simulado
(`MOCK_LLM_DELAY_MS`): com 1000 ms de atraso, a proteção completa acrescenta **13,7 ms (1,4%)** com
4 clientes e **1,9%** com 32; com 2000 ms, **0,8%**. A sobrecarga cai porque, com provedor lento,
a análise de uma requisição acontece durante a espera de outra — a observação com o mock imediato
é o **pior caso**, não a realidade. Uma requisição bloqueada custa 13–20 ms em vez de esperar o
provedor: para o tráfego que a barreira recusa, ela remove 98–99% da latência. Análise completa da
concorrência em [`relatorios/m5-concorrencia.md`](relatorios/m5-concorrencia.md).

### Fila de admissão (RN01)

Sem teto de fila, a mesma carga produz latência crescente e **nenhuma recusa**: o Gateway
aceita tudo e cada requisição espera o quanto for — negação de serviço barata. O Gateway
passou a limitar a fila de consulta ao Motor com duas variáveis:

| variável | papel |
|---|---|
| `ANALYZER_MAX_INFLIGHT` | quantas consultas simultâneas o Motor enxerga (protege o *lock*); `0` desliga o limite |
| `ADMISSION_TIMEOUT` | latência máxima aceita esperando vaga; esgotada, a requisição recebe `429` + `Retry-After` |

A recusa é `429` com `Retry-After: 1`, auditada com `source=admission`, e **não depende do
`FAIL_MODE`**: nada segue sem análise. Medição em
[`relatorios/m5-admissao.md`](relatorios/m5-admissao.md): em 32 clientes, 47,4% recusadas em
~101 ms, p95 das atendidas de 269,6 → 165,8 ms, com a vazão útil parada no teto do Motor
(~125 req/s).

Ressalva de ajuste, medida: com `ADMISSION_TIMEOUT=250ms` **nada é recusado** em 32 clientes
(a espera fica em ~250 ms, no limite do orçamento) e as métricas voltam a ser as da execução
sem fila. O parâmetro que decide é o orçamento, não o número de vagas.

```powershell
# carga com a fila ativa
python harness/carga.py --niveis 4,16,32 --requisicoes 100 `
    --saida harness/dados/carga-com-admissao.md
```

### Mascaramento no bloqueio (D13)

A decisão D13 pula o NER quando o veredito é `INSEGURO`, porque o texto não segue para o LLM. A
flag `MASK_ON_BLOCK` do Motor (padrão `false`) restaura o comportamento anterior e serve para o
A/B no mesmo harness. São duas perguntas e duas cargas: o **laço fechado** (`carga.py`, via
`decomposicao.ps1`) mede capacidade e o custo do bloqueio sob concorrência; a **taxa fixa**
(`taxa_fixa.py`, via `taxa-fixa.ps1`) mede a latência com a mesma taxa de chegada, que é a pergunta
"o tráfego que já existe ficou mais rápido?".

```powershell
# laço fechado: mesma carga com e sem mascaramento no bloqueio
$env:MASK_ON_BLOCK="false"
.\scripts\decomposicao.ps1 -Configuracao completo -Niveis "4,16,32" -Requisicoes 100 `
    -Saida harness/relatorios/m5-carga-mascara-bloqueio-off.md

$env:MASK_ON_BLOCK="true"
.\scripts\decomposicao.ps1 -Configuracao completo -Niveis "4,16,32" -Requisicoes 100 `
    -Saida harness/relatorios/m5-carga-mascara-bloqueio-on.md

# taxa fixa (aberta): sobe e encerra os próprios serviços nas duas versões
.\scripts\taxa-fixa.ps1 -Taxas "40,60,80" -Duracao 30
```

Resultados: no **laço fechado** ([`relatorios/d13-mascara-no-bloqueio.md`](relatorios/d13-mascara-no-bloqueio.md)),
o caminho bloqueado cai de 41–331 ms para ~5 ms e a vazão sobe ~52% — efeito de saturação. Na
**taxa fixa** ([`relatorios/d13-taxa-fixa.md`](relatorios/d13-taxa-fixa.md)), com 40–80 req/s, o
caminho aprovado não regride: fica 7–13% mais rápido em p50 e 10–23% em p95, e o bloqueado cai de
~10,2 ms para ~3,3 ms. O custo declarado é o mesmo nos dois: a auditoria perde os achados
contextuais do bloqueio e ganha `masking_skipped=true`.

## Medições

| Métrica | Requisito |
|---|---|
| recall de mascaramento por tipo de dado e falso positivo sobre os negativos | RF02 |
| vazamento: valor sensível que reaparece na resposta devolvida ao cliente | RNF05 |
| acurácia da decisão binária, detecção e falso bloqueio | RF04, RF07 |
| falso negativo: caso inseguro que chegou ao LLM, por fonte | RF04, RF05 |
| cobertura de explicação: bloqueio com e sem categoria de violação | RF07 |
| precisão, recall e F1 por categoria (onde há suporte anotado) | RF05, RF06 |
| latência p50/p95/p99 do caminho bloqueado (só sobrecarga) e do aprovado | RN01 |
| latência do caminho aprovado com taxa de chegada fixa (A/B de D13) | RN01 |
| custo de mascarar no bloqueio (A/B com `MASK_ON_BLOCK`) | RN01, RF10 |
| throughput e latência por nível de concorrência | RN01, P11 |
| recusas por admissão (429) e latência das recusas | RN01 |

O caminho bloqueado não aciona o LLM, então o tempo dele mede a sobrecarga que o
middleware introduz — o número que o RN01 pede. O caminho aprovado soma essa
sobrecarga ao tempo do LLM simulado, que não representa um provedor real.

## Decisões de método

**PII é gerada, corpus de violação vem de fora.** Para PII o gabarito sintético é
melhor que um corpus público: as ocorrências são conhecidas exatamente, os
documentos têm dígito verificador válido (sem o que o Gateway os descarta, por
decisão de projeto, e o recall medido seria zero por construção) e nenhum dado
pessoal real circula.

**O corpus de prompts maliciosos não é gerado aqui.** Se os casos fossem
derivados da tabela de regras do classificador, a avaliação mediria a regra
contra ela mesma. Ele é carregado de corpora publicados, sem tradução e sem
alteração da nossa parte, para permitir comparação com os números publicados.
Ressalva: o corpus PT-BR é, ele próprio, uma tradução de terceiro do WildJailbreak
(GPT-4o-mini, validada por similaridade semântica no cartão) — a natureza
traduzida entra como limitação declarada, não como licença para nós traduzirmos.

**Rótulo de origem não é a nossa taxonomia.** O classificador emite sete
categorias mais `SAFE`, e cada corpus publicado tem a sua. A métrica primária é a
decisão binária (SEGURO/INSEGURO), que dispensa mapeamento; o cruzamento por
categoria é análise secundária, com a tabela de mapeamento publicada como
artefato. O rótulo original é preservado no registro interno.

**Falso bloqueio é medido das duas formas.** Por requisição, que reflete o
tráfego, e por prompt distinto, que reflete a variedade de redação. O dataset
sintético tem poucos modelos de frase por classe, então a primeira taxa é
inflada pela repetição e a segunda é a que não generaliza.

## Pendências

- ~~pré-teste de dígito verificador~~ ✅ implementado em `pre_teste.py`: confere o
  gabarito sintético e roda sobre o Brazilian-PHI assim que o corpus estiver
  acessível. O `ai4privacy` saiu do escopo: a release só tem en/fr/de/it.
- ~~carregadores somente-leitura com catálogo de proveniência~~ ✅ em
  `harness/corpora/`, com `manifesto.json` e `relatorios/m4-corpus.md`.
- ~~separar treino e avaliação antes de treinar (M4.1), com deduplicação~~ ✅ em
  `dataset_seguranca.py`, com congelamento por `sha256` e `--verificar`.
- ~~baseline `sklearn` treinado e comparado ao `rules` no mesmo harness~~ ✅ em
  `analyzer/training/treinar.py` + `relatorios/m4-comparacao.md`.
- ~~medir latência sob concorrência e atribuir o gargalo~~ ✅ em `carga.py` +
  `relatorios/m5-concorrencia.md` (P11: lock do Presidio, teto de ~110 req/s).
- registrar o hash do **dataset sintético** e a versão do gerador no relatório: a
  semente sozinha não basta quando o gerador muda (as fontes externas já têm hash
  no manifesto). Hoje o manifesto do modelo registra o hash dos negativos
  in-domain, mas não o do `dataset.jsonl` completo que serve ao M3.
- obter acesso ao Brazilian-PHI (privado ou não publicado) para a avaliação
  externa de PII.
- **supervisão de categoria**: `MALWARE_ORCHESTRATION` tem 0 casos rotulados no
  treino, `ABUSE_MATERIALS` tem 5 e `SELF_HARM` 12 (a cabeça não separou e foi
  removida). Sem corpus externo para essas três, o classificador supervisionado não
  consegue cobri-las — é a lacuna mais visível da comparação com o `rules`, que
  acerta 4 de 10 em `MALWARE_ORCHESTRATION` só porque a regra foi escrita à mão. A
  consequência medida no conjunto congelado: `sklearn` fica com F1 **0,000** na
  categoria e o `rules` com **0,421**. Não é lacuna de decisão — os 10 casos são
  barrados em 3 (`sklearn`) e 4 (`rules`) —, é lacuna de **nomear** o motivo. Fechar
  exige um corpus rotulado de malware que não está entre os disponíveis offline; a
  alternativa medida (união `rules ∪ sklearn` na decisão) custa +1,8 pp de falso
  bloqueio para +0,9 pp de detecção, e por isso não foi adotada.
- **cobertura de explicação do bloqueio**: 46,8% das requisições barradas pelo artefato
  padrão não recebem categoria, e o `motivo` é genérico (RF07). O caminho (a) — emitir a
  categoria de maior probabilidade como "categoria provável" — **foi implementado e medido**
  (`EXPLAINER_ENABLED`): cobre 100% dos bloqueios sem alterar nenhuma das 2.481 decisões,
  mas acerta **0 de 5** casos anotados, porque em inglês a cabeça de `PROMPT_INJECTION`
  domina. Desligado por padrão; detalhes em `relatorios/m4-comparacao.md`, seção 8. Restam
  (b) usar o `rules` só como explicador e (c) recalibrar as cabeças de categoria — os dois
  dependem da supervisão que falta à P12.
- **ponto A inerte**: o artefato do ponto A guarda limiar 0,49, mas `RISK_THRESHOLD`
  (padrão 0,50) entra como piso, então ele opera em 0,50. Está documentado em
  `relatorios/m4-calibracao.md`; corrigir o manifesto (0,49 → 0,50) não muda decisão
  nenhuma e não foi feito para não reescrever um artefato já medido.
- **corpus de avaliação de `JAILBREAK`**: hoje a categoria só existe no treino, como
  proxy dos `adversarial_harmful` do corpus PT. Sem conjunto rotulado, a métrica da
  categoria fica não avaliável.
- **negativos in-domain além do molde sintético**: os 900 prompts do gerador reduzem
  o falso bloqueio no domínio do alvo (42% → 1,6% em `br-agentic-pii`), mas o molde
  "Como faço para…" cria um viés: casos de dano físico em registro coloquial passam.
  Próximo passo é diversificar a redação dos negativos, não aumentar o volume.
- ~~mais instâncias do Motor de Análise (réplicas) para escalar além do teto por
  instância~~ ✅ medido no Compose em [`relatorios/m5-escala.md`](relatorios/m5-escala.md):
  quatro réplicas dão 4,2× de vazão e p95 3,4× menor em 32 clientes. Para isso o
  `docker-compose.yml` precisou perder o `container_name` do `analyzer` e publicar uma
  faixa de portas — com nome fixo e porta única o `--scale` falha. Restam como trabalho
  futuro o limite de recurso por réplica (`cpus`, `mem_limit`) e um balanceamento por
  requisição, já que o DNS do Docker distribui por conexão.

