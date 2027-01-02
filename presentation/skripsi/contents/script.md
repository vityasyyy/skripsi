# Naskah Presentasi Sidang Skripsi (Slide 1–32)

> Ringkasan lisan untuk 32 slide; mengikuti naskah Bab I–V dan kode sumber ArgoCD v2.12.0 (`ec30a48`).
>
> **Target durasi:** 15–18 menit (rata-rata ~30–40 detik per slide isi; slide pembatas bab ~5 detik). Register lisan memakai **"kita"**, kalimat langsung, dan catatan **[Jika ditanya]** sebagai pegangan untuk menjawab cepat di bawah slide kritis.

---

## Slide 1: Judul
Selamat pagi/siang Bapak Pembimbing, Dr.techn. Guntur Budi Herwanto, serta Bapak/Ibu Tim Penguji. Nama saya Muhammad Argya Vityasy. Hari ini kita membahas hasil skripsi saya berjudul *"Perbandingan Terkontrol Prosedur Imperatif dan GitOps dalam Menghadapi Penyimpangan Konfigurasi pada Klaster Kubernetes"*.

## Slide 2: Peta alur penelitian menuju bukti kausal
Presentasi ini mengalir dari Bab I sampai Bab V. Kita mulai dari masalah *configuration drift*, masuk ke alur internal ArgoCD v2.12.0, lalu rancangan eksperimen *watch-only* yang setara, hasil dari **140 percobaan utama, 10 percobaan sesi ulang evolusi manifest, dan 10 ablasi *webhook*** pada 26 objek InvenioRDM (6 tahap *sync-wave*, $n=15$ pasangan per skenario drift terkelola, horizon 300 detik), sampai kesimpulan dan daftar pustaka utama.

---

## Slide 3: Pembatas Bab I: Pendahuluan
Kita masuk ke Bab I: mengapa masalah penyimpangan konfigurasi ini penting dan apa celah yang kita uji.

## Slide 4: Drift adalah pergeseran kondisi aktual dari deklarasi acuan
Keandalan klaster Kubernetes bertumpu pada satu prinsip sederhana: kondisi aktual yang berjalan di klaster harus terus cocok dengan deklarasi acuan di Git. Di operasional, dua hal mengganggu keselarasan itu. Pertama, perubahan langsung lewat `kubectl edit`, `patch`, atau `delete` menggeser kondisi *runtime*. Kedua, manifest aplikasi terus bertambah seiring fitur baru. Perhatikan bedanya dengan cacat statis: file YAML yang keliru isinya tetapi identik dengan yang berjalan di klaster *bukan* drift. Drift berarti kondisi *runtime* bergeser dari acuan.

## Slide 5: 74,1% dari 719 cacat konfigurasi K8s memicu kegagalan serius
Seberapa besar risiko kesalahan konfigurasi di Kubernetes? Studi Zhang et al. (2026) di IEEE TSE menganalisis **2.260 skrip** dari 185 repositori OSS dan memetakan **719 cacat** dalam 15 kategori. Teratas adalah *entity referencing* (125), *unsatisfied dependency* (105), *security* (92), dan *data fields* (87). Sebanyak **533 cacat (74,1%)** langsung memicu *crash* (161), kesalahan operasi (194), atau *outage* (178). Sementara itu, **52 cacat (7,2%)** membuat konfigurasi keliru tetap berjalan tanpa *crash* (*silent CI*).

**[Jika ditanya]:** Delapan alat statis yang diuji Zhang et al. hanya menjangkau 8 dari 15 kategori dengan rata-rata *precision* dan *recall* $\le 0{,}28$. Ini menjelaskan mengapa pemeriksaan statis saja tidak cukup.

## Slide 6: Miskonfigurasi keamanan dan bug pengendali sama-sama nyata
Masalah tidak berhenti di salah ketik. Pada dataset RQ2 SLI-KUBE (Tabel 12, **1.051 kasus** pada 2.039 manifest dari 92 repositori), Rahman et al. (2023) mencatat *insecure HTTP* mendominasi **58,2%** (612 kasus), diikuti *hard-coded secret* **20,8%** (219), ketiadaan `securityContext` **7,9%** (83), dan ketiadaan batas sumber daya **7,6%** (80). Pengendali Kubernetes sendiri juga tidak luput dari bug: **Sieve** (OSDI '22) menemukan **46 bug keandalan** pada 10 pengendali OSS, dan **Acto** (SOSP '23) menemukan **56 bug baru** pada 11 operator OSS (32 *undesired state*, 14 *error state*, 10 *recovery failure*).

