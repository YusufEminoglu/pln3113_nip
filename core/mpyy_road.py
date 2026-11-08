# -*- coding: utf-8 -*-
"""MPYY 1.1.7 NİP yol platformu: orta akstan Yolorta + DigerYolNesneleri + AdaKenari.

Ek-1e kataloğu NİP'teki yolları (otoyol, birinci ve ikinci derece yol) üç
tabloya birlikte çizilen kayıtlar olarak tanımlar: "Yolorta + AdaKenari +
DigerYolNesneleri". Bu modül planX CAD Drafting Toolset'teki yol aracının
mantığını izler: yol profili (şerit, refüj, kaldırım) verilir, orta aks
çizilir, platform bileşenleri aksa paralel bantlar olarak üretilir.

- Yolorta: orta aks; YolTip ve YolGenisligi (toplam platform genişliği).
- DigerYolNesneleri: TasitYolu, Refuj ve Kaldirim poligonları.
- AdaKenari: platformun iki dış kenarı (AdaKenariCizgiTip = Onerilen).

Yeni yol var olan bir yolu kestiğinde kavşak çözülür: var olan taşıt yolu
korunur, var olan kaldırım ve refüj yeni taşıt yolunun geçtiği yerde açılır,
yeni bileşenler var olanlardan çıkarılır, ada kenarları karşı yolun
platformunda kesilir. Böylece DigerYolNesneleri kendi içinde çakışmaz.
Ardından kavşak köşeleri yuvarlanır (kavsak_yuvarla): ada kenarı köşe
yarıçapıyla, bordür onunla eş merkezli (köşe yarıçapı + kaldırım) yayla.
"""
from __future__ import annotations

from dataclasses import dataclass

from qgis.core import (
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsGeometryParameters,
    QgsPointXY,
    QgsWkbTypes,
)

from .compat import CAP_FLAT, JOIN_MITER, SIDE_LEFT, SIDE_RIGHT

YOL_TIPLERI = (
    ("ErismeKontrolluKarayoluOtoyol", "Erişme Kontrollü Karayolu (Otoyol)"),
    ("1DereceYol", "Birinci Derece Yol"),
    ("2DereceYol", "İkinci Derece Yol"),
)
IKINCI_DERECE = "2DereceYol"  # Ek-1e NİP: refüjsüz (cephe çizgisi + kaldırım)

TASIT_YOLU, REFUJ, KALDIRIM = "TasitYolu", "Refuj", "Kaldirim"
NESNE_TIP_ALANI = "DigerYolNesneTip"
ADA_KENARI_TIPI = "Onerilen"
ADA_KENARI_KALINLIK = 0.8  # Ek-1e NİP cephe çizgisi (mm)

_SEGMENTS = 8
_MITER_LIMIT = 2.0
_EPS_AREA = 0.01
_EPS_LENGTH = 0.01

# Kesişim ve fark 1 µm ızgarada (GEOS sabit hassasiyetli bindirme). Platform bileşenleri
# ayrı tamponlardan üretildiği için ortak kenarları bit düzeyinde çakışmaz; kayan noktalı
# bindirme bu kenarlarda kimi zaman poligon parçası düşürüyordu (döndürülmüş refüjlü ağda bir
# yolun refüjü uzak bir kavşakta kayboluyor, kavşak kutusu ikiye bölünüyordu). Birleşim
# kayan noktada kalır: ızgaralı birleşim büyük ağda dört kat yavaş, parça düşürmesi görülmedi.
_HASSAS = QgsGeometryParameters()
_HASSAS.setGridSize(1e-6)


@dataclass
class YolProfili:
    """Yol enkesiti. Uzunluklar metredir; şerit sayısı her yön içindir."""

    yol_tipi: str = "2DereceYol"
    serit_sayisi: int = 1
    serit_genisligi: float = 3.5
    refuj: float = 0.0
    sol_kaldirim: float = 2.0
    sag_kaldirim: float = 2.0
    tek_yon: bool = False
    kose_yaricapi: float = 8.0  # kavşakta ada köşesi yarıçapı (m); 0 ise köşe yuvarlanmaz

    @property
    def tasit_genisligi(self) -> float:
        yon = 1 if self.tek_yon else 2
        return yon * self.serit_sayisi * self.serit_genisligi

    @property
    def toplam_genislik(self) -> float:
        refuj = 0.0 if self.tek_yon else self.refuj
        return self.tasit_genisligi + refuj + self.sol_kaldirim + self.sag_kaldirim

    def dogrula(self) -> list[str]:
        hatalar = []
        if self.yol_tipi not in {kod for kod, _ in YOL_TIPLERI}:
            hatalar.append(f"Bilinmeyen yol tipi: {self.yol_tipi}")
        if self.serit_sayisi < 1:
            hatalar.append("Şerit sayısı en az 1 olmalı.")
        if self.serit_genisligi <= 0:
            hatalar.append("Şerit genişliği 0'dan büyük olmalı.")
        if min(self.refuj, self.sol_kaldirim, self.sag_kaldirim) < 0:
            hatalar.append("Refüj ve kaldırım genişlikleri negatif olamaz.")
        if self.kose_yaricapi < 0:
            hatalar.append("Kavşak köşe yarıçapı negatif olamaz.")
        return hatalar

    @classmethod
    def genislikten(cls, yol_tipi: str, toplam: float, kaldirim: float = 0.0, refuj: float = 0.0,
                    kose_yaricapi: float = 8.0):
        """Yalnız toplam genişliği bilinen bir Yolorta için profil (tek şerit = tüm taşıt yolu)."""
        tasit = toplam - 2 * kaldirim - refuj
        if tasit <= 0:
            raise ValueError(
                f"Toplam genişlik ({toplam:g} m) kaldırım ve refüje yetmiyor; taşıt yolu {tasit:g} m olur."
            )
        return cls(yol_tipi=yol_tipi, serit_sayisi=1, serit_genisligi=tasit / 2.0, refuj=refuj,
                   sol_kaldirim=kaldirim, sag_kaldirim=kaldirim, tek_yon=False, kose_yaricapi=kose_yaricapi)


ENKESIT_ALANLARI = ("YolTip", "YolGenisligi", "SolSeritSayisi", "SagSeritSayisi", "SeritGenisligi",
                    "RefujGenisligi", "SolKaldirimGenisligi", "SagKaldirimGenisligi", "KoseYaricapi")


def profil_alanlardan(feature, kaldirim: float = 0.0, refuj: float = 0.0, kose_yaricapi: float = 8.0) -> YolProfili:
    """Yolorta nesnesinin enkesit alanlarından profil; alanlar boşsa YolGenisligi ile genislikten().

    Sol ya da sağ şerit sayısı 0 ise yol tek yönlüdür. Şerit sayıları farklı çift yönlü
    yolda taşıt yolu toplam genişliği korunarak aksa ortalanır.
    """
    adlar = feature.fields().names()

    def deger(ad):
        if ad not in adlar:
            return None
        v = feature[ad]
        if v is None or (hasattr(v, "isNull") and v.isNull()) or str(v) == "":
            return None
        return float(v)

    tip = str(feature["YolTip"]) if "YolTip" in adlar and feature["YolTip"] else "2DereceYol"
    # Kavşak köşe yarıçapı yolun kendi alanından; alan yoksa ya da boşsa verilen değer.
    r = deger("KoseYaricapi")
    kose_yaricapi = kose_yaricapi if r is None else r
    sol, sag, w = deger("SolSeritSayisi"), deger("SagSeritSayisi"), deger("SeritGenisligi")
    if w and (sol or sag):
        sol, sag = int(sol or 0), int(sag or 0)
        sk, gk, rf = deger("SolKaldirimGenisligi"), deger("SagKaldirimGenisligi"), deger("RefujGenisligi")
        ortak = dict(yol_tipi=tip, sol_kaldirim=kaldirim if sk is None else sk,
                     sag_kaldirim=kaldirim if gk is None else gk, kose_yaricapi=kose_yaricapi)
        if sol == 0 or sag == 0:
            return YolProfili(serit_sayisi=sol + sag, serit_genisligi=w, tek_yon=True, **ortak)
        if sol == sag:
            return YolProfili(serit_sayisi=sol, serit_genisligi=w, refuj=refuj if rf is None else rf, **ortak)
        return YolProfili(serit_sayisi=1, serit_genisligi=(sol + sag) * w / 2.0,
                          refuj=refuj if rf is None else rf, **ortak)
    genislik = deger("YolGenisligi")
    if genislik is None:
        raise ValueError("YolGenisligi ve enkesit alanları boş.")
    return YolProfili.genislikten(tip, genislik, kaldirim, refuj, kose_yaricapi)


class TurluKatman:
    """Birleşik şemada tek bir MPYY türünü (ör. alan katmanındaki DigerYolNesneleri)
    ayrı bir katman gibi gösterir: okuma türe göre süzülür, eklenen nesneye tür ve
    plan fonksiyonu yazılır. Diğer bütün çağrılar alttaki katmana gider."""

    def __init__(self, layer, tur: str, sinif: str):
        self.layer = layer
        self.tur = tur
        self.sinif = sinif

    def __getattr__(self, name):
        return getattr(self.layer, name)

    def getFeatures(self, request=None):
        request = QgsFeatureRequest(request) if request is not None else QgsFeatureRequest()
        if request.filterType() in (QgsFeatureRequest.FilterType.FilterFid, QgsFeatureRequest.FilterType.FilterFids):
            # İstek tek süzgeç taşır: ifade eklemek fid süzgecini silerdi; fid'ler zaten açık.
            return self.layer.getFeatures(request)
        request.combineFilterExpression(f"\"mpyy_tur\" = '{self.tur}'")
        return self.layer.getFeatures(request)

    def tur_nitelikleri(self, nitelik: dict) -> dict:
        """Türe ait sabit nitelikler: mpyy_tur, plan fonksiyonu, üst grup ve alt sınıf."""
        from .nip_birlesik import fonksiyon_satiri
        out = {"mpyy_tur": self.tur}
        satir = fonksiyon_satiri(self.tur, {**nitelik, "mpyy_tur": self.tur}, self.sinif)
        if satir:
            out.update({"fonksiyon": satir["fonksiyon"], "ust_grup": satir["detay_sinifi"],
                        "alt_sinif": satir["detay_alt_sinifi"]})
        return out

    def addFeature(self, feature, *args):
        from .nip_birlesik import fonksiyon_satiri
        fields = feature.fields()
        nitelik = {f.name(): feature[f.name()] for f in fields}
        feature.setAttribute(fields.indexOf("mpyy_tur"), self.tur)
        satir = fonksiyon_satiri(self.tur, nitelik, self.sinif)
        if satir:
            for alan, deger in (("fonksiyon", satir["fonksiyon"]), ("ust_grup", satir["detay_sinifi"]),
                                ("alt_sinif", satir["detay_alt_sinifi"])):
                if fields.indexOf(alan) >= 0:
                    feature.setAttribute(fields.indexOf(alan), deger)
        return self.layer.addFeature(feature, *args)


def _alt(katman):
    return getattr(katman, "layer", katman)


_TOPLU = [0]


