# 4. Beş bileşenli teknik mimari

## Genel akış

Kaynak repo + Türkçe istek → **1. Kodlayıcı** → **2. Bağlam seçici** → **3. Model köprüsü** → model → **4. Üretici** → **5. Doğrulayıcı** → kabul: yeni P ve hedef dilde kaynak.
Ret: hata sınıfına göre 2. veya 4. adıma dönülür.

---

## 1. Kodlayıcı

**Girdi:** kaynak dosyalar, build tanımı
**Çıktı:** P (tipli program grafiği), bit dizisi B, sembol tablosu, kaynak eşleme paketi R

### Çevrimiçi adımlar

1. **Ayrıştırma:** CST çıkarılır; yorum ve biçim bilgisi R'ye ayrılır.
2. **Ad ve tip çözümleme:** Kapsam tabloları, tip çıkarımı, overload çözümü. Her düğüme 128 bitlik kalıcı kimlik.
3. **Alçaltma (lowering):** Sözdizimsel şeker açılır; tersinir olmalı. Emitter'ın deyimsel kod yazabilmesi için R'de "şeker ipucu" saklanır.
4. **Kanonikleştirme (equality saturation):**
   - P bir e-graph'a yüklenir; karar verilebilir kural kümesi (cebirsel özdeşlikler, değişme özelliği için sabit sıralama, denk kontrol yapıları) uygulanır.
   - Saturation iterasyon ve düğüm bütçesiyle sınırlıdır.
   - Extraction maliyeti: modelin tahmini −log P değeri (kaba yaklaşık: token sayısı).
5. **Makro kaplama:** Çevrimdışı öğrenilen makro kütüphanesi M ağaç örüntü eşlemeyle uygulanır; çakışmalarda ağaç üzerinde dinamik programlamayla optimal kaplama (instruction selection / BURS).
6. **Referans kodlama:** Kullanım yerlerinde isim yerine kapsamdaki göreli indeks (de Bruijn mantığı); isim yalnız tanım yerinde bir kez metin token olarak.
7. **Doğrusallaştırma:** Pre-order dolaşım; yapısal ve metin tokenları karışık dizi.
8. **Kod atama:** Dondurulmuş sözlüğe göre 16 bitlik kodlar.

### Çevrimdışı alt süreç (sözlük ve makro öğrenme)

1. Büyük kod korpusu adım 1–4 ile kanonikleştirilir.
2. MDL ölçütüyle soyutlama keşfi: "korpus uzunluğundaki azalma eksi makro tanım maliyeti" en büyük olan makro eklenir, tekrarlanır (Stitch / DreamCoder tarzı).
3. Adaylar modelin toplam NLL değerine etkisine göre elenir.
4. Sözlük frekansa göre atanır (Huffman mantığı: sık yapı kısa kod).
5. Codebook, ağırlık tablosu ve model birlikte sürümlenip dondurulur.

### Değişmezler

- `decode(encode(x)) = x` (yapısal eşitlik)
- `emit(decode(encode(x)))` davranışça x ile eşdeğer

---

## 2. Bağlam seçici

**Girdi:** P, istek metni, token bütçesi β
**Çıktı:** sıralı bağlam paketi C, toplam maliyet ≤ β

1. **Tohum bulma:** İstekteki varlıklar isim eşleme ve embedding benzerliğiyle düğümlere bağlanır (S₀); gerekirse küçük model desteği.
2. **Çok ilişkili grafik:** Kenar türleri ağırlıklandırılır: çağrı, def-use, tip kullanımı, override, aynı modül.
3. **Alaka skoru:** S₀'dan kişiselleştirilmiş PageRank (yeniden başlama olasılığı α) → r(v).
4. **Çok çözünürlüklü görünümler:** imza, özet, tam gövde; maliyet c(v,k), değer r(v)·u(k).
5. **Seçim:** Çoktan seçmeli knapsack, değer/maliyet oranına göre açgözlü çözüm; bağımlılık kapanışı zorunlu (seçilen gövdede geçen tiplerin imzaları).
6. **Sıralama:** Değişmeyen önek önce (prompt cache isabeti), isteğe özel kısım sonda.
7. **Geri besleme:** "Eksik sembol" hatasında ilgili düğümün görünümü yükseltilir, seçim tekrarlanır.

---

## 3. Model köprüsü

**Girdi:** C (bit ve metin karışık dizi)
**Çıktı:** model girdi embedding dizisi; çıktı tarafında bit tokenları için logit'ler

### Çevrimdışı, her model için

