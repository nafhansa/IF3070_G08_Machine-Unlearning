"""
Linear Regression from scratch (NumPy) dengan regularisasi L2 (Ridge) dan L1 (Lasso).

Acuan materi:
- Slide Materi11 hal. 3-15: h_theta(x) = theta_0 + theta_1 x_1 + ... + theta_n x_n = theta^T x,
  parameter dicari dengan meminimumkan Sum of Squared Errors (Least Square Estimator).
  "If grad J = 0 tidak bisa diselesaikan, pakai metode numerik iteratif. Yang paling sederhana:
  gradient descent" (hal. 15).
- Video Perceptron-2 (Masayu): batch gradient descent (update di akhir epoch) vs stochastic
  gradient descent (update tiap instance). delta w = -lr * dE/dw.

Spesifikasi tubes poin 5:
  (a) training memakai gradient descent (batch atau mini-batch) -> solver='gd'
      normal equation boleh sebagai pembanding                  -> solver='normal'
  (b) regularisasi L2 dan L1
  (c) fitur distandarisasi sebelum training (dilakukan di pipeline preprocessing),
      bias/intercept TIDAK ikut diregularisasi.

Fungsi biaya yang diminimumkan:
      J(theta) = 1/(2n) * sum_i (y_i - theta^T x_i)^2  +  R(w)
      L2: R(w) = alpha/2 * ||w||^2        gradien: alpha * w
      L1: R(w) = alpha * ||w||_1          subgradien: alpha * sign(w)
      Elastic Net: R(w) = alpha * (r ||w||_1 + (1-r)/2 ||w||^2), r = l1_ratio
Kesetaraan dengan sklearn: Ridge(alpha=a) <=> alpha_kita = a / n;  Lasso(alpha=a) <=> alpha_kita = a.

Normal equation (untuk L2 / tanpa regularisasi):
      theta = (X^T X + n*alpha*I')^-1 X^T y   (I' = identitas dengan 0 di posisi bias)
Untuk L1 tidak ada solusi tertutup, sehingga hanya bisa dengan GD.
"""
from __future__ import annotations

import numpy as np

from .base import BaseModel
from .optimizers import Optimizer


