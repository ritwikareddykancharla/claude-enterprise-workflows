#!/usr/bin/env bash
set -euo pipefail

# Deploy Claude Enterprise Knowledge & Workflow Studio to AWS S3 + Lambda Function URL + CloudFront OAC
AWS_REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-west-2}}"
export AWS_DEFAULT_REGION="$AWS_REGION"

ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
BUCKET="claude-workflows-web-${ACCOUNT_ID}-${AWS_REGION}"
LAMBDA_NAME="claude-workflows-api-origin"
ROLE_NAME="claude-workflows-lambda-role"
OAC_NAME="claude-workflows-oac"
COMMENT="Claude Enterprise Workflows"
DIST_ID="${CLOUDFRONT_DIST_ID:-E2VC20PMHLWARH}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "==> Deploying Claude Enterprise Workflows to Account ${ACCOUNT_ID} (${AWS_REGION})"

# 1. Sync web/ -> Private S3 bucket
echo "==> Syncing web/ -> s3://${BUCKET}/"
aws s3 cp "${REPO_ROOT}/web/architecture.svg" "s3://${BUCKET}/architecture.svg" \
  --content-type "image/svg+xml" --cache-control "public, max-age=86400"
aws s3 cp "${REPO_ROOT}/web/index.html" "s3://${BUCKET}/index.html" \
  --content-type "text/html; charset=utf-8" --cache-control "no-cache"

# 2. Package AWS Lambda Function URL handler (preserving existing rate-limiter layer & env vars)
BUILD_ZIP="/tmp/${LAMBDA_NAME}.zip"
rm -f "$BUILD_ZIP"
(cd "$REPO_ROOT" && zip -q -r "$BUILD_ZIP" backend/lambda_handler.py backend/__init__.py backend/app/__init__.py backend/app/mcp_server.py backend/app/sample_packets.py benchmarks/results.json -x "*/__pycache__/*" "*.pyc")

echo "==> Updating Lambda function code: ${LAMBDA_NAME}"
aws lambda update-function-code --function-name "$LAMBDA_NAME" --zip-file "fileb://${BUILD_ZIP}" >/dev/null
aws lambda wait function-updated --function-name "$LAMBDA_NAME"

# Preserve existing layers (portfolio-bedrock-rate-limiter:2) and rate-limit env vars
EXISTING_ENV="$(aws lambda get-function-configuration --function-name "$LAMBDA_NAME" --query 'Environment.Variables' --output json)"
MERGED_ENV="$(python3 -c "
import json, sys
env = json.loads(sys.argv[1]) if sys.argv[1] and sys.argv[1] != 'null' else {}
env['PROVIDER'] = 'bedrock'
env['BEDROCK_MODEL'] = 'us.anthropic.claude-haiku-4-5-20251001-v1:0'
env['BEDROCK_SONNET_MODEL'] = 'us.anthropic.claude-sonnet-4-6'
env['ANTHROPIC_MODEL'] = 'claude-haiku-4-5-20251001'
print(json.dumps({'Variables': env}))
" "$EXISTING_ENV")"

aws lambda update-function-configuration --function-name "$LAMBDA_NAME" \
  --runtime python3.12 --handler backend.lambda_handler.lambda_handler \
  --timeout 25 --memory-size 512 \
  --environment "$MERGED_ENV" >/dev/null
aws lambda wait function-updated --function-name "$LAMBDA_NAME"

# 3. Invalidate CloudFront distribution
echo "==> Invalidating CloudFront distribution ${DIST_ID}"
aws cloudfront create-invalidation --distribution-id "$DIST_ID" --paths "/*" >/dev/null

DIST_DOMAIN="$(aws cloudfront get-distribution --id "$DIST_ID" --query Distribution.DomainName --output text)"
echo "==> Deployment complete!"
echo "    CloudFront URL: https://${DIST_DOMAIN}"
echo "    Health Check:   https://${DIST_DOMAIN}/api/health"
echo "    Benchmark API:  https://${DIST_DOMAIN}/api/benchmark"
