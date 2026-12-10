"""Le tre sezioni della mappa notturna: Ho fame, Ho sete, Mi serve.

Unisce, per categoria, le fonti ufficiali (farmacie, tabacchi, fontanelle, bagni, carburanti),
OpenStreetMap, gli open data del Comune (DS250, DS58, DS59, DS251, DS252) e Overture.
Due punti della stessa categoria a meno di 40 m, da fonti diverse, sono lo stesso posto:
si tiene il primo (le fonti ufficiali vengono prima) e gli si aggiungono orari e nome degli altri.

I minimarket NON stanno qui: restano nella pipeline principale (score.py), con il loro punteggio.

Uscite: web/notte.js (per la mappa), data/output/notte_milano.csv e notte_riepilogo.csv.
"""
import json
import re
import time
from collections import defaultdict

import duckdb
import numpy as np
from scipy.spatial import cKDTree
import pandas as pd
import requests

from . import oh, segnalazioni
from .common import MANUAL, OUTPUT, RAW, WEB, load_meta, save_meta, with_fallback
from .score import _LEGAL

# categoria -> (sezione, emoji, sempre). "sempre" = di solito disponibile tutta la notte per natura
# (fontanelle, bancomat, distributori di sigarette, taxi, bici, pronto soccorso, self-service carburante).
CATS = {
    "Kebab": ("fame", "🥙", False), "Pizza al taglio / asporto": ("fame", "🍕", False),
    "Fast food, panini, piadine": ("fame", "🍔", False), "Gastronomia / rosticceria": ("fame", "🍗", False),
    "Panetteria / pasticceria": ("fame", "🥐", False), "Pizzeria": ("fame", "🍕", False),
    "Ristorante": ("fame", "🍝", False), "Gelateria": ("fame", "🍦", False),
    "Distributore cibo/bevande": ("fame", "🥤", False), "Supermercato": ("fame", "🛒", False),
    "Bar / pub": ("sete", "🍺", False), "Locale notturno": ("sete", "🪩", False),
    "Enoteca / bevande": ("sete", "🍷", False), "Fontanella": ("sete", "🚰", True),
    "Farmacia": ("serve", "💊", False), "Pronto soccorso": ("serve", "🏥", True),
    "Defibrillatore": ("serve", "❤️", False), "Bancomat": ("serve", "🏧", True),
    "Distributore sigarette": ("serve", "🚬", True), "Tabaccheria": ("serve", "🚬", False),
    "Distributore carburante": ("serve", "⛽", True), "Bagno pubblico": ("serve", "🚻", False),
    "Posteggio taxi": ("serve", "🚕", True), "Bici in condivisione": ("serve", "🚲", True),
    "Polizia / carabinieri": ("serve", "👮", False), "Altri distributori automatici": ("serve", "🎰", False),
}
# niente nome sulla mappa: spesso è una ragione sociale o il nome del titolare
SENZA_NOME = {"Farmacia", "Tabaccheria", "Distributore sigarette", "Bagno pubblico", "Fontanella", "Defibrillatore"}

# ---------------------------------------------------------------- download
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://overpass.private.coffee/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
# se nessun server Overpass risponde (succede dai server di GitHub) si usa data/seed/osm_notte.json, vedi with_fallback
QUERY = """
[out:json][timeout:300];
area["boundary"="administrative"]["admin_level"="8"]["name"="Milano"]->.a;
(
 nwr(area.a)["amenity"~"^(fast_food|restaurant|bar|pub|biergarten|nightclub|cafe|ice_cream|pharmacy|atm|bank|fuel|vending_machine|drinking_water|toilets|defibrillator|taxi|bicycle_rental|hospital|police)$"];
 nwr(area.a)["shop"~"^(supermarket|alcohol|beverages|bakery|pastry|tobacco)$"];
 nwr(area.a)["emergency"="defibrillator"];
);
out center tags;
"""
CKAN = "https://dati.comune.milano.it/api/3/action/package_show"
UFFICIALI = {  # open data del Comune: CC BY / CC0
    "ds501": "ds501_farmacie-nel-comune-di-milano",
    "ds690": "ds690-rivendite-tabacchi",
    "ds502": "ds502_fontanelle-nel-comune-di-milano",
    "ds630": "ds630-servizi-igienici-pubblici",
}
MIMIT = "https://www.mimit.gov.it/images/exportCSV/anagrafica_impianti_attivi.csv"  # IODL 2.0


