# Defense Q&A — ringkas dan dapat dilacak

Dokumen ini adalah alat latihan sidang, bukan bagian dari naskah skripsi. Bagian
A membahas rancangan baru yang mechanism-first dan apples-to-apples. Bagian B
membahas batch pendahuluan 210 sel dan tindak lanjut 80 sel; angka di Bagian B
bukan hasil primer rancangan baru dan tidak boleh dipakai untuk menjawab tujuan
penelitian baru.

Catatan istilah: kode dan keluaran beku masih memakai nama field internal serta
alias historis `env=manual`. Nama itu adalah nama teknis, bukan metrik naskah.
Naskah dan deck memakai "lengan", "pemeriksaan kecocokan konfigurasi", serta
"pengamat netral".

# Bagian A — Rancangan baru (apples-to-apples)

## A1. Mengapa sinyal pengendali bisa sekitar 1 detik meski `timeout.reconciliation` 30 detik?

Karena 30 detik adalah interval *resync* periodik, bukan satu-satunya pemicu
perbandingan. Pada ArgoCD v2.12.0, *live state cache* berlangganan pembaruan
objek; ketika objek berubah, `liveStateCache` memanggil `handleObjectUpdated`,
lalu `requestAppRefresh`, `processAppRefreshQueueItem`, dan `CompareAppState`.
Hasil perbandingan dapat memicu `autoSync` atau `selfHeal`. Jalur *watch* karena
itu dapat mendahului jadwal periodik. Nilai 30 detik adalah konfigurasi apparatus
dari `k8s/infra/argocd/patches/argocd-cm.yaml`, bukan hasil pengukuran batch
pendahuluan. Rancangan baru mengukur ketidakcocokan oleh pengamat netral dan
mencatat sinyal pengendali sebagai $t_s$; nilai aktualnya belum ada dan ditandai
`TBD`. Lihat Bab II §Mekanisme Rekonsiliasi dan Bab III §Kontrak Perbandingan
yang Adil.

## A2. Apa yang membuat perbandingan ini apples-to-apples sekarang?

Tiga hal disamakan. Pertama, satu manifest beku dengan SHA-256 dipakai kedua
lengan: GitOps memakainya di Git, imperatif memakai salinan baca-saja dengan byte
yang sama. Kedua, satu pengamat netral membaca *watch* dan keadaan penuh setiap
1 detik, tidak menulis ke klaster, dan memakai kontrak field yang sama; pengamat
adalah detektor. Ketiga, otoritas koreksi setara: kedua lengan menerapkan
manifest beku yang sama untuk sumber daya yang terkena, tanpa identitas skenario
atau keputusan manusia. Pemeriksa imperatif terpisah dari pengamat dan berjalan
pada 1 detik primer; sensitivitas 5 detik hanya untuk B--E. Lengan
berselang-seling per pasangan, dan urutan lengan diacak per pasangan dengan
benih tercatat. Lihat Bab III §Kontrak Perbandingan yang Adil.

## A3. Mengapa pengamat harus netral?

Karena pengamat yang merangkap pemeriksa akan membuat waktu deteksi sama dengan
sinyal pengendali menurut konstruksi. Pengamat yang hanya membaca satu lengan
juga membuat resolusi kedua lengan berbeda. Pengamat netral berada di luar jalur
koreksi, tidak menerima identitas skenario, dan mendeteksi ketidakcocokan pada
resolusi yang sama untuk kedua lengan. Sinyal pengendali $t_s$ dicatat sebagai
diagnostik, bukan sebagai definisi deteksi. Lihat Bab III §Pengamat Netral.

## A4. Mengapa kedua lengan memakai manifest yang sama?

Supaya perbedaan hasil tidak berasal dari deklarasi yang berbeda. Kalau manifest
kedua lengan berbeda, selisih waktu bisa berasal dari nilai acuan, bukan dari
mekanisme. Dengan manifest yang sama, yang tetap berbeda adalah cara membandingkan,
cara memicu perbandingan, dan cara menerapkan manifest. Kedua lengan menerapkan
manifest beku yang sama untuk sumber daya yang terkena; objek yang hilang dibuat
ulang karena manifest diterapkan pada objek yang tidak ada. Itu memang objek
penelitian. Lihat Bab III §Manifest Beku yang Sama.

