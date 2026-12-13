# Script Sidang (12 menit)

Target bicara sekitar 12 menit; sisakan 2--3 menit untuk jeda dan perpindahan slide.

## 1. Judul (0:25)

Selamat pagi Bapak/Ibu penguji. Saya Muhammad Argya Vityasy. Hari ini saya mempresentasikan skripsi mengenai perbandingan terkontrol antara prosedur imperatif berbasis kubectl dan GitOps berbasis ArgoCD dalam menghadapi penyimpangan konfigurasi pada klaster Kubernetes.

## 2. Dilema adopsi GitOps di klaster Kubernetes (0:50)

Banyak tim operasional memilih bertahan pada alur imperatif kubectl karena menganggap GitOps, seperti ArgoCD, terlalu berlebihan atau overengineering untuk klaster skala menengah. Padahal dampaknya serius: studi Zhang dan kawan-kawan mencatat 533 dari 719 cacat konfigurasi statis Kubernetes, atau 74,1 persen, berujung crash, operasi keliru, atau outage.

Pertanyaan utama kita sederhana: ketika kita ingin menyingkirkan peran operator manusia, seberapa besar potensi otomatisasi GitOps dibandingkan biaya sumber daya control plane dan biaya rekayasa untuk menirunya secara imperatif?

## 3. Menyetarakan pemicu tanpa operator manusia (0:50)

Agar pengujian mengukur arsitektur, bukan kecepatan mengetik operator manusia atau jeda pemeriksaan berkala, kita mengotomasi metode imperatif dengan mekanisme watch mandiri.

Studi pendahuluan kita menunjukkan mengapa langkah ini penting. Saat pemeriksa imperatif memeriksa tiap 5 detik, selisih deteksinya 4,2 sampai 4,3 detik. Begitu intervalnya dipercepat ke 1 detik, selisihnya langsung turun ke 0,25 sampai 0,32 detik. Dengan pemicu watch yang setara pada kedua metode, kita bisa menilai potensi cakupan, beban kode, dan utilisasi sumber daya secara jernih.

## 4. Dua implementasi watch (1:00)

Kini kedua metode sama-sama bereaksi lewat watch. Pada GitOps, ArgoCD v2.12.0, cukup dengan 55 baris konfigurasi YAML, menangkap perubahan lewat LiveStateCache, memanggil handleObjectUpdated, lalu CompareAppState membandingkan seluruh 26 objek manifest sebelum memicu autoSync atau selfHeal.

Pada sisi imperatif, untuk menyingkirkan operator manusia dan menyamai watch ArgoCD, kita harus membangun 834 baris kode Python pemeriksa kustom yang mengawasi allowlist empat sumber daya kontrak lalu menjalankan runbook kubectl.

## 5. Kesetaraan perbandingan watch-only (0:45)

Agar perbandingan tetap setara, empat syarat kita jaga: satu frozen manifest dengan SHA-256 identik, satu read-only observer terpisah (watch stream subdetik ditambah konfirmasi kondisi penuh tiap 1 detik), mekanisme watch pada kedua metode, dan otoritas koreksi yang setara. Kedua metode berjalan bergantian per pasangan dengan urutan acak berdasarkan seed tercatat.

## 6. Desain 100 percobaan + 5 verifikasi webhook (0:45)

Eksperimen utama terdiri atas 100 percobaan pada stack InvenioRDM multi-service (26 objek): 10 percobaan uji evolusi manifest melalui label non-selektor, 10 percobaan rollback referensi image, dan 80 percobaan empat skenario drift terkelola (tag image, ConfigMap, hapus Deployment, dan batas memori). Kita juga menambahkan 5 percobaan verifikasi webhook eksplisit pada rollback GitOps untuk menguji mekanisme sisi Git secara langsung.

## 7. Uji evolusi manifest dan beban perawatan kode (1:05)

Temuan pertama menjawab potensi otomatisasi tanpa manusia. Kita mensimulasikan evolusi manifest sehari-hari: satu label non-selektor, app.kubernetes.io/part-of, tercantum di manifest acuan tetapi belum masuk ke allowlist pemeriksa imperatif.

