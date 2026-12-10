"""Geocodifica locale degli indirizzi di Milano con i numeri civici del Comune (DS634, CC BY).

Trasforma "Via Tortona 27", "V.le Monza 82", "Piazza Duomo (Del) N. 15" o "Via Ugo Foscolo 3"
in coordinate, senza servizi esterni (niente Nominatim, niente limiti di una richiesta al secondo).

    from src import civici
    civici.geocodifica("Viale Papiniano 23")  # -> (45.45..., 9.16..., "civico") oppure None

Qualità del risultato:
    "civico"        il numero esiste (con la lettera o la barra, se c'erano e combaciano)
    "civico_vicino" il numero non esiste: civico più vicino sullo stesso lato della via (al massimo 10 numeri)
    "via"           nessun numero utile: punto centrale dei civici della via
"""
import io
import re
import unicodedata
import zipfile
from functools import lru_cache

import pandas as pd
import requests
from rapidfuzz import fuzz, process

from .common import RAW, save_meta, with_fallback

CKAN = "https://dati.comune.milano.it/api/3/action/package_show"
DATASET = "ds634-numeri-civici-coordinate"
OUT = RAW / "ds634.csv"

# abbreviazioni dei tipi di via -> forma piena, come nel campo TIPO del DS634
TIPI = {"V": "VIA", "VIA": "VIA", "VLE": "VIALE", "VIALE": "VIALE", "CSO": "CORSO", "C": "CORSO", "CORSO": "CORSO",
        "P": "PIAZZA", "PZA": "PIAZZA", "PZZA": "PIAZZA", "PIAZZA": "PIAZZA", "PLE": "PIAZZALE", "PIAZZALE": "PIAZZALE",
        "PTTA": "PIAZZETTA", "PIAZZETTA": "PIAZZETTA", "LGO": "LARGO", "LARGO": "LARGO", "VLO": "VICOLO",
        "VICOLO": "VICOLO", "GALL": "GALLERIA", "GALLERIA": "GALLERIA", "ALZAIA": "ALZAIA", "RIPA": "RIPA",
        "BASTIONI": "BASTIONI", "PASSAGGIO": "PASSAGGIO", "STRADA": "STRADA", "VIADOTTO": "VIADOTTO",
        "CASCINA": "CASCINA", "CORTE": "CORTE", "QUARTIERE": "QUARTIERE", "FORO": "FORO", "SPALTO": "SPALTO",
        "VIALETTO": "VIALETTO", "PASSAGGIO": "PASSAGGIO", "ROTONDA": "ROTONDA", "PONTE": "PONTE"}
# parole che non distinguono una via: articoli e preposizioni (servono a far combaciare
# "Foscolo Ugo" con "Ugo Foscolo" e "Duomo (Del)" con "del Duomo")
VUOTE = {"DI", "DE", "DEL", "DELLA", "DELLE", "DEI", "DEGLI", "DELL", "D", "LA", "LE", "LO", "IL", "I", "GLI", "L",
         "E", "ED", "AL", "ALLA", "ALLE", "AI", "AGLI", "DA", "DAL", "DALLA", "S", "SAN", "SANTA", "SANTO", "SANT"}


def fetch(refresh=False):
    if OUT.exists() and not refresh:
        return OUT
    pkg = requests.get(CKAN, params={"id": DATASET}, timeout=60).json()["result"]
    res = next(r for r in pkg["resources"] if r.get("format", "").upper() == "CSV")
    r = requests.get(res["url"], timeout=300)
    r.raise_for_status()
    data = r.content
    if data[:2] == b"PK":  # il "CSV" del portale è uno ZIP con dentro il CSV
        z = zipfile.ZipFile(io.BytesIO(data))
        data = z.read(next(n for n in z.namelist() if n.lower().endswith(".csv")))
    OUT.write_bytes(data)
    save_meta("ds634", dataset=pkg["name"], titolo=pkg.get("title"), licenza=pkg.get("license_id"), url=res["url"],
              aggiornato_il=res.get("last_modified") or pkg.get("metadata_modified"))
    return OUT


