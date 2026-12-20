# -*- coding: utf-8 -*-
"""1/5000 plan paftası: QGIS yazdırma düzeni; PDF, PNG, JPG, TIFF, SVG ya da HTML çıktısı.

Pafta alanı plan onama sınırıdır (PlanSiniri); çizilmemişse plan katmanlarının kapsamı alınır.
Alan, seçilen kağıdın harita çerçevesi ölçekle metreye çevrilerek bir ızgaraya bölünür; yalnız
alana değen hücreler pafta olur. Tek hücrede pafta adı "1", birden çok hücrede satır harfi ve
sütun numarasıdır (A1, A2, B1 ...); çok paftada her paftanın şeridinde pafta anahtarı (ızgara, sınır ve
o paftanın yeri) çizilir.

Özel boy (kagit="OZEL"): alanın tamamı tek sayfaya sığar; sayfa, ölçekteki sınır kutusu, kenar payı ve
şerit kadar büyütülür (plotter rulosu için). Ölçek her düzende haritaya veri tanımlı olarak kilitlenir:
düzen QGIS'te elle düzenlenirken çerçeve büyütülür, içerik kaydırılır, sayfa değişir, ölçek değişmez.

Raster çıktıların (PNG, JPG, TIFF) yanına dünya dosyası yazılır; DPI, sayfa çok büyükse bellek için düşürülür
(raster_dpi). HTML, paftaların ekran çözünürlüğündeki PNG'lerini gömülü tek sayfadır, ölçekli baskı için değildir.
Lejant, MPYY 1.1.7 sunum grubu görünürse onun ağacıyla kurulur; mpyy_lejanti=True ise grup önce kurulur.

Düzen: harita (ölçek tam olarak 1/olcek; semboller 1/5000'e göre map unit ile tasarlandığı için),
haritadaki nesnelere süzülmüş lejant, kuzey oku, metre çizgi ölçeği ve künye. Yatay kağıtta lejant
ve künye sağdaki şeritte, dikey kağıtta alttaki şerittedir.

Saf kısım (kağıt boyutu, harita alanı, ızgara adları) QGIS çizimi gerektirmez.
"""
from __future__ import annotations

import base64
import datetime
import html
import math
import os
import re
import shutil
import tempfile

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
    QgsLayoutItemPolygon,
    QgsLayoutItemScaleBar,
    QgsLayoutItemShape,
    QgsLayoutMeasurement,
    QgsLayoutObject,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsLegendStyle,
    QgsPrintLayout,
    QgsProject,
    QgsProperty,
    QgsRectangle,
    QgsTextFormat,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QPointF, Qt
from qgis.PyQt.QtGui import QFont, QPolygonF

# ISO kağıt boyutları, dikey (genişlik, yükseklik) mm
KAGITLAR = {"A0": (841.0, 1189.0), "A1": (594.0, 841.0), "A2": (420.0, 594.0), "A3": (297.0, 420.0)}
# Lejant ve künye şeridinin eni (yatayda) ya da yüksekliği (dikeyde), mm
SERIT_MM = {"A0": 170.0, "A1": 140.0, "A2": 110.0, "A3": 85.0}
# Yazı boyutu çarpanı: küçük kağıtta yazılar da küçülür
YAZI_CARPANI = {"A0": 1.2, "A1": 1.0, "A2": 0.85, "A3": 0.75}
PAY_MM = 10.0   # kağıt kenarından boşluk
OZEL = "OZEL"   # özel boy: alan tek sayfaya sığar
OZEL_HARITA_PAY_MM = 10.0   # özel boyda sınır kutusu ile harita çerçevesi arası
OZEL_EN_KISA_MM = 420.0     # özel boyda şeride (lejant, künye) yer kalsın diye en kısa kenar
PDF_EN_BUYUK_MM = 5080.0    # PDF sayfasının bir kenarı en çok 200 inç
RULO_MM = (914.0, 1067.0)   # yaygın plotter rulo genişlikleri
BICIMLER = ("pdf", "png", "jpg", "tif", "svg", "html")
RASTER_DPI = 300
HTML_DPI = 120              # HTML'e gömülen görüntüler ekran için
RASTER_EN_COK_PIKSEL = 150_000_000   # bir sayfa en çok ~150 MP (A0 300 dpi sığar); büyük özel boyda DPI düşer
ARA_MM = 5.0    # harita ile şerit arası
KUZEY_OKU = "arrows/NorthArrow_02.svg"
TUR = "mpyy_tur"
PLAN_SINIRI = "PlanSiniri"
# Çıktıda varsayılan kapalı türler: ada kenarı yalnız geometri bölmesi içindir (MPYY'de sembolü yok), yol aksı
# çizim yardımcısıdır. Yol genişlik sembolü basılır (ayrı kural).
CIKTIDA_GIZLI_TURLER = ("AdaKenari", "Yolorta")


