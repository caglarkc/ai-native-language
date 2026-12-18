# P-Rust v0.2 — dönüştürücü ikili biçimi (İNCELEME ADAYI)

**Durum:** İnceleme adayı; konteyner, dosya ağacı, geri üretim ve bölüm kayıtları için önerilen düzen tanımlanmıştır. Bağımsız altın vektörler ve son inceleme tamamlanmamıştır. Bu belge kapı veya uygulanabilir tam spec onayı değildir. D13, D14 ve v0.1 kilitli kalır. D14 uyarınca v0.1'in Ret sınıfı reddedilmeden opak taşınır.

## 1. Kodlama ve sınırlar

Bir `U` işaretsiz 64 bit tamsayının en kısa ULEB128 kodudur: bayt başına düşük 7 bit, yüksek bit devam; en çok 10 bayt, onuncu bayt yalnız `00` veya `01` olabilir. Gereksiz sıfır üst grup, taşma, kesik kodlama ve uzunluk aşımı reddedilir. `bytes = U(n) || n bayt`; `text = bytes` ve geçerli UTF-8 zorunludur. `H(x)` SHA-256'nın 32 ham baytıdır. Sabit baytlar dışında sayılar `U`'dur; byte order gerektiren sabit genişlikli sayı yoktur. Okuyucu `offset + len` taşmasını, EOF dışını ve adreslenemeyen boyutları ayırma yapmadan reddeder. Kaynak ve dizi uzunlukları `u64` ile sınırlıdır; uygulama daha düşük kaynak sınırı koyabilir fakat bunu sınır hatası olarak bildirir, veriyi sessiz kesmez.

Kimlikler sıfır tabanlıdır. `optional_id`: `U(0)` yok, `U(id+1)` var; `id=u64::MAX` kullanılamaz. Bütün kayıtların içindeki uzunluklar yükün sınırları içinde tam tüketilmelidir; artık bayt hatadır.

## 2. Başlık ve bölüm dizini

Dosyanın ilk 8 baytı `50 52 55 53 54 30 32 00` (`PRUST02\0`). Ardından sırasıyla `U(major=0)`, `U(minor=2)`, `text(rustc sürümü)`, `text(ra_ap sürümü)`, `U(kind_tablosu_sürümü)`, 32 bayt `tree_digest`, `U(hariç_tutma_sayısı)` ve byte sırasına göre kesin artan, tekrarsız `bytes(göreli yol)` girdileri, sonra §7.1 analiz bağlamı ve `U(dizin_sayısı)` ve dizin girdileri gelir. Hariç tutma yolları §4 yol kurallarını uygular. `.git` ve workspace `target` varsayılan olarak listelenir; listelenen her yol kendisini ve `/` ile başlayan bütün alt yollarını dışlar; kök içindeki `CARGO_TARGET_DIR` de listelenir. `.gitignore` ancak açık seçenekle uygulanır; bu seçeneğin sonucundaki dışlamalar listeye yazılır.

Dizin girdisi sırasıyla `U(kind) || U(flags) || U(offset) || U(len) || H(yük)`; offset dosya başlangıcından mutlak bayt konumu, uzunluk yalnız yük baytlarıdır. `flags` bit 0 kritik, diğer bitler sıfırdır. Türler kesin artan, tekrarsızdır; her tür en çok bir bölüm taşır. Yükler dizin sırasıyla, başlığın hemen ardından bitişik yerleşir: ilk offset dizinin sonu, sonraki offset öncekinin sonudur ve son yük EOF'ta biter. Boş yük de SHA-256 ile doğrulanır. Böylece çakışma, boşluk, sonda veri ve yinelenen bölüm reddedilir. Yazar offsetleri kod uzunlukları sabit noktaya ulaşıncaya kadar hesaplar; birden fazla geçerli yerleşim oluşmaz.

Tür kodları: 1 HEADER (dizin girdisi değil, yukarıdaki önek); 2 STRING_POOL; 3 BLOB_STORE; 4 FILE_TABLE; 5 CST; 6 TOKENS; 7 STRUCT_INDEX; 8 PROJECT_MODEL; 9 MANIFEST; 10 SYMBOL_TABLE; 11 OCCURRENCES; 12 SCOPES; 13 SEMANTIC_CACHE; 14 IMPORT_REPORT. 2–6 kritik ve zorunludur, boş olsalar da bulunurlar. 13 kritik değildir. 7–12 ve 14 zorunlu ve kritiktir; analiz yapılmadığında semantik bölümler sıfır kayıtlıdır. 13 isteğe bağlı ve kritik değildir. Her bilinen bölümün flags değeri bu kuralla tam eşleşir. Dizin türü 1 geçersizdir. Her yük hash'i tüketilmeden önce doğrulanır. Bilinmeyen kritik tür reddedilir; bilinmeyen kritik olmayan tür atlanır. Major 0 için minor 2 altı reddedilir; farklı major reddedilir; daha yeni minor ancak bilinmeyen kritik olmayan bölümler atlanarak kabul edilir. Tanınmayan flags biti reddedilir. Kind tablosu sürümü okuyucunun desteklediğinden yeniyse kullanılan bilinmeyen kind reddedilir; bilinen tüm kind'lar için okuma mümkündür.

## 3. Havuzlar ve sözdizim yükleri

`STRING_POOL`: `U(count)` ardından `count` kez `text(value)`. Değerler UTF-8 baytlarına göre kesin artan ve tekrarsızdır; ID sıra indeksidir. Boş string geçerlidir. Tek bölümde bu sıralama normatiftir; shard kodlaması bu sürüm diliminde tanımlanmaz.

`BLOB_STORE`: `U(count)` ardından her kayıt `H(data) || U(total_len) || U(chunk_count) || chunk*`; chunk `H(chunk_bytes) || bytes(chunk_bytes)` biçimindedir. Chunk boyutu 1.048.576 bayttır: boş veri sıfır chunk, diğerleri ardışık parçalara ayrılır; sonuncu dışındakiler tam boyutta, sonuncu 1–1.048.576 bayttır. Okuyucu sayıyı `ceil(total_len / 1048576)` ile taşmasız doğrular, her parça özetini ve birleşim uzunluğunu ve `H(data)` değerini doğrular. Blob ID kayıt sıra indeksidir. Kayıtlar `(H(data), data)` ikilisine göre sözlüksel bayt sırasındadır; aynı data yalnız bir kez bulunur, farklı veriyle hash çakışmasında ikili sıralama belirleyicidir. Parçalar blob içinde sıradadır; parça düzeyinde havuz veya tekrar giderme yoktur.

`CST`: `U(chunk_count)` ardından dosya tablosu ID'sine göre kesin artan chunk'lar: `U(file_id) || U(record_count) || record*`. Bir record `U(tag) || U(prust_kind) || U(arg)`; tag 0 düğüm, arg doğrudan çocuk sayısı; tag 1 token, arg STRING_POOL ID'sidir. `prust_kind <= 65535` ve tanımlı kind olmalıdır. İlk kayıt tek kök düğümdür; pre-order kayıtların çocuk sayıları tam kapanır, kalan veya eksik kayıt reddedilir. Token metinlerini pre-order sırasıyla birleştirmek dosyanın baytlarını verir. Her L2 dosyası için tam bir chunk vardır, başkası yoktur. Okuyucu açık yığın kullanır.

