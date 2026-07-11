import cv2
import numpy as np
import time
import threading
import subprocess
import re
import sys
import os
import gc
import random
import unicodedata
import socket
import queue as _queue
from datetime import datetime

# ── SISTEMA DE LOG DE EVENTOS DE SINAL ──
_eventos_lock  = threading.Lock()
_eventos_ativos = {}  # chave: (stream_id, tipo) → datetime de início

def _iniciar_evento(stream_id, tipo):
    chave = (stream_id, tipo)
    with _eventos_lock:
        if chave not in _eventos_ativos:
            _eventos_ativos[chave] = datetime.now()

def _encerrar_evento(stream_id, tipo):
    chave = (stream_id, tipo)
    with _eventos_lock:
        inicio = _eventos_ativos.pop(chave, None)
    if not inicio:
        return
    fim = datetime.now()
    duracao = int((fim - inicio).total_seconds())
    mins, segs = divmod(duracao, 60)
    duracao_str = f"{mins}m {segs}s" if mins > 0 else f"{segs}s"
    nome = stream_id.upper()
    linha = (
        f"[{inicio.strftime('%d/%m %H:%M:%S')}] "
        f"{nome:<12} {tipo:<10} -> "
        f"durou {duracao_str} -> recuperado {fim.strftime('%H:%M:%S')}\n"
    )
    with _eventos_lock:
        with open("eventos.log", "a", encoding="utf-8") as f:
            f.write(linha)

# Força UTF-8 no stdout/stderr: sem isso, um único print() com caractere fora do
# codepage do console (ex: '→') lança UnicodeEncodeError e derruba a função inteira
# que o contém — foi a causa de praças UDP caindo todas juntas como falso "Erro de captura".
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 24 threads (12 vídeo + 12 áudio) geram continuamente objetos pequenos de vida curta
# (frames numpy, buffers JPEG, arrays de amostra) — com o limiar padrão do GC (700), a
# coleta de geração 0 dispara com muita frequência, pausando todas as threads (inclusive o
# event loop assíncrono) brevemente a cada vez — causa provável dos "mini engasgos" no vídeo.
# Limiar maior = pausas menos frequentes, sem desabilitar a coleta por completo.
gc.set_threshold(5000, 50, 50)

import shutil as _shutil

def _localizar_executavel(nome_no_path, caminhos_padrao):
    """Procura no PATH do sistema primeiro; cai para os caminhos de instalação padrão
    conhecidos se não encontrar. Evita depender de instalação só nesta máquina específica
    quando o NOC for replicado em outra."""
    encontrado = _shutil.which(nome_no_path)
    if encontrado:
        return encontrado
    for caminho in caminhos_padrao:
        if os.path.isfile(caminho):
            return caminho
    raise FileNotFoundError(
        f"{nome_no_path} não encontrado no PATH nem nos caminhos padrão {caminhos_padrao}. "
        f"Instale e adicione ao PATH, ou ajuste o caminho em monitor.py."
    )

GST_PATH = _localizar_executavel("gst-launch-1.0", [
    "C:/Program Files/gstreamer/1.0/msvc_x86_64/bin/gst-launch-1.0.exe",
])
FFMPEG_PATH = _localizar_executavel("ffmpeg", [
    "C:/ffmpeg/ffmpeg-8.1.1/bin/ffmpeg.exe",
    "C:/ffmpeg/bin/ffmpeg.exe",
])

status_streams = {}
modo_teste = {}
frames_jpeg = {}
frames_lock = threading.Lock()
relays = {}
relays_lock = threading.Lock()

config_streams = {}
last_log_time = {}
pipes_video = {}
pipes_audio = {}

def extrair_porta_udp(url: str, porta_config=None) -> int:
    if porta_config:
        try:
            return int(str(porta_config).strip())
        except Exception:
            pass
    url = str(url).strip()
    match = re.search(r":(\d+)$", url)
    if match:
        return int(match.group(1))
    raise ValueError(f"Não consegui extrair porta UDP da URL: {url}")

def resolve_url(url, protocolo):
    url_str = str(url).strip()
    if "youtube.com" in url_str or "youtu.be" in url_str or str(protocolo).upper() == "YOUTUBE":
        try:
            cmd_yt = [sys.executable, "-m", "yt_dlp", "-g", url_str]
            res = subprocess.run(cmd_yt, capture_output=True, text=True, timeout=15)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except Exception as e:
            print(f"[NOC YOUTUBE ERRO] Falha ao resolver YouTube ({url_str}): {e}")
    return url_str

