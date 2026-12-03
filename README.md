# PhysicFlix 2

Acervo de mídias físicas (DVD e Blu-ray) com interface de streaming, perfis locais e integração com o TMDB.

## Baixar e instalar (para quem só quer usar)

Baixe o `PhysicFlix-Setup-x.y.z.exe` na página **Releases** do repositório e instale. Não pede administrador. Na instalação, deixe marcado "Baixar as ferramentas de disco" para o app já vir pronto para extrair e criar discos.

Também há o `PhysicFlix-Portable-x.y.z.zip`: descompacte onde quiser. Acervo e ferramentas ficam dentro da própria pasta.

Para gerar o instalador você mesmo (`build.bat`) ou pelo GitHub Actions, veja [COMO_PUBLICAR_NO_GITHUB.md](COMO_PUBLICAR_NO_GITHUB.md).

## Rodar pelo código-fonte (Windows)

1. Dê dois cliques em `instalar.bat`. Ele:
   - instala o Python pelo winget se ele não existir (pergunta antes);
   - instala as bibliotecas do Python (`pywebview`, `Pillow`);
   - baixa as ferramentas de disco para a pasta `tools/` (veja abaixo).
2. Dê dois cliques em `run.bat` (ou `python app.py`). Sem pywebview, `python app.py --browser` abre no navegador.

Para tocar, instale o VLC (videolan.org).

### Ferramentas instaladas automaticamente

Os **Primeiros passos**, `instalar.bat` ou **Configurações › Programas › Instalar o que falta** baixam e guardam em `tools/`:

| Pacote | Versão fixa | De onde vem | Para quê | Licença |
|---|---|---|---|---|
| ffmpeg + ffprobe | 8.0 (build full) | GitHub GyanD/codexffmpeg (o build indicado no ffmpeg.org) | extração e criador | GPLv3 |
| DVDStyler (só dvdauthor, spumux, mkisofs e DLLs) | 3.0.3 zip | SourceForge oficial do DVDStyler | criador de DVD e ISO | GPLv2 |
| tsMuxeR | 2.7.0 | GitHub justdan96/tsMuxer | criador de Blu-ray | Apache 2.0 |
| VLC (portátil) | a mais nova da série 3 | download.videolan.org (zip oficial + .sha256 da VideoLAN) | tocar discos e arquivos | GPLv2 |

- Cada download é conferido por SHA-256 antes de extrair. O DVDStyler tem o hash fixado no código. Para os pacotes do GitHub vale o hash publicado pelo GitHub para aquele arquivo daquela versão. Se nenhum dos dois existir, a instalação recusa.
- Nada é instalado no Windows, nada pede administrador e o PATH não é alterado. Para desinstalar, apague a pasta `tools/<pacote>`.
- **Para quem distribui (importante):** antes de mandar o PhysicFlix para outras pessoas, rode `python -m physicflix.setup_tools --pin` uma vez no seu PC e inclua o `tools/pinned.json` no pacote. Ele fixa a versão e o SHA-256 de cada ferramenta, e todo mundo passa a conferir contra esses valores. Isso é necessário porque releases antigas do GitHub podem não ter hash publicado, e sem hash a instalação recusa.
- **Licenças:** como cada usuário baixa as ferramentas direto das fontes oficiais, o pacote do PhysicFlix não redistribui nada. Se você preferir mandar o zip já com a pasta `tools/` cheia, inclua os arquivos de licença que vêm junto (LICENSE/COPYING) e um link para o código-fonte de cada ferramenta, como a GPL pede.

## Primeira abertura

Na primeira vez abre o assistente **Primeiros passos** (dá para refazer em Configurações ou na aba Configurações do Big Picture):
programas (VLC e ferramentas de disco), chave do TMDB (com teste), pastas de filmes (inclusive de outro HD ou de outro PC da rede),
compartilhamento na rede, abrir direto no Big Picture / em tela cheia e atualizações.

- Se a pasta antiga `PhysicFlix` (com `acervo.db`) estiver ao lado desta, ou se esta pasta estiver dentro dela, o acervo é importado sozinho a partir de uma cópia. O arquivo original nunca é alterado.
- A chave do TMDB do `config.json` antigo também é aproveitada.
- O primeiro perfil criado herda o histórico antigo (assistidos, episódios, Minha lista).
- Os dados ficam em `data/` (banco `physicflix.db` e `config.json`).

## Filmes locais

