"""Uzun spot altin gecmisi: HistData.com'un ucretsiz 1 dakikalik XAU/USD verisi.

Gecmis yillar yil yil, icinde bulunulan yil ay ay gelir. Indirilen arsivler
ARSIV klasorunde saklanir ve tekrar indirilmez (son iki ay haric).

SAAT: Kaynak, zamanlarin sabit EST (UTC-5) oldugunu soyler; veri bunu
dogrulamiyor - yaz aylarinda bir saat kayiyor. Bu yuzden fark varsayilmaz,
piyasanin acilis saatinden hafta hafta olculur (mt5_veri.haftalik_saat_farki).
"""
import io
import os
import re
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import mt5_veri
from .config import ROOT

SAYFA = "https://www.histdata.com/download-free-forex-historical-data/?/ascii/1-minute-bar-quotes/xauusd"
ARSIV = Path(os.environ.get("ALTIN_ARSIV") or ROOT / "veri" / "histdata")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
ILK_YIL = 2009


def indir(yil: int, ay: int | None = None) -> bytes | None:
    sayfa_url = f"{SAYFA}/{yil}" + (f"/{ay}" if ay else "")
    with urllib.request.urlopen(urllib.request.Request(sayfa_url, headers=UA), timeout=60) as r:
        html = r.read().decode("utf-8", "replace")
    m = re.search(r'name="tk" id="tk" value="([^"]+)"', html)
    if not m:
        return None
    form = urllib.parse.urlencode(
        {"tk": m.group(1), "date": yil, "datemonth": f"{yil}{ay:02d}" if ay else yil,
         "platform": "ASCII", "timeframe": "M1", "fxpair": "XAUUSD"}
    ).encode()
    istek = urllib.request.Request("https://www.histdata.com/get.php", data=form, headers={**UA, "Referer": sayfa_url})
    with urllib.request.urlopen(istek, timeout=300) as r:
        govde = r.read()
    return govde if govde[:2] == b"PK" else None


def arsivleri_guncelle(kayit=print) -> int:
    """Eksik arsivleri indirir. Donus: klasordeki arsiv sayisi."""
    ARSIV.mkdir(parents=True, exist_ok=True)
    simdi = datetime.now(timezone.utc)
    istenen = [(y, None) for y in range(ILK_YIL, simdi.year)] + [(simdi.year, a) for a in range(1, simdi.month + 1)]
    for yil, ay in istenen:
        dosya = ARSIV / (f"XAUUSD_M1_{yil}{ay:02d}.zip" if ay else f"XAUUSD_M1_{yil}.zip")
        son_iki_ay = ay is not None and ay >= simdi.month - 1
        if dosya.exists() and not son_iki_ay:
            continue
        try:
            veri = indir(yil, ay)
        except Exception as e:
            kayit(f"  {dosya.name}: indirilemedi ({type(e).__name__})")
            continue
        if veri is None:
            kayit(f"  {dosya.name}: kaynakta yok")
            continue
        dosya.write_bytes(veri)
        kayit(f"  {dosya.name}: {len(veri) / 1e6:.1f} MB")
        time.sleep(1.5)  # kaynagi yormamak icin
    return len(list(ARSIV.glob("XAUUSD_M1_*.zip")))


def dakikaliklari_oku() -> pd.DataFrame:
    parcalar = []
    for dosya in sorted(ARSIV.glob("XAUUSD_M1_*.zip")):
        with zipfile.ZipFile(dosya) as z:
            ad = next(n for n in z.namelist() if n.lower().endswith(".csv"))
            df = pd.read_csv(
                io.BytesIO(z.read(ad)), sep=";", header=None,
                names=["zaman", "acilis", "yuksek", "dusuk", "kapanis", "hacim"],
            )
        parcalar.append(df)
    df = pd.concat(parcalar, ignore_index=True)
    yerel = pd.to_datetime(df["zaman"], format="%Y%m%d %H%M%S")
    df["kaynak_ts"] = (yerel - pd.Timestamp("1970-01-01")) // pd.Timedelta(seconds=1)
    df = df.drop_duplicates("kaynak_ts").sort_values("kaynak_ts").reset_index(drop=True)
    # Kaynak saatini UTC'ye cevir: haftalik fark, saatlik mumlarin acilis saatinden olculur.
    saatlik_kaynak = np.unique(df["kaynak_ts"].to_numpy() // 3600 * 3600)
    fark = mt5_veri.haftalik_saat_farki(saatlik_kaynak)
    df["ts"] = mt5_veri.utc_ye_cevir(df["kaynak_ts"].to_numpy(), fark)
    df.attrs["saat_farki"] = fark["fark"].value_counts().sort_index().to_dict()
    return df.drop_duplicates("ts").sort_values("ts").reset_index(drop=True)


def mumlara_cevir(df1: pd.DataFrame, dakika: int) -> pd.DataFrame:
    kova = df1["ts"] // (dakika * 60) * (dakika * 60)
    g = df1.groupby(kova)
    return pd.DataFrame(
        {"ts": g["ts"].first().index, "acilis": g["acilis"].first().to_numpy(),
         "yuksek": g["yuksek"].max().to_numpy(), "dusuk": g["dusuk"].min().to_numpy(),
         "kapanis": g["kapanis"].last().to_numpy(), "hacim": np.nan}
    )


def mum_cercevesi(df1: pd.DataFrame, dakika: int) -> pd.DataFrame:
    """mumlara_cevir + veritabanindan okunmus gibi zaman dizini (db.mum_oku ile ayni bicim)."""
    m = mumlara_cevir(df1, dakika)
    m.index = pd.to_datetime(m["ts"], unit="s", utc=True)
    m.index.name = "zaman"
    return m
