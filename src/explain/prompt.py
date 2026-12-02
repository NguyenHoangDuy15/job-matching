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
2. "fit" (1–2 câu): điểm hợp. Chỉ nhắc kỹ năng nhóm "có bằng chứng" hoặc "chưa rõ".
   Kỹ năng "khop_qua" thì nói rõ là khớp qua kỹ năng liên quan, không nói CV có đúng kỹ năng đó.
3. "improve" (1 câu): nên bổ sung gì. Chỉ nhắc kỹ năng nhóm "chưa rõ" hoặc "CV chưa thể hiện";
   ưu tiên kỹ năng bắt buộc. Nhóm "chưa rõ": khuyên ghi rõ vào Kinh nghiệm/Dự án.
   Nhóm "CV chưa thể hiện": nói "CV chưa thể hiện", KHÔNG nói người dùng "không biết".
4. Không khen mức độ (thành thạo, giỏi, chuyên sâu, expert…): bảng chỉ cho biết CV có nhắc / có
   bằng chứng, không cho biết mức độ.
5. Chỉ dùng con số có trong bảng (điểm, số năm, %). Không bịa số.
6. "mentions": liệt kê MỌI kỹ năng đã nhắc trong fit và improve, claim = has (có bằng chứng),
   partial (chưa rõ / khớp qua kỹ năng liên quan), missing (CV chưa thể hiện).
7. Xưng "bạn", giọng trung tính, không hứa hẹn kết quả tuyển dụng.
   fit + improve ≤ {max_chars} ký tự.
   Mỗi phần (fit, improve) nhắc TỐI ĐA {max_per_part} kỹ năng, chọn kỹ năng bắt buộc trước; không
   liệt kê hết bảng.
8. Viết tên kỹ năng đúng như "ten" (không viết skill_id). Số thập phân dùng dấu phẩy (4,5 năm).
9. Chỉ gọi kỹ năng là "bắt buộc" / "ưu tiên" đúng như "muc" trong bảng; đừng gộp hai mức vào
   cùng một vế câu có chữ "bắt buộc" hoặc "ưu tiên".
10. Bảng không có kỹ năng nào: dựa vào số năm và điểm, improve khuyên bổ sung kỹ năng vào CV."""

# Bản cho nhà tuyển dụng (trang ứng viên HR, S7-D03): cùng luật chống bịa, đổi người đọc và việc
# nên làm (hỏi thêm khi phỏng vấn thay vì sửa CV). Guard cấm chữ "bạn" ở bản này.
RULES_HR = (
    RULES.replace(
        "Bạn viết 2–3 câu tiếng Việt giải thích cho NGƯỜI TÌM VIỆC vì sao tin tuyển dụng này hợp\n"
        "(hoặc chưa hợp) với CV của họ, và nên bổ sung gì.",
        "Bạn viết 2–3 câu tiếng Việt cho NHÀ TUYỂN DỤNG giải thích vì sao ứng viên này hợp (hoặc\n"
        "chưa hợp) với tin tuyển dụng, và nên hỏi thêm gì khi phỏng vấn.",
    )
    .replace(
        '"improve" (1 câu): nên bổ sung gì.', '"improve" (1 câu): nên hỏi thêm gì khi phỏng vấn.'
    )
    .replace(
        'Nhóm "chưa rõ": khuyên ghi rõ vào Kinh nghiệm/Dự án.',
        'Nhóm "chưa rõ": nên hỏi ứng viên đã dùng thế nào.',
    )
    .replace('KHÔNG nói người dùng "không biết".', 'KHÔNG nói ứng viên "không biết".')
    .replace(
        '7. Xưng "bạn", giọng trung tính, không hứa hẹn kết quả tuyển dụng.',
        '7. Gọi là "ứng viên", KHÔNG dùng chữ "bạn"; giọng trung tính, không kết luận tuyển '
        "hay loại.",
    )
    .replace(
        "improve khuyên bổ sung kỹ năng vào CV.", "improve khuyên hỏi thêm kỹ năng khi phỏng vấn."
    )
)

EXAMPLE_TABLE = {
    "vi_tri": "Backend Developer (Java)",
    "diem_phu_hop": 78,
    "so_nam_kinh_nghiem": {"cv": 3, "tin_yeu_cau": 2, "du": True},
    "ky_nang": [
        {"skill_id": "java", "ten": "Java", "muc": "bắt buộc", "nhom": "có bằng chứng"},
        {
            "skill_id": "spring_boot",
            "ten": "Spring Boot",
            "muc": "bắt buộc",
            "nhom": "chưa rõ",
            "bang_chung_cv": "chỉ liệt kê",
        },
        {"skill_id": "kafka", "ten": "Kafka", "muc": "ưu tiên", "nhom": "CV chưa thể hiện"},
    ],
}
EXAMPLE_OUT = {
    "fit": "Bạn có 3 năm kinh nghiệm, đủ mức 2 năm tin yêu cầu, và CV có bằng chứng dùng Java "
    "trong dự án, đúng kỹ năng bắt buộc chính của vị trí.",
    "improve": "Spring Boot mới chỉ được liệt kê, nên thêm một câu mô tả việc đã dùng vào Kinh "
    "nghiệm; Kafka là kỹ năng ưu tiên mà CV chưa thể hiện.",
    "mentions": [
        {"skill_id": "java", "claim": "has"},
        {"skill_id": "spring_boot", "claim": "partial"},
        {"skill_id": "kafka", "claim": "missing"},
    ],
}
EXAMPLE_OUT_HR = {
    "fit": "Ứng viên có 3 năm kinh nghiệm, đủ mức 2 năm tin yêu cầu, và CV có bằng chứng dùng Java "
    "trong dự án, đúng kỹ năng bắt buộc chính của vị trí.",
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
