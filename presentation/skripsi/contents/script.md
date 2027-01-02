# Naskah Presentasi Sidang Skripsi (Slide 1–32)

> Diselaraskan 1:1 dengan [slides.tex](slides.tex) (32 slide, tanpa lampiran cadangan), naskah Bab I–V, artefak `experiments/analysis-apples-20261218/` & `20261228/`, kode ArgoCD v2.12.0 (`ec30a48`), dan 29 referensi lokal di `local-refs/`.
>
> **Target durasi:** 15–18 menit (rata-rata ~30–40 detik per slide isi; slide pembatas bab ~5 detik). Register lisan memakai **"kita"**, kalimat langsung, dan catatan **[Jika ditanya]** sebagai pegangan jawab cepat di bawah slide kritis.

---

## Slide 1: Judul
Selamat pagi/siang Bapak Pembimbing, Dr.techn. Guntur Budi Herwanto, serta Bapak/Ibu Tim Penguji. Nama saya Muhammad Argya Vityasy. Hari ini kita membahas hasil skripsi saya berjudul *"Perbandingan Terkontrol Prosedur Imperatif dan GitOps dalam Menghadapi Penyimpangan Konfigurasi pada Klaster Kubernetes"*.

## Slide 2: Peta alur penelitian
Presentasi ini berjalan lurus dari Bab I hingga Bab V tanpa lampiran cadangan terpisah, supaya seluruh angka, kode, dan bukti langsung muncul pada konteksnya. Kita mulai dari akar masalah *configuration drift*, masuk ke mekanisme kode ArgoCD v2.12.0, lalu rancangan eksperimen *watch-only* yang adil, hasil dari **140 percobaan utama, 20 sel sesi ulang (dengan fokus 10 sel evolusi manifest), dan 10 ablasi *webhook*** pada 26 objek InvenioRDM nyata, sampai kesimpulan dan daftar 29 referensi lokal terverifikasi.

---

## Slide 3: Pembatas Bab I: Pendahuluan
Kita masuk ke Bab I: mengapa masalah penyimpangan konfigurasi ini penting dan apa celah yang kita uji.

## Slide 4: Drift adalah pergeseran kondisi aktual dari deklarasi acuan
Keandalan klaster Kubernetes bertumpu pada satu prinsip sederhana: kondisi aktual yang berjalan di klaster harus terus cocok dengan deklarasi acuan di Git. Di produksi, dua tekanan terjadi bersamaan. Pertama, perubahan langsung lewat `kubectl edit`, `patch`, atau `delete` menggeser kondisi *runtime*. Kedua, manifest aplikasi terus bertambah seiring fitur baru. Perhatikan bedanya dengan cacat statis: file YAML yang keliru isinya tetapi identik dengan yang berjalan di klaster *bukan* drift. Drift murni berarti kondisi *runtime* bergeser dari acuan.

## Slide 5: 74,1% dari 719 cacat konfigurasi K8s memicu dampak berat
Seberapa mahal kesalahan konfigurasi di Kubernetes? Studi Zhang et al. (2026) di IEEE TSE menganalisis **2.260 skrip** (disaring dari 44.401 skrip yang dikumpulkan di 185 repositori OSS) dan menemukan **719 cacat** di 15 kategori. Teratas adalah *entity referencing* (125), *unsatisfied dependency* (105), keamanan (92), dan *data fields* (87). Lebih penting lagi, **533 cacat (74,1%)** langsung memicu *crash* (161), salah operasi (194), atau *outage* (178). Sebanyak **52 cacat (7,2%)** bahkan membuat klaster tetap hidup dalam keadaan salah tanpa error yang terlihat.

**[Jika ditanya]:** Delapan alat statis yang diuji Zhang et al. hanya menjangkau 8 dari 15 kategori dengan rata-rata *precision* dan *recall* $\le 0{,}28$. Ini menjelaskan mengapa pemeriksaan statis saja tidak cukup.

