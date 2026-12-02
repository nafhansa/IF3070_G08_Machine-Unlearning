"""Bangun src/tubes2_regresi.ipynb. Jalankan: python tools/build_regresi.py"""
from nbbuild import GROUP, HEADER, INIT_CODE, ROOT, TOC, code, md, section, write_notebook

C = [md(HEADER), md(GROUP), md(TOC)]

# =========================================================== 1
C += [section(1, "Introduction"), md("Bagian ini menjelaskan persoalan dengan bahasa kelompok sendiri.")]
C += [md("""
## Overview

GOATBANGET™ ingin sarana **edukasi analisis sepak bola berbasis data**. Salah satu bagiannya adalah memperkirakan **rating keseluruhan (overall) pemain** dari atribut profil, teknis, fisik, dan kiper. Rating dipakai klub dan pencari bakat sebagai ringkasan pertama kualitas pemain.
"""), md("""
## Aim

Membangun **Linear Regression from scratch** (gradient descent, regularisasi L1/L2, bias tidak diregularisasi) yang memprediksi `target` (rating 47-91), lalu membandingkannya dengan `LinearRegression`, `Ridge`, dan `Lasso` dari scikit-learn dan mengirim prediksi ke Kaggle.
"""), md("""
## Metric

Kaggle menilai dengan **RMSE** (*Root Mean Squared Error*): akar rata-rata kuadrat selisih prediksi dan rating asli. Makin kecil makin baik, dan kesalahan besar dihukum lebih berat. Baseline tebakan rata-rata = **6,9676**.

`RMSE_norm = clip(1 - RMSE / 6,9676, 0, 1)`, dengan bobot **30%** dari skor akhir. Sesuai spek juga dilaporkan **MAE** (rata-rata selisih absolut) dan **R²** (proporsi variasi rating yang dijelaskan model).
"""), md("""
## Dataset

* `train.csv`: 12.883 pemain, 48 fitur + `target`; `test.csv`: 5.522 pemain.
* 45 fitur numerik (profil, 29 atribut teknis/fisik, 5 atribut kiper) dan 3 kategorikal (`posisi_utama`, `kaki_dominan`, `tipe_badan`).
* Missing di 11 kolom, termasuk `posisi_utama` (4,4%) dan `tipe_badan` (11%). `level_liga` diberi noise desimal.
"""), md("""
## Approach

1. Data Understanding menunjukkan rating ≈ **kombinasi linear atribut dengan bobot yang berbeda per posisi** (kiper dinilai dari atribut kiper, penyerang dari penyelesaian, dst.).
2. Preparation (`PlayerPreprocessor`): perbaiki noise, log-transform uang, **imputasi berbasis regresi**, tebak posisi yang hilang (KNN dari slide dibandingkan dengan softmax regression), one-hot, **interaksi atribut × posisi**, standarisasi.
3. Linear Regression from scratch dengan gradient descent (Adam). Normal equation dipakai sebagai pembanding, plus varian L1 dan L2.
4. Bandingkan dengan sklearn, evaluasi dengan 5-fold CV, lalu kirim ke Kaggle.
""")]

# =========================================================== 2
C += [section(2, "Initialization"), md("Bagian ini menyiapkan environment, pengaturan, dan file data.")]
C += [md("## Environment Setup"), code("# %pip install -q -r ../requirements.txt"),
      md("## Import Libraries"), code(INIT_CODE),
      md("## Settings"),
      code("""
class Settings:
    SEED       = 42
    DATA_DIR   = ROOT / 'data' / 'regresi'
    OUTPUT_DIR = ROOT / 'output'
    N_FOLDS    = 5
    TARGET     = 'target'
    # Konfigurasi final Linear Regression (gradient descent + Adam), dipilih lewat eksperimen di bawah
    GD_PARAMS  = dict(solver='gd', optimizer='adam', lr=0.02, lr_decay=1e-3, epochs=5000, tol=0)

CFG = Settings()
for sub in ['', 'models', 'submissions', 'figures']:
    (CFG.OUTPUT_DIR / sub).mkdir(parents=True, exist_ok=True)
"""),
      md("## Seed Everything"),
      code("""
def seed_everything(seed: int):
    random.seed(seed)
    os.environ['PYTHONHASHSEED'] = str(seed)
    np.random.seed(seed)

seed_everything(CFG.SEED)
"""),
      md("## Load Dataset\n\nKolom `id` dibaca sebagai teks."),
      code("""
train_df = pd.read_csv(CFG.DATA_DIR / 'train.csv', dtype={'id': str})
test_df  = pd.read_csv(CFG.DATA_DIR / 'test.csv', dtype={'id': str})
print(f'Train: {train_df.shape}  Test: {test_df.shape}')
FEATURES = [c for c in test_df.columns if c != 'id']
CATEGORICAL = ['posisi_utama', 'kaki_dominan', 'tipe_badan']
NUMERIC = [c for c in FEATURES if c not in CATEGORICAL]
y_all = train_df[CFG.TARGET].to_numpy(float)
""")]

