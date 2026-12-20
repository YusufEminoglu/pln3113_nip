# -*- coding: utf-8 -*-
"""Donatı erişim denetimi: konut adalarından donatılara yol ağı üzerinden yaya erişimi.

Yürünebilir ağ, Yolorta akslarıdır; erişme kontrollü karayolu (otoyol) yürünmez. Akslar kesişimlerde
düğümlenir ve QGIS ağ grafiğine (qgis.analysis, düzlem metre) çevrilir. Hesap çevrimdışıdır.

- Donatı adası: Ek-2 kategorisi (ek2_kiyas.esle) eğitim, sağlık, açık-yeşil, ibadet ya da
  sosyal-kültürel olan ve yerel donatı sayılan ada (plan_bilancosu.yerel_donati_mi: mesire, rekreasyon,
  millet bahçesi gibi kent ölçekli kullanımlar dışarıda). Kavşak adaları (PASİF YEŞİL ALAN) donatı değildir.
- Başlangıç ve hedef noktası: konut ve donatı adalarının hepsi Ağ sayfasındaki "ön cephe servis noktası" ile
  aynı işlevden (core/on_cephe.py) alınır: ada başına tek nokta, yola en yakın dış kenarın orta noktası.
  Ağ mesafesine iki uçta da bu noktanın yola yürüyüşü eklenir; ön cephesi yola 100 m'den uzak ada ağ dışıdır.
- Konut adası ve nüfusu plan bilançosundandır (plan_bilancosu: brüt yapı alanı x yoğunluk); nüfus servis
  noktasında toplanır (bölünmez, çift sayılmaz).
- Konut adası, kategorinin bir donatısına ağ mesafesi o donatının erişim mesafesi içindeyse erişir.
  Erişim payı: erişen konut adalarının alanının ve nüfusunun toplama oranı.
- Sunum endeksi iki adımlı yüzen etki alanıdır (2SFCA; Luo ve Wang 2003): her donatı j için
  R_j = S_j / sum(P_i, d_ij <= d_j) (S: donatı adası alanı m², P: ada nüfusu), her konut adası için
  A_i = sum(R_j, d_ij <= d_j); endeks = A_i / Ek-2 standardı (m²/kişi). 1 = standart erişim mesafesi
  içinde karşılanıyor. Standardın nüfus grubu ilçe projeksiyon nüfusundan seçilir (EK-2 Açıklama 1, karar
  K4: NİP & DOP, Ek-2 Kıyas ve plan bilançosuyla aynı girdi); girilmemişse planın üst nüfusundan, uyarıyla.
- Erişim alanı: Ağ sayfası "4. İzokron" aracının hizmet alanıdır (core/hizmet_alani.py): erişim mesafesi
  içinde kalan yol parçaları mesafenin bittiği noktada kırpılır, yönteme göre (varsayılan yol tamponu, 35 m)
  poligona çevrilir. İrdeleme sayfası aynı işlevleri kullanır; iki yer aynı sonucu verir.

Erişim mesafelerinin varsayılanları ve kaynakları ``MESAFELER`` tablosundadır; planlamacı QgsSettings
``pln3113_nip/erisim/<anahtar>`` ile ya da ``erisim_hesapla(mesafeler=...)`` ile değiştirir.
"""
from __future__ import annotations

import heapq
import math
import time
from dataclasses import dataclass, field

from .kural_kopyasi import cpp_kopya

AYAR_KOKU = "pln3113_nip/erisim"
OTOYOL = "ErismeKontrolluKarayoluOtoyol"
ERISIM_ADIMI = 40.0       # m: Ağ sayfası araçlarında poligon donatı sınırında erişim noktaları aralığı
EN_COK_ERISIM = 64        # bir donatı adasında en çok erişim noktası (köşeler dahil)
NUFUS_KIPLERI = ("ust", "alt", "orta")
GRUP_ADI = "Donatı erişimi"
HIZMET_YONTEMI_ANAHTARI = f"{AYAR_KOKU}/hizmet_yontemi"
HIZMET_TAMPONU_ANAHTARI = f"{AYAR_KOKU}/hizmet_tamponu_m"
YOLDAN_TASMA_ANAHTARI = f"{AYAR_KOKU}/yoldan_tasma_m"
VARSAYILAN_HIZMET_YONTEMI = 3   # ağ ızgarası (Valhalla): İrdeleme varsayılanıyla aynı (0 yol tamponu, 1 içbükey, 2 dışbükey zarf)

# Ek-2 kategorisi -> (erişim kategorisi anahtarı, görünen ad)
KATEGORILER = (
    ("EGITIM", "egitim", "Eğitim tesisi"),
    ("SAGLIK", "saglik", "Sağlık tesisi"),
    ("YESIL_ALAN", "acik_yesil", "Açık-yeşil alan (park, çocuk bahçesi)"),
    ("IBADET", "ibadet", "İbadet yeri"),
    ("SOSYAL_KULTUREL", "sosyal_kulturel", "Sosyal-kültürel tesis"),
)

_MPYY12 = ("Mekânsal Planlar Yapım Yönetmeliği (RG 14.06.2014/29030) md. 12: imar planlarında yaya "
           "olarak ulaşılması gereken hizmet etki alanı (\"takriben\")")
# Anahtar -> (varsayılan m, kaynak, öneri mi). Öneri: mevzuatta değer yok, planlama uygulamasından seçildi.
MESAFELER = {
    "egitim": (500.0, _MPYY12 + " 2. fıkra: anaokulu ve ilkokul 500 m. NİP'te alt türü belirtilmemiş "
               "eğitim alanı en kısa kademeyle (ilkokul) denetlenir.", False),
    "egitim_ortaokul": (1000.0, _MPYY12 + " 2. fıkra: ortaokul 1.000 m.", False),
    "egitim_lise": (2500.0, _MPYY12 + " 2. fıkra: lise 2.500 m.", False),
    "saglik": (500.0, _MPYY12 + " 2. fıkra: aile sağlık merkezi 500 m (NİP sağlık alanı ASM kademesiyle "
               "denetlenir; hastane için mevzuatta mesafe yok).", False),
    "acik_yesil": (500.0, _MPYY12 + " 2. fıkra: çocuk bahçesi, oyun alanı, açık semt spor alanı 500 m; "
                   "park için aynı değer İBB Yeşil Alan Yönetim Sistemi Strateji Belgesi (2026) "
                   "erişim ölçütünde de kullanılır.", False),
    "ibadet": (400.0, _MPYY12 + " 3. fıkra: orta (semt) cami 400 m; alt türü belirtilmemiş ibadet alanı "
               "semt ölçeğiyle denetlenir.", False),
    "ibadet_kucuk": (250.0, _MPYY12 + " 3. fıkra: küçük cami 250 m (mescit 150 m ayrıca belirtilmiştir).", False),
    "sosyal_kulturel": (1000.0, "VARSAYIM (ÖNERİ): mevzuatta sosyal ve kültürel tesis için yürüme mesafesi yok "
                        "(MPYY md. 12 yalnız kreşi 500 m sayar). 1.000 m, ilçe plan açıklama raporlarında "
                        "sosyal-kültürel tesisler için kullanılan 500 / 1.000 / 2.500 m kademelerinin "
                        "orta (semt) değeridir; planlamacı değiştirmelidir.", True),
}
KAYNAKLAR = (
    "Mekânsal Planlar Yapım Yönetmeliği, RG 14.06.2014 sayı 29030, md. 12 (Yürüme mesafeleri), "
    "https://www.mevzuat.gov.tr/MevzuatMetin/yonetmelik/7.5.19788.pdf",
    "İBB, İstanbul Yeşil Alan Yönetim Sistemi Strateji Belgesi (park, çocuk bahçesi, oyun alanı 500 m), "
    "https://uploads.ibb.istanbul/uploads/YAYSIS_STRATEJI_BELGESI_RAPORU_FINAL_rev00_19_01_26_69e83d5f66.pdf",
    "Luo, W., Wang, F. (2003). Measures of spatial accessibility to health care in a GIS environment: "
    "synthesis and a case study in the Chicago region. Environment and Planning B 30(6), 865-884 (2SFCA).",
)


