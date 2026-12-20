# -*- coding: utf-8 -*-
"""İrdeleme: planı kuruldukça sorgulayan analizler (ağ, erişim, konut, ilişkiler).

Her analiz isteğe bağlı çalışır (canlı hesap yok), ``IrdelemeSonucu`` döndürür: stilli bellek katmanları,
tablo, özet göstergeler ve uyarılar. Hesaplar çevrimdışıdır; yol ağı yalnız Yolorta akslarıdır, "plan yol
ağını hazırla" adımından geçer (otoyol yürünmez, erisim.py ile aynı kural) ve ağ mesafeleri metredir.

Ağ analizleri Ağ sayfasının araçlarıyla aynı motoru kullanır (planx_engine) ve aynı girdiyi verir:
- Konut, donatı ve ticaret adalarının başlangıç ve hedef noktası ön cephe servis noktasıdır
  (core/on_cephe.py, Ağ sayfası "7. Ön cephe" aracıyla aynı kural: ada başına tek nokta, yola en yakın
  dış kenarın orta noktası, azami 100 m). Ada ağırlık merkezi, iç nokta ya da sınır örneklemesi kullanılmaz.
  Konut adasının nüfusu tek servis noktasında toplanır; bölünmez, çift sayılmaz. Ağ mesafesine iki uçta da
  servis noktasının yola yürüyüşü eklenir.
- Hizmet alanı (yeşil, sosyal donatı, izokron) Ağ sayfası "4. İzokron" aracının kurduğu alandır
  (core/hizmet_alani.py): erişilen yol parçaları yürüme mesafesinin bittiği yerde kırpılır ve yöntem ayarına
  göre (varsayılan yol tamponu, Ağ sayfasıyla aynı) poligona çevrilir; sabit bir tampon yarıçapı yoktur.
- Merkezilik ve OD, Ağ sayfası "2. Merkezilik" ve "3. OD ve rota" araçlarıyla aynı hesaptır (core/ag_analiz.py).

- ``ulasim``: Yolorta ağı: yol tipine göre uzunluk, kavşaklar (derece >= 3), çıkmaz uçlar, kopuk parçalar,
  kavşak yoğunluğu, kavşaklar arası ortalama aks uzunluğu; taşıt ağında (otoyol dahil) açısal segment
  analizi NAIN ve NACH (Hillier, Yang ve Turner 2012) n ve 800 m yarıçaplarında (planx_engine.syntax).
- ``merkezilik``: yaya ağında (otoyol hariç) aradalık ve yakınlık (Ağ sayfası 2. araç), 800 m ve bütün ağ.
- ``yesil``: Ek-2 açık-yeşil alan adalarının yürüme hizmet alanları (MPYY md. 12 mesafeleri) ve alan
  dışında kalan konut adaları.
- ``izokron``: Ek-2 donatı kategorilerinin 400, 800 ve 1.200 m yürüme izokronları ve pedshed oranı.
- ``od``: konut adalarından her kategorinin en yakın donatısına ağ rotası ve OD matrisi.
- ``sosyal``: eğitim, sağlık, ibadet ve sosyal-kültürel donatı erişimi (erisim.erisim_hesapla).
- ``e2sfca``: donatı kategorisi başına iki adımlı yüzen etki alanı erişilebilirliği.
- ``konut``: kademe, brüt ve net yoğunluk, nüfus (tek katman, birden çok adlı stil).
- ``birim_ek2``: planlama birimi başına Ek-2 karşılama oranları.
- ``yesil_kisibasi``: konut adası başına yürüyerek erişilebilir yeşil alan ve kişi başı değeri.
- ``okul_kapasite``: eğitim adalarının Ek-2 alt kullanım kapasitesi, yük oranı ve asgari alan denetimi.
- ``ticaret``: konut adalarının MİA, ticaret ve ticaret-konut adalarına ağ mesafesi.
- ``afet``: afet toplanma alanlarının yürüme hizmet alanı (yeşil ile aynı makine), erişen nüfus, kişi başı
  erişilebilir toplanma alanı ve kapasite (alan / m² kişi) ile paylaşımlı yük; büyüklük eşiğini aşan parkların geçici
  barınma (çadırkent) kapasitesi, plan nüfusunu karşılama oranı ve konut adalarından en yakın barınma alanına ağ
  mesafesi.

Her çalıştırmanın başında bir kez "veri ön kontrolü" (core/on_kontrol.py) hesaplanır: geçersiz ve boş geometri,
KRS uyuşmazlığı, kademesi belirsiz eğitim ve ibadet adaları, tanınmayan fonksiyon adları. Bulgular her sonuca uyarı
(tekil) olarak, Excel'e ayrı satır ve sayfa olarak yazılır; geçersiz ada geometrisi hesapta bellekte onarılır.

E2SFCA (saf işlevler ``agirlik`` ve ``e2sfca``)
------------------------------------------------
Arz ``S_j``: donatı adasının alanının Ek-2 standardına (m²/kişi) bölümü, yani standartta hizmet verebileceği
kişi sayısı. Talep ``P_i``: konut adasının nüfusu. Mesafe ``d_ij``: ağ üzerinde yürüme (m). Birinci adım
``R_j = S_j / sum_i P_i W(d_ij)``; ikinci adım ``A_i = sum_j R_j W(d_ij)``. ``A_i = 1``: standart karşılanıyor.
``L_j = sum_i P_i W(d_ij) / S_j``: donatının yük oranı (> 1 aşırı yüklü). Azalma işlevi ``W``, eşik ``d0`` içinde:
- ``klasik``: W = 1 (2SFCA; Luo ve Wang 2003),
- ``bant`` (varsayılan): eşiğin üçte biri 1,00; üçte ikisi 0,68; eşik 0,22 (E2SFCA; Luo ve Qi 2009),
- ``gauss``: W = exp(-d² / (2 s²)), s = d0 / sqrt(2 ln 100), yani W(d0) = 0,01.
Eşik dışında W = 0.

Kaynaklar: Luo, W., Wang, F. (2003). Measures of spatial accessibility to health care in a GIS environment.
Environment and Planning B 30(6), 865-884. Luo, W., Qi, Y. (2009). An enhanced two-step floating catchment
area (E2SFCA) method for measuring spatial accessibility to primary care physicians. Health & Place 15(4),
1100-1107. Hillier, B., Yang, T., Turner, A. (2012). Normalising least angle choice in Depthmap. Journal of
Space Syntax 3(2), 155-193.
"""
from __future__ import annotations

import contextlib
import math
import time
from dataclasses import dataclass, field

from .guvenli_dizin import dizine_ekle
from .erisim import (
    MESAFELER,
    OTOYOL,
    ErisimHatasi,
    varsayilan_mesafeler,
)

OZELLIK = "pln3113_nip/irdeleme_kod"          # katmanın hangi analizden geldiği
GIZLI_OZELLIK = "pln3113_nip/irdeleme_gizli"  # projeye eklenince varsayılan olarak kapalı
GRUP_ADI = "İrdeleme"
ONEK = "İrdeleme · "


class IrdelemeHatasi(ValueError):
    """İrdeleme çalıştırılamıyor (kullanıcıya gösterilecek Türkçe ileti)."""


class IrdelemeIptal(Exception):
    """Kullanıcı hesabı iptal etti."""


@dataclass
class IrdelemeSonucu:
    kod: str
    baslik: str
    katmanlar: list = field(default_factory=list)          # katman ağacı sırası: ilki en üstte
    tablo_basliklari: list = field(default_factory=list)
    tablo: list = field(default_factory=list)
    ozet: list = field(default_factory=list)                # [(gösterge, değer metni)]
    uyarilar: list = field(default_factory=list)
    sure_s: float = 0.0
    on_kontrol: list = field(default_factory=list)          # [(gösterge, değer)]: veri ön kontrolü (bağlamda bir kez)


IRDELEMELER = (
    ("ulasim", "Ulaşım ağı",
     "Yolorta ağı: yol tipi uzunlukları, kavşak ve çıkmaz sayısı, kopuk parçalar, NAIN ve NACH.", "Ağ"),
    ("merkezilik", "Ağ merkeziliği",
     "Yaya ağında aksların aradalık ve yakınlık merkeziliği (800 m ve bütün ağ).", "Ağ"),
    ("yesil", "Yeşil alan erişimi",
     "Yeşil alan adalarının yürüme hizmet alanı; alan dışında kalan konut adaları ve nüfus.", "Erişim"),
    ("sosyal", "Sosyal donatı erişimi",
     "Eğitim, sağlık, ibadet ve sosyal-kültürel donatıya yaya erişimi ve sunum endeksi.", "Erişim"),
    ("e2sfca", "Donatı erişilebilirliği (E2SFCA)",
     "Kategori başına arz-talep dengeli erişilebilirlik (1 = standart karşılanıyor) ve donatı yükü.", "Erişim"),
    ("yesil_kisibasi", "Kişi başı erişilebilir yeşil",
     "Konut adasından yürüyerek erişilen yeşil alan ve kişi başı değeri.", "Erişim"),
    ("izokron", "Donatı izokronları",
     "Donatı kategorilerinin 400, 800 ve 1.200 m yürüme izokronları ve pedshed oranı.", "Erişim"),
    ("od", "OD matrisi (en yakın donatı)",
     "Konut adalarından her kategorinin en yakın donatısına ağ rotası ve mesafe matrisi.", "Erişim"),
    ("afet", "Afet toplanma ve barınma alanları",
     "Toplanma alanlarına yürüme erişimi, kişi başı alan ve kapasite; büyük parkların geçici barınma kapasitesi ve "
     "barınma alanına ağ mesafesi.", "Erişim"),
    ("konut", "Konut yoğunluğu",
     "Konut ve karma adaların kademesi, brüt ve net yoğunluğu, nüfusu.", "Konut"),
    ("ada_kunyesi", "Ada künyesi",
     "Her ada için nüfus (YogunlukDeger), istihdam, yolculuk, DOP sınıfı, brüt yapıya girişi, meri plana ve mevcuda "
     "göre nüfus artışı, okul çağı, su, atık, otopark ve emisyon.", "Konut"),
    ("okul_kapasite", "Okul kapasitesi",
     "Eğitim adalarının Ek-2 alt kullanım kapasitesi, yük oranı ve asgari alan denetimi.", "İlişkiler"),
    ("ticaret", "Ticaret ve merkez erişimi",
     "Konut adalarının MİA, ticaret ve ticaret-konut adalarına ağ mesafesi.", "İlişkiler"),
    ("birim_ek2", "Planlama birimi Ek-2 karşılaması",
     "Planlama birimi başına Ek-2 kategorilerinin karşılanma oranı; hangi birimde ne eksik.", "İlişkiler"),
)
_BASLIK = {k: b for k, b, _a, _g in IRDELEMELER}

# Afet toplanma ve barınma ölçütleri: imar mevzuatında (MPYY dahil) sabit bir değer yoktur; varsayılanlar literatür
# değeridir, Ayarlar'dan değişir ve her çıktıda kaynağıyla "mevzuatta sabit değil" diye işaretlenir.
# - Toplanma 1,5 m²/kişi (brüt; net 0,5): JICA ve İBB (2002) Disaster Prevention/Mitigation Basic Plan in Istanbul,
#   Final Report Vol. 2, s. 10-26 ve 10-79. Alternatifler: 2,0 (İstanbul AFAD 15.11.2020 açıklaması, "2 m²'nin
#   üzerine" hedefi); 4,0 (İzmir İl Afet Müdahale Planı, Çınar, Akgün ve Maral 2018, Planlama 28(2), s. 181).
# - Toplanma yürüme eşiği 500 m: Çınar, Akgün ve Maral (2018) s. 181; Japonya NILIM 500 m havzası. JICA Ana Rapor'da
#   mesafe yoktur, JICA diye atfedilmez. Alternatif 300 m.
# - Barınma 45 m²/kişi (hizmetler dahil kamp tipi yerleşim; ortak hizmetler dışarıdaysa 30): Sphere Handbook (2018)
#   Shelter standard 2, s. 250-251. Türkiye uygulaması daha düşüktür (JICA 2002 s. 10-27: 9-10 m²/kişi).
# - Barınma büyüklük eşiği 10 ha: Japonya MLIT Tebliğ 766 (2004/2014) geniş alan tahliye yeri (広域避難場所) ve NILIM
#   No. 984 Tablo 参-3. Japon normunun aktarımıdır, Türk mevzuatı değildir.
# - Barınma mesafesi 2 km (ağ): NILIM bölge afet üssü (地域防災拠点) yürüme havzasının benzetmesi; Türkiye'de ve
#   Sphere'de sayısal standart yoktur. Yalnız bilgi amaçlı bir sınıf sınırıdır.
AFET_TOPLANMA_M2 = 1.5
AFET_TOPLANMA_ESIK_M = 500.0
AFET_BARINMA_HA = 10.0
AFET_BARINMA_M2 = 45.0
AFET_BARINMA_MESAFE_M = 2000.0
AFET_KAYNAGI = ("toplanma 1,5 m²/kişi brüt: JICA ve İBB 2002, Vol. 2 s. 10-26; 500 m yürüme: Çınar, Akgün ve Maral "
                "2018, Planlama 28(2) s. 181. Alternatifler: 2,0 m² İstanbul AFAD 2020; 4,0 m² İzmir İl Afet Müdahale "
                "Planı")
BARINMA_KAYNAGI = ("barınma 45 m²/kişi: Sphere Handbook 2018, Shelter std. 2 s. 250-251 (ortak hizmetler dışarıdaysa "
                   "30; Türkiye uygulaması 9-10, JICA ve İBB 2002 s. 10-27); 10 ha eşik: Japonya MLIT geniş alan "
                   "tahliye yeri normu (Türk mevzuatı değil); 2 km: NILIM afet üssü havzası benzetmesi")
AFET_UYARI_ONEKI = "Mevzuatta sabit değil; literatür değeri"


VARSAYILAN_AYARLAR = {
    "nufus": "ust",                                # "ust", "alt" ya da "orta"
    "e2sfca_esik_m": varsayilan_mesafeler(),       # erisim.MESAFELER anahtarlarıyla (MPYY md. 12)
    "azalma": "bant",                              # "bant", "gauss" ya da "klasik"
    "yesil_yaricap_m": 500.0,                      # kişi başı erişilebilir yeşil yarıçapı
    "otoyol_haric": True,                          # yaya ağında otoyol yürünmez
    "ag_yaricap_m": 800.0,                         # NAIN/NACH ve merkezilik yerel yarıçapı
    "izokron_bantlari_m": (400.0, 800.0, 1200.0),  # izokron yürüme bantları (Ağ sayfası varsayılanı)
    "hizmet_alani_yontemi": 3,                     # 0 yol tamponu, 1 içbükey zarf, 2 dışbükey zarf, 3 ağ ızgarası (İrdeleme varsayılanı)
    "hizmet_alani_tampon_m": 35.0,                 # yol tamponu genişliği (Ağ sayfası varsayılanı)
    "yoldan_tasma_m": 50.0,                        # ağ ızgarasında yoldan hücreye taşma payı (Esri "trim", Valhalla komşuluğu)
    "cephe_giris_adimi_m": 20.0,                   # donatı cephesinde giriş noktası aralığı; 0: yalnız klasik ön cephe noktası
    "ticaret_siniflari_m": (400.0, 800.0),         # ticaret erişim sınıfı sınırları
    "guzergah_dolambac_esigi": 1.5,                # OD: sapma oranı (ağ / kuş uçuşu) bu değer ve üstü "dolambaçlı" (Dill 2004)
    "od_rotalar": True,                            # OD: en kısa yol rotaları (Ağ sayfası OD aracının "Rotaları üret"i)
    "od_arzu_hatlari": True,                       # OD: kuş uçuşu arzu hatları (Ağ sayfası OD aracının "Arzu hatları")
    "okul_cagi_paylari": None,                     # okul yük kontrolü: kademe -> nüfus payı (boşsa tire_constants.OKUL_CAGI_PAYLARI)
    "grup_nufusu": None,                           # Ek-2 nüfus grubunu seçen ilçe nüfusu (boşsa projeden)
    "eslesmeler": None,                            # Ek-2 kıyasındaki elle eşleşmeler
    "nip_kurallari": None,                         # ada künyesi: NİP & DOP kurallar tablosu (açıksa; dop, employment, trips)
    "kiyas_katmanlari": None,                      # ada künyesi: {"meri" | "fiziki": (katman kimliği, kullanım sütunu)}
    "kunye_katsayilari": None,                     # ada künyesi: su, atık, emisyon katsayıları (boşsa ada_kunyesi varsayılanı)
    "afet_esik_m": AFET_TOPLANMA_ESIK_M,           # afet toplanma alanına yürüme eşiği (literatür; AFET_KAYNAGI)
    "afet_kisi_basi_m2": AFET_TOPLANMA_M2,         # toplanma alanında kişi başı alan (literatür; AFET_KAYNAGI)
    "afet_yesil_toplanma": True,                   # açık-yeşil alanlar (park ...) toplanma alanı sayılır (1.25'te
                                                   # "afet_yesil_dahil", varsayılanı False; eski anahtar okunur)
    "afet_barinma_esik_ha": AFET_BARINMA_HA,       # bu büyüklükte ve üstündeki park geçici barınma alanıdır (BARINMA_KAYNAGI)
    "afet_barinma_kisi_basi_m2": AFET_BARINMA_M2,  # barınma alanında kişi başı alan (literatür; BARINMA_KAYNAGI)
    "afet_barinma_mesafe_m": AFET_BARINMA_MESAFE_M,  # barınma alanına ağ mesafesi sınıf sınırı (benzetme; BARINMA_KAYNAGI)
}


# Hepsi hesap çıktısı (QGIS'siz): E2SFCA çekirdeği
BANT_ESIKLERI = (1.0 / 3.0, 2.0 / 3.0, 1.0)   # eşiğin kesirleri
BANT_AGIRLIKLARI = (1.0, 0.68, 0.22)           # Luo ve Qi 2009
GAUSS_UCUNDA = 0.01                            # gauss: W(d0)
AZALMA_YONTEMLERI = ("bant", "gauss", "klasik")
_AZALMA_ADLARI = {"bant": "bant (1,00 / 0,68 / 0,22)", "gauss": "Gauss (W(d0) = 0,01)", "klasik": "klasik 2SFCA (W = 1)"}


def agirlik(d, d0: float, yontem: str = "bant") -> float:
    """Mesafe ``d`` (m) için azalma ağırlığı; ``d0`` eşiğin ötesinde ve ulaşılamayan (None, inf, NaN) 0."""
    if yontem not in AZALMA_YONTEMLERI:
        raise ValueError(f"azalma yöntemi {AZALMA_YONTEMLERI} içinden olmalı: {yontem!r}")
    if d is None or d0 is None or d0 <= 0 or math.isnan(d) or math.isinf(d):
        return 0.0
    d = max(0.0, float(d))
    if d > d0 * (1.0 + 1e-9):
        return 0.0
    if yontem == "klasik":
        return 1.0
    if yontem == "bant":
        for kesir, w in zip(BANT_ESIKLERI, BANT_AGIRLIKLARI):
            if d <= d0 * kesir * (1.0 + 1e-9):
                return w
        return BANT_AGIRLIKLARI[-1]
    s2 = d0 * d0 / (2.0 * math.log(1.0 / GAUSS_UCUNDA))
    return math.exp(-d * d / (2.0 * s2))


@dataclass
class E2SFCASonucu:
    R: list          # donatı başına arz/talep oranı (kişi/kişi)
    A: list          # konut başına erişilebilirlik (1 = standart karşılanıyor)
    yuk: list        # donatı başına yük oranı L_j; arzı 0 olanda None
    hizmet: list     # donatı başına ağırlıklı talep sum_i P_i W(d_ij)


def e2sfca(arz: list, talep: list, mesafeler: list, d0, yontem: str = "bant") -> E2SFCASonucu:
    """İki adımlı yüzen etki alanı (E2SFCA; ``yontem="klasik"`` ile 2SFCA).

    ``arz[j]``: donatı j'nin kişi cinsinden kapasitesi; ``talep[i]``: konut i'nin nüfusu; ``mesafeler[i][j]``: i'den
    j'ye ağ mesafesi (None ya da inf: ulaşılamaz); ``d0``: eşik (tek sayı ya da donatı başına liste)."""
    n_j, n_i = len(arz), len(talep)
    esikler = list(d0) if isinstance(d0, (list, tuple)) else [d0] * n_j
    if len(esikler) != n_j or len(mesafeler) != n_i or any(len(m) != n_j for m in mesafeler):
        raise ValueError("arz, talep, mesafeler ve d0 boyutları uyuşmuyor")
    w = [[agirlik(mesafeler[i][j], esikler[j], yontem) for j in range(n_j)] for i in range(n_i)]
    hizmet = [sum(talep[i] * w[i][j] for i in range(n_i)) for j in range(n_j)]
    R = [arz[j] / hizmet[j] if hizmet[j] > 0 else 0.0 for j in range(n_j)]
    A = [sum(R[j] * w[i][j] for j in range(n_j)) for i in range(n_i)]
    yuk = [hizmet[j] / arz[j] if arz[j] > 0 else None for j in range(n_j)]
    return E2SFCASonucu(R, A, yuk, hizmet)


# ---------------------------------------------------------------------------
# Yardımcılar: sayı biçimi, iptal, ilerleme
# ---------------------------------------------------------------------------
def _s(x, n: int = 0) -> str:
    from .arayuz import sayi
    return sayi(x, n)


def _sade(x) -> str:
    """Tam sayıysa ondalıksız, değilse bir ondalıklı (10 ha, 1,5 m²)."""
    return _s(x, 0 if float(x).is_integer() else 1)


def _yuzde(pay) -> str:
    return "%" + _s(100.0 * pay, 1)


def _tr_bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")


def _yoldan_tasma(v) -> float:
    """``yoldan_tasma_m`` ayarı (yer metresi): 5 ile 300 arası; boşsa varsayılan 50."""
    from .hizmet_alani import ERISIM_M
    if v is None or v == "":
        return ERISIM_M
    try:
        m = float(v)
    except (TypeError, ValueError) as e:
        raise IrdelemeHatasi(f"Yoldan taşma metre cinsinden bir sayı olmalı: {v!r}") from e
    if not 5.0 <= m <= 300.0:
        raise IrdelemeHatasi(f"Yoldan taşma 5 ile 300 m arasında olmalı: {m:g}")
    return m


