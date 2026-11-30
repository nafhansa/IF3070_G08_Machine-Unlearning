from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.special import ndtri  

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
