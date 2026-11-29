import os
import smtplib
import urllib.parse
import requests
from pathlib import Path
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from workers import agent_estimator, agent_worker

APPS_SCRIPT_URL = os.environ["APPS_SCRIPT_URL"]
BRIDGE_SECRET = os.environ["BRIDGE_SECRET"]
GMAIL_USER = os.environ["GMAIL_USER"]
GMAIL_APP_PASSWORD = os.environ["GMAIL_APP_PASSWORD"]
DISCORD_WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "")
BANK_ID = os.environ["BANK_ID"]
BANK_ACC = os.environ["BANK_ACC"]
BANK_NAME = os.environ["BANK_NAME"]
SITE_URL = os.environ["SITE_URL"].rstrip("/")

def notify_discord(msg: str):
    if DISCORD_WEBHOOK:
        try:
            requests.post(DISCORD_WEBHOOK, json={"content": msg}, timeout=15)
        except Exception:
            pass

def push_log(agent: str, order_id: str, message: str, level: str = "INFO"):
    print(f"[{agent}] [{order_id}] {message}")
    try:
        requests.post(APPS_SCRIPT_URL, json={
            "action": "add_log",
            "secret": BRIDGE_SECRET,
            "agent": agent,
            "orderId": order_id,
            "message": message,
            "level": level
        }, timeout=15)
    except Exception:
        pass

def update_sheet(order_id: str, **kwargs):
    payload = {"action": "update_order", "secret": BRIDGE_SECRET, "orderId": order_id, **kwargs}
    requests.post(APPS_SCRIPT_URL, json=payload, timeout=30)

def vietqr_url(amount: int, order_id: str) -> str:
    acc_name = urllib.parse.quote(BANK_NAME)
    return f"[https://img.vietqr.io/image/](https://img.vietqr.io/image/){BANK_ID}-{BANK_ACC}-compact2.png?amount={amount}&addInfo={order_id}&accountName={acc_name}"

def send_email(to_email: str, subject: str, html_body: str, attachment_name: str = None, attachment_content: str = None):
    msg = MIMEMultipart()
    msg["From"] = f"AI Studio Tự Động <{GMAIL_USER}>"
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    if attachment_name and attachment_content:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(attachment_content.encode("utf-8"))
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f'attachment; filename="{attachment_name}"')
        msg.attach(part)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        server.sendmail(GMAIL_USER, to_email, msg.as_string())

def build_web_preview(order_id: str, html_code: str) -> str:
    watermark = """
    <div style="position:fixed;top:0;left:0;right:0;z-index:99999;background:#dc2626;color:#fff;
    text-align:center;padding:10px;font-family:sans-serif;font-weight:bold;font-size:13px;">
    BẢN XEM TRƯỚC ĐƠN HÀNG - VUI LÒNG THANH TOÁN PHẦN CÒN LẠI ĐỂ NHẬN FILE CODE GỐC
    </div><script>document.addEventListener('contextmenu', e => e.preventDefault());</script>
    """
    preview_html = html_code.replace("<body>", f"<body>{watermark}") if "<body>" in html_code else watermark + html_code
    preview_dir = Path("docs/previews")
    preview_dir.mkdir(parents=True, exist_ok=True)
    (preview_dir / f"{order_id}.html").write_text(preview_html, encoding="utf-8")
    return f"{SITE_URL}/previews/{order_id}.html"