Hasilnya: ArgoCD memulihkannya 5 dari 5 percobaan dalam median 2,391 detik bermodal 55 baris YAML. Pemeriksa imperatif membiarkannya lolos 0 dari 5, meski kita sudah menulis 834 baris Python. Tentu kode imperatif bisa disunting untuk mengecek label itu, tetapi justru itulah biayanya: setiap kali manifest berkembang, tim harus mengubah, menguji, dan merilis ulang kode pemeriksa, sedangkan GitOps melindunginya otomatis.

## 8. Resident footprint: apakah GitOps overengineering? (0:50)

Lalu seberapa berat beban sumber daya ArgoCD? Karena control plane ArgoCD tetap aktif di latar saat auto-sync ditangguhkan pada percobaan imperatif, yang kita ukur adalah resident footprint absolut untuk menjalankan ArgoCD di klaster tiga node, bukan selisih konsumsi bersih antarpercobaan. Hasilnya: seluruh control plane ArgoCD hanya menempati 0,22 sampai 0,24 core CPU dan 698 sampai 700 MiB RAM. Pemeriksa imperatif luar klaster memang lebih ringan, 26,7 MiB RSS dan 0,010 detik CPU per percobaan, tetapi menuntut perawatan 834 baris kode kustom. Jejak di bawah seperempat inti CPU dan di bawah 1 GiB RAM menunjukkan bahwa GitOps bukan beban sumber daya yang berlebihan bagi stack multi-service.

## 9. Rollback: orkestrasi Sync Waves vs. apply langsung (1:10)

Temuan ketiga muncul di rollback referensi image. Imperatif-watch selesai dalam 1,507 detik, sedangkan GitOps sesi utama memakan 25,574 detik.

Untuk menguji apakah angka itu berasal dari jeda polling Git 30 detik, kita menjalankan 5 pengulangan tambahan dengan mengirim HTTP POST webhook GitHub langsung ke /api/webhook ArgoCD. Webhook diterima HTTP 200 dalam kurang dari 0,1 detik dan CompareAppState selesai hanya dalam 1,7 detik, tanpa jeda polling, tetapi rollback tetap memakan 24,152 detik. Log pengendali membuktikan penyebabnya: sekitar 20 detik berasal dari orkestrasi Sync Waves berurutan (-1 sampai 3) yang memverifikasi kesehatan Namespace, Quota, Secret, layanan data, dan PVC sebelum menyentuh Deployment web, sedangkan imperatif melewati semua gerbang dependensi itu.

## 10. Verifikasi waktu deteksi dan pemulihan (1:15)

Sebagai verifikasi waktu pada empat drift terkelola (80 percobaan), deteksi kedua metode setara di 0,07 sampai 0,13 detik dengan Holm p sama dengan 1,000.

Pada pemulihan, imperatif-watch lebih cepat 0,93 sampai 1,27 detik pada tiga mutasi in-place (Holm p 0,0156), sedangkan hapus Deployment tidak berbeda signifikan (p 0,0684). Selisih sekitar satu detik ini selaras dengan pembedahan kode sumber: runbook imperatif langsung menimpa 1 objek lokal, sementara ArgoCD menjalankan perbandingan penuh 26 objek di CompareAppState.

## 11. Implikasi bagi keputusan adopsi (0:45)

Implikasinya jelas: GitOps bukan overengineering pada stack multi-service. Dengan biaya sumber daya di bawah 0,25 core CPU dan 1 GiB RAM, GitOps menyingkirkan operator manusia sekaligus beban perawatan 834 baris skrip allowlist kustom, sambil memberi cakupan deklaratif penuh dan orkestrasi dependensi Sync Waves sejak awal.

## 12. Batasan studi (0:35)

Temuan ini bersifat eksploratif pada satu stack InvenioRDM, satu klaster RKE2, dan ArgoCD v2.12.0. Kedua metode berjalan bergantian, rollback hanya mengubah metadata tag dengan digest konstan, metrik Prometheus beresolusi 30 detik, dan aspek organisasi seperti jejak audit API server, tinjauan kode, serta kebijakan keamanan tidak diukur.

## 13. Kesimpulan (0:40)

Singkatnya: untuk stack multi-service, keunggulan GitOps bukanlah kecepatan subdetik, melainkan cakupan deklaratif penuh saat manifest berkembang (5/5 vs. 0/5; 55 YAML vs. 834 Python), biaya sumber daya control plane yang moderat (~0,23 core, ~700 MiB), dan disiplin dependensi Sync Waves pada rollback. Terima kasih, saya siap menerima pertanyaan.
