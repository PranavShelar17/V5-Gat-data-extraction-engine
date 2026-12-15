# Before & After Displacement Report — All 117 Baramati Villages (Phase 5.4)

**Date:** 2026-12-15  
**Source Data:** [phase5_4_candidate_alignment_summary.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase5_4_candidate_alignment_summary.json)

---

## 1. Taluka-Wide Displacement & Ground-Evidence Distributions (`117` Villages)

| Metric | Taluka Minimum | Taluka Median | Taluka Maximum | Notes |
|---|---:|---:|---:|---|
| **Coarse Shift Signal-to-Noise (`coarse_snr`)** | `2.156` | **`3.206`** | `99.000` (`MMKH GCP`) | Zero villages fell below `1.65` SNR gate |
| **Vertex Displacement Median (`m`)** | `7.649 m` | **`14.482 m`** | `44.957 m` | Purely village-driven (zero `(-24, +18)` prior bias) |
| **Vertex Displacement Max (`m`)** | `10.817 m` | **`29.417 m`** | `113.819 m` | `Malegaon_Khurd` reflects true rubber-sheet GCP span |
| **Parcel Centroid Displacement Median (`m`)** | `7.545 m` | **`14.548 m`** | `45.260 m` | Cohesive translation + Huber elastic conformance |
| **Quarantined Conflict Seam Max Drift (`m`)** | `0.000 m` | **`9.459 m`** | `94.100 m` | Differs from adjacent villages where border seams await Phase 5.6 reconciliation |
| **Median Boundary-to-Evidence Dist (`m`)** | `5.916 -> 1.898 m` | **`13.237 -> 11.567 m`** | `33.738 -> 33.590 m` | Decreased in `97 / 117` villages |
| **Boundary Samples Within `4.0 m` of Evidence** | `2.90% -> 10.23%` | **`17.23% -> 28.80%`** | `38.16% -> 62.74%` | Increased across **`117 / 117`** villages (`100%`) |

---

## 2. Complete Village-Wise Before vs After Results (`117 / 117` Villages)

