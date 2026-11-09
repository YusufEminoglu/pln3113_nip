# pln3113_nip — Geliştirme seti v1.7

Hedef: eklenti "plan çizen" araçtan "plan teslim eden" araca. Her madde bir testle doğrulanan kabul
ölçütleriyle biter; madde bitince `pf verify pln3113_nip` iki QGIS sürümünde geçer.

## 1. Plan bilançosu (nüfus planın kendisinden)
Mevzuat (MPYY Ek-1e açıklama 1): brüt nüfus yoğunluğu, bir hektar brüt yapı alanına düşen nüfustur.
Brüt yapı alanı = imar parselleri + kendi kullanımları için gereken yeşil alanlar, kentsel sosyal ve teknik
altyapı alanları + iç yollar.

Uygulama: konut adasının yoğunluk kademesi (GelismeKonutAlaniYogunluk, MevcutKonutYogunluk) alt ve üst
sınır verir; YogunlukDeger girilmişse ikisi de odur. Brüt yapı alanı = konut adası + yerel donatı (Ek-2
kategorileri: eğitim, sağlık, sosyal-kültürel, ibadet, açık-yeşil, teknik altyapı) ve iç yolların (ikinci
derece yollar ve kavşak adaları) konut alanına oranla dağıtılan payı. Seçilirse yalnız aynı planlama birimi
(bölge katmanı) içinde dağıtılır. Karşılaştırma için yalnız konut adası üzerinden nüfus da verilir.

Kabul:
- Bilinen bir ızgarada alt/üst nüfus elle hesaplanan değere eşit (her iki yöntem).
- Seyrek (alt sınır yok) ve çok yüksek (üst sınır yok) kademede YogunlukDeger kullanılır; yoksa uyarı.
- Ek-2 Kıyas'ta "nüfusu plandan al" senaryo nüfusunu doldurur.
- Plan Çiz sayfasında canlı özet: konut alanı, brüt alan, alt-üst nüfus, Ek-2 açığı olan kategoriler.
- Plan raporu Excel'i: arazi kullanım dağılımı, yoğunluk ve nüfus tablosu, Ek-2 NİP tablosu.

## 2. 1/5000 pafta (PDF)
QGIS düzeni: harita 1/5000, lejant (yalnız kullanılan türler), kuzey oku, ölçek çubuğu, künye. Paftalama:
plan sınırını kaplayan A1/A0 paftalar. Kabul: düzen oluşur, ölçek tam 1/5000, PDF yazılır, lejantta boş tür yok.

## 3. Ada numaralandırma
Adalara bölge önekli sıra numarası (soldan sağa, yukarıdan aşağıya); bölünen ve birleşen adada numara
korunur ya da yeni numara alır; etiket. Kabul: numaralar benzersiz, sıra kuralı test edilir.

## 4. e-Plan uygunluk denetimi
Aktarımdan önce rapor: zorunlu alan, kod listesi, geometri, çakışma, boşluk. Kabul: bilinen hatalı veride
her hata türü raporda.

## 5. Meri - revizyon farkı
İki senaryo katmanı: değişen adalar, kullanım geçişi matrisi, alan farkı. Kabul: bilinen değişiklik doğru.

## 6. Yol ağı kalanları
Geri alma tek adım, eski veriye uyarı, köşe yarıçapı yol sınıfına göre, plan sınırında kesme, kısa refüj
Kontrol istisnası.

## 7. Hızlı fonksiyon paleti
En çok kullanılan kullanımlar renkli düğmeler: seçili adaya ya da boyacı gibi tıklanan adaya.
