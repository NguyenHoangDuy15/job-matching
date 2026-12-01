import type { Metadata } from "next";
import { PageShell } from "@/components/home-cards";
import { HrJdForm } from "@/components/hr/hr-jd-form";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { requireAccess } from "@/lib/auth";
import type { TaxonomySkill } from "@/lib/cv-profile";
import { EMPTY_FORM } from "@/lib/hr/jd-parse";
import { createClient } from "@/lib/supabase/server";

export const metadata: Metadata = { title: "Tạo JD mới" };

type TaxonomyRow = { id: number; slug: string; name: string; aliases: string[] | null };

export default async function NewHrJobPage() {
  const session = await requireAccess("/hr/tin-tuyen-dung/moi");

  if (session.status === "pending_hr") {
    return (
      <PageShell title="Tạo JD mới">
        <Alert>
          <AlertTitle>Yêu cầu đang chờ duyệt</AlertTitle>
          <AlertDescription>
            Khi quản trị viên duyệt tài khoản nhà tuyển dụng, bạn sẽ có thể tạo và đăng JD cho công ty mình.
          </AlertDescription>
        </Alert>
      </PageShell>
    );
  }

  const api = (await createClient()).schema("api");
  const { data: rows } = await api
    .from("v_skills")
    .select("id, slug, name, aliases")
    .order("name")
    .returns<TaxonomyRow[]>();

  const taxonomy: TaxonomySkill[] = (rows ?? []).map((r) => ({
    id: r.id,
    slug: r.slug,
    name: r.name,
    aliases: r.aliases ?? [],
  }));

  return (
    <PageShell title="Tạo JD mới">
      <HrJdForm key="new" jobId={null} initialValues={EMPTY_FORM} initialStatus={null} taxonomy={taxonomy} />
    </PageShell>
  );
}