def _fetch_osm():
    out, last = RAW / "osm_notte.json", None
    for url in OVERPASS:
        try:
            r = requests.post(url, data={"data": QUERY}, timeout=360, headers={"User-Agent": "minipa/0.1"})
            r.raise_for_status()
            d = r.json()
            out.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            save_meta("osm_notte", fonte="OpenStreetMap via Overpass", endpoint=url, licenza="ODbL",
                      elementi=len(d["elements"]), osm_base=d.get("osm3s", {}).get("timestamp_osm_base"))
            print(f"  osm notte: {len(d['elements'])} elementi")
            return out
        except Exception as e:  # server occupato: prova il prossimo
            last = e
            time.sleep(5)
    raise RuntimeError(f"Overpass non raggiungibile: {last}")


def _fetch_ckan(name):
    pkg = requests.get(CKAN, params={"id": UFFICIALI[name]}, timeout=60).json()["result"]
    res = next(r for r in pkg["resources"] if r.get("format", "").upper() == "CSV")
    r = requests.get(res["url"], timeout=300)
    r.raise_for_status()
    out = RAW / f"{name}.csv"
    out.write_bytes(r.content)
    save_meta(name, dataset=pkg["name"], titolo=pkg.get("title"), licenza=pkg.get("license_id"), url=res["url"],
              aggiornato_il=res.get("last_modified") or pkg.get("metadata_modified"))
    return out


def _fetch_mimit():
    r = requests.get(MIMIT, timeout=300, headers={"User-Agent": "minipa/0.1"})
    r.raise_for_status()
    out = RAW / "mimit_impianti.csv"
    out.write_bytes(r.content)
    save_meta("mimit_impianti", fonte="MIMIT anagrafica impianti carburante", url=MIMIT, licenza="IODL 2.0",
              estrazione=r.content[:40].decode("utf-8", "ignore").splitlines()[0])
    return out


def fetch(refresh=False):
    """Scarica le fonti in più. Ognuna è facoltativa: se manca, la sezione esce senza quella fonte."""
    jobs = {"osm_notte": (RAW / "osm_notte.json", _fetch_osm), "mimit_impianti": (RAW / "mimit_impianti.csv", _fetch_mimit)}
    jobs.update({n: (RAW / f"{n}.csv", lambda n=n: _fetch_ckan(n)) for n in UFFICIALI})
    for name, (out, job) in jobs.items():
        try:
            with_fallback(name, out, job if (refresh or not out.exists()) else (lambda out=out: out))
        except Exception as e:
            print(f"  ATTENZIONE {name}: non disponibile ({type(e).__name__}), si procede senza")


# ---------------------------------------------------------------- categorie per fonte
def _s(x):
    return x if isinstance(x, str) else ""


def osm_cat(t):
    a, s, cu, v = t.get("amenity"), t.get("shop"), _s(t.get("cuisine")).lower(), _s(t.get("vending"))
    if a == "fast_food":
        return "Kebab" if "kebab" in cu else "Pizza al taglio / asporto" if "pizza" in cu else "Fast food, panini, piadine"
    if a == "restaurant":
        return "Pizzeria" if "pizza" in cu else "Ristorante"
    if s in ("bakery", "pastry"):
        return "Panetteria / pasticceria"
    if a in ("bar", "pub", "biergarten", "cafe"):
        return "Bar / pub"
    if a == "nightclub":
        return "Locale notturno"
    if s == "supermarket":
        return "Supermercato"
    if s in ("alcohol", "beverages"):
        return "Enoteca / bevande"
    if a == "drinking_water":
        return "Fontanella"
    if a == "ice_cream":
        return "Gelateria"
    if a == "vending_machine":
        if "cigarettes" in v:
            return "Distributore sigarette"
        if re.search(r"drinks|food|sweets|snacks|coffee|water|pizza|milk|bread", v):
            return "Distributore cibo/bevande"
        if re.search(r"condoms|chemist", v):
            return "Altri distributori automatici"
        return None  # biglietti, parcheggi, sacchetti...
    if a == "pharmacy":
        return "Farmacia"
    if a == "atm" or (a == "bank" and t.get("atm") == "yes"):
        return "Bancomat"
    if a == "fuel":
        return "Distributore carburante"
    if s == "tobacco":
        return "Tabaccheria"
    if a == "toilets":
        return "Bagno pubblico"
    if a == "defibrillator" or t.get("emergency") == "defibrillator":
        return "Defibrillatore"
    if a == "taxi":
        return "Posteggio taxi"
    if a == "bicycle_rental":
        return "Bici in condivisione"
    if a == "hospital":
        return "Pronto soccorso" if t.get("emergency") == "yes" else None
    if a == "police":
        return "Polizia / carabinieri"
    return None


