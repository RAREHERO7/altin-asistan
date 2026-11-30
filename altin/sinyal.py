"""Canli sinyal motoru: bir 'tur' = veriyi guncelle, acik kararlari puanla, yeni karar ver.

Geri testteki kuralin aynisi uygulanir:
- Her tamamlanan 15 dk mumda model 4 saat sonrasinin 'yukari' olasiligini verir.
- Olasilik ust esigin ustundeyse AL, alt esigin altindaysa SAT; arasi BEKLE.
- Pozisyon 4 saat tutulur; ayni yonde yeni sinyal gelirse sure yeniden baslar,
  ters yonde sinyal gelirse kapatilip ters yone gecilir. Zarar-kes ve hedef yok.

Geri testten tek fark: tutma suresi mum sayisiyla degil saatle olculur; piyasa
o sirada kapaliysa cikis, acilistaki ilk mumda yapilir.
"""
import time
import warnings

import numpy as np
import pandas as pd

from . import bildirim, db, ict_kurallar, ozellikler, tahmin, veri
from .config import SPREAD_USD, YAHOO_SEMBOL

DENEME = True            # mesajlara 'deneme' basligi koyar
EN_ESKI_MUM = 35 * 60    # son tamamlanan mum bundan eskiyse piyasa kapali / veri bayat sayilir
MUM = 900


def _yukle():
    return tahmin.yukle()


def _gonder(metin: str, kayit, baslik: str) -> None:
    ulasan, hatalar = bildirim.gonder(metin, baslik + (" (deneme)" if DENEME else ""))
    if ulasan:
        kayit("Bildirim gonderildi: " + ", ".join(ulasan) + (f" | hata: {'; '.join(hatalar)}" if hatalar else ""))
    else:
        kayit(f"Bildirim GONDERILEMEDI ({'; '.join(hatalar)}). Mesaj:\n" + metin)


def _durum_satirlari(x: pd.Series) -> list[str]:
    s = [f"20 günlük trend {'yukarı' if x['gunluk_trend20'] > 0 else 'aşağı'}"]
    if pd.notna(x["aralik20_konum"]):
        s.append(f"Fiyat 20 günlük aralığın %{np.clip(x['aralik20_konum'], 0, 1) * 100:.0f}'inde")
    s.append("Önceki gün zirvesinin üstünde" if x["pdh_a"] > 0 else "Önceki gün dibinin altında" if x["pdl_a"] < 0 else "Önceki günün aralığı içinde")
    return s


def _puanla(con, df, kayit) -> None:
    """Suresi dolan acik kararlari kapatir: giris ve cikis, ilgili mumlarin acilis fiyatidir."""
    ts, acilis = df["ts"].to_numpy(), df["acilis"].to_numpy()
    for kid, kts, karar, bitis, makas, spot_giris in con.execute(
        "SELECT id, ts, karar, bitis_ts, spot_makas, spot_fiyat FROM kararlar WHERE sonuc_ts IS NULL ORDER BY ts"
    ).fetchall():
        ig, ic = np.searchsorted(ts, kts), np.searchsorted(ts, bitis)
        if ic >= len(ts) or ig >= ic:
            continue  # cikis mumu henuz olusmadi
        yon = 1 if karar == "AL" else -1
        giris, cikis = float(acilis[ig]), float(acilis[ic])
        getiri = (yon * (cikis - giris) - (makas or SPREAD_USD)) / giris
        # Ikinci olcum: sinyal mesajinin ve kapanis mesajinin gittigi anlardaki spot fiyatla.
        # Yalnizca kapanis zamaninda yakalanirsa anlamli (dongu durmus ise atlanir).
        spot_cikis = spot_getiri = None
        if spot_giris and time.time() - ts[ic] < EN_ESKI_MUM:
            kot = veri.spot_kotasyon()
            if kot:
                spot_cikis = (kot[0] + kot[1]) / 2
                spot_getiri = (yon * (spot_cikis - spot_giris) - (makas or SPREAD_USD)) / spot_giris
        con.execute(
            "UPDATE kararlar SET giris = ?, cikis = ?, sonuc_ts = ?, sonuc_getiri = ?, dogru = ?, "
            "spot_cikis = ?, spot_getiri = ? WHERE id = ?",
            (giris, cikis, int(ts[ic]), getiri, int(getiri > 0), spot_cikis, spot_getiri, kid),
        )
        con.commit()
        n, kazanan, top = con.execute(
            "SELECT COUNT(*), SUM(dogru), SUM(sonuc_getiri) FROM kararlar WHERE sonuc_ts IS NOT NULL"
        ).fetchone()
        kayit(f"Karar #{kid} kapandi: {karar} {giris:.2f} -> {cikis:.2f}, {getiri:+.2%}"
              + (f" | spot fiyatla {spot_getiri:+.2%}" if spot_getiri is not None else ""))
        _gonder(bildirim.kapanis_metni(karar, giris, cikis, getiri, (ts[ic] - ts[ig]) / 3600, (n, kazanan, top), DENEME, spot_getiri), kayit, f"Kapandı: {karar} XAU/USD")