## Slide 6: Miskonfigurasi keamanan dan bug pengendali sama-sama nyata
Masalah tidak berhenti di salah ketik. Pada dataset RQ2 SLI-KUBE (Tabel 12, **1.051 kasus** pada 2.039 manifest dari 92 repositori), Rahman et al. (2023) mencatat *insecure HTTP* mendominasi **58,2%** (612 kasus), diikuti *hard-coded secret* **20,8%** (219), ketiadaan `securityContext` **7,9%** (83), dan ketiadaan batas sumber daya **7,6%** (80). Di sisi kanan, loop pengendali Kubernetes sendiri tidak kebal bug: **Sieve** (OSDI '22) menemukan **46 bug baru** pada 10 pengendali OSS (pola *stale-state* 19, *intermediate* 11, *indirect* 9, *unobserved* 7), dan **Acto** (SOSP '23) menemukan **56 bug baru** pada 11 operator OSS (32 *undesired state*, 14 *error state*, 10 *recovery failure*).

**[Jika ditanya soal angka Rahman]:** Kita konsisten memakai Tabel 12 ($N=1.051$, SLI-KUBE) agar pembilang dan penyebutnya berasal dari dataset yang sama, bukan mencampur persentase Gambar 4 ($N=794$, dataset Brinto et al.).

## Slide 7: Menghapus bias pemicu untuk menguji kompromi arsitektur
Dalam praktik, tim operasional memilih dua kubu: prosedur imperatif berbasis skrip `kubectl` di luar klaster yang terasa ringan, atau agen GitOps kontinu di dalam klaster. Di kubu imperatif, aturan cek harus dirawat manual. Studi Ansible Carreira et al. (EASE 2026) menganalisis **24.132 diskusi** terbaru (dari 59.157 posting terkumpul) dan 20 wawancara: kategori *maintenance* muncul 750 kali, dan keluhan *configuration drift* disebut dalam 5 wawancara. Di kubu GitOps, keuntungan otomatisasi datang bersama beban *control plane*, memori, dan orkestrasi dependensi.

Karena itu **rumusan masalah** kita tajam: begitu pemicu berbasis kejadian disetarakan, bagaimana perbedaan cakupan evolusi manifest, waktu pemulihan, dan penyebab mekanis *rollback* multi-service antara imperatif-*watch* dan ArgoCD v2.12.0? Kita batasi studi pada satu klaster RKE2 tiga node, satu *stack* InvenioRDM (26 objek), dan ArgoCD saja, tanpa audit API atau perhitungan TCO organisasi.

---

## Slide 8: Pembatas Bab II: Tinjauan Pustaka
Sekarang kita lihat landasan arsitektur, bedah kode sumber ArgoCD v2.12.0, dan posisi kita dibanding studi terdahulu.

## Slide 9: Loop *observe–compare–act* dan empat prinsip OpenGitOps
Kubernetes mewarisi loop kendali *observe–compare–act* dari Borg dan Omega: pengamat membaca keadaan aktual, membandingkannya dengan keadaan yang diinginkan, lalu bertindak menutup selisih. OpenGitOps v1.0.0 meresmikan empat prinsip: **Declarative**, **Versioned & Immutable**, **Pulled Automatically**, dan **Continuously Reconciled**. Diagram ini memperlihatkan bedanya secara langsung: ArgoCD memproses diff penuh atas **26 objek**, sedangkan pemeriksa imperatif-*watch* hanya mengawasi daftar eksplisit **4 objek** lalu menembakkan `kubectl apply` satu objek.

