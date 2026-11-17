# -*- coding: utf-8 -*-
"""Plan bilançosu: arazi kullanım dağılımı ve konut adalarının brüt yoğunluktan nüfusu.

Mevzuat (MPYY Ek-1e, açıklama 1): brüt nüfus yoğunluğu, nazım imar planında bir hektar "brüt yapı
alanı"na düşen nüfustur. Brüt yapı alanı, imar parsellerinin tamamı ile bunların kendi kullanımları
için gerektirdiği yeşil alanlar, kentsel sosyal ve teknik altyapı alanları ve iç yolların toplamıdır.

Uygulama:
- Konut adasının yoğunluk kademesi (GelismeKonutAlaniYogunluk, MevcutKonutYogunluk) alt ve üst sınırı
  verir. YogunlukDeger girilmişse alt ve üst odur (seyrek kademede alt, çok yüksek kademede üst sınır yoktur).
- Brüt yapı alanı = konut adası + yerel donatı (Ek-2 kategorileri) ve iç yolların (ikinci derece yollar,
  kavşak adaları) konut alanına oranla dağıtılan payı. Bölge katmanı verilirse pay yalnız aynı planlama
  birimi içinde dağıtılır.
- Karşılaştırma için yalnız konut adası alanı üzerinden nüfus da hesaplanır.

Saf kısım (kademe, dagit) QGIS'siz sınanır; plan_bilancosu katmanları okur.

Ölçüler (ada ve yol platformu parçalarının elipsoit alanı, aks uzunluğu, nesnenin planlama birimi)
nesne başına önbellekte tutulur: plan her kaydedildiğinde yalnız değişen nesneler yeniden ölçülür.
Sonuç baştan hesapla aynıdır (aynı ölçüm, aynı toplama sırası).
"""
from __future__ import annotations

import contextlib
import hashlib
from dataclasses import dataclass, field

# Kod -> (alt, üst) kişi/ha; None: sınır yok
YOGUNLUK_KADEMELERI = {
    "Seyrek50HAAltinda": (None, 50.0),
    "Dusuk51-120HA": (51.0, 120.0),
    "Orta121-250HA": (121.0, 250.0),
    "Yuksek251-400HA": (251.0, 400.0),
    "CokYuksek401HAUstunde": (401.0, None),
    # Mevcut konut (Ek-1e)
    "Dusuk51-151HA": (51.0, 150.0),
    "Orta151-300HA": (151.0, 300.0),
    "Yuksek301-600HA": (301.0, 600.0),
    "CokYuksek601HAUstunde": (601.0, None),
}
KONUT_TURLERI = {"GelismeKonut": "GelismeKonutAlaniYogunluk", "MevcutKonut": "MevcutKonutYogunluk"}
# Brüt yapı alanına giren yerel donatı: konut alanının "kendi kullanımı için" gerektirdikleri. Kent ölçekli
# kullanımlar (rekreasyon, mesire, millet bahçesi, arıtma ve içme suyu tesisleri) Ek-2'de sayılır ama
# konut adasının brüt alanına girmez.
YEREL_DONATI_DISI = ("REKREASYON", "MESİRE", "MİLLET BAHÇESİ", "ATIKSU", "İÇME SUYU", "YÜKSEK ÖĞRETİM", "FUAR")


def yerel_donati_mi(fonksiyon: str, tur=None) -> bool:
    """Brüt yapı alanına giren yerel donatı mı? ``tur``: biliniyorsa MPYY türü (Ek-2 eşleşmesi türle
    yapılır; NİP & DOP, Ek-2 Kıyas, plan bilançosu ve erişim aynı sonucu alır)."""
    from .ek2_kiyas import esle
    from .tire_constants import norm_tr
    if esle(fonksiyon, tur) is None:
        return False
    ad = norm_tr(fonksiyon)
    return not any(norm_tr(k) in ad for k in YEREL_DONATI_DISI)
IC_YOL_SINIFLARI = ("2DereceYol",)


def _kisi_ha(v) -> str:
    from .arayuz import sayi
    return sayi(v, 0 if float(v).is_integer() else 1)


def kademe_araligi(kod) -> str:
    """Kademenin Ek-1e aralığı metni: "121-250 kişi/ha", "50 kişi/ha altı", "401 kişi/ha üstü"."""
    alt, ust = YOGUNLUK_KADEMELERI.get(str(kod) if kod else "", (None, None))
    if alt is None and ust is None:
        return ""
    if alt is None:
        return f"{_kisi_ha(ust)} kişi/ha altı"
    if ust is None:
        return f"{_kisi_ha(alt)} kişi/ha üstü"
    return f"{_kisi_ha(alt)}-{_kisi_ha(ust)} kişi/ha"