## A5. Biaya apa yang diukur?

Hanya biaya kontrol dalam batas eksperimen: CPU dan memori komponen kontrol
ArgoCD (application controller, repo server, API server, Redis) untuk lengan
GitOps, dan proses pemeriksa serta runbook untuk lengan imperatif. Hosting Git,
CI, registry, penyimpanan, observabilitas, lisensi, waktu orang, pelatihan, dan
kapasitas cadangan tidak diukur. Jadi hasilnya bukan total biaya kepemilikan.
Angka batch baru masih `TBD`. Lihat Bab III §Batas Biaya dan Bab V §Biaya dan
Overhead.

## A6. Mengapa rollback diukur tetapi audit dan keamanan tidak?

Rollback punya keadaan acuan yang jelas dan dapat diperiksa: keadaan harus kembali
cocok dengan manifest sebelumnya $R_1$ setelah rollback dipicu. Protokolnya
terbatas dan dapat diulang, sehingga waktu serta keberhasilannya bisa diukur.
Audit memerlukan audit API server untuk menghubungkan perubahan *out-of-band*
dengan pelakunya; apparatus ini tidak menyediakannya. Keamanan adalah sifat isi
manifest dan kebijakan klaster, bukan waktu rekonsiliasi, sehingga tidak dapat
disimpulkan dari kesetaraan field. Peta kapabilitas menandai rollback `terukur`,
audit dan alur tinjauan `dijelaskan secara mekanisme`, serta kebijakan keamanan
`diasumsikan dari literatur`; audit dan keamanan tidak boleh disajikan sebagai
temuan. Lihat Bab V §Peta Kapabilitas.

## A7. Apa status hasil batch baru?

Batch baru belum dianalisis pada saat naskah ini disusun. Seluruh angka hasil
utama, rollback, dan biaya ditandai `TBD`. Tidak ada imputasi, tidak ada
perkiraan, dan tidak ada klaim populasi atau kausal sebelum data dianalisis.
Lihat Bab IV dan Bab V §Temuan Utama.

## A8. Apa perbedaan rancangan baru dengan batch pendahuluan?

Batch pendahuluan memakai pemeriksa imperatif 5 detik dan pencatat 1 detik,
sehingga selisih deteksi sebagian berasal dari resolusi pengamatan. Batch itu
juga belum menyamakan manifest dan otoritas koreksi secara penuh, dan belum
mengukur rollback serta biaya kontrol. Rancangan baru menyamakan manifest,
pengamat, dan otoritas koreksi; memakai 1 detik sebagai kondisi primer dan 5 detik
sebagai sensitivitas B--E; menambahkan rollback H; serta membatasi biaya kontrol.
Matriksnya 180 sel: 140 sel 1 detik (B--H, dua lengan, sepuluh pengulangan) dan
40 sel 5 detik (B--E, dua lengan, lima pengulangan). Keluarga primer adalah B--E
(delapan perbandingan); F catatan protokol/deskriptif; G kasus batas; H rollback
terpisah. Lengan berselang-seling, dan urutan lengan diacak per pasangan dengan
benih tercatat. Batch pendahuluan tetap dilaporkan sebagai konteks di Bab IV
§Studi Pendahuluan dan Lampiran.

## A9. Bagaimana rollback H didefinisikan?

Kondisi awal diverifikasi terhadap $R_1$. Perubahan disengaja $R_2$ diterapkan
dan dipastikan teramati oleh pengamat. Rollback kemudian dipicu pada $t_{0,H}$:
lengan GitOps mengembalikan Git ke $R_1$ lalu ArgoCD merekonsiliasi; lengan
imperatif menjalankan runbook yang menerapkan $R_1$ dari salinan beku. Waktu
rollback adalah $t_H-t_{0,H}$, yaitu kecocokan penuh pertama dengan $R_1$ yang
dikonfirmasi observasi berikutnya. Keberhasilan dan intervensi manusia dicatat
terpisah. H tidak digabung dengan keluarga B--E. Lihat Bab III §Protokol Rollback
Skenario H.

## A10. Apa arti 1 detik primer dan 5 detik sensitivitas?