# =========================================================== 3
C += [section(3, "Data Understanding"), md("Membangun pengetahuan yang menjadi dasar keputusan preparation (Materi08 hal. 36-57).")]
C += [md("## Describe Data"),
      code("""
desc = pd.DataFrame({'dtype': train_df[FEATURES].dtypes.astype(str), 'n_unik': train_df[FEATURES].nunique(),
                     'missing_train': train_df[FEATURES].isna().sum(), 'missing_test': test_df[FEATURES].isna().sum()})
desc = desc.join(train_df[NUMERIC].describe().T[['min', '50%', 'max']])
desc
"""),
      md("**Insight:** atribut teknis berupa skor 1-99 (rasio/interval). `kaki_lemah`, `gerakan_skill`, dan `reputasi_internasional` adalah **ordinal** 1-5. `posisi_utama` dan `tipe_badan` **nominal**, `kaki_dominan` **biner**. Kolom uang (`nilai_pasar`, `gaji`, `klausul_pelepasan`) punya rentang sangat lebar (0 sampai ratusan juta euro)."),
      md("## Explore Data"),
      code("""
fig, axes = plt.subplots(1, 3, figsize=(18, 4))
axes[0].hist(y_all, bins=45); axes[0].set_title('Distribusi target (rating)')
corr = train_df[NUMERIC + [CFG.TARGET]].corr()[CFG.TARGET].drop(CFG.TARGET)
corr.reindex(corr.abs().sort_values(ascending=False).index)[:12][::-1].plot.barh(ax=axes[1]); axes[1].set_title('Top-12 korelasi dengan rating')
axes[2].scatter(np.log1p(train_df.nilai_pasar), y_all, s=2, alpha=0.3); axes[2].set_xlabel('log(1 + nilai_pasar)'); axes[2].set_ylabel('rating')
plt.tight_layout(); plt.show()
"""),
      code("""
# Hubungan atribut dengan rating BERBEDA per posisi -> dasar fitur interaksi
fig, axes = plt.subplots(1, 3, figsize=(18, 4))
for ax, attr in zip(axes, ['kiper_refleks', 'penyelesaian', 'tekel_berdiri']):
    for pos, col in [('Kiper', 'tab:red'), ('Penyerang Tengah', 'tab:blue'), ('Bek Tengah', 'tab:green')]:
        d = train_df[train_df.posisi_utama == pos]
        ax.scatter(d[attr], d.target, s=3, alpha=0.4, c=col, label=pos)
    ax.set_xlabel(attr); ax.set_ylabel('rating'); ax.legend(markerscale=4)
plt.tight_layout(); plt.show()
"""),
      md("""
**Insight:**
* Rating mendekati normal (47-91, rata-rata 65,7).
* Atribut **umum** paling berkorelasi: `reaksi` (0,88), `ketenangan`, `potensi`, `gaji`, `nilai_pasar`.
* `log(nilai_pasar)` hampir **linear** terhadap rating, sedangkan nilai mentahnya eksponensial. Jadi log-transform membuat hubungannya cocok untuk model linear.
* **Temuan kunci:** `kiper_refleks` sangat menentukan rating **kiper**, tetapi hampir tidak berpengaruh untuk pemain lain. `penyelesaian` menentukan **penyerang**, `tekel_berdiri` menentukan **bek**. Model linear biasa hanya punya satu bobot per atribut untuk semua posisi, sehingga perlu fitur **interaksi atribut × posisi** agar setiap posisi punya bobot sendiri.
"""),
      md("## Verify Data Quality"),
      code("""
miss = train_df[FEATURES].isna().mean().loc[lambda s: s > 0].sort_values(ascending=False)
print((miss * 100).round(2).to_string())
print('\\nDuplikat:', train_df.duplicated(subset=FEATURES).sum())
ll = train_df.level_liga.dropna()
print('level_liga bukan bilangan bulat:', f'{(ll != ll.round()).mean():.1%}', '| contoh:', ll[ll != ll.round()].head(4).round(4).tolist())
print('Selisih level_liga dari bilangan bulat terdekat (maks):', (ll - ll.round()).abs().max().round(4))
"""),
      md("""
**Insight (laporan telaah data):**
* **`level_liga` berisi noise**: 61% nilainya pecahan (1,0145; 3,0096; ...), padahal tingkat liga adalah bilangan bulat 1-4 dan selisihnya dari bilangan bulat terdekat selalu < 0,1. Ini *attribute noise* (Materi08 hal. 49), jadi dibulatkan.
* Missing tersebar di 11 kolom. Kolom atribut berkorelasi tinggi dengan kolom lain (mis. `kiper_refleks` dengan `kiper_menyelam`), jadi bisa **ditebak** dengan regresi, bukan sekadar median.
* Tidak ada duplikat.
""")]

