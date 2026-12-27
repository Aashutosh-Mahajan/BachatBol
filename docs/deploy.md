# Hosting the demo

API on Google Cloud Run (Singapore), screens on Vercel, Postgres on Neon (Singapore).

**Nobody runs the steps from "Create" onwards without a verified approval.** Deploy only the `main`
commit the lead names. These steps leave Sarvam off:
`SARVAM_DAILY_CAP_PAISE=0` and no Sarvam key. Spoken answers were turned on later, with their own approval and a daily limit.

**Status:** live since 25 December 2026 at https://bachatbol.vercel.app, from `main` commit `1bf82d9`. The steps
below are the ones used for that first launch. Later releases reuse them from step 3, with a newer commit.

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

**Agreed:** `--min 0` until the day of judging, `--min 1` while judges use it, then back to 0. With `--min 0` the
first visitor waits for the API and the database to start.

## Values used below

Run everything in one terminal, from the root of a clean checkout of the named commit. The build
uploads this folder. Check it first, and stop if this lists any `.env`, key or other file you did not expect:

```bash
git status --short --ignored
```

```bash
export PROJECT_ID=fill-in-locally REGION=asia-southeast1 SERVICE=bachatbol-api
export WEB_ORIGIN=https://bachatbol.vercel.app
export BUCKET=bachatbol-build-$(openssl rand -hex 4)   # reuse the same name next time
export IMAGE="$REGION-docker.pkg.dev/$PROJECT_ID/bachatbol/api:$(git rev-parse --short HEAD)"
export BUILD_SA="bachatbol-build@$PROJECT_ID.iam.gserviceaccount.com"
export RUN_SA="bachatbol-run@$PROJECT_ID.iam.gserviceaccount.com"
```

Do not commit the real values.

## Create

### 1. Google project

The project already exists and runs other live services. So BachatBol gets its own names and its own two
accounts, each with rights only on BachatBol's items, and nothing that is already there is changed. List the
services, roles, accounts and buckets before you start, and compare afterwards.

```bash
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com --project="$PROJECT_ID"
gcloud iam service-accounts create bachatbol-build --project="$PROJECT_ID"
gcloud iam service-accounts create bachatbol-run --project="$PROJECT_ID"
gcloud artifacts repositories create bachatbol --repository-format=docker --location="$REGION" --project="$PROJECT_ID"
gcloud storage buckets create "gs://$BUCKET" --project="$PROJECT_ID" --location="$REGION" --uniform-bucket-level-access --public-access-prevention
gcloud artifacts repositories add-iam-policy-binding bachatbol --location="$REGION" --project="$PROJECT_ID" --member="serviceAccount:$BUILD_SA" --role=roles/artifactregistry.writer
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$BUILD_SA" --role=roles/storage.admin
```

Turning on these four services also turns on two that they need (IAM and Container Registry), and Google adds
its own service accounts with project-wide roles. Tell the project's owner first.

### 2. Database

In the Neon console, the account owner creates a project in **AWS Asia Pacific (Singapore)** with
**Postgres 17** and a database called `bachatbol`. Use the direct host name, without `-pooler`.

Neon's console-made roles skip row security, and the API refuses to start with one. This makes the API's
own role with SQL, then puts its address in Secret Manager. At the owner prompt, type the role that owns the database, as
shown in the Neon console. The owner types the Neon password at the prompt;
nothing secret is shown, saved to a file or passed on a command line.

```bash
bash docs/setup-database.sh
gcloud secrets add-iam-policy-binding bachatbol-database-url --project="$PROJECT_ID" --member="serviceAccount:$RUN_SA" --role=roles/secretmanager.secretAccessor
```

### 3. API, private first

Build the image with BachatBol's own build account. `gcloud run deploy --source` would need a project-wide role instead.

```bash
BUILD_CONFIG=$(mktemp)
cat > "$BUILD_CONFIG" <<EOF
steps:
- name: gcr.io/cloud-builders/docker
  args: [build, -t, $IMAGE, .]
images: [$IMAGE]
serviceAccount: projects/$PROJECT_ID/serviceAccounts/$BUILD_SA
logsBucket: gs://$BUCKET/logs
options: {logging: GCS_ONLY}
EOF
gcloud builds submit . --config="$BUILD_CONFIG" --project="$PROJECT_ID" --region="$REGION" --gcs-source-staging-dir="gs://$BUCKET/source"
```

Deploy it closed to the public, with a limit of 2 demo sessions an hour.