#: Mevzuatta değeri olmayan (``MESAFELER``de öneri işaretli) mesafeyi kullanan her çıktıya eklenen işaret.
VARSAYIM_NOTU = "mevzuatta mesafe yok; varsayım (Ayarlar'dan değişir)"
MPYY_DAYANAGI = "MPYY md. 12"


def varsayim_mi(anahtar: str) -> bool:
    """Mesafe mevzuattan değil, planlama uygulamasından seçilmiş bir varsayım mı (``MESAFELER`` üçüncü öğesi)?"""
    v = MESAFELER.get(anahtar)
    return bool(v and v[2])


def mesafe_dayanagi(anahtar: str) -> str:
    """Tablo ve Excel sütunu: "MPYY md. 12" ya da "Varsayım: mevzuatta mesafe yok ..."."""
    return "Varsayım: " + VARSAYIM_NOTU if varsayim_mi(anahtar) else MPYY_DAYANAGI


def varsayim_uyarisi(ad: str, mesafe_m: float) -> str:
    """Varsayım mesafesiyle denetlenen kategorinin özet ve uyarı metni."""
    m = f"{mesafe_m:,.0f}".replace(",", ".")
    return f"{ad}: erişim mesafesi {m} m, {VARSAYIM_NOTU}."


class ErisimHatasi(ValueError):
    """Erişim hesaplanamıyor (yol ağı yok, ada katmanı yok, KRS metrik değil)."""


# ---------------------------------------------------------------------------
# Mesafeler
# ---------------------------------------------------------------------------
def varsayilan_mesafeler() -> dict:
    return {k: v[0] for k, v in MESAFELER.items()}


def mesafeleri_oku(ayarlar=None) -> dict:
    """QgsSettings ``pln3113_nip/erisim/<anahtar>`` değerleri; geçersiz ya da boşsa varsayılan."""
    if ayarlar is None:
        from qgis.core import QgsSettings
        ayarlar = QgsSettings()
    out = varsayilan_mesafeler()
    for k in out:
        v = ayarlar.value(f"{AYAR_KOKU}/{k}", None)
        try:
            d = float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            d = None
        if d is not None and d > 0:
            out[k] = d
    return out


def mesafeleri_yaz(mesafeler: dict, ayarlar=None) -> None:
    if ayarlar is None:
        from qgis.core import QgsSettings
        ayarlar = QgsSettings()
    for k, v in mesafeler.items():
        if k in MESAFELER:
            ayarlar.setValue(f"{AYAR_KOKU}/{k}", float(v))


def hizmet_ayari_oku(ayarlar=None) -> tuple:
    """(yöntem, tampon m): erişim alanı poligonu yöntemi (0 yol tamponu, 1 içbükey, 2 dışbükey zarf, 3 ağ ızgarası) ve
    yol tamponu genişliği; QgsSettings'te saklıdır, geçersiz ya da boşsa İrdeleme varsayılanı (ağ ızgarası, 35 m)."""
    from .hizmet_alani import TAMPON_M
    if ayarlar is None:
        from qgis.core import QgsSettings
        ayarlar = QgsSettings()
    try:
        yontem = int(ayarlar.value(HIZMET_YONTEMI_ANAHTARI, VARSAYILAN_HIZMET_YONTEMI))
    except (TypeError, ValueError):
        yontem = VARSAYILAN_HIZMET_YONTEMI
    if yontem not in (0, 1, 2, 3):
        yontem = VARSAYILAN_HIZMET_YONTEMI
    try:
        tampon = float(ayarlar.value(HIZMET_TAMPONU_ANAHTARI, TAMPON_M))
    except (TypeError, ValueError):
        tampon = TAMPON_M
    return yontem, (tampon if tampon > 0 else TAMPON_M)


def hizmet_ayari_yaz(yontem: int, tampon_m: float, ayarlar=None) -> None:
    if ayarlar is None:
        from qgis.core import QgsSettings
        ayarlar = QgsSettings()
    ayarlar.setValue(HIZMET_YONTEMI_ANAHTARI, int(yontem))
    ayarlar.setValue(HIZMET_TAMPONU_ANAHTARI, float(tampon_m))


def yoldan_tasma_oku(ayarlar=None) -> float:
    """Ağ ızgarasında yoldan taşma payı (m): QgsSettings'te saklıdır; geçersiz ya da aralık dışıysa 50 m (5 ile 300 arası)."""
    from .hizmet_alani import ERISIM_M
    if ayarlar is None:
        from qgis.core import QgsSettings
        ayarlar = QgsSettings()
    try:
        v = float(ayarlar.value(YOLDAN_TASMA_ANAHTARI, ERISIM_M))
    except (TypeError, ValueError):
        return ERISIM_M
    return v if 5.0 <= v <= 300.0 else ERISIM_M


def yoldan_tasma_yaz(tasma_m: float, ayarlar=None) -> None:
    if ayarlar is None:
        from qgis.core import QgsSettings
        ayarlar = QgsSettings()
    ayarlar.setValue(YOLDAN_TASMA_ANAHTARI, float(tasma_m))


def tesis_mesafe_anahtari(kategori: str, alt: str | None) -> str:
    """Ek-2 kategorisi ve alt kullanımından erişim mesafesi anahtarı."""
    anahtar = next(a for k, a, _ad in KATEGORILER if k == kategori)
    if kategori == "EGITIM" and alt:
        if alt == "Ortaokul":
            return "egitim_ortaokul"
        if "lise" in alt.lower():
            return "egitim_lise"
    if kategori == "IBADET" and alt == "Küçük ibadet yeri":
        return "ibadet_kucuk"
    return anahtar


