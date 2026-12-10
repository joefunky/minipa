"""Eventi della serata a Milano per la mappa (overlay "Stasera").

Fonte: Zero.eu (https://zero.eu), licenza Creative Commons BY-NC-ND (https://zero.eu/it/corporate/content-licensing/).
Si usano solo titolo, data e ora, luogo e link alla pagina di Zero, con la fonte citata su ogni evento. Niente descrizioni.

Come si leggono: robots.txt di Zero vieta solo gli URL con parametri. L'indice https://zero.eu/sitemap.xml elenca le
sitemap mensili degli eventi (sitemap-pt-evento-AAAA-MM.xml). Si leggono le ultime MESI sitemap, si tengono le pagine
che finiscono in ",milano/" e da ogni pagina si prende il blocco JSON-LD @type Event. Una richiesta al secondo.
Le pagine già lette restano in cache (data/raw/eventi_zero.json), quindi ogni notte si scaricano solo quelle nuove.

Attenzione: Zero scrive l'ora con +00:00 ma è l'ora di Milano. Gli eventi di più giorni hanno l'ora 00:00.

Indirizzi -> coordinate con i civici del Comune (DS634, src/civici.py); se non basta, Nominatim (1 richiesta al secondo, cache per indirizzo in data/raw/eventi_geocode.json).
Uscita: web/eventi.js con gli eventi da ieri a GIORNI giorni avanti; la mappa sceglie quelli della serata.
"""
import html
import json
import re
import time
from datetime import date, timedelta

import requests

from .common import RAW, WEB, save_meta

UA = {"User-Agent": "nightmap-opendata/0.1 (script, non browser; mappa di dati aperti)"}  # Nominatim chiede un UA che identifichi l'applicazione
SITEMAP = "https://zero.eu/sitemap.xml"
MESI = 3            # sitemap mensili da leggere (sono per mese di pubblicazione, non di evento)
GIORNI = 3          # eventi da pubblicare: da ieri a oggi + GIORNI
MAX_NUOVE = 900    # pagine nuove al massimo per run (al primo giro ~15 minuti)
LUNGHI = 3         # giorni oltre i quali un evento è una mostra o una rassegna: non è "stasera"
CACHE = RAW / "eventi_zero.json"
GEO = RAW / "eventi_geocode.json"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
BOX = (45.38, 45.54, 9.04, 9.28)  # rettangolo di Milano: fuori non si mostra


def _get(url, **kw):
    for i in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=30, **kw)
            if r.status_code == 200:
                return r
            if r.status_code in (403, 404, 410):
                return None
        except requests.RequestException:
            pass
        time.sleep(3 * (i + 1))
    return None


def _load(f):
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _event(html):
    """Primo blocco JSON-LD di tipo Event nella pagina."""
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            d = json.loads(block.strip())
        except ValueError:
            continue
        for x in (d if isinstance(d, list) else d.get("@graph", [d])):
            if isinstance(x, dict) and "Event" in str(x.get("@type", "")):
                loc = x.get("location") or {}
                loc = loc[0] if isinstance(loc, list) else loc
                addr = loc.get("address") or {}
                if isinstance(addr, str):
                    addr = {"streetAddress": addr}
                return {"titolo": x.get("name"), "inizio": x.get("startDate"), "fine": x.get("endDate"),
                        "luogo": loc.get("name"), "via": addr.get("streetAddress"),
                        "citta": addr.get("addressLocality") or "Milano"}
    return None


def fetch():
    cache = _load(CACHE)
    idx = _get(SITEMAP)
    if idx is None:
        raise RuntimeError("sitemap di Zero non raggiungibile")
    maps = sorted(set(re.findall(r"https://zero\.eu/sitemap-pt-evento-\d{4}-\d{2}\.xml", idx.text)))[-MESI:]
    urls = []
    for m in reversed(maps):  # prima il mese più recente: se si supera MAX_NUOVE restano fuori le pagine vecchie
        r = _get(m)
        time.sleep(1)
        if r is not None:
            urls += [u for u in re.findall(r"<loc>([^<]+)</loc>", r.text) if u.rstrip("/").endswith(",milano")]
    nuove = [u for u in dict.fromkeys(urls) if u not in cache][:MAX_NUOVE]
    print(f"  eventi Zero: {len(urls)} pagine milanesi nelle ultime {len(maps)} sitemap, {len(nuove)} nuove da leggere")
    for i, u in enumerate(nuove):
        r = _get(u)
        cache[u] = _event(r.text) if r is not None else None
        time.sleep(1)
        if i % 100 == 99:
            CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    # la cache tiene solo le pagine ancora nelle sitemap lette
    keep = set(urls)
    cache = {u: v for u, v in cache.items() if u in keep}
    CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    save_meta("eventi_zero", fonte="Zero.eu, pagine evento (JSON-LD)", licenza="CC BY-NC-ND", sitemap=maps,
              pagine=len(cache))
    return cache


