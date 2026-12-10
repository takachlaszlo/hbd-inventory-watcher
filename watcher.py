"""Check dedicated-server catalogs and email newly available offers."""

import argparse
from contextlib import closing, suppress
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import re
import smtplib
import ssl
import time
from urllib.parse import parse_qs, urljoin, urlsplit

from playwright.sync_api import Error as BrowserError, sync_playwright


PRODUCT_ID = re.compile(r"product[0-9]+")
INTERVAL_SECONDS = 3600
STATE_DIR = Path("/state")
LOG = logging.getLogger("inventory")


class CheckError(Exception):
    """The catalog could not be read as a complete stock snapshot."""


@dataclass(frozen=True)
class Catalog:
    url: str
    title: str
    label: str
    state_file: str


CATALOGS = (
    Catalog(
        "https://my.hostingby.design/index.php?rp=/store/lsw-10gbit",
        "Netherlands - 10Gbit servers",
        "Hostingby.design NL 10 Gbit/s",
        "notified.json",
    ),
    Catalog(
        "https://www.seedhost.eu/client-area/store/10gbps-servers",
        "10Gbps servers",
        "SeedHost 10 Gbps",
        "seedhost-10gbps.json",
    ),
    Catalog(
        "https://www.seedhost.eu/client-area/store/25gbps-servers",
        "25Gbps servers",
        "SeedHost 25 Gbps",
        "seedhost-25gbps.json",
    ),
)


@dataclass(frozen=True)
class Offer:
    id: str
    name: str
    quantity: int
    price: str
    url: str


def catalog_route(url: str, host: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != host:
        return ""
    return parse_qs(parts.query).get("rp", [parts.path])[0].rstrip("/")


def read_catalog(page, catalog: Catalog) -> list[Offer]:
    host = urlsplit(catalog.url).netloc
    route = catalog_route(catalog.url, host)
    if catalog_route(page.url, host) != route:
        raise CheckError("A böngésző másik oldalra került.")
    headings = page.get_by_role("heading", level=1).all_inner_texts()
    if catalog.title not in {" ".join(heading.split()) for heading in headings}:
        raise CheckError("A rendelt szerverkategória címe hiányzik.")

    rows = page.locator("#products .package").evaluate_all(
        """cards => cards.map(card => ({
            id: card.id,
            name: card.querySelector("h3")?.textContent.trim(),
            quantity: card.querySelector(".package-qty")?.textContent.trim(),
            price: card.querySelector(".package-price")?.innerText.trim(),
            href: card.querySelector("a.btn-order-now")?.getAttribute("href")
        }))"""
    )
    if not rows:
        raise CheckError("A terméklista üres vagy megváltozott.")

    offers = []
    seen = set()
    for row in rows:
        product_id = row["id"]
        quantity = re.fullmatch(r"([0-9]+)\s+Available", row.get("quantity") or "", re.I)
        if (not PRODUCT_ID.fullmatch(product_id) or product_id in seen
                or not row.get("name") or quantity is None):
            raise CheckError(f"Hiányos vagy ismeretlen termékkártya ({product_id!r}).")
        seen.add(product_id)
        url = urljoin(catalog.url, row.get("href") or "")
        if not catalog_route(url, host).startswith(route + "/"):
            url = catalog.url
        price = " ".join((row.get("price") or "").split())
        offers.append(Offer(product_id, row["name"], int(quantity[1]), price, url))
    return offers


def fetch_catalog(browser, catalog: Catalog) -> list[Offer]:
    page = browser.new_page(locale="en-US")
    try:
        page.goto(catalog.url, wait_until="domcontentloaded", timeout=30_000)
        # A browser check may be shown before the catalog reloads.
        page.locator("#products .package-qty").first.wait_for(timeout=45_000)
        return read_catalog(page, catalog)
    except BrowserError as exc:
        raise CheckError("A terméklista nem töltődött be.") from exc
    finally:
        page.close()


def send_mail(subject: str, body: str) -> None:
    host = os.environ["SMTP_HOST"]
    port = int(os.environ["SMTP_PORT"])
    username = os.environ["SMTP_USER"]
    sender = os.environ["MAIL_FROM"]
    recipient = os.environ["MAIL_TO"]
    fingerprint = os.environ["SMTP_CERT_SHA256"].lower()
    if not re.fullmatch(r"[a-f0-9]{64}", fingerprint):
        raise ValueError("Az SMTP_CERT_SHA256 értéke 64 hexadecimális karakter legyen.")
    password = Path(os.environ["SMTP_PASSWORD_FILE"]).read_text(
        encoding="utf-8-sig"
    ).rstrip("\r\n")
    if not password:
        raise ValueError("Üres az SMTP-jelszófájl.")

    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[-1])
    message.set_content(body)

    # The NAS uses an internal certificate. Verify its exact fingerprint before AUTH.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    with closing(smtplib.SMTP(host, port, timeout=20)) as connection:
        connection.starttls(context=context)
        cert = connection.sock.getpeercert(binary_form=True)
        if not cert or not hmac.compare_digest(hashlib.sha256(cert).hexdigest(), fingerprint):
            raise ssl.SSLError("A MailPlus tanúsítvány SHA-256 ujjlenyomata eltér a beállítástól.")
        connection.login(username, password)
        connection.send_message(message)
        with suppress(OSError, smtplib.SMTPException):
            connection.quit()


