# Skripsi: Perbandingan Terkontrol Prosedur Imperatif dan GitOps pada Klaster Kubernetes

> Studi Kasus InvenioRDM | Departemen Ilmu Komputer dan Elektronika, FMIPA UGM

Repositori ini berisi naskah LaTeX skripsi, slide sidang, dan perangkat eksperimen terkontrol untuk membandingkan prosedur imperatif otomatis berbasis `kubectl` (*imperative-watch*) dan GitOps berbasis ArgoCD v2.12.0 dalam menangani *configuration drift* pada *stack* multi-service InvenioRDM (26 objek Kubernetes).

## Ringkasan Artefak

| Artefak | Lokasi | Ringkasan |
|---|---|---|
| Naskah Skripsi | [`content/skripsi/main.pdf`](content/skripsi/main.pdf) | Bab I–V + Lampiran A, 7 diagram dan grafik vektor TikZ, cuplikan kode ArgoCD v2.12.0 |
| Slide Sidang | [`presentation/skripsi/main.pdf`](presentation/skripsi/main.pdf) | 37 slide (29 utama: 24 isi + 5 transisi bab, dan 8 cadangan B1–B8; target 20–25 menit), naskah bicara di [`presentation/skripsi/contents/script.md`](presentation/skripsi/contents/script.md) |
| Perangkat Eksperimen | [`experiments/README.md`](experiments/README.md) | Matriks *watch-only* 140 percobaan (`apples-live-20261218`) + sesi ulang cakupan penuh (`apples-edge-20261228`) + ablasi *webhook* 10 percobaan + 88 *unit test* |
| Panduan & Persiapan Sidang | [`docs/defense/study-plan.md`](docs/defense/study-plan.md) | Rencana belajar & persiapan sidang, walkthrough adversarial ([`adversarial-defense-walkthrough.md`](docs/defense/adversarial-defense-walkthrough.md)), panduan 29 slide ([`defense-master-guide.md`](docs/defense/defense-master-guide.md)), serta bank Q&A ([`qa.md`](docs/defense/qa.md)) |
| Manifest *Stack* Uji | [invenio-rdm-gitops](https://github.com/vityasyyy/invenio-rdm-gitops) | Repositori manifest InvenioRDM dan konfigurasi ArgoCD |

## Alur Eksperimen Singkat

```mermaid
flowchart LR
  Git[Frozen Manifest SHA-256] --> Argo[ArgoCD v2.12.0<br/>default-full 26 objek]
  Git --> Imp[Imperatif-watch<br/>allowlist 4 objek + kubectl]
  Argo --> Cluster[RKE2 InvenioRDM - 26 objek]
  Imp --> Cluster
  Cluster --> Obs[Read-Only Observer]
  Obs --> Analysis[Statistik Nonparametrik]
```

## Quick Start

### Prasyarat
- **Lokal:** TeX Live (`pdflatex`, `xelatex`, `bibtex`), Python 3.9+, `uv`, `ruff`, `mypy`, `coverage`.
- **Docker:** Jalankan dengan `colima start` lalu pakai target `*-docker`.

### Perintah Utama

```bash
make skripsi                  # Kompilasi naskah skripsi (content/skripsi/main.pdf)
make presentation-skripsi     # Kompilasi slide sidang (presentation/skripsi/main.pdf)
make check-experiments        # Unit test, 100% branch coverage, ruff, mypy (root & experiments)
make thesis-style             # Audit gaya bahasa, translationese, dan struktur subbab
python3 -m experiments --help # CLI perangkat eksperimen dan analisis
make clean                    # Bersihkan berkas sementara LaTeX
```

## Struktur Repositori

```text
skripsi/
├── AGENTS.md                        # Pedoman penulisan skripsi UGM (CLAUDE.md -> AGENTS.md)
├── Makefile                         # Otomasi kompilasi PDF dan validasi eksperimen
├── ruff.toml / mypy.ini             # Konfigurasi lint & typecheck tingkat root
├── pyrightconfig.json               # Konfigurasi resolusi impor untuk editor/IDE
├── content/
│   ├── skripsi/                     # Naskah utama: main.tex, chapters/, diagrams/, lampiran/, references.bib
│   └── proposal/                    # Arsip proposal tugas akhir
├── presentation/
│   ├── skripsi/                     # Slide sidang Beamer (contents/, diagrams/)
│   └── proposal/                    # Arsip slide proposal
├── experiments/
│   ├── cli.py                       # Entrypoint CLI tunggal (`python3 -m experiments`)
│   ├── live/                        # Perangkat eksperimen watch-only, ablasi webhook, & kontrak
│   ├── analysis/                    # Skrip analisis nonparametrik (Wilcoxon, Holm, Cliff's delta)
│   └── tests/                       # Unit test offline (100% branch coverage pada kontrak & CLI)
├── docs/defense/                    # Panduan presentasi, Q&A, dan pemetaan bukti sidang
└── .github/workflows/               # CI: Compile LaTeX, Experiments CI, Offline instruments
```

## CI/CD

Push dan pull request ke `main` memvalidasi tiga workflow otomatis:
- **Compile LaTeX:** mengompilasi naskah skripsi, proposal, dan slide sidang.
- **Experiments CI:** menjalankan `unittest` (`PYTHONWARNINGS=error`), 100% *branch coverage*, `ruff`, dan `mypy` pada Python 3.9 dan 3.12.
- **Offline instruments:** memvalidasi instrumen analisis dan skrip pendukung.

---

Mahasiswa: **Muhammad Argya Vityasy** (23/522547/PA/22475)  
Pembimbing: **Dr.techn. Guntur Budi Herwanto, S.Kom., M.Cs.**  
Program Studi Ilmu Komputer, FMIPA UGM
