# Dedikált szerverek készletfigyelője

A figyelő induláskor, majd 60 percenként ellenőrzi a dedikált szerverek készletét a [Hostingby.design holland 10 Gbit/s](https://my.hostingby.design/index.php?rp=/store/lsw-10gbit), a [SeedHost 10 Gbps](https://www.seedhost.eu/client-area/store/10gbps-servers) és a [SeedHost 25 Gbps](https://www.seedhost.eu/client-area/store/25gbps-servers) rendelési oldalán.

Kategóriánként egy levélben érkeznek az újonnan készletre kerülő konfigurációk. Egy újonnan felvett kategória első ellenőrzésekor az összes készleten lévő konfiguráció bekerül a levélbe. A levél tartalmazza a darabszámot, a megjelenített árat és a terméklinket.

Az értesített tételeket a Docker-kötet kategóriánként tárolja, így a konténer újraindítása és a változatlan elérhetőség mellett a darabszám módosulása sem vált ki ismételt levelet. Ha egy kategória ellenőrzése sikertelen, megmarad az előző állapota és a többi kategória ellenőrzése folytatódik. Sikertelen levélküldés után a figyelő a következő ellenőrzéskor próbálkozik újra, ha a termék továbbra is elérhető.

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

[Synology Container Manager dokumentáció](https://kb.synology.com/en-global/DSM/help/ContainerManager/docker_project)
