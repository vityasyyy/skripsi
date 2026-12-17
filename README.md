# Skripsi: Perbandingan Terkontrol Prosedur Imperatif dan GitOps pada Klaster Kubernetes

> Studi Kasus InvenioRDM | Departemen Ilmu Komputer dan Elektronika, FMIPA UGM

Repositori ini berisi naskah LaTeX skripsi, slide sidang, dan apparatus eksperimen terkontrol untuk membandingkan prosedur imperatif otomatis berbasis `kubectl` (*imperative-watch*) dan GitOps berbasis ArgoCD v2.12.0 dalam menangani *configuration drift* pada *stack* multi-service InvenioRDM (26 objek Kubernetes).

## Ringkasan Artefak

| Artefak | Lokasi | Ringkasan |
|---|---|---|
| Naskah Skripsi | [`content/skripsi/main.pdf`](content/skripsi/main.pdf) | 63 halaman (Bab I–V + Lampiran A), 5 diagram vektor TikZ, blok kode ArgoCD v2.12.0 |
| Slide Sidang | [`presentation/skripsi/main.pdf`](presentation/skripsi/main.pdf) | 22 slide (13 utama + 9 backup), naskah bicara di [`presentation/skripsi/contents/script.md`](presentation/skripsi/contents/script.md) |
| Apparatus Eksperimen | [`experiments/README.md`](experiments/README.md) | 100 percobaan *watch-only* (`apples-live-20261203`) + 5 verifikasi *webhook* (`webhook-rollback-20261210c`) |
| Bank Q&A Sidang | [`docs/defense/qa.md`](docs/defense/qa.md) | Pertanyaan dan jawaban sidang berbasis bukti |
| Manifest *Stack* Uji | [invenio-rdm-gitops](https://github.com/vityasyyy/invenio-rdm-gitops) | Repositori manifest InvenioRDM dan konfigurasi ArgoCD |

## Alur Eksperimen Singkat

```mermaid
flowchart LR
  Git[Frozen Manifest SHA-256] --> Argo[ArgoCD v2.12.0 - 55 LOC YAML]
  Git --> Imp[Imperative-watch - 834 LOC Python]
  Argo --> Cluster[RKE2 InvenioRDM - 26 objek]
  Imp --> Cluster
  Cluster --> Obs[Read-Only Observer]
  Obs --> Analysis[Statistik Nonparametrik]
```

## Quick Start

### Prasyarat
- **Lokal:** TeX Live (`pdflatex`, `xelatex`, `bibtex`), Python 3.12+, `ruff`, `mypy`, `coverage`.
- **Docker:** Jalankan dengan `colima start` lalu pakai target `*-docker`.

### Perintah Utama

```bash
make skripsi                 # Kompilasi naskah skripsi (content/skripsi/main.pdf)
make presentation-skripsi    # Kompilasi slide sidang (presentation/skripsi/main.pdf)
make check-experiments       # Jalankan unit test, 100% branch coverage, ruff, mypy
python3 -m experiments --help # CLI apparatus eksperimen dan analisis
make clean                   # Bersihkan berkas sementara LaTeX
```

## Struktur Repositori

```text
skripsi/
├── AGENTS.md                        # Pedoman penulisan skripsi UGM (CLAUDE.md -> AGENTS.md)
├── Makefile                         # Otomasi kompilasi PDF dan validasi eksperimen
├── content/
│   ├── skripsi/                     # Naskah utama: main.tex, chapters/, diagrams/, lampiran/, references.bib
│   └── proposal/                    # Arsip proposal tugas akhir
├── presentation/
│   ├── skripsi/                     # Slide sidang Beamer (contents/, diagrams/)
│   └── proposal/                    # Arsip slide proposal
├── experiments/
│   ├── cli.py                       # Entrypoint CLI tunggal (`python3 -m experiments`)
│   ├── live/apples/                 # Apparatus utama watch-only + verifikasi webhook
│   ├── analysis/                    # Skrip analisis nonparametrik (Wilcoxon, Holm, Cliff's delta)
│   └── tests/                       # Unit test offline (100% branch coverage)
├── docs/defense/                    # Panduan Q&A dan pemetaan bukti sidang
└── .github/workflows/               # CI: Compile LaTeX, Experiments CI, Offline instruments
```

## CI/CD

Push dan pull request ke `main` memvalidasi tiga workflow otomatis:
- **Compile LaTeX:** mengompilasi naskah skripsi, proposal, dan slide sidang.
- **Experiments CI:** menjalankan `unittest`, 100% *branch coverage*, `ruff`, dan `mypy` pada Python 3.9 dan 3.12.
- **Offline instruments:** memvalidasi instrumen analisis dan skrip pendukung.

---

Mahasiswa: **Muhammad Argya Vityasy** (23/522547/PA/22475)  
Pembimbing: **Guntur Budi Herwanto, S.Kom., M.Cs.**  
Program Studi Ilmu Komputer, FMIPA UGM
