# pln3113_nip — Geliştirme seti v1.15

Kaynak: Plan Çiz dışındaki dokuz sayfanın dört bağımsız denetimi (16 Kasım 2026): ağ ve erişim, nüfus /
NİP & DOP / Ek-2, veri hazırlama ve kod sağlığı, öğrenci deneyimi. Bulguların çoğu offscreen QGIS'te
yeniden üretildi (öğrencinin 2SFCA verisi dahil).

Hedef: bütün eklentiyi Plan Çiz'in düzeyine çıkarmak. Bu düzeyin ölçütü:
- her araç sayı ve geometri doğrulayan değer testleriyle korunur (yüklenmesi yetmez);
- öğrencinin yanlış katman ya da sütun seçmesi sessiz ve inandırıcı görünen yanlış sonuç üretmez, Türkçe
  ve açık bir uyarıyla durur ya da sorunu söyler;
- uzun işlerde ilerleme ve iptal vardır, iptal yarım çıktı bırakmaz;
- sayfalar aynı düzeni, birimleri, sayı biçimini ve sade Türkçeyi kullanır; rehber araçların yaptığını
  birebir anlatır;
- kullanımdan kalkmış QGIS yöntemi kalmaz; Hub güvenlik ve Qt6 taramaları temiz kalır.

Set bitince `pf verify pln3113_nip` iki QGIS sürümünde geçer; yeni değer testleri plugins.toml'a kayıtlıdır.

## Aşamalar ve dosya sahipliği

- A. Ortak temel (tek ajan, önce): sütun tahmini, işlem çalıştırıcı (ilerleme, iptal, uyarılar), sayı biçimi,
  hata yardımcısı, kullanımdan kalkmış alan oluşturma taraması. Yeni modül core/arayuz.py ve core/compat.py.
  Bu aşama birleşince B dalları ondan açılır.
