# EGT-18 — güvenilir guest Cargo denemeleri

İş #73. Bu denemeler model çıktısı içermez; dar, tek kaynaklı sentetik setup/self-smoke kanıtıdır. EGT-18 bağımsız inceleme için `in_review`; EGT-02 bağımsız yalıtım kabulü değildir.

Alpine 3.25.1 ARM64 ISO ve minirootfs yayın imzaları, yayın sayfasındaki `0482D84022F52DF1C4E7CD43293ACD0907D9495A` anahtar parmak iziyle doğrulandı. Minirootfs SHA-256 `ec3045bc27d4fdb0a6f4405f7f8a71058477832225c03f853f062e949d442964`. Rust 1.100.1 aarch64-unknown-linux-musl bileşenleri resmi 2026-11-27 manifestine göre hash doğrulandı: rustc `eeda24a5c2077d3e9377ee223ac93810d1fe27e5b8e6b6e3475a4158dfa709d4`, cargo `cbafeb3969e4a2de9ed81bcbca267f5a4a52b104410cf4fff074abcc2e471a44`, std `af15016b12ee0e63c54c6142c4dd141a6cdbd98cba2ccecbc1e1ab22eadc7353`. İmzalı ISO'dan çıkarılan ham kernel hash'i önceki probe kaydındadır.

Her denemede VZ yapılandırması ağ aygıtı, paylaşımlı dizin veya disk içermez. Guest geçici RAM tabanlı ortamdır; fixed Cargo fixture `nobody` olarak, `--offline`, `rust-lld` ve `link-self-contained=yes` ile çalıştırılır. Bu yöntem yalnız bu güvenilir fixture için denenmiştir.

1. Guest boot başarılı, cargo `libgcc_s.so.1` eksikliğiyle başarısız; `EGT18_TRUSTED_CARGO_FAIL`.
2. Alpine `libgcc-15.2.0-r9.apk` SHA-256 `d6f0e4e381dc6b91d80d5d9b4754737d31b91397e708a02709eb4bec4fc0c30d` yükleme denemesi kalıcı cache olmaması nedeniyle reddedildi. `--no-network` verilmesine rağmen varsayılan repo listesine DNS denemesi loglandı; ağ aygıtı olmadığından bağlantı kurulmadı. Cargo çalışmadı.
3. Başlangıç kullanılabilir disk 7186501632 bayt (6 GiB eşik 6442450944). Boş repository listesi ve `--force-non-repository` ile guest Alpine paket imza kontrolünü atlamadan libgcc yükledi; `cargo test --offline` derleme, link ve bir sabit testi geçti, `EGT18_TRUSTED_CARGO_PASS`. Guest kapandı; başlatıcıya ait süreç durduruldu.

4. Bir sonraki guest'te doğrulanmış sentetik manifest overlay ile `a + b` → `b + a` geçişi, offline `cargo test` bir test PASS. Başlangıç boş alan 7191474176 bayt.
5. `cargo check --locked --offline` ve `cargo test --locked --offline` için nonce'lu sabit sonuç, guest konsol aygıtına `nobody` yazamama kontrolü ve hostta finite sonuç ayrıştırmasıyla PASS/PASS. Başlangıç boş alan 7188312064 bayt. Ardından 128 KiB host pipe sınırını uygulayan sarmalayıcı gerçek guest'te PASS/PASS verdi; başlangıç 7186694144 bayt.
6. Sıfırdan hazırlayıcı `bash scripts/egt18/prepare-trusted-assets.sh` başarıyla çalıştı. Önceki birleşik test fixture'ında geçerli sentetik `run_trial` PASS/PASS; kasıtlı `???` girdi FAIL/NOT_RUN; ikinci denemede boş alan 7021600768 bayt. Hazırlık sırasında staging 1.3 GiB ölçüldü; hazırlayıcı ve her trial 6 GiB başlangıç boş alan kapısı, hazırlayıcı aşama sonlarında 4 GiB proje alanı kontrolü uygular.
7. Ayrı güvenilir oracle ile yeniden hazırlanmış base SHA-256 `4f3f9fb65e19443eba1b5ce273aa58be5f88c20d2f2e35838da06ab595b01bc0`, bu oturumdaki ad-hoc launcher SHA-256 `431787d16d7407e97af1115f38d2719782a65bc87f85b8919b37ddeba5b14532`. Operatör her hazırlamada varlık hash'lerini güvenilir kayıt olarak sabitler; farklı binary otomatik güvenilir sayılmaz. Harici oracle ile `b + a` PASS/PASS, davranışı değiştiren `a - b` PASS/FAIL; başlangıç boş alan sırasıyla 6852812800 ve 6852407296 bayttı. Test komutu yalnız entegrasyon oracle'ını yürütür, sıfır test PASS sayılamaz.

## Dar manifest sözleşmesi

Güvenilir operatör fixture kimliği/revision, kaynak baytları ve ayrı sentetik test baytlarını, her ikisinin pinli SHA-256 değerleriyle sağlar. Çalıştırıcı yalnız aşağıdaki açık sentetik fixture ve test hash'lerini kabul eder. Manifest yalnız `src/lib.rs` düzenleyebilir; test `tests/oracle.rs` içine guest root tarafından yerleştirilir. Mevcut test aynı binary içinde adayla birlikte derlenir ve adayın erişebileceği biçimdedir; **gizli oracle için uygun değildir**. Sentetik örnekte fixture `addition-v1`, revision `1`, kaynak `pub fn add(a: u32, b: u32) -> u32 { a + b }` ve satır sonudur; kaynak SHA-256 `664ea0bec2539b989621b03f1d4de90080764458376093ef690c3b5157fc6796`, ayrı sentetik test SHA-256 `b859260ea28b4692dd5ccac75fe0561f63f8a9a73cd915b6594758946b4af180`. Örnek manifest:

```json
{"schema_version":1,"fixture_id":"addition-v1","revision":"1","base_sha256":"664ea0bec2539b989621b03f1d4de90080764458376093ef690c3b5157fc6796","operations":[{"path":"src/lib.rs","start":36,"end":41,"replacement":"b + a"}]}
```

Offsetler orijinal UTF-8 baytları üzerinde yarı açık aralıktır. Çift anahtar, bozuk/kesik JSON veya UTF-8, bilinmeyen alan/yol, yanlış fixture/revision/hash, bölünmüş UTF-8, çakışan/aynı başlangıçlı işlemler ve boyut taşması reddedilir. Kaynak sınırı 64 KiB, manifest 32 KiB, işlem sayısı 32'dir. Guest yalnız geçici çalışma alanı, Cargo home ve target ile başlar; host seri veriyi en çok 128 KiB okur, yalnız nonce ile eşleşen PASS/PASS, PASS/FAIL veya FAIL/NOT_RUN sonucunu döner. Check teşhisleri ve gizli test sonucu modele aktarılmaz. Süre üst sınırı 120 saniye, guest 2 GiB RAM ve 2 CPU'dur; guest CPU ve tek dosya ulimit'leri de uygulanır. Çalışma sonunda trial overlay silinir.

## Ayrı check ve black-box final

Yeni black-box modu eski açık oracle prototipinden ayrıdır. Check guest'i yalnız kaynak/nonce/mode alır; sürücü, vaka ve beklenen değerleri almaz, sonucu `PASS/NOT_RUN` veya `FAIL/NOT_RUN` olur. Final guest'i SHA-256 `a6c43bd9ab45bc2bd796ac7230ba3d858451fc5eab32478ac1c4dd6fc44017e9` pinli sürücü ve en çok 32 sınırlı ID/u32 girdi alır; beklenen değerler yalnız host emanetçi belleğindedir. Guest yetkili supervisor en fazla 4096 bayt vaka çıktısını biçim süzgecinden geçirir; host nonce, ID kümesi, sayı aralığı, tekillik ve kardinalite kontrolünden sonra karşılaştırır. Eksik, fazla, yinelenmiş, bozuk, süre aşımı veya süreç hatası başarı değildir. Mode dışı sonucu check başarısı diye kabul etmez. Sürücü `add(u32,u32)->u32` sözleşmesine özgüdür; gerçek ürün entegrasyonunun genelliği gösterilmedi.

Gerçek VZ'de sabit sentetik denemeler: check `PASS/NOT_RUN`, doğru final `PASS/PASS`, yanlış final `PASS/FAIL`. Başlangıç boş alan 6833999872 bayt; her denemede geçici imaj yazıldıktan sonra ve VZ başlatılmadan önce 6442450944 bayt eşiği tekrar doğrulandı. Host testleri check overlay'inde driver/vaka olmadığını, final overlay'de beklenen canary'nin bulunmadığını ve eksik/yinelenmiş/yanlış ID'lerin reddini sınar. Bu, bağımsız EGT-02 canary testinin yerine geçmez.

Black-box base SHA-256 `4616103d455cd89b9b98ce647ae98a8518fa98f1133a38c7b2677cf1366e8801`; mevcut imzalı launcher SHA-256 `431787d16d7407e97af1115f38d2719782a65bc87f85b8919b37ddeba5b14532`. `bash scripts/egt18/prepare-trusted-assets.sh blackbox` imzalı ve pinli varlıkları `.agent-local/vz-b` içinde üretir; dizin varsa üzerine yazmaz. İmzalı launcher Swift kaynağından ayrıca derlenip entitlement ile imzalanır. İlk black-box hazırlama denemesinde uzun dizin adı GPG agent socket bağlantısını engelledi, guest başlatılmadı; yalnız bu işe ait başarısız staging temizlenip kısa yolla hazırlık başarıldı.

Test komutları: `python3 scripts/egt18/test_manifest.py`, `python3 scripts/validate_plan.py --self-test`, `python3 scripts/validate_training_plan.py --self-test`. Mevcut korunmuş black-box asset'ler ve imzalı launcher ile gerçek üç sentetik guest'i yeniden deneme komutu:

```sh
python3 scripts/egt18/blackbox-smoke.py .agent-local/vz-b .agent-local/vz-b/launcher 4616103d455cd89b9b98ce647ae98a8518fa98f1133a38c7b2677cf1366e8801 431787d16d7407e97af1115f38d2719782a65bc87f85b8919b37ddeba5b14532
```

Bu komut yalnız 6 GiB boş alan kapısıyla çalışır; asset ya da imzalı launcher değişirse kayıtlı hash ile reddeder. Model kaynaklı kod hiçbir denemede çalışmadı; EGT-02 bağımsız fixture, hata, gerçek hedef yalıtım ve köprü testleri ayrıdır. Gerçek dönüştürücü/fixture sözleşmesi ve çok dosyalı proje desteği yoktur.

Model kaynaklı kod ve mühürlü panel denenmedi. EGT-02 emanetçi gerçek hedefte ağ, mount, sır, trial ayrımı ve synthetic canary kontrolleri ile black-box sınırını bağımsız sınamalıdır. Eski açık oracle prototipi yalnız açık sentetik fixture'a kilitlidir ve mühürlü oracle için kullanılmaz.