`TOKENS`: `U(chunk_count)` ardından artan dosya ID'li chunk'lar: `U(file_id) || U(token_count) || (U(prust_kind) || U(string_id))*`. Kind en çok 65535 ve tanımlıdır. Token metinleri sırayla birleştirilir. Her L1 dosyası için bir chunk, diğer dosyalar için hiç chunk yoktur. Her başvuru aralık içinde olmalıdır.

## 4. Dosyalar ve ağaç özeti

`FILE_TABLE`: `U(count)` sonra ham yol bayt sırasına göre kesin artan girdiler. Her girdi: `bytes(path) || U(type) || U(mode) || payload`. Tür 0 normal dosya, 1 dizin, 2 sembolik bağdır; mode yalnız 0–4095 arasındadır. Kök kendisi tabloya girmez. Dosya payload: `U(level) || U(edition) || U(content_ref) || H(content)`. Level 0 L0, 1 L1, 2 L2; edition 0 bilinmiyor/uygulanmaz, 1=2015, 2=2018, 3=2021, 4=2024. L0 `content_ref` BLOB_STORE ID'sidir; L1/L2 için sıfırdır ve chunk dosya ID'siyle bulunur. Dizin payload boş; sembolik bağ payload `bytes(target)` ham bağ hedefidir. Hedef boş veya NUL içeremez; mutlak ya da `..` içeren hedefler veridir, içe almada izlenmez. Geri üretilen her normal dosya içerik SHA-256 özetiyle doğrulanır; bu kontrol semantik indekslerin doğrulanmasından bağımsız olarak zorunludur.

Yollar `/` ayırıcı kullanan boş olmayan, köke göreli ham baytlardır; NUL, boş bileşen, `.` ve `..` bileşeni, başta veya sonda `/` yasaktır. Her üst yol tabloda dizin olarak bulunur; bağ veya dosya altına girdi eklenemez. Bağlar izlenmez; boş dizinler korunur. Hedef dosya sisteminde temsil edilemeyen ad, bağ, mod veya büyük/küçük harf çakışması export'ta açık hata verir; veri yeniden adlandırılmaz. İçe alma hedef platformdaki vaka çakışmasını kaydeder. Hard link'ler ayrı dosyalar, zaman damgası ve uid/gid kapsam dışıdır. FIFO, soket ve cihazlar atlanır ve IMPORT_REPORT'ta kayıpsızlık istisnası olarak bildirilir.

`tree_digest = H(preimage)`, preimage tam olarak ASCII `PRUST-TREE-02\0` ardından `U(entry_count)` ve yol sırasındaki her girdi için `bytes(path) || U(type) || U(mode & 0o111) || value`. Normal dosya value `H(content)`; dizin value boş; bağ value `bytes(target)`. Sayılar §1 koduyla yazılır, ek ayırıcı veya sonlandırıcı yoktur. Export sonrası aynı özet yeniden hesaplanır. Özet yalnız çalıştırılabilir mod bitlerini kapsar; FILE_TABLE tam mode'u ayrıca taşır.

## 5. Geri üretim ve opaklık

L2 CST tokenları, L1 token dizisi veya L0 blob'u dosyanın özgün baytlarını üretir; kayıtta content hash uyuşmazlığı hatadır. İçe almada L2 doğrulaması başarısızsa L1, o da başarısızsa L0 denenir. Hatalı sözdizimi kayıpsızsa L2 kalabilir; ParseError olarak opaktır. Nightly sözdizimi, makrolar, unsafe, extern, union ve diğer D14 opak sınıfları kaynak baytlarını korur; opaklık indeksi §7.3 içindedir. BOM ve shebang kayıpsız token metni olarak kalır. Her düşüş, nedeni ve ilk farkı IMPORT_REPORT'a kaydedilir; rapor düzeni §7.10 içindedir.

## 6. Elle hesaplanan kayıt örnekleri

Bunlar bölüm içi örneklerdir, tam paket veya bağımsız altın vektör değildir. `U(0)=00`, `U(127)=7f`, `U(128)=80 01`, `U(624485)=e5 8e 26`; `80 00` kanonik olmadığı için reddedilir. Boş STRING_POOL `00`; tek `a` içeren havuz `01 01 61`. Bir L1 chunk (file ID 0, IDENT kind 118, string ID 0): `01 00 01 76 00`. Bir L2 chunk (file ID 0, SOURCE_FILE kind 269 tek çocuk, IDENT kind 118 string ID 0): `01 00 02 00 8d 02 01 01 76 00`. Boş ağacın digest preimage'i ASCII `PRUST-TREE-02\0` ve `00`: `50 52 55 53 54 2d 54 52 45 45 2d 30 32 00 00`.

## 7. Analiz bağlamı ve indeks bölümleri

### 7.1 Ortak kurallar ve analiz bağlamı

Başlıkta hariç tutma listesinden sonra `U(context_count) || context*` bulunur. En az bir bağlam zorunludur; sıfır tabanlı sıra indeksi context ID'dir. Her context `text(target) || U(option_flags) || V(text(feature)) || V(text(cfg))` şeklindedir. Target, `component ("-" component)*` biçimindedir; her boş olmayan component yalnız ASCII `a-z`, `0-9` veya `_` içerir. Örneğin `aarch64-apple-darwin` ve `x86_64-unknown-linux-gnu` geçerlidir; varsayılan durumda içe alma anında ana makine hedefi seçilerek yazılır. `option_flags`: bit 0 varsayılan özellikler, bit 1 semantik analiz, bit 2 build script, bit 3 proc-macro, bit 4 gitignore; diğer bitler sıfır. Özellik ve cfg metinleri boş olmayan UTF-8, kendi listelerinde bayt sırasına göre kesin artan ve tekrarsızdır. Cfg öğesi kullanılan tam `key` veya `key="value"` metnidir. Context kayıtları kodlanmış baytlarına göre kesin artan ve tekrarsızdır; yazar matrisi ve her bağlamın seçeneklerini açıkça belirler, birden fazla seçim bu listedeki bağımsız kayıtlardır. Bit 1 tüm bağlamlarda aynı olmalıdır; bit 4 de tüm bağlamlarda aynı olmalıdır. `--no-sema` bit 1'i bütün bağlamlarda sıfırlar. 10–13 bölümlerinin her kaydı başına `U(context_id)` gelir; önce context ID, ardından bölümün aşağıda belirtilen anahtarı ile sıralanır. Semantik birleşim bu etiketli kayıtların birleşimidir; farklı bağlamdaki farklı bağlar birbiriyle çakışmaz, aralarında sessiz öncelik yoktur. Başka belirtilmedikçe semantik tablolar arasındaki başvurular aynı context içindedir.

T6 tam paket bayt karşılaştırması için yakalanan ağaç ve tam mode bitleri, dışlama listesi, rustc/RA/kind sürümleri, seçilen target ve tüm seçenekler, analiz girdileri ve bağımlılık içerikleri aynı olmalıdır. İş parçacığı sayısı ve çalıştıran makine bilgisi pakete yazılmaz. Aynı kaynak için farklı target veya özellikler farklı paket üretebilir. `tree_digest` yalnız §4 kaynak ağacından hesaplanır; analiz bağlamı ve yan bilgilerden bağımsızdır. İki makinenin kendi varsayılan hedefleri farklıysa karşılaştırmada aynı hedef açık seçilir. Sıfırdan import ve reimport aynı son ağaç, sürümler ve analiz girdilerinde eşit paket üretmelidir; tarihsel eski→yeni eşleme paket dışı rapordur. PLAN §9.8 kimlik kararlılığı ayrıca ölçülen hedeftir; aynı adlı öğe eklenince kaynak sırası değişebilir, bu hedefin her girdi için garanti olduğu iddia edilmez.

