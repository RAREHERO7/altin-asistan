"""Durum ozeti: canli web sayfasinin okudugu kucuk veri paketi.

Her turda uretilir ve ayri bir ntfy kanalina yazilir; sayfa en son paketi okur.
ntfy bir mesaji en cok 4096 bayt tasir, bu yuzden paket kisa tutulur: son
okumalar, son 10 sinyal ve toplamlar. Tam gunluk veritabaninda kalir.

Yuzdeler yuzde olarak yazilir (53.5 = %53,5).
"""
import json
import time
import warnings

from . import bildirim, db, ict_kurallar, ozellikler, tahmin
from .config import YAHOO_SEMBOL

OKUMA_SAYISI = 144   # ~1,5 islem gunu
SINYAL_SAYISI = 10
EN_ESKI_MUM = 35 * 60


def ozet() -> dict:
    warnings.filterwarnings("ignore")
    con = db.connect()
    model, ayar = tahmin.yukle()

    df = db.mum_oku(con, YAHOO_SEMBOL, "15m")
    X = ozellikler.hazirla(df, ict_kurallar.gunluk_tablo(db.mum_oku(con, YAHOO_SEMBOL, "1h")))
    son = X.tail(OKUMA_SAYISI)
    p = model.olasilik(son[ayar["ozellikler"]].to_numpy(dtype=float)) * 100
    kapanis = df["ts"].tail(OKUMA_SAYISI).to_numpy() + 900
    son_p = float(p[-1])
    alt, ust = ayar["alt_esik"] * 100, ayar["ust_esik"] * 100

    acik = con.execute(
        "SELECT karar, ts, bitis_ts FROM kararlar WHERE sonuc_ts IS NULL ORDER BY ts DESC LIMIT 1"
    ).fetchone()
    n, kazanan, toplam, spot_toplam = con.execute(
        "SELECT COUNT(*), COALESCE(SUM(dogru), 0), COALESCE(SUM(sonuc_getiri), 0), COALESCE(SUM(spot_getiri), 0) "
        "FROM kararlar WHERE sonuc_ts IS NOT NULL"
    ).fetchone()
    yuzde = lambda v: None if v is None else round(v * 100, 2)
    sinyaller = [
        [k[0], k[1], round(k[2] * 100, 1), k[3], k[4], yuzde(k[5]), yuzde(k[6]), 0 if k[7] is None else 1]
        for k in con.execute(
            "SELECT ts, karar, guven, giris, cikis, sonuc_getiri, spot_getiri, sonuc_ts FROM kararlar "
            "ORDER BY ts DESC LIMIT ?", (SINYAL_SAYISI,)
        )
    ]
    return {
        "s": 1,                                   # paket surumu
        "t": int(time.time()),                    # paketin uretildigi an
        "acik_piyasa": bool(time.time() - kapanis[-1] <= EN_ESKI_MUM),
        "okuma": {"t": int(kapanis[-1]), "p": round(son_p, 1), "fiyat": round(float(df["kapanis"].iloc[-1]), 2),
                  "karar": "AL" if son_p >= ust else "SAT" if son_p <= alt else "BEKLE"},
        "esik": [round(alt, 1), round(ust, 1)],
        "acik": None if not acik else {"karar": acik[0], "t": acik[1], "bitis": acik[2]},
        "toplam": {"n": n, "kazanan": int(kazanan), "sonuc": round(toplam * 100, 2), "spot": round(spot_toplam * 100, 2)},
        # [ts, karar, model %, giris, cikis, sonuc %, spot sonuc %, kapandi mi]
        "sinyaller": sinyaller,
        # okumalar: ilk zamana gore dakika farki ve olasilik x10 (kisa olsun diye tam sayi)
        "seri": {"t0": int(kapanis[0]),
                 "v": [[int((t - kapanis[0]) // 60), int(round(float(o) * 10))] for t, o in zip(kapanis, p)]},
    }


def yayinla(kayit=print) -> None:
    paket = json.dumps(ozet(), separators=(",", ":"), ensure_ascii=False)
    if len(paket.encode("utf-8")) > 3900:
        kayit(f"Durum paketi cok buyuk ({len(paket)} bayt), gonderilmedi.")
        return
    bildirim.ntfy_gonder(paket, "durum", "NTFY_DURUM_KONU")