def kademe(kod, deger=None):
    """(alt, üst, uyarı) kişi/ha. YogunlukDeger (> 0) varsa ikisi de odur; kademenin Ek-1e aralığının
    dışındaysa yine o kullanılır (planlamacının değeri) ama uyarılır (karar K8)."""
    try:
        d = float(deger) if deger not in (None, "") else None
    except (TypeError, ValueError):
        d = None
    alt, ust = YOGUNLUK_KADEMELERI.get(str(kod) if kod else "", (None, None))
    if d is not None and d > 0:
        disinda = (alt is not None and d < alt) or (ust is not None and d > ust)
        uyari = (f"YogunlukDeger ({_kisi_ha(d)} kişi/ha) kademenin Ek-1e aralığının ({kademe_araligi(kod)}) "
                 "dışında; girilen değer kullanıldı") if disinda else None
        return d, d, uyari
    if alt is None and ust is None:
        return 0.0, 0.0, "yoğunluk kademesi seçilmemiş; nüfus sayılmadı"
    uyari = None
    if alt is None:  # seyrek: "50 kişi/ha altında"
        alt, uyari = 0.0, "seyrek kademenin alt sınırı yok (alt nüfus 0); YogunlukDeger girilebilir"
    if ust is None:  # çok yüksek: "... üstünde"
        ust, uyari = alt, "çok yüksek kademenin üst sınırı yok; üst nüfus alt sınırla hesaplandı, YogunlukDeger girin"
    return alt, ust, uyari


@dataclass
class KonutAdasi:
    """Nüfus taşıyan ada. ``karma``: YogunlukDeger girilmiş karma alan (ticaret-konut ...; karar K6):
    nüfus = alan x YogunlukDeger, donatı ve iç yol payı almaz. ``duzeysiz``: adında yoğunluk kademesi
    olmayan konut (karar K8): YogunlukDeger varsa o, yoksa orta kademe, uyarıyla. ``ada``: uyarılarda adanın
    adı ("ada 12", "nesne 7")."""
    anahtar: object
    fonksiyon: str
    kod: str | None
    deger: float | None
    alan_m2: float
    bolge: object = None
    alt: float = 0.0
    ust: float = 0.0
    uyari: str | None = None
    brut_m2: float = 0.0
    alt_nufus: float = 0.0
    ust_nufus: float = 0.0
    alt_nufus_konut: float = 0.0
    ust_nufus_konut: float = 0.0
    karma: bool = False
    duzeysiz: bool = False
    ada: str | None = None


@dataclass
class Bilanco:
    konut: list = field(default_factory=list)
    kullanim: dict = field(default_factory=dict)  # fonksiyon -> [alan m², adet]
    yol_m2: float = 0.0
    ic_yol_m2: float = 0.0
    donati_m2: float = 0.0
    plan_m2: float = 0.0
    uyarilar: list = field(default_factory=list)
    turler: dict = field(default_factory=dict)  # fonksiyon -> MPYY türü (Ek-2 eşleşmesi türle yapılır)

    @property
    def konut_m2(self):
        return sum(k.alan_m2 for k in self.konut)

    @property
    def brut_m2(self):
        return sum(k.brut_m2 for k in self.konut)

    @property
    def alt_nufus(self):
        return sum(k.alt_nufus for k in self.konut)

    @property
    def ust_nufus(self):
        return sum(k.ust_nufus for k in self.konut)

    @property
    def alt_nufus_konut(self):
        return sum(k.alt_nufus_konut for k in self.konut)

    @property
    def ust_nufus_konut(self):
        return sum(k.ust_nufus_konut for k in self.konut)


