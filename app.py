from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from typing import Optional
import cv2
import json
import base64
import os
import asyncio
import numpy as np
import pandas as pd
import subprocess
import random
import socket
import sys
from datetime import datetime, timezone, timedelta
from monitor import normalizar_id, frames_lock
from fastapi import Response

import monitor
from monitor import iniciar_monitoramento, status_streams, modo_teste, get_frame_jpeg, gerar_jpeg_placeholder, resolve_url, FFMPEG_PATH

app = FastAPI(title="MosaicoNOC")

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

STREAMS_FILE = "streams.json"
historico_status = {}
inicio_falha = {}

AUDIO_DELAY_MS = 700  # ms de atraso no áudio para compensar latência do pipeline GStreamer

def carregar_streams():
    if os.path.exists(STREAMS_FILE):
        with open(STREAMS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def salvar_streams(streams):
    with open(STREAMS_FILE, "w", encoding="utf-8") as f:
        json.dump(streams, f, indent=4, ensure_ascii=False)

def buscar_stream_por_id(stream_id):
    # CORREÇÃO 1: Normaliza o ID antes de buscar no JSON de streams
    id_alvo = normalizar_id(stream_id)
    for s in carregar_streams():
        if normalizar_id(s.get("id", "")) == id_alvo:
            return s
    return None

def formatar_duracao(segundos: int) -> str:
    h = segundos // 3600
    m = (segundos % 3600) // 60
    s = segundos % 60
    if h > 0:
        return f"{h:02d}h{m:02d}m{s:02d}s"
    elif m > 0:
        return f"{m:02d}m{s:02d}s"
    else:
        return f"{s}s"

MAX_LOG_DIAS = 30          # entradas mais antigas que isso são descartadas automaticamente
MAX_LOG_ENTRIES_POR_PRACA = 2000  # limite extra de segurança contra crescimento anormal

def _filtrar_logs_por_idade(logs):
    fuso_brasilia = timezone(timedelta(hours=-3))
    limite = datetime.now(fuso_brasilia) - timedelta(days=MAX_LOG_DIAS)
    filtrados = []
    for log in logs:
        try:
            ts = datetime.strptime(log["timestamp"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=fuso_brasilia)
            if ts >= limite:
                filtrados.append(log)
        except (KeyError, ValueError, TypeError):
            filtrados.append(log)  # sem timestamp legível — mantém por segurança, não descarta às cegas
    return filtrados

def _carregar_logs(filename):
    if os.path.exists(filename):
        try:
            with open(filename, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []

def _salvar_logs(filename, logs):
    logs = _filtrar_logs_por_idade(logs)
    if len(logs) > MAX_LOG_ENTRIES_POR_PRACA:
        logs = logs[-MAX_LOG_ENTRIES_POR_PRACA:]
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(logs, f, indent=4, ensure_ascii=False)

def limpar_logs_antigos():
    """Varre todos os log_<praca>.json e descarta entradas com mais de 30 dias — roda no
    startup e periodicamente, garantindo a limpeza mesmo em praças sem eventos novos
    (sem isso, uma praça sem alarme nenhum nunca passaria pela limpeza feita em _salvar_logs,
    que só roda quando um evento novo é gravado)."""
    for nome_arquivo in os.listdir("."):
        if nome_arquivo.startswith("log_") and nome_arquivo.endswith(".json"):
            logs = _carregar_logs(nome_arquivo)
            filtrados = _filtrar_logs_por_idade(logs)
            if len(filtrados) != len(logs):
                with open(nome_arquivo, "w", encoding="utf-8") as f:
                    json.dump(filtrados, f, indent=4, ensure_ascii=False)
                print(f"[NOC LOGS] {nome_arquivo}: removidas {len(logs) - len(filtrados)} entradas com mais de {MAX_LOG_DIAS} dias.")

def registrar_log_evento(stream_id, praca, status_antigo, status_novo, detalhes, duracao_segundos=None):
    id_limpo = normalizar_id(stream_id)
    filename = f"log_{id_limpo}.json"
    fuso_brasilia = timezone(timedelta(hours=-3))
    horario_atual = datetime.now(fuso_brasilia).strftime("%Y-%m-%d %H:%M:%S")
    logs = _carregar_logs(filename)

    detalhes_completo = str(detalhes)
    if duracao_segundos is not None and duracao_segundos > 0:
        detalhes_completo += f" — duração: {formatar_duracao(duracao_segundos)}"

    logs.append({
        "timestamp":       horario_atual,
        "praca":           str(praca).upper(),
        "status_anterior": str(status_antigo).capitalize(),
        "status_atual":    str(status_novo).capitalize(),
        "detalhes":        detalhes_completo,
        "duracao_segundos": duracao_segundos or 0
    })
    _salvar_logs(filename, logs)

def registrar_log_alarme(stream_id, tipo_alarme, detalhes):
    id_limpo = normalizar_id(stream_id)
    filename = f"log_{id_limpo}.json"
    fuso_brasilia = timezone(timedelta(hours=-3))
    horario_atual = datetime.now(fuso_brasilia).strftime("%Y-%m-%d %H:%M:%S")
    logs = _carregar_logs(filename)

    logs.append({
        "timestamp":        horario_atual,
        "praca":            "Sistema",
        "status_anterior":  "Config",
        "status_atual":     tipo_alarme.capitalize(),
        "detalhes":         str(detalhes),
        "duracao_segundos": 0
    })
    _salvar_logs(filename, logs)

def aplicar_status(streams):
    global historico_status, inicio_falha
    fuso_brasilia = timezone(timedelta(hours=-3))
    agora = datetime.now(fuso_brasilia)

    # Cria uma cópia temporária do status_streams mapeando todas as chaves em caixa baixa
    status_caixa_baixa = {str(k).strip().lower(): v for k, v in status_streams.items()}

    for stream in streams:
        # Normaliza o ID vindo do arquivo streams.json
        sid = str(stream["id"]).strip().lower()

        if sid in status_caixa_baixa:
            dados = status_caixa_baixa[sid]
            status_cru = dados.get("status", "ok").lower()
            msg_atual = dados.get("mensagem", "Stream normal")
            status_atual = "ok" if "ok" in status_cru or "normal" in status_cru else status_cru
            status_ant = historico_status.get(sid, "ok")

            if status_ant != status_atual:
                duracao = None
                if status_atual == "ok" and sid in inicio_falha:
                    delta = agora - inicio_falha[sid]
                    duracao = int(delta.total_seconds())
                    del inicio_falha[sid]

                if status_atual != "ok" and sid not in inicio_falha:
                    inicio_falha[sid] = agora

                registrar_log_evento(
                    sid, stream["nome"], status_ant, status_atual, msg_atual, duracao_segundos=duracao
                )
                stream["disparar_alarme"] = status_atual in ["warning", "critical"]
            else:
                stream["disparar_alarme"] = False

            historico_status[sid] = status_atual
            stream["status"] = status_cru
            stream["mensagem"] = msg_atual
            stream["tempo_em_black"] = dados.get("tempo_em_black", 0)
            stream["tempo_sem_audio"] = dados.get("tempo_sem_audio", 0)
            stream["audio_robotizado"] = dados.get("audio_robotizado", False)
            
            # Garante que os dBs vão como floats nativos
            stream["audios_db"] = [float(x) for x in dados.get("audios_db", [-60.0, -60.0])]

        else:
            # Caso não encontre no motor do gstreamer, mantém online temporariamente mas sem travar as variáveis
            stream["status"] = "warning"
            stream["mensagem"] = "Aguardando frames do motor GStreamer..."
            stream["tempo_em_black"] = 0
            stream["tempo_sem_audio"] = 0
            stream["audio_robotizado"] = False
            stream["disparar_alarme"] = False
            stream["audios_db"] = [-60.0, -60.0]
            historico_status[sid] = "warning"

    return streams

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    streams = aplicar_status(carregar_streams())
    # Versao do CSS baseada na data de modificacao do arquivo: muda sozinha a cada edicao,
    # forcando o navegador a buscar a versao nova em vez de usar uma copia em cache antiga
    # (causa real de "zoom"/CSS antigo persistir mesmo depois de eu corrigir o arquivo).
    try:
        versao_estatico = int(os.path.getmtime("static/style.css"))
    except OSError:
        versao_estatico = 0
    return templates.TemplateResponse(
        request=request, name="index.html",
        context={"streams": streams, "versao_estatico": versao_estatico}
    )

@app.get("/api/status")
def get_status():
    return aplicar_status(carregar_streams())

@app.get("/api/audio-levels")
def get_audio_levels():
    result = {}
    for stream_id, estado in status_streams.items():
        result[stream_id] = estado.get("audios_db", [-60.0, -60.0])
    return result

def obter_logs():
    todos_logs = []
    if os.path.exists("."):
        for file in os.listdir("."):
            if file.startswith("log_") and file.endswith(".json"):
                try:
                    with open(file, "r", encoding="utf-8") as f:
                        todos_logs.extend(json.load(f))
                except Exception:
                    pass
    todos_logs.sort(key=lambda x: x.get("timestamp", ""), reverse=False)
    return todos_logs

@app.get("/api/logs")
def listar_logs(limit: int = 300):
    """Limitado por padrão (era irrestrito) — com ~4 mil eventos acumulados (e crescendo),
    devolver tudo de uma vez fazia o navegador reconstruir milhares de <tr> a cada 10s
    enquanto o modal de logs ficava aberto, travando a aba. exportar-excel continua completo."""
    todos_logs = obter_logs()
    if limit and limit > 0:
        return todos_logs[-limit:]
    return todos_logs

class ConfigSchema(BaseModel):
    nome:      str
    protocolo: str
    url:       str
    porta:     Optional[str] = ""

@app.post("/api/configurar/{stream_id}")
def configurar_stream(stream_id: str, dados: ConfigSchema):
    id_limpo = normalizar_id(stream_id)
    streams = carregar_streams()
    for s in streams:
        if normalizar_id(s["id"]) == id_limpo:
            s["nome"]      = dados.nome
            s["protocolo"] = dados.protocolo
            s["url"]       = dados.url
            s["porta"]     = dados.porta
            
            if id_limpo in monitor.config_streams:
                monitor.config_streams[id_limpo] = s
            break
            
    salvar_streams(streams)
    registrar_log_alarme(id_limpo, "Config", f"Stream '{dados.nome}' reconfigurado dinamicamente — URL: {dados.url}")
    return {"status": "salvo"}

@app.get("/api/logs/exportar-excel")
def exportar_excel():
    todos_logs = obter_logs()
    if not todos_logs:
        return {"erro": "Nenhum log para exportar"}
    df = pd.DataFrame(todos_logs)
    for col in ["timestamp","praca","status_anterior","status_atual","detalhes","duracao_segundos"]:
        if col not in df.columns:
            df[col] = ""
    df = df[["timestamp","praca","status_anterior","status_atual","detalhes","duracao_segundos"]]
    df.columns = ["Horário","Praça","Status Anterior","Status Atual","Detalhes","Duração (s)"]
    output_path = os.path.join("relatorios", "auditoria_noc.xlsx")
    os.makedirs("relatorios", exist_ok=True)
    df.to_excel(output_path, index=False)
    return FileResponse(output_path, filename="auditoria_noc.xlsx")

async def gerar_mjpeg(stream_id: str):
    """MJPEG: envia frame novo quando disponível, ou re-envia o mesmo a cada 1s (heartbeat)
    para manter a conexão viva e o browser sempre atualizado."""
    id_limpo = normalizar_id(stream_id)
    placeholder = gerar_jpeg_placeholder()
    ultimo_frame = None
    ultimo_yield_ts = 0.0
    try:
        while True:
            frame = monitor.frames_jpeg.get(id_limpo) or placeholder
            agora = asyncio.get_event_loop().time()
            if frame is not ultimo_frame or (agora - ultimo_yield_ts) >= 1.0:
                ultimo_frame = frame
                ultimo_yield_ts = agora
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" +
                    frame +
                    b"\r\n"
                )
            estado = status_streams.get(id_limpo, {})
            await asyncio.sleep(0.1 if estado.get("status") == "ok" else 0.5)
    except (asyncio.CancelledError, GeneratorExit):
        pass

@app.get("/mjpeg/{stream_id}")
async def mjpeg_stream(stream_id: str):
    id_limpo = normalizar_id(stream_id)
    return StreamingResponse(
        gerar_mjpeg(id_limpo),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )

@app.get("/api/stream-video")
async def stream_video_sse(request: Request):
    """SSE: uma única conexão persistente entrega frames de TODOS os streams.
    Resolve o limite HTTP/1.1 de 6 conexões simultâneas por domínio."""
    async def generator():
        ultimos: dict = {}
        try:
            while True:
                if await request.is_disconnected():
                    break
                dados = {}
                for sid, frame in list(monitor.frames_jpeg.items()):
                    if frame and frame is not ultimos.get(sid):
                        dados[sid] = base64.b64encode(frame).decode('ascii')
                        ultimos[sid] = frame
                if dados:
                    yield f"data: {json.dumps(dados)}\n\n"
                else:
                    yield ": keep-alive\n\n"
                # 100ms (~10fps): reduz o fluxo de dados ao browser de ~1.8 MB/s para
                # ~1.1 MB/s por cliente conectado. Testes mostraram que 65ms (15fps)
                # causava Out of Memory no browser com 11 streams simultâneos porque
                # o GC do navegador não conseguia liberar frames antigos na mesma taxa
                # que chegavam — 10fps é suficiente para monitoramento e mantém o browser
                # estável mesmo com 3+ clientes conectados ao mesmo servidor.
                await asyncio.sleep(0.1)
        except (asyncio.CancelledError, GeneratorExit):
            pass
    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

@app.get("/video/{stream_id}")
def video(stream_id: str):
    """Snapshot único — mantido para compatibilidade."""
    id_limpo = normalizar_id(stream_id)
    frame_bytes = get_frame_jpeg(id_limpo) or gerar_jpeg_placeholder()
    return Response(content=frame_bytes, media_type="image/jpeg")

async def _loop_limpeza_logs():
    while True:
        await asyncio.sleep(86400)  # 24h
        try:
            limpar_logs_antigos()
        except Exception as e:
            print(f"[NOC LOGS] erro na limpeza periodica: {e}")

@app.on_event("startup")
async def _iniciar_limpeza_logs():
    limpar_logs_antigos()
    asyncio.create_task(_loop_limpeza_logs())

@app.on_event("shutdown")
async def _cleanup_audio_procs():
    for bc in list(_audio_broadcasters.values()):
        try: bc.proc.kill()
        except Exception: pass
    monitor.parar_tudo()

class _AudioBroadcaster:
    """Um único processo FFmpeg de decodificação por praça, compartilhado entre todos
    os operadores que estiverem ouvindo — evita que um listener mate o áudio do outro."""
    def __init__(self, proc):
        self.proc = proc
        self.listeners: set = set()

_audio_broadcasters: dict = {}
_audio_broadcasters_lock = asyncio.Lock()

async def _criar_processo_audio(id_limpo, stream):
    s_config = monitor.config_streams.get(id_limpo, stream)
    url_completa = s_config.get("url")
    protocolo = str(s_config.get("protocolo", "UDP")).upper()

    url_resolvida = resolve_url(url_completa, protocolo)
    url_str = url_resolvida.lower()

    is_internet = protocolo in ["RTMP", "HLS", "SRT", "RTP", "YOUTUBE"] or "rtmp" in url_str or "http" in url_str or "srt://" in url_str or "rtp://" in url_str

    # adelay só compensa a latência do GStreamer em streams UDP locais
    af_opts = ["-af", f"adelay={AUDIO_DELAY_MS}:all=1"] if AUDIO_DELAY_MS > 0 and not is_internet else []

    if is_internet:
        cmd = [
            FFMPEG_PATH,
            "-hide_banner", "-loglevel", "error",
            "-fflags", "nobuffer", "-flags", "low_delay",
            "-rw_timeout", "5000000",
            "-i", url_resolvida,
            "-map", "0:a:0?",
            "-vn", *af_opts,
            "-c:a", "libmp3lame", "-b:a", "128k",
            "-f", "mp3", "pipe:1"
        ]
    else:
        relay = await asyncio.to_thread(monitor.iniciar_relay_udp, s_config)
        porta_browser = relay["porta_browser"]
        cmd = [
            FFMPEG_PATH,
            "-hide_banner", "-loglevel", "error",
            "-fflags", "nobuffer", "-flags", "low_delay",
            "-probesize", "500000", "-analyzeduration", "500000",
            "-i", f"udp://0.0.0.0:{porta_browser}?reuse=1&timeout=10000000&overrun_nonfatal=1",
            "-map", "0:a:0?",
            "-vn", *af_opts,
            "-c:a", "libmp3lame", "-b:a", "128k",
            "-f", "mp3", "pipe:1"
        ]

    print(f"[ÁUDIO BROWSER] Iniciando {id_limpo}: {cmd[-1]}")
    return await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

async def _bombear_audio(id_limpo, bc):
    """Lê o stdout do FFmpeg uma única vez e distribui os chunks para todos os listeners ativos."""
    chunks_enviados = 0
    try:
        while True:
            chunk = await bc.proc.stdout.read(4096)
            if not chunk:
                break
            if chunks_enviados == 0:
                print(f"[ÁUDIO BROWSER] Primeiro chunk {id_limpo}: {len(chunk)} bytes")
            chunks_enviados += 1
            for fila in list(bc.listeners):
                try: fila.put_nowait(chunk)
                except asyncio.QueueFull: pass  # listener lento — descarta em vez de travar os demais
    except Exception as e:
        print(f"[ÁUDIO BROWSER] Erro {id_limpo}: {e}")
    finally:
        print(f"[ÁUDIO BROWSER] FFmpeg encerrou {id_limpo} — {chunks_enviados} chunks")
        for fila in list(bc.listeners):
            try: fila.put_nowait(None)
            except Exception: pass
        try: bc.proc.kill()
        except Exception: pass
        try:
            errs = await asyncio.wait_for(bc.proc.stderr.read(4096), timeout=1.0)
            if errs:
                print(f"[ÁUDIO BROWSER] stderr {id_limpo}: {errs.decode(errors='replace').strip()}")
        except Exception:
            pass
        async with _audio_broadcasters_lock:
            if _audio_broadcasters.get(id_limpo) is bc:
                _audio_broadcasters.pop(id_limpo, None)

@app.get("/audio/{stream_id}")
async def audio_stream(request: Request, stream_id: str):
    id_limpo = normalizar_id(stream_id)
    stream = buscar_stream_por_id(id_limpo)
    if not stream or not stream.get("url"):
        return {"erro": "Sem URL"}

    async with _audio_broadcasters_lock:
        bc = _audio_broadcasters.get(id_limpo)
        if bc is None or bc.proc.returncode is not None:
            proc = await _criar_processo_audio(id_limpo, stream)
            bc = _AudioBroadcaster(proc)
            _audio_broadcasters[id_limpo] = bc
            asyncio.create_task(_bombear_audio(id_limpo, bc))

    fila: asyncio.Queue = asyncio.Queue(maxsize=64)
    bc.listeners.add(fila)

    async def gerar_audio():
        try:
            while True:
                chunk = await fila.get()
                if chunk is None:
                    break
                yield chunk
        finally:
            bc.listeners.discard(fila)
            if not bc.listeners:
                try: bc.proc.kill()
                except Exception: pass

    return StreamingResponse(gerar_audio(), media_type="audio/mpeg")

@app.post("/api/reiniciar/{stream_id}")
def reiniciar_stream_endpoint(stream_id: str):
    id_limpo = normalizar_id(stream_id)
    stream = buscar_stream_por_id(id_limpo)
    
    if not stream:
        return {"status": "erro", "mensagem": "Praça não encontrada"}
        
    # 1. Atualiza as configurações no monitor
    if id_limpo in monitor.config_streams:
        monitor.config_streams[id_limpo] = stream
        
    # 2. Reseta o status temporariamente para remover o alerta visual de erro/freeze da tela
    if id_limpo in status_streams:
        status_streams[id_limpo].update({
            "status": "ok",
            "mensagem": "Reiniciando conexão...",
            "tempo_em_black": 0,
            "tempo_sem_audio": 0,
            "tempo_sem_sinal": 0
        })
        
    # 3. Limpa o frame antigo para a thread de captura recriar a pipeline com a config atual
    monitor.frames_jpeg.pop(id_limpo, None)

    global inicio_falha, historico_status
    if id_limpo in inicio_falha:
        del inicio_falha[id_limpo]
    historico_status[id_limpo] = "ok"

    registrar_log_alarme(id_limpo, "Conexão", "Operador solicitou reinício manual da praça via painel")
    return {"status": "ok", "mensagem": f"Stream {id_limpo} reiniciado"}

@app.get("/teste/{stream_id}/{tipo}")
def testar_alerta(stream_id: str, tipo: str):
    id_limpo = normalizar_id(stream_id)
    modo_teste[id_limpo] = True
    if id_limpo not in status_streams:
        status_streams[id_limpo] = {}
        
    if tipo == "offline":
        status_streams[id_limpo].update({"status":"critical","mensagem":"Stream offline","tempo_em_black":0,"tempo_sem_audio":0,"audio_robotizado":False})
    elif tipo == "black":
        status_streams[id_limpo].update({"status":"critical","mensagem":"Black screen detectado","tempo_em_black":15,"tempo_sem_audio":0,"audio_robotizado":False})
    elif tipo == "mute":
        status_streams[id_limpo].update({"status":"critical","mensagem":"Áudio mute detectado","tempo_em_black":0,"tempo_sem_audio":25,"audio_robotizado":False})
    elif tipo == "freeze":
        status_streams[id_limpo].update({"status":"warning","mensagem":"Freeze detectado","tempo_em_black":0,"tempo_sem_audio":0,"audio_robotizado":False})
    elif tipo == "ok":
        modo_teste[id_limpo] = False
        status_streams[id_limpo].update({"status":"ok","mensagem":"Stream normal","tempo_em_black":0,"tempo_sem_audio":0,"audio_robotizado":False})
        
    registrar_log_alarme(id_limpo, "Teste", f"Teste de alarme tipo '{tipo}' disparado")
    return {"status": "injetado", "dados": status_streams[id_limpo]}

def _porta_8000_disponivel():
    """Confirma que a porta 8000 esta livre ANTES de iniciar o monitoramento. Sem essa checagem,
    rodar 'python -m uvicorn' uma segunda vez (por engano, com a primeira instancia/watchdog
    ja rodando) cria relay/captura para todas as praças antes do uvicorn sequer tentar abrir
    a porta HTTP — e quando ele falha e desliga, threads soltas continuam de pé criando
    processos orfãos. Verificando aqui, a segunda instancia nem chega a iniciar nada."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
    try:
        s.bind(("0.0.0.0", 8000))
        return True
    except OSError:
        return False
    finally:
        s.close()

if not _porta_8000_disponivel():
    print("[NOC] ERRO: a porta 8000 ja esta em uso por outro processo.")
    print("[NOC] O MosaicoNOC provavelmente ja esta rodando (gerenciado pelo watchdog).")
    print("[NOC] Nao inicie outra instancia manualmente — acesse http://localhost:8000 direto no navegador.")
    sys.exit(1)

streams_iniciais = carregar_streams()
iniciar_monitoramento(streams_iniciais)