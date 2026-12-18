# P-Rust v0.2 — dönüştürücü ikili biçimi (KISMİ TASLAK)

**Durum:** İncelenmemiş kısmi taslak. Bu taslak konteyner, dosya ağacı, geri üretim ve bölüm kayıtlarının bir kısmını tanımlar. Kimliklerin tam türetilmesi, büyük blob parçalama, sabit kind tablosu ve bağımsız altın vektörler tamamlanmamıştır. Bu belge kapı veya uygulanabilir tam spec onayı değildir. D13, D14 ve v0.1 kilitli kalır. D14 uyarınca v0.1'in Ret sınıfı reddedilmeden opak taşınır.

## 1. Kodlama ve sınırlar

Bir `U` işaretsiz 64 bit tamsayının en kısa ULEB128 kodudur: bayt başına düşük 7 bit, yüksek bit devam; en çok 10 bayt, onuncu bayt yalnız `00` veya `01` olabilir. Gereksiz sıfır üst grup, taşma, kesik kodlama ve uzunluk aşımı reddedilir. `bytes = U(n) || n bayt`; `text = bytes` ve geçerli UTF-8 zorunludur. `H(x)` SHA-256'nın 32 ham baytıdır. Sabit baytlar dışında sayılar `U`'dur; byte order gerektiren sabit genişlikli sayı yoktur. Okuyucu `offset + len` taşmasını, EOF dışını ve adreslenemeyen boyutları ayırma yapmadan reddeder. Kaynak ve dizi uzunlukları `u64` ile sınırlıdır; uygulama daha düşük kaynak sınırı koyabilir fakat bunu sınır hatası olarak bildirir, veriyi sessiz kesmez.

Kimlikler sıfır tabanlıdır. `optional_id`: `U(0)` yok, `U(id+1)` var; `id=u64::MAX` kullanılamaz. Bütün kayıtların içindeki uzunluklar yükün sınırları içinde tam tüketilmelidir; artık bayt hatadır.

## 2. Başlık ve bölüm dizini

Dosyanın ilk 8 baytı `50 52 55 53 54 30 32 00` (`PRUST02\0`). Ardından sırasıyla `U(major=0)`, `U(minor=2)`, `text(rustc sürümü)`, `text(ra_ap sürümü)`, `U(kind_tablosu_sürümü)`, 32 bayt `tree_digest`, `U(hariç_tutma_sayısı)` ve byte sırasına göre kesin artan, tekrarsız `bytes(göreli yol)` girdileri, sonra §7.1 analiz bağlamı ve `U(dizin_sayısı)` ve dizin girdileri gelir. Hariç tutma yolları §4 yol kurallarını uygular. `.git/` ve workspace `target/` varsayılan olarak listelenir; kök içindeki `CARGO_TARGET_DIR` de listelenir. `.gitignore` ancak açık seçenekle uygulanır; bu seçeneğin sonucundaki dışlamalar listeye yazılır.

Dizin girdisi sırasıyla `U(kind) || U(flags) || U(offset) || U(len) || H(yük)`; offset dosya başlangıcından mutlak bayt konumu, uzunluk yalnız yük baytlarıdır. `flags` bit 0 kritik, diğer bitler sıfırdır. Türler kesin artan, tekrarsızdır; her tür en çok bir bölüm taşır. Yükler dizin sırasıyla, başlığın hemen ardından bitişik yerleşir: ilk offset dizinin sonu, sonraki offset öncekinin sonudur ve son yük EOF'ta biter. Boş yük de SHA-256 ile doğrulanır. Böylece çakışma, boşluk, sonda veri ve yinelenen bölüm reddedilir. Yazar offsetleri kod uzunlukları sabit noktaya ulaşıncaya kadar hesaplar; birden fazla geçerli yerleşim oluşmaz.