# =========================================================== 4
C += [section(4, "Training and Validation Split"),
      md("Split sebelum preparation. Hanya `train.csv` yang di-split."),
      code("""
idx_tr, idx_va = M.train_test_split(len(train_df), test_size=0.2, seed=CFG.SEED)
train_set, val_set = train_df.iloc[idx_tr].reset_index(drop=True), train_df.iloc[idx_va].reset_index(drop=True)
y_tr, y_va = train_set.target.to_numpy(float), val_set.target.to_numpy(float)
FOLDS = M.kfold_indices(len(train_df), n_splits=CFG.N_FOLDS, seed=CFG.SEED)
print(train_set.shape, val_set.shape, '| rata-rata target', y_tr.mean().round(2), y_va.mean().round(2))
"""),
      md("**Insight:** holdout 80/20 untuk laporan per model (plot, perbandingan sklearn), dan 5-fold CV untuk keputusan preprocessing serta estimasi skor final.")]

# =========================================================== 5
C += [section(5, "Data Preparation"),
      md("Implementasi di `src/preprocessing.py` (`PlayerPreprocessor`). Semua statistik dan model imputasi di-*fit* dari split train saja.")]
C += [md("## Select Data"),
      code("print('Kolom yang dibuang: id (identitas). Fitur yang dipakai:', len(FEATURES))"),
      md("**Insight:** semua 48 fitur dipakai. Fitur lemah tidak dibuang karena regresi linear dengan interaksi bisa memberi bobot ≈ 0. Kolom profil (`usia`, `potensi`, uang) tidak diinteraksikan dengan posisi, karena pengaruhnya tidak bergantung posisi."),
      md("## Clean Data"), md("### Missing Values"),
      code("""
pre = PlayerPreprocessor().fit(train_set)
df_tr = pre._clean(train_set)
base = pre.base_scaler_.transform(df_tr[pre.complete_numeric_].to_numpy(float))
rows = []
for c, m in pre.imputers_.items():
    known = df_tr[c].notna().to_numpy()
    r2_in = M.r2(df_tr.loc[known, c], m.predict(base[known]))
    rows.append({'kolom': c, '% missing': round(100 * (~known).mean(), 2), 'R2 model imputasi (train)': round(r2_in, 3)})
display(pd.DataFrame(rows))
"""),
      md("""
**Insight:** dipakai **imputasi dengan prediksi** (Materi08 hal. 73, cara no. 6). Untuk setiap kolom yang punya missing, dilatih `LinearRegression` from scratch (normal equation) dari kolom-kolom yang selalu lengkap. Contoh: `kiper_refleks` ditebak dari atribut kiper lain dengan R² ≈ 0,96, jauh lebih akurat daripada median (median memberi nilai pemain *rata-rata*, padahal kiper punya refleks 60-90).

Eksperimen CV: median → RMSE 0,52; imputasi regresi → **0,42**. `posisi_utama` yang hilang ditebak dengan softmax regression (lihat Attribute Construction). `tipe_badan` yang hilang menjadi kategori \"Tidak diketahui\".
"""),
      md("### Duplicates"), code("print('Duplikat di train_set:', train_set.duplicated(subset=FEATURES).sum())"),
      md("**Insight:** tidak ada duplikat. Baris test tidak pernah dihapus."),
      md("### Outliers"),
      code("""
money = ['nilai_pasar', 'gaji', 'klausul_pelepasan']
q1, q3 = train_set[money].quantile(.25), train_set[money].quantile(.75)
print('Pencilan 1.5 IQR (mentah):', (((train_set[money] < q1 - 1.5*(q3-q1)) | (train_set[money] > q3 + 1.5*(q3-q1))).mean().round(3)).to_dict())
lm = np.log1p(train_set[money]); q1, q3 = lm.quantile(.25), lm.quantile(.75)
print('Pencilan 1.5 IQR (setelah log1p):', (((lm < q1 - 1.5*(q3-q1)) | (lm > q3 + 1.5*(q3-q1))).mean().round(3)).to_dict())
"""),
      md("**Insight:** pemain bintang memang bernilai ratusan juta euro, jadi itu **bukan data salah** dan tidak dihapus. Transformasi `log(1+x)` memadatkan skala sehingga pencilan hampir hilang dan hubungannya dengan rating menjadi linear."),
      md("### Data Errors"),
      code("""
print('level_liga sebelum:', train_set.level_liga.dropna().head(5).round(4).tolist())
print('level_liga sesudah:', pre._clean(train_set).level_liga.dropna().head(5).tolist())
print('Nilai di luar rentang wajar (atribut 1-99):', int(((train_set[pre.attributes_] < 1) | (train_set[pre.attributes_] > 99)).sum().sum()))
"""),
      md("**Insight:** noise `level_liga` diperbaiki dengan pembulatan ke bilangan bulat terdekat (Materi08 hal. 83: *pembulatan sebuah nilai riil ke nilai terdekat*). Atribut lain berada dalam rentang yang valid."),
      md("## Construct Data"), md("### Attribute Construction"),
      code("""
known = val_set.posisi_utama.notna()
for name, pp in [('KNN k=25 (slide Materi09)', PlayerPreprocessor(position_model='knn').fit(train_set)), ('softmax (di luar slide)', pre)]:
    dfv = pp._impute_numeric(pp._clean(val_set[known]))
    pos_pred = pp.pos_model_.predict(pp.pos_scaler_.transform(dfv[pp.attributes_].to_numpy(float)))
    print(f'Akurasi penebak posisi {name:28s}: {(pos_pred == val_set.posisi_utama[known].to_numpy()).mean():.3f}')
X_demo = pre.transform(val_set)
print('Jumlah fitur setelah konstruksi:', X_demo.shape[1], '| contoh:', pre.feature_names_[-3:])
"""),
      md("""
**Insight:**
1. **Penebak posisi**: `posisi_utama` yang hilang ditebak dari 34 atribut teknis. Sesuai prinsip slide-first, **KNN** dari slide (Materi09) dicoba lebih dulu. Logistic regression versi multikelas (`SoftmaxClassifier`, perluasan logistic regression Materi11; referensi Bishop 2006) lebih akurat dan memberi RMSE CV lebih baik (0,4248 vs 0,4376, lihat ablation di Improvements), sehingga dipakai **dengan bukti**. Kesalahan tebakan umumnya posisi \"saudara\" (Bek Kiri vs Bek Kanan) yang formulanya mirip. Kolom posisi diisi **peluang** (soft) tiap posisi, bukan satu tebakan keras. Bila penebak ragu (mis. 0,6 Bek Kiri dan 0,4 Bek Kanan), prediksi menjadi campuran formula kedua posisi. CV: soft 0,425 vs keras 0,433.
2. **Interaksi atribut × posisi**: untuk tiap posisi p dan atribut a dibuat fitur `a * [posisi = p]`. Model tetap **linear**, tetapi kini setiap posisi punya bobot atributnya sendiri. Efeknya paling besar dari semua langkah: RMSE CV 1,28 → 0,42.
"""),
      md("### Feature Scaling"),
      code("print('Mean & std 5 fitur pertama setelah standarisasi (val):', X_demo[:, :5].mean(0).round(2), X_demo[:, :5].std(0).round(2))"),
      md("**Insight:** semua fitur **distandarisasi** (z-score) sebelum training, sesuai spek poin 5c. Tanpa standarisasi, fitur berskala besar membuat permukaan error sangat lonjong sehingga gradient descent butuh learning rate sangat kecil dan konvergen sangat lambat."),
      md("### Encoding"),
      code("print([n for n in pre.feature_names_ if n.startswith(('posisi=', 'badan=', 'kaki_'))])"),
      md("**Insight:** **one-hot encoding** untuk `posisi_utama` (12 posisi) dan `tipe_badan` (10 tipe + \"Tidak diketahui\"). `kaki_dominan` cukup satu kolom biner (`kaki_kiri`). Atribut ordinal 1-5 dibiarkan numerik karena urutannya bermakna."),
      md("### Dimensionality Reduction"),
      code("""
Xa, Xb = pre.transform(train_set), pre.transform(val_set)
mu = Xa.mean(0); U, S, Vt = np.linalg.svd(Xa - mu, full_matrices=False)
for k in [50, 150, 300]:
    m = LinearRegression(solver='normal').fit((Xa - mu) @ Vt[:k].T, y_tr)
    print(f'PCA {k:3d} komponen (varians {((S[:k]**2).sum()/(S**2).sum()):.1%}) -> RMSE val {M.rmse(y_va, m.predict((Xb - mu) @ Vt[:k].T)):.4f}')
print(f'Tanpa PCA ({Xa.shape[1]} fitur) -> RMSE val {M.rmse(y_va, LinearRegression(solver="normal").fit(Xa, y_tr).predict(Xb)):.4f}')
"""),
      md("**Insight:** PCA tidak dipakai. Komponen dengan varians kecil ternyata tetap membawa informasi penting (efek atribut khusus per posisi), sehingga membuangnya menaikkan RMSE. Dengan 12 ribu baris dan ±480 fitur, regresi linear masih stabil tanpa reduksi dimensi."),
      md("## Class Balance\n\nUntuk regresi tidak ada kelas. Sebagai gantinya dicek sebaran target per posisi."),
      code("train_set.groupby(train_set.posisi_utama.fillna('(hilang)'))['target'].agg(['count', 'mean', 'std']).round(2)"),
      md("**Insight:** jumlah data per posisi cukup (minimal ±200), dan rata-rata rating per posisi mirip (64-67). Tidak ada kelompok yang terlalu kecil, jadi tidak perlu resampling."),
      md("## Format Data"),
      code("print(type(Xa), Xa.shape, Xa.dtype)"),
      md("**Insight:** output pipeline berupa matriks NumPy `float64` (baris = pemain, kolom = fitur terstandarisasi), siap dibaca model.")]

