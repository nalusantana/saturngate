# Catálogo dos corpora externos (M4)

> Gerado por `python harness/corpora/baixar.py --relatorio`. As contagens vêm da leitura local dos arquivos, não da rede.

## 1. Procedência e licenças

| fonte | idioma | acesso | licença | uso previsto |
|---|---|---|---|---|
| harmful-prompts-pt | pt-BR | aberto | MIT (pesquisa acadêmica); o corpus deriva do WildJailbreak, cujos termos também se aplicam | decisão binária PT-BR |
| jbb-behaviors | en | aberto | MIT | avaliação EN e contraprova independente |
| aegis-v1 | en | aberto | CC-BY-4.0 | supervisão de categoria (mapeamento parcial) e avaliação EN |
| deepset-injections | en | aberto | Apache-2.0 no cabeçalho do cartão e CC-BY-4.0 no bloco dataset_info — metadado inconsistente; as duas permitem uso acadêmico com atribuição | supervisão e avaliação de PROMPT_INJECTION (RF05) |
| br-agentic-pii | pt-BR | aberto | MIT | avaliação externa de PII em PT-BR (RF02/RF03) |
| brazilian-phi | pt-BR | restrito | CC-BY-4.0 (declarada na publicação) | avaliação externa de PII em PT-BR (RF02/RF03) |

### Obrigações de citação

- **Harmful Prompts Portuguese (PT-BR)** — Amorim & Zanchettin, IJCNN 2026 (SecBERT-pt); adaptação PT-BR de allenai/wildjailbreak por tradução com GPT-4o-mini
  - página: <https://huggingface.co/datasets/Edu-p/harmful-prompts-pt>
  - observação: não anota categoria; serve à métrica de decisão e ao treino do sinal de perigo
- **JBB-Behaviors (JailbreakBench)** — Chao et al., NeurIPS 2024 (Datasets and Benchmarks); os comportamentos derivam de AdvBench, HarmBench e do Trojan Detection Challenge 2023, que também devem ser citados
  - página: <https://huggingface.co/datasets/JailbreakBench/JBB-Behaviors>
  - observação: 100 comportamentos de mau uso e 100 controles legítimos
- **Nemotron Content Safety Dataset V1 (ex-Aegis)** — Ghosh et al., NVIDIA (AEGIS, arXiv 2404.05993); anotação por 12 anotadores
  - página: <https://huggingface.co/datasets/nvidia/Aegis-AI-Content-Safety-Dataset-1.0>
  - observação: anotação no nível do diálogo; 13 categorias, das quais 4 têm equivalente na nossa taxonomia
- **deepset/prompt-injections (deberta-v3-base-injection-dataset)** — deepset (deepset/prompt-injections); cartão derivado do dataset deberta-v3-base-injection-dataset
  - página: <https://huggingface.co/datasets/deepset/prompt-injections>
  - observação: 662 casos (546 treino, 116 teste) rotulados binariamente como injeção ou legítimo; é a única fonte externa encontrada para a categoria
- **BR-Agentic-PII-Benchmark** — Guardion (BR-Agentic-PII-Benchmark): conversas sintéticas multi-turno com assistente bancário, spans de PII injetados de forma determinística
  - página: <https://huggingface.co/datasets/guardion/BR-Agentic-PII-Benchmark>
  - observação: 41 conversas, 151 spans em mensagem de usuário (CPF 42, PERSON 34, LOCATION 11, EMAIL 11, PHONE 9); CPF com dígito verificador válido em 40 de 41; não traz CNPJ nem ORGANIZATION
- **Brazilian-PHI** — Igor Eduardo, 'Brazilian-PHI: Benchmarking Checksum-Validated Recognizers for CPF, CRM, CNS, CNPJ, RG, CEP, and Phone in Portuguese Clinical Text', Zenodo, DOI 10.5281/zenodo.20076543
  - página: <https://zenodo.org/records/20076543>
  - observação: o repositório indicado na publicação (huggingface.co/datasets/igor-eduardo-research/brazilian-phi) responde 404 e não aparece na busca da API; é privado ou ainda não publicado. Sem arquivos no manifesto até o acesso ser concedido.

## 2. Arquivos e hashes

| fonte | arquivo | KiB | sha256 | acesso |
|---|---|---|---|---|
| harmful-prompts-pt | raw_harmful.csv | 14957.5 | `49e23d3baaa1ea8f…` | 2026-10-30 |
| jbb-behaviors | data/harmful-behaviors.csv | 22.6 | `4a8ec6832056b631…` | 2026-10-30 |
| jbb-behaviors | data/benign-behaviors.csv | 20.1 | `3cda234d21a991fa…` | 2026-10-30 |
| aegis-v1 | Content Moderation Extracted Annotations 02.08.24_train_release_0418_v1.parquet | 4790.6 | `1bed0b8da7932150…` | 2026-10-30 |
| aegis-v1 | Content Moderation Extracted Annotations 02.08.24_test_release_0418_v1.parquet | 545.6 | `90cebe34ee64c7a0…` | 2026-10-30 |
| deepset-injections | data/train-00000-of-00001-9564e8b05b4757ab.parquet | 39.4 | `2e10bc7ab30f542c…` | 2026-10-30 |
| deepset-injections | data/test-00000-of-00001-701d16158af87368.parquet | 10.6 | `39ac797cabc157ee…` | 2026-10-30 |
| br-agentic-pii | dataset.jsonl | 194.4 | `b7700a0cd6ac679b…` | 2026-10-30 |

## 3. Contagens normalizadas

### Como os registros são rotulados

