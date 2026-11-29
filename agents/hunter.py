import os
import re
import sys
import json
import random
import smtplib
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path
from email.header import Header
from email.utils import formataddr
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from agents.gemini_client import ask_gemini

APPS_SCRIPT_URL = os.environ.get("APPS_SCRIPT_URL", "").strip()
BRIDGE_SECRET = os.environ.get("BRIDGE_SECRET", "").strip()
SITE_URL = os.environ.get("SITE_URL", "").strip().rstrip("/")
GMAIL_USER = (os.environ.get("OUTREACH_GMAIL_USER") or os.environ.get("GMAIL_USER") or "").strip()
GMAIL_APP_PASSWORD = re.sub(
    r"\s+", "", os.environ.get("OUTREACH_GMAIL_APP_PASSWORD") or os.environ.get("GMAIL_APP_PASSWORD") or ""
)
DISCORD_WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "").strip()

DATA_DIR = ROOT_DIR / "data"
DOCS_DIR = ROOT_DIR / "docs"
CATALOG_FILE = DOCS_DIR / "mau" / "catalog.json"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)
LEADS_FILE = DATA_DIR / "leads.json"

MAX_NEW_LEADS_PER_RUN = 10
MAX_EMAILS_PER_RUN = 6

VN_ZONES = [
    ("TP.HCM - Q1/Q3/PN", "10.76,106.67,10.80,106.71"),
    ("TP.HCM - Bình Thạnh/Thủ Đức", "10.79,106.70,10.85,106.77"),
    ("Hà Nội - Hoàn Kiếm/Đống Đa", "21.00,105.81,21.04,105.86"),
    ("Hà Nội - Cầu Giấy/Thanh Xuân", "20.99,105.78,21.04,105.82"),
    ("Đà Nẵng", "16.03,108.19,108.25" if False else "16.03,108.19,16.08,108.25"),
    ("Đà Lạt", "11.92,108.42,11.96,108.46"),
    ("Nha Trang", "12.22,109.18,12.26,109.20"),
    ("Cần Thơ", "10.02,105.76,10.05,105.79"),
    ("Vũng Tàu", "10.33,107.07,10.37,107.11"),
    ("Huế", "16.45,107.57,16.48,107.61"),
    ("Hải Phòng", "20.84,106.67,20.87,106.71"),
    ("Quy Nhơn", "13.75,109.21,13.79,109.24"),
]

CATEGORY_LABELS = {
    "cafe": "Quán Cà phê / Trà sữa",
    "restaurant": "Nhà hàng / Quán ăn",
    "fast_food": "Quán ăn nhanh",
    "beauty": "Spa / Nail / Làm đẹp",
    "hairdresser": "Tiệm Tóc / Barber",
    "bakery": "Tiệm Bánh ngọt",
    "florist": "Shop Hoa tươi",
    "clothes": "Shop Thời trang",
    "mobile_phone": "Shop Phụ kiện / Điện thoại",
    "hotel": "Khách sạn / Homestay",
    "guest_house": "Homestay / Villa",
    "dentist": "Phòng khám Nha khoa",
    "fitness_centre": "Phòng Gym / Pilates",
}

CATEGORY_DEMO_HINTS = {
    "cafe": ("ca-phe", "tra-sua"),
    "restaurant": ("quan-nuong", "ca-phe"),
    "fast_food": ("quan-nuong", "tra-sua"),
    "beauty": ("tiem-nail", "spa"),
    "hairdresser": ("barber", "tiem-nail"),
    "bakery": ("tiem-banh", "tra-sua"),
    "florist": ("shop-hoa",),
    "clothes": ("thoi-trang", "shop-phu-kien"),
    "mobile_phone": ("shop-phu-kien", "cyber-game"),
    "hotel": ("homestay",),
    "guest_house": ("homestay",),
    "dentist": ("nha-khoa", "spa"),
    "fitness_centre": ("phong-gym", "spa"),
}

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]


def now_vn() -> str:
    return datetime.now(timezone(timedelta(hours=7))).strftime("%H:%M %d/%m/%Y")