def dagit(konutlar: list, pay_m2: dict) -> dict:
    """Brüt yapı alanı: her bölgedeki pay (donatı + iç yol, m²) o bölgedeki konut adalarına alanlarıyla
    orantılı dağıtılır; nüfus = brüt alan (ha) x yoğunluk. ``pay_m2``: bölge -> m² (None: plan geneli).
    Karma alan pay almaz: nüfusu alanı x YogunlukDeger (karar K6). Adında kademe olmayan konut
    YogunlukDeger'le, o da yoksa orta kademeyle hesaplanır ve uyarılır (karar K8).
    Dönüş: konut adası olmayan bölgelerin dağıtılamayan payı (bölge -> m²)."""
    konut_bolge = {}
    for k in konutlar:
        if not k.karma:
            konut_bolge[k.bolge] = konut_bolge.get(k.bolge, 0.0) + k.alan_m2
    sahipsiz = {b: m2 for b, m2 in pay_m2.items() if m2 > 0 and konut_bolge.get(b, 0.0) <= 0}
    for k in konutlar:
        if k.duzeysiz and k.deger not in (None, "") and kademe(None, k.deger)[0] > 0:
            k.alt, k.ust, _u = kademe(None, k.deger)
            k.uyari = f"adında yoğunluk kademesi yok; YogunlukDeger ({_kisi_ha(k.alt)} kişi/ha) kullanıldı"
        elif k.duzeysiz:
            k.alt, k.ust, _u = kademe(k.kod)
            k.uyari = (f"adında yoğunluk kademesi yok; orta kademe ({kademe_araligi(k.kod)}) varsayıldı. "
                       "Kademeyi seçin ya da YogunlukDeger girin")
        else:
            k.alt, k.ust, k.uyari = kademe(k.kod, k.deger)
        toplam = 0.0 if k.karma else konut_bolge.get(k.bolge, 0.0)
        pay = pay_m2.get(k.bolge, 0.0)
        k.brut_m2 = k.alan_m2 * (1.0 + pay / toplam) if toplam > 0 else k.alan_m2
        k.alt_nufus = k.brut_m2 / 10000.0 * k.alt
        k.ust_nufus = k.brut_m2 / 10000.0 * k.ust
        k.alt_nufus_konut = k.alan_m2 / 10000.0 * k.alt
        k.ust_nufus_konut = k.alan_m2 / 10000.0 * k.ust
    return sahipsiz


# ---------------------------------------------------------------------------
# Ada adlarıyla uyarılar (NİP & DOP ve plan bilançosu aynı metin)
# ---------------------------------------------------------------------------
KARMA_UYARISI = "Karma alanda YogunlukDeger girilmedi; nüfus 0 sayıldı"
EN_COK_ADA = 6  # bir uyarıda adı yazılan en çok ada


def ada_etiketi(f) -> str:
    """Uyarıda adanın adı: AdaNo doluysa "ada 12", değilse nesne kimliği ("nesne 7")."""
    i = f.fields().indexOf("AdaNo")
    v = f.attribute(i) if i >= 0 else None
    bos = v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")
    return f"nesne {f.id()}" if bos else f"ada {str(v).strip()}"


def ada_listesi(adlar) -> str:
    adlar = [a for a in adlar if a]
    if not adlar:
        return ""
    metin = ", ".join(adlar[:EN_COK_ADA])
    if len(adlar) > EN_COK_ADA:
        metin += f" ve {len(adlar) - EN_COK_ADA} ada daha"
    return metin


def ada_uyarilari(konutlar) -> list:
    """Nüfus taşıyan adaların uyarıları: aynı fonksiyon ve aynı uyarı bir satırda, adalar adlarıyla."""
    gruplar = {}
    for k in konutlar:
        if k.uyari:
            gruplar.setdefault((k.fonksiyon or "Konut alanı", k.uyari), []).append(k.ada)
    out = []
    for (fonksiyon, uyari), adalar in gruplar.items():
        liste = ada_listesi(adalar)
        out.append(f"{fonksiyon}: {uyari}" + (f" ({liste})" if liste else ""))
    return out


def karma_uyarisi(eksikler) -> str | None:
    """YogunlukDeger'i boş karma alanlar [(fonksiyon, ada adı)] -> tek uyarı (karar K6) ya da None."""
    if not eksikler:
        return None
    gruplar = {}
    for fonksiyon, ada in eksikler:
        gruplar.setdefault(fonksiyon, []).append(ada)
    parcalar = []
    for fonksiyon, adalar in gruplar.items():
        liste = ada_listesi(adalar)
        parcalar.append(f"{fonksiyon}" + (f" ({liste})" if liste else ""))
    return f"{KARMA_UYARISI}: " + "; ".join(parcalar) + "."


# ---------------------------------------------------------------------------
# QGIS: katmanlardan bilanço
# ---------------------------------------------------------------------------
def _olcer(katman, project):
    from qgis.core import QgsDistanceArea
    da = QgsDistanceArea()
    da.setSourceCrs(katman.crs(), project.transformContext())
    da.setEllipsoid(_elipsoit(project))
    return da


def _elipsoit(project) -> str:
    return project.ellipsoid() if project.ellipsoid() not in ("", "NONE") else "GRS80"


def _alan_imzasi(katman, project) -> tuple:
    """Elipsoit alanını belirleyen her şey: katmanın KRS'si, elipsoit ve projenin dönüşüm seçimleri."""
    islemler = ""
    with contextlib.suppress(Exception):
        islemler = repr(sorted(project.transformContext().coordinateOperations().items()))
    return "alan", katman.crs().toWkt(), _elipsoit(project), islemler