**[Jika ditanya soal angka Rahman]:** Kita konsisten memakai Tabel 12 ($N=1.051$, SLI-KUBE) agar pembilang dan penyebutnya berasal dari dataset yang sama.

## Slide 7: Menyetarakan pemicu untuk menguji kompromi arsitektur
Dalam praktik, tim operasional memilih dua pendekatan: prosedur imperatif berbasis skrip `kubectl` di luar klaster yang ringan, atau agen GitOps kontinu di dalam klaster. Pada pendekatan imperatif, aturan cek harus dirawat manual. Studi Ansible Carreira et al. (EASE 2026) menganalisis **59.157 diskusi** dan **20 wawancara**: menghapus konfigurasi lama pada *playbook* prosedural sulit dan rawan memicu drift (muncul dalam 5 wawancara). Pada GitOps, otomatisasi penuh datang bersama beban *control plane* (CPU dan memori) serta kompleksitas orkestrasi dependensi.

Karena itu **rumusan masalah** kita berfokus pada satu pertanyaan: saat kedua metode memakai pemicu kejadian yang sama, bagaimana perbedaan cakupan evolusi manifest, waktu pemulihan, dan penyebab jeda *rollback* antara imperatif-*watch* dan ArgoCD v2.12.0? Kita batasi pengujian pada satu klaster RKE2 tiga node, satu *stack* InvenioRDM (26 objek), dan ArgoCD saja, tanpa audit API atau perhitungan TCO organisasi.

---

## Slide 8: Pembatas Bab II: Tinjauan Pustaka
Sekarang kita lihat landasan arsitektur, bedah kode sumber ArgoCD v2.12.0, dan posisi kita dibanding studi terdahulu.

## Slide 9: Loop *observe–compare–act* dan empat prinsip OpenGitOps
Kubernetes mewarisi loop kendali *observe–compare–act* dari Borg dan Omega: pengendali membaca keadaan aktual, membandingkannya dengan keadaan yang diinginkan, lalu bertindak menutup selisih. OpenGitOps v1.0.0 merumuskan empat prinsip: **Declarative**, **Versioned & Immutable**, **Pulled Automatically**, dan **Continuously Reconciled**. Diagram ini memperlihatkan bedanya secara langsung: ArgoCD memproses diff penuh atas **26 objek**, sedangkan pemeriksa imperatif-*watch* hanya mengawasi daftar eksplisit **4 objek** lalu langsung menjalankan `kubectl apply` untuk satu objek.

## Slide 10: Jalur *watch* ArgoCD v2.12.0: pemicu cepat, *diff* penuh
Sering ada anggapan bahwa ArgoCD menunggu timer `timeout.reconciliation` (bawaan 180 detik, di klaster uji 30 detik) saat terjadi drift di klaster. Dari kode sumber ArgoCD `v2.12.0` (`ec30a48`), alurnya berbasis kejadian melalui lima tahap: `LiveStateCache` menangkap event *informer watch* dan memanggil `onObjectUpdated` (`cache.go:563–573`); `handleObjectUpdated` memetakannya ke `Application` (`appcontroller.go:391–420`); `appRefreshQueue` menggabungkan event beruntun; `CompareAppState` memanggil `GetRepoObjs` lewat gRPC ke `repo-server` dan menjalankan `argodiff.StateDiffs` penuh (`state.go:452, 678`); lalu `autoSync` menjadwalkan perbaikan saat status `OutOfSync` dan *self-heal* aktif. Konsekuensinya jelas: pemicunya cepat, tetapi setiap koreksi *in-place* menanggung biaya render dan diff penuh 26 objek.

## Slide 11: Jalur Git: *webhook* langsung, `sync-wave` menambah jeda
Berbeda dengan sisi klaster, Git eksternal tidak mengirim *watch stream* ke Kubernetes. Karena itu, perubahan seperti *rollback* mengandalkan *webhook* di `util/webhook/webhook.go:294–302`: begitu repositori, cabang, dan berkas cocok, `argo.RefreshApp` langsung dipanggil tanpa menunggu jadwal 30 detik.

