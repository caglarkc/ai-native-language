# EGT-00/01 — NeMo demo ön kayıt taslağı ve fixture kökeni

Kaynak üretici ve fixture kodu PR #72 merge ebeveynindedir; merge veya sonraki yürütücü SHA'sı ile aynı olması gerekmez. Fixture kaynak commit'i ve aşağıdaki kanonik veri hash'i ayrı kaydedilip yürütme öncesi doğrulanır.

Bağımsız Terra/high inceleme: PR #72 başı `3947859b770fde98541b9fed6c83966ee6fbd707`, merge `23e7432f62ca6b25c689e979627a063974fceda6`; EGT-00 tarif, eşik, panel hedefi ve kaynak kapsamı PASS. Ortam, maske, GPU ve mühürlü panel sonraki kapılardır. EGT-01 hak, aile ve sınırlı benchmark taraması kabul edildi. Bağımsız custodian aynı merge SHA'da taramayı yeniden üretti.

Benchmark taraması: BigCode HumanEvalPack Rust revision `309a63fe9525988867e48b66ddd3a4ac56d0f32b`, 497152 kaynak baytı SHA-256 `01ece28eaf490d7af037ce53095083dacfd38022cf5b82662ccb78024dc269a1`; bellekte 144 aday ve 164 görev için üçer alanın 3×3 token çiftlerinde `SequenceMatcher(autojunk=False)` ile 212544 karşılaştırma; ≥0.90 eşleşme sıfır, azami 0.553191. Benchmark verisi diske veya eğitime alınmadı. Bu kural genel anlamsal sızıntısızlık kanıtı değildir; mühürlü panel ve türevleri ayrıca taranır.

İş #70. Bu kayıt ölçümden önceki ön kayıttır; veri yeterliliği, tokenizer, ortam ve bağımsız panel kapıları açıkken eğitim yetkisi veya başarılı pilot değildir.

## Sabit tarif ve karar

- Model ve tokenizer: `mistralai/Mistral-Nemo-Instruct-2407`, revision `04d8a90549d23fc6bd7f642064003592df51e9b3`; config, tokenizer, generation config, special token map, index ve indeksli HF shard allowlist. Dosya hash'leri indirme sonrası doğrulanacak; consolidated indirilmez.
- Tek GPU, frozen BF16, LoRA r=16 alpha=32 dropout=0.05; q/k/v/o proj; AdamW torch lr=1e-4, weight decay 0, lineer scheduler, warmup min(10, update), max grad norm 1; seed 3407, context 2048, microbatch 1, accumulation 4, epoch 1, max_steps -1, packing kapalı; gradient checkpointing non-reentrant, use_cache=false, save_steps=16, optimizer dahil checkpoint. Sürümler, CUDA ve dosya hash'leri henüz sabitlenmedi ve gerçek çalışmadan önce pinlenmeli.
- Completion-only mask, prompt/pad -100, completion ve EOS supervised; tokenizer önek paritesi, pad=10 ve EOS farkı ölçülmeli. Her tur 384 token rezerv; taşma başarısızlık, sessiz truncation yok. Trainer sıra ve kısmi batch davranışı, modül adları, frozen grad ve LoRA grad kontrolü önkoşuldur.
- Eşleştirilmiş baseline/SFT greedy, 384 token, en çok bir onarım, aynı prompt ve train-only iki örnek. Kilitli N=40; b−c≥4, c≤2, güvenlik/aksiyon bütünlüğü gerilemesi yok ve zorunlu testler geçmeli. Eksik panel inconclusive. McNemar ve belirsizlik betimleyicidir. Dev checkpoint veya tarif seçmez.
- Ön kayıtlı aday veri: 128 train, 16 dev; 16 train ve 4 dev kavramsal aile. Hak ve aile kökeni bu dar demo için uygun; izole Rust semantik doğrulaması, tokenizer maske/bağlam ölçümü ve panel karşısında sızıntı taraması eğitim öncesi açık kapılardır. Custodian paneli sonuçlardan önce mühürler.

## Fixture hakları ve denetim sınırı

`experiments/egitim/fixtures.py` bu proje için sıfırdan yazılmış 20 kaynak şablonu içerir; dış veri, özel veri, üçüncü taraf repo veya model çıktısı kullanılmadı. Her aile ve tüm varyantları tek splitte, soy ve benzersiz ID alanlarıyla tutulur. 16 train ailesinin her birinde 8, 4 dev ailesinin her birinde 4 örnek vardır. Varyantlar aynı aile şablonunun türevleridir; 144 bağımsız kavram iddiası değildir. Eğitimde önerilen iki örnek yalnız train'den seçilir. Bazı kaynaklar kasıtlı bozuk Rust onarım girdisidir; çıktılar henüz izole semantik testten geçmedi.

Kullanıcının demo yetkisi kapsamında bu özgün sentetik örneklerin üretimi, dönüşümü, eğitim ve mevcut Colab'a aktarımı amaçlanır. Repo içindeki kaynak ve araçların yayınlanması bu iş kapsamındadır; ham özel veri, mühürlü panel, checkpoint ve ağırlık yayınlanmaz. Üçüncü taraf veri veya üretici model koşulu yoktur; Colab aktarımı mevcut hesap ve hizmet koşulları altında kullanılır.

Kanonik manifest, `records()` listesinin sıralı JSON'u (`sort_keys=True`, separators `(',', ':')`, UTF-8); SHA-256 `40f83c2f9dfb647e0cb3da2e2702bd4abfaf52108af18b36e6793e7a69abdc42`. `python3 experiments/egitim/test_fixtures.py` deterministik hash, aile sahipliği, benzersiz ID, hak etiketi, soy ve no-op reddini sınar. Önce/sonra çiftinde fonksiyon adı normalize edilip tokenlaştırılır; splitler arası SequenceMatcher oranı ≥0.90 reddedilir. Bu somut kural genel anlamsal near-duplicate veya benchmark bulaşması kanıtı değildir; bağımsız panelin türevleri dahil tarama gerekir. Sabit üretimde reddedilen örnek yok; testler aile sızıntısı, normalize benzerlik, no-op ve bilinmeyen hak örneklerini bilerek reddeder. Retler veri kümesinden sessizce ayıklanmaz, doğrulama tüm üretimi durdurur. Mühürlü panel, testler ve oracle burada yoktur.
