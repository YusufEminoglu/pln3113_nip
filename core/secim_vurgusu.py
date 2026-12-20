# -*- coding: utf-8 -*-
"""Seçim vurgusu: e-Plan stilli plan alanlarında seçili nesne QGIS'in klasik sarısıyla görünür.

e-Plan SLD'lerinin taramaları opak resim dolgusudur (RasterFill). QGIS seçim rengini resim dolgusunun
altına boyar, opak resim üstüne çizilir: seçili ada sarı görünmüyordu (yalnız düz dolgulu türler, ör.
"fonksiyonu seçilmemiş" ada sararıyordu). QGIS 3.34'ten beri katman seçili nesneler için kendi sembolünü
taşıyabilir (Qgis.SelectionRenderingMode.CustomSymbol). Tam stilinde resim dolgusu olan alan katmanına
(birleşik şemanın alan katmanı, resmî şemanın taramalı alan katmanları) klasik görünüm kurulur: projenin
seçim renginde düz dolgu ve ince koyu kenar. Birleşik alan katmanında yalnız sınır çizgisi ve işaretleriyle
çizilen türler (plan onama sınırı, idari ve koruma sınırları) dolgusuz, seçim renginde kalın kenarla seçilir:
dolgu, sınırın altındaki adaları seçiliymiş gibi örterdi.

Seçim sembolü yalnız seçili nesneyi çizer: seçimsiz çizim, lejant, pafta ve e-Plan aktarımı değişmez
(çalışma alanı GeoPackage'ına kaydedilen stile girmez). Çizgi ve nokta katmanlarının sembolleri (yalın
çizgi, işaret, yazı tipi, resim işareti) seçim rengini zaten alır; onlara sembol kurulmaz. Hızlı çizim yalnız
renderer'ı değiştirir: katmanın seçim sembolü sade görünümde de geçerlidir. QGIS 3.34'ten eski sürümlerde
sembol kurulmaz.

Bileşik çizimde üstte çizilen dolgulu alanların örttüğü seçimler (resmî şemada ada kenarı, yol aksı ve nokta;
birleşik alan katmanında taramalı statünün ya da kavşak adasının altındaki nesne) tuval çizildikten sonra en
üste yeniden çizilir (SecimVurgusu kancası, tuvalin renderComplete'i).
"""
from __future__ import annotations

import contextlib
import zlib
from functools import lru_cache

from qgis.core import Qgis, QgsMapSettings, QgsProject, QgsRenderContext, QgsVectorLayer
from qgis.PyQt.QtCore import QObject, Qt
from qgis.PyQt.QtGui import QColor

from .guvenli_dizin import dizine_ekle

OZELLIK = "pln3113/secim_vurgusu"  # kurulan sembolün imzası: "seçim rengi|sınır türleri"
VARSAYILAN_RENK = QColor(255, 255, 0)  # QGIS'in öntanımlı seçim rengi
KENAR_RENGI = "35,35,35,255"
KENAR_MM = 0.26
SINIR_MM = 0.8  # yalnız sınırla çizilen türün seçim kenarı
TUR = "mpyy_tur"
RESIM_DOLGUSU = "RasterFill"
# Alanı boyayan sembol katmanları (yalın dolgu ayrıca: fırçası ve rengi olmalı).
_DOLGULAR = {RESIM_DOLGUSU, "SVGFill", "LinePatternFill", "PointPatternFill", "GradientFill", "ShapeburstFill",
             "RandomMarkerFill"}


def destekleniyor() -> bool:
    """Katman başına seçim sembolü var mı (QGIS 3.34+)."""
    return hasattr(Qgis, "SelectionRenderingMode") and hasattr(QgsVectorLayer, "selectionProperties")


def secim_rengi(project=None) -> QColor:
    """Projenin seçim rengi; yoksa QGIS'in öntanımlı sarısı."""
    project = project or QgsProject.instance()
    renk = project.selectionColor() if hasattr(project, "selectionColor") else QColor()
    return QColor(renk) if renk.isValid() else QColor(VARSAYILAN_RENK)