class toplu_duzenleme:
    """Yol motorunun toplu yazımı: Kontrol hesapları askıda, "güncellemede uygula"
    varsayılanları kapalı.

    Her changeGeometry güncellemede uygulanan varsayılanlar için nesneyi bütün alanlarıyla
    okur; Kontrol sanal alanının çakışma ve sınır denetimleri her parça için yeniden
    hesaplanır. Çıkışta değişen ve eklenen nesnelerin son düzenleme tarihi bir kez yazılır,
    varsayılanlar geri yüklenir. İç içe kullanılabilir; yalnız en dıştaki etkilidir.
    """

    def __init__(self, katmanlar):
        self.katmanlar = []
        for k in katmanlar:
            if k is not None and all(_alt(k) is not x for x in self.katmanlar):
                self.katmanlar.append(_alt(k))

    def __enter__(self):
        _TOPLU[0] += 1
        self.dis = _TOPLU[0] == 1
        if not self.dis:
            return self
        from .nip_checks import kontrolleri_askiya_al
        self._askida = kontrolleri_askiya_al()
        self._askida.__enter__()
        self._eski = []
        self._degisen = {id(k): set() for k in self.katmanlar}
        self._baglar = []
        from qgis.core import QgsDefaultValue
        for k in self.katmanlar:
            for i in range(k.fields().count()):
                d = k.defaultValueDefinition(i)
                if d.isValid() and d.applyOnUpdate():
                    self._eski.append((k, i, d))
                    k.setDefaultValueDefinition(i, QgsDefaultValue(d.expression(), False))
            kume = self._degisen[id(k)]
            for sinyal in (k.geometryChanged, k.featureAdded):
                yuva = (lambda fid, *_a, kume=kume: kume.add(fid))
                sinyal.connect(yuva)
                self._baglar.append((sinyal, yuva))
        return self

    def __exit__(self, *_):
        _TOPLU[0] -= 1
        if not self.dis:
            return False
        for sinyal, yuva in self._baglar:
            try:
                sinyal.disconnect(yuva)
            except (TypeError, RuntimeError):
                pass
        from qgis.PyQt.QtCore import QDateTime
        simdi = QDateTime.currentDateTime()
        for k in self.katmanlar:
            i = k.fields().indexOf("son_tarih")
            if i < 0 or not k.isEditable():
                continue
            for fid in self._degisen[id(k)]:
                if _geometrisi(k, fid).isValid():
                    k.changeAttributeValue(fid, i, simdi)
        for k, i, d in self._eski:
            k.setDefaultValueDefinition(i, d)
        self._askida.__exit__(None, None, None)
        return False


def _kapali(center: QgsGeometry) -> bool:
    """Başı ve sonu aynı noktada olan (döngü) aks."""
    if center is None or center.isEmpty() or center.isMultipart():
        return False
    n = center.constGet().nCoordinates()
    return n > 3 and QgsPointXY(center.vertexAt(0)).distance(QgsPointXY(center.vertexAt(n - 1))) < 1e-6


def _side_buffer(center: QgsGeometry, distance: float, side) -> QgsGeometry:
    if _kapali(center):
        # Döngü aksında tek taraflı tampon halkanın içini de doldurur; yan, halkanın içi ya da
        # dışıdır. Saat yönünün tersine çizilen halkada sol yan içtir.
        halka = QgsGeometry.fromPolygonXY([[QgsPointXY(v) for v in center.asPolyline()]]).makeValid()
        tampon = center.buffer(distance, _SEGMENTS, CAP_FLAT, JOIN_MITER, _MITER_LIMIT)
        noktalar = center.asPolyline()
        alan2 = sum(a.x() * b.y() - b.x() * a.y() for a, b in zip(noktalar, noktalar[1:]))
        ic = (side == SIDE_LEFT) == (alan2 > 0)
        return tampon.intersection(halka, _HASSAS) if ic else tampon.difference(halka, _HASSAS)
    return center.singleSidedBuffer(distance, _SEGMENTS, side, JOIN_MITER, _MITER_LIMIT)


def _band(center: QgsGeometry, inner: float, outer: float, side) -> QgsGeometry | None:
    """Aksın bir yanında inner..outer uzaklıkları arasındaki şerit poligonu."""
    if outer - inner <= 1e-6:
        return None
    band = _side_buffer(center, outer, side)
    if inner > 1e-6:
        band = band.difference(_side_buffer(center, inner, side), _HASSAS)
    return band if _has_area(band) else None


def _union(geometries) -> QgsGeometry | None:
    parts = [g for g in geometries if g is not None and not g.isEmpty()]
    if not parts:
        return None
    return QgsGeometry.unaryUnion(parts) if len(parts) > 1 else QgsGeometry(parts[0])


def _has_area(geometry) -> bool:
    return geometry is not None and not geometry.isEmpty() and geometry.area() > _EPS_AREA


def _polygonal(geometry) -> QgsGeometry | None:
    """Fark işlemlerinden kalan çizgi/nokta artıklarını atar, yalnız alan parçalarını tutar."""
    if geometry is None or geometry.isEmpty():
        return None
    parts = [QgsGeometry(p) for p in geometry.asGeometryCollection()
             if p.type() == QgsWkbTypes.GeometryType.PolygonGeometry and p.area() > _EPS_AREA]
    if not parts:
        return None
    merged = QgsGeometry.collectGeometry(parts)
    merged.convertToMultiType()
    return merged


def _line_parts(geometry) -> list[QgsGeometry]:
    if geometry is None or geometry.isEmpty():
        return []
    merged = geometry.mergeLines() if geometry.isMultipart() else geometry
    out = []
    for part in merged.asGeometryCollection():
        if part.type() == QgsWkbTypes.GeometryType.LineGeometry and part.length() > _EPS_LENGTH:
            out.append(QgsGeometry(part))
    return out


def platform_uret(center: QgsGeometry, profil: YolProfili) -> dict:
    """Orta akstan platform bileşenlerini üretir (geometriler aksın KRS'sinde, metre).

    Dönüş: {"TasitYolu": poligon, "Refuj": poligon|None, "Kaldirim": poligon|None,
            "kenarlar": [sol kenar, sağ kenar]}
    """
    if profil.tek_yon:
        ic, yari = 0.0, profil.tasit_genisligi / 2.0
    else:
        ic, yari = profil.refuj / 2.0, profil.serit_sayisi * profil.serit_genisligi
    dis_sol = ic + yari + profil.sol_kaldirim
    dis_sag = ic + yari + profil.sag_kaldirim

    tasit = _union([_band(center, ic, ic + yari, SIDE_LEFT), _band(center, ic, ic + yari, SIDE_RIGHT)])
    refuj = _union([_band(center, 0.0, ic, SIDE_LEFT), _band(center, 0.0, ic, SIDE_RIGHT)])
    kaldirim = _union([
        _band(center, ic + yari, dis_sol, SIDE_LEFT),
        _band(center, ic + yari, dis_sag, SIDE_RIGHT),
    ])
    kenarlar = [
        center.offsetCurve(dis_sol, _SEGMENTS, JOIN_MITER, _MITER_LIMIT),
        center.offsetCurve(-dis_sag, _SEGMENTS, JOIN_MITER, _MITER_LIMIT),
    ]
    return {
        TASIT_YOLU: _polygonal(tasit),
        REFUJ: _polygonal(refuj),
        KALDIRIM: _polygonal(kaldirim),
        "kenarlar": [k for k in kenarlar if k is not None and not k.isEmpty()],
    }


def _features_near(layer, rect, attributes=None):
    """Kutudaki nesneler. attributes verilirse yalnız o sütunlar okunur; böylece
    katmandaki "Kontrol" sanal alanı boşuna hesaplanmaz."""
    request = QgsFeatureRequest().setFilterRect(rect)
    if attributes is not None:
        request.setSubsetOfAttributes(attributes, layer.fields())
    return [f for f in layer.getFeatures(request) if f.hasGeometry()]


def _geometrisi(layer, fid):
    """Nesne yalnız geometrisiyle: bütün sütunlarla okumak Kontrol sanal alanını hesaplatır
    (kayıtlı katmanda nesne başına ~50 ms)."""
    return next(_alt(layer).getFeatures(QgsFeatureRequest(fid).setNoAttributes()), QgsFeature())


def _set(feature, layer, name, value):
    index = layer.fields().indexOf(name)
    if index >= 0:
        feature.setAttribute(index, value)


def _new_feature(layer, geometry, attributes):
    """Katmanın varsayılan değerleriyle yeni nesne (çizen, ilk çizim, enkesit varsayılanları ...).

    Tür nitelikleri (birleşik şemada mpyy_tur ve plan fonksiyonu) önce verilir; varsayılanlar
    alan sırasıyla bu bağlamda hesaplanır, ör. ada kenarına Yolorta enkesit değeri yazılmaz.
    """
    from qgis.core import QgsVectorLayerUtils
    geometry = QgsGeometry(geometry)
    if QgsWkbTypes.isMultiType(layer.wkbType()):
        geometry.convertToMultiType()
    elif geometry.isMultipart():
        geometry.convertToSingleType()
    attributes = dict(attributes)
    if hasattr(layer, "tur_nitelikleri"):
        attributes.update(layer.tur_nitelikleri(attributes))
    gercek = _alt(layer)
    fields = gercek.fields()
    degerler = {fields.indexOf(ad): deger for ad, deger in attributes.items() if fields.indexOf(ad) >= 0}
    feature = QgsVectorLayerUtils.createFeature(gercek, geometry, degerler)
    fid = fields.indexOf("fid")
    if fid >= 0 and fid not in degerler:
        feature.setAttribute(fid, None)  # GeoPackage anahtarı kayıtta atanır
    return feature


class YolYazmaHatasi(RuntimeError):
    pass


def yol_ekle(center: QgsGeometry, profil: YolProfili, yolorta, diger, ada_kenari,
             yolorta_yaz: bool = True, komut: bool = True) -> dict:
    """Bir yolu üç MPYY katmanına yazar ve kavşakları çözer (bkz. _yol_ekle)."""
    with toplu_duzenleme([yolorta if yolorta_yaz else None, diger, ada_kenari]):
        return _yol_ekle(center, profil, yolorta, diger, ada_kenari, yolorta_yaz, komut)