def push_log(agent: str, message: str, order_id: str = "HUNTER", level: str = "INFO"):
    print(f"[{level}] {agent}: {message}")
    if not APPS_SCRIPT_URL or not BRIDGE_SECRET:
        return
    try:
        requests.post(
            APPS_SCRIPT_URL,
            json={
                "action": "log",
                "secret": BRIDGE_SECRET,
                "agent": agent,
                "orderId": order_id,
                "message": message,
                "level": level,
            },
            timeout=25,
        )
    except Exception:
        pass


def notify_discord(message: str):
    if not DISCORD_WEBHOOK:
        return
    try:
        requests.post(DISCORD_WEBHOOK, json={"content": message[:1900]}, timeout=15)
    except Exception:
        pass


def load_leads():
    if LEADS_FILE.exists():
        try:
            return json.loads(LEADS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def save_leads(leads):
    LEADS_FILE.write_text(json.dumps(leads[:250], ensure_ascii=False, indent=2), encoding="utf-8")


def load_catalog():
    if CATALOG_FILE.exists():
        try:
            return json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def pick_matching_demo(raw_cat: str, catalog: list) -> str:
    base_gallery = f"{SITE_URL}/mau/" if SITE_URL else ""
    if not SITE_URL or not catalog:
        return base_gallery
    hints = CATEGORY_DEMO_HINTS.get(raw_cat, ())
    for h in hints:
        for item in reversed(catalog):
            if h in (item.get("slug") or ""):
                return f"{SITE_URL}/mau/{item['slug']}.html"
    return base_gallery


def extract_email(raw: str) -> str:
    m = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", raw or "")
    return m.group(0).lower() if m else ""


def hunt_vn_businesses(seen_ids: set, catalog: list):
    zones = list(VN_ZONES)
    random.shuffle(zones)
    found = []

    for city, bbox in zones[:3]:
        query = f"""
        [out:json][timeout:25];
        (
          node["name"][!"website"][!"contact:website"]["amenity"~"cafe|restaurant|fast_food|dentist"]({bbox});
          node["name"][!"website"][!"contact:website"]["shop"~"beauty|hairdresser|bakery|florist|clothes|mobile_phone"]({bbox});
          node["name"][!"website"][!"contact:website"]["tourism"~"hotel|guest_house"]({bbox});
          node["name"][!"website"][!"contact:website"]["leisure"="fitness_centre"]({bbox});
        );
        out body 80;
        """
        elements = []
        for ep in OVERPASS_ENDPOINTS:
            try:
                res = requests.post(
                    ep,
                    data={"data": query},
                    headers={"User-Agent": "AIStudio247Hunter/2.0"},
                    timeout=28,
                )
                if res.ok:
                    elements = res.json().get("elements", [])
                    break
            except Exception:
                continue

        random.shuffle(elements)
        for el in elements:
            tags = el.get("tags", {})
            name = (tags.get("name") or "").strip()
            if not name:
                continue
            lead_id = f"osm_{el.get('id')}"
            if lead_id in seen_ids:
                continue

            email = extract_email(tags.get("email") or tags.get("contact:email") or "")
            phone = (tags.get("phone") or tags.get("contact:phone") or "").strip()
            fb = (tags.get("contact:facebook") or tags.get("facebook") or "").strip()
            if fb and not fb.startswith("http"):
                fb = f"https://facebook.com/{fb.lstrip('@/')}"

            if not (email or phone or fb):
                continue

            raw_cat = (
                tags.get("amenity")
                or tags.get("shop")
                or tags.get("tourism")
                or tags.get("leisure")
                or "business"
            )
            demo_url = pick_matching_demo(raw_cat, catalog)
            found.append({
                "id": lead_id,
                "type": "vn_map",
                "source": "Bản đồ VN (Chưa có Web)",
                "name": name,
                "category": CATEGORY_LABELS.get(raw_cat, "Cửa hàng / Dịch vụ"),
                "city": city,
                "email": email,
                "phone": phone,
                "link": fb,
                "demo_url": demo_url,
                "detail": f"{name} ({CATEGORY_LABELS.get(raw_cat, raw_cat)}) tại {city}, hiện chưa có trang web giới thiệu hoặc menu QR online.",
            })

    found.sort(key=lambda x: 0 if x["email"] else (1 if x["link"] else 2))
    return found


def hunt_freelance_rss(seen_ids: set):
    feeds = [
        ("Reddit r/forhire", "https://www.reddit.com/r/forhire/new.rss?limit=20", True),
        ("Reddit r/slavelabour", "https://www.reddit.com/r/slavelabour/new.rss?limit=20", True),
        ("Reddit r/freelance_forhire", "https://www.reddit.com/r/freelance_forhire/new.rss?limit=20", True),
        ("Reddit r/DesignJobs", "https://www.reddit.com/r/DesignJobs/new.rss?limit=15", True),
        ("Reddit r/WebDevJobs", "https://www.reddit.com/r/WebDevJobs/new.rss?limit=15", False),
    ]
    keywords = (
        "web", "landing", "html", "css", "script", "python", "website",
        "menu", "tool", "bot", "portfolio", "page", "automation", "scraper", "shopify"
    )
    found = []

    for src_name, url, require_tag in feeds:
        try:
            res = requests.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; AIStudioRadar/2.0)"},
                timeout=15,
            )
            if not res.ok:
                continue
            root = ET.fromstring(res.text)
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            entries = root.findall("atom:entry", ns)

            for entry in entries:
                title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
                link_el = entry.find("atom:link", ns)
                link = link_el.attrib.get("href", "") if link_el is not None else ""
                eid = (entry.findtext("atom:id", default="", namespaces=ns) or link).strip()
                low = title.lower()

                if require_tag and not ("[hiring]" in low or "[task]" in low or "hiring" in low):
                    continue
                if "[for hire]" in low or "[offer]" in low:
                    continue
                if not any(k in low for k in keywords):
                    continue

                lead_id = f"rss_{abs(hash(eid)) % 10**10}"
                if lead_id in seen_ids:
                    continue

                found.append({
                    "id": lead_id,
                    "type": "forum",
                    "source": src_name,
                    "name": title[:100],
                    "category": "Kèo Diễn Đàn / Freelance",
                    "city": "Online",
                    "email": "",
                    "phone": "",
                    "link": link,
                    "demo_url": f"{SITE_URL}/mau/" if SITE_URL else "",
                    "detail": title,
                })
        except Exception:
            continue

    return found[:4]


