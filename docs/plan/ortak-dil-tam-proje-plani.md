> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](../decisions/D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# AI için ortak binary dil geliştirme ve ürünleştirme planı

Sürüm 1.1 • F00/G00 ve F01/G01 tamamlandı; F02 sürüyor • Temel: F02-T01 ADR 0.1 ve F01 kanıtları

Amaç, Türkçe bir istekten mevcut bir projeye yeni özellik ekleyebilen, programı kalıcı ortak binary dilde okuyup düzenleyen ve hedef dilde çalışır ürün teslim eden bir sistem geliştirmektir. Bu plan; araştırma, karar, plan revizyonu, gerçek uygulama, prototip, ölçüm, iyileştirme, 17 dile genişleme ve nihai ürün doğrulamasını kapsar. Uygulama, eğitim ve prototip testleri henüz yapılmış kabul edilmez.

**Ürünün asıl hedefi**, aynı başarı düzeyinde daha az model üretimi ve daha düşük teslim süresi/maliyetidir. Java prototipi araştırma kapısıdır; 17 dil hedefi tamamlanmadan tüm proje tamamlandı denmez. Destek kapsamı değiştirilirse bu ayrı bir ürün kararı olarak kaydedilir.

# 1 Çalışma biçimi ve kapsam

Normal akış: proje içeri alınır → ortak program P oluşur → model Türkçe isteği ve gerekli yapısal bağlamı okur → alt görevleri planlar → yeni kod ve düzenlemeleri ortak dilde üretir → araçlar geçici programı doğrular → hedef kaynak üretilir → derleme ve davranış testleri çalışır → başarılı değişiklik teslim edilir.

Model yalnız mevcut sayıları değiştirmez; yeni modül, veri modeli, kontrol akışı, algoritma ve entegrasyon da oluşturabilir. Planlama metni doğal dilde kalabilir; program gövdeleri ve düzenlemeler yeni gösterimle işlenir. Binary dosyalar uzun “0101…” metnine çevrilip mevcut tokenizer'a verilmez. İsimler, açıklamalar ve yeni metin değerleri gerektiğinde doğal dil tokenlarıyla taşınır.

Bir özellik alt görevlere ayrılır; her başarılı alt görevden sonra P sürümü ve ilgili bağlam güncellenir. Son özellik ayrıca bütün olarak sınanır. Bütün alt görev testlerinin geçmesi, uçtan uca özelliğin geçtiği anlamına gelmez.

## Değişmeyecek ilkeler

- P, açık yürütme semantiği olan kalıcı programdır. R, özgün kaynak biçimi ve yorumlar için yardımcı pakettir. Desteklenen P, bildirilen dış bağımlılıklarıyla R olmadan üretilebilir olmalıdır.
- Depolama biçimi, modelin hesaplama birimi ve dilin anlamı ayrı tanımlanır. 16 bit ve 4+12 ayrımı deney adaylarıdır; zorunlu anayasa değildir.
- Statik geçerlilik, hedef modelin spekülatif kabulü ve kullanıcının isteğinin doğru uygulanması ayrı denetimlerdir.
- Desteklenmeyen yapı sessizce yaklaşık çevrilmez. Dönüşüm reddi, doğrulanmış köprü veya açık kaynak fallback'i kullanılır.
- Kaynak fallback'iyle tamamlanan görev, saf ortak dil başarısı olarak sayılmaz.
- Genel kodlama ve Türkçe anlama yeteneği korunmalıdır. Yalnız ezberlenmiş değişiklik şablonlarını yapan sistem yeterli değildir.
- Kod, model ağırlığı, tokenizer, codebook, profil, veri, derleyici ve deney sürümleri birlikte izlenir.

## Tam ürün tanımı

Tam ürün; dil standardı, binary araç zinciri, importer ve emitter'lar, runtime köprüleri, uyarlanmış model, bağlam/düzenleme motoru, CLI/SDK/API, inceleme arayüzü, Git entegrasyonu, kurulum/dağıtım, kurtarma araçları, belgeler ve bağımsız test paketidir.

Hedefler: JavaScript, Python, TypeScript, Java, C#, C++, C, Rust, PHP, Go, Kotlin, Lua, Assembly, Swift, Ruby, Dart ve R. Her biri için kesin dil sürümü, hedef platform ve taahhüt edilen özellik sınırı F00–F02 kapsamında belirlenir. F02-T03 sahibi teknik lider, dil/backend sahipleriyle birincil kaynakları doğrulayarak sürüm, platform, araç zinciri ve sınır kararlarını sürümlü profil/matris teslimine bağlar; eksikler G02 öncesinde açıkça çözülür. Aday matris uygulama desteği kanıtı değildir; gerçek implementasyon ve her yeteneğin uygunluğu F12/G12'de ayrıca sınanır. Tüm runtime'ları bu aşamada kurmak şart değildir. Host OS sürümleri ve Java fixture bağımlılık/kalıcılık uyumu F02 sözleşmesinde karara bağlanır; hedef platform hosttan ayrıdır. Assembly ayrıca ISA, ABI, işletim sistemi ve assembler biçimiyle tanımlanır.

“Bir dilden içeri alma”, “o dilin bütün yapılarında düzenleme”, “ortak çekirdeği o dile üretme” ve “başka kaynak profilini o dile taşıma” ayrı yeteneklerdir. Her dil için bu dört durum ayrı raporlanır. 17 emitter bulunması, bütün mevcut projelerin her hedefe kayıpsız taşınabildiği anlamına gelmez.

# 2 Araştırılacak kararlar

Kararlar deneyden önce ADR olarak açılır. ADR; soru, adaylar, birincil kaynak, küçük deney, ölçüm, seçim, reddedilen alternatif, etkilenen işler ve geri dönüş tetikleyicisini içerir. Henüz seçilmemiş bir teknoloji uygulama standardı gibi kabul edilmez.

| Karar | Araştırma ve küçük deney | Seçim ölçütü ve fallback |
|---|---|---|
| D01 Dilin semantik yapısı | Yüksek seviyeli tipli grafik, bölgeler ve dil profilleri; özel IR ile MLIR tabanlı seçenek | Açık anlam, kaynak koruma, genişletilebilirlik. MLIR ek yükü fazlaysa özel küçük çekirdek; anlam değişmeden altyapı değiştirilebilir |
| D02 Binary ve model birimi | 16 bit atomik token; değişken uzunluklu kayıt; koşullu alan başlıkları; BPE kontrolü | Aynı program ve görevde doğruluk, toplam GPU ve süre. Sadece dosya boyutuna göre seçim yapılmaz |
| D03 Java frontend | OpenRewrite/LST ve derleyici API'leriyle tip, kaynak ve build çözümü | Gerçek projede yeterli bağlama ve kaynak eşlemesi. Parser yeterli değilse bileşen değiştirilir veya açık destek sınırı koyulur |
| D04 Uygulama dilleri | Binary çekirdeği için Rust/C++/JVM adayları, Java frontend için JVM, model için Python ekosistemi | Ekip yetkinliği, binding maliyeti, profil ölçümü. İlk günden çok sayıda FFI sınırı kurulmaz |
| D05 Açık ağırlıklı model | Uygulama tarihindeki 2–3 aday; lisans, Türkçe, kodlama, özel giriş/çıkış ve context desteği | Aynı küçük görev seti, tek ana model ailesiyle kodlama deneyleri. En küçük model değil başarı/maliyet eğrisi seçilir |
| D06 Uyarlama ve sunum | Yeni embedding/başlıklar; frozen gövde; adapter/LoRA; kısmi eğitim; özel serving | Yeni bileşenlerin gerçekten öğrenmesi ve uçtan uca hizmet desteği. Destek yoksa basit referans inference önce gelir |
| D07 Sembol temsili | Pointer, aday getirme, ortak encoder, isim/kapsam/kullanım bilgisi | Aynı tipte yanıltıcı adaylar, yeni isimler, permütasyon ve büyük tablolar. Başarısızsa bağlamı genişlet veya açık referans üretimine dön |
| D08 Ortak semantik ve runtime | Sayılar, nesne kimliği, bellek, istisna, async, dış bağımlılık köprüleri | Davranış koruma ve hedefte ek maliyet. Native lowering, doğrulanmış runtime veya açık ret |
| D09 Soyutlama sözlüğü | Küçük sabit parametreli işlemler; sonra eğitimden öğrenilen makrolar | Açılabilirlik, düzenleme maliyeti, yeni bileşim başarısı. Yararsız makro temel işlemlere açılır |
| D10 Veri ve değerlendirme | Lisans, repo/zaman ayrımı, Türkçe istekler, değişiklik çiftleri, test oracle'ları | Kaynak izlenebilirliği ve sızıntısız değerlendirme. Yetersiz veride temiz sentetik + insan doğrulama |
| D11 Ürün sınırı ve dağıtım | Yerel servis, yönetilen servis, kullanıcı arayüzü, platformlar, framework'ler | Gizlilik ihtiyacı, kullanıcı akışı ve işletme maliyeti. İlk kararlı yüzey CLI/API olabilir; tam ürün işleri ertelenmiş sayılır |
| D12 Başarı ve bütçe | Güçlü baseline, maliyet tanımı, noninferiority sınırı, süre hedefi, deney bütçesi | Ölçüm öncesi kayıt. Yetersiz kanıtta kapsamlı eğitim yerine ayırt edici küçük deney |

MLIR'ın metin, bellek ve kompakt serileştirme görünümleri aynı semantiği taşıyabilir; bu D01 için uygun bir altyapı örneğidir, otomatik tercih değildir. [MLIR dil referansı](https://mlir.llvm.org/docs/LangRef/)

Kaynak biçimi ve tür bilgisi taşıyan ağaçlar Java giriş/çıkışı için araştırılacaktır. [OpenRewrite LST](https://docs.openrewrite.org/concepts-and-explanations/lossless-semantic-trees)

Özel model sınıfları ve kısmi uyarlama yolları mevcut olsa da seçilen modelin yeni token/pointer başlıklarının eğitim ve servis uyumu ayrıca sınanır. [Transformers özelleştirme](https://huggingface.co/docs/transformers/en/custom_models), [PEFT LoRA](https://huggingface.co/docs/peft/en/package_reference/lora)

# 3 Karardan sonra planı revize etme

İlk araştırmadan sonra plan 1.1 oluşturulur. Seçilen mimari ve gerçek mikro ölçümlerle görevler, bağımlılıklar, hesap bütçesi ve takvim güncellenir. Araştırma çıktısı “karar verildi” sayılabilmesi için kanıt dosyasına bağlanmalıdır.

Her prototip değerlendirmesi şu sırayı izler:

1. Başarısızlığın hangi katmandan geldiğini ayır: gereksinim, importer, semantik, gösterim, bağlam, model, emitter, runtime, test veya hizmet.
2. Hatanın en küçük tekrar üretilebilir örneğini çıkar ve regresyon paketine ekle.
3. Tek temel hipotezi değiştiren düzeltmeyi geliştir; aynı değerlendirme örnekleriyle eşleştirilmiş karşılaştır.
4. İlgili kapıyı tekrar çalıştır. Şema etkilenmişse veri ve model artefaktlarının geçerliliğini yeniden denetle.
5. Sonucu ve değişen bağımlılıkları plana işle. Kullanılmayacak yaklaşımı silmek yerine neden elendiğini kaydet.
6. Kilitli final teste bakarak ayar yapıldıysa o veri artık geliştirme verisidir; yeni kör final paket gerekir.

İlk çalışma sınırı olarak aynı hipotez için iki kontrollü iyileştirme turu önerilir. İlerleme yoksa üçüncü benzer deneme otomatik açılmaz; yeni hipotez, daha ucuz ayırt edici deney veya kapsam/mimari kararı gerekir. Bu, bütün araştırmayı iki denemede bitirme kuralı değildir.

**Karar durumları:** geç, koşullu geç, yeniden çalış, yaklaşımı değiştir, dış bilgi bekle, durdur. Koşullu geç yalnız kayıtlı düşük etkili eksiklerle mümkündür; veri kaybı, semantik bozulma, bozuk değerlendirme veya temel hedefin başarısızlığı koşullu geçemez.

## 1.1 kararları, bağımlılıklar ve açık işler

F02-T01 [ADR 0.1](../decisions/F02-T01-architecture.md) prototip için tipli grafik/Java 21 profili, JVM frontend ve Python model sınırı, javac bağlama ve OpenRewrite kaynak koruma adayını seçer. P, codec ve model olayları ayrı sürümlüdür; BPE, 16 bit ve koşullu alan adayları aynı P ve eşit hesapla karşılaştırılır. 0.6B yalnız yerel kontrol yoludur; ürün modeli ve güçlü baseline seçilmedi. Başarısız veya çözümlenmemiş bağlama açıkça reddedilir. G01 araştırma kapısı geçmiştir; G02 henüz geçmedi ve ürün uygulaması G02 öncesi açılmaz.

Bağımlılık grafiği: G00 → F01 → G01 → T01 → **T02 → T03 → T04 → G02** → F03/G03 → F04/G04 → F05/G05 → F06/G06 → F07/G07 → F08/G08 → F09/G09 → F10/G10 → F11/G11 → F12/G12 → F13/G13 → F14/G14 → F15/G15. T01–T04 bu gösterimde F02 görevleridir. F02-T04 → F07-T01 ayrıca açık görev bağıdır: dönüşüm, codebook/makro keşfi ve eğitimden önce repo/zaman split ve kör manifest mühürlenir. F07 mühürü ve kökeni doğrular; yeni veri veya kirlenme varsa T04 kararına dönülür. Önkoşulu olmayan salt okunur araştırma ve bağımsız test tasarımı paralel yürüyebilir; tek checkout'ta tek yazıcı kuralı geçerlidir.

| Açık karar / iş | Sorumlu iş paketi | Karar veya test tetikleyicisi |
|---|---|---|
| Şema, API, iptal/hata, kimlik, Java alt kümesi ve birlikte sürüm | Teknik lider F02-T03 | Sözleşme ve reddedilen durumların bağımsız incelenmesi; eksikse G02 açılmaz |
| Kaynak hakları, repo/zaman split, kör paket ve sızıntı | Teknik lider/veri mühendisi F02-T04, F07 | Kaynak revizyonu/hash ve işlem başına hak, yakın kopya denetimi; sızıntıda sonuç ve etkilenen checkpoint geçersiz, yeni kör paket |
| Build/classpath, eksik tip ve kaynak eşlemesi | Java derleyici mühendisi F05 | Gerçek çok modüllü fixture, bağımsız derleyici ve davranış izleri; eksik bağlama açık ret |
| Sembol, özel head/serving ve tek-token VJP | Model altyapı mühendisi F06 | Permütasyon ve yanıltıcı aday oracle'ı, checkpoint restore, ön kayıtlı tek-token karşı örnek; desteklenmeyen yol açık ret |
| Temsil, güçlü baseline ve ürün modeli | Model mühendisi F03/F08, bağımsız değerlendirme F10 | Aynı veri/hesap, Türkçe, genel kod ve görülmemiş algoritma testleri; 1/4 dar fixture ve depolama sayımları ürün kanıtı değildir |
| Dil semantiği ve dört yetenek | Backend ekipleri F12; bağımsız kalite F14 | 1.322 açık alt gereksinim ve 289 yön resmi kaynak, fixture ve bağımsız davranışla ayrı kapanır; 17 hedef korunur |
| Türkçe yeni algoritma, çoklu dosya ve beslenme | Uygulama mühendisi F09; bağımsız değerlendirme F10/F14 | Gerçek bağımlılıklarla veri, hesaplama, API ve ekranın uçtan uca oracle'ı; alt görev başarısı yeterli değildir |
| Sürüm uyumu, göç ve geri dönüş | Teknik lider F02-T03, derleyici F04-T05, ürün F13-T04, kalite F14-T04 | Semantik/codec/codebook/model/derleyici uyumsuzluğu reddedilir; sürümlü göç, eski okuma, atomik rollback ve geri yükleme tatbikatı gerekir |

Bağımsız test oracle'ları kaynak derleyici/çalıştırma izleri, insan veya bağımsız hazırlanmış davranış beklentileri, metamorfik ve negatif örnekler, derleme, R'siz üretim ve R ile byte sadakatini ayrı değerlendirir. Modelin ürettiği test tek final oracle değildir. F00 [kabul politikası](../contracts/acceptance-policy.json) sabittir; başarısız, iptal, kaynak fallback, retrieval, test ve onarım maliyetleri sayılır. Eşikler sonuç görüldükten sonra gevşetilmez; yetersiz ölçüm inconclusive veya not_run kalır.

# 4 Semantik kapsam ve teknik sözleşmeler

Kategoriler başlangıçta bit alanına sıkıştırılmaz. Önce aşağıdaki gereksinimler tanımlanır; daha sonra sık kullanım ve öğrenilebilirliğe göre opcode/codebook yerleşimi seçilir.

| Alan | Tanımlanacak sözleşme |
|---|---|
| Değerler ve sayılar | Bit genişliği, işaret, overflow, bölüm, arbitrary precision, float/NaN/signed zero, literal türü |
| Metin ve veriler | Encoding, code unit/code point, dizi, liste, map, sıralama, eşitlik, hashing, mutability |
| Tipler | Nominal/yapısal/dinamik tip, generic, variance, union, nullability, dönüşüm, overload |
| İsim ve modüller | Scope, shadowing, import/export, paket, çözümleme, sembol kimliği, yeni bildirim |
| Kontrol ve fonksiyon | Değerlendirme sırası, kısa devre, döngü, recursion, closure/capture, generator, dönüş |
| Nesne modeli | Nesne kimliği, inheritance/composition, interface, dispatch, property/descriptors |
| Bellek ve kaynak | Ownership/borrowing, GC/ARC, alias, pointer, layout/alignment, destructor/finalizer, kaynak kapatma |
| Hata ve etki | Exception/result/panic, cleanup sırası, mutasyon, IO, dış çağrı, callback, reflection |
| Eşzamanlılık | Async/await, thread/task, atomic, cancellation, happens-before, görünürlük |
| Metaprogramlama | Macro, annotation, decorator, code generation, eval/dynamic load, aşama ayrımı |
| Dış sistem ve build | ABI/FFI, runtime/std library, dependency manifest, build script, config ve asset |
| Kaynak araçları | Provenance, trace map, okunabilir görünüm, Git diff/merge, dış kaynak düzenlemesini yeniden alma |

Java değerlendirme sırası profilin parçasıdır; bu ayrıntı ortak “çağrı” işleminde kaybolamaz. [Java 21 ifadeler](https://docs.oracle.com/javase/specs/jls/se21/html/jls-15.html#jls-15.7) Dil profillerinde Rust sürümü ve Go eşzamanlılık kuralları gibi kaynaklar sabitlenir. [Rust Reference](https://doc.rust-lang.org/reference/), [Go Memory Model](https://go.dev/ref/mem)

## Binary paket

Paket; magic/version, semantik profil, codebook, bağımlılık manifesti, program modülleri, sembol/tür tabloları, sabit/metin havuzları ve isteğe bağlı R/trace/debug bölümlerini içerir. Uzunluklar, endian, işaretli kodlama, geniş kimlikler, extension alanları, bütünlük kontrolü, maksimum kaynak tüketimi ve bozuk girdi davranışı belirlenir.

Bilinmeyen opcode çalıştırılmaz. Taşınabilir opaque bölüm korunabilir, fakat düzenlenebilir destek sayılmaz. Boş veya kısmi yazım atomik commit'le ayrılır. Sıkıştırma depolama maliyetini azaltabilir; açılan model bağlamının token tasarrufu sayılmaz.

Dosya sürümü ile işlem/dialect anlamı farklı sürümlenir. Bu ayrım için [MLIR bytecode sürümleme](https://mlir.llvm.org/docs/BytecodeFormat/) incelenir.

## Sembol ve model sözleşmesi

Kalıcı program kimliği, çalışma anındaki aday sırası ve modelin ürettiği token kimliği farklıdır. Eğitim permütasyonları kalıcı projedeki bağlamayı bozmaz. Seçilen sembolün temsilinden öğrenilmiş projeksiyonla sonraki model girdisi oluşturulur; olay kaydında gerçek kimlik, rol, alan türü ve bellek sürümü korunur.

Aday sorgusu isteğe bağlıdır; tekrar kullanılan sembol embedding'i yalnız bütün bağımlılıkları aynıysa geçerlidir. İsim/tür/kapsam/kullanım değişirse ilgili kayıt ve gerekirse KV öneği yenilenir. Yeni kimlik üretimi, duplicate ad, shadowing, overload, aday bulunamaması ve aday sayısının büyümesi ayrı sonuç tipleridir.

Her işlem şeması alan bağımlılıklarını belirtir. Bağımsız alanlar gerçekten bağımsız değilse ayrı paralel başlıklar zorunlu kılınmaz. Büyük modelin kararı, gramerin zorunlu tamamlaması ve opsiyonel küçük taslakçının önerisi ölçümlerde ayrılır.

## Hata ve değişiklik sözleşmesi

Her düzenleme başlangıç revizyonunu taşır; stale revizyona uygulanmaz. Değişiklik bir transaction olarak geçici P'ye uygulanır. Başarısızlıkta aktif P geri alınır; başarısız sürüm ve teşhis inceleme için saklanır.

Trace map, revizyona bağlı çoktan çoğa düğüm–kaynak ilişkisini taşır. Eşlenemeyen hata “bilinmiyor” kalır. Kaynak konumu hatanın kesin nedeni sayılmaz. Derleyici mesajı, mevcut olduğunda girdi/beklenen/gerçek sonuç ve aday düğümler birlikte verilir.

## Gerçek kodun modülleri

Önerilen repo bölümleri: spec, core, codec, profiles, frontends, emitters, runtime, model, data, agent, cli, sdk, service, ui, benchmarks, tests, docs ve experiments. D04'ten sonra gerçek paket sınırları güncellenir.

Temel API sözleşmeleri: importProject, validateProgram, encode/decode, buildContext, proposeEdit, applyTransaction, emitProject, runChecks, mapDiagnostics, rollback ve migrate. Her biri sürümlü giriş/çıkış, hata kodu, kaynak sınırı ve iptal davranışı tanımlar.

Yerel uygulama deposu önce /Users/caglarkc/Desktop/GitHub altında aranır ve remote doğrulanır. Yoksa yalnız burada oluşturulur veya indirilir. Sohbet klasöründe repo kopyası kurulmaz. Mevcut checkout varsayılandır; istenmemiş worktree açılmaz. Bağımlılık ve build çıktıları ana projede tutulur; iş sonunda yalnız o işin gereksiz süreç ve yeniden üretilebilir geçici çıktıları temizlenir.


# 5 Sıfırdan tamamlanmaya iş paketleri

Her fazın kapısı, sonraki fazın giriş koşuludur. Aynı faz içindeki işler belirtilen sırada yürütülür; bağımsız işler teknik liderin bağımlılık denetimiyle paralelleştirilebilir. Bir faz yalnız çalışma yapıldığı için değil kanıt dosyasıyla kapanır. Aşağıdaki listeler iş kapsamını gösterir; güncel görev ve kapı durumları tracker ve STATUS kayıtlarındadır.

## F00 Kapsam ve başarı sözleşmesi

Sorumlu rol: Ürün sorumlusu. Önkoşul: Yok. Başlangıçta kapsam, ticari başarı ölçütü ve ürünün nerede çalışacağı belirlenir. Bölüm 7 ve F00 kabul sözleşmesi ölçüm öncesi kilitli eşikleri gösterir.

- [ ] **F00-T01 Hedef kullanım ve kapsamı sabitle.** Çıktı: requirements.json; 17 dil ve platform sürüm matrisi. Kabul: Beslenme özelliği dahil mevcut proje ve sıfırdan algoritma senaryoları kapsamda.
- [ ] **F00-T02 Başarı eşikleri ve deney bütçesini kilitle.** Çıktı: acceptance-policy.json; bütçe ve durdurma sınırları. Kabul: Eşikler ölçümden önce sürümlenmiş.
- [ ] **F00-T03 Veri ve teslim haklarını belirle.** Çıktı: data-policy.json; model ve kod lisans envanteri. Kabul: Kullanılacak veri ve yayımlanacak ağırlıkların koşulları kayıtlı.
- [ ] **F00-T04 Mevcut durum ve risk kaydını aç.** Çıktı: risk-register.json; karar kaydı. Kabul: Tüm uygulama işleri planlandı; hiçbir prototip testi yapılmış sayılmıyor.

**Geçiş:** G00: Gereksinim, destek matrisi, değerlendirme ve bütçe sözleşmeleri sürümlü.

**Başarısızlık yolu:** Kapsam belirsizse yalnız bağımsız araştırma devam eder; eğitim harcaması ve dilin geri dönüşü pahalı kararları başlamaz.

## F01 Araştırma ve ayırt edici deneyler

Sorumlu rol: Dil ve model araştırmacısı. Önkoşul: F00. Kaynak okumaları küçük çalışan deneylerle tamamlanır. Depolama küçülmesi, öğrenilebilirlik ve serving hızı ayrı ölçülür. Küçük veri üzerinde başarısız gösterim pahalı eğitime taşınmaz.

- [ ] **F01-T01 Temsil ve tokenizer adaylarını araştır.** Çıktı: D01 D02 karar dosyaları; minimal kodlama deneyleri. Kabul: BPE 16 bit ve koşullu alanlar aynı program üzerinde karşılaştırılmış.
- [ ] **F01-T02 Derleyici ve kaynak koruma seçeneklerini dene.** Çıktı: D03 D04 karar dosyaları; parser spike. Kabul: Tip çözümü ve kaynak koruma gerçek Java örnekleriyle incelenmiş.
- [ ] **F01-T03 Temel model ve servis yolunu seç.** Çıktı: D05 D06 karar dosyaları; bellek ve gecikme ölçümü. Kabul: Lisans Türkçe kodlama ve özel başlık desteği karşılaştırılmış.
- [ ] **F01-T04 17 dil semantik envanterini çıkar.** Çıktı: capability-matrix.json; resmi kaynak bağlantıları. Kabul: Her gereksinim çekirdek profil runtime veya açık eksik olarak sınıflanmış.
- [ ] **F01-T05 GPU ve veri maliyetini ölç.** Çıktı: budget-model.json; kısa donanım deneyi. Kabul: Gerçek ölçüm ve tarihli fiyatla eğitim senaryoları hesaplanmış.

**Geçiş:** G01: D01–D12 için kanıt, adaylar ve geçerli karar veya ayırt edici sonraki deney var.

**Başarısızlık yolu:** Kanıt yetersizse küçük deney tasarla. Tek modeldeki başarısızlığı tüm fikrin imkânsızlığı sayma; ortak semantik çekirdeği değiştirmeden alternatif gösterimi sına.

## F02 Plan revizyonu ve mimari dondurma

Sorumlu rol: Teknik lider. Önkoşul: F01. Araştırma sonucu bu planın teknoloji, bağımlılık, süre ve bütçe bölümlerini değiştirir. Sadece takvim değil test oracle'ları ve migration etkileri de revize edilir.

- [ ] **F02-T01 Karar kayıtlarını sonuçlandır.** Çıktı: ADR D01–D12; araştırma kanıtları. Kabul: Her seçimin reddedilen alternatifi ve geri dönüş tetikleyicisi var.
- [ ] **F02-T02 İş paketlerini ve takvimi revize et.** Çıktı: plan-v1.1; güncel bağımlılık grafiği. Kabul: Belirsiz uygulama ayrıntıları iş paketi sahibine atanmış.
- [ ] **F02-T03 Şema API ve hata sözleşmelerini dondur.** Çıktı: schema-v0.1; contracts; profile-java21. Kabul: Model dil codebook ve derleyici sürümleri birlikte tanımlı.
- [ ] **F02-T04 Test verisi bölümlerini kilitle.** Çıktı: dataset-split-manifest; kör test manifesti. Kabul: Repo ve zaman bazlı sızıntı denetimi tamam.

**Geçiş:** G02: Plan 1.1, şema 0.1, deney protokolü ve minimum Java profilinin sınırları tutarlı.

**Başarısızlık yolu:** Eksik tasarım arayüzü varsa ilgili ADR'ye dön. Sonradan anlamı değiştiren opcode aynı sürümle yayımlanmaz.

## F03 Depo ve ölçüm altyapısı

Sorumlu rol: Platform mühendisi. Önkoşul: F02. Kaynak denetimi, tek komutla test ve maliyet kaydı ilk gerçek altyapıdır. Araçların arayüzü sahte cevaplarla değil küçük gerçek Java projeleriyle uçtan uca çalışır.

- [ ] **F03-T01 Mevcut depoyu ve checkout'u doğrula.** Çıktı: güncel remote, ana dizin ve tek checkout kanıtı. Kabul: Mevcut repo doğrulanır; hazırlık tekrarı veya gereksiz ikinci kopya yapılmaz.
- [ ] **F03-T02 Tekrarlanabilir geliştirme ortamını kur.** Çıktı: lockfiles; container tanımları; CI. Kabul: Temiz ortamda build ve test komutları çalışıyor.
- [ ] **F03-T03 Deney kayıt ve maliyet ölçümünü yaz.** Çıktı: run-manifest; profiler; metrics schema. Kabul: Başarısız denemeler ve tüm model bileşenleri ölçülüyor.
- [ ] **F03-T04 Güçlü Java referans ajanını kur.** Çıktı: baseline-diff; baseline-LST; hızlandırma seçenekleri. Kabul: Aynı araç bütçesi ve bilgiyle gerçek görev çalıştırıyor.

**Geçiş:** G03: Temiz ortamda baseline ve ölçüm raporu tekrar üretilebiliyor.

**Başarısızlık yolu:** Baseline zayıfsa ürün lehine sonuç çıkarma. Ölçüm bozuksa eğitim değil profiler ve harness düzeltilir.

## F04 Ortak dil ve binary çekirdeği

Sorumlu rol: Derleyici mühendisi. Önkoşul: F03. Model olmadan program oluşturma, doğrulama, yürütme, serileştirme ve düzenleme çalıştırılır. Küçük referans interpreter yalnız tanımlı çekirdeğin oracle'ıdır; Java'nın tamamını taklit ettiği iddia edilmez.

- [ ] **F04-T01 Tipli program grafiğini ve doğrulayıcıyı yaz.** Çıktı: core program type effect symbol modülleri. Kabul: Yapı tür kapsam ve referans hataları ayrıştırılmış.
- [ ] **F04-T02 Referans yürütücüyü yaz.** Çıktı: çekirdek interpreter; gözlenebilir olay izi. Kabul: Temel aritmetik kontrol veri ve yan etki örnekleri çalışıyor.
- [ ] **F04-T03 Binary kodlayıcı ve çözücüyü yaz.** Çıktı: encode decode inspect; sürüm başlığı. Kabul: Decode encode eşdeğerliği ve bozuk girdi sınırları geçiyor.
- [ ] **F04-T04 İşlemsel değişiklik ve geri almayı yaz.** Çıktı: edit apply diff snapshot rollback. Kabul: Kısmi hata aktif programı bozmuyor; stale revision reddediliyor.
- [ ] **F04-T05 Kimlik sürüm ve göç araçlarını yaz.** Çıktı: codebook registry; migrate; manifest. Kabul: Eski sürüm okuma ve geri dönüş testleri geçiyor.

**Geçiş:** G04: Dondurulmuş çekirdek uygunluk testleri, codec roundtrip ve transaction testleri geçiyor.

**Başarısızlık yolu:** Semantik kayıpta çekirdek/profile düzelt; bozuk formatta parser sınırları ve migration düzelt. Veri üretimi bu kapı geçmeden açılmaz.

## F05 Java içeri alma ve kaynak üretimi

Sorumlu rol: Java derleyici mühendisi. Önkoşul: F04. Java 21 ilk profildir. Küçük fonksiyonlardan gerçek çok modüllü projelere ilerlenir; Maven/Gradle, classpath, generated source ve annotation işlemcileri kapsama göre açıkça işlenir.

- [ ] **F05-T01 Java proje ve build çözümleyicisini yaz.** Çıktı: importer; dependency graph; build adapter. Kabul: Classpath türler annotation build ayarları görünür.
- [ ] **F05-T02 Java profilini ve deterministik üreticiyi yaz.** Çıktı: java21 profile; emitter; runtime adapters. Kabul: Desteklenen program P üzerinden derlenebilir Java oluyor.
- [ ] **F05-T03 Kaynak kökeni ve izleme eşlemesini yaz.** Çıktı: provenance R; trace map. Kabul: R olmadan üretim ve değişikliksiz bayt eşitliği ayrı geçiyor.
- [ ] **F05-T04 Dış bağımlılık ve opaque denetimini yaz.** Çıktı: capability checker; effect contracts. Kabul: Bilinmeyen etkiler destekleniyor diye kabul edilmiyor.
- [ ] **F05-T05 Java dönüşüm kapısını çalıştır.** Çıktı: G05 raporu; küçültülmüş karşı örnekler. Kabul: Dondurulmuş uygunluk paketinde bilinen semantik uyumsuzluk yok.

**Geçiş:** G05: Destek paketinde importer→P→Java davranışı, R olmadan üretim ve değişikliksiz bayt eşitliği ayrı ayrı geçiyor.

**Başarısızlık yolu:** Dönüştürücü hatasını modele telafi ettirme. Hatalı örnek küçültülür; desteklenmeyen yapı işaretlenir; gerekiyorsa frontend değişir.

## F06 Bağlam ve model olay protokolü

Sorumlu rol: Model altyapı mühendisi. Önkoşul: F05. Girdi ve çıktı protokolü aynı şemayı kullanır. İşlem, referans ve metin modları açık ayrılır. Model iskeleti henüz iyi kod yazmasa bile adapter veri akışı sahte kimliklere dayanmadan test edilir.

- [ ] **F06-T01 Yapısal girdi paketleyicisini yaz.** Çıktı: context builder; schema roles; serializer. Kabul: Model gövdeleri yapısal biçimde okuyor.
- [ ] **F06-T02 Dinamik sembol adayları ve pointer yolunu yaz.** Çıktı: symbol encoder; candidate mask; reference embedding. Kabul: Kimlik sırası değişse de gerçek sembol bağlaması korunuyor.
- [ ] **F06-T03 Bağımlı önbellek ve KV yenilemeyi yaz.** Çıktı: cache versioning; invalidation graph. Kabul: İsim tür kapsam ve kullanım değişimleri stale veri bırakmıyor.
- [ ] **F06-T04 Düzenleme durum makinesi ve araç protokolünü yaz.** Çıktı: action decoder; mode transitions; transaction API. Kabul: İşlem referans ve literal modları koşullu ve sürümlü.
- [ ] **F06-T05 Tanı geri bildirimini yaz.** Çıktı: diagnostic mapper; failed revision archive. Kabul: Rollback sonrası hata yanlış program düğümüne bağlanmıyor.

**Geçiş:** G06: Permütasyon, scope, büyük aday tablosu, eski sürüm ve rollback tanıları geçiyor.

**Başarısızlık yolu:** Pointer yetersizse aday açıklamalarını genişlet, retrieval'i düzelt veya açık referans üretimini kontrol kolu yap. Sadece tip maskesine güvenilmez.

## F07 Eğitim ve değerlendirme verisi

Sorumlu rol: Veri mühendisi. Önkoşul: G06 ve F02-T04 mühürlü split. Önce/sonra programlar, doğal dil istekleri ve doğrulama kanıtları birlikte saklanır. Eğitim ve test ayrımı dönüşüm ve makro keşfinden önce yapılır.

- [ ] **F07-T01 Lisanslı kaynak ve değişiklik çiftlerini hazırla.** Çıktı: corpus registry; provenance. Kabul: Kaynak lisansı ve bütünlük denetimleri tamam.
- [ ] **F07-T02 Derlenen ortak dil eşlerini üret.** Çıktı: Java P önce sonra Türkçe istek dataset. Kabul: Dönüştürücü hataları eğitim verisine girmiyor.
- [ ] **F07-T03 Türkçe ve yeni özellik veri kümesini hazırla.** Çıktı: insan yazımı istekler; karşıt anlam çiftleri. Kabul: Olumsuzlama sınır değer ve isim belirsizlikleri kapsanıyor.
- [ ] **F07-T04 Kimlik permütasyonu ve olumsuz örnekleri üret.** Çıktı: augmentation pipeline; negative records. Kabul: Doğru referanslar dönüşüm boyunca korunuyor.
- [ ] **F07-T05 Kör görev paketlerini ayır.** Çıktı: 96 pilot görev; mühürlü final paket. Kabul: Yakın kopya makro ve şablon sızıntısı denetlenmiş.

**Geçiş:** G07: Veri kökeni ve lisansı belli; dönüşüm kontrolü geçmiş; görev ve repo sızıntısı denetlenmiş.

**Başarısızlık yolu:** Bozuk veri karantinaya alınır, etkilenmiş checkpoint geçersizleşir. Yetersiz gerçek özellik verisi sentetik görevle tamamlanabilir; sonuçlar ayrı raporlanır.

## F08 Model uyarlama ve kodlama karşılaştırması

Sorumlu rol: Model mühendisi. Önkoşul: F07. Aynı temel modelin farklı gösterimleri adil karşılaştırılır. Yeni embedding, pointer ve output katmanlarının kaydedilip geri yüklenmesi ilk günden sınanır. QLoRA gibi yöntemler yeni katmanları otomatik eğitiyor varsayılmaz.

- [ ] **F08-T01 BPE yapısal kontrol modelini eğit.** Çıktı: control checkpoint. Kabul: Türkçe istek ve ortak yapı eşlemesi çalışıyor.
- [ ] **F08-T02 16 bit doğrudan token adayını eğit.** Çıktı: atomic checkpoint; embedding output weights. Kabul: Yeni tokenlar girdi ve çıktıda gerçekten eğitiliyor.
- [ ] **F08-T03 Koşullu alan ve pointer adayını eğit.** Çıktı: factorized checkpoint. Kabul: Alan bağımlılıkları ve referans geri beslemesi korunuyor.
- [ ] **F08-T04 Dondurulmuş gövde ve adapter seçeneklerini karşılaştır.** Çıktı: ablation report; learning curves. Kabul: Eşit veri ve eşit hesap karşılaştırmaları ayrı raporlu.
- [ ] **F08-T05 Genel yetenek ve kayıt kurtarmayı denetle.** Çıktı: checkpoint restore; Turkish code regression report. Kabul: Kaydet yükle aynı şema ile çalışıyor; unutma ölçülmüş.

**Geçiş:** G08: Görülmemiş yapısal görevleri yapan ve Türkçe/genel kod yeteneği kabul sınırında kalan en az bir aday var.

**Başarısızlık yolu:** Sıra: yeni katman eğitimi → adapter → sınırlı katman açma → veri/temsil revizyonu. Tam eğitim veya daha büyük GPU yalnız öğrenme eğrisi gerekçe verirse.

## F09 Çalışan Java prototipi

Sorumlu rol: Uygulama mühendisi. Önkoşul: F08. Çalışan prototip, normal Türkçe istekten derlenen ve test edilen proje değişikliğine ulaşır. Özel dil dışında kalan config, SQL, asset ve test dosyaları da manifestte izlenir; bunlar 17 dil desteği diye sayılmaz.

- [ ] **F09-T01 Türkçe istekten değişikliğe döngüyü bağla.** Çıktı: CLI/API end-to-end pipeline. Kabul: İncele planla düzenle üret derle test et zinciri gerçek çalışıyor.
- [ ] **F09-T02 Parçalı özellik planı ve bağlam güncellemesini yaz.** Çıktı: feature DAG; incremental state. Kabul: Alt görevler tamamlandıkça sonraki adım yeni P sürümünü kullanıyor.
- [ ] **F09-T03 Beslenme takibi referans senaryosunu uygula.** Çıktı: gerçek fixture uygulama değişikliği. Kabul: Veri kayıt hesaplama API ve ekran entegrasyonu birlikte çalışıyor.
- [ ] **F09-T04 Sınırlı onarım ve fallback yürütücüsünü yaz.** Çıktı: repair policy; fallback ledger. Kabul: Sınır aşılınca duruyor; başarısız deneme maliyeti kaybolmuyor.
- [ ] **F09-T05 İnsan inceleme ve dışa aktarmayı bağla.** Çıktı: readable diff; export bundle. Kabul: Binary değişiklik anlaşılır kaynak farkıyla incelenebiliyor.

**Geçiş:** G09: Beslenme senaryosu ve yeni algoritma senaryosu gerçek bağımlılıklarla uçtan uca geçiyor.

**Başarısızlık yolu:** Alt görev bozulursa ilgili transaction geri alınır. Alt görevler tek başına geçse de bütün özellik geçmiyorsa entegrasyon planı düzeltilir.

## F10 Pilot değerlendirme ve plan revizyonu

Sorumlu rol: Bağımsız değerlendirme mühendisi. Önkoşul: F09. 96 görev, adayları elemek ve hata türlerini görmek içindir. Başarı ile maliyet beraber değerlendirilir; yalnız başarılı görevlerin ortalama süresi üzerinden sonuç verilmez.

- [ ] **F10-T01 96 görevlik pilotu tüm gerekli kollarda çalıştır.** Çıktı: pilot run set. Kabul: Yerel çapraz dosya ve yeni algoritma görevleri dengeli.
- [ ] **F10-T02 Hata ve maliyet katkılarını ayır.** Çıktı: error taxonomy; profiler attribution. Kabul: Dönüştürücü model retrieval ve runtime sorunları ayrılmış.
- [ ] **F10-T03 İyileştirme deneylerini tek değişkenle yap.** Çıktı: revision experiments; paired reports. Kabul: Kör final veri ayar için kullanılmıyor.
- [ ] **F10-T04 Başarı koşullarını bağımsız doğrula.** Çıktı: G10 karar raporu; plan-v1.2. Kabul: Geç devam et düzelt veya yaklaşım değiştir kararı kanıtlı.
- [ ] **F10-T05 Temsili stres ve final örneklem boyutunu belirle.** Çıktı: power analysis; confirmation protocol. Kabul: Pilot tek başına doğruluk eşdeğerliği ilan etmiyor.

**Geçiş:** G10: Plan 1.2 ve açık go/no-go kararı; doğruluk ve ekonomik koşullar bağımsız ölçümle desteklenmiş.

**Başarısızlık yolu:** Hata sınıfına göre F04/F05/F06/F07/F08'e dön. Token az fakat GPU pahalıysa serving/başlık; hız var fakat doğruluk düşükse veri/bağlama; hiç avantaj yoksa iddiayı daraltmak yerine hedefi yeniden değerlendirme kararı.

## F11 Verimlilik ve dayanıklılık iyileştirmeleri

Sorumlu rol: Çıkarım ve derleyici mühendisi. Önkoşul: F10. Yalnız profilde görülen darboğazlar optimize edilir. Spekülasyon ve öğrenilen makrolar ayrı açılıp kapatılabilir; ilk prototipin çalışması bunlara bağlanmaz.

- [ ] **F11-T01 Kazanan temsilin gerçek darboğazını gider.** Çıktı: optimized backend; profiler diff. Kabul: Kazanç başlık boyutu yerine uçtan uca ölçülüyor.
- [ ] **F11-T02 İsteğe bağlı spekülatif taslakçıyı değerlendir.** Çıktı: draft verifier; on/off comparison. Kabul: Dağılım kabulü semantik test yerine geçmiyor.
- [ ] **F11-T03 Soyutlama sözlüğünü sınırlı deneyle genişlet.** Çıktı: versioned macro library. Kabul: Yeni bileşim başarısı korunuyor; test verisinden öğrenme yok.
- [ ] **F11-T04 Büyük proje ve uzun görev dayanıklılığını artır.** Çıktı: long-context retrieval; restart recovery. Kabul: Kesinti kaynak büyümesi ve retry bütçeleri yönetiliyor.

**Geçiş:** G11: İyileştirme, başarımı koruyarak toplam görev maliyetine yarar sağlıyor; kapalı kontrol koluna göre regresyon yok.

**Başarısızlık yolu:** Kabul oranı düşük veya başlatma maliyeti yüksek optimizasyon kapatılır. Çalışan sade yol korunur; tüm mimari gereksiz yeniden yazılmaz.

## F12 Çoklu dil ve runtime genişlemesi

Sorumlu rol: Backend ekipleri. Önkoşul: F11. 17 dil genişlemesi bağımsız dil paketleriyle yapılır. Aşağıdaki dalga sırası varsayılandır; Java→Python/Rust aktarım sonucu sonraki dalgayı değiştirebilir. Dil ekipleri ancak ortak şema istikrarlıysa paralel çalışır.

- [ ] **F12-T01 Python Rust TypeScript JavaScript dalgasını tamamla.** Çıktı: dil profilleri; importer emitter runtime; G12 raporları. Kabul: Her dilin ayrı dönüşüm düzenleme ve taşınabilir çekirdek kapısı geçiyor.
- [ ] **F12-T02 C# Kotlin Swift Go Dart dalgasını tamamla.** Çıktı: dil profilleri; build SDK adapters. Kabul: Dil sürümü platform ve framework kapsamı açık.
- [ ] **F12-T03 C C++ ve Assembly dalgasını tamamla.** Çıktı: ABI memory layout native backends. Kabul: Belirlenen ISA ABI OS ve tanımlı davranış testleri geçiyor.
- [ ] **F12-T04 PHP Ruby Lua ve R dalgasını tamamla.** Çıktı: dynamic profiles; runtimes; build adapters. Kabul: Dinamik semantik ve özel sayı metin davranışı sınanmış.
- [ ] **F12-T05 Çapraz dil çiftlerini ve runtime maliyetini doğrula.** Çıktı: 17 dil matrisi; pairwise conformance report. Kabul: Aynı kaynak profilinden izin verilen geçişler açık ve testli.
- [ ] **F12-T06 Çok dilli modeli yeniden eğit ve doğrula.** Çıktı: multilingual checkpoints; transfer ablations. Kabul: Java kazanımı diğer diller eklenince kaybolmuyor.

**Geçiş:** G12: 17 hedefin taahhüt edilen profil, dönüşüm, düzenleme, build ve runtime testleri geçiyor; aktarım tablosu eksiksiz.

**Başarısızlık yolu:** Bir backend sorunluysa diğerlerinin sürümü korunur; o dil tamamlandı sayılmaz. Runtime maliyeti aşıyorsa native lowering veya kapsam kararı; sessiz semantik değişim yok.

## F13 Ürünleştirme ve beta

Sorumlu rol: Ürün ve platform ekipleri. Önkoşul: F12. Kararlı kullanıcı akışı, kurulum, okunabilir değişiklik incelemesi, Git, iptal/devam, dış kaynakla çalışma ve destek bilgisi ürünün parçasıdır. Java demo ekranı tam ürün yerine geçmez.

- [ ] **F13-T01 CLI SDK API ve inceleme arayüzünü tamamla.** Çıktı: kurulum paketleri; stable API; review UI. Kabul: İçe al istek ver incele dışa aktar akışı tamam.
- [ ] **F13-T02 Git insan düzenlemesi ve birleştirmeyi tamamla.** Çıktı: canonical diff; merge; reimport. Kabul: Çakışma sessiz veri kaybına dönüşmüyor.
- [ ] **F13-T03 İzolasyon erişim ve dağıtım seçeneklerini tamamla.** Çıktı: sandbox; local service; hosted profile if scoped. Kabul: Üretilen kod gerçek kullanıcı sırlarına erişmeden sınanıyor.
- [ ] **F13-T04 Sürüm uyumu yükseltme ve kurtarmayı tamamla.** Çıktı: compatibility matrix; migrator; backups. Kabul: Eski proje ve model paketiyle geri dönüş çalışıyor.
- [ ] **F13-T05 Gerçek kullanıcı beta ve destek belgelerini tamamla.** Çıktı: beta evidence; tutorials; troubleshooting. Kabul: Yeni kullanıcı temiz makinede örnek projeyi bitiriyor.

**Geçiş:** G13: Temiz makinede bağımsız kullanıcı kurulum ve özellik teslimini tamamlıyor; beta kritik sorunları kapanmış.

**Başarısızlık yolu:** UI sorununda CLI çalışabilir ama UI işi kapanmaz. Servis uyumsuzluğunda yerel çalışma yolu; veri formatı hatasında migrate/rollback tatbikatına dön.

## F14 Kapsamlı sürüm doğrulaması

Sorumlu rol: Bağımsız kalite ve güvenilirlik ekibi. Önkoşul: F13. Modeli veya converter'ı geliştiren kişiden bağımsız değerlendirme yapılır. Sonuçlar tam sürüm adayıyla, final veri üzerinde ve gerçek donanımda ölçülür.

- [ ] **F14-T01 Mühürlü final benchmarkını çalıştır.** Çıktı: independent benchmark report. Kabul: Önceden kilitli başarı ve maliyet koşulları sağlanmış.
- [ ] **F14-T02 17 dil uygunluk ve ürün entegrasyonunu çalıştır.** Çıktı: release conformance matrix. Kabul: Taahhüt edilen her dil ve özellik testli.
- [ ] **F14-T03 Hata enjeksiyonu güvenlik ve yük testlerini çalıştır.** Çıktı: failure injection; fuzz; soak; security reports. Kabul: Veri kaybı çapraz proje sızıntısı ve bozulma engellenmiş.
- [ ] **F14-T04 Kurulum yükseltme geri dönüş tatbikatını yap.** Çıktı: clean install; migration; rollback report. Kabul: Model codebook derleyici uyumsuzluğu güvenli ele alınıyor.
- [ ] **F14-T05 Sürüm adayını ve kanıt paketini kilitle.** Çıktı: signed RC artifacts; SBOM; model data cards. Kabul: Ürün paketleri ve test raporları aynı commit sürümünü gösteriyor.

**Geçiş:** G14: Zorunlu test ve kabul koşulları aynı RC commit/model/şema üzerinde geçiyor; kritik/yüksek öncelikli açık yok.

**Başarısızlık yolu:** Düzeltme sonrası etkilenen testler ve zorunlu release smoke tekrar edilir. Final benchmarkı ayar için kullanıldıysa yeni kör paket açılır; eşikler sonuç görüldükten sonra gevşetilmez.

## F15 Yayın tamamlanma ve bakım devri

Sorumlu rol: Ürün sorumlusu ve sürüm mühendisi. Önkoşul: F14. Kademeli yayın, gözlem ve geri dönüş tatbikatı son teknik adımdır. Ardından destek, veri saklama, sürüm uyumu ve bakım sorumlulukları devredilir.

- [ ] **F15-T01 Kademeli yayını gerçekleştir.** Çıktı: release manifest; canary evidence. Kabul: Kayıtlı durdurma eşikleri aşılmamış.
- [ ] **F15-T02 Gözlem penceresini ve geri dönüşü doğrula.** Çıktı: release observation report. Kabul: Kritik olay yok veya düzeltilip ilgili kapılar tekrar geçmiş.
- [ ] **F15-T03 Nihai tamamlanma denetimini yap.** Çıktı: completion checklist; 17 dil support manifest. Kabul: Eksikler gizlenmeden sözleşmedeki tüm zorunlu maddeler kapanmış.
- [ ] **F15-T04 Bakım sürüm ve araştırma devrini yap.** Çıktı: runbooks; ownership; maintenance backlog. Kabul: Gelecek şema model ve derleyici değişimleri için süreç hazır.

**Geçiş:** G15: Tamamlanma kontrol listesinin bütün zorunlu maddeleri kanıtla kapalı.

**Başarısızlık yolu:** Canary'de eşik aşılırsa önceki model+codebook+compiler paketi birlikte geri alınır. Kapsam tamam değilse ürün alfa/beta veya kısmi sürüm olarak kalır.



# 6 Prototipte beslenme takibi senaryosu

İlk fixture, gerçek derlenen küçük bir spor uygulamasıdır. Mevcut kullanıcı, egzersiz ve günlük kayıt akışı vardır. Uygulamanın UI/framework seçimi F00'da belirlenir; Java backend kullanılması mevcut kullanıcının uygulamasının Java olduğu varsayımı değildir.

İstek: “Beslenme takibi ekle; kullanıcı öğün kaydedebilsin, günlük toplamı ve hedefini görebilsin; mevcut egzersiz takibi bozulmasın.”

İlk çalıştırmadan önce bağımsız kabul tanımı hazırlanır: öğün adı/zamanı, miktar ve birim, enerji ve makro besin değerleri, ekleme/düzeltme/silme, gün toplamı, kullanıcıya ait kayıtlar ve günlük hedef. Hesaplama/yuvarlama, gün sınırı ve saat dilimi açık seçilir. İlk fixture kullanıcı girdisiyle çalışabilir; harici gıda kataloğu ayrı entegrasyon olarak kapsamlandırılır. Otomatik sağlık önerisi bu takibin zorunlu parçası değildir.

Modelin takip edeceği alt görevler:

1. Kullanıcı, veri saklama, navigation ve mevcut test noktalarını bul.
2. Gereksinimi veri modeli, hesaplama, API, UI ve test işlerine ayır; bağımlılıklarını kur.
3. Yeni modül ve alanları ortak dilde tanımla; veri göçünü ayrı sürümlü değişiklik olarak ekle.
4. Öğün işlemleri ve günlük toplama algoritmasını üret.
5. API/doğrulama ve mevcut kimlik bağlamıyla entegrasyonu ekle.
6. UI ve navigasyonu projenin gerçek framework'üne bağla.
7. Birim, entegrasyon ve uçtan uca kabul testlerini çalıştır.
8. Kaynak farkı, migration, test kanıtı ve geri dönüş paketini teslim et.

Kontroller: farklı kullanıcıya ait kayda erişememe, negatif miktar reddi, ondalık yuvarlama, birim dönüşümü, gece yarısı/saat dilimi, düzenleme sonrası toplam, silme, aynı isteğin iki kez gelmesi, ağ kesintisi, eski verinin migration'ı, boş günlük görünümü ve egzersiz regresyonu. Dış API gerekiyorsa fixture üzerinde deterministik test ve ayrıca izole gerçek entegrasyon testi yapılır; yalnız mock başarı sayılmaz.

Bu senaryo tek başına yeterli değildir. İkinci görev sıfırdan bir algoritma, üçüncüsü birden çok dosyada API değişikliği olmalıdır. Bunların özellikleri eğitim şablonlarıyla aynı tutulmaz.

# 7 Ölçüm ve geçiş eşikleri

F00 kabul sözleşmesi aşağıdaki zorunlu eşikleri ölçüm öncesinde kilitledi; bunlar kazanım tahmini veya test sonucu değildir. Ayrıntı ve çelişki durumunda [sözleşme](../contracts/acceptance-policy.json) esastır.

## Karşılaştırma kolları

- A: Güçlü Java metin/diff ajanı.
- B: Aynı bağlam ve araçlarla Java LST üzerinde yapısal ajan.
- C: Ortak programın BPE yapısal gösterimi.
- D: Aynı semantiğin doğrudan 16 bit token gösterimi.
- E: Aynı semantiğin koşullu alan ve dinamik pointer gösterimi.

Karşılaştırılabilir tüm kollarda aynı retrieval, test/onarım bütçesi ve uygun çıkarım hızlandırmaları kullanılır. PLD/gramer kısıtlaması ve spekülatif üretim etkileri açık/kapalı deneylerle ayrılır. B'de bulunmayan araç yetenekleri E'ye özel verilerek temsil üstünlüğü ilan edilmez. Aynı eğitim örnekleriyle ve ayrıca eşit eğitim hesaplamasıyla iki ayrı karşılaştırma yapılır.

AST tabanlı araçların zaten yarar sağlayabildiğini gösteren [CODESTRUCT](https://arxiv.org/abs/2604.05407), güçlü baseline gereksiniminin dayanağıdır; bu projeye hazır kazanç yüzdesi sağlamaz. Mevcut modelin farklı byte temsiline uyarlanmasını gösteren [Bolmo](https://arxiv.org/abs/2512.15586), uyarlamanın araştırılabilir olduğunu destekler; bizim dilin eğitim bütçesini belirlemez.

## Ölçüm defteri

Her koşu; görev/repo/veri sürümü, model ve adapter özeti, codebook/profil, compiler/runtime, donanım, precision, batching, cache durumu, seed, başlangıç/bitiş, denemeler, fallback, bütün test sonuçları ve artefakt özetlerini saklar.

Ayrı ölçülecekler: geleneksel tokenlar; kod olayları; modelin işlediği konumlar; alan başlıklarının tahminleri; pointer adayları; büyük/küçük model çağrıları; taslak ve reddedilen üretim; prefill/decode; CPU zamanı; GPU-saniye; tepe bellek; getirme; dönüştürme; test ve onarım; uçtan uca süre. Küçük modelin ürettiği alanlar gizlenmez.

Farklı gösterimlerde “bir token” aynı bilgi miktarı değildir. Bu yüzden token/olay azalması ayrıca raporlanır; hesap tasarrufunun birincil ölçütü gerçek GPU ve süre olur. Tek bir çok alanlı çıktıya “bir token” deyip diğer tahminleri görünmez yapmak yasaktır.

Başarı başına maliyet = tüm başarılı ve başarısız görev denemelerinin toplam maliyeti / bağımsız kabul edilen görev sayısı. Başarı yoksa oran hesaplanabilir başarılı sonuç olarak raporlanmaz.

Aynı şekilde toplam GPU-saniye ve toplam görev süresi başarı sayısına bölünür. İptal/timeout ve ürünün kaynak fallback denemeleri saf P paydasına girmeyen maliyet olarak kaydedilir; A/B kaynak tabanlı amaçlanan yolları kendi bağımsız başarılarıyla sayılır. Tamamlanan görevlerin medyan/p95 süresi ayrıca gösterilir; başarısız görevler silinerek sistem hızlandırılmış gibi gösterilmez.

## Başlangıç kabul politikası

| Ölçüt | Başlangıç hedefi |
|---|---|
| Deterministik uygunluk | Dondurulmuş zorunlu codec/semantik/migration paketinde yüzde 100 geçiş; açık veri kaybı veya bilinen sessiz semantik bozulma yok |
| Görev doğruluğu | En güçlü adil baseline'a göre başarı farkının yüzde 95 güven aralığı alt sınırı eksi 2 yüzde puandan düşük değil |
| Mutlak ürün başarısı | Atanmış tüm görevlerin en az %80'i bağımsız kabul edilen saf P başarısıdır; iptal, timeout, başarısızlık ve kaynak fallback başarı değildir |
| GPU maliyeti | Başarı başına GPU-saniye oranının yüzde 95 üst güven sınırı 0,85 veya altında |
| Teslim süresi | Başarı başına toplam uçtan uca süre oranının yüzde 95 üst güven sınırı 0,85 veya altında |
| Kuyruk gecikmesi | Tamamlanan görevlerin p95 süresi baseline'a göre yüzde 5'ten fazla kötüleşmiyor; her kol için timeout oranı atanmış görevlerin en fazla %5'i |
| Token hedefi | Geleneksel token ve yeni gösterim olaylarının hesabı eksiksiz; temsil kaynaklı azalma input/output ve alan tahminleriyle açık. Sayılabilir ortak konum metriğinde başlangıç hedefi yüzde 20 azalma; tek başına go kararı verdirmez |
| Türkçe ve genel kodlama | Önceden ayrılmış regresyon paketinde aynı noninferiority politikası; yeni algoritma ve olumsuzlama testleri zorunlu |
| Tam ürün | 17 taahhüt profili ve bütün zorunlu ürün kabul testleri geçmiş; açık kritik veya yüksek öncelikli hata yok |

Eşikler kapsam ve donanım için aşırı katı/gevşek bulunursa ölçüm öncesi gerekçeli değişir. Sonuç görüldükten sonra kazanımı ilan etmek için değiştirilmez. Süre ve maliyet hedeflerinden biri sağlanmıyorsa “daha az token ve daha hızlı ürün” hedefi tamamlanmış sayılmaz.

96 pilot görevi başlangıçta 32 yerel davranış değişikliği, 32 dosyalar arası özellik/API değişikliği, 32 yeni algoritma/modül olarak ayrılır. Kapsam, repo ve zorluk dağılımı kilitlenir. Final örneklem boyutu pilot varyansı, hedef fark, repo içi korelasyon ve güç analiziyle belirlenir; 96 örnek eşdeğerlik kanıtı değildir.

Repo bazında ayrım, tekrarlı koşular, eşleştirilmiş karşılaştırma ve repo düzeyinde bootstrap kullanılır. Çok sayıda aday üzerinde seçim geliştirme/validasyonda yapılır; kilitli final test yalnız seçilmiş sistemin doğrulamasına ayrılır. Model veya eğitim verisinin kamu benchmarklarını görmüş olabileceği belirtilir; yeni özel görevler ayrıca tutulur.

# 8 Kapsamlı test planı

Her test grubu sahibi, fixture'ı, oracle'ı, seed'i, tekrar koşulu ve başarısızlık artefaktını taşır. “Test var” durumu yerine hangi commit ve modelle geçtiği saklanır.

| Test | Kapsam ve oracle | İlk kapı |
|---|---|---|
| T01 Codec ve format | Encode/decode, büyük kimlik, uzun literal, Unicode, endian, unknown opcode, eksik/truncated bölüm, checksum ve kaynak sınırı | G04 |
| T02 Özellik tabanlı test | Rastgele geçerli program → serileştir → çöz → semantik/bağlama eşitliği; küçültülmüş karşı örnek | G04 |
| T03 Fuzz ve bozuk girdi | Decoder, importer ve API için hatalı uzunluklar, aşırı nesting, taşma, bellek tüketimi; crash/hang/silent corruption | G04 ve G14 |
| T04 Çekirdek semantik | Sayılar, kısa devre, evaluation order, closure, döngü, exception, cleanup, mutasyon; bağımsız referans ve olay izi | G04 ve G05 |
| T05 Java roundtrip | No-op bayt eşitliği; R'siz yeniden üretim; orijinal ile üretilenin dönüş/istisna/yan etki karşılaştırması | G05 |
| T06 Tür ve build | Overload, generic, null, import, modüller, annotation/codegen ve bağımlılık değişimi; gerçek compiler | G05 |
| T07 Kimlik ve pointer | Aynı tipte 1/3/çok aday, 500+ sembol, permütasyon, shadowing, yeni isim, bilinmeyen aday, yanlış aday getirme | G06 |
| T08 Cache ve revizyon | İsim/tür/kullanım değişimi, bellek sürümü, KV yenileme, eski revizyon, paralel edit çakışması | G06 |
| T09 Transaction | Kısmi edit hatası, iptal, crash, disk dolması, tekrar gönderim, atomik commit ve kurtarma | G04 ve G13 |
| T10 Model protokolü | Giriş/çıkış alanları, codebook uyumu, mode switch, özel token eğitimi, checkpoint save/load | G08 |
| T11 Türkçe niyet | “yalnızca”, “hariç”, “çağırma”, “koru”, sınır değer, belirsiz isim ve tutarsız istek; insan oracle'ı | G08 ve G10 |
| T12 Yeni algoritma | Eğitimde olmayan bileşim ve algoritma, hazır makro dışına çıkma, sıfırdan modül | G09 |
| T13 Özellik entegrasyonu | Beslenme senaryosu: veri, API, UI, migration, yetkilendirme, eski egzersiz davranışı | G09 |
| T14 Spekülatif üretim | Greedy referansla önek uyumu; örneklemeli dağılım testleri; kabul/ret, blok sınırı, pointer modu | G11 |
| T15 Hata geri bildirimi | Çoktan çoğa trace, bilinmeyen konum, rollback sonrası başarısız revizyon, orijinal mesajın korunması | G06 |
| T16 Diller arası semantik | Referans program ve aynı gözlenebilir olay izleri; gerekli runtime etkileri; hedef derleyiciler | G12 |
| T17 Ürün çalışma zamanı | Üretilen uygulamanın CPU/bellek/başlatma/gecikmesi; runtime köprüsü maliyeti | G12 |
| T18 Güvenlik ve izolasyon | Repo metnindeki talimatlar, build script, dosya yolu kaçışı, sır erişimi, paket doğrulama, tenant ayrımı kapsamdaysa | G13 ve G14 |
| T19 Performans ve yük | Soğuk/sıcak cache, küçük/büyük repo, concurrency, batch, uzun görev, GPU OOM ve servis baskısı | G11 ve G14 |
| T20 Kullanıcı ve platform | Temiz kurulum, onboarding, klavye/erişilebilirlik, okunabilir diff, iptal/devam, supported OS | G13 |
| T21 Sürüm ve felaket kurtarma | Eski proje, codebook/model uyuşmazlığı, upgrade/downgrade, yedekten dönme, yeniden başlatma | G13 ve G14 |
| T22 Veri ve istatistik | Lisans, dedup, split, contamination, başarısız koşuların sayılması, raporun yeniden hesaplanması | G07 ve G14 |
| T23 Uzun süreli dayanıklılık | Tekrarlanan import/edit/export, bellek sızıntısı, queue birikmesi, cache büyümesi ve servis restart | G14 |
| T24 Final kabul | Mühürlü görevler, gerçek release paketi, bağımsız değerlendirici, tüm zorunlu ürün akışları | G14 ve G15 |

Farklılaştırılmış testler aynı yanlış importer ve emitter'ın birbirini doğrulamasına dayanmaz. Kaynak compiler/runtime, küçük bağımsız oracle, metamorfik özellik ve olay izleri birlikte kullanılır. C/C++ gibi dillerde tanımsız davranış içeren örnekler eşdeğerlik kanıtı olarak kullanılmaz; bu sınırlar profilde kayıtlıdır.

Modelin kendi yazdığı testler geliştirmeye yardım eder; final oracle'ı değildir. Sabit çıktılarla test kandırma, testleri silme, assertion gevşetme veya gereksinimi daraltma ayrı testlerle engellenir. Test kapsamı ve mutation testleri yüksek riskli alanlarda kullanılır; yalnız satır coverage başarı ölçütü değildir.


# 9 Fallback ve kurtarma kararları

Fallback, başarısızlığı gizleyen alternatif sonuç değildir. Her kullanımın nedeni, seçilen yol, ek maliyet ve nihai durumu kaydedilir. Deterministik hata aynı parametrelerle tekrar edilmez.

Çalışma anında başlangıç politikası: bir özellik için ilk üretimden sonra toplam en fazla üç onarım denemesi; geçici altyapı hatalarında en fazla iki kontrollü tekrar. Alt görevlere bölmek bu bütçeyi sıfırlamaz. Süre, GPU ve araç çağrı sınırları F00'da belirlenir. Sınır dolunca kısmi çıktı ve teşhis korunur, başarı ilan edilmez.

| Durum | İlk müdahale | Alternatif ve son durum |
|---|---|---|
| FB01 Kaynak veya lisans belirsiz | Veriyi/eğitimi ilgili kayıtta durdur | İzinli veri/model seç; kökeni belirsiz artefaktı yayımlama |
| FB02 Parser projeyi çözemiyor | Build/classpath/codegen teşhisini düzelt | Başka frontend; açık destek reddi; kaynak yolu ayrı fallback |
| FB03 Binary program bozuluyor | Dosyayı karantinaya al, son geçerli snapshot'ı aç | Decoder/migration düzelt; veri kurtarma tamamlanmadan ileri gitme |
| FB04 R olmadan üretim çalışmıyor | P'deki eksik semantiği belirle | Profil genişlet; R'deki gizli kodu destek sayma |
| FB05 Dönüştürmede davranış değişiyor | Karşı örneği küçült ve ilgili geçişi kapat | Semantik/emitter/runtime düzelt; modele daha çok eğitimle örtme |
| FB06 Opaque bağımlılık etkisi bilinmiyor | Düzenlemeyi etkilediği sınırda reddet | Doğrulanmış effect sözleşmesi veya kaynak fallback'i; destek matrisini dürüst tut |
| FB07 Aday sembol eksik | Retrieval kapsamını ve bağımlılık açıklamasını genişlet | Tam yerel sembol görünümü; bulunamazsa açık teşhis |
| FB08 Yanlış aynı tip sembol seçiliyor | İsim/kullanım bağlamı ve örnekleri iyileştir | Pointer/encoder alternatifi veya explicit referans kolu; tip maskesini kanıt sayma |
| FB09 Eski embedding veya KV kullanılıyor | Sürümü geçersizleştir ve yeniden kodla | Güvenli tam bağlam yenileme; hız optimizasyonunu kapat |
| FB10 16 bit sözlük pahalı veya seyrek öğreniliyor | Aktif sözlük ve sınıf dağılımını ölç | Koşullu alanlar veya küçük codebook + extension; orijinal adayın sonucunu koru |
| FB11 Çarpanlı başlıklar yanlış birleşim üretiyor | Koşullandırmayı ve ortak dağılımı düzelt | Daha seri alan üretimi veya atomik sınıflar; doğruluğu hıza feda etme |
| FB12 Türkçe veya genel kodlama geriliyor | Eğitim karışımı, adapter ve veri dengelemesini değiştir | Önceki checkpoint; farklı temel model; ilgili kapıyı tekrar çalıştır |
| FB13 Veri/benchmark sızıntısı bulundu | Etkilenmiş sonucu ve checkpoint iddiasını geçersizleştir | Temiz split, yeniden eğitim/değerlendirme; yeni kör test |
| FB14 Test geçiyor ama istek yanlış uygulanıyor | Bağımsız kabul ve karşıt örnek ekle | Gereksinim bağlaması ve veri düzelt; eksik bilgi varsa hedefli kullanıcı sorusu |
| FB15 Token azalıyor ama GPU artıyor | Başlık, kernel, retrieval ve cache maliyetini profille | Alan tasarımı/serving sadeleştir; anlamlı ekonomik kazanç yoksa no-go |
| FB16 Hız var ama başarı düşük | Hata tipini ayır, gösterim veya eğitim düzelt | Önceki doğru checkpoint; başarım sınırı geçmeden ürünleştirme yok |
| FB17 Spekülasyon yarar sağlamıyor | Taslak kabul ve sınır maliyetini ölç | Taslakçıyı kapat; hedef modelin sade yolu kullanılabilir |
| FB18 Makrolar yeni algoritmaları bozuyor | Sorunlu makroyu aç ve genelleme testi ekle | Sözlüğü küçült; daha genel temel işlemler kullan |
| FB19 GPU OOM veya eğitim kesintisi | Checkpoint'ten devam; batch/context profilini düzelt | Gradient accumulation, checkpointing veya daha küçük aday; donanım artırımı bütçeli deney kararı |
| FB20 Build/test altyapısı geçici bozuk | İş mantığı hatasından ayır ve sınırlı tekrar yap | Ortamı onar; eksik testi geçti sayma |
| FB21 Aynı projede dış düzenleme var | Başlangıç revizyonunu kontrol et | Yeniden import/rebase; belirsiz eşlemeyi insan incelemesine bırak, sessiz overwrite yok |
| FB22 Backend veya runtime hedefte pahalı | Hangi köprü/lowering'in maliyet yarattığını ölç | Native uygulama veya profil revizyonu; ilgili dil eksik kalır |
| FB23 Ürün yük altında yavaşlıyor | Queue/batch/cache sınırını uygula | Önceki hizmet ayarı; kaynak başına kota; yüksek riskli optimizasyon kapatma |
| FB24 Yükseltme uyumsuz | Aktif yazımı durdur, yedek ve compatibility kontrolü | Model+codebook+compiler paketini birlikte geri al |
| FB25 Güvenlik veya izolasyon açığı | Etkilenen özelliği/dağıtımı kapat ve olayı kaydet | Temiz sürüm, kapsamlı regresyon; kritik açıkla release yok |
| FB26 Hiçbir aday güçlü baseline'ı geçemiyor | Hangi hipotezin başarısız olduğunu kanıtla | Yeni ayırt edici araştırma veya proje yönünü yeniden değerlendirme; “tam ürün başarılı” işareti verilmez |

Kaynak fallback'i kullanıcı özelliğini kurtarabilir; ortak dil sistemi başarısını ispatlamaz. Kaynak değişikliğinin yeniden P'ye alınması da doğrulanır. Yeniden alınamıyorsa proje karma destek durumu taşır ve tam ortak program olarak sunulmaz.

# 10 On yedi dile genişleme planı

Genişleme yalnız kaynak yazdırma işi değildir. Her dil paketi aynı şablonla teslim edilir: sürümlü profil, içeri alma, ortak programdan üretim, düzenleme desteği, std/runtime köprüleri, build entegrasyonu, kaynak/teşhis eşlemesi, uygunluk testleri ve maliyet raporu.

| Dil | Dalga | Profilde öncelikli test konuları |
|---|---|---|
| Java | İlk prototip | Tür/overload, exception, nesne kimliği, değerlendirme sırası, JVM bağımlılıkları |
| Python | A | Dinamik bağlama, arbitrary precision, descriptor, generator, exception ve modül davranışı |
| Rust | A | Ownership/borrow, lifetime/drop, trait, move, panic/result ve unsafe sınırları |
| TypeScript | A | Tür bilgisi ile çalışma zamanı ayrımı, union/generic, modül ve JS runtime uyumu |
| JavaScript | A | Coercion/equality, prototype, closure, Number/BigInt, promise ve event loop |
| C# | B | Değer/referans tipleri, generic, delegate, exception, async ve .NET bağımlılıkları |
| Kotlin | B | Nullability, extension, coroutine, JVM interop ve hedef platform |
| Swift | B | Değer semantiği, ARC, protocol/generic, optional, error ve concurrency |
| Go | B | Interface, pointer/value, goroutine/channel, defer/panic ve memory model |
| Dart | B | Null safety, generic, future/stream, isolate ve seçilen VM/AOT hedefi |
| C | C | Layout/alignment, pointer, integer dönüşümleri, ABI, macro/preprocessor ve tanımlı davranış |
| C++ | C | Template, overload, RAII, move/destructor, exception, object layout ve ABI |
| Assembly | C | Seçilen ISA komutları, register/flag, calling convention, stack, syscall ve linker |
| PHP | D | Dinamik coercion, array/reference, exception, namespace ve runtime entegrasyonu |
| Ruby | D | Dinamik dispatch, block/closure, metaprogramlama, exception ve nesne modeli |
| Lua | D | Table/metatable, çoklu dönüş, coroutine, sayı profili ve host binding |
| R | D | Vektörleştirme, NA, geri dönüşüm kuralları, evaluation/promise, environment ve copy-on-modify |

Bu tablo araştırma ve test gündemidir; henüz sağlanmış destek listesi değildir. Her profilde özellik×yetkinlik matrisi tutulur. Bir özellik için durum: araştırılacak, uygulanıyor, native destek, runtime destek, kısıtlı destek veya desteklenmiyor. “Tamamlandı” yalnız zorunlu gereksinimleri geçen dil paketine verilir.

Diller arası test üç seviyede yürür:

1. Aynı profil içinde kaynak → P → kaynak roundtrip ve düzenleme.
2. Taşınabilir çekirdek → 17 hedefte aynı gözlenebilir davranış.
3. Kaynak profili → hedef profili: manifestte izin verilen özellik bileşimleri ve dış bağımlılıklarıyla dönüşüm.

17×17 olası yön için destek beyanı çıkarılır; doğrulanmayan yön destekleniyor sayılmaz. Tüm yönlerin tam desteği ürün sözleşmesine girerse hepsi için ayrı kapanış gerekir. Ortak çekirdekteki bir testin geçmesi bütün framework ekosistemini kapsamaz.

Çalışma zamanı köprüsü kabul edilebilir, ancak maliyeti ve bağımlılığı görünürdür. Yalnız ortak binary blob'u bir yorumlayıcıyla saran çıktı, native kaynak üretimiyle aynı yetenek olarak etiketlenmez. “Java destekli” ile “Spring veya Android'in tüm API'leri destekli” de ayrı kapsamdır.

# 11 Takip ve kanıt düzeni

76 iş paketi, görev dosyasında kimlikleriyle tutulur. Her iş için rol, önkoşul, beklenen çıktı, kabul koşulu, fallback, durum ve kanıt bağlantısı vardır. Başlangıçta tüm uygulama görevleri planlandı durumundadır.

Durumlar: planlandı, hazır, sürüyor, testte, engelli, yeniden çalışma, tamamlandı. Tamamlandı için kod commit'i veya araştırma kararı, doğrulama kaydı ve gözden geçiren gerekir. Testte olmak geçiş kapısını açmaz.

Bir görev kaydı şunları taşır:

- Kimlik, başlık, faz, sorumlu rol ve sonradan atanacak kişi.
- Bağımlı görev/fazlar ve gereksinim kimlikleri.
- Beklenen dosya/API/artefakt ve test kimlikleri.
- Durum, tahmin, gerçek süre ve hesap maliyeti.
- Commit, model/data/codebook sürümü, run manifest ve karar bağlantısı.
- Hata, sonraki işlem ve fallback durumu.

Gereksinim → ADR → iş paketi → test → koşu kanıtı → sürüm matrisi bağlantısı kurulmalıdır. Kritik gereksinimin testi, testin de gereksinimi olmayan durumda eksik bağlantı raporu üretilir. Her aşama sonunda doğrulama raporu ve plan değişiklik günlüğü hazırlanır.

Ekip rolleri: ürün/teknik lider, dil/derleyici, model/çıkarım, veri/değerlendirme, platform/ürün ve bağımsız kalite. Bir kişi birden fazla rolü üstlenebilir; final değerlendirmenin geliştiren tarafından tek başına onaylanması engellenir.

Depo durumu, model kayıtları ve deney sonuçları operasyonel gerçek kaynaktır. Belge ve görev listesi bunları izler; çalıştırılmamış test kutuları işaretlenmez. Bu plan kendiliğinden zamanlanmış görev veya otomatik çalışma başlatmaz.

# 12 Donanım bütçesi ve takvim

Yetkili yeni nakit harcama **0**; mevcut Apple M4, 16 GiB birleşik bellek ve göreve ait 16 GiB disk/artefakt sınırı geçerlidir. Sınırlar RAM ile diski ayrı ölçer. Gizli bilgi, ham özel veri, checkpoint veya ağırlık Git'e girmez. Kaynak ve işlem bazlı haklar kullanımdan önce doğrulanır. Ücretli altyapı veya kapsamlı eğitim için somut maliyet ve ayrı yetki gerekir.

Teknik lider, platform ve model mühendisleriyle F03 ölçüm harness'ini ve F08 ön kayıtlı eğitim deneyini görevlendirir: model yükleme, context büyümesi, pointer belleği, activation, gradient, optimizer durumu, yeni embedding/head, KV, veri yükleme buffer'ları ve checkpoint boyutu ilgili donanım ve gerçek iş yükünde ayrı ölçülür. Eksik ölçüm kaynak yeterliliği kanıtı değildir; tam eğitime geçiş öncesinde yeniden profil ve karar gerekir.

Eğitim maliyeti ölçülen GPU-saat × tarihli birim fiyat + depolama/egress + veri hazırlama ve değerlendirme maliyetidir; toplam ürün maliyeti ayrıca derleyici geliştirme, backend bakımı, servis, tekrar eğitim ve destek maliyetlerini içerir. Bilinmeyen bileşenler tahmin edilmeden açık kalır. Model ve veri sahipleri güncel maliyet kanıtını hazırlar, teknik lider bütçe kararını kaydeder. Mikro deney → küçük hizalama → karşılaştırmalı pilot → kazanan adayı büyütme → çok dilli eğitim dilimlerinin her biri önceki ilgili kapının kanıtına, önceden kayıtlı kaynak ölçümüne ve gerekiyorsa ayrı ücret yetkisine bağlıdır. Bu sıralama yeni harcama veya eğitim yetkisi vermez; kötü öğrenme eğrisi daha büyük kaynakla otomatik sürdürülmez.

F01-T05'te 4×16 sentetik dizi, 10 adım ve frozen 0.6B gövdesiyle yaklaşık 5,98 sn süreç duvarı ve 3,31 GB MLX allocator peak gözlendi; GPU kernel süresi, sistem toplam RAM'i, tam eğitim/veri emeği ve hedef GPU throughput'u ölçülmedi. Bu mikro deneyden tam eğitim, maliyet veya teslim tarihi çıkarılmaz. Tüm denemeler, fallback ve değerlendirmeler dahil gerçek maliyet kaydedilir; düşük kanıtta ön kayıtlı küçük ayırt edici deney yapılır.

Takvim bir tarih taahhüdü değil, kapasiteye bağlı sıralamadır. İlk ölçülebilir dilim F02-T03 sözleşmesinin incelenmesi, ardından F02-T04 split mühürü ve G02 değerlendirmesidir. Her işte sorumlu kapasitesi, aktif çalışma ve bağımsız inceleme bekleme süresi kaydedilir; tek yazıcı uygulaması seridir, uygun salt okunur işler paraleldir. Görevlerin iyimser/olasılıklı/kötümser süreleri ve proje kalan süresi şu an bilinmiyor; veri, ekip kapasitesi ve gerçek uygulama ölçümleri olmadan sayı atanmıyor. F02 tamamlandığında ve her kapıda gerçekleşen süre, kaynak ve hata verisiyle teknik lider aralıkları yeniden tahmin eder; yeni veri hakları, split veya kaynak sınırı değişirse derhal yeniden planlar. Kritik yol yukarıdaki grafiktir; F12 dalgaları yalnız bağımlılık ve checkout koşulları sağlanırsa paralelleştirilir.

# 13 Ürün yayını ve tamamlanma kontrolü

Yayın öncesi checklist:

- [ ] Dil ve binary şeması belgeli; sürüm ve uyumluluk kuralları uygulanmış.
- [ ] Kullanıcı doğal dilde istekte bulunabiliyor; model mevcut P'yi okuyup yeni kod ve düzenleme üretebiliyor.
- [ ] P, destek kapsamı ve dış bağımlılıklarıyla R olmadan kaynak üretebiliyor.
- [ ] 17 taahhüt edilen profil ve bunların importer/emitter/düzenleme/build testleri geçmiş.
- [ ] Ürünün desteklediği dönüşüm yönleri ve runtime maliyetleri açık.
- [ ] Güçlü baseline'a karşı kilitli doğruluk, maliyet ve süre koşulları bağımsız final testte geçmiş.
- [ ] Türkçe ve yeni algoritma yeteneği korunmuş.
- [ ] Kaynak fallback oranı, başarısızlıklar ve bütün hesap maliyeti raporlu.
- [ ] CLI/SDK/API ve seçilen kullanıcı arayüzleri temiz kurulumdan teslimata çalışıyor.
- [ ] Diff, insan düzenlemesi, yeniden import, merge ve conflict davranışı güvenilir.
- [ ] İptal, yeniden başlatma, yedek, upgrade/downgrade ve model+şema rollback denenmiş.
- [ ] İzolasyon, güvenlik, performans, dayanıklılık ve erişilebilirlik gereksinimleri geçmiş.
- [ ] Model/veri lisansları, SBOM, checksum, model kartı ve veri kartı tamam.
- [ ] Belgeler, örnek proje, troubleshooting ve bakım sahipleri hazır.
- [ ] Kritik/yüksek öncelikli açık yok; diğer açıkların kapsam ve etkisi kayıtlı.
- [ ] Son yayın gözlem penceresi tamam ve sürüm kanıt paketi arşivli.

Dağıtım sırası: yerel release adayı → sınırlı beta/canary → kademeli genişleme → kararlı sürüm. Gözlem süresi ve eşikleri F00/F13'te kullanım hacmiyle belirlenir. Model paketi, codebook ve derleyici tek uyumlu sürüm birimi olarak yayımlanır; yalnız model geri alınarak eski formatla uyumsuz hizmet bırakılmaz.

Nihai karar üç sonuçtan biridir: ürün hedefleriyle tamamlandı; açık kapsamla kısmi/beta sürüm; ekonomik/teknik hedef başarısız ve araştırma yeniden planlanmalı. Üçüncü sonucu gizlemek için başarı tanımı değiştirilmez.

# 14 İlk yürütme adımı

İlk uygulanacak paket F00'dır: gereksinim ve başarı sözleşmesi, 17 dil sürüm/platform matrisi, veri/model hakları ve deney bütçesi. Ardından F01 küçük araştırma deneyleri yapılır; sonuçla plan 1.1 revize edilir ve gerçek kaynak kodu F03–F04'te başlar.

Bu belgenin tamamlanması projenin tamamlanması değildir. Proje ancak G15 ve yukarıdaki zorunlu checklist kanıtları kapandığında tamamlanır.
