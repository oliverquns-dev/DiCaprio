# ============================================================
#  MosaicoNOC DiCaprio - Instalador Completo
#  Clique com o botao direito > Executar com o PowerShell
# ============================================================

$ErrorActionPreference = "Continue"
$logFile = Join-Path $PSScriptRoot "instalacao.log"
"" | Out-File $logFile -Encoding utf8

function Log($msg, $cor = "White") {
    $ts = Get-Date -Format "HH:mm:ss"
    $linha = "[$ts] $msg"
    Write-Host $linha -ForegroundColor $cor
    Add-Content $logFile -Value $linha -Encoding utf8
}
function Ok($msg)    { Log "[OK] $msg" "Green" }
function Aviso($msg) { Log "[ATENCAO] $msg" "Yellow" }
function Erro($msg)  { Log "[ERRO] $msg" "Red" }
function Titulo($msg){ Log ""; Log "=== $msg ===" "Cyan" }

trap {
    Erro "Erro inesperado na linha $($_.InvocationInfo.ScriptLineNumber): $_"
    Erro "Veja o arquivo instalacao.log para detalhes completos."
    Read-Host "`nPressione Enter para fechar"
    exit 1
}

Log "Instalador MosaicoNOC DiCaprio iniciado" "Cyan"
Log "Log salvo em: $logFile"
Set-Location $PSScriptRoot

$ehAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $ehAdmin) {
    Aviso "Nao esta rodando como Administrador. Algumas etapas podem falhar."
    Aviso "Recomendado: feche e execute com botao direito > 'Executar como administrador'."
    Start-Sleep -Seconds 2
}

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$pastaTemp = Join-Path $env:TEMP "mosaiconoc_setup"
New-Item -ItemType Directory -Force -Path $pastaTemp | Out-Null


# ══════════════════════════════════════════════════════════════
Titulo "0/5 - LIMPEZA E DESBLOQUEIO"
# ══════════════════════════════════════════════════════════════

# -- Matar processos Python/uvicorn na porta 8000 --
Log "Verificando processos ocupando a porta 8000..."
$porta8000 = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($porta8000) {
    foreach ($conn in $porta8000) {
        $pid8000 = $conn.OwningProcess
        $proc = Get-Process -Id $pid8000 -ErrorAction SilentlyContinue
        if ($proc) {
            Log "Encerrando processo na porta 8000: $($proc.Name) (PID $pid8000)"
            Stop-Process -Id $pid8000 -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 1
            Ok "Processo encerrado."
        }
    }
} else {
    Ok "Porta 8000 livre."
}

# -- Matar todos processos Python rodando --
$pythonProcs = Get-Process -Name python, python3 -ErrorAction SilentlyContinue
if ($pythonProcs) {
    Log "Encerrando $($pythonProcs.Count) processo(s) Python em execucao..."
    $pythonProcs | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    Ok "Processos Python encerrados."
} else {
    Ok "Nenhum processo Python em execucao."
}

# -- Matar watchdogs antigos --
$watchdogs = Get-Process -Name powershell -ErrorAction SilentlyContinue | Where-Object {
    try { (Get-CimInstance Win32_Process -Filter "ProcessId=$($_.Id)" -ErrorAction SilentlyContinue).CommandLine -like "*watchdog*" } catch { $false }
}
if ($watchdogs) {
    Log "Encerrando $($watchdogs.Count) watchdog(s) em execucao..."
    $watchdogs | Stop-Process -Force -ErrorAction SilentlyContinue
    Ok "Watchdogs encerrados."
} else {
    Ok "Nenhum watchdog em execucao."
}

# -- Remover atalhos de startup duplicados --
$startupUser   = [System.Environment]::GetFolderPath('Startup')
$startupGlobal = "C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Startup"
foreach ($pasta in @($startupUser, $startupGlobal)) {
    $lnkAntigo = Join-Path $pasta "MosaicoNOC.lnk"
    if (Test-Path $lnkAntigo) {
        Remove-Item $lnkAntigo -Force -ErrorAction SilentlyContinue
        Log "Atalho antigo removido: $lnkAntigo"
    }
}
Ok "Atalhos antigos limpos."

# -- Remover tarefa agendada antiga --
$tarefaExiste = Get-ScheduledTask -TaskName "MosaicoNOC-DiCaprio" -ErrorAction SilentlyContinue
if ($tarefaExiste) {
    Unregister-ScheduledTask -TaskName "MosaicoNOC-DiCaprio" -Confirm:$false -ErrorAction SilentlyContinue
    Log "Tarefa agendada antiga removida."
}

