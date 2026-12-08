# Hostingby.design NL 10 Gbit/s készletfigyelő

A figyelő induláskor, majd 60 percenként megnyitja a holland 10 Gbit/s kategóriát. A termékkártyán megjelenő darabszám alapján küld levelet. Az első ellenőrzéskor minden készleten lévő konfiguráció bekerül a levélbe. Újabb levél akkor érkezik, ha új konfiguráció jelenik meg készleten, vagy egy korábban elfogyott konfiguráció visszatér. A levélben szerepel a darabszám, a megjelenített ár és a terméklink.

Az értesített tételeket a külön Docker-kötet tárolja, így a konténer újraindítása után ugyanarról a készletről nem érkezik újabb levél. Oldalbetöltési vagy feldolgozási hiba esetén a napló jelzi a sikertelen ellenőrzést. Ha a MailPlus visszautasítja a levelet, a következő ellenőrzéskor újra megkísérli a küldést, amennyiben a termék továbbra is elérhető.

## Telepítés Synology Container Managerben

1. A NAS `docker` megosztásán hozz létre egy `hbd-inventory-watcher` mappát. Másold bele a `docker-compose.yml`, `Dockerfile`, `watcher.py`, `.dockerignore` és `.env.example` fájlokat.
2. Másold a `.env.example` fájlt `.env` néven a projektmappába, majd add meg az SMTP-kiszolgáló nevét, a NAS IP-címét, az SMTP-fiókot, a feladót és a címzettet. A `SMTP_CERT_SHA256` értéke a MailPlus által használt tanúsítvány SHA-256 ujjlenyomata, 64 hexadecimális karakterrel, kettőspont nélkül.
3. A projektmappában hozz létre egy `mail` almappát, abban pedig egy `smtp-password.txt` szövegfájlt. A fájl egyetlen sora az SMTP-fiók jelszava. A projektmappa jogosultságait úgy állítsd be, hogy a konténer olvashassa a fájlt, és a jelszóhoz csak a szükséges felhasználók férjenek hozzá.
4. Nyisd meg a **Container Manager → Projekt → Létrehozás** varázslót. A projekt neve legyen `hbd-inventory-watcher`, útvonala a létrehozott mappa, forrása pedig a `docker-compose.yml`. Indítsd el a projektet. Az első felépítés letölti a Chromiumot tartalmazó Playwright-képet. A böngésző a konténer virtuális kijelzőjén fut. A konténer amd64 és arm64 architektúrán használható.
5. A **Container Manager → Konténer → Napló** nézetben ellenőrizd az első futást. A sikeres ellenőrzés kiírja a feldolgozott és az elérhető konfigurációk számát. Az új készletről küldött levél MailPlus-átvételét külön sor jelzi.

A konténer a `SMTP_HOST` nevet a `SMTP_IP` címre oldja fel. Alapértelmezésben a 587-es portot használja STARTTLS-sel. Az SMTP-hitelesítés előtt ellenőrzi a MailPlus-tanúsítvány SHA-256 ujjlenyomatát. Tanúsítványcsere után frissítsd a `.env` fájlban az ujjlenyomatot, majd alkalmazd újra a projekt beállításait. A Git figyelmen kívül hagyja a `.env` fájlt és a `mail` mappát.

## Kézi ellenőrzés

A NAS projektmappájából, SSH-n keresztül is futtathatók az alábbi parancsok. A `--check` lekéri a készletet, és kiírja a termékeket a terminálra. A `--test-email` egy próbaüzenetet küld. Egyik művelet sem módosítja a készletértesítések állapotát.

```sh
docker compose run --rm watcher --check
docker compose run --rm watcher --test-email
```

[Figyelt rendelési oldal](https://my.hostingby.design/index.php?rp=/store/lsw-10gbit) · [Synology Container Manager dokumentáció](https://kb.synology.com/en-global/DSM/help/ContainerManager/docker_project)