class _Baglam:
    """Bir çalıştırmanın ortak girdisi: katmanlar, bilanço, konut ve donatı adaları, yaya ağı. Her şey
    isteğe bağlı kurulur ve önbelleklenir (tümünü çalıştır tek ağ kurar)."""

    def __init__(self, project, ayarlar: dict, gb=None):
        self.project = project
        self.ayarlar = ayarlar
        self.gb = gb
        self.aralik = (0.0, 100.0)
        self._hazir = False
        self._bilanco = None
        self._konutlar = None
        self._tesisler = None
        self._ticaret = None
        self._afet = None
        self._afet_lojistik = 0
        self._on_kontrol = None
        self._ag = None
        self._yaya = None
        self._aks = None
        self._esikler = None
        self.yol_agi_raporu = None
        self._ag_istendi = False

    # -- iptal ve ilerleme ------------------------------------------------
    def kontrol(self) -> None:
        if self.gb is not None and self.gb.isCanceled():
            raise IrdelemeIptal("İrdeleme iptal edildi.")

    def ilerle(self, kesir: float) -> None:
        self.kontrol()
        if self.gb is not None:
            lo, hi = self.aralik
            self.gb.setProgress(lo + (hi - lo) * min(1.0, max(0.0, kesir)))

    # -- katmanlar --------------------------------------------------------
    def hazirla(self) -> None:
        if self._hazir:
            return
        from . import erisim as er
        from . import plan_araclari as pa
        from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
        from .mpyy_road import _alt
        ok, neden = plan_hazir_mi(self.project)
        if not ok:
            raise IrdelemeHatasi(neden)
        self.katmanlar = pa.ada_katmanlari(self.project)
        yollar, _eksik = MpyyYolCizimAraci.katmanlari_bul()
        self.yolorta = yollar["Yolorta"]
        self.krs = _alt(self.yolorta).crs()
        if not er._metrik_mi(self.krs):
            raise IrdelemeHatasi(
                f"Yol katmanının KRS'si ({self.krs.authid() or 'tanımsız'}) metre birimli bir projeksiyon değil: "
                "ağ mesafesi metre olarak ölçülemez. Planı metrik KRS'de (ör. TM/UTM) çizin.")
        self.olcek = er._yer_metresi_olcegi(self.krs, _alt(self.yolorta).extent(), self.project)
        self.katman_kimligi = {_alt(k).id(): k for k in self.katmanlar}
        self._hazir = True

    def krs_ye(self, katman, g):
        from qgis.core import QgsCoordinateTransform, QgsGeometry

        from .mpyy_road import _alt
        from .on_kontrol import gecerli_geometri
        alt = _alt(katman)
        g = QgsGeometry(gecerli_geometri(g))   # geçersiz ada bellekte onarılır (plan dosyası değişmez)
        if alt.crs() != self.krs:
            g.transform(QgsCoordinateTransform(alt.crs(), self.krs, self.project))
        return g

    @property
    def bilanco(self):
        if self._bilanco is None:
            from .plan_bilancosu import plan_bilancosu
            self.hazirla()
            self._bilanco = plan_bilancosu(self.project)
            self.kontrol()
        return self._bilanco

    def grup(self) -> tuple:
        """(Ek-2 nüfus grubunu seçen nüfus, uyarı ya da None)."""
        from .ek2_kiyas import ilce_projeksiyon_nufusu
        g = self.ayarlar.get("grup_nufusu")
        if not g or g <= 0:
            g = ilce_projeksiyon_nufusu(self.project)
        if g:
            return float(g), None
        return float(self.bilanco.ust_nufus), ("İlçe projeksiyon nüfusu girilmedi (NİP & DOP ya da Ek-2 Kıyas "
                                              "sayfasında): Ek-2 nüfus grubu planın üst nüfusundan seçildi.")

    def esikler(self) -> dict:
        """Erişim eşikleri (m): QgsSettings ya da varsayılan; ayarlardaki varsayılandan farklı değer kazanır."""
        if self._esikler is None:
            from .erisim import mesafeleri_oku
            d = mesafeleri_oku()
            for k, v in (self.ayarlar.get("e2sfca_esik_m") or {}).items():
                if k in MESAFELER and v and float(v) > 0 and float(v) != MESAFELER[k][0]:
                    d[k] = float(v)
            self._esikler = d
        return self._esikler

    def esik(self, anahtar: str) -> float:
        return self.esikler()[anahtar]

    # -- konut adaları ----------------------------------------------------
    @property
    def konutlar(self) -> list:
        if self._konutlar is not None:
            return self._konutlar
        from qgis.core import QgsFeatureRequest

        from . import erisim as er
        from .mpyy_road import _alt
        b = self.bilanco
        kip = self.ayarlar.get("nufus", "ust")
        if kip not in er.NUFUS_KIPLERI:
            raise IrdelemeHatasi(f"Nüfus kipi 'ust', 'alt' ya da 'orta' olmalı: {kip!r}")
        gruplar = {}
        for k in b.konut:
            gruplar.setdefault(k.anahtar[0], {})[k.anahtar[1]] = k
        out = []
        for kimlik, fidler in gruplar.items():
            katman = self.katman_kimligi.get(kimlik)
            if katman is None:
                continue
            alt = _alt(katman)
            istek = QgsFeatureRequest().setFilterFids(list(fidler))
            istek.setSubsetOfAttributes([a for a in ("AdaNo",) if alt.fields().indexOf(a) >= 0], alt.fields())
            for f in alt.getFeatures(istek):
                if not f.hasGeometry() or f.id() not in fidler:
                    continue
                k = fidler[f.id()]
                i = f.fields().indexOf("AdaNo")
                no = None if i < 0 or _tr_bos(f.attribute(i)) else str(f.attribute(i)).strip()
                out.append(_Konut(k.anahtar, k, no or None, k.fonksiyon, k.alan_m2, er._nufus(k, kip),
                                  self.krs_ye(katman, f.geometry())))
        out.sort(key=lambda t: (t.anahtar[0], t.anahtar[1]))
        self._konutlar = out
        return out

    # -- donatı ve ticaret adaları ---------------------------------------
    def _adalari_tara(self) -> None:
        from . import plan_araclari as pa
        from .ek2_kiyas import esle
        from .erisim import KATEGORILER, _istek, tesis_mesafe_anahtari
        from .kullanim_sinifi import _metin, afet_alani_turu, afet_lojistik_mi
        from .mpyy_road import _alt
        from .nip_workspace import MPYY_TYPE_PROPERTY
        from .plan_bilancosu import _olcer, yerel_donati_mi
        self.hazirla()
        ek2_anahtar = {k: a for k, a, _ad in KATEGORILER}
        eslesmeler = self.ayarlar.get("eslesmeler") or {}
        tesisler, ticaret, afet = [], [], []
        lojistik = 0
        for katman in self.katmanlar:
            olcer = _olcer(_alt(katman), self.project)
            alanlar = katman.fields()
            kavsak = alanlar.indexOf(pa.KAVSAK_ALANI)
            i_tur = alanlar.indexOf("mpyy_tur")
            i_no = alanlar.indexOf("AdaNo")
            katman_turu = katman.customProperty(MPYY_TYPE_PROPERTY)
            for f in katman.getFeatures(_istek(katman)):
                self.kontrol()
                if not f.hasGeometry() or not pa._ada_mi(katman, f):
                    continue
                if kavsak >= 0 and not _tr_bos(f.attribute(kavsak)):
                    continue
                fonksiyon = pa.ada_fonksiyonu(katman, f)
                if not fonksiyon:
                    continue
                tur = f.attribute(i_tur) if i_tur >= 0 else katman_turu
                tur = None if _tr_bos(tur) else str(tur)
                no = None if i_no < 0 or _tr_bos(f.attribute(i_no)) else str(f.attribute(i_no)).strip()
                anahtar = (_alt(katman).id(), f.id())
                hedef = eslesmeler[fonksiyon] if fonksiyon in eslesmeler else esle(fonksiyon, tur)
                if hedef and hedef[0] in ek2_anahtar and yerel_donati_mi(fonksiyon, tur):
                    tesisler.append(_Tesis(anahtar, fonksiyon, no, olcer.measureArea(f.geometry()),
                                           self.krs_ye(katman, f.geometry()), hedef[0], hedef[1],
                                           ek2_anahtar[hedef[0]], tesis_mesafe_anahtari(hedef[0], hedef[1])))
                metin = _metin(fonksiyon)
                if any(s in metin for s in (" MERKEZI IS ", " MIA ", " TICARET ", " CARSI ")):
                    ticaret.append(_Tesis(anahtar, fonksiyon, no, olcer.measureArea(f.geometry()),
                                          self.krs_ye(katman, f.geometry()), "TICARET", fonksiyon, "ticaret", ""))
                # Parklar her zaman aday: toplanma sayılıp sayılmaması _afet'te ayara bağlı, barınma büyüklüğe bağlı
                afet_turu = afet_alani_turu(fonksiyon, tur, True, hedef)
                lojistik += afet_lojistik_mi(fonksiyon, tur)
                if afet_turu:
                    afet.append(_Tesis(anahtar, fonksiyon, no, olcer.measureArea(f.geometry()),
                                       self.krs_ye(katman, f.geometry()), "AFET", afet_turu, "afet", "afet"))
        self._tesisler, self._ticaret, self._afet, self._afet_lojistik = tesisler, ticaret, afet, lojistik

    @property
    def tesisler(self) -> list:
        if self._tesisler is None:
            self._adalari_tara()
        return self._tesisler

    @property
    def ticaret(self) -> list:
        if self._ticaret is None:
            self._adalari_tara()
        return self._ticaret

    @property
    def afet(self) -> list:
        """Afet toplanma ya da barınma alanı adayı adalar (``kullanim_sinifi.afet_alani_turu``; ``alt``: toplanma,
        barinma, yesil). Açık-yeşil alanlar ayardan bağımsız hep listededir."""
        if self._afet is None:
            self._adalari_tara()
        return self._afet

    def on_kontrol(self):
        """Veri ön kontrolü (core/on_kontrol.py): bağlamda bir kez hesaplanır."""
        if self._on_kontrol is None:
            from .on_kontrol import topla
            self._on_kontrol = topla(self)
        return self._on_kontrol

    # -- ağ ---------------------------------------------------------------
    def aks_listesi(self) -> list:
        """Yolorta'nın bütün akslarından [(YolTip, tek parçalı çizgi)] (otoyol dahil). Akslar "plan yol ağını
        hazırla" adımından geçer (yol_agi_hazirla): eğriler düzleşir, çok parçalılar ayrılır, geçersiz ve kopya
        çizgiler onarılır, açık uçlar birleşir, kesişimler düğümlenir. Yapılan düzeltmeler ``yol_agi_raporu``nda
        ve analizin uyarılarındadır; plan veritabanı değişmez."""
        self._ag_istendi = True
        if self._aks is not None:
            return self._aks
        from qgis.core import QgsGeometry, QgsPointXY

        from . import yol_agi_hazirla as yah
        self.hazirla()
        try:
            parcalar, rapor, _krs, _olcek = yah._yol_agi_parcalari(
                self.project, self.yolorta, otoyol_haric=False, geri_bildirim=self.gb)
        except yah.YolAgiIptal as hata:
            raise IrdelemeIptal("İrdeleme iptal edildi.") from hata
        except yah.YolAgiHatasi as hata:
            raise IrdelemeHatasi(str(hata)) from hata
        self.yol_agi_raporu = rapor
        self._aks = [(p.tip or "2DereceYol",
                      QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in p.koord]))
                     for p in parcalar]
        self.kontrol()
        return self._aks

    def _yaya_akslari(self) -> list:
        """Yürünebilir akslar (otoyol hariç) numpy dizileri olarak."""
        import numpy as np
        out = []
        for tip, g in self.aks_listesi():
            if tip == OTOYOL and self.ayarlar.get("otoyol_haric", True):
                continue
            nokta = g.asPolyline()
            if len(nokta) >= 2:
                out.append(np.asarray([(p.x(), p.y()) for p in nokta], dtype=np.float64))
        return out

    @property
    def yaya(self):
        """Yaya ağı (``hizmet_alani.YayaGrafi``): hazırlanmış yürünebilir akslar, bir kez kurulur. Ada
        servis noktaları bağlanmadan yalnız ağ gerekenler (merkezilik) bunu kullanır."""
        if self._yaya is not None:
            return self._yaya
        from .hizmet_alani import YayaGrafi
        akslar = self._yaya_akslari()
        self.hazirla()
        try:
            self._yaya = YayaGrafi(akslar, self.olcek)
        except ValueError as e:
            raise IrdelemeHatasi("Yürünebilir yol aksı yok: önce Yolorta akslarını çizin (otoyol yürünmez).") from e
        self.kontrol()
        return self._yaya

    @property
    def ag(self):
        """Yaya ağı ve konut, donatı ile ticaret adalarının ön cephe servis noktaları (bir kez kurulur).

        Konut adası için tek nokta: core/on_cephe.py (Ağ sayfası "7. Ön cephe" aracıyla aynı işlev). Donatı ve
        ticaret adaları için yola bakan bütün cephe: klasik ön cephe noktası artı sınır boyunca ``cephe_giris_adimi_m``
        aralıklı girişler (``cephe_girisleri_toplu``); hesap bunların hepsini çok kaynaklı başlangıç sayar. Servis
        noktası yola ``ON_CEPHE_AZAMI_M``den uzaksa ada ağ dışıdır (``erisim`` boş)."""
        if self._ag is not None:
            return self._ag
        from .on_cephe import ON_CEPHE_AZAMI_M, cephe_girisleri_toplu, giris_erisimi, on_cephe_bul
        konutlar, tesisler, ticaret, afet = self.konutlar, self.tesisler, self.ticaret, self.afet
        ag = self.yaya
        adalar = list(konutlar) + list(tesisler) + list(ticaret) + list(afet)
        sonuc = on_cephe_bul([a.geom for a in adalar], ag.index, self.olcek, ON_CEPHE_AZAMI_M)
        for a, oc in zip(adalar, sonuc.noktalar):
            a.on_cephe = oc
            a.girisler = [oc] if oc is not None else []
            a.erisim = oc.erisim() if oc is not None else []
        karsi = list(tesisler) + list(ticaret) + list(afet)
        adim = self.giris_adimi()
        if karsi and adim > 0:
            girisler = cephe_girisleri_toplu([a.geom for a in karsi], ag.index, self.olcek, adim, ON_CEPHE_AZAMI_M,
                                             ana=[a.on_cephe for a in karsi])
            for a, gl in zip(karsi, girisler):
                a.girisler = gl
                a.erisim = giris_erisimi(gl)
        self.kontrol()
        self._ag = ag
        return ag

    def giris_adimi(self) -> float:
        """Donatı cephesi giriş aralığı (yer metresi; 0: yalnız klasik ön cephe noktası)."""
        v = self.ayarlar.get("cephe_giris_adimi_m")
        try:
            return max(0.0, float(20.0 if v is None else v))
        except (TypeError, ValueError) as e:
            raise IrdelemeHatasi(f"Cephe giriş aralığı metre cinsinden bir sayı olmalı: {v!r}") from e

    def yoldan_tasma(self) -> float:
        """Ağ ızgarasında yoldan taşma payı (yer metresi, ``yoldan_tasma_m`` ayarı)."""
        return _yoldan_tasma(self.ayarlar.get("yoldan_tasma_m"))

    def hizmet(self, tesisler: list, sinirlar: list) -> list:
        """Donatı başına {konut indisi: ağ mesafesi (m)} (yalnız donatının sınırı içinde kalanlar). Mesafe iki
        servis noktasının yola yürüyüşünü de içerir (ağ sayfası OD aracıyla aynı)."""
        import numpy as np
        ag, konutlar = self.ag, self.konutlar
        if not tesisler:
            return []
        self.ilerle(0.2)
        hedefler = [k.erisim[0] if k.erisim else None for k in konutlar]
        m = ag.mesafeler([t.erisim for t in tesisler], hedefler, max(sinirlar))
        self.ilerle(0.9)
        out = []
        for j, sinir in enumerate(sinirlar):
            ic = np.nonzero(m[j] <= sinir * (1.0 + 1e-9))[0]
            out.append({int(i): float(m[j, i]) for i in ic})
        return out

    def bagli_olmayan_uyarisi(self) -> list:
        from .on_cephe import ON_CEPHE_AZAMI_M
        _ = self.ag  # ön cephe servis noktaları atansın
        yok = [k for k in self.konutlar if not k.erisim]
        out = [f"{len(yok)} konut adası yol ağına bağlanamadı: ön cephesi yola {ON_CEPHE_AZAMI_M:g} m'den uzak "
               "(erişemiyor sayıldı)"] if yok else []
        yok_t = [t for t in self.tesisler if not t.erisim]
        if yok_t:
            out.append(f"{len(yok_t)} donatı adasının ön cephesi yola {ON_CEPHE_AZAMI_M:g} m'den uzak: "
                       "yürüyerek erişilemez sayıldı")
        return out

    def hizmet_ayari(self) -> tuple:
        """(yöntem, tampon m): Ağ sayfası izokron aracının yöntem ve yol tamponu ayarı."""
        from .hizmet_alani import TAMPON_M
        yontem = int(self.ayarlar.get("hizmet_alani_yontemi", 3))
        if yontem not in (0, 1, 2, 3):
            raise IrdelemeHatasi(
                f"Hizmet alanı yöntemi 0 (yol tamponu), 1 (içbükey), 2 (dışbükey) ya da 3 (ağ ızgarası) olmalı: {yontem!r}")
        return yontem, float(self.ayarlar.get("hizmet_alani_tampon_m") or TAMPON_M)


@dataclass
class _Konut:
    anahtar: tuple
    k: object                     # plan_bilancosu.KonutAdasi
    ada_no: str | None
    fonksiyon: str
    alan_m2: float
    nufus: float
    geom: object
    on_cephe: object = None       # core.on_cephe.OnCephe (yola uzaksa None)
    erisim: list = field(default_factory=list)   # [(yol kenarı, kesir, bağlanma mesafesi)]; boş: ağ dışı
    girisler: list = field(default_factory=list)  # [OnCephe]: konutta tek (klasik ön cephe)

    @property
    def etiket(self) -> str:
        return self.ada_no or f"#{self.anahtar[1]}"


@dataclass
class _Tesis:
    anahtar: tuple
    fonksiyon: str
    ada_no: str | None
    alan_m2: float
    geom: object
    ek2: str                      # Ek-2 kategorisi (EGITIM ...); ticaret için "TICARET"
    alt: str                      # Ek-2 alt kullanımı
    kat: str                      # erişim kategorisi anahtarı (egitim ...)
    mesafe_anahtari: str
    on_cephe: object = None
    erisim: list = field(default_factory=list)   # bütün cephe girişleri: [(yol kenarı, kesir, bağlanma mesafesi)]
    girisler: list = field(default_factory=list)  # [OnCephe]: ilki klasik ön cephe noktası

    @property
    def etiket(self) -> str:
        return self.ada_no or f"#{self.anahtar[1]}"


# ---------------------------------------------------------------------------
# Katman ve stil yardımcıları
# ---------------------------------------------------------------------------
def _renk(h: str, a: int = 255) -> str:
    return f"{int(h[1:3], 16)},{int(h[3:5], 16)},{int(h[5:7], 16)},{a}"


def _sembol(tur: str, renk: str, kalinlik: float = 0.3, boyut: float = 2.4, a: int = 200, cizgi: str = "#FFFFFF"):
    from qgis.core import QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol
    if tur == "fill":
        return QgsFillSymbol.createSimple({"color": _renk(renk, a), "outline_color": cizgi,
                                           "outline_width": str(kalinlik), "outline_width_unit": "MM"})
    if tur == "line":
        return QgsLineSymbol.createSimple({"line_color": _renk(renk), "line_width": str(kalinlik),
                                           "line_width_unit": "MM", "capstyle": "round"})
    return QgsMarkerSymbol.createSimple({"name": "circle", "color": _renk(renk), "size": str(boyut),
                                         "outline_color": "#FFFFFF", "outline_width": "0.2"})


def _bellek_katmani(geometri: str, ad: str, krs, alanlar: list):
    """``alanlar``: [(ad, "s" | "d" | "i")]. Alan adları Türkçe olabilir (URI yerine QgsField eklenir)."""
    from qgis.core import QgsField, QgsVectorLayer

    from .compat import FIELD_DOUBLE, FIELD_INT, FIELD_STRING
    tur = {"s": FIELD_STRING, "d": FIELD_DOUBLE, "i": FIELD_INT}
    katman = QgsVectorLayer(f"{geometri}?crs={krs.authid()}" if krs.authid() else geometri, ONEK + ad, "memory")
    if not krs.authid():
        katman.setCrs(krs)
    katman.dataProvider().addAttributes([QgsField(a, tur[t]) for a, t in alanlar])
    katman.updateFields()
    return katman


def _doldur(katman, satirlar: list) -> None:
    """``satirlar``: [(geometri, [öznitelikler])]."""
    from qgis.core import QgsFeature
    nesneler = []
    from qgis.core import QgsWkbTypes
    cok = QgsWkbTypes.isMultiType(katman.wkbType())
    for g, nitelik in satirlar:
        f = QgsFeature(katman.fields())
        if g is not None and cok:
            g.convertToMultiType()
        if g is not None:
            f.setGeometry(g)
        f.setAttributes(list(nitelik))
        nesneler.append(f)
    katman.dataProvider().addFeatures(nesneler)
    katman.updateExtents()


def _kategorili(katman, alan: str, siniflar: list, tur: str, kalinlik: float = 0.3, a: int = 200) -> None:
    """``siniflar``: [(değer, renk, etiket)] ya da (değer, renk, etiket, kalınlık)."""
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory
    kategoriler = []
    for s in siniflar:
        deger, renk, etiket = s[:3]
        kategoriler.append(QgsRendererCategory(deger, _sembol(tur, renk, s[3] if len(s) > 3 else kalinlik, a=a),
                                               etiket))
    katman.setRenderer(QgsCategorizedSymbolRenderer(alan, kategoriler))


def _aralikli(katman, alan: str, araliklar: list, tur: str, kalinlik: float = 0.3, a: int = 200) -> None:
    """``araliklar``: [(alt, üst, renk, etiket)] (ya da kalınlık eklenmiş 5'li)."""
    from qgis.core import QgsGraduatedSymbolRenderer, QgsRendererRange
    aralik = []
    for s in araliklar:
        alt, ust, renk, etiket = s[:4]
        aralik.append(QgsRendererRange(alt, ust, _sembol(tur, renk, s[4] if len(s) > 4 else kalinlik, a=a), etiket))
    katman.setRenderer(QgsGraduatedSymbolRenderer(alan, aralik))


_SAPMA_RENKLERI = ("#B42318", "#E8743B", "#F6D365", "#BFD9E6", "#4C8CC9", "#1F4E9C")
_SIRALI_RENKLER = ("#2B83BA", "#ABDDA4", "#FFFFBF", "#FDAE61", "#D7191C")


def _renk_rampasi(renkler: tuple, t: float) -> str:
    t = min(1.0, max(0.0, t)) * (len(renkler) - 1)
    i = min(int(t), len(renkler) - 2)
    f = t - i
    a, b = renkler[i], renkler[i + 1]
    kanal = [round(int(a[j:j + 2], 16) * (1 - f) + int(b[j:j + 2], 16) * f) for j in (1, 3, 5)]
    return "#{:02X}{:02X}{:02X}".format(*kanal)


def _nicel_araliklar(degerler: list, n: int = 5, renkler: tuple = _SIRALI_RENKLER, ondalik: int = 2,
                     birim: str = "", kalin: tuple | None = None) -> list:
    """Verinin kantillerinden ``n`` aralık: [(alt, üst, renk, etiket[, kalınlık])]."""
    v = sorted(x for x in degerler if x is not None and math.isfinite(x))
    if not v:
        return []
    lo, hi = v[0], v[-1]
    if lo == hi:
        kenar = [lo, hi]
    else:
        kes = sorted({v[min(len(v) - 1, int(len(v) * i / n))] for i in range(1, n)})
        kenar = [lo] + [k for k in kes if lo < k < hi] + [hi]
    out = []
    m = len(kenar) - 1
    for i in range(m):
        t = i / max(1, m - 1)
        etiket = f"{_s(kenar[i], ondalik)} - {_s(kenar[i + 1], ondalik)}{(' ' + birim) if birim else ''}"
        satir = (kenar[i], kenar[i + 1], _renk_rampasi(renkler, t), etiket)
        if kalin:
            satir += (kalin[0] + (kalin[1] - kalin[0]) * t,)
        out.append(satir)
    return out


def _etiketle(katman, ifade: str, boyut: float = 8.0) -> None:
    from qgis.core import QgsPalLayerSettings, QgsTextBufferSettings, QgsTextFormat, QgsVectorLayerSimpleLabeling
    ayar = QgsPalLayerSettings()
    ayar.fieldName = ifade
    ayar.isExpression = True
    bicim = QgsTextFormat()
    bicim.setSize(boyut)
    tampon = QgsTextBufferSettings()
    tampon.setEnabled(True)
    tampon.setSize(0.8)
    bicim.setBuffer(tampon)
    ayar.setFormat(bicim)
    katman.setLabeling(QgsVectorLayerSimpleLabeling(ayar))
    katman.setLabelsEnabled(True)


def _stiller(katman, stiller: list) -> None:
    """Birden çok adlı stil (QgsMapLayerStyleManager): ``stiller`` = [(ad, uygula(katman))]; ilki varsayılan."""
    yonetici = katman.styleManager()
    ilk_ad, ilk = stiller[0]
    ilk(katman)
    yonetici.renameStyle(yonetici.currentStyle(), ilk_ad)
    for ad, uygula in stiller[1:]:
        uygula(katman)
        yonetici.addStyleFromLayer(ad)
    ilk(katman)


def _gizle(katman) -> None:
    katman.setCustomProperty(GIZLI_OZELLIK, True)


def _geo(g):
    from qgis.core import QgsGeometry
    return QgsGeometry(g)


def _sapmali_araliklar() -> list:
    """Erişilebilirlik (1 = standart) için ıraksak aralıklar."""
    kenarlar = ((-1.0, 1e-9, "Erişim yok"), (1e-9, 0.5, "0 - 0,5: çok yetersiz"), (0.5, 0.9, "0,5 - 0,9: yetersiz"),
                (0.9, 1.1, "0,9 - 1,1: standartta"), (1.1, 2.0, "1,1 - 2: yeterli"), (2.0, 1e9, "2 üstü: bol"))
    return [(a, b, r, e) for (a, b, e), r in zip(kenarlar, _SAPMA_RENKLERI)]


def _yuk_araliklari() -> list:
    kenarlar = ((-1.0, 0.5, "0,5 altı: boş kapasite", "#4C8CC9"), (0.5, 0.9, "0,5 - 0,9", "#BFD9E6"),
                (0.9, 1.1, "0,9 - 1,1: standartta", "#F6D365"), (1.1, 1.5, "1,1 - 1,5: yüklü", "#E8743B"),
                (1.5, 1e9, "1,5 üstü: aşırı yüklü", "#B42318"))
    return [(a, b, r, e) for a, b, e, r in kenarlar]


def _bitir(sonuc: IrdelemeSonucu) -> IrdelemeSonucu:
    for k in sonuc.katmanlar:
        k.setCustomProperty(OZELLIK, sonuc.kod)
    sonuc.uyarilar = list(dict.fromkeys(sonuc.uyarilar))
    return sonuc


def _kisa_ad(ad: str, n: int = 31) -> str:
    for c in "[]:*?/\\":
        ad = ad.replace(c, " ")
    return ad.strip()[:n]


# ---------------------------------------------------------------------------
# Hazır mı
# ---------------------------------------------------------------------------
def plan_hazir_mi(project=None) -> tuple:
    """(hazır, neden): birleşik ya da resmî ada katmanları ve Yolorta (en az bir aks) var mı."""
    from qgis.core import QgsFeatureRequest, QgsProject

    from . import plan_araclari as pa
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    project = project or QgsProject.instance()
    try:
        katmanlar = pa.ada_katmanlari(project)
    except Exception:  # noqa: BLE001 - eksik ya da bozuk proje: hazır değil; iz günlüğe
        from .gunluk import hata_kaydet
        hata_kaydet("İrdeleme: plan katmanları okunamadı")
        katmanlar = []
    if not katmanlar:
        return False, "Plan veritabanı açık değil: birleşik ya da resmî NİP veritabanını yükleyin."
    yollar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik or yollar.get("Yolorta") is None:
        return False, "Projede Yolorta katmanı yok: yol ağı olmadan irdeleme yapılamaz."
    istek = QgsFeatureRequest().setLimit(1).setNoAttributes()
    if next(iter(yollar["Yolorta"].getFeatures(istek)), None) is None:
        return False, "Yolorta katmanında yol aksı yok: önce yol akslarını çizin."
    return True, ""


# ---------------------------------------------------------------------------
# ulasim
# ---------------------------------------------------------------------------
_YOL_STILI = {"ErismeKontrolluKarayoluOtoyol": ("#7B1E1E", 1.5), "1DereceYol": ("#D97706", 0.9),
              "2DereceYol": ("#6B7280", 0.45)}


