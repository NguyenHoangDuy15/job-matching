#!/usr/bin/env bash
# S6-T02 (US-24): đóng gói và triển khai Cloud Run Job xử lý hàng đợi pgmq cv_parse.
# Xem trước lệnh không gọi GCP: DRY_RUN=1 PROJECT_ID=demo SUPABASE_URL=https://x.supabase.co bash scripts/deploy_cv_worker_job.sh
set -euo pipefail

cd "$(dirname "$0")/.."

DRY_RUN="${DRY_RUN:-0}"
PROJECT_ID="${PROJECT_ID:-}"
if [[ -z "$PROJECT_ID" && "$DRY_RUN" != "1" ]]; then
  PROJECT_ID="$(gcloud config get-value project 2>/dev/null || true)"
fi
if [[ -z "$PROJECT_ID" || "$PROJECT_ID" == "(unset)" ]]; then
  echo "Thiếu PROJECT_ID (hoặc chạy: gcloud config set project <project>)." >&2
  exit 1
fi

REGION="${REGION:-asia-southeast1}"
JOB_NAME="${JOB_NAME:-cv-parse-worker}"
AR_REPO="${AR_REPO:-job-matching}"
DB_SECRET="${DB_SECRET:-job-matching-database-url}"
SERVICE_KEY_SECRET="${SERVICE_KEY_SECRET:-job-matching-supabase-service-key}"
CF_TOKEN_SECRET="${CF_TOKEN_SECRET:-job-matching-cf-api-token}"
SUPABASE_URL="${SUPABASE_URL:-}"
CF_ACCOUNT_ID="${CF_ACCOUNT_ID:-}"
MEMORY="${MEMORY:-2Gi}"
# S6-D03: 2 vCPU → 2 tiến trình đọc CV song song (mỗi tiến trình ~190 MB RSS sau khi nạp mô
# hình, đo 02/12); 50 CV ≤ 60 giây kể cả khởi động lạnh. 2Gi dư cho 2 tiến trình + vector hóa.
CPU="${CPU:-2}"
TASK_TIMEOUT="${TASK_TIMEOUT:-900s}"
BATCH_SIZE="${BATCH_SIZE:-10}"
PARSE_TIMEOUT="${PARSE_TIMEOUT:-60}"
VT_SECONDS="${VT_SECONDS:-120}"

TAG="${TAG:-$(git rev-parse --short HEAD 2>/dev/null || date +%Y%m%d%H%M)}"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/pipeline:${TAG}"
RUN_SA="cv-worker-job@${PROJECT_ID}.iam.gserviceaccount.com"

run() {
  printf '+ %s\n' "$*"
  if [[ "$DRY_RUN" != "1" ]]; then "$@"; fi
}
g() { run gcloud --project "$PROJECT_ID" --quiet "$@"; }

if [[ -z "$SUPABASE_URL" ]]; then
  echo "Thiếu SUPABASE_URL (https://<ref>.supabase.co)." >&2
  exit 1
fi

g builds submit --tag "$IMAGE" .

SECRETS="DATABASE_URL=${DB_SECRET}:latest,SUPABASE_SERVICE_ROLE_KEY=${SERVICE_KEY_SECRET}:latest"
ENV_VARS="SUPABASE_URL=${SUPABASE_URL},EMBEDDER=workers_ai"
if [[ -n "$CF_ACCOUNT_ID" ]]; then
  ENV_VARS="${ENV_VARS},CF_ACCOUNT_ID=${CF_ACCOUNT_ID}"
  SECRETS="${SECRETS},CF_API_TOKEN=${CF_TOKEN_SECRET}:latest"
fi

g run jobs deploy "$JOB_NAME" \
  --image "$IMAGE" \
  --region "$REGION" \
  --service-account "$RUN_SA" \
  --set-env-vars "$ENV_VARS" \
  --set-secrets "$SECRETS" \
  --command python \
  --args="scripts/run_cv_parse_worker.py,--once,--batch-size=${BATCH_SIZE},--vt=${VT_SECONDS},--workers=${CPU},--parse-timeout=${PARSE_TIMEOUT}" \
  --tasks 1 --max-retries 0 --task-timeout "$TASK_TIMEOUT" --memory "$MEMORY" --cpu "$CPU"
