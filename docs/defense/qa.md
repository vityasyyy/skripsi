# Defense Q&A — Sidang Skripsi

Dokumen ini adalah alat latihan sidang, bukan bagian dari naskah skripsi. Bagian
0 memuat pertanyaan keras yang paling mungkin muncul. Bagian A membahas rancangan
final dan hasil watch-only 100 sel. Bagian B membahas batch pendahuluan 210 sel
dan tindak lanjut 80 sel; angka di Bagian B bukan hasil primer rancangan final
dan tidak boleh dipakai untuk menjawab tujuan penelitian baru.

Catatan istilah: kode dan keluaran beku masih memakai nama field internal serta
alias historis `env=manual`. Nama itu adalah nama teknis, bukan metrik naskah.
Naskah dan deck memakai "lengan", "pemeriksaan kecocokan konfigurasi", serta
"pengamat netral".

# Bagian 0 — Pertanyaan keras

## 0.1 Kalau GitOps lebih lambat, kenapa masih dipilih?

Karena studi ini tidak menunjukkan GitOps lebih cepat. Deteksi setara (0,07–0,13
detik; Holm p=1,000), dan pemulihan B/C/E justru lebih cepat pada
imperatif-watch (Holm p=0,0156). Keunggulan GitOps yang terukur adalah cakupan:
I 5/5 versus 0/5. Audit dan konsistensi deklaratif dijelaskan secara mekanisme,
tidak diukur. Jadi pilihan GitOps harus dibenarkan oleh cakupan, audit, dan alur
tinjauan, bukan oleh klaim kecepatan. Lihat Bab IV §Uji Berpasangan, §Cakupan I,
dan Bab V §Peta Kapabilitas.

## 0.2 Apakah perbandingannya adil?

Empat hal disamakan: satu manifest beku SHA-256, satu pengamat netral yang
mendeteksi ketidakcocokan, mekanisme watch pada kedua lengan, dan otoritas
koreksi yang setara. Lengan berselang-seling per pasangan, urutan diacak per
pasangan dengan benih tercatat. Satu-satunya perbedaan yang tersisa adalah
implementasi, cakupan kontrak, dan jalur koreksi. Itu memang objek penelitian.
Lihat Bab III §Kontrak Perbandingan yang Adil.

## 0.3 Mengapa tidak ada lengan poll?

Lengan poll adalah perancu yang ingin dihapus. Pada batch pendahuluan, selisih
deteksi 4,2–4,3 detik pada pemeriksa 5 detik menyusut menjadi 0,25–0,32 detik
pada pemeriksa 1 detik. Rancangan final memberi watch kepada kedua lengan;
pertanyaan poll dijawab sebagai konteks, bukan sebagai hasil final. Lihat Bab I
§Latar Belakang dan Bab II §Mengapa rancangan final watch-only.

## 0.4 Mengapa hanya 100 sel dan satu stack?

100 sel adalah matriks yang cukup untuk delapan perbandingan primer B–E
(4 skenario × 2 lengan × 10 pasangan), ditambah H dan I masing-masing 10 sel.
Satu stack dipakai karena kapasitas dan validitas ekologis; konsekuensinya
efek periode dan generalisasi terbatas. Ini studi kasus terkontrol, bukan
estimasi populasi. Lihat Bab III §Desain Penelitian dan Bab V §Keterbatasan.

## 0.5 Mengapa H memakai digest yang sama?

H menguji rollback referensi image, bukan build rusak. Perubahan tag tidak
mengubah digest; pull tag-only GHCR diblokir 403 pada apparatus ini, dan cabang
per sel disimpan sampai analisis. `bad_image_equals_good` true. GitOps 25,574
detik versus imperatif 1,507 detik; GitOps menunggu resync 30 detik. Lihat Bab IV
§Rollback Skenario H.

## 0.6 Mengapa biaya hanya 30 detik dan tidak presisi?

Prometheus di-scrape setiap 30 detik; snapshot resident dan inkremen counter
per sel karena itu resolution-limited. Sel nol bukan bukti nol kejadian. ArgoCD
resident adalah lantai bersama yang berjalan di kedua lengan, bukan delta
perlakuan. Angka yang dilaporkan: ArgoCD CPU 0,2215–0,2405 core dan memori
697,5–699,9 MiB; pemeriksa +26,7 MiB dan 0,010 CPU-s per sel. Ini biaya kontrol,
bukan TCO. Lihat Bab IV §Biaya Kontrol.

## 0.7 Mengapa I dianggap legitimate?

I mengubah nilai label non-selektor `app.kubernetes.io/part-of` yang ada di
manifest beku tetapi di luar kontrak pemeriksa imperatif. Pengamat memasukkannya;
pemeriksa tidak; GitOps memulihkannya 5/5 dengan median 2,391 detik, imperatif
0/5. I bukan metrik waktu primer; ia menunjukkan batas cakupan kontrak. Lihat
Bab III §Intervensi dan Skenario serta Bab IV §Cakupan Skenario I.

## 0.8 Apa kontribusi penelitian ini?

