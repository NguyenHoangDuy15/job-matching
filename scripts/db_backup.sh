#!/usr/bin/env bash
# S7-T08: Sao lưu cơ sở dữ liệu ứng dụng bằng pg_dump (custom format).
#
# Quy tắc an toàn:
# - Chỉ dump các schema ứng dụng (mặc định: ref raw core ops mart eval app api).
# - KHÔNG dump schema hệ thống Supabase (auth, storage, realtime, supabase_*, extensions,
#   graphql*, vault, pgsodium, pgbouncer, net, _realtime, _analytics).
# - File dump luôn lưu NGOÀI repo và không bao giờ in DATABASE_URL ra log.
# - Nếu cần dữ liệu auth.users để khớp khóa ngoại khi khôi phục, bật INCLUDE_AUTH_USERS=1
#   (dump riêng --data-only -t auth.users; chứa PII, phải lưu mã hóa, không chia sẻ công khai).
#
# Cách dùng (bash / Git Bash):
#   DATABASE_URL='postgresql://...' bash scripts/db_backup.sh
#   DATABASE_URL='postgresql://...' BACKUP_DIR=/path/outside/repo INCLUDE_AUTH_USERS=1 bash scripts/db_backup.sh

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "LỖI: Thiếu biến môi trường DATABASE_URL." >&2
  echo "Cách dùng: DATABASE_URL='postgresql://...' bash scripts/db_backup.sh" >&2
  exit 1
fi

if ! command -v pg_dump >/dev/null 2>&1; then
  echo "LỖI: Không tìm thấy pg_dump trong PATH. Cài PostgreSQL client cùng major version với server." >&2
  exit 1
fi

# Chuẩn hóa URL cho libpq (phòng trường hợp dùng chuỗi SQLAlchemy postgresql+psycopg://)
PG_URL="${DATABASE_URL/postgresql+psycopg:\/\//postgresql://}"
PG_URL="${PG_URL/postgresql+psycopg2:\/\//postgresql://}"

# Thư mục lưu dump mặc định nằm ngoài repo
DEFAULT_BACKUP_DIR="${TMPDIR:-/tmp}/jobmatch-backups"
BACKUP_DIR="${BACKUP_DIR:-$DEFAULT_BACKUP_DIR}"
mkdir -p "$BACKUP_DIR"

ABS_BACKUP_DIR="$(cd "$BACKUP_DIR" && pwd)"
if [[ "${ALLOW_IN_REPO_BACKUP:-0}" != "1" ]]; then
  case "$ABS_BACKUP_DIR" in
    "$REPO_ROOT"|"$REPO_ROOT"/*)
      echo "LỖI: BACKUP_DIR ($ABS_BACKUP_DIR) nằm bên trong git repo ($REPO_ROOT)." >&2
      echo "Hãy chọn thư mục ngoài repo (ví dụ: BACKUP_DIR=/tmp/jobmatch-backups) để tránh commit nhầm dump." >&2
      exit 1
      ;;
  esac
fi

# Danh sách schema ứng dụng (không chứa schema hệ thống Supabase)
BACKUP_SCHEMAS="${BACKUP_SCHEMAS:-ref raw core ops mart eval app api}"

is_forbidden_schema() {
  local s="$1"
  case "$s" in
    auth|storage|realtime|extensions|vault|pgsodium|pgbouncer|net|_realtime|_analytics|supabase_*|graphql*)
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}

SCHEMA_ARGS=()
for schema in $BACKUP_SCHEMAS; do
  if is_forbidden_schema "$schema"; then
    echo "LỖI: Schema '$schema' thuộc hệ thống Supabase, không được dump chung." >&2
    echo "Nếu cần dữ liệu auth.users, hãy dùng INCLUDE_AUTH_USERS=1 để dump riêng." >&2
    exit 1
  fi
  SCHEMA_ARGS+=(-n "$schema")
done

if [[ ${#SCHEMA_ARGS[@]} -eq 0 ]]; then
  echo "LỖI: BACKUP_SCHEMAS rỗng." >&2
  exit 1
fi

# Kiểm tra major version giữa pg_dump và server (nếu có psql)
PG_DUMP_VER="$(pg_dump --version | sed -nE 's/.* ([0-9]+)\..*/\1/p' | head -n 1)"
if command -v psql >/dev/null 2>&1; then
  SERVER_VER="$(psql "$PG_URL" -Atc "show server_version_num;" 2>/dev/null | awk '{print int($1/10000)}' || true)"
  if [[ -n "$PG_DUMP_VER" && -n "$SERVER_VER" && "$PG_DUMP_VER" != "$SERVER_VER" ]]; then
    echo "CẢNH BÁO: pg_dump major version ($PG_DUMP_VER) khác PostgreSQL server ($SERVER_VER)." >&2
    if [[ "${ALLOW_VERSION_MISMATCH:-0}" != "1" ]]; then
      echo "Dừng để tránh lỗi tương thích dump/restore. Dùng pg_dump $SERVER_VER hoặc đặt ALLOW_VERSION_MISMATCH=1." >&2
      exit 1
    fi
  fi
