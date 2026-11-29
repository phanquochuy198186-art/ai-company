import os
import re
import sys
import json
import zipfile
import smtplib
import unicodedata
from pathlib import Path
from urllib.parse import quote
from email.header import Header
from email.utils import formataddr
from email.mime.base import MIMEBase
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email import encoders

import requests
from docx import Document
from docx.shared import Pt

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from agents.gemini_client import ask_gemini

APPS_SCRIPT_URL = os.environ["APPS_SCRIPT_URL"].strip()
BRIDGE_SECRET = os.environ["BRIDGE_SECRET"].strip()
GMAIL_USER = os.environ["GMAIL_USER"].strip()
GMAIL_APP_PASSWORD = re.sub(r"\s+", "", os.environ["GMAIL_APP_PASSWORD"])
BANK_ID_RAW = os.environ.get("BANK_ID", "").strip()
BANK_ACC = re.sub(r"\s+", "", os.environ.get("BANK_ACC", ""))
BANK_NAME_RAW = os.environ.get("BANK_NAME", "").strip()
SITE_URL = os.environ.get("SITE_URL", "").strip().rstrip("/")
DISCORD_WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "").strip()

PREVIEW_DIR = ROOT_DIR / "docs" / "previews"
DELIVERABLE_DIR = ROOT_DIR / "deliverables"
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
DELIVERABLE_DIR.mkdir(parents=True, exist_ok=True)

BANK_MAP = {
    "vietinbank": "ICB", "vietin": "ICB", "icb": "ICB",
    "vietcombank": "VCB", "vcb": "VCB",
    "techcombank": "TCB", "tcb": "TCB",
    "mbbank": "MB", "mb": "MB",
    "bidv": "BIDV", "agribank": "VBA", "acb": "ACB",
    "vpbank": "VPB", "tpbank": "TPB", "sacombank": "STB",
    "vib": "VIB", "hdbank": "HDB", "shb": "SHB",
    "ocb": "OCB", "msb": "MSB", "seabank": "SEAB", "eximbank": "EIB",
}

SERVICE_CONFIG = {
    "web": {"label": "Thiết kế Web / Landing Page", "min": 150000, "max": 300000, "default": 200000},
    "script": {"label": "Gói Kịch bản TikTok / Bài bán hàng", "min": 100000, "max": 200000, "default": 150000},
    "doc": {"label": "Viết Tài liệu / Báo cáo / Slide", "min": 80000, "max": 150000, "default": 100000},
    "tool": {"label": "Viết Tool Python / Apps Script", "min": 150000, "max": 300000, "default": 200000},
}


def normalize_bank_id(raw: str) -> str:
    cleaned = re.sub(r"\s+", "", raw or "")
    return BANK_MAP.get(cleaned.lower(), cleaned.upper())


def remove_accents(text: str) -> str:
    text = (text or "").replace("Đ", "D").replace("đ", "d")
    nfkd = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", plain).strip().upper()


BANK_ID = normalize_bank_id(BANK_ID_RAW)
BANK_NAME = remove_accents(BANK_NAME_RAW)


def fmt_vnd(amount: int) -> str:
    return f"{int(amount):,} VNĐ"


def make_qr_url(amount: int, order_id: str) -> str:
    return (
        f"https://img.vietqr.io/image/{BANK_ID}-{BANK_ACC}-compact2.png"
        f"?amount={int(amount)}&addInfo={quote(str(order_id))}&accountName={quote(BANK_NAME)}"
    )


def strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    m = re.match(r"^```[a-zA-Z0-9_-]*\s*\n(.*?)\n```$", cleaned, flags=re.DOTALL)
    return m.group(1).strip() if m else cleaned


def notify_discord(message: str):
    if not DISCORD_WEBHOOK:
        return
    try:
        requests.post(DISCORD_WEBHOOK, json={"content": message[:1900]}, timeout=15)
    except Exception:
        pass


def push_log(agent: str, message: str, order_id: str = "-", level: str = "INFO"):
    print(f"[{level}] {agent} ({order_id}): {message}")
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


