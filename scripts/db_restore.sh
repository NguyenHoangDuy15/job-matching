#!/usr/bin/env bash
# S7-T08: Khôi phục thử từ file backup .dump vào DB PostgreSQL sạch và đối chiếu số dòng.
#
# Chế độ chạy:
# 1) Tự động dựng container Postgres tạm (pgvector/pgvector:pg16) nếu KHÔNG truyền RESTORE_URL:
#      bash scripts/db_restore.sh /tmp/jobmatch-backups/jobmatch_20261218T000000Z.dump
# 2) Khôi phục vào DB sạch có sẵn (ví dụ container từ compose.yaml):
#      RESTORE_URL='postgresql://postgres:postgres@127.0.0.1:5432/jobmatch_restore' \
#        bash scripts/db_restore.sh /path/to/backup.dump [/path/to/auth_users.dump]
#
# Biến môi trường tùy chọn:
# - RESTORE_URL:            URL DB đích (sạch). Chặn mặc định nếu trỏ tới *.supabase.co/com.
# - RESTORE_PORT:           Cổng host cho container tạm (mặc định: 55432).
# - PG_IMAGE:               Docker image Postgres (mặc định: pgvector/pgvector:pg16).
# - KEEP_CONTAINER=1:       Giữ container tạm sau khi chạy xong để kiểm tra thủ công.
# - RUN_DAILY_CHECK=1:      Chạy db/tests/system_daily_check.sql sau restore (mặc định: 1).

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BOOTSTRAP_SQL="${REPO_ROOT}/db/tests/supabase_ci_bootstrap.sql"
DAILY_CHECK_SQL="${REPO_ROOT}/db/tests/system_daily_check.sql"

