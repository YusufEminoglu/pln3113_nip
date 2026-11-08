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
    QgsPointXY,
    QgsWkbTypes,
)

from .compat import CAP_FLAT, JOIN_MITER, SIDE_LEFT, SIDE_RIGHT

YOL_TIPLERI = (
    ("ErismeKontrolluKarayoluOtoyol", "Erişme Kontrollü Karayolu (Otoyol)"),
    ("1DereceYol", "Birinci Derece Yol"),
    ("2DereceYol", "İkinci Derece Yol"),
)

TASIT_YOLU, REFUJ, KALDIRIM = "TasitYolu", "Refuj", "Kaldirim"
NESNE_TIP_ALANI = "DigerYolNesneTip"
ADA_KENARI_TIPI = "Onerilen"
ADA_KENARI_KALINLIK = 0.5  # e-Plan NIP_ADA_KENARI SLD çizgi kalınlığı

_SEGMENTS = 8
_MITER_LIMIT = 2.0
_EPS_AREA = 0.01
_EPS_LENGTH = 0.01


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
        request.combineFilterExpression(f"\"mpyy_tur\" = '{self.tur}'")
        return self.layer.getFeatures(request)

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


def _side_buffer(center: QgsGeometry, distance: float, side) -> QgsGeometry:
    return center.singleSidedBuffer(distance, _SEGMENTS, side, JOIN_MITER, _MITER_LIMIT)


def _band(center: QgsGeometry, inner: float, outer: float, side) -> QgsGeometry | None:
    """Aksın bir yanında inner..outer uzaklıkları arasındaki şerit poligonu."""
    if outer - inner <= 1e-6:
        return None
    band = _side_buffer(center, outer, side)
    if inner > 1e-6:
        band = band.difference(_side_buffer(center, inner, side))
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


def _set(feature, layer, name, value):
    index = layer.fields().indexOf(name)
    if index >= 0:
        feature.setAttribute(index, value)


def _new_feature(layer, geometry, attributes):
    geometry = QgsGeometry(geometry)
    if QgsWkbTypes.isMultiType(layer.wkbType()):
        geometry.convertToMultiType()
    elif geometry.isMultipart():
        geometry.convertToSingleType()
    feature = QgsFeature(layer.fields())
    feature.setGeometry(geometry)
    for name, value in attributes.items():
        _set(feature, layer, name, value)
    return feature


class YolYazmaHatasi(RuntimeError):
    pass