def overture_cat(c):
    if not isinstance(c, str):
        return None
    if c == "doner_kebab_restaurant":
        return "Kebab"
    if c == "pizza_restaurant":
        return "Pizzeria"
    if c == "pizza_delivery_service":
        return "Pizza al taglio / asporto"
    if c in ("fast_food_restaurant", "burger_restaurant", "sandwich_shop", "piadina_restaurant", "hot_dog_restaurant",
             "food_truck_stand"):
        return "Fast food, panini, piadine"
    if c in ("bakery", "donut_shop"):
        return "Panetteria / pasticceria"
    if c.endswith("_bar") or c in ("bar", "pub", "gastropub", "irish_pub", "bar_tabac"):
        return "Bar / pub"
    if c == "nightlife_venue":
        return "Locale notturno"
    if c == "liquor_store":
        return "Enoteca / bevande"
    if c == "pharmacy":
        return "Farmacia"
    if c == "atm":
        return "Bancomat"
    if c in ("gas_station", "fueling_station", "truck_gas_station"):
        return "Distributore carburante"
    if c == "tobacco_shop":
        return "Tabaccheria"
    if c == "emergency_department":
        return "Pronto soccorso"
    if c == "taxi_stand":
        return "Posteggio taxi"
    if c == "public_restroom":
        return "Bagno pubblico"
    if c == "ice_cream_shop":
        return "Gelateria"
    if c == "restaurant" or (c.endswith("_restaurant") and "equipment" not in c):
        return "Ristorante"
    return None


def ds250_cat(m):
    m = _s(m).upper()
    if "KEBAB" in m or "KEBAP" in m:
        return "Kebab"
    if "PIZZ" in m:
        return "Pizza al taglio / asporto"
    if re.search("PIADIN|PANIN|HAMBURG", m):
        return "Fast food, panini, piadine"
    if re.search("GASTRONOM|ROSTICC|ASPORTO", m):
        return "Gastronomia / rosticceria"
    if "GELAT" in m:
        return "Gelateria"
    if "PASTICC" in m:
        return "Panetteria / pasticceria"
    return None


def ds58_cat(t):
    t = _s(t).lower()
    if "pizz" in t:
        return "Pizzeria"
    if ("bar" in t and "gastr" not in t) or re.search("birr|wine|pub", t):
        return "Bar / pub"
    if re.search("ristor|tratt|oster|mensa", t):
        return "Ristorante"
    if re.search("tavola|fast|cibi cotti|gastr", t):
        return "Fast food, panini, piadine"
    if "gelat" in t:
        return "Gelateria"
    if "ballo" in t or "nottur" in t:
        return "Locale notturno"
    return None


def ds59_cat(t):
    t = _s(t).lower()
    return "Pizzeria" if "pizz" in t else "Ristorante" if re.search("ristor|tratt", t) else "Bar / pub" if "bar" in t else None


# ---------------------------------------------------------------- lettura fonti
COLS = ["categoria", "nome", "indirizzo", "orari_osm", "lat", "lon", "fonte", "id_fonte", "osm_id"]


def _frame(**kw):
    df = pd.DataFrame(kw)
    for c in COLS:
        if c not in df:
            df[c] = None
    return df[COLS][df.categoria.notna() & df.lat.notna()]


def _csv(name, **kw):
    f = RAW / f"{name}.csv"
    if not f.exists():
        return None
    return pd.read_csv(f, dtype=str, on_bad_lines="skip", **{"sep": ";", **kw})


def _num(s):
    return pd.to_numeric(s.str.replace(",", "."), errors="coerce")


