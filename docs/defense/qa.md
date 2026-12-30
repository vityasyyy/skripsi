# Defense Q&A Playbook (`apples-live-20261218` + Sync-Wave Ablation)

> **Source of truth:** `experiments/analysis-apples-20261218/` dan `experiments/analysis-apples-20261228/` (`PROVENANCE.json`, `SHA256SUMS`, `apples_live_paired.json`, `apples_live_costs.json`, `apples_edge_summary.json`, `webhook_waves_results.json`, `webhook_nowave_results.json`).

## One-Sentence Takeaway (If Asked to Summarize in One Line)

> "Begitu pemicu *watch* disetarakan ($n=15$ pasangan), imperatif-*watch* justru pulih 1,3–2,0 detik lebih cepat pada perubahan langsung (*in-place*; Holm $p=0{,}0005$); nilai utama GitOps bukan kecepatan mentah, melainkan cakupan deklaratif penuh saat manifest berkembang (5/5 penuh vs. 0/5) dan orkestrasi dependensi *sync-wave* yang secara kausal menambah +15,1 detik (-61,8% saat dihapus) pada *rollback*."

---

## High-Probability Hostile Examiner Questions & Exact Answers

### Q1. "Bukankah $t_d$ Anda dulu mengukur latensi observer, bukan latensi controller? Lalu bagaimana reaksi internal controller-nya?"
- **Jawaban:** "Betul, Pak/Bu. Karena itu kami memisahkan secara tegas antara $t_{\text{obs}} - t_0$ (visibilitas eksternal pada API server dari satu *read-only observer*, tidak berbeda signifikan setelah koreksi Holm di kisaran 0,08–0,13 detik, selisih berpasangan median $\le 14$ ms, semua Holm $p \ge 0{,}128$) dan reaksi internal pengendali ($t_s, t_a$). Pada sisi imperatif, `checker.py` menangkap kejadian *watch* ($t_s$) di 0,077–0,128 detik dan langsung mengirim `kubectl apply` pertama ($t_a$) di 0,203–0,273 detik. Pada sisi ArgoCD, `operationState.startedAt` (resolusi 1 detik UTC) terpicu segera pada detik yang sama."

### Q2. "Bukankah konfirmasi pemulihan Anda dibatasi interval sampel 1 detik? Bagaimana Anda yakin selisih 1,3–2,0 detik bukan artefak kuantisasi 1 detik?"
- **Jawaban:** "Kami juga mencatat waktu pemulihan langsung dari aliran *watch* subdetik ($t_{r,\text{watch}}$). Hasilnya konsisten persis: pada tiga mutasi *in-place*, imperatif-*watch* pulih subdetik di **0,55–0,58 detik**, sedangkan ArgoCD di **1,84–2,43 detik** (Holm $p = 0{,}000244$, nilai mentah $p = 0{,}000061$, $\delta = -1{,}00$). Pada penghapusan Deployment, keduanya tidak berbeda signifikan (0,53 vs. 0,62 detik, $p = 0{,}121$)."

### Q3. "Kenapa skenario label non-selektor 0/5 untuk imperatif? Bukankah itu karena Anda memang tidak memasukkannya ke allowlist, dan kenapa tidak pakai `kubectl diff -f` 30 baris saja?"
- **Jawaban:** "Betul, Pak/Bu. Skenario I memang dirancang sebagai **uji batas perawatan (*maintenance boundary*)**, bukan untuk mengklaim skrip imperatif mustahil mengawasi label. Tujuannya menunjukkan konsekuensi model *allowlist*: setiap atribut baru menuntut edit dan rilis ulang kode kontrak. Jika diganti `kubectl diff -f` mentah, skrip akan terus memicu koreksi palsu pada field yang dikelola klaster seperti replika HPA, nilai baku sisi server, dan anotasi `SealedSecret`, sehingga tim tetap harus membangun logika normalisasi dan `ignoreDifferences` sendiri, yang artinya membangun ulang mesin rekonsiliasi GitOps. Kami juga sengaja tidak memakai perbandingan LOC karena LOC sangat bergantung gaya implementasi."

### Q4. "Pada rollback, Anda menahan digest image tetap sama (`bad_image_equals_good = true`). Bukankah di produksi ada pull image dan restart pod yang jauh lebih lama?"
- **Jawaban:** "Kami sempat menguji dua *digest* berbeda yang sudah tersimpan lokal di kedua node pekerja (`sha256:0f685be3...` vs. `52645b7b...`). Hasil uji pendahuluan menunjukkan dua hal: (1) *rolling update* WSGI Python `invenio-web` saja memakan ~130 detik, dan (2) ketidakcocokan *readiness probe* pada `invenio-worker` versi lama membuat operasi sinkronisasi ArgoCD tertahan `Running` sehingga memblokir `autoSync` (`app.Operation != nil`). Karena fokus kami adalah latensi mekanisme rekonsiliasi *control plane*, menahan digest tetap adalah kontrol eksperimental yang disengaja untuk mengisolasi latensi *control plane* dari waktu *boot* aplikasi."