# ---------------------------------------------------------------------------
# Kağıt ve ızgara (saf)
# ---------------------------------------------------------------------------
def _ozel_mi(kagit) -> bool:
    return isinstance(kagit, (tuple, list))


def _kagit_anahtari(kagit) -> str:
    """Şerit ve yazı boyu için kağıt adı; özel boy A0 gibi yazılır."""
    return "A0" if _ozel_mi(kagit) else str(kagit).strip().upper()


def kagit_boyutu(kagit, yatay: bool = True) -> tuple:
    """(genişlik, yükseklik) mm. kagit (g, y) ise özel boydur, olduğu gibi döner. Bilinmeyen kağıtta ValueError."""
    if _ozel_mi(kagit):
        return float(kagit[0]), float(kagit[1])
    k = str(kagit or "").strip().upper()
    if k not in KAGITLAR:
        raise ValueError(f"Bilinmeyen kağıt boyutu: {kagit!r}. Geçerli boyutlar: {', '.join(KAGITLAR)}")
    g, y = KAGITLAR[k]
    return (y, g) if yatay else (g, y)


def _yerlesim(kagit: str, yatay: bool, pay_mm: float = PAY_MM) -> dict:
    """Haritanın ve şeridin kağıttaki yeri (mm): {'kagit': (g, y), 'harita': (x, y, g, y), 'serit': (...)}"""
    g, y = kagit_boyutu(kagit, yatay)
    s = SERIT_MM[_kagit_anahtari(kagit)]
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


def ozel_kagit(alan: QgsGeometry, olcek=5000, pay_mm: float = PAY_MM) -> tuple:
    """Alanın tamamını 1/olcek'te tek sayfaya sığdıran özel kağıt: ((genişlik, yükseklik) mm, yatay).

    Harita çerçevesi sınır kutusu + her yanda OZEL_HARITA_PAY_MM; alan enine genişse sayfa yataydır ve şerit
    sağa, değilse dikeydir ve şerit alta eklenir. Kenarlar 10 mm'ye yuvarlanır. PDF sınırını (200 inç) aşarsa
    ValueError: o zaman paftalı çıktı alınmalı.
    """
    if not olcek or olcek <= 0:
        raise ValueError(f"Geçersiz ölçek: {olcek}")
    if alan is None or alan.isEmpty():
        raise ValueError("Pafta alanı boş")
    kutu = alan.boundingBox()
    hg = kutu.width() * 1000.0 / olcek + 2 * OZEL_HARITA_PAY_MM
    hy = kutu.height() * 1000.0 / olcek + 2 * OZEL_HARITA_PAY_MM
    yatay = hg >= hy
    s = SERIT_MM["A0"]
    if yatay:
        g, y = hg + 2 * pay_mm + s + ARA_MM, max(hy + 2 * pay_mm, OZEL_EN_KISA_MM)
    else:
        g, y = max(hg + 2 * pay_mm, OZEL_EN_KISA_MM), hy + 2 * pay_mm + s + ARA_MM
    g, y = math.ceil(g / 10.0 - 1e-9) * 10.0, math.ceil(y / 10.0 - 1e-9) * 10.0
    if max(g, y) > PDF_EN_BUYUK_MM:
        raise ValueError(f"Alan 1/{olcek:g} ölçekte tek sayfaya sığmıyor: {g:.0f} x {y:.0f} mm gerekir, PDF sayfası "
                         f"en çok {PDF_EN_BUYUK_MM:.0f} mm. A0/A1 seçip paftalı çıktı alın.")
    return (g, y), yatay