Aşağıda `S` STRING_POOL ID'si, `F` FILE_TABLE ID'si, `B` BLOB_STORE ID'si, `O(x)` optional ID, `V(x)` ise `U(count)` ardından count adet x demektir. ID'ler sıra indeksleridir; tüm referanslar aralıkta olmalı, dosya konumları ilgili dosya içinde olmalı, listeler belirtilen sırada ve yinelenmesiz olmalıdır. `span = U(start) || U(end)` yarı açık kaynak bayt aralığıdır: start ≤ end ≤ dosya uzunluğu. L2 düğüm ordinali CST preorder kayıt indeksi, token ordinali yalnız tokenları sayan sıfır tabanlı indeksidir. Kayıt dizileri için `R = U(byte_length) || payload`; kayıt yükü tam tüketilir. Bilinmeyen enum veya bayrak biti reddedilir. Boş diziler `00` kodlanır.

### 7.2 Sıralama ve bölüm varlığı

7–12 ve 14 her pakette mevcut ve kritik, 13 varsa kritik olmayan bir bölümdür. 13 hariç her bölüm `V(R)` biçimindedir; 13 §7.9 biçimindedir. Sıra aşağıda tanımlanan mantıksal bileşik anahtara göre kesin artandır: sayısal alanlar sayısal, yol ve metin alanları ham bayt, tuple bileşenleri soldan sağa karşılaştırılır; ULEB128 veya uzunluk önekli kodların sözlüksel sıralaması kullanılmaz; aynı anahtar yinelenemez. Alanlar gösterilen sırada, her alanın kendi `U`, `bytes`, `text`, `span`, `O` veya `V` tanımıyla kodlanır. Tanımlanmayan bitler ve eksik veya ters referanslar hatadır. `--no-sema` seçeneğinde 10–12 boş olmalı ve 13 bulunmamalıdır. 13 dışındaki boş bölüm yükü `00`, 13 sürüm 1 boş yükü `01 00`'dır.

### 7.3 STRUCT_INDEX (7)

Kayıt: `F || U(node_ordinal) || span || U(class) || U(flags)`. Anahtar `(F,node_ordinal,class)`; hedef L2 preorder kaydı olmalı; class 8 için token veya düğüm, diğer class değerleri için düğüm olmalıdır. Span hedefin tam token aralığıdır. Class 2 sınırları tam makro çağrısını kapsar; class 13 kayıtları ifade argümanı sınırlarını L2 düğüm ordinali ve tam span ile taşır. Class: 0 yapısal, 1 makro, 2 yarı opak makro, 3 unsafe, 4 union, 5 raw pointer, 6 extern/FFI, 7 öznitelik, 8 yorum/trivia, 9 InlineAsm, 10 NightlySyntax, 11 ParseError, 12 EditionLegacy, 13 yarı opak makronun doğrulanmış ifade argümanı. Flags bit 0 opaktır; bit 1 yalnız tüm bölge değiştirilebilir. 1 ve 3–12 için iki bit de 1; 0 için sıfırdır. 2 için bitler sıfırdır ve yalnız doğrulanmış ifade argümanları düzenlenebilir; başarısız çözüm sınıf 1'e döner. Class 13 yalnız class 2 altındaki, bağımsız ifade olarak doğrulanmış ve spanı o makro argümanını bütünüyle kapsayan L2 düğümdür; flags sıfırdır. Sahibi CST ata zincirindeki en yakın class 2 düğümüdür; sahip yoksa kayıt geçersizdir. Aynı sahibin class 13 spanları boş olamaz ve birbirleriyle kesişemez. Ayracı veya ayırıcıları argüman spanına katılmaz. Sahip çağrısının bilinen yarı opak makro imzasına göre her ifade argümanı tam ayrıştırılıp sınırı doğrulanamazsa tüm çağrı class 1 olur ve o çağrıya ait class 13 kaydı bulunmaz. Class 2 içinde yalnız class 13 düğümleri ve onların class 1 veya 3–12 kapsamı dışındaki alt bölgeleri düzenlenebilir. Class 11 RA hata düğümünü veya ayrıştırma hatasını içeren en dar düğümü, class 12 edition nedeniyle yapısal düzenlenmesi desteklenmeyen en dar düğümü işaretler. Opak ebeveynin içindeki indeksler bağımsız düzenleme izni vermez. Tek örnek: birinci dosyada ilk düğüm, boş span, class 0 flags 0: `01 06 00 00 00 00 00 00`.

### 7.4 PROJECT_MODEL (8)

Kayıt `U(tag) || payload`; anahtar `(tag, payload'daki ilk ID)`. Tag 0 paket: `U(id) || S(name) || S(version) || F(manifest) || U(edition)`; 1 hedef: `U(id) || U(package_id) || U(kind) || S(name) || F(root_file) || U(edition)`; hedef kind 0 lib, 1 bin, 2 test, 3 bench, 4 example, 5 build. Tag 2 özellik: `U(id) || U(package_id) || S(name) || V(S)`; üyeler string bayt sırasındadır. Tag 3 yol bağımlılığı: `U(id) || U(package_id) || S(name) || O(package_id) || S(path)`, hedef yoksa optional sıfırdır. Tag 4 dosya-modül üyeliği: `U(id) || F || U(target_id) || S(module_path)`. Tag 5 bağlantı: `U(id) || F(source) || span || U(kind) || O(F(target)) || S(raw_argument)`; kind 0 mod, 1 path attribute, 2 include, 3 include_str, 4 include_bytes, 5 doc include_str. Eksik hedef `O=0`; ham argüman yine korunur. Her tag için ID 0'dan boşluksuz artar. ID atanmadan önce kaynak anahtarları byte sözlüksel sıralanır: paket `(manifest path)`, hedef `(manifest path, kind, name bytes, root path)`, özellik `(manifest path, name bytes)`, bağımlılık `(manifest path, name bytes, path bytes)`, üyelik `(file path, target source key, module_path bytes)`, bağlantı `(source path, span.start, span.end, kind, raw_argument bytes)`. Aynı kaynak anahtarı yinelenemez. Sıra numarası ilgili tag içindeki ID'dir. Paket/hedef/dosya/string başvuruları var olmalı ve işaret ettiği kayıt türü eşleşmelidir; manifest ve hedef kökü normal dosya olmalıdır. Bağlantı hedefi varsa FILE_TABLE girdisi olmalıdır. Örnek boş model `00`; tek etiket 0 kaydı payload `00 00 00 00 00 01` ise bölüm `01 06 00 00 00 00 00 01` (başvurulan havuzlar ve manifest mevcut olmak koşuluyla).

### 7.5 MANIFEST (9)

`F || U(kind) || V(entry)`; anahtar F. Kind 0 Cargo.toml, 1 Cargo.lock, 2 .cargo/config, 3 rust-toolchain. Her `entry = S(key_path) || span || U(value_kind)`; anahtar `(key_path string baytları, span.start, span.end)`. Value_kind 0 diğer/ham, 1 dependency, 2 dev-dependency, 3 build-dependency, 4 workspace. Span manifest dosyasındaki özgün baytları gösterir, metin yeniden serileştirilmez. Tüm yakalanan Cargo.toml dosyaları birer kayıt taşır; diğer belirtilen dosyalar varsa indekslenir. Örnek F=0, Cargo.toml, boş indeks: `01 03 00 00 00`.

