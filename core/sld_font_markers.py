# -*- coding: utf-8 -*-
"""e-Plan SLD'lerindeki, QGIS'in SLD içe aktarıcısının tanımadığı işaretleri düzeltir.

1. ttf://Aile#0xKOD (GeoServer yazı tipi işareti): QGIS daire koyar; burada
   QgsFontMarkerSymbolLayer'a çevrilir. Yazı tipi MPYY Studio'dan yüklenir.
2. wkt://MULTILINESTRING(...) (GeoServer çizgi işareti: tarama çizgileri, sınırdaki
   "KA", "AYB" gibi harfler): QGIS daire koyar; burada aynı çizgilerden üretilen
   gömülü SVG işaretine çevrilir.
3. mpyy-eksik-sembol:Ad.svg (Bakanlığın yayımlamadığı merkez sembolleri): MPYY
   Studio'nun Ek-1e katalog görseli gömülür; katalogda yoksa gri "?".
4. uom="metre": Bakanlık SLD'lerinde yanlış bildirilmiştir (2,8344672 "metre" tam
   1 mm'nin punto karşılığıdır); MPYY Studio gibi aynı sayı milimetre olarak alınır.

Bir kuraldaki bütün <Mark> öğeleri belge sırasıyla, içe aktarıcının ürettiği
SimpleMarker katmanlarıyla eşlenir; ttf ve wkt işaretleri aynı kuralda karışık
olabilir.
"""
from __future__ import annotations

import base64
import json
import re
from functools import lru_cache
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsFontMarkerSymbolLayer,
    QgsRuleBasedRenderer,
    QgsSvgMarkerSymbolLayer,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor

from .sld_xml import cocuk, dom, metin, tum

_TTF = re.compile(r"ttf://([^#]+)#0x([0-9a-fA-F]+)")
_EKSIK = "mpyy-eksik-sembol:"


# ---------------------------------------------------------------------------
# SLD'den işaret tanımları
# ---------------------------------------------------------------------------
def _css(parent, ad):
    if parent is None:
        return ""
    for css in tum(parent, "CssParameter"):
        if css.attribute("name") == ad and metin(css):
            return metin(css)
    return ""


def wkt_svg(wkt: str, renk: str) -> str:
    """wkt://MULTILINESTRING işaretinden gömülü SVG ("base64:..."); y ekseni yukarı."""
    cizgiler = []
    for grup in re.findall(r"\(([^()]+)\)", wkt):
        noktalar = []
        for parca in grup.split(","):
            xy = parca.split()
            if len(xy) >= 2:
                noktalar.append((float(xy[0]), float(xy[1])))
        if noktalar:
            cizgiler.append(noktalar)
    if not cizgiler:
        return ""
    xs = [x for c in cizgiler for x, _ in c]
    ys = [y for c in cizgiler for _, y in c]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    boy = max(maxx - minx, maxy - miny, 1e-6)
    pay = boy * 0.08
    kalinlik = boy * 0.07
    polys = "".join(
        '<polyline points="' + " ".join(f"{x - minx + pay:.4f},{maxy - y + pay:.4f}" for x, y in c) + '"/>'
        for c in cizgiler)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {maxx - minx + 2 * pay:.4f} '
           f'{maxy - miny + 2 * pay:.4f}"><g fill="none" stroke="{renk}" stroke-width="{kalinlik:.4f}" '
           f'stroke-linecap="round" stroke-linejoin="round">{polys}</g></svg>')
    return "base64:" + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def sld_isaretleri(text: str) -> list:
    """SLD kuralları sırasıyla: [(başlık, [işaret, ...]), ...]; işaret belge sırasıyla
    ("ttf", aile, karakter, boyut, renk, diziliş) | ("wkt", svg, diziliş) | ("diger", diziliş);
    diziliş: sınır boyunca (aralık, kaydırma) ya da None."""
    out = []
    for rule in tum(dom(text), "Rule"):
        kural_rengi = ""
        for css in tum(rule, "CssParameter"):
            if css.attribute("name") == "stroke" and metin(css):
                kural_rengi = metin(css)
                break
        isaretler = []
        for mark in tum(rule, "Mark"):
            wkn = metin(cocuk(mark, "WellKnownName"))
            graphic = mark.parentNode().toElement()
            boyut = metin(cocuk(graphic, "Size")) if not graphic.isNull() else ""
            # GraphicStroke içindeki işaretin dizilişi: Stroke'un dasharray (işaret + boşluk) ve dashoffset'i
            stroke = graphic.parentNode().parentNode().toElement() if not graphic.isNull() else None
            dizilis = None
            if stroke is not None and not stroke.isNull() and graphic.parentNode().toElement().tagName() == "GraphicStroke":
                dash = [float(v) for v in re.split(r"[\s,]+", _css(stroke, "stroke-dasharray")) if v]
                ofs = _css(stroke, "stroke-dashoffset")
                if dash and sum(dash) > 0:
                    dizilis = (sum(dash), float(ofs) if ofs else 0.0)
                elif boyut:
                    # dasharray yoksa GeoServer işaretleri boyutları kadar aralıkla uç uca dizer.
                    dizilis = (float(boyut), 0.0)
            m = _TTF.match(wkn)
            if m:
                renk = _css(cocuk(mark, "Fill"), "fill") or "#000000"
                isaretler.append(("ttf", m.group(1).strip(), chr(int(m.group(2), 16)),
                                  float(boyut) if boyut else 10.0, renk, dizilis))
            elif wkn.startswith("wkt://"):
                renk = (_css(cocuk(mark, "Stroke"), "stroke") or _css(cocuk(mark, "Fill"), "fill")
                        or kural_rengi or "#000000")
                isaretler.append(("wkt", wkt_svg(wkn[6:], renk), dizilis))
            else:
                isaretler.append(("diger", dizilis))
        out.append((metin(cocuk(rule, "Title")), isaretler))
    return out


def sld_ttf_isaretleri(text: str, aile_esle=None) -> list:
    """Yalnız ttf işaretleri: [(başlık, [(aile, karakter, boyut, renk), ...]), ...]."""
    out = []
    for baslik, isaretler in sld_isaretleri(text):
        out.append((baslik, [((aile_esle or {}).get(i[1], i[1]), i[2], i[3], i[4])
                             for i in isaretler if i[0] == "ttf"]))
    return out


# ---------------------------------------------------------------------------
# MPYY Studio katalog görselleri (eksik merkez sembolleri)
# ---------------------------------------------------------------------------
@lru_cache(maxsize=None)
def _studio_svg_haritasi() -> dict:
    """{"KentselArkeolojikSitAlani.svg": (png yolu, boy/en)} — MPYY Studio kataloğundan."""
    from .eplan_fonts import studio_font_klasoru
    fonts = studio_font_klasoru()
    if fonts is None:
        return {}
    kok = fonts.parents[1]
    katalog = kok / "styles" / "mpyy_detail_catalog"
    try:
        kararlar = json.loads((katalog / "decisions.json").read_text(encoding="utf-8"))
        semboller = json.loads((katalog / "symbols.json").read_text(encoding="utf-8"))["symbols"]
    except (OSError, ValueError, KeyError):
        return {}
    out = {}
    for anahtar, giris in kararlar.get("symbols", {}).items():
        dosya = semboller.get(anahtar, {})
        if not dosya.get("file"):
            continue
        en, boy = (dosya.get("pixels") or [1, 1])[:2]
        for ad in giris.get("svg", []):
            out[ad] = (kok / dosya["file"], boy / en if en else 1.0)
    return out


def eksik_sembol_gorseli(ad: str):
    """("base64:...", boy/en) ya da None."""
    giris = _studio_svg_haritasi().get(ad)
    if not giris or not Path(giris[0]).is_file():
        return None
    return "base64:" + base64.b64encode(Path(giris[0]).read_bytes()).decode("ascii"), giris[1]


# ---------------------------------------------------------------------------
# Sembol düzeltmeleri
# ---------------------------------------------------------------------------
def _daireler(symbol, acc, ust=None):
    """Sembol ağacındaki SimpleMarker katmanları (alt sembol, sıra) — SLD işaretlerinin yerleri."""
    if symbol is None:
        return acc
    for i in range(symbol.symbolLayerCount()):
        layer = symbol.symbolLayer(i)
        if layer.layerType() == "SimpleMarker":
            acc.append((symbol, i, layer, ust))
        if layer.layerType() == "CentroidFill" and hasattr(layer, "setClipPoints"):
            # e-Plan'da merkez sembolü küçük adada da tam görünür; poligonla kırpılmaz.
            layer.setClipPoints(False)
            if hasattr(layer, "setClipOnCurrentPartOnly"):
                layer.setClipOnCurrentPartOnly(False)
        _daireler(layer.subSymbol(), acc, layer)
    return acc