def rulo_uyarisi(boyut: tuple) -> str:
    """Özel boyun kısa kenarı yaygın plotter rulolarından genişse uyarı metni; sığıyorsa boş."""
    kisa = min(boyut)
    if kisa <= RULO_MM[0]:
        return ""
    if kisa <= RULO_MM[1]:
        return f"Kısa kenar {kisa:.0f} mm: 914 mm ruloya sığmaz, 1067 mm rulo gerekir."
    return (f"Kısa kenar {kisa:.0f} mm: yaygın plotter rulolarından (914/1067 mm) geniş; basılamıyorsa "
            f"A0 seçip paftalı çıktı alın.")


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


def _lejant(duzen, harita, katmanlar, x, y, g, h, carpan, sutun=1, gizli: dict | None = None):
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
    _gizlileri_cikar(leg.model(), kok, gizli or {})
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


def _gizlileri_cikar(model, kok, gizli: dict) -> None:
    """Çıktıda kapatılan kuralların (ciktida_gizle) lejant satırlarını çıkarır. Satır sırası katmanın lejant
    düğümlerinin sırasıdır: kural tabanlı stilde legendSymbolItems."""
    from qgis.core import QgsMapLayerLegendUtils
    for dugum in kok.findLayers():
        anahtarlar = gizli.get(dugum.layerId())
        lyr = dugum.layer()
        if not anahtarlar or lyr is None or lyr.renderer() is None:
            continue
        hepsi = [o.ruleKey() for o in lyr.renderer().legendSymbolItems()]
        kalan = [i for i, k in enumerate(hepsi) if k not in anahtarlar]
        if kalan:
            QgsMapLayerLegendUtils.setLegendNodeOrder(dugum, kalan)
            model.refreshLayerLegend(dugum)
            continue
        ust = dugum.parent()  # bütün satırları kapalı (ör. sunumda ADA KENARI katmanı): başlığı da kalmasın
        ust.removeChildNode(dugum)
        while ust is not kok and ust is not None and not ust.children():
            bos, ust = ust, ust.parent()
            ust.removeChildNode(bos)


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


def _pafta_anahtari(duzen, alan, hucreler, secili, x, y, g, h, carpan):
    """Çok paftalı çıktıda pafta anahtarı: bütün paftaların ızgarası, plan sınırı ve bu paftanın yeri (dolu)."""
    _etiket(duzen, "pafta_anahtari_baslik", "PAFTA ANAHTARI", x, y, g, 5 * carpan, 8 * carpan, True)
    y += 6 * carpan
    h -= 6 * carpan
    kutu = QgsRectangle(hucreler[0])
    for hc in hucreler[1:]:
        kutu.combineExtentWith(hc)
    f = min(g / kutu.width(), h / kutu.height())
    x0 = x + (g - kutu.width() * f) / 2.0
    y0 = y + (h - kutu.height() * f) / 2.0

    def yere(px, py):
        return QPointF(x0 + (px - kutu.xMinimum()) * f, y0 + (kutu.yMaximum() - py) * f)

    for hc in hucreler:
        sec = hc.ad == getattr(secili, "ad", None)
        sol_ust = yere(hc.xMinimum(), hc.yMaximum())
        sekil = _cerceve(duzen, f"pafta_anahtari_{hc.ad}", sol_ust.x(), sol_ust.y(), hc.width() * f,
                         hc.height() * f, 0.2)
        if sec:
            sekil.setSymbol(QgsFillSymbol.createSimple({"color": "190,190,190,255", "outline_color": "0,0,0",
                                                        "outline_width": "0.4", "outline_width_unit": "MM"}))
        _etiket(duzen, f"pafta_anahtari_ad_{hc.ad}", hc.ad, sol_ust.x(), sol_ust.y(), hc.width() * f,
                hc.height() * f, 6 * carpan, sec, Qt.AlignmentFlag.AlignHCenter)
    if alan is None or alan.isEmpty():
        return
    sade = alan.simplify(max(kutu.width(), kutu.height()) / 300.0)
    if sade is None or sade.isEmpty():
        sade = alan
    for i, parca in enumerate(sade.constParts()):
        halka = parca.exteriorRing() if hasattr(parca, "exteriorRing") else None
        if halka is None:
            continue
        cokgen = QgsLayoutItemPolygon(QPolygonF([yere(n.x(), n.y()) for n in halka.points()]), duzen)
        cokgen.setId(f"pafta_anahtari_sinir_{i}")
        cokgen.setSymbol(QgsFillSymbol.createSimple({"color": "255,255,255,0", "outline_color": "200,0,0",
                                                     "outline_width": "0.3", "outline_width_unit": "MM"}))
        duzen.addLayoutItem(cokgen)


