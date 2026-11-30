import os
import re
import sys
import json
import time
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
DATA_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)
LEADS_FILE = DATA_DIR / "leads.json"

MAX_NEW_LEADS_PER_RUN = 12
MAX_EMAILS_PER_RUN = 6
MAX_FOLLOWUPS_PER_RUN = 3
FOLLOWUP_AFTER_SECONDS = 72 * 3600  # Tự gửi thư nhắc nhẹ sau 3 ngày

VN_ZONES = [
    ("TP.HCM - Quận 1/3/5", "10.75,106.66,10.80,106.71"),
    ("TP.HCM - Thủ Đức / Bình Thạnh", "10.80,106.70,10.86,106.78"),
    ("TP.HCM - Quận 7 / Tân Bình", "10.72,106.64,10.81,106.73"),
    ("Hà Nội - Hoàn Kiếm / Đống Đa", "21.00,105.81,21.04,105.86"),
    ("Hà Nội - Cầu Giấy / Thanh Xuân", "20.98,105.77,21.04,105.82"),
    ("Đà Nẵng", "16.03,108.19,16.08,108.25"),
    ("Đà Lạt", "11.92,108.42,11.96,108.46"),
    ("Nha Trang", "12.22,109.18,12.26,109.20"),
    ("Cần Thơ", "10.02,105.76,10.05,105.79"),
    ("Hải Phòng", "20.84,106.66,20.87,106.70"),
    ("Huế", "16.45,107.57,16.48,107.61"),
    ("Vũng Tàu", "10.33,107.06,10.37,107.10"),
    ("Biên Hòa", "10.94,106.80,10.97,106.85"),
    ("Thủ Dầu Một (Bình Dương)", "10.96,106.64,11.00,106.68"),
    ("Phan Thiết", "10.91,108.08,10.95,108.12"),
    ("Quy Nhơn", "13.75,109.20,13.79,109.24"),
]

CATEGORY_LABELS = {
    "cafe": "Quán Cà phê / Trà sữa",
    "restaurant": "Nhà hàng / Quán ăn",
    "fast_food": "Quán ăn nhanh",
    "beauty": "Spa / Làm đẹp",
    "hairdresser": "Tiệm Tóc / Barber",
    "bakery": "Tiệm Bánh ngọt",
    "florist": "Shop Hoa tươi",
    "clothes": "Shop Thời trang",
    "mobile_phone": "Shop Phụ kiện / Điện thoại",
    "hotel": "Khách sạn / Homestay",
    "guest_house": "Homestay / Nhà nghỉ",
    "dentist": "Phòng khám / Nha khoa",
    "fitness_centre": "Phòng Gym / Yoga",
}

FORUM_FEEDS = [
    ("Reddit r/forhire", "https://www.reddit.com/r/forhire/new.rss?limit=20", True),
    ("Reddit r/slavelabour", "https://www.reddit.com/r/slavelabour/new.rss?limit=20", True),
    ("Reddit r/freelance_forhire", "https://www.reddit.com/r/freelance_forhire/new.rss?limit=20", True),
    ("Reddit r/DesignJobs", "https://www.reddit.com/r/DesignJobs/new.rss?limit=15", True),
    ("Reddit r/DoneDirtCheap", "https://www.reddit.com/r/DoneDirtCheap/new.rss?limit=15", True),
    ("Reddit r/HireAWriter", "https://www.reddit.com/r/HireAWriter/new.rss?limit=15", True),
    ("WeWorkRemotely Frontend", "https://weworkremotely.com/categories/remote-front-end-programming-jobs.rss", False),
    ("WeWorkRemotely Design", "https://weworkremotely.com/categories/remote-design-jobs.rss", False),
]

FORUM_KEYWORDS = (
    "web", "website", "landing", "html", "css", "page", "menu", "portfolio", "frontend",
    "script", "python", "tool", "bot", "automation", "scrape", "sheets", "ui", "ux",
    "writer", "article", "content", "video script", "tiktok", "copy", "doc",
)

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


def extract_email(raw: str) -> str:
    m = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", raw or "")
    return m.group(0).lower() if m else ""