def _font_katmani(daire, aile, karakter, boyut, renk):
    font = QgsFontMarkerSymbolLayer(aile, karakter, boyut, QColor(renk))
    font.setSizeUnit(daire.sizeUnit())
    font.setSizeMapUnitScale(daire.sizeMapUnitScale())
    font.setStrokeWidth(0)
    font.setStrokeColor(QColor(Qt.GlobalColor.transparent))
    font.setOffset(daire.offset())
    font.setOffsetUnit(daire.offsetUnit())
    return font


def _svg_katmani(daire, svg):
    katman = QgsSvgMarkerSymbolLayer(svg, daire.size(), daire.angle())
    katman.setSizeUnit(daire.sizeUnit())
    katman.setSizeMapUnitScale(daire.sizeMapUnitScale())
    katman.setOffset(daire.offset())
    katman.setOffsetUnit(daire.offsetUnit())
    return katman


def _eksik_sembolleri_doldur(symbol) -> int:
    if symbol is None:
        return 0
    sayi = 0
    for i in range(symbol.symbolLayerCount()):
        layer = symbol.symbolLayer(i)
        yol = str(layer.path()) if hasattr(layer, "path") else ""
        if _EKSIK in yol:
            ad = yol.split(_EKSIK, 1)[1].rsplit("/", 1)[-1]
            gorsel = eksik_sembol_gorseli(ad)
            if gorsel and hasattr(layer, "setFixedAspectRatio"):
                layer.setPath(gorsel[0])
                layer.setFixedAspectRatio(gorsel[1])
                layer.setSize(10.0)  # yazı tipi merkez sembolleriyle aynı ölçekte (mm)
                layer.setSizeUnit(_birimler()[1])
            else:  # MPYY Studio kataloğunda da yok: gri soru işareti
                soru = QgsFontMarkerSymbolLayer("DejaVu Sans", "?", layer.size(), QColor("#8a8f96"), layer.angle())
                soru.setSizeUnit(layer.sizeUnit())
                symbol.changeSymbolLayer(i, soru)
            sayi += 1
            continue
        sayi += _eksik_sembolleri_doldur(layer.subSymbol())
    return sayi


def _birimler():
    if hasattr(Qgis, "RenderUnit"):
        return Qgis.RenderUnit.MetersInMapUnits, Qgis.RenderUnit.Millimeters
    from qgis.core import QgsUnitTypes
    return QgsUnitTypes.RenderUnit.RenderMetersInMapUnits, QgsUnitTypes.RenderUnit.RenderMillimeters


def _metre_mm(symbol) -> None:
    """MetersInMapUnits -> Millimeters, aynı sayı (MPYY Studio ile aynı kural)."""
    if symbol is None:
        return
    metre, mm = _birimler()
    for i in range(symbol.symbolLayerCount()):
        layer = symbol.symbolLayer(i)
        if hasattr(layer, "outputUnit") and layer.outputUnit() == metre:
            layer.setOutputUnit(mm)
        if hasattr(layer, "strokeWidthUnit") and layer.strokeWidthUnit() == metre:
            layer.setStrokeWidthUnit(mm)
        _metre_mm(layer.subSymbol())


PLAN_OLCEGI = 5000  # NİP: pafta milimetresi bu ölçekle zemin metresine çevrilir (1 mm = 5 m)


def _metreye(deger: float, birim, olcek: float):
    """Kâğıt birimindeki ölçü (mm ya da punto) -> zemin metresi; çevrilemezse None."""
    if hasattr(Qgis, "RenderUnit"):
        mm_birim, pt_birim, px_birim = Qgis.RenderUnit.Millimeters, Qgis.RenderUnit.Points, Qgis.RenderUnit.Pixels
    else:
        from qgis.core import QgsUnitTypes
        mm_birim, pt_birim, px_birim = (QgsUnitTypes.RenderUnit.RenderMillimeters, QgsUnitTypes.RenderUnit.RenderPoints,
                                        QgsUnitTypes.RenderUnit.RenderPixels)
    if birim == mm_birim:
        return deger * olcek / 1000.0
    if birim == pt_birim:
        return deger * 25.4 / 72.0 * olcek / 1000.0
    if birim == px_birim:  # SLD içe aktarıcısının piksel ölçüleri (96 dpi)
        return deger * 25.4 / 96.0 * olcek / 1000.0
    return None