def update_order(
    order_id: str,
    status: str,
    log_agent: str,
    log_message: str,
    log_level: str = "INFO",
    total_price=None,
    deposit=None,
    preview_link=None,
):
    payload = {
        "action": "update_order",
        "secret": BRIDGE_SECRET,
        "orderId": order_id,
        "status": status,
        "logAgent": log_agent,
        "logMessage": log_message,
        "logLevel": log_level,
        "triggerAI": False,
    }
    if total_price is not None:
        payload["totalPrice"] = int(total_price)
    if deposit is not None:
        payload["deposit"] = int(deposit)
    if preview_link is not None:
        payload["previewLink"] = preview_link

    res = requests.post(APPS_SCRIPT_URL, json=payload, timeout=30)
    res.raise_for_status()
    return res.json()


def fetch_tasks():
    active_statuses = {"NEW", "PAID_DEPOSIT", "PAID_FULL"}
    for mode in ("tasks", "dashboard"):
        try:
            res = requests.get(
                APPS_SCRIPT_URL,
                params={"mode": mode, "secret": BRIDGE_SECRET},
                timeout=30,
            )
            if not res.ok:
                continue
            data = res.json()
            if not data.get("ok"):
                continue
            items = data.get("tasks") if "tasks" in data else data.get("orders", [])
            return [o for o in items if o.get("status") in active_statuses]
        except Exception:
            continue
    return []


def download_qr_bytes(qr_url: str):
    try:
        res = requests.get(qr_url, timeout=20)
        if res.ok and res.content and "image" in res.headers.get("Content-Type", "").lower():
            return res.content
    except Exception:
        pass
    return None


def send_email(to_email: str, subject: str, html_body: str, qr_url: str = None, attachment_path: Path = None):
    msg = MIMEMultipart("mixed")
    msg["From"] = formataddr((str(Header("AI Studio Tự Động", "utf-8")), GMAIL_USER))
    msg["To"] = to_email
    msg["Subject"] = str(Header(subject, "utf-8"))

    related = MIMEMultipart("related")
    qr_bytes = download_qr_bytes(qr_url) if qr_url else None

    if qr_url:
        qr_src = "cid:vietqr" if qr_bytes else qr_url
        html_body = html_body.replace("{{QR_SRC}}", qr_src)

    related.attach(MIMEText(html_body, "html", "utf-8"))

    if qr_bytes:
        img = MIMEImage(qr_bytes, _subtype="png")
        img.add_header("Content-ID", "<vietqr>")
        img.add_header("Content-Disposition", "inline", filename="vietqr.png")
        related.attach(img)

    msg.attach(related)

    if attachment_path and attachment_path.exists():
        part = MIMEBase("application", "octet-stream")
        part.set_payload(attachment_path.read_bytes())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f'attachment; filename="{attachment_path.name}"')
        msg.attach(part)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
        server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        server.sendmail(GMAIL_USER, [to_email], msg.as_string())


def qr_block_html(qr_url: str, order_id: str, amount: int) -> str:
    return f"""
    <div style="margin:16px 0;padding:14px;border:1px solid #e2e8f0;border-radius:12px;max-width:320px;background:#f8fafc;">
      <img src="{{{{QR_SRC}}}}" alt="Mã VietQR {order_id}" width="260" style="display:block;margin:0 auto;border:0;border-radius:8px;" />
      <p style="font-size:13px;color:#334155;margin:10px 0 0;line-height:1.6;">
        <b>Ngân hàng:</b> {BANK_ID}<br>
        <b>Số tài khoản:</b> {BANK_ACC}<br>
        <b>Chủ tài khoản:</b> {BANK_NAME}<br>
        <b>Số tiền:</b> {fmt_vnd(amount)}<br>
        <b>Nội dung CK:</b> <b style="color:#dc2626;">{order_id}</b>
      </p>
      <p style="font-size:12px;margin:8px 0 0;">
        Không thấy ảnh QR? <a href="{qr_url}" target="_blank">Bấm vào đây để mở mã QR</a>
      </p>
    </div>
    """


def add_markdown_runs(paragraph, text: str):
    for part in re.split(r"(\*\*.*?\*\*)", text):
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        else:
            paragraph.add_run(part)