def generate_pitches(candidates: list) -> dict:
    gallery_url = f"{SITE_URL}/mau/" if SITE_URL else ""
    order_url = f"{SITE_URL}/" if SITE_URL else ""

    brief_list = [
        {
            "id": c["id"],
            "type": c.get("type", "vn_map"),
            "name": c["name"],
            "category": c["category"],
            "city": c["city"],
            "source": c["source"],
            "demo_url": c.get("demo_url") or gallery_url,
            "detail": c["detail"],
        }
        for c in candidates
    ]

    sys_prompt = (
        "Bạn là chuyên viên tìm kiếm khách hàng thân thiện, chân thành của AI Studio 24/7 "
        "(làm web giới thiệu/menu QR/landing page/tool giao nhanh trong ngày chỉ từ 150.000đ). "
        "Với mỗi khách trong danh sách, hãy viết lời chào thật tự nhiên, ngắn gọn, có giá trị, tuyệt đối không viết kiểu spam quảng cáo. "
        "- Nếu type là 'forum' (bài tiếng Anh trên Reddit): viết tiếng Anh chuyên nghiệp, ngắn gọn (2-3 câu), đưa link demo/portfolio và nhận làm nhanh giá tốt. "
        "- Nếu type là 'vn_map' (quán/shop Việt Nam): viết tiếng Việt lịch sự, nhắc đúng tên quán và gợi ý họ xem thử đúng link demo_url cùng ngành. "
        "Trả về ĐÚNG JSON: "
        '{"pitches": [{"id": "...", "subject": "tiêu đề email ngắn", "email_body": "3-4 câu gọn gàng", "short_dm": "tin nhắn ngắn để dán vào Facebook/Zalo/Comment"}]}'
    )
    user_prompt = (
        f"Link Kho Mẫu chung: {gallery_url}\n"
        f"Link Đặt làm nhanh: {order_url}\n"
        f"Danh sách khách:\n{json.dumps(brief_list, ensure_ascii=False)}"
    )

    try:
        data = ask_gemini(sys_prompt, user_prompt, expect_json=True)
        return {p["id"]: p for p in data.get("pitches", []) if "id" in p}
    except Exception as e:
        print(f"Lỗi sinh lời chào Gemini: {e}")
        return {}


