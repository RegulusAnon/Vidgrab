<div align="center">

# 🎬 VidGrab

**Baixe vídeos de praticamente qualquer site — interface web moderna + linha de comando.**
YouTube · Instagram · TikTok · X/Twitter · Facebook · Reddit · Twitch · Vimeo · Dailymotion · e mais de 1.800 sites via [yt-dlp](https://github.com/yt-dlp/yt-dlp) e [gallery-dl](https://github.com/mikf/gallery-dl).

[![CI](https://github.com/RegulusAnon/vidgrab/actions/workflows/ci.yml/badge.svg)](https://github.com/RegulusAnon/vidgrab/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Docker](https://img.shields.io/badge/docker-ready-2496ED)

[🇺🇸 English](README.md) · 🇧🇷 Português

<img src="docs/screenshot-pt.png" alt="Interface web do VidGrab" width="720">

</div>

> [!WARNING]
> **Uso pessoal apenas.** Você é o único responsável por respeitar os termos de serviço de cada plataforma e as leis de direitos autorais do seu país. Conteúdo adulto é **exclusivo para maiores de 18 anos**. Os arquivos são processados temporariamente e apagados do servidor automaticamente. Leia o [aviso legal completo](DISCLAIMER.md).

---

## Sumário

- [Recursos](#recursos)
- [Início rápido](#início-rápido)
- [Uso — interface web](#uso--interface-web)
- [Uso — linha de comando (CLI)](#uso--linha-de-comando-cli)
- [Configuração](#configuração)
- [Deploy](#deploy)
- [Conteúdo que exige login (cookies)](#conteúdo-que-exige-login-cookies)
- [Mantendo o yt-dlp atualizado](#mantendo-o-yt-dlp-atualizado)
- [API HTTP](#api-http)
- [Arquitetura](#arquitetura)
- [Desenvolvimento](#desenvolvimento)
- [Solução de problemas](#solução-de-problemas)
- [Licença](#licença)

## Recursos

| | |
|---|---|
| 🌐 **Qualquer plataforma** | Tudo que o yt-dlp suporta (~1.800 sites, incluindo sites adultos populares) + fallback automático para o gallery-dl em posts de imagem/galerias. |
| 🔎 **Detecção automática** | A plataforma é reconhecida assim que você cola o link (sem requisição de rede). |
| 🎚️ **Qualidade** | Melhor · 1080p · 720p · 480p · Áudio MP3 · Áudio M4A. Vídeos saem em **MP4** (prioriza H.264/AAC para tocar em qualquer lugar). |
| 📋 **Vários links e playlists** | Cole vários links de uma vez; playlists com limite configurável. Múltiplos arquivos são entregues em **.zip** ou individualmente. |
| 📊 **Progresso em tempo real** | Percentual, velocidade, tamanho e tempo restante via Server-Sent Events; etapa de processamento (juntando áudio/vídeo, convertendo…). |
| 💬 **Legendas** | Embutidas no MP4 ou como `.srt` separado (idiomas configuráveis). |
| 🕑 **Histórico** | Downloads recentes salvos **só no seu navegador** (web) ou em `~/.local/share/vidgrab` (CLI). |
| 🛡️ **Proteção contra abuso** | Rate limiting por IP, limite de downloads simultâneos, fila máxima, tamanho/duração máximos, token de acesso opcional, bloqueio de redes privadas (SSRF). |
| ❗ **Erros claros** | Vídeo privado, geo-bloqueado, exige login, removido, link inválido, ao vivo, DRM… cada um com mensagem própria. |
| 🌍 **PT-BR e EN** | Interface, mensagens de erro e CLI nos dois idiomas. |
| 🔞 **Aviso 18+** | Confirmação de idade obrigatória para sites adultos (e para vídeos marcados como 18+ pela plataforma). Pode ser desativado por completo. |
| 🧹 **Nada permanente** | Arquivos ficam numa pasta temporária e são apagados após 30 min (configurável) ou logo após o download. |

## Início rápido

### Opção 1 — Docker (recomendado)

```bash
git clone https://github.com/RegulusAnon/vidgrab.git
cd vidgrab
docker compose up -d --build
```

Abra **http://localhost:8000**. A imagem já inclui `ffmpeg` e `deno` (necessário para o YouTube).

### Opção 2 — Python local

Requisitos: **Python 3.10+**, **[ffmpeg](https://ffmpeg.org/download.html)** e, para o YouTube, **[Deno](https://docs.deno.com/runtime/getting_started/installation/)** (ou Node.js 22+).

```bash
git clone https://github.com/RegulusAnon/vidgrab.git
cd vidgrab
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install .                      # ou: pip install -r requirements.txt && pip install -e .

vidgrab doctor                     # confere ffmpeg, deno, yt-dlp...
vidgrab serve --open               # interface web em http://127.0.0.1:8000
```

<details>
<summary>Instalando ffmpeg e Deno</summary>

| Sistema | ffmpeg | Deno |
|---|---|---|
| Windows | `winget install Gyan.FFmpeg` | `winget install DenoLand.Deno` |
| macOS | `brew install ffmpeg` | `brew install deno` |
| Debian/Ubuntu | `sudo apt install ffmpeg` | `curl -fsSL https://deno.land/install.sh \| sh` |

</details>

## Uso — interface web

1. Cole um ou mais links (um por linha). A plataforma aparece logo abaixo.
2. Escolha a qualidade, legendas e se quer a playlist inteira.
3. Clique em **Baixar** (ou `Ctrl+Enter`). O arquivo é salvo automaticamente ao terminar (desative em “Salvar automaticamente”).

Os downloads em andamento sobrevivem a um recarregamento da página; o histórico fica no `localStorage` do navegador e pode ser apagado a qualquer momento.

<img src="docs/screenshot-mobile-pt.png" alt="Versão mobile" width="220">

## Uso — linha de comando (CLI)

```bash
vidgrab https://youtu.be/dQw4w9WgXcQ                     # melhor qualidade, pasta atual
vidgrab -q 720 -o ~/Videos URL1 URL2 URL3                 # vários links em 720p
vidgrab -q mp3 https://soundcloud.com/...                 # só áudio (MP3)
vidgrab -s embed https://vimeo.com/...                    # legendas embutidas
vidgrab --playlist --max-items 10 "https://www.youtube.com/playlist?list=..."
vidgrab -a links.txt                                      # um link por linha
vidgrab info URL                                          # metadados sem baixar (--json)
vidgrab history                                           # últimos downloads (--clear)
vidgrab serve --host 0.0.0.0 --port 8000                  # interface web
vidgrab doctor                                            # diagnóstico de dependências
```

| Opção | Descrição |
|---|---|
| `-q, --quality` | `best` (padrão), `1080`, `720`, `480`, `mp3`, `m4a` |
| `-o, --output` | Pasta de destino (padrão: pasta atual) |
| `-s, --subs` | `none` (padrão), `embed`, `file` |
| `--sub-langs` | Idiomas das legendas (padrão `pt.*,en.*`) |
| `-p, --playlist` / `--max-items N` | Baixar playlist inteira / limitar itens |
| `--max-filesize 2G` | Pular arquivos maiores que isso |
| `--cookies cookies.txt` | Cookies para conteúdo que exige login |
| `--proxy URL` | Proxy HTTP/SOCKS |
| `--yes-adult` | Confirma 18+ sem perguntar (sites adultos) |
| `--no-history` | Não registrar no histórico |
| `--lang en` | Mensagens em inglês (padrão: segue `$LANG`) |

Também funciona como `python -m vidgrab ...`.

## Configuração

Tudo é configurado por variáveis de ambiente (veja [`.env.example`](.env.example)). Com Docker, copie para `.env`: `cp .env.example .env`.

| Variável | Padrão | Descrição |
|---|---|---|
| `VIDGRAB_ACCESS_TOKEN` | *(vazio)* | Se definido, a interface/API exigem esse token. **Use em deploys públicos.** |
| `VIDGRAB_FILE_TTL_MINUTES` | `30` | Tempo que o arquivo pronto fica no servidor |
| `VIDGRAB_DELETE_AFTER_DOWNLOAD` | `false` | Apaga o arquivo logo após o primeiro download |
| `VIDGRAB_DATA_DIR` | `/tmp/vidgrab` | Pasta temporária (limpa a cada inicialização) |
| `VIDGRAB_MIN_FREE_SPACE` | `1G` | Recusa novos downloads com pouco espaço em disco |
| `VIDGRAB_MAX_CONCURRENT_DOWNLOADS` | `3` | Downloads simultâneos (threads) |
| `VIDGRAB_MAX_QUEUE_SIZE` | `50` | Máximo de jobs ativos no servidor |
| `VIDGRAB_MAX_ACTIVE_JOBS_PER_IP` | `3` | Jobs ativos por IP |
| `VIDGRAB_MAX_URLS_PER_REQUEST` | `10` | Links por envio |
| `VIDGRAB_RATE_LIMIT_JOBS` | `10/minute` | Limite de links enviados por IP |
| `VIDGRAB_RATE_LIMIT_INFO` | `30/minute` | Limite de consultas de metadados por IP |
| `VIDGRAB_TRUST_PROXY_HEADERS` | `false` | Use `true` atrás de proxy reverso (lê `X-Forwarded-For`) |
| `VIDGRAB_BLOCK_PRIVATE_NETWORKS` | `true` | Bloqueia URLs para IPs privados/locais (proteção SSRF) |
| `VIDGRAB_MAX_FILESIZE` | `4G` | Tamanho máximo por arquivo (`0` = ilimitado) |
| `VIDGRAB_MAX_DURATION` | `14400` | Duração máxima em segundos (`0` = ilimitado) |
| `VIDGRAB_MAX_PLAYLIST_ITEMS` | `25` | Itens máximos por playlist |
| `VIDGRAB_ALLOW_PLAYLISTS` | `true` | Permite playlists |
| `VIDGRAB_ALLOW_ADULT` | `true` | Permite sites adultos (sempre com confirmação 18+) |
| `VIDGRAB_ALLOW_LIVE` | `false` | Permite lives (que nunca “terminam”) |
| `VIDGRAB_ENABLE_GALLERY_DL` | `true` | Fallback para gallery-dl |
| `VIDGRAB_SUBTITLE_LANGS` | `pt.*,en.*` | Idiomas de legenda |
| `VIDGRAB_COOKIES_FILE` | *(vazio)* | Caminho de um `cookies.txt` (formato Netscape) |
| `VIDGRAB_PROXY` | *(vazio)* | Proxy para todas as requisições |
| `VIDGRAB_DEFAULT_LANG` | `pt` | Idioma padrão das mensagens da API |
| `VIDGRAB_CORS_ORIGINS` | *(vazio)* | Origens permitidas para chamar a API de outro site |
| `VIDGRAB_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`… |

## Deploy

> [!IMPORTANT]
> O estado dos jobs fica em memória: rode **um único processo/instância** (o padrão). A concorrência vem das threads internas.
> Em instâncias acessíveis pela internet, defina **`VIDGRAB_ACCESS_TOKEN`** — senão qualquer pessoa pode usar seu servidor e sua banda.

### VPS com Docker + HTTPS automático (Caddy)

```bash
cp .env.example .env                  # defina VIDGRAB_ACCESS_TOKEN
nano deploy/Caddyfile                 # troque video.example.com pelo seu domínio
docker compose -f docker-compose.yml -f deploy/docker-compose.caddy.yml up -d --build
```

### Nginx

Use [`deploy/nginx.conf`](deploy/nginx.conf) (já desativa buffering para o SSE e arquivos grandes) e defina `VIDGRAB_TRUST_PROXY_HEADERS=true`.

### PaaS (Render, Railway, Fly.io, Koyeb…)

Qualquer serviço que construa a partir de um `Dockerfile` funciona:

- Porta: **8000** · Health check: **`/api/health`**
- Uma instância só; disco efêmero é suficiente.
- Defina `VIDGRAB_ACCESS_TOKEN` e `VIDGRAB_TRUST_PROXY_HEADERS=true`.
- Atenção a timeouts de requisição da plataforma para arquivos muito grandes e ao consumo de banda.

> [!NOTE]
> Plataformas como YouTube e Instagram costumam bloquear IPs de data centers (“confirme que você não é um robô”). Em casa isso raramente acontece; num servidor você pode precisar de [cookies](#conteúdo-que-exige-login-cookies) ou de um proxy residencial (`VIDGRAB_PROXY`).

### Sem Docker (systemd)

```ini
# /etc/systemd/system/vidgrab.service
[Unit]
Description=VidGrab
After=network-online.target

[Service]
User=vidgrab
EnvironmentFile=/opt/vidgrab/.env
ExecStart=/opt/vidgrab/.venv/bin/vidgrab serve --host 127.0.0.1 --port 8000
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

## Conteúdo que exige login (cookies)

Alguns conteúdos (posts privados que você pode ver, vídeos com restrição de idade, Instagram em servidores) exigem uma sessão logada.

1. Exporte os cookies do site no formato **Netscape `cookies.txt`** (ex.: extensão “Get cookies.txt LOCALLY”).
2. CLI: `vidgrab --cookies cookies.txt URL`
   Docker: descomente o volume `./cookies.txt:/config/cookies.txt:ro` no `docker-compose.yml` e defina `VIDGRAB_COOKIES_FILE=/config/cookies.txt`.

> [!CAUTION]
> Cookies dão acesso à sua conta. Use uma **conta secundária**, nunca publique o arquivo (ele já está no `.gitignore`) e não use cookies em instâncias públicas — todos os usuários estariam usando a sua conta.

## Mantendo o yt-dlp atualizado

Os sites mudam o tempo todo e o yt-dlp acompanha com versões frequentes. Se algo parar de funcionar, **atualize primeiro**:

```bash
./scripts/update-ytdlp.sh                         # instalação local
docker compose build --pull --no-cache && docker compose up -d   # Docker
```

O workflow [`update-ytdlp.yml`](.github/workflows/update-ytdlp.yml) abre um PR semanal com a versão mais recente do yt-dlp.

## API HTTP

Documentação interativa em **`/api/docs`** (OpenAPI). Se houver token, envie no header `X-Access-Token` (ou `?token=`). Use `?lang=en` para mensagens em inglês.

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/health` | Status e dependências |
| `GET` | `/api/config` | Configurações públicas (limites, qualidades…) |
| `POST` | `/api/detect` | `{"urls": [...]}` → plataforma de cada link (offline) |
| `POST` | `/api/info` | `{"url": "...", "playlist": false}` → título, miniatura, duração… |
| `POST` | `/api/jobs` | `{"urls": [...], "quality": "720", "subtitles": "none", "playlist": false, "adult_confirmed": false}` |
| `GET` | `/api/jobs/{id}` | Estado do job |
| `GET` | `/api/jobs/{id}/events` | Progresso em tempo real (Server-Sent Events) |
| `POST` | `/api/jobs/{id}/cancel` | Cancela |
| `DELETE` | `/api/jobs/{id}` | Cancela e apaga os arquivos |
| `GET` | `/api/jobs/{id}/file` | Baixa o arquivo (ou `.zip` se houver vários) |
| `GET` | `/api/jobs/{id}/files/{n}` | Baixa um arquivo específico |

```bash
curl -s -X POST localhost:8000/api/jobs -H 'Content-Type: application/json' \
  -d '{"urls":["https://vimeo.com/76979871"],"quality":"720"}'
# → {"results":[{"url":"...","job":{"id":"3f2c…","status":"queued",…}}]}
curl -s localhost:8000/api/jobs/3f2c…            # acompanhe até "status":"done"
curl -OJ localhost:8000/api/jobs/3f2c…/file       # salva com o nome original
```

Erros sempre têm o formato `{"error": {"code": "private", "message": "…", "detail": "…"}}`. Códigos: `invalid_url`, `blocked_url`, `unsupported`, `private`, `geo_blocked`, `login_required`, `age_restricted`, `bot_check`, `unavailable`, `copyright`, `drm`, `live`, `no_media`, `format_unavailable`, `too_large`, `too_long`, `upstream_rate_limited`, `network`, `ffmpeg_missing`, `adult_confirmation_required`, `adult_disabled`, `playlists_disabled`, `rate_limited`, `queue_full`, `too_many_active`, `disk_full`, `too_many_urls`, `unauthorized`, `not_found`, `expired`, `cancelled`, `unknown`.

## Arquitetura

```
src/vidgrab/
├── config.py       # Settings a partir de variáveis VIDGRAB_*
├── platforms.py    # Detecção offline: tabela curada → extratores yt-dlp → gallery-dl
├── downloader.py   # Motor de download (yt-dlp + fallback gallery-dl), progresso, cancelamento
├── errors.py       # Códigos de erro + classificação das mensagens do yt-dlp
├── i18n.py         # Mensagens PT/EN do servidor
├── netguard.py     # Validação de URL e proteção SSRF
├── ratelimit.py    # Rate limiter (janela deslizante, em memória)
├── jobs.py         # Fila de jobs em threads, arquivos temporários, limpeza automática
├── cli.py          # Linha de comando (argparse + rich)
└── web/
    ├── app.py      # FastAPI: API JSON + SSE + arquivos estáticos
    └── static/     # index.html, app.js, i18n.js, style.css (sem build, sem dependências)
```

Fluxo: `POST /api/jobs` → validação (URL, SSRF, 18+, limites) → `JobManager` enfileira → thread chama `Downloader.download()` numa pasta exclusiva do job → hooks do yt-dlp atualizam o progresso → navegador recebe via SSE → arquivo servido → limpeza após o TTL.

## Desenvolvimento

```bash
pip install -e ".[dev]"
pytest                          # ~100 testes; os de ponta a ponta usam um servidor HTTP local + ffmpeg
ruff check src tests && ruff format src tests
vidgrab serve --reload          # recarrega ao editar o código
```

Contribuições são muito bem-vindas — veja [CONTRIBUTING.md](CONTRIBUTING.md). Toda string nova da interface precisa existir em **pt** e **en**.

## Solução de problemas

| Sintoma | O que fazer |
|---|---|
| Algo que funcionava parou | Atualize o yt-dlp (veja acima). 90% dos casos. |
| YouTube: “confirme que você não é um robô” / formatos faltando | Instale o **Deno** (`vidgrab doctor`), atualize o yt-dlp; em servidores, use cookies ou proxy. |
| “ffmpeg não está instalado” | Instale o ffmpeg e confira com `vidgrab doctor`. |
| Vídeo 4K não abre no QuickTime/TV | Acima de 1080p geralmente só existe VP9/AV1. Escolha 1080p para máxima compatibilidade (H.264). |
| Instagram/Facebook pedem login | Configure cookies (veja acima). |
| Geo-bloqueado | O conteúdo não está disponível no país do **servidor**. Use `VIDGRAB_PROXY`. |
| Progresso não aparece atrás do proxy | Desative buffering para `/api/jobs/*/events` (já feito em `deploy/nginx.conf` e `deploy/Caddyfile`). |

## Licença

[MIT](LICENSE). O VidGrab não tem vínculo com nenhuma das plataformas citadas; todas as marcas pertencem aos seus donos. Veja o [aviso legal](DISCLAIMER.md).

Criado por [RegulusAnon](https://github.com/RegulusAnon). Feito com ❤️ sobre os ombros de [yt-dlp](https://github.com/yt-dlp/yt-dlp), [gallery-dl](https://github.com/mikf/gallery-dl), [FastAPI](https://fastapi.tiangolo.com/) e [ffmpeg](https://ffmpeg.org/).
