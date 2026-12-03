<#
.SYNOPSIS
    Mede o caminho aprovado com taxa de chegada fixa nas duas versões de D13.

.DESCRIPTION
    Responde à pergunta que o laço fechado (decomposicao.ps1) não responde:
    com a MESMA taxa de chegada, o tráfego que já existe ficou mais rápido?

    Sobe o mock-llm uma vez e, para cada versão, sobe Motor (sklearn + NER) e
    Gateway, roda harness/taxa_fixa.py nas taxas pedidas e encerra os dois.
    A única diferença entre as duas execuções é MASK_ON_BLOCK:

      off (padrão)  o bloqueio não mascara; só o caminho aprovado disputa o lock
      on            o bloqueio volta a mascarar, como antes de D13

    O aquecimento e a validação da carga são feitos pelo próprio taxa_fixa.py;
    o script confere no /health do Motor que a versão pedida é a que subiu.

.PARAMETER Taxas
    Taxas de chegada em req/s, separadas por vírgula. O laço é determinístico.

.PARAMETER Duracao
    Segundos de agendamento em cada taxa.

.PARAMETER Workers
    Tamanho do pool do gerador. Precisa caber as requisições em voo; se o
    gerador atrasar, o relatório marca a linha como "lento".

.PARAMETER SaidaOff
    Relatório Markdown da versão desligada.

.PARAMETER SaidaOn
    Relatório Markdown da versão ligada.

.EXAMPLE
    .\scripts\taxa-fixa.ps1

.EXAMPLE
    .\scripts\taxa-fixa.ps1 -Taxas "20,40,60" -Duracao 20

.NOTES
    Pré-requisitos: gateway/bin/gateway.exe compilado, artefato
    analyzer/models/sklearn-v1.joblib treinado e a venv do Motor com Presidio e
    spaCy pt. Duração aproximada: 4 min com as taxas padrão.
#>

param(
    [string]$Taxas = "40,60,80",
    [int]$Duracao = 30,
    [int]$Workers = 256,
    [string]$SaidaOff = "",
    [string]$SaidaOn = ""
)

$ErrorActionPreference = "Stop"

$Raiz = Split-Path -Parent $PSScriptRoot
$log = Join-Path $Raiz "harness\dados\taxa-fixa"
$scriptCarga = Join-Path $Raiz "harness\taxa_fixa.py"
$pyMotor = Join-Path $Raiz "analyzer\venv\Scripts\python.exe"
$gwExe = Join-Path $Raiz "gateway\bin\gateway.exe"
$artefato = Join-Path $Raiz "analyzer\models\sklearn-v1.joblib"

$pySistema = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $pySistema) {
    throw "python não encontrado no PATH (necessário para o mock-llm e para harness/taxa_fixa.py)"
}
if (-not (Test-Path $scriptCarga)) { throw "harness/taxa_fixa.py não encontrado em $scriptCarga" }
if (-not (Test-Path $pyMotor)) { throw "venv do Motor não encontrada em $pyMotor" }
if (-not (Test-Path $artefato)) {
    throw "artefato sklearn ausente em $artefato (rode analyzer/training/treinar.py)"
}
if (-not (Test-Path $gwExe)) {
    throw "gateway não compilado em $gwExe (cd gateway; go build -o bin\gateway.exe .\cmd\gateway)"
}

if (-not $SaidaOff) { $SaidaOff = Join-Path $Raiz "harness\relatorios\d13-taxa-fixa-off.md" }
if (-not $SaidaOn) { $SaidaOn = Join-Path $Raiz "harness\relatorios\d13-taxa-fixa-on.md" }
$jsonOff = Join-Path $Raiz "harness\dados\taxa-fixa-off.json"
$jsonOn = Join-Path $Raiz "harness\dados\taxa-fixa-on.json"

New-Item -ItemType Directory -Force -Path $log | Out-Null
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $SaidaOff) | Out-Null

$pidsIniciados = @()

function Garantir-Porta-Livre([int]$porta) {
    $emUso = Get-NetTCPConnection -State Listen -LocalPort $porta -ErrorAction SilentlyContinue
    if ($emUso) {
        $dono = ($emUso | Select-Object -First 1).OwningProcess
        $nome = (Get-Process -Id $dono -ErrorAction SilentlyContinue).ProcessName
        throw "porta $porta já está em uso (pid $dono, $nome): encerre o processo antes de medir"
    }
}

function Esperar-Porta-Livre([int]$porta, [int]$tentativas = 50) {
    for ($i = 0; $i -lt $tentativas; $i++) {
        if (-not (Get-NetTCPConnection -State Listen -LocalPort $porta -ErrorAction SilentlyContinue)) {
            return
        }
        Start-Sleep -Milliseconds 100
    }
    throw "porta $porta continuou em uso após encerrar o processo"
}

function Esperar-Health([string]$url, [int]$tentativas = 90) {
    for ($i = 0; $i -lt $tentativas; $i++) {
        try { return Invoke-RestMethod -Uri $url -TimeoutSec 2 } catch { Start-Sleep -Milliseconds 1000 }
    }
    throw "health não respondeu após $tentativas s: $url"
}

function Encerrar-Processo($processo) {
    if (-not $processo) { return }
    # encerra primeiro os filhos (o uvicorn cria um processo filho) e depois o pai
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$($processo.Id)" -ErrorAction SilentlyContinue |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Stop-Process -Id $processo.Id -Force -ErrorAction SilentlyContinue
}

function Encerrar-Iniciados {
    foreach ($alvoPid in $pidsIniciados) {
        Get-CimInstance Win32_Process -Filter "ParentProcessId=$alvoPid" -ErrorAction SilentlyContinue |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Stop-Process -Id $alvoPid -Force -ErrorAction SilentlyContinue
    }
    $script:pidsIniciados = @()
}

