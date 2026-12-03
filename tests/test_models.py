import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import metrics as M
from src.models import (
    C45DecisionTree,
    KNNClassifier,
    KNNRegressor,
    LinearRegression,
    LogisticRegression,
    NaiveBayes,
)

PLAY_TENNIS = pd.DataFrame(
    [
        ["sunny", "hot", "high", "false", "no"],
        ["sunny", "hot", "high", "true", "no"],
        ["overcast", "hot", "high", "false", "yes"],
        ["rainy", "mild", "high", "false", "yes"],
        ["rainy", "cool", "normal", "false", "yes"],
        ["rainy", "cool", "normal", "true", "no"],
        ["overcast", "cool", "normal", "true", "yes"],
        ["sunny", "mild", "high", "false", "no"],
        ["sunny", "cool", "normal", "false", "yes"],
        ["rainy", "mild", "normal", "false", "yes"],
        ["sunny", "mild", "normal", "true", "yes"],
        ["overcast", "mild", "high", "true", "yes"],
        ["overcast", "hot", "normal", "false", "yes"],
        ["rainy", "mild", "high", "true", "no"],
    ],
    columns=["outlook", "temp", "humidity", "windy", "play"],
)


def _toy(n=600, d=6, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, d))
    logits = X @ rng.normal(size=d) + 0.3
    y = (rng.random(n) < 1 / (1 + np.exp(-logits))).astype(int)
    return X, y


def test_metrics_match_sklearn():
    from sklearn import metrics as skm
    rng = np.random.default_rng(1)
    y = rng.integers(0, 2, 300)
    s = np.round(rng.random(300), 2)  # banyak nilai seri
    assert abs(M.roc_auc(y, s) - skm.roc_auc_score(y, s)) < 1e-12
    yp = (s > 0.5).astype(int)
    assert abs(M.f1(y, yp) - skm.f1_score(y, yp)) < 1e-12
    yr, pr = rng.normal(size=100), rng.normal(size=100)
    assert abs(M.r2(yr, pr) - skm.r2_score(yr, pr)) < 1e-12
    assert abs(M.rmse(yr, pr) - np.sqrt(skm.mean_squared_error(yr, pr))) < 1e-12


def test_c45_play_tennis_matches_slide():
    X, y = PLAY_TENNIS.drop(columns="play"), PLAY_TENNIS["play"]
    tree = C45DecisionTree(criterion="gain").fit(X, y)

    assert tree.feature_names_[tree.root_.feature] == "outlook"
    assert abs(tree.root_.gain - 0.2467) < 1e-3
    assert (tree.predict(X) == y.values).all()

    q = pd.DataFrame([["sunny", "cool", "high", "true"]], columns=X.columns)
    assert tree.predict(q)[0] == "no"


def test_c45_missing_value_weighting():
    X, y = PLAY_TENNIS.drop(columns="play").copy(), PLAY_TENNIS["play"]
    X.loc[0, "outlook"] = None
    tree = C45DecisionTree(criterion="gain").fit(X, y)

    assert tree.root_.gain < 0.2467
    q = pd.DataFrame([[None, "cool", "high", "true"]], columns=X.columns)
    p = tree.predict_proba(q)[0]
    assert abs(p.sum() - 1) < 1e-9 and 0 < p[0] < 1


def test_c45_numeric_threshold_slide_example():
    X = pd.DataFrame({"temp": [40, 48, 60, 72, 80, 90]})
    y = np.array(["no", "no", "yes", "yes", "yes", "no"])
    tree = C45DecisionTree(criterion="gain", max_depth=1).fit(X, y)
    assert tree.root_.threshold == 54.0


def test_c45_close_to_sklearn_entropy_tree():
    from sklearn.tree import DecisionTreeClassifier
    X, y = _toy(800, 5)
    ours = C45DecisionTree(criterion="gain", max_depth=4).fit(X[:600], y[:600])
    sk = DecisionTreeClassifier(
        criterion="entropy", max_depth=4, random_state=0
    ).fit(X[:600], y[:600])
    akurasi_kita = M.accuracy(y[600:], ours.predict(X[600:]))
    akurasi_sklearn = M.accuracy(y[600:], sk.predict(X[600:]))
    assert abs(akurasi_kita - akurasi_sklearn) < 0.03


