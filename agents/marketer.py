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
FB_PAGE_ID = os.environ.get("FB_PAGE_ID", "").strip()
FB_PAGE_TOKEN = os.environ.get("FB_PAGE_TOKEN", "").strip()
THREADS_USER_ID = os.environ.get("THREADS_USER_ID", "").strip()
THREADS_ACCESS_TOKEN = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
DISCORD_WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "").strip()

MAU_DIR = ROOT_DIR / "docs" / "mau"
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
]


def strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    m = re.match(r"^```[a-zA-Z0-9_-]*\s*\n(.*?)\n```$", cleaned, flags=re.DOTALL)
    return m.group(1).strip() if m else cleaned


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
    return f"{slug}-{stamp}", f"{title} (Mẫu mới)", prompt


def inject_cta_bar(html_code: str) -> str:
    order_url = f"{SITE_URL}/" if SITE_URL else "../index.html"
    bar = f"""
    <div style="position:fixed;bottom:16px;right:16px;z-index:99999;font-family:system-ui,sans-serif;">
      <a href="{order_url}" target="_blank"
         style="display:inline-flex;align-items:center;gap:8px;background:linear-gradient(135deg,#4f46e5,#7c3aed);color:#fff;padding:12px 18px;border-radius:9999px;text-decoration:none;font-weight:700;font-size:13px;box-shadow:0 10px 25px rgba(79,70,229,0.45);">
        ⚡ Đặt làm web giống mẫu này (từ 150k)
      </a>
    </div>
    """
    if re.search(r"</body>", html_code, flags=re.IGNORECASE):
        return re.sub(r"</body>", bar + "\n</body>", html_code, count=1, flags=re.IGNORECASE)
    return html_code + bar


