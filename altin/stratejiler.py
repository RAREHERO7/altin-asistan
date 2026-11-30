"""Kiyas (baseline) stratejileri. Parametreler ders kitabi degerleridir,
veriye gore ayarlanmamistir. Ogrenen modelin gecmesi gereken cita bunlardir."""
import numpy as np
import pandas as pd


def al_tut(df):
    return pd.Series(1.0, index=df.index)


def ema_kesisim(df, hizli=20, yavas=100, sadece_al=False):
    """Trend takibi: hizli ortalama yavasin ustundeyse AL, altindaysa SAT."""
    h = df["kapanis"].ewm(span=hizli, adjust=False).mean()
    y = df["kapanis"].ewm(span=yavas, adjust=False).mean()
    s = np.sign(h - y)
    s.iloc[:yavas] = 0
    return s.clip(lower=0) if sadece_al else s


def kanal_kirilimi(df, n=48):
    """Donchian: son n mumun zirvesi kirilirsa AL, dibi kirilirsa SAT; arada pozisyonu koru."""
    zirve = df["yuksek"].rolling(n).max().shift(1)
    dip = df["dusuk"].rolling(n).min().shift(1)
    s = pd.Series(np.nan, index=df.index)
    s[df["kapanis"] > zirve] = 1.0
    s[df["kapanis"] < dip] = -1.0
    return s.ffill().fillna(0.0)


def rsi(kapanis, n=14):
    fark = kapanis.diff()
    kazanc = fark.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    kayip = (-fark.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + kazanc / kayip)


def rsi_donus(df, n=14, alt=30, ust=70, cikis=50):
    """Ortalamaya donus: asiri satimda AL, asiri alimda SAT, RSI 50'ye donunce kapat."""
    r = rsi(df["kapanis"], n).to_numpy()
    s = np.zeros(len(r))
    poz = 0.0
    for i, v in enumerate(r):
        if np.isnan(v):
            continue
        if poz == 0:
            if v < alt:
                poz = 1.0
            elif v > ust:
                poz = -1.0
        elif (poz == 1 and v >= cikis) or (poz == -1 and v <= cikis):
            poz = 0.0
        s[i] = poz
    return pd.Series(s, index=df.index)


HEPSI = {
    "Al ve tut": al_tut,
    "EMA 20/100 (al+sat)": ema_kesisim,
    "EMA 20/100 (yalniz al)": lambda df: ema_kesisim(df, sadece_al=True),
    "Kanal kirilimi 48": kanal_kirilimi,
    "RSI donus 30/70": rsi_donus,
}