class LinearRegression(BaseModel):
    def __init__(self, solver: str = "gd", penalty: str | None = None, alpha: float = 0.0, lr: float = 0.01,
                 epochs: int = 1000, batch_size: int | None = None, optimizer: str = "gd", tol: float = 1e-10,
                 random_state: int = 42, record_history: bool = False, lr_decay: float = 0.0, verbose: bool = False, l1_ratio: float = 0.5,
                 loss_type: str = "squared", huber_delta: float = 1.0):
        """
        Parameter
        ---------
        solver     : 'gd' (gradient descent) atau 'normal' (normal equation, hanya None/L2)
        penalty    : None, 'l2' (Ridge), 'l1' (Lasso), atau 'elasticnet' (campuran L1 dan L2)
        alpha      : kekuatan regularisasi
        loss_type  : 'squared' (kuadrat biasa) atau 'huber' (kuadrat untuk residual kecil, linear untuk yang besar)
        huber_delta: batas residual Huber, dalam satuan target; hanya dipakai jika loss_type='huber'
        l1_ratio   : porsi L1 pada elasticnet (0 = murni L2, 1 = murni L1), diabaikan untuk penalty lain
        lr, epochs : learning rate dan jumlah epoch untuk GD
        batch_size : None = batch GD, k = mini-batch GD
        optimizer  : 'gd', 'momentum', atau 'adam' (lihat optimizers.py)
        lr_decay   : learning rate mengecil lr/(1 + lr_decay*t) agar GD 'diam' di minimum
        tol        : berhenti jika perubahan loss antar epoch < tol
        """
        self.solver = solver
        self.penalty = penalty
        self.alpha = alpha
        self.lr = lr
        self.epochs = epochs
        self.batch_size = batch_size
        self.optimizer = optimizer
        self.tol = tol
        self.random_state = random_state
        self.lr_decay = lr_decay
        self.record_history = record_history
        self.verbose = verbose
        self.l1_ratio = l1_ratio
        self.loss_type = loss_type
        self.huber_delta = huber_delta

    def _reg(self):
        if self.penalty is None or self.alpha == 0:
            return 0.0, 0.0
        if self.penalty == "l1":
            return self.alpha, 0.0
        if self.penalty == "l2":
            return 0.0, self.alpha
        if self.penalty == "elasticnet":
            # R(w) = alpha * (r * ||w||_1 + (1 - r)/2 * ||w||^2), sama dengan konvensi sklearn ElasticNet
            return self.alpha * self.l1_ratio, self.alpha * (1.0 - self.l1_ratio)
        raise ValueError("penalty harus None, 'l1', 'l2', atau 'elasticnet'")

    def loss(self, X, y, theta=None) -> float:
        theta = self.theta_ if theta is None else theta
        r = y - (X @ theta[1:] + theta[0])
        l1, l2 = self._reg()
        w = theta[1:]
        if self.loss_type == "huber":
            d = self.huber_delta
            a = np.abs(r)
            data = np.where(a <= d, 0.5 * r ** 2, d * (a - 0.5 * d)).mean()
        else:
            data = (r ** 2).mean() / 2
        return float(data + l1 * np.abs(w).sum() + 0.5 * l2 * (w ** 2).sum())

    def fit(self, X, y):
        X = np.asarray(X, dtype=float)
        y = np.asarray(y, dtype=float)
        n, d = X.shape
        if self.solver == "normal":
            l1, l2 = self._reg()
            if l1 > 0:
                raise ValueError("Normal equation tidak tersedia untuk L1; gunakan solver='gd'")
            if self.loss_type == "huber":
                raise ValueError("Normal equation tidak tersedia untuk Huber; gunakan solver='gd'")
            Xb = np.hstack([np.ones((n, 1)), X])
            reg = n * l2 * np.eye(d + 1)
            reg[0, 0] = 0.0                       # bias tidak diregularisasi
            theta = np.linalg.solve(Xb.T @ Xb + reg + 1e-10 * np.eye(d + 1), Xb.T @ y)
            self.loss_history_ = [self.loss(X, y, theta)]
            self.n_epochs_ = 0
        else:
            theta = np.zeros(d + 1)
            theta[0] = y.mean()                   # mulai dari rata-rata target agar cepat konvergen
            opt = Optimizer(self.optimizer, lr=self.lr, lr_decay=self.lr_decay)
            rng = np.random.default_rng(self.random_state)
            l1, l2 = self._reg()
            bs = n if self.batch_size is None else int(self.batch_size)
            self.loss_history_ = []
            self.history_ = [theta.copy()] if self.record_history else []
            prev = np.inf
            for epoch in range(self.epochs):
                order = rng.permutation(n) if bs < n else np.arange(n)
                for start in range(0, n, bs):
                    b = order[start : start + bs]
                    err = X[b] @ theta[1:] + theta[0] - y[b]       # (prediksi - target)
                    if self.loss_type == "huber":
                        err = np.clip(err, -self.huber_delta, self.huber_delta)   # turunan Huber = residual yang dipotong
                    grad = np.empty_like(theta)
                    grad[0] = err.mean()                            # bias tidak diregularisasi
                    grad[1:] = X[b].T @ err / len(b) + l1 * np.sign(theta[1:]) + l2 * theta[1:]
                    theta = opt.step(theta, grad)
                    if self.record_history:
                        self.history_.append(theta.copy())
                cur = self.loss(X, y, theta)
                self.loss_history_.append(cur)
                if self.verbose and epoch % 200 == 0:
                    print(f"epoch {epoch:5d}  loss={cur:.6f}")
                if abs(prev - cur) < self.tol:
                    break
                prev = cur
            self.n_epochs_ = epoch + 1
        self.theta_ = theta
        self.intercept_ = theta[0]
        self.coef_ = theta[1:]
        return self

    def predict(self, X) -> np.ndarray:
        return np.asarray(X, dtype=float) @ self.coef_ + self.intercept_
