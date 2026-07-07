# -*- coding: utf-8 -*-
"""Gera o Manual de Instalação do MosaicoNOC em PDF."""

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle,
    ListFlowable, ListItem, HRFlowable, KeepTogether
)
from reportlab.platypus.flowables import Flowable
from reportlab.lib.enums import TA_CENTER, TA_LEFT

AZUL_ESCURO   = colors.HexColor("#0f1728")
AZUL_DESTAQUE = colors.HexColor("#1d4ed8")
LARANJA       = colors.HexColor("#f59e0b")
VERDE         = colors.HexColor("#16a34a")
VERMELHO      = colors.HexColor("#dc2626")
CINZA_TEXTO   = colors.HexColor("#1f2937")
CINZA_CLARO   = colors.HexColor("#f3f4f6")

styles = getSampleStyleSheet()

styles.add(ParagraphStyle(
    name="TituloCapa", fontName="Helvetica-Bold", fontSize=28, leading=34,
    textColor=AZUL_ESCURO, alignment=TA_CENTER, spaceAfter=10
))
styles.add(ParagraphStyle(
    name="SubtituloCapa", fontName="Helvetica", fontSize=14, leading=18,
    textColor=colors.HexColor("#4b5563"), alignment=TA_CENTER, spaceAfter=4
))
styles.add(ParagraphStyle(
    name="TituloSecao", fontName="Helvetica-Bold", fontSize=17, leading=22,
    textColor=colors.white, spaceBefore=0, spaceAfter=0,
    backColor=AZUL_ESCURO, borderPadding=(8, 10, 8, 10)
))
styles.add(ParagraphStyle(
    name="Corpo", fontName="Helvetica", fontSize=10.5, leading=15.5,
    textColor=CINZA_TEXTO, spaceAfter=8, alignment=TA_LEFT
))
styles.add(ParagraphStyle(
    name="Passo", fontName="Helvetica-Bold", fontSize=11, leading=16,
    textColor=AZUL_ESCURO, spaceBefore=10, spaceAfter=4
))
styles.add(ParagraphStyle(
    name="PassoTexto", fontName="Helvetica", fontSize=10.5, leading=15.5,
    textColor=CINZA_TEXTO, spaceAfter=6, leftIndent=14
))
styles.add(ParagraphStyle(
    name="Codigo", fontName="Courier", fontSize=10, leading=14,
    textColor=colors.white, backColor=AZUL_ESCURO,
    borderPadding=(8, 10, 8, 10), spaceBefore=4, spaceAfter=10
))
styles.add(ParagraphStyle(
    name="Dica", fontName="Helvetica", fontSize=10, leading=14.5,
    textColor=colors.HexColor("#92400e"), backColor=colors.HexColor("#fef3c7"),
    borderPadding=(8, 10, 8, 10), spaceBefore=4, spaceAfter=12, leftIndent=2
))
styles.add(ParagraphStyle(
    name="Atencao", fontName="Helvetica", fontSize=10, leading=14.5,
    textColor=colors.HexColor("#7f1d1d"), backColor=colors.HexColor("#fee2e2"),
    borderPadding=(8, 10, 8, 10), spaceBefore=4, spaceAfter=12, leftIndent=2
))
styles.add(ParagraphStyle(
    name="RodapeIndice", fontName="Helvetica", fontSize=10.5, leading=18,
    textColor=AZUL_DESTAQUE
))

story = []

# ============================================================ CAPA
story.append(Spacer(1, 5 * cm))
story.append(Paragraph("MosaicoNOC", styles["TituloCapa"]))
story.append(Paragraph("Manual de Instalação", styles["SubtituloCapa"]))
story.append(Paragraph("Guia passo a passo para instalar o sistema em um computador novo", styles["SubtituloCapa"]))
story.append(Spacer(1, 1 * cm))
story.append(HRFlowable(width="40%", thickness=2, color=LARANJA, hAlign="CENTER"))
story.append(Spacer(1, 1 * cm))
story.append(Paragraph(
    "Este manual foi escrito para quem nunca instalou um sistema assim antes. "
    "Siga os passos na ordem, um de cada vez, sem pular nenhum.",
    ParagraphStyle(name="ce", parent=styles["Corpo"], alignment=TA_CENTER, fontSize=11)
))
story.append(PageBreak())

# ============================================================ SUMÁRIO
story.append(Paragraph("Sumário", styles["TituloSecao"]))
story.append(Spacer(1, 0.5 * cm))
indice = [
    "1. O que você vai precisar",
    "2. Instalação automática (recomendado)",
    "3. Testando se funcionou",
    "4. Mudando o endereço das praças (se necessário)",
    "5. Problemas comuns e o que fazer",
    "Apêndice — Instalação manual, passo a passo (alternativa)",
]
for item in indice:
    story.append(Paragraph(item, styles["RodapeIndice"]))