class LeitorContinuo:
    """Uma única thread lê o pipe continuamente para uma queue de 1 posição (sempre o frame
    mais recente). Substitui o padrão antigo de criar uma thread nova por chamada com timeout:
    quando aquele timeout expirava, a thread órfã continuava bloqueada em read() e, ao concluir,
    já tinha consumido bytes reais do pipe que ninguém esperava mais — com várias dessas threads
    órfãs lendo do mesmo fd ao mesmo tempo, os bytes ficavam embaralhados entre frames (causa
    real de black screen/freeze falsos intermitentes). Com uma thread fixa por pipe, só ela
    toca o fd, e o consumidor só lê da queue — nunca do pipe diretamente.
    """
    def __init__(self, stream_pipe, tamanho):
        self.q = _queue.Queue(maxsize=1)
        self._thread = threading.Thread(target=self._loop, args=(stream_pipe, tamanho), daemon=True)
        self._thread.start()

    def _loop(self, stream_pipe, tamanho):
        while True:
            try:
                dados = stream_pipe.read(tamanho)
            except Exception:
                dados = b""
            try:
                self.q.put_nowait(dados)
            except _queue.Full:
                try: self.q.get_nowait()
                except _queue.Empty: pass
                try: self.q.put_nowait(dados)
                except _queue.Full: pass
            if not dados:
                return  # EOF / pipe morto — encerra a thread

    def ler(self, timeout):
        try:
            return self.q.get(timeout=timeout) or b""
        except _queue.Empty:
            return b""

