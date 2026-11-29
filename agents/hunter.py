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
DATA_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)
LEADS_FILE = DATA_DIR / "leads.json"

MAX_NEW_LEADS_PER_RUN = 6
MAX_EMAILS_PER_RUN = 5

VN_ZONES = [
    ("TP.HCM", "10.75,106.66,10.81,106.72"),
    ("Hà Nội", "21.00,105.79,21.05,105.86"),
    ("Đà Nẵng", "16.03,108.19,16.08,108.25"),
    ("Đà Lạt", "11.92,108.42,11.96,108.46"),
    ("Nha Trang", "12.22,109.18,12.26,109.20"),
    ("Cần Thơ", "10.02,105.76,10.05,105.79"),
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
    LEADS_FILE.write_text(json.dumps(leads[:150], ensure_ascii=False, indent=2), encoding="utf-8")


def extract_email(raw: str) -> str:
    m = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", raw or "")
    return m.group(0).lower() if m else ""


def hunt_vn_businesses(seen_ids: set):
    zones = list(VN_ZONES)
    random.shuffle(zones)
    found = []

    for city, bbox in zones[:2]:
        query = f"""
        [out:json][timeout:25];
        (
          node["name"][!"website"][!"contact:website"]["amenity"~"cafe|restaurant|fast_food"]({bbox});
          node["name"][!"website"][!"contact:website"]["shop"~"beauty|hairdresser|bakery|florist|clothes|mobile_phone"]({bbox});
          node["name"][!"website"][!"contact:website"]["tourism"~"hotel|guest_house"]({bbox});
        );
        out body 60;
        """
        elements = []
        for ep in OVERPASS_ENDPOINTS:
            try:
                res = requests.post(
                    ep,
                    data={"data": query},
                    headers={"User-Agent": "AIStudio247Hunter/1.0"},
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

            raw_cat = tags.get("amenity") or tags.get("shop") or tags.get("tourism") or "business"
            found.append({
                "id": lead_id,
                "source": "Bản đồ VN (Chưa có Web)",
                "name": name,
                "category": CATEGORY_LABELS.get(raw_cat, "Cửa hàng / Dịch vụ"),
                "city": city,
                "email": email,
                "phone": phone,
                "link": fb,
                "detail": f"{name} ({CATEGORY_LABELS.get(raw_cat, raw_cat)}) tại {city}, hiện chưa có trang web giới thiệu hoặc menu online.",
            })

    # Ưu tiên các quán có sẵn email công khai để AI tự gửi thư ngay
    found.sort(key=lambda x: 0 if x["email"] else 1)
    return found


def hunt_freelance_rss(seen_ids: set):
    feeds = [
        ("Reddit r/forhire", "https://www.reddit.com/r/forhire/new.rss?limit=15"),
        ("Reddit r/slavelabour", "https://www.reddit.com/r/slavelabour/new.rss?limit=15"),
    ]
    keywords = ("web", "landing", "html", "script", "python", "website", "menu", "tool", "bot")
    found = []

    for src_name, url in feeds:
        try:
            res = requests.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; AIStudioRadar/1.0)"},
                timeout=15,
            )
            if not res.ok:
                continue
            root = ET.fromstring(res.text)
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            for entry in root.findall("atom:entry", ns):
                title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
                link_el = entry.find("atom:link", ns)
                link = link_el.attrib.get("href", "") if link_el is not None else ""
                eid = (entry.findtext("atom:id", default="", namespaces=ns) or link).strip()
                low = title.lower()
                if not ("[hiring]" in low or "[task]" in low):
                    continue
                if not any(k in low for k in keywords):
                    continue
                lead_id = f"rss_{abs(hash(eid)) % 10**10}"
                if lead_id in seen_ids:
                    continue
                found.append({
                    "id": lead_id,
                    "source": src_name,
                    "name": title[:95],
                    "category": "Khách đang cần thuê",
                    "city": "Online",
                    "email": "",
                    "phone": "",
                    "link": link,
                    "detail": title,
                })
        except Exception:
            continue
    return found[:2]


def generate_pitches(candidates: list) -> dict:
    gallery_url = f"{SITE_URL}/mau/" if SITE_URL else ""
    order_url = f"{SITE_URL}/" if SITE_URL else ""

    brief_list = [
        {
            "id": c["id"],
            "name": c["name"],
            "category": c["category"],
            "city": c["city"],
            "source": c["source"],
            "has_email": bool(c["email"]),
            "detail": c["detail"],
        }
        for c in candidates
    ]

    sys_prompt = (
        "Bạn là chuyên viên tìm kiếm khách hàng lịch sự, chân thành của AI Studio 24/7 "
        "(chuyên làm trang web giới thiệu/menu QR/landing page giao nhanh chỉ từ 150.000đ). "
        "Với mỗi khách hàng trong danh sách, hãy viết lời chào ngắn gọn, tự nhiên, không phô trương, "
        "không giống tin rác quảng cáo. Nếu nguồn là Reddit tiếng Anh thì viết bằng tiếng Anh ngắn gọn; "
        "còn lại viết bằng tiếng Việt gần gũi. "
        "Trả về ĐÚNG JSON dạng: "
        '{"pitches": [{"id": "...", "subject": "tiêu đề email ngắn", "email_body": "nội dung 3-4 câu", "short_dm": "tin nhắn ngắn để nhắn Facebook/Zalo/Comment"}]}'
    )
    user_prompt = (
        f"Link Kho Mẫu tham khảo: {gallery_url}\n"
        f"Link Đặt làm nhanh: {order_url}\n"
        f"Danh sách khách hàng:\n{json.dumps(brief_list, ensure_ascii=False)}"
    )

    data = ask_gemini(sys_prompt, user_prompt, expect_json=True)
    return {p["id"]: p for p in data.get("pitches", []) if "id" in p}