def ufficiali():
    out = []
    d = _csv("ds501")
    if d is not None:
        out.append(_frame(categoria="Farmacia", indirizzo=d.INDIRIZZO, lat=_num(d.LATITUDINE), lon=_num(d.LONGITUDINE),
                          fonte="Comune DS501", id_fonte=d.CODICE_FARMACIA))
    d = _csv("ds690")
    if d is not None:
        d = d[d.Stato.eq("Attiva")]
        for cat, sub in (("Tabaccheria", d), ("Distributore sigarette", d[d["Distr. Automatico"].eq("SI")])):
            out.append(_frame(categoria=cat, indirizzo=sub.Indirizzo, lat=_num(sub.LAT_Y_4326), lon=_num(sub.LONG_X_4326),
                              fonte="Comune DS690", id_fonte=sub["Codice Impianto SETT"]))
    d = _csv("ds502")
    if d is not None:
        out.append(_frame(categoria="Fontanella", lat=_num(d.LAT_Y_4326), lon=_num(d.LONG_X_4326), fonte="Comune DS502",
                          id_fonte=d.objectID))
    d = _csv("ds630")
    if d is not None:
        out.append(_frame(categoria="Bagno pubblico", indirizzo=d.VIA, lat=_num(d.LAT_Y_4326), lon=_num(d.LONG_X_4326),
                          fonte="Comune DS630", id_fonte=d.OBJECTID))
    d = _csv("mimit_impianti", sep="|", skiprows=1)
    if d is not None:
        d = d[d.Comune.str.upper().eq("MILANO")]
        out.append(_frame(categoria="Distributore carburante", nome=d.Bandiera, indirizzo=d.Indirizzo,
                          lat=_num(d.Latitudine), lon=_num(d.Longitudine), fonte="MIMIT", id_fonte=d.idImpianto))
    return out


def osm():
    f = RAW / "osm_notte.json"
    if not f.exists():
        return []
    rows = []
    for e in json.loads(f.read_text(encoding="utf-8"))["elements"]:
        t = e.get("tags", {})
        cat = osm_cat(t)
        if not cat:
            continue
        c = e.get("center", e)
        rows.append(dict(categoria=cat, nome=t.get("name") or t.get("brand"), orari_osm=t.get("opening_hours"),
                         indirizzo=" ".join(filter(None, [t.get("addr:street"), t.get("addr:housenumber")])) or None,
                         lat=c.get("lat"), lon=c.get("lon"), fonte="OSM", id_fonte=f"{e['type']}/{e['id']}",
                         osm_id=f"{e['type']}/{e['id']}"))
    return [_frame(**pd.DataFrame(rows).to_dict("series"))] if rows else []


def comune():
    out = []
    d = _csv("ds250")
    if d is not None:
        out.append(_frame(categoria=d.des_merceologica_p.map(ds250_cat), indirizzo=d.Ubicazione, lat=_num(d.LAT_Y_4326),
                          lon=_num(d.LONG_X_4326), fonte="Comune DS250", id_fonte=d.Codice))
    for name, col, fn in (("ds58", "tipo_eser_storico_pe", ds58_cat), ("ds59", "settore_storico_pe", ds59_cat)):
        d = _csv(name)
        if d is not None:
            out.append(_frame(categoria=d[col].map(fn), nome=d.insegna, indirizzo=d.Ubicazione, lat=_num(d.LAT_Y_4326),
                              lon=_num(d.LONG_X_4326), fonte=f"Comune {name.upper()}", id_fonte=d.Codice))
    d = _csv("ds251")
    if d is not None:
        out.append(_frame(categoria="Panetteria / pasticceria", indirizzo=d.Ubicazione, lat=_num(d.LAT_Y_4326),
                          lon=_num(d.LONG_X_4326), fonte="Comune DS251", id_fonte=d.Codice))
    d = _csv("ds252")
    if d is not None:
        d = d[d.tipo_locale.str.contains("ballo|disco|nott", case=False, na=False)]
        out.append(_frame(categoria="Locale notturno", nome=d.insegna, indirizzo=d.Ubicazione, lat=_num(d.LAT_Y_4326),
                          lon=_num(d.LONG_X_4326), fonte="Comune DS252", id_fonte=d.Codice))
    return out


def overture():
    """Overture è scaricato per rettangolo: si tengono solo i punti dentro il confine del comune."""
    f = RAW / "overture_places.parquet"
    if not f.exists():
        return []
    con = duckdb.connect()
    sel = f"SELECT o.id, o.nome, o.categoria, o.fonti, o.operating_status, o.indirizzo, o.lon, o.lat FROM '{f.as_posix()}' o"
    try:
        con.execute("INSTALL spatial; LOAD spatial;")
        d = con.execute(f"{sel}, ST_Read('{(MANUAL / 'milano_confine.geojson').as_posix()}') m "
                        "WHERE ST_Contains(m.geom, ST_Point(o.lon, o.lat))").df()
    except Exception as e:  # senza estensione spatial: rettangolo dei negozi del Comune
        print(f"  ATTENZIONE confine di Milano non applicato ({type(e).__name__}), uso il rettangolo")
        d, box = con.execute(sel).df(), _milano()
        if box:
            d = d[d.lat.between(box[0], box[1]) & d.lon.between(box[2], box[3])]
    d["categoria"] = d.categoria.map(overture_cat)
    d = d[d.categoria.notna() & d.operating_status.fillna("open").eq("open")]
    # nomi presi solo da registri delle imprese (BrightQuery): possono essere nomi di persone, non si usano
    nome = d.nome.where(d.fonti.fillna("") != "BrightQuery")
    return [_frame(categoria=d.categoria, nome=nome, indirizzo=d.indirizzo, lat=d.lat, lon=d.lon, fonte="Overture",
                   id_fonte=d.id)]


