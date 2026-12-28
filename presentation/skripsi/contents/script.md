# Naskah Presentasi Sidang Skripsi (16 Slide Utama, ~13 Menit)

> **Target durasi:** ~13:20 (16 slide utama; Backup B1–B8 hanya dibuka saat sesi tanya jawab).
> **Sumber angka:** `experiments/analysis-apples-20261218/` dan `experiments/analysis-apples-20261228/`.

---

## Slide 1: Judul (0:20)
Selamat pagi/siang Bapak Pembimbing dan Bapak-Bapak Penguji. Nama saya Muhammad Argya Vityasy. Hari ini saya mempresentasikan skripsi berjudul *"Perbandingan Terkontrol Prosedur Imperatif dan GitOps dalam Menghadapi Penyimpangan Konfigurasi pada Klaster Kubernetes"*.

## Slide 2: Latar Belakang: Configuration Drift di Kubernetes (0:50)
Di Kubernetes, kondisi berjalan di klaster mudah bergeser dari deklarasi acuan karena perintah langsung seperti `kubectl edit` atau `kubectl patch`. Ketidakselarasan saat aplikasi berjalan (*runtime*) ini disebut *configuration drift*, berbeda dari cacat statis di berkas YAML. Dampaknya nyata: Zhang dan kawan-kawan (2026) menemukan 533 dari 719 cacat konfigurasi Kubernetes atau 74,1 persen memicu *crash* atau gangguan layanan, dan Rahman dan kawan-kawan (2023) mencatat 11 kategori miskonfigurasi keamanan yang terus berulang.

## Slide 3: Pilihan Adopsi GitOps & Rumusan Masalah (0:50)
Tim operasional skala menengah sering ragu memilih: bertahan pada skrip `kubectl` yang terasa ringan tanpa komponen klaster tambahan, atau memasang ArgoCD yang dinilai menambah beban operasional dan kurva belajar, seperti dicatat Kagganti Nataraja (2025) dan Matubber (2025). Karena itu, rumusan masalah kita tunggal dan tegas: bagaimana perbandingan cakupan deklaratif saat manifest berkembang, waktu respons pada pemicu *watch* setara, serta mekanisme *rollback* multi-service antara prosedur imperatif-*watch* berbasis `kubectl` dan GitOps berbasis ArgoCD?

## Slide 4: Penelitian Terkait & Celah Riset (0:50)
Studi terdahulu belum memisahkan perbedaan pemicu dari perbedaan arsitektur. D'Amore (2021) dan Matubber (2025) membandingkan GitOps melawan jalur *push* atau semi-otomatis tanpa menyetarakan pemicu *watch*. Carreira dan kawan-kawan (2026) memetakan kendala pemeliharaan *playbook* Ansible pada 59 ribu diskusi daring, tetapi bukan eksperimen drift Kubernetes. Sementara Ghosh dan kawan-kawan (2025) membandingkan sesama operator GitOps (ArgoCD, Flux, ConfigSync). Celah inilah yang kita isi: menyetarakan pemicu *watch* dan *webhook*, menguji evolusi manifest, menjalankan ablasi kausal *sync-wave*, dan membedah kode ArgoCD v2.12.0.

## Slide 5: Arsitektur Internal ArgoCD v2.12.0 (1:00)
Banyak evaluasi menganggap ArgoCD bekerja lewat *polling* periodik semata. Bedah kode ArgoCD v2.12.0 menunjukkan dua jalur pemicu berbeda. Untuk drift di klaster, `LiveStateCache` menangkap kejadian *informer watch*, `handleObjectUpdated` meneruskannya ke `appRefreshQueue`, lalu `CompareAppState` mengambil seluruh 26 objek dari `repo-server` lewat gRPC sebelum `autoSync` memulihkan klaster. Untuk perubahan di Git seperti *rollback*, `ArgoCDWebhookHandler.HandleEvent` menerima `/api/webhook` seketika, lalu menerapkan objek secara bertahap mengikuti *sync-wave* `-1` sampai `4`.

