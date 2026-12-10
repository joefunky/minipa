"""Rilevazione regionale del commercio (Regione Lombardia, esercizi di vicinato al 30/06), SOLO uso interno.

Dal file anagrafico degli esercizi di vicinato (Allegato F) prende, per Milano:
indirizzo, data di attivazione, superficie alimentare e non alimentare. Niente insegna, niente ATECO.
La licenza non è indicata: i dati servono solo a calcolare il punteggio e NON finiscono
né in web/ né nei CSV pubblicati (solo due colonne derivate: quota alimentare e anno di apertura).

Abbinamento al DS49: indirizzo -> coordinate con i civici del Comune (civici.py), poi il negozio DS49
entro 25 m con la stessa superficie totale (scarto massimo 1 m², o 10% sopra i 20 m²).
"""
import io
import re
import zipfile
from datetime import date

import numpy as np
import pandas as pd
import requests
from scipy.spatial import cKDTree

from .common import RAW, save_meta, to_utm, with_fallback

PAGINA = ("https://www.regione.lombardia.it/attivita-produttive-imprese/commercio/commercio-al-dettaglio-in-sede-fissa/"
          "consistenza-commercio-al-dettaglio-in-sede-fissa")
OUT = RAW / "regione_ev_milano.csv"
UA = {"User-Agent": "nightmap-opendata/0.1 (script; dati aperti)"}


def fetch(refresh=False):
    if OUT.exists() and not refresh:
        return OUT
    html = requests.get(PAGINA, headers=UA, timeout=60).text
    zips = sorted(set(re.findall(r'href="([^"]*Rilevaz_(?:OssCom_)?(\d{2})(\d{2})(\d{4})\.zip)"', html)),
                  key=lambda m: (m[3], m[2], m[1]))
    if not zips:
        raise RuntimeError("nessuno ZIP della rilevazione nella pagina regionale")
    url = zips[-1][0]
    url = url if url.startswith("http") else "https://www.regione.lombardia.it" + url
    z = zipfile.ZipFile(io.BytesIO(requests.get(url, headers=UA, timeout=120).content))
    nome = next(n for n in z.namelist() if re.search(r"EV_anag", n, re.I))
    d = pd.read_excel(z.open(nome))
    d.columns = [re.sub(r"[^a-z]+", "_", c.lower()).strip("_") for c in d.columns]
    d = d[d.comune.str.upper().str.strip() == "MILANO"]
    d.to_csv(OUT, index=False, encoding="utf-8")
    save_meta("regione_ev_milano", fonte="Regione Lombardia, rilevazione esercizi di vicinato (Allegato F)",
              url=url, file=nome, licenza="non indicata: solo uso interno", righe=len(d))
    return OUT


def load():
    try:
        with_fallback("regione_ev_milano", OUT, lambda: fetch(refresh=True))
    except Exception as e:
        print(f"  regione: non disponibile ({type(e).__name__}: {e})")
    if not OUT.exists():
        return None
    d = pd.read_csv(OUT, dtype=str)
    for c in ("sup_alimentari", "sup_non_alimentari", "sup_totale"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d["apertura"] = pd.to_datetime(d.data_attivaz_esercizio.fillna(d.data_autorizzazione), errors="coerce")
    return d


def abbina(shops):
    """Per ogni negozio DS49: quota di superficie alimentare e data di apertura secondo la Regione."""
    vuoto = pd.DataFrame({"rl_quota_alim": np.nan, "rl_apertura": pd.NaT}, index=shops.index)
    rl = load()
    if rl is None or rl.empty:
        return vuoto
    from . import civici
    g = rl.indirizzo.map(lambda a: civici.geocodifica(a) if isinstance(a, str) else None)
    ok = g.map(lambda x: bool(x) and x[2] in ("civico", "civico_vicino"))
    rl = rl[ok.to_numpy()].assign(lat=[x[0] for x in g[ok]], lon=[x[1] for x in g[ok]])
    print(f"  regione: {len(rl)} esercizi di vicinato milanesi con il civico trovato su {len(ok)}")
    ds = shops[~shops.Codice.astype(str).str.contains(":")]
    sup = pd.to_numeric(ds.superficie_vendita, errors="coerce").to_numpy()
    tree = cKDTree(to_utm(rl.lon, rl.lat))
    vicini = tree.query_ball_point(to_utm(ds.lon, ds.lat), 25)
    rl_sup, rl_xy = rl.sup_totale.to_numpy(), to_utm(rl.lon, rl.lat)
    ds_xy = to_utm(ds.lon, ds.lat)
    scelto = np.full(len(ds), -1)
    usati = set()
    # prima i negozi con la superficie più rara nel vicinato: meno ambiguità
    for i in np.argsort([len(v) for v in vicini]):
        if np.isnan(sup[i]):
            continue
        toll = max(1.0, 0.1 * sup[i]) if sup[i] > 20 else 1.0
        c = [j for j in vicini[i] if j not in usati and abs(rl_sup[j] - sup[i]) <= toll]
        if c:
            j = min(c, key=lambda j: (abs(rl_sup[j] - sup[i]), np.hypot(*(rl_xy[j] - ds_xy[i]))))
            scelto[i] = j
            usati.add(j)
    m = scelto >= 0
    out = vuoto.copy()
    idx = ds.index[m]
    sa, st = rl.sup_alimentari.to_numpy()[scelto[m]], rl.sup_totale.to_numpy()[scelto[m]]
    out.loc[idx, "rl_quota_alim"] = np.where(st > 0, sa / np.where(st > 0, st, 1), np.nan)
    out.loc[idx, "rl_apertura"] = rl.apertura.to_numpy()[scelto[m]]
    print(f"  regione: {m.sum()} negozi DS49 abbinati su {len(ds)}")
    return out


if __name__ == "__main__":
    import sys
    fetch(refresh="--refresh" in sys.argv)
    print(load().describe(include="all").T.head(12))
