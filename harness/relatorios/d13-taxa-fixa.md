# Taxa fixa: o caminho aprovado com e sem mascaramento no bloqueio (D13)

A medição de [`d13-mascara-no-bloqueio.md`](d13-mascara-no-bloqueio.md) usou o laço fechado da
`carga.py` e mostrou dois efeitos ao mesmo tempo: o bloqueio ficou muito mais barato e o caminho
aprovado **pareceu** mais lento com a flag desligada. O segundo efeito é do gerador, não do
sistema: com metade das requisições ficando baratas, os mesmos clientes giram mais rápido e geram
mais requisições aprovadas por segundo. A pergunta que faltava — *com a mesma taxa de chegada, o
tráfego que já existe ficou mais rápido?* — só uma carga aberta responde.

Esta página é essa medição. Ela fecha a lacuna declarada na seção 4 do relatório anterior.

## 1. Desenho

- **Carga aberta determinística** (`harness/taxa_fixa.py`): as requisições são agendadas em
  intervalos fixos de `1/taxa`, independentemente de as anteriores terem terminado. Os mesmos
  quatro casos da `carga.py` (dois aprovados e dois bloqueados) são ciclados, então o mix é 50/50
  em todas as taxas.
- **Taxas**: 40, 60 e 80 req/s, 30 s em cada uma (1.200, 1.800 e 2.400 requisições). As três ficam
  abaixo da saturação medida no laço fechado; o regime saturado é o da outra medição.
- **Pilha**: uma instância do Motor (`sklearn`, `NER_ENABLED=true`, spaCy `pt_core_news_md`),
  Gateway e `mock-llm` com atraso 0, sem fila de admissão.
- **Duas execuções**: `MASK_ON_BLOCK=false` (padrão, D13) e `MASK_ON_BLOCK=true` (comportamento
  anterior). O Motor é reiniciado entre as duas e o `/health` confirma `mask_on_block`, para não
  medir a versão errada.
- **Validade do gerador**: o atraso entre o horário agendado e o envio real ficou em **0,6 ms de
  p95** em todas as taxas (máximo 8,6 ms), muito abaixo do limite de 50 ms. As taxas realizadas
  foram 40,0 / 60,0 / 80,0 req/s, com zero desvios de ramo e zero erros.

Relatórios brutos: [`d13-taxa-fixa-off.md`](d13-taxa-fixa-off.md) e
[`d13-taxa-fixa-on.md`](d13-taxa-fixa-on.md).

## 2. Caminho aprovado: sem regressão, com ganho pequeno

| taxa | `MASK_ON_BLOCK=false` p50 / p95 | `MASK_ON_BLOCK=true` p50 / p95 | Δ p50 | Δ p95 |
|---|---|---|---|---|
| 40 req/s | **10,18 / 13,26 ms** | 10,95 / 14,80 ms | −7,0% | −10,4% |
| 60 req/s | **9,88 / 12,61 ms** | 11,32 / 14,79 ms | −12,7% | −14,7% |
| 80 req/s | **9,94 / 14,12 ms** | 11,25 / 18,40 ms | −11,6% | −23,3% |

O caminho aprovado **não regride** com a flag desligada: ele fica 7–13% mais rápido em p50 e
10–23% em p95, de forma consistente nas três taxas. A leitura anterior — "o aprovado fica mais
lento" — era efeito do laço fechado, que aumentava a taxa de chegada quando metade da carga ficou
barata. Com a taxa fixa, o efeito inverte: as requisições bloqueadas deixam de ocupar o `lock` do
Presidio e o aprovado espera um pouco menos.

O ganho é **modesto em valor absoluto** (~1,1–1,4 ms de p50) porque, nesta faixa, o `lock` tem
folga: mascarar uma requisição bloqueada custa uma passagem a mais na fila, que aparece como ~1 ms
de espera no aprovado. O ganho cresce com a concorrência — é o que o laço fechado mediu, e o que a
seção 3 mostra do outro lado.

## 3. Caminho bloqueado: o ganho grande, e por que ele não é o único