Kontribusi utamanya bukan ``GitOps lebih cepat''. Pertama, perbandingan
watch-only yang menyamakan manifest, pengamat, dan otoritas koreksi. Kedua,
bukti bahwa deteksi setara ketika kedua lengan watch, sehingga selisih besar
batch pendahuluan adalah polling penalty. Ketiga, pemisahan deteksi, pemulihan,
cakupan, rollback, dan biaya kontrol. Keempat, bukti cakupan I dan rollback H
yang menunjukkan keunggulan dan batas GitOps secara konkret. Lihat Bab V
§Kesimpulan dan §Peta Kapabilitas.

## 0.9 Apa yang akan dilakukan berikutnya?

Replikasi pada tiga stack terisolasi; perbandingan alat GitOps kedua; pengukuran
TCO dan jam orang; audit API server dan kebijakan keamanan; studi alur tinjauan;
serta perluasan cakupan label dan workload stateful. Lihat Bab V §Pekerjaan
Lanjutan.

# Bagian A — Rancangan final (watch-only, 100 sel)

## A1. Mengapa desain final watch-only?

Karena batch pendahuluan menunjukkan bahwa selisih besar sebagian berasal dari
* polling penalty*. Pada batch itu, pemeriksa imperatif 5 detik menghasilkan
selisih deteksi 4,2–4,3 detik; ketika pemeriksa dipercepat ke 1 detik,
selisihnya menyusut menjadi 0,25–0,32 detik. Rancangan final memberi *watch*
kepada kedua lengan, sehingga perbedaan yang tersisa dapat dibaca sebagai
perbedaan cakupan kontrak dan jalur koreksi, bukan perbedaan mekanisme pemicu.
Lihat Bab I §Latar Belakang dan Bab II §Mengapa rancangan final watch-only.

## A2. Apa yang membuat perbandingan ini apples-to-apples?

Empat hal disamakan. Pertama, satu manifest beku dengan SHA-256 dipakai kedua
lengan: GitOps memakainya di Git, imperatif memakai salinan baca-saja dengan byte
yang sama. Kedua, satu pengamat netral membaca *watch* dan keadaan penuh setiap
1 detik, tidak menulis ke klaster, dan memakai kontrak field yang sama; pengamat
adalah detektor. Ketiga, kedua lengan memakai *watch* terhadap empat sumber daya
kontrak yang sama. Keempat, otoritas koreksi setara: kedua lengan menerapkan
manifest beku yang sama untuk sumber daya yang terkena, tanpa identitas skenario
atau keputusan manusia. Lengan berselang-seling per pasangan, dan urutan lengan
diacak per pasangan dengan benih tercatat. Lihat Bab III §Kontrak Perbandingan
yang Adil.

## A3. Mengapa tidak ada lengan poll?

Lengan *poll* justru menjadi sumber perancu yang ingin dihapus. Pada batch
pendahuluan, selisih deteksi mengikuti interval pemeriksaan, bukan mekanisme
rekonsiliasi. Rancangan final tidak menguji *poll*; ia menguji dua implementasi
*watch* dengan manifest, pengamat, dan otoritas koreksi yang sama. Pertanyaan
tentang *poll* dijawab oleh batch pendahuluan sebagai konteks, bukan oleh batch
final.

## A4. Mengapa 100 sel?

Matriks final adalah 80 sel B–E (4 skenario × 2 lengan × 10 pengulangan), 10 sel
H (2 lengan × 5 pengulangan), dan 10 sel I (2 lengan × 5 pengulangan). Totalnya
100 sel. Tidak ada blok sensitivitas 5 detik, tidak ada lengan *poll*, dan tidak
ada skenario F, G, atau A pada rancangan final. Angka 100 adalah matriks desain,
bukan hasil.

## A5. Mengapa F, G, dan A dropped?

F adalah catatan protokol lama, G adalah kasus batas lama, dan A adalah kontrol
HPA lama. Ketiganya tidak menjawab pertanyaan *watch-only* tentang cakupan
kontrak dan jalur koreksi pada dua lengan yang sama. Data lama ketiganya tetap
berada di Lampiran sebagai konteks pendahuluan, bukan hasil final.

## A6. Mengapa skenario I?

I mengubah nilai label non-selektor `app.kubernetes.io/part-of` pada
`Deployment/invenio-web`. Label itu ada di manifest beku tetapi di luar kontrak
pemeriksa imperatif. Pengamat memasukkannya untuk I; pemeriksa imperatif tidak;
GitOps memulihkannya. Keberhasilan dan waktu cakupan dilaporkan terpisah dari
waktu deteksi dan pemulihan primer. I menunjukkan batas cakupan kontrak, bukan
keunggulan waktu universal. Lihat Bab III §Intervensi dan Skenario.

## A7. Mengapa H disebut rollback tag-only?

