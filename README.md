# Altın asistanı (deneme)

XAU/USD için 4 saatlik ufukta deneme sinyali üreten küçük bir döngü. Her 15 dakikada bir zamanlanmış görevle çalışır:

1. Son fiyat mumlarını çeker.
2. Eğitilmiş modelden, fiyatın 4 saat sonra daha yukarıda olma olasılığını alır.
3. Olasılık eşiklerin dışındaysa AL ya da SAT kararı verir ve bildirim gönderir.
4. Süresi dolan kararları puanlar; sonuçlar `durum/kararlar.json` dosyasında birikir.

**Bu bir denemedir.** Sinyaller gerçek parayla işlem için değildir. Model çıktısıdır, yatırım tavsiyesi değildir. Geçmiş sınama sonuçları gelecekteki sonucu göstermez.

## Dosyalar

- `canli_bulut.py` — tek tur
- `altin/` — veri çekme, model girdileri, karar ve puanlama, bildirim
- `veri/` — eğitilmiş model ve eşikleri
- `durum/kararlar.json` — sinyal günlüğü
- `.github/workflows/canli.yml` — zamanlama

Bildirim kanalı adları depoda yer almaz; gizli ayar olarak tanımlıdır.