## Slide 10: Jalur *watch* ArgoCD v2.12.0: cepat bereaksi, berat di *diff*
Ada kesalahpahaman umum bahwa ArgoCD menunggu timer `timeout.reconciliation` (default 180 detik, di klaster uji 30 detik) saat terjadi drift di klaster. Dari kode sumber `local-refs/argo-cd` tag `v2.12.0` (`ec30a48`), alurnya berbasis kejadian melalui lima tahap: `LiveStateCache` menangkap event *informer watch* dan memanggil `onObjectUpdated` (`cache.go:563–573`); `handleObjectUpdated` memetakannya ke `Application`; `appRefreshQueue` menggabungkan event beruntun; `CompareAppState` memanggil `GetRepoObjs` lewat gRPC ke `repo-server` dan menjalankan `argodiff.StateDiffs` penuh (`state.go:452, 678`); lalu `autoSync` menjadwalkan perbaikan saat status `OutOfSync` dan *self-heal* aktif. Konsekuensinya jelas: pemicunya cepat, tetapi setiap koreksi *in-place* membayar biaya render dan diff penuh 26 objek.

## Slide 11: Jalur Git: *webhook* instan, tetapi `sync-wave` menyisipkan jeda
Berbeda dengan sisi klaster, Git eksternal tidak menyediakan *watch stream* ke Kubernetes. Karena itu, perubahan seperti *rollback* mengandalkan *webhook* di `util/webhook/webhook.go:294–302`: begitu repositori, cabang, dan berkas cocok, `argo.RefreshApp` langsung dipanggil tanpa menunggu jadwal 30 detik.

Namun ada satu baris krusial di `controller/sync.go:517–529`. Fungsi `delayBetweenSyncWaves` secara bawaan menyisipkan `time.Sleep(2 * time.Second)` di **setiap transisi antar-wave** kecuali wave terakhir (bisa diubah lewat env `ARGOCD_SYNC_WAVE_DELAY`). Pada InvenioRDM dengan enam tahap (`-1` hingga `4`), sinkronisasi penuh melewati **5 transisi = 10 detik** jeda tunggu. Sampai `Deployment/invenio-web` di wave `3`, ArgoCD sudah melewati **4 transisi = 8 detik** `time.Sleep` murni, di luar waktu rekonsiliasi dan cek kesehatan tahap pendahulu.

## Slide 12: Celah riset: belum ada uji pemicu setara dan ablasi `sync-wave`
Tabel ini merangkum enam studi terdekat. D'Amore (2021) mencatat *re-sync* ArgoCD 3–6 detik tanpa pembanding imperatif. Ghosh et al. (2025) membandingkan sesama alat GitOps (ArgoCD $t_{\text{recon}}$ 0,5–0,8 detik di hlm. 5). Kagganti Nataraja (2025) menguji di Minikube satu node dengan angka kepatuhan Kubescape 87% dibanding **estimasi** di bawah 50% pada imperatif. Matubber (2025) melaporkan penurunan MTTA **50,3%** (73,4 ke 36,5 detik) dan waktu rekonsiliasi **59,1%** (52,1 ke 21,3 detik) di 5G, tetapi masih melawan *baseline* lama yang semi-otomatis. Pohjola (2025) membangun Driftless untuk Terraform/GCP.

**Celahnya jelas:** belum ada perbandingan imperatif vs. GitOps yang menyetarakan pemicu (*watch* + *webhook*), menguji evolusi manifest di luar *allowlist*, dan membuktikan secara kausal biaya `sync-wave` lewat ablasi cabang kembar.

**[Jika ditanya soal DORA]:** Halaman DORA yang diperbarui Januari 2026 kini mencatat 5 metrik (termasuk *deployment rework rate*), yang kita pakai semata untuk memisahkan metrik teknis klaster dari metrik organisasi seperti TCO dan *lead time* bisnis.

---

## Slide 13: Pembatas Bab III: Metode Penelitian
Kita masuk ke Bab III: bagaimana kita merancang eksperimen agar adil dan tidak mencampur kecepatan pemicu dengan perbedaan arsitektur.

