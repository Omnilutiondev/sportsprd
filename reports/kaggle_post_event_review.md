# Post-event review — Kaggle holdout

Test seasons only. Tags: high-confidence miss, coin flip, cold start, rest mismatch, draw.

## soccer

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 9882 | 0.2972 | 0.3068 | 0.0096 |
| 40-50 | 5842 | 0.4472 | 0.442 | -0.0052 |
| 50-60 | 3460 | 0.5441 | 0.5445 | 0.0004 |
| 60-70 | 1493 | 0.6427 | 0.6544 | 0.0117 |
| 70-100 | 1369 | 0.7788 | 0.786 | 0.0072 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 6322 | 0.6227 | 0.6398 | 0.2248 |
| high_confidence | 5698 | 0.7743 | 0.5219 | 0.1707 |
| rest_uneven | 2097 | 0.6409 | 0.6347 | 0.2226 |
| cold_start | 152 | 0.5921 | 0.652 | 0.2303 |
| league:2. Bundesliga | 918 | 0.6133 | 0.6616 | 0.2343 |
| league:Bundesliga | 918 | 0.6786 | 0.5957 | 0.2045 |
| league:Championship | 2196 | 0.6075 | 0.6585 | 0.2333 |
| league:Eredivisie | 918 | 0.6776 | 0.5922 | 0.2037 |
| league:La Liga | 1140 | 0.6693 | 0.6055 | 0.2086 |
| league:League One | 1656 | 0.6099 | 0.6511 | 0.2299 |
| league:League Two | 1656 | 0.5948 | 0.6679 | 0.2375 |
| league:Ligue 1 | 918 | 0.6438 | 0.6344 | 0.2221 |
| league:Ligue 2 | 990 | 0.602 | 0.6668 | 0.2369 |
| league:National League | 1656 | 0.6226 | 0.6504 | 0.2293 |
| league:Premier League | 1140 | 0.6588 | 0.6144 | 0.2134 |
| league:Premiership | 684 | 0.6901 | 0.593 | 0.2035 |
| league:Primeira Liga | 918 | 0.7092 | 0.5666 | 0.1927 |
| league:Pro League | 935 | 0.6738 | 0.6233 | 0.2164 |
| league:Segunda Division | 1386 | 0.5772 | 0.6755 | 0.2413 |
| league:Serie A | 1140 | 0.6772 | 0.6029 | 0.208 |
| league:Serie B | 1140 | 0.6061 | 0.6525 | 0.2303 |
| league:Super League | 709 | 0.7094 | 0.5756 | 0.1958 |
| league:Super Lig | 1028 | 0.6411 | 0.6175 | 0.2149 |
| season:2023-2024 | 7439 | 0.6434 | 0.6277 | 0.2193 |
| season:2024-2025 | 7321 | 0.6331 | 0.6367 | 0.2234 |
| season:2025-2026 | 7286 | 0.6349 | 0.635 | 0.2225 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 4733 |
| cold_start | 152 |
| draw | 5784 |
| high_confidence_miss | 1286 |
| rest_mismatch | 2097 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2026-02-13 | Eredivisie | Volendam vs PSV Eindhoven | 2-1 | 0.0776 | 1 | high_confidence_miss |
| 2025-05-26 | Super Lig | Hatayspor vs Fenerbahce | 4-2 | 0.0804 | 1 | high_confidence_miss |
| 2025-01-18 | Eredivisie | Zwolle vs PSV Eindhoven | 3-1 | 0.0848 | 1 | high_confidence_miss |
| 2025-04-06 | Premiership | St Johnstone vs Celtic | 1-0 | 0.0866 | 1 | high_confidence_miss |
| 2025-11-09 | Super Lig | Kocaelispor vs Galatasaray | 1-0 | 0.0874 | 1 | high_confidence_miss |
| 2024-03-30 | Primeira Liga | Estoril vs Porto | 1-0 | 0.0882 | 1 | high_confidence_miss |
| 2024-12-14 | Eredivisie | Heerenveen vs PSV Eindhoven | 1-0 | 0.0902 | 1 | high_confidence_miss |
| 2026-05-10 | Primeira Liga | AVS vs Porto | 3-1 | 0.0922 | 1 | high_confidence_miss |
| 2024-04-14 | Premiership | Ross County vs Rangers | 3-2 | 0.0923 | 1 | high_confidence_miss |
| 2025-01-12 | Primeira Liga | Nacional vs Porto | 2-0 | 0.094 | 1 | high_confidence_miss |
| 2026-02-21 | Super Lig | Konyaspor vs Galatasaray | 2-0 | 0.0948 | 1 | high_confidence_miss |
| 2023-09-30 | Premier League | Wolves vs Man City | 2-1 | 0.0953 | 1 | high_confidence_miss |

