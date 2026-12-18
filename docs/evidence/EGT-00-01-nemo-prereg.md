# EGT-00/01 — NeMo demo ön kayıt taslağı ve fixture kökeni

İş #70. Bu kayıt ölçümden önceki taslaktır; veri yeterliliği, tokenizer, ortam ve bağımsız panel kapıları açıkken eğitim yetkisi veya başarılı pilot değildir.

## Sabit tarif ve karar

- Model ve tokenizer: `mistralai/Mistral-Nemo-Instruct-2407`, revision `04d8a90549d23fc6bd7f642064003592df51e9b3`; config, tokenizer, generation config, special token map, index ve indeksli HF shard allowlist. Dosya hash'leri indirme sonrası doğrulanacak; consolidated indirilmez.
- Tek GPU, frozen BF16, LoRA r=16 alpha=32 dropout=0.05; q/k/v/o proj; AdamW torch lr=1e-4, weight decay 0, lineer scheduler, warmup min(10, update), max grad norm 1; seed 3407, context 2048, microbatch 1, accumulation 4, epoch 1, max_steps -1, packing kapalı; gradient checkpointing non-reentrant, use_cache=false, save_steps=16, optimizer dahil checkpoint. Sürümler, CUDA ve dosya hash'leri henüz sabitlenmedi ve gerçek çalışmadan önce pinlenmeli.
- Completion-only mask, prompt/pad -100, completion ve EOS supervised; tokenizer önek paritesi, pad=10 ve EOS farkı ölçülmeli. Her tur 384 token rezerv; taşma başarısızlık, sessiz truncation yok. Trainer sıra ve kısmi batch davranışı, modül adları, frozen grad ve LoRA grad kontrolü önkoşuldur.
- Eşleştirilmiş baseline/SFT greedy, 384 token, en çok bir onarım, aynı prompt ve train-only iki örnek. Kilitli N=40; b−c≥4, c≤2, güvenlik/aksiyon bütünlüğü gerilemesi yok ve zorunlu testler geçmeli. Eksik panel inconclusive. McNemar ve belirsizlik betimleyicidir. Dev checkpoint veya tarif seçmez.
- Train/dev yeterliliği ve nihai örnek sayısı **henüz kabul edilmedi**. Mevcut küçük fixture seti eğitim veri seti olarak onaylanmış değildir. Nihai split ve hash, panel custodian'ı mühürlemeden önce ayrıca sabitlenmelidir.

## Fixture hakları ve denetim sınırı

`experiments/egitim/fixtures.py` proje için bu işte sıfırdan yazılmış dört deterministik kaynak şablonudur; dış veri, özel veri, üçüncü taraf repo veya model çıktısı kullanılmadı. Train aileleri `add_constant`, `invert_bool`; dev aileleri `sum_pair`, `empty_check`; her biri 16 varyant. Atası aynı aile olan varyantlar aynı splitte kalır. Kullanıcı tarafından yetkilendirilmiş dar demo kapsamında üretme, dönüştürme, eğitim ve mevcut Colab'a aktarım amaçlanır; kamuya yeniden dağıtım veya diğer kullanım için ayrıca hak kararı gerekir. Kodun repoda bulunması fixture çıktılarının üçüncü taraf hizmet koşullarını tek başına doğrulamaz.

Deterministik JSON kayıt hash'i `e50d6da02d62e63c69a9817f5224363f86e602a21fb053577b401be5340aeb50`. `python3 experiments/egitim/fixtures.py` aile sahipliğini, aynı before/after reddini, splitler arası tam ve sayı normalize edilmiş metin çakışmasını denetler. Bu sınırlı kontrol genel anlamsal near-duplicate veya benchmark bulaşması kanıtı değildir; bağımsız panelin türevleri dahil daha kapsamlı kontrol gerekir. Reddedilen örnekler: bu sabit üretimde yok; doğrulama hatası tüm üretimi reddeder. Görevler ve Rust semantiği henüz bağımsız test edilmedi. Mühürlü panel, testler ve oracle burada yoktur; bağımsız EGT-02 custodian sonuçlara bakılmadan üretim ve hash'leri mühürler.
