# Script

## 1. Judul

Selamat pagi. Saya Muhammad Argya Vityasy. Hari ini saya mempresentasikan hasil penelitian tentang perbandingan prosedur imperatif dan GitOps dalam menghadapi penyimpangan konfigurasi pada klaster Kubernetes. Studinya memakai satu stack InvenioRDM dan tujuh skenario drift. Pertanyaan utamanya: kalau interval pemeriksaan disamakan, apakah selisih waktu antara kedua prosedur masih bertahan?

## 2. Configuration drift

Saya mulai dari definisinya. Klaster Kubernetes punya dua keadaan: desired state dan actual state. Desired state adalah manifest yang kita simpan di Git. Actual state adalah keadaan objek yang benar-benar ada di klaster. Configuration drift terjadi ketika keduanya berbeda.

Contohnya di slide ini. Manifest menulis image web:v1, tetapi di klaster image-nya sudah web:v2 karena ada perubahan manual. Field lain masih sama. Kita tidak menilai apakah manifest-nya benar; kita hanya memeriksa apakah field di klaster masih cocok dengan manifest.

## 3. Dampak drift

Kenapa ini penting? Zhang dan kawan-kawan menemukan 719 cacat konfigurasi pada 2.260 skrip Kubernetes. 533 di antaranya, atau 74,1 persen, berujung crash, operasi yang salah, atau outage. Artinya, masalah konfigurasi bukan hanya soal kerapian berkas; dampaknya sampai ke keandalan layanan.

## 4. Dua mekanisme

Ada dua mekanisme yang kita bandingkan. Yang pertama GitOps. ArgoCD menjalankan reconciliation loop: ia membandingkan desired state di Git dengan actual state di klaster, lalu melakukan sync atau self-heal. Pemicunya bisa event, bisa periodik. Yang dibandingkan adalah field yang dilacak ArgoCD.

Yang kedua prosedur imperatif. Deklarasinya dibekukan, lalu sebuah pemeriksa membaca kontrak field setiap lima detik dan menghitung diff. Kalau ada beda, runbook kubectl menjalankan patch atau apply ke Kubernetes API. Keduanya otomatis; tidak ada operator manusia yang menunggu di depan layar.

Tabel di bawah merangkum tiga perbedaan: pemicu, cakupan field, dan cara koreksi. Ini yang akan kita ukur, bukan sekadar memilih salah satu paradigma.

## 5. Perbandingan sebelumnya

Perbandingan seperti ini sudah pernah dilakukan. Shrestha dan Ali membandingkan GitOps dengan Ansible dan melihat induksi, deteksi, serta pemulihan. Kagganti Nataraja menguji di Minikube satu node. Matubber mengevaluasi GitOps dengan pembanding semi-otomatis.

Yang belum dilakukan: memisahkan waktu deteksi dan pemulihan, mengontrol interval pemeriksaan, dan memakai workload multi-service yang nyata. Tiga hal itu yang penelitian ini coba isi.

## 6. Pertanyaan penelitian

Pertanyaannya: kalau interval pemeriksaan disamakan, apakah selisihnya bertahan?

Ini perlu diuji karena prosedur imperatif baru membaca keadaan setiap lima detik. Sebagian selisih waktu bisa berasal dari jadwal pembacaan itu, bukan dari cara kerja GitOps. Karena itu saya menjalankan batch utama dengan pemeriksa lima detik, lalu batch tindak lanjut dengan pemeriksa dan pencatat satu detik.

## 7. Desain eksperimen

Desainnya satu stack InvenioRDM, dua mode yang dijalankan berurutan. Deklarasinya sama untuk kedua mode. Mode GitOps memakai ArgoCD aktif. Setelah itu stack di-reset ke kondisi awal dan diberi jeda 60 detik, lalu mode imperatif dijalankan dengan ArgoCD dijeda dan pemeriksa lima detik.

Jumlahnya 210 sel: tujuh skenario, dua mode, lima belas pengulangan. 140 sel untuk pengukuran waktu dan 70 sel untuk pemeriksaan kecocokan. Karena mode dijalankan berurutan, efek periode tidak sepenuhnya terpisah; itu salah satu batas yang saya akui.

## 8. Tujuh skenario

Skenarionya tujuh. B sampai E adalah keluarga uji: mengganti tag image, mengubah ConfigMap, menghapus Deployment, dan mengubah limit memori. Keempatnya diuji secara formal dan masuk keluarga B–E.

A adalah kontrol HPA: replika web diturunkan, tetapi HPA aktif di kedua mode dan memiliki field replika. Jadi A bukan hasil efikasi; ia memastikan pemulihan bukan berasal dari HPA. F adalah catatan protokol: targetPort Service diubah, dan definisinya berubah sebelum koleksi. G adalah batas cakupan field: anotasi pada SealedSecret. A, F, dan G berada di luar keluarga uji.

## 9. Yang diukur