def _porta_udp_livre():
    """Pede ao SO uma porta UDP livre — nunca cai em faixa excluída pelo Windows/Hyper-V."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]

def iniciar_relay_udp(stream):
    stream_id = stream["id"]
    s_config = config_streams.get(stream_id, stream)
    url = s_config.get("url", "")
    porta_config = s_config.get("porta", "")

    porta_origem = extrair_porta_udp(url, porta_config)

    porta_video   = porta_origem + 10000
    porta_audio   = porta_origem + 11000  # usado pelo monitorar_audio (VU meter)
    porta_browser = _porta_udp_livre()    # SO escolhe porta livre (evita faixas excluídas do Windows)

    with relays_lock:
        if stream_id in relays:
            existente = relays[stream_id]
            proc = existente["proc"]
            if proc and proc.poll() is None:
                if existente["porta_origem"] == porta_origem:
                    return existente
                # URL/porta mudou — mata o relay antigo (preso na fonte anterior) antes de recriar
                print(f"[NOC RELAY] {stream_id}: config mudou (porta {existente['porta_origem']} -> {porta_origem}), reiniciando relay...")
                try: proc.kill()
                except Exception: pass
            relays.pop(stream_id, None)

        # genpts para todos: regenera PTS/DTS ignorando timestamps do encoder (jitter de PCR).
        # Streams com corrupção real de pacotes UDP (packet loss na rede, não só jitter de encoder)
        # adicionam discardcorrupt: descarta pacotes que o FFmpeg detecta como corrompidos antes
        # de chegarem ao decoder, evitando artefatos e travadas. Identificados via relay_stderr
        # com mensagens "corrupt input packet" / "PES packet size mismatch" frequentes.
        # Streams com apenas jitter de encoder (RIOVERDE, GURUPI) NÃO usam discardcorrupt pois
        # o FFmpeg marca como corrompidos pacotes válidos que chegam levemente fora de ordem.
        # Streams com corrupção real de pacotes UDP usam genpts+nobuffer+discardcorrupt:
        # nobuffer = sem buffer de entrada (entrega imediata, baixa latência)
        # genpts = regenera timestamps (evita pausa no decoder por PCR ruim)
        # discardcorrupt = descarta pacotes corrompidos antes do decoder
        # Streams com apenas jitter de encoder (RIOVERDE, GURUPI) usam só genpts.
        STREAMS_COM_DISCARDCORRUPT = {"catalao", "gurupi", "palmas", "luziania", "porangatu", "araguaina"}
        if stream_id in STREAMS_COM_DISCARDCORRUPT:
            fflags_relay = "genpts+nobuffer+discardcorrupt"
        else:
            fflags_relay = "genpts"
        flags_extras = ["-flags", "low_delay"]

        cmd = [
            FFMPEG_PATH,
            "-hide_banner",
            "-loglevel", "warning",
            "-fflags", fflags_relay,
            *flags_extras,
            # buffer_size = buffer do SOCKET (SO_RCVBUF, nível SO) — sem isso o Windows usa um
            # buffer pequeno por padrão e perde pacotes UDP sob qualquer folga de CPU, mesmo
            # que o pacote tenha realmente chegado na placa de rede. Com 11 relays + capturas
            # rodando na mesma máquina, qualquer soluço de agendamento de CPU já é suficiente
            # para perder pacotes aqui mesmo que outro receptor do mesmo sinal não perca nada.
            # 32MB falhou com "Cannot allocate memory" nesta máquina (RAM apertada com 11 relays
            # simultâneos) — 8MB é o ponto seguro testado que ainda dá mais margem que o original (4MB).
            "-i", f"udp://0.0.0.0:{porta_origem}?reuse=1&fifo_size=8000000&overrun_nonfatal=1&timeout=0&buffer_size=8388608",
            # saída 1: vídeo para o motor GStreamer
            # buffer_size também na saída (era só na entrada) — sem isso o envio local pode
            # descartar pacotes silenciosamente quando o FFmpeg solta uma rajada após soluço de CPU.
            "-map", "0:v?",
            "-c:v", "copy",
            "-f", "mpegts",
            f"udp://127.0.0.1:{porta_video}?pkt_size=1316&buffer_size=8388608",
            # saída 2: áudio para o monitorar_audio (VU meter / dBFS)
            "-map", "0:a?",
            "-c:a", "copy",
            "-f", "mpegts",
            f"udp://127.0.0.1:{porta_audio}?pkt_size=1316&buffer_size=8388608",
            # saída 3: áudio para o browser (porta exclusiva, sem conflito)
            "-map", "0:a?",
            "-c:a", "copy",
            "-f", "mpegts",
            f"udp://127.0.0.1:{porta_browser}?pkt_size=1316&buffer_size=8388608",
        ]

        print(f"[NOC RELAY] {stream_id}: origem {porta_origem} → vídeo {porta_video} / áudio-monitor {porta_audio} / áudio-browser {porta_browser}")

        with open(f"relay_stderr_{stream_id}.log", "wb") as relay_log:
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=relay_log)

        relays[stream_id] = {
            "proc": proc,
            "porta_origem": porta_origem,
            "porta_video":   porta_video,
            "porta_audio":   porta_audio,
            "porta_browser": porta_browser,
        }
        time.sleep(1)
        return relays[stream_id]
    
def criar_pipe_gstreamer(url: str, porta_config=None, *args, stream_id=None, **kwargs):
    """
    Assinatura blindada usando *args e **kwargs.
    Isso impede o erro de 'positional arguments' caso a thread pai passe 3 ou mais parâmetros.
    """
    url = str(url).strip()
    largura = 320
    altura  = 180

    # YouTube: a URL da pagina nao toca direto no FFmpeg/GStreamer, precisa resolver para o
    # manifesto de midia real primeiro (via yt-dlp). Para UDP/portas numericas isso e um no-op.
    url = resolve_url(url, porta_config)

    url_str = url.lower()
    if url_str.startswith("rtmp://") or url_str.startswith("http://") or url_str.startswith("https://") or "rtmp" in url_str or "http" in url_str:
        # FFmpeg lida com RTMP/HLS melhor que o GStreamer no Windows
        # (o plugin rtmp2 do gst-plugins-bad costuma não estar instalado)
        cmd = [
            FFMPEG_PATH,
            "-hide_banner", "-loglevel", "warning",
            "-fflags", "nobuffer", "-flags", "low_delay",
            "-rw_timeout", "5000000",
            "-i", url,
            "-an",
            "-vf", f"scale={largura}:{altura}",
            "-f", "rawvideo", "-pix_fmt", "bgr24",
            "pipe:1"
        ]
        print(f"[NOC FFMPEG RTMP/HTTP] Conectando na URL: {url}")
    else:
        # Se for UDP, extrai ou usa a porta configurada
        porta = extrair_porta_udp(url, porta_config)
        
        # Streams com alto jitter de PCR no sinal de origem (packet loss UDP frequente) ficam
        # mais estáveis SEM tsparse: o tsparse gera timestamps sintéticos baseados no PCR;
        # quando o PCR tem descontinuidades (perda de pacote), esses timestamps falsos fazem o
        # tsdemux tratar cada descontinuidade como nova segment boundary, pausando o pipeline.
        # Sem tsparse o tsdemux lida diretamente com o TS bruto, ignorando o PCR quebrado.
        # Identificado via relay_stderr: streams com >50 erros PPS por sessão são candidatos.
        # tsparse desabilitado para todos: gera timestamps sintéticos baseados no PCR que causam
        # pausas no tsdemux a cada descontinuidade. Sem tsparse o tsdemux lida com o TS bruto
        # diretamente, tolerando PCR com jitter sem tratar cada descontinuidade como novo segmento.
        usar_tsparse = False

        # h264parse habilitado para todos: injeta SPS/PPS antes de cada IDR frame, permitindo
        # ao decoder resincronizar imediatamente após pacotes perdidos ou corrompidos.
        usar_h264parse = True

        cmd = [
            GST_PATH, "-q",
            "udpsrc", f"port={porta}", "reuse=true", "buffer-size=8388608",
            # max-size-buffers alto (era 100) — com 11 relays concorrendo por CPU, qualquer soluço
            # de agendamento faz o relay de FFmpeg (nobuffer/low_delay) entregar dados em rajada;
            # uma fila pequena descarta justamente os dados que o decoder precisaria pra resincronizar
            # rápido, travando o vídeo por vários segundos sem nenhum erro no log (falso alarme de offline).
            "!", "queue", "max-size-buffers=2000", "max-size-time=0", "max-size-bytes=0", "leaky=downstream",
            *(["!", "tsparse", "set-timestamps=true"] if usar_tsparse else []),
            "!", "tsdemux",
            "!", "queue", "max-size-buffers=2000", "leaky=downstream",
            *(["!", "h264parse", "config-interval=-1"] if usar_h264parse else []),
            "!", "decodebin",
            "!", "videoconvert",
            # deinterlace: converte sinal interlaced (1080i/480i — padrão na maioria das
            # afiliadas Globo no Brasil) para progressivo antes de escalar. Sem isso, frames
            # interlaced chegam ao videoscale com as duas fields intercaladas, produzindo
            # "combing" (linhas alternadas de duas fields diferentes) em objetos em movimento
            # — exatamente a "degradação" visível comparado a outro monitor que usa decode
            # com deinterlace nativo. Para streams já progressivos (720p) é no-op.
            "!", "deinterlace", "method=1",
            "!", "videoscale",
            "!", f"video/x-raw,format=BGR,width={largura},height={altura}",
            # sync=true foi testado (pacear pela PTS do tsparse) e piorou — os timestamps que o
            # tsparse calcula não são fiéis ao ritmo real do sinal ao vivo, então o GStreamer
            # ficava "esperando" o momento errado pra liberar cada frame, virando slideshow.
            # sync=false (entrega assim que decodifica) é o que realmente fica fluido aqui.
            "!", "fdsink", "fd=1", "sync=false"
        ]
        print(f"[NOC GSTREAMER UDP] Porta {porta} configurada com TS-Parser Ativo.")

    # stderr vai para arquivo (não DEVNULL) — diagnóstico de falhas reais de decodificação
    # que hoje ficam invisíveis (causa real de praças caindo periodicamente sem explicação).
    log_id = porta if not url_str.startswith(("rtmp://", "http://", "https://")) else "rtmp"

    with open(f"gst_stderr_{log_id}.log", "wb") as stderr_file:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=stderr_file,
            bufsize=largura * altura * 3
        )
    return proc, largura, altura

def salvar_frame_jpeg(stream_id, frame):
    # qualidade 70 (era o default do OpenCV, 95) — medido ao vivo: SSE consumia 27 Mbps PARA UM
    # UNICO espectador, trivial em loopback mas o suficiente para sufocar uma rede local real
    # (especialmente Wi-Fi) e travar a visualizacao numa maquina remota mesmo com a captura local
    # fluida. Numa miniatura de 320x180 a perda de qualidade visual e imperceptivel.
    ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
    if ok:
        with frames_lock:
            frames_jpeg[stream_id] = buffer.tobytes()

def get_frame_jpeg(stream_id):
    with frames_lock:
        return frames_jpeg.get(stream_id)

_placeholder_cache: dict = {}

def gerar_jpeg_placeholder(texto="Aguardando video..."):
    if texto in _placeholder_cache:
        return _placeholder_cache[texto]
    frame = np.zeros((180, 320, 3), dtype=np.uint8)
    cv2.putText(frame, texto, (25, 95), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 165, 255), 1, cv2.LINE_AA)
    ok, buffer = cv2.imencode(".jpg", frame)
    result = buffer.tobytes() if ok else b""
    _placeholder_cache[texto] = result
    return result

def monitorar_stream(stream):
    stream_id = stream["id"]
    iniciar_status_padrao(stream_id)

    pipe               = None
    leitor             = None
    largura            = 320
    altura             = 180
    tamanho_frame      = largura * altura * 3
    ultimo_frame       = None
    ultimo_mov_tempo   = time.time()
    ultimo_frame_tempo = time.time()
    black_inicio       = None
    falhas             = 0
    config_chave_anterior = None

    print(f"[NOC VIDEO] Loop de captura iniciado para {stream_id}")

    while True:
        pipes_video[stream_id] = pipe

        if modo_teste.get(stream_id):
            time.sleep(1)
            continue

        s_config = config_streams.get(stream_id, stream)
        url = s_config.get("url", "")
        porta_config = s_config.get("porta", "")
        protocolo = str(s_config.get("protocolo", "UDP")).upper()

        if not url:
            status_streams[stream_id].update({
                "status": "warning",
                "mensagem": "Sem URL configurada",
                "audios_db": [-60.0, -60.0]
            })
            with frames_lock:
                frames_jpeg[stream_id] = gerar_jpeg_placeholder("Sem URL")
            time.sleep(5)
            continue

        url_str = url.lower()
        is_multi_proto = protocolo in ["RTMP", "HLS", "SRT", "RTP", "YOUTUBE"] or "rtmp" in url_str or "http" in url_str or "srt://" in url_str or "rtp://" in url_str

        config_chave_atual = (url, protocolo, porta_config)

        if config_chave_atual != config_chave_anterior or pipe is None or pipe.poll() is not None:
            config_chave_anterior = config_chave_atual
            
            if pipe:
                try: pipe.kill()
                except: pass
                pipe = None
                leitor = None
                frames_jpeg.pop(stream_id, None)  # limpa frame antigo antes do restart

            try:
                if is_multi_proto:
                    pipe, largura, altura = criar_pipe_gstreamer(url, protocolo, stream_id=stream_id)
                else:
                    relay = iniciar_relay_udp(s_config)
                    pipe, largura, altura = criar_pipe_gstreamer(f"udp://127.0.0.1:{relay['porta_video']}", "UDP", relay["porta_video"], stream_id=stream_id)

                tamanho_frame = largura * altura * 3
                leitor = LeitorContinuo(pipe.stdout, tamanho_frame)
                time.sleep(1)
            except Exception as e:
                status_streams[stream_id].update({
                    "status": "critical",
                    "mensagem": f"Erro de captura: {e}",
                    "tempo_sem_audio": 0,
                    "audios_db": [-60.0, -60.0]
                })
                time.sleep(3)
                continue

        _t_inicio_frame = time.time()
        try:
            # UDP: 3s — discardcorrupt pode descartar rajadas longas que deixam o GStreamer
            # sem dados por 2-3s sem ser queda real de sinal. Era 2s, aumentado para reduzir
            # falsos "offline" durante bursts de pacotes corrompidos.
            # RTMP/HLS: 8s — FFmpeg pode bufferizar; evita bloquear a thread se o servidor travar
            read_timeout = 8.0 if is_multi_proto else 3.0
            raw_frame = leitor.ler(read_timeout)
        except Exception:
            raw_frame = b""

        agora = time.time()

        if len(raw_frame) != tamanho_frame:
            falhas += 1
            # Grace de startup: RTMP pode levar até 3 leituras para entregar o primeiro frame
            if is_multi_proto and falhas < 3 and pipe.poll() is None:
                time.sleep(0.2)
                continue

            # Audio chegando intacto enquanto o vídeo falha é forte sinal de que a fonte/relay
            # estão bem e o soluço é local/transitório no decoder — damos mais tolerância antes
            # de gritar "offline" e antes de reiniciar, em vez de tratar como queda real.
            # Threshold elevado para 15s: áudio pode cair brevemente junto com burst de
            # pacotes corrompidos sem ser falha real — 5s era muito agressivo.
            audio_saudavel = status_streams[stream_id].get("tempo_sem_audio", 999) < 15
            limite_critico  = 12 if audio_saudavel else 6
            limite_reinicio = 20 if audio_saudavel else 10

            # Só declara "offline" depois do limite de falhas consecutivas (evita falso alarme por glitch breve)
            if falhas >= limite_critico:
                tempo_fora = int(agora - ultimo_frame_tempo)
                status_streams[stream_id].update({
                    "status": "critical",
                    "mensagem": "Stream offline / erro captura",
                    "tempo_sem_audio": tempo_fora,
                })
                _iniciar_evento(stream_id, "SEM SINAL")
                with frames_lock:
                    frames_jpeg[stream_id] = gerar_jpeg_placeholder("Sem video")

            # Forca reinicio da pipeline — não espera o decoder GStreamer se "resincronizar" sozinho.
            if falhas >= limite_reinicio or pipe.poll() is not None:
                print(f"[NOC VIDEO] {stream_id} — reiniciando pipeline de captura...")
                try: pipe.kill()
                except Exception: pass
                pipe   = None
                leitor = None
                falhas = 0
                frames_jpeg.pop(stream_id, None)
            time.sleep(0.5)
            continue

        falhas             = 0
        ultimo_frame_tempo = agora

        try:
            frame = np.frombuffer(raw_frame, np.uint8).reshape((altura, largura, 3))
        except Exception:
            time.sleep(0.03)
            continue

        salvar_frame_jpeg(stream_id, frame)

        _encerrar_evento(stream_id, "SEM SINAL")

        brilho = np.mean(frame)
        # BLACK real = frame muito escuro E sem movimento entre frames.
        # Threshold abaixado para 10 (era 15) e adicionada verificação de movimento:
        # cenas escuras com pessoas/objetos em movimento têm pixels mudando mesmo com
        # brilho baixo — isso não é black screen técnico, é conteúdo escuro legítimo.
        tem_movimento_escuro = False
        if brilho < 10 and ultimo_frame is not None:
            _diff = np.mean(cv2.absdiff(frame, ultimo_frame), axis=2)
            tem_movimento_escuro = int(np.count_nonzero(_diff > 8)) >= 5

        if brilho < 10 and not tem_movimento_escuro:
            if black_inicio is None:
                black_inicio = agora
            tempo_black = int(agora - black_inicio)
            if tempo_black >= 5:
                _iniciar_evento(stream_id, "BLACK")
                # Não sobrescreve tempo_sem_audio (o thread de áudio é o único dono desse campo)
                # e inclui "sem audio" na mensagem quando aplicável, para o alarme de mute
                # disparar com o MESMO delay configurado, igual a qualquer outra situação de
                # áudio ausente — sem isso, black+mudo escapava do alarme de mute.
                # Mostra o tempo do problema mais antigo dos dois (preto ou mudo), nao so o do
                # video — senao a mensagem mostra um numero menor que o tempo real do incidente
                # quando o audio caiu ANTES da tela ficar preta, ficando inconsistente com o
                # cronometro da tela (que conta desde o inicio real do problema).
                t_sem_audio_atual = status_streams[stream_id].get("tempo_sem_audio", 0)
                if t_sem_audio_atual >= 15:
                    tempo_problema = max(tempo_black, t_sem_audio_atual)
                    msg_black = f"Black screen detectado ({tempo_problema}s) - sem audio"
                else:
                    msg_black = f"Black screen detectado ({tempo_black}s)"
                status_streams[stream_id].update({
                    "status": "critical",
                    "mensagem": msg_black,
                    "tempo_em_black": tempo_black,
                })
                ultimo_frame = frame.copy()
                time.sleep(0.03)
                continue
        else:
            black_inicio = None
            status_streams[stream_id]["tempo_em_black"] = 0
            _encerrar_evento(stream_id, "BLACK")
            ultimo_mov_tempo = agora  # cena escura com movimento = sinal vivo

        if ultimo_frame is not None:
            diferenca = cv2.absdiff(frame, ultimo_frame)
            # Conta pixels com mudança perceptível em vez de média global do frame inteiro.
            # Câmera fixa + pessoa parada falando = movimento real só na boca/olhos, uma área
            # pequena — a média global dilui isso a quase zero e classifica como freeze.
            # Contar pixels mudados detecta esse movimento localizado; freeze real (frame
            # repetido byte-a-byte) sempre dá zero pixels, qualquer que seja a cena.
            diff_pixel = np.mean(diferenca, axis=2)
            pixels_mudados = int(np.count_nonzero(diff_pixel > 10))
            if pixels_mudados < 5:
                tempo_congelado = int(agora - ultimo_mov_tempo)
                # RTMP/HLS preso há muito tempo: força reconexão (handshake novo) em vez de
                # esperar a fonte se recuperar por conta própria — recupera mais rápido em
                # quedas de rede do lado do contribuinte.
                if is_multi_proto and tempo_congelado >= 45:
                    print(f"[NOC VIDEO] {stream_id} — freeze de {tempo_congelado}s, forcando reconexao...")
                    try: pipe.kill()
                    except Exception: pass
                    pipe = None
                    time.sleep(0.03)
                    continue
                if tempo_congelado >= 20:
                    _iniciar_evento(stream_id, "FREEZE")
                    t_sem_audio_atual = status_streams[stream_id].get("tempo_sem_audio", 0)
                    if t_sem_audio_atual < 15:
                        status_streams[stream_id].update({
                            "status": "warning",
                            "mensagem": f"Imagem estatica - audio normal ({tempo_congelado}s)"
                        })
                    else:
                        # Mostra o tempo do problema mais antigo (video ou audio) — senao a
                        # mensagem mostra um numero menor que o cronometro real da tela quando
                        # o audio caiu ANTES do video congelar.
                        tempo_problema = max(tempo_congelado, t_sem_audio_atual)
                        status_streams[stream_id].update({
                            "status": "warning",
                            "mensagem": f"Freeze detectado ({tempo_problema}s) - sem audio"
                        })
            else:
                ultimo_mov_tempo = agora
                _encerrar_evento(stream_id, "FREEZE")
                t_sem_audio = status_streams[stream_id].get("tempo_sem_audio", 0)
                msg_ok = "Stream normal - sem áudio" if t_sem_audio >= 15 else "Stream normal"
                status_streams[stream_id].update({"status": "ok", "mensagem": msg_ok})
        else:
            _encerrar_evento(stream_id, "FREEZE")
            t_sem_audio = status_streams[stream_id].get("tempo_sem_audio", 0)
            msg_ok = "Stream normal - sem áudio" if t_sem_audio >= 15 else "Stream normal"
            status_streams[stream_id].update({"status": "ok", "mensagem": msg_ok})

        ultimo_frame = frame.copy()
        # Teto de 25fps: mede desde ANTES de leitor.ler() para incluir o tempo de
        # espera por um novo frame. Com GStreamer a 25fps, leitor.ler() já bloqueia
        # ~40ms → _elapsed_total ≥ 0.04s → sleep zero (sem custo extra).
        # Proteção contra qualquer decoder que produza frames sem controle de taxa.
        _elapsed_total = time.time() - _t_inicio_frame
        if _elapsed_total < 0.04:
            time.sleep(0.04 - _elapsed_total)


def calcular_fft(ch, bandas=48):
    if len(ch) == 0:
        return [0.0] * bandas
    ch = ch.astype(np.float32)
    ch = ch - np.mean(ch)
    janela = np.hanning(len(ch))
    sinal = ch * janela
    fft = np.fft.rfft(sinal)
    mag = np.abs(fft)
    mag = mag[2:]
    partes = np.array_split(mag, bandas)
    niveis = []
    for parte in partes:
        valor = np.sqrt(np.mean(parte ** 2))
        db = 20 * np.log10(valor / 32768.0 + 1e-9)
        normalizado = (db + 80) * 1.25
        niveis.append(round(max(2.0, min(100.0, normalizado)), 1))
    return niveis

def normalizar_id(stream_id: str) -> str:
    """
    Remove acentos, espaços e força caixa baixa para garantir que o front-end
    e o backend usem exatamente a mesma chave (ex: 'Rio Verde' -> 'rioverde').
    """
    if not stream_id:
        return ""
    # Remove acentos
    nfkd_form = unicodedata.normalize('NFKD', str(stream_id))
    id_sem_acento = "".join([c for c in nfkd_form if not unicodedata.combining(c)])
    # Remove espaços e força minusculo
    return id_sem_acento.strip().replace(" ", "").lower()

def iniciar_status_padrao(stream_id):
    id_limpo = normalizar_id(stream_id)
    status_streams[id_limpo] = {
        "status": "warning",
        "mensagem": "INICIALIZANDO MONITORAMENTO",
        "tempo_em_black": 0,
        "tempo_sem_audio": 0,
        "audio_robotizado": False,
        "audios_db": [-60.0, -60.0, -60.0, -60.0]
    }

def monitorar_audio(stream):
    # Forçando normalização na entrada da thread
    stream_id = normalizar_id(stream["id"])
    iniciar_status_padrao(stream_id)

    SAMPLE_RATE = 48000
    CHANNELS = 2
    CHUNK_MS = 100
    SAMPLES_CHUNK = int(SAMPLE_RATE * CHANNELS * CHUNK_MS / 1000)
    BYTES_CHUNK = SAMPLES_CHUNK * 2

    pipe = None
    leitor = None
    ultimo_audio_detectado = time.time()  # assume saudavel no boot da thread
    url_atual = ""
    config_chave_anterior = None
    cmd = []

    while True:
        pipes_audio[stream_id] = pipe

        if modo_teste.get(stream_id):
            time.sleep(1)
            continue

        s_config = config_streams.get(stream_id, stream)
        url_original = s_config.get("url", "")
        protocolo = str(s_config.get("protocolo", "UDP")).upper()
        porta_config = s_config.get("porta", "")

        if not url_original:
            if stream_id in status_streams:
                status_streams[stream_id]["audios_db"] = [-60.0, -60.0]
            time.sleep(5)
            continue

        config_chave_atual = (url_original, protocolo, porta_config)
        url_str = url_original.lower()

        # ── PIPELINE DE ÁUDIO: RTMP/HLS lê da URL direto; UDP usa relay local ──
        if protocolo in ["RTMP", "HLS", "SRT", "RTP", "YOUTUBE"] or "rtmp" in url_str or "http" in url_str:
            if url_original != url_atual or config_chave_atual != config_chave_anterior or pipe is None or pipe.poll() is not None:
                url_atual = url_original
                config_chave_anterior = config_chave_atual
                if pipe:
                    try: pipe.kill()
                    except: pass
                    pipe = None
                    leitor = None
                try:
                    # YouTube: a URL da pagina nao toca direto no FFmpeg, precisa resolver
                    # para o manifesto de midia real primeiro (via yt-dlp).
                    url_resolvida = resolve_url(url_original, protocolo)
                    cmd = [
                        FFMPEG_PATH, "-hide_banner", "-loglevel", "error",
                        "-fflags", "nobuffer", "-flags", "low_delay",
                        "-rw_timeout", "5000000",
                        "-i", url_resolvida,
                        "-vn", "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "2", "-f", "s16le", "-"
                    ]
                    pipe = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=BYTES_CHUNK * 4)
                    leitor = LeitorContinuo(pipe.stdout, BYTES_CHUNK)
                    time.sleep(1.0)
                except Exception as e:
                    print(f"[NOC ERRO AUDIO RTMP] {stream_id}: {e}")
                    time.sleep(2)
                    continue
        else:
            # ── UDP LOCAL: PIPELINE FFmpeg VIA RELAY NATIVO ──
            if url_original != url_atual or config_chave_atual != config_chave_anterior or pipe is None or pipe.poll() is not None:
                url_atual = url_original
                config_chave_anterior = config_chave_atual
                if pipe:
                    try: pipe.kill()
                    except: pass
                    pipe = None
                    leitor = None
                try:
                    relay = iniciar_relay_udp(s_config)
                    porta = relay["porta_audio"]
                    cmd = [
                        FFMPEG_PATH, "-hide_banner", "-loglevel", "warning", "-fflags", "nobuffer",
                        "-probesize", "500000", "-analyzeduration", "500000",
                        "-i", f"udp://127.0.0.1:{porta}?reuse=1&fifo_size=8000000&overrun_nonfatal=1&buffer_size=8388608",
                        "-map", "0:a:0?", "-vn", "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "2", "-f", "s16le", "-"
                    ]
                except Exception as e:
                    print(f"[NOC ERRO RELAY UDP] Não foi possível iniciar relay para {stream_id}: {e}")
                    time.sleep(2)
                    continue
                try:
                    pipe = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=BYTES_CHUNK * 4)
                    leitor = LeitorContinuo(pipe.stdout, BYTES_CHUNK)
                    time.sleep(0.5)
                except Exception as e:
                    print(f"[NOC ERRO AUDIO PIPE] Erro ao abrir subprocesso para {stream_id}: {e}")
                    time.sleep(2)
                    continue

        try:
            # leitura com timeout (LeitorContinuo) em vez de pipe.stdout.read() bloqueante —
            # se a fonte parar de enviar dados de verdade, o read() antigo travava pra sempre
            # e o dB exibido ficava CONGELADO no último valor bom, mostrando "áudio normal"
            # mesmo com o sinal caído ha minutos (falso positivo de áudio saudável).
            raw = leitor.ler(2.0) if leitor else b""
        except Exception:
            raw = b""

        if len(raw) < BYTES_CHUNK:
            if pipe:
                try: pipe.kill()
                except: pass
                pipe = None
                leitor = None
            if stream_id in status_streams:
                status_streams[stream_id]["audios_db"] = [-60.0, -60.0]
            time.sleep(1.0)
            continue

        try:
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
            ch_l = samples[0::2]
            ch_r = samples[1::2]

            def rms_db(ch):
                rms = np.sqrt(np.mean(ch ** 2))
                if rms > 0:
                    return float(round(max(-60.0, min(0.0, 20 * np.log10(rms / 32768.0))), 1))
                return -60.0

            db_l = rms_db(ch_l)
            db_r = rms_db(ch_r)
            dbs = [db_l, db_r]
        except Exception:
            dbs = [-60.0, -60.0]

        tem_audio = any(db > -55.0 for db in dbs)  # margem maior: evita falso "sem audio" em trechos quietos
        agora = time.time()

        # tempo_sem_audio = tempo desde a ULTIMA vez que houve audio, nao desde o inicio de uma
        # sequencia de silencio. A versao anterior exigia 3s CONTINUOS de audio para resetar o
        # timer; fala normal tem pausas naturais (respiracao, pontuacao) que nunca somavam 3s
        # ininterruptos, entao o timer nunca resetava e ficava acumulando — causa real dos
        # alarmes falsos de "sem audio" disparando de forma aparentemente repentina.
        if tem_audio:
            ultimo_audio_detectado = agora
        tempo_sem_audio = int(agora - ultimo_audio_detectado)

        if stream_id in status_streams:
            status_streams[stream_id]["audios_db"] = [float(db) for db in dbs]
            status_streams[stream_id]["tempo_sem_audio"] = int(tempo_sem_audio)

            if agora - last_log_time.get(stream_id, 0) > 1.5:
                print(f"[ÁUDIO L/R] {stream_id} | dBs: [{dbs[0]}, {dbs[1]}]")
                last_log_time[stream_id] = agora

        if tempo_sem_audio >= 15:
            _iniciar_evento(stream_id, "MUDO")
        else:
            _encerrar_evento(stream_id, "MUDO")

        time.sleep(0.02)


def iniciar_monitoring_pools(streams):
    for stream in streams:
        config_streams[stream["id"]] = stream

def limpar_processos_orfaos():
    """Mata ffmpeg.exe/gst-launch-1.0.exe deixados por uma queda abrupta anterior (janela
    fechada, crash) — sem isso eles acumulam a cada reinício e disputam porta/CPU com a
    nova instância. Assume que esta máquina é dedicada ao MosaicoNOC."""
    for nome in ("ffmpeg.exe", "gst-launch-1.0.exe"):
        try:
            resultado = subprocess.run(
                ["taskkill", "/F", "/IM", nome],
                capture_output=True, text=True
            )
            if resultado.returncode == 0:
                print(f"[NOC MONITOR] Processos órfãos de {nome} encontrados e finalizados.")
        except Exception:
            pass

def iniciar_monitoramento(streams):
    limpar_processos_orfaos()
    with open("eventos.log", "a", encoding="utf-8") as f:
        f.write(f"\n{'='*60}\n")
        f.write(f"  SERVIDOR INICIADO - {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}\n")
        f.write(f"{'='*60}\n")
    print(f"[NOC MONITOR] Inicializando {len(streams)} praças...")
    iniciar_monitoring_pools(streams)

    def _iniciar_escalonado():
        # Sobe uma praça por vez (relay + GStreamer + áudio) em vez de todas simultâneas.
        # Com 12 praças, isso são ~35 processos (FFmpeg/GStreamer) tentando abrir socket,
        # alocar buffer e negociar pipeline ao mesmo tempo — disputa de CPU/memória nesse
        # instante inicial fazia metade das praças cair em loop de reinício logo no boot.
        for stream in streams:
            threading.Thread(target=monitorar_stream, args=(stream,), daemon=True).start()
            threading.Thread(target=monitorar_audio,  args=(stream,), daemon=True).start()
            time.sleep(0.8)

    threading.Thread(target=_iniciar_escalonado, daemon=True).start()

def parar_tudo():
    """Mata todo processo filho (relay/captura de vídeo/captura de áudio) — chamado no shutdown
    para evitar ffmpeg/gstreamer zumbis segurando portas UDP na próxima inicialização."""
    with relays_lock:
        for info in relays.values():
            try: info["proc"].kill()
            except Exception: pass
        relays.clear()
    for pipe in list(pipes_video.values()):
        if pipe:
            try: pipe.kill()
            except Exception: pass
    for pipe in list(pipes_audio.values()):
        if pipe:
            try: pipe.kill()
            except Exception: pass