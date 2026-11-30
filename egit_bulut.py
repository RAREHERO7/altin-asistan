"""Haftalik yeniden egitim: modeli guncel veriyle bastan egitir, kontrolden gecerse devreye alir.

Adimlar:
1. Fiyat gecmisini gunceller (eksik aylar indirilir).
2. Son iki yil icin "once egit, sonra hic gormedigin yili tahmin et" sinamasi yapar;
   ayirt etme gucunu (AUC) ve islem esiklerini bu gorulmemis tahminlerden cikarir.
3. KONTROL: sinama zayifsa ya da esikler anlamsizsa yeni model REDDEDILIR, eski model
   calismaya devam eder. Model kendini bozamaz.
4. Kabul edilirse butun veriyle son kez egitilip hafif kopyasi veri/ altina yazilir;
   canli dongu bir sonraki turda yeni modeli kullanir.
5. Sonuc durum/egitim.json'a eklenir ve bildirim kanalina kisa bir ozet gider.

    python egit_bulut.py            egitir, kabul edilirse model dosyalarini degistirir
    python egit_bulut.py --kuru     egitir ama hicbir dosyayi degistirmez, bildirim gondermez
"""
import json
import sys
import time
import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score

from altin import bildirim, gecmis, ict_kurallar, model, ozellikler, tahmin
from altin.config import MODEL_DIR, ROOT

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

PERIYOT, UFUK, KUYRUK = "15m", 16, 0.05
EN_AZ_AUC = 0.505          # son iki yilin gorulmemis verisinde bunun altindaysa model reddedilir
EN_AZ_TAHMIN = 20_000
KURU = "--kuru" in sys.argv
EGITIM_GUNLUGU = ROOT / "durum" / "egitim.json"
KARAR_GUNLUGU = ROOT / "durum" / "kararlar.json"
AYAR = MODEL_DIR / f"{tahmin.AD}.json"
AGACLAR = MODEL_DIR / f"{tahmin.AD}_agaclar.npz"


def kayit(metin: str) -> None:
    print(metin, flush=True)


def yuzde(v: float) -> str:
    return "%" + f"{v * 100:.1f}".replace(".", ",")


# --- 1. Veri
kayit("Fiyat gecmisi guncelleniyor...")
arsiv_sayisi = gecmis.arsivleri_guncelle(kayit)
df1 = gecmis.dakikaliklari_oku()
df15, df1s = gecmis.mum_cercevesi(df1, 15), gecmis.mum_cercevesi(df1, 60)
del df1
kayit(f"{arsiv_sayisi} arsiv, {len(df15):,} adet 15 dk mum, son mum {df15.index[-1]:%Y-%m-%d %H:%M} UTC")

X = ozellikler.hazirla(df15, ict_kurallar.gunluk_tablo(df1s))
y = ozellikler.hedef(df15, UFUK)

# --- 2. Gorulmemis veride sinama (son iki yil + icinde bulunulan yil)
son_yil = int(df15.index.year.max())
kayit("Sinama (her yil yalnizca onceki yillarla egitilir):")
tahminler, _, _ = model.ileriye_donuk(X, y, UFUK, son_yil - 2, kayit)
g = pd.DataFrame({"p": tahminler, "y": y}).dropna()
g = g[g.index >= g.index[-1] - pd.Timedelta(days=730)]
auc = float(roc_auc_score(g["y"], g["p"])) if len(g) else float("nan")
alt, ust = (float(g["p"].quantile(q)) for q in (KUYRUK, 1 - KUYRUK)) if len(g) else (float("nan"),) * 2
kayit(f"Son iki yil: {len(g):,} gorulmemis tahmin, AUC {auc:.4f}, esikler SAT <= {alt:.3f} | AL >= {ust:.3f}")

# --- 3. Kontrol
onceki = json.loads(AYAR.read_text(encoding="utf-8")) if AYAR.exists() else {}
neden = None
if len(g) < EN_AZ_TAHMIN:
    neden = f"sinama icin yeterli veri yok ({len(g)} tahmin)"
elif not auc >= EN_AZ_AUC:
    neden = f"ayirt etme gucu cok dusuk (AUC {auc:.3f}, en az {EN_AZ_AUC})"