def olcek_ozelligi():
    """Harita ölçeğinin veri tanımlı özelliği."""
    return getattr(QgsLayoutObject, "DataDefinedProperty", QgsLayoutObject).MapScale


def olcegi_kilitle(harita: QgsLayoutItemMap, olcek) -> None:
    """Harita ölçeğini veri tanımlı olarak 1/olcek'e sabitler: düzen elle düzenlenirken çerçeve büyütülür,
    içerik kaydırılır, sayfa değişir, ölçek değişmez (Öğe Özellikleri'nde ölçek kutusu kilitli görünür)."""
    harita.dataDefinedProperties().setProperty(olcek_ozelligi(), QgsProperty.fromValue(float(olcek)))
    harita.refreshDataDefinedProperty(olcek_ozelligi())


def _ciktida_gizli_mi(suzgec: str, etiket: str, turler) -> bool:
    from .yol_genislik_sembolu import SEMBOL_ETIKETI
    return not etiket.startswith(SEMBOL_ETIKETI) and any(f"\"{TUR}\" = '{t}'" in suzgec for t in turler)


def ciktida_gizle(harita: QgsLayoutItemMap, katmanlar, turler=CIKTIDA_GIZLI_TURLER) -> dict:
    """Pafta haritasında ``turler``in çizim kurallarını kapatır (katman stili geçersiz kılması): plan
    stili, katman ağacı ve ekran değişmez; haritaya bağlı lejant da onları göstermez. Yol genişlik sembolü
    Yolorta'da olsa da ayrı kuraldır, basılır. Sunum (MPYY lejantı) katmanlarında da çalışır: düzleştirilmiş
    kuralların süzgeci türü taşır. Dönüş: {katman kimliği: kapatılan kural anahtarları (alt kurallar dahil)};
    lejantın haritaya göre süzgeci kapalı kuralları ayıklamadığı için _lejant onları bununla çıkarır."""
    from qgis.core import QgsMapLayerStyle, QgsRuleBasedRenderer
    from qgis.PyQt.QtXml import QDomDocument
    gecersiz = dict(harita.layerStyleOverrides())
    gizli = {}
    for lyr in katmanlar:
        if not isinstance(lyr, QgsVectorLayer) or not isinstance(lyr.renderer(), QgsRuleBasedRenderer):
            continue
        stil = QgsMapLayerStyle()
        stil.readFromLayer(lyr)
        doc = QDomDocument()
        if not doc.setContent(stil.xmlData()):
            continue
        cizim = doc.elementsByTagName("renderer-v2")
        if cizim.isEmpty():
            continue
        kurallar = cizim.at(0).toElement().elementsByTagName("rule")  # etiket kuralları dışarıda kalır
        anahtarlar = set()
        for i in range(kurallar.count()):
            e = kurallar.at(i).toElement()
            if _ciktida_gizli_mi(e.attribute("filter"), e.attribute("label"), turler):
                e.setAttribute("checkstate", "0")
                altlar = e.elementsByTagName("rule")
                anahtarlar.add(e.attribute("key"))
                anahtarlar.update(altlar.at(j).toElement().attribute("key") for j in range(altlar.count()))
        if anahtarlar:
            gecersiz[lyr.id()] = doc.toString()
            gizli[lyr.id()] = anahtarlar
    if gizli:
        harita.setKeepLayerStyles(True)
        harita.setLayerStyleOverrides(gecersiz)
    return gizli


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
                 ad="Pafta", pay_mm=PAY_MM, anahtar: list | None = None, alan: QgsGeometry | None = None,
                 kenar_aks=False) -> QgsPrintLayout:
    """Tek paftanın yazdırma düzeni. Harita kapsama ortalanır, ölçeği 1/olcek'e kilitlidir.

    kagit: "A0".."A3" ya da özel boy (genişlik, yükseklik) mm. anahtar: bütün paftalar (birden çoksa şeritte
    pafta anahtarı çizilir); alan: anahtardaki plan sınırı. kenar_aks: ada kenarları ve yol aksları da basılır
    (varsayılan kapalı, ciktida_gizle).
    """
    project = project or QgsProject.instance()
    yer = _yerlesim(kagit, yatay, pay_mm)
    carpan = YAZI_CARPANI[_kagit_anahtari(kagit)]
    anahtar = anahtar if anahtar and len(anahtar) > 1 else None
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
    gizli = {} if kenar_aks else ciktida_gizle(harita, katmanlar)
    merkez = kapsam.center()
    yg, yy = hg * olcek / 2000.0, hh * olcek / 2000.0
    harita.setExtent(QgsRectangle(merkez.x() - yg, merkez.y() - yy, merkez.x() + yg, merkez.y() + yy))
    harita.setScale(olcek)
    olcegi_kilitle(harita, olcek)
    duzen.setReferenceMap(harita)  # raster çıktının dünya dosyası bu haritaya göre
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
        if anahtar:
            ah = min(sg * 0.75, 70.0 * carpan)
            _pafta_anahtari(duzen, alan, anahtar, kapsam, sx, ly, sg, ah, carpan)
            ly += ah + 4
        _lejant(duzen, harita, katmanlar, sx, ly, sg, sy + sh - kunye_h - 3 - ly, carpan, gizli=gizli)
        _kunye(duzen, _kunye_degerleri(project, kunye, olcek, kapsam), sx, sy + sh - kunye_h, sg, kunye_h, carpan)
    else:
        # Şerit yatay: solda lejant, ortada kuzey oku ve çizgi ölçeği, sağda künye
        lg = sg * 0.5
        og = sg * 0.18
        kg = sg - lg - og - 6
        _lejant(duzen, harita, katmanlar, sx, sy, lg, sh, carpan, sutun=2, gizli=gizli)
        ox = sx + lg + 3
        _kuzey_oku(duzen, harita, ox + (og - min(ok, og)) / 2, sy, min(ok, og), min(ok, og), carpan)
        _olcek_cubugu(duzen, harita, olcek, ox, sy + min(ok, og) + 3, og, 12 * carpan, carpan)
        ay = sy + min(ok, og) + 3 + 14 * carpan + 3
        if anahtar and sy + sh - ay > 20:
            _pafta_anahtari(duzen, alan, anahtar, kapsam, ox, ay, og, sy + sh - ay, carpan)
        _kunye(duzen, _kunye_degerleri(project, kunye, olcek, kapsam), sx + sg - kg, sy, kg, sh, carpan)
    return duzen