# =========================================================== 6
C += [section(6, "Preparation Pipeline"),
      code("""
def make_data(df_fit, *dfs, **kw):
    pre = PlayerPreprocessor(**kw).fit(df_fit)
    return (pre,) + tuple(pre.transform(d) for d in (df_fit,) + dfs)

def cv_rmse(make_model, folds=FOLDS, df=train_df, return_oof=False, **kw):
    \"\"\"RMSE 5-fold CV; preprocessing di-fit ulang di setiap fold (anti leakage).\"\"\"
    y = df.target.to_numpy(float); oof = np.zeros(len(df))
    for a, b in folds:
        _, Xa, Xb = make_data(df.iloc[a], df.iloc[b], **kw)
        oof[b] = make_model().fit(Xa, y[a]).predict(Xb)
    return (M.rmse(y, oof), oof) if return_oof else M.rmse(y, oof)

pre, X_tr, X_va = make_data(train_set, val_set)
print('X_tr', X_tr.shape, 'X_va', X_va.shape)
"""),
      md("**Insight:** model imputasi, penebak posisi, dan scaler semuanya di-*fit* hanya pada data latih fold tersebut, lalu dipakai untuk transform. Data validasi/test tidak pernah ikut menentukan statistik apa pun.")]

# =========================================================== 7
C += [section(7, "Modeling and Validation"),
      md("Model utama: `LinearRegression` from scratch (`src/models/linear_regression.py`), dengan J(θ) = 1/(2n)·Σ(y − θᵀx)² + regularisasi. Bias tidak diregularisasi."),
      code("results, preds = {}, {}")]
