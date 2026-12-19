# Script Sidang (11 Slide Utama, ~10--12 Menit)

Target bicara sekitar 10--11 menit agar tersisa ruang jeda, perpindahan slide, dan sesi tanya jawab. Seluruh angka mengacu pada dataset `apples-live-20261218` (140 percobaan utama) + 10 percobaan ablasi *webhook* *sync-wave*.

## 1. Judul (0:25)

Selamat pagi Bapak/Ibu penguji. Saya Muhammad Argya Vityasy. Hari ini saya mempresentasikan skripsi mengenai evaluasi empiris terkontrol antara metode imperatif berbasis `kubectl` dan GitOps berbasis ArgoCD dalam menghadapi penyimpangan konfigurasi pada klaster Kubernetes.

## 2. Latar Belakang & Rumusan Masalah (0:55)

Kesalahan konfigurasi Kubernetes berdampak besar: studi Zhang dan kawan-kawan (2026) menunjukkan 74,1 persen (533 dari 719) cacat konfigurasi statis berujung *crash*, perilaku keliru, atau *outage*. Di lapangan, banyak tim bertahan pada alur imperatif `kubectl` karena meragukan apakah GitOps benar-benar lebih unggul secara arsitektural atau sekadar lebih rumit.

Masalahnya, perbandingan sebelumnya sering tidak setara karena membandingkan GitOps berbasis *event* melawan operator manual atau pemeriksaan berkala (*polling*). Karena itu, penelitian ini menyamakan pemicu *watch* pada kedua metode untuk menjawab tiga pertanyaan: (1) seberapa jauh kecepatan pemulihan berbeda saat pemicu sama, (2) bagaimana ketahanan cakupan saat manifest berkembang, dan (3) apa penyebab utama latensi *rollback* pada GitOps.

## 3. Penelitian Terkait & Posisi Studi (0:50)

Studi sebelumnya terbagi ke tiga sudut pandang. Ramadoni (2021) dan Shrestha & Ali (2024) menilai GitOps lebih cepat, tetapi membandingkan GitOps terhadap proses manual atau *polling* tanpa isolasi pemicu. Ghosh dan kawan-kawan (2025) membandingkan sesama operator GitOps (ArgoCD vs. Flux CD), bukan GitOps melawan jalur imperatif. Sementara Hummer (2013) dan Rahman (2019) menelaah *configuration drift* pada *Infrastructure as Code*, namun belum membedah rekonsiliasi Kubernetes.

Posisi studi ini jelas: melakukan eksperimen berpasangan berbasis *watch* di kedua metode, melengkapi bedah kode ArgoCD v2.12.0 dengan ablasi kausal *sync-wave*, serta menguji langsung batas perawatan kontrak saat manifest berubah.

## 4. Metode 1: Arsitektur Dua Pendekatan (0:55)

Kedua metode menggunakan pemicu *watch* Kubernetes yang sama pada klaster RKE2 tiga node dengan *stack* InvenioRDM (26 objek).

Pada GitOps (ArgoCD v2.12.0), perubahan ditangkap `LiveStateCache`, masuk ke `appRefreshQueue`, lalu `CompareAppState` membandingkan seluruh 26 objek terhadap Git secara bawaan (*default-full*) sebelum memicu `selfHeal`. Pada metode imperatif, pemeriksa kustom berbasis Python berlangganan *watch* pada kontrak eksplisit (*allowlist*) empat sumber daya dan langsung menjalankan *runbook* `kubectl apply` untuk objek yang menyimpang.

## 5. Metode 2: Desain 140 Percobaan + 10 Ablasi Webhook (0:50)

Agar perbandingan adil, kedua metode mengacu pada satu *frozen manifest* identik, diawasi oleh satu *read-only observer* terpisah pada resolusi *watch* subdetik dan konfirmasi penuh tiap 1 detik, serta dijalankan bergantian secara acak per pasangan.

Matriks eksperimen terdiri dari 140 percobaan utama: 120 percobaan pada 4 skenario drift terkelola ($n=15$ pasangan per skenario), 10 percobaan uji evolusi manifest (label `app.kubernetes.io/part-of`), dan 10 percobaan *rollback*, ditambah 10 percobaan ablasi *webhook* (*sync-wave* ON vs. OFF).

## 6. Hasil 1: Cakupan Deklaratif pada Evolusi Manifest (0:55)

Pada uji evolusi manifest, satu label non-selektor (`app.kubernetes.io/part-of`) yang ada di manifest acuan diubah tanpa menyunting kode pemeriksa.

Hasilnya: ArgoCD memulihkan 4 dari 4 percobaan valid dalam median 3,07 detik (*watch* 1,96 detik) tanpa perubahan kode apa pun. Sebaliknya, pemeriksa imperatif melewatkan seluruh 5 percobaan (0/5, *right-censored* >300 detik) karena label tersebut berada di luar *allowlist*. Mengganti *allowlist* dengan `kubectl diff` mentah juga bukan jalan pintas: tanpa normalisasi field dinamis seperti replika HPA, nilai baku server, dan anotasi `SealedSecret`, skrip justru memicu koreksi palsu sehingga tim akhirnya membangun ulang mesin rekonsiliasi GitOps sendiri.

