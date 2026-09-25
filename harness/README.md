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

## Medições

| Métrica | Requisito |
|---|---|
| recall de mascaramento por tipo de dado e falso positivo sobre os negativos | RF02 |
| vazamento: valor sensível que reaparece na resposta devolvida ao cliente | RNF05 |
| falso bloqueio de prompt legítimo, por requisição e por prompt distinto | RF07 |
| latência p50/p95/p99 do caminho bloqueado (só sobrecarga) e do aprovado | RN01 |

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
contra ela mesma. Ele será carregado de corpora publicados, sem tradução e sem
alteração, para permitir comparação com os números publicados.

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

- pré-teste de dígito verificador nos corpora publicados (Brazilian-PHI e
  ai4privacy): se a maioria dos documentos não passar no DV, o recall medido
  sobre eles é próximo de zero por construção.
- carregadores somente-leitura dos corpora, um por fonte, com catálogo de
  proveniência (nome, versão, licença, DOI, hash, data de acesso).
- registrar no relatório o hash do dataset e a versão do gerador: a semente
  sozinha não basta quando o gerador muda.
- separar treino e avaliação antes de treinar o classificador no M4: parte
  desses corpora é usada para treinar modelos conhecidos de PII e de segurança.