Untuk setiap percobaan, kita mencatat empat titik. t0 tepat sebelum perintah injeksi. td adalah pembacaan pertama yang selesai dan memenuhi sinyal drift. te adalah evaluasi field pertama yang mengidentifikasi resource dan field yang salah. tr adalah observasi pertama saat inventaris dan semua field yang dicek cocok, dikonfirmasi oleh observasi berikutnya.

Deteksi adalah td minus t0. Pemulihan adalah tr minus t0. Pemulihan di sini berarti kecocokan field, bukan kesehatan layanan. Kesehatan layanan hanya dipakai sebagai gerbang keselamatan sebelum injeksi dan setelah pemulihan. Pada mode imperatif, te sama dengan td karena pemeriksa yang sama menghitung diff dan mengidentifikasi field.

## 10. Deteksi pada interval 5 detik

Hasil pertama, interval lima detik. GitOps mendeteksi sekitar 0,96 sampai 1,02 detik. Prosedur imperatif sekitar 5,22 sampai 5,25 detik. Selisihnya 4,21 sampai 4,29 detik pada B–E; D dan F juga 4,24 detik.

Angka ini konsisten dengan pemeriksa lima detik dan pencatat satu detik. Jadi selisih besar ini sebagian besar adalah penalti polling, bukan estimasi murni kecepatan pengendali.

## 11. Deteksi pada interval 1 detik

Batch kedua menyamakan interval. Pemeriksa dan pencatat sama-sama membaca setiap satu detik. GitOps mendeteksi sekitar 0,916 sampai 0,962 detik, imperatif sekitar 1,213 sampai 1,239 detik. Selisihnya tinggal 0,25 sampai 0,32 detik pada B, C, dan E.

D tidak dilaporkan karena hanya ada dua nilai GitOps. Batch ini juga terpisah: 80 sel direncanakan, 80 terminal, 79 dianalisis, dan satu sel imperatif C gagal sebelum injeksi. Datanya tidak digabung dengan batch 210 sel.

## 12. Pemulihan

Pemulihan tidak mengikuti pola deteksi. Pada interval lima detik, keempat skenario terlihat lebih cepat dengan GitOps; selisihnya 2,98 sampai 5,08 detik.

Tetapi setelah interval disamakan, hasilnya berbeda. B dan E hampir seri: minus 0,034 dan minus 0,157 detik. C lebih cepat pada mode imperatif, minus 1,058 detik. D lebih cepat pada GitOps, plus 1,017 detik. Jadi keunggulan GitOps di batch utama sebagian besar berasal dari penalti polling. Sisanya bergantung jalur koreksi: objek dibuat ulang atau field ditambal. Ini interpretasi, bukan mekanisme yang sudah diukur secara terpisah.

## 13. Kasus batas: skenario G

Skenario G menunjukkan batas lain. Intervensinya anotasi metadata pada SealedSecret; nilai spec.encryptedData tidak dibaca atau ditulis.

Pada mode GitOps, anotasi tidak kembali dalam 300 detik, walaupun ArgoCD melaporkan Synced. Skor kecocokan tetap 75, dan ada 15 pengamatan yang berhenti sebelum peristiwa: 10 blok waktu dan 5 blok kecocokan. Pada mode imperatif, anotasi kembali dengan median 5,73 detik dan skor kembali 100.

Penyebabnya belum diukur. Cakupan diff ArgoCD dan client-side apply adalah penjelasan yang paling mungkin, tetapi bukan hasil pengukuran, dan tidak ada bukti masalah izin. Yang bisa kita simpulkan: rekonsiliasi hanya menegakkan field yang benar-benar tercakup pengendali. Synced bukan berarti semua field cocok. G adalah kasus batas deskriptif, bukan uji self-heal.

## 14. Implikasi dan batas

Ada tiga hal yang perlu diperiksa sebelum memilih mekanisme. Pertama, seberapa sering keadaan dibaca. Deteksi mengikuti interval pemeriksaan. Kedua, field mana yang benar-benar dijaga. Cakupan field membatasi apa yang bisa dipulihkan. Ketiga, jalur koreksi apa yang dipakai. Pemulihan bergantung pada apakah objek dibuat ulang atau field ditambal.

GitOps layak dipertimbangkan kalau kita butuh audit dan tinjauan perubahan di Git. Tetapi keputusan itu tidak boleh hanya berdasar kecepatan deteksi.

Batas penelitiannya: satu stack InvenioRDM, mode berurutan, pemulihan berarti kecocokan field bukan kesehatan layanan, G deskriptif, dan studinya eksploratif sehingga tidak ada estimasi populasi atau kausal.

## 15. Kesimpulan

Kesimpulannya empat. Deteksi mengikuti interval pemeriksaan: selisih 4,2 sampai 4,3 detik pada lima detik, dan tinggal 0,25 sampai 0,32 detik pada satu detik. Pemulihan tidak seragam: B dan E seri, C lebih cepat pada imperatif, D lebih cepat pada GitOps. Cakupan field membatasi rekonsiliasi, dan Synced bukan berarti semua field cocok. Batasnya satu stack, mode berurutan, dan desain eksploratif.

Terima kasih. Saya siap menerima pertanyaan.