Tür kodları: 1 HEADER (dizin girdisi değil, yukarıdaki önek); 2 STRING_POOL; 3 BLOB_STORE; 4 FILE_TABLE; 5 CST; 6 TOKENS; 7 STRUCT_INDEX; 8 PROJECT_MODEL; 9 MANIFEST; 10 SYMBOL_TABLE; 11 OCCURRENCES; 12 SCOPES; 13 SEMANTIC_CACHE; 14 IMPORT_REPORT. 2–6 kritik ve zorunludur, boş olsalar da bulunurlar. 13 kritik değildir. 7–12 ve 14 zorunlu ve kritiktir; analiz yapılmadığında semantik bölümler sıfır kayıtlıdır. 13 isteğe bağlı ve kritik değildir. Her bilinen bölümün flags değeri bu kuralla tam eşleşir. Dizin türü 1 geçersizdir. Her yük hash'i tüketilmeden önce doğrulanır. Bilinmeyen kritik tür reddedilir; bilinmeyen kritik olmayan tür atlanır. Farklı major reddedilir; daha yeni minor ancak bilinmeyen kritik olmayan bölümler atlanarak kabul edilir. Tanınmayan flags biti reddedilir. Kind tablosu sürümü okuyucunun desteklediğinden yeniyse kullanılan bilinmeyen kind reddedilir; bilinen tüm kind'lar için okuma mümkündür.

## 3. Havuzlar ve sözdizim yükleri

`STRING_POOL`: `U(count)` ardından `count` kez `text(value)`. Değerler UTF-8 baytlarına göre kesin artan ve tekrarsızdır; ID sıra indeksidir. Boş string geçerlidir. Tek bölümde bu sıralama normatiftir; shard kodlaması bu sürüm diliminde tanımlanmaz.

`BLOB_STORE`: `U(count)` ardından `count` kez `H(data) || bytes(data)`. ID sıra indeksidir. Kayıtlar `(hash, data)` ikilisine göre sözlüksel bayt sırasındadır; aynı data yalnız bir kez bulunur, hash çakışması farklı veriyle olsa bile ikili sıra ve veri doğrulaması gerekir. Büyük veri bu sürümde tek kayıttır; parça kodlaması tanımlanmamıştır.

`CST`: `U(chunk_count)` ardından dosya tablosu ID'sine göre kesin artan chunk'lar: `U(file_id) || U(record_count) || record*`. Bir record `U(tag) || U(prust_kind) || U(arg)`; tag 0 düğüm, arg doğrudan çocuk sayısı; tag 1 token, arg STRING_POOL ID'sidir. `prust_kind <= 65535` ve tanımlı kind olmalıdır. İlk kayıt tek kök düğümdür; pre-order kayıtların çocuk sayıları tam kapanır, kalan veya eksik kayıt reddedilir. Token metinlerini pre-order sırasıyla birleştirmek dosyanın baytlarını verir. Her L2 dosyası için tam bir chunk vardır, başkası yoktur. Okuyucu açık yığın kullanır.

`TOKENS`: `U(chunk_count)` ardından artan dosya ID'li chunk'lar: `U(file_id) || U(token_count) || (U(prust_kind) || U(string_id))*`. Kind en çok 65535 ve tanımlıdır. Token metinleri sırayla birleştirilir. Her L1 dosyası için bir chunk, diğer dosyalar için hiç chunk yoktur. Her başvuru aralık içinde olmalıdır.

## 4. Dosyalar ve ağaç özeti

`FILE_TABLE`: `U(count)` sonra ham yol bayt sırasına göre kesin artan girdiler. Her girdi: `bytes(path) || U(type) || U(mode) || payload`. Tür 0 normal dosya, 1 dizin, 2 sembolik bağdır; mode yalnız 0–4095 arasındadır. Kök kendisi tabloya girmez. Dosya payload: `U(level) || U(edition) || U(content_ref) || H(content)`. Level 0 L0, 1 L1, 2 L2; edition 0 bilinmiyor/uygulanmaz, 1=2015, 2=2018, 3=2021, 4=2024. L0 `content_ref` BLOB_STORE ID'sidir; L1/L2 için sıfırdır ve chunk dosya ID'siyle bulunur. Dizin payload boş; sembolik bağ payload `bytes(target)` ham bağ hedefidir. Hedef boş veya NUL içeremez; mutlak ya da `..` içeren hedefler veridir, içe almada izlenmez. Geri üretim içerik hash'i ile doğrulanır.