def tur(kayit=print) -> None:
    warnings.filterwarnings("ignore")
    con = db.connect()
    for periyot in ("1h", "15m"):
        yeni = veri.yahoo_mumlar(periyot)
        # Daha once yarim yazilmis mum kalmasin: kaynagin son tamamlanmis mumundan yenisi silinir.
        con.execute("DELETE FROM mumlar WHERE sembol = ? AND periyot = ? AND ts > ?",
                    (YAHOO_SEMBOL, periyot, int(yeni["ts"].iloc[-1])))
        db.mum_yaz(con, YAHOO_SEMBOL, periyot, yeni)
    df = db.mum_oku(con, YAHOO_SEMBOL, "15m")
    _puanla(con, df, kayit)

    kapanis_ts = int(df["ts"].iloc[-1]) + MUM  # son tamamlanan mumun kapanisi = giris mumunun acilisi
    yas = time.time() - kapanis_ts
    islenen = con.execute("SELECT deger FROM durum WHERE anahtar = 'son_islenen_mum'").fetchone()
    if yas > EN_ESKI_MUM:
        kayit(f"Yeni mum yok (son mum {yas / 60:.0f} dk once kapandi): piyasa kapali ya da veri gecikti.")
        return
    if islenen and int(islenen[0]) >= kapanis_ts:
        kayit("Bu mum zaten islendi.")
        return

    model, ayar = _yukle()
    X = ozellikler.hazirla(df, ict_kurallar.gunluk_tablo(db.mum_oku(con, YAHOO_SEMBOL, "1h")))
    x = X.iloc[-1]
    p = float(model.olasilik(X.iloc[[-1]][ayar["ozellikler"]].to_numpy(dtype=float))[0])
    yon = 1 if p >= ayar["ust_esik"] else -1 if p <= ayar["alt_esik"] else 0
    kayit(f"Mum {pd.Timestamp(kapanis_ts, unit='s', tz='UTC'):%Y-%m-%d %H:%M} UTC | olasilik {p:.3f} "
          f"(SAT <= {ayar['alt_esik']:.3f}, AL >= {ayar['ust_esik']:.3f}) -> {('BEKLE', 'AL', 'SAT')[yon]}")

    if yon != 0:
        karar = "AL" if yon == 1 else "SAT"
        bitis = kapanis_ts + ayar["ufuk_mum"] * MUM
        acik = con.execute("SELECT id, karar FROM kararlar WHERE sonuc_ts IS NULL ORDER BY ts DESC LIMIT 1").fetchone()
        if acik and acik[1] == karar:
            con.execute("UPDATE kararlar SET bitis_ts = ? WHERE id = ?", (bitis, acik[0]))
            kayit(f"Acik {karar} karari (#{acik[0]}) surdu, cikis ertelendi.")
        else:
            if acik:  # ters yon: acik karari simdi kapat (bir sonraki turda puanlanir)
                con.execute("UPDATE kararlar SET bitis_ts = ? WHERE id = ?", (kapanis_ts, acik[0]))
            h, l, c = df["yuksek"], df["dusuk"], df["kapanis"]
            tr = pd.concat([h - l, (h - c.shift(1)).abs(), (l - c.shift(1)).abs()], axis=1).max(axis=1)
            oynama = float(tr.rolling(ozellikler.GUN).mean().iloc[-1] * np.sqrt(ayar["ufuk_mum"]))
            kot = veri.spot_kotasyon()
            spot, makas = ((kot[0] + kot[1]) / 2, kot[1] - kot[0]) if kot else (None, None)
            durum = _durum_satirlari(x)
            con.execute(
                """INSERT INTO kararlar (ts, periyot, karar, guven, bitis_ts, spot_fiyat, spot_makas,
                                         beklenen_oynama, gerekce, model_surumu)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (kapanis_ts, ayar["periyot"], karar, p, bitis, spot, makas, oynama, " | ".join(durum), ayar["model"]),
            )
            kayit(f"YENI KARAR: {karar}")
            esik = ayar["ust_esik"] if yon == 1 else ayar["alt_esik"]
            _gonder(bildirim.sinyal_metni(karar, p, esik, bitis, ayar["ufuk_mum"] * MUM // 3600, spot, makas, oynama, durum, DENEME), kayit, f"{karar} XAU/USD")

    con.execute("INSERT OR REPLACE INTO durum VALUES ('son_islenen_mum', ?)", (str(kapanis_ts),))
    con.commit()
