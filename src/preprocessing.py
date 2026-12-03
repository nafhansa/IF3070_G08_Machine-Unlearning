from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.special import ndtri  
from .models import KNNClassifier, LinearRegression

# ====================================================================== #
# 1. Transformer dasar
# ====================================================================== #

class MedianImputer: # change NaN into median of each feature 

    def fit(self, X):
        self.median_ = np.nanmedian(np.asarray(X, float), axis=0)
        self.median_ = np.where(np.isnan(self.median_), 0.0, self.median_)
        return self

    def transform(self, X):
        X = np.array(X, dtype=float, copy=True)
        r, c = np.where(np.isnan(X))
        X[r, c] = self.median_[c]
        return X


class StandardScaler: # z = (x - mean) / std

    def fit(self, X):
        X = np.asarray(X, float)
        self.mean_ = X.mean(0)
        self.std_ = X.std(0)
        self.std_[self.std_ < 1e-12] = 1.0
        return self

    def transform(self, X):
        return (np.asarray(X, float) - self.mean_) / self.std_


class MinMaxScaler: # normalize min-max in form of [0, 1]: x' = (x - min) / (max - min)

    def fit(self, X):
        X = np.asarray(X, float)
        self.min_ = X.min(0)
        rng = X.max(0) - self.min_
        self.range_ = np.where(rng < 1e-12, 1.0, rng)
        return self

    def transform(self, X):
        return (np.asarray(X, float) - self.min_) / self.range_


class YeoJohnsonTransformer: # power transform untuk fitur condong; lambda tiap kolom dicari dengan MLE (Yeo & Johnson, 2000)

    def fit(self, X):
        from scipy.stats import yeojohnson
        X = np.asarray(X, float)
        self.lambdas_ = np.ones(X.shape[1])
        for j in range(X.shape[1]):
            col = X[~np.isnan(X[:, j]), j]
            if len(col) > 2 and col.std() > 1e-12:
                self.lambdas_[j] = yeojohnson(col)[1]
        return self

    def transform(self, X):
        from scipy.stats import yeojohnson
        X = np.asarray(X, float)
        out = X.copy()
        for j in range(X.shape[1]):
            ok = ~np.isnan(X[:, j])
            out[ok, j] = yeojohnson(X[ok, j], lmbda=self.lambdas_[j])
        return out


# https://scikit-learn.org/stable/modules/preprocessing.html#quantile-transformer
class QuantileScaler: # change each feature into its quantile rank (0..1), optionally mapped to normal distribution

    def __init__(self, n_quantiles: int = 1000, output: str = "uniform"):
        self.n_quantiles = n_quantiles
        self.output = output

    def fit(self, X):
        X = np.asarray(X, float)
        self.references_ = np.linspace(0, 1, min(self.n_quantiles, X.shape[0]))
        self.quantiles_ = np.nanpercentile(X, self.references_ * 100, axis=0)  # (n_q, n_feat)
        self.quantiles_ = np.maximum.accumulate(self.quantiles_, axis=0)
        return self

    def transform(self, X):
        X = np.asarray(X, float)
        out = np.empty_like(X)
        ref = self.references_
        for j in range(X.shape[1]):
            q = self.quantiles_[:, j]
            # rata-rata interpolasi maju & mundur agar nilai yang sama persis mendapat kuantil tengah
            up = np.interp(X[:, j], q, ref)
            down = -np.interp(-X[:, j], -q[::-1], -ref[::-1])
            out[:, j] = 0.5 * (up + down)
        if self.output == "normal":
            out = ndtri(np.clip(out, 1e-7, 1 - 1e-7))
        return out


class QuantileBinner: # change continuous features into discrete bins based on quantiles of training data

    def __init__(self, n_bins: int = 10):
        self.n_bins = n_bins

    def fit(self, X):
        X = np.asarray(X, float)
        self.edges_ = []
        for j in range(X.shape[1]):
            e = np.unique(np.nanpercentile(X[:, j], np.linspace(0, 100, self.n_bins + 1)[1:-1]))
            self.edges_.append(e)
        return self

    def transform(self, X):
        X = np.asarray(X, float)
        out = np.empty(X.shape, dtype=int)
        for j, e in enumerate(self.edges_):
            out[:, j] = np.searchsorted(e, X[:, j], side="right")
            out[np.isnan(X[:, j]), j] = -1
        return out