function Iniciar-Motor([string]$rotulo, [string]$maskOnBlock) {
    $env:NER_ENABLED = "true"
    $env:CLASSIFIER_BACKEND = "sklearn"
    $env:CLASSIFIER_MODEL_PATH = $artefato
    $env:MASK_ON_BLOCK = $maskOnBlock
    $env:LOG_LEVEL = "error"

    return Start-Process -FilePath $pyMotor `
        -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
        -WorkingDirectory (Join-Path $Raiz "analyzer") `
        -RedirectStandardOutput (Join-Path $log "motor-$rotulo.out.log") `
        -RedirectStandardError (Join-Path $log "motor-$rotulo.err.log") `
        -WindowStyle Hidden -PassThru
}

function Iniciar-Gateway([string]$rotulo) {
    $env:GATEWAY_PORT = "8080"
    $env:ANALYZER_URL = "http://127.0.0.1:8000"
    $env:LLM_URL = "http://127.0.0.1:9000"
    $env:LLM_PATH = "/v1/chat/completions"
    $env:FAIL_MODE = "closed"
    $env:ANALYZER_MAX_INFLIGHT = "0"
    $env:VAULT_API_KEY = ""
    $env:LOG_LEVEL = "error"

    return Start-Process -FilePath $gwExe `
        -WorkingDirectory (Join-Path $Raiz "gateway") `
        -RedirectStandardOutput (Join-Path $log "gateway-$rotulo.out.log") `
        -RedirectStandardError (Join-Path $log "gateway-$rotulo.err.log") `
        -WindowStyle Hidden -PassThru
}

function Invocar-Modo([string]$rotulo, [string]$maskOnBlock, [string]$saidaMd, [string]$saidaJson) {
    Garantir-Porta-Livre 8000
    Garantir-Porta-Livre 8080

    $motor = $null
    $gateway = $null
    try {
        # a referência do processo é guardada antes de qualquer espera: se o health
        # falhar, o finally ainda consegue encerrá-lo
        $motor = Iniciar-Motor $rotulo $maskOnBlock
        $healthMotor = Esperar-Health "http://127.0.0.1:8000/health"
        $esperado = [bool]::Parse($maskOnBlock)
        if ([bool]$healthMotor.mask_on_block -ne $esperado) {
            throw "Motor[$rotulo] subiu com mask_on_block=$($healthMotor.mask_on_block), esperado $esperado"
        }
        Write-Host "motor[$rotulo]: backend=$($healthMotor.backend) ner=$($healthMotor.ner_enabled) mask_on_block=$($healthMotor.mask_on_block)"

        $gateway = Iniciar-Gateway $rotulo
        Esperar-Health "http://127.0.0.1:8080/health" | Out-Null

        Write-Host "modo '$rotulo' -> taxas $Taxas req/s por $Duracao s"
        & $pySistema $scriptCarga `
            --gateway "http://127.0.0.1:8080" `
            --taxas $Taxas --duracao "$Duracao" --workers "$Workers" `
            --saida $saidaMd --json $saidaJson *> (Join-Path $log "$rotulo.log")
        if ($LASTEXITCODE -ne 0) { throw "carga falhou no modo $rotulo" }
    }
    finally {
        Encerrar-Processo $gateway
        Encerrar-Processo $motor
        Esperar-Porta-Livre 8080
        Esperar-Porta-Livre 8000
    }
}

try {
    Garantir-Porta-Livre 9000
    $env:PORT = "9000"
    $env:MOCK_LLM_DELAY_MS = "0"
    $mock = Start-Process -FilePath $pySistema -ArgumentList "server.py" `
        -WorkingDirectory (Join-Path $Raiz "mock-llm") `
        -RedirectStandardOutput (Join-Path $log "mock.out.log") `
        -RedirectStandardError (Join-Path $log "mock.err.log") `
        -WindowStyle Hidden -PassThru
    $pidsIniciados += $mock.Id
    $healthMock = Esperar-Health "http://127.0.0.1:9000/health"
    Write-Host "mock-llm: atraso=$($healthMock.delay_ms) ms (pid $($mock.Id))"

    Invocar-Modo "off" "false" $SaidaOff $jsonOff
    Invocar-Modo "on" "true" $SaidaOn $jsonOn

    $off = Get-Content $jsonOff -Raw | ConvertFrom-Json
    $on = Get-Content $jsonOn -Raw | ConvertFrom-Json

    Write-Host ""
    Write-Host "comparação — mesma taxa de chegada; aprovado p50 / p95"
    foreach ($o in $off) {
        $n = $on | Where-Object { [double]$_.taxa -eq [double]$o.taxa } | Select-Object -First 1
        if (-not $n) { continue }
        $delta = if ([double]$n.aprovado.p50 -gt 0) {
            ([double]$o.aprovado.p50 - [double]$n.aprovado.p50) / [double]$n.aprovado.p50 * 100
        } else { 0 }
        $gerador = if ($o.gerador_ok -and $n.gerador_ok) { "ok" } else { "lento" }
        "{0,6:N0} req/s   off {1,7:N1} / {2,7:N1} ms    on {3,7:N1} / {4,7:N1} ms    delta p50 {5,7:N1}%    gerador {6}" -f `
            [double]$o.taxa, [double]$o.aprovado.p50, [double]$o.aprovado.p95, `
            [double]$n.aprovado.p50, [double]$n.aprovado.p95, $delta, $gerador
    }
    Write-Host ""
    Write-Host "relatórios: $SaidaOff e $SaidaOn"
}
finally {
    Encerrar-Iniciados
}
