# Solicita elevacao de administrador automaticamente se necessario
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit
}

$ErrorActionPreference = "Stop"
$projectPath = "C:\Users\gabriel.santana\Desktop\Mosaico NOC Di Caprio"
$scriptPath  = Join-Path $projectPath "watchdog.ps1"
$taskName    = "MosaicoNOC-DiCaprio"

Write-Host ""
Write-Host "Removendo tarefa antiga se existir..." -ForegroundColor Yellow
Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue

try {
    $action = New-ScheduledTaskAction `
        -Execute "powershell.exe" `
        -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$scriptPath`"" `
        -WorkingDirectory $projectPath

    $trigger = New-ScheduledTaskTrigger -AtStartup

    $principal = New-ScheduledTaskPrincipal `
        -UserId "NT AUTHORITY\SYSTEM" `
        -LogonType ServiceAccount `
        -RunLevel Highest

    $settings = New-ScheduledTaskSettingsSet `
        -ExecutionTimeLimit (New-TimeSpan -Hours 0) `
        -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 1) `
        -StartWhenAvailable `
        -MultipleInstances IgnoreNew

    Register-ScheduledTask `
        -TaskName $taskName `
        -TaskPath "\" `
        -Action $action `
        -Trigger $trigger `
        -Principal $principal `
        -Settings $settings `
        -Description "Watchdog MosaicoNOC DiCaprio - porta 8000" `
        -Force | Out-Null

    Write-Host ""
    Write-Host "========================================" -ForegroundColor Green
    Write-Host " SUCESSO! Tarefa criada." -ForegroundColor Green
    Write-Host "========================================" -ForegroundColor Green

    # Verificacao: mostra usuario configurado
    $task = Get-ScheduledTask -TaskName $taskName
    Write-Host " Nome   : $($task.TaskName)" -ForegroundColor Cyan
    Write-Host " Rodando como: $($task.Principal.UserId)" -ForegroundColor Cyan
    Write-Host " Gatilho: $($task.Triggers[0].CimClass.CimClassName)" -ForegroundColor Cyan
    Write-Host "========================================" -ForegroundColor Green

    # Remove atalho antigo da pasta Startup do gabriel.santana
    $startupLnk = "C:\Users\gabriel.santana\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup\MosaicoNOC.lnk"
    if (Test-Path $startupLnk) {
        Remove-Item $startupLnk -Force
        Write-Host ""
        Write-Host "Atalho antigo da pasta Startup removido." -ForegroundColor Yellow
    }

    Write-Host ""
    Write-Host "O MosaicoNOC iniciara automaticamente no boot," -ForegroundColor White
    Write-Host "independente de qual usuario estiver logado." -ForegroundColor White

} catch {
    Write-Host ""
    Write-Host "ERRO: $($_.Exception.Message)" -ForegroundColor Red
}

Write-Host ""
Read-Host "Pressione Enter para fechar"
