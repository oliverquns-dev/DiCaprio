# Instalação do MosaicoNOC em uma máquina nova

Pré-requisito: a máquina nova precisa alcançar a mesma rede de origem dos sinais
(10.10.2.92 e stream.ojc.com.br) — sem isso os streams não vão funcionar mesmo com tudo instalado certo.

## 1. Instalar dependências de sistema

| Software | Versão usada | Onde baixar |
|---|---|---|
| Python | 3.14.0 (qualquer 3.10+ funciona) | https://www.python.org/downloads/ — marque "Add python.exe to PATH" no instalador |
| GStreamer | 1.28.3, build `msvc_x86_64` | https://gstreamer.freedesktop.org/download/ — instale o pacote **runtime "Complete"** (não o mínimo), senão faltam plugins como `tsdemux`/`tsparse` |
| FFmpeg | 8.1.1 essentials build | https://www.gyan.dev/ffmpeg/builds/ — baixe o "essentials" build, extraia para `C:\ffmpeg\` |

Depois de instalar, adicione ao PATH do sistema (ou deixe nos caminhos padrão que o
código já procura automaticamente):
- `gst-launch-1.0.exe` — procurado no PATH, senão cai para `C:\Program Files\gstreamer\1.0\msvc_x86_64\bin\`
- `ffmpeg.exe` — procurado no PATH, senão cai para `C:\ffmpeg\ffmpeg-8.1.1\bin\` ou `C:\ffmpeg\bin\`
- `python.exe` — precisa estar no PATH (o instalador do Python faz isso se marcar a opção)

## 2. Copiar o projeto

Copie a pasta inteira (`MK MosaicoNOC_V7.1` ou como for renomeada) para a máquina nova.
Não precisa ser no mesmo caminho/usuário — todos os scripts usam caminho relativo à
própria pasta.

## 3. Instalar dependências Python

Abra um terminal na pasta do projeto e rode:

```
pip install -r requirements.txt
```

## 4. Configurar início automático

Na pasta do projeto, rode (não precisa de administrador):

```
powershell -ExecutionPolicy Bypass -File instalar_autostart.ps1
```

Isso cria um atalho na pasta Startup do usuário atual. O MosaicoNOC vai iniciar
automaticamente a partir do próximo login, com auto-restart caso o processo caia
(gerenciado pelo `watchdog.ps1`).

Para iniciar manualmente sem reiniciar a sessão, dê duplo-clique em `iniciar_mosaiconoc.bat`.

## 5. Verificar

- Acesse `http://localhost:8000` no navegador da própria máquina, ou
  `http://<ip-da-maquina>:8000` de outra máquina na mesma rede.
- Confirme que as praças mostram vídeo/áudio reais (não "Aguardando vídeo...").
- O log fica em `watchdog.log`, na pasta do projeto.

## O que NÃO muda entre máquinas

`streams.json` (URLs/portas das praças) não precisa de alteração desde que a máquina
nova esteja na mesma rede que recebe os sinais UDP/RTMP — os IPs de origem (10.10.2.92,
stream.ojc.com.br) continuam os mesmos.