# MPYY md. 6: sembol büyüklüğü çevre düzeni planında 5 mm, nazım imar planında 7 mm,
# uygulama imar planında 10 mm. NİP: 7 mm (1:5000'de 35 m).
SEMBOL_MM = 7.0
_ISARETLER = ("FontMarker", "SvgMarker", "SimpleMarker", "RasterMarker", "EllipseMarker", "FilledMarker")


def _isaret_olcekle(sembol, hedef: float) -> bool:
    """İşaret sembolünün en büyük katmanı hedef boyuta (zemin metresi) gelecek biçimde bütün
    katmanları aynı oranla ölçekler; katmanlar arası oran ve kaydırmalar korunur."""
    from qgis.PyQt.QtCore import QPointF
    katmanlar = [sembol.symbolLayer(i) for i in range(sembol.symbolLayerCount())]
    katmanlar = [k for k in katmanlar if k.layerType() in _ISARETLER]
    if not katmanlar:
        return False
    en_buyuk = max(k.size() for k in katmanlar)
    if en_buyuk <= 0:
        return False
    oran = hedef / en_buyuk
    for k in katmanlar:
        k.setSize(k.size() * oran)
        k.setOffset(QPointF(k.offset().x() * oran, k.offset().y() * oran))
    return True


def sembol_boyutunu_ayarla(symbol, nokta: bool = False, mm: float = SEMBOL_MM, olcek: float = PLAN_OLCEGI) -> int:
    """Merkez sembollerini (alanın ağırlık merkezindeki işaret) ve nokta sembollerini plan
    kademesinin sembol büyüklüğüne getirir: NİP'te 7 mm, 1:5000'de 35 m. harita_birimine'den
    sonra çağrılır (ölçüler zemin metresinde). ``nokta``: sembolün kendisi bir işaret sembolü."""
    if symbol is None:
        return 0
    hedef = mm * olcek / 1000.0
    if nokta:
        return int(_isaret_olcekle(symbol, hedef))
    sayi = 0
    for i in range(symbol.symbolLayerCount()):
        katman = symbol.symbolLayer(i)
        if katman.layerType() == "CentroidFill" and katman.subSymbol() is not None:
            sayi += int(_isaret_olcekle(katman.subSymbol(), hedef))
    return sayi


YAZI_MM = 3.0  # "PARK" gibi yazı işaretlerinin yazı yüksekliği (paftada)


def _isaret_carp(sembol, oran: float) -> None:
    from qgis.PyQt.QtCore import QPointF
    for i in range(sembol.symbolLayerCount()):
        k = sembol.symbolLayer(i)
        if k.layerType() in _ISARETLER:
            k.setSize(k.size() * oran)
            k.setOffset(QPointF(k.offset().x() * oran, k.offset().y() * oran))


def _merkez_isaretleri(sembol):
    """Sembolün CentroidFill katmanlarının işaret alt sembolleri, katman sırasıyla."""
    out = []
    for i in range(sembol.symbolLayerCount()):
        k = sembol.symbolLayer(i)
        if k.subSymbol() is None:
            continue
        if k.layerType() == "CentroidFill":
            out.append(k.subSymbol())
        else:
            out.extend(_merkez_isaretleri(k.subSymbol()))
    return out