# ---------------------------------------------------------------------------
# Sonuç
# ---------------------------------------------------------------------------
@dataclass
class KonutErisimi:
    anahtar: tuple                 # (katman kimliği, fid), plan_bilancosu ile aynı
    fonksiyon: str
    ada_no: str | None
    alan_m2: float
    nufus: float
    geometri: object = None
    kapi_m: float = math.inf       # ön cephe servis noktasından yola yürüme (m); ağ dışıysa inf
    on_cephe: object = None        # core.on_cephe.OnCephe
    erisim: list = field(default_factory=list)
    mesafe: dict = field(default_factory=dict)   # kategori anahtarı -> en yakın donatıya m ya da None
    erisir: dict = field(default_factory=dict)   # kategori anahtarı -> bool
    endeks: dict = field(default_factory=dict)   # kategori anahtarı -> 2SFCA endeksi


@dataclass
class KategoriSonucu:
    anahtar: str
    ad: str
    ek2: str
    mesafe_m: float                # kategorinin varsayılan (alt türü belirsiz) mesafesi
    standart_m2_kisi: float
    tesis_sayisi: int = 0
    tesis_m2: float = 0.0
    erisilen_konut_m2: float = 0.0
    erisilen_nufus: float = 0.0
    alan_payi: float = 0.0
    nufus_payi: float = 0.0
    endeks_ortalama: float = 0.0   # nüfus ağırlıklı
    endeks_en_dusuk: float = 0.0
    endeks_medyan: float = 0.0
    endeks_en_yuksek: float = 0.0
    erisilemeyen: list = field(default_factory=list)   # erişemeyen konut adalarının anahtarları


@dataclass
class ErisimSonucu:
    kategoriler: list = field(default_factory=list)
    adalar: list = field(default_factory=list)
    nufus_kipi: str = "ust"
    toplam_nufus: float = 0.0
    toplam_konut_m2: float = 0.0
    mesafeler: dict = field(default_factory=dict)
    krs: object = None
    dugum: int = 0
    kenar: int = 0
    sure_s: float = 0.0            # toplam (bilanço dahil)
    bilanco_s: float = 0.0         # bunun plan_bilancosu() payı (hazır bilanço verildiyse 0)
    uyarilar: list = field(default_factory=list)
    grup_nufusu: float = 0.0       # Ek-2 nüfus grubunu seçen nüfus (ilçe projeksiyon nüfusu, K4)
    grup_etiketi: str = ""         # Ek-2 nüfus grubu, ör. "75.001-150.000"
    # Hizmet alanı katmanları için: yaya ağı, donatı adaları (kategori anahtarı -> sözlükler), ölçek ve yöntem
    ag: object = None
    tesisler: dict = field(default_factory=dict)
    olcek: float = 1.0
    hizmet_yontemi: int = VARSAYILAN_HIZMET_YONTEMI
    tampon_m: float = 35.0
    yoldan_tasma_m: float = 50.0

    def kategori(self, anahtar: str):
        return next((k for k in self.kategoriler if k.anahtar == anahtar), None)


# ---------------------------------------------------------------------------
# Ağ
# ---------------------------------------------------------------------------
def _metrik_mi(crs) -> bool:
    from qgis.core import Qgis, QgsUnitTypes
    if not crs.isValid() or crs.isGeographic():
        return False
    metre = Qgis.DistanceUnit.Meters if hasattr(Qgis, "DistanceUnit") else QgsUnitTypes.DistanceUnit.DistanceMeters
    return crs.mapUnits() == metre


def _yer_metresi_olcegi(crs, kapsam, project=None) -> float:
    """Bir yer metresinin katman birimi karşılığı; ölçülemezse 1 (metre KRS'de 1)."""
    from qgis.core import QgsProcessingException

    from .planx_engine.planx_base import layer_units_per_metre
    baglam = project.transformContext() if project is not None else None
    try:
        return float(layer_units_per_metre(crs, kapsam, baglam))
    except QgsProcessingException:  # boş kapsam (henüz yol yok) gibi durumlar: ölçek 1
        return 1.0


def _istek(katman, adlar=None):
    """Hesaplanan Kontrol alanı (pahalı ifade) okunmasın: yalnız gereken alanlar."""
    from qgis.core import QgsFeatureRequest
    alanlar = katman.fields()
    if adlar is None:
        secili = [i for i in range(alanlar.count()) if alanlar.at(i).name() != "Kontrol"]
    else:
        secili = [alanlar.indexOf(a) for a in adlar if alanlar.indexOf(a) >= 0]
    return QgsFeatureRequest().setSubsetOfAttributes(secili)


def _yol_tipi(f) -> str:
    from .plan_araclari import _bos
    alanlar = f.fields()
    i = alanlar.indexOf("YolTip")
    if i >= 0 and not _bos(f.attribute(i)):
        return str(f.attribute(i))
    i = alanlar.indexOf("fonksiyon")
    if i >= 0 and not _bos(f.attribute(i)) and "OTOYOL" in str(f.attribute(i)).upper():
        return OTOYOL
    return ""


def yurunebilir_akslar(yolorta, project=None, rapor: dict | None = None) -> list:
    """Otoyol dışındaki Yolorta aksları, tek parçalı çizgiler. Akslar "plan yol ağını hazırla" adımından
    geçer (yol_agi_hazirla; İrdeleme sayfasıyla aynı ağ): eğriler düzleşir, çok parçalılar ayrılır, sıfır
    uzunluklu ve kopya çizgiler atılır, açık uçlar birleşir. ``rapor`` verilirse adımın raporu yazılır."""
    from qgis.core import QgsGeometry, QgsPointXY

    from . import yol_agi_hazirla as yah
    try:
        parcalar, r, _krs, _olcek = yah._yol_agi_parcalari(project, yolorta, otoyol_haric=True)
    except yah.YolAgiHatasi as hata:
        raise ErisimHatasi(str(hata)) from hata
    if rapor is not None:
        rapor.update(r)
    return [QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in p.koord]) for p in parcalar]


def _her_iki_yon():
    from qgis.analysis import QgsVectorLayerDirector
    grup = getattr(QgsVectorLayerDirector, "Direction", None)
    if grup is not None and hasattr(grup, "DirectionBoth"):
        return grup.DirectionBoth
    return QgsVectorLayerDirector.Direction.DirectionBoth