def _yol_ekle(center: QgsGeometry, profil: YolProfili, yolorta, diger, ada_kenari,
              yolorta_yaz: bool = True, komut: bool = True) -> dict:
    """Bir yolu üç MPYY katmanına yazar ve kavşakları çözer.

    center katmanların KRS'sinde olmalı (üç katman aynı GeoPackage'tan, aynı
    KRS'de beklenir) ve KRS metre birimli izdüşümlü olmalıdır. Düzenleme
    kipinde olmayan katmanlar düzenlemeye açılır ve sonunda kaydedilir; zaten
    düzenlenen katmanlar düzenleme kipinde bırakılır (geri al kullanılabilir).
    Hata olursa bu çağrının açtığı katmanlardaki değişiklikler geri alınır.

    Dönüş: eklenen/değiştirilen nesne sayıları.
    """
    hatalar = profil.dogrula()
    if hatalar:
        raise ValueError(" ".join(hatalar))
    if center is None or center.isEmpty() or center.length() <= 0:
        raise ValueError("Orta aks boş.")
    katmanlar = [k for k in (yolorta if yolorta_yaz else None, diger, ada_kenari) if k is not None]
    for katman in katmanlar:
        crs = katman.crs()
        if crs.isGeographic():
            raise ValueError(f"{katman.name()} coğrafi KRS'de; yol ölçüleri metre olduğu için izdüşümlü KRS gerekir.")
        if crs != katmanlar[0].crs():
            raise ValueError("Yolorta, DigerYolNesneleri ve AdaKenari aynı KRS'de olmalı.")

    if center.isMultipart():
        parcalar = center.asGeometryCollection()
        if len(parcalar) != 1:
            raise ValueError("Orta aks tek parça çizgi olmalı.")
        center = QgsGeometry(parcalar[0])

    yeni = platform_uret(center, profil)
    if yeni[TASIT_YOLU] is None:
        raise ValueError("Taşıt yolu üretilemedi (orta aks geçersiz olabilir).")
    yeni_tum = _union([yeni[TASIT_YOLU], yeni[REFUJ], yeni[KALDIRIM]])
    kutu = yeni_tum.boundingBox()
    kutu.grow(1.0)

    # Birleşik şemada birden çok tür aynı katmandadır: düzenleme alttaki katmanda bir kez açılır.
    katmanlar = list({id(_alt(k)): _alt(k) for k in katmanlar}.values())
    acilan = []
    for katman in katmanlar:
        if not katman.isEditable():
            if not katman.startEditing():
                raise YolYazmaHatasi(f"{katman.name()} düzenlemeye açılamadı.")
            acilan.append(katman)
    if komut:  # yol ağı yeniden kurulurken bütün yollar tek geri alma adımıdır
        for katman in katmanlar:
            katman.beginEditCommand("MPYY yol platformu")
    komut_acik = komut

    sayac = {"Yolorta": 0, TASIT_YOLU: 0, REFUJ: 0, KALDIRIM: 0, "AdaKenari": 0,
             "degisen_platform": 0, "silinen_platform": 0, "degisen_kenar": 0}
    try:
        tip_index = diger.fields().indexOf(NESNE_TIP_ALANI)
        if tip_index < 0:
            raise YolYazmaHatasi(f"{diger.name()} katmanında {NESNE_TIP_ALANI} alanı yok.")
        var_olan = _features_near(diger, kutu, [NESNE_TIP_ALANI])
        eski_tasit = _union([f.geometry() for f in var_olan if f.attribute(tip_index) == TASIT_YOLU])
        eski_platform = _union([f.geometry() for f in var_olan])
        # Yol içi: taşıt yolu + refüj. Refüjlü yollar kesiştiğinde kavşak kutusu iki yolun
        # yol içlerinin ortak alanıdır; refüjler kavşakta kesilir, kutunun tamamı taşıt yoludur.
        eski_yol_ici = _union([f.geometry() for f in var_olan if f.attribute(tip_index) in (TASIT_YOLU, REFUJ)])
        yeni_yol_ici = _union([yeni[TASIT_YOLU], yeni[REFUJ]])
        kavsak_ici = None
        if eski_yol_ici is not None:
            # Var olan parçalar arasındaki sıfır kalınlıklı çatlak kutuyu ikiye bölmesin: bölünen
            # kutuda bordür köşelerinin bir kısmı reddedilir (refüjlü yolda, ağ kurulurken).
            kavsak_ici = _catlaksiz(_polygonal(yeni_yol_ici.intersection(eski_yol_ici, _HASSAS)))

        # Kavşaklar: iki yolun yol içlerinin kesiştiği kutular (refüj karesi dahil, tek kutu).
        kavsaklar = []
        if kavsak_ici is not None and profil.kose_yaricapi > 0:
            for parca in kavsak_ici.asGeometryCollection():
                if parca.type() == QgsWkbTypes.GeometryType.PolygonGeometry and parca.area() > 1.0 \
                        and eski_tasit is not None and parca.intersects(eski_tasit):
                    kavsaklar.append(QgsGeometry(parca))

        # 1. Yeni taşıt yolu (kavşak kutusu dahil) var olan taşıt yolundan çıkarılır: kutunun
        # var olan taşıt yolunda olmayan kısmı (refüjlerin kesiştiği kare) yeni taşıt yoluna girer.
        tasit = _union([yeni[TASIT_YOLU], kavsak_ici])
        if eski_tasit is not None:
            tasit = _polygonal(tasit.difference(eski_tasit, _HASSAS))

        # 2. Var olan kaldırım ve refüj, yeni yolun yol içinin (taşıt yolu + refüj) geçtiği yerde
        # açılır; yalnız taşıt yoluyla açılınca refüjün altına denk gelen kaldırım kavşakta kalırdı.
        acilacak = _union([tasit, yeni[REFUJ]])
        if acilacak is not None:
            for feature in var_olan:
                if feature.attribute(tip_index) == TASIT_YOLU or not feature.geometry().intersects(acilacak):
                    continue
                kalan = _polygonal(feature.geometry().difference(acilacak, _HASSAS))
                if kalan is None:
                    diger.deleteFeature(feature.id())
                    sayac["silinen_platform"] += 1
                elif abs(kalan.area() - feature.geometry().area()) > _EPS_AREA:
                    diger.changeGeometry(feature.id(), kalan)
                    sayac["degisen_platform"] += 1

        # 3. Yeni refüj var olan yol içinde ve kavşak kutusunda biter (burnu karşı yolun bordür
        # hizasında); yeni kaldırım var olan platformla ve yeni yol içiyle çakışmaz.
        refuj = yeni[REFUJ]
        engel = _union([eski_yol_ici, tasit])
        if refuj is not None and engel is not None:
            refuj = _polygonal(refuj.difference(engel, _HASSAS))
        kaldirim = yeni[KALDIRIM]
        engel = _union([eski_platform, tasit, refuj])
        if kaldirim is not None and engel is not None:
            kaldirim = _polygonal(kaldirim.difference(engel, _HASSAS))

        for tip, geometri in ((TASIT_YOLU, tasit), (REFUJ, refuj), (KALDIRIM, kaldirim)):
            if geometri is None:
                continue
            if not diger.addFeature(_new_feature(diger, geometri, {NESNE_TIP_ALANI: tip})):
                raise YolYazmaHatasi(f"{tip} eklenemedi.")
            sayac[tip] += 1

        # 4. Ada kenarları: yeni kenar karşı yolun platformunda, var olan kenar yeni platformda kesilir.
        if ada_kenari is not None:
            for feature in _features_near(ada_kenari, kutu, []):
                geometri = feature.geometry()
                if not geometri.intersects(yeni_tum):
                    continue
                parcalar = _line_parts(geometri.difference(yeni_tum, _HASSAS))
                if not parcalar:
                    ada_kenari.deleteFeature(feature.id())
                elif len(parcalar) == 1 and abs(parcalar[0].length() - geometri.length()) <= _EPS_LENGTH:
                    continue
                else:
                    ada_kenari.changeGeometry(feature.id(), _single_like(ada_kenari, parcalar[0]))
                    tam = _alt(ada_kenari).getFeature(feature.id())
                    for parca in parcalar[1:]:
                        ek = QgsFeature(tam)
                        ek.setGeometry(_single_like(ada_kenari, parca))
                        _clear_fid(ek, ada_kenari)
                        ada_kenari.addFeature(ek)
                sayac["degisen_kenar"] += 1
            for kenar in yeni["kenarlar"]:
                parcalar = _line_parts(kenar.difference(eski_platform, _HASSAS) if eski_platform is not None else kenar)
                for parca in parcalar:
                    ozellik = {"AdaKenariCizgiTip": ADA_KENARI_TIPI, "CizgiKalinligi": ADA_KENARI_KALINLIK}
                    if not ada_kenari.addFeature(_new_feature(ada_kenari, parca, ozellik)):
                        raise YolYazmaHatasi("AdaKenari eklenemedi.")
                    sayac["AdaKenari"] += 1

        # 5. Kavşak köşeleri yuvarlanır (bordür ve ada kenarı eş merkezli yaylar).
        kaldirim_ort = (profil.sol_kaldirim + profil.sag_kaldirim) / 2.0
        for kutu_k in kavsaklar:
            sonuc = kavsak_yuvarla(diger, ada_kenari, kutu_k, profil.kose_yaricapi, kaldirim_ort)
            sayac["kavsak"] = sayac.get("kavsak", 0) + 1
            sayac["kose_alani"] = round(sayac.get("kose_alani", 0.0) + sonuc["eklenen_alan"], 2)
            sayac["bordur_kose"] = sayac.get("bordur_kose", 0) + sonuc["bordur"]

        if yolorta_yaz and yolorta is not None:
            ozellik = {"YolTip": profil.yol_tipi, "YolGenisligi": round(profil.toplam_genislik, 2),
                       "SolSeritSayisi": profil.serit_sayisi,
                       "SagSeritSayisi": 0 if profil.tek_yon else profil.serit_sayisi,
                       "SeritGenisligi": profil.serit_genisligi,
                       "RefujGenisligi": 0.0 if profil.tek_yon else profil.refuj,
                       "SolKaldirimGenisligi": profil.sol_kaldirim,
                       "SagKaldirimGenisligi": profil.sag_kaldirim,
                       "KoseYaricapi": profil.kose_yaricapi}
            if not yolorta.addFeature(_new_feature(yolorta, center, ozellik)):
                raise YolYazmaHatasi("Yolorta eklenemedi.")
            sayac["Yolorta"] += 1

        if komut:
            for katman in katmanlar:
                katman.endEditCommand()
        komut_acik = False
        for katman in acilan:
            if not katman.commitChanges():
                raise YolYazmaHatasi(f"{katman.name()} kaydedilemedi: " + "; ".join(katman.commitErrors()))
    except Exception:
        if komut_acik:
            for katman in katmanlar:
                katman.destroyEditCommand()
        for katman in acilan:
            if katman.isEditable():
                katman.rollBack()
        raise

    for katman in katmanlar:
        katman.triggerRepaint()
    return sayac


def _single_like(layer, geometry):
    geometry = QgsGeometry(geometry)
    if QgsWkbTypes.isMultiType(layer.wkbType()):
        geometry.convertToMultiType()
    return geometry


def _clear_fid(feature, layer):
    index = layer.fields().indexOf("fid")
    if index >= 0:
        feature.setAttribute(index, None)


# ---------------------------------------------------------------------------
# Kavşak köşesi
# ---------------------------------------------------------------------------
_ARC_SEGMENTS = 16


def _closing(geometry: QgsGeometry, radius: float) -> QgsGeometry:
    """Morfolojik kapanış: içbükey köşeleri radius yarıçaplı yayla doldurur, dışbükeyleri korur."""
    return geometry.buffer(radius, _ARC_SEGMENTS).buffer(-radius, _ARC_SEGMENTS)


def _pieces(geometry, min_area=0.5, kil=0.0):
    """Poligon parçaları. kil > 0 ise önce açılış: eğik kenarlarda kapanışın bıraktığı kıl
    inceliğindeki şeritler köşe dolgusunu bölge sınırına bağlamasın."""
    if geometry is None or geometry.isEmpty():
        return []
    if kil > 0:
        geometry = geometry.buffer(-kil, 2, CAP_FLAT, JOIN_MITER, 4.0).buffer(kil, 2, CAP_FLAT, JOIN_MITER, 4.0)
    return [QgsGeometry(p) for p in geometry.asGeometryCollection()
            if p.type() == QgsWkbTypes.GeometryType.PolygonGeometry and p.area() >= min_area]


def _catlaksiz(geometry):
    """1 cm'lik kapanış (köşeler sivri kalır): birleşen parçalar arasında kalan sıfır kalınlıklı
    çatlakları kapatır. Çatlak sınır çizgisi olarak görünür ve ada kenarı kolunu "sınırda"
    gösterip silinmesini engeller."""
    if geometry is None or geometry.isEmpty():
        return geometry
    kapali = _polygonal(geometry.buffer(0.01, 2, CAP_FLAT, JOIN_MITER, 4.0).buffer(-0.01, 2, CAP_FLAT, JOIN_MITER, 4.0))
    # Kapanış yalnız santimlik çatlakları kapatır, alan kaybettirmez. GEOS tamponu karmaşık
    # birleşimlerde parça düşürebilir (bükülen yolda kavşakta 9700 m² kayboldu): o zaman
    # birleşim olduğu gibi kullanılır.
    if kapali is None or not kapali.isGeosValid() or kapali.area() < geometry.area() - max(0.5, 1e-4 * geometry.area()):
        return geometry
    return kapali


def _kirp(geometry, kutu):
    """Geometrinin kutudaki kısmı. Uzun bir yolun ya da birleşmiş ağın bütün poligonu
    yerine yalnız kavşak çevresi tamponlanır, birleştirilir; sonuç kutunun içinde aynıdır."""
    if geometry is None or geometry.isEmpty():
        return None
    if kutu.contains(geometry.boundingBox()):
        return geometry
    if not kutu.intersects(geometry.boundingBox()):
        return None
    return _polygonal(geometry.intersection(QgsGeometry.fromRect(kutu), _HASSAS))


