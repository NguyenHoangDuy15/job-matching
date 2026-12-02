import type { Metadata } from "next";
import Link from "next/link";
import { PageShell } from "@/components/home-cards";
import { ComponentTip } from "@/components/match/component-tip";
import { getSession } from "@/lib/auth";
import { MAX_CVS } from "@/lib/cv-file";
import { GUIDE_ROLES, guideHref, guideRole, type GuideRole } from "@/lib/guide";
import { BASE_WEIGHTS, COMPONENT_INFO, COMPONENT_KEYS, SCORE_DISCLAIMER, TOP_N_OPTIONS, type ComponentKey } from "@/lib/match";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Hướng dẫn" };

// S8-H01 · US-34. Công khai. /huong-dan?vai-tro=nguoi-tim-viec|nha-tuyen-dung|quan-tri (mặc định theo vai trò
// đang đăng nhập). Số liệu lấy từ code để không lệch: trọng số BASE_WEIGHTS, MAX_CVS, TOP_N_OPTIONS. Quyền riêng tư
// và thời hạn lưu CV viết theo RLS app.cvs (0001), che PII (src/cvparser/redact.py), retention 0015 / 0039 / 0040.

type Step = { title: string; body: React.ReactNode; href?: string; link?: string };

const pct = (k: ComponentKey) => (BASE_WEIGHTS[k] > 0 ? `${Math.round(BASE_WEIGHTS[k] * 100)}%` : "không cộng điểm");
// Thành phần trọng số 0 (ranker-v1.2: M) vẫn tính và hiện kỹ năng khớp / thiếu, chỉ không cộng vào điểm.
const SCORED_KEYS = COMPONENT_KEYS.filter((k) => BASE_WEIGHTS[k] > 0);
const UNSCORED_KEYS = COMPONENT_KEYS.filter((k) => BASE_WEIGHTS[k] === 0);