class YayaAgi:
    """Düğümlenmiş yaya ağı ve ona bağlanan noktalar (QgsGraphBuilder).

    ``olcek``: bir yer metresinin katman birimi karşılığı (planx_base.layer_units_per_metre). Graf
    katman biriminde ölçer; kenar maliyetleri ve bağlanma mesafeleri metreye çevrilir, böylece
    EPSG:3857 gibi ölçekli bir KRS'de de mesafeler (500 m eşiği) yer metresidir (v1.15)."""

    def __init__(self, akslar: list, crs, noktalar: list, olcek: float = 1.0):
        from qgis.analysis import QgsGraphBuilder, QgsNetworkDistanceStrategy, QgsVectorLayerDirector
        from qgis.core import QgsFeature, QgsGeometry, QgsVectorLayer
        if not akslar:
            raise ErisimHatasi("Yürünebilir yol aksı yok: önce Yolorta akslarını çizin (otoyol yürünmez).")
        dugumlu = QgsGeometry.unaryUnion(akslar)
        bellek = QgsVectorLayer(f"LineString?crs={crs.authid()}", "yaya_agi", "memory")
        nesneler = []
        parcalar = dugumlu.asGeometryCollection() if dugumlu.isMultipart() else [dugumlu]
        for p in parcalar:
            for cizgi in (p.asMultiPolyline() if p.isMultipart() else [p.asPolyline()]):
                if len(cizgi) >= 2:
                    f = QgsFeature()
                    f.setGeometry(QgsGeometry.fromPolylineXY(cizgi))
                    nesneler.append(f)
        if not nesneler:
            raise ErisimHatasi("Yürünebilir yol aksı yok: önce Yolorta akslarını çizin (otoyol yürünmez).")
        bellek.dataProvider().addFeatures(nesneler)
        yonlendirici = QgsVectorLayerDirector(bellek, -1, "", "", "", _her_iki_yon())
        yonlendirici.addStrategy(QgsNetworkDistanceStrategy())
        kurucu = QgsGraphBuilder(crs, False, 0.01, "NONE")
        self.noktalar = list(noktalar)
        self.baglanan = list(yonlendirici.makeGraph(kurucu, self.noktalar))
        self.graf = kurucu.graph()
        self.olcek = float(olcek) if olcek and olcek > 0 else 1.0
        g = self.graf
        self.xy = [g.vertex(i).point() for i in range(g.vertexCount())]
        self.komsu = [[] for _ in range(g.vertexCount())]
        for e in range(g.edgeCount()):
            kenar = g.edge(e)
            self.komsu[kenar.fromVertex()].append((kenar.toVertex(), float(kenar.cost(0)) / self.olcek))
        self._onbellek = {}

    @property
    def kenar_sayisi(self) -> int:
        return sum(len(k) for k in self.komsu) // 2

    def dugum(self, i: int) -> tuple:
        """i. noktanın (düğümü, aksa uzaklığı); bağlanamadıysa (-1, inf)."""
        if i in self._onbellek:
            return self._onbellek[i]
        p = self.baglanan[i] if i < len(self.baglanan) else None
        v = self.graf.findVertex(p) if p is not None else -1
        out = (v, self.noktalar[i].distance(p) / self.olcek if v >= 0 else math.inf)
        self._onbellek[i] = out
        return out

    def dijkstra(self, kaynaklar: dict, sinir: float) -> dict:
        """Kaynaklardan (düğüm -> başlangıç maliyeti) ``sinir`` m içindeki düğümlere en kısa yürüme."""
        mesafe = {}
        yigin = [(c, v) for v, c in kaynaklar.items() if c <= sinir]
        heapq.heapify(yigin)
        while yigin:
            d, v = heapq.heappop(yigin)
            if v in mesafe:
                continue
            mesafe[v] = d
            for w, c in self.komsu[v]:
                nd = d + c
                if nd <= sinir and w not in mesafe:
                    heapq.heappush(yigin, (nd, w))
        return mesafe

    def erisilen_parcalar(self, mesafe: dict, sinir: float) -> list:
        """Kaynaklardan ``sinir`` m içindeki yol parçaları (tam kenarlar ve kenar uçları)."""
        from qgis.core import QgsGeometry
        out, gorulen = [], set()
        for v, dv in mesafe.items():
            for w, uzunluk in self.komsu[v]:
                k = (min(v, w), max(v, w))
                if k in gorulen or uzunluk <= 0:
                    continue
                gorulen.add(k)
                dw = mesafe.get(w)
                a, b = self.xy[v], self.xy[w]
                if dv + uzunluk <= sinir + 1e-6 or (dw is not None and dw + uzunluk <= sinir + 1e-6):
                    out.append(QgsGeometry.fromPolylineXY([a, b]))
                    continue
                ra = min(1.0, max(0.0, (sinir - dv) / uzunluk))
                if ra > 0:
                    out.append(QgsGeometry.fromPolylineXY([a, _ara(a, b, ra)]))
                if dw is not None:
                    rb = min(1.0, max(0.0, (sinir - dw) / uzunluk))
                    if rb > 0:
                        out.append(QgsGeometry.fromPolylineXY([b, _ara(b, a, rb)]))
        return out


def _ara(a, b, t):
    from qgis.core import QgsPointXY
    return QgsPointXY(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)


def sinir_noktalari(geom, adim: float = ERISIM_ADIMI) -> list:
    """Ada sınırının köşeleri ve ``adim`` aralıklı noktaları (en çok ``EN_COK_ERISIM``).

    ``adim`` katman birimindedir (varsayılan ``ERISIM_ADIMI`` m; ölçekli KRS'de çağıran çevirir)."""
    from qgis.core import QgsGeometry, QgsPointXY
    sinir = QgsGeometry(geom.constGet().boundary()) if geom.constGet() is not None else QgsGeometry()
    if sinir.isEmpty() or sinir.length() <= 0:
        return [geom.pointOnSurface().asPoint()]
    koseler = [QgsPointXY(v.x(), v.y()) for v in sinir.vertices()]
    uzunluk = sinir.length()
    n = max(4, int(uzunluk / max(adim, 1e-9)))
    araliklar = [sinir.interpolate(uzunluk * i / n).asPoint() for i in range(n)]
    out, gorulen = [], set()
    for p in koseler + araliklar:
        k = (round(p.x(), 2), round(p.y(), 2))
        if k not in gorulen:
            gorulen.add(k)
            out.append(p)
    if len(out) > EN_COK_ERISIM:
        adim = len(out) / EN_COK_ERISIM
        out = [out[int(i * adim)] for i in range(EN_COK_ERISIM)]
    return out


# ---------------------------------------------------------------------------
# Hesap
# ---------------------------------------------------------------------------
def _nufus(k, kip: str) -> float:
    if kip == "alt":
        return k.alt_nufus
    if kip == "orta":
        return (k.alt_nufus + k.ust_nufus) / 2.0
    return k.ust_nufus