H mengembalikan referensi *image* ke $R_1$ dengan digest yang sama; perubahan tag
tidak mengubah digest. Pull *tag-only* dari GHCR diblokir 403 pada apparatus ini,
dan cabang per sel disimpan sampai analisis. Nilai `bad_image_equals_good` adalah
`true`. Median rollback GitOps 25,574 detik (rentang 21,9–28,9) dan imperatif
1,507 detik (1,27–1,53); GitOps menunggu jadwal *resync* 30 detik. H bukan uji
*build* rusak dan tidak boleh disebut sebagai kegagalan build. Lihat Bab III
§Protokol Rollback Skenario H dan Bab IV §Rollback Skenario H.

## A8. Biaya apa yang diukur?

CPU dan memori residen komponen kontrol: ArgoCD *application controller*, *repo
server*, *API server*, dan Redis untuk GitOps; proses pemeriksa dan *runbook*
untuk imperatif. Pengamat netral tidak dihitung sebagai biaya lengan. Saya juga
mencatat jumlah dan durasi rekonsiliasi, permintaan API, dan kejadian *watch*.
Nilai per lengan (50 sel per lengan): ArgoCD CPU median 0,2405 versus 0,2215
core; memori median 697,5 versus 699,9 MiB; *checker* CPU total 3,430 detik
(median 0,010 detik) dan RSS median 26,7 MiB. Rekonsiliasi: 1846 versus 1673;
durasi 1770 versus 2118; permintaan API 6274 versus 0; kejadian klaster 2497
versus 1654. Prometheus 30 detik, sehingga angka *resolution-limited*; sel nol
bukan bukti nol kejadian. ArgoCD resident adalah lantai bersama, bukan delta
perlakuan. Hosting Git, CI, penyimpanan, observabilitas, lisensi, waktu orang,
dan total biaya kepemilikan tidak diukur. Lihat Bab III §Batas Biaya dan Bab V
§Biaya dan Overhead.

## A9. Mengapa pengamat harus netral?

Karena pengamat yang merangkap pemeriksa akan membuat waktu deteksi sama dengan
sinyal pengendali menurut konstruksi. Pengamat yang hanya membaca satu lengan
juga membuat resolusi kedua lengan berbeda. Pengamat netral berada di luar jalur
koreksi, tidak menerima identitas skenario, dan mendeteksi ketidakcocokan pada
resolusi yang sama untuk kedua lengan. Sinyal pengendali $t_s$ dicatat sebagai
diagnostik, bukan sebagai definisi deteksi. Lihat Bab III §Pengamat Netral.

## A10. Apa definisi metrik final?

$t_d$ adalah observasi pertama pengamat atas ketidakcocokan kontrak. $t_s$ adalah
sinyal pengendali pertama (diagnostik). $t_a$ adalah penulisan API korektif
pertama (diagnostik). $t_r$ adalah pemulihan yang dikonfirmasi pengamat. $t_H$
adalah konvergensi rollback. Tidak ada `t_e = t_d` pada rancangan final; `t_e`
hanya konvensi batch pendahuluan. Lihat Bab III §Definisi Variabel dan Metrik.

## A11. Bagaimana urutan lengan dijalankan?

Kedua lengan berselang-seling dalam setiap pasangan skenario-pengulangan. Urutan
lengan diacak per pasangan dengan benih acak yang dicatat sebelum pengumpulan.
Pengulangan tidak sepenuhnya independen karena satu *stack* dan satu periode;
efek periode tetap ada dan dilaporkan sebagai keterbatasan.

## A12. Apa yang tidak boleh diklaim?

Tidak boleh mengklaim peringkat universal antara GitOps dan prosedur imperatif,
total biaya kepemilikan, temuan audit atau keamanan, hubungan kausal, atau
estimasi populasi. H bukan uji *build* rusak. I hanya cakupan satu label. Hasil
deskriptif, uji berpasangan, dan tabel biaya lengkap ada di Bab IV. Lihat Bab V
§Keterbatasan.

## A13. Apa status hasil batch final?

Batch final selesai: 100 sel terminal, 95 dianalisis, 5 sel I imperatif
*right-censored*. Deteksi 0,07–0,13 detik dan tidak signifikan di keempat
skenario (Holm p=1,000). Pemulihan B/C/E signifikan setelah Holm (p=0,0156); D
tidak signifikan (p=0,0684). Cakupan I: GitOps 5/5 median 2,391 detik,
imperatif 0/5. Rollback H: GitOps 25,574 detik, imperatif 1,507 detik. Biaya
residen ArgoCD: CPU median 0,2405 versus 0,2215 core; memori 697,5 versus 699,9
MiB; *checker* CPU total 3,430 detik (median 0,010) dan RSS median 26,7 MiB.
Lihat Bab IV dan Bab V §Temuan Utama.

## A14. Apa hasil uji berpasangan dan ukuran efeknya?

Sepuluh pasangan lengkap per perbandingan; Wilcoxon *signed-rank*; Holm atas
delapan perbandingan; *bootstrap* 2000 seed 20261203. Deteksi: median selisih
berpasangan +0,0047, -0,0126, +0,0009, dan +0,0094 detik; semua Holm p=1,000,
Cliff's delta 0,16; -0,26; 0,28; dan 0,22. Pemulihan: -1,1273, -1,1151,
-0,0848, dan -1,2273 detik; Holm p=0,0156 untuk B/C/E dan 0,0684 untuk D;
Cliff's delta -1,00; -1,00; -0,82; dan -0,96. B/C/E signifikan setelah Holm;
D borderline dan tidak signifikan; deteksi null. Median selisih berpasangan
berbeda dari selisih median pada tabel deskriptif. Lihat Bab IV
§Uji Berpasangan dan Ukuran Efek serta Lampiran B.

