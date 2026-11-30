import os
import re
import sys
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from agents.gemini_client import ask_gemini

APPS_SCRIPT_URL = os.environ.get("APPS_SCRIPT_URL", "").strip()
BRIDGE_SECRET = os.environ.get("BRIDGE_SECRET", "").strip()
SITE_URL = os.environ.get("SITE_URL", "").strip().rstrip("/")
MAKE_WEBHOOK_URL = os.environ.get("MAKE_WEBHOOK_URL", "").strip()
DISCORD_WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "").strip()
DEVTO_API_KEY = os.environ.get("DEVTO_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

DOCS_DIR = ROOT_DIR / "docs"
MAU_DIR = DOCS_DIR / "mau"
MAU_DIR.mkdir(parents=True, exist_ok=True)
CATALOG_FILE = MAU_DIR / "catalog.json"

NICHES = [
    ("tra-sua-nha-may", "Menu QR Quán Trà Sữa", "Thiết kế trang menu online tông màu kem pastel cho quán trà sữa Tiệm Nhà Mây, có phân loại Trà sữa / Trà trái cây / Topping, giá rõ ràng và nút đặt hàng nhanh."),
    ("cyber-game-esports", "Landing Page Tiệm Net / Cyber Game", "Trang giới thiệu phòng máy Cyber Game hiện đại tông tối neon xanh tím, bảng giá giờ chơi theo khu vực VIP/SVIP, cấu hình PC và nút đặt máy trước."),
    ("tiem-nail-mi-xinh", "Trang Giới Thiệu Tiệm Nail & Mi", "Trang web thanh lịch tông hồng nude cho tiệm Nail & Nối Mi, có bảng giá dịch vụ, thư viện mẫu nail hot trend và nút đặt lịch giữ chỗ."),
    ("ca-phe-acoustic", "Web Menu Quán Cà Phê Acoustic", "Trang web ấm cúng tông nâu gỗ cho quán cà phê Acoustic, có lịch diễn nhạc cuối tuần, thực đơn nước uống và bản đồ hướng dẫn tới quán."),
    ("thiep-cuoi-online", "Thiệp Mời Cưới Online Tương Tác", "Thiệp cưới điện tử sang trọng tông trắng vàng champagne, có đồng hồ đếm ngược ngày cưới, câu chuyện tình yêu, lịch trình tiệc và form xác nhận tham dự."),
    ("spa-cham-soc-da", "Landing Page Spa Chăm Sóc Da", "Trang dịch vụ Spa trị mụn & chăm sóc da chuẩn y khoa tông xanh ngọc nhẹ, lộ trình điều trị rõ ràng, đánh giá khách hàng và nút nhận ưu đãi trải nghiệm."),
    ("quan-nuong-bbq", "Menu Online Quán Nướng & Lẩu", "Trang giới thiệu quán nướng BBQ & Lẩu vỉa hè hiện đại tông cam đỏ kích thích vị giác, combo theo nhóm 2-4-6 người và nút đặt bàn nhanh."),
    ("barber-shop-nam", "Web Đặt Lịch Tiệm Cắt Tóc Barber", "Trang web phong cách tối giản mạnh mẽ tông đen vàng đồng cho tiệm Barber nam, bảng giá cắt uốn nhuộm và danh sách thợ chính."),
    ("shop-hoa-tuoi", "Trang Bán Hoa Tươi Giao Nhanh", "Trang bán hoa tươi theo dịp sinh nhật, khai trương, tốt nghiệp với bộ lọc mức giá 300k-1tr và nút đặt giao hỏa tốc 2 giờ."),
    ("tiem-banh-ngot", "Menu Tiệm Bánh Kem & Bánh Ngọt", "Trang giới thiệu tiệm bánh sinh nhật thiết kế theo yêu cầu, bảng size bánh, hương vị cốt bánh và hướng dẫn đặt trước."),
    ("gia-su-online", "Landing Page Lớp Học / Gia Sư", "Trang tuyển sinh lớp luyện thi và gia sư 1 kèm 1 chuyên nghiệp, lộ trình học rõ ràng, bảng thành tích học viên và form đăng ký học thử."),
    ("shop-phu-kien-dien-thoai", "Trang Giới Thiệu Shop Phụ Kiện", "Trang bán ốp lưng, cáp sạc, tai nghe giá sinh viên giao diện trẻ trung, khu vực flash sale và chính sách bảo hành 1 đổi 1."),
    ("homestay-da-lat", "Trang Đặt Phòng Homestay / Villa", "Trang giới thiệu homestay view rừng thông Đà Lạt tông xanh rêu ấm áp, danh sách loại phòng, bảng giá ngày thường/cuối tuần và nút giữ phòng."),
    ("phong-gym-fitness", "Landing Page Phòng Gym & PT", "Trang giới thiệu phòng tập Gym năng động tông đen vàng, các gói hội viên theo tháng, hồ sơ huấn luyện viên và form nhận 3 ngày tập thử."),
    ("nha-khoa-tham-my", "Trang Giới Thiệu Phòng Khám Nha Khoa", "Trang dịch vụ nha khoa sạch sẽ tin cậy tông xanh dương trắng, bảng giá niềng răng/cạo vôi rõ ràng và nút đặt lịch khám ưu tiên."),
    ("sua-chua-laptop-dt", "Web Bảng Giá Sửa Điện Thoại / Laptop", "Trang dịch vụ ép kính, thay pin, vệ sinh laptop lấy liền, bảng giá minh bạch từng dòng máy và cam kết bảo hành."),
    ("pet-shop-grooming", "Trang Dịch Vụ Tắm Spa Thú Cưng", "Trang web dễ thương tông cam pastel cho Pet Shop & Grooming chó mèo, bảng giá tắm cắt tỉa theo cân nặng và khách sạn thú cưng."),
    ("tiem-an-vat-online", "Menu Đặt Đồ Ăn Vặt Giao Đêm", "Trang menu bánh tráng, chân gà sả tắc, trà tắc cho tiệm ăn vặt online, giỏ hàng tính tổng tiền nhanh và ưu đãi freeship."),
    ("studio-ky-yeu", "Landing Page Chụp Ảnh Kỷ Yếu / Concept", "Trang giới thiệu studio chụp ảnh kỷ yếu và chân dung cho học sinh sinh viên, các gói combo lớp, lịch trống và nút đặt lịch."),
    ("portfolio-ca-nhan", "Trang CV / Portfolio Cá Nhân Chuyên Nghiệp", "Trang hồ sơ cá nhân hiện đại cho sinh viên/freelancer, giới thiệu kỹ năng, dự án đã làm, chứng chỉ và nút tải CV / liên hệ."),
]


def strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    m = re.match(r"^```[a-zA-Z0-9_-]*\s*\n(.*?)\n```$", cleaned, flags=re.DOTALL)
    return m.group(1).strip() if m else cleaned


def esc(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def push_log(agent: str, message: str, level: str = "INFO"):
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
                "orderId": "MARKETING",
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


def load_catalog():
    if CATALOG_FILE.exists():
        try:
            return json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def pick_next_niche(catalog):
    used = {item.get("slug") for item in catalog}
    for slug, title, prompt in NICHES:
        if slug not in used:
            return slug, title, prompt
    idx = len(catalog) % len(NICHES)
    slug, title, prompt = NICHES[idx]
    stamp = datetime.now(timezone(timedelta(hours=7))).strftime("%m%d%H")
    return f"{slug}-{stamp}", f"{title} (Bản mới)", prompt


def inject_cta_and_chat(html_code: str) -> str:
    order_url = f"{SITE_URL}/?chat=1" if SITE_URL else "../index.html?chat=1"
    bar = f"""
    <div style="position:fixed;bottom:16px;right:16px;z-index:99999;font-family:system-ui,sans-serif;">
      <a href="{order_url}" target="_blank"
         style="display:inline-flex;align-items:center;gap:6px;background:linear-gradient(135deg,#4f46e5,#7c3aed);color:#fff;padding:12px 16px;border-radius:9999px;text-decoration:none;font-weight:700;font-size:12px;box-shadow:0 10px 25px rgba(79,70,229,0.45);">
        ⚡ Đặt làm giống mẫu này (từ 150k)
      </a>
    </div>
    <script src="../chat-widget.js" defer></script>
    """
    if re.search(r"</body>", html_code, flags=re.IGNORECASE):
        return re.sub(r"</body>", bar + "\n</body>", html_code, count=1, flags=re.IGNORECASE)
    return html_code + bar


def rebuild_seo_files(catalog):
    if not SITE_URL:
        return
    urls = [f"{SITE_URL}/", f"{SITE_URL}/mau/", f"{SITE_URL}/mau/posts.html"]
    for item in catalog:
        if item.get("slug"):
            urls.append(f"{SITE_URL}/mau/{item['slug']}.html")
    xml_items = "\n".join(f"  <url><loc>{u}</loc></url>" for u in urls)
    sitemap = f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{xml_items}\n</urlset>\n'
    (DOCS_DIR / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    (DOCS_DIR / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")


def rebuild_gallery(catalog):
    cards = []
    for item in reversed(catalog):
        cards.append(f"""
        <div class="bg-slate-900 border border-slate-800 rounded-2xl p-5 flex flex-col justify-between hover:border-indigo-500 transition">
          <div>
            <span class="text-[11px] px-2.5 py-1 rounded-full bg-indigo-950 text-indigo-300 border border-indigo-800">{esc(item.get('date'))}</span>
            <h3 class="text-lg font-bold text-white mt-3">{esc(item.get('title'))}</h3>
            <p class="text-xs text-slate-400 mt-2 leading-relaxed">{esc(item.get('summary'))}</p>
          </div>
          <div class="mt-5 flex items-center gap-2">
            <a href="{esc(item.get('slug'))}.html" target="_blank" class="flex-1 text-center py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-white border border-slate-700">Xem mẫu trực tiếp</a>
            <a href="../index.html?chat=1" class="flex-1 text-center py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white">Đặt làm ngay</a>
          </div>
        </div>
        """)
    cards_html = "\n".join(cards) if cards else '<p class="text-slate-400 text-sm">Đang cập nhật mẫu mới...</p>'
    gallery_html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Kho Mẫu Website Đã Thực Hiện — AI Studio 24/7</title>
  <meta name="description" content="Tổng hợp mẫu website menu QR, landing page bán hàng, thiệp cưới online giao nhanh trong 10 phút từ 150k." />
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen p-5 md:p-10 pb-24">
  <div class="max-w-5xl mx-auto">
    <div class="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-6">
      <div>
        <h1 class="text-2xl md:text-3xl font-bold text-indigo-400">Kho Mẫu Sản Phẩm — AI Studio 24/7</h1>
        <p class="text-sm text-slate-400 mt-1">Xem thử chất lượng thật trước khi cọc • Thiết kế theo yêu cầu riêng từ 150.000đ</p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <a href="posts.html" class="px-4 py-2.5 rounded-xl bg-amber-600 hover:bg-amber-500 font-semibold text-sm text-white">📢 Bài đăng diễn đàn</a>
        <a href="../office.html" class="px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 font-semibold text-sm text-white">🏠 Văn phòng AI</a>
        <a href="../index.html?chat=1" class="px-5 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 font-semibold text-sm text-white shadow-lg">+ Đặt thiết kế riêng</a>
      </div>
    </div>
    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5 mt-8">{cards_html}</div>
  </div>
  <script src="../chat-widget.js" defer></script>
</body>
</html>"""
    (MAU_DIR / "index.html").write_text(gallery_html, encoding="utf-8")


def rebuild_posts_page(catalog):
    blocks = []
    for idx, item in enumerate(reversed(catalog[-30:])):
        demo_link = item.get("demo_link") or (f"{SITE_URL}/mau/{item.get('slug')}.html" if SITE_URL else f"{item.get('slug')}.html")
        fb_cap = item.get("fb_caption") or f"Mẫu {item.get('title')} giao nhanh từ 150k: {demo_link}"
        forum_tech = item.get("forum_tech") or fb_cap
        forum_biz = item.get("forum_biz") or fb_cap
        threads_post = item.get("threads_post") or f"{item.get('title')} từ 150k 👉 {demo_link}"
        tiktok = item.get("tiktok_script") or ""

        blocks.append(f"""
        <article class="bg-white/95 border-2 border-indigo-100 rounded-3xl p-5 shadow-sm">
          <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div><span class="text-[11px] font-bold text-indigo-600">📅 {esc(item.get('date'))}</span><h2 class="text-lg font-bold text-slate-900">{esc(item.get('title'))}</h2></div>
            <a href="{esc(demo_link)}" target="_blank" class="px-3.5 py-2 rounded-2xl bg-indigo-600 text-white text-xs font-bold">🔗 Mở Demo</a>
          </div>
          <div class="grid grid-cols-1 md:grid-cols-2 gap-3 mt-4">
            <div class="bg-sky-50 border border-sky-100 rounded-2xl p-3.5 flex flex-col justify-between">
              <div><div class="text-xs font-bold text-sky-800 mb-1.5">💻 Diễn đàn công nghệ (VOZ, Tinhte, J2Team)</div><p id="p-tech-{idx}" class="text-xs text-slate-700 whitespace-pre-wrap">{esc(forum_tech)}</p></div>
              <button onclick="copyBox('p-tech-{idx}', this)" class="mt-3 self-end px-3 py-1.5 rounded-xl bg-sky-600 text-white text-xs font-bold">📋 Copy</button>
            </div>
            <div class="bg-amber-50 border border-amber-100 rounded-2xl p-3.5 flex flex-col justify-between">
              <div><div class="text-xs font-bold text-amber-800 mb-1.5">🏪 Nhóm Chủ quán / Kinh doanh FB</div><p id="p-biz-{idx}" class="text-xs text-slate-700 whitespace-pre-wrap">{esc(forum_biz)}</p></div>
              <button onclick="copyBox('p-biz-{idx}', this)" class="mt-3 self-end px-3 py-1.5 rounded-xl bg-amber-600 text-white text-xs font-bold">📋 Copy</button>
            </div>
            <div class="bg-indigo-50 border border-indigo-100 rounded-2xl p-3.5 flex flex-col justify-between">
              <div><div class="text-xs font-bold text-indigo-800 mb-1.5">📘 Đăng Fanpage Facebook</div><p id="p-fb-{idx}" class="text-xs text-slate-700 whitespace-pre-wrap">{esc(fb_cap)}</p></div>
              <button onclick="copyBox('p-fb-{idx}', this)" class="mt-3 self-end px-3 py-1.5 rounded-xl bg-indigo-600 text-white text-xs font-bold">📋 Copy</button>
            </div>
            <div class="bg-pink-50 border border-pink-100 rounded-2xl p-3.5 flex flex-col justify-between">
              <div><div class="text-xs font-bold text-pink-800 mb-1.5">🧵 Bài ngắn Threads / X</div><p id="p-th-{idx}" class="text-xs text-slate-700 whitespace-pre-wrap">{esc(threads_post)}</p></div>
              <button onclick="copyBox('p-th-{idx}', this)" class="mt-3 self-end px-3 py-1.5 rounded-xl bg-pink-600 text-white text-xs font-bold">📋 Copy</button>
            </div>
          </div>
          {f'<div class="mt-3 bg-slate-50 border border-slate-200 rounded-2xl p-3.5"><div class="flex items-center justify-between"><span class="text-xs font-bold text-slate-700">🎬 Kịch bản TikTok 25s</span><button onclick="copyBox(\'p-tt-{idx}\', this)" class="px-2.5 py-1 rounded-lg bg-slate-800 text-white text-[11px] font-bold">📋 Copy</button></div><p id="p-tt-{idx}" class="text-xs text-slate-600 whitespace-pre-wrap mt-1.5">{esc(tiktok)}</p></div>' if tiktok else ''}
        </article>
        """)
    body_html = "\n".join(blocks) if blocks else '<p class="text-center text-slate-500 py-10 text-sm">Chưa có bài đăng nào!</p>'
    html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" /><meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Kho Bài Đăng Đa Diễn Đàn — AI Studio 24/7</title>
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="min-h-screen p-4 md:p-8 bg-slate-50 text-slate-800">
  <div class="max-w-5xl mx-auto">
    <header class="bg-white border-2 border-indigo-100 rounded-3xl p-4 flex flex-wrap items-center justify-between gap-3">
      <div><h1 class="text-xl font-bold text-indigo-950">📢 Kho Bài Đăng Đa Diễn Đàn (Copy 1 Chạm)</h1><p class="text-xs text-slate-500">5 phiên bản khác nhau cho từng mẫu web</p></div>
      <div class="flex flex-wrap gap-2">
        <a href="index.html" class="px-3.5 py-2 rounded-2xl bg-sky-100 text-sky-800 text-xs font-bold">🎨 Kho mẫu</a>
        <a href="../leads.html" class="px-3.5 py-2 rounded-2xl bg-amber-100 text-amber-800 text-xs font-bold">🦊 Bảng săn khách</a>
        <a href="../office.html" class="px-3.5 py-2 rounded-2xl bg-pink-100 text-pink-800 text-xs font-bold">🏠 Văn phòng AI</a>
      </div>
    </header>
    <section class="space-y-5 mt-5">{body_html}</section>
  </div>
  <script>
    function copyBox(id, btn) {{
      navigator.clipboard.writeText(document.getElementById(id).innerText).then(() => {{
        const old = btn.innerText; btn.innerText = "✅ Đã copy!"; setTimeout(() => btn.innerText = old, 1500);
      }});
    }}
  </script>
</body>
</html>"""
    (MAU_DIR / "posts.html").write_text(html, encoding="utf-8")


def publish_external_channels(title: str, demo_link: str, copy_pack: dict) -> list:
    notes = []
    if MAKE_WEBHOOK_URL:
        try:
            r = requests.post(MAKE_WEBHOOK_URL, json={"title": title, "caption": copy_pack.get("fb_caption", ""), "link": demo_link}, timeout=25)
            notes.append("Webhook OK" if r.ok else f"Webhook {r.status_code}")
        except Exception as e:
            notes.append(f"Webhook lỗi")

    if DEVTO_API_KEY:
        try:
            md = f"{copy_pack.get('forum_tech', '')}\n\n- **Xem bản demo trực tiếp:** {demo_link}\n- **Tư vấn & đặt thiết kế theo yêu cầu (từ 150k):** {SITE_URL}/?chat=1"
            r = requests.post(
                "https://dev.to/api/articles",
                headers={"api-key": DEVTO_API_KEY, "Content-Type": "application/json"},
                json={"article": {"title": f"Showcase: {title} (HTML + Tailwind CSS)", "published": True, "body_markdown": md, "tags": ["webdev", "tailwindcss", "html", "vietnam"]}},
                timeout=25,
            )
            notes.append("Dev.to OK" if r.ok else f"Dev.to {r.status_code}")
        except Exception:
            notes.append("Dev.to lỗi")

    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        try:
            tg_text = f"🚀 *{title}*\n\n{copy_pack.get('fb_caption', '')}\n\n🔗 Demo: {demo_link}\n💬 Chat AI đặt làm: {SITE_URL}/?chat=1"
            r = requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                json={"chat_id": TELEGRAM_CHAT_ID, "text": tg_text[:4000], "parse_mode": "Markdown"},
                timeout=20,
            )
            notes.append("Telegram OK" if r.ok else f"Telegram {r.status_code}")
        except Exception:
            notes.append("Telegram lỗi")
    return notes


def main():
    catalog = load_catalog()
    slug, title, brief = pick_next_niche(catalog)
    push_log("Agent Marketer", f"Đang tự code mẫu web mới kèm Khung Chat AI & 5 bài diễn đàn: {title}...")

    html = ask_gemini(
        "Bạn là Senior UI/UX Frontend Developer. Viết 1 file HTML5 hoàn chỉnh duy nhất (Tailwind CSS CDN), "
        "thiết kế đẹp, sang trọng, sắc nét trên điện thoại và máy tính, nội dung tiếng Việt tự nhiên. Chỉ trả về mã HTML thuần.",
        brief,
    )
    html = inject_cta_and_chat(strip_code_fences(html))
    (MAU_DIR / f"{slug}.html").write_text(html, encoding="utf-8")

    demo_link = f"{SITE_URL}/mau/{slug}.html" if SITE_URL else ""
    chat_link = f"{SITE_URL}/?chat=1" if SITE_URL else ""
    today_str = datetime.now(timezone(timedelta(hours=7))).strftime("%d/%m/%Y")

    copy_pack = ask_gemini(
        "Bạn là chuyên gia nội dung Việt Nam. Trả về ĐÚNG JSON gồm 6 khóa khác hẳn văn phong nhau: "
        "summary (1 câu), fb_caption (bài Fanpage kèm link demo & chat tư vấn AI 24/7), "
        "forum_tech (bài chia sẻ giao diện cho VOZ/Tinhte/Dev.to xin góp ý kèm link demo), "
        "forum_biz (bài nhóm chủ quán/kinh doanh nhỏ đánh vào tiết kiệm chi phí in menu/chốt đơn nhanh), "
        "threads_post (dưới 300 ký tự kèm link demo), tiktok_script (kịch bản quay màn hình 25s).",
        f"Tên mẫu: {title}\nLink demo: {demo_link}\nLink chat AI chốt đơn: {chat_link}",
        expect_json=True,
    )

    catalog.append({
        "slug": slug,
        "title": title,
        "date": today_str,
        "demo_link": demo_link,
        "summary": copy_pack.get("summary", brief[:110]),
        "fb_caption": copy_pack.get("fb_caption", ""),
        "forum_tech": copy_pack.get("forum_tech", ""),
        "forum_biz": copy_pack.get("forum_biz", ""),
        "threads_post": copy_pack.get("threads_post", ""),
        "tiktok_script": copy_pack.get("tiktok_script", ""),
    })
    CATALOG_FILE.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    rebuild_gallery(catalog)
    rebuild_posts_page(catalog)
    rebuild_seo_files(catalog)

    ext_notes = publish_external_channels(title, demo_link, copy_pack)
    ext_str = ", ".join(ext_notes) if ext_notes else "Đã lưu Kho Mẫu + Sitemap SEO + Trang Copy 5 bài"
    push_log("Agent Marketer", f"Hoàn tất mẫu '{title}' ({demo_link}). Kênh ngoài: {ext_str}", "SUCCESS")

    notify_discord(
        f"🚀 **MẪU MỚI + CHAT AI: {title}**\n"
        f"🔗 Demo: {demo_link}\n"
        f"📢 Trang Copy 5 bài diễn đàn: {SITE_URL}/mau/posts.html\n"
        f"📡 Kênh tự đăng: {ext_str}"
    )


if __name__ == "__main__":
    main()
