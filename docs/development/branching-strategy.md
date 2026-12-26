# Branching strategy

This document defines the branching strategy for `hospital-devops` (Lab 5, Task 6, #167). It builds on the workflow already practised in Lab 4 and recorded in [git-workflow.md](git-workflow.md), and on the branch naming convention in [github-project.md](../github-project.md) §7.

## 1. Chosen strategy: feature branching

The project uses **feature branching**:

- `main` is the **only permanent branch**. There is no `develop` branch.
- Every task gets a **temporary branch** created from an up-to-date `main`.
- Work returns to `main` only through a **pull request** and the branch is deleted after the merge.
- `main` contains only finished, reviewed work, and releases are tagged on it.

### Justification

| Criterion | Situation in this project | Why feature branching fits |
| --- | --- | --- |
| Team size | Individual project ([planning.md](../planning.md) §1.1): one person is Product Owner, developer and Scrum Master. | No integration branch is needed to coordinate several developers. One permanent branch is enough, and a `develop` branch would only add a second branch to keep in sync. |
| Release frequency | Four two-week sprints ([planning.md](../planning.md) §1.1, §2). A working increment is delivered at the end of each sprint. | Releases happen at sprint boundaries, not continuously and not on a long release schedule. A tag on `main` per delivered increment is sufficient; separate `release/*` branches for stabilisation would add overhead without benefit. |
| Experience with automated tests | Test coverage is still small: one pytest test for the health endpoint (`tests/test_health.py`). | Trunk-based development relies on a strong automated test suite and feature flags to keep a constantly integrated trunk releasable. That safety net does not exist yet. A task branch plus a pull request gives a checkpoint for review and local validation before anything reaches `main`. |
| Expected CI/CD setup | CI is planned in Sprint 1 (US-23: GitHub Actions with Ruff, pytest and coverage, container build, required checks) and GHCR publication in US-24. No workflow exists yet. | Pull requests into `main` are the natural trigger for the planned CI checks, and merges into `main` for image publication. The strategy keeps the same shape when CI arrives: only the required checks are added. |
| Number of parallel features | Usually one task in progress at a time, sometimes two (for example, a small fix while a task is stashed, as with #132 and #164 in Lab 4). | Few parallel branches mean conflicts are rare and small. Git Flow's extra branch types are designed for many parallel features and maintained releases, which this project does not have. |

The choice of strategy depends on the project's needs, not only on team size: Git Flow or trunk-based development can work for teams and for individuals. For this project, at this stage, feature branching gives review and traceability with the least overhead. The decision will be reviewed if the test suite and CI mature enough to support shorter-lived branches.

The table records the situation when the strategy was chosen (2026-10-31). Since then, Sprint 1 added the CI workflow (#139, #144, #140) and made its jobs required checks (#141, §7); the decision was reviewed in the Sprint 1 retrospective (2026-11-14, #186) and **kept**: task branches lived less than a day, never needed a conflict resolution, and with the four required checks every merge into `main` is already validated, which is the safety net that trunk-based development would rely on. Feature branching keeps the review checkpoint and the traceability from issue to pull request at no extra cost. The decision is reviewed again if work runs in parallel or branches start to live longer than a few days.

## 2. Branch types and naming rules

| Branch | Lifetime | Created from | Merged into | Naming rule | Example |
| --- | --- | --- | --- | --- | --- |
| `main` | Permanent | — | — | `main` | `main` |
| Backlog task branch | Temporary (one task) | Up-to-date `main` | `main` via PR | `<issue-number>-<task-id>-<short-description>` ([github-project.md](../github-project.md) §7) | `132-t-22-1-fastapi-health-endpoint` |
| Coursework branch | Temporary (one lab task) | Up-to-date `main` | `main` via PR | `<issue-number>-<lab-id>-<short-description>` | `167-lab5-branching-strategy` |
| Lab 4 practice branch (historical) | Temporary | `main` | `main` via PR | `lab4/<topic>` | `lab4/fix-readme-commit-example` |

Rules:

- The issue number comes first, so the branch is traceable to its issue. The task or lab identifier is lower case with dots replaced by hyphens (`T-22.1` → `t-22-1`).
- One branch per task (or per small user story).
- Defects use the same pattern, starting from a defect issue. There is no separate `hotfix/*` branch type, because there are no maintained older releases: a fix is a normal task branch merged into `main` and released with the next tag.
- `main` is never committed to directly.
- The `lab4/<topic>` prefix was used for Lab 4 exercises and is kept only in the history; new work uses the issue-number pattern.

### Creating a branch

Create the branch from the issue (**Development → Create a branch**, source `main`) or from the terminal, so that it is linked to the issue:

```bash
git switch main
git pull                      # make sure main is up to date
gh issue develop 167 --name 167-lab5-branching-strategy --base main --checkout
```

A branch created only with `git switch -c` and pushed manually is not linked to the issue.

### Deleting a branch after the merge

The repository does not delete head branches automatically, so the branch is deleted by hand after its pull request is merged:

```bash
git switch main
git pull
git branch -d 167-lab5-branching-strategy
git push origin --delete 167-lab5-branching-strategy   # if it still exists on the remote
git fetch --prune
```

`git branch -d` (not `-D`) refuses to delete a branch that is not merged, which protects against losing work.

## 3. Merge rules

1. **Pull request required.** Every change reaches `main` through a pull request. The description references the issue with `Closes #<issue>` when the change completes it, or `Refs #<issue>` for partial work.
2. **Documented self-review.** This is an individual project, so there is no second reviewer and zero approvals are required. Before merging, the author reviews the pull request and leaves a comment recording what was checked:
   - **scope:** the PR contains only changes for its issue (no unrelated files, no line-ending-only or formatting noise);
   - **diff:** the full diff on GitHub has been read;
   - **issue criteria:** each *Done when* condition of the issue is met, or the open ones are listed;
   - **validation:** which checks were run and their result.
3. **Merge method: Create a merge commit.** This preserves the branch commits and shows in the graph where each task started and was integrated, as in PRs #163, #164, #165 and #166. The ruleset allows only merge commits (§7), so squash and rebase merges are not available.
4. **Validation before merging.** A pull request can only be merged when the eight required checks of the CI workflow (`.github/workflows/ci.yml`) have passed on its latest commit:
   - `Version`: the version of the build;
   - `Lint`: Ruff lint and format check;
   - `Build`: dependencies installed, application compiled and imported;
   - `Unit tests` and `Integration tests` (against PostgreSQL), in parallel;
   - `Coverage`: the coverage gate over both;
   - `E2E`: Playwright end-to-end tests in headless Chromium;
   - `Container`: image build and container smoke tests.

   The branch must also be up to date with `main`, so the checks ran on the code that will be merged. If `main` moved after the pull request was opened, GitHub shows **Update branch**, which merges `main` into the branch (§5) and runs the checks again. A failed check blocks the merge until it is fixed by a new commit on the branch. The checks run for documentation-only changes too.

   Running the relevant tests locally before pushing remains good practice ([testing.md](testing.md)), and the issue's *Done when* conditions are still checked in the self-review.
5. **Protected `main`.** `main` is protected by a ruleset (see §7).

## 4. Release rules

- **Version numbering.** Releases follow semantic versioning, `vMAJOR.MINOR.PATCH`, with release candidates `vMAJOR.MINOR.PATCH-rc.N`; the channels and the full rules are in [versioning.md](../versioning.md):
  - **MAJOR:** incompatible changes in behaviour or interfaces that users or integrations rely on;
  - **MINOR:** new functionality that stays compatible, for example a new user story delivered;
  - **PATCH:** compatible bug fixes only.
  - While the version is `0.y.z`, the application is still in initial development and may change; `1.0.0` is reserved for the first version considered stable for its intended use.
- **Where tags are created.** Only **annotated tags** (`git tag -a`) on **validated commits of `main`**, normally the merge commit of the pull request that completes an increment, typically at the end of a sprint. Tags are never created on task branches.
- **Who creates them.** The project owner creates the tags, pushes them explicitly (`git push origin vX.Y.Z`, because `git push` does not send tags), and approves releases. Pushing the tag runs the release workflow, which promotes the image already built and tested for that commit (`X.Y.Z-rc.N` and `rc`, or `X.Y.Z`, `X.Y` and `latest`) after the owner approves the `production` environment for a release, and creates the GitHub Release with generated notes ([docker-build.md](../docker-build.md#versioning-and-image-tags)). There is one release per sprint, plus patch releases for fixes in between.
- **Releases.**
  - `v0.1.0`: annotated tag on `849318c` (merge of PR #165), with a published GitHub Release: <https://github.com/ceciliagalvaoo/hospital-devops/releases/tag/v0.1.0>.
  - `v0.2.0` (end of Sprint 1): annotated tag on the merge commit of the Sprint 1 review pull request (#186), with a published GitHub Release that summarises the increment and links to `docs/sprints/sprint-1.md`; it also published the image tags `0.2.0`, `0.2` and `latest`.
  - `v0.2.1-rc.1` and `v0.2.1` (2026-11-18): the first promoted release, a PATCH release with the fixes #222, #224 and #225, on `f4bec54` (merge of PR #234); the release candidate was a pre-release, and the release waited for the approval of `production`. Both promoted the tested image of that commit without a rebuild ([publishing.md](../publishing.md) §9).
  - `v0.3.0-rc.1` and `v0.3.0` (end of Sprint 2, 2026-11-28): a MINOR release with the seven stories of Sprint 2, on the merge commit of the Sprint 2 review pull request (#188); the release candidate is a pre-release, and the release waits for the approval of `production`. Both promote the tested image of that commit without a rebuild. The GitHub Release summarises the increment and links to `docs/sprints/sprint-2.md`.
  - `v0.4.0-rc.1` (2026-12-10): a release candidate on `61f76e3` (merge of PR #334), made for Lab 10. It was deployed to `test`, its GitHub Release is a pre-release with the deployment bundle, and it was also deployed to `production` after the approval ([pipeline.md](../pipeline.md) §8).
  - `v0.4.0-rc.2` and `v0.4.0` (end of Sprint 3, 2026-12-12): a MINOR release with the six stories of Sprint 3, on the merge commit of the Sprint 3 review pull request (#190). The release candidate is deployed to `test`; the release waits for the approval of `production` twice, to promote and to deploy. Both promote the tested image of that commit without a rebuild. The GitHub Release summarises the increment, links to `docs/sprints/sprint-3.md` and carries the deployment bundle.
  - `v1.0.0-rc.1` and `v1.0.0` (**latest**, end of Sprint 4, 2026-12-26): the first MAJOR release, the first version considered stable for its intended use, with every required story of the four sprints ([sprint-4.md](../sprints/sprint-4.md) §4.1), on the merge commit of the Sprint 4 review pull request (#192). Like `v0.4.0`, the release candidate is deployed to `test`, the release waits for the approval of `production` to promote and to deploy, and both promote the tested image of that commit without a rebuild. The GitHub Release summarises the increment and links to `docs/sprints/sprint-4.md`.
- **Published release tags are immutable.** A tag that belongs to a published release is never moved, deleted or recreated; a correction is released as a new version. Temporary tags created for exercises are not releases and may be removed: in Lab 4, the lightweight tag `v0.1.0-rc1` was deleted locally (`git tag -d v0.1.0-rc1`) and on the remote (`git push origin --delete v0.1.0-rc1`).

```bash
git switch main
git pull
git tag -a v0.2.0 -m "Release v0.2.0: <summary>"   # example only
git push origin v0.2.0
```

## 5. Conflict policy

- **Who resolves.** The author of the branch resolves its conflicts, on the branch, never on `main`.
- **How.** Update the branch with the latest `main` using a merge. Pushed commits are not rebased.

  ```bash
  git switch <branch>
  git fetch origin
  git merge origin/main
  # resolve each conflicted file, then review before staging:
  git diff
  git add <file> ...
  # review exactly what the merge commit will contain:
  git diff --staged
  git commit
  git log --oneline --graph -5
  git push
  ```

- **While resolving:**
  - keep the behaviour that both sides need, not just one side, and do not accept `--ours`/`--theirs` blindly, because that can silently discard the other change;
  - before staging, review the resolved files with `git diff`, checking that no conflict markers remain and that both changes are kept where needed;
  - after `git add` and before `git commit`, review the staged result with `git diff --staged`;
  - after the commit, check the graph with `git log --oneline --graph`;
  - repeat the relevant validations (tests for code changes, rendering and links for documentation) before pushing.
- **In case of doubt.** Do not guess. Abort the merge if needed (`git merge --abort`), then read the requirements (README, the related issues and their *Done when* conditions) and the history of the conflicting lines (`git log -p`, `git blame`, the related PRs) to understand why each change was made. Integrate only once the correct result is clear.
- **No force push on `main`.** Force pushes to `main` are forbidden and blocked by the ruleset. Because branches are updated by merge, force pushing task branches is not needed either.

## 6. Diagram

The commit graph below is **illustrative**: it shows the shape of the strategy, not the real history (see [git-history.txt](../labs/lab04-05-git/git-history.txt) for that). The editable draw.io source is [branching-strategy.drawio](../diagrams/branching-strategy.drawio), and [branching-strategy.png](../diagrams/branching-strategy.png) is its exported image.

![Illustrative commit graph: a task branch leaves main, is updated with origin/main, returns through a pull-request merge commit, and the merge commit receives an annotated release tag](../diagrams/branching-strategy.png)

Text version of the same graph:

```text
main                         A───────B──────────────M   ← tag vX.Y.Z (annotated)
                              \       \            /
167-lab5-branching-strategy    t1──t2──S──────────┘

A, B    commits already on main
t1, t2  task commits, e.g. "docs: add branching strategy (#167)"
S       merge of origin/main into the branch (only when main has moved)
M       pull-request merge commit ("Create a merge commit")
```

1. The task branch starts from an up-to-date `main`.
2. Commits referencing the issue are made on the branch.
3. If `main` moved meanwhile, it is merged into the branch and any conflicts are resolved there.
4. The pull request is merged into `main` with a merge commit, and the branch is deleted.
5. A validated commit on `main` receives an annotated release tag.

## 7. Protection of `main`

`main` is protected by the repository ruleset **Protect main** (enforcement *active*, target `~DEFAULT_BRANCH`, no bypass actors). The required checks and the merge method were configured on 2026-11-07 (#141) and checked through the GitHub API (`gh api repos/ceciliagalvaoo/hospital-devops/rulesets/25722097`). Its rules:

| Rule | Configured | Matches this strategy |
| --- | --- | --- |
| Require a pull request before merging | Yes, 0 required approvals | Yes: PRs are mandatory; zero approvals fit individual work with documented self-review. |
| Block force pushes (non-fast-forward) | Yes | Yes |
| Restrict deletions | Yes | Yes |
| Allowed merge methods | Merge commit only | Yes: matches merge rule 3. |
| Required status checks | `Version`, `Lint`, `Build`, `Unit tests`, `Integration tests`, `Coverage`, `E2E` and `Container` from GitHub Actions (since #309; `Lint`, `Tests`, `E2E` and `Container` from #141); branch must be up to date with `main` | Yes: merge rule 4. Failed or missing checks block the merge (NFR-06). |
