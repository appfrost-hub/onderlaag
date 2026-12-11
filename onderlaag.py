#!/usr/bin/env python3
"""Onderlaag: lokale app om underground muziek te ontdekken.

Alleen de standaardbibliotheek van Python (3.9 of nieuwer). Niets te installeren.

  python3 onderlaag.py            start de app in iPhone-formaat
  python3 onderlaag.py ipad       start de app in iPad-formaat
  python3 onderlaag.py --crawl 150 --export data.json
                                  alleen zoeken (zonder venster), voor automatisch gebruik

Het programma leest publieke Bandcamp-pagina's rustig (1 aanvraag per 2 seconden), bewaart de
gegevens in data/onderlaag.db en speelt de muziek af via de officiele Bandcamp-speler.
"""
import argparse
import email.utils
import html
import json
import math
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('ONDERLAAG_DATA', ROOT / 'data'))
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / 'onderlaag.db'
# Zet hier of in de omgevingsvariabele ONDERLAAG_UA een contactadres, dat is netjes tegenover Bandcamp.
UA = os.environ.get('ONDERLAAG_UA', 'Onderlaag/0.2 (persoonlijk testproject)')
DELAY = float(os.environ.get('ONDERLAAG_DELAY', 1.5))  # seconden tussen twee aanvragen
LABEL_RECHECK = 6 * 3600   # label-pagina's opnieuw bekijken na 12 uur (daar komen nieuwe releases)
FOLLOW_MAX_FANS = 60        # alleen "ook leuk"-links volgen vanaf kleine releases
MAX_RELEASES = 60000
PRICE_RECHECK = 7 * 86400   # prijzen (gratis-acties!) elke week opnieuw controleren
IA_ROWS = 100               # resultaten per Internet Archive-pagina
IA_MAX_PAGES = 200
DIG_EVERY = int(os.environ.get('ONDERLAAG_DIG', 3600))  # elk uur extra diep graven (GitHub-taak: vaker)
MB_MAX_DEPTH = 2            # hoe ver we van een startartiest weg graven (artiest -> medewerker -> medewerker)
MB_BASE = 'https://musicbrainz.org/ws/2/'
IA_QUERY = ('collection:netlabels AND mediatype:audio AND subject:(breakbeat OR breaks OR idm OR downtempo OR '
            '"trip hop" OR trip-hop OR electro OR glitch OR dub OR "dub techno" OR jungle OR "drum and bass" OR '
            'techno OR electronica OR leftfield OR acid OR ambient OR house OR "ghetto house" OR "jackin house" OR '
            '"funky house" OR "deep house" OR "chicago house")')
AUDIUS_FALLBACK = 'https://discoveryprovider.audius.co'
# Alleen club en trippy: releases met een van deze genres worden niet bewaard en niet gevolgd.
# Zelfde lijst als OFFG/OKG in index.html. Eerst de uitzonderingen (OK_GENRE) uit de tag halen, dan testen.
OFF_GENRE = re.compile(r"metal\b|metalcore|grindcore|\bgrind\b|cybergrind|digigrind|punk|\brock\b|deathrock|grunge|\bemo\b|screamo|post.?hardcore|hardcore punk|thrash|crust|sludge|stoner|^doom$|doom metal|\bfolk\b|americana|country|bluegrass|blues|gospel|christian|worship|\bsurf\b|\bska\b|singer.?songwriter|\bindie\b(?! dance)|indiepop|pop\b|\bpop|gaze\b|hip.?hop|\brap\b|^trap$|horrorcore|boom bap|^jazz$|free jazz|classical|orchestral|baroque|opera\b|a capella|chamber|^new wave$|\bglam\b|adult contemporary|neo soul|^reggae$|roots reggae")
OK_GENRE = re.compile(r"cyberpunk|dreampunk|solarpunk|steampunk|vaporpunk|planet rock|breakgaze|abstract hip.?hop|instrumental hip.?hop")
CLUB = re.compile(r"electr|idm|techno|house|break|jungle|drum.?(and|n|&).?bass|dnb|\bdub|downtempo|ambient|glitch|trip.?hop|"
                  r"synth|acid|\bbass|garage|footwork|trance|leftfield|minimal|rave|\bclub|dance|\bedm|darkwave|vaporwave|"
                  r"chiptune|\bebm|industrial|modular|sound design|abstract|lo-?fi beats|electronica|grime|dubstep|uk bass|"
                  r"juke|ghettotech|jackin|funk|disco|beats|experimental|noise|drone|psych")


# Echte dans- en clubmuziek. Een release met tags maar zonder een van deze genres (alleen ambient, drone,
# experimenteel, filmmuziek, wind en ruis...) wordt niet bewaard. Zelfde lijst als DANCE in index.html.
DANCE = re.compile(r"techno|house|break|jungle|drum.?(and|n|&).?bass|dnb|garage|bass\b|bassline|dubstep|footwork|juke|"
                   r"\belectro\b|electro.?funk|acid|rave|club|dance|disco|funk|trance|\bidm\b|trip.?hop|downtempo|"
                   r"\bminimal\b|grime|ghetto|jersey|ballroom|gqom|amapiano|baile|kuduro|breakcore|gabber|hardstyle|"
                   r"hardcore techno|uk hardcore|happy hardcore|\bedm\b|\bbeats\b|groove|\bebm\b|italo|leftfield|bounce|"
                   r"tribal|afro|kwaito|uk funky|2.?step|halftime|neurofunk|liquid|boogie|broken beat|electroclash|"
                   r"new beat|balearic|lo.?fi house|wonky|glitch hop|\bdub\b|riddim|jackin|ghettotech|slap")


# DJ-mixen, podcasts en sets: geen losse nummers, dus niet tonen. Zelfde regels als isMix() in index.html.
MIX_TITLE = re.compile(r"\bdj[ -]?(mix|set)|\blive[ -]?set\b|\bmix[ -]?tape\b|\bpodcast|\bradio ?show|\bepisode\b|"
                       r"\bguest ?mix|\bmixed by\b|\bb2b\b|boiler room|\bsession\b|\bcontinuous mix")
MIX_OK = {'original', 'extended', 'club', 'radio', 'dub', 'vip', 'instrumental', 'edit', 'vocal', 're', 'remix',
          'main', 'album', 'single', 'short', 'long', 'full', 'alt', 'alternative', 'rework',
          'rough', 'final', 'early', 'demo', 'stereo', 'mono'}
MIX_TAGS = {'dj mix', 'djmix', 'cdjmix', 'mix', 'mixtape', 'mix tape', 'dj set', 'live set', 'podcast', 'radio show', 'dj'}


def is_mix(title, tags=()):
    t = str(title or '').lower()
    if MIX_TITLE.search(t) or any(str(x).lower().strip() in MIX_TAGS for x in tags):
        return True
    for m in re.finditer(r"([a-z0-9']+)?[\s\-(\[.#]*\bmix\b", t):
        if (m.group(1) or '') not in MIX_OK:
            return True
    return False


def dance(tags):
    return any(DANCE.search(str(t).lower()) for t in tags)


def off_genre(tags):
    return any(OFF_GENRE.search(OK_GENRE.sub('', str(t).lower())) for t in tags)


LONG, VERY_LONG = 15 * 60, 30 * 60
# Lang nummer mag (sommige tracks duren 15 minuten of meer). Een mix = meerdere nummers achter elkaar in één bestand:
# langer dan 30 min, of langer dan 15 min met een tracklijst in de beschrijving (tijden zoals 00:00, 04:32, 09:10).
TIMESTAMP = re.compile(r'(?<![\d:])\d{1,2}:\d{2}(?::\d{2})?(?![\d:])')
TRACKLIST = re.compile(r'track\s*-?\s*list|tracklisting|\bsetlist\b', re.I)


def has_tracklist(text):
    text = str(text or '')
    return len(set(TIMESTAMP.findall(text))) >= 3 or bool(TRACKLIST.search(text))


def is_long(r):
    d = r.get('dur') or 0
    return d > VERY_LONG or (d > LONG and bool(r.get('tl')))


def not_club(r):
    """Bandcamp-release die niet bij club of trippy hoort: een uitgesloten genre, of tags zonder enig elektronisch genre."""
    tags = r.get('tags') or []
    return off_genre(tags) or (bool(tags) and not dance(tags)) or is_mix(r.get('title'), tags)


def mark_bad(label_url, n=1):
    """Een label waarvan al minstens twee releases geen dansmuziek bleken: de rest ervan (nog zonder tags) weg,
    en niets meer van dat label in de wachtrij."""
    if not label_url:
        return
    run('INSERT INTO bad_labels(label_url, n) VALUES(?, ?) ON CONFLICT(label_url) DO UPDATE SET n=n+?', (label_url, n, n))
    if q('SELECT n FROM bad_labels WHERE label_url=? AND n>=2', (label_url,)) and \
            not q("SELECT 1 FROM releases WHERE label_url=? AND tags NOT IN ('', '[]') LIMIT 1", (label_url,)):
        run("DELETE FROM releases WHERE label_url=? AND tags IN ('', '[]')", (label_url,))
        run("DELETE FROM queue WHERE status='pending' AND (url=? OR url LIKE ?)", (label_url, label_url + '/%'))


def is_bad(url):
    host = urlparse(url).netloc
    return bool(host) and bool(q('SELECT 1 FROM bad_labels WHERE label_url=? AND n>=2', (f'https://{host}',)))