def harita_ogesi(duzen) -> QgsLayoutItemMap | None:
    return next((i for i in duzen.items() if isinstance(i, QgsLayoutItemMap)), None)


def lejant_ogesi(duzen) -> QgsLayoutItemLegend | None:
    return next((i for i in duzen.items() if isinstance(i, QgsLayoutItemLegend)), None)


# ---------------------------------------------------------------------------
# Dışa aktarma: PDF, PNG/JPG/TIFF, SVG, HTML
# ---------------------------------------------------------------------------
def pdf_yaz(duzen, yol) -> str:
    """Düzeni PDF'e yazar; yolu döndürür. Yazılamazsa ValueError."""
    yol = _hazirla(duzen, yol, "PDF")
    ayar = QgsLayoutExporter.PdfExportSettings()
    ayar.rasterizeWholeImage = False
    disa = QgsLayoutExporter(duzen)
    _sonuc_denetle(disa, disa.exportToPdf(yol, ayar), yol, "PDF")
    return yol


def raster_dpi(kagit_mm: tuple, dpi=RASTER_DPI) -> int:
    """Raster çıktının DPI'ı: istenen DPI, sayfa RASTER_EN_COK_PIKSEL'i aşarsa ona inecek kadar düşürülür."""
    inc2 = (kagit_mm[0] / 25.4) * (kagit_mm[1] / 25.4)
    return max(30, min(int(dpi), int(math.sqrt(RASTER_EN_COK_PIKSEL / inc2))))


