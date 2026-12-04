"""CLI `kb`: тонкий диспетчер подкоманд.

Новая подкоманда — функция-обработчик с декоратором `@command(...)`.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Callable

from kb.ingest.tools import ToolMissing

# имя -> (описание, функция настройки аргументов, обработчик)
COMMANDS: dict[str, tuple[str, Callable[[argparse.ArgumentParser], None], Callable]] = {}


def command(name: str, help: str, args: Callable[[argparse.ArgumentParser], None] = lambda p: None):
    def deco(fn: Callable[[argparse.Namespace], int]):
        COMMANDS[name] = (help, args, fn)
        return fn
    return deco


def _fetch_youtube_args(p):
    p.add_argument("url")
    p.add_argument("--cookies-from-browser", metavar="BROWSER", help="например, chrome")


@command("fetch-youtube", "Скачать автосубтитры видео/канала/плейлиста", _fetch_youtube_args)
def cmd_fetch_youtube(a) -> int:
    from kb.ingest.youtube import fetch_youtube
    rep = fetch_youtube(a.url, a.root / "raw" / "youtube", a.cookies_from_browser)
    print(f"Готово: {len(rep.ok)}; не удалось: {len(rep.failed)}")
    for vid, why in rep.failed:
        print(f"  {vid}: {why}")
    return 0 if not rep.failed else 1


def _fetch_tg_args(p):
    p.add_argument("channel")
    p.add_argument("--limit", type=int, default=None, help="сколько последних постов")


@command("fetch-telegram", "Забрать посты открытого Telegram-канала", _fetch_tg_args)
def cmd_fetch_telegram(a) -> int:
    from kb.ingest.telegram_public import fetch_channel, write_posts
    posts = fetch_channel(a.channel, limit=a.limit)
    paths = write_posts(posts, a.channel, a.root / "raw" / "telegram")
    with_text = sum(1 for p in posts if p.text.strip())
    print(f"{a.channel}: постов {len(posts)}, с текстом {with_text}, файлов {len(paths)}")
    return 0


def _split_book_args(p):
    p.add_argument("file", type=Path, help="pdf или txt")
    p.add_argument("--headings-file", type=Path, required=True,
                   help="файл с заголовками глав, по одному в строке")


def _slug(s: str) -> str:
    return re.sub(r"[^\w]+", "-", s.lower(), flags=re.UNICODE).strip("-")[:50] or "glava"


@command("split-book", "Разрезать книгу на главы по заголовкам", _split_book_args)
def cmd_split_book(a) -> int:
    from kb.ingest.book import looks_scanned, read_book, split_by_headings
    text = read_book(a.file)
    if a.file.suffix.lower() == ".pdf" and looks_scanned(text):
        print("Текста почти нет: похоже на скан, нужен docling.", file=sys.stderr)
        return 1
    headings = [l.strip() for l in a.headings_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    parts = split_by_headings(text, headings)
    out = a.root / "raw" / "books" / a.file.stem
    out.mkdir(parents=True, exist_ok=True)
    for n, (h, body) in enumerate(parts, 1):
        (out / f"{n:02d}_{_slug(h)}.md").write_text(f"# {h}\n\n{body}\n", encoding="utf-8")
    print(f"Глав записано: {len(parts)} из {len(headings)} → {out}")
    found = {h for h, _ in parts}
    for h in headings:
        if h not in found:
            print(f"  не найден заголовок: {h}", file=sys.stderr)
    return 0 if len(parts) == len(headings) else 1


@command("fetch-web", "Сохранить веб-страницу в raw/web/", lambda p: p.add_argument("url"))
def cmd_fetch_web(a) -> int:
    from kb.ingest.web import fetch_web
    path = fetch_web(a.url, a.root / "raw" / "web")
    print(f"Сохранено: {path}")
    return 0


@command("transcribe", "Расшифровать аудио-файл или видео YouTube (mlx-whisper)",
         lambda p: p.add_argument("target", help="аудио-файл или id видео YouTube"))
def cmd_transcribe(a) -> int:
    from kb.ingest.transcribe import transcribe
    path = transcribe(a.target, a.root / "raw")
    print(f"Расшифровка сохранена: {path}")
    return 0


@command("verify-quotes", "Проверить, что каждая цитата есть в исходнике")
def cmd_verify_quotes(a) -> int:
    from kb.text import quote_problems
    problems = quote_problems(a.root)
    for line in problems:
        print(line)
    if not problems:
        print("Все цитаты найдены в исходниках.")
    return 1 if problems else 0


@command("context", "Показать утверждение и фрагмент исходника вокруг цитаты",
         lambda p: p.add_argument("claim_id"))
def cmd_context(a) -> int:
    from kb.model import load_claims, load_sources
    from kb.text import context_around, read_raw
    claim = load_claims(a.root).get(a.claim_id)
    if claim is None:
        print(f"Утверждение {a.claim_id} не найдено.")
        return 1
    src = load_sources(a.root / "sources.yml").get(claim.source)
    path = a.root / src.raw_path if src else None
    ctx = context_around(read_raw(path), claim.quote) if path and path.exists() else None
    print(f"Утверждение: {claim.statement}\nГоворящий: {claim.speaker}\nСсылка: {claim.ref}\n"
          f"Цитата: {claim.quote}\n")
    if ctx is None:
        print(f"Цитата не найдена в исходнике ({src.raw_path if src else claim.source}).")
        return 1
    print(ctx)
    return 0


@command("group", "Показать утверждения группы, её авторов и число подтверждений",
         lambda p: p.add_argument("group_id"))
def cmd_group(a) -> int:
    from kb.independence import group_summary
    from kb.model import load_authors, load_claims, load_groups
    claims = load_claims(a.root)
    authors = load_authors(a.root / "wiki" / "authors")
    groups = load_groups(a.root / "claims" / "groups.yml")
    try:
        print(group_summary(a.group_id, claims, authors, groups))
    except LookupError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 1
    return 0


def _mark_verified_args(p):
    p.add_argument("claim_ids", nargs="+", metavar="claim-id")


@command("mark-verified", "Отметить утверждения проверенными (сегодняшней датой)", _mark_verified_args)
def cmd_mark_verified(a) -> int:
    from datetime import date
    from kb.independence import mark_verified
    from kb.model import load_claims
    known = load_claims(a.root)
    missing = [cid for cid in a.claim_ids if cid not in known]
    if missing:
        for cid in missing:
            print(f"Утверждение {cid} не найдено.", file=sys.stderr)
        return 1
    today = date.today().isoformat()
    for cid in a.claim_ids:
        mark_verified(cid, a.root, today)
    print(f"Отмечено проверенными ({today}): {len(a.claim_ids)}")
    return 0


def _lint_args(p):
    p.add_argument("--publish", action="store_true", help="заодно проверить, что все утверждения статей проверены")
    p.add_argument("paths", nargs="*", type=Path, help="статьи для проверки стиля (по умолчанию все)")


@command("lint", "Проверить стиль статей и структуру базы", _lint_args)
def cmd_lint(a) -> int:
    import shutil
    import subprocess
    from kb.lint import ERR, INFO, WARN, publish_problems, structure_problems, style_problems
    root = a.root
    problems = structure_problems(root)
    paths = a.paths or sorted((root / "wiki" / "articles").glob("*.md"))
    for path in paths:
        for line in style_problems(path.read_text(encoding="utf-8")):
            sev, rest = line.split(": ", 1)
            problems.append(f"{sev}: {path}: {rest}")
    if a.publish:
        problems += publish_problems(root)
    wiki = root / "wiki"
    if shutil.which("lychee") and wiki.exists():
        r = subprocess.run(["lychee", "--offline", "--no-progress", str(wiki)], capture_output=True, text=True)
        if r.returncode != 0:
            problems.append(f"{ERR}lychee: {(r.stdout + r.stderr).strip()}")
    else:
        problems.append(f"{INFO}lychee не установлен, проверка ссылок lychee пропущена")
    groups = [("Ошибки", ERR), ("Предупреждения", WARN), ("К сведению", INFO)]
    for title, prefix in groups:
        items = [p[len(prefix):] for p in problems if p.startswith(prefix)]
        if items:
            print(f"{title} ({len(items)}):")
            for i in items:
                print(f"  - {i}")
    errors = sum(p.startswith(ERR) for p in problems)
    if not problems:
        print("Нарушений не найдено.")
    return 1 if errors else 0


@command("build", "Собрать сайт: wiki/ → site/docs/ → site/build/")
def cmd_build(a) -> int:
    from kb.build import build_site, run_zensical
    n = len(build_site(a.root))
    print(f"Страниц и файлов скопировано: {n}")
    return run_zensical(a.root, "build")


@command("serve", "Собрать сайт и запустить локальный сервер Zensical")
def cmd_serve(a) -> int:
    from kb.build import build_site, run_zensical
    build_site(a.root)
    return run_zensical(a.root, "serve")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kb", description="База знаний")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="корень базы (по умолчанию текущая папка)")
    sub = parser.add_subparsers(dest="cmd")
    for name, (help, setup, fn) in COMMANDS.items():
        sp = sub.add_parser(name, help=help)
        setup(sp)
        sp.set_defaults(fn=fn)
    a = parser.parse_args(argv)
    if not getattr(a, "fn", None):
        parser.print_help()
        return 0
    try:
        return a.fn(a)
    except ToolMissing as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 2
    except (RuntimeError, OSError) as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 1