def save_state(path: Path, notified: set[str]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(sorted(notified)) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_state(path: Path) -> set[str]:
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        save_state(path, set())
        return set()
    if not isinstance(values, list) or not all(
        isinstance(value, str) and PRODUCT_ID.fullmatch(value) for value in values
    ):
        raise ValueError("Érvénytelen készletállapot-fájl.")
    return set(values)


def notify_new_stock(catalog: Catalog, offers: list[Offer], path: Path) -> None:
    notified = load_state(path)
    available = {offer.id for offer in offers if offer.quantity > 0}
    remaining = notified & available
    if remaining != notified:
        save_state(path, remaining)

    new_offers = [offer for offer in offers if offer.id in available - remaining]
    LOG.info("%s: %d konfiguráció, ebből %d készleten, %d újonnan elérhető.",
             catalog.label, len(offers), len(available), len(new_offers))
    if not new_offers:
        return

    details = [
        "\n".join(filter(None, (f"{offer.name} – {offer.quantity} db", offer.price, offer.url)))
        for offer in new_offers
    ]
    send_mail(
        f"{catalog.label} – {len(new_offers)} elérhető konfiguráció",
        f"{catalog.label} – készleten lévő dedikált szerverek:\n\n"
        + "\n\n".join(details) + f"\n\nTeljes kínálat: {catalog.url}\n",
    )
    save_state(path, available)
    LOG.info("%s: a MailPlus átvette a készletértesítést.", catalog.label)


def check_catalogs(*, check_only: bool) -> int:
    failed = False
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chromium", headless=False)
        try:
            for catalog in CATALOGS:
                try:
                    offers = fetch_catalog(browser, catalog)
                    if check_only:
                        for offer in offers:
                            print(f"{catalog.label} | {offer.id}: {offer.quantity} db | "
                                  f"{offer.name} | {offer.price}")
                    else:
                        notify_new_stock(catalog, offers, STATE_DIR / catalog.state_file)
                except (CheckError, BrowserError, OSError, smtplib.SMTPException,
                        ValueError, KeyError) as exc:
                    failed = True
                    LOG.error("%s: sikertelen ellenőrzés vagy levélküldés: %s", catalog.label, exc)
        finally:
            browser.close()
    return int(failed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Check once without sending email.")
    mode.add_argument("--test-email", action="store_true", help="Send one SMTP test message.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    try:
        if args.check:
            return check_catalogs(check_only=True)
        if args.test_email:
            send_mail("Dedikált szerver készletfigyelő – SMTP-próba",
                      "A NAS-on futó készletfigyelő próbaüzenete.")
            LOG.info("A MailPlus átvette a próbaüzenetet.")
            return 0
    except (BrowserError, OSError, smtplib.SMTPException, ValueError, KeyError) as exc:
        LOG.error("%s", exc)
        return 1

    LOG.info("Indult a készletfigyelő. Az ellenőrzési időköz 60 perc.")
    while True:
        started = time.monotonic()
        try:
            check_catalogs(check_only=False)
        except (BrowserError, OSError) as exc:
            LOG.error("A böngésző futtatása sikertelen: %s", exc)
        time.sleep(max(0, INTERVAL_SECONDS - (time.monotonic() - started)))


if __name__ == "__main__":
    raise SystemExit(main())
