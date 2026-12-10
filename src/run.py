"""Pipeline completa: python -m src.run [--refresh]"""
import json
import sys

from . import fetch_overture, calibrate, fetch_comune, fetch_osm, fetch_places, notte, ordinanze, score, segnalazioni
from .common import OUTPUT


def main():
    refresh = "--refresh" in sys.argv
    print("1. download fonti open")
    fetch_comune.run(refresh)
    from .common import RAW, with_fallback
    with_fallback("osm_shops", RAW / "osm_shops.json", lambda: fetch_osm.run(refresh))
    with_fallback("overture_places", RAW / "overture_places.parquet", lambda: fetch_overture.run(refresh))
    fetch_places.run()
    # sempre: sono le novità più frequenti
    with_fallback("segnalazioni_osm", RAW / "segnalazioni_osm.json", lambda: segnalazioni.fetch(refresh=True))
    print("2. zone movida")
    _, tipo = ordinanze.load_zones()
    print(f"  zone: {tipo}")
    print("3. abbinamento, feature, punteggio")
    shops, pre = score.build()
    out = score.write(shops, pre)
    score.sample(out)
    cand = out[out.candidato]
    matched = cand.osm_id.notna()
    stats = {
        "negozi_ds49": int((~shops.Codice.str.contains("^(?:OSM|OVT|SEG):")).sum()),
        "negozi_solo_overture": int(shops.Codice.str.startswith("OVT:").sum()),
        "negozi_solo_osm": int(shops.Codice.str.startswith("OSM:").sum()),
        "candidati": int(len(cand)),
        "catene": int(out.catena.sum()),
        "tentati_abbinamento_pct": 100.0,
        "abbinati_osm": int(matched.sum()),
        "tasso_match_pct": round(100 * matched.mean(), 1),
        "match_per_tipo": cand.match_tipo.value_counts().to_dict(),
        "abbinati_overture": int(cand.ov_nome.notna().sum()),
        "chiusi_secondo_overture": int(out.ov_stato.eq("permanently_closed").sum()),
        "con_orari": int((cand.fonti_orari == "OSM").sum()),
        "dopo_mezzanotte": int(cand.dopo_mezzanotte.sum()),
        "fasce": cand.fascia.value_counts().to_dict(),
        "segnalazioni_lette": int(len(segnalazioni.load())),
    }
    (OUTPUT / "stats.json").write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(stats, indent=2, ensure_ascii=False))
    print("4. calibrazione")
    calibrate.run()
    print("5. sezioni Ho fame / Ho sete / Mi serve")
    try:  # facoltative: se qualcosa va storto la mappa dei minimarket esce lo stesso
        notte.run(refresh)
    except Exception as e:
        print(f"  ATTENZIONE sezioni notte non aggiornate: {type(e).__name__}: {e}")
    print("6. eventi della serata (Zero.eu)")
    try:  # facoltativi come il passo 5; importati qui, così un errore nel modulo non ferma il resto
        from . import eventi
        eventi.run()
    except Exception as e:
        print(f"  ATTENZIONE eventi non aggiornati: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
