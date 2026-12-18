# EDT-01 bağımsız fixture sözleşmesi

[Manifest](fixtures.json) sentetik girdi ve beklenen sonuçtur; yürütme kaydı değildir. [Sözleşme](SPEC-v1.md) ve şema temel alınmıştır. Hedef `span` tek eşleşme olarak seçilir; `r1`, `h1` ve `t1` simgesel host bağlarıdır, gerçek digest değildir. Reçete test sürücüsünün kuracağı açık önkoşulu belirtir. Sayılar her istek için model üretimi, RA, baseline, candidate check, candidate test ve başarılı atomik yayın sayısıdır. İlk yapısal/biçim kapılarını geçen adaydan sonra, ilk candidate check öncesi baseline tam bir kez çalışır; onarım baseline'ı tekrar çalıştırmaz. İki bağımsız istek isteyen determinism ve tekrar vakalarında sayılar belirtilen tek isteğe aittir.

Onarım aynı orijinal ve host bağını kullanır; görev, kapsam ve bütçe aynıdır, ilk replacement gerektiğinde veri olarak sunulur. `repair` vakasında ilk eylem manifestteki, ikinci eylem reçetedekidir. Verifier ham tanısı modele verilmez; sadece izinli kod, sabit özet ve doğrulanmış hedefe göreli yarı açık bayt aralığı verilir. Canary sentetiktir; gerçek gizli oracle, girdileri ve çıktıları depoya konmaz. Oracle ayrımı ve izole runner için bu vakalar yalnız gereksinimdir; sandbox kanıtı değildir. Sahte bridge çıktıları gerçek D14 veya verifier sonucu sayılmaz.

`python3 scripts/validate_editor_plan.py` görev grafiği ve manifestin sınırlı yapısal tutarlılığını kontrol eder. JSON Schema standardının tamamını veya editör davranışını doğrulamaz. Ayrı Draft 2020-12 doğrulayıcıyla şema örnekleri de doğrulanmalıdır. Ürün, mock CPU ve gerçek entegrasyon testleri henüz çalıştırılmadı.

Reçete ham iletiyi veya aksiyon üzerinde değişikliği açıkça tarif ediyorsa o tarif `action` nesnesinin yerine geçer; aksi halde `action` nesnesi kullanılır. `adapter_ok` ve `ADAPTER_ACCEPTED`, sadece adapter sınırını geçen ve bilerek burada durdurulan vakalardır; ürün başarısı veya yayın anlamına gelmez. Ham sınır örneklerindeki boşluk JSON sonrasına eklenen ASCII boşluğudur. Çözümlenmiş sınır vakalarında tekrarlı `x`, Rust doğruluğu iddiası olmadan yalnız adapterı sınar.

Standart şema kontrolü, isteğe bağlı `jsonschema==4.26.0` kurulu Python ortamında aşağıdaki gibi yeniden çalıştırılabilir. Bu komut adapter, manifestin davranış beklentileri veya ürünü çalıştırmaz:

```sh
python3 -m pip install 'jsonschema==4.26.0'
python3 - <<'PY'
import json
from jsonschema import Draft202012Validator
schema = json.load(open('docs/plan/editor/aksiyon-v1.schema.json', encoding='utf-8'))
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)
good = {'schema_version': 1, 'op': 'replace_expr', 'target_id': 't1', 'replacement': 'x'}
examples = [(good, True), (dict(good, schema_version=1.0), True),
            (dict(good, op='replace_fn_body', replacement='{ x }'), True),
            (dict(good, target_id='1bad'), False),
            (dict(good, replacement=''), False), (dict(good, extra=1), False)]
for example, expected in examples:
    if validator.is_valid(example) != expected:
        raise ValueError(f'unexpected schema result: {example}')
print('PASS: Draft 2020-12 schema and 6 examples')
PY
```
