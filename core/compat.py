# -*- coding: utf-8 -*-
"""QGIS 3.22 (Qt5) ile QGIS 3.38+ / 4 (Qt6) arasında değişen sabitler.

Alan türleri: ``QgsField(ad, FIELD_DOUBLE)``. QGIS 3.38'den beri ``QgsField`` QMetaType alır ve
QVariant.Type kurucusu kullanımdan kalkmıştır (3.44'te DeprecationWarning verir); 3.38 öncesinde
QMetaType kurucusu yoktur. Bu yüzden alan türü her yerde buradaki sabitlerden alınır, eklentinin
başka hiçbir dosyası ``QVariant.X`` yazmaz.
"""
from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsFeatureRequest,
    QgsFeatureSource,
    QgsGeometry,
    QgsProviderRegistry,
    QgsVectorLayer,
    QgsVectorSimplifyMethod,
)

if Qgis.versionInt() >= 33800:
    from qgis.PyQt.QtCore import QMetaType
    FIELD_STRING = QMetaType.Type.QString
    FIELD_DOUBLE = QMetaType.Type.Double
    FIELD_INT = QMetaType.Type.Int
    FIELD_LONG = QMetaType.Type.LongLong
    FIELD_BOOL = QMetaType.Type.Bool
    FIELD_DATE = QMetaType.Type.QDate
    FIELD_DATETIME = QMetaType.Type.QDateTime
else:  # QGIS 3.22 - 3.36: QgsField yalnız QVariant.Type alır (yoklanmış geri dönüş)
    from qgis.PyQt.QtCore import QVariant
    FIELD_STRING = QVariant.String
    FIELD_DOUBLE = QVariant.Double
    FIELD_INT = QVariant.Int
    FIELD_LONG = QVariant.LongLong
    FIELD_BOOL = QVariant.Bool
    FIELD_DATE = QVariant.Date
    FIELD_DATETIME = QVariant.DateTime

if hasattr(Qgis, "BufferSide"):
    SIDE_LEFT, SIDE_RIGHT = Qgis.BufferSide.Left, Qgis.BufferSide.Right
else:
    SIDE_LEFT, SIDE_RIGHT = QgsGeometry.BufferSide.SideLeft, QgsGeometry.BufferSide.SideRight

if hasattr(Qgis, "JoinStyle"):
    JOIN_MITER = Qgis.JoinStyle.Miter
else:
    JOIN_MITER = QgsGeometry.JoinStyle.JoinStyleMiter

if hasattr(Qgis, "EndCapStyle"):
    CAP_FLAT = Qgis.EndCapStyle.Flat
else:
    CAP_FLAT = QgsGeometry.EndCapStyle.CapFlat


def _katman_bayraklari() -> dict:
    """Süzgeç adı -> katman bayrağı. 3.34+ Qgis.LayerFilter, öncesi QgsMapLayerProxyModel.Filter."""
    if hasattr(Qgis, "LayerFilter"):
        bayrak = Qgis.LayerFilter
    else:
        from qgis.core import QgsMapLayerProxyModel
        bayrak = QgsMapLayerProxyModel.Filter
    return {
        "nokta": bayrak.PointLayer,
        "cizgi": bayrak.LineLayer,
        "poligon": bayrak.PolygonLayer,
        "geometrisiz": bayrak.NoGeometry,
        "vektor": bayrak.VectorLayer,
        "raster": bayrak.RasterLayer,
        "hepsi": bayrak.All,
    }


def katman_suzgeci(*turler: str):
    """QgsMapLayerComboBox.setFilters için süzgeç.

    ``katman_suzgeci("poligon")``, ``katman_suzgeci("nokta", "poligon")``; adlar: nokta, cizgi,
    poligon, geometrisiz, vektor, raster, hepsi. 3.34+ bayrak birleşimini ``Qgis.LayerFilters``
    içine sarar (sarılmamış birleşim 3.44'te kullanımdan kalkmış kurucuyu çağırır); öncesinde
    QgsMapLayerProxyModel.Filter döndürür. Tanınmayan ad ValueError verir.
    """
    if not turler:
        raise ValueError("katman_suzgeci: en az bir katman türü verin (nokta, cizgi, poligon ...).")
    bayraklar = _katman_bayraklari()
    bilinmeyen = [t for t in turler if t not in bayraklar]
    if bilinmeyen:
        raise ValueError(f"katman_suzgeci: bilinmeyen tür {bilinmeyen}; geçerli: {sorted(bayraklar)}")
    deger = bayraklar[turler[0]]
    for tur in turler[1:]:
        deger = deger | bayraklar[tur]
    if hasattr(Qgis, "LayerFilters"):
        return Qgis.LayerFilters(deger)
    return deger


