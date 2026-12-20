# Deployment

How the application is deployed, which strategies it uses and why, and how to go back to a previous version. It is the result of Lab 9, Task 7 (#289–#292); the scripts are in [`deploy/`](../deploy/README.md) and the measurements in [`docs/labs/lab09-delivery/evidence/`](labs/lab09-delivery/evidence/).

## 1. What is deployed

The unit of deployment is the **image published to GHCR** by the CI pipeline: `ghcr.io/ceciliagalvaoo/hospital-devops:<version>`, where the version is a release (`0.3.0`), a development version (`0.4.0-dev.174`) or a commit tag (`sha-934466f`) ([versioning.md](versioning.md), [publishing.md](publishing.md)). The same image goes to every environment; only the configuration differs. Nothing is built during a deployment.

A deployment always runs the **migrations of the new version** before that version serves requests, and checks readiness with the `/health` endpoint, which answers HTTP 200 only when the application can reach its database. In every environment the application, its database and the blue-green router have the restart policy `unless-stopped` (NFR-02, #153): a crashed application process is started again by Docker, without a new deployment.

## 2. Environments

| Environment | Where | Compose project | Address | Strategy | Data |
| --- | --- | --- | --- | --- | --- |
| `test` | developer's machine | `hospital-test` | <http://localhost:8101> | regular | its own database volume |
| `prod` | developer's machine | `hospital-prod` | <http://localhost:8100> | regular | its own database volume |
| `prod` with blue-green | developer's machine | `hospital-bluegreen` | <http://localhost:8110> (blue 8111, green 8112 for tests) | blue-green | one database for blue and green |
| ephemeral | GitHub-hosted runner, on every push to `main` | `hospital-test` and `hospital-bluegreen` | the runner's `localhost` | both, verified | created and removed in the run |

There is no server outside the developer's machine: the "production" environments run locally with Docker Compose, as the lab allows, and the pipeline deploys to an ephemeral environment on the runner ([ci.md](development/ci.md)). Credentials come from `.env` (never committed); the blue-green environment also needs `CSRF_SECRET`, shared by blue and green ([authentication.md](development/authentication.md)).

## 3. Strategies

### 3.1 Regular deployment

`deploy/deploy-regular.sh <version> [test|prod]` stops the running version and starts the new one after its migrations, waits for the health check, sends a smoke test (`/health` and `/login`, ten times each), records the version in `deploy/.deployed-<environment>`, and deploys the previous version again when the verification fails. It is used for `test` and for promoting a version from `test` to `prod`.

### 3.2 Blue-green deployment

`deploy/deploy-bluegreen.sh <version>` applies the migrations of the new version, deploys it to the **idle** environment, waits for its health check and tests it through its own port while users still reach the live environment; only then does `deploy/switch.sh` point nginx at it, with a graceful reload. The previous environment keeps running, so the **rollback is one switch back**. When the idle environment does not become healthy or fails the smoke test, nothing is switched. It is the strategy for production.

### 3.3 Why these two

| Criterion | This application | Consequence |
| --- | --- | --- |
| **Tolerance to downtime** | Receptionists book appointments and doctors record consultations during working hours; a few seconds without answers interrupt a booking, a minute interrupts the front desk. | Production needs a zero-downtime strategy. The measured regular deployment leaves users without answers for 3.2 to 3.6 s, and a failed one for about 58 s. |
| **How risky releases are** | Every release passes 100 % line and branch coverage, end-to-end tests and the published-image checks, but a deployment can still fail (a migration, the configuration, a version older than the schema). | A failed release must never reach users and must be undone in seconds: blue-green tests the new version before any user sees it and rolls back with one switch. |
| **Resources** | One small FastAPI process and one PostgreSQL database. | Two application environments cost one more small container; the database is shared, so blue-green costs little. |
| **Backward compatibility** | Sessions are stored in the database, and versions only add tables or columns (expand); both versions can run against the same schema. | Two versions can share the database during a switch, which blue-green needs; with the shared `CSRF_SECRET`, open forms stay valid across a switch. |
| **Team size** | One developer, who also approves releases. | Simple scripts that one person can run and understand; no cluster to operate. |
| **Need for experiments** | None: hospital staff must get one behaviour, and the product decisions are taken by the Product Owner. | No A/B testing. |

**Why not the others.** **Canary** gives a share of the traffic to the new version to measure it under real use; with a handful of staff users, a 5 % share is too few requests to decide anything, and staff must not see different behaviour at the same desk. **Rolling** replaces several instances one by one; the application runs one instance, so rolling would be a blue-green with more steps, and it rolls back gradually instead of at once. **A/B testing** answers a business question with real users, which this application does not have, and experimenting on hospital staff would need their consent.

**When the choice would change.** With many instances behind a load balancer, rolling deployments would replace them without doubling the resources. With many users and releases whose risk shows only under real traffic, a canary in front of blue-green would limit the users exposed to a bad version. If a release needed a breaking schema change, blue-green would no longer be zero-downtime without the expand/contract steps below.

## 4. Database changes: expand/contract

Blue and green share one database, and the regular deployment rolls back to the previous version against the same database, so the schema must work with **both** the live and the new version:

1. **Expand:** a migration only adds what the new version needs (a table, a nullable column, a column with a default); the previous version ignores it. Migrations `0004`–`0006` are of this kind.
2. **Deploy** the version that uses it, and keep the previous one available for the rollback.
3. **Contract** in a later release, when no running or rollback version uses the old structure any more: remove the old column or table.

A rename, for example, is an expand (add the new column and copy the data), a deployment that writes both, and a contract (drop the old column) in a later release.

**What a rollback can and cannot do.** The migrations run forward only; a rollback deploys the previous image but does not undo a migration. A version **older than the schema** cannot be deployed with the regular script: its migration step does not know the newer revision (`Can't locate revision identified by '0006'`), and the script rolls back to the version it replaced ([evidence](labs/lab09-delivery/evidence/task7-regular-older-than-schema.txt)). With blue-green this does not affect the rollback, because the previous environment is still running and the switch does not run migrations. Going further back than the previous environment is a **forward fix**: release a new version instead.

## 5. Evidence

| Measurement | Result | Evidence |
| --- | --- | --- |
| Promotion from `test` to `prod` | `0.4.0-dev.174` deployed and verified in `test` while `prod` stayed on `0.3.0`, then promoted | [task7-regular-promotion.txt](labs/lab09-delivery/evidence/task7-regular-promotion.txt) |
| Downtime of a regular deployment | 32 and 36 requests without an answer at one request per 0.1 s: about 3.2 s and 3.6 s | [task7-regular-downtime.txt](labs/lab09-delivery/evidence/task7-regular-downtime.txt) |
| A failed regular deployment | rolled back automatically, after about 58 s without service | [task7-regular-rollback.txt](labs/lab09-delivery/evidence/task7-regular-rollback.txt) |
| A version older than the schema | refused by its migration step and rolled back | [task7-regular-older-than-schema.txt](labs/lab09-delivery/evidence/task7-regular-older-than-schema.txt) |
| Blue-green deployment under traffic | 400 requests, none failed: 240 answered by blue, then 160 by green | [task7-bluegreen-switch.txt](labs/lab09-delivery/evidence/task7-bluegreen-switch.txt) |
| Blue-green rollback | one switch in 2.8 s, no failed request | [task7-bluegreen-rollback.txt](labs/lab09-delivery/evidence/task7-bluegreen-rollback.txt) |
| A failed blue-green deployment | the switch refused; users received 536 answers, all HTTP 200 | [task7-bluegreen-rollback.txt](labs/lab09-delivery/evidence/task7-bluegreen-rollback.txt) |
| Sessions and open forms across a switch | sessions kept; open forms accepted with the shared `CSRF_SECRET`, refused without it | [task7-bluegreen-sessions.txt](labs/lab09-delivery/evidence/task7-bluegreen-sessions.txt) |
| Deployment in the pipeline | run 46754282271 on `main`: `sha-934466f` deployed regularly and with blue-green, 131 requests, none failed; run 46752554095: a missing version fails the job | [ci.md](development/ci.md) |
| The rollback procedure of §6, followed as written | the previous version live again, every check HTTP 200; step 6.1 revised after the first run (§6.4) | [task7-rollback-procedure.txt](labs/lab09-delivery/evidence/task7-rollback-procedure.txt), [first run](labs/lab09-delivery/evidence/task7-rollback-procedure-first.txt) |

## 6. Rollback procedure

For one person, alone, at 3 a.m., in the repository folder on the machine that runs production, in a bash shell (WSL or Git Bash on Windows). Read each step to the end before typing.

### 6.1 Which version runs?

```bash
deploy/deploy-bluegreen.sh status          # "live: green" and the version of each environment
for i in 1 2 3 4 5; do curl -s -o /dev/null -w '%{http_code} %header{x-environment}\n' http://localhost:8110/health; done
```

`status` shows the last switch; the five requests show which environment really answers users. They must agree. Right after a switch, one request can still come from the previous environment, because nginx lets its old workers finish (about 0.2 s): if they disagree, wait a few seconds and send the requests again. If you use the regular environment instead: `cat deploy/.deployed-prod` and `curl -s http://localhost:8100/health`.

Write down the live environment, its version, and the version of the other environment: the other one is where you go back to.

### 6.2 Go back

**Blue-green, the other environment still runs the previous version** (the normal case, right after a bad deployment):

```bash
deploy/switch.sh blue                      # the environment that is NOT live now (blue or green)
```

It takes a few seconds and no request is lost. Do not run `deploy-bluegreen.sh` now: it would run migrations and replace the idle environment.

**Blue-green, the other environment no longer runs a good version**, or **the regular environment**: deploy the last good version by its tag, which you find in the status of §6.1, in the GitHub Releases, or in the job summary of an earlier `CI` run on `main`:

```bash
deploy/deploy-bluegreen.sh 0.4.0-dev.176   # or: deploy/deploy-regular.sh 0.4.0-dev.176 prod
```

If the script says `Can't locate revision identified by ...`, that version is older than the database schema (§4) and cannot be deployed: stop, keep the version that runs, and fix forward with a new release in the morning.

### 6.3 Check that it worked

```bash
deploy/deploy-bluegreen.sh status          # "live:" is now the environment you switched to
for i in 1 2 3 4 5; do curl -s -o /dev/null -w '%{http_code} %header{x-environment}\n' http://localhost:8110/login; done
```

Every line must be `200` and the environment you switched to. Then open <http://localhost:8110/login> in a browser and log in. If something still fails, look at the logs of the live environment (`docker compose -p hospital-bluegreen logs --tail 50 green`, or `blue`) and keep the previous environment running: do not run `deploy/deploy-bluegreen.sh down`, which deletes the data.

Write in the work log what was deployed, what failed, which version runs now and at what time.

### 6.4 The procedure, followed once

The procedure was followed on 2026-12-01 in the blue-green environment, after a deployment of `sha-934466f` over `0.4.0-dev.176`. The first time ([task7-rollback-procedure-first.txt](labs/lab09-delivery/evidence/task7-rollback-procedure-first.txt)), the rollback worked in 1.8 s, but step 6.1 showed `live: green` while a single request was still answered by blue: it was sent right after the deployment's switch, before nginx's old workers had finished (measured: 0.16 s to 0.21 s). Step 6.1 now sends several requests and explains the difference. The revised procedure was then followed from the start as written ([task7-rollback-procedure.txt](labs/lab09-delivery/evidence/task7-rollback-procedure.txt)): the status and the requests agreed on green, the switch to blue took effect, and every request of 6.3 answered HTTP 200 from blue. The browser login of 6.3 was not done in that run: the environment had just been created and production images do not seed accounts, so there was no staff account; the requests and the log of the live environment were the checks.
