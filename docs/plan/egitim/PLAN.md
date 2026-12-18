# P-Rust eğitim ve entegrasyon planı

Bu plan öneridir. [D16](../../decisions/D16-egitim-adayi-ve-colab.md) seçilmiş hedef ile bekleyen checkpoint, donanım ve kaynak kararlarını ayırır. D13 LoRA SFT → GRPO/RLVR yönü ve 40–48 GB tasarım zarfı korunur. Hiçbir GPU, indirme veya eğitim bu belgeyle yetkilendirilmez. [Görev grafiği](gorevler.json), [durum](../../operations/EGITIM-STATUS.md) ve [yönetici promptu](../../../prompts/egitim/YURUTUCU_BASLANGIC.md) bu kola aittir. Dönüştürücü planını veya görevlerini değiştirmez.

## Aşamalar ve yetki sınırı

1. CPU üzerinde hak, görev katalogları, sahte arayüz ve ön kayıt hazırlığı paralel yürüyebilir. Bunlar bekleyen Colab iznine bağlı değildir.
2. Kullanıcının açıkça istediği ilk Colab gözlemi model seçiminin ön koşuludur. Seçilen hedefin revision ve yükleyici uyumluluğu ile kaynak yetkisi doğrulandıktan sonra yönetici eğitim oturumunu kendisi açar. Kimlik/OAuth için computer use takeover kullanır. Checkpoint indirmeden önce [çalıştırma referansındaki](../../../.agents/skills/prust-training-manager/references/colab-recovery.md) envanteri kaydeder. D13 zarfından farklı kapasite ve fiili ücret ayrı raporlanır.
3. Uyumluluk ve bellek smoke, kontrollü kesinti/geri yükleme, ardından sınırlı SFT pilotu. Her aşama ayrı kayıt ve bütçeyle sınanır. Ölçülmeyen ölçek varsayılmaz.
4. GRPO/RLVR ayrı fizibilite kapısıdır. Offline doğrulayıcıyla seçim bir RL sonucu değildir. GRPO başarısızsa kanıtlı SFT adayı geçerliliğini korur.
5. Dönüştürücü entegrasyonu, sabit spec/git SHA, değişmez aksiyon ve roundtrip arayüzü, fixture, bağımsız kâhin ve rapor anlaşması mevcut olduğunda ayrıca açılır. O zamana kadar düz Rust ve açıkça mock olarak işaretlenmiş harness kullanılır. Mock başarı gerçek P-Rust başarısı değildir. Dönüştürücü ekibine görev açılmaz veya JSON'una bağımlılık eklenmez.

## Model, bellek ve teknik başlangıç önerisi