# -- Limpar cache Python --
Log "Limpando cache Python (__pycache__)..."
Get-ChildItem -Path $PSScriptRoot -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue | ForEach-Object {
    Remove-Item $_.FullName -Recurse -Force -ErrorAction SilentlyContinue
}
Get-ChildItem -Path $PSScriptRoot -Recurse -Filter "*.pyc" -ErrorAction SilentlyContinue | ForEach-Object {
    Remove-Item $_.FullName -Force -ErrorAction SilentlyContinue
}
Ok "Cache Python limpo."

# -- Limpar logs travados --
Log "Removendo logs temporarios antigos..."
$logsTemp = @("watchdog.log", "server.log") + (Get-ChildItem $PSScriptRoot -Filter "gst_stderr_*.log" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName) + (Get-ChildItem $PSScriptRoot -Filter "relay_stderr_*.log" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName) + (Get-ChildItem $PSScriptRoot -Filter "ffmpeg_decode_*.log" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName)
foreach ($log in $logsTemp) {
    $caminho = if ([System.IO.Path]::IsPathRooted($log)) { $log } else { Join-Path $PSScriptRoot $log }
    if (Test-Path $caminho) {
        try { Remove-Item $caminho -Force -ErrorAction Stop; } catch { Log "Nao foi possivel remover $caminho (em uso)" }
    }
}
Ok "Logs temporarios limpos."

# -- Verificar e liberar pip cache corrompido --
Log "Limpando cache do pip..."
& python -m pip cache purge 2>&1 | Out-Null
Ok "Cache pip limpo."

# -- Regra de firewall para porta 8000 --
if ($ehAdmin) {
    $regraExiste = Get-NetFirewallRule -DisplayName "MosaicoNOC-8000" -ErrorAction SilentlyContinue
    if (-not $regraExiste) {
        New-NetFirewallRule -DisplayName "MosaicoNOC-8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -ErrorAction SilentlyContinue | Out-Null
        Ok "Regra de firewall criada para porta 8000."
    } else {
        Ok "Regra de firewall ja existe para porta 8000."
    }
} else {
    Aviso "Sem admin: nao foi possivel verificar regra de firewall (porta 8000 pode estar bloqueada)."
}


# ══════════════════════════════════════════════════════════════
Titulo "1/5 - Python"
# ══════════════════════════════════════════════════════════════
$pythonExe = $null
$caminhosPython = @("python", "python3", "C:\Python314\python.exe", "C:\Python313\python.exe", "C:\Python312\python.exe", "C:\Python311\python.exe", "C:\Python310\python.exe")
foreach ($caminho in $caminhosPython) {
    try {
        $ver = & $caminho --version 2>&1
        if ($LASTEXITCODE -eq 0 -or "$ver" -match "Python 3") {
            Ok "Python encontrado: $ver ($caminho)"
            $pythonExe = $caminho
            break
        }
    } catch {}
}

if (-not $pythonExe) {
    Log "Python nao encontrado. Baixando Python 3.13 (~30MB)..."
    $url = "https://www.python.org/ftp/python/3.13.3/python-3.13.3-amd64.exe"
    $instalador = Join-Path $pastaTemp "python-installer.exe"
    try {
        Invoke-WebRequest -Uri $url -OutFile $instalador -UseBasicParsing
        Log "Instalando Python (aguarde 1-2 minutos, sem tela aparecer)..."
        Start-Process -FilePath $instalador -ArgumentList "/quiet InstallAllUsers=1 PrependPath=1 Include_test=0" -Wait
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
        Start-Sleep -Seconds 3
        $ver = & python --version 2>&1
        if ($LASTEXITCODE -eq 0) { Ok "Python instalado: $ver"; $pythonExe = "python" }
        else { throw "Python instalado mas nao respondeu ao comando" }
    } catch {
        Erro "Falha ao instalar Python: $_"
        Erro "Instale manualmente em https://python.org/downloads marcando 'Add to PATH'."
        Read-Host "`nPressione Enter para fechar"
        exit 1
    }
}

# Verifica versao minima (3.10+)
try {
    $verNum = (& $pythonExe --version 2>&1) -replace "Python ", ""
    $major, $minor = $verNum.Split(".")[0,1]
    if ([int]$major -lt 3 -or ([int]$major -eq 3 -and [int]$minor -lt 10)) {
        Aviso "Python $verNum e antigo. Recomendado 3.11 ou superior."
    }
} catch {}


# ══════════════════════════════════════════════════════════════
Titulo "2/5 - FFmpeg"
# ══════════════════════════════════════════════════════════════
$ffmpegOk = $false
foreach ($caminho in @("ffmpeg", "C:\ffmpeg\bin\ffmpeg.exe")) {
    try {
        $ver = & $caminho -version 2>&1 | Select-Object -First 1
        if ("$ver" -match "ffmpeg") { Ok "FFmpeg: $ver"; $ffmpegOk = $true; break }
    } catch {}
}

