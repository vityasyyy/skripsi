# Live Experiment Harness

Direktori ini berisi apparatus utama *watch-only* & *webhook* ([`apples/`](apples/)) beserta primitif bersamanya di root `live/`:

1. **Apparatus utama *watch-only* & *webhook* ([`apples/`](apples/)):** dipakai untuk seluruh hasil utama Bab IV (`apples-live-20261203` dan `webhook-rollback-20261210c`).
   - `apples/matrix.py` — perencana dan pelaksana batch 100 percobaan berpasangan acak dengan *seed* tercatat.
   - `apples/runner.py`, `apples/process.py`, `apples/reporting.py` — orkestrasi fase per-sel, manajemen proses *observer*/*checker*, dan penyusunan laporan keadilan (*fairness report*).
   - `apples/checker.py` (520 LOC) & `apples/frozen.py` (314 LOC) — pemeriksa imperatif-*watch* luar klaster untuk 4 sumber daya kontrak (*allowlist*).
   - `apples/observer.py` — *read-only observer* terpisah (*watch stream* subdetik + konfirmasi penuh 1 detik).
   - `apples/gitops.py` & `apples/audit.py` — kontrol ArgoCD, rollback cabang eksperimen, dan audit bukti.
   - `apples/costs.py` — pencatatan *resident footprint* ArgoCD (Prometheus 30 dtk) dan proses *checker* (`ps`).
   - `apples/run_webhook_rollback.py` — 5 pengulangan verifikasi rollback GitOps dengan HTTP `POST /api/webhook` ke `argocd-server`.

2. **Primitif bersama (root `live/`):**
   - `model.py`, `transport.py`, `contract.py`, `declaration.py`, `sampling.py`, `scenarios.py` — `Clock`, `Kubectl`, validasi *frozen manifest* SHA-256, kontrak 4 sumber daya, dan injeksi skenario.

> Arsip harness studi pendahuluan *polling* (5 dtk dan 1 dtk) tetap tersedia pada tag git `sidang-skripsi-v1`.

## Invarian Keamanan & Reproduksibilitas

- Tidak ada nilai `Secret` atau kredensial yang ditulis ke log, keluaran JSONL, atau repositori.
- *Read-only observer* tidak memiliki kredensial tulis dan tidak pernah melakukan koreksi.
- Seluruh durasi dihitung dengan jam monotonik (`model.Clock`) disertai cap waktu UTC untuk audit.

Lihat [`../README.md`](../README.md) untuk CLI tunggal (`python3 -m experiments`) serta validasi CI, dan [`apples/README.md`](apples/README.md) untuk rincian operasional apparatus utama.
