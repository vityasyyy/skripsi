# Perangkat Eksperimen Langsung (`experiments/live/`)

Direktori ini berisi perangkat eksperimen *watch-only* dan ablasi *webhook* ([`apples/`](apples/)) beserta modul dasar bersamanya di root `live/`:

1. **Perangkat *watch-only* & ablasi *webhook* ([`apples/`](apples/)):** dipakai untuk seluruh hasil Bab IV (`apples-live-20261218` serta ablasi `webhook-rollback-waves-20261218` dan `webhook-rollback-nowave-20261218`).
   - `apples/matrix.py`: perencana dan pelaksana matriks berpasangan acak (`dry` 10 sel, `edge` 20 sel H/I, `full` 100 sel atau 140 sel dengan `--core-reps 15`) memakai *seed* tercatat.
   - `apples/runner.py`, `apples/preflight.py`, `apples/process.py`, `apples/reporting.py`: orkestrasi fase per sel, validasi *baseline*/*postcondition*, manajemen proses *observer*/*checker*, dan penyusunan laporan keadilan.
   - `apples/checker.py` & `apples/frozen.py`: pemeriksa imperatif-*watch* luar klaster untuk 4 sumber daya kontrak (*allowlist*).
   - `apples/observer.py`: *read-only observer* terpisah (aliran *watch* subdetik + konfirmasi penuh 1 detik).
   - `apples/gitops.py` & `apples/audit.py`: kontrol ArgoCD, cabang eksperimen *rollback*, dan audit bukti.
   - `apples/costs.py`: pencatatan konsumsi latar ArgoCD (Prometheus 30 dtk) dan proses *checker* (`ps`).
   - `apples/run_webhook_rollback.py`: 5 pengulangan *rollback* GitOps dengan HTTP `POST /api/webhook` ke `argocd-server` (*sync-wave* ON vs. OFF).

2. **Modul dasar bersama (root `live/`):**
   - `model.py`, `transport.py`, `contract.py`, `declaration.py`, `sampling.py`, `baseline.py`, `scenarios.py`: `Clock`, wraper `Kubectl`, validasi *frozen manifest* SHA-256, kontrak 4 sumber daya, stabilisasi *baseline*, dan injeksi skenario.

> Arsip perangkat studi pendahuluan *polling* (5 dtk dan 1 dtk) tetap tersedia pada tag git `sidang-skripsi-v1`.

## Invarian Keamanan & Reproduksibilitas

- Tidak ada nilai `Secret` atau kredensial yang ditulis ke log, keluaran JSONL, atau repositori.
- *Read-only observer* tidak memegang kredensial tulis dan tidak pernah memperbaiki drift.
- Seluruh durasi dihitung dengan jam monotonik (`model.Clock`) disertai cap waktu UTC untuk audit.

Lihat [`../README.md`](../README.md) untuk CLI tunggal (`python3 -m experiments`) serta validasi CI, dan [`apples/README.md`](apples/README.md) untuk rincian operasional.