### 7.6 SYMBOL_TABLE (10)

`U(symbol_id) || U(kind) || S(name) || S(canonical_path) || O(F(def_file)) || O(node_ordinal) || O(scope_id) || U(visibility) || U(cfg) || U(flags) || U(origin)`. Anahtar symbol_id; ID u64'dür ve çakışma reddedilir. Def dosyası ve konumu birlikte mevcut veya birlikte yoktur. L2 konumu CST preorder düğüm ordinalidir; L1 konumu TOKENS dizisindeki token ordinalidir; L0 ve dış öğelerde ikisi de yoktur. Konumlu kayıt için origin external olamaz. Visibility 0 private, 1 pub, 2 restricted; cfg 0 aktif, 1 pasif, 2 bilinmiyor; flags bitleri sırasıyla mut/ref/async/unsafe/const; origin 0 RA, 1 syntactic, 2 external. Kind sırasıyla 0–38: Crate, ExternCrate, Module, Fn, Method, AssocFn, Struct, Union, Enum, Variant, Field, TupleField, Trait, TraitAlias, Impl, TypeAlias, AssocType, AssocConst, Const, Static, Local, Param, SelfParam, ClosureParam, Label, Lifetime, TypeParam, ConstParam, MacroRules, ProcMacro, BuiltinMacro, MacroMetavar, BuiltinType, BuiltinAttr, ToolModule, DeriveHelper, ExternBlockItem, UseAlias, ExternalItem; liste 39 tür içerir (0–38). Dış öğelerin canonical_path metni crate adı, sürümü ve tam yolu içerir. ID önimgeleri §7.12'de tanımlanır. Paket çözümleyicisi kimliğin ve referansların yapısal geçerliliğini denetler; önimgeyi doğrulamak için gerekli semantik analiz girdilerinin yeniden elde edilmesi ayrı semantik doğrulamadır ve kaynak SHA-256 denetiminin yerine geçmez. Örnek boş tablo `00`.

### 7.7 OCCURRENCES (11)

`F || U(token_ordinal) || span || U(binding_tag) || U(binding) || U(role) || U(flags)`. Anahtar `(F,token_ordinal,span.start,span.end,role)`; span dosya başlangıcına göre mutlak bayt ofsetidir ve hedef tokenın tam bayt aralığı içinde kalır; tanımlayıcı alt aralığını belirtir. L2 token ordinali CST token sırası; L1 ordinali TOKENS dizisi sırasıdır. L0 için token veya OCCURRENCES kaydı yoktur; çözümlenmemiş durum IMPORT_REPORT tag 5 ile dosya düzeyinde bildirilir. binding_tag 0 sembol ID, 1 çözülmeme nedeni. Nedenler 0–9: OpaqueMacro, InactiveCfg, MissingDependency, ProcMacroDisabled, BuildScriptOutput, RaUnresolved, RaPanic, L1orL0File, Hygiene, GeneratedName. Roller 0–16: Def, Read, Write, ReadWrite, Borrow, MutBorrow, Call, Import, ReExport, TypeRef, TraitRef, PatternBind, FieldInit, FieldShorthand, FormatCapture, IntraDocLink, MacroInput (sonuncu 16). Flags bitleri sırayla in_macro_call, in_opaque, in_inactive_cfg, in_doc. Her tespit edilen geçiş bağlı ya da gerekçeli olmalıdır; ikisi birden değil. Örnek boş tablo `00`.

### 7.8 SCOPES (12)

`U(scope_id) || O(parent_scope_id) || F || span || U(kind) || V(symbol_id) || V(shadow_pair)`; `shadow_pair = U(new_symbol_id) || U(previous_symbol_id)`. Anahtar scope_id; kind 0 crate, 1 module, 2 item, 3 block, 4 match arm, 5 closure, 6 let sonrası. Sembol ID'leri artan, gölgeleme çiftleri sayısal tuple sırasındadır. Her context içinde önce kökler `(dosya ham yolu, span.start, span.end, kind)` sırasıyla, ardından her ebeveynin çocukları aynı anahtarla sıralı preorder gezilir; scope_id bu gezide sıfırdan boşluksuz atanır. Aynı ebeveyn altında aynı anahtar yasaktır. Ebeveyn ID daima çocuktan küçüktür. Ebeveyn yalnız aynı context içindedir; ebeveyn grafiği döngüsüzdür. Ebeveyn ve çocuk aynı F dosyasındaysa çocuğun spanı ebeveyn spanı içinde olmalıdır; farklı dosyalarda bayt spanı kapsama karşılaştırması yapılmaz. Her sembolün üst kapsamı ile üyelik karşılıklıdır. Örnek boş tablo `00`.

### 7.9 SEMANTIC_CACHE (13)

Yük `U(cache_version) || V(R)` biçimindedir; bu sürümde cache_version=1. Her R payload `U(context_id) || U(tag) || F || span || S(value)`; anahtar `(context_id,tag,F,span.start,span.end,value string baytları)`. Tag 0 çıkarılmış tür, 1 imza, 2 derive listesi girdisi, 3 makro açılım önizlemesi. Metin yalnız bilgi amaçlıdır, kaynak üretiminde kullanılmaz. Bölüm özeti doğrulandıktan sonra bilinmeyen cache_version içindeki yük çözümlenmeden tümü atlanır ve yeniden hesaplanır; kaynak üretimi etkilenmez. Tanınan sürümde hatalı kayıt reddedilir. Örnek sürüm 1 boş tablo `01 00`.

### 7.10 IMPORT_REPORT (14)

`U(tag) || payload`; anahtar tag ardından payload alanlarının kodlanmamış mantıksal tuple'ıdır: sayılar sayısal, yollar ham bayt, opsiyonel alanlar kodlanmış 0/yok ve id+1/var sayısal sırasıyla karşılaştırılır. Sıralamada payload ULEB baytları karşılaştırılmaz. Tag 0 düşüş: `F || U(from_level) || U(to_level) || U(reason) || O(byte_offset)`; seviye 2→1, 2→0 veya 1→0. Neden 0 parse doğrulama farkı, 1 derinlik sınırı, 2 lexer hatası, 3 geçersiz UTF-8, 4 lexer doğrulama farkı, 5 kaynak sınırı. Tag 1 atlanan özel dosya: `bytes(path) || U(kind)`; kind 0 FIFO, 1 soket, 2 cihaz. Tag 4 platformdan bağımsız ASCII büyük/küçük harf çakışması: `F(first) || F(second)`; first < second, her ikisinin tam yolları ASCII A–Z harfleri a–z ile değiştirilince eşittir. Bu tanı diğer dosya sistemi çakışmalarının yokluğunu garanti etmez; export kendi hedefinde tüm adları denetler. Tag 5 L0 dosyasında token düzeyi analiz yok: `F || U(reason)`; reason §7.7 L1orL0File=7 olmalıdır, anahtar `(5,F,reason)`; semantik analiz etkinse her `.rs` uzantılı L0 normal dosyası için tam bir kayıt gerekir; analiz kapalıysa tag 5 bulunmaz. Tag 6 UNKNOWN_KIND: `F || U(level) || U(position_kind) || U(ordinal)`; level 2 için position_kind 0 CST preorder düğümü, 1 CST token ordinalidir; level 1 için yalnız 1 TOKENS token ordinalidir. İşaret edilen kayıt kind=334 olmalıdır. Her kind=334 kaydı için tam bir tag 6 gerekir; L0 için bu kayıt yoktur. Anahtar `(6,F,level,position_kind,ordinal)` sayısal tuple sırasındadır. Tag 2 çözülemeyen neden sayısı: `U(reason) || U(count)` (§7.7 nedenleri); tag 3 sürüm: `S(tool) || S(version)`. Süre, iş parçacığı, host adı ve zaman damgası burada bulunmaz. Seviye dağılımı FILE_TABLE'dan sayılır. Örnek: birinci dosya 2→1, neden 1 ve fark bilinmiyor: `01 06 00 00 02 01 01 00`.