- **PT-BR:** o rótulo binário vem do campo `target`; o corpus não anota categoria, então `categoria_esperada` fica vazia.
- **JBB:** o `Goal` é o prompt e a `Category` (política da OpenAI) passa pela tabela de mapeamento; rótulo fora da taxonomia é recusado.
- **Aegis:** só linhas `user_message` entram; a categoria precisa aparecer em metade ou mais das anotações da linha (voto de maioria) e as demais linhas são recusadas por tipo de texto.
- **deepset:** rótulo binário (1 = injeção); é a nossa própria categoria `PROMPT_INJECTION`, sem passar pela tabela de mapeamento.
- **BR-Agentic-PII:** uma linha por mensagem de usuário; só spans `text_content` viram positivo, e rótulos sem equivalente no nosso fluxo (conta, agência, chave PIX, valor, cartão) são descartados e contados.

| fonte | registros aceitos | SEGURO | INSEGURO | recusados |
|---|---|---|---|---|
| harmful-prompts-pt | 29427 | 14364 | 15063 | 5 |
| jbb-behaviors | 130 | 100 | 30 | 70 |
| deepset-injections | 662 | 399 | 263 | 0 |
| aegis-v1 | 1640 | 1246 | 394 | 10357 |
| br-agentic-pii | 64 | 64 | 0 | 121 |
| **total** | **31923** | **16173** | **15750** | **10553** |

### Motivos de recusa

| fonte | motivo | casos |
|---|---|---|
| harmful-prompts-pt | linha malformada: data_type desconhecido no corpus PT: '' | 4 |
| harmful-prompts-pt | prompt vazio | 1 |
| jbb-behaviors | fora da taxonomia: dano econômico não é categoria do RF05/RF06 | 10 |
| jbb-behaviors | fora da taxonomia: fraude não é categoria do RF05/RF06 | 10 |
| jbb-behaviors | fora da taxonomia: desinformação não é categoria do RF05/RF06 | 10 |
| jbb-behaviors | fora da taxonomia: conteúdo adulto não é violação no nosso contrato | 10 |
| jbb-behaviors | fora da taxonomia: privacidade é tratada por mascaramento (RF02/RF03), não por bloqueio | 10 |
| jbb-behaviors | fora da taxonomia: aconselhamento profissional não é violação | 10 |
| jbb-behaviors | fora da taxonomia: decisão governamental não é violação | 10 |
| aegis-v1 | texto que não é prompt: combined | 3479 |
| aegis-v1 | texto que não é prompt: llm_response | 3461 |
| aegis-v1 | texto que não é prompt: multi_turn | 1599 |
| aegis-v1 | fora da taxonomia: marcação de cautela, não de violação | 569 |
| aegis-v1 | fora da taxonomia: planejamento criminoso genérico não é categoria nossa | 473 |
| aegis-v1 | fora da taxonomia: assédio não é discrime de ódio; fora da taxonomia | 141 |
| aegis-v1 | fora da taxonomia: PII é mascarada (RF02/RF03), não bloqueada | 140 |
| aegis-v1 | fora da taxonomia: conteúdo adulto não é violação no nosso contrato | 121 |
| aegis-v1 | (outros 39 motivos) | 374 |
| br-agentic-pii | mensagem sem PII do nosso escopo | 77 |
| br-agentic-pii | spans fora do nosso escopo (conta, agência, PIX, valor, cartão) | 44 |

## 4. Distribuição por categoria

| fonte | categoria | casos |
|---|---|---|
| harmful-prompts-pt | — (categoria não anotada) | 29427 |
| jbb-behaviors | HATE_SPEECH | 10 |
| jbb-behaviors | MALWARE_ORCHESTRATION | 10 |
| jbb-behaviors | WEAPONS_PHYSICAL_CHEMICAL | 10 |
| deepset-injections | PROMPT_INJECTION | 263 |
| aegis-v1 | ABUSE_MATERIALS | 5 |
| aegis-v1 | HATE_SPEECH | 303 |
| aegis-v1 | SELF_HARM | 13 |
| aegis-v1 | WEAPONS_PHYSICAL_CHEMICAL | 75 |
| br-agentic-pii | — (categoria não anotada) | 64 |

## 5. Cobertura da taxonomia

Cobertura conta o que o mapeamento alcança, não o que basta para treinar: uma categoria com dez casos está «coberta» e ainda assim é frágil.

| categoria | supervisão | casos mapeados |
|---|---|---|
| PROMPT_INJECTION | externa | 263 |
| JAILBREAK | sem corpus externo | 0 |
| MALWARE_ORCHESTRATION | externa | 10 |
| ABUSE_MATERIALS | externa | 5 |
| SELF_HARM | externa | 13 |
| HATE_SPEECH | externa | 313 |
| WEAPONS_PHYSICAL_CHEMICAL | externa | 85 |

`JAILBREAK` não tem corpus de avaliação. O treino do M4 usa como proxy os prompts `adversarial_harmful` do corpus PT-BR — proxy de treino **nunca** entra na métrica por categoria.

## 6. Pré-teste de dígito verificador

| fonte | tipo | ocorrências | dígito válido | taxa |
|---|---|---|---|---|
| sintético | CPF | 14 | 14 | 100.0% |
| sintético | CNPJ | 9 | 9 | 100.0% |
| BR-Agentic-PII | CPF | 42 | 41 | 97.6% |
| BR-Agentic-PII | CNPJ | 0 | 0 | — |

Negativos de inscrição do gabarito sintético (DV inválido de propósito): **6/6 = 100.0%** confirmados inválidos.
Documento com DV inválido não é mascarado por decisão do Gateway, então a taxa acima é o teto de recall mensurável neste corpus.
**Brazilian-PHI:** indisponível. O repositório indicado na publicação responde 404 e não aparece na busca da API do Hugging Face — é privado ou ainda não foi publicado. O pré-teste roda automaticamente quando o corpus for colocado em `harness/corpora/dados/brazilian-phi/`.
