#!/usr/bin/env bash
# Puts everything on AWS. Safe to run again after any change.
#
#   bash deploy.sh                          the demo, with made-up people
#   ALERT_EMAIL=you@example.com bash deploy.sh     also email safety checks and alarms
#   DEMO=off bash deploy.sh                 no demo sign-in, no made-up data, backups on
set -euo pipefail
cd "$(dirname "$0")"
REGION="${AWS_REGION:-ap-south-1}"
DEMO="${DEMO:-on}"
SETTINGS=("DemoMode=$DEMO")
if [ -n "${ALERT_EMAIL:-}" ]; then SETTINGS+=("AlertEmail=$ALERT_EMAIL"); fi
echo "1 of 3  Backend (tables, sign-in, API, timer) in $REGION"
sam deploy --region "$REGION" --stack-name blanket-run --resolve-s3 --capabilities CAPABILITY_IAM \
  --no-confirm-changeset --no-fail-on-empty-changeset --parameter-overrides "${SETTINGS[@]}"
if [ "$DEMO" = "on" ]; then
  echo "2 of 3  Demo accounts and 45,000 made-up people (a few minutes the first time)"
  python3 scripts/seed.py
else
  echo "2 of 3  Skipped: demo mode is off, so no demo accounts or data were added"
fi
echo "3 of 3  Website"
python3 scripts/deploy_site.py