def olcumle_boyutla(renderer, tur: str, kademe: str = "NIP", mm: float = SEMBOL_MM) -> int | None:
    """Merkez sembollerini MPYY Studio'nun ölçtüğü mürekkep boyutlarıyla plan kademesine getirir.

    Studio her merkez işaretinin paftada çizdiği mürekkebi (glif em kutusunun tamamını
    doldurmaz) SLD boyutunda ölçmüştür (styles/mpyy_centre_symbols.json). Resimli işaretin
    kısa kenarı ``mm`` olur (NİP 7 mm); yazı işaretinin (ör. "PARK", eni boyunun iki katından
    uzun) yazı yüksekliği 3 mm olur; 2,5 mm'den küçük işaretler (nokta, küçük kare) olduğu
    gibi kalır. harita_birimine'den sonra çağrılır: oran ölçüye bağlı değildir.
    Tablo yoksa ya da kurallar tabloyla sıra sıra eşleşmezse None döner (yedek yöntem kullanılır).
    """
    try:
        from planx_mpyy_studio.core.centre_symbols import MAX_ASPECT, MIN_SIDE_MM, _table
        girdiler = _table().get(kademe, {}).get(tur)
    except Exception:  # MPYY Studio kurulu değil
        return None
    if not girdiler:
        return None
    if not isinstance(renderer, QgsRuleBasedRenderer):
        return None
    isaretler = [(kural.label(), isaret) for kural in renderer.rootRule().children() if kural.symbol()
                 for isaret in _merkez_isaretleri(kural.symbol())]
    if [k for k, _ in isaretler] != [g["kural"] for g in girdiler]:
        return None
    sayi = 0
    for (_etiket, isaret), girdi in zip(isaretler, girdiler):
        murekkep = girdi.get("murekkep_mm")
        if not murekkep:
            continue
        kisa, uzun = sorted(murekkep)
        if kisa < MIN_SIDE_MM:
            continue
        hedef = YAZI_MM if uzun > MAX_ASPECT * kisa else mm
        _isaret_carp(isaret, hedef / kisa)
        sayi += 1
    return sayi


def _raster_genisligi(katman):
    """Raster dolgunun piksel cinsinden döşeme genişliği (0 ise görüntünün kendi genişliği);
    piksel biriminde değilse None."""
    piksel = Qgis.RenderUnit.Pixels if hasattr(Qgis, "RenderUnit") else 2
    if katman.sizeUnit() != piksel:
        return None
    if katman.width() > 0:
        return katman.width()
    from qgis.PyQt.QtCore import QByteArray
    from qgis.PyQt.QtGui import QImage
    yol = katman.imageFilePath()
    resim = QImage()
    if yol.startswith("base64:"):
        resim.loadFromData(QByteArray.fromBase64(yol[7:].encode("ascii")))
    elif yol:
        resim.load(yol.replace("file:///", ""))
    return resim.width() if not resim.isNull() and resim.width() > 0 else None


def harita_birimine(symbol, olcek: float = PLAN_OLCEGI) -> int:
    """Merkez sembollerini (yazı tipi, SVG, basit işaret) ve sınır desenlerinin işaret aralığını
    kâğıt biriminden (mm, punto, 96 dpi piksel) harita birimine (zemin metresi) çevirir.

    e-Plan SLD'lerinde bu ölçüler pafta milimetresidir; QGIS'te kâğıt biriminde kalınca sembol
    harita yakınlaştıkça değil ekrana göre sabit çizilir: küçük adada taşar, yakın ölçekte
    kaybolur. 1:5000'de 1 mm = 5 m. Çizgi kalınlıkları ve dolgular baskı ölçüsü olarak kalır;
    zaten zemin metresinde olanlara (sit sınırı desenleri) dokunulmaz. Dönüş: çevrilen ölçü sayısı.
    """
    if symbol is None:
        return 0
    metre = _birimler()[0]
    sayi = 0
    for i in range(symbol.symbolLayerCount()):
        katman = symbol.symbolLayer(i)
        tur = katman.layerType()
        if tur in ("FontMarker", "SvgMarker", "SimpleMarker", "RasterMarker", "EllipseMarker", "FilledMarker"):
            m = _metreye(katman.size(), katman.sizeUnit(), olcek)
            if m is not None:
                katman.setSize(m)
                katman.setSizeUnit(metre)
                sayi += 1
            ofs = katman.offset()
            m_x = _metreye(ofs.x(), katman.offsetUnit(), olcek)
            if m_x is not None:
                from qgis.PyQt.QtCore import QPointF
                katman.setOffset(QPointF(m_x, _metreye(ofs.y(), katman.offsetUnit(), olcek)))
                katman.setOffsetUnit(metre)
        elif tur == "PointPatternFill":  # desen işaretleri büyüdüğü için aralıklar da zemin metresi
            for ad in ("distanceX", "distanceY", "displacementX", "displacementY", "offsetX", "offsetY"):
                birim = getattr(katman, ad + "Unit")()
                m = _metreye(getattr(katman, ad)(), birim, olcek)
                if m is not None:
                    getattr(katman, "set" + ad[0].upper() + ad[1:])(m)
                    getattr(katman, "set" + ad[0].upper() + ad[1:] + "Unit")(metre)
                    sayi += 1
        elif tur == "RasterFill":  # e-Plan taraması: görüntü pikseli ekrana sabit döşenirdi
            genislik = _raster_genisligi(katman)
            if genislik is not None:
                katman.setWidth(genislik * 25.4 / 96.0 * olcek / 1000.0)
                katman.setSizeUnit(metre)
                sayi += 1
        elif tur == "LinePatternFill":
            m = _metreye(katman.distance(), katman.distanceUnit(), olcek)
            if m is not None:
                katman.setDistance(m)
                katman.setDistanceUnit(metre)
                sayi += 1
        elif tur == "SVGFill":
            m = _metreye(katman.patternWidth(), katman.patternWidthUnit(), olcek)
            if m is not None:
                katman.setPatternWidth(m)
                katman.setPatternWidthUnit(metre)
                sayi += 1
        elif tur in ("MarkerLine", "HashLine"):
            m = _metreye(katman.interval(), katman.intervalUnit(), olcek)
            if m is not None:
                katman.setInterval(m)
                katman.setIntervalUnit(metre)
                sayi += 1
            m = _metreye(katman.offsetAlongLine(), katman.offsetAlongLineUnit(), olcek)
            if m is not None:
                katman.setOffsetAlongLine(m)
                katman.setOffsetAlongLineUnit(metre)
        sayi += harita_birimine(katman.subSymbol(), olcek)
    return sayi