def one_hot(codes: np.ndarray, categories: list) -> np.ndarray: # for unknown category, return all zeros
    return (codes[:, None] == np.asarray(categories)[None, :]).astype(float)


# ====================================================================== #
# 2. Dataset klasifikasi: deteksi phishing
# ====================================================================== #

PHISHING_SENTINEL_COLS = ["usia_domain", "durasi_registrasi_domain", "lalu_lintas_web", "peringkat_halaman"]


class PhishingPreprocessor:

    def __init__(self, mode: str = "linear", n_bins: int = 10, discrete_max_unique: int = 12,
                 drop_features: list | None = None, knn_scaling: str = "quantile",
                 linear_continuous: str = "standard"):
        self.mode = mode
        self.knn_scaling = knn_scaling
        self.linear_continuous = linear_continuous
        self.n_bins = n_bins
        self.discrete_max_unique = discrete_max_unique
        self.drop_features = drop_features or []

    def _clean(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.drop(columns=[c for c in ["id", "target"] + self.drop_features if c in df.columns]).copy()
        for c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")  # Data Errors: pastikan semuanya numerik
        return df

    def fit(self, df: pd.DataFrame):
        X = self._clean(df)
        self.columns_ = list(X.columns)
        nun = X.nunique()
        self.continuous_ = [c for c in self.columns_ if nun[c] > self.discrete_max_unique]
        self.discrete_ = [c for c in self.columns_ if nun[c] <= self.discrete_max_unique]
        self.missing_cols_ = [c for c in self.columns_ if X[c].isna().any()]
        if self.mode == "nb":
            self.binner_ = QuantileBinner(self.n_bins).fit(X[self.continuous_].to_numpy())
        elif self.mode == "knn":
            self.imputer_ = MedianImputer().fit(X.to_numpy())
            scaler = MinMaxScaler() if self.knn_scaling == "minmax" else QuantileScaler(output="uniform")
            self.scaler_ = scaler.fit(self.imputer_.transform(X.to_numpy()))
        elif self.mode == "linear":
            self.imputer_ = MedianImputer().fit(X.to_numpy())
            Xi = pd.DataFrame(self.imputer_.transform(X.to_numpy()), columns=self.columns_)
            cont_scaler = QuantileScaler(output="normal") if self.linear_continuous == "quantile" else StandardScaler()
            self.qscaler_ = cont_scaler.fit(Xi[self.continuous_].to_numpy())
            self.binner_ = QuantileBinner(self.n_bins).fit(Xi[self.continuous_].to_numpy())
            bins = self.binner_.transform(Xi[self.continuous_].to_numpy())
            self.bin_categories_ = [sorted(np.unique(bins[:, j])) for j in range(bins.shape[1])]
            # kategori diskret yang jarang (< 20 data) digabung (slide hal. 79: label jarang -> "lain-lain")
            self.disc_categories_ = {}
            for c in self.discrete_:
                vc = Xi[c].value_counts()
                self.disc_categories_[c] = sorted(vc[vc >= 20].index.tolist())
            Z = self._linear_matrix(X, Xi)
            self.final_scaler_ = StandardScaler().fit(Z)
        return self

    def _linear_matrix(self, X: pd.DataFrame, Xi: pd.DataFrame) -> np.ndarray:
        blocks, names = [], []
        blocks.append(X[self.missing_cols_].isna().to_numpy(float))
        names += [f"{c}__hilang" for c in self.missing_cols_]
        sent = [c for c in PHISHING_SENTINEL_COLS if c in self.columns_]
        blocks.append((X[sent] == -1).to_numpy(float))
        names += [f"{c}__tidak_tersedia" for c in sent]
        blocks.append(self.qscaler_.transform(Xi[self.continuous_].to_numpy()))
        names += [f"{c}__{self.linear_continuous}" for c in self.continuous_]
        bins = self.binner_.transform(Xi[self.continuous_].to_numpy())
        for j, c in enumerate(self.continuous_):
            blocks.append(one_hot(bins[:, j], self.bin_categories_[j]))
            names += [f"{c}__bin{k}" for k in self.bin_categories_[j]]
        for c in self.discrete_:
            cats = self.disc_categories_[c]
            blocks.append(one_hot(Xi[c].to_numpy(), cats))
            names += [f"{c}={v:g}" for v in cats]
        self.feature_names_ = names
        return np.hstack(blocks)

    def transform(self, df: pd.DataFrame):
        X = self._clean(df)[self.columns_]
        if self.mode == "tree":
            return X
        if self.mode == "nb":
            out = X.copy()
            bins = self.binner_.transform(X[self.continuous_].to_numpy()).astype(float)
            bins[bins < 0] = np.nan
            out[self.continuous_] = bins
            return out
        if self.mode == "knn":
            return self.scaler_.transform(self.imputer_.transform(X.to_numpy()))
        if self.mode == "linear":
            Xi = pd.DataFrame(self.imputer_.transform(X.to_numpy()), columns=self.columns_)
            return self.final_scaler_.transform(self._linear_matrix(X, Xi))
        raise ValueError(f"mode tidak dikenal: {self.mode}")

    def fit_transform(self, df):
        return self.fit(df).transform(df)


class SoftmaxClassifier:
    """
    Logistic regression multikelas (softmax / multinomial) from scratch, dipakai HANYA sebagai alat
    preprocessing untuk menebak posisi_utama yang hilang (12 kelas).
    Logistic regression di slide adalah kasus biner; softmax adalah perluasannya:
        P(kelas=c | x) = exp(w_c^T x) / sum_k exp(w_k^T x)
    Dilatih dengan gradient descent (Adam) pada cross-entropy + L2.
    Referensi: C. M. Bishop, "Pattern Recognition and Machine Learning", Springer 2006, bab 4.3.4.
    """

    def __init__(self, alpha: float = 1e-4, lr: float = 0.05, epochs: int = 500):
        self.alpha, self.lr, self.epochs = alpha, lr, epochs

    def fit(self, X, y):
        from .models.optimizers import Optimizer
        X = np.asarray(X, float)
        self.classes_, yi = np.unique(y, return_inverse=True)
        n, d = X.shape
        K = len(self.classes_)
        Y = np.eye(K)[yi]
        W = np.zeros((d + 1, K))
        opt = Optimizer("adam", lr=self.lr)
        Xb = np.hstack([np.ones((n, 1)), X])
        for _ in range(self.epochs):
            P = self._softmax(Xb @ W)
            grad = Xb.T @ (P - Y) / n
            grad[1:] += self.alpha * W[1:]          # bias tidak diregularisasi
            W = opt.step(W, grad)
        self.W_ = W
        return self

    @staticmethod
    def _softmax(Z):
        Z = Z - Z.max(1, keepdims=True)
        E = np.exp(Z)
        return E / E.sum(1, keepdims=True)

    def predict_proba(self, X):
        X = np.asarray(X, float)
        return self._softmax(np.hstack([np.ones((len(X), 1)), X]) @ self.W_)

    def predict(self, X):
        return self.classes_[np.argmax(self.predict_proba(X), 1)]


MONEY_COLS = ["nilai_pasar", "gaji", "klausul_pelepasan"]


PROFILE_COLS = ["potensi", "nilai_pasar", "gaji", "usia", "tinggi_cm", "berat_kg", "level_liga", "kaki_lemah",
                "gerakan_skill", "reputasi_internasional", "klausul_pelepasan"]


CAT_COLS = ["posisi_utama", "kaki_dominan", "tipe_badan"]


class PlayerPreprocessor:
    """
    Langkah (semua di-fit dari data latih):
    1. Data errors : level_liga diberi noise (1.0145, 3.0096, ...) -> dibulatkan ke integer terdekat.
    2. Transformasi: kolom uang sangat condong -> log(1 + x).
    3. Missing numerik: imputasi berbasis prediksi (slide Materi08 hal. 73, cara no. 6) memakai
       LinearRegression from scratch (normal equation) dari kolom-kolom yang selalu lengkap.
       Contoh: kiper_refleks hilang ditebak dari atribut kiper lain (R^2 ~ 0.96).
       Pengecualian: kolom uang tidak ditebak model, nilai kosongnya diisi median data latih.
    4. Missing posisi_utama: ditebak dari atribut teknis. position_model='knn' (KNN from scratch dari slide
       Materi09, peluang = proporsi suara tetangga) atau 'softmax' (default; di luar slide: logistic
       regression multikelas). Dipilih lewat CV: KNN RMSE 0.4376 vs softmax 0.4248. soft_position=True: kolom posisi diisi PELUANG tiap posisi
       (mis. 0.6 Bek Kiri, 0.4 Bek Kanan) agar tebakan yang ragu tidak "mengunci" satu formula.
    5. Encoding: one-hot posisi, kaki_dominan, tipe_badan (NaN jadi kategori "Tidak diketahui").
    6. Attribute construction: interaksi (atribut teknis x posisi). Rating dihitung dengan bobot
       atribut yang berbeda per posisi (kiper dinilai dari atribut kiper, penyerang dari penyelesaian,
       dst.), sehingga model linear butuh fitur "atribut khusus posisi tertentu".
    7. Standarisasi semua fitur
    """

    def __init__(self, interactions: bool = True, interaction_cols: str = "attributes", soft_position: bool = True,
                 impute_numeric: str = "regression", position_model: str = "softmax", position_k: int = 25,
                 position_epochs: int = 500, zero_as_missing: bool = True, extra_features: str | None = 'small'):
        self.zero_as_missing = zero_as_missing   # nilai_pasar / gaji = 0 dianggap data kosong
        self.extra_features = extra_features     # fitur tambahan (lihat _extra), None = tidak dipakai
        self.interactions = interactions
        self.interaction_cols = interaction_cols
        self.soft_position = soft_position
        self.impute_numeric = impute_numeric
        self.position_model = position_model
        self.position_k = position_k
        self.position_epochs = position_epochs

    def _clean(self, df):
        df = df.copy()
        df["level_liga"] = df["level_liga"].round()
        if self.zero_as_missing:
            # Data error: pemain profesional tidak mungkin bernilai pasar / bergaji 0 -> dianggap kosong (Materi08)
            df[["nilai_pasar", "gaji"]] = df[["nilai_pasar", "gaji"]].replace(0, np.nan)
        for c in MONEY_COLS:
            df[c] = np.log1p(df[c])
        return df

    def fit(self, df: pd.DataFrame):
        df = self._clean(df)
        self.numeric_ = [c for c in df.columns if c not in ["id", "target"] + CAT_COLS]
        self.attributes_ = [c for c in self.numeric_ if c not in PROFILE_COLS]
        self.missing_numeric_ = [c for c in self.numeric_ if df[c].isna().any()]
        self.complete_numeric_ = [c for c in self.numeric_ if c not in self.missing_numeric_]
        # 3. imputasi numerik
        self.median_ = df[self.numeric_].median()
        self.imputers_ = {}
        if self.impute_numeric == "regression":
            base = df[self.complete_numeric_].to_numpy(float)
            self.base_scaler_ = StandardScaler().fit(base)
            Zb = self.base_scaler_.transform(base)
            for c in self.missing_numeric_:
                # Kolom uang TIDAK ditebak model (QnA: dilarang memakai estimator bantu untuk nilai pasar);
                # nilai kosongnya diisi median data latih lewat fillna di _impute_numeric.
                if c in MONEY_COLS:
                    continue
                known = df[c].notna().to_numpy()
                self.imputers_[c] = LinearRegression(solver="normal").fit(Zb[known], df.loc[known, c].to_numpy())
        df = self._impute_numeric(df)
        # 4. model penebak posisi (softmax regression)
        self.positions_ = sorted(df["posisi_utama"].dropna().unique())
        known = df["posisi_utama"].notna().to_numpy()
        self.pos_scaler_ = StandardScaler().fit(df.loc[known, self.attributes_].to_numpy(float))
        Zp = self.pos_scaler_.transform(df.loc[known, self.attributes_].to_numpy(float))
        if self.position_model == "knn":
            self.pos_model_ = KNNClassifier(k=self.position_k, metric="euclidean", weights="distance")
        else:
            self.pos_model_ = SoftmaxClassifier(epochs=self.position_epochs)
        self.pos_model_.fit(Zp, df.loc[known, "posisi_utama"].to_numpy())
        # 5. kategori untuk one-hot
        self.body_types_ = sorted(df["tipe_badan"].dropna().unique()) + ["Tidak diketahui"]
        Z = self._matrix(df)
        self.scaler_ = StandardScaler().fit(Z)
        return self

    def _impute_numeric(self, df):
        df = df.copy()
        if self.impute_numeric == "regression":
            Zb = self.base_scaler_.transform(df[self.complete_numeric_].to_numpy(float))
            for c, m in self.imputers_.items():
                miss = df[c].isna().to_numpy()
                if miss.any():
                    df.loc[miss, c] = m.predict(Zb[miss])
        df[self.numeric_] = df[self.numeric_].fillna(self.median_)
        return df

    def position_proba(self, df) -> np.ndarray:
        """Peluang tiap posisi. Baris dengan posisi diketahui -> one-hot pasti."""
        P = np.zeros((len(df), len(self.positions_)))
        unknown = df["posisi_utama"].isna().to_numpy()
        if unknown.any():
            Z = self.pos_scaler_.transform(df.loc[unknown, self.attributes_].to_numpy(float))
            Pu = self.pos_model_.predict_proba(Z)     # urutan kolom = self.positions_ (sama-sama terurut)
            if not self.soft_position:
                Pu = one_hot(np.argmax(Pu, 1), list(range(len(self.positions_))))
            P[unknown] = Pu
        known = df["posisi_utama"].notna().to_numpy()
        P[known] = one_hot(df.loc[known, "posisi_utama"].to_numpy(), self.positions_)
        return P

    def _extra(self, df):
        """Fitur tambahan untuk Linear Regression (attribute construction, Materi08):
        - perkalian antar-fitur profil (termasuk kuadratnya) agar model linear bisa menangkap hubungan melengkung,
        - fitur ambang max(0, x - c) (piecewise linear / hinge; T. Hastie, R. Tibshirani, J. Friedman,
          "The Elements of Statistical Learning", Springer 2009, bab 5.2) untuk potensi, nilai pasar, dan gaji."""
        V = ["nilai_pasar", "gaji", "klausul_pelepasan", "usia", "potensi"]
        A = df[V].to_numpy(float)
        E, names = [], []
        for i in range(len(V)):
            for j in range(i, len(V)):
                E.append(A[:, i] * A[:, j]); names.append(f"{V[i]}*{V[j]}")
        knots = {"potensi": np.arange(56, 90, 5), "nilai_pasar": np.arange(11, 18, 1.0), "gaji": np.arange(6.5, 12, 1.0)}
        for c, ks in knots.items():
            x = df[c].to_numpy(float)
            for k in ks:
                E.append(np.maximum(0, x - k)); names.append(f"max(0,{c}-{k:g})")
        return E, names

    def _matrix(self, df) -> np.ndarray:
        names = list(self.numeric_)
        blocks = [df[self.numeric_].to_numpy(float)]
        P = self.position_proba(df)
        blocks.append(P)
        names += [f"posisi={p}" for p in self.positions_]
        blocks.append((df["kaki_dominan"] == "Kiri").to_numpy(float)[:, None])
        names.append("kaki_kiri")
        body = df["tipe_badan"].fillna("Tidak diketahui").to_numpy()
        blocks.append(one_hot(body, self.body_types_))
        names += [f"badan={b}" for b in self.body_types_]
        if self.interactions:
            cols = self.attributes_ if self.interaction_cols == "attributes" else self.numeric_
            A = df[cols].to_numpy(float)
            for k, p in enumerate(self.positions_):
                blocks.append(A * P[:, [k]])
                names += [f"{c}*{p}" for c in cols]
        if self.extra_features:
            E, en = self._extra(df)
            blocks += [e[:, None] for e in E]
            names += en
        self.feature_names_ = names
        return np.hstack(blocks)

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        df = self._impute_numeric(self._clean(df))
        return self.scaler_.transform(self._matrix(df))

    def fit_transform(self, df):
        return self.fit(df).transform(df)
