import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

TG_API_BASE = "https://api." + "telegram.org"
TR_TZ = timezone(timedelta(hours=3))

INDIRIM_URLS = {
    "Akakçe Fiyatı Düşenler": (
        "https://www." + "akakce.com" + "/fiyati-dusen-urunler/"
    ),
    "Amazon Günün Fırsatları": "https://www." + "amazon.com.tr" + "/deals",
    "Teknosa Gece Fırsatları": (
        "https://www." + "teknosa.com" + "/gece-firsatlari-c-3067"
    ),
    "Teknosa Tekno Fırsat": "https://www." + "teknosa.com" + "/tekno-firsat",
    "MediaMarkt Avantajlı Ürünler": (
        "https://www." + "mediamarkt.com.tr" + "/tr/campaign/avantajli-urunler"
    ),
    "MediaMarkt Kampanyalar": (
        "https://www." + "mediamarkt.com.tr" + "/tr/campaign/kampanyalar"
    ),
    "Vatan Web'e Özel Genel": (
        "https://www." + "vatanbilgisayar.com" + "/webeozel-urunler"
    ),
    "Vatan Web'e Özel Notebook": (
        "https://www." + "vatanbilgisayar.com" + "/webeozel-urunler/notebook/"
    ),
    "Vatan Web'e Özel Telefon": (
        "https://www."
        + "vatanbilgisayar.com"
        + "/webeozel-urunler/cep-telefonu-modelleri/"
    ),
    "Vatan Web'e Özel TV": (
        "https://www." + "vatanbilgisayar.com" + "/webeozel-urunler/televizyon/"
    ),
}

ANAHTAR_KELIMELER = []
BAD_TITLES = {
    "ürünleri gör",
    "kampanya koşulları",
    "incele",
    "sepete ekle",
    "alışverişe başla",
    "detaylar",
    "ürüne git",
}
PRICE_RE = re.compile(
    r"(\d{1,3}(?:\.\d{3})+(?:,\d{2})?\s*TL|₺\s*\d{1,3}(?:\.\d{3})+(?:,\d{2})?)"
)

STATE_FILE = Path("indirim_gorulen.json")
FIYAT_TG_TOKEN = os.environ["FIYAT_TG_TOKEN"].strip()
TG_CHAT_ID = os.environ["TG_CHAT_ID"].strip()


def send_telegram(text):
    for attempt in range(3):
        try:
            resp = requests.post(
                f"{TG_API_BASE}/bot{FIYAT_TG_TOKEN}/sendMessage",
                data={"chat_id": TG_CHAT_ID, "text": text},
                timeout=20,
            )
            resp.raise_for_status()
            return
        except requests.RequestException as exc:
            print(f"Telegram deneme {attempt + 1} başarısız: {exc}")
            time.sleep(3)


def clean_url(url):
    return url.split("?")[0].split("#")[0].rstrip("/")


def title_from_url(url):
    slug = urlparse(url).path.rstrip("/").split("/")[-1]
    slug = re.sub(r"\.html$", "", slug)
    slug = re.sub(r"-p-\d+$", "", slug)
    slug = re.sub(r"-\d{6,}$", "", slug)
    slug = slug.lstrip("_").replace("-", " ")
    return slug.title().strip()[:110]


def find_title(tag, raw_title, url):
    if len(raw_title) >= 12 and raw_title.lower() not in BAD_TITLES:
        return raw_title[:110]
    node = tag
    for _ in range(5):
        if not node:
            break
        h2 = node.find("h2")
        if h2:
            h2_text = " ".join(h2.get_text().split())
            if len(h2_text) >= 12:
                return h2_text[:110]
        node = node.parent
    return title_from_url(url)


def find_price(tag):
    node = tag
    for _ in range(5):
        if not node:
            break
        text = " ".join(node.get_text().split())
        if len(text) <= 500:
            cleaned = re.sub(
                r"\d+\s*[x×]\s*\d{1,3}(?:\.\d{3})+(?:,\d{2})?\s*TL",
                "",
                text,
                flags=re.IGNORECASE,
            )
            matches = PRICE_RE.findall(cleaned)
            if matches:
                return matches[0]
        node = node.parent
    return "—"


def extract_deals(source, html):
    soup = BeautifulSoup(html, "html.parser")
    items = {}
    for a in soup.select("a[href]"):
        href = a.get("href", "").strip()
        raw_title = " ".join(a.get_text().split())

        full = None
        if source.startswith("Akakçe"):
            if (
                href.endswith(".html")
                and "fiyati-dusen-urunler" not in href
                and "/brosurler" not in href
                and "/magaza/" not in href
                and "en-ucuz-" in href
            ):
                full = (
                    href
                    if href.startswith("http")
                    else "https://www." + "akakce.com" + href
                )
        elif source.startswith("Amazon") and "/dp/" in href:
            asin_match = re.search(r"/dp/([A-Z0-9]{10})", href)
            if asin_match:
                full = (
                    "https://www."
                    + "amazon.com.tr"
                    + f"/dp/{asin_match.group(1)}"
                )
        elif source.startswith("Teknosa") and "-p-" in href:
            full = (
                href
                if href.startswith("http")
                else "https://www." + "teknosa.com" + href
            )
        elif source.startswith("MediaMarkt") and "/product/" in href:
            full = (
                href
                if href.startswith("http")
                else "https://www." + "mediamarkt.com.tr" + href
            )
        elif (
            source.startswith("Vatan")
            and href.endswith(".html")
            and "/webeozel-urunler" not in href
            and "/kampanya" not in href
        ):
            full = (
                href
                if href.startswith("http")
                else "https://www." + "vatanbilgisayar.com" + href
            )

        if not full:
            continue

        full = clean_url(full)
        title = find_title(a, raw_title, full)
        if len(title) < 8:
            continue
        if ANAHTAR_KELIMELER and not any(
            k.lower() in title.lower() for k in ANAHTAR_KELIMELER
        ):
            continue

        price = find_price(a)
        if full not in items or items[full]["price"] == "—":
            items[full] = {"title": title[:110], "price": price}
    return items


def main():
    seen = (
        json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if STATE_FILE.exists()
        else {}
    )
    first_run = len(seen) == 0
    counts = {}
    new_messages = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            locale="tr-TR",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()
        for source, url in INDIRIM_URLS.items():
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=35000)
                page.wait_for_timeout(5000)
                found = extract_deals(source, page.content())
                counts[source] = len(found)
                for link, meta in found.items():
                    if link not in seen:
                        seen[link] = meta
                        if not first_run:
                            new_messages.append(
                                f"🆕 Yeni İndirim ({source})\n{meta['title']}\nFiyat: {meta['price']}\n{link}"
                            )
            except Exception as exc:
                counts[source] = f"Hata: {exc}"
        browser.close()

    STATE_FILE.write_text(
        json.dumps(seen, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if first_run:
        ozet = "\n".join(f"- {k}: {v}" for k, v in counts.items())
        send_telegram(f"İndirim takip botu başladı. İlk tarama:\n{ozet}")
    elif new_messages:
        saat = datetime.now(TR_TZ).strftime("%H:%M")
        send_telegram(
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🆕 YENİ TARAMA — {saat} ({len(new_messages)} yeni ürün)\n"
            "━━━━━━━━━━━━━━━━━━━━"
        )
        for msg in new_messages:
            send_telegram(msg)
            time.sleep(0.5)


if __name__ == "__main__":
    main()
