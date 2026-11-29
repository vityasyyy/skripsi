# Script

## 1. Judul

Selamat pagi. Saya Muhammad Argya Vityasy. Hari ini saya mempresentasikan hasil penelitian tentang perbandingan terkontrol prosedur imperatif dan GitOps dalam menghadapi penyimpangan konfigurasi pada klaster Kubernetes. Studinya memakai satu stack InvenioRDM, dua prosedur otomatis, dan tujuh skenario drift. Pertanyaan utamanya: seberapa besar selisih waktu deteksi dan pemulihan antara GitOps dan prosedur imperatif? Pertanyaan tindak lanjutnya: kalau interval pemeriksaan disamakan, apakah selisihnya bertahan?

## 2. Configuration drift

Saya mulai dari definisinya. Klaster Kubernetes punya dua keadaan: desired state dan actual state. Desired state adalah deklarasi acuan; actual state adalah keadaan objek yang benar-benar ada di klaster. Configuration drift terjadi ketika keduanya berbeda.

Contohnya di slide ini. Deklarasi menulis image web:v1, tetapi di klaster image-nya sudah web:v2 karena ada perubahan manual. Field lain masih sama. Kita menilai kecocokan field, bukan benar-salahnya nilai. Jadi yang kita periksa: apakah field di klaster masih cocok dengan deklarasi?

## 3. Dampak drift

Kenapa ini penting? Zhang dan kawan-kawan menemukan 719 cacat konfigurasi pada 2.260 skrip Kubernetes. 533 di antaranya, atau 74,1 persen, berujung crash, operasi yang salah, atau outage. Masalah konfigurasi tidak berhenti di kerapian berkas; dampaknya sampai ke keandalan layanan.

## 4. Dua prosedur otomatis

Ada dua prosedur yang kita bandingkan, dan keduanya otomatis. Yang pertama GitOps. ArgoCD menjalankan reconciliation loop: ia membandingkan desired state di Git dengan actual state di klaster, lalu melakukan sync atau self-heal. Sumber acuannya Git, loop-nya ada di dalam klaster, dan koreksinya sync.

Yang kedua prosedur imperatif. Deklarasinya dibekukan: isinya sama dengan konten di Git, tetapi checker membaca salinan beku itu, bukan menarik dari Git. Kalau checker menarik dari Git, prosedur itu menjadi varian GitOps. Checker membaca kontrak field setiap lima detik dan menghitung diff. Kalau ada beda, runbook kubectl menjalankan patch atau apply ke Kubernetes API. Pemeriksa ini bekerja di luar klaster. Pada uji tindak lanjut, interval pemeriksa dipercepat menjadi satu detik.

Perlu saya tegaskan: prosedur imperatif di sini adalah checker dan runbook tetap, bukan operator yang mengetik kubectl. Tabel di slide merangkum sumber acuan, pemilik loop, siklus, cakupan, dan cara koreksi.

## 5. Perbandingan sebelumnya

Perbandingan seperti ini sudah pernah dilakukan. Shrestha dan Ali membandingkan GitOps dengan Ansible pada manajemen konfigurasi Kubernetes. Ansible bekerja push-based dan tidak punya rekonsiliasi berulang; kontrak field-nya berbeda, dan interval pengamatannya tidak disamakan. Kagganti Nataraja menguji di Minikube satu node dengan fokus keamanan, membandingkan pendekatan deklaratif dengan imperatif berbasis Jenkins atau kubectl. Skalanya satu node, bukan workload multi-service production-like, dan deteksi serta pemulihan tidak dipisah dengan interval setara. Matubber mengevaluasi GitOps pada infrastruktur Kubernetes 5G dengan pembanding legacy semi-otomatis. Pembanding itu masih punya langkah manusia, jadi bukan dua lengan otomatis; kontrak field-nya juga berbeda.

Yang ditambahkan penelitian ini: workload multi-service production-like, dua lengan otomatis, deteksi, bukti, dan pemulihan yang dipisah, interval yang disamakan pada uji tindak lanjut, dan batas cakupan field yang dilaporkan sebagai kasus G.

## 6. Pertanyaan penelitian

Pertanyaan utamanya: seberapa besar selisih waktu deteksi dan pemulihan antara GitOps dan prosedur imperatif? Pertanyaan tindak lanjutnya: kalau interval pemeriksaan disamakan, apakah selisihnya bertahan?

Pertanyaan kedua perlu diuji karena prosedur imperatif baru membaca keadaan setiap lima detik. Jadwal pembacaan itu bisa menjelaskan sebagian selisih, terlepas dari cara kerja GitOps. Karena itu saya menjalankan batch utama dengan pemeriksa lima detik, lalu batch tindak lanjut dengan pemeriksa dan pencatat satu detik. Timeline kecil di slide ini menggambarkan satu peristiwa yang dibaca dengan dua interval berbeda. Batch tindak lanjut berisi 80 sel dan tidak digabung dengan 210 sel utama.

