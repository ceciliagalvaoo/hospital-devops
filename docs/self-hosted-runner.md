# Self-hosted deployment runner

How the deployments of this project run on a self-hosted runner (Lab 11, Task 6, #350): which jobs run where, how the runner is installed, operated and removed, and the problems met. The experiments behind it are in [Lab 11 report](labs/lab11-runners/report.md); the pipeline itself is in [pipeline.md](pipeline.md). Evidence: [task6-runner.txt](labs/lab11-runners/evidence/task6-runner.txt), [task6-deployments.txt](labs/lab11-runners/evidence/task6-deployments.txt) and [task6-after-the-lab.txt](labs/lab11-runners/evidence/task6-after-the-lab.txt).

**Current state (2026-12-17):** the lab is over, `DEPLOY_RUNNER` is `ubuntu-latest` and no self-hosted runner is registered (§7). The sections below describe how the runner was set up and operated, to repeat it on another machine.

## 1. Which jobs run where

| Jobs | Runner | Why |
| --- | --- | --- |
| `ci.yml`: Version, Lint, Build, Unit tests, Integration tests, Coverage, Container, E2E, Publish, Verify image | GitHub-hosted (`ubuntu-latest`) | they run on every pull request, also from forks, so they must never reach a machine of ours; a fresh virtual machine per job makes every run reproducible, with the tools pinned in the workflow and nothing to maintain |
| `release.yml`: Version, Promote, GitHub Release | GitHub-hosted | they need only the registry and the GitHub API |
| `deploy.yml` (Deploy to `test` from `main`, the deployment of a release to `production`, the drills) | `${{ vars.DEPLOY_RUNNER \|\| 'ubuntu-latest' }}` | the only job that needs the target machine: on a self-hosted runner the environment stays running on it |
| `runner-maintenance.yml` | `${{ vars.DEPLOY_RUNNER }}`, only while it names a self-hosted runner | it cleans that machine (§5) |

A deployment never runs for a pull request: `deploy.yml` is called only after Publish on `main`, after Promote on a tag, or by hand by someone with write access. A deployment builds nothing; it runs the image published to GHCR.

## 2. Security

The repository is public, and GitHub recommends self-hosted runners only for private repositories: a pull request from a fork could add a workflow with `runs-on: hospital-deploy` and run code on the machine. While the runner is registered:

- **Fork pull requests need approval.** The setting *Require approval for fork pull request workflows* is "all external contributors", not only first-time ones (`gh api -X PUT repos/ceciliagalvaoo/hospital-devops/actions/permissions/fork-pr-contributor-approval -f approval_policy=all_external_contributors`). A workflow of an external pull request waits until a maintainer has read it.
- **One label only.** The runner was configured with `--no-default-labels`, so it has `hospital-deploy` and not `self-hosted`, `Linux` or `X64`: only a job that names it explicitly reaches it.
- **No administrator rights.** The service runs as the normal user, without passwordless `sudo`.
- **The deployments keep their approvals.** `production` still requires its reviewer and accepts only tags `v*`.

## 3. Installation

On the machine (WSL2 with systemd, Docker Desktop), in a folder of its own, `~/hospital-runner`:

```bash
V=2.339.1; F=actions-runner-linux-x64-$V.tar.gz
curl -o $F -L https://github.com/actions/runner/releases/download/v$V/$F
echo "54f810059f43463d2caf9d57fec2fc04fab8f57fd207c6d77be57ff7f07ba11f  $F" | sha256sum -c   # the checksum of the release
tar xzf $F && rm $F

# configured from a clean environment, so .path holds no folders of the interactive shell
TOKEN="$(gh api -X POST repos/ceciliagalvaoo/hospital-devops/actions/runners/registration-token --jq .token)"
env -i HOME=$HOME USER=$USER LANG=en_US.UTF-8 PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
  ./config.sh --url https://github.com/ceciliagalvaoo/hospital-devops --token "$TOKEN" \
  --name hospital-deploy --labels hospital-deploy --no-default-labels --unattended --work _work

# a Docker configuration for the runner without Docker Desktop's credential helper (§6, problem 3)
mkdir -p ~/.docker-runner && echo '{}' > ~/.docker-runner/config.json
echo "DOCKER_CONFIG=$HOME/.docker-runner" >> .env

sudo ./svc.sh install && sudo ./svc.sh start      # a systemd service that starts with the machine
gh variable set DEPLOY_RUNNER --body hospital-deploy
```

**Tools the deployment needs**, all on the runner's `PATH` (`.path`, `/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin`): bash 5.2, git 2.43, curl 8.5, OpenSSL 3.0 (the database password), Docker 28.5 with Compose 2.40. The actions (`checkout`, `upload-artifact`) run on the Node.js that comes with the runner. Free ports: 8100 (`production`), 8101 (`test`), 8110 to 8112 (the blue-green rehearsal).

## 4. Operating it

| Task | Command |
| --- | --- |
| state | `sudo ./svc.sh status`; `gh api repos/ceciliagalvaoo/hospital-devops/actions/runners --jq '.runners[] \| {name, status, busy}'` |
| logs | `journalctl -u actions.runner.ceciliagalvaoo-hospital-devops.hospital-deploy.service -f`; `~/hospital-runner/_diag/` |
| restart | `sudo ./svc.sh stop && sudo ./svc.sh start` |
| what is deployed | `docker ps --filter name=hospital-`; `cat _work/hospital-devops/hospital-devops/deploy/.deployed-{test,prod}` |
| change the tools' `PATH` | change it in a clean shell, run `./env.sh`, restart the service (only the service reads `.path`: [Lab 11 report](labs/lab11-runners/report.md) §4.3) |
| update | `sudo ./svc.sh stop`, download and verify the new release into the same folder over the old one (the registration in `.runner` and `.credentials` stays), `sudo ./svc.sh start`; the runner also updates itself when GitHub requires a newer version |

**When the runner is offline**, a deployment waits in the queue ("Waiting for a runner to pick up this job") and `main` is not deployed. Either start the machine, or move the deployments back with `gh variable set DEPLOY_RUNNER --body ubuntu-latest` and run the waiting run again.

## 5. Keeping the disk clean

`.github/workflows/runner-maintenance.yml` runs on Mondays at 04:17 UTC, and by hand with `gh workflow run runner-maintenance.yml`. Its job runs only while `DEPLOY_RUNNER` names a self-hosted runner, so it is skipped, not queued, when the deployments use `ubuntu-latest`. It reports the disk before and after and removes:

- the images of this project's repository (`ghcr.io/ceciliagalvaoo/hospital-devops`) that no container uses; the images of the live versions, and of the version a rollback returns to, are kept;
- dangling layers (`docker image prune`);
- runner logs in `_diag` older than 14 days.

It removes nothing else, because the machine is shared: in Lab 11, `docker system prune --all` with a filter on age also deleted the images and stopped containers of other projects ([Lab 11 report](labs/lab11-runners/report.md) §5.3).

## 6. Problems met in this project, and their fixes

1. **A new database password at every deployment.** `deploy.yml` wrote a `.env` with a random password every time, which is right for a runner that is thrown away. On the self-hosted runner, the second deployment to `test` failed: `password authentication failed for user "hospital"`, because the database volume kept the password of the first deployment (run [50040296682](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50040296682)). Fix: on a self-hosted runner, the password of the existing `.env` is kept.
2. **No rollback, because the record was cleaned.** The same run printed `deploying sha-fe7d067 (currently: nothing)`: `actions/checkout` cleans the workspace, which removed `deploy/.deployed-test`, so when the deployment failed there was nothing to return to, and `test` stayed down. Fix: `clean: ${{ env.EPHEMERAL == 'true' }}`, so the git-ignored records stay on a self-hosted runner. After both fixes, two deployments in a row passed ("currently: sha-68ec30c"), and the unhealthy drill rolled back to the previous version (runs [50041032501](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50041032501) and [50041139567](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50041139567)).
3. **Docker Desktop's credential helper.** `~/.docker/config.json` names `"credsStore": "desktop.exe"`, a Windows program that is not on the service's `PATH`, so pulling an image that is not on the machine fails (reproduced in Lab 11, scenario 5, and again here with `docker run` of a missing image). Fix: the runner's `.env` sets `DOCKER_CONFIG` to a configuration of its own, without a credential store. The published image is public, so no login is needed.
4. **The blue-green rehearsal of an earlier deployment.** The rehearsal starts a pair from the version `latest` and switches it to the new version. On a persistent machine the pair of the previous deployment, with its newer schema, would still be there. Fix: the rehearsal starts from nothing every time (`deploy-bluegreen.sh down` first), and `down` now removes the pair even when its records are gone.
5. **A deployment from an older tag runs that tag's workflow.** The deployment of `0.4.0` to `production` was started from the tag `v0.4.0`, because `production` accepts only tags, so it ran the `deploy.yml` of `v0.4.0`, from before fixes 1 and 2. It deployed correctly, but its clean checkout removed the records of `test` and the blue-green pair. Recovered by removing the `test` environment and the pair, whose data is disposable; the next deployment started them again. Releases from `v1.0.0` on contain the fixes.

## 7. The lifecycle on the runner, and after the lab

| What | Run | Result on `hospital-deploy` |
| --- | --- | --- |
| a push to `main` (the merge of #359) deploys to `test` | [50048368547](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50048368547) | `sha-3e90f45` live on port 8101; the blue-green switch lost 0 of 140 requests |
| a release deploys to `production` after its approval | [50041760683](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50041760683) | `0.4.0` from the tag `v0.4.0`, approved by the required reviewer, live on port 8100 |
| the unhealthy drill | [50041139567](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50041139567) | rolled back to `sha-fe7d067` |
| the maintenance | [50049897089](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50049897089) | removed `sha-68ec30c`, `sha-fe7d067` and the drill's image; kept the images in use; images 25 → 21 (4.04 GB → 3.90 GB), containers and volumes unchanged |

The runner is a personal laptop: it is not always on, and the repository is public. So after the lab, on 2026-12-17 ([task6-after-the-lab.txt](labs/lab11-runners/evidence/task6-after-the-lab.txt)):

- `DEPLOY_RUNNER` was set back to `ubuntu-latest`, so `main` is deployed again to an ephemeral environment on a GitHub-hosted runner (Option A in [pipeline.md](pipeline.md) §8) and is never stuck waiting for an offline machine. The maintenance workflow is then skipped.
- The runner was removed (the API lists 0 runners), with its folder and its Docker configuration: `sudo ./svc.sh stop && sudo ./svc.sh uninstall`, then `./config.sh remove --token "$(gh api -X POST repos/ceciliagalvaoo/hospital-devops/actions/runners/remove-token --jq .token)"`, and the environments on the machine, first, with `docker compose --project-name hospital-<test|prod> --env-file .env --file deploy/compose.yml down --volumes` in the runner's workspace.
- The stricter approval of fork pull requests stays.

To use a self-hosted runner again, for example on a team server that is always on, repeat §3 on that machine with its own label and set `DEPLOY_RUNNER` to it.