## baseball

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 206 | 0.374 | 0.3883 | 0.0144 |
| 40-50 | 1337 | 0.4619 | 0.4533 | -0.0086 |
| 50-60 | 2344 | 0.5496 | 0.5469 | -0.0027 |
| 60-70 | 962 | 0.6326 | 0.6331 | 0.0004 |
| 70-100 | 10 | 0.7049 | 0.9 | 0.1951 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 3316 | 0.573 | 0.6769 | 0.242 |
| high_confidence | 10 | 0.9 | 0.4352 | 0.1274 |
| rest_uneven | 4 | 0.75 | 0.639 | 0.2233 |
| season:2024 | 2429 | 0.5673 | 0.68 | 0.2435 |
| season:2025 | 2430 | 0.5675 | 0.6788 | 0.243 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 2067 |
| high_confidence_miss | 1 |
| rest_mismatch | 4 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2024-09-04 | MLB | BAL vs CHA | 1-8 | 0.7016 | 0 | high_confidence_miss |
| 2024-05-16 | MLB | LAN vs CIN | 2-7 | 0.6974 | 0 |  |
| 2025-05-28 | MLB | NYN vs CHA | 4-9 | 0.6906 | 0 |  |
| 2025-05-16 | MLB | LAN vs ANA | 2-6 | 0.6879 | 0 |  |
| 2025-06-15 | MLB | ATL vs COL | 1-10 | 0.687 | 0 |  |
| 2024-09-21 | MLB | LAN vs COL | 3-6 | 0.685 | 0 |  |
| 2025-04-24 | MLB | MIN vs CHA | 0-3 | 0.6844 | 0 |  |
| 2025-05-18 | MLB | LAN vs ANA | 4-6 | 0.6837 | 0 |  |
| 2024-05-31 | MLB | LAN vs COL | 1-4 | 0.6833 | 0 |  |
| 2025-06-10 | MLB | HOU vs CHA | 2-4 | 0.6828 | 0 |  |
| 2024-04-26 | MLB | BAL vs OAK | 2-3 | 0.6807 | 0 |  |
| 2024-06-01 | MLB | ATL vs OAK | 9-11 | 0.6805 | 0 |  |

## americanfootball

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 144 | 0.3384 | 0.2986 | -0.0398 |
| 40-50 | 147 | 0.4481 | 0.4014 | -0.0468 |
| 50-60 | 164 | 0.5511 | 0.5488 | -0.0023 |
| 60-70 | 123 | 0.6431 | 0.5854 | -0.0578 |
| 70-100 | 141 | 0.7877 | 0.8227 | 0.035 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 428 | 0.6495 | 0.6115 | 0.2126 |
| high_confidence | 170 | 0.7824 | 0.5034 | 0.1634 |
| rest_uneven | 162 | 0.642 | 0.6301 | 0.2194 |
| season:2024 | 285 | 0.6632 | 0.629 | 0.2195 |
| season:2025 | 284 | 0.6303 | 0.6274 | 0.2193 |
| season:2026 | 150 | 0.66 | 0.6171 | 0.2151 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 160 |
| high_confidence_miss | 37 |
| rest_mismatch | 162 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2025-01-05 | NFL | GB vs CHI | 22-24 | 0.8844 | 0 | high_confidence_miss, rest_mismatch |
| 2026-01-04 | NFL | PHI vs WAS | 17-24 | 0.8744 | 0 | high_confidence_miss, rest_mismatch |
| 2024-09-22 | NFL | LV vs CAR | 22-36 | 0.8451 | 0 | high_confidence_miss |
| 2025-10-05 | NFL | BUF vs NE | 20-23 | 0.8238 | 0 | high_confidence_miss |
| 2025-11-02 | NFL | GB vs CAR | 13-16 | 0.811 | 0 | high_confidence_miss |
| 2024-09-22 | NFL | NO vs PHI | 12-15 | 0.8045 | 0 | high_confidence_miss |
| 2026-10-18 | NFL | LA vs ARI | 16-18 | 0.7994 | 0 | high_confidence_miss |
| 2025-11-27 | NFL | BAL vs CIN | 14-32 | 0.7967 | 0 | high_confidence_miss |
| 2026-09-13 | NFL | LAC vs ARI | 14-26 | 0.7814 | 0 | high_confidence_miss |
| 2026-09-27 | NFL | WAS vs SEA | 33-31 | 0.2251 | 1 | high_confidence_miss |
| 2025-10-05 | NFL | ARI vs TEN | 21-22 | 0.7706 | 0 | high_confidence_miss, rest_mismatch |
| 2025-11-02 | NFL | DET vs MIN | 24-27 | 0.7705 | 0 | high_confidence_miss, rest_mismatch |

