# Eksperimen Konfigurasi Drift (Watch-Only & Webhook)

Direktori ini berisi apparatus eksperimen terkontrol, skrip analisis statistik nonparametrik, dan suite pengujian offline untuk membandingkan prosedur imperatif otomatis (*imperative-watch*) dengan GitOps (ArgoCD v2.12.0) pada *stack* InvenioRDM (26 objek Kubernetes).

## Entrypoint CLI

Seluruh perintah eksperimen dan analisis diakses lewat satu CLI dari root repositori:

```bash
python3 -m experiments --help
python3 -m experiments matrix --plan dry --seed 20261203
python3 -m experiments webhook --help
python3 -m experiments analyze --help
python3 -m experiments analyze-paired --help
```

## Gambaran Arsitektur (Penjelasan 60 Detik)

```mermaid
flowchart TD
  M[Frozen Manifest SHA-256] --> G[GitOps: ArgoCD v2.12.0<br/>55 baris YAML, 26 objek]
  M --> I[Imperatif-watch: checker.py + frozen.py<br/>834 baris Python, allowlist 4 objek]
  G --> K[Klaster RKE2: ns invenio]
  I --> K
  K --> O[Read-Only Observer: observer.py<br/>watch stream subdetik + cek penuh 1 dtk]
  O --> A[Analisis: analyze_apples.py &<br/>analyze_apples_paired.py]
```

- **Kenapa imperatif memakai `checker.py`?** Untuk menyingkirkan variasi reaksi operator manusia dan jeda pemeriksaan berkala (*polling penalty*), metode imperatif diotomasi memakai *watch* mandiri yang menjalankan *runbook* `kubectl apply`.
- **Apa yang dibandingkan?** Kedua metode mengacu pada satu *frozen manifest* (SHA-256 identik) dan diamati bergantian oleh satu *read-only observer* terpisah. Selisih hasil murni mencerminkan arsitektur: cakupan deklaratif saat manifest berkembang (5/5 vs. 0/5), ukuran permukaan kode (55 baris YAML vs. 834 baris Python), *resident footprint* (~0,23 core, ~700 MiB vs. 26,7 MiB RSS), orkestrasi *sync-wave* pada rollback (25,57 / 24,15 dtk *webhook* vs. 1,51 dtk), serta waktu deteksi dan pemulihan.

## Peta Direktori

| Path | Peran |
|---|---|
| [`cli.py`](cli.py) / [`__main__.py`](__main__.py) | Entrypoint CLI tunggal (`python3 -m experiments <subcommand>`) |
| [`live/apples/`](live/apples/) | Apparatus utama *watch-only* (`runner.py`, `process.py`, `reporting.py`, `matrix.py`, `checker.py`, `frozen.py`, `observer.py`, `gitops.py`, `costs.py`, `audit.py`) dan verifikasi *webhook* (`run_webhook_rollback.py`) |
| [`live/`](live/) (root) | Primitif bersama (`model.py`, `transport.py`, `contract.py`, `declaration.py`, `sampling.py`, `scenarios.py`) |
| [`analysis/`](analysis/) | Analisis statistik nonparametrik (`analyze_apples.py`, `analyze_apples_paired.py`, `core.py`, `formatting.py`, `stats.py`) |
| [`tests/`](tests/) | Suite *unit test* offline (100% *branch coverage* di CI) |

> **Catatan arsip studi pendahuluan *polling*:** Harness *polling* awal (`formal-20261029` 5 dtk dan `matched1s-20261127b` 1 dtk) telah dihapus dari `main` agar repositori tetap ringkas dan terfokus pada apparatus utama; arsip lengkapnya tetap dapat direproduksi melalui tag git `sidang-skripsi-v1`.

## Ringkasan Sesi Data

| Sesi | Percobaan | Peran di Skripsi |
|---|---|---|
| `apples-live-20261203` | 100 (80 drift terkelola + 10 evolusi label + 10 rollback) | Data utama Bab IV (95 penuh, 5 *right-censored*, 0 `detection_missed`) |
| `webhook-rollback-20261210c` | 5 rollback GitOps dengan HTTP `POST /api/webhook` | Verifikasi *sync-wave* Bab IV & Lampiran A (5/5 HTTP 200) |
| `formal-20261029` & `matched1s-20261127b` | 210 (*poll* 5 dtk) + 80 (*poll* 1 dtk) | Konteks *polling penalty* (Bab IV & Lampiran A; kode arsip di tag `sidang-skripsi-v1`) |

## Verifikasi Lokal (Gerbang CI)

Jalankan dari root repositori (`make check-experiments`):

```bash
python3 -m unittest discover -s experiments/tests -v
coverage run --rcfile=experiments/.coveragerc -m unittest discover -s experiments/tests
coverage report --rcfile=experiments/.coveragerc --fail-under=100
ruff check experiments
ruff format --check experiments
(cd experiments && mypy)
```

## Referensi Lanjutan

- Panduan modul *live* dan batas kontrak: [`live/README.md`](live/README.md) dan [`live/apples/README.md`](live/apples/README.md).
- Panduan skrip analisis statistik: [`analysis/README.md`](analysis/README.md).