Kullanıcının seçtiği hedef D16’daki Qwen4-35B-A3B modelidir. 4-bit türevi öneridir ve revision ile yükleyici uyumluluğu henüz doğrulanmadı. Text-only yüklemede PLE, router, expert ve vision dondurulur. [Unsloth eğitim rehberi](https://unsloth.ai/docs/models/qwen4/train) ile çalışma anındaki gerçek modül adlarını doğrula ve attention için `q_proj`, `k_proj`, `v_proj`, `o_proj` ve GDN için `in_proj_qkv`, `in_proj_z`, `out_proj` adaylarını gerçek modül ağacında doğrula. Routed expert NF4, frozen PLE FP8 ve diğer bileşen BF16 önerilen checkpoint biçimidir. Adlar, bağlı parametre sayısı ve frozen gradyan yokluğu gerçek smoke ile doğrulanmadan eğitim başlatılmaz.

İlk smoke önerisi 1024 token, batch 1, gradient accumulation 4, LoRA rank yaklaşık 16. 2048 ve sonra 4096 ayrı aşamalardır. Her değişimde tek knob, sabit seed ve önceden ilan edilmiş sonlu deneme ve kaynak sınırı kullanılır. Öneri olarak micro smoke için en fazla 3 deneme ve 30 dakika, pilot için en fazla 2 saat ayrılır. Bunlar toplam 20 saat önerisinin içindedir ve yetki oluşturmaz. Daha sonra genişleme için yeni ön kayıt ve kullanıcı yetkisi gerekir. Kullanıcı yaklaşık 20 saat bekler. Tüm deneme ve devamlar ile kendi oturumlarımızdaki boşta süre dahil toplam tahsisli duvar süresi sayılır ve bu sınıra gelmeden durulur. Ayrı parasal bütçe veya satın alma yetkisi çıkarılmaz. [18 Aralık gözlemindeki](../../operations/2026-12-18-colab-donanim-gozlemi.md) 80 GiB A100 fallback, olası yaklaşık 40 GB ve beklenen tam G4 profilleri ayrı değerlendirilir. A100 80 GiB yalnız ilk kısa uygunluk testi için kabul edildi. A100 40 GiB aynı kabul kapsamında değildir. Kapsamlı eğitim için otomatik onay yoktur. G4 belleği henüz ölçülmedi. 40 GB yolunda offload ancak doğrulanan RAM, yükleyici ve ölçülen bellekle denenir. Checkpoint büyüklüğü aktivasyon, optimizer, KV cache, fragmentation veya dinamik VRAM üst sınırı değildir. OOM sonrası otomatik model veya precision değişimi yok.

İlk smoke seçilen sabit revision ve resmi türevin desteklediği Unsloth yükleyicisiyle yapılır. Transformers/PEFT/TRL native yolu ancak aynı checkpoint ve precision destekleniyorsa eşleştirilmiş koşullarda karşılaştırılır. Q4_K_XL GGUF yalnız ayrıca beyan edilmiş SFT fizibilite yedeğidir. Adapter değiş tokuşu veya GRPO uyumu varsayılmaz. Daha küçük resmi Qwen ayrı sanity kolu olabilir, hedef değiştirme yetkisi değildir. Sürümler, lisans, revision ve modül eşleşmesi indirmeden önce doğrulanır.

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

SFT veri hakları, split ve leakage kanıtı ile sınırlı smoke geçmeden büyütülmez. GRPO için [TRL rehberi](https://huggingface.co/docs/trl/grpo_trainer) ve gerçek sürüm ayrı doğrulanır. İlk deneme tek resident learner ile küçük Transformers rollout ve ayrı preflight değerlendirmedir. Grup başına üretilen örnek sayısı ve completion uzunlukları kayıtlı olmalı. GGUF/offload ile online trainer uyumu varsayılmaz. vLLM colocate/sleep yalnız eşdeğerlik ve bellek kanıtı ve yetkili bütçeden sonra denenebilir. Ek GPU varsayılmaz.

D13-K13 ödül katmanları parse/şema, `cargo check` ve testtir. Eğitim ödülü ve dev testleri final held-out testlerini görmez. Her görev ve deneme için Cargo home/target çıktıları ayrılır veya güvenli salt okunur temel cache kullanılır. Model çıktısı ve reward kodu sırlar, Drive ve ağ erişimi olmayan onaylı yalıtımda çalıştırılır. Yalıtım kanıtlanamıyorsa kod çalıştırma engellenir. Trusted kontroller değişmez. Ödül hack'i, sahte pozitif ve negatif örnekleri, bozuk aksiyon ve yanlış semantik sonuçlar adversarial test edilir. Ayrı ajan fixture ve tekrar kanıtını inceler. Eğitim yöneticisi onaylı Colab çalıştırma ve değerlendirmeyi bizzat izler.

Unsloth rehberi ayrıca BF16 Colab G4 SFT örneği ve prompt-sharing GRPO desteği anlatır. Uygun G4, offload ve bütçe ölçülüp onaylandıktan sonra BF16 + offload yalnız isteğe bağlı yüksek sadakat/eşleştirme koludur. Tam resident varsayılmaz. Örnek veya destek ifadesi bu projenin exact quant/offload + rollout + restore birleşimini ya da throughput'unu doğrulamaz.
