"""S8-D05 (#606): tài khoản demo 3 vai trò + dữ liệu demo trên production.

    uv run --with bcrypt python scripts/demo_accounts.py create   # tạo / bổ sung (chạy lại được)
    uv run --with bcrypt python scripts/demo_accounts.py check    # đăng nhập thử, tóm tắt dữ liệu

Cần trong .env: DATABASE_URL (role postgres), SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY.
API đọc CV / so khớp: biến CV_API_URL (mặc định Render production).

Tài khoản (email @example.com: tên miền dành cho ví dụ, không có hộp thư thật):
  demo.seeker@example.com  Người tìm việc: 2 CV mẫu (Backend chính, Data) đã đọc + xác nhận, 1 lượt
                           Top 10, 2 việc đã lưu
  demo.hr@example.com      HR "Công ty Demo JobMatch" (admin demo duyệt như thật): 1 JD Backend
                           đã đăng, 1 lô 10 CV ứng viên đã đọc, đã chấm xếp hạng
  demo.admin@example.com   Admin

Cách làm, đi đúng đường người dùng thật (web): chỉ phần tạo tài khoản ghi thẳng auth.users bằng SQL
(dự án bật xác nhận email; đăng ký qua API sẽ gửi mail tới địa chỉ không có thật và bị trả lại),
mật khẩu băm bcrypt như Supabase Auth. Mọi bước khác gọi đúng RPC / API mà web gọi, bằng JWT của
chính tài khoản demo: tải file lên Storage → api.register_cv → POST /cv/parse →
api.confirm_cv_profile; HR: api.admin_review_hr_request (admin demo duyệt) → POST /jd/parse →
api.hr_save_job → api.hr_create_cv_batch → api.hr_register_batch_cv →
POST /hr/cv-batches/{id}/process → POST /match/hr-rank.

CV mẫu: tests/fixtures/cv/samples (hồ sơ hư cấu, không phải người thật).
Mật khẩu: sinh ngẫu nhiên lần đầu, lưu ở data/handover/demo_accounts.json (data/ không lên git) và
bản đọc được data/handover/demo_accounts.md để bàn giao. Không in mật khẩu ra màn hình.
"""

import argparse
import hashlib
import json
import os
import secrets
import string
import sys
import time
import uuid
from pathlib import Path

import httpx
import psycopg

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "tests" / "fixtures" / "cv" / "samples"
HANDOVER = ROOT / "data" / "handover"
STATE = HANDOVER / "demo_accounts.json"
CV_API_DEFAULT = "https://jobmatch-cv-api.onrender.com"
MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

COMPANY = "Công ty Demo JobMatch"
ACCOUNTS = {
    "seeker": {"email": "demo.seeker@example.com", "full_name": "Demo Người tìm việc"},
    "hr": {
        "email": "demo.hr@example.com",
        "full_name": "Demo Nhà tuyển dụng",
        "meta": {
            "requested_role": "hr",
            "company_name": COMPANY,
            "website": "https://example.com",
            "work_email": "demo.hr@example.com",
            "position": "Trưởng nhóm tuyển dụng",
        },
    },
    "admin": {"email": "demo.admin@example.com", "full_name": "Demo Quản trị"},
}
SEEKER_CVS = ["cv01.pdf", "cv06.pdf"]  # Lập trình viên Backend (CV chính), Kỹ sư Dữ liệu
HR_CVS = [
    "cv01.pdf",
    "cv02.pdf",
    "cv03.pdf",
    "cv04.pdf",
    "cv05.pdf",
    "cv06.pdf",
    "cv07.pdf",
    "cv08.docx",
    "cv09.docx",
    "cv10.docx",
]
HR_JOB = {
    "title": "Backend Developer (Java / Spring Boot)",
    "description": (
        "Công ty Demo JobMatch phát triển nền tảng đặt lịch và thanh toán cho chuỗi phòng khám.\n"
        "- Thiết kế và phát triển REST API cho hệ thống đặt lịch, 50.000 người dùng mỗi ngày\n"
        "- Tối ưu truy vấn cơ sở dữ liệu, viết test tự động, tham gia review code"
    ),
    "requirements": (
        "- Tối thiểu 2 năm kinh nghiệm lập trình backend với Java, Spring Boot\n"
        "- Thành thạo SQL, PostgreSQL; hiểu REST API, Git\n"
        "- Có kinh nghiệm Docker, viết unit test"
    ),
    "preferred": ("- Có kinh nghiệm Kafka, Redis, AWS\n- Biết CI/CD (GitHub Actions)"),
    "benefits": "- Lương 20–30 triệu, thưởng tháng 13\n- Làm hybrid 3 ngày tại văn phòng Hà Nội",
    "years_exp_min": 2,
    "seniority": "middle",
    "work_mode": "hybrid",
    "job_family_id": 1,
}