def _ulasim(c: _Baglam) -> IrdelemeSonucu:
    import numpy as np
    from qgis.core import QgsGeometry, QgsPoint, QgsPointXY

    from .mpyy_road import YOL_TIPLERI, _alt
    from .plan_bilancosu import _olcer, _onama_siniri
    from .planx_engine import baglanti, graphs, syntax
    from .planx_engine.planx_base import progress_callback

    sonuc = IrdelemeSonucu("ulasim", _BASLIK["ulasim"])
    c.hazirla()
    olcek = c.olcek
    akslar = c.aks_listesi()
    if not akslar:
        raise IrdelemeHatasi("Yolorta'da yol aksı yok: önce yol akslarını çizin.")
    tip_adi = dict(YOL_TIPLERI)
    tip_adi[""] = "Yol tipi boş"
    polylines, tipler = [], []
    for tip, g in akslar:
        nokta = g.asPolyline()
        if len(nokta) >= 2:
            polylines.append(np.asarray([(p.x(), p.y()) for p in nokta], dtype=np.float64))
            tipler.append(tip)
    tol = 0.01 * olcek
    parcalar, sahip, _bolunen = baglanti.node_crossings(polylines, tol)
    sakla = [i for i, p in enumerate(parcalar) if len(p) >= 2 and graphs.polyline_length(p) > 1e-9]
    parcalar = [parcalar[i] for i in sakla]
    parca_tipi = [tipler[int(sahip[i])] for i in sakla]
    c.ilerle(0.1)
    graf = graphs.build_node_graph(parcalar, tolerance=tol)
    uzunluk = graf.edge_len / olcek
    derece = graf.degrees()
    etiket, bilesen_sayisi = graphs.weak_components(graf)
    kenar_bilesen = etiket[graf.edge_from]
    bilesen_uzunluk = np.bincount(kenar_bilesen, weights=uzunluk, minlength=bilesen_sayisi)
    sira = np.argsort(-bilesen_uzunluk, kind="stable")
    bilesen_no = np.empty(bilesen_sayisi, dtype=np.int32)
    bilesen_no[sira] = np.arange(1, bilesen_sayisi + 1)
    kenar_no = bilesen_no[kenar_bilesen]

    # Plan onama sınırı: sınırdaki uçlar çıkmaz sayılmaz; kavşak yoğunluğu sınır alanına göre
    sinir = _onama_siniri(c.project, c.krs)
    olcer = _olcer(_alt(c.yolorta), c.project)
    if sinir is not None and not sinir.isEmpty():
        dis = QgsGeometry.createGeometryEngine(sinir.constGet())
        dis.prepareGeometry()
        ic_g = sinir.buffer(-15.0 * olcek, 8)
        ic_g = ic_g if ic_g is not None and not ic_g.isEmpty() else sinir
        ic = QgsGeometry.createGeometryEngine(ic_g.constGet())
        ic.prepareGeometry()
        alan_km2 = olcer.measureArea(sinir) / 1e6
        sinir_var = True
    else:
        sinir_var = False
        kutu = QgsGeometry.unaryUnion([g for _t, g in akslar]).convexHull()
        alan_km2 = olcer.measureArea(kutu) / 1e6
        sonuc.uyarilar.append("Plan onama sınırı (PlanSiniri) yok: kavşak yoğunluğu yol akslarının dış bükey "
                              "zarfının alanına göre, uçların hepsi çıkmaz sayıldı.")
    xy = graf.node_xy
    nokta_ic = np.ones(len(xy), dtype=bool)
    nokta_cekirdek = np.ones(len(xy), dtype=bool)
    if sinir_var:
        for n in range(len(xy)):
            p = QgsPoint(float(xy[n, 0]), float(xy[n, 1]))
            nokta_ic[n] = dis.intersects(p)
            nokta_cekirdek[n] = ic.intersects(p)
    kavsak = [n for n in range(len(xy)) if derece[n] >= 3 and nokta_ic[n]]
    cikmaz = [n for n in range(len(xy)) if derece[n] == 1 and nokta_cekirdek[n]]
    sinir_ucu = [n for n in range(len(xy)) if derece[n] == 1 and not nokta_cekirdek[n]]
    c.ilerle(0.25)

    # Kavşaklar arası aks: derece 2 düğümlerinden geçen kenarlar tek zincir
    ebeveyn = list(range(graf.num_edges))

    def kok(x):
        while ebeveyn[x] != x:
            ebeveyn[x] = ebeveyn[ebeveyn[x]]
            x = ebeveyn[x]
        return x
    for n in range(len(xy)):
        if derece[n] == 2:
            e = graf.adj_edge[graf.indptr[n]:graf.indptr[n + 1]]
            if e[0] != e[1]:
                ebeveyn[kok(int(e[0]))] = kok(int(e[1]))
    zincir = {}
    for e in range(graf.num_edges):
        z = zincir.setdefault(kok(e), [0.0, set()])
        z[0] += float(uzunluk[e])
        for n in (int(graf.edge_from[e]), int(graf.edge_to[e])):
            if derece[n] != 2:
                z[1].add(n)
    kavsak_arasi = [u for u, uclar in zincir.values()
                    if uclar and all(derece[n] >= 3 and nokta_ic[n] for n in uclar) and len(uclar) <= 2]
    ort_kenar = sum(kavsak_arasi) / len(kavsak_arasi) if kavsak_arasi else None

    # NAIN ve NACH: taşıt ağı (otoyol dahil) üzerinde açısal segment analizi
    sg = graphs.build_segment_graph(parcalar, tolerance=tol)
    yaricaplar = [None, float(c.ayarlar.get("ag_yaricap_m") or 800.0)]
    if sg.n > 8000:
        yaricaplar[0] = 3000.0
        sonuc.uyarilar.append(f"{sg.n} segmentte global (n) yarıçap çok uzun sürer: n yerine 3000 m kullanıldı.")
    sonuclar_ag = []
    for ri, r in enumerate(yaricaplar):
        c.kontrol()
        res = syntax.segment_angular_analysis(
            sg, radius=None if r is None else r * olcek, cancel=(c.gb.isCanceled if c.gb is not None else None),
            progress=progress_callback(c.gb, c.aralik[0] + (c.aralik[1] - c.aralik[0]) * (0.3 + 0.35 * ri),
                                       (c.aralik[1] - c.aralik[0]) * 0.35))
        if res.get("cancelled"):
            raise IrdelemeIptal("İrdeleme iptal edildi.")
        sonuclar_ag.append((syntax.radius_label(r), res))
    c.ilerle(0.7)

    # Katmanlar
    def cizgi(i):
        return QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in parcalar[i]])
    ag_katmani = _bellek_katmani("LineString", "Yol ağı (yol tipi)", c.krs,
                                 [("yol_tipi", "s"), ("yol_tipi_adi", "s"), ("uzunluk_m", "d"), ("bilesen", "i"),
                                  ("baglanti", "i")])
    _doldur(ag_katmani, [(cizgi(i), [parca_tipi[i], tip_adi.get(parca_tipi[i], parca_tipi[i]),
                                    round(float(uzunluk[i]), 2), int(kenar_no[i]), int(sg.connectivity[i])])
                         for i in range(len(parcalar))])
    siniflar = [(t, *_YOL_STILI.get(t, ("#9CA3AF", 0.3)), tip_adi.get(t, t)) for t in dict.fromkeys(parca_tipi)]
    _kategorili(ag_katmani, "yol_tipi", [(t, r, e, k) for t, r, k, e in siniflar], "line")
    sutunlar = [("yol_tipi", "s"), ("uzunluk_m", "d"), ("baglanti", "i")]
    for lab, _res in sonuclar_ag:
        sutunlar += [(f"NAIN_{lab}", "d"), (f"NACH_{lab}", "d")]
    nach_katmani = _bellek_katmani("LineString", "NACH ve NAIN (açısal segment)", c.krs, sutunlar)
    satirlar = []
    for i in range(len(parcalar)):
        nitelik = [parca_tipi[i], round(float(uzunluk[i]), 2), int(sg.connectivity[i])]
        for _lab, res in sonuclar_ag:
            nitelik += [round(float(res["nain"][i]), 4), round(float(res["nach"][i]), 4)]
        satirlar.append((cizgi(i), nitelik))
    _doldur(nach_katmani, satirlar)
    stil_listesi = []
    for lab, res in sonuclar_ag:
        for ad, anahtar in (("NACH", "nach"), ("NAIN", "nain")):
            ad_tam = f"{ad} ({'n' if lab == 'n' else lab + ' m'})"
            alan = f"{ad}_{lab}"
            araliklar = _nicel_araliklar([float(x) for x in res[anahtar]], 5, _SIRALI_RENKLER, 2, "",
                                         kalin=(0.4, 1.8))
            stil_listesi.append((ad_tam, lambda k, alan=alan, ar=araliklar: _aralikli(k, alan, ar, "line")))
    _stiller(nach_katmani, stil_listesi)
    _gizle(nach_katmani)

    nokta_katmani = _bellek_katmani("Point", "Kavşak ve çıkmaz uçları", c.krs,
                                    [("tur", "s"), ("derece", "i")])
    nokta_satirlari = []
    for ad, liste in (("Kavşak", kavsak), ("Çıkmaz ucu", cikmaz), ("Plan sınırı ucu", sinir_ucu)):
        for n in liste:
            nokta_satirlari.append((QgsGeometry.fromPointXY(QgsPointXY(float(xy[n, 0]), float(xy[n, 1]))),
                                    [ad, int(derece[n])]))
    _doldur(nokta_katmani, nokta_satirlari)
    _kategorili(nokta_katmani, "tur", [("Kavşak", "#1F4E9C", "Kavşak (derece ≥ 3)"),
                                       ("Çıkmaz ucu", "#B42318", "Çıkmaz ucu"),
                                       ("Plan sınırı ucu", "#9CA3AF", "Plan sınırı ucu (çıkmaz sayılmadı)")],
                "marker")
    katmanlar = [nokta_katmani, nach_katmani, ag_katmani]
    ana = int(sira[0]) if bilesen_sayisi else 0
    if bilesen_sayisi > 1:
        kopuk = _bellek_katmani("LineString", "Kopuk ağ parçaları", c.krs,
                                [("bilesen", "i"), ("uzunluk_m", "d")])
        _doldur(kopuk, [(cizgi(i), [int(kenar_no[i]), round(float(uzunluk[i]), 2)])
                        for i in range(len(parcalar)) if int(kenar_bilesen[i]) != ana])
        _kategorili(kopuk, "bilesen", [(int(n), "#B42318", f"Kopuk parça {n}") for n in
                                       sorted({int(kenar_no[i]) for i in range(len(parcalar))
                                               if int(kenar_bilesen[i]) != ana})], "line", 1.6)
        katmanlar.insert(1, kopuk)
        sonuc.uyarilar.append(
            f"Yol ağı {bilesen_sayisi} ayrı parçadan oluşuyor (en büyük parça ağ uzunluğunun "
            f"{_yuzde(float(bilesen_uzunluk[ana]) / max(1e-9, float(bilesen_uzunluk.sum())))}): "
            "kopuk parçalar birbirine yol bağlantısı olmadan kalmış, bitişik akslar kesişmiyor ya da kavşak "
            "düğümlenmemiş olabilir.")
    sonuc.katmanlar = katmanlar

    toplam_km = float(uzunluk.sum()) / 1000.0
    sonuc.ozet.append(("Toplam aks uzunluğu", f"{_s(toplam_km, 1)} km"))
    tablo = []
    tablo_nach = dict(sonuclar_ag).get("n")
    for tip in dict.fromkeys(parca_tipi):
        ix = [i for i, t in enumerate(parca_tipi) if t == tip]
        km = float(uzunluk[ix].sum()) / 1000.0
        sonuc.ozet.append((f"  {tip_adi.get(tip, tip)}", f"{_s(km, 1)} km"))
        w = uzunluk[ix]
        ort_nach = float(np.average(np.asarray(tablo_nach["nach"])[ix], weights=w)) if w.sum() > 0 else 0.0
        ort_nain = float(np.average(np.asarray(tablo_nach["nain"])[ix], weights=w)) if w.sum() > 0 else 0.0
        tablo.append([tip_adi.get(tip, tip), len(ix), round(km, 3), round(100.0 * km / toplam_km, 1) if toplam_km else 0.0,
                      round(ort_nach, 3), round(ort_nain, 3)])
    sonuc.tablo_basliklari = ["Yol tipi", "Parça sayısı", "Uzunluk (km)", "Pay (%)", "Ortalama NACH (n)",
                              "Ortalama NAIN (n)"]
    sonuc.tablo = tablo
    sonuc.ozet += [
        ("Kavşak sayısı (derece ≥ 3)", _s(len(kavsak))),
        ("Kavşak yoğunluğu", f"{_s(len(kavsak) / alan_km2 if alan_km2 > 0 else 0)} /km²"),
        ("Ortalama ada kenarı (kavşaklar arası aks)", f"{_s(ort_kenar)} m" if ort_kenar else "-"),
        ("Çıkmaz uç sayısı", _s(len(cikmaz))),
        ("Plan sınırındaki uçlar", _s(len(sinir_ucu))),
        ("Ağ bileşeni sayısı", _s(int(bilesen_sayisi))),
        ("Aks yoğunluğu", f"{_s(toplam_km / alan_km2 if alan_km2 > 0 else 0, 1)} km/km²"),
        ("Plan alanı (kavşak yoğunluğu paydası)", f"{_s(alan_km2 * 100, 1)} ha"),
    ]
    if tablo_nach is not None:
        w = uzunluk
        sonuc.ozet.append(("Ortalama NAIN (n, uzunluk ağırlıklı)",
                           _s(float(np.average(np.asarray(tablo_nach["nain"]), weights=w)) if w.sum() > 0 else 0, 2)))
        sonuc.ozet.append(("Ortalama NACH (n, uzunluk ağırlıklı)",
                           _s(float(np.average(np.asarray(tablo_nach["nach"]), weights=w)) if w.sum() > 0 else 0, 2)))
    if cikmaz and len(cikmaz) > 0.5 * max(1, len(kavsak)):
        sonuc.uyarilar.append(f"{len(cikmaz)} çıkmaz uç, {len(kavsak)} kavşağa göre çok: aks uçları yola "
                              "bağlanmamış (düğümlenmemiş) olabilir.")
    return sonuc


# ---------------------------------------------------------------------------
# yeşil alan erişimi
# ---------------------------------------------------------------------------
_ERISIR_STILI = (("Erişir", "#3E9B4F", "Yeşil alana erişir"), ("Erişemez", "#B42318", "Yeşil alana erişemez"))


def _yesil(c: _Baglam) -> IrdelemeSonucu:
    sonuc = IrdelemeSonucu("yesil", _BASLIK["yesil"])
    konutlar = c.konutlar
    yesiller = [t for t in c.tesisler if t.kat == "acik_yesil"]
    sonuc.uyarilar += list(c.bilanco.uyarilar) + c.bagli_olmayan_uyarisi()
    if not konutlar:
        raise IrdelemeHatasi("Planda nüfus taşıyan konut adası yok.")
    if not yesiller:
        sonuc.uyarilar.append("Planda yerel yeşil alan (park, çocuk bahçesi, semt spor) adası yok.")
    sinirlar = [c.esik(t.mesafe_anahtari) for t in yesiller]
    hizmet = c.hizmet(yesiller, sinirlar) if yesiller else []
    en_yakin = {}
    for d in hizmet:
        for i, m in d.items():
            if m < en_yakin.get(i, math.inf):
                en_yakin[i] = m
    esik = sinirlar[0] if sinirlar else c.esik("acik_yesil")
    hs = _hizmet_katmanlari(
        c, "", "acik_yesil", yesiller, lambda t: [c.esik(t.mesafe_anahtari) * f for f in BANT_ESIKLERI],
        lambda t: [c.esik(t.mesafe_anahtari)], lambda j: round(sum(konutlar[i].nufus for i in hizmet[j]), 1))
    for k_ in hs.katmanlar:
        k_.setName(k_.name().replace("Açık-yeşil alan", "Yeşil alan"))
    ada_k = _bellek_katmani("MultiPolygon", "Konut adaları yeşil erişimi", c.krs,
                            [("ada_no", "s"), ("fonksiyon", "s"), ("nufus", "d"), ("erisim", "s"),
                             ("yesil_mesafe_m", "d")])
    tablo, erisen, toplam, yok = [], 0.0, 0.0, 0
    for i, k in enumerate(konutlar):
        erisir = i in en_yakin
        toplam += k.nufus
        if erisir:
            erisen += k.nufus
        else:
            yok += 1
        m = en_yakin.get(i)
        tablo.append([k.ada_no or "", k.fonksiyon, round(k.nufus), "Erişir" if erisir else "Erişemez",
                      None if m is None else round(m)])
    _doldur(ada_k, [(_geo(k.geom), [k.ada_no, k.fonksiyon, round(k.nufus, 1), t[3], t[4]])
                    for k, t in zip(konutlar, tablo)])
    _kategorili(ada_k, "erisim", list(_ERISIR_STILI), "fill", 0.2, 190)
    sonuc.katmanlar = [ada_k] + hs.katmanlar
    sonuc.tablo_basliklari = ["Ada no", "Fonksiyon", "Nüfus", "Yeşil alana erişim", "En yakın yeşil alan (m)"]
    sonuc.tablo = sorted(tablo, key=lambda r: (r[3] == "Erişir", -r[2]))
    sonuc.ozet = [
        ("Yeşil alan adası", _s(len(yesiller))),
        ("Yeşil alan toplamı", f"{_s(sum(t.alan_m2 for t in yesiller) / 1e4, 2)} ha"),
        ("Yürüme eşiği (MPYY md. 12)", f"{_s(esik)} m"),
        ("Erişen nüfus payı", _yuzde(erisen / toplam if toplam > 0 else 0.0)),
        ("Erişemeyen nüfus", _s(toplam - erisen)),
        ("Erişemeyen konut adası", f"{_s(yok)} / {_s(len(konutlar))}"),
    ]
    if hs.pedshed:
        pv = [p_[2] for p_ in hs.pedshed.values()]
        sonuc.ozet.append(("Pedshed oranı (ağ alanı / MPYY dairesi; donatı ort. / en düşük)",
                           f"{_s(sum(pv) / len(pv), 2)} / {_s(min(pv), 2)}"))
        sonuc.uyarilar.append("Hizmet alanı katmanları: birleşik (halkalı bantlar, açık), donatı başına ve MPYY etki "
                              "çapı (gizli). Konut erişimi ağ mesafesine göre, alan poligonundan bağımsızdır.")
    return sonuc


# ---------------------------------------------------------------------------
# sosyal donatı erişimi (erisim.py)
# ---------------------------------------------------------------------------
def _sosyal(c: _Baglam) -> IrdelemeSonucu:
    from . import erisim as er
    sonuc = IrdelemeSonucu("sosyal", _BASLIK["sosyal"])
    c.hazirla()
    mesafeler = c.esikler()
    c.ilerle(0.1)
    yontem, tampon = c.hizmet_ayari()
    try:
        e = er.erisim_hesapla(c.project, mesafeler, c.ayarlar.get("nufus", "ust"), bilanco=c.bilanco,
                              eslesmeler=c.ayarlar.get("eslesmeler"), grup_nufusu=c.ayarlar.get("grup_nufusu"),
                              hizmet_yontemi=yontem, tampon_m=tampon, yoldan_tasma_m=c.yoldan_tasma(),
                              cephe_giris_adimi_m=c.giris_adimi())
    except ErisimHatasi as hata:
        raise IrdelemeHatasi(str(hata)) from hata
    c.ilerle(0.8)
    e.kategoriler = [k for k in e.kategoriler if k.anahtar != "acik_yesil"]
    eksik_k = er.eksik_adalar_katmani(e, c.krs)
    eksik_k.setName(ONEK + "Sosyal donatıya erişemeyen konut adaları")
    _ = c.ag
    katmanlar = [eksik_k]
    for k in e.kategoriler:
        tesisler = [t for t in c.tesisler if t.kat == k.anahtar]
        if not tesisler:
            continue
        hs = _hizmet_katmanlari(
            c, "Sosyal · ", k.anahtar, tesisler, lambda t: [c.esik(t.mesafe_anahtari) * f for f in BANT_ESIKLERI],
            lambda t: [c.esik(t.mesafe_anahtari)])
        katmanlar += hs.katmanlar
        if hs.pedshed:
            pv = [p_[2] for p_ in hs.pedshed.values()]
            sonuc.ozet.append((f"{k.ad}: pedshed (donatı ort. / en düşük)", f"{_s(sum(pv) / len(pv), 2)} / {_s(min(pv), 2)}"))
    sonuc.katmanlar = katmanlar
    sonuc.tablo_basliklari = list(er.RAPOR_BASLIKLARI)
    sonuc.tablo = [list(r) for r in er.rapor_satirlari(e)]
    for k in e.kategoriler:
        sonuc.ozet.append((f"{k.ad}: erişen nüfus", _yuzde(k.nufus_payi)))
        sonuc.ozet.append((f"{k.ad}: sunum endeksi (ort.)", _s(k.endeks_ortalama, 2)))
        if er.varsayim_mi(k.anahtar):
            sonuc.ozet.append((f"{k.ad}: erişim mesafesi", f"{_s(k.mesafe_m)} m ({er.VARSAYIM_NOTU})"))
    sonuc.ozet.append(("Ek-2 nüfus grubu", f"{e.grup_etiketi} ({_s(e.grup_nufusu)} kişi)"))
    sonuc.uyarilar = list(e.uyarilar)
    return sonuc


# ---------------------------------------------------------------------------
# E2SFCA
# ---------------------------------------------------------------------------
def _e2sfca(c: _Baglam) -> IrdelemeSonucu:
    from .erisim import KATEGORILER, VARSAYIM_NOTU, mesafe_dayanagi, varsayim_mi, varsayim_uyarisi
    from .tire_constants import ek2_standart

    sonuc = IrdelemeSonucu("e2sfca", _BASLIK["e2sfca"])
    yontem = c.ayarlar.get("azalma", "bant")
    if yontem not in AZALMA_YONTEMLERI:
        raise IrdelemeHatasi(f"Azalma yöntemi {AZALMA_YONTEMLERI} içinden olmalı: {yontem!r}")
    konutlar = c.konutlar
    if not konutlar:
        raise IrdelemeHatasi("Planda nüfus taşıyan konut adası yok.")
    sonuc.uyarilar += list(c.bilanco.uyarilar) + c.bagli_olmayan_uyarisi()
    grup_nufusu, uyari = c.grup()
    if uyari:
        sonuc.uyarilar.append(uyari)
    talep = [k.nufus for k in konutlar]
    sonuc.uyarilar += ["Konut adalarının nüfusu 0: erişilebilirlik hesaplanamadı"] if sum(talep) <= 0 else []
    A = {}                # kategori anahtarı -> [A_i]
    donatilar = []        # (kategori, tesis, S_j, d0, hizmet, yuk)
    ozetler = []
    kategoriler = []
    for n, (ek2, anahtar, ad) in enumerate(KATEGORILER):
        tesisler = [t for t in c.tesisler if t.kat == anahtar]
        if not tesisler:
            sonuc.uyarilar.append(f"{ad}: planda bu kategoride yerel donatı adası yok")
            A[anahtar] = [0.0] * len(konutlar)
            continue
        std = ek2_standart(ek2, grup_nufusu)
        arz = [t.alan_m2 / std for t in tesisler]
        d0 = [c.esik(t.mesafe_anahtari) for t in tesisler]
        hz = c.hizmet(tesisler, d0)
        mesafe = [[math.inf] * len(tesisler) for _ in konutlar]
        for j, d in enumerate(hz):
            for i, m in d.items():
                mesafe[i][j] = m
        r = e2sfca(arz, talep, mesafe, d0, yontem)
        A[anahtar] = r.A
        kategoriler.append((ek2, anahtar, ad, std))
        for j, t in enumerate(tesisler):
            donatilar.append((anahtar, ad, t, arz[j], d0[j], r.hizmet[j], r.yuk[j], std))
        toplam = sum(talep)
        ort = sum(a * p for a, p in zip(r.A, talep)) / toplam if toplam > 0 else 0.0
        yetersiz = sum(p for a, p in zip(r.A, talep) if a < 1.0 - 1e-9)
        yuklu = sum(1 for y in r.yuk if y is not None and y > 1.0 + 1e-9)
        if varsayim_mi(anahtar):
            ozetler.append((f"{ad}: eşik (d0)", f"{_s(c.esik(anahtar))} m ({VARSAYIM_NOTU})"))
            sonuc.uyarilar.append(varsayim_uyarisi(ad, c.esik(anahtar)))
        ozetler += [(f"{ad}: erişilebilirlik A (nüfus ağırlıklı)", _s(ort, 2)),
                    (f"{ad}: A < 1 olan nüfus", _yuzde(yetersiz / toplam if toplam > 0 else 0.0)),
                    (f"{ad}: aşırı yüklü donatı (L > 1)", f"{_s(yuklu)} / {_s(len(tesisler))}")]
        c.ilerle(0.2 + 0.7 * (n + 1) / len(KATEGORILER))
    sonuc.ozet = [("Azalma yöntemi", _AZALMA_ADLARI[yontem]), ("Ek-2 nüfus grubu", f"{_s(grup_nufusu)} kişi")] + ozetler

    kolonlar = [("ada_no", "s"), ("fonksiyon", "s"), ("nufus", "d")]
    for _ek2, anahtar, _ad in KATEGORILER:
        kolonlar.append((f"A_{anahtar}", "d"))
    kolonlar.append(("A_en_dusuk", "d"))
    ada_k = _bellek_katmani("MultiPolygon", "E2SFCA erişilebilirlik (konut adaları)", c.krs, kolonlar)
    satirlar, tablo = [], []
    for i, k in enumerate(konutlar):
        degerler = [round(A[a][i], 3) for _e, a, _n in KATEGORILER]
        mevcut = [A[a][i] for _e, a, _ad in KATEGORILER if any(x[1] == a for x in kategoriler)]
        en_dusuk = round(min(mevcut), 3) if mevcut else None
        satirlar.append((_geo(k.geom), [k.ada_no, k.fonksiyon, round(k.nufus, 1)] + degerler + [en_dusuk]))
        for ek2, a, ad, _std in kategoriler:
            tablo.append(["Konut adası", k.ada_no or "", k.fonksiyon, ad, round(k.nufus), round(A[a][i], 3), None,
                          None])
    _doldur(ada_k, satirlar)
    stil = [("En düşük kategori", lambda katman: _aralikli(katman, "A_en_dusuk", _sapmali_araliklar(), "fill", 0.2, 200))]
    for _e, a, ad in KATEGORILER:
        if any(x[1] == a for x in kategoriler):
            stil.append((_kisa_ad(ad.split(" (")[0], 40),
                         lambda katman, a=a: _aralikli(katman, f"A_{a}", _sapmali_araliklar(), "fill", 0.2, 200)))
    _stiller(ada_k, stil)
    _etiketle(ada_k, "coalesce(\"ada_no\", '')")

    don_k = _bellek_katmani("MultiPolygon", "E2SFCA donatı yükü (donatı adaları)", c.krs,
                            [("ada_no", "s"), ("fonksiyon", "s"), ("kategori", "s"), ("alan_m2", "d"),
                             ("kapasite_kisi", "d"), ("esik_m", "d"), ("hizmet_nufusu", "d"), ("yuk_orani", "d"),
                             ("esik_dayanagi", "s")])
    satirlar = []
    for anahtar, ad, t, arz, d0, hizmet, yuk, _std in donatilar:
        dayanak = mesafe_dayanagi(t.mesafe_anahtari)
        satirlar.append((_geo(t.geom), [t.ada_no, t.fonksiyon, ad, round(t.alan_m2, 1), round(arz, 1), d0,
                                        round(hizmet, 1), None if yuk is None else round(yuk, 3), dayanak]))
        tablo.append(["Donatı adası", t.ada_no or "", t.fonksiyon, ad, round(arz), None if yuk is None else round(yuk, 3),
                      round(hizmet), f"{_s(d0)} m · {dayanak}"])
    _doldur(don_k, satirlar)
    _aralikli(don_k, "yuk_orani", _yuk_araliklari(), "fill", 0.3, 210)
    _etiketle(don_k, "coalesce(\"ada_no\", '') || ' L=' || to_string(round(\"yuk_orani\", 2))")
    sonuc.katmanlar = [don_k, ada_k]
    sonuc.tablo_basliklari = ["Tür", "Ada no", "Fonksiyon", "Kategori", "Nüfus / kapasite (kişi)",
                              "Erişilebilirlik A (konut) / yük L (donatı)", "Ağırlıklı hizmet nüfusu (donatı)",
                              "Eşik ve dayanağı (donatı)"]
    sonuc.tablo = tablo
    return sonuc