## basketball

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 545 | 0.3029 | 0.2789 | -0.024 |
| 40-50 | 400 | 0.4507 | 0.4025 | -0.0482 |
| 50-60 | 448 | 0.5505 | 0.5156 | -0.0349 |
| 60-70 | 503 | 0.6497 | 0.666 | 0.0163 |
| 70-100 | 723 | 0.7982 | 0.7773 | -0.0209 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 1674 | 0.6738 | 0.6038 | 0.2079 |
| high_confidence | 968 | 0.7882 | 0.5107 | 0.1651 |
| rest_uneven | 58 | 0.6897 | 0.6191 | 0.216 |
| league:NBA | 2450 | 0.6718 | 0.6052 | 0.2087 |
| league:NBA Playoffs | 169 | 0.6746 | 0.6463 | 0.2265 |
| season:2024-25 | 1309 | 0.6639 | 0.612 | 0.2121 |
| season:2025-26 | 1310 | 0.6802 | 0.6037 | 0.2076 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 427 |
| high_confidence_miss | 205 |
| rest_mismatch | 58 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2025-02-01 | NBA | MIN vs WAS | 103-105 | 0.9341 | 0 | high_confidence_miss |
| 2026-01-05 | NBA | OKC vs CHA | 97-124 | 0.9257 | 0 | high_confidence_miss |
| 2026-01-23 | NBA | OKC vs IND | 114-117 | 0.9126 | 0 | high_confidence_miss |
| 2026-03-07 | NBA | DET vs BKN | 105-107 | 0.9121 | 0 | high_confidence_miss |
| 2026-02-05 | NBA | DET vs WAS | 117-126 | 0.9022 | 0 | high_confidence_miss |
| 2025-04-13 | NBA | MIA vs WAS | 118-119 | 0.8941 | 0 | high_confidence_miss |
| 2025-11-22 | NBA | DEN vs SAC | 123-128 | 0.8921 | 0 | high_confidence_miss |
| 2024-11-12 | NBA | BOS vs ATL | 116-117 | 0.8871 | 0 | high_confidence_miss |
| 2025-10-22 | NBA | BOS vs PHI | 116-117 | 0.8832 | 0 | high_confidence_miss |
| 2025-02-19 | NBA | LAL vs CHA | 97-100 | 0.8819 | 0 | high_confidence_miss |
| 2025-11-21 | NBA | BOS vs BKN | 105-113 | 0.8794 | 0 | high_confidence_miss |
| 2026-03-15 | NBA | CLE vs DAL | 120-130 | 0.8774 | 0 | high_confidence_miss |

## rugby

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 73 | 0.2807 | 0.1781 | -0.1026 |
| 40-50 | 438 | 0.4347 | 0.468 | 0.0333 |
| 50-60 | 349 | 0.5347 | 0.6848 | 0.1501 |
| 60-70 | 21 | 0.6552 | 0.6667 | 0.0115 |
| 70-100 | 1101 | 0.782 | 0.8247 | 0.0427 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 1471 | 0.7893 | 0.5076 | 0.166 |
| high_confidence | 1164 | 0.8265 | 0.4533 | 0.1416 |
| rest_uneven | 294 | 0.7041 | 0.5475 | 0.1843 |
| cold_start | 15 | 0.7333 | 0.5025 | 0.1719 |
| league:Challenge Cup | 159 | 0.7358 | 0.5634 | 0.189 |
| league:Champions Cup | 199 | 0.8141 | 0.5267 | 0.1735 |
| league:Premiership Rugby | 286 | 0.6853 | 0.5746 | 0.1967 |
| league:Super Rugby Pacific | 245 | 0.7306 | 0.5567 | 0.1875 |
| league:Top 14 | 580 | 0.731 | 0.5382 | 0.1795 |
| league:United Rugby Championship | 448 | 0.7388 | 0.5341 | 0.1791 |
| season:2024 | 644 | 0.722 | 0.554 | 0.1875 |
| season:2025 | 607 | 0.7315 | 0.5534 | 0.1854 |
| season:2026 | 601 | 0.7438 | 0.5314 | 0.1768 |
| season:2027 | 130 | 0.7538 | 0.5379 | 0.1802 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 414 |
| cold_start | 15 |
| high_confidence_miss | 202 |
| rest_mismatch | 294 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2026-04-05 | Challenge Cup | Stade Francais Paris vs Dragons | 31-36 | 0.92 | 0 | high_confidence_miss |
| 2026-05-30 | Super Rugby Pacific | Brumbies vs Moana Pasifika | 19-21 | 0.8704 | 0 | high_confidence_miss |
| 2025-02-14 | United Rugby Championship | Edinburgh vs Zebre | 17-22 | 0.8704 | 0 | high_confidence_miss |
| 2025-01-25 | Top 14 | Bordeaux Begles vs Lyon | 20-22 | 0.8672 | 0 | high_confidence_miss |
| 2025-01-26 | United Rugby Championship | Ulster vs Zebre | 14-15 | 0.8672 | 0 | high_confidence_miss |
| 2025-02-15 | United Rugby Championship | Bulls vs Sharks | 19-29 | 0.8672 | 0 | high_confidence_miss, rest_mismatch |
| 2024-03-02 | Super Rugby Pacific | Crusaders vs New South Wales Waratahs | 24-37 | 0.8672 | 0 | high_confidence_miss |
| 2026-06-06 | Top 14 | Bordeaux Begles vs Clermont Auvergne | 31-34 | 0.8672 | 0 | high_confidence_miss, rest_mismatch |
| 2025-02-22 | Super Rugby Pacific | Brumbies vs Western Force | 42-45 | 0.8672 | 0 | high_confidence_miss |
| 2025-06-07 | Super Rugby Pacific | Chiefs vs Blues | 19-20 | 0.8672 | 0 | high_confidence_miss, rest_mismatch |
| 2024-09-29 | Top 14 | Stade Toulousain vs Bordeaux Begles | 12-16 | 0.8672 | 0 | high_confidence_miss |
| 2024-02-17 | Top 14 | Bordeaux Begles vs Pau | 10-20 | 0.8672 | 0 | high_confidence_miss |