if (-not $ffmpegOk) {
    $sub = Get-ChildItem "C:\ffmpeg" -Filter "ffmpeg.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($sub) {
        $binDir = $sub.DirectoryName
        $env:Path = "$binDir;" + $env:Path
        if ($ehAdmin) { [System.Environment]::SetEnvironmentVariable("Path", "$binDir;" + [System.Environment]::GetEnvironmentVariable("Path","Machine"), "Machine") }
        Ok "FFmpeg encontrado e adicionado ao PATH: $binDir"
        $ffmpegOk = $true
    }
}

if (-not $ffmpegOk) {
    Log "FFmpeg nao encontrado. Baixando (~100MB)..."
    $zip = Join-Path $pastaTemp "ffmpeg.zip"
    try {
        Invoke-WebRequest -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $zip -UseBasicParsing
        Log "Extraindo para C:\ffmpeg ..."
        Expand-Archive -Path $zip -DestinationPath "C:\ffmpeg" -Force
        $sub = Get-ChildItem "C:\ffmpeg" -Filter "ffmpeg.exe" -Recurse | Select-Object -First 1
        if ($sub) {
            $binDir = $sub.DirectoryName
            $env:Path = "$binDir;" + $env:Path
            if ($ehAdmin) { [System.Environment]::SetEnvironmentVariable("Path", "$binDir;" + [System.Environment]::GetEnvironmentVariable("Path","Machine"), "Machine") }
            Ok "FFmpeg instalado: $binDir"
            $ffmpegOk = $true
        } else {
            Erro "ffmpeg.exe nao encontrado dentro do ZIP extraido."
        }
    } catch {
        Erro "Falha ao instalar FFmpeg: $_"
        Aviso "Baixe manualmente em https://www.gyan.dev/ffmpeg/builds/ e extraia para C:\ffmpeg"
    }
}


# ══════════════════════════════════════════════════════════════
Titulo "3/5 - GStreamer"
# ══════════════════════════════════════════════════════════════
$gstBin = "C:\Program Files\gstreamer\1.0\msvc_x86_64\bin"
$gstOk  = (Test-Path "$gstBin\gst-launch-1.0.exe") -or [bool](Get-Command gst-launch-1.0 -ErrorAction SilentlyContinue)

if (-not $gstOk) {
    # Verificar outros caminhos possiveis
    $gstAlt = @(
        "C:\gstreamer\1.0\msvc_x86_64\bin\gst-launch-1.0.exe",
        "C:\Program Files\gstreamer\1.0\mingw_x86_64\bin\gst-launch-1.0.exe"
    )
    foreach ($alt in $gstAlt) {
        if (Test-Path $alt) { $gstBin = Split-Path $alt; $gstOk = $true; break }
    }
}

