# -*- coding: utf-8 -*-
"""QGIS 3.28 (Qt5) ile QGIS 3.38+ / 4 (Qt6) arasında değişen sabitler."""
from __future__ import annotations

from qgis.core import Qgis, QgsGeometry

if Qgis.versionInt() >= 33800:
    from qgis.PyQt.QtCore import QMetaType
    FIELD_STRING = QMetaType.Type.QString
    FIELD_DOUBLE = QMetaType.Type.Double
    FIELD_INT = QMetaType.Type.Int
    FIELD_LONG = QMetaType.Type.LongLong
else:  # QGIS 3.28 - 3.36
    from qgis.PyQt.QtCore import QVariant
    FIELD_STRING = QVariant.String
    FIELD_DOUBLE = QVariant.Double
    FIELD_INT = QVariant.Int
    FIELD_LONG = QVariant.LongLong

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


def nokta_poligon_suzgeci():
    """QgsMapLayerComboBox.setFilters için nokta + poligon. 3.34+ eski bayrak birleşimini kullanımdan kalkmış sayar."""
    if hasattr(Qgis, "LayerFilters"):
        return Qgis.LayerFilters(Qgis.LayerFilter.PointLayer | Qgis.LayerFilter.PolygonLayer)
    from qgis.core import QgsMapLayerProxyModel
    return QgsMapLayerProxyModel.Filter.PointLayer | QgsMapLayerProxyModel.Filter.PolygonLayer


def stili_veritabanina_yaz(katman, ad: str, aciklama: str) -> None:
    """Stili GeoPackage'a varsayılan olarak yazar (3.42+ saveStyleToDatabaseV2, öncesi eski yöntem)."""
    if hasattr(katman, "saveStyleToDatabaseV2"):
        katman.saveStyleToDatabaseV2(ad, aciklama, True, "")
    else:
        katman.saveStyleToDatabase(ad, aciklama, True, "")