## Slide 6: Perbandingan Dua Mekanisme Watch (0:50)
Agar perbandingan adil dan tidak terpengaruh kecepatan ketik manusia maupun jeda *polling*, kita mengotomasi jalur imperatif dengan pemeriksa *watch* luar klaster (`checker.py`) yang menjalankan `kubectl apply`. Perbedaan arsitektur intinya ada di kontrak: ArgoCD melindungi seluruh 26 objek secara bawaan (*default-full*, hanya mengecualikan `ignoreDifferences`), sedangkan `checker.py` memakai *allowlist* eksplisit 4 objek.

## Slide 7: Desain Eksperimen, Kesetaraan, & 3 Dimensi (0:50)
Kita menguji kedua metode secara bergantian pada satu *stack* InvenioRDM nyata berisi 26 objek Kubernetes di klaster RKE2 tiga node. Keduanya memakai satu *frozen manifest* ber-hash SHA-256 identik dan diamati oleh satu *read-only observer* terpisah tanpa kredensial tulis. Dari desain ini, kita menurunkan tiga dimensi evaluasi di Bab III: evolusi manifest, waktu respons *watch-only*, dan mekanisme *rollback* multi-service.

## Slide 8: Matriks 140 + 10 Percobaan & Penanda Pengukuran (0:50)
Total kita menjalankan 140 percobaan utama berpasangan acak: 120 percobaan pada 4 drift terkelola ($n=15$ pasangan/skenario), 10 percobaan evolusi label `part-of` (dilengkapi sesi ulang penuh 10 percobaan tanpa kegagalan API), dan 10 percobaan *rollback*, ditambah 10 percobaan ablasi *webhook* (5 *sync-wave* ON dan 5 OFF). Kita memisahkan tegas $t_{\text{obs}}$ sebagai cek kesetaraan pengamatan, $t_s$ dan $t_a$ sebagai reaksi internal pengendali, serta $t_{r,\text{watch}}$ (subdetik) dan $t_r$ (konfirmasi 2 sampel). Kegagalan hingga 300 detik dicatat jujur sebagai *right-censored*.

## Slide 9: Hasil 1: Evolusi Manifest (1:00)
Temuan pertama menjawab batas pemeliharaan kontrak. Ketika label non-selektor `app.kubernetes.io/part-of` berubah di luar *allowlist* imperatif, ArgoCD memulihkan seluruh **5 dari 5 percobaan** pada sesi ulang penuh secara otomatis dalam 2,76 detik (*watch* 1,93 detik) tanpa menyentuh kode pengendali, konsisten dengan 4 dari 4 percobaan valid pada sesi utama. Sebaliknya, imperatif-*watch* gagal pada seluruh **0 dari 5 percobaan** (*right-censored* >300 detik). Menggantinya dengan `kubectl diff` mentah juga bukan jalan pintas, karena *field* dinamis seperti replika HPA dan anotasi `SealedSecret` akan memicu koreksi palsu hingga tim akhirnya membangun ulang pengendali GitOps sendiri.

## Slide 10: Hasil 2: Waktu Respons 4 Drift Terkelola (1:00)
Temuan kedua membalik anggapan umum soal kecepatan. Pada seluruh 120 percobaan, visibilitas pengamat setara di 0,08 hingga 0,13 detik (selisih berpasangan median $\le 14$ ms; semua Holm $p \ge 0{,}128$). Namun saat pemulihan diukur pada pemicu *watch* setara, **imperatif-*watch* justru pulih 1,3 hingga 2,0 detik lebih cepat** pada tiga perubahan langsung (*in-place*: tag *image*, ConfigMap, dan batas memori), sementara pada penghapusan Deployment keduanya setara.

