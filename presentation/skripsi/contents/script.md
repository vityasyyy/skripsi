# Script Sidang — 12 menit

Target bicara sekitar 12 menit; sisakan 2--3 menit untuk jeda dan perpindahan slide.

## 1. Judul — 0:25

Selamat pagi Bapak/Ibu penguji. Saya Muhammad Argya Vityasy. Hari ini saya mempresentasikan skripsi mengenai perbandingan terkontrol antara prosedur imperatif berbasis kubectl dan GitOps berbasis ArgoCD dalam menghadapi penyimpangan konfigurasi pada klaster Kubernetes.

## 2. Drift dan pertanyaan penelitian — 0:50

Masalah dasarnya adalah configuration drift, saat kondisi aktual di klaster menyimpang dari deklarasi acuan. Dampaknya serius: studi Zhang dan kawan-kawan mencatat 533 dari 719 cacat konfigurasi Kubernetes—74,1 persen—berujung crash, operasi keliru, atau outage.

Pertanyaan utama kita sederhana: ketika faktor operator manusia disingkirkan dan pemicu deteksi disetarakan, di dimensi mana keunggulan GitOps benar-benar muncul, dan berapa biaya rekayasa untuk menirunya secara imperatif?

## 3. Mengapa perbandingan sering bias — 0:50

Perbandingan di lapangan sering berat sebelah karena membandingkan operator manusia atau skrip poll berkala dengan agen GitOps berbasis watch.

Pengujian pendahuluan kita membuktikan efeknya. Saat pemeriksa imperatif memeriksa tiap 5 detik, selisih deteksinya 4,2 sampai 4,3 detik. Begitu intervalnya dipercepat ke 1 detik, selisihnya langsung turun ke 0,25 sampai 0,32 detik. Jadi sebagian besar selisih lama hanyalah polling penalty. Karena itu, pada eksperimen utama kita mengotomasi metode imperatif dengan watch sendiri.

## 4. Dua implementasi watch — 1:00

Kini kedua metode sama-sama bereaksi lewat watch. Pada GitOps, ArgoCD v2.12.0—cukup dengan 55 baris konfigurasi YAML—menangkap perubahan lewat LiveStateCache, memanggil handleObjectUpdated, lalu CompareAppState membandingkan seluruh 26 objek manifest sebelum memicu autoSync atau selfHeal.

Pada sisi imperatif, untuk menyingkirkan operator manusia dan menyamai watch ArgoCD, kita harus membangun 834 baris kode Python pemeriksa kustom yang mengawasi daftar putih empat sumber daya kontrak lalu menjalankan runbook kubectl.

## 5. Kesetaraan perbandingan watch-only — 0:45

Agar eksperimen bebas bias, empat syarat kita samakan: satu manifest beku dengan SHA-256 identik, satu pengamat netral baca-saja (aliran watch subdetik ditambah konfirmasi kondisi penuh tiap 1 detik), mekanisme watch pada kedua metode, dan otoritas koreksi yang setara. Kedua metode berjalan bergantian per pasangan dengan urutan acak ber-seed.

## 6. Desain 100 percobaan + 5 verifikasi webhook — 0:45

Eksperimen utama terdiri atas 100 percobaan pada stack InvenioRDM multi-service: 80 percobaan untuk empat skenario drift terkelola (tag image, ConfigMap, hapus Deployment, dan batas memori), 10 percobaan rollback referensi image, dan 10 percobaan uji cakupan label non-selektor. Kita juga menambahkan 5 percobaan verifikasi webhook eksplisit pada rollback GitOps untuk menguji penyebab latensi sisi Git secara langsung.

## 7. Deteksi setara; pemulihan ~1 detik lebih cepat di imperatif — 1:45

Dari 100 percobaan utama, 95 teramati penuh dan 5 percobaan label imperatif berakhir tersensor kanan.

Pada deteksi, kedua metode sama cepat: median 0,07 sampai 0,13 detik dengan Holm p sama dengan 1,000.

