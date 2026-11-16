# -*- coding: utf-8 -*-
"""QGIS 3.22 (Qt5) ile QGIS 3.38+ / 4 (Qt6) arasında değişen sabitler.

Alan türleri: ``QgsField(ad, FIELD_DOUBLE)``. QGIS 3.38'den beri ``QgsField`` QMetaType alır ve
QVariant.Type kurucusu kullanımdan kalkmıştır (3.44'te DeprecationWarning verir); 3.38 öncesinde
QMetaType kurucusu yoktur. Bu yüzden alan türü her yerde buradaki sabitlerden alınır, eklentinin
başka hiçbir dosyası ``QVariant.X`` yazmaz.
"""
from __future__ import annotations

from qgis.core import Qgis, QgsGeometry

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