C += [md("""
## Linear Regression: batch gradient descent (materi kelas)

Contoh pertama memakai **batch GD biasa** (update sekali per epoch, seperti video Perceptron-2) pada fitur **tanpa interaksi** (54 fitur), supaya terlihat GD biasa bekerja dan hasilnya sama dengan normal equation.
"""),
      code("""
_, Xs_tr, Xs_va = make_data(train_set, val_set, interactions=False)
Xb1 = np.c_[np.ones(len(Xs_tr)), Xs_tr]
lam_max = np.linalg.eigvalsh(Xb1.T @ Xb1 / len(Xs_tr)).max()
print(f'Eigenvalue terbesar X^T X / n = {lam_max:.1f} -> GD konvergen hanya jika lr < 2/lambda_max = {2/lam_max:.3f}')
diverge = LinearRegression(solver='gd', optimizer='gd', lr=0.1, epochs=50, tol=0).fit(Xs_tr, y_tr)
print('lr=0.1 (terlalu besar) -> loss setelah 50 epoch:', f'{diverge.loss_history_[-1]:.3e}', '(divergen)')
gd_plain = LinearRegression(solver='gd', optimizer='gd', lr=0.03, epochs=3000, tol=1e-12).fit(Xs_tr, y_tr)
ne_small = LinearRegression(solver='normal').fit(Xs_tr, y_tr)
print(f'Batch GD   : {gd_plain.n_epochs_} epoch, RMSE val {M.rmse(y_va, gd_plain.predict(Xs_va)):.4f}')
print(f'Normal eq. : RMSE val {M.rmse(y_va, ne_small.predict(Xs_va)):.4f} | selisih prediksi maks {np.abs(gd_plain.predict(Xs_va) - ne_small.predict(Xs_va)).max():.2e}')
plt.figure(figsize=(6, 3.5)); plt.plot(gd_plain.loss_history_); plt.yscale('log'); plt.xlabel('epoch'); plt.ylabel('J(theta)'); plt.title('Batch GD - fitur tanpa interaksi'); plt.show()
"""),
      md("**Insight:** learning rate harus lebih kecil dari 2/λ_max (λ_max = eigenvalue terbesar matriks XᵀX/n). Bila lebih besar, setiap langkah \"melompati\" lembah error dan loss meledak. Dengan lr = 0.03, batch GD konvergen ke solusi yang sama dengan normal equation."),
      md("## Linear Regression: model utama (interaksi + GD Adam)\n\nDengan ±480 fitur interaksi yang saling berkorelasi, GD biasa sangat lambat (permukaan error *ill-conditioned*: rasio eigenvalue terbesar/terkecil sangat besar). Karena itu dipakai **Adam** (bonus, di luar materi kelas) yang memberi learning rate adaptif per parameter, ditambah **learning rate decay** `lr/(1 + 0.001·t)` supaya langkahnya mengecil dan benar-benar \"diam\" di minimum."),
      code("""
t = time.time()
linreg = LinearRegression(**CFG.GD_PARAMS).fit(X_tr, y_tr)
preds['LinReg GD-Adam (scratch)'] = linreg.predict(X_va)
print(f'{time.time()-t:.0f}s', M.regression_report(y_va, preds['LinReg GD-Adam (scratch)']))

gd_slow = LinearRegression(solver='gd', optimizer='gd', lr=0.005, epochs=1500, tol=0).fit(X_tr, y_tr)
mom = LinearRegression(solver='gd', optimizer='momentum', lr=0.005, epochs=1500, tol=0).fit(X_tr, y_tr)
ne = LinearRegression(solver='normal').fit(X_tr, y_tr)
plt.figure(figsize=(7, 4))
for name, m in [('GD biasa (lr .005)', gd_slow), ('Momentum (lr .005)', mom), ('Adam (lr .02)', linreg)]:
    plt.plot(m.loss_history_[:1500], label=f'{name}: RMSE val {M.rmse(y_va, m.predict(X_va)):.3f}')
plt.axhline(ne.loss(X_tr, y_tr), c='k', ls='--', label='minimum (normal equation)')
plt.yscale('log'); plt.xlabel('epoch'); plt.ylabel('J(theta) training'); plt.legend(); plt.title('Konvergensi optimizer (1500 epoch pertama)'); plt.show()
"""),
      md("## Normal Equation (pembanding)"),
      code("""
preds['LinReg Normal Eq (scratch)'] = ne.predict(X_va)
print(M.regression_report(y_va, preds['LinReg Normal Eq (scratch)']))
print('Selisih prediksi GD-Adam vs normal eq (maks):', np.abs(preds['LinReg GD-Adam (scratch)'] - preds['LinReg Normal Eq (scratch)']).max().round(4))
"""),
      md("**Insight:** GD-Adam mencapai minimum yang sama dengan normal equation (prediksi hampir identik), sedangkan GD biasa masih jauh dari minimum setelah 1500 epoch. Koefisien GD dan normal equation **bisa berbeda** walaupun prediksinya sama: fitur interaksi saling kolinear (jumlah `atribut*posisi` untuk semua posisi = atribut itu sendiri), sehingga ada banyak kombinasi koefisien yang menghasilkan prediksi identik."),
      md("## Regularisasi L2 (Ridge) dan L1 (Lasso)"),
      code("""
ridge = LinearRegression(solver='gd', optimizer='adam', lr=0.02, epochs=3000, penalty='l2', alpha=1e-3, tol=0).fit(X_tr, y_tr)
lasso = LinearRegression(solver='gd', optimizer='adam', lr=0.02, epochs=3000, penalty='l1', alpha=1e-3, tol=0).fit(X_tr, y_tr)
preds['LinReg L2 (scratch)'] = ridge.predict(X_va)
preds['LinReg L1 (scratch)'] = lasso.predict(X_va)
for name, m in [('L2', ridge), ('L1', lasso), ('tanpa', linreg)]:
    print(f'{name:5s}: RMSE val {M.rmse(y_va, m.predict(X_va)):.4f} | ||w||_2 = {np.linalg.norm(m.coef_):7.2f} | #|w|<1e-2 = {(np.abs(m.coef_) < 1e-2).sum()}')
"""),
      md("**Insight:** L2 menyusutkan semua bobot (norma ‖w‖ turun), dan L1 mendorong banyak bobot ke ≈ 0, yaitu seleksi fitur otomatis (mis. interaksi atribut kiper untuk pemain non-kiper). Karena data cukup banyak (10 ribu baris vs 477 fitur) dan hubungannya memang linear, model belum overfit, sehingga regularisasi justru sedikit menaikkan RMSE. Model tanpa regularisasi dipakai untuk submisi."),
      md("## KNN Regressor (from scratch, pembanding non-linear)"),
      code("""
knn_r = KNNRegressor(k=10, metric='euclidean', weights='distance').fit(Xs_tr, y_tr)
preds['KNN Regressor (scratch)'] = knn_r.predict(Xs_va)
print(M.regression_report(y_va, preds['KNN Regressor (scratch)']))
"""),
      md("## Model Evaluation"),
      code("""
eval_df = pd.DataFrame({k: M.regression_report(y_va, p) for k, p in preds.items()}).T
eval_df['RMSE_norm'] = eval_df.rmse.apply(M.rmse_norm)
display(eval_df.round(4).sort_values('rmse'))
"""),
      md("**Insight:** Linear Regression dengan interaksi posisi menjelaskan > 99,5% variasi rating (R² ≈ 0,996), dengan rata-rata meleset ±0,34 poin rating. KNN jauh lebih buruk karena harus \"menebak\" dari pemain mirip di ruang 54 dimensi, sedangkan rating sebenarnya adalah fungsi linear (per posisi) yang ditangkap sempurna oleh regresi linear."),
      md("## Improvements\n\nAblation: kontribusi setiap keputusan preprocessing (5-fold CV, dihitung dengan normal equation karena menghasilkan solusi yang sama dengan GD dan jauh lebih cepat)."),
      code("""
ablation = {
    'lengkap (final)': {},
    'tanpa interaksi posisi': {'interactions': False},
    'imputasi median (bukan regresi)': {'impute_numeric': 'median'},
    'posisi keras (satu tebakan)': {'soft_position': False},
    'penebak posisi KNN (slide) bukan softmax': {'position_model': 'knn'},
    'interaksi semua kolom numerik': {'interaction_cols': 'numeric'},
}
abl = {name: cv_rmse(lambda: LinearRegression(solver='normal'), **kw) for name, kw in ablation.items()}
display(pd.Series(abl, name='CV RMSE').round(4).to_frame())
""")]