## Slide 14: Menghapus bias *polling*: dari 4,2 dtk ke $\le$14 ms
Grafik ini menjelaskan evolusi desain penelitian kita. Pada sesi awal dengan pemeriksa *polling* **5 detik** (`20261029`, 207/211\* sel), selisih deteksi mencapai **4,2–4,3 detik**. Ketika interval diperketat ke **1 detik** (`20261127b`, 79/80 sel), selisih menyusut ke **0,29–0,31 detik** dan bahkan membalik hasil pemulihan ConfigMap. Artinya, keunggulan GitOps sebelumnya didominasi oleh jeda *polling*. Karena itu, eksperimen utama membuang *polling* sepenuhnya pada kedua metode dan memakai **pemicu *watch-only***. Hasilnya, selisih visibilitas pengamat turun menjadi **$\le$14 ms**. Data pendahuluan tidak kita gabung ke Bab IV.

## Slide 15: Satu *frozen manifest* dan tiga dimensi evaluasi terkontrol
Supaya kedua metode menilai target yang identik, keduanya membaca satu *frozen manifest* dengan verifikasi hash SHA-256 langsung di `declaration.py:100–108`. Jika hash meleset satu bit pun, *harness* langsung berhenti dengan `DeclarationError`. Di atas fondasi itu, kita memisahkan tiga dimensi evaluasi: (1) cakupan saat atribut baru di luar *allowlist* berubah, (2) waktu respons *watch-only* yang adil, dan (3) mekanisme *rollback* multi-service dengan ablasi *webhook* dan `sync-wave`.

## Slide 16: Batas cakupan: *default-full* 26 objek vs. *allowlist* 4 objek
Slide ini memvisualkan perbedaan arsitektur yang sebenarnya. ArgoCD membandingkan seluruh 26 objek secara bawaan (*default-full*) dan hanya mengecualikan *field* dinamis seperti `/spec/replicas` pada Deployment yang dikelola HPA. Sebaliknya, pemeriksa imperatif-*watch* mengunci **kontrak *allowlist* 4 objek** di `declaration.py:156–193` dan diperiksa ulang jumlahnya tepat empat di `frozen.py:77–78`: `Deployment` web (`image`, CPU/mem), `ConfigMap` (`/data/*`), `SealedSecret` (anotasi drift), dan `Service` web (`type`, selektor, port). Atribut seperti label non-selektor `app.kubernetes.io/part-of` sengaja tidak masuk kontrak, dan itulah uji beban pemeliharaan kita.

**[Jika ditanya: "Mengapa cakupan tidak dibuat *apples-to-apples* juga?"]:** Latensi pemicu adalah *confounder* (tidak relevan dengan keunggulan arsitektur), sehingga wajib disetarakan dengan *watch*. Model cakupan (*allowlist* vs. *default-full*) justru **variabel arsitektur inti** yang kita ukur. Itulah yang menjelaskan mengapa imperatif bisa lebih cepat 1,3–2,0 detik pada B–E tetapi gagal 0/5 pada skenario I.

## Slide 17: Arsitektur uji: InvenioRDM (26 objek) pada RKE2 tiga node
Seluruh pengujian berjalan pada satu klaster RKE2 v1.32.6 tiga node Ubuntu 24.04 dengan beban uji nyata **InvenioRDM** (26 objek, mengecualikan `Job` `invenio-setup` `PostSync`). ArgoCD berjalan di dalam namespace `argocd`, pemeriksa imperatif-*watch* berjalan di host luar klaster memakai salinan manifest *read-only*, dan **pengamat *read-only*** terpisah tanpa kredensial tulis mencatat visibilitas dan pemulihan kedua metode. Saat sel imperatif berjalan, `auto-sync` dan `self-heal` ArgoCD ditangguhkan sementara, diverifikasi nonaktif, lalu dipulihkan lagi selesai sel.

## Slide 18: Protokol sesi berpasangan dan enam skenario intervensi
Setiap sesi mengikuti enam langkah baku: kunci manifest SHA-256, cek *baseline*, acak urutan pasangan memakai *seed* tetap (`20261218` / `20261228`), injeksi skenario di $t_0$, amati dan pulihkan lewat *observer* serta log, lalu reset dan jeda 30 detik (10 detik untuk ablasi *webhook*).

