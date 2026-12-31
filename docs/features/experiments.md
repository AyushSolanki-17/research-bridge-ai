# Experiments

A person can plan an experiment, start it when ready, track plan changes after starting, and record its outcome and conclusion. Failed experiments stay visible.

## How it works

The server keeps experiments in [experiments/](../../src/research_bridge_server/experiments/).

- [models.py](../../src/research_bridge_server/experiments/models.py) defines `Experiment`, `ExperimentState`, `ExperimentOutcome`, `DataSource`, `Measure`, and the start/conclude rules.
- [repository.py](../../src/research_bridge_server/experiments/repository.py) reads and writes `experiments` and `experiment_plan_versions`, scoped to one organization.
- [service.py](../../src/research_bridge_server/experiments/service.py) checks version matching, research-part rules, plan versioning after start, and optional `hypothesis_state` updates.
- [router.py](../../src/research_bridge_server/experiments/router.py) exposes:
  - `GET`, `POST /api/projects/{project_id}/experiments`
  - `GET`, `PATCH /api/experiments/{experiment_id}`
  - `POST /api/experiments/{experiment_id}/start`
  - `POST /api/experiments/{experiment_id}/conclude`

## Rules and limits

- Every experiment belongs to one organization. Another organization gets `404`.
- Engineering-only projects refuse new or changed experiments with `409`.
- States are `planned`, `running`, and `concluded`.
- Starting requires a `hypothesis_id` and at least one measure (`409` otherwise).
- After the start, the hypothesis and measures can be changed but not all removed (`409`).
- Concluding requires `running` state, an `outcome` (`supports`, `does_not_support`, `unclear`, or `failed`), and a non-empty `conclusion`.
- `hypothesis_state` is optional on conclude. Without it, the hypothesis is never changed.
- Changing any plan field after starting archives the previous plan in `experiment_plan_versions` and increments `plan_version`.
- There is no delete endpoint. Failed experiments stay visible.
- `warnings` is returned as `[]` until experiment runs are added.
- Links are allowed from `ticket` and `paper` to `experiment`, and between `decision` and `experiment`, in either direction. Old plan versions are saved but no address shows them yet.

## Checks

Covered by [tests/test_experiments.py](../../tests/test_experiments.py): creating, starting with and without hypothesis/measure, concluding with and without `hypothesis_state`, plan changes after start, allowed links, engineering-only projects, and isolation between organizations.
