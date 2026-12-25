# Hosting the demo

API on Google Cloud Run (Singapore), screens on Vercel, Postgres on Neon (Singapore).

**Nobody runs the steps from "Create" onwards without a verified approval.** Deploy only the `main`
commit the lead names. Sarvam stays off: `SARVAM_DAILY_CAP_PAISE=0` and no Sarvam key.

## Before the first deploy

`main` must contain:

- the settable visitor limits (`api/shared-wifi`) and the five screen fixes;
- allowed web origins (`ALLOWED_ORIGINS`), the real visitor address behind Cloud Run, and `$PORT` (task 12);
- a Dockerfile that builds without BuildKit, or a build that turns BuildKit on. Today's Dockerfile uses
  `RUN --mount`. `services/` is on `main` now, so a plain `COPY services/ services/` can replace it.

Cloud Run adds the address it saw to the **end** of `X-Forwarded-For`, and keeps what the visitor sent in
front of it. The first value can be faked, so the limits must not use it.

## What it costs

Prices are Google's list prices for `asia-southeast1`, read on 25 December 2026, for 1 vCPU and 512 MiB
over 30 days. They leave out Google's free monthly allowance, tax and data transfer.

| Setup | Cloud Run, 30 days |
| --- | --- |
| No instance kept on (`--min 0`) | $0 while idle; about $0.13 per busy hour |
| One instance kept on (`--min 1`) | about $13.61 (about $0.45 a day), plus busy time |
| Ceiling: two instances busy all day, every day (`--max 2`) | about $183 |

- Neon's Free plan has 100 compute hours, 1 GB of storage and 5 GB of transfer per project per month. If the
  compute hours run out, the database stops until the next month.
- Data sent out within Asia is $0.12 per GB. Stored images and builds should cost cents, but were not priced here.
- A Google budget sends an email. It does **not** stop spending. `--max 2` is the real limit.

**Proposal:** `--min 0` until the day of judging, `--min 1` while judges use it, then back to 0. With `--min 0` the
first visitor waits for the API and the database to start.

## Values used below

Run everything in one terminal, from the root of a clean checkout of the named commit. A `--source` build
uploads this folder. Check it first, and stop if this lists any `.env`, key or other file you did not expect:

```bash
git status --short --ignored
```

```bash
export PROJECT_ID=choose-a-new-id REGION=asia-southeast1 SERVICE=bachatbol-api
export BILLING_ACCOUNT=fill-in-locally
export WEB_ORIGIN=https://choose-a-name.vercel.app
```

Do not commit the real values.

## Create

### 1. Google project

A new project keeps this apart from everything else, and can be removed in one step.

```bash
gcloud projects create "$PROJECT_ID"
gcloud billing projects link "$PROJECT_ID" --billing-account="$BILLING_ACCOUNT"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com --project="$PROJECT_ID"
export PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$PROJECT_NUMBER-compute@developer.gserviceaccount.com" --role=roles/run.builder --condition=None
gcloud iam service-accounts create bachatbol-api --project="$PROJECT_ID"
export RUN_SA="bachatbol-api@$PROJECT_ID.iam.gserviceaccount.com"
```

### 2. Database

In the Neon console, the account owner creates a project in **AWS Asia Pacific (Singapore)** with
**Postgres 17** and a database called `bachatbol`. Use the direct host name, without `-pooler`.

Neon's console-made roles skip row security, and the API refuses to start with one. This makes the API's
own role with SQL, then puts its address in Secret Manager. The owner types the Neon password at the prompt;
nothing secret is shown, saved to a file or passed on a command line.

```bash
bash docs/setup-database.sh
gcloud secrets add-iam-policy-binding bachatbol-database-url --project="$PROJECT_ID" --member="serviceAccount:$RUN_SA" --role=roles/secretmanager.secretAccessor
```

### 3. API, private first

Deploy it closed to the public, with a limit of 2 demo sessions an hour.

```bash
gcloud run deploy "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --source=. \
  --service-account="$RUN_SA" --no-allow-unauthenticated \
  --cpu=1 --memory=512Mi --concurrency=20 --min=0 --max=2 --timeout=30 \
  --set-secrets=DATABASE_URL=bachatbol-database-url:1 \
  --set-env-vars="SARVAM_DAILY_CAP_PAISE=0,DIRECT_CLOUD_RUN=1,DEMO_SESSIONS_PER_HOUR=2,ALLOWED_ORIGINS=$WEB_ORIGIN"
export API_URL=$(gcloud run services describe "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --format='value(status.url)')
time curl -fsS -H "Authorization: Bearer $(gcloud auth print-identity-token)" "$API_URL/health"
```

Check which forwarded address counts. Each request fakes a different first address:

```bash
for i in 1 2 3; do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST -H "X-Forwarded-For: 192.0.2.$i" \
    -H "Authorization: Bearer $(gcloud auth print-identity-token)" "$API_URL/demo/session"
done
```

Expect 200, 200, 429. Three 200s mean the limit can be dodged: stop. (It can also mean the UTC hour just changed, so run it once
more.) Then repeat from a second network: its first request must be 200. If it is 429, visitors share one limit: stop.

Leave the API unused for 20 minutes and time the `/health` request again. Tell the lead before judging if it takes more than
about 5 seconds.

Only when all of this passes, set the real limit and open it to the public:

```bash
gcloud run services update "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --update-env-vars=DEMO_SESSIONS_PER_HOUR=100
gcloud run services add-iam-policy-binding "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --member=allUsers --role=roles/run.invoker
```

`DIRECT_CLOUD_RUN=1` makes the hourly limits use the last forwarded address. It is right only while browsers call the
`run.app` address directly, never behind a Vercel rewrite or a load balancer. The limits themselves are in `api/README.md`.

If Google refuses the last command, the account has a policy against public services. Stop and ask;
do not work around it.

### 4. Screens

The API address is built into the pages, so build again if it changes.

```bash
cd web && npm ci && NEXT_PUBLIC_API_BASE="$API_URL" npm run build
grep -rqF "$API_URL" out/_next && echo "API address is in the build"
vercel deploy out --prod
```

The production address Vercel prints must equal `WEB_ORIGIN`. If it differs, update `ALLOWED_ORIGINS` on the API.
Preview addresses are not allowed to call the API.

## Check the live demo

```bash
python3 evals/e2e/run_e2e.py --base-url "$API_URL"
```

- All 61 checks pass.
- On a phone-width browser at the Vercel address: sample alerts, Review, an expired session and the language switch.
- Spoken answers fail politely, with the text still shown, because the cap is 0.

## Undo

```bash
# API: go back to an earlier version
gcloud run revisions list --service="$SERVICE" --project="$PROJECT_ID" --region="$REGION"
gcloud run services update-traffic "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --to-revisions=REVISION_NAME=100
# Screens: go back to the previous deployment
vercel rollback
# Take the API offline without deleting anything
gcloud run services remove-iam-policy-binding "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --member=allUsers --role=roles/run.invoker
```

The first API version has nothing to go back to: take it offline instead. Database changes are not undone by
going back to an earlier version.

After the event, set `--min 0`. Deleting the Google project, the Vercel project and the Neon project removes
everything and cannot be fully undone, so it needs its own approval.