def _medyan(degerler: list) -> float:
    if not degerler:
        return 0.0
    s = sorted(degerler)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def erisim_hesapla(project=None, mesafeler: dict | None = None, nufus: str = "ust", bilanco=None,
                   eslesmeler: dict | None = None, grup_nufusu: int | None = None, hizmet_yontemi: int | None = None,
                   tampon_m: float | None = None, yoldan_tasma_m: float | None = None,
                   cephe_giris_adimi_m: float | None = None) -> ErisimSonucu:
    """Konut adalarının donatı kategorilerine yaya erişimi ve 2SFCA sunum endeksi.

    ``mesafeler``: anahtar -> m (verilmeyenler QgsSettings ya da varsayılan; anahtarlar ``MESAFELER``).
    ``nufus``: "ust" (varsayılan: plan kapasitesi; Ek-2 özeti de üst nüfusla hesaplanır), "alt" ya da
    "orta" (alt ve üst ortalaması). ``bilanco``: hazır plan_bilancosu sonucu (yoksa hesaplanır).
    ``eslesmeler``: Ek-2 kıyasındaki elle eşleşmeler (fonksiyon -> (kategori, alt) ya da None).
    ``grup_nufusu``: Ek-2 standardının nüfus grubunu seçen ilçe projeksiyon nüfusu (karar K4); verilmezse
    projede saklanan değer (NİP & DOP ve Ek-2 Kıyas'taki kutu), o da yoksa planın üst nüfusu (uyarıyla).
    Nüfus kipi grubu değiştirmez. ``hizmet_yontemi`` (0 yol tamponu, 1 içbükey, 2 dışbükey zarf, 3 ağ ızgarası) ve ``tampon_m``:
    ``erisim_katmanlari``ndaki hizmet alanı poligonları (Ağ sayfası 4. İzokron aracıyla aynı; verilmezse
    QgsSettings, o da yoksa İrdeleme gibi ağ ızgarası). ``yoldan_tasma_m``: ağ ızgarasında yoldan taşma payı (verilmezse
    QgsSettings, o da yoksa 50 m). ``cephe_giris_adimi_m``: donatı cephesindeki giriş aralığı (varsayılan 20 m; 0: yalnız
    klasik ön cephe noktası). Donatı tarafı hesapların hepsi (konutun en yakın donatıya mesafesi, 2SFCA, hizmet alanı
    katmanları) donatının bütün cephe girişlerini çok kaynaklı başlangıç sayar; konut adası tek ön cephe noktasıdır.
    Hata: ErisimHatasi (ada katmanı ya da yürünebilir yol yok, KRS metrik değil)."""
    from qgis.core import QgsCoordinateTransform, QgsGeometry, QgsProject

    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    from . import plan_araclari as pa
    from .ek2_kiyas import esle, ilce_projeksiyon_nufusu
    from .mpyy_road import _alt
    from .nip_workspace import MPYY_TYPE_PROPERTY
    from .plan_bilancosu import _olcer, plan_bilancosu, yerel_donati_mi
    from .tire_constants import MPYY_DONATI_STANDARTLARI, ek2_nufus_grubu, ek2_nufus_grubu_etiketi

    t0 = time.perf_counter()
    if nufus not in NUFUS_KIPLERI:
        raise ValueError(f"nufus 'ust', 'alt' ya da 'orta' olmalı: {nufus!r}")
    kayitli_yontem, kayitli_tampon = hizmet_ayari_oku()
    hizmet_yontemi = kayitli_yontem if hizmet_yontemi is None else int(hizmet_yontemi)
    tampon_m = kayitli_tampon if tampon_m is None else float(tampon_m)
    yoldan_tasma_m = yoldan_tasma_oku() if yoldan_tasma_m is None else float(yoldan_tasma_m)
    if not 5.0 <= yoldan_tasma_m <= 300.0:
        raise ValueError(f"yoldan_tasma_m 5 ile 300 m arasında olmalı: {yoldan_tasma_m:g}")
    from .on_cephe import GIRIS_ADIMI_M
    giris_adimi = GIRIS_ADIMI_M if cephe_giris_adimi_m is None else max(0.0, float(cephe_giris_adimi_m))
    if hizmet_yontemi not in (0, 1, 2, 3):
        raise ValueError("hizmet_yontemi 0 (yol tamponu), 1 (içbükey zarf), 2 (dışbükey zarf) ya da 3 (ağ ızgarası) "
                         f"olmalı: {hizmet_yontemi!r}")
    project = project or QgsProject.instance()
    katmanlar = pa.ada_katmanlari(project)
    if not katmanlar:
        raise ErisimHatasi("Projede MPYY ada katmanı yok: birleşik ya da resmî NİP veritabanını yükleyin.")
    yollar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        raise ErisimHatasi("Projede Yolorta katmanı yok: erişim yol ağı üzerinden hesaplanır.")
    yolorta = yollar["Yolorta"]
    crs = _alt(yolorta).crs()
    if not _metrik_mi(crs):
        raise ErisimHatasi(f"Yol katmanının KRS'si ({crs.authid() or 'tanımsız'}) metre birimli bir projeksiyon "
                           "değil: ağ mesafesi metre olarak ölçülemez. Planı metrik KRS'de (ör. TM/UTM) çizin.")
    # EPSG:3857 gibi ölçekli "metre" sistemlerde bir yer metresi birden çok katman birimidir: mesafeler,
    # cephe payı, örnekleme adımı ve erişim alanı tamponu yer metresine göre çevrilir (v1.15).
    olcek = _yer_metresi_olcegi(crs, _alt(yolorta).extent(), project)
    d = mesafeleri_oku()
    d.update({k: float(v) for k, v in (mesafeler or {}).items() if k in MESAFELER and v and float(v) > 0})

    t_bilanco = time.perf_counter()
    b = bilanco if bilanco is not None else plan_bilancosu(project)
    t_bilanco = time.perf_counter() - t_bilanco if bilanco is None else 0.0
    sonuc = ErisimSonucu(nufus_kipi=nufus, mesafeler=d, krs=crs, uyarilar=list(b.uyarilar))
    katman_kimligi = {_alt(k).id(): k for k in katmanlar}

    # Konut adaları (bilançodan) ve donatı adaları (katmanlardan); hepsi yol KRS'sinde.
    donusum = {}

    from .on_kontrol import gecerli_geometri

    def krs_ye(katman, g):
        alt = _alt(katman)
        g = gecerli_geometri(g)   # geçersiz ada bellekte onarılır (plan dosyası değişmez)
        if alt.crs() == crs:
            return QgsGeometry(g)
        if alt.id() not in donusum:
            donusum[alt.id()] = QgsCoordinateTransform(alt.crs(), crs, project)
        g = QgsGeometry(g)
        g.transform(donusum[alt.id()])
        return g

    def ada_no(katman, f):
        i = f.fields().indexOf("AdaNo")
        return None if i < 0 or pa._bos(f.attribute(i)) else str(f.attribute(i))

    adalar = []
    for k in b.konut:
        katman = katman_kimligi.get(k.anahtar[0])
        if katman is None:
            continue
        f = next(_alt(katman).getFeatures(_istek(_alt(katman)).setFilterFid(k.anahtar[1])), None)
        if f is None or not f.isValid() or not f.hasGeometry():
            continue
        adalar.append(KonutErisimi(k.anahtar, k.fonksiyon, ada_no(katman, f), k.alan_m2, _nufus(k, nufus),
                                   krs_ye(katman, f.geometry())))
    sonuc.adalar = adalar
    sonuc.toplam_nufus = sum(a.nufus for a in adalar)
    sonuc.toplam_konut_m2 = sum(a.alan_m2 for a in adalar)

    tesisler = {a: [] for _k, a, _ad in KATEGORILER}
    ek2_anahtar = {k: a for k, a, _ad in KATEGORILER}
    eslesmeler = eslesmeler or {}
    for katman in katmanlar:
        olcer = _olcer(_alt(katman), project)
        alanlar = katman.fields()
        kavsak = alanlar.indexOf(pa.KAVSAK_ALANI)
        i_tur = alanlar.indexOf("mpyy_tur")
        katman_turu = katman.customProperty(MPYY_TYPE_PROPERTY)
        for f in katman.getFeatures(_istek(katman)):
            if not f.hasGeometry() or not pa._ada_mi(katman, f):
                continue
            if kavsak >= 0 and not pa._bos(f.attribute(kavsak)):
                continue
            fonksiyon = pa.ada_fonksiyonu(katman, f)
            if not fonksiyon:
                continue
            # Ek-2 eşleşmesi NİP & DOP'taki gibi MPYY türüyle (birleşik şemada mpyy_tur, resmîde katman türü)
            tur = f.attribute(i_tur) if i_tur >= 0 else katman_turu
            tur = None if pa._bos(tur) else str(tur)
            hedef = eslesmeler[fonksiyon] if fonksiyon in eslesmeler else esle(fonksiyon, tur)
            if not hedef or hedef[0] not in ek2_anahtar or not yerel_donati_mi(fonksiyon, tur):
                continue
            tesisler[ek2_anahtar[hedef[0]]].append({
                "anahtar": (_alt(katman).id(), f.id()), "fonksiyon": fonksiyon, "ada_no": ada_no(katman, f),
                "arz": olcer.measureArea(f.geometry()), "geometri": krs_ye(katman, f.geometry()),
                "mesafe_anahtari": tesis_mesafe_anahtari(hedef[0], hedef[1]), "ek2": hedef[0], "alt": hedef[1]})

    # Yaya ağı ve ön cephe servis noktaları (Ağ sayfası "7. Ön cephe" ile aynı işlev: core/on_cephe.py)
    import numpy as np

    from .hizmet_alani import YayaGrafi
    from .on_cephe import ON_CEPHE_AZAMI_M, cephe_girisleri_toplu, giris_erisimi, on_cephe_bul
    yol_raporu = {}
    akslar = yurunebilir_akslar(yolorta, project, yol_raporu)
    try:
        ag = YayaGrafi([np.asarray([(p.x(), p.y()) for p in g.asPolyline()], dtype=np.float64) for g in akslar], olcek)
    except ValueError as hata:
        raise ErisimHatasi("Yürünebilir yol aksı yok: önce Yolorta akslarını çizin (otoyol yürünmez).") from hata
    from .yol_agi_hazirla import onarim_ozeti
    duzeltme = onarim_ozeti(yol_raporu)
    if duzeltme:
        sonuc.uyarilar.append("Yol ağı hesaptan önce hazırlandı (plan veritabanı değişmedi): " + duzeltme + ".")
    sonuc.dugum, sonuc.kenar = ag.graf.num_nodes, ag.graf.num_edges
    sonuc.ag, sonuc.olcek, sonuc.hizmet_yontemi, sonuc.tampon_m = ag, olcek, hizmet_yontemi, tampon_m
    sonuc.yoldan_tasma_m = yoldan_tasma_m
    sonuc.tesisler = tesisler
    tum_tesis = [t for liste in tesisler.values() for t in liste]
    on_cepheler = on_cephe_bul([a.geometri for a in adalar] + [t["geometri"] for t in tum_tesis], ag.index, olcek,
                               ON_CEPHE_AZAMI_M).noktalar
    for a, oc in zip(adalar, on_cepheler):
        a.on_cephe = oc
        a.erisim = oc.erisim() if oc is not None else []
        a.kapi_m = oc.mesafe / olcek if oc is not None else math.inf
    for t, oc in zip(tum_tesis, on_cepheler[len(adalar):]):
        t["on_cephe"] = oc
        t["girisler"] = [oc] if oc is not None else []
        t["erisim"] = oc.erisim() if oc is not None else []
    if tum_tesis and giris_adimi > 0:
        # donatı: yola bakan bütün cephe çok kaynaklı başlangıçtır (klasik ön cephe noktası ilk giriş)
        for t, gl in zip(tum_tesis, cephe_girisleri_toplu(
                [t["geometri"] for t in tum_tesis], ag.index, olcek, giris_adimi, ON_CEPHE_AZAMI_M,
                ana=[t["on_cephe"] for t in tum_tesis])):
            t["girisler"] = gl
            t["erisim"] = giris_erisimi(gl)
    hedefler = [a.erisim[0] if a.erisim else None for a in adalar]

    # Ek-2 nüfus grubu (EK-2 Açıklama 1, karar K4): NİP & DOP, Ek-2 Kıyas ve plan bilançosuyla aynı girdi
    if not grup_nufusu or grup_nufusu <= 0:
        grup_nufusu = ilce_projeksiyon_nufusu(project)
    if not grup_nufusu:
        grup_nufusu = b.ust_nufus
        sonuc.uyarilar.append("İlçe projeksiyon nüfusu girilmedi (NİP & DOP ya da Ek-2 Kıyas sayfasında): Ek-2 "
                              "nüfus grubu planın üst nüfusundan seçildi.")
    sonuc.grup_nufusu = float(grup_nufusu)
    sonuc.grup_etiketi = ek2_nufus_grubu_etiketi(grup_nufusu)
    grup = ek2_nufus_grubu(grup_nufusu)
    for ek2, anahtar, ad in KATEGORILER:
        ks = KategoriSonucu(anahtar, ad, ek2, d[anahtar], MPYY_DONATI_STANDARTLARI[ek2]["kademeler"][grup])
        liste = tesisler[anahtar]
        ks.tesis_sayisi = len(liste)
        ks.tesis_m2 = sum(t["arz"] for t in liste)
        en_yakin = {}
        oranlar = []          # (R_j, kapsanan ada indisleri)
        sinirlar = [d[t["mesafe_anahtari"]] for t in liste]
        if liste and adalar:
            m = ag.mesafeler([t["erisim"] for t in liste], hedefler, max(sinirlar))
        for j, t in enumerate(liste):
            sinir = sinirlar[j]
            kapsanan = []
            for i in range(len(adalar)):
                mj = float(m[j, i])
                if mj <= sinir * (1.0 + 1e-9):
                    kapsanan.append(i)
                    if mj < en_yakin.get(i, math.inf):
                        en_yakin[i] = mj
            p = sum(adalar[i].nufus for i in kapsanan)
            oranlar.append((t["arz"] / p if p > 0 else 0.0, set(kapsanan)))
        endeksler = []
        for i, a in enumerate(adalar):
            mi = en_yakin.get(i, math.inf)
            erisir = any(i in kap for _r, kap in oranlar)
            a.mesafe[anahtar] = mi if mi < math.inf else None
            a.erisir[anahtar] = erisir
            erisim = sum(r for r, kap in oranlar if i in kap)
            a.endeks[anahtar] = erisim / ks.standart_m2_kisi if ks.standart_m2_kisi > 0 else 0.0
            endeksler.append(a.endeks[anahtar])
            if erisir:
                ks.erisilen_konut_m2 += a.alan_m2
                ks.erisilen_nufus += a.nufus
            else:
                ks.erisilemeyen.append(a.anahtar)
        ks.alan_payi = ks.erisilen_konut_m2 / sonuc.toplam_konut_m2 if sonuc.toplam_konut_m2 > 0 else 0.0
        ks.nufus_payi = ks.erisilen_nufus / sonuc.toplam_nufus if sonuc.toplam_nufus > 0 else 0.0
        if sonuc.toplam_nufus > 0:
            ks.endeks_ortalama = sum(a.endeks[anahtar] * a.nufus for a in adalar) / sonuc.toplam_nufus
        if endeksler:
            ks.endeks_en_dusuk, ks.endeks_en_yuksek = min(endeksler), max(endeksler)
            ks.endeks_medyan = _medyan(endeksler)
        sonuc.kategoriler.append(ks)
        if not liste:
            sonuc.uyarilar.append(f"{ad}: planda bu kategoride yerel donatı adası yok")
        elif varsayim_mi(anahtar):
            sonuc.uyarilar.append(varsayim_uyarisi(ad, d[anahtar]))
    for a in adalar:
        if not a.erisim:
            sonuc.uyarilar.append(f"{a.fonksiyon} ({a.ada_no or a.anahtar[1]}): yol ağına bağlanamadı "
                                  f"(ön cephesi yola {ON_CEPHE_AZAMI_M:g} m'den uzak)")
    for t in tum_tesis:
        if not t["erisim"]:
            sonuc.uyarilar.append(f"{t['fonksiyon']} ({t['ada_no'] or t['anahtar'][1]}): donatı adasının ön cephesi "
                                  f"yola {ON_CEPHE_AZAMI_M:g} m'den uzak, erişim sağlamaz")
    # Alt türü belirsiz eğitim ve ibadet adaları: hangi mesafeyle denetlendiği (İrdeleme ön kontrolüyle aynı metin)
    from .ek2_kiyas import BELIRSIZ
    from .on_kontrol import belirsiz_uyarilari

    def _etk(t):
        return t["ada_no"] or f"#{t['anahtar'][1]}"
    sonuc.uyarilar += belirsiz_uyarilari([_etk(t) for t in tesisler["egitim"] if t["alt"] == BELIRSIZ],
                                         [_etk(t) for t in tesisler["ibadet"] if t["alt"] == BELIRSIZ],
                                         d["egitim"], d["ibadet"])
    if sonuc.toplam_nufus <= 0 and adalar:
        sonuc.uyarilar.append("konut adalarının nüfusu 0 (yoğunluk kademesi yok): 2SFCA endeksi hesaplanamadı")
    sonuc.uyarilar = sorted(set(sonuc.uyarilar))
    sonuc.sure_s = time.perf_counter() - t0
    sonuc.bilanco_s = t_bilanco
    return sonuc