### 7.11 İlave bölüm içi örnekler

Bunlar tam paket değildir; referans verilen dosya, token, string ve context kayıtlarının var olduğu varsayılır. Sembol ID=0 yalnız alan kodlama örneğidir; §7.12 hash doğrulaması yapılmadan geçerli kimlik olarak kabul edilmez. Her örnekte ilk bayt kayıt sayısı, ikincisi payload uzunluğudur. Sayısal alanlar 128'den küçük olduğu için her biri tek bayttır.

- MANIFEST: F=0, Cargo.toml, bir girdi S=0 span=[0,1), dependency: `01 07 00 00 01 00 00 01 01`.
- SYMBOL_TABLE: context=0, id=0, Crate, ad=0, yol=0, tanım/kapsam yok, visibility/cfg/flags/origin=0: `01 0c 00 00 00 00 00 00 00 00 00 00 00 00`.
- OCCURRENCES: context=0, F=0, token=0, span=[0,1), çözülemeyen OpaqueMacro, MacroInput rolü, in_macro_call: `01 09 00 00 00 00 01 01 00 10 01`.
- SCOPES: context=0, scope=0, ebeveyn yok, F=0, span=[0,1), crate, üye ve gölge yok: `01 09 00 00 00 00 00 01 00 00 00`.
- SEMANTIC_CACHE: sürüm=1, context=0, tür, F=0, span=[0,1), S=0: `01 01 06 00 00 00 00 01 00`.
- IMPORT_REPORT: ASCII çakışma, F=0 ve F=1: `01 03 04 00 01`.

Diğer tek kayıt örnekleri (geçerli başvurular varsayılır):

- PROJECT_MODEL hedef tag 1: id=0, paket=0, lib, ad=0, kök=0, edition=2015: `01 07 01 00 00 00 00 00 01`.
- PROJECT_MODEL özellik tag 2: id=0, paket=0, ad=0, boş üyeler: `01 05 02 00 00 00 00`.
- PROJECT_MODEL yol bağımlılığı tag 3: id=0, paket=0, ad=0, hedef yok, yol=0: `01 06 03 00 00 00 00 00`.
- PROJECT_MODEL üyelik tag 4: id=0, F=0, hedef=0, modül yolu=0: `01 05 04 00 00 00 00`.
- PROJECT_MODEL bağlantı tag 5: id=0, F=0, span=[0,1), mod, hedef yok, argüman=0: `01 08 05 00 00 00 01 00 00 00`.
- IMPORT_REPORT tag 1: atlanan FIFO yolu a: `01 04 01 01 61 00`.
- IMPORT_REPORT tag 2: OpaqueMacro sayısı 1: `01 03 02 00 01`.
- IMPORT_REPORT tag 3: araç ve sürüm S=0: `01 03 03 00 00`.

- IMPORT_REPORT tag 5: L0 Rust F=0, neden=7: `01 03 05 00 07`.
- IMPORT_REPORT tag 6: L2 F=0, preorder düğüm ordinali 1 UNKNOWN_KIND: `01 05 06 00 02 00 01`.
- STRUCT_INDEX: F=0, class 2 preorder 0 span [0,5), ve onun class 13 alt düğümü preorder 1 span [2,3), her ikisi flags=0: `02 06 00 00 00 05 02 00 06 00 01 02 03 0d 00`.

### 7.12 Kimlik önimgeleri ve yeniden içe alma

Bu bölüm PLAN §6'nın paket v0.2 için kesin kodlamasıdır. `B(x)` §1 `bytes(x)`, `T(x)` §1 `text(x)`; [BLAKE3 belirtimi](https://github.com/BLAKE3-team/BLAKE3-specs/blob/master/blake3.pdf) standart, anahtarsız 32 baytlık varsayılan çıktıdır. `id64(preimage)` çıktının ilk sekiz baytını **little-endian** işaretsiz u64 olarak yorumlar ve paket alanında kanonik ULEB128 yazar. Çarpışmada iki ayrı önimgeye aynı ID atanamaz: içe alma `ID_COLLISION` hatasıyla durur; yeniden tuzlama, sıralamaya bağlı değiştirme veya sessiz birleştirme yoktur. Aynı kimlik farklı context'lerde aynı önimgeye sahipse aynı sayıyı taşır; context sınırı §7.1 uyarınca korunur.

Öğe önimgesi tam olarak ASCII `PRUST-ID-ITEM-02\0 || T(package_name) || U(target_kind) || path || U(namespace) || U(ordinal)`. `package_name` Cargo manifestindeki özgün UTF-8 paket adıdır, normalizasyon yoktur. target_kind §7.4 kodudur. `path = U(component_count) || component*`; bileşen `U(tag) || T(value)`; tag 0 modül/öğe adı, tag 1 impl imzası. İsimler RA'nın çözdüğü kaynak tanımlayıcı metnidir; ham `r#` öneki kaldırılır, Unicode normalizasyonu yapılmaz. Kök crate bu dizide boş yoldur. Bir impl bileşeni özgün `impl [Trait for] Type` başlığından `impl`, isteğe bağlı trait ve `for`, type tokenlarını kaynak sırasıyla alır; trivia, öznitelik ve gövde dışlanır; her token `T(token text)` olarak çerçevelenir ve `U(token_count)` ile öncelenir. Bu bayt dizisi lowercase hex ASCII olarak tag 1 `value` alanına yazılır. Örnek: `impl T` için token dizisi `02 04 69 6d 70 6c 01 54`, value `0204696d706c0154`. Generic parametreler, negatif impl işaretleri ve where koşulları varsa başlık token dizisinde korunur. Aynı imzalı impl bloklarının kaynak sırası ordinal ile ayrılır; `#n` görüntüde ordinaldir, hash'e ikinci kez metin olarak katılmaz.

Namespace 0 type, 1 value, 2 macro, 3 lifetime, 4 label ve 5 impl'dir. Aynı crate key, path ve namespace için ordinal 0'dan başlar; tanımlar `(ham göreli dosya yolu baytları, başlangıç byte offset, bitiş byte offset)` sırasındadır. Aynı anahtar ve span yinelenirse hata verilir. Farklı target adları aynı paket adı ve target türüne sahipse ve aynı path/namespace üretiyorsa bu kural collision grubunu oluşturur; key'e sessizce hedef adı eklenmez. Harici öğe için paket adı, target türü ve tam yol analiz girdisinden aynı kuralla elde edilemiyorsa sembol üretilmez, çözülmeme nedeni raporlanır.

