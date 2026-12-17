#!/usr/bin/env bash
# Puts everything on AWS. Safe to run again after any change.
set -euo pipefail
cd "$(dirname "$0")"
REGION="${AWS_REGION:-ap-south-1}"
echo "1 of 3  Backend (tables, sign-in, API) in $REGION"
sam deploy --region "$REGION" --stack-name blanket-run --resolve-s3 --capabilities CAPABILITY_IAM \
  --no-confirm-changeset --no-fail-on-empty-changeset
echo "2 of 3  Demo accounts and data"
python3 scripts/seed.py
echo "3 of 3  Website"
python3 scripts/deploy_site.py
