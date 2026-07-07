# Cria o atalho na pasta Startup do usuario atual para o MosaicoNOC iniciar
# automaticamente no login (com auto-restart via watchdog.ps1).
# Roda sem precisar de administrador. Pode ser executado em qualquer maquina/pasta -
# usa $PSScriptRoot para descobrir onde o projeto esta instalado.

$startupFolder = [System.Environment]::GetFolderPath('Startup')
$shortcutPath  = Join-Path $startupFolder "MosaicoNOC.lnk"
$batPath       = Join-Path $PSScriptRoot "iniciar_mosaiconoc.bat"

if (-not (Test-Path $batPath)) {
    Write-Error "Nao encontrei iniciar_mosaiconoc.bat em $PSScriptRoot"
    exit 1
}

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($shortcutPath)
$Shortcut.TargetPath       = $batPath
$Shortcut.WorkingDirectory = $PSScriptRoot
$Shortcut.WindowStyle      = 7
$Shortcut.Description      = "Inicia o MosaicoNOC automaticamente com auto-restart"
$Shortcut.Save()

Write-Output "Atalho criado em: $shortcutPath"
Write-Output "Apontando para: $batPath"
Write-Output ""
Write-Output "O MosaicoNOC vai iniciar automaticamente no proximo login."
Write-Output "Para iniciar agora sem reiniciar a sessao, execute: $batPath"
