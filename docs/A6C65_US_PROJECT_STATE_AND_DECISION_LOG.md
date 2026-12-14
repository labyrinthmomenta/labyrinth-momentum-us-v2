# A6c.65 — US V2 kaynak-gerçeklik denetimi ve proje devamlılık kaydı

**Durum:** ARAŞTIRMA / SOURCE-TRUTH REVIEW — üretim onayı değildir.  
**Kayıt tarihi:** 2026-12-15  
**Denetlenen main:** `de532b14c67f7d74a0a91c6ed2649880461ab34f`  
**Amaç:** Yeni sohbetlerde daha önce yapılan SEC/Nasdaq denetimlerinin unutulmasını, aynı kapsamın yeniden yapılmasını ve araştırma verisinin production onayıyla karıştırılmasını önlemek.

> **Önemli:** Bu belge, GitHub kaynak kodu/PR açıklamaları/raporlar ile kullanıcının adım 380'e kadar paylaştığı yerel çalışma çıktılarının bir dökümüdür. Git dışında tutulan runtime veritabanları, Aralık ayı ham Nasdaq dosyaları ve yerel SHA-256 makbuzları bu GitHub incelemesinde yeniden okunamadı. Bunların en son yerel doğrulamaları operatör çıktılarıyla temsil edilmektedir. Eski GitHub Actions artifact saklama süresi kalıcı değildir.

## 1. Daha önce tamamlanmış kontroller — kesinlikle sıfırdan tekrar etmeyelim

### A1 — 14 Ekim 2026, resmî Nasdaq directory capture / biçim denetimi

- `nasdaqlisted.txt` ve `otherlisted.txt` gerçek resmî kaynaklardan SHA-256/kaynak zamanı ile alındı.
- **13.287** satır: **4.556 INCLUDE adayı**, **7.721 EXCLUDE**, **1.010 REVIEW_REQUIRED**.
- Header/row/footer, flag, yinelenme, borsa ve kaynak zamanı denetimleri yapıldı.
- `INCLUDE` yalnız `EXPLICIT_COMMON_NAME_CANDIDATE`; **production_eligible=false**.
- Ana dal kanıtı: [A1 canlı audit](A1_LIVE_AUDIT.md) ve [kaynak makbuzları](audits/universe-2026-10-14.json).

### A4 — 14 Ekim 2026, resmî SEC × Nasdaq issuer eşleştirme