def _bolge_imzasi(bolgeler) -> tuple:
    """Planlama birimlerinin (kimlik, geometri) özeti: birim katmanı değişince birim atamaları düşer."""
    ozet = hashlib.blake2b(digest_size=20)
    for anahtar, bg in bolgeler:
        ozet.update(repr(anahtar).encode("utf-8"))
        ozet.update(bytes(bg.asWkb()))
    return "bolge", ozet.hexdigest()


class _Olculer:
    """Nesne başına ölçü önbelleği: katman kimliği -> {imza: {fid: değer}}.

    Değer, nesnenin geometrisinden hesaplanır (elipsoit alanı, uzunluk, planlama birimi); geometrisiz
    nesnede None. Kayıt, nesnenin geometrisi değişince, nesne eklenip silinince düşer (kaydetmede yeni
    fid'ler featureAdded ile gelir); geri almada (rollBack) ve katman yeniden yüklenince (dataChanged)
    katmanın bütün kayıtları düşer. Tek adım geri almada (undo) bu düzenlemede geometrisi değişen nesnelerin
    kayıtları düşer: QGIS, sağlayıcıda geometrisi NULL olan nesneye verilen geometriyi geri alırken
    geometryChanged yaymaz. Öznitelikler her hesapta yeniden okunur, önbellekte tutulmaz. Bellek katmanı
    önbelleğe alınmaz: resmî şemanın ara katmanına sağlayıcıdan doğrudan yazılır, katman sinyal vermez.
    """

    def __init__(self):
        self._katmanlar = {}
        self._bagli = set()  # sinyallerine bağlanılmış katmanlar (önbellek boşaltılsa da bağlı kalır)

    def _tablolar(self, katman) -> dict:
        lid = katman.id()
        if lid not in self._bagli:
            self._bagli.add(lid)
            yigin = katman.undoStack()
            # Geri alma yığınının son konumu ve bu düzenlemede (kayda ya da geri almaya dek) geometrisi değişenler.
            oturum = {"konum": yigin.index() if yigin is not None else 0, "degisen": set()}

            def dus(fid, *_a, lid=lid):
                for tablo in self._katmanlar.get(lid, {}).values():
                    tablo.pop(fid, None)

            def geometri(fid, *_a, oturum=oturum):
                oturum["degisen"].add(fid)
                dus(fid)

            def degisenler_dussun(*_a, oturum=oturum):
                for fid in oturum["degisen"]:
                    dus(fid)

            def konum(yeni, oturum=oturum):
                if yeni < oturum["konum"]:  # geri alındı (yineleme ve yeni komut geometryChanged yayar)
                    degisenler_dussun()
                oturum["konum"] = yeni

            def oturum_bitti(*_a, oturum=oturum):
                oturum["degisen"].clear()
                oturum["konum"] = 0

            def temizle(*_a, lid=lid):
                self._katmanlar.pop(lid, None)

            def birak(lid=lid):
                self._katmanlar.pop(lid, None)
                self._bagli.discard(lid)

            katman.geometryChanged.connect(geometri)
            katman.featureAdded.connect(dus)
            katman.featureDeleted.connect(dus)
            if yigin is not None:
                yigin.indexChanged.connect(konum)
            katman.editCommandDestroyed.connect(degisenler_dussun)  # iptal edilen komut kendi içinde geri alınır
            katman.afterCommitChanges.connect(oturum_bitti)  # kayıtta geri alma yığını boşalır
            katman.afterRollBack.connect(temizle)
            katman.afterRollBack.connect(oturum_bitti)
            katman.dataChanged.connect(temizle)
            katman.willBeDeleted.connect(birak)
        return self._katmanlar.setdefault(lid, {})

    def soguk(self, katman, imza) -> bool:
        """Önbellekte bu ölçüden kayıt yok: çağıran nesneleri geometrileriyle okuyup ``geometriler``
        olarak verir (ikinci bir okuma olmaz)."""
        return katman.providerType() == "memory" or not self._katmanlar.get(katman.id(), {}).get(imza)

    def degerler(self, katman, fidler, imza, hesapla, geometriler=None) -> dict:
        """{fid: hesapla(geometri) ya da None}; önbellekte olmayanlar ölçülür. ``geometriler``
        ({fid: geometri ya da None}) verilmişse eksikler oradan, değilse katmandan fid ile okunur."""
        if katman.providerType() == "memory":
            tablo = {}
        else:
            tablolar = self._tablolar(katman)
            if imza not in tablolar:  # aynı türden eski imza (ör. değişen birim katmanı) bırakılır
                for eski in [i for i in tablolar if i[0] == imza[0]]:
                    del tablolar[eski]
            tablo = tablolar.setdefault(imza, {})
        eksik = [fid for fid in fidler if fid not in tablo]
        if eksik and geometriler is not None:
            for fid in eksik:
                if fid in geometriler:
                    g = geometriler[fid]
                    tablo[fid] = hesapla(g) if g is not None else None
            eksik = [fid for fid in eksik if fid not in tablo]
        if eksik:
            tablo.update(self._olc(katman, eksik, hesapla, toplam=len(fidler)))
        return tablo

    @staticmethod
    def _olc(katman, fidler, hesapla, toplam=None) -> dict:
        from qgis.core import QgsFeatureRequest
        istenen = set(fidler)
        istek = QgsFeatureRequest().setNoAttributes()
        if toplam is None or len(istenen) * 2 <= toplam:
            istek.setFilterFids(list(istenen))  # az nesne: fid ile; çoğu eksikse katman bir kez taranır
        return {f.id(): (hesapla(f.geometry()) if f.hasGeometry() else None)
                for f in katman.getFeatures(istek) if f.id() in istenen}

    def bosalt(self) -> None:
        self._katmanlar.clear()

    def kayit_sayisi(self, katman) -> int:
        return sum(len(t) for t in self._katmanlar.get(katman.id(), {}).values())


