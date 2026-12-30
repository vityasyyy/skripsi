# Complete Thesis & Code Walkthrough Guide

> **Purpose:** Single self-contained study guide connecting every chapter of the thesis (Bab I–V) directly to the live experiment harness, ArgoCD v2.12.0 internals, statistical analysis code, and committed evidence.

---

## 1. 60-Second Summary

- **Research question (first principles):** Once unequal trigger latency (manual/polling vs. event-driven) is removed, what intrinsic architectural trade-offs emerge between automated imperative procedures and declarative GitOps in keeping a multi-service Kubernetes cluster aligned across runtime drift, manifest evolution, and rollbacks, and what internal controller mechanisms drive those differences?
- **The one architectural boundary that matters:**
  - **Imperative-watch (`checker.py`)** diffs an **explicit allowlist** of 4 resources / ~15 fields ([`declaration.py:156-193`](../../experiments/live/declaration.py#L156-L193)) and patches 1 object directly via `kubectl apply`.
  - **GitOps (`ArgoCD v2.12.0`)** diffs **all 26 declared YAML objects by default** (`default-full`, only excluding `ignoreDifferences` like HPA `/spec/replicas`) via `LiveStateCache → appRefreshQueue → CompareAppState → autoSync`, and executes Git rollbacks sequentially through **Sync Waves (`-1..4`)**.
- **Core findings (`apples-live-20261218`, 140 main runs + `apples-edge-20261228`, 10-run Scenario I rerun + 10 webhook ablation runs):**
  1. **Speed flips once polling bias is removed:** Imperative-watch recovers **1.3–2.0 s faster** on the 3 in-place mutations (`Holm p = 0.0005`, `Cliff's δ = -1.00`, confirmed at sub-second watch precision `0.55–0.58 s` vs `1.84–2.43 s`), and ties on Deployment deletion (`p = 0.6753`).
  2. **Coverage on manifest evolution:** When a declared non-selector label (`app.kubernetes.io/part-of`) drifts without editing checker code, GitOps heals **5/5** in the complete paired rerun `apples-edge-20261228` (`2.76 s` confirmed / `1.93 s` watch; consistent with `4/4` valid in `apples-live-20261218`), while imperative-watch misses **0/5** (`right-censored >300 s`).
  3. **Causal rollback ablation:** Even with an instant GitHub webhook (`POST /api/webhook`, HTTP 200 in `0.095 s`), GitOps rollback takes `24.35 s` vs `1.32 s` imperative. Removing `argocd.argoproj.io/sync-wave` on an identical 26-object twin branch cuts GitOps rollback to **`9.29 s` (`-15.06 s`, `-61.8%`, exact Mann–Whitney `p = 0.0079`)**, matching ArgoCD's built-in `delayBetweenSyncWaves` (`controller/sync.go:517–529`, 4 wave transitions × 2 s `time.Sleep` = 8 s before wave `3` `Deployment/invenio-web` plus ~7 s per-wave reconciliation/health checks; 5 transitions = 10 s for a full `-1..4` sync).

---

## 2. End-to-End Thesis-to-Code Map (Bab I → Bab V)

| Thesis Chapter | Core Argument / Content | Backing Code & Artifacts |
|---|---|---|
| **Bab I** ([`bab1-pendahuluan.tex`](../../content/skripsi/chapters/bab1-pendahuluan.tex)) | First-principles problem derivation: desired vs. actual state alignment, verified empirical fragility (Zhang et al. 2026: 719 defects / 15 categories / 74.1% impactful; Rahman et al. 2023: 1,051 misconfigs / 11 categories; Sieve 46 bugs; Acto 56 bugs), imperative vs. GitOps dilemma, and trigger-vs-architecture problem statement. | Scope instantiated in Bab III ([`matrix.py:22-145`](../../experiments/live/apples/matrix.py#L22-L145)) |
| **Bab II** ([`bab2-tinjauan-pustaka.tex`](../../content/skripsi/chapters/bab2-tinjauan-pustaka.tex)) | Configuration drift vs static defects (all 15 Zhang & 11 Rahman categories enumerated); imperative vs GitOps (Carreira 2026 7 challenge themes, OpenGitOps 4 principles); **ArgoCD v2.12.0 Go source analysis** (`handleObjectUpdated`, `CompareAppState`, `delayBetweenSyncWaves` in `controller/sync.go:517–529`, `ArgoCDWebhookHandler.HandleEvent`, Sync Waves `-1..4`); related work matrix; nonparametric stats foundations. | ArgoCD v2.12.0 snippets cited verbatim; InvenioRDM manifests in `vityasyyy/invenio-rdm-gitops` |
| **Bab III** ([`bab3-metodologi.tex`](../../content/skripsi/chapters/bab3-metodologi.tex)) | Controlled paired watch-only case study: single SHA-256 frozen manifest, separate read-only observer (`t_obs`, `t_r_watch`, `t_r`), separate imperative checker (`t_s`, `t_a`), 6 scenarios (140 main + 10 webhook ablation), exact Wilcoxon + Holm + Cliff's `δ`, threats to validity. | [`cli.py`](../../experiments/cli.py), [`matrix.py`](../../experiments/live/apples/matrix.py), [`runner.py`](../../experiments/live/apples/runner.py), [`observer.py`](../../experiments/live/apples/observer.py), [`checker.py`](../../experiments/live/apples/checker.py), [`scenarios.py`](../../experiments/live/scenarios.py), [`run_webhook_rollback.py`](../../experiments/live/apples/run_webhook_rollback.py) |
| **Bab IV** ([`bab4-hasil-analisis.tex`](../../content/skripsi/chapters/bab4-hasil-analisis.tex)) | Data completeness (`133 observed + 5 right-censored + 2 API-timeout` + complete `apples-edge-20261228` coverage rerun), Scenario I (`5/5` vs `0/5`), Scenarios B–E (`120/120`, Holm `p=0.0005` on B/C/E, `p=0.6753` on D), Scenario H + Sync-Wave ON/OFF ablation (`24.35 s → 9.29 s`), exploratory control-plane footprint (`~0.25 CPU`, `675–688 MiB`). | [`analyze_apples_paired.py`](../../experiments/analysis/analyze_apples_paired.py), [`stats.py`](../../experiments/analysis/stats.py), [`experiments/analysis-apples-20261218/`](../../experiments/analysis-apples-20261218), [`experiments/analysis-apples-20261228/`](../../experiments/analysis-apples-20261228) |
| **Bab V** ([`bab5-kesimpulan-saran.tex`](../../content/skripsi/chapters/bab5-kesimpulan-saran.tex)) | Per-dimension conclusions (§5.1) and 4 narrative future-work paragraphs (§5.2: multi-stack replication, Flux CD/ConfigSync, different-digest & stateful drift, API audit + Kyverno/OPA). | Defense deck [`slides.tex`](../../presentation/skripsi/contents/slides.tex), [`script.md`](../../presentation/skripsi/contents/script.md), [`qa.md`](../../docs/defense/qa.md) |

---

## 3. System & Apparatus Architecture

```mermaid
flowchart TD
    CLI["CLI Entrypoint\nexperiments/cli.py"] -->|"matrix"| Matrix["Batch Planner & Orchestrator\napples/matrix.py"]
    CLI -->|"webhook"| Webhook["Sync-Wave Ablation Runner\napples/run_webhook_rollback.py"]
    CLI -->|"analyze-paired"| Analysis["Nonparametric Stats & Tables\nanalysis/analyze_apples_paired.py + stats.py"]

    Matrix -->|"140 paired cells\n(random order per pair)"| Runner["Single-Cell Executor\napples/runner.py"]
    Runner -->|"read-only\n(no write creds)"| Observer["Neutral Read-Only Observer\napples/observer.py"]
    Runner -->|"imperative arm only\n(ArgoCD auto-sync paused)"| Checker["Imperative-Watch Checker\napples/checker.py"]
    Runner -->|"inject & reset\nscenarios B-E, H, I"| Injector["Drift & Rollback Injector\nscenarios.py + gitops.py"]

    Frozen["Frozen Manifest\nSingle SHA-256 Render\napples/frozen.py"] -->|"4-resource allowlist\ndeclaration.py"| Checker
    Frozen -->|"4-resource contract\n(+ --include-label for I)"| Observer
    GitRepo["Git Repository\ninvenio-rdm-gitops\n(26 objects)"] -->|"default-full sync\n(waves -1..4 or nowave)"| ArgoCD["ArgoCD v2.12.0\n(in-cluster)"]

    Checker -->|"watch + kubectl apply\n(1 object)"| K8s["RKE2 3-Node Cluster\nKubernetes API Server\n(InvenioRDM 26 objects)"]
    ArgoCD -->|"LiveStateCache watch\nCompareAppState (26 objs)\nselfHeal / Sync Waves"| K8s
    Injector -->|"kubectl patch / delete\nor git revert + push"| K8s
    Webhook -->|"git revert + push +\nPOST /api/webhook"| ArgoCD
    Observer -->|"watch (sub-second) +\n1s full sample"| Events["JSONL Evidence Logs\nexperiments/live/runs/"]
    Events --> Analysis
```

**Interpretation:** One frozen manifest (identical SHA-256) feeds both sides. On imperative cells, ArgoCD's `auto-sync`/`self-heal` is temporarily suspended while `checker.py` runs outside the cluster; on GitOps cells, ArgoCD runs inside the cluster. In both arms, the exact same `observer.py` process records `t_obs`, `t_r_watch`, and `t_r` passively without write credentials or scenario labels.

---

## 4. Module Map (Every Key File You Might Be Asked to Open)

| Component | Responsibility | Key Files & Symbols |
|---|---|---|
| **CLI Dispatcher** | Unified `python3 -m experiments <cmd>` interface (`matrix`, `webhook`, `analyze`, `analyze-paired`). | [`experiments/cli.py:14-66`](../../experiments/cli.py#L14-L66) (`COMMANDS`, `main`) |
| **Matrix Planner** | Builds 140-cell paired plan (`B–E`: 15 pairs = 120; `H`: 5 pairs = 10; `I`: 5 pairs = 10), randomizes arm order per pair with fixed seed, prepares/restores experiment branch. | [`experiments/live/apples/matrix.py:22-115`](../../experiments/live/apples/matrix.py#L22-L115) (`build_matrix`, `_ordered_cells`), [`matrix.py:217-370`](../../experiments/live/apples/matrix.py#L217-L370) |
| **Cell Runner & Preflight** | Runs 1 cell end-to-end (`_prepare_cell` → `_start_workers` → `_execute_injection` → `_await_endpoints` → `_collect_audit` → `_finalize_cell`), with baseline/postcondition/status validation split into `preflight.py`. | [`experiments/live/apples/runner.py`](../../experiments/live/apples/runner.py) (`run_cell`), [`experiments/live/apples/preflight.py`](../../experiments/live/apples/preflight.py) (`verify_coverage_label`, `classify_status`) |
| **Frozen Contract & Allowlist** | Loads SHA-256-verified frozen render; defines the exact 4-resource / field-level allowlist for `checker.py` (`Deployment`, `ConfigMap`, `Service`, `SealedSecret`). | [`experiments/live/apples/frozen.py:57-160`](../../experiments/live/apples/frozen.py#L57-L160) (`load`, `diffs_for`), [`experiments/live/declaration.py:156-193`](../../experiments/live/declaration.py#L156-L193) (`selected_fields`) |
| **Neutral Observer** | Separate read-only process. Streams K8s `watch` (sub-second `t_obs`, `t_r_watch`) + 1 s full-state samples (`t_r` = 2 consecutive matches). Supports `--include-label` for Scenario I. | [`experiments/live/apples/observer.py:50-153`](../../experiments/live/apples/observer.py#L50-L153) (`derive_endpoints`), [`observer.py:224-260`](../../experiments/live/apples/observer.py#L224-L260) (`_match`, `_record_watch`) |
| **Imperative-Watch Checker** | Separate controller process for imperative arm. Watches the 4 contract resources, checks `armed.json` every `0.02 s`, runs `diffs_for()`, and calls `kubectl apply` on mismatch (recording `t_s` and `t_a`). | [`experiments/live/apples/checker.py:30-31`](../../experiments/live/apples/checker.py#L30-L31) (`CONTROL_POLL_SECONDS=0.02`), [`checker.py:83-240`](../../experiments/live/apples/checker.py#L83-L240) (`Checker._evaluate`, `_apply`) |
| **Drift Injectors** | Executes and verifies controlled mutations for B (image tag), C (ConfigMap), D (Deployment delete), E (memory limit), and I (non-selector label `app.kubernetes.io/part-of`). | [`experiments/live/scenarios.py:649-715`](../../experiments/live/scenarios.py#L649-L715) (`inject_i`, `reset_i`, `_INJECTORS`) |
| **GitOps Helpers & Webhook Ablation** | Manages ArgoCD pause/restore, Git release/revert commits, `POST /api/webhook` delivery over auto-reconnecting `kubectl port-forward`, and twin-branch Sync-Wave ON vs. OFF ablation. | [`experiments/live/apples/gitops.py:219-288`](../../experiments/live/apples/gitops.py#L219-L288), [`gitops.py:490-560`](../../experiments/live/apples/gitops.py#L490-L560), [`experiments/live/apples/run_webhook_rollback.py:52-145`](../../experiments/live/apples/run_webhook_rollback.py#L52-L145) |
| **Statistical Analysis** | Computes paired medians, exact Wilcoxon sign-flip test, Holm adjustment (family size 8), paired bootstrap Cliff's `δ` (2,000 resamples, seed `20261218`), watch-precision summary, and exploratory cost summary. | [`experiments/analysis/analyze_apples_paired.py:53-267`](../../experiments/analysis/analyze_apples_paired.py#L53-L267), [`experiments/analysis/stats.py:38-208`](../../experiments/analysis/stats.py#L38-L208) |

---

## 5. Runtime Lifecycle of the 3 Experiment Flows

### Flow A: Managed Drift Cell (Scenarios B, C, D, E: 120 runs, `n=15` pairs/scenario)

```mermaid
sequenceDiagram
    participant R as runner.py
    participant O as observer.py (read-only)
    participant C as checker.py (imperative) / ArgoCD (gitops)
    participant K as K8s API Server

    R->>K: 1. _prepare_cell: verify baseline (4 resources + HPA + health)
    Note over R,C: Imperative arm: pause ArgoCD autoSync/selfHeal
    R->>O: 2. _start_workers: launch observer (watch + 1s sample)
    R->>C: Launch checker (imperative) or verify ArgoCD Synced (gitops)
    R->>K: 3. _execute_injection (t0): kubectl patch / delete + read-back verify
    Note over R,C: Imperative arm: write armed.json (0.02s poll) after read-back
    K-->>O: watch MODIFIED/DELETED (t_obs)
    K-->>C: watch MODIFIED/DELETED (t_s)
    C->>K: Imperative: kubectl apply 1 object (t_a ~0.20-0.27s)<br/>GitOps: CompareAppState 26 objs + selfHeal
    K-->>O: watch match=True (t_r_watch)
    K-->>O: 2 consecutive 1s full samples match=True (t_r)
    R->>R: 4. derive_endpoints() + _collect_audit()
    R->>K: 5. _teardown_and_reset: verify postcondition + restore ArgoCD + 30s cooldown
```

**Interpretation:** `t_obs - t_0` measures external API visibility from the neutral observer (verifying both arms see drift equally in `0.078–0.126 s`). `t_r_watch - t_0` and `t_r - t_0` prove the `1.3–2.0 s` imperative lead on B, C, E is real and not a 1-second polling quantization artifact.

### Flow B: Manifest-Evolution Coverage Cell (Scenario I: 10 runs, `n=5` pairs)

1. **Pre-check (`runner.py:123-150`):** Confirms `app.kubernetes.io/part-of: invenio-rdm` is present on `Deployment/invenio-web` and is NOT in `spec.selector.matchLabels`.
2. **Observer setup:** Harness launches `observer.py` unconditionally with `--include-label app.kubernetes.io/part-of` across **all** matrix cells ([`runner.py:252-253`](../../experiments/live/apples/runner.py#L252-L253), [`observer.py:233-247`](../../experiments/live/apples/observer.py#L233-L247)) so the observer stays scenario-blind. `checker.py` does **not** receive this flag.
3. **Injection (`scenarios.py:649-691`):** `kubectl patch Deployment/invenio-web` overwrites `app.kubernetes.io/part-of` to `"invenio-rdm-coverage-<run_id>"`.
4. **Divergent outcome:**
   - **GitOps:** ArgoCD's `CompareAppState` diffs full YAML → detects label mismatch → `selfHeal` restores `"invenio-rdm"` in **`1.931 s` watch / `2.756 s` confirmed** (**5/5** in complete rerun `apples-edge-20261228`; consistent with **4/4 valid** in `apples-live-20261218`, where 1 cell timed out on `metrics-server` pre-injection).
   - **Imperative:** `checker.py` receives the K8s watch event, calls `declaration.selected_fields(obj)` ([`declaration.py:159-172`](../../experiments/live/declaration.py#L159-L172)), sees 0 diffs because `metadata.labels` is not in the allowlist, does nothing for 300 s → **0/5 (`right-censored`)**. Harness then runs `reset_i()` ([`scenarios.py:694-704`](../../experiments/live/scenarios.py#L694-L704)) to restore baseline.

### Flow C: Rollback & Causal Sync-Wave Ablation (Scenario H: 10 main + 10 webhook runs)

1. **Controlled isolation:** Both revisions $R_1$ and $R_2$ hold the same SHA-256 image digest (`bad_image_equals_good = true`) while changing the release tag so control-plane orchestration is isolated from `invenio-web` WSGI startup (~130 s).
2. **Twin branches (identical 26 objects):**
   - **Waves ON:** `exp/apparatus-no-hook-20261203` (keeps `argocd.argoproj.io/sync-wave: "-1"` through `"4"`).
   - **Waves OFF:** `exp/apparatus-no-hook-nowave-20261218` (26 identical objects, only `sync-wave` annotations stripped).
3. **Execution (`run_webhook_rollback.py:52-145`):**
   - Applies $R_2$ → waits for observer to confirm $R_2$ → at $t_{0,H}$ runs `git revert` + `git push` → checks `kubectl port-forward` health (`_probe_healthz`, auto-restarting if dropped) → sends `POST /api/webhook` (HTTP 200 in `~0.095 s`).
   - **Result:** Waves ON = **`24.350 s`** (`watch 23.964 s`, post-webhook `22.158 s`) vs. Waves OFF = **`9.294 s`** (`watch 8.200 s`, post-webhook `7.310 s`) → **`-15.056 s` (`-61.8%`)**, exact two-sided Mann–Whitney U **`p = 0.0079`**, Cliff's **`δ = 1.00`**.

---

## 6. How Endpoints & Statistics Are Computed (No Magic Numbers)

1. **Endpoint derivation ([`observer.py:50-153`](../../experiments/live/apples/observer.py#L50-L153)):**
   - `t_obs`: earliest event at or after `t0` with `match == False`.
   - `t_r` (`recovery_seconds` in `reporting.py:159`): `first_mono` (`finished_mono` of the **1st** of two consecutive `sample` events with `match == True` after `t_obs`, eliminating transient single-read flicker; the 2nd sample is stored separately as `recovery_confirm_seconds`).
   - `t_r_watch`: earliest `watch` event with `match == True` between `t_obs` and `t_r` (sub-second precision).
   - If not confirmed by `t0 + 300 s`: recorded as `right-censored` (never imputed as 0 or 300 in medians).
2. **Statistical tests ([`stats.py:38-208`](../../experiments/analysis/stats.py#L38-L208), [`analyze_apples_paired.py:53-132`](../../experiments/analysis/analyze_apples_paired.py#L53-L132)):**
   - For each paired block `(scenario, rep)`, compute `diff = imperative - gitops` (negative = imperative faster).
   - **Exact Wilcoxon signed-rank** (`wilcoxon_signed_rank` with exact sign-flip enumeration for $n \le 16$ in `stats.py:110`) → minimum two-sided $p$ for $n=15$ is $2 / 2^{15} = 0.000061035$.
   - **Holm-Bonferroni** across the 8 primary comparisons (4 core scenarios × 2 metrics `t_obs`, `t_r`) → $8 \times 0.000061035 \approx \mathbf{0.0005}$.
   - **Cliff's $\delta$** + 2,000-resample paired bootstrap 95% CI (seed `20261218`).

---

## 7. Committed Evidence & Verification Commands

All thesis numbers trace directly to SHA-256-verified snapshots in [`experiments/analysis-apples-20261218/`](../../experiments/analysis-apples-20261218):
- [`PROVENANCE.json`](../../experiments/analysis-apples-20261218/PROVENANCE.json) & [`SHA256SUMS`](../../experiments/analysis-apples-20261218/SHA256SUMS)
- [`apples_live_paired.json`](../../experiments/analysis-apples-20261218/apples_live_paired.json) & [`apples_live_costs.json`](../../experiments/analysis-apples-20261218/apples_live_costs.json)
- [`webhook_waves_results.json`](../../experiments/analysis-apples-20261218/webhook_waves_results.json) & [`webhook_nowave_results.json`](../../experiments/analysis-apples-20261218/webhook_nowave_results.json)

### Quick Commands to Run Before or During Defense
```bash
# 1. Verify committed evidence checksums
(cd experiments/analysis-apples-20261218 && shasum -a 256 -c SHA256SUMS)
(cd experiments/analysis-apples-20261228 && shasum -a 256 -c SHA256SUMS)

# 2. Run all 88 offline unit tests + 100% branch coverage + ruff + mypy
make check-experiments

# 3. Inspect CLI commands
python3 -m experiments --help

# 4. Recompile thesis PDF & defense deck PDF
export PATH="/Library/TeX/texbin:$PATH"
make skripsi
make presentation-skripsi
```
