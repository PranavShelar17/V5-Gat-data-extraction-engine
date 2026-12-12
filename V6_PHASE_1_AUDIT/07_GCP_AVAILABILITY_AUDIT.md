# 07 — Ground Control Point (GCP) Availability Audit
## 1. Executive Summary (`VERIFIED`)
- **Independent RTK/GNSS Survey GCPs:** `0 / 117` villages.
- **User-Provided Visual Reference (`final_gat_mmkh.kmz`):** **`1 / 117` villages (`Malegaon_Khurd`)** — `225` named / `17` unnamed polygons (`215` unique valid Gats after deduplication); `49` held-out audit points used in V5.
- **BhuNaksha-Derived Only (`NO_INDEPENDENT_GCP`):** **`116 / 117` villages** rely strictly on BhuNaksha SQLite/WMS polygons, single/multi-date satellite imagery, and sequential BFS neighbor centroids (`control_point_count` in V5 audit reflects BFS neighbor anchors, **not** independent ground control points).
- **Sample Prototypes (`04_Audited_Master_Baramati/06_Sample_Prototypes/`):** Small local calibration scripts exist for `Ambi_Budruk`, `Kanheri`, `Ghumai_Devi`, and `Gopal_Baug`, but these are localized visual overlays without independent RTK survey checkpoints.

## 2. Evaluation of `final_gat_mmkh.kmz` as Independent Validation Evidence
- **Source & Nature:** User-digitized visual alignment in Google Earth Pro (`USER_MANUAL_KMZ_BENCHMARK`), stated as ground-aligned against Google Satellite imagery (`05_run_all_baramati_117.py:4, 45`).
- **Strengths:** Accurately reflects visual field bunds and canal corridors on Google Satellite; independent of the BhuNaksha SQLite portal coordinates.
- **Limitations (`VERIFIED`):**
  1. **Not RTK/DGPS Survey:** Inherits Google Earth Pro orthorectification/terrain error (`~1–3 m`).
  2. **Duplicate & Outlier Entries:** Raw KMZ contains 7 duplicate Gat numbers (`100, 126, 142, 152, 212, 102, 23`), 3 invalid/sliver geometries (`132, 138` in V5), and `Gat 62` (`248.39 m` centroid difference vs. SQLite).
  3. **Leakage Risk in V4:** `01_prepare_mmkh_training.py` and `02c_train_v4_multivillage_model.py` used `final_gat_mmkh.kmz` to train V4 bund models; V6 must strictly separate fitting GCPs from held-out validation/audit points.