def send_outreach_email(to_email: str, subject: str, body_text: str, demo_url: str):
    gallery_url = demo_url or (f"{SITE_URL}/mau/" if SITE_URL else "")
    order_url = f"{SITE_URL}/" if SITE_URL else ""
    paragraphs = "".join(
        f"<p style='margin:0 0 12px;'>{line.strip()}</p>"
        for line in body_text.splitlines()
        if line.strip()
    )
    html = f"""
    <div style="font-family:system-ui,sans-serif;color:#1e293b;line-height:1.65;max-width:560px;">
      {paragraphs}
      <p style="margin:18px 0;">
        <a href="{gallery_url}" target="_blank" style="display:inline-block;padding:10px 16px;background:#4f46e5;color:#fff;text-decoration:none;border-radius:8px;font-weight:600;margin-right:8px;">Xem mẫu thực tế</a>
        <a href="{order_url}" target="_blank" style="display:inline-block;padding:10px 16px;background:#f1f5f9;color:#334155;text-decoration:none;border-radius:8px;font-weight:600;">Đặt làm thử từ 150k</a>
      </p>
      <p style="font-size:12px;color:#94a3b8;margin-top:20px;border-top:1px solid #e2e8f0;padding-top:10px;">
        Trân trọng,<br>AI Studio 24/7 • Nếu bên bạn chưa có nhu cầu, vui lòng bỏ qua email này để mình không làm phiền thêm.
      </p>
    </div>
    """

    msg = MIMEMultipart("alternative")
    msg["From"] = formataddr((str(Header("AI Studio 24/7", "utf-8")), GMAIL_USER))
    msg["To"] = to_email
    msg["Subject"] = str(Header(subject, "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
        server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        server.sendmail(GMAIL_USER, [to_email], msg.as_string())


def esc(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def rebuild_leads_page(leads: list):
    total = len(leads)
    emailed = sum(1 for x in leads if x.get("status") == "AUTO_EMAILED")
    forum_cnt = sum(1 for x in leads if x.get("type") == "forum")
    dm_cnt = total - emailed - forum_cnt

    cards_html = []
    for idx, item in enumerate(leads[:100]):
        is_sent = item.get("status") == "AUTO_EMAILED"
        is_forum = item.get("type") == "forum"
        filter_tag = "emailed" if is_sent else ("forum" if is_forum else "dm")

        if is_sent:
            badge = '<span class="text-[11px] px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-700 font-bold">✅ AI đã gửi Email</span>'
        elif is_forum:
            badge = '<span class="text-[11px] px-2.5 py-0.5 rounded-full bg-indigo-100 text-indigo-700 font-bold">🌐 Kèo Diễn Đàn</span>'
        else:
            badge = '<span class="text-[11px] px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-800 font-bold">📩 Nhắn FB/Zalo</span>'

        contact_btns = []
        if item.get("email"):
            contact_btns.append(
                f'<a href="mailto:{esc(item["email"])}" class="px-3 py-1.5 rounded-xl bg-violet-100 text-violet-800 text-xs font-bold">✉️ {esc(item["email"])}</a>'
            )
        if item.get("phone"):
            clean_tel = re.sub(r"[^\d+]", "", item["phone"])
            zalo_tel = clean_tel.replace("+84", "0")
            contact_btns.append(
                f'<a href="
