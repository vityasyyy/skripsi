# Script

## 1. Judul

Selamat pagi. Saya Muhammad Argya Vityasy. Hari ini saya mempresentasikan rancangan dan hasil penelitian tentang perbandingan terkontrol prosedur imperatif dan GitOps dalam menghadapi penyimpangan konfigurasi pada klaster Kubernetes. Fokus presentasi ini adalah mekanisme rekonsiliasi, ketepatan waktu, dan biaya kontrol. Batch baru belum selesai dianalisis, jadi angka hasil utama saya tandai TBD; saya tidak akan mengisi angka yang belum ada.

## 2. Configuration drift

Saya mulai dari definisinya. Klaster Kubernetes punya dua keadaan: desired state dan actual state. Desired state adalah deklarasi acuan; actual state adalah keadaan objek yang benar-benar ada di klaster. Configuration drift terjadi ketika keduanya berbeda.

Contohnya di slide ini. Deklarasi menulis image web:v1, tetapi di klaster image-nya sudah web:v2 karena ada perubahan manual. Field lain masih sama. Kita menilai kecocokan field, bukan benar-salahnya nilai. Jadi yang kita periksa: apakah field di klaster masih cocok dengan deklarasi?

## 3. Dampak drift

Kenapa ini penting? Zhang dan kawan-kawan menemukan 719 cacat konfigurasi pada 2.260 skrip Kubernetes. 533 di antaranya, atau 74,1 persen, berujung crash, operasi yang salah, atau outage. Masalah konfigurasi tidak berhenti di kerapian berkas; dampaknya sampai ke keandalan layanan.

## 4. Dua lane: poll dan watch

Ada dua cara merespons drift, dan keduanya otomatis. Yang pertama GitOps. ArgoCD memakai watch objek: ketika objek di klaster berubah, live state cache menerima pembaruan, application controller memanggil handleObjectUpdated, lalu requestAppRefresh, processAppRefreshQueueItem, dan CompareAppState. Kalau kebijakan mengizinkan, hasilnya memicu autoSync atau selfHeal.

Yang kedua prosedur imperatif. Dia tidak memakai watch. Pemeriksa membaca keadaan pada interval tetap, membandingkannya dengan manifest beku, lalu menjalankan runbook kubectl. Pada kondisi primer intervalnya satu detik; analisis sensitivitas lima detik hanya untuk B--E. Pemeriksa ini terpisah dari pengamat, dan tidak menerima identitas skenario.

Jadi perbedaan yang saya uji bukan label "GitOps" atau "imperatif", tetapi jalur reaksinya: watch berbasis kejadian melawan poll berkala.

## 5. Anomali 30 detik dan 1 detik

Di sini sering muncul pertanyaan: kalau timeout.reconciliation ArgoCD 30 detik, kok sinyal pengendali bisa sekitar satu detik? Jawabannya, 30 detik itu interval resync periodik. Itu jaring pengaman, bukan satu-satunya pemicu. Jalur watch bisa memicu perbandingan lebih awal ketika objek berubah. Sebaliknya, sinyal pengendali satu detik bukan bukti bahwa resync berjalan setiap detik. Nilai 30 detik adalah konfigurasi apparatus dari repositori stack; batch pendahuluan tidak mengukurnya sebagai hasil. Rancangan baru mencatat konfigurasi itu, mengukur ketidakcocokan oleh pengamat, dan mencatat sinyal pengendali sebagai diagnostik.

## 6. Desain apples-to-apples

Supaya perbandingannya setara, ada tiga hal yang saya samakan. Pertama, satu manifest beku dengan SHA-256 dipakai kedua lengan. GitOps memakainya di Git; imperatif memakai salinan baca-saja dengan byte yang sama. Kedua, satu pengamat netral membaca watch dan keadaan penuh setiap satu detik. Pengamat mendeteksi ketidakcocokan, tidak menulis ke klaster, dan tidak mengoreksi. Ketiga, otoritas koreksi setara: kedua lengan menerapkan manifest beku yang sama untuk sumber daya yang terkena.

Kedua lengan berselang-seling dalam setiap pasangan skenario-pengulangan. Urutan lengan diacak per pasangan dengan benih yang dicatat. Yang tetap berbeda adalah mekanisme dan jalur koreksi. Itu memang objek penelitian. Kalau manifest, resolusi pengamatan, atau kewenangannya berbeda, selisih waktu bisa berasal dari hal-hal itu, bukan dari mekanisme.

## 7. Yang diukur

Ada tiga pembaca dengan peran berbeda. Pengamat netral mendeteksi ketidakcocokan kontrak dari watch atau sampel keadaan penuh; dia tidak mengoreksi. Pemeriksa imperatif menghasilkan sinyal pengendali dan koreksi, pada satu detik primer atau lima detik sensitivitas B--E. ArgoCD juga menghasilkan sinyal pengendali dan koreksi lewat watch, dengan fallback 30 detik.