# ---------------------------------------------------------------------------------- tiện ích
def load_env() -> dict[str, str]:
    env = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    env.update({k: v for k, v in os.environ.items() if k in env or k == "CV_API_URL"})
    return env


def step(msg: str) -> None:
    print(f"· {msg}", flush=True)


def new_password() -> str:
    alphabet = string.ascii_letters + string.digits
    core = "".join(secrets.choice(alphabet) for _ in range(14))
    return f"Demo-{core}-26"


def bcrypt_hash(password: str) -> str:
    import bcrypt  # uv run --with bcrypt (không thêm vào phụ thuộc của dự án)

    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=10, prefix=b"2a")).decode()


def read_state() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def write_state(state: dict) -> None:
    HANDOVER.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(STATE, 0o600)


class ApiError(RuntimeError):
    pass


class Session:
    """Một người dùng demo: đăng nhập Supabase Auth, RPC / view schema api, Storage, API Python."""

    def __init__(self, env: dict, http: httpx.Client, email: str, password: str) -> None:
        self.env, self.h = env, http
        self.url, self.key = env["SUPABASE_URL"].rstrip("/"), env["SUPABASE_PUBLISHABLE_KEY"]
        self.api = env.get("CV_API_URL", CV_API_DEFAULT).rstrip("/")
        self.email, self.password = email, password
        self.login()

    def login(self) -> None:
        r = self.h.post(
            f"{self.url}/auth/v1/token",
            params={"grant_type": "password"},
            headers={"apikey": self.key},
            json={"email": self.email, "password": self.password},
        )
        if r.status_code != 200:
            raise ApiError(f"đăng nhập {self.email} lỗi HTTP {r.status_code}")
        body = r.json()
        self.token, self.uid = body["access_token"], body["user"]["id"]

    @property
    def auth(self) -> dict:
        return {"apikey": self.key, "Authorization": f"Bearer {self.token}"}

    def rpc(self, name: str, params: dict):
        r = self.h.post(
            f"{self.url}/rest/v1/rpc/{name}",
            json=params,
            headers={**self.auth, "Content-Profile": "api", "Accept-Profile": "api"},
        )
        if r.status_code >= 400:
            raise ApiError(f"rpc {name}: HTTP {r.status_code} {r.text[:200]}")
        return r.json() if r.content else None

    def select(self, view: str, params: dict) -> list[dict]:
        r = self.h.get(
            f"{self.url}/rest/v1/{view}",
            params=params,
            headers={**self.auth, "Accept-Profile": "api"},
        )
        if r.status_code >= 400:
            raise ApiError(f"select {view}: HTTP {r.status_code} {r.text[:200]}")
        return r.json()

    def upload(self, path: str, data: bytes, mime: str) -> None:
        r = self.h.post(
            f"{self.url}/storage/v1/object/cvs/{path}",
            content=data,
            headers={**self.auth, "Content-Type": mime, "x-upsert": "false"},
        )
        if r.status_code >= 400:
            raise ApiError(f"upload {path}: HTTP {r.status_code} {r.text[:200]}")

    def call(self, path: str, body: dict, timeout: float = 180.0) -> dict:
        """API Python (Render). Gói Free ngủ khi rảnh: lần đầu có thể mất tới ~1 phút."""
        for attempt in range(3):
            try:
                r = self.h.post(
                    f"{self.api}{path}",
                    json=body,
                    timeout=timeout,
                    headers={"Authorization": f"Bearer {self.token}"},
                )
            except httpx.TimeoutException:
                step(f"  {path} quá thời gian, thử lại ({attempt + 1}/3)")
                continue
            if r.status_code in (502, 503, 504):
                step(f"  {path} HTTP {r.status_code} (máy chủ đang thức dậy), thử lại")
                time.sleep(10)
                continue
            if r.status_code >= 400:
                raise ApiError(f"POST {path}: HTTP {r.status_code} {r.text[:300]}")
            return r.json()
        raise ApiError(f"POST {path}: không phản hồi sau 3 lần")