if [[ $# -lt 1 ]]; then
  echo "Cách dùng: bash scripts/db_restore.sh <file.dump> [auth_users.dump]" >&2
  exit 1
fi

DUMP_FILE="$1"
AUTH_DUMP_FILE="${2:-}"

if [[ ! -f "$DUMP_FILE" ]]; then
  echo "LỖI: Không tìm thấy file dump: $DUMP_FILE" >&2
  exit 1
fi

if [[ -n "$AUTH_DUMP_FILE" && ! -f "$AUTH_DUMP_FILE" ]]; then
  echo "LỖI: Không tìm thấy file auth_users dump: $AUTH_DUMP_FILE" >&2
  exit 1
fi

for bin in psql pg_restore; do
  if ! command -v "$bin" >/dev/null 2>&1; then
    echo "LỖI: Thiếu công cụ '$bin' trong PATH." >&2
    exit 1
  fi
done

if [[ ! -f "$BOOTSTRAP_SQL" ]]; then
  echo "LỖI: Không tìm thấy ${BOOTSTRAP_SQL}." >&2
  exit 1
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
    echo ""
  fi
}

verify_checksum() {
  local file="$1"
  local sha_file="${file}.sha256"
  if [[ -f "$sha_file" ]]; then
    local expected actual
    expected="$(awk '{print $1}' "$sha_file")"
    actual="$(sha256_file "$file")"
    if [[ -n "$actual" && "$expected" != "$actual" ]]; then
      echo "LỖI: Checksum SHA-256 không khớp cho ${file}!" >&2
      echo "  Kỳ vọng: ${expected}" >&2
      echo "  Thực tế: ${actual}" >&2
      exit 1
    fi
    echo "Checksum SHA-256 hợp lệ: $(basename "$file")"
  fi
}

verify_checksum "$DUMP_FILE"
if [[ -n "$AUTH_DUMP_FILE" ]]; then
  verify_checksum "$AUTH_DUMP_FILE"
fi

CONTAINER_NAME=""
cleanup() {
  if [[ -n "$CONTAINER_NAME" && "${KEEP_CONTAINER:-0}" != "1" ]]; then
    echo "== Dọn container tạm ${CONTAINER_NAME} =="
    docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

TARGET_URL="${RESTORE_URL:-}"
if [[ -z "$TARGET_URL" ]]; then
  if ! command -v docker >/dev/null 2>&1; then
    echo "LỖI: Không truyền RESTORE_URL và không tìm thấy docker để dựng Postgres tạm." >&2
    exit 1
  fi
  PG_IMAGE="${PG_IMAGE:-pgvector/pgvector:pg16}"
  RESTORE_PORT="${RESTORE_PORT:-55432}"
  CONTAINER_NAME="jobmatch-restore-test-$$"
  echo "== Dựng Postgres tạm (${PG_IMAGE}) trên cổng ${RESTORE_PORT} =="
  docker run -d \
    --name "$CONTAINER_NAME" \
    -e POSTGRES_USER=postgres \
    -e POSTGRES_PASSWORD=postgres \
    -e POSTGRES_DB=jobmatch_restore \
    -p "127.0.0.1:${RESTORE_PORT}:5432" \
    "$PG_IMAGE" >/dev/null

  echo "Đợi PostgreSQL sẵn sàng..."
  for _ in $(seq 1 30); do
    if docker exec "$CONTAINER_NAME" pg_isready -h 127.0.0.1 -U postgres -d jobmatch_restore >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done
  if ! docker exec "$CONTAINER_NAME" pg_isready -h 127.0.0.1 -U postgres -d jobmatch_restore >/dev/null 2>&1; then
    echo "LỖI: Postgres tạm không khởi động kịp sau 30 giây." >&2
    exit 1
  fi
  TARGET_URL="postgresql://postgres:postgres@127.0.0.1:${RESTORE_PORT}/jobmatch_restore"
else
  TARGET_URL="${TARGET_URL/postgresql+psycopg:\/\//postgresql://}"
  TARGET_URL="${TARGET_URL/postgresql+psycopg2:\/\//postgresql://}"
  if [[ "$TARGET_URL" == *".supabase.co"* || "$TARGET_URL" == *".supabase.com"* ]]; then
    if [[ "${CONFIRM_REMOTE_RESTORE:-}" != "YES_I_KNOW" ]]; then
      echo "LỖI: RESTORE_URL trỏ tới Supabase từ xa. Chặn mặc định để tránh ghi đè production." >&2
      echo "Nếu cố ý khôi phục vào DB từ xa sạch, đặt CONFIRM_REMOTE_RESTORE=YES_I_KNOW." >&2
      exit 1
    fi
  fi
fi

echo "== Bước 1: Chạy supabase_ci_bootstrap.sql và cài extension cần thiết =="
psql "$TARGET_URL" -v ON_ERROR_STOP=1 -f "$BOOTSTRAP_SQL" >/dev/null
psql "$TARGET_URL" -v ON_ERROR_STOP=1 <<'SQL' >/dev/null
create extension if not exists vector with schema extensions;
create extension if not exists pg_trgm with schema extensions;
create extension if not exists unaccent with schema extensions;
create extension if not exists citext with schema extensions;
SQL

START_TS="$(date +%s)"

if [[ -n "$AUTH_DUMP_FILE" ]]; then
  echo "== Bước 2a: Khôi phục dữ liệu auth.users từ $(basename "$AUTH_DUMP_FILE") =="
  pg_restore \
    --data-only \
    --no-owner \
    --no-privileges \
    --exit-on-error \
    --dbname="$TARGET_URL" \
    "$AUTH_DUMP_FILE"
fi

echo "== Bước 2b: Khôi phục schema ứng dụng từ $(basename "$DUMP_FILE") =="
pg_restore \
  --no-owner \
  --no-privileges \
  --exit-on-error \
  --dbname="$TARGET_URL" \
  "$DUMP_FILE"

END_TS="$(date +%s)"
RTO_SECONDS="$((END_TS - START_TS))"
echo "Khôi phục thành công! Thời gian restore đo được (RTO): ${RTO_SECONDS}s."

echo "== Bước 3: Kiểm tra số dòng các bảng chính sau restore =="
RESTORED_COUNTS="$(mktemp)"
psql "$TARGET_URL" -AtF $'\t' <<'SQL' > "$RESTORED_COUNTS"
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

SOURCE_COUNTS_FILE="${DUMP_FILE}.counts.txt"
if [[ -f "$SOURCE_COUNTS_FILE" ]]; then
  echo "So sánh với bảng đếm nguồn ($(basename "$SOURCE_COUNTS_FILE")):"
  printf '%-25s %-12s %-12s %s\n' "Bảng" "Nguồn" "Restore" "Khớp"
  MISMATCH=0
  while IFS=$'\t' read -r tbl src_cnt; do
    rst_cnt="$(awk -F'\t' -v t="$tbl" '$1==t {print $2}' "$RESTORED_COUNTS")"
    if [[ "$src_cnt" == "$rst_cnt" ]]; then
      printf '%-25s %-12s %-12s %s\n' "$tbl" "$src_cnt" "$rst_cnt" "OK"
    else
      printf '%-25s %-12s %-12s %s\n' "$tbl" "$src_cnt" "${rst_cnt:-MISSING}" "KHAC"
      MISMATCH=1
    fi
  done < "$SOURCE_COUNTS_FILE"
  rm -f "$RESTORED_COUNTS"
  if [[ "$MISMATCH" != "0" ]]; then
    echo "LỖI: Số dòng sau restore không khớp với DB nguồn!" >&2
    exit 1
  fi
else
  cat "$RESTORED_COUNTS"
  rm -f "$RESTORED_COUNTS"
  echo "(Không tìm thấy ${SOURCE_COUNTS_FILE} để so sánh tự động với DB nguồn.)"
fi

if [[ "${RUN_DAILY_CHECK:-1}" == "1" && -f "$DAILY_CHECK_SQL" ]]; then
  echo "== Bước 4: Chạy đối chiếu db/tests/system_daily_check.sql =="
  psql "$TARGET_URL" -v ON_ERROR_STOP=1 -f "$DAILY_CHECK_SQL"
fi

if [[ -n "$CONTAINER_NAME" && "${KEEP_CONTAINER:-0}" == "1" ]]; then
  echo "Giữ container tạm '${CONTAINER_NAME}'. Kết nối bằng:"
  echo "  psql '${TARGET_URL}'"
fi

echo "== Hoàn tất kiểm thử khôi phục (RTO = ${RTO_SECONDS}s) =="
