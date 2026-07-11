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
    $pinfo = New-Object System.Diagnostics.ProcessStartInfo
    $pinfo.FileName = $python
    $pinfo.Arguments = "-m uvicorn app:app --host 0.0.0.0 --port $porta"
    $pinfo.WorkingDirectory = $PSScriptRoot
    $pinfo.UseShellExecute = $false
    $pinfo.RedirectStandardOutput = $true
    $pinfo.RedirectStandardError  = $true
    $pinfo.CreateNoWindow = $true
    $proc = [System.Diagnostics.Process]::Start($pinfo)
    $proc.BeginOutputReadLine()
    $proc.BeginErrorReadLine()
    Register-ObjectEvent -InputObject $proc -EventName OutputDataReceived -Action {
        if ($Event.SourceEventArgs.Data) { Add-Content -Path $using:logFile -Value $Event.SourceEventArgs.Data -Encoding utf8 }
    } | Out-Null
    Register-ObjectEvent -InputObject $proc -EventName ErrorDataReceived -Action {
        if ($Event.SourceEventArgs.Data) { Add-Content -Path $using:logFile -Value $Event.SourceEventArgs.Data -Encoding utf8 }
    } | Out-Null
    $proc.WaitForExit()
    Log "Processo encerrado (exit code $($proc.ExitCode)). Reiniciando em 5s..."
    Start-Sleep -Seconds 5
}