## handball

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 585 | 0.2658 | 0.2291 | -0.0367 |
| 40-50 | 322 | 0.4513 | 0.4472 | -0.0041 |
| 50-60 | 418 | 0.549 | 0.5263 | -0.0227 |
| 60-70 | 382 | 0.6504 | 0.6466 | -0.0038 |
| 70-100 | 603 | 0.8187 | 0.8557 | 0.037 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 1403 | 0.7006 | 0.5551 | 0.1885 |
| high_confidence | 937 | 0.8602 | 0.3974 | 0.1196 |
| rest_uneven | 303 | 0.7228 | 0.551 | 0.1867 |
| cold_start | 60 | 0.8167 | 0.4933 | 0.1622 |
| league:1. Handball-Bundesliga | 918 | 0.7418 | 0.5164 | 0.1721 |
| league:2. Handball-Bundesliga | 918 | 0.6318 | 0.6161 | 0.2145 |
| league:EHF Champions League Men | 474 | 0.7405 | 0.5329 | 0.1785 |
| season:2023-2024 | 612 | 0.6732 | 0.5849 | 0.201 |
| season:2023-24 | 132 | 0.7652 | 0.5285 | 0.1756 |
| season:2024-2025 | 612 | 0.6748 | 0.5473 | 0.1869 |
| season:2024-25 | 132 | 0.6515 | 0.601 | 0.209 |
| season:2025-2026 | 612 | 0.7124 | 0.5665 | 0.1921 |
| season:2025-26 | 132 | 0.7576 | 0.5147 | 0.1696 |
| season:2026-27 | 78 | 0.8205 | 0.4558 | 0.1464 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 369 |
| cold_start | 60 |
| draw | 211 |
| high_confidence_miss | 131 |
| rest_mismatch | 303 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2026-04-25 | 1. Handball-Bundesliga | THW Kiel vs SC DHfK Leipzig | 28-28 | 0.924 | 0 | high_confidence_miss, rest_mismatch, draw |
| 2023-09-10 | 1. Handball-Bundesliga | THW Kiel vs MT Melsungen | 30-35 | 0.9152 | 0 | high_confidence_miss |
| 2024-05-30 | 1. Handball-Bundesliga | Füchse Berlin vs Bergischer HC | 29-30 | 0.9146 | 0 | high_confidence_miss |
| 2025-05-28 | 1. Handball-Bundesliga | TSV Hannover-Burgdorf vs 1. VfL Potsdam | 26-27 | 0.9064 | 0 | high_confidence_miss, rest_mismatch |
| 2025-09-04 | 1. Handball-Bundesliga | SG Flensburg-Handewitt vs TVB Stuttgart | 29-29 | 0.9035 | 0 | high_confidence_miss, draw |
| 2026-05-21 | 1. Handball-Bundesliga | Füchse Berlin vs TSV Hannover-Burgdorf | 30-30 | 0.9021 | 0 | high_confidence_miss, draw |
| 2026-05-01 | 1. Handball-Bundesliga | TBV Lemgo Lippe vs GWD Minden | 28-32 | 0.8967 | 0 | high_confidence_miss |
| 2023-12-10 | 1. Handball-Bundesliga | Füchse Berlin vs FRISCH AUF! Göppingen | 29-29 | 0.8937 | 0 | high_confidence_miss, draw |
| 2025-12-27 | 1. Handball-Bundesliga | TSV Hannover-Burgdorf vs GWD Minden | 26-26 | 0.8934 | 0 | high_confidence_miss, draw |
| 2025-12-05 | 1. Handball-Bundesliga | VfL Gummersbach vs Bergischer HC | 29-29 | 0.8847 | 0 | high_confidence_miss, draw |
| 2024-02-18 | 1. Handball-Bundesliga | TSV Hannover-Burgdorf vs SC Magdeburg | 28-27 | 0.1185 | 1 | high_confidence_miss, rest_mismatch |
| 2024-05-16 | 1. Handball-Bundesliga | THW Kiel vs Rhein-Neckar Löwen | 26-30 | 0.8758 | 0 | high_confidence_miss |

