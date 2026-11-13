# F03-T04 araç ve model hakları — ön kayıt

13 Kasım 2026, F03-T04 sentetik DEV için, denetlenen fixture'ların çalıştırılması ve mevcut bağımlılıkların kullanımı öncesi: [F01-T02 bağımlılık envanteri](F01-T02/dependencies.json) ile [OpenRewrite araştırması](../evidence/G01-index.md) ve [Temurin hakları](F03-T02-rights.md) incelendi. Proje yazımı sentetik DEV kaynaklarında mevcut OpenRewrite 8.90.4, ilgili kayıtlı JAR bağımlılıkları, Python ve mevcut JDK yerel test amacıyla kullanılabilir. F01 envanteri her bileşenin lisans ve hashini ayrı kaydeder; yeniden dağıtım yetkisi çıkarılmaz. Geliştirme/model yürütme öncesi JAR hashleri yeniden doğrulanır. Sentetik test, kör final veya özel veri kullanımı değildir.

## Model adayı

Yerel indirme, inference ve sentetik DEV değerlendirme için yönetici kapsamında: [mlx-community/Qwen3.5-9B-4bit](https://huggingface.co/mlx-community/Qwen3.5-9B-4bit/tree/8b2b98c00a6b4d291155e4890773ca8f769aee53), revision `8b2b98c00a6b4d291155e4890773ca8f769aee53`. Kart Apache-2.0 bildirir; [Base lisansı](https://huggingface.co/Qwen/Qwen3.5-9B-Base/blob/68c46c4b3498877f3ef123c856ecfde50c39f404/LICENSE) ve [instruct lisansı](https://huggingface.co/Qwen/Qwen3.5-9B/blob/c202236235762e1c871ad0ccb60c8ee5ba337b9a/LICENSE) aynı lisans türünde farklı dosyalardır. Kart metadata'sı Base, gövdesi instruct kaynak söyler; dönüşümde kullanılan kesin kaynak SHA ve ağırlıkların instruct ile eşitliği bilinmiyor. Yerel dar kullanım kararını köken kesinliği veya hukuki garanti gibi sunma. Eğitim, üçüncü tarafa aktarım, yeniden dağıtım ve ağırlık yayınlama pending.

[Pinned artifact metadata](https://huggingface.co/api/models/mlx-community/Qwen3.5-9B-4bit/revision/8b2b98c00a6b4d291155e4890773ca8f769aee53?blobs=true): iki ağırlık sırasıyla 5,349,771,222 ve 600,449,850 byte, SHA-256 `a68b87558c6ef43f74c2bd63ce7e9092ceddc3101f3def0030774bae5f42aadd` ve `b0a770bf8469c7f3f18756a0e0283f1c1174344a83e059a4e483f6af4907352d`; tokenizer SHA-256 `87a7830d63fcf43bf241c3c5242e96e62dd3fdc29224ca26fed8ea333db72de4`; config `a96942cb6a8a1d3f1d17514d81a1925d04362a6a3233b389d13012211baaa9f8`; tokenizer config `e98f1901ac6f0adff67b1d540bfa0c36ac1a0cf59eb72ed78146ef89aafa1182`. Diğer dosyalar kullanımdan önce SHA-256 ile kaydedilir; Git blob SHA-1, SHA-256 değildir. `trust_remote_code=false` zorunlu; API, mevcut araç ve JDK ile yeni kurulum yok.

Yalnız ön kayıtta tanımlanmış kaynak/loader engelinde [4B fallback](https://huggingface.co/mlx-community/Qwen3.5-4B-MLX-4bit/tree/32f3e8ecf65426fc3306969496342d504bfa13f3), revision `32f3e8ecf65426fc3306969496342d504bfa13f3`, ağırlık 3,034,300,695 byte ve SHA-256 `5fb9acd0246866381cf8c5c354c6db1019f6498eec4ccb4f5edcc71ffeacb2db`. [4B lisansı](https://huggingface.co/Qwen/Qwen3.5-4B/blob/851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a/LICENSE) Apache-2.0; dönüşüm kaynağının commit eşitliği ispatlanmadı. A/B aynı model; fallback önceki maliyet ve hataları silmez.

Bu kayıt indirme veya çıkarımın yapıldığı anlamına gelmez. İkisi de denetlenmiş uzaktan ön kayıt ve bağımsız incelemeden sonra; modelin yerel bellek/uygunluğu, doğruluğu ve güçlü baseline yeterliliği bilinmiyor. Model ağırlıkları Git'e girmez; görev artefaktlarının toplamı en çok 16 GiB.

## Sabit metadata envanteri (dosya indirmeden)

13 Kasım 2026'da [sabit revision metadata API](https://huggingface.co/api/models/mlx-community/Qwen3.5-9B-4bit/revision/8b2b98c00a6b4d291155e4890773ca8f769aee53?blobs=true) salt okunur sorgulandı: revision aynı, 13 dosya. Aşağıdaki normal Git dosyalarında değerler Git blob SHA-1 kimlikleridir; SHA-256 dosya hashleri değildir. Verifier, gerçek indirme sonrasında bunları `blob <boyut>\0<içerik>` üzerinden ayrıca doğrular ve bütün dosyalara ait SHA-256 manifestini yine zorunlu tutar. SHA-1 tek başına güçlü kriptografik köken kanıtı değildir. Üç LFS dosyasının `blobId` değeri pointer'a aittir, içerik hash'i olarak kullanılmaz; üstteki LFS SHA-256'ları doğrudan içerik için kullanılır.

| Dosya | Bayt | Git blob SHA-1 |
| --- | ---: | --- |
| .gitattributes | 1570 | `52373fe24473b1aa44333d318f578ae6bf04b49b` |
| README.md | 666 | `3c2aeb25cdf23c52dfa032b50bf8a4a07e4e2591` |
| chat_template.jinja | 7756 | `a585dec894e63da457d9440ec6aa7caa16d20860` |
| config.json | 3331 | `0435ae3f4b3c8b907f7359a2f8f7150d316f3435` |
| model.safetensors.index.json | 123592 | `d366fa524ccd8f4ed93a67c7857597dc56172b92` |
| preprocessor_config.json | 390 | `2ea84a437d448ff71b08df68fdd949d5cc4ebb64` |
| processor_config.json | 1300 | `7ad6acdf4203f22b7b990e36ccc3a1fe38563d5e` |
| tokenizer_config.json | 1139 | `a068e2468cff426a9b105006e74e044030a6faf4` |
| video_preprocessor_config.json | 385 | `3ba673a5ad7d4d13f54155ecd38b2a94a6dac8fe` |
| vocab.json | 6722759 | `0aa0ce0658d60ac4a5d609f4eadb0e8e43514176` |

API normal Git dosyaları için SHA-256 vermiyor; mevcut bilinen README/config/tokenizer_config SHA-256'ları korunur, kalan SHA-256'lar indirilmeden tamamlanmış sayılmaz. Metadata sorgusu model dosyası indirmedi. Kart metadata Base derken gövdesi instruct adını kullanıyor: bu kimlikler dönüşümün kesin kaynak commitini veya instruct ağırlıklarıyla eşitliğini kanıtlamaz.


## Kullanıcının seçtiği NVIDIA hosted DEV seçeneği

[NVIDIA model kartı](https://docs.api.nvidia.com/nim/reference/nvidia-nemotron-3_5-super-vl-120b-a12b) model lisansını OpenMDW-1.1 ve hosted trial için [API Trial Terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf) gösterir. Trial §§1.2/1.4 iç değerlendirme ve production kullanımına, §4.2 Generated Content paylaşımına, §4.12 rekabet kullanımına ve §3.3 içerik kullanımına ilişkin koşullar içerir. Projenin 4.12 kapsamına girip girmediği ve koşulların somut uygulanması hakkında kesin hukuki sonuç verilmez; ürün ya da dağıtım hakkı varsayılmaz. Bu seçenek yalnız kendi sentetik DEV verisinin iç değerlendirmesiyle sınırlıdır; modelin ham yanıtı ve Generated Content yalnız task-owned yerel alanda kalır, Git ve açık yorumlara alınmaz. Özel/final/oracle verisi gönderilmez. [GPU ölçümü istisnası](../decisions/F03-T04-nvidia-gpu-exception-v1.md) başka görev veya ürüne yayılmaz. Bu kayıt gerçek çağrının yapıldığını veya hak belirsizliğinin ortadan kalktığını göstermez.
