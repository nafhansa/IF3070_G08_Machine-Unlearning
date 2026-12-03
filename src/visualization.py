from collections import deque
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


def plot_naive_bayes_graph(
    nb,
    feature_names,
    top_k=20,
    path=None,
):
    if not hasattr(nb, "classes_"):
        raise ValueError("Model harus di-fit sebelum membuat graf")

    feature_names = list(feature_names)

    if len(feature_names) != nb.n_features_in_:
        raise ValueError("Jumlah nama fitur tidak sesuai dengan model")

    if not isinstance(top_k, (int, np.integer)) or top_k < 1:
        raise ValueError("top_k harus berupa integer positif")

    n_show = min(top_k, len(feature_names))
    names = feature_names[:n_show]

    fig, ax = plt.subplots(figsize=(12, 9))

    # Fitur diletakkan melingkar di sekitar node kelas.
    angles = np.linspace(
        0,
        2 * np.pi,
        n_show,
        endpoint=False,
    )

    for i, name in enumerate(names):
        x = 3 * np.cos(angles[i])
        y = 3 * np.sin(angles[i])

        ax.annotate(
            "",
            xy=(x, y),
            xytext=(0, 0),
            arrowprops={
                "arrowstyle": "->",
                "color": "gray",
                "shrinkA": 30,
                "shrinkB": 30,
            },
        )

        ax.text(
            x,
            y,
            str(name),
            ha="center",
            va="center",
            bbox={
                "boxstyle": "round,pad=0.5",
                "facecolor": "lightblue",
                "edgecolor": "gray",
            },
        )

    ax.text(
        0,
        0,
        "Kelas",
        ha="center",
        va="center",
        bbox={
            "boxstyle": "round,pad=0.7",
            "facecolor": "salmon",
            "edgecolor": "gray",
        },
    )

    title = "Struktur Naive Bayes"
    if n_show < len(feature_names):
        title += f" ({n_show} fitur pertama)"

    ax.set_title(title)
    ax.set_xlim(-4.5, 4.5)
    ax.set_ylim(-4, 4)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.tight_layout()

    if path is not None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=200, bbox_inches="tight")

    return fig


# Bonus DTL
def plot_tree(tree, top_n: int = 15, path=None, figsize=(18, 9)):
    """
    Gambar pohon C4.5. Hanya `top_n` simpul pertama (urutan BFS dari akar) yang digambar;
    anak dari simpul ke-N ke atas diringkas menjadi "...". Warna daun: merah = phishing, hijau = legit.
    """
    root = tree.root_
    order, q = [], deque([root])
    while q and len(order) < top_n:
        n = q.popleft()
        order.append(n)
        q.extend(n.children)
    shown = {id(n) for n in order}
    # posisi: x berdasarkan urutan daun dalam subtree yang ditampilkan, y = -depth
    pos, counter = {}, [0]

    def layout(n):
        kids = [c for c in n.children if id(c) in shown]
        if not kids:
            pos[id(n)] = (counter[0], -n.depth)
            counter[0] += 1
        else:
            for c in kids:
                layout(c)
            xs = [pos[id(c)][0] for c in kids]
            pos[id(n)] = (np.mean(xs), -n.depth)

    layout(root)
    fig, ax = plt.subplots(figsize=figsize)
    for n in order:
        x, y = pos[id(n)]
        for b, c in enumerate(n.children):
            if id(c) in shown:
                cx, cy = pos[id(c)]
                ax.plot([x, cx], [y, cy], color="#999", lw=1, zorder=1)
                ax.text((x + cx) / 2, (y + cy) / 2, tree.branch_label(n, b).split(" ", 1)[1], fontsize=7,
                        ha="center", va="center", bbox=dict(fc="white", ec="none", alpha=0.8))
        p = tree._leaf_proba(n)
        if n.is_leaf or not any(id(c) in shown for c in n.children):
            label = f"{'phishing' if p.argmax() == 1 else 'legit'}\np={p.max():.2f}\nn={n.n_weight:.0f}"
            if not n.is_leaf:
                label = "...\n" + label
            color = "#f4a6a6" if p.argmax() == 1 else "#a6e3b0"
        else:
            label = f"{tree.feature_names_[n.feature]}\nn={n.n_weight:.0f}"
            color = "#cfe0fc"
        ax.text(x, y, label, ha="center", va="center", fontsize=8, zorder=2,
                bbox=dict(boxstyle="round,pad=0.4", fc=color, ec="#555"))
    ax.set_title(f"Pohon C4.5 (top-{top_n} simpul, kedalaman total {tree.get_depth()}, {tree.get_n_leaves()} daun)")
    ax.axis("off")
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=150)
    return fig


