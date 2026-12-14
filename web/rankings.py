"""Refresh the published Hongguo top ten independently of browser traffic."""
import html
import json
import logging
import re
import time
from datetime import date
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
CACHE = ROOT.parent / 'runs' / 'rankings.json'
SOURCE = 'https://duanjuradar.com'
COVERS = ROOT / 'covers'


def fetch(path):
    with urlopen(Request(SOURCE + path, headers={'User-Agent': 'ScriptCat/1.0'}), timeout=20) as response:
        return response.read(4_000_001)


def field(pattern, markup):
    match = re.search(pattern, markup, re.S)
    if not match:
        raise ValueError('榜单字段缺失')
    return html.unescape(re.sub(r'<[^>]*>', '', match[1])).strip()


def read_cache():
    try:
        return json.loads(CACHE.read_text())
    except FileNotFoundError:
        return None


def refresh():
    page = fetch('/boards/lists/hot').decode()
    published = date.fromisoformat(field(r'数据日期\s*(\d{4}-\d\d-\d\d)', page)).isoformat()
    previous = read_cache()
    if previous and previous['date'] >= published:
        return
    known = {row['id']: row for row in previous['rows']} if previous else {}
    cards = re.findall(r'<a class="dj-rank-card[^"]*" href="/boards/dramas/(\d+)"[^>]*>(.*?)</a>', page, re.S)[:10]
    if len(set(key for key, _ in cards)) != 10:
        raise ValueError('前十榜单不完整')
    rows = []
    for rank, (key, card) in enumerate(cards, 1):
        if int(field(r'class="dj-rank-number"[^>]*>(.*?)</span>', card)) != rank:
            raise ValueError('排名顺序异常')
        title = field(r'class="dj-rank-title">(.*?)</span>', card)
        genre = field(r'class="dj-rank-genre">(.*?)</span>', card)
        heat = field(r'<small>热度</small><strong>(.*?)</strong>', card)
        cover = next((p for p in (COVERS / (key + ext) for ext in ('.jpg', '.png')) if p.exists()), None)
        if not cover:
            image = fetch('/boards-app/assets/' + key + '.jpg')
            if image.startswith(b'\xff\xd8'):
                ext = '.jpg'
            elif image.startswith(b'\x89PNG\r\n\x1a\n'):
                ext = '.png'
            else:
                raise ValueError('封面格式异常')
            cover = COVERS / (key + ext)
            tmp = cover.with_suffix('.tmp')
            tmp.write_bytes(image)
            tmp.replace(cover)
        intro = known.get(key, {}).get('intro')
        if not intro:
            detail = fetch('/boards/dramas/' + key).decode()
            intro = field(r'<h2>剧情简介</h2>.*?</div>\s*<p>(.*?)</p>', detail)
        rows.append(dict(id=key, title=title, genre=genre, heat=heat, intro=intro, cover='/covers/'+cover.name))
    tmp = CACHE.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(date=published, rows=rows), ensure_ascii=False))
    tmp.replace(CACHE)


def start():
    def worker():
        while True:
            try:
                refresh()
            except Exception:
                logging.exception('榜单同步失败，保留上一期')
            time.sleep(3600)
    Thread(target=worker, name='ranking-refresh', daemon=True).start()
