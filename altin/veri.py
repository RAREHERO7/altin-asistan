"""Fiyat verisi toplayici. Simdilik tek kaynak: Yahoo Finance grafik servisi."""
import json
import urllib.parse
import urllib.request

import pandas as pd

from .config import YAHOO_TICKER

# Yahoo'nun periyoda gore izin verdigi en uzun gecmis.
YAHOO_MENZIL = {"1h": "730d", "15m": "60d", "5m": "60d", "1m": "7d"}
PERIYOT_SANIYE = {"1h": 3600, "15m": 900, "5m": 300, "1m": 60}

# Yahoo'nun vadeli verisi yaklasik 10 dakika gecikmeli gelir; bir mum ancak
# kapanisindan bu kadar sonra tamamlanmis sayilir.
YAHOO_GECIKME = 11 * 60
SPOT_KOTASYON = "https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/XAU/USD"


def yahoo_mumlar(periyot: str = "1h", ticker: str = YAHOO_TICKER) -> pd.DataFrame:
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + urllib.parse.quote(ticker)
        + f"?interval={periyot}&range={YAHOO_MENZIL[periyot]}"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        chart = json.load(resp)["chart"]
    if chart["error"]:
        raise RuntimeError(f"Yahoo hatasi: {chart['error']}")

    sonuc = chart["result"][0]
    q = sonuc["indicators"]["quote"][0]
    df = pd.DataFrame(
        {
            "ts": sonuc["timestamp"],
            "acilis": q["open"],
            "yuksek": q["high"],
            "dusuk": q["low"],
            "kapanis": q["close"],
            "hacim": q["volume"],
        }
    ).dropna(subset=["acilis", "yuksek", "dusuk", "kapanis"])

    # Son satir henuz kapanmamis canli mumdur; zamani periyoda hizali degilse at.
    adim = PERIYOT_SANIYE[periyot]
    df = df[df["ts"] % adim == 0]
    # Hizali olsa bile en son mum hala aciliyor olabilir (akis gecikmeli).
    simdi = pd.Timestamp.now(tz="UTC").timestamp()
    df = df[df["ts"] + adim + YAHOO_GECIKME <= simdi]
    return df.drop_duplicates("ts").sort_values("ts").reset_index(drop=True)


def spot_kotasyon() -> tuple[float, float] | None:
    """Anlik spot XAU/USD (alis, satis). Kaynak: Swissquote'un herkese acik kotasyonu. Ulasilamazsa None."""
    try:
        req = urllib.request.Request(SPOT_KOTASYON, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            f = json.load(resp)[0]["spreadProfilePrices"][0]
        return float(f["bid"]), float(f["ask"])
    except Exception:
        return None
