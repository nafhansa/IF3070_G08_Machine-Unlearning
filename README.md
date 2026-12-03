# IF3070_G08_MachineUnlearning

Tugas Besar 2 **IF3070 Dasar Inteligensi Artifisial** 2026/2027 · *Supervised Learning*

Repository ini berisi implementasi **from scratch** (NumPy) untuk dua sistem milik GOATBANGET™:

1. **Deteksi situs phishing** (klasifikasi, metrik ROC-AUC). Model: KNN, Decision Tree C4.5, Logistic Regression (L1/L2/Elastic Net), Naive Bayes.
2. **Prediksi rating pemain sepak bola** (regresi, metrik RMSE). Model: Linear Regression (gradient descent, L1/L2), dengan normal equation sebagai pembanding.

Setiap model dibandingkan dengan scikit-learn, bisa di-*save*/*load*, dan dipakai untuk submisi Kaggle.

## Hasil singkat (5-fold CV)

| Task        | Model submisi                                        | CV                 | Model pesaing                                             |
| ----------- | ---------------------------------------------------- | ------------------ | --------------------------------------------------------- |
| Klasifikasi | KNN (k=91, Manhattan, bobot jarak pangkat 8 + bobot fitur AUC) | **ROC-AUC 0.9910** | LogReg Elastic Net 0.9871 · C4.5 0.97 · Naive Bayes 0.965 |
| Regresi     | Linear Regression GD-Adam + interaksi atribut×posisi | **RMSE 0.421**     | tanpa interaksi 1.18 · KNN Regressor 1.64                 |

Bonus yang sudah diimplementasikan:
* gambar pohon top-N
* video kontur log-loss
* graf Naive Bayes
* optimizer Momentum/Adam/LR-decay
* cost-sensitive classification (FN = 2×FP)

## Struktur

```
src/            source code
  tubes2_klasifikasi.ipynb, tubes2_regresi.ipynb   <- notebook utama, memuat implementasi lengkap
  models/         model per modul: knn, decision_tree (C4.5), logistic_regression,
                  naive_bayes, linear_regression, optimizers, base (save/load)
  preprocessing.py, metrics.py, visualization.py
data/           dataset Kaggle (klasifikasi/, regresi/)
output/         hasil run: submissions/*.csv, models/*.pkl, figures/
docs/           laporan PDF
tests/          uji kebenaran model (vs contoh slide & sklearn)
tools/          run_all.sh (menjalankan kedua notebook)
```

## Setup & menjalankan

Kebutuhan: **Python 3.12**.

```bash
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python tests/test_models.py        # uji kebenaran model -> "Semua 16 test lulus."
bash tools/run_all.sh              # jalankan kedua notebook dari awal + cetak MD5 submisi (±7 menit)
```

Atau buka `src/tubes2_klasifikasi.ipynb` / `src/tubes2_regresi.ipynb` di Jupyter, lalu **Restart & Run All**. File submisi tersimpan di `output/submissions/`.

### Reproducibility
Seed tetap (42), KNN/C4.5 deterministik, dan Linear Regression final memakai full-batch GD. Menjalankan ulang notebook harus menghasilkan file submisi dengan MD5 berikut:

| File                                            | MD5                                |
| ----------------------------------------------- | ---------------------------------- |
| `output/submissions/submission_klasifikasi.csv` | `c914a8b2147a89cb7754e43711582156` |
| `output/submissions/submission_regresi.csv`     | `ffcc302dedf6d53549c59ddfa187c85d` |

### Riwayat submisi Kaggle

| Tanggal             | Task        | File (MD5)  | CV          | Public LB | Final? |
| ------------------- | ----------- | ----------- | ----------- | --------- | ------ |
| 3 Des 2026          | Klasifikasi | `c914a8b2…` | AUC 0.9910  | 0.99148   | Ya     |
| 3 Des 2026          | Regresi     | `ffcc302d…` | RMSE 0.4210 | 0.40711   | Ya     |

## Opsi eksperimen

Semua opsi di bawah ini mati secara default, jadi submisi dan MD5 di atas tidak berubah. Belum ada yang terbukti menaikkan CV, jadi model final tetap yang tertulis di tabel hasil.

| Opsi | Di mana | Catatan |
| ---- | ------- | ------- |
| `feature_weighting='nca'` | `KNNClassifier` | Bobot fitur dipelajari (NCA diagonal L1), start dari bobot AUC. Uji awal 5-fold: AUC 0.99093 vs 0.99083, tapi fit sekitar 9x lebih lambat |
| `loo_predict_proba()` | `KNNClassifier` | Peluang leave-one-out data latih, tanpa fit ulang per fold |
| `penalty='elasticnet'`, `l1_ratio` | `LinearRegression` | Campuran L1 dan L2 |
| `loss_type='huber'`, `huber_delta` | `LinearRegression` | Residual besar dihitung linear, hanya untuk `solver='gd'` |
| `optimizer='nesterov'` / `'rmsprop'` | `Optimizer` | Pembanding Adam |
| `validation_fraction`, `n_iter_no_change` | `LogisticRegression` | Early stopping |
| `alpha_per_feature` | `NaiveBayes` | Smoothing Laplace per kolom |
| `YeoJohnsonTransformer` | `preprocessing.py` | Alternatif `log(1+x)` untuk fitur condong |
| `rank_average`, `best_blend_weight` | `metrics.py` | Blending berbasis rank untuk AUC |
| `brier_score`, `expected_calibration_error` | `metrics.py` | Menilai kalibrasi, bukan urutan |

## Pembagian tugas

| Nama                | NIM      | Tugas                                                                                       |
| ------------------- | -------- | ------------------------------------------------------------------------------------------- |
| Keisha Daffa Aryani | 18224009 | Naive Bayes; metrik & utilitas; bonus graf NB; unit test; laporan & README                  |
| Abel Gani           | 18224016 | KNN; Data Understanding & Preparation klasifikasi; notebook klasifikasi                     |
| M. Faris Daffa      | 18224025 | Leader; DTL C4.5 from scratch + pruning; bonus visualisasi pohon; integrasi; submisi Kaggle |
| Nafhan Shafy Aulia  | 18224027 | Linear Regression; Data Understanding & Preparation regresi; notebook regresi               |
| Azfar Arafi Shofyan | 18224096 | Logistic Regression (L1/L2/Elastic Net); bonus video kontur, optimizer, cost-sensitive      |

## Referensi utama
Slide kuliah IF3070 (Materi 08–12), video IF3270 DTL (N. U. Maulidevi), video modul Logistic Regression/Bayes/Perceptron (M. L. Khodra). Referensi luar dicantumkan di komentar kode dan di laporan.