| # | Village | Gats | Macro Regime | Coarse Shift (m) | Med Disp (m) | Max Disp (m) | Village Area Δ | Med Gat \|Area Δ\| | >5% Gats | Ev Dist (Before→After m) | Ev <=4m (Before→After) | WMS Wide Rej | Optical Excl | Status & Claim |
|---:|---|---:|---|---|---:|---:|---:|---:|---:|---:|---|---|---|---|
| 1 | `Vadhane` | 281 | `EVIDENCE_COARSE_SHIFT` | `[12.0, 13.5]` | 17.84 | 34.10 | +0.032% | 0.91% | 0 | 10.611->10.265 | 23.33%->27.36% | 169 | 32 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 2 | `Dandwadi` | 765 | `EVIDENCE_COARSE_SHIFT` | `[-6.0, -7.5]` | 9.60 | 25.78 | +0.035% | 1.91% | 38 | 15.48->14.613 | 16.91%->21.24% | 214 | 27 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 3 | `Naroli` | 191 | `EVIDENCE_COARSE_SHIFT` | `[-19.5, 13.5]` | 23.72 | 40.12 | -0.053% | 1.17% | 1 | 15.389->9.762 | 16.52%->33.78% | 108 | 44 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 4 | `Kololi` | 193 | `EVIDENCE_COARSE_SHIFT` | `[-6.0, 9.0]` | 10.84 | 23.95 | +0.248% | 0.56% | 1 | 13.079->11.248 | 12.84%->33.08% | 105 | 18 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 5 | `Pansarewadi` | 767 | `EVIDENCE_COARSE_SHIFT` | `[-33.0, 6.0]` | 33.54 | 51.52 | +0.124% | 1.70% | 22 | 11.485->9.951 | 19.44%->30.82% | 145 | 43 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 6 | `Supa` | 459 | `EVIDENCE_COARSE_SHIFT` | `[-12.0, -6.0]` | 13.39 | 25.40 | +0.232% | 1.78% | 19 | 12.479->12.854 | 17.9%->22.63% | 71 | 8 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 7 | `Kutwalwadi` | 819 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, 13.5]` | 17.23 | 33.49 | +0.062% | 1.92% | 40 | 7.018->5.012 | 32.42%->44.63% | 113 | 25 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 8 | `Bhondvewadi` | 1044 | `EVIDENCE_COARSE_SHIFT` | `[-3.0, -9.0]` | 9.65 | 27.30 | +0.041% | 2.23% | 98 | 8.854->7.233 | 28.92%->38.4% | 278 | 52 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 9 | `Ambi_Khurd` | 289 | `EVIDENCE_COARSE_SHIFT` | `[-21.0, 4.5]` | 21.48 | 36.90 | +0.003% | 0.58% | 2 | 10.823->8.736 | 22.84%->32.09% | 50 | 12 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 10 | `Ambi_Budruk` | 424 | `EVIDENCE_COARSE_SHIFT` | `[-15.0, 1.5]` | 15.09 | 27.92 | +0.085% | 1.88% | 32 | 10.526->11.385 | 20.83%->25.16% | 808 | 36 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 11 | `Jogawadi` | 420 | `EVIDENCE_COARSE_SHIFT` | `[-7.5, 7.5]` | 11.05 | 26.33 | +0.111% | 1.71% | 15 | 11.724->10.217 | 19.81%->28.28% | 1 | 29 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 12 | `Morgaon` | 1124 | `EVIDENCE_COARSE_SHIFT` | `[-22.5, -10.5]` | 25.08 | 42.83 | +0.109% | 2.82% | 237 | 10.256->7.808 | 23.19%->34.15% | 896 | 92 | `NEEDS_REVIEW` (`UNVERIFIED_NO_GCP`) |
| 13 | `Chandgudewadi` | 355 | `EVIDENCE_COARSE_SHIFT` | `[9.0, 6.0]` | 10.82 | 10.82 | +0.000% | 0.00% | 0 | 9.19->9.115 | 25.25%->26.39% | 59 | 6 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 14 | `Khandukhairewadi` | 462 | `EVIDENCE_COARSE_SHIFT` | `[-4.5, 13.5]` | 14.23 | 31.87 | -0.079% | 2.10% | 27 | 8.446->6.497 | 29.09%->38.43% | 270 | 33 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 15 | `Kalkhairewadi` | 1109 | `EVIDENCE_COARSE_SHIFT` | `[-18.0, 13.5]` | 22.51 | 39.92 | +0.097% | 1.97% | 55 | 10.831->10.373 | 22.1%->28.8% | 361 | 79 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 16 | `Sherewadi` | 331 | `EVIDENCE_COARSE_SHIFT` | `[-24.0, -6.0]` | 24.68 | 36.61 | +0.060% | 2.36% | 55 | 10.29->9.693 | 25.74%->31.43% | 22 | 22 | `NEEDS_REVIEW` (`UNVERIFIED_NO_GCP`) |
| 17 | `Baburdi` | 637 | `EVIDENCE_COARSE_SHIFT` | `[-7.5, 12.0]` | 14.77 | 31.31 | +0.160% | 1.78% | 45 | 12.377->10.664 | 19.53%->27.56% | 238 | 84 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 18 | `Karhati` | 1406 | `EVIDENCE_COARSE_SHIFT` | `[-9.0, 7.5]` | 12.01 | 29.43 | +0.130% | 1.94% | 66 | 11.433->11.337 | 21.31%->25.67% | 312 | 63 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 19 | `Deulgaon_Rasal` | 742 | `EVIDENCE_COARSE_SHIFT` | `[7.5, -6.0]` | 9.55 | 26.73 | +0.335% | 1.01% | 13 | 21.22->21.204 | 6.32%->16.9% | 121 | 3 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 20 | `Jalgaon_Supe` | 569 | `EVIDENCE_COARSE_SHIFT` | `[-9.0, 6.0]` | 10.82 | 10.82 | +0.000% | 0.00% | 0 | 20.494->20.919 | 10.31%->14.03% | 200 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 21 | `Kharadewadi` | 305 | `EVIDENCE_COARSE_SHIFT` | `[9.0, -7.5]` | 11.30 | 24.02 | +0.228% | 1.36% | 9 | 11.885->12.194 | 9.96%->34.75% | 21 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 22 | `Shirsuphal` | 732 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, -9.0]` | 13.70 | 29.96 | +0.205% | 1.03% | 7 | 16.453->16.377 | 10.24%->23.78% | 422 | 17 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 23 | `Sablewadi` | 441 | `EVIDENCE_COARSE_SHIFT` | `[1.5, -12.0]` | 12.09 | 23.97 | +0.259% | 0.75% | 10 | 17.972->21.404 | 5.89%->22.6% | 154 | 16 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 24 | `Parwadi` | 968 | `EVIDENCE_COARSE_SHIFT` | `[-13.5, -9.0]` | 16.21 | 32.88 | +0.040% | 1.14% | 13 | 14.906->14.979 | 13.12%->27.73% | 424 | 59 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 25 | `Nimbodi` | 256 | `EVIDENCE_COARSE_SHIFT` | `[-13.5, -9.0]` | 16.20 | 28.31 | +0.091% | 0.78% | 2 | 12.238->10.358 | 23.9%->28.29% | 102 | 21 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 26 | `Gadikhel` | 341 | `EVIDENCE_COARSE_SHIFT` | `[-1.5, 15.0]` | 15.16 | 27.67 | +0.020% | 0.80% | 2 | 22.479->21.825 | 10.92%->15.17% | 162 | 43 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 27 | `Jaradwadi` | 489 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, -4.5]` | 11.46 | 25.86 | -0.015% | 1.31% | 2 | 24.466->23.821 | 7.46%->13.73% | 102 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 28 | `Undawadi_Supe` | 316 | `EVIDENCE_COARSE_SHIFT` | `[-9.0, -3.0]` | 9.97 | 25.58 | +0.178% | 1.44% | 11 | 17.084->15.037 | 8.54%->22.04% | 6 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 29 | `Karkhel` | 679 | `EVIDENCE_COARSE_SHIFT` | `[-6.0, -9.0]` | 10.75 | 26.05 | +0.254% | 1.32% | 17 | 17.699->19.069 | 7.86%->20.58% | 76 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 30 | `Sonwadi_Supe` | 270 | `EVIDENCE_COARSE_SHIFT` | `[10.5, -3.0]` | 10.89 | 25.66 | +0.336% | 0.88% | 2 | 22.359->22.888 | 5.94%->19.77% | 56 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 31 | `Undawadi_KP` | 592 | `EVIDENCE_COARSE_SHIFT` | `[-12.0, -9.0]` | 15.00 | 15.00 | +0.000% | 0.00% | 0 | 24.7->24.133 | 7.84%->10.59% | 136 | 1 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 32 | `Gojubavi` | 228 | `EVIDENCE_COARSE_SHIFT` | `[-13.5, -9.0]` | 16.22 | 32.98 | +0.179% | 0.75% | 0 | 17.439->16.857 | 15.66%->24.94% | 79 | 14 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 33 | `Katphal` | 380 | `EVIDENCE_COARSE_SHIFT` | `[-18.0, 16.5]` | 24.48 | 37.66 | +0.115% | 0.72% | 0 | 15.318->12.177 | 14.54%->24.79% | 13 | 43 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 34 | `Jainakwadi` | 262 | `EVIDENCE_COARSE_SHIFT` | `[-7.5, 22.5]` | 23.86 | 32.27 | +0.148% | 1.01% | 1 | 19.839->17.083 | 11.51%->18.07% | 13 | 23 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 35 | `Sawantwadi` | 192 | `EVIDENCE_COARSE_SHIFT` | `[-12.0, 12.0]` | 16.91 | 28.95 | +0.231% | 0.72% | 1 | 18.709->20.364 | 8.72%->25.03% | 38 | 4 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 36 | `Barhanpur` | 286 | `EVIDENCE_COARSE_SHIFT` | `[10.5, -7.5]` | 12.91 | 30.11 | +0.599% | 0.99% | 2 | 24.91->23.879 | 6.51%->16.52% | 51 | 2 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 37 | `Nepatwalan` | 216 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, -7.5]` | 12.88 | 29.95 | +0.240% | 1.27% | 1 | 22.215->22.963 | 7.54%->14.73% | 226 | 93 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 38 | `Medad` | 573 | `EVIDENCE_COARSE_SHIFT` | `[10.5, -6.0]` | 12.09 | 24.60 | +0.317% | 1.42% | 10 | 15.74->15.404 | 10.58%->26.95% | 337 | 146 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 39 | `Tandulwadi` | 393 | `EVIDENCE_COARSE_SHIFT` | `[9.0, -9.0]` | 12.68 | 25.63 | +0.113% | 1.16% | 2 | 12.587->11.744 | 21.15%->32.48% | 122 | 17 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 40 | `Murti` | 771 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, -6.0]` | 12.10 | 25.94 | +0.222% | 1.29% | 10 | 8.186->4.577 | 30.74%->47.9% | 365 | 62 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 41 | `Tardoli` | 574 | `EVIDENCE_COARSE_SHIFT` | `[-22.5, -9.0]` | 24.23 | 24.23 | +0.000% | 0.00% | 0 | 9.688->8.697 | 24.6%->29.8% | 397 | 53 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 42 | `Lonibhapkar` | 1007 | `EVIDENCE_COARSE_SHIFT` | `[0.0, 9.0]` | 9.36 | 26.99 | +0.309% | 1.55% | 12 | 9.856->7.852 | 25.48%->37.79% | 360 | 127 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 43 | `Sayambachiwadi` | 680 | `EVIDENCE_COARSE_SHIFT` | `[-13.5, -1.5]` | 13.83 | 31.31 | +0.229% | 1.57% | 35 | 11.605->9.347 | 21.27%->31.94% | 116 | 35 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 44 | `Malwadi` | 1079 | `EVIDENCE_COARSE_SHIFT` | `[19.5, -15.0]` | 24.53 | 38.88 | +0.033% | 1.47% | 33 | 12.68->11.475 | 20.71%->31.04% | 360 | 59 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 45 | `Jalgaon_KP` | 331 | `EVIDENCE_COARSE_SHIFT` | `[12.0, 13.5]` | 18.04 | 35.63 | +0.154% | 1.06% | 4 | 21.07->20.457 | 11.27%->19.43% | 100 | 2 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 46 | `Anjangaon` | 300 | `EVIDENCE_COARSE_SHIFT` | `[12.0, 7.5]` | 13.90 | 29.42 | +0.473% | 1.04% | 1 | 25.729->26.348 | 6.36%->14.09% | 97 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 47 | `Karhavagaj` | 555 | `EVIDENCE_COARSE_SHIFT` | `[-6.0, -9.0]` | 10.81 | 28.52 | +0.210% | 1.43% | 12 | 17.243->17.399 | 13.58%->22.27% | 199 | 76 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 48 | `Bhilarwadi` | 222 | `EVIDENCE_COARSE_SHIFT` | `[-4.5, 9.0]` | 10.10 | 24.77 | +0.211% | 0.99% | 1 | 17.147->13.248 | 14.81%->28.87% | 38 | 6 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 49 | `Dhakale` | 510 | `EVIDENCE_COARSE_SHIFT` | `[9.0, -6.0]` | 10.95 | 26.34 | +0.381% | 1.23% | 6 | 14.07->12.143 | 10.5%->31.94% | 96 | 16 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 50 | `Khamgalwadi` | 153 | `EVIDENCE_COARSE_SHIFT` | `[-9.0, -3.0]` | 10.03 | 24.31 | +0.013% | 1.12% | 3 | 17.495->14.542 | 10.44%->28.98% | 25 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 51 | `Mudhale` | 843 | `EVIDENCE_COARSE_SHIFT` | `[9.0, -9.0]` | 12.66 | 30.72 | +0.137% | 1.12% | 12 | 16.169->19.049 | 12.89%->20.3% | 303 | 1 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 52 | `Jalkewadi` | 123 | `EVIDENCE_COARSE_SHIFT` | `[-6.0, 7.5]` | 9.89 | 19.04 | -0.026% | 1.11% | 1 | 9.153->4.768 | 18.58%->47.69% | 2 | 15 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 53 | `Palshiwadi` | 701 | `EVIDENCE_COARSE_SHIFT` | `[1.5, -7.5]` | 7.65 | 18.47 | +0.347% | 1.54% | 19 | 10.046->9.466 | 23.91%->32.1% | 7 | 28 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 54 | `Masalwadi` | 285 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, 1.5]` | 10.80 | 28.33 | +0.176% | 1.39% | 6 | 8.53->5.046 | 28.34%->45.66% | 6 | 38 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 55 | `Moralwadi` | 343 | `EVIDENCE_COARSE_SHIFT` | `[15.0, 3.0]` | 15.29 | 32.96 | +0.146% | 1.92% | 18 | 9.275->6.618 | 24.67%->42.11% | 99 | 27 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 56 | `Modhave` | 467 | `EVIDENCE_COARSE_SHIFT` | `[-7.5, 3.0]` | 8.43 | 23.40 | +0.131% | 1.55% | 10 | 7.936->4.974 | 29.3%->46.71% | 272 | 34 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 57 | `Umbarwadi` | 307 | `EVIDENCE_COARSE_SHIFT` | `[-13.5, 4.5]` | 14.48 | 23.58 | +0.192% | 1.92% | 11 | 7.611->6.137 | 32.44%->39.45% | 81 | 13 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 58 | `Chaudharwadi` | 299 | `EVIDENCE_COARSE_SHIFT` | `[-21.0, -6.0]` | 21.81 | 39.38 | +0.076% | 1.62% | 6 | 7.076->4.828 | 33.93%->46.44% | 115 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 59 | `Vaki` | 423 | `EVIDENCE_COARSE_SHIFT` | `[-34.5, 6.0]` | 35.02 | 52.21 | +0.261% | 1.79% | 10 | 6.78->4.338 | 33.13%->48.31% | 175 | 1 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 60 | `Kanadwadi` | 148 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, -6.0]` | 12.09 | 24.07 | +0.163% | 1.03% | 1 | 9.14->4.791 | 22.45%->47.29% | 49 | 7 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 61 | `Chopadaj` | 400 | `EVIDENCE_COARSE_SHIFT` | `[-21.0, -21.0]` | 29.66 | 45.10 | +0.110% | 1.65% | 16 | 9.863->5.326 | 27.63%->45.66% | 98 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 62 | `Vadgaon_Nimbalkar` | 731 | `EVIDENCE_COARSE_SHIFT` | `[12.0, 9.0]` | 14.98 | 31.34 | +0.213% | 1.10% | 17 | 20.209->21.084 | 9.44%->17.25% | 544 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 63 | `Korhale_Budruk` | 567 | `EVIDENCE_COARSE_SHIFT` | `[-7.5, -9.0]` | 11.71 | 21.80 | +0.362% | 0.89% | 2 | 15.968->14.926 | 12.65%->27.87% | 380 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 64 | `Thopatewadi` | 180 | `EVIDENCE_COARSE_SHIFT` | `[-12.0, 10.5]` | 15.95 | 28.13 | +0.076% | 0.74% | 2 | 21.938->17.977 | 10.85%->18.2% | 39 | 2 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 65 | `Malshikarewadi` | 122 | `EVIDENCE_COARSE_SHIFT` | `[-3.0, 10.5]` | 10.92 | 21.61 | +0.062% | 0.73% | 0 | 30.447->28.921 | 2.9%->11.3% | 4 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 66 | `Hol` | 369 | `EVIDENCE_COARSE_SHIFT` | `[-39.0, 9.0]` | 40.36 | 57.99 | +0.084% | 1.87% | 5 | 10.345->7.453 | 25.37%->35.77% | 75 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 67 | `Sastewadi` | 265 | `EVIDENCE_COARSE_SHIFT` | `[-39.0, 22.5]` | 44.96 | 53.39 | +0.263% | 1.41% | 2 | 8.515->3.75 | 30.86%->51.11% | 40 | 1 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 68 | `Magarwadi` | 477 | `EVIDENCE_COARSE_SHIFT` | `[-39.0, 7.5]` | 39.56 | 55.01 | +0.162% | 1.69% | 19 | 7.09->4.587 | 32.68%->46.78% | 12 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 69 | `Deulwadi` | 326 | `EVIDENCE_COARSE_SHIFT` | `[-13.5, 7.5]` | 15.91 | 33.44 | +0.322% | 1.74% | 4 | 6.113->2.338 | 37.61%->60.83% | 60 | 1 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 70 | `Karanje` | 301 | `EVIDENCE_COARSE_SHIFT` | `[7.5, 7.5]` | 10.68 | 24.42 | +0.212% | 1.99% | 9 | 6.359->4.192 | 37.41%->48.98% | 35 | 1 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 71 | `Khandobachiwadi` | 220 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, 12.0]` | 15.95 | 27.73 | +0.048% | 1.84% | 8 | 8.525->5.595 | 31.67%->45.28% | 33 | 1 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 72 | `Gadarwadi` | 397 | `EVIDENCE_COARSE_SHIFT` | `[-15.0, -1.5]` | 15.13 | 31.50 | -0.060% | 1.84% | 30 | 8.164->7.206 | 32.85%->41.16% | 241 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 73 | `Nimbut` | 673 | `EVIDENCE_COARSE_SHIFT` | `[-12.0, 4.5]` | 13.23 | 30.31 | +0.268% | 1.64% | 5 | 9.826->6.806 | 27.38%->40.53% | 463 | 1 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 74 | `Sortewadi` | 443 | `EVIDENCE_COARSE_SHIFT` | `[-12.0, -9.0]` | 15.17 | 31.34 | +0.215% | 1.80% | 9 | 7.169->4.121 | 33.82%->49.43% | 99 | 4 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 75 | `Karanjepul` | 329 | `EVIDENCE_COARSE_SHIFT` | `[-31.5, 4.5]` | 31.92 | 49.58 | -0.074% | 1.90% | 4 | 7.8->4.798 | 31.48%->45.16% | 0 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 76 | `Waghalwadi` | 206 | `EVIDENCE_COARSE_SHIFT` | `[13.5, 12.0]` | 18.39 | 35.22 | +0.061% | 1.55% | 0 | 5.916->1.898 | 38.16%->62.74% | 60 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 77 | `Wanewadi` | 733 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, 12.0]` | 16.10 | 32.05 | +0.165% | 2.10% | 47 | 7.513->4.663 | 34.26%->47.53% | 198 | 2 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 78 | `Murum` | 716 | `EVIDENCE_COARSE_SHIFT` | `[-18.0, 12.0]` | 21.82 | 39.61 | +0.165% | 1.43% | 12 | 7.675->3.937 | 31.04%->50.39% | 217 | 1 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 79 | `Sadobachiwadi` | 241 | `EVIDENCE_COARSE_SHIFT` | `[-24.0, 24.0]` | 33.94 | 44.54 | -0.009% | 1.05% | 1 | 14.407->16.928 | 14.15%->23.07% | 80 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 80 | `Korhale_Khurd` | 348 | `EVIDENCE_COARSE_SHIFT` | `[9.0, -4.5]` | 10.06 | 28.06 | +0.546% | 0.98% | 0 | 15.05->15.44 | 10.03%->27.96% | 83 | 24 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 81 | `Sonkaswadi` | 393 | `EVIDENCE_COARSE_SHIFT` | `[3.0, -7.5]` | 8.11 | 18.41 | +0.142% | 0.97% | 2 | 17.949->17.956 | 14.2%->18.97% | 42 | 20 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 82 | `Malegaon_Khurd` | 222 | `GCP_SELECTED:DELAUNAY_PIECEWISE_AFFINE` | `[-23.432, 30.217]` | 39.90 | 113.82 | +0.750% | 5.54% | 120 | 33.738->33.59 | 8.81%->14.38% | 0 | 760 | `NEEDS_REVIEW` (`UNVERIFIED_VISUAL_BASEMAP_ONLY`) |
| 83 | `Malegaon_Budruk` | 651 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, 15.0]` | 18.31 | 33.24 | -0.185% | 1.21% | 7 | 20.563->19.166 | 14.31%->21.57% | 435 | 409 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 84 | `Pahunewadi` | 284 | `EVIDENCE_COARSE_SHIFT` | `[-18.0, 7.5]` | 19.41 | 32.75 | +0.010% | 1.34% | 7 | 13.538->12.159 | 17.79%->32.3% | 33 | 15 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 85 | `Yelevasti` | 245 | `EVIDENCE_COARSE_SHIFT` | `[-31.5, 16.5]` | 35.51 | 50.90 | +0.206% | 1.34% | 0 | 22.347->17.689 | 12.43%->21.27% | 33 | 81 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 86 | `Pandare` | 446 | `EVIDENCE_COARSE_SHIFT` | `[-3.0, -9.0]` | 9.60 | 27.26 | -0.247% | 1.22% | 15 | 15.458->12.732 | 16.56%->28.38% | 238 | 11 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 87 | `Pawaimal` | 343 | `EVIDENCE_COARSE_SHIFT` | `[9.0, -10.5]` | 13.83 | 24.93 | +0.378% | 1.17% | 3 | 18.842->21.22 | 14.41%->26.46% | 77 | 19 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 88 | `Dhumalwadi` | 308 | `EVIDENCE_COARSE_SHIFT` | `[-18.0, -6.0]` | 18.88 | 32.28 | +0.201% | 1.77% | 5 | 14.272->13.06 | 16.31%->27.81% | 106 | 32 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 89 | `Manappawadi` | 131 | `EVIDENCE_COARSE_SHIFT` | `[-30.0, 16.5]` | 34.21 | 43.37 | -0.022% | 0.84% | 1 | 26.41->26.565 | 11.91%->18.1% | 6 | 6 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 90 | `Kurnewadi` | 311 | `EVIDENCE_COARSE_SHIFT` | `[12.0, 21.0]` | 24.19 | 33.65 | +0.205% | 0.77% | 2 | 18.958->17.44 | 10.83%->30.24% | 95 | 31 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 91 | `Shirshne` | 123 | `EVIDENCE_COARSE_SHIFT` | `[6.0, -7.5]` | 9.25 | 17.23 | +0.716% | 1.12% | 1 | 28.177->27.371 | 6.32%->12.89% | 155 | 45 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 92 | `Pinglewasti` | 77 | `EVIDENCE_COARSE_SHIFT` | `[10.5, -1.5]` | 10.41 | 23.14 | +0.318% | 1.00% | 1 | 10.959->8.841 | 10.95%->39.19% | 1 | 158 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 93 | `Malwadi_Late` | 172 | `EVIDENCE_COARSE_SHIFT` | `[-28.5, 12.0]` | 31.17 | 48.74 | +0.339% | 1.51% | 4 | 30.495->27.401 | 7.4%->14.66% | 43 | 62 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 94 | `Bajrangwadi` | 170 | `EVIDENCE_COARSE_SHIFT` | `[4.5, 7.5]` | 8.76 | 20.18 | +0.734% | 1.20% | 1 | 21.573->20.754 | 11.79%->24.54% | 9 | 0 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 95 | `Late` | 147 | `EVIDENCE_COARSE_SHIFT` | `[-6.0, -12.0]` | 13.45 | 28.26 | +0.180% | 1.41% | 1 | 11.883->8.275 | 20.25%->39.57% | 43 | 76 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 96 | `Pandharwadi` | 102 | `EVIDENCE_COARSE_SHIFT` | `[-16.5, 12.0]` | 20.39 | 34.81 | +0.179% | 1.39% | 0 | 23.67->24.867 | 6.85%->10.23% | 0 | 94 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 97 | `Kambaleshwar` | 287 | `EVIDENCE_COARSE_SHIFT` | `[-28.5, 7.5]` | 29.58 | 39.82 | +0.131% | 1.24% | 0 | 15.738->11.567 | 15.54%->28.01% | 109 | 19 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 98 | `Sangvi` | 681 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, 4.5]` | 11.88 | 29.11 | +0.042% | 1.75% | 13 | 10.25->7.769 | 24.57%->39.34% | 376 | 72 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 99 | `Shiravali` | 335 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, 19.5]` | 22.45 | 37.93 | -0.007% | 1.66% | 7 | 11.099->7.257 | 19.74%->38.22% | 278 | 55 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 100 | `Khandaj` | 637 | `EVIDENCE_COARSE_SHIFT` | `[-24.0, 18.0]` | 30.00 | 44.98 | -0.009% | 1.48% | 5 | 14.906->9.185 | 14.5%->37.54% | 196 | 41 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 101 | `Niravagaj` | 790 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, 9.0]` | 14.71 | 31.05 | +0.113% | 1.71% | 8 | 17.094->13.701 | 16.55%->25.56% | 197 | 50 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 102 | `Vanjarwadi` | 166 | `EVIDENCE_COARSE_SHIFT` | `[10.5, -6.0]` | 12.15 | 23.65 | -0.012% | 1.47% | 1 | 10.286->5.239 | 23.7%->45.05% | 25 | 19 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 103 | `Sawal` | 339 | `EVIDENCE_COARSE_SHIFT` | `[-7.5, 7.5]` | 10.69 | 24.43 | +0.202% | 1.07% | 0 | 14.153->11.391 | 13.15%->32.5% | 158 | 20 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 104 | `Rui` | 143 | `EVIDENCE_COARSE_SHIFT` | `[-13.5, 4.5]` | 14.18 | 26.30 | -0.070% | 1.06% | 1 | 10.169->7.751 | 28.07%->37.26% | 28 | 7 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 105 | `Jalochi` | 314 | `EVIDENCE_COARSE_SHIFT` | `[-7.5, 7.5]` | 10.82 | 24.54 | +0.179% | 1.14% | 5 | 11.547->9.114 | 25.57%->34.2% | 93 | 3 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 106 | `Kanheri` | 341 | `EVIDENCE_COARSE_SHIFT` | `[4.5, -13.5]` | 14.34 | 27.16 | +0.228% | 0.88% | 1 | 15.256->15.075 | 17.23%->25.02% | 231 | 16 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 107 | `Katewadi` | 494 | `EVIDENCE_COARSE_SHIFT` | `[-6.0, 12.0]` | 13.20 | 29.84 | -0.005% | 1.11% | 1 | 12.786->11.925 | 22.27%->29.97% | 89 | 32 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 108 | `Pimpali` | 349 | `EVIDENCE_COARSE_SHIFT` | `[-18.0, 15.0]` | 23.43 | 40.97 | +0.166% | 1.35% | 1 | 12.807->8.816 | 23.29%->35.59% | 80 | 18 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 109 | `Gunawadi` | 835 | `EVIDENCE_COARSE_SHIFT` | `[3.0, 18.0]` | 18.48 | 36.24 | +0.021% | 1.50% | 9 | 13.575->10.565 | 18.83%->30.52% | 350 | 37 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 110 | `Baramati_Rural` | 372 | `EVIDENCE_COARSE_SHIFT` | `[-18.0, 4.5]` | 18.55 | 34.45 | +0.146% | 0.69% | 0 | 7.223->6.195 | 34.96%->43.22% | 454 | 141 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 111 | `Malad` | 262 | `EVIDENCE_COARSE_SHIFT` | `[6.0, -7.5]` | 9.64 | 23.18 | +0.316% | 1.47% | 0 | 20.618->20.154 | 15.17%->21.35% | 21 | 19 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 112 | `Dorlewadi` | 754 | `EVIDENCE_COARSE_SHIFT` | `[-13.5, 18.0]` | 22.50 | 23.51 | +0.000% | 0.00% | 0 | 13.237->10.79 | 22.42%->27.31% | 145 | 14 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 113 | `Jhargadwadi` | 506 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, -9.0]` | 14.19 | 26.97 | +0.148% | 1.36% | 3 | 14.983->12.62 | 16.54%->27.44% | 274 | 23 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 114 | `Dhekalwadi` | 423 | `EVIDENCE_COARSE_SHIFT` | `[-4.5, 12.0]` | 12.92 | 27.72 | +0.017% | 1.48% | 4 | 14.556->12.74 | 19.78%->28.82% | 302 | 61 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 115 | `Songaon` | 431 | `EVIDENCE_COARSE_SHIFT` | `[-10.5, -13.5]` | 16.87 | 34.19 | +0.108% | 1.53% | 8 | 12.939->11.881 | 15.21%->28.72% | 277 | 26 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 116 | `Mekhali` | 645 | `EVIDENCE_COARSE_SHIFT` | `[9.0, 12.0]` | 15.03 | 32.61 | +0.193% | 1.34% | 13 | 23.424->22.152 | 10.67%->16.72% | 570 | 11 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
| 117 | `Ghadagewadi` | 222 | `EVIDENCE_COARSE_SHIFT` | `[3.0, 10.5]` | 11.06 | 28.66 | +0.144% | 1.47% | 1 | 24.362->24.1 | 10.39%->16.55% | 61 | 1 | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |
