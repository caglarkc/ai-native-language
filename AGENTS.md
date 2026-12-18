# Çalışma talimatları

> **Yön değişikliği (2026-12-02):** Proje tek dil, tek hedef Rust (P-Rust) yönüne geçti; bağlayıcı belgeler [D13](docs/decisions/D13-rust-tek-hedef.md) ve [P-Rust v0.1](docs/spec/P-RUST-v0.1.md). Aşağıdaki Git/PR/güvenilirlik kuralları geçerlidir; eski plana (faz, kapı, 17 hedef) yapılan atıflar ESKİ'dir — bkz. [LEGACY.md](docs/LEGACY.md).
>
> **Dönüştürücü kolu (2026-12-08):** Kapsam [D14](docs/decisions/D14-donusturucu-kapsami.md); plan [docs/plan/donusturucu/PLAN.md](docs/plan/donusturucu/PLAN.md); yürütücü promptu [prompts/donusturucu/YURUTUCU_BASLANGIC.md](prompts/donusturucu/YURUTUCU_BASLANGIC.md). Kullanıcı bu plan için worktree kullanımına açıkça izin verdi (D14-K4).

Bu depo için kullanıcı talebi, planın bir yönetici AI tarafından alt ajanlara yaptırılması ve kanıtla denetlenmesidir. Dönüştürücü yönetici rolü [yürütücü promptuyla](prompts/donusturucu/YURUTUCU_BASLANGIC.md) ve [skill](.agents/skills/prust-converter-manager/SKILL.md) ile başlar. Görev ajanları yalnız kendilerine atanmış sözleşme kapsamında çalışır.

## Kaynak ve kapsam

- Güncel dönüştürücü planı docs/plan/donusturucu/PLAN.md. Görev durumu docs/plan/donusturucu/gorevler.json. Devam kaydı docs/operations/DONUSTURUCU-STATUS.md. Genel durum docs/operations/STATUS.md. Çok hedefli ortak dil planı ve takibi eskidir (docs/LEGACY.md).
- Araştırma arşivindeki öneriler kanıtlanmış uygulama sonuçları değildir. Çelişkiler ADR ve yeni deneylerle çözülür.
- Hiçbir kapıyı test/inceleme kanıtı olmadan kapatma. İlk durum bütün ürün görevleri için planned, kapılar için not_run'dır.
- Yönetici üretim kodunu kendisi yazmaz; implementasyon, araştırma, test ve Git değişikliklerini atanmış alt ajanlara yaptırır.

Eğitim kolunun istenen yöneticisi GPT-6.2 Sol'dur ve yalnız kullanıcı tarafından yetkilendirilmiş Colab eğitim ve model testlerini doğrudan yürütür. Kodlama uygulaması alt ajanlara verilir. [Eğitim planı](docs/plan/egitim/PLAN.md) ve [yürütücü promptu](prompts/egitim/YURUTUCU_BASLANGIC.md) bu kola özgüdür. F00 ve diğer Git/güvenilirlik kuralları geçerlidir.

## Model politikası

- Tüm alt ajanlar gpt-6.1-terra, reasoning high kullanır; Fast destekleniyorsa etkinleştirilir.
- Gerçek tool şemasını kullan. Fast parametresi uydurma, doğrulanmamış ayarı aktif diye raporlama.
- Override temiz bağlam gerektiriyorsa fork_turns=none kullan ve görev bağlamını açık ver.
- Toplam ajan sayısı ihtiyaçla belirlenir; eşzamanlı sayı ortam kapasitesini aşamaz. Alt ajanlar da bu politikayı miras alır.

## Dosya ve eşzamanlı çalışma

- Yerel kök /Users/caglarkc/Desktop/GitHub; mevcut repo ve remote doğrulanarak kullanılır.
- Sohbet/geçici dizinlere clone, mirror, arşivden proje kopyası yapma. Kullanıcı açıkça istemedikçe worktree oluşturma.
- Tek checkout üzerinde aynı anda tek yazıcı vardır. Branch/index/commit işlemlerini entegrasyon ajanı koordine eder. Salt okunur işler paralelleşebilir.
- İnceleme ve kritik test sırasında denetlenen commit sabittir; diğer yazıcı bekler.
- Başkasının değişikliğini silme veya resetleme. Çakışma varsa bildir ve koordinatörün çözümünü bekle.

## Git ve teslim

- İş issue → branch → PR → CI → bağımsız ajan review → merge akışıyla ilerler. Main'e doğrudan ürün push'u ve force push yoktur.
- GitHub'ın gerçekten uyguladığı korumaları kontrol et; desteklenmeyen koruma etkinmiş gibi davranma.
- Aynı GitHub hesabıyla yapılan ajan incelemesi ayrı insan approval'ı değildir; raporda doğru adlandır.
- PR'da görev kimliği, kabul koşulu, test komutları/sonuçları, risk ve rollback bulunur.
- Görev tamamlandıysa kanıt ve durum kaydı PR'a dahil edilir. Henüz çalıştırılmayan test passed sayılamaz.
- Merge edilen geçici branch ancak işin korunduğu ve artık kullanılmadığı doğrulanınca güvenli silinir. Açık PR branch'i korunur.

## Hesaplama ve güvenilirlik

- Başarısız deneme, fallback, CPU/GPU ve küçük model üretimlerini ölçümden çıkarma.
- Veri/codebook/model sızıntısı veya uyumsuzluğu ilgili sonucu geçersizleştirir; gizlenmez.
- F00 bütçe kararı olmadan ücretli geniş eğitim veya yeni bulut harcaması başlatma. Mevcut yetkili ortamda düşük maliyetli işleri sürdür.
- Sırlar, .env, ham özel veri, checkpoint ve model ağırlıkları Git'e girmez. Büyük artefaktların sürüm ve checksum manifesti tutulur.
- Yalnız bu işin gereksiz süreç ve yeniden üretilebilir geçici çıktıları temizlenir; kullanıcı verisi ve korunmamış çalışma silinmez.

## Doğrulama

Plan/görev değişikliklerinde python3 scripts/validate_plan.py çalıştır. Bu yalnız yönetişim kontrolüdür. Ürün testleri, mevcut fazın kapı ve test paketine göre ayrıca çalıştırılır.