# =========================================================== 8
C += [section(8, "Comparison with scikit-learn"),
      md("Pembanding: `LinearRegression`, `Ridge`, `Lasso` sklearn pada matriks fitur yang sama. Pemetaan parameter: `Ridge(alpha = n·α)` dan `Lasso(alpha = α)` (lihat docstring `linear_regression.py`)."),
      code("""
from sklearn.linear_model import LinearRegression as SkLinReg, Ridge, Lasso
n = len(y_tr)
sk = {'sklearn LinearRegression': SkLinReg().fit(X_tr, y_tr),
      'sklearn Ridge': Ridge(alpha=n * 1e-3).fit(X_tr, y_tr),
      'sklearn Lasso': Lasso(alpha=1e-3, max_iter=20000).fit(X_tr, y_tr)}
pairs = [('LinReg GD-Adam (scratch)', 'sklearn LinearRegression'), ('LinReg L2 (scratch)', 'sklearn Ridge'), ('LinReg L1 (scratch)', 'sklearn Lasso')]
rows = []
for ours, theirs in pairs:
    p_sk = sk[theirs].predict(X_va)
    r_o, r_s = M.regression_report(y_va, preds[ours]), M.regression_report(y_va, p_sk)
    rows.append({'pasangan': f'{ours} vs {theirs}', 'MAE scratch': r_o['mae'], 'MAE sklearn': r_s['mae'],
                 'RMSE scratch': r_o['rmse'], 'RMSE sklearn': r_s['rmse'], 'R2 scratch': r_o['r2'], 'R2 sklearn': r_s['r2'],
                 'selisih prediksi maks': np.abs(preds[ours] - p_sk).max()})
display(pd.DataFrame(rows).set_index('pasangan').round(4))
"""),
      code("""
V.plot_pred_vs_actual(y_va, {'Scratch GD-Adam': preds['LinReg GD-Adam (scratch)'], 'sklearn LinearRegression': sk['sklearn LinearRegression'].predict(X_va),
                             'Scratch L1': preds['LinReg L1 (scratch)']}, path=CFG.OUTPUT_DIR / 'figures' / 'regresi_pred_vs_actual.png')
plt.show()
V.plot_residuals(y_va, {'Scratch GD-Adam': preds['LinReg GD-Adam (scratch)'], 'sklearn LinearRegression': sk['sklearn LinearRegression'].predict(X_va),
                        'Scratch L1': preds['LinReg L1 (scratch)']}, path=CFG.OUTPUT_DIR / 'figures' / 'regresi_residual.png')
plt.show()
"""),
      md("**Insight:** untuk LinearRegression dan Ridge, MAE/RMSE/R² from scratch praktis identik dengan sklearn (selisih prediksi < 0,1 poin). Lasso kita sedikit lebih buruk: sklearn memakai *coordinate descent* yang bisa membuat bobot **tepat** 0, sedangkan subgradien `sign(w)` di GD membuat bobot kecil terus \"bergetar\" di sekitar 0. Kandidat perbaikan: *proximal gradient / soft-thresholding* (ISTA). Plot *predicted vs actual* menempel di garis diagonal, dan residual tersebar acak di sekitar 0 tanpa pola melengkung. Artinya tidak ada hubungan non-linear besar yang terlewat. Residual sedikit melebar di rating ekstrem (sangat rendah/tinggi) karena datanya lebih sedikit.")]

