# Deployment environments

Lab 9, Task 7. The full description, the choice of strategies and the rollback procedure are in
[docs/deployment.md](../docs/deployment.md) (#292); this file is the short reference for the
scripts in this folder.

| Environment | Compose project | URL |
| --- | --- | --- |
| `test` | `hospital-test` | <http://localhost:8101> |
| `prod` | `hospital-prod` | <http://localhost:8100> |

Each environment runs `compose.yml` with its own database volume and the image published to
GHCR (`ghcr.io/ceciliagalvaoo/hospital-devops:<version>`); nothing is built. The database
credentials come from the repository's `.env`.

```bash
deploy/deploy-regular.sh <version> test    # for example 0.4.0-dev.174 or 0.3.0
deploy/deploy-regular.sh <version> prod    # promote the same version after it passed in test
cat deploy/.deployed-prod                  # the version that runs in prod
deploy/probe.sh http://localhost:8100/health 300 0.1   # requests during a deployment
```

`deploy-regular.sh` applies the migrations of the version, waits for the health check of the
container (`/health`, which needs the database), sends a smoke test (`/health` and `/login`, ten
times each, every answer HTTP 200) and records the version. When the verification fails, it
deploys the previous version again and exits with an error.

A version older than the database schema cannot be deployed: its migration step does not know
the newer revision and fails, and the script rolls back (`docs/labs/lab09-delivery/evidence/`).

## Blue-green

`bluegreen.yml` runs the Compose project `hospital-bluegreen`: one database, the environments
`blue` (direct port 8111) and `green` (8112), and nginx on <http://localhost:8110>, the only
entrance for users, which says in the `X-Environment` header which environment answered. It
needs `CSRF_SECRET` in `.env` (see `.env.example`), shared by both environments.

```bash
deploy/deploy-bluegreen.sh init <version>   # both environments run <version>, blue is live
deploy/deploy-bluegreen.sh <version>        # migrations, idle environment, health, smoke test, switch
deploy/deploy-bluegreen.sh status           # which one is live and what each runs
deploy/switch.sh blue                       # the rollback: switch back, the old one still runs
deploy/deploy-bluegreen.sh down             # remove the environments and their data
```

Nothing changes for users until the switch; when the idle environment does not become healthy
or fails the smoke test, nothing is switched.

`broken.Dockerfile` builds a release that never becomes healthy, only to demonstrate the
rollback (here and in the `unhealthy` drill of `.github/workflows/deploy.yml`); it is never
published.

## Deploying from a release (Lab 10, Option D)

Every GitHub Release carries the files that deploy its version on any machine with Docker:
`compose.yml`, `deploy-regular.sh`, `lib.sh` and `env.example`. Nothing else from the repository
is needed, and the image is pulled from GHCR:

```bash
mkdir hospital && cd hospital
gh release download v0.4.0-rc.1 --repo ceciliagalvaoo/hospital-devops
cp env.example .env        # set POSTGRES_PASSWORD and CSRF_SECRET (openssl rand -hex 32)
chmod +x deploy-regular.sh
ENV_FILE=.env ./deploy-regular.sh 0.4.0-rc.1 prod   # http://localhost:8100, or test: 8101
docker ps
curl http://localhost:8100/health
```

The script verifies the deployment with the health check and the smoke test, and rolls back to
the previously deployed version when the verification fails.

To remove an environment and its data: `docker compose -p hospital-test -f deploy/compose.yml down -v`.