Enam skenario dibagi jelas: **B, C, D, E** masing-masing 15 pasangan (120 sel) untuk menguji kecepatan drift terkelola; **I** (evolusi label `part-of`) untuk menguji beban pemeliharaan *allowlist* (10 sel utama + 10 sesi ulang); dan **H** (*rollback* $R_2\rightarrow R_1$ dengan *digest image* tetap) pada cabang kembar `sync-wave` ON vs. OFF.

## Slide 19: Jam monotonik, konfirmasi dua sampel, dan uji nonparametrik
Satu jam monotonik pada *read-only observer* memisahkan $t_{\text{obs}}$ (visibilitas drift), $t_s/t_a$ (sinyal dan tulis API pertama pengendali), $t_{r,\text{watch}}$ (pemulihan *watch* subdetik), dan $t_r$ (pemulihan terkonfirmasi). Lihat potongan `observer.py:89–95`: status baru dianggap terkonfirmasi jika dua sampel penuh berturut-turut cocok, sementara `reporting.py:159–161` menyimpan waktu sampel pertama yang cocok (`first_mono`).

Untuk statistik pada $n=15$ pasangan, kita memakai pendekatan nonparametrik karena sebaran waktu respons sistem tidak simetris: **Wilcoxon signed-rank** eksak, koreksi **Holm** atas 8 perbandingan utama ($\alpha=0{,}05$), **Cliff's $\delta$**, dan **95% CI *bootstrap* 2.000 resampling**. Pengamatan yang melewati horizon 300 detik dicatat *right-censored* dan tidak pernah diisi nol.

---

## Slide 20: Pembatas Bab IV: Hasil dan Analisis
Sekarang kita lihat bukti empiris dari seluruh sesi pengukuran.

## Slide 21: Seluruh percobaan terverifikasi: nol kegagalan deteksi pengamat
Sebelum membaca angka, kita cek integritas data. Pada **sesi utama `20261218` (140 percobaan)**, **133 sel teramati penuh** (95,0%), **5 sel *right-censored*** (seluruhnya imperatif pada skenario I), dan **2 kegagalan timeout API sementara** (`I-gitops-r01` di `metrics-server` dan `H-gitops-r03` di `kubectl get Job`). Pada **batch `20261228`**, kita menjalankan 20 sel total: **10 sel evolusi manifest I** lengkap tanpa gagal (5/5 vs. 0/5) plus 10 sel *rollback* H tambahan (1 gagal *baseline* `invenio-bootstrap`, tidak digabung ke tabel utama). Pada **ablasi *webhook***, 10/10 terkonfirmasi dengan HTTP 200. Nol drift yang gagal ditangkap pengamat.

## Slide 22: Evolusi manifest: GitOps 5/5 otomatis vs. imperatif 0/5
Plot titik ini menampilkan setiap percobaan individu untuk mutasi label non-selektor `app.kubernetes.io/part-of`. Pada sesi ulang penuh `20261228`, **ArgoCD memulihkan 5/5 percobaan otomatis** dengan median konfirmasi **2,76 detik** (rentang 2,37–4,96 detik; presisi *watch* 1,93 detik), konsisten dengan 4/4 valid di sesi utama (median 3,07 detik). Sebaliknya, **imperatif-*watch* gagal 0/5 di kedua sesi** dan seluruhnya melewati horizon 300 detik karena `metadata.labels` tidak ada di *allowlist*.

**[Jika ditanya: "Mengapa tidak pakai `kubectl diff` mentah saja?"]:** Karena `kubectl diff` mentah tidak menormalisasi *field* dinamis seperti replika HPA, nilai baku API server, atau anotasi `SealedSecret`. Skrip naif akan memicu koreksi palsu terus-menerus; pada akhirnya tim membangun ulang pengendali GitOps sendiri.

