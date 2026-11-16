# P/0.2 → JavaScript inceleme akışı

Bu deneysel akış, yapılandırılmış bir P/0.2 programını ve değişiklik önerisini doğrular, JavaScript kaynağındaki farkı gösterir ve ayrı bir kabul adımında yeni program dosyası üretir. Mevcut program dosyasının üzerine yazmaz. JavaScript çıktısı doğrulanmamış deneysel bir hedeftir; kaynak üretilmesi, davranışın eşdeğer olduğunu göstermez.

Türkçe isteğin kendisi tek başına değişiklik üretmez. Bir model veya başka bir sağlayıcı isteği P/0.2 önerisine çevirmelidir. Aşağıdaki ilk örnekte modeli taklit eden elle hazırlanmış bir öneri kullanılır; bu, Türkçe anlama testi değildir.

Komutları depo kökünden çalıştırın. Tüm `--output` yolları yeni olmalıdır; var olan dosya değiştirilmez. Çalışma dosyaları ürün verisiyse onları ve geçmişini kendiniz koruyun.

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

Sağlayıcıdan tam olarak `baseRevision`, `baseHash` ve `program` alanlarını içeren bir JSON nesnesi beklenir. Yeni program, eski `programId` ve `revision` değerlerini korumalı ve geçerli P/0.2 olmalıdır. Desteklenmeyen istek için `program` yerine boş olmayan `unsupported` alanı döndürülebilir; bu durumda işlem açıkça reddedilir. Üretilen yanıtı `review-javascript-proposal-v02` ile inceleyin ve yalnız incelendikten sonra `accept-javascript-review-v02` çağırın. Sağlayıcının gerçek modeli ve P/0.2 yeteneği ayrıca doğrulanmalıdır.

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