## hockey

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 162 | 0.371 | 0.3333 | -0.0377 |
| 40-50 | 920 | 0.4594 | 0.4554 | -0.004 |
| 50-60 | 1530 | 0.551 | 0.5209 | -0.0301 |
| 60-70 | 908 | 0.6407 | 0.6663 | 0.0256 |
| 70-100 | 219 | 0.7343 | 0.7169 | -0.0174 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 2657 | 0.5868 | 0.6656 | 0.2365 |
| high_confidence | 220 | 0.7136 | 0.6001 | 0.2047 |
| rest_uneven | 335 | 0.6 | 0.6596 | 0.2333 |
| cold_start | 77 | 0.6623 | 0.6173 | 0.2139 |
| league:Australian Ice Hockey League | 154 | 0.6169 | 0.6546 | 0.2312 |
| league:DEL | 481 | 0.6424 | 0.6407 | 0.2246 |
| league:Liiga | 668 | 0.5913 | 0.6617 | 0.2347 |
| league:NHL | 1951 | 0.5443 | 0.6852 | 0.2459 |
| league:SHL | 485 | 0.633 | 0.6574 | 0.2325 |
| season:2026 | 154 | 0.6169 | 0.6546 | 0.2312 |
| season:20252026 | 2736 | 0.5786 | 0.6733 | 0.2402 |
| season:20262027 | 849 | 0.5771 | 0.664 | 0.2359 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 1338 |
| cold_start | 77 |
| high_confidence_miss | 63 |
| rest_mismatch | 335 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2026-09-17 | Liiga | Lukko vs Sport | 1-2 | 0.8208 | 0 | high_confidence_miss, rest_mismatch |
| 2025-12-28 | NHL | Stars vs Blackhawks | 3-4 | 0.8165 | 0 | high_confidence_miss |
| 2025-12-07 | NHL | Hurricanes vs Sharks | 1-4 | 0.8066 | 0 | high_confidence_miss |
| 2025-10-23 | NHL | Rangers vs Sharks | 5-6 | 0.7926 | 0 | high_confidence_miss |
| 2025-10-04 | NHL | Golden Knights vs Sharks | 1-4 | 0.7877 | 0 | high_confidence_miss |
| 2025-12-12 | NHL | Maple Leafs vs Sharks | 2-3 | 0.7821 | 0 | high_confidence_miss |
| 2026-11-19 | Liiga | Tappara vs Sport | 2-3 | 0.7815 | 0 | high_confidence_miss, rest_mismatch |
| 2025-09-27 | NHL | Blues vs Blackhawks | 2-4 | 0.7781 | 0 | high_confidence_miss |
| 2026-04-02 | NHL | Avalanche vs Canucks | 6-8 | 0.7686 | 0 | high_confidence_miss |
| 2025-10-26 | NHL | Wild vs Sharks | 5-6 | 0.7673 | 0 | high_confidence_miss |
| 2026-01-23 | NHL | Hurricanes vs Blackhawks | 3-4 | 0.762 | 0 | high_confidence_miss |
| 2026-01-22 | NHL | Avalanche vs Ducks | 1-2 | 0.7598 | 0 | high_confidence_miss |

## tennis

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 2397 | 0.2893 | 0.2557 | -0.0336 |
| 40-50 | 1773 | 0.4507 | 0.4422 | -0.0085 |
| 50-60 | 2138 | 0.5525 | 0.5295 | -0.023 |
| 60-70 | 1588 | 0.6448 | 0.6417 | -0.0031 |
| 70-100 | 1176 | 0.7644 | 0.7832 | 0.0187 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 4902 | 0.6267 | 0.6359 | 0.223 |
| high_confidence | 2322 | 0.7959 | 0.4941 | 0.159 |
| rest_uneven | 3308 | 0.6587 | 0.6103 | 0.2117 |
| cold_start | 1393 | 0.6167 | 0.6383 | 0.2243 |
| league:ATP | 4348 | 0.6509 | 0.6192 | 0.2156 |
| league:WTA | 4724 | 0.6382 | 0.6279 | 0.2195 |
| season:2025 | 5554 | 0.6449 | 0.6238 | 0.2176 |
| season:2026 | 3518 | 0.6433 | 0.6236 | 0.2177 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 1891 |
| cold_start | 1393 |
| high_confidence_miss | 474 |
| rest_mismatch | 3308 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2025-10-01 | ATP | Tallon Griekspoor vs Jannik Sinner | 1-0 | 0.0901 | 1 | high_confidence_miss |
| 2026-05-25 | ATP | Jannik Sinner vs Juan Manuel Cerundolo | 0-1 | 0.9081 | 0 | high_confidence_miss |
| 2026-04-13 | ATP | Tomas Machac vs Carlos Alcaraz | 1-0 | 0.115 | 1 | high_confidence_miss |
| 2026-02-23 | ATP | Alex De Minaur vs Patrick Kypson | 0-1 | 0.8837 | 0 | high_confidence_miss, rest_mismatch |
| 2025-09-24 | WTA | Emma Navarro vs Iga Swiatek | 1-0 | 0.1178 | 1 | high_confidence_miss |
| 2025-03-19 | ATP | David Goffin vs Carlos Alcaraz | 1-0 | 0.1308 | 1 | high_confidence_miss, rest_mismatch |
| 2025-03-18 | WTA | Iga Swiatek vs Alexandra Eala | 0-1 | 0.8665 | 0 | high_confidence_miss |
| 2025-03-18 | WTA | Madison Keys vs Alexandra Eala | 0-1 | 0.8621 | 0 | high_confidence_miss |
| 2026-03-17 | WTA | Magda Linette vs Iga Swiatek | 1-0 | 0.1388 | 1 | high_confidence_miss, rest_mismatch |
| 2025-08-25 | WTA | Priscilla Hon vs Liudmila Samsonova | 1-0 | 0.1396 | 1 | high_confidence_miss |
| 2026-04-21 | WTA | Aryna Sabalenka vs Hailey Baptiste | 0-1 | 0.8579 | 0 | high_confidence_miss |
| 2025-02-03 | ATP | Andrea Vavassori vs Felix Auger Aliassime | 1-0 | 0.1423 | 1 | high_confidence_miss, rest_mismatch |