## Slide 11: Hasil 2 (Lanjutan): Statistik & Penyebab Mekanis (0:50)
Secara statistik, imperatif-*watch* menang di seluruh 15 dari 15 pasangan pada tiga perubahan langsung (Holm $p=0{,}0005$, Cliff's $\delta = -1{,}00$), dan pola yang sama persis muncul di presisi *watch* subdetik (0,55–0,58 detik vs. 1,84–2,43 detik). Penyebab mekanisnya terlihat langsung di kode: `checker.py` mengirim `kubectl apply` 1 objek dalam 0,20–0,27 detik, sedangkan ArgoCD menjalankan `CompareAppState` penuh atas 26 objek. Pada penghapusan Deployment ($p=0{,}6753$), kejadian `DELETE` langsung menandai objek *missing* di `LiveStateCache` sehingga ArgoCD segera membuatnya ulang tanpa normalisasi *patch* berlapis.

## Slide 12: Hasil 3: Rollback & Ablasi Kausal Sync-Wave (1:00)
Temuan ketiga mengisolasi penyebab durasi *rollback* GitOps. Dengan cabang kembar 26 objek yang identik kecuali penghapusan anotasi `argocd.argoproj.io/sync-wave`, dan keduanya dipicu langsung lewat HTTP `POST /api/webhook` (HTTP 200 dalam ~0,09 detik), menghapus *sync-wave* memangkas median *rollback* GitOps dari **24,35 detik menjadi 9,29 detik**, turun **15,06 detik atau 61,8 persen** (uji Mann–Whitney eksak $p=0{,}0079$, Cliff's $\delta=1{,}00$), dibandingkan 1,32 detik pada `kubectl apply` langsung.

## Slide 13: Makna Ablasi Sync-Wave (0:50)
Penting kita tegaskan: ablasi ini adalah diagnostik kausal, bukan anjuran mematikan *sync-wave* di produksi. Porsi sekitar 15,1 detik itulah harga aman yang dibayar ArgoCD untuk memverifikasi dependensi dari tahap `-1` (Namespace), `0` (ConfigMap/Secret), `1` (DB/Redis/Search), `2` (PVC), `3` (Web/Worker), hingga `4` (HPA/Ingress). Sisa sekitar 7,3 detik pasca-*webhook* tanpa *wave* berasal dari pengambilan revisi Git dan render 26 objek di `repo-server`.

## Slide 14: Pembahasan: Peta Kompromi & Konsumsi Latar (0:50)
Dari tiga dimensi ini, rekomendasi adopsi menjadi konkret: jangan memilih GitOps demi kecepatan mentah; pilih GitOps ketika manifest multi-service rutin berkembang dan urutan dependensi lintas layanan wajib terjaga. Konsumsi latar eksploratif *control plane* ArgoCD sendiri tergolong moderat: median sekitar 0,25 core CPU (rentang sisi GitOps 0,18–0,42 core) dan median 675–688 MiB RAM (rentang sisi GitOps 575–859 MiB) pada klaster tiga node.

## Slide 15: Batasan Studi & Ancaman Validitas (0:40)
Seluruh temuan kita baca secara jujur sebagai bukti empiris terkontrol pada satu klaster RKE2 tiga node, satu *stack* InvenioRDM, dan satu operator (ArgoCD v2.12.0). Konsumsi latar bersifat eksploratif karena klaster dipakai bergantian, *rollback* menjaga *digest* tetap sama untuk mengisolasi *control plane*, 2 dari 140 percobaan gagal timeout API dan dipisahkan transparan, serta audit log API dan TCO organisasi berada di luar lingkup.

## Slide 16: Kesimpulan & Saran (0:50)
Sebagai penutup, dari 140 percobaan utama, 10 percobaan sesi ulang cakupan penuh, dan 10 ablasi *webhook*: (1) GitOps melindungi evolusi manifest otomatis 5/5 (2,76 detik) vs. 0/5 pada imperatif; (2) pada pemicu *watch* setara, imperatif pulih 1,3–2,0 detik lebih cepat pada 3 perubahan langsung ($p=0{,}0005$) dan setara pada penghapusan Deployment ($p=0{,}675$); dan (3) menghapus *sync-wave* secara kausal memangkas *rollback* GitOps 61,8 persen ($p=0{,}0079$). Untuk penelitian lanjutan, kita menyarankan pengulangan pada minimal 3 klaster terisolasi, pembandingan dengan Flux CD/ConfigSync, pengujian *rollback digest* berbeda dan drift *stateful*, serta integrasi audit API dan Kyverno/OPA. Terima kasih, saya siap menerima pertanyaan.
