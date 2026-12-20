# Documentation

Index of the project documentation. The [README](../README.md) has the project overview and a quickstart.

The root of this folder holds the project's documentation; its topic folders are:

- `development/`: guides for developers (running locally, tests, CI, migrations, authentication, Git).
- `sprints/`: the record of each sprint.
- `test-records/`: the test map and manual checks of each user story.
- `evidence/`: the evidence of the project's own checks (monitoring, performance).
- `diagrams/`: draw.io sources and their PNG exports.
- `labs/`: one folder per lab of the course, `labNN-topic/`, with its report (`report.md`) and its evidence (`evidence/`).

## Product

- [Requirements](requirements.md): functional and non-functional requirements, user roles, the RBAC matrix and how access is enforced.
- [Product backlog](backlog.md): the ordered user stories, prioritisation, acceptance criteria and the Definition of Done.
- [Task decomposition](tasks.md): the tasks of every story, by epic.
- [Story-point estimation](estimation.md): scale, reference story, estimates and velocity.

## Process

- [Sprint planning](planning.md): sprint duration, ceremonies, backlog refinement and the projected sprint backlogs.
- [Project management on GitHub](github-project.md): the GitHub Project, labels, fields, status workflow and WIP limits, views, automation, branch names and dependencies.
- Sprint records: [Sprint 1](sprints/sprint-1.md), [Sprint 2](sprints/sprint-2.md), [Sprint 3](sprints/sprint-3.md), [Sprint 4](sprints/sprint-4.md).
- [Test plan](test-plan.md): the tests of every user story, the test types, the pipeline, the thresholds and a failed and fixed run.
- [Test records](test-records/README.md): for each story, the map of its acceptance criteria to the automated tests, and the dated manual checks.

## Architecture

- [Architecture](architecture.md): components, data model, request flow, delivery and tests, as implemented.
- [Tools and technology stack](tooling.md): the tools chosen and the planned architecture and scope.
- [Diagrams](diagrams/): draw.io sources and PNG exports ([activity: appointment](diagrams/activity-appointment.png), [branching strategy](diagrams/branching-strategy.png)).

## Development

- [Running locally](development/running-locally.md): install, run, containers, Docker Compose, development accounts and the pages.
- [Testing and code quality](development/testing.md): unit, integration, smoke, end-to-end and published-image tests, Ruff and the coverage gate.
- [UI test plan](ui-tests.md): the browser tests of three stories, and how the browser tests log in once, use page objects and select a smoke subset (Lab 12).
- [Continuous integration](development/ci.md): the CI jobs, required checks and deliberate failures.
- [CI/CD pipeline](pipeline.md): the guide to the pipeline for a new team member: the workflows and stages, the data flow, the secrets and environments, the deployment options, how to release and roll back, troubleshooting and maintenance (Lab 10).
- [Performance and recovery](performance.md): how NFR-01 and NFR-02 are verified, the commands to run the checks again, the environments, the results and their limitations (US-25).
- [Monitoring](monitoring.md): the application and container metrics, Prometheus, cAdvisor, the Grafana dashboard, the queries and how to start them.
- [Deployment](deployment.md): environments, the regular and blue-green strategies and why, expand/contract, evidence and the rollback procedure.
- [Database migrations](development/migrations.md): Alembic commands and conventions.
- [Accounts, sessions and access control](development/authentication.md): staff accounts, login endpoints, sessions, route protection and CSRF.
- [Branching strategy](development/branching-strategy.md): branches, pull requests, releases and tags.
- [Git workflow](development/git-workflow.md): the workflow from issue to release, as practised.

## Delivery

- [Container image](docker-build.md): the Dockerfile, build arguments and image tags.
- [Versioning](versioning.md): scheme, channels, tag format and who may release.
- [Publishing](publishing.md): registry, pipeline stages, credentials, consumption, revocation and withdrawal.

## Labs

The course labs, one folder each under `labs/`. Where a lab was applied to this project, the result is part of the project's documentation and linked here.

- Lab 4 and Lab 5 Git practice: [Git tips](labs/lab04-05-git/git-tips.md), [merge practice](labs/lab04-05-git/merge-practice.md), [remote practice](labs/lab04-05-git/remote-practice.md), [stash notes](labs/lab04-05-git/stash-notes.md), [history](labs/lab04-05-git/git-history.txt).
- Lab 6: [Docker build report](labs/lab06-docker-build/report.md).
- Lab 7: [testing report](labs/lab07-testing/report.md) ([evidence](labs/lab07-testing/evidence/)).
- Lab 8: [publishing report](labs/lab08-publishing/report.md) ([evidence](labs/lab08-publishing/evidence/)).
- Lab 9: [delivery report](labs/lab09-delivery/report.md) (Tasks 0–6, evidence in `deploy-demo`); Task 7 in [deployment.md](deployment.md) ([evidence](labs/lab09-delivery/evidence/)).
- Lab 10: [CI/CD report](labs/lab10-cicd/report.md) ([evidence](labs/lab10-cicd/evidence/)); the pipeline itself in [pipeline.md](pipeline.md).
- Lab 11: [self-hosted runner report](labs/lab11-runners/report.md), Tasks 0–5 in the private repository `runner-demo` ([evidence](labs/lab11-runners/evidence/)); Task 6 in [self-hosted-runner.md](self-hosted-runner.md).
- Lab 12: [Playwright report](labs/lab12-playwright/report.md), Tasks 0–4 in the public repository `playwright-demo` ([evidence](labs/lab12-playwright/evidence/)); Task 5 in [ui-tests.md](ui-tests.md) and the browser tests of `tests/e2e/`.
