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
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "==> Deploying Claude Enterprise Workflows to Account ${ACCOUNT_ID} (${AWS_REGION})"

# 1. Build frontend dist if needed
if [[ ! -d "${REPO_ROOT}/frontend/dist" ]]; then
  echo "==> Building Create UI Pro frontend..."
  (cd "${REPO_ROOT}/frontend" && npm run build)
fi

# 2. Private S3 bucket for static SPA assets
if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  if [[ "$AWS_REGION" == "us-east-1" ]]; then
    aws s3api create-bucket --bucket "$BUCKET" >/dev/null
  else
    aws s3api create-bucket --bucket "$BUCKET" --region "$AWS_REGION" \
      --create-bucket-configuration LocationConstraint="$AWS_REGION" >/dev/null
  fi
fi
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

echo "==> Syncing frontend/dist/ -> s3://${BUCKET}/"
aws s3 sync "${REPO_ROOT}/frontend/dist/" "s3://${BUCKET}/" --delete \
  --exclude "index.html" --cache-control "public, max-age=31536000, immutable"
aws s3 cp "${REPO_ROOT}/frontend/dist/index.html" "s3://${BUCKET}/index.html" \
  --content-type "text/html; charset=utf-8" --cache-control "no-cache"

# 3. Ensure IAM execution role for Lambda Function URL
ROLE_ARN="$(aws iam get-role --role-name "$ROLE_NAME" --query Role.Arn --output text 2>/dev/null || true)"
if [[ -z "$ROLE_ARN" || "$ROLE_ARN" == "None" ]]; then
  echo "==> Creating IAM role ${ROLE_NAME}..."
  TRUST_DOC='{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
  ROLE_ARN="$(aws iam create-role --role-name "$ROLE_NAME" --assume-role-policy-document "$TRUST_DOC" --query Role.Arn --output text)"
  aws iam attach-role-policy --role-name "$ROLE_NAME" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  BEDROCK_POLICY='{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":["bedrock:InvokeModel","bedrock:InvokeModelWithResponseStream"],"Resource":"*"}]}'
  aws iam put-role-policy --role-name "$ROLE_NAME" --policy-name BedrockConverseInvoke --policy-document "$BEDROCK_POLICY"
  sleep 8
fi

# 4. Package lightweight stdlib + boto3 Lambda Function URL handler
BUILD_ZIP="/tmp/${LAMBDA_NAME}.zip"
rm -f "$BUILD_ZIP"
(cd "$REPO_ROOT" && zip -q -r "$BUILD_ZIP" backend/lambda_handler.py backend/__init__.py backend/app/__init__.py backend/app/mcp_server.py backend/app/sample_packets.py benchmarks/results.json -x "*/__pycache__/*" "*.pyc")

if aws lambda get-function --function-name "$LAMBDA_NAME" >/dev/null 2>&1; then
  aws lambda update-function-code --function-name "$LAMBDA_NAME" --zip-file "fileb://${BUILD_ZIP}" >/dev/null
  aws lambda wait function-updated --function-name "$LAMBDA_NAME"
  aws lambda update-function-configuration --function-name "$LAMBDA_NAME" \
    --runtime python3.12 --handler backend.lambda_handler.lambda_handler \
    --timeout 25 --memory-size 512 \
    --environment "Variables={BEDROCK_MODEL=us.amazon.nova-lite-v1:0,ANTHROPIC_MODEL=claude-sonnet-4-5}" >/dev/null
else
  aws lambda create-function --function-name "$LAMBDA_NAME" \
    --runtime python3.12 --role "$ROLE_ARN" \
    --handler backend.lambda_handler.lambda_handler \
    --zip-file "fileb://${BUILD_ZIP}" \
    --timeout 25 --memory-size 512 \
    --environment "Variables={BEDROCK_MODEL=us.amazon.nova-lite-v1:0,ANTHROPIC_MODEL=claude-sonnet-4-5}" >/dev/null
fi
aws lambda wait function-active --function-name "$LAMBDA_NAME"

FUNC_URL="$(aws lambda get-function-url-config --function-name "$LAMBDA_NAME" --query FunctionUrl --output text 2>/dev/null || true)"
if [[ -z "$FUNC_URL" || "$FUNC_URL" == "None" ]]; then
  FUNC_URL="$(aws lambda create-function-url-config --function-name "$LAMBDA_NAME" --auth-type NONE --query FunctionUrl --output text)"
fi
aws lambda add-permission --function-name "$LAMBDA_NAME" \
  --statement-id FunctionURLAllowPublicAccess \
  --action lambda:InvokeFunctionUrl \
  --principal "*" \
  --function-url-auth-type NONE >/dev/null 2>&1 || true