- [A4 PR #3](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/3) (hâlen **OPEN**, stack'te; **main'e birleştirilmiş değil**).
- 13.287 directory satırı, SEC `company_tickers_exchange.json` içindeki **10.451** ticker–issuer–exchange satırıyla eşleştirildi.
- 4.556 provisional INCLUDE'da **4.303 exact ticker+MIC SEC CIK adayı**, **253 eşleşmeyen**; REVIEW_REQUIRED'da 954/1.010; INCLUDE+REVIEW toplam **309** exact eşleşmeyen.
- **CIK şirket/issuer kimliğidir; tek başına pay-sınıfı/listed-security ID veya nihai uygunluk kanıtı değildir.**
- Kaynaklar A1 ile aynı gün ama farklı saat/SHA olduğu için birbirine karıştırılmadı.
- [A4 raporu](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/blob/65d6005b02767b818151a82e9e34b25a04548e5e/docs/A4_LIVE_SEC_AUDIT.md).

### A5k / A5q / A5r — bütün 13.287 satırın offline yeniden oynatılması

- [A5k PR #14](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/14): dondurulmuş Nasdaq/SEC kaynakları yeniden okunup **13.287 satırın tamamı** karar düzeyinde uzlaştırıldı; dokuz SEC issuer/class örneği de ayrıca kontrol edildi.
- [A5q PR #20](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/20): 13.287 satırlık risk/kanıt/karar kuyruğu; 21 tür uyuşmazlığı, XASE kapsam boşlukları ve LIEN/REFI gibi açık riskler bayraklandı.
- [A5r PR #21](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/21): **5.566 provisional INCLUDE+REVIEW kaydının 5.566'sı DENY, 0 ALLOW**; gerçek listed-security master, independent reviewer ve production gate eksiklikleri açık bırakıldı.
- Bunların tümü **önceki Ekim snapshot'ına dayalı kaynak/karar/doğrulama çalışmalarıdır**; `main` içinde bitmiş, yayınlanabilir resmî evren onayı değildir. A2–A5 stacked PR'ler henüz birleştirilmemiştir.
- [A5q ayrıntılı belge](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/blob/3b7db7f44af3a9d1a09485ddd662fd6d0b76455d/docs/A5Q_ALL_SOURCE_REVIEW_QUEUE.md), [A5r readiness-deny](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/blob/6d406e2fae439d6183242229ab66abc06cdf2b5a/docs/A5R_FINAL_RELEASE_READINESS_DENY.md).

### A5s / A5t / A5u — kaynaklı enstrüman politikası ve SEC filing kanıtları

- **16 Ekim 2026 kullanıcı kararı:** CEF hariç; **REIT/BDC ordinary/common**, bağımsız olarak doğrulanmış legal issuer ve listed-security class ile koşullu aday. **SPAC Class A ve ADR/ADS henüz genel politika olarak kararlaştırılmadı** (HOLD); preferred/ETF/unit/warrant/right/debt çıkarılır.
- [A5s PR #22](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/22): 20 SEC N-CEN orijinal form + bir TVC 10-K; 17 NYSE ortak-hisse ticker/class adayı, borsa ve ticker uyuşmazlıkları.
- [A5t PR #23](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/23): 16 BDC ve 3 REIT SEC belge incelemesi.
- [A5u PR #24](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/24): 40/40 SEC 8-K asıl belge SHA denetimi, 17 orijinal N-54A; **current BDC statüsü / onaylanmış listed-security kimliği sıfır**.
- Bu kanıtların toplanmış olması, tüm 1.010 inceleme vakasının nihai olarak kapatıldığı veya production ALLOW verildiği anlamına gelmez.
- [A5s politika/kanıt kaydı](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/blob/eb6daea56288716800129ca528690e07bf8e9e7c/docs/A5S_OFFICIAL_CEF_REIT_BDC_AND_NCEN_EVIDENCE.md).

### Aralık 2026 frozen directory ve A6c.53 sonrası gerçek fiyat araştırması

- **11 Aralık 2026 çalışma referansı**, iki resmî directory'den elde edilen ayrı snapshot: **13.330** kayıt; **4.493 INCLUDE adayı**, **7.795 EXCLUDE**, **1.042 REVIEW_REQUIRED**. Bu sayılar Ekim 13.287 sayısından farklıdır ve Ekim SEC eşleştirmesini otomatik olarak Aralık'a taşımaz.
- Frozen local plan: `runtime/reports/a6c52-step368-plan/universe_batch_plan.json`; SHA-256 `4deead85ccdad51d1d40500ae3c960514cea0779f52bddeb09afaaf3728cbf79`; local review SHA-256 `46d91be2b455d7c12f1be148e4cd8ccfcdbbb6fee2f6a2ea3cceef061c864175`.
- [PR #31](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/31) ve `src/research/us_full_universe_batches.py`: **4.493 adın tamamının kaynak/karar/alfabetik batch planı tutarlılığı** doğrulanır, 180 batch × en çok 25 sembol. **Bu, bütün 4.493 sembolün provider, security-class, OHLCV veya likidite bakımından doğrulandığı anlamına GELMEZ.**
- Gerçek Yahoo araştırma batch'leri as-of **2026-12-11**; hash-pinli, izole `runtime/research_full_universe/a6c53_2026-12-11_v1`; 253 tamamlanmış seans istenir, fiyat/ADV90 kontrolü yapılabilir. Kaynak DB/BIST production değiştirilmez.
- 11–14 Aralık yerel adım 369–379 günlükleri ve son adım 380 **operatör verisi**: **18/180 batch**, **450 işlenmiş**; **423 SUCCESS**, **26 DEFERRED_SHORT_HISTORY**, **1 AIRI gerçek gap**; **4.043 hiç işlenmemiş**. Operatörün 450 örneklemli fiyat/likidite audit'i: **266 PASS**, **157 FILTER_FAIL**, **27 DATA_INCOMPLETE** (26 deferred + AIRI).
- AIRI 2026-11-19 Yahoo OHLC eksik; [PR #35](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/35) tanılama ve [PR #36](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/36) ayrı unresolved karantina; `FAILED / DATA_QUALITY_ERROR` ve **0 fiyat satırı** korunur.
- Explicit provider aliases: AGM.A→AGM-A ([PR #34](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/34)), AKO.A→AKO-A ve AKO.B→AKO-B ([PR #37](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/37)). Bunlar `src/research/us_provider_symbol_map.py` içinde **yalnız üç exact research alias**, genel nokta→tire dönüşümü yoktur.
- Adım 380'de **BF.A ve BF.B** Batch 21'in provider mapping kontrolünde `UNRESOLVED` bulundu. **Batch 19–21'in hiçbirinde veri indirme/attempt yapılmadı**. Dolayısıyla 525 işlenmiş/3968 kalan rakamları henüz gerçekleşmiş değildir; kesin son kontrol noktası **450 / 4.043**.

## 2. Sadece kapsamı doğru ayıralım — ne doğrulandı / ne açık?

| Doğrulama nesnesi | Kapsam | Tamamlanma |
|---|---|---|
| Ekim Nasdaq source/parse/classification | 13.287 | **Evet, ilk kaynak incelemesi**; production onayı **hayır** |
| Ekim SEC ticker+MIC issuer eşleştirmesi | 13.287, 4.556 INCLUDE / 1.010 review | **Evet, A4 kayıtları mevcut**; 309 nonexcluded exact eşleşme eksik; CIK ≠ security class |
| Ekim 13.287 durum/evidence queue + deny-only replay | 13.287, 5.566 provisional/review | **Evet, stacked A5 PR'lerinde**; final ALLOW **0** |
| Aralık frozen plan & directory decision replay | 13.330 satır, 4.493 provisional include | **Evet, yerel hash ve canonical plan denetimi**; Aralık SEC/security-master ile 4.493 kimliği nihai onaylanmadı |
| Yahoo sembol eşleştirme | Üç özel alias; doğrudan semboller kod tarafından varsayılır | **Tüm 4.493 için bağımsız menkul kıymet kimliği doğrulanmış değil** |
| Gerçek fiyat geçmişi / 253-session | **450 işlenmiş** | **423 uygun tarihçe**, 26 short, 1 unresolved; kalan 4.043 henüz indirilmedi |
| Kapanış >$5 ve 90-session ortalama kapanış×adet >$1m | İlk 450 audit | 266 PASS, 157 FAIL, 27 INCOMPLETE; **evren geneline geçmez** |
| Kurumsal işlemler, PIT listed-security ID, gerçek approval & publisher | Tüm evren | **Açık**; production/scheduler/publication disabled |

## 3. Çakışma / teknik borç: ADR/ADS politikası

**Kritik:** Başlangıç planı ve 2026-10-16 A5s kararı ADR/ADS için evrensel INCLUDE izni vermemişti: kapsam dışı önerisi / HOLD. Buna karşılık [PR #37](https://github.com/labyrinthmomenta/labyrinth-momentum-us-v2/pull/37) NYSE AKO.A ve AKO.B'nin **American Depositary Shares** olduğunu SEC kanıtıyla gösterirken Aralık frozen `INCLUDE` araştırma planında bu iki sembol 253-session `SUCCESS` olarak tutuldu.

Bu, **fiyat veri toplamanın başarı durumuyla menkul kıymetin kapsam politikasına uygunluk onayının birbirinden farklı olması** bakımından önemli bir uyumsuzluk riskidir. AKO geçmişleri doğru indirilmiş olabilir ancak bu ADS'lerin nihai ordinary/common üretim evrenine alınmasını onaylamaz.

**Koruyucu karar:**
- Aralık frozen plan, geçmiş attempt receipt'leri ve araştırma SQLite **geriye dönük değiştirilmez**.
- Bu iki sembol `security_scope_policy=HOLD_REVIEW_REQUIRED` olarak *ayrı bir ileriye dönük policy review overlay'inde* incelenir; `download_status=SUCCESS` değiştirilmez.
- Aynı politika incelemesi Aralık adaylarının tümünde uygulanmadan **production universe veya tüm-piyasa Momentum/FIP sıralaması onaylanmaz**.
- Kullanıcının ADR/ADS politikası için açık kararı ve listelenmiş security-level bağımsız kanıtı gerekir.

## 4. Yeniden iş yapılmasını önleyen devam kararı

**YAPILMAYACAK**
1. Ekim'in 13.287 resmî Nasdaq/SEC/A5 incelemesini hiç yapılmamış sayıp sıfırdan aynı işlere başlamak.
2. Aralık 4.493 `INCLUDE` adayını 4.493 onaylı common stock/security ID ya da 4.493 doğrulanmış Yahoo fiyatı gibi göstermek.
3. Her noktalı sembole genel nokta→tire eşleştirmesi yapmak veya issuer CIK'ı kalıcı security_id kabul etmek.
4. AIRI'nin eksik fiyatını kaynaksız doldurmak, 26 kısa geçmişi başarıya çevirmek, frozen snapshot ve BIST production'ı değiştirmek.
5. ADS ve CEF/BDC/REIT statüsü netleşmeden bütün evreni production'a almak; kullanıcı onayı olmadan tüm batch'leri otomatik başlatmak.

**YAPILACAK — en küçük yeni çalışma**
1. **Mevcut kaynak/kanıtı yeniden kullan:** Ekim A4/A5 karar ve issuer kanıt kayıtlarını Aralık directory ile ayrı snapshot/provenance üzerinden *delta* karşılaştır; önce A5 stacked PR kaynaklarına bak. Bayraklar, eski SEC eşleşmeleri veya tarihsel issuer class yeni günün gerçekliği diye otomatik kabul edilmez.
2. **Yalnız eksik provider mapping envanteri:** Mevcut `src/research/us_provider_symbol_map.py` ve 4.493 sembollü hash-pinned local plan üzerinde **tek salt-okunur, no-network** dönüşümsüz mapping preflight yap. Bu, yeni bir resmî Nasdaq source veya SEC tam envanter tekrar çalışması değildir.
3. **BF.A / BF.B ve diğer unresolved:** Kaynaklı exact NYSE sınıf eşleştirmelerini tek PR/QA seti olarak çöz; policy eligibility'yi provider availability'den bağımsız tut. BF.A/B için henüz kesin/otomatik eşleştirme ya da veri yazma onaylanmaz.
4. **Ölçekleme daha sonra:** Önce 4.493 sembol mapping bulgusu + Ekim→Aralık evidence delta + ADR/ADS kapsam kararı; ardından küçük grup/maksimum üç batch motoruyla kontrollü pilot. Daha büyük kampanya/scheduler üretme kararı bu kanıt kapıları tamamlanınca ayrı güvenlik incelemesiyle alınır.
5. **Kaynak koruması:** Önceki GitHub Actions artifact'ları süreli, Git'e kaynak ham dosyaları konmamış. Yerel frozen 2026-12 ve SEC ham kaynak receipt'lerinin yedeklenmesi/erişilebilirliği ayrı doğrulanmalı.

## 5. Sohbetler arası çalışma kuralı / source of truth

Yeni US V2 sohbetinde önce bu belgeyi, sonra ana dal **HEAD**, açık A2–A5 PR serisini ve ilgili `runtime` operatör çıktılarını oku. Bu dosya bir teknik karar defteridir, yerel DB'nin/snapshot'ların yerine geçmez.

**Başlangıç sabitleri (son yerel rapor):**
- GitHub repository: `labyrinthmomenta/labyrinth-momentum-us-v2`
- Frozen as-of: `2026-12-11`, plan SHA `4deead85ccdad51d1d40500ae3c960514cea0779f52bddeb09afaaf3728cbf79`, review SHA `46d91be2b455d7c12f1be148e4cd8ccfcdbbb6fee2f6a2ea3cceef061c864175`
- Research DB: `runtime/research_full_universe/a6c53_2026-12-11_v1/research_market_data.db` (yerel, hash her yeni aşamada alınmalı)
- Orijinal pilot DB SHA `a4a85b4cb2b59746d40060bedd5c81d93a2b1d167f605b09f36ffa6d14c12f97` — değiştirilmez
- Adım 380: **450 processed = 423 SUCCESS + 26 DEFERRED + 1 AIRI FAILED**, 4.043 not attempted; `BF.A`, `BF.B` preflight'te bloke; hiçbir Batch 19–21 yürütülmedi.
- Fiyat filtresi (research): **son tamamlanmış close > $5**, **son 90 tamamlanmış seans ortalaması close×volume > $1.000.000**, eksik geçmiş FAIL/DATA_INCOMPLETE; **253 kapanış/seans** momentum geçmişi.
- Kod güvenlik sınırı: `config/us.json` BOOTSTRAP_ONLY, `config/us_daily_operations.json` PILOT_ONLY; live provider / cron / publisher OFF; **BIST V2.0.1 production değişmez**.
