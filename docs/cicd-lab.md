# Lab 10: A complete CI/CD pipeline with GitHub Actions

Report of Lab 10 on the Hospital Management System (issues #309 to #314, Sprint 3). Every number below comes from a recorded run, between 2026-12-10 and the release of `v0.4.0`. The design and the operating guide of the pipeline are in [pipeline.md](pipeline.md), and this report links to its sections instead of repeating them. Evidence files are in [lab10-evidence/](lab10-evidence/). The pages of GitHub (the environments, the ruleset, the package, the releases, the approval and the deployments) are recorded as the output of the GitHub CLI in [task7-github-settings-and-pages.txt](lab10-evidence/task7-github-settings-and-pages.txt). Screenshots: the run graphs (Task 1), the settings of `production` (Task 3), the package page and the pre-release (Task 4), and the approval and the deployments of `production` (Task 5).

How the lab's names map onto this project:

| Lab | This project |
| --- | --- |
| `pipeline.yml` | `.github/workflows/ci.yml` (the workflow is named `CI`) |
| `ci/version.sh` | `scripts/image_metadata.py`, with its own unit tests |
| the jobs `image` + E2E | `Container` (build once, smoke tests, hand-over) and `E2E` (browser tests against the container) |
| `deploy/deploy.sh <env> <version>` | `deploy/deploy-regular.sh <version> <test\|prod>` (Lab 9) |
| `APP_API_KEY` | `CSRF_SECRET`, the key that signs the CSRF tokens |
| ports 8081 (test) and 8080 (production) | 8101 and 8100 |

## Task 0: Plan the pipeline

The commands were checked by hand first and then turned into the scripts of `ci/` ([pipeline.md](pipeline.md) §1 and §2): build in 9 s, 274 unit tests, 971 integration tests, 100 % coverage of 1610 statements and 280 branches, the image with its labels, `/health` answering 200 (503 without a database), and 43 browser tests. The design table, with the final job names, is [pipeline.md](pipeline.md) §3.

Two deviations from the lab's design, both deliberate:

- **`Lint` is a separate job.** Ruff runs beside the stages and does not need the build.
- **`Container` and `E2E` do not wait for the test jobs.** They need only `Version`, so a pull request gets every result in one run. The order that matters is kept by `Publish`, which needs every check.

## Task 1: Continuous Integration: build and test jobs

Evidence: [pipeline.md](pipeline.md) §5.

- Green run [48431520194](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48431520194), graph: [task1-graph-green.png](lab10-evidence/task1-graph-green.png).
- Red run [48434143076](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48434143076) of the throw-away pull request #330, graph: [task1-graph-red.png](lab10-evidence/task1-graph-red.png).
- `--log-failed`: [task1-log-failed.txt](lab10-evidence/task1-log-failed.txt).

The ruleset of `main` requires all eight pull-request jobs ([pipeline.md](pipeline.md) §4). A failed check left #330 and #335 `BLOCKED` (`gh pr view --json mergeStateStatus`), and the merge box of a pull request refuses the merge until every required check has passed: [the ruleset and the merge states](lab10-evidence/task7-github-settings-and-pages.txt), part 2.

### Observations (1.2)

1. **Parallel and waiting jobs.**
   - In parallel: `Unit tests` and `Integration tests` (both `needs: build`), and beside them `Lint` and `Version → Container → E2E`.
   - Waiting: `Coverage` (`needs: [unit, integration]`), and `Publish`, which needs every check.
   - The cause is the `needs:` line of each job. A job without `needs` starts at once.
2. **Where `build` gets `VERSION`.** From `needs.version.outputs.version`: the `Version` job runs `scripts/image_metadata.py` once and exposes its result as job outputs.
3. **Step times.** The log shows the time of each step next to its name, and the timestamp of every line. In run [48529605860](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48529605860), the longest steps were:
   - the test step of `Integration tests` (59 s);
   - the smoke tests and journeys of `Container` (52 s);
   - the browser tests of `E2E` (48 s).
4. **Files across jobs.** A job does not see the files of another job. Every job starts on a new runner and checks out the repository again, so `E2E` cannot use the image that `Container` built until it downloads the `tested-image` artifact and runs `docker load`. `Coverage` likewise downloads the coverage data of the two test jobs: without the download, `ci/coverage.sh` finds no data. The proof is that these two download steps exist and are needed; I did not add a separate `ls` step.

**Optional 1.4 (matrix).** Not done. The application runs on one Python version, the one of its image, so a second version would test a runtime that is never deployed.

**Optional 1.5 (hand over the build output).** Done for the image, not for the Python packages:

- The image is built once and handed over as the `tested-image` artifact, because a rebuild would produce different bytes than the ones that were tested.
- The Python packages are installed again in each job from the pip cache, which takes a few seconds and has nothing to verify.

Hand over the output when its identity matters, as with a release artifact. Rebuild when the build is cheap and deterministic enough.

### Questions

1. **Workflow, job, step.**
   - A *workflow* is one YAML file with its triggers: `ci.yml`, run on a pull request or a push to `main`.
   - A *job* is a group of steps on one runner: `Unit tests`.
   - A *step* is one command or action inside a job: `run: ci/test.sh unit`.
2. **Why jobs do not share files.** Each job runs on its own fresh virtual machine, so jobs can run in parallel, on different machines, and be re-run alone. Data is handed over on purpose:
   - small values through job outputs (the version);
   - files through artifacts (the image, the coverage data);
   - published results through the registry (the tested image, read by the release workflow).
3. **`concurrency` with `cancel-in-progress`.** It saves runner time: a newer push to a pull request makes the older run useless, so it is cancelled (drill: run [48536202004](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48536202004), "Canceling since a higher priority waiting request for ci-335 exists"). It is enabled only for pull requests (`cancel-in-progress: ${{ github.event_name == 'pull_request' }}`), because every run on `main` publishes and deploys one merged commit. Cancelling one would leave a commit of `main` without its tested image, and a tag on it could not be released.
4. **Why `upload-artifact` uses `if: always()`.** The results matter most when a step fails. Without `always()`, a failed test step skips the upload, and the JUnit report, the coverage data and the Playwright traces of the failure are lost.

## Task 2: Versioning and the Docker image

Evidence: [pipeline.md](pipeline.md) §6.

- The image is pushed only from `main`, after every check: run [48507573095](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48507573095), where `Publish` started after `Coverage` finished.
- The labels read back from GHCR: [task2-image-labels.txt](lab10-evidence/task2-image-labels.txt).
- The pull-request runs show the version `X.Y.Z-ci.N` and no image name.

| Rule (2.3) | Where it is implemented |
| --- | --- |
| the version is derived from git, never typed in | `scripts/image_metadata.py`, from the latest version tag and the run number |
| the image is built once per commit | `Container`; nobody else builds it |
| only a tested image is pushed | `Publish` needs every check, and pushes the image of the `tested-image` artifact |
| nothing is pushed from a pull request | `if: github.event_name == 'push' && github.ref == 'refs/heads/main'` on `Publish`, `Verify image` and `Deploy to test` |
| a release is a tag, and a tag does not rebuild | `release.yml`: `Promote` adds names with `docker buildx imagetools create` |

**Job outputs (2.2).** `needs.version.outputs.*` is used by:

- `Build` (the version);
- `Container` (the version label);
- `Publish` (the names and the commit tag);
- `Verify image` and `Deploy to test` (the commit tag);
- in `release.yml`, by `Promote`, `Deploy` and `GitHub Release`.

If each job computed the version itself, two jobs could disagree: a tag pushed between two jobs, or a run number read differently. The image could then carry a label other than the name it is published under. Computed once, every job uses the same values.

### Questions

1. **Why build first and push later.** The image must be pushed only after it passed every test. If the build step pushed it, an image that fails the smoke tests or the browser tests would already be in the registry, under a name that says "tested". Here `Container` builds it and saves it as an artifact, the tests run against it, and `Publish` pushes those same bytes once all checks passed. Run [48533846219](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48533846219) (failing browser test) shows it: nothing was published.
2. **`github` context and job outputs.**
   - From the `github` context: the event (`github.event_name`), the branch or tag (`github.ref`), the commit (`github.sha`, also the `revision` label), and the run number.
   - From job outputs: the version, the channel, the names and the image repository.

   The image name is an output so that it is written in one place. A copy in each job can drift (a renamed repository, a typo), and then `Publish` would push a name that `Verify image` or the release does not look for.
3. **The dev version inside a released image.** The `version` label of `0.4.0-rc.1` is `0.4.0-dev.247`, the version the image was built as ([task4-deploy-drills.txt](lab10-evidence/task4-deploy-drills.txt), part 6). Changing it would need a rebuild, which would release bytes that were never tested. The project keeps the label as it is, and links both through the commit:
   - the `revision` label holds the commit;
   - the registry names of that commit (`sha-61f76e3`, `0.4.0-rc.1`) share one digest;
   - the GitHub Release names the commit.

   A running container answers "which release am I" through the name it was started from ([publishing.md](publishing.md) §5).

## Task 3: Secrets, variables and environments

The inventory, the environments and the demonstration are in [pipeline.md](pipeline.md) §7, with the log [task3-secrets-demo.txt](lab10-evidence/task3-secrets-demo.txt). The settings of `production` (required reviewer, the tag rule `v*`, the secret `CSRF_SECRET`): [task3-environments.png](lab10-evidence/task3-environments.png); both environments, read with the GitHub CLI: [part 1](lab10-evidence/task7-github-settings-and-pages.txt).

- **How a secret is printed.** As `***`.
- **What differed between the two environments.**
  - The value: the first 12 hex digits of its SHA-256 were `9c3113d777cd` in `test` and `e176f68542be` in `production`.
  - The waiting: the `production` job waited 33 s for the approval.
- **Which secret the image job uses (3.4).** `Publish` logs in to GHCR with `GITHUB_TOKEN`, together with the permission `packages: write`, given to that job only.

### Questions

1. **Variable and secret, repository and environment.**
   - A *variable* is configuration that is not confidential. It is printed as it is: `DEPLOY_RUNNER`, which says where deployments run.
   - A *secret* is encrypted, masked in logs, and given only to the jobs that ask for it: `CSRF_SECRET`.
   - A *repository* value applies to every workflow and job. An *environment* value only reaches a job that declares that environment, after its protection rules (approval, allowed refs).

   `DEPLOY_RUNNER` is a repository variable, because every deployment job reads it. `CSRF_SECRET` is an environment secret, because each environment needs its own key.
2. **Why the application key is an environment secret.** `test` and `production` must have different values: a test deployment, or anybody who can run a job, must not hold the key of production. An environment secret of `production` is released only to a job that passed the environment's rules: a `v*` tag and the reviewer's approval. A repository secret would reach every job of every branch.
3. **`GITHUB_TOKEN`.** GitHub creates it automatically at the start of every job, for that repository only. It expires when the job finishes, or after 24 hours at most. What it may do is decided by the `permissions:` of the workflow and the job, within the maximum set in the repository settings. This project gives `contents: read` by default, and `packages: write` or `contents: write` only to the jobs that publish.
4. **Why test jobs on pull requests must not depend on a secret.** Secrets are not given to workflows of pull requests from forks, nor to Dependabot's. A check that needs a secret would fail for every such pull request, or tempt someone to expose the secret to untrusted code. An environment can also wait for an approval, which would block every pull request. The contract test `test_no_check_depends_on_a_secret_or_an_environment` keeps every check free of both.

## Task 4: Publish and release

- **Dev names.** The merge of #334, run [48539758944](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48539758944), published `sha-61f76e3`, `0.4.0-dev.247` and `dev`. The package page: [task4-package-page.png](lab10-evidence/task4-package-page.png).
- **The release candidate.** `v0.4.0-rc.1` on `61f76e3`, release run [48540945893](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48540945893):
  - `Promote` added `0.4.0-rc.1` and `rc`;
  - the [pre-release](https://github.com/ceciliagalvaoo/hospital-devops/releases/tag/v0.4.0-rc.1) carries the four bundle files;
  - the rc was deployed to `test`.

  The pre-release: [task4-prerelease.png](lab10-evidence/task4-prerelease.png), with its assets in [task4-prerelease-assets.png](lab10-evidence/task4-prerelease-assets.png).
- **The release.** `v0.4.0` on `f6d8cdf`, the merge of the Sprint 3 review (#190, pull request #337), on 2026-12-12 after a second candidate, `v0.4.0-rc.2` (release run [48963443231](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48963443231), deployed to `test`). Release run [48963710263](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48963710263):
  - `Promote` waited for the first approval of `production`, then added `0.4.0`, `0.4` and `latest` to the image of `sha-f6d8cdf` without a rebuild (digest `sha256:a90c037bcfc093c247fe2ab4a26a7ccf840f002e861e50b16ab7f59685f99943`);
  - the [release](https://github.com/ceciliagalvaoo/hospital-devops/releases/tag/v0.4.0) carries the four bundle files;
  - `Deploy to production` ran after the second approval.
- **A commit that never ran on `main`.** Release run [48536578875](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48536578875): `Promote` failed with "No tested image", and nothing was released ([pipeline.md](pipeline.md) §9).
- **One digest.** `sha-61f76e3`, `dev`, `0.4.0-rc.1` and `rc` all have the digest `sha256:2deb0d25ae36db88746b6320f6a13253c7474b1690cd4e9d7d1d64a721a6f96b`, read with `docker buildx imagetools inspect`.

### Questions

1. **Why a job that only checks that the image exists.**
   - The release must be the tested artifact. Without the check, `docker buildx imagetools create` fails with a registry error that does not say what is wrong.
   - A release workflow that built the image when it is missing would release bytes that no test has seen.

   The check fails early, with a message that says what to do ("Tag a commit of main that passed the CI workflow.").
2. **Why `permissions` per job.** Least privilege: each job gets only what it needs, so a compromised or buggy step in a test job cannot push images or create releases. Only `Publish` and `Promote` can write packages, and only `GitHub Release` can write to the repository contents. A permission at the top would give every job the widest one.
3. **`GITHUB_STEP_SUMMARY` and annotations.**
   - `GITHUB_STEP_SUMMARY` is Markdown that a step appends to the summary page of the run: the coverage table, the published names and digest, the deployed version and the blue-green result.
   - Annotations (`::error::`, `::warning::`, and Ruff's `--output-format=github`) appear on the summary of the run, next to the job, and on the line of the file in a pull request: the missing secret, the untested tag, the syntax error.

   Both let a reader see the result without opening the logs.
4. **A library package.**
   - A job in `ci.yml` would build the package once, with the version from `Version`, test it, and publish a dev version to GitHub Packages from `main` only.
   - The release workflow would promote it: check that the tested dev package of the tagged commit exists, and publish that same file under the release version.
   - The package would be attached to the GitHub Release.

   Package registries do not allow renaming a version, so promoting there means publishing the tested file again with another version, never rebuilding it from source.

## Task 5: Deploy locally

The deployment workflow, its inputs, its callers and the options are in [pipeline.md](pipeline.md) §8; the logs are in [task4-deploy-drills.txt](lab10-evidence/task4-deploy-drills.txt).

| Option | Implemented | Evidence |
| --- | --- | --- |
| A, ephemeral environment on a GitHub-hosted runner | yes: every push to `main`, every rc and every release | run [48524489544](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48524489544): `sha-e3b4f57` live, and a blue-green switch under traffic (135 requests, 0 failed) |
| D, release bundle | yes: every GitHub Release carries `compose.yml`, `deploy-regular.sh`, `lib.sh` and `env.example` | the files of `v0.4.0-rc.1`, downloaded into an empty folder, deployed `test` (port 8101) and `production` (port 8100) side by side: `docker compose ls` listed `hospital-test` and `hospital-prod`, `docker ps` showed both healthy, and `curl` of both `/health` answered 200 (parts 6 and 7) |
| B, self-hosted runner | possible without a change: `DEPLOY_RUNNER` set to the runner's label | not installed (see the questions) |
| C, pull-based deployer | no | — |

### Drills (5.7)

1. **A missing secret.** Run [48527313466](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48527313466). The job stopped at its first step with "The environment 'drill-no-secret' has no secret CSRF_SECRET. Set it with: openssl rand -hex 32 | gh secret set CSRF_SECRET --env drill-no-secret".
   - Nothing was deployed.
   - The message is helpful because it names the environment, the missing secret and the command that fixes it.

   Without the check, the application would start with an empty key and only fail later, at the first form.

   The drill used a new environment name instead of deleting the secret of `test`, so the secrets that are in use were never touched. The environment it created was deleted.
2. **A failing health check.** Run [48527331965](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48527331965).
   - `sha-e3b4f57` was deployed, then a copy of it that never becomes healthy.
   - The verification failed, the script rolled back ("sha-e3b4f57 is live again"), and `/health` answered `{"status":"ok","database":"ok"}`.
3. **The approval gate.** `deploy.yml` started from the tag `v0.4.0-rc.1` for `production`, run [48541192636](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48541192636):
   - it waited from 12:01 UTC;
   - `ceciliagalvaoo` approved it;
   - it deployed `0.4.0-rc.1` at 12:06 UTC.

   The **Deployments** page shows who deployed which version to `production` and when: [task5-deployments.png](lab10-evidence/task5-deployments.png), with `v0.4.0-rc.1` deployed by `ceciliagalvaoo` through `Deploy #3`. The approval is on the run: [task5-approval.png](lab10-evidence/task5-approval.png).

### Questions

1. **Options A to D.**
   - **A** proves in every run that the published image deploys, migrates, starts and answers. It also exercises the deployment script and the rollback. It does not leave anything running, so nobody can use the result.
   - **B** makes a push to `main` update a real environment. It does not work when the machine is off, and a runner on a personal computer runs workflow code with that computer's rights.
   - **C** needs no inbound connection and no runner, which makes it safe for machines behind a firewall. It follows a moving name, so it fits a test environment, not a release that needs an approval, and failures are seen on the machine, not in the pipeline.
   - **D** makes every release complete and deployable anywhere, and leaves the decision to a person. The deployment itself is manual, and the pipeline does not see whether it was done.

   For this project, A and D. With a real server, B: a self-hosted runner on the server, chosen with `DEPLOY_RUNNER`, with `production` still behind its approval.

   **Option D compared with B (5.6).** A team gains independence from any runner: the release is a self-contained delivery, and an operator decides when, which fits a hospital that schedules changes. It loses the automation: nobody is told that a release is waiting, the deployment history is not in GitHub, and each operator's `.env` must be kept right by hand.
2. **What the environment changes.**
   - *Changes:* the environment's secret (a different `CSRF_SECRET`), its protection rules (`production` waits for the approval and accepts only `v*` tags), the port and the Compose project.
   - *Stays the same:* the image (the same digest), `deploy.yml`, the deployment script, and its health check and smoke test.

   Only configuration differs, never the artifact, so what reaches `production` is what was deployed and tested in `test`.
3. **The runner chosen by a variable.** `runs-on: ${{ vars.DEPLOY_RUNNER || 'ubuntu-latest' }}` lets the same workflow run on GitHub's runners or on a self-hosted one. Moving the deployments to a server is a setting (`gh variable set DEPLOY_RUNNER ...`), not a code change, and a fork or a copy of the repository without the variable still deploys on GitHub's runners. The lab's form with `fromJSON` also accepts a list of labels, such as `["self-hosted","local"]`. This project uses a single label, so a plain string is enough.
4. **Permissions and `secrets: inherit` in a reusable workflow.**
   - A called workflow can keep or lower the permissions of its caller, never raise them, so a reusable workflow cannot give itself more rights than the job that calls it. `Deploy to test` calls it with `contents: read` only.
   - `secrets: inherit` passes the caller's secrets to the called workflow without naming each one.
   - The environment secret `CSRF_SECRET` does not come through it: the called job declares `environment:`, and so receives that environment's secrets after its rules.
5. **Approval for `production` and not for `test`.**
   - `test` exists to receive every tested change at once. An approval there would only slow feedback, and a broken `test` harms nobody.
   - `production` serves real users, so a person decides when a release goes out (a quiet hour, a checked rc) and is accountable for it.

   The approval also records who decided, which a hospital needs to answer for every change.

## Task 6: Run the whole pipeline and break it

### Lifecycle of a change (6.1)

The change: pull request #334, which makes the tests hash passwords with bcrypt cost 4 (the timing improvement of 6.4).

| Step | Action and time (UTC, 2026-12-10) | What the pipeline did | Evidence |
| --- | --- | --- | --- |
| 1 | branch and commits at 10:51, pull request #334 opened at 10:52:45 | run [48529605860](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48529605860), 10:52:51–10:56:20: `Version` (`0.4.0-ci.240`, no image names), build, unit ∥ integration, coverage, image + E2E; `Publish`, `Verify image`, `Deploy to test` skipped | [task1-graph-green.png](lab10-evidence/task1-graph-green.png) shows the same graph for #329 |
| 2 | merged at 11:52:21 | run [48539758944](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48539758944), 11:52:24–11:58:20: the same checks, then `Publish` (`sha-61f76e3`, `0.4.0-dev.247`, `dev`), `Verify image`, `Deploy to test` | [task4-package-page.png](lab10-evidence/task4-package-page.png); the deployment log of `test` in the run |
| 3 | `v0.4.0-rc.1` pushed at 11:59 | release run [48540945893](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48540945893), 11:59:39–12:00:36: `Promote` (`0.4.0-rc.1`, `rc`, the same digest), a pre-release with the bundle, `Deploy` to `test` | [task4-prerelease.png](lab10-evidence/task4-prerelease.png), [task4-prerelease-assets.png](lab10-evidence/task4-prerelease-assets.png) |
| 3b | `deploy.yml` started at 12:01 for `production` from the rc tag | waited for the approval, approved, deployed at 12:06 | [task5-approval.png](lab10-evidence/task5-approval.png), [task5-deployments.png](lab10-evidence/task5-deployments.png) |
| 4 | 2026-12-12: `v0.4.0-rc.2` and then `v0.4.0` pushed at 10:32:27 on `f6d8cdf`, the merge of #190 (pull request #337) | release run [48963710263](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48963710263), 10:32:38–10:34:06: `Version` 10:32:42–10:32:51, `Promote` 10:33:22–10:33:31 after the first approval of `production` (`0.4.0`, `0.4`, `latest`, the digest of `sha-f6d8cdf`), `GitHub Release` 10:33:34–10:33:41, `Deploy to production` 10:33:40–10:34:06 after the second approval | the [release](https://github.com/ceciliagalvaoo/hospital-devops/releases/tag/v0.4.0); rc.2 release run [48963443231](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48963443231); [sprint-3.md](sprints/sprint-3.md) §3 |

The whole chain, with one command per environment, on the computer where the bundle of `v0.4.0-rc.1` was deployed ([task4-deploy-drills.txt](lab10-evidence/task4-deploy-drills.txt), part 7):

- `curl localhost:8101/health` (test) and `curl localhost:8100/health` (production) both answered 200;
- `docker compose ls` listed `hospital-test` and `hospital-prod`.

### Failure drills (6.2)

All eight drills are in [pipeline.md](pipeline.md) §9, each with its run, the failed job, the skipped jobs and the final state. The logs are in [task6-drills.txt](lab10-evidence/task6-drills.txt). The pull-request drills were run on the throw-away pull requests #330 and #335, which were closed without merging.

Two results differ from the lab's expectations because of this project's design:

- **The broken Dockerfile.** `RUN exit 1` was used instead of a wrong `COPY`, with the same effect: `Container` was red and nothing was pushed.
- **The failing browser test.** It fails in `E2E`, a separate job, not inside the image job. `Publish` needs `E2E`, so nothing was pushed either.

### Working with runs (6.3)

`gh run list`, `gh run watch`, `gh run view --log-failed`, `gh run rerun --failed`, `gh workflow run` (the deployment drills and the production deployment), a re-run with debug logging (356 `##[debug]` lines), and annotations were each used ([pipeline.md](pipeline.md) §9).

### Measure and improve (6.4)

| | Before (pull request #333) | After (pull request #334) |
| --- | --- | --- |
| whole pull-request run | 11 min 36 s | 3 min 29 s |
| `Integration tests` | 10 min 36 s | 1 min 28 s |
| `main`, from the push to the end of `Deploy to test` | 13 min 00 s | 5 min 56 s |

**The longest job and its slowest part.** `Integration tests` took 10 min 36 s, and almost all of it was the test step. The 971 tests averaged 0.62 s each, with no slow outlier. The cause was bcrypt at the application's cost 12, which took about 0.8 s for the one hash and one check that nearly every test does.

**The improvement.** The tests now hash with cost 4. The application keeps cost 12, and the tests that check the cost still use it. Details in [pipeline.md](pipeline.md) §9.

### Questions

1. **The design decision behind each drill:**

   | Drill | Why the pipeline behaved this way |
   | --- | --- |
   | a unit test fails | `Coverage` and `Publish` have `needs:` on `Unit tests`, so they are skipped; `Integration tests` needs only `Build`, so it still runs |
   | a compile error | the test jobs have `needs: build`; `ci/build.sh` byte-compiles every module and imports the application, so Python's missing compile step is still a stage |
   | a broken Dockerfile | `E2E` has `needs: container`; the image is built once, in `Container` |
   | a failing browser test | `Publish` needs `E2E`, and the image is handed over as an artifact instead of being pushed, so nothing reaches the registry |
   | a tag on an untested commit | `Promote` first checks that `sha-<commit>` exists, and `Deploy` and `GitHub Release` have `needs: promote` |
   | a tag that is not a version | `scripts/image_metadata.py` accepts only `vX.Y.Z` and `vX.Y.Z-rc.N`, in `Version`, which every other job needs |
   | a missing secret | the first step of `deploy.yml` checks the secret before anything is deployed |
   | two pushes in a row | `concurrency` with `cancel-in-progress` for pull requests |

2. **The most expensive failure.** A defect in access control or in the medical records reaching production: patient data shown to the wrong role, or a record lost or changed. That costs patients' privacy and safety, and the hospital's legal standing. A failed deployment costs minutes.

   The stages that protect against it:
   - the integration and browser tests of the access rules (for example, the receptionist and the doctor refused with 403 in drill 4);
   - the 100 % coverage gate;
   - the approval of `production` after the rc ran in `test`.
3. **The stage I trust least: the deployment, Option A.** It proves that the image deploys on a fresh runner with an empty database, but `production` never ran anywhere that keeps data. A migration that works on an empty database can fail on real data, and the ephemeral environment cannot show it. What I would add:
   - a persistent `test` environment, with a self-hosted runner and a copy of anonymised data, where every migration runs before `production`;
   - a check after the deployment that reads data written by the previous version.

## Task 7: Document, hand over and maintain

- **The documentation.** [pipeline.md](pipeline.md) covers the nine points of 7.1; its first table says where each one is.
- **Dependabot.** `.github/dependabot.yml` checks the actions weekly.
- **Retention.** Every artifact has a `retention-days`: 1 day for the image, 14 days for the reports. A contract test enforces it.
- **Dev images.** They stay 30 days, and release versions are never deleted ([pipeline.md](pipeline.md) §14).
- **The badge and the checks.** The status badge of `ci.yml` is at the top of the README, and the required checks of `main` are in [pipeline.md](pipeline.md) §4.
