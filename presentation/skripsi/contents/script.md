# Script

## 1. Judul

Selamat pagi. Saya Muhammad Argya Vityasy. Hari ini saya mempresentasikan rancangan dan hasil penelitian tentang perbandingan terkontrol prosedur imperatif dan GitOps dalam menghadapi penyimpangan konfigurasi pada klaster Kubernetes. Fokus presentasi ini adalah mekanisme rekonsiliasi, ketepatan waktu, dan biaya kontrol. Batch final sudah selesai; hasil deskriptifnya saya laporkan, sedangkan uji inferensial dan nilai biaya tabel yang tepat masih TBD.

## 2. Configuration drift

Saya mulai dari definisinya. Klaster Kubernetes punya dua keadaan: desired state dan actual state. Desired state adalah deklarasi acuan; actual state adalah keadaan objek yang benar-benar ada di klaster. Configuration drift terjadi ketika keduanya berbeda.

Contohnya di slide ini. Deklarasi menulis image web:v1, tetapi di klaster image-nya sudah web:v2 karena ada perubahan manual. Field lain masih sama. Kita menilai kecocokan field, bukan benar-salahnya nilai. Jadi yang kita periksa: apakah field di klaster masih cocok dengan deklarasi?

## 3. Dampak drift

Kenapa ini penting? Zhang dan kawan-kawan menemukan 719 cacat konfigurasi pada 2.260 skrip Kubernetes. 533 di antaranya, atau 74,1 persen, berujung crash, operasi yang salah, atau outage. Masalah konfigurasi tidak berhenti di kerapian berkas; dampaknya sampai ke keandalan layanan.

## 4. Dua implementasi watch

Ada dua lengan yang saya bandingkan, dan keduanya memakai watch. Lengan GitOps memakai ArgoCD: objek berubah, live state cache menerima pembaruan, application controller memanggil handleObjectUpdated, lalu requestAppRefresh, processAppRefreshQueueItem, dan CompareAppState. Kalau kebijakan mengizinkan, hasilnya memicu autoSync atau selfHeal.

Lengan imperatif juga memakai watch, tetapi pemeriksanya proses terpisah di luar klaster. Pemeriksa berlangganan perubahan pada empat sumber daya kontrak, menghitung perbedaan terhadap manifest beku, lalu menjalankan runbook yang menerapkan manifest beku. Tidak ada poll pada lengan ini. Pemeriksa terpisah dari pengamat dan tidak menerima identitas skenario.

Jadi perbedaan yang saya uji bukan watch melawan poll, tetapi cakupan kontrak dan jalur koreksi antara dua implementasi watch. Nilai timeout.reconciliation 30 detik pada ArgoCD adalah fallback periodik, bukan satu-satunya pemicu.

## 5. Konteks polling penalty

Kenapa desainnya watch-only? Batch pendahuluan memberi jawabannya. Pada batch itu, lengan imperatif memakai pemeriksa poll 5 detik dan pencatat 1 detik. Selisih deteksi 4,2 sampai 4,3 detik. Ketika pemeriksa dipercepat ke 1 detik, selisihnya menyusut menjadi 0,25 sampai 0,32 detik.

Artinya sebagian besar selisih besar itu berasal dari polling penalty, bukan dari mekanisme rekonsiliasi. Batch pendahuluan tetap saya laporkan sebagai konteks, bukan hasil final. Rancangan final menghapus lengan poll dan memberi watch kepada kedua lengan.

## 6. Watch-only fairness

Supaya perbandingannya setara, ada tiga hal yang saya samakan. Pertama, satu manifest beku dengan SHA-256 dipakai kedua lengan. GitOps memakainya di Git; imperatif memakai salinan baca-saja dengan byte yang sama. Kedua, satu pengamat netral membaca watch dan keadaan penuh setiap satu detik. Pengamat mendeteksi ketidakcocokan, tidak menulis ke klaster, dan tidak mengoreksi. Ketiga, otoritas koreksi setara: kedua lengan menerapkan manifest beku yang sama untuk sumber daya yang terkena.

Kedua lengan berselang-seling dalam setiap pasangan skenario-pengulangan. Urutan lengan diacak per pasangan dengan benih yang dicatat. Yang tetap berbeda adalah cakupan kontrak dan jalur koreksi. Itu memang objek penelitian.

## 7. Desain 100 sel

Matriksnya 100 sel. B sampai E adalah keluarga primer: empat skenario, dua lengan, sepuluh pengulangan, total 80 sel. H adalah rollback referensi image: dua lengan, lima pengulangan, total 10 sel. I adalah cakupan label non-selektor: dua lengan, lima pengulangan, total 10 sel.

Tidak ada lengan poll, tidak ada blok sensitivitas 5 detik, dan tidak ada skenario F, G, atau A pada rancangan final. F, G, dan A tetap ada di data pendahuluan sebagai konteks, bukan hasil final.

## 8. Hasil utama