Pada pemulihan, imperatif-watch unggul sekitar 0,93 sampai 1,27 detik pada tiga mutasi in-place (Holm p 0,0156), sedangkan hapus Deployment tidak berbeda signifikan (p 0,0684). Kenapa imperatif bisa 1 detik lebih cepat? Karena runbook mengambil jalan pintas: langsung menimpa 1 objek dari salinan lokal, sementara ArgoCD merender manifest dan membandingkan penuh seluruh 26 objek.

## 8. Cakupan deklaratif dan beban perawatan kode — 0:55

Konsekuensi jalan pintas itu langsung terlihat saat kita mengubah satu label non-selektor, app.kubernetes.io/part-of, yang ada di manifest acuan tetapi tidak masuk daftar putih pemeriksa imperatif.

ArgoCD memulihkannya 5 dari 5 percobaan dalam median 2,391 detik hanya bermodal 55 baris YAML. Imperatif-watch gagal total, 0 dari 5, meski kita sudah menulis 834 baris Python. Setiap kali tim menambah field baru di manifest, kode allowlist imperatif harus ikut diperbarui, sementara GitOps melindunginya otomatis.

## 9. Rollback: orkestrasi Sync Waves vs. apply langsung — 1:05

Temuan paling menarik muncul di rollback referensi image. Imperatif-watch selesai dalam 1,507 detik, sedangkan GitOps sesi utama memakan 25,574 detik. Awalnya kita mengira angka itu akibat menunggu siklus resync 30 detik.

Untuk membuktikannya, kita menjalankan 5 pengulangan tambahan dengan mengirim HTTP POST webhook GitHub langsung ke /api/webhook ArgoCD. Hasilnya: webhook diterima HTTP 200 dalam kurang dari 0,1 detik dan CompareAppState selesai hanya dalam 1,7 detik—nol jeda polling—tetapi rollback tetap memakan 24,152 detik. Log pengendali membuktikan penyebabnya: ~20 detik berasal dari orkestrasi Sync Waves berurutan (-1 sampai 3) yang memverifikasi kesehatan Namespace, Quota, Secret, layanan data, dan PVC sebelum menyentuh Deployment web, sedangkan imperatif melewati semua gerbang dependensi itu.

## 10. Biaya komponen kontrol — 0:45

Di sisi sumber daya, control plane ArgoCD tetap aktif sebagai beban latar bersama di kedua metode dengan CPU median 0,22 sampai 0,24 core dan memori sekitar 700 MiB. Pemeriksa imperatif menambah sekitar 26,7 MiB RSS dan 0,010 detik CPU per percobaan. Ini murni biaya komponen kontrol dengan resolusi Prometheus 30 detik, bukan total biaya kepemilikan.

## 11. Implikasi bagi keputusan adopsi — 0:45

Implikasinya jelas: jangan memilih GitOps karena asumsi kecepatan subdetik. Keunggulan GitOps adalah meniadakan operator manusia sekaligus meniadakan perawatan 834 baris daemon daftar putih kustom, sambil memberi cakupan deklaratif penuh dan orkestrasi dependensi Sync Waves sejak awal.

## 12. Batasan studi — 0:35

Temuan ini bersifat eksploratif pada satu stack InvenioRDM, satu klaster RKE2, dan ArgoCD v2.12.0. Kedua metode berjalan bergantian, rollback hanya mengubah metadata tag dengan digest konstan, dan aspek organisasi seperti jejak audit API server, tinjauan kode, serta kebijakan keamanan tidak diukur.

## 13. Kesimpulan — 0:40

Singkatnya: deteksi kedua metode sama cepat; keunggulan 1 detik imperatif pada pemulihan adalah harga jalan pintas yang langsung gagal 0/5 pada label di luar daftar putih; dan jeda ~24--25 detik rollback GitOps adalah biaya orkestrasi Sync Waves lintas 26 objek, bukan sekadar polling. Jadi nilai utama GitOps adalah cakupan deklaratif penuh dan disiplin dependensi tanpa perawatan skrip kustom. Terima kasih, saya siap menerima pertanyaan.
