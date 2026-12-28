# Skrip Analisis Eksperimen

Direktori ini berisi skrip analisis statistik nonparametrik untuk data eksperimen terkontrol (diakses lewat `python3 -m experiments analyze` dan `python3 -m experiments analyze-paired`).

## Skrip Utama

| Berkas | Fungsi |
|---|---|
| [`analyze_apples.py`](analyze_apples.py) | Ringkasan kelengkapan percobaan, median visibilitas/pemulihan/*rollback*, cakupan label non-selektor, dan konsumsi latar untuk sesi berpasangan |
| [`analyze_apples_paired.py`](analyze_apples_paired.py) | Uji berpasangan *Wilcoxon signed-rank* ($n=15$ pasangan), koreksi Holm (8 perbandingan), ukuran efek Cliff's $\delta$ dengan *bootstrap* 2.000 (*seed* `20261218`, $\alpha=0{,}05$), serta ringkasan presisi *watch* |
| [`core.py`](core.py), [`formatting.py`](formatting.py), [`stats.py`](stats.py) | Primitif statistik nonparametrik, pemuat JSONL, dan pemformat tabel |

## Prinsip Analisis

- **Nonparametrik:** memakai median, *Wilcoxon signed-rank*, koreksi Holm, dan Cliff's $\delta$ tanpa asumsi normalitas.
- **Data *right-censored*:** percobaan yang mencapai *horizon* 300 detik sebelum konvergen tidak pernah diisi nol dan dilaporkan terpisah.
- **Deterministik:** seluruh *bootstrap* memakai *seed* eksplisit (`20261218`).

## Verifikasi

```bash
python3 -W error::ResourceWarning -m unittest discover -s experiments/tests -v
```