def _hazirla(duzen, yol, tur) -> str:
    yol = str(yol)
    klasor = os.path.dirname(os.path.abspath(yol))
    try:
        os.makedirs(klasor, exist_ok=True)
    except OSError as e:
        raise ValueError(f"{tur} klasörü oluşturulamadı ({klasor}): {e}") from e
    leg = lejant_ogesi(duzen)
    if leg is not None:
        leg.updateFilterByMap(False)
    return yol


def _sonuc_denetle(disa, sonuc, yol, tur):
    if sonuc != QgsLayoutExporter.ExportResult.Success or not os.path.isfile(yol):
        neden = disa.errorMessage() if hasattr(disa, "errorMessage") else ""
        raise ValueError(f"{tur} yazılamadı ({yol}): dışa aktarma sonucu {int(sonuc)}" + (f", {neden}" if neden else ""))


def goruntu_yaz(duzen, yol, dpi=RASTER_DPI) -> str:
    """Düzeni PNG/JPG/TIFF'e yazar (biçim uzantıdan); dünya dosyası (.pgw/.jgw/.tfw) yanına yazılır, harita
    koordinatlı açılır. Yazılamazsa ValueError."""
    yol = _hazirla(duzen, yol, "Görüntü")
    ayar = QgsLayoutExporter.ImageExportSettings()
    ayar.dpi = float(dpi)
    ayar.generateWorldFile = True
    # Koordinat ve üst veri yalnız GeoTIFF'e gömülür; GDAL PNG/JPEG'i güncelleyemez (dünya dosyası yeter).
    tiff = os.path.splitext(yol)[1].lower() in (".tif", ".tiff")
    ayar.appendGeoreference = tiff
    ayar.exportMetadata = tiff
    disa = QgsLayoutExporter(duzen)
    _sonuc_denetle(disa, disa.exportToImage(yol, ayar), yol, "Görüntü")
    return yol


def svg_yaz(duzen, yol) -> str:
    """Düzeni SVG'ye yazar (vektör). Yazılamazsa ValueError."""
    yol = _hazirla(duzen, yol, "SVG")
    ayar = QgsLayoutExporter.SvgExportSettings()
    ayar.forceVectorOutput = True
    disa = QgsLayoutExporter(duzen)
    _sonuc_denetle(disa, disa.exportToSvg(yol, ayar), yol, "SVG")
    return yol


def html_yaz(project, goruntuler: list, yol, olcek, kagit_mm: tuple) -> str:
    """Pafta görüntülerini (PNG) gömülü tek HTML: plan adı, ölçek, tarih, her pafta bir şekil. Tarayıcıda açılır,
    paylaşılır; ölçekli baskı için PDF kullanılır."""
    plan = html.escape(_plan_adi(project))
    tarih = datetime.date.today().strftime("%d.%m.%Y")
    olcek_y = f"1/{olcek:,}".replace(",", ".")
    sekiller = []
    for ad, png in goruntuler:
        with open(png, "rb") as f:
            veri = base64.b64encode(f.read()).decode("ascii")
        sekiller.append(f'<figure><img src="data:image/png;base64,{veri}" alt="Pafta {html.escape(ad)}">'
                        f"<figcaption>Pafta {html.escape(ad)}</figcaption></figure>")
    metin = f"""<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{plan} - {olcek_y} paftalar</title>
<style>
body {{ margin: 0; padding: 16px; background: #f4f4f2; color: #1d1d1b; font-family: system-ui, sans-serif; }}
header {{ max-width: 1400px; margin: 0 auto 16px; }}
h1 {{ font-size: 1.4rem; margin: 0 0 4px; }}
p {{ margin: 2px 0; color: #555; }}
figure {{ max-width: 1400px; margin: 0 auto 24px; background: #fff; padding: 8px; border: 1px solid #ccc; }}
img {{ width: 100%; height: auto; display: block; }}
figcaption {{ padding-top: 6px; font-weight: 600; }}
</style></head><body>
<header><h1>{plan}</h1>
<p>{olcek_y} Nazım İmar Planı · {len(goruntuler)} pafta · sayfa {kagit_mm[0]:.0f} x {kagit_mm[1]:.0f} mm · {tarih}</p>
<p>Bu sayfa ekranda görüntüleme içindir; ölçekli baskı için PDF çıktısını kullanın.</p></header>
{chr(10).join(sekiller)}
</body></html>
"""
    yol = str(yol)
    os.makedirs(os.path.dirname(os.path.abspath(yol)), exist_ok=True)
    with open(yol, "w", encoding="utf-8") as f:
        f.write(metin)
    return yol