def _kesisim(a: QgsGeometry, b: QgsGeometry) -> QgsGeometry | None:
    """a ile b'nin ortak alanı, GEOS sağlamlık hatasına karşı korumalı.

    Eğik kavşakta bordür dolgusu ile platformun kesişimi, dolgu platformun içindeyken
    alansız dönebiliyor (aynı geometriler ızgaraya oturtulunca doğru çıkıyor). Sonuç a'dan
    küçükse 1 µm, 0,1 mm ve 1 mm ızgarada yeniden hesaplanır, en büyüğü alınır.
    """
    sonuc = _polygonal(a.intersection(b, _HASSAS))
    alan = sonuc.area() if sonuc is not None else 0.0
    for adim in (1e-6, 1e-4, 1e-3):
        if alan >= a.area() - _EPS_AREA:
            break
        izgara = _polygonal(a.snappedToGrid(adim, adim).intersection(b.snappedToGrid(adim, adim), _HASSAS))
        if izgara is not None and izgara.area() > alan + _EPS_AREA:
            sonuc, alan = izgara, izgara.area()
    return sonuc


def _merge_into(layer, features, piece, prefer_types, tip_index):
    """Parçayı, en uzun ortak kenarı paylaştığı tercih edilen türdeki nesneye katar."""
    best, best_len = None, 0.0
    edge = QgsGeometry(piece.constGet().boundary())
    yakin = piece.boundingBox()
    yakin.grow(1.0)
    for wanted in prefer_types:
        for feature in features:
            if feature.attribute(tip_index) != wanted:
                continue
            kirpik = _kirp(feature.geometry(), yakin)
            if kirpik is None:
                continue
            shared = edge.intersection(kirpik.buffer(0.01, 2), _HASSAS).length()
            if shared > best_len:
                best, best_len = feature, shared
        if best is not None:
            break
    if best is None:
        return False
    merged = _catlaksiz(_polygonal(QgsGeometry.unaryUnion([best.geometry(), piece])))
    if merged is None:
        return False
    layer.changeGeometry(best.id(), merged)
    best.setGeometry(merged)
    return True


def _corner_fill(parca: QgsGeometry, kavsak: QgsGeometry, yaricap: float, temas: float,
                 bolge_siniri: QgsGeometry | None = None) -> bool:
    """Kapanış dolgusu gerçek bir köşe dolgusu mu?

    Köşe dolgusu kavşak kutusuna bitişiktir (bordür dolgusu kutunun köşesine,
    ada köşesi dolgusu kaldırım genişliği kadar ötesine değer) ve alanı açıya
    bağlıdır: 90°'de r²(1 - π/4) ≈ 0,21 r², 30°'de ≈ 2,4 r², 23°'de ≈ 4 r². Kavşağa
    değmeyen ya da 4 r²'den büyük dolgular, yakın iki yol arasındaki dar adayı ya da yakın
    yol uçlarını yutan kapanış artıklarıdır ve kabul edilmez. Gerçek köşe dolgusu
    kavşak bölgesinin içinde kalır; bölge sınırına dayanan dolgu, dar bir adayı
    bölge boyunca yutan kapanıştır.
    """
    if bolge_siniri is not None and parca.intersects(bolge_siniri):
        return False
    return parca.area() <= 4.0 * yaricap * yaricap and parca.intersects(kavsak.buffer(temas, 4))


def _centikler(geom: QgsGeometry, kavsak: QgsGeometry, bolge: QgsGeometry, bolge_siniri, sinir: float) -> list:
    """Kavşak kutusuna değen üçgen çentikleri (düz uçların buluştuğu dış köşe) paralelkenara tamamlar."""
    if geom is None:
        return []
    kabuk = geom.intersection(bolge, _HASSAS).convexHull()
    kabuk_siniri = QgsGeometry(kabuk.constGet().boundary())
    out = []
    for parca in _pieces(kabuk.difference(geom, _HASSAS)):
        if parca.area() > sinir or parca.intersects(bolge_siniri) or not parca.intersects(kavsak.buffer(0.5, 4)):
            continue
        sade = parca.simplify(0.01)  # vertices() geçici geometride sarkan işaretçi bırakır
        noktalar = [QgsPointXY(v) for v in sade.vertices()][:-1]
        if len(noktalar) != 3:
            continue
        # Çentiğin iç köşesi dışbükey kabuğun sınırında olmayan köşedir.
        noktalar.sort(key=lambda n: QgsGeometry.fromPointXY(n).distance(kabuk_siniri))
        a, b, v = noktalar
        d = QgsPointXY(a.x() + b.x() - v.x(), a.y() + b.y() - v.y())
        dortgen = _polygonal(QgsGeometry.fromPolygonXY([[v, a, d, b, v]]).makeValid())
        if dortgen is not None and dortgen.area() <= 2.0 * sinir:
            out.append(_polygonal(dortgen.difference(geom, _HASSAS)) or parca)
    return out


def kavsak_yuvarla(diger, ada_kenari, kavsak: QgsGeometry, kose_yaricapi: float, kaldirim: float) -> dict:
    """Bir kavşağın köşelerini yuvarlar. Katmanlar düzenleme kipinde olmalı.

    kavsak: iki taşıt yolunun ortak alanı (kavşak kutusu). Kutunun çevresindeki
    bölgede taşıt yolu bordür yarıçapı (köşe yarıçapı + kaldırım) ile, platformun
    tamamı köşe yarıçapı ile kapanır (eş merkezli yaylar). Bordür dolgusu
    kaldırımdan alınıp taşıt yoluna, ada köşesi dolgusu kaldırıma (kaldırım
    yoksa taşıt yoluna) katılır. Ada kenarlarında köşe kolları silinir, yerine
    köşe yayı eklenir ve kollarla tek çizgide birleştirilir.
    """
    tip_index = diger.fields().indexOf(NESNE_TIP_ALANI)
    rb = float(kose_yaricapi)
    kaldirim = max(0.0, float(kaldirim))
    rc = rb + kaldirim
    box = kavsak.boundingBox()
    diag = (box.width() ** 2 + box.height() ** 2) ** 0.5
    # Bölge dar açılı köşelerin teğet noktalarını da içerir (25°'de köşeden ~4,5 R).
    bolge = kavsak.centroid().buffer(diag / 2.0 + 5.0 * rc + kaldirim + 3.0, 64)
    bolge_siniri = QgsGeometry(bolge.constGet().boundary()).buffer(0.05, 2)
    alan = bolge.boundingBox()
    alan.grow(2.0 * rc + 1.0)
    sonuc = {"eklenen_alan": 0.0, "bordur": 0, "kose": 0, "reddedilen": 0}

    feats = _features_near(diger, alan, [NESNE_TIP_ALANI])
    # Hesap bölgenin çevresinde (alan kutusu) yapılır: kapanış bölge içinde kutu kenarından en
    # az 2 rc uzaktaki geometriye bakar, sonuç kutunun tamamıyla aynıdır.
    # Refüj taşıt yoluyla birlikte kapanır; yoksa bölünmüş yolda refüj boşluğu dolardı.
    yol_ici = _union([_kirp(f.geometry(), alan) for f in feats if f.attribute(tip_index) in (TASIT_YOLU, REFUJ)])
    tum = _union([_kirp(f.geometry(), alan) for f in feats])
    if yol_ici is None or tum is None:
        return sonuc
    tum_once = tum

    # 0. Dış köşe çentiği: iki yol aynı noktada düz uçla bittiğinde (L kavşak) dış köşede
    # boşluk kalır; kapanış onu içe oyuk bir yayla doldururdu. Çentik paralelkenara
    # tamamlanır: platformunki kaldırıma, taşıt yolununki taşıt yoluna katılır, köşe sivri kalır.
    sinir = max(rb * rb, box.width() * box.height())
    koseler = _centikler(tum, kavsak, bolge, bolge_siniri, sinir)
    if koseler:
        tum = _union([tum] + koseler)
    ty_centik = _centikler(yol_ici, kavsak, bolge, bolge_siniri, sinir)
    if ty_centik:
        yol_ici = _union([yol_ici] + ty_centik)

    # 1. Ada köşesi: özgün platformun kapanışı (R). Bordürden önce hesaplanır; bordür dolgusu
    # dar açıda ada köşesinin ötesine taşar ve ondan sonra hesaplanan ada yayı kaybolurdu.
    for parca in _pieces(_closing(tum, rb).intersection(bolge, _HASSAS).difference(tum, _HASSAS), kil=0.02):
        if not _corner_fill(parca, kavsak, rb, rc + kaldirim + 1.0, bolge_siniri):
            sonuc["reddedilen"] += 1
            continue
        koseler.append(parca)
    son_platform = _union([tum] + koseler)

    # 2. Bordür: taşıt yolu + refüj kapanışı (R + kaldırım, eş merkezli). Yalnız ada köşesi
    # yuvarlanan köşede; kaldırım yoksa iki yay aynıdır. Dolgu ada yayının içinde kalır.
    bordurler = [p for p in (_polygonal(c.intersection(tum, _HASSAS)) for c in ty_centik) if p is not None]
    for parca in _pieces(_closing(yol_ici, rc).intersection(bolge, _HASSAS).difference(yol_ici, _HASSAS), kil=0.02):
        yakin = kaldirim <= 0 or any(parca.distance(k) <= kaldirim + 0.5 for k in koseler)
        if not yakin or not _corner_fill(parca, kavsak, rc, 0.5, bolge_siniri):
            sonuc["reddedilen"] += 1
            continue
        parca = _kesisim(parca, son_platform)
        if parca is not None:
            bordurler.append(parca)

    # Yazım: ada köşesi dolgusu kaldırıma (kaldırım yoksa taşıt yoluna); bordür dolgusu
    # kaldırımdan alınıp taşıt yoluna katılır.
    for parca in koseler:
        if _merge_into(diger, feats, parca, (KALDIRIM, TASIT_YOLU), tip_index):
            sonuc["kose"] += 1
    for parca in bordurler:
        for feature in feats:
            if feature.attribute(tip_index) != KALDIRIM or not feature.hasGeometry()                     or not feature.geometry().intersects(parca):
                continue
            kalan = _polygonal(feature.geometry().difference(parca, _HASSAS))
            if kalan is None:
                diger.deleteFeature(feature.id())
                feature.setGeometry(QgsGeometry())
            else:
                diger.changeGeometry(feature.id(), kalan)
                feature.setGeometry(kalan)
        feats = [f for f in feats if f.hasGeometry() and not f.geometry().isEmpty()]
        if _merge_into(diger, feats, parca, (TASIT_YOLU,), tip_index):
            sonuc["bordur"] += 1
    feats = [f for f in feats if f.hasGeometry() and not f.geometry().isEmpty()]
    tum = _union([_kirp(f.geometry(), alan) for f in feats])
    sonuc["eklenen_alan"] = tum.area() - tum_once.area()
    if _ERTELENEN[0] is not None:
        _ERTELENEN[0].append(bolge)  # yol ağı kurulurken birleştirme sonda bir kez yapılır
        sonuc["birlesen"] = 0
    else:
        sonuc["birlesen"] = _kavsakta_birlestir(diger, feats, tip_index, bolge)

    if ada_kenari is not None:
        _ada_kenari_yuvarla(ada_kenari, tum, tum_once, koseler, bolge)
    return sonuc


_ERTELENEN = [None]  # yol ağı kurulurken kavşak bölgeleri; birleştirme sonda


def _ertelenenleri_birlestir(diger, bolgeler) -> int:
    """Ağ kurulurken ertelenen birleştirme: bütün kavşak bölgelerinde bir kez.

    Kavşakta birleşen parçalar ağ boyunca zincirlenir; her kavşakta birleştirilince taşıt
    yolu bütün ağı kaplayan tek poligona dönüşür ve sonraki her kavşak onu yeniden
    tamponlar (30 aks, 225 kavşakta 220 s). Parçalar kurma boyunca yol başına kalır.
    """
    if not bolgeler:
        return 0
    bolge = QgsGeometry.unaryUnion(bolgeler)
    tip_index = diger.fields().indexOf(NESNE_TIP_ALANI)
    feats = _features_near(diger, bolge.boundingBox(), [NESNE_TIP_ALANI])
    return _kavsakta_birlestir(diger, feats, tip_index, bolge)


