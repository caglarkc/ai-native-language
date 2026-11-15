# Proje durumu ve devam kaydı

Güncel durum: F00/G00, F01/G01, F02/G02 ve F03-T01/T02 main üzerinde tamamlandı. Son doğrulanmış main `793dbcfd587da4dc262e06f3c24e43b561df2822`; [PR #32 merge ve smoke](https://github.com/caglarkc/ai-native-language/pull/32#issuecomment-6842139319) doğrulandı. F03-T03 [PR #34](https://github.com/caglarkc/ai-native-language/pull/34) bağımsız ajan incelemesinden geçti ve yönetici içerik kabulü verdi; son metadata/CI ve merge bekliyor. T04 hazır, G03–G15 not_run. Güncel ayrıntılar en alttaki çalışma kayıtlarındadır.

## Tarihsel hazırlık anlık görüntüsü

- Hazırlık tarihi: 2026-11-13.
- Repo: https://github.com/caglarkc/ai-native-language (private).
- Yerel yol: /Users/caglarkc/Desktop/GitHub/ai-native-language.
- Ürün çalışması: başlamadı.
- Sonraki faz: F00.
- Görevler: 76 başlangıç görevi planned; G00–G15 not_run.
- Tamamlanan hazırlık: repo, plan aktarımı, konsey arşivi, yönetici promptu, iş akışı şablonları ve plan tutarlılık CI'si.
- Hazırlık, F03 veya başka ürün kapısının geçtiği anlamına gelmez.
- Hazırlık için 1 salt okunur Terra/high incelemeci kullanıldı; ürün alt ajanı/eğitim/GPU kiralama başlatılmadı.
- Alt ajan hedefi: GPT-6.1 Terra / high / Fast. Fast etkinliği başlangıç oturumunda doğrulanacak.
- Aktif yazıcı: hazırlık oturumu bitince yok.
- Açık çalışma: yönetici ilk atamada remote, temiz main, hazırlık PR merge'i ve CI sonucunu doğrular.
- Branch protection: GitHub HTTP 403 döndürdü; özel repoda koruma için Pro veya public repo gerekiyor. Görünürlük/fatura değiştirilmedi. Main koruması etkin değil; PR, bağımsız ajan incelemesi ve CI disiplini operasyonel uygulanacak.

## Sonraki somut işler

1. Yönetici prompts/MANAGER_START.md ve AGENTS.md'yi okur.
2. Salt okunur plan denetimi ile F00 kapsam/başarı/bütçe hazırlığını Terra/high alt ajanlara verir.
3. Tek yazıcı entegrasyon ajanı ilk hazır görevlerin issue ve branch düzenini kurar.
4. G00 kanıtlanmadan büyük eğitim veya bağımlı ürün uygulamasına geçilmez.

## Oturum devri alanları

Yönetici bu bölümü entegrasyon ajanına güncelletir: doğrulanan main SHA, aktif görevler, issue/PR bağlantıları, ajan kimlikleri ve gözlenen ayarlar, yazıcı kilidi, kapanan kapılar ve kanıtları, başarısız deneyler, dış engeller, bir sonraki somut komut/iş.

## Hazırlık doğrulaması

Yerel plan-integrity kontrolü geçti (16 faz, 76 görev, 16 kapı, 17 hedef). Bağımsız Terra/high incelemesinin merge sonrası kayıt bulgusu giderildi. Bu dosya hazırlık PR’ının merge öncesi durumudur; son merge SHA ve GitHub CI/smoke sonuçları ilgili PR takip yorumunda doğrulanır. Ürün testleri henüz çalıştırılmadı.

## F00 çalışma kaydı — 2026-11-13

- Doğrulanan başlangıç main: `1edd2eaf59c8cd477ee5088289c0209579765cf4`; [PR #2 merge ve smoke kaydı](https://github.com/caglarkc/ai-native-language/pull/2#issuecomment-6837532824); [main CI başarılı](https://github.com/caglarkc/ai-native-language/actions/runs/43319041039).
- F00-T01: [issue #3](https://github.com/caglarkc/ai-native-language/issues/3), [PR #4](https://github.com/caglarkc/ai-native-language/pull/4) üzerinde bağımsız incelemeden geçti; sözleşme ve kontrol kanıtı `docs/evidence/F00-T01-scope.md`. Merge ve son CI bekleniyor. F00-T02 hazır; T03–T04 önkoşullarını bekler. G00–G15 `not_run`; ürün testi/eğitim çalıştırılmadı.
- Koordinatör ve üç alt ajanla kapasite toplam 4; alt ajanlar GPT-6.1 Terra/high. Fast için araç şemasında anahtar bulunmuyor, etkinliği doğrulanmadı. Plan ve kapsam araştırması salt okunur; tek checkout yazıcı kilidi entegrasyon ajanında. Sabit head incelemesinde yazıcı bekler.
- Main branch API koruma etkin değil gösteriyor; protection/rulesets ayrıntıları 403 döndürüyor. PR, CI ve bağımsız ajan incelemesi operasyonel disiplin olarak uygulanır; ayrı insan onayı olduğu iddia edilmez.
- Yerel envanter: Apple M4, 10 CPU çekirdeği, 16 GiB RAM, 8 çekirdekli Metal GPU; Python 3.14.4 mevcut, Java runtime ve mevcut Python ortamında torch bulunamadı, varsayılan Hugging Face/torch cache dizinleri yok. Kurulum veya model indirme yapılmadı; bu envanter eğitim uygunluğunu kanıtlamaz.
- Yeni harcama için bütçe henüz verilmedi; yeni ücretli eğitim veya bulut harcaması açılmadı. Başarısız deney yok. Sonraki iş: T01 son metadata incelemesi ve CI, ardından yetkili merge; sonra T02 bütçe/eşik sözleşmesi. Kapsam adaylarının uyumluluğu ve veri/yayın hakları henüz kanıtlanmadı.

## F00-T02 çalışma kaydı — 2026-11-13

- Doğrulanmış main `3793eadf4bc403f506154180e516c87de54f17d7`; [F00-T01 merge ve smoke](https://github.com/caglarkc/ai-native-language/pull/4#issuecomment-6837628515). F00-T01 tamamlandı; [F00-T02 issue #5](https://github.com/caglarkc/ai-native-language/issues/5), [PR #6](https://github.com/caglarkc/ai-native-language/pull/6) bağımsız incelemeden geçti; son metadata kontrolü ve CI ardından merge bekliyor. T03 ready, T04 planned; G00–G15 not_run.
- Yeni parasal harcama 0; yerel, yetkili kaynaklarla sınırlı deney için ölçüm öncesi sınırlar ve kabul politikası hazırlanıyor. GPU zamanının muhafazakâr duvar üst sınırı gerçek kernel süresi olarak etiketlenmez; ölçümler henüz yapılmadı.
- Tek yazıcı entegrasyon ajanı; sabit head incelemesinde bekler. Terra/high alt ajanlar; Fast şemada yok ve doğrulanmadı; toplam eşzamanlı kapasite yönetici dahil 4. Henüz eğitim, ürün testi veya başarısız deney yok. Sonraki iş: T02 son metadata incelemesi ve CI, ardından yetkili merge; sonra T03 veri ve teslim hakları sözleşmesi.

## F00-T03 çalışma kaydı — 2026-11-13

- Doğrulanmış main `49ec2756a3d34790703d0046f6db52ceefa48144`; [F00-T02 merge ve smoke](https://github.com/caglarkc/ai-native-language/pull/6#issuecomment-6837671885). F00-T01/T02 tamamlandı. [F00-T03 issue #7](https://github.com/caglarkc/ai-native-language/issues/7), [PR #8](https://github.com/caglarkc/ai-native-language/pull/8) bağımsız incelemeden geçti; son metadata/CI ve merge bekliyor. T04 ready, G00–G15 not_run.
- Hiçbir dış model/veri seçilmiş, indirilmiş, kullanılmış veya yayımlanmış değil. Özel veri eğitimi, üçüncü taraf aktarımı ve yayın için yetki varsayılmıyor. Yeni harcama 0; eğitim veya ürün testi yok.
- Tek yazıcı entegrasyon ajanı; sabit head incelemesinde bekler. Alt ajanlar Terra/high, Fast doğrulanmadı; toplam eşzamanlı kapasite yönetici dahil 4. Sonraki iş T03 son metadata kontrolü ve CI, yetkili merge, ardından T04 risk ve karar kaydı.

## F00-T04 çalışma kaydı — 2026-11-13

- Doğrulanmış main `44be97a412efebff98f11e67f3cd52b13d205af3`; [T03 merge/smoke](https://github.com/caglarkc/ai-native-language/pull/8#issuecomment-6837700972). [T04 issue #9](https://github.com/caglarkc/ai-native-language/issues/9), `docs/F00-T04-risks-gate` dalında; T04 ve G00 bağımsız incelemeden geçti; son metadata/CI ve merge bekleniyor. G01–G15 not_run.
- Açık riskler, D01–D12 sahiplikleri ve F02 split/F07 dönüşüm sınırı `docs/contracts/risk-register.json`; `docs/evidence/G00-review.md` bağımsız incelenmiş sözleşme kapısı kanıtı.
- Tek yazıcı entegrasyon ajanı; sabit head incelemesinde bekler. Alt ajanlar Terra/high, Fast doğrulanmadı; toplam eşzamanlı kapasite yönetici dahil 4. Yeni harcama 0; eğitim, ürün testi veya başarısız deney yok. Sonraki iş T04/G00 metadata kontrolü ve CI, yetkili merge, sonra F01-T01 araştırma sözleşmesi.

## F01-T01 çalışma kaydı — 2026-11-13

- Main `22b3a965f41564bca6a19dc67f7dea2f27d13502`; [G00 merge ve smoke](https://github.com/caglarkc/ai-native-language/pull/10#issuecomment-6837749174). [F01-T01 issue #11](https://github.com/caglarkc/ai-native-language/issues/11), [PR #12](https://github.com/caglarkc/ai-native-language/pull/12) bağımsız incelemeden geçti; son metadata/CI ve merge bekliyor. G01–G15 not_run.
- Yerel CPU mikro deneyleri `F01-T01-local-001`–`006` ve altı test yapıldı; ilk üç yöntem eksikleri nedeniyle karşılaştırma kanıtı değil, son byte sonuçları küçük ve temsile yanlı corpus içindir, ürün veya öğrenme/GPU üstünlüğü değil. Tam yöntem ve sınırlar `docs/evidence/F01-T01-representation.md`. Ürün uygulaması/eğitim yapılmadı, dış artefakt indirilmedi, yeni harcama 0.
- Tek yazıcı entegrasyon ajanı; sabit head incelemesinde bekler. Alt ajanlar Terra/high, Fast doğrulanmadı; toplam kapasite yönetici dahil 4. Sonraki iş son metadata incelemesi, CI ve yetkili merge; sonra F01-T02 Java frontend araştırması.

## F01-T02 çalışma kaydı — 2026-11-13

- Main `f24f5e2237c7719a34e4a4345f9531aef97e00fb`; [T01 merge/smoke](https://github.com/caglarkc/ai-native-language/pull/12#issuecomment-6837835092). [F01-T02 issue #13](https://github.com/caglarkc/ai-native-language/issues/13), [PR #14](https://github.com/caglarkc/ai-native-language/pull/14) bağımsız incelemeden geçti; son metadata/CI ve merge bekliyor; G01 not_run.
- Temurin JDK ilk kez lisans koşulları incelenmeden çalıştırıldı; sıra ihlali ve ilk koşunun kanıt dışı tutulması `docs/evidence/F01-T02/source-review.md` dosyasında kayıtlı. Sonraki hak incelemesinden sonra javac bağlama, çalışma davranışı, eksik bağımlılık ve bozuk kaynak kontrolü sekiz adımda geçti. Bu AST kaynak çıktısı veya OpenRewrite kanıtı değildir.
- 48 indirilen OpenRewrite transitif adayların kaynak ve hash envanteri `docs/evidence/F01-T02/dependencies.json`; 41 tek-sürüm manuel classpath ile gerçek LST parse/print ve tip deneyleri çalıştı; effective tree doğrulanmadı. JDK/Maven `.agent-local/f01-t02` içindedir, toplam iş alanı yaklaşık 570 MiB; yeni ücret yok.
- Tek yazıcı entegrasyon ajanı; Terra/high alt ajanlar, Fast doğrulanmadı, toplam kapasite yönetici dahil 4. Sonraki iş: F01-T02 son metadata/CI ve yetkili merge; ardından F01-T03 model araştırması için yazıcı devri.

## F01-T03 çalışma kaydı — 2026-11-13

- Doğrulanan main `7fcde4474a1be5903176acd223fb6f6ce15d7a06`; [T02 merge/smoke](https://github.com/caglarkc/ai-native-language/pull/14#issuecomment-6838023581). [F01-T03 issue #15](https://github.com/caglarkc/ai-native-language/issues/15); [PR #16](https://github.com/caglarkc/ai-native-language/pull/16), araştırma branch'i `research/F01-T03-model-serving`; bağımsız sabit-head inceleme geçti, son metadata/CI ve merge bekliyor. T04 ready, G01–G15 not_run.
- İki model, aynı dört dar sentetik görev; 0.6B/1.7B exact 1/4. Yerel bellek/gecikme ve özel head aktarımı [kanıt](../evidence/F01-T03-model-serving.md); ürün başarısı değildir. Tek-token VJP hatası, başarısız yüksek hız ve iki değişkenli varyant ile yanlışlıkla başlatılıp kesilen üçüncü iyileştirme sınır ihlali kaydedildi. İlk pip hazırlıklarında cache/TMPDIR sapmaları ve ölçülmeyen süreler kaydedildi; genel önbellek silinmedi. Yeni ücret 0.
- Tek yazıcı model research agent; inceleme sırasında bekleyecek. GPT-6.1 Terra/high, Fast araç arayüzünde doğrulanmadı. Yeni GPU kernel süresi ölçülmedi; watchdog duvar üst sınırı ayrı. 0.6B yerel ağırlık ve repo içi cache saklı; 1.7B ve sentetik checkpointler hash kaydı sonrası temizlendi. İnceleme [ajan raporu](https://github.com/caglarkc/ai-native-language/pull/16#issuecomment-6838258014) ve [takip incelemesi](https://github.com/caglarkc/ai-native-language/pull/16#issuecomment-6838275178); insan onayı değildir. Sonraki iş son metadata/CI kontrolü, yönetici merge kararı ve merge sonrası smoke; ardından T04 semantik envanteri.

## F01-T04 çalışma kaydı — 2026-11-13

- Doğrulanmış başlangıç main `1a504994b7dce79d0b074b2e1cb2d43c4ad49123`; [T03 merge ve smoke](https://github.com/caglarkc/ai-native-language/pull/16#issuecomment-6838294627). [F01-T04 issue #17](https://github.com/caglarkc/ai-native-language/issues/17), `research/F01-T04-semantic-inventory` dalı; sabit head `c5de17859de999ac50e0093b6060586076120184` [bağımsız ajan incelemesinden](https://github.com/caglarkc/ai-native-language/pull/18#issuecomment-6841236294) sınırlı envanter olarak geçti; son metadata/CI ve merge bekliyor. T04 `completed`, T05 `ready`; G01–G15 `not_run`.
- 17 × 12 alan özeti, planın 79 alt gereksinimi için 1.343 hedef kaydı ve 17 × 17 değerlendirilmemiş aktarım yönü; çoğu alt kayıt için resmi kaynak/uygulanabilirlik açık boşluk; dört yetenek ayrı `unverified`. D08/D11 seçenekleri, kaynak sürümü sınırları ve sonraki deneyler araştırma kaydıdır; ürün semantiği veya mimari kararı değildir.
- Tek yazıcı semantik araştırmacısı GPT-6.1 Terra/high; Fast araç şemasında yok, doğrulanmadı. Sabit head incelemesinde yazıcı bekler. İndirme, kurulum, model çalıştırması veya yeni ücret yok; önceki cache korunur. Sonraki iş: metadata incelemesi ve CI, uygun merge/smoke; sonra F01-T05. R01 açık ve 1.322 alt gereksinim araştırma boşluğu sürüyor.

## F01-T05 çalışma kaydı — 2026-11-13

- Başlangıç main `320b338ef46f69c7b56a18d9dc6821390cd541c2`; [T04 merge/smoke](https://github.com/caglarkc/ai-native-language/pull/18#issuecomment-6841260702); [issue #19](https://github.com/caglarkc/ai-native-language/issues/19), `research/F01-T05-budget`. Ön kayıt ve sabit kod remote `5fd195da523b99fdfc369513169c334ff6dc08ec`, ölçümden önce yöneticice doğrulandı. T05 kanıtı ve D10/D12 bağımsız inceleme bekler; G01 not_run.
- Tek sentetik yerel koşu 10 adım, checkpoint eşitliği ve sınırlı trainable anahtar oracle'larını sağladı. Süre ve bellek kapsamları, fiyat senaryoları ve bilinmeyen tam eğitim/veri maliyeti [kanıtta](../evidence/F01-T05-budget.md). Yeni harcama 0; önceden kurulu ortamın amortismanı, elektrik ve cihaz maliyeti bilinmiyor. Checkpoint incelemeye kadar Git dışında korunuyor.
- Tek yazıcı budget research ajanı GPT-6.1 Terra/high; Fast doğrulanmadı. Sabit head bağımsız incelemesinde yazıcı bekler. T03 1/4 ve VJP hatası, T04 1.322 açık alt gereksinim ve dış GPU maliyeti bilinmezliği sürer. Sonraki iş: bağımsız inceleme, CI ve yönetici merge kararı, ardından ayrı G01 değerlendirmesi; [indeks](../evidence/G01-index.md) kapı geçişi değildir.

## G01 bağımsız değerlendirme — 2026-11-13

- [Bağımsız Terra/high ajan incelemesi](https://github.com/caglarkc/ai-native-language/pull/20#issuecomment-6841347175) `c83d9333cf57e2d2df11638eefdfc50c500c5029` üzerinde T05 ve G01 araştırma kriterini geçti; yönetici kabul etti. F01 tamamlandı, G01 geçti; F02 ve F02-T01 hazır, G02–G15 not_run. Bu ayrı insan onayı veya ürün/mimari tamamlanması değildir. PR merge ve CI bekler.
- 1.322 alt gereksinim boşluğu, 289 aktarım yönü, model 1/4 exact, tek-token VJP ve serving eksikleri, R01, tam eğitim/veri maliyeti ve veri/yayın hakları açık. [Kapı raporu](../evidence/G01-index.md) sınırları ve bağımsız tekrar ölçümünü içerir. A100 fiyat senaryosu saatlik $2.09 Secure Cloud ile düzeltilmiştir.
- Yazıcı metadata güncellemesinden sonra sabit head incelemesi için bekler; checkpoint merge onayına kadar korunur. Sonraki iş yönetici diff/CI/merge kararı ve sonrası F02.

## F02-T01 çalışma kaydı — 2026-11-13

- Başlangıç main `d872833820322cd3f5d05805ad8969c950101ac1`; [G01 merge ve smoke](https://github.com/caglarkc/ai-native-language/pull/20#issuecomment-6841368288). [Issue #21](https://github.com/caglarkc/ai-native-language/issues/21), `docs/F02-T01-architecture-decisions` dalı. F02 sürüyor; T01 bağımsız incelemeden geçti, T02 hazır, T03–T04 planlı, G02–G15 `not_run`; PR merge bekliyor.
- [D01–D12 karar paketi 0.1](../decisions/F02-T01-architecture.md) yalnız sınırları belirli prototip seçimlerini kaydeder; temsil kazananı, güçlü baseline, ürün modeli, özel serving ve gerçek eğitim bütçesi açık. [Kanıt ve kapsam](../evidence/F02-T01-architecture.md). F01 semantik boşlukları ve R01 sürer.
- Tek yazıcı mimari entegrasyon ajanı GPT-6.1 Terra/high, Fast doğrulanmadı. İçerik head `7f94bda09fb98c636e39c24461310da1b8195e0c` [bağımsız ajan incelemesinden](https://github.com/caglarkc/ai-native-language/pull/22#issuecomment-6841459805) geçti; aynı hesap incelemesi ayrı insan onayı değildir. Metadata head inceleme ve CI bekler; sonraki yazıcı plan_revision bekliyor. Yeni deney, indirme, ürün testi veya nakit harcama yok. Sonraki iş PR son kontrol/merge ve smoke, sonra T02, T03 ve T04. G02 bu paketle kapanmaz.

## F02-T02 çalışma kaydı — 2026-11-13

- Başlangıç main `9bca62bf46f4e314ac0589526429ef9ea78e7aac`; [F02-T01 merge/smoke](https://github.com/caglarkc/ai-native-language/pull/22#issuecomment-6841470878). [Issue #23](https://github.com/caglarkc/ai-native-language/issues/23), `docs/F02-T02-plan-revision`; plan 1.1 ve [kanıt](../evidence/F02-T02-plan-revision.md) incelemede. T03–T04 planlı; G02–G15 not_run.
- F02-T04 mühürlemesi F07 dönüşümü ve eğitimden önce; F03-T01 mevcut repo kanıtını tazeler. 17 dil, F00 eşikleri ve ürün hedefi korunur; takvim ve tam eğitim maliyeti bilinmiyor. Yeni indirme, GPU deneyi, ürün testi veya harcama yok.
- Tek yazıcı plan revision ajanı, GPT-6.1 Terra/high; Fast araç arayüzünde yok/doğrulanmadı. Sonraki iş: sabit head bağımsız inceleme ve CI, ardından yönetici merge kararı; T03 ve T04 ayrı görevlerdir.

## F02-T02 bağımsız inceleme — 2026-11-13

- [PR #24 bağımsız Terra/high ajan incelemesi](https://github.com/caglarkc/ai-native-language/pull/24#issuecomment-6841513462) içerik head `0b511c1981569ee0f87f9397e38979f6d7a7bff4` üzerinde PASS; iki P2 düzeltildi, açık P1/P2 yok. Bu ayrı insan onayı değildir. T02 tamamlandı, T03 hazır; G02–G15 not_run. Metadata head ve CI incelemesi, yönetici merge kararı ve merge sonrası smoke bekliyor.
- Sonraki yazıcı `schema_contract` F02-T03 için bekliyor; tek checkout kilidi metadata kontrolünden sonra yönetici tarafından devredilir. Fast araç arayüzünde yok ve doğrulanmadı; yeni ürün testi, eğitim veya harcama yok.

## F02-T03 sözleşme taslağı — 2026-11-13

- Başlangıç main `d5f930442f41575b4e6fff6dc9293d81d3a5020b`; [T02 merge/smoke](https://github.com/caglarkc/ai-native-language/pull/24#issuecomment-6841524530); [issue #25](https://github.com/caglarkc/ai-native-language/issues/25). Şema, API, işlem, trace, model, Java, hedef/platform ve fixture sınırları ile gelecekteki oracle örnekleri taslaktır. Şema dondurulmuş, T03 tamamlanmış veya G02 geçmiş değildir.
- Öneri ve resmi kaynaklar bağımsız inceleme bekler; hedef ve fixture davranışı sonraki kapılarda doğrulanır. T04 bu iş tamamlanana kadar planlı. Yeni ürün testi, kurulum, eğitim, GPU veya ücretli harcama yok.
- Tek yazıcı schema_contract, GPT-6.1 Terra/high; Fast doğrulanmadı. Sabit head bağımsız tasarım incelemesi sırasında yazıcı bekler. T03'ü sabit head üzerinde bağımsız değerlendir; bulgular kapanmadan tamamlandı sayma.

## F02-T03 inceleme düzeltmeleri — 2026-11-13

- `f7598b4acdbb8a0ecacca3c1e75c9737ac3e95bb` üzerinde iki bağımsız inceleme dondurmayı reddetti. Dört P1 ve kabul edilen P2 bulguları [kanıtta](../evidence/F02-T03-contract-draft.md) ve ilgili sözleşmelerde düzeltildi; bu kayıt yeni head için inceleme PASS'i değildir. T03 `in_review`, commit alanı null; T04 planned, G02–G15 not_run.
- Olay kimliği ve geri kurma, rollback payload hash, WAL/ledger recovery, modelden bağımsız core bundle, ayrı candidate tabloları, staging/R/migration ve 17 dil profil sınırları yeni sabit head'de yeniden incelenecek. Saf Java oracle'ı ve F05 sonrası etkili oracle ayrıldı; G09 ve full G12 kapsamı korunur.
- Statik plan/kapsam, örnek paket ve örnek event kontrolleri geçti; bunlar gerçek codec/semantik/crash/model/platform testleri değildir. Yeni ücretli kaynak, GPU veya ürün deneyi yok. Tek yazıcı schema_contract GPT-6.1 Terra/high; Fast doğrulanmadı. Bağımsız yeniden incelemede yazıcı bekler.

## F02-T03 yeniden inceleme düzeltmesi — 2026-11-13

- Profil incelemesi `a3dcbeed717e902facaa58ed53ae2d4e0858d35e` için önceki profil P2'lerini kapattı; core incelemesi önceki düzeltmeleri uygun buldu ve iki yeni bulgu bildirdi. Snapshot/manifest ve yeni WAL dosya adları için COMMIT öncesi parent dizin fsync koşulu ile API `operation` ayırıcısı düzeltildi; ayrıntı [kanıtta](../evidence/F02-T03-contract-draft.md). Yeni head için core delta incelemesi beklenir.
- Örnek statik helper genel olay doğrulayıcısı değildir; eksik event negatif kontrolleri F06 not_run oracle'larıdır. T03 in_review, commit null; G02 not_run. Yeni ürün testi, GPU veya ücretli kaynak kullanılmadı.

## F02-T03 kabul ve sonraki iş — 2026-11-13

- [PR #26 bağımsız ajan inceleme kaydı](https://github.com/caglarkc/ai-native-language/pull/26#issuecomment-6841771708): core `4670eedba182c96d060ee74b4526ccff686940bb` ve profil `a3dcbeed717e902facaa58ed53ae2d4e0858d35e` PASS, açık P1/P2 bildirilmedi. Aynı hesap bağımsız ajan incelemesi ayrı insan onayı değildir. T03 tamamlandı; son metadata head ve CI kontrolü, yönetici merge kararı ve merge sonrası smoke bekler.
- T04 hazır; G02–G15 not_run. Şema/API/profil 0.1 normatif tasarım kararıdır, ürün implementasyonu, hedef uyumluluğu, gerçek model veya crash testi kanıtı değildir. Sonraki görev T04 split/kör manifest mühürlemesidir. Tek yazıcı metadata için schema_contract GPT-6.1 Terra/high; Fast doğrulanmadı.

## F02-T04 ön kayıt — 2026-11-13

- Başlangıç main `3054d3b5eca18c77a3a63d854d5aa69c47f35e2f`; [T03 merge ve smoke](https://github.com/caglarkc/ai-native-language/pull/26#issuecomment-6841792268). [T04 issue #27](https://github.com/caglarkc/ai-native-language/issues/27), `data/F02-T04-split-seal`. T04 in_progress, G02–G15 not_run.
- [Ön kayıt](../data/F02-T04-preregister.md) ve [gerçek üç açık kaynak dosyasının hash/hak adayları](../data/F02-T04-public-sources.json) yalnız ön hazırlıktır. Fiili kör rezerv ve bütün splitler üzerinde sızıntı denetimi henüz yok; üç dosya 96 pilot veya final benchmark değildir. Kaynak dosyaları `data/raw/` altında Git dışıdır. Yeni ücret ve GPU yok.
- Tek yazıcı split_design GPT-6.1 Terra/high, Fast doğrulanmadı. Sabit ön kayıt commit ve push sonrası yönetici yazıcı kilidini bağımsız temiz bağlamlı emanetçiye devredecek; o final kaynak rezervini hazırlayıp içerik göstermeyen kanıt iletecek. Paylaşılan hesapta bu prosedürel körlüktür, bağımsız insan veya teknik erişim koruması iddiası değildir. Ardından bütün kaynaklarda gerçek denetim ve bağımsız inceleme gerekir.

## F02-T04 mühürlü rezerv ve inceleme — 2026-11-13

- Başlangıç main `3054d3b5eca18c77a3a63d854d5aa69c47f35e2f`; [issue #27](https://github.com/caglarkc/ai-native-language/issues/27), [PR #28](https://github.com/caglarkc/ai-native-language/pull/28). T04 `in_review`, commit null; G02–G15 not_run. [Split indeksi](../data/F02-T04-dataset-split-manifest.md), [görev kanıtı](../evidence/F02-T04-split.md), [G02 hazır kanıt indeksi](../evidence/G02-index.md).
- Emanetçi 3 aile/12 dosya gerçek kör rezervi ve sızıntı denetimini kaydetti. `bd73d51ff7a8a9f46efc665c41478387569f313c` için [bağımsız seal_review ajanı](https://github.com/caglarkc/ai-native-language/pull/28#issuecomment-6841985915) PASS bildirdi; ayrı insan onayı değildir. Hak sırası olayı, 4 dosya karantinası ve sayım/semantik sınırlar kayıtlıdır. F07 görev/oracle ve F10 final N belirlemesi yapılmadı.
- Tek yazıcı split_design GPT-6.1 Terra/high, Fast doğrulanmadı; private materyal açılmadan public entegrasyon ve testler sürüyor. Sabit PR head üzerinde bağımsız T04/G02 değerlendirmesi ve CI gereklidir. Eğitim, GPU ve yeni ücret yok.

## F02-T04 / G02 kabul — 2026-11-13

- [PR #28](https://github.com/caglarkc/ai-native-language/pull/28), başlangıç main `3054d3b5eca18c77a3a63d854d5aa69c47f35e2f`. [Bağımsız G02_review](https://github.com/caglarkc/ai-native-language/pull/28#issuecomment-6842007712) `ae2edeb45ba4f4510ef8a74016727dc6515ef005` için T04/G02 PASS; yönetici kabul etti. İnceleme aynı hesapla ayrı ajan bağlamıdır, ayrı insan onayı değildir. T04 completed, G02 passed; metadata head ve CI/merge bekler.
- G02 tasarım/protokol tutarlılığıdır; ürün testi değildir. Kör rezerv, ilk karantina olayı, kısıtlı sızıntı denetimi ve F07/F10/F14 işleri [kanıtta](../evidence/F02-T04-split.md). F03-T01 hazır; G03–G15 not_run. Tek yazıcı split_design GPT-6.1 Terra/high, Fast doğrulanmadı; sonraki iş metadata kontrolü, CI ve merge kararı, sonrası F03-T01.

## F03-T01 checkout doğrulaması — 2026-11-13

- Başlangıç main `01cde16383a8c0bd0b4a806ff9e3635a4d2edf4c`; [G02 merge ve smoke](https://github.com/caglarkc/ai-native-language/pull/28#issuecomment-6842021522). [Issue #29](https://github.com/caglarkc/ai-native-language/issues/29); `docs/F03-T01-checkout-evidence` dalı; [kanıt](../evidence/F03-T01-checkout.md) ve [bağımsız ajan incelemesi](https://github.com/caglarkc/ai-native-language/pull/30#issuecomment-6842045525): `dfbbb4f613b199bce39b7b59cc7e630437bf5b87` PASS, yönetici kabul etti; aynı hesaplı inceleme ayrı insan onayı değildir. F03-T01 `completed`, T02 `ready`, G03–G15 `not_run`; metadata ve CI kontrolü, merge ve smoke bekler.
- Tek yazıcı platform ajanı GPT-6.1 Terra/high; Fast araç şemasında doğrulanmadı. İnceleme için sabit head'de yazıcı bekler. Kurulum, indirme, GPU veya ürün testi yok. Sonraki iş metadata head ve CI kontrolü, ardından yönetici merge kararı ve smoke. T02 gerçek temiz ortam doğrulaması ayrı görevdir.

## F03-T02 geliştirme ortamı — 2026-11-13

- Başlangıç main `c888b7130adee5a1dd8785d3355a3b0c09bda8d4`; [F03-T01 merge ve smoke](https://github.com/caglarkc/ai-native-language/pull/30#issuecomment-6842056317); [issue #31](https://github.com/caglarkc/ai-native-language/issues/31), `feat/F03-T02-dev-environment`. T02 `completed`, commit `1796ef96bcc046b71afbb5621ce34a55ba34fc4a`; T03 `ready`, G03–G15 `not_run`. [Kanıt](../evidence/F03-T02-environment.md) ve [araç hakları](../evidence/F03-T02-rights.md); [Bağımsız ajan incelemesi](https://github.com/caglarkc/ai-native-language/pull/32#issuecomment-6842117739) PASS, yönetici kabul etti; metadata head CI ve merge bekliyor.
- Yerel JDK ile sentetik Java kontrolü ve [Linux container CI](https://github.com/caglarkc/ai-native-language/actions/runs/43352964713/job/131648174550) geçti; bu hostta container aracı yok. Tek yazıcı platform ajanı GPT-6.1 Terra/high, Fast doğrulanmadı. Yeni model, GPU veya ücretli kaynak yok. Sonraki iş metadata head CI ve yönetici merge kararı, sonra smoke; G03 için baseline ve ölçüm ayrı görevlerdir.

## F03-T03 ölçüm altyapısı — 2026-11-13

- Başlangıç main `793dbcfd587da4dc262e06f3c24e43b561df2822`; [T02 merge ve smoke](https://github.com/caglarkc/ai-native-language/pull/32#issuecomment-6842139319). [Issue #33](https://github.com/caglarkc/ai-native-language/issues/33), `feat/F03-T03-metrics`. T03 in_review, commit null, G03–G15 not_run. [Kanıt](../evidence/F03-T03-metrics.md) ve [sözleşme](../contracts/F03-T03-metrics-schema.md); sabit-head bağımsız inceleme ve CI bekliyor.
- CPU süreç denetimi, kalıcı ortak bütçe, kesintili defterin kapalı kalması, sentetik Java ve başarısızlık testleri yerel geçti; GPU kernel, bütün süreç ağacı CPU, gerçek model/token ve baseline ölçülmedi. Münhasır GPU tahsis duvar üst sınırı yalnız sentetik süreçte test edildi. Tek yazıcı metrics_design GPT-6.1 Terra/high; Fast doğrulanmadı. Yeni ücret, indirme, model veya GPU kullanılmadı; T04 henüz başlatılmadı.

- F03-T03 ilk bağımsız incelemede iki P1 ve iki P2 bulgusu üzerine düzeltildi: denetleyici kaybında ayrı watchdog ve atomik kalıcı kimlik/yol bağlama, bilinmeyen maliyetler, finite süre ve açık fallback koşulu. [Kanıt](../evidence/F03-T03-metrics.md) ilk başarısızlıkları ve 12 testlik yerel tekrarın sınırlarını kaydeder. Yeni sabit head bağımsız inceleme/CI bekler; T03 in_review ve G03 not_run.
- F03-T03 ikinci inceleme iki P1 daha buldu: kayıp registry otomatik kurularak bütçe sıfırlanması ve sahibiyle aynı süreç grubundaki watchdog'un öldürülmesi. Açık bootstrap ve bağımsız watchdog oturumu ile düzeltildi; [kanıt](../evidence/F03-T03-metrics.md) 15 yerel test ve trusted-storage sınırını kaydeder. Yeni sabit head incelemesi ve CI bekler; T03 in_review, G03 not_run.
- `60937c9` için plan-integrity CI sentetik Java çalıştırmasını 5 saniyelik ortak test sınırında timeout ile başarısız buldu; gerçek CI logu ve dar 30 saniyelik yalnız Java testi düzeltmesi [kanıtta](../evidence/F03-T03-metrics.md). CI host JDK'sı sabitli container olarak gösterilmez; sağlayıcı doğrulama ve sürüm çıktısı [hak kaydında](../evidence/F03-T03-rights.md). Yeni CI ve dar bağımsız inceleme bekler, G03 not_run.
- F03-T03 incelemesinde cleanup doğrulanamayan durumların tamamlanmış sayılabilmesi düzeltildi: sahibi olduğu süreç grubuna sınırlı sinyal/snapshot doğrulaması, yabancı UID ve belirsizlikte interrupted/null; [kanıt](../evidence/F03-T03-metrics.md) 19 yerel test, önceki başarısız girişimler ve dış daemon sınırını açıklar. Bağımsız yeni head incelemesi ve CI bekler; T03 in_review, G03 not_run.
- F03-T03 `a79dafb` incelemesinde `ps` yokken interrupted kayıt oluşturulsa bile canlı çocuğa durdurma sinyali gönderilmemesi P1 olarak yeniden üretildi. En iyi çabayla grup sinyali ve doğrulanamayan durumda null maliyet korunarak düzeltildi; gerçek canlı worker/canary kontrolü ve kalan yabancı UID belirsizliği [kanıtta](../evidence/F03-T03-metrics.md). Yeni head bağımsız inceleme/CI bekler; G03 not_run.

## F03-T03 içerik kabulü — 2026-11-13

- Son doğrulanmış main `793dbcfd587da4dc262e06f3c24e43b561df2822`; [PR #32 merge/smoke](https://github.com/caglarkc/ai-native-language/pull/32#issuecomment-6842139319). [PR #34](https://github.com/caglarkc/ai-native-language/pull/34), [issue #33](https://github.com/caglarkc/ai-native-language/issues/33): [bağımsız metrics_review ajan incelemesi](https://github.com/caglarkc/ai-native-language/pull/34#issuecomment-6842510239) içerik head `b921fba98aacb5e6a42199581052af7096a921a4` delta PASS, yönetici kabul etti; ayrı insan onayı değildir. T03 completed, commit b921; T04 ready; G03–G15 not_run. Son metadata head ve CI, yönetici merge kararı ve merge sonrası smoke bekler.
- Yazarın 19 test PASS sonucu, incelemecinin önceki head üzerindeki 19 test ve b921 üzerindeki hedefli tekrar kapsamı, önceki nedeni bilinmeyen canary sonucu ve ölçüm/dış daemon sınırları [kanıtta](../evidence/F03-T03-metrics.md). Gerçek model/token adapter, GPU kernel ve tüm süreç ağacı CPU ölçülmedi. Tek yazıcı metrics_design GPT-6.1 Terra/high; Fast doğrulanmadı. Yeni ücret, indirme, model veya GPU yok.

Deneysel prototip (`feat/prototype-e2e`): kullanıcı önceliğiyle faz sırasından bağımsız dikey dilim geliştiriliyor. Kalıcı yapılandırılmış P grafiği, açık API/fixture önerisi, kullanıcı diff incelemesi, revision bağlı apply ve sınırlı Java 21 emitter ana plan ürün kabulü değildir; G03–G15 not_run. [Kullanım ve kapsam](../../prototype/README.md). Ücretli API/GPU/model indirme yapılmadı; API gerçek sağlayıcıda henüz sınanmadı.

Prototip işi [issue #37](https://github.com/caglarkc/ai-native-language/issues/37): bağımsız ana plan kapısı değildir; F02 tipli SSA/codec sözleşmesinden sapmalar prototip README'de belirtilir. Yerel fixture Java 21 derleme/çalıştırma geçti; gerçek sağlayıcı/ücretli model denemesi yapılmadı.

Prototip [PR #38](https://github.com/caglarkc/ai-native-language/pull/38) `1a307c0cc0bc425a04ab503acd98bdd874ceb9b3` bağımsız toplu incelemede mock HTTPS/Türkçe istek → önizleme → apply → binary → javac/java zinciri ve 5 test PASS; iki P2 bulundu: Türkçe Java identifier'larının reddi ve boş fixture seçiminin API yoluna düşmesi. Dar Türkçe karakter alt kümesi ve açık fixture/API ayrımı düzeltildi; gerçek API/GPU denenmedi, G03 not_run. Bu, ayrı insan onayı veya ana plan kabulü değildir.

Prototip PR38: bağımsız ajan son doğrulaması `a10f39fdf4ba8345019bfc44b37880baa9423c46` üzerinde PASS; 7 test, Türkçe identifier javac/java, boş fixture ağ çağrısı olmaması ve mock HTTPS ile Türkçe → P → diff → ayrı apply → Java akışı incelendi. Bu atıflı ajan review ayrı insan onayı değildir. Gerçek API denenmedi; ürün tamamlanmış sayılmaz, G03–G15 not_run. PR36 açık ve `d2eb900976fa6e136ed41d715fdd44f24fce8a65` head'i korunuyor.

Deneysel prototip NVIDIA denemesi: kullanıcı yetkisiyle bir sentetik görev için `nvidia/nemotron-3.5-super-vl-120b-a12b` endpoint'i bir kez çağrıldı; P önerisi/preview/ayrı apply/Java21 derleme-çalıştırma ve dört örnek PASS. [Kanıt ve sınırlamalar](../evidence/prototype-nvidia-smoke.md): gerçek token ve hesap faturası ölçülmedi; anahtar/ham istek kaydedilmedi. Model/GPU eğitimi yok; bu tek örnek G03 veya diğer ana plan kapılarını geçirmez.

PR39 `72f01a967d8daeeaa34ee30b6653a01f7710c793` bağımsız ajan toplu incelemesi 11 test, çıktı hashleri ve dört ek Java davranışı için PASS; ham HTTP makbuzu yok, gerçek model çağrısı uygulayıcı/yönetici gözlemidir. İlk Plan CI `test_signal_cancel` boş stdout/JSON hatasıyla FAIL, aynı head ikinci attempt PASS; WAL/handler arası olası zamanlama mekanizması sentetik gösterildi ancak CI kök nedeni kanıtlanmadı. [Kanıt](../evidence/prototype-nvidia-smoke.md). G03 not_run.

PR39 CI fixture düzeltmesi: `test_signal_cancel`, WAL+100 ms yerine signal handler kurulumu sonrası başlayan gerçek child'ın readiness işaretini bekler; üretim metrics kodu değişmedi. Hedefli test 10/10 ve prototip 11/11 PASS. İlk CI hata kök nedeni kesin değil; yeni head CI ve final inceleme bekler.

Deneysel PXP2 kontrol akışı ([issue #40](https://github.com/caglarkc/ai-native-language/issues/40)): PXP1 korunarak ayrı blok-parametreli bool/i32 graph, branch/loop/call ve Java emitter hazırlanıyor; kaynak blob'u değildir. [Kanıt ve F02 farkları](../evidence/prototype-control-flow.md). Yeni model/GPU yok; G03–G15 not_run.

Deneysel PXP2 gerçek NVIDIA ilk denemesi: tek sentetik istek, `max_tokens=500`, `reasoning_effort=none`, `finish_reason=length`; model çıktısı kesildiği için öneri/apply/Java yapılmadı, otomatik tekrar yok. Runner süresi 35.735 s anahtar beklemeyi de kapsar; token/fatura ölçülmedi. [Kanıt](../evidence/prototype-control-flow.md). NVIDIA için explicit 2048 üst sınırı kontrollü denenmek üzere hazırlanıyor; G03 not_run.

PXP2 kontrollü NVIDIA iyileştirmesi: kullanıcı yönlendirmesiyle ikinci ve tek kontrollü 2048-token denemede toplama yerine küçük koşullu sentetik görev kullanıldı. `finish_reason=stop`, fakat geçerli öneri oluşmadı; preview/apply/Java yok, otomatik tekrar yok. Ham yanıt saklanmadığından kesin ayrıntı bilinmiyor; [kanıt](../evidence/prototype-control-flow.md). Gerçek issue karşılaştırması yapılmadı; G03 not_run.

## Ortak dil çekirdeği uygulama kaydı — 2026-11-13

- Başlangıç main `7a96114`; dal `feat/language-core`, [F04-T01–T05 issue #46](https://github.com/caglarkc/ai-native-language/issues/46). F03 benchmark çalışması [PR #36](https://github.com/caglarkc/ai-native-language/pull/36) ve dalı korunur. Kullanıcı, model/benchmark testleri öncesinde dil implementasyonu istediğinden F03/G03 önkoşulu uygulama sırası için istisna olarak ele alındı; F03/G03 ve F04/G04 **not_run** kalır.
- AIPRG01 codec, grafiğin bir alt kümesi ve yorumlayıcı, R'siz sınırlı Java emitter, işlemsel bellek içi düzenleme, deneysel WAL ve migration registry geliştiriliyor. Bağımlılık artefaktı eşlemesi eklendi; dış effect yürütmesi uygulanmadı. `language_core/README.md` kalan kapsamı sayar; hiçbir hedefin tam dil desteği iddia edilmez ve 17 hedef korunur.
- Temel kontroller: 0.1 fixture paket roundtrip, 42 dönüşü, işlem/idempotency ve WAL yeniden açma/kısmi kayıt kurtarma smoke; üretilen fixture mevcut yerel JDK 21 ile derlendi. İlk sistem Java komutu runtime bulamadı; mevcut proje JDK'sı kullanıldı. Kapsamlı test, model ve GPU çalıştırılmadı; yeni ücretli harcama yok.
- Çalışma tek yazıcıyla sürer; test ve bağımsız inceleme yapılmadığından bu kayıt ürün kabulü değildir. Sonraki işler: eksik sözleşme kuralları, güvenilir kalıcı işlem/kimlik ve migration, 17 dilin profil, importer ve emitter uygulamaları; ardından kullanıcı tarafından belirtilen RTX 5060 Ti 16 GB makinede kapsamlı doğrulama.
- Devam eden yerel uygulama: Python, JavaScript ve TypeScript için deneysel portable-min kaynak üretimi eklendi. 42 dönen fixture Python/Node ile, blok argüman aktarımı Python/Node ve referans yorumlayıcı ile temel smoke'dan geçti; TypeScript derleyicisi bulunmadığından TypeScript derleme smoke yapılmadı. Bunlar bağımsız semantic oracle veya hedef dillerin tam desteği değildir.
- Sonraki uygulama checkpoint'inde Ruby, Kotlin, Go, Swift, Dart, C, C++, Rust ve C# primitive üreticileri eklendi. Ruby/Dart fixture çalıştı, Go derlendi, Swift typecheck ve C/C++ syntax check geçti; Kotlin/Rust/C# derleyici kontrolleri yapılmadı. Kaynak üretimi, sayısal köprüler, import ve transfer bağımsız oracle ile henüz doğrulanmadı; PHP, Lua, Assembly ve R üreticileri henüz yok.
- Devam eden checkpoint: PHP/GMP, Lua/64-bit integer ve R/gmp için çalıştırılmamış deneysel üretici taslakları; Linux AMD64 SysV/GNU assembler için altı register argümanlı taslak ve clang cross-assembly smoke; isteğe bağlı R/trace alan/hash/range doğrulaması; dar anotasyonlu Python AST importu eklendi. Python identity import→interpreter temel smoke geçti; Python aritmetik/çağrı importu reddedilir. On yedi hedefteki dar üretici taslakları destek, importer veya 289 transfer yönü tamamlandı iddiası değildir. Lua/PHP/R ve Assembly çalışma/oracle doğrulaması not_run.
- Kısıtlı Python içe alma ve AMD64 lowering sonrasında core/manifest/dependency eşleşmesiyle P paket okuma/yazma, transactionId biçimi ve migration artefaktı özeti kontrolleri eklendi. Sentetik core ile paket roundtrip ve dayanıklı işlem tekrar denemesi temel smoke geçti. Callback/artefakt eşdeğerliği, migration kayıpsızlığı, yayın/aktivasyon ve hedefte compiler/runtime artefakt doğrulaması açık kalır.
- Python importer, açık `language_core.runtime` sayı köprüsü ve aynı modül statik çağrılarına genişletildi; tipli wrap ve iç çağrı→Python emit temel smoke geçti. Python'un yerel sınırsız aritmetiği ve diğer kaynak dillerin importer'ları açık. İşlem ledger hash'i projectId/operation/payload biçimine bağlandı; tekrar açma/idempotency temel smoke geçti. Bu kontroller bağımsız semantic oracle veya crash dayanıklılığı kanıtı değildir.
- Java için javac 21 attribution ve gerçek sembol bağlamasıyla aynı public sınıftaki saf static scalar yöntemleri içeri alan sınırlı frontend eklendi. i32 taşma ve private yardımcı→public çağrı temel smoke geçti; public export görünürlüğü korunur. Alan/nesne/string/exception/build, dolaylı çağrı ve tip dönüşümleri dahil Java kapsamı ve gerçek proje importer'ı hâlâ açık.
- Python içe alma, açık dönüşlü iç içe if/else'leri typed CFG'ye taşıyor; iki dal ve üretilen Python temel smoke geçti. Değişken atama, döngü, exception, nesne ve gerçek proje importu açık kalır.
- Uygun hedeflerde P export görünürlüğü ayrıldı; javac'tan içe aktarılan private helper örneği Java/Go/C/C++ ve AMD64 cross-assembly temel derleme kontrolünden geçti. API 0.1 ortak zarfı için yetki callback'i ve sınır ön kontrolü eklendi; tam dispatcher, iptal ve artefakt/çıktı sınırları henüz uygulanmadı. Üreticilerde özgün public API adı/linkage manifesti hâlâ eksik.
- Hedef üreticileri artık çevrilmeyen çok modüllü, ref tipli veya function dışı sembol içeren P'yi ret eder; `export-map` kaynak adını üretilmiş sembol adıyla eşler fakat tam bağlantı/ABI garantisi sağlamaz. Yorumlayıcı adım ve çağrı derinliği üst sınırları sertleştirildi; temel smoke geçti.
- Javac bağlı importer açık dönüşlü if/else CFG'sine; Python importer ise parametre atamalı tek üst düzey while döngüsünü SSA blok argümanlarına taşıyacak şekilde genişletildi. Java iki dal ve Python toplam(5,0)=15 import→interpreter→emit temel smoke geçti. Genel local, iç içe döngü, break/continue, exception ve gerçek proje özellikleri açık kalır.
- Java importer, javac tarafından parametreye bağlanan basit atamalı tek üst düzey while döngüsünü SSA blok argümanlarına dönüştürüyor; toplam(5,0)=15 import→interpreter→Python kaynak temel smoke geçti. Genel local, döngü kontrolü ve tüm Java kaynak/build özellikleri açık.
- Yerel implementasyon paketi: Python ve javac-bağlı Java importer'ları döngü öncesi başlatılmış yerelleri SSA blok argümanlarına taşıyor; her iki dilde tek parametreli toplam fixture'ı interpreter→Python emit temel smoke geçti. Clang bağlamalı C/C++ scalar return, saf yerel call ve açık dönüşlü conditional importer başlangıcı eklendi; C signed overflow ve dil dönüşümleri güvenli biçimde ret, C/C++ identity/call/branch temel smoke geçti. Bunlar genel kaynak importer veya transfer kabulü değildir. Core/event/codebook exact uyumluluk ve sentetik codebook SHA kayıt temel smoke geçti; model checkpoint, migration ve gerçek artifact semantiği doğrulaması açık.
- 0.1 sözleşmesinden ayrı 0.2 deneysel taslakta UTF-16 code-unit metin, nominal nesne/alan heap'i, sıralı etki, typed completion ve exact-type try/catch/finally için bölge yürütücüsü eklendi. Emoji code-unit, heap alanı, null catch ve finally önceliği temel smoke geçti. Bu, kararlaştırılmış P 0.2 tel şeması veya Java/C/Python kaynak→0.2 import/emit değildir; inheritance, exception hiyerarşisi, object/string kimliği ve migration açık. Java importer döngü öncesi başlatılmış yerelleri SSA'ya taşır; temel smoke geçti.
- 0.2 taslak semantik, ayrı P şeması/tip doğrulaması, semantic 0.2 manifestli AIPRG01 codec ve replaceProgram/rollback + deneysel WAL'a bağlandı. Java text/while importu ve açık Heap/Type kullanan Python object/field importu ile doğrudan Python/JavaScript lowering mevcut. Java UTF-16 text→P paket→WAL edit→Python; Java text loop→P→Node; Python nesne/alan→P→Python/Node ve exception catch için yalnız temel sentetik smoke geçti. Python compiler/runtime dosya manifesti ve JavaScript compiler/çağıran Node binary özetleri core bundle'a bağlanabiliyor; gerçek platform/oracle ve deployment doğrulaması yapılmadı. 0.2 hâlâ tek entry/structured region: fonksiyon/genel CFG, 0.1↔0.2 migration, Java nesne sözdizimi, diğer 0.2 kaynak/hedefler, exception sınıf hiyerarşisi ve tüm ürün gereksinimleri açık.
- Sonraki 0.2 paketinde tipli fonksiyon/call ve recursion, javac bağlı Java exact-type try/catch/finally, static iç sınıfın default allocation/alan okuma-yazması ve sabit atamalı sıfır argümanlı constructor eklendi. Java helper/text, bölme hatası/catch, finally override ve Java nesne/constructor örnekleri P→Python/Node temel smoke geçti; Python finally-return uyarısı gözlendi. Volatile/synchronized reddedilir. Unit, genel CFG, parametreli/genel constructor, inheritance, exception nesne/hiyerarşisi ve 0.2 diğer hedeflerin çoğu açık; bağımsız oracle ve ürün testleri not_run.
- Sonraki 0.2 büyük paketi: typed array allocation/length/load/store ve null/bounds/negative-size; javac Java array importu, Python/Node lowering; sıralı seçilmiş Java exception superclass handler'ları; typed block-argument CFG ve giriş parametreleri eklendi. Java array write/read/bounds catch ve CFG backedge temel smoke'ları interpreter/Python/Node üzerinde geçti. 0.1 primitive function/CFG→0.2 migration adayı live-in değerleri blok parametrelerine çevirir ve kimlik/type/symbol raporu üretir; dal/loop/call temel smoke geçti, rapor `unverified`/`activationAllowed=false`. Ref/unit/dış dependency ve çakışan kimlikler desteklenmez; migration kayıpsızlık, source linkage, crash/disk-full, array covariance ve tüm platform oracle'ları açık kalır.
- Sonraki 0.2 paketi Java primitive/Text parametreli public entry, unit/void fonksiyon ve çağrı, Java `String.equals` değer karşılaştırması ve null receiver NPE'yi kapsar. Java sum(5), emoji length/equality, null equality ve void nesne mutasyonu P→Python/Node temel smoke geçti; JS sparse UTF-16 input ret edilir. 0.1 unit CFG→0.2 migration adayı da üretilebiliyor fakat migration hâlâ `unverified` ve aktif edilemez. Ref/array dış girişleri, Java String kimlik eşitliği ve genel String/constructor/exception semantiği açık.
- Ayrı 0.2 `unicode` değeri Python str'daki code point/surrogate ayrımını korur; sınırlı Python str/len/index/concat/equality, statik helper çağrısı ve koşullu ifade importu ile kaynak entry adını koruyan Python adapter ve Node lowering eklendi. Ayrı surrogate çiftinin uzunluk 2, emoji uzunluk 1 olması ve Python negative index/IndexError temel smoke ile gözlendi. Java `String.charAt`→i32 widening de UTF-16 surrogate code unit temel smoke geçti. Genel Python str API, sınırsız int ve Java char/widening bütünü açık.
- 2026-11-15 checkpoint: P/0.2 hedef envanteri/dispatcher; TypeScript kaynak çıkışı ve Python str yerel atama/karşılaştırma alt kümesi; Java 21 primitive, UTF-16 text, sınırlı if/loop/CFG, fonksiyon çağrıları, nesne/dizi ve sınırlı throw/handler/finally lowering eklendi. Java i32 taşma, CFG dal, loop, UTF-16, dizi, nesne ve handler örnekleri yalnız temel smoke olarak çalıştı. Dizi/nesne/handler için karşılaştırma yalnız dönüş değeri ve olay sayısıdır; olay ayrıntıları ve Java'nın sıralı kimliklerinin interpreter'ın rastgele kimlikleriyle eşlemesi doğrulanmadı, temsil riski açıktır. Java abrupt region kısıtları, Python Unicode, genel dil semantiği, javac derleyici/ayar hash bağı, TypeScript transpiler bağı ve TypeScript derleme/çalıştırma doğrulaması açık. Java runtime binary hash'i yalnız sağlanan dosyayı bağlar, çalışan ortamı kanıtlamaz. TypeScript derleyicisi yerelde bulunmadı. Kapsamlı test/bağımsız inceleme/model/GPU çalıştırılmadı; G03/G04 ve diğer kapılar not_run, 17 hedefin tam desteği iddia edilmez. [PR #47](https://github.com/caglarkc/ai-native-language/pull/47) devam ediyor; yeni head için CI ve review beklenir.

- Ek Java 0.2 checkpoint: sınırlı throw/handler/finally, Python Unicode code point dizisi lowering; recursive primitive fonksiyon (`sum(5)=15`) ve surrogate/emoji negatif indeks temel smoke geçti. Genel exception/finally abrupt kontrol akışı, yığın/kaynak sınırlarının hedefler arası eşitliği, olay kimlik eşlemesi ve kapsamlı inceleme açık. TypeScript derleyicisi yerelde bulunmadı; G03/G04 not_run.

- Java 0.2 kontrol akışı: loop gövdesi/CFG içi return ve try/catch/finally return lowering genişletildi; loop erken dönüş ve finally dönüş önceliği Java 21 temel smoke sonuçları interpreter ile eşleşti. Loop koşulunda return, normal çıkışı olmayan CFG ve erişilemeyen devamlar açık ret; diğer completion/exception kombinasyonları ve kapsamlı testler açık.

- P/0.2 için ortak yapısal region/tip/CFG terminatörü/handler envanteri eklendi; tek küçük import örneğinde temel smoke yapıldı. Envanter bir hedefin desteği veya semantik eşdeğerlik kanıtı değildir.

- Go P/0.2: primitive typed fonksiyonlar/çağrılar, if/loop/CFG ve bölme hata completion üreten bağımsız kaynak yolu ile target/manifest seçimi eklendi. Recursive fonksiyon ve CFG dal temel smoke geçti. Metin, Unicode, heap ve exception region açık ret; interpreter adım/recursion sınırları ve Go toolchain bütünlüğü bağlı değil; kapsamlı doğrulama yok.

- Go P/0.2 genişletmesi: UTF-16 ve Python Unicode işlemleri, nesne/alan ve typed dizi heap, throw/handler/finally ve completion lowering eklendi. Unicode negatif indeks, dizi, nesne handler ve finally dönüş override örnekleri temel smoke geçti. Heap karşılaştırması yalnız dönüş değeri ve olay sayısıdır; sıralı/rastgele kimlikler ile iz ayrıntıları doğrulanmadı. Go panic/recover, hedef runtime limitleri ve tüm exception/heap kombinasyonları kapsamlı incelenmedi; toolchain bütünlüğü açık.

- C# P/0.2 primitive fonksiyon/call, if/loop/CFG, aritmetik ve return kaynak üreticisi ve bağlı hedef yolu eklendi. Yalnız kaynak üretim smoke: dotnet/csc yerelde bulunmadığından derleme/çalıştırma yapılmadı; metin/Unicode/heap/exception region açık ret, SDK ve runtime bütünlüğü bağlı değil.

- C# P/0.2 kaynak yolu UTF-16/Python Unicode, nesne/dizi heap ve sınırlı throw/handler/finally ile genişletildi; finally içinden return C# dil kısıtı nedeniyle açık ret. Yalnız Unicode kaynak üretimi ve ret smoke yapıldı; C# derleyicisi yok, hiçbir C# derleme/çalıştırma veya heap/iz karşılaştırması yapılmadı. Hedef gözlenebilirliği ve sıralı heap kimliği açık risk.

- Rust P/0.2 primitive kaynak/target/manifest yolu eklendi: fonksiyon/call, if/loop/CFG, sayısal işlemler ve return; rustc bulunmadığı için yalnız kaynak üretimi smoke, derleme/çalıştırma yok. Text/Unicode, heap ve exception region ret; tam toolchain/ayar bağı açık.

- Rust P/0.2 UTF-16/Python Unicode, nesne/dizi heap, sınırlı throw/handler/finally kaynak üretimi eklendi; try bölgelerinde return açık ret. Yalnız Unicode ve heap/try kaynak üretildi: rustc yok, derleme, çalıştırma ve iz karşılaştırması yapılmadı. Olay alanları metin ve kimlikler yerel sıralı; interpreter ile temsili eşdeğerlik açık risk.

- C11/C++17 P/0.2 primitive fonksiyon/call, if/loop/CFG, aritmetik ve tagged sonuç kaynak üretimi, bağımsız hedef profilleri eklendi. Clang/clang++ ile i32 taşma ve iki CFG dalı temel smoke geçti. Text/Unicode, heap, try henüz ret; exact-width iki tümleyen ve derleyici/ABI sınırları sözleşmede açık. Kapsamlı doğrulama yapılmadı.

- C/C++ P/0.2 UTF-16 ve Python Unicode kaynak lowering, owned allocation ve result_release API eklendi; C11/C++17 Unicode negatif indeks temel smoke geçti. Bellek tükenmesi/metin limitinde abort; input yaşam süresi caller sorumluluğu; bellek/ABI ve iz güvenilirliği kapsamlı doğrulanmadı. Nesne/dizi heap ve exception region açık ret.

- C/C++ P/0.2 nesne/alan/dizi heap ve sınırlı throw/handler/finally lowering eklendi; try içinde return açık ret. C11/C++17 dizi, Unicode alan adı içeren nesne ve handler/heap temel smoke geçti; yalnız dönüş değeri ve olay sayısı karşılaştırıldı. Olay kimlikleri yerel sıralı, detaylar eşlenmedi; allocation/limit abort ve caller result_release yükümlülüğü sürüyor.

- Kotlin/JVM P/0.2 primitive/text/Unicode/fonksiyon/CFG/nesne/dizi/throw-handler-finally kaynak yolu ve bağlı hedef profili eklendi; try içinde return ret. Kotlin derleyicisi yok: yalnız kaynak üretim smoke, derleme/çalıştırma ve iz doğrulaması yapılmadı. Kotlin compiler/stdlib ve JVM ortam bütünü bağlanmadı.

- Swift P/0.2 primitive fonksiyon/call, if/loop/CFG ve aritmetik kaynak yolu ile bağlı hedef profili eklendi; Swift 6.3.3 i32 taşma temel smoke geçti. Text/Unicode, heap ve exception region açık ret; SDK/runtime/toolchain bütünü ve kapsamlı semantik testler açık.

- Swift P/0.2 UTF-16/Python Unicode, nesne/dizi ve sınırlı throw/handler/finally eklendi; try içinde return ret. Swift Unicode negatif indeks ve handler/heap temel smoke geçti; handler örneğinde boş finally için unreachable-catch derleyici uyarısı görüldü, sonra boş finally üretimi kaldırıldı. Heap örneği yalnız değer/olay sayısıdır; sıralı kimlik/iz eşlemesi ve kapsamlı doğrulama açık.

- Ruby P/0.2 primitive/text/Unicode, fonksiyon/CFG, nesne/dizi ve exception/ensure kaynak yolu, runtime hash profili eklendi. Unicode negatif indeks smoke geçti; ilk handler/heap denemesi _heap adlandırma hatasıyla başarısız oldu, düzeltildi ve tekrar değer/olay sayısı smoke geçti. İz detayları ve sıralı kimlik eşlemesi, Program instance eşzamanlılığı ve runtime ortam bütünlüğü açık.

- Dart VM P/0.2 primitive fonksiyon/call, if/loop/CFG ve aritmetik kaynak yolu/bağlı hedef profili eklendi; yerel VM i32 taşma temel smoke geçti. Text/Unicode, heap ve exception region henüz ret; Dart Web/JS, SDK/runtime bütünü ve kapsamlı testler açık.

- Dart VM P/0.2 UTF-16/Python Unicode, nesne/dizi ve throw/handler/finally kaynak üretimi eklendi. Unicode negatif indeks ve handler/heap temel smoke geçti; heap yalnız değer/olay sayısı karşılaştırıldı, sıralı kimlik/iz ayrıntısı açık. Bazı yalnız try ile biten dönüş biçimleri ret, Dart Web ve kapsamlı testler açık.

- PHP/GMP P/0.2 primitive fonksiyon/call/if/loop/CFG ve aritmetik kaynak yolu/bağlı hedef profili eklendi. Yalnız kaynak üretim smoke: PHP/GMP bulunmadı, derleme/çalıştırma yapılmadı; text/Unicode, heap/try ve GMP/ortam bütünlüğü açık.

- Lua P/0.2 primitive/text/Unicode, fonksiyon/CFG, nesne/dizi ve sınırlı throw/handler/finally kaynak/bağlı profil eklendi. Try içinde return ve muhafazakâr yerel değişken sınırı açık ret. Lua runtime yok: yalnız kaynak üretim smoke; syntax, çalışma, iz ve semantik testleri yapılmadı.

- PHP 8.1+/GMP P/0.2 text/Unicode, nesne/dizi ve throw/handler/finally kaynak yolu eklendi. Yalnız Unicode kaynak üretim smoke: PHP/GMP yok, hiçbir syntax, çalışma veya heap/iz karşılaştırması yapılmadı. GMP eklentisi/tüm ortam hash bağı açık.

- R/gmp P/0.2 primitive/text/Unicode, fonksiyon/CFG, nesne/dizi ve sınırlı throw/handler/finally kaynak ve bağlı profil eklendi; try içinde return açık ret. R/gmp yok: yalnız kaynak üretimi smoke; syntax/çalışma/iz ve paket/tüm ortam doğrulaması yapılmadı.

- AMD64 SysV P/0.2: C 0.2 lowering → headersiz x86_64 Linux ABI öntanımı → clang GNU assembly, compiler-driver hash kontrolü ve hedef profili eklendi. Tek sabit fixture cross-assembly smoke geçti; Linux x86_64 çalıştırma yok. C yaşam süresi/abort/try-return sınırları, libc/clang kaynakları/linker/TOCTOU ve tam ortam bağı açık. 17 hedef kaydı deneysel ve doğrulanmamış; tam dil/ürün desteği değildir.

- C/C++ P/0.2 try/finally return completion durumu eklendi; C11/C++17 finally return override temel smoke geçti. İç içe completion/istisna etkileşimleri, bellek yaşamı ve Assembly üzerinden çalışma ayrıca doğrulanmadı.

- Kaynak proje manifesti: 17 dilde importer profilleri açıkça listelenir; mevcut Java/Python/C/C++ dar profillerinde tek dosya SHA-256, entry ve bağımlılık/core ile source→P→AIPRG01 paketi yolu eklendi. Hash reddi, Python Unicode import ve paket roundtrip temel smoke geçti. Çok dosya/proje importu, diğer dillerin importerları, kaynak R bağlama ve Python sınırsız int hâlâ açık. P/0.2 kimlikli instruction replace/insert/delete, revision ve node-hash korumaları eklendi; replace ve stale revision temel smoke geçti. Kimliksiz instruction, class ve CFG terminator editleri, crash/concurrency ve bağımsız inceleme yapılmadı.

- Java 0.2 javac bağlamında SHA-256 ile bağlı en fazla 100 kaynak unit ve seçilen entry dosyası desteği eklendi. İki bağımsız sınıflı temel smoke seçilen sınıfı P'ye aktardı; yalnız seçilen sınıfın yöntemleri P'ye alınır, diğer sınıfa çağrı, package/build graph ve tam çok modüllü proje açık ret/kapsam dışıdır. Derleyici attribution semantik eşdeğerlik kanıtı değildir.

- Python Unicode kaynak importer önceden başlatılmış, aynı türde kalan yereller/parametrelerle sınırlı while döngüsünü ve string birleştirmeyi tek P 0.2 programına taşır. `pad("A",3)` interpreter ve üretilen Python adapter temel smoke geçti. while-else, dal içinde loop/yayılmalı atama, break/continue, sınırsız Python int ve genel kaynak semantiği açık ret/kapsam dışıdır.

- Java çok kaynak genişletmesi: ayrı sınıfların statik sınıf nitelikli çağrıları javac bağlı kimlik ve sınıf-nitelikli imzalarla P'ye alınır. Cross-class `Other.g(7)=8` ve tek kaynak helper `inc(4)=5` temel smoke geçti. İlk deneme Java extractor derleme hatası verdi; method name erişimi düzeltilip tekrarlandı. Package/import, genel sınıf/instance üyeleri, build graph ve gerçek proje importu açık.

- P/0.2 düzenleme genişletmesi: CFG block hash/revision korumalı terminator ve index üzerinden instruction insert/replace/delete (kimliksiz effect dahil), class replacement eklendi. CFG sabiti replace smoke sonucu 9; yapı geçerliliği ve geçmiş ID denetimleri commit öncesi uygulanır. Root kimliksiz instruction edit, tam kapsamlı çakışma/crash/concurrency incelemesi açık.

- Java çok kaynak attribution profili package ve açık, wildcard/static olmayan import bildirimlerini de kabul eder. `p.Main` → `q.Other.g(7)=8` iki paketli temel smoke geçti. Sınırlı statik çağrı semantiği dışında package metadata/linkage, wildcard/static import, genel sınıf üyeleri ve build graph hâlâ açık.

- Python Unicode importer: döngü dışındaki if/else yerel yeniden atamalarında devam kodu dallara çoğaltılarak bağlanır; iki dalda `A!`/`A?` Python adapter temel smoke geçti. Kontrol genişletmesi sınırlandırıldı; loop içinde dal ataması, while-else, break/continue ve sınırsız Python int hâlâ açık.

- JavaScript P/0.2 kaynak importer başlangıcı: manifestte açık i32/boolean imza, tam dosya tek function/return kapalı grammar, identity/literal, eşitlik/sıralama, bool not ve `(a +/- b) | 0`; -0 dışı i32 Number input sözleşmesi. i32 taşma ve return-newline ret temel smoke geçti. Genel JS parser, modül/objeler/floating Number ve diğer kaynak diller açık.

- Root index üzerinden kimliksiz P/0.2 effect insert/replace/delete ve süreç içi BoundProject (bağlı paket oku → revision edit → paket → bound emitter) eklendi. Source→binary→instruction edit→binary→Python bound emit temel smoke ve root store replace smoke geçti. BoundProject ledger/geçmişi binary paketine yazmaz, yeniden açma/crash/concurrency garantisi yoktur; veri/provenance bağı ayrı ve kapsamlı test not_run.

- JavaScript 0.2 manifest importer Acorn 8.15.0 AST ile statik imzalı helper çağrısı, let/const, if/else ve sınırlı while desteğine genişletildi; helper/dal ve loop temel smoke, return-newline ve açık ToInt32 olmayan toplama ret geçti. Parser `language_core/javascript` kilitli npm bağımlılığıdır; Node/Acorn çalışma anı byte doğrulaması, modül/nesne/floating ve genel JS semantiği açık. Yerel kurulum repo içindedir.

- BoundDurableProject deneysel WAL ile core/manifest bağını kalıcı kaydeder; dependency byte kontrolü sonrası açılış, revision kontrollü paket/emit ve ledger tekrar oynatma sağlar. Tek reopen + aynı transaction tekrar + Python bound emit smoke geçti. Binding/WAL crash, disk-full, dış değişiklik, platform concurrency ve bağımsız güvenlik incelemesi yapılmadı; R kaynak bağlantısı hâlâ yok.

- TypeScript 0.2 kaynak profili: kilitli TypeScript 5.9.3 ile single-file parse/typecheck, number/boolean function signature ve ardından Acorn JS subset lowering. Helper/dal 8/7 smoke, yanlış dönüş tipi ve ToInt32'siz aritmetik ret smoke geçti. number yalnız -0 dışı i32 giriş sözleşmesi; modül/sınıf/proje, genel TS/JS semantics ve derleyici byte bağı açık.

- C/C++ 0.2 doğrudan clang bağlı scalar importer profilleri eklendi; conditional/helper call temel smoke 1/7 ve signed arithmetic açık ret iki dilde geçti. 0.1 migration etkinleştirilmedi. Tek dosya kapalı dünya varsayımı, preprocessor, signed aritmetik/dönüşümler, genel kaynak/build ve kapsamlı oracle hâlâ açık.

- Python Unicode importer loop içi if/else tek yerel güncellemesini typed CFG yield ile state'e bağlar; iki dalda `axx`/`ayy` adapter temel smoke geçti. Çoklu değişken dal merge, while-else, break/continue, sınırsız int ve genel Python semantiği açık.

- Acorn JS/TS kaynak importer loop içindeki tek yerel if/else atamasını typed CFG yield ile bağlar; iki dal 3/4 temel smoke geçti. Çoklu yerel merge ve genel JS/TS kontrol akışı açık.

- Go P/0.2 kaynak profili go/parser + go/types ile tek dosya import-free scalar fonksiyon/helper, int32/int64/bool, wrap aritmetik ve if/erken return alır. Helper/dal overflow, erken return, division/pointer ret smoke geçti. İlk no-else örneği desteklenmedi, erken return continuation eklendikten sonra geçti. Go panic bölme, local/döngü, pointer/interface/goroutine, modül ve toolchain byte bağı açık. Go cache repo .agent-local içinde tutulur.

- Go P/0.2 importer başlatılmış var/short local ve condition-only for state ile genişletildi; local loop smoke 3. Açık `go-byte-string` profilinde Go string byte'ları P unicode 0..255 code point olarak taşınır; concat ve explicit `int32(len(s))` smoke geçti. Byte input aralığı P şemasında zorlanmaz, çağıranın profile uyması gerekir; byte index/order, branch assignment, Go panic, pointer/interface, kaynak package/build açık.

- Go byte-string düzeltmesi: P 0..255 input aralığını doğrulayamadığı için string entry parametreleri artık açık ret; byte literal ve iç değerler kabul edilir. `"é"`→[195,169] ve dış string input ret temel smoke geçti. Önceki caller-sözleşmesi yeterli güvence sayılmaz.

- Go çok kaynak importer: manifestte SHA-256 bağlı, aynı package içinde en fazla 100 dosya ve seçilen entry ile go/types statik helper bağlama; iki dosya `Main(7)=8` smoke geçti. Build directive ret smoke geçti. Harici import/modül/build graph, pointer/interface/goroutine, Go panic ve toolchain byte bağı açık.

- Ruby kaynak 0.2 Ripper profili: açık i32/boolean imza, kapalı dünya statik method adları, tek expression/if/else, literal/karşılaştırma ve helper çağrısı; manifest dal smoke ve sınırsız aritmetik ret geçti. Ruby method monkey-patching/ambient receiver override dışı sözleşme, genel Ruby/Integer/nesne/loop ve runtime byte bağı açık.

- Swift kaynak 0.2 compiler-typed JSON AST profili: Swift 6.3, Int32/Int64/Bool, labelsiz fonksiyon/helper/call, if/else, standart overload bağlı wrap aritmetik ve karşılaştırmalar. Helper/overflow smoke ve trap eden normal toplama/directive ret smoke geçti; compiler/SDK byte bağı, genel Swift ve kapsamlı oracle açık.

- Dart VM kaynak importer analyzer 14.5.0 resolved AST ve ortak scalar lowering ile int64/bool, aynı dosya statik helper, if/else ve aritmetik alır. Helper/dal i64 overflow smoke geçti, division ret geçti. İlk extractor derlemesi analyzer Argument API uyuşmazlığıyla başarısız oldu, düzeltilip tekrarlandı. Dart Web, genel Dart, SDK/analyzer byte bağı ve kapsamlı oracle açık; paketler repo içi .agent-local cache'tedir.

- C#/Kotlin/Rust/PHP/Lua kaynak 0.2 için kilitli Tree-sitter syntax profilleri: primitive tek return/if/else, literal/karşılaştırma/bool not ve aynı dosya helper. Beş dilde dal ve helper P interpreter temel smoke geçti; ilk Kotlin helper örneği eksik satır ayırıcı nedeniyle parse ret, düzeltildi. Rust semicolon-discard ret kontrolü geçti. Parser type checker değildir; compiler/link/runtime, PHP/Lua 64-bit kapalı dünya ve bağımsız oracle açık. R ve Assembly kaynak profili henüz yok; 15 kaynak dilde deneysel alt kümeler tam dil desteği değildir.

- R kaynak 0.2 Tree-sitter grammar 1.3.0 syntax profili: açık numeric-i32/boolean imza, tek ifade/if, literal/karşılaştırma ve kapalı dünya helper; manifest iki dal temel P smoke geçti. R runtime yok; syntax parser gerçek R type checker değildir, dış girdi sonlu tam -0 dışı numeric olmalıdır ve NA/NaN/runtime dispatch desteklenmez. Node/grammar byte bağı ve bağımsız oracle açık. 16 kaynak dilde yalnız deneysel alt kümeler vardır; Assembly kaynak profili hâlâ yok.

- AMD64 SysV kaynak 0.2 profili: explicit ABI imzalı tek GNU assembly register-only mov/add/sub/imul/ret, clang cross-assembler doğrulaması; i32 overflow P smoke ve register width ret geçti. Assembly çalışma, memory/stack/control/call/flags ve toolchain ABI oracle açık. 17 kaynak dilde yalnız deneysel alt kümeler mevcuttur; tam dil/ürün desteği değildir.

- P/0.2 için ayrı, değişmez `bytes` değeri eklendi: 0..255 değer sınırı ve bir milyon bayt üst sınırı uygulanır; literal, birleştirme, uzunluk ve eşitlik yorumlayıcı ile Python/JavaScript/TypeScript çıktısında uygulanır. Go `go-byte-string` girişi bu tipe taşındı ve doğrulanmış byte girişleri kabul edilir. Go→P, Python ve Node ile `[0,195,169,255]` birleştirme; 256 ret ve Java hedefinde açık ret temel smoke geçti. Bu, yukarıdaki geçici Unicode temsili ve dış giriş reddinin yerini alır. Diğer hedefler bytes için açık ret verir; Go byte indeksleme/sıralama, yerel Go ABI adaptörü, proje/build ve genel semantik hâlâ açık. Kapsamlı test ve bağımsız oracle yapılmadı.

- Go P/0.2 emitter `bytes` için yerel değişmez `string` ABI'si, byte literal/concat/length/equality ve giriş uzunluğu kontrolü üretir. Go kaynak→P→üretilmiş Go ile `[0,195,169,255]+[255]` temel derleme/çalıştırma sonucu uzunluk 5, son byte 255 oldu. Diğer hedefler (Python/JS/TS hariç) byte değerlerini hâlâ açık reddeder; kapsamlı test yapılmadı.

- Java P/0.2 emitter `bytes` için kopyalanan `byte[]` giriş ABI'si, literal/concat/length ve içerik eşitliği üretir. Go kaynak→P→Java byte smoke JDK 17 ile derlenip çalıştı: uzunluk 5, son byte 255. İlk `javac` denemesi macOS Java launcher bulunamadığı için çalışmadı; kurulu Homebrew JDK yolu kullanıldı. Java byte array dönüşü açık ABI ve kapsamlı doğrulama yapılmadı.

- Ruby P/0.2 emitter `bytes` için dondurulmuş 0..255 integer dizisi ABI'si ile literal/concat/length/equality ve giriş sınırı üretir. Go→P→Ruby temel smoke `[0,195,169,255,255]` ve 256 ret geçti; genel eşdeğerlik ve kapsamlı test yapılmadı.

- Dart P/0.2 emitter `bytes` için değiştirilemez 0..255 integer listesi ABI'si, literal/concat/length/equality ve giriş sınırı üretir. Go→P→Dart VM `[0,195,169,255,255]` ve 256 ret temel smoke geçti; Dart Web ve kapsamlı doğrulama açık.

- Swift P/0.2 emitter `bytes` için değer semantiği olan `[UInt8]` ABI'si, literal/concat/length/equality ve giriş uzunluğu kontrolü üretir. Go→P→Swift derleme/çalıştırma temel smoke uzunluk 5, son byte 255; kapsamlı doğrulama açık.

- PHP/GMP ve Lua P/0.2 emitterlarında `bytes` literal/concat/length/equality ve 0..255 giriş sınırı eklendi. Go→P üzerinden yalnız kaynak üretimi smoke yapıldı; PHP/GMP ve Lua çalışma ortamları bulunmadığından derleme/çalıştırma, ABI ve kapsamlı doğrulama yapılmadı.

- R/gmp P/0.2 emitter `bytes` için integer vektör ABI, literal/concat/length/equality ve 0..255 giriş sınırı üretir. Go→P üzerinden yalnız kaynak üretimi smoke yapıldı; R/gmp runtime bulunmadığından çalışma ve kapsamlı doğrulama yapılmadı.

- Kotlin P/0.2 emitter `bytes` için kopyalanmış IntArray (0..255) ABI, literal/concat/length/equality ve giriş sınırı üretir. Go→P üzerinden yalnız kaynak üretimi smoke yapıldı; Kotlin derleyicisi bulunmadığından derleme/çalıştırma ve kapsamlı doğrulama yapılmadı.

- C# P/0.2 emitter `bytes` için kopyalanmış int[] (0..255) ABI, literal/concat/length/equality ve giriş sınırı üretir. Go→P üzerinden yalnız kaynak üretimi smoke yapıldı; C# derleyicisi bulunmadığından derleme/çalıştırma ve kapsamlı doğrulama yapılmadı.

- Rust P/0.2 emitter `bytes` için paylaşımlı, değiştirilmeyen 0..255 i32 vektör ABI'si, literal/concat/length/equality ve giriş sınırı üretir. Go→P üzerinden yalnız kaynak üretimi smoke yapıldı; Rust derleyicisi bulunmadığından derleme/çalıştırma ve kapsamlı doğrulama yapılmadı.

- C/C++ ve C tabanlı AMD64 P/0.2 emitterlarında `bytes` mevcut Text ABI'siyle (uint32 birimler, 0..255 sınırı) literal/concat/length/equality üretir. Go→P→C ve C++ derleme/çalıştırma temel smoke uzunluk 5, son byte 255; AMD64 yalnız cross-assembly üretildi. C ABI dış giriş belleği çağıran tarafından yönetilir, sonuçta dış girişe alias olabilir; yaşam süresi ve daha geniş eşdeğerlik doğrulanmadı. Kapsamlı test yapılmadı.

- Deneysel çoklu modül/public giriş koleksiyonu eklendi: adlandırılmış her giriş ayrı P programı ve kaynak manifest hash'i taşır; giriş başına revision kontrollü işlem, koleksiyon revision kontrollü export ve SHA-256 bütünlük kontrollü kanonik binary saklama sağlanır. İki Go public giriş, no-op replace edit, binary yeniden açma ve stale export ret temel smoke geçti. Kaynak hash'i başlangıç provenance'ıdır, edit sonrası kaynak eşdeğerliği değildir; hash kimlik doğrulaması değildir. Girişler ayrı programlardır, modüller arası çağrı/ortak state, dış bağımlılık ve effect bağları açıkça reddedilir; process-local transaction ledger yeniden açılışta korunmaz, bound/durable proje entegrasyonu ve kapsamlı doğrulama açık.

- Deneysel kapalı dünya saf fonksiyon bağlayıcısı modül/public girişler arasında explicit stub→hedef fonksiyon kimliği ve birebir parametre/dönüş imzası çözer; fonksiyon çağrılarını P içinde gerçekten yeniden bağlar, uyumsuz imza/kimlik çakışması/dış etki ve heap yapıları reddedilir. İki Go modülü (`Main(7)` stub→diğer modüldeki `Increment`) P yorumlayıcı ve üretilmiş Python üzerinde 8 döndürdü. Bindings sonucu ayrıca döndürülür, ancak binary proje kaydına import graph olarak henüz entegre değildir; paylaşılan durum/heap, bağımlılık çözümü, dinamik yükleme ve kapsamlı test açık. Saf profil sınırlı P operasyonları içerir ve exception davranışı henüz bağımsız doğrulanmadı.

- Saf çapraz modül import graph'ı artık kaynak P snapshot ve açık binding kenarlarıyla bütünlük kontrollü binary olarak saklanabilir. LinkedProject düzenleme adayını bağlayıcıdan geçirir; export revision kontrolünden sonra yeniden bağlanır. İki Go modülü, edit→binary→reopen→Python export smoke sonucu 8. Binary hash kimlik doğrulaması değildir; ledger/crash/concurrency güvenliği, bound artifact entegrasyonu, ortak state ve dış effect/bağımlılık çağrıları açık.

- Kapalı dünya modül bağlayıcısı ortak P heap üzerinde nesne/alan/dizi işlemlerini destekler: aynı nominal sınıf kimliğinin tanımları birebir aynı olmak zorundadır; sınıf tabloları birleştirilir ve çağrılar aynı heap'i paylaşır. İki P modülünde ilk modül nesnesinin diğer modülce değiştirilmesi, ilk modülün yeni değeri okuması yorumlayıcı/Python temel smoke ile 9 döndürdü. Bu önceki yalnız saf profil sınırını genişletir; kaynak dillerden otomatik sınıf sembol birleştirmesi, dış effect bağları, bağımsız nesne kimlik oracle'ı, concurrency ve kapsamlı doğrulama açık.

- Modül bağlamasında hedef public giriş adı üzerinden `@entry` çözümlemesi eklendi; yalnız tek ve açık root call içeren wrapper kabul edilir. İki Go modülünde public isimli bağlama P sonucu 8 temel smoke geçti. Kaynak çağrılarından otomatik import graph çıkarımı ve genel public ABI hâlâ açık.

- Çoklu giriş koleksiyonu kaynak manifestini de saklar; manifest hash'i binary açılışta kontrol edilir, istenen girişin kaynak byte'ları sonradan SHA-256 ile yeniden doğrulanabilir. Go kaynak için binary reopen/doğru kaynak ve değiştirilmiş byte ret temel smoke geçti. Kaynak manifest bağı edit sonrası programın kaynakla eşdeğerliğini veya manifestin güvenilir kökenini kanıtlamaz.

- P/0.2 `effectCall` için açık sembol, parametre/dönüş tipleri ve deneysel host bağdaştırıcı yürütücüsü eklendi. Manifest sözleşmesi, izin kümesi, verilen adapter artifact byte SHA-256'sı, callable varlığı ve bütün çağrı imzaları yürütmeden önce kontrol edilir; dönüş değeri P tip/sınır doğrulamasından geçer. Varsayılan yürütmede ret, izinsiz ret ve yetkili integer adapter sonucu 8 temel smoke geçti. Callable host tarafından güvenilir olarak sağlanır: artifact hash'i callable koduna bağlamaz, güvenlik sandbox'ı veya determinizm sağlamaz; adapter hata/etkileri geri alınmaz. Hedef üreticiler effectCall'u reddeder, source import/linked graph ve kalıcı bound manifest entegrasyonu açık; kapsamlı test yapılmadı.

- Python P/0.2 kaynak üreticisi isteğe bağlı, üretimde imzası doğrulanan effect manifestiyle `effectCall` adapter çağrısını indirger; üretilen girişte izin, adapter byte hash'i ve callable kontrolü, dönüşte P tip/sınır kontrolü yapılır. Manifest kanonikleştirilir. Yetkili adapter sonucu 8 ve izinsiz ret temel smoke geçti. LinkedProject effect içeren graph'ı saklayıp açık manifestle Python'a emit edebilir; JS/Java/Go ve diğer hedefler ret. Artifact hash'i Python callable'ın kod bağını veya determinizmini kanıtlamaz; sandbox/rollback ve kapsamlı doğrulama yok.

- JavaScript/TypeScript effect kaynak üretimi açık manifestle eklendi. Node ABI'si `Map` artifact/adapter ve `Set` izin gerektirir; SHA-256, izin ve adapter varlığı çağrıdan önce, primitive/bytes sonuç sınırı çağrıdan sonra doğrulanır. Node yetkili 8 / izinsiz ret temel smoke geçti; TypeScript aynı unchecked JS lowering'ini kullanır ve bu paket için derlenmedi. Callable kodunun artifact'e bağlanması, determinizm, sandbox ve kapsamlı doğrulama açık; Java/Go ve diğer hedefler effectCall'u reddeder.

- Java effect kaynak üretimi açık manifest ile eklendi: Map adapter/artifact, Set izin ve byte SHA-256 bağlama yürütmeden önce; primitive/byte[] sonuç sınır kontrolü ve byte[] kopyası uygulanır. JDK 17 ile yetkili 8 ve izinsiz ret temel smoke geçti. Host callback kodu artifact'e kriptografik olarak bağlanmaz; Java exception eşlemesi, concurrency, determinism ve kapsamlı test açık. Go ve diğer henüz uygulanmayan hedefler effectCall'u reddeder.

- Go effect kaynak üretimi açık manifest ile eklendi: adapter/artifact/izin mapleri, SHA-256 ve callback varlığı yürütmeden önce, primitive/string byte sonucu sonrasında doğrulanır. Go yetkili 8 ve izinsiz ret temel smoke geçti. Callback ve artifact kod bağı, determinism, panic/hata eşlemesi ve kapsamlı doğrulama açık; diğer henüz uygulanmayan hedefler effectCall'u reddeder.

- Ruby effect kaynak üretimi açık manifest ile eklendi: izin/adapter/artifact hash kontrolü ve primitive/0..255 bayt sonuç denetimi yapılır. Ruby yetkili 8 ve izinsiz ret temel smoke geçti. Callback/artifact kod bağı, instance concurrency ve determinism doğrulanmadı; kapsamlı test yok.

- PHP/GMP effect kaynak üretimi açık manifest ile eklendi; izin/adapter/hash ve GMP/boolean/byte sonucu kontrol kodu üretilir. Yalnız kaynak üretimi smoke yapıldı; PHP/GMP runtime bulunmadığı için sözdizimi/çalıştırma ve kapsamlı doğrulama yapılmadı. Callback ile artifact arasındaki kod bağı kanıtlanmaz.

- C# effect kaynak üretimi açık manifestle eklendi; SHA-256/izin/adapter kontrolleri ve primitive/int[] byte sonucu sınırı üretilir. Yalnız kaynak üretimi smoke yapıldı; C# derleyicisi bulunmadığı için derleme/çalıştırma ve kapsamlı doğrulama yapılmadı. Callback/artifact kod bağı ve determinism açık.

- Kotlin effect kaynak üretimi açık manifestle eklendi; JVM SHA-256/izin/adapter kontrolleri ve primitive/IntArray byte sınırı üretilir. Yalnız kaynak üretimi smoke yapıldı; Kotlin derleyicisi yok, derleme/çalıştırma ve kapsamlı doğrulama yapılmadı. Callback/artifact kod bağı ve determinism açık.

- Swift/CryptoKit effect kaynak üretimi açık manifestle eklendi; izin, SHA-256, callback ve Value sonucu denetlenir. İlk derleme Swift `!=` token boşluğu nedeniyle başarısız oldu; düzeltildikten sonra yetkili 8/izinsiz ret temel smoke geçti. CryptoKit bağı, callback/artifact kod bağı ve determinism açık; kapsamlı doğrulama yok.

- Dart VM effect kaynak üretimi açık manifest ve `package:crypto` SHA-256 bağıyla eklendi; izin/adapter/artifact ve primitive/byte sonucu kontrol edilir. Repo içi Dart parser paketinin kilitli crypto 3.0.8 bağıyla yetkili 8/izinsiz ret temel smoke geçti. Üretilen hedef bağımlılık bağı/paket bağlama, Dart Web, callback/artifact kod bağı ve kapsamlı doğrulama açık.

- Go importer statik olarak çözümlenen fonksiyon adlarını, public bayrağını, kaynak dosyasını ve P kimliğini koleksiyonda saklar; modül graph stub'u `@name:...`, hedef public giriş `@entry` ile bağlanabilir. İki Go modülünde isimle bağlanmış P sonucu 8 temel smoke geçti. İlk denemede kaldırılan stub'un sembol kaydı bağlı çıktıda kalınca doğrulama reddetti; türetilmiş çıktıda kaldırıldı, kaynak graph kaydı korunur. Bu kullanıcı tanımlı binding'dir: Go import graph'ının otomatik çıkarımı, çok paket/build çözümlemesi ve genel semantik açık.

- R/gmp+openssl effect kaynak üretimi açık manifestle eklendi; izin, raw adapter byte SHA-256 ve tip sınır kontrol kodu üretilir. Yalnız kaynak üretimi smoke yapıldı; R/openssl/gmp ortamı olmadığından sözdizimi, çalışma ve hash API davranışı doğrulanmadı. Paket bağı ve callback/artifact kod bağı da açık.

- Çoklu koleksiyon düzenlemesi aday P ve kaynak sembol bağlarını commit öncesi birlikte doğrular; geçersiz sembol tablosunu oluşturan değişiklik kabul edilmez. Process-local ledger, yarış ve crash garantileri hâlâ açık.

- Rust effect kaynak üretimi açık manifest ve `sha2` crate gereksinimiyle eklendi; izin/hash/callback ve Value sonucu denetim kodu üretilir. Yalnız kaynak üretimi smoke yapıldı; rustc ve bağlı/pinlenmiş sha2 hedef ortamı yok, derleme/çalıştırma, crate bağlama ve kapsamlı doğrulama yapılmadı. Callback/artifact kod bağı ve determinism açık.

- C/C++/AMD64 effect üretimi açık manifest ve harici OpenSSL `SHA256` ABI ile eklendi: EffectBinding izin bayrağı, artifact hash'i, callback ve Value sonucu denetlenir, byte argument/result kopyalanır. C/C++ libcrypto ile yetkili 8 ve izinsiz ret compile/run smoke geçti; AMD64 yalnız cross-assembly üretildi. Libcrypto byte/sürüm bağlama, ABI ve eşzamanlı dış bellek değişimi, callable kod bağı, determinism ve kapsamlı doğrulama açık.

- Lua effect kaynak üretimi açık manifest ve luaossl `openssl.digest` bağıyla eklendi; izin, artifact SHA-256, callback ve primitive/byte sonucu kontrol kodu üretilir. Yalnız kaynak üretimi smoke yapıldı; Lua/luaossl yok, sözdizimi, digest API, çalışma ve kapsamlı doğrulama yapılmadı. Hedef bağı pinleme ve callable/artifact kod bağı açık.

- Go kaynak graph importer go/parser + go/types özel kapalı importer ile SHA-256 bağlı birden çok package ve gerçek import kenarlarını çözümler; package-nitelikli çağrılar ortak P fonksiyon grafiğine indirilir. İki package/üç public giriş (`Main`, `Twice`, `Inc`) binary koleksiyon/reopen ve P sonuçları 8/9/8; çapraz package→Python sonucu 8 ve sağlanmamış `fmt` dış bağımlılığı ret temel smoke geçti. Public girişler ayrı P programları/heap'lerdir; paketler arası paylaşılan package-level state, build tags, harici/stdlib importlar, çoğu Go türü ve kapsamlı doğrulama açık. Go extractor binary/toolchain bağı henüz sabitlenmedi.

- Python Unicode kaynak graph importer hash bağlı, yalnız function tanımlı kapalı modüllerde `from module import function` ve nitelikli module function çağrılarını statik çözüp ortak P fonksiyonlarına bağlar. İki modül/üç public giriş binary reopen ve P sonuçları `x!`, `x!!`, `x!`; kaynak doğrulama temel smoke geçti. Relative/wildcard/cyclic import, modül başlatma, mutable global state, dinamik import/monkey patch ve bağımlılıklar ret; Python int hâlâ i32 profilidir, genel Python eşdeğerliği ve kapsamlı test açık. Public girişler ayrı P program/heap'tir.

- Çoklu public P girişleri için SharedProject ortak heap ve açık tipli global sözleşme eklendi; `globalLoad`/`globalStore` işlemleri varsayılan runtime'da ret, açık SharedProject'te önceden kontrol edilmiş durum üzerinde çalışır. İki girişte sayaç 1→2→2 ve bir girişte yaratılan nesnenin diğer girişte okunması 9 temel smoke geçti. Durum süreç içi ve sıralıdır; otomatik Python/Go module initialization, rollback, concurrency, kalıcı snapshot, adapter/effect entegrasyonu ve hedef kaynak üretimi açıkça yok; kapsamlı doğrulama yapılmadı.

- Python kapalı module graph için literal `str`/i32/bool global başlangıçları, `global` ile tipli atama ve modül nitelikli global okuma P state operasyonlarına indirilir; başlangıç state sözleşmesi koleksiyon binary'sinde saklanır. İki modül/iki public giriş binary reopen→ilk `start`→diğer girişten `start!`→ilk girişte `start!` temel smoke geçti. Başlatma yalnız basit annotated literal, mutasyon yalnız desteklenen açık `global` profili; genel Python initializer/import order, module attribute write, int aritmetiği, dış effect, runtime state snapshot/rollback, hedef emitterları ve kapsamlı doğrulama açık.

- Go kapalı package graph importer statik literal/zero `var` başlangıcını ve package-nitelikli global read/write işlemlerini ortak P state'e indirir. İki package/iki public giriş binary reopen→0→1→2→2 temel smoke geçti. Package state için yalnız bool/int32/int64/string byte ve bağımsız derleme zamanı sabitleri kabul edilir; init fonksiyonları, değişken bağımlılıklı/yan etkili initializer, standard/dış paket/build, concurrency, state snapshot/rollback ve hedef emitterları açık. Go toolchain bağlama ve kapsamlı doğrulama yapılmadı.

- Python P/0.2 emitter açık global manifest ve SharedProject state ile birden fazla public çıktıyı aynı heap/global değerlerde çalıştırır; her girişte global/sınıf sözleşmesi kontrol edilir ve yalnız o çağrının olayları döner. İki modülün ayrı üretilmiş Python girişleri ortak state'te `start`→`start!`→`start!` temel smoke geçti. JS/TS/Java/Go ve diğer hedeflerde global üretim hâlâ açık ret; çoklu hedef ABI, state snapshot/rollback/concurrency ve kapsamlı doğrulama açık.

- JavaScript/TypeScript açık global manifestli çıktı `createProjectState` ve aynı heap/global değerleri kullanan public giriş ABI'si üretir. Boolean/i32/i64/UTF-16/Unicode/bytes globals desteklenir; ref/array global açık ret. İki ayrı Node çıktısında ortak state `start`→`start!`→`start!` temel smoke geçti; TS yalnız ortak JS kaynağı üretir, bu paket derlenmedi. State nesnesi güvenlik sınırı değildir; class/heap kimlik eşleme, concurrency, state snapshot/rollback ve kapsamlı doğrulama açık.

- Go P/0.2 emitter açık bool/int32/int64/bytes global manifest ve Project ortak heap üretir; çoklu public koleksiyon tek Go kaynak dosyasına ad eşleme tablosuyla indirilir, `NewInitializedProject` saklı başlangıcı kurar. İki Go package/iki public giriş üretilmiş Go ile 0→1→2→2 ve otomatik başlangıç 0→1→1 temel smoke geçti. İlk geliştirme denemelerinde manifest importu/branch hataları düzeltilerek tekrarlandı. Ref/array/Unicode globals, hedefler arası ABI, concurrency/rollback ve kapsamlı doğrulama açık.

- Java P/0.2 emitter açık global manifest ve Project ortak heap üretir; çoklu public koleksiyon tek Java sınıfına isim eşlemesiyle indirilir ve `newInitializedProject` başlangıç değerlerini kurar. Go iki package/iki public giriş→Java ortak state 0→1→1 JDK 17 temel smoke geçti. Global ref/array, Java sınıf kimlik eşlemesi, concurrency/rollback ve kapsamlı doğrulama açık.

- Ruby açık global manifest ve ProjectState ile çoklu public koleksiyonu tek Ruby kaynağına indirir; public sınıf ad eşlemesi ve saklı başlangıç factory'si üretilir. İki Go package/iki public giriş→Ruby ortak state 0→1→1 temel smoke geçti. Global ref/array, heap/exception kimlik farkları, concurrency/rollback ve kapsamlı doğrulama açık.

- Dart VM açık global manifestli çoklu public proje tek Dart kaynağı, ortak heap/state ve saklı başlangıç factory'si üretir. Go iki package/iki giriş→Dart 0→1→1 temel smoke geçti; ilk çoklu wrapper denemesi yanlış yöntemi yeniden adlandırdığı için derlenmedi, düzeltilip tekrarlandı. Global ref/array, Dart Web, concurrency/rollback ve kapsamlı doğrulama açık.

- Swift açık global manifestli çoklu public proje tek kaynak, ortak heap/state ve saklı başlangıç factory'si üretir; global tip/sınır denetimi uygulanır. Go iki package/iki giriş→Swift 0→1→1 temel compile/run smoke geçti. Global ref/array, concurrency/rollback ve kapsamlı doğrulama açık.

- C/C++ çoklu public proje tek kaynak, proje sahipli ortak heap/global state ve saklı başlangıç; AMD64 aynı C lowering üzerinden cross-assembly üretir. Go iki package/iki giriş→C/C++ 0→1→1 derleme/çalıştırma, AMD64 yalnız assembly üretimi smoke geçti. Shared Result belleği Project'e ödünçtür: `result_release` Project belleğini serbest bırakmaz, `project_release` sonrası sonuç/olay pointer'ları geçersizdir. Ref/array globals, concurrency, bellek ömrü oracle'ı ve kapsamlı doğrulama açık. Çoklu proje emitterları aynı nominal sınıfın çakışan alan şemalarını ret eder.

- C# açık global manifestli çoklu public proje için tek sınıf, ortak Project heap/state ve saklı başlangıç kaynak üretimi eklendi. İki Go public giriş için yalnız kaynak üretimi smoke yapıldı; C# derleyicisi yok, derleme/çalıştırma, ABI, ref/array globals ve kapsamlı doğrulama açık.

- Kotlin açık global manifestli çoklu public proje için tek object, ortak Project heap/state ve saklı başlangıç kaynak üretimi eklendi. İki Go public giriş için yalnız kaynak üretimi smoke yapıldı; Kotlin derleyicisi yok, derleme/çalıştırma, ABI, ref/array globals ve kapsamlı doğrulama açık.

- Rust açık global manifestli çoklu public proje için tek kaynak, ortak Project heap/state ve saklı başlangıç kaynak üretimi eklendi. İki Go public giriş için yalnız kaynak üretimi smoke yapıldı; rustc yok, derleme/çalıştırma, ABI, ref/array globals ve kapsamlı doğrulama açık.

- PHP/GMP açık global manifestli çoklu public proje için tek kaynak, ortak Project heap/state ve saklı başlangıç kaynak üretimi eklendi. İki Go public giriş için yalnız kaynak üretimi smoke yapıldı; PHP/GMP yok, sözdizimi/çalıştırma, ABI, ref/array globals ve kapsamlı doğrulama açık.

- Lua açık global manifestli çoklu public proje için tek kaynak, ortak Project heap/state ve saklı başlangıç kaynak üretimi eklendi. İki Go public giriş için yalnız kaynak üretimi smoke yapıldı; Lua runtime yok, sözdizimi/çalıştırma, nullable/ref/array globals, ABI ve kapsamlı doğrulama açık.

- R/GMP açık global manifestli çoklu public proje için tek kaynak, ortak Project heap/state ve saklı başlangıç kaynak üretimi eklendi. İki Go public giriş için yalnız kaynak üretimi smoke yapıldı; R/GMP yok, sözdizimi/çalıştırma, ABI, ref/array globals ve kapsamlı doğrulama açık.

- ES module graph importer Acorn ile SHA-256 bağlı göreli named import/export fonksiyonlarını statik çözer; explicit i32/bool imzaları, literal bool/i32 `let`/`const` module başlangıcı ve shared ProjectState global erişimi desteklenir. İki modül/iki public giriş binary reopen→yorumlayıcı 0→1→2→2 ve üretilmiş Node public girişleri 0→1→1 temel smoke geçti. Bare/default/namespace/re-export/cyclic/dynamic import, genel module init/hoisting/side effect, Number genişliği, sınıflar ve kapsamlı doğrulama açık; Acorn/Node byte bağı henüz yok.

- TypeScript kapalı module graph importer TypeScript derleyicisiyle çok dosya tip çözümlemesi, göreli import eşlemesi ve explicit number/boolean imzaları yapar; transpile edilmiş ES graph P'ye bağlanır. İki modül/iki public giriş ve literal global state binary reopen→0→1→1 temel smoke, kaynak hash doğrulaması geçti. Profil Number'ı i32/-0 dışı sözleşmeyle sınırlar; genel TS/JS, type-only/re-export/dynamic/cyclic import, module side effect, compiler/SDK byte bağı ve kapsamlı doğrulama açık.

- Java graph koleksiyonu javac attribution ile statik sınıflar arası çağrı kenarları, sınıf→kaynak bağları ve public method imzaları çıkarır; SHA bağlı çok kaynak/çok giriş binary saklama ve sınırlı P yürütme sağlar. JDK 17 seçilebilir kaynak seviyesiyle p.Main→p.Other, üç public giriş P sonuç 8/9 ve binary reopen 8/8 temel smoke geçti; mevcut varsayılan kaynak seviyesi 21 korunur. Bu graph çağrı kenarlarını gösterir, tüm Java import/class loading, static field/init, instance method, dış bağımlılık ve genel Java proje semantiği değildir; compiler byte bağı ve kapsamlı test açık.

- Java graph profilinde javac bağlı static int/long/boolean alanlar, sıfır veya bağımsız literal başlangıcı ve statik field read/write ortak P state'e alınır. İki Java sınıfı/iki public giriş P 0→1→2→2 ve üretilmiş Java 0→1→1 JDK 17 temel smoke geçti. `final`/`volatile`, String/ref alanlar, class initializer blokları, bağımlı/yan etkili initializer, tam class-loading/initialization sırası ve concurrency açık ret; toolchain byte bağı ve kapsamlı doğrulama yok.

- Deneysel P `bigint` türü, toplama/çıkarma/çarpma, Python floor division/modulo, i32 dönüşümü ve büyük Unicode indeksini yorumlayıcı/Python emitter'a ekler. Açık `bigint-4096` Python graph profili int anotasyon ve global başlangıçlarını bu türe bağlar; 80 basamaklı aritmetik, negatif floor, büyük indeks/zero-division ve binary reopen ortak global state temel smoke geçti. Bu kaynak güvenliği için 4096 ondalık basamakla sınırlıdır; tam sınırsız Python int değildir. Diğer 16 hedef bigint'i açık reddeder; genel Python operatörleri, CPU/resource/exception oracle ve kapsamlı test açık.

- JavaScript/TypeScript P bigint lowering ES BigInt ile eklendi: 4096 basamak sınırı, Python işaretli floor division/modulo ve büyük Unicode indeks; shared global bigint desteklenir. Python bigint kaynağı→Node 80 basamaklı aritmetik ve iki giriş ortak büyük global temel smoke geçti. TypeScript bu paket için derlenmedi; diğer hedefler bigint'i açık reddeder, tam sınırsız semantik/bağımsız oracle ve kapsamlı test açık.

- Ruby P bigint lowering native Integer ile eklendi: 4096 basamak sınırı, Python işaretli floor division/modulo, büyük Unicode index ve shared global. Python kaynak→Ruby 80 basamak negatif floor ve çoklu public ortak büyük global temel smoke geçti; diğer henüz uygulanmayan hedefler ret, bağımsız oracle/kapsamlı test açık.

- Java P bigint lowering `java.math.BigInteger` ile eklendi: 4096 basamak sınırı, Python işaretli floor division/modulo, büyük Unicode index ve shared global. Python→Java 80 basamak negatif floor ve çoklu public ortak büyük global JDK 17 temel smoke geçti; diğer henüz uygulanmayan hedefler ret, bağımsız oracle/kapsamlı test açık.

- Go P bigint lowering `math/big.Int` ile eklendi: 4096 basamak sınırı, Python işaretli floor/modulo, büyük Unicode index, girdi ve shared global kopyaları. Python→Go 80 basamak negatif floor ve çoklu public ortak büyük global compile/run smoke geçti. Host'a dönen mutable bigint ve heap ABI'sinin tüm alias durumları, bağımsız oracle ve kapsamlı doğrulama açık.

- Dart VM P bigint lowering `BigInt` ile eklendi: 4096 basamak sınırı, Python işaretli floor/modulo, büyük Unicode index ve shared global. Python→Dart 80 basamak negatif floor ve çoklu public büyük global temel smoke geçti. Dart Web ve bağımsız oracle/kapsamlı test açık.

- PHP/GMP bigint kaynak üretimi, 4096 basamak, Python floor/modulo ve shared global üretimi eklendi. Yalnız kaynak üretimi smoke; PHP/GMP yok, sözdizimi/çalışma, GMP yuvarlama API'si ve kapsamlı oracle doğrulanmadı.

- R/GMP bigint kaynak üretimi, 4096 basamak, Python floor/modulo ve shared global üretimi eklendi. Yalnız kaynak üretimi smoke; R/GMP yok, sözdizimi/çalışma ve kapsamlı oracle doğrulanmadı.

- Kotlin/JVM BigInteger bigint kaynak üretimi, 4096 basamak, Python floor/modulo ve shared global üretimi eklendi. Yalnız kaynak üretimi smoke; Kotlin derleyicisi yok, derleme/çalışma ve kapsamlı oracle doğrulanmadı.

- C#/System.Numerics.BigInteger bigint kaynak üretimi, 4096 basamak, Python floor/modulo ve shared global üretimi eklendi. Yalnız kaynak üretimi smoke; C# derleyicisi yok, derleme/çalışma ve kapsamlı oracle doğrulanmadı.

- C/C++ GMP bigint lowering 4096 basamak, Python floor/modulo, büyük Unicode index, GMP nesnelerinin result/project ömründe temizlenmesi ve shared global ile eklendi. Python→C/C++ 80 basamak negatif floor ve çoklu public büyük global libgmp compile/run smoke geçti. AMD64 SysV GMP ABI varsayımıyla yalnız cross-assembly üretildi; ilk deneme prelude'da `strlen` eksikliğinden başarısız oldu, düzeltilip tekrarlandı. GMP binary/ABI bağı, C bellek/alias ömürleri, abort/resource davranışı ve kapsamlı oracle açık.

- Rust `num-bigint` kaynak üretimi, 4096 basamak, Python floor/modulo ve shared global üretimi eklendi. İlk üretim denemesinde Python generator string hatası düzeltildi; yalnız kaynak üretimi smoke, rustc ve pinlenmiş num-bigint hedef bağı yok. Derleme/çalışma ve kapsamlı oracle doğrulanmadı.

- Swift için harici `BigInt` modülü gerektiren bigint kaynak üretimi, 4096 basamak, Python floor/modulo ve shared global üretimi eklendi. Yalnız kaynak üretimi smoke; BigInt modülü repo içinde pinli/bağlı değil, derleme/çalışma ve kapsamlı oracle doğrulanmadı.

- Lua `lua-bint` (32768-bit çalışma alanı) bigint kaynak üretimi, 4096 ondalık basamak giriş/sonuç sınırı, Python floor/modulo ve shared global üretimi eklendi. Çarpma öncesi iki 4096 basamaklı operandın tam çarpımı 32768 bit alana sığar; kütüphane sabit genişlikli ve henüz hedefe pinlenmiş/bağlanmış değil. Yalnız kaynak üretimi smoke, Lua/lua-bint runtime yok; API, derleme/çalışma ve kapsamlı oracle doğrulanmadı.

- P yorumlayıcı, SharedProject ve izinli effect yürütücüsü için `max_bigint_digits` kaynak politikası 1..4096 arası yapılandırılabilir; girdi, literal, global erişimi ve hesap sonucu uygulanır. 2 basamak politikasıyla 9²=81 kabul ve 10²=100 kaynak sınırı temel smoke geçti. Bu üst limit Python'un gerçek keyfi aralığı değildir; üretilen hedeflerde politika henüz ayrı parametre olarak taşınmaz, sabit 4096 sınırı sürer. Çok büyük sayılar, global sınırlar ve kapsamlı kaynak/semantik oracle açık.

- P/0.2 deneysel binary64 türü ham 64-bit payload, işaret değiştirme, +/−/*/Python-style division ve NaN'e duyarlı karşılaştırmalarla yorumlayıcı/Python üreticisine eklendi. Python `python-f64` graph profili float anotasyonu ve literal global başlangıçlarını ortak state'e indirir. Python 1.5/2, negatif sıfır işareti, sıfıra bölme, NaN <= ve binary reopen shared global temel smoke geçti. NaN payload aritmetik sonrası platforma bağlıdır; float↔int karışımı, modulo/pow/rounding/exception kapsamı, diğer 16 hedef, bağımsız IEEE oracle ve kapsamlı test açık.

- JS/TS binary64 lowering ham bit taşıyan nesne ve DataView ile eklendi; signed zero/negation, Python-style division ve NaN karşılaştırması dahil P işlemleri ve shared f64 global uygulanır. Node negatif sıfır payload, sıfıra bölme ve NaN <= temel smoke geçti. TypeScript bu paket için derlenmedi; aritmetik NaN payload'ı hosta bağlı, genel JS Number/float karışımı ve kapsamlı IEEE oracle açık.

- Ruby binary64 lowering ham bit FloatValue ile eklendi; signed zero/negation, Python-style division, NaN karşılaştırmaları ve shared f64 global uygulanır. Ruby negatif sıfır, sıfıra bölme ve iki public giriş shared f64 temel smoke geçti. NaN payload aritmetikte hosta bağlı, float/int karışımı ve kapsamlı IEEE oracle açık.

- Go binary64 lowering F64 ham bit ABI ve `math` ile eklendi; signed zero, Python-style division, NaN karşılaştırması ve shared f64 global uygulanır. Negatif sıfır/zero division ve iki public giriş shared f64 compile/run smoke geçti. Float aritmetiğinde NaN payload'ı hosta bağlı, kapsamlı IEEE oracle açık.

- P/0.2 Java üreticisi `f64` değerini ham bitleri koruyan `Program.F64` ile ve Python sıfıra bölme hatası, karşılaştırma, heap dizisi ve paylaşılan global işlemleriyle üretir. Python kaynak grafiğinden iki public girişli Java çıktısı JDK 17 ile derlenip negatif sıfır (`8000000000000000`) ve paylaşılan durum üzerinden 1.5 (`3ff8000000000000`) için temel kontrolden geçti. NaN aritmetik payload'ı platforma bağlıdır; kapsamlı testler ve doğal Java `double` kaynak importu yapılmadı.

- Swift P/0.2 üretimi `f64` bitlerini `UInt64` olarak taşır; aritmetik, karşılaştırma, sıfıra bölme, heap dizileri ve paylaşılan global işlemleri üretir. Python kaynak grafiğinden çoklu public girişli örnek `swiftc` ile derlenip negatif sıfır ve paylaşılan 1.5 sonucu için temel kontrolden geçti. Swift kaynak float importu, NaN payload eşitliği ve kapsamlı testler doğrulanmadı.

- Dart VM P/0.2 üretimi `f64` için iki 32 bit parça ve `ByteData` kullanır; aritmetik, karşılaştırma, sıfıra bölme, heap dizisi ve paylaşılan global değerlerini içerir. Python kaynak grafiğinden çoklu girişli örnek Dart VM üzerinde negatif sıfır ve 1.5 paylaşılan durum için temel kontrolden geçti. Dart web, doğal Dart float importu, NaN payload eşitliği ve kapsamlı testler doğrulanmadı.

- C# P/0.2 kaynak üretimine `f64` bit taşıyıcısı, aritmetik/karşılaştırma, sıfıra bölme, dizi ve paylaşılan global desteği eklendi. İki public girişli Python float grafiği için kaynak üretimi kontrol edildi; bu ortamda C# derleyicisi yok, üretilen kaynak derlenmedi veya çalıştırılmadı. Doğal C# float importu ve kapsamlı testler yapılmadı.

- Kotlin P/0.2 kaynak üretimine `f64` bit taşıyıcısı, aritmetik/karşılaştırma, sıfıra bölme, dizi ve paylaşılan global desteği eklendi. İki public girişli Python float grafiği için kaynak üretimi kontrol edildi; ortamda Kotlin derleyicisi bulunmadığından kaynak derlenmedi veya çalıştırılmadı. Doğal Kotlin float importu ve kapsamlı testler yapılmadı.

- Rust P/0.2 kaynak üretimine `f64` bit taşıyıcısı, aritmetik/karşılaştırma, sıfıra bölme, dizi ve paylaşılan global desteği eklendi. İki public girişli Python float grafiği için kaynak üretimi kontrol edildi; Rust derleyicisi bulunmadığından derlenmedi veya çalıştırılmadı. Doğal Rust float importu ve kapsamlı testler yapılmadı.

- C ve C++ P/0.2 üretimi `f64` ham bit taşıma, aritmetik/karşılaştırma, sıfıra bölme, dizi ve proje global değerlerini içerir; IEEE binary64 varsayımları ve fast-math reddi eklenmiştir. Python grafiğinden çoklu girişli örnek C11 ve C++17 ile derlenip negatif sıfır ve 1.5 paylaşılan durum için temel kontrolden geçti. AMD64 f64 için platform bağlamı henüz eklenmediğinden açıkça reddeder. NaN payload eşitliği, doğal C/C++ float importu ve kapsamlı testler doğrulanmadı.

- PHP P/0.2 kaynak üretimine `f64` bit taşıyıcısı, aritmetik/karşılaştırma, sıfıra bölme, dizi ve paylaşılan global desteği eklendi. İki public girişli Python float grafiği için kaynak üretimi kontrol edildi; bu ortamda PHP/GMP bulunmadığından derleme veya çalıştırma yapılmadı. Doğal PHP float importu ve kapsamlı testler yapılmadı.

- Lua P/0.2 üretimine sekiz baytlık `f64` taşıyıcısı, `string.pack/unpack` üzerinden aritmetik/karşılaştırma, sıfıra bölme, dizi ve paylaşılan global desteği eklendi. İki public girişli Python float grafiği için kaynak üretimi kontrol edildi; Lua çalışma zamanı bulunmadığından çalıştırılmadı ve 8 baytlık `double` kontrolü IEEE davranışının tam kanıtı değildir. Doğal Lua float importu ve kapsamlı testler yapılmadı.

- R P/0.2 üretimine sekiz baytlık `f64` taşıyıcısı, aritmetik/karşılaştırma, sıfıra bölme, dizi ve paylaşılan global desteği eklendi; R'nin NaN karşılaştırma sonucu açıkça false'a çevrilir. İki public girişli Python float grafiği için kaynak üretimi kontrol edildi; R/gmp bulunmadığından çalıştırılmadı. Doğal R float importu ve kapsamlı testler yapılmadı.

- Önceki AMD64 f64 reddi, clang x86_64 Linux freestanding ortamında binary64 makroları ve `UINT64_C` tanımları eklenerek kaldırıldı. İki public girişli Python float projesinden AMD64 assembly üretildi; Linux ortamında bağlama/çalıştırma, libc ABI, NaN ve kapsamlı testler doğrulanmadı.

- Python işlev importu, yerel ve boş olmayan homojen `bool`/`int`/`float` list literalini P heap dizisine alır; takma adla yerinde atama, `len`, i32 indeks ile negatif indeks ve Python `IndexError` kontrolü vardır. P yorumlayıcıda takma adla atama ve sınır hatası temel kontrolü, JS kaynak üretimi ve Python proje grafiği alımı kontrol edildi. Bu sabit boyutlu dar profil genel Python listesi değildir: boş literal, append/silme, iç içe veya heterojen liste, dış API'de list ve bigint indeks desteklenmez; mevcut i32 profili Python sınırsız int yerine açıkça sınırlıdır. Emitter'ların tamamında derleme/çalıştırma ve kapsamlı test yapılmadı.

- Python importu boş argümanlı seçili yerleşik hataların `raise` biçimini ve tam tür eşleşmeli `try`/`except`/`finally` akışını P hata bölgelerine alır. Liste indeksinde normal dönüş, yakalanan `IndexError` ve finally içindeki liste değişikliği yorumlayıcıda temel kontrolden geçti; Java kaynak üretimi de kontrol edildi. Hata nesneleri/mesajları, kalıtımlı yakalama, bağlanmış `except ... as`, `else`, finally dönüşü ve try içinde yerel isim atamaları henüz desteklenmez; kapsamlı test yapılmadı.

- Python kaynak importu, yalnızca tipli parametreleri doğrudan alanlara atanmış `__init__` içeren basit sınıflarda nesne oluşturma, alan okuma/yazma ve kimlik paylaşımını P heap nesnelerine taşır. Aynı dar sınıf biçimi modüller arası açık import ile proje grafiğinde çözümlenir. Takma ad üzerinden alan ataması yorumlayıcıda ve çok kaynaklı grafikten üretilen Java kodunda çalıştırılıp 7 sonucu alındı. Metotlar, kalıtım, sınıf değişkenleri, dinamik özellikler, nesnelerin public API veya global durumdan aktarılması ve kapsamlı testler henüz desteklenmez.

- Önceki basit Python sınıf profiline tipli instance metotları ve statik bağlanmış `self`/nesne metot çağrıları eklendi; alan mutasyonu ve metottan metoda çağrı P işlevlerine çevrilir. Çok kaynaklı örnek Java ile derlenip 7 sonucu verdi. Kalıtım, override, dinamik metot bağlama, class/static metotları ve genel nesne API'si desteklenmez; kapsamlı test yapılmadı.

- Python için tek temel sınıftan `class Child(Base): pass` biçiminde miras alınan kurucu/alan/metotların somut alt sınıfa bağlanması eklendi; temel sınıfın tanım/import sırası denetlenir. İki modüllü miras örneği Java'ya çevrilip 42 sonucuyla çalıştırıldı. Override, `super`, çoklu kalıtım, polymorphic dispatch ve türler arası nesne geçirimi desteklenmez; bu genel Python kalıtımı değildir. Kapsamlı test yapılmadı.

- Seçili Python yerleşik hata hiyerarşisi `LookupError`, `ArithmeticError`, `Exception` ve `BaseException` yakalamasında, bilinen somut hata türleri için kaynak handler sırası korunarak kesin P handler'larına açılır. `IndexError` için `LookupError` önceliği ve normal dönüş yorumlayıcıda, Java kaynak üretimi temel olarak kontrol edildi. Özel hata sınıfları, hata nesneleri, genel hiyerarşi ve kapsamlı test henüz yok; bilinmeyen sınıflar reddedilir.

- Python importuna boş olmayan, benzersiz sabit string anahtarlı yerel sözlük literalinin P heap nesnesi olarak gösterimi eklendi; mevcut sabit anahtarın okunması/yazılması, takma ad ve `len` desteklenir. Takma ad üzerinden güncelleme yorumlayıcıda 7 sonucu verdi ve Java kaynak üretimi kontrol edildi. Dinamik/yeni/silinmiş anahtarlar, boş/nested sözlükler, genel sözlük API'si ve kapsamlı testler desteklenmez.

- Tek temel sınıflı dar Python profilinde instance metot override desteği eklendi: devralınan metotlar somut alt sınıfa özelleştirilir, böylece `self` üzerinden çağrı alt sınıf override'ına gider. Yorumlayıcı örneğinde temel sınıf metodu üzerinden override çağrısı 7 döndürdü. `super`, constructor override, çoklu kalıtım ve nesneyi temel tipli bir API üzerinden polimorfik aktarma desteklenmez; kapsamlı test yapılmadı.

- Python proje grafiği başlangıç değerlerinde aynı modülde daha önce başlatılmış scalar globallere başvuran, sınırlı saf literal aritmetiği ve string birleştirmesi desteklenir. Sıralı int, negatif sıfır/float ve string başlangıç değerleri temel olarak kontrol edildi. Bu statik alt küme genel modül yürütmesi, import yan etkileri veya hata üreten başlangıç ifadelerini desteklemez; kaynak boyutu ve bigint limitleri geçerlidir. Kapsamlı test yapılmadı.

- Python modül başlangıcında önceden tipli tanımlanmış scalar globalin aynı dar saf ifade kümesiyle sıralı yeniden atanması desteklenir; `a: int = 4; a = a * 3` başlangıcı 12 olarak kontrol edildi. Kontrol akışı, çağrılar ve genel modül yan etkileri hâlâ reddedilir; kapsamlı test yapılmadı.

- Python homojen yerel liste profili, P heap üzerinde paylaşılan liste nesnesi ve diziyle `append` işlemini destekleyecek şekilde genişletildi; takma adla ekleme ve negatif indeksli atama yorumlayıcıda ve derlenmiş Java'da 7 döndürdü. Büyütme mevcut diziyi kopyalar ve eski heap dizileri proje kaynak limitini tüketir; bu nedenle performans/kaynak sınırları Python listesiyle aynı değildir. Boş literal, heterojen/nested liste, silme ve public liste API'si hâlâ yok; kapsamlı test yapılmadı.

- Önceki Python `append` kopyalama yaklaşımı, ortak P `arrayAppend` işlemiyle değiştirildi: heap'teki aynı dizinin boyu değişir, takma adlar korunur ve bütçe yalnız eklenen eleman için artar. P yorumlayıcısı ile Python, JavaScript/TypeScript, Java ve Go üreticilerine bağlandı; Java ve Node örnekleri 7 döndürdü, Go derleme kontrolü geçti. Java kapasiteyi geometrik büyütür. Diğer hedefler bu yeni işlemi şimdilik açıkça reddeder (Swift reddi kontrol edildi); olay kimlikleri, tüm hedefler ve kapsamlı testler doğrulanmadı.

- Ortak `arrayAppend`, Ruby, Dart VM ve Swift hedeflerine de bağlandı; takma adla append ve negatif indeks örneği üçünde 7 döndürdü. Bu örneğin ortaya çıkardığı Ruby CFG sonuç/blok parametresi kapsamı düzeltildi. Kapsamlı kontrol ve tüm hedeflerdeki olay kimliği eşitliği yapılmadı.

- Ortak `arrayAppend` PHP, Lua, R ve Rust kaynak üreticilerine de eklendi; Python liste örneğinden dört kaynak üretimi kontrol edildi. Bu ortamda bu hedeflerin çalışma zamanları/derleyicileri bulunmadığından derleme veya çalıştırma doğrulanmadı; kapsamlı testler bekliyor.

- C# ve Kotlin kaynak üreticileri ortak `arrayAppend` işlemini büyüyebilen koleksiyonlarıyla üretir. Python liste örneğinden her iki kaynak üretildi; yerel derleyici bulunmadığı için derleme/çalıştırma ve kapsamlı testler yapılmadı.

- C/C++ ortak `arrayAppend` için arena zinciri güncellenerek dizi tamponu geometrik olarak yeniden boyutlandırılır; eski tamponlar tutulmaz. C11/C++17 alias örneği 7 döndürdü, GMP bigint birleşimi derlenip çalıştı; AMD64 Linux assembly normal ve bigint örneklerinde üretildi. AMD64 bağlama/çalıştırma ve kapsamlı testler yapılmadı. Böylece `arrayAppend` tüm 17 üreticide en az kaynak üretim aşamasına ulaşmıştır; bu tam dil desteği veya platform eşdeğerliği kanıtı değildir.

- Python yerel `list[int]`, `list[bool]` ve açık float profilinde `list[float]` anotasyonuyla boş liste oluşturma ve ardından append eklendi; boş listeden append/negatif indeks yorumlayıcı temel kontrolü 42 döndürdü. Tür karışımı, genel list API ve kapsamlı testler hâlâ yok.

- Önceki sabit alanlı dict denemesi, P heap üzerinde ortak kimlikli, Unicode anahtarlı ve tipli değerli dinamik sözlükle değiştirildi: yeni anahtar ekleme, güncelleme, silme, uzunluk ve bulunmayan anahtarda `python.KeyError`; toplam giriş ve anahtar kod noktası kaynak limitleri vardır. Python `dict[str, T]` boş literal ve homojen literal/çalışma zamanlı anahtarları bu işlemlere çevrilir. P yorumlayıcı ve üretilmiş Python/Node örnekleri takma ad, ekleme ve silme için temel kontrolden geçti. Bu başlangıç yalnız Python ve JS/TS üretimine bağlandı; diğer hedefler açık ret vermelidir. Heterojen/nesne anahtar ve değerleri, public dict API, iterasyon, nesne hataları ve kapsamlı testler yapılmadı.

- Dinamik P dictionary Ruby, Go ve Java üreticilerine bağlandı. Ekle/sil/oku örneği Ruby ve Java'da 7 döndürdü; Go kaynağı derlendi. Anahtarlar Unicode kod noktalarını korur; olay kimlikleri/eşdeğerliği ve kapsamlı testler henüz doğrulanmadı.

- Dinamik P dictionary Swift ve Dart VM üreticilerine bağlandı; ekle/sil/oku örneği ikisinde 7 döndürdü. Swift'in mevcut Event biçimi dictionary anahtarını taşımıyor; olay izi eşdeğerliği iddia edilmez. Heap doğrulaması nullable dictionary dizilerini ve Go'nun bu dizilerde null varsayılanını da düzenler; kapsamlı test yapılmadı.

- Dinamik P dictionary C# ve Kotlin kaynak üreticilerine bağlandı; Python ekle/sil/oku örneğinin kaynakları üretildi. Derleyiciler yerel olarak bulunmadığından bu iki hedef çalıştırılmadı; kapsamlı testler ve olay eşdeğerliği doğrulanmadı.

- Dinamik P dictionary Rust kaynak üreticisine bağlandı; Python örneğinden kaynak üretildi, yerel Rust derleyicisi bulunmadığı için derlenmedi/çalıştırılmadı. Rust'un mevcut string olay biçimi dictionary anahtarını taşımıyor; iz eşdeğerliği ve kapsamlı testler doğrulanmadı.

- Dinamik P dictionary PHP, Lua ve R kaynak üreticilerine bağlandı; Python ekle/sil/oku örneği için kaynak üretimi kontrol edildi. Çalışma zamanları yerel olarak bulunmadığından derleme/çalıştırma yapılmadı; kapsamlı testler ve olay eşdeğerliği bekliyor.

- Dinamik P dictionary C/C++ üretimine eklendi: anahtarlar kod noktalarıyla karşılaştırılır, silinen anahtarın arena belleği serbest bırakılır ve giriş tamponu geometrik büyür. Ekle/sil/oku örneği C11 ve C++17'de 7, GMP bigint birleşimi de 7 döndürdü; AMD64 assembly iki biçimde üretildi, Linux'ta bağlanıp çalıştırılmadı. C ailesinde anahtar araması şu anda doğrusal ve olay kayıtları anahtarı taşımıyor. 17 üreticide kaynak yolu bulunması tam dil desteği, kapsamlı test veya platform eşdeğerliği kanıtı değildir.

- Python dinamik sözlüklerde `in`/`not in`, ortak P `dictContains` ile temsil edilir ve 17 hedefin kaynak üretimine bağlanır. P yorumlayıcıda var/yok, Node ve Dart'ta true/false, C11'de true temel kontrolü yapıldı; AMD64 assembly ve diğer kaynaklar üretildi. Çalışma ortamı olmayan hedefler, olay detayları ve kapsamlı doğrulama bekliyor.

- Ortak P `dictKeyAt` insertion sırasındaki Unicode anahtarı döndürür; Python importer'ı sözlük boyutunu değiştirmeyen dar `for key in dict` akışını P döngüsüne çevirir. Anahtar silinip yeniden eklendiğinde sona gider. P yorumlayıcıda sırayı değiştiren örnek, Python/JS/TS, Java, Go, Ruby, Swift ve Dart kaynak yolları eklendi; JS, Java, Go, Ruby, Swift, Dart örneklerinde `firstsecond` alındı. Döngü sırasında alt indis ataması/silme, `break`/`else`, değişkenin döngü dışına taşması ve genel iterator protokolü reddedilir; diğer hedefler şimdilik açık ret ve kapsamlı testler bekliyor.

- `dictKeyAt` kalan C/C++/AMD64, C#, Kotlin, Rust, PHP, Lua ve R üreticilerine de yayıldı; ekleme sırası için gerekli hedef içi sıra kayıtları eklendi. C11/C++17 sözlük döngüsü `firstsecond` döndürdü, AMD64 assembly ve derleyicisi bulunmayan hedeflerin kaynakları üretildi. PHP/Lua/R/Rust/C#/Kotlin çalışma doğrulaması ve tüm hedeflerin sıralama/olay eşdeğerliği henüz yapılmadı.

- Python nesne profilinde aynı nominal sınıf türüyle anotasyonlu iç işlev parametreleri, dönüşleri ve yerel değişkenler desteklenir; modül grafiğinde sınıf anotasyonunun tanım/import sırası kontrol edilir. Ayrı modülden `Box` iç işlevine nesne aktaran Java örneği 42 döndürdü. Public nesne ABI'si, temel sınıf parametresine alt sınıf nesnesi ve genel polimorfik dispatch hâlâ reddedilir; kapsamlı test yapılmadı.

- Python dinamik sözlüklerde homojen değer türü olarak yerel listeler, sözlükler ve aynı nominal sınıf nesneleri de kabul edilir; bunlar kopyalanmadan ortak heap referansıyla taşınır. İç içe listeye append örneği P yorumlayıcı, Java ve C'de 7 döndürdü. Heterojen değerler ve genel public koleksiyon ABI'si hâlâ desteklenmez; kapsamlı test yapılmadı.

- Python sözlük döngüleri, önceki sıralı anahtar profiline ek olarak `keys()`, `values()` ve iki isimli `items()` biçimlerini mevcut P işlemleriyle alır. P yorumlayıcı temel örneklerinde sırasıyla `ab`, `xy` ve `xy` sonuçları alındı. Döngüde mutasyon, iterator nesnelerinin kaçması, genel unpacking ve kapsamlı testler desteklenmez.

- Homojen yerel Python listesinde boyut değişmeyen `for value in list` akışı, mevcut ortak heap/döngü işlemleriyle temsil edilir; `[3, 4, 5]` üzerinde son değeri taşıyan P yorumlayıcı örneği 5 döndürdü. Döngü sırasında append/alt indis atama/silme, değişkenin döngü dışına taşması ve genel iterator protokolü reddedilir; kapsamlı test yapılmadı.

- Python `dict[str, T]` sözlüğü tipli public P işlevlerine girdi/çıktı olarak alınabilir. `SharedProject.new_dictionary` aynı proje heap'inde sıralı sözlük oluşturur, `dictionary_items` içeriği okur; iki public işlevin aynı sözlüğe yazıp diğerinden okuduğu örnek 7 ve `[('a', 3), ('z', 7)]` verdi. Bu ilk ABI yalnız P SharedProject yorumlayıcısındadır: hedef sahipli sözlük handle ABI'si henüz yok; kaynak üreticileri sözlük girdilerini ve sözlük döndüren işlevleri açıkça reddeder. Liste/nesne public ABI'si ve kapsamlı testler bekliyor.

- JavaScript paylaşılan proje çıktısına scalar değerli dictionary handle ABI'si eklendi: `newDictionary` tip/anahtar doğrular ve proje heap'ine ait gizli kayıtla handle üretir; girişler tür ve heap sahipliği açısından doğrulanır, `dictionaryItems` sıralı okur. İki ayrı public çıktı arasında aynı handle ile yaz/oku (2, 7), sıralı içerik ve farklı proje handle reddi Node'da kontrol edildi; public işlevin sözlük döndürmesi de 5 ile kontrol edildi. TypeScript aynı kaynak yolunu kullanır fakat TS derleyici çalıştırılmadı. Diğer hedeflerin public dict ABI'si reddedilmeye devam eder; nested public değerler ve kapsamlı doğrulama yok.

- Üretilen Python paylaşılan proje kodu, scalar değerli public dictionary handle'ını `SharedProject` heap/tür kontrolüyle kabul eder ve döndürebilir. İki ayrı üretilmiş public işlevin ortak handle'a yazıp okuduğu örnekte 2, 7 ve sıralı içerik görüldü. Nested public değerler ve kapsamlı doğrulama henüz yok.

- Java çoklu public proje çıktısına scalar değerli sahiplik kontrollü `DictionaryHandle`, `newDictionary` ve sıralı `dictionaryItems` eklendi. İki public işlev arasında aynı handle ile yaz/oku 2 ve 7 verdi; farklı proje handle'ı reddedildi, public sözlük dönüşü 5 ile kontrol edildi. Değer/anahtarlar doğrulanır ve Unicode dizileri kopyalanır. Nested public değerler, kapsamlı test ve diğer hedeflerin handle ABI'si hâlâ eksik.

- Go çoklu public proje çıktısına scalar dictionary için heap sahiplikli `DictionaryHandle`, `NewDictionary` ve sıralı `DictionaryItems` eklendi; Unicode anahtar ve değişebilir büyük sayı/metin değerleri kopyalanır. Ortak handle ile iki public işlev 2 ve 7 döndürdü, farklı proje handle'ı reddedildi ve public sözlük dönüşü 5 ile çalıştı. Nested public değerler ve kapsamlı doğrulama henüz yok.

- P heap'e tür etiketiyle taşınan `dynamic` değer ve açık box/type-check/unbox işlemleri eklendi. Python heterojen yerel liste/sözlük literal, güncelleme ve append değerleri kutulanır; `isinstance(..., str/bool/float)` gerçek tür dalında daraltma yapar (float profil gerektirir). P ve üretilen Python temel örneklerinde heterojen sözlük `hello`/`other`, liste `world` döndürdü. Bu başlangıç `int`/bool alt tür ilişkisini, genel dinamik işlemleri, public dinamik ABI'yi veya diğer hedefleri henüz kapsamaz; desteklemeyen üreticiler açık ret vermelidir. Kapsamlı testler yapılmadı.

- P tagged dynamic box/is/unbox ve dynamic dizi varsayılanı JavaScript/TypeScript, Ruby, Go ve Java üretiminde de temsil edilir. Heterojen liste ve `isinstance(str)` örneği Node, Ruby, Go ve Java'da `world`, Node sözlük örneği `other`/`hello` verdi. Bunlar genel Python dinamik semantiği veya bool'un int alt tür ilişkisi değildir; diğer hedefler ve kapsamlı testler bekliyor.

- Heterojen P değerinde Python `isinstance(value, int)`, bool dahil Python alt tür ilişkisini kontrol eder; P ve Node örneklerinde bool/int/string için true/true/false görüldü. Bool'u int'e dönüştürmeden kimliği korunur; int daraltmasıyla genel aritmetik veya nesne davranışı henüz desteklenmez.

- Tagged dynamic değerler Dart VM ve Swift üretimine yayıldı; heterojen liste/append/`isinstance(str)` örneği ikisinde `world` döndürdü. Genel dinamik nesne davranışı ve kapsamlı testler henüz yok.

- Tagged dynamic değerler Kotlin ve C# kaynak üretiminde temsil edilir; heterojen liste örneği için kaynak üretildi. Yerel derleyiciler bulunmadığından derleme/çalıştırma ve kapsamlı doğrulama yapılmadı.

- Rust üreticisine referansla taşınan tagged dynamic değerler ve dynamic dizi varsayılanı eklendi; heterojen liste örneğinden kaynak üretildi. Rust derleyicisi bulunmadığından derleme/çalıştırma ve kapsamlı doğrulama yapılmadı.

- Tagged dynamic değerler PHP/Lua/R kaynak üretimine bağlandı; heterojen liste örneği için kaynaklar üretildi, Lua bigint ile dynamic varsayılanlarının birlikte kaynakta bulunduğu kontrol edildi. Çalışma ortamı olmadığı için derleme/çalıştırma ve kapsamlı doğrulama yapılmadı.

- Tagged dynamic değerler C/C++/AMD64 üretimine yayıldı. Heterojen liste örneği C11/C++17'de `world`, GMP bigint birleşiminde 3 verdi; AMD64 assembly iki örnekte üretildi fakat çalıştırılmadı. C kutuları arena içinde sonuç/proje bırakılıncaya kadar yaşar; uzun süreli tekrarlı kutulama bellek büyütebilir. Tüm 17 hedef için kaynak üretimi artık bulunur; derleyicisi bulunmayan hedefler, olay eşdeğerliği, genel Python dinamik semantiği ve kapsamlı testler hâlâ doğrulanmadı.

- P'ye immutable tür/ata listesi/Unicode mesaj taşıyan exception değeri, throw/rethrow, mesaj ve tür sorgusu ile handler'a nesne bağlama eklendi. Python'da boş gövdeli özel `Exception` alt sınıfları, bir string mesajla oluşturma, kalıtımlı yakalama, `as`, `str` ve yakalananı yeniden fırlatma bu yola bağlandı; ayrı kaynak modüllerindeki alt sınıf örneği `oops`, iç içe rethrow/`isinstance` örneği P ve üretilmiş Python'da `message` verdi. Yerleşik örtük hataların nesne payload'u, traceback/cause, genel exception nesnesi davranışı ve Python kaynak yüzey adapter'ı henüz desteklenmez. Diğer hedefler yanlış kod üretmemek için yeni işlemleri açıkça reddeder; kapsamlı testler yapılmadı.

- Payload taşıyan P exception nesnesi JavaScript/TypeScript üretimine eklendi; mesaj, ata eşleşmesi, handler bağlama ve rethrow içeren örnek Node'da `message` verdi. TypeScript derleyicisi çalıştırılmadı; örtük yerleşik hataların payload'u, traceback/cause ve kapsamlı doğrulama hâlâ eksik.

- Payload taşıyan P exception nesnesi Java üretimine eklendi; public sonuçta immutable tür/ata/mesaj erişimi, handler bağlama ve rethrow vardır. Kalıtımlı yakalama ve iç içe rethrow örneği JDK 17'de `message` döndürdü. Yerleşik örtük hataların payload'u, traceback/cause ve kapsamlı doğrulama hâlâ eksik.

- Payload taşıyan P exception nesnesi Go üretimine eklendi; tür/ata/mesaj, handler bağlama ve yeniden fırlatma örneği Go'da `message` döndürdü. Örtük hataların nesne payload'u, traceback/cause ve kapsamlı doğrulama hâlâ eksik.

- Payload taşıyan P exception nesnesi Ruby üretimine eklendi; ata eşleşmesi, handler bağlama ve iç içe rethrow örneği `message` döndürdü. Örtük hata payload'u, traceback/cause ve kapsamlı doğrulama hâlâ eksik.

- Payload taşıyan P exception nesnesi Swift üretimine eklendi; kalıtımlı yakalama ve handler içinde mesajı nesne alanına aktaran örnek `message` döndürdü. Swift'in mevcut `try` bölgesinde return kısıtı sürüyor; exception dizi varsayılanı tanımlanmadığından açık ret eklendi. Traceback/cause ve kapsamlı doğrulama yok.

- Payload taşıyan P exception nesnesi Dart VM üretimine eklendi; iç içe rethrow ve kalıtımlı handler örneği `message` döndürdü. Try bölgelerinin terminal tamamlanma tespiti de genişletildi. Örtük hataların payload'u, traceback/cause ve kapsamlı doğrulama yok.

- Payload taşıyan P exception nesnesi C# ve Kotlin kaynak üretimine eklendi; handler bağlama ve kalıtımlı yakalama örneklerinden kaynak üretildi. Yerel derleyiciler bulunmadığından derleme/çalıştırma doğrulanmadı. Kotlin try içi return kısıtı, örtük hata payload'u, traceback/cause ve kapsamlı testler sürüyor.

- Payload taşıyan P exception nesnesi PHP, Lua ve R kaynak üretimine eklendi; kalıtımlı handler örneklerinin kaynakları üretildi. Çalışma ortamları bulunmadığından derleme/çalıştırma doğrulanmadı; Lua/R try içi return kısıtları, örtük payload, traceback/cause ve kapsamlı testler sürüyor.

- Payload taşıyan P exception nesnesi C/C++/AMD64 üretimine eklendi; hata payload'u try/finally boyunca korunur, sonuçtaki `Value` ile arena ömrü içinde erişilebilir. Kalıtımlı iç içe rethrow C11/C++17'de `message`, finally içindeki yeni hatanın eskisini bastırması P ve C'de `new` verdi; AMD64 assembly üretildi, çalıştırılmadı. Payload belleği result/project ömrüne bağlıdır; traceback/cause, örtük hata nesneleri ve kapsamlı testler yok.

- P class şemasına tek ebeveyn ve doğrulanmış devralınan alan düzeni, subtype uyumluluğu ve somut heap türüne göre kapsamı doğrulanan `virtualCall` eklendi. Python kaynak grafiğinde temel sınıf tipli iç işleve alt sınıf nesnesi geçirilip override çağrısının çalışma anındaki nesne türüne göre seçilmesi sağlandı; çok modüllü örnek P SharedProject ve üretilmiş Python'da 7 verdi. Diğer hedefler virtualCall'ı açık reddeder. Çoklu kalıtım, `super`, açık nesne public ABI'si ve kapsamlı testler yok.

- Runtime nesne türüne göre P `virtualCall`, JavaScript/TypeScript kaynak yoluna bağlandı; temel tür parametresindeki alt sınıf override örneği Node'da 7 verdi. TypeScript derlemesi ve kapsamlı doğrulama yapılmadı; public nesne ABI'si ve genel Python polimorfizmi eksik.

- Java üreticisi heap nesnesinin somut sınıf kimliğine göre P virtualCall hedefini seçer. Temel parametreye sırasıyla alt sınıf ve temel sınıf nesnesi geçiren JDK 17 örnekleri 7 ve 42 döndürdü. Public nesne ABI'si, çoklu kalıtım ve kapsamlı doğrulama yok.

- Go üreticisi heap nesnesinin somut sınıf kimliğine göre P virtualCall hedefini seçer; temel tür parametresine alt sınıf geçirildiğinde override örneği 7 döndürdü. Public nesne ABI'si ve kapsamlı doğrulama yok.

- Ruby üreticisi P virtualCall için heap nesnesinin somut sınıf kimliğini kullanır; temel tür parametresinde alt sınıf override örneği 7 döndürdü. Public nesne ABI'si ve kapsamlı doğrulama yok.

- Dart VM ve Swift üreticileri P virtualCall için heap nesnesinin somut sınıf kimliğini kullanır; temel türde alt sınıf override örneği her ikisinde 7 döndürdü. Public nesne ABI'si ve kapsamlı doğrulama yok.

- Kotlin ve C# üreticilerine somut heap sınıf kimliği üzerinden P virtualCall eklendi; Python override örneğinden kaynaklar üretildi. Derleyiciler yerel olarak bulunmadığından çalıştırma ve kapsamlı doğrulama yapılmadı.

- PHP, Lua ve R üreticilerine heap nesnesinin sınıf kimliği üzerinden P virtualCall kaynak üretimi eklendi. Override örneğinden kaynaklar üretildi; bu ortamda ilgili çalışma ortamları bulunmadığından çalıştırma ve kapsamlı doğrulama yapılmadı.

- C/C++ üreticileri heap nesnesinin sınıf kimliğiyle P virtualCall seçer; temel parametrede alt sınıf override örneği C11/C++17'de 7 döndürdü. AMD64 assembly üretildi fakat çalıştırılmadı; public nesne ABI'si ve kapsamlı doğrulama yok.

- Rust üreticisine somut heap sınıf kimliği üzerinden P virtualCall kaynak üretimi eklendi; override örneğinden kaynak üretildi. Rust derleyicisi bulunmadığı için çalıştırılmadı. Böylece sanal çağrı 17 hedefte kaynak aşamasındadır; public nesne ABI, çoklu kalıtım ve kapsamlı doğrulama hâlâ yok. Rust payload exception açık ret olarak kalır.

- Rust payload exception için önceki açık ret yerine kaynak üretimi eklendi: exception kullanılan programlarda `Result<..., String>` kanalı tagged `PError` tipine çevrilir; tür/atalar/mesaj, handler bağlama ve rethrow kaynakta taşınır. Örnekten kaynak üretildi ve hata imzalarının dönüşümü incelendi; ortamda rustc bulunmadığından kaynak derlenmedi veya çalıştırılmadı. Rust try içi return, örtük hata nesneleri, traceback/cause ve kapsamlı doğrulama hâlâ eksik; kaynak üretimi doğruluk kanıtı değildir.

- P sınıf kaydı sıralı çoklu ebeveynleri, çevrim ve tutarsız C3 yöntem sırası reddini destekler; ortak heap alt tür denetimi çoklu ebeveynleri dolaşır. Python kaynak profili aynı kurucu/alan düzenine sahip sınıflarla sınırlı çoklu kalıtımı ve somut nesnenin C3 sırasına bağlanan sıfır argümanlı `super().method(...)` çağrısını alır; proje graph'ında önceden bağlanmış çoklu temel sınıflar çözülür. Elmas örneği P yürütücüsünde ve üretilen Python'da 7 döndürdü. Farklı kurucu/alan düzenleri, özel exception çoklu kalıtımı, genel Python super biçimleri ve public nesne ABI'si desteklenmez; diğer hedeflerde çoklu kalıtım birleşimi çalıştırılmadı, kapsamlı doğrulama ertelendi.

- SharedProject için heap sahipliği kontrol edilen `new_object`/`object_fields` ve `new_array`/`array_items` eklendi; Python kaynak importer'ın `project_handles=True` seçeneği nesne/list public girişlerine izin verir. P yürütücüsü ve Python üretilmiş kodu paylaşılan heap üzerinde nesne girişini doğrular; basit alan okuması ikisinde de 42 verdi, dizi oluşturma/okuma kontrol edildi. Diğer hedefler nesne/dizi girdisini açık reddeder. Proje graph/CLI entegrasyonu, diğer hedef ABI'leri, genel Python koleksiyon dönüşümü ve kapsamlı doğrulama henüz yok; dönen iç referanslar proje heap'ine bağlıdır.

- Python graph manifestindeki `projectHandles: true`, sınırlı nesne/list public profilini açıkça etkinleştirir. Aynı kaynak kayıtlarının ayrı girişlerinde class/list nominal kimlikleri kaynak kayıtlarının özetinden üretilir; iki public giriş ortak heap'teki aynı nesnenin alanını 42 olarak okudu. Kimlikler kaynak setine bağlıdır; kaynak değişince önceki handle'ların taşınması garanti edilmez. Python dışı hedeflerde nesne/dizi giriş ABI'si, genel koleksiyon ve kapsamlı proje doğrulaması hâlâ eksik.

- SharedProject `new_list`/`list_items`, sınırlı sayısal typed Python liste düzenini sahipli heap üzerinde oluşturur ve anlık görünümünü verir. Ortak graph'ın bir girişinde append ve diğerinde okuma P yürütücüsüyle ve üretilen Python ile sırasıyla 42/8 sonuçlarını verdi. Heterojen ve iç içe liste public ABI'si, diğer hedefler ve kapsamlı doğrulama henüz destek/kanıt kapsamı dışındadır.

- Açık project handle profilinde `list[object]`, etiketli P dynamic değerleriyle sınırlı heterojen liste girişini kabul eder. Aynı listede Unicode ve bool değerlerinin iki girişte `isinstance` ile okunması P ve Python üretimi için temel smoke'ta doğrulandı. Değerler host tarafında açık `DynamicValue` ile verilmelidir; genel Python object semantiği, otomatik boxing/unboxing ve diğer hedeflerin public ABI'leri henüz yok.

- Python graph `dict[str, object]` sınırlı dynamic değer sözleşmesiyle alınır; SharedProject dictionary handle ve Python hedefinde etiketli Unicode/bool değerlerini iki public girişte okumaya yönelik temel smoke başarılıdır. Host değerleri açık `DynamicValue` ile sağlar; diğer hedef dictionary ABI'leri dynamic değerleri reddeder, genel Python object ve kapsamlı doğrulama yoktur.

- SharedProject'e verilen dynamic değerlerin içindeki bigint değerleri proje bigint basamak politikasına göre de denetlenir; üç basamak sınırında dört basamaklı etiketli değer RESOURCE_LIMIT ile reddedildi. Bu kontrol tek başına tüm hedef runtime'larının yapılandırılabilir bigint politikası uyguladığını kanıtlamaz.

- JavaScript paylaşılan proje ABI'si temel scalar alanlara sahip nominal nesne girdileri için sahipli WeakMap handle, alan doğrulama, `newObject` ve `objectFields` sağlar; aynı graph'taki iki giriş 42 okudu ve yabancı nesne reddedildi. TypeScript aynı kaynak üretimini kullanır ancak derlenmedi. Nullable nesne girdisi, liste/array girdisi, karmaşık nesne alanları ve diğer hedeflerin nesne ABI'leri açık eksiktir; kapsamlı ve hostile-host doğrulaması yapılmadı.

- JavaScript ortak heap dizileri ve sayısal typed Python listeleri sahipli WeakMap handle olarak sunar (`newArray`, `arrayItems`, `newList`, `listItems`); alan/tür/uzunluk girişte denetlenir. İki giriş arasında append/okuma Node'da 42/8 ve liste 42,8 sonucu verdi. TypeScript aynı kaynak üretimini kullanır ancak derlenmedi; heterojen dinamik liste ABI'si, nullable ve karmaşık liste elemanları, hostile-host ve kapsamlı doğrulama henüz yoktur. Kaynak sınırında kısmi liste oluşturma rollback garantisi verilmez.

- JavaScript paylaşılan liste ABI'sine açık `dynamic(kind,value)` oluşturucusuyla etiketli bool/i32/i64/bigint/f64/Unicode değerleri eklendi. Unicode ve bool içeren `list[object]` iki girişte Node üzerinde true/true sonucu verdi. Referans içeren dynamic değerler, genel Python object semantiği, dynamic dictionary ABI'si ve TypeScript derleme doğrulaması hâlâ eksiktir.

- JavaScript shared dictionary handle ABI, etiketli scalar dynamic değerleri de doğrular ve taşır; `dict[str, object]` Unicode/bool örneği iki girişte Node ile true/true verdi. Referans içeren dynamic değerler ve genel Python object semantiği açık kapsam dışıdır; TypeScript derlenmedi, kapsamlı test yapılmadı.

- Mevcut Java `emit_java_project` yolu MultiProject üzerinde revision kontrolüyle erişilebilir; seçilen collection public girişlerini tek `Program` sınıfında aynı `Project` ve heap üzerinde üretir; method isimlerinin eşlemesi döndürülür. İki primitive giriş JDK 17 ile 41/42, bir girişin değiştirdiği scalar dictionary diğer girişte 42 verdi. Uyuşmayan runtime ve function kimliği çakışması reddedilir; effect adapter, public nesne/list ABI, tüm Java source semantics, toolchain binding ve kapsamlı doğrulama henüz yoktur.

- Düzeltme: 251d2c5 mevcut `emit_java_project_v02` dosyasını yanlışlıkla değiştirmişti; 243833d önceki mimariyi, sınıf sözleşmesi doğrulamasını ve `newInitializedProject` davranışını geri getirdi. Eklenen MultiProject revision denetimi korundu; orijinal çoklu giriş üreticisi ve ortak sözlük smoke JDK 17'de tekrar 42/42 verdi.
- Java ortak Program/Project üzerinde scalar alanlı nesne handle girdisi, `newObject` ve `objectFields` eklendi; bir girişin nesne alanına yazdığı 42 diğer girişte ve host okumasında görüldü. Heap sahipliği ve nominal alt sınıf doğrulanır. Nullable nesne, karmaşık alanlar, liste/array ve dynamic public ABI hâlâ eksik; genel Java/Python proje semantiği ve kapsamlı doğrulama yok.

- Java çoklu girişli ortak Project, sayısal typed Python listeleri için `newList`/`listItems` sağlar; ilk girişin append ettiği öğe ikinci girişten ve hosttan JDK 17 smoke'ta 42/8/[42, 8] olarak görüldü. Heterojen dynamic listeler, iç içe referanslar, bağımsız array handle ve kapsamlı doğrulama hâlâ eksiktir.

- Java shared Project için `dynamic(kind,value)` ve opaque DynamicHandle ile scalar etiketli heterojen list/dict ABI'si eklendi. Unicode/bool içeren liste ve sözlük, iki public girişte JDK 17 smoke'larında true/true döndürdü; host görünümünde Unicode kopyalanır. Dynamic nesne/referanslar, genel Python object semantiği ve kapsamlı doğrulama hâlâ eksiktir.

- Go ortak Project/heap için scalar alanlı nominal `ObjectHandle`, `NewObject` ve `ObjectFields` eklendi; iki girişte alan yazma/okuma ve host okuması Go smoke'ta 42/42/42 verdi. bool/i32/i64/Unicode alanları kabul edilir; bigint/f64 ve karmaşık alanlar, nullable nesne, liste/dynamic public ABI ve kapsamlı doğrulama hâlâ eksiktir.

- Go ortak Project `NewList`/`ListItems` ile bool/i32/i64 typed listeleri taşır; iki girişte append ve okuma Go smoke'ta 42/8 ve iki öğe verdi. bigint/f64/dynamic ve iç içe liste public ABI'leri, bağımsız array handle ve kapsamlı doğrulama hâlâ yoktur.

- Go shared Project `NewDynamic`/`DynamicHandle` ile scalar etiketli heterojen list/dict değerlerini doğrular ve taşır; Unicode/bool liste ve sözlük örnekleri iki public girişte Go smoke ile true/true verdi. Dynamic referanslar, genel Python object semantiği ve kapsamlı doğrulama hâlâ eksiktir; bigint/f64 kullanılabilirliği ilgili Go runtime özelliklerine bağlıdır.

- Ruby çoklu giriş ProjectState/heap için scalar alanlı sahipli nesne handle, `ProjectFactory.new_object`/`object_fields` eklendi; iki public giriş ve host okuması Ruby smoke'ta 42/42/42 verdi. Her girişin ayrı kod üretimi `Dynamic` sabitinin yeniden tanımlanması uyarısını veriyor; nested alan/list/dict ABI, hostile-host güvenliği ve kapsamlı doğrulama hâlâ eksik.

- Ruby ortak ProjectFactory `new_list`/`list_items` ile sayısal typed liste handle'ı sağlar; iki giriş arasında append/okuma smoke 42/8 ve [42,8] verdi. Heterojen list/dict, kaynak sınırında rollback, hostile-host ve kapsamlı doğrulama hâlâ eksiktir; çoklu girişte Dynamic sabit uyarısı sürer.

- Ruby multi-entry üretimi ortak global runtime tanımlarını tek kez üretir; önceki Dynamic sabiti yeniden tanımlama uyarısı temel örnekte giderildi. `ProjectFactory.dynamic` ile scalar etiketli heterojen liste iki girişte Unicode/bool smoke true/true verdi. Dynamic referanslar, public dictionary ABI ve kapsamlı doğrulama eksik.

- Ruby ProjectFactory `new_dictionary`/`dictionary_items`, sahipli scalar veya dynamic etiketli sözlük girdilerini sunar; Unicode/bool dynamic değerleri iki public girişte Ruby smoke'ta true/true verdi. Sözlük return ABI'si açık reddedilir; nested referanslar, kaynak sınırında rollback, hostile-host ve kapsamlı doğrulama eksiktir.

- Dart çoklu giriş ProjectState/heap için scalar alanlı ObjectHandle, `newObject`/`objectFields` eklendi; iki giriş ve host okuması Dart smoke'ta 42/42/42 verdi. Nullable/karmaşık alan, liste/dict public ABI, hostile-host ve kapsamlı doğrulama hâlâ eksik.

- Dart ortak ProjectState `newList`/`listItems` scalar typed liste handle sunar; iki girişin append/okuma örneği Dart smoke'ta 42/8/[42,8] verdi. Dynamic/iç içe liste, sözlük ABI, hostile-host ve kapsamlı doğrulama eksiktir.

- Dart shared ProjectState `dynamicValue` ile scalar etiketli heterojen listeler iki public girişte Unicode/bool smoke true/true verdi. Dynamic referanslar, dictionary public ABI ve kapsamlı doğrulama eksiktir.

- Dart shared ProjectState için scalar/dynamic DictionaryHandle, `newDictionary`/`dictionaryItems` ve public input/return dönüşümü eklendi. Unicode/bool dynamic sözlük iki public girişte Dart smoke true/true verdi. Nullable/nested dictionary değerleri, dynamic referans, hostile-host ve kapsamlı doğrulama açık.

- Swift ortak ProjectState/heap scalar alanlı `ObjectHandle`, `newObject`, `objectFields` ve sahipliği doğrulayan `objectHandle` eklendi; iki public giriş değiştirilen alanı Swift smoke'ta 42/42 okudu. Boş başlangıç state'inde Swift boş sözlük literal hatası giderildi. Nullable/karmaşık alan, public list/dict, dynamic referanslar ve kapsamlı doğrulama açık.

- Swift shared ProjectState `newList`/`listItems` ve `dynamicValue`, bool/i32/i64/f64 ve scalar etiketli dynamic listeleri kabul eder; Unicode/bool heterojen liste iki public girişte Swift smoke true/true verdi (CFG derleyici uyarıları mevcut). bigint/nested liste, dynamic referans, dictionary public ABI ve kapsamlı doğrulama eksik.

- Swift ortak ProjectState scalar/dynamic `DictionaryHandle`, `newDictionary`, `dictionaryItems` ve heap sahipliği doğrulayan `dictionaryHandle` sağlar; Unicode/bool dynamic sözlük iki public girişte Swift smoke true/true verdi. bigint/nested dictionary, dynamic referans, hostile-host ve kapsamlı doğrulama açık.

- C/C++ shared Project, scalar bool/i32/i64/f64 alanlı `newObject`/`objectFields` sağlar; alan dizisi sınıf şema sırasındadır. Nesne girdisi heap listesindeki kimlikle ve nominal alt türle doğrulanır; iki giriş ve host okuması C11/C++17 smoke'ta 42/42/42 verdi. Referans geçerliliği Project ömrüyle sınırlıdır; Unicode/nested alanlar, list/dict ABI, hostile-host ve kapsamlı doğrulama açık.

- C/C++ shared Project `newList`/`listItems`, bool/i32/i64/f64 typed listeleri şema düzeninde taşır; iki giriş arasında append/okuma C11/C++17 smoke'ta 42/8 ve iki öğe verdi. Dynamic/nested listeler, dictionary ABI, hostile-host ve kapsamlı doğrulama hâlâ eksik; handle ömrü Project ile sınırlıdır.

- C/C++ shared Project `newDynamic` ve proje sahipliği denetimiyle scalar etiketli heterojen listeler desteklenir; Unicode/bool iki public girişte C11/C++17 smoke true/true verdi. Unicode kopyası project arena ömrüne bağlıdır. Dynamic referanslar, bigint, dictionary public ABI, hostile-host ve kapsamlı doğrulama eksiktir.

- C/C++ shared Project scalar/dynamic typed `newDictionary`/`dictionaryItems` ve heap/tag doğrulanan dictionary girdisi sunar. Unicode/bool dynamic sözlük iki public girişte C11/C++17 smoke true/true verdi. Dictionary item anahtar/değer referansları project arena ömrüne bağlıdır; bigint/nested değerler, hostile-host ve kapsamlı doğrulama açık.

- AMD64 SysV çoklu proje, C ortak heap nesne/list/dict ABI'sini assembly olarak üretir; gerekli freestanding `strcpy` bildirimi eklendi ve iki girişli list örneği assembly üretimi geçti. Assembly bağlanıp çalıştırılmadı; C çalışma sonuçları AMD64 eşdeğerliğinin kanıtı değildir.

- Kotlin multi-entry Project için scalar alanlı ObjectHandle, `newObject`/`objectFields` ve heap/nominal girdi kontrolü kaynak üretimine eklendi; iki girişli örnekten kaynak üretildi. Bu ortamda Kotlin derleyicisi bulunmadığından derleme/çalıştırma yapılmadı; nullable/karmaşık alan, list/dict ABI ve kapsamlı doğrulama açık.

- Kotlin shared Project `newList`/`listItems` scalar typed liste ABI'si kaynak üretimine eklendi; iki girişli append/okuma programı için kaynak üretildi. Yerel Kotlin derleyicisi bulunmadığından derleme/çalıştırma yapılmadı; dynamic/nested liste ve dict ABI, kapsamlı doğrulama eksik.

- Kotlin shared Project için scalar/dynamic `DynamicHandle`, `DictionaryHandle`, `dynamicValue`, `newDictionary`/`dictionaryItems` ve heterojen liste kaynak üretimi eklendi; iki girişli dynamic dictionary örneği için kaynak üretildi. Kotlin derleyicisi bulunmadığından derleme/çalıştırma yapılmadı; dynamic referans, nested koleksiyon ve kapsamlı doğrulama açık.

- C# multi-entry shared Project scalar ObjectHandle/NewObject/ObjectFields ve typed NewList/ListItems kaynak üretimi eklendi; iki girişli liste örneğinden kaynak üretildi. C# derleyicisi bu ortamda bulunmadığından derleme/çalıştırma yapılmadı; dynamic/nested/dictionary ABI ve kapsamlı doğrulama açık.

- C# shared Project için DynamicHandle/DictionaryHandle, DynamicValue, NewDictionary/DictionaryItems ve heterojen liste kaynak üretimi eklendi; iki girişli dynamic sözlükten kaynak üretildi. Derleyici bulunmadığından derleme/çalıştırma yapılmadı; dynamic referans, nested koleksiyon ve kapsamlı doğrulama açık.

- Rust multi-entry shared Project için scalar ObjectHandle, `new_object`/`object_fields`/`object_handle` ve heap/nominal girdi kontrolü kaynak üretimine eklendi; iki girişli örnekten kaynak üretildi. Rust derleyicisi bulunmadığından derleme/çalıştırma yapılmadı; bigint/nested nesne alanları, list/dict ABI, exception etkileşimi ve kapsamlı doğrulama açık.

- Rust shared Project scalar/dynamic `dynamic_value`, `new_list` ve `list_items` kaynak üretimi eklendi; heterojen iki girişli liste örneğinden kaynak üretildi. Derleyici yok; borrow kontrolü, derleme, exception etkileşimi ve çalışma doğrulanmadı; bigint/nested liste ve dictionary ABI açık.

- Rust shared Project için scalar/dynamic DictionaryHandle, `new_dictionary`, `dictionary_items`, `dictionary_handle` ve heap/kind girdi doğrulama kaynak üretimi eklendi; iki girişli dynamic sözlük kaynağı üretildi. Rust derleyicisi yok; borrow kontrolü, exception etkileşimi, derleme/çalıştırma doğrulanmadı. bigint/nested dictionary ve kapsamlı test açık.

- PHP/GMP multi-entry Project için scalar ObjectHandle, scalar/dynamic list ve dictionary handle kaynak üretimi eklendi; ayrıca f64 public input denetimi düzeltildi. İki girişli dynamic dictionary kaynağı üretildi; PHP/GMP çalışma ortamı bulunmadığından sözdizimi/çalıştırma doğrulanmadı. Nested/dynamic referans, hostile-host ve kapsamlı test açık.

- Lua multi-entry shared heap için scalar nesne ve scalar/dynamic liste/sözlük handle kaynak üretimi eklendi; iki girişli dynamic dictionary kaynağı üretildi. Lua çalışma ortamı yok; sözdizimi ve çalışma doğrulanmadı. bigint/nested değerler, hostile-host ve kapsamlı doğrulama açık.

- R/GMP multi-entry shared heap için scalar nesne ve scalar/dynamic liste/sözlük handle kaynak üretimi eklendi; iki girişli dynamic dictionary kaynağı üretildi. Bu ortamda R/GMP çalışma ortamı yok; sözdizimi, çalışma, hostile-host ve kapsamlı doğrulama yapılmadı. Nested/dynamic referanslar açık.

- Python SharedProject typed list oluşturma ve Python shared emitter dictionary sınırı, proje heap'ine ait iç içe ref/array/dict değerlerini kabul eder. `dict[str,list[int]]` içindeki listeye bir girişte append ve başka girişte okuma P ile 42/8, üretilen Python ile 8 smoke verdi. Host tarafında iç referanslar aynı projeye ait olmalı; diğer hedeflerde nested ABI ve kapsamlı doğrulama açık.

- P `dynamicRefIs`/`dynamicRefUnbox`, dynamic kutudaki referansın statik etiketinden ziyade heap'teki somut sınıfına göre alt tür kontrolü ve daraltma sağlar. Python `isinstance(y, Base)` ile daraltılmış nesnede sanal override, Base etiketli Child nesnesi için P ve Python üretiminde 7 verdi. Diğer hedefler bu işlemleri açıkça reddeder; diğer kaynak dinamik nesne semantiği ve kapsamlı doğrulama açık.

- JavaScript `dynamicRefIs`/`dynamicRefUnbox` somut sınıfa göre daraltmayı ve ortak heap'e ait nesneyi `dynamicObject` ile heterojen list/dict içine koymayı üretir. Base etiketli Child nesnesinde sanal override Node smoke'ta 7 verdi. TypeScript aynı kaynak üretimini kullanır ancak derlenmedi; nested yapıların bütünü ve hostile-host/kapsamlı doğrulama açık.

- Java `dynamicRefIs`/`dynamicRefUnbox` ve `dynamicObject`, ortak heap'in somut sınıfına göre dynamic referans daraltmasını ve liste/sözlük içine taşımayı sağlar; yabancı heap nesneleri sınırda reddedilir. Base etiketli Child override JDK 17 smoke'ta 7 verdi. Diğer nested nesne alanları ve kapsamlı doğrulama açık.

- Go `dynamicRefIs`/`dynamicRefUnbox` ve `NewDynamicObject`, sahipli nesne referanslarını scalar/dynamic list/dict içinde taşır; nominal/somut sınıf ve yabancı heap sınırları denetlenir. Base etiketli Child override Go smoke'ta 7 verdi. Diğer nested alanlar ve kapsamlı doğrulama açık.

- Dart `dynamicRefIs`/`dynamicRefUnbox` ve `dynamicObject`, project-owned nesnelerin dynamic list/dict içinde somut alt türle daraltılmasını sağlar; Base etiketli Child override Dart smoke'ta 7 verdi. Genel nested alan ve hostile-host/kapsamlı doğrulama açık.

- Swift `dynamicRefIs`/`dynamicRefUnbox` ve `dynamicObject`, proje heap'ine ait nesnenin dynamic list/dict içinde gerçek alt türüne göre daraltılmasını sağlar; Base etiketli Child override Swift smoke'ta 7 verdi (CFG derleyici uyarısı mevcut). Genel nested alan/hostile-host ve kapsamlı doğrulama açık.

- Ruby `dynamicRefIs`/`dynamicRefUnbox` ve `ProjectFactory.dynamic_object` proje heap nesnelerini dynamic list/dict içinde somut alt türe göre daraltır; Base etiketli Child override Ruby smoke'ta 7 verdi. Hostile-host, genel nested alan ve kapsamlı doğrulama açık.

- C/C++ `dynamicRefIs`/`dynamicRefUnbox` ve `newDynamicObject`, proje heap kimliği/nominal alt türle dinamik nesne referanslarını list/dict içinde taşır; Base etiketli Child override C11/C++17 smoke'ta 7 verdi. AMD64 SysV aynı örnekten assembly üretti, çalıştırılmadı. Nested alan, hostile-host ve kapsamlı doğrulama açık.

- Kotlin `dynamicRefIs`/`dynamicRefUnbox` ve `dynamicObject` için heap/nominal kontrolüyle liste/sözlük kaynak üretimi eklendi; örnek kaynak üretildi. Kotlin derleyicisi yok, derleme/çalıştırma yapılmadı; kaynak üretimi doğruluk kanıtı değildir.

- C# `dynamicRefIs`/`dynamicRefUnbox` ve `DynamicObject` için heap/nominal kontrolüyle list/dict kaynak üretimi eklendi; örnek kaynak üretildi. C# derleyicisi yok, derleme/çalıştırma yapılmadı; kaynak üretimi doğruluk kanıtı değildir.

- Rust `dynamicRefIs`/`dynamicRefUnbox` ve `dynamic_object` için heap/nominal kontrollü dynamic list/dict kaynak üretimi eklendi; örnek kaynak üretildi. Rust derleyicisi yok; borrow/exception etkileşimi, derleme ve çalışma doğrulanmadı.

- PHP/GMP `dynamicRefIs`/`dynamicRefUnbox` ve `dynamicObject` heap/nominal doğrulamalı liste/sözlük kaynak üretimi eklendi; örnek kaynak üretildi. PHP/GMP yok; sözdizimi ve çalışma doğrulanmadı.

- Lua `dynamicRefIs`/`dynamicRefUnbox` ve `dynamicObject` için heap/nominal kontrollü liste/sözlük kaynak üretimi eklendi; örnek kaynak üretildi. Lua çalışma ortamı yok; sözdizimi/çalışma doğrulanmadı.

- R/GMP `dynamicRefIs`/`dynamicRefUnbox` ve `dynamicObject` için heap/nominal kontrollü liste/sözlük kaynak üretimi eklendi; örnek kaynak üretildi. R/GMP yok; sözdizimi/çalışma doğrulanmadı.

- JavaScript shared dictionary ABI, `referenceKind` ile proje sahipli nominal nesne/liste değerlerini ve alt türlerini destekler; `dict[str,list[int]]` içindeki listeye bir girişte eklenen öğe diğer girişte Node smoke'ta 42/8 görüldü. TypeScript aynı kaynak üretimini kullanır, derlenmedi. Nullable/nested dictionary ve genel nested array ABI'si ile hostile-host/kapsamlı doğrulama açık.

- Java shared dictionary ABI `referenceKind` ile sahipli nominal nesne/list değerlerini destekler; dict[str,list[int]] içindeki listenin iki giriş arasında değiştirilmesi JDK 17 smoke'ta 42/8 verdi. Nullable/nested dict/array ve kapsamlı doğrulama açık.

- Go shared dictionary ABI `ReferenceKind` ile sahipli nominal nesne/list değerlerini destekler; dict[str,list[int]] içindeki listenin iki giriş arasında değiştirilmesi Go smoke'ta 42/8 verdi. Nullable/nested dict/array ve kapsamlı doğrulama açık.

- Ruby shared dictionary input ABI `reference_kind` ile sahipli nominal nesne/list değerlerini destekler; dict[str,list[int]] içindeki listenin iki giriş arasında değiştirilmesi Ruby smoke'ta 42/8 verdi. Dictionary return hâlâ reddedilir; nested dict/array, hostile-host ve kapsamlı doğrulama açık.

- Dart shared dictionary ABI `referenceKind` ile sahipli nominal nesne/list değerlerini destekler; dict[str,list[int]] içindeki listenin iki giriş arasında değiştirilmesi Dart smoke'ta 42/8 verdi. Nullable/nested dict/array ve kapsamlı doğrulama açık.

- Swift shared dictionary ABI `referenceKind`/`referenceValue` ile sahipli nominal nesne/list değerlerini destekler; dict[str,list[int]] içindeki listenin iki giriş arasında değiştirilmesi Swift smoke'ta 42/8 verdi (CFG uyarıları mevcut). Nullable/nested dict/array ve kapsamlı doğrulama açık.

- C/C++ shared dictionary ABI `newDictionaryRef` ile sahipli nominal nesne/list değerlerini ve heap/nominal girdi kontrolünü destekler; dict[str,list[int]] içindeki listenin iki giriş arasında değiştirilmesi C11/C++17 smoke'ta 42/8 verdi. AMD64 SysV assembly üretildi, çalıştırılmadı. Nullable/nested dict/array, hostile-host ve kapsamlı doğrulama açık.

- Python graph başlangıcında bağımlılıklar kaynak import sırasına göre önce değerlendirilir; desteklenen tipli scalar global initializer'ları önceden import edilen modül alanını okuyabilir ve sınırlı modül düzeyi atama başka modülün global durumunu güncelleyebilir. dep.count 2→7 ve snapshot 7 P/Python smoke geçti. Başlatma sonrası import veya erişilmeyen kaynakla yan etkili graph açık reddedilir; arbitrary fonksiyon çağrıları, I/O/effect adapter, döngüsel import, dinamik class/module initialization ve genel Python init semantiği hâlâ yoktur; atamalar derleme zamanında hesaplanmış state olarak saklanır.

- Javac bağlı Java graph statik alan initializer'larında saf, aynı sınıfta daha önce başlatılmış alanlara dayanan sınırlı int/long/boolean aritmetik, karşılaştırma ve kısa devre ifadeleri katlanır. int MAX+1→MIN ve buna bağlı boolean alan JDK 17 kaynak alımı/P smoke'ta doğru değerleri verdi. Sınıflar arası initializer çağrısı/yan etki, init hataları, class loading ve genel Java initializer semantiği hâlâ açık ret; değerler import sırasında hesaplanır.

- Kotlin shared dictionary için nominal ref/list değerleri ve `referenceKind` kaynak üretimi eklendi; dict[str,list[int]] iki giriş kaynağı üretildi. Kotlin derleyicisi yok; derleme/çalıştırma ve genel nested ABI doğrulanmadı.

- C# shared dictionary nominal ref/list değerleri ve `ReferenceKind` kaynak üretimi eklendi; dict[str,list[int]] iki giriş kaynağı üretildi. C# derleyicisi yok; derleme/çalıştırma ve genel nested ABI doğrulanmadı.

- Rust shared dictionary nominal ref/list değerleri ve `reference_kind`/`reference_value` kaynak üretimi eklendi; dict[str,list[int]] iki giriş kaynağı üretildi. Rust derleyicisi yok; borrow, exception etkileşimi, derleme/çalıştırma ve genel nested ABI doğrulanmadı.

- PHP/GMP shared dictionary nominal ref/list değerleri ve `referenceKind` kaynak üretimi eklendi; dict[str,list[int]] iki giriş kaynağı üretildi. PHP/GMP yok; sözdizimi/çalıştırma ve genel nested ABI doğrulanmadı.

- Lua shared dictionary nominal ref/list değerleri ve `referenceKind` kaynak üretimi eklendi; dict[str,list[int]] iki giriş kaynağı üretildi. Lua çalışma ortamı yok; sözdizimi/çalıştırma ve genel nested ABI doğrulanmadı.

- R/GMP shared dictionary nominal ref/list değerleri ve `referenceKind` kaynak üretimi eklendi; dict[str,list[int]] iki giriş kaynağı üretildi. R/GMP yok; sözdizimi/çalıştırma ve genel nested ABI doğrulanmadı.

- Java shared Project scalar/dynamic `ArrayHandle`, `newArray`/`arrayItems` ve heap/element-tipi doğrulanmış public array input/return üretir; i32 array okuması JDK 17 smoke'ta 42 verdi. Nullable/ref/nested array ve kapsamlı doğrulama açık.

- Go shared Project scalar/dynamic `ArrayHandle`, `NewArray`/`ArrayItems` ve heap/element-tipi doğrulanmış public array input/return üretir; i32 array okuması Go smoke'ta 42 verdi. bigint/f64 sunumu üretilen runtime yeteneğine bağlıdır; nullable/ref/nested array ve kapsamlı doğrulama açık.

- Dart shared Project scalar/dynamic `ArrayHandle`, `newArray`/`arrayItems` ve heap/element-tipi doğrulanmış public array input/return üretir; i32 array okuması Dart smoke'ta 42 verdi. Nullable/ref/nested array ve kapsamlı doğrulama açık.

- Swift shared Project scalar/dynamic `ArrayHandle`, `newArray`/`arrayItems`/`arrayHandle` ve heap/element-tipi doğrulanmış public array input sağlar; i32 array okuması Swift smoke'ta 42 verdi. Dönen `.array` değeri `arrayHandle` ile alınır; nullable/bigint/ref/nested array ve kapsamlı doğrulama açık.

- Ruby shared Project scalar/dynamic sahipli array handle, `ProjectFactory.new_array`/`array_items` ve heap/element-tipi doğrulanmış public input/return üretir; i32 array okuması Ruby smoke'ta 42 verdi. Nullable/ref/nested array, kısmi kaynak sınırı rollback ve kapsamlı doğrulama açık.

- C/C++ shared Project scalar/dynamic `newArray`/`arrayItems` ve heap/element-tag doğrulanmış public array input sunar; i32 array okuması C11/C++17 smoke'ta 42 verdi. AMD64 assembly üretildi, çalıştırılmadı. Dönen array project ömürlüdür; nullable/bigint/ref/nested array, hostile-host ve kapsamlı doğrulama açık.

- Kotlin shared Project scalar/dynamic ArrayHandle, `newArray`/`arrayItems` ve heap/element kontrolü kaynak üretimi eklendi; i32 array örneği için kaynak üretildi. Kotlin derleyicisi yok; derleme/çalıştırma, nullable/ref/nested array ve kapsamlı doğrulama açık.

- C# shared Project scalar/dynamic ArrayHandle, `NewArray`/`ArrayItems` ve heap/element kontrolü kaynak üretimi eklendi; i32 array örneği için kaynak üretildi. C# derleyicisi yok; derleme/çalıştırma, nullable/ref/nested array ve kapsamlı doğrulama açık.

- Rust shared Project scalar/dynamic ArrayHandle, `new_array`/`array_items`/`array_handle` ve heap/element kontrolü kaynak üretimi eklendi; i32 array örneği için kaynak üretildi. Rust derleyicisi yok; borrow/exception, derleme/çalıştırma, nullable/bigint/ref/nested array ve kapsamlı doğrulama açık.

- PHP/GMP shared Project scalar/dynamic ArrayHandle, `newArray`/`arrayItems` ve heap/element kontrolü kaynak üretimi eklendi; i32 array örneği için kaynak üretildi. PHP/GMP yok; sözdizimi/çalıştırma, nullable/ref/nested array ve kapsamlı doğrulama açık.

- Lua shared Project scalar/dynamic sahipli array handle, `newArray`/`arrayItems` ve heap/element kontrolü kaynak üretimi eklendi; i32 array örneği için kaynak üretildi. Lua yok; sözdizimi/çalıştırma, bigint/ref/nested array ve kapsamlı doğrulama açık.

- R/GMP shared Project scalar/dynamic sahipli array handle, `newArray`/`arrayItems` ve heap/element kontrolü kaynak üretimi eklendi; i32 array örneği için kaynak üretildi. R/GMP yok; sözdizimi/çalıştırma, nullable/ref/nested array ve kapsamlı doğrulama açık.

- Javac bağlı Java kaynak alımı, statik iç sınıf kurucularında tipleri tam eşleşen parametreleri ve `this.field = parameter`/literal atamalarını destekler; argümanlar allocation öncesi sırayla değerlendirilir. `new Box(n)` alan okuması P smoke'ta 42, varsayılan kurucu smoke'ta 0 verdi. Aşırı yükleme, dönüşümler, constructor çağrıları/yan etkileri, genel instance method ve kapsamlı doğrulama açık.

- Java çok dosyalı javac graph, başka kaynak dosyadaki statik iç sınıfı ve sınırlı parametreli kurucusunu kullanmayı alır; nested class allocation/field erişimi üst sınıf kaynak bağımlılığını kaydeder. Main→Helper.Box örneği graph'ta Main→Helper ve P smoke'ta 42 verdi. Genel top-level instance class, constructor overload/çağrı/yan etki, inheritance/init ve kapsamlı doğrulama açık.

- Java javac kaynak alımı, kalıtımsız statik iç sınıf instance method gövdelerini ve yalnız sözdizimsel olarak null olmayan `new Box(...).method(...)`/instance `this.method(...)` çağrılarını çözümler; alıcı ve argümanlar sırayla değerlendirilir. İki dosyalı Main→Helper.Box constructor+get örneği P smoke'ta 42 verdi; method kaynak bağı nested owner üzerinden korunur. Genel yerel/değişken alıcı, overload conversion, inheritance/dynamic dispatch, null-check genellemesi ve kapsamlı doğrulama açık ret.

- Java nested instance method çağrıları yerel/array gibi değişken alıcıları da alır; alıcı ve tüm argümanlar değerlendirildikten sonra mevcut P `eq`/`if`/`throw` ile Java NullPointerException kontrolü eklenir. Yeni nesne yerel alıcısı 42, boş array elemanı alıcısı P ve üretilen Python'da NullPointerException smoke verdi. Tek kaynakta iç method ile public method imza çakışması ayrıştırıldı. Genel inheritance/override ve kapsamlı doğrulama açık.

- Java çok dosyalı javac graph, kalıtımsız top-level instance sınıfların sınırlı alan/parametreli constructor/instance method biçimini alır. Main→Box örneğinde new Box(n), yerel alıcı ve read() graph Main→Box ile P smoke'ta 42 verdi. Field initializer, inheritance, genel constructor/method gövdeleri, dinamik dispatch ve kapsamlı doğrulama açık ret.

- Java graph `projectHandles: true`, kaynak kaydı/Java seviyesi özetine bağlı sabit class kimliğiyle public ref/array girişlerini P shared Project'e açar. İki dosyalı Box nesnesini `make` girişinden `read` girişine taşıma P'de 42, null alıcı NullPointerException verdi; Java ortak Program üretiminde 42/throw JDK 17 smoke geçti. Java hedefinde nullable object handle kabul edilir; diğer hedeflerde nullable ref/array ABI hâlâ kısıtlı, genel Java sınıf/başlatma ve kapsamlı doğrulama açık.
- Java graph nullable nesne/dizi/dictionary girişleri JavaScript ortak proje durumunda kabul edilebilir; null olmayan handle aynı heap ve tip sözleşmesiyle doğrulanır. İki Java kaynağından üretilen make/read Node smoke 42 ve null alıcı için NullPointerException verdi. TypeScript derlemesi ve nullable array/dictionary çalıştırması yapılmadı; genel iç içe ABI ve diğer hedefler açık.
- Java nesne alanlarında tipleri tam eşleşen literal başlangıç değerleri, constructor atamalarından önce kaynak sırasıyla uygulanır; constructor ve instance metotlarda javac bağlamasıyla örtük `this` alan okuma/yazma desteklenir. İki dosyalı örnekte alan başlangıcı, constructor gölgelemesiz atama ve metot güncellemesi P üzerinde 42 verdi. Alan başlangıcı yalnız literal profildir; genel initializer, kalıtım, dönüşümler ve Java class initialization etkileri hâlâ açık.
- Javac ile aynı instance sınıfına bağlanan örtük `this` metot çağrıları da çıkarılır; argüman tür dönüşümleri ve kalıtımlı dispatch hâlâ açık ret. İki dosyalı örnekte instance metottan örtük çağrı P üzerinde 42 verdi.
- Java constructor alan atamalarında yalnız parametre ve sabitlerden oluşan desteklenen saf ifadeler kabul edilir; çağrı ve nesne durumuna erişim reddedilir. İki dosyalı constructor `n*2+2` P smoke 42 verdi; genel constructor gövdesi ve kapsamlı kontroller açık.
- Go proje üretiminde nullable nesne/dizi/dictionary girişleri nil olarak temsil edilir; dolu handle heap ve tür ile doğrulanır, nil sonuçlar da nil olarak dışa aktarılır. İki Java kaynağından üretilen Go make/read smoke 42 ve null için NullPointerException verdi; nullable dizi/dictionary çalıştırması ve genel ABI kontrolleri yapılmadı.
- Python graph modül başlangıcında tipleri eşleşen scalar karşılaştırmalar, bool kısa devre işlemleri ve koşullu ifadeler saf başlangıç hesabında desteklenir. Bağımlı modül state güncellemesiyle örnek P smoke 42 verdi; genel modül yürütme, rastgele truthiness ve dış etkiler hâlâ desteklenmez.
- Ruby proje girişlerinde nullable nesne/dizi/sözlük handle nil kabul eder; nil olmayanlar mevcut sahiplik/tip doğrulamasından geçer. İki Java kaynağından üretilen Ruby make/read 42 ve null için NullPointerException smoke verdi; nullable dizi/sözlük çalışma kontrolü yapılmadı.
- Dart proje girişlerinde nullable nesne/dizi/sözlük handle null kabul eder; diğer handle'lar aynı heap ve tür doğrulamasına tabidir. Java kaynaklı make/read Dart VM smoke 42 ve NullPointerException verdi; nullable dizi/sözlük çalışma kontrolü ve kapsamlı doğrulama yapılmadı.
- Swift proje girişlerinde nullable nesne/dizi/sözlük handle nil kabul eder; dolu handle sahiplik ve tür kontrolünden geçer. Java kaynaklı make/read Swift smoke 42 ve NullPointerException verdi; nullable dizi/sözlük çalışma kontrolü ve kapsamlı doğrulama yapılmadı.
- C/C++ proje girişlerinde nullable nesne/dizi/sözlük null pointer kabul eder, dolu pointer proje heap'inde türüyle aranır. İki Java kaynağından C ve C++ make/read derleme smoke 42 ve NullPointerException verdi; nullable dizi/sözlük çalışma kontrolü ve kapsamlı doğrulama yapılmadı.
- Java constructor atamalarındaki saf ifadeler aynı nesnenin alanlarını `this` veya örtük bağlama ile okuyabilir; alan güncellemeleri sırayla ortak heap'e uygulanır. Literal başlangıcı ve iki ardışık atama içeren iki dosyalı örnek P smoke 42; constructor çağrıları, kalıtım ve genel yan etkiler hâlâ açık ret.
- C# proje üreticisi nullable nesne/dizi/sözlük girişleri için null denetimi ve boş handle aktarımı üretir. İki Java kaynağı için iki public girişli C# kaynak üretildi; C# derleyicisi bulunmadığından derleme/çalıştırma ve nullable dizi/sözlük doğrulaması yapılmadı.
- Kotlin proje üreticisi nullable nesne/dizi/sözlük girişleri için null ve heap/tür denetimleri üretir. İki Java kaynağından iki girişli Kotlin kaynak üretildi; Kotlin derleyicisi bulunmadığından derleme/çalıştırma ve nullable dizi/sözlük doğrulaması yapılmadı.
- Rust proje üreticisi nullable nesne/dizi/sözlük girişlerini `Option<&...>` ile üretir; dolu handle heap ve tür denetiminden geçer. Java iki girişli proje kaynağı üretildi; Rust derleyicisi bulunmadığından derleme/çalıştırma ve nullable dizi/sözlük doğrulaması yapılmadı.
- PHP, Lua ve R proje üreticileri nullable nesne/dizi/sözlük girişleri için null atlama ve dolu handle doğrulaması üretir. İki Java kaynağından her hedefe iki girişli kaynak üretildi; PHP/Lua/R çalışma ortamları bu sistemde bulunmadığından derleme/çalıştırma ve nullable dizi/sözlük doğrulaması yapılmadı.
- Java proje üretiminde nullable dizi/sözlük girişleri ve null aktarımı eklendi; dolu handle sahiplik/tür doğrulamasından geçer. Java kaynaklı make(int[])/read iki giriş JDK 17 smoke dizi uzunluğu 42 ve null için NullPointerException verdi; nullable sözlük çalıştırması ve kapsamlı doğrulama yapılmadı.
- JavaScript ortak heap'in farklı üretilmiş modülde oluşturduğu VM hataları artık heap'in kendi hata kimliğiyle tanınır; girişlerin farklı `VMThrow` sınıfları arasındaki hata kaybı giderildi. Java kaynaklı nullable dizi make/read Node smoke 42 ve NullPointerException verdi; kapsamlı istisna/ABI testleri yapılmadı.
- AMD64 SysV proje üretimi C lowering üzerinden nullable Java nesne girişini içeren iki girişli assembly üretti. Assembly çalıştırılmadı; ABI ve genel özellik eşdeğerliği doğrulanmış değildir.
- Java instance alan başlangıçları artık aynı nesnenin alanlarını ve desteklenen saf işlemleri kaynak sırasıyla okuyabilir; varsayılan alan değerleri önce atanır ve javac bağlaması uygulanır. `x=20; y=x*2+2` iki dosyalı P smoke 42; metot çağrılı ve diğer etkili initializer'lar reddedilir.
- Python modül başlangıcında bool koşullu `if` ile yalnız mevcut scalar atamalar/`pass` içeren dallar seçilebilir; dış modül yazma tespiti dalları da kapsar, import sonrası etkilerin önceden yürütülmesini önlemek için kısıtlar sürer. Bağımlı modül değerini güncelleyen örnek P smoke 42; koşullu import, genel yan etki ve dinamik truthiness açık ret.
- Java sınıf statik başlangıç bloklarında önce tanımlanmış aynı sınıf scalar alanlarına saf atamalar kaynak sırasıyla hesaplanır; sonraki alan başlangıçları güncellenmiş değerleri görür. `x=20; static{x=x*2;} y=x+2` P smoke 42. Sınıflar arası etki, method çağrısı, exception ve gerçek lazy class initialization hâlâ açık ret/eksik.
- Java saf instance initializer blokları alan başlangıçlarıyla kaynak sırasına göre ve constructor gövdesinden önce yürütülür; yalnız aynı nesne alanlarına saf atamalar kabul edilir. İki kaynaklı `x=20; {x=x*2;} y=x+2` P smoke 42; genel blok, çağrı ve yan etkiler hâlâ reddedilir.
- Java kaynak graph'ında alan ve açık constructor içermeyen tek kalıtım profili P `parent` ve `virtualCall` ile temsil edilir; javac bağlı public override, nesnenin gerçek sınıfına göre seçilir, inheritance graph'a Child→Base kenarı eklenir. Üç kaynaklı Child üretimi ve Base üzerinden çağrı P ve üretilmiş Java/JDK 17 smoke 42 verdi. Kalıtımlı alanlar, açık constructor/super zinciri, void sanal çağrı, kaynak upcast dönüşümleri ve genel Java kalıtımı hâlâ açık ret; diğer hedefler için bu yeni örnek çalıştırılmadı.
- Java tek kalıtım profili kalıtılmış alanları düz bir yerleşimle taşır; no-arg superclass constructor ve instance initializer'ları alt sınıf başlatılmadan önce çalıştırılır. Gölgelendiği için aynı isimli alanlar ve parametreli constructor zinciri ret edilir. Base/Child üç kaynak örneğinde initializer + açık `super()` + override P ve üretilmiş Java/JDK 17 smoke 42; genel super, parametre ve diğer hedeflerde bu örneğin çalıştırılması hâlâ açık.
- Java kaynak aktarımı javac tarafından doğrulanan sınıf alt türünün üst sınıf dönüş türüne atanmasını kabul eder; `Base make(){return new Child();}` ve Base üzerinden override çağrısı P smoke 42. Yerel değişken ve argüman upcast'leri, diğer dönüşümler ve kapsamlı doğrulama hâlâ açık.
- Java instance metotlarda yalnız javac ile `java.lang.Override` olarak bağlanan `@Override` işareti kabul edilir; farklı anotasyonlar ret edilir. Base dönüşlü Child ve işaretli override P smoke 42; genel anotasyon/metadata desteği yok.
- Java instance `super.metot(...)`, javac ile çözümlenmiş üst sınıf gövdesine doğrudan bağlanır; override dispatch bu çağrıyı yeniden sanallaştırmaz. Kalıtılan alanı okuyan Base metodu + Child `super.get()+2` P smoke 42. Argüman dönüşümleri, genel `super` biçimleri ve diğer hedeflerde çalışma kontrolü açık.
- Java kaynaklarında sınıf upcast'i tipli yerel değişken başlangıcında ve metot argümanlarında javac alt tür kontrolüyle desteklenir; yerelde P tipini koruyan dönüşüm işlevi kullanılır. `Base b=new Child(); read(b)` ve doğrudan `read(new Child())` P smoke 42; yerel biçim üretilmiş Java/JDK 17'de 42 verdi. Atama, alan, constructor ve genel numeric dönüşümler hâlâ sınırlı.
- SharedProject girişleri effect manifesti, artifact özeti, açık izin ve adapter sözleşmesi doğrulanarak aynı heap/global state üzerinde dış effect çalıştırabilir; varsayılan effectsiz çağrı reddi sürer. P smoke yetkili adapter sonucunu global duruma 42 yazdı, bindingsiz çağrı reddedildi. Bu API Python kaynak modülü effect çıkarımı veya otomatik başlatma değildir; hedeflerle kapsamlı doğrulama yapılmadı.
- SharedProject `initialize`, kullanıcı tarafından sırayla seçilen sıfır girdili girişleri ortak durum üzerinde bir kez çalıştırır; tüm effect bağları başlamadan doğrulanır. Hata sonucu sonraki girişleri durdurur ve projede çalıştırmayı engeller; geçmiş state/dış etkiler geri alınmaz. İki aşama P smoke 40→42, tekrar başlatma reddi ve hata sonrası engel gözlendi. Kaynak graph'tan otomatik initializer çıkarımı, lazy init ve 17 hedefin otomatik başlangıç bağlaması henüz yok.
- Python graph manifestinde açık `runtimeInitialization: true` ile kök modülün sonunda bulunan, önceden tanımlanmış public sıfır argümanlı fonksiyon çağrıları kaynak sırasıyla koleksiyon initializer'larına bağlanır. SharedProject yüklenirken bu P girişleri ortak durumda yürütülür; encode/decode korunur, diğer proje üreticileri bu initializer sözleşmesini uygulayana kadar açık ret verir. Python kaynak `value=40; setup()` gerçek runtime smoke 42 ve Go üretici ret gözlendi. Yalnız tek kök public modül, tüm kaynaklar ulaşılabilir, çağrı sonrası başka statement yok; koşullu/bağımlı modül çağrıları, dış effect bağları, lazy/cyclic import ve genel modül çalıştırma hâlâ eksik.
- Go çok girişli üretici koleksiyon initializer sırasını `NewInitializedProject` içinde gerçek ortak heap'te yürütür; başarısız giriş panic ile durdurur, initializer'lı profilde ham constructor dışa açılmaz. Python `setup()` kaynak graph'ından üretilen Go smoke 42 verdi. Genel Python init/etki semantiği ve diğer hedeflerin initializer bağlantısı hâlâ eksik.
- Java çok girişli üretici kaynak initializer sırasını `newInitializedProject` içinde ortak heap ile çalıştırır; ham constructor initializer'lı profilde gizlenir ve hata PThrow olarak aktarılır. Python `setup()` graph'ından üretilen Java/JDK 17 smoke 42; genel Python init/etki semantiği ve diğer hedeflerin bağlanması açık.
- Ruby çok girişli üretici kaynak initializer sırasını `ProjectFactory.new_initialized_project` içinde yürütür; initializer'lı profilde ham state kurucu private yapılır, hata VMThrow olarak aktarılır. Python `setup()` graph'ından Ruby smoke 42; genel modül/etki semantiği ve diğer hedefler açık.
- Dart proje üreticisi kaynak initializer sırasını `newInitializedProject` içinde yürütür; initializer'lı profilde ham state kurucu private ve hatalar VMThrow ile aktarılır. Python `setup()` graph'ından Dart VM smoke 42; genel modül/etki semantiği ve diğer hedefler açık.
- Swift proje üreticisi initializer sırasını `newInitializedProject` içinde çalıştırır; ham kurucu fileprivate ve hata Swift Result üzerinden aktarılır. Python metin `old`→`new` initializer graph Swift smoke Unicode [110,101,119]; bigint ve genel init/etki kapsamı bu örnekte doğrulanmadı.
- C# ve Kotlin proje üreticileri Python kaynak initializer sırasını proje oluştururken yürütmek için kaynak üretir, ham constructor initializer'lı profilde gizlenir. Python setup graph'ından her iki hedefe kaynak üretildi; derleyicileri bulunmadığından derleme, hata semantiği ve çalışma doğrulanmadı.
- Rust proje üreticisi initializer sırasını `new_initialized_project` içinde yürütmek ve hata türünü Result ile taşımak üzere kaynak üretir; ham kurucu initializer'lı profilde gizlenir. Python metin setup graph'ından kaynak üretildi; Rust derleyicisi yok, derleme/hata semantiği/çalışma doğrulanmadı.
- PHP, Lua ve R proje üreticileri Python graph initializer sırasını oluşturma işlevine ekleyen kaynak üretir; başarısız girişler hedefin P hata biçimiyle durdurulur. Python metin setup örneği için üç kaynak üretildi; yerel PHP/Lua/R çalışma ortamları olmadığından sözdizimi, hata aktarımı ve çalışma doğrulanmadı. PHP ham kurucu yalnız `_newProject` iç isimle korunur, dil düzeyinde private değildir.
- C/C++ initializer'lı proje profili `newInitializedProject(Result *failure)` kullanır: seçili girişler sırayla aynı heap'te yürür, hata sonucu ve heap ömrü çağırana verilir, başarısız proje sonraki run'ları reddeder ve `project_release` ile temizlenir. Python metin setup C/C++ smoke `new`, C hata örneği `python.IndexError` ve sonraki çağrıda `INVALID_GLOBAL` verdi. AMD64 SysV aynı C lowering üzerinden assembly üretti; assembly çalıştırılmadı. Hata result/heap referansları project_release sonrasında geçersizdir.
- Python çok girişli proje üreticisi ortak SharedProject heap'i ve üretilmiş girişleri tek kaynak paketinde birleştirir; `new_initialized_project` kaynak initializer'larını sırasıyla üretilmiş kodla yürütür. Python setup graph üretilmiş Python smoke 42. Çıktı yerel `language_core` çalışma ortamına bağımlıdır; bağımsız runtime veya tam dil desteği değildir.
- JavaScript/TypeScript çok girişli üreticisi ortak heap ve sıralı kaynak initializer'ları için tek proje kaynağı oluşturur; farklı class layout'ları açık ret edilir. Python setup graph→Node smoke 42; TypeScript kaynağı üretildi, derlenmedi. Yeni 17 adımlı proje-hedef dispatcher ve revision kontrollü `MultiProject.emit_project` eklendi; initializer'lı koleksiyonlarda tek giriş üretimi eksik başlangıcı önlemek için reddedilir. Proje-hedef adları tam dil uyumluluğu değildir.
- Acorn tabanlı JavaScript importer bool türünde `&&`/`||` kısa devresini ve aynı türde `?:` dallarını P CFG ile indirger; yalnız seçilen dal yürütülür. P smoke true/false ve ternary 42; dinamik JS truthiness, operand tür birleşimleri ve genel Number semantiği hâlâ ret. TypeScript aynı importer yolunu kullanır ancak bu örnekle TS derlemesi yapılmadı.
- go/parser + go/types importerında `for` başlangıç/son işlem ve i32/i64 bağlı scalar `++`/`--` desteklenir; değerlendirme sırası ve sabit genişlikli taşma P döngüsüne aktarılır. Sayaçlı döngü P smoke 42; break/continue, pointer, slice, eşzamanlılık ve genel Go proje/dil desteği hâlâ açık.
- Tree-sitter C#, Kotlin, Rust, PHP ve Lua kaynak profillerinde yalnız bool operandlı kısa devre mantık işlemleri P CFG'ye indirgenir. Her dil için true/false P smoke geçti; PHP/Lua dinamik truthiness ve değer döndüren bool olmayan operandlar ret, type checker ve genel dil/proje kapsamı hâlâ eksik.
- Tree-sitter C# ve PHP kaynaklarında bool koşullu, iki dalı aynı primitive türde `?:` P CFG'ye indirgenir; iki hedef kaynak P smoke 42. PHP dinamik truthiness ve eksik orta dallı ternary ret; genel kaynak/type-checking kapsamı açık.
- Go importer bağlı i32/i64 local/global hedeflerde `+=`, `-=`, `*=` işlemlerini ve döngü son işlemlerini indirger; hedefin eski değeri sağ ifadeden önce okunur. Sayaçlı toplam P smoke 42; bölmeli compound, pointer/slice hedefler ve genel Go kapsamı reddedilir.
- Kotlin Tree-sitter scalar profili aynı genişlikte `Int`/`Long` toplama, çıkarma ve çarpmayı sabit genişlikli P işlemine indirger; Int MAX+1 P smoke MIN verdi. Sayısal dönüşüm, bölme, Kotlin tip çözümleme ve Kotlin derleme doğrulaması hâlâ eksik.
- Güncelleme: repoya sabitlenmiş TypeScript derleyicisiyle Python initializer graph'ından üretilen TypeScript ES2020/CommonJS derlendi ve Node smoke 42 verdi. Bu tek örnek önceki "derlenmedi" kaydının yalnız bu paket için geçerliliğini değiştirir; tipli API/genel TS semantiği doğrulanmadı.
- Python `runtimeInitialization` profili bağımlı modüllerin sonundaki sıfır argümanlı initializer çağrılarını import grafının bağımlılık sırasıyla çalıştırır; sonraki kaynakların statik başlangıçlarında modüller arası okuma/yazma bu profilde açık ret edilerek erken hesap farkı önlenir. İki modüllü dependency setup→root read P ve üretilmiş Go smoke 42, kaynak doğrulaması geçti. Koşullu import/init, döngüsel modül, dış effect ve genel Python module execution hâlâ eksik.
- Ripper Ruby kaynak profili bool `&&`/`||`/`and`/`or` kısa devresi ve aynı tür dallı `?:` ifadelerini P CFG'ye indirger; P smoke false ve 42. Ruby nil/truthiness, dinamik değerler ve genel Ruby kaynak semantiği hâlâ ret.
- TypeScript compiler/Acorn kaynak yolunda bool koşullu `?:` örneği P smoke 42 verdi; sayı profili yalnız açık i32 alt kümesidir ve genel TS/Number desteği değildir.
- Swift compiler-typed kaynak profili standart Bool `&&`/`||` autoclosure kısa devresini ve aynı tür ternary'yi P CFG ile indirger; tam standart overload kimliği kontrol edilir. Swift compiler AST→P smoke false ve 42; özel overload, throwing async ve genel Swift semantiği hâlâ ret.
- Dart analyzer bağlı `?:` ifadeleri bool koşul ve aynı tip dallarla ortak scalar CFG'ye indirgenir; Dart kaynak→P smoke 42. Dinamik/nullable tür birleşimi, web Number davranışı ve genel Dart kapsamı hâlâ ret.
- Clang bağlı C/C++ kaynaklarında bool koşul veya zaten desteklenen karşılaştırma ve aynı exact tür dallı `?:` P CFG'ye indirgenir; C bool→int koşul promosyonu yalnız koşul bağlamında eşdeğer biçimde kabul edilir. C ve C++ kaynak→P smoke 42; keyfi int truthiness, numeric conversions ve signed overflow hâlâ ret.
- Clang C koşul bağlamında ve C++ bool sonuçta bool operandlı `&&`/`||` kısa devresi P CFG'ye indirgenir; C if P smoke 42 ve C++ bool smoke false. Diğer skalar truthiness ve C int sonuç olarak logical değer dönüşümü ret.
- AMD64 SysV kaynak profili doğru genişlikte signed immediate add/sub/imul ve sonuç register'ını XOR ile sıfırlama idiomunu kabul eder; clang assembler doğrulaması sonrası P smoke 42/0. Flags, diğer register durumları, bellek, kontrol akışı ve genel assembly semantiği hâlâ ret.
- ES-module graph statik başlangıcında aynı modülde önce tanımlı bool/i32 değerleri, exact tipli karşılaştırma, bool kısa devre ve `?:` hesaplanır; import edilen binding ve etkili initializer hâlâ ret. Kaynak `a=20; ready=a<21; b=ready?42:0` shared P smoke 42; genel JS module execution/Number semantiği açık.
- ES-module graph `runtimeInitialization: true` profilinde modül sonu, önceden tanımlı dışa aktarılmış sıfır argümanlı initializer çağrıları statik import sırasıyla ortak P durumda yürütülür; tüm kaynaklar kökten erişilebilir olmalı, döngü ve initializer sonrası statement ret. Dependency setup→root read P ve Node proje smoke 42, kaynak doğrulaması geçti; dinamik import, genel yan etki ve keyfi module execution hâlâ eksik.
- TypeScript compiler graph `runtimeInitialization: true`, JS graph ile aynı modül sonu exported sıfır argümanlı initializer profilini ve dependency sırasını destekler. İki TS kaynağı dependency setup→root read P smoke 42; üretilmiş TS ES2020/CommonJS derlenip Node'da 42 verdi ve kaynak hash doğrulandı. Genel TS module/effect, döngüsel graph ve Number semantiği açık.
- JS/TS runtime initializer profili dışa aktarılmayan yerel sıfır argümanlı fonksiyonları da deterministik iç girişle bağlar; orijinal kaynak sembolü public olarak işaretlenmez. İki modüllü private setup→read JS ve TS kaynak→P smoke 42. İç initializer proje koleksiyonunda üretilmiş isimle yer alır; genel modül execution ve effect'ler hâlâ açık.
- Python runtime initializer profili `_setup()` gibi private kaynak fonksiyonlarını deterministik iç girişle bağlar; özgün sembol private kalır. Bağımlı modülde private setup→root read P smoke 42. İç giriş koleksiyon ad alanındadır; genel effect/cyclic init ve keyfi module execution açık.
- R Tree-sitter scalar profili yalnız NA içermeyen bool operandlı `&&`/`||` kısa devresini P CFG'ye indirger; R kaynak→P smoke false. R runtime bu ortamda yok, vektör/NA/dispatch ve genel R semantiği hâlâ ret.
- JS/TS kaynak graph'ları modül etkisi içermeyen profilde döngüsel statik importları; Python graph ise yalnız `import module` ve modül başlangıcında başka modül alanı okumayan/yazmayan profilde döngüleri kabul eder. Her dilde iki modüllü f→g→h P smoke 42. Python döngüde `from` import, modüller arası başlangıç erişimi ve runtime init; JS/TS döngüde runtime init hâlâ ret. Bunlar genel cyclic/lazy module semantiği değildir.
- Kritik düzeltme: source_project daha önce Ruby/Swift/Dart/C#/Kotlin/Rust/PHP/Lua/R/AMD64 çok dosyalı manifestlerini kabul edip yalnız entrySource dosyasını işliyordu; kaynakların sessiz atlanması kaldırıldı. Gerçek multi-source implementasyonu olmayan bu profiller artık `UNSUPPORTED_FEATURE` verir; Java/Go mevcut çok kaynak yolu sürer. İki Ruby dosyalı manifest ret smoke geçti; eski üretilmiş sonuçlar çok dosya desteği kanıtı değildir.
- C# çok kaynak için gerçek dar profil: tüm dosyalar Tree-sitter ile aynı isim/erişimli `static partial class` parçası olarak okunur, her method gövdesi birleştirilir ve entrySource bağlaması kontrol edilir; tek kaynak seçilip diğerleri atlanmaz. İki parçalı F→G P smoke 42. Namespace/using, alan, overload, compiler type binding ve genel C# build proje semantiği açık ret; C# derleyicisiyle karşılaştırma yapılmadı.
- Ruby çok kaynak dar profili her dosyayı ayrı Ripper AST ile doğrulayıp yalnız top-level method tanımlarını birleştirir; entrySource ve helper imzaları kontrol edilir, dosyalar sessiz atlanmaz. İki dosyalı f→g P smoke 42. require/load, top-level kod/etki, monkey-patching, özel encoding ve genel Ruby proje semantiği hâlâ ret.
- Swift çok kaynak dar profili her dosyayı swiftc parse AST ile doğrular, yalnız file-private olmayan top-level function tanımlarını birleştirip tümünü swiftc ile bağlı/type-check eder; entrySource doğrulanır. İki Swift dosyası f→g P smoke 42; boş parametre AST eksikliği de giderildi. imports/attributes/fileprivate, build settings ve genel Swift proje semantiği açık ret.
- Dart çok kaynak dar profili manifestte `librarySource` ve `entrySource` ister; analyzer overlay `part`/`part of` kütüphanesinin bütün birimlerini gerçekten çözümler, eksik/fazla dosya ve dış import reddedilir. `main.dart`→`helper.dart` iki birim f→g P smoke 42; yalnız düz dosya adları/top-level scalar functions, genel Dart packages/build/init hâlâ açık.
- Kotlin/PHP/Lua çok kaynak dar function-bundle profilleri her dosyayı Tree-sitter ile ayrı okur, yalnız aynı namespace'de yüklenmiş top-level function tanımlarını birleştirir ve entrySource'u doğrular. Her dilde iki dosyalı f→g P smoke 42. package/import/require, top-level effects, local-file scope, compiler type binding ve gerçek build/load semantiği bu profilin dışındadır; Kotlin/PHP/Lua çalışma ortamlarıyla karşılaştırma yapılmadı.
- R çok kaynak function-bundle profili her dosyayı R Tree-sitter ile ayrı doğrular, yalnız top-level function atamalarını ortak ortam profiliyle birleştirir ve entrySource/helper imzalarını kontrol eder. İki dosyalı f→g P smoke 42; source/load, yan etki, ortam/dispatch, NA/vektör ve genel R proje semantiği ret. R runtime bulunmadığından karşılaştırma yapılmadı.
- Rust çok kaynak dar profilinde manifest `rootSource`/`entrySource` ile yalnız literal `include!("...")` same-module graph çözülür, tüm kaynaklar Tree-sitter ile okunur, döngü/tekrar/kullanılmayan dosya reddedilir. İki dosyalı f→g P smoke 42; `mod`, Cargo, macro expansion, compiler type binding ve genel Rust proje semantiği yok, Rust derleyicisiyle doğrulanmadı.
- AMD64 SysV çok kaynak dar profili her dosya için açık `bundleSignatures` ABI sözleşmesi ister, her register-only fonksiyonu clang assembler ile doğrular ve tümünü P function olarak korur; entrySource seçili giriş, duplicate sembol/ID reddi vardır. İki bağımsız dosyada iki P function ve seçili sonuç 42 smoke. Fonksiyonlar arası assembly call/linkage, shared memory/control flow ve genel binary ABI hâlâ ret; diğer işlevler proje public entry olarak otomatik açılmaz.
- C/C++ çok çeviri birimli dar profil her dosyayı clang ile ayrı syntax-check eder, external function declaration/definition bağlarını sonra çözer ve tüm dosyaları P'ye aktarır; çözümsüz dış sembol, preprocessor/header, static/inline/constexpr ve overload ret. İki C ve iki C++ dosyada extern f→g P smoke 42. Genel linker/build flags, file-local symbols, memory ve signed arithmetic semantiği hâlâ eksik.
- Dart analyzer profili tipli yerel değişken, atama ve `while` döngüsünü bağlı element kimlikleriyle ortak scalar loop'a indirger; sayaç kaynak→P smoke 42. `late`, branch içinde yeniden atama, break/continue, general Dart nesne/exception ve web number semantiği hâlâ ret.
- Dart analyzer profili yerel init, bool koşul ve yerel `++`/`--` veya basit atamalı post içeren `for` döngüsünü ortak P loop'a indirger; sıralı gövde/son işlem P smoke 42. break/continue, for-in, branch assignment ve genel Dart akışı açık ret.
- Ortak scalar lowering, döngü dışındaki if/else yerel değişken güncellemelerini devam bölgesini seçili dala taşıyarak P'ye indirger; iki dalın etkileri bir kez yürür ve code expansion sınırlandırılır. Dart ve Go kaynaklarıyla true→42/false→7 P smoke geçti. Döngü içi branch assignment, break/continue ve genel CFG join hâlâ açık ret.
- Ortak scalar lowering döngü içinde if/else ile tek yerel değişken güncellemesini CFG birleşmesiyle taşır; Go ve Dart sayaçlı branch örnekleri P smoke 42. Birden çok değişken birleşmesi, branch return/break/continue ve genel loop CFG hâlâ ret.
- Java tek kalıtımda parametreli `super(...)` için parametre/sabitlerden oluşan saf argümanlar sırayla değerlendirilir; üst sınıf constructor ve initializer'ları alt sınıf alan başlangıçları/gövdesinden önce uygulanır. Base(int)/Child(int), `super(n+2)` ve override içeren üç kaynak P ve üretilmiş Java/JDK17 smoke 42. Overload, `this(...)`, yan etkili super argümanları, field shadowing ve genel Java class-init hâlâ ret/eksik.
- Go package graph `runtimeInitialization: true` profilinde bağlı sıfır argümanlı `init()` gövdeleri iç P girişleri olarak korunur; kökten erişilen bağımlılıklar hazır olunca package path sırası ve paket içinde manifest dosya sırası/declaration sırası uygulanır. Global başlangıçları hâlâ yalnız saf sabittir; dependency init→root read P ve üretilmiş Go smoke 42, kaynak hash doğrulaması geçti. Build tags/config, boş import, dış paket/effect, erken return ve genel Go init/build semantiği açık ret.
- Go scalar importer else içermeyen if ve else-if akışını, yerel state güncellemesi veya erken return ile P kontrol akışına taşır. İki kaynak örneğinde true→42/false→7 P smoke; if-init, break/continue ve genel Go akışı hâlâ ret.
- Dart analyzer bağlı else içermeyen if ifadeleri de P kontrol akışına taşınır; değişken güncellemesi true→42/false→7 P smoke. Daha genel join, break/continue ve istisna kapsamı açık.
- Kotlin Tree-sitter scalar profili explicit tür/initializer'lı top-level fonksiyon local `var`/`val`, basit atama ve bool koşullu `while` döngüsünü P'ye indirger; Int sayaç P smoke 42. Döngü içi local declaration, scope shadowing, if-join, break/continue, compiler type binding ve genel Kotlin semantiği hâlâ ret.
- Rust Tree-sitter scalar profili explicit primitive `wrapping_add/sub/mul` çağrılarını sabit genişlikli P işlemlerine indirger; i32 MAX+1 P smoke MIN. Rust compiler binding/derleme, checked/trapping arithmetic, trait/dinamik dispatch ve genel Rust semantiği hâlâ açık ret.
- C# Tree-sitter scalar profili explicit `unchecked(...)` içinde aynı genişlikli primitive +/−/* işlemlerini P wrap semantiğine indirger; i32 MAX+1 P smoke MIN. checked/trapping, numeric promotion, user-defined overload ve C# compiler doğrulaması hâlâ ret/eksik.
- C# Tree-sitter scalar profili explicit typed local, basit atama ve bool while döngüsünü indirger; arithmetic yalnız `unchecked(...)` açıkken kabul edilir. Sayaç P smoke 42; loop-local declaration, shadow, branch join/break/continue ve C# compiler binding/derleme hâlâ ret/eksik.

- Scalar Go/Dart lowering now flattens nested lexical block records before continuation-sensitive branch lowering. Extractors assign distinct binding identities, allowing an outer continuation to observe a local assignment made inside a nested conditional block. A bounded Go smoke returned 42/7 for true/false; broader control-flow and Dart runtime verification remain deferred. This does not add general loop joins, exceptions, or full source-language support.

- Java bounded local-state while bodies now accept int/long `++`, `--`, and same-type `+=`, `-=`, `*=` in statement order, using javac-resolved local bindings and existing fixed-width P arithmetic. JDK 17 extraction plus P smoke for increment and compound addition returned 42. Numeric promotions, arbitrary loop statements, break/continue, effects, and full Java loops remain outside this profile; comprehensive validation is deferred.

- Go source graphs accept blank imports of supplied packages. They remain graph dependencies and use the existing opt-in ordered runtime initializer path; a two-package smoke confirmed the blank-imported package initializer set its shared global to 42 before the root entry ran. External packages, dot imports, general effects and full Go module/build semantics remain unsupported.

- Java's bounded while body additionally permits already-supported field/array/global stores and void calls, preserving their order relative to local updates. JDK 17 extraction and P smoke for three object-field stores returned 2. This inherits the individual statement restrictions; arbitrary control, break/continue, broad exception behavior, and target execution were not verified.

- The Java P/0.2 bounded while form can now retain multiple supported statements after the loop, including subsequent local declarations; an object-update/late-local P smoke returned 42. The legacy 0.1 record shape is retained. Multiple loops in a block, general statements before the loop, and broader validation remain open.

- Go multi-file and graph extraction now reject non-`.go`, hidden, and underscore-containing source basenames until build selection is modeled. This deliberately rejects some ordinary filenames too, avoiding silent inclusion of `_test.go` and platform/architecture-specific files. A basic check accepted `main.go` and rejected `main_linux.go` and `main_test.go`; explicit build contexts and filename filtering remain unsupported.

- Python's opt-in module runtime initialization now retains simple assignments to previously declared module globals after initializer calls as ordered synthetic runtime steps. With bigint semantics, `setup(); x = x + 2` produced 42 in a bounded shared-project smoke. Synthetic names reject collisions and source references. Arbitrary statements, declarations after calls, cross-module writes, cycles and full Python initialization remain unsupported; broader target verification is deferred.

- The same Python runtime initialization profile now permits nested conditional branches containing assignments to declared module globals, evaluated at runtime after preceding initializer steps. A bigint setup/conditional smoke produced 42. Other branch statements, cross-module effects and general initialization are still rejected or unsupported.

- A narrow Python bigint module initializer with a runtime conditional was also emitted as a JavaScript shared project and returned 42 under Node. This is one cross-target smoke, not a broad compatibility result.

- Python runtime initialization can invoke a zero-argument source function bound through a supplied `import module` or `from module import name`, subject to the existing graph and initializer restrictions. A two-module `dep.setup()` smoke updated shared `dep.x` to 42 before the root entry. External imports, calls with arguments, general effects and full module initialization remain unsupported.

- Python runtime initializer steps can include a `while` without `else`, containing the already bounded global assignments/conditional forms. An initializer changing bigint global 39 to 42 in a loop passed a P smoke. `break`, `continue`, loop `else`, arbitrary side effects and general Python execution remain unsupported; normal runtime resource limits apply.

- Runtime initializer assignments and conditions may read supported globals through a supplied imported module after prior initializer calls; those reads occur against shared runtime state rather than a precomputed value. A two-module setup/read/update smoke returned 42. Precomputed cross-module reads under runtime initialization and cross-module writes remain rejected.

- A supported Python module-level `while` can now be the first runtime initializer step without a preceding function call; it switches subsequent supported updates to runtime order. A 39-to-42 bigint smoke passed. Existing restrictions on loop statements, later declarations and broader initialization remain.

- A Python module conditional that reads an imported global can start runtime initialization directly, after dependency initialization, when its branches use the supported global-assignment subset. A two-module dependency setup plus conditional smoke returned 42. Cross-module writes and general module execution remain unsupported.

- A supported Python module assignment reading an imported global can similarly begin runtime initialization after its dependencies, preserving the dependency's runtime updates. Two-module setup and `x = dep.x + 2` produced 42 in P. Annotated declarations depending on runtime values, cross-module writes and general execution remain unsupported.

- Python typed global declarations whose initializer reads a supplied module can now become runtime steps after dependency initialization, with a typed internal placeholder until the step runs. The profile still forbids access to partially initialized cyclic modules and later declarations after runtime execution starts. Two-module bigint `x: int = dep.x + 2` smoke returned 42; broad initialization and target verification remain open.

- Python runtime initialization now also accepts supported positional arguments in calls to resolved supplied functions, using a bounded synthetic wrapper so arguments and calls execute in order. A two-module `dep.setup(40 + 2)` smoke returned 42. Keyword arguments, broad callable semantics, arbitrary effects and full project initialization remain unsupported.

- Kotlin's bounded scalar local/while profile accepts same-type primitive `+=`, `-=`, and `*=` on mutable locals with fixed-width operations. A Tree-sitter-to-P loop smoke returned 42; no Kotlin compiler execution, overloaded operators, general scope/control flow, or broad validation was performed.

- Kotlin primitive mutable locals additionally support statement-position prefix/postfix increment and decrement, including bounded while bodies; Tree-sitter-to-P smoke returned 42. Expression-position increments and Kotlin compiler verification remain open.

- Python conditional lowering distinguishes global stores from local SSA updates, allowing supported global assignments in loop branches without incorrectly requiring a local merge. A module-initializer loop with conditional global updates returned 42 in P. Multi-local loop joins and broader control-flow validation remain open.

- JavaScript/TypeScript shared scalar lowering now distinguishes global stores from local SSA mutations in conditional loop bodies, allowing branches that update global state without inventing a local merge. A JavaScript source-graph loop smoke returned 42 in P. Updates other than supported assignment, multi-local joins and TypeScript execution validation remain open.

- JavaScript/TypeScript scalar source lowering supports `for` loops with an existing binding, an explicit boolean condition, and optional assignment initializer/update. It preserves initializer/body/update order and rejects loop-local declarations, update expressions, break/continue and unsupported forms. A JavaScript i32 loop P smoke returned 42; TypeScript and target runtime validation are deferred.

- JavaScript/TypeScript graph initialization resolves zero-argument calls through named imports to the supplied function and executes them in the caller's module initialization order. A two-module JavaScript `setup()`/`read()` P smoke returned 42. Other call forms, general module effects, cycles and TypeScript execution validation remain open.

- JavaScript/TypeScript module initializer calls may pass supported positional arguments to resolved local or named-import functions; private wrappers retain call evaluation order and source-name collision checks. Two-module JavaScript `setup((40 + 2)|0)` P smoke returned 42. General callable syntax, unmodeled effects, and TypeScript execution remain unsupported or unverified.

- JavaScript/TypeScript module initialization preserves supported assignments to previously declared mutable module globals after a runtime initializer call as ordered private steps. A JavaScript `setup(); x = (x + 2)|0` P smoke returned 42. Unmodeled statements, initialization before declarations, arbitrary effects and TypeScript execution are not covered.

- JavaScript/TypeScript runtime initialization supports bounded `if` and `while` statements after initializer calls when their bodies only update declared mutable module globals through supported assignments. A JavaScript setup/loop/branch P smoke returned 42. Break/continue, declarations in these statements, arbitrary effects and TypeScript execution remain outside the verified profile.

- A supported JavaScript/TypeScript module `if` or `while` can now begin runtime initialization without an earlier call; subsequent supported updates remain ordered. A JavaScript 39-to-42 loop P smoke passed. Other module statements after runtime execution begins remain restricted, and TypeScript execution was not checked.

- JavaScript/TypeScript module runtime steps also accept the existing bounded `for` form when initializer, update and body write only declared mutable module globals. A JavaScript module-level loop P smoke returned 42. Loop-local bindings, break/continue, general effects and TypeScript execution remain open.

- The TypeScript compiler graph now forwards supported runtime statements to the existing ES-module validation instead of rejecting them at its preliminary top-level filter. A typed module-level `for` loop compiled through the TypeScript graph and returned 42 in P. This is a narrow source-to-P smoke; TypeScript target execution and broader coverage remain unverified.

- A JavaScript/TypeScript assignment to a previously declared mutable module global may now begin runtime initialization directly. A JavaScript source-to-P smoke returned 42; a separate typed TypeScript initializer-call-with-argument source-to-P smoke also returned 42. General module effects and emitted TypeScript execution remain unverified.

- Rust's Tree-sitter scalar source profile now lowers explicitly typed local bindings, mutable assignment, and bounded `while` loops using existing explicit wrapping arithmetic. A Rust-style `wrapping_add` loop returned 42 in P. Rust compilation/type checking, ownership, general control flow, loop-local declarations and broader validation remain absent; unsupported forms fail closed.

- Rust bounded block lowering rejects statements after an explicit return instead of silently skipping them; Rust source compilation is not available to prove unreachable code resolves and type-checks.

- Go scalar loops now accept an unlabeled `if condition { break }` as the first body statement, including a conditionless `for`; it is lowered into a short-circuit loop guard so original condition, guard, body and post order is retained. A `for { if x == 42 { break }; x++ }` P smoke returned 42. Break elsewhere, labeled control, continue and broad verification remain open.

- Go loops also accept a first-statement unlabeled `if condition { continue }` for supported conditional loops, preserving execution of the `for` post statement on the continue path. The P smoke skipped the first iteration and returned 42; source loop-branch join restrictions still apply. Other continue forms, labels and full validation remain open.

- The Java P/0.2 bounded while form accepts an unlabeled `if (condition) { break; }` as its first body statement and lowers it to an ordered short-circuit guard. JDK 17 extraction and P smoke for a `while (true)` loop returned 42. Other break positions, labels, continue and general control flow remain unsupported; legacy 0.1 stays on its prior form.

- Python function and module-runtime while lowering accepts a first-body `if condition: break` without loop `else`, implemented as an ordered short-circuit guard. A bigint module initializer loop returned 42 in P. Break elsewhere, loop `else`, general exception interactions and broad target verification remain open.

- JavaScript/TypeScript bounded while/for lowering accepts an initial unlabeled `if (condition) break` and preserves test, guard, body and update order, including conditionless `for`. A JavaScript module-runtime loop with strict equality returned 42 in P; loose equality remains rejected. Other break positions, labels, continue and TypeScript target execution remain open.

- Python while lowering accepts a first-body `if condition: continue` without loop `else`; the remainder executes only on the false path and the condition is rechecked in order. A module smoke with a state-changing guard skipped one iteration and returned 42. Multi-local branch joins, other continue positions and comprehensive verification remain open.

- JavaScript/TypeScript while/for lowering supports an initial unlabeled conditional `continue`, keeping the for-update on the continued path. A JavaScript module for-loop smoke skipped one iteration and returned 42 in P. Other continue positions, labels, multi-local joins and TypeScript target execution remain open.

- Rust's bounded while profile accepts a first-body unlabeled `if condition { break; }`, preserving short-circuit condition evaluation through P CFG. A Tree-sitter-to-P wrapping-add loop returned 42. Rust compiler/type checking, labeled break, break values, other positions and broad target verification remain open.

- Kotlin's bounded while profile now accepts a first-body unlabeled `if (condition) { break }` via ordered P CFG condition evaluation. Tree-sitter-to-P smoke returned 42. Kotlin compiler/type checking, labeled control, other break positions and broad target validation remain open.

- Go and Dart scalar lowering now uses a shared block-parameter CFG for multiple local-state joins, arbitrary-position unlabeled break/continue and nested loops. For-loop continue targets the update block, while break targets the exit; source loops with labels and unsupported statements remain rejected. P function validation recognizes CFGs with no normal completion path. Go P smokes returned 34 for multiple updates/continue/break and 18 for nested loops; the latter also returned 18 in generated Python and Node JavaScript. Dart analyzer-to-P smoke returned 34 with continue and break. This is a partial shared scalar/control-flow package, not full Go/Dart or 17-target validation; other importers and exception/finally interactions remain open.

- Shared block-parameter CFG lowering was extracted for reuse and integrated with JavaScript/TypeScript scalar function loops and bounded module initialization. Unlabeled break/continue now work at supported nested positions, with multiple scalar state joins and for-update routing; unsupported lexical declarations, labels, general effects and exceptions remain explicit rejections. JavaScript and typechecked TypeScript module smokes with two global updates and mid-body continue/break each returned 34 in P. Broad target execution remains deferred.

- Shared CFG lowering now supports source-specific type descriptors and is wired into Python while functions and bounded module initialization. Nested if/while with unlabeled break/continue and multiple existing local/global updates are represented by block parameters; a bigint example returned 34 in P and generated Python, and the module initializer variant returned 34 in P. Python for/while-else, CFG control across try/finally, dynamic narrowing in CFG branches and comprehensive cross-target verification remain unsupported or unverified.

- Javac-resolved Java P/0.2 methods containing supported while/for loops now use the shared CFG lowering: multiple local updates, nested conditionals/loops, unlabeled break/continue and for-update routing. Existing supported heap/global actions remain available; unsupported local shadowing, labeled control and control transfer across try/finally fail closed. A Java source example returned 34 in P and in generated Java compiled/run with JDK 17. The Java emitter now handles a terminal cfgUnit without a normal exit. General Java control flow, class initialization and broad target verification remain open.

- JavaScript/TypeScript function CFG lowering additionally accepts one `let`/`const` for-loop initializer when the name neither shadows another binding nor appears outside that loop; this conservative restriction prevents exposing a loop-local binding. A JavaScript multi-state loop with mid-body continue/break returned 34 in P. General lexical shadowing, closure/per-iteration captures and module initializer local declarations remain unsupported.

- Go target emission now accepts a terminal `cfgUnit` with no normal exit, enabling the shared loop CFG output. A Go source example with continue/break and multiple locals emitted Go that returned 34 under the local toolchain. Other targets and comprehensive generated-code validation remain open.

- C, C++, C#, Dart, Kotlin, Rust and Swift emitters now admit terminal `cfgUnit` graphs with no normal exit when the graph is the final region operation. The shared Go-loop CFG example compiled and returned 34 in generated C, C++, Dart and Swift. C#, Kotlin and Rust received source changes only: their compiler/runtime behavior remains unverified. This does not establish general exception, ABI or 17-target correctness.

- Kotlin's bounded scalar function while/if path now uses shared CFG lowering for multiple local updates, nested conditions/loops and unlabeled break/continue beyond the first statement. Tree-sitter-to-P smoke returned 34. Nested declarations, labels, general Kotlin semantics and compiler/target validation remain open.

- Rust's bounded scalar while/if source path now uses the shared CFG for multiple mutable locals and nested unlabeled break/continue. A wrapping-arithmetic Tree-sitter-to-P example returned 34. Rust compiler/type checking, nested declarations, labels, ownership and broad target execution remain open.

- C#'s bounded scalar while/if path now uses shared CFG lowering for multiple locals and nested unlabeled break/continue. A Tree-sitter-to-P unchecked-arithmetic example returned 34. C# compiler/type checking, nested declarations, general control and target execution remain unverified or unsupported.

- Shared CFG loops now distinguish normal condition exhaustion from `break`, enabling bounded Python `while ... else`; the else runs only on normal exhaustion and retains outer-loop control targets. A Python bigint P smoke returned 7 after break and 42 after exhaustion. Try/finally transfers, general Python for and comprehensive target verification remain open.

- Python bigint CFG lowering supports `for parameter in range(stop)` with one positional bound, an already-bound bigint parameter target and no shadowed `range`. The bound is evaluated once, continue advances the counter, break skips `else`, and an empty range preserves the prior parameter. P smokes returned 4 for a mid-loop break, 7 for an empty range and 2 for a break at index 2. General range forms, newly introduced targets, iterable for loops with abrupt control, and cross-target validation remain open.

- The bounded Python bigint `range(stop)` CFG now also accepts a newly introduced loop target when all uses remain inside the loop, and an already-initialized compatible local. A three-iteration sum returned 3; a new target read after the loop remains explicitly rejected because the empty-range unbound case is not yet represented. General range/iterable semantics remain open.

- The shared Go loop CFG example also returned 34 in emitted Ruby under the local Ruby runtime. This is one smoke and does not establish general Ruby target compatibility.

- Python range CFG now rejects any function-local assignment/deletion of the `range` name, including one that precedes the loop; this prevents mistaking a shadowed callable for the builtin. A basic shadowing check returned `UNSUPPORTED_FEATURE`.

- A Go shared-CFG loop smoke returned 42 from inside a branch and 7 when the loop completed normally. This checks one return path; return across try/finally and broad target behavior are not established.

- Clang-resolved C/C++ scalar sources now use shared CFG lowering for supported local declarations/assignments, while/for, nested if, unlabeled break/continue and return. Signed arithmetic remains rejected where overflow semantics are unmodeled; only existing exact-type expression/call forms are accepted. C and C++ source-to-P for-loop smokes each returned 4. General C/C++ syntax, pointers, undefined behavior, build dependencies and cross-target verification remain open.

- Swift 6.3 compiler-typed scalar function while/if paths now use shared CFG lowering with uniquely named local bindings, assignments, nested unlabeled break/continue and return. A wrapping-arithmetic Swift source-to-P smoke returned 34. Shadowed locals and labeled control are rejected; general Swift iteration, effects, object semantics and target-wide verification remain open.

- C# scalar CFG also supports bounded `for` loops with an explicit condition, assignment updates and either assignment initialization or one nonescaping, nonshadowing local declaration. Continue routes through the update and break skips it. A Tree-sitter-to-P unchecked-arithmetic example returned 34. C# compilation/type checking, general scoping and broader control flow remain open.

- PHP and Lua bounded scalar while/if functions now use shared CFG lowering for assignments to existing local parameters, nested conditions and loop control (`break` in both; simple `continue` in PHP). Tree-sitter-to-P examples returned 3 for each. PHP numbered break/continue, Lua globals, arithmetic with unmodeled overflow/coercion, runtime/type-checker validation and general semantics remain unsupported.

- Ruby's Ripper-bound scalar function while/if path now uses shared CFG lowering for assignments to existing typed parameters, nested conditions, value-free `break`/`next` and explicit or simple final return. A source-to-P smoke returned 3. New local bindings, break/next values, implicit conditional returns, Ruby arbitrary integer arithmetic and dynamic method behavior remain outside this profile.

- R's bounded whole-number/boolean scalar function while/if path now uses shared CFG lowering for `<-` assignments to existing parameters and value-free break/next. A Tree-sitter-to-P example returned 3. R execution/type checking, new locals, arithmetic, missing values, dynamic bindings and general language support remain open.

- AMD64 SysV source import now has a separate restricted CFG profile for internal labels, direct jumps, signed compare-immediate conditional branches and block-local i32/i64 result construction; clang validates the input. A two-branch P smoke returned 7 for zero and 42 otherwise. Register results and flags do not flow across blocks in this profile; memory, calls, unsigned conditions, labels requiring other registers and general assembly semantics remain rejected. Generated targets have not been broadly validated.

- AMD64 branch programs now retain the existing top-level P entry shape, allowing the independent multi-source assembly bundle to wrap them without nested function declarations. Both direct and one-file bundle smokes returned 42. General cross-file assembly calls and register flow remain unsupported.

- The AMD64 CFG profile now carries the single ABI result accumulator across blocks using CFG parameters and a conservative must-defined dataflow check; input registers stay read-only and flags still cannot cross blocks. A bounded decrement loop returned 0 for inputs 0 and 3 in P. Other registers, memory, calls, unsigned conditions and broad assembly validation remain open.

- P/0.2 now has a validated `cfgJump` abrupt completion targeting an enclosing CFG block with typed arguments. Runtime try/catch/finally propagates the jump through cleanup, and cleanup return/throw overrides it. Python and JavaScript emitters implement the internal jump without exposing it to source exception handlers; unsupported targets explicitly reject the new operation. In narrow P/Python/Node smokes, normal cleanup reached 42, cleanup throw produced E, and cleanup return produced 7. Source importers and all remaining targets are not yet connected; general local mutations across finally and comprehensive verification remain open.

- CFG function-completion validation now includes abrupt `cfgJump` targets discovered inside nested regions before judging reachability. A deliberately fallthrough-capable function was rejected as `INVALID_PROGRAM`; this prevents an internal jump from bypassing the normal-return check.

- Shared CFG lowering can route normal try-body completion and loop break/continue through P `finally` using `cfgJump`; bounded Python while/range sources now support typed unbound catch handlers and cleanup control flow. Local mutation inside the protected/handler/finally region remains rejected because pending SSA state is not yet reconciled; global/heap effects follow P semantics. P/generated Python smokes covered catch→break, normal cleanup→42 and cleanup return→7; a shared-global cleanup smoke returned 42 in P and generated JavaScript. Try-else, bound catch values, broader target support and comprehensive validation remain open.

- Java target emission now routes typed internal CFG jumps through generated try/finally using a private control exception that source exception handlers do not match. JDK 17 smokes covered a jump carrying an i32 value (42), Python-source break through cleanup (42), and cleanup return overriding break (7). Other exception/ABI combinations and comprehensive validation remain open.

- Javac-bound Java loop CFG now lowers supported try/catch/finally regions with unlabeled break/continue/return through the shared completion mechanism. It rejects try-local declarations and local/parameter mutation within protected, handler or cleanup code until SSA state reconciliation is implemented; catch objects and try-with-resources remain restricted. A division/catch/break/finally source example produced 42 (zero divisor) and 0 (divisor 2) both in P and generated Java under JDK 17. General Java exception and target coverage remain open.

- Go target emission now routes `cfgJump` through deferred cleanup using a private panic payload and CFG-local recovery; source exception handlers rethrow that payload. Generated Go smokes for Python-source break/finally returned 42, finally-return override returned 7, and catch/break/finally returned 42. General local mutation across finally, other target backends and comprehensive validation remain open.

- Dart target emission now carries validated CFG jumps through native try/finally using a private control object; source VM exception handlers do not match it. Dart runtime smokes returned 42 for break/cleanup and catch/break/cleanup, and 7 when cleanup returned instead. Broader exception, ABI and cross-target validation remain open.

- Dart analyzer-bound scalar source now supports try/finally around loop control through shared CFG, provided neither region mutates a local and no catch clauses are present. Source-to-P smokes returned 42 for break/finally and 7 for a finally return overriding break. Catch handling, local-state reconciliation and broad Dart semantics remain open.

- JavaScript/TypeScript scalar CFG source and bounded module initialization now lower try/finally around loop break/continue and return. Catch clauses and local mutation in the protected/finally regions remain rejected; supported module-global writes are retained. JavaScript P/Node smokes returned 42 after break and 7 when finally returned; a module-global cleanup P smoke returned 42. TypeScript source and broader target validation remain open.

- C# target source generation now routes CFG jumps via a private exception caught by the enclosing CFG; existing source exception handlers do not match it. A minimal P example produced C# source, but no C# compiler/runtime is available here, so this is unverified source work. The existing explicit rejection of return from finally remains.

- C# Tree-sitter scalar CFG accepts try/finally around loop control without local mutations or catch clauses; control transfer from within finally is rejected under this source profile. A source-to-P break/finally smoke returned 42. C# compiler/type-checking and generated target execution remain unavailable and unverified.

- Python CFG try bodies can now update existing locals and carry them across normal/loop-control completion when there are no catch handlers and finally neither reads those changed locals nor mutates locals. Handler-local updates receive the same cleanup-dependency restriction. A loop updating x inside try returned 3 in P, generated JavaScript and generated Java/JDK 17; a finally-local update was explicitly rejected. Caught mutations, cleanup-local state reconciliation and general try semantics remain open.

- Javac-bound Java try bodies without catch handlers can now update existing locals when finally neither reads those changed locals nor mutates locals; handler-local updates use the same cleanup-dependency rule. A loop/try update returned 3 in P and generated Java/JDK 17; finally-local mutation was rejected. Caught protected-body mutations, finally-local state reconciliation and broad exception coverage remain open.

- PHP target source generation now routes CFG jumps through native finally with a private control exception and enclosing CFG dispatch. A Python-source break/finally program produced PHP source, but PHP runtime/compiler is unavailable here; execution, exception precedence and general PHP compatibility remain unverified.

- Swift target emission now models CFG jumps and return completions through try/catch/finally using private control errors and pending-completion precedence. Local Swift runtime smokes covered break/cleanup→42, catch/break/cleanup→42, finally-return overriding break or throw→7, and a unit-return function. This is narrow evidence; richer exception payloads, shared ABI and full target behavior remain open.

- Ruby target emission routes validated CFG jumps through `ensure` using a private control exception separate from VMThrow. Local Ruby smokes returned 42 after break/cleanup, 7 when cleanup returned, and 3 when a restricted try-body local update was carried across break. Wider exception and ABI behavior remains unverified.

- Ruby Ripper scalar loops now accept bounded `begin ... ensure` around break/next/return, with no rescue clauses, no ensure-local writes and no cleanup reads of locals changed by the body. P and emitted Ruby smokes returned 42 for break/ensure and 7 when ensure returned. General rescue, state reconciliation and Ruby language semantics remain open.

- Kotlin target source generation now emits private CFG control exceptions and native try/finally return precedence for supported P control regions. A Python-source break/finally-return example generated Kotlin source, but no Kotlin compiler/runtime is available here; syntax, exception precedence and wider compatibility remain unverified.

- C# target source generation now represents return from P finally with a private return signal caught at the function boundary, so it can override pending control/exception completions without an illegal C# return inside finally. A source was generated for a break/finally-return example, but no C# compiler/runtime is available; syntax and precedence remain unverified.

- Kotlin Tree-sitter scalar loop CFG accepts try/finally around abrupt control when there are no catches or local mutations. A source-to-P example returned 7 from finally and generated Kotlin source. Kotlin compiler/runtime and broader type/control semantics remain unverified.

- PHP Tree-sitter scalar loop CFG accepts try/finally around abrupt control without catches or local mutations. A source-to-P finally-return example returned 7 and generated PHP source; PHP runtime/compiler, general exception matching and broader type semantics remain unverified.

- P/0.2 now has typed lexical `stateScope`, `stateGet`, `stateSet` and optional deferred slot arguments on `cfgJump`. They use non-heap cells; a jump resolves its slot arguments only at its target after intervening finally cleanup. A manual i32 P program changed a pending value from 1 to 42 in finally and returned 42 in P, generated Python and Node JavaScript. Other backends explicitly reject the new operations for now; source importer integration, nested state behavior, exception cases and comprehensive validation remain open.

### CFG cleanup and mutable local state (incremental)

The shared scalar CFG lowering can now place existing local bindings in lexical state cells when a protected region, handler, or cleanup mutates them. Deferred `cfgJump` arguments resolve those cells after cleanup, preserving updated loop/join state, while ordinary return values remain evaluated before cleanup. The bounded Python, Java and JavaScript/TypeScript CFG source paths opt into this mechanism; unsupported nested stateful regions are rejected. Java try-local declarations and JavaScript try-local declarations/update expressions remain unsupported; Python try-else and bound exception variables remain unsupported. Newly declared or unbound locals are not generalized. Source profiles, exception typing, and module semantics remain limited.

Minimal smoke: Python source break plus cleanup, catch plus break plus cleanup, and return-before-cleanup were evaluated in P and emitted Python/Node; outputs were 42, 42, and 1. One Java and one JavaScript scalar break/cleanup source each produced 42 in P and emitted Python/Node. No comprehensive tests were run. Only Python and JavaScript target emitters currently implement the new state-cell operations; other targets reject them and must be extended before these inputs can be emitted there. This is not full try/finally or 17-language support.

The Go and Java emitters now also lower these lexical state cells and resolve deferred jump arguments after cleanup. Minimal compilation/execution smoke returned 42 for a Python bigint CFG emitted as Go and a Java int CFG emitted as Java (local Go and JDK 17). Full coverage and cross-target verification remain deferred; all other target emitters still need these operations, and the limitations above remain.

Dart now emits the lexical state cells and deferred cleanup jump arguments as well. Its CFG variables use `late` declarations, allowing non-nullable bigint and reference values to be assigned on their incoming edges. A local Dart execution of the Python bigint break/finally smoke returned 42; broad validation is deferred.

Swift now emits lexical cleanup state cells and resolves deferred CFG arguments after cleanup. A local Swift run of a Java int break/finally source returned 42; the compiler issued unused-variable and unreachable-code warnings. Broader validation remains deferred.

Ruby now emits the same lexical state cells and delayed jump argument resolution. A local Ruby run of the Python bigint break/finally smoke returned 42; other completion shapes and broader validation remain deferred.

PHP source generation now includes lexical cleanup cells and delayed jump argument resolution. Generation was checked on a Java int CFG; PHP is not installed locally, so syntax, execution, and completion semantics have not been verified.

Kotlin and C# source generators now also emit cleanup state cells and deferred jump arguments. Source generation was checked on a Java int CFG, but neither compiler is locally available; syntax, execution and completion semantics are unverified. These remain experimental partial backends.

Lua source generation now represents return and CFG jump as distinct private tagged completions when a jump or return across try is present; protected-region handlers continue matching only VM exceptions, and cleanup completion takes precedence. CFG dispatch resolves deferred lexical state cells at their matching target. Generation was checked on one Java int CFG; no Lua interpreter or compiler is installed locally, so syntax, execution, limits, and completion semantics are unverified. This is not full Lua support.

R source generation now models return and CFG jump with distinct condition classes, transports them through protected regions and cleanup, resolves deferred lexical cells at matching CFG targets, and unwraps returns at function boundaries. Source generation was checked for one Java int CFG. R and its gmp package are not installed locally, so parsing, execution, and completion semantics are unverified; this is partial experimental support.

Nested stateful protected regions can share the enclosing lexical cells when their live bindings are all already represented there. Nested regions introducing additional live local bindings remain explicitly rejected. A Python nested break with two cleanups returned 42 in P, Python and Node; broader nesting and completion combinations remain unverified.

The bounded Ruby, PHP, C# and Kotlin CFG source paths now use lexical cleanup state for supported assignments in protected/finally regions. Existing declaration, assignment-form, binding and control restrictions still apply. One constant-assignment break/cleanup example per source produced 42 in P; Ruby output also ran and returned 42. PHP, C# and Kotlin output execution remains unverified because their runtimes/compilers are absent. Full source semantics and broader tests remain outstanding.

Python functions without loops can now use the CFG path when a try region assigns a local or returns from finally, cases previously rejected by the straight-line path. Minimal examples returned 42 for mutation in finally (P and Python output) and for a finally return overriding a pending return (P). Existing CFG profile restrictions still apply.

Java methods with local assignments inside try now select the shared CFG path even without a loop, avoiding isolated-region local state. One no-loop int assignment/finally example returned 42 in P and compiled Java output. Unsupported try-local declarations and other CFG restrictions remain explicit.

JavaScript/TypeScript functions containing try/finally now use the CFG path even without a loop. A bounded JavaScript int example with local cleanup mutation returned 42 in P and Node. Catch and the other source profile restrictions remain unsupported.

Ruby, PHP, C# and Kotlin bounded source paths now also select the CFG lowering for try/ensure/finally without a loop. One no-loop local assignment/finally example per source returned 42 in P. Target runtime coverage and full language semantics remain outstanding.

The Dart analyzer-backed source path now uses cleanup state cells for assignments to existing locals in try/finally, while declarations within those regions and catch clauses remain rejected. A no-loop Dart source example returned 42 in P and generated Dart. Broader Dart semantics and completion cases remain unverified.

Rust source generation now supports lexical state cells in regions that do not need a CFG jump. Abrupt CFG jump and return through try remain explicitly unsupported; nested state scopes are included when detecting the latter. A hand-built P state-scope example evaluated to 42 and Rust source was generated; rustc is unavailable, so the generated code is unverified.

C and C++ source generators now support lexical state cells in regions without abrupt CFG jumps. A hand-built state-scope P program returned 42 and compiled/executed with local clang and clang++; CFG jump remains explicitly unsupported, so cleanup jump state is not yet available in these targets. Full completion and broader verification remain outstanding.

The AMD64 SysV emitter delegates to C lowering and consequently generated assembly for the same non-jump lexical state example; the assembly was not executed. It inherits C's explicit CFG-jump limitation and is not a full Assembly semantics implementation.

The structural inventory now descends into state scopes and counts slot types and enclosed operations. This prevents target resource estimates from silently omitting protected state regions; a basic inventory check observed the nested try, state accesses and CFG jump. Inventory remains structural and is not a semantic proof.

Revision-checked block transactions now traverse state-scope bodies, making enclosed CFG blocks addressable for edits. A minimal same-terminator replacement reached a nested block and created a new revision; broader edit and persistence validation remains deferred.

The compiler-typed Swift source path now lowers bounded `defer` scopes into protected CFG cleanup, including loop exits and captured existing locals. A Swift break/defer example returned 42 in P and generated Swift; a return value evaluated before defer remained 1 in P. Defer forms, declarations, shadowing, throws, captures and general Swift semantics remain restricted; broader validation is deferred.

The Go typed source path now supports a bounded function-level `defer func() { ... }()` with no arguments and cleanup consisting of existing-local/global assignments or increments. It executes at function exit in LIFO order through CFG cleanup; nested/block-level defer, named result mutation, arguments, declarations and other defer forms remain rejected. A basic unnamed return/defer example returned 1 in P and generated Go, preserving evaluation before cleanup. Go CFG terminal detection now ignores unreachable exits and omits unused labels; broader completion and defer semantics remain unverified.

Go, Swift, Java and Dart target terminal analysis now shares reachability-aware CFG exit detection, including possible nested abrupt jump targets. Java and Dart also emit a defensive unreachable exit for syntactically present but unreachable normal exits. A Swift defer/return example returned 1 in generated Swift; a Java try/return/finally example returned 1 in generated Java and Dart. This does not replace comprehensive completion testing.

C and C++ also use reachability-aware CFG termination for non-jump regions, with a defensive unreachable exit. A Java source with return inside try and mutation in finally compiled and ran through both C and C++, returning the pre-cleanup value 1. Abrupt CFG jumps remain unsupported in C/C++ and AMD64.

P validation and the updated target emitters now use the same CFG normal-exit reachability helper, including nested abrupt-jump discovery; a basic cleanup/break evaluation still returned 42. Backend-specific termination rules remain and broader validation is deferred.

Rust's experimental source generator now uses shared CFG reachability and recognizes terminal exception-valued throws and protected regions. One Python while/throw source generated Rust, but rustc remains unavailable and the result is unverified. Rust still explicitly rejects CFG abrupt jumps and returns through try.

Kotlin and C# source generation also use shared CFG reachability and include a defensive unreachable exit. Java return/finally source was lowered to both targets, but neither target compiler is available, so compilation and behavior are unverified.

The bounded Go function-level defer profile rejects more than 32 deferred closures per function as a source expansion limit; the basic defer example still evaluates to 1 in P. This is a resource policy, not full Go defer coverage.

C/C++ cleanup now saves a pending return while executing finally, so an exception raised and caught inside that cleanup no longer erases it. One hand-built nested P example returned 1 in P and compiled C/C++; broader completion cases remain unverified. Abrupt CFG jumps remain unsupported pending frame and routing work.

C/C++ now carry validated abrupt CFG jumps through protected regions with per-function-frame state cells and target-depth routing. A cleanup runs with its incoming return/exception/jump saved separately; a new abrupt completion overrides it, while normal cleanup restores it. Deferred jump arguments resolve frame cells at the matching CFG target. Generated C and C++ compiled and returned 42 in basic break/finally, nested finally, continue/finally, finally-return override, finally-break override, and caught-exception-during-cleanup examples. These are smoke checks, not a proof; jump arguments are capped at 1024 and target stack/resource behavior needs broader testing. AMD64 SysV, which uses C lowering, generated assembly for the break/finally example but it was not executed. Rust abrupt CFG jumps remain unsupported.

Rust source generation now represents return and CFG jump as distinct internal `PError` completions, carries lexical state through reference-counted cells, resolves jump arguments at the matching CFG, and separates those completions from source exception matching. Protected cleanup can override a pending completion, and function boundaries unwrap returns. Nested cleanup/jump and finally-return examples produced Rust source, but rustc is unavailable: syntax, borrow checking, runtime behavior and ABI have not been verified. This is experimental and unsupported CFG parameter initializers still fail explicitly; full Rust semantics remain outstanding.

The bounded Python list-iteration path now reads the current list length for each iteration and allows supported list mutations in its body, so appended elements can be visited through the same list object. Dictionary mutation restrictions remain in place; break/continue, iterator protocols, arbitrary list deletion and general dynamic Python behavior remain incomplete. A list that appends a second element during iteration returned length 2 in P, generated Python and Node; broad verification is deferred.

The javac-bound source path now resolves `java.lang.Math.abs`, `min` and `max` for exact int/long overloads into existing typed CFG operations. Arguments are evaluated in order, and `abs(MIN_VALUE)` retains Java wrapping behavior. One nested int example returned 9 in P/Python/Node/C; the P minimum-value case returned 7 after `max`. Other Math overloads, arbitrary standard libraries and build semantics remain unsupported or partial.

The typed Python subset can now construct and mutate internal `list[str]` values, including empty literals, indexing, append and bounded iteration; strings are represented in dynamic array cells and unboxed on read. Public project-handle use is explicitly rejected until its element-type contract is enforced across that ABI. A string append/index example returned `b`, and an append-during-iteration example returned 2 in P, Python and Node. Other targets, general indexing and Python dynamic behavior remain unverified or unsupported.

Python's bigint profile now supports list indexing and indexed assignment via a typed `bigintToIndex` operation: values outside i32 range raise `python.IndexError`, which is safe because represented lists are bounded to one million elements. All 17 target generators emitted source for one example; this is an emission check, not conformance. P, Python, Node, Go, Java, Dart, Ruby, C and C++ basic runs returned 22 for index -1 and threw `python.IndexError` for a large index. AMD64 assembly was generated but not executed; Rust, Swift, Kotlin, C#, PHP, Lua and R execution remains unverified. A C/C++ bigint array compile failure was also fixed by limiting an allocation-link rewrite so it no longer changes array links. Python bool-as-index and general indexing remain incomplete.

The typed Python list indexing path now treats `False` and `True` as indices 0 and 1 using existing CFG operations, including indexed assignment. P, Python and Node basic reads returned 11 and 22 respectively. This does not implement Python's general bool/int subclass or object model.

The closed JavaScript/TypeScript scalar profiles now support internal nonempty homogeneous boolean/i32 array literals, statically present constant-index reads/writes, `.length`, and single-argument `push` with an ignored result. Arrays use shared P heap identity; accesses that might observe JavaScript `undefined`, holes, arbitrary properties, array escape/API, spread and other dynamic behavior remain rejected. One JavaScript and TypeScript example returned 6 in P; Python and Node output also returned 6. A loop/push example returned 3 in P, Node and C, while an absent index was rejected. General JS/TS arrays and prototypes remain unsupported, and broad target checks are deferred.

The closed JavaScript/TypeScript profile now imports internal plain object literals with fixed own boolean/i32 data fields, statically known property reads/writes and alias identity through the shared heap. Missing/dynamic properties, prototype changes, getters/setters, methods, nested fields, deletion and object escape remain rejected. An aliased mutation returned 6 in P/Python/Node and TypeScript→P; a loop mutation returned 3 in P and compiled C. General JS/TS object semantics and broad target checks remain outstanding.

The Go `go/types` source path now imports bounded local `[]int32`, `[]int64` and `[]bool` composite literals, aliases, statically in-range constant-index reads/writes, and `int32(len(...))`. Aliases share the backing P array; slice reassignment, append, reslicing, dynamic or possibly absent indices, slice globals/parameters/returns and named slice types are rejected. One alias mutation returned 5 in P and Go output; a loop update returned 4 in P and C, while an absent index was rejected. This is not general Go slice, panic or capacity semantics; broad verification remains deferred.

The `go/types` source path now supports bounded local named structs with bool/int32/int64 fields, fully specified literals, field reads/writes, and local assignment with value-copy behavior. Struct fields are represented with P objects and copied on assignment; struct comparisons, embedded/nested fields, methods, pointers, global/parameter/return ABI and partial literals remain rejected. A copy/reassignment example returned 9 in P and C; a two-file example returned 8 in P, and a struct comparison was rejected. Added P allocations are representation artifacts and resource/event behavior is not proven equivalent. General Go structs and broader target validation remain outstanding.

The javac-bound Java profile now lowers `String.isEmpty()` and exact primitive `Integer.compare`/`Long.compare` overloads to existing P operations with normal evaluation order and null receiver behavior. A long comparison returned -1 in P/Python/Node; an empty String returned true and a null receiver threw `java.lang.NullPointerException` in P. Other overloads and general standard-library/build behavior remain incomplete.

The closed JavaScript/TypeScript source profile now handles `throw new Error()` only when a lexical catch handles it, with optional unused catch binding and optional finally. The caught Error object is not exposed; catch binding use, escaping/arbitrary thrown values, constructor shadowing, exception object/message/stack access and general catch behavior are rejected. A caught throw with local mutation and finally returned 42 in P, Python, Node, C and C++; TypeScript→P also returned 42. This is a bounded closed-world path, not general JavaScript exception semantics.

Supported JavaScript object and array property stores can now appear inside the bounded try/catch/finally path; property forms and bounds are still validated by their normal closed-profile rules. One caught-error object mutation example returned 42 in P, Node and C. General exception objects and dynamic properties remain unsupported.

The typed Python bigint subset now treats bool operands as 0/1 for supported integer arithmetic and mixed bool/int comparisons; bool ordering is also supported. P, Python and Node basic examples returned 3 for `True + 2`, true for `True == 1`, and true for `False < True`. Division, boxed dynamic operations, dictionary-key equality and Python's full bool/int object semantics remain incomplete.

Python `isinstance` now handles statically typed primitive operands and supported user-class references, including bool-as-int and class inheritance; `object` is recognized when unshadowed. Builtin calls and `isinstance` targets now reject shadowing through project global bindings. P/Python/Node basic primitive examples returned true, false and true; a supported subclass example returned true in P. Arbitrary metaclasses, tuple targets, class mutation and general Python object semantics remain unsupported.

Typed Python local annotations can now accept supported subclass instances through an explicit typed reference conversion while retaining the actual object class for dynamic dispatch. A subclass `isinstance` example returned true in P/Python/Node and an overridden method returned 42 in P. Reassignment joins, arbitrary Python class mutation and the full object model remain incomplete.

The bounded Go struct path also handles omitted keyed fields and zero-value local declarations for supported scalar fields; scalar zero-value local declarations are supported as well. Nil slices remain rejected. A zero struct followed by partial initialization and value-copy assignment returned 7 in P and generated Go. Full struct/value semantics remain incomplete.

The bounded Go scalar-struct subset now lowers `==` and `!=` as field-value comparisons in declared field order, excluding blank fields, instead of reference identity. A copied equal struct became unequal after field mutation in P and generated Go; reordered keyed literals compared equal in P, as did differing blank-field contents. Nested, reference and other struct field types remain unsupported; allocation event behavior and broader verification remain open.

The bounded JavaScript/TypeScript subset now supports strict equality and inequality for supported internal arrays/objects by identity and for differing supported value types as unequal. A same-alias versus separate-object example returned true in P, Python and Node. General coercive equality, undefined, NaN, prototypes and escaped object ABI remain unsupported.

Javac-bound Java import now permits ordinary explicit and wildcard imports in single-source and multi-source profiles; referenced symbols still require a supported, resolved binding, and static imports remain rejected. An unused `java.util.*` import with `Math.abs` evaluated to 9 in P; a `List.of` use was explicitly rejected. This does not implement arbitrary Java dependency or build semantics.

The Python source path now represents indexing failures as `python.IndexError` exception payloads with separate list-read, list-assignment and string messages, including the CPython 64-bit index-size overflow message. The source-facing Python adapter permits these strictly limited payloads, recreates their message, and still rejects other exception-object escape. Basic adapter checks matched all three contexts at in-range-size, large and over-i64 indices; P/Python/Node/Go/Java/C preserved a list-read payload in selected runs, and all 17 generators produced source for the example. Unexecuted target outputs, other exception payloads, 32-bit Python index-size profiles and standalone P index operations that throw only a type remain open; broad tests remain deferred.

Shared cleanup-state lowering now restores each slot's declared type after a subtype assignment, while retaining the actual heap object for dispatch. A Python loop/try reassignment from base to subclass returned the overriding value 42 in P, Python and Node. General Python dynamic rebinding and broader subtype/control combinations remain incomplete.

The bounded Go struct-field and slice-element paths now support integer `+=`, `-=`, `*=`, `++` and `--` for the same statically resolved local targets, retaining fixed-width wrap behavior. A combined example returned 8 in P and generated Go. Dynamic slice indices, pointers, compound operations beyond these and broader verification remain unsupported.

The closed JavaScript/TypeScript subset now supports internal UTF-16 string literals, string-only concatenation, strict equality, `.length`, and fixed object fields containing strings. An astral character plus `!` produced length 3 in P/Python/Node and TypeScript→P; a lone-surrogate equality/length example was true in P. String coercion, indexing, general String APIs and public string ABI remain unsupported, as do broader target guarantees.

The bounded Go slice path now supports value-only `for _, v := range slice` and `for _, v = range slice`, with break/continue and a fixed source length captured from the non-resizable slice profile. P/Go returned 4 for a continue example; P preserved an existing value for an empty slice and observed an in-loop element mutation. Range index variables, reslicing, append, nil slices, closures and general Go range semantics remain unsupported.

Python CFG lowering now supports bounded list iteration with nested control, break, continue, loop else and supported live list mutations. The iterator retains its original list reference and reads current length on each step; an existing loop target is carried through exits, while a newly introduced target used after the loop remains rejected when definite binding is not proven. A continue/else sum returned 14 in P/Python/Node; append-then-break and existing-target examples returned 2 and 1 in P. Dictionary iteration, arbitrary iterator protocols and broader nested combinations remain incomplete.

Python collection and primitive annotations now reject known project-global or source declaration shadowing of the builtin names they rely on. A normal typed list still imported and returned 1; a source declaration shadowing `list` was rejected. General annotation evaluation and runtime rebinding remain unsupported.

The Python source adapter rejects an entry name that would shadow its `ExceptionValue` payload type. A bare `raise IndexError()` also produced an empty native message in the basic adapter check; other builtin exception message mappings remain incomplete.

Python CFG iteration now also accepts supported `str` values and iterates their stored Unicode code points, with the same bounded control-flow rules as list iteration. A continue example over `a😀b` returned 2 in P, native Python adapter and Node output. Custom string subclasses, arbitrary iterator protocols and general loop-variable lifetime semantics remain unsupported.

The closed JavaScript/TypeScript subset now lowers `typeof` for its supported number, boolean, string, array and plain-object values after evaluating the operand. A number/array example returned true in P and Node. Undeclared identifiers, functions, undefined, bigint, symbol and other JavaScript types remain outside this path.

Javac-bound Java now accepts static imports only for the supported integer `Math.abs/min/max` and `Integer.compare`/`Long.compare` bindings (including `Math.*`); every call is attributed to the exact library method and exact primitive overload. A static Math wildcard example returned 9 and an unrelated static field import was rejected. Source-class static imports and general class-initialization/build dependency semantics remain restricted.

The closed JavaScript/TypeScript subset now applies JavaScript truthiness for supported bool, i32 Number, UTF-16 string, array and plain-object values in `if`, CFG loop/branch conditions, conditional expressions and unary `!`. A basic number/object loop returned 3 in P/Node and `!""` returned true in P. NaN, negative zero, undefined, null and operand-valued logical expressions remain unsupported.

The closed JavaScript/TypeScript subset now preserves operand-valued `&&`/`||` and lazy right-hand evaluation when both operands have the same supported static type. P/Node returned 7 and 4 for `x || 7`, and P returned string length 2 for an empty-string fallback. Mixed-type results, nullish coalescing and general dynamic JavaScript logical semantics remain unsupported.

The typed Python subset now applies truthiness for bool, integer, float, string, list and dictionary values in supported conditions and `not`, and preserves lazy operand-valued `and`/`or` when operand types agree. P/native-adapter basic examples returned 7 for `0 or 7`, true for `not []`, and 2 for an empty-string condition. User-defined `__bool__`/`__len__`, heterogeneous logical results and general dynamic truthiness remain unsupported.

The typed Python subset now supports `bool()` and `bool(value)` for its supported truthiness types, `int()`/`int(bool)`/`int(int)`, and `str()`/`str(bool)`/`str(str)` through existing P operations. P/native-adapter basic examples returned 1, true and `"False"`. Numeric parsing, custom conversion hooks, float/int conversion and broader Python constructor behavior remain unsupported.

Annotated Python `list[object]` and `dict[str, object]` literals now box supported heterogeneous values, including supported user-object references, directly into dynamic cells even when the literal has only one value type. A mixed object/int/string list `isinstance` example returned true in P, native Python adapter and Node; a single-object dictionary example returned true in P. Arbitrary Python values, object protocols, general dynamic operations and broad target/ABI checks remain incomplete.

The bounded JavaScript/TypeScript plain-object path now permits nested supported object/array fields and statically known chained reads, writes, length and array push, preserving receiver evaluation and shared heap references. A nested object/array update returned 7 in P, Python, Node and C; TypeScript→P also returned 7. Dynamic properties, holes, accessors, prototype changes, object escape and general JS/TS semantics remain unsupported.

JavaScript/TypeScript source progress: bounded homogeneous internal arrays can now be traversed with `for (let/const name of array)` through the shared CFG, including `break`/`continue` and live array length. The iterable is evaluated once. Binding escape/shadowing, destructuring, async iteration, arbitrary iterators and unsupported element types are rejected; closures and general JavaScript iteration semantics remain outside this profile. A small JS/TS interpreter smoke returned 4 with `continue`; broader tests and cross-target execution remain deferred.

JavaScript/TypeScript bounded arrays: `push` now works as an expression and returns the resulting length; zero or multiple homogeneous arguments are supported. Receiver and arguments are evaluated before appends, in source order. Spread, overridden methods, arbitrary arrays and full JavaScript number/array length semantics remain unsupported. A small JS/TS interpreter smoke checked the returned length and argument evaluation; broader and cross-target testing is deferred.

Python source progress: CFG loops can iterate keys of explicitly annotated `dict` locals or parameters in insertion order, including `break`, `continue` and loop `else`. To keep key-set semantics safe, calls, deletion and subscript/attribute writes in these loop bodies are rejected conservatively, including writes through aliases; arbitrary mapping iterators, mutation detection and view-based CFG iteration remain unsupported. A small bigint-profile interpreter smoke returned 5 with `continue`/`else`, and a mutation attempt was rejected. Cross-target execution and broader testing remain deferred.

Python bigint-profile CFG `range` loops now accept start/stop and a nonzero literal positive or negative step, evaluating start and stop once in source order. Loop `continue` uses the post step and `else` remains supported. Dynamic steps, zero-step exceptions and general Python integer coercion for range arguments remain unsupported. A small descending-loop interpreter smoke with `continue` and `else` returned 7; broader and cross-target testing is deferred.

JavaScript/TypeScript bounded homogeneous arrays now also accept internal UTF-16 text elements using tagged dynamic array storage, including fixed-index read/write, push, nested object fields and for-of iteration. Empty/sparse/heterogeneous arrays, reference elements, arbitrary indexing and a public array ABI remain unsupported. A small JS/TS P smoke and generated Node execution returned 2; other targets and comprehensive tests remain unverified.

Go's opt-in byte-string profile now permits string fields in supported local value structs, including zero values, assignment copies and equality. These remain Go byte strings, not Unicode strings. Struct pointers, methods, nested/reference fields and public struct ABI remain unsupported. A basic P smoke checked copying and later string-field mutation; target compilation and broader testing remain deferred.

Go's opt-in byte-string profile now also supports bounded local `[]string` literals, shared aliases, constant in-range indexing and range-value iteration via tagged dynamic storage. The profile gate also rejects empty string slices when byte-string semantics were not enabled. `append`, reslicing, nil and public slice ABI remain unsupported. Basic P interpreter and profile-rejection smokes passed; generated targets and comprehensive behavior remain unverified.

Java source extraction now resolves the exact static `Integer.signum(int)` and `Long.signum(long)` bindings, including selective static imports, using the existing integer comparison lowering. Implicit argument conversions and other overloads remain rejected. A JDK 17 extraction/P smoke for a negative `long` returned -1; other targets and broad validation remain deferred. The preceding Go `[]string` smoke was also emitted and executed in Node, returning true.

Java's exact `Integer`/`Long` static `sum`, `min` and `max` overloads now lower through common fixed-width operations, with selective static imports and no implicit argument conversion. A JDK 17/P smoke checked `Integer.sum(2147483647, 1)` wraps to -2147483648; generated targets and broader checks remain deferred.

Python CFG dictionary loops also accept `d.keys()` and `d.values()` for explicitly annotated mappings; iteration reads values in insertion order with the same conservative body restrictions as key iteration. `items()` tuple unpacking and mutation-aware views remain unsupported in this CFG path. A small `values()`/`continue`/`else` interpreter smoke returned 5; target execution and broader validation remain deferred.

The CFG mapping-view path now also lowers `for key, value in d.items()` with two distinct simple names; key and value bindings, `continue`, and loop `else` share the existing conservative no-mutation restrictions. A small P smoke returned 5. General destructuring, escaping unbound loop variables, mutation-aware views and broad target validation remain open.

Python CFG loops now lower unshadowed `enumerate(list_or_str)` with two distinct simple targets and default start zero. List length remains live, string iteration uses Unicode code points, and index values use the selected integer profile; `continue` and loop `else` use the shared CFG. Custom start, arbitrary iterables, dictionary enumeration and general unpacking remain unsupported. A bigint-profile interpreter smoke returned 8; cross-target behavior and comprehensive validation are deferred.

Python `enumerate` CFG loops additionally accept a positional bigint start in the bigint profile; iterable and start are evaluated once in source order and the ordinal advances independently from the internal list index. Keyword starts and bool/index-protocol coercion remain unsupported. A basic large-start/continue interpreter smoke returned 200000000000000000008; cross-target testing remains deferred. This supersedes the default-start-only note above.

Python bigint-profile `enumerate` also accepts `start=` as a single keyword, evaluated after the iterable; duplicate or unsupported keywords are rejected. A basic string-loop smoke with start -2 returned -3. General index-protocol coercion and cross-target validation remain open.

Java extraction accepts `java.lang.Integer.*` and `java.lang.Long.*` static imports; each referenced member must still resolve to an explicitly supported binding. JDK 17/P smoke for wildcard-imported `max` returned 5; broad validation remains deferred.

Python `in`/`not in` now supports bounded homogeneous internal lists of bool, the selected integer type, or Unicode strings using a short-circuit common-P loop. Bool/int equality is preserved for these types. Dynamic elements, object equality, float identity/NaN behavior and arbitrary iterable membership are rejected. Basic P boolean/integer smokes and a generated Node Unicode-string smoke passed; comprehensive and other-target validation remains deferred.

Go source now accepts local pointers created directly with `&NamedStruct{...}` for nonempty supported value structs. Pointer assignment aliases the same P object; supported field access/write and pointer identity comparisons preserve that sharing. Address-of existing locals, nil, dereference, pointer parameters/returns, pointer fields, zero-size structs and general pointer arithmetic remain rejected; allocation/event identity is P-specific. A P and generated Node smoke checked shared mutation and identity; local-address rejection was checked. Other targets and broader semantics remain unverified.

Bounded Go struct pointers additionally support reading `*p` as a value: local value assignment copies its fields, so later pointer mutations do not change the copy. The pointer must still originate in the supported non-nil composite allocation path; dereference writes, local addresses, pointer ABI and general pointer behavior remain unsupported. A basic P copy/mutation smoke returned true; target checks are deferred.

Bounded Go struct pointers now support `*p = value` through the shared CFG: the source fields are read before any destination writes, and existing pointer aliases observe the update. Supported pointers remain non-nil allocations from struct composites; address-of locals, pointer escape/ABI and broader pointer operations remain rejected. A basic P alias-assignment smoke returned true; other-target validation remains deferred. This supersedes the dereference-write limitation above.

Go graph extraction now explicitly rejects struct-pointer globals, parameters and returns as the single-package path does. This closes a boundary exposed by adding local struct pointers; general pointer ABI remains unsupported. Basic Go extraction/P smoke still succeeds; graph-wide testing remains deferred.

Bounded Go pointers may now also take the address of a supported local struct. The extractor conservatively rejects direct rebinding of any address-taken local throughout the function, so the shared P object remains its stable cell; assignments through the pointer and field mutations remain supported. Globals, arbitrary local rebinding, escapes, nil and pointer ABI remain unsupported. A P alias/mutation smoke passed and direct rebinding was rejected; broad and graph validation remains deferred.

Go address-taken local structs can now be assigned directly: the assignment copies fields into the stable shared cell so existing pointers observe the new value. A small P alias smoke returned true. The earlier blanket rebinding rejection is superseded; general pointer escapes, nil and pointer ABI are still unsupported, and broad target validation is deferred.

Python CFG `enumerate` also supports annotated dictionaries and their `keys()`/`values()` views under the same conservative no-mutation body rule, with positional or keyword bigint start. A guard now rejects view syntax on non-mapping sources; nested `items()` unpacking remains unsupported. A values-view/start smoke returned 14 and a non-mapping view was rejected. Cross-target and broad validation remain deferred; this supersedes the earlier dictionary-enumeration limitation.

Python CFG now supports the specific nested binding `for i, (key, value) in enumerate(d.items(), ...)` for annotated mappings under the same no-mutation restriction. Other nested unpacking remains rejected. A bigint-profile interpreter smoke with continue returned 7; cross-target validation remains deferred.

Python internal built-in lists now support no-argument `copy()` as a shallow copy through common P operations, preserving tagged references within dynamic lists. The new list has separate backing storage. Subclass/overridden methods and external list ABI remain outside this profile. Basic P and generated Node copy/mutation smokes returned 6; wider target behavior remains unverified.

Python built-in dictionaries now support no-argument shallow `copy()` through ordered P dictionary operations. The dictionary container is independent while stored reference values remain shared. Custom mapping/subclass copy methods and broad ABI support are outside this profile. Basic P and generated Node mutation smokes returned 6; other targets and comprehensive tests are deferred.

Python full slices (`[:]` with omitted bounds and step) now shallow-copy supported internal lists and preserve supported immutable strings. The receiver is evaluated once. Explicit bounds/steps and custom slicing remain rejected. A P list mutation smoke returned 6; cross-target and comprehensive tests remain deferred.

Python unshadowed `list(existing_list)` now performs the same shallow copy as built-in list.copy, evaluating its operand once. Other iterables, no-argument inference and custom constructors remain unsupported. A basic P mutation smoke returned 6; broad target validation remains deferred.

Python unshadowed `dict(existing_dict)` now uses ordered shallow copy, with one operand evaluation. Iterable pairs, keyword construction, arbitrary mappings and no-argument inference remain unsupported. A basic P independent-mutation smoke returned 6; broader validation remains deferred.

Go local slices now lower to common P headers containing backing array, offset, length and capacity. Supported bounded `make`, two/three-index constant reslicing, aliases and append within proven capacity preserve separate headers and shared backing; `int32(len(...))` and `int32(cap(...))` read the header. Byte-string slice backing is initialized with empty strings. Slice reassignment is restricted to straight-line code to keep static bounds sound, and capacity-exceeding append, dynamic bounds, nil slices, slice ABI, general growth policy and arbitrary mutation remain rejected. Slice headers introduce P allocation/events distinct from Go's representation. Basic P and Node smokes returned 13 for alias/append/reslice/cap, a Go graph P smoke returned 7, byte-string zero/alias smoke returned true, and growth was rejected. Other target execution and comprehensive tests are deferred; this supersedes the earlier no-append/no-reslice notes.

Go slice append can now grow when its old capacity is statically known and insufficient: common P allocates new backing, copies the live prefix and preserves old aliases. Go's resulting capacity is intentionally treated as unknown because allocator policy is runtime-dependent; observing `cap` or appending again is rejected until a bounded full slice fixes capacity. Reslicing an unknown-capacity result is restricted to its known length. P and Node alias/growth/full-slice smoke returned 17, and unknown-capacity observation/repeated append were rejected. Other targets and broad checks remain deferred; allocation/event identity is P-specific.

Go bounded `append(destination, source...)` now snapshots up to 256 source elements before writing, including overlapping aliases, and uses the same known-capacity/growth rules. The source must be an identified supported slice; larger or dynamic cases remain rejected. A basic overlapping-backing P smoke returned 4; cross-target and comprehensive validation remain deferred.

The bounded Go slice header alias/append/reslice example was additionally emitted and run on Python, Java 17 and Go, each returning 13, alongside the earlier P/Node checks. These are narrow smoke checks; growth, byte strings, all edge cases and remaining targets have not been broadly validated.

Go bounded slice `copy(dst, src)` now supports identified slices with up to 256 copied elements, either as a statement or via `int32(copy(...))`. Common P snapshots the source elements before writes, preserving overlap behavior, and returns the copied count. Dynamic or larger copy ranges and string-to-byte copy remain unsupported. Basic P overlap smokes returned 6 with count and 3 as a statement; target and broader validation remain deferred.

Go slice range loops now capture the source header once before iteration, so later same-shape slice reassignment cannot redirect the iterator. Slice assignments within branches and loops are accepted when the statically known length/capacity abstraction is unchanged; shape-changing control-flow assignments remain rejected. A P smoke that rebinds the slice inside a range loop returned the original sum 3. Broader control-flow and target validation remain deferred.