# ---------------------------------------------------------------------------
# Tablo ve katmanlar
# ---------------------------------------------------------------------------
RAPOR_BASLIKLARI = ("Donatı", "Erişim mesafesi (m)", "Donatı adası", "Donatı alanı (m²)",
                    "Erişen nüfus (%)", "Erişen konut alanı (%)", "Sunum endeksi (ortalama)",
                    "Sunum endeksi (en düşük)", "Erişemeyen konut adası", "Mesafe dayanağı")


def rapor_satirlari(sonuc: ErisimSonucu) -> list:
    """Dock tablosu: her kategori için RAPOR_BASLIKLARI sırasıyla bir demet (sayılar yuvarlanmış)."""
    return [(k.ad, round(k.mesafe_m), k.tesis_sayisi, round(k.tesis_m2), round(100.0 * k.nufus_payi, 1),
             round(100.0 * k.alan_payi, 1), round(k.endeks_ortalama, 2), round(k.endeks_en_dusuk, 2),
             len(k.erisilemeyen), mesafe_dayanagi(k.anahtar)) for k in sonuc.kategoriler]


_RENKLER = {"egitim": "#2F6DB5", "saglik": "#D7263D", "acik_yesil": "#3E9B4F", "ibadet": "#7B3FA0",
            "sosyal_kulturel": "#E07A3F", "afet": "#C2410C"}