def _kavsakta_birlestir(diger, feats, tip_index, bolge) -> int:
    """Kavşak bölgesinde birbirine değen aynı türden parçaları tek poligonda birleştirir.

    Kavşak kutusu bir yolun, ağız ve köşe dolguları öbür yolların taşıt yoluna ya da
    kaldırımına kalır; ayrı nesneler oldukları için kavşağın içinde parça sınırları
    çizgi olarak görünür. Birleşen nesnelerden ilki kalır, diğerleri silinir.
    """
    silinen = 0
    for tip in (TASIT_YOLU, KALDIRIM, REFUJ):
        grup = [f for f in feats if f.hasGeometry() and not f.geometry().isEmpty()
                and f.attribute(tip_index) == tip and f.geometry().intersects(bolge)]
        if len(grup) < 2:
            continue
        birlesim = QgsGeometry.unaryUnion([f.geometry() for f in grup])
        for parca in birlesim.asGeometryCollection():
            uyeler = []
            hepsi_icinde = True
            for f in grup:
                ortak = f.geometry().intersection(parca, _HASSAS).area()
                if ortak > _EPS_AREA:
                    uyeler.append(f)
                    hepsi_icinde = hepsi_icinde and ortak >= f.geometry().area() - _EPS_AREA
            if len(uyeler) < 2:
                continue
            # Üyeler bu parçanın içindeyse birleşimleri parçanın kendisidir.
            if hepsi_icinde:
                birlesen = _polygonal(parca)
            else:
                birlesen = _polygonal(QgsGeometry.unaryUnion([f.geometry() for f in uyeler]))
            yeni = _catlaksiz(birlesen)
            if yeni is None:
                continue
            diger.changeGeometry(uyeler[0].id(), yeni)
            uyeler[0].setGeometry(yeni)
            for f in uyeler[1:]:
                diger.deleteFeature(f.id())
                f.setGeometry(QgsGeometry())
                silinen += 1
    return silinen


def _ada_kenari_yuvarla(ada_kenari, platform: QgsGeometry, platform_once: QgsGeometry, koseler, bolge) -> None:
    """Köşe kollarını siler, köşe yaylarını ekler ve kollarla birleştirir.

    Kollar yeni platformun içinde kaldığı için 2 cm içe daraltılmış platformla
    farkı alınarak silinir; sınırda kalan kenarlar ve yol uçları dokunulmaz.
    Yay, köşe dolgusunun eski platforma değmeyen kenarıdır.
    """
    ic = _catlaksiz(platform).buffer(-0.02, 4)
    kutu = bolge.boundingBox()
    for feature in _features_near(ada_kenari, kutu, []):
        geometri = feature.geometry()
        if not geometri.intersects(ic):
            continue
        parcalar = _line_parts(geometri.difference(ic, _HASSAS))
        if not parcalar:
            ada_kenari.deleteFeature(feature.id())
            continue
        ada_kenari.changeGeometry(feature.id(), _single_like(ada_kenari, parcalar[0]))
        tam = _alt(ada_kenari).getFeature(feature.id()) if len(parcalar) > 1 else None
        for parca in parcalar[1:]:
            ek = QgsFeature(tam)
            ek.setGeometry(_single_like(ada_kenari, parca))
            _clear_fid(ek, ada_kenari)
            ada_kenari.addFeature(ek)

    eski = platform_once.buffer(0.02, 4)
    for kose in koseler:
        sinir = QgsGeometry(kose.constGet().boundary())
        for yay in _line_parts(sinir.difference(eski, _HASSAS)):
            n = yay.constGet().nCoordinates()
            uclar = [QgsGeometry.fromPointXY(QgsPointXY(yay.vertexAt(0))),
                     QgsGeometry.fromPointXY(QgsPointXY(yay.vertexAt(n - 1)))]
            ara = yay.boundingBox()
            ara.grow(0.5)
            # Yay önce bir ucundaki, sonra öbür ucundaki kola ikili olarak eklenir.
            hedef = None
            for uc in uclar:
                for f in _features_near(ada_kenari, ara, []):
                    if hedef is not None and f.id() == hedef.id():
                        continue
                    if f.geometry().distance(uc) > 0.3:
                        continue
                    parcalar = [hedef.geometry() if hedef is not None else yay, f.geometry()]
                    birlesik = _join_lines(parcalar, tol=0.3)
                    if birlesik is None:
                        continue
                    if hedef is None:
                        ada_kenari.changeGeometry(f.id(), _single_like(ada_kenari, birlesik))
                        hedef = _geometrisi(ada_kenari, f.id())
                    else:
                        ada_kenari.changeGeometry(hedef.id(), _single_like(ada_kenari, birlesik))
                        ada_kenari.deleteFeature(f.id())
                        hedef = _geometrisi(ada_kenari, hedef.id())
                    break
            if hedef is not None:
                # Yollarla çevrili adanın son köşesi: çizginin iki ucu buluşur, halka kapanır.
                halka = hedef.geometry().asPolyline() if not hedef.geometry().isMultipart() else []
                if len(halka) > 3 and 0 < halka[0].distance(halka[-1]) <= 0.3:
                    ada_kenari.changeGeometry(hedef.id(), _single_like(
                        ada_kenari, QgsGeometry.fromPolylineXY(halka + [halka[0]])))
                continue
            ozellik = {"AdaKenariCizgiTip": ADA_KENARI_TIPI, "CizgiKalinligi": ADA_KENARI_KALINLIK}
            ada_kenari.addFeature(_new_feature(ada_kenari, yay, ozellik))
    # Kesme ve birleştirmeden kalan santimlik kenar artıkları
    for feature in _features_near(ada_kenari, kutu, []):
        if feature.geometry().length() < 0.5:
            ada_kenari.deleteFeature(feature.id())


def _join_lines(lines, tol: float = 0.01):
    """Uçları tol içinde çakışan çizgileri köşe listesi üzerinden tek çizgiye zincirler.

    unaryUnion + mergeLines büyük koordinatlarda (TM, 10^6 m) milimetre altı uç
    farklarını birleştiremez; burada uçlar doğrudan eşlenir. Hepsi tek zincire
    girmezse None döner.
    """
    def pts(g):
        return [QgsPointXY(p) for p in (g.asPolyline() if not g.isMultipart() else g.asMultiPolyline()[0])]

    if any(g.isMultipart() and len(g.asMultiPolyline()) != 1 for g in lines):
        return None
    chain = pts(lines[0])
    rest = [pts(g) for g in lines[1:]]
    while rest:
        for i, other in enumerate(rest):
            if other[0].distance(chain[-1]) <= tol:
                chain = chain + other[1:]
            elif other[-1].distance(chain[-1]) <= tol:
                chain = chain + other[::-1][1:]
            elif other[-1].distance(chain[0]) <= tol:
                chain = other[:-1] + chain
            elif other[0].distance(chain[0]) <= tol:
                chain = other[::-1][:-1] + chain
            else:
                continue
            rest.pop(i)
            break
        else:
            return None
    return QgsGeometry.fromPolylineXY(chain)


# ---------------------------------------------------------------------------
# Ada kenarlarından imar adaları
# ---------------------------------------------------------------------------
def _kirintisiz(geometry, en_az=50.0):
    """Ada parçalarından 50 m²'den küçük kırıntıları atar (Kontrol: 'çok küçük parça')."""
    if geometry is None:
        return None
    parcalar = [QgsGeometry(p) for p in geometry.asGeometryCollection() if p.area() >= en_az]
    if not parcalar:
        return None
    out = QgsGeometry.collectGeometry(parcalar)
    out.convertToMultiType()
    return out


def adalari_olustur(ada_kenari, diger, sinir: QgsGeometry | None = None, mevcut: QgsGeometry | None = None,
                    secili: QgsGeometry | None = None, kutu=None) -> dict:
    """Ada kenarlarının çevrelediği alanları imar adası poligonu olarak döndürür.

    Ada kenarları (varsa plan onama sınırının kenarıyla birlikte) düğümlenip
    poligonlaştırılır. Yol platformundan (DigerYolNesneleri) oluşan parçalar
    atılır; kalan adadan platformla ortak kısım çıkarılır, ada ile yol bindirmez.
    Sınır verilirse yalnız sınırın içindeki adalar alınır. Yol ağının kenarında
    açık kalan adalar ancak sınırla kapanır; hiç ada kenarına değmeyen parça (yalnız
    sınırla çevrili alan) ada sayılmaz. ``mevcut``: daha önce çizilmiş adalar; alanının
    yarısından fazlası bunlarla örtüşen ada üretilmez, daha azı örtüşüyorsa ortak kısım çıkarılır.

    ``secili``: seçili ada kenarları; verilirse yalnız bunlara değen adalar üretilir.

    ``kutu``: verilirse yalnız tamamı bu dikdörtgenin içinde kalan adalar aranır (yerel
    yeniden kurma); kenarlar ve platform kutuya kırpılır.

    Dönüş: {"adalar": [poligon], "yol": atılan yol parçası, "mevcut": atlanan ada}
    """
    if kutu is None:
        cizgiler = [f.geometry() for f in ada_kenari.getFeatures() if f.hasGeometry()]
        platform = _union([f.geometry() for f in diger.getFeatures() if f.hasGeometry()])
    else:
        dikdortgen = QgsGeometry.fromRect(kutu)
        cizgiler = [g for g in (f.geometry().intersection(dikdortgen, _HASSAS) for f in _features_near(ada_kenari, kutu, []))
                    if not g.isEmpty()]
        platform = _union([_kirp(f.geometry(), kutu) for f in _features_near(diger, kutu, [])])
    kenarlar = _union(cizgiler).buffer(0.05, 2) if cizgiler else None
    sonuc = {"adalar": [], "yol": 0, "mevcut": 0, "mevcut_adalar": []}

    gorulen = []  # aynı ada hem delikten hem kenarlardan bulunur; bir kez sayılır

    secim = secili.buffer(0.5, 2) if secili is not None and not secili.isEmpty() else None

    def ekle(aday):
        """Adayı mevcut ve önceden bulunan adalarla karşılaştırıp ekler."""
        if secim is not None and QgsGeometry(aday.constGet().boundary()).intersection(secim, _HASSAS).length() < 1.0:
            return
        for onceki in gorulen:
            if aday.intersects(onceki) and aday.intersection(onceki, _HASSAS).area() > 0.5 * min(aday.area(), onceki.area()):
                return
        gorulen.append(aday)
        if mevcut is not None and aday.intersects(mevcut):
            if aday.intersection(mevcut, _HASSAS).area() > 0.5 * aday.area():
                sonuc["mevcut"] += 1
                sonuc["mevcut_adalar"].append(aday)
                return
            # Önceden çizilmiş adayla kısmen örtüşen parça: yalnız boş kalan kısım ada olur.
            aday = _polygonal(aday.difference(mevcut, _HASSAS))
            if aday is None:
                return
        sonuc["adalar"].append(aday)

    # 1. Yollarla tamamen çevrili adalar: platformun içindeki delikler. Ada kenarı halkasının
    # kusursuz birleşmesine bağlı değildir; ada platformla aynı sınırı paylaşır.
    if platform is not None:
        kapali = platform.buffer(0.05, 2, CAP_FLAT, JOIN_MITER, 4.0).buffer(-0.05, 2, CAP_FLAT, JOIN_MITER, 4.0)
        for parca in kapali.asGeometryCollection():
            if parca.type() != QgsWkbTypes.GeometryType.PolygonGeometry:
                continue
            halkalar = parca.asPolygon()
            for halka in halkalar[1:]:
                delik = QgsGeometry.fromPolygonXY([halka])
                if delik.area() < 1.0:
                    continue
                aday = delik.buffer(0.05, 2, CAP_FLAT, JOIN_MITER, 4.0).difference(platform, _HASSAS)
                if sinir is not None and not sinir.isEmpty():
                    if not sinir.buffer(0.05, 2).contains(delik.pointOnSurface()):
                        continue
                    aday = aday.intersection(sinir, _HASSAS)
                aday = _kirintisiz(_polygonal(aday))
                if aday is not None:
                    ekle(aday)
    if sinir is not None and not sinir.isEmpty():
        for parca in sinir.asGeometryCollection():
            if parca.type() == QgsWkbTypes.GeometryType.PolygonGeometry:
                cizgiler.append(QgsGeometry(parca.constGet().boundary()))
    # 2. Ada kenarı ve plan sınırının çevrelediği adalar (yol ağının kenarı sınırla kapanır).
    if not cizgiler:
        return sonuc
    dugumlu = QgsGeometry.unaryUnion(cizgiler)
    ic_sinir = sinir.buffer(0.05, 2) if sinir is not None and not sinir.isEmpty() else None
    for parca in QgsGeometry.polygonize([dugumlu]).asGeometryCollection():
        aday = QgsGeometry(parca)
        alan = aday.area()
        if alan < 1.0:
            continue
        if ic_sinir is not None and not ic_sinir.contains(aday.pointOnSurface()):
            continue
        if platform is not None and aday.intersects(platform) and aday.intersection(platform, _HASSAS).area() > 0.5 * alan:
            sonuc["yol"] += 1
            continue
        # Ada kenarı ile platform sınırı arasında santimlik kıl boşluk kalmasın: ada 5 cm
        # genişletilip platform ve sınır dışı çıkarılır, ada ile yol ortak sınırı paylaşır.
        aday = aday.buffer(0.05, 2, CAP_FLAT, JOIN_MITER, 4.0)
        if platform is not None:
            aday = aday.difference(platform, _HASSAS)
        if sinir is not None and not sinir.isEmpty():
            aday = aday.intersection(sinir, _HASSAS)
        aday = _polygonal(aday)
        if aday is None:
            continue
        aday = _kirintisiz(aday)
        if aday is None:
            continue
        # Ada en az bir kenarından ada kenarıyla sınırlanır; yalnız plan sınırıyla çevrili alan ada değildir.
        if kenarlar is None or QgsGeometry(aday.constGet().boundary()).intersection(kenarlar, _HASSAS).length() < 1.0:
            continue
        ekle(aday)
    return sonuc