_OLCULER = _Olculer()


def _bolge_bul(bolgeler, g):
    """Nesnenin en çok örtüştüğü planlama birimi (planlama_birimi.birim_bilancosu ile aynı kural): birimlerin
    dışında kalan kısmı en büyük örtüşmeden büyükse birim dışıdır (None). Çizgide uzunluk, poligonda alan."""
    if not bolgeler:
        return None
    from qgis.core import QgsWkbTypes
    cizgi = g.type() == QgsWkbTypes.GeometryType.LineGeometry
    olcu = (lambda x: x.length()) if cizgi else (lambda x: x.area())
    toplam = olcu(g)
    if toplam <= 0:
        p = g.pointOnSurface()
        return next((anahtar for anahtar, bg in bolgeler if bg.contains(p)), None)
    en_iyi, en_cok, kapsanan = None, 0.0, 0.0
    orta = g.interpolate(toplam / 2.0) if cizgi else g.pointOnSurface()
    for anahtar, bg in bolgeler:
        if not bg.boundingBox().intersects(g.boundingBox()) or not bg.intersects(g):
            continue
        ortak = olcu(g.intersection(bg))
        kapsanan += ortak
        # Eşitlik (ör. iki birimin ortak sınırındaki aks): orta noktası birimde kalan alır, sıra keyfi olmaz.
        if ortak > en_cok + 1e-6 or (abs(ortak - en_cok) <= 1e-6 and en_iyi is not None and bg.contains(orta)):
            en_iyi, en_cok = anahtar, ortak
    return en_iyi if en_cok >= toplam - kapsanan - 1e-6 else None


def _istek(geometrili: bool):
    """Okuma isteği: önbellek soğuksa geometriyle (tek okuma), değilse geometrisiz. Sütunlar sonra
    verilir: setFlags bütün bayrakları değiştirir, önce verilen SubsetOfAttributes'ı silerdi."""
    from qgis.core import QgsFeatureRequest
    istek = QgsFeatureRequest()
    if not geometrili:
        istek.setFlags(QgsFeatureRequest.Flag.NoGeometry)
    return istek


def _birimler(bolge_katmani, krs, project) -> list:
    """Planlama birimleri [(fid, geometri)] verilen KRS'de."""
    from qgis.core import QgsCoordinateTransform, QgsGeometry
    if bolge_katmani is None:
        return []
    don = QgsCoordinateTransform(bolge_katmani.crs(), krs, project)
    out = []
    for bf in bolge_katmani.getFeatures():
        if bf.hasGeometry():
            bg = QgsGeometry(bf.geometry())
            bg.transform(don)
            out.append((bf.id(), bg))
    return out