# ---------------------------------------------------------------- unione
def _milano():
    """Filtro grezzo sul comune: Overture è scaricato per bbox. Uso l'inviluppo dei punti del Comune (DS49)."""
    d = _csv("ds49")
    if d is None:
        return None
    lat, lon = _num(d.LAT_Y_4326).dropna(), _num(d.LONG_X_4326).dropna()
    return lat.min() - .002, lat.max() + .002, lon.min() - .003, lon.max() + .003


SIGLA = {"OSM": "o", "Overture": "v", "MIMIT": "m", "Segnalazione": "s"}  # sigle corte per i codici: N-<sigla>-<id della fonte>


def sigla(src):
    return SIGLA.get(src) or src.replace("Comune DS", "c")


def indirizzo(s):
    """'Via Fatebenefratelli N. 16 (z.d. 1)' -> 'Via Fatebenefratelli 16' (formato del Comune)."""
    if not isinstance(s, str):
        return None
    s = re.sub(r"\s*\(z\.d\..*$", "", s)
    s = re.sub(r"\s*,\s*(isolato|accesso).*$", "", s, flags=re.I)
    return re.sub(r"\s+N\.\s+", " ", s).strip() or None


def nuovi(notes):
    """Posti nuovi segnalati dalla mappa (esito nuovo_altro) con una categoria nota."""
    n = notes[(notes.esito == "nuovo_altro") & notes.categoria.isin(list(CATS))]
    return [_frame(categoria=n.categoria, nome=n.negozio, lat=n.lat, lon=n.lon, fonte="Segnalazione",
                   id_fonte=n.note_id.astype(str))] if len(n) else []