# ---------------------------------------------------------------------------
# konut yoğunluğu
# ---------------------------------------------------------------------------
_KADEME_RENKLERI = (("Seyrek", "#FFF5BA"), ("Düşük", "#FFE066"), ("Orta", "#F7B733"), ("Yüksek", "#E8743B"),
                    ("Çok yüksek", "#B3361C"), ("Belirsiz", "#9CA3AF"))


def _kademe_etiketi(k) -> str:
    from .plan_bilancosu import kademe_adi, kademe_gecerli
    if kademe_gecerli(k.kod):
        return kademe_adi(k.kod)
    if k.ust <= 0:
        return "Belirsiz"
    for sinir, ad in ((50.0, "Seyrek"), (120.0, "Düşük"), (250.0, "Orta"), (400.0, "Yüksek")):
        if k.ust <= sinir:
            return ad
    return "Çok yüksek"


def _konut(c: _Baglam) -> IrdelemeSonucu:
    from .plan_bilancosu import DEGER_ALTINDA, DEGER_USTUNDE, deger_durumu, kademe_araligi, mevzuat_nufusu
    sonuc = IrdelemeSonucu("konut", _BASLIK["konut"])
    konutlar = c.konutlar
    if not konutlar:
        raise IrdelemeHatasi("Planda konut ya da karma adası yok.")
    sonuc.uyarilar += list(c.bilanco.uyarilar)
    kolon = [("ada_no", "s"), ("fonksiyon", "s"), ("tur", "s"), ("kademe", "s"), ("kademe_araligi", "s"),
             ("yogunluk_deger", "d"), ("alan_ha", "d"), ("konut_alani_ha", "d"), ("brut_alan_ha", "d"),
             ("brut_yogunluk", "d"), ("net_yogunluk", "d"), ("alt_nufus", "d"), ("ust_nufus", "d"),
             ("deger_durumu", "s"), ("mevzuat_alt_ha", "d"), ("mevzuat_ust_ha", "d"), ("mevzuat_alt_nufus", "d"),
             ("mevzuat_ust_nufus", "d")]
    katman = _bellek_katmani("MultiPolygon", "Konut yoğunluğu", c.krs, kolon)
    satirlar, tablo = [], []
    kademe_ozeti = {}
    toplam = {"alan": 0.0, "konut": 0.0, "brut": 0.0, "alt": 0.0, "ust": 0.0, "m_alt": 0.0, "m_ust": 0.0}
    m_ust_sinirsiz, disarida = [], []
    for k in konutlar:
        b = k.k
        brut_ha, konut_ha = b.brut_m2 / 1e4, b.konut_alani_m2 / 1e4
        brut_y = b.ust_nufus / brut_ha if brut_ha > 0 else 0.0
        net_y = b.ust_nufus / konut_ha if konut_ha > 0 else 0.0
        kad = _kademe_etiketi(b)
        tur = "Karma konut" if b.karma else "Konut"
        m_alt_ha, m_ust_ha, m_alt, m_ust = mevzuat_nufusu(b.kod, b.brut_m2)
        durum = deger_durumu(b.kod, b.deger)
        if durum in (DEGER_ALTINDA, DEGER_USTUNDE):
            disarida.append(k.ada_no or f"#{k.anahtar[1]}")
        satir = [k.ada_no, k.fonksiyon, tur, kad, kademe_araligi(b.kod) or None,
                 None if b.deger in (None, "") else float(b.deger), round(b.alan_m2 / 1e4, 3), round(konut_ha, 3),
                 round(brut_ha, 3), round(brut_y, 1), round(net_y, 1), round(b.alt_nufus, 1), round(b.ust_nufus, 1),
                 durum, m_alt_ha, m_ust_ha, None if m_alt is None else round(m_alt, 1),
                 None if m_ust is None else round(m_ust, 1)]
        satirlar.append((_geo(k.geom), satir))
        tablo.append([k.ada_no or "", k.fonksiyon, tur, kad, satir[4], satir[5], durum, satir[6], satir[7], satir[8],
                      satir[9], satir[10], round(b.alt_nufus), round(b.ust_nufus),
                      None if m_alt is None else round(m_alt), None if m_ust is None else round(m_ust)])
        toplam["m_alt"] += m_alt or 0.0
        if m_ust is None and m_alt is not None:
            m_ust_sinirsiz.append(k.ada_no or f"#{k.anahtar[1]}")
        else:
            toplam["m_ust"] += m_ust or 0.0
        o = kademe_ozeti.setdefault(kad, [0, 0.0, 0.0])
        o[0] += 1
        o[1] += konut_ha
        o[2] += b.ust_nufus
        toplam["alan"] += b.alan_m2 / 1e4
        toplam["konut"] += konut_ha
        toplam["brut"] += brut_ha
        toplam["alt"] += b.alt_nufus
        toplam["ust"] += b.ust_nufus
    _doldur(katman, satirlar)
    kademeler = [(ad, r, ad) for ad, r in _KADEME_RENKLERI]
    net = _nicel_araliklar([s[1][10] for s in satirlar], 5, ("#FFF5BA", "#F7B733", "#B3361C"), 0, "kişi/ha")
    brut = _nicel_araliklar([s[1][9] for s in satirlar], 5, ("#FFF5BA", "#F7B733", "#B3361C"), 0, "kişi/ha")
    nufus = _nicel_araliklar([s[1][12] for s in satirlar], 5, ("#E3EEF9", "#4C8CC9", "#1F2F6B"), 0, "kişi")
    _stiller(katman, [
        ("Kademe", lambda k: _kategorili(k, "kademe", kademeler, "fill", 0.2, 230)),
        ("Brüt yoğunluk", lambda k: _aralikli(k, "brut_yogunluk", brut, "fill", 0.2, 230)),
        ("Net yoğunluk", lambda k: _aralikli(k, "net_yogunluk", net, "fill", 0.2, 230)),
        ("Üst nüfus", lambda k: _aralikli(k, "ust_nufus", nufus, "fill", 0.2, 230)),
    ])
    _etiketle(katman, "coalesce(\"ada_no\", '') || ' / ' || to_string(round(\"ust_nufus\"))")
    sonuc.katmanlar = [katman]
    sonuc.tablo_basliklari = ["Ada no", "Fonksiyon", "Tür", "Kademe", "Kademe aralığı (MPYY Ek-1e)",
                              "YogunlukDeger (kişi/ha)", "YogunlukDeger durumu", "Ada alanı (ha)", "Konut alanı (ha)",
                              "Brüt alan (ha)", "Brüt yoğunluk (kişi/ha)", "Net yoğunluk (kişi/ha)",
                              "Alt nüfus (hesap)", "Üst nüfus (hesap)", "Mevzuat alt nüfus (kademe sınırı)",
                              "Mevzuat üst nüfus (kademe sınırı)"]
    sonuc.tablo = sorted(tablo, key=lambda r: -r[13])
    sonuc.ozet = [
        ("Konut ve karma adası", _s(len(konutlar))),
        ("Konut alanı", f"{_s(toplam['konut'], 1)} ha"),
        ("Brüt alan", f"{_s(toplam['brut'], 1)} ha"),
        ("Üst nüfus", _s(toplam["ust"])),
        ("Alt nüfus", _s(toplam["alt"])),
        ("Brüt yoğunluk (planın ortalaması)", f"{_s(toplam['ust'] / toplam['brut'] if toplam['brut'] else 0)} kişi/ha"),
        ("Net yoğunluk (planın ortalaması)", f"{_s(toplam['ust'] / toplam['konut'] if toplam['konut'] else 0)} kişi/ha"),
        ("Mevzuat aralığına göre nüfus (MPYY Ek-1e kademe sınırları)",
         f"{_s(toplam['m_alt'])} - {_s(toplam['m_ust'])}" + (" ve üstü (üst sınırı olmayan kademe)" if m_ust_sinirsiz
                                                            else "")),
        ("YogunlukDeger kademe aralığı dışında", f"{_s(len(disarida))} ada" + (f" ({', '.join(disarida[:10])})"
                                                                               if disarida else "")),
    ]
    for ad, _r in _KADEME_RENKLERI:
        if ad in kademe_ozeti:
            n, ha, nf = kademe_ozeti[ad]
            sonuc.ozet.append((f"  {ad} kademe", f"{_s(n)} ada, {_s(ha, 1)} ha, {_s(nf)} kişi"))
    return sonuc



# ---------------------------------------------------------------------------
# ada künyesi (bütün adalar: nüfus, istihdam, yolculuk, DOP, brüt yapı, kapasite artışı, ihtiyaçlar)
# ---------------------------------------------------------------------------
_BRUT_RENKLERI = (("konut", "#F2C200"), ("karma (konut payı)", "#E8743B"), ("yerel donatı payı", "#3E9B4F"),
                  ("iç yol (kavşak adası)", "#8C8C8C"), ("girmez", "#D9D9D9"))
_DOP_RENKLERI = (("kamu (kesinti)", "#4C8CC9"), ("özel (tahsis)", "#E8743B"), ("harice", "#BDBDBD"),
                 ("fonksiyonsuz", "#F2F2F2"))


def _pozitif_mi(v) -> bool:
    try:
        return v not in (None, "") and float(v) > 0
    except (TypeError, ValueError):
        return False


def _kiyas_nufuslari(c: _Baglam, kimlik: str) -> tuple:
    """Ek-2 Kıyas sekmesinin (``kimlik``: meri, fiziki) katmanından ada satırları (geometri c.krs'de, üst nüfus)
    ve bir uyarı. Katman ayarlarda yoksa ([], None)."""
    from qgis.core import QgsCoordinateTransform, QgsGeometry, QgsSpatialIndex

    from .ek2_kiyas_qgis import katman_nip_hesabi
    secim = (c.ayarlar.get("kiyas_katmanlari") or {}).get(kimlik)
    if not secim:
        return [], None
    katman_id, sutun = secim[0], secim[1]
    katman = c.project.mapLayer(katman_id) if katman_id else None
    if katman is None or not sutun:
        return [], f"{kimlik} katmanı bulunamadı (Ek-2 Kıyas sekmesi): kapasite artışı hesaplanmadı"
    items, _oz, _u = katman_nip_hesabi(katman, sutun, None, c.project)
    xf = None if katman.crs() == c.krs else QgsCoordinateTransform(katman.crs(), c.krs, c.project)
    satirlar, indeks = [], QgsSpatialIndex()
    for it in items:
        g = QgsGeometry(it["geom"])
        if xf is not None:
            g.transform(xf)
        if g.isEmpty() or g.area() <= 0:
            continue
        satirlar.append((g, float(it.get("ust_nufus") or 0.0), g.area()))
        dizine_ekle(indeks, len(satirlar) - 1, g.boundingBox())
    return (satirlar, indeks), None


def _alan_agirlikli(kiyas, g) -> float | None:
    """Kıyas katmanının ``g`` ile kesişen adalarının alan ağırlıklı üst nüfusu (kesişen alan / ada alanı)."""
    if not kiyas:
        return None
    satirlar, indeks = kiyas
    toplam = 0.0
    for j in indeks.intersects(g.boundingBox()):
        mg, nufus, alan = satirlar[j]
        if nufus <= 0:
            continue
        kesisim = g.intersection(mg)
        if kesisim is not None and not kesisim.isEmpty():
            toplam += nufus * kesisim.area() / alan
    return toplam


def _ada_kunyesi(c: _Baglam) -> IrdelemeSonucu:
    """Her ada için tek satır (bütün adalar). Nüfus plan bilançosunun brüt yapı alanı x yoğunluğudur
    (YogunlukDeger; boşsa kademe ortası, uyarıyla); istihdam, yolculuk ve DOP sınıfı NİP & DOP'un işlevleriyle
    (kurallar kutusu açıksa onun değerleri, ``nip_kurallari``); brüt yapı bileşeni plan bilançosunun
    sınıflamasıyla; kapasite artışı Ek-2 Kıyas sekmelerindeki meri plan ve fiziki mevcut durum katmanlarından alan
    ağırlıklı; okul çağı, su, atık su, katı atık, otomobil, genel otopark ve emisyon ada_kunyesi katsayılarıyla."""
    from . import ada_kunyesi as ak
    from . import plan_araclari as pa
    from .erisim import _istek
    from .mpyy_road import _alt
    from .nip_calculator import ada_dop_sinifi, ada_istihdam, ada_yolculuk
    from .nip_workspace import MPYY_TYPE_PROPERTY
    from .plan_bilancosu import (_olcer, deger_durumu, kademe_araligi, mevzuat_nufusu, otopark_ayarlari,
                                 yerel_donati_mi)
    from .tire_constants import OKUL_CAGI_PAYLARI, resolve_nip_density

    sonuc = IrdelemeSonucu("ada_kunyesi", _BASLIK["ada_kunyesi"])
    b = c.bilanco
    sonuc.uyarilar += list(b.uyarilar)
    kural = c.ayarlar.get("nip_kurallari") or {}
    dop_k, emp_k, trip_k = kural.get("dop", {}), kural.get("employment", {}), kural.get("trips", {})
    katsayi = ak.kunye_ayari(c.ayarlar.get("kunye_katsayilari"))
    paylar = dict(c.ayarlar.get("okul_cagi_paylari") or OKUL_CAGI_PAYLARI)
    otopark_ayar = otopark_ayarlari()
    konut_k = {k.anahtar: k for k in b.konut}
    konut_i = {k.anahtar: i for i, k in enumerate(c.konutlar)} if b.konut else {}

    # en yakın toplanma alanı (afet ayarlarıyla; eşiksiz ağ mesafesi)
    toplanma = {}
    if konut_i:
        esik, _m2, yesil_toplanma, _ha, _bm2, _bmes = _afet_ayarlari(c)
        _ = c.ag  # ön cephe servis noktaları (erisim) atansın
        alanlar = [t for t in c.afet if t.erisim and (t.alt == "toplanma" or (t.alt == "yesil" and yesil_toplanma))]
        if alanlar:
            import numpy as np
            hedefler = [k.erisim[0] if k.erisim else None for k in c.konutlar]
            m = np.asarray(c.ag.mesafeler([t.erisim for t in alanlar], hedefler, None), dtype=float)
            for i, k in enumerate(c.konutlar):
                d = float(m[:, i].min()) if k.erisim else math.inf
                if math.isfinite(d):
                    toplanma[k.anahtar] = d
    # kişi başı erişilebilir yeşil: "Kişi başı erişilebilir yeşil" irdelemesinin değeri (katman konut sırasıyla)
    yesil_kb = {}
    if konut_i:
        try:
            ys = _yesil_kisibasi(c)
            for k_, f_ in zip(c.konutlar, sorted(ys.katmanlar[0].getFeatures(), key=lambda f: f.id())):
                yesil_kb[k_.anahtar] = f_["kisi_basi_m2"]
        except IrdelemeHatasi as hata:
            sonuc.uyarilar.append(f"Kişi başı yeşil hesaplanamadı: {hata}")
    # ön cephe yol parçası (emisyonun yükleneceği aks): ağa bağlanan adalar
    on_cephe = {}
    with contextlib.suppress(IrdelemeHatasi, ValueError):
        _ = c.ag
        for liste in (c.konutlar, c.tesisler, c.ticaret, c.afet):
            for a_ in liste:
                if a_.on_cephe is not None:
                    on_cephe.setdefault(a_.anahtar, a_.on_cephe)
    aks_yuk = {}   # kenar -> [CO2 kg, araç yolculuğu, ada sayısı]
    meri, meri_u = _kiyas_nufuslari(c, "meri")
    fiziki, fiziki_u = _kiyas_nufuslari(c, "fiziki")
    for u in (meri_u, fiziki_u):
        if u:
            sonuc.uyarilar.append(u)

    kolon = [("ada_no", "s"), ("fonksiyon", "s"), ("mpyy_tur", "s"), ("alan_m2", "d"), ("kademe", "s"),
             ("yogunluk", "d"), ("yogunluk_kaynagi", "s"), ("nufus", "d"), ("alt_nufus", "d"), ("ust_nufus", "d"),
             ("deger_durumu", "s"), ("mevzuat_alt_nufus", "d"), ("mevzuat_ust_nufus", "d"), ("istihdam", "i"), ("arac_yolculuk", "d"), ("yaya_yolculuk", "d"), ("dop_sinifi", "s"), ("dop_girer", "s"),
             ("brut_bileseni", "s"), ("brut_m2", "d"), ("donati_payi_m2", "d"), ("yol_payi_m2", "d"),
             ("meri_nufus", "d"), ("artis_meri", "d"), ("fiziki_nufus", "d"), ("artis_fiziki", "d"),
             ("okul_cagi", "d"), ("su_m3_gun", "d"), ("atiksu_m3_gun", "d"), ("kati_atik_kg_gun", "d"),
             ("otomobil", "d"), ("genel_otopark_m2", "d"), ("tasit_km_gun", "d"), ("co2_kg_gun", "d"),
             ("nox_kg_gun", "d"), ("pm_kg_gun", "d"), ("toplanma_m", "d"), ("kisi_basi_yesil_m2", "d"),
             ("kaynak_fid", "i")]
    katman = _bellek_katmani("MultiPolygon", "Ada künyesi", c.krs, kolon)
    satirlar, tablo = [], []
    t = dict.fromkeys(("alan", "nufus", "ust", "istihdam", "arac", "yaya", "dop_m2", "meri", "fiziki", "okul",
                       "su", "atiksu", "atik", "otomobil", "otopark", "km", "co2", "nox", "pm"), 0.0)
    kademe_ortasi, taninmayan, n_ada = [], set(), 0
    meri_var, fiziki_var = bool(meri), bool(fiziki)
    for kat in c.katmanlar:
        olcer = _olcer(_alt(kat), c.project)
        alanlar_ = kat.fields()
        i_tur, i_no = alanlar_.indexOf("mpyy_tur"), alanlar_.indexOf("AdaNo")
        i_kavsak = alanlar_.indexOf(pa.KAVSAK_ALANI)
        katman_turu = kat.customProperty(MPYY_TYPE_PROPERTY)
        for f in kat.getFeatures(_istek(kat)):
            c.kontrol()
            if not f.hasGeometry() or not pa._ada_mi(kat, f):
                continue
            n_ada += 1
            anahtar = (_alt(kat).id(), f.id())
            fonksiyon = pa.ada_fonksiyonu(kat, f) or ""
            tur = f.attribute(i_tur) if i_tur >= 0 else katman_turu
            tur = None if _tr_bos(tur) else str(tur)
            no = None if i_no < 0 or _tr_bos(f.attribute(i_no)) else str(f.attribute(i_no)).strip()
            alan = olcer.measureArea(f.geometry())
            g = c.krs_ye(kat, f.geometry())
            kategori = resolve_nip_density(fonksiyon)[2] if fonksiyon else ""
            istihdam = ada_istihdam(fonksiyon, alan, kategori, emp_k) if fonksiyon else 0
            arac, yaya = ada_yolculuk(fonksiyon, alan, kategori, trip_k) if fonksiyon else (0.0, 0.0)
            dop_durumu, dop_turu, taninmadi = ada_dop_sinifi(fonksiyon, tur, dop_k)
            if taninmadi:
                taninmayan.add(fonksiyon)
            dop_girer = ak.dop_girer_mi(dop_durumu, dop_turu)
            kavsak = i_kavsak >= 0 and not _tr_bos(f.attribute(i_kavsak))
            k = konut_k.get(anahtar)
            nufus = alt_n = ust_n = brut = d_pay = y_pay = m_alt = m_ust = durum = None
            kademe = yog = kaynak = None
            if k is not None:
                gecerli = _pozitif_mi(k.deger) and abs(k.alt - k.ust) < 1e-9
                nufus, kaynak = ak.ada_nufusu(k.brut_m2, k.alt, k.ust, gecerli)
                if not gecerli:
                    kademe_ortasi.append(no or f"#{f.id()}")
                yog = float(k.ust) if gecerli else (k.alt + k.ust) / 2.0
                kademe = _kademe_etiketi(k) + (f" ({kademe_araligi(k.kod)})" if kademe_araligi(k.kod) else "")
                alt_n, ust_n, brut = k.alt_nufus, k.ust_nufus, k.brut_m2
                _a, _u, m_alt, m_ust = mevzuat_nufusu(k.kod, k.brut_m2)
                durum = deger_durumu(k.kod, k.deger)
                d_pay, y_pay = ak.kendi_paylari(k.brut_m2, k.konut_alani_m2, b.donati_m2, b.ic_yol_m2)
                bilesen = ak.BRUT_KARMA if k.karma else ak.BRUT_KONUT
            elif kavsak:
                bilesen = ak.BRUT_KAVSAK
            elif fonksiyon and yerel_donati_mi(fonksiyon, tur):
                bilesen = ak.BRUT_DONATI
            else:
                bilesen = ak.BRUT_YOK
            meri_n = _alan_agirlikli(meri, g) if meri_var else None
            fiz_n = _alan_agirlikli(fiziki, g) if fiziki_var else None
            ust0 = ust_n or 0.0
            n0 = nufus or 0.0
            okul = ak.okul_cagi(n0, paylar)["toplam"]
            su, atiksu, atik = ak.gunluk_ihtiyac(n0, katsayi)
            oto, _genel_arac, oto_m2 = ak.otopark(n0, otopark_ayar)
            km, co2, nox, pm = ak.emisyon(arac, katsayi)
            top_m = toplanma.get(anahtar)
            yesil_m = yesil_kb.get(anahtar)
            oc = on_cephe.get(anahtar)
            if oc is not None and arac > 0:
                y = aks_yuk.setdefault(int(oc.kenar), [0.0, 0.0, 0])
                y[0] += co2
                y[1] += arac
                y[2] += 1
            satir = [no, fonksiyon or "FONKSİYONU SEÇİLMEMİŞ", tur, round(alan, 1), kademe,
                     None if yog is None else round(yog, 1), kaynak,
                     None if nufus is None else round(nufus, 1), None if alt_n is None else round(alt_n, 1),
                     None if ust_n is None else round(ust_n, 1), durum,
                     None if m_alt is None else round(m_alt, 1), None if m_ust is None else round(m_ust, 1),
                     int(istihdam), round(arac, 1), round(yaya, 1),
                     ak.dop_sinifi_adi(dop_turu, taninmadi), "evet" if dop_girer else "hayır", bilesen,
                     None if brut is None else round(brut, 1), None if d_pay is None else round(d_pay, 1),
                     None if y_pay is None else round(y_pay, 1),
                     None if meri_n is None else round(meri_n, 1),
                     None if meri_n is None else round(ust0 - meri_n, 1),
                     None if fiz_n is None else round(fiz_n, 1),
                     None if fiz_n is None else round(ust0 - fiz_n, 1),
                     round(okul, 1), round(su, 2), round(atiksu, 2), round(atik, 1), round(oto, 1), round(oto_m2, 1),
                     round(km, 1), round(co2, 2), round(nox, 4), round(pm, 5),
                     None if top_m is None else round(top_m, 1), None if yesil_m is None else round(yesil_m, 2),
                     f.id()]
            satirlar.append((_geo(g), satir))
            tablo.append(satir[:2] + satir[4:-1])
            t["alan"] += alan
            t["nufus"] += n0
            t["ust"] += ust0
            t["istihdam"] += istihdam
            t["arac"] += arac
            t["yaya"] += yaya
            t["dop_m2"] += alan if dop_girer else 0.0
            t["meri"] += meri_n or 0.0
            t["fiziki"] += fiz_n or 0.0
            t["okul"] += okul
            t["su"] += su
            t["atiksu"] += atiksu
            t["atik"] += atik
            t["otomobil"] += oto
            t["otopark"] += oto_m2
            t["km"] += km
            t["co2"] += co2
            t["nox"] += nox
            t["pm"] += pm
    if not satirlar:
        raise IrdelemeHatasi("Planda ada yok.")
    _doldur(katman, satirlar)

    def nicel(alan, renkler, ondalik=0, birim=""):
        i = [a for a, _t in kolon].index(alan)
        return _nicel_araliklar([s[1][i] or 0.0 for s in satirlar], 5, renkler, ondalik, birim)

    sicak, mavi, yesil = ("#FFF5BA", "#F7B733", "#B3361C"), ("#E3EEF9", "#4C8CC9", "#1F2F6B"), \
        ("#E5F5E0", "#74C476", "#006D2C")
    stiller = [
        ("Nüfus (YogunlukDeger)", lambda k_: _aralikli(k_, "nufus", nicel("nufus", mavi, 0, "kişi"), "fill", 0.2, 220)),
        ("İstihdam", lambda k_: _aralikli(k_, "istihdam", nicel("istihdam", sicak, 0, "kişi"), "fill", 0.2, 220)),
        ("Araç yolculuğu", lambda k_: _aralikli(k_, "arac_yolculuk", nicel("arac_yolculuk", sicak, 0, "/gün"),
                                                "fill", 0.2, 220)),
        ("DOP sınıfı", lambda k_: _kategorili(k_, "dop_sinifi", [(a, r, a) for a, r in _DOP_RENKLERI], "fill", 0.2,
                                              220)),
        ("Brüt yapı bileşeni", lambda k_: _kategorili(k_, "brut_bileseni", [(a, r, a) for a, r in _BRUT_RENKLERI],
                                                      "fill", 0.2, 220)),
        ("CO2 (kg/gün)", lambda k_: _aralikli(k_, "co2_kg_gun", nicel("co2_kg_gun", sicak, 1, "kg"), "fill", 0.2, 220)),
    ]
    if meri_var:
        stiller.insert(5, ("Nüfus artışı (meri plana göre)",
                           lambda k_: _aralikli(k_, "artis_meri", nicel("artis_meri", yesil, 0, "kişi"), "fill", 0.2,
                                                220)))
    _stiller(katman, stiller)
    _etiketle(katman, "coalesce(\"ada_no\", '')", 7.0)
    sonuc.katmanlar = [katman]
    if aks_yuk:
        from qgis.core import QgsGeometry, QgsPointXY
        aks_k = _bellek_katmani("LineString", "Ada künyesi: yol parçasına yüklenen emisyon", c.krs,
                                [("kenar", "i"), ("co2_kg_gun", "d"), ("arac_yolculuk", "d"), ("ada_sayisi", "i")])
        parcalar = c.ag.parcalar
        aks_sat = [(QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y_)) for x, y_ in parcalar[e]]),
                    [e, round(v[0], 2), round(v[1], 1), v[2]]) for e, v in sorted(aks_yuk.items())]
        _doldur(aks_k, aks_sat)
        _aralikli(aks_k, "co2_kg_gun", _nicel_araliklar([v[1][1] for v in aks_sat], 5, sicak, 1, "kg"), "line", 1.2,
                  255)
        sonuc.katmanlar.append(aks_k)
        sonuc.uyarilar.append("Emisyonun yol parçasına yüklenmesi varsayımdır: her adanın araç yolculuğu ve CO2'si "
                              "ön cephesinin bağlandığı yol parçasına yazılır (yolculuğun geri kalan güzergâhı "
                              "dağıtılmaz).")
    basliklar = ["Ada no", "Fonksiyon", "Kademe", "Yoğunluk (kişi/ha)", "Yoğunluk kaynağı", "Nüfus (YogunlukDeger)",
                 "Alt nüfus", "Üst nüfus", "YogunlukDeger durumu", "Mevzuat alt nüfus (kademe sınırı)",
                 "Mevzuat üst nüfus (kademe sınırı)", "İstihdam", "Araç yolculuğu (/gün)", "Yaya yolculuğu (/gün)", "DOP sınıfı",
                 "DOP'a girer mi", "Brüt yapı bileşeni", "Brüt yapı alanı (m²)", "Donatı payı (m²)",
                 "İç yol payı (m²)", "Meri plan nüfusu (alan ağırlıklı)", "Artış (meri plana göre)",
                 "Fiziki mevcut nüfus (alan ağırlıklı)", "Artış (fiziki mevcuda göre)", "Okul çağı nüfusu",
                 "Su (m³/gün)", "Atık su (m³/gün)", "Katı atık (kg/gün)", "Tahmini otomobil",
                 "Genel otopark ihtiyacı (m²)", "Taşıt-km (/gün)", "CO2 (kg/gün)", "NOx (kg/gün)", "PM2,5 (kg/gün)",
                 "En yakın toplanma alanı (m)", "Kişi başı erişilebilir yeşil (m²/kişi)"]
    sonuc.tablo_basliklari = basliklar
    sonuc.tablo = tablo
    sonuc.uyarilar.append(ak.varsayim_metni(katsayi))
    sonuc.uyarilar.append("İstihdam ve yolculuk NİP & DOP ile aynı oranlardır (TÜCBS ve kurallar tablosu); "
                          + ("kurallar kutusundaki değerler kullanıldı." if kural else "varsayılan oranlar kullanıldı."))
    if kademe_ortasi:
        sonuc.uyarilar.append(f"YogunlukDeger boş: kademe ortası varsayıldı ({len(kademe_ortasi)} ada: "
                              f"{', '.join(kademe_ortasi[:12])}{' ...' if len(kademe_ortasi) > 12 else ''}). Alt ve "
                              "üst nüfus sütunları kademe sınırlarıdır.")
    if taninmayan:
        sonuc.uyarilar.append("DOP kuralına uymayan adlar kamu sayıldı: " + ", ".join(sorted(taninmayan)[:8]))
    if not meri_var and not meri_u:
        sonuc.uyarilar.append("Meri plan katmanı seçilmedi (Ek-2 Kıyas > Meri plan sekmesi): meri plana göre artış "
                              "sütunları boş.")
    if not fiziki_var and not fiziki_u:
        sonuc.uyarilar.append("Fiziki mevcut durum katmanı seçilmedi (Ek-2 Kıyas > Mevcut durum sekmesi): mevcuda "
                              "göre artış sütunları boş.")
    sonuc.uyarilar.append("Yapı kapasitesi (emsal, inşaat alanı) planda öznitelik olarak yok: kapasite artışı nüfus "
                          "üzerinden verildi. Otomobil ve genel otopark plan bilançosunun otopark varsayımlarıyla "
                          "(yasal standart değil).")
    sonuc.ozet = [
        ("Ada", _s(n_ada)),
        ("Plan alanı (adalar)", f"{_s(t['alan'] / 1e4, 2)} ha"),
        ("Nüfus (YogunlukDeger; boşsa kademe ortası)", _s(t["nufus"])),
        ("Üst nüfus (plan bilançosu)", _s(t["ust"])),
        ("Kademe ortası varsayılan ada", _s(len(kademe_ortasi))),
        ("İstihdam (NİP & DOP oranları)", _s(t["istihdam"])),
        ("Günlük araç / yaya yolculuğu", f"{_s(t['arac'])} / {_s(t['yaya'])}"),
        ("DOP esas alanına giren ada alanı", f"{_s(t['dop_m2'] / 1e4, 2)} ha"),
        ("Meri plana göre nüfus artışı (üst)", _s(t["ust"] - t["meri"]) if meri_var else "katman yok"),
        ("Fiziki mevcuda göre nüfus artışı (üst)", _s(t["ust"] - t["fiziki"]) if fiziki_var else "katman yok"),
        ("Okul çağı nüfusu (3-17 yaş)", _s(t["okul"])),
        ("Su / atık su (varsayım)", f"{_s(t['su'])} / {_s(t['atiksu'])} m³/gün"),
        ("Katı atık (varsayım)", f"{_s(t['atik'] / 1000.0, 1)} t/gün"),
        ("Tahmini otomobil / genel otopark (varsayım)", f"{_s(t['otomobil'])} / {_s(t['otopark'] / 1e4, 2)} ha"),
        ("Taşıt-km ve CO2 (varsayım)", f"{_s(t['km'])} km / {_s(t['co2'] / 1000.0, 2)} t CO2 günde"),
        ("NOx / PM2,5 (varsayım)", f"{_s(t['nox'], 1)} / {_s(t['pm'], 2)} kg/gün"),
    ]
    if aks_yuk:
        en = max(aks_yuk.values(), key=lambda v: v[0])
        sonuc.ozet.append(("En çok emisyon yüklenen yol parçası (ön cephe, varsayım)",
                           f"{_s(en[0], 1)} kg CO2/gün ({_s(en[2])} ada)"))
    return sonuc


