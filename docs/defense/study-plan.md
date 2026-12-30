# Master Thesis Defense Study & Preparation Plan

> **Goal:** Walk into the thesis defense knowing every term from first principles, every key number cold, every critical line of code across all 3 repositories (`skripsi`, `invenio-rdm-gitops`, `local-refs/argo-cd`), and where to open every single cited paper (29/29 verified locally, 1:1 match — zero ghost citations).
> **Total prep time:** ~2.5 hours across 5 focused blocks, followed by a live mock Q&A drill.

---

## 1. Core Terminology Cheat-Sheet (Lock These Down First — 5 Minutes)

Never mix up these five pairs during Q&A:

| Pair | Exact Meaning | Common Slip to Avoid |
|---|---|---|
| **Declaration (Git YAML)** vs. **Controller/Checker Code** | When an app evolves (e.g., adding label `app.kubernetes.io/part-of`), **both** paradigms edit the Git YAML declaration. **GitOps (ArgoCD)** automatically protects the new field with **0 controller code changes**. **Imperative-watch (`checker.py`)** misses it (`0/5`) until an engineer **also** edits, tests, and redeploys `declaration.py` (`selected_fields`). | Never say *"GitOps accommodates new objects without changing the declaration."* Always say *"without changing **controller code**."* |
| **Allowlist (Opt-In)** vs. **Default-Full (Denylist)** | `checker.py` uses an **allowlist** (4 resources, ~15 fields in `declaration.py:156-193`): fast (`1.3–2.0 s` quicker in-place), small (`26.7 MiB` RSS), but fails silently (`0/5`) on new fields. ArgoCD uses **default-full** (all 26 objects via `CompareAppState`) + explicit `ignoreDifferences` (`/spec/replicas` for HPA): protects new fields automatically (`5/5`), at the cost of `+1.3–2.0 s` per in-place drift and `~0.25 CPU / ~680 MiB RAM`. | Never claim an imperative script is *impossible* to extend to labels. Frame Scenario I as the **maintenance boundary of an allowlist** and explain the **Convergence-to-GitOps Paradox** (`adversarial-defense-walkthrough.md` §1.3). |
| **External Visibility (`t_obs`)** vs. **Internal Reaction (`t_s`, `t_a`)** | `t_obs - t_0` comes from one neutral read-only `observer.py` watching the API server (fairness check: `0.08–0.13 s`, median paired diff $\le 14$ ms, all Holm $p \ge 0.128$). `t_s` / `t_a` are internal controller timestamps (`checker.py` watch signal `0.077–0.128 s`, first `kubectl apply` `0.203–0.273 s`; ArgoCD `operationState.startedAt` is 1 s truncated RFC3339 UTC). | Never call `t_obs` "controller detection time." |
| **Watch Recovery (`t_r,watch`)** vs. **Confirmed Recovery (`t_r`)** | `t_r,watch` is the earliest sub-second watch event matching baseline (`0.55–0.58 s` imperative vs `1.84–2.43 s` ArgoCD on B, C, E). `t_r` (`recovery_seconds` in `reporting.py:159`) is `first_mono` — the **1st** of two consecutive matching 1 s full samples (`1.10 s` vs `2.65–3.15 s`). | Never say `t_r` is the 2nd consecutive sample (that is stored separately as `recovery_confirm_seconds`). |
| **Sync Waves: 4 Transitions (to Wave 3) vs. 5 Transitions (Full Sync)** | InvenioRDM has 6 waves (`-1..4`, 5 transitions $\times$ 2 s = `10 s` for a full sync). Because `Deployment/invenio-web` sits in **wave `3`** (wave `4` is HPA/PDB/IngressRoute), `observer.py` sees rollback finish after **4 transitions** (`-1→0→1→2→3` = **8 s** of `delayBetweenSyncWaves` `time.Sleep`) + **~7 s** of per-wave reconciliation/health checks = **`~15.1 s` (`-61.8%`)** saved when stripping `sync-wave`. | Always separate the 4 transitions (`8 s`) before wave `3` from the 5 transitions (`10 s`) of a full `-1..4` sync. |

---

## 2. Five-Block Study & Preparation Roadmap (~2.5 Hours)

