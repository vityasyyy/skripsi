# Naskah Presentasi Sidang Skripsi (29 Slide Utama, ~24:05 Menit)

> **Target durasi:** 24:05 (dalam rentang 20–25 menit; 24 slide isi + 5 slide transisi bab; Backup B1–B8 dibuka saat tanya jawab).
> **Sumber angka:** `experiments/analysis-apples-20261218/` dan `experiments/analysis-apples-20261228/`.

---

## Slide 1: Sampul (0:25)
Selamat pagi/siang Bapak Pembimbing dan Bapak-Bapak Penguji. Nama saya Muhammad Argya Vityasy. Hari ini saya mempresentasikan skripsi berjudul *"Perbandingan Terkontrol Prosedur Imperatif dan GitOps dalam Menghadapi Penyimpangan Konfigurasi pada Klaster Kubernetes"*.

## Slide 2: Agenda dan Alur Presentasi (0:35)
Presentasi kita mengikuti persis struktur naskah dari Bab I hingga Bab V. Kita mulai dari prinsip dasar keselarasan konfigurasi dan bukti empiris di Bab I, masuk ke paradigma dan bedah kode ArgoCD v2.12.0 di Bab II, lalu evolusi metode dari studi pendahuluan ke rancangan *watch-only* di Bab III, hasil beserta dekomposisi kausalnya di Bab IV, dan kita tutup dengan kesimpulan serta saran di Bab V.

## Slide 3: Transisi: Bab I Pendahuluan (0:10)
Kita masuk ke Bab I: Pendahuluan.

## Slide 4: Fondasi Kubernetes dan Configuration Drift (0:55)
Dari prinsip dasarnya, keandalan klaster Kubernetes bertumpu pada keselarasan kontinu antara kondisi aktual yang sedang berjalan (*actual state*) dan deklarasi acuan (*desired state*). Dalam operasional sehari-hari, dua tekanan terus mengganggu keselarasan itu: perintah langsung seperti `kubectl edit`, `patch`, atau penghapusan objek menggeser kondisi *runtime*, sementara manifest produksi juga rutin berkembang lintas banyak layanan yang saling bergantung. Ketidakselarasan saat berjalan ini disebut *configuration drift*, berbeda dari cacat statis di berkas YAML: sebuah manifest bisa saja menyimpan nilai keliru tetapi tetap selaras dengan klaster, sedangkan drift menandai pergeseran *runtime* dari deklarasi acuan.

## Slide 5: Bukti Empiris Kerapuhan Konfigurasi dan Pengendali (1:05)
Tiga studi *peer-review* menunjukkan seberapa nyata risikonya. Pertama, Zhang dan kawan-kawan (2026) menganalisis 2.260 skrip dari 185 repositori *open-source* dan menemukan 719 cacat dalam 15 kategori, terbanyak pada rujukan entitas (125), dependensi tak terpenuhi (105), keamanan (92), dan *field* data (87); sebanyak 533 cacat atau 74,1 persen memicu *crash*, kesalahan operasi, atau *outage*, dan 52 cacat membuat klaster tetap berjalan dengan konfigurasi keliru. Kedua, Rahman dan kawan-kawan (2023) menemukan 1.051 miskonfigurasi keamanan pada 2.039 manifest dari 92 repositori dalam 11 kategori lengkap: mulai dari *insecure HTTP* (58,8 persen), *hard-coded secret* (15,9 persen), ketiadaan `securityContext` (10,3 persen), ketiadaan batas sumber daya (8,7 persen), hingga *capability misuse*, `hostNetwork`, `privileged`, *Docker socket mounting*, `hostPID`, `hostIPC`, dan eskalasi hak proses anak. Ketiga, bahkan loop rekonsiliasi pengendali pun bisa cacat: Sieve (OSDI 2022) menemukan 46 bug keselamatan dan keaktifan pada 10 pengendali, dan Acto (SOSP 2023) menemukan 56 bug baru pada 11 operator Kubernetes.