# ---------------------------------------------------------------------------
# planlama birimi Ek-2 karşılaması
# ---------------------------------------------------------------------------
_BIRIM_KATEGORILERI = (("EGITIM", "egitim", "Eğitim"), ("YESIL_ALAN", "yesil", "Açık-yeşil"),
                       ("SAGLIK", "saglik", "Sağlık"), ("SOSYAL_KULTUREL", "sosyal", "Sosyal-kültürel"),
                       ("IBADET", "ibadet", "İbadet"), ("TEKNIK_ALTYAPI", "teknik", "Teknik altyapı"))


def _sinir_birimi(c: _Baglam):
    """Plan onama sınırından tek birimli geçici planlama birimi katmanı (projeye eklenmez)."""
    from qgis.core import QgsFeature, QgsField, QgsVectorLayer

    from .compat import FIELD_STRING
    from .plan_bilancosu import _onama_siniri
    sinir = _onama_siniri(c.project, c.krs)
    if sinir is None or sinir.isEmpty():
        raise IrdelemeHatasi("Planlama birimi ve plan onama sınırı yok: plan onama sınırını çizin ya da "
                             "Plan Çiz sayfasında planlama birimlerini çizin.")
    katman = QgsVectorLayer(f"MultiPolygon?crs={c.krs.authid()}", "Plan onama sınırı (tek birim)", "memory")
    katman.dataProvider().addAttributes([QgsField("BirimNo", FIELD_STRING), QgsField("Adi", FIELD_STRING),
                                         QgsField("Turu", FIELD_STRING)])
    katman.updateFields()
    f = QgsFeature(katman.fields())
    f.setGeometry(_geo(sinir))
    f.setAttributes(["1", "Plan onama sınırı", "Plan"])
    katman.dataProvider().addFeature(f)
    return katman


def _birim_ek2(c: _Baglam) -> IrdelemeSonucu:
    from qgis.core import QgsCoordinateTransform

    from . import planlama_birimi as pb
    from .ek2_kiyas import KATEGORI_BASLIKLARI
    sonuc = IrdelemeSonucu("birim_ek2", _BASLIK["birim_ek2"])
    c.hazirla()
    bk = pb.birim_katmani(c.project, olustur=False)
    if bk is None or bk.featureCount() == 0:
        # Birim çizilmemişse plan onama sınırı tek birimdir (plan bilançosunun "plan geneli" havuzuyla aynı)
        bk = _sinir_birimi(c)
        sonuc.uyarilar.append("Planlama birimi çizilmemiş: plan onama sınırı tek birim sayıldı. Mahalle "
                              "düzeyinde karşılaştırma için Plan Çiz sayfasında planlama birimlerini çizin.")
    c.ilerle(0.1)
    try:
        satirlar = pb.birim_bilancosu(c.project, bk)
    except ValueError as hata:
        raise IrdelemeHatasi(str(hata)) from hata
    c.ilerle(0.7)
    baslik_anahtar = {KATEGORI_BASLIKLARI[k]: (kod, ad) for k, kod, ad in _BIRIM_KATEGORILERI}
    geometri = {}
    don = QgsCoordinateTransform(bk.crs(), c.krs, c.project) if bk.crs() != c.krs else None
    for f in bk.getFeatures():
        if f.hasGeometry():
            g = _geo(f.geometry())
            if don is not None:
                g.transform(don)
            geometri[f.id()] = g
    kolon = [("birim_no", "s"), ("adi", "s"), ("turu", "s"), ("alan_ha", "d"), ("ust_nufus", "d")]
    kolon += [(f"oran_{kod}", "d") for _k, kod, _ad in _BIRIM_KATEGORILERI]
    kolon += [("en_dusuk_oran", "d"), ("en_dusuk_kategori", "s"), ("eksik", "s")]
    katman = _bellek_katmani("MultiPolygon", "Birim Ek-2 karşılaması", c.krs, kolon)
    tablo, ozet_eksik, kayit = [], [], []
    for s in satirlar:
        oranlar = {}
        for ad, alan, ihtiyac, _fark in s["ek2"]:
            kod = baslik_anahtar.get(ad)
            if kod is not None and ihtiyac > 0:
                oranlar[kod[0]] = alan / ihtiyac
        en = min(oranlar.items(), key=lambda t: t[1]) if oranlar else (None, None)
        ad_etiketi = " ".join(x for x in (s["BirimNo"], s["Adi"]) if x) or ("Birim dışı" if s["birim_fid"] is None else "(adsız)")
        eksik = ", ".join(a["kategori"] for a in s["ek2_acik"])
        satir = [s["BirimNo"] or "", s["Adi"] or "", s["Turu"] or "",
                 None if s["alan_m2"] is None else round(s["alan_m2"] / 1e4, 2), round(s["ust_nufus"])]
        satir += [None if oranlar.get(kod) is None else round(oranlar[kod], 3) for _k, kod, _a in _BIRIM_KATEGORILERI]
        kisa = {kod: ad for _k, kod, ad in _BIRIM_KATEGORILERI}
        satir += [None if en[1] is None else round(en[1], 3), None if en[0] is None else kisa[en[0]], eksik or None]
        tablo.append([ad_etiketi] + satir[3:5] + satir[5:])
        if s["birim_fid"] is not None and s["birim_fid"] in geometri:
            kayit.append((geometri[s["birim_fid"]], satir))
        if eksik:
            ozet_eksik.append((ad_etiketi, eksik))
    _doldur(katman, kayit)
    siniflar = [(-1.0, 0.25, "#B42318", "0,25 altı"), (0.25, 0.5, "#E8743B", "0,25 - 0,5"),
                (0.5, 0.75, "#F6D365", "0,5 - 0,75"), (0.75, 1.0 - 1e-9, "#BFD9E6", "0,75 - 1"),
                (1.0 - 1e-9, 1e9, "#4C8CC9", "1 ve üstü: karşılanıyor")]
    stil = [("En düşük karşılama", lambda k: _aralikli(k, "en_dusuk_oran", siniflar, "fill", 0.4, 200))]
    for _k, kod, ad in _BIRIM_KATEGORILERI:
        stil.append((ad, lambda k, kod=kod: _aralikli(k, f"oran_{kod}", siniflar, "fill", 0.4, 200)))
    _stiller(katman, stil)
    _etiketle(katman, "coalesce(\"birim_no\", '') || ' ' || coalesce(\"en_dusuk_kategori\", '')")
    sonuc.katmanlar = [katman]
    sonuc.tablo_basliklari = ["Birim", "Birim alanı (ha)", "Üst nüfus"] + [f"{ad} karşılama" for _k, _c, ad in
                                                                      _BIRIM_KATEGORILERI] + [
        "En düşük karşılama", "En düşük kategori", "Ek-2 açığı olan kategoriler"]
    sonuc.tablo = tablo
    biriml = [s for s in satirlar if s["birim_fid"] is not None]
    sonuc.ozet = [("Planlama birimi", _s(len(biriml))),
                  ("Ek-2 açığı olan birim", f"{_s(sum(1 for s in biriml if s['ek2_acik']))} / {_s(len(biriml))}")]
    for ad, eksik in ozet_eksik[:12]:
        sonuc.ozet.append((f"  {ad}", eksik))
    if len(ozet_eksik) > 12:
        sonuc.ozet.append(("  ...", f"{len(ozet_eksik) - 12} birim daha"))
    if any(s["birim_fid"] is None and s["toplam_m2"] > 0 for s in satirlar):
        sonuc.uyarilar.append("Bazı adalar hiçbir planlama biriminin içinde değil (Birim dışı satırı).")
    sonuc.uyarilar.append("Ek-2 karşılaması birimin kendi alanı ve üst nüfusuna göredir; kent ölçekli donatı "
                          "birimler arasında paylaşılır, açık yalnız birim içi karşılamayı gösterir.")
    return sonuc


# ---------------------------------------------------------------------------
# kişi başı erişilebilir yeşil
# ---------------------------------------------------------------------------
def _yesil_kisibasi(c: _Baglam) -> IrdelemeSonucu:
    from .tire_constants import ek2_standart
    sonuc = IrdelemeSonucu("yesil_kisibasi", _BASLIK["yesil_kisibasi"])
    konutlar = c.konutlar
    if not konutlar:
        raise IrdelemeHatasi("Planda nüfus taşıyan konut adası yok.")
    sonuc.uyarilar += list(c.bilanco.uyarilar) + c.bagli_olmayan_uyarisi()
    r = float(c.ayarlar.get("yesil_yaricap_m") or 500.0)
    yesiller = [t for t in c.tesisler if t.kat == "acik_yesil"]
    if not yesiller:
        sonuc.uyarilar.append("Planda yerel yeşil alan adası yok: erişilebilir yeşil 0.")
    grup_nufusu, uyari = c.grup()
    if uyari:
        sonuc.uyarilar.append(uyari)
    std = ek2_standart("YESIL_ALAN", grup_nufusu)
    hizmet = c.hizmet(yesiller, [r] * len(yesiller)) if yesiller else []
    erisilebilir = [0.0] * len(konutlar)
    kisi_basi = [0.0] * len(konutlar)
    sayi = [0] * len(konutlar)
    for t, d in zip(yesiller, hizmet):
        talep = sum(konutlar[i].nufus for i in d)
        pay = t.alan_m2 / talep if talep > 0 else 0.0
        for i in d:
            erisilebilir[i] += t.alan_m2
            kisi_basi[i] += pay
            sayi[i] += 1
    toplam = sum(k.nufus for k in konutlar)
    agirlikli = sum(kisi_basi[i] * k.nufus for i, k in enumerate(konutlar)) / toplam if toplam > 0 else 0.0
    plan_geneli = sum(t.alan_m2 for t in yesiller) / toplam if toplam > 0 else 0.0
    kolon = [("ada_no", "s"), ("fonksiyon", "s"), ("nufus", "d"), ("yesil_ada_sayisi", "i"),
             ("erisilebilir_yesil_m2", "d"), ("kisi_basi_m2", "d"), ("standarda_oran", "d")]
    katman = _bellek_katmani("MultiPolygon", "Kişi başı erişilebilir yeşil", c.krs, kolon)
    satirlar, tablo = [], []
    for i, k in enumerate(konutlar):
        satir = [k.ada_no, k.fonksiyon, round(k.nufus, 1), sayi[i], round(erisilebilir[i], 1), round(kisi_basi[i], 2),
                 round(kisi_basi[i] / std, 3) if std > 0 else 0.0]
        satirlar.append((_geo(k.geom), satir))
        tablo.append([k.ada_no or "", k.fonksiyon, round(k.nufus), sayi[i], round(erisilebilir[i]), round(kisi_basi[i], 2)])
    _doldur(katman, satirlar)
    kenar = ((-1.0, 1e-9, "Erişilebilir yeşil yok", 0), (1e-9, 0.25, f"0 - {_s(0.25 * std, 1)} m²/kişi", 1),
             (0.25, 0.5, f"{_s(0.25 * std, 1)} - {_s(0.5 * std, 1)} m²/kişi", 2),
             (0.5, 1.0 - 1e-9, f"{_s(0.5 * std, 1)} - {_s(std, 1)} m²/kişi", 3),
             (1.0 - 1e-9, 2.0, f"{_s(std, 1)} - {_s(2 * std, 1)} m²/kişi", 4), (2.0, 1e9, f"{_s(2 * std, 1)} m²/kişi üstü", 5))
    _aralikli(katman, "standarda_oran", [(a, b, _SAPMA_RENKLERI[n], e) for a, b, e, n in kenar], "fill", 0.2, 210)
    _etiketle(katman, "coalesce(\"ada_no\", '') || ' ' || to_string(round(\"kisi_basi_m2\", 1))")
    sonuc.katmanlar = [katman]
    sonuc.tablo_basliklari = ["Ada no", "Fonksiyon", "Nüfus", "Erişilen yeşil ada", "Erişilebilir yeşil (m²)",
                              "Kişi başı erişilebilir yeşil (m²/kişi)"]
    sonuc.tablo = sorted(tablo, key=lambda r: r[-1])
    yok = sum(k.nufus for i, k in enumerate(konutlar) if sayi[i] == 0)
    alti = sum(k.nufus for i, k in enumerate(konutlar) if kisi_basi[i] < std - 1e-9)
    sonuc.ozet = [
        ("Yürüme yarıçapı", f"{_s(r)} m"),
        ("Kişi başı erişilebilir yeşil (nüfus ağırlıklı)", f"{_s(agirlikli, 1)} m²/kişi"),
        ("Plan geneli kişi başı yeşil (tümü / nüfus)", f"{_s(plan_geneli, 1)} m²/kişi"),
        ("Ek-2 açık-yeşil standardı", f"{_s(std, 1)} m²/kişi"),
        ("Yeşile yürüyerek erişemeyen nüfus", _s(yok)),
        ("Standardın altında kalan nüfus payı", _yuzde(alti / toplam if toplam > 0 else 0.0)),
    ]
    return sonuc


# ---------------------------------------------------------------------------
# okul kapasitesi
# ---------------------------------------------------------------------------
_ASGARI_STILI = (("Sağlıyor", "#3E9B4F", "Asgari alanı sağlıyor"), ("Sağlamıyor", "#B42318", "Asgari alanın altında"),
                 ("Tanımsız", "#9CA3AF", "Asgari alan tanımsız"))


def _okul_cagi_payi(alt: str, paylar: dict, belirsiz: str):
    """Okul alt kullanımının kademe payı: anaokulu, ilkokul, ortaokul, lise (her türlü); alt türü belirsizse dört
    kademenin toplamı; özel eğitim ve halk eğitimi gibi kademesiz kullanımlarda None."""
    a = (alt or "").replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    if alt == belirsiz:
        return sum(paylar.get(k, 0.0) for k in ("anaokulu", "ilkokul", "ortaokul", "lise"))
    if "anaokul" in a:
        return paylar.get("anaokulu")
    if "ilkokul" in a:
        return paylar.get("ilkokul")
    if "ortaokul" in a:
        return paylar.get("ortaokul")
    if "lise" in a:
        return paylar.get("lise")
    return None


def _okul_kapasite(c: _Baglam) -> IrdelemeSonucu:
    from .ek2_kiyas import ALT_KULLANIMLAR, BELIRSIZ, kategori_en_kucuk_asgari
    from .tire_constants import MPYY_DONATI_STANDARTLARI, OKUL_CAGI_PAYLARI, ek2_nufus_grubu
    sonuc = IrdelemeSonucu("okul_kapasite", _BASLIK["okul_kapasite"])
    konutlar = c.konutlar
    if not konutlar:
        raise IrdelemeHatasi("Planda nüfus taşıyan konut adası yok.")
    okullar = [t for t in c.tesisler if t.kat == "egitim"]
    sonuc.uyarilar += list(c.bilanco.uyarilar) + c.bagli_olmayan_uyarisi()
    if not okullar:
        raise IrdelemeHatasi("Planda eğitim adası yok.")
    grup_nufusu, uyari = c.grup()
    if uyari:
        sonuc.uyarilar.append(uyari)
    grup = ek2_nufus_grubu(grup_nufusu)
    sonuc.uyarilar.append("Ek-2 alt kullanım standartları (m²/kişi) toplam nüfus başınadır: kapasite alan / standart "
                          "(kişi) ve talep yürüme eşiği içindeki sakin sayısıdır; yaş payı uygulanmaz (çift sayım olur). "
                          "Basit yük her konutu eşik içindeki bütün okullara tam sayar; asıl gösterge Paylaşımlı yüktür "
                          "(her konutun nüfusu, erişebildiği aynı kademe okullar arasında kapasiteyle orantılı bölünür). "
                          "Öğrenci sütunu yalnız bilgi içindir: MEB m²/öğrenci ya da derslik standardı eklentide yok.")
    paylar = dict(OKUL_CAGI_PAYLARI)
    for kademe, pay in (c.ayarlar.get("okul_cagi_paylari") or {}).items():
        paylar[kademe] = float(pay)
    std, asgari, kapasite, esik, belirsiz = [], [], [], [], []
    for t in okullar:
        tanim = ALT_KULLANIMLAR.get((t.ek2, t.alt))
        if tanim is not None and tanim.std:
            s = tanim.std[grup]
        elif t.alt == BELIRSIZ:
            s = MPYY_DONATI_STANDARTLARI["EGITIM"]["kademeler"][grup]
            belirsiz.append(t.etiket)
        else:
            s = None
        a = tanim.asgari_m2(grup) if tanim is not None else kategori_en_kucuk_asgari("EGITIM", grup)
        std.append(s)
        asgari.append(a if isinstance(a, (int, float)) else None)
        kapasite.append(t.alan_m2 / s if s else None)
        esik.append(c.esik(t.mesafe_anahtari))
    if belirsiz:
        sonuc.uyarilar.append(f"{len(belirsiz)} eğitim adasının alt türü (anaokulu, ilkokul...) belirsiz: kapasite "
                              "kategori standardıyla (bütün kademeler) hesaplandı. Fonksiyon adında kademeyi belirtin.")
    hizmet = c.hizmet(okullar, esik)
    # paylaşımlı talep: konutun nüfusu, erişebildiği aynı kademe okullar arasında kapasiteyle orantılı bölünür
    paylasim = [0.0] * len(okullar)
    for i, k in enumerate(konutlar):
        gruplar = {}
        for j, d in enumerate(hizmet):
            if i in d and kapasite[j]:
                gruplar.setdefault(okullar[j].alt, []).append(j)
        for liste in gruplar.values():
            toplam = sum(kapasite[j] for j in liste)
            for j in liste:
                paylasim[j] += k.nufus * kapasite[j] / toplam
    katman = _bellek_katmani("MultiPolygon", "Okul kapasitesi", c.krs,
                             [("ada_no", "s"), ("fonksiyon", "s"), ("alt_tur", "s"), ("alan_m2", "d"),
                              ("standart_m2_kisi", "d"), ("kapasite_kisi", "d"), ("esik_m", "d"),
                              ("talep_nufus", "d"), ("yuk_orani", "d"), ("paylasimli_yuk", "d"),
                              ("asgari_m2", "d"), ("asgari", "s"), ("ogrenci", "d")])
    satirlar, tablo = [], []
    asgari_yok = asilan = pasilan = 0
    erisemeyen = sum(k.nufus for i, k in enumerate(konutlar)
                     if not any(i in hizmet[j] and kapasite[j] for j in range(len(okullar))))
    ogrenci_toplam = 0.0
    for j, t in enumerate(okullar):
        pay = _okul_cagi_payi(t.alt, paylar, BELIRSIZ)
        ogrenci = None if pay is None else paylasim[j] * pay
        ogrenci_toplam += ogrenci or 0.0
        talep = sum(konutlar[i].nufus for i in hizmet[j])
        yuk = talep / kapasite[j] if kapasite[j] else None
        pyuk = paylasim[j] / kapasite[j] if kapasite[j] else None
        durum = "Tanımsız" if asgari[j] is None else ("Sağlıyor" if t.alan_m2 >= asgari[j] else "Sağlamıyor")
        asgari_yok += durum == "Sağlamıyor"
        asilan += yuk is not None and yuk > 1.0 + 1e-9
        pasilan += pyuk is not None and pyuk > 1.0 + 1e-9
        nitelik = [t.ada_no, t.fonksiyon, t.alt, round(t.alan_m2, 1), std[j], None if kapasite[j] is None else round(kapasite[j], 1),
                   esik[j], round(talep, 1), None if yuk is None else round(yuk, 3),
                   None if pyuk is None else round(pyuk, 3), asgari[j], durum,
                   None if ogrenci is None else round(ogrenci)]
        satirlar.append((_geo(t.geom), nitelik))
        tablo.append([t.ada_no or "", t.fonksiyon, t.alt, round(t.alan_m2), std[j], nitelik[5], esik[j], round(talep),
                      nitelik[8], nitelik[9], asgari[j], durum, nitelik[12]])
    _doldur(katman, satirlar)
    stil = [("Paylaşımlı yük", lambda k: _aralikli(k, "paylasimli_yuk", _yuk_araliklari(), "fill", 0.4, 220)),
            ("Yük oranı (basit)", lambda k: _aralikli(k, "yuk_orani", _yuk_araliklari(), "fill", 0.4, 220)),
            ("Asgari alan", lambda k: _kategorili(k, "asgari", list(_ASGARI_STILI), "fill", 0.4, 220))]
    _stiller(katman, stil)
    _etiketle(katman, "coalesce(\"alt_tur\", '') || ' ' || coalesce(to_string(round(\"paylasimli_yuk\", 2)), '-')")
    sonuc.katmanlar = [katman]
    sonuc.tablo_basliklari = ["Ada no", "Fonksiyon", "Alt kullanım", "Alan (m²)", "Standart (m²/kişi)",
                              "Kapasite (kişi)", "Yürüme eşiği (m)", "Eşik içi nüfus", "Yük oranı (basit)",
                              "Paylaşımlı yük", "Asgari alan (m²)", "Asgari alan", "Tahmini öğrenci"]
    sonuc.tablo = tablo
    toplam_kap = sum(k for k in kapasite if k)
    sonuc.ozet = [("Eğitim adası", _s(len(okullar))),
                  ("Toplam kapasite (kişi, standart hesabı)", _s(toplam_kap)),
                  ("Toplam konut nüfusu", _s(sum(k.nufus for k in konutlar))),
                  ("Aşırı yüklü okul (paylaşımlı yük > 1)", f"{_s(pasilan)} / {_s(len(okullar))}"),
                  ("Aşırı yüklü okul (basit yük > 1; üst sınır)", f"{_s(asilan)} / {_s(len(okullar))}"),
                  ("Eşik içinde okula erişemeyen nüfus", _s(erisemeyen)),
                  ("Tahmini öğrenci (paylaşımlı nüfus x okul çağı payı)", _s(ogrenci_toplam)),
                  ("Asgari alanı sağlamayan okul", f"{_s(asgari_yok)} / {_s(len(okullar))}")]
    return sonuc