### Q5. "Bagaimana Anda membuktikan secara kausal bahwa 24 detik rollback GitOps disebabkan Sync Waves, bukan polling 30 detik atau hal lain?"
- **Jawaban:** "Kami menjalankan ablasi kausal dengan cabang kembar 26 objek yang identik kecuali penghapusan anotasi `argocd.argoproj.io/sync-wave`, keduanya dipicu langsung via `POST /api/webhook` (HTTP 200 dalam ~0,09 detik):
  - **Sync Waves ON (`-1..4`):** median **24,35 detik** (*watch* 23,96 detik; pasca-webhook 22,16 detik).
  - **Sync Waves OFF:** median **9,29 detik** (*watch* 8,20 detik; pasca-webhook 7,31 detik).
  Menghapus *sync-wave* langsung memangkas **15,06 detik (-61,8%)** (atau menambah +162% saat diaktifkan), dengan uji Mann–Whitney U dua sisi eksak **$p = 0{,}0079$** dan Cliff's $\delta = 1{,}00$ (tidak tumpang tindih: 20,12–25,88 dtk vs. 8,60–14,08 dtk). Ini juga selaras langsung dengan kode ArgoCD v2.12.0 di `controller/sync.go:517–529` (`delayBetweenSyncWaves`): sebelum mencapai `Deployment/invenio-web` di tahap `3`, ArgoCD melewati empat transisi antar-tahap (`-1..3`) yang menyisipkan `time.Sleep(2s)` bawaan (`ARGOCD_SYNC_WAVE_DELAY`) = **8 detik jeda tunggu** (5 transisi = 10 detik untuk sinkronisasi penuh `-1..4`) ditambah ~7 detik total rekonsiliasi dan verifikasi kesehatan empat tahap pendahulu. Sisa ~7,3 detik pasca-webhook berasal dari pengambilan revisi Git, render 26 objek di `repo-server`, diff penuh, dan apply, dibandingkan 1,32 detik pada `kubectl apply` langsung satu Deployment."

### Q6. "Kenapa utilisasi sumber daya ArgoCD tidak dijadikan klaim utama, apakah permintaan API imperatif benar-benar nol, dan apakah ArgoCD yang tetap menyala di latar mengganggu percobaan imperatif?"
- **Jawaban:** "Ada dua alasan metodologis: (1) *control plane* ArgoCD tetap menyala di latar saat `auto-sync` ditangguhkan pada percobaan imperatif sehingga tidak ada baseline tanpa ArgoCD, dan (2) satuan Prometheus (rate CPU core, *scrape* 30 detik) berbeda dari snapshot `ps` (detik CPU kumulatif per sel). Karena itu kami menaruhnya sebagai **catatan eksploratif**: ArgoCD menempati median ~0,25 core CPU (rentang sisi GitOps 0,18–0,42 core) dan median 675–688 MiB RAM (rentang sisi GitOps 575–859 MiB) pada klaster tiga node. Untuk `argocd_app_k8s_request_total` pada sisi imperatif, tercatat 0 kenaikan di 70 sel (resolusi 30 detik), tetapi metrik ini milik ArgoCD, bukan `checker.py`, dan nol kenaikan bukan bukti tidak ada permintaan. Terkait potensi gangguan latar: bila beban ArgoCD di latar memperlambat percobaan imperatif, arah biasnya justru **konservatif**, artinya keunggulan kecepatan imperatif (1,3–2,0 detik lebih cepat) akan tetap sama atau sedikit lebih besar lagi pada klaster tanpa ArgoCD."

### Q7. "Mengapa 2 dari 140 percobaan utama gagal (133 teramati, 5 right-censored, 2 gagal)?"
- **Jawaban:** "Kedua sel yang dikeluarkan pada sesi utama `apples-live-20261218` adalah kegagalan koneksi API akibat timeout jaringan sementara ke API server (`context deadline exceeded` pada pembacaan `metrics-server` di sel 0 skenario I dan `kubectl get Job` di sel 14 skenario H). Keduanya dipisahkan transparan sesuai protokol dan tidak memengaruhi kelompok uji utama B–E yang lengkap 120/120 ($n=15$ pasangan utuh per skenario). Untuk memastikan bukti cakupan penuh pada skenario I tanpa timeout, kami juga menjalankan sesi ulang berpasangan `apples-edge-20261228` memakai *frozen manifest* SHA-256 yang sama dan memperoleh 5/5 GitOps pulih penuh (2,76 dtk; *watch* 1,93 dtk) vs. 0/5 imperatif."