## Slide 6: Dilema Arsitektur dan Rumusan Masalah (0:55)
Karena itu, tim operasional berhadapan dengan pilihan arsitektur mendasar. Prosedur imperatif berbasis `kubectl` dan skrip terasa ringan tanpa komponen tambahan, tetapi aturan pemeriksaannya harus dirawat manual; studi Carreira dan kawan-kawan (2026) atas 59.157 diskusi dan 20 wawancara praktisi Ansible menunjukkan bahwa menghapus konfigurasi lama sulit dan rawan drift. Di sisi lain, GitOps menempatkan agen kontinu di dalam klaster, tetapi dinilai menambah beban operasional dan kurva belajar YAML/skema seperti dicatat Kagganti Nataraja (2025) dan Matubber (2025). Akar masalahnya, studi terdahulu mencampur *kecepatan pemicu* dengan *arsitektur rekonsiliasi*. Maka rumusan masalah kita berangkat dari prinsip dasar: ketika ketidaksetaraan pemicu dihilangkan, kompromi arsitektur apa yang muncul antara prosedur imperatif otomatis dan GitOps dalam menjaga keselarasan klaster Kubernetes multi-service terhadap drift, evolusi deklarasi, dan *rollback*, serta mekanisme internal apa penyebabnya?

## Slide 7: Batasan Masalah, Tujuan, dan Manfaat (0:50)
Kita kunci ruang lingkupnya sejak awal. Eksperimen membandingkan satu prosedur imperatif-*watch* otomatis berbasis `kubectl` dengan ArgoCD v2.12.0 tanpa operator manusia, pada satu *stack* InvenioRDM (26 objek) di klaster RKE2 tiga node yang dipakai bergantian. Pengukuran menilai kesetaraan terhadap manifest acuan, konsumsi latar dicatat eksploratif, sementara audit API dan TCO organisasi di luar lingkup. Tujuannya tiga: menguji ketahanan cakupan deklaratif saat manifest berkembang, memverifikasi kecepatan pemulihan pada pemicu setara, dan mengisolasi penyebab mekanis durasi *rollback* multi-service.

## Slide 8: Transisi: Bab II Tinjauan Pustaka (0:10)
Sekarang kita masuk ke Bab II: Tinjauan Pustaka dan bedah arsitektur ArgoCD v2.12.0.

## Slide 9: Paradigma Pengelolaan: Imperatif, Deklaratif, dan GitOps (1:05)
Kubernetes mewarisi loop kendali *observe–compare–act* dari Borg dan Omega. GitOps membakukannya lewat empat prinsip OpenGitOps v1.0.0: *Declarative*, *Versioned and Immutable*, *Pulled Automatically*, dan *Continuously Reconciled*. Pada diagram ini kita lihat langsung beda arsitekturnya: ArgoCD di jalur atas melindungi seluruh 26 objek dari Git melalui antrean penyegaran dan perbandingan penuh, sementara pemeriksa imperatif-*watch* di jalur bawah langsung mengirim `kubectl apply` untuk satu objek yang masuk daftar pantau (*allowlist*), sehingga atribut di luar kontrak lolos tanpa koreksi.

## Slide 10: Bedah Kode ArgoCD v2.12.0: Jalur Watch Sisi Klaster (1:05)
Banyak evaluasi menganggap ArgoCD hanya bekerja lewat siklus *polling* periodik 180 detik (`timeout.reconciliation`). Bedah kode ArgoCD v2.12.0 membuktikan sebaliknya. Untuk drift di klaster, `LiveStateCache` di `controller/cache/cache.go` menangkap kejadian *informer watch* langsung dari API server, `handleObjectUpdated` di `controller/appcontroller.go` memetakan objek ke `Application` pemilik dan meneruskannya ke `appRefreshQueue`, lalu `CompareAppState` di `controller/state.go` mengambil seluruh 26 objek dari `repo-server` via gRPC untuk dibandingkan secara *default-full* sebelum `autoSync` menjadwalkan perbaikan. Jadi reaksi awalnya berbasis kejadian, tetapi setiap pemulihan menanggung biaya perbandingan penuh 26 objek.

