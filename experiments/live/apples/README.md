# Apples-to-apples apparatus

Neutral observer and separate imperative checker for the controlled comparison
of imperative `kubectl` correction and ArgoCD GitOps self-heal. The apparatus
measures the same four frozen contract resources in both arms:

- `Deployment/invenio-web`
- `ConfigMap/invenio-app-config-<hash>`
- `Service/invenio-web`
- `SealedSecret/invenio-app-secrets`

## Processes

| Process | Role | Cluster writes |
|---|---|---|
| `apples.observer` | Watches the four resources, samples full state every 1 s, writes watch/sample events | none |
| `apples.checker` | Reads the four resources on its own cadence, applies the full frozen manifest for each affected resource | `kubectl apply` only |
| `apples.runner` | Starts both processes, injects the scenario, records timing, restores arms | injection/rollback only |

The observer never reads ArgoCD status. Detection and recovery endpoints are
derived only from its watch events and full-state samples. The checker receives
the frozen render and generic control files; it never receives a scenario name
or injection label. `t_detect` is the first observer event with a contract
mismatch. Recovery is the first full-state match confirmed by the next
full-state match.

## Matrix

| Block | Scenarios | Arms | Reps | Interval | Cells |
|---|---|---|---|---|---|
| Fast | B--H | 2 | 10 | 1.0 s | 140 |
| Slow | B--E | 2 | 5 | 5.0 s | 40 |

Arms are interleaved within each scenario/rep, the order is seeded, and each
cell uses a 300 s horizon plus a 60 s cooldown. The default executable plan is
the 8-cell dry run (B, C, D, H x 2 arms x 1 rep); a full 180-cell run requires
`--confirm-full-batch`.

```bash
cd experiments/live
python3 -m apples.matrix --plan dry --seed 20261203
python3 -m apples.matrix --plan full --seed 20261203
```

## Dry-run execution

```bash
cd experiments/live
python3 -m apples.matrix --plan dry --seed 20261203 --run --live \
  --confirm-single-stack --batch-id apples-dry-<id> \
  --render-file <frozen-render.json> \
  --source-revision <40-hex> --render-sha256 <64-hex> \
  --out runs --cooldown-seconds 60 --horizon 300
```

Outputs are written under `runs/<batch-id>/` and `runs/<batch-id>.*`; raw runs
are ignored by Git. The batch report checks observer-only detection, separate
processes, full-manifest-only imperative actions, equal manifests across arms,
rollback branch/revert restoration, reset verification, and secret scanning.

## Scenario H

The rollback release uses the dedicated branch `exp/rollback-<batch-id>` in the
stack repository. The bad image is a tag pinned to the frozen digest
(`repo:rollback-<id>@sha256:<frozen>`), so the rollout uses the already-cached
image content. The branch commit keeps `main` untouched. The app-of-apps is
temporarily told to ignore the experiment `targetRevision`; the Application is
restored to `main` and verified before the cell ends.

ArgoCD's `PostSync` setup hook is unrelated to the four-resource contract. In
this environment that hook cannot pull its image, so the apparatus records and
clears a stuck hook (`clear_setup_hook`) to let the Application operation
finish. The intervention is recorded in the row evidence; it never changes the
four contract resources or the correction path.

## Cost collection

`apples.costs` queries Prometheus in `monitoring` through `kubectl exec` for the
resident floor of `argocd-application-controller-0`, `argocd-repo-server`,
`argocd-redis`, and `argocd-server`, plus ArgoCD counters. The checker process
is measured host-side with `ps` CPU time and RSS; the observer is excluded. The
Prometheus scrape interval is 30 s, so resident-floor values are snapshots and
counter deltas are resolution-limited; this is recorded with the result.
