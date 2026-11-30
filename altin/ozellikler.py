"""Modelin girdileri (ozellikler). 15 dakikalik mumlar icin tasarlandi.

Kural: her satir yalnizca o mumun KAPANISINA kadar bilinen veriyi kullanir.
Fiyat duzeyi yillar icinde 900'den 5600'e ciktigi icin butun uzakliklar
oynaklik (ATR) biriminde, getiriler de oynakliga gore olceklenmis verilir.
"""
import numpy as np
import pandas as pd

from . import ict, ict_kurallar
from .stratejiler import rsi

GUN = 92  # bir islem gunundeki 15 dakikalik mum sayisi (23 saat)


def hazirla(df: pd.DataFrame, gunluk: pd.DataFrame) -> pd.DataFrame:
    """df: 15 dk mumlar (db.mum_oku). gunluk: ict_kurallar.gunluk_tablo(saatlik)."""
    o, h, l, c = df["acilis"], df["yuksek"], df["dusuk"], df["kapanis"]
    c1 = c.shift(1)
    tr = pd.concat([h - l, (h - c1).abs(), (l - c1).abs()], axis=1).max(axis=1)
    atr = tr.rolling(GUN).mean()
    X = pd.DataFrame(index=df.index)

    # --- Getiri ve oynaklik
    for n in (1, 2, 4, 8, 16, 32, GUN, 5 * GUN):
        X[f"getiri_{n}"] = (c - c.shift(n)) / (atr * np.sqrt(n))
    X["oynaklik_kisa_uzun"] = tr.rolling(8).mean() / atr
    X["oynaklik_gun_hafta"] = atr / tr.rolling(5 * GUN).mean()
    X["mum_govde"] = (c - o) / tr.replace(0, np.nan)
    X["mum_ust_igne"] = (h - np.maximum(o, c)) / tr.replace(0, np.nan)
    X["mum_alt_igne"] = (np.minimum(o, c) - l) / tr.replace(0, np.nan)

    # --- Trend ve asiri alim/satim
    ema_gun = c.ewm(span=GUN, adjust=False).mean()
    ema_hafta = c.ewm(span=5 * GUN, adjust=False).mean()
    X["fiyat_ema_gun"] = (c - ema_gun) / atr
    X["ema_gun_hafta"] = (ema_gun - ema_hafta) / atr
    X["rsi_14"] = rsi(c, 14)
    X["rsi_56"] = rsi(c, 56)

    # --- Zaman (New York)
    ny = ict.ny_zaman(df)
    X["saat"] = ny.hour + ny.minute / 60
    X["haftanin_gunu"] = ny.dayofweek
    X["kill_zone"] = ((X["saat"] >= 8) & (X["saat"] < 12)).astype(int)

    # --- Gunun seviyeleri (hepsi o ana kadar bilinen degerler)
    gun = ict.islem_gunu(df)
    gun_dizi = gun.to_numpy()
    X["gun_acilisina"] = (c - o.groupby(gun_dizi).transform("first")) / atr
    X["gun_zirvesine"] = (c - h.groupby(gun_dizi).cummax()) / atr
    X["gun_dibine"] = (c - l.groupby(gun_dizi).cummin()) / atr
    # Midnight Open: NY gece yarisindaki acilis; bir sonraki gece yarisina kadar gecerli
    gece_yarisi = pd.Series(ny.normalize(), index=df.index)
    ilk_mum = gece_yarisi != gece_yarisi.shift(1)
    X["midnight_open_a"] = (c - o.where(ilk_mum).ffill()) / atr
    X["pdh_a"] = (c - gun.map(gunluk["pdh"])) / atr
    X["pdl_a"] = (c - gun.map(gunluk["pdl"])) / atr

    # --- Gunluk baglam (onceki gunlerden)
    kap = gunluk["kapanis"].shift(1)
    en_yuksek20 = gunluk["yuksek"].rolling(20).max().shift(1)
    en_dusuk20 = gunluk["dusuk"].rolling(20).min().shift(1)
    X["aralik20_konum"] = (c - gun.map(en_dusuk20)) / gun.map(en_yuksek20 - en_dusuk20)
    X["gunluk_trend20"] = gun.map((kap - gunluk["kapanis"].rolling(20).mean().shift(1)) / (gunluk["yuksek"] - gunluk["dusuk"]).rolling(20).mean().shift(1))
    X["onceki_gun_yonu"] = gun.map(gunluk["yon_onceki_gun"])
    X["dort_gun_modeli"] = gun.map(gunluk["yon_dort_gun"])
    X["onceki_gun_araligi"] = gun.map((gunluk["yuksek"] - gunluk["dusuk"]).shift(1)) / (atr * np.sqrt(GUN))

    # --- Kurstaki kavramlar
    sv = pd.DataFrame({"pdh": gun.map(gunluk["pdh"]), "pdl": gun.map(gunluk["pdl"])}, index=df.index)
    av = ict.likidite_avi(df, sv["pdh"], sv["pdl"])
    X["onceki_gun_avi_16"] = av.where(av != 0).ffill(limit=15).fillna(0)
    sw = ict.swingler(df, 2)
    swing_av = ict.likidite_avi(df, sw["son_zirve"].shift(1), sw["son_dip"].shift(1))
    X["swing_avi_8"] = swing_av.where(swing_av != 0).ffill(limit=7).fillna(0)
    X["swing_zirvesine"] = (c - sw["son_zirve"]) / atr
    X["swing_dibine"] = (c - sw["son_dip"]) / atr
    bosluk = ict.fvg(df)
    X["fvg_net_16"] = bosluk["yon"].rolling(16).sum()
    X["fvg_boyut"] = ((bosluk["ust"] - bosluk["alt"]) * bosluk["yon"]).fillna(0) / atr

    return X


def hedef(df: pd.DataFrame, ufuk: int) -> pd.Series:
    """Etiket: ufuk mum sonra kapanis bugunkunden yuksekse 1, degilse 0 (bilinmiyorsa NaN)."""
    ileri = df["kapanis"].shift(-ufuk)
    return (ileri > df["kapanis"]).astype(float).where(ileri.notna())