# =========================================================== 9
C += [section(9, "Saving and Loading Models"),
      code("""
import pickle
model_dir = CFG.OUTPUT_DIR / 'models'
for name, m in [('linreg_gd_adam', linreg), ('linreg_l2', ridge), ('linreg_l1', lasso), ('knn_regressor', knn_r)]:
    m.save(model_dir / f'regresi_{name}.pkl')
loaded = LinearRegression.load(model_dir / 'regresi_linreg_gd_adam.pkl')
assert np.allclose(loaded.predict(X_va), linreg.predict(X_va))
print('Tersimpan & identik setelah load:', sorted(p.name for p in model_dir.glob('regresi_*')))
""")]

# =========================================================== 10
C += [section(10, "Kaggle Submission"),
      md("Pipeline dan model final di-*fit* pada seluruh `train.csv`; `test.csv` hanya di-*transform*. Prediksi dipotong ke rentang rating yang mungkin [47, 91] (kamus data)."),
      code("""
t = time.time()
cv_final, oof_final = cv_rmse(lambda: LinearRegression(**CFG.GD_PARAMS), return_oof=True)
print(f'CV RMSE model final (GD-Adam, 5-fold): {cv_final:.4f} -> RMSE_norm {M.rmse_norm(cv_final):.4f}  ({time.time()-t:.0f}s)')

pre_final = PlayerPreprocessor().fit(train_df)
final_model = LinearRegression(**CFG.GD_PARAMS).fit(pre_final.transform(train_df), y_all)
test_pred = np.clip(final_model.predict(pre_final.transform(test_df)), 47, 91)

submission = pd.DataFrame({'id': test_df['id'], 'target': test_pred})
sample = pd.read_csv(CFG.DATA_DIR / 'sample_submission.csv', dtype={'id': str})
assert list(submission.columns) == list(sample.columns) and set(submission.id) == set(sample.id) and submission.id.is_unique
sub_path = CFG.OUTPUT_DIR / 'submissions' / 'submission_regresi.csv'
submission.to_csv(sub_path, index=False)
final_model.save(CFG.OUTPUT_DIR / 'models' / 'final_regresi_linreg.pkl')
with open(CFG.OUTPUT_DIR / 'models' / 'final_regresi_preprocessor.pkl', 'wb') as f:
    pickle.dump(pre_final, f)
print('Tersimpan:', sub_path, '| MD5:', hashlib.md5(sub_path.read_bytes()).hexdigest())
submission.head()
"""),
      md("**Insight:** batch GD tidak memakai pengacakan apa pun (semua data dipakai setiap epoch, mulai dari θ yang sama), jadi hasilnya deterministik. Bila dijalankan ulang, MD5 harus sama.")]