def save_as_docx(content: str, order_id: str, service_label: str) -> Path:
    doc = Document()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Arial"
    normal_style.font.size = Pt(11)

    doc.add_heading(f"SẢN PHẨM BÀN GIAO — ĐƠN HÀNG {order_id}", level=0)
    meta = doc.add_paragraph()
    meta.add_run(f"Dịch vụ: {service_label} | AI Studio 24/7").italic = True

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("### "):
            doc.add_heading(line[4:].replace("**", ""), level=3)
        elif line.startswith("## "):
            doc.add_heading(line[3:].replace("**", ""), level=2)
        elif line.startswith("# "):
            doc.add_heading(line[2:].replace("**", ""), level=1)
        elif line.startswith(("- ", "* ")):
            p = doc.add_paragraph(style="List Bullet")
            add_markdown_runs(p, line[2:])
        else:
            p = doc.add_paragraph()
            add_markdown_runs(p, line)

    out_path = DELIVERABLE_DIR / f"SanPham_{order_id}.docx"
    doc.save(str(out_path))
    return out_path


def package_deliverable(order_id: str, service: str, content: str, service_label: str) -> Path:
    if service in ("doc", "script"):
        return save_as_docx(content, order_id, service_label)

    zip_path = DELIVERABLE_DIR / f"SanPham_{order_id}.zip"
    if service == "web":
        readme = (
            f"HUONG DAN SU DUNG WEBSITE - DON HANG {order_id}\n"
            "==============================================\n"
            "1. Giai nen file ZIP nay ra thu muc bat ky.\n"
            "2. Bam dup vao file index.html de mo xem ngay tren trinh duyet.\n"
            "3. De dua len mang mien phi (link rieng), keo tha thu muc giai nen vao trang app.netlify.com/drop.\n"
        )
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("index.html", content.encode("utf-8"))
            zf.writestr("HUONG_DAN_SU_DUNG.txt", readme.encode("utf-8"))
        return zip_path

    readme = (
        f"HUONG DAN SU DUNG TOOL - DON HANG {order_id}\n"
        "===========================================\n"
        "1. Giai nen file ZIP nay.\n"
        "2. Mo file ma nguon ben trong de xem chi tiet huong dan cai dat va chay.\n"
    )
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"tool_{order_id}.py", content.encode("utf-8"))
        zf.writestr("HUONG_DAN_CHAY.txt", readme.encode("utf-8"))
    return zip_path


def inject_web_watermark(html_code: str, order_id: str) -> str:
    banner = (
        f'<div style="position:fixed;top:0;left:0;right:0;z-index:99999;background:#dc2626;color:#fff;'
        f'text-align:center;padding:10px 14px;font-family:sans-serif;font-size:13px;font-weight:700;'
        f'box-shadow:0 2px 10px rgba(0,0,0,0.35);">'
        f'BẢN XEM TRƯỚC ĐƠN {order_id} — Thanh toán phần còn lại để nhận gói file gốc sạch không watermark'
        f'</div><div style="height:44px;"></div>'
    )
    if re.search(r"<body[^>]*>", html_code, flags=re.IGNORECASE):
        return re.sub(r"(<body[^>]*>)", r"\1\n" + banner, html_code, count=1, flags=re.IGNORECASE)
    return banner + "\n" + html_code


def build_text_preview_html(content: str, order_id: str, service_label: str) -> str:
    cut = max(350, int(len(content) * 0.4))
    snippet = content[:cut].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Bản xem trước {order_id}</title>
</head>
<body style="margin:0;background:#0f172a;color:#e2e8f0;font-family:system-ui,sans-serif;">
  <div style="background:#dc2626;color:#fff;text-align:center;padding:12px;font-weight:700;font-size:14px;">
    BẢN XEM TRƯỚC ĐƠN {order_id} ({service_label}) — Thanh toán 50% còn lại để nhận trọn bộ file Word/ZIP
  </div>
  <div style="max-width:820px;margin:24px auto;padding:20px;background:#1e293b;border-radius:14px;">
    <pre style="white-space:pre-wrap;line-height:1.65;font-size:14px;">{snippet}\n\n... [Phần còn lại sẽ được gửi kèm đầy đủ dạng file Word/ZIP sau khi thanh toán] ...</pre>
  </div>