Coloque vídeos na pasta `filmes/` (ou adicione outras pastas em Configurações).
Nomes reconhecidos: `Matrix (1999).mkv`, `Clube.da.Luta.1999.1080p.mkv`, `Dark S01E03.mkv`,
`Série/Temporada 1/Série 1x03.mkv`, pastas com `VIDEO_TS`/`BDMV` e `.iso`.
Arquivos com nome estranho podem ser corrigidos no lápis ao lado do arquivo.

## Big Picture (controle)

Botão de controle na barra superior, ou Start no controle. Funciona com controles
padrão (Xbox/PlayStation via Windows) e com o teclado:

| Controle | Teclado | Ação |
|---|---|---|
| Direcional / analógico | Setas | Navegar |
| A | Enter | Selecionar / tocar |
| B | Esc | Voltar / sair |
| Y | L | Minha lista |
| X | W | Assistido |
| LB / RB | Q / E | Trocar de seção |
| Start | | Entrar e sair do Big Picture |

Fora do Big Picture o controle também move o foco entre botões e cartões. **F11** liga/desliga a tela cheia em qualquer tela.

A última aba do Big Picture é **Configurações**, toda pelo controle (↑↓ escolhe, A ativa, ◀ ▶ liga/desliga): tela cheia,
abrir direto no Big Picture, procurar discos e pastas, instalar programas, compartilhar a pasta Filmes na rede,
atualizações, Primeiros passos, trocar de perfil, sair do Big Picture e fechar o PhysicFlix.

## Filmes na rede

Em **Configurações › Rede** (ou nos Primeiros passos) marque as pastas e clique em **Compartilhar na rede**. O Windows pede
administrador uma vez. O PhysicFlix cria um compartilhamento para cada pasta (`\\SEU-PC\PhysicFlix-Filmes` para a pasta Filmes,
`\\SEU-PC\PhysicFlix-<nome>` para pastas de outros HDs), com acesso só para a sua conta do Windows (só leitura ou leitura e escrita),
e libera a porta 445 no firewall **só em rede Privada e só para a rede local**. No outro PC, digite o endereço no Explorador e entre
com o usuário e a senha deste PC (conta Microsoft: e-mail e senha dela). Para usar filmes de outro PC, adicione `\\OUTRO-PC\Pasta`
nas pastas de filmes. Se o outro PC estiver desligado, os filmes dele continuam no acervo e voltam a tocar quando ele ligar.

## Atualizações automáticas

A versão instalada confere os Releases do GitHub ao abrir e a cada 6 horas, baixa o instalador novo e confere o SHA-256 publicado
pelo GitHub. A instalação só acontece quando você manda (Configurações › Atualizações ou Big Picture › Configurações): o PhysicFlix
fecha, o instalador roda em silêncio e o app reabre sozinho. Versões de teste (pre-release) só com a opção ligada. A versão portátil e a
que roda pelo código só avisam.

## Extrair discos (dumper)

Com o disco no drive, abra a obra e clique no ícone de extrair do disco, ou use **Discos › Extrair**.

- **Títulos em MKV:** escolha os títulos (o app sugere o filme principal ou os episódios). Cada título vira um `.mkv` com capítulos, todos os áudios e legendas e os idiomas marcados, sem recompressão. Os arquivos entram no acervo ligados ao disco, numerados como episódios se você quiser.
- **Imagem ISO:** cópia fiel do disco, setor a setor, com `.sha256` e `relatorio_dump.json` (setores ilegíveis são tentados 3 vezes e registrados). É o modo pensado para preservação.
- **Cópia da pasta:** copia `VIDEO_TS` ou `BDMV` como está no disco.

Há dois motores:

- **Motor PhysicFlix:** lê a estrutura do disco por conta própria (IFO do DVD, playlists MPLS do Blu-ray) e usa o ffmpeg para gravar o MKV.
  - DVD sem proteção: lê as células direto dos VOBs.
  - Blu-ray sem AACS: junta os clipes `.m2ts` da playlist.
  - DVD com CSS: precisa de um ffmpeg 7+ com `dvdvideo` e da **libdvdcss** instalada por você.
  - Blu-ray com AACS: precisa de um ffmpeg com **libbluray**, da **libaacs** e da sua própria base de chaves (`KEYDB.cfg`).
- **MakeMKV:** usa o `makemkvcon` que você já tem instalado.

