# Instalador automatico do MosaicoNOC.
# Baixa e instala Python e FFmpeg sem precisar de nenhum clique, baixa o instalador do
# GStreamer e abre ele (esse precisa de 3 cliques manuais - nao existe forma confirmada de
# automatizar isso com seguranca), instala os componentes Python do projeto, e configura
# o inicio automatico.
#
# Como usar: clique com o botao direito neste arquivo > "Executar com PowerShell"
# (ou abra um terminal PowerShell nesta pasta e rode: .\instalar_tudo.ps1)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$pastaProjeto = $PSScriptRoot
$pastaTemp = Join-Path $env:TEMP "mosaiconoc_setup"
New-Item -ItemType Directory -Force -Path $pastaTemp | Out-Null

function Titulo($texto) {
    Write-Host ""
    Write-Host "=== $texto ===" -ForegroundColor Cyan
}
function Ok($texto) {
    Write-Host "[OK] $texto" -ForegroundColor Green
}
function Aviso($texto) {
    Write-Host "[ATENCAO] $texto" -ForegroundColor Yellow
}
function Erro($texto) {
    Write-Host "[ERRO] $texto" -ForegroundColor Red
}

# --- Verifica administrador ---
$ehAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltinRole]::Administrator)
if (-not $ehAdmin) {
    Aviso "Este instalador funciona melhor com privilegios de administrador."
    Aviso "Se algum passo abaixo falhar, feche esta janela, clique com o botao direito"
    Aviso "neste arquivo e escolha 'Executar como administrador', depois rode de novo."
    Start-Sleep -Seconds 3
}

# ========================================================== 1. PYTHON
Titulo "1/4 - Verificando Python"
$pythonOk = $false
try {
    $verPython = & python --version 2>&1
    if ($LASTEXITCODE -eq 0) {
        Ok "Python ja esta instalado: $verPython"
        $pythonOk = $true
    }
} catch {}

if (-not $pythonOk) {
    Write-Host "Python nao encontrado. Baixando instalador (arquivo de ~30MB)..."
    $pythonInstalador = Join-Path $pastaTemp "python-installer.exe"
    try {
        Invoke-WebRequest -Uri "https://www.python.org/ftp/python/3.14.0/python-3.14.0-amd64.exe" -OutFile $pythonInstalador
    } catch {
        Erro "Nao consegui baixar o Python. Verifique a internet e tente de novo."
        Erro "Pode tambem baixar manualmente em https://www.python.org/downloads/ e instalar"
        Erro "marcando a caixinha 'Add python.exe to PATH', depois rode este script de novo."
        exit 1
    }
    Write-Host "Instalando Python silenciosamente (1-2 minutos, sem nenhuma tela aparecer)..."
    Start-Process -FilePath $pythonInstalador -ArgumentList @("/quiet","InstallAllUsers=1","PrependPath=1","Include_test=0") -Wait

    # Atualiza o PATH desta sessao sem precisar abrir um terminal novo
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")

    $verPython = & python --version 2>&1
    if ($LASTEXITCODE -eq 0) {
        Ok "Python instalado: $verPython"
    } else {
        Erro "Nao foi possivel confirmar a instalacao do Python automaticamente."
        Erro "Feche esta janela, abra um novo PowerShell nesta pasta, rode 'python --version'"
        Erro "para confirmar, e depois rode este script de novo para continuar."
        exit 1
    }
}