def _plain(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9 ]+", " ", s.replace("'", " ")).split()


def chiave(nome):
    """Nome della via (senza tipo) -> chiave: parole significative in ordine alfabetico."""
    return " ".join(sorted(t for t in _plain(nome) if t not in VUOTE)) or " ".join(_plain(nome))


@lru_cache(maxsize=1)
def _indice():
    """-> (dizionario (tipo, chiave) -> DataFrame dei civici, dizionario chiave -> tipi, elenco delle chiavi)."""
    with_fallback("ds634", OUT, lambda: fetch(refresh=not OUT.exists()))
    d = pd.read_csv(OUT, sep=";", dtype=str, encoding="utf-8", on_bad_lines="skip")
    d = d[d.STATOCIVICO.fillna("").str.startswith("Applicato") & d.LAT_WGS84.notna()]
    d = d.assign(lat=pd.to_numeric(d.LAT_WGS84.str.replace(",", "."), errors="coerce"),
                 lon=pd.to_numeric(d.LONG_WGS84.str.replace(",", "."), errors="coerce"),
                 num=pd.to_numeric(d.NUMERO, errors="coerce"),
                 suff=(d.LETTERA.fillna("") + d.BARRA.fillna("")).str.upper(),
                 tipo=d.TIPO.fillna("").map(lambda x: " ".join(_plain(x))),
                 chiave=d.DESCRITTIVO.fillna(d.DENOMINAZIONE).map(chiave)).dropna(subset=["lat", "lon", "num"])
    per_via = {k: g[["num", "suff", "lat", "lon"]].reset_index(drop=True) for k, g in d.groupby(["tipo", "chiave"])}
    tipi = d.groupby("chiave").tipo.unique().map(list).to_dict()
    # parola -> chiavi che la contengono: per "Via Alemagna" -> "ALEMAGNA EMILIO", "Via G.C. Procaccini" -> "PROCACCINI ..."
    parole = {}
    for k in tipi:
        for w in k.split():
            parole.setdefault(w, set()).add(k)
    return per_via, tipi, list(tipi), parole


_SPENTO = False


def _indice_sicuro():
    """Come _indice(), ma senza eccezioni: None se DS634 non è raggiungibile e non c'è una copia.
    Dopo il primo fallimento non riprova (eventi.py chiama geocodifica centinaia di volte)."""
    global _SPENTO
    if _SPENTO:
        return None
    try:
        return _indice()
    except Exception as e:
        _SPENTO = True
        print(f"  ATTENZIONE civici DS634 non disponibili ({type(e).__name__}): geocodifica locale spenta")
        return None


_NUM = re.compile(r"(?:^|[\s,])(?:N\.?\s*|NR\.?\s*|NUM\.?\s*)?(\d{1,4})\s*([A-Z](?![A-Z]))?\s*(?:/\s*([A-Z0-9]+))?(?:N\d+)?\s*$")


