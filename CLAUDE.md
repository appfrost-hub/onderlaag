# Onderlaag: overdracht voor Claude Code

Antwoord de gebruiker in het Nederlands (Vlaanderen). Hij is geen programmeur: leg stappen simpel uit, op Windows.

## Wat het is
Tinder-achtige swipe-app om underground elektronische muziek te ontdekken (electro, breaks, IDM, downtempo, trip-hop, dub techno, minimal, UK bass, club). Doel: kleine, obscure releases, veel variatie in labels en genres, gratis te draaien, altijd nieuwe en ook oude parels.

## Bestanden
- `onderlaag.py`: één Python-bestand zonder externe pakketten (alleen stdlib). Lokale server (127.0.0.1:8137+), SQLite in `data/`, crawler-thread, opent een venster in iPhone- of iPad-formaat (Chrome/Edge `--app`). Opties: `iphone|ipad`, `--port`, `--blijf`, `--crawl N`, `--export PATH`, `--geen-venster`.
- `index.html`: de hele interface in één bestand (geen build). Twee modi: API-modus (met `onderlaag.py`) en statische modus (GitHub Pages, leest `data.json`, likes in localStorage).
- `seeds.txt`: startpunten. Regels: Bandcamp-URL, `label: Naam` of `artist: Naam` (via MusicBrainz), `@archive` (Internet Archive netlabels).
- `data.json`: export van de database voor de statische versie. `sw.js`, `manifest.webmanifest`, iconen: PWA.
- `.github/workflows/zoeken.yml`: taak elke 6 uur, in blokjes van 4/10/10/10/10 min (`ONDERLAAG_DELAY=1.0`) `python3 onderlaag.py --crawl 5000 --minuten M --export data.json` met commit na elk blokje, met `ONDERLAAG_DIG=600`, en commit van `data.json`. De wachtrij (ook fouten) zit in `data.json`, zodat elke run verdergaat. De statische app haalt `data.json` elke 30 min en bij terugkeren opnieuw op.
- `start.bat`, `start.sh`, `LEESMIJ.md`: gebruik.
- Tests staan niet in de repo. Ze gebruikten een nagemaakte `fetch` met synthetische Bandcamp-, MusicBrainz- en Internet Archive-antwoorden. Schrijf ze opnieuw als je ze nodig hebt (`tests/test_onderlaag.py`).

## Hoe de zoeker werkt
- Labelpagina's bewaren meteen alle releases licht (`label_items`, `save_light`: titel, artiest, hoes, tags van de release die naar het label leidde). Labels krijgen voorrang (`added=2`). Volledige gegevens komen later van de releasepagina. Internet Archive: 100 per pagina.
- Wachtrij (`queue`) met soorten `release`, `label`, `ia`, `mb`, `au`, `mx`, plus de beurt `st` (geen echte wachtrij: `stream_task()`/`do_stream()` verversen Bandcamp-afspeellinks die na ~1 dag verlopen (`STREAM_FRESH` 18 u; om de beurt oude, nieuwe met tags, en ongetagde van onbekende labels) en meten de beat). `next_task()` laat de soorten om de beurt aan bod komen (`TURNS`), zodat MusicBrainz, Audius, Mixcloud en nieuwe labels niet achter duizenden releases blijven hangen. Eén aanvraag per 1,5 s (`DELAY`). 429/503 geeft 10 minuten pauze.
- Bandcamp wordt gelezen via publieke pagina's (meta-tags, ld+json, `bc-page-properties`, `?from=footer` links, `data-client-items`). Sleutels `a<id>` en `t<id>`. Supporters-aantal (`fans`) is een indicatie voor "klein".
- Beat: Bandcamp geeft (vermoedelijk) geen CORS, dus de zoeker meet zelf BPM en eerste tel uit de eerste 1,5 MB van de mp3 (`fetch_bytes`, `mp3_loudness` leest global_gain uit de frames zonder decoderen, `beat_grid`). Kolommen `bpm` (-1 = geen vaste beat) en `beat0` (s). Getest op synthetische mp3's (ffmpeg), niet op echte nummers.
- Prijsherkenning (`parse_price`): `free`, `nyp`, `min`, `fixed`, `soldout`, `unknown`. Uitverkocht wordt alleen gezet als er geen digitale versie meer is (op Bandcamp slaat "Sold Out" vaak alleen op vinyl).
- Breed zoeken: releases van nog onbekende labels krijgen voorrang (`added=2`), van elke release worden "ook leuk"-links gevolgd, labels leveren 12 releases per keer (400 bij het uurlijkse graven, `dig()`), labels worden elke 6 uur herzien, prijzen wekelijks.
- Internet Archive (`do_ia`): zoek-API `advancedsearch.php`, collectie `netlabels`, nieuwe kolommen `source` en `embed`.
- MusicBrainz (`do_mb`): taken `mb:<op>:<diepte>:<arg>` met ops `asearch`, `adetail`, `arels`, `ldetail`, `acollab`, `lsearch`. Opslag in tabel `artist_info`. Max diepte 2. MusicBrainz vraagt een eigen e-mailadres in de User-Agent (`ONDERLAAG_UA`).
- Audius (`do_audius`, taak `au:<zoekterm>`): host via `https://api.audius.co`, `/v1/tracks/search`. Mixcloud (`do_mixcloud`, taak `mx:<zoekterm>`): `api.mixcloud.com/search/?type=cloudcast` (DJ-mixen). Seeds `audius: term` en `mixcloud: term`. Worden elke 6 uur opnieuw gezocht. Veldnamen ONGETEST tegen de live API's. Bronnen in de app: `SRC` in index.html.
- API: GET `/api/ping|releases|state|stats|artist?name=`, POST (header `X-Onderlaag: 1`) `/api/state|seed|open|expand`.
- ONGETEST tegen de live diensten: MusicBrainz- en Internet Archive-veldnamen komen uit documentatie en geheugen. Controleer ze als er niets binnenkomt (`last_error` in Bronnen).

