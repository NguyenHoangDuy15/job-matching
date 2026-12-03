---
name: "UAT: lỗi matching / giải thích AI"
about: Lỗi xếp hạng, khớp kỹ năng, điểm số, khoảng cách kỹ năng hoặc giải thích AI ghi được trong buổi UAT
title: "[UAT] "
labels: ["uat", "matching"]
---

<!-- Không ghi email, họ tên, số điện thoại hay nội dung CV của người tham gia vào issue.
     Dùng mã người tham gia (P01, P02…) theo danh sách của người điều phối UAT. -->

**Mức độ:** cao / trung bình / thấp  <!-- xem docs/qa/uat_matching_triage.md -->
**Loại:** xếp hạng · khớp kỹ năng · đọc CV · điểm số · khoảng cách kỹ năng · giải thích AI · hiệu năng
**Buổi UAT:** 1 (22/12) / 2  ·  **Người tham gia:** P__  ·  **Giờ:** __:__

## Bước làm
1. Đăng nhập tài khoản của người tham gia
2. …
3. …

## Kết quả mong đợi

## Kết quả thật
<!-- Hạng mấy, tin nào, câu giải thích nào sai. Ảnh chụp màn hình nếu có (che thông tin cá nhân). -->

## Gói tái hiện
<!-- Người phụ trách matching dán vào đây đầu ra của:
     uv run python scripts/uat_repro.py find --email <email> --since "<giờ bắt đầu buổi>"
     uv run python scripts/uat_repro.py show <mã lượt chấm> --rerun
     (file data/uat/req_<id>.md — không có email, mã người dùng hay văn bản CV) -->

## Sửa xong
- [ ] Tái hiện được trên máy bằng `uat_repro.py show <id> --rerun`
- [ ] `uv run python scripts/regress_matching.py` PASS (thêm `--db` nếu sửa xếp hạng / trọng số)
- [ ] Người tham gia hoặc người điều phối xác nhận lại trên production
