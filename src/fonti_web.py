"""Fonte J: guide, articoli e directory sul web che citano minimarket aperti la sera o di notte.

data/manual/fonti_web.csv è compilato a mano o con ricerche mirate (non scraping):
- 22/11/2026: guida ZERO "I minimarket notturni" (aggiornata al 28/11/2019);
- 10/12/2026: ricerca su guide, blog e directory pubbliche (esclusi Google, Apple Maps, social).
Si usano solo indirizzo e orario di chiusura come prova; i nomi servono solo a chi legge il file.
Niente link che contengano nomi di persone (alcune directory li mettono nell'URL).
Le fonti web valgono poco e possono essere vecchie: il blocco orari arriva al massimo a 0,5.
"""
import re

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from .common import MANUAL, to_utm

RAGGIO = 25  # metri
B_ORARI = 0.5
B_IDENTIKIT = 0.6


def load():
    f = MANUAL / "fonti_web.csv"
    if not f.exists():
        return pd.DataFrame()
    w = pd.read_csv(f, sep=";", dtype=str).fillna("")
    w["lat"] = pd.to_numeric(w.lat, errors="coerce")
    w["lon"] = pd.to_numeric(w.lon, errors="coerce")
    return w.dropna(subset=["lat", "lon"]).reset_index(drop=True)


def _anno(r):
    m = re.match(r"(\d{4})", str(r.data_fonte))
    return m.group(1) if m else ""


def _dopo_mezzanotte(chiusura):
    c = str(chiusura).strip()
    # "dopo mezzanotte" = chiude oltre le 24:00 (00:01-05:59) o è aperto 24 ore; "00:00" è chiusura a mezzanotte
    return c == "24h" or (bool(re.match(r"^0[0-5]:\d\d$", c)) and c != "00:00")


def new_shops(shops, pre, area):
    """Voci della fonte senza un candidato entro 25 m: diventano record 'WEB:n' (negozio citato, da verificare)."""
    w = load()
    if w.empty:
        return shops, pre
    cand = shops.index[pre.to_numpy()]
    d, _ = cKDTree(to_utm(shops.loc[cand, "lon"], shops.loc[cand, "lat"])).query(
        to_utm(w.lon, w.lat), distance_upper_bound=RAGGIO)
    nuovi = w[~np.isfinite(d)]
    if nuovi.empty:
        return shops, pre
    rec = pd.DataFrame({"Codice": "WEB:" + nuovi.index.astype(str), "insegna": None, "indirizzo": nuovi.indirizzo,
                        "lon": nuovi.lon, "lat": nuovi.lat, "settore": "alimentare", "match_tipo": "fonte_web",
                        "osm_shop": "convenience"}).reset_index(drop=True)
    area(rec, shops, rec.lon, rec.lat)
    shops = pd.concat([shops, rec], ignore_index=True)
    pre = pd.concat([pre, pd.Series(True, index=range(len(rec)))], ignore_index=True)
    return shops, pre


def attach(shops):
    """-> (indice dei negozi abbinati, righe della fonte): tra i negozi entro 25 m quello con l'identikit più alto."""
    w = load()
    if w.empty:
        return [], w
    food = shops.index[shops.b_identikit > 0]
    tree = cKDTree(to_utm(shops.loc[food, "lon"], shops.loc[food, "lat"]))
    idx, rows = [], []
    for i, p in enumerate(to_utm(w.lon, w.lat)):
        near = [food[j] for j in tree.query_ball_point(p, RAGGIO)]
        if near:
            idx.append(shops.loc[near, "b_identikit"].idxmax())
            rows.append(i)
    return idx, w.iloc[rows].reset_index(drop=True)


def apply(shops):
    idx, w = attach(shops)
    shops["fonte_web"] = None
    if not idx:
        return shops, 0
    for i, r in zip(idx, w.itertuples()):
        anno = _anno(r)
        etichetta = f"{r.fonte} {anno}".strip()
        shops.at[i, "b_orari"] = max(shops.at[i, "b_orari"], B_ORARI)
        shops.at[i, "b_identikit"] = max(shops.at[i, "b_identikit"], B_IDENTIKIT)
        shops.at[i, "fonte_web"] = f"{etichetta}|{r.url}"
        if f"web ({etichetta})" not in str(shops.at[i, "fonti_orari"] or ""):
            shops.at[i, "fonti_orari"] = (str(shops.at[i, "fonti_orari"] or "") + f" web ({etichetta})").strip()
        if not shops.at[i, "chiusura_max"] and r.chiusura:
            shops.at[i, "chiusura_max"] = f"{r.chiusura} ({etichetta})"
        if _dopo_mezzanotte(r.chiusura):
            shops.at[i, "dopo_mezzanotte"] = True
    return shops, len(idx)
