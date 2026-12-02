<#
.SYNOPSIS
    Mede uma configuração da decomposição do custo do middleware.

.DESCRIPTION
    Executa a mesma carga fixa do harness contra uma das quatro configurações,
    mudando apenas o que existe entre o cliente e o mock-llm:

      direto    cliente -> mock-llm                      (piso: sem middleware)
      so-go     cliente -> Gateway, Motor inalcançável    (Regex + dígito
                verificador, FAIL_MODE=open)
      sem-ner   cliente -> Gateway -> Motor              (Regex + classificador)
      completo  cliente -> Gateway -> Motor com NER      (Regex + NER +
                classificador)

    Com -AtrasoMs o mock passa a esperar antes de responder, o que simula a
    latência de um provedor real. São duas observações diferentes:

      atraso 0        custo aditivo do middleware, sem latência de provedor
      atraso 1000/2000  sobrecarga como fração do tempo fim a fim

    O script recusa medir se alguma porta do conjunto (8000, 8080, 9000) já
    estiver ocupada: nesse caso a medição estaria falando com um processo de
    execução anterior, configurado de outra forma.

.PARAMETER Configuracao
    Qual das quatro configurações medir.

.PARAMETER Niveis
    Níveis de concorrência, separados por vírgula.

.PARAMETER Requisicoes
    Requisições por cliente em cada nível.

.PARAMETER AtrasoMs
    Atraso do mock por resposta, em milissegundos. 0 mede o custo aditivo.

.PARAMETER Saida
    Caminho do relatório Markdown. Por padrão vai para
    harness/relatorios/m5-carga-decomp-<configuração>[-<atraso>ms].md

.EXAMPLE
    .\scripts\decomposicao.ps1 -Configuracao completo

.EXAMPLE
    .\scripts\decomposicao.ps1 -Configuracao completo -AtrasoMs 1000 -Requisicoes 30

.NOTES
    Pré-requisitos: gateway/bin/gateway.exe compilado, analyzer/models/sklearn-v1.joblib
    treinado e a venv do Motor com Presidio e spaCy pt. Os processos que este script
    sobe são encerrados no fim da execução; os que já estavam no ar não são tocados.
#>

param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("direto", "so-go", "sem-ner", "completo")]
    [string]$Configuracao,

    [string]$Niveis = "4,16,32",
    [int]$Requisicoes = 100,
    [int]$AtrasoMs = 0,
    [string]$Saida = ""
)

$ErrorActionPreference = "Stop"

$Raiz = Split-Path -Parent $PSScriptRoot
$log = Join-Path $Raiz "harness\dados\decomp"
$carga = Join-Path $Raiz "harness\carga.py"
$pyMotor = Join-Path $Raiz "analyzer\venv\Scripts\python.exe"
$gwExe = Join-Path $Raiz "gateway\bin\gateway.exe"

$pySistema = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $pySistema) {
    throw "python não encontrado no PATH (necessário para o mock-llm e para harness/carga.py)"
}
if (-not (Test-Path $carga)) { throw "harness/carga.py não encontrado em $carga" }

$sufixo = if ($AtrasoMs -gt 0) { "-$($AtrasoMs)ms" } else { "" }
if (-not $Saida) {
    $Saida = Join-Path $Raiz "harness\relatorios\m5-carga-decomp-$Configuracao$sufixo.md"
}
$json = Join-Path $log "$Configuracao$sufixo.json"
New-Item -ItemType Directory -Force -Path $log | Out-Null

$pidsIniciados = @()

function Garantir-Porta-Livre([int]$porta) {
    $emUso = Get-NetTCPConnection -State Listen -LocalPort $porta -ErrorAction SilentlyContinue
    if ($emUso) {
        $dono = ($emUso | Select-Object -First 1).OwningProcess
        $nome = (Get-Process -Id $dono -ErrorAction SilentlyContinue).ProcessName
        throw "porta $porta já está em uso (pid $dono, $nome): encerre o processo antes de medir"
    }
}

function Esperar-Health([string]$url, [int]$tentativas = 90) {
    for ($i = 0; $i -lt $tentativas; $i++) {
        try { return Invoke-RestMethod -Uri $url -TimeoutSec 2 } catch { Start-Sleep -Milliseconds 1000 }
    }
    throw "health não respondeu após $tentativas s: $url"
}

function Encerrar-Iniciados {
    foreach ($alvoPid in $pidsIniciados) {
        # encerra primeiro os filhos (o uvicorn cria um processo filho) e depois o pai
        Get-CimInstance Win32_Process -Filter "ParentProcessId=$alvoPid" -ErrorAction SilentlyContinue |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Stop-Process -Id $alvoPid -Force -ErrorAction SilentlyContinue
    }
    $pidsIniciados = @()
}