story.append(PageBreak())

def secao(numero_titulo):
    story.append(Paragraph(numero_titulo, styles["TituloSecao"]))
    story.append(Spacer(1, 0.4 * cm))

def passo(titulo, texto):
    story.append(Paragraph(titulo, styles["Passo"]))
    story.append(Paragraph(texto, styles["PassoTexto"]))

def codigo(texto):
    story.append(Paragraph(texto.replace("\n", "<br/>"), styles["Codigo"]))

def dica(texto):
    story.append(Paragraph("<b>DICA:</b> " + texto, styles["Dica"]))

def atencao(texto):
    story.append(Paragraph("<b>ATENÇÃO:</b> " + texto, styles["Atencao"]))

# ============================================================ 1. O QUE VOCÊ VAI PRECISAR
secao("1. O que você vai precisar")
story.append(Paragraph(
    "Antes de começar, confirme estes três pontos. Se algum deles não estiver certo, "
    "pare e resolva antes de seguir para os próximos passos.",
    styles["Corpo"]
))

dados_necessarios = [
    ["Internet funcionando", "Você vai baixar três programas pela internet."],
    ["Computador na rede certa", "O computador novo precisa estar ligado na mesma rede "
     "que envia os sinais de vídeo (a mesma rede onde estão as câmeras/transmissores)."],
    ["Acesso de administrador", "Você precisa conseguir instalar programas neste computador "
     "(às vezes chamado de \"conta de administrador\" do Windows)."],
    ["A pasta do sistema", "A pasta inteira do MosaicoNOC, copiada de algum lugar "
     "(pendrive, link de download, ou outro computador) — ela contém todos os arquivos do programa."],
]
tabela = Table(
    [[Paragraph(f"<b>{a}</b>", styles["Corpo"]), Paragraph(b, styles["Corpo"])] for a, b in dados_necessarios],
    colWidths=[5 * cm, 11.3 * cm]
)
tabela.setStyle(TableStyle([
    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d1d5db")),
    ("BACKGROUND", (0, 0), (0, -1), CINZA_CLARO),
    ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ("TOPPADDING", (0, 0), (-1, -1), 8),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
]))
story.append(tabela)
story.append(PageBreak())

# ============================================================ 2. INSTALAÇÃO AUTOMÁTICA
secao("2. Instalação automática (recomendado)")
story.append(Paragraph(
    "O MosaicoNOC tem um instalador automático que baixa e instala o Python e o FFmpeg "
    "sozinho, sem precisar clicar em nada. Só uma parte (o GStreamer) precisa de alguns "
    "cliques manuais — não existe uma forma segura de pular essa parte.",
    styles["Corpo"]
))

passo("Passo 2.1 — Copie a pasta inteira",
      "Copie a pasta inteira do MosaicoNOC (todos os arquivos juntos, sem tirar nada) para "
      "este computador. Pode ser pelo pendrive, por um link de compartilhamento, ou copiando "
      "de outro computador pela rede. Coloque em um lugar fácil de achar depois, como a "
      "Área de Trabalho.")

dica("Não importa o nome exato da pasta nem o usuário do Windows — o sistema "
     "encontra os arquivos sozinho a partir de onde a pasta estiver.")

passo("Passo 2.2 — Execute o instalador",
      "Abra a pasta, encontre o arquivo chamado \"instalar_tudo.ps1\", clique com o botão "
      "direito nele e escolha \"Executar com PowerShell\".")

atencao(
    "Se aparecer uma tela azul perguntando sobre política de execução, digite a letra "
    "<b>S</b> (de \"Sim\") e aperte Enter."
)

passo("Passo 2.3 — Acompanhe o progresso",
      "Uma janela preta vai abrir mostrando o progresso. O instalador verifica e instala, "
      "em ordem: Python, FFmpeg, GStreamer, e por último os componentes do MosaicoNOC. "
      "Cada etapa mostra \"[OK]\" quando terminar.")

atencao(
    "Quando chegar na etapa do GStreamer, um instalador novo vai abrir na tela. Esse é o "
    "único momento que precisa de você: clique em \"Next\" algumas vezes, quando perguntar "
    "o tipo de instalação <b>escolha \"Complete\" (NÃO escolha \"Typical\")</b>, clique em "
    "\"Install\", espere terminar, e clique em \"Finish\". Depois disso a janela preta do "
    "instalador continua sozinha até o fim."
)

passo("Passo 2.4 — Aguarde a confirmação final",
      "Quando aparecer a mensagem \"INSTALAÇÃO CONCLUÍDA\", está tudo pronto. O MosaicoNOC já "
      "vai iniciar automaticamente nas próximas vezes que o computador for ligado.")