# ---------------------------------------------------------------------------
# Yol ağını akslardan yeniden kurma (yol düzenlenince platform, kavşak ve adalar izler)
# ---------------------------------------------------------------------------
def _ortusme(a: QgsGeometry, b: QgsGeometry) -> float:
    """Kesişim / birleşim (IoU): iki alanın ne kadar aynı olduğu, 0-1."""
    if a is None or b is None or not a.intersects(b):
        return 0.0
    kesisim = a.intersection(b, _HASSAS).area()
    birlesim = a.area() + b.area() - kesisim
    return kesisim / birlesim if birlesim > 0 else 0.0


def _ada_katmanlari(adalar) -> list:
    """Ada katmanları listesi: tek katman (birleşik şemada alan katmanı) ya da resmî şemanın
    fonksiyon tabloları ve "İmar Adaları" ara katmanı."""
    if adalar is None:
        return []
    return [k for k in (adalar if isinstance(adalar, (list, tuple)) else [adalar]) if k is not None]


def _adalari_bagla(adalar, ada_suzgeci, ada_kenari, diger, sinir, pencere=None):
    """Önceki ağın blokları ve onlara bağlı adalar (düzenlemeden önceki platformla).

    Dönüş: (bagli: (katman sırası, fid) -> eski blok, kesilecek: bloğa denk gelmeyen adalar,
    kutu). ``pencere`` verilirse yalnız ona değen adalar.
    """
    bagli, kesilecek, kutu = {}, [], None
    adaylar = []
    for no, katman in enumerate(_ada_katmanlari(adalar)):
        istek = QgsFeatureRequest().setSubsetOfAttributes([])
        if ada_suzgeci:
            istek.setFilterExpression(ada_suzgeci)
        if pencere is not None:
            istek.setFilterRect(pencere.boundingBox())
        adaylar += [((no, f.id()), f.geometry()) for f in katman.getFeatures(istek)
                    if f.hasGeometry() and (pencere is None or f.geometry().intersects(pencere))]
    if pencere is not None:
        # Pencereye değen bloklar pencerenin ve ona değen adaların kutusundan taşmaz: yol
        # silinince birleşen blok iki eski bloğun birleşimidir.
        kutu = pencere.boundingBox()
        for _anahtar, g in adaylar:
            kutu.combineExtentWith(g.boundingBox())
        kutu.grow(10.0)
    eski_bloklar = adalari_olustur(ada_kenari, diger, sinir, kutu=kutu)["adalar"] if adaylar else []
    for anahtar, g in adaylar:
        en_iyi = max(eski_bloklar, key=lambda b: _ortusme(g, b), default=None)
        if en_iyi is not None and _ortusme(g, en_iyi) > 0.9:
            bagli[anahtar] = en_iyi
        else:
            kesilecek.append(anahtar)
    return bagli, kesilecek, kutu


def _duzenlenecek_ada_katmanlari(adalar, bagli, kesilecek) -> list:
    """Yalnız adası değişebilecek katmanlar düzenlemeye açılır (resmî şemada onlarca tablo var)."""
    katmanlar = _ada_katmanlari(adalar)
    if len(katmanlar) == 1:
        return katmanlar
    nolar = {no for no, _fid in list(bagli) + list(kesilecek)}
    return [k for no, k in enumerate(katmanlar) if no in nolar]


def _adalari_uydur(adalar, bagli, kesilecek, ada_kenari, diger, sinir, sayac, pencere=None, kutu=None,
                   ada_hedefi=None, ada_suzgeci=None) -> None:
    """Adalar yeni bloklara uyar; yeni kapanan ya da yolun böldüğü bloklar fonksiyonsuz ada
    olur (bir adanın zaten kapladığı blok hariç); bloğa denk gelmeyen kullanım poligonlarının
    platforma taşan kısmı kesilir.

    ``ada_hedefi``: yeni blokların yazılacağı katmanı veren işlev (resmî şemada "İmar Adaları"
    ara katmanı, gerekirse açılır); verilmezse ilk ada katmanı."""
    katmanlar = _ada_katmanlari(adalar)
    yeni_bloklar = adalari_olustur(ada_kenari, diger, sinir, kutu=kutu)["adalar"]
    if pencere is not None:
        yeni_bloklar = [b for b in yeni_bloklar if b.intersects(pencere)]
    kullanilan = set()
    for (no, fid), eski in bagli.items():
        adaylar = [(i, _ortusme(eski, b)) for i, b in enumerate(yeni_bloklar) if i not in kullanilan]
        if not adaylar:
            continue
        i, oran = max(adaylar, key=lambda t: t[1])
        if oran <= 0.0:
            continue
        kullanilan.add(i)
        katman = katmanlar[no]
        _alt(katman).changeGeometry(fid, _yazilabilir(katman, yeni_bloklar[i]))
        sayac["guncellenen_ada"] += 1
    yeni = [b for i, b in enumerate(yeni_bloklar) if i not in kullanilan]
    if yeni:
        # Bir adanın (ör. bloğa bağlanamayan elle çizilmiş kullanım) zaten kapladığı blok eklenmez.
        kapsam = yeni[0].boundingBox()
        for b in yeni[1:]:
            kapsam.combineExtentWith(b.boundingBox())
        var_olan = []
        for katman in katmanlar:
            istek = QgsFeatureRequest().setFilterRect(kapsam).setSubsetOfAttributes([])
            if ada_suzgeci:
                istek.setFilterExpression(ada_suzgeci)
            var_olan += [f.geometry() for f in katman.getFeatures(istek) if f.hasGeometry()]
        yeni = [b for b in yeni if sum(g.intersection(b, _HASSAS).area() for g in var_olan
                                       if g.intersects(b)) < 0.5 * b.area()]
    if yeni:
        from qgis.core import QgsVectorLayerUtils
        hedef = ada_hedefi() if ada_hedefi is not None else katmanlar[0]
        nesneler = [QgsVectorLayerUtils.createFeature(_alt(hedef), _yazilabilir(hedef, b)) for b in yeni]
        if _alt(hedef).isEditable():
            for f in nesneler:
                _alt(hedef).addFeature(f)
        else:  # resmî şemanın bellekteki ara katmanı
            _alt(hedef).dataProvider().addFeatures(nesneler)
            _alt(hedef).triggerRepaint()
        sayac["yeni_ada"] += len(nesneler)
    kutu = pencere.boundingBox() if pencere is not None else None
    platform = _union([f.geometry() for f in (_features_near(diger, kutu, []) if kutu is not None
                                              else diger.getFeatures()) if f.hasGeometry()])
    if platform is not None:
        for no, fid in kesilecek:
            katman = katmanlar[no]
            g = _geometrisi(katman, fid).geometry()
            if g is None or not g.intersects(platform) or g.intersection(platform, _HASSAS).area() < 0.5:
                continue
            kalan = _polygonal(g.difference(platform, _HASSAS))
            if kalan is not None:
                _alt(katman).changeGeometry(fid, _yazilabilir(katman, kalan))
                sayac["kesilen"] += 1


def _yazilabilir(katman, geometri):
    """Katmanın geometri tipine uygun: çok parçalı tipe çevrilir; tek parçalı tablo (resmî
    şemanın kimi XSD tipleri) tek parçalı geometri alır, birden çok parça varsa en büyüğü."""
    geometri = QgsGeometry(geometri)
    if QgsWkbTypes.isMultiType(_alt(katman).wkbType()):
        geometri.convertToMultiType()
    elif geometri.isMultipart():
        parcalar = geometri.asGeometryCollection()
        geometri = QgsGeometry(max(parcalar, key=lambda p: p.area())) if parcalar else geometri
    return geometri


def _akslar(yolorta, kaldirim, refuj, kose, sayac):
    """Yolorta aksları fid sırasıyla: [(fid, tek parça geometri, profil)]."""
    out = []
    adlar = [a for a in ENKESIT_ALANLARI if yolorta.fields().indexOf(a) >= 0]
    istek = QgsFeatureRequest().setSubsetOfAttributes(adlar, yolorta.fields())
    for f in sorted((f for f in yolorta.getFeatures(istek) if f.hasGeometry()), key=lambda f: f.id()):
        try:
            profil = profil_alanlardan(f, kaldirim, refuj, kose)
        except ValueError as exc:
            sayac["hata"].append(f"Yolorta {f.id()}: {exc}")
            continue
        geom = f.geometry()
        if geom.isMultipart() and len(geom.asGeometryCollection()) == 1:
            geom = QgsGeometry(geom.asGeometryCollection()[0])
        out.append((f.id(), geom, profil))
    return out


def _yollari_kur(akslar, diger, ada_kenari, sayac, birlestir: bool = True) -> None:
    """Aksları sırayla ekler; kavşak birleştirmesi sonda bir kez yapılır (birlestir=False:
    hiç yapılmaz, yerel kurmada parçalar gerçek katmana aktarıldıktan sonra birleşir)."""
    _ERTELENEN[0] = []
    try:
        for fid, geom, profil in akslar:
            try:
                s_ = yol_ekle(geom, profil, None, diger, ada_kenari, yolorta_yaz=False, komut=False)
                sayac["yol"] += 1
                sayac["kavsak"] += s_.get("kavsak", 0)
            except (ValueError, YolYazmaHatasi) as exc:
                sayac["hata"].append(f"Yolorta {fid}: {exc}")
        bolgeler = _ERTELENEN[0]
    finally:
        _ERTELENEN[0] = None
    if birlestir:
        _ertelenenleri_birlestir(diger, bolgeler)


