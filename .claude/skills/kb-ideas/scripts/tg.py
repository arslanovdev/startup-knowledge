"""Чтение открытых Telegram-чатов для поиска идей (Telethon, только чтение).

Подкоманды:
  chats    <запрос>... [--channels]    поиск Telegram по НАЗВАНИЯМ групп (и каналов с комментариями) — только для затравки
  snowball <чат>... [--scan N]         какие чаты и каналы упоминают, пересылают и рекомендуют внутри затравочных чатов
  probe    <чат>... [--n N]            жив ли чат и кто в нём пишет: сообщений в день, авторов, доля вопросов,
                                       вакансий и рекламы, примеры сообщений — решать по содержанию, а не по названию
  pains  <out_dir> <чат>...          выгрузить сообщения о боли ВМЕСТЕ с ответами на них
  count  <чат> <фраза>... [--days N] [--out f.jsonl]  все совпадения за N дней — кандидаты на разметку спроса

Запуск:
  uv run --quiet --with telethon python -I <путь к навыку>/scripts/tg.py <подкоманда> …

Настройка (один раз, свои ключи):
  1. Получить api_id и api_hash на https://my.telegram.org/apps.
  2. Положить в окружение или в файл .env (текущая папка) либо в файл, указанный в TG_ENV:
       TG_API_ID=...
       TG_API_HASH=...
       TG_SESSION=~/.telegram/tg_session.session   # необязательно, это значение по умолчанию
  3. Первый запуск спросит телефон и код из Telegram и создаст файл сессии.
Одна сессия — один процесс: не запускайте два сразу.
Лимит Telegram: открытие чата по @username (ResolveUsername) — порядка сотни в сутки на аккаунт; превышение даёт
ожидание на часы. Поэтому snowball проверяет найденные чаты через веб-страницу t.me/<имя>, а API открывает
только затравки и пересылки. Не прогоняйте probe/pains по десяткам новых чатов за раз.
Поиск Telegram ищет целые слова: «смету», «смета», «сметы» — разные запросы.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

PAIN_KW = [
    "вручную", "руками", "эксель", "excel", "таблице", "неудобно", "бесит", "достало",
    "автоматизировать", "посоветуйте сервис", "есть ли программа", "есть сервис",
    "кто делает", "сколько стоит", "дорого", "не подошёл", "перешли на",
]
# Сообщения разработчиков, проверяющих идею, и самореклама — не спрос.
DEV_RE = re.compile(
    r"кастдев|custdev|изучаю (боли|рынок)|провожу (опрос|исследование)|делаю (сервис|продукт|бота)|"
    r"разрабатыва(ю|ем)|ищем? (бета-?)?тестер|пилот(ных)? клиент|запускаем|наш сервис|"
    r"бесплатный доступ|напишите в лс|подписывайтесь",
    re.I,
)


def _load_env() -> None:
    """Ключи из окружения, иначе из TG_ENV или ./.env. Значения не печатаются."""
    if os.environ.get("TG_API_ID") and os.environ.get("TG_API_HASH"):
        return
    for f in [os.environ.get("TG_ENV"), ".env"]:
        if f and Path(os.path.expanduser(f)).is_file():
            for line in Path(os.path.expanduser(f)).read_text().splitlines():
                k, sep, v = line.strip().partition("=")
                if sep and k.strip() in {"TG_API_ID", "TG_API_HASH", "TG_SESSION"}:
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    if not (os.environ.get("TG_API_ID") and os.environ.get("TG_API_HASH")):
        raise SystemExit("Нет TG_API_ID/TG_API_HASH: задайте их в окружении, в ./.env или в файле из TG_ENV "
                         "(см. начало tg.py).")


def _client():
    from telethon import TelegramClient
    _load_env()
    return TelegramClient(
        os.path.expanduser(os.environ.get("TG_SESSION", "~/.telegram/tg_session.session")),
        int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"],
    )


def _clean(t: str, n: int = 700) -> str:
    return re.sub(r"\s+", " ", t or "").strip()[:n]


TG_LINK_RE = re.compile(r"(?:t(?:elegram)?\.me/(?:s/)?|(?<![\w.])@)([A-Za-z][A-Za-z0-9_]{4,31})")
SKIP_NAMES = {"joinchat", "addlist", "share", "proxy", "socks", "iv", "addstickers", "boost"}
JUNK_RE = re.compile(r"ваканси|требуется|ищем (сотрудник|мастер)|зарплат[аы] от|продам|куплю|"
                     r"реклам|скидк|акци[яи]|подписывайтесь|переходи(те)? по ссылке", re.I)


def web_preview(name: str) -> dict | None:
    """Публичная страница t.me/<name>: название, участники/подписчики, тип. Без Telegram API и его лимитов."""
    import html
    import urllib.request
    try:
        req = urllib.request.Request(f"https://t.me/{name}", headers={"User-Agent": "Mozilla/5.0"})
        page = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "replace")
    except Exception:
        return None
    title = re.search(r'<div class="tgme_page_title"[^>]*>\s*<span[^>]*>(.*?)</span>', page, re.S)
    extra = re.search(r'<div class="tgme_page_extra">\s*(.*?)\s*</div>', page, re.S)
    if not title or not extra:
        return None  # пользователь, бот или чата нет
    ex = html.unescape(re.sub(r"<[^>]+>", "", extra.group(1)))
    num = re.match(r"([\d\s\u00a0]+)", ex)
    n = int(re.sub(r"\D", "", num.group(1))) if num and re.sub(r"\D", "", num.group(1)) else 0
    kind = "группа" if ("member" in ex or "участник" in ex) else "канал" if ("subscriber" in ex or "подписчик" in ex) else ""
    if not kind:
        return None
    return {"title": html.unescape(title.group(1)).strip(), "n": n, "kind": kind}


def _flood_exit(e) -> None:
    raise SystemExit(f"Telegram ограничил запросы: подождать {e.seconds // 3600} ч {e.seconds % 3600 // 60} мин. "
                     "Не повторяйте запуск раньше — ожидание может вырасти. Уже собранное сохранено выше.")


def _kind(ch) -> str:
    if getattr(ch, "megagroup", False):
        return "группа"
    if getattr(ch, "broadcast", False):
        return "канал"
    return "чат"


async def _members(c, ch) -> int:
    """Число участников: get_entity часто отдаёт None, тогда берём из полной карточки."""
    n = getattr(ch, "participants_count", None)
    if n:
        return n
    from telethon import functions
    try:
        full = await c(functions.channels.GetFullChannelRequest(ch))
        return full.full_chat.participants_count or 0
    except Exception:
        return 0


async def _linked_group(c, ch):
    """Группа обсуждения (комментарии) при канале — там пишут читатели."""
    from telethon import functions
    try:
        full = await c(functions.channels.GetFullChannelRequest(ch))
        lid = full.full_chat.linked_chat_id
        if lid:
            return next((x for x in full.chats if x.id == lid), None)
    except Exception:
        return None
    return None


async def cmd_chats(queries: list[str], min_members: int, channels: bool) -> None:
    from telethon import functions
    async with _client() as c:
        found = {}
        for q in queries:
            r = await c(functions.contacts.SearchRequest(q=q, limit=30))
            for ch in r.chats:
                n = getattr(ch, "participants_count", 0) or 0
                if not getattr(ch, "username", None) or n < min_members:
                    continue
                if getattr(ch, "megagroup", False):
                    found[ch.username] = (n, "группа", ch.title, q)
                elif channels and getattr(ch, "broadcast", False):
                    g = await _linked_group(c, ch)
                    if g:
                        found[ch.username] = (n, f"канал, комментарии: {getattr(g, 'username', None) or g.id}", ch.title, q)
                    await asyncio.sleep(1)
            await asyncio.sleep(1.5)
        for u, (n, k, t, q) in sorted(found.items(), key=lambda x: -x[1][0]):
            print(f"{n}\t@{u}\t{k}\t{t}\t[{q}]")


async def cmd_snowball(seeds: list[str], scan: int, min_members: int, resolve: int, max_members: int) -> None:
    """Из затравочных чатов: упоминания @/t.me, источники пересылок, рекомендации Telegram, группы комментариев."""
    from collections import Counter, defaultdict
    from telethon import functions
    from telethon.tl.types import MessageEntityTextUrl
    async with _client() as c:
        mentions, who = Counter(), defaultdict(set)
        fwd = {}
        seed_ids = set()
        from telethon.errors import FloodWaitError
        for chat in seeds:
            try:
                ent = await c.get_entity(chat)
            except FloodWaitError as e:
                _flood_exit(e)
            seed_ids.add(ent.id)
            async for m in c.iter_messages(ent, limit=scan):
                text = m.message or ""
                for e in m.entities or []:
                    if isinstance(e, MessageEntityTextUrl):
                        text += " " + e.url
                for name in set(TG_LINK_RE.findall(text)):
                    if name.lower() not in SKIP_NAMES and not name.lower().endswith("bot"):
                        mentions[name.lower()] += 1
                        who[name.lower()].add(m.sender_id)
                f = m.fwd_from
                if f and getattr(f.from_id, "channel_id", None):
                    cid = f.from_id.channel_id
                    fwd.setdefault(cid, [0, set()])
                    fwd[cid][0] += 1
                    fwd[cid][1].add(m.sender_id)
            try:
                r = await c(functions.channels.GetChannelRecommendationsRequest(channel=ent))
                for ch in r.chats:
                    if getattr(ch, "username", None):
                        mentions[ch.username.lower()] += 0
                        who[ch.username.lower()].add("рекомендация")
            except Exception:
                pass
            await asyncio.sleep(1.5)

        import sys
        print(f"просмотрено чатов {len(seeds)}: разных упоминаний {len(mentions)}, источников пересылок {len(fwd)}; "
              f"самые частые: {', '.join(f'{k}({len(who[k])})' for k in sorted(mentions, key=lambda k: -len(who[k]))[:12])}",
              file=sys.stderr)
        rows = {}
        async def add(ch, cnt, people, how):
            if ch is None or ch.id in seed_ids or not hasattr(ch, "participants_count"):
                return
            n = await _members(c, ch)
            if not min_members <= n <= max_members:
                return
            kind = _kind(ch)
            if kind == "канал":
                g = await _linked_group(c, ch)
                if g:
                    kind = f"канал, комментарии: @{getattr(g, 'username', None) or g.id}"
            key = getattr(ch, "username", None) or str(ch.id)
            prev = rows.get(key)
            rows[key] = (cnt + (prev[0] if prev else 0), people, n, kind, ch.title, how)

        for cid, (cnt, ppl) in sorted(fwd.items(), key=lambda x: -len(x[1][1]))[:resolve]:
            try:
                from telethon.tl.types import PeerChannel
                await add(await c.get_entity(PeerChannel(cid)), cnt, len(ppl), "пересылки")
            except Exception:
                pass
        ranked = sorted(mentions, key=lambda k: (-len(who[k]), -mentions[k]))[:resolve]
        for name in ranked:
            info = await asyncio.to_thread(web_preview, name)
            if not info or not min_members <= info["n"] <= max_members:
                continue
            how = "рекомендация" if "рекомендация" in who[name] else "упоминания"
            prev = rows.get(name)
            if prev:
                continue
            rows[name] = (mentions[name], len(who[name] - {"рекомендация"}), info["n"], info["kind"], info["title"], how)
            await asyncio.sleep(0.5)
        print("упоминаний\tразных людей\tучастников\tтип\tчат\tназвание\tоткуда")
        for k, (cnt, ppl, n, kind, title, how) in sorted(rows.items(), key=lambda x: (-x[1][1], -x[1][0])):
            print(f"{cnt}\t{ppl}\t{n}\t{kind}\t@{k}\t{title}\t{how}")


async def cmd_probe(chats: list[str], n: int) -> None:
    """Проверка чата по содержанию: живой ли, кто пишет, о чём."""
    async with _client() as c:
        for chat in chats:
            try:
                ent = await c.get_entity(chat)
            except Exception as e:
                if type(e).__name__ == "FloodWaitError":
                    _flood_exit(e)
                print(f"== {chat}: не открыть ({type(e).__name__})")
                continue
            msgs = [m async for m in c.iter_messages(ent, limit=n) if m.message]
            if not msgs:
                print(f"== {chat}: нет текстовых сообщений")
                continue
            days = max((msgs[0].date - msgs[-1].date).total_seconds() / 86400, 0.01)
            senders = {m.sender_id for m in msgs}
            q = sum("?" in m.message for m in msgs)
            junk = sum(bool(JUNK_RE.search(m.message)) for m in msgs)
            longish = [m for m in msgs if len(m.message) > 60 and not JUNK_RE.search(m.message)]
            print(f"== {chat} «{getattr(ent, 'title', '')}», {await _members(c, ent)} участников, "
                  f"{_kind(ent)}")
            print(f"   {len(msgs)} сообщений за {days:.1f} дн. ({len(msgs)/days:.1f} в день), "
                  f"разных авторов {len(senders)}, вопросов {q*100//len(msgs)}%, "
                  f"вакансии/реклама/барахолка {junk*100//len(msgs)}%, последнее {msgs[0].date:%Y-%m-%d}")
            for m in longish[:: max(1, len(longish) // 8)][:8]:
                print(f"   - {_clean(m.message, 160)}")
            await asyncio.sleep(1.5)


async def _replies(c, ent, msg, window: int = 60) -> list[str]:
    """Ответы на сообщение: ветка ответов (getReplies), сообщения без ответов пропускаем.

    Не через get_messages(ids=…): этот запрос Telegram ограничивает, и Telethon молча
    ждёт ~30 с на каждое сообщение — выгрузка чата растягивается на десятки минут.
    """
    n = getattr(getattr(msg, "replies", None), "replies", None)
    if n == 0:
        return []
    out = []
    try:
        async for m in c.iter_messages(ent, reply_to=msg.id, limit=30, reverse=True):
            if m.message:
                out.append(_clean(m.message, 400))
    except Exception:  # нет ветки — ищем ответы в соседних сообщениях истории
        async for m in c.iter_messages(ent, min_id=msg.id, max_id=msg.id + window, limit=window):
            if m.reply_to_msg_id == msg.id and m.message:
                out.append(_clean(m.message, 400))
    return out


async def cmd_pains(out_dir: str, chats: list[str], per_kw: int, extra_kw: list[str]) -> None:
    from telethon.errors import FloodWaitError
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    kws = PAIN_KW + extra_kw
    async with _client() as c:
        for chat in chats:
            try:
                ent = await c.get_entity(chat)
            except Exception as e:  # noqa: BLE001
                print(chat, "ERR", e, flush=True)
                continue
            seen, rows = set(), []
            for kw in kws:
                try:
                    async for m in c.iter_messages(ent, search=kw, limit=per_kw):
                        t = m.message or ""
                        if len(t) < 70 or m.id in seen or t.count("http") > 2:
                            continue
                        seen.add(m.id)
                        rows.append({
                            "link": f"t.me/{chat}/{m.id}", "date": f"{m.date:%Y-%m-%d}",
                            "sender": m.sender_id, "kw": kw, "dev_or_ad": bool(DEV_RE.search(t)),
                            "text": _clean(t), "replies": await _replies(c, ent, m),
                        })
                except FloodWaitError as e:
                    await asyncio.sleep(e.seconds + 1)
                await asyncio.sleep(1.2)
            p = Path(out_dir) / f"{chat}.jsonl"
            p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
            print(chat, len(rows), flush=True)


async def cmd_count(chat: str, phrases: list[str], days: int, out: str | None) -> None:
    """Кандидаты, а не спрос: каждое совпадение потом размечает ИИ-помощник (см. SKILL.md, шаг 5)."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    async with _client() as c:
        ent = await c.get_entity(chat)
        rows, seen = [], set()
        for ph in phrases:
            async for m in c.iter_messages(ent, search=ph, limit=500):
                if m.date < since:
                    break
                if m.id in seen or not m.message:
                    continue
                seen.add(m.id)
                rows.append({"link": f"t.me/{chat}/{m.id}", "date": f"{m.date:%Y-%m-%d}",
                             "sender": m.sender_id, "phrase": ph,
                             "dev_or_ad": bool(DEV_RE.search(m.message)), "text": _clean(m.message, 500)})
            await asyncio.sleep(1.2)
        people = {r["sender"] for r in rows if not r["dev_or_ad"]}
        print(f"@{chat} за {days} дн.: совпадений {len(rows)}, разных авторов {len(people)} "
              f"(это кандидаты, не спрос — нужна разметка)")
        if out:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            with open(out, "a") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("chats"); a.add_argument("queries", nargs="+"); a.add_argument("--min", type=int, default=800)
    a.add_argument("--channels", action="store_true", help="ещё каналы, у которых есть комментарии")
    sb = sub.add_parser("snowball"); sb.add_argument("seeds", nargs="+")
    sb.add_argument("--scan", type=int, default=1500); sb.add_argument("--min", type=int, default=300)
    sb.add_argument("--max", type=int, default=200000, help="крупнее — СМИ и развлекательные каналы, отбросить")
    sb.add_argument("--resolve", type=int, default=60, help="сколько самых упоминаемых проверить через t.me (без API)")
    pr = sub.add_parser("probe"); pr.add_argument("chats", nargs="+"); pr.add_argument("--n", type=int, default=300)
    b = sub.add_parser("pains"); b.add_argument("out_dir"); b.add_argument("chats", nargs="+")
    b.add_argument("--per-kw", type=int, default=30); b.add_argument("--kw", nargs="*", default=[])
    d = sub.add_parser("count"); d.add_argument("chat"); d.add_argument("phrases", nargs="+")
    d.add_argument("--days", type=int, default=180); d.add_argument("--out")
    x = ap.parse_args()
    if x.cmd == "chats":
        asyncio.run(cmd_chats(x.queries, x.min, x.channels))
    elif x.cmd == "snowball":
        asyncio.run(cmd_snowball(x.seeds, x.scan, x.min, x.resolve, x.max))
    elif x.cmd == "probe":
        asyncio.run(cmd_probe(x.chats, x.n))
    elif x.cmd == "pains":
        asyncio.run(cmd_pains(x.out_dir, x.chats, x.per_kw, x.kw))
    else:
        asyncio.run(cmd_count(x.chat, x.phrases, x.days, x.out))


if __name__ == "__main__":
    main()
