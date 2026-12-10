"""Fonti A (DS49) e B (DS58) dal portale CKAN del Comune di Milano."""
import requests

from .common import RAW, save_meta, with_fallback

CKAN = "https://dati.comune.milano.it/api/3/action/package_show"
DATASETS = {
    "ds49": "f6764e63-4a8c-46f0-9dc8-7a671e0a3950",       # esercizi di vicinato in sede fissa
    "ds58": "ds58_economia_pubblici_esercizi_in_piano",    # pubblici esercizi in piano
    "ds59": "ds59-economia-pubblici-esercizi-fuori-piano",  # pubblici esercizi fuori piano (contesto)
    "ds252": "ds252-economia-locali-pubblico-spettacolo",   # locali di pubblico spettacolo (vita notturna)
    "ds250": "ds250-economia-artigianato-settore-alimentare",  # artigiani alimentari (segnale contrario)
    "ds251": "ds251-economia-panificatori",                 # panificatori (segnale contrario)
}
OPZIONALI = {"ds59", "ds252", "ds250", "ds251"}  # se mancano, la pipeline va avanti senza


def fetch(name, refresh=False):
    out = RAW / f"{name}.csv"
    if out.exists() and not refresh:
        return out
    pkg = requests.get(CKAN, params={"id": DATASETS[name]}, timeout=60).json()["result"]
    res = next(r for r in pkg["resources"] if r.get("format", "").upper() == "CSV")
    r = requests.get(res["url"], timeout=300)
    r.raise_for_status()
    out.write_bytes(r.content)
    save_meta(name, dataset=pkg["name"], titolo=pkg.get("title"), licenza=pkg.get("license_id"),
              url=res["url"], aggiornato_il=res.get("last_modified") or pkg.get("metadata_modified"))
    print(f"  {name}: {len(r.content)/1e6:.1f} MB")
    return out


def run(refresh=False):
    out = {}
    for n in DATASETS:
        try:
            out[n] = with_fallback(n, RAW / f"{n}.csv", lambda n=n: fetch(n, refresh))
        except Exception as e:
            if n not in OPZIONALI:
                raise
            print(f"  ATTENZIONE {n}: non disponibile ({type(e).__name__}), si procede senza")
    return out


if __name__ == "__main__":
    run(refresh=True)