class _Duzenleme:
    """Yol ağı yazımı: katmanlar düzenlemede değilse açılır ve sonunda kaydedilir;
    düzenlemedeyse her katmanda tek geri alma adımı olarak kalır. Hata olursa geri alınır."""

    def __init__(self, katmanlar, ad):
        self.katmanlar = []
        for k in katmanlar:
            if k is not None and all(_alt(k) is not x for x in self.katmanlar):
                self.katmanlar.append(_alt(k))
        self.ad = ad

    def __enter__(self):
        self.acilan = []
        for katman in self.katmanlar:
            if not katman.isEditable():
                if not katman.startEditing():
                    raise YolYazmaHatasi(f"{katman.name()} düzenlemeye açılamadı.")
                self.acilan.append(katman)
        for katman in self.katmanlar:
            katman.beginEditCommand(self.ad)
        self.toplu = toplu_duzenleme(self.katmanlar)
        self.toplu.__enter__()
        self.toplu_acik = True
        return self

    def __exit__(self, tur, *_):
        if tur is None:
            self.toplu_acik = False
            self.toplu.__exit__(None, None, None)  # son düzenleme tarihleri kayıttan önce yazılır
            for katman in self.katmanlar:
                katman.endEditCommand()
            for katman in self.acilan:
                if not katman.commitChanges():
                    hata = YolYazmaHatasi(f"{katman.name()} kaydedilemedi: " + "; ".join(katman.commitErrors()))
                    self._geri_al()
                    raise hata
            for katman in self.katmanlar:
                katman.triggerRepaint()
            return False
        self._geri_al()
        return False

    def _geri_al(self):
        if self.toplu_acik:
            self.toplu_acik = False
            self.toplu.__exit__(None, None, None)
        for katman in self.katmanlar:
            if katman.isEditable():
                katman.destroyEditCommand()
        for katman in self.acilan:
            if katman.isEditable():
                katman.rollBack()


def yol_agini_yeniden_kur(yolorta, diger, ada_kenari, adalar=None, ada_suzgeci=None, sinir=None,
                          kaldirim: float = 0.0, refuj: float = 0.0, kose: float = 8.0, ada_hedefi=None) -> dict:
    """Yol ağını Yolorta akslarından ve enkesit alanlarından baştan kurar.

    Yol aksları planın iskeletidir: bir aksın düğümü taşınınca, düğüm eklenince ya da
    enkesiti değişince platform (DigerYolNesneleri) ve ada kenarları silinip bütün
    akslardan kavşaklarıyla birlikte yeniden üretilir.

    ``adalar``: arazi kullanım (ada) poligonlarının katmanı ya da katmanları (resmî şemada
    fonksiyon tabloları ve "İmar Adaları" ara katmanı); ``ada_suzgeci`` hangi nesnelerin
    ada sayıldığını söyleyen ifade (birleşik şemada mozaik türler ve fonksiyonsuz adalar);
    ``ada_hedefi`` yeni blokların yazılacağı katmanı veren işlev.
    Önceki ağın bir bloğuyla örtüşen ada (IoU > 0,9) yeni bloğun şeklini alır, nitelikleri
    korunur. Yolun böldüğü yeni bloklar fonksiyonsuz ada olarak eklenir. Bir bloğa denk
    gelmeyen elle çizilmiş kullanım poligonlarının yalnız yeni yol platformuna taşan kısmı kesilir.

    Katmanlar düzenlemede değilse açılır ve sonunda kaydedilir; düzenlemedeyse her katmanda
    tek geri alma adımı olarak kalır. Dönüş: sayılar.
    """
    sayac = {"yol": 0, "kavsak": 0, "guncellenen_ada": 0, "yeni_ada": 0, "kesilen": 0, "hata": [], "yerel": False}
    bagli, kesilecek, _kutu = _adalari_bagla(adalar, ada_suzgeci, ada_kenari, diger, sinir)
    duzenlenecek = _duzenlenecek_ada_katmanlari(adalar, bagli, kesilecek)
    with _Duzenleme((yolorta, diger, ada_kenari, *duzenlenecek), "Yol ağını yeniden kur"):
        # 1. Türetilmiş katmanlar boşaltılır, akslardan baştan kurulur.
        for katman in (diger, ada_kenari):
            idler = [f.id() for f in katman.getFeatures(QgsFeatureRequest().setNoAttributes()
                                                        .setFlags(QgsFeatureRequest.Flag.NoGeometry))]
            _alt(katman).deleteFeatures(idler)
        _yollari_kur(_akslar(yolorta, kaldirim, refuj, kose, sayac), diger, ada_kenari, sayac)
        # 2. Adalar yeni bloklara uyar.
        if adalar is not None:
            _adalari_uydur(adalar, bagli, kesilecek, ada_kenari, diger, sinir, sayac, ada_hedefi=ada_hedefi,
                           ada_suzgeci=ada_suzgeci)
    return sayac


# ---------------------------------------------------------------------------
# Yerel yeniden kurma: yalnız değişen aksın çevresi
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Yeni aksın uçlarını var olan akslara bağlama (MPYY Yol Çiz)
# ---------------------------------------------------------------------------
def uclari_bagla(aks: QgsGeometry, akslar, birlesme: float = 0.5, uzatma: float = 2.0):
    """Yeni aksın iki ucunu var olan akslara bağlar; T ve L kavşakta uç tam aksın üzerine oturur.

    Her uç için sırayla: bir aks ucuna ``birlesme`` (m) içindeyse o uca taşınır; bir aksa
    ``birlesme`` içindeyse aksın en yakın noktasına taşınır; son parçanın uzantısı ``uzatma``
    içinde bir aksı kesiyorsa uç kesişime uzatılır. Zaten aksın üzerindeki uç değişmez.
    Kapalı (döngü) aks değişmez. ``akslar``: var olan aksların geometrileri (aynı KRS, metre).

    Dönüş: (yeni aks, ["başta: aksa birleştirildi", ...]).
    """
    noktalar = [QgsPointXY(p) for p in (aks.asPolyline() if not aks.isMultipart() else aks.asMultiPolyline()[0])]
    if len(noktalar) < 2 or _kapali(aks):
        return aks, []
    akslar = [g for g in akslar if g is not None and not g.isEmpty()]
    uc_noktalari = []
    for g in akslar:
        for parca in (g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]):
            if len(parca) > 1:
                uc_noktalari += [QgsPointXY(parca[0]), QgsPointXY(parca[-1])]
    notlar = []
    for bas in (True, False):
        uc, onceki = (noktalar[0], noktalar[1]) if bas else (noktalar[-1], noktalar[-2])
        ad = "başta" if bas else "sonda"
        nokta = QgsGeometry.fromPointXY(uc)
        yakin = [g for g in akslar if g.distance(nokta) <= max(birlesme, uzatma)]
        if not yakin or min(g.distance(nokta) for g in yakin) < 1e-6:
            continue
        yeni = None
        komsu = min(uc_noktalari, key=lambda p: p.distance(uc), default=None)
        if komsu is not None and 0 < komsu.distance(uc) <= birlesme:
            yeni, notlar_ek = komsu, f"{ad}: aks ucuna birleştirildi"
        else:
            g = min(yakin, key=lambda g: g.distance(nokta))
            if g.distance(nokta) <= birlesme:
                yeni, notlar_ek = QgsPointXY(g.nearestPoint(nokta).asPoint()), f"{ad}: aksa birleştirildi"
            else:
                dx, dy = uc.x() - onceki.x(), uc.y() - onceki.y()
                boy = (dx * dx + dy * dy) ** 0.5
                if boy > 0:
                    isin = QgsGeometry.fromPolylineXY(
                        [uc, QgsPointXY(uc.x() + dx / boy * uzatma, uc.y() + dy / boy * uzatma)])
                    kesisimler = []
                    for h in yakin:
                        k = isin.intersection(h)
                        kesisimler += [QgsPointXY(v) for v in k.vertices()] if not k.isEmpty() else []
                    kesisimler = [p for p in kesisimler if p.distance(uc) > 1e-6]
                    if kesisimler:
                        yeni = min(kesisimler, key=lambda p: p.distance(uc))
                        notlar_ek = f"{ad}: aksa {yeni.distance(uc):.2f} m uzatıldı"
        if yeni is None or yeni.distance(onceki) < 1e-3:
            continue
        noktalar[0 if bas else -1] = yeni
        notlar.append(notlar_ek)
    if not notlar:
        return aks, []
    return QgsGeometry.fromPolylineXY(noktalar), notlar


# ---------------------------------------------------------------------------
# Kavşağı ya da aksın bir noktasını tutup taşıma (Kavşak / Aks Taşı aracı)
# ---------------------------------------------------------------------------
def tasima_hedefleri(akslar: dict, nokta: QgsPointXY, tol: float):
    """Tıklanan yere göre taşınacak aks düğümleri.

    ``akslar``: fid -> aks geometrisi (katman KRS'si). Tıklanan yerin ``tol`` (m) içinde iki
    ya da daha çok aksın kesiştiği ya da buluştuğu bir nokta varsa kavşaktır: oradan geçen
    bütün akslar o noktada birlikte taşınır. Yoksa en yakın aksın tıklanan yere en yakın
    noktası tutulur (tol'ün üçte biri içinde bir düğüm varsa o düğüm). Akslarda o noktada
    düğüm yoksa eklenir.

    Dönüş: (tutulan nokta ya da None, "kavsak" | "aks" | None,
            [(fid, düğüm eklenmiş geometri, düğüm sırası)])
    """
    tik = QgsGeometry.fromPointXY(nokta)
    yakin = {fid: g for fid, g in akslar.items() if g is not None and not g.isEmpty() and g.distance(tik) <= tol}
    if not yakin:
        return None, None, []
    adaylar = []
    idler = sorted(yakin)
    for i, a in enumerate(idler):
        for b in idler[i + 1:]:
            ortak = yakin[a].intersection(yakin[b])
            if ortak.isEmpty() or ortak.type() != QgsWkbTypes.GeometryType.PointGeometry:
                continue
            adaylar += [QgsPointXY(v) for v in ortak.vertices()]
    adaylar = [p for p in adaylar if p.distance(nokta) <= tol]
    if adaylar:
        tutamak, tur = min(adaylar, key=lambda p: p.distance(nokta)), "kavsak"
    else:
        fid = min(yakin, key=lambda f: yakin[f].distance(tik))
        g = yakin[fid]
        tutamak = QgsPointXY(g.nearestPoint(tik).asPoint())
        dugum, _no, _o, _s, kare = g.closestVertex(nokta)
        if kare ** 0.5 <= tol / 3.0:
            tutamak = QgsPointXY(dugum)
        tur = "aks"
        yakin = {fid: g}
    hedefler = []
    for fid, g in yakin.items():
        if g.distance(QgsGeometry.fromPointXY(tutamak)) > 1e-3:
            continue
        g = QgsGeometry(g)
        dugum, no, _o, _s, kare = g.closestVertex(tutamak)
        if kare ** 0.5 > 1e-3:
            _uzaklik, _p, sonraki, _sol = g.closestSegmentWithContext(tutamak)
            g.insertVertex(tutamak.x(), tutamak.y(), sonraki)
            no = sonraki
        hedefler.append((fid, g, no))
    return tutamak, tur, hedefler


def hedefleri_tasi(hedefler, yeni: QgsPointXY) -> dict:
    """Hedeflerdeki düğümleri yeni noktaya taşır: fid -> yeni geometri."""
    out = {}
    for fid, g, no in hedefler:
        g = QgsGeometry(g)
        g.moveVertex(yeni.x(), yeni.y(), no)
        out[fid] = g
    return out


def yari_genislik(profil: YolProfili) -> float:
    """Aksın iki yanındaki platform genişliğinin büyüğü (m)."""
    if profil.tek_yon:
        ic = profil.tasit_genisligi / 2.0
    else:
        ic = profil.refuj / 2.0 + profil.serit_sayisi * profil.serit_genisligi
    return ic + max(profil.sol_kaldirim, profil.sag_kaldirim)