# ========================================================== 2. FFMPEG
Titulo "2/4 - Verificando FFmpeg"
$ffmpegOk = [bool](Get-Command ffmpeg -ErrorAction SilentlyContinue) -or (Test-Path "C:\ffmpeg\*\bin\ffmpeg.exe") -or (Test-Path "C:\ffmpeg\bin\ffmpeg.exe")
if ($ffmpegOk) {
    Ok "FFmpeg ja esta instalado."
} else {
    Write-Host "FFmpeg nao encontrado. Baixando (arquivo de ~100MB, pode levar alguns minutos)..."
    $ffmpegZip = Join-Path $pastaTemp "ffmpeg.zip"
    try {
        Invoke-WebRequest -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $ffmpegZip
    } catch {
        Erro "Nao consegui baixar o FFmpeg. Verifique a internet e tente de novo."
        Erro "Pode tambem baixar manualmente em https://www.gyan.dev/ffmpeg/builds/ e extrair"
        Erro "para a pasta C:\ffmpeg, depois rodar este script de novo."
        exit 1
    }
    Write-Host "Extraindo para C:\ffmpeg ..."
    Expand-Archive -Path $ffmpegZip -DestinationPath "C:\ffmpeg" -Force
    Ok "FFmpeg instalado em C:\ffmpeg"
}

# ========================================================== 3. GSTREAMER
Titulo "3/4 - Verificando GStreamer"
$gstOk = [bool](Get-Command gst-launch-1.0 -ErrorAction SilentlyContinue) -or (Test-Path "C:\Program Files\gstreamer\1.0\msvc_x86_64\bin\gst-launch-1.0.exe")
if ($gstOk) {
    Ok "GStreamer ja esta instalado."
} else {
    Write-Host "GStreamer nao encontrado. Baixando instalador (arquivo grande, pode levar varios minutos)..."
    $gstInstalador = Join-Path $pastaTemp "gstreamer-installer.exe"
    try {
        Invoke-WebRequest -Uri "https://gstreamer.org/data/pkg/windows/1.28.4/msvc/gstreamer-1.0-msvc-x86_64-1.28.4.exe" -OutFile $gstInstalador
    } catch {
        Erro "Nao consegui baixar o GStreamer. Verifique a internet e tente de novo."
        Erro "Pode tambem baixar manualmente em https://gstreamer.freedesktop.org/download/"
        exit 1
    }
    Write-Host ""
    Aviso "O instalador do GStreamer vai abrir agora. Esse e o UNICO passo deste instalador"
    Aviso "que precisa de cliques manuais (nao existe forma segura de pular isso):"
    Aviso "  1. Clique em 'Next' (proximo) algumas vezes"
    Aviso "  2. Quando perguntar o tipo de instalacao, escolha 'Complete' - NAO escolha 'Typical'"
    Aviso "  3. Clique em 'Install' e espere a barra de progresso terminar"
    Aviso "  4. Clique em 'Finish'"
    Write-Host ""
    Read-Host "Pressione Enter para abrir o instalador do GStreamer"
    Start-Process -FilePath $gstInstalador -Wait

    $gstOk = Test-Path "C:\Program Files\gstreamer\1.0\msvc_x86_64\bin\gst-launch-1.0.exe"
    if ($gstOk) {
        Ok "GStreamer instalado com sucesso."
    } else {
        Erro "Nao encontrei o GStreamer no caminho esperado depois da instalacao."
        Erro "Confirme se escolheu 'Complete' (e nao 'Typical') durante a instalacao."
        Erro "Rode este script de novo se precisar refazer este passo."
        exit 1
    }
}

# ========================================================== 4. COMPONENTES + INICIO AUTOMATICO
Titulo "4/4 - Instalando componentes do MosaicoNOC"
Set-Location $pastaProjeto
& python -m pip install -r requirements.txt --quiet
Ok "Componentes Python instalados."

Write-Host "Configurando inicio automatico..."
& (Join-Path $pastaProjeto "instalar_autostart.ps1")

Titulo "INSTALACAO CONCLUIDA"
Write-Host "O MosaicoNOC vai iniciar automaticamente no proximo login deste usuario." -ForegroundColor Green
Write-Host "Para iniciar agora sem reiniciar a sessao, de duplo-clique em: iniciar_mosaiconoc.bat" -ForegroundColor Green
Write-Host "Depois, acesse http://localhost:8000 no navegador para confirmar." -ForegroundColor Green
Write-Host ""
Read-Host "Pressione Enter para fechar"