dica(
    "Se algum passo falhar (por exemplo, por falta de internet no meio do download), "
    "basta resolver o problema indicado na mensagem e executar o arquivo "
    "\"instalar_tudo.ps1\" de novo — ele pula automaticamente o que já estiver instalado "
    "e continua de onde parou."
)
story.append(PageBreak())

# ============================================================ 3. TESTAR
secao("3. Testando se funcionou")
story.append(Paragraph(
    "Vamos confirmar que tudo está funcionando corretamente.",
    styles["Corpo"]
))

passo("Passo 3.1 — Espere um pouco",
      "Depois de ligar o sistema (seja pelo atalho automático ou pelo arquivo .bat), espere "
      "uns 30 segundos antes de testar — as praças levam um tempinho para se conectar.")

passo("Passo 3.2 — Abra o navegador",
      "Abra o navegador de internet neste mesmo computador e digite o endereço abaixo:")
codigo("http://localhost:8000")

story.append(Paragraph(
    "Deve aparecer a tela do MosaicoNOC com os quadros de cada praça. Algumas podem mostrar "
    "\"Aguardando vídeo...\" nos primeiros segundos — isso é normal enquanto conectam.",
    styles["PassoTexto"]
))

passo("Passo 3.3 — Acessando de outro computador",
      "Se quiser ver o painel a partir de outro computador na mesma rede, descubra o número "
      "do IP deste computador (pergunte a quem configurou a rede, ou peça ajuda para rodar o "
      "comando \"ipconfig\" no terminal) e digite no navegador do outro computador:")
codigo("http://NUMERO-DO-IP:8000")

story.append(PageBreak())

# ============================================================ 9. MUDAR IP DAS PRAÇAS
secao("4. Mudando o endereço das praças (se necessário)")
story.append(Paragraph(
    "Cada praça (cidade) tem um endereço configurado dizendo de onde vem o sinal de vídeo. "
    "Se o computador novo está numa rede diferente da antiga, esses endereços podem precisar "
    "ser atualizados.",
    styles["Corpo"]
))

passo("Passo 4.1 — Localize o ícone de engrenagem",
      "Na tela principal do MosaicoNOC, cada praça tem um pequeno ícone de engrenagem "
      "no canto do quadro. Clique nele.")

passo("Passo 4.2 — Edite o endereço",
      "Vai abrir um pequeno painel com um campo chamado \"Endereço / IP\". Apague o que "
      "estiver escrito e digite o novo endereço, mantendo o mesmo formato, por exemplo:")
codigo("udp://10.60.21.50:10021")

story.append(Paragraph(
    "Só o número do IP (a primeira parte) deve mudar — o número depois dos dois pontos "
    "(a porta) deve continuar igual ao que estava, é diferente para cada praça.",
    styles["PassoTexto"]
))

passo("Passo 4.3 — Salve",
      "Clique no botão \"Salvar\". A praça deve atualizar sozinha em poucos segundos, "
      "sem precisar reiniciar nada.")

dica("Repita esse processo para cada praça que precisar de um endereço novo. "
     "Praças que já estiverem funcionando corretamente não precisam ser alteradas.")
story.append(PageBreak())

# ============================================================ 10. PROBLEMAS COMUNS
secao("5. Problemas comuns e o que fazer")

problemas = [
    ("Uma praça fica sempre escrita \"Stream offline\" ou \"Sem vídeo\"",
     "Confirme se o endereço (IP) dela está correto (veja a Seção 4). Se estiver certo, "
     "pode ser uma instabilidade momentânea na rede de origem — espere alguns minutos. "
     "Se continuar por muito tempo, pode ser que o sinal realmente esteja fora do ar na fonte."),
    ("A tela inteira não abre / o navegador não conecta",
     "Confirme se o computador está ligado e se já passou pelo menos 1 minuto desde que "
     "foi ligado. Tente o endereço http://localhost:8000 direto no mesmo computador antes "
     "de tentar de outro computador da rede."),
    ("O som de alguma praça não funciona",
     "Clique no botão \"Ativar som\" no quadro daquela praça — a maioria dos navegadores "
     "bloqueia áudio automático até alguém clicar em algo na página pelo menos uma vez."),
    ("Apareceu uma faixa vermelha no topo da página pedindo para clicar",
     "Isso é normal e intencional — clique em qualquer lugar da página uma vez para liberar "
     "o som dos alarmes. A faixa desaparece depois do primeiro clique."),
]
for titulo, texto in problemas:
    story.append(KeepTogether([
        Paragraph("P: " + titulo, styles["Passo"]),
        Paragraph(texto, styles["PassoTexto"]),
    ]))