def nokta_poligon_suzgeci():
    """Nokta + poligon süzgeci (``katman_suzgeci("nokta", "poligon")`` kısayolu)."""
    return katman_suzgeci("nokta", "poligon")


def stili_veritabanina_yaz(katman, ad: str, aciklama: str) -> None:
    """Stili GeoPackage'a varsayılan olarak yazar (3.42+ saveStyleToDatabaseV2, öncesi eski yöntem)."""
    if hasattr(katman, "saveStyleToDatabaseV2"):
        katman.saveStyleToDatabaseV2(ad, aciklama, True, "")
    else:
        katman.saveStyleToDatabase(ad, aciklama, True, "")


def _istek_bayragi(ad: str):
    """QgsFeatureRequest bayrağı (QGIS 3.22-3.44 ve QGIS 4 uyumlu)."""
    for kaynak in (getattr(Qgis, "FeatureRequestFlag", None),
                   getattr(QgsFeatureRequest, "Flag", None),
                   QgsFeatureRequest):
        if kaynak is not None and hasattr(kaynak, ad):
            return getattr(kaynak, ad)
    raise AttributeError(f"QgsFeatureRequest bayrağı bulunamadı: {ad}")


REQ_NO_GEOMETRY = _istek_bayragi("NoGeometry")
REQ_SUBSET_OF_ATTRIBUTES = _istek_bayragi("SubsetOfAttributes")


def ozellik_istegi(sutunlar=None, alanlar=None, geometri: bool = False) -> QgsFeatureRequest:
    """Geometri ve öznitelik alt kümesi bayraklarını güvenli sırayla kuran QgsFeatureRequest.

    ``setFlags`` bayrakların hepsini değiştirdiği için önce ``NoGeometry`` verilir, ardından
    ``setSubsetOfAttributes`` ya da ``setNoAttributes`` eklenir; böylece ``Kontrol`` gibi sanal
    alanlar istemeden hesaplanmaz.
    """
    istek = QgsFeatureRequest()
    if not geometri:
        istek.setFlags(REQ_NO_GEOMETRY)
    if sutunlar is None:
        return istek
    liste = list(sutunlar)
    if not liste:
        istek.setNoAttributes()
    elif alanlar is not None:
        istek.setSubsetOfAttributes(liste, alanlar)
    else:
        istek.setSubsetOfAttributes(liste)
    return istek


def silindi_mi(nesne) -> bool:
    """PyQt/SIP C++ nesnesi silindi mi (QGIS 3 ve QGIS 4 uyumlu)."""
    if nesne is None:
        return True
    from qgis.PyQt import sip
    return bool(sip.isdeleted(nesne))


def _indeks_durumu(ad: str):
    for kaynak in (getattr(Qgis, "SpatialIndexPresence", None),
                   getattr(QgsFeatureSource, "SpatialIndexPresence", None)):
        if kaynak is not None and hasattr(kaynak, ad):
            return getattr(kaynak, ad)
    return None


def _gpkg_rtree_var_mi(yol: str, tablo: str) -> bool | None:
    """GeoPackage içinde ``tablo`` için R-tree mekânsal indeksi var mı (salt okunur SQLite sorgusu)."""
    p = Path(yol)
    if not yol or not p.is_file():
        return None
    con = None
    try:
        con = sqlite3.connect(f"{p.resolve().as_uri()}?mode=ro", uri=True, timeout=2)
        if not tablo:
            satir = con.execute(
                "SELECT table_name FROM gpkg_contents WHERE lower(data_type) = 'features' LIMIT 1"
            ).fetchone()
            if not satir:
                return None
            tablo = str(satir[0])
        var = con.execute(
            "SELECT 1 FROM gpkg_extensions WHERE lower(table_name) = lower(?) "
            "AND extension_name = 'gpkg_rtree_index' LIMIT 1",
            (tablo,),
        ).fetchone()
        return var is not None
    except (sqlite3.Error, OSError, ValueError):
        return None
    finally:
        if con is not None:
            with contextlib.suppress(sqlite3.Error):
                con.close()