## volleyball

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 1292 | 0.2129 | 0.2159 | 0.0031 |
| 40-50 | 417 | 0.4482 | 0.47 | 0.0219 |
| 50-60 | 510 | 0.5527 | 0.5353 | -0.0174 |
| 60-70 | 584 | 0.6517 | 0.5753 | -0.0763 |
| 70-100 | 1972 | 0.8563 | 0.8205 | -0.0359 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 3066 | 0.7264 | 0.5248 | 0.1774 |
| high_confidence | 2924 | 0.8266 | 0.4327 | 0.1364 |
| rest_uneven | 677 | 0.7016 | 0.5564 | 0.1889 |
| cold_start | 57 | 0.5789 | 0.659 | 0.2336 |
| league:NCAA | 4741 | 0.7262 | 0.5299 | 0.1785 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 433 |
| cold_start | 57 |
| high_confidence_miss | 507 |
| rest_mismatch | 677 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2026-10-10 | NCAA | Saint Louis Billikens vs Dayton Flyers | 3-1 | 0.0173 | 1 | high_confidence_miss |
| 2026-10-23 | NCAA | Northern Kentucky Norse vs Robert Morris Colonials | 2-3 | 0.9764 | 0 | high_confidence_miss, rest_mismatch |
| 2026-09-11 | NCAA | Arizona State Sun Devils vs UC Davis Aggies | 1-3 | 0.9728 | 0 | high_confidence_miss |
| 2026-10-30 | NCAA | Charleston Cougars vs William & Mary Tribe | 1-3 | 0.9705 | 0 | high_confidence_miss, rest_mismatch |
| 2026-10-17 | NCAA | USC Trojans vs Ohio State Buckeyes | 2-3 | 0.9682 | 0 | high_confidence_miss |
| 2026-11-07 | NCAA | UT Rio Grande Valley Vaqueros vs Northwestern State Demons | 1-3 | 0.9669 | 0 | high_confidence_miss |
| 2026-10-10 | NCAA | Cal State Fullerton Titans vs UC Santa Barbara Gauchos | 3-2 | 0.036 | 1 | high_confidence_miss, rest_mismatch |
| 2026-11-06 | NCAA | James Madison Dukes vs Old Dominion Monarchs | 1-3 | 0.9619 | 0 | high_confidence_miss |
| 2026-10-11 | NCAA | Arkansas Razorbacks vs Texas A&M Aggies | 3-1 | 0.0416 | 1 | high_confidence_miss, rest_mismatch |
| 2026-10-24 | NCAA | Wisconsin Badgers vs Washington Huskies | 2-3 | 0.9523 | 0 | high_confidence_miss |
| 2026-09-25 | NCAA | West Virginia Mountaineers vs Arizona State Sun Devils | 3-2 | 0.0493 | 1 | high_confidence_miss |
| 2026-10-07 | NCAA | Southern Jaguars vs Alcorn State Braves | 1-3 | 0.9502 | 0 | high_confidence_miss |