# ---------------------------------------------------------------------------
# Semboller
# ---------------------------------------------------------------------------
def _sembol_katmanlari(semboller):
    """Sembollerin açık sembol katmanları, alt semboller dahil (geometri üreteci, merkez dolgusu, işaret çizgisi)."""
    yigin = [s for s in semboller if s is not None]
    while yigin:
        sembol = yigin.pop()
        for i in range(sembol.symbolLayerCount()):
            katman = sembol.symbolLayer(i)
            if not katman.enabled():
                continue
            yield katman
            if katman.subSymbol() is not None:
                yigin.append(katman.subSymbol())


def _dolgulu(semboller) -> bool:
    """Semboller alanı boyar mı; boyamıyorsa yalnız sınır çizgisi ve işaretleri çizer."""
    for katman in _sembol_katmanlari(semboller):
        tur = katman.layerType()
        if tur in _DOLGULAR or (tur == "SimpleFill" and katman.brushStyle() != Qt.BrushStyle.NoBrush
                                and katman.color().alpha() > 0):
            return True
    return False


def _resim_dolgulu(renderer) -> bool:
    """Stilde opak resim dolgusu (e-Plan taraması) var mı: varsa seçim rengi onun altında kalır."""
    if renderer is None:
        return False
    return any(k.layerType() == RESIM_DOLGUSU or (k.layerType() == "SVGFill"  # vektöre çevrilmiş tarama da opak
                                                  and str(k.svgFilePath()).startswith("base64:"))
               for k in _sembol_katmanlari(renderer.symbols(QgsRenderContext())))


@lru_cache(maxsize=1)
def _tam_alan_resim_dolgulu() -> bool:
    """Birleşik alan katmanının tam stilinde opak resim dolgusu var mı (oturum boyunca sabit)."""
    from .nip_birlesik import tam_renderer
    return _resim_dolgulu(tam_renderer("alan"))


@lru_cache(maxsize=None)
def sinir_turleri() -> tuple:
    """Birleşik alan katmanında dolgusuz, yalnız sınır çizgisi ve işaretleriyle çizilen türler (tam stilden)."""
    from .nip_birlesik import SECILMEMIS_SUZGEC, tam_renderer
    turler = []
    for kural in tam_renderer("alan").rootRule().children():
        suzgec = kural.filterExpression()
        if suzgec == SECILMEMIS_SUZGEC or "'" not in suzgec:
            continue
        semboller = [k.symbol() for k in [kural] + kural.descendants() if k.symbol() is not None]
        if semboller and not _dolgulu(semboller):
            turler.append(suzgec.split("'")[1])
    return tuple(sorted(turler))


@lru_cache(maxsize=1)
def _sinir_turleri_kumesi() -> frozenset:
    return frozenset(sinir_turleri())


_SINIF_OZELLIGI = None
_MPYY_TUR_OZELLIGI = None


def _ozellik_adlari() -> tuple[str, str]:
    global _SINIF_OZELLIGI, _MPYY_TUR_OZELLIGI
    if _SINIF_OZELLIGI is None:
        from .nip_birlesik import SINIF_PROPERTY
        from .nip_workspace import MPYY_TYPE_PROPERTY
        _SINIF_OZELLIGI = SINIF_PROPERTY
        _MPYY_TUR_OZELLIGI = MPYY_TYPE_PROPERTY
    return _SINIF_OZELLIGI, _MPYY_TUR_OZELLIGI


def secim_sembolu(renk: QColor, sinirlar=()):
    """Klasik seçim görünümü: seçim renginde düz dolgu, ince koyu kenar. ``sinirlar`` türleri dolgusuz,
    seçim renginde kalın kenarla çizilir."""
    from qgis.core import QgsFillSymbol, QgsProperty, QgsSimpleLineSymbolLayer, QgsSymbolLayer
    rgba = f"{renk.red()},{renk.green()},{renk.blue()},{renk.alpha()}"
    sembol = QgsFillSymbol.createSimple({"color": rgba, "style": "solid", "outline_color": KENAR_RENGI,
                                         "outline_style": "solid", "outline_width": str(KENAR_MM),
                                         "outline_width_unit": "MM"})
    if sinirlar:
        ifade = f"coalesce(\"{TUR}\", '') IN (" + ", ".join("'" + t.replace("'", "''") + "'" for t in sinirlar) + ")"
        acik = QgsSymbolLayer.Property.LayerEnabled
        sembol.symbolLayer(0).setDataDefinedProperty(acik, QgsProperty.fromExpression(f"NOT ({ifade})"))
        kenar = QgsSimpleLineSymbolLayer(QColor(renk), SINIR_MM)
        kenar.setDataDefinedProperty(acik, QgsProperty.fromExpression(ifade))
        sembol.appendSymbolLayer(kenar)
    return sembol


