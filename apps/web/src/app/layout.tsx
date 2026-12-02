import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { SiteHeader } from "@/components/site-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import "./globals.css";

// Inter có bộ ký tự tiếng Việt (subset "vietnamese"); Geist mặc định thì không.
const inter = Inter({
  variable: "--font-sans",
  subsets: ["latin", "vietnamese"],
});

export const metadata: Metadata = {
  title: { default: "JobMatch – Việc làm IT có giải thích", template: "%s · JobMatch" },
  description: "Tìm việc IT thật từ nhiều trang tuyển dụng, ghép CV với JD có giải thích.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="vi" className={`${inter.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        {/* S7-H05: phím Tab đầu tiên hiện link này để bỏ qua menu, đi thẳng tới nội dung trang. */}
        <a
          href="#noi-dung"
          className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-sm font-medium text-primary-foreground focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
        >
          Bỏ qua tới nội dung chính
        </a>
        <SiteHeader />
        {!isSupabaseConfigured && (
          <div className="mx-auto w-full max-w-6xl px-4 pt-3">
            <Alert>
              <AlertDescription>
                Chưa cấu hình Supabase: đăng ký/đăng nhập chưa hoạt động. Tạo file
                <code className="mx-1">apps/web/.env.local</code> theo <code>.env.example</code>.
              </AlertDescription>
            </Alert>
          </div>
        )}
        <main id="noi-dung" tabIndex={-1} className="flex flex-1 flex-col outline-none">
          {children}
        </main>
      </body>
    </html>
  );
}