## esports_dota2

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 161 | 0.3519 | 0.2795 | -0.0724 |
| 40-50 | 306 | 0.4574 | 0.4183 | -0.0391 |
| 50-60 | 458 | 0.541 | 0.5284 | -0.0126 |
| 60-70 | 142 | 0.6386 | 0.7535 | 0.1149 |
| 70-100 | 13 | 0.7298 | 0.7692 | 0.0394 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 613 | 0.5856 | 0.6599 | 0.2337 |
| high_confidence | 35 | 0.7143 | 0.5992 | 0.2046 |
| rest_uneven | 249 | 0.5904 | 0.6646 | 0.2358 |
| cold_start | 436 | 0.5436 | 0.6788 | 0.2428 |
| league:DreamLeague Season 30 Qualifiers | 114 | 0.5439 | 0.6754 | 0.2411 |
| league:EPL Masters 2026  | 224 | 0.6384 | 0.65 | 0.2289 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 498 |
| cold_start | 436 |
| high_confidence_miss | 10 |
| rest_mismatch | 249 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2026-08-24 | Party To Play league | повер ренджерс vs PODNEBESNYA PRIME | 0-1 | 0.7563 | 0 | high_confidence_miss, cold_start, rest_mismatch |
| 2026-10-23 | PARI UNIVERSE by FISSURE | Astra Invicta vs BETBOOM TEAM | 2-0 | 0.2438 | 1 | high_confidence_miss, cold_start, rest_mismatch |
| 2026-11-14 | 1win Essence III | DO KONCA vs Yellow Submarine | 2-1 | 0.2515 | 1 | high_confidence_miss, cold_start |
| 2026-10-22 | EPL Masters 2026  | CyberHero vs Yellow Submarine | 2-0 | 0.2585 | 1 | high_confidence_miss |
| 2026-10-11 | DreamLeague Season 30 Qualifiers | The Bot^$ vs The Bros | 1-0 | 0.2768 | 1 | high_confidence_miss, cold_start, rest_mismatch |
| 2026-09-24 | BETBOOM Streamers Battle Dota 15 | Team GPK vs Team Daxak | 1-0 | 0.2769 | 1 | high_confidence_miss, cold_start |
| 2026-10-13 | EPL Masters 2026  | Nemiga Gaming vs Dawn Bulls | 2-1 | 0.2884 | 1 | high_confidence_miss |
| 2026-07-07 | Esports World Cup 2026 | LGD Gaming vs Virtus.pro | 0-1 | 0.7104 | 0 | high_confidence_miss, rest_mismatch |
| 2026-10-15 | 1win Streamers League #3 | Stray Team vs Korb3n Team | 0-2 | 0.7096 | 0 | high_confidence_miss, cold_start |
| 2026-10-13 | 1win Streamers League #3 | Team by_Owl vs stariy_bog Team | 2-1 | 0.2965 | 1 | high_confidence_miss, cold_start |
| 2026-08-23 | The International 2026 | Team Spirit vs TEAM VISION | 3-2 | 0.3016 | 1 |  |
| 2026-09-06 | EPL Masters 2026  | 4ikibamboni vs Level UP esports | 2-0 | 0.3033 | 1 | cold_start |

## esports_cs2

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 1148 | 0.3484 | 0.3815 | 0.0331 |
| 40-50 | 668 | 0.4619 | 0.4671 | 0.0052 |
| 50-60 | 1607 | 0.5537 | 0.56 | 0.0063 |
| 60-70 | 1243 | 0.6576 | 0.642 | -0.0156 |
| 70-100 | 805 | 0.7634 | 0.7578 | -0.0056 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 3655 | 0.6315 | 0.6441 | 0.2264 |
| high_confidence | 885 | 0.7616 | 0.5976 | 0.1835 |
| rest_uneven | 1612 | 0.6321 | 0.6456 | 0.2236 |
| cold_start | 1165 | 0.6635 | 0.6426 | 0.218 |
| league:2026 | 242 | 0.6322 | 0.667 | 0.2246 |
| league:Advanced Europe season 58 2026 | 334 | 0.6347 | 0.6431 | 0.2259 |
| league:Advanced Europe season 59 2026 | 209 | 0.5933 | 0.6681 | 0.2372 |
| league:Season 1 2026 | 114 | 0.5877 | 0.6714 | 0.2394 |
| league:Season 2 2026 | 126 | 0.5952 | 0.6838 | 0.2452 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 1284 |
| cold_start | 1165 |
| high_confidence_miss | 211 |
| rest_mismatch | 1612 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2026-11-17 | Challengers #4 2026 | arroba vs RED Canids Academy | 2-1 | 0.0001 | 1 | high_confidence_miss, cold_start |
| 2026-10-16 | 2026 | Off Chops vs Ground Zero | 2-1 | 0.0001 | 1 | high_confidence_miss, cold_start |
| 2026-07-26 | July 2026 | METANOIA WOLVES vs largadosypelados | 2-0 | 0.0001 | 1 | high_confidence_miss, rest_mismatch |
| 2026-09-09 | Closed Qualifier: Series #2 2026 | DNK vs BIG Academy | 2-1 | 0.0001 | 1 | high_confidence_miss |
| 2026-09-14 | Season 7 2026 | Young27 vs WW Team | 2-0 | 0.0001 | 1 | high_confidence_miss, cold_start |
| 2026-07-19 | July 2026 | METANOIA WOLVES vs largadosypelados | 1-0 | 0.0001 | 1 | high_confidence_miss, rest_mismatch |
| 2026-07-24 | Summer 2026 | Liquid vs Vitality | 2-0 | 0.0928 | 1 | high_confidence_miss |
| 2026-09-08 | Series 9 Closed Qualifier 2026 | BIG Academy vs Morrow Esports | 1-2 | 0.8438 | 0 | high_confidence_miss, cold_start |
| 2026-09-07 | Season 6 2026 | BIG Academy vs BLUEJAYS.de | 0-2 | 0.8235 | 0 | high_confidence_miss, cold_start, rest_mismatch |
| 2026-09-09 | Closed Qualifier 2026 | 100 Thieves vs BBL | 1-2 | 0.8235 | 0 | high_confidence_miss, cold_start, rest_mismatch |
| 2026-08-08 | Open Qualifier 2026 | Eternal Fire vs NADE | 1-2 | 0.8235 | 0 | high_confidence_miss, cold_start, rest_mismatch |
| 2026-07-18 | Series 8 2026 | Nuclear TigeRES vs Atreides | 0-2 | 0.7887 | 0 | high_confidence_miss, rest_mismatch |

