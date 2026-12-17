# Skrip Analisis Eksperimen

Direktori ini berisi skrip analisis statistik nonparametrik untuk data eksperimen terkontrol.

## Skrip Utama

| Berkas | Fungsi |
|---|---|
| [`analyze_apples.py`](analyze_apples.py) | Ringkasan akuntansi percobaan, median deteksi/pemulihan/rollback, cakupan label non-selektor, dan *resident footprint* untuk sesi utama `apples-live-20261203` |
| [`analyze_apples_paired.py`](analyze_apples_paired.py) | Uji berpasangan *Wilcoxon signed-rank* (10 pasangan), koreksi Holm (8 perbandingan), serta ukuran efek Cliff's $\delta$ dengan *bootstrap* 2000 (*seed* `20261203`, $\alpha=0{,}05$) |
| [`core.py`](core.py), [`data.py`](data.py), [`formatting.py`](formatting.py), [`latex.py`](latex.py) | Primitif statistik nonparametrik, pemuat JSONL, dan pemformat tabel |
| [`analyze_live.py`](analyze_live.py), [`analyze.py`](analyze.py) | Skrip analisis arsip studi pendahuluan *polling* |

## Prinsip Analisis

- **Nonparametrik:** memakai median, *Wilcoxon signed-rank*, koreksi Holm, dan Cliff's $\delta$ tanpa asumsi normalitas.
- **Data *right-censored*:** percobaan yang mencapai *horizon* 300 detik sebelum konvergen tidak pernah diimputasi menjadi nol dan dilaporkan terpisah.
- **Deterministik:** seluruh *bootstrap* memakai *seed* eksplisit (`20261203`).

## Verifikasi

```bash
python3 -m unittest discover -s experiments/tests -v
```