# ---------------------------------------------------------------------------
# Katman
# ---------------------------------------------------------------------------
def _birlesik_alan_mi(layer) -> bool:
    sinif_oz, _mpyy_oz = _ozellik_adlari()
    return layer.customProperty(sinif_oz) == "alan"


def _imza(renk: QColor, sinirlar) -> str:
    return f"{renk.rgba():08x}|{zlib.crc32(','.join(sinirlar).encode('utf-8')):08x}"


def _renderer_adresi(renderer) -> int:
    if renderer is None:
        return 0
    from qgis.PyQt import sip
    return int(sip.unwrapinstance(renderer))


def _gerekli(layer, resim_onbellek: dict | None = None) -> bool:
    """Katmanın tam stilinde resim dolgusu var mı. Birleşik alan katmanının stili yalnız çizilmiş türleri
    taşır (lejant daraltma): bütün türlerin tam stiline bakılır, sonradan çizilen taramalı tür de sararır."""
    if _birlesik_alan_mi(layer):
        return _tam_alan_resim_dolgulu()
    from .hizli_cizim import acik_mi
    if acik_mi(layer):
        return False  # sade görünümde tam stil bilinmez
    renderer = layer.renderer()
    if resim_onbellek is not None:
        anahtar = (layer.id(), _renderer_adresi(renderer))
        if anahtar not in resim_onbellek:
            resim_onbellek[anahtar] = _resim_dolgulu(renderer)
        return resim_onbellek[anahtar]
    return _resim_dolgulu(renderer)


def _bizim_mi(secim, imza) -> bool:
    """Katmandaki seçim sembolü bu modülün kurduğu mu (Katman Özellikleri'nde değiştirilmemiş)."""
    sembol = secim.selectionSymbol()
    if secim.selectionRenderingMode() != Qgis.SelectionRenderingMode.CustomSymbol or sembol is None:
        return False
    if sembol.symbolLayerCount() < 1 or sembol.symbolLayer(0).layerType() != "SimpleFill":
        return False
    return f"{sembol.symbolLayer(0).color().rgba():08x}" == str(imza).split("|")[0]


def vurgu_uygula(layer, project=None, resim_onbellek: dict | None = None) -> bool:
    """Plan alan katmanına klasik seçim görünümünü kurar; kuruluysa proje seçim rengine göre yeniler.

    Tekrar çağrılabilir: kurulu ve güncel sembole dokunulmaz. Kullanıcının Katman Özellikleri'nde seçtiği
    seçim görünümü korunur. Dönüş: katmanda bu modülün seçim sembolü var mı."""
    if not destekleniyor() or not isinstance(layer, QgsVectorLayer) or not layer.isValid():
        return False
    if layer.geometryType() != Qgis.GeometryType.Polygon:
        return False
    secim = layer.selectionProperties()
    imza = layer.customProperty(OZELLIK)
    if imza:
        if not _bizim_mi(secim, imza):
            return False
    elif secim.selectionRenderingMode() != Qgis.SelectionRenderingMode.Default or not _gerekli(layer, resim_onbellek):
        return False
    sinirlar = sinir_turleri() if _birlesik_alan_mi(layer) else ()
    renk = secim_rengi(project or layer.project())
    yeni = _imza(renk, sinirlar)
    if imza == yeni:
        return True
    secim.setSelectionSymbol(secim_sembolu(renk, sinirlar))
    secim.setSelectionRenderingMode(Qgis.SelectionRenderingMode.CustomSymbol)
    layer.setCustomProperty(OZELLIK, yeni)
    return True