def test_knn_matches_sklearn():
    from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
    X, y = _toy(400, 4)
    for metric in ["euclidean", "manhattan"]:
        for weights in ["uniform", "distance"]:
            ours = KNNClassifier(k=7, metric=metric, weights=weights).fit(X[:300], y[:300])
            sk = KNeighborsClassifier(7, metric=metric, weights=weights).fit(X[:300], y[:300])
            assert np.allclose(ours.predict_proba(X[300:]), sk.predict_proba(X[300:]))
    r = X[:, 0] * 2 + X[:, 1]
    ours = KNNRegressor(k=5, weights="distance").fit(X[:300], r[:300])
    sk = KNeighborsRegressor(5, weights="distance").fit(X[:300], r[:300])
    assert np.allclose(ours.predict(X[300:]), sk.predict(X[300:]))


def test_naive_bayes_play_tennis_slide():
    X, y = PLAY_TENNIS.drop(columns="play"), PLAY_TENNIS["play"]
    nb = NaiveBayes(categorical_features="all", alpha=0.0).fit(X, y)
    q = pd.DataFrame([["sunny", "cool", "high", "true"]], columns=X.columns)

    skor = np.exp(nb._joint_log_likelihood(q)[0])
    no = list(nb.classes_).index("no")
    yes = list(nb.classes_).index("yes")
    skor_yes = (9 / 14) * (2 / 9) * (3 / 9) * (3 / 9) * (3 / 9)
    skor_no = (5 / 14) * (3 / 5) * (1 / 5) * (4 / 5) * (3 / 5)

    assert np.isclose(skor[yes], skor_yes)
    assert np.isclose(skor[no], skor_no)
    assert np.isclose(nb.predict_proba(q)[0, no], skor_no / (skor_yes + skor_no))
    assert nb.predict(q)[0] == "no"


def test_naive_bayes_laplace():
    X = np.array([["a"], ["a"], ["b"], ["b"]])
    y = np.array([0, 0, 1, 1])
    nb = NaiveBayes(categorical_features="all", alpha=1.0).fit(X, y)

    assert np.allclose(nb.predict_proba([["a"]])[0], [0.75, 0.25])


def test_naive_bayes_missing_value():
    X = np.array([
        ["sunny", "hot"],
        ["sunny", None],
        ["rainy", "hot"],
        ["rainy", "cool"],
    ], dtype=object)
    y = np.array(["yes", "yes", "no", "no"])
    nb = NaiveBayes(categorical_features="all", alpha=1.0).fit(X, y)

    q = np.array([["sunny", None], [None, None]], dtype=object)
    p = nb.predict_proba(q)
    yes = list(nb.classes_).index("yes")

    assert np.isclose(p[0, yes], 0.75)
    assert np.allclose(p[1], [0.5, 0.5])
    assert np.allclose(p.sum(axis=1), 1.0)


def test_gaussian_nb_matches_sklearn():
    from sklearn.naive_bayes import GaussianNB
    X, y = _toy(500, 5)
    ours = NaiveBayes(categorical_features=[]).fit(X, y)
    sk = GaussianNB().fit(X, y)
    assert np.allclose(
        ours.predict_proba(X), sk.predict_proba(X), atol=1e-6
    )


def test_logreg_close_to_sklearn():
    from sklearn.linear_model import LogisticRegression as SkLR
    X, y = _toy(800, 5)
    n = len(y)
    for C in [0.1, 1.0]:
        ours = LogisticRegression(penalty="l2", alpha=1 / (C * n), lr=0.5, epochs=3000, tol=1e-12).fit(X, y)
        sk = SkLR(C=C, max_iter=5000).fit(X, y)
        assert np.allclose(ours.coef_, sk.coef_[0], atol=2e-3), (ours.coef_, sk.coef_)
    for pen in ["l1", "elasticnet"]:
        m = LogisticRegression(penalty=pen, alpha=0.01, lr=0.1, epochs=500).fit(X, y)
        assert M.roc_auc(y, m.predict_proba(X)[:, 1]) > 0.75


def test_linreg_gd_matches_normal_and_sklearn():
    from sklearn.linear_model import Lasso, LinearRegression as SkLin, Ridge
    rng = np.random.default_rng(3)
    X = rng.normal(size=(500, 6))
    y = X @ np.array([3, -2, 0, 0, 1, 0.5]) + 4 + rng.normal(scale=0.5, size=500)
    n = len(y)
    gd = LinearRegression(solver="gd", lr=0.1, epochs=5000, tol=1e-14).fit(X, y)
    ne = LinearRegression(solver="normal").fit(X, y)
    sk = SkLin().fit(X, y)
    assert np.allclose(gd.coef_, sk.coef_, atol=1e-4) and np.allclose(ne.coef_, sk.coef_, atol=1e-8)
    ridge = LinearRegression(solver="normal", penalty="l2", alpha=10 / n).fit(X, y)
    assert np.allclose(ridge.coef_, Ridge(alpha=10).fit(X, y).coef_, atol=1e-8)
    lasso = LinearRegression(solver="gd", penalty="l1", alpha=0.1, lr=0.05, epochs=5000).fit(X, y)
    assert np.allclose(lasso.coef_, Lasso(alpha=0.1).fit(X, y).coef_, atol=2e-2)