def _geocode(ev, geo):
    via = re.sub(r"\s+,", ",", ev.get("via") or "").strip()
    key = f"{via}|{ev.get('luogo') or ''}"
    if via:  # prima i civici del Comune (DS634, locale); "via" senza civico è inaffidabile: si passa a Nominatim
        try:
            from . import civici
            g = civici.geocodifica(via)
        except Exception:
            g = None
        if g and g[2] in ("civico", "civico_vicino"):
            return [round(g[0], 6), round(g[1], 6)]
    if key in geo:
        return geo[key]
    res = None
    for q in ([f"{via}, Milano"] if via else []) + ([f"{ev['luogo']}, Milano"] if ev.get("luogo") else []):
        try:
            r = requests.get(NOMINATIM, params={"q": q, "format": "json", "limit": 1, "countrycodes": "it"},
                             headers=UA, timeout=30)
            time.sleep(1.1)
            j = r.json() if r.status_code == 200 else []
        except (requests.RequestException, ValueError):
            j = []
        if j:
            la, lo = float(j[0]["lat"]), float(j[0]["lon"])
            if BOX[0] <= la <= BOX[1] and BOX[2] <= lo <= BOX[3]:
                res = [round(la, 6), round(lo, 6)]
                break
    geo[key] = res
    return res


def write(cache):
    geo = _load(GEO)
    oggi = date.today()
    da, a = (oggi - timedelta(days=1)).isoformat(), (oggi + timedelta(days=GIORNI)).isoformat()
    out = []
    for url, ev in cache.items():
        if not ev or not ev.get("inizio") or not ev.get("titolo"):
            continue
        ini = ev["inizio"][:16]                 # "2026-12-16T19:00": ora di Milano (l'offset +00:00 è sbagliato)
        fin = (ev.get("fine") or ev["inizio"])[:10]
        if fin < da or ini[:10] > a:
            continue
        # mostre e rassegne di settimane non sono "stasera": restano solo gli eventi di al massimo 3 giorni
        if (date.fromisoformat(fin) - date.fromisoformat(ini[:10])).days > LUNGHI:
            continue
        pos = _geocode(ev, geo)
        if not pos:
            continue
        out.append({"t": html.unescape(ev["titolo"]).strip(), "i": ini, "f": fin,
                    "l": html.unescape(ev.get("luogo") or "").strip(), "v": html.unescape(ev.get("via") or "").strip(), "u": url, "p": pos})
    GEO.write_text(json.dumps(geo, ensure_ascii=False), encoding="utf-8")
    out.sort(key=lambda e: e["i"])
    # Zero a volte ha due pagine per lo stesso spettacolo: stesso posto, stesso giorno, un titolo contiene l'altro
    def _n(t):
        return re.sub(r"\W+", " ", t.lower()).strip()
    tenuti = []
    for e in out:
        if not any(e["p"] == k["p"] and e["i"][:10] == k["i"][:10] and (_n(e["t"]) in _n(k["t"]) or _n(k["t"]) in _n(e["t"]))
                   for k in tenuti):
            tenuti.append(e)
    out = tenuti
    data = {"fonte": "Zero.eu", "licenza": "CC BY-NC-ND", "generato": oggi.isoformat(), "eventi": out}
    (WEB / "eventi.js").write_text("window.EVENTI=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";",
                                   encoding="utf-8")
    print(f"  eventi: {len(out)} tra {da} e {a}")
    return out


def run():
    try:
        cache = fetch()
    except Exception as e:  # Zero non risponde: si usano le pagine già lette
        print(f"  ATTENZIONE eventi: {type(e).__name__}: {e}, uso la cache")
        cache = _load(CACHE)
    return write(cache)


if __name__ == "__main__":
    run()
