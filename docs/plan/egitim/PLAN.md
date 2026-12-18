# P-Rust eğitim ve entegrasyon planı

Bu plan öneridir. [D16](../../decisions/D16-egitim-adayi-ve-colab.md) seçilmiş hedef ile bekleyen checkpoint, donanım ve kaynak kararlarını ayırır. D13 LoRA SFT → GRPO/RLVR yönü ve 40–48 GB tasarım zarfı korunur. Hiçbir GPU, indirme veya eğitim bu belgeyle yetkilendirilmez. [Görev grafiği](gorevler.json), [durum](../../operations/EGITIM-STATUS.md) ve [yönetici promptu](../../../prompts/egitim/YURUTUCU_BASLANGIC.md) bu kola aittir. Dönüştürücü planını veya görevlerini değiştirmez.

## Aşamalar ve yetki sınırı

1. CPU üzerinde hak, görev katalogları, sahte arayüz ve ön kayıt hazırlığı paralel yürüyebilir. Bunlar bekleyen Colab iznine bağlı değildir.
2. Kullanıcının istediği ilk Colab gözlemi yapıldı ve hedef model sonrasında seçildi. Her yeni oturumda donanım ve kaynak yetkisi yeniden doğrulanır. Seçilen hedefin revision ve yükleyici uyumluluğu ile kaynak yetkisi doğrulandıktan sonra yönetici eğitim oturumunu kendisi açar. Kimlik/OAuth için computer use takeover kullanır. Checkpoint indirmeden önce [çalıştırma referansındaki](../../../.agents/skills/prust-training-manager/references/colab-recovery.md) envanteri kaydeder. D13 zarfından farklı kapasite ve fiili ücret ayrı raporlanır.
3. Uyumluluk ve bellek smoke, kontrollü kesinti/geri yükleme, ardından sınırlı SFT pilotu. Her aşama ayrı kayıt ve bütçeyle sınanır. Ölçülmeyen ölçek varsayılmaz.
4. GRPO/RLVR ayrı fizibilite kapısıdır. Offline doğrulayıcıyla seçim bir RL sonucu değildir. GRPO başarısızsa kanıtlı SFT adayı geçerliliğini korur.
5. Dönüştürücü entegrasyonu, sabit spec/git SHA, dönüşüm ve roundtrip arayüzü ile ayrıca deterministik downstream aksiyon yürütücüsü, pinlenmiş adapter/şema, fixture, bağımsız kâhin ve rapor anlaşması mevcut olduğunda ayrıca açılır. O zamana kadar düz Rust ve açıkça mock olarak işaretlenmiş harness kullanılır. Mock başarı gerçek P-Rust başarısı değildir. Dönüştürücü ekibine görev açılmaz veya JSON'una bağımlılık eklenmez.

## Model, bellek ve teknik başlangıç önerisi