def run():
    res = requests.get(APPS_SCRIPT_URL, params={"secret": BRIDGE_SECRET, "mode": "tasks"}, timeout=30).json()
    tasks = res.get("tasks", [])
    if not tasks:
        print("Không có đơn hàng nào đang chờ xử lý.")
        return

    push_log("CEO Orchestrator", "-", f"Bắt đầu ca làm việc: phát hiện {len(tasks)} đơn cần xử lý.", "INFO")

    for t in tasks:
        oid, email, service, brief, status = t["orderId"], t["email"], t["service"], t["brief"], t["status"]
        try:
            # 1. ĐƠN MỚI -> THẨM ĐỊNH & GỬI MÃ CỌC
            if status == "NEW":
                push_log("Agent Thẩm định", oid, f"Đang phân tích yêu cầu dịch vụ '{service}' và tính giá...", "INFO")
                est = agent_estimator(service, brief)

                if not est.get("feasible"):
                    reason = est.get("reason", "Vượt phạm vi tự động")
                    send_email(
                        email, f"[{oid}] Phản hồi yêu cầu dịch vụ",
                        f"<p>Chào bạn, rất tiếc yêu cầu của bạn hiện vượt quá phạm vi tự động của hệ thống: <b>{reason}</b>.</p>"
                    )
                    update_sheet(oid, status="REJECTED", note=reason)
                    push_log("Agent Thẩm định", oid, f"Đã từ chối đơn: {reason}", "WARN")
                    notify_discord(f"🚫 Đã tự từ chối đơn `{oid}` ({service}): {reason}")
                    continue

                total, deposit = int(est["total_price"]), int(est["deposit"])
                qr = vietqr_url(deposit, oid)
                scope_html = est.get("scope", "").replace("\n", "<br>")
                html = f"""
                <h3>Xác nhận đơn hàng {oid}</h3>
                <p><b>Hạng mục cam kết:</b><br>{scope_html}</p>
                <p><b>Tổng chi phí:</b> {total:,} VNĐ<br>
                <b>Tiền cọc 50% để hệ thống bắt đầu làm ngay:</b> <span style="color:#dc2626;font-size:18px;"><b>{deposit:,} VNĐ</b></span></p>
                <p>Quét mã VietQR dưới đây (giữ nguyên nội dung chuyển khoản <b>{oid}</b>):</p>
                <img src="{qr}" width="280" />
                <p>Ngay sau khi nhận cọc, hệ thống tự động sản xuất và gửi bản xem trước trong 5–10 phút.</p>
                """
                send_email(email, f"[{oid}] Báo giá & Xác nhận đặt cọc", html)
                update_sheet(oid, status="WAIT_DEPOSIT", totalPrice=total, deposit=deposit)
                push_log("Agent Closer", oid, f"Đã gửi báo giá {total:,}đ & mã QR cọc {deposit:,}đ tới {email}.", "SUCCESS")
                notify_discord(f"📩 Đơn mới `{oid}` ({service}) | Giá: **{total:,}đ** | Chờ cọc: **{deposit:,}đ**")

            # 2. ĐÃ CỌC -> ĐỘI AI SẢN XUẤT & GỬI BẢN XEM TRƯỚC
            elif status == "PAID_DEPOSIT":
                push_log("CEO Orchestrator", oid, "Đã mở khóa cọc! Giao việc cho đội sản xuất AI.", "INFO")
                notify_discord(f"💰 Khách ĐÃ CỌC đơn `{oid}`! Đội AI đang sản xuất...")

                result = agent_worker(
                    service, brief,
                    log_fn=lambda ag, msg, lvl="INFO": push_log(ag, oid, msg, lvl)
                )
                remaining = int(t["totalPrice"] - t["deposit"])
                qr_final = vietqr_url(remaining, oid)

                if service == "web":
                    preview_link = build_web_preview(oid, result)
                    preview_block = f'<p>👉 <a href="{preview_link}"><b>Bấm vào đây để xem trước Website của bạn</b></a> (link có thể mất 1-2 phút để cập nhật).</p>'
                else:
                    preview_link = "Text Preview 30%"
                    cut = max(300, int(len(result) * 0.3))
                    preview_block = f"<p><b>Bản xem trước (30% nội dung):</b></p><pre style='background:#f3f4f6;padding:12px;white-space:pre-wrap;'>{result[:cut]}\n\n... [PHẦN CÒN LẠI ĐƯỢC MỞ KHÓA SAU KHI THANH TOÁN] ...</pre>"

                html = f"""
                <h3>Sản phẩm đơn {oid} đã hoàn thiện!</h3>
                {preview_block}
                <p>Vui lòng thanh toán nốt phần còn lại <b>{remaining:,} VNĐ</b> (nội dung: <b>{oid}</b>) để hệ thống tự động gửi file gốc hoàn chỉnh ngay lập tức:</p>
                <img src="{qr_final}" width="280" />
                """
                send_email(email, f"[{oid}] Đã xong! Mời xem trước sản phẩm", html)
                update_sheet(oid, status="WAIT_FINAL", previewLink=preview_link, fullData=result)
                push_log("Agent CSKH", oid, f"Đã gửi bản xem trước & mã QR thu nốt {remaining:,}đ.", "SUCCESS")
                notify_discord(f"🛠️ Đã giao bản xem trước đơn `{oid}`. Chờ thanh toán nốt **{remaining:,}đ**.")

            # 3. ĐÃ THANH TOÁN ĐỦ -> GIAO FILE GỐC
            elif status == "PAID_FULL":
                ext = "html" if service == "web" else "txt"
                filename = f"SanPham_{oid}.{ext}"
                html = f"""
                <h3>Cảm ơn bạn đã thanh toán đơn hàng {oid}!</h3>
                <p>Hệ thống gửi kèm <b>file sản phẩm gốc hoàn chỉnh</b> ở phần đính kèm bên dưới. Chúc bạn sử dụng hiệu quả!</p>
                """
                send_email(email, f"[{oid}] Bàn giao sản phẩm gốc hoàn chỉnh", html, filename, t["fullData"])
                update_sheet(oid, status="DONE")
                push_log("Agent CSKH", oid, f"Đã bàn giao file gốc {filename}. Hoàn tất đơn {int(t['totalPrice']):,}đ!", "SUCCESS")
                notify_discord(f"✅ **HOÀN TẤT ĐƠN `{oid}`!** Đã thu đủ **{int(t['totalPrice']):,}đ** và giao file gốc.")

        except Exception as err:
            push_log("System Error", oid, f"Lỗi xử lý đơn: {str(err)[:180]}", "ERROR")
            notify_discord(f"⚠️ Lỗi khi xử lý đơn `{oid}`: `{err}`")

if __name__ == "__main__":
    run()
