# -*- coding: utf-8 -*-
"""QgsSpatialIndex'e sınır kutusuyla güvenli ekleme.

QGIS 3.44'te ``QgsSpatialIndex.addFeature(kimlik, QgsRectangle)`` boş geometrinin null kutusunu ya da sonlu
olmayan, aşırı büyük bir kutuyu ayıklamaz; libspatialindex R*-ağacı bölünürken QGIS düşer (access violation,
yığında ``QgsSpatialIndex::addFeature`` > ``qsort``). Boş geometri öğrenci planında ``hasGeometry()`` doğru
dönen bir nesnede bile bulunabilir (ör. ``LineString EMPTY``). Nesneyle ekleme (``addFeature(QgsFeature)``)
bunları kendisi ayıklar; kutuyla eklemeler buradan geçer.
"""
from __future__ import annotations

import math

KOORDINAT_SINIRI = 1e12  # metre: projeli planlarda bundan büyük koordinat yoktur


def kutu_gecerli(kutu) -> bool:
    """Kutu null değil, dört kenarı sonlu ve makul, en küçük <= en büyük mü (sıfır genişlik geçerlidir)."""
    if kutu is None or kutu.isNull():
        return False
    x0, y0, x1, y1 = kutu.xMinimum(), kutu.yMinimum(), kutu.xMaximum(), kutu.yMaximum()
    if not all(math.isfinite(v) and abs(v) < KOORDINAT_SINIRI for v in (x0, y0, x1, y1)):
        return False
    return x0 <= x1 and y0 <= y1


def dizine_ekle(dizin, kimlik, kutu) -> bool:
    """``dizin.addFeature(kimlik, kutu)``; geçersiz kutu eklenmez (False)."""
    if not kutu_gecerli(kutu):
        return False
    return bool(dizin.addFeature(kimlik, kutu))
