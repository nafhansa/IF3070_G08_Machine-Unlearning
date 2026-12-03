"""
Logistic Regression from scratch (NumPy) dengan regularisasi L1, L2, dan Elastic Net.

Acuan materi (Slide Materi11 hal. 16-31)
- Model: y_hat = b^T x adalah log-odds peluang sukses; p = sigmoid(y_hat) = 1 / (1 + e^(-y_hat)).
- Keputusan: kelas 1 jika p >= 0.5 (threshold bisa diubah untuk cost-sensitive).
- Training: Maximum Likelihood Estimator. Slide memakai stochastic gradient ASCENT pada
  log-likelihood:  b_j <- b_j + lr * (y_i - p_i) * x_ij.
  Di sini dipakai bentuk yang setara: gradient DESCENT pada negative log-likelihood (log-loss):
      J(b) = mean_i [ -y_i log p_i - (1-y_i) log(1-p_i) ]  (+ regularisasi)
      dJ/db = X^T (p - y) / n  -> arah update sama persis dengan slide, hanya tandanya dibalik.
  batch_size=1 -> stochastic (seperti slide), batch_size=None -> batch, lainnya -> mini-batch.

Regularisasi. Bias (b_0) TIDAK ikut diregularisasi.
- L2  : + alpha/2 * ||w||^2          -> gradien tambahan alpha * w
- L1  : + alpha * ||w||_1            -> subgradien alpha * sign(w)
- Elastic Net: + alpha * [ l1_ratio * ||w||_1 + (1 - l1_ratio)/2 * ||w||^2 ]
Referensi regularisasi: H. Zou & T. Hastie, "Regularization and variable selection via the
elastic net", J. R. Stat. Soc. B, 67(2), 2005. Hubungan dengan sklearn: alpha = 1 / (C * n_samples).

Tambahan:
- class_weight: bobot per kelas pada loss (dipakai untuk bonus cost-sensitive, FN lebih mahal).
- optimizer 'momentum' / 'adam' (lihat optimizers.py) -> kandidat bonus "algoritma optimasi
  selain yang diajarkan di kelas".
- history_: lintasan parameter (b0, b1, ...) selama training -> bahan bonus video kontur log-loss.
"""
from __future__ import annotations

import numpy as np

from .base import BaseModel
from .optimizers import Optimizer


def sigmoid(z):
    # bentuk yang stabil secara numerik untuk z sangat besar / sangat kecil
    out = np.empty_like(z, dtype=float)
    pos = z >= 0
    out[pos] = 1.0 / (1.0 + np.exp(-z[pos]))
    ez = np.exp(z[~pos])
    out[~pos] = ez / (1.0 + ez)
    return out