Kondisi primer memakai pemeriksa imperatif 1 detik dan pengamat 1 detik pada 140
sel (B--H, dua lengan, sepuluh pengulangan). Analisis sensitivitas B--E memakai
blok terpisah dengan pemeriksa 5 detik pada 40 sel (B--E, dua lengan, lima
pengulangan); hasilnya tidak digabung dengan kondisi primer, tetapi dibandingkan
arah dan besarnya untuk menunjukkan seberapa besar selisih berasal dari interval
pemeriksaan. Lihat Bab III §Analisis Data.

## A11. Apa yang tidak boleh diklaim?

Tidak boleh mengklaim peringkat universal antara GitOps dan prosedur imperatif,
total biaya kepemilikan, temuan audit atau keamanan, hubungan kausal, atau
estimasi populasi. Skenario G tidak boleh dipakai sebagai bukti kegagalan seluruh
*self-heal* ArgoCD. Hasil batch baru belum ada dan tetap `TBD` sampai analisis
selesai. Lihat Bab V §Keterbatasan.

## A12. Apa yang terjadi pada skenario G?

G menambahkan anotasi metadata pada SealedSecret; nilai `spec.encryptedData`
tidak dibaca atau ditulis. Mekanisme yang paling mungkin adalah ArgoCD tidak
memperlakukan anotasi tambahan sebagai drift terkelola karena cakupan *diff* dan
*client-side apply*, tetapi mekanisme itu tidak diukur. G dilaporkan deskriptif,
bukan sebagai uji *self-heal* atau bukti masalah izin. Hasil batch baru masih
`TBD`. Lihat Bab III §Intervensi dan Skenario serta Bab IV §Analisis Kasus Batas
Skenario G.

## A13. Bagaimana urutan lengan dijalankan?

Kedua lengan berselang-seling dalam setiap pasangan skenario-pengulangan. Urutan
lengan diacak per pasangan dengan benih acak yang dicatat sebelum pengumpulan.
Pengulangan tidak sepenuhnya independen karena satu *stack* dan satu periode;
efek periode tetap ada dan dilaporkan sebagai keterbatasan. Ini berbeda dari
batch pendahuluan yang menjalankan seluruh satu lengan lalu lengan lain. Lihat
Bab III §Desain Penelitian dan §Ancaman terhadap Validitas.

# Bagian B — Studi pendahuluan (210 sel + 80 sel)

Jawaban 1–22 di bawah ini berlaku untuk batch pendahuluan. Angka dan rujukan
bagiannya tidak menjadi hasil primer rancangan baru. Item yang tidak lagi berlaku
ditandai `TBD`.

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
deskriptif, bukan estimasi kausal atau estimasi populasi. Lihat A13, Bab III
§Desain Penelitian, dan Bab IV §Validitas dan Batas Kepercayaan.

## 6. Mengapa satu pertanyaan penelitian dengan dua metrik?

`TBD` — rancangan baru tidak memakai pertanyaan penelitian sebagai rumusan
utama. Rumusan baru adalah tujuan analisis tiga dimensi: mekanisme rekonsiliasi,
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

`TBD` — batch pendahuluan tidak mengukur biaya. Rancangan baru mengukur biaya
kontrol terbatas: CPU dan memori komponen kontrol ArgoCD serta proses pemeriksa
dan runbook. Angka batch baru belum tersedia dan ditandai `TBD`. Hosting Git, CI,
penyimpanan, observabilitas, waktu orang, dan total biaya kepemilikan tidak
diukur. Lihat A5 dan Bab V §Biaya dan Overhead.

## 18. Apakah kolaborasi, waktu tinjauan, audit, dan kepemilikan insiden diukur?

Tidak. Aspek-aspek itu mungkin membaik dengan GitOps, tetapi penelitian ini
hanya mengukur waktu deteksi, waktu pemulihan, dan kecocokan field. Bab V
§Aspek yang Tidak Diukur menyarankan studi kualitatif atau campuran untuk
mengukurnya. Jangan menyajikan aspek itu sebagai temuan. Lihat Bab V.

## 19. Apa satu kalimat yang harus diingat penguji?

`TBD` — kalimat kunci menunggu hasil batch baru. Untuk batch pendahuluan,
ringkasannya adalah: deteksi mengikuti selang pengamatan, pemulihan bergantung
jalur koreksi, dan rekonsiliasi hanya menegakkan field yang dicakup pengendali.
Kalimat itu tidak boleh dipakai sebagai kesimpulan rancangan baru.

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
