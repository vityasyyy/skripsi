# Script Sidang — 12–13 menit

Target bicara 12 menit 50 detik; sisa 2 menit untuk buffer dan perpindahan slide.

## 1. Judul — 0:25

Selamat pagi. Saya Muhammad Argya Vityasy. Sidang ini melaporkan hasil final perbandingan prosedur imperatif dan GitOps pada satu stack InvenioRDM. Fokusnya mekanisme rekonsiliasi, ketepatan waktu, cakupan, rollback, dan biaya kontrol.

## 2. Apa yang berubah sejak seminar — 1:00

Kritik seminar cukup jelas: perbandingan belum cukup adil, dan ``mengapa'' hasilnya terjadi belum terlihat. Saya menjawabnya dengan rerun watch-only: kedua lengan memakai watch, satu manifest, satu pengamat netral, dan otoritas koreksi yang setara.

Poin Pak Arif saya jawab dengan menata ulang Bab IV: subbab formal, urutan tahap dulu, lalu interpretasi mengapa. Poin Pak Faizal saya jawab dengan membedah operasi GitOps: kedua lengan memang watch, jadi perbedaan yang tersisa adalah cakupan kontrak dan jalur koreksi. Poin saya sendiri: purpose statement, metrik biaya/cakupan/rollback, dan visual mekanisme yang lebih jelas.

## 3. Drift dan dampaknya — 0:50

Drift adalah ketidakcocokan antara desired state dan actual state. Kita menilai kecocokan field, bukan benar-salahnya nilai. Dampaknya nyata: Zhang dan kawan-kawan menemukan 719 cacat konfigurasi pada 2.260 skrip Kubernetes; 533 di antaranya, atau 74,1 persen, berujung crash, operasi salah, atau outage.

## 4. Dua implementasi watch — 1:00

Kedua lengan memakai watch terhadap empat sumber daya kontrak yang sama. GitOps memakai ArgoCD: objek berubah, live state cache menerima pembaruan, handleObjectUpdated, requestAppRefresh, lalu CompareAppState. Kalau kebijakan mengizinkan, hasilnya memicu autoSync atau selfHeal.

Lengan imperatif juga punya watch sendiri, tetapi pemeriksanya proses terpisah di luar klaster. Ia menghitung perbedaan terhadap manifest beku, lalu menjalankan runbook yang menerapkan manifest beku. Tidak ada poll. Jadi yang saya bandingkan bukan watch melawan poll, tetapi dua implementasi watch dengan cakupan dan jalur koreksi yang berbeda.

## 5. Konteks polling penalty — 0:45

Kenapa watch-only? Sesi pendahuluan menjawabnya. Dengan pemeriksa poll 5 detik, selisih deteksi 4,2 sampai 4,3 detik. Ketika pemeriksa dipercepat ke 1 detik, selisihnya menyusut menjadi 0,25 sampai 0,32 detik. Artinya selisih besar itu sebagian besar polling penalty. Sesi pendahuluan hanya konteks, bukan hasil final.

## 6. Watch-only fairness — 0:55

Supaya adil, empat hal disamakan. Satu manifest beku dengan SHA-256 dipakai kedua lengan. Satu pengamat netral membaca watch dan keadaan penuh setiap detik; pengamat mendeteksi ketidakcocokan dan tidak mengoreksi. Kedua lengan memakai watch. Otoritas koreksi setara: keduanya menerapkan manifest beku yang sama. Lengan berselang-seling per pasangan, dan urutan lengan diacak per pasangan dengan benih tercatat.

## 7. Desain 100 sel — 0:45

Matriksnya 100 sel. B sampai E adalah keluarga primer: empat skenario, dua lengan, sepuluh pengulangan, total 80 sel. H rollback: dua lengan, lima pengulangan, 10 sel. I cakupan label: dua lengan, lima pengulangan, 10 sel. Tidak ada lengan poll, tidak ada blok 5 detik, dan tidak ada F/G/A pada rancangan final.

## 8. Hasil deteksi dan pemulihan — 2:00

