"""Tek dosyalik SQLite hafiza: fiyatlar, kaynaklar, karar gunlugu, dersler."""
import sqlite3

import pandas as pd

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS mumlar (
    sembol   TEXT    NOT NULL,
    periyot  TEXT    NOT NULL,          -- '1h', '15m' ...
    ts       INTEGER NOT NULL,          -- mum acilis zamani, UTC epoch saniye
    acilis   REAL NOT NULL,
    yuksek   REAL NOT NULL,
    dusuk    REAL NOT NULL,
    kapanis  REAL NOT NULL,
    hacim    REAL,
    PRIMARY KEY (sembol, periyot, ts)
);

-- Bilgi hafizasi: okunan her haber / analiz / veri aciklamasi.
-- Haber ve tahminlerde ts_yayin zorunludur (geri testte "gelecegi gorme"
-- hatasini onler); zamana bagli olmayan egitim iceriginde bos kalabilir.
CREATE TABLE IF NOT EXISTS kaynaklar (
    id         INTEGER PRIMARY KEY,
    tur        TEXT NOT NULL,           -- 'egitim', 'haber', 'tahmin'
    ts_yayin   INTEGER,
    ts_eklendi INTEGER NOT NULL,
    url        TEXT UNIQUE,
    kaynak_adi TEXT,
    baslik     TEXT,
    ozet       TEXT,
    etiketler  TEXT,                    -- virgulle ayrilmis: fed, enflasyon, jeopolitik ...
    yon_etkisi REAL,                    -- -1 (altin icin olumsuz) .. +1 (olumlu)
    guven      REAL                     -- 0 .. 1
);

-- Kural defteri: kaynaklardan cikarilan islem kurallari ve test durumlari.
CREATE TABLE IF NOT EXISTS kurallar (
    kod              TEXT PRIMARY KEY,
    ad               TEXT NOT NULL,
    kaynak           TEXT,              -- hangi kaynak / bolumler
    kosul            TEXT,
    giris            TEXT,
    zarar_kes        TEXT,
    hedef            TEXT,
    kaynagin_verdigi TEXT,              -- kaynakta acikca soylenen sayilar
    varsayim_gereken TEXT,              -- kaynagin vermedigi, bizim secmemiz gereken
    kodlanabilirlik  TEXT,              -- yuksek / orta / dusuk
    durum            TEXT DEFAULT 'test edilmedi',
    test_sonucu      TEXT
);

-- Deneyim hafizasi: verilen her sinyal ve sonradan olculen sonucu.
CREATE TABLE IF NOT EXISTS kararlar (
    id           INTEGER PRIMARY KEY,
    ts           INTEGER NOT NULL,      -- sinyal mumunun kapanisi = giris mumunun acilisi (UTC)
    periyot      TEXT    NOT NULL,
    karar        TEXT    NOT NULL CHECK (karar IN ('AL', 'SAT')),
    guven        REAL,                  -- modelin 'yukari' olasiligi
    bitis_ts     INTEGER NOT NULL,      -- planlanan cikis; ayni yonde yeni sinyal gelirse uzar
    giris        REAL,                  -- giris mumunun acilis fiyati (veri kaynagi fiyati)
    cikis        REAL,
    spot_fiyat   REAL,                  -- sinyal anindaki spot fiyat (bilgi)
    spot_makas   REAL,
    beklenen_oynama REAL,               -- dolar, ufuk boyunca tipik hareket
    gerekce      TEXT,
    model_surumu TEXT,
    sonuc_ts     INTEGER,               -- puanlandigi an; acikken NULL
    sonuc_getiri REAL,                  -- makas dusulmus; geri testteki gibi mum acilislariyla
    dogru        INTEGER,
    spot_cikis   REAL,                  -- kapanis bildirimi anindaki spot fiyat
    spot_getiri  REAL                   -- sinyalin ulastigi andan kapanis bildirimine, spot fiyatla, makas dusulmus
);

CREATE TABLE IF NOT EXISTS durum (
    anahtar TEXT PRIMARY KEY,
    deger   TEXT
);
-- Puanlanan kararlardan cikarilan dersler; sonraki kararlara girdi olur.
CREATE TABLE IF NOT EXISTS dersler (
    id        INTEGER PRIMARY KEY,
    ts        INTEGER NOT NULL,
    metin     TEXT    NOT NULL,
    karar_ids TEXT,
    agirlik   REAL DEFAULT 1.0
);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    return con


def mum_yaz(con, sembol: str, periyot: str, df: pd.DataFrame) -> int:
    """df: ts, acilis, yuksek, dusuk, kapanis, hacim kolonlari. Var olan mumu gunceller."""
    rows = [
        (sembol, periyot, int(r.ts), r.acilis, r.yuksek, r.dusuk, r.kapanis, r.hacim)
        for r in df.itertuples(index=False)
    ]
    con.executemany(
        "INSERT OR REPLACE INTO mumlar VALUES (?,?,?,?,?,?,?,?)", rows
    )
    con.commit()
    return len(rows)


def mum_oku(con, sembol: str, periyot: str) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT ts, acilis, yuksek, dusuk, kapanis, hacim FROM mumlar "
        "WHERE sembol = ? AND periyot = ? ORDER BY ts",
        con,
        params=(sembol, periyot),
    )
    df.index = pd.to_datetime(df["ts"], unit="s", utc=True)
    df.index.name = "zaman"
    return df
