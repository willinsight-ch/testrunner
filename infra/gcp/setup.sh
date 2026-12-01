#!/usr/bin/env bash
# Sets up the testrunner in Google Cloud. Made for the Google Cloud Shell (gcloud and terraform are
# already there, you are already logged in). No key files are created or exchanged.
#
#   bash setup.sh <project-id>            # shows what would be created (terraform plan), changes nothing
#   bash setup.sh <project-id> --apply    # creates it, after you type "yes"
#   bash setup.sh <project-id> --destroy  # removes the triggers, account and budget again (project stays)
#
# Idempotent: running it again only adds what is missing. Projects to test: terraform.tfvars, key "repos".
set -euo pipefail

PROJECT="${1:-}"
MODE="${2:-plan}"
HERE="$(cd "$(dirname "$0")" && pwd)"
[[ "$PROJECT" =~ ^[a-z][a-z0-9-]{4,28}[a-z0-9]$ ]] || { echo "usage: bash setup.sh <project-id> [--apply|--destroy]" >&2; exit 2; }
case "$MODE" in plan|--apply|--destroy) ;; *) echo "unknown option $MODE" >&2; exit 2 ;; esac

say() { printf '\n== %s\n' "$*"; }

say "1/5 Google login"
ACCOUNT="$(gcloud config get-value account 2>/dev/null || true)"
[ -n "$ACCOUNT" ] || { echo "not logged in: run 'gcloud auth login' (Cloud Shell does this for you)" >&2; exit 1; }
echo "logged in as $ACCOUNT"

say "2/5 Project $PROJECT"
if gcloud projects describe "$PROJECT" >/dev/null 2>&1; then
  echo "exists"
elif [ "$MODE" = "--apply" ]; then
  gcloud projects create "$PROJECT" --name="testrunner"
else
  echo "does not exist yet; --apply creates it"
fi

say "3/5 Billing account"
BILLING="$(gcloud billing projects describe "$PROJECT" --format='value(billingAccountName)' 2>/dev/null | sed 's#billingAccounts/##' || true)"
if [ -z "$BILLING" ]; then
  mapfile -t OPEN < <(gcloud billing accounts list --filter=open=true --format='value(name)' | sed 's#billingAccounts/##')
  if [ "${#OPEN[@]}" -eq 1 ]; then
    BILLING="${OPEN[0]}"
  elif [ "${#OPEN[@]}" -eq 0 ]; then
    echo "no open billing account: create one once at https://console.cloud.google.com/billing (needs a credit card)" >&2
    exit 1
  else
    gcloud billing accounts list --filter=open=true
    read -rp "Which billing account (ID)? " BILLING
  fi
  if [ "$MODE" = "--apply" ]; then
    gcloud billing projects link "$PROJECT" --billing-account="$BILLING"
  fi
fi
echo "billing account $BILLING"

TFVARS="$HERE/terraform.tfvars"
if [ ! -f "$TFVARS" ]; then
  sed -e "s/^project_id .*/project_id      = \"$PROJECT\"/" \
      -e "s/^billing_account .*/billing_account = \"$BILLING\"/" \
      "$HERE/terraform.tfvars.example" > "$TFVARS"
  echo "wrote terraform.tfvars (edit 'repos' to add projects)"
fi

say "4/5 GitHub connection (once, by click, no key)"
if [ "$MODE" = "--apply" ]; then
  gcloud services enable cloudbuild.googleapis.com --project "$PROJECT"
fi
cat <<EOF
Cloud Build reads the repositories through the "Google Cloud Build" GitHub App.
If not done yet: open the link, choose GitHub, install the app for the repositories in terraform.tfvars:
  https://console.cloud.google.com/cloud-build/triggers;region=global/connect?project=$PROJECT
EOF
if [ "$MODE" = "--apply" ]; then
  read -rp "Press Enter when the repositories are connected (or Ctrl+C to stop) "
fi

say "5/5 Terraform"
cd "$HERE"
terraform init -input=false >/dev/null
case "$MODE" in
  plan)      terraform plan -input=false ;;
  --apply)   terraform apply -input=false ;;    # asks "yes" before it changes anything
  --destroy) terraform destroy -input=false ;;  # asks "yes" too
esac