# ------------------------------------------------------------------------------ tài khoản (SQL)
def ensure_users(env: dict, state: dict) -> dict:
    """Tạo người dùng đã xác nhận email trong auth.users (trigger app.handle_new_user tạo hồ sơ);
    đã có thì đặt lại mật khẩu theo state. Admin: đổi role bằng SQL (chưa có admin để duyệt)."""
    accounts = state.setdefault("accounts", {})
    with psycopg.connect(env["DATABASE_URL"], autocommit=True) as db:
        for role, spec in ACCOUNTS.items():
            acc = accounts.setdefault(role, {"email": spec["email"]})
            acc.setdefault("password", new_password())
            pw_hash = bcrypt_hash(acc["password"])
            meta = {"full_name": spec["full_name"], **spec.get("meta", {})}
            row = db.execute(
                "select id from auth.users where lower(email) = lower(%s)", (spec["email"],)
            ).fetchone()
            if row:
                uid = row[0]
                db.execute(
                    "update auth.users set encrypted_password = %s, updated_at = now(), "
                    "email_confirmed_at = coalesce(email_confirmed_at, now()) where id = %s",
                    (pw_hash, uid),
                )
                step(f"{role}: đã có tài khoản, đặt lại mật khẩu theo bàn giao")
            else:
                uid = uuid.uuid4()
                with db.transaction():
                    db.execute(
                        """insert into auth.users (instance_id, id, aud, role, email,
                             encrypted_password, email_confirmed_at, raw_app_meta_data,
                             raw_user_meta_data, created_at, updated_at, confirmation_token,
                             recovery_token, email_change_token_new, email_change)
                           values ('00000000-0000-0000-0000-000000000000', %s, 'authenticated',
                             'authenticated', %s, %s, now(),
                             '{"provider":"email","providers":["email"]}', %s, now(), now(),
                             '', '', '', '')""",
                        (uid, spec["email"], pw_hash, json.dumps(meta, ensure_ascii=False)),
                    )
                    db.execute(
                        """insert into auth.identities (id, provider_id, user_id, identity_data,
                             provider, last_sign_in_at, created_at, updated_at)
                           values (gen_random_uuid(), %s, %s, %s, 'email', now(), now(), now())""",
                        (
                            str(uid),
                            uid,
                            json.dumps(
                                {"sub": str(uid), "email": spec["email"], "email_verified": True}
                            ),
                        ),
                    )
                step(f"{role}: tạo tài khoản {spec['email']}")
            acc["user_id"] = str(uid)
        admin = accounts["admin"]["user_id"]
        db.execute(
            "update app.profiles set role = 'admin', status = 'active', org_id = null, "
            "updated_at = now() where user_id = %s and role <> 'admin'",
            (admin,),
        )
    write_state(state)
    return accounts


# ------------------------------------------------------------------------- dữ liệu người tìm việc
def terms_version(s: Session) -> str:
    rows = s.select("v_cv_terms_current", {"select": "version"})
    if not rows:
        raise ApiError("chưa có điều khoản CV hiệu lực (api.v_cv_terms_current)")
    return rows[0]["version"]


