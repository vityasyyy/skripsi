# Apples-to-apples apparatus

Neutral observer and a separate watch-driven imperative checker for the locked
two-arm comparison. The measured authority is the same four frozen contract
resources in both arms:

- `Deployment/invenio-web`
- `ConfigMap/invenio-app-config-<hash>`
- `Service/invenio-web`
- `SealedSecret/invenio-app-secrets`

## Processes

| Process | Role | Cluster writes |
|---|---|---|
| `apples.observer` | Watches the four contract resources and samples full state every 1 s; records watch/sample events and watch health/gaps | none |
| `apples.checker` | Own process and own watch on the same four resources; on a watch event compares cached state to the frozen contract and applies the full frozen manifest for affected resources | `kubectl apply` (full manifest; `replace` for SealedSecret annotation drift) |
| `apples.runner` | Starts both processes, injects the scenario, records timing, resets/restores | injection/rollback only |

The observer never reads ArgoCD status. Detection and recovery endpoints come
only from its watch events and full-state samples. The checker receives the
frozen render and generic control files; it never receives a scenario name or
injection label. It performs a one-shot full-state read at startup and control-
file checks; it does not poll resources on a 1 s/5 s matrix loop.

## Matrix

| Block | Scenarios | Arms | Reps | Cells |
|---|---|---|---:|---:|
| Core | B, C, D, E | 2 | 10 (15 with `--core-reps 15`) | 80 (120) |
| Edge | H, I | 2 | 5 | 20 |

Supported plans are `dry` (10 cells: B, C, D, H, I × 2 arms × 1 rep), `edge` (20 cells: H, I × 2 arms × 5 reps), and `full` (100 cells default, or 140 cells with `--core-reps 15`). Each cell uses a 300 s horizon and configurable cooldown (30 s in `apples-live-20261218`); arms are interleaved within each scenario/rep from a recorded seed. F, G, A, the old 5 s block, and the old poll arm are not part of the watch-only plan.

```bash
python3 -m experiments matrix --plan dry --seed 20261218
python3 -m experiments matrix --plan edge --seed 20261228
python3 -m experiments matrix --plan full --core-reps 15 --seed 20261218
```

A full run requires `--confirm-full-batch`.

## Scenario I

I changes the non-selector Deployment label
`app.kubernetes.io/part-of` (present in the frozen manifest, excluded from the
imperative contract). The observer adds that label to its comparison; the
checker’s contract excludes it and does nothing; ArgoCD restores it from the
manifest. The row records `coverage.success` and `coverage.seconds`, not a
primary timing endpoint. Injection, preflight label/selector checks, reset, and
coverage analysis are part of the apparatus.

## Scenario H and the no-hook render

The experimental render is generated from the dedicated stack branch
`exp/apparatus-no-hook-<id>`, with the unrelated `invenio-setup` PostSync hook
removed. GitOps cells point `invenio-bootstrap` at that branch; imperative cells
use the same frozen render. The app-of-apps is told to ignore the experiment
targetRevision for the batch, and both targetRevision and the ignore list are
restored to `main` at the end.

H is an **image-reference rollback (same digest)** on a branch based on the
experiment branch. The bad release is a tag reference pinned to the cached
frozen digest (`repo:rollback-<id>@sha256:<frozen>`), so `bad_image_equals_good`
is true and the row records the digest. A truly tag-only reference is blocked
by the cluster’s GHCR authentication (403); that gap needs a registry/pull-secret
decision. H release branches are kept until the analysis is written.

## Cost collection

`apples.costs` queries Prometheus in `monitoring` through `kubectl exec` for the
resident floor of the ArgoCD controller/repo/redis/server pods and ArgoCD
counters. The checker process is measured host-side with `ps`; the observer is
excluded. Prometheus is scraped at 30 s, so incremental counters are
resolution-limited.

## Paired and cost analysis

The read-only reporting tool runs from the repository root on the frozen rows
and plan:

```bash
python3 -m experiments analyze-paired \
  --in experiments/live/runs/apples-live-20261218.rows.jsonl \
  --plan experiments/live/runs/apples-live-20261218.plan.json \
  --out-dir experiments/analysis-apples-20261218 \
  --bootstrap 2000 --seed 20261218
```

It writes `apples_live_paired.json`, `apples_live_paired.tex`,
`apples_live_costs.json`, and `apples_live_costs.tex`; it does not touch the
batch data or cluster.
