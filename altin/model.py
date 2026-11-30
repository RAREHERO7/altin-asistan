"""Ogrenen model: yil yil ileriye donuk (walk-forward) egitim ve sinama.

Her sinama yili icin model YALNIZCA o yildan onceki veriyle egitilir, sonra
hic gormedigi o yili tahmin eder. Raporlanan butun sonuclar bu gorulmemis
yillardan gelir.

Islem esikleri de gorulmemis veriden secilir: egitim doneminin son %15'i
modele gosterilmez, tahminlerin o dilimdeki dagilimindan esik cikarilir.
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

PARAMETRELER = dict(
    max_iter=150, learning_rate=0.05, max_depth=6, min_samples_leaf=500,
    l2_regularization=1.0, early_stopping=False, random_state=0,
)
KALIBRASYON_ORANI = 0.15
KUYRUKLAR = (0.20, 0.10, 0.05)  # tahminlerin en uctaki bu kadarinda islem


def ileriye_donuk(X: pd.DataFrame, y: pd.Series, ufuk: int, ilk_test_yili: int, bildir=print):
    """Donus: (gorulmemis yillarin olasilik tahminleri, yil -> kuyruk -> (alt, ust) esikleri, son model)."""
    yil = X.index.year.to_numpy()
    etiketli = y.notna().to_numpy()
    tahmin = pd.Series(np.nan, index=X.index)
    esikler, model = {}, None
    for test_yili in range(ilk_test_yili, yil.max() + 1):
        egitim = np.flatnonzero((yil < test_yili) & etiketli)[:-ufuk]  # son etiketler test yilina tasar
        n_kal = int(len(egitim) * KALIBRASYON_ORANI)
        ogren, kalibre = egitim[: -n_kal - ufuk], egitim[-n_kal:]
        test = np.flatnonzero(yil == test_yili)
        if len(test) == 0:
            continue
        model = HistGradientBoostingClassifier(**PARAMETRELER).fit(X.iloc[ogren], y.iloc[ogren])
        p_kal = model.predict_proba(X.iloc[kalibre])[:, 1]
        tahmin.iloc[test] = model.predict_proba(X.iloc[test])[:, 1]
        esikler[test_yili] = {q: (np.quantile(p_kal, q), np.quantile(p_kal, 1 - q)) for q in KUYRUKLAR}
        bildir(f"  {test_yili}: {len(ogren):,} mumla egitildi, {len(test):,} mum tahmin edildi")
    return tahmin, esikler, model


def sinyal(tahmin: pd.Series, esikler: dict, kuyruk: float, ufuk: int) -> pd.Series:
    """Olasilik uctaysa +1 / -1; pozisyon 'ufuk' mum tutulur, yeni uc sinyal eskisinin yerine gecer."""
    yil = tahmin.index.year
    alt = pd.Series(yil.map({y: e[kuyruk][0] for y, e in esikler.items()}), index=tahmin.index)
    ust = pd.Series(yil.map({y: e[kuyruk][1] for y, e in esikler.items()}), index=tahmin.index)
    ham = pd.Series(np.where(tahmin >= ust, 1.0, np.where(tahmin <= alt, -1.0, np.nan)), index=tahmin.index)
    return ham.ffill(limit=ufuk - 1).fillna(0.0)