def send_outreach_email(to_email: str, subject: str, body_text: str):
    gallery_url = f"{SITE_URL}/mau/" if SITE_URL else ""
    order_url = f"{SITE_URL}/" if SITE_URL else ""
    paragraphs = "".join(
        f"<p style='margin:0 0 12px;'>{line.strip()}</p>"
        for line in body_text.splitlines()
        if line.strip()
    )
    html = f"""
    <div style="font-family:system-ui,sans-serif;color:#1e293b;line-height:1.65;max-width:560px;">
      {paragraphs}
      <p style="margin:16px 0;">
        <a href="{gallery_url}" target="_blank" style="display:inline-block;padding:10px 16px;background:#4f46e5;color:#fff;text-decoration:none;border-radius:8px;font-weight:600;margin-right:8px;">Xem các mẫu web đã làm</a>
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
    ready_dm = total - emailed

    cards_html = []
    for idx, item in enumerate(leads[:60]):
        is_sent = item.get("status") == "AUTO_EMAILED"
        badge = (
            '<span class="text-[11px] px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-700 font-bold">✅ AI đã tự gửi Email</span>'
            if is_sent
            else '<span class="text-[11px] px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-800 font-bold">📩 Sẵn lời chào — Bấm gửi</span>'
        )

        contact_btns = []
        if item.get("email"):
            contact_btns.append(
                f'<a href="mailto:{esc(item["email"])}" class="px-3 py-1.5 rounded-xl bg-violet-100 text-violet-800 text-xs font-bold">✉️ {esc(item["email"])}</a>'
            )
        if item.get("phone"):
            clean_tel = re.sub(r"[^\d+]", "", item["phone"])
            contact_btns.append(
                f'<a href="tel:{esc(clean_tel)}" class="px-3 py-1.5 rounded-xl bg-emerald-100 text-emerald-800 text-xs font-bold">📞 {esc(item["phone"])}</a>'
            )
        if item.get("link"):
            contact_btns.append(
                f'<a href="{esc(item["link"])}" target="_blank" class="px-3 py-1.5 rounded-xl bg-sky-100 text-sky-800 text-xs font-bold">🔗 Mở Facebook / Bài đăng</a>'
            )

        dm_text = item.get("short_dm") or item.get("email_body") or ""
        cards_html.append(f"""
        <div class="bg-white/90 border-2 border-pink-100 rounded-3xl p-4 shadow-sm flex flex-col justify-between">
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
            <button onclick="copyDm('dm-{idx}', this)" class="px-3.5 py-2 rounded-2xl bg-pink-500 hover:bg-pink-600 text-white text-xs font-bold transition">
              📋 Copy lời chào
            </button>
          </div>
        </div>
        """)

    grid_body = "\n".join(cards_html) if cards_html else (
        '<div class="col-span-full text-center py-12 text-slate-500 text-sm">Chưa có khách nào — hãy chạy workflow AI Auto Hunter để Cáo bắt đầu đi săn!</div>'
    )

    html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Bảng Săn Khách — Cáo AI Hunter 24/7</title>
  <link href="https://fonts.googleapis.com/css2?family=Quicksand:wght@500;600;700&display=swap" rel="stylesheet" />
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    body {{ font-family: 'Quicksand', system-ui, sans-serif; background: radial-gradient(circle at top left, #fff1f7 0%, #f3f0ff 50%, #ecfeff 100%); }}
  </style>
</head>
<body class="min-h-screen p-4 md:p-8 text-slate-800">
  <div class="max-w-5xl mx-auto">
    <header class="bg-white/90 border-2 border-pink-100 rounded-3xl p-4 md:p-5 flex flex-wrap items-center justify-between gap-3 shadow-sm">
      <div class="flex items-center gap-3">
        <div class="w-12 h-12 rounded-2xl bg-gradient-to-br from-orange-400 to-pink-500 flex items-center justify-center text-2xl shadow">🦊</div>
        <div>
          <h1 class="text-xl md:text-2xl font-bold text-violet-950">Bảng Săn Khách — Cáo AI Hunter</h1>
          <p class="text-xs text-slate-500">Tự động quét cửa hàng chưa có website & bài cần thuê mỗi 3 tiếng</p>
        </div>
      </div>
      <div class="flex flex-wrap gap-2">
        <a href="office.html" class="px-3.5 py-2 rounded-2xl bg-pink-100 text-pink-800 text-xs font-bold">🏠 Văn phòng AI Nhí</a>
        <a href="mau/index.html" class="px-3.5 py-2 rounded-2xl bg-sky-100 text-sky-800 text-xs font-bold">🎨 Kho mẫu</a>
        <a href="admin.html" class="px-3.5 py-2 rounded-2xl bg-slate-100 text-slate-700 text-xs font-bold">⚙️ Quản trị</a>
      </div>
    </header>

    <section class="grid grid-cols-3 gap-3 mt-4">
      <div class="bg-white/90 border-2 border-violet-100 rounded-3xl p-3.5">
        <div class="text-xs font-semibold text-violet-700">🎯 Tổng khách đã săn</div>
        <div class="text-xl font-bold text-violet-900 mt-1">{total}</div>
      </div>
      <div class="bg-white/90 border-2 border-emerald-100 rounded-3xl p-3.5">
        <div class="text-xs font-semibold text-emerald-700">✉️ AI tự gửi Email</div>
        <div class="text-xl font-bold text-emerald-600 mt-1">{emailed}</div>
      </div>
      <div class="bg-white/90 border-2 border-amber-100 rounded-3xl p-3.5">
        <div class="text-xs font-semibold text-amber-700">💬 Sẵn lời chào FB/Zalo</div>
        <div class="text-xl font-bold text-amber-600 mt-1">{ready_dm}</div>
      </div>
    </section>

    <section class="grid grid-cols-1 md:grid-cols-2 gap-4 mt-5">
      {grid_body}
    </section>
  </div>

  <script>
    function copyDm(id, btn) {{
      const txt = document.getElementById(id).innerText;
      navigator.clipboard.writeText(txt).then(() => {{
        const old = btn.innerText;
        btn.innerText = "✅ Đã copy!";
        setTimeout(() => btn.innerText = old, 1600);
      }});
    }}
  </script>
</body>
</html>"""
    (DOCS_DIR / "leads.html").write_text(html, encoding="utf-8")