## Slide 11: Bedah Kode ArgoCD v2.12.0: Sisi Git, Webhook, dan Sync Waves (1:05)
Berbeda dari sisi klaster, repositori Git eksternal tidak punya aliran *watch* ke pengendali. Untuk perubahan di Git seperti *rollback*, `ArgoCDWebhookHandler.HandleEvent` di `util/webhook/webhook.go` menerima HTTP `POST /api/webhook` dan langsung memanggil `argo.RefreshApp` tanpa menunggu jadwal 30 detik. Lalu pada sinkronisasi penuh, ArgoCD menerapkan 26 objek InvenioRDM bertahap mengikuti enam *sync-wave*: `-1` Namespace, `0` Quota/ConfigMap/RBAC/SealedSecret, `1` DB/Search/Redis, `2` PVC, `3` Deployment Web/Worker/Scheduler, hingga `4` PDB/HPA/IngressRoute. Yang sangat penting, di `controller/sync.go` baris 517 sampai 529, fungsi `delayBetweenSyncWaves` menyisipkan `time.Sleep` bawaan 2 detik (`ARGOCD_SYNC_WAVE_DELAY`) di setiap transisi antar-tahap. Dengan enam tahap atau lima transisi, kode ArgoCD secara bawaan sudah menyumbang 10 detik jeda tidur di luar verifikasi kesehatan tiap tahap.

## Slide 12: Penelitian Terkait dan Celah Riset (1:00)
Tabel ini memetakan posisi kita terhadap lima studi terkait. D'Amore (2021), Kagganti Nataraja (2025), dan Matubber (2025) membandingkan GitOps terhadap alur *push* CI/CD, Jenkins/`kubectl` di Minikube satu node, atau sistem semi-otomatis 5G tanpa menyetarakan pemicu *watch*. Carreira dan kawan-kawan (2026) memetakan 7 kategori kendala *playbook* Ansible, bukan drift Kubernetes. Sementara Ghosh dan kawan-kawan (2025) membandingkan sesama operator GitOps (ArgoCD 0,5–0,8 detik, Flux CD, ConfigSync) memakai pengumpul metrik terpisah, tanpa pembanding imperatif-*watch*. Celah inilah yang kita isi secara terkontrol.

## Slide 13: Transisi: Bab III Metode Penelitian (0:10)
Kita lanjut ke Bab III: Metode Penelitian.

## Slide 14: Evolusi Rancangan: dari Polling Penalty ke Watch-Only (0:55)
Rancangan *watch-only* kita lahir dari bukti pendahuluan, bukan tebakan. Saat kita menguji pemeriksa imperatif dengan *polling* 5 detik (211 baris mentah, 207 valid), selisih deteksi mencapai 4,2–4,3 detik karena didominasi jeda siklus *polling*. Begitu interval dipercepat ke 1 detik (80 percobaan, 79 valid), selisih menyusut ke 0,29–0,31 detik dan pemulihan ConfigMap justru mulai berbalik lebih cepat di imperatif. Dari pola inilah kita merancang eksperimen utama *watch-only* agar kedua paradigma diuji tanpa bias *polling*, sambil menjaga data pendahuluan terpisah dari analisis utama Bab IV.

## Slide 15: Desain Kuasi-Eksperimen, Kontrak Kesetaraan, dan 3 Dimensi (1:00)
Dari rumusan masalah di Bab I, kita menurunkan tiga dimensi evaluasi: cakupan evolusi manifest, waktu respons pada pemicu *watch* setara, dan mekanisme *rollback* multi-service. Agar adil, kedua metode berbagi satu *frozen manifest* 26 objek ber-hash SHA-256 tunggal, memiliki otoritas koreksi yang sama, dan seluruh metrik eksternal direkam oleh satu *read-only observer* terpisah tanpa kredensial tulis.

