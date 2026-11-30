"""Modelin hafif kopyasi: karar agaclari duz dizilere dokulur, tahmin yalnizca numpy ile yapilir.

Egitim scikit-learn ile yapilir (model_kaydet.py); canli dongu ise bu dosyayi
kullanir. Boylece canli tarafta agir kutuphane gerekmez ve kutuphane surumu
degisse de kaydedilmis model ayni sonucu verir.
"""
import json

import numpy as np

from .config import MODEL_DIR

AD = "model_15m_u16"


def agaclari_disari_aktar(sk_model, dosya) -> None:
    """Egitilmis HistGradientBoostingClassifier'i (iki sinifli) duz dizilere cevirip kaydeder."""
    dugumler = [agac[0].nodes for agac in sk_model._predictors]
    if any(d["is_categorical"].any() for d in dugumler):
        raise ValueError("Kategorik bolme desteklenmiyor.")
    hepsi = np.concatenate(dugumler)
    np.savez_compressed(
        dosya,
        taban=np.float64(sk_model._baseline_prediction.ravel()[0]),
        baslangic=np.cumsum([0] + [len(d) for d in dugumler[:-1]]).astype(np.int64),
        deger=hepsi["value"].astype(np.float64),
        ozellik=hepsi["feature_idx"].astype(np.int64),
        esik=hepsi["num_threshold"].astype(np.float64),
        eksik_sola=hepsi["missing_go_to_left"].astype(bool),
        sol=hepsi["left"].astype(np.int64),
        sag=hepsi["right"].astype(np.int64),
        yaprak=hepsi["is_leaf"].astype(bool),
    )


class AgacModeli:
    def __init__(self, dosya):
        with np.load(dosya) as z:
            self.d = {k: z[k] for k in z.files}

    def olasilik(self, X: np.ndarray) -> np.ndarray:
        """X: (satir, ozellik) ondalik dizi, bos degerler NaN. Donus: 'yukari' olasiligi (0-1)."""
        d = self.d
        X = np.asarray(X, dtype=np.float64)
        satir = np.arange(len(X))
        ham = np.full(len(X), float(d["taban"]))
        for bas in d["baslangic"]:
            dugum = np.full(len(X), bas)
            while True:
                yaprak = d["yaprak"][dugum]
                if yaprak.all():
                    break
                x = X[satir, d["ozellik"][dugum]]
                sola = np.where(np.isnan(x), d["eksik_sola"][dugum], x <= d["esik"][dugum])
                dugum = np.where(yaprak, dugum, bas + np.where(sola, d["sol"][dugum], d["sag"][dugum]))
            ham += d["deger"][dugum]
        return 1.0 / (1.0 + np.exp(-ham))


def yukle():
    """Donus: (AgacModeli, ayarlar sozlugu: esikler, ozellik sirasi, ufuk ...)."""
    ayar = json.loads((MODEL_DIR / f"{AD}.json").read_text(encoding="utf-8"))
    return AgacModeli(MODEL_DIR / f"{AD}_agaclar.npz"), ayar
