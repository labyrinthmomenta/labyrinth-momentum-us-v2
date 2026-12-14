# Labyrinth Momentum US V2

Durum (2026-12-15): Resmî ABD evreni ilk kaynak incelemesi ve A4–A5
SEC kanıt/karar denetimleri **daha önce yapıldı**; A4–A5 çalışmalarının çoğu
GitHub'da henüz main'e birleştirilmemiş, kaynakları korunmuş açık PR zinciridir.
11 Aralık 2026 dondurulmuş ayrı araştırma evreni 4.493 INCLUDE adayından oluşur;
18/180 batch üzerinde 450 sembol incelendi (423 SUCCESS, 26 kısa geçmiş,
1 çözümlenmemiş AIRI). Kalan 4.043 henüz fiyat geçmişi bazında işlenmedi.
Son yerel Adım 380, Batch 21'de BF.A/B sembol eşleştirmesi bulunamadığı için
19–21 batch'lerini başlatmadan durdu.

**Yeni sohbetlerde önce [proje devamlılık ve önceki doğrulama kaydını](docs/A6C65_US_PROJECT_STATE_AND_DECISION_LOG.md) okuyun.**
Burada Ekim 13.287 / Aralık 13.330 kayıtlarının farklı snapshot olduğu,
A1/A4/A5 kaynak doğrulaması ile 253-session Yahoo veri toplamanın farklı
güven kapıları olduğu ve önceki kararları tekrarlamamak gerektiği açıklanır.

Bu depo henüz canlı US screener değildir; yalnız açıkça seçilen araştırma
komutlarında veri indirilir. Production yayın, VCP ve zamanlanmış görevler
etkin değildir. BIST V2.0.1 production değiştirilmez.

- Mimari/core referansı: BIST V2.0.1, `c62d3d3a0bf41eaad4082373bb6c46a650a646fc`.
- US V1: yalnızca migration/regression referansı; kod taşınmadı.
- Kararlar ve uygulama sırası: [Başlangıç planı](docs/US_V2_BASLANGIC_PLANI.md).
- Taşınan dosyaların kaynak blob kimlikleri: [provenance](migration/provenance.json).
- Güncel resmi kaynak doğrulaması: [A1 canlı audit](docs/A1_LIVE_AUDIT.md).
- Önceki altyapı aşaması: [A1 durum raporu](docs/A1_UNIVERSE_STATUS.md).

Python 3.11+ ile proje kökünde:

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

`src/calculation` ve `src/indicators` BIST etiketinden alınmıştır.
Çekirdek gözlem sıralamasıyla çalışır; US seans doğrulaması ve adjustment
adapter'ı tamamlanmadan production için kullanılmamalıdır.
Kaynakta kalan BIST takvimi açıklaması provenance korunması için değiştirilmedi.

Runtime DB ve ham veri Git'e eklenmez. İleride dış depolamada sürümlü
snapshot + checksum + geri yükleme kontrolü kullanılacak.

Evren ön incelemesi ve SQLite kimlik şeması eklendi. İlk resmi Nasdaq dosyaları
14 Ekim 2026 tarihinde indirildi ve kaynak doğrulaması geçti. 13.287 kayıt üzerinde
4.556 aday, 7.721 kapsam dışı ve 1.010 inceleme kaydı belirlendi. Bu aday sınıflaması
production onayı değildir. Bu paragraftaki 53 test rakamı **2026-10-14 tarihli A1 aşamasına aittir**;
sonraki A6c kod/CI sonuçları için yukarıdaki proje devamlılık kaydına bakınız.
Production kapalı.