PIKSEL_MM = 25.4 / 96.0  # SLD içe aktarıcısının pikseli 96 dpi'dır


def _piksel_birimleri():
    if hasattr(Qgis, "RenderUnit"):
        return Qgis.RenderUnit.Pixels, Qgis.RenderUnit.Millimeters
    from qgis.core import QgsUnitTypes
    return QgsUnitTypes.RenderUnit.RenderPixels, QgsUnitTypes.RenderUnit.RenderMillimeters


def pikselden_mm(symbol) -> int:
    """Piksel birimli çizgi kalınlıklarını, ofsetleri ve kesik desenlerini milimetreye çevirir (96 dpi).

    e-Plan SLD'lerinde birimi yazılmamış kalınlıkları QGIS piksel sayar. Piksel aygıta bağlıdır: ekranda
    ~0,26 mm, 300 dpi PNG'de 0,085 mm, PDF'te başka; aynı çizgi her çıktıda başka kalınlıkta basılır.
    Milimetrede ekran görünümü aynı kalır, pafta her biçimde aynı ölçüyle basılır. Dönüş: çevrilen ölçü sayısı.
    """
    if symbol is None:
        return 0
    piksel, mm = _piksel_birimleri()
    from qgis.PyQt.QtCore import QPointF
    sayi = 0
    for i in range(symbol.symbolLayerCount()):
        k = symbol.symbolLayer(i)
        tur = k.layerType()
        if tur == "SimpleLine":
            if k.widthUnit() == piksel:
                k.setWidth(k.width() * PIKSEL_MM)
                k.setWidthUnit(mm)
                sayi += 1
            if k.offsetUnit() == piksel:
                k.setOffset(k.offset() * PIKSEL_MM)
                k.setOffsetUnit(mm)
                sayi += 1
            if k.customDashPatternUnit() == piksel:
                k.setCustomDashVector([v * PIKSEL_MM for v in k.customDashVector()])
                k.setCustomDashPatternUnit(mm)
                sayi += 1
            if hasattr(k, "dashPatternOffsetUnit") and k.dashPatternOffsetUnit() == piksel:
                k.setDashPatternOffset(k.dashPatternOffset() * PIKSEL_MM)
                k.setDashPatternOffsetUnit(mm)
        elif tur in ("MarkerLine", "HashLine"):
            if k.offsetUnit() == piksel:
                k.setOffset(k.offset() * PIKSEL_MM)
                k.setOffsetUnit(mm)
                sayi += 1
        else:
            if hasattr(k, "strokeWidthUnit") and k.strokeWidthUnit() == piksel:
                k.setStrokeWidth(k.strokeWidth() * PIKSEL_MM)
                k.setStrokeWidthUnit(mm)
                sayi += 1
            if tur in ("SimpleFill", "ShapeburstFill", "GradientFill") and k.offsetUnit() == piksel:
                o = k.offset()
                k.setOffset(QPointF(o.x() * PIKSEL_MM, o.y() * PIKSEL_MM))
                k.setOffsetUnit(mm)
                sayi += 1
        sayi += pikselden_mm(k.subSymbol())
    return sayi


