"""
Optimizer untuk model berbasis gradien (Logistic Regression & Linear Regression).

- 'gd'       : (batch / mini-batch / stochastic) gradient descent biasa.
               Materi kelas: Slide Materi11 hal. 26-29 (stochastic gradient ascent) dan
               video Perceptron-2 (batch vs stochastic gradient descent).
               Update: theta <- theta - lr * gradien
- 'momentum' : [BONUS, di luar materi kelas] gradient descent dengan momentum.
               Update: v <- beta*v + gradien ; theta <- theta - lr * v
               Mempercepat konvergensi di "lembah" error yang panjang dan sempit.
               Referensi: B. T. Polyak, "Some methods of speeding up the convergence of iteration
               methods", USSR Comp. Math. & Math. Phys., 4(5), 1964.
               Juga: Goodfellow, Bengio, Courville, "Deep Learning", MIT Press 2016, bab 8.3.2.
- 'adam'     : [BONUS, di luar materi kelas] Adaptive Moment Estimation.
               Menyimpan rata-rata gradien (m) dan rata-rata kuadrat gradien (v), sehingga
               setiap parameter punya learning rate efektif sendiri.
               Referensi: D. P. Kingma & J. Ba, "Adam: A Method for Stochastic Optimization",
               ICLR 2015, arXiv:1412.6980 (Algorithm 1).
- 'nesterov' : [BONUS] momentum Nesterov, gradien dievaluasi dengan koreksi "melihat ke depan".
               Bentuk yang dipakai: v <- beta*v + gradien ; theta <- theta - lr * (gradien + beta*v)
               Referensi: Y. Nesterov, "A method of solving a convex programming problem with
               convergence rate O(1/k^2)", Soviet Math. Doklady, 27(2), 1983.
- 'rmsprop'  : [BONUS] rata-rata bergerak kuadrat gradien: s <- beta*s + (1-beta)*gradien^2 ;
               theta <- theta - lr * gradien / (sqrt(s) + eps).
               Referensi: G. Hinton, slide kuliah Coursera "Neural Networks for Machine Learning", 2012.
"""
from __future__ import annotations

import numpy as np


class Optimizer:
    def __init__(self, name: str = "gd", lr: float = 0.01, beta: float = 0.9, beta1: float = 0.9,
                 beta2: float = 0.999, eps: float = 1e-8, lr_decay: float = 0.0):
        """lr_decay > 0 -> learning rate mengecil: lr_t = lr / (1 + lr_decay * t) (time-based decay)."""
        if name not in ("gd", "momentum", "nesterov", "rmsprop", "adam"):
            raise ValueError("optimizer harus 'gd', 'momentum', 'nesterov', 'rmsprop', atau 'adam'")
        self.name, self.lr, self.beta, self.beta1, self.beta2, self.eps = name, lr, beta, beta1, beta2, eps
        self.lr_decay = lr_decay
        self.t = 0
        self.state = None

    def step(self, params: np.ndarray, grad: np.ndarray) -> np.ndarray:
        """Kembalikan parameter baru setelah satu langkah update."""
        if self.state is None:
            self.state = {"v": np.zeros_like(params), "m": np.zeros_like(params), "s": np.zeros_like(params)}
        self.t += 1
        lr = self.lr / (1.0 + self.lr_decay * self.t)
        if self.name == "gd":
            return params - lr * grad
        if self.name == "momentum":
            self.state["v"] = self.beta * self.state["v"] + grad
            return params - lr * self.state["v"]
        if self.name == "nesterov":
            self.state["v"] = self.beta * self.state["v"] + grad
            return params - lr * (grad + self.beta * self.state["v"])
        if self.name == "rmsprop":
            s = self.state["s"] = self.beta * self.state["s"] + (1 - self.beta) * grad ** 2
            return params - lr * grad / (np.sqrt(s) + self.eps)
        # adam
        m = self.state["m"] = self.beta1 * self.state["m"] + (1 - self.beta1) * grad
        s = self.state["s"] = self.beta2 * self.state["s"] + (1 - self.beta2) * grad ** 2
        m_hat = m / (1 - self.beta1 ** self.t)
        s_hat = s / (1 - self.beta2 ** self.t)
        return params - lr * m_hat / (np.sqrt(s_hat) + self.eps)