| taxa | `MASK_ON_BLOCK=false` p50 / p95 | `MASK_ON_BLOCK=true` p50 / p95 | Δ p50 |
|---|---|---|---|
| 40 req/s | **3,48 / 4,79 ms** | 10,04 / 12,82 ms | −65,3% |
| 60 req/s | **3,20 / 4,74 ms** | 10,23 / 12,88 ms | −68,7% |
| 80 req/s | **3,23 / 5,14 ms** | 10,19 / 14,14 ms | −68,3% |

Sem o NER, a requisição barrada custa ~3,3 ms; com ele, ~10,2 ms. O valor absoluto é menor que o
do laço fechado (41–331 ms) porque aqui há ~1 requisição em voo por vez: a diferença entre os dois
experimentos é **fila**, não custo por requisição. O que se repete nas duas medições é a direção e
a ordem de grandeza da economia no caminho bloqueado (cerca de dois terços abaixo da saturação;
até 98% quando a concorrência satura o `lock`).

## 4. Os dois experimentos, juntos

| regime | o que mede | bloqueado | aprovado | vazão |
|---|---|---|---|---|
| laço fechado (`carga.py`) | capacidade com N clientes | 41 → 5 ms em 4 clientes; 331 → 5 ms em 32 | **piora** no laço (48 vs 42 ms em 4 clientes) | +52% |
| taxa fixa (`taxa_fixa.py`) | latência com a mesma chegada | 10,2 → 3,3 ms | **melhora** 7–13% em p50 | igual à taxa ofertada |

Não há contradição: no laço fechado o gerador não tem taxa própria — ele aproveita toda a folga
que o sistema der. Quando o bloqueio fica barato, os clientes disparam mais e a carga aprovada
sobe; abaixo da saturação, a taxa de chegada é imposta e a folga aparece como latência menor. O
`+52%` de vazão do laço fechado é, portanto, **efeito de saturação** — real, mas não uma promessa
de latência para o tráfego aprovado. A promessa que a taxa fixa sustenta é mais estreita: o
aprovado não perde e ganha alguns pontos percentuais; o bloqueado perde dois terços do custo.

## 5. Limites

- **Taxas abaixo da saturação, de propósito.** Em 80 req/s o caminho aprovado do modo ligado
  ainda tem p50 de 11,25 ms, sem acúmulo de fila; o regime saturado é o da
  [`d13-mascara-no-bloqueio.md`](d13-mascara-no-bloqueio.md). As duas páginas juntas cobrem os dois
  regimes, mas nenhuma das duas é uma previsão de produção.
- **Uma sessão, uma execução por modo.** Os valores absolutos não são portáveis; a direção e a
  consistência entre as três taxas são o resultado. A dispersão declarada da máquina (~8%) é menor
  que a distância entre os modos no caminho bloqueado, mas da mesma ordem do ganho no aprovado.
- **Casos curtos.** Os quatro prompts da carga fixa são curtos; prompts longos tornam o NER mais
  caro e tendem a **aumentar** a diferença no caminho bloqueado. A conclusão vale para este mix.
- **Chegada determinística, sem rajadas.** Tráfego real tem rajada; o laço fechado é a aproximação
  do regime com fila, e a taxa fixa é a do regime com folga.

## 6. Como reproduzir

O script sobe e encerra os próprios serviços (mock, Motor e Gateway) nas duas versões:

```powershell
.\scripts\taxa-fixa.ps1 -Taxas "40,60,80" -Duracao 30
```

Com a stack já no ar em uma das versões, só a carga:

```powershell
python harness/taxa_fixa.py --taxas 40,60,80 --duracao 30 `
    --saida harness/dados/taxa-fixa.md --json harness/dados/taxa-fixa.json
```

Pré-requisitos: `gateway/bin/gateway.exe` compilado, artefato `sklearn-v1.joblib` treinado e a
`venv` do Motor com Presidio e spaCy `pt`. As portas 8000, 8080 e 9000 precisam estar livres; o
script recusa medir se estiverem ocupadas e confere `mask_on_block` no `/health` antes de cada
modo.