def _etki_yaricapi(profil: YolProfili) -> float:
    """Kavşak bölgesinin kavşak kutusu dışındaki yarıçapı (kavsak_yuvarla ile aynı) ve
    kapanışın okuduğu pay (2 rc)."""
    k = max(profil.sol_kaldirim, profil.sag_kaldirim)
    rc = profil.kose_yaricapi + k
    return 5.0 * rc + k + 3.0 + 2.0 * rc + 1.0


def _yerel_pencere(akslar, degisen):
    """Yeniden kurulacak pencere: değişen aksların (eski ve yeni hali) platformu ve
    başka akslarla kesiştikleri her yerde kavşak bölgesi.

    ``degisen``: [(fid, geometri, yarı genişlik, etki yarıçapı)]."""
    izler = {fid: (geom, geom.buffer(yari_genislik(p) + 1.0, 8), _etki_yaricapi(p)) for fid, geom, p in akslar}
    parcalar = []
    for fid, geom, yari, etki in degisen:
        iz = geom.buffer(yari + 1.0, 8)
        parcalar.append(iz)
        kutu = iz.boundingBox()
        for diger_fid, (_g, diger_iz, diger_etki) in izler.items():
            if diger_fid == fid or not kutu.intersects(diger_iz.boundingBox()):
                continue
            ortak = iz.intersection(diger_iz, _HASSAS)
            for parca in ortak.asGeometryCollection():
                if parca.type() != QgsWkbTypes.GeometryType.PolygonGeometry or parca.area() < 0.5:
                    continue
                b = parca.boundingBox()
                yaricap = (b.width() ** 2 + b.height() ** 2) ** 0.5 / 2.0 + max(etki, diger_etki)
                parcalar.append(parca.centroid().buffer(yaricap, 32))
    return QgsGeometry.unaryUnion(parcalar) if parcalar else None


def _gecici_katmanlar(diger, ada_kenari):
    """Pencerenin bağımsız kurulduğu bellek katmanları (gerçek katmanlarla aynı geometri tipi)."""
    from qgis.core import QgsVectorLayer
    alt_d, alt_k = _alt(diger), _alt(ada_kenari)
    d = QgsVectorLayer(f"{QgsWkbTypes.displayString(alt_d.wkbType())}?field={NESNE_TIP_ALANI}:string(20)",
                       "gecici_platform", "memory")
    k = QgsVectorLayer(f"{QgsWkbTypes.displayString(alt_k.wkbType())}"
                       "?field=AdaKenariCizgiTip:string(20)&field=CizgiKalinligi:double", "gecici_kenar", "memory")
    d.setCrs(alt_d.crs())
    k.setCrs(alt_k.crs())
    return d, k


def _kenar_dikislerini_kapat(ada_kenari, pencere, tol: float = 0.05) -> None:
    """Pencere sınırında kesilip içte yeniden kurulan ada kenarlarını uçlarından birleştirir;
    uçları buluşan çizgi halkaya kapanır."""
    sinir = QgsGeometry(pencere.constGet().boundary()).buffer(0.05, 2)
    cizgiler = {f.id(): f.geometry() for f in _features_near(ada_kenari, sinir.boundingBox(), [])
                if f.geometry().intersects(sinir)}

    def uclar(g):
        if g.isMultipart():
            parca = g.asMultiPolyline()
            if len(parca) != 1:
                return []
            noktalar = parca[0]
        else:
            noktalar = g.asPolyline()
        return [noktalar[0], noktalar[-1]] if len(noktalar) > 1 else []

    uc = {fid: uclar(g) for fid, g in cizgiler.items()}
    degisti = True
    while degisti:
        degisti = False
        for a in list(cizgiler):
            if a not in cizgiler:
                continue
            for b in list(cizgiler):
                if b == a or b not in cizgiler:
                    continue
                if not any(p.distance(q) <= tol for p in uc[a] for q in uc[b]):
                    continue
                birlesik = _join_lines([cizgiler[a], cizgiler[b]], tol=tol)
                if birlesik is None:
                    continue
                ada_kenari.changeGeometry(a, _single_like(ada_kenari, birlesik))
                ada_kenari.deleteFeature(b)
                cizgiler[a], uc[a] = birlesik, uclar(birlesik)
                del cizgiler[b], uc[b]
                degisti = True
    for fid, g in cizgiler.items():
        noktalar = g.asPolyline() if not g.isMultipart() else []
        if len(noktalar) > 3 and 0 < noktalar[0].distance(noktalar[-1]) <= tol:
            ada_kenari.changeGeometry(fid, _single_like(ada_kenari, QgsGeometry.fromPolylineXY(noktalar + [noktalar[0]])))


def yol_agini_yerel_kur(yolorta, diger, ada_kenari, eski: dict, adalar=None, ada_suzgeci=None, sinir=None,
                        kaldirim: float = 0.0, refuj: float = 0.0, kose: float = 8.0,
                        tam_oran: float = 0.5, ada_hedefi=None) -> dict:
    """Yalnız değişen aksların çevresini yeniden kurar; sonuç tam kurmayla aynıdır.

    ``eski``: değişen aksların fid'i -> (eski geometri ya da None, eski yarı genişlik).
    Silinen aks yalnız eski haliyle, yeni çizilen (QGIS çizim araçlarıyla eklenen) yalnız yeni
    haliyle girer.

    Pencere, değişen aksların eski ve yeni platformu ile başka akslarla kesiştikleri her
    yerdeki kavşak bölgesidir. Pencereye değen akslar pencerenin bir kavşak bölgesi
    ötesine kadar kırpılıp bellek katmanlarında tam kurmanın sırasıyla kurulur; gerçek
    katmanlarda pencerenin içi bununla değiştirilir, sınırdaki parçalar ve ada kenarları
    yeniden birleştirilir. Kavşak motoru bir kavşağın çevresinden öteye dokunmadığı için
    pencerenin içi tam kurmayla aynı çıkar. Pencere ağın büyük kısmını kaplarsa (``tam_oran``)
    tam kurma yapılır.
    """
    sayac = {"yol": 0, "kavsak": 0, "guncellenen_ada": 0, "yeni_ada": 0, "kesilen": 0, "hata": [], "yerel": True}
    akslar = _akslar(yolorta, kaldirim, refuj, kose, sayac)
    simdi = {fid: (geom, p) for fid, geom, p in akslar}
    if any(eski_geom is None and fid not in simdi for fid, (eski_geom, _y) in eski.items()):
        # Yeni çizilen aks kurulmadan kaydedildi (fid değişti): yeri bilinmiyor, bütün ağ kurulur.
        return yol_agini_yeniden_kur(yolorta, diger, ada_kenari, adalar, ada_suzgeci, sinir, kaldirim, refuj, kose,
                                     ada_hedefi)
    degisen = []
    for fid, (eski_geom, eski_yari) in eski.items():
        yeni = simdi.get(fid)
        etki = _etki_yaricapi(yeni[1]) if yeni else _etki_yaricapi(YolProfili(kose_yaricapi=kose))
        if eski_geom is not None and not eski_geom.isEmpty():
            degisen.append((fid, eski_geom, max(eski_yari, yari_genislik(yeni[1]) if yeni else 0.0), etki))
        if yeni is not None:
            degisen.append((fid, yeni[0], max(eski_yari, yari_genislik(yeni[1])), etki))
    pencere = _yerel_pencere(akslar, degisen)
    if pencere is None:
        return sayac
    ag = None
    for _fid, geom, p in akslar:
        b = geom.boundingBox()
        b.grow(yari_genislik(p))
        if ag is None:
            ag = b
        else:
            ag.combineExtentWith(b)
    if ag is None or pencere.area() > tam_oran * ag.area():
        return yol_agini_yeniden_kur(yolorta, diger, ada_kenari, adalar, ada_suzgeci, sinir, kaldirim, refuj, kose,
                                     ada_hedefi)

    # 1. Pencereye değen akslar, pencerenin bir kavşak bölgesi ötesine kadar kırpılıp ayrı kurulur.
    pay = max(_etki_yaricapi(p) for _f, _g, p in akslar)
    kirpma = pencere.buffer(pay, 16)
    kirpik = []
    for fid, geom, p in akslar:
        if not geom.boundingBox().intersects(kirpma.boundingBox()) or not geom.intersects(kirpma):
            continue
        for parca in _line_parts(geom.intersection(kirpma, _HASSAS)):
            if parca.length() > 1.0:
                kirpik.append((fid, parca, p))
    gecici_d, gecici_k = _gecici_katmanlar(diger, ada_kenari)
    _yollari_kur(kirpik, gecici_d, gecici_k, sayac, birlestir=False)

    bagli, kesilecek, kutu = _adalari_bagla(adalar, ada_suzgeci, ada_kenari, diger, sinir, pencere)
    duzenlenecek = _duzenlenecek_ada_katmanlari(adalar, bagli, kesilecek)
    with _Duzenleme((yolorta, diger, ada_kenari, *duzenlenecek), "Yol ağını güncelle"):
        # 2. Platform: pencerenin dışı kalır, içi ayrı kurulandan gelir; sınırda birleşir.
        tip_index = diger.fields().indexOf(NESNE_TIP_ALANI)
        for f in _features_near(diger, pencere.boundingBox(), [NESNE_TIP_ALANI]):
            g = f.geometry()
            if not g.intersects(pencere):
                continue
            kalan = _polygonal(g.difference(pencere, _HASSAS))
            if kalan is None:
                _alt(diger).deleteFeature(f.id())
            else:
                _alt(diger).changeGeometry(f.id(), _single_like(diger, kalan))
        for f in gecici_d.getFeatures():
            ic = _polygonal(f.geometry().intersection(pencere, _HASSAS))
            if ic is not None and not diger.addFeature(_new_feature(diger, ic, {NESNE_TIP_ALANI: f[NESNE_TIP_ALANI]})):
                raise YolYazmaHatasi(f"{f[NESNE_TIP_ALANI]} eklenemedi.")
        bolge = pencere.buffer(0.1, 8)
        _kavsakta_birlestir(diger, _features_near(diger, bolge.boundingBox(), [NESNE_TIP_ALANI]), tip_index, bolge)

        # 3. Ada kenarları: pencerede kesilir, içi ayrı kurulandan gelir, uçlar birleşir.
        for f in _features_near(ada_kenari, pencere.boundingBox(), []):
            g = f.geometry()
            if not g.intersects(pencere):
                continue
            parcalar = _line_parts(g.difference(pencere, _HASSAS))
            if not parcalar:
                ada_kenari.deleteFeature(f.id())
                continue
            ada_kenari.changeGeometry(f.id(), _single_like(ada_kenari, parcalar[0]))
            tam = _alt(ada_kenari).getFeature(f.id()) if len(parcalar) > 1 else None
            for parca in parcalar[1:]:
                ek = QgsFeature(tam)
                ek.setGeometry(_single_like(ada_kenari, parca))
                _clear_fid(ek, ada_kenari)
                ada_kenari.addFeature(ek)
        ozellik = {"AdaKenariCizgiTip": ADA_KENARI_TIPI, "CizgiKalinligi": ADA_KENARI_KALINLIK}
        for f in gecici_k.getFeatures():
            for parca in _line_parts(f.geometry().intersection(pencere, _HASSAS)):
                if not ada_kenari.addFeature(_new_feature(ada_kenari, parca, ozellik)):
                    raise YolYazmaHatasi("AdaKenari eklenemedi.")
        _kenar_dikislerini_kapat(ada_kenari, pencere)

        # 4. Pencereye değen adalar yeni bloklara uyar.
        if adalar is not None:
            _adalari_uydur(adalar, bagli, kesilecek, ada_kenari, diger, sinir, sayac, pencere, kutu, ada_hedefi,
                           ada_suzgeci)
    sayac["pencere_alani"] = round(pencere.area(), 1)
    return sayac