try {
    # ---------- mock-llm: necessário nas quatro configurações ----------
    Garantir-Porta-Livre 9000
    $env:PORT = "9000"
    $env:MOCK_LLM_DELAY_MS = "$AtrasoMs"
    $mock = Start-Process -FilePath $pySistema -ArgumentList "server.py" `
        -WorkingDirectory (Join-Path $Raiz "mock-llm") `
        -RedirectStandardOutput (Join-Path $log "mock.out.log") `
        -RedirectStandardError (Join-Path $log "mock.err.log") `
        -WindowStyle Hidden -PassThru
    $pidsIniciados += $mock.Id
    $healthMock = Esperar-Health "http://127.0.0.1:9000/health"
    Write-Host "mock-llm: atraso=$($healthMock.delay_ms) ms (pid $($mock.Id))"

    if ($Configuracao -eq "direto") {
        $alvo = "http://127.0.0.1:9000"
    }
    else {
        # "so-go" mede o filtro em Go com o Motor inalcançável e FAIL_MODE=open.
        # O teste TestMotorIndisponivelComFailOpenLiberaSemAnalise garante que o
        # texto encaminhado é o mascarado por Regex, nunca o cru -- é a única
        # forma de isolar o filtro sem acrescentar um modo de bypass ao artefato.
        $soGo = $Configuracao -eq "so-go"
        if (-not $soGo) {
            Garantir-Porta-Livre 8000
            if (-not (Test-Path $pyMotor)) { throw "venv do Motor não encontrada em $pyMotor" }
            $env:NER_ENABLED = if ($Configuracao -eq "completo") { "true" } else { "false" }
            $env:CLASSIFIER_BACKEND = "sklearn"
            $env:CLASSIFIER_MODEL_PATH = Join-Path $Raiz "analyzer\models\sklearn-v1.joblib"
            $motor = Start-Process -FilePath $pyMotor `
                -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
                -WorkingDirectory (Join-Path $Raiz "analyzer") `
                -RedirectStandardOutput (Join-Path $log "motor.out.log") `
                -RedirectStandardError (Join-Path $log "motor.err.log") `
                -WindowStyle Hidden -PassThru
            $pidsIniciados += $motor.Id
            $healthMotor = Esperar-Health "http://127.0.0.1:8000/health"
            Write-Host "motor: backend=$($healthMotor.backend) ner=$($healthMotor.ner_enabled) modelo=$($healthMotor.ner_model_version)"
        }

        Garantir-Porta-Livre 8080
        if (-not (Test-Path $gwExe)) {
            throw "gateway não compilado em $gwExe (cd gateway; go build -o bin\gateway.exe .\cmd\gateway)"
        }
        # sem fila de admissão: mede capacidade, não a política de recusa
        $env:GATEWAY_PORT = "8080"
        $env:ANALYZER_URL = if ($soGo) { "http://127.0.0.1:8099" } else { "http://127.0.0.1:8000" }
        $env:FAIL_MODE = if ($soGo) { "open" } else { "closed" }
        $env:LLM_URL = "http://127.0.0.1:9000"
        $env:LLM_PATH = "/v1/chat/completions"
        $env:ANALYZER_MAX_INFLIGHT = "0"
        $env:VAULT_API_KEY = ""
        $env:LOG_LEVEL = "error"
        $gateway = Start-Process -FilePath $gwExe `
            -WorkingDirectory (Join-Path $Raiz "gateway") `
            -RedirectStandardOutput (Join-Path $log "gateway.out.log") `
            -RedirectStandardError (Join-Path $log "gateway.err.log") `
            -WindowStyle Hidden -PassThru
        $pidsIniciados += $gateway.Id
        Esperar-Health "http://127.0.0.1:8080/health" | Out-Null
        $alvo = "http://127.0.0.1:8080"
    }

    Write-Host "configuração '$Configuracao' -> $alvo (atraso do mock: ${AtrasoMs} ms)"
    & $pySistema $carga --gateway $alvo --niveis $Niveis --requisicoes $Requisicoes `
        --saida $Saida --json $json *> (Join-Path $log "$Configuracao$sufixo.log")
    if ($LASTEXITCODE -ne 0) { throw "carga falhou em $Configuracao $sufixo" }

    $resumos = Get-Content $json -Raw | ConvertFrom-Json
    foreach ($r in $resumos) {
        $a = $r.aprovado
        $b = $r.bloqueado
        "{0,-9} clientes={1,-3} req={2,-5} thr={3,7:N1} req/s  aprovado p50={4,7:N1} p95={5,7:N1} p99={6,7:N1}  bloqueado p50={7,7:N1} p95={8,7:N1} p99={9,7:N1}  erros={10}" -f `
            $Configuracao, $r.nivel, $r.requisicoes, $r.throughput, $a.p50, $a.p95, $a.p99, `
            $(if ($b.p50) { $b.p50 } else { 0 }), $(if ($b.p95) { $b.p95 } else { 0 }), `
            $(if ($b.p99) { $b.p99 } else { 0 }), $r.erros
    }
    Write-Host "relatório: $Saida"
}
finally {
    Encerrar-Iniciados
}