# Bagian B — Studi pendahuluan (210 sel + 80 sel)

Jawaban 1–22 di bawah ini berlaku untuk batch pendahuluan. Angka dan rujukan
bagiannya tidak menjadi hasil primer rancangan final; item lama yang tidak lagi
berlaku tetap diberi catatan.

## 1. Mengapa 210 sel, 211 baris mentah, dan 207 baris analisis?

210 sel adalah rencana 7 skenario × 2 mode × 15 pengulangan. Ada 211 baris
mentah karena satu sel, `gitops-C-r08`, gagal pada baseline pra-injeksi dan
diulang satu kali. Analisis menerima 207 baris dan mengecualikan empat baris
mentah; tiga sel tidak menghasilkan baris analisis, sedangkan `C-r08` tetap
dianalisis melalui `-retry1`. Lihat Lampiran A dan `experiments/DATA.md`.

## 2. Mengapa kesehatan layanan bukan hasil komparatif?

Kesehatan layanan adalah pemeriksaan pengaman sebelum injeksi dan pemeriksaan
setelah pemulihan. Status Running/Ready tidak diskor, tidak dibandingkan
antarmode, dan tidak masuk skor kecocokan konfigurasi. Menggabungkannya ke skor
akan mencampur kesetaraan field dengan kesehatan layanan. Lihat Bab I
§Rumusan Masalah, Bab III §Definisi Variabel dan Metrik, dan Bab IV
§Studi Pendahuluan.

## 3. Mengapa mode imperatif bukan baseline manusia?

Mode imperatif adalah runbook dan checker `kubectl` otomatis yang tetap. Ia
bekerja pada tingkat prosedur, bukan kecepatan operator manusia. Istilah
"prosedur manual" hanya bertahan sebagai sejarah proposal; naskah memakai
"prosedur imperatif otomatis" pada sebutan pertama lalu "mode imperatif".
Karena prosedurnya otomatis dan konservatif, perbedaan waktu yang menguntungkan
GitOps tidak dapat dijelaskan oleh kelambatan manusia. Waktu reaksi manusia
tidak diukur. Lihat Bab I dan Bab III.

## 4. Mengapa hanya satu stack?

Kapasitas yang tersedia hanya satu stack InvenioRDM penuh. Dua stack paralel
akan menggandakan kebutuhan dan mengubah validitas ekologis. Konsekuensinya,
perlakuan tidak terisolasi dari beban latar, dependensi bersama, dan efek
periode; ini keterbatasan yang dinyatakan, bukan efek yang diabaikan. Batch
pendahuluan menjalankan satu lengan lalu lengan lain; rancangan baru
berselang-seling per pasangan. Lihat Bab III dan Bab V.

## 5. Mengapa batch pendahuluan memakai urutan tetap?

Batch pendahuluan mengundi urutan mode satu kali: GitOps lalu imperatif. Urutan
skenario yang terwujud adalah E, A, G, D, C, F, B. Pengulangan berjalan
berurutan dan tidak diacak ulang per blok. Karena urutan mode tetap, efek
periode tidak dapat dipisahkan sepenuhnya dari efek mode. Rancangan baru tidak
memakai urutan tetap: lengan berselang-seling per pasangan, dan urutan lengan
diacak per pasangan dengan benih tercatat. Pengulangan tetap tidak sepenuhnya
independen karena satu stack dan satu periode; nilai p adalah ringkasan
deskriptif, bukan estimasi kausal atau estimasi populasi. Lihat A11, Bab III
§Desain Penelitian, dan Bab IV §Validitas dan Batas Kepercayaan.

## 6. Mengapa satu pertanyaan penelitian dengan dua metrik?

Rancangan final tidak memakai pertanyaan penelitian sebagai rumusan utama. Rumusan baru adalah tujuan analisis tiga dimensi: mekanisme rekonsiliasi,
ketepatan waktu deteksi/pemulihan/rollback, dan biaya kontrol. Lihat A2 dan
Bab I §Rumusan Masalah. Jawaban lama tentang dua metrik hanya berlaku untuk
batch pendahuluan.

## 7. Mengapa selisih deteksi 4,2–4,3 detik?

Pemeriksa imperatif membaca keadaan setiap 5 detik, sedangkan pencatat membaca
setiap 1 detik. Jadwal pengamatan saja dapat menghasilkan selisih hampir 5
detik; selisih teramati 4,2–4,3 detik konsisten dengan kedua selang itu.
Karena mode dan selang pengamatan berubah bersama, data ini tidak dapat
memisahkan kecepatan respons pengendali dari selang pengamatan. Temuan yang
dapat dipertahankan adalah bahwa deteksi dibatasi oleh seberapa sering keadaan
dibaca, bukan bahwa GitOps secara inheren lebih cepat. Uji tindak lanjut dengan
pemeriksa 1 detik menurunkan selisih menjadi 0,25–0,32 detik; lihat pertanyaan
21. Lihat Bab IV §Studi Pendahuluan dan Bab V §Temuan Utama.

