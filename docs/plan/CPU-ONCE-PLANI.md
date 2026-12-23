# CPU önce entegrasyon planı

Proje kökü `/Users/caglarkc/Desktop/GitHub/ai-native-language` olan bu plan, [eğitim](egitim/PLAN.md), [dönüştürücü](donusturucu/PLAN.md), [editör](editor/PLAN.md) planları ve [D14](../decisions/D14-donusturucu-kapsami.md) ile birlikte uygulanır. Görev bağımlılıklarını veya kabul koşullarını değiştirmez.

## Çalışma düzeni

Altı hat paralel ilerler. Ana checkout tek yazıcılıdır; çakışan değişiklikler sıralanır. Dönüştürücü için yalnız mevcut `/Users/caglarkc/Desktop/GitHub/ai-native-language-converter` checkout'u kullanılır. Yeni klon veya worktree açılmaz. Teslimler sabit branch ve commit SHA ile kaydedilir; entegrasyona kadar PR'lar taslaktır.

1. **Dönüştürücü:** Normal D14 içe alma ve Rust dışa aktarmayı sabit kaynak ve sürümle doğrula. Gerçek fiziksel import kapısı açıktır.
2. **Editör:** Gerçek EDT-07/08 ile sınırlı ifade ve fonksiyon gövdesi düzenlemelerini dönüştürücü çıktısına uygula; revision, atomiklik ve dokunulmayan baytları doğrula. EDT kapıları açıktır.
3. **Değerlendirme:** EGT-09 için iki kol, en çok bir onarım ve 80 kayıtlık CPU provasını sentetik verilerle yap; hata ve paydaları koru.
4. **Veri ve tokenizer:** Gerçek pinli tokenizer, kaynak bazlı izinler, split ve maske kanıtlarını doğrula. EGT-19 gerçek adapter guard'ını hazırla; bağımlılıklar tamamlanmadan gerçek veri geçişini açma.
5. **Dayanıklılık:** Paket, kesinti ve checkpoint akışları için CPU CI kontrollerini çalıştır; restore ve tekrar denemenin sınırlarını kaydet.
6. **İzole kabul:** Ayrı VZ verifier ve sabit SHA bağımsız inceleme için güvenilir fixture ve testleri paralel hazırla. Dönüştürücü → editör → Rust export → izole check → ayrı davranış testi zincirini doğrula. Tek dar fixture başarısı genel entegrasyon kabulü değildir.

Kritik yol **1 → 2 → 6 → EGT-11 → EGT-19**; 6. hat fixture hazırlığını önceden yapar. 3, 4 ve 5. hatların kabulü paralel yürür. EGT-11, EGT-02'ye; EGT-19, EGT-01, EGT-04 ve EGT-11'e bağlı kalır. EGT-11 için gerçek sürümlü dönüştürücü ve editör entegrasyonu ile bağımsız kanıt gerekir.

Her teslimde kaynak SHA'ları, komutlar, sonuçlar ve sınırlamalar kaydedilir. Başarısızlıkta son doğrulanmış duruma dönülür; sebep ve girdi değişikliği kaydedilmeden tekrar denenmez. Her çalışma önceden belirlenmiş süre ve kaynak sınırında durur. Plan doğrulamasında `python3 -B scripts/validate_plan.py`, `python3 -B scripts/validate_editor_plan.py`, varsa eğitim doğrulayıcısı ve `git diff --check` çalıştırılır.

## CPU kabul kaydı

Eğitim yöneticisi, uygulamadan ayrı bir sabit SHA incelemesiyle altı hattın her biri için kanıt bağlantılarını ve pass veya açık kalan alanları içeren CPU kabul kaydını hazırlar. Kayıt; gerçek fiziksel D14 import → iki edit → export → izole check/final → EGT-11 ve bağlı EGT-19 kanıtını, sentetik EGT-09 aynı istem ve tek FAIL onarımıyla 80 kayıt provasını, tokenizer, paket ve checkpoint CPU kanıtlarını backlogdan ayrı doğrular. Zorunlu CPU kanıtı açıkken Colab tahsisi yapılmaz. CPU gününde doğrulanabilen kanıt ile canlı GPU ve 40 eşlenik panel sonuçları ayrı kaydedilir; ikinciler CPU kabulünde var sayılmaz.

## Mevcut kanıtın sınırı

- #187, `75f042f6`: 51 normal ve 51 `-O` kontrolü; 80 kaydın yalnız biri check-only. Bu, tam değerlendirme veya gerçek editör kabulü değildir.
- Gerçek tokenizer exact koşusu `51344858394`: 144 satır, 288 tur ve iki mod. Exact lock resolve koşusu `51344845212`.
- Yerel dönüştürücü `3167dbb28f852b40ed15da3e1c6b3f4a01ba10a0` ile sabit owner `addition-v1` fiziksel disk girdisi → strict L2 → iki checked editör adayı → normal CLI verify/export → `bf4e598` VZ check/final → iki ayrı `editor_publish.publish` SQLite CAS geçti. İfade aralığı 36..41, gövde 34..43; her depoda bir kayıt ve generation 1, tekrarda sıfır verifier çağrısı kaydedildi. Aday arşivi SHA-256 `22e1483b8359b47de161223e64c1addfd21dc5dcfe5cb4d6f98f68202d3b4d44`; ayrı manifest ve receipt hashleri yerel `docs/evidence/donusturucu/addition-v1-disk-handoff.md` pinleriyle eşleştirildi. İlk deneme yanlış base.gz piniyle guest öncesi durdu, kayıtlı pinle geçti. Bu dar kanıttır; genel CLI import, tam D14, EDT, EGT-11 ve EGT-19 açık, kanıt henüz GitHub main üzerinde taşınmış değildir. GPU adımı kapalıdır.
- Görev durumları ve GPU görevleri bu belgeyle kapanmaz.

## CPU sonrası sıra

Mevcut yetkili GPU süreci ertelenmiştir. Bu belge GPU başlatma izni vermez; CPU kapanışında geçerli yetki ve kaynak koşulları yeniden teyit edilir. Ardından EGT-07 için 30 dakikalık preflight, EGT-17 için gerçek profil ölçümü ve ilgili kapılar geçerse EGT-08 tek NeMo koşusu öngörülür. Mevcut A100 40/80 GiB veya G4 adayının uygunluğu gerçek tahsiste ölçülür; sığma ve hız varsayılmaz. EGT-09/10 40 eşlenik değerlendirme ve bağımsız karar sonrasında Qwen'e geçiş için mevcut tüm koşullar, EGT-10 pass, EGT-11 gerçek entegrasyon ve kullanıcı go geçerlidir. L4/T4 yalnız daha sonraki ayrı sınırlı taşınabilirlik çalışmasıdır.