## Slide 16: Perbandingan Mekanisme dan Batas Kontrak Deklaratif (1:00)
Diagram ini menegaskan batas kontrak kedua metode. ArgoCD menggunakan model *default-full* atas 26 objek dan hanya mengecualikan *field* dinamis seperti `/spec/replicas` di `ignoreDifferences`. Sebaliknya, `checker.py` memuat *allowlist* eksplisit empat sumber daya dari `declaration.py`: Deployment web (`image` serta `requests`/`limits` CPU dan memori), ConfigMap aplikasi (seluruh `/data/*`), SealedSecret (anotasi drift khusus), dan Service web (`type`, selektor, `port`, dan `targetPort`). Atribut di luar daftar itu, termasuk label non-selektor `part-of`, otomatis tidak tercakup tanpa mengubah kode kontrak.

## Slide 17: Beban Uji InvenioRDM dan Arsitektur Klaster RKE2 (1:00)
Pengujian berlangsung pada satu *stack* InvenioRDM nyata berisi 26 objek di klaster RKE2 v1.32.6 tiga node. Repositori Git menyuplai manifest acuan ke ArgoCD di namespace `argocd`, sementara salinan *read-only* dengan hash identik dipakai `checker.py` di host eksperimen. Setiap kali sel imperatif berjalan, `auto-sync` dan `self-heal` ArgoCD ditangguhkan sementara, diverifikasi, lalu dipulihkan kembali setelah sel selesai. Pengamat *read-only* hanya membaca status klaster, dan Prometheus merekam konsumsi latar ArgoCD setiap 30 detik.

## Slide 18: Enam Skenario Intervensi dan Protokol Ablasi Sync-Wave (1:00)
Kita menjalankan 140 percobaan utama berpasangan dengan urutan acak ber-*seed*, horizon 300 detik, dan jeda 30 detik: 120 percobaan pada 4 drift terkelola ($n=15$ pasangan/skenario: tag *image*, ConfigMap, hapus Deployment, dan batas memori), 10 percobaan evolusi label non-selektor `app.kubernetes.io/part-of` (dilengkapi sesi ulang penuh 10 percobaan tanpa timeout API), serta 10 percobaan *rollback*. Untuk membuktikan penyebab durasi *rollback* secara kausal, kita menambah 10 percobaan ablasi *webhook* pada dua cabang kembar 26 objek yang identik kecuali penghapusan anotasi `sync-wave`.

## Slide 19: Garis Waktu Pengukuran dan Strategi Statistik (1:00)
Satu jam monotonik pada pengamat memisahkan tegas tiap penanda: $t_{\text{obs}} - t_0$ adalah cek kesetaraan visibilitas eksternal di API server, $t_s$ dan $t_a$ mencatat reaksi internal pengendali, $t_{r,\text{watch}}$ mencatat pemulihan subdetik, dan $t_r$ mengonfirmasi dua sampel penuh berturut-turut. Karena waktu respons sistem terdistribusi miring dan sampel studi kasus terbatas ($n=15$ pasangan), kita memakai statistik nonparametrik: median, uji *Wilcoxon signed-rank* eksak, koreksi Holm atas 8 perbandingan utama ($\alpha=0{,}05$), dan Cliff's $\delta$ dengan 95 persen CI *bootstrap* 2.000 resampling. Kegagalan hingga 300 detik dicatat jujur sebagai *right-censored*.

## Slide 20: Transisi: Bab IV Hasil dan Analisis (0:10)
Sekarang kita masuk ke Bab IV: Hasil dan Analisis.