O PhysicFlix não quebra proteção de cópia por conta própria. Para discos protegidos, ele depende de bibliotecas que você instala (libdvdcss, libaacs) ou do MakeMKV.

Ferramentas: coloque o ffmpeg na pasta `tools/` do app ou indique a pasta em **Configurações › Ferramentas**. No Windows, os builds "full" do ffmpeg (gyan.dev) já trazem dvdvideo e libbluray.

## Criar discos (DVD e Blu-ray)

Aba **Criar**. Junte vídeos (do PC ou do acervo), escolha o tipo de disco e um template de menu, e o PhysicFlix monta tudo.

- **DVD (DVD-5 ou DVD-9, NTSC ou PAL, 16:9 ou 4:3):**
  - converte para MPEG-2 com a taxa de bits que faz tudo caber no disco, mantendo os áudios escolhidos (com idioma) e, se quiser, gravando uma legenda na imagem;
  - capítulos do próprio arquivo ou a cada N minutos;
  - menu principal (Reproduzir tudo, um botão por vídeo, Cenas) e menus de cenas com miniaturas, 6 por página;
  - 6 templates próprios: Aurora, Cinema, Clássico, Minimal, Neon e Pôster. O fundo pode ser a arte da obra (TMDB), uma imagem sua ou o gradiente do template;
  - menu animado opcional (trecho do vídeo desfocado ao fundo) e música opcional;
  - prévia ao vivo: as setas do teclado sobre a prévia mostram o destaque dos botões, como no controle remoto;
  - gera a pasta `VIDEO_TS` e, se marcado, a ISO pronta para gravar (botão direito na ISO › Gravar imagem de disco).
- **Blu-ray (BD-25 ou BD-50):** sem menu interativo. Toca direto, todos os vídeos em sequência, com capítulos. Se os vídeos já forem H.264 compatível, o vídeo é copiado sem perda; senão é convertido. Gera `BDMV` e ISO UDF 2.50.

Ferramentas (todas abertas/gratuitas): o `instalar.bat` já baixa tudo. Para instalar à mão, coloque-as na pasta `tools/` ou indique-as em Configurações › Ferramentas:

| Para | Precisa de |
|---|---|
| DVD | ffmpeg + ffprobe, dvdauthor, spumux (o DVDStyler instalado já traz os dois; o PhysicFlix acha sozinho) |
| ISO do DVD | mkisofs (vem com o DVDStyler), genisoimage ou xorriso |
| Blu-ray | ffmpeg + ffprobe, tsMuxeR |

O disco criado entra no acervo ligado à obra escolhida em "Obra do acervo".

## Estrutura

```
app.py                 janela (pywebview) + servidor local
PhysicFlix.spec        receita do PyInstaller (gera o .exe)
installer/             instalador (Inno Setup)
.github/workflows/     build automático no GitHub
build.bat              gera exe + instalador + portátil no seu PC
VERSION                número da versão
physicflix/
  config.py            caminhos e configurações
  db.py                esquema SQLite
  legacy.py            importação do acervo da versão 1
  library.py           obras, discos, arquivos, perfis, dados por perfil
  scanner.py           drives ópticos (rótulo, serial, DVD/Blu-ray)
  naming.py            palpites de série/temporada/disco e nomes de arquivo
  tmdb.py              TMDB em pt-BR
  player.py            VLC com retomada e progresso
  localfiles.py        varredura das pastas de filmes locais
  tools.py             localiza ffmpeg, MakeMKV, dvdauthor, tsMuxeR…
  setup_tools.py       instalador automático do VLC e das ferramentas (SHA-256)
  updater.py           atualizações pelos Releases do GitHub
  network.py           compartilhar pastas de filmes na rede (SMB + firewall)
  winutil.py           pedido de administrador (UAC), PowerShell, abrir links
  fullscreen.py        mantém a tela cheia cobrindo o monitor
  dump/                dumper: dvd.py (IFO), bluray.py (MPLS), ripper.py, makemkv.py
  author/              criador: templates.py (menus), dvd.py, bluray.py, creator.py
  api.py / server.py   API usada pela interface
web/                   interface (HTML/CSS/JS, sem build)
filmes/                pasta de filmes locais
```

## Fases

1. Núcleo, perfis, migração, catálogo, TMDB e interface nova ✔
2. Big Picture com controle, pastas de filmes locais, listas e notas ✔
3. Dumper próprio de discos (com MakeMKV como alternativa) ✔
4. Criador de DVD/Blu-ray com templates de menu ✔
