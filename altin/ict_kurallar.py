"""Kurstan cikarilan kurallarin koda dokulmus hali (kural defterindeki kodlarla).

KAYNAGIN VERDIGI:
- Kill zone: New York 08:00-12:00                                   (ICT-01)
- Midnight Open: New York 00:00 acilis fiyati; yon yukariysa altinda
  alim, asagiysa ustunde satim                                      (ICT-01)
- Stop avi: seviyenin otesine igne atip geri donus                  (ICT-02)
- Hedef 1:2, zarar-kes av ignesinin otesi                           (ICT-08)
- Gun ici islem, ayni gun kapatilir (3-5 saat)                      (ICT-07)
- Dort gun modeli: gunluk swing dipten sonraki gun yukari yon       (ICT-04)

BIZIM VARSAYIMLARIMIZ (kaynak sayi vermiyor):
- Gece seviyeleri: NY 17:00 (onceki gun) - 08:00 arasindaki zirve ve dip
  (Asya + Londra seanslarinin tamami).
- Islem en gec NY 16:00'da kapatilir.
- En kucuk risk mesafesi fiyatin %0.05'i; daha dar zarar-kesli sinyal atlanir.
- Gunde en cok bir islem.
- Gunluk yon icin dort ayri tanim deneniyor (asagida YONLER).
"""
import numpy as np
import pandas as pd

from . import ict, islem_sim

KILL_BAS, KILL_BIT = 8, 12
GUN_SONU = 16
MIN_RISK_ORAN = 0.0005
ODUL_RISK = 2.0


def gunluk_tablo(df_1s: pd.DataFrame) -> pd.DataFrame:
    """Saatlik veriden islem gunu bazinda gunluk mumlar ve yon tanimlari.

    Her 'yon_*' kolonu o gunun BASINDA bilinen bilgiyle hesaplanir
    (yalnizca onceki gunlerin verisi), +1 yukari / -1 asagi / 0 yon yok.
    """
    gun = ict.islem_gunu(df_1s)
    g = df_1s.groupby(gun).agg(
        acilis=("acilis", "first"), yuksek=("yuksek", "max"),
        dusuk=("dusuk", "min"), kapanis=("kapanis", "last"),
    )
    d1, d2, d3 = g.shift(1), g.shift(2), g.shift(3)

    # Yon 1: onceki gunun yonu
    g["yon_onceki_gun"] = np.sign(d1["kapanis"] - d1["acilis"])

    # Yon 2: dort gun modeli (ICT-04). Dunku mumla tamamlanan uc mumluk swing.
    swing_dip = (d2["dusuk"] < d3["dusuk"]) & (d2["dusuk"] < d1["dusuk"])
    swing_zirve = (d2["yuksek"] > d3["yuksek"]) & (d2["yuksek"] > d1["yuksek"])
    g["yon_dort_gun"] = np.where(swing_dip & ~swing_zirve, 1, np.where(swing_zirve & ~swing_dip, -1, 0))

    # Yon 3: genel trend (kursta yok; kiyas icin). Dunku kapanis 20 gunluk ortalamaya gore.
    ort20 = g["kapanis"].rolling(20).mean().shift(1)
    g["yon_trend20"] = np.sign(d1["kapanis"] - ort20).fillna(0)

    g["pdh"], g["pdl"] = d1["yuksek"], d1["dusuk"]
    return g


YONLER = {
    "yon filtresi yok": None,
    "onceki gunun yonu": "yon_onceki_gun",
    "dort gun modeli": "yon_dort_gun",
    "20 gunluk trend": "yon_trend20",
}


def gun_ici_hazirla(df: pd.DataFrame) -> pd.DataFrame:
    """Her muma islem gunu, NY saati, Midnight Open ve gece zirve/dibini ekler."""
    ny = ict.ny_zaman(df)
    x = df[["acilis", "yuksek", "dusuk", "kapanis"]].copy()
    x["gun"] = ict.islem_gunu(df).to_numpy()
    x["saat"] = ny.hour + ny.minute / 60
    gece = (x["saat"] >= 17) | (x["saat"] < KILL_BAS)
    x["gece_zirve"] = x["gun"].map(x[gece].groupby("gun")["yuksek"].max())
    x["gece_dip"] = x["gun"].map(x[gece].groupby("gun")["dusuk"].min())
    # Midnight Open: islem gunu icinde NY 00:00 ve sonrasindaki ilk mumun acilisi
    sabah = x[x["saat"] < 17]
    x["mo"] = x["gun"].map(sabah.groupby("gun")["acilis"].first())
    return x


