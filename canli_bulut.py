"""Bulutta tek tur: zamanlanmis gorev her calistiginda bunu bir kez calistirir.

Bulut makinesi her seferinde sifirdan baslar, bu yuzden:
- Fiyat verisi her turda kaynaktan yeniden cekilir (gecici bir veritabanina).
- Kalici olan tek sey sinyal gunlugudur: durum/kararlar.json. Tur basinda
  okunur, tur sonunda degistiyse yeniden yazilir (zamanlanmis gorev depoya isler).
- Bildirim kanali adlari gizli ayar olarak ortam degiskeninden gelir.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

KOK = Path(__file__).resolve().parent
os.environ.setdefault("ALTIN_BULUT", "1")
os.environ["ALTIN_DB"] = str(Path(tempfile.gettempdir()) / "altin_canli.db")
Path(os.environ["ALTIN_DB"]).unlink(missing_ok=True)

from altin import db, durum_yayini, sinyal  # noqa: E402  (ortam degiskenlerinden sonra)

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
GUNLUK = KOK / "durum" / "kararlar.json"


def kayit(metin: str) -> None:
    print(metin, flush=True)


con = db.connect()
kolonlar = [k[1] for k in con.execute("PRAGMA table_info(kararlar)")]
onceki = json.loads(GUNLUK.read_text(encoding="utf-8")) if GUNLUK.exists() else []
for satir in onceki:
    con.execute(
        f"INSERT INTO kararlar ({', '.join(kolonlar)}) VALUES ({', '.join('?' * len(kolonlar))})",
        [satir.get(k) for k in kolonlar],
    )
con.commit()
con.close()

basarili = True
try:
    sinyal.tur(kayit)
except Exception as e:
    basarili = False
    kayit(f"HATA: {type(e).__name__}: {e}")
try:
    durum_yayini.yayinla(kayit)
except Exception as e:
    kayit(f"Durum yayini basarisiz: {type(e).__name__}: {e}")

con = db.connect()
simdiki = [dict(zip(kolonlar, s)) for s in con.execute(f"SELECT {', '.join(kolonlar)} FROM kararlar ORDER BY id")]
con.close()
if simdiki != onceki:
    GUNLUK.parent.mkdir(exist_ok=True)
    GUNLUK.write_text(json.dumps(simdiki, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    kayit(f"Gunluk guncellendi: {len(simdiki)} karar.")

sys.exit(0 if basarili else 1)