def hunt_vn_businesses(seen_ids: set):
    zones = list(VN_ZONES)
    random.shuffle(zones)
    found = []

    for city, bbox in zones[:4]:
        query = f"""
        [out:json][timeout:25];
        (
          node["name"][!"website"][!"contact:website"]["amenity"~"cafe|restaurant|fast_food|dentist"]({bbox});
          node["name"][!"website"][!"contact:website"]["shop"~"beauty|hairdresser|bakery|florist|clothes|mobile_phone"]({bbox});
          node["name"][!"website"][!"contact:website"]["tourism"~"hotel|guest_house"]({bbox});
          node["name"][!"website"][!"contact:website"]["leisure"="fitness_centre"]({bbox});
        );
        out body 65;
        """
        elements = []
        for ep in OVERPASS_ENDPOINTS:
            try:
                res = requests.post(
                    ep,
                    data={"data": query},
                    headers={"User-Agent": "AIStudio247Hunter/3.0"},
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
            found.append({
                "id": lead_id,
                "type": "vn_biz",
                "source": "Bản đồ VN (Chưa có Web)",
                "name": name,
                "category": CATEGORY_LABELS.get(raw_cat, "Cửa hàng / Dịch vụ"),
                "city": city,
                "email": email,
                "phone": phone,
                "link": fb,
                "detail": f"{name} ({CATEGORY_LABELS.get(raw_cat, raw_cat)}) tại {city}, hiện chưa có trang web giới thiệu hoặc menu online.",
            })

    found.sort(key=lambda x: 0 if x["email"] else 1)
    return found


def parse_feed_entries(xml_text: str):
    entries = []
    root = ET.fromstring(xml_text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("atom:entry", ns):
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        link_el = entry.find("atom:link", ns)
        link = link_el.attrib.get("href", "") if link_el is not None else ""
        eid = (entry.findtext("atom:id", default="", namespaces=ns) or link).strip()
        if title and link:
            entries.append((eid, title, link))

    if not entries:
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            eid = (item.findtext("guid") or link).strip()
            if title and link:
                entries.append((eid, title, link))
    return entries


def hunt_freelance_forums(seen_ids: set):
    feeds = list(FORUM_FEEDS)
    random.shuffle(feeds)
    found = []

    for src_name, url, require_hiring_tag in feeds:
        try:
            res = requests.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; AIStudioRadar/3.0)"},
                timeout=15,
            )
            if not res.ok:
                continue
            for eid, title, link in parse_feed_entries(res.text):
                low = title.lower()
                if require_hiring_tag:
                    if not any(tag in low for tag in ("[hiring]", "[task]", "hiring", "looking for", "need someone")):
                        continue
                    if "[for hire]" in low or "[offer]" in low:
                        continue
                if not any(k in low for k in FORUM_KEYWORDS):
                    continue
                lead_id = f"rss_{abs(hash(eid)) % 10**10}"
                if lead_id in seen_ids:
                    continue
                found.append({
                    "id": lead_id,
                    "type": "forum",
                    "source": src_name,
                    "name": title[:110],
                    "category": "Khách đang cần thuê",
                    "city": "Diễn đàn Online",
                    "email": "",
                    "phone": "",
                    "link": link,
                    "detail": title,
                })
                if len(found) >= 6:
                    return found
        except Exception:
            continue
    return found


def generate_pitches(candidates: list) -> dict:
    gallery_url = f"{SITE_URL}/mau/" if SITE_URL else ""
    chat_url = f"{SITE_URL}/?chat=1" if SITE_URL else ""

    brief_list = [
        {
            "id": c["id"],
            "type": c.get("type", "vn_biz"),
            "name": c["name"],
            "category": c["category"],
            "city": c["city"],
            "source": c["source"],
            "detail": c["detail"],
        }
        for c in candidates
    ]

    sys_prompt = (
        "Bạn là chuyên viên tiếp cận khách hàng lịch sự, tự nhiên của AI Studio 24/7 "
        "(nhận làm trang web giới thiệu/menu QR/landing page/tool Python/kịch bản giao nhanh 10 phút từ 80k–300k). "
        "Với mỗi khách trong danh sách: "
        "- Nếu type='forum' và tiêu đề tiếng Anh: viết pitch tiếng Anh ngắn gọn 3 câu kèm link portfolio và mời nhắn trực tiếp. "
        "- Nếu là quán/cửa hàng Việt Nam: viết lời chào tiếng Việt tự nhiên, chân thành, mời trả lời ngay email này hoặc bấm link tư vấn AI 24/7 để nhận bản xem trước miễn phí ý tưởng. "
        'Trả về ĐÚNG JSON: {"pitches": [{"id": "...", "subject": "tiêu đề email ngắn", "email_body": "3-4 câu", "short_dm": "tin nhắn ngắn để dán Facebook/Zalo/Reddit"}]}'
    )
    user_prompt = (
        f"Link Kho Mẫu: {gallery_url}\nLink Tư vấn AI 24/7: {chat_url}\n"
        f"Danh sách khách:\n{json.dumps(brief_list, ensure_ascii=False)}"
    )
    data = ask_gemini(sys_prompt, user_prompt, expect_json=True)
    return {p["id"]: p for p in data.get("pitches", []) if "id" in p}