# ---------------------------------------------------------------------------
# ticaret ve merkez erişimi
# ---------------------------------------------------------------------------
_TICARET_RENKLERI = ("#3E9B4F", "#F6D365", "#B42318")


def _ticaret(c: _Baglam) -> IrdelemeSonucu:
    sonuc = IrdelemeSonucu("ticaret", _BASLIK["ticaret"])
    konutlar = c.konutlar
    if not konutlar:
        raise IrdelemeHatasi("Planda nüfus taşıyan konut adası yok.")
    hedefler = c.ticaret
    sonuc.uyarilar += list(c.bilanco.uyarilar) + c.bagli_olmayan_uyarisi()
    if not hedefler:
        raise IrdelemeHatasi("Planda MİA, ticaret ya da ticaret-konut adası yok.")
    sinirlar = tuple(c.ayarlar.get("ticaret_siniflari_m") or (400.0, 800.0))
    s1, s2 = float(sinirlar[0]), float(sinirlar[1])
    ag = c.ag
    c.ilerle(0.4)
    uzak = max(2.5 * s2, 2000.0)
    import numpy as np
    m_ticaret = ag.mesafeler([t.erisim for t in hedefler], [k.erisim[0] if k.erisim else None for k in konutlar], uzak)
    en_yakin = m_ticaret.min(axis=0)
    c.ilerle(0.7)
    kendi = {t.anahtar for t in hedefler}
    etiketler = (f"0 - {_s(s1)} m", f"{_s(s1)} - {_s(s2)} m", f"{_s(s2)} m üstü")
    kolon = [("ada_no", "s"), ("fonksiyon", "s"), ("nufus", "d"), ("mesafe_m", "d"), ("sinif", "s")]
    katman = _bellek_katmani("MultiPolygon", "Ticarete ağ mesafesi (konut adaları)", c.krs, kolon)
    satirlar, tablo = [], []
    paylar = [0.0, 0.0, 0.0]
    ada_sayi = [0, 0, 0]
    for i, k in enumerate(konutlar):
        if k.anahtar in kendi:
            m = 0.0
        else:
            m = float(en_yakin[i]) if np.isfinite(en_yakin[i]) else None
        n = 2 if m is None or m > s2 else (0 if m <= s1 else 1)
        paylar[n] += k.nufus
        ada_sayi[n] += 1
        satir = [k.ada_no, k.fonksiyon, round(k.nufus, 1), None if m is None else round(m, 1), etiketler[n]]
        satirlar.append((_geo(k.geom), satir))
        tablo.append([k.ada_no or "", k.fonksiyon, round(k.nufus), satir[3], etiketler[n]])
    _doldur(katman, satirlar)
    _kategorili(katman, "sinif", [(e, r, e) for e, r in zip(etiketler, _TICARET_RENKLERI)], "fill", 0.2, 200)
    _etiketle(katman, "coalesce(to_string(round(\"mesafe_m\")), '>')", 7.0)
    hedef_k = _bellek_katmani("MultiPolygon", "Ticaret ve merkez adaları", c.krs,
                              [("ada_no", "s"), ("fonksiyon", "s"), ("alan_m2", "d")])
    _doldur(hedef_k, [(_geo(t.geom), [t.ada_no, t.fonksiyon, round(t.alan_m2, 1)]) for t in hedefler])
    hedef_k.setRenderer(_tek_sembol("fill", "#7B3FA0", 0.4, 120))
    sonuc.katmanlar = [hedef_k, katman]
    sonuc.tablo_basliklari = ["Ada no", "Fonksiyon", "Nüfus", "Ağ mesafesi (m)", "Sınıf"]
    sonuc.tablo = sorted(tablo, key=lambda r: (r[3] is not None, -(r[3] or 0)))
    toplam = sum(paylar)
    sonuc.ozet = [("Ticaret ve merkez adası", _s(len(hedefler)))]
    for n in range(3):
        pay = _yuzde(paylar[n] / toplam if toplam > 0 else 0.0)
        sonuc.ozet.append((f"{etiketler[n]}: nüfus payı", f"{pay} ({_s(ada_sayi[n])} ada)"))
    return sonuc


# ---------------------------------------------------------------------------
# afet toplanma alanı erişimi
# ---------------------------------------------------------------------------
_AFET_TUR_ADLARI = {"toplanma": "Afet toplanma alanı", "barinma": "Afet barınma alanı (ayrılmış)",
                    "yesil": "Açık-yeşil alan"}
_AFET_DURUMLARI = (("Yeterli", "#3E9B4F", "Erişir, kişi başı alan ölçütte"),
                   ("Alan yetersiz", "#F2C200", "Erişir, kişi başı alan ölçütün altında"),
                   ("Erişemez", "#B42318", "Toplanma alanına yürüme eşiğinde erişemez"))


def _afet_ayarlari(c: _Baglam) -> tuple:
    """(toplanma yürüme eşiği m, toplanma m²/kişi, açık-yeşil toplanma sayılır mı, barınma büyüklük eşiği ha,
    barınma m²/kişi, barınma mesafe sınıfı m)."""
    a = c.ayarlar
    try:
        esik = float(a.get("afet_esik_m") or AFET_TOPLANMA_ESIK_M)
        m2 = float(a.get("afet_kisi_basi_m2") or AFET_TOPLANMA_M2)
        ha = float(a.get("afet_barinma_esik_ha") or AFET_BARINMA_HA)
        bm2 = float(a.get("afet_barinma_kisi_basi_m2") or AFET_BARINMA_M2)
        bmes = float(a.get("afet_barinma_mesafe_m") or AFET_BARINMA_MESAFE_M)
    except (TypeError, ValueError) as e:
        raise IrdelemeHatasi("Afet ölçütleri (eşik m, kişi başı m², barınma ha) sayı olmalı.") from e
    if min(esik, m2, ha, bm2, bmes) <= 0:
        raise IrdelemeHatasi(f"Afet ölçütleri pozitif olmalı: toplanma {esik:g} m ve {m2:g} m², barınma {ha:g} ha, "
                             f"{bm2:g} m² ve {bmes:g} m")
    yesil = a.get("afet_yesil_toplanma", a.get("afet_yesil_dahil", True))
    return esik, m2, bool(yesil), ha, bm2, bmes


def _barinma_alanlari(adaylar: list, ha: float) -> list:
    """Geçici barınma alanları: ayrılmış barınma (çadırkent) alanları ve ``ha`` büyüklüğünde ve üstündeki açık-yeşil
    alanlar (park ...)."""
    return [t for t in adaylar if t.alt == "barinma" or (t.alt == "yesil" and t.alan_m2 >= ha * 1e4 - 1e-6)]


def _barinma_mesafeleri(c: _Baglam, barinmalar: list) -> list:
    """Konut başına en yakın barınma alanının (indis, ağ mesafesi m); erişemeyende (None, None). Eşik yoktur."""
    import numpy as np
    konutlar = c.konutlar
    sonuc = [(None, None)] * len(konutlar)
    aktif = [j for j, t in enumerate(barinmalar) if t.erisim]
    if not aktif:
        return sonuc
    hedefler = [k.erisim[0] if k.erisim else None for k in konutlar]
    m = np.asarray(c.ag.mesafeler([barinmalar[j].erisim for j in aktif], hedefler, None), dtype=float)
    for i, k in enumerate(konutlar):
        if not k.erisim:
            continue
        j = int(np.argmin(m[:, i]))
        d = float(m[j, i])
        if math.isfinite(d):
            sonuc[i] = (aktif[j], d)
    return sonuc


def _afet(c: _Baglam) -> IrdelemeSonucu:
    """Afet toplanma ve barınma alanları.

    Toplanma: yeşil erişimiyle aynı ağ ve hizmet alanı makinesi (bütün cephe girişleri, üç katman); kişi başı
    erişilebilir alan (yesil_kisibasi gibi: alan, eşik içindeki bütün talebe bölünür) ve kapasite (alan / kişi başı
    m²) ile paylaşımlı yük (okul kapasitesi gibi: konut nüfusu erişebildiği alanlar arasında kapasiteyle orantılı
    bölünür). Açık-yeşil alanlar varsayılan olarak toplanma alanıdır; MPYY afet hizmet (lojistik) alanı sayılmaz.

    Barınma: büyüklük eşiğini aşan açık-yeşil alanlar ve ayrılmış barınma (çadırkent) alanları; kapasite (alan /
    barınma m²/kişi), konut nüfusunu karşılama oranı, konut adalarından en yakın barınma alanına ağ mesafesi (eşiksiz;
    nüfus ağırlıklı ortalama ve en büyük) ve en yakın alana atanan nüfusla yük."""
    sonuc = IrdelemeSonucu("afet", _BASLIK["afet"])
    konutlar = c.konutlar
    if not konutlar:
        raise IrdelemeHatasi("Planda nüfus taşıyan konut adası yok.")
    esik, m2, yesil_toplanma, barinma_ha, bm2, bmes = _afet_ayarlari(c)
    adaylar = c.afet
    lojistik = c._afet_lojistik
    alanlar = [t for t in adaylar if t.alt == "toplanma" or (t.alt == "yesil" and yesil_toplanma)]
    barinmalar = _barinma_alanlari(adaylar, barinma_ha)
    sonuc.uyarilar += list(c.bilanco.uyarilar) + c.bagli_olmayan_uyarisi()
    sonuc.uyarilar.append(f"{AFET_UYARI_ONEKI}: toplanma yürüme eşiği {_s(esik)} m, kişi başı {_s(m2, 1)} m² "
                          f"({AFET_KAYNAGI}). Ayarlar'dan değişir.")
    sonuc.uyarilar.append(f"{AFET_UYARI_ONEKI}: barınma eşiği {_sade(barinma_ha)} ha, kişi başı {_sade(bm2)} m², "
                          f"mesafe sınıfı {_s(bmes)} m ({BARINMA_KAYNAGI}). Ayarlar'dan değişir.")
    sonuc.uyarilar.append(
        "Açık-yeşil alanlar (park, çocuk bahçesi, oyun alanı, rekreasyon, meydan ...) toplanma alanı sayıldı; mezarlık, "
        "kent ormanı, ağaçlandırma, pasif ve ekolojik yeşil alan sayılmadı (Ayarlar)." if yesil_toplanma
        else "Açık-yeşil alanlar toplanma alanı sayılmadı (Ayarlar): yalnız adında TOPLANMA geçen ayrılmış alanlar. "
             "Barınma alanları büyüklüğe göre yine parklardan seçildi.")
    if lojistik:
        sonuc.uyarilar.append(f"{_s(lojistik)} AFET ARAMA KURTARMA HİZMET LOJİSTİK MERKEZLERİ ALANI toplanma ya da "
                              "barınma alanı sayılmadı: hizmet ve lojistik alanıdır (bilgi).")

    # -- toplanma ------------------------------------------------------------
    aktif = [t for t in alanlar if t.erisim]
    hizmet = c.hizmet(aktif, [esik] * len(aktif)) if aktif else []
    kapasite = [t.alan_m2 / m2 for t in aktif]
    n = len(konutlar)
    en_yakin, erisilebilir, kisi_basi, sayi = {}, [0.0] * n, [0.0] * n, [0] * n
    talep = []
    for t, d in zip(aktif, hizmet):
        tj = sum(konutlar[i].nufus for i in d)
        talep.append(tj)
        pay = t.alan_m2 / tj if tj > 0 else 0.0
        for i, m in d.items():
            en_yakin[i] = min(m, en_yakin.get(i, math.inf))
            erisilebilir[i] += t.alan_m2
            kisi_basi[i] += pay
            sayi[i] += 1
    paylasim = [0.0] * len(aktif)
    for i, k in enumerate(konutlar):
        js = [j for j, d in enumerate(hizmet) if i in d and kapasite[j] > 0]
        top = sum(kapasite[j] for j in js)
        for j in js:
            paylasim[j] += k.nufus * kapasite[j] / top

    # -- barınma: en yakın barınma alanı (eşiksiz ağ mesafesi) -----------------
    b_en_yakin = _barinma_mesafeleri(c, barinmalar) if barinmalar else [(None, None)] * n
    b_kap = [t.alan_m2 / bm2 for t in barinmalar]
    b_atanan, b_ada = [0.0] * len(barinmalar), [0] * len(barinmalar)
    for i, (j, _d) in enumerate(b_en_yakin):
        if j is not None:
            b_atanan[j] += konutlar[i].nufus
            b_ada[j] += 1

    ada_k = _bellek_katmani("MultiPolygon", "Konut adaları afet toplanma erişimi", c.krs,
                            [("ada_no", "s"), ("fonksiyon", "s"), ("nufus", "d"), ("durum", "s"), ("mesafe_m", "d"),
                             ("alan_sayisi", "i"), ("erisilebilir_m2", "d"), ("kisi_basi_m2", "d"),
                             ("barinma_m", "d")])
    satirlar, tablo = [], []
    toplam = erisen = yetersiz = 0.0
    yok = 0
    b_agirlik = b_nufus = b_uzak = b_erisemez = 0.0
    b_en_buyuk = None
    for i, k in enumerate(konutlar):
        m = en_yakin.get(i)
        durum = "Erişemez" if m is None else ("Yeterli" if kisi_basi[i] >= m2 - 1e-9 else "Alan yetersiz")
        toplam += k.nufus
        if m is None:
            yok += 1
        else:
            erisen += k.nufus
        if durum != "Yeterli":
            yetersiz += k.nufus
        bd = b_en_yakin[i][1]
        if bd is None:
            b_erisemez += k.nufus
        else:
            b_agirlik += bd * k.nufus
            b_nufus += k.nufus
            b_en_buyuk = bd if b_en_buyuk is None else max(b_en_buyuk, bd)
            if bd > bmes + 1e-9:
                b_uzak += k.nufus
        nit = [k.ada_no, k.fonksiyon, round(k.nufus, 1), durum, None if m is None else round(m, 1), sayi[i],
               round(erisilebilir[i], 1), round(kisi_basi[i], 2), None if bd is None else round(bd, 1)]
        satirlar.append((_geo(k.geom), nit))
        tablo.append(["Konut adası", k.ada_no or "", k.fonksiyon, round(k.nufus), None, nit[4], nit[7], None, durum,
                      nit[8]])
    _doldur(ada_k, satirlar)
    _kategorili(ada_k, "durum", list(_AFET_DURUMLARI), "fill", 0.2, 190)
    _etiketle(ada_k, "coalesce(\"ada_no\", '') || ' ' || to_string(round(\"kisi_basi_m2\", 1))", 7.0)
    katmanlar = [ada_k]
    if aktif:
        alan_k = _bellek_katmani("MultiPolygon", "Afet toplanma alanları (kapasite)", c.krs,
                                 [("ada_no", "s"), ("fonksiyon", "s"), ("tur", "s"), ("alan_m2", "d"),
                                  ("kapasite_kisi", "d"), ("esik_m", "d"), ("talep_nufus", "d"),
                                  ("paylasimli_talep", "d"), ("paylasimli_yuk", "d")])
        alan_sat = []
        for j, t in enumerate(aktif):
            yuk = paylasim[j] / kapasite[j] if kapasite[j] > 0 else None
            tur_adi = _AFET_TUR_ADLARI.get(t.alt, t.alt)
            alan_sat.append((_geo(t.geom), [t.ada_no, t.fonksiyon, tur_adi, round(t.alan_m2, 1), round(kapasite[j], 1),
                                            esik, round(talep[j], 1), round(paylasim[j], 1),
                                            None if yuk is None else round(yuk, 3)]))
            tablo.append(["Toplanma alanı", t.ada_no or "", t.fonksiyon, round(kapasite[j]), round(t.alan_m2), esik, None,
                          None if yuk is None else round(yuk, 3), tur_adi, None])
        _doldur(alan_k, alan_sat)
        _aralikli(alan_k, "paylasimli_yuk", _yuk_araliklari(), "fill", 0.4, 220)
        _etiketle(alan_k, "coalesce(\"ada_no\", '') || ' L=' || coalesce(to_string(round(\"paylasimli_yuk\", 2)), '-')")
        hs = _hizmet_katmanlari(c, "", "afet", aktif, lambda t: [esik * f for f in BANT_ESIKLERI], lambda t: [esik],
                                lambda j: round(talep[j], 1))
        for k_ in hs.katmanlar:   # afet için mevzuat etki çapı yok: kuş uçuşu eşik çemberi
            k_.setName(k_.name().replace("MPYY etki çapı", "etki çapı, kuş uçuşu"))
        katmanlar = [ada_k, alan_k] + hs.katmanlar
    elif alanlar:
        sonuc.uyarilar.append("Afet toplanma alanlarının ön cephesi yola uzak: yürüyerek erişilemez sayıldı.")
    else:
        sonuc.uyarilar.append("Bulgu: planda afet toplanma alanı yok; bütün konut nüfusu toplanma alanına yürüyerek "
                              "erişemiyor. Park ya da fonksiyon adında TOPLANMA geçen bir alan (ör. AFET TOPLANMA "
                              "ALANI) ayırın" + ("." if yesil_toplanma else
                                                 "; parkları saymak için Ayarlar'da açık-yeşil seçeneğini açın."))
    if barinmalar:
        bar_k = _bellek_katmani("MultiPolygon", "Afet geçici barınma alanları", c.krs,
                                [("ada_no", "s"), ("fonksiyon", "s"), ("tur", "s"), ("alan_ha", "d"),
                                 ("kisi_basi_m2", "d"), ("kapasite_kisi", "d"), ("atanan_nufus", "d"),
                                 ("atanan_ada", "i"), ("yuk", "d")])
        bar_sat = []
        for j, t in enumerate(barinmalar):
            yuk = b_atanan[j] / b_kap[j] if b_kap[j] > 0 else None
            tur_adi = _AFET_TUR_ADLARI.get(t.alt, t.alt)
            bar_sat.append((_geo(t.geom), [t.ada_no, t.fonksiyon, tur_adi, round(t.alan_m2 / 1e4, 3), bm2,
                                           round(b_kap[j], 1), round(b_atanan[j], 1), b_ada[j],
                                           None if yuk is None else round(yuk, 3)]))
            tablo.append(["Barınma alanı", t.ada_no or "", t.fonksiyon, round(b_kap[j]), round(t.alan_m2), None, None,
                          None if yuk is None else round(yuk, 3), tur_adi, None])
        _doldur(bar_k, bar_sat)
        _aralikli(bar_k, "yuk", _yuk_araliklari(), "fill", 0.8, 200)
        _etiketle(bar_k, "coalesce(\"ada_no\", '') || ' ' || to_string(round(\"kapasite_kisi\")) || ' kişi'")
        katmanlar.insert(min(2, len(katmanlar)), bar_k)   # toplanma alanlarının ardına
        if not any(t.erisim for t in barinmalar):
            sonuc.uyarilar.append("Barınma alanlarının ön cephesi yola uzak: ağ mesafesi hesaplanamadı.")
    else:
        yesiller = [t for t in adaylar if t.alt == "yesil"]
        en_buyuk = max((t.alan_m2 for t in yesiller), default=0.0)
        sonuc.uyarilar.append(
            f"Bulgu: planda {_sade(barinma_ha)} ha ve üstünde açık-yeşil alan ya da ayrılmış barınma (çadırkent) alanı "
            f"yok; geçici barınma kapasitesi 0. " + (f"En büyük açık-yeşil alan {_s(en_buyuk / 1e4, 2)} ha, "
                                                    f"toplamı {_s(sum(t.alan_m2 for t in yesiller) / 1e4, 2)} ha."
                                                    if yesiller else "Planda açık-yeşil alan da yok."))
    sonuc.katmanlar = katmanlar
    sonuc.tablo_basliklari = ["Tür", "Ada no", "Fonksiyon", "Nüfus / kapasite (kişi)", "Alan (m²)",
                              "En yakın toplanma alanı / eşik (m)", "Kişi başı erişilebilir alan (m²/kişi)",
                              "Paylaşımlı yük / barınma yükü", "Durum / alan türü", "En yakın barınma alanı (m)"]
    sonuc.tablo = tablo
    top_alan = sum(t.alan_m2 for t in alanlar)
    top_kap = top_alan / m2
    agirlikli = sum(kisi_basi[i] * k.nufus for i, k in enumerate(konutlar)) / toplam if toplam > 0 else 0.0
    yuklu = sum(1 for j in range(len(aktif)) if kapasite[j] > 0 and paylasim[j] / kapasite[j] > 1.0 + 1e-9)
    turler = {}
    for t in alanlar:
        turler[t.alt] = turler.get(t.alt, 0) + 1
    tur_metni = ", ".join(f"{_AFET_TUR_ADLARI[a].lower()} {_s(n_)}" for a, n_ in turler.items())
    b_alan = sum(t.alan_m2 for t in barinmalar)
    b_top_kap = sum(b_kap)
    sonuc.ozet = [
        ("Afet toplanma alanı", f"{_s(len(alanlar))} ({tur_metni})" if alanlar else "yok (bulgu)"),
        ("Toplanma alanı toplamı", f"{_s(top_alan / 1e4, 2)} ha"),
        ("Yürüme eşiği (literatür, Ayarlar)", f"{_s(esik)} m"),
        ("Kişi başı ölçüt (literatür, Ayarlar)", f"{_s(m2, 1)} m²/kişi"),
        ("Erişen nüfus payı", _yuzde(erisen / toplam if toplam > 0 else 0.0)),
        ("Erişemeyen nüfus", _s(toplam - erisen)),
        ("Erişemeyen konut adası", f"{_s(yok)} / {_s(n)}"),
        ("Kişi başı erişilebilir toplanma alanı (nüfus ağırlıklı)", f"{_s(agirlikli, 1)} m²/kişi"),
        ("Ölçütün altında kalan nüfus payı (erişemeyen dahil)", _yuzde(yetersiz / toplam if toplam > 0 else 0.0)),
        ("Toplam kapasite (alan / kişi başı ölçüt)", f"{_s(top_kap)} kişi"),
        ("Kapasite / konut nüfusu", _s(top_kap / toplam if toplam > 0 else 0.0, 2)),
        ("Aşırı yüklü toplanma alanı (paylaşımlı yük > 1)", f"{_s(yuklu)} / {_s(len(aktif))}"),
        ("Barınma alanı (eşik literatür, Ayarlar)",
         f"{_s(len(barinmalar))} (≥ {_sade(barinma_ha)} ha)" if barinmalar else f"yok, ≥ {_sade(barinma_ha)} ha (bulgu)"),
        ("Barınma alanı toplamı", f"{_s(b_alan / 1e4, 2)} ha"),
        ("Barınma kapasitesi (alan / kişi başı ölçüt)", f"{_s(b_top_kap)} kişi ({_sade(bm2)} m²/kişi)"),
        ("Barınma kapasitesinin konut nüfusunu karşılama oranı", _yuzde(b_top_kap / toplam if toplam > 0 else 0.0)),
    ]
    if barinmalar:
        asiri = sum(1 for j in range(len(barinmalar)) if b_kap[j] > 0 and b_atanan[j] / b_kap[j] > 1.0 + 1e-9)
        sonuc.ozet += [
            ("Barınma alanına ağ mesafesi (nüfus ağırlıklı ortalama)",
             f"{_s(b_agirlik / b_nufus)} m" if b_nufus > 0 else "hesaplanamadı"),
            ("Barınma alanına ağ mesafesi (en büyük)", "hesaplanamadı" if b_en_buyuk is None else f"{_s(b_en_buyuk)} m"),
            (f"Barınma alanına {_s(bmes)} m'den uzak nüfus payı (benzetme)",
             _yuzde(b_uzak / toplam if toplam > 0 else 0.0)),
            ("Barınma alanına ağla erişemeyen nüfus", _s(b_erisemez)),
            ("Aşırı yüklü barınma alanı (en yakına atanan nüfus / kapasite > 1)",
             f"{_s(asiri)} / {_s(len(barinmalar))}"),
        ]
    if lojistik:
        sonuc.ozet.append(("Afet hizmet (lojistik) alanı, sayılmadı (bilgi)", _s(lojistik)))
    return sonuc


