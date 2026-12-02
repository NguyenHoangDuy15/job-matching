# S7-H05 · Lighthouse mobile, bàn phím và nhãn form (US-35)

DoD: Accessibility ≥ 90, Performance ≥ 80 (Lighthouse mobile).

Ngày đo: 02/12/2026. Bản build production chạy máy local (`next build` + `next start`, cổng 3100), dữ liệu Supabase thật.
Lighthouse 13.6.0, chế độ mobile mặc định (giả lập điện thoại, mạng 4G chậm, CPU chậm 4 lần), Chrome headless.

## Kết quả sau khi sửa

| Trang | Performance | Accessibility | Best practices | LCP | TBT | CLS |
|---|---|---|---|---|---|---|
| `/` (khách) | 99 | 100 | 100 | 0,8 s | 120 ms | 0 |
| `/viec-lam` | 87 | 100 | 100 | 3,3 s | 270 ms | 0 |
| `/viec-lam/[id]` | 90 | 100 | 100 | 3,4 s | 170 ms | 0 |
| `/ky-nang-hot` | 97 | 100 | 100 | 0,9 s | 190 ms | 0 |
| `/ky-nang-hot?ky-nang=python` | 98 | 100 | 100 | 0,8 s | 180 ms | 0 |
| `/dia-phuong-luong` | 97 | 100 | 100 | 0,8 s | 190 ms | 0 |
| `/dia-phuong-luong?tinh=1` | 97 | 100 | 100 | 1,3 s | 200 ms | 0 |
| `/dang-nhap` | 99 | 100 | 100 | 0,8 s | 120 ms | 0 |
| `/dang-ky` | 100 | 100 | 100 | 0,8 s | 90 ms | 0 |

Trang cần đăng nhập người tìm việc (Việc phù hợp, Chấm độ khớp, Hồ sơ CV, Xác nhận kỹ năng, Tải CV) không chạy được
Lighthouse khi chưa đăng nhập. Mình đo Accessibility các component của chúng trên trang tạm dùng dữ liệu mẫu (đã xóa):
cả 6 màn đều đạt 100 sau khi sửa. Performance của các trang này chưa đo.

`/viec-lam` và chi tiết tin có LCP ~3,3 s vì trang chờ truy vấn Supabase ở server rồi mới trả HTML. Vẫn trên ngưỡng 80.

## Đã sửa

| Lỗi | Ở đâu | Sửa |
|---|---|---|
| Tương phản 4,34 < 4,5: chữ xám trên nền dòng đang chọn (`bg-muted`) | Kỹ năng hot, Địa phương & lương | Nền dòng chọn nhạt hơn (`bg-muted/50`) + viền mảnh (`ring-1 ring-border`) |
| Tương phản 4,36: chip "kỹ năng còn thiếu" chữ đỏ trên nền hồng | Thẻ Việc phù hợp, báo cáo Chấm độ khớp | Chữ `red-700` (≈ 5,9) |
| Nút tắt khi dùng dữ liệu mẫu là `<span>` mờ, không báo là đang tắt | Thẻ Việc phù hợp, báo cáo Chấm độ khớp | `aria-disabled="true"` |
| Không có link bỏ qua menu: người dùng bàn phím phải Tab qua cả menu ở mọi trang | Mọi trang | Link "Bỏ qua tới nội dung chính" hiện ở lần nhấn Tab đầu, nhảy tới `<main id="noi-dung">` |
| Tab "Chọn tin / Dán JD / Tải file JD" có `role="tab"` nhưng không đi được bằng mũi tên, cả 3 tab đều nằm trong thứ tự Tab | Chấm độ khớp | Mẫu tab WAI-ARIA: ←/→/Home/End chuyển tab, chỉ tab đang chọn nhận Tab |
| Ô chọn file ẩn vẫn nhận Tab (điểm dừng vô hình, không có vòng focus) cạnh nút "Chọn file" | Chấm độ khớp, tab Tải file JD | `tabIndex={-1}` cho ô ẩn |

## Kiểm bàn phím (không cần sửa)

- `/viec-lam`: thứ tự Tab là link bỏ qua → logo → menu → Đăng nhập/Đăng ký → ô từ khóa → Tìm → bộ lọc. Phần tử nào cũng có vòng focus.
- Ô chọn tỉnh ở Việc phù hợp là `<button aria-expanded>`, Esc đóng được.
- Biểu đồ xu hướng Kỹ năng hot nhận Tab, mũi tên xem từng tuần.
- Trang Tải CV: ô chọn tệp nhận Tab, vùng kéo thả hiện vòng focus (`focus-within`).
- Nhãn form: Lighthouse không báo thiếu nhãn ở trang nào đã đo (`label`, `select-name`, `button-name`, `link-name` đều đạt).

## Chưa làm / để nhóm xem

- Trang HR (`/hr/...`) và Admin chưa đo.
- `components/hr/hr-batch-upload.tsx` (Tùng) có ô `<input type="file">` ẩn cạnh nút chọn file, giống lỗi đã sửa ở Chấm độ khớp: nên thêm `tabIndex={-1}`.

## Cách đo lại

```
cd apps/web && npm run build && npm run start -- -p 3100
npx lighthouse http://localhost:3100/viec-lam --only-categories=performance,accessibility,best-practices --view
```