Waktu deteksi adalah td minus t0, yaitu observasi pertama pengamat atas ketidakcocokan kontrak, bukan sinyal pengendali. Sinyal pengendali pertama adalah ts, diagnostik. Penulisan korektif pertama adalah ta, juga diagnostik. Waktu pemulihan adalah tr minus t0, yaitu saat seluruh field cocok dan dikonfirmasi observasi berikutnya. Rollback punya waktu sendiri, tH. Pemulihan berarti kecocokan field dan inventaris, bukan kesehatan layanan.

## 8. Tujuh skenario

Skenarionya tujuh. B sampai E adalah drift terkelola dan masuk keluarga primer: tag image, nilai ConfigMap, Deployment dihapus, dan limit memori. F adalah catatan protokol/deskriptif: targetPort Service. G adalah kasus batas: anotasi pada SealedSecret. H adalah rollback ke manifest acuan sebelumnya.

A dari batch pendahuluan tidak masuk himpunan baru. Datanya tetap ada di lampiran sebagai konteks, bukan hasil primer.

## 9. Hasil utama

Batch baru belum dianalisis. Karena itu tabel ini sengaja kosong dan semua selnya TBD. Saya tidak akan mengisi dengan perkiraan. Yang akan dilaporkan adalah deteksi dan pemulihan untuk B sampai E, delapan perbandingan, dengan kondisi primer satu detik. Analisis sensitivitas lima detik hanya untuk B--E. Matriksnya 180 sel: 140 sel satu detik dan 40 sel lima detik. F dilaporkan sebagai catatan protokol. Deteksi dan pemulihan tetap dibaca terpisah.

## 10. Rollback skenario H

Rollback diukur terpisah dari pemulihan drift. Prosedurnya: kondisi awal diverifikasi terhadap R1, perubahan R2 diterapkan dan dipastikan teramati, lalu rollback dipicu. GitOps mengembalikan Git ke R1 lalu ArgoCD merekonsiliasi; imperatif menjalankan runbook yang menerapkan R1 dari salinan beku. Keduanya memakai byte R1 yang sama.

Yang dicatat adalah waktu rollback, keberhasilan, dan ada tidaknya intervensi manusia. Rollback hanya diukur untuk H; audit, alur tinjauan, dan kebijakan keamanan tidak diukur.

## 11. Biaya kontrol

Biaya yang saya ukur dibatasi pada CPU dan memori komponen kontrol: control plane ArgoCD untuk GitOps, dan pemeriksa serta runbook untuk imperatif. Hosting Git, CI, penyimpanan, observabilitas, lisensi, dan waktu orang tidak diukur. Jadi ini biaya kontrol dalam batas eksperimen, bukan total biaya kepemilikan. Angkanya juga TBD.

## 12. Peta kapabilitas

Peta ini memisahkan empat kapabilitas. Rollback akan diukur lewat H. Jejak audit dijelaskan secara mekanisme lewat riwayat Git, event ArgoCD, dan audit API, tetapi tidak diukur. Alur tinjauan juga dijelaskan secara mekanisme, tidak diukur. Kebijakan keamanan diasumsikan dari literatur, tidak diukur.

Jadi hanya rollback yang punya status terukur. Audit, tinjauan, dan keamanan tidak boleh saya sajikan sebagai temuan.

## 13. Batas

Batasnya jelas. Satu stack InvenioRDM pada satu klaster dengan satu ArgoCD v2.12.0. Lengan berselang-seling, dan urutannya diacak per pasangan dengan benih tercatat; efek periode tetap tidak terpisah sepenuhnya. Pengamat satu detik membatasi ketepatan waktu. Sinyal pengendali ArgoCD dan sinyal pemeriksa tidak identik secara semantik. Biaya hanya biaya kontrol. G deskriptif, dan H hanya rollback. Hasil batch baru tetap TBD.

## 14. Kesimpulan rancangan

Sebelum angka batch baru ada, ada tiga hal yang sudah dapat dipertanggungjawabkan. Pertama, perbandingan mekanisme memerlukan manifest, pengamat, dan otoritas koreksi yang disamakan. Kedua, jalur watch menjelaskan mengapa deteksi bisa lebih cepat daripada resync periodik; nilai 30 detik adalah konfigurasi, bukan hasil ukur. Ketiga, deteksi, pemulihan, dan rollback adalah peristiwa berbeda, dan biaya kontrol adalah dimensi terpisah.

Hasil empirisnya masih TBD. Kesimpulan akhir menunggu analisis batch baru; saya tidak akan memberikan peringkat universal antara kedua lengan. Terima kasih, saya siap menerima pertanyaan.