Dari 100 sel, 95 dianalisis; lima sel I imperatif right-censored. Deteksi praktis setara: median 0,07 sampai 0,13 detik di kedua lengan, dan Holm p sama dengan 1,000. Jadi dengan watch di kedua lengan, tidak ada bukti GitOps mendeteksi lebih cepat.

Pemulihan berbeda. B, C, dan E lebih cepat pada imperatif-watch: median selisih berpasangan minus 1,127, minus 1,115, dan minus 1,227 detik; Holm p 0,0156; Cliff's delta minus 1,00, minus 1,00, dan minus 0,96. D berselisih kecil, minus 0,085 detik, dengan Holm p 0,0684, jadi tidak signifikan. Yang penting: deteksi sama, pemulihan tidak; perbedaannya ada di jalur koreksi, bukan di pemicu.

## 9. Cakupan skenario I — 0:55

I mengubah nilai label non-selektor app.kubernetes.io/part-of pada Deployment web. Label itu ada di manifest beku, tetapi di luar kontrak pemeriksa imperatif. Pengamat memasukkannya; pemeriksa tidak; GitOps memulihkannya. Hasilnya GitOps 5 dari 5 dengan median 2,391 detik, imperatif 0 dari 5. Ini temuan cakupan kontrak, bukan waktu deteksi atau pemulihan primer.

## 10. Rollback skenario H — 0:55

H mengembalikan referensi image ke R1 dengan digest yang sama; perubahan tag tidak mengubah digest. Pull tag-only GHCR diblokir 403, dan cabang per sel disimpan sampai analisis. GitOps membutuhkan median 25,574 detik, rentang 21,9 sampai 28,9; imperatif 1,507 detik, rentang 1,27 sampai 1,53. GitOps menunggu jadwal resync 30 detik. H bukan uji build rusak.

## 11. Biaya kontrol — 1:00

ArgoCD control plane tetap residen di kedua lengan: CPU median 0,2215 sampai 0,2405 core, memori 697,5 sampai 699,9 MiB. Pemeriksa menambahkan sekitar 26,7 MiB dan 0,010 CPU-s per sel. Rekonsiliasi, permintaan API, dan kejadian watch saya laporkan di backup. Prometheus 30 detik, jadi angka ini resolution-limited; sel nol bukan bukti nol kejadian. Karena ArgoCD berjalan di kedua lengan, biaya residen itu merupakan beban dasar bersama, bukan biaya tambahan khusus GitOps. Ini biaya kontrol, bukan TCO.

## 12. Implikasi — 1:00

Implikasinya jujur: GitOps tidak lebih cepat di sini. Deteksi setara; pemulihan B/C/E justru lebih cepat pada imperatif-watch. Keunggulan GitOps yang terukur pada studi ini adalah cakupan deklaratif: I 5/5 versus 0/5. Jejak audit dan alur tinjauan adalah properti mekanisme GitOps, tetapi tidak saya ukur di eksperimen ini. Biayanya residen pada control plane, dan rollback-nya menunggu jadwal resync. Jadi pilihan mode bergantung pada cakupan field yang harus ditegakkan, toleransi RTO, dan biaya kontrol yang siap dibayar, bukan pada klaim kecepatan deteksi.

## 13. Batas — 0:40

Batasnya satu stack, satu klaster, satu ArgoCD v2.12.0. Sembilan puluh lima dari 100 sel dianalisis; lima sel I imperatif right-censored. I hanya satu label; H hanya rollback referensi image dengan digest sama. Biaya hanya biaya kontrol, bukan total biaya kepemilikan. Tidak ada estimasi populasi atau klaim kausal.

## 14. Kesimpulan — 0:40

Kesimpulannya tiga. Pertama, dengan watch di kedua lengan, deteksi setara. Kedua, pemulihan B/C/E lebih cepat pada imperatif-watch dan signifikan setelah Holm; D berselisih kecil dan tidak signifikan. Ketiga, keunggulan GitOps yang terukur adalah cakupan I 5/5 versus 0/5, sementara rollback-nya menunggu jadwal resync dan biaya residennya merupakan beban dasar bersama; audit dan alur tinjauan tidak diukur. Tidak ada peringkat universal. Terima kasih; saya siap menerima pertanyaan.
