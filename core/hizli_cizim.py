# -*- coding: utf-8 -*-
"""Hızlı çizim: büyük planda çizerken plan katmanlarının sade görünümü.

Tam stil (e-Plan SLD'leri: raster taramalar, merkez sembolü yazı tipleri, yol genişlik sembolünün
geometri üreteçleri, sınır ve ada numarası etiketleri) her yeniden çizimde pahalıdır. Hızlı çizim
açıkken plan katmanları kullanım rengiyle düz dolgu ve ince kenar, yalın çizgi ve nokta olarak çizilir;
etiket çizilmez. Plan verisi değişmez, yalnız katmanın çizim stili.

Sözleşme (nip_birlesik.lejant_daralt ve lejanti_izle bu katmanların sade stiline dokunmaz):

- customProperty("pln3113/hizli_cizim") doğru olan katmanda geçici sade stil vardır.
- Tam stil customProperty("pln3113/hizli_cizim_renderer") içinde XML olarak saklanır; etiket durumu
  "pln3113/hizli_cizim_etiket" (XML, etiket yoksa boş) ve "pln3113/hizli_cizim_etiket_acik" özelliklerinde.
  Birleşik katmanda lejant_daralt, hızlı çizim sürerken yeni bir tür ya da alt kural çizilince
  daraltılmış tam stili uygulamak yerine bu özelliğe yazar; çizilmiş türlerin kuralları zaten varsa
  saklanan XML aynen kalır.
- Kapatınca, proje kaydında ve tam stil gereken işlerde saklanan stil önce böyle güncellenir, sonra
  aynen kullanılır; kapatınca özellikler silinir ve lejant_daralt(layer) yine çağrılır.

Güvenlik: pafta, düzen tasarımcısı, e-Plan aktarımı ve sürüm kaydı tam stille çalışır (HizliCizim.tam_stille).
Proje kaydedilirken katmanın proje XML'ine tam stil yazılır (QgsProject.writeMapLayer: sade stil ve bu
özellikler dosyaya girmez); proje açılırken özelliği taşıyan katman tam stiline döner.
"""
from __future__ import annotations

import contextlib
import re
import zlib