## 8. Mengapa pemulihan B tidak disebut perbedaan yang jelas?

Pemulihan tidak seragam. Selisih median paling besar pada D, yaitu 5,08 detik.
Pada B, C, dan E selisihnya sekitar 3 detik: 2,98; 2,99; dan 3,03 detik. Pada B,
ukuran efek 0,48 dengan interval kepercayaan 95% [−0,08; 1,00] yang mencakup
nol, sehingga selisihnya tidak dibaca sebagai perbedaan yang jelas. Pada C,
ukuran efek 0,75 melemah menjadi 0,64 ketika satu percobaan yang dikecualikan
disertakan; arahnya tetap positif tetapi tidak stabil. Pada E, ukuran efek 0,86
lebih konsisten daripada B, tetapi bukan 5 detik seperti D. Jangan menggabungkan
E dengan D. Lihat Bab IV §Studi Pendahuluan dan Lampiran B Tabel B.3–B.4.

## 9. Apakah G membuktikan ArgoCD gagal atau masalah izin?

Tidak. G menunjukkan anotasi SealedSecret tidak kembali ke desired state dalam
300 detik pada mode GitOps; skor kecocokan tetap 75 dan 15 pengamatan berhenti
sebelum peristiwa. Mekanisme yang paling mungkin adalah cakupan diff dan
client-side apply, tetapi mekanisme itu tidak diukur. Status lama batch pendahuluan adalah `unattributed`; rancangan baru tidak memakai status itu, dan tidak ada bukti masalah izin. Pelajaran praktisnya adalah
cakupan field: rekonsiliasi hanya menegakkan field yang benar-benar dikelola
pengendali. G adalah kasus batas deskriptif, bukan uji self-heal ArgoCD. Lihat
Bab IV §Analisis Kasus Batas Skenario G.

## 10. Mengapa pemeriksaan kecocokan konfigurasi bukan hasil komparatif?

Pemeriksaan itu memastikan manipulasi bekerja: skor 100 berarti keempat sumber
daya terpilih cocok dengan deklarasi, dan satu ketidakcocokan menghasilkan 75.
Pemeriksa dan evaluator memakai kontrak yang sama, sehingga B–F harus kembali
ke 100 bila prosedur bekerja. Tabel audit ada di Lampiran A dan tidak diuji
antarmode. Lihat Bab III §Definisi Variabel dan Metrik dan Lampiran A
§Audit Pemeriksaan Kecocokan Konfigurasi.

## 11. Mengapa ada keluarga 12 perbandingan dan koreksi Holm?

Keluarga uji ditetapkan sebelum koleksi: empat skenario efikasi B–E × tiga
metrik waktu (deteksi, bukti, pemulihan) = 12. Holm mengendalikan family-wise
error pada keluarga itu. A, F, dan G tidak ditambahkan ke keluarga. Bukti tetap
diuji sebagai diagnostik karena keluarga itu sudah ditetapkan sebelum
pengumpulan; jangan membacanya sebagai metrik utama atau keunggulan. Di naskah,
angka p dan nama uji ditempatkan di Lampiran B; Bab IV hanya memakai median.
Lihat Bab III §Analisis Data dan Lampiran B.

## 12. Mengapa C dan D memakai Mann–Whitney?

Wilcoxon hanya dipakai bila setiap blok skenario–pengulangan memiliki kedua mode
dan kedua nilai teramati. Pada C, pasangan lengkap tidak terbentuk; pada D
deteksi dan bukti juga tidak. Aturan fallback ditetapkan sebelum analisis,
bukan dipilih setelah melihat hasil. Lihat Lampiran B Tabel B.2.

## 13. Mengapa ada 15 pengamatan pemulihan yang berhenti sebelum peristiwa?

Sepuluh terjadi pada blok waktu dan lima pada blok kecocokan; seluruhnya berasal
dari mode GitOps pada skenario G. Pengamatan itu tidak mencapai titik akhir
dalam horizon 300 detik, jadi dilaporkan berhenti sebelum peristiwa, bukan
kegagalan instrumen dan bukan nilai nol. Tidak ada imputasi. Lihat Bab IV
§Analisis Kasus Batas Skenario G dan Lampiran B §Pengamatan yang Berhenti Sebelum Peristiwa dan
Analisis Kelangsungan Hidup.

## 14. Mengapa ada empat baris dengan `t_e < t_d` pada batch pendahuluan?

Batch pendahuluan memakai `t_e` sebagai sinyal pengendali, sehingga `t_e` dapat
selesai sebelum `t_d` yang dibaca pencatat. Selisih bertanda dilaporkan apa
adanya, tidak dibulatkan menjadi nol. Empat baris itu semuanya GitOps:
B-r02, B-r06, C-r04, E-r04. Rancangan baru tidak memakai konstruksi ini:
`t_d` adalah observasi pengamat atas ketidakcocokan, dan sinyal pengendali
dicatat sebagai `t_s`. Lihat A3, Bab III §Definisi Variabel dan Metrik, dan
Lampiran B §Rumus dan Definisi Teknis.