elif not (0.30 < alt < 0.50 < ust < 0.70):
    neden = f"esikler anlamsiz (SAT {alt:.3f}, AL {ust:.3f})"

# --- 4. Son egitim ve hafif kopya
if neden is None:
    etiketli = y.notna()
    sk = HistGradientBoostingClassifier(**model.PARAMETRELER).fit(X[etiketli], y[etiketli])
    gecici = MODEL_DIR / "_yeni_agaclar.npz"
    tahmin.agaclari_disari_aktar(sk, gecici)
    ornek = X.tail(2000)
    fark = float(np.abs(sk.predict_proba(ornek)[:, 1] - tahmin.AgacModeli(gecici).olasilik(ornek.to_numpy(dtype=float))).max())
    if fark > 1e-9:
        neden = f"hafif kopya asil modelle uyusmuyor (fark {fark:.2e})"
        gecici.unlink()
    elif KURU:
        gecici.unlink()
    else:
        gecici.replace(AGACLAR)
        AYAR.write_text(json.dumps({
            "model": f"hgb-{PERIYOT}-u{UFUK}-canli-{time.strftime('%Y%m%d')}",
            "periyot": PERIYOT, "ufuk_mum": UFUK, "kuyruk": KUYRUK,
            "alt_esik": alt, "ust_esik": ust, "ozellikler": list(X.columns),
            "egitim_son_mum": df15.index[etiketli][-1].strftime("%Y-%m-%d %H:%M UTC"),
            "egitim_mum_sayisi": int(etiketli.sum()), "auc_son_iki_yil": round(auc, 4),
        }, indent=2, ensure_ascii=False), encoding="utf-8")
kabul = neden is None
kayit("SONUC: " + ("yeni model kabul edildi" + (" (kuru calisma, dosyalar degismedi)" if KURU else "") if kabul else f"REDDEDILDI - {neden}"))

# --- 5. Kayit ve bildirim
if not KURU:
    gunluk = json.loads(EGITIM_GUNLUGU.read_text(encoding="utf-8")) if EGITIM_GUNLUGU.exists() else []
    gunluk.append({
        "tarih": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "kabul": kabul, "neden": neden,
        "veri_son_mum": df15.index[-1].strftime("%Y-%m-%d %H:%M UTC"), "mum_sayisi": len(df15),
        "auc_son_iki_yil": None if np.isnan(auc) else round(auc, 4),
        "alt_esik": None if np.isnan(alt) else round(alt, 4), "ust_esik": None if np.isnan(ust) else round(ust, 4),
    })
    EGITIM_GUNLUGU.parent.mkdir(exist_ok=True)
    EGITIM_GUNLUGU.write_text(json.dumps(gunluk, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    kapanan = [k for k in (json.loads(KARAR_GUNLUGU.read_text(encoding="utf-8")) if KARAR_GUNLUGU.exists() else [])
               if k.get("sonuc_ts") is not None]
    canli = (f"Canlı deneme: {len(kapanan)} kapanan sinyal, {sum(k['dogru'] for k in kapanan)} kazanç, "
             f"toplam {sum(k['sonuc_getiri'] for k in kapanan) * 100:+.2f}%".replace(".", ",")) if kapanan else "Canlı deneme: henüz kapanan sinyal yok"
    if kabul:
        satirlar = [
            "Model güncel veriyle yeniden eğitildi.",
            f"Veri: {df15.index[-1]:%d.%m.%Y}'e kadar, {len(df15):,} mum".replace(",", "."),
            f"Görülmemiş son iki yılda ayırt etme gücü: {auc:.3f}".replace(".", ",") + " (0,50 = yazı-tura)",
            f"Yeni eşikler: AL ≥ {yuzde(ust)}, SAT ≤ {yuzde(alt)}"
            + (f" (önceki {yuzde(onceki['ust_esik'])} / {yuzde(onceki['alt_esik'])})" if onceki else ""),
        ]
    else:
        satirlar = ["Yeniden eğitim yapıldı ama yeni model REDDEDİLDİ.", f"Neden: {neden}", "Eski model çalışmaya devam ediyor."]
    try:
        bildirim.ntfy_gonder("\n".join(satirlar + [canli]), "Haftalık eğitim" + ("" if kabul else " - reddedildi"))
    except Exception as e:
        kayit(f"Bildirim gonderilemedi: {type(e).__name__}: {e}")