def plan_bilancosu(project=None, bolge_katmani=None, ic_yol_siniflari=IC_YOL_SINIFLARI,
                   donati_dahil: bool = True, yol_dahil: bool = True) -> Bilanco:
    """Projedeki MPYY planından bilanço. Alanlar elipsoit üzerinde (m²).

    Nesneler önce geometrisiz ve yalnız kayıtlı sütunlarla okunur (Kontrol ve öbür ifade alanları
    hesaplanmaz); alan, uzunluk ve birim ataması _OLCULER önbelleğinden gelir, yalnız değişen nesneler
    yeniden ölçülür. Toplamlar eskisi gibi nesne sırasıyla yapılır: sonuç baştan hesapla aynıdır."""
    from qgis.core import QgsProject

    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    from . import plan_araclari as pa
    from .kullanim_sinifi import karma_mi
    from .mpyy_road import _alt
    from .nip_checks import _is_expression_origin
    from .nip_workspace import MPYY_TYPE_PROPERTY
    project = project or QgsProject.instance()
    b = Bilanco()
    katmanlar = pa.ada_katmanlari(project)
    if not katmanlar:
        raise ValueError("Projede MPYY ada katmanı yok: birleşik ya da resmî NİP veritabanını yükleyin.")
    pay = {}
    donati = {}  # (fonksiyon, tür) -> yerel donatı mı (aynı kullanım bu hesapta bir kez sınıflanır)
    karma = {}  # (fonksiyon, tür) -> karma alan mı
    karma_eksik = []  # YogunlukDeger'i boş karma alanlar [(fonksiyon, ada adı)]
    for katman in katmanlar:
        da = _olcer(katman, project)
        bolgeler = _birimler(bolge_katmani, katman.crs(), project)
        alanlar = katman.fields()
        okunan = [i for i in range(alanlar.count()) if not _is_expression_origin(alanlar.fieldOrigin(i))]
        katman_turu = katman.customProperty(MPYY_TYPE_PROPERTY)
        imza = _alan_imzasi(katman, project)
        b_imza = _bolge_imzasi(bolgeler) if bolgeler else None
        soguk = _OLCULER.soguk(_alt(katman), imza) or (b_imza is not None and _OLCULER.soguk(_alt(katman), b_imza))
        adalar = [f for f in katman.getFeatures(_istek(soguk).setSubsetOfAttributes(okunan)) if pa._ada_mi(katman, f)]
        fidler = [f.id() for f in adalar]
        geometriler = {f.id(): (f.geometry() if f.hasGeometry() else None) for f in adalar} if soguk else None
        olcu = _OLCULER.degerler(_alt(katman), fidler, imza, da.measureArea, geometriler)
        if bolgeler:
            birim = _OLCULER.degerler(_alt(katman), fidler, b_imza,
                                      lambda g, bolgeler=bolgeler: _bolge_bul(bolgeler, g), geometriler)
        for f in adalar:
            alan = olcu.get(f.id())
            if alan is None:  # geometrisiz nesne
                continue
            fonksiyon = pa.ada_fonksiyonu(katman, f) or "FONKSİYONU SEÇİLMEMİŞ"
            kayit = b.kullanim.setdefault(fonksiyon, [0.0, 0])
            kayit[0] += alan
            kayit[1] += 1
            tur = f.attribute(alanlar.indexOf("mpyy_tur")) if alanlar.indexOf("mpyy_tur") >= 0 else katman_turu
            tur = None if pa._bos(tur) else str(tur)
            if tur and fonksiyon not in b.turler:
                b.turler[fonksiyon] = tur
            bolge = birim.get(f.id()) if bolgeler else None
            kavsak = alanlar.indexOf(pa.KAVSAK_ALANI) >= 0 and not pa._bos(f.attribute(alanlar.indexOf(pa.KAVSAK_ALANI)))
            i_deger = alanlar.indexOf("YogunlukDeger")
            deger = f.attribute(i_deger) if i_deger >= 0 else None
            deger = None if pa._bos(deger) else deger
            if (fonksiyon, tur) not in karma:
                karma[(fonksiyon, tur)] = tur not in KONUT_TURLERI and karma_mi(fonksiyon, tur)
            if tur in KONUT_TURLERI:
                kod_alani = KONUT_TURLERI[tur]
                kod = f.attribute(alanlar.indexOf(kod_alani)) if alanlar.indexOf(kod_alani) >= 0 else None
                b.konut.append(KonutAdasi((_alt(katman).id(), f.id()), fonksiyon, None if pa._bos(kod) else str(kod),
                                          deger, alan, bolge, ada=ada_etiketi(f)))
            elif karma[(fonksiyon, tur)]:
                # K6: karma alanın nüfusu alanı x YogunlukDeger (pay almaz); boşsa 0, adlarıyla uyarılır.
                if deger is not None and kademe(None, deger)[0] > 0:
                    b.konut.append(KonutAdasi((_alt(katman).id(), f.id()), fonksiyon, None, deger, alan, bolge,
                                              karma=True, ada=ada_etiketi(f)))
                else:
                    karma_eksik.append((fonksiyon, ada_etiketi(f)))
            elif kavsak:
                b.ic_yol_m2 += alan
                if yol_dahil:
                    pay[bolge] = pay.get(bolge, 0.0) + alan
            elif donati_dahil:
                if (fonksiyon, tur) not in donati:
                    donati[(fonksiyon, tur)] = yerel_donati_mi(fonksiyon, tur)
                if donati[(fonksiyon, tur)]:
                    b.donati_m2 += alan
                    pay[bolge] = pay.get(bolge, 0.0) + alan
    # Yollar: platform alanı, yol sınıflarına aksların uzunluk x genişlik payıyla bölünür.
    yollar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if not eksik:
        diger, yolorta = yollar["DigerYolNesneleri"], yollar["Yolorta"]
        da = _olcer(_alt(diger), project)
        imza = _alan_imzasi(_alt(diger), project)
        soguk = _OLCULER.soguk(_alt(diger), imza)
        parcalar = list(diger.getFeatures(_istek(soguk).setNoAttributes()))
        geometriler = {f.id(): (f.geometry() if f.hasGeometry() else None) for f in parcalar} if soguk else None
        parcalar = [f.id() for f in parcalar]
        olcu = _OLCULER.degerler(_alt(diger), parcalar, imza, da.measureArea, geometriler)
        b.yol_m2 = sum(olcu[fid] for fid in parcalar if olcu.get(fid) is not None)
        agirlik = {}
        tipsiz = 0
        yol_bolgeleri = _birimler(bolge_katmani, _alt(yolorta).crs(), project)
        b_imza = _bolge_imzasi(yol_bolgeleri) if yol_bolgeleri else None
        soguk = _OLCULER.soguk(_alt(yolorta), ("uzunluk",)) or (
            b_imza is not None and _OLCULER.soguk(_alt(yolorta), b_imza))
        # Yalnız genişlik ve tip okunur: bütün sütunlar Kontrol sanal alanını hesaplatır.
        y_alanlar = yolorta.fields()
        istek = _istek(soguk).setSubsetOfAttributes(
            [a for a in ("YolGenisligi", "YolTip", "mpyy_tur") if y_alanlar.indexOf(a) >= 0], y_alanlar)
        akslar = list(yolorta.getFeatures(istek))
        fidler = [f.id() for f in akslar]
        geometriler = {f.id(): (f.geometry() if f.hasGeometry() else None) for f in akslar} if soguk else None
        uzunluk = _OLCULER.degerler(_alt(yolorta), fidler, ("uzunluk",), lambda g: g.length(), geometriler)
        if yol_bolgeleri:
            birim = _OLCULER.degerler(_alt(yolorta), fidler, b_imza,
                                      lambda g, bolgeler=yol_bolgeleri: _bolge_bul(bolgeler, g), geometriler)
        for f in akslar:
            if uzunluk.get(f.id()) is None:  # geometrisiz aks
                continue
            try:
                w = float(f["YolGenisligi"] or 0.0)
            except (KeyError, TypeError, ValueError):
                w = 0.0
            if f.fields().indexOf("YolTip") >= 0 and not pa._bos(f["YolTip"]):
                tip = str(f["YolTip"])
            else:
                tip, tipsiz = "2DereceYol", tipsiz + 1
            bolge = birim.get(f.id()) if yol_bolgeleri else None
            agirlik.setdefault(bolge, {}).setdefault(tip, 0.0)
            agirlik[bolge][tip] += uzunluk[f.id()] * w
        toplam_agirlik = sum(v for d in agirlik.values() for v in d.values())
        for bolge, tipler in agirlik.items():
            ic = sum(v for t, v in tipler.items() if t in ic_yol_siniflari)
            ic_m2 = b.yol_m2 * ic / toplam_agirlik if toplam_agirlik > 0 else 0.0
            b.ic_yol_m2 += ic_m2
            if yol_dahil:
                pay[bolge] = pay.get(bolge, 0.0) + ic_m2
        b.kullanim.setdefault("YOL (PLATFORM)", [0.0, 0])[0] += b.yol_m2
        if tipsiz:
            b.uyarilar.append(f"{tipsiz} yol aksının tipi boş; ikinci derece (iç yol) sayıldı")
    sahipsiz = dagit(b.konut, pay)
    for bolge, m2 in sahipsiz.items():
        yer = "planlama birimlerinin dışında" if bolge is None else f"{bolge} numaralı planlama biriminde"
        b.uyarilar.append(f"{yer} konut adası yok: {m2 / 10000:.2f} ha donatı ve yol payı hiçbir konuta dağıtılmadı")
    b.plan_m2 = sum(v[0] for v in b.kullanim.values())
    b.uyarilar.extend(ada_uyarilari(b.konut))
    if karma_eksik:
        b.uyarilar.append(karma_uyarisi(karma_eksik))
    b.uyarilar = sorted(set(b.uyarilar))
    return b