Namun ada satu baris penting di `controller/sync.go:517–529`. Fungsi `delayBetweenSyncWaves` secara bawaan menyisipkan `time.Sleep(2 * time.Second)` di **setiap transisi antar-wave** kecuali wave terakhir (bisa diubah lewat env `ARGOCD_SYNC_WAVE_DELAY`). Pada InvenioRDM dengan enam tahap (`-1` hingga `4`), sinkronisasi penuh melewati **5 transisi = 10 detik** jeda bawaan. Sampai `Deployment/invenio-web` di wave `3`, ArgoCD sudah melewati **4 transisi = 8 detik** `time.Sleep` murni, di luar waktu rekonsiliasi dan cek kesehatan tahap pendahulu.

## Slide 12: Posisi penelitian: pemicu setara dan ablasi `sync-wave`
Tabel ini merangkum enam studi terdekat. D'Amore (2021) mencatat *re-sync* ArgoCD 3–6 detik tanpa pembanding imperatif. Ghosh et al. (2025) membandingkan sesama alat GitOps (ArgoCD $t_{\text{recon}}$ 0,5–0,8 detik di hlm. 5). Kagganti Nataraja (2025) menguji di Minikube satu node dengan angka kepatuhan Kubescape 87% dibanding **estimasi** di bawah 50% pada imperatif. Matubber (2025) melaporkan penurunan MTTA **50,3%** (73,4 ke 36,5 detik) dan waktu rekonsiliasi **59,1%** (52,1 ke 21,3 detik) di 5G, tetapi masih dibandingkan dengan sistem semi-otomatis berbasis skrip. Pohjola (2025) membangun Driftless untuk Terraform/GCP.

**Celahnya jelas:** belum ada perbandingan imperatif vs. GitOps yang menyetarakan pemicu (*watch* + *webhook*), menguji evolusi manifest di luar *allowlist*, dan membuktikan biaya `sync-wave` secara kausal lewat ablasi cabang kembar.

**[Jika ditanya soal DORA]:** DORA (2026) kini mencatat 5 metrik (termasuk *deployment rework rate*), yang kita pakai untuk memisahkan metrik teknis klaster dari metrik organisasi seperti TCO dan *lead time* bisnis.

---

## Slide 13: Pembatas Bab III: Metode Penelitian
Kita masuk ke Bab III: bagaimana kita merancang eksperimen agar adil dan tidak mencampur kecepatan pemicu dengan perbedaan arsitektur.

## Slide 14: Menghapus bias *polling*: dari 4,2 dtk ke $\le$14 ms
Grafik ini menjelaskan perubahan desain pengujian kita. Pada sesi awal dengan pemeriksa *polling* **5 detik** (207 percobaan dianalisis), selisih deteksi mencapai **4,2–4,3 detik**. Ketika interval diperketat ke **1 detik** (79/80 percobaan valid), selisih menyusut ke **0,29–0,31 detik** dan keunggulan pemulihan GitOps pada ConfigMap bahkan berbalik. Artinya, keunggulan GitOps sebelumnya berasal dari jeda *polling*. Karena itu, eksperimen utama meniadakan *polling* berkala pada kedua metode dan memakai **pemicu *watch-only***. Hasilnya, selisih visibilitas pengamat turun menjadi **$\le$14 ms**. Data sesi awal tidak digabungkan ke analisis utama.

## Slide 15: Satu *frozen manifest* dan tiga dimensi evaluasi terkontrol
Supaya kedua metode menilai target yang identik, keduanya membaca satu *frozen manifest* dengan verifikasi hash SHA-256. Jika hash meleset satu bit pun, instrumen langsung berhenti dengan `DeclarationError`. Di atas fondasi itu, kita memisahkan tiga dimensi evaluasi: (1) cakupan deklaratif saat atribut baru di luar *allowlist* berubah, (2) waktu respons *watch-only* yang adil, dan (3) mekanisme *rollback* multi-service dengan ablasi *webhook* dan `sync-wave`.

## Slide 16: Batas cakupan: *default-full* 26 objek vs. *allowlist* 4 objek
Slide ini memperlihatkan perbedaan arsitektur yang sebenarnya. ArgoCD membandingkan seluruh 26 objek secara bawaan (*default-full*) dan hanya mengecualikan *field* dinamis seperti `/spec/replicas` pada Deployment yang dikelola HPA. Sebaliknya, pemeriksa imperatif-*watch* mengunci **kontrak *allowlist* 4 objek** dan memastikan jumlahnya tepat empat: `Deployment` web (`image`, CPU/mem), `ConfigMap` (`/data/*`), `SealedSecret` (anotasi drift), dan `Service` web (`type`, selektor, port). Atribut seperti label non-selektor `app.kubernetes.io/part-of` sengaja tidak masuk kontrak, dan itulah uji cakupan deklaratif kita.