def _geo(g, don):
    from qgis.core import QgsGeometry
    g = QgsGeometry(g)
    if don is not None:
        g.transform(don)
    g.convertToMultiType()
    return g


def eksik_adalar_katmani(sonuc: ErisimSonucu, krs=None, kategori: str | None = None):
    """Donatıya erişemeyen konut adaları (stilli bellek katmanı).

    ``kategori``: yalnız o kategori (anahtar, ör. "egitim"); None: hepsi. Her konut adası bir kez durur:
    eksik kategoriler ``eksik``te, her kategorinin en yakın donatı mesafesi ``m_<anahtar>``, sunum endeksi
    ``e_<anahtar>`` alanında."""
    from qgis.core import QgsCoordinateTransform, QgsFeature, QgsFillSymbol, QgsProject, QgsRuleBasedRenderer, QgsVectorLayer
    krs = krs or sonuc.krs
    don = QgsCoordinateTransform(sonuc.krs, krs, QgsProject.instance()) if krs != sonuc.krs else None
    secili = [k for k in sonuc.kategoriler if kategori is None or k.anahtar == kategori]
    alan_tanimi = "&field=ada_no:string(20)&field=fonksiyon:string(120)&field=nufus:double&field=eksik:string(200)"
    alan_tanimi += "&field=eksik_sayisi:integer"
    for k in sonuc.kategoriler:
        alan_tanimi += f"&field=m_{k.anahtar}:double&field=e_{k.anahtar}:double"
    adalar = QgsVectorLayer(f"MultiPolygon?crs={krs.authid()}{alan_tanimi}", "Donatıya erişemeyen konut adaları",
                            "memory")
    adlar = {k.anahtar: k.ad for k in sonuc.kategoriler}
    nesneler = []
    for a in sonuc.adalar:
        eksik = [k.anahtar for k in secili if not a.erisir.get(k.anahtar)]
        if not eksik:
            continue
        f = QgsFeature(adalar.fields())
        f.setGeometry(_geo(a.geometri, don))
        degerler = [a.ada_no, a.fonksiyon, round(a.nufus, 1), ", ".join(adlar[e] for e in eksik), len(eksik)]
        for k in sonuc.kategoriler:
            m = a.mesafe.get(k.anahtar)
            degerler += [None if m is None else round(m, 1), round(a.endeks.get(k.anahtar, 0.0), 3)]
        f.setAttributes(degerler)
        nesneler.append(f)
    adalar.dataProvider().addFeatures(nesneler)
    kok = cpp_kopya(QgsRuleBasedRenderer.Rule(None))
    for ifade, renk, etiket in (("\"eksik_sayisi\" >= 3", "#B42318", "Üç ya da daha çok donatıya erişemiyor"),
                                ("\"eksik_sayisi\" = 2", "#E07A3F", "İki donatıya erişemiyor"),
                                ("\"eksik_sayisi\" = 1", "#F2C200", "Bir donatıya erişemiyor")):
        r, g, b = int(renk[1:3], 16), int(renk[3:5], 16), int(renk[5:7], 16)
        sembol = QgsFillSymbol.createSimple({"color": f"{r},{g},{b},170", "outline_color": "#FFFFFF",
                                             "outline_width": "0.2", "outline_width_unit": "MM"})
        kok.appendChild(cpp_kopya(QgsRuleBasedRenderer.Rule(sembol, 0, 0, ifade, etiket)))
    adalar.setRenderer(QgsRuleBasedRenderer(kok))
    return adalar