## Slide 23: Drift terkelola: imperatif-*watch* 1,3–2,0 dtk lebih cepat
Begitu ketidaksetaraan pemicu dihapus, anggapan bahwa GitOps selalu lebih cepat **berbalik**. Pada 120/120 percobaan drift terkelola ($n=15$ pasangan/skenario), visibilitas pengamat ($t_{\text{obs}}$) terbukti setara di **0,078–0,126 detik** (Holm $p \ge 0{,}1279$). Namun pada tiga perubahan *in-place* (**tag *image*, ConfigMap, dan batas memori**), **imperatif-*watch* pulih 1,3–2,0 detik lebih cepat** (batang abu-abu vs. biru), baik pada konfirmasi $t_r$ maupun presisi *watch* subdetik (titik).

## Slide 24: Tiga mutasi *in-place* signifikan; hapus Deployment setara
*Forest plot* dan tabel penuh ini menegaskan temuan sebelumnya. Seluruh tiga mutasi *in-place* memiliki Holm $p = 0{,}0005$ dan ukuran efek maksimum **Cliff's $\delta = -1{,}00$** (imperatif lebih cepat di 15 dari 15 pasangan). Pada skenario D (**hapus Deployment**), perbedaannya hanya $-0{,}09$ detik (Holm $p = 0{,}6753$, tidak signifikan).

**Penyebab mekanisnya selaras dengan kode ArgoCD:** pada B, C, dan E, pemeriksa imperatif langsung mengirim `kubectl apply` 1 objek ($t_a = 0{,}20\text{–}0{,}27$ detik), sedangkan ArgoCD melewati `appRefreshQueue` dan `CompareAppState` penuh 26 objek. Pada D, kejadian `DELETE` langsung menandai objek *missing* di `LiveStateCache`, sehingga ArgoCD langsung membuat ulang objek tanpa normalisasi *patch* berlapis.

## Slide 25: Hapus `sync-wave` pangkas *rollback* GitOps 15,06 dtk ($-$61,8%)
Pada skenario *rollback* $R_2\rightarrow R_1$ (*digest image* tetap untuk mengisolasi latensi *control plane*), `wave` ON (`-1..4`) membutuhkan median **24,35 detik** (konsisten dengan sesi utama 23,75 detik). Ketika kita hanya menghapus anotasi `argocd.argoproj.io/sync-wave` pada cabang kembar 26 objek yang identik, median langsung turun ke **9,29 detik**, pemangkasan **15,06 detik (−61,8%)**, uji Mann–Whitney eksak $p = 0{,}0079$, Cliff's $\delta = 1{,}00$.

## Slide 26: Dekomposisi kausal *rollback*: *webhook* instan, jeda dari `Sleep`
Grafik bertumpuk ini membedah tuntas ke mana perginya 24,35 detik itu, sekaligus menampilkan seluruh 10 percobaan *webhook* (r1–r5 ON dan OFF). Pertama, **bukan salah *polling* Git**: *webhook* HTTP 200 selesai dalam **0,09–0,12 detik**. Kedua, dari selisih 15,06 detik, **8,0 detik persis berasal dari 4 transisi $\times$ 2 detik `time.Sleep`** di `delayBetweenSyncWaves`, dan **$\sim$6,9 detik sisanya** berasal dari rekonsiliasi dan cek kesehatan tahap pendahulu. Ketiga, sisa **$\sim$7,3 detik** pada `wave` OFF adalah biaya ambil revisi Git + render dan diff 26 objek di `repo-server`, dibanding 1,32 detik `kubectl apply` satu objek. Ini adalah diagnostik kausal, bukan anjuran mematikan `sync-wave` di produksi.