**[Jika ditanya: "Mengapa cakupan tidak dibuat *apples-to-apples* juga?"]:** Latensi pemicu adalah *confounder* (tidak relevan dengan keunggulan arsitektur), sehingga wajib disetarakan dengan *watch*. Model cakupan (*allowlist* vs. *default-full*) justru **variabel arsitektur inti** yang kita ukur. Itulah yang menjelaskan mengapa imperatif bisa lebih cepat 1,3–2,0 detik pada B, C, dan E tetapi tidak pulih pada 0/5 percobaan skenario I.

## Slide 17: Arsitektur uji: InvenioRDM (26 objek) pada RKE2 tiga node
Seluruh pengujian berjalan pada satu klaster RKE2 v1.32.6 tiga node Ubuntu 24.04 dengan beban uji nyata **InvenioRDM** (26 objek, mengecualikan `Job` `invenio-setup` `PostSync`). ArgoCD berjalan di dalam namespace `argocd`, pemeriksa imperatif-*watch* berjalan di host luar klaster memakai salinan manifest *read-only*, dan **pengamat *read-only*** terpisah tanpa kredensial tulis mencatat visibilitas dan pemulihan kedua metode. Saat percobaan imperatif berjalan, `auto-sync` dan `self-heal` ArgoCD ditangguhkan sementara, diverifikasi nonaktif, lalu dipulihkan kembali setelah percobaan selesai.

## Slide 18: Protokol sesi berpasangan dan enam skenario intervensi
Setiap sesi mengikuti enam langkah baku: kunci manifest SHA-256, cek *baseline*, acak urutan pasangan memakai *seed* tetap, injeksi skenario di $t_0$, amati dan pulihkan lewat pengamat serta log, lalu reset dan jeda 30 detik (10 detik untuk ablasi *webhook*).

Enam skenario dibagi jelas: **B, C, D, E** masing-masing 15 pasangan (120 percobaan) untuk menguji kecepatan drift terkelola; **I** (evolusi label `part-of`) untuk menguji cakupan deklaratif (10 utama + 10 sesi ulang); dan **H** (*rollback* $R_2\rightarrow R_1$ dengan *digest image* dijaga tetap) pada cabang kembar `sync-wave` ON vs. OFF (10 utama + 10 ablasi *webhook*).

## Slide 19: Jam monotonik, konfirmasi dua sampel, dan uji nonparametrik
Satu jam monotonik pada *read-only observer* memisahkan $t_{\text{obs}}$ (visibilitas drift), $t_s/t_a$ (sinyal dan permintaan tulis API pertama pengendali), $t_{r,\text{watch}}$ (pemulihan *watch* subdetik), dan $t_r$ (pemulihan terkonfirmasi). Lihat cuplikan pengamat: status baru dianggap terkonfirmasi jika dua sampel penuh berturut-turut cocok, dan waktu sampel pertama yang cocok disimpan sebagai `first_mono`.

Untuk statistik pada $n=15$ pasangan, kita memakai pendekatan nonparametrik karena sebaran waktu respons sistem tidak simetris: **Wilcoxon signed-rank** eksak, koreksi **Holm** atas 8 perbandingan utama ($\alpha=0{,}05$), **Cliff's $\delta$**, dan **95% CI *bootstrap* 2.000 resampling**. Pengamatan yang melewati horizon 300 detik dicatat *right-censored* dan tidak pernah diisi nol.

---

## Slide 20: Pembatas Bab IV: Hasil dan Analisis
Sekarang kita lihat bukti empiris dari seluruh sesi pengukuran.

## Slide 21: Integritas data: pengamat mencatat seluruh drift
Sebelum membaca angka, kita cek integritas data. Pada **sesi utama (140 percobaan)**, **133 selesai penuh** (95,0%), **5 *right-censored*** (seluruhnya imperatif pada skenario I), dan **2 kegagalan koneksi API** (1 GitOps evolusi manifest karena *timeout* `metrics-server`, 1 GitOps *rollback* karena *timeout* API server). Pada **sesi ulang evolusi I**, 10/10 percobaan selesai tanpa gagal (5/5 vs. 0/5). Pada **ablasi *webhook* H**, 10/10 terkonfirmasi dengan HTTP 200. Tidak ada drift yang gagal dicatat pengamat.