def seeker_data(s: Session, state: dict) -> None:
    mine = {
        r["original_name"]: r
        for r in s.select(
            "v_my_cvs", {"select": "id,original_name,parse_status,profile_confirmed_at,is_primary"}
        )
    }
    version = terms_version(s)
    for i, name in enumerate(SEEKER_CVS):
        label = f"CV mẫu {name.split('.')[0]}.{name.split('.')[1]}"
        cv = mine.get(label)
        if cv is None:
            data, ext = (SAMPLES / name).read_bytes(), name.rsplit(".", 1)[1]
            cv_id = str(uuid.uuid4())
            path = f"u/{s.uid}/{cv_id}.{ext}"
            s.upload(path, data, MIME[ext])
            s.rpc(
                "register_cv",
                {
                    "p_id": cv_id,
                    "p_storage_path": path,
                    "p_file_sha256": hashlib.sha256(data).hexdigest(),
                    "p_mime": MIME[ext],
                    "p_size_bytes": len(data),
                    "p_consent_version": version,
                    "p_original_name": label,
                },
            )
            step(f"người tìm việc: tải {name}")
            cv = {
                "id": cv_id,
                "parse_status": "uploaded",
                "profile_confirmed_at": None,
                "is_primary": False,
            }
        if cv["parse_status"] != "parsed":
            out = s.call("/cv/parse", {"cv_id": cv["id"]})
            step(f"người tìm việc: đọc {name} → {out['skills_saved']} kỹ năng")
        if not cv.get("profile_confirmed_at"):
            rows = s.select("v_my_cv_skills", {"cv_id": f"eq.{cv['id']}", "select": "skill_id"})
            prof = s.select(
                "v_my_cvs", {"id": f"eq.{cv['id']}", "select": "years_exp,target_title"}
            )[0]
            s.rpc(
                "confirm_cv_profile",
                {
                    "p_cv_id": cv["id"],
                    "p_years_exp": prof["years_exp"],
                    "p_target_title": prof["target_title"],
                    "p_skills": [{"skill_id": r["skill_id"]} for r in rows],
                },
            )
            step(f"người tìm việc: xác nhận hồ sơ {name} ({len(rows)} kỹ năng)")
        if i == 0 and not cv.get("is_primary"):
            s.rpc("set_primary_cv", {"p_cv_id": cv["id"]})
        state.setdefault("seeker", {})[name] = cv["id"]

    primary = state["seeker"][SEEKER_CVS[0]]
    if not state["seeker"].get("match_done"):
        out = s.call("/match/jobs", {"cv_id": primary, "top_n": 10})
        results = out.get("results") or []
        step(f"người tìm việc: Top 10 → {len(results)} việc")
        for r in results[:2]:
            if r.get("public_id"):
                try:
                    s.rpc("save_job", {"p_job_id": r["public_id"]})
                except ApiError as e:  # đã lưu rồi
                    step(f"  lưu việc: {e}")
        state["seeker"]["match_done"] = True


# ------------------------------------------------------------------------------ dữ liệu HR
def approve_hr(admin: Session, hr_uid: str) -> None:
    pending = admin.select(
        "v_admin_hr_requests", {"user_id": f"eq.{hr_uid}", "status": "eq.pending", "select": "id"}
    )
    for req in pending:
        admin.rpc(
            "admin_review_hr_request",
            {"p_request_id": req["id"], "p_approve": True, "p_note": "Tài khoản demo S8-D05"},
        )
        step("admin: duyệt yêu cầu HR")