Yollar `/` ayırıcı kullanan boş olmayan, köke göreli ham baytlardır; NUL, boş bileşen, `.` ve `..` bileşeni, başta veya sonda `/` yasaktır. Her üst yol tabloda dizin olarak bulunur; bağ veya dosya altına girdi eklenemez. Bağlar izlenmez; boş dizinler korunur. Hedef dosya sisteminde temsil edilemeyen ad, bağ, mod veya büyük/küçük harf çakışması export'ta açık hata verir; veri yeniden adlandırılmaz. İçe alma hedef platformdaki vaka çakışmasını kaydeder. Hard link'ler ayrı dosyalar, zaman damgası ve uid/gid kapsam dışıdır. FIFO, soket ve cihazlar atlanır ve IMPORT_REPORT'ta kayıpsızlık istisnası olarak bildirilir.

`tree_digest = H(preimage)`, preimage tam olarak ASCII `PRUST-TREE-02\0` ardından `U(entry_count)` ve yol sırasındaki her girdi için `bytes(path) || U(type) || U(mode & 0o111) || value`. Normal dosya value `H(content)`; dizin value boş; bağ value `bytes(target)`. Sayılar §1 koduyla yazılır, ek ayırıcı veya sonlandırıcı yoktur. Export sonrası aynı özet yeniden hesaplanır. Özet yalnız çalıştırılabilir mod bitlerini kapsar; FILE_TABLE tam mode'u ayrıca taşır.

## 5. Geri üretim ve opaklık

L2 CST tokenları, L1 token dizisi veya L0 blob'u dosyanın özgün baytlarını üretir; kayıtta content hash uyuşmazlığı hatadır. İçe almada L2 doğrulaması başarısızsa L1, o da başarısızsa L0 denenir. Hatalı sözdizimi kayıpsızsa L2 kalabilir; ParseError olarak opaktır. Nightly sözdizimi, makrolar, unsafe, extern, union ve diğer D14 opak sınıfları kaynak baytlarını korur; opaklık indeksi §7.3 içindedir. BOM ve shebang kayıpsız token metni olarak kalır. Her düşüş, nedeni ve ilk farkı IMPORT_REPORT'a kaydedilir; rapor düzeni §7.10 içindedir.

## 6. Elle hesaplanan kayıt örnekleri

Bunlar bölüm içi örneklerdir, tam paket veya bağımsız altın vektör değildir. `U(0)=00`, `U(127)=7f`, `U(128)=80 01`, `U(624485)=e5 8e 26`; `80 00` kanonik olmadığı için reddedilir. Boş STRING_POOL `00`; tek `a` içeren havuz `01 01 61`. Bir L1 chunk (file ID 0, bir token, kind 2, string ID 0): `01 00 01 02 00`. Bir L2 chunk (file ID 0, iki kayıt, kök kind 1 tek çocuk, token kind 2 string ID 0): `01 00 02 00 01 01 01 02 00`. Boş ağacın digest preimage'i ASCII `PRUST-TREE-02\0` ve `00`: `50 52 55 53 54 2d 54 52 45 45 2d 30 32 00 00`.

## 7. Analiz bağlamı ve indeks bölümleri (taslak)

### 7.1 Ortak kurallar ve analiz bağlamı