## Slide 21: Kelengkapan dan Integritas Data Seluruh Sesi (0:50)
Sebelum masuk ke temuan, kita tampilkan akuntansi seluruh data. Dari 140 percobaan utama (`apples-live-20261218`), 133 teramati penuh (termasuk 120/120 lengkap pada empat drift terkelola), 5 percobaan evolusi manifest imperatif berstatus *right-censored* melebihi 300 detik, dan 2 sel GitOps mengalami timeout koneksi API sementara lalu dipisahkan sesuai protokol. Sesi ulang evolusi manifest (`apples-edge-20261228`) menuntaskan 10/10 percobaan tanpa kegagalan, dan ablasi *webhook* menuntaskan 10/10 percobaan dengan HTTP 200. Tidak ada satu pun drift yang terlewat oleh pengamat (`detection_missed` = 0).

## Slide 22: Hasil 1: Cakupan Deklaratif pada Evolusi Manifest (1:05)
Temuan pertama menjawab batas perawatan kontrak. Ketika label non-selektor `app.kubernetes.io/part-of` berubah di luar *allowlist* imperatif, ArgoCD memulihkan seluruh **5 dari 5 percobaan** pada sesi ulang penuh dalam median 2,76 detik (*watch* 1,93 detik; konsisten dengan 4/4 valid pada sesi utama) tanpa menyunting satu baris pun kode pengendali. Sebaliknya, imperatif-*watch* gagal pada seluruh **0 dari 5 percobaan** (*right-censored* >300 detik). Menggantinya dengan `kubectl diff` mentah juga bukan jalan pintas, karena *field* dinamis seperti replika HPA, nilai baku sisi server, dan anotasi `SealedSecret` akan memicu koreksi palsu hingga tim akhirnya membangun ulang mesin rekonsiliasi GitOps sendiri.

## Slide 23: Hasil 2: Waktu Respons 4 Drift Terkelola (1:05)
Temuan kedua membalik anggapan umum tentang kecepatan. Pada seluruh 120 percobaan, visibilitas pengamat setara di 0,08 hingga 0,13 detik (selisih berpasangan median $\le 14$ ms; seluruh Holm $p \ge 0{,}128$). Namun saat pemicu *watch* disetarakan, **imperatif-*watch* justru pulih 1,3 hingga 2,0 detik lebih cepat** pada tiga perubahan langsung (*in-place*: tag *image*, ConfigMap, dan batas memori), sedangkan pada penghapusan Deployment keduanya setara.