def purge_off_genre():
    """Ruimt op wat niet (meer) bij club/dans hoort: verkeerde genres, en releases zonder tags van labels
    die alleen niet-dansmuziek blijken te maken. Releases zonder tags van andere labels blijven: de zoeker
    bekijkt ze later volledig en ruimt ze dan op als het geen dansmuziek is."""
    n, bad = 0, {}
    run("DELETE FROM queue WHERE kind='mx'")
    for x in q("SELECT key, title, tags, label_url, COALESCE(source,'bandcamp') source FROM releases"):
        tags = json.loads(x['tags'] or '[]')
        if x['source'] == 'mixcloud' or is_mix(x['title'], tags):      # alleen echte nummers, geen DJ-mixen
            n += run('DELETE FROM releases WHERE key=?', (x['key'],))
            continue
        if x['source'] == 'audius':
            if off_genre(tags):
                n += run('DELETE FROM releases WHERE key=?', (x['key'],))
            continue
        if off_genre(tags) or (tags and not dance(tags)):
            n += run('DELETE FROM releases WHERE key=?', (x['key'],))
            bad[x['label_url']] = bad.get(x['label_url'], 0) + 1
    for lab, k in bad.items():
        mark_bad(lab, 0)
        run('UPDATE bad_labels SET n=MAX(n, ?) WHERE label_url=?', (k, lab))
        mark_bad(lab, 0)
    if q("SELECT 1 FROM releases WHERE source='audius' LIMIT 1"):
        try:
            host = audius_host()          # een werkende Audius-server (de reserve gaf 403 op afspeellinks)
        except Exception:
            host = AUDIUS_FALLBACK
        run("UPDATE releases SET stream=? || '/v1/tracks/' || substr(key, 2) || '/stream?app_name=onderlaag' "
            "WHERE source='audius' AND (stream='' OR stream LIKE ?)", (host, AUDIUS_FALLBACK + '/%'))
        run("UPDATE releases SET bpm=0 WHERE source='audius' AND bpm=-1")
    return n


SIZES = {'iphone': (390, 844), 'ipad': (820, 1180)}
STATIC = {'index.html', 'manifest.webmanifest', 'sw.js', 'icon-192.png', 'icon-512.png',
          'apple-touch-icon.png', 'data.json'}
SKIP_HOSTS = {'www', 'daily', 'get', 'blog', 'help', 'bandcamp'}


class RateLimited(Exception):
    pass


# ---------------------------------------------------------------- database
def db():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA journal_mode=WAL')
    return c


def q(sql, a=()):
    c = db()
    try:
        return [dict(r) for r in c.execute(sql, a).fetchall()]
    finally:
        c.close()


def run(sql, a=()):
    c = db()
    try:
        n = c.execute(sql, a).rowcount
        c.commit()
        return n
    finally:
        c.close()


def init_db():
    c = db()
    c.executescript('''
    CREATE TABLE IF NOT EXISTS releases(
      key TEXT PRIMARY KEY, id INTEGER, kind TEXT, url TEXT UNIQUE, title TEXT, artist TEXT,
      label TEXT, label_url TEXT, cover TEXT, tags TEXT, date TEXT, fans INTEGER, added INTEGER,
      price_kind TEXT DEFAULT 'unknown', price REAL DEFAULT 0, currency TEXT DEFAULT '', priced INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS queue(
      url TEXT PRIMARY KEY, kind TEXT, status TEXT DEFAULT 'pending', via TEXT,
      added INTEGER, tries INTEGER DEFAULT 0, last INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
    CREATE TABLE IF NOT EXISTS bad_labels(label_url TEXT PRIMARY KEY, n INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS artist_info(
      k TEXT PRIMARY KEY, name TEXT, mbid TEXT DEFAULT '', labels TEXT DEFAULT '[]', collabs TEXT DEFAULT '[]',
      links TEXT DEFAULT '[]', updated INTEGER DEFAULT 0);
    ''')
    have = {r['name'] for r in c.execute('PRAGMA table_info(releases)')}
    for col, ddl in [('price_kind', "TEXT DEFAULT 'unknown'"), ('price', 'REAL DEFAULT 0'),
                     ('currency', "TEXT DEFAULT ''"), ('priced', 'INTEGER DEFAULT 0'),
                     ('source', "TEXT DEFAULT 'bandcamp'"), ('embed', "TEXT DEFAULT ''"),
                     ('stream', "TEXT DEFAULT ''"), ('stream_t', 'INTEGER DEFAULT 0'),
                     ('bpm', 'REAL DEFAULT 0'), ('beat0', 'REAL DEFAULT 0'), ('feat', "TEXT DEFAULT ''")]:
        if col not in have:
            c.execute(f'ALTER TABLE releases ADD COLUMN {col} {ddl}')
    c.commit()
    c.close()


def kv_get(k, default=None):
    r = q('SELECT v FROM kv WHERE k=?', (k,))
    return r[0]['v'] if r else default


def kv_set(k, v):
    run('INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)', (k, v))


# ---------------------------------------------------------------- bandcamp lezen
def fetch(url):
    req = Request(url, headers={'User-Agent': UA, 'Accept-Language': 'en'})
    try:
        with urlopen(req, timeout=20) as r:
            return r.read(4_000_000).decode('utf-8', 'replace')
    except HTTPError as e:
        if e.code in (429, 503):
            kv_set('rl_url', url)
            raise RateLimited(str(e.code))
        raise


def fetch_bytes(url, limit=1_500_000):
    """Het begin van een mp3 (ongeveer anderhalve minuut), om de beat uit te halen."""
    req = Request(url, headers={'User-Agent': UA, 'Range': f'bytes=0-{limit - 1}'})
    try:
        with urlopen(req, timeout=30) as r:
            return r.read(limit)
    except HTTPError as e:            # geen pauze voor heel de zoeker: dit nummer slaan we gewoon over
        raise RuntimeError(f'{urlparse(url).netloc} HTTP {e.code}')


# ---------------------------------------------------------------- beat uit de mp3
# Bandcamp laat de browser niet meeluisteren (geen CORS). Daarom meet de zoeker zelf het tempo (BPM) en het
# moment van de eerste tel. De app laat het beeld dan precies op de afspeeltijd van het nummer pulseren.
L3_BR = {1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
         2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}
SR = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def mp3_loudness(b):
    """Luidheid per stukje van 576 samples, rechtstreeks uit de mp3 (global_gain), zonder te decoderen."""
    i = 0
    if b[:3] == b'ID3' and len(b) > 10:
        i = 10 + ((b[6] & 127) << 21 | (b[7] & 127) << 14 | (b[8] & 127) << 7 | (b[9] & 127))
    out, sr, n = [], 0, len(b)
    while i + 40 < n:
        if b[i] != 0xFF or (b[i + 1] & 0xE0) != 0xE0:
            i += 1
            continue
        h = b[i + 1]
        ver, layer, crc = (h >> 3) & 3, (h >> 1) & 3, not (h & 1)
        bri, sri, pad, mono = b[i + 2] >> 4, (b[i + 2] >> 2) & 3, (b[i + 2] >> 1) & 1, (b[i + 3] >> 6) == 3
        if ver == 1 or layer != 1 or bri in (0, 15) or sri == 3:
            i += 1
            continue
        m1 = ver == 3
        rate = SR[ver][sri]
        size = (144000 if m1 else 72000) * L3_BR[1 if m1 else 2][bri] // rate + pad
        if size < 24 or i + size > n:
            break
        if i + size + 1 < n and (b[i + size] != 0xFF or (b[i + size + 1] & 0xE0) != 0xE0):
            i += 1                      # geen echte frame (volgende sluit niet aan)
            continue
        sr = rate
        bits = int.from_bytes(b[i + 4 + 2 * crc:i + 4 + 2 * crc + 32].ljust(32, b'\0'), 'big')
        nch = 1 if mono else 2
        start = (9 + (5 if mono else 3) + 4 * nch) if m1 else (8 + (1 if mono else 2))
        blk = 59 if m1 else 63
        for g in range(2 if m1 else 1):
            tot = 0
            for c in range(nch):
                pos = start + (g * nch + c) * blk + 21
                tot += (bits >> (256 - pos - 8)) & 255
            out.append(tot / nch)
        i += size
    return out, (576 / sr if sr else 0)


