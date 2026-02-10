#!/usr/bin/env bash
set -euo pipefail

# =============================================================================
# CONFIG (edit here; no CLI args)
# =============================================================================
REGION="us-west-2"

REPO_NAME="sentinelwaf-jobs"
IMAGE_TAG="dev"                 # dev | stg | prd

DOCKERFILE_PATH="Dockerfile"    # relative to repo root
BUILD_CONTEXT_REL="."           # relative to repo root

LOCAL_IMAGE="${REPO_NAME}:${IMAGE_TAG}"

# =============================================================================
# Helpers
# =============================================================================
say() { echo "[build_push_ecr] $*"; }

# Resolve repo root as the directory containing this script's parent (../),
# assuming you place the script under ./scripts/
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$SCRIPT_DIR"

# =============================================================================
# Build
# =============================================================================
say "Repo root: $REPO_ROOT"
say "Building: $LOCAL_IMAGE"

docker build \
  --no-cache \
  -f "${REPO_ROOT}/${DOCKERFILE_PATH}" \
  -t "${LOCAL_IMAGE}" \
  "${REPO_ROOT}/${BUILD_CONTEXT_REL}"

# =============================================================================
# Ensure ECR repo exists
# =============================================================================
if aws ecr describe-repositories --repository-names "$REPO_NAME" --region "$REGION" >/dev/null 2>&1; then
  say "ECR repo exists: $REPO_NAME"
else
  say "Creating ECR repo: $REPO_NAME"
  aws ecr create-repository --repository-name "$REPO_NAME" --region "$REGION" >/dev/null
fi

# =============================================================================
# Get repo URI + registry
# =============================================================================
REPO_URI="$(aws ecr describe-repositories \
  --repository-names "$REPO_NAME" \
  --region "$REGION" \
  --query 'repositories[0].repositoryUri' \
  --output text)"

REGISTRY="$(echo "$REPO_URI" | cut -d/ -f1)"
REMOTE_IMAGE="${REPO_URI}:${IMAGE_TAG}"

say "Repo URI: $REPO_URI"
say "Remote:  $REMOTE_IMAGE"

# =============================================================================
# Login
# =============================================================================
say "Logging into ECR..."
aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "$REGISTRY" >/dev/null

# =============================================================================
# Tag + push
# =============================================================================
say "Tagging: $LOCAL_IMAGE -> $REMOTE_IMAGE"
docker tag "$LOCAL_IMAGE" "$REMOTE_IMAGE"

say "Pushing: $REMOTE_IMAGE"
docker push "$REMOTE_IMAGE"

say "Done."
