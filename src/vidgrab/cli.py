"""Command line interface.

Examples::

    vidgrab https://youtu.be/dQw4w9WgXcQ                 # best quality, current folder
    vidgrab -q 720 -o ~/Videos URL1 URL2                  # several links, 720p
    vidgrab -q mp3 URL                                    # audio only (MP3)
    vidgrab --playlist --max-items 10 PLAYLIST_URL
    vidgrab info URL                                      # metadata only
    vidgrab history                                       # recent downloads
    vidgrab serve --open                                  # web UI on http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

from vidgrab import __version__
from vidgrab.downloader import Downloader, DownloadOptions, ProgressUpdate, ffmpeg_available, js_runtime_available
from vidgrab.errors import ErrorCode, VidgrabError
from vidgrab.i18n import human_duration, human_size, normalize_lang, translate
from vidgrab.netguard import normalize_url
from vidgrab.platforms import detect

QUALITY_ALIASES = {
    "best": "best",
    "melhor": "best",
    "max": "best",
    "1080": "1080",
    "1080p": "1080",
    "720": "720",
    "720p": "720",
    "480": "480",
    "480p": "480",
    "mp3": "audio_mp3",
    "audio": "audio_mp3",
    "audio_mp3": "audio_mp3",
    "m4a": "audio_m4a",
    "audio_m4a": "audio_m4a",
}
SUBCOMMANDS = {"download", "info", "history", "serve", "doctor"}

TEXT = {
    "pt": {
        "adult_prompt": "Este link é de conteúdo adulto. Você confirma que tem 18 anos ou mais? [s/N] ",
        "adult_needed": "Conteúdo adulto: use --yes-adult para confirmar que você tem 18 anos ou mais.",
        "saved": "Salvo",
        "failed": "Falhou",
        "summary": "{ok} concluído(s), {fail} com erro.",
        "history_empty": "Histórico vazio.",
        "history_cleared": "Histórico apagado.",
        "fetching": "Analisando",
        "processing": "Processando",
        "disclaimer": "Uso pessoal apenas. Respeite os termos das plataformas e as leis de direitos autorais.",
    },
    "en": {
        "adult_prompt": "This link is adult content. Do you confirm you are 18 or older? [y/N] ",
        "adult_needed": "Adult content: pass --yes-adult to confirm you are 18 or older.",
        "saved": "Saved",
        "failed": "Failed",
        "summary": "{ok} done, {fail} failed.",
        "history_empty": "History is empty.",
        "history_cleared": "History cleared.",
        "fetching": "Analyzing",
        "processing": "Processing",
        "disclaimer": "Personal use only. Respect platform terms and copyright law.",
    },
}


# --------------------------------------------------------------------------- #
# History (local JSON file)
# --------------------------------------------------------------------------- #
def history_path() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or (
        os.environ.get("APPDATA") if os.name == "nt" else str(Path.home() / ".local" / "share")
    )
    return Path(base or Path.home()) / "vidgrab" / "history.json"


def load_history() -> list[dict[str, Any]]:
    try:
        return json.loads(history_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def add_history(entry: dict[str, Any], limit: int = 200) -> None:
    items = [entry, *[h for h in load_history() if h.get("url") != entry.get("url")]][:limit]
    path = history_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# Argument parsing
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vidgrab",
        description="VidGrab — download videos from almost any site (yt-dlp + gallery-dl).",
        epilog="Shortcut: 'vidgrab URL' is the same as 'vidgrab download URL'.",
    )
    parser.add_argument("--version", action="version", version=f"vidgrab {__version__}")
    parser.add_argument("--lang", default=None, help="pt or en (default: from $LANG)")
    sub = parser.add_subparsers(dest="command")

    dl = sub.add_parser("download", help="download one or more URLs")
    dl.add_argument("urls", nargs="*", help="video/post/playlist URLs")
    dl.add_argument("-a", "--batch-file", type=Path, help="file with one URL per line ('-' = stdin)")
    dl.add_argument("-q", "--quality", default="best", help="best | 1080 | 720 | 480 | mp3 | m4a (default: best)")
    dl.add_argument("-o", "--output", type=Path, default=Path.cwd(), help="output folder (default: current folder)")
    dl.add_argument("-s", "--subs", choices=["none", "embed", "file"], default="none", help="subtitles mode")
    dl.add_argument("--sub-langs", default="pt.*,en.*", help="subtitle languages (default: pt.*,en.*)")
    dl.add_argument("-p", "--playlist", action="store_true", help="download the whole playlist")
    dl.add_argument("--max-items", type=int, default=0, help="max playlist items (0 = all)")
    dl.add_argument("--max-filesize", default="0", help="skip files larger than this, e.g. 2G (0 = no limit)")
    dl.add_argument("--cookies", default="", help="Netscape cookies.txt for login-only content")
    dl.add_argument("--proxy", default="", help="proxy URL, e.g. socks5://127.0.0.1:1080")
    dl.add_argument("--yes-adult", action="store_true", help="confirm you are 18+ for adult sites")
    dl.add_argument("--no-gallery-dl", action="store_true", help="do not fall back to gallery-dl")
    dl.add_argument("--no-history", action="store_true", help="do not record this download in history")

    info = sub.add_parser("info", help="show metadata without downloading")
    info.add_argument("url")
    info.add_argument("-p", "--playlist", action="store_true")
    info.add_argument("--json", action="store_true", help="print raw JSON")
    info.add_argument("--cookies", default="")

    hist = sub.add_parser("history", help="show recent downloads")
    hist.add_argument("-n", type=int, default=20, help="how many entries")
    hist.add_argument("--clear", action="store_true", help="erase history")

    serve = sub.add_parser("serve", help="start the web interface")
    serve.add_argument("--host", default=os.environ.get("VIDGRAB_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("VIDGRAB_PORT", "8000")))
    serve.add_argument("--open", action="store_true", help="open the browser")
    serve.add_argument("--reload", action="store_true", help="auto-reload (development)")

    sub.add_parser("doctor", help="check dependencies (ffmpeg, JS runtime, yt-dlp)")
    return parser


def _normalize_argv(argv: list[str]) -> list[str]:
    """Allow 'vidgrab URL ...' as a shortcut for 'vidgrab download URL ...'."""
    if not argv:
        return argv
    i = 0
    # Skip global options only; anything else belongs to the (implicit) download command.
    while i < len(argv) and (argv[i] == "--lang" or argv[i].startswith("--lang=")):
        i += 2 if argv[i] == "--lang" else 1
    if i >= len(argv) or argv[i] in SUBCOMMANDS or argv[i] in ("-h", "--help", "--version"):
        return argv
    return [*argv[:i], "download", *argv[i:]]


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def _console():  # type: ignore[no-untyped-def]
    from rich.console import Console

    return Console(stderr=True, highlight=False)


def _read_urls(args: argparse.Namespace) -> list[str]:
    urls = list(args.urls)
    if args.batch_file:
        text = sys.stdin.read() if str(args.batch_file) == "-" else args.batch_file.read_text(encoding="utf-8")
        urls += [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]
    seen: set[str] = set()
    return [u for u in urls if not (u in seen or seen.add(u))]


def cmd_download(args: argparse.Namespace, lang: str) -> int:
    from rich.progress import BarColumn, DownloadColumn, Progress, TextColumn, TimeRemainingColumn, TransferSpeedColumn

    from vidgrab.config import parse_size

    console = _console()
    text = TEXT[lang]
    quality = QUALITY_ALIASES.get(args.quality.lower())
    if quality is None:
        console.print(f"[red]Invalid quality: {args.quality}[/red] (best, 1080, 720, 480, mp3, m4a)")
        return 2
    urls = _read_urls(args)
    if not urls:
        console.print("[red]No URL given.[/red] Usage: vidgrab URL [URL...]")
        return 2

    console.print(f"[dim]{text['disclaimer']}[/dim]")
    output: Path = args.output.expanduser()
    output.mkdir(parents=True, exist_ok=True)
    downloader = Downloader()
    ok = failed = 0

    for raw in urls:
        try:
            url = normalize_url(raw)
        except VidgrabError as exc:
            console.print(f"[red]✗ {text['failed']}[/red] {raw}: {translate(exc.code, lang)}")
            failed += 1
            continue
        platform = detect(url)
        adult_ok = args.yes_adult
        if platform.adult and not adult_ok:
            if sys.stdin.isatty():
                adult_ok = input(text["adult_prompt"]).strip().lower() in {"s", "sim", "y", "yes"}
            if not adult_ok:
                console.print(f"[yellow]⚠ {text['adult_needed']}[/yellow]")
                failed += 1
                continue

        opts = DownloadOptions(
            quality=quality,
            subtitles=args.subs,
            playlist=args.playlist,
            max_playlist_items=max(0, args.max_items),
            max_filesize=parse_size(args.max_filesize),
            adult_confirmed=adult_ok,
            subtitle_langs=[s.strip() for s in args.sub_langs.split(",") if s.strip()],
            cookies_file=args.cookies,
            proxy=args.proxy,
            enable_gallery_dl=not args.no_gallery_dl,
            allow_live=False,
        )
        # Download into a private temp folder, then move finished files to the output folder.
        work = Path(tempfile.mkdtemp(prefix="vidgrab-", dir=output))
        cancel = threading.Event()
        try:
            with Progress(
                TextColumn("[bold]{task.fields[label]}", justify="left"),
                BarColumn(bar_width=None),
                TextColumn("{task.percentage:>5.1f}%"),
                DownloadColumn(),
                TransferSpeedColumn(),
                TimeRemainingColumn(),
                console=console,
                transient=True,
            ) as progress:
                task = progress.add_task("dl", total=100, label=f"{platform.name}: {text['fetching']}…")

                def on_progress(
                    update: ProgressUpdate, _task: Any = task, _p: Any = progress, _name: str = platform.name
                ) -> None:
                    title = (update.title or _name)[:40]
                    if update.item_count > 1:
                        title = f"[{update.item_index}/{update.item_count}] {title}"
                    if update.status == "processing":
                        _p.update(_task, label=f"{title} — {text['processing']}…")
                    elif update.status == "downloading":
                        _p.update(
                            _task,
                            label=title,
                            completed=update.percent or 0,
                            total=100,
                        )

                result = downloader.download(url, work, opts, on_progress=on_progress, cancel_event=cancel)
            saved = []
            for file in result.files:
                target = _unique(output / file.relative_to(work))
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(file), target)
                saved.append(target)
            for path in saved:
                console.print(
                    f"[green]✓ {text['saved']}[/green] {path}  [dim]({human_size(path.stat().st_size)})[/dim]"
                )
            if result.failed_items:
                console.print(
                    f"[yellow]⚠ {translate('partial', lang, failed=result.failed_items, total=result.total_items)}[/yellow]"
                )
            if not args.no_history:
                add_history(
                    {
                        "url": url,
                        "title": result.title,
                        "platform": platform.name,
                        "quality": quality,
                        "files": [str(p) for p in saved],
                        "at": time.time(),
                    }
                )
            ok += 1
        except KeyboardInterrupt:
            cancel.set()
            console.print(f"\n[yellow]{translate(ErrorCode.CANCELLED, lang)}[/yellow]")
            return 130
        except VidgrabError as exc:
            message = translate(exc.code, lang, limit=human_size(opts.max_filesize))
            console.print(f"[red]✗ {text['failed']}[/red] {url}\n  {message}")
            if exc.detail and exc.code != ErrorCode.CANCELLED:
                console.print(f"  [dim]{exc.detail}[/dim]")
            failed += 1
        finally:
            shutil.rmtree(work, ignore_errors=True)

    if len(urls) > 1:
        console.print(text["summary"].format(ok=ok, fail=failed))
    return 0 if failed == 0 else 1


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    for n in range(1, 1000):
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not candidate.exists():
            return candidate
    return path


def cmd_info(args: argparse.Namespace, lang: str) -> int:
    console = _console()
    try:
        url = normalize_url(args.url)
        media = Downloader().probe(url, DownloadOptions(playlist=args.playlist, cookies_file=args.cookies))
    except VidgrabError as exc:
        console.print(f"[red]{translate(exc.code, lang)}[/red]")
        if exc.detail:
            console.print(f"[dim]{exc.detail}[/dim]")
        return 1
    data = media.to_dict()
    platform = detect(url)
    data["platform"] = platform.name
    data["adult"] = platform.adult or media.age_limit >= 18
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    from rich.table import Table

    table = Table(show_header=False, box=None)
    for key, value in data.items():
        if key == "duration" and value:
            value = human_duration(value)
        if value not in (None, "", False, 0):
            table.add_row(f"[bold]{key}[/bold]", str(value))
    _console().print(table)
    return 0


def cmd_history(args: argparse.Namespace, lang: str) -> int:
    console = _console()
    if args.clear:
        history_path().unlink(missing_ok=True)
        console.print(TEXT[lang]["history_cleared"])
        return 0
    items = load_history()[: args.n]
    if not items:
        console.print(TEXT[lang]["history_empty"])
        return 0
    for item in items:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(item.get("at", 0)))
        console.print(
            f"[dim]{when}[/dim]  [bold]{item.get('title') or item.get('url')}[/bold]  [dim]{item.get('platform')} · {item.get('quality')}[/dim]"
        )
        console.print(f"  {item.get('url')}")
    return 0


def cmd_serve(args: argparse.Namespace, _lang: str) -> int:
    import uvicorn

    from vidgrab.config import Settings

    settings = Settings.from_env()
    import logging

    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    browse_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host  # noqa: S104
    url = f"http://{browse_host}:{args.port}"
    if args.open:
        threading.Timer(1.2, webbrowser.open, args=(url,)).start()
    print(f"VidGrab {__version__} → {url}  (Ctrl+C to stop)", file=sys.stderr)
    uvicorn.run(
        "vidgrab.web.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        reload=args.reload,
        workers=1,  # job state lives in memory: one process only
        proxy_headers=settings.trust_proxy_headers,
        forwarded_allow_ips="*" if settings.trust_proxy_headers else None,
        log_level=settings.log_level.lower(),
    )
    return 0


def cmd_doctor(_args: argparse.Namespace, _lang: str) -> int:
    import yt_dlp

    console = _console()
    checks = [
        ("vidgrab", True, __version__),
        ("python", sys.version_info >= (3, 10), sys.version.split()[0]),
        ("yt-dlp", True, yt_dlp.version.__version__),
        ("ffmpeg + ffprobe", ffmpeg_available(), shutil.which("ffmpeg") or "not found — install ffmpeg"),
        (
            "JS runtime (YouTube)",
            js_runtime_available() is not None,
            js_runtime_available() or "not found — install deno",
        ),
    ]
    try:
        import yt_dlp_ejs  # noqa: F401

        checks.append(("yt-dlp-ejs", True, "installed"))
    except ImportError:
        checks.append(("yt-dlp-ejs", False, "missing — pip install 'yt-dlp[default]'"))
    try:
        import gallery_dl

        checks.append(("gallery-dl (optional)", True, gallery_dl.version.__version__))
    except ImportError:
        checks.append(("gallery-dl (optional)", False, "not installed"))
    for name, good, detail in checks:
        console.print(f"{'[green]✓[/green]' if good else '[red]✗[/red]'} {name:<24} {detail}")
    return 0 if all(good for name, good, _ in checks if "optional" not in name) else 1


def main(argv: list[str] | None = None) -> int:
    argv = _normalize_argv(list(sys.argv[1:] if argv is None else argv))
    parser = build_parser()
    args = parser.parse_args(argv)
    lang = normalize_lang(args.lang or os.environ.get("LANG", "").replace("_", "-"), "pt")
    if args.command is None:
        parser.print_help()
        return 0
    handlers = {
        "download": cmd_download,
        "info": cmd_info,
        "history": cmd_history,
        "serve": cmd_serve,
        "doctor": cmd_doctor,
    }
    return handlers[args.command](args, lang)


if __name__ == "__main__":
    raise SystemExit(main())