## Slide 22: Evolusi manifest: GitOps 5/5 otomatis vs. imperatif 0/5
Plot titik ini menampilkan setiap percobaan individu untuk mutasi label non-selektor `app.kubernetes.io/part-of`. Pada sesi ulang evolusi I, **ArgoCD memulihkan seluruh 5/5 percobaan secara otomatis** dengan median konfirmasi **2,76 detik** (rentang 2,37–4,96 detik; presisi *watch* 1,93 detik), konsisten dengan 4/4 valid di sesi utama (median 3,07 detik). Sebaliknya, **imperatif-*watch* tidak pulih pada 0/5 percobaan di kedua sesi** dan seluruhnya melewati horizon 300 detik karena `metadata.labels` tidak ada di *allowlist*.

**[Jika ditanya: "Mengapa bukan `kubectl diff` biasa?"]:** Karena `kubectl diff` biasa tidak menormalisasi *field* dinamis seperti replika HPA, nilai bawaan API server, atau anotasi `SealedSecret`. Skrip naif akan memicu koreksi palsu berulang.

## Slide 23: Tiga perubahan *in-place*: imperatif-*watch* 1,3–2,0 dtk lebih cepat
Saat kedua metode memakai pemicu yang setara, anggapan bahwa GitOps selalu lebih cepat **berbalik**. Pada 120/120 percobaan drift terkelola ($n=15$ pasangan/skenario), visibilitas pengamat ($t_{\text{obs}}$) setara pada kisaran **0,078–0,126 detik** (Holm $p \ge 0{,}1279$). Namun pada tiga perubahan *in-place* (**tag *image*, ConfigMap, dan batas memori**), **imperatif-*watch* pulih 1,3–2,0 detik lebih cepat** (batang abu-abu vs. biru), baik pada konfirmasi $t_r$ maupun presisi *watch* subdetik.

## Slide 24: Tiga perubahan *in-place* signifikan; hapus Deployment setara
Diagram rentang kepercayaan dan tabel ini menegaskan temuan sebelumnya. Ketiga perubahan *in-place* memiliki Holm $p = 0{,}0005$ dan ukuran efek maksimum **Cliff's $\delta = -1{,}00$** (imperatif lebih cepat di 15 dari 15 pasangan). Pada skenario D (**hapus Deployment**), perbedaannya hanya $-0{,}09$ detik (Holm $p = 0{,}6753$, tidak signifikan).

**Penyebabnya sejalan dengan kode ArgoCD:** pada B, C, dan E, pemeriksa imperatif langsung mengirim `kubectl apply` 1 objek ($t_a = 0{,}20\text{–}0{,}27$ detik), sedangkan ArgoCD menjalani `appRefreshQueue` dan `CompareAppState` penuh 26 objek. Pada D, kejadian `DELETE` langsung menandai objek *missing* di `LiveStateCache`, sehingga ArgoCD langsung membuat ulang objek tanpa normalisasi *patch* berlapis.

## Slide 25: Menghapus `sync-wave` memangkas *rollback* GitOps 15,06 dtk ($-$61,8%)
Pada skenario *rollback* $R_2\rightarrow R_1$ (*digest image* dijaga tetap untuk mengisolasi latensi *control plane*), `wave` ON (`-1..4`) membutuhkan median **24,35 detik** (konsisten dengan sesi utama 23,75 detik). Ketika kita hanya menghapus anotasi `argocd.argoproj.io/sync-wave` pada cabang kembar 26 objek yang identik, median turun ke **9,29 detik**, pemangkasan **15,06 detik (−61,8%)**, uji Mann–Whitney eksak $p = 0{,}0079$, Cliff's $\delta = 1{,}00$.

## Slide 26: Penyebab jeda *rollback*: *webhook* cepat, jeda dari `Sleep`
Grafik ini merinci asal 24,35 detik itu dan menampilkan seluruh 10 percobaan *webhook* (r1–r5 ON dan OFF). Pertama, **bukan karena *polling* Git**: *webhook* HTTP 200 selesai dalam **0,09–0,12 detik**. Kedua, dari selisih 15,06 detik, **8,0 detik berasal dari 4 transisi $\times$ 2 detik `time.Sleep`** di `delayBetweenSyncWaves`, dan **$\sim$6,9 detik sisanya** berasal dari rekonsiliasi serta cek kesehatan tahap pendahulu. Ketiga, sisa **$\sim$7,3 detik** pada `wave` OFF adalah biaya pengambilan revisi Git ditambah render dan diff 26 objek di `repo-server`, dibanding 1,32 detik `kubectl apply` satu objek. Catatan ini bersifat diagnostik, bukan saran untuk menonaktifkan `sync-wave` di produksi.