Başlıkta hariç tutma listesinden sonra sırasıyla `text(target) || U(option_flags) || U(feature_count) || text(feature)* || U(cfg_count) || text(cfg)*` yer alır. Target, analiz için açık seçilmiş normalize Rust hedef triple'ıdır (küçük harfli ASCII, `-` ayrımlı; boş olamaz); otomatik varsayılan içe alma anında ana makine hedefi seçilerek bu alana yazılır. `option_flags`: bit 0 varsayılan özellikler, bit 1 semantik analiz, bit 2 build script, bit 3 proc-macro, bit 4 gitignore kullanımı; diğer bitler sıfır. Özellikler ve cfg öğeleri UTF-8 bayt sırasıyla kesin artan, tekrarsız, boş olmayan metinlerdir. Her cfg öğesi araç tarafından kullanılan tam `key` veya `key="value"` metnidir; aynı metin aynı anlama gelmelidir. Çoklu cfg matrisi henüz bu taslakta tanımlı değildir; tek bağlamdan fazlasını isteyen yazar hata verir, sessizce birleştirmez.

T6 tam paket bayt karşılaştırması için yakalanan ağaç ve tam mode bitleri, dışlama listesi, rustc/RA/kind sürümleri, seçilen target ve tüm seçenekler, analiz girdileri ve bağımlılık içerikleri aynı olmalıdır. İş parçacığı sayısı ve çalıştıran makine bilgisi pakete yazılmaz. Aynı kaynak için farklı target veya özellikler farklı paket üretebilir. `tree_digest` yalnız §4 kaynak ağacından hesaplanır; analiz bağlamı ve yan bilgilerden bağımsızdır. İki makinenin kendi varsayılan hedefleri farklıysa karşılaştırmada aynı hedef açık seçilir. Sıfırdan import ve reimport aynı son ağaç, sürümler ve analiz girdilerinde eşit paket üretmelidir; tarihsel eski→yeni eşleme paket dışı rapordur. PLAN §9.8 kimlik kararlılığı ayrıca ölçülen hedeftir; aynı adlı öğe eklenince kaynak sırası değişebilir, bu hedefin her girdi için garanti olduğu iddia edilmez.

Aşağıda `S` STRING_POOL ID'si, `F` FILE_TABLE ID'si, `B` BLOB_STORE ID'si, `O(x)` optional ID, `V(x)` ise `U(count)` ardından count adet x demektir. ID'ler sıra indeksleridir; tüm referanslar aralıkta olmalı, dosya konumları ilgili dosya içinde olmalı, listeler belirtilen sırada ve yinelenmesiz olmalıdır. `span = U(start) || U(end)` yarı açık kaynak bayt aralığıdır: start ≤ end ≤ dosya uzunluğu. L2 düğüm ordinali CST preorder kayıt indeksi, token ordinali yalnız tokenları sayan sıfır tabanlı indeksidir. Kayıt dizileri için `R = U(byte_length) || payload`; kayıt yükü tam tüketilir. Bilinmeyen enum veya bayrak biti reddedilir. Boş diziler `00` kodlanır.

### 7.2 Sıralama ve bölüm varlığı

7–12 ve 14 her pakette mevcut ve kritik, 13 varsa kritik olmayan bir bölümdür. Her bölüm `V(R)` biçimindedir. Sıra aşağıda tanımlanan anahtara göre kesin artandır; aynı anahtar yinelenemez. Alanların tümü verilen sırada U ile kodlanır; yalnız `span` iki U'dur. Tanımlanmayan bitler ve eksik veya ters referanslar hatadır. `--no-sema` seçeneğinde 10–12 boş olmalı ve 13 bulunmamalıdır. Boş yük örneği her bölüm için `00`'dır.

### 7.3 STRUCT_INDEX (7)

Kayıt: `F || U(node_ordinal) || span || U(class) || U(flags)`. Anahtar `(F,node_ordinal,class)`; hedef L2 düğümü olmalı, span düğümün tokenlarının tam aralığıdır. Class: 0 yapısal, 1 makro, 2 yarı opak makro, 3 unsafe, 4 union, 5 raw pointer, 6 extern/FFI, 7 öznitelik, 8 yorum/trivia, 9 InlineAsm, 10 NightlySyntax, 11 ParseError, 12 EditionLegacy. Flags bit 0 opaktır; bit 1 yalnız tüm bölge değiştirilebilir. 1 ve 3–12 için iki bit de 1; 0 için sıfırdır. 2 için bitler sıfırdır ve yalnız doğrulanmış ifade argümanları düzenlenebilir; başarısız çözüm sınıf 1'e döner. Opak ebeveynin içindeki indeksler bağımsız düzenleme izni vermez. Tek örnek: birinci dosyada ilk düğüm, boş span, class 0 flags 0: `01 06 00 00 00 00 00 00`.