def plan_alanlari(project=None) -> list:
    """Projedeki plan katmanları (birleşik alan katmanı, resmî şemanın MPYY türü işaretli katmanları)."""
    sinif_oz, mpyy_oz = _ozellik_adlari()
    project = project or QgsProject.instance()
    return [k for k in project.mapLayers().values() if isinstance(k, QgsVectorLayer)
            and (k.customProperty(sinif_oz) == "alan" or k.customProperty(mpyy_oz))]


def projeye_uygula(project=None, resim_onbellek: dict | None = None) -> int:
    """Projedeki plan alanlarına kurar ya da yeniler; seçim sembollü katman sayısı. Proje bu yüzden
    kaydedilmemiş sayılmaz (yalnız görünüm)."""
    if not destekleniyor():
        return 0
    from .hizli_cizim import _kirli_kalsin
    project = project or QgsProject.instance()
    alanlar = plan_alanlari(project)
    if not alanlar:
        return 0
    with _kirli_kalsin(project):
        return sum(1 for k in alanlar if vurgu_uygula(k, project, resim_onbellek))


# ---------------------------------------------------------------------------
# Bileşik çizim: üstte çizilen alanların örttüğü seçimler
# ---------------------------------------------------------------------------
# QGIS seçimi her katmanın kendi sırasında çizer. Resmî şemada çizgi ve nokta katmanları bütün alan
# katmanlarının altındadır: seçili ada kenarı ada ve platform dolgusunun altında kalır. Kural tabanlı stil
# nesneleri çizimin sonunda çizer, özel seçim sembolünü ise hemen: seçili nesne kendi katmanının öbür
# nesnelerinin altında kalır (birleşik alan katmanında taramalı statünün altındaki ada, kavşak adasının
# altındaki platform, adaların altındaki plan onama sınırı). Tuval çizildikten sonra örtülen seçimler en
# üste bir kez daha çizilir. Örtülmeyen seçime dokunulmaz: harita QGIS'in çizdiği gibi kalır.
EN_COK_NESNE = 300  # katman başına tek tek sınanan seçili nesne; daha çoğunda katmana dokunulmaz
_SECIMI_CIZ = getattr(getattr(Qgis, "MapSettingsFlag", QgsMapSettings), "DrawSelection", None)


def _alan_mi(katman) -> bool:
    from qgis.core import QgsWkbTypes
    return katman.geometryType() == QgsWkbTypes.GeometryType.PolygonGeometry


def _plan_katmani_mi(katman) -> bool:
    sinif_oz, mpyy_oz = _ozellik_adlari()
    return (isinstance(katman, QgsVectorLayer) and katman.isSpatial()
            and bool(katman.customProperty(sinif_oz) or katman.customProperty(mpyy_oz)))


def _ciziliyor(katman, ayar) -> bool:
    return katman.renderer() is not None and (not katman.hasScaleBasedVisibility()
                                              or katman.isInScaleRange(ayar.scale()))


def _katman_dolgulu_mu(katman, dolgulu_onbellek: dict | None = None) -> bool:
    renderer = katman.renderer()
    if renderer is None:
        return False
    if dolgulu_onbellek is not None:
        anahtar = (katman.id(), _renderer_adresi(renderer))
        if anahtar not in dolgulu_onbellek:
            dolgulu_onbellek[anahtar] = _dolgulu(renderer.symbols(QgsRenderContext()))
        return dolgulu_onbellek[anahtar]
    return _dolgulu(renderer.symbols(QgsRenderContext()))


def _statu_katmani_mi(katman) -> bool:
    """Resmî şemada statü katmanı mı (sit, plan onama sınırı, müdahale ve koruma sınırları ...)."""
    from .statu import statu_turu_mu
    return bool(statu_turu_mu(katman.customProperty(_ozellik_adlari()[1]))) and not _birlesik_alan_mi(katman)