- B. Paralel (ayrık dosyalar; dock.py'de her ajan yalnız kendi sayfasının yöntemlerine dokunur):
  - B1 ağ ve erişim: core/planx_engine/*, ağ algoritmaları, core/erisim.py, Network sayfası.
  - B2 nüfus, NİP & DOP, Ek-2: core/nip_calculator.py, cohort.py, projection.py, allocation.py,
    vulnerability.py, tire_constants.py, ek2_kiyas*.py, nip_dashboard_builder.py, ilgili algoritmalar,
    Nüfus / NİP & DOP / Ek-2 sayfaları.
  - B3 veri hazırlama: cleaner.py, field_estimator.py, nip_workspace.py, yol algoritmaları (aşama 1-2,
    toplu platform), alg_birlesik_disa_aktar.py, Geometri / Veritabanı / Yollar / Saha sayfaları,
    provider.py grupları.
- C. Arayüz, metin ve rehber (B birleşince): sayfa düzeni, ipuçları, birimler, Türkçe metin, rehber.
- D. Bağımsız inceleme, iki sürümde tam test, öğrenci verisinde ölçüm, v1.15.0 yayını.

`dock.py`'nin sayfa modüllerine bölünmesi bu sette yok (v1.16): her sayfa bu turda değiştiği için bölme
şimdi büyük birleştirme çakışması getirir; denetim, B ve C bitince bölmenin güvenli olduğunu gösterdi.

## A. Ortak temel

A1. Sütun tahmini. Bugün her sayfa kendi tahminini yapıyor, büyük-küçük harfe ve Türkçe karaktere duyarlı;
2SFCA kapasite için `alan_m2`, NİP fonksiyon için `id`, Ek-2 için `alan_m2` seçiliyor. Tek işlev:
önce tam ad, sonra casefold ile Türkçe eşleşme; sütun türüne bakar (metin istenen yerde sayı seçmez);
kapasite ve nüfus için alan/m2/area sütunu asla kendiliğinden seçilmez.
Kabul: `kapasite`, `KAPASİTE`, `NÜFUS`, `Fonksiyon`, `plan_fonksiyon` doğru seçilir; `alan_m2` kapasite ve
nüfus için seçilmez; sayısal sütun fonksiyon için seçilmez.

A2. İşlem çalıştırıcı. 11 `processing.run` çağrısı arayüzü dondurur, iptal edilemez ve algoritmanın
uyarılarını öğrenciye göstermez. Ortak yardımcı: ilerleme penceresi (İptal), uyarıları toplayıp sonuç
penceresine ekler, iptalde katman eklemez, önceki çıktıyı adıyla değiştirir.
Kabul: NULL kapasiteli koşuda sonuç metni "kapasite değeri boş" içerir; iptalde projeye katman eklenmez;
iki koşu aynı sayıda katman bırakır.

A3. Sayı biçimi ve hata yardımcısı. Türkçe sayı (%36,44; 12.345; 0,068) tek işlevden; dock'taki 42
işleyicinin ham hata metni yerine Türkçe ileti + QgsMessageLog'a iz.
Kabul: zorlanmış bir hatada günlükte iz vardır; sonuç pencerelerinde `\d\.\d` ondalık yoktur.

A4. Kullanımdan kalkmış yöntemler. 138 `QgsField(…, QVariant.X)`, eski filtre ve enum yazımları compat
yardımcılarına; `hub_qt6_scan -v` uyarıları sıfıra iner.
Kabul: bütün algoritmalar DeprecationWarning hata sayılarak çalışır; tarama 0 uyarı.

## B1. Ağ ve erişim

B1.1 Eski hazır maliyet sütunları (öğrenci vakası). Metre ile çalışan araçlar (2SFCA, izokron, OD,
merkezilik) maliyet sütunu açıkça seçilmedikçe uzunluğu kullanır; hazır sütunlar varsa geometriyle
tutarlılığı denetlenir (maliyet/uzunluk oranı, tek tekrar eden değer, ortak düğüm numarası) ve uyarılır.
Kabul: öğrenci verisi olduğu gibi verildiğinde sonuç sütunsuz yolla aynıdır (804/1447 ada) ve uyarı çıkar.

B1.2 Ağa bağlanma ve kopukluk. Talep ve donatı en yakın kenara bağlanır, bağlanma mesafesi eklenir;
ortak köşesi olmayan kesişmeler düğümlenir; poligon donatıya sınırından erişilir; ağdan uzak nokta ve
ana ağ dışı parça sayılarıyla uyarılır.
Kabul: yoldan 600 m uzak donatı 400 m'de kapsanmaz; tek akıştaki 700 m'lik nokta 700±1 m okunur;
düğümsüz kesişme 1000±1 m okunur.

B1.3 Uzun işler. Space Syntax öğrenci verisinde ~23 dk, merkezilik ~44 dk sürüyor. A2 çalıştırıcısı,
5.000 parça üstünde süre tahmini ve onay, 5.000 düğüm üstünde örneklem varsayılanı; OD için kaynak başına
tek en kısa yol ağacı.
Kabul: 1.447×7 OD 30 s altında; iptal katman eklemez.

B1.4 Hesap hataları: betweenness yarıçapı (R=150'de ızgara testi), "Aks merkezilikleri" kapalıyken hata,
ön cephe (nesne kimliğiyle gruplama, mesafe sınırı, coğrafi KRS reddi), OD (i==j yalnız tek katmanda
atlanır, ulaşılamayan çift yazılır), A/B karşılaştırmada orta nokta (A==B hiçbir değişiklik vermez),
2SFCA'da iptal, aynı yerdeki iki donatı (yük kapasiteye göre paylaşılır), EPSG:3857 ölçeklemesi, stiller
(betw_norm, NACH_<yarıçap>, eşit dilimler).
Kabul: her biri için denetimdeki sayısal test (tests/test_ag_degerleri_qgis.py).

## B2. Nüfus, NİP & DOP, Ek-2

B2.1 Tek nüfus hesabı. NİP & DOP net ada × yoğunluk, plan bilançosu Ek-1e açıklama 1'e göre brüt yapı
alanı kullanıyor (aynı planda 2.500 ve 3.750 kişi). İki sayfa da `kademe()`/`dagit()` kullanır,
YogunlukDeger okunur, "Ç" katlanır ("Çok Yüksek" 401 üstü).
Kabul: iki sayfada aynı toplam.

B2.2 Tek kullanım sınıflaması. DOP, Ek-2 ve Ek-2 Kıyas sayfaları kullanım sınıfını ayrı ayrı ve alt dize
eşleşmesiyle buluyor; "TIR, KAMYON, MAKİNE PARKI" yeşil alan, "İLKÖĞRETİM" eğitim dışı sayılıyor.
Tek sınıflama işlevi `mpyy_tur`'a göre çalışır.
Kabul: katalogdaki 199 adın hepsi bütün sayfalarda aynı sınıfı alır.
(DOP'a girip girmeyeceği kararı aşağıda "Karar bekleyenler"de.)

B2.3 Sessiz yanlış sonuçlar: sınır kutusunun ada katmanını kendiliğinden seçmesi (DOP "yasal uygun"
görünür), sınırdan büyük ada toplamı (yol 0, paylar %117), kesişmede düşen poligon parçası, nüfus
girişinde noktanın silinmesi ("87571.0" → 875.710), göç oranı 1 kabulü, hedef 0, kural kutusunun açılınca
yaya katsayısını değiştirmesi, EPSG:3857'de kırılganlık mesafeleri.
Kabul: her biri ileti verir ya da reddeder; kutu açık/kapalı aynı özet.

B2.4 Kohort 75-79 hayatta kalma (80+ 2045'te %20 düşük). Kabul: durağan girdide 80+ ±%0,1 korunur.

B2.5 Ek-2 nüfus grubu: tek "İlçe projeksiyon nüfusu" girdisi (varsayılan hedef + kırsal).
Kabul: 65.000 + 26.000 "75.001-150.000" grubuna düşer.

B2.6 Çıktılar: tekrar koşuda katman çoğalması, CSV yerine xlsx, panoda kimlik ve renk, ham anahtar adları.

## B3. Veri hazırlama

B3.1 Saha/Yapı: KAKS ve ortalama kat brüt inşaat alanından; iş sayısı ada başına yuvarlanır; kullanım
sınıfı ortak tablodan; büyük-küçük harfsiz sütun; metre KRS denetimi; aynı katman ada ve bina olamaz;
önceki çıktı üzerinde tekrar koşu eski değerleri bırakmaz; uyarılar gösterilir.
Kabul: denetimdeki altı düzenek (3 katlı blok 3,0 ve 0,12; 30 dükkân 25 iş; KULLANIM; EPSG:4326 ...).

B3.2 Geometri onarımı onarılan poligonu düşürmez; kopya ayıklama öznitelikleri farklı kopyayı silmez,
benzemeyen poligonu kopya saymaz.
Kabul: [diken, sıfır alan, geçerli] → 2 nesne; yalnız öznitelikleri aynı kopya silinir.

B3.3 Yollar: aşama 1'de sol ve sağ kaldırım yer değiştiriyor (işaret); aşama 2 ve toplu platform Plan Çiz
motoruna (`_yollari_kur`) bağlanır (312 parça 92 s → 10 s altı), tek geri alma adımı, iptal geri alır;
genişlikte "12,5" okunur; okunamayan değer (ör. "20 m") okunmaz, varsayılan genişlikle alınır ve uyarılır.

B3.4 Veritabanı ve dışa aktarım: özel KRS korunur, coğrafi KRS reddedilir, e-Plan aktarımı büyük-küçük
harf farklı yolda kendi girdisini silmez, kaydedilmemiş düzenleme uyarılır.

B3.5 Processing: grup kimliği ve adı birebir, yardım metni boş araç kalmaz; ölü kod (~400 satır) çıkar.

## C. Arayüz, metin ve rehber

C1. Her sayfa Plan Çiz düzeninde: üstte kısa tanım kartı, numaralı adımlar, ana düğme girdilerin hemen
altında, sonuçlar çalıştırınca açılır; açılış sayfası Plan Çiz.
Kabul: her sayfada tanım kartı var; ana düğme 1366×728'de kaydırmadan görünür.

C2. Tutarlılık: her girdinin ipucu var; birim yazımı tek ("m"); Türkçe sayı biçimi; "Yeterli (Adequate)"
gibi karışık etiketler Türkçe.

C3. Türkçe metin Plan Çiz'in diliyle: kalın etiketli satır başları, ünlemler, "Tebrikler!" ve abartılı
ifadeler kalkar.
Kabul: arayüzde `<b>…:</b>` etiketi ve "!" ile biten metin yok.

C4. Rehber: sayfa düğmeleri ilgili bölüme açılır; çıktı adları, düğme adları, yöntemler (çürüme işlevi,
İller Bankası yöntemi, kat varsayımı, kopya ayıklama) kodla aynı; olmayan araç (DEM eğim) anlatılmaz;
Nüfus ve Yollar sayfalarına adım adım bölüm; matematik KaTeX.
Kabul: rehberdeki her düğme adı dock'ta vardır.

## Kararlar (mevzuat yorumu, 16 Kasım 2026)

K1. MİA, lojistik, toplu işyerleri, yükseköğretim, terminal ve plaj DOP (kamu kesintisi) sayılmaz; 3194
md. 18'deki umumi hizmet listesinde değiller. Bütün sayfalarda aynı (B2.2).
Kabul: MİA'lı düzenekte DOP %40 (bugün %50).

K2. NİP & DOP'taki "%75 açık-yeşil" göstergesi Ek-2 standardına göre açık-yeşil yeterliliğini gösterir;
uydurma %75 eşiği, otoparkın park sayılması ve "mevzuat açısından zorunludur" metni kalkar.
Kabul: Ek-2'ye uyan düzenekte gösterge yeterli (%100) ve "zorunludur" yok.

K3. Ek-1e'nin açık uçlu kademelerinde (seyrek 50 altı, çok yüksek 401 üstü) alt-üst nüfus için
YogunlukDeger kullanılır; boşsa uyarılır ve kademenin bilinen sınırı alınır (seyrek 0–50, çok yüksek 401).
Uydurma 25 ve 600/900 sınırları kalkar (test_pure_logic.py'deki 900 kilidi de).
Kabul: YogunlukDeger'siz çok yüksek ada uyarı verir ve 401 ile hesaplanır.

K4. Ek-2 standart grubu tek bir "İlçe projeksiyon nüfusu" girdisiyle seçilir; varsayılanı hedef + kırsal
nüfustur (Ek-2 açıklama 1). NİP, Ek-2 Kıyas ve bilanço aynı grubu kullanır (B2.5).
Kabul: 65.000 + 26.000 "75.001-150.000" grubuna düşer; üç sayfa aynı grubu gösterir.

K5 (17 Kasım 2026). Günübirlik tesis, endüstriyel gelişme bölgesi, tuzla, rafineri-petrokimya, türbin,
doğalgaz ve regülatör alanları DOP (kamu kesintisi) sayılmaz, tahsis edilir. Makilik-fundalık ve arazi
kullanımı devam ettirilerek korunacak alanlar (doğal ve ekolojik yapısı korunacak alan, ekolojik öneme
sahip alan) kumsal-plaj gibi harice ayrılır, DOP esas alanına girmez. Bütün sayfalarda aynı (B2.2).
Kabul: konut, park, günübirlik tesis ve makilik düzeneğinde DOP %37,5 (bugün %70).

K6 (17 Kasım 2026; master kararı, kullanıcı onayına sunuldu). Karma alanlarda (ticaret-konut,
ticaret-turizm-konut) YogunlukDeger girilmişse nüfus = alan x YogunlukDeger; uydurma pay ve brüt yapı alanı
payı yoktur. YogunlukDeger boşsa nüfus 0 sayılır ve adalar adlarıyla uyarılır ("karma alanda YogunlukDeger
girilmedi; nüfus 0 sayıldı"). NİP & DOP ve plan bilançosu aynı hesabı yapar, ikisi de uyarır.
Kabul: YogunlukDeger 300 girilmiş 1 ha karma ada 300 kişi; boş karma ada 0 kişi ve uyarıda adıyla geçer.

K7 (17 Kasım 2026; master kararı, kullanıcı onayına sunuldu). K1 ve K5 ile aynı ilke: yalnız 3194 md. 18'deki
umumi hizmetler kamu kesintisidir. Ayrıca gar, raylı sistem, havaray ve havai hat istasyonları, toplu taşıma
aktarma alanı, şarj istasyonu, fuar,
tehlikeli atık tesisi, sokak hayvanları barınağı ve kamu hizmet alanı (resmî kurum) DOP sayılmaz, tahsis
edilir. Mezarlık harice kalır. Bütün sayfalarda aynı (B2.2).
Kabul: kataloğun 199 adında yalnız bu on ad değişir; düzenek fikstürü DOP değişimini gösterir.

K8 (17 Kasım 2026; master kararı, kullanıcı onayına sunuldu). YogunlukDeger kademesinin Ek-1e aralığının
dışındaysa planlamacının değeri olarak kullanılır, ada adıyla uyarılır. Adında yoğunluk kademesi olmayan konut
sessizce orta sayılmaz: YogunlukDeger varsa o kullanılır, yoksa orta kademe; iki durumda da uyarılır.
Kabul: orta kademede YogunlukDeger 300 ada adıyla uyarılır; "Konut Alanı" orta kademeyle ve uyarıyla
hesaplanır, "Konut 2025" seyrek sayılmaz.

## Bu sette olmayanlar
- dock.py'nin sayfa modüllerine bölünmesi (v1.16; gerekçe yukarıda).
- Plan Çiz ve yol motoru (v1.14 serisinde tamamlandı).