def ek2_ozeti(b: Bilanco, nufus: int | None = None, eslesmeler=None, grup_nufusu: int | None = None) -> list:
    """Planın NİP kademesi Ek-2 tablosu (üst nüfusla): [(kategori adı, alan, ihtiyaç, fark)].

    Ek-2 nüfus grubu ilçe projeksiyon nüfusundan seçilir (EK-2 Açıklama 1, karar K4; NİP & DOP ve Ek-2
    Kıyas ile aynı grup): ``grup_nufusu`` verilmezse projede saklanan ilçe projeksiyon nüfusu, o da
    girilmemişse plan nüfusu."""
    from .ek2_kiyas import Senaryo, ilce_projeksiyon_nufusu, nip_tablosu
    nufus = int(round(nufus if nufus is not None else b.ust_nufus))
    if grup_nufusu is None:
        grup_nufusu = ilce_projeksiyon_nufusu()
    alanlar = []
    for fonksiyon, (alan, _adet) in b.kullanim.items():
        alanlar.append((fonksiyon, alan))
    s = Senaryo("plan", "Plan", nufus, alanlar, grup_nufusu=grup_nufusu, turler=dict(b.turler))
    out = []
    for r in nip_tablosu([s], eslesmeler):
        if r["tur"] == "toplam" or "hucreler" not in r:
            continue
        h = r["hucreler"][0]
        out.append((r["ad"], h["alan_m2"], h["ihtiyac_m2"], h["fark_m2"]))
    return out


