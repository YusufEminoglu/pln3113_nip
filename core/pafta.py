# -*- coding: utf-8 -*-
"""1/5000 plan paftası: QGIS yazdırma düzeni ve PDF.

Pafta alanı plan onama sınırıdır (PlanSiniri); çizilmemişse plan katmanlarının kapsamı alınır.
Alan, seçilen kağıdın harita çerçevesi ölçekle metreye çevrilerek bir ızgaraya bölünür; yalnız
alana değen hücreler pafta olur. Tek hücrede pafta adı "1", birden çok hücrede satır harfi ve
sütun numarasıdır (A1, A2, B1 ...).

Düzen: harita (ölçek tam olarak 1/olcek; semboller 1/5000'e göre map unit ile tasarlandığı için),
haritadaki nesnelere süzülmüş lejant, kuzey oku, metre çizgi ölçeği ve künye. Yatay kağıtta lejant
ve künye sağdaki şeritte, dikey kağıtta alttaki şerittedir.

Saf kısım (kağıt boyutu, harita alanı, ızgara adları) QGIS çizimi gerektirmez.
"""
from __future__ import annotations

import datetime
import math
import os
import re

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsFillSymbol,
    QgsGeometry,
    QgsLayoutExporter,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemPicture,
    QgsLayoutItemScaleBar,
    QgsLayoutItemShape,
    QgsLayoutMeasurement,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsLegendStyle,
    QgsPrintLayout,
    QgsProject,
    QgsRectangle,
    QgsTextFormat,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QFont

# ISO kağıt boyutları, dikey (genişlik, yükseklik) mm
KAGITLAR = {"A0": (841.0, 1189.0), "A1": (594.0, 841.0), "A2": (420.0, 594.0), "A3": (297.0, 420.0)}
# Lejant ve künye şeridinin eni (yatayda) ya da yüksekliği (dikeyde), mm
SERIT_MM = {"A0": 170.0, "A1": 140.0, "A2": 110.0, "A3": 85.0}
# Yazı boyutu çarpanı: küçük kağıtta yazılar da küçülür
YAZI_CARPANI = {"A0": 1.2, "A1": 1.0, "A2": 0.85, "A3": 0.75}
PAY_MM = 10.0   # kağıt kenarından boşluk
ARA_MM = 5.0    # harita ile şerit arası
KUZEY_OKU = "arrows/NorthArrow_02.svg"
TUR = "mpyy_tur"
PLAN_SINIRI = "PlanSiniri"


# ---------------------------------------------------------------------------
# Kağıt ve ızgara (saf)
# ---------------------------------------------------------------------------
def kagit_boyutu(kagit: str, yatay: bool = True) -> tuple:
    """(genişlik, yükseklik) mm. Bilinmeyen kağıtta ValueError."""
    k = str(kagit or "").strip().upper()
    if k not in KAGITLAR:
        raise ValueError(f"Bilinmeyen kağıt boyutu: {kagit!r}. Geçerli boyutlar: {', '.join(KAGITLAR)}")
    g, y = KAGITLAR[k]
    return (y, g) if yatay else (g, y)


def _yerlesim(kagit: str, yatay: bool, pay_mm: float = PAY_MM) -> dict:
    """Haritanın ve şeridin kağıttaki yeri (mm): {'kagit': (g, y), 'harita': (x, y, g, y), 'serit': (...)}"""
    g, y = kagit_boyutu(kagit, yatay)
    s = SERIT_MM[str(kagit).strip().upper()]
    if yatay:
        harita = (pay_mm, pay_mm, g - 2 * pay_mm - s - ARA_MM, y - 2 * pay_mm)
        serit = (g - pay_mm - s, pay_mm, s, y - 2 * pay_mm)
    else:
        harita = (pay_mm, pay_mm, g - 2 * pay_mm, y - 2 * pay_mm - s - ARA_MM)
        serit = (pay_mm, y - pay_mm - s, g - 2 * pay_mm, s)
    if harita[2] <= 0 or harita[3] <= 0:
        raise ValueError(f"Kenar payı ({pay_mm} mm) bu kağıtta harita alanı bırakmıyor")
    return {"kagit": (g, y), "harita": harita, "serit": serit}


def harita_alani_mm(kagit: str = "A1", yatay: bool = True, pay_mm: float = PAY_MM) -> tuple:
    """Kağıttaki harita çerçevesinin (genişlik, yükseklik) mm'si: kenar payı ve künye şeridi düşülmüş."""
    _x, _y, g, y = _yerlesim(kagit, yatay, pay_mm)["harita"]
    return g, y