def stop_avi_islemleri(df, gunluk, yon_kolonu=None, mo_filtresi=True, makas=0.30, rastgele=None):
    """ICT-02 (+ICT-01 filtresi): kill zone icinde gece dibi/PDL avinda alim,
    gece zirvesi/PDH avinda satim. Giris sonraki mumun acilisi, zarar-kes av
    mumunun ucu, hedef 1:2, en gec 16:00'da cikis.

    rastgele: numpy Generator verilirse ayni gunlerde ayni risk mesafesiyle
    rastgele mum ve rastgele yon secilir (kiyas icin).
    """
    x = gun_ici_hazirla(df)
    o, h, l, c = (x[k].to_numpy() for k in ("acilis", "yuksek", "dusuk", "kapanis"))
    islemler = []
    for gun, idx in x.groupby("gun").indices.items():
        if gun not in gunluk.index:
            continue
        gb = gunluk.loc[gun]
        if np.isnan(gb["pdh"]):
            continue
        yon_gun = 0 if yon_kolonu is None else gb[yon_kolonu]
        saat = x["saat"].to_numpy()[idx]
        kz = idx[(saat >= KILL_BAS) & (saat < KILL_BIT)]
        son = idx[(saat >= GUN_SONU) & (saat < 17)]
        if len(kz) == 0 or len(son) == 0:
            continue
        i_son = son[0]
        mo, gz, gd = x["mo"].iat[kz[0]], x["gece_zirve"].iat[kz[0]], x["gece_dip"].iat[kz[0]]
        if np.isnan(mo) or np.isnan(gz):
            continue
        for i in kz:
            yon = 0
            alt_av = any(l[i] < s and c[i] > s for s in (gd, gb["pdl"]))
            ust_av = any(h[i] > s and c[i] < s for s in (gz, gb["pdh"]))
            if alt_av and not ust_av:
                yon, zk = 1, l[i]
            elif ust_av and not alt_av:
                yon, zk = -1, h[i]
            if yon == 0:
                continue
            if yon_kolonu is not None and yon != yon_gun:
                continue
            if mo_filtresi and ((yon == 1 and c[i] >= mo) or (yon == -1 and c[i] <= mo)):
                continue
            ig = i + 1
            if ig >= i_son:
                break
            giris = o[ig]
            risk = yon * (giris - zk)
            if risk < MIN_RISK_ORAN * giris:
                continue
            if rastgele is not None:
                ig = int(rastgele.choice(kz)) + 1
                if ig >= i_son:
                    break
                yon = int(rastgele.choice((-1, 1)))
                giris = o[ig]
                zk = giris - yon * risk
            hedef = giris + yon * ODUL_RISK * risk
            _, r, dolar, sebep = islem_sim.simule(o, h, l, ig, yon, zk, hedef, i_son, makas)
            islemler.append({"gun": gun, "yon": yon, "r": r, "dolar": dolar, "sebep": sebep})
            break  # gunde tek islem
    return pd.DataFrame(islemler)


def midnight_open_islemleri(df, gunluk, yon_kolonu=None, makas=0.30):
    """ICT-01'in yalin hali: 08:00'de fiyat Midnight Open'in altindaysa alim,
    ustundeyse satim (yon filtresi varsa yalnizca yonle uyumlu olan);
    zarar-kes yok, 16:00'da cikis. Sonuc yuzde getiri."""
    x = gun_ici_hazirla(df)
    o = x["acilis"].to_numpy()
    islemler = []
    for gun, idx in x.groupby("gun").indices.items():
        if gun not in gunluk.index:
            continue
        saat = x["saat"].to_numpy()[idx]
        kz = idx[(saat >= KILL_BAS) & (saat < KILL_BIT)]
        son = idx[(saat >= GUN_SONU) & (saat < 17)]
        if len(kz) == 0 or len(son) == 0:
            continue
        ig, i_son = kz[0], son[0]
        mo = x["mo"].iat[ig]
        if np.isnan(mo) or o[ig] == mo:
            continue
        yon = 1 if o[ig] < mo else -1
        if yon_kolonu is not None and gunluk.loc[gun, yon_kolonu] != yon:
            continue
        getiri = (yon * (o[i_son] - o[ig]) - makas) / o[ig]
        islemler.append({"gun": gun, "yon": yon, "getiri": getiri})
    return pd.DataFrame(islemler)
