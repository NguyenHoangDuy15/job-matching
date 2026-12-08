"""Prompt + JSON schema cho giải thích (S7-D01, US-30; bản cho HR: S7-D02).

Chặn bịa ngay ở bước sinh: `mentions[].skill_id` là enum CHỈ gồm kỹ năng trong bảng bằng chứng
của đúng cặp CV–JD này (thường < 30 giá trị, dưới ngưỡng ~120 Gemini nhận). Lớp kiểm tra sau
(explain.guard) vẫn dò lại trên chữ, vì model có thể viết tên kỹ năng vào câu mà không khai.
"""

from __future__ import annotations

import json

from explain.evidence import EvidenceTable

CLAIMS = ("has", "partial", "missing")
AUDIENCES = ("seeker", "hr")

RULES = """Bạn viết 2–3 câu tiếng Việt giải thích cho NGƯỜI TÌM VIỆC vì sao tin tuyển dụng này hợp
(hoặc chưa hợp) với CV của họ, và nên bổ sung gì. Bạn CHỈ được dùng BẢNG BẰNG CHỨNG bên dưới.

Quy tắc bắt buộc:
1. Chỉ nhắc kỹ năng có trong bảng ("ten" hoặc "khop_qua"). Không nhắc kỹ năng, công cụ, ngôn
   ngữ nào khác, kể cả khi chúng xuất hiện trong "trich_jd".
2. "fit" (1–2 câu): điểm hợp. Chỉ nhắc TÊN kỹ năng nhóm "có bằng chứng" hoặc "chưa thể hiện rõ"
   (tên kỹ năng "CV chưa thể hiện" để ở improve). CHỈ khi "muc_do_phu_hop" = thấp mới nói về mức
   độ: "Tin này chưa hợp lắm vì phần lớn kỹ năng bắt buộc CV chưa thể hiện" (không nêu tên); mức
   trung bình / cao thì KHÔNG nhắc mức độ.
3. Kỹ năng có "khop_qua" = CV KHÔNG ghi đúng kỹ năng đó, chỉ có kỹ năng liên quan ghi ở
   "khop_qua". Viết: "<ten> được tính một phần nhờ <khop_qua>". KHÔNG viết "ghi rõ <ten>" như thể
   CV đã có <ten>; nếu khuyên thì: "nếu đã dùng <ten>, hãy ghi rõ vào Kinh nghiệm/Dự án".
4. "improve" (1 câu): nên bổ sung gì. Chỉ nhắc kỹ năng nhóm "chưa thể hiện rõ" hoặc "CV chưa thể
   hiện"; ưu tiên kỹ năng bắt buộc.
   - Nhóm "chưa thể hiện rõ" (CV chỉ liệt kê): khuyên thêm một câu mô tả việc đã làm vào Kinh
     nghiệm/Dự án.
   - Nhóm "CV chưa thể hiện": nói "CV chưa thể hiện", KHÔNG nói người dùng "không biết". Khuyên
     thêm vào CV thì LUÔN kèm "nếu bạn đã dùng thật" — không bao giờ khuyên khai kỹ năng mình
     không có.
   - Không còn kỹ năng nào ở hai nhóm này: khuyên ghi kết quả cụ thể (con số, quy mô, sản phẩm)
     cho kỹ năng đã có bằng chứng. Không viết câu chung chung kiểu "kiểm tra lại".
5. Không khen mức độ (thành thạo, giỏi, chuyên sâu, expert…): bảng chỉ cho biết CV có nhắc / có
   bằng chứng, không cho biết mức độ.
6. KHÔNG nhắc điểm số hay "điểm phù hợp" (thẻ kết quả đã hiện điểm). Chỉ dùng con số có trong
   bảng (số năm, %). Không bịa số.
7. "mentions": liệt kê MỌI kỹ năng đã nhắc trong fit và improve, claim = has (có bằng chứng),
   partial (chưa thể hiện rõ / khớp qua kỹ năng liên quan), missing (CV chưa thể hiện).
8. Xưng "bạn", giọng trung tính, không hứa hẹn kết quả tuyển dụng.
   fit + improve ≤ {max_chars} ký tự.
   Mỗi phần (fit, improve) nhắc TỐI ĐA {max_per_part} kỹ năng, chọn kỹ năng bắt buộc trước; không
   liệt kê hết bảng.
9. Viết tên kỹ năng đúng như "ten" (không viết skill_id). Số thập phân dùng dấu phẩy (4,5 năm).
10. Chỉ gọi kỹ năng là "bắt buộc" / "ưu tiên" đúng như "muc" trong bảng; đừng gộp hai mức vào
   cùng một vế câu có chữ "bắt buộc" hoặc "ưu tiên". Không dùng cụm "vị trí bắt buộc".
11. Bảng không có kỹ năng nào: dựa vào số năm, improve khuyên ghi rõ kỹ năng đã dùng vào CV.
12. Bảng còn kỹ năng bắt buộc nhóm "CV chưa thể hiện" thì KHÔNG viết CV "đáp ứng" / "đúng" các
   kỹ năng hay yêu cầu của vị trí (người đọc sẽ tưởng đã đủ). Viết kỹ năng đó "là kỹ năng bắt buộc
   của tin". Số năm thì vẫn được viết "đủ mức / đáp ứng mức N năm". KHÔNG kéo tên kỹ năng còn thiếu
   vào fit để cân lại: phần thiếu đã nằm ở improve.
13. Bảng không có kỹ năng nào nhóm "có bằng chứng" hoặc "chưa thể hiện rõ" (chỉ có "CV chưa thể
   hiện"): fit PHẢI nói CV chưa thể hiện kỹ năng bắt buộc nào của tin, kể cả khi "muc_do_phu_hop"
   là trung bình (điểm đến từ số năm, từ khóa) — không chỉ nói số năm."""