def mekansal_indeks_var_mi(katman) -> bool | None:
    """Vektör katmanının mekânsal indeksi var mı (True/False; belirlenemiyorsa None).

    GeoPackage katmanlarında doğrudan salt okunur ``gpkg_extensions`` tablosundaki
    ``gpkg_rtree_index`` kaydına bakar (OGR sağlayıcısı boş ya da yeni yazılmış
    tablolarda bazen yanlışlıkla indeks yok bildirebilir); öbür sağlayıcılarda
    ``dataProvider().hasSpatialIndex()`` sonucunu kullanır. Hiçbir nesne okumaz.
    """
    if not isinstance(katman, QgsVectorLayer) or not katman.isValid() or not katman.isSpatial():
        return None
    if katman.providerType() == "ogr":
        parca = QgsProviderRegistry.instance().decodeUri("ogr", katman.source() or "")
        yol = str(parca.get("path") or "")
        tablo = str(parca.get("layerName") or "")
        if yol.lower().endswith(".gpkg"):
            gpkg_durum = _gpkg_rtree_var_mi(yol, tablo)
            if gpkg_durum is not None:
                return gpkg_durum
    dp = katman.dataProvider()
    if dp is None:
        return None
    var_bayrak = _indeks_durumu("SpatialIndexPresent")
    yok_bayrak = _indeks_durumu("SpatialIndexNotPresent")
    with contextlib.suppress(AttributeError, RuntimeError):
        durum = dp.hasSpatialIndex()
        if var_bayrak is not None and durum == var_bayrak:
            return True
        if yok_bayrak is not None and durum == yok_bayrak:
            return False
    return None


def mekansal_indeks_olustur(katman) -> bool:
    """Katmanın veri sağlayıcısında mekânsal indeks oluşturur (GeoPackage / Shapefile)."""
    if not isinstance(katman, QgsVectorLayer) or not katman.isValid() or not katman.isSpatial():
        return False
    dp = katman.dataProvider()
    if dp is None or not hasattr(dp, "createSpatialIndex"):
        return False
    try:
        return bool(dp.createSpatialIndex())
    except RuntimeError:
        return False


def _sadelestirme_bayragi(ad: str):
    """QgsVectorSimplifyMethod bayrağı (QGIS 3.22-3.44 ve QGIS 4 uyumlu)."""
    for kaynak in (getattr(Qgis, "VectorRenderingSimplificationFlag", None),
                   getattr(QgsVectorSimplifyMethod, "SimplifyHint", None),
                   QgsVectorSimplifyMethod):
        if kaynak is not None and hasattr(kaynak, ad):
            return getattr(kaynak, ad)
    return None


SIMPLIFY_GEOMETRY = _sadelestirme_bayragi("GeometrySimplification")


def sadelestirme_durumu_al(katman) -> dict | None:
    """Katmanın C++ çizim geometri sadeleştirme ayarlarının anlık kopyası."""
    if not isinstance(katman, QgsVectorLayer) or not katman.isValid() or not katman.isSpatial():
        return None
    m = katman.simplifyMethod()
    return {
        "hints": int(m.simplifyHints()),
        "threshold": float(m.threshold()),
        "local": bool(m.forceLocalOptimization()),
        "max_scale": float(m.maximumScale()),
        "algorithm": int(m.simplifyAlgorithm()) if hasattr(m, "simplifyAlgorithm") else 0,
        "hints_raw": m.simplifyHints(),
        "algorithm_raw": m.simplifyAlgorithm() if hasattr(m, "simplifyAlgorithm") else None,
    }


def sadelestirme_durumu_yukle(katman, durum: dict | None) -> bool:
    """Saklanmış geometri sadeleştirme ayarlarını katmana geri yükler."""
    if durum is None or not isinstance(katman, QgsVectorLayer) or not katman.isValid():
        return False
    m = QgsVectorSimplifyMethod(katman.simplifyMethod())
    m.setSimplifyHints(durum["hints_raw"])
    m.setThreshold(durum["threshold"])
    m.setForceLocalOptimization(durum["local"])
    m.setMaximumScale(durum["max_scale"])
    if durum.get("algorithm_raw") is not None and hasattr(m, "setSimplifyAlgorithm"):
        m.setSimplifyAlgorithm(durum["algorithm_raw"])
    katman.setSimplifyMethod(m)
    return True


def geometri_sadelestirme_ayarla(katman, etkin: bool, esik: float = 2.0) -> bool:
    """Katmanda C++ ekran çizimi geometri sadeleştirmesini açar (GeoPackage verisine dokunmaz)."""
    if not isinstance(katman, QgsVectorLayer) or not katman.isValid() or not katman.isSpatial():
        return False
    if SIMPLIFY_GEOMETRY is None:
        return False
    m = QgsVectorSimplifyMethod(katman.simplifyMethod())
    if etkin:
        m.setSimplifyHints(SIMPLIFY_GEOMETRY)
        m.setThreshold(float(esik))
        m.setForceLocalOptimization(True)
        m.setMaximumScale(1.0)
    else:
        yok = _sadelestirme_bayragi("NoSimplification")
        if yok is not None:
            m.setSimplifyHints(yok)
    katman.setSimplifyMethod(m)
    return True