# Bonus Logistic Regression: video kontur
def make_logreg_contour_video(model, x, y, path, n_frames: int = 120, fps: int = 20, grid: int = 120):
    """
    Buat video (mp4 jika ffmpeg tersedia, kalau tidak gif) berisi:
    - kontur fungsi log-loss J(theta0, theta1) untuk model 1 fitur (y_hat = theta0 + theta1 * x)
    - lintasan parameter (theta0, theta1) yang dicatat selama training (model.history_)
    `model` harus dilatih dengan record_history=True pada data 1 fitur (x, y).
    """
    from matplotlib import animation

    H = np.array(model.history_)
    t0, t1 = H[:, 0], H[:, 1]
    pad0, pad1 = (t0.max() - t0.min()) * 0.4 + 0.5, (t1.max() - t1.min()) * 0.4 + 0.5
    g0 = np.linspace(t0.min() - pad0, t0.max() + pad0, grid)
    g1 = np.linspace(t1.min() - pad1, t1.max() + pad1, grid)
    A, B = np.meshgrid(g0, g1)
    Z = np.zeros_like(A)
    xv, yv = np.asarray(x, float).ravel(), np.asarray(y, float).ravel()
    for i in range(grid):
        z = A[i][:, None] + B[i][:, None] * xv[None, :]
        p = np.clip(1 / (1 + np.exp(-z)), 1e-12, 1 - 1e-12)
        Z[i] = -(yv * np.log(p) + (1 - yv) * np.log(1 - p)).mean(1)
    fig, ax = plt.subplots(figsize=(7, 6))
    cs = ax.contour(A, B, Z, levels=30, cmap="viridis")
    ax.clabel(cs, inline=True, fontsize=7, fmt="%.2f")
    ax.set_xlabel(r"$\theta_0$ (bias)")
    ax.set_ylabel(r"$\theta_1$")
    (line,) = ax.plot([], [], "r.-", lw=1.5, ms=3)
    title = ax.set_title("")
    steps = np.unique(np.linspace(0, len(H) - 1, n_frames).astype(int))

    def update(k):
        s = steps[k]
        line.set_data(t0[: s + 1], t1[: s + 1])
        p = np.clip(1 / (1 + np.exp(-(t0[s] + t1[s] * xv))), 1e-12, 1 - 1e-12)
        loss = -(yv * np.log(p) + (1 - yv) * np.log(1 - p)).mean()
        title.set_text(f"Lintasan gradient descent - update ke-{s}, log-loss={loss:.4f}")
        return line, title

    anim = animation.FuncAnimation(fig, update, frames=len(steps), blit=False)
    path = Path(path)
    try:
        anim.save(path, writer=animation.FFMpegWriter(fps=fps))
    except Exception:
        path = path.with_suffix(".gif")
        anim.save(path, writer=animation.PillowWriter(fps=fps))
    plt.close(fig)
    return path


# Regresi
def plot_pred_vs_actual(y_true, preds: dict, path=None):
    """preds: {'nama model': prediksi}. Garis merah = prediksi sempurna."""
    fig, axes = plt.subplots(1, len(preds), figsize=(5 * len(preds), 4.5), squeeze=False)
    lo, hi = np.min(y_true) - 1, np.max(y_true) + 1
    for ax, (name, p) in zip(axes[0], preds.items()):
        ax.scatter(y_true, p, s=4, alpha=0.4)
        ax.plot([lo, hi], [lo, hi], "r--", lw=1)
        ax.set_title(name)
        ax.set_xlabel("rating asli")
        ax.set_ylabel("prediksi")
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    return fig


def plot_residuals(y_true, preds: dict, path=None):
    """Residual (asli - prediksi) terhadap prediksi; pola acak di sekitar 0 = model sudah pas."""
    fig, axes = plt.subplots(1, len(preds), figsize=(5 * len(preds), 4.5), squeeze=False)
    for ax, (name, p) in zip(axes[0], preds.items()):
        ax.scatter(p, np.asarray(y_true) - p, s=4, alpha=0.4)
        ax.axhline(0, color="r", ls="--", lw=1)
        ax.set_title(name)
        ax.set_xlabel("prediksi")
        ax.set_ylabel("residual")
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    return fig


def plot_feature_weights(names, weights: dict, top_n: int = 15, path=None):
    """weights: {'AUC': w1, 'NCA': w2}. Tiap vektor dinormalkan ke jumlah 1, urut dari bobot terbesar metode pertama."""
    names = np.asarray(names)
    mats = {k: np.asarray(v, float) / np.sum(v) for k, v in weights.items()}
    first = next(iter(mats.values()))
    top = np.argsort(first)[::-1][:top_n][::-1]
    fig, ax = plt.subplots(figsize=(8, 0.35 * top_n + 1.5))
    h = 0.8 / len(mats)
    for i, (label, w) in enumerate(mats.items()):
        ax.barh(np.arange(len(top)) + i * h, w[top], height=h, label=label)
    ax.set_yticks(np.arange(len(top)) + 0.4 - h / 2)
    ax.set_yticklabels(names[top])
    ax.set_xlabel("bobot relatif")
    ax.legend()
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    return fig


def plot_reliability(y_true, probs: dict, n_bins: int = 10, path=None):
    """Diagram reliabilitas: titik di garis putus-putus = probabilitas terkalibrasi."""
    y = np.asarray(y_true, float)
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot([0, 1], [0, 1], "k--", lw=1, label="sempurna")
    for name, p in probs.items():
        p = np.asarray(p, float)
        bins = np.minimum((p * n_bins).astype(int), n_bins - 1)
        xs = [p[bins == b].mean() for b in range(n_bins) if (bins == b).any()]
        ys = [y[bins == b].mean() for b in range(n_bins) if (bins == b).any()]
        ax.plot(xs, ys, marker="o", label=name)
    ax.set_xlabel("peluang prediksi")
    ax.set_ylabel("frekuensi positif")
    ax.legend()
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    return fig