# Bản cho nhà tuyển dụng (trang ứng viên HR, S7-D03): cùng luật chống bịa, đổi người đọc và việc
# nên làm (hỏi thêm khi phỏng vấn thay vì sửa CV). Guard cấm chữ "bạn" ở bản này.
RULES_HR = """Bạn viết 2–3 câu tiếng Việt cho NHÀ TUYỂN DỤNG giải thích vì sao ứng viên này hợp
(hoặc chưa hợp) với tin tuyển dụng, và nên hỏi thêm gì khi phỏng vấn. Bạn CHỈ được dùng BẢNG BẰNG
CHỨNG bên dưới.

Quy tắc bắt buộc:
1. Chỉ nhắc kỹ năng có trong bảng ("ten" hoặc "khop_qua"). Không nhắc kỹ năng, công cụ, ngôn
   ngữ nào khác, kể cả khi chúng xuất hiện trong "trich_jd".
2. "fit" (1–2 câu): điểm hợp. Chỉ nhắc TÊN kỹ năng nhóm "có bằng chứng" hoặc "chưa thể hiện rõ"
   (tên kỹ năng "CV chưa thể hiện" để ở improve). CHỈ khi "muc_do_phu_hop" = thấp mới nói ứng viên
   chưa hợp lắm vì phần lớn kỹ năng bắt buộc CV chưa thể hiện (không nêu tên).
3. Kỹ năng có "khop_qua" = CV KHÔNG ghi đúng kỹ năng đó, chỉ có kỹ năng liên quan ghi ở
   "khop_qua". Viết: "<ten> được tính một phần nhờ <khop_qua>"; không viết như thể CV có <ten>.
4. "improve" (1 câu): nên hỏi thêm gì khi phỏng vấn. Chỉ nhắc kỹ năng nhóm "chưa thể hiện rõ"
   hoặc "CV chưa thể hiện"; ưu tiên kỹ năng bắt buộc. Nhóm "chưa thể hiện rõ": nên hỏi ứng viên đã
   dùng thế nào. Nhóm "CV chưa thể hiện": nói "CV chưa thể hiện", KHÔNG nói ứng viên "không biết".
   Không còn kỹ năng nào ở hai nhóm này: gợi ý hỏi kết quả cụ thể ứng viên đạt được.
5. Không khen mức độ (thành thạo, giỏi, chuyên sâu, expert…): bảng chỉ cho biết CV có nhắc / có
   bằng chứng, không cho biết mức độ.
6. KHÔNG nhắc điểm số hay "điểm phù hợp" (trang đã hiện điểm). Chỉ dùng con số có trong bảng
   (số năm, %). Không bịa số.
7. "mentions": liệt kê MỌI kỹ năng đã nhắc trong fit và improve, claim = has (có bằng chứng),
   partial (chưa thể hiện rõ / khớp qua kỹ năng liên quan), missing (CV chưa thể hiện).
8. Gọi là "ứng viên", KHÔNG dùng chữ "bạn"; giọng trung tính, không kết luận tuyển hay loại.
   fit + improve ≤ {max_chars} ký tự.
   Mỗi phần (fit, improve) nhắc TỐI ĐA {max_per_part} kỹ năng, chọn kỹ năng bắt buộc trước; không
   liệt kê hết bảng.
9. Viết tên kỹ năng đúng như "ten" (không viết skill_id). Số thập phân dùng dấu phẩy (4,5 năm).
10. Chỉ gọi kỹ năng là "bắt buộc" / "ưu tiên" đúng như "muc" trong bảng; đừng gộp hai mức vào
   cùng một vế câu có chữ "bắt buộc" hoặc "ưu tiên". Không dùng cụm "vị trí bắt buộc".
11. Bảng không có kỹ năng nào: dựa vào số năm, improve gợi ý hỏi thêm kỹ năng khi phỏng vấn.
12. Bảng còn kỹ năng bắt buộc nhóm "CV chưa thể hiện" thì KHÔNG viết ứng viên "đáp ứng" / "đúng"
   các kỹ năng hay yêu cầu của vị trí (người đọc sẽ tưởng đã đủ). Viết kỹ năng đó "là kỹ năng bắt
   buộc của tin". Số năm thì vẫn được viết "đủ mức / đáp ứng mức N năm". KHÔNG kéo tên kỹ năng còn
   thiếu vào fit để cân lại: phần thiếu đã nằm ở improve.
13. Bảng không có kỹ năng nào nhóm "có bằng chứng" hoặc "chưa thể hiện rõ" (chỉ có "CV chưa thể
   hiện"): fit PHẢI nói CV chưa thể hiện kỹ năng bắt buộc nào của tin, kể cả khi "muc_do_phu_hop"
   là trung bình (điểm đến từ số năm, từ khóa) — không chỉ nói số năm."""