def _tek_sembol(tur: str, renk: str, kalinlik: float, a: int):
    from qgis.core import QgsSingleSymbolRenderer
    return QgsSingleSymbolRenderer(_sembol(tur, renk, kalinlik, a=a))


# ---------------------------------------------------------------------------
# merkezilik (Ağ sayfası 2. araç)
# ---------------------------------------------------------------------------
def _etiket_yaricap(r) -> str:
    return "n" if r is None else f"{int(round(r))}"


def _merkezilik(c: _Baglam) -> IrdelemeSonucu:
    import numpy as np
    from qgis.core import QgsGeometry, QgsPointXY

    from .ag_analiz import merkezilik

    sonuc = IrdelemeSonucu("merkezilik", _BASLIK["merkezilik"])
    ag = c.yaya
    olcek = c.olcek
    r_yerel = float(c.ayarlar.get("ag_yaricap_m") or 800.0)
    yaricaplar = [r_yerel]
    if ag.graf.num_nodes <= 3000:
        yaricaplar.append(None)
    else:
        sonuc.uyarilar.append(f"{ag.graf.num_nodes} düğümde bütün ağ (n) yarıçaplı aradalık çok uzun sürer: yalnız "
                              f"{_s(r_yerel)} m hesaplandı (Ağ sayfasındaki araçla bütün ağ ayrıca çalıştırılabilir).")
    sonuclar = []
    for ri, r in enumerate(yaricaplar):
        c.ilerle(0.1 + 0.8 * ri / len(yaricaplar))
        res = merkezilik(ag, r, iptal=(c.gb.isCanceled if c.gb is not None else None))
        c.kontrol()
        sonuclar.append((_etiket_yaricap(r), r, res))
        if res["ornek"]:
            sonuc.uyarilar.append(f"Aradalık {res['ornek']} eşit aralıklı kaynak düğümle örneklendi "
                                  f"({res['dugum']} düğüm): değerler yaklaşıktır.")
    uzunluk = np.asarray([float(np.hypot(*np.diff(p, axis=0).T).sum()) for p in ag.parcalar]) / olcek
    kolon = [("uzunluk_m", "d")]
    for lab, _r, _res in sonuclar:
        kolon += [(f"betw_{lab}", "d"), (f"betn_{lab}", "d"), (f"clo_{lab}", "d"), (f"str_{lab}", "d")]
    katman = _bellek_katmani("LineString", "Ağ merkeziliği (yaya ağı)", c.krs, kolon)
    satirlar = []
    for i, p in enumerate(ag.parcalar):
        nit = [round(float(uzunluk[i]), 2)]
        for _lab, _r, res in sonuclar:
            nit += [round(float(res["betweenness"][i]), 3), round(float(res["betw_norm"][i]), 4),
                    round(float(res["clo_mean"][i]), 6), round(float(res["str_mean"][i]), 4)]
        satirlar.append((QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in p]), nit))
    _doldur(katman, satirlar)
    stiller = []
    for lab, r, res in sonuclar:
        ad_r = "n" if r is None else f"{_s(r)} m"
        for ad, alan, anahtar in (("Aradalık", f"betn_{lab}", "betw_norm"), ("Yakınlık", f"clo_{lab}", "clo_mean")):
            araliklar = _nicel_araliklar([float(x) for x in res[anahtar]], 5, _SIRALI_RENKLER, 3, "", kalin=(0.5, 2.4))
            stiller.append((f"{ad} ({ad_r})", lambda k, alan=alan, ar=araliklar: _aralikli(k, alan, ar, "line")))
    _stiller(katman, stiller)
    sonuc.katmanlar = [katman]
    _lab0, r0, res0 = sonuclar[0]
    sira = np.argsort(-res0["betw_norm"], kind="stable")[:15]
    sonuc.tablo_basliklari = ["Aks parçası", "Uzunluk (m)", f"Aradalık ({_etiket_yaricap(r0)})",
                              "Aradalık (norm.)", "Yakınlık", "Doğrusallık"]
    sonuc.tablo = [[int(i), round(float(uzunluk[i]), 1), round(float(res0["betweenness"][i]), 1),
                    round(float(res0["betw_norm"][i]), 3), round(float(res0["clo_mean"][i]), 5),
                    round(float(res0["str_mean"][i]), 3)] for i in sira]
    toplam_km = float(uzunluk.sum()) / 1000.0
    sonuc.ozet = [("Yaya ağı", f"{_s(ag.graf.num_nodes)} düğüm, {_s(ag.graf.num_edges)} aks parçası, "
                               f"{_s(toplam_km, 1)} km (otoyol hariç)")]
    for _lab, r, res in sonuclar:
        ad_r = "bütün ağ" if r is None else f"{_s(r)} m"
        w = uzunluk if uzunluk.sum() > 0 else None
        sonuc.ozet.append((f"Ortalama yakınlık ({ad_r}, uzunluk ağırlıklı)",
                           _s(float(np.average(res["clo_mean"], weights=w)), 4)))
        en = int(np.argmax(res["betw_norm"]))
        sonuc.ozet.append((f"En yüksek aradalıklı aks ({ad_r})",
                           f"parça {en}, {_s(float(uzunluk[en]))} m, aradalık {_s(float(res['betweenness'][en]), 1)}"))
        sonuc.ozet.append((f"Aradalığı yüksek aks uzunluğu ({ad_r}, norm. >= 0,5)",
                           f"{_s(float(uzunluk[res['betw_norm'] >= 0.5].sum()) / 1000.0, 2)} km"))
    sonuc.uyarilar.append("Yaya merkeziliği: otoyol hariç, her yol iki yönlü yürünür; taşıt ağı için Ulaşım ağı "
                          "irdelemesindeki NAIN ve NACH kullanılır.")
    return sonuc


class _HizmetBaglami:
    """``_hizmet_katmanlari``nın istediği en az bağlam (yaya ağı, ölçek, KRS, yöntem): Plan Çiz donatı erişimi
    penceresi İrdeleme çalıştırmadan aynı katman kurucusunu kullanır."""

    def __init__(self, ag, olcek: float, krs, yontem: int, tampon_m: float, yoldan_tasma_m: float | None = None):
        self.ag, self.olcek, self.krs = ag, olcek, krs
        self._ayar = (int(yontem), float(tampon_m))
        self._tasma = _yoldan_tasma(yoldan_tasma_m)

    def yoldan_tasma(self) -> float:
        return self._tasma

    def hizmet_ayari(self) -> tuple:
        return self._ayar

    def kontrol(self) -> None:
        """İptal yok."""


def _cap_merkezi(t):
    """Etki çapı dairesinin merkezi: ön cephe bulucunun adaya verdiği tek noktalı (klasik) ön cephe; ada yola
    uzaksa ada içindeki nokta (pointOnSurface)."""
    from qgis.core import QgsPointXY
    if t.on_cephe is not None:
        return QgsPointXY(*t.on_cephe.nokta)
    return t.geom.pointOnSurface().asPoint()


def _cap_dairesi(t, yaricap_birim: float):
    """Ön cepheden ``yaricap_birim`` (katman birimi) yarıçaplı tam daire (64 parçalı çeyrek)."""
    from qgis.core import QgsGeometry
    return QgsGeometry.fromPointXY(_cap_merkezi(t)).buffer(yaricap_birim, 64)


PURUZSUZ_M = 10.0    # zarf yöntemlerinde poligon düzeltme: buffer(+x) sonra buffer(-x) (yer metresi)


@dataclass
class _HizmetSeti:
    katmanlar: list                                # [birleşik, donatı başına, etki çapı]
    birlesik: dict = field(default_factory=dict)   # bant (m) -> (kümülatif alan m², daire m², pedshed)
    pedshed: dict = field(default_factory=dict)    # tesis indisi -> (dış bant alanı m², daire m², pedshed)
    diskler: dict = field(default_factory=dict)    # bant (m) -> kümülatif disk (donatı poligonları dahil)
    en_dis: float = 0.0


def _puruzsuz(c: _Baglam, g, yontem: int):
    """Zarf yöntemlerinde keskin sivri uçları yuvarlar (içbükey zarf tırtıklıdır); yol tamponunda ve ağ ızgarasında (zaten düzgün kontur) dokunmaz."""
    if g is None or yontem in (0, 3):
        return g
    x = PURUZSUZ_M * c.olcek
    d = g.buffer(x, 8).buffer(-x, 8)
    return d if d is not None and not d.isEmpty() else g


def _hizmet_katmanlari(c: _Baglam, onek: str, anahtar: str, tesisler: list, bantlar_fn, cember_fn,
                       nufus_fn=None) -> _HizmetSeti:
    """Bir donatı kategorisi için üç hizmet alanı katmanı (yöntem Ayarlar'dan, İrdeleme varsayılanı ağ ızgarası).

    Her donatının başlangıcı yola bakan bütün cephesidir (``tesis.erisim``: cephe girişleri, çok kaynaklı);
    donatı poligonu kendi bandının içindedir (ArcGIS Pro hizmet alanı çözümlemesinde olduğu gibi).

    1. ``birleşik``: her donatının bant poligonları bant bant birleştirilir (çakışma yok), halka olarak (dış bant
       eksi iç bant), mesafe bandına göre boyalı, açık. İkinci adlı stil "Disk (kümülatif)": aynı bantlar iç
       bandı da örten diskler olarak çizilir.
    2. ``donatı başına``: donatı ve bant başına ayrı nesne; her konum ağ maliyetiyle en yakın donatıya verilir
       (bölünmüş, çakışmaz; birleşik alanı örter); ada no, pedshed oranı (bağımsız havza alanı / kuş uçuşu); gizli.
    3. ``etki çapı (daire)``: ön cephe bulucunun tek noktalı (klasik) ön cephesinden mevzuat yarıçapında tam
       daire (kuş uçuşu); gizli. Pedshed paydası da bu dairedir.

    ``bantlar_fn(t)``: donatının yürüme bantları (m, artan); ``cember_fn(t)``: etki yarıçapları (m)."""
    from qgis.core import QgsGeometry

    from .erisim import _RENKLER
    from .hizmet_alani import sure_dk
    yontem, tampon = c.hizmet_ayari()
    tasma = c.yoldan_tasma()
    ag, olcek = c.ag, c.olcek
    ad_kisa = next((a.split(" (")[0] for _e, k, a in _KATEGORILER() if k == anahtar),
                   "Afet toplanma alanı" if anahtar == "afet" else anahtar)
    renk = _RENKLER.get(anahtar, "#4B5563")
    per_k = _bellek_katmani("MultiPolygon", f"{onek}{ad_kisa} · hizmet alanı (donatı başına)", c.krs,
                            [("kategori", "s"), ("ada_no", "s"), ("fonksiyon", "s"), ("mesafe_m", "d"), ("sure_dk", "d"),
                             ("alan_ha", "d"), ("daire_ha", "d"), ("pedshed", "d"), ("durum", "s"),
                             ("hizmet_nufusu", "d"), ("tam_alan_ha", "d")])
    cember_k = _bellek_katmani("MultiPolygon", f"{onek}{ad_kisa} · MPYY etki çapı (daire)", c.krs,
                               [("kategori", "s"), ("ada_no", "s"), ("fonksiyon", "s"), ("yaricap_m", "d"),
                                ("alan_ha", "d")])
    per_sat, cember_sat = [], []
    bant_geom = {}     # bant -> [geometri]
    bant_tesis = {}    # bant -> [tesis indisi] (bant_geom ile aynı sırada)
    bant_daire = {}    # bant -> [donatı poligonunun kuş uçuşu tamponu]
    bant_hh = {}       # (tesis, bant) -> bağımsız HizmetAlani
    sonuc = _HizmetSeti([])
    for j, t in enumerate(tesisler):
        c.kontrol()
        if not t.erisim:
            continue
        bl = sorted(set(float(b) for b in bantlar_fn(t)))
        giris_xy = [g.nokta for g in (t.girisler or ([t.on_cephe] if t.on_cephe is not None else []))]
        merkez = _cap_merkezi(t)
        h = ag.hizmet_alani([t.erisim], bl, giris_xy, yontem, tampon, erisim_m=tasma, tesis_geom=[t.geom],
                            cap_merkezleri=[(merkez.x(), merkez.y())])
        for b in bl:
            hh = h[b]
            hh.geometri = _puruzsuz(c, hh.geometri, yontem)
            if hh.geometri is not None:
                hh.alan_m2 = float(hh.geometri.area()) / (olcek * olcek)
                hh.pedshed = hh.alan_m2 / hh.daire_m2 if hh.daire_m2 > 0 else 0.0
            bant_daire.setdefault(b, []).append(_cap_dairesi(t, b * olcek))   # pedshed paydası: etki çapı dairesi
            if hh.geometri is None:
                continue
            bant_geom.setdefault(b, []).append(hh.geometri)
            bant_tesis.setdefault(b, []).append(j)
            bant_hh[(j, b)] = hh
            if b == bl[-1]:
                sonuc.pedshed[j] = (hh.alan_m2, hh.daire_m2, hh.pedshed)
        for r in cember_fn(t):
            cember = _cap_dairesi(t, float(r) * olcek)
            cember_sat.append((cember, [anahtar, t.ada_no, t.fonksiyon, float(r), round(cember.area() / olcek ** 2 / 1e4, 3)]))
    bantlar = sorted(bant_geom)

    # birleşik: bant bant birleştir (kümülatif diskler), halkaya çevir (çakışma yok)
    birlesik_k = _bellek_katmani("MultiPolygon", f"{onek}{ad_kisa} · hizmet alanı (birleşik)", c.krs,
                                 [("kategori", "s"), ("mesafe_m", "d"), ("sure_dk", "d"), ("alan_ha", "d"),
                                  ("kumulatif_ha", "d"), ("daire_ha", "d"), ("pedshed", "d"), ("durum", "s"),
                                  ("tesis", "i")])
    sat, onceki = [], None
    for b in bantlar:
        kum = QgsGeometry.unaryUnion(bant_geom[b])
        if onceki is not None:
            kum = QgsGeometry.unaryUnion([kum, onceki])       # dış bant iç bandı da örter
        sonuc.diskler[b] = kum
        halka = kum if onceki is None else kum.difference(onceki)
        daire = QgsGeometry.unaryUnion(bant_daire[b])
        k_alan = float(kum.area()) / olcek ** 2
        d_alan = float(daire.area()) / olcek ** 2
        ped = k_alan / d_alan if d_alan > 0 else 0.0
        sonuc.birlesik[b] = (k_alan, d_alan, ped)
        if halka is not None and not halka.isEmpty():
            sat.append((halka, [anahtar, b, sure_dk(b), round(float(halka.area()) / olcek ** 2 / 1e4, 3),
                                round(k_alan / 1e4, 3), round(d_alan / 1e4, 3), round(ped, 3),
                                "İzole (<0.40)" if ped < 0.40 else "Erişilebilir (>=0.40)", len(bant_geom[b])]))
        onceki = kum
    _doldur(birlesik_k, sat)

    # donatı başına: her konum ağ maliyetiyle en yakın donatıya verilir (bölge ∩ birleşik alan; donatı poligonu kendi parçasında)
    bolge_onbellek = {}
    for b in bantlar:
        c.kontrol()
        js = tuple(bant_tesis[b])
        birlesik_b = QgsGeometry.unaryUnion(bant_geom[b])
        if len(js) > 1 and js not in bolge_onbellek:
            en_uzak = max(max(float(x) for x in bantlar_fn(tesisler[j])) for j in js)
            bolge_onbellek[js] = ag.bolgeler([tesisler[j].erisim for j in js], en_uzak, erisim_m=tasma)
        bolgeler = bolge_onbellek.get(js)
        ayak = {j: tesisler[j].geom for j in js}
        for k, j in enumerate(js):
            t, hh = tesisler[j], bant_hh[(j, b)]
            if bolgeler is None:
                parca = hh.geometri
            else:
                bolge = bolgeler.get(k)
                parca = birlesik_b.intersection(bolge) if bolge is not None else None
                digerleri = [g for jj, g in ayak.items() if jj != j]
                if parca is not None and not parca.isEmpty() and digerleri:
                    parca = parca.difference(QgsGeometry.unaryUnion(digerleri))
                parca = QgsGeometry.unaryUnion([g for g in (parca, ayak[j]) if g is not None and not g.isEmpty()])
            if parca is None or parca.isEmpty():
                continue
            alan = float(parca.area()) / olcek ** 2
            per_sat.append((parca, [anahtar, t.ada_no, t.fonksiyon, b, sure_dk(b), round(alan / 1e4, 3),
                                    round(hh.daire_m2 / 1e4, 3), round(hh.pedshed, 3), hh.durum,
                                    None if nufus_fn is None else nufus_fn(j), round(hh.alan_m2 / 1e4, 3)]))
    per_sat.sort(key=lambda s: -s[1][3])        # dış bant önce
    _doldur(per_k, per_sat)
    _doldur(cember_k, cember_sat)

    renkler = _bant_renkleri(renk, max(1, len(bantlar)))
    araliklar, alt = [], -1.0
    for b, r_ in zip(bantlar, renkler):
        araliklar.append((alt, b + 1e-9, r_, f"{_s(b)} m ({_s(sure_dk(b), 1)} dk)"))
        alt = b + 1e-9
    if araliklar:
        _stiller(birlesik_k, [("Halka (bant)", lambda k: _aralikli(k, "mesafe_m", araliklar, "fill", 0.15, 160)),
                              ("Disk (kümülatif)", lambda k: _disk_stili(k, araliklar, 175))])
        _aralikli(per_k, "mesafe_m", araliklar, "fill", 0.15, 90)
    from qgis.core import QgsFillSymbol, QgsSingleSymbolRenderer
    cember_k.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
        {"color": "0,0,0,0", "outline_color": _renk(renk), "outline_width": "0.5", "outline_width_unit": "MM",
         "outline_style": "dash"})))
    _gizle(per_k)
    _gizle(cember_k)
    sonuc.katmanlar = [birlesik_k, per_k, cember_k]
    sonuc.en_dis = bantlar[-1] if bantlar else 0.0
    return sonuc


#: "Disk (kümülatif)" stili: halka katmanının her nesnesi, kendi bandı ve içindeki bütün bantların birleşimi olarak çizilir.
_DISK_IFADESI = ("aggregate(layer:=@layer_id, aggregate:='collect', expression:=$geometry, "
                 "filter:=\"mesafe_m\" <= attribute(@parent, 'mesafe_m'))")


def _disk_stili(katman, araliklar: list, a: int = 175) -> None:
    """Halka bantlarını kümülatif disk olarak boyar: geometri üreteci iç halkaları da toplar, dış disk altta çizilir."""
    from qgis.core import (QgsFeatureRequest, QgsFillSymbol, QgsGeometryGeneratorSymbolLayer, QgsGraduatedSymbolRenderer,
                           QgsRendererRange)
    aralik = []
    for alt, ust, renk, etiket in (s[:4] for s in araliklar):
        gen = QgsGeometryGeneratorSymbolLayer.create({"geometryModifier": _DISK_IFADESI, "SymbolType": "Fill"})
        gen.setSubSymbol(_sembol("fill", renk, 0.15, a=a))
        aralik.append(QgsRendererRange(alt, ust, QgsFillSymbol([gen]), etiket))
    r = QgsGraduatedSymbolRenderer("mesafe_m", aralik)
    r.setOrderBy(QgsFeatureRequest.OrderBy([QgsFeatureRequest.OrderByClause("mesafe_m", False)]))
    r.setOrderByEnabled(True)
    katman.setRenderer(r)


def _KATEGORILER():
    from .erisim import KATEGORILER
    return KATEGORILER


# ---------------------------------------------------------------------------
# izokron (Ağ sayfası 4. araç: donatı kategorisi başına birleşik havza)
# ---------------------------------------------------------------------------
def _bant_renkleri(renk: str, n: int) -> list:
    """En yakın bant koyu, dış bantlar açık: ``renk``in beyaza karışımı."""
    r, g, b = int(renk[1:3], 16), int(renk[3:5], 16), int(renk[5:7], 16)
    out = []
    for i in range(n):
        t = 0.0 if n == 1 else 0.6 * i / (n - 1)
        out.append("#{:02X}{:02X}{:02X}".format(*(round(v + (255 - v) * t) for v in (r, g, b))))
    return out


def _bantlar(c: _Baglam) -> list:
    ham = c.ayarlar.get("izokron_bantlari_m") or (400.0, 800.0, 1200.0)
    try:
        out = sorted({float(x) for x in ham if float(x) > 0})
    except (TypeError, ValueError) as e:
        raise IrdelemeHatasi(f"İzokron bantları metre cinsinden pozitif sayılar olmalı: {ham!r}") from e
    if not out:
        raise IrdelemeHatasi("İzokron bantları metre cinsinden pozitif sayılar olmalı (ör. 400, 800, 1200).")
    return out


def _bant_etiketi(b: float) -> str:
    return f"{_s(b)} m"


def _on_cephe_katmani(c: _Baglam, gruplar: list):
    """Servis noktaları katmanı: ``gruplar`` [(tür, kategori adı, [ada])]; ada ``on_cephe`` taşır.

    Donatı adasının bütün cephe girişleri de yazılır (hesabın çok kaynaklı başlangıçları): ilki klasik ön cephe
    noktasıdır ("Donatı"), ötekiler "Donatı girişi"."""
    from qgis.core import QgsGeometry, QgsPointXY
    katman = _bellek_katmani("Point", "Ön cephe servis noktaları", c.krs,
                             [("tur", "s"), ("ada_no", "s"), ("kategori", "s"), ("yola_m", "d")])
    satirlar = []
    for tur, kategori, adalar in gruplar:
        for a in adalar:
            noktalar = [a.on_cephe] if a.on_cephe is not None else []
            if tur != "Konut":
                ilk = noktalar[0].nokta if noktalar else None
                noktalar += [g for g in (getattr(a, "girisler", None) or [])
                             if ilk is None or abs(g.nokta[0] - ilk[0]) + abs(g.nokta[1] - ilk[1]) > 1e-6]
            for i, g in enumerate(noktalar):
                satirlar.append((QgsGeometry.fromPointXY(QgsPointXY(*g.nokta)),
                                 [tur if i == 0 else f"{tur} girişi", a.ada_no, kategori, round(g.mesafe / c.olcek, 1)]))
    _doldur(katman, satirlar)
    _kategorili(katman, "tur", [("Konut", "#6B7280", "Konut adası servis noktası"),
                                ("Donatı", "#1F4E9C", "Donatı adası servis noktası (klasik ön cephe)"),
                                ("Donatı girişi", "#7FA7DA", "Donatı cephe girişi (20 m arayla)")], "marker")
    _gizle(katman)
    return katman


def _izokron(c: _Baglam) -> IrdelemeSonucu:
    from .erisim import _RENKLER, KATEGORILER
    from .hizmet_alani import sure_dk, yontem_adi

    sonuc = IrdelemeSonucu("izokron", _BASLIK["izokron"])
    konutlar = c.konutlar
    if not konutlar:
        raise IrdelemeHatasi("Planda nüfus taşıyan konut adası yok.")
    sonuc.uyarilar += list(c.bilanco.uyarilar) + c.bagli_olmayan_uyarisi()
    bantlar = _bantlar(c)
    yontem, tampon = c.hizmet_ayari()
    ag = c.ag
    hedefler = [k.erisim[0] if k.erisim else None for k in konutlar]
    toplam = sum(k.nufus for k in konutlar)
    katmanlar, tablo, ozet = [], [], []
    kullanilan = []
    for n, (_ek2, anahtar, ad) in enumerate(KATEGORILER):
        c.ilerle(0.1 + 0.85 * n / len(KATEGORILER))
        tesisler = [t for t in c.tesisler if t.kat == anahtar]
        aktif = [t for t in tesisler if t.erisim]
        if not tesisler:
            sonuc.uyarilar.append(f"{ad}: planda bu kategoride yerel donatı adası yok")
            continue
        if not aktif:
            sonuc.uyarilar.append(f"{ad}: donatı adalarının ön cephesi yola uzak, izokron çizilemedi")
            continue
        kullanilan.append((ad, aktif))
        hs = _hizmet_katmanlari(c, "İzokron · ", anahtar, aktif, lambda t: bantlar, lambda t: bantlar)
        m = ag.mesafeler([t.erisim for t in aktif], hedefler, bantlar[-1])
        en_yakin = m.min(axis=0)
        ped_donati = [v[2] for v in hs.pedshed.values()]
        nufus_pay, pedshed = [], []
        for esik in bantlar:
            ic = en_yakin <= esik * (1.0 + 1e-9)
            pay = sum(k.nufus for k, i in zip(konutlar, ic) if i) / toplam if toplam > 0 else 0.0
            nufus_pay.append(pay)
            alan, daire, ped = hs.birlesik.get(esik, (0.0, 0.0, 0.0))
            pedshed.append(ped)
            tablo.append([ad, _bant_etiketi(esik), sure_dk(esik), round(alan / 1e4, 2), round(daire / 1e4, 2),
                          round(ped, 3), ("İzole (<0.40)" if ped < 0.40 else "Erişilebilir (>=0.40)") if alan else
                          "Erişilen yol yok", round(100.0 * pay, 1), int(ic.sum()),
                          round(sum(ped_donati) / len(ped_donati), 3) if ped_donati else None])
        if katmanlar:
            for k_ in hs.katmanlar:
                _gizle(k_)
        katmanlar += hs.katmanlar
        etiket = " / ".join(_bant_etiketi(b) for b in bantlar)
        ozet.append((f"{ad}: erişen nüfus ({etiket})", " / ".join(_yuzde(p) for p in nufus_pay)))
        ozet.append((f"{ad}: pedshed, birleşik ({etiket})", " / ".join(_s(p, 2) for p in pedshed)))
        if ped_donati:
            ozet.append((f"{ad}: pedshed, donatı başına en dış bant (ort. / en düşük)",
                         f"{_s(sum(ped_donati) / len(ped_donati), 2)} / {_s(min(ped_donati), 2)}"))
    if not katmanlar:
        raise IrdelemeHatasi("Planda yerel donatı adası yok (eğitim, sağlık, açık-yeşil, ibadet, sosyal-kültürel).")
    katmanlar.append(_on_cephe_katmani(c, [("Konut", "Konut", konutlar)] + [("Donatı", ad, ts) for ad, ts in kullanilan]))
    sonuc.katmanlar = katmanlar
    sonuc.tablo_basliklari = ["Donatı", "Yürüme bandı", "Süre (dk)", "Hizmet alanı (ha)", "Daire alanı (ha)", "Pedshed",
                              "Durum", "Erişen nüfus (%)", "Erişen konut adası", "Pedshed (donatı ort.)"]
    sonuc.tablo = tablo
    sonuc.ozet = [("Yürüme bantları", " / ".join(f"{_bant_etiketi(b)} ({_s(sure_dk(b), 1)} dk)" for b in bantlar)),
                  ("Hizmet alanı yöntemi", yontem_adi(yontem) + (f", {_s(tampon)} m tampon" if yontem == 0 else ""))] + ozet
    sonuc.uyarilar.append("İzokron, donatı kategorisinin bütün adalarının birleşik (en yakın donatı) yürüme havzasıdır; "
                          "Ağ sayfası 4. İzokron aracıyla aynı yapıdır. Pedshed oranı 0,40 altı izole sayılır.")
    return sonuc