def beat_grid(b, lo=75, hi=185):
    """(bpm, eerste tel in seconden) uit de begin van een mp3, of (0, 0) als er geen duidelijke beat is."""
    g, dt = mp3_loudness(b)
    if dt == 0 or len(g) < 600:
        return 0.0, 0.0
    on = [0.0] + [max(0.0, g[k] - g[k - 1]) for k in range(1, len(g))]
    w = 24                                  # lokaal gemiddelde eraf: alleen echte stoten blijven over
    acc, mean = 0.0, []
    for k in range(len(on)):
        acc += on[k] - (on[k - w] if k >= w else 0)
        mean.append(acc / min(k + 1, w))
    o = [max(0.0, on[k] - mean[k]) for k in range(len(on))]
    n = len(o)
    best, bl = -1, 0
    lags = range(int(60 / hi / dt), int(60 / lo / dt) + 2)
    sc = {}
    for L in lags:
        sc[L] = sum(o[k] * o[k + L] for k in range(n - L)) / (n - L)
    med = sorted(sc.values())[len(sc) // 2] or 1e-9
    if max(sc.values()) / med < 1.35:          # geen herhaling: wind, drones, losse geluiden
        return 0.0, 0.0
    for L in lags:
        bpm = 60 / (L * dt)
        h = sum(o[k] * o[k + 2 * L] for k in range(0, n - 2 * L, 2)) * 2 / (n - 2 * L)
        s = (sc[L] + 0.5 * h) * math.exp(-0.5 * (math.log2(bpm / 124) / 1.0) ** 2)
        if s > best:
            best, bl = s, L
    if best <= 0:
        return 0.0, 0.0
    tot = sum(o) or 1
    bp, bph, bs = bl, 0.0, -1
    steps = int(3 / 0.02)
    for st in range(steps + 1):
        P = bl - 1.5 + st * 0.02
        if P < 4:
            continue
        nb = int((n - 1) / P)
        for ph in range(int(P) + 1):
            s = 0.0
            for k in range(nb):
                j = int(ph + k * P + .5)
                if j < n:
                    s += o[j]
            if s > bs:
                bs, bp, bph = s, P, ph
    nb = int((n - 1) / bp)
    if bs / tot < 1.6 / bp * 1.0 or nb < 8:     # niet duidelijk beter dan toeval: geen vaste beat
        return 0.0, 0.0
    bpm = 60 / (bp * dt)
    while bpm >= 170:                       # dubbel zo snel of half zo snel valt allebei op de tel
        bpm /= 2
    while bpm < 85:
        bpm *= 2
    return round(bpm, 3), round(max(0.0, bph * dt - 0.025), 3)


def audio_features(g, dt):
    """Klankkenmerken uit de luidheidscurve (zonder decoderen), elk tussen 0 en 1, onafhankelijk van het tempo:
    [energie, dynamiek, dichtheid van stoten, hoe strak de puls is, opbouw/variatie]. Leeg als er te weinig is."""
    n = len(g)
    if dt == 0 or n < 600:
        return []
    m = sum(g) / n
    sd = (sum((x - m) ** 2 for x in g) / n) ** .5
    on = [0.0] + [max(0.0, g[k] - g[k - 1]) for k in range(1, n)]
    mo = sum(on) / n or 1e-9
    dens = sum(1 for k in range(1, n - 1) if on[k] > 2.5 * mo and on[k] >= on[k - 1] and on[k] >= on[k + 1]) / (n * dt)
    lags = range(max(2, int(.3 / dt)), int(.8 / dt) + 1)
    ac = [sum(on[k] * on[k + L] for k in range(0, n - L, 2)) for L in lags]
    acs = sorted(ac)
    pulse = (max(ac) / (acs[len(acs) // 2] or 1e-9) - 1) / 3 if ac else 0
    w = max(1, int(4 / dt))                 # stukjes van 4 seconden: bouwt het nummer op of blijft het vlak?
    blocks = [sum(g[i:i + w]) / len(g[i:i + w]) for i in range(0, n - w + 1, w)]
    bm = sum(blocks) / len(blocks) if blocks else m
    var = (sum((x - bm) ** 2 for x in blocks) / len(blocks)) ** .5 if blocks else 0
    c = lambda x: round(min(1.0, max(0.0, x)), 3)
    return [c((m - 110) / 70), c(sd / 25), c(dens / 8), c(pulse), c(var / 12)]


def norm(u):
    """Geeft ('release'|'label', schone_url) of None."""
    p = urlparse((u or '').strip())
    host = p.netloc.lower()
    if p.scheme not in ('http', 'https') or not host.endswith('.bandcamp.com'):
        return None
    if host.split('.')[0] in SKIP_HOSTS:
        return None
    path = p.path.rstrip('/')
    if re.fullmatch(r'/(album|track)/[A-Za-z0-9_%.\-]+', path):
        return 'release', f'https://{host}{path}'
    if path in ('', '/music'):
        return 'label', f'https://{host}'
    return None


def metas(t):
    d = {}
    for m in re.finditer(r'<meta\s[^>]*>', t):
        a = dict(re.findall(r'([\w:.\-]+)\s*=\s*"([^"]*)"', m.group(0)))
        k = a.get('property') or a.get('name')
        if k and 'content' in a:
            d.setdefault(k, html.unescape(a['content']))
    return d


def ld_offer(t):
    """Digitaal aanbod uit de gestructureerde gegevens van de pagina (terugval als de tekst niets oplevert)."""
    mm = re.search(r'<script type="application/ld\+json">(.*?)</script>', t, re.S)
    if not mm:
        return None
    try:
        rels = json.loads(mm.group(1)).get('albumRelease') or []
    except Exception:
        return None
    if isinstance(rels, dict):
        rels = [rels]
    for r in rels:
        if isinstance(r, dict) and r.get('musicReleaseFormat') == 'DigitalFormat' and isinstance(r.get('offers'), dict):
            return r['offers']
    return None


def parse_price(t):
    """Leest het aanbod voor de digitale download uit de zichtbare tekst van de pagina.
    Geeft (soort, bedrag, munt). Soorten: free, nyp (naam je prijs), min (vanaf), fixed, unknown."""
    s = re.sub(r'<(script|style)\b.*?</\1>', ' ', t, flags=re.S | re.I)
    s = html.unescape(re.sub(r'<[^>]+>', ' ', s))
    s = re.sub(r'\s+', ' ', s)
    m = re.search(r'(?:Buy|Pre-order) Digital (?:Album|Track)\s*(.{0,90})', s)
    if m:
        rest = re.split(r'Send as Gift|Buy |Pre-order|Purchasable|Includes|Download available|Streaming|\bLTD\b', m.group(1))[0]
        low = rest.lower()
        pm = re.search(r'([\u20ac$\u00a3])\s?(\d+(?:[.,]\d+)?)\s?([A-Z]{3})?', rest)
        if pm:
            amount = float(pm.group(2).replace(',', '.'))
            cur = pm.group(3) or {'\u20ac': 'EUR', '$': 'USD', '\u00a3': 'GBP'}[pm.group(1)]
            if amount == 0:
                return 'free', 0.0, cur
            return ('min' if 'or more' in low else 'fixed'), amount, cur
        if 'name your price' in low:
            return 'nyp', 0.0, ''
    if re.search(r'\bFree Download\b', s):
        return 'free', 0.0, ''
    o = ld_offer(t)
    if o:
        if str(o.get('availability', '')).endswith('SoldOut'):
            return 'soldout', 0.0, ''
        try:
            price = float(o.get('price'))
        except (TypeError, ValueError):
            price = None
        if price is not None:
            cur = o.get('priceCurrency', '') or ''
            if price == 0:
                return 'nyp', 0.0, cur
            minp = (o.get('priceSpecification') or {}).get('minPrice') if isinstance(o.get('priceSpecification'), dict) else None
            return ('min' if minp and float(minp) > 0 else 'fixed'), price, cur
    # geen digitaal aanbod, maar wel "Sold Out" (vinyl, cd, cassette): er is niets te koop
    if re.search(r'\bSold Out\b', s):
        return 'soldout', 0.0, ''
    return 'unknown', 0.0, ''


def bandcamp_stream(t):
    """De mp3-link (128 kbps) van het eerste beluisterbare nummer. Daarmee speelt de app de muziek zelf af en kan
    het beeld op de echte beat bewegen. Bandcamp geeft zo'n link maar een beperkte tijd: daarom ook stream_t."""
    mm = re.search(r'data-tralbum="([^"]*)"', t)
    if mm:
        try:
            for tr in json.loads(html.unescape(mm.group(1))).get('trackinfo') or []:
                f = (tr.get('file') or {}).get('mp3-128')
                if f and str(f).startswith('https://'):
                    return str(f)
        except Exception:
            pass
    mm = re.search(r'"mp3-128"\s*:\s*"(https:(?:\\?/){2}[^"\s]+)"', html.unescape(t))
    return mm.group(1).replace('\\/', '/') if mm else ''


def about_text(t):
    """Beschrijving en credits van de releasepagina (daarin staat bij een mix meestal de tracklijst)."""
    out = []
    mm = re.search(r'data-tralbum="([^"]*)"', t)
    if mm:
        try:
            c = json.loads(html.unescape(mm.group(1))).get('current') or {}
            out += [str(c.get('about') or ''), str(c.get('credits') or '')]
        except Exception:
            pass
    for m in re.finditer(r'<div class="tralbumData tralbum-(?:about|credits)"[^>]*>(.*?)</div>', t, re.S):
        out.append(html.unescape(re.sub(r'<[^>]+>', '\n', m.group(1))))
    return '\n'.join(out)


def stream_dur(t):
    """Lengte (s) van het nummer dat de app afspeelt (het eerste beluisterbare); 0 = onbekend."""
    mm = re.search(r'data-tralbum="([^"]*)"', t)
    try:
        for tr in json.loads(html.unescape(mm.group(1))).get('trackinfo') or [] if mm else []:
            if (tr.get('file') or {}).get('mp3-128'):
                return float(tr.get('duration') or 0)
    except Exception:
        pass
    return 0.0


def parse_release(t, url):
    m = metas(t)
    kind = rid = None
    mm = re.search(r'EmbeddedPlayer/(?:v=\d+/)?(album|track)=(\d+)', m.get('og:video', '') + ' ' + m.get('twitter:player', ''))
    if mm:
        kind, rid = mm.group(1), int(mm.group(2))
    else:
        try:
            j = json.loads(m.get('bc-page-properties', ''))
            kind, rid = ('album' if j['item_type'] == 'a' else 'track'), int(j['item_id'])
        except Exception:
            return None
    title, artist = m.get('og:title', ''), ''
    if ', by ' in title:
        title, artist = title.rsplit(', by ', 1)
    ld = {}
    mm = re.search(r'<script type="application/ld\+json">(.*?)</script>', t, re.S)
    if mm:
        try:
            ld = json.loads(mm.group(1))
        except Exception:
            ld = {}
    pub = ld.get('publisher')
    label = (pub.get('name') if isinstance(pub, dict) else None) or m.get('og:site_name', '')
    date = ''
    try:
        date = email.utils.parsedate_to_datetime(ld.get('datePublished', '')).date().isoformat()
    except Exception:
        pass
    tags = []
    for x in re.findall(r'bandcamp\.com/discover/([a-z0-9\-]+)\?from=tralbum', t):
        x = x.replace('-', ' ')
        if x not in tags:
            tags.append(x)
    fans = len(set(re.findall(r'bandcamp\.com/([A-Za-z0-9_\-]+)\?from=fanthanks', t)))
    related = []
    for x in re.findall(r'href="(https://[a-z0-9\-]+\.bandcamp\.com/(?:album|track)/[^"?#]+)\?from=footer', t):
        if x not in related:
            related.append(x)
    host = urlparse(url).netloc
    pk, pa, pc = parse_price(t)
    stream = bandcamp_stream(t)
    return {'key': kind[0] + str(rid), 'id': rid, 'kind': kind, 'url': url, 'title': title.strip(),
            'artist': artist.strip(), 'label': label.strip(), 'label_url': f'https://{host}',
            'cover': m.get('og:image', ''), 'tags': tags[:10], 'date': date, 'fans': fans, 'related': related,
            'price_kind': pk, 'price': pa, 'currency': pc, 'priced': int(time.time()),
            'stream': stream, 'stream_t': int(time.time()) if stream else 0, 'dur': stream_dur(t), 'tl': has_tracklist(about_text(t))}


def label_items(t, base):
    """Snelle weg: haalt titel, artiest en hoes van ALLE releases op een labelpagina in een keer.
    Zo levert een labelpagina tientallen releases op in plaats van een. De volledige gegevens
    (tags, prijs, supporters) komen later, wanneer de releasepagina zelf bekeken wordt."""
    m = metas(t)
    label = m.get('og:site_name') or m.get('og:title') or urlparse(base).netloc.split('.')[0]
    host = urlparse(base).netloc
    items = {}
    mm = re.search(r'data-client-items="([^"]*)"', t)
    if mm:
        try:
            for it in json.loads(html.unescape(mm.group(1))):
                kind, rid, pu = it.get('type'), it.get('id'), it.get('page_url')
                if kind not in ('album', 'track') or not rid or not pu:
                    continue
                art = it.get('art_id')
                items[kind[0] + str(rid)] = {
                    'key': kind[0] + str(rid), 'id': int(rid), 'kind': kind, 'url': urljoin(f'https://{host}/', pu),
                    'title': str(it.get('title') or '').strip(),
                    'artist': str(it.get('artist') or it.get('band_name') or '').strip(),
                    'cover': f'https://f4.bcbits.com/img/a{int(art):010d}_5.jpg' if art else ''}
        except Exception:
            pass
    for li in re.finditer(r'<li[^>]*data-item-id="(album|track)-(\d+)"[^>]*>(.*?)</li>', t, re.S):
        kind, rid, body = li.group(1), li.group(2), li.group(3)
        key = kind[0] + rid
        h = re.search(r'href="([^"?#]+)', body)
        if not h:
            continue
        img = re.search(r'<img[^>]*?(?:data-original|src)="(https://f4\.bcbits\.com/img/[^"]+)"', body)
        tt = re.search(r'<p class="title">(.*?)</p>', body, re.S)
        title, artist = '', ''
        if tt:
            a = re.search(r'<span class="artist-override">(.*?)</span>', tt.group(1), re.S)
            artist = html.unescape(re.sub(r'<[^>]+>', '', a.group(1))).strip() if a else ''
            title = html.unescape(re.sub(r'<[^>]+>', '', re.sub(r'<span class="artist-override">.*?</span>', '', tt.group(1), flags=re.S))).strip()
        old = items.get(key, {})
        items[key] = {'key': key, 'id': int(rid), 'kind': kind, 'url': old.get('url') or urljoin(f'https://{host}/', h.group(1)),
                      'title': old.get('title') or title, 'artist': old.get('artist') or artist,
                      'cover': old.get('cover') or (img.group(1) if img else '')}
    out = []
    for it in items.values():
        if not it['title'] or not norm(it['url']):
            continue
        it.update(artist=it['artist'] or html.unescape(label), label=html.unescape(label), label_url=f'https://{host}')
        out.append(it)
    return out


def parse_label(t, base):
    out = []

    def add(u):
        n = norm(urljoin(base + '/', u))
        if n and n[0] == 'release' and n[1] not in out:
            out.append(n[1])

    for m in re.finditer(r'href="((?:https://[a-z0-9\-]+\.bandcamp\.com)?/(?:album|track)/[^"?#]+)', t):
        add(m.group(1))
    mm = re.search(r'data-client-items="([^"]*)"', t)
    if mm:
        try:
            for it in json.loads(html.unescape(mm.group(1))):
                if it.get('page_url'):
                    add(it['page_url'])
        except Exception:
            pass
    return out


# ---------------------------------------------------------------- wachtrij en crawler
def enqueue(url, kind=None, via='', prio=False):
    """Zet een link in de wachtrij. Met prio=True komt hij vooraan (gebruikt rond gratis muziek)."""
    n = norm(url)
    if not n or is_bad(n[1]):
        return 0
    added = 1 if prio else int(time.time())
    if not prio and n[0] == 'label':
        added = 2              # een labelpagina levert tientallen releases in een keer: vroeg bekijken
    if not prio and n[0] == 'release':
        host = urlparse(n[1]).netloc
        if not q('SELECT 1 FROM releases WHERE url LIKE ? LIMIT 1', (f'https://{host}/%',)) and \
           not q("SELECT 1 FROM queue WHERE status='done' AND url LIKE ? LIMIT 1", (f'https://{host}/%',)):
            added = 2          # nieuw label/nieuwe artiest: eerst bekijken, zo groeit de database in de breedte
    new = run('INSERT OR IGNORE INTO queue(url,kind,status,via,added) VALUES(?,?,?,?,?)',
              (n[1], kind or n[0], 'pending', via, added))
    if prio and not new:
        run("UPDATE queue SET added=1 WHERE url=? AND status='pending' AND added>1", (n[1],))
    return new


def save_light(it, tags):
    """Bewaart een release van een labelpagina, maar overschrijft nooit volledige gegevens."""
    return run('''INSERT OR IGNORE INTO releases(key,id,kind,url,title,artist,label,label_url,cover,tags,date,fans,added)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
               (it['key'], it['id'], it['kind'], it['url'], it['title'][:160], it['artist'][:120], it['label'][:80],
                it['label_url'], it['cover'], json.dumps(tags), '', -1, int(time.time())))


def save_release(r, added=None):
    run('''INSERT OR REPLACE INTO releases(key,id,kind,url,title,artist,label,label_url,cover,tags,date,fans,price_kind,price,currency,priced,source,embed,stream,stream_t,bpm,beat0,feat,added)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,
                  COALESCE(?, (SELECT bpm FROM releases WHERE key=?), 0), COALESCE(?, (SELECT beat0 FROM releases WHERE key=?), 0),
                  COALESCE(?, (SELECT feat FROM releases WHERE key=?), ''),
                  COALESCE(?, (SELECT added FROM releases WHERE key=?), ?))''',
        (r['key'], r['id'], r['kind'], r['url'], r['title'], r['artist'], r['label'], r['label_url'],
         r['cover'], json.dumps(r['tags']), r['date'], r['fans'], r.get('price_kind', 'unknown'),
         r.get('price', 0) or 0, r.get('currency', ''), r.get('priced', 0) or 0,
         r.get('source', 'bandcamp'), r.get('embed', ''), r.get('stream', '') or '', r.get('stream_t', 0) or 0,
         r.get('bpm'), r['key'], r.get('beat0'), r['key'], r.get('feat'), r['key'], added, r['key'], int(time.time())))


# ---------------------------------------------------------------- andere bronnen: taken in de wachtrij
def enqueue_task(url, kind, via='', prio=False):
    return run('INSERT OR IGNORE INTO queue(url,kind,status,via,added) VALUES(?,?,?,?,?)',
               (url, kind, 'pending', via, 1 if prio else int(time.time())))


def as_list(v):
    if v is None:
        return []
    return [str(x) for x in v] if isinstance(v, list) else [str(v)]


def do_ia(task):
    """Internet Archive: netlabel-releases (vrij te beluisteren, vaak Creative Commons). Taak 'ia:<pagina>'."""
    page = int(task.split(':')[1])
    params = [('q', IA_QUERY), ('fl[]', 'identifier'), ('fl[]', 'title'), ('fl[]', 'creator'), ('fl[]', 'subject'),
              ('fl[]', 'publisher'), ('fl[]', 'date'), ('rows', IA_ROWS), ('page', page),
              ('sort[]', 'addeddate desc'), ('output', 'json')]
    j = json.loads(fetch('https://archive.org/advancedsearch.php?' + urlencode(params)))
    docs = (j.get('response') or {}).get('docs') or []
    n = 0
    for d in docs:
        ident = str(d.get('identifier') or '').strip()
        if not re.fullmatch(r'[A-Za-z0-9_.\-]+', ident):
            continue
        tags = []
        for t in as_list(d.get('subject')):
            for x in re.split(r'[;,]', t):
                x = x.strip().lower()
                if 1 < len(x) < 30 and x not in tags and x not in ('netlabel', 'netlabels', 'audio', 'music'):
                    tags.append(x)
        label = (as_list(d.get('publisher')) or ['netlabel (Internet Archive)'])[0][:80]
        save_release({
            'key': 'i' + ident, 'id': 0, 'kind': 'archive', 'url': 'https://archive.org/details/' + ident,
            'title': (as_list(d.get('title')) or [ident])[0][:160],
            'artist': ', '.join(as_list(d.get('creator')))[:120] or 'onbekende artiest',
            'label': label, 'label_url': '', 'cover': f'https://archive.org/services/img/{ident}',
            'tags': tags[:8], 'date': (as_list(d.get('date')) or [''])[0][:10], 'fans': -1,
            'price_kind': 'free', 'price': 0, 'currency': '', 'priced': int(time.time()),
            'source': 'archive', 'embed': f'https://archive.org/embed/{ident}'})
        n += 1
    if len(docs) >= IA_ROWS and page < IA_MAX_PAGES:
        enqueue_task(f'ia:{page + 1}', 'ia', 'archive')
    return f'Internet Archive pagina {page}: {n} releases'


def as_tags(v, limit=8):
    out = []
    for t in (v if isinstance(v, list) else re.split(r'[;,#]', str(v or ''))):
        t = (t.get('name') if isinstance(t, dict) else str(t or '')).strip().lower()
        if 1 < len(t) < 30 and t not in out:
            out.append(t)
    return out[:limit]


def audius_host():
    """Audius heeft meerdere servers; api.audius.co geeft een lijst. Onthouden voor een uur."""
    h, t = kv_get('audius_host', ''), int(kv_get('audius_host_t', '0'))
    if h and time.time() - t < 3600:
        return h
    try:
        hosts = [x for x in json.loads(fetch('https://api.audius.co')).get('data') or [] if str(x).startswith('https://')]
        h = random.choice(hosts) if hosts else AUDIUS_FALLBACK
    except RateLimited:
        raise
    except Exception:
        h = AUDIUS_FALLBACK
    kv_set('audius_host', h)
    kv_set('audius_host_t', str(int(time.time())))
    return h


def do_audius(task):
    """Audius: gratis te beluisteren muziekplatform met veel kleine producers. Taak 'au:<zoekterm>'."""
    term = task.split(':', 1)[1]
    j = json.loads(fetch(audius_host() + '/v1/tracks/search?' + urlencode({'query': term, 'app_name': 'onderlaag'})))
    n = 0
    for d in j.get('data') or []:
        tid, perma = str(d.get('id') or ''), str(d.get('permalink') or '')
        if not re.fullmatch(r'[A-Za-z0-9]+', tid) or not perma.startswith('/') or d.get('is_streamable') is False:
            continue
        u = d.get('user') or {}
        art = d.get('artwork') or {}
        tags = as_tags([d.get('genre') or ''] + as_tags(d.get('tags')) + [d.get('mood') or ''])
        if term.lower() not in tags:
            tags.insert(1, term.lower())
        if off_genre(tags) or is_mix(d.get('title'), tags) or is_long({'dur': d.get('duration') or 0, 'tl': has_tracklist(d.get('description'))}):   # mix = meerdere nummers
            continue
        name = str(u.get('name') or u.get('handle') or 'onbekende artiest')[:120]
        save_release({
            'key': 'u' + tid, 'id': 0, 'kind': 'audius', 'url': 'https://audius.co' + perma,
            'title': str(d.get('title') or '')[:160] or 'zonder titel', 'artist': name, 'label': name,
            'label_url': '', 'cover': str(art.get('480x480') or art.get('150x150') or ''),
            'tags': tags[:8], 'date': str(d.get('release_date') or '')[:10], 'fans': -1,
            'price_kind': 'free' if d.get('is_downloadable') else 'unknown', 'price': 0, 'currency': '',
            'priced': int(time.time()), 'source': 'audius',
            'embed': f'https://audius.co/embed/track/{tid}?flavor=card',
            'stream': f'{audius_host()}/v1/tracks/{tid}/stream?app_name=onderlaag', 'stream_t': 0})
        n += 1
    return f'Audius "{term}": {n} nummers'


def do_mixcloud(task):
    """Mixcloud: DJ-mixen, goed om nieuwe artiesten te leren kennen. Taak 'mx:<zoekterm>'."""
    term = task.split(':', 1)[1]
    j = json.loads(fetch('https://api.mixcloud.com/search/?' + urlencode({'q': term, 'type': 'cloudcast', 'limit': 50})))
    n = 0
    for d in j.get('data') or []:
        key, url = str(d.get('key') or ''), str(d.get('url') or '')
        if not re.fullmatch(r'/[A-Za-z0-9_\-]+/[^\s"<>]+/', key) or not url.startswith('https://www.mixcloud.com/'):
            continue
        u = d.get('user') or {}
        pic = d.get('pictures') or {}
        tags = as_tags(d.get('tags'))
        if term.lower() not in tags:
            tags.insert(0, term.lower())
        if off_genre(tags):
            continue
        name = str(u.get('name') or u.get('username') or 'onbekende dj')[:120]
        save_release({
            'key': 'm' + key, 'id': 0, 'kind': 'mix', 'url': url,
            'title': str(d.get('name') or '')[:160] or 'mix', 'artist': name, 'label': name, 'label_url': '',
            'cover': str(pic.get('extra_large') or pic.get('large') or pic.get('medium') or ''),
            'tags': tags[:8], 'date': str(d.get('created_time') or '')[:10], 'fans': -1,
            'price_kind': 'free', 'price': 0, 'currency': '', 'priced': int(time.time()), 'source': 'mixcloud',
            'embed': 'https://www.mixcloud.com/widget/iframe/?hide_cover=1&mini=1&light=1&feed=' + quote(key, safe='')})
        n += 1
    return f'Mixcloud "{term}": {n} mixen'


def mb_get(path, **params):
    params['fmt'] = 'json'
    return json.loads(fetch(MB_BASE + path + '?' + urlencode(params)))


def bandcamp_links(rels):
    out = []
    for r in rels or []:
        u = ((r.get('url') or {}).get('resource')) or ''
        if '.bandcamp.com' in u or r.get('type') == 'bandcamp':
            out.append(u)
    return out


def akey(name):
    return re.sub(r'\s+', ' ', (name or '').strip().lower())


def artist_update(name, **kw):
    k = akey(name)
    run('INSERT OR IGNORE INTO artist_info(k,name) VALUES(?,?)', (k, name))
    for f, v in kw.items():
        if f in ('labels', 'collabs', 'links'):
            old = json.loads((q('SELECT ' + f + ' v FROM artist_info WHERE k=?', (k,))[0]['v']) or '[]')
            v = (old + [x for x in v if x not in old])[:30]
            v = json.dumps(v, ensure_ascii=False)
        run('UPDATE artist_info SET ' + f + '=?, updated=? WHERE k=?', (v, int(time.time()), k))


VARIOUS = '89ad4ac3-39f7-470e-963a-56509c546377'


def do_mb(task):
    """MusicBrainz. Taak 'mb:<op>:<diepte>:<arg>' (arg kan ':' bevatten). Eén aanvraag per stap."""
    _, op, depth, arg = task.split(':', 3)
    depth = int(depth)
    if op == 'asearch':
        j = mb_get('artist', query=f'artist:"{arg}"', limit=3)
        hits = [a for a in j.get('artists', []) if int(a.get('score', 0)) >= 90 and akey(a.get('name')) == akey(arg)] \
            or [a for a in j.get('artists', []) if int(a.get('score', 0)) >= 95][:1]
        if not hits:
            artist_update(arg)
            return f'MusicBrainz: geen artiest gevonden voor {arg}'
        mbid = hits[0]['id']
        artist_update(arg, mbid=mbid)
        enqueue_task(f'mb:adetail:{depth}:{mbid}:{arg}', 'mb', 'mb', prio=depth == 0)
        return f'MusicBrainz: {arg} gevonden'
    if op == 'adetail':
        mbid, name = arg.split(':', 1)
        j = mb_get('artist/' + mbid, inc='url-rels')
        links = bandcamp_links(j.get('relations'))
        artist_update(name, mbid=mbid, links=links)
        for u in links:
            n = norm(u)
            if n:
                enqueue(n[1], n[0], 'mb:' + name, prio=True)
        enqueue_task(f'mb:arels:{depth}:{mbid}:{name}', 'mb', 'mb', prio=depth == 0)
        if depth < MB_MAX_DEPTH:
            enqueue_task(f'mb:acollab:{depth}:{mbid}:{name}', 'mb', 'mb', prio=depth == 0)
        return f'MusicBrainz: {name}: {len(links)} Bandcamp-link(s)'
    if op == 'arels':
        mbid, name = arg.split(':', 1)
        j = mb_get('release', artist=mbid, inc='labels', limit=100)
        seen = {}
        for r in j.get('releases', []):
            for li in r.get('label-info') or []:
                lb = li.get('label') or {}
                if lb.get('id') and lb.get('name') and lb['name'] != '[no label]':
                    seen[lb['id']] = lb['name']
        artist_update(name, labels=list(seen.values()))
        for lid, lname in list(seen.items())[:8]:
            enqueue_task(f'mb:ldetail:{depth}:{lid}:{lname}', 'mb', 'mb', prio=depth == 0)
        return f'MusicBrainz: {name}: {len(seen)} label(s)'
    if op == 'ldetail':
        lid, lname = arg.split(':', 1)
        j = mb_get('label/' + lid, inc='url-rels')
        links = bandcamp_links(j.get('relations'))
        for u in links:
            n = norm(u)
            if n:
                enqueue(n[1], n[0], 'mb-label:' + lname, prio=depth == 0)
        return f'MusicBrainz: label {lname}: {len(links)} Bandcamp-link(s)'
    if op == 'acollab':
        mbid, name = arg.split(':', 1)
        j = mb_get('recording', artist=mbid, inc='artist-credits', limit=100)
        others = {}
        for rec in j.get('recordings', []):
            for ac in rec.get('artist-credit') or []:
                a = ac.get('artist') or {}
                if a.get('id') and a['id'] not in (mbid, VARIOUS) and a.get('name'):
                    others[a['id']] = a['name']
        artist_update(name, collabs=list(others.values()))
        for oid, oname in list(others.items())[:4]:
            if akey(oname) != akey(name):
                enqueue_task(f'mb:adetail:{depth + 1}:{oid}:{oname}', 'mb', 'mb')
        return f'MusicBrainz: {name}: {len(others)} medewerker(s)'
    if op == 'lsearch':
        j = mb_get('label', query=f'label:"{arg}"', limit=3)
        hits = [x for x in j.get('labels', []) if int(x.get('score', 0)) >= 90 and akey(x.get('name')) == akey(arg)]
        if hits:
            enqueue_task(f'mb:ldetail:0:{hits[0]["id"]}:{arg}', 'mb', 'mb', prio=True)
        return f'MusicBrainz: label {arg} gezocht'
    return f'onbekende taak {task}'



def dig(now):
    """Elk uur: oude, obscure muziek opgraven. Haalt de VOLLEDIGE catalogus van een paar bekende labels
    (niet alleen de nieuwste releases) en zoekt via MusicBrainz verder bij artiesten met weinig supporters."""
    if now - int(kv_get('last_dig', '0')) < DIG_EVERY:
        return None
    kv_set('last_dig', str(now))
    labs = q("""SELECT label_url, COUNT(*) n FROM releases WHERE label_url!='' AND source='bandcamp'
                GROUP BY label_url ORDER BY RANDOM() LIMIT 40""")
    labs.sort(key=lambda x: x['n'])
    for x in labs[:4]:
        run("UPDATE queue SET status='pending', via='dig' WHERE url=? AND kind='label'", (x['label_url'],))
    arts = q("""SELECT artist FROM releases WHERE fans BETWEEN 0 AND 15 AND source='bandcamp'
                ORDER BY RANDOM() LIMIT 3""")
    for a in arts:
        enqueue_task('mb:asearch:0:' + a['artist'].replace(':', ' '), 'mb', 'dig')
        run("UPDATE queue SET status='pending' WHERE url=? AND status='done'", ('mb:asearch:0:' + a['artist'].replace(':', ' '),))
    enqueue_task('ia:1', 'ia', 'dig')
    return f'graven: {len(labs[:4])} labels volledig, {len(arts)} artiesten via MusicBrainz'


# Om de beurt: zo raken MusicBrainz, Audius, Mixcloud en nieuwe labels nooit achteraan
# een wachtrij van duizenden releases (elke soort krijgt vast een deel van de aanvragen).
# 'st' = afspeellinks verversen en de beat meten (geen echte wachtrij, zie stream_task).
# De helft van de beurten gaat naar afspeellinks: zonder werkende link start de muziek niet vanzelf.
TURNS = [('label',), ('st',), ('release',), ('st',), ('mb', 'au', 'ia'), ('st',), ('release',), ('st',),
         ('label',), ('st',), ('release',), ('st',), ('mb', 'au', 'ia'), ('st',), ('release',), ('st',)]
STREAM_FRESH = 18 * 3600   # Bandcamp-afspeellinks werken ongeveer een dag: na 18 uur vernieuwen


def stream_task(now):
    """Kiest een release waarvan de afspeellink ontbreekt of bijna verloopt, of waarvan de beat nog niet gemeten is.
    Om de beurt: links die bijna verlopen (zo blijft een vaste groep nummers speelbaar) en nieuwe."""
    rows = q("SELECT * FROM releases WHERE stream!='' AND (bpm=0 OR feat='') AND (source IN ('audius','archive') OR stream_t>?) LIMIT 1",
             (now - STREAM_FRESH,))
    if rows:
        return rows
    # Internet Archive: de mp3-link zoeken we een keer op, hij blijft geldig
    rows = q("SELECT * FROM releases WHERE source='archive' AND stream='' AND stream_t=0 LIMIT 1")
    if rows:
        return rows
    step = int(kv_get('st_turn', '0'))
    kv_set('st_turn', str(step + 1))
    old = "SELECT * FROM releases WHERE source='bandcamp' AND stream!='' AND stream_t<? ORDER BY stream_t LIMIT 1"
    new = "SELECT * FROM releases WHERE source='bandcamp' AND stream_t=0 AND tags NOT IN ('', '[]') ORDER BY RANDOM() LIMIT 1"
    # releases zonder tags van een label waarvan we nog niet weten of het dansmuziek maakt: zo wordt dat duidelijk
    unk = ("SELECT * FROM releases r WHERE source='bandcamp' AND stream_t=0 AND tags IN ('', '[]') AND NOT EXISTS "
           "(SELECT 1 FROM releases g WHERE g.label_url=r.label_url AND g.tags NOT IN ('', '[]')) ORDER BY RANDOM() LIMIT 1")
    order = [[old, new, unk], [new, unk, old], [unk, old, new]][step % 3]
    order.append("SELECT * FROM releases WHERE source='bandcamp' AND stream_t=0 ORDER BY RANDOM() LIMIT 1")
    for sql in order:
        rows = q(sql, (now - STREAM_FRESH,)) if '?' in sql else q(sql)
        if rows:
            return rows
    return []


def archive_stream(ident):
    """De eerste mp3 van een Internet Archive-item (liefst de kleinste versie, die laadt het snelst)."""
    j = json.loads(fetch('https://archive.org/metadata/' + quote(ident)))
    mp3 = [f for f in j.get('files') or [] if str(f.get('name', '')).lower().endswith('.mp3')]
    if not mp3:
        return ''
    first = sorted({str(f['name']) for f in mp3})[0].rsplit('/', 1)[-1].rsplit('.', 1)[0]
    same = [f for f in mp3 if str(f['name']).rsplit('/', 1)[-1].rsplit('.', 1)[0].startswith(first[:20])] or mp3
    f = min(same, key=lambda x: int(x.get('size') or 10 ** 12))
    return f'https://archive.org/download/{quote(ident)}/{quote(str(f["name"]))}'


def do_stream(row, now):
    """Afspeellink vernieuwen (volledige releasepagina) en, als dat nog niet gebeurde, de beat meten."""
    r, fresh = dict(row), row['source'] in ('audius', 'archive') or (row['stream'] and row['stream_t'] > now - STREAM_FRESH)
    if row['source'] == 'archive' and not row['stream']:
        st = archive_stream(row['url'].rsplit('/', 1)[-1])
        run('UPDATE releases SET stream=?, stream_t=? WHERE key=?', (st, now, row['key']))
        if not st:
            return f"geen mp3 op Internet Archive: {row['url']}"
        r = dict(row, stream=st)
    if not fresh:
        p = parse_release(fetch(row['url']), row['url'])
        if not p:
            run('UPDATE releases SET stream_t=? WHERE key=?', (now, row['key']))
            return f"geen speler gevonden: {row['url']}"
        if is_long(p):
            run('DELETE FROM releases WHERE key IN (?, ?)', (p['key'], row['key']))
            return f"verwijderd (mix: meerdere nummers in één bestand): {p['artist']} - {p['title']}"
        if not_club(p):
            run('DELETE FROM releases WHERE key IN (?, ?)', (p['key'], row['key']))
            mark_bad(p['label_url'] or row['label_url'])
            return f"verwijderd (geen dansmuziek): {p['artist']} - {p['title']} {p['tags'][:3]}"
        if p['key'] != row['key']:
            run('DELETE FROM releases WHERE key=?', (row['key'],))
        p['stream_t'] = now                   # ook zonder link: niet meteen opnieuw proberen
        save_release(p)
        r = dict(p, **({k: row[k] for k in ('bpm', 'beat0', 'feat')} if p['key'] == row['key'] else {'bpm': 0, 'feat': ''}))
    if r.get('stream') and (not r.get('bpm') or not r.get('feat')):
        try:
            b = fetch_bytes(r['stream'])
            bpm, b0 = (r['bpm'], r['beat0']) if r.get('bpm') else beat_grid(b)
            ft = json.dumps(audio_features(*mp3_loudness(b)))
        except Exception as e:
            kv_set('last_error', f"beat {r['url']}: {e}")
            run("UPDATE releases SET bpm=CASE WHEN bpm=0 THEN -1 ELSE bpm END, feat='[]' WHERE key=?", (r['key'],))
            return f"beat niet gemeten ({e}): {r.get('artist')} - {r.get('title')}"
        run('UPDATE releases SET bpm=?, beat0=?, feat=? WHERE key=?', (bpm or -1, b0, ft, r['key']))
        return f"beat: {r.get('artist')} - {r.get('title')}: {round(bpm) if bpm else 'geen vaste beat'}"
    return f"afspeellink vernieuwd: {r.get('artist')} - {r.get('title')}"



def next_task():
    step = int(kv_get('turn', '0'))
    kv_set('turn', str(step + 1))
    for i in range(len(TURNS)):
        kinds = TURNS[(step + i) % len(TURNS)]
        kinds = tuple(k for k in kinds if int(kv_get('pause_' + k, '0')) < time.time())
        if not kinds:
            continue
        if kinds == ('st',):
            rows = stream_task(int(time.time()))
            if rows:
                return [dict(rows[0], kind='st')]
            continue
        rows = q(f"SELECT * FROM queue WHERE status='pending' AND kind IN ({','.join('?' * len(kinds))}) "
                 "ORDER BY tries, added LIMIT 1", kinds)
        if rows:
            return rows
    busy = [k for k in ('mb', 'au', 'ia') if int(kv_get('pause_' + k, '0')) >= time.time()] or ['-']
    return q(f"SELECT * FROM queue WHERE status='pending' AND kind NOT IN ({','.join('?' * len(busy))}) "
             "ORDER BY tries, added LIMIT 1", busy)


def crawl_step():
    """Behandelt een item uit de wachtrij. Geeft een korte tekst, of None als er niets te doen is."""
    now = int(time.time())
    run("UPDATE queue SET status='pending' WHERE (kind IN ('label','au','mx') OR url='ia:1') AND status='done' AND last<?", (now - LABEL_RECHECK,))
    d = dig(now)
    if d:
        return d
    rows = next_task()
    if not rows:
        return recheck_one(now)
    row = rows[0]
    if row['kind'] == 'st':
        try:
            msg = do_stream(row, now)
            kv_set('last_crawl', str(now))
            return msg
        except RateLimited:
            raise
        except Exception as e:
            run('UPDATE releases SET stream_t=? WHERE key=?', (now, row['key']))
            kv_set('last_error', f"{row['url']}: {e}")
            return f"fout bij afspeellink: {row['url']} ({e})"
    url = row['url']
    try:
        if row['kind'] == 'ia':
            msg = do_ia(url)
            run("UPDATE queue SET status='done', last=? WHERE url=?", (now, url))
            kv_set('last_crawl', str(now))
            return msg
        if row['kind'] in ('mb', 'au', 'mx'):
            try:
                msg = {'mb': do_mb, 'au': do_audius, 'mx': do_mixcloud}[row['kind']](url)
            except RateLimited:
                # MusicBrainz, Audius of Mixcloud heeft het druk: alleen die bron 10 minuten laten rusten,
                # Bandcamp zoekt gewoon verder
                kv_set('pause_' + row['kind'], str(now + 600))
                return row['kind'] + " heeft het druk: 10 minuten pauze voor die bron"
            run("UPDATE queue SET status='done', last=? WHERE url=?", (now, url))
            kv_set('last_crawl', str(now))
            return msg
        t = fetch(url)
        if row['kind'] == 'release':
            r = parse_release(t, url)
            if r and is_long(r):
                run('DELETE FROM releases WHERE key=?', (r['key'],))
                msg = f"overgeslagen (mix: meerdere nummers in één bestand): {r['artist']} - {r['title']}"
            elif r and not_club(r):
                run('DELETE FROM releases WHERE key=?', (r['key'],))   # ook de lichte versie van de labelpagina weg
                mark_bad(r['label_url'])
                msg = f"overgeslagen (geen club/trippy): {r['artist']} - {r['title']} {r['tags'][:3]}"
            elif r:
                save_release(r)
                free = r['price_kind'] in ('free', 'nyp')     # waar gratis muziek is, zoeken we eerst verder
                if dance(r['tags']):                          # alleen verder zoeken vanaf echte dansmuziek
                    enqueue(r['label_url'], 'label', url, prio=free)
                total = q('SELECT COUNT(*) n FROM releases')[0]['n']
                if total < MAX_RELEASES and dance(r['tags']):
                    for u in r['related'][:6]:
                        enqueue(u, 'release', url, prio=free)
                msg = f"release: {r['artist']} - {r['title']}"
            else:
                msg = 'release zonder herkenbare gegevens'
        else:
            found = parse_label(t, url)
            src = q('SELECT tags FROM releases WHERE url=?', (row['via'],)) if row['via'] else []
            if not src:
                src = q("SELECT tags FROM releases WHERE label_url=? AND tags!='[]' LIMIT 1", (url,))
            tags = json.loads(src[0]['tags'])[:5] if src else []
            # releases van de labelpagina meteen bewaren, maar alleen als we weten dat het label dansmuziek maakt
            light = sum(save_light(it, tags) for it in label_items(t, url)) if dance(tags) else 0
            busy = q("SELECT COUNT(*) n FROM queue WHERE status='pending'")[0]['n']
            new = sum(enqueue(u, 'release', url) for u in found[:(400 if row['via'] == 'dig' else 60 if busy < 30 else 12)])
            msg = f'label {urlparse(url).netloc}: {light} releases bewaard, {new} in de wachtrij'
        run("UPDATE queue SET status='done', last=? WHERE url=?", (now, url))
        kv_set('last_crawl', str(now))
        return msg
    except RateLimited:
        raise
    except HTTPError as e:
        gone = e.code in (404, 410)
        run('UPDATE queue SET tries=tries+1, status=?, last=? WHERE url=?', ('error' if gone else 'pending', now, url))
        kv_set('last_error', f'{url}: HTTP {e.code}')
        return f'fout {e.code}: {url}'
    except Exception as e:
        run("UPDATE queue SET tries=tries+1, status=CASE WHEN tries>=2 THEN 'error' ELSE 'pending' END, last=? WHERE url=?", (now, url))
        kv_set('last_error', f'{url}: {e}')
        return f'fout: {url} ({e})'


def recheck_one(now):
    """Wachtrij leeg: controleer de oudste prijs opnieuw (gratis-acties komen en gaan)."""
    rows = q("SELECT url FROM releases WHERE priced<? AND COALESCE(source,'bandcamp')='bandcamp' ORDER BY priced LIMIT 1", (now - PRICE_RECHECK,))
    if not rows:
        return None
    url = rows[0]['url']
    try:
        r = parse_release(fetch(url), url)
        if r:
            save_release(r)
        else:
            run('UPDATE releases SET priced=? WHERE url=?', (now, url))
        kv_set('last_crawl', str(now))
        return f'prijs bijgewerkt: {url}'
    except RateLimited:
        raise
    except Exception as e:
        run('UPDATE releases SET priced=? WHERE url=?', (now, url))
        kv_set('last_error', f'{url}: {e}')
        return f'fout bij prijscontrole: {url}'


def crawler_loop(stop):
    while not stop.is_set():
        try:
            s = crawl_step()
        except RateLimited:
            kv_set('last_error', 'Bandcamp vroeg om te vertragen, 10 minuten pauze')
            stop.wait(600)
            continue
        except Exception as e:
            kv_set('last_error', str(e))
            stop.wait(30)
            continue
        stop.wait(DELAY if s else 60)


# ---------------------------------------------------------------- in- en uitvoer
def releases_list():
    out = []
    for r in q('SELECT * FROM releases ORDER BY added DESC'):
        r['tags'] = json.loads(r['tags'] or '[]')
        out.append(r)
    return out


ECB_URL = 'https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml'


def rates():
    """Wisselkoersen van de Europese Centrale Bank (1 EUR = x), hoogstens twee keer per dag opgehaald.
    De app rekent daarmee alle prijzen om naar de munt die je kiest."""
    try:
        old = json.loads(kv_get('rates', '{}'))
    except Exception:
        old = {}
    if old.get('t', 0) > time.time() - 12 * 3600:
        return old
    try:
        x = fetch(ECB_URL)
        rs = {c: float(v) for c, v in re.findall(r"currency=['\"]([A-Z]{3})['\"]\s+rate=['\"]([0-9.]+)['\"]", x)}
        d = re.search(r"time=['\"](\d{4}-\d{2}-\d{2})['\"]", x)
        if len(rs) > 10:
            rs['EUR'] = 1.0
            old = {'t': int(time.time()), 'date': d.group(1) if d else '', 'eur': rs}
            kv_set('rates', json.dumps(old))
    except Exception as e:
        kv_set('last_error', f'wisselkoersen: {e}')
    return old


def export_json(path):
    # ook de foutieve links bewaren, anders worden dode pagina's bij elke GitHub-run opnieuw geprobeerd
    queue = q("SELECT url,kind,status,via,added,tries,last FROM queue")
    Path(path).write_text(json.dumps({'generated': int(time.time()), 'releases': releases_list(), 'queue': queue,
                                      'artists': q('SELECT * FROM artist_info'), 'rates': rates(),
                                      'bad_labels': q('SELECT * FROM bad_labels')},
                                     ensure_ascii=False), encoding='utf-8')


def import_json(path):
    j = json.loads(Path(path).read_text(encoding='utf-8'))
    for r in j.get('releases', []):
        r.setdefault('related', [])
        save_release(r, r.get('added'))
    for a in j.get('artists', []):
        run('INSERT OR REPLACE INTO artist_info(k,name,mbid,labels,collabs,links,updated) VALUES(?,?,?,?,?,?,?)',
            (a['k'], a['name'], a.get('mbid', ''), a.get('labels', '[]'), a.get('collabs', '[]'), a.get('links', '[]'), a.get('updated', 0)))
    for x in j.get('bad_labels', []):
        run('INSERT OR REPLACE INTO bad_labels(label_url, n) VALUES(?, ?)', (x['label_url'], x['n']))
    for x in j.get('queue', []):
        run('INSERT OR IGNORE INTO queue(url,kind,status,via,added,tries,last) VALUES(?,?,?,?,?,?,?)',
            (x['url'], x['kind'], x.get('status', 'pending'), x.get('via', ''), x.get('added', 0), x.get('tries', 0), x.get('last', 0)))


def read_seeds():
    p = ROOT / 'seeds.txt'
    if p.exists():
        for line in p.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            low = line.lower()
            if low == '@archive':
                enqueue_task('ia:1', 'ia', 'seeds.txt', prio=True)
            elif low.startswith('audius:'):
                enqueue_task('au:' + line[7:].strip(), 'au', 'seeds.txt', prio=True)
            elif low.startswith('mixcloud:'):
                pass                      # Mixcloud = DJ-mixen: bewust niet meer
            elif low.startswith('artist:'):
                enqueue_task('mb:asearch:0:' + line[7:].strip(), 'mb', 'seeds.txt')
            elif low.startswith('label:'):
                enqueue_task('mb:lsearch:0:' + line[6:].strip(), 'mb', 'seeds.txt')
            else:
                enqueue(line, via='seeds.txt')


def stats():
    n = lambda sql: q(sql)[0]['n']
    return {'releases': n('SELECT COUNT(*) n FROM releases'),
            'pending': n("SELECT COUNT(*) n FROM queue WHERE status='pending'"),
            'labels': n("SELECT COUNT(*) n FROM queue WHERE kind='label'"),
            'errors': n("SELECT COUNT(*) n FROM queue WHERE status='error'"),
            'last_crawl': int(kv_get('last_crawl', '0')), 'last_error': kv_get('last_error', '')}


# ---------------------------------------------------------------- lokale server
LAST_PING = {'t': None}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT), **k)

    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = urlparse(self.path).path
        if p == '/api/ping':
            LAST_PING['t'] = time.time()
            return self._json({'ok': 1})
        if p == '/api/releases':
            return self._json(releases_list())
        if p == '/api/state':
            return self._json(json.loads(kv_get('state', '{"liked":[],"seen":[],"cart":[],"heard":[]}')))
        if p == '/api/stats':
            return self._json(dict(stats(), rates=rates()))
        if p == '/api/artist':
            name = parse_qs(urlparse(self.path).query).get('name', [''])[0]
            r = q('SELECT * FROM artist_info WHERE k=?', (akey(name),))
            if not r:
                return self._json({})
            r = r[0]
            return self._json({'name': r['name'], 'labels': json.loads(r['labels'] or '[]'),
                               'collabs': json.loads(r['collabs'] or '[]'), 'links': json.loads(r['links'] or '[]'),
                               'updated': r['updated']})
        if p.startswith('/api/'):
            return self._json({'error': 'onbekend'}, 404)
        if p == '/':
            self.path = '/index.html'
            p = '/index.html'
        if p.lstrip('/') in STATIC:
            return super().do_GET()
        self.send_error(404)

    def do_POST(self):
        p = urlparse(self.path).path
        if self.headers.get('X-Onderlaag') != '1':      # blokkeert aanvragen van andere websites
            return self._json({'error': 'verboden'}, 403)
        try:
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
        except Exception:
            return self._json({'error': 'ongeldige invoer'}, 400)
        if p == '/api/state':
            st = {k: list(body.get(k, [])) for k in ('liked', 'seen', 'cart', 'heard', 'later', 'recHist')}
            st['fb'] = body.get('fb') if isinstance(body.get('fb'), dict) else {}     # feedback voor de aanbevelingen
            kv_set('state', json.dumps(st))
            return self._json({'ok': True})
        if p == '/api/seed':
            n = norm(body.get('url', ''))
            if not n:
                return self._json({'ok': False, 'error': 'Dat is geen Bandcamp-link van een label, artiest of release.'})
            enqueue(n[1], n[0], 'handmatig')
            return self._json({'ok': True, 'kind': n[0], 'url': n[1]})
        if p == '/api/expand':      # zoek via MusicBrainz meer rond een artiest of label
            name = str(body.get('artist') or '').strip()[:100]
            lab = str(body.get('label') or '').strip()[:100]
            if name and ':' not in name:
                if not q('SELECT 1 FROM artist_info WHERE k=? AND updated>?', (akey(name), int(time.time()) - 7 * 86400)):
                    enqueue_task('mb:asearch:0:' + name, 'mb', 'app', prio=True)
                    run("UPDATE queue SET status='pending' WHERE url=? AND status='done'", ('mb:asearch:0:' + name,))
            if lab and ':' not in lab:
                enqueue_task('mb:lsearch:0:' + lab, 'mb', 'app', prio=True)
            return self._json({'ok': True})
        if p == '/api/open':      # opent de pagina of koopstap in je gewone browser (daar ben je bij Bandcamp ingelogd)
            urls = body.get('urls') or ([body['url']] if body.get('url') else [])
            clean = []
            for u in urls[:15]:
                n = norm(u)
                if re.fullmatch(r'https://(archive\.org/details/[A-Za-z0-9_.\-]+|audius\.co/[^\s"<>]+|www\.mixcloud\.com/[^\s"<>]+)', str(u)):
                    clean.append(str(u))
                elif n and n[0] == 'release':
                    clean.append(n[1] + ('' if body.get('page') else '?action=buy'))
            if not clean:
                return self._json({'ok': False, 'error': 'Geen geldige release.'})
            threading.Thread(target=open_many, args=(clean,), daemon=True).start()
            return self._json({'ok': True, 'n': len(clean)})
        self._json({'error': 'onbekend'}, 404)


def open_many(urls):
    for u in urls:
        webbrowser.open(u)
        time.sleep(0.8)


# ---------------------------------------------------------------- venster
def find_browser():
    cands = []
    if sys.platform == 'darwin':
        for n in ['Google Chrome', 'Microsoft Edge', 'Brave Browser', 'Chromium']:
            cands.append(f'/Applications/{n}.app/Contents/MacOS/{n}')
    elif sys.platform.startswith('win'):
        for base in filter(None, [os.environ.get('PROGRAMFILES'), os.environ.get('PROGRAMFILES(X86)'), os.environ.get('LOCALAPPDATA')]):
            cands += [base + r'\Google\Chrome\Application\chrome.exe', base + r'\Microsoft\Edge\Application\msedge.exe',
                      base + r'\BraveSoftware\Brave-Browser\Application\brave.exe']
    else:
        for n in ['google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'microsoft-edge', 'brave-browser']:
            p = shutil.which(n)
            if p:
                cands.append(p)
    return next((c for c in cands if os.path.exists(c)), None)


def open_window(url, device):
    exe = find_browser()
    w, h = SIZES[device]
    if exe:
        subprocess.Popen([exe, f'--app={url}', f'--window-size={w},{h}', f'--user-data-dir={DATA / "browser"}'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        import webbrowser
        print('Geen Chrome of Edge gevonden. Ik open je standaardbrowser; maak het venster zelf smaller.')
        webbrowser.open(url)


# ---------------------------------------------------------------- start
def main():
    ap = argparse.ArgumentParser(description='Onderlaag')
    ap.add_argument('device', nargs='?', default='iphone', choices=list(SIZES))
    ap.add_argument('--port', type=int, default=8137)
    ap.add_argument('--blijf', action='store_true', help='blijf draaien ook als het venster dicht is')
    ap.add_argument('--crawl', type=int, metavar='N', help='alleen N stappen zoeken, dan stoppen')
    ap.add_argument('--minuten', type=float, metavar='M', help='met --crawl: stop ook na M minuten')
    ap.add_argument('--export', metavar='PAD', help='schrijf alle releases naar dit json-bestand (met --crawl)')
    ap.add_argument('--geen-venster', action='store_true')
    a = ap.parse_args()

    init_db()
    if (ROOT / 'data.json').exists() and q('SELECT COUNT(*) n FROM releases')[0]['n'] == 0:
        import_json(ROOT / 'data.json')
    read_seeds()
    gone = purge_off_genre()
    if gone:
        print(f'{gone} releases verwijderd die niet bij club of trippy horen')

    if a.crawl is not None:
        end = time.time() + a.minuten * 60 if a.minuten else None
        for i in range(a.crawl):
            if end and time.time() > end:
                print('Tijd om, ik stop.')
                break
            try:
                s = crawl_step()
            except RateLimited as e:
                print(f'Bandcamp vraagt om te vertragen ({e}, {kv_get("rl_url", "")}); ik stop hier.')
                break
            if s is None:
                break
            print(s, flush=True)
            time.sleep(DELAY)
        if a.export:
            export_json(a.export)
            print('Geschreven:', a.export, stats())
        return

    server = None
    for port in range(a.port, a.port + 10):
        try:
            server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
            break
        except OSError:
            continue
    if not server:
        sys.exit('Geen vrije poort gevonden.')
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stop = threading.Event()
    threading.Thread(target=crawler_loop, args=(stop,), daemon=True).start()
    url = f'http://localhost:{server.server_address[1]}/index.html'
    print('Onderlaag draait op', url)
    if not a.geen_venster:
        open_window(url, a.device)
    try:
        while True:
            time.sleep(5)
            t = LAST_PING['t']
            if not a.blijf and t and time.time() - t > 180:
                print('Venster gesloten, ik stop.')
                break
    except KeyboardInterrupt:
        pass
    stop.set()
    server.shutdown()


if __name__ == '__main__':
    main()