def build():
    notes = segnalazioni.load()
    sources = ufficiali() + osm() + comune() + overture() + nuovi(notes)
    kept, grid = [], defaultdict(list)
    cell = lambda la, lo: (int(la / 0.00036), int(lo / 0.00051))  # celle di circa 40 m

    for df in sources:
        if df.empty:
            continue
        src = df.fonte.iloc[0]
        df = df.assign(indirizzo=df.indirizzo.map(indirizzo))
        for r in df.itertuples(index=False):
            i, j = cell(r.lat, r.lon)
            best, bd = None, 40 ** 2
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    for (cat, la, lo, k, s2) in grid[(i + di, j + dj)]:
                        dd = ((la - r.lat) * 111e3) ** 2 + ((lo - r.lon) * 78e3) ** 2
                        if cat == r.categoria and s2 != src and dd < bd:
                            best, bd = k, dd
            if best is not None:  # stesso posto da un'altra fonte: completa i campi vuoti
                K = kept[best]
                if src not in K["fonti"]:
                    K["fonti"] += f" + {src}"
                for c in ("nome", "indirizzo", "orari_osm", "osm_id"):
                    if not K.get(c) and isinstance(getattr(r, c), str):
                        K[c] = getattr(r, c)
                continue
            rec = r._asdict()
            rec["fonti"] = src
            rec["Codice"] = "N-" + re.sub(r"[^\w/]+", "-", f"{sigla(src)}-{r.id_fonte}")
            grid[(i, j)].append((r.categoria, r.lat, r.lon, len(kept), src))
            kept.append(rec)
    df = pd.DataFrame(kept)
    df["sezione"] = df.categoria.map(lambda c: CATS[c][0])

    # orari OSM -> settimana in minuti, chiusura massima, aperto dopo mezzanotte
    def hours(s):
        if not isinstance(s, str):
            return None, None, False
        try:
            week = oh.parse(s)
            cmax, dm, _ = oh.summary(week)
            return week, cmax, bool(dm)
        except Exception:
            return None, None, False
    h = df.orari_osm.map(hours)
    df["orari"] = h.map(lambda x: x[0])
    df["chiusura_max"] = h.map(lambda x: x[1])
    df["dopo_mezzanotte"] = h.map(lambda x: x[2])

    # segnalazioni dalla mappa (note OSM #minipa con codice N-...)
    # la nota di un posto nuovo vale anche come prima segnalazione del posto stesso
    notes = notes.assign(codice=notes.codice.where((notes.esito != "nuovo_altro") | (notes.codice != ""),
                                                   "N-s-" + notes.note_id.astype(str)),
                         esito=notes.esito.replace("nuovo_altro", "nuovo"))
    ev = segnalazioni.evidence(notes)
    ev = ev[ev.index.astype(str).str.startswith("N-")]
    df = df.join(ev, on="Codice")
    df["seg_notte"] = df.seg_aperti_notte.fillna(0).gt(0) & df.seg_chiusi_notte.fillna(0).eq(0) \
        & df.seg_aperto_max.fillna(0).ge(24 * 60)
    df = df[~df.seg_escludi.fillna(False).astype(bool)]

    # farmacie con distributore automatico notturno: un distributore OSM di farmaci/preservativi entro 25 m,
    # oppure una segnalazione dalla mappa (esito "distributore" con il codice della farmacia)
    vend = df[df.categoria == "Altri distributori automatici"]
    segd = set(notes.loc[notes.esito == "distributore", "codice"])
    df["distributore"] = False
    if len(vend):
        tree = cKDTree(np.c_[vend.lat * 111e3, vend.lon * 78e3])
        f = df.categoria == "Farmacia"
        d, _ = tree.query(np.c_[df.loc[f, "lat"] * 111e3, df.loc[f, "lon"] * 78e3])
        df.loc[f, "distributore"] = d <= 25
    df.loc[df.Codice.isin(segd) & (df.categoria == "Farmacia"), "distributore"] = True

    sempre = df.categoria.map(lambda c: CATS[c][2])
    df["stato"] = np.where(df.dopo_mezzanotte | df.seg_notte, "notte", np.where(sempre, "sempre", "altro"))
    df["nome_pubblico"] = [None if (c in SENZA_NOME or not isinstance(n, str) or _LEGAL.search(n)) else n.strip()
                           for c, n in zip(df.categoria, df.nome)]
    return df


def write(df):
    cols = ["Codice", "sezione", "categoria", "nome", "indirizzo", "orari_osm", "chiusura_max", "dopo_mezzanotte",
            "seg_notte", "stato", "lat", "lon", "fonti", "osm_id"]
    df[cols].to_csv(OUTPUT / "notte_milano.csv", index=False, encoding="utf-8-sig")
    riep = df.groupby(["sezione", "categoria"]).agg(punti=("Codice", "size"), con_orari=("orari_osm", "count"),
                                                    dopo_mezzanotte=("dopo_mezzanotte", "sum")).reset_index()
    riep.to_csv(OUTPUT / "notte_riepilogo.csv", index=False, encoding="utf-8-sig")

    # per la mappa: righe compatte [lat, lon, categoria, stato, nome, indirizzo, orari, codice, osm_id, fonti, flag]
    # flag: 1 = farmacia con distributore automatico notturno
    cats = list(CATS)
    st = {"notte": 0, "sempre": 1, "altro": 2}
    clean = lambda v: v if isinstance(v, str) and v.strip() else None
    rows = [[round(r.lat, 6), round(r.lon, 6), cats.index(r.categoria), st[r.stato], clean(r.nome_pubblico),
             clean(r.indirizzo), r.orari, r.Codice, clean(r.osm_id), "+".join(sigla(x) for x in r.fonti.split(" + ")),
             int(bool(r.distributore))]
            for r in df.itertuples(index=False)]
    meta = {k: load_meta(k) for k in ("osm_notte", "ds501", "ds690", "ds502", "ds630", "mimit_impianti")}
    data = {"cats": [[c, *CATS[c][:2]] for c in cats], "punti": rows, "meta": meta}
    (WEB / "notte.js").write_text("window.NOTTE=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";",
                                  encoding="utf-8")
    print(f"  notte: {len(df)} punti, {int((df.stato == 'notte').sum())} aperti dopo mezzanotte, "
          f"{int((df.stato == 'sempre').sum())} di solito sempre disponibili, "
          f"{int(df.distributore.sum())} farmacie con distributore notturno")
    return riep


def run(refresh=False):
    fetch(refresh)
    return write(build())


if __name__ == "__main__":
    import sys
    print(run("--refresh" in sys.argv).to_string(index=False))
