"""MetaTrader 5'ten fiyat verisi cekme (yalnizca okuma; emir gondermez).

MT5 terminali bu bilgisayarda acik ve bir hesaba (demo olabilir) bagli olmali.

SAAT TUZAGI: MT5 mum zamanlarini UTC olarak degil araci kurumun SUNUCU
SAATIYLE verir ve cogu kurumda bu fark yaz/kis saatine gore degisir. Bir
saatlik kayma, New York saatine bagli butun kurallari bozar. Bu yuzden fark
tahmin edilmez, veriden olculur: altin piyasasi her hafta Pazar 18:00 New
York'ta acilir; her haftanin ilk mumunun sunucu saati o haftanin farkini verir.
"""
import numpy as np
import pandas as pd

NY = "America/New_York"
PERIYOTLAR = {"1h": "TIMEFRAME_H1", "15m": "TIMEFRAME_M15", "5m": "TIMEFRAME_M5"}
PARCA = 50_000  # tek istekte cekilecek mum sayisi


# ---------------------------------------------------------------- saat donusumu

def haftalik_saat_farki(sunucu_ts_1s: np.ndarray) -> pd.DataFrame:
    """Saatlik mumlarin sunucu zamanindan, hafta hafta 'sunucu - UTC' farkini (saat) olcer.

    Donus: hafta_basi (sunucu epoch), fark (saat) kolonlari.
    """
    ts = np.asarray(sunucu_ts_1s, dtype="int64")
    bosluk = np.r_[np.inf, np.diff(ts)]
    hafta_no = np.cumsum(bosluk > 24 * 3600) - 1          # hafta sonu boslugu yeni hafta baslatir
    hafta_basi = ts[bosluk > 24 * 3600]

    # Capa noktalari: her bosluktan (hafta sonu ya da gunluk bakim arasi) sonraki
    # ilk mum New York 18:00'dir. Tek bir eksik mum sonucu bozmasin diye hafta
    # icindeki butun capalarin en sik gorulen degeri alinir.
    olcumler = {}
    for i in np.flatnonzero(bosluk > 3600)[1:]:           # ilk mum gercek bir bosluk sonrasi degil
        for fark in range(-11, 13):
            if pd.Timestamp(ts[i] - fark * 3600, unit="s", tz="UTC").tz_convert(NY).hour == 18:
                olcumler.setdefault(hafta_no[i], []).append(fark)
                break
    f = np.array(
        [pd.Series(olcumler[h]).mode().iloc[0] if h in olcumler else np.nan for h in range(len(hafta_basi))],
        dtype=float,
    )

    # Gercek bir sunucuda en cok iki deger gorulur (kis ve yaz saati, aralarinda
    # 1 saat). Bunlarin disindaki olcumler veri boslugundan gelir: at.
    sayim = pd.Series(f).value_counts()
    gecerli = [sayim.index[0]]
    if len(sayim) > 1 and abs(sayim.index[1] - sayim.index[0]) == 1:
        gecerli.append(sayim.index[1])
    f[~np.isin(f, gecerli)] = np.nan
    f = pd.Series(f).ffill().bfill().to_numpy()

    # Saat farki aylarca ayni kalir; tek basina sapan haftayi 5 haftalik medyanla duzelt.
    duz = f.copy()
    for i in range(2, len(f) - 2):
        duz[i] = np.median(f[i - 2 : i + 3])
    return pd.DataFrame({"hafta_basi": hafta_basi, "fark": duz.astype(int)})


def utc_ye_cevir(sunucu_ts: np.ndarray, fark_tablosu: pd.DataFrame) -> np.ndarray:
    """Sunucu epoch saniyelerini, haftalik fark tablosuyla UTC epoch saniyesine cevirir."""
    ts = np.asarray(sunucu_ts, dtype="int64")
    sira = np.searchsorted(fark_tablosu["hafta_basi"].to_numpy(), ts, side="right") - 1
    sira = np.clip(sira, 0, len(fark_tablosu) - 1)
    return ts - fark_tablosu["fark"].to_numpy()[sira] * 3600


# ---------------------------------------------------------------- MT5 baglantisi

def baglan():
    import MetaTrader5 as mt5

    if not mt5.initialize():
        kod, aciklama = mt5.last_error()
        raise RuntimeError(
            f"MT5'e baglanilamadi ({kod}: {aciklama}). MetaTrader 5 acik ve bir hesaba giris yapilmis olmali."
        )
    return mt5


def altin_sembolu(mt5) -> str:
    """Kurumun altin/dolar sembolunu bulur (XAUUSD, GOLD, XAUUSD.m ...)."""
    adaylar = [s.name for s in (mt5.symbols_get() or []) if s.name.upper().startswith(("XAUUSD", "GOLD"))]
    if not adaylar:
        raise RuntimeError("Bu hesapta altin sembolu (XAUUSD / GOLD) bulunamadi.")
    adaylar.sort(key=lambda ad: (not ad.upper().startswith("XAUUSD"), len(ad)))
    return adaylar[0]


def ham_mumlar(mt5, sembol: str, periyot: str) -> pd.DataFrame:
    """Terminalin verebildigi butun gecmisi parca parca ceker (zamanlar sunucu saatiyle)."""
    mt5.symbol_select(sembol, True)
    tf = getattr(mt5, PERIYOTLAR[periyot])
    parcalar, konum = [], 0
    while True:
        r = mt5.copy_rates_from_pos(sembol, tf, konum, PARCA)
        if r is None or len(r) == 0:
            break
        parcalar.append(pd.DataFrame(r))
        if len(r) < PARCA:
            break
        konum += PARCA
    if not parcalar:
        kod, aciklama = mt5.last_error()
        raise RuntimeError(f"{sembol} {periyot} icin veri gelmedi ({kod}: {aciklama}).")
    df = pd.concat(parcalar).drop_duplicates("time").sort_values("time").reset_index(drop=True)
    return df.iloc[:-1]  # son mum henuz kapanmamis olabilir


def mumlari_cek(mt5, sembol: str) -> tuple[dict, pd.DataFrame]:
    """Uc periyodu ceker, UTC'ye cevirir. Donus: ({periyot: df}, saat farki tablosu)."""
    ham = {p: ham_mumlar(mt5, sembol, p) for p in PERIYOTLAR}
    fark = haftalik_saat_farki(ham["1h"]["time"].to_numpy())
    sonuc = {}
    for p, df in ham.items():
        sonuc[p] = pd.DataFrame(
            {
                "ts": utc_ye_cevir(df["time"].to_numpy(), fark),
                "acilis": df["open"], "yuksek": df["high"], "dusuk": df["low"],
                "kapanis": df["close"], "hacim": df["tick_volume"].astype(float),
            }
        )
    return sonuc, fark


def makas_dolar(mt5, sembol: str) -> float:
    """Su anki alis-satis makasi, ons basina dolar."""
    t = mt5.symbol_info_tick(sembol)
    return float(t.ask - t.bid)