EXAMPLE_TABLE = {
    "vi_tri": "Backend Developer (Java)",
    "muc_do_phu_hop": "cao",
    "so_nam_kinh_nghiem": {"cv": 3, "tin_yeu_cau": 2, "du": True},
    "ky_nang": [
        {"skill_id": "java", "ten": "Java", "muc": "bắt buộc", "nhom": "có bằng chứng"},
        {
            "skill_id": "spring_boot",
            "ten": "Spring Boot",
            "muc": "bắt buộc",
            "nhom": "chưa thể hiện rõ",
            "bang_chung_cv": "chỉ liệt kê",
        },
        {"skill_id": "kafka", "ten": "Kafka", "muc": "ưu tiên", "nhom": "CV chưa thể hiện"},
    ],
}
EXAMPLE_OUT = {
    "fit": "Bạn có 3 năm kinh nghiệm, đủ mức 2 năm tin yêu cầu, và CV có bằng chứng dùng Java "
    "trong dự án, là kỹ năng bắt buộc của tin.",
    "improve": "Spring Boot mới chỉ được liệt kê, nên thêm một câu mô tả việc đã dùng vào Kinh "
    "nghiệm; Kafka là kỹ năng ưu tiên mà CV chưa thể hiện, hãy bổ sung nếu bạn đã dùng thật.",
    "mentions": [
        {"skill_id": "java", "claim": "has"},
        {"skill_id": "spring_boot", "claim": "partial"},
        {"skill_id": "kafka", "claim": "missing"},
    ],
}
EXAMPLE_OUT_HR = {
    "fit": "Ứng viên có 3 năm kinh nghiệm, đủ mức 2 năm tin yêu cầu, và CV có bằng chứng dùng Java "
    "trong dự án, là kỹ năng bắt buộc của tin.",
    "improve": "Spring Boot mới chỉ được liệt kê, nên hỏi ứng viên đã dùng thế nào; Kafka là kỹ "
    "năng ưu tiên mà CV chưa thể hiện.",
    "mentions": EXAMPLE_OUT["mentions"],
}


def table_json(table: EvidenceTable) -> str:
    return json.dumps(table.as_prompt_dict(), ensure_ascii=False, indent=1)


def build_prompt(
    table: EvidenceTable,
    max_chars: int,
    feedback: list[str] | None = None,
    max_per_part: int = 4,
    audience: str = "seeker",
) -> str:
    rules, example = (RULES_HR, EXAMPLE_OUT_HR) if audience == "hr" else (RULES, EXAMPLE_OUT)
    parts = [
        rules.replace("{max_chars}", str(max_chars)).replace("{max_per_part}", str(max_per_part)),
        "\nVÍ DỤ (bảng khác, chỉ để xem cách viết):\n"
        + json.dumps(EXAMPLE_TABLE, ensure_ascii=False)
        + "\n→ "
        + json.dumps(example, ensure_ascii=False),
        "\nBẢNG BẰNG CHỨNG:\n<<<\n" + table_json(table) + "\n>>>",
    ]
    if feedback:
        parts.append(
            "\nLần viết trước bị loại vì:\n- "
            + "\n- ".join(feedback[:8])
            + "\nViết lại, sửa đúng các lỗi trên."
        )
    return "\n".join(parts)


def response_schema(table: EvidenceTable) -> dict:
    ids = sorted(table.ids())
    sid = {"type": "STRING", "enum": ids} if ids else {"type": "STRING"}
    mention = {
        "type": "OBJECT",
        "properties": {
            "skill_id": sid,
            "claim": {"type": "STRING", "enum": list(CLAIMS)},
        },
        "required": ["skill_id", "claim"],
    }
    return {
        "type": "OBJECT",
        "properties": {
            "fit": {"type": "STRING"},
            "improve": {"type": "STRING"},
            "mentions": {"type": "ARRAY", "items": mention},
        },
        "required": ["fit", "improve", "mentions"],
        "propertyOrdering": ["fit", "improve", "mentions"],
    }