## Slide 24: Hasil 2 (Lanjutan): Verifikasi Statistik dan Penyebab Mekanis (1:05)
Plot selisih berpasangan ini memperlihatkan separasinya dengan sangat jelas. Seluruh titik visibilitas $t_{\text{obs}}$ berhimpit di nol, sedangkan $t_r$ pada tiga perubahan langsung terpisah tegas di sisi negatif tanpa menyentuh nol: imperatif-*watch* menang di 15 dari 15 pasangan (Holm $p=0{,}0005$, Cliff's $\delta=-1{,}00$; presisi *watch* 0,55–0,58 detik vs. 1,84–2,43 detik). Penyebabnya persis sesuai bedah kode Bab II: `checker.py` langsung mengirim `kubectl apply` 1 objek dalam 0,20–0,27 detik, sedangkan ArgoCD melewati antrean refresh dan `CompareAppState` penuh atas 26 objek. Pada penghapusan Deployment ($p=0{,}6753$), kejadian `DELETE` langsung menandai objek *missing* di `LiveStateCache` sehingga ArgoCD segera membuatnya ulang tanpa normalisasi *patch* berlapis.

## Slide 25: Hasil 3: Rollback dan Ablasi Kausal Sync-Wave (1:05)
Temuan ketiga mengisolasi penyebab durasi *rollback* GitOps. Pada cabang kembar 26 objek yang keduanya dipicu seketika lewat `POST /api/webhook` (HTTP 200 dalam 0,09–0,12 detik), menghapus anotasi `sync-wave` memangkas median *rollback* GitOps dari **24,35 detik menjadi 9,29 detik**, turun **15,06 detik atau 61,8 persen** (uji Mann–Whitney U dua sisi eksak $p=0{,}0079$, Cliff's $\delta=1{,}00$), dibandingkan 1,32 detik pada `kubectl apply` langsung.

## Slide 26: Dekomposisi Kausal Sync-Wave dan Beban Latar (1:05)
Di sini kita hubungkan langsung hasil ablasi ke kode sumber ArgoCD. Pertama, ini adalah diagnostik kausal, bukan anjuran menonaktifkan *sync-wave* di produksi. Selisih sekitar 15,1 detik itu selaras dengan `delayBetweenSyncWaves` di `controller/sync.go` (5 transisi antar-tahap $\times$ 2 detik `time.Sleep` = 10 detik jeda bawaan) ditambah sekitar 5 detik total verifikasi kesehatan antar-tahap. Sisa sekitar 7,3 detik pasca-*webhook* tanpa *wave* adalah biaya pengambilan revisi Git dan render 26 objek di `repo-server`. Di sisi kanan, catatan beban latar eksploratif menunjukkan *control plane* ArgoCD memakai median sekitar 0,25 core CPU (rentang 0,18–0,42 core) dan 675–688 MiB RAM (rentang sisi GitOps 575–859 MiB) di klaster tiga node, dibanding 26,7 MiB RSS pada `checker.py` luar klaster yang hanya mengawasi 4 objek.

## Slide 27: Pembahasan: Peta Kompromi Adopsi dan Ancaman Validitas (1:00)
Merangkum keempat dimensi, nilai utama GitOps pada aplikasi multi-service bukan kecepatan mentah, melainkan cakupan deklaratif penuh saat manifest berkembang dan urutan dependensi aman saat *rollback*, dengan konsumsi latar yang moderat. Prosedur imperatif tetap memadai untuk lingkungan kecil dengan sedikit objek stabil. Seluruh temuan tetap kita baca jujur sebagai bukti empiris terkontrol dalam batas validitas: satu klaster RKE2, satu *stack* InvenioRDM, satu operator (ArgoCD v2.12.0), efek periode klaster bergantian yang dimitigasi pengacakan pasangan, *digest rollback* tetap, serta audit API dan TCO di luar lingkup.

## Slide 28: Transisi: Bab V Kesimpulan dan Saran (0:10)
Terakhir, kita masuk ke Bab V: Kesimpulan dan Saran.

## Slide 29: Kesimpulan dan Saran Pekerjaan Lanjutan (1:05)
Sebagai penutup, dari 140 percobaan utama, 10 percobaan sesi ulang evolusi manifest, dan 10 ablasi *webhook*, kita menjawab rumusan masalah dalam empat poin: (1) GitOps melindungi evolusi manifest otomatis 5/5 (2,76 detik) tanpa edit kode pengendali vs. 0/5 pada *allowlist* imperatif; (2) begitu pemicu *watch* disetarakan, imperatif-*watch* justru pulih 1,3–2,0 detik lebih cepat pada tiga perubahan langsung ($p=0{,}0005$) dan setara pada penghapusan Deployment ($p=0{,}6753$); (3) menghapus *sync-wave* secara kausal memangkas *rollback* GitOps 61,8 persen ($p=0{,}0079$), selaras dengan `delayBetweenSyncWaves` 5 $\times$ 2 detik + cek kesehatan; dan (4) GitOps layak dipilih bagi *stack* multi-service yang rutin berkembang, sementara imperatif cukup untuk lingkungan kecil stabil. Untuk penelitian lanjutan, kita menyarankan replikasi pada minimal tiga klaster terisolasi, pembandingan dengan Flux CD/ConfigSync, pengujian *rollback digest* berbeda serta drift *stateful* DB/PVC, dan integrasi audit API bersama kebijakan admisi Kyverno/OPA. Terima kasih, saya siap menerima pertanyaan.