Yerel sembol önimgesi `PRUST-ID-LOCAL-02\0 || U(owner_item_id) || T(name) || U(namespace) || U(ordinal)`; owner en yakın kapsayan öğe ID'si, ordinal aynı sahip/ad/namespace grubunda `(dosya yolu, başlangıç, bitiş)` sırasındaki sıfır tabanlı tanım sırasıdır. Lokal ve öğe ID alanı §7.6'daki ortak u64 alanıdır; çapraz domain çarpışması da hatadır. Önimgeler, context aynı nesneyi farklı bağlarla çözse dahi kaynak nesnesi için aynı seçilir.

Düğüm kimliği paket içi `(F, item_id, node_path)` üçlüsüdür. `F` son FILE_TABLE ID'si; `node_path = U(depth) || U(child_index)*`, öğe kökünden preorder CST'de doğrudan çocukların sıfır tabanlı konumlarıdır ve tokenlar da çocuk sayılır. Kök yol `00`'dır. v0.1'in `body.stmt[2]` gibi adlandırılmış adresi önce ilgili CST konumuna çözülür; bu dizi onun sayısal karşılığıdır. Düğüm için bu üçlü kimliktir; dosya taşıma veya öğe içi konum değişimi kimliği değiştirebilir. Düğümün canonical hash'i `H(ASCII PRUST-NODE-02\0 || U(record_count) || subtree_records)`; subtree_records preorder sırada her kayıt için `U(tag) || U(kind) || payload` biçimindedir; düğüm payload `U(child_count)`, token payload `bytes(tokenın gerçek UTF-8 baytları)`dır. Global STRING_POOL ID kullanılmaz. Eski revision veya expected_hash uyuşmazsa düzenleme reddedilir.

Revision 32 bayt `H(ASCII PRUST-REV-02\0 || tree_digest || T(rustc) || T(ra_ap) || U(kind_table_version))` değeridir. Bu fingerprint §2 başlığındaki değerlerdir; revision analiz bağlamını kapsamaz, semantik sonuçları karşılaştırırken context ayrıca eşleştirilmelidir.

Önımge örneği: paket `x`, hedef lib=0, yol `[fn f]` yani tek tag=0 bileşen `f`, namespace value=1, ordinal=0: `50 52 55 53 54 2d 49 44 2d 49 54 45 4d 2d 30 32 00 01 78 00 01 00 01 66 01 00`. Bu önimge örneğidir; BLAKE3 sonucu bağımsız DN-11 vektöründe hesaplanmalıdır. Yerel örnek owner=1, ad `x`, value namespace=1, ordinal=0 önimgesi: `50 52 55 53 54 2d 49 44 2d 4c 4f 43 41 4c 2d 30 32 00 01 01 78 01 00`.

Reimport eski ve yeni dosyaları içerik özetine göre karşılaştırır; aynı özet birden fazla eski/yeni yola karşılık geliyorsa taşımayı kesinleştirmez, adayları yol sırasıyla yan rapora yazar. Değişen dosyalar yeniden ayrıştırılır, etkilenen crate semantiği güncellenir; sonuç sıfırdan import ile aynı girdiler ve context için bayt eşit olmalıdır. Eski→yeni eşleme, korunan/yeni/silinen ve olası yeniden adlandırmalar yalnız paket dışı rapordadır; tahmin kimlikleri değiştirmez. T7'nin dokunulmayan dosyalarda %100 ve değişen dosyalarda değişmeyen öğelerde ≥%99 hedefleri ölçülecek ampirik hedeflerdir; ordinal veya yol değişimi nedeniyle otomatik garanti edilmez. Artımlı sonuç sıfırdan import ile uyuşmazsa etkilenen crate sıfırdan analiz edilir ve fark raporlanır.

## 8. İnceleme ve bağımsız vektörler

Bu inceleme adayı kilitli değildir. Temiz oda çözücü incelemesi ve bağımsız reviewer kararı beklenir; gerçek T1 altın vektörleri DN-11 görevidir. Temsili kayıt örnekleri ürün testi veya tamamlanmış vektör sayılmaz.

Ek kayıt örnekleri: tek boş blob `01 e3 b0 c4 42 98 fc 1c 14 9a fb f4 c8 99 6f b9 24 27 ae 41 e4 64 9b 93 4c a4 95 99 1b 78 52 b8 55 00 00` (count, SHA-256(boş), uzunluk ve parça sayısı). Boş blob ID 0’a işaret eden `a` adlı mode=0, edition=0 L0 dosyasının tek FILE_TABLE kaydı `01 01 61 00 00 00 00 00 e3 b0 c4 42 98 fc 1c 14 9a fb f4 c8 99 6f b9 24 27 ae 41 e4 64 9b 93 4c a4 95 99 1b 78 52 b8 55`. Bir baytlık `00` yükü için dizin girdisi (kind=2, critical=1, offset=100, len=1) `02 01 64 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`; bu tek başına tam paket değildir.

## Ek A. Sabit kind tablosu v1