## 15. Apa yang tidak dibuktikan oleh kesetaraan konfigurasi?

Kesetaraan tidak membuktikan kebenaran semantik, keamanan, atau kualitas
deklarasi. Kedua mode dapat mencapai kondisi identik dan sama-sama salah bila
deklarasi sumbernya keliru. Pemeriksaan kecocokan juga tidak menilai kesehatan
layanan secara umum. Lihat Bab V §Keterbatasan.

## 16. Apakah atribusi pelaku perubahan diukur?

Tidak. Atribusi memerlukan audit API server untuk menghubungkan perubahan dengan
pelakunya. Audit itu tidak tersedia pada apparatus ini, sehingga atribusi
dilaporkan sebagai keterbatasan dan pekerjaan lanjutan, bukan hasil. Lihat Bab V
§Keterbatasan.

## 17. Apakah biaya sudah diukur?

Batch pendahuluan tidak mengukur biaya. Rancangan final mengukur 50 sel per
lengan: ArgoCD CPU median 0,2405 versus 0,2215 core dan memori 697,5 versus
699,9 MiB; pemeriksa CPU total 3,430 detik (median 0,010 detik) dan RSS median
26,7 MiB. Rekonsiliasi 1846 versus 1673; durasi 1770 versus 2118; API 6274
versus 0; kejadian klaster 2497 versus 1654. Prometheus 30 detik, jadi angka
resolution-limited; sel nol bukan bukti nol kejadian. ArgoCD resident adalah
lantai bersama, bukan delta perlakuan. Hosting Git, CI, penyimpanan,
observabilitas, waktu orang, dan total biaya kepemilikan tidak diukur. Lihat A8
dan Bab V §Biaya dan Overhead.

## 18. Apakah kolaborasi, waktu tinjauan, audit, dan kepemilikan insiden diukur?

Tidak. Aspek-aspek itu mungkin membaik dengan GitOps, tetapi penelitian ini
hanya mengukur waktu deteksi, waktu pemulihan, dan kecocokan field. Bab V
§Aspek yang Tidak Diukur menyarankan studi kualitatif atau campuran untuk
mengukurnya. Jangan menyajikan aspek itu sebagai temuan. Lihat Bab V.

## 19. Apa satu kalimat yang harus diingat penguji?

Pada setup ini, deteksi kedua implementasi watch setara (0,07–0,13 detik, tidak
signifikan); pemulihan imperatif lebih cepat di B/C/E dan signifikan setelah
Holm, sedangkan D tidak; GitOps menang cakupan I 5/5 versus 0/5; rollback GitOps
25,574 detik versus imperatif 1,507 detik karena menunggu resync 30 detik; biaya
ArgoCD resident adalah lantai bersama. Keunggulan GitOps pada studi ini adalah
cakupan, audit, dan konsistensi deklaratif, bukan kecepatan mentah.

## 20. Apakah refactor kode setelah koleksi membatalkan hasil?

Tidak. Apparatus koleksi ditetapkan pada `3572f3c`; kode `HEAD` bukan revisi
koleksi. Refactor pasca-koleksi diuji dengan suite tes inti (505 tes di `HEAD`;
502 tes saat refactor) + 9 tes sensitivity, keluaran analisis yang ditetapkan
identik, dan dry-run 210 sel. Untuk mengaudit angka, gunakan keluaran yang
ditetapkan dan data mentah, bukan menjalankan ulang koleksi. Lihat
`experiments/REVISIONS.md`.

## 21. Apa hasil uji tindak lanjut dengan selang 1 detik?

Batch `matched1s-20261127b` merencanakan 80 sel (B–E, dua mode, 10 pengulangan)
dengan pemeriksa dan pencatat 1 detik serta urutan berselang-seling. Dari 80 sel
terminal, 79 dianalisis; satu sel imperatif C gagal sebelum injeksi karena API
Kubernetes time-out, sehingga tidak menghasilkan baris analisis dan tidak
diimputasi. Selisih deteksi menyusut dari 4,2–4,3 detik pada selang 5 detik
menjadi 0,25–0,32 detik; ini mendukung penjelasan bahwa deteksi sebagian besar
mengikuti selang pengamatan. Pemulihan tetap bergantung skenario: B dan E hampir
sama, C lebih cepat pada mode imperatif sekitar 1,1 detik, dan D lebih cepat pada
GitOps sekitar 1,0 detik. Deteksi D GitOps hanya memiliki dua nilai teramati,
sehingga tidak dilaporkan. Batch ini memakai HPA dengan metrik CPU saja
(perubahan apparatus), satu stack, dan tidak digabungkan dengan batch 210 sel.
Uji lengkap dan ukuran efek ada di `experiments/analysis-matched1s-20261127b/live_tests.tex`
dan `live_effects.tex`; slide utama hanya memuat median. Lihat
`experiments/analysis-matched1s-20261127b/live_analysis.json` dan Bab V.