def _ortuculer(katmanlar, kutu, ayar, hedef, dolgulu_onbellek: dict | None = None):
    """Kutudaki örtücü geometriler (``hedef`` katmanın KRS'sinde): dolgulu stilli plan alanlarının nesneleri;
    birleşik alan katmanında yalnız sınırla çizilen türler (plan onama sınırı gibi) örtmez. Hedef resmî şemada bir
    statü katmanıysa üstündeki statü katmanları sınırla çizilse de örter (statüler adaların üstünde, kendi
    aralarında üst üste: seçili sit alanı öbür statünün çizgileri altında kalmasın). [(katman, fid, geometri)]"""
    from qgis.core import QgsCoordinateTransform, QgsFeatureRequest
    out = []
    hedef_statu = _statu_katmani_mi(hedef)
    for katman in katmanlar:
        if not katman.featureCount():
            continue
        birlesik = _birlesik_alan_mi(katman)
        if not birlesik and not _katman_dolgulu_mu(katman, dolgulu_onbellek) and not (
                hedef_statu and katman is not hedef and _statu_katmani_mi(katman)):
            continue
        ayni = katman.crs() == hedef.crs()
        istek = QgsFeatureRequest().setFilterRect(kutu if ayni else QgsCoordinateTransform(
            hedef.crs(), katman.crs(), ayar.transformContext()).transformBoundingBox(kutu))
        donusum = None if ayni else QgsCoordinateTransform(katman.crs(), hedef.crs(), ayar.transformContext())
        if birlesik:
            istek.setSubsetOfAttributes([TUR], katman.fields())
            sinirlar = _sinir_turleri_kumesi()
        else:
            istek.setNoAttributes()
        for f in katman.getFeatures(istek):
            if not f.hasGeometry() or (birlesik and f[TUR] in sinirlar):
                continue
            geometri = f.geometry()
            if donusum is not None:
                geometri.transform(donusum)
            out.append((katman, f.id(), geometri))
    return out


def _hazir(geometri):
    """Hazırlanmış (dizinli) GEOS motoru: çok sorguda bir kez kurulur."""
    from qgis.core import QgsGeometry
    motor = QgsGeometry.createGeometryEngine(geometri.constGet())
    motor.prepareGeometry()
    return motor


def _ortulenler(katman, ustler, ayar, dolgulu_onbellek: dict | None = None) -> list:
    """Katmanın görünümdeki seçili nesnelerinden örtülenlerin kimlikleri. Çizgi ve nokta, üstteki dolgulu bir
    alanla kesişince örtülmüş sayılır. Alan, dolgulu başka bir alanla (kendi katmanında da) iç içe binince:
    birinin iç noktası ötekinin içindeyse; yalnız kenarı değen komşu örtmez. Yol ağının tek parça platformu gibi
    büyük geometride de ucuz kalsın diye ilişki (DE-9IM) değil, hazırlanmış geometride nokta sınaması."""
    from qgis.core import QgsFeatureRequest, QgsRectangle, QgsSpatialIndex
    gorunum = ayar.outputExtentToLayerExtent(katman, ayar.visibleExtent())
    istek = QgsFeatureRequest().setFilterFids(katman.selectedFeatureIds()).setFilterRect(gorunum).setNoAttributes()
    secili = [f for f in katman.getFeatures(istek.setLimit(EN_COK_NESNE + 1)) if f.hasGeometry()]
    if not secili or len(secili) > EN_COK_NESNE:
        return []
    kutu = QgsRectangle(secili[0].geometry().boundingBox())
    for f in secili[1:]:
        kutu.combineExtentWith(f.geometry().boundingBox())
    alan = _alan_mi(katman)
    ortuculer = _ortuculer(ustler + ([katman] if alan else []), kutu, ayar, katman, dolgulu_onbellek)
    dizin = QgsSpatialIndex()
    for i, (_k, _fid, geometri) in enumerate(ortuculer):
        dizine_ekle(dizin, i, geometri.boundingBox())
    motorlar, noktalar = {}, {}  # örtücü başına bir kez (geometriler canlı tutulur: motor onlara bakar)

    def motoru(i):
        if i not in motorlar:
            motorlar[i] = _hazir(ortuculer[i][2])
        return motorlar[i]

    def noktasi(i):
        if i not in noktalar:
            noktalar[i] = ortuculer[i][2].pointOnSurface()
        return noktalar[i]

    out = []
    for f in secili:
        geometri = f.geometry()
        motor = _hazir(geometri) if alan else None
        ic = geometri.pointOnSurface() if alan else None
        for i in dizin.intersects(geometri.boundingBox()):
            k, fid, _ortu = ortuculer[i]
            if fid == f.id() and k.id() == katman.id():
                continue
            if alan:
                ortulu = motor.contains(noktasi(i).constGet()) or motoru(i).contains(ic.constGet())
            else:
                ortulu = motoru(i).intersects(geometri.constGet())
            if ortulu:
                out.append(f.id())
                break
    return out


