"""Zarar-kes ve hedefli tek islem simulatoru.

Kotumser varsayimlar:
- Ayni mumda hem zarar-kes hem hedef gorulurse zarar-kes once sayilir.
- Mum zarar-kesin otesinde acilirsa (bosluk) acilis fiyatindan cikilir.
- Giriste ve cikista makasin yarisi odenir.
"""
import numpy as np


def simule(acilis, yuksek, dusuk, i_giris, yon, zarar_kes, hedef, i_son, makas):
    """i_giris mumunun acilisinda gir; en gec i_son mumunun acilisinda cik.

    Donus: (cikis_indeksi, R cinsinden sonuc, dolar/ons sonuc, cikis sebebi)
    R = kazanc / baslangictaki risk (giris - zarar_kes mesafesi).
    """
    giris = acilis[i_giris]
    risk = abs(giris - zarar_kes)
    cikis, sebep, j = None, "zaman", i_giris
    for j in range(i_giris, i_son):
        if yon == 1:
            if acilis[j] <= zarar_kes:
                cikis, sebep = acilis[j], "zarar-kes"
            elif dusuk[j] <= zarar_kes:
                cikis, sebep = zarar_kes, "zarar-kes"
            elif yuksek[j] >= hedef:
                cikis, sebep = hedef, "hedef"
        else:
            if acilis[j] >= zarar_kes:
                cikis, sebep = acilis[j], "zarar-kes"
            elif yuksek[j] >= zarar_kes:
                cikis, sebep = zarar_kes, "zarar-kes"
            elif dusuk[j] <= hedef:
                cikis, sebep = hedef, "hedef"
        if cikis is not None:
            break
    else:
        j = i_son
    if cikis is None:
        cikis = acilis[i_son]
    kazanc = yon * (cikis - giris) - makas
    return j, kazanc / risk, kazanc, sebep


def ozet(r_listesi, dolar_listesi):
    """Islem listesinden ozet istatistik. t: ortalama R'nin sifirdan uzakligi."""
    r = np.asarray(r_listesi, dtype=float)
    n = len(r)
    if n == 0:
        return {"n": 0}
    std = r.std(ddof=1) if n > 1 else 0.0
    kazanan = r[r > 0].sum()
    kaybeden = -r[r < 0].sum()
    return {
        "n": n,
        "kazanma": float((r > 0).mean()),
        "ort_r": float(r.mean()),
        "toplam_r": float(r.sum()),
        "t": float(r.mean() / (std / np.sqrt(n))) if std > 0 else 0.0,
        "kar_faktoru": float(kazanan / kaybeden) if kaybeden > 0 else float("inf"),
        "toplam_dolar": float(np.sum(dolar_listesi)),
    }