const STEPS: Record<GuideRole, Step[]> = {
  "nguoi-tim-viec": [
    {
      title: "Xem việc làm, không cần đăng nhập",
      body: "Tìm theo chức danh, kỹ năng, công ty; lọc tỉnh, mức lương, hình thức, cấp bậc. Mỗi tin có link tới tin gốc.",
      href: "/viec-lam",
      link: "Mở Việc làm",
    },
    {
      title: "Đăng ký, rồi tải CV",
      body: `CV dạng PDF (có chữ chọn được, không phải ảnh chụp) hoặc DOCX, tối đa 5 MB. Mỗi tài khoản giữ tối đa ${MAX_CVS} CV, CV đầu tiên là CV chính.`,
      href: "/ho-so/tai-cv",
      link: "Tải CV",
    },
    {
      title: "Xác nhận hồ sơ kỹ năng",
      body: "Hệ thống đọc CV ra chức danh, số năm kinh nghiệm và kỹ năng kèm câu trích làm bằng chứng. Bạn sửa, xóa hoặc thêm kỹ năng rồi bấm Lưu hồ sơ: điểm sẽ sát hơn.",
      href: "/ho-so",
      link: "Mở Hồ sơ CV",
    },
    {
      title: "Việc phù hợp: Top N tin hợp với CV",
      body: `Chọn CV, số việc (${TOP_N_OPTIONS.join(" / ")}), tỉnh và hình thức làm việc. Mỗi việc có điểm, 4 thành phần điểm, kỹ năng khớp và kỹ năng còn thiếu.`,
      href: "/viec-phu-hop",
      link: "Mở Việc phù hợp",
    },
    {
      title: "Chấm độ khớp với một tin cụ thể",
      body: "Chọn một tin đang mở, dán nội dung JD, hoặc tải file JD. Báo cáo cho biết kỹ năng nào còn thiếu, kỹ năng nào CV chưa thể hiện rõ và nên sửa CV ở đâu.",
      href: "/cham-do-khop",
      link: "Mở Chấm độ khớp",
    },
    {
      title: "Lưu việc và theo dõi thị trường",
      body: "Bấm Lưu trên tin để xem lại ở Việc đã lưu. Kỹ năng hot cho biết kỹ năng nào đang được tuyển nhiều; Địa phương & lương cho biết tin và mức lương theo tỉnh.",
      href: "/ky-nang-hot",
      link: "Mở Kỹ năng hot",
    },
  ],
  "nha-tuyen-dung": [
    {
      title: "Đăng ký tài khoản nhà tuyển dụng",
      body: "Điền tên công ty, website, email công việc, chức vụ. Quản trị viên duyệt xong thì menu nhà tuyển dụng mới mở.",
      href: "/dang-ky-nha-tuyen-dung",
      link: "Đăng ký nhà tuyển dụng",
    },
    {
      title: "Tạo tin tuyển dụng",
      body: "Nhập nội dung hoặc tải file JD. Hệ thống phân tích JD ra kỹ năng bắt buộc / ưu tiên và số năm kinh nghiệm để bạn kiểm lại.",
      href: "/hr/tin-tuyen-dung/moi",
      link: "Tạo tin",
    },
    {
      title: "Tải lô CV ứng viên",
      body: "Chọn nhiều file PDF / DOCX hoặc một file ZIP cho một tin. Trang hiện tiến độ đọc từng CV.",
      href: "/hr/tin-tuyen-dung",
      link: "Mở Tin tuyển dụng",
    },
    {
      title: "Chấm & xếp hạng ứng viên",
      body: "Ứng viên được xếp theo điểm phù hợp với tin (cùng công thức 4 thành phần). Lọc theo số năm kinh nghiệm, kỹ năng bắt buộc, chọn Top 5 / 10 / 20.",
    },
    {
      title: "Xem chi tiết, đánh giá, xuất shortlist",
      body: "Mở một ứng viên để xem điểm từng thành phần, bằng chứng kỹ năng và CV gốc (link xem chỉ dùng được 5 phút). Đặt trạng thái Mới / Shortlist / Loại, ghi chú nội bộ, rồi xuất shortlist ra XLSX hoặc CSV.",
    },
    {
      title: "Giữ lại CV khi cần",
      body: "CV ứng viên bạn tải lên tự xóa sau 30 ngày. Bật Giữ lại ở trang ứng viên để hệ thống không tự xóa CV đó.",
    },
  ],
  "quan-tri": [
    {
      title: "Duyệt yêu cầu nhà tuyển dụng",
      body: "Xem thông tin công ty và người đăng ký, rồi Duyệt hoặc Từ chối (có ô ghi chú gửi kèm). Duyệt xong tài khoản đó mới dùng được các trang nhà tuyển dụng.",
      href: "/admin/yeu-cau-hr",
      link: "Mở Yêu cầu HR",
    },
    {
      title: "Theo dõi lịch sử crawl",
      body: "Xem mỗi lượt thu thập lấy được bao nhiêu tin, lỗi ở đâu, để biết kho tin có đang được cập nhật không.",
      href: "/admin/crawl-runs",
      link: "Mở Lịch sử crawl",
    },
  ],
};