## Slide 27: Konsumsi sumber daya latar ArgoCD (eksploratif)
Sebagai konteks operasional, *control plane* ArgoCD menempati median **0,252 core CPU** (rentang 0,18–0,42) dan **688,1 MiB RAM** (rentang 575–859) pada percobaan GitOps ($n=69$), serta angka latar serupa pada percobaan imperatif ($n=70$) karena ArgoCD tetap aktif di klaster. Garis menampilkan rentang minimum hingga maksimum, dan titik menampilkan median. Pemeriksa imperatif di luar klaster mencatat median 0,050 detik CPU per percobaan dan median 26,7 MiB RSS lewat `ps`. Karena satuan Prometheus 30 detik dan `ps` berbeda, perbandingan ini bersifat eksploratif. Metrik `argocd_app_k8s_request_total` naik 4.957 pada sisi GitOps dan 0 pada imperatif (metrik internal ArgoCD).

## Slide 28: Kompromi adopsi dan empat ancaman validitas
Tabel di atas merangkum keputusan adopsi per dimensi: **jangan memilih GitOps hanya karena kecepatan**; pilih GitOps saat manifest rutin berkembang atau urutan dependensi wajib aman; terima konsumsi latar median sekitar 0,25 core dan 675–688 MiB yang moderat pada klaster tiga node. Di bawah, empat kategori ancaman validitas (Bab III §3.10) kita tampilkan: *konstruk* (kontrak 4 objek, beda satuan Prometheus dan `ps`), *internal* (satu *stack* bergantian, dimitigasi pengacakan pasangan), *eksternal* (satu klaster RKE2, ArgoCD saja, *image* sudah tersimpan lokal), dan *kesimpulan* ($n=15$, batas bawah Holm 0,0005, *right-censored* dipisah).

---

## Slide 29: Pembatas Bab V: Kesimpulan dan Saran
Kita tutup dengan kesimpulan, saran penelitian lanjutan, ringkasan artefak, dan daftar pustaka utama.

## Slide 30: Kesimpulan utama dan saran penelitian lanjutan
Empat angka utama menjawab rumusan masalah: **(1)** cakupan deklaratif **5/5 otomatis** pada GitOps (median 2,76 detik, tanpa perubahan kode) vs. **0/5** pada *allowlist* imperatif; **(2)** pada pemicu *watch* setara, imperatif-*watch* **1,3–2,0 detik lebih cepat** pada B, C, dan E ($p=0{,}0005$) dan setara pada hapus Deployment ($p=0{,}6753$); **(3)** menghapus `sync-wave` memangkas *rollback* GitOps **15,06 detik (−61,8%)** karena `delayBetweenSyncWaves` (4$\times$2 detik sebelum wave 3) ditambah cek tahap pendahulu; dan **(4)** konsumsi latar ArgoCD moderat pada median sekitar 0,25 core dan 675–688 MiB RAM.

Untuk penelitian lanjutan: replikasi di $\ge$3 klaster terisolasi (termasuk pembanding tanpa ArgoCD), uji Flux CD dan ConfigSync, skenario *rollback* dengan *digest* berbeda serta drift *stateful* (DB/PVC), dan pengukuran TCO/jam perawatan skrip bersama audit API serta Kyverno/OPA.

## Slide 31: Artefak dan kode sumber penelitian
Seluruh hasil penelitian merujuk pada tiga komponen: instrumen eksperimen pada repositori `skripsi` (termasuk dua cabang *frozen manifest* InvenioRDM dengan dan tanpa `sync-wave`), kode sumber ArgoCD `v2.12.0` (`ec30a48`), serta berkas data hasil sesi utama, sesi ulang, dan ablasi *webhook*. Rincian konfigurasi dan skrip lengkap tersedia pada Lampiran naskah.

## Slide 32: Daftar pustaka utama
Slide ini merangkum rujukan utama yang menopang penelitian ini. Daftar lengkapnya tersedia pada bagian Daftar Pustaka naskah skripsi. Terima kasih atas perhatian Bapak/Ibu. Kami persilakan sesi tanya jawab.