if ($gstOk) {
    # Garante que o bin do GStreamer esta no PATH desta sessao
    if ($env:Path -notlike "*gstreamer*") {
        $env:Path = "$gstBin;" + $env:Path
        Log "GStreamer adicionado ao PATH da sessao: $gstBin"
    }
    Ok "GStreamer instalado: $gstBin"
} else {
    Log "GStreamer nao encontrado. Baixando instalador (~500MB)..."
    $gstUrl  = "https://gstreamer.freedesktop.org/data/pkg/windows/1.26.4/msvc/gstreamer-1.0-msvc-x86_64-1.26.4.msi"
    $gstInst = Join-Path $pastaTemp "gstreamer.msi"
    $baixouGst = $false
    try {
        Invoke-WebRequest -Uri $gstUrl -OutFile $gstInst -UseBasicParsing
        $baixouGst = $true
    } catch {
        Erro "Falha ao baixar GStreamer: $_"
        Aviso "Baixe manualmente em https://gstreamer.freedesktop.org/download/"
        Aviso "Escolha: Windows 64-bit, instalacao 'Complete' (nao Typical)."
    }

    if ($baixouGst) {
        Aviso ""
        Aviso "O instalador do GStreamer vai abrir agora."
        Aviso "IMPORTANTE: escolha 'Complete' (NAO 'Typical') quando perguntar o tipo."
        Read-Host "Pressione Enter para abrir o instalador"
        Start-Process msiexec -ArgumentList "/i `"$gstInst`" /qb" -Wait
        if (Test-Path "$gstBin\gst-launch-1.0.exe") {
            $env:Path = "$gstBin;" + $env:Path
            Ok "GStreamer instalado."
        } else {
            Erro "GStreamer nao encontrado apos instalacao. Certifique-se de ter escolhido 'Complete'."
        }
    }
}

# Verifica plugin essencial de video (d3d11)
if ($gstOk -or (Test-Path "$gstBin\gst-launch-1.0.exe")) {
    $pluginCheck = & "$gstBin\gst-inspect-1.0.exe" d3d11h264dec 2>&1
    if ("$pluginCheck" -match "Factory Details") {
        Ok "Plugin de video d3d11h264dec disponivel."
    } else {
        Aviso "Plugin d3d11h264dec nao encontrado - decodificacao por hardware pode nao funcionar."
        Aviso "Certifique-se de ter instalado a versao 'Complete' do GStreamer."
    }
}


# ══════════════════════════════════════════════════════════════
Titulo "4/5 - Dependencias Python"
# ══════════════════════════════════════════════════════════════

# Garantir pip atualizado
Log "Atualizando pip..."
& $pythonExe -m pip install --upgrade pip --quiet 2>&1 | Out-Null
Ok "pip atualizado."

Log "Instalando dependencias (requirements.txt)..."
$pipLog = Join-Path $pastaTemp "pip_install.log"
$pipProc = Start-Process $pythonExe -ArgumentList "-m pip install -r requirements.txt" -WorkingDirectory $PSScriptRoot -Wait -PassThru -RedirectStandardOutput $pipLog -RedirectStandardError "$pipLog.err" -NoNewWindow
$pipSaida = Get-Content $pipLog -ErrorAction SilentlyContinue
$pipErro  = Get-Content "$pipLog.err" -ErrorAction SilentlyContinue
($pipSaida + $pipErro) | ForEach-Object { if ($_) { Add-Content $logFile -Value $_ -Encoding utf8 } }

if ($pipProc.ExitCode -eq 0) {
    Ok "Dependencias Python instaladas com sucesso."
} else {
    Erro "Erro ao instalar dependencias. Tentando com --no-cache-dir..."
    & $pythonExe -m pip install -r requirements.txt --no-cache-dir 2>&1 | ForEach-Object { Log $_ }
    if ($LASTEXITCODE -ne 0) {
        Erro "Falha persistente. Veja instalacao.log e verifique conexao com internet."
    } else {
        Ok "Dependencias instaladas (sem cache)."
    }
}

# Verificar imports criticos
Log "Verificando imports criticos..."
$imports = @("fastapi", "uvicorn", "cv2", "numpy")
foreach ($mod in $imports) {
    $check = & $pythonExe -c "import $mod; print('ok')" 2>&1
    if ("$check" -eq "ok") { Ok "  $mod OK" }
    else { Erro "  $mod FALHOU: $check" }
}


# ══════════════════════════════════════════════════════════════
Titulo "5/5 - Startup Automatico"
# ══════════════════════════════════════════════════════════════
$batPath = Join-Path $PSScriptRoot "iniciar_mosaiconoc.bat"
if (-not (Test-Path $batPath)) {
    Erro "iniciar_mosaiconoc.bat nao encontrado em $PSScriptRoot"
    Erro "Certifique-se de ter copiado a pasta completa do projeto."
} else {
    $lnk = Join-Path $startupUser "MosaicoNOC.lnk"
    try {
        $sh = New-Object -ComObject WScript.Shell
        $s  = $sh.CreateShortcut($lnk)
        $s.TargetPath       = $batPath
        $s.WorkingDirectory = $PSScriptRoot
        $s.WindowStyle      = 7
        $s.Save()
        Ok "Atalho de startup criado: o servidor vai iniciar automaticamente no proximo login."
    } catch {
        Erro "Nao foi possivel criar atalho de startup: $_"
    }
}

# Teste final: iniciar o servidor e verificar se responde
Log ""
Log "Testando se o servidor sobe corretamente..."
$pinfo = New-Object System.Diagnostics.ProcessStartInfo
$pinfo.FileName = $pythonExe
$pinfo.Arguments = "-m uvicorn app:app --host 0.0.0.0 --port 8000"
$pinfo.WorkingDirectory = $PSScriptRoot
$pinfo.UseShellExecute = $true
$pinfo.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
$procTeste = [System.Diagnostics.Process]::Start($pinfo)
Start-Sleep -Seconds 10

$portaAberta = (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue).Count -gt 0
if ($portaAberta) {
    Ok "Servidor respondendo na porta 8000. INSTALACAO BEM-SUCEDIDA!"
    Log "Acesse: http://localhost:8000" "Green"
} else {
    Erro "Servidor nao respondeu na porta 8000 apos 10 segundos."
    Erro "Verifique o arquivo instalacao.log e tente iniciar manualmente:"
    Erro "  duplo-clique em iniciar_mosaiconoc.bat"
    if ($procTeste -and -not $procTeste.HasExited) { $procTeste.Kill() }
}


# ══════════════════════════════════════════════════════════════
Log ""
Log "======================================================" "Cyan"
Log "  Log completo salvo em: $logFile" "Yellow"
Log "======================================================" "Cyan"
Read-Host "`nPressione Enter para fechar"