const FAQ: { q: string; a: React.ReactNode }[] = [
  {
    q: "Ai xem được CV của tôi?",
    a: (
      <>
        Chỉ bạn. CV bạn tự tải không hiện cho nhà tuyển dụng hay người dùng khác: nhà tuyển dụng chỉ xem được CV do chính
        công ty họ tải lên cho tin của họ. Hệ thống dùng CV của bạn để chấm điểm việc phù hợp, không gửi CV đi ứng tuyển
        thay bạn.
      </>
    ),
  },
  {
    q: "Hệ thống lưu những gì từ CV?",
    a: (
      <>
        File gốc (trong kho lưu trữ riêng, chỉ bạn tải về được khi đã đăng nhập), văn bản CV đã che thông tin cá nhân, và
        hồ sơ kỹ năng đọc ra (kỹ năng, câu trích làm bằng chứng, chức danh, số năm kinh nghiệm). Phần che gồm họ tên,
        email, số điện thoại, địa chỉ, ngày sinh, số giấy tờ, link trang cá nhân, giới tính và tình trạng hôn nhân. Chỉ
        văn bản đã che được dùng để chấm điểm.
      </>
    ),
  },
  {
    q: "CV của tôi được lưu bao lâu? Xóa thế nào?",
    a: (
      <>
        Theo điều khoản bạn đồng ý khi tải CV, CV được giữ để chấm điểm cho tới khi bạn xóa. Vào{" "}
        <Link href="/ho-so" className="underline underline-offset-2">
          Hồ sơ CV
        </Link>{" "}
        → Xóa: file gốc và mọi kỹ năng đọc từ CV đó bị xóa vĩnh viễn, không khôi phục được. Cột &quot;Hạn lưu&quot; trong
        Hồ sơ CV là mốc 30 ngày kể từ lúc tải; hiện hệ thống chưa tự xóa CV người tìm việc khi qua mốc này, nên hãy tự xóa
        CV không còn dùng.
      </>
    ),
  },
  {
    q: "CV ứng viên do nhà tuyển dụng tải lên được lưu bao lâu?",
    a: "30 ngày kể từ lúc tải, rồi hệ thống tự xóa cả file gốc và hồ sơ CV. Nhà tuyển dụng có thể bật Giữ lại cho từng CV cần giữ lâu hơn.",
  },
  {
    q: "Điểm phù hợp có phải khả năng tôi trúng tuyển không?",
    a: `Không. ${SCORE_DISCLAIMER} Điểm cho biết CV và tin giống nhau tới đâu về từ khóa, kỹ năng, nội dung và số năm kinh nghiệm; nhà tuyển dụng còn xét nhiều thứ khác.`,
  },
  {
    q: "Vì sao có thành phần ghi \"không áp dụng\"?",
    a: "Khi một thành phần không xác định được (ví dụ tin không ghi số năm kinh nghiệm), hệ thống bỏ thành phần đó và chia lại trọng số cho các thành phần còn lại, nên tổng trọng số vẫn là 100%.",
  },
  {
    q: "Tôi có kỹ năng đó mà hệ thống ghi \"chưa thể hiện rõ\"?",
    a: "CV chỉ liệt kê tên kỹ năng (ví dụ ở mục Kỹ năng) mà không có câu nào trong Kinh nghiệm / Dự án cho thấy bạn đã dùng nó. Thêm một câu mô tả việc bạn đã làm với kỹ năng đó, hoặc xác nhận lại ở Hồ sơ CV.",
  },
  {
    q: "Đoạn giải thích AI viết dựa trên gì? Có gửi CV cho AI không?",
    a: (
      <>
        Đoạn &quot;Vì sao việc này hợp với bạn&quot; được viết chỉ từ bảng kỹ năng của kết quả: tên kỹ năng tin yêu cầu,
        CV có bằng chứng / chỉ liệt kê / chưa thể hiện, số năm kinh nghiệm và điểm. Không gửi file CV hay câu trích trong
        CV cho AI. Trước khi hiện, hệ thống kiểm tra mọi kỹ năng được nhắc đều có trong bảng; câu không đạt bị thay bằng
        bản tóm tắt tự động. Thấy sai, bấm &quot;Giải thích này sai&quot; để nhóm sửa.
      </>
    ),
  },
  {
    q: "Tin tuyển dụng lấy từ đâu?",
    a: "Hệ thống thu thập tin IT từ các trang tuyển dụng công khai, gộp tin trùng, và luôn giữ link tới tin gốc. Bạn ứng tuyển ở trang gốc của tin.",
  },
];

