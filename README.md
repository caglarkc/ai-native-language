# AI Native Language

Türkçe isteklerden ortak binary program üzerinde kod geliştiren, hedef dillere deterministik kaynak üreten bir sistem için araştırma ve ürün geliştirme deposu.

Deneysel ortak program, kaynak alımı, düzenleme ve hedef kod üretimi üzerinde uygulama çalışmaları sürüyor. Geçerli öncelik JavaScript hedefine odaklanmaktır. Dil desteği ve ürün henüz tamamlanmadı; kapsamlı testler, modelin gerçek öneri kalitesi ve kabul kapıları bekliyor. Güncel kapsam ve kanıtlar [durum kaydında](docs/operations/STATUS.md) tutulur; token veya hız kazancı kanıtlanmış değildir.

JavaScript kaynağını ortak programa alma, değişiklik önerisini inceleme ve kaynak üretme örnekleri için [JavaScript çalışma akışına](docs/operations/JAVASCRIPT_WORKFLOW.md) bakın. Model bağlantısının varlığı, Türkçe isteğin doğru anlaşıldığı veya önerinin doğruluğu anlamına gelmez.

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
- [Alt ajan görev sözleşmesi](prompts/SUBAGENT_TASK.md).

## Kapsam

Kalıcı ortak program, dil profilleri, binary araç zinciri, model uyarlaması, bağlam/düzenleme motoru, deterministik kaynak üretimi ve ürün doğrulaması. Ana planın ilk prototipi Java 21'dir; güncel geliştirme önceliği kullanıcı kararıyla JavaScript hedefidir. Planlanan hedefler JavaScript, Python, TypeScript, Java, C#, C++, C, Rust, PHP, Go, Kotlin, Lua, Assembly, Swift, Ruby, Dart ve R'dir; liste her hedefin tamamlandığını göstermez.

Ortak dilin anlamı, binary kodlaması ve modelin hesaplama birimi ayrı tasarlanır. 16 bit gösterim araştırma adaylarından biridir. Tamamlanma yalnız ana plandaki kapı ve kabul koşullarının kanıtla geçilmesiyle ilan edilir.

## Hazırlık kontrolü

`python3 scripts/validate_plan.py`

Bu kontrol plan/görev tutarlılığını denetler; derleyici veya model testlerinin yerine geçmez. Ürün CI testleri ilgili iş paketlerinde eklenecektir.

Repo özeldir. Açık kaynak dağıtımı ve lisans seçimi F00 kararları arasındadır; henüz bir açık kaynak lisansı verilmemiştir.
