# Escala por réplicas no Compose (RN01 / P11)

Medição feita com `harness/carga.py`, a mesma carga fixa de sempre (dois prompts aprovados e dois
bloqueados, alternados), contra a pilha do **Docker Compose** — o caminho de produção declarado no
projeto. Máquina: 12 processadores lógicos, Windows, Docker Desktop 29.2.1 (engine Linux).

Até aqui o escalonamento só tinha sido inferido: a medição nativa de `--workers 4`
([`m5-concorrencia.md`](m5-concorrencia.md)) mostrava o mesmo efeito de processo, mas
`docker compose up --scale analyzer=N` **nunca havia sido executado**. Esta página fecha essa
lacuna — e registra o defeito de configuração que impedia o comando de funcionar.

## 1. Pré-requisito: o Compose não era escalável

O serviço `analyzer` declarava `container_name: saturngate_analyzer` e publicava uma porta única
(`${ANALYZER_PORT:-8000}:8000`). Com nome fixo e porta única, a segunda réplica falha: conflito de
nome e de porta no host. O README e o `harness/README.md` apresentavam `--scale analyzer=N` como o
caminho de produção, mas o arquivo não o permitia.

Correção aplicada em `docker-compose.yml`:

- `container_name` removido do `analyzer` (o nome passa a ser `<projeto>-analyzer-<n>`);
- porta publicada como **faixa** (`${ANALYZER_PORT_RANGE:-8000-8003}`), porque o Compose reserva
  uma porta da faixa por réplica. Com uma réplica, apenas a primeira é usada.

O Gateway continua falando com o Motor por `http://analyzer:8000` na rede interna, resolvida pelo
DNS do Docker — é o que distribui as requisições entre as réplicas.

## 2. Escala: uma réplica × quatro réplicas

| clientes | vazão 1 réplica | vazão 4 réplicas | ganho | p95 1 réplica | p95 4 réplicas | redução |
|---|---|---|---|---|---|---|
| 4 | 67,8 req/s | 123,1 req/s | 1,8× | 113,0 ms | 68,9 ms | 1,6× |
| 16 | 95,7 req/s | 207,8 req/s | 2,2× | 246,4 ms | 165,5 ms | 1,5× |
| 32 | **59,4 req/s** | **248,4 req/s** | **4,2×** | **812,5 ms** | **237,0 ms** | **3,4×** |

Relatórios brutos: [`m5-carga-compose-1replica.md`](m5-carga-compose-1replica.md) e
[`m5-carga-compose-4replicas.md`](m5-carga-compose-4replicas.md).

Leituras necessárias:

- **O ganho cresce com a concorrência.** Com 4 clientes as quatro réplicas ainda estão ociosas e o
  gargalo é o próprio cliente; com 32, a réplica única já estava saturada e a fila aparece no
  número (vazão *caindo* para 59,4 req/s e p95 em 812 ms). É a mesma assinatura do `lock` descrita
  em [`m5-concorrencia.md`](m5-concorrencia.md), agora medida no Compose.
- **A vazão de uma réplica não é monotônica** (67,8 → 95,7 → **59,4**). Não é ruído de medição: sob
  saturação, o tempo do cliente e o acúmulo de fila passam a dominar, e a vazão agregada degrada.
  O número que descreve o sintoma é a p95, não a vazão.
- **Contêiner é mais lento que o processo nativo** (~60–96 req/s contra ~125 req/s por instância),
  o que é esperado no Docker Desktop para Windows. As duas medições concordam no que importa: o
  crescimento por réplica é aproximadamente linear até o limite do host.

## 3. Fila de admissão no caminho contêiner

A mesma pilha, agora com a fila de admissão da sessão anterior ativa no Gateway
(`ANALYZER_MAX_INFLIGHT=8`, `ADMISSION_TIMEOUT=50ms`), em 32 clientes com 50 requisições por
cliente:

| configuração | requisições | vazão bruta | p95 atendida (aprovado) | recusadas (429) | p95 da recusa |
|---|---|---|---|---|---|
| 4 réplicas, sem fila | 3.200 | 248,4 req/s | 237,0 ms | 0 | — |
| 4 réplicas, fila 8 / 50 ms | 1.600 | 373,6 req/s | **153,5 ms** | 494 (30,9%) | **54,1 ms** |

O comportamento é o mesmo medido fora de contêiner: o excedente é recusado dentro do orçamento
(54,1 ms para 50 ms configurados), a latência das atendidas cai, e a vazão bruta sobe apenas porque
a recusa é barata. Relatório bruto em
[`m5-carga-compose-admissao.md`](m5-carga-compose-admissao.md).

## 4. Escopo da medição

- **Distribuição entre réplicas não medida por contêiner.** O balanceamento é o DNS *round-robin*
  do Docker, que distribui **por conexão**, não por requisição: uma conexão persistente do Gateway
  fica presa a uma réplica. Sob concorrência o `http.Transport` abre várias conexões e a carga se
  espalha, mas a partilha não é uniforme nem instrumentada. Um *load balancer* real (ou
  `MaxIdleConnsPerHost` maior, ou HTTP/2) distribuiria melhor — não foi tratado.
- **Sem limite de recurso por contêiner** (`cpus`, `mem_limit`): as réplicas competem pelos 12
  núcleos do host. Em produção a cota por réplica muda os números.
- **Uma máquina.** As réplicas estão no mesmo host, então o ganho de 4,2× é ganho de concorrência
  de processo, não de máquina adicional.
- O `mock-llm` responde em ~1 ms; o caminho aprovado em produção real soma o tempo do provedor.

## 5. Como reproduzir

```powershell
# build das três imagens (o artefato sklearn entra na imagem pelo COPY)
docker compose build

# uma réplica, sem fila de admissão
$env:CLASSIFIER_BACKEND="sklearn"; $env:ANALYZER_MAX_INFLIGHT="0"
docker compose up -d
python harness/carga.py --niveis 4,16,32 --requisicoes 100 `
    --saida harness/dados/carga-compose-1replica.md

# quatro réplicas
docker compose up -d --scale analyzer=4
python harness/carga.py --niveis 4,16,32 --requisicoes 100 `
    --saida harness/dados/carga-compose-4replicas.md

# quatro réplicas com fila de admissão
$env:ANALYZER_MAX_INFLIGHT="8"; $env:ADMISSION_TIMEOUT="50ms"
docker compose up -d --scale analyzer=4
python harness/carga.py --niveis 32 --requisicoes 50 `
    --saida harness/dados/carga-compose-admissao.md

docker compose down
```