def test_save_and_load():
    import tempfile
    X, y = _toy(200, 3)
    m = LogisticRegression(epochs=50).fit(X, y)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "lr.pkl"
        m.save(path)
        m2 = LogisticRegression.load(path)
        assert np.allclose(m.predict_proba(X), m2.predict_proba(X))


def test_logreg_sga_matches_slide_example():
    X = np.array([[62, 58], [52, 41]], float)
    y = np.array([1, 0])
    m = LogisticRegression(lr=0.1, epochs=1, batch_size=1, optimizer="gd", tol=0, random_state=0).fit(X, y)
    assert np.allclose(m.theta_, [-0.05, -2.1, -1.2], atol=1e-6), m.theta_
    assert M.accuracy(y, m.predict(X)) == 0.5


def test_linreg_matches_slide_cov_var_formula():
    rng = np.random.default_rng(0)
    x = rng.uniform(1, 8, 200)
    y = 125 + 39 * x + rng.normal(0, 20, 200)
    b1 = np.cov(x, y, ddof=1)[0, 1] / np.var(x, ddof=1)
    b0 = y.mean() - b1 * x.mean()
    m = LinearRegression(solver="normal").fit(x[:, None], y)
    assert abs(m.coef_[0] - b1) < 1e-8 and abs(m.intercept_ - b0) < 1e-8


def test_c45_reduced_error_and_rule_post_pruning():
    X, y = _toy(900, 5, seed=4)
    tr, va, te = slice(0, 500), slice(500, 700), slice(700, 900)
    full = C45DecisionTree(criterion="gain_ratio").fit(X[tr], y[tr])
    err_full = 1 - M.accuracy(y[va], full.predict(X[va]))
    rep = C45DecisionTree(criterion="gain_ratio").fit(X[tr], y[tr]).prune_reduced_error(X[va], y[va])
    # REP greedy: pohon tidak membesar dan error validasi tidak naik
    assert rep.get_n_leaves() <= full.get_n_leaves()
    assert 1 - M.accuracy(y[va], rep.predict(X[va])) <= err_full + 1e-12
    rules = C45DecisionTree(criterion="gain_ratio").fit(X[tr], y[tr])
    n_rules_before = len(rules.to_rules())
    assert n_rules_before == rules.get_n_leaves()          # satu aturan per jalur akar -> daun
    rules.prune_rules(X[va], y[va])
    assert all(len(r["conds"]) <= rules.get_depth() for r in rules.rules_)
    p = rules.predict_proba_rules(X[te])
    assert np.allclose(p.sum(1), 1) and M.accuracy(y[te], p.argmax(1)) > 0.6


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"OK  {t.__name__}")
    print(f"\nSemua {len(tests)} test lulus.")


def test_rank_average_dan_blend():
    rng = np.random.default_rng(3)
    y = rng.integers(0, 2, 400)
    a = y + rng.normal(scale=1.0, size=400)
    b = y + rng.normal(scale=1.0, size=400)
    r = M.rank_average([a, b])
    assert r.min() >= 0 and r.max() <= 1
    assert M.roc_auc(y, r) >= min(M.roc_auc(y, a), M.roc_auc(y, b))
    w, auc = M.best_blend_weight(y, a, b)
    assert 0 <= w <= 1 and auc >= M.roc_auc(y, r) - 1e-12


def test_optimizer_baru_menurunkan_loss():
    from src.models import Optimizer
    for name in ("nesterov", "rmsprop"):
        opt, theta = Optimizer(name, lr=0.05), np.array([3.0, -2.0])
        for _ in range(300):
            theta = opt.step(theta, 2 * theta)       # gradien dari f = ||theta||^2
        assert np.linalg.norm(theta) < 0.5, name


def test_logreg_early_stopping():
    X, y = _toy(n=80, d=40, seed=5)            # fitur banyak, data sedikit -> mudah overfit
    full = LogisticRegression(lr=0.5, epochs=500, tol=0).fit(X, y)
    es = LogisticRegression(lr=0.5, epochs=500, tol=0, validation_fraction=0.3, n_iter_no_change=5).fit(X, y)
    assert es.n_epochs_ < full.n_epochs_
    assert es.predict_proba(X).shape == (len(X), 2)