## Interface (index.html)
- Tabs onderin: Ontdek, Bladeren, Bewaard, Mand, Bronnen. Het scherm staat vast (`html,body` overflow hidden, `main` 100dvh); alleen `#view` scrollt. Gebruik `$('view').scrollTop`, niet `window.scrollTo`.
- Ontdek: kaart met trippy WebGL-beeld boven de albumcover. Slider "cover ↔ trippy" (`VZ.amt`, grote duim; tik op "cover"/"trippy" springt naar 0/100). 16 shader-scènes (`NS`, s0–s15) die in elkaar overlopen (12 s per scène), plus effecten per overgang (`FX`: spiegelen/vier kanten/caleidoscoop, kleuren draaien, posterkleuren, pixels). Besturen zoals Fraksl: één vinger = vervormen (links-rechts `S.w` vorm, op-neer `S.z` kleur) + draaikolk onder de vinger (`TP`); twee vingers = verschuiven, zoomen, draaien (`ROT`); dubbeltik met één vinger = reset. De titel in Ontdek is geen link (bewust).
- Geen speler van het platform meer (geen iframes): overal de eigen speler `AU`, ook in Bladeren/Bewaard (`data-play`, `listUi()`). Zonder werkende link: uitleg + knop naar de pagina (`.nopl`); kapotte link = meteen volgende kaart. `choose()` kiest altijd een speelbare kaart als die er zijn. Internet Archive: `archive_stream()` zoekt via `/metadata/<id>` de kleinste mp3 van het eerste nummer (in `stream_task`, eenmalig, link blijft geldig).
- Vergrendelde gsm: op iPhone/iPad (`IOS`) geen WebAudio (dat valt stil bij vergrendelen), gewoon `AU.b`. Media Session (`mediaSession()`): titel/hoes op het vergrendelscherm, knoppen play/pauze/volgende. Nummer gedaan (`ended`) = volgende speelbare kaart (`next(true,true)` / `choose(p,mustPlay)`), ook op andere tabbladen.
- Muziek start vanzelf (`AU.want`, eerste tik ergens geeft geluid vrij) en ook bij elke nieuwe kaart; blijft spelen op andere tabbladen, met een knop bovenaan (`#np`, `npUi()`). `choose()` kiest 92% van de tijd een kaart met werkende afspeellink (`streamOk`: vervaltijd uit `token=` in de link). Het beeld staat (bijna) stil zolang er niets speelt. Zonder meeluisteren pulseert het op `bpm`/`beat0` en `currentTime`. Geen knoppen meer op het beeld: scène, laag (`pickLy`) en effecten kiest de app zelf.
- Beat: eigen speler (`AU`, `playerArea()`) speelt `stream` (Bandcamp mp3-128 uit `data-tralbum`, of Audius `/v1/tracks/{id}/stream`). Element `AU.a` met `crossOrigin` hangt aan een WebAudio-analyser (echte beat, zelfregelend volume); geeft de server geen CORS, dan speelt `AU.b` zonder analyse (beat nagebootst, 124 bpm); faalt ook dat (verlopen Bandcamp-link), dan de iframe-speler van het platform. Geen toestemmingsvragen meer (getDisplayMedia is weg). ONGETEST: of bcbits.com CORS toelaat en hoe lang Bandcamp-streamlinks geldig zijn (`stream_t` = moment van ophalen).
- Swipe pas na ≥150 px (42% van de kaart). Like opent een venster: er wordt pas iets bewaard na een expliciete keuze, buiten tikken annuleert.
- Klikbare titel (opent de pagina in de standaardbrowser via `/api/open`), artiest, label en tags. Tag aantikken opent een filtervenster (meerdere tags, "één van" of "alle").
- Geen DJ-mixen: `is_mix()` (onderlaag.py) en `isMix()` (index.html), zelfde regels: titelpatronen (podcast, mixtape, dj set, session...), mix-tags, en "X Mix" behalve original/extended/dub/... (`MIX_OK`/`MIXOK`). Audius: ook niets langer dan 15 min. Mixcloud is uitgezet (seeds uitgecommentarieerd, `mx`-taken en Mixcloud-releases worden opgeruimd).
- Alleen echte dansmuziek: `OFF_GENRE`/`OK_GENRE` en `DANCE` in onderlaag.py, `OFFG`/`OKG`/`DANCE` in index.html (zelfde lijsten, geen lookbehind voor oude Safari). Tags zonder dansgenre (ambient, drone, experimenteel, film, ruis) = weg. Volgen (label, "ook leuk") alleen vanaf releases met een dansgenre; licht bewaren van labelpagina's alleen als de tags dans zijn. Labels met ≥2 niet-dansreleases komen in `bad_labels` (mee in `data.json`): hun ongetagde releases en wachtrij verdwijnen (`mark_bad`). Ongetagde Bandcamp-releases toont de app alleen van labels met minstens één dansrelease (`goodLabels`).
- Filters: prijs, genre, alleen elektronisch (regex `ELEC` op tags, uit te zetten in Bronnen), uitverkocht verborgen.
- Variatie: `choose()` kiest eerst een label (gelijke kans per label, niet de laatste 20), daarna andere artiest en genres, kleine voorkeur voor `fans<20`.
- Vormgeving "poster" (ontwerp C): licht papier `--bg:#f1efe8`, zwarte lijnen van 2px, geen afgeronde hoeken, vette koppen (`--disp`), mono labels in hoofdletters (`--mono`), felgroen accent `--acc:#c6ff3d`. Knoppen Ontdek: Skip / Bewaar / Mand.
- Valuta: `CUR` (localStorage `cur`, kiezen in Mand en Bronnen; leeg = origineel). Koersen van de ECB: `rates()` in onderlaag.py, in `data.json` (`rates`) en `/api/stats`; anders `FX0` in index.html. `amt()` toont omgerekend met ≈. Mand toont een totaal per platform in de gekozen munt.
- Mand: opent Bandcamp-koopstappen (`?action=buy`) in de gewone browser. Er wordt nooit betaald in de app.

## Bekende beperkingen en ideeën
- Op iPhone (Safari) geen tabbladgeluid, dus geen echte beat. Idee: Internet Archive-audio analyseren (CORS onbekend).
- Statische versie heeft geen live zoeker, geen MusicBrainz-paneel en bewaart likes alleen lokaal.
- Bandcamp kan GitHub-servers blokkeren. Dan lokaal `--crawl` draaien en `data.json` uploaden.
- Curatie: eerste ronde staat in `seeds.txt`. Trip-hop en minimal house zijn nog dun. Slap funk, dirty/jackin'/ghetto house toegevoegd (SlapFunk Records e.a.).
- Scrapen is een grijs gebied. Houd het bij persoonlijk gebruik, laag tempo en een duidelijke User-Agent.