## 22. Apa pekerjaan lanjutan setelah tindak lanjut?

Prioritas rancangan baru: menganalisis batch baru dan mereplikasinya pada
sekurang-kurangnya tiga stack terisolasi; membandingkan alat GitOps kedua,
misalnya Flux; mengukur total biaya kepemilikan dan jam orang; mengaktifkan audit
API server serta pengujian kebijakan keamanan; studi kualitatif atau campuran
untuk alur tinjauan dan kolaborasi; serta menguji workload stateful dan stateless.
Subset selang 1 detik dari batch pendahuluan sudah dijalankan, tetapi bukan data
primer rancangan baru. Lihat Bab V §Pekerjaan Lanjutan.

## Bukti, kode, dan reproduksi

### Di mana bukti angkanya?

- Sesi pengumpulan `formal-20261029`: 210 sel terminal, 211 baris mentah, 207
  baris analisis, dan 4 baris dikecualikan (2 kegagalan instrumentasi, 1
  kegagalan baseline yang diulang, 1 penghentian sesi).
- Batch tindak lanjut `matched1s-20261127b`: 80 sel direncanakan, 80 terminal,
  79 dianalisis, 1 kegagalan instrumentasi (imperatif C-r02, API Kubernetes
  time-out sebelum injeksi); keluaran di
  `experiments/analysis-matched1s-20261127b/`.
- Peta klaim: `docs/reproducibility/claim-traceability.md`.
- Keluaran beku: `experiments/analysis-formal-20261029/` (tujuh berkas, termasuk
  `live_analysis.json`); data mentah dan keluaran itu tersimpan lokal dan
  diabaikan Git.

### Identitas yang ditetapkan

| Peran | Tag | Commit |
|---|---|---|
| Apparatus koleksi | `thesis-collection-20261029` | `3572f3c` |
| Analisis primer | `thesis-analysis-20261030` | `a1d43ea` |
| Analisis sensitivitas | `thesis-sensitivity-20261030` | `6cfc99e` |

`HEAD` adalah kode pasca-koleksi. Angka primer berasal dari keluaran beku, bukan
dari menjalankan ulang apparatus.

Batch tindak lanjut `matched1s-20261127b` memakai revisi sumber `2aff56d8` dan
render SHA-256 `ffff8d73b5a7ba09324582928a1a5e6597c30f1430d185bc38dc852aac541efa`.
Batch pertama `matched1s-20261127` tidak dianalisis karena revisi `81ddd25` tidak
cocok dengan render itu. Data mentah dan keluaran analisis batch tindak
lanjut tersimpan lokal dan diabaikan Git.

### Perintah reproduksi analisis

Dari akar repository:

```bash
D=experiments/formal-20261029
python3 experiments/analysis/analyze_live.py \
  --in $D/formal-20261029.analysis.jsonl \
  --rows $D/formal-20261029.rows.jsonl \
  --out /tmp/formal-20261029-rerun \
  --bootstrap 2000 --seed 20261029 --alpha 0.05
```

Nilai `--seed 20261029` harus dipakai; nilai bawaan kode adalah `20261027`,
sehingga tanpa flag itu interval bootstrap dan keluaran tidak identik dengan
paket beku. Setelah perintah itu:

```bash
diff -r experiments/analysis-formal-20261029 /tmp/formal-20261029-rerun
```

Satu-satunya perbedaan yang diharapkan adalah `SHA256SUMS` yang tidak ditulis
oleh analyzer. Tujuh keluaran lain harus identik. Lihat `experiments/DATA.md`
§Reproduksi Analisis.

Untuk batch tindak lanjut:

```bash
B=experiments/live/runs/matched1s-20261127b
python3 experiments/analysis/analyze_live.py \
  --in $B/matched1s-20261127b.analysis.jsonl \
  --rows $B/matched1s-20261127b.rows.jsonl \
  --out /tmp/matched1s-20261127b-rerun \
  --bootstrap 2000 --seed 20261127 --alpha 0.05
```

Bandingkan hasilnya dengan paket beku `experiments/analysis-matched1s-20261127b/`.

### Verifikasi data mentah

```bash
cd experiments/formal-20261029
shasum -a 256 -c SHA256SUMS
```

Hasil yang diharapkan: 3.024 baris `OK`, 0 gagal. Checkout tanpa data mentah
dapat memverifikasi kode dan tes, tetapi tidak dapat menghitung ulang angka
teramati.

### Analisis sensitivitas

```bash
python3 experiments/sensitivity/c_r02_sensitivity.py \
  --out /tmp/c-r02-sensitivity.json
```

Skrip ini tidak menulis ke direktori beku. Nilai sensitivitas tidak memiliki
berkas keluaran yang dikomit, sehingga statusnya dicatat sebagai gap yang dapat
direproduksi di `docs/reproducibility/claim-traceability.md`.

### Tes instrumen

```bash
python3 -m unittest discover -s experiments/tests -q                    # 505 tes
python3 -m unittest discover -s experiments/sensitivity -p 'test_*.py' -q  # 9 tes
```

