# 2. Modelden bağımsız mimari: eklenti, köprü ve dağıtım

## Hedef

Dil bugün bir modelde verim sağlıyorsa, yarın yeni bir modelde (açık veya kapalı) kısa sürede aynı verimi sağlamalıdır. Bu, mimariyi "modele gömülü dil" yerine "modele takılan eklenti" olarak kurmayı gerektirir.

## Bilginin korunması

- Çok dilli model çalışmaları, iç işleyişin girdi uzayı, kavram uzayı ve çıktı uzayı evrelerine ayrıldığını gösterir. Orta katmanlar biçimden bağımsız kavramlarla çalışır.
- Model gövdesi donuk tutulur; bit birimleri bu kavram uzayına ince giriş/çıkış katmanlarıyla bağlanır. Böylece ön eğitimde öğrenilmiş kodlama bilgisi yeniden kullanılır.
- **Tasarım ilkesi:** Bit dili yeni bir dil değil, modelin zaten düşündüğü kavramların kısa yazılışıdır. AST düğümleri iç kavramlara oturur; birbiriyle ilgisiz işlemleri tek tokena sıkıştırmak eşlemeyi bozar.
- İsimler, API'ler ve kütüphane adları metin token olarak kalır; framework bilgisi bu isimlere bağlıdır.
- Karışık mod: model bit dilinin zayıf kaldığı yerde metne geçebilir.

## Köprü teknikleri

1. **Giriş projektörü:** Bit birimlerini modelin embedding uzayına çeviren küçük ağ (LLaVA'daki görüntü projektörüne benzer).
2. **Çıkış head'i:** Son katmanın üstünde bit tokenlarını tahmin eden ek katman; gramer maskesiyle yalnız geçerli diziler.
3. **Gövde donuk**, gerekirse ince LoRA; eğitilen parametre modelin %1'inin altında.
4. **Damıtma ile eşleme:** Öğretmen, aynı modelin metin girdili halidir. Hedef: bit girdisinde aynı çıktı dağılımı ve aynı orta katman temsilleri.
5. **Paralel veri:** Deterministik importer/emitter sınırsız, hatasız kaynak↔bit çifti üretir.
6. **Unutma testi:** Uyarlama sonrası metin tabanlı kodlama başarısında düşüş eşik üstündeyse uyarlama reddedilir.

## Yeni modele hızlı taşıma

1. Ortak metin tokenları çapa alınır; ortogonal Procrustes ile eski ve yeni embedding uzayları arasında doğrusal eşleme kurulur.
2. Bit temsilleri bu eşlemeyle taşınır (model stitching literatürü, modeller arası afin eşlemelerin özellikleri ucuzca aktarabildiğini gösterir).
3. Hizalama eğitimi kısa koşturulur (yalnız projektör/head).
4. Görev eğitimi + doğrulayıcı ödüllü RL (RLVR).
5. Kapı: aynı modelin dokunulmamış haline düz kaynakla karşı otomatik karşılaştırma.

Alternatif: ZeTT tarzı hypernetwork, tokenizer tanımından embedding üretir ve aynı temel modelin ince ayarlı varyantlarına ek eğitimsiz uygulanabilir. Aynı aile içi sürüm geçişlerinde task arithmetic (τ = θ_uyarlanmış − θ_temel) kısmi aktarım sağlayabilir.

Kalıcı varlıklar: bit dili, kodlayıcı, veri üreteci, doğrulayıcı, uyarlama tarifi ve ölçüm paketi. Model başına değişen: projektör, head, LoRA.

## Dağıtım: MCP ve sunucu modülü

| Bileşen | MCP olarak | Çıkarım sunucusunda |
|---|---|---|
| Kodlayıcı ve P grafiği | Evet | — |
| Bağlam seçici | Evet | — |
| Düzenleme işlemleri (araç çağrısı) | Evet | — |
| Doğrulayıcı ve emitter | Evet | — |
| Bit tokenları (embedding/head) | Hayır | Gerekli |
| Projektör / yumuşak tokenlar | Hayır | Gerekli |
| Özel bit gramer maskesi | Kısmen (sağlayıcı yapılandırılmış çıktı desteği) | Tam |
| Spekülatif apply | Hayır | Gerekli |

- MCP katmanı bugün her modelde, sağlayıcıyla anlaşmadan çalışır; kazanç metin tabanlı kısa gösterim, bağlam seçimi ve düzenleme biçimiyle sınırlıdır.
- Açık modellerde vLLM/SGLang gibi sunucular LoRA takıp çıkarma, özel logits işlemcileri ve embedding girdisi için genişletme noktaları sunar; dönüştürücü bu sunuculara modül olarak takılabilir. Kapalı modellerde aynı modülün sağlayıcı sunucusuna yerleşmesi iş ortaklığı gerektirir.
- **Önerilen sıra:** önce MCP katmanı (hemen kullanılabilir, kıyas noktası), sonra aynı P grafiği ve doğrulayıcı üzerine sunucu modülü.