def rebuild_gallery(catalog):
    cards = []
    for item in reversed(catalog):
        cards.append(f"""
        <div class="bg-slate-900 border border-slate-800 rounded-2xl p-5 flex flex-col justify-between hover:border-indigo-500 transition">
          <div>
            <span class="text-[11px] px-2.5 py-1 rounded-full bg-indigo-950 text-indigo-300 border border-indigo-800">{item['date']}</span>
            <h3 class="text-lg font-bold text-white mt-3">{item['title']}</h3>
            <p class="text-xs text-slate-400 mt-2 leading-relaxed">{item['summary']}</p>
          </div>
          <div class="mt-5 flex items-center gap-2">
            <a href="{item['slug']}.html" target="_blank"
               class="flex-1 text-center py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-white border border-slate-700">
              Xem mẫu trực tiếp
            </a>
            <a href="../index.html"
               class="flex-1 text-center py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white">
              Đặt làm ngay
            </a>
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
<body class="bg-slate-950 text-slate-100 min-h-screen p-5 md:p-10">
  <div class="max-w-5xl mx-auto">
    <div class="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-6">
      <div>
        <h1 class="text-2xl md:text-3xl font-bold text-indigo-400">Kho Mẫu Sản Phẩm — AI Studio 24/7</h1>
        <p class="text-sm text-slate-400 mt-1">Xem thử chất lượng thật trước khi cọc • Thiết kế theo yêu cầu riêng từ 150.000đ</p>
      </div>
      <div class="flex items-center gap-2">
        <a href="../office.html" class="px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 font-semibold text-sm text-white">
          🏠 Văn phòng AI
        </a>
        <a href="../index.html" class="px-5 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 font-semibold text-sm text-white shadow-lg">
          + Đặt thiết kế riêng ngay
        </a>
      </div>
    </div>
    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5 mt-8">
      {cards_html}
    </div>
  </div>
</body>
</html>"""
    (MAU_DIR / "index.html").write_text(gallery_html, encoding="utf-8")


def post_to_facebook_page(caption: str, link: str):
    if not FB_PAGE_ID or not FB_PAGE_TOKEN:
        return False, "Chưa cấu hình FB_PAGE_ID / FB_PAGE_TOKEN"
    url = f"https://graph.facebook.com/v20.0/{FB_PAGE_ID}/feed"
    res = requests.post(
        url,
        data={"message": caption, "link": link, "access_token": FB_PAGE_TOKEN},
        timeout=30,
    )
    if res.ok:
        post_id = res.json().get("id", "")
        return True, f"Đã đăng Fanpage (ID: {post_id})"
    return False, f"Lỗi Meta API ({res.status_code}): {res.text[:160]}"


def post_to_threads(caption: str, link: str):
    if not THREADS_USER_ID or not THREADS_ACCESS_TOKEN:
        return False, "Chưa cấu hình THREADS_USER_ID / THREADS_ACCESS_TOKEN"
    text = f"{caption[:420]}\n\nXem mẫu trực tiếp: {link}"
    create_res = requests.post(
        f"https://graph.threads.net/v1.0/{THREADS_USER_ID}/threads",
        data={"media_type": "TEXT", "text": text, "access_token": THREADS_ACCESS_TOKEN},
        timeout=30,
    )
    if not create_res.ok:
        return False, f"Lỗi tạo Threads ({create_res.status_code}): {create_res.text[:160]}"
    creation_id = create_res.json().get("id")
    pub_res = requests.post(
        f"https://graph.threads.net/v1.0/{THREADS_USER_ID}/threads_publish",
        data={"creation_id": creation_id, "access_token": THREADS_ACCESS_TOKEN},
        timeout=30,
    )
    if pub_res.ok:
        return True, f"Đã đăng Threads (ID: {pub_res.json().get('id', '')})"
    return False, f"Lỗi publish Threads ({pub_res.status_code}): {pub_res.text[:160]}"


def main():
    catalog = load_catalog()
    slug, title, brief = pick_next_niche(catalog)
    push_log("Agent Marketer", f"Đang tự code trang web mẫu mới: {title}...")

    html = ask_gemini(
        "Bạn là Senior UI/UX Frontend Developer. Hãy viết 1 file HTML5 hoàn chỉnh duy nhất (dùng Tailwind CSS CDN), "
        "thiết kế thật đẹp, sang trọng, sắc nét trên cả điện thoại và máy tính, nội dung tiếng Việt tự nhiên, chân thực. "
        "Chỉ trả về mã HTML thuần, không giải thích.",
        brief,
    )
    html = inject_cta_bar(strip_code_fences(html))
    (MAU_DIR / f"{slug}.html").write_text(html, encoding="utf-8")

    demo_link = f"{SITE_URL}/mau/{slug}.html" if SITE_URL else ""
    order_link = f"{SITE_URL}/" if SITE_URL else ""
    today_str = datetime.now(timezone(timedelta(hours=7))).strftime("%d/%m/%Y")

    copy_pack = ask_gemini(
        "Bạn là chuyên gia Marketing Việt Nam. Trả về ĐÚNG JSON gồm 4 khóa tiếng Việt: "
        "summary (mô tả ngắn 1 câu về trang web mẫu), "
        "fb_caption (bài đăng Fanpage tự nhiên, không phô trương, nêu lợi ích và kêu gọi bấm xem demo/đặt làm từ 150k), "
        "forum_post (bài ngắn gọn lịch sự để đăng hội nhóm/diễn đàn/Threads tìm khách), "
        "tiktok_script (kịch bản quay màn hình 25 giây gồm Hook 3s đầu + Lời đọc + CTA).",
        f"Tên mẫu web: {title}\nLink xem demo: {demo_link}\nLink đặt hàng: {order_link}",
        expect_json=True,
    )

    catalog.append({
        "slug": slug,
        "title": title,
        "date": today_str,
        "summary": copy_pack.get("summary", brief[:110]),
    })
    CATALOG_FILE.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    rebuild_gallery(catalog)

    fb_ok, fb_msg = post_to_facebook_page(copy_pack.get("fb_caption", ""), demo_link)
    th_ok, th_msg = post_to_threads(copy_pack.get("forum_post", ""), demo_link)

    status_note = f"Hoàn tất mẫu '{title}' ({demo_link}). FB: {fb_msg} | Threads: {th_msg}"
    push_log("Agent Marketer", status_note, "SUCCESS" if (fb_ok or th_ok) else "INFO")

    discord_msg = (
        f"🚀 **MẪU WEB MỚI: {title}**\n"
        f"🔗 Demo: {demo_link}\n"
        f"📘 Facebook: {fb_msg}\n"
        f"🧵 Threads: {th_msg}\n\n"
        f"📋 **BÀI ĐĂNG NHÓM / DIỄN ĐÀN (Copy dán ngay):**\n{copy_pack.get('forum_post', '')}\n\n"
        f"🎬 **KỊCH BẢN TIKTOK 25s:**\n{copy_pack.get('tiktok_script', '')}"
    )
    notify_discord(discord_msg)


if __name__ == "__main__":
    main()
    
