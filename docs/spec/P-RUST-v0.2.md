# P-Rust v0.2 — dönüştürücü ikili biçimi (KISMİ TASLAK)

**Durum:** İncelenmemiş kısmi taslak. Bu dilim yalnız konteyner, dosya ağacı ve L0/L1/L2 bayt geri üretimini tanımlar. Semantik (§5–6), diğer bölüm yükleri, platformlar arası T6 sözleşmesi, sabit kind tablosu ve bağımsız altın vektörler tamamlanmamıştır. Bu belge kapı veya uygulanabilir tam spec onayı değildir. D13, D14 ve v0.1 kilitli kalır. D14 uyarınca v0.1'in Ret sınıfı reddedilmeden opak taşınır.

## 1. Kodlama ve sınırlar

Bir `U` işaretsiz 64 bit tamsayının en kısa ULEB128 kodudur: bayt başına düşük 7 bit, yüksek bit devam; en çok 10 bayt, onuncu bayt yalnız `00` veya `01` olabilir. Gereksiz sıfır üst grup, taşma, kesik kodlama ve uzunluk aşımı reddedilir. `bytes = U(n) || n bayt`; `text = bytes` ve geçerli UTF-8 zorunludur. `H(x)` SHA-256'nın 32 ham baytıdır. Sabit baytlar dışında sayılar `U`'dur; byte order gerektiren sabit genişlikli sayı yoktur. Okuyucu `offset + len` taşmasını, EOF dışını ve adreslenemeyen boyutları ayırma yapmadan reddeder. Kaynak ve dizi uzunlukları `u64` ile sınırlıdır; uygulama daha düşük kaynak sınırı koyabilir fakat bunu sınır hatası olarak bildirir, veriyi sessiz kesmez.

Kimlikler sıfır tabanlıdır. `optional_id`: `U(0)` yok, `U(id+1)` var; `id=u64::MAX` kullanılamaz. Bütün kayıtların içindeki uzunluklar yükün sınırları içinde tam tüketilmelidir; artık bayt hatadır.

## 2. Başlık ve bölüm dizini

Dosyanın ilk 8 baytı `50 52 55 53 54 30 32 00` (`PRUST02\0`). Ardından sırasıyla `U(major=0)`, `U(minor=2)`, `text(rustc sürümü)`, `text(ra_ap sürümü)`, `U(kind_tablosu_sürümü)`, 32 bayt `tree_digest`, `U(hariç_tutma_sayısı)` ve byte sırasına göre kesin artan, tekrarsız `bytes(göreli yol)` girdileri, sonra `U(dizin_sayısı)` ve dizin girdileri gelir. Hariç tutma yolları §4 yol kurallarını uygular. `.git/` ve workspace `target/` varsayılan olarak listelenir; kök içindeki `CARGO_TARGET_DIR` de listelenir. `.gitignore` ancak açık seçenekle uygulanır; bu seçeneğin sonucundaki dışlamalar listeye yazılır.

Dizin girdisi sırasıyla `U(kind) || U(flags) || U(offset) || U(len) || H(yük)`; offset dosya başlangıcından mutlak bayt konumu, uzunluk yalnız yük baytlarıdır. `flags` bit 0 kritik, diğer bitler sıfırdır. Türler kesin artan, tekrarsızdır; her tür en çok bir bölüm taşır. Yükler dizin sırasıyla, başlığın hemen ardından bitişik yerleşir: ilk offset dizinin sonu, sonraki offset öncekinin sonudur ve son yük EOF'ta biter. Boş yük de SHA-256 ile doğrulanır. Böylece çakışma, boşluk, sonda veri ve yinelenen bölüm reddedilir. Yazar offsetleri kod uzunlukları sabit noktaya ulaşıncaya kadar hesaplar; birden fazla geçerli yerleşim oluşmaz.

Tür kodları: 1 HEADER (dizin girdisi değil, yukarıdaki önek); 2 STRING_POOL; 3 BLOB_STORE; 4 FILE_TABLE; 5 CST; 6 TOKENS; 7 STRUCT_INDEX; 8 PROJECT_MODEL; 9 MANIFEST; 10 SYMBOL_TABLE; 11 OCCURRENCES; 12 SCOPES; 13 SEMANTIC_CACHE; 14 IMPORT_REPORT. 2–6 kritik ve zorunludur, boş olsalar da bulunurlar. 13 kritik değildir. 7–12 ve 14'ün yükleri ve zorunlulukları sonraki dilimde tanımlanacaktır; bu taslak bunların bayt düzenini tamamlanmış saymaz. Dizin türü 1 geçersizdir. Her yük hash'i tüketilmeden önce doğrulanır. Bilinmeyen kritik tür reddedilir; bilinmeyen kritik olmayan tür atlanır. Farklı major reddedilir; daha yeni minor ancak bilinmeyen kritik olmayan bölümler atlanarak kabul edilir. Tanınmayan flags biti reddedilir. Kind tablosu sürümü okuyucunun desteklediğinden yeniyse kullanılan bilinmeyen kind reddedilir; bilinen tüm kind'lar için okuma mümkündür.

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

L2 CST tokenları, L1 token dizisi veya L0 blob'u dosyanın özgün baytlarını üretir; kayıtta content hash uyuşmazlığı hatadır. İçe almada L2 doğrulaması başarısızsa L1, o da başarısızsa L0 denenir. Hatalı sözdizimi kayıpsızsa L2 kalabilir; ParseError olarak opaktır. Nightly sözdizimi, makrolar, unsafe, extern, union ve diğer D14 opak sınıfları kaynak baytlarını korur; opaklık indeksindeki ayrıntılar sonraki dilimdedir. BOM ve shebang kayıpsız token metni olarak kalır. Her düşüş, nedeni ve ilk farkı IMPORT_REPORT'a kaydedilir; rapor düzeni henüz tanımlanmamıştır.

## 6. Elle hesaplanan kayıt örnekleri

Bunlar bölüm içi örneklerdir, tam paket veya bağımsız altın vektör değildir. `U(0)=00`, `U(127)=7f`, `U(128)=80 01`, `U(624485)=e5 8e 26`; `80 00` kanonik olmadığı için reddedilir. Boş STRING_POOL `00`; tek `a` içeren havuz `01 01 61`. Bir L1 chunk (file ID 0, bir token, kind 2, string ID 0): `01 00 01 02 00`. Bir L2 chunk (file ID 0, iki kayıt, kök kind 1 tek çocuk, token kind 2 string ID 0): `01 00 02 00 01 01 01 02 00`. Boş ağacın digest preimage'i ASCII `PRUST-TREE-02\0` ve `00`: `50 52 55 53 54 2d 54 52 45 45 2d 30 32 00 00`.

## 7. Sonraki dilimler ve açık konu

§§5–6 semantik kayıtları, diğer bölüm yükleri, T6 analiz hedefi ve paket sözleşmesi, kind tablosu ve bağımsız vektörler tamamlanmadan bu taslak kilitlenmez. Aynı son proje ağacından üretilen paketin determinizmi ile geçmiş boyunca sembol kimliği kararlılığı ayrı ölçümlerdir; ikincisi deneysel T7 ölçütüdür ve bu dilimde kodlanmamıştır. Eksik tasarım noktaları bağımsız çözücü ve reviewer tarafından değerlendirilmelidir.