def erisim_katmanlari(sonuc: ErisimSonucu, krs=None, kategori: str | None = None) -> list:
    """[erişemeyen konut adaları] + her donatı kategorisi için İrdeleme ile aynı üç hizmet alanı katmanı: birleşik
    (halkalı bantlar, açık), donatı başına (gizli) ve MPYY etki çapı (gizli). Hizmet alanı poligonları
    ``sonuc.hizmet_yontemi`` (varsayılan içbükey zarf) ve ``sonuc.tampon_m`` ile kurulur; katmanları kuran işlev
    İrdeleme'nin ``_hizmet_katmanlari``dır (tek uygulama). ``kategori``: yalnız o kategori; None: hepsi."""
    from . import irdeleme as ir
    from qgis.core import QgsCoordinateTransform, QgsProject
    krs = krs or sonuc.krs
    adalar = eksik_adalar_katmani(sonuc, krs, kategori)
    katmanlar = [adalar]
    if sonuc.ag is None:
        return katmanlar
    don = QgsCoordinateTransform(sonuc.krs, krs, QgsProject.instance()) if krs != sonuc.krs else None
    baglam = ir._HizmetBaglami(sonuc.ag, sonuc.olcek, sonuc.krs, sonuc.hizmet_yontemi, sonuc.tampon_m,
                               sonuc.yoldan_tasma_m)
    for k in sonuc.kategoriler:
        if kategori is not None and k.anahtar != kategori:
            continue
        tesisler = [ir._Tesis(t["anahtar"], t["fonksiyon"], t["ada_no"], t["arz"], t["geometri"], t["ek2"], t["alt"],
                              k.anahtar, t["mesafe_anahtari"], t["on_cephe"], t["erisim"], t.get("girisler", []))
                    for t in sonuc.tesisler.get(k.anahtar, [])]
        if not tesisler:
            continue
        hs = ir._hizmet_katmanlari(
            baglam, "", k.anahtar, tesisler,
            lambda t: [sonuc.mesafeler[t.mesafe_anahtari] * f for f in ir.BANT_ESIKLERI],
            lambda t: [sonuc.mesafeler[t.mesafe_anahtari]])
        for katman in hs.katmanlar:
            katman.setName(katman.name().removeprefix(ir.ONEK))
            if don is not None:
                _krse_cevir(katman, don, krs)
        katmanlar += hs.katmanlar
    return katmanlar


def _krse_cevir(katman, don, krs) -> None:
    """Bellek katmanının geometrilerini ``don`` ile ``krs``ye çevirir (katman KRS'si de değişir)."""
    from qgis.core import QgsGeometry
    katman.startEditing()
    for f in katman.getFeatures():
        g = QgsGeometry(f.geometry())
        g.transform(don)
        katman.changeGeometry(f.id(), g)
    katman.commitChanges()
    katman.setCrs(krs)


def projeye_ekle(katmanlar: list, grup_adi: str = GRUP_ADI):
    """Katmanları ağacın en üstündeki "Donatı erişimi" grubuna koyar (gruptaki eski katmanlar kalkar)."""
    from qgis.core import QgsProject
    project = QgsProject.instance()
    kok = project.layerTreeRoot()
    grup = kok.findGroup(grup_adi)
    if grup is None:
        grup = kok.insertGroup(0, grup_adi)
    for dugum in list(grup.findLayers()):
        if dugum.layer() is not None:
            project.removeMapLayer(dugum.layer().id())
    grup.removeAllChildren()
    from .irdeleme import GIZLI_OZELLIK
    for k in katmanlar:
        project.addMapLayer(k, False)
        dugum = grup.addLayer(k)
        dugum.setItemVisibilityChecked(not k.customProperty(GIZLI_OZELLIK))  # donatı başına ve etki çapı kapalı
    return grup


__all__ = ["erisim_hesapla", "erisim_katmanlari", "eksik_adalar_katmani", "hizmet_ayari_oku", "hizmet_ayari_yaz", "yoldan_tasma_oku", "yoldan_tasma_yaz", "rapor_satirlari", "projeye_ekle", "mesafeleri_oku",
           "mesafeleri_yaz", "varsayilan_mesafeler", "MESAFELER", "KAYNAKLAR", "RAPOR_BASLIKLARI",
           "VARSAYIM_NOTU", "varsayim_mi", "mesafe_dayanagi", "varsayim_uyarisi",
           "ErisimHatasi", "ErisimSonucu", "KategoriSonucu", "KonutErisimi", "YayaAgi"]