story.append(Spacer(1, 0.6 * cm))
story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#d1d5db")))
story.append(Spacer(1, 0.4 * cm))
story.append(Paragraph(
    "Se nenhuma dessas soluções resolver, anote exatamente a mensagem de erro que apareceu "
    "na tela (ou tire uma foto) antes de pedir ajuda — isso agiliza muito encontrar a causa.",
    styles["Corpo"]
))
story.append(PageBreak())

# ============================================================ APÊNDICE — MANUAL
secao("Apêndice — Instalação manual, passo a passo")
story.append(Paragraph(
    "Use estas instruções só se o instalador automático (Seção 2) não funcionar, ou se "
    "preferir instalar cada programa você mesmo, com mais controle sobre cada passo.",
    styles["Corpo"]
))

passo("A.1 — Instalando o Python",
      "O Python é a linguagem de programação que faz o MosaicoNOC funcionar.")
story.append(Paragraph(
    "Acesse o endereço abaixo, clique no botão amarelo \"Download Python 3.x.x\", e abra "
    "o arquivo baixado.", styles["PassoTexto"]))
codigo("https://www.python.org/downloads/")
atencao(
    "Na primeira tela do instalador, marque a caixinha \"Add python.exe to PATH\" "
    "no rodapé da janela <b>antes</b> de continuar. Esse é o passo mais importante — "
    "se esquecer, o programa não vai funcionar depois."
)
story.append(Paragraph(
    "Depois de marcar a caixinha, clique em \"Install Now\" e espere terminar.",
    styles["PassoTexto"]
))

passo("A.2 — Instalando o GStreamer",
      "O GStreamer é o programa responsável por capturar e processar o sinal de vídeo das praças.")
story.append(Paragraph(
    "Acesse o endereço abaixo e baixe o instalador para Windows, versão de 64 bits "
    "(\"MSVC 64-bit\" ou \"x86_64\").", styles["PassoTexto"]))
codigo("https://gstreamer.freedesktop.org/download/")
atencao(
    "Quando a tela perguntar o tipo de instalação, vão aparecer opções como \"Typical\", "
    "\"Complete\" e \"Custom\". <b>Escolha \"Complete\".</b> A instalação \"Typical\" não "
    "inclui tudo que o MosaicoNOC precisa para funcionar."
)
story.append(Paragraph(
    "Clique em \"Install\" e espere terminar (pode levar de 5 a 10 minutos).",
    styles["PassoTexto"]
))

passo("A.3 — Instalando o FFmpeg",
      "O FFmpeg processa o áudio e ajuda a transmitir o vídeo para o navegador. Não tem "
      "instalador — vem em um arquivo compactado que só precisa ser extraído.")
story.append(Paragraph("Acesse o endereço abaixo e baixe o arquivo \"ffmpeg-release-essentials.zip\":",
      styles["PassoTexto"]))
codigo("https://www.gyan.dev/ffmpeg/builds/")
story.append(Paragraph(
    "Clique com o botão direito no arquivo baixado, escolha \"Extrair tudo...\", e quando "
    "perguntar onde extrair, digite exatamente:", styles["PassoTexto"]))
codigo("C:\\ffmpeg")

passo("A.4 — Copiando a pasta do sistema",
      "Copie a pasta inteira do MosaicoNOC para este computador (pendrive, link de "
      "compartilhamento, ou pela rede) e coloque em um lugar fácil de achar, como a Área "
      "de Trabalho.")

passo("A.5 — Instalando os componentes do programa",
      "Abra a pasta do MosaicoNOC, clique com o botão direito em um espaço vazio e escolha "
      "\"Abrir no Terminal\" (ou \"Abrir janela do PowerShell aqui\"). Digite:")
codigo("pip install -r requirements.txt")
atencao(
    "Se aparecer erro mencionando \"pip\" não reconhecido, volte ao passo A.1 e confirme "
    "que marcou a caixinha \"Add python.exe to PATH\" durante a instalação do Python."
)

passo("A.6 — Configurando o início automático",
      "Ainda no mesmo terminal, digite:")
codigo("powershell -ExecutionPolicy Bypass -File instalar_autostart.ps1")
story.append(Paragraph(
    "A partir da próxima vez que o computador ligar, o MosaicoNOC já vai subir sozinho. "
    "Para ligar agora sem reiniciar, dê duplo-clique em \"iniciar_mosaiconoc.bat\".",
    styles["PassoTexto"]
))

# ============================================================ GERAR
doc = SimpleDocTemplate(
    "Manual_Instalacao_MosaicoNOC.pdf",
    pagesize=A4,
    leftMargin=2 * cm, rightMargin=2 * cm,
    topMargin=1.8 * cm, bottomMargin=1.8 * cm,
    title="Manual de Instalação - MosaicoNOC",
    author="MosaicoNOC"
)
doc.build(story)
print("PDF gerado com sucesso.")