def send_outreach_email(to_email: str, subject: str, body_text: str):
    gallery_url = f"{SITE_URL}/mau/" if SITE_URL else ""
    chat_url = f"{SITE_URL}/?chat=1" if SITE_URL else ""
    paragraphs = "".join(
        f"<p style='margin:0 0 12px;'>{line.strip()}</p>"
        for line in body_text.splitlines()
        if line.strip()
    )
    html = f"""
    <div style="font-family:system-ui,sans-serif;color:#1e293b;line-height:1.65;max-width:560px;">
      {paragraphs}
      <p style="margin:16px 0;">
        <a href="{gallery_url}" target="_blank" style="display:inline-block;padding:10px 16px;background:#4f46e5;color:#fff;text-decoration:none;border-radius:8px;font-weight:600;margin-right:8px;">Xem mẫu thực tế</a>
        <a href="{chat_url}" target="_blank" style="display:inline-block;padding:10px 16px;background:#ec4899;color:#fff;text-decoration:none;border-radius:8px;font-weight:600;">💬 Chat tư vấn AI 24/7</a>
      </p>
      <p style="font-size:12px;color:#64748b;">Bạn chỉ cần <b>trả lời trực tiếp email này</b> (ghi tên quán + yêu cầu), trợ lý AI sẽ báo giá & lên phương án ngay trong vài phút.</p>
      <p style="font-size:11px;color:#94a3b8;margin-top:16px;border-top:1px solid #e2e8f0;padding-top:10px;">
        AI Studio 24/7 • Nếu bên bạn chưa có nhu cầu, vui lòng bỏ qua thư này để mình không làm phiền thêm.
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


def run_auto_followups(existing: list) -> int:
    if not (GMAIL_USER and GMAIL_APP_PASSWORD):
        return 0
    now_ts = int(time.time())
    sent = 0
    for item in existing:
        if sent >= MAX_FOLLOWUPS_PER_RUN:
            break
        if item.get("status") != "AUTO_EMAILED" or item.get("followup_sent"):
            continue
        sent_ts = int(item.get("sent_ts") or 0)
        if not sent_ts or (now_ts - sent_ts) < FOLLOWUP_AFTER_SECONDS:
            continue
        email = item.get("email")
        if not email:
            continue
        try:
            subj = f"Re: {item.get('subject') or 'Gợi ý mẫu web cho ' + item.get('name', '')}"
            body = (
                f"Chào {item.get('name', 'bạn')},\n"
                "Mình xin phép nhắn lại nhẹ một chút phòng khi thư trước bị trôi.\n"
                "Bên mình vừa cập nhật thêm vài mẫu trang giới thiệu & menu QR mới nhìn rất gọn trên điện thoại (chi phí trọn gói chỉ từ 150k, xong bản xem trước trong 10 phút). "
                "Nếu bên bạn cần xem thử ý tưởng riêng cho quán, cứ trả lời trực tiếp email này nhé!"
            )
            send_outreach_email(email, subj, body)
            item["followup_sent"] = True
            item["status"] = "FOLLOWED_UP"
            sent += 1
        except Exception:
            continue
    return sent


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
    emailed = sum(1 for x in leads if x.get("status") in ("AUTO_EMAILED", "FOLLOWED_UP"))
    forum_cnt = sum(1 for x in leads if x.get("type") == "forum" or str(x.get("id", "")).startswith("rss_"))
    vn_cnt = total - forum_cnt

    cards_html = []
    for idx, item in enumerate(leads[:90]):
        st = item.get("status")
        is_sent = st in ("AUTO_EMAILED", "FOLLOWED_UP")
        is_forum = item.get("type") == "forum" or str(item.get("id", "")).startswith("rss_")
        card_type = "emailed" if is_sent else ("forum" if is_forum else "vn_biz")

        if st == "FOLLOWED_UP":
            badge = '<span class="text-[11px] px-2.5 py-0.5 rounded-full bg-violet-100 text-violet-700 font-bold">🔁 Đã gửi + Nhắc lần 2</span>'
        elif st == "AUTO_EMAILED":
            badge = '<span class="text-[11px] px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-700 font-bold">✅ AI đã gửi Email</span>'
        elif is_forum:
            badge = '<span class="text-[11px] px-2.5 py-0.5 rounded-full bg-sky-100 text-sky-800 font-bold">🌍 Kèo Diễn đàn</span>'
        else:
            badge = '<span class="text-[11px] px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-800 font-bold">📩 Quán VN — Bấm nhắn</span>'

        contact_btns = []
        if item.get("email"):
            contact_btns.append(f'<a href="mailto:{esc(item["email"])}" class="px-3 py-1.5 rounded-xl bg-violet-100 text-violet-800 text-xs font-bold">✉️ {esc(item["email"])}</a>')
        if item.get("phone"):
            clean_tel = re.sub(r"[^\d+]", "", item["phone"])
            contact_btns.append(f'<a href="tel:{esc(clean_tel)}" class="px-3 py-1.5 rounded-xl bg-emerald-100 text-emerald-800 text-xs font-bold">📞 {esc(item["phone"])}</a>')
        if item.get("link"):
            lbl = "🔗 Mở bài đăng gốc" if is_forum else "🔗 Mở Facebook quán"
            contact_btns.append(f'<a href="{esc(item["link"])}" target="_blank" class="px-3 py-1.5 rounded-xl bg-sky-100 text-sky-800 text-xs font-bold">{lbl}</a>')

        dm_text = item.get("short_dm") or item.get("email_body") or ""
        cards_html.append(f"""
        <div data-type="{card_type}" class="lead-card bg-white/90 border-2 border-pink-100 rounded-3xl p-4 shadow-sm flex flex-col justify-between">
          <div>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="text-[11px] font-bold text-pink-600">{esc(item.get("category"))} • {esc(item.get("city"))}</span>
              {badge}
            </div>
            <h3 class="text-base font-bold text-violet-950 mt-2">{esc(item.get("name"))}</h3>
            <p class="text-[11px] text-slate-400 mt-0.5">Nguồn: {esc(item.get("source"))} • {esc(item.get("time"))}</p>
            <div class="flex flex-wrap gap-1.5 mt-3">{"".join(contact_btns)}</div>
            <div class="mt-3 bg-violet-50 rounded-2xl p-3 border border-violet-100">
              <div class="text-[11px] font-bold text-violet-700 mb-1">🦊 Lời chào Cáo AI soạn sẵn:</div>
              <p id="dm-{idx}" class="text-xs text-slate-700 whitespace-pre-wrap leading-relaxed">{esc(dm_text)}</p>
            </div>
          </div>
          <div class="mt-3 flex justify-end">
            <button onclick="copyDm('dm-{idx}', this)" class="px-3.5 py-2 rounded-2xl bg-pink-500 hover:bg-pink-600 text-white text-xs font-bold transition">📋 Copy lời chào</button>
          </div>
        </div>
        """)

    grid_body = "\n".join(cards_html) if cards_html else '<div class="col-span-full text-center py-12 text-slate-500 text-sm">Chưa có khách nào — hãy chạy workflow AI Auto Hunter!</div>'
    html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Bảng Săn Khách Đa Nguồn — Cáo AI Hunter 24/7</title>
  <link href="https://fonts.googleapis.com/css2?family=Quicksand:wght@500;600;700&display=swap" rel="stylesheet" />
  <script src="https://cdn.tailwindcss.com"></script>
  <style>body {{ font-family: 'Quicksand', system-ui, sans-serif; background: radial-gradient(circle at top left, #fff1f7 0%, #f3f0ff 50%, #ecfeff 100%); }}</style>
</head>
<body class="min-h-screen p-4 md:p-8 text-slate-800">
  <div class="max-w-5xl mx-auto">
    <header class="bg-white/90 border-2 border-pink-100 rounded-3xl p-4 md:p-5 flex flex-wrap items-center justify-between gap-3 shadow-sm">
      <div class="flex items-center gap-3">
        <div class="w-12 h-12 rounded-2xl bg-gradient-to-br from-orange-400 to-pink-500 flex items-center justify-center text-2xl shadow">🦊</div>
        <div>
          <h1 class="text-xl md:text-2xl font-bold text-violet-950">Bảng Săn Khách Đa Nguồn — Cáo AI</h1>
          <p class="text-xs text-slate-500">16 tỉnh thành VN + 8 nguồn diễn đàn/việc làm • Tự gửi mail & tự nhắc lần 2</p>
        </div>
      </div>
      <div class="flex flex-wrap gap-2">
        <a href="office.html" class="px-3.5 py-2 rounded-2xl bg-pink-100 text-pink-800 text-xs font-bold">🏠 Văn phòng AI</a>
        <a href="mau/posts.html" class="px-3.5 py-2 rounded-2xl bg-amber-100 text-amber-800 text-xs font-bold">📢 Bài đăng diễn đàn</a>
        <a href="mau/index.html" class="px-3.5 py-2 rounded-2xl bg-sky-100 text-sky-800 text-xs font-bold">🎨 Kho mẫu</a>
        <a href="admin.html" class="px-3.5 py-2 rounded-2xl bg-slate-100 text-slate-700 text-xs font-bold">⚙️ Quản trị</a>
      </div>
    </header>
    <section class="grid grid-cols-2 md:grid-cols-4 gap-3 mt-4">
      <div class="bg-white/90 border-2 border-violet-100 rounded-3xl p-3.5"><div class="text-xs font-semibold text-violet-700">🎯 Tổng khách</div><div class="text-xl font-bold text-violet-900 mt-1">{total}</div></div>
      <div class="bg-white/90 border-2 border-emerald-100 rounded-3xl p-3.5"><div class="text-xs font-semibold text-emerald-700">✉️ AI tự gửi Mail</div><div class="text-xl font-bold text-emerald-600 mt-1">{emailed}</div></div>
      <div class="bg-white/90 border-2 border-sky-100 rounded-3xl p-3.5"><div class="text-xs font-semibold text-sky-700">🌍 Kèo Diễn đàn</div><div class="text-xl font-bold text-sky-600 mt-1">{forum_cnt}</div></div>
      <div class="bg-white/90 border-2 border-amber-100 rounded-3xl p-3.5"><div class="text-xs font-semibold text-amber-700">🏪 Quán VN</div><div class="text-xl font-bold text-amber-600 mt-1">{vn_cnt}</div></div>
    </section>
    <div class="flex flex-wrap gap-2 mt-4">
      <button onclick="filterLeads('all', this)" class="filter-btn px-3.5 py-1.5 rounded-full text-xs font-bold bg-violet-600 text-white">Tất cả</button>
      <button onclick="filterLeads('forum', this)" class="filter-btn px-3.5 py-1.5 rounded-full text-xs font-bold bg-white text-slate-700 border">🌍 Kèo Diễn đàn</button>
      <button onclick="filterLeads('vn_biz', this)" class="filter-btn px-3.5 py-1.5 rounded-full text-xs font-bold bg-white text-slate-700 border">🏪 Quán VN</button>
      <button onclick="filterLeads('emailed', this)" class="filter-btn px-3.5 py-1.5 rounded-full text-xs font-bold bg-white text-slate-700 border">✅ Đã tự gửi Email</button>
    </div>
    <section class="grid grid-cols-1 md:grid-cols-2 gap-4 mt-4">{grid_body}</section>
  </div>
  <script>
    function copyDm(id, btn) {{
      navigator.clipboard.writeText(document.getElementById(id).innerText).then(() => {{
        const old = btn.innerText; btn.innerText = "✅ Đã copy!"; setTimeout(() => btn.innerText = old, 1500);
      }});
    }}
    function filterLeads(type, btn) {{
      document.querySelectorAll('.filter-btn').forEach(b => {{ b.classList.remove('bg-violet-600','text-white'); b.classList.add('bg-white','text-slate-700'); }});
      btn.classList.remove('bg-white','text-slate-700'); btn.classList.add('bg-violet-600','text-white');
      document.querySelectorAll('.lead-card').forEach(c => {{ c.style.display = (type === 'all' || c.getAttribute('data-type') === type) ? 'flex' : 'none'; }});
    }}
  </script>
</body>
</html>"""
    (DOCS_DIR / "leads.html").write_text(html, encoding="utf-8")