def yol_ekle(center: QgsGeometry, profil: YolProfili, yolorta, diger, ada_kenari,
             yolorta_yaz: bool = True) -> dict:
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
    for katman in katmanlar:
        katman.beginEditCommand("MPYY yol platformu")
    komut_acik = True

    sayac = {"Yolorta": 0, TASIT_YOLU: 0, REFUJ: 0, KALDIRIM: 0, "AdaKenari": 0,
             "degisen_platform": 0, "silinen_platform": 0, "degisen_kenar": 0}
    try:
        tip_index = diger.fields().indexOf(NESNE_TIP_ALANI)
        if tip_index < 0:
            raise YolYazmaHatasi(f"{diger.name()} katmanında {NESNE_TIP_ALANI} alanı yok.")
        var_olan = _features_near(diger, kutu, [NESNE_TIP_ALANI])
        eski_tasit = _union([f.geometry() for f in var_olan if f.attribute(tip_index) == TASIT_YOLU])
        eski_platform = _union([f.geometry() for f in var_olan])

        # Kavşaklar: yeni taşıt yolunun var olan taşıt yoluyla kesiştiği kutular.
        kavsaklar = []
        if eski_tasit is not None and profil.kose_yaricapi > 0:
            for parca in yeni[TASIT_YOLU].intersection(eski_tasit).asGeometryCollection():
                if parca.type() == QgsWkbTypes.GeometryType.PolygonGeometry and parca.area() > 1.0:
                    kavsaklar.append(QgsGeometry(parca))

        # 1. Yeni taşıt yolu var olan taşıt yolundan çıkarılır (kavşak kutusu var olanda kalır).
        tasit = yeni[TASIT_YOLU]
        if eski_tasit is not None:
            tasit = _polygonal(tasit.difference(eski_tasit))

        # 2. Var olan kaldırım ve refüj yeni taşıt yolunun geçtiği yerde açılır.
        if tasit is not None:
            for feature in var_olan:
                if feature.attribute(tip_index) == TASIT_YOLU or not feature.geometry().intersects(tasit):
                    continue
                kalan = _polygonal(feature.geometry().difference(tasit))
                if kalan is None:
                    diger.deleteFeature(feature.id())
                    sayac["silinen_platform"] += 1
                elif abs(kalan.area() - feature.geometry().area()) > _EPS_AREA:
                    diger.changeGeometry(feature.id(), kalan)
                    sayac["degisen_platform"] += 1

        # 3. Yeni refüj ve kaldırım, var olan platformla ve yeni taşıt yoluyla çakışmaz.
        engel = _union([eski_platform, tasit])
        refuj = yeni[REFUJ]
        if refuj is not None and engel is not None:
            refuj = _polygonal(refuj.difference(engel))
        kaldirim = yeni[KALDIRIM]
        engel = _union([engel, refuj])
        if kaldirim is not None and engel is not None:
            kaldirim = _polygonal(kaldirim.difference(engel))

        for tip, geometri in ((TASIT_YOLU, tasit), (REFUJ, refuj), (KALDIRIM, kaldirim)):
            if geometri is None:
                continue
            if not diger.addFeature(_new_feature(diger, geometri, {NESNE_TIP_ALANI: tip})):
                raise YolYazmaHatasi(f"{tip} eklenemedi.")
            sayac[tip] += 1

        # 4. Ada kenarları: yeni kenar karşı yolun platformunda, var olan kenar yeni platformda kesilir.
        if ada_kenari is not None:
            for feature in _features_near(ada_kenari, kutu):
                geometri = feature.geometry()
                if not geometri.intersects(yeni_tum):
                    continue
                parcalar = _line_parts(geometri.difference(yeni_tum))
                if not parcalar:
                    ada_kenari.deleteFeature(feature.id())
                elif len(parcalar) == 1 and abs(parcalar[0].length() - geometri.length()) <= _EPS_LENGTH:
                    continue
                else:
                    ada_kenari.changeGeometry(feature.id(), _single_like(ada_kenari, parcalar[0]))
                    for parca in parcalar[1:]:
                        ek = QgsFeature(feature)
                        ek.setGeometry(_single_like(ada_kenari, parca))
                        _clear_fid(ek, ada_kenari)
                        ada_kenari.addFeature(ek)
                sayac["degisen_kenar"] += 1
            for kenar in yeni["kenarlar"]:
                parcalar = _line_parts(kenar.difference(eski_platform) if eski_platform is not None else kenar)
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
                       "SagKaldirimGenisligi": profil.sag_kaldirim}
            if not yolorta.addFeature(_new_feature(yolorta, center, ozellik)):
                raise YolYazmaHatasi("Yolorta eklenemedi.")
            sayac["Yolorta"] += 1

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
    kapali = geometry.buffer(0.01, 2, CAP_FLAT, JOIN_MITER, 4.0).buffer(-0.01, 2, CAP_FLAT, JOIN_MITER, 4.0)
    return _polygonal(kapali) or geometry