# ---------------------------------------------------------------------------
# OD matrisi (Ağ sayfası 3. araç: her konut adasından kategorinin en yakın donatısına)
# ---------------------------------------------------------------------------
# Güzergâh doğrusallığı (route directness; sapma = ağ mesafesi / kuş uçuşu): Hess, Moudon ve Matlick 1997
# "Neighborhood Pedestrian Environment" (yaya yolculuklarında doğrusallık oranı); Dill 2004 "Measuring network
# connectivity for bicycling and walking" (1,5 ve altı kabul edilebilir). Ağ sayfası OD aracının engel eşiği de
# 1,5'tir (alg_od_matrix.ENGEL_ESIGI; 1.26.2'ye kadar 1,35); İrdeleme'de Ayarlar'dan değiştirilir.
DOLAMBAC_ESIGI = 1.5
DOGRUDAN_ESIGI = 1.2
GUZERGAH_SINIFLARI = ("doğrudan", "kabul edilebilir", "dolambaçlı")


def guzergah_sinifi(sapma: float, dolambac_esigi: float = DOLAMBAC_ESIGI) -> str:
    """Sapma oranından güzergâh sınıfı: doğrudan (< 1,2), kabul edilebilir (1,2 ile eşik arası), dolambaçlı (eşik ve üstü).

    Eşik 1,2'nin altına ayarlanırsa doğrudan sınırı eşiğe iner (sınıflar çakışmaz)."""
    if sapma >= dolambac_esigi:
        return GUZERGAH_SINIFLARI[2]
    return GUZERGAH_SINIFLARI[0] if sapma < min(DOGRUDAN_ESIGI, dolambac_esigi) else GUZERGAH_SINIFLARI[1]


def _od(c: _Baglam) -> IrdelemeSonucu:
    import math as _m

    import numpy as np
    from qgis.core import QgsGeometry, QgsPointXY

    from .ag_analiz import od_hesapla
    from .erisim import _RENKLER, KATEGORILER, VARSAYIM_NOTU, mesafe_dayanagi, varsayim_mi, varsayim_uyarisi

    sonuc = IrdelemeSonucu("od", _BASLIK["od"])
    konutlar = c.konutlar
    if not konutlar:
        raise IrdelemeHatasi("Planda nüfus taşıyan konut adası yok.")
    sonuc.uyarilar += list(c.bilanco.uyarilar) + c.bagli_olmayan_uyarisi()
    ag = c.ag
    olcek = c.olcek
    orijinler = [k.erisim for k in konutlar]
    rota_k = _bellek_katmani("LineString", "OD rotaları (en yakın donatı)", c.krs,
                             [("konut_ada_no", "s"), ("donati_ada_no", "s"), ("kategori", "s"), ("kategori_adi", "s"),
                              ("net_m", "d"), ("kus_ucusu_m", "d"), ("sapma", "d"), ("esik_m", "d"), ("durum", "s"),
                              ("guzergah", "s"), ("engel", "i"), ("esik_dayanagi", "s")])
    istek_k = _bellek_katmani("LineString", "OD arzu hatları (kuş uçuşu)", c.krs,
                              [("konut_ada_no", "s"), ("donati_ada_no", "s"), ("kategori", "s"), ("kategori_adi", "s"),
                               ("net_m", "d"), ("kus_ucusu_m", "d"), ("sapma", "d"), ("guzergah", "s")])
    rotalar_ciz = bool(c.ayarlar.get("od_rotalar", True))
    istek_ciz = bool(c.ayarlar.get("od_arzu_hatlari", True))
    rota_satirlari, istek_satirlari, tablo = [], [], []
    kolon = [("ada_no", "s"), ("fonksiyon", "s"), ("nufus", "d")]
    for _e, a, _n in KATEGORILER:
        kolon += [(f"m_{a}", "d"), (f"o_{a}", "d")]
    kolon += [("en_uzak_oran", "d")]
    oranlar = [[None] * len(KATEGORILER) for _ in konutlar]
    mesafeler = [[None] * len(KATEGORILER) for _ in konutlar]
    ozet, kullanilan, cift = [], [], 0
    sinif_say = dict.fromkeys(GUZERGAH_SINIFLARI, 0)
    dolambac = float(c.ayarlar.get("guzergah_dolambac_esigi") or DOLAMBAC_ESIGI)
    if dolambac <= 1.0:
        raise IrdelemeHatasi(f"Güzergâh doğrusallığı eşiği 1'den büyük olmalı (sapma oranı >= 1): {dolambac:g}")
    toplam_n = sum(k.nufus for k in konutlar)
    for n, (_ek2, anahtar, ad) in enumerate(KATEGORILER):
        c.ilerle(0.1 + 0.8 * n / len(KATEGORILER))
        tesisler = [t for t in c.tesisler if t.kat == anahtar]
        if not tesisler:
            sonuc.uyarilar.append(f"{ad}: planda bu kategoride yerel donatı adası yok")
            continue
        aktif = [t for t in tesisler if t.erisim]
        if not aktif:
            sonuc.uyarilar.append(f"{ad}: donatı adalarının ön cephesi yola uzak, rota çizilemedi")
            continue
        kullanilan.append((ad, aktif))
        try:
            od = od_hesapla(ag, orijinler, [t.erisim for t in aktif], "en_yakin",
                            iptal=(c.gb.isCanceled if c.gb is not None else None))
        except InterruptedError as e:
            raise IrdelemeIptal("İrdeleme iptal edildi.") from e
        c.kontrol()
        mesafe = od["mesafe"]
        agir, agir_pay, erisen = 0.0, 0.0, 0.0
        for i, k in enumerate(konutlar):
            j = int(np.argmin(mesafe[i]))
            net = float(mesafe[i, j]) if _m.isfinite(float(mesafe[i, j])) else None
            if net is None:
                tablo.append([k.ada_no or "", k.fonksiyon, round(k.nufus), ad, None, None, None, None, None,
                              "Ulaşılamaz", None, mesafe_dayanagi(anahtar)])
                continue
            t = aktif[j]
            esik = c.esik(t.mesafe_anahtari)
            kus, hedef = min((_m.hypot(k.on_cephe.nokta[0] - g.nokta[0], k.on_cephe.nokta[1] - g.nokta[1]), g.nokta)
                             for g in (t.girisler or [t.on_cephe]))
            kus /= olcek
            sapma = net / max(kus, 1e-3)
            sinif = guzergah_sinifi(sapma, dolambac)
            engel = 1 if sinif == GUZERGAH_SINIFLARI[2] else 0
            durum = "Eşik içinde" if net <= esik * (1.0 + 1e-9) else "Eşik ötesi"
            mesafeler[i][n] = net
            oranlar[i][n] = net / esik
            cift += 1
            sinif_say[sinif] += 1
            agir += net * k.nufus
            agir_pay += k.nufus
            erisen += k.nufus if durum == "Eşik içinde" else 0.0
            dayanak = mesafe_dayanagi(t.mesafe_anahtari)
            tablo.append([k.ada_no or "", k.fonksiyon, round(k.nufus), ad, t.ada_no or f"#{t.anahtar[1]}", round(net, 1),
                          round(kus, 1), round(sapma, 2), esik, durum, sinif, dayanak])
            if istek_ciz:
                istek_satirlari.append((QgsGeometry.fromPolylineXY([QgsPointXY(*k.on_cephe.nokta), QgsPointXY(*hedef)]),
                                        [k.ada_no, t.ada_no, anahtar, ad, round(net, 1), round(kus, 1),
                                         round(sapma, 3), sinif]))
            cizgi = od["rotalar"].get((i, j)) if rotalar_ciz else None
            if cizgi is not None and len(cizgi) >= 2:
                rota_satirlari.append((QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in cizgi]),
                                       [k.ada_no, t.ada_no, anahtar, ad, round(net, 1), round(kus, 1), round(sapma, 3),
                                        esik, durum, sinif, engel, dayanak]))
        ozet.append((f"{ad}: en yakın donatıya ort. mesafe (nüfus ağırlıklı)",
                     f"{_s(agir / agir_pay)} m" if agir_pay > 0 else "-"))
        ozet.append((f"{ad}: eşik içinde erişen nüfus", _yuzde(erisen / toplam_n if toplam_n > 0 else 0.0)))
        if varsayim_mi(anahtar):
            ozet.append((f"{ad}: eşik", f"{_s(c.esik(anahtar))} m ({VARSAYIM_NOTU})"))
            sonuc.uyarilar.append(varsayim_uyarisi(ad, c.esik(anahtar)))
    if not kullanilan:
        raise IrdelemeHatasi("Planda yerel donatı adası yok (eğitim, sağlık, açık-yeşil, ibadet, sosyal-kültürel).")
    var_adlari = {ad for ad, _ts in kullanilan}
    _doldur(rota_k, rota_satirlari)
    kat_degerleri = [(a, _RENKLER.get(a, "#4B5563"), ad.split(" (")[0], 0.7)
                     for _e, a, ad in KATEGORILER if ad in var_adlari]
    guz_degerleri = [(GUZERGAH_SINIFLARI[0], "#3E9B4F", "Doğrudan (sapma < 1,2)", 0.7),
                     (GUZERGAH_SINIFLARI[1], "#F6D365", f"Kabul edilebilir (1,2 ile {_s(dolambac, 2)} arası)", 0.7),
                     (GUZERGAH_SINIFLARI[2], "#B42318", f"Dolambaçlı ({_s(dolambac, 2)} ve üstü)", 0.9)]
    _stiller(rota_k, [("Kategori", lambda k: _kategorili(k, "kategori", kat_degerleri, "line")),
                      ("Güzergâh sınıfı", lambda k: _kategorili(k, "guzergah", guz_degerleri, "line"))])
    konut_k = _bellek_katmani("MultiPolygon", "OD: konut adalarının en yakın donatı mesafesi", c.krs, kolon)
    satirlar = []
    for i, k in enumerate(konutlar):
        nit = [k.ada_no, k.fonksiyon, round(k.nufus, 1)]
        gecerli = []
        for n, (_e, _a, ad) in enumerate(KATEGORILER):
            var = ad in var_adlari
            m_, o_ = mesafeler[i][n], oranlar[i][n]
            nit += [None if m_ is None else round(m_, 1), (99.0 if var else None) if o_ is None else round(o_, 3)]
            if var:
                gecerli.append(99.0 if o_ is None else o_)
        nit.append(max(gecerli) if gecerli else None)
        satirlar.append((_geo(k.geom), nit))
    _doldur(konut_k, satirlar)
    araliklar = [(-1.0, 0.5, "#4C8CC9", "Eşiğin yarısı içinde"), (0.5, 1.0 + 1e-9, "#3E9B4F", "Eşik içinde"),
                 (1.0 + 1e-9, 98.0, "#E8743B", "Eşik ötesi"), (98.0, 1e9, "#B42318", "Ulaşılamaz")]
    stil = [("En uzak kategori", lambda k: _aralikli(k, "en_uzak_oran", araliklar, "fill", 0.2, 200))]
    for _e, a, ad in KATEGORILER:
        if ad in var_adlari:
            stil.append((_kisa_ad(ad.split(" (")[0], 40),
                         lambda k, a=a: _aralikli(k, f"o_{a}", araliklar, "fill", 0.2, 200)))
    _stiller(konut_k, stil)
    _etiketle(konut_k, "coalesce(\"ada_no\", '')")
    on_k = _on_cephe_katmani(c, [("Konut", "Konut", konutlar)] + [("Donatı", ad, ts) for ad, ts in kullanilan])
    _doldur(istek_k, istek_satirlari)
    _stiller(istek_k, [("Kategori", lambda k: _kategorili(k, "kategori", kat_degerleri, "line")),
                       ("Güzergâh sınıfı", lambda k: _kategorili(k, "guzergah", guz_degerleri, "line"))])
    sonuc.katmanlar = ([rota_k] if rotalar_ciz else []) + ([istek_k] if istek_ciz else []) + [konut_k, on_k]
    sonuc.tablo_basliklari = ["Ada no", "Fonksiyon", "Nüfus", "Donatı", "En yakın donatı adası", "Ağ mesafesi (m)",
                              "Kuş uçuşu (m)", "Sapma oranı", "Eşik (m)", "Durum", "Güzergâh", "Eşik dayanağı"]
    sonuc.tablo = tablo
    d0, d1, d2 = (sinif_say[a] for a in GUZERGAH_SINIFLARI)
    sonuc.ozet = [("OD çifti (konut x kategori)", _s(cift)),
                  (f"Doğrudan güzergâh (sapma < {_s(min(DOGRUDAN_ESIGI, dolambac), 2)})", _s(d0)),
                  (f"Kabul edilebilir güzergâh ({_s(min(DOGRUDAN_ESIGI, dolambac), 2)} ile {_s(dolambac, 2)} arası)", _s(d1)),
                  (f"Dolambaçlı güzergâh (sapma >= {_s(dolambac, 2)})", _s(d2))] + ozet
    sonuc.uyarilar.append("OD, Ağ sayfası 3. OD aracıyla aynı hesaptır: başlangıç ve hedef ön cephe servis noktalarıdır; "
                          "mesafe iki servis noktasının yola yürüyüşünü içerir. Eşik MPYY md. 12 (Ayarlar). Güzergâh sınıfı "
                          "sapma oranına (ağ mesafesi / kuş uçuşu) göredir; dolambaçlı eşiği Ayarlar'da (varsayılan 1,5; "
                          "Hess ve ark. 1997, Dill 2004).")
    return sonuc


# ---------------------------------------------------------------------------
# Çalıştırma
# ---------------------------------------------------------------------------
_ISLEVLER = {"ulasim": _ulasim, "merkezilik": _merkezilik, "yesil": _yesil, "sosyal": _sosyal, "e2sfca": _e2sfca,
             "izokron": _izokron, "od": _od, "konut": _konut, "birim_ek2": _birim_ek2, "yesil_kisibasi": _yesil_kisibasi,
             "okul_kapasite": _okul_kapasite, "ticaret": _ticaret, "afet": _afet,
             "ada_kunyesi": _ada_kunyesi}


def _ayarlari_birlestir(ayarlar: dict | None) -> dict:
    out = dict(VARSAYILAN_AYARLAR)
    out["e2sfca_esik_m"] = dict(VARSAYILAN_AYARLAR["e2sfca_esik_m"])
    ayarlar = dict(ayarlar or {})
    # 1.25 anahtarı: "afet_yesil_dahil" yeni anahtar verilmemişse onun yerine geçer (geriye uyum)
    eski = ayarlar.pop("afet_yesil_dahil", None)
    if eski is not None and "afet_yesil_toplanma" not in ayarlar:
        ayarlar["afet_yesil_toplanma"] = bool(eski)
    for k, v in ayarlar.items():
        if k == "e2sfca_esik_m" and isinstance(v, dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def _kos(c: _Baglam, kod: str, lo: float, hi: float) -> IrdelemeSonucu:
    if kod not in _ISLEVLER:
        raise IrdelemeHatasi(f"Bilinmeyen irdeleme: {kod!r}")
    c.aralik = (lo, hi)
    c.ilerle(0.0)
    c._ag_istendi = False
    t0 = time.perf_counter()
    try:
        sonuc = _ISLEVLER[kod](c)
    except ErisimHatasi as hata:
        raise IrdelemeHatasi(str(hata)) from hata
    except IrdelemeHatasi:
        raise
    except ValueError as hata:  # plan_bilancosu: ada katmanı yok vb.
        raise IrdelemeHatasi(str(hata)) from hata
    c.aralik = (lo, hi)
    c.ilerle(1.0)
    sonuc.sure_s = time.perf_counter() - t0
    _on_kontrol_ekle(c, sonuc)
    if c._ag_istendi and c.yol_agi_raporu:
        from .yol_agi_hazirla import onarim_ozeti
        duzeltme = onarim_ozeti(c.yol_agi_raporu)
        if duzeltme:
            sonuc.uyarilar.append("Yol ağı hesaptan önce hazırlandı (plan veritabanı değişmedi): " + duzeltme + ".")
    return _bitir(sonuc)


def _on_kontrol_ekle(c: _Baglam, sonuc: IrdelemeSonucu) -> None:
    """Bağlamın veri ön kontrolünü (bir kez hesaplanır) sonuca satır ve uyarı olarak ekler."""
    ok = c.on_kontrol()
    sonuc.on_kontrol = ok.satirlar()
    sonuc.uyarilar += ok.uyarilar()


def on_kontrol_calistir(project=None, ayarlar: dict | None = None, geri_bildirim=None):
    """Yalnız veri ön kontrolü (İrdeleme sayfasındaki düğme): ``on_kontrol.OnKontrol``. Hata: IrdelemeHatasi."""
    from qgis.core import QgsProject
    c = _Baglam(project or QgsProject.instance(), _ayarlari_birlestir(ayarlar), geri_bildirim)
    c.kontrol()
    c.hazirla()
    return c.on_kontrol()


def calistir(kod: str, project=None, ayarlar: dict | None = None, geri_bildirim=None) -> IrdelemeSonucu:
    """Tek irdelemeyi çalıştırır. Hata: IrdelemeHatasi (Türkçe ileti); iptal: IrdelemeIptal."""
    from qgis.core import QgsProject
    if kod not in _ISLEVLER:
        raise IrdelemeHatasi(f"Bilinmeyen irdeleme: {kod!r}")
    project = project or QgsProject.instance()
    c = _Baglam(project, _ayarlari_birlestir(ayarlar), geri_bildirim)
    c.kontrol()
    c.hazirla()
    c.on_kontrol()       # veri ön kontrolü hesabın başında (bir kez)
    return _kos(c, kod, 0.0, 100.0)


def tumunu_calistir(project=None, ayarlar: dict | None = None, geri_bildirim=None) -> list:
    """Bütün irdelemeleri sırayla çalıştırır (ortak ağ ve bilanço bir kez kurulur). Çalışamayan bir irdeleme
    (ör. planlama birimi yok) boş katmanlı sonuçta uyarı olarak bildirilir; iptal tümünü durdurur."""
    from qgis.core import QgsProject
    project = project or QgsProject.instance()
    c = _Baglam(project, _ayarlari_birlestir(ayarlar), geri_bildirim)
    c.kontrol()
    c.hazirla()
    ok = c.on_kontrol()  # veri ön kontrolü hesabın başında (bir kez, bütün sonuçlara)
    out = []
    n = len(IRDELEMELER)
    for i, (kod, baslik, _a, _g) in enumerate(IRDELEMELER):
        try:
            out.append(_kos(c, kod, 100.0 * i / n, 100.0 * (i + 1) / n))
        except IrdelemeHatasi as hata:
            out.append(IrdelemeSonucu(kod, baslik, uyarilar=[f"Çalıştırılamadı: {hata}"], on_kontrol=ok.satirlar()))
    return out


# ---------------------------------------------------------------------------
# Projeye ekleme ve Excel
# ---------------------------------------------------------------------------
def _yasiyor(katman) -> bool:
    """Katmanın C++ nesnesi silinmediyse (proje başka bir çalıştırmada kaldırmış olabilir) kimliği verir."""
    try:
        katman.id()
        return True
    except RuntimeError:
        return False


def projeye_ekle(sonuclar, grup_adi: str = GRUP_ADI, project=None) -> None:
    """Sonuç katmanlarını "İrdeleme" grubuna koyar; aynı analizin önceki katmanları kalkar (aynı sonuç iki kez
    eklenirse katmanlar yinelenmez). Birden çok sonuç eklenirse her analizin yalnız ilk katmanı açık, tek
    sonuçta gizli işaretliler dışındakiler açık gelir."""
    from qgis.core import QgsProject
    project = project or QgsProject.instance()
    sonuclar = [sonuclar] if isinstance(sonuclar, IrdelemeSonucu) else list(sonuclar)
    kok = project.layerTreeRoot()
    grup = kok.findGroup(grup_adi) or kok.insertGroup(0, grup_adi)
    kodlar = {s.kod for s in sonuclar}
    yeni = {k.id() for s in sonuclar for k in s.katmanlar if _yasiyor(k)}
    for dugum in list(grup.findLayers()):
        katman = dugum.layer()
        if katman is not None and katman.customProperty(OZELLIK) in kodlar and katman.id() not in yeni:
            project.removeMapLayer(katman.id())
    tek = len(sonuclar) == 1
    for s in reversed(sonuclar):
        for sira, katman in reversed(list(enumerate(s.katmanlar))):
            if not _yasiyor(katman):
                continue
            katman.setCustomProperty(OZELLIK, s.kod)
            if project.mapLayer(katman.id()) is None:
                project.addMapLayer(katman, False)
            dugum = grup.findLayer(katman)
            if dugum is None:
                dugum = grup.insertLayer(0, katman)
            dugum.setItemVisibilityChecked(bool((tek or sira == 0) and not katman.customProperty(GIZLI_OZELLIK)))


def excel_yaz(yol: str, sonuclar) -> str:
    """Her sonuç için bir sayfa ve "Özet" sayfası (Excel; openpyxl yoksa CSV: ``<yol>_ozet.csv`` ve her sonuç için
    ``<yol>_<kod>.csv``). Dönüş: yazılan dosya (CSV'de özet dosyası)."""
    from .on_kontrol import BASLIK as OK_BASLIK
    from .on_kontrol import ONEK as OK_ONEK
    sonuclar = [sonuclar] if isinstance(sonuclar, IrdelemeSonucu) else list(sonuclar)
    ozet_basliklari = ["İrdeleme", "Gösterge", "Değer"]
    ozet_satirlari = []
    # Veri ön kontrolü bir kez (ilk satırlar), sonuçların uyarılarında yinelenmez
    on_kontrol = next((s.on_kontrol for s in sonuclar if s.on_kontrol), [])
    ok_uyarilari = list(dict.fromkeys(u for s in sonuclar for u in s.uyarilar if u.startswith(OK_ONEK)))
    for g, d in on_kontrol:
        ozet_satirlari.append([OK_BASLIK, g, d])
    for u in ok_uyarilari:
        ozet_satirlari.append([OK_BASLIK, "Uyarı", u[len(OK_ONEK):]])
    for s in sonuclar:
        for g, d in s.ozet:
            ozet_satirlari.append([s.baslik, g, d])
        for u in s.uyarilar:
            if not u.startswith(OK_ONEK):
                ozet_satirlari.append([s.baslik, "Uyarı", u])
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError:
        import csv
        taban = yol[:-5] if yol.lower().endswith(".xlsx") else (yol[:-4] if yol.lower().endswith(".csv") else yol)

        def yaz(dosya, basliklar, satirlar):
            with open(dosya, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(basliklar)
                w.writerows(satirlar)
        ozet_yolu = taban + "_ozet.csv"
        yaz(ozet_yolu, ozet_basliklari, ozet_satirlari)
        if on_kontrol or ok_uyarilari:
            yaz(f"{taban}_on_kontrol.csv", ["Gösterge", "Değer"],
                [list(r) for r in on_kontrol] + [["Uyarı", u[len(OK_ONEK):]] for u in ok_uyarilari])
        for s in sonuclar:
            yaz(f"{taban}_{s.kod}.csv", s.tablo_basliklari, s.tablo)
        return ozet_yolu
    wb = Workbook()
    kalin = Font(bold=True)
    ws = wb.active
    ws.title = "Özet"
    ws.append(ozet_basliklari)
    for r in ozet_satirlari:
        ws.append(r)
    kullanilan = {"Özet"}
    sayfalar = [ws]
    if on_kontrol or ok_uyarilari:
        sayfa = wb.create_sheet(OK_BASLIK)
        kullanilan.add(OK_BASLIK)
        sayfa.append(["Gösterge", "Değer"])
        for r in on_kontrol:
            sayfa.append(list(r))
        for u in ok_uyarilari:
            sayfa.append(["Uyarı", u[len(OK_ONEK):]])
        sayfalar.append(sayfa)
    for s in sonuclar:
        ad = _kisa_ad(s.baslik) or s.kod
        n = 2
        while ad in kullanilan:
            ad = _kisa_ad(s.baslik, 28) + f" {n}"
            n += 1
        kullanilan.add(ad)
        sayfa = wb.create_sheet(ad)
        sayfa.append(s.tablo_basliklari)
        for r in s.tablo:
            sayfa.append(list(r))
        sayfalar.append(sayfa)
    for sayfa in sayfalar:
        for hucre in sayfa[1]:
            hucre.font = kalin
        sayfa.column_dimensions["A"].width = 40
        sayfa.column_dimensions["B"].width = 34
    if not yol.lower().endswith(".xlsx"):
        yol += ".xlsx"
    wb.save(yol)
    return yol


__all__ = ["IrdelemeHatasi", "IrdelemeIptal", "IrdelemeSonucu", "IRDELEMELER", "VARSAYILAN_AYARLAR", "plan_hazir_mi",
           "calistir", "tumunu_calistir", "on_kontrol_calistir", "projeye_ekle", "excel_yaz", "agirlik", "e2sfca", "E2SFCASonucu",
           "AZALMA_YONTEMLERI"]
