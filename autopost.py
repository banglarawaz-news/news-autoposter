"""বাংলার আওয়াজ: RSS থেকে নতুন খবর টেলিগ্রাম চ্যানেলে পাঠায়।"""
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

FEED_URL = os.environ.get("FEED_URL", "https://www.banglarawaz.in/feed")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "@banglarawaz_news")
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
STATE_FILE = "posted.json"
MAX_PER_RUN = 5      # এক রানে সর্বোচ্চ এতগুলো পোস্ট
KEEP = 300           # মনে রাখা খবরের সংখ্যা
USER_AGENT = "Mozilla/5.0 (compatible; BanglarAwazBot/1.0)"
CONTENT_TAG = "{http://purl.org/rss/1.0/modules/content/}encoded"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def clean(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def short(text, limit=180):
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind("।"), cut.rfind("."), cut.rfind("?"), cut.rfind("!"))
    if end >= limit * 0.5:
        return cut[: end + 1]
    return cut.rsplit(" ", 1)[0] + "…"


def parse_feed(xml_bytes):
    root = ET.fromstring(xml_bytes)
    items = []
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        guid = (it.findtext("guid") or link).strip()
        desc = clean(it.findtext("description")) or clean(it.findtext(CONTENT_TAG))
        desc = re.sub(r"(?i)\bthe post\b.*?\bappeared first on\b.*$", "", desc).strip()
        if desc.startswith(title):
            desc = desc[len(title):].strip(" -–:।")
        if title and link:
            items.append({"id": guid, "title": title, "link": link, "summary": short(desc)})
    return items  # ফিডের ক্রম: সবচেয়ে নতুন আগে


def build_message(item):
    parts = ["🔴 <b>%s</b>" % html.escape(item["title"])]
    if item["summary"]:
        parts.append(html.escape(item["summary"]))
    parts.append("👉 পুরো খবর: " + html.escape(item["link"]))
    return "\n\n".join(parts)


def send(text):
    data = urllib.parse.urlencode(
        {"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"}
    ).encode()
    url = "https://api.telegram.org/bot%s/sendMessage" % TOKEN
    try:
        with urllib.request.urlopen(url, data=data, timeout=30) as resp:
            body = json.load(resp)
    except urllib.error.HTTPError as err:
        try:
            body = json.loads(err.read().decode() or "{}")
        except Exception:
            body = {}
    except Exception as err:  # নেটওয়ার্ক সমস্যা; URL (টোকেনসহ) ছাপা হয় না
        print("Send failed:", type(err).__name__)
        return False
    if not body.get("ok"):
        print("Telegram error:", body.get("description"))
        return False
    return True


def load_state():
    if not os.path.exists(STATE_FILE):
        return None
    with open(STATE_FILE, encoding="utf-8") as fh:
        return json.load(fh)


def save_state(ids):
    with open(STATE_FILE, "w", encoding="utf-8") as fh:
        json.dump(ids[-KEEP:], fh, ensure_ascii=False, indent=1)


def main():
    if not TOKEN:
        sys.exit("TELEGRAM_BOT_TOKEN পাওয়া যায়নি")
    items = parse_feed(fetch(FEED_URL))
    if not items:
        sys.exit("ফিডে কোনো খবর পাওয়া যায়নি")

    seen = load_state()
    if seen is None:
        # প্রথমবার: শুধু সর্বশেষ খবরটা পাঠিয়ে পরীক্ষা, বাকিগুলো পুরোনো ধরে রাখা
        seen = []
        to_send = items[:1]
    else:
        known = set(seen)
        to_send = [i for i in items if i["id"] not in known][:MAX_PER_RUN]

    failed = set()
    for item in reversed(to_send):  # পুরোনো আগে, নতুন পরে
        if send(build_message(item)):
            print("Posted:", item["title"][:60])
            time.sleep(3)
        else:
            failed.add(item["id"])

    known = set(seen)
    for item in reversed(items):
        if item["id"] not in known and item["id"] not in failed:
            seen.append(item["id"])
            known.add(item["id"])
    save_state(seen)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