def test_knn_nca_dan_default_tidak_berubah():
    X, y = _toy(n=300, d=5)
    base = KNNClassifier(k=15, metric="manhattan", feature_weighting="auc").fit(X, y)
    nca = KNNClassifier(k=15, metric="manhattan", feature_weighting="nca", nca_steps=5, nca_samples=150).fit(X, y)
    assert (nca.feature_weights_ > 0).all() and nca.feature_weights_.shape == (5,)
    assert nca.nca_history_[-1] >= nca.nca_history_[0] - 1e-9
    assert M.roc_auc(y, nca.predict_proba(X)[:, 1]) > 0.6
    assert base.predict_proba(X).shape == (300, 2)


def test_linreg_elasticnet_ujung_ratio_sama_dengan_l1_dan_l2():
    X, _ = _toy(d=8)
    y = X @ np.arange(1, 9) + np.random.default_rng(0).normal(size=len(X))
    kw = dict(solver="gd", optimizer="adam", lr=0.05, epochs=800, tol=0, alpha=0.1)
    l1 = LinearRegression(penalty="l1", **kw).fit(X, y)
    l2 = LinearRegression(penalty="l2", **kw).fit(X, y)
    assert np.allclose(LinearRegression(penalty="elasticnet", l1_ratio=1.0, **kw).fit(X, y).coef_, l1.coef_)
    assert np.allclose(LinearRegression(penalty="elasticnet", l1_ratio=0.0, **kw).fit(X, y).coef_, l2.coef_)
    try:
        LinearRegression(solver="normal", penalty="elasticnet", alpha=0.1).fit(X, y)
        assert False
    except ValueError:
        pass


def test_naive_bayes_alpha_per_feature():
    X = PLAY_TENNIS.drop(columns="play")
    y = PLAY_TENNIS["play"].to_numpy()
    p_all = NaiveBayes(alpha=1.0).fit(X, y).predict_proba(X)
    p_same = NaiveBayes(alpha=1.0, alpha_per_feature={"outlook": 1.0}).fit(X, y).predict_proba(X)
    p_diff = NaiveBayes(alpha=1.0, alpha_per_feature={"outlook": 5.0}).fit(X, y).predict_proba(X)
    assert np.allclose(p_all, p_same) and not np.allclose(p_all, p_diff)


def test_yeo_johnson_mengurangi_kemencengan():
    from src.preprocessing import YeoJohnsonTransformer
    x = np.random.default_rng(0).lognormal(size=(500, 1))
    x[3, 0] = np.nan
    z = YeoJohnsonTransformer().fit(x).transform(x)
    skew = lambda v: np.nanmean(((v - np.nanmean(v)) / np.nanstd(v)) ** 3)
    assert abs(skew(z)) < abs(skew(x)) and np.isnan(z[3, 0])


def test_linreg_huber_lebih_tahan_outlier():
    X, _ = _toy(d=4)
    true = np.array([2.0, -1.0, 0.5, 3.0])
    y = X @ true + np.random.default_rng(1).normal(scale=0.1, size=len(X))
    y_out = y.copy()
    y_out[:15] += 60                                           # outlier besar
    kw = dict(solver="gd", optimizer="adam", lr=0.05, epochs=1500, tol=0)
    sq = LinearRegression(**kw).fit(X, y_out)
    hu = LinearRegression(loss_type="huber", huber_delta=1.0, **kw).fit(X, y_out)
    assert np.linalg.norm(hu.coef_ - true) < np.linalg.norm(sq.coef_ - true)
    try:
        LinearRegression(solver="normal", loss_type="huber").fit(X, y)
        assert False
    except ValueError:
        pass


def test_knn_loo_tidak_memakai_diri_sendiri():
    X, y = _toy(n=200, d=4)
    m = KNNClassifier(k=9, metric="manhattan", weights="distance").fit(X, y)
    loo = m.loo_predict_proba()
    assert loo.shape == (200, 2) and np.allclose(loo.sum(1), 1)
    manual = KNNClassifier(k=9, metric="manhattan", weights="distance").fit(X[1:], y[1:]).predict_proba(X[:1])
    assert np.allclose(loo[0], manual[0])


def test_brier_dan_ece():
    y = np.array([0, 0, 1, 1])
    assert M.brier_score(y, y) == 0.0
    assert abs(M.brier_score(y, np.full(4, 0.5)) - 0.25) < 1e-12
    assert M.expected_calibration_error(y, y.astype(float)) == 0.0
    assert M.expected_calibration_error(y, np.full(4, 0.9)) > 0.3