fi

sha256_file() {
  local file="$1"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$file" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$file" | awk '{print $1}'
  elif command -v openssl >/dev/null 2>&1; then
    openssl dgst -sha256 "$file" | awk '{print $NF}'
  else
    echo "KHONG_CO_CONG_CU_SHA256"
  fi
}

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
PREFIX="${BACKUP_PREFIX:-jobmatch}"
DUMP_FILE="${ABS_BACKUP_DIR}/${PREFIX}_${TIMESTAMP}.dump"
SHA_FILE="${DUMP_FILE}.sha256"
COUNTS_FILE="${DUMP_FILE}.counts.txt"

echo "== Bắt đầu sao lưu DB (${TIMESTAMP}) =="
echo "Schemas: ${BACKUP_SCHEMAS}"
echo "Đích:    ${DUMP_FILE}"

START_TS="$(date +%s)"
pg_dump \
  --format=custom \
  --no-owner \
  --no-privileges \
  "${SCHEMA_ARGS[@]}" \
  --file="$DUMP_FILE" \
  "$PG_URL"
END_TS="$(date +%s)"
ELAPSED="$((END_TS - START_TS))"

CHECKSUM="$(sha256_file "$DUMP_FILE")"
printf '%s  %s\n' "$CHECKSUM" "$(basename "$DUMP_FILE")" > "$SHA_FILE"
FILE_SIZE="$(wc -c < "$DUMP_FILE" | tr -d ' ')"

echo "Hoàn tất sao lưu sau ${ELAPSED}s (${FILE_SIZE} bytes)."
echo "SHA-256: ${CHECKSUM}"
echo "Checksum lưu tại: ${SHA_FILE}"

# Ghi số dòng các bảng chính ở DB nguồn để đối chiếu sau khi restore
if [[ "${RECORD_SOURCE_COUNTS:-1}" == "1" ]] && command -v psql >/dev/null 2>&1; then
  echo "== Đếm số dòng các bảng chính ở DB nguồn =="
  psql "$PG_URL" -AtF $'\t' <<'SQL' > "$COUNTS_FILE" || rm -f "$COUNTS_FILE"
select 'core.jobs', count(*) from core.jobs
union all select 'core.job_sources', count(*) from core.job_sources
union all select 'core.dedup_candidates', count(*) from core.dedup_candidates
union all select 'ops.sources', count(*) from ops.sources
union all select 'ops.crawl_runs', count(*) from ops.crawl_runs
union all select 'app.profiles', count(*) from app.profiles
union all select 'app.applications', count(*) from app.applications
union all select 'app.match_requests', count(*) from app.match_requests
order by 1;
SQL
  if [[ -f "$COUNTS_FILE" ]]; then
    cat "$COUNTS_FILE"
    echo "Bảng đếm nguồn lưu tại: ${COUNTS_FILE}"
  fi
fi

# Tùy chọn dump riêng auth.users (chứa PII — chỉ dùng khi cần khôi phục đủ khóa ngoại user)
if [[ "${INCLUDE_AUTH_USERS:-0}" == "1" ]]; then
  AUTH_DUMP_FILE="${ABS_BACKUP_DIR}/${PREFIX}_${TIMESTAMP}_auth_users.dump"
  AUTH_SHA_FILE="${AUTH_DUMP_FILE}.sha256"
  echo ""
  echo "CẢNH BÁO PII: Đang dump riêng dữ liệu bảng auth.users (--data-only)."
  echo "File này chứa email/thông tin định danh người dùng — KHÔNG commit, KHÔNG upload công khai."
  pg_dump \
    --format=custom \
    --data-only \
    --no-owner \
    --no-privileges \
    -t auth.users \
    --file="$AUTH_DUMP_FILE" \
    "$PG_URL"
  AUTH_CHECKSUM="$(sha256_file "$AUTH_DUMP_FILE")"
  printf '%s  %s\n' "$AUTH_CHECKSUM" "$(basename "$AUTH_DUMP_FILE")" > "$AUTH_SHA_FILE"
  echo "auth.users dump: ${AUTH_DUMP_FILE}"
  echo "SHA-256:         ${AUTH_CHECKSUM}"
fi

echo "== Xong sao lưu =="