TARAMA_SVG = Path(__file__).resolve().parent.parent / "resources" / "tarama_svg.json"


@lru_cache(maxsize=1)
def _tarama_svgleri() -> dict:
    """{(genişlik, yükseklik, piksel crc32): SVG karo}: e-Plan taramalarının vektör karşılıkları
    (tests/_tarama_vektor_uret.py; dosyada [g, y, crc, svg] satırları)."""
    try:
        return {(int(g), int(y), int(c)): svg for g, y, c, svg in json.loads(TARAMA_SVG.read_text(encoding="utf-8"))}
    except (OSError, ValueError, TypeError):
        return {}


_KARO_ANAHTARLARI: dict = {}


def karo_anahtari(png: bytes):
    """(genişlik, yükseklik, crc32) PNG karonun çözülmüş RGBA piksellerinden; tam saydam pikselin rengi sıfır.
    PNG baytları kodlayıcıya göre değişir (Qt5 ile Qt6 aynı görüntüyü başka baytlarla gömer); pikseller değişmez."""
    import zlib

    import numpy as np
    from qgis.PyQt.QtGui import QImage
    img = QImage()
    if not img.loadFromData(png):
        return None
    img = img.convertToFormat(QImage.Format.Format_RGBA8888)
    g, y = img.width(), img.height()
    ptr = img.constBits()
    ptr.setsize(img.sizeInBytes() if hasattr(img, "sizeInBytes") else img.byteCount())
    satir = img.bytesPerLine()
    a = np.frombuffer(bytes(ptr), dtype=np.uint8).reshape(y, satir)[:, :g * 4].reshape(y, g, 4).copy()
    a[a[..., 3] == 0, :3] = 0
    return g, y, zlib.crc32(a.tobytes())


def taramalari_vektore(symbol) -> int:
    """RasterFill taramalarını (96 dpi PNG karo) aynı karonun vektör SVG dolgusuyla değiştirir.

    PNG karo 1/5000'de piksel başına ~0,26 mm'dir; 300 dpi paftada büyütülür, çizgiler bulanık ya da basamaklı
    çıkar. SVG karo her çözünürlükte keskin çizilir; karo genişliği (zemin metresi) ve açı aynı kalır.
    Saydamlığı olan ya da sözlükte bulunmayan karo değişmez. Dönüş: değiştirilen katman sayısı."""
    if symbol is None:
        return 0
    import zlib
    from qgis.core import QgsSVGFillSymbolLayer  # kenar alt sembolü yok: kayıtta ayrı çizgi katmanına dönerdi
    svgler = _tarama_svgleri()
    sayi = 0
    for i in range(symbol.symbolLayerCount()):
        k = symbol.symbolLayer(i)
        if k.layerType() == "RasterFill" and svgler:
            yol = k.imageFilePath()
            svg = None
            if yol.startswith("base64:"):
                imza = zlib.crc32(yol.encode("ascii"))
                if imza not in _KARO_ANAHTARLARI:
                    _KARO_ANAHTARLARI[imza] = karo_anahtari(base64.b64decode(yol[7:]))
                svg = svgler.get(_KARO_ANAHTARLARI[imza])
            if svg is not None and k.opacity() >= 0.999:
                yeni = QgsSVGFillSymbolLayer("base64:" + base64.b64encode(svg.encode("utf-8")).decode("ascii"),
                                             k.width(), k.angle())
                yeni.setPatternWidthUnit(k.sizeUnit() if hasattr(k, "sizeUnit") else k.widthUnit())
                yeni.setPatternWidthMapUnitScale(k.sizeMapUnitScale() if hasattr(k, "sizeMapUnitScale")
                                                 else k.widthMapUnitScale())
                yeni.setEnabled(k.enabled())
                yeni.setLocked(k.isLocked())
                symbol.changeSymbolLayer(i, yeni)
                sayi += 1
                continue
        sayi += taramalari_vektore(k.subSymbol())
    return sayi