def ortulen_secimler(ayar, dolgulu_onbellek: dict | None = None) -> list:
    """Bileşik çizimde üstte çizilen plan alanlarının örttüğü seçili plan nesneleri, alttan üste:
    [(katman, [kimlik])]. ``ayar`` tuvalin harita ayarları (katmanlar üstten alta)."""
    if _SECIMI_CIZ is None or not ayar.testFlag(_SECIMI_CIZ):
        return []
    # Erken çıkış: tuvaldeki hiçbir vektör katmanında seçili nesne yoksa plan taraması yapılmaz.
    katmanlar = [k for k in ayar.layers() if isinstance(k, QgsVectorLayer)]
    if not any(k.selectedFeatureCount() > 0 for k in katmanlar):
        return []
    out = []
    for i, katman in enumerate(katmanlar):
        if not katman.selectedFeatureCount() or not _plan_katmani_mi(katman) or not _ciziliyor(katman, ayar):
            continue
        ustler = [u for u in katmanlar[:i] if _plan_katmani_mi(u) and _alan_mi(u) and _ciziliyor(u, ayar)]
        if not ustler and not _alan_mi(katman):
            continue
        kimlikler = _ortulenler(katman, ustler, ayar, dolgulu_onbellek)
        if kimlikler:
            out.append((katman, kimlikler))
    return out[::-1]


def secili_ciz(katman, kimlikler, ayar, painter) -> int:
    """Seçili nesneleri QGIS'in seçimi çizdiği gibi çizer: katmanın seçim sembolüyle (bu modülün kurduğu ya da
    kullanıcınınki), yoksa renderer'ı seçili durumda, seçim renginde. Çizilen nesne sayısı."""
    from qgis.core import QgsCoordinateTransform, QgsExpressionContextUtils, QgsFeatureRequest
    if katman.renderer() is None or not kimlikler:
        return 0
    renderer = katman.renderer().clone()
    baglam = QgsRenderContext.fromMapSettings(ayar)
    baglam.setPainter(painter)
    if hasattr(baglam, "setPainterFlagsUsingContext"):
        baglam.setPainterFlagsUsingContext(painter)
    baglam.setCoordinateTransform(QgsCoordinateTransform(katman.crs(), ayar.destinationCrs(), ayar.transformContext()))
    baglam.setExtent(ayar.outputExtentToLayerExtent(katman, ayar.visibleExtent()))
    baglam.expressionContext().appendScope(QgsExpressionContextUtils.mapSettingsScope(ayar))
    baglam.expressionContext().appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(katman))
    sembol = None
    if destekleniyor():
        secim = katman.selectionProperties()
        mod = secim.selectionRenderingMode()
        if mod == Qgis.SelectionRenderingMode.CustomSymbol and secim.selectionSymbol() is not None:
            sembol = secim.selectionSymbol().clone()
        elif mod == Qgis.SelectionRenderingMode.CustomColor and secim.selectionColor().isValid():
            baglam.setSelectionColor(secim.selectionColor())
    istek = QgsFeatureRequest().setFilterFids(list(kimlikler))
    adlar = set(renderer.usedAttributes(baglam)) | (set(sembol.usedAttributes(baglam)) if sembol else set())
    if QgsFeatureRequest.ALL_ATTRIBUTES not in adlar:  # plan stillerinde: Kontrol sanal alanı hesaplanmaz
        istek.setSubsetOfAttributes(sorted(adlar), katman.fields())
    if renderer.orderByEnabled():
        istek.setOrderBy(renderer.orderBy())
    cizilen = 0
    painter.save()
    try:
        renderer.startRender(baglam, katman.fields())
        if sembol is not None:
            sembol.startRender(baglam, katman.fields())
        try:
            for f in katman.getFeatures(istek):
                baglam.expressionContext().setFeature(f)
                if sembol is not None:  # QGIS özel seçim sembolünü olduğu gibi çizer (seçim rengine boyamaz)
                    sembol.renderFeature(f, baglam, -1, False)
                else:
                    renderer.renderFeature(f, baglam, -1, True)
                cizilen += 1
        finally:
            if sembol is not None:
                sembol.stopRender(baglam)
            renderer.stopRender(baglam)
    finally:
        painter.restore()
    return cizilen