### Block 1 — Storyline & Key Numbers (30 min)
- **Read:**
  1. [`presentation/skripsi/contents/script.md`](/Users/miapalovaara/skripsi/presentation/skripsi/contents/script.md) while clicking through [`presentation/skripsi/main.pdf`](/Users/miapalovaara/skripsi/presentation/skripsi/main.pdf) (29 main slides + 8 backups B1–B8).
  2. Memorize the **one-sentence thesis takeaway** in [`docs/defense/qa.md`](/Users/miapalovaara/skripsi/docs/defense/qa.md).
- **Numbers you must recall without looking:**
  - Stack & runs: **26 K8s objects** (RKE2 3 nodes, ArgoCD v2.12.0), **140 main runs** (120 core B–E `n=15` pairs, 10 Scenario I + 10 complete rerun `apples-edge-20261228`, 10 Scenario H + **10 webhook ablation runs**).
  - Coverage (Scenario I): GitOps **5/5** (`2.76 s` confirmed / `1.93 s` watch) vs. Imperative **0/5** (`right-censored >300 s`).
  - Speed (Scenarios B, C, E): Imperative **1.3–2.0 s faster** (`1.10 s` vs `2.65–3.15 s`; watch `0.55–0.58 s` vs `1.84–2.43 s`; Holm $p = 0.0005$, Cliff's $\delta = -1.00$, 15/15 pairs). Deletion (D): tie (`1.09 s` vs `1.17 s`, Holm $p = 0.6753$).
  - Rollback ablation (Scenario H): Sync-Wave ON **`24.35 s`** (`watch 23.96 s`) → OFF **`9.29 s`** (`watch 8.20 s`), **`-15.06 s` (`-61.8%`)**, exact Mann–Whitney $p = 0.0079$, Cliff's $\delta = 1.00$, vs. Imperative **`1.32 s`** (`watch 0.34 s`).
  - Exploratory footprint: ArgoCD median **`~0.25 CPU`**, **`675–688 MiB RAM`** vs. checker **`26.7 MiB RSS`**.

### Block 2 — Adversarial Armor (35 min)
- **Read completely:**
  1. [`docs/defense/adversarial-defense-walkthrough.md`](/Users/miapalovaara/skripsi/docs/defense/adversarial-defense-walkthrough.md) — focus especially on:
     - **§1:** Coverage apples-to-apples attack & 4-part defense.
     - **§3 Attack #2:** `ApplyOutOfSyncOnly=true` (enabled on `argocd-self` at `values.yaml:58`, disabled by default on `invenio-bootstrap` at `values.yaml:217`).
     - **§3 Attack #3:** 4 vs. 5 wave transitions before wave `3` `Deployment/invenio-web`.
     - **§3 Attack #4:** Why paired GitOps H (`23.75 s`) already had a live GitHub webhook (`argocd-cm.yaml:18` + `argocd.vityasy.me`).
     - **§3 Attack #5:** Transparency on `apples-edge-20261228` containing 20 cells (10 I + 10 H).
     - **§3 Attack #6–8:** Negative `-0.38 s` RFC3339 `t_s`, conservative `armed.json` handicap, single-cluster block-randomization inference.
  2. [`docs/defense/qa.md`](/Users/miapalovaara/skripsi/docs/defense/qa.md) — Q1 through Q11.

### Block 3 — Live Source-Code Walkthrough Across All 3 Repos (30 min)
Open and read **only** the 12 files below (ignore everything else). Use [`docs/defense/thesis-and-code-walkthrough.md`](/Users/miapalovaara/skripsi/docs/defense/thesis-and-code-walkthrough.md) if you want sequence diagrams alongside them:

1. **Apparatus (`skripsi/experiments/`):**
   - [`experiments/live/declaration.py:156-193`](/Users/miapalovaara/skripsi/experiments/live/declaration.py:156) — 4-resource allowlist (`selected_fields`).
   - [`experiments/live/apples/frozen.py:57-110`](/Users/miapalovaara/skripsi/experiments/live/apples/frozen.py:57) — SHA-256 frozen manifest loader.
   - [`experiments/live/apples/checker.py:155-230,414-416`](/Users/miapalovaara/skripsi/experiments/live/apples/checker.py:155) — imperative watch daemon (`CONTROL_POLL_SECONDS=0.02`, direct `kubectl apply`).
   - [`experiments/live/apples/observer.py:50-153,224-275`](/Users/miapalovaara/skripsi/experiments/live/apples/observer.py:50) & [`reporting.py:156-172`](/Users/miapalovaara/skripsi/experiments/live/apples/reporting.py:156) — neutral observer & `first_mono` (`t_r`).
   - [`experiments/live/apples/runner.py:245-282,308-388`](/Users/miapalovaara/skripsi/experiments/live/apples/runner.py:245) — unconditional `--include-label` & `armed.json`.
   - [`experiments/live/apples/run_webhook_rollback.py:52-95,260-327`](/Users/miapalovaara/skripsi/experiments/live/apples/run_webhook_rollback.py:52) — Sync-Wave ON/OFF ablation.
   - [`experiments/analysis/stats.py:38-206`](/Users/miapalovaara/skripsi/experiments/analysis/stats.py:38) — exact Wilcoxon (`n <= 16`), Holm, Cliff's $\delta$, paired bootstrap.
2. **Target stack (`invenio-rdm-gitops/`):**
   - [`argocd/apps/values.yaml:58,212-230`](/Users/miapalovaara/invenio-rdm-gitops/argocd/apps/values.yaml:212) — `invenio-bootstrap` (`ignoreDifferences`, `prune`, `selfHeal`; contrast with `argocd-self` line 58).
   - [`k8s/infra/argocd/patches/argocd-cm.yaml`](/Users/miapalovaara/invenio-rdm-gitops/k8s/infra/argocd/patches/argocd-cm.yaml) — `timeout.reconciliation: "30s"` & webhook comment.
   - [`k8s/apps/invenio/resources/invenio-deployment.yaml`](/Users/miapalovaara/invenio-rdm-gitops/k8s/apps/invenio/resources/invenio-deployment.yaml) — `sync-wave: "3"`, `app.kubernetes.io/part-of: invenio-rdm`, `initContainers`.
   - [`k8s/apps/invenio/image-pin/kustomization.yaml`](/Users/miapalovaara/invenio-rdm-gitops/k8s/apps/invenio/image-pin/kustomization.yaml) — same-digest image pin modified in Scenario H.
3. **ArgoCD `v2.12.0` (`local-refs/argo-cd/`):**
   - [`controller/cache/cache.go:573`](/Users/miapalovaara/skripsi/local-refs/argo-cd/controller/cache/cache.go:573), [`controller/appcontroller.go:391,856,1469,1831`](/Users/miapalovaara/skripsi/local-refs/argo-cd/controller/appcontroller.go:391), [`controller/state.go:394-453`](/Users/miapalovaara/skripsi/local-refs/argo-cd/controller/state.go:394), [`controller/sync.go:317-319,509-529`](/Users/miapalovaara/skripsi/local-refs/argo-cd/controller/sync.go:509), [`util/webhook/webhook.go:242-314`](/Users/miapalovaara/skripsi/local-refs/argo-cd/util/webhook/webhook.go:242).

### Block 4 — Citation Spot-Check (20 min)
Skim [`docs/defense/defense-master-guide.md`](/Users/miapalovaara/skripsi/docs/defense/defense-master-guide.md) §3 and [`local-refs/INDEX.md`](/Users/miapalovaara/skripsi/local-refs/INDEX.md) (exact **29/29 1:1 mirror** of `references.bib`: 21 PDFs + 6 HTMLs + 2 ArgoCD repo refs). Open these 6 PDFs once so you recognize their tables instantly:
- [`zhang2026configuration.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/zhang2026configuration.pdf) (p. 1–2, Table 3–4 p. 6–7) & [`rahman2023security.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/rahman2023security.pdf) (p. 1, Fig. 4 p. 8)
- [`sun2022sieve.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/sun2022sieve.pdf) (p. 1) & [`gu2023acto.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/gu2023acto.pdf) (p. 1)
- [`ghosh2025performance.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/ghosh2025performance.pdf) (p. 3, 5) & [`carreira2025ultimate.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/carreira2025ultimate.pdf) (p. 1, 5)
- Stats/method proof: [`demsar2006statistical.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/demsar2006statistical.pdf) (p. 7–8), [`garcia2008extension.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/garcia2008extension.pdf) (p. 12), [`kitchenham2024small.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/kitchenham2024small.pdf) (p. 1, 3), [`hesterberg2015bootstrap.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/hesterberg2015bootstrap.pdf) (p. 1, 18), [`runeson2009case.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/runeson2009case.pdf) (p. 4, 23–24), [`baltes2022sampling.pdf`](/Users/miapalovaara/skripsi/local-refs/papers/baltes2022sampling.pdf) (p. 1–2, 23).

### Block 5 — Timed Rehearsal & Live Q&A Drill (35 min)
1. **Speak all 29 main slides aloud with a stopwatch** (target **22:00–24:00**, hard cap 25:00). Practice jumping directly to Backup Slides **B1–B8** (pages 30–37).
2. **Run a live mock Q&A drill** (ask your AI examiner to fire hostile questions one at a time and grade each answer on accuracy, conciseness, and honesty).

---

## 3. Defense-Day Desktop Setup (4 Windows Ready Before You Enter)

1. **Presentation PDF (fullscreen):** [`presentation/skripsi/main.pdf`](/Users/miapalovaara/skripsi/presentation/skripsi/main.pdf)
2. **Thesis PDF (searchable):** [`content/skripsi/main.pdf`](/Users/miapalovaara/skripsi/content/skripsi/main.pdf)
3. **Editor workspace:** tabs pinned to `declaration.py:156`, `checker.py:190`, `observer.py:50`, `run_webhook_rollback.py:260`, `stats.py:92`, `invenio-rdm-gitops/argocd/apps/values.yaml:212`, and `local-refs/argo-cd/controller/sync.go:509`.
4. **One terminal tab** in `/Users/miapalovaara/skripsi` with verification commands pre-tested:
   ```bash
   (cd experiments/analysis-apples-20261218 && shasum -a 256 -c SHA256SUMS)
   (cd experiments/analysis-apples-20261228 && shasum -a 256 -c SHA256SUMS)
   git -C /Users/miapalovaara/invenio-rdm-gitops diff --stat origin/exp/apparatus-no-hook-20261203 origin/exp/apparatus-no-hook-nowave-20261218
   make check-experiments
   ```

---

## 4. Clean Workspace Map (Post-Prune — Zero Dead Files)

```text
skripsi/
├── content/skripsi/                 # Final thesis LaTeX (Bab I–V, Lampiran A, 7 TikZ diagrams, 29-key references.bib, main.pdf)
├── content/proposal/                # Proposal archive (compiled by CI)
├── presentation/skripsi/            # 37-slide Beamer deck (slides.tex, script.md, main.pdf)
├── presentation/proposal/           # Proposal deck archive (compiled by CI)
├── experiments/
│   ├── cli.py                       # Unified CLI (`python3 -m experiments`)
│   ├── live/                        # Active watch-only apparatus, observer, checker, webhook ablation
│   ├── analysis/                    # Nonparametric stats (Wilcoxon, Holm, Cliff's delta, bootstrap)
│   ├── analysis-apples-20261218/    # Committed SHA-256 verified main (140) + webhook ablation (10) results
│   ├── analysis-apples-20261228/    # Committed SHA-256 verified edge rerun (20: 10 I + 10 H)
│   ├── formal-20261029/             # Provenance/checksums for Lampiran A polling-penalty context
│   └── tests/                       # 88 offline unit tests (100% branch coverage on CLI & declaration)
├── docs/defense/
│   ├── study-plan.md                # <-- START HERE: preparation roadmap & terminology cheat-sheet
│   ├── adversarial-defense-walkthrough.md  # Hostile attacks, 80/20 code map, 29/29 citation audit
│   ├── defense-master-guide.md      # 29-slide timing table, line cross-checks, verbatim PDF quotes
│   ├── thesis-and-code-walkthrough.md      # End-to-end architecture diagrams & runtime lifecycles
│   └── qa.md                        # Crisp Q1–Q11 defense answer bank
├── scripts/check_thesis_style.py    # Automated prose/translationese/structure audit (0 findings)
└── local-refs/ (gitignored)         # 1:1 mirror of references.bib: 21 PDFs + 6 HTMLs + ArgoCD v2.12.0 repo
```