### 7.4 PROJECT_MODEL (8)

Kayıt `U(tag) || payload`; anahtar `(tag, payload'daki ilk ID)`. Tag 0 paket: `U(id) || S(name) || S(version) || F(manifest) || U(edition)`; 1 hedef: `U(id) || U(package_id) || U(kind) || S(name) || F(root_file) || U(edition)`; hedef kind 0 lib, 1 bin, 2 test, 3 bench, 4 example, 5 build. Tag 2 özellik: `U(id) || U(package_id) || S(name) || V(S)`; üyeler string bayt sırasındadır. Tag 3 yol bağımlılığı: `U(id) || U(package_id) || S(name) || O(package_id) || S(path)`, hedef yoksa optional sıfırdır. Tag 4 dosya-modül üyeliği: `U(id) || F || U(target_id) || S(module_path)`. Tag 5 bağlantı: `U(id) || F(source) || span || U(kind) || O(F(target)) || S(raw_argument)`; kind 0 mod, 1 path attribute, 2 include, 3 include_str, 4 include_bytes, 5 doc include_str. Eksik hedef `O=0`; ham argüman yine korunur. Her tag için ID 0'dan boşluksuz artar; kayıtlar oluşturulmadan önce kaynak anahtarına göre sıralanır. Örnek boş model `00`; tek etiket 0 kaydı payload `00 00 00 00 00 01` ise bölüm `01 06 00 00 00 00 00 01` (başvurulan havuzlar ve manifest mevcut olmak koşuluyla).

### 7.5 MANIFEST (9)

`F || U(kind) || V(entry)`; anahtar F. Kind 0 Cargo.toml, 1 Cargo.lock, 2 .cargo/config, 3 rust-toolchain. Her `entry = S(key_path) || span || U(value_kind)`; anahtar `(key_path string baytları, span.start, span.end)`. Value_kind 0 diğer/ham, 1 dependency, 2 dev-dependency, 3 build-dependency, 4 workspace. Span manifest dosyasındaki özgün baytları gösterir, metin yeniden serileştirilmez. Tüm yakalanan Cargo.toml dosyaları birer kayıt taşır; diğer belirtilen dosyalar varsa indekslenir. Örnek F=0, Cargo.toml, boş indeks: `01 03 00 00 00`.

### 7.6 SYMBOL_TABLE (10)

`U(symbol_id) || U(kind) || S(name) || S(canonical_path) || O(F(def_file)) || O(node_ordinal) || O(scope_id) || U(visibility) || U(cfg) || U(flags) || U(origin)`. Anahtar symbol_id; ID u64'dür ve çakışma reddedilir. Def dosyası ve düğümü birlikte mevcut veya birlikte yoktur. Visibility 0 private, 1 pub, 2 restricted; cfg 0 aktif, 1 pasif, 2 bilinmiyor; flags bitleri sırasıyla mut/ref/async/unsafe/const; origin 0 RA, 1 syntactic, 2 external. Kind sırasıyla 0–39: Crate, ExternCrate, Module, Fn, Method, AssocFn, Struct, Union, Enum, Variant, Field, TupleField, Trait, TraitAlias, Impl, TypeAlias, AssocType, AssocConst, Const, Static, Local, Param, SelfParam, ClosureParam, Label, Lifetime, TypeParam, ConstParam, MacroRules, ProcMacro, BuiltinMacro, MacroMetavar, BuiltinType, BuiltinAttr, ToolModule, DeriveHelper, ExternBlockItem, UseAlias, ExternalItem; liste 39 tür içerir (0–38). Dış öğelerin canonical_path metni crate adı, sürümü ve tam yolu içerir. ID türetiminin tam byte önimgesi bu taslakta açık konudur; §6.1 PLAN formülünün bağlayıcılığı sürer. Örnek boş tablo `00`.