1. **Sözlük genişletme:** Giriş embedding matrisine ve çıkış head'ine |V_bit| satır.
2. **Başlatma:** Her bit tokenı t için kısa kanonik metin karşılığı d(t); embedding, d(t) token embedding'lerinin ağırlıklı ortalaması veya hypernetwork h(d(t)).
3. **Hizalama eğitimi:** Paralel çiftler (x, T(x)).
   - L = KL( p(·|x) ‖ p(·|T(x)) ) + λ · Σ_{l ∈ orta katmanlar} ‖ pool(h_l(x)) − pool(h_l(T(x))) ‖²
   - Ek olarak iki yönlü çeviri görevleri; eğitilen: yeni satırlar + LoRA, gövde donuk.
4. **Düzenleme eğitimi:** Denetimli eğitim, ardından doğrulayıcı ödüllü RL (RLVR).
5. **Unutma kontrolü:** Metin tabanlı benchmark'larda düşüş ≤ ε.
6. **Yeni modele taşıma:** Ortak tokenlar çapa; ortogonal Procrustes W = argmin ‖E_yeni·W − E_eski‖; bit embedding'leri W ile taşınır; adım 3 kısa koşulur.

### Çevrimiçi

Dizi embedding'e çevrilir; `<bit>` ve `<text>` mod tokenları geçişleri işaretler.

---

## 4. Üretici

**Girdi:** model, C, istek
**Çıktı:** düzenleme betiği Δ = [op₁, op₂, …]

1. **Plan (isteğe bağlı):** Metin modunda kısa alt görev listesi.
2. **İşlem grameri:** `op := replace(id, alt_ağaç) | insert(ebeveyn_id, konum, alt_ağaç) | delete(id) | rename(id, isim) | new_decl(…)`; alt ağaçlar bit grameriyle.
3. **Kısıtlı decoding:**
   - Gramer pushdown otomatına derlenir; her adımda yalnız geçerli tokenlar.
   - Bağlam duyarlı maskeler: `id` alanında yalnız var olan kimlikler; referans indeksinde yalnız kapsamdaki adaylar (sembol tablosu artımlı güncellenir); tip yönlendirmeli maske (artımlı tip çıkarımı).
4. **Kopya taslağı:** Benzer alt ağacın eski token dizisi taslak olarak verilir, model paralel doğrular (spekülatif decoding).
5. **Aday üretimi:** N aday veya beam; doğrulayıcı sonucuna göre sıralama.
6. **Uygulama:** Δ, P'ye atomik ve revizyon bağlı uygulanır → P'.

---

## 5. Doğrulayıcı

**Girdi:** P, Δ, P', test paketi
**Çıktı:** kabul veya ret + yapılandırılmış hata

1. **Yapısal kontrol:** Kimlikler geçerli, ağaç iyi biçimli.
2. **Statik semantik:** Tip, kapsam, kontrol akışı (her yolda dönüş), tanımlı atama.
3. **Gidiş-dönüş:** emit(P') → hedef kaynak → yeniden import → P''; P'' ≅ P' (kimlik dışında graf izomorfizmi).
4. **Derleme:** Hedef dil derleyicisi.
5. **Davranış:** Mevcut testler; değişmemesi gereken fonksiyonlarda diferansiyel test; property-based test; küçük fonksiyonlarda SMT ile eşdeğerlik.
6. **Karar:** Geçerse commit ve hedef kaynak teslimi; eksik bağlam → 2; geçersiz düzenleme → 4; deneme sayısı en fazla k.
7. **Kayıt:** Girdi/çıktı token, toplam NLL, süre, deneme sayısı, fallback kullanımı.

---

## Ağırlıklı dönüşümler

Deterministik dönüşüm kuralları bir semiring üzerinde ağırlık taşıyan ağırlıklı ağaç dönüştürücülere genişletilir:

- **Olasılık semiring'i (×, +):** kural ağırlıkları olasılıktır.
- **Tropikal semiring (min, +):** ağırlık −log P; en iyi gösterim en kısa yol problemidir.

Kullanım yerleri:

1. MDL'deki uzunluk, korpustan öğrenilmiş olasılıklarla hesaplanan −log P olur.
2. Sabit tablo yerine ağırlıklardan türetilen PCFG ile değişken uzunluklu kod atama (Shannon sınırına yaklaşım).
3. Ebeveyn notasyonlu PCFG veya ağaç tabanlı n-gram ile bağlama duyarlı ağırlıklar.
4. Genel + proje içi ağırlıkların karıştırılması (PPM'deki adaptif modelleme gibi).
5. E-graph extraction maliyeti.

Kurallar:

- Semantik ağırlıksız kalır; ağırlıklar yalnız "hangi yazılış" sorusunu etkiler.
- Ağırlık tablosu codebook ve modelle birlikte sürümlenir.
- En iyi ağırlık kaynağı modelin kendi olasılıklarıdır (damıtma).

## Kritik metrik

Ham token sayısı yanıltıcıdır. Hedef, modelin programı üretmek için harcadığı toplam bilgidir: token sayısı × token başına zorluk (perplexity), yani toplam NLL. Kanonikleştirme, makro seçimi ve kod atama bu metrikle optimize edilir.