def _dosya_adi(metin: str) -> str:
    return re.sub(r"[^\w.-]+", "_", metin, flags=re.UNICODE).strip("_") or "pafta"


def mpyy_lejantini_hazirla(project=None) -> bool:
    """Pafta MPYY 1.1.7 lejantıyla basılsın diye sunum grubunu planın kaydedilmiş haliyle kurar; varsa yeniden
    kurar (plan değiştiyse lejant güncel olur; grup görünür). Resmî şemada (birleşik katman yok) False döner.
    Kaydedilmemiş düzenlemede ValueError."""
    from .mpyy_lejant import SINIF_SIRASI, mpyy_lejanti_olustur
    from .nip_birlesik import birlesik_katman
    project = project or QgsProject.instance()
    if not any(birlesik_katman(s, project) is not None for s in SINIF_SIRASI):
        return False
    mpyy_lejanti_olustur(project)
    return True


def paftalari_disa_aktar(project, klasor, olcek=5000, kagit="A1", yatay=True, kunye=None, yoneticiye_ekle=True,
                         ad="Pafta", pay_mm=PAY_MM, bicim="pdf", dpi=RASTER_DPI, mpyy_lejanti=False,
                         kenar_aks=False) -> dict:
    """Pafta alanını paftalara böler, her paftayı seçilen biçimde yazar.

    kagit="OZEL": alanın tamamı özel boyda tek sayfadır (ozel_kagit). bicim: pdf, png, jpg, tif, svg ya da html
    (paftaların PNG'leri gömülü tek sayfa). mpyy_lejanti: önce MPYY lejantı kurulur (mpyy_lejantini_hazirla).
    yoneticiye_ekle: düzenler projenin düzen yöneticisine de eklenir (aynı adlı düzen değiştirilir).
    kenar_aks: ada kenarları ve yol aksları da basılır (varsayılan kapalı).
    Dönüş: {"yollar": [...], "kagit": (g, y) mm, "dpi": raster DPI ya da None, "mpyy": lejant kuruldu mu}.
    """
    bicim = str(bicim or "pdf").strip().lower().lstrip(".")
    bicim = {"jpeg": "jpg", "tiff": "tif"}.get(bicim, bicim)
    if bicim not in BICIMLER:
        raise ValueError(f"Bilinmeyen çıktı biçimi: {bicim!r}. Geçerli biçimler: {', '.join(BICIMLER)}")
    project = project or QgsProject.instance()
    mpyy = mpyy_lejantini_hazirla(project) if mpyy_lejanti else False
    alan = pafta_alani(project)
    if str(kagit).strip().upper() == OZEL:
        kagit, yatay = ozel_kagit(alan, olcek, pay_mm)
        hucreler = [Pafta(alan.boundingBox(), "1")]
    else:
        hucreler = paftalar(alan, olcek, kagit, yatay, pay_mm)
    kagit_mm = kagit_boyutu(kagit, yatay)
    etkin_dpi = raster_dpi(kagit_mm, HTML_DPI if bicim == "html" else dpi) if bicim in ("png", "jpg", "tif",
                                                                                       "html") else None
    os.makedirs(klasor, exist_ok=True)
    yollar, gomulecek = [], []
    gecici = tempfile.mkdtemp(prefix="pafta-html-") if bicim == "html" else None
    try:
        for p in hucreler:
            bilgi = dict(kunye or {})
            bilgi.setdefault("pafta", p.ad if len(hucreler) == 1 else f"{p.ad} ({len(hucreler)} paftadan)")
            duzen_adi = f"{ad} {p.ad}"
            duzen = pafta_duzeni(project, p, olcek, kagit, yatay, bilgi, duzen_adi, pay_mm, anahtar=hucreler,
                                 alan=alan, kenar_aks=kenar_aks)
            dosya = _dosya_adi(duzen_adi)
            if bicim == "pdf":
                yollar.append(pdf_yaz(duzen, os.path.join(klasor, f"{dosya}.pdf")))
            elif bicim == "svg":
                yollar.append(svg_yaz(duzen, os.path.join(klasor, f"{dosya}.svg")))
            elif bicim == "html":
                gomulecek.append((p.ad, goruntu_yaz(duzen, os.path.join(gecici, f"{dosya}.png"), etkin_dpi)))
            else:
                yollar.append(goruntu_yaz(duzen, os.path.join(klasor, f"{dosya}.{bicim}"), etkin_dpi))
            if yoneticiye_ekle:
                _yoneticiye_ekle(project, duzen)
        if bicim == "html":
            yollar.append(html_yaz(project, gomulecek, os.path.join(klasor, f"{_dosya_adi(ad)}.html"), olcek,
                                   kagit_mm))
    finally:
        if gecici:
            shutil.rmtree(gecici, ignore_errors=True)
    return {"yollar": yollar, "kagit": kagit_mm, "dpi": etkin_dpi, "mpyy": mpyy}