## 7. Hasil 2: Waktu Respons pada 4 Drift Terkelola (1:05)

Pada 4 skenario drift terkelola (120/120 teramati penuh), visibilitas pengamat eksternal setara di 0,08 hingga 0,13 detik (semua Holm $p \ge 0{,}128$). Pemeriksa imperatif menerima sinyal *watch* dalam 0,08--0,13 detik dan mengirim `kubectl apply` pertama pada 0,20--0,27 detik.

Pada waktu pemulihan, imperatif-*watch* justru pulih 1,3 hingga 2,0 detik lebih cepat pada tiga mutasi *in-place* — drift *tag image*, ConfigMap, dan batas memori — dengan Holm $p = 0{,}0005$ dan Cliff's $\delta = -1{,}00$, yang terkonfirmasi identik pada presisi *watch* subdetik (0,55--0,58 detik vs. 1,84--2,43 detik). Penyebabnya sesuai bedah kode: `kubectl apply` langsung menimpa satu objek lokal, sedangkan ArgoCD membandingkan seluruh 26 objek dan memperbarui status CRD. Pada penghapusan Deployment, keduanya hampir setara (1,10 vs. 1,17 detik, $p = 0{,}675$) karena objek yang hilang langsung dibuat ulang dari *live state cache*.

## 8. Hasil 3: Rollback dan Ablasi Kausal Sync-Wave (1:05)

Pada skenario *rollback* referensi *image* (dengan *digest* tetap untuk mengisolasi latensi *control plane*), imperatif-*watch* selesai dalam 1,32 detik (*watch* 0,34 detik), sedangkan GitOps memakan 23,75 detik pada sesi utama dan 24,35 detik saat dipicu *webhook* GitHub langsung (HTTP 200 dalam 0,10 detik).

Untuk membuktikan penyebabnya secara kausal, kami menjalankan ablasi dengan cabang kembar 26 objek yang hanya menghapus anotasi `argocd.argoproj.io/sync-wave`. Median *rollback* GitOps langsung turun dari 24,35 detik menjadi 9,29 detik — terpangkas 15,06 detik atau 61,8 persen (Mann--Whitney eksak $p = 0{,}0079$). Ini membuktikan bahwa orkestrasi *sync-wave* secara kausal adalah penyumbang terbesar latensi *rollback* GitOps.

## 9. Pembahasan: Peta Kompromi untuk Keputusan Adopsi (0:50)

Temuan ini membentuk peta kompromi yang jelas bagi keputusan adopsi:
1. Jangan mengadopsi GitOps semata demi kecepatan mentah — pada pemicu *watch* setara, skrip imperatif justru lebih cepat 1,3--2,0 detik.
2. Pilih GitOps ketika manifest multi-layanan rutin berkembang, karena model deklaratif penuh menghilangkan beban perawatan kode kontrak (4/4 vs. 0/5).
3. Terima latensi ekstra *sync-wave* pada *rollback* ketika urutan dependensi antar-layanan wajib dijaga; catatan eksploratif menunjukkan *control plane* ArgoCD hanya menempati sekitar 0,25 core CPU dan 675--688 MiB RAM pada klaster tiga node.

## 10. Batasan Studi (0:35)

Temuan ini dibaca sebagai bukti empiris terkontrol pada satu klaster RKE2 tiga node, satu *stack* InvenioRDM (26 objek), dan ArgoCD v2.12.0 tanpa Flux CD. *Control plane* ArgoCD tetap aktif di latar saat pengujian bergantian sehingga beban sumber daya dilaporkan sebagai konteks operasional. *Rollback* menahan *digest* tetap untuk mengisolasi latensi *control plane*, dan dimensi organisasi seperti audit log, tinjauan *pull request*, serta TCO berada di luar lingkup pengukuran.

## 11. Kesimpulan & Saran (0:45)

Kesimpulannya, dari 140 percobaan utama (133 valid, 5 *right-censored*, 2 timeout API) dan 10 ablasi *webhook*: keunggulan GitOps bukan pada kecepatan pemulihan mentah, melainkan pada cakupan deklaratif penuh saat manifest berkembang (4/4 vs. 0/5) serta disiplin orkestrasi dependensi *sync-wave* yang secara kausal menyumbang 15,06 detik (-61,8 persen saat dihapus) pada *rollback*.

Untuk pekerjaan lanjutan, kami menyarankan replikasi pada beberapa *stack* terisolasi, pembandingan terhadap Flux CD, uji drift *stateful* serta *rolling update* penuh, dan integrasi admisi kebijakan seperti Kyverno atau OPA. Terima kasih, saya siap menerima pertanyaan dari Bapak/Ibu penguji.