def _parti(indirizzo):
    """'V.le Monza 82/A, 20127 Milano' -> ('VIALE', 'MONZA', 82, 'A')."""
    s = re.split(r",\s*(?:\d{5}|MILANO|MI\b)", str(indirizzo), maxsplit=1, flags=re.I)[0]
    s = re.sub(r"\(\s*z\.d\..*$", "", s, flags=re.I)
    s = re.sub(r"\s*,?\s*isolato.*$", "", s, flags=re.I).strip(" ,")
    # formato del Comune: "Via Solferino N. 16 con ingresso in via san marco" -> dopo il numero c'è solo rumore
    m = re.search(r"\bN\.\s*(\d+\s*[A-Za-z]?(?:\s*/\s*\w+)?)", s)
    if m:
        s = s[:m.start()] + " " + re.sub(r"(?i)(\d+)N\d+", r"\1", m.group(1))
    # l'articolo tra parentesi del formato del Comune ("Duomo (Del)") non conta per la chiave: basta togliere le parentesi
    s = re.sub(r"\(([^)]*)\)", r" \1 ", s)
    up = " ".join(unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().upper().split())
    num, suff = None, ""
    m = _NUM.search(up)
    if m:
        num, suff = int(m.group(1)), (m.group(2) or "") + (m.group(3) or "")
        up = up[:m.start()].strip(" ,")
    tok = _plain(up)
    tipo = ""
    if tok:
        t0 = re.sub(r"[^A-Z]", "", tok[0])
        if t0 in TIPI:
            tipo, tok = TIPI[t0], tok[1:]
    return tipo, " ".join(tok), num, suff


def _via(tipo, nome, idx):
    per_via, tipi, chiavi, parole = idx
    k = chiave(nome)
    if not k:
        return None
    if k not in tipi:
        # 1) le parole lunghe dell'indirizzo stanno tutte in una sola via (nome di battesimo o iniziali mancanti)
        lunghe = [w for w in k.split() if len(w) > 1]
        cand = set.intersection(*(parole.get(w, set()) for w in lunghe)) if lunghe else set()
        if tipo:
            cand = {c for c in cand if tipo in tipi[c]} or cand
        if not cand:
            # 1b) al contrario: la via del Comune ha meno parole ("Via Plinio Caio Secondo" -> "PLINIO")
            q = set(k.split())
            sub = [c for w in lunghe for c in parole.get(w, ()) if set(c.split()) <= q]
            if sub:
                top = max(len(c.split()) for c in sub)
                cand = {c for c in sub if len(c.split()) == top}
        if len(cand) == 1:
            k = cand.pop()
        else:  # 2) nome scritto in modo diverso: il più simile, solo se molto simile
            best = process.extractOne(k, list(cand) or chiavi, scorer=fuzz.token_sort_ratio, score_cutoff=88)
            if not best:
                return None
            k = best[0]
    t = tipo if tipo in tipi[k] else (tipi[k][0] if len(tipi[k]) == 1 or not tipo else None)
    if t is None:  # tipo diverso (es. "Via" scritto per un "Viale"): va bene solo se la via è una sola
        return None
    return per_via[(t, k)]


def geocodifica(indirizzo):
    """Indirizzo di Milano -> (lat, lon, qualita) oppure None se la via non si trova."""
    if not isinstance(indirizzo, str) or not indirizzo.strip():
        return None
    idx = _indice_sicuro()
    if idx is None:
        return None
    tipo, nome, num, suff = _parti(indirizzo)
    g = _via(tipo, nome, idx)
    if g is None or g.empty:
        return None
    if num is not None:
        same = g[g.num == num]
        if len(same):
            hit = same[same.suff == suff] if suff else same[same.suff == ""]
            r = (hit if len(hit) else same).iloc[0]
            return round(float(r.lat), 6), round(float(r.lon), 6), "civico"
        lato = g[(g.num % 2) == (num % 2)]
        if len(lato):
            r = lato.iloc[(lato.num - num).abs().argsort().iloc[0]]
            if abs(r.num - num) <= 10:
                return round(float(r.lat), 6), round(float(r.lon), 6), "civico_vicino"
    return round(float(g.lat.mean()), 6), round(float(g.lon.mean()), 6), "via"


if __name__ == "__main__":
    import sys
    for a in sys.argv[1:] or ["Viale Papiniano 23", "V.le Monza 82", "Piazza Duomo (Del) N. 15", "Via Ugo Foscolo 3",
                              "C.so di Porta Vittoria 23", "Via Lago di Nemi 25", "P.le Siena 5", "Via Tabacchi 33"]:
        print(f"{a!r:35} -> {geocodifica(a)}")