```bash
gcloud run deploy "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --image="$IMAGE" \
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

Use the `status.url` address everywhere. The other address that `gcloud run deploy` prints contains the project number.

Expect 200, 200, 429. Three 200s mean the limit can be dodged: stop. (It can also mean the UTC hour just changed, so run it once
more.) Then repeat from a second network: its first request must be 200. If it is 429, visitors share one limit: stop.
Check in the request log that Google saw two different addresses; `curl -6` on the same network did not give a second one.

Leave the API unused for 20 minutes and time the `/health` request again. Tell the lead before judging if it takes more than
about 5 seconds. (On 25 December: 4.2 seconds.)

Only when all of this passes, set the real limit and open it to the public:

```bash
gcloud run services update "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --update-env-vars=DEMO_SESSIONS_PER_HOUR=100
gcloud run services add-iam-policy-binding "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --member=allUsers --role=roles/run.invoker
```

`DIRECT_CLOUD_RUN=1` makes the hourly limits use the last forwarded address. It is right only while browsers call the
`run.app` address directly, never behind a Vercel rewrite or a load balancer. The limits themselves are in `api/README.md`.

If Google refuses the last command, the account has a policy against public services. Stop and ask;
do not work around it.

**Wait before testing.** Until the change has reached all of Google's servers, some of them still refuse the app's
own session tokens with a 401, while `/health` already works. On 25 December that lasted 79 seconds and failed 32 of the 61
checks. Send requests with one demo token, each on a new connection, and go on only after 60 in a row give 200:

```bash
TOKEN=$(curl -s -X POST "$API_URL/demo/session" | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
ok=0
while [ "$ok" -lt 60 ]; do
  code=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $TOKEN" "$API_URL/profile")
  if [ "$code" = 200 ]; then ok=$((ok+1)); else ok=0; echo "$code"; fi
  sleep 3
done
```

If tokens are still refused 8 minutes after opening, take the API offline (see Undo) and find out why.

### 4. Screens

The API address is built into the pages, so build again if it changes.

```bash
cd web && npm ci && NEXT_PUBLIC_API_BASE="$API_URL" npm run build
grep -rqF "$API_URL" out/_next && echo "API address is in the build"
vercel project create bachatbol                           # first time only
vercel link --cwd out --project bachatbol --yes
rm -f out/.env.local out/.gitignore                       # `vercel link` puts a token here
vercel deploy --cwd out --prod --yes
```

Keep the Vercel project unlinked from any GitHub repo. A linked repo would publish on every push, without these checks.

The production address Vercel prints must equal `WEB_ORIGIN`. If it differs, update `ALLOWED_ORIGINS` on the API.
Preview addresses are not allowed to call the API.

## Check the live demo

```bash
python3 evals/e2e/run_e2e.py --base-url "$API_URL"
```

- All 61 checks pass. If any fails, take the API offline first, then look for the cause.
- A request from any other web address is refused.
- On a phone-width browser at the Vercel address: sample alerts, Review, an expired session and the language switch.
- Spoken answers fail politely, with the text still shown, because the cap is 0.

## Release notes: calls and the new features

Migrations 051 and 052 run by themselves when the new API version starts. Everything below is off until it is set, so the
order is: API, agent, then screens.

1. **API.** Follow step 3 with the new commit, keeping the variables the service already has. Store the Voice Agents key
   (from the owner, never in chat or a file in this repo) as a secret and give it to `$RUN_SA`, then set it as
   `VOICE_AGENT_API_KEY`. Add `VOICE_AGENT_ORG_ID`, `VOICE_AGENT_WORKSPACE_ID`, `VOICE_AGENT_APP_ID` and
   `CALL_DAILY_CAP_PAISE` (5000 is ₹50, about 4 calls of full length). Calls also count towards `SARVAM_DAILY_CAP_PAISE`.
2. **Agent.** In the Sarvam dashboard, check that the draft's three tools use this API's address
   ([voice-agent.md](voice-agent.md)). Commit the draft and put its number in `VOICE_AGENT_VERSION`. Version 2 only reads
   sample sentences, so never use it for real accounts.
3. **Screens.** Add these to the build command in step 4. A flag that is left out hides its feature, including the ones
   that are live today: `NEXT_PUBLIC_VOICE_INPUT=1 NEXT_PUBLIC_VOICE_SETUP=1 NEXT_PUBLIC_RECEIPTS=1
   NEXT_PUBLIC_STATEMENTS=1 NEXT_PUBLIC_COACH=1 NEXT_PUBLIC_OWN_VOICE=1 NEXT_PUBLIC_CALL_COACH=1`. Each also needs its
   daily limit on the API ([api.md](api.md)).
4. **Check.** In the demo, call the coach and ask what is safe to spend. The amount you hear must match Home, and the same
   sentence must appear under "Exact answers from BachatBol".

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

After the event, set `--min 0`. The Google project runs other services, so **never delete it** to undo this. Remove only
BachatBol's items, by exact name: the service, repository, bucket, secret and two accounts. That, and deleting the Vercel or Neon project,
cannot be fully undone and needs its own approval.