def paftalari_yaz(project, klasor, olcek=5000, kagit="A1", yatay=True, kunye=None, yoneticiye_ekle=True,
                  ad="Pafta", pay_mm=PAY_MM, bicim="pdf", dpi=RASTER_DPI, mpyy_lejanti=False, kenar_aks=False) -> list:
    """paftalari_disa_aktar'ın yalnız yazılan dosya yollarını döndüren kısa yolu (varsayılan PDF)."""
    return paftalari_disa_aktar(project, klasor, olcek, kagit, yatay, kunye, yoneticiye_ekle, ad, pay_mm, bicim,
                                dpi, mpyy_lejanti, kenar_aks)["yollar"]


def _yoneticiye_ekle(project, duzen) -> None:
    """Düzeni düzen yöneticisine ekler; aynı adlı düzen değiştirilir."""
    yonetici = project.layoutManager()
    eski = yonetici.layoutByName(duzen.name())
    if eski is not None:
        yonetici.removeLayout(eski)
    yonetici.addLayout(duzen)


def elle_duzen(project=None, olcek=5000, kagit="A1", yatay=True, kunye=None, ad="Pafta (elle)",
               pay_mm=PAY_MM, mpyy_lejanti=False, kenar_aks=False) -> QgsPrintLayout:
    """Elle ayarlanacak tek düzen: harita bütün alanın ortasında, ölçek 1/olcek'e kilitli; düzen yöneticisine
    eklenir (aynı adlı değiştirilir). Kullanıcı Düzen Tasarımcısı'nda sayfa boyunu, harita çerçevesini ve
    içeriğin yerini değiştirir, PNG/JPG/TIFF/SVG/PDF'i oradan alır; ölçek değişmez. Özel boyda sayfa alanı
    baştan sığdırır. mpyy_lejanti: önce MPYY lejantı kurulur. kenar_aks: ada kenarları ve yol aksları da
    basılır (varsayılan kapalı; tasarımcıda haritanın "Katman stillerini kilitle"si kaldırılınca da görünür)."""
    project = project or QgsProject.instance()
    if mpyy_lejanti:
        mpyy_lejantini_hazirla(project)
    alan = pafta_alani(project)
    if str(kagit).strip().upper() == OZEL:
        kagit, yatay = ozel_kagit(alan, olcek, pay_mm)
    bilgi = dict(kunye or {})
    bilgi.setdefault("pafta", "1")
    duzen = pafta_duzeni(project, Pafta(alan.boundingBox(), "1"), olcek, kagit, yatay, bilgi, ad, pay_mm,
                         kenar_aks=kenar_aks)
    _yoneticiye_ekle(project, duzen)
    return duzen