## Slide 27: Beban latar eksploratif: ArgoCD $\sim$0,25 core CPU & 675–688 MiB
Sebagai konteks operasional, *control plane* ArgoCD menempati median **0,252 core CPU** (rentang 0,18–0,42) dan **688,1 MiB RAM** (rentang 575–859) pada sel GitOps ($n=69$), serta angka latar serupa pada sel imperatif ($n=70$) karena ArgoCD tetap menyala di klaster. Grafik ini jujur menampilkan **min–median–maks** saja karena JSON tidak menyimpan IQR. Pemeriksa imperatif di luar klaster mencatat median 0,050 detik CPU/sel dan 26,7 MiB RSS lewat `ps`. Karena satuan Prometheus 30 detik dan `ps` berbeda, perbandingan ini bersifat eksploratif. Metrik `argocd_app_k8s_request_total` naik 4.957 pada sisi GitOps dan 0 pada imperatif (perlu diingat metrik ini milik ArgoCD, bukan `checker.py`).

## Slide 28: Peta kompromi adopsi dan empat ancaman validitas
Tabel di atas merangkum keputusan adopsi per dimensi: **jangan adopsi GitOps semata demi kecepatan mentah**; pilih GitOps saat manifest rutin berkembang atau urutan dependensi wajib aman; terima beban latar ~0,25 core / 675–688 MiB yang moderat pada klaster tiga node. Di bawah, empat kategori ancaman validitas (Bab III §3.8) kita tampilkan eksplisit: *konstruk* (kontrak 4 objek, satuan telemetri), *internal* (satu *stack* bergantian, dimitigasi pengacakan pasangan), *eksternal* (satu klaster RKE2, ArgoCD saja, *image* ter-cache), dan *kesimpulan* ($n=15$, lantai Holm 0,0005, *censored* dipisah).

---

## Slide 29: Pembatas Bab V: Kesimpulan dan Saran
Kita tutup dengan kesimpulan terukur, arah riset lanjutan, jalur reproduksibilitas, dan referensi lokal.

## Slide 30: Kesimpulan per dimensi dan empat arah riset lanjutan
Empat angka utama menjawab rumusan masalah secara utuh: **(1)** cakupan evolusi manifest **5/5 otomatis** pada GitOps (median 2,76 detik, nol perubahan kode) vs. **0/5** pada *allowlist* imperatif; **(2)** pada pemicu *watch* setara, imperatif-*watch* justru **1,3–2,0 detik lebih cepat** pada B/C/E ($p=0{,}0005$) dan setara pada hapus Deployment ($p=0{,}6753$); **(3)** menghapus `sync-wave` memangkas *rollback* GitOps **15,06 detik (−61,8%)** karena `delayBetweenSyncWaves` (4$\times$2 detik sebelum wave 3) + cek tahap pendahulu; dan **(4)** beban latar ArgoCD moderat di ~0,25 core dan 675–688 MiB RAM.

Untuk pekerjaan lanjutan: replikasi di $\ge$3 klaster terisolasi (termasuk pembanding tanpa ArgoCD), uji Flux CD dan ConfigSync, skenario *rollback digest* berbeda serta drift *stateful* (DB/PVC), dan pengukuran TCO/jam perawatan skrip bersama audit API serta Kyverno/OPA.

## Slide 31: Jalur reproduksibilitas dan kode aktif lintas tiga repositori
Seluruh hasil di presentasi ini bisa ditelusuri balik lewat tiga repositori: skrip instrumen `skripsi` (88/88 unit test lulus, 100% *branch coverage* pada modul inti), kode sumber ArgoCD `v2.12.0` (`ec30a48`) di `local-refs/argo-cd`, berkas JSON beserta `SHA256SUMS` (`20261218` & `20261228`, 11/11 OK), serta dua cabang *frozen manifest* InvenioRDM (`with_waves` dan `no_waves`).

## Slide 32: Referensi utama (29/29 *open-access* terverifikasi lokal)
Seluruh 29 referensi yang dikutip pada naskah dan presentasi ini tersimpan utuh secara lokal di `local-refs/` (cermin 1:1 dengan `references.bib`), sehingga setiap angka, halaman, dan potongan kode dapat dibuka langsung apabila diminta pada sesi tanya jawab. Terima kasih atas perhatian Bapak/Ibu Tim Penguji. Saya siap menerima pertanyaan.