## 7. Alur satu sel

Setiap sel menjalani urutan yang sama. Pertama, alat uji dibekukan: manifest, image, dan instrumen tidak diubah selama pengumpulan. Kedua, gerbang kesiapan diperiksa, termasuk pemakaian CPU dan memori di bawah 70 persen. Ketiga, satu field diinjeksi dan perubahannya diverifikasi.

Keempat, pengamatan berjalan: pencatat membaca setiap satu detik untuk kedua lengan, sedangkan pemeriksa imperatif membaca setiap lima detik pada batch utama. Pengamatan berhenti saat pulih atau pada batas 300 detik. Kelima, kondisi awal dipulihkan dan diverifikasi, lalu jeda 60 detik diterapkan pada transisi normal. Keenam, hasil dianalisis per sel. Ada 210 sel yang mengikuti alur ini.

## 8. Desain sel

Desainnya satu stack InvenioRDM, dua lengan yang dijalankan berurutan. Urutan mode diundi satu kali sebelum pengumpulan: GitOps lebih dulu, lalu imperatif. Urutan skenario tetap, dan pengulangan berjalan berurutan. Di slide saya menulis "mode berurutan, bukan acak per sel" karena undian sekali itu tidak menjadikan desain ini acak penuh. Karena urutan mode tetap, efek periode tidak terpisah sepenuhnya dari efek mode.

Jumlahnya 210 sel: tujuh skenario, dua mode, lima belas pengulangan. Seratus empat puluh sel berada di blok waktu, yaitu pengulangan 1 sampai 10, dan dipakai untuk metrik waktu. Tujuh puluh sel sisanya berada di blok kecocokan, pengulangan 11 sampai 15, dan dipakai untuk memeriksa kecocokan konfigurasi. Jadi 15 pengulangan terdiri dari 10 blok waktu dan 5 blok kecocokan; tidak ada 15 kali percobaan ulang. Hanya kegagalan baseline pra-injeksi yang boleh diulang satu kali.

## 9. Tujuh skenario

Skenarionya tujuh. B sampai E adalah drift terkelola dan masuk keluarga efikasi: mengganti tag image, mengubah nilai ConfigMap, menghapus Deployment, dan mengubah limit memori. Keempatnya diuji secara formal.

A adalah kontrol HPA: replika web diturunkan ke 1, tetapi HPA aktif di kedua mode dan memiliki field replika. Jadi A berperan sebagai kontrol, bukan hasil efikasi: ia memastikan pemulihan oleh HPA tidak dibaca sebagai hasil salah satu mode. F adalah catatan protokol: targetPort Service diubah, dan definisinya berubah sebelum koleksi. G adalah batas cakupan field: anotasi pada SealedSecret; rinciannya ada di backup. A, F, dan G berada di luar keluarga uji.

## 10. Yang diukur

Untuk setiap percobaan, kita mencatat empat titik. t0 tepat sebelum perintah injeksi. td adalah pembacaan pertama yang selesai dan memenuhi sinyal drift. te adalah evaluasi field pertama yang mengidentifikasi resource dan field yang salah. tr adalah observasi pertama saat inventaris dan semua field yang dicek cocok, dikonfirmasi oleh observasi berikutnya.

Ada tiga pembaca dengan peran berbeda. ArgoCD adalah loop GitOps; sinyalnya dibaca oleh pencatat. Pemeriksa imperatif membaca setiap lima detik pada batch utama, atau satu detik pada uji tindak lanjut, lalu menjalankan runbook. Pencatat membaca setiap satu detik untuk kedua lengan dan menjadi instrumen independen.

Deteksi adalah td minus t0. Pemulihan adalah tr minus t0. Pemulihan di sini berarti kecocokan field dan inventaris. Kesehatan layanan dipakai sebagai pemeriksaan sebelum injeksi dan setelah pemulihan, bukan metrik yang dibandingkan. Pada mode imperatif, te sama dengan td karena pemeriksa yang sama menghitung diff dan mengidentifikasi field. Lima detik adalah interval pemeriksa imperatif, bukan interval GitOps.

## 11. Deteksi pada pemeriksa 5 detik

Hasil pertama, interval lima detik. GitOps mendeteksi sekitar 0,96 sampai 1,02 detik. Prosedur imperatif sekitar 5,22 sampai 5,25 detik. Selisihnya 4,21 sampai 4,29 detik pada B–E; D dan F juga 4,24 detik.

Angka ini konsisten dengan pemeriksa lima detik dan pencatat satu detik. Jadi selisih besar ini sebagian besar adalah penalti polling, bukan estimasi murni kecepatan pengendali. Median dihitung dari 10 sel waktu per skenario dan mode; C GitOps 8, D GitOps 4. Selisihnya adalah selisih median masing-masing mode, bukan selisih berpasangan.