def satir_harfi(i: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA ..."""
    harf = ""
    i += 1
    while i > 0:
        i, k = divmod(i - 1, 26)
        harf = chr(65 + k) + harf
    return harf


class Pafta(QgsRectangle):
    """Pafta çerçevesinin kapsamı (harita birimi) ve adı."""

    def __init__(self, rect, ad="1", satir=0, sutun=0):
        super().__init__(rect)
        self.ad = ad
        self.satir = satir
        self.sutun = sutun


def paftalar(alan: QgsGeometry, olcek=5000, kagit="A1", yatay=True, pay_mm=PAY_MM) -> list:
    """Alanı örten pafta çerçeveleri (Pafta, yani QgsRectangle; .ad pafta adıdır).

    Çerçeve boyutu: harita alanı mm x ölçek / 1000 metre. Izgara alanın sınır kutusuna ortalanır;
    alana değmeyen hücreler atılır. Sıra: üst satırdan alta, soldan sağa.
    """
    fg_mm, fy_mm = harita_alani_mm(kagit, yatay, pay_mm)
    if not olcek or olcek <= 0:
        raise ValueError(f"Geçersiz ölçek: {olcek}")
    if alan is None or alan.isEmpty():
        raise ValueError("Pafta alanı boş")
    fg, fy = fg_mm * olcek / 1000.0, fy_mm * olcek / 1000.0
    kutu = alan.boundingBox()
    ns = max(1, math.ceil(kutu.width() / fg - 1e-9))
    nr = max(1, math.ceil(kutu.height() / fy - 1e-9))
    x0 = kutu.center().x() - ns * fg / 2.0
    ust = kutu.center().y() + nr * fy / 2.0
    alansal = alan.type() == QgsWkbTypes.GeometryType.PolygonGeometry
    hucreler = []
    for r in range(nr):
        for c in range(ns):
            rect = QgsRectangle(x0 + c * fg, ust - (r + 1) * fy, x0 + (c + 1) * fg, ust - r * fy)
            hg = QgsGeometry.fromRect(rect)
            if not alan.intersects(hg):
                continue
            if alansal and alan.intersection(hg).area() <= 1e-6:
                continue  # yalnız kenardan değiyor
            hucreler.append((r, c, rect))
    tek = len(hucreler) == 1
    return [Pafta(rect, "1" if tek else f"{satir_harfi(r)}{c + 1}", r, c) for r, c, rect in hucreler]


# ---------------------------------------------------------------------------
# Plan katmanları ve pafta alanı
# ---------------------------------------------------------------------------
def _mekansal(lyr) -> bool:
    return lyr is not None and lyr.isValid() and (
        not isinstance(lyr, QgsVectorLayer) or lyr.geometryType() not in (
            QgsWkbTypes.GeometryType.NullGeometry, QgsWkbTypes.GeometryType.UnknownGeometry))


def plan_katmanlari(project=None) -> list:
    """Birleşik şemada alan, çizgi, nokta katmanları; resmî şemada MPYY türü işaretli mekânsal katmanlar."""
    from .nip_birlesik import birlesik_katman
    from .nip_workspace import MPYY_TYPE_PROPERTY
    project = project or QgsProject.instance()
    birlesik = [birlesik_katman(s, project) for s in ("alan", "cizgi", "nokta")]
    birlesik = [lyr for lyr in birlesik if _mekansal(lyr)]
    if birlesik:
        return birlesik
    return [lyr for lyr in project.mapLayers().values()
            if isinstance(lyr, QgsVectorLayer) and lyr.customProperty(MPYY_TYPE_PROPERTY) and _mekansal(lyr)]


def plan_crs(project=None):
    """Paftanın koordinat sistemi: projeninki (metrik ise), değilse plan katmanınınki."""
    project = project or QgsProject.instance()
    crs = project.crs()
    if crs.isValid() and not crs.isGeographic():
        return crs
    for lyr in plan_katmanlari(project):
        if lyr.crs().isValid() and not lyr.crs().isGeographic():
            return lyr.crs()
    return crs


def _donustur(geom: QgsGeometry, kaynak, hedef, project) -> QgsGeometry:
    if kaynak.isValid() and hedef.isValid() and kaynak != hedef:
        geom = QgsGeometry(geom)
        geom.transform(QgsCoordinateTransform(kaynak, hedef, project))
    return geom


def _sinir_nesneleri(project) -> list:
    """(katman, [geometri]) plan onama sınırları."""
    from .nip_birlesik import birlesik_katman
    from .nip_workspace import find_mpyy_layer
    sonuc = []
    alan = birlesik_katman("alan", project)
    if alan is not None and alan.fields().indexFromName(TUR) >= 0:
        req = QgsFeatureRequest().setFilterExpression(f"\"{TUR}\" = '{PLAN_SINIRI}'")
        sonuc.append((alan, [f.geometry() for f in alan.getFeatures(req) if f.hasGeometry()]))
    sinir = find_mpyy_layer(PLAN_SINIRI, project)
    if sinir is not None and sinir is not alan:
        sonuc.append((sinir, [f.geometry() for f in sinir.getFeatures() if f.hasGeometry()]))
    return sonuc


def pafta_alani(project=None) -> QgsGeometry:
    """Plan onama sınırlarının birleşimi; sınır yoksa plan katmanlarının kapsamı (paftanın CRS'inde)."""
    project = project or QgsProject.instance()
    hedef = plan_crs(project)
    parcalar = []
    for lyr, geoms in _sinir_nesneleri(project):
        parcalar += [_donustur(g, lyr.crs(), hedef, project) for g in geoms if not g.isEmpty()]
    if parcalar:
        birlesim = QgsGeometry.unaryUnion(parcalar)
        if birlesim is not None and not birlesim.isEmpty():
            return birlesim
    kapsam = QgsRectangle()
    kapsam.setNull()
    for lyr in plan_katmanlari(project) or _gorunur_katmanlar(project):
        if isinstance(lyr, QgsVectorLayer):
            lyr.updateExtents()
            if lyr.featureCount() == 0:
                continue
        e = lyr.extent()
        if e.isNull():
            continue
        kapsam.combineExtentWith(_donustur(QgsGeometry.fromRect(e), lyr.crs(), hedef, project).boundingBox())
    if kapsam.isNull() or kapsam.width() <= 0 or kapsam.height() <= 0:
        raise ValueError("Pafta alanı bulunamadı: plan onama sınırı (PlanSiniri) yok ve plan katmanları boş")
    return QgsGeometry.fromRect(kapsam)


def _gorunur_katmanlar(project) -> list:
    """Katman ağacında görünen mekânsal katmanlar, üstten alta (çizim sırası)."""
    root = project.layerTreeRoot()
    sonuc = []
    for lyr in root.layerOrder():
        dugum = root.findLayer(lyr.id())
        if dugum is not None and dugum.isVisible() and _mekansal(lyr):
            sonuc.append(lyr)
    return sonuc


def _plan_adi(project) -> str:
    """Plan onama sınırındaki PlanAdi; yoksa proje başlığı."""
    from .nip_birlesik import birlesik_katman
    from .nip_workspace import find_mpyy_layer
    for lyr in (birlesik_katman("alan", project), find_mpyy_layer(PLAN_SINIRI, project)):
        if lyr is None or lyr.fields().indexFromName("PlanAdi") < 0:
            continue
        req = QgsFeatureRequest()
        if lyr.fields().indexFromName(TUR) >= 0:
            req.setFilterExpression(f"\"{TUR}\" = '{PLAN_SINIRI}'")
        for f in lyr.getFeatures(req):
            v = f["PlanAdi"]
            if v is not None and not (hasattr(v, "isNull") and v.isNull()) and str(v).strip():
                return str(v).strip()
    return project.title() or "Nazım İmar Planı"


# ---------------------------------------------------------------------------
# Düzen
# ---------------------------------------------------------------------------
def _yazi(boyut: float, kalin=False) -> QgsTextFormat:
    fmt = QgsTextFormat()
    f = QFont()
    f.setBold(kalin)
    fmt.setFont(f)
    fmt.setSize(boyut)
    fmt.setSizeUnit(Qgis.RenderUnit.Points)
    return fmt


def _yerlestir(item, x, y, g, h):
    item.attemptMove(QgsLayoutPoint(x, y, Qgis.LayoutUnit.Millimeters))
    item.attemptResize(QgsLayoutSize(g, h, Qgis.LayoutUnit.Millimeters))


def _etiket(duzen, kimlik, metin, x, y, g, h, boyut, kalin=False, hizala=Qt.AlignmentFlag.AlignLeft):
    lbl = QgsLayoutItemLabel(duzen)
    lbl.setId(kimlik)
    lbl.setText(metin)
    lbl.setTextFormat(_yazi(boyut, kalin))
    lbl.setHAlign(hizala)
    lbl.setVAlign(Qt.AlignmentFlag.AlignVCenter)
    duzen.addLayoutItem(lbl)
    _yerlestir(lbl, x, y, g, h)
    return lbl


def kuzey_oku_svg() -> str | None:
    """QGIS ile gelen kuzey oku SVG'si (yoksa None)."""
    for yol in QgsApplication.svgPaths():
        aday = os.path.join(yol, *KUZEY_OKU.split("/"))
        if os.path.isfile(aday):
            return aday
    return None


def _kuzey_oku(duzen, harita, x, y, g, h, carpan):
    svg = kuzey_oku_svg()
    if svg:
        pic = QgsLayoutItemPicture(duzen)
        pic.setId("kuzey_oku")
        pic.setPicturePath(svg)
        pic.setLinkedMap(harita)
        duzen.addLayoutItem(pic)
        _yerlestir(pic, x, y, g, h)
        return pic
    return _etiket(duzen, "kuzey_oku", "K\n↑", x, y, g, h, 18 * carpan, True, Qt.AlignmentFlag.AlignHCenter)


def _olcek_cubugu(duzen, harita, olcek, x, y, g, h, carpan):
    """Metre çizgi ölçeği: parça boyu kağıtta en az 15 mm olan ilk yuvarlak değer."""
    parca_m = 1000.0
    for aday in (10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000):
        if aday * 1000.0 / olcek >= 15.0:
            parca_m = float(aday)
            break
    parca_mm = parca_m * 1000.0 / olcek
    adet = max(1, min(5, int((g * 0.85) // parca_mm)))
    sb = QgsLayoutItemScaleBar(duzen)
    sb.setId("olcek_cubugu")
    sb.setStyle("Single Box")
    duzen.addLayoutItem(sb)
    sb.setLinkedMap(harita)
    sb.setUnits(Qgis.DistanceUnit.Meters)
    sb.setUnitLabel("m")
    sb.setMapUnitsPerScaleBarUnit(1.0)
    sb.setSegmentSizeMode(Qgis.ScaleBarSegmentSizeMode.Fixed)
    sb.setUnitsPerSegment(parca_m)
    sb.setNumberOfSegments(adet)
    sb.setNumberOfSegmentsLeft(0)
    sb.setHeight(2.5 * carpan)
    sb.setTextFormat(_yazi(8 * carpan))
    sb.attemptMove(QgsLayoutPoint(x, y, Qgis.LayoutUnit.Millimeters))
    sb.update()
    return sb


def _lejant(duzen, harita, katmanlar, x, y, g, h, carpan, sutun=1):
    leg = QgsLayoutItemLegend(duzen)
    leg.setId("lejant")
    leg.setTitle("LEJANT")
    duzen.addLayoutItem(leg)
    leg.setLinkedMap(harita)
    # Lejant proje ağacını izlemez: yalnız haritadaki katmanlar (Tablolar grubu girmez).
    if hasattr(leg, "setSyncMode") and hasattr(Qgis, "LegendSyncMode"):
        leg.setSyncMode(Qgis.LegendSyncMode.Manual)
    else:
        leg.setAutoUpdateModel(False)
    kok = leg.model().rootGroup()
    kok.removeAllChildren()
    # MPYY lejantı (sunum grubu) görünürse lejant onun üst grup > alt sınıf ağacıyla kurulur.
    from .mpyy_lejant import lejant_agacina_ekle, sunum_grubu
    sunum = sunum_grubu(duzen.project())
    agacta = set(lejant_agacina_ekle(kok, sunum)) if sunum is not None and sunum.isVisible() else set()
    for lyr in katmanlar:
        if lyr.id() not in agacta:
            kok.addLayer(lyr)
    leg.setLegendFilterByMapEnabled(True)
    leg.setColumnCount(sutun)
    leg.setSplitLayer(True)
    leg.setSymbolWidth(8 * carpan)
    leg.setSymbolHeight(4 * carpan)
    for stil, boyut, kalin in ((QgsLegendStyle.Style.Title, 11, True), (QgsLegendStyle.Style.Group, 9, True),
                               (QgsLegendStyle.Style.Subgroup, 8, True), (QgsLegendStyle.Style.SymbolLabel, 7, False)):
        st = leg.style(stil)
        st.setTextFormat(_yazi(boyut * carpan, kalin))
        leg.setStyle(stil, st)
    leg.setResizeToContents(False)
    _yerlestir(leg, x, y, g, h)
    leg.updateLegend()
    return leg


def _cerceve(duzen, kimlik, x, y, g, h, kalinlik=0.3):
    sekil = QgsLayoutItemShape(duzen)
    sekil.setId(kimlik)
    sekil.setShapeType(QgsLayoutItemShape.Shape.Rectangle)
    sekil.setSymbol(QgsFillSymbol.createSimple({"color": "255,255,255,0", "outline_color": "0,0,0",
                                                "outline_width": str(kalinlik), "outline_width_unit": "MM"}))
    duzen.addLayoutItem(sekil)
    _yerlestir(sekil, x, y, g, h)
    return sekil


def _kunye(duzen, kunye: dict, x, y, g, h, carpan):
    """Künye kutusu: plan adı, plan türü, pafta, ölçek, tarih, hazırlayan."""
    _cerceve(duzen, "kunye_cerceve", x, y, g, h)
    satirlar = [
        ("kunye_plan_adi", kunye["plan_adi"], 12, True),
        ("kunye_baslik", kunye["baslik"], 10, True),
        ("kunye_pafta", f"Pafta: {kunye['pafta']}", 9, False),
        ("kunye_olcek", f"Ölçek: {kunye['olcek']}", 9, False),
        ("kunye_tarih", f"Tarih: {kunye['tarih']}", 8, False),
        ("kunye_hazirlayan", f"Hazırlayan: {kunye['hazirlayan']}", 8, False),
    ]
    ic = 3.0
    satir_h = (h - 2 * ic) / len(satirlar)
    return [_etiket(duzen, k, m, x + ic, y + ic + i * satir_h, g - 2 * ic, satir_h, b * carpan, kalin)
            for i, (k, m, b, kalin) in enumerate(satirlar)]


def _kunye_degerleri(project, kunye, olcek, kapsam) -> dict:
    d = {
        "plan_adi": _plan_adi(project),
        "baslik": f"1/{olcek:g} Nazım İmar Planı",
        "pafta": getattr(kapsam, "ad", "1"),
        "olcek": f"1/{olcek:g}",
        "tarih": datetime.date.today().strftime("%d.%m.%Y"),
        "hazirlayan": "-",
    }
    for k, v in (kunye or {}).items():
        if v is not None and str(v) != "":
            d[k] = str(v)
    return d


def pafta_duzeni(project, kapsam: QgsRectangle, olcek=5000, kagit="A1", yatay=True, kunye: dict | None = None,
                 ad="Pafta", pay_mm=PAY_MM) -> QgsPrintLayout:
    """Tek paftanın yazdırma düzeni. Harita kapsama ortalanır, ölçeği tam olarak 1/olcek'tir."""
    project = project or QgsProject.instance()
    yer = _yerlesim(kagit, yatay, pay_mm)
    k = str(kagit).strip().upper()
    carpan = YAZI_CARPANI[k]
    duzen = QgsPrintLayout(project)
    duzen.initializeDefaults()
    duzen.setName(ad)
    sayfa = duzen.pageCollection().page(0)
    sayfa.setPageSize(QgsLayoutSize(*yer["kagit"], Qgis.LayoutUnit.Millimeters))

    katmanlar = _gorunur_katmanlar(project) or plan_katmanlari(project)
    hx, hy, hg, hh = yer["harita"]
    harita = QgsLayoutItemMap(duzen)
    harita.setId("harita")
    duzen.addLayoutItem(harita)
    _yerlestir(harita, hx, hy, hg, hh)
    harita.setCrs(plan_crs(project))
    harita.setLayers(katmanlar)
    harita.setKeepLayerSet(True)
    merkez = kapsam.center()
    yg, yy = hg * olcek / 2000.0, hh * olcek / 2000.0
    harita.setExtent(QgsRectangle(merkez.x() - yg, merkez.y() - yy, merkez.x() + yg, merkez.y() + yy))
    harita.setScale(olcek)
    harita.setFrameEnabled(True)
    harita.setFrameStrokeWidth(QgsLayoutMeasurement(0.3, Qgis.LayoutUnit.Millimeters))

    sx, sy, sg, sh = yer["serit"]
    ok = 22.0 * carpan
    if yatay:
        # Şerit dikey: üstte kuzey oku ve çizgi ölçeği, ortada lejant, altta künye
        kunye_h = min(80.0 * carpan, sh * 0.3)
        _kuzey_oku(duzen, harita, sx + (sg - ok) / 2, sy, ok, ok, carpan)
        _olcek_cubugu(duzen, harita, olcek, sx, sy + ok + 3, sg, 12 * carpan, carpan)
        ly = sy + ok + 3 + 14 * carpan + 3
        _lejant(duzen, harita, katmanlar, sx, ly, sg, sy + sh - kunye_h - 3 - ly, carpan)
        _kunye(duzen, _kunye_degerleri(project, kunye, olcek, kapsam), sx, sy + sh - kunye_h, sg, kunye_h, carpan)
    else:
        # Şerit yatay: solda lejant, ortada kuzey oku ve çizgi ölçeği, sağda künye
        lg = sg * 0.5
        og = sg * 0.18
        kg = sg - lg - og - 6
        _lejant(duzen, harita, katmanlar, sx, sy, lg, sh, carpan, sutun=2)
        ox = sx + lg + 3
        _kuzey_oku(duzen, harita, ox + (og - min(ok, og)) / 2, sy, min(ok, og), min(ok, og), carpan)
        _olcek_cubugu(duzen, harita, olcek, ox, sy + min(ok, og) + 3, og, 12 * carpan, carpan)
        _kunye(duzen, _kunye_degerleri(project, kunye, olcek, kapsam), sx + sg - kg, sy, kg, sh, carpan)
    return duzen


def harita_ogesi(duzen) -> QgsLayoutItemMap | None:
    return next((i for i in duzen.items() if isinstance(i, QgsLayoutItemMap)), None)


def lejant_ogesi(duzen) -> QgsLayoutItemLegend | None:
    return next((i for i in duzen.items() if isinstance(i, QgsLayoutItemLegend)), None)


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def pdf_yaz(duzen, yol) -> str:
    """Düzeni PDF'e yazar; yolu döndürür. Yazılamazsa ValueError."""
    yol = str(yol)
    klasor = os.path.dirname(os.path.abspath(yol))
    try:
        os.makedirs(klasor, exist_ok=True)
    except OSError as e:
        raise ValueError(f"PDF klasörü oluşturulamadı ({klasor}): {e}") from e
    leg = lejant_ogesi(duzen)
    if leg is not None:
        leg.updateFilterByMap(False)
    ayar = QgsLayoutExporter.PdfExportSettings()
    ayar.rasterizeWholeImage = False
    disa = QgsLayoutExporter(duzen)
    sonuc = disa.exportToPdf(yol, ayar)
    if sonuc != QgsLayoutExporter.ExportResult.Success or not os.path.isfile(yol):
        neden = disa.errorMessage() if hasattr(disa, "errorMessage") else ""
        raise ValueError(f"PDF yazılamadı ({yol}): dışa aktarma sonucu {int(sonuc)}" + (f", {neden}" if neden else ""))
    return yol


def _dosya_adi(metin: str) -> str:
    return re.sub(r"[^\w.-]+", "_", metin, flags=re.UNICODE).strip("_") or "pafta"


def paftalari_yaz(project, klasor, olcek=5000, kagit="A1", yatay=True, kunye=None, yoneticiye_ekle=True,
                  ad="Pafta", pay_mm=PAY_MM) -> list:
    """Pafta alanını paftalara böler, her paftayı ayrı PDF'e yazar; yolları döndürür.

    yoneticiye_ekle: düzenler projenin düzen yöneticisine de eklenir (aynı adlı düzen değiştirilir),
    kullanıcı onları QGIS'te açıp düzenleyebilir.
    """
    project = project or QgsProject.instance()
    hucreler = paftalar(pafta_alani(project), olcek, kagit, yatay, pay_mm)
    os.makedirs(klasor, exist_ok=True)
    yollar = []
    for p in hucreler:
        bilgi = dict(kunye or {})
        bilgi.setdefault("pafta", p.ad if len(hucreler) == 1 else f"{p.ad} ({len(hucreler)} paftadan)")
        duzen_adi = f"{ad} {p.ad}"
        duzen = pafta_duzeni(project, p, olcek, kagit, yatay, bilgi, duzen_adi, pay_mm)
        yollar.append(pdf_yaz(duzen, os.path.join(klasor, f"{_dosya_adi(duzen_adi)}.pdf")))
        if yoneticiye_ekle:
            yonetici = project.layoutManager()
            eski = yonetici.layoutByName(duzen_adi)
            if eski is not None:
                yonetici.removeLayout(eski)
            yonetici.addLayout(duzen)
    return yollar