## 3. Complete 117-Village GCP Availability Matrix (`VERIFIED`)
| # | Village Name | Village Code | Official Gats | Independent Val. Pts | Reference Source | GCP Status |
|---:|---|---|---:|---:|---|---|
| 1 | `Ambi_Budruk` | `272500130317150000` | 424 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 2 | `Ambi_Khurd` | `272500130317140000` | 289 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 3 | `Anjangaon` | `272500130317510000` | 300 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 4 | `Baburdi` | `272500130317220000` | 637 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 5 | `Bajrangwadi` | `272500130317990000` | 170 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 6 | `Baramati_Rural` | `272500130318150000` | 372 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 7 | `Barhanpur` | `272500130317410000` | 286 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 8 | `Bhilarwadi` | `272500130317530000` | 222 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 9 | `Bhondvewadi` | `272500130317130000` | 1044 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 10 | `Chandgudewadi` | `272500130317180000` | 355 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 11 | `Chaudharwadi` | `272500130317630000` | 299 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 12 | `Chopadaj` | `272500130317660000` | 400 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 13 | `Dandwadi` | `272500130317070000` | 765 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 14 | `Deulgaon_Rasal` | `272500130317240000` | 742 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 15 | `Deulwadi` | `272500130317740000` | 326 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 16 | `Dhakale` | `272500130317540000` | 510 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 17 | `Dhekalwadi` | `272500130318190000` | 423 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 18 | `Dhumalwadi` | `272500130317930000` | 308 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 19 | `Dorlewadi` | `272500130318170000` | 754 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 20 | `Gadarwadi` | `272500130317770000` | 397 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 21 | `Gadikhel` | `272500130317310000` | 341 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 22 | `Ghadagewadi` | `272500130318220000` | 222 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 23 | `Gojubavi` | `272500130317370000` | 228 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 24 | `Gunawadi` | `272500130318140000` | 835 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 25 | `Hol` | `272500130317710000` | 370 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 26 | `Jainakwadi` | `272500130317390000` | 262 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 27 | `Jalgaon_KP` | `272500130317500000` | 331 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 28 | `Jalgaon_Supe` | `272500130317250000` | 569 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 29 | `Jalkewadi` | `272500130317570000` | 123 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 30 | `Jalochi` | `272500130318100000` | 314 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 31 | `Jaradwadi` | `272500130317320000` | 489 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 32 | `Jhargadwadi` | `272500130318180000` | 506 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 33 | `Jogawadi` | `272500130317160000` | 420 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 34 | `Kalkhairewadi` | `272500130317200000` | 1109 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 35 | `Kambaleshwar` | `272500130318020000` | 287 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 36 | `Kanadwadi` | `272500130317650000` | 148 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 37 | `Kanheri` | `272500130318110000` | 341 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 38 | `Karanje` | `272500130317750000` | 301 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 39 | `Karanjepul` | `272500130317800000` | 329 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 40 | `Karhati` | `272500130317230000` | 1406 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 41 | `Karhavagaj` | `272500130317520000` | 555 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 42 | `Karkhel` | `272500130317340000` | 679 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 43 | `Katewadi` | `272500130318120000` | 494 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 44 | `Katphal` | `272500130317380000` | 380 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 45 | `Khamgalwadi` | `272500130317550000` | 153 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 46 | `Khandaj` | `272500130318050000` | 637 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 47 | `Khandobachiwadi` | `272500130317760000` | 220 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 48 | `Khandukhairewadi` | `272500130317190000` | 462 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 49 | `Kharadewadi` | `272500130317260000` | 305 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 50 | `Kololi` | `272500130317090000` | 193 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 51 | `Korhale_Budruk` | `272500130317680000` | 567 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 52 | `Korhale_Khurd` | `272500130317850000` | 348 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 53 | `Kurnewadi` | `272500130317950000` | 311 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 54 | `Kutwalwadi` | `272500130317120000` | 819 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 55 | `Late` | `272500130318000000` | 147 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 56 | `Lonibhapkar` | `272500130317470000` | 1007 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 57 | `Magarwadi` | `272500130317730000` | 477 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 58 | `Malad` | `272500130318160000` | 262 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 59 | `Malegaon_Budruk` | `272500130317880000` | 651 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 60 | `Malegaon_Khurd` | `272500130317870000` | 225 | 49 | final_gat_mmkh.kmz (Manual Visual KMZ) | PARTIAL_VISUAL_REFERENCE (No RTK) |
| 61 | `Malshikarewadi` | `272500130317700000` | 122 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 62 | `Malwadi` | `272500130317490000` | 1079 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 63 | `Malwadi_Late` | `272500130317980000` | 172 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 64 | `Manappawadi` | `272500130317940000` | 131 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 65 | `Masalwadi` | `272500130317590000` | 285 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 66 | `Medad` | `272500130317430000` | 573 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 67 | `Mekhali` | `272500130318210000` | 645 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 68 | `Modhave` | `272500130317610000` | 467 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 69 | `Moralwadi` | `272500130317600000` | 343 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 70 | `Morgaon` | `272500130317170000` | 1124 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 71 | `Mudhale` | `272500130317560000` | 843 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 72 | `Murti` | `272500130317450000` | 771 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 73 | `Murum` | `272500130317830000` | 716 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 74 | `Naroli` | `272500130317080000` | 192 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 75 | `Nepatwalan` | `272500130317420000` | 216 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 76 | `Nimbodi` | `272500130317300000` | 256 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 77 | `Nimbut` | `272500130317780000` | 674 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 78 | `Niravagaj` | `272500130318060000` | 790 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 79 | `Pahunewadi` | `272500130317890000` | 284 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 80 | `Palshiwadi` | `272500130317580000` | 701 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 81 | `Pandare` | `272500130317910000` | 446 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 82 | `Pandharwadi` | `272500130318010000` | 102 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 83 | `Pansarewadi` | `272500130317100000` | 767 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 84 | `Parwadi` | `272500130317290000` | 969 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 85 | `Pawaimal` | `272500130317920000` | 343 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 86 | `Pimpali` | `272500130318130000` | 349 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 87 | `Pinglewasti` | `272500130317970000` | 77 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 88 | `Rui` | `272500130318090000` | 143 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 89 | `Sablewadi` | `272500130317280000` | 441 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 90 | `Sadobachiwadi` | `272500130317840000` | 241 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 91 | `Sangvi` | `272500130318030000` | 681 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 92 | `Sastewadi` | `272500130317720000` | 265 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 93 | `Sawal` | `272500130318080000` | 339 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 94 | `Sawantwadi` | `272500130317400000` | 192 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 95 | `Sayambachiwadi` | `272500130317480000` | 680 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 96 | `Sherewadi` | `272500130317210000` | 331 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 97 | `Shiravali` | `272500130318040000` | 335 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 98 | `Shirshne` | `272500130317960000` | 123 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 99 | `Shirsuphal` | `272500130317270000` | 733 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 100 | `Songaon` | `272500130318200000` | 431 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 101 | `Sonkaswadi` | `272500130317860000` | 393 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 102 | `Sonwadi_Supe` | `272500130317350000` | 270 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 103 | `Sortewadi` | `272500130317790000` | 443 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 104 | `Supa` | `272500130317110000` | 459 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 105 | `Tandulwadi` | `272500130317440000` | 394 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 106 | `Tardoli` | `272500130317460000` | 575 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 107 | `Thopatewadi` | `272500130317690000` | 180 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 108 | `Umbarwadi` | `272500130317620000` | 307 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 109 | `Undawadi_KP` | `272500130317360000` | 592 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 110 | `Undawadi_Supe` | `272500130317330000` | 316 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 111 | `Vadgaon_Nimbalkar` | `272500130317670000` | 732 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 112 | `Vadhane` | `272500130317060000` | 281 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 113 | `Vaki` | `272500130317640000` | 423 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 114 | `Vanjarwadi` | `272500130318070000` | 167 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 115 | `Waghalwadi` | `272500130317810000` | 206 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 116 | `Wanewadi` | `272500130317820000` | 733 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
| 117 | `Yelevasti` | `272500130317900000` | 245 | 0 | BhuNaksha SQLite/WMS + BFS Neighbors Only | NO_INDEPENDENT_GCP |
