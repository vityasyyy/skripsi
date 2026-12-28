# Master Panduan Sidang Skripsi: Presentasi, Cross-Check Kode, dan Kutipan Referensi

> **Cakupan:** Panduan menyeluruh untuk mempresentasikan 16 slide utama + 8 slide cadangan (`presentation/skripsi/main.pdf`), membuka baris kode yang tepat di `experiments/` dan ArgoCD `v2.12.0` (`local-refs/argo-cd/`), serta memverifikasi setiap klaim sitasi langsung terhadap kalimat asli dan halaman PDF di `local-refs/papers/`.

---

## 1. Alur Presentasi 16 Slide (Target ~13:20)

| Slide | Judul | Durasi | Inti yang Disampaikan | Backup Terkait |
|---|---|---:|---|---|
| **S1** | Sampul | 0:20 | Perkenalan, judul skripsi, fokus evaluasi empiris terkontrol imperatif-*watch* vs. GitOps (ArgoCD). | — |
| **S2** | Latar belakang: *configuration drift* | 0:50 | Bedakan *drift* runtime vs. cacat statis. Kutip Zhang et al. (2026: 533/719 cacat = 74,1% picu gangguan) dan Rahman et al. (2023: 11 kategori). | B8 |
| **S3** | Dilema adopsi GitOps & rumusan masalah | 0:50 | Dilema tim skala menengah: bertahan di `kubectl` vs. pasang *control plane* ArgoCD (beban operasional & kurva belajar: Kagganti Nataraja 2025, Matubber 2025). Bacakan rumusan masalah tunggal. | — |
| **S4** | Penelitian terkait & celah riset | 0:50 | Studi lama tidak menyetarakan pemicu *watch* (D'Amore 2021, Matubber 2025) atau hanya membandingkan sesama operator GitOps (Ghosh et al. 2025); Carreira et al. (2026) soroti kendala *playbook* Ansible. | B8 |
| **S5** | Arsitektur internal ArgoCD v2.12.0 | 1:00 | Tunjukkan bahwa ArgoCD bukan sekadar *polling*: ada jalur *watch* (`LiveStateCache` → `handleObjectUpdated` → `appRefreshQueue` → `CompareAppState` 26 objek → `autoSync`) dan jalur Git (`HandleEvent` webhook + `sync-wave -1..4`). | — |
| **S6** | Perbandingan mekanisme *watch* | 0:50 | Jelaskan kenapa kita membuat `checker.py`: menghilangkan bias manusia & *polling* agar imperatif mendapat pembanding terkuat. Batas utamanya adalah *default-full* 26 objek vs. *allowlist* 4 objek. | — |
| **S7** | Desain eksperimen, kesetaraan, & 3 dimensi | 0:50 | Satu *frozen manifest* (SHA-256 identik, 26 objek InvenioRDM), klaster RKE2 3 node, satu *read-only observer* terpisah, dan 3 dimensi evaluasi Bab III. | B4 |
| **S8** | Matriks 140 + 10 & penanda waktu | 0:50 | 120 drift terkelola ($n=15$ pasangan), 10 evolusi label, 10 *rollback* + 10 ablasi *webhook*. Jelaskan pemisahan $t_{\text{obs}}$ (cek kesetaraan) vs. $t_s, t_a$ (reaksi internal) vs. $t_{r,\text{watch}}, t_r$ (pemulihan) dan *right-censored*. | B4, B6 |
| **S9** | **Hasil 1:** Evolusi manifest | 1:00 | Ubah label non-selektor `app.kubernetes.io/part-of`: GitOps pulih **5/5 penuh** pada sesi ulang `apples-edge-20261228` (2,76 dtk; *watch* 1,93 dtk; konsisten dengan 4/4 valid sesi utama) tanpa edit kode, imperatif **0/5** (*right-censored* >300 dtk). Jelaskan kenapa `kubectl diff` mentah tetap memaksa membangun ulang `ignoreDifferences`. | — |
| **S10** | **Hasil 2:** Waktu respons 4 drift terkelola | 1:00 | Visibilitas setara ($t_{\text{obs}}$ 0,08–0,13 dtk, selisih berpasangan median $\le 14$ ms, Holm $p \ge 0{,}128$). Pada pemulihan, **mitos kecepatan berbalik**: imperatif-*watch* lebih cepat **1,3–2,0 detik** pada 3 mutasi *in-place*. | B1 |
| **S11** | **Hasil 2 (lanjutan):** Statistik & mekanisme | 0:50 | 15/15 pasangan konsisten (Holm $p=0{,}0005$, Cliff's $\delta = -1{,}00$; presisi *watch* 0,55–0,58 vs. 1,84–2,43 dtk) karena `CompareAppState` diff 26 objek. Hapus Deployment setara ($p=0{,}6753$) karena objek `DELETE` langsung dibuat ulang tanpa normalisasi *patch*. | B1, B2 |
| **S12** | **Hasil 3:** *Rollback* & ablasi *sync-wave* | 1:00 | Cabang kembar 26 objek dengan HTTP 200 `/api/webhook` (0,09–0,12 dtk): menghapus `sync-wave` memangkas median dari **24,35 dtk → 9,29 dtk (-15,06 dtk / -61,8%, Mann–Whitney $p=0{,}0079$)** vs. 1,32 dtk imperatif. | B3 |
| **S13** | Makna ablasi *sync-wave* | 0:50 | Tekankan: ini diagnostik kausal, bukan anjuran mematikan *sync-wave* di produksi. ~15,1 dtk adalah biaya verifikasi urutan dependensi (`-1` Namespace → `4` HPA/Ingress); ~7,3 dtk sisanya adalah pengambilan revisi Git + render 26 objek di `repo-server`. | B3 |
| **S14** | Pembahasan: peta kompromi & beban latar | 0:50 | Ringkas keputusan adopsi: jangan adopsi GitOps demi kecepatan mentah; adopsi untuk evolusi manifest + urutan dependensi aman. Beban latar eksploratif ArgoCD moderat (median ~0,25 core CPU, median 675–688 MiB RAM; rentang sisi GitOps 575–859 MiB). | B5 |
| **S15** | Batasan studi & validitas | 0:40 | Transparan: 1 klaster/1 *stack*/1 operator, beban latar eksploratif, *digest* ditahan tetap + 2/140 timeout API, audit/TCO organisasi di luar lingkup. | B5 |
| **S16** | Kesimpulan & saran | 0:50 | Tiga temuan kunci sesuai 3 dimensi + 4 arah pekerjaan lanjutan (replikasi $\ge 3$ klaster, Flux CD/ConfigSync, *rollback digest* berbeda & *stateful* DB/PVC, Kyverno/OPA). | B7, B8 |

---

## 2. Cross-Check Kode Sumber (`experiments/` & ArgoCD `v2.12.0`)

### A. Kode ArgoCD `v2.12.0` (Clone Lokal: `local-refs/argo-cd/`, Tag `v2.12.0`, Commit `ec30a48`)

| Klaim di Skripsi (Bab II & IV) | File & Baris Tepat | Fungsi / Mekanisme |
|---|---|---|
| Jalur *watch* sisi klaster tanpa menunggu timer periodik | `local-refs/argo-cd/controller/appcontroller.go:391` | `handleObjectUpdated(managedByApp, ref)`: memetakan objek yang berubah ke `Application` pemilik, menolak self-reference, mengecek shard/namespace |
| Penjadwalan penyegaran ke *workqueue* berbatas laju | `local-refs/argo-cd/controller/appcontroller.go:856` | `requestAppRefresh(...)`: memasukkan kunci aplikasi ke `appRefreshQueue` |
| Pemrosesan antrean penyegaran | `local-refs/argo-cd/controller/appcontroller.go:1469` | `processAppRefreshQueueItem()`: menjalankan perbandingan status dan `autoSync` |
| Eksekusi *self-heal* & pengecekan operasi aktif (`app.Operation != nil`) | `local-refs/argo-cd/controller/appcontroller.go:1831` | `autoSync(...)`: memicu sinkronisasi otomatis bila `OutOfSync` dan `selfHeal` aktif |
| Perbandingan struktural penuh 26 objek (*default-full*) via gRPC `repo-server` | `local-refs/argo-cd/controller/state.go:394` | `CompareAppState(...)`: memanggil `GetRepoObjs(...)` dan membandingkan seluruh manifest ternormalisasi terhadap `LiveStateCache` |
| Penerimaan HTTP `POST /api/webhook` & penyegaran seketika | `local-refs/argo-cd/util/webhook/webhook.go:242` | `ArgoCDWebhookHandler.HandleEvent(payload)`: mencocokkan repo/cabang/path berubah lalu memanggil `argo.RefreshApp(..., RefreshTypeNormal)` |

### B. Kode Perangkat Eksperimen (`experiments/`)

| Klaim di Skripsi (Bab III & IV) | File & Fungsi / Baris | Peran |
|---|---|---|
| Entrypoint CLI tunggal (`matrix`, `webhook`, `analyze`, `analyze-paired`) | `experiments/cli.py:14-67` | Dispatch seluruh subcommand eksperimen dan analisis |
| Kontrak *allowlist* 4 sumber daya (penyebab imperatif 0/5 pada label `part-of`) | `experiments/live/declaration.py:156-193` | `selected_fields()`: hanya mendaftarkan image & CPU/memori untuk Deployment (tidak menyertakan `app.kubernetes.io/part-of`) |
| Pemuatan *frozen manifest* dengan verifikasi SHA-256 tunggal | `experiments/live/apples/frozen.py:57-110` | `load()`: memverifikasi hash SHA-256 dan membangun tepat 4 objek kontrak |
| Pemeriksa imperatif-*watch* (`t_s`, `t_a`, `kubectl apply` 1 objek) | `experiments/live/apples/checker.py:190-230` | `Checker._evaluate()`: menerima kejadian *watch* dan langsung menerapkan manifest objek terdampak |
| Pengamat *read-only* terpisah ($t_{\text{obs}}$, $t_{r,\text{watch}}$, $t_r$) | `experiments/live/apples/observer.py:181, 487` | `Observer` (mulai baris 181) tanpa kredensial tulis; mendukung `--include-label` (baris 487) hanya untuk skenario I |
| Stabilisasi *baseline* & penangguhan/pemulihan *arm* ArgoCD | `experiments/live/baseline.py` | `stabilize_baseline()`, `ArmController.activate()` / `restore()` |
| Injeksi skenario drift & evolusi label (`_plan_b`..`_plan_e`, `inject`, `inject_i`, `reset_i`, `repair`) | `experiments/live/scenarios.py` | Skenario B–E & I (sedangkan *rollback* H dikelola bersama `runner.py` & `preflight.py`) |
| Verifikasi *baseline*, label cakupan, *postcondition*, & klasifikasi status | `experiments/live/apples/preflight.py` | `verify_coverage_label()`, `classify_status()`, `h_reference()`, `verify_baseline()`, `verify_postcondition()` |
| Orkestrasi satu sel eksperimen & penyimpanan bukti JSONL | `experiments/live/apples/runner.py` | `run_cell()`, `_prepare_cell()`, `_execute_injection()`, `_await_endpoints()`, `_finalize_cell()` |
| Pengacakan pasangan ber-*seed* & matriks 140 sel | `experiments/live/apples/matrix.py` | Penjadwalan pasangan acak per skenario-pengulangan |
| Ablasi kausal *webhook* (`sync-wave` ON vs. OFF) | `experiments/live/apples/run_webhook_rollback.py` | Mengirim HTTP `POST /api/webhook` dan mencatat waktu *git push*, *webhook*, pasca-*webhook* |
| Uji Wilcoxon eksak, koreksi Holm, Cliff's $\delta$ + *bootstrap* 2.000 | `experiments/analysis/stats.py` & `experiments/analysis/analyze_apples_paired.py` | Menghasilkan `experiments/analysis-apples-20261218/apples_live_paired.json` |
| Bukti hasil terverifikasi checksum SHA-256 & baris mentah | `experiments/analysis-apples-20261218/` & `experiments/analysis-apples-20261228/` (`PROVENANCE.json`, `SHA256SUMS`, `apples_live_paired.json`, `apples_edge_summary.json`, `webhook_*`) | Sumber angka tabel & grafik Bab IV |

---

## 3. Cross-Check Kutipan Referensi terhadap PDF Lokal (`local-refs/papers/`)

Setiap sitasi non-kanonis di skripsi memiliki salinan PDF legal *open-access* di `local-refs/papers/`. Tabel berikut memetakan klaim di skripsi langsung ke **kalimat asli dan nomor halaman PDF**:

| BibTeX Key | Dipakai di | File Lokal & Halaman | Kutipan / Bukti Verbatim di PDF |
|---|---|---|---|
| `zhang2026configuration` | Bab I, II, Slide 2 | `local-refs/papers/zhang2026configuration.pdf` (hlm. 1–2) | *"We study 719 defects that we extract from 2,260 Kubernetes configuration scripts..."* (hlm. 1); *"we find that 533 of the 719 defects to cause crashes, incorrect operations, or outages."* (hlm. 2) |
| `rahman2023security` | Bab I, II, Slide 2 | `local-refs/papers/rahman2023security.pdf` (hlm. 1) | *"In all, we identify 11 categories of security misconfigurations, such as absent resource limit, absent securityContext, and activation of hostIPC."* |
| `sun2022sieve` | Bab I, II, Slide 4 | `local-refs/papers/sun2022sieve.pdf` (hlm. 2) | *"Modern cluster managers like Borg, Omega and Kubernetes rely on the state-reconciliation principle to be highly resilient and extensible. In these systems, all cluster-management logic is embedded in a loosely coupled collection of microservices called controllers."* |
| `gu2023acto` | Bab I, II, Slide 4 | `local-refs/papers/gu2023acto.pdf` (hlm. 1) | *"...systematically realizes state-transition sequences to exercise supported operations in different scenarios."* |
| `hummer2013testing` | Bab I, II, Slide 4 | `local-refs/papers/hummer2013testing.pdf` (hlm. 1) | *"Testing Idempotence for Infrastructure as Code"*: fondasi idempotensi dan deteksi ketidakkonsistenan IaC. |
| `rahman2019systematic` | Bab II, Slide 4 | `local-refs/papers/rahman2019systematic.pdf` (hlm. 1) | *"A Systematic Mapping Study of Infrastructure as Code Research"*: pemetaan literatur IaC dan celah riset drift/pengujian. |
| `ghosh2025performance` | Bab I, II, Slide 4 | `local-refs/papers/ghosh2025performance.pdf` (hlm. 1, 3, 6) | *"...assessing the latency and resource overheads of three widely used GitOps operators: Argo CD, Flux CD, and ConfigSync."* (hlm. 1); *"In Phase 3 of the experiment loop, our Results Collector fetches... status messages and metrics"* (hlm. 3). |
| `damore2021gitops` | Bab I, II, Slide 4 | `local-refs/papers/damore2021gitops.pdf` (hlm. 3, 34–42) | *"Part of the thesis work concerns the development of a 'pull-based' GitOps pipeline, using ArgoCD as a continuous deployment operator..."* (hlm. 3); membandingkan *push-based* vs. *pull-based* pipeline (Bab 3.3.4–3.3.5, Bab 4). |
| `carreira2025ultimate` | Bab I, II, Slide 4 | `local-refs/papers/carreira2025ultimate.pdf` (hlm. 1–2) | *"We analyze 59,157 posts from Stack Overflow, Reddit, and the Ansible Forum to identify common pain points, complemented by 20 semi-structured interviews..."* (hlm. 1); *"difficulties with variable scoping and debugging"* (hlm. 2). |
| `kaggantinataraja2025security` | Bab I, II, Slide 3 | `local-refs/papers/kaggantinataraja2025security.pdf` (hlm. 3, 6, 28) | *"Kubescape measured 87% compliance for the declarative deployment (13/15 controls) versus an estimated <50% for the imperative path..."* (hlm. 3); *"The YAML syntax and Kubernetes resource schemas require a learning curve..."* (hlm. 6); imperative *"may be preferable in rapid prototyping or small-scale setups"* (hlm. 28 PDF / 27 cetak). |
| `matubber2025managing` | Bab I, II, Slide 3, 4 | `local-refs/papers/matubber2025managing.pdf` (hlm. i, 86) | *"validated against a legacy semi-automated system... showing a 50% improvement... for both reconciliation time and deployment latency"* (hlm. i); *"measure the operational overhead involved in transitioning from imperative scripting to declarative continuous reconciliation"* (hlm. 86). |
| `pohjola2025mitigating` | Bab II | `local-refs/papers/pohjola2025mitigating.pdf` (hlm. 3) | *"The mismatch between the actual environment state and the environment IaC definition leads to limited visibility in the environment, increased complexity and uncertainness."* |
| `aghili2024workload` | Bab II | `local-refs/papers/aghili2024workload.pdf` (hlm. 1) | *"Understanding Web Application Workloads and Their Applications: Systematic Literature Review and Characterization."* |
| `burns2016borg` & `verma2015borg` | Bab II | `local-refs/papers/burns2016borg.pdf` & `verma2015borg.pdf` | Fondasi arsitektur *control plane* Borg, Omega, dan Kubernetes. |
| `runeson2009case` & `kitchenham2024small` | Bab II, III | `local-refs/papers/runeson2009case.pdf` & `kitchenham2024small.pdf` (hlm. 1) | Pedoman studi kasus SE (`runeson2009case`) dan analisis sampel kecil non-normal (`kitchenham2024small`: *"small sample sizes... non-normal characteristics"*). |
| `chacon2014git` | Bab II | `local-refs/papers/chacon2014git.pdf` | *Pro Git* (edisi ke-2, CC-BY-NC-SA): kontrol versi Git. |
| `opengitops2021`, `argocd2025sync`, `cncf2025gitops` | Bab II, III | `local-refs/web/*.html` & `local-refs/argo-cd/docs/` | Arsip HTML lokal dokumen OpenGitOps v1.0.0, Argo CD Auto-Sync, dan artikel konteks CNCF. |
| `wilcoxon1945individual`, `holm1979simple`, `cliff1993dominance` | Bab II, III, IV | Sitasi kanonis metode statistik | Makalah asli penamaan uji Wilcoxon signed-rank, koreksi Holm, dan Cliff's $\delta$. |

---

## 4. Perintah Verifikasi Cepat Saat Sidang

```bash
# 1. Verifikasi integritas data hasil eksperimen (SHA-256)
(cd experiments/analysis-apples-20261218 && shasum -a 256 -c SHA256SUMS)
(cd experiments/analysis-apples-20261228 && shasum -a 256 -c SHA256SUMS)

# 2. Jalankan 88 unit test (0 ResourceWarning) + 100% branch coverage + ruff + mypy
python3 -W error::ResourceWarning -m unittest discover -s experiments/tests -v
make check-experiments

# 3. Bangun ulang PDF skripsi dan deck (0 warning, 0 overfull)
export PATH="/Library/TeX/texbin:$PATH"
make skripsi
make presentation-skripsi
```
