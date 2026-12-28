# Thesis style rules

Scope audited by `scripts/check_thesis_style.py`:
- Thesis: `content/skripsi/main.tex`, `content/skripsi/chapters/*.tex`,
  `content/skripsi/lampiran/*.tex`, and `content/skripsi/diagrams/*.tex`
- Deck & defense notes: `presentation/skripsi/contents/slides.tex`,
  `presentation/skripsi/contents/script.md`,
  `docs/defense/defense-master-guide.md`, `docs/defense/qa.md`, and
  `experiments/README.md`

## Indonesian prose & translationese

- Write directly in Indonesian; do not translate English sentence structure.
- Register: `kami` (active, formal) in thesis; `kita` (spoken, concise) in
  slides and script.
- Avoid translationese and pseudo-Indonesian terms checked by
  `scripts/check_thesis_style.py`:
  - `berbasis dorong/tarik`, `tarik Git`, `tulis perbaikan`, `jeda batas waktu`
  - `tersebut`, `hal ini`, `dengan demikian`, `sebagaimana`, `adapun`,
    `terdapat`, `dikarenakan`, `di mana` / `yang mana`, `merupakan`,
    `memiliki kemampuan`, `dapat dilihat bahwa`,
    `melakukan pengujian/pengukuran/pengecekan`
  - `apparatus`, `kadence`, `atribusi`, `predikat`, `estimand`, `penantian`
  - em-dash (`—`) inside Indonesian prose (use comma, colon, or period)
- Keep established technical terms consistent (`GitOps`, `ArgoCD`, `Kubernetes`,
  `drift`, `field`, `watch`, `allowlist`, `default-full`, `sync-wave`,
  `right-censored`).

## Structure & visuals

- Zero orphan headings: do not create a section with only one subsection, nor a
  subsection with only one subsubsection.
- Every table, figure, and chart must serve a clear informational role rather
  than duplicating adjacent text or tables.

## Typography

- Indonesian decimal comma (`0,48`), English decimal point (`0.48`).
- Use `mis.`, `yaitu`, `dsb.` in Indonesian prose, not `e.g.`, `i.e.`, `etc.`.
- One space after punctuation; no double spaces in prose.
- In Beamer slides using `\gamasans`, use `\ndash` instead of raw Unicode
  en-dash (`U+2013`) so glyphs never render as missing-character boxes.

## Report-only audit

```bash
make thesis-style
```

`scripts/check_thesis_style.py` is stdlib-only and always exits 0. It checks:
1. Banned phrases and unqualified `"GitOps lebih cepat"` claims
2. Translationese and pseudo-Indonesian patterns (including prose em-dashes)
3. Orphan subsections / subsubsections (including optional `[short]` titles)
4. Latin abbreviations (`e.g.`, `i.e.`, `etc.`) in Indonesian prose
5. Double spaces in prose
