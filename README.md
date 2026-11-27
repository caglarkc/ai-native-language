# AI Native Language

Türkçe isteklerden ortak binary program üzerinde kod geliştiren, hedef dillere deterministik kaynak üreten bir sistem için araştırma ve ürün geliştirme deposu.

Başlangıç durumu: depo ve plan aktarımı hazır; ürün araştırması, kodlaması ve eğitimi başlamadı. Token veya hız kazancı henüz ölçülmüş değildir.

## Başlangıç

Yeni yönetici AI sohbetini bu yerel depoda açın:

`/Users/caglarkc/Desktop/GitHub/ai-native-language`

[Yönetici başlangıç promptunu](prompts/MANAGER_START.md) kullanın. Yönetici üretim işlerini GPT-6.1 Terra / high alt ajanlara dağıtır; Fast yalnız ortamda gerçekten destekleniyorsa etkinleştirilir. Bu dosyalar model ayarlarını kendiliğinden değiştirmez.

## Proje kaynakları

- [Ana plan](docs/plan/ortak-dil-tam-proje-plani.md): 16 aşama, 76 başlangıç görevi, 12 karar, 24 test grubu ve 26 fallback.
- [Görev takibi](docs/plan/ortak-dil-gorev-takibi.json): bağımlılıklar ve kanıtlar.
- [Çalışma kuralları](AGENTS.md) ve [GitHub akışı](docs/operations/WORKFLOW.md).
- [Durum ve devam kaydı](docs/operations/STATUS.md).
- [Konsey kayıtları](docs/research/README.md).
- [Teknik yaklaşım araştırması, Kasım 2026](docs/research/2026-11-teknik-yaklasimlar/README.md): mimari değerlendirme, model bağımsız köprü, beş bileşenli mimari, teorik çerçeve ve ekonomik senaryolar (araştırma notu, karar değildir).
- [Alt ajan görev sözleşmesi](prompts/SUBAGENT_TASK.md).

## Kapsam

Kalıcı ortak program, dil profilleri, binary araç zinciri, model uyarlaması, bağlam/düzenleme motoru, deterministik kaynak üretimi ve ürün doğrulaması. İlk prototip Java 21; nihai hedefler JavaScript, Python, TypeScript, Java, C#, C++, C, Rust, PHP, Go, Kotlin, Lua, Assembly, Swift, Ruby, Dart ve R.

Ortak dilin anlamı, binary kodlaması ve modelin hesaplama birimi ayrı tasarlanır. 16 bit gösterim araştırma adaylarından biridir. Tamamlanma yalnız ana plandaki kapı ve kabul koşullarının kanıtla geçilmesiyle ilan edilir.

## Hazırlık kontrolü

`python3 scripts/validate_plan.py`

Bu kontrol plan/görev tutarlılığını denetler; derleyici veya model testlerinin yerine geçmez. Ürün CI testleri ilgili iş paketlerinde eklenecektir.

Repo özeldir. Açık kaynak dağıtımı ve lisans seçimi F00 kararları arasındadır; henüz bir açık kaynak lisansı verilmemiştir.