### 7.7 OCCURRENCES (11)

`F || U(token_ordinal) || span || U(binding_tag) || U(binding) || U(role) || U(flags)`. Anahtar `(F,token_ordinal,span.start,span.end,role)`; span token içinde tanımlayıcı alt aralığıdır. binding_tag 0 sembol ID, 1 çözülmeme nedeni. Nedenler 0–9: OpaqueMacro, InactiveCfg, MissingDependency, ProcMacroDisabled, BuildScriptOutput, RaUnresolved, RaPanic, L1orL0File, Hygiene, GeneratedName. Roller 0–15: Def, Read, Write, ReadWrite, Borrow, MutBorrow, Call, Import, ReExport, TypeRef, TraitRef, PatternBind, FieldInit, FieldShorthand, FormatCapture, IntraDocLink, MacroInput (sonuncu 16). Flags bitleri sırayla in_macro_call, in_opaque, in_inactive_cfg, in_doc. Her tespit edilen geçiş bağlı ya da gerekçeli olmalıdır; ikisi birden değil. Örnek boş tablo `00`.

### 7.8 SCOPES (12)

`U(scope_id) || O(parent_scope_id) || F || span || U(kind) || V(symbol_id) || V(shadow_pair)`; `shadow_pair = U(new_symbol_id) || U(previous_symbol_id)`. Anahtar scope_id; kind 0 crate, 1 module, 2 item, 3 block, 4 match arm, 5 closure, 6 let sonrası. Sembol ID'leri artan, gölgeleme çiftleri sözlüksel artandır. Ebeveyn grafiği döngüsüzdür; her sembolün üst kapsamı ile üyelik karşılıklıdır. Örnek boş tablo `00`.

### 7.9 SEMANTIC_CACHE (13)

`U(tag) || F || span || S(value)`; anahtar `(tag,F,span.start,span.end,value string baytları)`. Tag 0 çıkarılmış tür, 1 imza, 2 derive listesi girdisi, 3 makro açılım önizlemesi. Metin yalnız bilgi amaçlıdır, kaynak üretiminde kullanılmaz. Bilinmeyen sürümde veya yokluğunda yeniden hesaplanabilir. Örnek boş tablo `00`.

### 7.10 IMPORT_REPORT (14)

`U(tag) || payload`; anahtar `(tag, payload'ın kanonik baytları)`. Tag 0 düşüş: `F || U(from_level) || U(to_level) || U(reason) || O(byte_offset)`; seviye 2→1, 2→0 veya 1→0. Neden 0 parse doğrulama farkı, 1 derinlik sınırı, 2 lexer hatası, 3 geçersiz UTF-8, 4 lexer doğrulama farkı, 5 kaynak sınırı. Tag 1 atlanan özel dosya: `bytes(path) || U(kind)`; kind 0 FIFO, 1 soket, 2 cihaz. Tag 2 çözülemeyen neden sayısı: `U(reason) || U(count)` (§7.7 nedenleri); tag 3 sürüm: `S(tool) || S(version)`. Süre, iş parçacığı, host adı ve zaman damgası burada bulunmaz. Seviye dağılımı FILE_TABLE'dan sayılır. Örnek: birinci dosya 2→1, neden 1 ve fark bilinmiyor: `01 06 00 00 02 01 01 00`.

## 8. Tamamlanmamış konular

Bu belge kilitli değildir. Kind tablosu, tüm kayıt türlerinin bağımsız hesaplanmış hex örnekleri ve T1 altın vektörleri; büyük blob parçalama; kimlik önimgelerinin tam bayt tanımı; cfg matrisi ve sürümlenmiş semantik payload uyumluluğu daha sonraki dilimlerde gereklidir. Taslak henüz bağımsız çözücü için yeterli değildir. Yukarıdaki 7–14 kayıtları için gözden geçirme gereklidir; yalnız sıfır veya temsili kayıt örnekleri tamamlanmış vektör sayılmaz.
