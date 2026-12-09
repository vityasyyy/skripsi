# Script Sidang — 12 menit

Target bicara sekitar 12 menit; sisakan 2--3 menit untuk jeda dan perpindahan slide.

## 1. Judul — 0:25

Selamat pagi Bapak/Ibu penguji. Saya Muhammad Argya Vityasy. Hari ini saya mempresentasikan skripsi mengenai perbandingan terkontrol antara prosedur imperatif berbasis kubectl dan GitOps berbasis ArgoCD dalam menghadapi penyimpangan konfigurasi pada klaster Kubernetes.

## 2. Drift dan pertanyaan penelitian — 0:55

Masalah dasarnya adalah configuration drift, yaitu saat kondisi aktual di klaster menyimpang dari deklarasi acuan. Dampaknya nyata: studi Zhang dan kawan-kawan mencatat 533 dari 719 cacat konfigurasi Kubernetes, atau 74,1 persen, berujung crash, operasi salah, atau outage.

Pertanyaan utama skripsi ini sederhana: apakah GitOps benar-benar lebih unggul daripada pengelolaan imperatif kubectl, seberapa besar selisihnya, dan pada dimensi mana keunggulan itu muncul?

## 3. Mengapa perbandingan sering bias — 0:55

Menjawab pertanyaan itu secara adil tidak mudah. Kalau kita membandingkan operator manusia atau skrip poll berkala dengan agen GitOps yang memakai watch, hasilnya otomatis memihak GitOps.

Pengujian pendahuluan membuktikan hal itu. Saat pemeriksa imperatif memeriksa setiap 5 detik, selisih deteksinya 4,2 sampai 4,3 detik. Begitu intervalnya dipercepat ke 1 detik, selisihnya langsung menyusut menjadi 0,25 sampai 0,32 detik. Sebagian besar selisih itu hanyalah polling penalty. Karena itu, agar eksperimen adil, kita mengotomasi metode imperatif dengan watch sendiri—bukan operator manusia dan bukan poll berkala.

## 4. Dua implementasi watch — 1:00

Kedua metode kini sama-sama bereaksi lewat watch terhadap empat sumber daya kontrak yang sama. Pada GitOps, ArgoCD v2.12.0 menerima pembaruan objek di liveStateCache, memanggil handleObjectUpdated dan requestAppRefresh, lalu CompareAppState memicu autoSync atau selfHeal.

Pada metode imperatif, pemeriksa mandiri di luar klaster juga berlangganan watch, menghitung perbedaan terhadap manifest acuan, lalu menjalankan runbook kubectl. Jadi yang kita bandingkan adalah dua implementasi watch dengan cakupan kontrak dan jalur koreksi yang berbeda.

## 5. Kesetaraan perbandingan watch-only — 0:55

Untuk memastikan tidak ada manipulasi atau bias pembanding, empat syarat disamakan. Pertama, satu manifest acuan dengan SHA-256 identik dipakai kedua metode. Kedua, satu pengamat netral baca-saja membaca watch dan kondisi penuh setiap detik tanpa ikut mengoreksi. Ketiga, kedua metode memakai watch. Keempat, keduanya punya otoritas koreksi yang setara. Kedua metode berjalan bergantian per pasangan skenario-pengulangan dengan urutan acak berdasarkan seed yang dicatat.

## 6. Desain 100 percobaan — 0:45

Eksperimen terdiri atas 100 percobaan pada satu stack InvenioRDM. Delapan puluh percobaan untuk empat skenario drift terkelola B sampai E (masing-masing 10 pengulangan per metode), 10 percobaan untuk rollback referensi image H, dan 10 percobaan untuk uji cakupan label non-selektor I. Horizon pengamatan 300 detik dengan jeda antarpercobaan 60 detik.

## 7. Deteksi setara; pemulihan imperatif lebih cepat — 2:00

Dari 100 percobaan, 95 dianalisis penuh dan lima percobaan imperatif pada skenario I berakhir tersensor kanan.

Pada waktu deteksi, kedua metode sama cepat: median 0,07 sampai 0,13 detik, dengan Holm p sama dengan 1,000 di keempat skenario. Begitu pemicu watch disetarakan, keunggulan kecepatan deteksi GitOps menghilang.

Pada waktu pemulihan, metode imperatif-watch justru lebih cepat secara signifikan pada mutasi in-place B, C, dan E—selisih median berpasangan minus 1,13, minus 1,12, dan minus 1,23 detik (Holm p 0,0156; Cliff's delta minus 0,96 sampai minus 1,00)—karena runbook langsung menerapkan manifest tanpa antrean perbandingan penuh. Pada penghapusan Deployment D, selisihnya kecil, minus 0,085 detik, dan tidak signifikan (Holm p 0,0684).

## 8. Cakupan deklaratif: skenario I — 0:50

Keunggulan GitOps baru terlihat jelas di skenario I. Kita mengubah label non-selektor app.kubernetes.io/part-of yang ada di manifest acuan tetapi berada di luar daftar kontrak pemeriksa imperatif. Hasilnya: GitOps memulihkan 5 dari 5 percobaan dengan median 2,391 detik, sedangkan metode imperatif 0 dari 5 (tersensor kanan). Ini menunjukkan keunggulan cakupan deklaratif penuh GitOps.

## 9. Rollback: skenario H — 0:50

Pada skenario rollback H, kita mengembalikan referensi image ke R1 dengan digest yang sama. Metode imperatif menerapkan R1 langsung dalam median 1,507 detik, sedangkan GitOps memerlukan median 25,574 detik karena perubahan di repositori Git menunggu siklus resync berkala 30 detik.

## 10. Biaya komponen kontrol — 0:55

Untuk biaya komponen kontrol, control plane ArgoCD tetap aktif di latar pada kedua metode dengan CPU median 0,2215 sampai 0,2405 core dan memori 697,5 sampai 699,9 MiB—jadi ini beban latar bersama, bukan biaya tambahan khusus GitOps. Pemeriksa imperatif menambah sekitar 26,7 MiB RSS dan 0,010 detik CPU per percobaan. Pengukuran Prometheus beresolusi 30 detik, dan ini hanya biaya komponen kontrol, bukan total biaya kepemilikan atau jam kerja operator.

## 11. Implikasi bagi keputusan adopsi — 0:55

Implikasinya lugas: jangan memilih GitOps karena asumsi deteksi atau pemulihan yang lebih cepat. Keunggulan GitOps yang benar-benar terukur di sini adalah cakupan deklaratif penuh terhadap manifest. Di sisi lain, tim perlu memperhitungkan jeda rollback yang mengikuti siklus resync serta beban residen control plane.

## 12. Batasan studi — 0:40

Hasil ini eksploratif untuk satu stack InvenioRDM, satu klaster, dan ArgoCD v2.12.0. Kedua metode berjalan bergantian sehingga efek periode tidak terpisah penuh. Pengamat beresolusi satu detik, biaya hanya mencakup komponen kontrol, dan aspek seperti jejak audit, alur tinjauan, serta kebijakan keamanan tidak diukur.

## 13. Kesimpulan — 0:40

Sebagai kesimpulan: pertama, dengan watch yang setara, deteksi kedua metode sama cepat. Kedua, pemulihan B, C, dan E justru lebih cepat pada imperatif-watch. Ketiga, keunggulan terukur GitOps ada pada cakupan deklaratif penuh (skenario I: 5/5 berbanding 0/5), dengan trade-off waktu rollback yang menunggu resync dan beban residen control plane. Terima kasih; saya siap menerima pertanyaan. *(Jika ditanya daftar perbaikan dari seminar, buka Backup B1 dan B2.)*