def hr_data(env: dict, http: httpx.Client, hr: Session, state: dict) -> None:
    prof = hr.rpc("get_my_profile", {})
    prof = prof[0] if isinstance(prof, list) else prof
    if (prof or {}).get("role") != "hr":
        raise ApiError(f"tài khoản HR chưa có vai trò hr: {prof}")
    org = prof["org_id"]
    hs = state.setdefault("hr", {})
    if not hs.get("job_id"):
        text = "\n".join(
            [
                HR_JOB["title"],
                "Mô tả công việc",
                HR_JOB["description"],
                "Yêu cầu",
                HR_JOB["requirements"],
                "Ưu tiên",
                HR_JOB["preferred"],
            ]
        )
        parsed = hr.call("/jd/parse", {"jd_text": text})
        skills = [
            {"slug": x["skill_id"], "level": x.get("level", "required")}
            for x in parsed.get("skills", [])
            if x.get("level", "required") in ("required", "preferred")
        ]
        job = hr.rpc(
            "hr_save_job",
            {
                "p_job_id": None,
                "p_title": HR_JOB["title"],
                "p_description": HR_JOB["description"],
                "p_requirements": HR_JOB["requirements"],
                "p_preferred": HR_JOB["preferred"],
                "p_benefits": HR_JOB["benefits"],
                "p_years_exp_min": HR_JOB["years_exp_min"],
                "p_seniority": HR_JOB["seniority"],
                "p_work_mode": HR_JOB["work_mode"],
                "p_job_family_id": HR_JOB["job_family_id"],
                "p_action": "publish",
                "p_skills": skills,
            },
        )
        hs.update(job_id=job["id"], public_id=job["public_id"])
        step(f'HR: đăng JD "{HR_JOB["title"]}" ({len(skills)} kỹ năng)')
    job_id = hs["job_id"]

    if not hs.get("batch_id"):
        version = terms_version(hr)
        batch = hr.rpc("hr_create_cv_batch", {"p_job_id": job_id, "p_file_count": len(HR_CVS)})
        for name in HR_CVS:
            data, ext = (SAMPLES / name).read_bytes(), name.rsplit(".", 1)[1]
            cv_id = str(uuid.uuid4())
            path = f"o/{org}/{job_id}/{cv_id}.{ext}"
            hr.upload(path, data, MIME[ext])
            hr.rpc(
                "hr_register_batch_cv",
                {
                    "p_batch_id": batch["id"],
                    "p_cv_id": cv_id,
                    "p_storage_path": path,
                    "p_file_sha256": hashlib.sha256(data).hexdigest(),
                    "p_mime": MIME[ext],
                    "p_size_bytes": len(data),
                    "p_label": f"Ứng viên mẫu {name.split('.')[0]}",
                    "p_consent_version": version,
                },
            )
        hs["batch_id"] = batch["id"]
        step(f"HR: tải lô {len(HR_CVS)} CV ứng viên")
    batch_id = hs["batch_id"]

    def progress() -> dict:
        rows = hr.select(
            "v_hr_cv_batch_progress",
            {
                "batch_id": f"eq.{batch_id}",
                "limit": "1",
                "select": "total_files,queued_count,parsing_count,parsed_count,failed_count",
            },
        )
        return rows[0] if rows else {}

    p = progress()
    if p.get("parsed_count", 0) + p.get("failed_count", 0) < p.get("total_files", 0):
        hr.call(f"/hr/cv-batches/{batch_id}/process", {})
        step("HR: gửi lô đi đọc (GitHub workflow), chờ tối đa 10 phút")
        deadline = time.time() + 600
        while time.time() < deadline:
            time.sleep(20)
            p = progress()
            step(
                f"  đã đọc {p.get('parsed_count')}/{p.get('total_files')}, "
                f"lỗi {p.get('failed_count')}"
            )
            if p["parsed_count"] + p["failed_count"] >= p["total_files"]:
                break
            if time.time() > deadline - 300 and p.get("queued_count"):
                hr.login()  # JWT có hạn 1 giờ; chạy lâu thì làm mới
    if not hs.get("ranked") and p.get("parsed_count"):
        out = hr.call("/match/hr-rank", {"job_id": job_id})
        hs["ranked"] = True
        n = out.get("ranked_count", 0)  # API trả số đã xếp hạng (danh sách: api.hr_ranked_top)
        step(f"HR: chấm xếp hạng ứng viên → {n} ứng viên")