def main():
    existing = load_leads()
    seen_ids = {item["id"] for item in existing if "id" in item}

    push_log("Agent Hunter", "Cáo đang quét bản đồ cửa hàng Việt chưa có web & bảng tin cần thuê...")

    vn_leads = hunt_vn_businesses(seen_ids)
    rss_leads = hunt_freelance_rss(seen_ids)
    candidates = (vn_leads[:MAX_NEW_LEADS_PER_RUN - len(rss_leads)] + rss_leads)[:MAX_NEW_LEADS_PER_RUN]

    if not candidates:
        rebuild_leads_page(existing)
        push_log("Agent Hunter", "Chưa phát hiện thêm khách mới trong lượt quét này, sẽ tự quét lại sau 3 tiếng.")
        return

    pitches = generate_pitches(candidates)
    sent_count = 0
    new_items = []
    timestamp = now_vn()

    for c in candidates:
        pitch = pitches.get(c["id"], {})
        subject = pitch.get("subject") or f"Gợi ý mẫu trang web giới thiệu cho {c['name']}"
        email_body = pitch.get("email_body") or f"Chào {c['name']}, bên mình chuyên làm trang web giới thiệu & menu QR giao nhanh từ 150k, gửi bạn tham khảo kho mẫu nhé!"
        short_dm = pitch.get("short_dm") or email_body

        status = "READY_DM"
        if c["email"] and GMAIL_USER and GMAIL_APP_PASSWORD and sent_count < MAX_EMAILS_PER_RUN:
            try:
                send_outreach_email(c["email"], subject, email_body)
                status = "AUTO_EMAILED"
                sent_count += 1
            except Exception as e:
                print(f"Không gửi được mail tới {c['email']}: {e}")

        new_items.append({
            **c,
            "subject": subject,
            "email_body": email_body,
            "short_dm": short_dm,
            "status": status,
            "time": timestamp,
        })

    all_leads = new_items + existing
    save_leads(all_leads)
    rebuild_leads_page(all_leads)

    leads_url = f"{SITE_URL}/leads.html" if SITE_URL else ""
    summary = f"Săn được {len(new_items)} khách tiềm năng mới (tự gửi {sent_count} email chào hàng kèm link Kho Mẫu). Xem tại {leads_url}"
    push_log("Agent Hunter", summary, "HUNTER", "SUCCESS")

    lines = [f"🦊 **CÁO AI VỪA SĂN ĐƯỢC {len(new_items)} KHÁCH MỚI** (Tự gửi {sent_count} email)"]
    for it in new_items[:5]:
        tag = "✅ Đã gửi Email" if it["status"] == "AUTO_EMAILED" else "📩 Chờ nhắn"
        contact = it["email"] or it["phone"] or it["link"]
        lines.append(f"• **{it['name']}** ({it['city']}) — {tag} | {contact}")
    if leads_url:
        lines.append(f"📋 Bảng săn khách & copy lời chào: {leads_url}")
    notify_discord("\n".join(lines))


if __name__ == "__main__":
    main()
