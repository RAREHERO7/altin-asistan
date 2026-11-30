"""Telegram bildirimi.

Bot anahtari ve sohbet numarasi proje klasorundeki 'ayarlar.env' dosyasindan
(ya da ayni adli ortam degiskenlerinden) okunur. Anahtar koda yazilmaz.
"""
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request

from .config import ROOT

AYAR_DOSYASI = ROOT / "ayarlar.env"
ANAHTARLAR = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")


def ayarlar() -> dict:
    d = {}
    if AYAR_DOSYASI.exists():
        for satir in AYAR_DOSYASI.read_text(encoding="utf-8").splitlines():
            satir = satir.strip()
            if satir and not satir.startswith("#") and "=" in satir:
                k, v = satir.split("=", 1)
                d[k.strip()] = v.strip()
    for k in ANAHTARLAR + tuple(KONULAR):
        if os.environ.get(k):
            d[k] = os.environ[k]
    return {k: v for k, v in d.items() if v}


def _cagri(token: str, metot: str, **alanlar):
    veri = urllib.parse.urlencode(alanlar).encode()
    istek = urllib.request.Request(f"https://api.telegram.org/bot{token}/{metot}", data=veri)
    try:
        with urllib.request.urlopen(istek, timeout=30) as yanit:
            govde = json.load(yanit)
    except urllib.error.HTTPError as e:
        # Hata metnine adresi (dolayisiyla anahtari) koyma.
        if e.code in (401, 404):
            raise RuntimeError("Telegram bot anahtarini kabul etmedi; ayarlar.env icindeki TELEGRAM_BOT_TOKEN'i kontrol et.") from None
        try:
            aciklama = json.load(e).get("description", "")
        except Exception:
            aciklama = ""
        raise RuntimeError(f"Telegram hatasi {e.code}: {aciklama}") from None
    if not govde.get("ok"):
        raise RuntimeError(f"Telegram hatasi: {govde.get('description')}")
    return govde["result"]


def sohbetleri_bul(token: str) -> list[tuple[int, str]]:
    """Bota son zamanlarda yazan sohbetler: (sohbet numarasi, ad)."""
    bulunan = {}
    for g in _cagri(token, "getUpdates"):
        sohbet = (g.get("message") or g.get("channel_post") or {}).get("chat")
        if sohbet:
            ad = sohbet.get("title") or " ".join(filter(None, [sohbet.get("first_name"), sohbet.get("last_name")]))
            bulunan[sohbet["id"]] = ad
    return list(bulunan.items())


def telegram_gonder(metin: str) -> None:
    a = ayarlar()
    eksik = [k for k in ANAHTARLAR if k not in a]
    if eksik:
        raise RuntimeError(f"ayarlar.env icinde eksik: {', '.join(eksik)}")
    _cagri(a["TELEGRAM_BOT_TOKEN"], "sendMessage", chat_id=a["TELEGRAM_CHAT_ID"], text=metin)


# ---------------------------------------------------------------- ntfy (hesap gerektirmez)
# ntfy.sh ucretsiz bir telefon bildirim servisidir: hesap ya da anahtar yoktur, bir
# "konu" adina gonderilen mesaj o konuya abone olan herkese duser. Konu adi tahmin
# edilemez uzunlukta rastgele uretilir; adi bilen herkes mesajlari gorebilir.
NTFY = "https://ntfy.sh"


KONULAR = {
    "NTFY_KONU": ("altin-", "Telefon bildirim kanali (ntfy). Bu adi bilen herkes sinyalleri gorebilir."),
    "NTFY_DURUM_KONU": ("altin-durum-", "Durum sayfasinin okudugu kanal (ntfy). Sayfanin icinde acikca yazar."),
}


def ntfy_konusu(anahtar: str = "NTFY_KONU") -> str:
    """Kanal adi; yoksa tahmin edilemez bir ad uretilip ayarlar.env'e yazilir."""
    a = ayarlar()
    if anahtar in a:
        return a[anahtar]
    if os.environ.get("ALTIN_BULUT"):
        # Bulutta kanal adlari gizli ayar olarak verilir; yenisi uretilirse kimse abone olmaz.
        raise RuntimeError(f"{anahtar} tanimli degil")
    onek, aciklama = KONULAR[anahtar]
    konu = onek + secrets.token_urlsafe(15)
    with AYAR_DOSYASI.open("a", encoding="utf-8") as f:
        f.write(f"\n# {aciklama}\n{anahtar}={konu}\n")
    return konu