Batch final selesai. Dari 100 sel, 95 dianalisis; lima sel I imperatif right-censored. Deteksi praktis setara: GitOps 0,107 sampai 0,110 detik, imperatif 0,100 sampai 0,125 detik. Pemulihan imperatif lebih cepat di B, C, dan E: selisih berpasangan minus 1,101, minus 0,932, dan minus 1,272 detik. D hampir sama, minus 0,087 detik. Uji inferensial dan ukuran efek masih TBD.

## 9. Cakupan skenario I

Skenario I mengubah nilai label app.kubernetes.io/part-of pada Deployment web. Label itu ada di manifest beku tetapi di luar kontrak pemeriksa. Pengamat memasukkannya untuk I; pemeriksa imperatif tidak; GitOps memulihkannya.

GitOps mengembalikan label 5 dari 5 sel dengan median 2,391 detik; lengan imperatif 0 dari 5. Keberhasilan dan waktu cakupan dilaporkan terpisah dari waktu primer. Jadi hasil I adalah temuan cakupan kontrak, bukan keunggulan waktu universal.

## 10. Rollback skenario H

Rollback diukur terpisah dari pemulihan drift. H mengembalikan referensi image ke R1 dengan digest yang sama; perubahan tag tidak mengubah digest. Pull tag-only GHCR diblokir 403, dan cabang per sel disimpan sampai analisis. Nilai bad_image_equals_good true; H bukan uji build rusak.

GitOps mengembalikan Git ke R1 lalu ArgoCD merekonsiliasi; imperatif menjalankan runbook yang menerapkan R1 dari salinan beku. Median GitOps 25,574 detik, imperatif 1,507 detik; selisihnya minus 24,067 detik. GitOps menunggu resync 30 detik. Yang dicatat adalah waktu rollback, keberhasilan, dan ada tidaknya intervensi manusia.

## 11. Biaya kontrol

Biaya yang saya ukur adalah CPU dan memori residen komponen kontrol: control plane ArgoCD untuk GitOps, dan pemeriksa serta runbook untuk imperatif. Pengamat tidak dihitung sebagai biaya lengan. Saya juga mencatat jumlah dan durasi rekonsiliasi, permintaan API, dan kejadian watch.

Indikasinya, control plane ArgoCD memakai sekitar 0,22 core dan 730 MB; proses pemeriksa sekitar 28 MB dengan sekitar 0,01 CPU-s per sel. Nilai tabel yang tepat masih TBD karena metrik diambil dari Prometheus dengan resolusi 30 detik. Hosting Git, CI, penyimpanan, observabilitas, lisensi, dan waktu orang tidak diukur. Ini biaya kontrol, bukan total biaya kepemilikan.

## 12. Peta kapabilitas

Peta ini memisahkan empat kapabilitas. Rollback akan diukur lewat H. Jejak audit dijelaskan secara mekanisme lewat riwayat Git, event ArgoCD, dan audit API, tetapi tidak diukur. Alur tinjauan juga dijelaskan secara mekanisme, tidak diukur. Kebijakan keamanan diasumsikan dari literatur, tidak diukur.

Jadi hanya rollback yang punya status terukur. Audit, tinjauan, dan keamanan tidak boleh saya sajikan sebagai temuan.

## 13. Batas

Batasnya jelas. Satu stack InvenioRDM pada satu klaster dengan satu ArgoCD v2.12.0. Lengan berselang-seling, dan urutannya diacak per pasangan dengan benih tercatat; efek periode tetap tidak terpisah sepenuhnya. Pengamat satu detik membatasi ketepatan waktu. Sinyal ArgoCD dan sinyal pemeriksa tidak identik secara semantik. Biaya hanya biaya kontrol. I hanya cakupan satu label; H hanya rollback referensi image. Hasil deskriptif batch final sudah ada; uji inferensial dan nilai biaya tabel tetap TBD.

## 14. Kesimpulan rancangan

Sebelum angka batch final ada, ada tiga hal yang sudah dapat dipertanggungjawabkan. Pertama, perbandingan mekanisme memerlukan manifest, pengamat, mekanisme watch, dan otoritas koreksi yang disamakan. Kedua, kedua lengan memakai watch, sehingga polling penalty dihapus dan perbedaan tersisa adalah cakupan serta jalur koreksi. Ketiga, deteksi, pemulihan, cakupan, dan rollback adalah peristiwa berbeda; biaya kontrol juga dimensi terpisah.

Hasil deskriptifnya: deteksi 0,07 sampai 0,13 detik dan praktis setara; pemulihan imperatif lebih cepat di B/C/E; GitOps menang cakupan I 5/5 versus 0/5; rollback GitOps 25,574 detik versus imperatif 1,507 detik; biaya residen ArgoCD lebih besar. Uji inferensial dan nilai biaya tabel tetap TBD. Tidak ada peringkat universal antara kedua lengan. Terima kasih, saya siap menerima pertanyaan.
