# Mantem o MosaicoNOC sempre no ar: reinicia o uvicorn automaticamente se o processo cair.
$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot
$logFile = Join-Path $PSScriptRoot "watchdog.log"
$porta   = 8000

# Procura o python no PATH primeiro; cai para o caminho de instalacao padrao desta maquina
# se nao encontrar. Evita depender de um caminho fixo quando o NOC for replicado em outra maquina.
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if ($pythonCmd) {
    $python = $pythonCmd.Source
} elseif (Test-Path "C:\Python314\python.exe") {
    $python = "C:\Python314\python.exe"
} else {
    Write-Error "Python nao encontrado no PATH nem em C:\Python314\python.exe. Instale o Python e tente novamente."
    exit 1
}

function Log($msg) {
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $logFile -Value "[$ts] $msg" -Encoding utf8
}

function RotarLogSeNecessario() {
    if ((Test-Path $logFile) -and (Get-Item $logFile).Length -gt 20MB) {
        Move-Item -Path $logFile -Destination "$logFile.old" -Force
    }
}

Log "===== Watchdog iniciado ====="
while ($true) {
    RotarLogSeNecessario

    $emUso = Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue
    if ($emUso) {
        Log "Porta $porta ja em uso (PID $($emUso.OwningProcess)) - outra instancia ja esta rodando. Aguardando 30s..."
        Start-Sleep -Seconds 30
        continue
    }

    Log "Iniciando MosaicoNOC (uvicorn)..."
    # Redirecao via cmd /c em vez de nativa do PowerShell: no PS 5.1, redirecionar stderr de um
    # executavel nativo (*>> ou 2>&1) embrulha cada linha num NativeCommandError, mesmo quando o
    # processo roda normalmente (uvicorn loga INFO em stderr por padrao).
    $cmdLine = "`"$python`" -m uvicorn app:app --host 0.0.0.0 --port $porta >> `"$logFile`" 2>&1"
    & cmd /c $cmdLine
    Log "Processo encerrado (exit code $LASTEXITCODE). Reiniciando em 5s..."
    Start-Sleep -Seconds 5
}
