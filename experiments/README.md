# Eksperimen Konfigurasi Drift (*Watch-Only* dan Ablasi *Sync-Wave*)

Direktori ini berisi perangkat eksperimen terkontrol, skrip analisis statistik nonparametrik, dan *unit test* offline untuk membandingkan prosedur imperatif otomatis (*imperative-watch*) dengan GitOps (ArgoCD v2.12.0) pada *stack* InvenioRDM (26 objek Kubernetes).

## Entrypoint CLI

Seluruh perintah eksperimen dan analisis diakses lewat satu CLI dari root repositori:

```bash
python3 -m experiments --help
python3 -m experiments matrix --plan dry --seed 20261218
python3 -m experiments webhook --help
python3 -m experiments analyze --help
python3 -m experiments analyze-paired --help
```

## Gambaran Arsitektur

```mermaid
flowchart TD
  M[Frozen Manifest SHA-256] --> G[GitOps: ArgoCD v2.12.0<br/>default-full 26 objek]
  M --> I[Imperatif-watch: checker.py + frozen.py<br/>allowlist 4 objek + kubectl apply]
  G --> K[Klaster RKE2 3 node: ns invenio]
  I --> K
  K --> O[Read-Only Observer: observer.py<br/>watch subdetik + konfirmasi 1 dtk]
  O --> A[Analisis: analyze_apples_paired.py<br/>Wilcoxon, Holm, Cliff's delta]
```

- **Mengapa imperatif memakai `checker.py`?** Untuk menghilangkan variasi operator manusia dan jeda *polling*, metode imperatif diotomasi memakai *watch* mandiri yang menjalankan *runbook* `kubectl apply`.
- **Apa yang dibandingkan?** Kedua metode merujuk satu *frozen manifest* (SHA-256 identik) dan diamati bergantian oleh satu *read-only observer* terpisah pada tiga dimensi: (1) evolusi manifest (`5/5` GitOps penuh pada sesi ulang `apples-edge-20261228`, konsisten dengan `4/4` valid sesi utama, vs. `0/5` imperatif *right-censored*), (2) kecepatan pemulihan pada pemicu *watch* setara (imperatif lebih cepat `1,3–2,0` dtk pada 3 perubahan langsung, Holm $p=0{,}0005$; setara pada hapus Deployment, $p=0{,}6753$), dan (3) ablasi kausal *sync-wave* pada *rollback* (`24,35` dtk menjadi `9,29` dtk, `-61,8%`, Mann–Whitney $p=0{,}0079$, vs. `1,32` dtk imperatif).

## Peta Modul (Pemisahan Tanggung Jawab)

| Lapisan / Path | Modul Utama | Tanggung Jawab |
|---|---|---|
| **CLI** [`cli.py`](cli.py) | `cli.py`, `__main__.py` | Entrypoint tunggal (`matrix`, `webhook`, `analyze`, `analyze-paired`) |
| **Domain & Kontrak** [`live/`](live/) | `model.py`, `contract.py`, `declaration.py`, `apples/frozen.py`, `apples/preflight.py` | Definisi kontrak *allowlist* 4 sumber daya, normalisasi *field*, verifikasi *baseline*/*postcondition*, klasifikasi status |
| **Infrastruktur Klaster** [`live/`](live/) | `transport.py`, `sampling.py`, `baseline.py`, `apples/process.py`, `apples/gitops.py` | Wraper `kubectl`, stabilisasi klaster, kontrol *arm* ArgoCD, proses pekerja, operasi cabang Git & *webhook* |
| **Skenario & Orkestrasi** [`live/`](live/) | `scenarios.py`, `apples/runner.py`, `apples/matrix.py`, `apples/checker.py`, `apples/observer.py`, `apples/run_webhook_rollback.py` | Injeksi drift/evolusi/*rollback*, eksekusi sel berpasangan, pemeriksa imperatif-*watch*, pengamat *read-only*, ablasi *webhook* |
| **Telemetri & Pelaporan** [`live/apples/`](live/apples/) | `costs.py`, `audit.py`, `reporting.py` | Pengumpulan beban latar Prometheus/`ps`, ekstraksi jejak audit ArgoCD, format baris bukti JSONL |
| **Analisis Statistik** [`analysis/`](analysis/) | `analyze_apples_paired.py`, `stats.py`, `core.py`, `formatting.py`, `analyze_apples.py` | Uji Wilcoxon eksak, koreksi Holm, Cliff's $\delta$ + *bootstrap* 2.000 resampling, ringkasan biaya |
| **Pengujian** [`tests/`](tests/) | `test_cli.py`, `test_declaration_edges.py`, `test_apples_apparatus.py` | 88 *unit test* offline, 0 `ResourceWarning`, 100% *branch coverage* pada modul kontrak & CLI |

## Ringkasan Sesi Data

| Sesi | Percobaan | Peran di Skripsi |
|---|---|---|
| `apples-live-20261218` | 140 (120 drift terkelola + 10 evolusi label + 10 *rollback*) | Data utama Bab IV (133 penuh, 5 *right-censored*, 2 timeout API, 0 `detection_missed`) |
| `apples-edge-20261228` | 20 (10 evolusi label + 10 *rollback*) | Sesi ulang skenario I/H Bab IV (`5/5` GitOps evolusi label vs. `0/5` imperatif; `4/5` GitOps *rollback* + 1 `baseline_failure` H r01, `5/5` imperatif) |
| `webhook-rollback-waves-20261218` & `webhook-rollback-nowave-20261218` | 10 (5 *sync-wave* ON + 5 OFF, seluruhnya HTTP 200) | Ablasi kausal *sync-wave* Bab IV & Lampiran A |
| `formal-20261029` & `matched1s-20261127b` | 210 (*poll* 5 dtk) + 80 (*poll* 1 dtk) | Konteks studi pendahuluan *polling* (Bab IV & Lampiran A; kode arsip di tag `sidang-skripsi-v1`) |

## Verifikasi Lokal (Gerbang CI)

Jalankan dari root repositori (`make check-experiments`):

```bash
python3 -W error::ResourceWarning -m unittest discover -s experiments/tests -v
uv run --with-requirements experiments/requirements-dev.txt coverage run --rcfile=experiments/.coveragerc -m unittest discover -s experiments/tests
uv run --with-requirements experiments/requirements-dev.txt coverage report --rcfile=experiments/.coveragerc --fail-under=100
uv run --with-requirements experiments/requirements-dev.txt ruff check experiments scripts
uv run --with-requirements experiments/requirements-dev.txt ruff format --check experiments scripts
uv run --with-requirements experiments/requirements-dev.txt mypy
(cd experiments && uv run --with-requirements requirements-dev.txt mypy)
```
