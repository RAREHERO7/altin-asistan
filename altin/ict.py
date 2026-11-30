"""ICT / price action yapi taslari.

Buradaki her fonksiyon yalnizca O ANA KADAR bilinen veriyi kullanir; bir
seviye ya da desen, olustugu mumun kapanisindan once sinyal uretemez.
Stratejiler bu taslarin ustune kurulur.
"""
import numpy as np
import pandas as pd

NY = "America/New_York"

# Forex / spot altin gunu New York 17:00'de doner (gunluk mum orada kapanir).
GUN_DONUS_SAATI = 17


def ny_zaman(df: pd.DataFrame) -> pd.DatetimeIndex:
    return df.index.tz_convert(NY)


def islem_gunu(df: pd.DataFrame) -> pd.Series:
    """Her mumun ait oldugu islem gunu (NY 17:00 -> ertesi gun 17:00)."""
    kaydirilmis = ny_zaman(df) + pd.Timedelta(hours=24 - GUN_DONUS_SAATI)
    return pd.Series(kaydirilmis.date, index=df.index)


def onceki_gun_seviyeleri(df: pd.DataFrame) -> pd.DataFrame:
    """Her mum icin bir onceki islem gununun zirvesi (PDH) ve dibi (PDL)."""
    gun = islem_gunu(df)
    gunluk = df.groupby(gun).agg(zirve=("yuksek", "max"), dip=("dusuk", "min"))
    onceki = gunluk.shift(1)
    return pd.DataFrame(
        {"pdh": gun.map(onceki["zirve"]), "pdl": gun.map(onceki["dip"])},
        index=df.index,
    )


def saat_araliginda(df: pd.DataFrame, bas: int, bit: int) -> pd.Series:
    """Mum acilisi NY saatine gore [bas, bit) araligindaysa True."""
    saat = ny_zaman(df).hour
    return pd.Series((saat >= bas) & (saat < bit), index=df.index)


def swingler(df: pd.DataFrame, n: int = 2) -> pd.DataFrame:
    """Fraktal swing zirve/dip: her iki yaninda n mum daha dusuk/yuksek.

    Bir swing ancak n mum SONRA dogrulanir. Donen kolonlar dogrulama anina
    kaydirilmistir: 'son_zirve' / 'son_dip' o mumda bilinen en son swing
    seviyesidir.
    """
    y, d = df["yuksek"], df["dusuk"]
    pencere = 2 * n + 1
    zirve = y.rolling(pencere, center=True).max() == y
    dip = d.rolling(pencere, center=True).min() == d
    son_zirve = y.where(zirve).shift(n).ffill()
    son_dip = d.where(dip).shift(n).ffill()
    return pd.DataFrame(
        {
            "zirve_dogrulandi": zirve.shift(n, fill_value=False),
            "dip_dogrulandi": dip.shift(n, fill_value=False),
            "son_zirve": son_zirve,
            "son_dip": son_dip,
        },
        index=df.index,
    )


def fvg(df: pd.DataFrame) -> pd.DataFrame:
    """Fair value gap (uc mumluk fiyat boslugu), ucuncu mumun kapanisinda bilinir.

    Yukselis FVG: bu mumun dibi, iki onceki mumun zirvesinden yuksek.
    Dusus FVG:    bu mumun zirvesi, iki onceki mumun dibinden dusuk.
    'alt' ve 'ust' boslugun sinirlaridir; yon +1 / -1 / 0.
    """
    y2, d2 = df["yuksek"].shift(2), df["dusuk"].shift(2)
    yukselis = df["dusuk"] > y2
    dusus = df["yuksek"] < d2
    yon = np.where(yukselis, 1, np.where(dusus, -1, 0))
    alt = np.where(yukselis, y2, np.where(dusus, df["yuksek"], np.nan))
    ust = np.where(yukselis, df["dusuk"], np.where(dusus, d2, np.nan))
    return pd.DataFrame({"yon": yon, "alt": alt, "ust": ust}, index=df.index)


def likidite_avi(df: pd.DataFrame, ust_seviye: pd.Series, alt_seviye: pd.Series) -> pd.Series:
    """Seviyenin otesine igne atip geri kapanan mum (sweep).

    -1: ust seviyenin ustune cikip altinda kapandi (ustteki stoplar alindi)
    +1: alt seviyenin altina inip ustunde kapandi (alttaki stoplar alindi)
    """
    ust_av = (df["yuksek"] > ust_seviye) & (df["kapanis"] < ust_seviye)
    alt_av = (df["dusuk"] < alt_seviye) & (df["kapanis"] > alt_seviye)
    return pd.Series(np.where(ust_av, -1, np.where(alt_av, 1, 0)), index=df.index)