def main():
    existing = load_leads()
    seen_ids = {item["id"] for item in existing if "id" in item}
    followup_count = run_auto_followups(existing)

    push_log("Agent Hunter", "Cáo đang quét 16 tỉnh thành VN & 8 nguồn diễn đàn cần thuê...")

    forum_leads = hunt_freelance_forums(seen_ids)
    vn_leads = hunt_vn_businesses(seen_ids)

    selected_forum = forum_leads[:6]
    selected_vn = vn_leads[: max(0, MAX_NEW_LEADS_PER_RUN - len(selected_forum))]
    candidates = (selected_vn + selected_forum)[:MAX_NEW_LEADS_PER_RUN]

    if not candidates:
        save_leads(existing)
        rebuild_leads_page(existing)
        push_log("Agent Hunter", f"Chưa có khách mới lượt này (đã gửi {followup_count} email nhắc lần 2).")
        return

    pitches = generate_pitches(candidates)
    sent_count = 0
    new_items = []
    timestamp = now_vn()
    now_ts = int(time.time())

    for c in candidates:
        pitch = pitches.get(c["id"], {})
        subject = pitch.get("subject") or f"Gợi ý mẫu trang web giới thiệu cho {c['name']}"
        email_body = pitch.get("email_body") or f"Chào {c['name']}, bên mình chuyên làm trang web giới thiệu & menu QR giao nhanh từ 150k, gửi bạn tham khảo kho mẫu nhé!"
        short_dm = pitch.get("short_dm") or email_body

        status = "READY_DM"
        sent_ts = 0
        if c["email"] and GMAIL_USER and GMAIL_APP_PASSWORD and sent_count < MAX_EMAILS_PER_RUN:
            try:
                send_outreach_email(c["email"], subject, email_body)
                status = "AUTO_EMAILED"
                sent_ts = now_ts
                sent_count += 1
            except Exception as e:
                print(f"Không gửi được mail tới {c['email']}: {e}")

        new_items.append({
            **c,
            "subject": subject,
            "email_body": email_body,
            "short_dm": short_dm,
            "status": status,
            "sent_ts": sent_ts,
            "followup_sent": False,
            "time": timestamp,
        })

    all_leads = new_items + existing
    save_leads(all_leads)
    rebuild_leads_page(all_leads)

    leads_url = f"{SITE_URL}/leads.html" if SITE_URL else ""
    summary = f"Săn được {len(new_items)} khách mới ({len(selected_forum)} diễn đàn, {len(selected_vn)} quán VN), tự gửi {sent_count} mail mới + {followup_count} mail nhắc lần 2."
    push_log("Agent Hunter", summary, "HUNTER", "SUCCESS")

    lines = [f"🦊 **CÁO AI SĂN ĐƯỢC {len(new_items)} KHÁCH** (Gửi {sent_count} mail mới | {followup_count} nhắc lần 2)"]
    for it in new_items[:6]:
        tag = "✅ Đã gửi Email" if it["status"] == "AUTO_EMAILED" else ("🌍 Diễn đàn" if it.get("type") == "forum" else "📩 Quán VN")
        lines.append(f"• **{it['name'][:65]}** ({it['city']}) — {tag} | {it['email'] or it['phone'] or it['link']}")
    if leads_url:
        lines.append(f"📋 Xem toàn bộ & copy lời chào: {leads_url}")
    notify_discord("\n".join(lines))


if __name__ == "__main__":
    main()
