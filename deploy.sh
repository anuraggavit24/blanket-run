#!/usr/bin/env bash
# Puts everything on AWS. Safe to run again after any change.
#
#   bash deploy.sh                          the demo, with made-up people
#   ALERT_EMAIL=you@example.com bash deploy.sh     also email safety checks and alarms
#   DEMO=off bash deploy.sh                 no demo sign-in, no made-up data, backups on
#
# Run again without DEMO or ALERT_EMAIL and they stay exactly as they were.
set -euo pipefail
cd "$(dirname "$0")"
REGION="${AWS_REGION:-ap-south-1}"
STACK=blanket-run
# What is running now? A new project starts in demo mode. If AWS cannot say, stop rather than guess.
if NOW=$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" \
    --query "Stacks[0].Parameters[?ParameterKey=='DemoMode'].ParameterValue" --output text 2>&1); then
  if [ "$NOW" != "on" ] && [ "$NOW" != "off" ]; then
    if [ -z "${DEMO:-}" ]; then echo "Cannot tell if demo mode is on. Run again with DEMO=on or DEMO=off."; exit 1; fi
  fi
elif [[ "$NOW" == *"does not exist"* ]]; then
  NOW=on
else
  echo "$NOW"; echo "Could not read the current settings from AWS, so nothing was changed."; exit 1
fi
DEMO="${DEMO:-$NOW}"
if [ "$DEMO" != "on" ] && [ "$DEMO" != "off" ]; then echo "DEMO must be on or off."; exit 1; fi
echo "Demo mode: $DEMO"
SETTINGS=("DemoMode=$DEMO")
if [ -n "${ALERT_EMAIL:-}" ]; then SETTINGS+=("AlertEmail=$ALERT_EMAIL"); fi
echo "1 of 3  Backend (tables, sign-in, API, timer) in $REGION"
sam deploy --region "$REGION" --stack-name "$STACK" --resolve-s3 --capabilities CAPABILITY_IAM \
  --no-confirm-changeset --no-fail-on-empty-changeset --parameter-overrides "${SETTINGS[@]}"
if [ "$DEMO" = "on" ]; then
  echo "2 of 3  Demo accounts and 45,000 made-up people (a few minutes the first time)"
  python3 scripts/seed.py
else
  echo "2 of 3  Skipped: demo mode is off, so no demo accounts or data were added"
fi
echo "3 of 3  Website"
python3 scripts/deploy_site.py
