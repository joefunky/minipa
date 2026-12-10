"""Eventi della serata a Milano per la mappa (overlay "Stasera").

Fonti: i programmi dei locali in LOCALI (API WordPress pubbliche) e Zero.eu (https://zero.eu), licenza Creative Commons BY-NC-ND (https://zero.eu/it/corporate/content-licensing/).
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
TEMPO_ZERO = 600   # secondi al massimo per le pagine di Zero in un run: il resto al run dopo (la cache resta)
MAX_NOMINATIM = 120  # richieste a Nominatim al massimo per run (1 al secondo)
LUNGHI = 3         # giorni oltre i quali un evento è una mostra o una rassegna: non è "stasera"
CACHE = RAW / "eventi_zero.json"
GEO = RAW / "eventi_geocode.json"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
BOX = (45.38, 45.54, 9.04, 9.28)  # rettangolo di Milano: fuori non si mostra
SERA = 18           # eventi dei locali: solo quelli che iniziano dalle 18 (BASE fa anche brunch e mercatini)

# Programmazione dei locali dalle loro API pubbliche (WordPress). Nessuna licenza dichiarata: si prendono solo i fatti
# (titolo, data e ora, luogo) e il link alla pagina del locale, niente descrizioni né immagini. robots.txt non le blocca.
# tipo "tribe" = plugin The Events Calendar; "alcatraz" = eventi WordPress con campi acf.date / acf.starts_at.
LOCALI = [
    {"nome": "Arci Bellezza", "via": "Via Giovanni Bellezza 16", "tipo": "tribe",
     "url": "https://www.arcibellezza.it/wp-json/tribe/events/v1/events"},
    {"nome": "BASE Milano", "via": "Via Bergognone 34", "tipo": "tribe",
     "url": "https://base.milano.it/wp-json/tribe/events/v1/events"},
    {"nome": "Alcatraz", "via": "Via Valtellina 25", "tipo": "alcatraz",
     "url": "https://www.alcatrazmilano.it/wp-json/wp/v2/events"},
]


def _get(url, prove=3, **kw):
    for i in range(prove):
        try:
            r = requests.get(url, headers=UA, timeout=20, **kw)
            if r.status_code == 200:
                return r
            if r.status_code in (403, 404, 410):
                return None
        except requests.RequestException:
            pass
        if i < prove - 1:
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
    t0, falliti, lette = time.time(), 0, 0
    for i, u in enumerate(nuove):
        if time.time() - t0 > TEMPO_ZERO:
            print(f"  eventi Zero: tempo scaduto dopo {lette} pagine, le altre al prossimo run", flush=True)
            break
        r = _get(u, prove=1)
        if r is None:
            falliti += 1
            if falliti >= 10:  # Zero non risponde o ci blocca: inutile insistere
                print("  eventi Zero: 10 pagine di fila senza risposta, mi fermo", flush=True)
                break
        else:
            falliti, lette = 0, lette + 1
            cache[u] = _event(r.text)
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


_NOMI = 0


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
    global _NOMI
    if _NOMI >= MAX_NOMINATIM:  # non in cache e richieste finite: riprova al prossimo run (non si salva)
        return None
    res = None
    for q in ([f"{via}, Milano"] if via else []) + ([f"{ev['luogo']}, Milano"] if ev.get("luogo") else []):
        _NOMI += 1
        try:
            r = requests.get(NOMINATIM, params={"q": q, "format": "json", "limit": 1, "countrycodes": "it"},
                             headers=UA, timeout=20)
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


def _locale(loc, da, a):
    """Eventi di un locale tra le date da e a (ISO): [(titolo, inizio 'AAAA-MM-GGTHH:MM', fine 'AAAA-MM-GG', link)]."""
    out = []
    if loc["tipo"] == "tribe":
        r = _get(loc["url"], params={"start_date": da, "end_date": a + " 23:59:59", "per_page": 50})
        for e in (r.json().get("events", []) if r is not None else []):
            out.append((e["title"], e["start_date"][:16].replace(" ", "T"), e["end_date"][:10], e["url"]))
    elif loc["tipo"] == "alcatraz":
        for pag in (1, 2):  # gli eventi più recenti come pubblicazione sono quelli futuri
            r = _get(loc["url"], params={"per_page": 100, "page": pag, "orderby": "date", "order": "desc"})
            for e in (r.json() if r is not None else []):
                f = e.get("acf") or {}
                g = str(f.get("date") or "")
                if len(g) != 8 or f.get("canceled"):
                    continue
                giorno = f"{g[:4]}-{g[4:6]}-{g[6:]}"
                if da <= giorno <= a:
                    out.append((e["title"]["rendered"], f"{giorno}T{(f.get('starts_at') or '21:00')[:5]}", giorno, e["link"]))
    return out


def locali(da, a):
    ev = []
    from . import civici
    for loc in LOCALI:
        try:
            g = civici.geocodifica(loc["via"])
            if not g:
                print(f"  eventi {loc['nome']}: indirizzo non trovato nei civici")
                continue
            n = 0
            for t, ini, fin, u in _locale(loc, da, a):
                if int(ini[11:13] or 0) < SERA:
                    continue
                ev.append({"t": html.unescape(t).strip(), "i": ini, "f": fin, "l": loc["nome"], "v": loc["via"], "u": u,
                           "p": [round(g[0], 6), round(g[1], 6)], "s": loc["nome"]})
                n += 1
            print(f"  eventi {loc['nome']}: {n}")
        except Exception as e:  # un locale che non risponde non ferma gli altri
            print(f"  ATTENZIONE eventi {loc['nome']}: {type(e).__name__}: {e}")
    return ev


# Fonti oltre a Zero. Ognuna è una funzione (da, a) -> lista di eventi nel formato comune:
#   {"t": titolo, "i": "AAAA-MM-GGTHH:MM" (ora di Milano), "f": "AAAA-MM-GG" fine, "l": luogo, "v": via,
#    "u": link alla pagina, "p": [lat, lon], "s": nome della fonte mostrato nella scheda}
# Per aggiungerne una (es. Ticketmaster, solo se nell'ambiente c'è la chiave) basta appenderla qui.
SORGENTI = [locali]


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
                    "l": html.unescape(ev.get("luogo") or "").strip(), "v": html.unescape(ev.get("via") or "").strip(), "u": url, "p": pos, "s": "Zero.eu"})
    GEO.write_text(json.dumps(geo, ensure_ascii=False), encoding="utf-8")
    # altre fonti prima di Zero: nei doppioni vince la loro pagina, che ha l'ora giusta
    extra = []
    for f in SORGENTI:
        try:
            extra += f(da, a)
        except Exception as e:  # una fonte che si rompe non ferma le altre
            print(f"  ATTENZIONE eventi {f.__name__}: {type(e).__name__}: {e}")
    out = extra + out
    # stesso spettacolo due volte (due pagine di Zero, o Zero e il locale): entro 200 m, stesso giorno, un titolo contiene l'altro
    def _n(t):
        return re.sub(r"\W+", " ", t.lower()).strip()
    tenuti = []
    for e in out:
        if not any(abs(e["p"][0] - k["p"][0]) < 0.002 and abs(e["p"][1] - k["p"][1]) < 0.0027 and e["i"][:10] == k["i"][:10] and (_n(e["t"]) in _n(k["t"]) or _n(k["t"]) in _n(e["t"]))
                   for k in tenuti):
            tenuti.append(e)
    out = sorted(tenuti, key=lambda e: e["i"])
    data = {"fonte": "Zero.eu e programmi dei locali", "licenza": "Zero.eu: CC BY-NC-ND; locali: solo fatti e link", "generato": oggi.isoformat(), "eventi": out}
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
