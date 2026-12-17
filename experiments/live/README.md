# Live Experiment Harness

Direktori ini berisi dua kelompok berkas:

1. **Apparatus utama *watch-only* & *webhook* ([`apples/`](apples/)):** dipakai untuk seluruh hasil utama Bab IV (`apples-live-20261203` dan `webhook-rollback-20261210c`).
   - `apples/runner.py` — orkestrator 100 percobaan berpasangan acak dengan *seed* tercatat.
   - `apples/checker.py` (520 LOC) & `apples/frozen.py` (314 LOC) — pemeriksa imperatif-\textit{watch} luar klaster untuk 4 sumber daya kontrak (*allowlist*).
   - `apples/observer.py` — *read-only observer* terpisah (*watch stream* subdetik + konfirmasi penuh 1 detik).
   - `apples/gitops.py` — kontrol ArgoCD (*pause/restore auto-sync* pada percobaan imperatif, rollback cabang eksperimen).
   - `apples/costs.py` — pencatatan *resident footprint* ArgoCD (Prometheus 30 dtk) dan proses *checker* (`ps`).
   - `apples/run_webhook_rollback.py` — 5 pengulangan verifikasi rollback GitOps dengan HTTP `POST /api/webhook` ke `argocd-server`.

2. **Modul bersama & arsip harness pendahuluan (root `live/`):**
   - `model.py`, `transport.py`, `contract.py`, `declaration.py`, `sampling.py` — primitif bersama (`Clock`, `Kubectl`, validasi *frozen manifest* SHA-256, kontrak 4 sumber daya).
   - `harness.py`, `run_matrix.py`, `scenarios.py`, `timeline.py`, `convert.py` — harness studi pendahuluan *polling* (5 dtk dan 1 dtk) yang dipertahankan untuk reproduksibilitas dan *test coverage*.

## Invarian Keamanan & Reproduksibilitas

- Tidak ada nilai `Secret` atau kredensial yang ditulis ke log, keluaran JSONL, atau repositori.
- *Read-only observer* tidak memiliki kredensial tulis dan tidak pernah melakukan koreksi.
- Seluruh durasi dihitung dengan jam monotonik (`model.Clock`) disertai cap waktu UTC untuk audit.

Lihat [`../README.md`](../README.md) untuk perintah validasi CI lengkap dan [`apples/README.md`](apples/README.md) untuk rincian operasional apparatus utama.