## esports_lol

### Calibration buckets

| Bucket | N | Predicted | Actual | Gap |
|---|---:|---:|---:|---:|
| 0-40 | 490 | 0.2513 | 0.298 | 0.0467 |
| 40-50 | 211 | 0.4555 | 0.5355 | 0.0801 |
| 50-60 | 234 | 0.5475 | 0.5812 | 0.0337 |
| 60-70 | 194 | 0.6519 | 0.6804 | 0.0285 |
| 70-100 | 390 | 0.8345 | 0.759 | -0.0755 |

### Segments

| Segment | N | Accuracy | Log loss | Brier |
|---|---:|---:|---:|---:|
| predicted_home | 818 | 0.6895 | 0.6228 | 0.2113 |
| high_confidence | 700 | 0.7557 | 0.576 | 0.1877 |
| rest_uneven | 351 | 0.7009 | 0.5958 | 0.2001 |
| cold_start | 239 | 0.6987 | 0.595 | 0.201 |
| league:2026 | 360 | 0.625 | 0.7034 | 0.2429 |
| league:Split 2 2026 | 169 | 0.6982 | 0.6018 | 0.2069 |
| league:Split 3 2026 | 107 | 0.5888 | 0.6533 | 0.2302 |
| league:Summer 2026 | 816 | 0.6814 | 0.5905 | 0.2008 |

### Error tags

| Tag | Count |
|---|---:|
| coin_flip | 241 |
| cold_start | 239 |
| high_confidence_miss | 171 |
| rest_mismatch | 351 |

### Worst losses

| Date | League | Match | Score | P(home) | Result | Tags |
|---|---|---|---|---:|---|---|
| 2026-07-27 | 2026 | T1 vs Nongshim Red Force | 0-1 | 0.9695 | 0 | high_confidence_miss, rest_mismatch |
| 2026-09-20 | 2026 | EDward Gaming Youth Team vs T1 Academy | 1-0 | 0.0311 | 1 | high_confidence_miss, cold_start, rest_mismatch |
| 2026-09-24 | 2026 | ⁠Movistar KOI Fénix vs Bilibili Gaming Junior | 0-1 | 0.9652 | 0 | high_confidence_miss |
| 2026-10-23 | 2026 | Bilibili Gaming vs Movistar KOI | 0-1 | 0.9549 | 0 | high_confidence_miss |
| 2026-08-16 | Summer 2026 | G2 Esports vs Fnatic | 0-2 | 0.954 | 0 | high_confidence_miss |
| 2026-07-23 | Summer 2026 | Galions vs Vitality.Bee | 0-1 | 0.9533 | 0 | high_confidence_miss |
| 2026-07-22 | Summer 2026 | Solary vs Joblife | 0-1 | 0.953 | 0 | high_confidence_miss |
| 2026-09-27 | Summer 2026 | BIG vs Valerion | 0-1 | 0.95 | 0 | high_confidence_miss |
| 2026-07-01 | Summer 2026 | Eintracht Spandau vs ROSSMANN Centaurs | 0-1 | 0.947 | 0 | high_confidence_miss |
| 2026-07-02 | Summer 2026 | VfB eSports vs G2 NORD | 1-0 | 0.0531 | 1 | high_confidence_miss |
| 2026-07-30 | Summer 2026 | Solary vs Vitality.Bee | 0-1 | 0.9466 | 0 | high_confidence_miss |
| 2026-07-16 | 2026 | G2 Esports vs AG.AL | 0-1 | 0.9462 | 0 | high_confidence_miss, cold_start |