### Q8. "Kenapa Job `invenio-setup` PostSync dikecualikan?"
- **Jawaban:** "Job `invenio-setup` adalah migrasi inisialisasi basis data awal. Menyertakannya pada setiap siklus sinkronisasi akan memblokir *self-heal* dan *rollback* berulang pada klaster yang sudah terinisialisasi."

### Q9. "Apa kebaruan (novelty) penelitian ini dibanding D'Amore (2021), Carreira et al. (2026), dan Ghosh et al. (2025)?"
- **Jawaban:** "Tiga hal: (1) **menghilangkan bias polling**, membuktikan bahwa keunggulan kecepatan GitOps pada studi lama berbalik saat kedua pihak memakai *watch* ($n=15$ pasangan, Holm $p=0{,}0005$); (2) **ablasi kausal *sync-wave* + bedah kode ArgoCD v2.12.0**, memisahkan kontribusi *sync-wave* (+15,1 detik, $p=0{,}0079$, selaras dengan `delayBetweenSyncWaves` 4 × 2 detik sebelum tahap `3` / 5 × 2 detik penuh di `controller/sync.go:517–529`) dari *webhook* dan `CompareAppState`; serta (3) **memetakan batas perawatan deklaratif** saat manifest multi-service berkembang, berbeda dari Ghosh et al. (2025) yang hanya membandingkan sesama operator GitOps."

### Q10. "Mengapa ArgoCD pulih jauh lebih cepat pada penghapusan Deployment (0,62 dtk *watch*) dibanding tiga mutasi *in-place* (1,84–2,43 dtk *watch*)?"
- **Jawaban:** "Pada penghapusan Deployment, kejadian `DELETE` langsung menandai objek itu sebagai *missing* di `LiveStateCache`, sehingga jalur rekonsiliasi segera membuat ulang objek penuh dari manifest acuan tanpa melewati seluruh siklus normalisasi *in-place patch* terhadap objek aktif yang masih berjalan, dan begitu objek tercipta kembali, seluruh field-nya langsung cocok dengan manifest target."

### Q11. "Bukankah cakupan *default-full* ArgoCD juga punya sisi negatif, misalnya menimpa perubahan darurat atau bentrok dengan operator lain?"
- **Jawaban:** "Betul sekali, Pak/Bu. Model *default-full* memang pedang bermata dua: perubahan darurat (*hotfix* manual via `kubectl`) akan langsung ditimpa kembali oleh `selfHeal`, dan *field* yang dikelola pengendali lain (seperti `/spec/replicas` oleh HPA atau anotasi `SealedSecret`) wajib dideklarasikan eksplisit di `ignoreDifferences`. Bedanya, pada GitOps tim cukup mengecualikan sebagian kecil *field* dinamis (*denylist*), sedangkan pada skrip imperatif tim harus mendaftarkan setiap *field* baru yang ingin dilindungi (*allowlist*)."

---

## 5-Minute Live Code & Data Walkthrough (Active Files on `main`)

1. **CLI entrypoint:** `experiments/cli.py` (`matrix`, `webhook`, `analyze-paired`).
2. **Perangkat *watch-only*:**
   - `experiments/live/apples/runner.py` (orchestration, arming, audit)
   - `experiments/live/apples/preflight.py` (baseline, coverage label, postcondition, status classification)
   - `experiments/live/apples/checker.py` (imperative watch loop, `CONTROL_POLL_SECONDS = 0.02`)
   - `experiments/live/apples/observer.py` (neutral read-only observer: $t_{\text{obs}}$, $t_{r,\text{watch}}$, $t_r$)
   - `experiments/live/apples/run_webhook_rollback.py` (Sync-Wave ON/OFF webhook ablation)
3. **Statistical analysis:** `experiments/analysis/analyze_apples_paired.py` + `experiments/analysis/stats.py` (exact Wilcoxon sign-flip, Holm correction, paired bootstrap Cliff's $\delta$).
4. **Committed provenance & checksums:** `experiments/analysis-apples-20261218/` and `experiments/analysis-apples-20261228/`.
5. **Unit tests:** `python3 -W error::ResourceWarning -m unittest discover -s experiments/tests` (88/88 passing).