from qgis.core import (
    QgsAbstractVectorLayerLabeling,
    QgsCategorizedSymbolRenderer,
    QgsFeatureRenderer,
    QgsFillSymbol,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsProject,
    QgsReadWriteContext,
    QgsRenderContext,
    QgsRendererCategory,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QByteArray, QObject, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor, QImage
from qgis.PyQt.QtXml import QDomDocument

OZELLIK = "pln3113/hizli_cizim"
RENDERER_OZELLIGI = "pln3113/hizli_cizim_renderer"
ETIKET_OZELLIGI = "pln3113/hizli_cizim_etiket"
ETIKET_ACIK_OZELLIGI = "pln3113/hizli_cizim_etiket_acik"
OZELLIKLER = (OZELLIK, RENDERER_OZELLIGI, ETIKET_OZELLIGI, ETIKET_ACIK_OZELLIGI)

TUR = "mpyy_tur"
YOLORTA = "Yolorta"
ADA_KENARI = "AdaKenari"
# Yol aksı tam stilde gri; hızlı çizimde yol tipine göre kalınlık (mm) ve ton.
YOL_TIPLERI = (("ErismeKontrolluKarayoluOtoyol", "#374151", 0.6), ("1DereceYol", "#4b5563", 0.4),
               ("2DereceYol", "#6b7280", 0.25))
YEDEK_PALET = ("#e5c07b", "#98c379", "#61afef", "#c678dd", "#e06c75", "#56b6c2", "#d19a66", "#abb2bf",
               "#b5cea8", "#9cdcfe", "#ce9178", "#c586c0")
SECILMEMIS_DOLGU = "254,243,199,150"
SECILMEMIS_KENAR = "#d97706"
KENAR_MM = "0.1"
SINIR_MM = "0.4"
CIZGI_MM = "0.3"
NOKTA_MM = "2.4"
_TUR_SUZGECI = re.compile(r"""^"mpyy_tur" = '([^']*)'$""")
_KATEGORI_ONBELLEGI = {}  # birleşik sınıf -> [(tür, tam stildeki sembolleri)]


# ---------------------------------------------------------------------------
# Katmanlar
# ---------------------------------------------------------------------------
def _mekansal(k) -> bool:
    return isinstance(k, QgsVectorLayer) and k.isValid() and k.geometryType() not in (
        QgsWkbTypes.GeometryType.NullGeometry, QgsWkbTypes.GeometryType.UnknownGeometry)


def plan_katmanlari(project=None) -> list:
    """Açık planın çizim katmanları: birleşik şemada alan, çizgi ve nokta; resmî şemada MPYY türü işaretli
    mekânsal katmanlar (Plan Çiz iki şemada da çalışır; pafta.plan_katmanlari ile aynı seçim)."""
    from .nip_birlesik import birlesik_katman
    from .nip_workspace import MPYY_TYPE_PROPERTY
    project = project or QgsProject.instance()
    birlesik = [k for k in (birlesik_katman(s, project) for s in ("alan", "cizgi", "nokta")) if _mekansal(k)]
    if birlesik:
        return birlesik
    return [k for k in project.mapLayers().values() if _mekansal(k) and k.customProperty(MPYY_TYPE_PROPERTY)]


def acik_mi(katman) -> bool:
    """Katmanda hızlı çizimin sade stili var mı (sözleşme özelliği)."""
    return katman is not None and bool(katman.customProperty(OZELLIK))


# ---------------------------------------------------------------------------
# XML
# ---------------------------------------------------------------------------
def _baglam(project=None) -> QgsReadWriteContext:
    baglam = QgsReadWriteContext()
    if project is not None:
        baglam.setPathResolver(project.pathResolver())
    return baglam


def _xml(nesne) -> str:
    """Renderer ya da etiketlemenin XML'i (yollar mutlak: geri yükleme aynı XML'i verir)."""
    if nesne is None:
        return ""
    belge = QDomDocument()
    belge.appendChild(nesne.save(belge, QgsReadWriteContext()))
    return belge.toString()


def _belge(xml: str):
    belge = QDomDocument()
    if not xml:
        return None
    sonuc = belge.setContent(xml)
    tamam = sonuc[0] if isinstance(sonuc, tuple) else bool(sonuc)
    return belge if tamam and not belge.documentElement().isNull() else None


def _renderer_yukle(xml: str):
    belge = _belge(xml)
    return QgsFeatureRenderer.load(belge.documentElement(), QgsReadWriteContext()) if belge is not None else None


def _etiket_yukle(xml: str):
    belge = _belge(xml)
    return (QgsAbstractVectorLayerLabeling.create(belge.documentElement(), QgsReadWriteContext())
            if belge is not None else None)


def _evet(deger) -> bool:
    return deger is True or str(deger).strip().lower() in ("1", "true", "evet")


# ---------------------------------------------------------------------------
# Renkler: tam stilin sembollerinden ana renk
# ---------------------------------------------------------------------------
_RESIM_ONBELLEGI = {}


def _resim_rengi(yol: str):
    """Raster taramanın (dosya ya da base64) baskın rengi (opak piksellerde en sık renk: zemin rengi,
    tarama çizgisi değil) ve örtme oranı (opak piksel payı)."""
    anahtar = zlib.crc32(str(yol).encode("utf-8"))
    if anahtar in _RESIM_ONBELLEGI:
        return _RESIM_ONBELLEGI[anahtar]
    img = QImage()
    if str(yol).startswith("base64:"):
        img.loadFromData(QByteArray.fromBase64(str(yol)[7:].encode("ascii")))
    elif yol:
        img.load(str(yol))
    sonuc = (None, 0.0)
    if not img.isNull() and img.width() > 0 and img.height() > 0:
        adim = max(1, int((img.width() * img.height() / 4096) ** 0.5))
        sayac = {}
        opak = sayi = 0
        for y in range(0, img.height(), adim):
            for x in range(0, img.width(), adim):
                c = img.pixelColor(x, y)
                sayi += 1
                if c.alpha() > 127:
                    opak += 1
                    renk = (c.red(), c.green(), c.blue())
                    sayac[renk] = sayac.get(renk, 0) + 1
        if sayac:
            sonuc = (QColor(*max(sayac, key=sayac.get)), opak / sayi)
    _RESIM_ONBELLEGI[anahtar] = sonuc
    return sonuc


def _svg_rengi(yol: str):
    """Vektör taramanın (eklentinin SVG karosu, sld_font_markers.taramalari_vektore) baskın rengi ve örtme oranı:
    karonun ilk öğesi tam boy zemin dikdörtgeniyse onun rengi (örter), değilse ilk çizim rengi (seyrek)."""
    anahtar = zlib.crc32(str(yol).encode("utf-8"))
    if anahtar in _RESIM_ONBELLEGI:
        return _RESIM_ONBELLEGI[anahtar]
    sonuc = (None, 0.0)
    metin = ""
    if str(yol).startswith("base64:"):
        try:
            metin = bytes(QByteArray.fromBase64(str(yol)[7:].encode("ascii"))).decode("utf-8")
        except (UnicodeDecodeError, ValueError):
            metin = ""
    zemin = re.search(r'<svg[^>]*>\s*<rect width="[^"]+" height="[^"]+" fill="(#[0-9a-fA-F]{6})"', metin)
    ilk = re.search(r'fill="(#[0-9a-fA-F]{6})"', metin)
    if zemin:
        sonuc = (QColor(zemin.group(1)), 1.0)
    elif ilk:
        sonuc = (QColor(ilk.group(1)), 0.2)
    _RESIM_ONBELLEGI[anahtar] = sonuc
    return sonuc


def _sembol_renkleri(sembol):
    """(dolgu, kenar) ana renkler. Dolgu yoksa (yalnız sınır çizen, seyrek taramalı tür) None."""
    dolgu = kenar = None
    for sl in sembol.symbolLayers():
        if not sl.enabled():
            continue
        tip = sl.layerType()
        if tip == "SimpleFill":
            if dolgu is None and sl.brushStyle() != Qt.BrushStyle.NoBrush and sl.fillColor().alpha() > 0:
                dolgu = QColor(sl.fillColor())
            if kenar is None and sl.strokeStyle() != Qt.PenStyle.NoPen and sl.strokeColor().alpha() > 0:
                kenar = QColor(sl.strokeColor())
        elif tip == "RasterFill":
            renk, ortme = _resim_rengi(sl.imageFilePath())
            if renk is not None and ortme >= 0.5 and dolgu is None:
                renk.setAlphaF(max(0.0, min(1.0, sl.opacity())))
                dolgu = renk
            elif renk is not None and kenar is None:  # seyrek tarama: sınır gibi
                kenar = renk
        elif tip == "SVGFill" and str(sl.svgFilePath()).startswith("base64:"):  # vektöre çevrilmiş e-Plan taraması
            renk, ortme = _svg_rengi(sl.svgFilePath())
            if renk is not None and ortme >= 0.5 and dolgu is None:
                dolgu = renk
            elif renk is not None and kenar is None:
                kenar = renk
        elif tip in ("SVGFill", "LinePatternFill", "PointPatternFill", "GradientFill", "ShapeburstFill"):
            if kenar is None and sl.color().alpha() > 0:
                kenar = QColor(sl.color())
        elif tip in ("SimpleLine", "MarkerLine", "HashedLine", "ArrowLine", "InterpolatedLine", "LineburstLine",
                     "RasterLine", "FilledLine", "LinearReferencing"):
            if kenar is None and sl.color().alpha() > 0:
                kenar = QColor(sl.color())
        elif tip in ("SimpleMarker", "FontMarker", "SvgMarker", "EllipseMarker", "FilledMarker", "RasterMarker"):
            if dolgu is None and sl.color().alpha() > 0:
                dolgu = QColor(sl.color())
    return dolgu, kenar


def _yedek_renk(anahtar: str) -> QColor:
    return QColor(YEDEK_PALET[zlib.crc32(str(anahtar).encode("utf-8")) % len(YEDEK_PALET)])


def _rgba(renk: QColor) -> str:
    return f"{renk.red()},{renk.green()},{renk.blue()},{renk.alpha()}"


def _ana_renkler(semboller):
    """Sembollerden ilk dolgulu olanın renkleri; dolgulu yoksa ilk kenar rengi."""
    kenar = None
    for s in semboller:
        if s is None:
            continue
        d, k = _sembol_renkleri(s)
        if d is not None:
            return d, k
        kenar = kenar or k
    return None, kenar


# ---------------------------------------------------------------------------
# Sade semboller
# ---------------------------------------------------------------------------
def _alan_sembolu(dolgu, kenar, anahtar="", kenarsiz: bool = False):
    """Dolgulu tür: düz dolgu, ince koyu kenar (``kenarsiz=True`` iken kenar çizgisi çizilmez).
    Dolgusuz tür (sınır, seyrek tarama): yalnız kenar."""
    if dolgu is None and kenar is None:
        dolgu = _yedek_renk(anahtar)
    if dolgu is not None:
        if kenarsiz or (dolgu.lightness() < 40 and dolgu.alpha() == 255):
            # Koyu dolguda (yol platformu) veya ultra taslak kipinde kenar çizgisi atlanır.
            return QgsFillSymbol.createSimple({"color": _rgba(dolgu), "outline_style": "no"})
        koyu = QColor(dolgu).darker(160)
        koyu.setAlpha(255)
        return QgsFillSymbol.createSimple({"color": _rgba(dolgu), "outline_color": _rgba(koyu),
                                           "outline_width": KENAR_MM, "outline_width_unit": "MM"})
    return QgsFillSymbol.createSimple({"style": "no", "color": "0,0,0,0", "outline_color": _rgba(kenar),
                                       "outline_width": SINIR_MM, "outline_width_unit": "MM"})


def _cizgi_sembolu(renk, kalinlik=CIZGI_MM, kesik=False):
    return QgsLineSymbol.createSimple({"line_color": _rgba(renk), "line_width": str(kalinlik),
                                       "line_width_unit": "MM", "line_style": "dash" if kesik else "solid"})


def _nokta_sembolu(renk):
    return QgsMarkerSymbol.createSimple({"name": "circle", "color": _rgba(renk), "outline_color": "35,35,35,255",
                                         "outline_width": "0.2", "size": NOKTA_MM, "size_unit": "MM"})


def _secilmemis_sembolu(geometri):
    """Fonksiyonu seçilmemiş nesne tam stildeki gibi turuncu kesik çizgiyle (öğrencinin işareti)."""
    if geometri == QgsWkbTypes.GeometryType.PolygonGeometry:
        return QgsFillSymbol.createSimple({"color": SECILMEMIS_DOLGU, "outline_color": SECILMEMIS_KENAR,
                                           "outline_width": "0.6", "outline_style": "dash"})
    if geometri == QgsWkbTypes.GeometryType.LineGeometry:
        return _cizgi_sembolu(QColor(SECILMEMIS_KENAR), "0.6", kesik=True)
    return QgsMarkerSymbol.createSimple({"name": "circle", "color": "#fef3c7", "outline_color": SECILMEMIS_KENAR,
                                         "size": "3"})


def _tur_sembolu(geometri, tur, semboller, kenarsiz: bool = False):
    dolgu, kenar = _ana_renkler(semboller)
    if geometri == QgsWkbTypes.GeometryType.PolygonGeometry:
        return _alan_sembolu(dolgu, kenar, tur, kenarsiz=kenarsiz)
    if geometri == QgsWkbTypes.GeometryType.LineGeometry:
        if tur == ADA_KENARI:
            return _cizgi_sembolu(kenar or dolgu or QColor("black"), "0.15")
        return _cizgi_sembolu(kenar or dolgu or _yedek_renk(tur))
    return _nokta_sembolu(dolgu or kenar or _yedek_renk(tur))


def _yol_kategorileri(onek: str) -> list:
    """Yol aksı: yol tipine göre kalınlık; tipi boş aks ikinci derece gibi."""
    out = [QgsRendererCategory(f"{onek}{kod}", _cizgi_sembolu(QColor(renk), kalinlik), kod)
           for kod, renk, kalinlik in YOL_TIPLERI]
    out.append(QgsRendererCategory(onek, _cizgi_sembolu(QColor(YOL_TIPLERI[-1][1]), YOL_TIPLERI[-1][2]),
                                   "Yol tipi boş"))
    return out


def _tur_kurallari(renderer) -> dict:
    """Kural tabanlı stilde tür -> o türün kuralının (kendisi ve alt kuralları) sembolleri."""
    out = {}
    if renderer is None or not hasattr(renderer, "rootRule"):
        return out
    for ust in renderer.rootRule().children():
        eslesme = _TUR_SUZGECI.match(ust.filterExpression() or "")
        if eslesme is not None:  # yol genişlik sembolü ve "seçilmemiş" kuralı tür değil
            out.setdefault(eslesme.group(1), []).extend(k.symbol() for k in [ust] + list(ust.descendants()))
    return out


ULTRA_DETAY_OLCEGI = 10000


def _birlesik_kategoriler(sinif: str, mevcut=None, yol_tipli: bool = True, ultra: bool = False) -> list:
    """Birleşik şemanın türleri (tam stilin "mpyy_tur" kuralları) için sade sembol kategorileri.

    Türün rengi önce katmanın şimdiki (lejant_daralt ile daraltılmış) stilinden, yani çizilmiş alt
    türden alınır (ör. orta yoğunluklu konut); türü katmanda yoksa tam stilin ilk dolgulu alt kuralından.
    ``yol_tipli``: çizgi katmanında YolTip alanı var (Yolorta yol tipine göre ayrılır).
    ``ultra``: dolgulu poligonlarda kenar çizgisi çizilmez (QPainter stroke yükü kalkar)."""
    from .nip_birlesik import SECILMEMIS_ETIKET, tam_renderer
    geometri = {"alan": QgsWkbTypes.GeometryType.PolygonGeometry, "cizgi": QgsWkbTypes.GeometryType.LineGeometry}.get(
        sinif, QgsWkbTypes.GeometryType.PointGeometry)
    kullanilan = _tur_kurallari(mevcut)
    if sinif not in _KATEGORI_ONBELLEGI:  # tam_renderer önbellekte yaşar: sembollerine başvuru tutulur
        _KATEGORI_ONBELLEGI[sinif] = list(_tur_kurallari(tam_renderer(sinif)).items())
    kategoriler = []
    for tur, semboller in _KATEGORI_ONBELLEGI[sinif]:
        if sinif == "cizgi" and tur == YOLORTA:
            if yol_tipli:
                kategoriler.extend(_yol_kategorileri(f"{YOLORTA}:"))
            else:
                kategoriler.append(QgsRendererCategory(YOLORTA, _cizgi_sembolu(QColor(YOL_TIPLERI[-1][1]),
                                                                              YOL_TIPLERI[-1][2]), YOLORTA))
            continue
        etiket = next((k.label() for k in tam_renderer(sinif).rootRule().children()
                       if k.filterExpression() == f"\"{TUR}\" = '{tur}'"), tur)
        sembol = _tur_sembolu(geometri, tur, kullanilan.get(tur, []) + semboller, kenarsiz=ultra)
        kategoriler.append(QgsRendererCategory(tur, sembol, etiket))
    kategoriler.append(QgsRendererCategory("", _secilmemis_sembolu(geometri), SECILMEMIS_ETIKET))
    return kategoriler


def sade_renderer(katman, ultra: bool = False, kaynak=None):
    """Katmanın hızlı çizim renderer'ı; plan katmanı değilse None.

    Birleşik alan ve nokta: mpyy_tur'a göre kategoriler (renkler tam stilin sembollerinden). Birleşik
    çizgi: tür, yol aksında yol tipi. Resmî şemada her tür ayrı katmandır: katmanın tam stilinden tek
    sembol; Yolorta yol tipine göre. ``ultra=True`` iken dolgulu poligonlar kenarsız çizilir ve birleşik
    şemada DigerYolNesneleri / AdaKenari 1:10.000'den uzak ölçeklerde atlanır."""
    from .nip_birlesik import SINIF_PROPERTY
    from .nip_workspace import MPYY_TYPE_PROPERTY
    from .plan_olcegi import katman_olcegi, ultra_detay_olcegi_hesapla
    ref_r = kaynak if kaynak is not None else katman.renderer()
    sinif = katman.customProperty(SINIF_PROPERTY)
    alanlar = katman.fields()
    detay_olcegi = ultra_detay_olcegi_hesapla(katman_olcegi(katman))
    if sinif:
        yol_tipli = alanlar.indexOf("YolTip") >= 0
        kategoriler = _birlesik_kategoriler(sinif, ref_r, yol_tipli, ultra=ultra)
        if sinif == "cizgi":
            if ultra:
                if yol_tipli:
                    ifade = (f"CASE WHEN \"{TUR}\" = '{ADA_KENARI}' AND @map_scale > {detay_olcegi} "
                             f"THEN '__gizli__' WHEN \"{TUR}\" = '{YOLORTA}' THEN '{YOLORTA}:' || coalesce(\"YolTip\", '') "
                             f"ELSE coalesce(\"{TUR}\", '') END")
                else:
                    ifade = (f"CASE WHEN \"{TUR}\" = '{ADA_KENARI}' AND @map_scale > {detay_olcegi} "
                             f"THEN '__gizli__' ELSE coalesce(\"{TUR}\", '') END")
            elif yol_tipli:
                ifade = (f"CASE WHEN \"{TUR}\" = '{YOLORTA}' THEN '{YOLORTA}:' || coalesce(\"YolTip\", '') "
                         f"ELSE coalesce(\"{TUR}\", '') END")
            else:
                ifade = TUR
        elif sinif == "alan" and ultra:
            ifade = (f"CASE WHEN \"{TUR}\" = 'DigerYolNesneleri' AND @map_scale > {detay_olcegi} "
                     f"THEN '__gizli__' ELSE coalesce(\"{TUR}\", '') END")
        else:
            ifade = TUR
        sade = QgsCategorizedSymbolRenderer(ifade, kategoriler)
        if sinif == "alan":  # tam stildeki gibi: adalar altta, statüler üstte
            from .nip_birlesik import statuleri_uste_al
            statuleri_uste_al(sade)
        return sade
    tur = katman.customProperty(MPYY_TYPE_PROPERTY)
    if not tur or ref_r is None:
        return None
    if tur == YOLORTA and alanlar.indexOf("YolTip") >= 0:
        return QgsCategorizedSymbolRenderer("YolTip", _yol_kategorileri(""))
    semboller = list(ref_r.symbols(QgsRenderContext()))
    return QgsSingleSymbolRenderer(_tur_sembolu(katman.geometryType(), tur, semboller, kenarsiz=ultra))


# ---------------------------------------------------------------------------
# Aç / kapat
# ---------------------------------------------------------------------------
def _lejanti_yenile(katman) -> None:
    with contextlib.suppress(Exception):
        from qgis.utils import iface
        if iface is not None and iface.layerTreeView() is not None:
            iface.layerTreeView().refreshLayerSymbology(katman.id())


@contextlib.contextmanager
def _kirli_kalsin(project):
    """Stil değişimi projeyi kaydedilmemiş saymasın: dosyaya her durumda tam stil yazılır."""
    project = project or QgsProject.instance()
    kirli = project.isDirty()
    try:
        yield
    finally:
        if not kirli:
            project.setDirty(False)


_SADE = {}  # katman kimliği -> katmana konan sade renderer'ın adresi
_IZLENEN = set()  # rendererChanged'ine bağlanılmış katmanlar


def _adres(nesne) -> int:
    from qgis.PyQt import sip
    return sip.unwrapinstance(nesne) if nesne is not None else 0


_ULTRA_STIL = [False]


def _sade_kur(katman, sade=None, ultra: bool | None = None) -> bool:
    u = _ULTRA_STIL[0] if ultra is None else bool(ultra)
    sade = sade if sade is not None else sade_renderer(katman, ultra=u)
    if sade is None:
        return False
    _SADE[katman.id()] = _adres(sade)  # setRenderer'ın rendererChanged'inden önce: kendi renderer'ımız
    katman.setRenderer(sade)
    return True


def _renderer_izle(katman) -> None:
    """Güvenlik ağı: sade görünümdeki katmana başka bir kod tam stil kurarsa (ör. lejant_daralt'ın sade
    katmanı atlamadığı bir sürüm) o stil yeni tam stil olarak saklanır ve sade görünüm geri gelir."""
    lid = katman.id()
    if lid in _IZLENEN:
        return
    _IZLENEN.add(lid)

    def degisti(lid=lid):
        k = QgsProject.instance().mapLayer(lid)
        if acik_mi(k) and _adres(k.renderer()) != _SADE.get(lid):
            QTimer.singleShot(0, lambda lid=lid: _yeniden_sade(lid))

    katman.rendererChanged.connect(degisti)
    katman.willBeDeleted.connect(lambda lid=lid: (_IZLENEN.discard(lid), _SADE.pop(lid, None)))


def _yeniden_sade(lid) -> None:
    katman = QgsProject.instance().mapLayer(lid)
    if not acik_mi(katman) or katman.renderer() is None or _adres(katman.renderer()) == _SADE.get(lid):
        return
    project = QgsProject.instance()
    with _kirli_kalsin(project):
        katman.setCustomProperty(RENDERER_OZELLIGI, _xml(katman.renderer()))
        if _sade_kur(katman):
            katman.triggerRepaint()
            _lejanti_yenile(katman)


def katmana_uygula(katman, ultra: bool = False) -> bool:
    """Tam stili saklar (renderer ve etiket XML'i), sade renderer'ı uygular, etiketi kapatır."""
    if katman is None or katman.renderer() is None:
        return False
    if acik_mi(katman):
        # Zaten sade görünümdeyse yalnız sade/ultra renderer'ı tazelenir; saklanan tam stil korunur.
        sakli = _renderer_yukle(katman.customProperty(RENDERER_OZELLIGI) or "")
        sade = sade_renderer(katman, ultra=ultra, kaynak=sakli)
        if sade is None:
            return False
        _sade_kur(katman, sade, ultra=ultra)
        katman.triggerRepaint()
        _lejanti_yenile(katman)
        return True
    sade = sade_renderer(katman, ultra=ultra)
    if sade is None:
        return False
    katman.setCustomProperty(RENDERER_OZELLIGI, _xml(katman.renderer()))
    katman.setCustomProperty(ETIKET_OZELLIGI, _xml(katman.labeling()))
    katman.setCustomProperty(ETIKET_ACIK_OZELLIGI, bool(katman.labelsEnabled()))
    katman.setCustomProperty(OZELLIK, True)  # lejant_daralt bundan sonra sade stile dokunmaz, özelliği günceller
    _renderer_izle(katman)
    _sade_kur(katman, sade, ultra=ultra)
    katman.setLabelsEnabled(False)
    katman.triggerRepaint()
    _lejanti_yenile(katman)
    return True


def _saklanan_stili_guncelle(katman) -> None:
    """Birleşik katmanda saklanan tam stil o anki nesnelere göre güncellenir: hızlı çizimde ilk kez çizilen
    tür girer; çizilmiş türlerin kuralları zaten varsa saklanan stil aynen kalır."""
    from .nip_birlesik import taslak_stilini_guncelle
    if acik_mi(katman):
        taslak_stilini_guncelle(katman)


def katmani_geri_al(katman, daralt: bool = True) -> bool:
    """Saklanan tam stili aynen geri yükler, özellikleri siler; ``daralt`` ise lejant_daralt(layer)
    (hızlı çizim sırasında çizilen türler lejanta girer)."""
    if katman is None or not acik_mi(katman):
        return False
    _saklanan_stili_guncelle(katman)
    renderer = _renderer_yukle(katman.customProperty(RENDERER_OZELLIGI) or "")
    etiket = _etiket_yukle(katman.customProperty(ETIKET_OZELLIGI) or "")
    etiket_acik = _evet(katman.customProperty(ETIKET_ACIK_OZELLIGI))
    for ad in OZELLIKLER:
        katman.removeCustomProperty(ad)
    if renderer is not None:
        katman.setRenderer(renderer)
    else:  # saklanan XML okunamadı: resmî şemada SLD'den yeniden (birleşikte lejant_daralt kurar)
        from .nip_workspace import MPYY_TYPE_PROPERTY, apply_sld_to_layer
        tur = katman.customProperty(MPYY_TYPE_PROPERTY)
        if tur:
            with contextlib.suppress(Exception):
                apply_sld_to_layer(katman, tur)
    katman.setLabeling(etiket)
    katman.setLabelsEnabled(etiket_acik)
    katman.triggerRepaint()
    if daralt:
        from .nip_birlesik import lejant_daralt
        lejant_daralt(katman)
    _lejanti_yenile(katman)
    return True


def ac(project=None, ultra: bool = False) -> int:
    """Plan katmanlarını sade görünüme alır; sade görünümde olan katman sayısı."""
    project = project or QgsProject.instance()
    _ULTRA_STIL[0] = bool(ultra)
    katmanlar = plan_katmanlari(project)
    with _kirli_kalsin(project):
        for k in katmanlar:
            katmana_uygula(k, ultra=ultra)
    return sum(1 for k in katmanlar if acik_mi(k))


def kapat(project=None, daralt: bool = True) -> int:
    """Projede sade görünümdeki bütün katmanları tam stile döndürür; dönen katman sayısı."""
    project = project or QgsProject.instance()
    _ULTRA_STIL[0] = False
    katmanlar = [k for k in project.mapLayers().values() if isinstance(k, QgsVectorLayer) and acik_mi(k)]
    with _kirli_kalsin(project):
        for k in katmanlar:
            katmani_geri_al(k, daralt)
    return len(katmanlar)


def _lejanti_izle(project) -> None:
    """Proje dosyasından açılan birleşik katmanların lejantı izlenir; stili çizilmiş bir türü
    karşılamıyorsa bir kez daraltılır (nip_birlesik.birlesik_katmanlarini_izle)."""
    from .nip_birlesik import birlesik_katmanlarini_izle
    with contextlib.suppress(RuntimeError):  # proje kapanırken silinen katman
        birlesik_katmanlarini_izle(project)


def artiklari_temizle(project=None) -> int:
    """Proje açılırken: özelliği taşıyan (sade görünümde kaydedilmiş) katmanlar tam stile döner."""
    return kapat(project)


# ---------------------------------------------------------------------------
# Proje dosyası: kaydedilen XML'de tam stil
# ---------------------------------------------------------------------------
def _cocuk(eleman, ad: str):
    """Elemanın ``ad`` adlı doğrudan alt elemanı (yoksa boş eleman)."""
    return eleman.firstChildElement(ad)


def proje_xml_tam_stil(katman, eleman, belge, project=None) -> bool:
    """Proje yazılırken katmanın <maplayer> XML'i: sade renderer yerine saklanan tam renderer, etiketleme
    ve etiket açık bilgisi; hızlı çizim özellikleri dosyaya yazılmaz. Canlı katmana dokunulmaz."""
    if not acik_mi(katman):
        return False
    _saklanan_stili_guncelle(katman)  # hızlı çizimde ilk kez çizilen tür kaydedilen stilde de olsun
    baglam = _baglam(project or QgsProject.instance())
    renderer = _renderer_yukle(katman.customProperty(RENDERER_OZELLIGI) or "")
    if renderer is not None:
        yeni = renderer.save(belge, baglam)
        eski = _cocuk(eleman, yeni.tagName())
        if eski.isNull():
            eleman.appendChild(yeni)
        else:
            eleman.replaceChild(yeni, eski)
    etiket = _etiket_yukle(katman.customProperty(ETIKET_OZELLIGI) or "")
    eski = _cocuk(eleman, "labeling")
    if etiket is not None:
        yeni = etiket.save(belge, baglam)
        if eski.isNull():
            eleman.appendChild(yeni)
        else:
            eleman.replaceChild(yeni, eski)
    elif not eski.isNull():
        eleman.removeChild(eski)
    eleman.setAttribute("labelsEnabled", "1" if _evet(katman.customProperty(ETIKET_ACIK_OZELLIGI)) else "0")
    ozellikler = _cocuk(eleman, "customproperties")
    if not ozellikler.isNull():
        dugumler = ozellikler.elementsByTagName("Option")
        silinecek = [dugumler.at(i).toElement() for i in range(dugumler.count())
                     if dugumler.at(i).toElement().attribute("name") in OZELLIKLER]
        silinecek += _eski_ozellikler(ozellikler)
        for e in silinecek:
            e.parentNode().removeChild(e)
    return True


def _eski_ozellikler(ozellikler) -> list:
    """QGIS'in eski özellik biçimi (<property key="..." value="..."/>) için de."""
    dugumler = ozellikler.elementsByTagName("property")
    return [dugumler.at(i).toElement() for i in range(dugumler.count())
            if dugumler.at(i).toElement().attribute("key") in OZELLIKLER]


# ---------------------------------------------------------------------------
# Panel anahtarının durumu ve güvenlik kancaları
# ---------------------------------------------------------------------------
class HizliCizim(QObject):
    """Plan Çiz'deki "Hızlı çizim" anahtarı: istenen durum, tam stil gereken işler, proje kancaları.

    ``tam_stille()`` bloğunda (pafta, e-Plan aktarımı, sürüm kaydı, ada numarası etiketi) ve düzen
    tasarımcısı açıkken katmanlar tam stildedir; blok bitince anahtar açıksa sade görünüme dönülür.
    """

    durumDegisti = pyqtSignal(bool)

    def __init__(self, iface=None, parent=None, project=None):
        super().__init__(parent)
        self.iface = iface
        self.istenen = False
        self.ultra = False
        self._askida = 0
        self._tasarimci = 0
        self._project = project or QgsProject.instance()
        self._baglar = []
        p = self._project
        for sinyal, yuva in ((p.writeMapLayer, self._katman_yaziliyor), (p.readProject, self._proje_okundu),
                             (p.cleared, self._proje_temizlendi), (p.layersAdded, self._katmanlar_eklendi)):
            sinyal.connect(yuva)
            self._baglar.append((sinyal, yuva))
        for ad, yuva in (("layoutDesignerOpened", self._tasarimci_acildi),
                         ("layoutDesignerWillBeClosed", self._tasarimci_kapandi)):
            sinyal = getattr(iface, ad, None) if iface is not None else None
            if sinyal is not None and hasattr(sinyal, "connect"):
                with contextlib.suppress(TypeError, RuntimeError, AttributeError):
                    sinyal.connect(yuva)
                    self._baglar.append((sinyal, yuva))
        artiklari_temizle(self._project)  # önceki oturumdan sade görünümde kalmış katman
        _lejanti_izle(self._project)

    # -- anahtar --------------------------------------------------------------------------------------
    def ac(self, ultra: bool | None = None) -> int:
        """Anahtar açıldı: plan katmanı sayısı (0: projede plan yok, anahtar kapalı kalır)."""
        if ultra is not None:
            self.ultra = bool(ultra)
        katmanlar = plan_katmanlari(self._project)
        self.istenen = bool(katmanlar)
        if self.istenen and not self._askida:
            ac(self._project, ultra=self.ultra)
        return len(katmanlar)

    def kapat(self) -> int:
        self.istenen = False
        self.ultra = False
        return kapat(self._project)

    def ultra_ayarla(self, acik: bool) -> int:
        """Ultra stil bayrağını günceller; açıksa geçici stili yeniler (saklanan tam stile dokunmaz)."""
        self.ultra = bool(acik)
        if self.istenen and not self._askida:
            return ac(self._project, ultra=self.ultra)
        return 0

    @contextlib.contextmanager
    def tam_stille(self):
        """Blok tam stille çalışır; bitince anahtar açıksa sade görünüme dönülür (hata olsa da)."""
        self._askiya_al()
        try:
            yield
        finally:
            self._surdur()

    def _askiya_al(self):
        self._askida += 1
        if self._askida == 1:
            kapat(self._project)

    def _surdur(self):
        self._askida = max(0, self._askida - 1)
        if not self._askida and self.istenen:
            ac(self._project, ultra=self.ultra)

    # -- kancalar ---------------------------------------------------------------------------------------
    def _katman_yaziliyor(self, katman, eleman, belge):
        if acik_mi(katman):
            proje_xml_tam_stil(katman, eleman, belge, self._project)

    def _proje_okundu(self, *_):
        artiklari_temizle(self._project)
        _lejanti_izle(self._project)
        self._durumu_birak()

    def _proje_temizlendi(self, *_):
        self._durumu_birak()

    def _durumu_birak(self):
        if self.istenen or self.ultra:
            self.istenen = False
            self.ultra = False
            self.durumDegisti.emit(False)

    def _katmanlar_eklendi(self, *_):
        if self.istenen and not self._askida:
            # Yükleyici katmanı ekledikten sonra stilini kurar: sade görünüm o bittikten sonra.
            QTimer.singleShot(0, self._yeni_katmanlar)

    def _yeni_katmanlar(self):
        with contextlib.suppress(RuntimeError):
            if self.istenen and not self._askida:
                ac(self._project, ultra=self.ultra)

    def _tasarimci_acildi(self, *_):
        self._tasarimci += 1
        self._askiya_al()

    def _tasarimci_kapandi(self, *_):
        if self._tasarimci > 0:
            self._tasarimci -= 1
            self._surdur()

    def coz(self) -> None:
        """Panel kapanırken: kancalar çözülür (anahtar açıksa önce kapat() çağrılmalı)."""
        for sinyal, yuva in self._baglar:
            with contextlib.suppress(TypeError, RuntimeError):
                sinyal.disconnect(yuva)
        self._baglar = []