def ntfy_gonder(metin: str, baslik: str, anahtar: str = "NTFY_KONU") -> None:
    govde = json.dumps({"topic": ntfy_konusu(anahtar), "title": baslik, "message": metin}).encode("utf-8")
    istek = urllib.request.Request(NTFY, data=govde, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(istek, timeout=30) as yanit:
        json.load(yanit)


def gonder(metin: str, baslik: str) -> tuple[list[str], list[str]]:
    """Butun kanallara gonderir. Donus: (ulasan kanallar, hata aciklamalari)."""
    ulasan, hatalar = [], []
    try:
        ntfy_gonder(metin, baslik)
        ulasan.append("ntfy")
    except Exception as e:
        hatalar.append(f"ntfy: {type(e).__name__}")
    if "TELEGRAM_BOT_TOKEN" in ayarlar():
        try:
            telegram_gonder(metin)
            ulasan.append("Telegram")
        except RuntimeError as e:
            hatalar.append(f"Telegram: {e}")
    return ulasan, hatalar


TSI = "Europe/Istanbul"
DIPNOT = "Model çıktısıdır, yatırım tavsiyesi değildir."


def _saat(ts: int) -> str:
    import pandas as pd

    return pd.Timestamp(ts, unit="s", tz="UTC").tz_convert(TSI).strftime("%d.%m %H:%M")


def sinyal_metni(karar, olasilik, esik, bitis_ts, ufuk_saat, spot=None, makas=None,
                 beklenen_oynama=None, durum=(), deneme=True) -> str:
    """Yeni sinyal mesaji. karar: 'AL' / 'SAT'."""
    satirlar = []
    if deneme:
        satirlar.append("⚠️ DENEME SİNYALİ - gerçek parayla işlem için değil")
    satirlar.append(f"{'🟢' if karar == 'AL' else '🔴'} {karar}  XAU/USD")
    if spot is not None:
        satirlar.append(f"Spot fiyat: {spot:.2f}" + (f"  (makas {makas:.2f} $)" if makas is not None else ""))
    satirlar.append(f"Ufuk: {ufuk_saat} saat, çıkış {_saat(bitis_ts)} TSİ")
    yon = "yukarı" if karar == "AL" else "aşağı"
    p = olasilik if karar == "AL" else 1 - olasilik
    e = esik if karar == "AL" else 1 - esik
    satirlar.append(f"Model: %{p * 100:.0f} {yon}  (eşik %{e * 100:.0f})")
    if beklenen_oynama is not None:
        satirlar.append(f"Beklenen oynama: ±{beklenen_oynama:.0f} $")
        if spot is not None:
            uzak = spot - 2 * beklenen_oynama if karar == "AL" else spot + 2 * beklenen_oynama
            satirlar.append(f"İsteğe bağlı acil zarar-kes: {uzak:.0f}  (geri testte zarar-kes getiriyi düşürdü)")
    satirlar.extend(f"• {d}" for d in durum)
    if karar == "SAT":
        satirlar.append("Not: geri testte satım sinyalleri zayıftı.")
    satirlar.append(DIPNOT)
    return "\n".join(satirlar)


def kapanis_metni(karar, giris, cikis, getiri, sure_saat, toplam, deneme=True, spot_getiri=None) -> str:
    """Suresi dolan sinyalin sonucu. toplam: (puanlanan sinyal sayisi, kazanan, toplam getiri)."""
    n, kazanan, top = toplam
    satirlar = []
    if deneme:
        satirlar.append("⚠️ DENEME")
    satirlar.append(f"{'✅' if getiri > 0 else '❌'} KAPANDI  {karar}  XAU/USD")
    satirlar.append(f"Giriş {giris:.2f} → çıkış {cikis:.2f}  ({sure_saat:.1f} saat, vadeli fiyat)")
    satirlar.append(f"Sonuç: {getiri:+.2%}  (makas düşülmüş)")
    if spot_getiri is not None:
        satirlar.append(f"Mesajların ulaştığı andaki spot fiyatla: {spot_getiri:+.2%}")
    satirlar.append(f"Bugüne kadar: {n} sinyal, {kazanan} kazanç, toplam {top:+.2%}")
    return "\n".join(satirlar)