def rapor_yaz(yol: str, b: Bilanco, ek2: list) -> str:
    """Plan açıklama raporu tabloları (Excel; openpyxl yoksa CSV): arazi kullanımı, nüfus, Ek-2."""
    satirlar_kullanim = sorted(b.kullanim.items(), key=lambda t: -t[1][0])
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError:
        import csv
        yol = yol[:-5] + ".csv" if yol.lower().endswith(".xlsx") else (yol if yol.lower().endswith(".csv") else yol + ".csv")
        with open(yol, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Arazi kullanımı", "Alan (ha)", "Pay (%)", "Adet"])
            for ad, (alan, adet) in satirlar_kullanim:
                w.writerow([ad, round(alan / 10000, 3), round(100 * alan / max(1, b.plan_m2), 2), adet])
        return yol
    wb = Workbook()
    kalin = Font(bold=True)
    ws = wb.active
    ws.title = "Arazi kullanımı"
    ws.append(["Arazi kullanımı", "Alan (ha)", "Pay (%)", "Adet"])
    for ad, (alan, adet) in satirlar_kullanim:
        ws.append([ad, round(alan / 10000, 3), round(100 * alan / max(1, b.plan_m2), 2), adet])
    ws.append(["TOPLAM", round(b.plan_m2 / 10000, 3), 100.0, sum(v[1] for v in b.kullanim.values())])
    ws2 = wb.create_sheet("Nüfus")
    ws2.append(["Konut alanı", "Alt yoğunluk (kişi/ha)", "Üst yoğunluk (kişi/ha)", "Konut alanı (ha)",
                "Brüt yapı alanı (ha)", "Alt nüfus", "Üst nüfus", "Alt nüfus (yalnız konut alanı)",
                "Üst nüfus (yalnız konut alanı)", "Not"])
    for k in sorted(b.konut, key=lambda k: (k.fonksiyon, -k.alan_m2)):
        ws2.append([k.fonksiyon, k.alt, k.ust, round(k.alan_m2 / 10000, 3), round(k.brut_m2 / 10000, 3),
                    round(k.alt_nufus), round(k.ust_nufus), round(k.alt_nufus_konut), round(k.ust_nufus_konut),
                    k.uyari or ""])
    ws2.append(["TOPLAM", None, None, round(b.konut_m2 / 10000, 3), round(b.brut_m2 / 10000, 3),
                round(b.alt_nufus), round(b.ust_nufus), round(b.alt_nufus_konut), round(b.ust_nufus_konut), ""])
    ws3 = wb.create_sheet("Ek-2 (NİP)")
    ws3.append(["Kullanım", "Alan (m²)", "İhtiyaç (m²)", "Fark (m²)"])
    for ad, alan, ihtiyac, fark in ek2:
        ws3.append([ad, round(alan), round(ihtiyac), round(fark)])
    for sayfa in (ws, ws2, ws3):
        for c in sayfa[1]:
            c.font = kalin
        sayfa.column_dimensions["A"].width = 52
    if not yol.lower().endswith(".xlsx"):
        yol += ".xlsx"
    wb.save(yol)
    return yol