# =========================================================== 11
C += [section(11, "Error Analysis"),
      code("""
err = train_df.assign(prediksi=oof_final, residual=y_all - oof_final, abs_err=np.abs(y_all - oof_final))
by_pos = err.groupby(err.posisi_utama.fillna('(hilang)'))['abs_err'].agg(['count', 'mean']).rename(columns={'mean': 'MAE'})
display(by_pos.sort_values('MAE', ascending=False).round(3))
print('MAE per level_liga:', err.groupby(err.level_liga.round())['abs_err'].mean().round(3).to_dict())
display(err.nlargest(5, 'abs_err')[['posisi_utama', 'usia', 'potensi', 'reaksi', 'target', 'prediksi']].round(2))
plt.figure(figsize=(6, 3.5)); plt.hist(err.residual, bins=60); plt.title('Distribusi residual (OOF)'); plt.xlabel('rating asli - prediksi'); plt.show()
"""),
      md("""
**Insight:**
* Error terbesar ada pada pemain yang **posisinya hilang**: posisi ditebak, dan bila tebakannya salah, bobot atribut yang dipakai juga salah. Ini kandidat perbaikan nomor satu (penebak posisi yang lebih akurat).
* Kiper juga sedikit lebih sulit, karena sebagian atribut kipernya hasil imputasi.
* Residual simetris di sekitar 0 dan hampir semuanya < 1 poin. Pembulatan prediksi ke bilangan bulat justru **memperburuk** RMSE (diuji saat eksplorasi), jadi prediksi dikirim apa adanya.

## Kesimpulan

| Model | CV / val RMSE | Catatan |
|---|---|---|
| **Linear Regression GD-Adam + interaksi posisi** | **≈ 0,425** | submisi Kaggle (RMSE_norm ≈ 0,94) |
| Linear Regression tanpa interaksi | ≈ 1,29 | membuktikan pentingnya interaksi |
| KNN Regressor | ≈ 2,1 | tidak cocok untuk hubungan linear |

Kunci performa adalah **pemahaman domain** (rating dihitung berbeda per posisi), yang diterjemahkan menjadi fitur interaksi, ditambah imputasi berbasis regresi.
""")]

write_notebook(C, ROOT / "src" / "tubes2_regresi.ipynb")
