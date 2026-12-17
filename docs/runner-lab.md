# Lab 11: Self-hosted GitHub runners

Report of Lab 11, Tasks 0 to 5 (#349, Sprint 4). A self-hosted runner must not serve a public repository, because any pull request from a fork could run code on the machine; this repository is public, so the experiments were made in the separate private repository `ceciliagalvaoo/runner-demo`, at commit `3ad18e6d75565c036662b909047f4809d3d747d4`. Task 3.5 and Task 6, the deployment of this project on a self-hosted runner, are #350.

Date of the work: 2026-12-16 (all times in UTC unless noted). Because `runner-demo` is private, its files and the output of every run used here are copied into [lab11-evidence/](lab11-evidence/): the text evidence, one screenshot, and the runner image, Compose file and workflows in [lab11-evidence/runner-demo/](lab11-evidence/runner-demo/). The run links point to `runner-demo` and need access to it; their logs are in the evidence files named next to them.

Machine: Windows with **WSL2** (Ubuntu 24.04.3 LTS, kernel `6.6.87.2-microsoft-standard-WSL2`, x86_64, 12 CPUs,
7 GiB RAM in the WSL VM), `systemd=true`, **Docker Desktop 28.5.1** with WSL integration, git 2.43.0, gh 2.102.0.
User `inteli`, uid 1000; the Docker socket belongs to gid 1001.
Runner release: **v2.339.1** (published 2026-12-16 14:41:58Z, the latest at the time).

All run links have the form `https://github.com/ceciliagalvaoo/runner-demo/actions/runs/<id>`. Every number, message
and id below comes from the files in [`evidence/`](lab11-evidence/); [`evidence/runs-list.txt`](lab11-evidence/runs-list.txt) lists
all runs.

**Things that turned out differently from the lab text** (details in the sections):

1. `.path` is read only by the **service** wrapper (`bin/runsvc.sh`). With `./run.sh`, jobs get the `PATH` of the shell
   that started the runner (Task 4.3).
2. With `restart: unless-stopped`, Compose **restarts the same container**, so the "ephemeral" Docker runner kept
   `$HOME` and the counter went `1, 2, 3` (Task 3.4). Only a re-created container starts clean.
3. `--scale runner=3` with one shared work folder broke 2 of 3 parallel jobs. Fixed with one sub-folder per replica (Task 2.6).
4. Ephemeral runners that were stopped before they ran a job left stale registrations. Fixed in the entry point (Task 5).
5. `actions/setup-dotnet@v5` installs into `/usr/share/dotnet` by default, not into the tool cache, so
   `missing-tool-fixed` failed on both runners until `DOTNET_INSTALL_DIR` pointed into the tool cache (Task 4).
6. On WSL2 with Docker Desktop, `docker run` of an image that is not present failed on the native runner because of the
   Windows credential helper (`docker-credential-desktop.exe`) (Task 4, scenario 5).

---

## Task 0: Preparation

The repository was created empty and private; the first commits added `.gitignore` (it ignores `runner-docker/.env`
before that file existed), `.gitattributes` (LF line endings, because the commits are made from Windows) and `hello.sh`
with the executable bit (`git add --chmod=+x hello.sh`).

```bash
gh auth status                                   # logged in to github.com account ceciliagalvaoo
docker version --format '{{.Client.Version}} / {{.Server.Version}}'   # 28.5.1 / 28.5.1
curl -sI https://github.com | head -1            # HTTP/2 200
curl -sI https://api.github.com | head -1        # HTTP/2 200
```

Evidence: [`task0-preparation.txt`](lab11-evidence/task0-preparation.txt).

---

## Task 1: Native installation

### What was done

```bash
gh api repos/actions/runner/releases/latest --jq .tag_name            # v2.339.1
mkdir ~/actions-runner && cd ~/actions-runner
curl -o actions-runner-linux-x64-2.339.1.tar.gz -L \
  https://github.com/actions/runner/releases/download/v2.339.1/actions-runner-linux-x64-2.339.1.tar.gz
echo "54f810059f43463d2caf9d57fec2fc04fab8f57fd207c6d77be57ff7f07ba11f  actions-runner-linux-x64-2.339.1.tar.gz" | shasum -a 256 -c
# actions-runner-linux-x64-2.339.1.tar.gz: OK
tar xzf ./actions-runner-linux-x64-2.339.1.tar.gz
```

The checksum is the one published with the release (the same value the *New self-hosted runner* page shows).

**Dependencies (1.4).** I did not run `sudo ./bin/installdependencies.sh`. The .NET libraries were already on the
machine, and I checked that first:
`ldconfig -p | grep -E 'libicu|libssl'` lists `libicuuc.so.74` and `libssl.so.3`. Task 4.1 shows what happens without them.

**Token and configuration (1.2, 1.5).**

```bash
TOKEN="$(gh api -X POST repos/ceciliagalvaoo/runner-demo/actions/runners/registration-token --jq .token)"
./config.sh --url https://github.com/ceciliagalvaoo/runner-demo --token "$TOKEN" \
            --name native-runner --labels native,local --unattended
```

A token requested at 19:19:03Z had `expires_at` = `2026-12-16T21:19:03+01:00`, so it was valid for one hour.

**A configuration I redid.** The first `config.sh` ran in my interactive WSL shell. Its `.path` had **62 entries, 39 of
them Windows folders** (`/mnt/c/...`, through WSL interop). Among them were the Windows `dotnet`, `nodejs` (which
contains a shell script called `npm`), `Python313` and a JDK. Every job would have seen those
([`task1-first-path.txt`](lab11-evidence/task1-first-path.txt)). So I removed the runner
(`./config.sh remove --token <remove-token>`) and configured it again from a clean, service-like environment:

```bash
CLEAN=(env -i HOME=$HOME USER=inteli LOGNAME=inteli SHELL=/bin/bash LANG=en_US.UTF-8 TERM=xterm \
       PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin)
"${CLEAN[@]}" ./config.sh --url https://github.com/ceciliagalvaoo/runner-demo --token "$TOKEN" \
                          --name native-runner --labels native,local --unattended
```

On the way I noticed that **`env.sh` overwrites `.path` but only appends to `.env`**: `.env` still held the
`LD_LIBRARY_PATH` of the first configuration. Lines 19–23 and 37 of `env.sh` show it, and so does the file itself. I
deleted `.env` and ran `env.sh` again. The final files were `.path` =
`/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin` and `.env` = `LANG=en_US.UTF-8`.
The folder before and after `config.sh` is in [`task1-folder-before-after.txt`](lab11-evidence/task1-folder-before-after.txt).
The new files are `.runner`, `.credentials`, `.credentials_rsaparams` (mode `600`), `.path`, `.env`, `svc.sh` and `_diag/`.

**Run and verify (1.6).** `./run.sh` (same clean environment) printed `√ Connected to GitHub`,
`Current runner version: '2.339.1'`, `Listening for Jobs`.

```text
$ gh api repos/ceciliagalvaoo/runner-demo/actions/runners --jq '.runners[] | {name, status, busy, labels: [.labels[].name]}'
{"busy":false,"labels":["self-hosted","Linux","X64","native","local"],"name":"native-runner","status":"online"}
```

After `Ctrl+C` (SIGINT), the runner printed `Exiting...` and its status was `offline`, but it stayed registered (id 3).
Evidence: [`task1-install.txt`](lab11-evidence/task1-install.txt), [`task1-runner-api.txt`](lab11-evidence/task1-runner-api.txt).

**As a service (1.7).** `sudo` needs a password on this machine, so the repository owner ran this in a WSL terminal:

```bash
cd ~/actions-runner && sudo ./svc.sh install && sudo ./svc.sh start && sudo ./svc.sh status
# ... then a test job, journalctl, and: sudo ./svc.sh stop && sudo ./svc.sh uninstall
```

`svc.sh install` created `/etc/systemd/system/actions.runner.ceciliagalvaoo-runner-demo.native-runner.service`
("Run as user: inteli, Run as uid: 1000"). `status` showed `active (running)` with `runsvc.sh` →
`RunnerService.js` → `Runner.Listener run --startuptype service`. The API showed `native-runner` `online`. The journal
showed `runsvc.sh[...]: .path=/home/inteli/tools:...` and that a job ran
(`Running job: missing-path` → `Succeeded`, run [49901773875](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49901773875)).
`stop` and `uninstall` removed the unit again. Evidence: [`task1-service.txt`](lab11-evidence/task1-service.txt).

**Remove (1.8).** I did it once in 1.5 (`√ Runner removed successfully`, `√ Removed .credentials`, `√ Removed .runner`),
and again at the end (Task 5.5).

### Questions

1. **Why outbound only is enough.** The runner's listener long-polls GitHub over HTTPS ("any job for me?"). GitHub
   answers on that same connection, so no inbound port is needed. In `_diag/Runner_*.log` the listener creates a
   session (`BrokerMessageListener: Attempt to create session`) and then GETs
   `https://broker.actions.githubusercontent.com/message?...&status=...`. That is why the runner works behind the
   WSL NAT and the home router without any port forwarding. If GitHub had to connect *to* the machine, the machine would
   need a public address or port forwarding, a firewall opening and a TLS endpoint. That is an attack surface reachable
   from the internet, and it is impossible behind NAT/CGNAT or a company firewall.
2. **Registration token vs. credentials.** The registration token is a short-lived secret that only lets you *register*
   a runner. It was valid for one hour (`expires_at` one hour after the request). `config.sh` uses it once. Then the
   runner gets its **own identity**: `.runner` (agent id 3, pool `Default`, server URLs) and `.credentials` plus
   `.credentials_rsaparams` (a key pair, file mode `600`). With these it authenticates from then on, and the token is
   no longer needed. A one-hour lifetime limits the damage if the token leaks, for example from a terminal history, a
   screenshot or a CI log: after that hour nobody can register a rogue runner with it. The long-lived credential lives
   only on the runner machine.
3. **Labels.** `self-hosted`, `Linux` and `X64` were added automatically (API type `read-only`). I added `native` and
   `local` with `--labels` (API type `custom`).
4. **`.path`.** It holds the value of `PATH` in the shell where `config.sh` ran, written by `env.sh` (which `config.sh`
   calls) at configuration time. It is written again whenever `./env.sh` runs. Here it was first my interactive WSL `PATH`
   (62 entries), then the clean `/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin`, and in Task 4.3
   `/home/inteli/tools:` plus the same. As Task 4.3 shows, only the **service** reads it (`bin/runsvc.sh`).

---

## Task 2: Docker installation

### What was done

Files: [`runner-docker/Dockerfile`](lab11-evidence/runner-demo/runner-docker/Dockerfile), [`entrypoint.sh`](lab11-evidence/runner-demo/runner-docker/entrypoint.sh),
[`docker-compose.yml`](lab11-evidence/runner-demo/runner-docker/docker-compose.yml), [`.env.example`](lab11-evidence/runner-demo/runner-docker/.env.example). They start
from the lab's files. The changes, each explained below, are a build argument `RUNNER_VERSION` in Compose, `tree` in
the image (Task 4), a per-replica work folder (2.6), deregistration of stopped ephemeral runners (Task 5) and resource
limits (5.4).

`.env` (git-ignored, `git check-ignore -v runner-docker/.env` → `.gitignore:3`):
`REPO_URL=https://github.com/ceciliagalvaoo/runner-demo`, `ACCESS_TOKEN=<fine-grained PAT, only runner-demo,
Administration: Read and write>`, `WORK_DIR=/home/inteli/runner-work`, `RUNNER_UID=1000` (`id -u`), `DOCKER_GID=1001`
(`stat -c '%g' /var/run/docker.sock`).

**Build.** `docker build -t gh-runner:local runner-docker`. The first build **failed** inside
`./bin/installdependencies.sh`:
`Failed to fetch .../noble-updates/main/binary-amd64/Packages.gz  File has unexpected size (1915025 != 1915045). Mirror sync in progress?`
→ `Can't install dotnet core dependencies.` That was a transient Ubuntu mirror problem. The second build passed
(`runner version: 2.339.1`, image 836 MB). Evidence: [`task2-build.txt`](lab11-evidence/task2-build.txt).

**Quick test without Compose and without the socket** (one-time `RUNNER_TOKEN`, `EPHEMERAL=1`): the runner
`docker-f06fe983c784` came online with labels `self-hosted, Linux, X64, local, docker`. Run
[49886729546](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49886729546) failed in "Can the job use Docker?"
with `failed to connect to the docker API at unix:///var/run/docker.sock; ... no such file or directory`. Afterwards
the ephemeral runner had deregistered itself and the `--rm` container was gone.
Evidence: [`task2-quicktest.txt`](lab11-evidence/task2-quicktest.txt).

**Compose (2.4).** `docker compose build && docker compose up -d`. The log showed `Connected to GitHub`,
`Current runner version: '2.339.1'`, `Listening for Jobs`. The API showed `docker-85593fa718d3` `online`, labels
`self-hosted, Linux, X64, local, docker`, next to `native-runner`. `docker compose ps` showed `runner-docker-runner-1 ...
Up 25 seconds`. Evidence: [`task2-compose.txt`](lab11-evidence/task2-compose.txt).

**Scale (2.6).** `docker compose up -d --scale runner=3` gave three runners online: `docker-1b54ead040b3`,
`docker-f207eecc75c4` and `docker-f30e4e8ec20b`. I started three jobs at once. They ran in parallel, one per runner,
but **two failed** in `actions/checkout`
([49888374553](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49888374553),
[49888384682](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49888384682)):

```text
##[error]Missing file at path: /home/inteli/runner-work/_temp/_runner_file_commands/set_output_...
Error: Cannot find module '/home/inteli/runner-work/_actions/actions/checkout/v6/dist/index.js'
```

The cause: all replicas used the same work folder (`RUNNER_WORKDIR: ${WORK_DIR}`), including its `_temp` and
`_actions`. Each runner cleans those folders around its own job, and in doing so deleted the files of the other jobs.
The fix keeps the same-path rule and gives each replica its own sub-folder:

```bash
# entrypoint.sh
[ -n "${WORKDIR_PER_RUNNER:-}" ] && RUNNER_WORKDIR="${RUNNER_WORKDIR}/$(hostname)"
# docker-compose.yml: WORKDIR_PER_RUNNER: "1"
```

After rebuilding, three parallel jobs all succeeded, with workspaces `/home/inteli/runner-work/<container id>/runner-demo/runner-demo`
([49888930504](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49888930504),
[49888942037](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49888942037),
[49888951350](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49888951350)).
Evidence: [`task2-scale.txt`](lab11-evidence/task2-scale.txt).

### Questions

1. **Task 1 steps in the Dockerfile; what is new in the entry point.** The Dockerfile repeats the download of the
   release (`curl` of `actions-runner-linux-<arch>-<version>.tar.gz`), the extraction (`tar xzf`) and the dependencies
   (`./bin/installdependencies.sh`, as root at build time, which is why the image does not need `sudo` later). It also
   creates a non-root user (`runner`, uid 1000), because the runner refuses to run as root. The image does **not**
   verify a checksum; that would be a good addition. The entry point adds what a human did by hand in Task 1, every time
   the container starts. It gets a fresh registration token from the API with `ACCESS_TOKEN`. It runs `config.sh`
   unattended with name, labels, work folder, `--replace` and optionally `--ephemeral`. It runs `run.sh` in the
   background, forwards SIGTERM/SIGINT to it, and deregisters the runner on exit with a remove token.
2. **Why `ACCESS_TOKEN`.** The native runner was configured once, and afterwards it keeps its own credentials in
   `.credentials`. A Docker runner, and especially an ephemeral one, registers again **every time the container starts**
   (after every job), and a registration token is valid for one hour and is used up by a registration. The container
   therefore needs a long-lived secret that can request new registration and remove tokens from the API: a PAT with
   *Administration: Read and write* on this one repository. With a one-time `RUNNER_TOKEN` (the quick test) the
   container works exactly once.
3. **The path trap.** A job inside the runner container that runs `docker run -v "$GITHUB_WORKSPACE:/w"` does not mount
   anything itself. It sends the request to the **host's** daemon through the socket, and the daemon reads
   `$GITHUB_WORKSPACE` as a path on the host. If the runner's work folder is `/home/runner/work/...` only inside its
   container, that path does not exist on the host, and the daemon silently creates an empty, root-owned folder there
   and mounts it. Task 4.4 shows exactly that. With `${WORK_DIR}:${WORK_DIR}` and `RUNNER_WORKDIR=${WORK_DIR}`, every
   path the runner computes is also valid on the host, so the daemon mounts the real files.
4. **Socket: advantages and risks.** Advantages: it is simple, fast, uses the host's image cache, and needs no
   `--privileged` container or second daemon. The containers a job starts are ordinary host containers (ports on the
   host). Risks: access to the socket is root on the host. A job can start a privileged container, mount `/`, and read
   or change anything; I used exactly that (`docker run -v /:/host alpine`) to look at the host's file system in
   Task 4.4. Containers, images, networks and ports of jobs are shared with everything else on the host (scenario 5,
   Task 5.3). A job can stop or delete other projects' containers. So the runner container gives the *runner* isolation,
   but the *jobs* do not get it.
5. **The comparison table, as observed:**

| | Native installation (observed) | Runner in a Docker container (observed) |
|---|---|---|
| Setup | download 2.339.1, checksum `OK`, `config.sh`, `run.sh`; libraries already present | Dockerfile + entry point + Compose; first build hit a mirror error, second build 836 MB |
| Tools for jobs | everything installed on the host and on the runner's `PATH`: git 2.43.0, curl 8.5.0, docker 28.5.1, java 21.0.13.1, node v24.14.1, npm 11.11.0, python3 3.12.3, make 4.3 (no jq, dotnet, mvn) | only the image: git 2.43.0, curl 8.5.0, jq 1.7, docker CLI 29.10.2 (later `tree`) |
| State between jobs | stays: counter 1, 2, 3; `_work`, `_diag`, `~/tools` remain | with Compose `restart`: **also stays** (counter 1, 2, 3, same container); a re-created container starts at 1. The host's `WORK_DIR` and Docker state always stay |
| Isolation | none: jobs run as `inteli` on `Notebook-0398` | jobs run as `runner` in container `<id>`, but with full control of the host's Docker |
| Docker for workflows | the host's Docker directly; a credential-helper problem with Docker Desktop (Task 4) | through the mounted socket and `group_add: 1001`; without the socket: `failed to connect to the docker API` |
| Several runners | several folders | `--scale runner=3`, after giving each replica its own work folder |
| Trouble met | `PATH` (Windows interop, `.path` vs. `run.sh`), `docker-credential-desktop.exe`, no `sudo` | shared work folder, path mapping (also `externals`), stale registrations, `restart` ≠ fresh container, `localhost` is the runner container |

---

## Task 3: Run a workflow on the runner

The workflow is [`.github/workflows/runner-demo.yml`](lab11-evidence/runner-demo/workflows/runner-demo.yml), as in the lab. Later I added
the choice `local` to the `target` input for 3.4.4 (commit `4fba3cc`).

### 3.2 Native runner

`gh workflow run runner-demo.yml -f target=native` → run
[49889492543](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49889492543), success. The runner's terminal:

```text
2026-12-16 19:51:09Z: Running job: inspect (native)
2026-12-16 19:51:21Z: Job inspect (native) completed with result: Succeeded
```

**Set up job:** `Current runner version: '2.339.1'`, `Runner name: 'native-runner'`, `Runner group name: 'Default'`,
`Machine name: 'Notebook-0398'`. The step output is in [`task3-native-run.txt`](lab11-evidence/task3-native-run.txt).

### 3.3 Docker runner

`gh workflow run runner-demo.yml -f target=docker` → run
[49887100915](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49887100915), success. **Set up job:**
`Runner name: 'docker-85593fa718d3'`, `Runner group name: 'Default'`, `Machine name: '85593fa718d3'`.
`docker compose logs` shows the job, `Removed .credentials`, `Removed .runner`, and then a new registration with
`Listening for Jobs`. But `docker ps` showed the **same container id** `85593fa718d3` with "Up 22 seconds": the container
was **restarted, not re-created**, so the runner name did not change either. The `alpine` container of the Docker step
does not appear in `docker ps -a` because the step uses `--rm`. Evidence: [`task3-docker-run.txt`](lab11-evidence/task3-docker-run.txt).

| | Native runner | Docker runner |
|---|---|---|
| `RUNNER_ENVIRONMENT` | `self-hosted` | `self-hosted` |
| user / host name | `inteli` / `Notebook-0398` | `runner` / `85593fa718d3` (the container id) |
| operating system | Ubuntu 24.04.3 LTS, kernel 6.6.87.2-microsoft-standard-WSL2 | Ubuntu 24.04.5 LTS (the image), same WSL2 kernel |
| workspace | `/home/inteli/actions-runner/_work/runner-demo/runner-demo` | `/home/inteli/runner-work/runner-demo/runner-demo` (later `/home/inteli/runner-work/<id>/...`) |
| tools that are installed | git 2.43.0, curl 8.5.0, docker 28.5.1, java openjdk 21.0.13.1, node v24.14.1, npm 11.11.0, python3 3.12.3, make 4.3; **not**: jq, dotnet, mvn | git 2.43.0, curl 8.5.0, jq 1.7, docker 29.10.2 (CLI); **not**: dotnet, java, mvn, node, npm, python3, make |
| Docker works? | yes, `docker server: 28.5.1` | yes, `docker server: 28.5.1` (the host's daemon through the socket); no, without the socket (quick test) |
| the run counter after two runs | 2 (and 3 after three) | 2 (and 3 after three), because Compose restarts the same container; 1 after `--force-recreate` |

(`jq` is missing on native because it is installed only in `~/local/bin`, which is not on the runner's `PATH`.)

### 3.4 Run it again, and look inside

1. **Counter.** Native: 1, 2, 3 (runs [49889492543](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49889492543),
   [49889661302](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49889661302),
   [49889756430](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49889756430); `cat ~/.runner-demo-count` → 3).
   Docker: also **1, 2, 3** (runs [49887100915](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49887100915),
   [49887313999](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49887313999),
   [49887455301](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49887455301)). This differs from the lab text.
   `docker inspect` showed the same container id with `restarts=2`, then `restarts=3`, and
   `docker compose exec runner cat /home/runner/.runner-demo-count` → 3. The runner is ephemeral (a new registration
   after every job), but `restart: unless-stopped` restarts the **same** container, whose writable layer, including
   `$HOME`, survives. After `docker compose up -d --force-recreate` (new id `1b54ead040b3`, `restarts=0`), the counter was
   **1** again ([49887731477](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49887731477)). A really clean
   container per job needs re-creation, not a restart: an outer loop of `docker run --rm`, or a controller such as
   Actions Runner Controller. Evidence: [`task3-docker-counter.txt`](lab11-evidence/task3-docker-counter.txt),
   [`task3-native-counter.txt`](lab11-evidence/task3-native-counter.txt).
2. **Workspaces.** `ls ~/actions-runner/_work` → `_actions _PipelineMapping runner-demo _temp _tool`.
   `ls -A ~/actions-runner/_work/runner-demo/runner-demo` → `.git .gitattributes .github .gitignore hello.sh runner-docker`.
   On the host, `$WORK_DIR` (`~/runner-work`) had the same layout plus one folder per replica, all owned by uid 1000
   (because `RUNNER_UID` = my uid).
3. **The runner's logs.** `_diag/` holds one `Runner_*.log` per start of the listener (5 at that point) and one
   `Worker_*.log` per job (3). The Runner log shows the session with the broker, `Running job` and `completed with
   result`. The Worker log shows every step: `Starting the step`, `Process started with process id ...`,
   `Finished process ... with exit code 0`.
4. **Route by label** (`runs-on: [self-hosted, local]`, input `target=local`). Both online runners have `local`.
   A single job went to `native-runner`
   ([49902601051](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49902601051)). With three jobs at once,
   12 s later both runners were `busy=true`, two jobs had already finished and the third was still running. Job
   timestamps: job 1 on native (started 20:55:43Z), job 2 on Docker (20:55:46Z), and job 3, created at 20:55:47Z, waited
   **in the queue** until native was free and started at 20:55:55Z. GitHub gives a job to any idle runner whose labels
   contain all the requested labels. When all such runners are busy, the job waits. Two of the native runs failed in
   the Docker step because of the credential-helper problem of Task 4; the image had been removed by the maintenance
   job of Task 5.3. Evidence: [`task3-label-routing.txt`](lab11-evidence/task3-label-routing.txt).

### Questions

1. **How GitHub chose the native runner.** `runs-on: [self-hosted, native]` is an AND of labels. Only `native-runner`
   had both (`self-hosted, Linux, X64, native, local`); the container has `docker` instead of `native`. With
   `[self-hosted, gpu]` no runner has all labels, so the job stays `queued` with `runner_name: ""` until it is cancelled
   or a runner with `gpu` comes online (scenario 6). With `[self-hosted, local]` both match and an idle one gets it (3.4.4).
2. **Missing tools.** Compared with a GitHub-hosted Ubuntu image, which has hundreds of tools preinstalled, including
   .NET, Java, Maven, Node, Python and jq, I observed this. Native was missing **jq, dotnet, mvn**, and the
   Windows-side tools are invisible once the `PATH` is clean. Docker was missing **dotnet, java, mvn, node, npm,
   python3, make**. Neither runner has passwordless `sudo` (scenario 2). The Lab 10 deploy job (as described in Lab 11,
   Task 3.5) starts the application container and checks `curl localhost:8081/health`, so it needs `docker` (with the
   Compose plugin if the deployment uses Compose), `curl` and `bash`. Both runners have them. The build/test toolchain
   stays on GitHub-hosted runners (Task 6).
3. **The native runner's memory.** Good: caches survive (the tool cache `_work/_tool`, the Docker image cache, the
   `$HOME/.deployments` records that make a rollback possible), so runs are faster and stateful deploys work. Bad: runs
   are not reproducible. A job can depend, without anyone noticing, on files, tools or containers that an earlier job
   left behind (the counter, the `leftover` container of scenario 5, `~/tools/mytool`). The disk grows. A malicious or
   broken job can poison later jobs. An ephemeral runner gives a fresh runner registration and, if the container is
   really re-created, a clean file system for every job, like a hosted runner. In my setup a Compose restart was not
   enough, and the host's Docker and `WORK_DIR` are never cleaned by it.
4. **When a job fails before its first step.** Look at the **Set up job** step in the UI (runner name, version, machine,
   action downloads). Then look at the runner itself: the terminal of `./run.sh`, `journalctl -u "actions.runner.*"` for
   the service, `docker compose logs runner` for the container, and `_diag/Runner_*.log` and `_diag/Worker_*.log`. If the
   job never started, ask the API: the job's `status: queued`, its `labels`, and the runners' `status` and `busy`
   (scenario 6).

---

## Task 4: Dependencies and other problems

### 4.1 Missing dependency (ICU)

In a throw-away `ubuntu:24.04` container, as root with `RUNNER_ALLOW_RUNASROOT=1`, with nothing registered
([`task4-icu.txt`](lab11-evidence/task4-icu.txt)):

```text
ldconfig -p | grep -c libicu   → 0
./config.sh --url https://github.com/ceciliagalvaoo/runner-demo --token DUMMY
Libicu's dependencies is missing for Dotnet Core 6.0
Execute sudo ./bin/installdependencies.sh to install any missing Dotnet Core 6.0 dependencies.
exit code: 1

./bin/installdependencies.sh   → " Finish Install Dependencies", exit code 0; now libicuuc.so.74 is present
./config.sh --url https://github.com/ceciliagalvaoo/runner-demo --token DUMMY
Http response code: NotFound from 'POST https://api.github.com/actions/runner-registration' (Request Id: ...)
{"message":"Not Found","documentation_url":"https://docs.github.com/rest","status":"404"}
Response status code does not indicate success: 404 (Not Found).
```

The ICU error is gone and the token is rejected instead, which is expected for `DUMMY`. This is why the Dockerfile runs
`installdependencies.sh`. The second build failure in Task 2 showed that this script depends on a working `apt` mirror.

### 4.2 The scenarios

Workflow: [`.github/workflows/runner-problems.yml`](lab11-evidence/runner-demo/workflows/runner-problems.yml). I extended it with
`needs-root-fixed`, `container-job` and the `DOTNET_INSTALL_DIR` fix. All logs are in
[`task4-scenarios.txt`](lab11-evidence/task4-scenarios.txt).

| # | Scenario / runner | Symptom (log line) | Cause | Fix and successful run |
|---|---|---|---|---|
| 1 | `missing-tool` on native ([49889923383](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49889923383)) and docker ([49890020440](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49890020440)) | `.../_temp/<uuid>.sh: line 1: dotnet: command not found`, `exit code 127` | no .NET SDK on the machine or in the image | `missing-tool-fixed`. As written in the lab it **failed** on both runners ([49890119064](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49890119064), [49890220039](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49890220039)): `mkdir: cannot create directory '/usr/share/dotnet': Permission denied`. `setup-dotnet@v5` installs into `DOTNET_INSTALL_DIR`, default `/usr/share/dotnet` on Linux (its README and `dist/setup/index.js`: `linux: '/usr/share/dotnet'`). With `env: DOTNET_INSTALL_DIR: ${{ runner.tool_cache }}/dotnet` on the step: `10.0.405` on native ([49902099536](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49902099536), into `/home/inteli/actions-runner/_work/_tool/dotnet`) and docker ([49902264557](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49902264557)) |
| 2 | `needs-root` on docker ([49890600122](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49890600122)) and native ([49890695910](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49890695910)) | docker: `sudo: command not found`; native: `sudo: a password is required`; both: `E: Could not open lock file /var/lib/dpkg/lock-frontend - open (13: Permission denied)`, `are you root?`, exit 100 | jobs run as a normal user (`runner` / `inteli`) without passwordless `sudo` | preinstall the package: `tree` added to the image's `apt-get install`; `needs-root-fixed` prints `runner`, `tree v2.1.1` ([49902419385](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49902419385)) |
| 3 | `missing-path` on native | `mytool: command not found`, `PATH=/usr/local/sbin:...:/bin` ([49890833109](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49890833109)) | `~/tools` was added to the shell's `PATH` after the runner was configured and started | see 4.3: restart from a shell with the tool on `PATH` (foreground, [49891392283](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49891392283)); or `./env.sh` and restart the **service** ([49901773875](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49901773875)): `mytool works` |
| 4 | `volume-mount` on native ([49891520115](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49891520115)), docker with same-path mapping ([49891638874](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49891638874)), docker without it ([49891890501](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49891890501)) | the container's `ls /w` lists `hello.sh runner-docker`, except without the mapping: **empty** | the host's daemon resolves the workspace path on the host | same path inside and outside (`${WORK_DIR}:${WORK_DIR}`), restored and verified ([49892393081](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49892393081)) |
| 5 | `port-conflict` twice on native ([49895459175](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49895459175) ok, [49895576648](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49895576648) failed) | `docker: Error response from daemon: Conflict. The container name "/leftover" is already in use by container "26a6fefdb134..."`, exit 125 | the first job left `leftover` (port 8099) running on the host's Docker | `port-conflict-fixed` removes it first and always cleans up (`if: always()`): success on native ([49894832807](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49894832807)); `docker rm -f leftover` by hand afterwards |
| 6 | `no-matching-runner` ([49895716716](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49895716716)) | after 60 s the job is `"status":"queued"`, `"labels":["self-hosted","gpu"]`, `"runner_name":""` (the UI shows *Waiting for a runner to pick up this job...*) | no online runner has **all** labels (`native-runner` and `docker-432f4564f656` were online) | `gh run cancel` → `cancelled`; fix the label or register a runner with `gpu` |

**What else happened in scenario 5** (evidence in the same file and in
[`task4-docker-credentials.txt`](lab11-evidence/task4-docker-credentials.txt)):

- The first two native runs ([49892539208](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49892539208),
  [49892641847](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49892641847)) failed **before** any conflict:
  `Unable to find image 'nginx:1.27-alpine' locally` → `docker: error getting credentials - err: exec:
  "docker-credential-desktop.exe": executable file not found in $PATH`. Docker Desktop writes
  `"credsStore": "desktop.exe"` into `~/.docker/config.json`. The helper is a Windows program in
  `/mnt/c/Program Files/Docker/Docker/resources/bin/`, which is not on the runner's clean `PATH`. Reproduced by hand with
  an image that was not present: `docker run --rm hello-world:linux` fails the same way, but an explicit
  `docker pull hello-world:linux` succeeds. The runner pulls container-job images with an explicit `docker pull`, so the
  container job was not affected. Fix options: pre-pull images, add the helper's folder to the runner's `PATH`, or
  remove `credsStore` for the runner's user.
- On the **Docker** runner the same job ([49892729744](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49892729744))
  created `leftover` on the host (`docker ps`: `leftover Up 9 minutes 0.0.0.0:8099->80/tcp`). But `curl
  http://localhost:8099` inside the runner container talks to the container itself, not to the host, so `curl --retry 10`
  kept retrying with growing pauses, and I cancelled it after about 10 minutes. The same happened with
  `port-conflict-fixed` on docker ([49894938062](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49894938062),
  cancelled). Its `if: always()` clean-up step still ran (`Clean up ... = success`), and `leftover` was gone afterwards.

### 4.3 The `PATH` problem in detail

Evidence: [`task4-path.txt`](lab11-evidence/task4-path.txt), [`task1-service.txt`](lab11-evidence/task1-service.txt).

```bash
mkdir -p ~/tools && printf '#!/bin/sh\necho "mytool works"\n' > ~/tools/mytool && chmod +x ~/tools/mytool
export PATH="$HOME/tools:$PATH"; mytool          # mytool works
cat ~/actions-runner/.path                       # /usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
```

| Step | Result |
|---|---|
| `missing-path` | fails: `mytool: command not found` ([49890833109](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49890833109)) |
| `./env.sh` → `.path` = `/home/inteli/tools:/usr/local/sbin:...` and run again **without** restart | fails, old `PATH` ([49890954938](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49890954938)) |
| restart `./run.sh` (Ctrl+C) from the same clean shell, without `~/tools` | **still fails**, the job's `PATH` is the shell's ([49891139756](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49891139756)) |
| restart `./run.sh` from a shell whose `PATH` contains `~/tools` | passes: `mytool works` ([49891392283](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49891392283)) |
| as a **service** (`svc.sh install/start`) with `.path` containing `~/tools` | passes; the journal prints `runsvc.sh: .path=/home/inteli/tools:...` ([49901773875](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49901773875)) |

Why: in the runner package, `grep -n '\.path'` finds the file only in `bin/runsvc.sh` (`export PATH=\`cat .path\``), the
script the systemd unit starts. `run.sh` and `run-helper.sh.template` do not read it. Of the runner's DLLs, only
`Runner.Listener.dll` contains the string `.env`, and none contains `.path`. So `.path` (written by `config.sh` and
`env.sh`) is the `PATH` of the **service**, and a foreground runner passes on the `PATH` of its own process. The lab's
fix (`./env.sh` + restart) is right for the service. For `./run.sh` the restart has to happen from the right shell.

### 4.4 The path trap in detail

Evidence: [`task4-volume-trap.txt`](lab11-evidence/task4-volume-trap.txt). Before the experiment, `/home/runner` did not exist
on the WSL host.

1. Changed `RUNNER_WORKDIR: /home/runner/work` and the volume to `- ${WORK_DIR}:/home/runner/work`.
2. `docker compose up -d --force-recreate`, scenario `volume-mount` on docker
   ([49891890501](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49891890501)). The runner lists
   `hello.sh runner-docker`, but after "the same folder, seen by a container that this job starts:" the listing is **empty**.
3. On the host: `drwxr-xr-x 3 root root ... /home/runner/work`, containing `d21dc4139da2/runner-demo/runner-demo`
   (empty folders created by the daemon, owned by root).
4. Restored the Compose file, recreated the container, and the listing was full again
   ([49892393081](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49892393081)). `sudo rm -rf /home/runner` was run
   by the repository owner, and `ls -ld /home/runner` then printed `No such file or directory`.

The same trap also hit a part that the same-path mapping does not cover. In the container job on the Docker runner,
the runner mounts its `externals` folder with `-v "/home/runner/actions-runner/externals":"/__e":ro`, a path that exists
only inside the runner container. The daemon created `/home/runner/actions-runner/externals` empty on the host
([`task4-container-job.txt`](lab11-evidence/task4-container-job.txt)). The `run:` step did not need it. A JavaScript action
inside a container job on this runner would not find its Node.js there; I did not test this.

### 4.6 A container job

Scenario `container-job` (`container: image: mcr.microsoft.com/dotnet/sdk:10.0`, step `dotnet --version`):
**`10.0.405`** on native ([49896037802](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49896037802)) and on
docker ([49896439494](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49896439494)). In *Initialize containers*
the runner pulls the image (`docker pull mcr.microsoft.com/dotnet/sdk:10.0`), creates a network and a container that
mounts the work folder as `/__w`, `externals` as `/__e`, and the Docker socket, and runs every step inside it.
Difference from `setup-dotnet`: `setup-dotnet` downloads the SDK onto the runner itself (into its tool cache, once
`DOTNET_INSTALL_DIR` is set), and the job then runs in the runner's own environment, with its OS libraries, user and
`PATH`. A container job leaves the runner untouched and runs the steps in a given, versioned image. It needs only Docker
on a Linux runner, and on the Docker runner it works only thanks to the same-path mapping.

### Questions

1. **Recognising the six problems from the Actions log alone.**
   (1) `dotnet: command not found` with exit code **127** means the command is not on the runner. Compare the job's
   `PATH` and the tool list with a hosted runner.
   (2) `Permission denied` / `are you root?` from `apt-get`, and `sudo: a password is required` or
   `sudo: command not found`, mean the job assumes root or passwordless sudo.
   (3) `command not found` for a tool that works in my terminal: print `PATH` in the job (here it lacked `~/tools`) and
   compare it with the shell and with `.path`.
   (4) No error at all, just an **empty** listing or "file not found" inside a container the job started, on a
   containerised runner. The hint is the workspace path in *Where am I* (`/home/runner/...` vs. the host).
   (5) `Conflict. The container name "/leftover" is already in use` or `port is already allocated`, on the second run
   only, means state from an earlier job.
   (6) No log at all: the job stays *Queued / Waiting for a runner*. Compare the job's labels with the online runners.
2. **No passwordless `sudo`.** The runner runs as the account of whoever installed it, on a machine that person owns.
   Passwordless `sudo` would make every workflow, including every future change to a workflow, root on that machine,
   which means full control of the host and the network it can reach. GitHub-hosted VMs can allow it because they are
   thrown away after one job. Options: preinstall packages on the host or, better, in the runner image (done:
   `tree`); use `setup-*` actions that install into the tool cache without root (`DOTNET_INSTALL_DIR`); use a
   container job, where the job is root inside its own container; or, if really needed, a narrow `sudoers` rule for the
   runner user, limited to specific commands, accepting the risk.
3. **`PATH` of a service vs. of a terminal.** A terminal's `PATH` is built by the login and interactive shell start-up
   files (`~/.profile`, `~/.bashrc`, `nvm`/`pyenv`/`sdkman` hooks, `export` lines, here even WSL interop adding 39
   Windows folders). A systemd service is not a login shell and gets none of that. The runner's service wrapper sets
   `PATH` explicitly from `.path`, a snapshot taken by `config.sh`/`env.sh`, and a later `export` in a terminal does not
   change it. Two places to influence a job's environment on the runner: **`.path`** (re-captured with `./env.sh`, then
   restart the service) and **`.env`** (extra variables, which `Runner.Listener` reads; note that `env.sh` only appends to
   it). In the workflow itself, `env:` and `$GITHUB_PATH`/`$GITHUB_ENV` change it per job.
4. **Why `port-conflict` fails with an ephemeral container.** The runner container is ephemeral, but the containers the
   job starts are not inside it. Through the mounted socket they are created by the **host's** daemon and live on after
   the job and after the runner container. What all runner containers share in this setup: the host's Docker daemon
   (containers and their names, published ports, images, networks, volumes, build cache), the host's `WORK_DIR`, and
   the host's kernel and resources. The Docker runner even created `leftover`, and a native job collided with it.
5. **Toolchain strategy for the project.** Build, test and image jobs stay on GitHub-hosted runners with `setup-*`
   actions. The versions are pinned in the workflow and there is nothing to maintain. The self-hosted runner only
   deploys, and needs `docker`, Compose, `curl` and `bash`. For that I would use **a custom runner image** (the
   Dockerfile here, with a pinned `RUNNER_VERSION`). The image is versioned and reproducible, and it is rebuilt to
   update. A container job is the choice when a deploy step needs a specific toolchain without changing the runner.
   Installing tools by hand on the machine is what produced the `PATH` and credential-helper surprises in this lab.

---

## Task 5: Operating the runner

### 5.1 Observe

`gh api .../actions/runners --jq '.runners[] | "\(.name)\t\(.status)\tbusy=\(.busy)"'` listed the online runners and
also **five offline `docker-*` registrations**. The last `Runner_*.log` and `docker compose logs --tail 30 runner` show
the sessions and jobs. `journalctl -u "actions.runner.*"` was used while the service was installed (Task 1.7).
Evidence: [`task5-observe.txt`](lab11-evidence/task5-observe.txt).

**Stale registrations and a change to the entry point.** The offline registrations came from ephemeral containers
that were stopped by `--force-recreate` or `--scale runner=1` before they ran a job. The lab's entry point deregisters
only non-ephemeral runners (`[ -n "${EPHEMERAL:-}" ] || cleanup`). After a re-creation, a job also waited 78 s in the
queue (created 19:42:42Z, started 19:44:00Z, run
[49887731477](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49887731477)) while the old registration was
still listed as `online`. I cannot prove from the API that GitHub first offered the job to the dead registration, but
the timing fits. The change: the signal trap sets `STOPPED=1`, and the entry point now runs `cleanup` when the runner is
not ephemeral **or** was stopped by a signal. Verified with `docker compose stop`: the log ends with `# Runner removal`,
`√ Runner removed successfully`, and the API no longer lists the runner. Since then every re-creation removed the
previous registration.

### 5.2 Update

Evidence: [`task5-update.txt`](lab11-evidence/task5-update.txt). The latest release was already 2.339.1, so I first built an
image with the previous release to see an update:

| Step | `Current runner version` |
|---|---|
| running container before | `'2.339.1'` |
| `RUNNER_VERSION=2.339.0 docker compose build` + `up -d --force-recreate` | `'2.339.0'`. No self-update at start, and a job ran on it with `Current runner version: '2.339.0'` in *Set up job* ([49897806259](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49897806259)); GitHub did not require an update for one release behind |
| `docker compose build --no-cache --pull` + `docker compose up -d --force-recreate` | `'2.339.1'` (build log: `runner version: 2.339.1`) |

An auto-update inside an ephemeral container would be lost on the next re-creation. Rebuilding the image is the clean way.

### 5.3 Keep the disk clean

[`runner-maintenance.yml`](lab11-evidence/runner-demo/workflows/runner-maintenance.yml) as in the lab, run with
`gh workflow run runner-maintenance.yml` on the native runner
([49899724432](https://github.com/ceciliagalvaoo/runner-demo/actions/runs/49899724432)). The Docker host is shared with
other projects. Before running it, I listed what it would remove (stopped containers of other projects and many unused
images), and the repository owner decided to run it as written. Evidence:
[`task5-maintenance.txt`](lab11-evidence/task5-maintenance.txt).

| | Disk before | Disk after |
|---|---|---|
| `df -h .` (`/dev/sdd`, 1007G) | 40G used, 916G available, 5% | 33G used, 923G available, 4% |
| Images | 204 (8 active), 14.84GB, reclaimable 13.23GB | 18 (5 active), 4.681GB |
| Containers | 9 (5 active) | 5 (5 active) |
| Local volumes | 17, 2.621GB | 17, 2.621GB (not pruned) |
| Build cache | 292 entries, 1.854GB | 198 entries, 1.664GB |

The prune steps reported `Deleted Containers:` (4), `Total reclaimed space: 5.764GB` for images, and the build-cache
entries. `until=72h` filters by the image's **creation** date, not by when it was pulled. So `nginx:1.27-alpine` and
`alpine:3.20`, pulled today, were removed too. That made the next native `docker run alpine:3.20` hit the
credential-helper problem (3.4.4). On a shared machine these commands also delete other people's stopped containers and
images; they are meant for a dedicated runner host.

### 5.4 Limit the resources

`cpus: 2` and `mem_limit: 4g` in `docker-compose.yml`. `docker inspect` → `NanoCpus=2000000000 Memory=4294967296`.
Under load from three `yes` processes in the container, `docker stats` showed
`runner-docker-runner-1  197.56%  40.07MiB / 4GiB`: capped at two CPUs of the machine's 12, with a 4 GiB memory limit
(the WSL VM has 7 GiB). Evidence: [`task5-limits.txt`](lab11-evidence/task5-limits.txt).

### 5.5 Remove everything cleanly

Evidence: [`task5-remove.txt`](lab11-evidence/task5-remove.txt). Before the removal, both runners were online on the
**Settings → Actions → Runners** page, next to the stale registrations explained in 5.1
([`task1-2-runners-online.png`](lab11-evidence/task1-2-runners-online.png)).

```bash
cd runner-docker && docker compose down          # the entry point deregistered docker-10523ff689b1 itself
# native: Ctrl+C, then
cd ~/actions-runner && ./config.sh remove --token "$(gh api -X POST repos/ceciliagalvaoo/runner-demo/actions/runners/remove-token --jq .token)"
#   √ Runner removed successfully / √ Removed .credentials / √ Removed .runner
gh api repos/ceciliagalvaoo/runner-demo/actions/runners --jq '.runners[] | "\(.id)\t\(.name)\t\(.status)"'
#   six offline docker-* registrations were left (ids 13, 14, 19, 21, 27, 32), all from before the entry-point change
for id in 13 21 32 19 27 14; do gh api -X DELETE repos/ceciliagalvaoo/runner-demo/actions/runners/$id; done
gh api repos/ceciliagalvaoo/runner-demo/actions/runners --jq .total_count     # 0
gh workflow disable runner-maintenance.yml        # its weekly schedule would only queue a job that no runner takes
```

The `ACCESS_TOKEN` line of the local `runner-docker/.env` was emptied, and the personal access token was revoked on
GitHub (Settings → Developer settings → Fine-grained tokens). `runner-demo` has no `DEPLOY_RUNNER`; that variable
belongs to this project (Task 3.5/6, #350). The service was uninstalled in Task 1.7, and `/home/runner`, created by Docker in
Task 4.4, was removed. The lab's own files outside the repository (`~/actions-runner` without its registration,
`~/runner-work`, `~/tools/mytool`, `~/.runner-demo-count`) can be deleted with `rm -rf`; they hold no credentials.

### Questions

1. **Three regular duties.** (a) **Keep it healthy and up to date:** watch that it is online and not stuck busy, read
   `_diag`, the journal or `docker compose logs`, and update the runner version (rebuild the image) and the OS/tools
   before GitHub stops accepting the old version. (b) **Clean up:** disk (`_work`, `_diag`, Docker images, build cache,
   stopped containers), leftover containers and ports, stale registrations. (c) **Keep it secure:** rotate and revoke
   the PAT, check who can change workflows that run on it, keep it on private repositories or `main`/tags only, and
   keep the tools the jobs need installed and pinned.
2. **Why the Docker runner's disk problem is in `docker system df`.** Images, layers, build cache and containers that
   the jobs create belong to the **host's** daemon (through the socket), stored in Docker's data root, not in the
   runner's work folder. The work folder only holds checkouts and the tool cache (a few MB here). In 5.3 the images
   alone were 14.84GB on the host, and most of the 7 GB freed on `/dev/sdd` came from `docker image prune`.
3. **When the only self-hosted runner is offline.** Jobs that target it stay **queued** ("Waiting for a runner to pick up
   this job...", scenario 6) and nothing deploys. The pipeline looks stuck rather than failed (I cancelled the queued job
   in scenario 6 instead of waiting for a time-out). To reduce the risk: run it as a service with
   automatic restart (`svc.sh`, or Compose `restart: unless-stopped`); have more than one runner with the same label
   (on another machine, or replicas); keep the machine awake and monitored (an alert on `status: offline`); and set
   `timeout-minutes`, plus a fallback such as a repository variable (`DEPLOY_RUNNER`) to move the job to another runner.

---

## Task 3.5 and Task 6: The project's deployments on a self-hosted runner

Done in this repository (#350) with the runner `hospital-deploy`, installed as a service on the same machine; the guide is [self-hosted-runner.md](self-hosted-runner.md) and the evidence [task6-runner.txt](lab11-evidence/task6-runner.txt) and [task6-deployments.txt](lab11-evidence/task6-deployments.txt).

- **Which jobs run where.** Every build, test and image job stays on GitHub-hosted runners: they run on pull requests, also from forks, and need a clean, reproducible machine. Only `deploy.yml` follows `DEPLOY_RUNNER`, and a weekly `runner-maintenance.yml` cleans the runner ([self-hosted-runner.md](self-hosted-runner.md) §1 and §5).
- **Security.** The repository is public, so the runner has only the label `hospital-deploy` (`--no-default-labels`), and the workflows of every external fork pull request need approval.
- **The lifecycle on the runner.** Deployments to `test` ran on `hospital-deploy` (`Machine name: 'Notebook-0398'`), and `0.4.0` was deployed to `production` from the tag `v0.4.0` after the required reviewer approved it (run [50041760683](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50041760683)).
- **What the runner revealed.** `deploy.yml` had been written for runners that are thrown away: the second deployment to `test` failed with `password authentication failed`, and no rollback was possible, because the checkout had removed the deployment record (run [50040296682](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50040296682)). After the fix, two deployments in a row passed and the unhealthy drill rolled back. These and three other problems are in [self-hosted-runner.md](self-hosted-runner.md) §6.
- **The rest of the lifecycle.** The merge of #359 deployed `main` to `test` on the runner, with 0 of 140 requests lost in the blue-green switch (run [50048368547](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50048368547)), and the maintenance workflow removed only the three unused images of this project (run [50049897089](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/50049897089)).
- **`DEPLOY_RUNNER` after the lab** is `ubuntu-latest` again, and the runner, its service and the environments on the machine were removed, because a laptop is not always online and the repository is public ([self-hosted-runner.md](self-hosted-runner.md) §7, [task6-after-the-lab.txt](lab11-evidence/task6-after-the-lab.txt)).

