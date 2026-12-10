# MiNight Milano (ex MiniPa) — v1

Mappa di cosa è aperto la sera e la notte a Milano: minimarket indipendenti, cibo, bar e servizi (sezioni Ho fame / Ho sete / Mi serve). Il nome pubblico è **MiNight** (logo "MiNi", dal 10/12/2026); nel codice restano il tag `#minipa` delle note OSM e le chiavi `minipa_*` del telefono. Parte dai dati aperti e cresce con le segnalazioni di chi è a Milano. La specifica (`HANDOFF_pakibo_milano.md`) resta solo in locale, fuori dal repository.

**Cartella:** il progetto sta nella radice di `20261121_MINIPA/`, senza la sottocartella `minipa/`, perché la cartella è dedicata solo a questo.

## Come si lancia

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m src.run            # usa i file già scaricati in data/raw/
.venv\Scripts\python -m src.run --refresh  # scarica di nuovo DS49, DS58 e OSM
```

Poi apri `web/index.html` con doppio clic. Non serve nessuna build. Serve la connessione a internet per Leaflet e per le tile della mappa.

## Fonti e licenze

| Fonte | Uso | Licenza | Data dei dati |
|---|---|---|---|
| A. DS49 – Esercizi di vicinato in sede fissa (Comune di Milano, CKAN) | universo dei negozi, identikit | CC BY 4.0 | risorsa aggiornata il 31/08/2026 |
| B. DS58 – Pubblici esercizi in piano (Comune di Milano, CKAN) | densità di bar e ristoranti entro 200 m | CC BY 4.0 | 31/08/2026 |
| C. Ordinanze movida 2026 | zone movida | atti del Comune | estiva 11/06–02/11/2026, Duomo/Arco 31/07–29/08/2026 |
| D. OpenStreetMap (Overpass) | orari (`opening_hours`), tipo di negozio | ODbL | snapshot del 21/11/2026 |
| I. Overture Maps Places (release mensile, letta con DuckDB) | nome usato online, categoria (minimarket/alimentari/specializzato), stato "chiuso per sempre", negozi assenti dal DS49 | CDLA Permissive 2.0 (+ODbL) | release 2026-11-18 |
| K. DS59 pubblici esercizi fuori piano, DS252 locali di pubblico spettacolo (Comune di Milano) | contesto notturno: bar e locali entro 200 m, locali di spettacolo entro 300 m | CC BY 4.0 | 03/12/2026 |
| L. DS250 artigiani alimentari, DS251 panificatori (Comune di Milano) | solo informazione (`artigiano_stesso_civico`): non entra nel punteggio, troppi falsi positivi nei palazzi con molti negozi | CC BY 4.0 | 03/12/2026 |
| J. Guide sul web (`data/manual/fonti_web.csv`, compilato a mano) | la guida [ZERO "I minimarket notturni"](https://zero.eu/it/guide/i-minimarket-notturni/) (14 negozi), più 28 negozi trovati il 10/12/2026 su guide, blog e directory pubbliche (esclusi Google, Apple Maps e social; niente link con nomi di persone). I negozi citati che non troviamo nei nostri dati entrano come record `WEB:n` | si usano solo indirizzo e ora di chiusura, con link alla fonte | guida del 28/11/2019: prova datata, quindi blocco orari al massimo 0,5 |
| E. Google Places (API New, Text Search) | solo sul PC: zone da ~1 km dal centro verso l'esterno, 30 richieste/giorno (tetto Google + tetto interno 900/mese), costo 0 € | termini Google Maps Platform EEA | cache locale max 30 giorni |
| M. DS501 farmacie, DS690 rivendite tabacchi (con il campo "distributore automatico"), DS502 fontanelle, DS630 servizi igienici (Comune di Milano) | sezioni Ho sete / Mi serve | CC BY 4.0 / CC0 | DS690 riferito al 2023, DS630 a marzo 2024 |
| N. MIMIT, anagrafica degli impianti di carburante | sezione Mi serve | IODL 2.0 | estrazione giornaliera |
| O. OpenStreetMap (Overpass), seconda query: cibo, bar, farmacie, bancomat, carburanti, distributori, bagni, DAE, taxi, BikeMi… | sezioni notte, con gli `opening_hours` | ODbL | a ogni run |
| F, G, H (Open Wifi, Mapillary, storico DS49) | non usate nella v1 | — | — |

La data di download e l'URL di ogni fonte sono nei file `data/raw/*.meta.json`.

**Nota sul DS49:** dal 03/12/2026 il settore misto è scritto `alimentare,non alimentare` (prima `AlimentareNon Alimentare`); `features.settore()` riconosce entrambi i formati.

**Nota sul DS49 (ID):** l'ID della risorsa CSV è cambiato rispetto all'handoff (ora `95ef10f2-…`). La pipeline ricava l'URL a ogni download con `package_show`, quindi il cambio non la rompe.

## Risultati (run del 21/11/2026)

- Negozi DS49 con coordinate: 27.886, più 430 negozi OSM senza riga DS49 (record `OSM:…`).
- **Candidati** (con un segnale alimentare, catene escluse): 7.519. Tutti tentati in abbinamento con OSM (100%).
- **Tasso di match OSM: 6,0%** (448 candidati): 355 solo per distanza, 8 per insegna più distanza, 85 record solo OSM.
- Candidati con orari noti: 68, di cui 13 aperti dopo mezzanotte.
- **Fasce:** 5 probabili (≥70), 80 da verificare (40–69), 1.038 da scoprire (30–39), il resto escluso.

Le statistiche aggiornate stanno in `data/output/stats.json`.

**Il limite principale è OSM.** A Milano ci sono solo circa 920 negozi mappati come convenience, supermarket, kiosk o alcohol, e appena 283 hanno gli orari. Inoltre il DS49 ha l'insegna solo in 1 caso su 6 e l'ATECO in 1 caso su 14, quindi quasi tutti gli abbinamenti sono per sola distanza. Senza Google, la fascia ≥70 resterà piccola finché non si aggiunge altra prova degli orari: verifica sul campo o orari aggiunti su OSM.

## Modello di punteggio

Punteggio = 35·identikit + 25·contesto + 40·orari. Ogni blocco vale da 0 a 1. I pesi sono quelli dell'handoff, da ricalibrare con `src/calibrate.py`.

- **Identikit:** ATECO 47.11 +0,45; settore alimentare +0,15; misto +0,25, con +0,15 in più se misto e superficie ≤ 40 m². È la firma che emerge dai negozi della guida ZERO: 7 su 9 contro il 20% dei candidati; parole chiave merceologiche o di orario nell'insegna +0,25; OSM `convenience` +0,25 (`alcohol`/`supermarket` +0,10); superficie ≤ 50 m² +0,15 (50–100 m² +0,05); anno di apertura dalla rilevazione regionale: prima del 2000 −0,15, dal 2010 in poi +0,05.
- **Rilevazione regionale del commercio (solo uso interno).** `src/regione.py` scarica dalla Regione Lombardia l'anagrafica degli esercizi di vicinato al 30/06 (Allegato F: indirizzo, data di attivazione, superfici alimentare e non alimentare; niente insegna né ATECO), geocodifica gli indirizzi con i civici del Comune e la abbina al DS49 (entro 25 m e stessa superficie): 26.640 negozi su 27.963. La licenza non è indicata, quindi i dati non escono in `web/` né nei CSV: si usa solo l'anno di apertura nel punteggio. Perché: tra i 156 negozi del DS49 con orari notturni noti solo il 4% ha aperto prima del 2000 (16% negli altri alimentari) e metà dal 2019. La quota alimentare non serve: per i misti la Regione divide quasi sempre a metà. Effetto sull'identikit: AUC notturni contro altri candidati da 0,67 a 0,69 (misurata sugli stessi dati da cui è stata ricavata la regola, quindi ottimistica).
- **Vista "Tutte":** i misti entrano fino a 50 m² (prima 100): i minimarket stanno sotto i 50.
  - Senza almeno un segnale alimentare il blocco vale 0.
  - Una catena (blacklist in `src/features.py`) porta il blocco a 0 e il punteggio a non più di 39: resta nel dataset con `catena=true`, ma fuori dalla mappa.
- **Contesto:** 0,5 × percentile di bar e ristoranti entro 200 m (DS58 + DS59), più 0,2 × percentile dei locali di pubblico spettacolo entro 300 m (DS252), più 0,3 se il negozio è in una zona movida.
- **Orari (da OSM):** 24h = 1; chiusura dopo le 00:00 = 0,8; dopo le 22:00 = 0,5; orari non noti = 0.

**Fasce:**
- ≥70 probabile;
- 40–69 coda di verifica;
- 30–39 da scoprire: la base allargata che chi è a Milano può confermare o scartare;
- sotto 30 escluso dalla mappa, ma conservato nel dataset.

**Abbinamento DS49 ↔ OSM** (`src/match.py`):
- se c'è l'insegna: raggio 30 m e `token_set_ratio` ≥ 70;
- se l'insegna manca: l'elemento OSM più vicino entro 30 m, assegnato a un solo negozio.

## La mappa (dal 10/12/2026)

Pensata per chi esce la sera e la usa dal telefono. Stile "Linea notturna" (dal 10/12/2026): font Instrument Sans, grafite, i posti come fermate di una linea, niente emoji. Tema notte (default) o giorno, italiano e inglese (scelti dalla lingua del telefono, con un pulsante per cambiare). Le scelte restano salvate sul telefono.

- **Tre sezioni** in alto, grandi e con icona disegnata: Ho fame, Ho sete, Mi serve (vedi "Sezioni Ho fame / Ho sete / Mi serve"). All'apertura: Ho fame con il filtro Minimarket, l'obiettivo principale.
- **Filtri per categoria** sotto la barra oraria: una riga di pulsanti che scorre di lato, con i conteggi (Tutto, Minimarket, Kebab…).
- **Pannello "Prossime fermate"** in basso, al posto della legenda: i posti più vicini (a te o al centro della mappa) sulla linea, con la distanza, "chiude tra X min" o "aperto fino alle" e il pulsante Altre / Meno. Con una scheda aperta il pannello si abbassa.
- **Tre viste:**
  - **Aperti ora** (quella di default): orari di oggi, compresi quelli che passano la mezzanotte. Senza orari si stima: i negozi notturni sono aperti dalle 8 fino alla chiusura nota (o alle 00:30 per i punti Google) e si scrive "probabilmente aperto"; le categorie "di solito disponibili" contano come aperte. Si aggiorna ogni 5 minuti;
  - **Dopo le 24:** aperti dopo mezzanotte in almeno un giorno della settimana;
  - **Tutte**: circa 3.000 minimarket possibili (misti fino a 100 m², alimentari con un indizio da minimarket, negozi trovati da altre fonti) più tutti i posti delle sezioni. Serve a segnalare quello di cui non sappiamo nulla.
- **Quattro colori** (anelli delle fermate):
  - rosso: aperto dopo mezzanotte secondo segnalazioni, OSM o guide web;
  - giallo: aperto dopo mezzanotte solo secondo Google, da confermare;
  - verde: di solito disponibile anche di notte (fontanelle, bancomat, taxi…), solo nelle sezioni;
  - grigio: nessuna notizia.
- **In "Mi serve" il colore dice la categoria:** verde farmacia, verde con bordo verde scuro farmacia con distributore automatico notturno, arancio sigarette (distributori e tabaccherie), blu mobilità (BikeMi, taxi, carburante), rosso emergenze (pronto soccorso, polizia, defibrillatori), grigio chiaro bancomat. Le stazioni BikeMi mostrano bici e posti liberi in tempo reale dal feed GBFS pubblico (`gbfs.urbansharing.com/bikemi.com`, licenza NLOD 2.0, header `Client-Identifier`).
- **Pulsanti:** Segnala (menu: nuova attività / un posto ha chiuso), pulsante posizione sulla mappa, "Portami lì" su ogni fermata.
- **Giro di verifica** (`web/giro.html`, stesso stile, link "Aiutaci a verificare" nel pannello): elenco per quartiere dei negozi notturni non ancora confermati, con link diretto al negozio sulla mappa (`index.html?p=<Codice>`) e "Portami lì". È fatto per essere mandato agli amici a Milano.
- **Punteggio e fasce** restano nei file di output: servono solo a ordinare e a calibrare.

**Google e termini EEA.** Mostrare "aperto dopo mezzanotte secondo Google" su una mappa non Google è **contrario ai termini EEA di Google Maps Platform**, che con una mappa consentono solo posizione e place_id. È una scelta consapevole di Giovanni (10/12/2026) e il rischio, cioè il blocco dell'account Cloud, è a suo carico. Per tornare indietro basta togliere `g_notte` da `places_match.py`.

## Sezioni Ho fame / Ho sete / Mi serve (dal 10/12/2026)

`src/notte.py` (passo 5 di `src.run`) costruisce i posti che non sono minimarket e li scrive in `web/notte.js`. Se qualcosa va storto, la mappa dei minimarket esce lo stesso.

- **Sezioni:**
  - **Ho fame:** minimarket, kebab, pizza al taglio, fast food e panini, gastronomie, panetterie, pizzerie, ristoranti, gelaterie, distributori di cibo, supermercati;
  - **Ho sete:** minimarket, bar e pub, locali notturni, enoteche, fontanelle;
  - **Mi serve:** farmacie (con link a [Farmacia Aperta](https://www.farmacia-aperta.eu) per i turni), pronto soccorso, defibrillatori, bancomat, distributori di sigarette, tabaccherie, carburanti, bagni pubblici, taxi, BikeMi, polizia.
  - I minimarket restano quelli della pipeline principale: compaiono sia in Ho fame sia in Ho sete.
- **Unione delle fonti:** l'ordine è fonti ufficiali (M, N), OSM, Comune (DS250, DS58, DS59, DS251, DS252), Overture, segnalazioni.
  - Due punti della **stessa categoria** a meno di 40 m, da **fonti diverse**, sono lo stesso posto: si tiene il primo e gli si aggiungono orari, nome e link OSM degli altri.
  - Overture si taglia sul confine del comune (`data/manual/milano_confine.geojson`, relazione OSM 44915).
- **Codici stabili:** `N-<sigla fonte>-<id>`. Le sigle sono `o` OSM, `v` Overture, `m` MIMIT, `s` segnalazione, `c501` Comune DS501, ecc. Servono per le segnalazioni.
- **Tre stati:**
  - **rosso:** aperto dopo mezzanotte secondo gli `opening_hours` OSM o una segnalazione (due condizioni: aperto visto dopo le 22 e chiusura dopo le 24, senza segnalazioni "chiuso" di notte);
  - **verde, "di solito disponibile anche di notte":** categorie aperte di notte per natura (fontanelle, bancomat, distributori di sigarette, carburanti self-service, taxi, BikeMi, pronto soccorso). È un'ipotesi, da confermare;
  - **grigio:** nessuna notizia (vista "Tutte le attività").
- **Nomi sulla mappa:** niente nomi per farmacie, tabaccherie, distributori di sigarette, bagni, fontanelle e DAE, dove il nome è spesso una ragione sociale o il nome del titolare. Per gli altri il nome si mostra se non ha forme societarie (stesso filtro `_LEGAL` dei minimarket). I nomi Overture presi solo da BrightQuery non si usano.
- **Segnalazioni:**
  - sui punti delle sezioni: aperto adesso, chiuso adesso, non c'è più, con `codice: N-...`; sulle farmacie anche "ha un distributore aperto di notte" (esito `distributore`);
  - un posto nuovo si segnala scegliendo il tipo. Minimarket dà esito `nuovo`, come prima; un'altra categoria dà esito `nuovo_altro` con la riga `categoria: <nome>`, e il posto entra nella sezione giusta.
- **Farmacie con distributore notturno:** un distributore automatico OSM di farmaci o preservativi entro 25 m dalla farmacia, oppure una segnalazione con esito `distributore` (27 farmacie al 10/12/2026). In `notte.js` è l'ultimo campo di ogni punto (flag 1).
- **Monopattini:** non ancora. A Milano solo Bird pubblica un feed GBFS aggiornato, ma senza CORS: il browser non può leggerlo, servirebbe un proxy.
- **Uscite:** `data/output/notte_milano.csv` (tutti i punti, con le fonti) e `notte_riepilogo.csv` (conteggi per categoria).
- **Il limite è l'orario.** Primo run (10/12/2026): 19.225 punti, solo 481 aperti dopo mezzanotte secondo i dati, e 2.551 "di solito disponibili".
  - I turni notturni delle farmacie non sono dati aperti in Lombardia: li ha solo Farmacia Aperta di Federfarma. Il Friuli Venezia Giulia invece li pubblica ([dataset](https://www.dati.friuliveneziagiulia.it/d/jbxd-m6xe)).
  - Bancomat e posteggi taxi hanno solo OSM come fonte.
- **Licenza:** la lista contiene dati OSM, quindi se la si distribuisce come database va condivisa con licenza ODbL.

## Eventi della serata (overlay "Stasera")

**Programmi dei locali** (`LOCALI` in `src/eventi.py`): Arci Bellezza e BASE Milano (API "The Events Calendar", `/wp-json/tribe/events/v1/events`) e Alcatraz (`/wp-json/wp/v2/events`, campi `acf.date` e `acf.starts_at`). Solo eventi dalle 18 in poi; posizione fissa del locale dai civici del Comune. Nessun locale dichiara una licenza: si prendono solo titolo, data, ora, luogo e link alla pagina del locale, che compare come fonte nella scheda. Se Zero ha lo stesso spettacolo (entro 200 m, stesso giorno, un titolo contiene l'altro) resta quello del locale, che ha l'ora giusta. Da aggiungere: Santeria (l'API non risponde al nostro script), Magnolia (RSS + JSON-LD), Fabrique (JSON-LD).

`src/eventi.py` (passo 6 di `src.run`, facoltativo come il 5) scrive `web/eventi.js`. Sulla mappa il pulsante rosa **Stasera** mostra gli eventi della serata come rombi e li elenca nel pannello in basso, per distanza, con l'ora. Fino alle 5 del mattino vale la sera prima.

- **Fonte:** [Zero.eu](https://zero.eu). Non ha un'API: si leggono le sitemap mensili degli eventi (le ultime 3), si tengono le pagine milanesi e da ogni pagina il blocco JSON-LD `Event`, una richiesta al secondo. robots.txt vieta solo gli URL con parametri. Le pagine lette restano in cache (`data/raw/eventi_zero.json`): ogni notte si scaricano solo le nuove.
- **Coordinate:** prima i civici del Comune (DS634, `src/civici.py`, solo qualità `civico` o `civico_vicino`), poi la cache per indirizzo (`data/raw/eventi_geocode.json`), poi Nominatim (una richiesta al secondo, al massimo 120 per run). Fuori dal rettangolo di Milano l'evento non si mostra.
- **Si mostrano solo** titolo, ora, luogo e link alla scheda di Zero, con la fonte citata su ogni evento.
- **Licenza: attenzione.** I contenuti di Zero sono Creative Commons **BY-NC-ND**: niente usi commerciali. Va bene finché MiNight è gratuita e senza ricavi. Prima di qualunque entrata (affiliazioni, sponsor, commissioni) serve un accordo scritto con Edizioni Zero, oppure si sostituisce la fonte.
- **Fonti scartate** (ricerca del 10/12/2026): Comune di Milano e YesMilano (nessun feed, YesMilano blocca i client automatici), Eventbrite (ricerca pubblica chiusa dal 2019), Resident Advisor (i termini vietano l'accesso automatico), DICE (solo partner; Xceed è passato a "da contattare", vedi sotto), Songkick e Bandsintown (solo partner), 2night (robots.txt). Da valutare: Ticketmaster Discovery API (gratuita con chiave, ha le coordinate, ma copre poco l'Italia).

### Fonti degli eventi: stato e prossimi passi (10/12/2026)

Il risultato della ricerca: nessun ente pubblico (Comune, YesMilano, Regione, inLombardia) pubblica un calendario degli eventi serali di Milano con una licenza aperta. Gli eventi arrivano dai programmi dei locali e dalle piattaforme di biglietti. Per aggiungere una fonte basta una funzione in più che restituisce gli eventi nello stesso formato: la mappa non cambia.

| Fonte | Stato | Formato | Licenza / termini | Note |
|---|---|---|---|---|
| Zero.eu | in uso | sitemap + JSON-LD | CC BY-NC-ND | da sostituire o regolare con un accordo prima di avere ricavi |
| Arci Bellezza, BASE, Alcatraz | in uso | API WordPress | nessuna licenza dichiarata | solo fatti + link; prima di avere ricavi chiedere il permesso ai locali |
| Santeria, Circolo Magnolia, Fabrique | da aggiungere | API WordPress / RSS / JSON-LD | come sopra | |
| Ministero della Cultura (SPARQL `dati.cultura.gov.it/sparql`, grafo `mibact/eventi`) | da valutare | Linked Open Data | CC BY 4.0 | circa 100 mostre l'anno a Milano, di solito senza ora |
| Regione Lombardia, fiere (Socrata `evp6-cunn`) | da valutare | API JSON | CC0 | 64 fiere a Milano nel 2026, con coordinate, senza ora |
| **Ticketmaster Discovery API** | **in attesa**: Giovanni ha chiesto l'accesso e l'affiliazione Impact (10/12/2026) | API REST, chiave gratuita, 5.000 chiamate/giorno | i termini vietano di "ricavare guadagno" dall'API, salvo l'affiliazione: da chiarire per iscritto | i link d'acquisto diventano affiliati in automatico con l'ID Impact |
| Xceed (club) | da contattare (support@xceed.me) | API eventi aperta, senza chiave; serve un *channel* | nessun termine pubblicato | ha le coordinate dei locali; affiliazione non trovata |
| TicketOne, Vivaticket (Awin) | possibile | solo link affiliati, nessun dato | affiliazione | TicketOne €1,10 a biglietto |
| Fever (Impact) | possibile | solo link | affiliazione | feed solo per i partner con più traffico |
| Resident Advisor, Facebook, italia.it, YesMilano, inLombardia | scartate | — | termini che lo vietano, nessuna licenza o nessun accesso | |

**Chiavi segrete:** quando arriverà la chiave Ticketmaster, andrà nel file `.env` (escluso da git) come `TICKETMASTER_KEY` e nei segreti di GitHub Actions con lo stesso nome. Il codice la leggerà solo dall'ambiente; senza la chiave, quella fonte si salta.

## Geocodifica locale con i civici del Comune (dal 10/12/2026)

`src/civici.py` trasforma un indirizzo di Milano in coordinate usando i numeri civici del Comune ([DS634](https://dati.comune.milano.it/dataset/ds634-numeri-civici-coordinate), CC BY, 65.226 civici). Non usa servizi esterni.

- **Uso:** `civici.geocodifica("Viale Alemagna , 14")` restituisce `(lat, lon, qualita)` oppure `None`. L'indice si carica una volta sola.
- **Qualità:**
  - `civico`: il numero esiste;
  - `civico_vicino`: il civico più vicino sullo stesso lato, entro 10 numeri;
  - `via`: centro dei civici della via. È poco affidabile: nella prova a volte sbaglia via, meglio non usarlo.
- **Formati capiti:** abbreviazioni (V.le, C.so, P.le), iniziali ("Via G.C. Procaccini"), nome e cognome in qualsiasi ordine ("Foscolo Ugo" e "Ugo Foscolo"), il formato del Comune con "N." e le note che seguono, la virgola prima del numero.
- **Prova del 10/12/2026:** 7.364 indirizzi di DS58, DS49 e DS250 confrontati con le loro coordinate. Ne trova il 98% e il 97% ha qualità `civico`; di questi, il 99,7% cade entro 50 m da quella del Comune. Velocità: circa 500 indirizzi al secondo.
- **Se DS634 non è raggiungibile e non c'è una copia** in `data/raw/ds634.csv`, restituisce `None` senza errori, così chi lo usa può ripiegare su Nominatim.

## Segnalazioni (note OpenStreetMap)

Chi apre la mappa può toccare un negozio e segnalare:
- ✅ aperto adesso / ❌ chiuso adesso, con l'ora di chiusura se la conosce e gli orari esposti;
- 🏪 è un minimarket: conferma che il negozio è davvero un minimarket;
- chiuso per sempre;
- non è un minimarket.

Con "＋ Nuovo negozio" si aggiunge un punto che non è in mappa.

**Come funziona:**
- Ogni segnalazione diventa una **nota OSM anonima** con il tag `#minipa`, inviata dal browser alle API di OSM. Non serve un server, non serve un account e non costa niente. Le note sono pubbliche, e i mappatori OSM possono usarle per aggiungere `opening_hours`.
- `src/segnalazioni.py` rilegge le note a ogni run e le trasforma in prove:
  - "aperto" visto dopo le 22 alza il blocco orari (0,5, oppure 0,8 se dopo mezzanotte);
  - 2 o più conferme notturne, senza segnalazioni contrarie, portano il negozio almeno a 70;
  - più "chiuso" che "aperto" di notte limitano il punteggio a 39;
  - "è un minimarket" porta il blocco identikit almeno a 0,8;
  - "chiuso per sempre" lo azzera; "non è un minimarket" lo azzera solo se le smentite superano le conferme;
  - i negozi nuovi entrano come record `SEG:<id nota>`.
- Le segnalazioni aperto/chiuso finiscono anche in `data/ground_truth_segnalazioni.csv`, che `calibrate.py` usa insieme a `data/ground_truth.csv`.
- **Per provare senza scrivere su OSM vero:** apri `index.html?osm=dev`. Le note vanno al server di prova `master.apis.dev.openstreetmap.org`.

## Google Places: punti "da confermare"

`python -m src.fetch_places --vai` (solo sul PC, mai nel workflow) cerca "minimarket alimentari" zona per zona. `python -m src.places_match` abbina i risultati ai negozi MiniPa e scrive due file:
- `data/output/coda_google.csv`: privato, ignorato da git. Contiene orari e tipi Google e serve per decidere dove mandare chi verifica.
- `data/manual/google_da_confermare.csv`: pubblico. Contiene **solo** place_id, coordinate e data, per i luoghi che Google dà aperti dopo le 22.

**In mappa:**
- I punti che non abbiamo diventano **segnaposti viola "da confermare"**. Il popup ha il link a Google Maps e i pulsanti di segnalazione, senza nessun altro dato Google.
- I negozi che abbiamo già ricevono solo il link a Google Maps.

**Termini EEA di Google Maps Platform:** con una mappa qualsiasi si possono usare solo latitudine, longitudine e place_id ([Places API adjustments for EEA customers](https://developers.google.com/maps/comms/eea/places)). Resta da verificare nel documento "EEA Places API Permitted Uses" se sia lecito scegliere i punti in base agli orari: è una decisione presa da Giovanni il 22/11/2026.

**Bordo viola (dal 10/12/2026):** i negozi che abbiamo già e che Google dà aperti dopo le 22 hanno il contorno viola e la riga "segnalato da Google: da confermare". Si vedono anche se il nostro punteggio è basso: nel giro completo del 10/12 Google ne ha indicati 309, e **192 di questi il nostro modello li aveva esclusi**. Gli orari Google, in generale, prevedono i negozi notturni molto meglio del modello sui dati aperti, che resta utile come classifica.

**Insegne sulla mappa pubblica:** si mostrano solo se contengono una parola merceologica (minimarket, market, alimentari, food…). Un'insegna generica può essere il nome e cognome del titolare.

**Regole dei punti viola:**
- scadono dopo 30 giorni se non vengono riscaricati;
- con la prima segnalazione sul posto diventano negozi MiniPa normali;
- i dati Google non finiscono mai nelle note OSM.

## Pubblicazione (GitHub Pages)

`.github/workflows/pages.yml` ogni notte alle 05:00 fa tre cose:
1. riscarica DS49, DS58, OSM e le segnalazioni;
2. ricalcola i punteggi;
3. pubblica `web/` su GitHub Pages.

Si può anche lanciare a mano dalla scheda Actions. `data/raw`, `data/output` e `web/data.js` non stanno nel repository: li rigenera il workflow.

**Se una fonte non risponde** (es. il portale del Comune, giù il 22/11/2026), la pipeline usa l'ultima copia: prima la cache del workflow, poi `data/seed/`, che è una copia di DS49 e DS58 nel repository (CC BY 4.0). Nel log compare un avviso `ATTENZIONE`.

GitHub sospende i workflow pianificati dopo 60 giorni senza commit. In quel caso basta riattivarlo dalla scheda Actions.

## Vincolo etico

Regole aggiunte con Overture (22/11/2026):
- I nomi che vengono **solo da BrightQuery**, cioè da registri delle imprese, non si usano: possono contenere nomi di persone fisiche. Di quei negozi si tengono solo categoria e posizione.
- Le categorie Overture che indicano una provenienza (es. `korean_grocery_store`) diventano `grocery_store`.
- I marchi di catena corti o ambigui (MD, Pam, Coop, U2…) contano solo a inizio nome. Prima "MD" intercettava l'abbreviazione di un nome proprio e "coop" le cooperative.
- Sulla mappa pubblica non compaiono nomi con forme societarie (srl, snc, "di Nome Cognome"…).

Tutti i segnali descrivono il negozio: merce, dimensione, orari, posizione e contesto. L'insegna serve solo a tre cose: cercare parole chiave merceologiche o di orario, riconoscere le catene e fare l'abbinamento con OSM. Nessuna feature usa nomi di persone, nazionalità, etnia o dati del Registro Imprese.

## Zone movida: approssimazione

Il file `data/manual/zone_movida.csv` descrive ogni zona con un cerchio (centro e raggio), ricavato dall'elenco delle zone delle ordinanze 2026. Non sono le planimetrie ufficiali.

- **Per migliorare:** digitalizzare le planimetrie in `data/manual/zone_movida.geojson`. `src/ordinanze.py` per ora disegna sulla mappa i poligoni di quel file, ma per il punteggio usa ancora i cerchi: va adattato prima di sostituire i cerchi.
- Oggi (21/11) nessuna delle due ordinanze è in vigore. Le uso come indicazione del Comune su dove si vende la sera.

## Output

- `data/output/minipa_milano.geojson` e `.csv`: tutti i candidati e le catene, con `score`, `fascia`, `chiusura_max`, `dopo_mezzanotte`, `fonti_orari`, `catena`, i tre blocchi e i dati del match.
- `data/output/coda_verifica.csv`: la fascia 40–69, ordinata per punteggio.
- `data/output/campione_verifica.csv`: 29 negozi da verificare, stratificati per fascia e municipio. Una volta compilato va copiato in `data/ground_truth.csv`; con almeno 20 righe `calibrate.py` stima i pesi, precision@≥70, recall e matrice di confusione.
- `web/data.js`: i dati della mappa (fasce ≥40). È un file `.js` e non un GeoJSON, così `index.html` funziona anche aperto da disco.

## Struttura

```
src/  fetch_comune.py  fetch_osm.py  fetch_places.py (disattivato)  ordinanze.py  notte.py (sezioni)  civici.py (geocodifica)
      match.py  features.py  oh.py (parser opening_hours)  score.py  calibrate.py  run.py
data/ raw/  interim/  manual/zone_movida.csv  ground_truth.csv  output/
web/  index.html  data.js  notte.js  giro.html
```
