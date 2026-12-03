"""Cấu hình API (biến môi trường). Không có khóa bí mật: API gọi Supabase bằng JWT người dùng."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: str = ""  # https://<ref>.supabase.co
    supabase_publishable_key: str = ""  # sb_publishable_... (công khai, header "apikey")
    cors_origins: str = "http://localhost:3000"  # nhiều domain cách nhau dấu phẩy
    parse_timeout_s: float = 10.0  # quá thì kill tiến trình đọc, trả 504
    parse_workers: int = 1  # số tiến trình đọc CV nạp sẵn; 0 = chạy ngay trong request (test)
    rate_limit_per_minute: int = 10  # mỗi người dùng
    # S7-T04: bộ đếm chung nhiều instance (api.rate_limit_hit, migration 0047). Mặc định tắt.
    shared_rate_limit_enabled: bool = False
    max_cv_bytes: int = 5 * 1024 * 1024
    timezone: str = "Asia/Ho_Chi_Minh"
    # API Top N (S4-D04): kết nối CHỈ ĐỌC role matcher_ro (migration 0012). Trống = tắt /match/jobs.
    matcher_database_url: str = ""
    match_refresh_seconds: int = 3600  # dựng lại kho tin trong RAM
    match_rate_limit_per_minute: int = 20
    # S4-T04: role api_metrics_writer (migration 0019). Trống = không ghi số đo độ trễ.
    metrics_database_url: str = ""
    # S6-D06: chạy worker đọc lô CV (GitHub Actions workflow) ngay khi HR tải xong lô. Token
    # fine-grained chỉ repo này, quyền Actions: Read and write. Trống = chờ lượt chạy định kỳ.
    github_dispatch_token: str = ""
    # Không đặt tên GITHUB_REF / GITHUB_REPOSITORY: trùng biến môi trường có sẵn của GitHub Actions
    cv_parse_repo: str = "NguyenHoangDuy15/job-matching"
    cv_parse_workflow: str = "cv-parse-worker.yml"
    cv_parse_ref: str = "main"
    llm_api_key: str = ""  # Gemini, Tầng 3 gắn kỹ năng (S5-D04); trống = phễu dừng ở Tầng 2
    # S7-T05: Sentry observability (trống = tắt trên dev/test)
    sentry_dsn: str = ""
    sentry_environment: str = "development"
    sentry_release: str = ""
    sentry_traces_sample_rate: float = 0.05

    @property
    def jwks_url(self) -> str:
        return f"{self.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"

    @property
    def jwt_issuer(self) -> str:
        return f"{self.supabase_url.rstrip('/')}/auth/v1"

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
