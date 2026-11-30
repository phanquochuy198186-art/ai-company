(function () {
  const APPS_SCRIPT_URL = "DAN_LINK_APPS_SCRIPT_EXEC_CUA_BAN_VAO_DAY";
  if (!APPS_SCRIPT_URL || APPS_SCRIPT_URL.includes("DAN_LINK")) return;

  const sessionKey = "aistudio_chat_sid";
  let sessionId = localStorage.getItem(sessionKey);
  if (!sessionId) {
    sessionId = "s_" + Math.random().toString(36).slice(2, 11);
    localStorage.setItem(sessionKey, sessionId);
  }

  const style = document.createElement("style");
  style.textContent = `
    #ai-chat-fab{position:fixed;bottom:16px;left:16px;z-index:999999;background:linear-gradient(135deg,#ec4899,#6366f1);color:#fff;border:none;border-radius:9999px;padding:12px 18px;font:700 13px/1 system-ui,sans-serif;cursor:pointer;box-shadow:0 10px 28px rgba(99,102,241,.45);display:flex;align-items:center;gap:8px}
    #ai-chat-box{position:fixed;bottom:72px;left:16px;z-index:999999;width:340px;max-width:calc(100vw - 32px);height:480px;max-height:72vh;background:#fff;border:1px solid #e2e8f0;border-radius:20px;box-shadow:0 20px 50px rgba(15,23,42,.25);display:none;flex-direction:column;overflow:hidden;font-family:system-ui,sans-serif}
    #ai-chat-head{background:linear-gradient(135deg,#4f46e5,#7c3aed);color:#fff;padding:13px 16px;display:flex;justify-content:space-between;align-items:center;font-weight:700;font-size:14px}
    #ai-chat-msgs{flex:1;overflow-y:auto;padding:12px;background:#f8fafc;display:flex;flex-direction:column;gap:8px}
    .ai-m{max-width:86%;padding:9px 12px;border-radius:14px;font-size:13px;line-height:1.45;white-space:pre-wrap;word-break:break-word}
    .ai-m-bot{align-self:flex-start;background:#fff;color:#1e293b;border:1px solid #e2e8f0}
    .ai-m-user{align-self:flex-end;background:#4f46e5;color:#fff}
    .ai-qr-card{background:#eef2ff;border:1px solid #c7d2fe;border-radius:12px;padding:10px;margin-top:6px;text-align:center;color:#1e293b;font-size:12px}
    .ai-qr-card img{width:210px;max-width:100%;border-radius:10px;margin:8px auto;display:block}
    #ai-chat-form{display:flex;gap:6px;padding:10px;border-top:1px solid #e2e8f0;background:#fff}
    #ai-chat-input{flex:1;border:1px solid #cbd5e1;border-radius:12px;padding:9px 12px;font-size:13px;outline:none;color:#0f172a}
    #ai-chat-send{background:#4f46e5;color:#fff;border:none;border-radius:12px;padding:0 14px;font-weight:700;font-size:13px;cursor:pointer}
  `;
  document.head.appendChild(style);

  const fab = document.createElement("button");
  fab.id = "ai-chat-fab";
  fab.innerHTML = "💬 Tư vấn AI 24/7";

  const box = document.createElement("div");
  box.id = "ai-chat-box";
  box.innerHTML = `
    <div id="ai-chat-head">
      <span>🤖 Trợ lý AI Studio 24/7</span>
      <button id="ai-chat-close" style="background:none;border:none;color:#fff;font-size:18px;cursor:pointer">✕</button>
    </div>
    <div id="ai-chat-msgs"></div>
    <form id="ai-chat-form">
      <input id="ai-chat-input" type="text" placeholder="Nhập yêu cầu hoặc hỏi giá..." autocomplete="off" />
      <button id="ai-chat-send" type="submit">Gửi</button>
    </form>
  `;
  document.body.appendChild(fab);
  document.body.appendChild(box);

  const msgs = box.querySelector("#ai-chat-msgs");
  const input = box.querySelector("#ai-chat-input");
  const form = box.querySelector("#ai-chat-form");

  function addMsg(text, isUser, qrData) {
    const div = document.createElement("div");
    div.className = "ai-m " + (isUser ? "ai-m-user" : "ai-m-bot");
    div.textContent = text;
    if (qrData && qrData.qrUrl) {
      const card = document.createElement("div");
      card.className = "ai-qr-card";
      card.innerHTML =
        "<b>✅ Đã tạo đơn " + qrData.orderId + "</b><br>" +
        "Tổng: <b>" + Number(qrData.total).toLocaleString("vi-VN") + "đ</b> • Cọc 50%: <b>" + Number(qrData.deposit).toLocaleString("vi-VN") + "đ</b><br>" +
        "Nội dung CK: <b style='color:#dc2626'>" + qrData.orderId + "</b>" +
        "<img src='" + qrData.qrUrl + "' alt='VietQR' />" +
        "<span>Tiền vừa vào, AI sẽ gửi demo về mail <b>" + qrData.email + "</b> trong 5–10 phút!</span>";
      div.appendChild(card);
    }
    msgs.appendChild(div);
    msgs.scrollTop = msgs.scrollHeight;
    return div;
  }

  addMsg("Chào bạn! Mình là trợ lý AI Studio 24/7. Bên mình nhận làm Web/Menu QR, Kịch bản, Tài liệu và Tool giao nhanh 10 phút từ 80k–300k. Bạn đang cần làm gì ạ?", false);

  function toggle(open) {
    const show = open !== undefined ? open : box.style.display !== "flex";
    box.style.display = show ? "flex" : "none";
    if (show) input.focus();
  }

  fab.onclick = () => toggle();
  box.querySelector("#ai-chat-close").onclick = () => toggle(false);

  if (location.search.includes("chat=1")) toggle(true);

  form.onsubmit = async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.value = "";
    addMsg(text, true);
    const loading = addMsg("Đang trả lời...", false);
    try {
      const res = await fetch(APPS_SCRIPT_URL, {
        method: "POST",
        headers: { "Content-Type": "text/plain;charset=utf-8" },
        body: JSON.stringify({
          action: "web_chat",
          sessionId: sessionId,
          message: text,
          pageTitle: document.title
        })
      });
      const data = await res.json();
      loading.remove();
      if (data.ok) {
        addMsg(data.reply, false, data.orderCreated ? data : null);
      } else {
        addMsg("Hệ thống đang bận nhẹ, bạn nhắn lại giúp mình nhé!", false);
      }
    } catch (err) {
      loading.remove();
      addMsg("Kết nối tạm gián đoạn, bạn thử gửi lại hoặc đặt trực tiếp trên form nhé!", false);
    }
  };
})();