class LogisticRegression(BaseModel):
    def __init__(self, penalty: str | None = None, alpha: float = 0.0, l1_ratio: float = 0.5,
                 lr: float = 0.1, epochs: int = 200, batch_size: int | None = None, optimizer: str = "gd",
                 tol: float = 1e-7, class_weight=None, random_state: int = 42, record_history: bool = False, lr_decay: float = 0.0,
                 verbose: bool = False, validation_fraction: float = 0.0, n_iter_no_change: int = 10):
        """
        Parameter
        ---------
        penalty      : None, 'l1', 'l2', atau 'elasticnet'
        alpha        : kekuatan regularisasi (lambda)
        l1_ratio     : porsi L1 pada elastic net (0 = murni L2, 1 = murni L1)
        lr           : learning rate
        epochs       : jumlah epoch (satu epoch = semua data diproses sekali)
        batch_size   : None = batch GD, 1 = stochastic GD (seperti slide), k = mini-batch
        optimizer    : 'gd', 'momentum', atau 'adam'
        lr_decay     : learning rate mengecil lr/(1 + lr_decay*t)
        tol          : berhenti jika perubahan loss antar epoch < tol
        class_weight : None, 'balanced', atau dict {kelas: bobot}
        record_history : simpan lintasan parameter tiap update (untuk video kontur)
        validation_fraction : > 0 -> sisihkan porsi data untuk early stopping (0 = nonaktif)
        n_iter_no_change    : berhenti jika loss validasi tidak membaik selama n epoch; parameter terbaik dipulihkan
        """
        self.penalty = penalty
        self.alpha = alpha
        self.l1_ratio = l1_ratio
        self.lr = lr
        self.epochs = epochs
        self.batch_size = batch_size
        self.optimizer = optimizer
        self.tol = tol
        self.class_weight = class_weight
        self.random_state = random_state
        self.lr_decay = lr_decay
        self.record_history = record_history
        self.verbose = verbose
        self.validation_fraction = validation_fraction
        self.n_iter_no_change = n_iter_no_change

    def _reg_strengths(self):
        """Kembalikan (koefisien L1, koefisien L2) sesuai jenis penalty."""
        if self.penalty is None or self.alpha == 0:
            return 0.0, 0.0
        if self.penalty == "l1":
            return self.alpha, 0.0
        if self.penalty == "l2":
            return 0.0, self.alpha
        if self.penalty == "elasticnet":
            return self.alpha * self.l1_ratio, self.alpha * (1 - self.l1_ratio)
        raise ValueError("penalty harus None, 'l1', 'l2', atau 'elasticnet'")

    def _sample_weights(self, y):
        if self.class_weight is None:
            return np.ones(len(y))
        if self.class_weight == "balanced":
            n, counts = len(y), np.bincount(y, minlength=2)
            cw = {c: n / (2.0 * counts[c]) for c in (0, 1)}
        else:
            cw = {int(np.searchsorted(self.classes_, k)): v for k, v in self.class_weight.items()}
        return np.array([cw.get(int(c), 1.0) for c in y])

    def loss(self, X, y, theta=None, sample_weight=None) -> float:
        """Log-loss rata-rata (berbobot) + regularisasi. theta = [b0, w1..wd]."""
        theta = self.theta_ if theta is None else theta
        sw = np.ones(len(y)) if sample_weight is None else sample_weight
        p = np.clip(sigmoid(X @ theta[1:] + theta[0]), 1e-15, 1 - 1e-15)
        ll = -(sw * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / sw.sum()
        l1, l2 = self._reg_strengths()
        w = theta[1:]
        return float(ll + l1 * np.abs(w).sum() + 0.5 * l2 * (w ** 2).sum())

    def fit(self, X, y):
        X = np.asarray(X, dtype=float)
        y_raw = np.asarray(y)
        self.classes_ = np.unique(y_raw)
        if len(self.classes_) != 2:
            raise ValueError("Implementasi ini untuk klasifikasi biner")
        y = (y_raw == self.classes_[1]).astype(float)
        sw_all = self._sample_weights(y.astype(int))
        X_val = y_val = sw_val = None
        if self.validation_fraction > 0:
            perm = np.random.default_rng(self.random_state + 1).permutation(len(X))   # rng terpisah agar urutan batch tidak berubah
            n_val = max(1, int(round(len(X) * self.validation_fraction)))
            vi, ti = perm[:n_val], perm[n_val:]
            X_val, y_val, sw_val = X[vi], y[vi], sw_all[vi]
            X, y, sw_all = X[ti], y[ti], sw_all[ti]
        n, d = X.shape
        theta = np.zeros(d + 1)                 # [b0, w1..wd], inisialisasi 0 seperti slide
        opt = Optimizer(self.optimizer, lr=self.lr, lr_decay=self.lr_decay)
        rng = np.random.default_rng(self.random_state)
        l1, l2 = self._reg_strengths()
        bs = n if self.batch_size is None else int(self.batch_size)
        self.loss_history_, self.history_ = [], [theta.copy()] if self.record_history else []
        prev = np.inf
        best_val, best_theta, bad = np.inf, None, 0
        for epoch in range(self.epochs):
            order = rng.permutation(n) if bs < n else np.arange(n)   # data diacak tiap epoch (stochastic)
            for start in range(0, n, bs):
                b = order[start : start + bs]
                Xb, yb, sw = X[b], y[b], sw_all[b]
                p = sigmoid(Xb @ theta[1:] + theta[0])
                err = sw * (p - yb)                                   # (p - y): kebalikan (y - p) di slide
                grad = np.empty_like(theta)
                grad[0] = err.sum() / sw.sum()                        # bias tidak diregularisasi
                grad[1:] = Xb.T @ err / sw.sum() + l1 * np.sign(theta[1:]) + l2 * theta[1:]
                theta = opt.step(theta, grad)
                if self.record_history:
                    self.history_.append(theta.copy())
            cur = self.loss(X, y, theta, sw_all)
            self.loss_history_.append(cur)
            if self.verbose and (epoch % 50 == 0):
                print(f"epoch {epoch:4d}  loss={cur:.6f}")
            if X_val is not None:
                val = self.loss(X_val, y_val, theta, sw_val)
                if val < best_val - 1e-12:
                    best_val, best_theta, bad = val, theta.copy(), 0
                else:
                    bad += 1
                    if bad >= self.n_iter_no_change:
                        break
            if abs(prev - cur) < self.tol:
                break
            prev = cur
        if best_theta is not None:
            theta = best_theta
        self.theta_ = theta
        self.intercept_ = theta[0]
        self.coef_ = theta[1:]
        self.n_epochs_ = epoch + 1
        return self

    def decision_function(self, X) -> np.ndarray:
        """Nilai log-odds y_hat = b^T x."""
        return np.asarray(X, dtype=float) @ self.coef_ + self.intercept_

    def predict_proba(self, X) -> np.ndarray:
        p1 = sigmoid(self.decision_function(X))
        return np.column_stack([1 - p1, p1])

    def predict(self, X, threshold: float = 0.5) -> np.ndarray:
        return self.classes_[(self.predict_proba(X)[:, 1] >= threshold).astype(int)]