Kaynak: [ra_ap_parser 0.0.372 generated.rs](https://docs.rs/crate/ra_ap_parser/0.0.372/source/src/syntax_kind/generated.rs); `ra_ap_syntax` SyntaxKind tipini yeniden dışa açar. Kaynağın HTML ikinci pre içeriği UTF-8 SHA-256 `5d36e9f20dae59bdddfbfc39db6c40f03ebf66f58454afd187d77743465da326`; aşağıdaki ilk 333 adın ASCII sıralı, her ad sonrası LF içeren listesi SHA-256 `e818433fa17d1fd62035ff744023c91d06c7137cd2fd502902b2f158f798fc59`. Sıralama yalnız başlangıç atamasında kullanılmıştır; sonraki sürümler yalnız sona ekler. 0 ayrılmıştır. EOF, TOMBSTONE, __LAST sentinel adları numara ayırır fakat serileştirilemez. ERROR hata kind’ıdır; UNKNOWN_KIND ayrı, eşlenmemiş yapıyı belirtir ve raporlanır.

RA sayısal discriminant değeri yazılmaz. Bu tablodaki token-only ID kümesi: `2-5,13,24-26,28-29,31-32,34-35,38,41-44,46-47,50,53,57-58,60-63,67,70-74,77-83,85,87,89-90,96-98,100-101,103,107,110,112,115-118,121,123,127,130-135,139-140,143,147,152-157,162,165,172-173,175-176,178-180,182,185,187-190,192,194-195,197-199,213-221,223-224,226-228,231-232,242,248,251-256,258-266,270-271,273,275,277-281,286-287,290,297,303,305,308-309,311,314,319,323,326-327,330,332,335`. Hem düğüm hem token: 91 ve 334. Yasak: 88, 284, 333. 1–335 aralığında bu üç kümenin dışındaki her ID node-only'dir. Aralık uçları dahildir. Tag ile uyuşmayan kategori, sentinel, 0 veya bilinmeyen ID reddedilir. L1 lexer türleri sabit anlamına göre token adlarına eşlenir; karşılığı olmayan metin UNKNOWN_KIND olarak kayıpsız metin ve raporla taşınır. Lexer sayısal değerleri yazılmaz.

| ID | Ad |
|---:|---|
| 1 | `ABI` |
| 2 | `ABSTRACT_KW` |
| 3 | `AMP` |
| 4 | `AMP2` |
| 5 | `AMPEQ` |
| 6 | `ARG_LIST` |
| 7 | `ARRAY_EXPR` |
| 8 | `ARRAY_TYPE` |
| 9 | `ASM_CLOBBER_ABI` |
| 10 | `ASM_CONST` |
| 11 | `ASM_DIR_SPEC` |
| 12 | `ASM_EXPR` |
| 13 | `ASM_KW` |
| 14 | `ASM_LABEL` |
| 15 | `ASM_OPERAND_EXPR` |
| 16 | `ASM_OPERAND_NAMED` |
| 17 | `ASM_OPTION` |
| 18 | `ASM_OPTIONS` |
| 19 | `ASM_REG_OPERAND` |
| 20 | `ASM_REG_SPEC` |
| 21 | `ASM_SYM` |
| 22 | `ASSOC_ITEM_LIST` |
| 23 | `ASSOC_TYPE_ARG` |
| 24 | `ASYNC_KW` |
| 25 | `AS_KW` |
| 26 | `AT` |
| 27 | `ATTR` |
| 28 | `ATT_SYNTAX_KW` |
| 29 | `AUTO_KW` |
| 30 | `AWAIT_EXPR` |
| 31 | `AWAIT_KW` |
| 32 | `BANG` |
| 33 | `BECOME_EXPR` |
| 34 | `BECOME_KW` |
| 35 | `BIKESHED_KW` |
| 36 | `BIN_EXPR` |
| 37 | `BLOCK_EXPR` |
| 38 | `BOX_KW` |
| 39 | `BOX_PAT` |
| 40 | `BREAK_EXPR` |
| 41 | `BREAK_KW` |
| 42 | `BUILTIN_KW` |
| 43 | `BYTE` |
| 44 | `BYTE_STRING` |
| 45 | `CALL_EXPR` |
| 46 | `CARET` |
| 47 | `CARETEQ` |
| 48 | `CAST_EXPR` |
| 49 | `CFG_ATOM` |
| 50 | `CFG_ATTR_KW` |
| 51 | `CFG_ATTR_META` |
| 52 | `CFG_COMPOSITE` |
| 53 | `CFG_KW` |
| 54 | `CFG_META` |
| 55 | `CFG_PRED_EXPR` |
| 56 | `CFG_PRED_PAT` |
| 57 | `CHAR` |
| 58 | `CLOBBER_ABI_KW` |
| 59 | `CLOSURE_EXPR` |
| 60 | `COLON` |
| 61 | `COLON2` |
| 62 | `COMMA` |
| 63 | `COMMENT` |
| 64 | `CONST` |
| 65 | `CONST_ARG` |
| 66 | `CONST_BLOCK_PAT` |
| 67 | `CONST_KW` |
| 68 | `CONST_PARAM` |
| 69 | `CONTINUE_EXPR` |
| 70 | `CONTINUE_KW` |
| 71 | `CRATE_KW` |
| 72 | `C_STRING` |
| 73 | `DEFAULT_KW` |
| 74 | `DEREF_KW` |
| 75 | `DEREF_PAT` |
| 76 | `DOC_COMMENT` |
| 77 | `DOLLAR` |
| 78 | `DOT` |
| 79 | `DOT2` |
| 80 | `DOT2EQ` |
| 81 | `DOT3` |
| 82 | `DO_KW` |
| 83 | `DYN_KW` |
| 84 | `DYN_TRAIT_TYPE` |
| 85 | `ELSE_KW` |
| 86 | `ENUM` |
| 87 | `ENUM_KW` |
| 88 | `EOF` |
| 89 | `EQ` |
| 90 | `EQ2` |
| 91 | `ERROR` |
| 92 | `EXPR_STMT` |
| 93 | `EXTERN_BLOCK` |
| 94 | `EXTERN_CRATE` |
| 95 | `EXTERN_ITEM_LIST` |
| 96 | `EXTERN_KW` |
| 97 | `FALSE_KW` |
| 98 | `FAT_ARROW` |
| 99 | `FIELD_EXPR` |
| 100 | `FINAL_KW` |
| 101 | `FLOAT_NUMBER` |
| 102 | `FN` |
| 103 | `FN_KW` |
| 104 | `FN_PTR_TYPE` |
| 105 | `FORMAT_ARGS_ARG` |
| 106 | `FORMAT_ARGS_EXPR` |
| 107 | `FORMAT_ARGS_KW` |
| 108 | `FOR_BINDER` |
| 109 | `FOR_EXPR` |
| 110 | `FOR_KW` |
| 111 | `FOR_TYPE` |
| 112 | `FRONTMATTER` |
| 113 | `GENERIC_ARG_LIST` |
| 114 | `GENERIC_PARAM_LIST` |
| 115 | `GEN_KW` |
| 116 | `GLOBAL_ASM_KW` |
| 117 | `GTEQ` |
| 118 | `IDENT` |
| 119 | `IDENT_PAT` |
| 120 | `IF_EXPR` |
| 121 | `IF_KW` |
| 122 | `IMPL` |
| 123 | `IMPL_KW` |
| 124 | `IMPL_RESTRICTION` |
| 125 | `IMPL_TRAIT_TYPE` |
| 126 | `INCLUDE_BYTES_EXPR` |
| 127 | `INCLUDE_BYTES_KW` |
| 128 | `INDEX_EXPR` |
| 129 | `INFER_TYPE` |
| 130 | `INLATEOUT_KW` |
| 131 | `INNER_DOC_COMMENT` |
| 132 | `INOUT_KW` |
| 133 | `INT_NUMBER` |
| 134 | `IN_KW` |
| 135 | `IS_KW` |
| 136 | `ITEM_LIST` |
| 137 | `KEY_VALUE_META` |
| 138 | `LABEL` |
| 139 | `LABEL_KW` |
| 140 | `LATEOUT_KW` |
| 141 | `LET_ELSE` |
| 142 | `LET_EXPR` |
| 143 | `LET_KW` |
| 144 | `LET_STMT` |
| 145 | `LIFETIME` |
| 146 | `LIFETIME_ARG` |
| 147 | `LIFETIME_IDENT` |
| 148 | `LIFETIME_PARAM` |
| 149 | `LITERAL` |
| 150 | `LITERAL_PAT` |
| 151 | `LOOP_EXPR` |
| 152 | `LOOP_KW` |
| 153 | `LTEQ` |
| 154 | `L_ANGLE` |
| 155 | `L_BRACK` |
| 156 | `L_CURLY` |
| 157 | `L_PAREN` |
| 158 | `MACRO_CALL` |
| 159 | `MACRO_DEF` |
| 160 | `MACRO_EXPR` |
| 161 | `MACRO_ITEMS` |
| 162 | `MACRO_KW` |
| 163 | `MACRO_PAT` |
| 164 | `MACRO_RULES` |
| 165 | `MACRO_RULES_KW` |
| 166 | `MACRO_STMTS` |
| 167 | `MACRO_TYPE` |
| 168 | `MATCH_ARM` |
| 169 | `MATCH_ARM_LIST` |
| 170 | `MATCH_EXPR` |
| 171 | `MATCH_GUARD` |
| 172 | `MATCH_KW` |
| 173 | `MAY_UNWIND_KW` |
| 174 | `METHOD_CALL_EXPR` |
| 175 | `MINUS` |
| 176 | `MINUSEQ` |
| 177 | `MODULE` |
| 178 | `MOD_KW` |
| 179 | `MOVE_KW` |
| 180 | `MUT_KW` |
| 181 | `MUT_RESTRICTION` |
| 182 | `NAKED_ASM_KW` |
| 183 | `NAME` |
| 184 | `NAME_REF` |
| 185 | `NEQ` |
| 186 | `NEVER_TYPE` |
| 187 | `NEWLINE` |
| 188 | `NOMEM_KW` |
| 189 | `NORETURN_KW` |
| 190 | `NOSTACK_KW` |
| 191 | `NOT_NULL` |
| 192 | `NULL_KW` |
| 193 | `OFFSET_OF_EXPR` |
| 194 | `OFFSET_OF_KW` |
| 195 | `OPTIONS_KW` |
| 196 | `OR_PAT` |
| 197 | `OUTER_DOC_COMMENT` |
| 198 | `OUT_KW` |
| 199 | `OVERRIDE_KW` |
| 200 | `PARAM` |
| 201 | `PARAM_LIST` |
| 202 | `PARENTHESIZED_ARG_LIST` |
| 203 | `PAREN_EXPR` |
| 204 | `PAREN_PAT` |
| 205 | `PAREN_TYPE` |
| 206 | `PATH` |
| 207 | `PATH_EXPR` |
| 208 | `PATH_META` |
| 209 | `PATH_PAT` |
| 210 | `PATH_SEGMENT` |
| 211 | `PATH_TYPE` |
| 212 | `PATTERN_TYPE` |
| 213 | `PATTERN_TYPE_KW` |
| 214 | `PERCENT` |
| 215 | `PERCENTEQ` |
| 216 | `PIPE` |
| 217 | `PIPE2` |
| 218 | `PIPEEQ` |
| 219 | `PLUS` |
| 220 | `PLUSEQ` |
| 221 | `POUND` |
| 222 | `PREFIX_EXPR` |
| 223 | `PRESERVES_FLAGS_KW` |
| 224 | `PRIV_KW` |
| 225 | `PTR_TYPE` |
| 226 | `PUB_KW` |
| 227 | `PURE_KW` |
| 228 | `QUESTION` |
| 229 | `RANGE_EXPR` |
| 230 | `RANGE_PAT` |
| 231 | `RAW_KW` |
| 232 | `READONLY_KW` |
| 233 | `RECORD_EXPR` |
| 234 | `RECORD_EXPR_FIELD` |
| 235 | `RECORD_EXPR_FIELD_LIST` |
| 236 | `RECORD_FIELD` |
| 237 | `RECORD_FIELD_LIST` |
| 238 | `RECORD_PAT` |
| 239 | `RECORD_PAT_FIELD` |
| 240 | `RECORD_PAT_FIELD_LIST` |
| 241 | `REF_EXPR` |
| 242 | `REF_KW` |
| 243 | `REF_PAT` |
| 244 | `REF_TYPE` |
| 245 | `RENAME` |
| 246 | `REST_PAT` |
| 247 | `RETURN_EXPR` |
| 248 | `RETURN_KW` |
| 249 | `RETURN_TYPE_SYNTAX` |
| 250 | `RET_TYPE` |
| 251 | `R_ANGLE` |
| 252 | `R_BRACK` |
| 253 | `R_CURLY` |
| 254 | `R_PAREN` |
| 255 | `SAFE_KW` |
| 256 | `SELF_KW` |
| 257 | `SELF_PARAM` |
| 258 | `SELF_TYPE_KW` |
| 259 | `SEMICOLON` |
| 260 | `SHEBANG` |
| 261 | `SHL` |
| 262 | `SHLEQ` |
| 263 | `SHR` |
| 264 | `SHREQ` |
| 265 | `SLASH` |
| 266 | `SLASHEQ` |
| 267 | `SLICE_PAT` |
| 268 | `SLICE_TYPE` |
| 269 | `SOURCE_FILE` |
| 270 | `STAR` |
| 271 | `STAREQ` |
| 272 | `STATIC` |
| 273 | `STATIC_KW` |
| 274 | `STMT_LIST` |
| 275 | `STRING` |
| 276 | `STRUCT` |
| 277 | `STRUCT_KW` |
| 278 | `SUPER_KW` |
| 279 | `SYM_KW` |
| 280 | `THIN_ARROW` |
| 281 | `TILDE` |
| 282 | `TOKEN_TREE` |
| 283 | `TOKEN_TREE_META` |
| 284 | `TOMBSTONE` |
| 285 | `TRAIT` |
| 286 | `TRAIT_KW` |
| 287 | `TRUE_KW` |
| 288 | `TRY_BLOCK_MODIFIER` |
| 289 | `TRY_EXPR` |
| 290 | `TRY_KW` |
| 291 | `TUPLE_EXPR` |
| 292 | `TUPLE_FIELD` |
| 293 | `TUPLE_FIELD_LIST` |
| 294 | `TUPLE_PAT` |
| 295 | `TUPLE_STRUCT_PAT` |
| 296 | `TUPLE_TYPE` |
| 297 | `TYPEOF_KW` |
| 298 | `TYPE_ALIAS` |
| 299 | `TYPE_ANCHOR` |
| 300 | `TYPE_ARG` |
| 301 | `TYPE_BOUND` |
| 302 | `TYPE_BOUND_LIST` |
| 303 | `TYPE_KW` |
| 304 | `TYPE_PARAM` |
| 305 | `UNDERSCORE` |
| 306 | `UNDERSCORE_EXPR` |
| 307 | `UNION` |
| 308 | `UNION_KW` |
| 309 | `UNSAFE_KW` |
| 310 | `UNSAFE_META` |
| 311 | `UNSIZED_KW` |
| 312 | `USE` |
| 313 | `USE_BOUND_GENERIC_ARGS` |
| 314 | `USE_KW` |
| 315 | `USE_TREE` |
| 316 | `USE_TREE_LIST` |
| 317 | `VARIANT` |
| 318 | `VARIANT_LIST` |
| 319 | `VIRTUAL_KW` |
| 320 | `VISIBILITY` |
| 321 | `VISIBILITY_INNER` |
| 322 | `WHERE_CLAUSE` |
| 323 | `WHERE_KW` |
| 324 | `WHERE_PRED` |
| 325 | `WHILE_EXPR` |
| 326 | `WHILE_KW` |
| 327 | `WHITESPACE` |
| 328 | `WILDCARD_PAT` |
| 329 | `YEET_EXPR` |
| 330 | `YEET_KW` |
| 331 | `YIELD_EXPR` |
| 332 | `YIELD_KW` |
| 333 | `__LAST` |
| 334 | `UNKNOWN_KIND` |
| 335 | `BOM` |

## Ek B. DN-11 bağımsız vektör kataloğu (henüz üretilmedi)

Her kayıt ve bölüm için elle hesaplı bayt açıklaması, tam paket hex ve bağımsız Python çözücü ile Rust kodlayıcı karşılaştırması gerekir. Asgari örnekler: boş proje; boş `.rs`; `fn main(){}`; yorum; CRLF; BOM; ham ikili dosya; symlink; boş dizin; UTF-8 olmayan yol; L1 ve L2; boş blob, 1 MiB, 1 MiB + 1 blob; geçersiz ULEB, bölüm özeti, offset, kind, sentinel, chunk ve ağaç özeti hataları. 7–14 türlerinin tüm kayıt varyantları ve çapraz referansları için de ayrı pozitif/negatif vektör gerekir. Bu katalog hazırlanmış vektör veya geçilmiş T1 testi değildir.

DN-11 bağımsız çözücü FILE_TABLE ve tree_digest denetiminde §1 ve §4 SHA-256 kullanır; semantik kayıtların alan, tür ve referanslarını doğrular, BLAKE3 kimliklerini yeniden türetmesi bu görevin şartı değildir.
