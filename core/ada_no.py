# -*- coding: utf-8 -*-
"""Ada numaralandırma.

Adalar soldan sağa, yukarıdan aşağıya sıra numarası alır (ada boyunun yarısı kadar yükseklikteki
yatay şeritler içinde soldan sağa). Önek verilebilir; planlama birimi katmanı verilirse birimin adı
(bolge_alani) ya da sırası önek olur ve sıra her birimde baştan başlar. Var olan numaralar korunur, yalnız boş adalar numaralanır
(yeniden=True ise hepsi baştan). Bölünen adanın en büyük parçası numarasını korur, diğer parçalar
boş kalır ve bir sonraki numaralandırmada yeni numara alır. Kavşak adaları numaralanmaz.
"""
from __future__ import annotations

import re
import statistics

from qgis.core import QgsFeatureRequest, QgsProject

from .kural_kopyasi import cpp_kopya

ADA_NO = "AdaNo"
GORUNUR_DEGISKENI = "nip_ada_no_goster"
ETIKET = "ADA NO"


def ada_no_alani_tamamla(katman) -> bool:
    from qgis.core import QgsField

    from .compat import FIELD_STRING
    if katman is None or katman.fields().indexOf(ADA_NO) >= 0:
        return False
    try:
        if katman.dataProvider().addAttributes([QgsField(ADA_NO, FIELD_STRING)]):
            katman.updateFields()
            return True
    except Exception:  # salt okunur kaynak
        return False
    return False


def _sira(noktalar: list, bant: float) -> list:
    """[(anahtar, x, y)] -> soldan sağa, yukarıdan aşağıya sıralı anahtarlar."""
    return [a for a, _x, _y in sorted(noktalar, key=lambda t: (-round(t[2] / bant), t[1]))]


def sira_bandi(boylar: list) -> float:
    """Şerit yüksekliği: ada boylarının (karekök alan) ortancasının yarısı, en az 1 m."""
    return max(1.0, statistics.median(boylar) * 0.5) if boylar else 1.0


def _sonraki(var_olan: set, onek: str) -> int:
    en_buyuk = 0
    for no in var_olan:
        m = re.fullmatch(re.escape(onek) + r"(\d+)", no)
        if m:
            en_buyuk = max(en_buyuk, int(m.group(1)))
    return en_buyuk + 1


def numarala(project=None, onek: str = "", bolge_katmani=None, bolge_alani: str | None = None,
             yeniden: bool = False) -> dict:
    """Adaları numaralar. Dönüş: {"numaralanan", "korunan", "katmanlar"}."""
    from qgis.core import QgsCoordinateTransform, QgsGeometry

    from ..maptools.mpyy_road_tool import _duzenle
    from . import plan_araclari as pa
    from .mpyy_road import _alt
    project = project or QgsProject.instance()
    katmanlar = [k for k in pa.ada_katmanlari(project) if k is not None]
    if not katmanlar:
        raise ValueError("Projede ada katmanı yok.")
    for k in katmanlar:
        ada_no_alani_tamamla(_alt(k))
    bolgeler = []
    if bolge_katmani is not None:
        don = QgsCoordinateTransform(bolge_katmani.crs(), katmanlar[0].crs(), project)
        for i, bf in enumerate(sorted(bolge_katmani.getFeatures(), key=lambda f: f.id())):
            if not bf.hasGeometry():
                continue
            g = QgsGeometry(bf.geometry())
            g.transform(don)
            ad = bf[bolge_alani] if bolge_alani and bolge_katmani.fields().indexOf(bolge_alani) >= 0 else None
            bolgeler.append((f"{ad if not pa._bos(ad) else i + 1}-", g))
    adaylar = {}  # önek -> [(anahtar, x, y)]
    mevcut = {}  # önek -> set(no)
    boylar = []
    for k in katmanlar:
        alt = _alt(k)
        ni, ki = alt.fields().indexOf(ADA_NO), alt.fields().indexOf(pa.KAVSAK_ALANI)
        okunan = [i for i in range(alt.fields().count()) if alt.fields().at(i).name() != "Kontrol"]
        for f in k.getFeatures(QgsFeatureRequest().setSubsetOfAttributes(okunan)):
            if not f.hasGeometry() or not pa._ada_mi(k, f):
                continue
            if ki >= 0 and not pa._bos(f.attribute(ki)):
                continue
            g = f.geometry()
            p = g.pointOnSurface().asPoint()
            bolge_onek = next((o for o, bg in bolgeler if bg.contains(g.pointOnSurface())), "") if bolgeler else ""
            tam_onek = onek + bolge_onek
            no = f.attribute(ni) if ni >= 0 else None
            boylar.append(g.area() ** 0.5)
            if not yeniden and not pa._bos(no):
                mevcut.setdefault(tam_onek, set()).add(str(no))
                continue
            adaylar.setdefault(tam_onek, []).append(((id(alt), f.id()), p.x(), p.y()))
    bant = sira_bandi(boylar)
    yazilacak = {}  # (katman id, fid) -> no
    for tam_onek, noktalar in adaylar.items():
        sayi = 1 if yeniden else _sonraki(mevcut.get(tam_onek, set()), tam_onek)
        for anahtar in _sira(noktalar, bant):
            yazilacak[anahtar] = f"{tam_onek}{sayi}"
            sayi += 1
    for k in katmanlar:
        alt = _alt(k)
        ni = alt.fields().indexOf(ADA_NO)
        kendi = {fid: no for (kid, fid), no in yazilacak.items() if kid == id(alt)}
        if not kendi or ni < 0:
            continue
        if alt.isEditable() or alt.dataProvider().name() != "memory":
            _duzenle(alt, "Adaları numarala", lambda a=alt, d=kendi, i=ni: [a.changeAttributeValue(fid, i, no)
                                                                          for fid, no in d.items()])
        else:  # resmî şemanın bellekteki ara katmanı
            alt.dataProvider().changeAttributeValues({fid: {ni: no} for fid, no in kendi.items()})
        alt.triggerRepaint()
    return {"numaralanan": len(yazilacak), "korunan": sum(len(v) for v in mevcut.values()),
            "katmanlar": len(katmanlar)}