export default async function GuidePage({ searchParams }: PageProps<"/huong-dan">) {
  const session = await getSession();
  const fallback = guideRole(undefined, session);
  const role = guideRole((await searchParams)["vai-tro"], session);
  const steps = STEPS[role];

  return (
    <PageShell title="Hướng dẫn">
      <p className="max-w-3xl text-sm text-muted-foreground">
        Cách dùng JobMatch theo vai trò, cách tính điểm phù hợp, và câu trả lời về quyền riêng tư, thời hạn lưu CV.
      </p>
      <nav aria-label="Mục trong trang" className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <a href="#vai-tro" className="underline underline-offset-2">
          Theo vai trò
        </a>
        <a href="#diem" className="underline underline-offset-2">
          Điểm phù hợp tính thế nào
        </a>
        <a href="#hoi-dap" className="underline underline-offset-2">
          Câu hỏi thường gặp
        </a>
      </nav>

      <section id="vai-tro" aria-labelledby="vai-tro-title" className="grid scroll-mt-4 gap-4">
        <h2 id="vai-tro-title" className="text-lg font-semibold">
          Hướng dẫn theo vai trò
        </h2>
        <nav aria-label="Chọn vai trò" className="flex flex-wrap gap-1 border-b-2 border-foreground/80">
          {GUIDE_ROLES.map((r) => (
            <Link
              key={r.id}
              href={guideHref(r.id, fallback)}
              aria-current={r.id === role ? "page" : undefined}
              className={cn(
                "-mb-0.5 rounded-t-md border border-b-0 px-3 py-1.5 text-sm",
                r.id === role ? "border-foreground bg-foreground font-medium text-background" : "bg-muted/50 hover:bg-muted",
              )}
            >
              {r.label}
              {r.id === fallback && session && <span className="sr-only"> (vai trò của bạn)</span>}
            </Link>
          ))}
        </nav>
        {role === "nguoi-tim-viec" && !session && (
          <p className="text-sm text-muted-foreground">
            Việc làm, Kỹ năng hot và Địa phương & lương xem được không cần tài khoản. Các bước từ tải CV trở đi cần{" "}
            <Link href="/dang-ky" className="underline underline-offset-2">
              đăng ký
            </Link>{" "}
            tài khoản người tìm việc.
          </p>
        )}
        <ol className="grid gap-3 md:grid-cols-2">
          {steps.map((s, i) => (
            <li key={s.title} className="grid grid-cols-[2rem_minmax(0,1fr)] gap-x-3 rounded-lg border p-4">
              <span
                aria-hidden
                className="flex size-7 items-center justify-center rounded-full bg-primary text-sm font-semibold text-primary-foreground"
              >
                {i + 1}
              </span>
              <div className="grid content-start gap-1">
                <h3 className="font-medium">{s.title}</h3>
                <p className="text-sm text-muted-foreground">{s.body}</p>
                {s.href && (
                  <Link href={s.href} className="w-fit text-sm font-medium text-primary underline-offset-2 hover:underline">
                    {s.link} →
                  </Link>
                )}
              </div>
            </li>
          ))}
        </ol>
      </section>

      <section id="diem" aria-labelledby="diem-title" className="grid scroll-mt-4 gap-4">
        <h2 id="diem-title" className="text-lg font-semibold">
          Điểm phù hợp tính thế nào
        </h2>
        <p className="w-fit max-w-full rounded-lg bg-foreground px-3 py-2 text-sm font-medium wrap-break-word text-background">
          Điểm = 100 × ({SCORED_KEYS.map((k) => `${BASE_WEIGHTS[k].toLocaleString("vi-VN")} × ${k}`).join(" + ")})
        </p>
        {UNSCORED_KEYS.length > 0 && (
          <p className="max-w-3xl text-sm text-muted-foreground">
            {UNSCORED_KEYS.map((k) => `${k} (${COMPONENT_INFO[k].label.toLowerCase()})`).join(", ")} vẫn được tính để hiện
            kỹ năng khớp và còn thiếu, nhưng không cộng vào điểm: đánh giá trên tập nhãn cho thấy bỏ thành phần này khỏi điểm
            thì xếp hạng sát nhận định của người hơn.
          </p>
        )}
        <p className="max-w-3xl text-sm text-muted-foreground">
          Mỗi thành phần là một số từ 0 đến 1. Cùng công thức này dùng cho Việc phù hợp, Chấm độ khớp và xếp hạng ứng viên
          của nhà tuyển dụng. Trên thẻ kết quả, bấm nút ⓘ cạnh tên thành phần để xem lại giải thích.
        </p>
        <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {COMPONENT_KEYS.map((k) => (
            <div key={k} className="grid content-start gap-1 rounded-lg border p-4">
              <dt className="flex items-center gap-1.5 font-medium">
                <span>
                  {k} · {COMPONENT_INFO[k].label}
                </span>
                <ComponentTip k={k} />
                <span className="ml-auto rounded-full bg-muted px-2 text-xs tabular-nums">{pct(k)}</span>
              </dt>
              <dd className="m-0 text-sm text-muted-foreground">{COMPONENT_INFO[k].meaning}.</dd>
            </div>
          ))}
        </dl>
        <p className="max-w-3xl rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-950 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-100">
          {SCORE_DISCLAIMER}
        </p>
      </section>

      <section id="hoi-dap" aria-labelledby="hoi-dap-title" className="grid scroll-mt-4 gap-3">
        <h2 id="hoi-dap-title" className="text-lg font-semibold">
          Câu hỏi thường gặp
        </h2>
        <div className="grid max-w-3xl divide-y rounded-lg border">
          {FAQ.map((f) => (
            <details key={f.q} className="group px-4 py-3">
              <summary className="cursor-pointer font-medium marker:text-muted-foreground">{f.q}</summary>
              <div className="mt-2 text-sm text-muted-foreground">{f.a}</div>
            </details>
          ))}
        </div>
      </section>
    </PageShell>
  );
}