## 12. Deteksi pada pemeriksa 1 detik

Batch kedua menyamakan interval. Pemeriksa dan pencatat sama-sama membaca setiap satu detik. Batch ini berisi 80 sel: empat skenario B–E, dua mode, sepuluh pengulangan per skenario per mode. Dari 80 sel terminal, 79 dianalisis; satu sel imperatif C gagal sebelum injeksi. GitOps mendeteksi sekitar 0,92 sampai 0,96 detik, imperatif sekitar 1,21 sampai 1,24 detik. Selisihnya tinggal 0,27 sampai 0,32 detik pada B, C, dan E.

D tidak dilaporkan karena hanya ada dua nilai GitOps. Pada D, delapan dari sepuluh run GitOps sudah menunjukkan pemulihan sebelum sinyal deteksi terpisah sempat tercatat. Inilah yang saya sebut "pulih sebelum deteksi": pemulihan teramati lebih dulu, sedangkan sinyal deteksinya tidak muncul sebagai kejadian terpisah. Ini bukan berarti drift tidak pernah terdeteksi; sinyalnya saja yang tidak teramati pada resolusi pencatat. Angka 0,25 detik berasal dari D yang tidak dilaporkan dan hanya menjadi batas bawah rentang. Pemulihan D tetap dianalisis. Datanya tidak digabung dengan batch 210 sel.

## 13. Pemulihan

Pemulihan tidak mengikuti pola deteksi. Pada interval lima detik, keempat skenario terlihat lebih cepat dengan GitOps; selisihnya 2,98 sampai 5,08 detik. Tetapi setelah interval disamakan, hasilnya berbeda.

B dan E hampir seri: minus 0,034 dan minus 0,157 detik. C lebih cepat pada mode imperatif, minus 1,058 detik. D lebih cepat pada GitOps, plus 1,017 detik. Delta dihitung sebagai imperatif minus GitOps; nilai negatif berarti imperatif lebih cepat. Jadi keunggulan GitOps di batch utama sebagian besar berasal dari penalti polling. Sisanya bergantung jalur koreksi: objek dibuat ulang atau field ditambal. Ini interpretasi, bukan mekanisme yang sudah diukur secara terpisah.

## 14. Implikasi

Ada tiga hal yang perlu diperiksa sebelum memilih prosedur. Pertama, interval pemeriksaan. Deteksi mengikuti seberapa sering keadaan dibaca; selisih 4,2 sampai 4,3 detik pada lima detik menyusut menjadi 0,25 sampai 0,32 detik pada satu detik, termasuk D yang tidak dilaporkan. Kedua, cakupan field. Rekonsiliasi hanya menegakkan field yang dikelola; pada G, anotasi SealedSecret tidak kembali di GitOps dan skor tetap 75. Ketiga, jalur koreksi. Pemulihan bergantung pada apakah objek dibuat ulang atau field ditambal; C lebih cepat pada imperatif, D lebih cepat pada GitOps. Ini interpretasi.

Yang tidak diukur: biaya operasional, kolaborasi dan tinjauan perubahan, audit, serta kepemilikan insiden. Jadi keputusan tidak boleh hanya berdasar kecepatan deteksi.

## 15. Batas

Batas penelitiannya lima. Satu, satu stack InvenioRDM pada satu klaster dengan satu implementasi GitOps; hasilnya tidak digeneralisasi. Dua, lengan dijalankan berurutan, semua GitOps lalu semua imperatif, sehingga efek periode tidak terpisah sepenuhnya. Tiga, pemulihan berarti kecocokan field dan inventaris, bukan kesehatan layanan. Empat, G adalah kasus deskriptif: anotasi tidak kembali di GitOps, penyebabnya tidak diukur, dan tidak ada bukti bahwa ini masalah izin. Lima, desainnya eksploratif: tidak ada estimasi populasi atau klaim kausal.

## 16. Kesimpulan

Kesimpulannya tiga. Deteksi mengikuti interval pemeriksaan: selisih 4,2 sampai 4,3 detik pada lima detik, dan tinggal 0,25 sampai 0,32 detik pada satu detik, termasuk D yang tidak dilaporkan. Pemulihan bergantung jalur: B dan E seri, C lebih cepat pada imperatif, D lebih cepat pada GitOps. Cakupan field membatasi rekonsiliasi: G tidak pulih di GitOps, dan Synced bukan berarti semua field cocok.

Implikasi praktisnya: sebelum memilih prosedur, ukur seberapa sering prosedur itu benar-benar memeriksa dan field apa yang benar-benar dia koreksi. Tanpa itu, label GitOps atau imperatif belum cukup. Batasnya satu stack, lengan berurutan, dan desain eksploratif.

Terima kasih. Saya siap menerima pertanyaan.