`experiments/DATA.md` mencatat 492 tes dari verifikasi 2026-11-19; suite
bertambah setelah refactor. Angka 505 adalah hasil perintah di atas pada `HEAD`.

## 5-minute code walkthrough

Use this order when an examiner asks to see the apparatus. Timings are targets,
not claims; stop at the collection boundary.

| Time | Show | Say |
|---|---|---|
| 0:00 | `git rev-parse 'thesis-collection-20261029^{commit}'` and `'thesis-analysis-20261030^{commit}'` | Collection and analysis are separate; `HEAD` is post-collection. |
| 0:40 | `experiments/live/harness.py` (`build_contract`, `score`, baseline gate) | The contract is fixed; score 100 is the recovery predicate. |
| 1:40 | `experiments/live/harness.py` timing endpoints and `experiments/live/sampling.py` | Batch pendahuluan: `t_d`, `t_e`, `t_r`; rancangan baru: `t_d` observer, `t_s` controller signal, `t_a` first write, `t_r` recovery; no imputation; 1 s observer, 5 s sensitivity. |
| 2:30 | `experiments/analysis/analyze_live.py` (`analyze`, `_r1_entries`, `_comparison`, `holm_adjust`) | The analyzer selects B–E, applies the fixed fallback rule, and keeps the configuration check descriptive. |
| 3:30 | `experiments/analysis/rq2_report.py` and `docs/defense/source-map.md` | The thesis view selects the timing fields, derives `t_r - t_d`, and maps the historical `env=manual` alias to the imperative mode while preserving `legacy_env=manual`. |
| 4:30 | `experiments/formal-20261029/PROVENANCE.json` and `experiments/DATA.md` | Raw rows and analysis outputs are local; the checkout documents and tests the code, not a recomputation of observed numbers. |

Never edit the analyzer or the collection modules during a walkthrough. If a
live rerun is requested, stop: a new collection session needs new approval, a
new identity, and a new apparatus identity.

## Mock exam bank — 12 pertanyaan

Gunakan bank ini untuk mock exam 20–25 menit. Jawaban singkat ada di Bagian 0
dan Bagian A; jangan membaca angka dari slide tanpa menyebut sumbernya.

1. **Kalau GitOps lebih lambat, apa gunanya?** → Deteksi setara; pemulihan
   imperatif lebih cepat; GitOps menang cakupan I dan audit/konsistensi
   deklaratif yang dijelaskan secara mekanisme. Bukti: Bab IV §Uji Berpasangan,
   §Cakupan I; Bab V §Peta Kapabilitas.
2. **Apakah perbandingan ini apples-to-apples?** → Manifest, pengamat, watch,
   otoritas koreksi sama; urutan acak per pasangan. Bukti: Bab III §Kontrak
   Perbandingan yang Adil.
3. **Mengapa tidak ada lengan poll?** → Polling penalty batch pendahuluan:
   4,2–4,3 dtk pada 5 dtk, 0,25–0,32 dtk pada 1 dtk. Bukti: Bab I §Latar
   Belakang; Bab II §Mengapa rancangan final watch-only.
4. **Mengapa 100 sel, bukan 210?** → 80 sel B–E (10 pasangan), 10 H, 10 I;
   delapan perbandingan primer. Bukti: Bab III §Desain Penelitian.
5. **Mengapa hanya satu stack?** → Kapasitas dan validitas ekologis; efek
   periode dan generalisasi terbatas. Bukti: Bab III; Bab V §Keterbatasan.
6. **Mengapa H memakai digest sama?** → Rollback referensi image, bukan build
   rusak; tag-only GHCR 403; `bad_image_equals_good` true. Bukti: Bab IV
   §Rollback H.
7. **Mengapa biaya tidak presisi?** → Prometheus 30 dtk; counter resolution-
   limited; sel nol bukan nol kejadian; ArgoCD resident lantai bersama. Bukti:
   Bab IV §Biaya Kontrol.
8. **Mengapa I legitimate?** → Label ada di manifest tetapi di luar kontrak
   pemeriksa; I menguji cakupan, bukan waktu primer. Bukti: Bab III
   §Intervensi; Bab IV §Cakupan I.
9. **Apa kontribusi utama?** → Perbandingan watch-only yang adil; deteksi
   setara; pemisahan deteksi/pemulihan/cakupan/rollback/biaya; bukti cakupan
   dan rollback. Bukti: Bab V §Kesimpulan.
10. **Apa yang tidak diukur?** → Audit, alur tinjauan, kebijakan keamanan, TCO,
    waktu orang. Bukti: Bab V §Aspek yang Tidak Diukur.
11. **Apa keterbatasan terbesar?** → Satu stack/ArgoCD; 95/100 dianalisis; 5 I
    imperatif right-censored; I satu label; H satu jenis rollback. Bukti:
    Bab V §Keterbatasan.
12. **Apa pekerjaan lanjutan?** → Replikasi tiga stack, alat GitOps kedua, TCO,
    audit API/keamanan, studi tinjauan, cakupan label dan workload stateful.
    Bukti: Bab V §Pekerjaan Lanjutan.
