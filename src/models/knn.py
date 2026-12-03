from __future__ import annotations
import numpy as np
from .base import BaseModel

# Acuan: slide Materi09 KNN (hal. 4-13).
# Bobot 1/jarak: Cunningham & Delany (2020), k-Nearest Neighbour Classifiers, arXiv:2004.04523, bagian 3.
class _KNNBase(BaseModel):
    def __init__(self, k: int = 5, metric: str = "euclidean", p: float = 2, weights: str = "uniform", feature_weighting: str | None = None, weighting_power: float = 0.5, batch_size: int = 256, distance_power: float = 1.0, nca_steps: int = 30, nca_lr: float = 0.1, nca_samples: int = 1500, nca_reg: float = 0.0, random_state: int = 42):
        self.k = k # number of nearest neighbors
        self.metric = metric # distance metric
        self.p = p
        self.weights = weights # weight scheme for neighbors
        self.feature_weighting = feature_weighting # feature weighting method
        self.weighting_power = weighting_power 
        self.batch_size = batch_size # number of query rows to count distances at once
        self.distance_power = distance_power # pangkat bobot jarak tetangga (1 = 1/d biasa)
        self.nca_steps = nca_steps # jumlah langkah Adam untuk feature_weighting='nca'
        self.nca_lr = nca_lr # learning rate untuk log-bobot
        self.nca_samples = nca_samples # subsampel data latih untuk belajar bobot (biaya O(m^2 d))
        self.nca_reg = nca_reg # penalti L2 pada log-bobot relatif terhadap titik awal (anti overfit)
        self.random_state = random_state

    @staticmethod
    def _univariate_auc(x: np.ndarray, y01: np.ndarray) -> float: # count AUC for a single feature 
        order = np.argsort(x, kind="mergesort")
        xs = x[order] # the sorted values of x
        ranks = np.empty(len(x))
        _, start, counts = np.unique(xs, return_index=True, return_counts=True) # var to count ranks of tied values
        avg = start + (counts - 1) / 2.0 + 1.0
        ranks[order] = np.repeat(avg, counts)
        n_pos = y01.sum()
        n_neg = len(y01) - n_pos
        return float((ranks[y01 == 1].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))

    def _learn_nca_weights(self, X: np.ndarray, y01: np.ndarray, w0: np.ndarray) -> np.ndarray:
        # NCA dengan metrik diagonal L1 (Goldberger et al., NIPS 2004; bentuk bobot-fitur: Hocke & Martinetz, 2015).
        # d_ik = sum_j w_j |x_ij - x_kj|,  p_ik = softmax_k(-d_ik) (k != i),  maksimalkan sum_i sum_{k sekelas} p_ik.
        # w = exp(theta) agar bobot selalu positif; dimulai dari bobot AUC (warm start) lalu naik gradien dengan Adam.
        rng = np.random.default_rng(self.random_state)
        m = min(self.nca_samples, len(X))
        sel = rng.choice(len(X), size=m, replace=False)
        Xs, ys = X[sel], y01[sel]
        same = ys[:, None] == ys[None, :]
        np.fill_diagonal(same, False)
        theta0 = np.log(np.maximum(w0, 1e-6))
        theta = theta0.copy()
        m1, m2 = np.zeros_like(theta), np.zeros_like(theta)
        chunk = max(1, int(2e7 // (m * X.shape[1])))
        self.nca_history_ = []
        for t in range(1, self.nca_steps + 1):
            w = np.exp(theta)
            grad_w = np.zeros_like(w)
            total = 0.0
            for a in range(0, m, chunk):
                D = np.abs(Xs[a : a + chunk, None, :] - Xs[None, :, :])             # (c, m, d)
                dist = D @ w                                                         # (c, m)
                dist[np.arange(len(dist)), np.arange(a, a + len(dist))] = np.inf     # k != i
                dist -= dist.min(1, keepdims=True)
                P = np.exp(-dist)
                P /= P.sum(1, keepdims=True)
                same_c = same[a : a + chunk]
                pi = (P * same_c).sum(1)                                             # peluang i diklasifikasi benar
                total += pi.sum()
                # dp_i/dw_j = -sum_{k sekelas} p_ik D_ikj + p_i * sum_k p_ik D_ikj
                grad_w += np.einsum("ck,ckj->j", pi[:, None] * P - P * same_c, D)
            grad = grad_w * w / m - self.nca_reg * (theta - theta0)               # rantai ke theta, rata-rata per sampel
            self.nca_history_.append(total / m)
            m1 = 0.9 * m1 + 0.1 * grad
            m2 = 0.999 * m2 + 0.001 * grad ** 2
            theta = theta + self.nca_lr * (m1 / (1 - 0.9 ** t)) / (np.sqrt(m2 / (1 - 0.999 ** t)) + 1e-8)
        return np.exp(theta)

    def fit(self, X, y): 
        X = np.asarray(X, dtype=np.float64)
        if np.isnan(X).any(): # stop if there are NaN values in the input data
            raise ValueError("KNN tidak menerima NaN. Lakukan pengisian nilai terlebih dahulu.")
        y = np.asarray(y)
        self.feature_weights_ = np.ones(X.shape[1]) # initialize feature weights to a total of 1 for each feature
        if self.feature_weighting == "auc":
            classes = np.unique(y)
            if len(classes) != 2:
                raise ValueError("feature_weighting = 'auc' hanya untuk klasifikasi biner")
            y01 = (y == classes[1]).astype(int)
            aucs = np.full(X.shape[1], 0.5)
            for j in range(X.shape[1]):
                column = X[:, j]
                if column.std() > 0:
                    aucs[j] = self._univariate_auc(column, y01)
            self.feature_weights_ = np.abs(2 * aucs - 1) ** self.weighting_power # turn auc into a weight
        elif self.feature_weighting == "nca":
            if self.metric != "manhattan":
                raise ValueError("feature_weighting = 'nca' hanya untuk metric='manhattan'")
            classes = np.unique(y)
            if len(classes) != 2:
                raise ValueError("feature_weighting = 'nca' hanya untuk klasifikasi biner")
            y01 = (y == classes[1]).astype(int)
            aucs = np.full(X.shape[1], 0.5)
            for j in range(X.shape[1]):
                if X[:, j].std() > 0:
                    aucs[j] = self._univariate_auc(X[:, j], y01)
            w0 = np.abs(2 * aucs - 1) ** self.weighting_power
            w0 = np.maximum(w0, 1e-3 * w0.max())            # fitur tanpa sinyal tetap boleh dipelajari
            self.feature_weights_ = self._learn_nca_weights(X, y01, w0 / w0.sum() * 5.0)
        self.X_train_ = X * self.feature_weights_
        self.y_train_ = y
        return self

    def _pairwise_distance(self, Xq: np.ndarray) -> np.ndarray:
        Xt = self.X_train_
        if self.metric == "euclidean": # euclidean uses ||a-b||^2 = ||a||^2 + ||b||^2 - 2 a.b 
            sq = (Xq ** 2).sum(1)[:, None] + (Xt ** 2).sum(1)[None, :] - 2 * Xq @ Xt.T
            return np.sqrt(np.maximum(sq, 0.0))
        p = 1.0 if self.metric == "manhattan" else float(self.p)
        dist = np.zeros((Xq.shape[0], Xt.shape[0]))
        for j in range(Xt.shape[1]):  # compute distance feature by feature
            diff = np.abs(Xq[:, j][:, None] - Xt[:, j][None, :])
            dist += diff if p == 1.0 else diff ** p
        return dist if p == 1.0 else dist ** (1.0 / p)

    def kneighbors(self, X): # return (distances, indices) of k nearest neighbors for each row in X
        X = np.asarray(X, dtype=np.float64) * self.feature_weights_ # apply feature weights to the query data
        k = min(self.k, len(self.X_train_)) # limit k to the number of training samples
        all_d, all_i = [], []
        for start in range(0, len(X), self.batch_size):
            D = self._pairwise_distance(X[start : start + self.batch_size])
            idx = np.argpartition(D, k - 1, axis=1)[:, :k]
            d = np.take_along_axis(D, idx, axis=1)
            order = np.argsort(d, axis=1, kind="mergesort") 
            all_i.append(np.take_along_axis(idx, order, axis=1))
            all_d.append(np.take_along_axis(d, order, axis=1))
        return np.vstack(all_d), np.vstack(all_i)

    def _neighbor_weights(self, dist: np.ndarray) -> np.ndarray: # return weights for each neighbor based on distance
        if self.weights == "uniform":
            return np.ones_like(dist)
        d = np.maximum(dist, 1e-12) # avoid division by zero for zero distances
        if self.distance_power == 1:
            return 1.0 / d
        # Bobot 1/d^p, inverse distance weighting: D. Shepard, "A two-dimensional interpolation function for
        # irregularly-spaced data", Proc. ACM National Conference, 1968. Makin besar p, tetangga terdekat makin menentukan.
        # Dibagi jarak tetangga terdekat agar angkanya tidak meledak; skala per baris tidak mengubah peluang.
        return (d.min(axis=1, keepdims=True) / d) ** self.distance_power

class KNNClassifier(_KNNBase): # KNN for classification: prediction = majority vote (weighted) of k neighbors

    def fit(self, X, y):
        super().fit(X, y) # process the training data and compute feature weights if needed
        self.classes_, self.y_encoded_ = np.unique(self.y_train_, return_inverse=True) # encode the class labels as integers for easier processing
        return self

    def predict_proba(self, X) -> np.ndarray:
        dist, idx = self.kneighbors(X)
        w = self._neighbor_weights(dist)
        labels = self.y_encoded_[idx]
        proba = np.zeros((len(idx), len(self.classes_)))
        for c in range(len(self.classes_)):
            proba[:, c] = (w * (labels == c)).sum(1)
        return proba / proba.sum(1, keepdims=True)

    def predict(self, X) -> np.ndarray:
        return self.classes_[np.argmax(self.predict_proba(X), axis=1)]

    def loo_predict_proba(self) -> np.ndarray:
        # Peluang leave-one-out untuk data latih: tiap baris diprediksi tanpa dirinya sendiri sebagai tetangga.
        # Murah (tanpa fit ulang per fold), cocok untuk menyetel k atau distance_power dan mencari bobot blend.
        Xt = self.X_train_
        n = len(Xt)
        k = min(self.k, n - 1)
        proba = np.zeros((n, len(self.classes_)))
        for start in range(0, n, self.batch_size):
            D = self._pairwise_distance(Xt[start : start + self.batch_size])
            rows = np.arange(len(D))
            D[rows, start + rows] = np.inf                       # keluarkan diri sendiri
            idx = np.argpartition(D, k - 1, axis=1)[:, :k]
            d = np.take_along_axis(D, idx, axis=1)
            w = self._neighbor_weights(d)
            labels = self.y_encoded_[idx]
            for c in range(len(self.classes_)):
                proba[start : start + len(D), c] = (w * (labels == c)).sum(1)
        return proba / proba.sum(1, keepdims=True)

class KNNRegressor(_KNNBase): # KNN for regression: prediction = weighted average of k neighbors' targets

    def predict(self, X) -> np.ndarray:
        dist, idx = self.kneighbors(X)
        w = self._neighbor_weights(dist)
        return (w * self.y_train_[idx].astype(float)).sum(1) / w.sum(1)