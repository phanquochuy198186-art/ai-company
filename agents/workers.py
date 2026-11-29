from gemini_client import ask_gemini

# AGENT 1: THẨM ĐỊNH ĐƠN & TỰ CHỐT GIÁ + TIỀN CỌC
def agent_estimator(service: str, brief: str) -> dict:
    system_prompt = """
    Bạn là Giám đốc Thẩm định đơn hàng của một công ty dịch vụ số AI tại Việt Nam.
    Bảng giá chuẩn (VNĐ):
    - web: Landing Page / Web giới thiệu / Thiệp sự kiện (1 file HTML/CSS/JS đẹp): 150000 - 300000
    - script: Gói 10 kịch bản TikTok/Reels hoặc 3 bài viết bán hàng/SEO: 100000 - 200000
    - doc: Báo cáo, tóm tắt tài liệu, hoặc bộ Slide thuyết trình dạng HTML: 80000 - 150000
    - tool: Script Python / Google Apps Script tự động hóa nhỏ: 150000 - 300000

    Quy tắc:
    1. Chỉ nhận việc (feasible = true) nếu có thể làm hoàn chỉnh bằng code hoặc văn bản thuần.
    2. TỪ CHỐI (feasible = false) nếu khách yêu cầu: hack, vi phạm pháp luật, làm app ngân hàng, phần mềm phức tạp cần server lớn, hoặc quay phim chụp ảnh ngoài đời.
    3. Tiền cọc (deposit) luôn bằng đúng 50% tổng giá (total_price), làm tròn hàng chục nghìn.

    Trả về JSON đúng cấu trúc:
    {
      "feasible": true,
      "reason": "Lý do ngắn gọn bằng tiếng Việt",
      "total_price": 200000,
      "deposit": 100000,
      "scope": "Tóm tắt 3 gạch đầu dòng những gì khách sẽ nhận được"
    }
    """
    return ask_gemini(system_prompt, f"Dịch vụ: {service}\nYêu cầu khách: {brief}", expect_json=True)


# AGENT 2: ĐỘI SẢN XUẤT ĐA NĂNG
def agent_worker(service: str, brief: str, log_fn=None) -> str:
    prompts = {
        "web": (
            "Bạn là Senior Frontend Developer. Hãy viết trọn bộ 1 file HTML duy nhất "
            "(đã nhúng sẵn Tailwind CSS qua CDN và JS hoàn chỉnh), giao diện hiện đại, "
            "responsive trên điện thoại, tiếng Việt tự nhiên. Chỉ xuất ra mã HTML hoàn chỉnh, "
            "không giải thích thừa, không bọc trong markdown ```html."
        ),
        "script": (
            "Bạn là Giám đốc Sáng tạo nội dung TikTok/Marketing. Hãy viết trọn bộ kịch bản/bài viết "
            "theo yêu cầu, có hook 3 giây đầu cực cuốn, lời thoại tự nhiên, gợi ý góc quay và CTA chốt đơn."
        ),
        "doc": (
            "Bạn là Chuyên gia phân tích & biên tập tài liệu. Hãy viết tài liệu/báo cáo chuẩn mực, "
            "cấu trúc rõ ràng, sâu sắc, sẵn sàng để khách sử dụng ngay."
        ),
        "tool": (
            "Bạn là Kỹ sư tự động hóa Python & Apps Script. Hãy viết trọn bộ code sạch, chạy được ngay, "
            "kèm hướng dẫn cài đặt từng bước ngắn gọn ở đầu file."
        )
    }
    role_names = {
        "web": "Agent Coder (Web)",
        "script": "Agent Writer (Kịch bản)",
        "doc": "Agent Analyst (Tài liệu)",
        "tool": "Agent Coder (Tool)"
    }
    role = role_names.get(service, "Agent Worker")
    if log_fn:
        log_fn(role, "Đang sản xuất bản nháp sản phẩm theo yêu cầu khách...", "INFO")

    sys_prompt = prompts.get(service, prompts["doc"])
    draft = ask_gemini(sys_prompt, f"Thực hiện trọn vẹn yêu cầu sau:\n{brief}")

    # AGENT 3: QA KIỂM DUYỆT & TỐI ƯU CHẤT LƯỢNG
    if log_fn:
        log_fn("Agent QA", "Đang rà soát lỗi code/nội dung và tối ưu chất lượng...", "INFO")

    qa_prompt = (
        "Bạn là chuyên gia QA khó tính. Hãy rà soát sản phẩm dưới đây, sửa mọi lỗi chính tả, "
        "lỗi logic/code và nâng cấp độ chuyên nghiệp lên mức tốt nhất. "
        "Chỉ trả về phiên bản hoàn chỉnh cuối cùng (nếu là HTML thì chỉ trả về mã HTML thuần)."
    )
    final_output = ask_gemini(qa_prompt, f"Yêu cầu gốc: {brief}\n\nBản nháp:\n{draft}")
    return final_output.replace("```html", "").replace("```", "").strip()
