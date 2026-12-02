> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](../decisions/D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# P/0.2 → JavaScript inceleme akışı

Bu deneysel akış, yapılandırılmış bir P/0.2 programını ve değişiklik önerisini doğrular, JavaScript kaynağındaki farkı gösterir ve ayrı bir kabul adımında yeni program dosyası üretir. Mevcut program dosyasının üzerine yazmaz. JavaScript çıktısı doğrulanmamış deneysel bir hedeftir; kaynak üretilmesi, davranışın eşdeğer olduğunu göstermez.

Türkçe isteğin kendisi tek başına değişiklik üretmez. Bir model veya başka bir sağlayıcı isteği P/0.2 önerisine çevirmelidir. Aşağıdaki ilk örnekte modeli taklit eden elle hazırlanmış bir öneri kullanılır; bu, Türkçe anlama testi değildir.

Komutları depo kökünden çalıştırın. Tüm `--output` yolları yeni olmalıdır; var olan dosya değiştirilmez. Çalışma dosyaları ürün verisiyse onları ve geçmişini kendiniz koruyun.

## Tek JavaScript fonksiyonunu içe alma

Desteklenen bir JavaScript fonksiyonunu doğrudan ortak programa almak için kaynakla birlikte parametre ve dönüş türlerini belirten bir JSON dosyası verin. Örneğin `function twice(x) { return x * 2; }` içeren `input.js` için `signature.json` içeriği `{"params":["f64"],"returns":"f64"}` olabilir:

```sh
python3 -m language_core import-javascript-v02 input.js signature.json \
  --entry twice --output program.json
python3 -m language_core emit-javascript-v02 program.json --output output.js
```

İçe alma için Node ve depoda kurulu Acorn ayrıştırıcısı gerekir. İmza kaynak davranışına uygun seçilmelidir; desteklenmeyen yapılar hata verir. Bu yol tek girişli bir ortak program üretir ve aşağıdaki öneri akışında kullanılabilir. Çok girişli projeler için ayrı proje koleksiyonu arayüzü gerekir.

Tek fonksiyon alımında `--numeric-coercion extended`, desteklenen JavaScript tür dönüşümleriyle ilgili genişletilmiş profili seçer. `--date-profile` ile `closed`, `locked-utc`, `locked-utc-clock` veya `realm-utc` seçilebilir; varsayılan `closed` profilidir. Bu seçenekler yalnız ilgili sınırlı içe alma kurallarını açar, JavaScript'in bütün sayı veya tarih davranışlarının doğrulandığı anlamına gelmez.

`--standalone-realm`, tek fonksiyon için deneysel ve bağımsız bir JavaScript global ortamı oluşturur. `Promise`, `Array`, `Object`, `Date` ve desteklenen diğer yerleşik adlar karşılık gelen değiştirilebilir `globalThis` özelliklerini kullanır. Bazı yerleşik ad gölgeleme biçimleri desteklenmez. Dinamik sonuçlar imzadaki türle çalışma zamanında uyuşmalıdır. Ortam tek değerlendirmeye aittir ve Promise görevleri kendiliğinden yürütülmez. Bu seçenek genel tarayıcı veya Node ortamını taklit etmez.

`--standalone-clock` ayrıca verilirse `Date.now()` ve saat gerektiren Date çağrıları için `clock.nowMillis` adlı açık bir etki bağlanır. Bu seçenek `--standalone-realm` gerektirir. Programı üretirken `emit-javascript-v02 --effect-manifest MANIFEST.json` ile bu etkiyi bildirin; manifest sıfır argüman ve `i64` dönüşü, adaptör dosyasının SHA-256 özeti ve izin adını içermelidir. Üretilen `run`, uygun adaptör, doğrulama baytları ve izinleri çağırandan alır. Sistem saatine otomatik geçilmez. Yerel saat dilimi gerektiren Date işlemleri ayrı bir adaptör olmadan reddedilir. Bağlanan adaptör güvenilir host kodudur; özeti, işlevinin doğru veya deterministik olduğunu kanıtlamaz.

Sabit zaman dilimi farkı için `--standalone-realm --standalone-timezone-offset MINUTES` kullanılabilir; dakika değeri yerel saat eksi UTC'dir. `timezone.localToUtc` ve `timezone.utcToLocal` etkileri manifestte `i64 → i64` olarak tanımlanmalı ve adaptörleri çağıran tarafından sağlanmalıdır. Her sonuç belirtilen sabit farka karşı denetlenir. Bu seçenek yaz saati geçişlerini veya bölge adlarını desteklemez; ortamın zaman dilimi kendiliğinden kullanılmaz.

Değişen zaman dilimi kurallarını yalnız UTC'den yerel saate okumak için bunun yerine `--standalone-realm --standalone-timezone-rules` seçilebilir. Bu profil manifestte `timezone.utcToLocal` adlı `i64 → i64` etkisini ve çağıranın sağladığı yetkili kural adaptörünü ister. Yerel saatten UTC'ye dönüştüren constructor ve setter'lar ile bölge adı gerektiren biçimlendirme bu profilde reddedilir. İki zaman dilimi seçeneği birlikte kullanılamaz; adaptörün kullandığı kuralların doğruluğu ayrıca doğrulanmalıdır.

Üretilen dosya orijinal fonksiyon imzasını doğrudan dışa açmaz; `run` adlı çalışma zamanı arayüzünü sunar. Örnekte `f64` girişi ve çıktısı IEEE 754 bitlerini taşıyan `{bits: BigInt}` nesneleridir; sonuç `run(...).result.value` içindedir. Bu arayüz genel amaçlı JavaScript modülleriyle doğrudan uyumluluk garantisi değildir.

Bağımsız çıktının `run` çağrısında girdilerden ve varsa etki bağlarından sonra isteğe bağlı `{maxSteps: N}` verilebilir. Bu sınırlama P işlem adımlarını ve çağrı derinliğini sayar; seçili async devamları, `try` ve iterator guard akışları için dar karşılaştırmalar yapılmıştır. Desteklenmeyen biçimler açık hata verir. Seçenek verilmediğinde genel adım bütçesi uygulanmaz. Üretilen JavaScript'in tüm iç işlemleri bu sayaca dahil değildir ve kapsamlı eşdeğerlik henüz doğrulanmamıştır.

Tek giriş seçilen modüllü kaynaklar da bir manifest ile içe alınabilir:

```sh
python3 -m language_core import-javascript-graph-v02 manifest.json \
  --root KAYNAK_DIZINI --output program.json
```

Manifest `format`, `entryModule`, `entry`, `sources` ve `signatures` alanlarını içerir. `sources`, yol ve içerik SHA-256 değerini taşıyan `{ "path": "main.js", "sha256": "..." }` kayıtlarının sıralı listesidir; `signatures` her modüldeki fonksiyon adlarını parametre ve dönüş türlerine eşler. İçeriği değişmiş veya kaynak dizini dışına çıkan dosyalar reddedilir. Bu komut seçilen girişin programını üretir; çok girişli proje koleksiyonunu üretmez.

Örneğin kaynak dizinindeki `main.js` dosyası `export function twice(x) { return x * 2; }` içeriyorsa şu Python kodu o dosyanın içeriğine bağlı bir manifest ve giriş listesi oluşturur (çıktı dosyalarının önceden bulunmaması gerekir):

```sh
python3 - <<'PY'
import hashlib, json
from pathlib import Path
source = Path('KAYNAK_DIZINI/main.js').read_bytes()
manifest = {'format':'0.1', 'entryModule':'main.js', 'entry':'twice',
            'sources':[{'path':'main.js', 'sha256':hashlib.sha256(source).hexdigest()}],
            'signatures':{'main.js':{'twice':{'params':['f64'], 'returns':'f64'}}},
            'numberProfile':'f64'}
for name, value in [('manifest.json', manifest),
                    ('entries.json', [{'module':'main.js', 'name':'twice'}])]:
    with open(name, 'x', encoding='utf-8') as output:
        json.dump(value, output, ensure_ascii=False)
PY
```

Birden çok giriş için `entries.json`, örneğin `[{"module":"main.js","name":"twice"}]` biçimindeki giriş listesidir. Koleksiyon ve proje çıktısı şöyle hazırlanır:

```sh
python3 -m language_core import-javascript-graph-collection-v02 manifest.json entries.json \
  --root KAYNAK_DIZINI --output collection.json
python3 -m language_core emit-javascript-project-v02 collection.json --output project-result.json
python3 -m language_core emit-javascript-project-v02 collection.json --source-only --output project.js
```

Koleksiyon yolu kaynak manifestini ve bağlanan girişleri saklar. Hangi modül davranışlarının desteklendiği sınırlıdır; üretilmiş proje sonucu kendiliğinden semantik doğrulama değildir.

Kaynak dosyalarının koleksiyondaki manifest ile hâlâ eşleştiğini kontrol etmek için:

```sh
python3 -m language_core verify-javascript-sources-v02 collection.json \
  --module main.js --entry twice --root KAYNAK_DIZINI --output source-check.json
```

Bu komut yalnız kaydedilmiş kaynak özetlerini doğrular; sonradan düzenlenmiş P programının kaynakla eşdeğer olduğunu veya üretilen kodun doğru çalıştığını kanıtlamaz.

`project-result.json` içindeki `source` çalıştırılacak CommonJS kaynağı, `public` ise kaynak giriş adından üretilen dışa açık ada eşlemedir. `--source-only` seçeneği aynı kaynağı doğrudan JavaScript dosyasına yazar; giriş adlarının eşlemesini görmek için JSON sonucu da saklayın. Önce `newInitializedProject()` ile proje durumu oluşturulur; seçilen girişe normal P biçimli argümanların ardından bu durum verilir. `f64` örneğinde `3` girdisi `{bits: 0x4008000000000000n}`, dönen `6` ise `result.value.bits` içinde `0x4018000000000000n` olarak temsil edilir. Bazı projeler ayrıca realm kurulumuna veya etki bağlarına ihtiyaç duyar.

Promise görevleri bu deneysel proje çıktısında kendiliğinden çalıştırılmaz. Uygun ve etkisiz bir girişin kayıtlı kuyruğu, host tarafından `drainJavaScriptJobs(project, module, name, limit, {maxSteps})` ile açıkça çalıştırılabilir. `limit` en çok 1.000.000 görevdir; `maxSteps` işlem sınırıdır. JavaScript çıktısı bazı koşul, döngü ve statik çağrıları kapsayan sınırlı callback grafiklerini kabul eder; `try/finally`, iterator guard ve dış etki içeren desteklenmeyen durumlarda açık hata verir. Seçilmiş basit `return await` örnekleri çalışır; bu yol genel JavaScript event loop veya tam `await` desteği değildir.

## Model kullanmadan uçtan uca deneme

Aşağıdaki örnek yalnızca boş bir programın önüne kullanılmayan `7` sabitini ekler. Gerçek bir isteğin yerine geçmez.

```sh
mkdir -p .agent-local/javascript-workflow-example
python3 - <<'PY'
import copy
from pathlib import Path
from language_core.codec import canonical
from language_core.project_pipeline_v02 import javascript_edit_provider_request

out = Path('.agent-local/javascript-workflow-example')
program = {'programId':'1'*32, 'revision':'2'*32, 'classes':[],
           'instructions':[{'op':'returnUnit'}]}
request = javascript_edit_provider_request(program, 'Yedi sabitini ekle')
candidate = copy.deepcopy(program)
candidate['instructions'].insert(0, {'op':'const', 'id':'3'*32,
                                     'type':{'kind':'i32'}, 'value':'7'})
response = {'baseRevision':request['baseRevision'], 'baseHash':request['baseHash'],
            'program':candidate}
for name, value in [('program.json', program), ('response.json', response)]:
    with (out/name).open('xb') as stream:
        stream.write(canonical(value))
PY
python3 -m language_core review-javascript-proposal-v02 \
  .agent-local/javascript-workflow-example/program.json \
  .agent-local/javascript-workflow-example/response.json \
  --request 'Yedi sabitini ekle' --transaction-id 44444444444444444444444444444444 \
  --output .agent-local/javascript-workflow-example/review.json
```

`review.json` içindeki `javascriptDiff` üretilen kaynak farkını, `javascript` önerilen kaynağın tamamını, `candidate` ise önerilen P programını içerir. Değişikliği inceleyin. Kaynak büyük olabilir; örneğin farkı aşağıdaki komutla okuyabilirsiniz:

```sh
python3 -c 'import json; print(json.load(open(".agent-local/javascript-workflow-example/review.json"))["javascriptDiff"])'
```

Kabul ediyorsanız orijinal programı ve incelenen dosyayı verin; ardından kaynağı ayrı üretin:

```sh
python3 -m language_core accept-javascript-review-v02 \
  .agent-local/javascript-workflow-example/program.json \
  .agent-local/javascript-workflow-example/review.json \
  --output .agent-local/javascript-workflow-example/accepted.json
python3 -m language_core emit-javascript-v02 \
  .agent-local/javascript-workflow-example/accepted.json \
  --output .agent-local/javascript-workflow-example/program.js
node --check .agent-local/javascript-workflow-example/program.js
```

Kabul, orijinal revizyonu ve program özetini, düzenlemenin tekrar uygulanmasını, aday programı ve gösterilen JavaScript'i yeniden kontrol eder. Bu dosya tabanlı akışın kalıcı işlem defteri veya eşzamanlı yazma koruması yoktur. İncelenen dosyaları güvenilir yerde tutun; bunlar imzalı onay kayıtları değildir. Node kontrolü sadece sözdizimini kontrol eder.

## Dış sağlayıcıyla öneri

`javascript-proposal-request-v02` Türkçe isteği, programı, taban özetini ve JSON çıktı sözleşmesini bir istek dosyasına koyar:

```sh
python3 -m language_core javascript-proposal-request-v02 PROGRAM.json \
  --request 'İSTEĞİNİZ' --output provider-request.json
```

Sağlayıcıdan `baseRevision`, `baseHash` ve bunlara ek olarak tam bir `program`, sıralı bir `edits` listesi veya boş olmayan bir `unsupported` açıklaması içeren JSON nesnesi beklenir. Tam program, eski `programId` ve `revision` değerlerini korumalı ve geçerli P/0.2 olmalıdır. Birden fazla düzenlemede her `expectedHash`, ilgili düzenlemeden hemen önceki hedefi doğrular; sonraki düzenlemeler öncekilerin sonucunu görür. `unsupported` yanıtı işlem yapılmadan açıkça reddedilir ve sağlayıcının açıklaması hata iletisinde gösterilir. Üretilen yanıtı `review-javascript-proposal-v02` ile inceleyin ve yalnız incelendikten sonra `accept-javascript-review-v02` çağırın. Sağlayıcının gerçek modeli ve P/0.2 yeteneği ayrıca doğrulanmalıdır.

İstek, modele temel girdi, tamsayı sabiti, aritmetik ve dönüş işlemleri için kısa P biçimi örnekleri de verir. Bu liste dilin tamamı değildir; bu ipuçlarının bir modelin geçerli veya doğru öneri üreteceğini gösterdiği henüz sınanmadı.

Python kullanan entegrasyonlar `request_javascript_proposal(program, request, provider, transaction_id)` çağırabilir. `provider`, bir istek nesnesi alıp yanıt nesnesi döndüren çağrılabilir bir nesnedir. Sağlayıcı bir kez çağrılır; otomatik yeniden deneme veya kabul yoktur. Tam programın sağlayıcıya verildiğini dikkate alın.

## Mevcut yerel MLX modeli

Depodaki araştırma ortamında kayıtlı Qwen3-0.6B modeli ve MLX sanal ortamı mevcutsa, isteğe bağlı yerel yol şu şekildedir:

```sh
python3 -m language_core review-local-mlx-javascript-v02 PROGRAM.json \
  --request 'İSTEĞİNİZ' --transaction-id 44444444444444444444444444444444 \
  --model .agent-local/f01-t03/model-0.6b \
  --manifest docs/evidence/F01-T03/model-0.6b-manifest.json \
  --python .agent-local/f01-t03/venv/bin/python \
  --output local-review.json
```

Bu yol dosya boyutlarını ve SHA-256 değerlerini depodaki kayıtla karşılaştırır; uzak model kodunu kapatır ve model kütüphanelerine çevrimdışı ayarları verir. Otomatik indirme veya ücretli API çağrısı başlatmaz. Yalnız kayıtlı Qwen3-0.6B/revizyonu kabul edilir. Çağrı tek denemedir; varsayılan 512, en çok 2048 çıktı tokenı ve en çok 50 saniye subprocess sınırı vardır. İstek dosyası 32 KiB, model girdisi 8192 token ile sınırlıdır. Zaman aşımı, geçersiz JSON, geçersiz P veya desteklenmeyen özellik açık hatadır; kısmi sonuç kabul edilmez. Hash kontrolü modelin doğruluğunu göstermez. Bu yolun gerçek P/0.2 öneri kalitesi ve Türkçe anlama başarısı henüz ölçülmemiştir; model çalıştırma bellek ve yerel hesaplama kullanır.

## Çok girişli proje kaynağı

`emit-javascript-project-v02 COLLECTION.json --output project-result.json` bağlı proje koleksiyonundan bir JSON sonuç üretir. `source` JavaScript kaynağı, `public` giriş adı eşlemesi, varsa `effectManifest` etki sözleşmesidir; `status` doğrulanmamış olarak kalır. Bu komut Türkçe öneri/kabul akışından ayrıdır ve koleksiyondaki başlangıç durumu ve etkilerin sözleşmelerini ister.