def ciktiya_hazirla(symbol) -> int:
    """Çıktı her biçimde aynı ölçüde ve keskin: piksel birimleri milimetreye, PNG taramalar vektöre."""
    return pikselden_mm(symbol) + taramalari_vektore(symbol)


def renderer_ciktiya_hazirla(renderer) -> int:
    """Renderer'ın bütün sembollerinde ciktiya_hazirla (kayıtlı projelerin eski stilleri için de)."""
    return sum(ciktiya_hazirla(h.symbol()) for h in _hedefler(renderer)) if renderer is not None else 0


def _dizilis_uygula(ust, dizilis, daire) -> None:
    """GraphicStroke işaretinin aralığı: içe aktarıcı aralığı 0 bırakır, işaretler üst üste
    basılıp kalın bir çizgi olur. SLD'deki dasharray toplamı aralık, dashoffset kaydırmadır."""
    if ust is None or dizilis is None or ust.layerType() != "MarkerLine":
        return
    aralik, kaydirma = dizilis
    if hasattr(Qgis, "MarkerLinePlacement"):
        ust.setPlacements(Qgis.MarkerLinePlacement.Interval)
    else:
        from qgis.core import QgsTemplatedLineSymbolLayerBase
        ust.setPlacement(QgsTemplatedLineSymbolLayerBase.Placement.Interval)
    ust.setInterval(aralik)
    ust.setIntervalUnit(daire.sizeUnit())
    ust.setOffsetAlongLine(kaydirma)
    ust.setOffsetAlongLineUnit(daire.sizeUnit())


def _bos_kesik_desen(symbol) -> None:
    """İçe aktarıcının ürettiği [0] kesik desenini (görünmeyen ya da bozuk çizgi) düz çizgiye çevirir."""
    if symbol is None:
        return
    for i in range(symbol.symbolLayerCount()):
        layer = symbol.symbolLayer(i)
        if (layer.layerType() == "SimpleLine" and layer.useCustomDashPattern()
                and not any(v > 0 for v in layer.customDashVector())):
            layer.setUseCustomDashPattern(False)
            layer.setPenStyle(Qt.PenStyle.SolidLine)
        _bos_kesik_desen(layer.subSymbol())


def _hedefler(renderer):
    if isinstance(renderer, QgsRuleBasedRenderer):
        return [r for r in renderer.rootRule().descendants() if r.symbol() is not None]
    if hasattr(renderer, "symbol") and renderer.symbol() is not None:
        return [renderer]
    return []


def sld_isaretlerini_uygula(renderer, text: str) -> dict:
    """SLD'den yüklenmiş stilde ttf/wkt işaretlerini, eksik sembolleri ve birimleri düzeltir."""
    kurallar = sld_isaretleri(text)
    hedefler = _hedefler(renderer)
    sayac = {"ttf": 0, "wkt": 0, "eksik": 0}
    if len(hedefler) == len(kurallar):
        eslesme = list(zip(hedefler, (i for _, i in kurallar)))
    else:  # sıra tutmuyorsa başlığa göre
        by_title = {t: i for t, i in kurallar}
        eslesme = [(r, by_title.get(r.label(), [])) for r in hedefler if hasattr(r, "label")]
    for hedef, isaretler in eslesme:
        for (sym, idx, daire, ust), isaret in zip(_daireler(hedef.symbol(), []), isaretler):
            _dizilis_uygula(ust, isaret[-1], daire)
            if isaret[0] == "ttf":
                sym.changeSymbolLayer(idx, _font_katmani(daire, *isaret[1:5]))
                sayac["ttf"] += 1
            elif isaret[0] == "wkt" and isaret[1]:
                sym.changeSymbolLayer(idx, _svg_katmani(daire, isaret[1]))
                sayac["wkt"] += 1
    for hedef in hedefler:
        sayac["eksik"] += _eksik_sembolleri_doldur(hedef.symbol())
        _bos_kesik_desen(hedef.symbol())
        _metre_mm(hedef.symbol())
        harita_birimine(hedef.symbol())
    return sayac


def ttf_isaretlerini_uygula(renderer, text: str, aile_esle=None) -> int:
    """Geriye dönük ad: bütün düzeltmeleri uygular, çevrilen ttf sayısını döndürür."""
    return sld_isaretlerini_uygula(renderer, text)["ttf"]