aws lambda add-permission --function-name "$LAMBDA_NAME" \
  --statement-id FunctionURLInvokeFunctionPublic \
  --action lambda:InvokeFunction \
  --principal "*" \
  --invoked-via-function-url >/dev/null 2>&1 || true

LAMBDA_HOST="$(echo "$FUNC_URL" | sed -E 's|^https?://([^/]+)/?.*|\1|')"
echo "    Lambda Function URL: ${FUNC_URL}"

# 5. CloudFront Origin Access Control (OAC)
OAC_ID="$(aws cloudfront list-origin-access-controls --query "OriginAccessControlList.Items[?Name=='${OAC_NAME}'].Id | [0]" --output text 2>/dev/null || true)"
if [[ -z "$OAC_ID" || "$OAC_ID" == "None" ]]; then
  OAC_ID="$(aws cloudfront create-origin-access-control \
    --origin-access-control-config "Name=${OAC_NAME},Description=OAC for ${COMMENT},SigningProtocol=sigv4,SigningBehavior=always,OriginAccessControlOriginType=s3" \
    --query OriginAccessControl.Id --output text)"
fi

# 6. CloudFront Distribution (S3 default + /api/* -> Lambda Function URL)
DIST_ID="$(aws cloudfront list-distributions --query "DistributionList.Items[?Comment=='${COMMENT}'].Id | [0]" --output text 2>/dev/null || true)"
if [[ -z "$DIST_ID" || "$DIST_ID" == "None" ]]; then
  CF_JSON="/tmp/claude-workflows-cf.json"
  cat > "$CF_JSON" <<EOF
{
  "CallerReference": "claude-workflows-$(date +%s)",
  "Comment": "${COMMENT}",
  "Enabled": true,
  "DefaultRootObject": "index.html",
  "PriceClass": "PriceClass_100",
  "Origins": {
    "Quantity": 2,
    "Items": [
      {
        "Id": "s3-web",
        "DomainName": "${BUCKET}.s3.${AWS_REGION}.amazonaws.com",
        "S3OriginConfig": { "OriginAccessIdentity": "" },
        "OriginAccessControlId": "${OAC_ID}"
      },
      {
        "Id": "lambda-api",
        "DomainName": "${LAMBDA_HOST}",
        "CustomOriginConfig": {
          "HTTPPort": 80,
          "HTTPSPort": 443,
          "OriginProtocolPolicy": "https-only",
          "OriginSslProtocols": { "Quantity": 1, "Items": ["TLSv1.2"] }
        }
      }
    ]
  },
  "DefaultCacheBehavior": {
    "TargetOriginId": "s3-web",
    "ViewerProtocolPolicy": "redirect-to-https",
    "AllowedMethods": { "Quantity": 2, "Items": ["GET", "HEAD"], "CachedMethods": { "Quantity": 2, "Items": ["GET", "HEAD"] } },
    "Compress": true,
    "CachePolicyId": "658327ea-f89d-4fab-a63d-7e88639e58f6"
  },
  "CacheBehaviors": {
    "Quantity": 1,
    "Items": [
      {
        "PathPattern": "/api/*",
        "TargetOriginId": "lambda-api",
        "ViewerProtocolPolicy": "redirect-to-https",
        "AllowedMethods": { "Quantity": 7, "Items": ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"], "CachedMethods": { "Quantity": 2, "Items": ["GET", "HEAD"] } },
        "Compress": true,
        "CachePolicyId": "4135ea2d-6df8-44a3-9df3-4b5a84be39ad",
        "OriginRequestPolicyId": "b689b0a8-53d0-40ab-baf2-68738e2966ac"
      }
    ]
  }
}
EOF
  DIST_ID="$(aws cloudfront create-distribution --distribution-config "file://${CF_JSON}" --query Distribution.Id --output text)"
fi

DIST_DOMAIN="$(aws cloudfront get-distribution --id "$DIST_ID" --query Distribution.DomainName --output text)"

POLICY_JSON="/tmp/claude-workflows-s3-policy.json"
cat > "$POLICY_JSON" <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowCloudFrontServicePrincipalReadOnly",
      "Effect": "Allow",
      "Principal": { "Service": "cloudfront.amazonaws.com" },
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::${BUCKET}/*",
      "Condition": {
        "StringEquals": {
          "AWS:SourceArn": "arn:aws:cloudfront::${ACCOUNT_ID}:distribution/${DIST_ID}"
        }
      }
    }
  ]
}
EOF
aws s3api put-bucket-policy --bucket "$BUCKET" --policy "file://${POLICY_JSON}"
aws cloudfront create-invalidation --distribution-id "$DIST_ID" --paths "/*" >/dev/null

echo "==> Deployment complete!"
echo "    CloudFront URL: https://${DIST_DOMAIN}"
echo "    Health Check:   https://${DIST_DOMAIN}/api/health"
