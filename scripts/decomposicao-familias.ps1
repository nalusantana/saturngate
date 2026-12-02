<#
.SYNOPSIS
    Roda as duas famílias de observação da decomposição, em sequência.

.DESCRIPTION
    O relatório harness/relatorios/m5-decomposicao.md é produzido por duas
    famílias de medição, que respondem a perguntas diferentes:

      pura       mock responde de imediato -- mede o CUSTO ADITIVO de cada
                 estágio, sem latência de provedor para esconder nada
      realista   mock com 1000 ms e 2000 ms -- mede a FRAÇÃO do tempo fim a fim
                 que a proteção consome, que é o que o usuário percebe

    Cada execução roda em um processo separado (scripts/decomposicao.ps1), que
    sobe e encerra os próprios serviços. Uma de cada vez, de propósito: as
    portas 8000, 8080 e 9000 são exclusivas, e medir duas ao mesmo tempo
    contaminaria as duas.

.PARAMETER Familia
    pura, realista ou todas.

.EXAMPLE
    .\scripts\decomposicao-familias.ps1

.EXAMPLE
    .\scripts\decomposicao-familias.ps1 -Familia pura

.NOTES
    A observação pura usa 100 requisições por cliente; a realista usa 30, porque
    com provedor lento a vazão passa a ser limitada por ele, e não pelo gerador
    de carga. Duração aproximada: 6 min (pura) e 12 min (realista).
#>

param(
    [ValidateSet("pura", "realista", "todas")]
    [string]$Familia = "todas"
)

$ErrorActionPreference = "Stop"

$Raiz = Split-Path -Parent $PSScriptRoot
$script = Join-Path $PSScriptRoot "decomposicao.ps1"
# chama o filho com o mesmo interpretador em uso: o Windows PowerShell 5.1 lê
# arquivo UTF-8 sem BOM como ANSI e corromperia os acentos da saída
$interpretador = (Get-Process -Id $PID).Path

# [configuração, atraso do mock em ms, requisições por cliente]
$pura = @(
    @("direto", 0, 100),
    @("so-go", 0, 100),
    @("sem-ner", 0, 100),
    @("completo", 0, 100)
)
$realista = @(
    @("direto", 1000, 30),
    @("sem-ner", 1000, 30),
    @("completo", 1000, 30),
    @("direto", 2000, 30),
    @("completo", 2000, 30)
)

$execucoes = switch ($Familia) {
    "pura" { $pura }
    "realista" { $realista }
    default { $pura + $realista }
}

foreach ($e in $execucoes) {
    $config, $atraso, $req = $e
    Write-Host ""
    Write-Host ("=" * 72)
    Write-Host "configuração=$config atraso=${atraso}ms requisições por cliente=$req"
    Write-Host ("=" * 72)
    & $interpretador -NoProfile -ExecutionPolicy Bypass -File $script `
        -Configuracao $config -AtrasoMs $atraso -Requisicoes $req
    if ($LASTEXITCODE -ne 0) { throw "falhou: $config com atraso de ${atraso}ms" }
}

Write-Host ""
Write-Host "Família(s) concluída(s): $Familia"