</body>
</html>"""


def handle_new_order(order: dict):
    order_id = order["orderId"]
    service = order.get("service", "web")
    brief = order.get("brief", "")
    email = order["email"]
    cfg = SERVICE_CONFIG.get(service, SERVICE_CONFIG["web"])

    push_log("Agent Thẩm định", f"Đang phân tích yêu cầu dịch vụ '{service}' và tính giá...", order_id)

    sys_prompt = (
        "Bạn là chuyên viên thẩm định dự án của AI Studio 24/7. "
        "Đánh giá yêu cầu khách hàng và trả về ĐÚNG JSON gồm các khóa: "
        "accepted (boolean), reason (string tiếng Việt), "
        "deliverables (mảng 3-4 chuỗi hạng mục cam kết rõ ràng bằng tiếng Việt), "
        f"total_price (số nguyên VNĐ nằm trong khoảng {cfg['min']} đến {cfg['max']}, bội số của 10000). "
        "Chỉ từ chối (accepted=false) nếu yêu cầu vi phạm pháp luật, lừa đảo, hack, hoặc quá mơ hồ không thể làm."
    )
    user_prompt = f"Dịch vụ: {cfg['label']}\nYêu cầu khách hàng:\n{brief}"

    result = ask_gemini(sys_prompt, user_prompt, expect_json=True)
    if not bool(result.get("accepted", True)):
        reason = result.get("reason", "Yêu cầu chưa nằm trong phạm vi hỗ trợ tự động.")
        send_email(
            email,
            f"[{order_id}] Thông báo từ chối đơn hàng",
            f"<h3>Thông báo đơn hàng {order_id}</h3><p>Rất tiếc hệ thống chưa thể nhận đơn này vì: <b>{reason}</b></p>",
        )
        update_order(order_id, "REJECTED", "Agent Thẩm định", f"Từ chối đơn: {reason}", "WARN")
        return

    raw_price = int(result.get("total_price", cfg["default"]))
    total_price = max(cfg["min"], min(cfg["max"], round(raw_price / 10000) * 10000))
    deposit = total_price // 2
    deliverables = result.get("deliverables") or [f"Hoàn thiện {cfg['label']} theo đúng yêu cầu."]
    deliverables_html = "<br>".join(f"- {item.lstrip('- ')}" for item in deliverables)

    qr_url = make_qr_url(deposit, order_id)
    html_body = f"""
    <div style="font-family:system-ui,sans-serif;color:#0f172a;line-height:1.6;">
      <h3 style="color:#4338ca;">Xác nhận đơn hàng {order_id}</h3>
      <p><b>Hạng mục cam kết:</b><br>{deliverables_html}</p>
      <p>
        <b>Tổng chi phí:</b> {fmt_vnd(total_price)}<br>
        <b>Tiền cọc 50% để hệ thống bắt đầu làm ngay:</b>
        <span style="color:#dc2626;font-size:18px;"><b>{fmt_vnd(deposit)}</b></span>
      </p>
      <p>Quét mã VietQR dưới đây (giữ nguyên nội dung chuyển khoản <b>{order_id}</b>):</p>
      {qr_block_html(qr_url, order_id, deposit)}
      <p>Ngay sau khi nhận cọc, hệ thống tự động sản xuất và gửi bản xem trước trong 5–10 phút.</p>
    </div>
    """

    send_email(email, f"[{order_id}] Báo giá & Xác nhận đặt cọc", html_body, qr_url=qr_url)
    update_order(
        order_id,
        "WAIT_DEPOSIT",
        "Agent Closer",
        f"Đã chốt giá {fmt_vnd(total_price)} (cọc {fmt_vnd(deposit)}) và gửi email kèm mã VietQR.",
        "SUCCESS",
        total_price=total_price,
        deposit=deposit,
    )
    notify_discord(f"📩 Đơn mới {order_id} ({service}) — Giá {fmt_vnd(total_price)}, đã gửi QR cọc.")


def produce_deliverable(order_id: str, service: str, brief: str) -> str:
    if service == "web":
        draft = ask_gemini(
            "Bạn là Senior Frontend Developer. Hãy viết 1 file HTML5 hoàn chỉnh duy nhất (dùng Tailwind CSS CDN), "
            "giao diện hiện đại, sắc nét, responsive trên điện thoại và máy tính, đầy đủ nội dung tiếng Việt tự nhiên, "
            "có hiệu ứng mượt mà và nút hành động rõ ràng. Chỉ trả về mã HTML thuần, không giải thích.",
            f"Yêu cầu thiết kế web:\n{brief}",
        )
        draft = strip_code_fences(draft)
        push_log("Agent QA", "Đang kiểm duyệt giao diện, bố cục mobile và sửa lỗi HTML...", order_id)
        final_code = ask_gemini(
            "Bạn là QA Frontend. Kiểm tra và nâng cấp file HTML sau cho đẹp hơn, không lỗi thẻ, hiển thị hoàn hảo trên mobile. "
            "Chỉ trả về toàn bộ mã HTML hoàn chỉnh.",
            draft,
        )
        return strip_code_fences(final_code)

    role_map = {
        "script": "Bạn là chuyên gia sáng tạo kịch bản TikTok & bán hàng viral tại Việt Nam. Trả về bộ kịch bản chi tiết bằng Markdown (dùng ## cho từng kịch bản, - cho gạch đầu dòng), có hook 3 giây đầu, phân cảnh, lời thoại và CTA.",
        "doc": "Bạn là chuyên viên biên soạn tài liệu & báo cáo chuyên nghiệp. Trả về nội dung mạch lạc bằng Markdown (dùng ## cho tiêu đề mục, - cho ý chính), trình bày rõ ràng và thuyết phục.",
        "tool": "Bạn là kỹ sư lập trình Python / Google Apps Script. Trả về mã nguồn hoàn chỉnh, có chú thích tiếng Việt rõ ràng và hướng dẫn cài đặt từng bước.",
    }
    draft = ask_gemini(role_map.get(service, role_map["doc"]), f"Yêu cầu khách hàng:\n{brief}")
    draft = strip_code_fences(draft)
    push_log("Agent QA", "Đang kiểm tra chất lượng và hoàn thiện sản phẩm...", order_id)
    final_content = ask_gemini(
        "Bạn là biên tập viên kiểm duyệt chất lượng (QA). Hãy rà soát, bổ sung chi tiết còn thiếu và làm sắc nét sản phẩm sau. Chỉ trả về bản hoàn chỉnh.",
        draft,
    )
    return strip_code_fences(final_content)


def handle_paid_deposit(order: dict):
    order_id = order["orderId"]
    service = order.get("service", "web")
    brief = order.get("brief", "")
    email = order["email"]
    cfg = SERVICE_CONFIG.get(service, SERVICE_CONFIG["web"])

    total_price = int(order.get("totalPrice") or cfg["default"])
    deposit = int(order.get("deposit") or (total_price // 2))
    remaining = max(0, total_price - deposit)

    push_log("Agent Sản xuất", f"Đã nhận cọc, đang sản xuất & đóng gói ({cfg['label']})...", order_id)
    final_content = produce_deliverable(order_id, service, brief)

    pkg_path = package_deliverable(order_id, service, final_content, cfg["label"])

    preview_path = PREVIEW_DIR / f"{order_id}.html"
    if service == "web":
        preview_html = inject_web_watermark(final_content, order_id)
    else:
        preview_html = build_text_preview_html(final_content, order_id, cfg["label"])
    preview_path.write_text(preview_html, encoding="utf-8")

    preview_link = f"{SITE_URL}/previews/{order_id}.html" if SITE_URL else ""
    qr_url = make_qr_url(remaining, order_id) if remaining > 0 else None

    html_body = f"""
    <div style="font-family:system-ui,sans-serif;color:#0f172a;line-height:1.6;">
      <h3 style="color:#4338ca;">Bản xem trước đơn hàng {order_id} đã sẵn sàng!</h3>
      <p>Hệ thống đã hoàn thiện và đóng gói sẵn file <b>{pkg_path.name}</b>. Bấm nút bên dưới để xem trước:</p>
      <p><a href="{preview_link}" target="_blank" style="display:inline-block;padding:10px 18px;background:#4f46e5;color:#fff;text-decoration:none;border-radius:8px;font-weight:600;">Xem bản Demo sản phẩm</a></p>
      <p style="font-size:12px;color:#64748b;">(Nếu link chưa tải ngay, vui lòng chờ khoảng 1 phút để máy chủ xuất bản rồi tải lại trang.)</p>
      <p>Để nhận <b>file gốc ({pkg_path.name}) sạch không watermark</b> đính kèm thẳng qua Email, vui lòng thanh toán nốt 50% còn lại: <b style="color:#dc2626;font-size:17px;">{fmt_vnd(remaining)}</b> (giữ nguyên nội dung <b>{order_id}</b>):</p>
      {qr_block_html(qr_url, order_id, remaining) if qr_url else ""}
    </div>
    """

    send_email(email, f"[{order_id}] Bản xem trước & Thanh toán phần còn lại", html_body, qr_url=qr_url)
    update_order(
        order_id,
        "WAIT_FINAL",
        "Agent CSKH",
        f"Đã đóng gói {pkg_path.name}, xuất bản demo và gửi QR thanh toán nốt {fmt_vnd(remaining)}.",
        "SUCCESS",
        preview_link=preview_link,
    )
    notify_discord(f"🎨 Đơn {order_id} đã xong bản demo: {preview_link}")


def handle_paid_full(order: dict):
    order_id = order["orderId"]
    service = order.get("service", "web")
    brief = order.get("brief", "")
    email = order["email"]
    cfg = SERVICE_CONFIG.get(service, SERVICE_CONFIG["web"])

    push_log("Agent CSKH", "Đã nhận đủ 100% thanh toán, đang gửi file gốc đính kèm...", order_id)

    matches = sorted(
        DELIVERABLE_DIR.glob(f"SanPham_{order_id}.*"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if matches:
        pkg_path = matches[0]
    else:
        content = produce_deliverable(order_id, service, brief)
        pkg_path = package_deliverable(order_id, service, content, cfg["label"])

    html_body = f"""
    <div style="font-family:system-ui,sans-serif;color:#0f172a;line-height:1.6;">
      <h3 style="color:#059669;">Bàn giao sản phẩm gốc đơn hàng {order_id}</h3>
      <p>Cảm ơn bạn đã hoàn tất thanh toán! Gói sản phẩm gốc (<b>{pkg_path.name}</b>) đã được đính kèm trực tiếp ngay trong email này — bạn chỉ cần tải xuống để sử dụng.</p>
      <p>Nếu cần hỗ trợ thêm hoặc đặt dự án mới, bạn có thể phản hồi trực tiếp email này bất cứ lúc nào.</p>
    </div>
    """

    send_email(email, f"[{order_id}] Bàn giao sản phẩm gốc ({pkg_path.name})", html_body, attachment_path=pkg_path)
    update_order(order_id, "DONE", "Agent CSKH", f"Đã bàn giao file gốc {pkg_path.name} và hoàn tất đơn.", "SUCCESS")
    notify_discord(f"✅ Đơn {order_id} HOÀN TẤT — Đã gửi file {pkg_path.name} cho khách!")


def main():
    tasks = fetch_tasks()
    if not tasks:
        print("Không có đơn hàng nào cần xử lý.")
        return

    push_log("CEO Orchestrator", f"Bắt đầu ca làm việc: phát hiện {len(tasks)} đơn cần xử lý.")

    for order in tasks:
        order_id = order.get("orderId", "UNKNOWN")
        status = order.get("status")
        try:
            if status == "NEW":
                handle_new_order(order)
            elif status == "PAID_DEPOSIT":
                handle_paid_deposit(order)
            elif status == "PAID_FULL":
                handle_paid_full(order)
        except Exception as e:
            push_log("System Error", f"Lỗi xử lý đơn: {e}", order_id, "ERROR")
            notify_discord(f"❌ Lỗi xử lý đơn {order_id}: {e}")


if __name__ == "__main__":
    main()
