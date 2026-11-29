# Script

## 1. Judul

Selamat pagi. Saya Muhammad Argya Vityasy. Hari ini saya membandingkan dua cara menjaga konfigurasi klaster Kubernetes: prosedur imperatif otomatis dan GitOps. Studinya satu kasus, InvenioRDM, dengan tujuh skenario drift. Pertanyaannya sederhana: kalau interval pemeriksaan disamakan, apakah selisihnya bertahan?

## 2. Drift

Bayangkan dapur dan resep. Resep bilang satu sendok garam; dapur memakai dua. Dapurnya berubah, resepnya tidak. Di klaster, resep itu deklarasi di Git, dapur itu keadaan aktual. Drift adalah selisih antara keduanya. Kita tidak menilai resepnya benar atau salah; kita hanya melihat apakah dapur masih mengikuti resep.

## 3. Kenapa penting

Kenapa ini penting? Studi Zhang dan kawan-kawan mencatat 719 cacat konfigurasi di 2.260 skrip Kubernetes. 533 di antaranya, atau 74,1 persen, berujung crash, operasi yang salah, atau outage. Jadi ini bukan cacat kosmetik. Cacat konfigurasi bisa menghentikan layanan.

## 4. Dua cara

Ada dua cara menjaga dapur tetap sesuai resep. GitOps seperti termostat: pengendali membaca keadaan, membandingkan dengan deklarasi, lalu menyelaraskan. Prosedur imperatif seperti penjaga malam dengan checklist: pemeriksa otomatis membaca daftar field, mencocokkan, lalu menjalankan runbook. Dua-duanya otomatis. Yang berbeda: seberapa sering mereka melihat, dan apa yang mereka lihat.

## 5. Dua-duanya otomatis

Jadi ini bukan manusia lawan mesin. Kedua prosedur berjalan sendiri. Perbedaannya ada di tiga hal: interval pemeriksaan, cakupan field, dan jalur pemulihan. GitOps menyelaraskan ke deklarasi; prosedur imperatif menjalankan langkah yang sudah ditulis. Kita akan mengukur waktu deteksi dan pemulihan, lalu membaca peran interval, cakupan, dan jalur koreksi, bukan menganggap salah satu lebih pintar.

## 6. Perbandingan yang sudah ada

Perbandingan sudah ada. Shrestha dan Ali membandingkan GitOps dengan Ansible. Kagganti Nataraja menguji di Minikube satu node. Matubber mengevaluasi GitOps dengan pembanding semi-otomatis. Yang belum: memisahkan deteksi dan pemulihan, mengontrol interval pemeriksaan, dan memakai workload multi-service nyata. Di situ kita masuk.

## 7. Pertanyaannya

Pertanyaannya: kalau interval pemeriksaan disamakan, apakah selisihnya bertahan? Ini pertanyaan yang adil. Kalau GitOps memang lebih cepat karena cara kerjanya, selisihnya harus tetap ada saat stopwatch kedua prosedur disetel sama. Kalau selisihnya hilang, berarti sebelumnya kita mengukur stopwatch, bukan merek.

## 8. Desain

Desainnya satu stack InvenioRDM, dua mode berurutan. Deklarasinya sama. Mode GitOps memakai ArgoCD aktif. Setelah itu kita reset, lalu mode imperatif dengan ArgoCD ditangguhkan dan pemeriksa lima detik menjalankan runbook. Bukan dua deployment; satu stack dipakai bergantian. Urutannya diundi sekali, jadi efek periode tidak sepenuhnya terpisah. Itu batas yang kita akui.

## 9. Skenario

Tujuh skenario. B sampai E adalah keluarga uji: tag image, ConfigMap, Deployment dihapus, dan limit memori. A adalah kontrol HPA: replika diturunkan, tapi HPA memiliki field itu, jadi bukan hasil efikasi. F adalah catatan protokol: targetPort Service diubah. G adalah batas cakupan field: anotasi SealedSecret. A, F, G tidak masuk keluarga B sampai E.

## 10. Satu percobaan

Satu percobaan: gerbang kesiapan, injeksi satu field, pengamatan tiap detik, konfirmasi pemulihan, reset, lalu jeda 60 detik. Tujuh skenario, dua mode, lima belas pengulangan: 210 sel. Seratus empat puluh sel untuk waktu, tujuh puluh untuk pemeriksaan kecocokan. Tidak ada jeda buatan untuk menunggu manusia.

## 11. Yang diukur

Yang kita ukur: t0 sebelum injeksi, td saat drift pertama terlihat, te saat field yang salah ketahuan, dan tr saat semua field cocok lagi. Deteksi adalah td minus t0; pemulihan adalah tr minus t0. Kesehatan layanan hanya pemeriksaan pengaman, bukan metrik. Kalau layanan sehat tapi field belum cocok, itu belum pulih.

## 12. Hasil 1

Hasil pertama: pada interval lima detik, GitOps terlihat sekitar satu detik, prosedur imperatif sekitar lima koma dua detik. Selisihnya 4,2 sampai 4,3 detik. Angka ini yang membuat GitOps terlihat jauh lebih cepat. Tapi ingat, pemeriksa imperatif baru membaca setiap lima detik.

## 13. Hasil 2

Sekarang stopwatch-nya kita samakan. Pemeriksa dan pencatat sama-sama satu detik. Selisihnya tinggal 0,25 sampai 0,32 detik. Jadi deteksi mengikuti interval pengamatan; sisa 0,25–0,32 detik belum dipisahkan. Ini bukan berarti GitOps tidak cepat; ini berarti kecepatan yang kita lihat sebelumnya sebagian besar berasal dari jadwal pembacaan.

## 14. Hasil 3

Pemulihan tidak mengikuti pola yang sama. Pada interval satu detik, B dan E hampir seri. C lebih cepat pada prosedur imperatif, sekitar satu koma satu detik. D lebih cepat pada GitOps, sekitar satu detik. Jadi pemulihan bergantung jalur: apakah objek dibuat ulang atau field ditambal. Kita sebut ini interpretasi, bukan mekanisme yang sudah diukur.

## 15. Hasil 4

Skenario G menunjukkan batas lain. Anotasi SealedSecret tidak kembali dalam lima menit pada mode GitOps, walaupun ArgoCD melaporkan Synced. Skor kecocokan tetap 75, dan lima belas pengamatan berhenti sebelum peristiwa. Prosedur imperatif mengembalikannya sekitar 5,7 detik. Artinya Synced bukan berarti semua field cocok. Rekonsiliasi hanya menjaga field yang benar-benar tercakup pengendali. Kita tidak menyimpulkan penyebabnya; cakupan diff dan client-side apply hanya penjelasan yang paling mungkin, belum diukur.

## 16. Implikasi

Jadi sebelum memilih, cek tiga hal. Seberapa sering keadaan dicek? Field mana yang benar-benar dijaga? Siapa yang memperbaiki, dan seberapa cepat? GitOps layak dipertimbangkan kalau kita butuh jejak audit dan tinjauan perubahan. Tapi jangan membeli paradigma hanya karena kecepatan; kecepatannya bisa jadi stopwatch.

## 17. Batas dan kesimpulan

Tiga hal yang kita bawa pulang. Deteksi itu stopwatch. Pemulihan itu jalur. Cakupan field itu batas. Batas penelitian: satu stack, mode berurutan, pemulihan berarti kecocokan field bukan kesehatan layanan, dan penyebab G belum dipastikan. Terima kasih; saya siap menerima pertanyaan.
