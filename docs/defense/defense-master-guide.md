# Master Panduan Sidang Skripsi: Presentasi, Cross-Check Kode, dan Kutipan Referensi

> **Cakupan:** Panduan menyeluruh untuk mempresentasikan **29 slide utama (24 isi + 5 transisi bab) + 8 slide cadangan B1–B8** (`presentation/skripsi/main.pdf`, 37 halaman, target 24:05 menit), membuka baris kode yang tepat di `experiments/` dan ArgoCD `v2.12.0` (`local-refs/argo-cd/`), serta memverifikasi setiap klaim sitasi langsung terhadap kalimat asli dan halaman PDF di `local-refs/papers/`.

---

## 1. Alur Presentasi 29 Slide (Target 24:05, Rentang 20–25 Menit)

| Slide | Bab / Judul | Durasi | Inti yang Disampaikan | Backup Terkait |
|---|---|---:|---|---|
| **S1** | Sampul | 0:25 | Perkenalan, judul skripsi, fokus evaluasi komparatif terkontrol imperatif vs. GitOps. | — |
| **S2** | Agenda & alur presentasi | 0:35 | Peta Bab I–V mengikuti struktur naskah dari prinsip dasar sampai bukti kausal. | — |
| **S3** | *Transisi: Bab I Pendahuluan* | 0:10 | Pembuka Bab I. | — |
| **S4** | Fondasi K8s & *configuration drift* | 0:55 | Prinsip dasar *desired vs. actual state*, dua tekanan operasional (*runtime drift* & evolusi multi-service), beda drift vs. cacat statis. | — |
| **S5** | Bukti empiris kerapuhan konfigurasi & pengendali | 1:05 | Zhang 2026 (719 cacat / 15 kategori / 533 = 74,1% + 52 *inexecutability*); Rahman 2023 (1.051 kasus / 11 kategori lengkap); Sieve (46 bug / 10 pengendali) & Acto (56 bug / 11 operator). | B8 |
| **S6** | Dilema arsitektur & rumusan masalah | 0:55 | Prosedur imperatif (ringan, tapi rawan perawatan/drift; Carreira 2026) vs. GitOps (kontinu, tapi kurva belajar & komponen; Kagganti Nataraja 2025, Matubber 2025). Sampaikan pernyataan masalah *first-principles* (tanpa blok pertanyaan). | — |
| **S7** | Batasan, tujuan, & manfaat | 0:50 | Kunci ruang lingkup §1.3 sejak awal + 3 tujuan dan manfaat praktis/akademis (§1.4–§1.5). | — |
| **S8** | *Transisi: Bab II Tinjauan Pustaka* | 0:10 | Pembuka Bab II. | — |
| **S9** | Paradigma: imperatif, deklaratif, & GitOps | 1:05 | Borg/Omega *observe–compare–act*, 4 prinsip OpenGitOps v1.0.0, dan diagram `fig-control-loop-deck.pdf`. | — |
| **S10** | Bedah kode ArgoCD v2.12.0: jalur *watch* klaster | 1:05 | `LiveStateCache` → `handleObjectUpdated` → `appRefreshQueue` → `CompareAppState` 26 objek → `autoSync` (path/baris kode ada di Bagian 2 panduan ini & Backup B7). | B7 |
| **S11** | Bedah kode ArgoCD v2.12.0: sisi Git, *webhook*, & *sync-wave* | 1:05 | `HandleEvent`, 6 tahap `-1..4` InvenioRDM, dan `delayBetweenSyncWaves` (5 transisi penuh = 10 dtk; 4 transisi sebelum tahap `3` = 8 dtk jeda tunggu bawaan di luar rekonsiliasi & cek kesehatan tahap pendahulu). | B7 |
| **S12** | Penelitian terkait & celah riset | 1:00 | Tabel 5 studi terverifikasi (D'Amore 2021, Carreira 2026, Ghosh 2025, Kagganti Nataraja 2025, Matubber 2025) vs. posisi kita. | B8 |
| **S13** | *Transisi: Bab III Metode Penelitian* | 0:10 | Pembuka Bab III. | — |
| **S14** | Evolusi rancangan: *polling penalty* ke *watch-only* | 0:55 | Bukti pendahuluan: *poll* 5 dtk → 4,2–4,3 dtk; *poll* 1 dtk → 0,29–0,31 dtk & ConfigMap berbalik → alasan desain utama *watch-only*. | B6 |
| **S15** | Desain kuasi-eksperimen, kesetaraan, & 3 dimensi | 1:00 | Turunkan rumusan masalah Bab I ke 3 dimensi evaluasi (§3.1.2) + `fig-fairness.pdf` (*frozen manifest* SHA-256 + *read-only observer*). | B4 |
| **S16** | Mekanisme & batas kontrak deklaratif | 1:00 | `fig-mechanism.pdf` + daftar eksak 4 objek & *field* `allowlist` di `declaration.py` (jelaskan kenapa label `part-of` di luar kontrak). | — |
| **S17** | Beban uji InvenioRDM & arsitektur RKE2 | 1:00 | `fig-runtime-architecture-deck.pdf`: klaster RKE2 3 node, 26 objek lintas 6 *sync-wave*, penangguhan/pemulihan ArgoCD saat sel imperatif. | — |
| **S18** | Enam skenario & protokol ablasi *sync-wave* | 1:00 | 120 drift terkelola ($n=15$ pasangan), 10 + 10 ulang evolusi label `part-of`, 10 *rollback* + 10 ablasi *webhook* cabang kembar ON vs. OFF. | — |
| **S19** | Garis waktu pengukuran & strategi statistik | 1:00 | `fig-measurement-timeline-deck.pdf` ($t_0 \to t_{\text{obs}} \to t_s/t_a \to t_{r,\text{watch}} \to t_r$), alasan Wilcoxon/Holm/Cliff's $\delta$/bootstrap + *right-censored*. | B4 |
| **S20** | *Transisi: Bab IV Hasil dan Analisis* | 0:10 | Pembuka Bab IV. | — |
| **S21** | Kelengkapan & integritas data seluruh sesi | 0:50 | 140 sesi utama (133 teramati + 5 *right-censored* + 2 timeout API), 10/10 sesi ulang evolusi, 10/10 ablasi *webhook*, 0 kegagalan deteksi. | B7 |
| **S22** | **Hasil 1:** Evolusi manifest | 1:05 | Label `part-of`: GitOps **5/5 penuh** (`apples-edge-20261228`, 2,76 dtk; *watch* 1,93 dtk; konsisten 4/4 valid utama) vs. imperatif **0/5** (>300 dtk). Jelaskan kenapa `kubectl diff` mentah gagal. | — |
| **S23** | **Hasil 2:** Waktu respons 4 drift terkelola | 1:05 | `fig-recovery-bars.pdf`: $t_{\text{obs}}$ setara (0,08–0,13 dtk, selisih berpasangan median $\le 14$ ms, Holm $p \ge 0{,}128$); **mitos kecepatan berbalik**: imperatif lebih cepat 1,3–2,0 dtk pada 3 mutasi *in-place*. | B1 |
| **S24** | **Hasil 2 (lanjutan):** Plot CI & penyebab mekanis | 1:05 | `fig-paired-ci-deck.pdf`: 15/15 pasangan konsisten ($p=0{,}0005$, $\delta=-1{,}00$) karena `CompareAppState` 26 objek vs. `kubectl apply` 1 objek; hapus Deployment setara ($p=0{,}6753$) karena `DELETE` *missing* di `LiveStateCache`. | B1, B2 |
| **S25** | **Hasil 3:** *Rollback* & ablasi kausal *sync-wave* | 1:05 | `fig-rollback-bars.pdf`: cabang kembar HTTP 200 `/api/webhook` (0,09–0,12 dtk) → hapus `sync-wave` pangkas **24,35 → 9,29 dtk (-15,06 dtk / -61,8%, $p=0{,}0079$, $\delta=1{,}00$)** vs. 1,32 dtk imperatif. | B3 |
| **S26** | Dekomposisi kausal *sync-wave* & beban latar | 1:05 | Hubungkan -15,06 dtk ke `delayBetweenSyncWaves` (4 × 2 dtk = 8 dtk sebelum tahap `3` + ~7 dtk rekonsiliasi & cek kesehatan tahap pendahulu; 5 × 2 dtk = 10 dtk untuk sinkronisasi penuh) & sisa ~7,3 dtk render 26 objek; konteks beban latar ArgoCD (median ~0,25 core, 675–688 MiB, rentang sisi GitOps 575–859 MiB). | B3, B5 |
| **S27** | Pembahasan: peta kompromi & ancaman validitas | 1:00 | Kerangka keputusan adopsi (4 dimensi) + 4 ancaman validitas (§3.10). | B5 |
| **S28** | *Transisi: Bab V Kesimpulan dan Saran* | 0:10 | Pembuka Bab V. | — |
| **S29** | Kesimpulan & saran pekerjaan lanjutan | 1:05 | 4 poin kesimpulan menjawab rumusan masalah + 4 arah riset lanjutan. | B7, B8 |

---

## 2. Cross-Check Kode Sumber (`experiments/` & ArgoCD `v2.12.0`)

### A. Kode ArgoCD `v2.12.0` (Clone Lokal: `local-refs/argo-cd/`, Tag `v2.12.0`, Commit `ec30a48`)

| Klaim di Skripsi (Bab II, IV, V) | File & Baris Tepat | Fungsi / Mekanisme |
|---|---|---|
| Jalur *watch* sisi klaster tanpa menunggu timer periodik | `local-refs/argo-cd/controller/cache/cache.go:573` & `controller/appcontroller.go:391` | `LiveStateCache` memanggil `onObjectUpdated`; `handleObjectUpdated(managedByApp, ref)` memetakan objek ke `Application` pemilik, menolak self-reference, mengecek shard/namespace |
| Penjadwalan penyegaran ke *workqueue* berbatas laju | `local-refs/argo-cd/controller/appcontroller.go:856` | `requestAppRefresh(...)`: memasukkan kunci aplikasi ke `appRefreshQueue` |
| Pemrosesan antrean penyegaran | `local-refs/argo-cd/controller/appcontroller.go:1469` | `processAppRefreshQueueItem()`: menjalankan perbandingan status dan `autoSync` |
| Eksekusi *self-heal* & pengecekan operasi aktif (`app.Operation != nil`) | `local-refs/argo-cd/controller/appcontroller.go:1831` | `autoSync(...)`: memicu sinkronisasi otomatis bila `OutOfSync` dan `selfHeal` aktif |
| Perbandingan struktural penuh 26 objek (*default-full*) via gRPC `repo-server` | `local-refs/argo-cd/controller/state.go:394` | `CompareAppState(...)`: memanggil `GetRepoObjs(...)` dan membandingkan seluruh manifest ternormalisasi terhadap `LiveStateCache` |
| Jeda bawaan 2 detik antar-tahap *sync-wave* (4 transisi = 8 dtk sebelum tahap `3`; 5 transisi = 10 dtk penuh) | `local-refs/argo-cd/controller/sync.go:43, 517-529` | `EnvVarSyncWaveDelay = "ARGOCD_SYNC_WAVE_DELAY"` & `delayBetweenSyncWaves(...)`: menyisipkan `time.Sleep(2 * time.Second)` pada setiap transisi `!finalWave` |
| Penerimaan HTTP `POST /api/webhook` & penyegaran seketika | `local-refs/argo-cd/util/webhook/webhook.go:242` | `ArgoCDWebhookHandler.HandleEvent(payload)`: mencocokkan repo/cabang/path berubah lalu memanggil `argo.RefreshApp(..., RefreshTypeNormal)` |
| Nilai bawaan `timeout.reconciliation` 180 detik | `local-refs/argo-cd/docs/operator-manual/argocd-cm.yaml:322` | `timeout.reconciliation: 180s` (disetel `30s` di klaster uji) |

### B. Kode Perangkat Eksperimen (`experiments/`)

| Klaim di Skripsi (Bab III & IV) | File & Fungsi / Baris | Peran |
|---|---|---|
| Entrypoint CLI tunggal (`matrix`, `webhook`, `analyze`, `analyze-paired`) | `experiments/cli.py:14-67` | Dispatch seluruh subcommand eksperimen dan analisis |
| Kontrak *allowlist* 4 sumber daya & daftar eksak *field* pantau | `experiments/live/declaration.py:156-193` | `selected_fields()`: `Deployment` (`image`, `requests`/`limits` CPU & memori), `ConfigMap` (`/data/*`), `SealedSecret` (anotasi drift khusus), `Service` (`type`, selector, `port`, `targetPort`); tidak menyertakan `app.kubernetes.io/part-of` |
| Pemuatan *frozen manifest* dengan verifikasi SHA-256 tunggal | `experiments/live/apples/frozen.py:57-110` | `load()`: memverifikasi hash SHA-256 dan membangun tepat 4 objek kontrak |
| Pemeriksa imperatif-*watch* (`t_s`, `t_a`, `kubectl apply` 1 objek) | `experiments/live/apples/checker.py:190-230` | `Checker._evaluate()`: menerima kejadian *watch* dan langsung menerapkan manifest objek terdampak |
| Pengamat *read-only* terpisah ($t_{\text{obs}}$, $t_{r,\text{watch}}$, $t_r$) | `experiments/live/apples/observer.py:181, 487` & `runner.py:252` | `Observer` tanpa kredensial tulis; `runner.py:252` mengirim `--include-label app.kubernetes.io/part-of` pada seluruh sel matriks agar pengamat tetap buta skenario |
| Stabilisasi *baseline* & penangguhan/pemulihan *arm* ArgoCD | `experiments/live/baseline.py` | `stabilize_baseline()`, `ArmController.activate()` / `restore()` |
| Injeksi skenario drift & evolusi label (`_plan_b`..`_plan_e`, `inject`, `inject_i`, `reset_i`, `repair`) | `experiments/live/scenarios.py` | Skenario B–E & I (sedangkan *rollback* H dikelola bersama `runner.py` & `preflight.py`) |
| Verifikasi *baseline*, label cakupan, *postcondition*, & klasifikasi status | `experiments/live/apples/preflight.py` | `verify_coverage_label()`, `classify_status()`, `h_reference()`, `verify_baseline()`, `verify_postcondition()` |
| Penjaga kesiapan ArgoCD (`Synced` + `Healthy`) | `experiments/live/apples/gitops.py:279-293` | `wait_for_revision()`: menunggu status `Synced` dan `Healthy` sekaligus |
| Orkestrasi satu sel eksperimen & penyimpanan bukti JSONL | `experiments/live/apples/runner.py` | `run_cell()`, `_prepare_cell()`, `_execute_injection()`, `_await_endpoints()`, `_finalize_cell()` |
| Pengacakan pasangan ber-*seed*, matriks 140 sel, & rencana edge 20 sel | `experiments/live/apples/matrix.py` | `build_matrix()`, `build_edge_plan()`, penjadwalan pasangan acak dan pencatatan parameter efektif |
| Ablasi kausal *webhook* (`sync-wave` ON vs. OFF) | `experiments/live/apples/run_webhook_rollback.py` | Mengirim HTTP `POST /api/webhook` dan mencatat waktu *git push*, *webhook*, pasca-*webhook* |
| Uji Wilcoxon eksak, koreksi Holm, Cliff's $\delta$ + *bootstrap* 2.000 | `experiments/analysis/stats.py` & `experiments/analysis/analyze_apples_paired.py` | Menghasilkan `experiments/analysis-apples-20261218/apples_live_paired.json` |
| Bukti hasil terverifikasi checksum SHA-256 & baris mentah | `experiments/analysis-apples-20261218/` & `experiments/analysis-apples-20261228/` | Sumber angka tabel & grafik Bab IV (`PROVENANCE.json`, `SHA256SUMS`, `apples_live_paired.json`, `apples_live_costs.json`, `apples_edge_summary.json`, `webhook_*`) |

---

## 3. Cross-Check Kutipan Referensi terhadap PDF Lokal (`local-refs/papers/`)

Setiap 29 sitasi di `content/skripsi/references.bib` (100%, nol *ghost citation*) memiliki salinan lokal legal di `local-refs/`. Tabel berikut memetakan klaim di skripsi langsung ke **kalimat asli, angka terverifikasi, dan nomor halaman PDF/arsip lokal**:

| BibTeX Key | Dipakai di | File Lokal & Halaman | Kutipan / Bukti Verbatim di PDF |
|---|---|---|---|
| `zhang2026configuration` | Bab I, II, S5 | `local-refs/papers/zhang2026configuration.pdf` (hlm. 1–2, Table 3–4 hlm. 4–7) | *"We study 719 defects that we extract from 2,260 Kubernetes configuration scripts..."* (hlm. 1); *"533 of the 719 defects to cause crashes, incorrect operations, or outages."* (hlm. 2); Table 3 mencatat **15 kategori** (Entity Referencing 125, Unsatisfied Dependency 105, Security 92, Data Fields 87, Version Incompatibility 58, Container Provisioning 52, Custom Resource 46, Conditional 40, Volume Mounting 30, Probing 22, Namespaces 15, Incorrect Helming 13, Pod Scheduling 12, Property Annotation 12, Orphanism 10); Table 4 mencatat 52 cacat *configuration inexecutability*. |
| `rahman2023security` | Bab I, II, S5 | `local-refs/papers/rahman2023security.pdf` (hlm. 1, Fig. 4 hlm. 8) | **1.051 miskonfigurasi dalam 2.039 manifest dari 92 repositori OSS** (hlm. 1); Fig. 4 (hlm. 8) memuat **11 kategori lengkap**: Insecure HTTP (58,8%), Hard-coded Secret (15,9%), Absent `securityContext` (10,3%), Absent Resource Limit (8,7%), Capability Misuse (2,5%), Activation of `hostNetwork` (1,6%), Privileged `securityContext` (1,1%), Docker Socket Mounting (0,5%), Activation of `hostPID` (0,3%), Activation of `hostIPC` (0,1%), Escalated Privileges for Child Container Processes (0,1%). |
| `sun2022sieve` | Bab I, II, S5 | `local-refs/papers/sun2022sieve.pdf` (hlm. 1) | *"To date, Sieve has efficiently found 46 serious safety and liveness bugs (35 confirmed and 22 fixed) in ten popular controllers with a low false-positive rate of 3.5%."* |
| `gu2023acto` | Bab I, II, S5 | `local-refs/papers/gu2023acto.pdf` (hlm. 1) | *"To date, Acto has helped find 56 serious new bugs (42 were confirmed and 30 have been fixed) in eleven Kubernetes operators with few false alarms."* |
| `hummer2013testing` | Bab I, II | `local-refs/papers/hummer2013testing.pdf` (hlm. 1) | *"These automations comprise a series of steps that should be idempotent to guarantee repeatability and convergence."* |
| `rahman2019systematic` | Bab II | `local-refs/papers/rahman2019systematic.pdf` (hlm. 1) | *"A Systematic Mapping Study of Infrastructure as Code Research"*: pemetaan 33.887 publikasi awal hingga peta riset cacat dan pengujian IaC. |
| `ghosh2025performance` | Bab I, II, S12 | `local-refs/papers/ghosh2025performance.pdf` (hlm. 1, 3, 5) | *"...assessing the latency and resource overheads of three widely used GitOps operators: Argo CD, Flux CD, and ConfigSync."* (hlm. 1); *Results Collector* terpisah (hlm. 3); $t_{\text{recon}}$ ArgoCD 0,5–0,8 dtk, Flux CD 0,5–5 dtk, ConfigSync 0,8–8 dtk dan $t_{\text{sync}}$ 50–100 dtk (hlm. 5). |
| `damore2021gitops` | Bab I, II, S12 | `local-refs/papers/damore2021gitops.pdf` (hlm. 3, Bab 3–4) | *"Part of the thesis work concerns the development of a 'pull-based' GitOps pipeline, using ArgoCD as a continuous deployment operator..."* (hlm. 3); membandingkan *push-based* vs. *pull-based* pipeline tanpa pembanding imperatif-*watch* setara. |
| `carreira2025ultimate` | Bab I, II, S6, S12 | `local-refs/papers/carreira2025ultimate.pdf` (hlm. 1, 5) | **59.157 diskusi** (Stack Overflow, Reddit, Ansible Forum) + **20 wawancara** (hlm. 1); RQ1 (hlm. 5): **7 kategori kendala inti** (*Control/Data Flow and Execution*, *Reliability*, *Lack of Support*, *Usability*, *Performance and Scalability*, *Maintenance*, *Information Gaps*); wawancara hlm. 5: *"Deletes are hard..."* dan *configuration drift* ($n=5$). |
| `kaggantinataraja2025security` | Bab I, II, S6, S12 | `local-refs/papers/kaggantinataraja2025security.pdf` (hlm. 3, 6, 28) | *"Kubescape measured 87% compliance for the declarative deployment (13/15 controls) versus an estimated <50% for the imperative path..."* (hlm. 3); *"The YAML syntax and Kubernetes resource schemas require a learning curve..."* (hlm. 6); imperatif praktis untuk *rapid prototyping* / skala kecil (hlm. 28 PDF). |
| `matubber2025managing` | Bab I, II, S6, S12 | `local-refs/papers/matubber2025managing.pdf` (hlm. i, Tabel 4.1, hlm. 86) | *"validated against a legacy semi-automated system... showing a 50% improvement... for both reconciliation time and deployment latency"* (hlm. i; Tabel 4.1 mencatat rekonsiliasi ~59% dari 52,1 ke 21,3 dtk dan MTTA ~50% dari 73,4 ke 36,5 dtk); *"measure the operational overhead involved in transitioning from imperative scripting to declarative continuous reconciliation"* (hlm. 86). |
| `pohjola2025mitigating` | Bab II | `local-refs/papers/pohjola2025mitigating.pdf` (hlm. 3) | *"The mismatch between the actual environment state and the environment IaC definition leads to limited visibility in the environment, increased complexity and uncertainness."* Menyoroti perubahan *unmonitored* dan *unmanaged resources*. |
| `burns2016borg` & `verma2015borg` | Bab II, S9 | `local-refs/papers/burns2016borg.pdf` (hlm. 13–14) & `verma2015borg.pdf` | Fondasi arsitektur *control plane* dan loop rekonsiliasi Borg, Omega, dan Kubernetes. |
| `runeson2009case` & `baltes2022sampling` | Bab III | `local-refs/papers/runeson2009case.pdf` (hlm. 4, 23–24) & `baltes2022sampling.pdf` (hlm. 1–2, 23) | Pedoman studi kasus SE & definisi kuasi-eksperimen (`runeson2009case` hlm. 4) serta batas generalisasi populasi dan ancaman validitas (`baltes2022sampling`). |
| `kitchenham2024small` | Bab II, III, IV | `local-refs/papers/kitchenham2024small.pdf` (hlm. 1, 3) | Rekomendasi analisis sampel kecil non-normal dan ukuran efek Cliff's $\delta$ pada eksperimen SE. |
| `demsar2006statistical` & `garcia2008extension` | Bab II, III, IV | `local-refs/papers/demsar2006statistical.pdf` (hlm. 7–8, 12–13) & `garcia2008extension.pdf` (hlm. 12) | Uji berpasangan *Wilcoxon signed-rank* (`demsar2006statistical` §3.1.3) dan rumus koreksi *adjusted p-value* langkah-turun Holm (`garcia2008extension` hlm. 12). |
| `hesterberg2015bootstrap` | Bab II, III, IV | `local-refs/papers/hesterberg2015bootstrap.pdf` (hlm. 1, 18) | *Bootstrap* nonparametrik dan perilaku interval kepercayaan persentil pada sampel kecil. |
| `chacon2014git` | Bab II | `local-refs/papers/chacon2014git.pdf` | *Pro Git* (edisi ke-2, CC-BY-NC-SA): kontrol versi Git. |
| `opengitops2021`, `argocd2025sync`, `cncf2025gitops`, `kubernetes2025objects`, `dora2024metrics`, `inveniordm2025` | Bab II, III, S9 | `local-refs/web/*.html` & `local-refs/argo-cd/docs/` | Arsip HTML lokal dokumen resmi OpenGitOps v1.0.0, Argo CD Auto-Sync, artikel konteks CNCF, Kubernetes Object Management, DORA Four Keys, dan InvenioRDM CERN. |

---

## 4. Perintah Verifikasi Cepat Saat Sidang

```bash
# 1. Verifikasi integritas data hasil eksperimen (SHA-256)
(cd experiments/analysis-apples-20261218 && shasum -a 256 -c SHA256SUMS)
(cd experiments/analysis-apples-20261228 && shasum -a 256 -c SHA256SUMS)

# 2. Jalankan 88 unit test (0 ResourceWarning) + 100% branch coverage + ruff + mypy
make check-experiments

# 3. Audit gaya bahasa, translationese, dan struktur subbab
python3 scripts/check_thesis_style.py

# 4. Bangun ulang PDF skripsi dan deck (0 warning, 0 overfull)
export PATH="/Library/TeX/texbin:$PATH"
make skripsi
make presentation-skripsi
```
