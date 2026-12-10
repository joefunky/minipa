"""Blocchi di feature 4.1-4.3 (4.4 Mapillary non attivo nella v1).

Vincolo etico (§2): l'insegna si usa SOLO per parole chiave merceologiche/orarie
e per riconoscere le catene. Nessuna feature su nomi, nazionalità o etnia.
"""
import re

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from . import oh
from .common import to_utm
from .ordinanze import in_zone

KEYWORDS = re.compile(r"\b(?:mini ?market|market|food|drinks?|h ?24|24 ?h|24/7|alimentari|"
                      r"frutta e verdura|bazar|express)\b", re.I)
# Catene. I marchi corti o ambigui (MD, Pam, U2, Coop...) valgono solo a inizio nome:
# altrimenti "MD" intercetterebbe abbreviazioni di nomi propri e "coop" le cooperative.
CHAINS_ANY = re.compile(r"\b(?:carrefour|conad|esselunga|lidl|eurospin|il gigante|tigros|despar|eurospar|interspar|"
                        r"bennet|penny|natura ?s[iì]|aldi|basko|sapori ?& ?dintorni|viaggiator goloso|tuod[iì])\b", re.I)
CHAINS_START = re.compile(r"^\s*(?:ok\s+)?(?:md|pam|u2|prix|metro|sigma|simply|crai|coop|unes|iper|in'?s|a&o|"
                          r"il centro|todis|ekom|dimar|famila)\b(?![.'])", re.I)


def is_chain(*names):
    return any(isinstance(n, str) and (CHAINS_ANY.search(n) or CHAINS_START.search(n)) for n in names)


def settore(s):
    # formati visti: "AlimentareNon Alimentare" (ago 2026), "alimentare,non alimentare" (dic 2026)
    s = "".join(ch for ch in (s if isinstance(s, str) else "").lower() if ch.isalpha())
    if s == "misto" or ("nonalimentare" in s and "alimentare" in s.replace("nonalimentare", "", 1)):
        return "misto"
    if s.startswith("alimentare"):
        return "alimentare"
    if "monopolio" in s:
        return "monopolio"
    return "non alimentare"


def block_identikit(df):
    sup = pd.to_numeric(df.superficie_vendita, errors="coerce")
    ateco = df.codice_ateco.fillna("").str.startswith("47.11")
    sett = df.settore.isin(["alimentare", "misto"])
    names = df.insegna.fillna("") + " " + df.osm_name.fillna("") + " " + df.ov_nome.fillna("")
    kw = names.str.contains(KEYWORDS)
    osm_conv = df.osm_shop.isin(["convenience"]) | df.ov_categoria.eq("convenience_store")
    osm_alc = df.osm_shop.isin(["alcohol", "supermarket"]) | df.ov_categoria.isin(["grocery_store", "liquor_store"])
    # Overture dice negozio specializzato (forno, macelleria, enoteca...): non è un minimarket
    specialist = df.ov_categoria.notna() & df.ov_categoria.ne("") & ~df.ov_categoria.isin(
        ["convenience_store", "grocery_store", "liquor_store", "market", "food_and_beverage_store"])
    # firma emersa dai minimarket notturni noti (guida ZERO): settore misto e superficie minima
    misto_piccolo = (df.settore == "misto") & (sup <= 40)
    # superficie: i notturni noti stanno quasi tutti sotto i 50 m² (87%), metà sotto i 28
    b = (0.45 * ateco + 0.15 * (df.settore == "alimentare") + 0.25 * (df.settore == "misto") + 0.15 * misto_piccolo
         + 0.25 * kw + 0.25 * osm_conv + 0.10 * osm_alc
         + np.where(sup <= 50, 0.15, np.where(sup <= 100, 0.05, 0)))
    # anno di apertura (rilevazione regionale, uso interno): tra i negozi notturni noti solo il 4% ha aperto
    # prima del 2000, contro il 16% degli altri alimentari; metà ha aperto dal 2019 in poi (11/12/2026)
    if "rl_apertura" in df:
        anno = pd.to_datetime(df.rl_apertura, errors="coerce").dt.year
        b = b + np.where(anno < 2000, -0.15, np.where(anno >= 2010, 0.05, 0))
    # serve almeno un segnale alimentare: senza, il negozio non è candidato
    b = np.where(ateco | sett | kw, b, 0).clip(0, 1)
    # Nota 10/12/2026: "panificatore o artigiano allo stesso civico" (DS250/DS251) NON entra nel punteggio:
    # nei palazzi con molti negozi allo stesso civico segnava 2.286 candidati su 8.034. Resta solo come informazione.
    b = np.where(specialist & ~kw & ~osm_conv, b * 0.5, b)
    catena = pd.Series([is_chain(*r) for r in zip(df.insegna, df.osm_name, df.osm_brand, df.ov_nome)], index=df.index)
    return pd.Series(np.where(catena, 0, b), index=df.index), catena


def pe_counts(df, pe):
    tree = cKDTree(to_utm(pe.lon, pe.lat))
    return np.array([len(x) for x in tree.query_ball_point(to_utm(df.lon, df.lat), 200)])


def block_contesto(df, n_pe, n_spett=None):
    """Bar e ristoranti entro 200 m (DS58+DS59), locali di pubblico spettacolo entro 300 m (DS252), zone movida."""
    pct = pd.Series(n_pe).rank(pct=True).to_numpy()
    zona = in_zone(df.lon, df.lat)
    if n_spett is None:
        return pd.Series(0.7 * pct + 0.3 * (zona != ""), index=df.index), zona
    sp = pd.Series(n_spett).rank(pct=True).to_numpy()
    return pd.Series(0.5 * pct + 0.2 * sp + 0.3 * (zona != ""), index=df.index), zona


def count_within(df, pts, raggio):
    if pts is None or pts.empty:
        return None
    tree = cKDTree(to_utm(pts.lon, pts.lat))
    return np.array([len(x) for x in tree.query_ball_point(to_utm(df.lon, df.lat), raggio)])


def stesso_civico(df, *others):
    """True se allo stesso CodiceVia + civico (numero) c'è un record degli altri dataset."""
    def key(d):
        return d.CodiceVia.astype(str).str.strip() + "|" + d.Civico.astype(str).str.extract(r"(\d+)")[0].fillna("")
    chiavi = set()
    for o in others:
        if o is not None and not o.empty:
            chiavi |= set(key(o))
    if "CodiceVia" not in df:
        return pd.Series(False, index=df.index)
    return key(df).isin(chiavi) & df.CodiceVia.notna()


def block_orari(df):
    weeks = df.osm_opening_hours.map(lambda s: oh.parse(s) if s else None)
    summ = weeks.map(oh.summary)
    cmax = summ.map(lambda x: x[0]).astype(float)
    dopo = summ.map(lambda x: x[1]).astype(bool)
    h24 = summ.map(lambda x: x[2]).astype(bool)
    b = np.select([h24, cmax >= 1440, cmax >= 1320], [1.0, 0.8, 0.5], 0.0)
    b = np.where(cmax.isna(), 0.0, b)
    return pd.Series(b, index=df.index), weeks, cmax, dopo, h24