def ortulen_secimleri_ciz(ayar, painter, dolgulu_onbellek: dict | None = None) -> int:
    """Bitmiş bir harita çiziminin üstüne örtülen seçimleri çizer; çizilen nesne sayısı."""
    return sum(secili_ciz(k, kimlikler, ayar, painter)
               for k, kimlikler in ortulen_secimler(ayar, dolgulu_onbellek))


class SecimVurgusu(QObject):
    """Panelin kancaları. Proje açılınca (eski sürümle kaydedilmiş planda da) ve projenin seçim rengi değişince
    plan alanlarına seçim sembolü kurulur; kurulurken projede zaten olan plana da. Tuval her çizildiğinde
    üstteki alanların örttüğü seçimler en üste yeniden çizilir (QGIS 3.34'ten eskide de)."""

    def __init__(self, parent=None, project=None, canvas=None):
        super().__init__(parent)
        self._project = project or QgsProject.instance()
        self._canvas = canvas
        self._baglar = []
        self._resim_onbellek = {}
        self._dolgulu_onbellek = {}
        self._askida = False
        self.son_cizilen = 0  # son tuval çiziminde üste çizilen seçili nesne
        sinyaller = [(getattr(self._project, ad, None), self._uygula) for ad in ("readProject", "selectionColorChanged")
                     if destekleniyor()]
        for ad in ("layersRemoved", "cleared"):
            sinyal = getattr(self._project, ad, None)
            if sinyal is not None:
                sinyaller.append((sinyal, self._onbellek_temizle))
        if canvas is not None:
            sinyaller.append((getattr(canvas, "renderComplete", None), self._ustte_ciz))
        for sinyal, yuva in sinyaller:
            if sinyal is not None:
                sinyal.connect(yuva)
                self._baglar.append((sinyal, yuva))
        if destekleniyor():
            self._uygula()

    def _onbellek_temizle(self, *_):
        self._resim_onbellek.clear()
        self._dolgulu_onbellek.clear()

    def _uygula(self, *_):
        with contextlib.suppress(RuntimeError):  # proje kapanırken silinmiş katman
            self._resim_onbellek.clear()
            projeye_uygula(self._project, self._resim_onbellek)

    def askiya_al(self, acik: bool) -> None:
        """Ultra hızlı taslak kipinde tuval sonrası GEOS taramasını geçici durdurur."""
        self._askida = bool(acik)

    def _ustte_ciz(self, painter):
        if self._askida:
            self.son_cizilen = 0
            return
        try:
            ayar = self._canvas.mapSettings()
            if not any(isinstance(k, QgsVectorLayer) and k.selectedFeatureCount() > 0 for k in ayar.layers()):
                self.son_cizilen = 0
                return
            self.son_cizilen = ortulen_secimleri_ciz(ayar, painter, self._dolgulu_onbellek)
        except Exception as exc:  # vurgu çizilemezse harita bozulmasın; nedeni günlüğe
            self.son_cizilen = 0
            from qgis.core import QgsMessageLog
            QgsMessageLog.logMessage(f"Seçim vurgusu üste çizilemedi: {exc}", "PLN3113 NİP", Qgis.MessageLevel.Warning)

    def coz(self) -> None:
        """Panel kapanırken kancalar çözülür."""
        for sinyal, yuva in self._baglar:
            with contextlib.suppress(TypeError, RuntimeError):
                sinyal.disconnect(yuva)
        self._baglar = []
        self._onbellek_temizle()