Kullanıcının seçtiği hedef D16’daki Qwen4-35B-A3B modelidir. 4-bit türevi öneridir ve revision ile yükleyici uyumluluğu henüz doğrulanmadı. Text-only yüklemede PLE, router, expert ve vision dondurulur. [Unsloth eğitim rehberi](https://unsloth.ai/docs/models/qwen4/train) ile çalışma anındaki gerçek modül adlarını doğrula ve attention için `q_proj`, `k_proj`, `v_proj`, `o_proj` ve GDN için `in_proj_qkv`, `in_proj_z`, `out_proj` adaylarını gerçek modül ağacında doğrula. Routed expert NF4, frozen PLE FP8 ve diğer bileşen BF16 önerilen checkpoint biçimidir. Adlar, bağlı parametre sayısı ve frozen gradyan yokluğu gerçek smoke ile doğrulanmadan eğitim başlatılmaz.

İlk smoke önerisi 1024 token, batch 1, gradient accumulation 4, LoRA rank yaklaşık 16. 2048 ve sonra 4096 ayrı aşamalardır. Her değişimde tek knob, sabit seed ve önceden ilan edilmiş sonlu deneme ve kaynak sınırı kullanılır. Öneri olarak micro smoke için en fazla 3 deneme ve 30 dakika, SFT için en fazla 2 saatlik ilk pilot penceresi ayrılır. Bunlar toplam 20 saat önerisinin içindedir ve yetki oluşturmaz. Daha sonra genişleme için yeni ön kayıt ve kullanıcı yetkisi gerekir. Kullanıcı yaklaşık 20 saat bekler. Tüm deneme ve devamlar ile kendi oturumlarımızdaki boşta süre dahil toplam tahsisli duvar süresi sayılır ve bu sınıra gelmeden durulur. Ayrı parasal bütçe veya satın alma yetkisi çıkarılmaz. [18 Aralık gözlemindeki](../../operations/2026-12-18-colab-donanim-gozlemi.md) 80 GiB A100 fallback, olası yaklaşık 40 GB ve beklenen tam G4 profilleri ayrı değerlendirilir. A100 80 GiB yalnız ilk kısa uygunluk testi için kabul edildi. A100 40 GiB aynı kabul kapsamında değildir. Kapsamlı eğitim için otomatik onay yoktur. G4 belleği henüz ölçülmedi. 40 GiB yolu yalnız araştırma senaryosudur. Kullanıcının ayrı izni olmadan çalıştırılmaz. Offload ancak doğrulanan RAM, yükleyici ve ölçülen bellekle denenebilir. Checkpoint büyüklüğü aktivasyon, optimizer, KV cache, fragmentation veya dinamik VRAM üst sınırı değildir. OOM sonrası otomatik model veya precision değişimi yok.

İlk smoke seçilen sabit revision ve üçüncü taraf türevin desteklediği Unsloth yükleyicisiyle yapılır. Lock kaydı checkpoint ve tokenizer revision, loader/quant preset alanlarının tam değerini ve tüm bağımlılık sürümlerini içerir. Transformers/PEFT/TRL native yolu ancak aynı checkpoint ve precision destekleniyorsa eşleştirilmiş koşullarda karşılaştırılır. Q4_K_XL GGUF yalnız ayrıca beyan edilmiş SFT fizibilite yedeğidir. Adapter değiş tokuşu veya GRPO uyumu varsayılmaz. Daha küçük resmi Qwen ayrı sanity kolu olabilir, hedef değiştirme yetkisi değildir. Sürümler, lisans, revision ve modül eşleşmesi indirmeden önce doğrulanır.

## Veri ve görev kataloğu

Kaynak başına repo/revision, lisans, kullanım hakkı, hash ve dönüşüm kaydı tutulur. Proje ve fork aileleri grup halinde train/dev/held-out ayrılır. Görev benzerliği, near-duplicate ve benchmark bulaşması denetlenir. Üretilen veri yalnız train içindir, kaynağı ve üretim sürümüyle doğrulanır. Reddedilen örnekler nedenleriyle etiketlenir. Özel veri, gizli testler ve ağırlıklar Git'e girmez.

Önerilen 40 held-out pilot görevi önceden mühürlenir. Örnek kota olarak ifade değiştirme 8, fonksiyon gövdesi 8, tür ve imza 6, modül/isim 6, hata düzeltme 6 ve çok dosyalı görev 6. Aynı görevlerin hakları, zorluğu, görev girdileri, derleme ve bağımsız test kâhini kayıtlı olmalı. Bu kota bir öneridir. Gerçek liste, haklar ve protokol kullanıcı ve görev sahiplerince onaylanmadan pilot açılmaz.

## Deney matrisi ve ön kayıt

[Kanıt referansı](../../../.agents/skills/prust-training-manager/references/prereg-evidence.md) kimlik, kayıt, metrik ve hata protokolünü tanımlar. En az şu ayrı kolları planla.

| Kimlik | Karşılaştırma ve koşul |
|---|---|
| EXP-00 | Eğitimsiz aynı model ile düz Rust + yapısal düzenleme baseline'ı |
| EXP-01 | Aynı eğitimsiz model ve görevlerle P-Rust alternatif A. Gerçek doğrulanmış arayüz gelene kadar bekler |
| EXP-02 | Aynı model/checkpoint ailesiyle SFT, aynı arayüz ve aynı held-out görevler. EXP-00/01 ile eğitim etkisini ayır |
| EXP-03 | SFT ile SFT+GRPO aynı aksiyon ve görevlerde. Temsil etkisini sabit tut |
| EXP-04 | D15 alternatif B ancak A çalışıp gerçek tokenizer ile ölçüldükten sonra isteğe bağlı |

30–50 eşleştirilmiş görev, aynı bilgi ve context seçimi, sabit decoding, model/revision, repair limiti ve kaynak koşulları ön kayda alınır. v0.1'in eğitimsiz model, gramer+kapsam maskesi ve en çok üç onarım turunda ≥%80 `cargo check` hedefi ön hedeftir, sonuç değildir. Birincil ölçüm held-out uçtan uca görev testleri ve doğruluktur. Compile başarısı, aksiyon geçerliliği ve doğru davranış ayrı paydalarla raporlanır. Paired farklar, güven aralığı ve küçük örneklem belirsizliği, tüm hatalar, CPU/offload ve başarısız denemeler dahildir. Throughput, peak allocated ve reserved VRAM, RAM, süre, CU ve maliyet tutulur. Karşılaştırma koşulları eksikse kazanç iddiası kurulmaz.

## SFT, RL ve güvenli değerlendirme

SFT veri hakları, split ve leakage kanıtı ile sınırlı smoke geçmeden büyütülmez. GRPO için [TRL rehberi](https://huggingface.co/docs/trl/grpo_trainer) ve gerçek sürüm ayrı doğrulanır. İlk deneme tek resident learner ile küçük Transformers rollout ve ayrı preflight değerlendirmedir. Gerçek A sözleşmesi yoksa yalnız Rust GRPO fizibilitesi olarak etiketlenir. R-A kanıtı gerçek pinlenmiş arayüz olmadan oluşmaz. Grup başına üretilen örnek sayısı ve completion uzunlukları kayıtlı olmalı. GGUF/offload ile online trainer uyumu varsayılmaz. vLLM colocate/sleep yalnız eşdeğerlik ve bellek kanıtı ve yetkili bütçeden sonra denenebilir. Ek GPU varsayılmaz.

D13-K13 ödül katmanları parse/şema, `cargo check` ve testtir. Eğitim ödülü ve dev testleri final held-out testlerini görmez. Her görev ve deneme için Cargo home/target çıktıları ayrılır veya güvenli salt okunur temel cache kullanılır. Model çıktısı ve reward kodu sırlar, Drive ve ağ erişimi olmayan onaylı yalıtımda çalıştırılır. Yalıtım kanıtlanamıyorsa kod çalıştırma engellenir. Trusted kontroller değişmez. Ödül hack'i, sahte pozitif ve negatif örnekleri, bozuk aksiyon ve yanlış semantik sonuçlar adversarial test edilir. Ayrı ajan fixture ve tekrar kanıtını inceler. Eğitim yöneticisi onaylı Colab çalıştırma ve değerlendirmeyi bizzat izler.

Unsloth rehberi ayrıca BF16 Colab G4 SFT örneği ve prompt-sharing GRPO desteği anlatır. Uygun G4, offload ve bütçe ölçülüp onaylandıktan sonra BF16 + offload yalnız isteğe bağlı yüksek sadakat/eşleştirme koludur. Tam resident varsayılmaz. Örnek veya destek ifadesi bu projenin exact quant/offload + rollout + restore birleşimini ya da throughput'unu doğrulamaz.

## Uygulama paketleri ve hazırlık kapıları

Tüm kod ve notebook yazımı alt ajanlarca yürütülür. Yönetici yetkili eğitim ve değerlendirmeyi kendisi çalıştırır ve izler.

- EGT-15 pinlenmiş Colab ortamı, notebook ve atomik checkpoint/restore araçları sağlar. CPU sahte artefakt testleri eksik marker, bozuk hash ve kesintiyi kapsar. SFT/GRPO eğiticisine bağlı olmayan minimal sentetik optimizer ve resume smoke iskeleti de sağlar. EGT-06 sonlu ve sıfır olmayan eğitilebilir gradyanı, frozen parametrelerde gradyan yokluğunu ve gerçek optimizer güncellemesini doğrular. EGT-06 ve EGT-07 bu pakete bağlıdır.
- EGT-16 lisans/provenance bağlı veri dönüştürme, sürümlü mock aksiyon şeması ve değerlendirme harness'i sağlar. Veri ayrımı, paydalar ve bozuk aksiyon testleri bağımsızdır.
- EGT-17 SFT/GRPO yapılandırması, tek learner rollout ve izole ödül kablolamasını sağlar. Ayrı testçi sahte pozitif/negatif, ödül kaçışı ve ağsız izolasyonu sınar. EGT-09 ve EGT-12 ön kayıt, sızıntı denetimi ve ilgili paketler tamamlanmadan başlamaz.
- EGT-10 gerçek dönüştürücünün tek başına editör olmadığını kabul eder. Dönüştürücü SHA/spec ve roundtrip yanında deterministik downstream aksiyon yürütücüsü, adapter/şema, fixture ve kâhin sözleşmesi de pinlenir. Bu planın dönüştürücü görevlerini değiştirme yetkisi yoktur.
- EGT-14 Rust baseline ve SFT için bağımsız tekrara dayalı ara karardır. Gerçek P-Rust karşılaştırması EGT-11 arayüz kapısını bekler. GRPO görevleri çalışmadıysa açık veya kanıtla `blocked` kalır ve başarısızlık `done` yapılmaz. GRPO ve eşleştirilmiş değerlendirme gerçekleşirse EGT-18 ayrı nihai incelemedir. SFT-only ara karar EGT-13/18 tamamlandı anlamına gelmez.

## Sabit kollar ve kontrollü tarama

| Kol | Model durumu | Temsil | Kullanım |
|---|---|---|---|
| B-R | eğitimsiz | düz Rust + yapısal edit | EXP-00 baseline |
| B-A | eğitimsiz | gerçek P-Rust A | EXP-01, arayüz kapısından sonra |
| S-R | SFT | düz Rust + aynı edit sözleşmesi | EXP-02 eğitim etkisi |
| S-A | aynı SFT | gerçek P-Rust A | EXP-02 temsil ve eğitim karşılaştırması |
| R-A | SFT + GRPO | gerçek P-Rust A | EXP-03, GRPO kapısından sonra |

B-R ↔ B-A ve S-R ↔ S-A aynı ağırlıkta temsil etkisini sınar. B-R ↔ S-R ve B-A ↔ S-A aynı temsilde eğitim etkisini sınar. S-A ↔ R-A RL etkisini sınar. Eşlenik görev, bilgi, context, decoding ve repair limiti korunur. Sabit görev listesindeki tüm girişimler paydadır. Timeout, yanlış biçim ve çalıştırılamayan deneme ayrı hata olarak tutulur, başarı sayılmaz. Bağımsız baseline ve adaptör karşılaştırması aynı quant/backend ve context altında no-adapter logit paritesiyle doğrulanır. SFT adaptörünün parametre ve çıktıyı değiştirdiği de sınanır. Native alternatif ayrı eşlenik artefakttır.

Öneri grid başlangıcı rank 16, öğrenme hızı 2e-4, context 1024, seed 3407, batch 1 ve accumulation 4'tür. Tek seferde bir değişken değiştirilerek rank 8/16, LR 1e-4/2e-4 ve context 1024/2048/4096 denenebilir. Denemeler onaylı süre sınırında önceden listelenir. SFT splitleri sabitlenir, ek seed önerisi 3408 ayrı trial olarak kaydedilir. Her trial için maksimum adım ve toplam token, non-padding token ve assistant supervised token sayısı önceden belirlenir ve fiilen ölçülür. Küçük train örneğinde kontrollü overfit ve ayrı dev loss kontrolü bozuk maskeyi veya ezberlemeyi araştırır. Sabit chat template tokenları incelenerek assistant-only label mask doğrulanır. Generation mask mevcut varsayılmaz, gerekirse açık doğrulanmış mask kullanılır. Eksik kesilmiş aksiyon veya yanıt örneği reddedilir.

Yaklaşık 20 saat için yalnız plan önerisi olarak tahsisli duvar zamanı dağılımı tanı ve envanter 0,5 saat, yükleme/bellek/restore 3 saat, baseline 3 saat, SFT 7 saat, isteğe bağlı RL 3 saat ve 3,5 saat rezervdir. Bunlar yetki veya hız tahmini değildir. İlk ölçülen token/s ve checkpoint/indirme süreleriyle yeniden hesaplanır. A100 80 GiB yalnız kısa preflight profilidir, daha geniş eğitim için G4 ve ayrı yetki gerekir. Süre indirme öncesinde bitecekse cold-start ve kısa optimizer pencereleri ayrılır. Önce isteğe bağlı RL, ek seed ve uzun context dalları bırakılır. Sınır, kullanıcı yetkisi ve F00 koşulu aşılmaz.
