# Satelliittitutkan kevyt ylläpito

## Ensimmäinen tarkistus: yksi pieni tiedosto

Lue GitHub-yhteydellä `Jahumaker/satelliittitutka`, `main`, `data/health.json`.
Älä avaa selainta tai pitkiä ajolokeja rutiinisti. Raportti sisältää tilan,
tarkistusajan, julkaistun aineiston ja lähdetarkistuksen ajat, kahden seurattavan
ratamallien iät sekä viimeisen päivitysajon tuloksen ja linkin.

Tarkista **ensin raportin ikä**. Yli 6 tuntia vanhaa raporttia ei saa esittää
nykytilan varmistuksena: tarkista silloin `health.yml`-ajohistoria.
Tilassa `ok` riittää lyhyt vastaus raportin tarkistusajalla. `warning`/`error`:
lue ensin `issues`, tarvittaessa vain nimetyn ajon loki. Jos kysymys koskee
CAS-laitetta, raportti ei varmista selaimen käynnistystä tai laitteen toimintaa.

## Mitä ajetaan ilman tekoälyä

- `pages.yml` muodostaa alle 2 kt julkaisumanifestin oikeasta ratatiedostosta.
- Julkaisun jälkeen manifesti luetaan julkiselta sivulta ja julkaisuajon tunnus
  tarkistetaan. Epäonnistunut tarkistus merkitsee ajon epäonnistuneeksi.
- `health.yml` tarkistaa manifestin jokaisen päivitysajon valmistuttua sekä
  ajastetusti kolmen tunnin välein. GitHubin ajastukset voivat viivästyä tai jäädä
  toteutumatta; tämä ei korjaa aiemmin havaittua ajastusongelmaa.
- Tarkistus ei kysy CelesTrakilta mitään eikä laske ratoja. Se käyttää vain pientä
  julkista manifestia ja yhtä GitHubin ajohistoriapyyntöä.
- Raportti tallennetaan `main`-haaraan `[skip ci]`-merkinnällä, joka ei käynnistä
  julkaisusilmukkaa. Ajot käyttävät samaa lukitusta päivityksen kanssa.
- Raportin ajantasainen versio on **GitHubissa**, ei Pagesin `data/health.json`-
  osoitteessa. Julkinen `data/health-manifest.json` kuvaa viimeistä julkaisua,
  ei itsenäistä nykyhetken kuntotarkistusta.

## Rajat ja hälytykset

Aineisto tai lähdetarkistus yli 8 h: varoitus; yli 24 h: virhe.
Seurattavan ratamalli yli 24 h: varoitus; yli 48 h: virhe.
Puuttuva seurattava, lähdevirhe, tyhjä luettelo, väärä julkaisu tai epäonnistunut
viimeisin päivitysajo: virhe. Myös varoitus merkitsee valvonta-ajon epäonnistuneeksi.

GitHubin ilmoitukset riippuvat käyttäjän asetuksista: GitHub → Settings →
Notifications → Actions → ilmoitukset epäonnistuneista työnkuluista.
Valvonta ei lähetä Tasklet-viestejä eikä käytä tekoälytokeneita. Ilmoitusten
toimitusta ei voi luvata ilman käyttäjän ilmoitusasetusten varmistusta.

Jos itse valvonta ei käynnisty, se ei pysty ilmoittamaan omasta puuttuvasta
ajostaan. Raportin aikaleima paljastaa tämän seuraavassa tarkistuksessa.
Julkaisumanifesti ei testaa JavaScriptin suoritusta, kartan piirtymistä,
CAS-laitetta, lämpötilaa, muistinkulutusta tai laitteen päällä pysymistä.
