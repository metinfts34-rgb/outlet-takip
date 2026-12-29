import json
import os
import re
from pathlib import Path
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

URLS = {
    "Teknosa": "https://teknosa.com",
    "MediaMarkt": "https://mediamarkt.com.tr",
    "Vatan": "https://vatanbilgisayar.com",
}

ANAHTAR_KELIMELER = []

STATE_FILE = Path("gorulen_urunler.json")
TG_TOKEN = os.environ["TG_TOKEN"]
TG_CHAT_ID = os.environ["TG_CHAT_ID"]

def send_telegram(text):
    requests.post(
        f"https://telegram.org{TG_TOKEN}/sendMessage",
        data={"chat_id": TG_CHAT_ID, "text": text},
        timeout=15,
    )

def extract_products(store, html):
    soup = BeautifulSoup(html, "html.parser")
    items = {}
    for a in soup.select("a[href]"):
        href = a.get("href", "").strip()
        title = " ".join(a.get_text().split())
        if len(title) < 12:
            continue
        if ANAHTAR_KELIMELER and not any(k.lower() in title.lower() for k in ANAHTAR_KELIMELER):
            continue

        full = None
        if store == "Teknosa" and "-p-" in href:
            full = href if href.startswith("http") else f"https://teknosa.com{href}"
        elif store == "MediaMarkt" and "/product/" in href:
            full = href if href.startswith("http") else f"https://mediamarkt.com.tr{href}"
        elif store == "Vatan" and href.endswith(".html") and "/firsat-urunler" not in href:
            full = href if href.startswith("http") else f"https://vatanbilgisayar.com{href}"

        if full:
            parent_text = " ".join(a.parent.parent.get_text().split()) if a.parent and a.parent.parent else ""
            price_match = re.search(r"(\d{1,3}(?:\.\d{3})*(?:,\d{2})?\s*TL|₺\s*\d{1,3}(?:\.\d{3})*)", parent_text)
            price = price_match.group(1) if price_match else "—"
            items[full] = {"title": title[:110], "price": price}
    return items

def main():
    seen = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}
    first_run = len(seen) == 0
    counts = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        for store, url in URLS.items():
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=35000)
                page.wait_for_timeout(4500)
                found = extract_products(store, page.content())
                counts[store] = len(found)
                for link, meta in found.items():
                    if link not in seen:
                        seen[link] = meta
                        if not first_run:
                            send_telegram(
                                f"Yeni Outlet ({store})\n{meta['title']}\nFiyat: {meta['price']}\n{link}"
                            )
            except Exception as exc:
                counts[store] = f"Hata ({exc})"
        browser.close()

    STATE_FILE.write_text(json.dumps(seen, ensure_ascii=False, indent=2), encoding="utf-8")
    if first_run:
        ozet = "\n".join(f"- {k}: {v}" for k, v in counts.items())
        send_telegram(f"Outlet takip başladı. İlk tarama:\n{ozet}")

if __name__ == "__main__":
    main()