# ------------------------------------------------------------------------------ bàn giao
def write_handover(state: dict, env: dict) -> None:
    acc = state["accounts"]
    hs = state.get("hr", {})
    hr_has = (
        f'{COMPANY}: JD "{HR_JOB["title"]}", lô {len(HR_CVS)} CV ứng viên đã đọc và xếp hạng'
        if hs.get("ranked")
        else f"{COMPANY} (đã duyệt). CHƯA có JD / lô CV: chờ migration 0032 rồi chạy lại `create`"
    )
    web = env.get("WEB_URL", "(địa chỉ web production)")
    lines = [
        "# Tài khoản demo JobMatch (S8-D05, #606) — KHÔNG đưa lên git, không gửi công khai",
        "",
        f"Web: {web}",
        "Tạo / làm mới: `uv run --with bcrypt python scripts/demo_accounts.py create`",
        "",
        "| Vai trò | Email | Mật khẩu | Có sẵn |",
        "|---|---|---|---|",
        f"| Người tìm việc | {acc['seeker']['email']} | `{acc['seeker']['password']}` | 2 CV mẫu "
        "(Backend là CV chính, Data) đã xác nhận, 1 lượt Top 10, 2 việc đã lưu |",
        f"| Nhà tuyển dụng | {acc['hr']['email']} | `{acc['hr']['password']}` | {hr_has} |",
        f"| Quản trị | {acc['admin']['email']} | `{acc['admin']['password']}` | Trang quản trị |",
        "",
        "CV dùng trong demo là hồ sơ hư cấu (tests/fixtures/cv/samples), không phải người thật.",
        'Email @example.com không nhận được thư: không dùng "Quên mật khẩu"; chạy lại script để',
        "đặt lại mật khẩu đúng như bảng trên.",
    ]
    (HANDOVER / "demo_accounts.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(HANDOVER / "demo_accounts.md", 0o600)


def create(env: dict) -> int:
    state = read_state()
    accounts = ensure_users(env, state)
    with httpx.Client(timeout=60) as http:
        admin = Session(env, http, accounts["admin"]["email"], accounts["admin"]["password"])
        approve_hr(admin, accounts["hr"]["user_id"])
        seeker = Session(env, http, accounts["seeker"]["email"], accounts["seeker"]["password"])
        try:
            seeker_data(seeker, state)
        finally:
            write_state(state)
        hr = Session(env, http, accounts["hr"]["email"], accounts["hr"]["password"])  # JWT mới
        code = 0
        try:
            hr_data(env, http, hr, state)
        except ApiError as e:
            code = 1
            if "PGRST202" in str(e) and "hr_save_job" in str(e):
                step(
                    "HR: DỪNG — production chưa chạy migration 0032 (api.hr_save_job). "
                    "Chạy migration rồi chạy lại `create` (bước đã xong được bỏ qua)."
                )
            else:
                step(f"HR: DỪNG — {e}")
        finally:
            write_state(state)
    write_handover(state, env)
    step(f"Bàn giao: {HANDOVER / 'demo_accounts.md'} (mật khẩu ở đó, không in ra đây)")
    return code


def check(env: dict) -> int:
    state = read_state()
    if not state.get("accounts"):
        print("chưa có data/handover/demo_accounts.json: chạy `create` trước")
        return 2
    ok = True
    with httpx.Client(timeout=60) as http:
        for role, acc in state["accounts"].items():
            try:
                s = Session(env, http, acc["email"], acc["password"])
                prof = s.rpc("get_my_profile", {})
                prof = prof[0] if isinstance(prof, list) else prof
                extra = ""
                if role == "seeker":
                    cvs = s.select("v_my_cvs", {"select": "parse_status,profile_confirmed_at"})
                    done = sum(bool(c["profile_confirmed_at"]) for c in cvs)
                    extra = f" · {len(cvs)} CV, đã xác nhận {done}"
                elif role == "hr":
                    jobs = s.select("v_hr_my_jobs", {"select": "id,title,status"})
                    ranked = s.select("v_hr_ranked_candidates", {"select": "job_id"})
                    extra = f" · {len(jobs)} JD, {len(ranked)} ứng viên đã xếp hạng"
                    ok &= bool(jobs) and bool(ranked)
                print(
                    f"✓ {role:6} {acc['email']:26} role={prof.get('role')} "
                    f"status={prof.get('status')}{extra}"
                )
                ok &= prof.get("role") == role and prof.get("status") == "active"
            except ApiError as e:
                print(f"✗ {role}: {e}")
                ok = False
    return 0 if ok else 1


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("action", choices=["create", "check"])
    args = ap.parse_args()
    env = load_env()
    need = ("DATABASE_URL", "SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY")
    missing = [k for k in need if not env.get(k)]
    if missing:
        print("thiếu trong .env:", ", ".join(missing))
        return 2
    return create(env) if args.action == "create" else check(env)


if __name__ == "__main__":
    raise SystemExit(main())
