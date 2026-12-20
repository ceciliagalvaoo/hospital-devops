# Documentation

Index of the project documentation. The [README](../README.md) has the project overview and a quickstart.

## Product

- [Requirements](requirements.md): functional and non-functional requirements, user roles, the RBAC matrix and how access is enforced.
- [Product backlog](backlog.md): the ordered user stories, prioritisation, acceptance criteria and the Definition of Done.
- [Task decomposition](tasks.md): the tasks of every story, by epic.
- [Story-point estimation](estimation.md): scale, reference story, estimates and velocity.

## Process

- [Sprint planning](planning.md): sprint duration, ceremonies, backlog refinement and the projected sprint backlogs.
- [Project management on GitHub](github-project.md): the GitHub Project, labels, fields, status workflow and WIP limits, views, automation, branch names and dependencies.
- Sprint records: [Sprint 1](sprints/sprint-1.md), [Sprint 2](sprints/sprint-2.md), [Sprint 3](sprints/sprint-3.md), [Sprint 4](sprints/sprint-4.md).
- [Test plan](testing.md): the tests of every user story, the test types, the pipeline, the thresholds and a failed and fixed run.
- Test records: [US-01 automated tests](testing/us-01-automated-tests.md), [US-01 manual checks](testing/us-01-manual-checks.md), [US-02 automated tests](testing/us-02-automated-tests.md), [US-02 manual checks](testing/us-02-manual-checks.md), [US-03 automated tests](testing/us-03-automated-tests.md), [US-03 manual checks](testing/us-03-manual-checks.md), [US-04 automated tests](testing/us-04-automated-tests.md), [US-04 manual checks](testing/us-04-manual-checks.md), [US-05 automated tests](testing/us-05-automated-tests.md), [US-06 automated tests](testing/us-06-automated-tests.md), [US-07 automated tests](testing/us-07-automated-tests.md), [US-07 manual checks](testing/us-07-manual-checks.md), [US-08 automated tests](testing/us-08-automated-tests.md), [US-12 automated tests](testing/us-12-automated-tests.md), [US-09 automated tests](testing/us-09-automated-tests.md), [US-10 automated tests](testing/us-10-automated-tests.md), [US-13 automated tests](testing/us-13-automated-tests.md), [US-14 automated tests](testing/us-14-automated-tests.md), [US-15 automated tests](testing/us-15-automated-tests.md), [US-11 automated tests](testing/us-11-automated-tests.md), [US-16 automated tests](testing/us-16-automated-tests.md), [US-17 automated tests](testing/us-17-automated-tests.md), [US-18 automated tests](testing/us-18-automated-tests.md), [US-23 manual checks](testing/us-23-manual-checks.md), [US-24 manual checks](testing/us-24-manual-checks.md), [US-26 manual checks](testing/us-26-manual-checks.md).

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

- Lab 4 and Lab 5 Git practice: [Git tips](labs/git-tips.md), [merge practice](labs/merge-practice.md), [remote practice](labs/remote-practice.md), [stash notes](labs/stash-notes.md), [history](labs/git-history.txt).
- Lab 6: [Docker build report](docker-build-lab.md).
- Lab 7: [testing report](testing-lab.md) ([evidence](lab7-evidence/)).
- Lab 8: [publishing report](publishing-lab.md) ([evidence](lab8-evidence/)).
- Lab 9: [delivery report](delivery-lab.md) (Tasks 0–6, evidence in `deploy-demo`); Task 7 in [deployment.md](deployment.md) ([evidence](lab9-evidence/)).
- Lab 10: [CI/CD report](cicd-lab.md) ([evidence](lab10-evidence/)); the pipeline itself in [pipeline.md](pipeline.md).
- Lab 11: [self-hosted runner report](runner-lab.md), Tasks 0–5 in the private repository `runner-demo` ([evidence](lab11-evidence/)); Task 6 in [self-hosted-runner.md](self-hosted-runner.md).
- Lab 12: [Playwright report](playwright-lab.md), Tasks 0–4 in the public repository `playwright-demo` ([evidence](lab12-evidence/)); Task 5 in [ui-tests.md](ui-tests.md) and the browser tests of `tests/e2e/`.
