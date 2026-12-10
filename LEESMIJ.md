# Bassment (vroeger Onderlaag), computer-app

## Starten (gratis, niets te installeren behalve Python en Chrome of Edge)
- Mac of Linux:  ./start.sh          (iPad-formaat: ./start.sh ipad)
- Windows:       dubbelklik start.bat (iPad-formaat: start.bat ipad). Staat Python er nog niet op, dan biedt het script aan
                 het gratis te installeren (py install default). Of: winget install Python.Python.3.12

Er opent een venster in iPhone-formaat (390x844) of iPad-formaat (820x1180).
Het programma zoekt zelf rustig nieuwe releases op Bandcamp (1 aanvraag per 1,5 seconde) zolang het venster open is,
en stopt als je het venster sluit (wil je dat het blijft zoeken: ./start.sh --blijf).
Alles staat in de map data/. Verwijder die map om opnieuw te beginnen.

Eerste keer: de zoeker begint bij seeds.txt. Na een paar minuten staan er al tientallen releases in.
Zet gerust je eigen e-mailadres in de variabele ONDERLAAG_UA (bovenaan onderlaag.py), dat is netjes tegenover Bandcamp.

## Hoe blijven er nieuwe liedjes binnenkomen?
1. Elke release die binnenkomt voegt zijn label toe aan de wachtrij.
2. Elk label wordt elke 6 uur opnieuw bekeken: nieuwe releases verschijnen vanzelf (met een label "nieuw").
3. Bij elke release volgt de zoeker ook de "ook leuk"-links
   naar andere releases. Zo vindt hij nieuwe labels en artiesten zonder dat jij iets doet.
4. In het tabblad Bronnen plak je zelf een label-, artiest- of release-link.
Het "Grootte"-menu is weg. Kleine releases worden wel nog steeds het meest gevolgd, maar Bandcamp geeft geen echte
afspeelaantallen vrij, dus dat is alleen een achtergrondindicatie.

## Meer variatie en andere bronnen
- Volgende kaart: eerst wordt een label gekozen (elk label evenveel kans, dus geen label met 500 releases dat alles overheerst),
  liefst eentje dat je net niet zag. Daarbinnen krijgen releases met andere genres en een andere artiest voorrang.
- MusicBrainz (gratis, geen sleutel): tik op een artiestnaam (kaart, lijst of like-venster) en de zoeker zoekt op de achtergrond
  op welke andere labels die artiest had en met wie hij samenwerkte (tot 2 stappen ver). Zie je Bandcamp-links van die labels en
  artiesten, dan komen hun releases in de wachtrij. Je ziet de gevonden labels en medewerkers als knoppen boven de kaart.
  Je kunt ook in Bronnen typen: "artist: Naam" of "label: Naam". Zet je e-mailadres in ONDERLAAG_UA: MusicBrainz vraagt daarom.
- Internet Archive (netlabels, gratis, vaak Creative Commons): regel "@archive" in seeds.txt. Die releases hebben een eigen speler
  en staan als "gratis" aangemerkt. Downloaden doe je op archive.org zelf.
- De MusicBrainz- en Internet Archive-onderdelen zijn getest met nagemaakte antwoorden; de echte diensten kon ik hier niet bereiken.
  Staat er iets raars (geen resultaten, lege lijsten), kijk dan bij Bronnen onder "Laatste fout" en stuur die tekst door.

## Bedienen
- Een like wordt pas bewaard als je in het venster een keuze maakt. Buiten het venster tikken of Escape annuleert.
- Tik op de titel (opent de pagina in je browser), de artiest, het label of een genre op de kaart om direct verder te zoeken, zonder te liken.
- Tabblad Bladeren: een scrollbare lijst met zoekbalk, genre-knoppen, sorteren en een eigen speler per rij (tik op de cover).
- Uitverkochte releases worden verborgen. "Uitverkocht" betekent hier: er is geen digitale versie meer te koop; bij Bandcamp
  slaat "Sold Out" vaak alleen op vinyl of cd terwijl de download gewoon kan. Wordt er toch iets verkeerd herkend: stuur de link.

## Gratis en goedkope tunes, en de Mand
- De zoeker leest per release wat de digitale download kost: gratis, "naam je prijs", "vanaf X" of een vaste prijs.
  Dat staat als badge op de kaart. Groen = gratis of naam je prijs (bij "naam je prijs" kies je zelf het bedrag).
- Het menu Prijs bovenaan: "Gratis te halen" (gratis + naam je prijs) of "Tot ±5" (gratis of tot ongeveer 5 in de eigen munt).
- Tik op "+ Mand" bij een nummer (of in Bewaard). In het tabblad Mand zie je alles per label, met prijs en een knop Koop of Download.
- "Koop" en "Open alles op Bandcamp" openen de koopstap op Bandcamp in je gewone browser (waar je al bent ingelogd).
  Betalen gaat dus rechtstreeks naar de artiest; deze app handelt geen geld af en heeft geen Bandcamp-account van je nodig.
- Prijzen worden elke week opnieuw gecontroleerd, want gratis-acties zijn vaak tijdelijk. Oude releases krijgen hun prijs
  vanzelf als de zoeker even niets anders te doen heeft.

## Ook zonder je computer: gratis online met automatische updates
1. Maak een gratis account op github.com en een nieuwe repository. Upload deze hele map (met de verborgen map .github).
2. Repository > Settings > Pages > Branch: main, map: / (root). Je krijgt een link naar je site.
3. Repository > Actions: de taak "Nieuwe releases zoeken" draait elke 6 uur (50 minuten zoeken) en werkt data.json bij. Hij gaat telkens verder waar hij stopte en graaft elke keer dieper.
   Je kunt hem ook met de hand starten ("Run workflow"). Zet eerst je e-mailadres als variabele ONDERLAAG_UA (Settings > Secrets and variables > Actions > Variables).
4. Open de link op je iPhone in Safari > Delen > Zet op beginscherm.
Let op: Bandcamp kan aanvragen vanaf GitHub-servers weigeren. Dan blijft data.json gewoon staan en kun je
data.json lokaal bijwerken: python3 onderlaag.py --crawl 150 --export data.json en dat uploaden.
In die online versie staan je likes alleen in de browser van dat toestel.

## Regels
- De muziek speelt in de officiele Bandcamp-speler. Er wordt niets gekopieerd of gedownload.
- Voor een openbare versie: vraag labels en artiesten toestemming en lees de voorwaarden van Bandcamp.