def etiket_kur(katman, olcek: int | None = None) -> None:
    """Ada numarası etiketi (ada ortasında, 3 mm, beyaz haleli); katmandaki öbür etiket kuralları korunur."""
    from qgis.core import (Qgis, QgsPalLayerSettings, QgsProject, QgsRuleBasedLabeling, QgsTextBufferSettings,
                           QgsTextFormat, QgsVectorLayerSimpleLabeling)
    from qgis.PyQt.QtGui import QColor, QFont

    from .plan_olcegi import katman_olcegi, olcek_gecerli
    if katman is None or katman.fields().indexOf(ADA_NO) < 0:
        return
    mevcut = katman.labeling() if katman.labelsEnabled() else None
    if isinstance(mevcut, QgsRuleBasedLabeling):
        kok = mevcut.rootRule().clone()
        for i in reversed(range(len(kok.children()))):  # etiket kuralında removeChild yok
            if kok.children()[i].description() == ETIKET:
                kok.removeChildAt(i)
    else:
        kok = cpp_kopya(QgsRuleBasedLabeling.Rule(None))
        if isinstance(mevcut, QgsVectorLayerSimpleLabeling):
            kok.appendChild(cpp_kopya(QgsRuleBasedLabeling.Rule(QgsPalLayerSettings(mevcut.settings()))))
    secili = olcek_gecerli(olcek) if olcek is not None else katman_olcegi(katman, QgsProject.instance())
    carpan = secili / 1000.0
    ayar = QgsPalLayerSettings()
    ayar.fieldName = ADA_NO
    ayar.placement = Qgis.LabelPlacement.OverPoint
    ayar.centroidInside = True
    fmt = QgsTextFormat()
    fmt.setFont(QFont("Arial"))
    fmt.setSizeUnit(Qgis.RenderUnit.MetersInMapUnits)
    fmt.setSize(3 * carpan)
    fmt.setColor(QColor(17, 24, 39))
    hale = QgsTextBufferSettings()
    hale.setEnabled(True)
    hale.setSizeUnit(Qgis.RenderUnit.MetersInMapUnits)
    hale.setSize(0.6 * carpan)
    hale.setColor(QColor(255, 255, 255))
    fmt.setBuffer(hale)
    ayar.setFormat(fmt)
    kural = cpp_kopya(QgsRuleBasedLabeling.Rule(ayar))
    kural.setFilterExpression(f"\"{ADA_NO}\" IS NOT NULL AND coalesce(@{GORUNUR_DEGISKENI}, 1) = 1")
    kural.setDescription(ETIKET)
    kok.appendChild(kural)
    katman.setLabeling(QgsRuleBasedLabeling(kok))
    katman.setLabelsEnabled(True)
    katman.triggerRepaint()