def _merge_into(layer, features, piece, prefer_types, tip_index):
    """Parçayı, en uzun ortak kenarı paylaştığı tercih edilen türdeki nesneye katar."""
    best, best_len = None, 0.0
    edge = QgsGeometry(piece.constGet().boundary())
    for wanted in prefer_types:
        for feature in features:
            if feature.attribute(tip_index) != wanted:
                continue
            shared = edge.intersection(feature.geometry().buffer(0.01, 2)).length()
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
    kabuk = geom.intersection(bolge).convexHull()
    kabuk_siniri = QgsGeometry(kabuk.constGet().boundary())
    out = []
    for parca in _pieces(kabuk.difference(geom)):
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
            out.append(_polygonal(dortgen.difference(geom)) or parca)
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
    # Refüj taşıt yoluyla birlikte kapanır; yoksa bölünmüş yolda refüj boşluğu dolardı.
    yol_ici = _union([f.geometry() for f in feats if f.attribute(tip_index) in (TASIT_YOLU, REFUJ)])
    tum = _union([f.geometry() for f in feats])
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
    for parca in _pieces(_closing(tum, rb).intersection(bolge).difference(tum), kil=0.02):
        if not _corner_fill(parca, kavsak, rb, rc + kaldirim + 1.0, bolge_siniri):
            sonuc["reddedilen"] += 1
            continue
        koseler.append(parca)
    son_platform = _union([tum] + koseler)

    # 2. Bordür: taşıt yolu + refüj kapanışı (R + kaldırım, eş merkezli). Yalnız ada köşesi
    # yuvarlanan köşede; kaldırım yoksa iki yay aynıdır. Dolgu ada yayının içinde kalır.
    bordurler = [p for p in (_polygonal(c.intersection(tum)) for c in ty_centik) if p is not None]
    for parca in _pieces(_closing(yol_ici, rc).intersection(bolge).difference(yol_ici), kil=0.02):
        yakin = kaldirim <= 0 or any(parca.distance(k) <= kaldirim + 0.5 for k in koseler)
        if not yakin or not _corner_fill(parca, kavsak, rc, 0.5, bolge_siniri):
            sonuc["reddedilen"] += 1
            continue
        parca = _polygonal(parca.intersection(son_platform))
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
            kalan = _polygonal(feature.geometry().difference(parca))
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
    tum = _union([f.geometry() for f in feats])
    sonuc["eklenen_alan"] = tum.area() - tum_once.area()
    sonuc["birlesen"] = _kavsakta_birlestir(diger, feats, tip_index, bolge)

    if ada_kenari is not None:
        _ada_kenari_yuvarla(ada_kenari, tum, tum_once, koseler, bolge)
    return sonuc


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
            uyeler = [f for f in grup if f.geometry().intersection(parca).area() > _EPS_AREA]
            if len(uyeler) < 2:
                continue
            yeni = _catlaksiz(_polygonal(QgsGeometry.unaryUnion([f.geometry() for f in uyeler])))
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
    for feature in _features_near(ada_kenari, kutu):
        geometri = feature.geometry()
        if not geometri.intersects(ic):
            continue
        parcalar = _line_parts(geometri.difference(ic))
        if not parcalar:
            ada_kenari.deleteFeature(feature.id())
            continue
        ada_kenari.changeGeometry(feature.id(), _single_like(ada_kenari, parcalar[0]))
        for parca in parcalar[1:]:
            ek = QgsFeature(feature)
            ek.setGeometry(_single_like(ada_kenari, parca))
            _clear_fid(ek, ada_kenari)
            ada_kenari.addFeature(ek)

    eski = platform_once.buffer(0.02, 4)
    for kose in koseler:
        sinir = QgsGeometry(kose.constGet().boundary())
        for yay in _line_parts(sinir.difference(eski)):
            n = yay.constGet().nCoordinates()
            uclar = [QgsGeometry.fromPointXY(QgsPointXY(yay.vertexAt(0))),
                     QgsGeometry.fromPointXY(QgsPointXY(yay.vertexAt(n - 1)))]
            ara = yay.boundingBox()
            ara.grow(0.5)
            # Yay önce bir ucundaki, sonra öbür ucundaki kola ikili olarak eklenir.
            hedef = None
            for uc in uclar:
                for f in _features_near(ada_kenari, ara):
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
                        hedef = ada_kenari.getFeature(f.id())
                    else:
                        ada_kenari.changeGeometry(hedef.id(), _single_like(ada_kenari, birlesik))
                        ada_kenari.deleteFeature(f.id())
                        hedef = ada_kenari.getFeature(hedef.id())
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
    for feature in _features_near(ada_kenari, kutu):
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
