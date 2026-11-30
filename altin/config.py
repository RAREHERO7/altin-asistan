import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Bulutta calisirken veritabani gecici bir dosyadir (ALTIN_DB ile verilir).
DB_PATH = Path(os.environ.get("ALTIN_DB") or ROOT / "veri" / "altin.db")
MODEL_DIR = ROOT / "veri"

# Ana veri: spot XAU/USD (HistData, uzun gecmis). Testler bunu kullanir.
SYMBOL = "XAUUSD_SPOT"

# Guncel veri icin yedek kaynak: Yahoo vadeli kontrat (son 2 yil), ayri saklanir.
YAHOO_SEMBOL = "XAUUSD"

# Gecici veri kaynagi: Yahoo'daki COMEX altin vadelisi (GC=F).
# Spot XAU/USD ile arasinda birkac dolarlik baz farki olur ama saatlik
# hareketler neredeyse aynidir. Araci kurumun kendi verisi (ornegin MT5)
# baglaninca bu kaynak degistirilecek.
YAHOO_TICKER = "GC=F"

# Islem maliyeti: ons basina dolar cinsinden alis-satis makasi.
# Perakende araci kurumlarda XAU/USD icin tipik aralik 0.20 - 0.35 $.
SPREAD_USD = 0.30
