# -*- coding: utf-8 -*-
"""Nazım İmar Planı ölçeği (1/5.000, 1/10.000, 1/25.000): sembol, etiket ve pafta uyumu.

MPYY Ek-1e NİP kataloğundaki pafta milimetreleri harita birimine (zemin metresi) çevrilir:
1/5.000'de 1 mm = 5 m, 1/10.000'de 10 m, 1/25.000'de 25 m. Kâğıt birimindeki (mm) ince
çizgiler her baskı ölçeğinde aynı milimetre kalır; yalnız harita birimli (MetersInMapUnits,
MapUnits) merkez sembolleri, taramalar, sınır desenleri, sınır yazıları ve ada numaraları
ölçek oranıyla büyür ya da küçülür.

Varsayılan ölçek 1/5.000'dir: eski projeler ve ölçek belirtmeyen çağrılar eskisi gibi çalışır.
"""
from __future__ import annotations

import contextlib
import os
import re
import sqlite3
from pathlib import Path

VARSAYILAN_OLCEK = 5000
PLAN_OLCEKLERI = (5000, 10000, 25000)
OLCEK_OZELLIGI = ("pln3113_nip", "plan_olcegi")
KATMAN_OLCEK_OZELLIGI = "nip/plan_olcegi"
OLCEK_DEGISKENI = "nip_plan_olcegi"

_QML_OLCEK = re.compile(r'key="nip/plan_olcegi"\s+value="(\d+)"')
_VARSAYILAN_DOSYA = re.compile(r"^1_(\d+)_Nazim_Imar_Plani\.gpkg$", re.IGNORECASE)
_ISARETLER = ("FontMarker", "SvgMarker", "SimpleMarker", "RasterMarker", "EllipseMarker", "FilledMarker")


def olcek_gecerli(olcek, varsayilan: int = VARSAYILAN_OLCEK) -> int:
    """Pozitif tam sayı ölçek paydası; geçersiz ya da boşsa varsayılan (5000)."""
    if olcek is None or isinstance(olcek, bool):
        return int(varsayilan)
    try:
        deger = int(round(float(olcek)))
    except (TypeError, ValueError):
        return int(varsayilan)
    return deger if deger > 0 else int(varsayilan)


def olcek_etiketi(olcek: int) -> str:
    """Türkçe binlik noktalı ölçek yazısı: 5000 -> '1/5.000', 25000 -> '1/25.000'."""
    n = olcek_gecerli(olcek)
    return f"1/{n:,}".replace(",", ".")


def yol_genislik_en_uzak_olcek(olcek: int = VARSAYILAN_OLCEK) -> int:
    """Yol genişlik sembolünün görüneceği en uzak ölçek (1/5.000'de 15.000, 1/25.000'de 75.000)."""
    return max(15000, olcek_gecerli(olcek) * 3)


def ultra_detay_olcegi_hesapla(olcek: int = VARSAYILAN_OLCEK) -> int:
    """Ultra taslak kipinde yol platformu ve ada kenarı gizleme sınırı (1/5.000'de 10.000)."""
    return max(10000, olcek_gecerli(olcek) * 2)


def varsayilan_dosya_adi(olcek: int = VARSAYILAN_OLCEK) -> str:
    """Seçilen ölçeğe göre varsayılan GeoPackage dosya adı."""
    return f"1_{olcek_gecerli(olcek)}_Nazim_Imar_Plani.gpkg"


def varsayilan_dosya_guncelle(mevcut_yol: str, yeni_olcek: int) -> str:
    """Kullanıcı dosya adını değiştirmediyse yalnız ölçek kısmını günceller."""
    if not mevcut_yol:
        return mevcut_yol
    p = Path(mevcut_yol)
    if not _VARSAYILAN_DOSYA.match(p.name):
        return mevcut_yol
    yeni = str(p.with_name(varsayilan_dosya_adi(yeni_olcek)))
    return yeni.replace("\\", "/") if "/" in mevcut_yol and "\\" not in mevcut_yol else yeni


def gpkg_kayitli_olcek(path: str) -> int | None:
    """GeoPackage'ın kayıtlı plan ölçeği: mpyy_metadata.plan_olcegi; mpyy_metadata olup bu sütun
    yoksa dosya ölçek desteğinden (1.15.4) önce kurulmuştur ve kaydedilmiş stildeki ölçek, o da
    yoksa 1/5.000 geçerlidir (o sürümlerde yalnız 1/5.000 vardı). mpyy_metadata yoksa None."""
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    with contextlib.suppress(Exception):
        con = sqlite3.connect(f"{p.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            sutunlar = {r[1] for r in con.execute("PRAGMA table_info('mpyy_metadata')").fetchall()}
            if "plan_olcegi" in sutunlar:
                satir = con.execute("SELECT plan_olcegi FROM mpyy_metadata LIMIT 1").fetchone()
                if satir and satir[0] is not None:
                    deger = olcek_gecerli(satir[0], 0)
                    if deger > 0:
                        return deger
            elif sutunlar:
                satir = None
                with contextlib.suppress(sqlite3.Error):
                    satir = con.execute(
                        "SELECT styleQML FROM layer_styles WHERE styleQML LIKE '%nip/plan_olcegi%' LIMIT 1"
                    ).fetchone()
                m = _QML_OLCEK.search(satir[0]) if satir and satir[0] else None
                return olcek_gecerli(m.group(1)) if m else VARSAYILAN_OLCEK
        finally:
            con.close()
    return None


def gpkg_olcegi_yaz(path: str, olcek: int) -> bool:
    """GeoPackage'ın mpyy_metadata.plan_olcegi değerini günceller; sütun yoksa ekler."""
    if not path or not Path(path).is_file():
        return False
    deger = olcek_gecerli(olcek)
    try:
        con = sqlite3.connect(path, timeout=5)
        try:
            sutunlar = {r[1] for r in con.execute("PRAGMA table_info('mpyy_metadata')").fetchall()}
            if not sutunlar:
                return False
            if "plan_olcegi" not in sutunlar:
                con.execute("ALTER TABLE mpyy_metadata ADD COLUMN plan_olcegi INTEGER NOT NULL DEFAULT 5000")
            cur = con.execute("UPDATE mpyy_metadata SET plan_olcegi = ?", (deger,))
            con.commit()
            return cur.rowcount > 0
        finally:
            con.close()
    except Exception:
        return False


def gpkg_olcegi(path: str) -> int:
    """GeoPackage'ın mpyy_metadata tablosuna kayıtlı plan ölçeği; yoksa 5000."""
    if not path:
        return VARSAYILAN_OLCEK
    kayitli = gpkg_kayitli_olcek(path)
    if kayitli is not None:
        return kayitli
    p = Path(path)
    if not p.is_file():
        return VARSAYILAN_OLCEK
    with contextlib.suppress(Exception):
        con = sqlite3.connect(f"{p.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            satir = con.execute(
                "SELECT styleQML FROM layer_styles WHERE styleQML LIKE '%nip/plan_olcegi%' LIMIT 1"
            ).fetchone()
        finally:
            con.close()
        if satir and satir[0]:
            m = _QML_OLCEK.search(satir[0])
            if m:
                return olcek_gecerli(m.group(1))
    return VARSAYILAN_OLCEK


# ---------------------------------------------------------------------------
# Proje ve katman ölçeği (QGIS)
# ---------------------------------------------------------------------------
def _harita_birimleri() -> tuple:
    from qgis.core import Qgis
    if hasattr(Qgis, "RenderUnit"):
        return (Qgis.RenderUnit.MetersInMapUnits, Qgis.RenderUnit.MapUnits)
    from qgis.core import QgsUnitTypes
    return (QgsUnitTypes.RenderUnit.RenderMetersInMapUnits, QgsUnitTypes.RenderUnit.RenderMapUnits)


def _plan_katmanlari(project=None) -> list:
    from qgis.core import QgsProject, QgsVectorLayer
    from .nip_birlesik import SINIF_PROPERTY
    from .nip_workspace import MPYY_TYPE_PROPERTY
    project = project or QgsProject.instance()
    return [
        lyr for lyr in project.mapLayers().values()
        if isinstance(lyr, QgsVectorLayer)
        and (lyr.customProperty(SINIF_PROPERTY) or lyr.customProperty(MPYY_TYPE_PROPERTY))
    ]


def _katman_gpkg_yolu(layer) -> str:
    if layer is None or not hasattr(layer, "providerType") or layer.providerType() != "ogr":
        return ""
    kaynak = (layer.source() or "").split("|", 1)[0]
    return kaynak if kaynak.lower().endswith(".gpkg") else ""


def _proje_plan_gpkgleri(project=None) -> list[str]:
    """Projedeki plan katmanlarının benzersiz GeoPackage yolları (katman sırasıyla)."""
    yollar = []
    gorulen = set()
    for lyr in _plan_katmanlari(project):
        gpkg = _katman_gpkg_yolu(lyr)
        if not gpkg:
            continue
        anahtar = os.path.normcase(os.path.abspath(gpkg))
        if anahtar not in gorulen:
            gorulen.add(anahtar)
            yollar.append(gpkg)
    return yollar


def proje_veritabani_olcegi(project=None) -> int | None:
    """Projedeki ilk plan katmanının GeoPackage'ında kayıtlı ölçek; yoksa None."""
    for gpkg in _proje_plan_gpkgleri(project):
        kayitli = gpkg_kayitli_olcek(gpkg)
        if kayitli is not None:
            return kayitli
    return None


def katman_olcegi(layer, project=None) -> int:
    """Katmana kayıtlı plan ölçeği; yoksa GeoPackage/proje ölçeği, o da yoksa 5000."""
    if layer is not None:
        v = layer.customProperty(KATMAN_OLCEK_OZELLIGI)
        if v is not None and str(v).strip() != "":
            deger = olcek_gecerli(v, 0)
            if deger > 0:
                return deger
        gpkg = _katman_gpkg_yolu(layer)
        if gpkg:
            deger = gpkg_olcegi(gpkg)
            if deger != VARSAYILAN_OLCEK:
                return deger
    if project is not None:
        return proje_olcegi(project)
    return VARSAYILAN_OLCEK


def proje_olcegi(project=None) -> int:
    """Projenin plan ölçeği: proje ayarı -> yüklü plan katmanı -> varsayılan (5000)."""
    from qgis.core import QgsProject
    project = project or QgsProject.instance()
    val, ok = project.readNumEntry(*OLCEK_OZELLIGI, 0)
    if ok and val > 0:
        return olcek_gecerli(val)
    for lyr in _plan_katmanlari(project):
        deger = katman_olcegi(lyr)
        if deger != VARSAYILAN_OLCEK:
            return deger
    return VARSAYILAN_OLCEK


def proje_olcegi_yaz(olcek: int, project=None, kirli_koru: bool = False) -> int:
    """Projenin plan ölçeğini ve ifade değişkenini yazar."""
    from qgis.core import QgsExpressionContextUtils, QgsProject
    project = project or QgsProject.instance()
    deger = olcek_gecerli(olcek)
    kirli = project.isDirty() if kirli_koru else True
    project.writeEntry(*OLCEK_OZELLIGI, deger)
    QgsExpressionContextUtils.setProjectVariable(project, OLCEK_DEGISKENI, deger)
    if kirli_koru and not kirli:
        project.setDirty(False)
    return deger


# ---------------------------------------------------------------------------
# Sembol, renderer ve etiket ölçekleme (yalnız harita birimleri)
# ---------------------------------------------------------------------------
def _nokta_olcekle(nokta, oran: float):
    from qgis.PyQt.QtCore import QPointF
    return QPointF(nokta.x() * oran, nokta.y() * oran)


def sembol_harita_birimi_olcekle(symbol, oran: float) -> int:
    """Semboldeki harita birimli (MetersInMapUnits / MapUnits) bütün ölçüleri ``oran`` ile çarpar.

    Kâğıt birimindeki (mm, punto, piksel) çizgi kalınlıkları ve dolgulara dokunulmaz.
    Dönüş: ölçeklenen ölçü sayısı.
    """
    if symbol is None or abs(oran - 1.0) < 1e-9 or oran <= 0:
        return 0
    birimler = _harita_birimleri()
    sayi = 0
    for i in range(symbol.symbolLayerCount()):
        k = symbol.symbolLayer(i)
        tur = k.layerType()
        if tur in _ISARETLER:
            if k.sizeUnit() in birimler:
                k.setSize(k.size() * oran)
                sayi += 1
            if k.offsetUnit() in birimler:
                k.setOffset(_nokta_olcekle(k.offset(), oran))
                sayi += 1
            if hasattr(k, "strokeWidthUnit") and k.strokeWidthUnit() in birimler:
                k.setStrokeWidth(k.strokeWidth() * oran)
                sayi += 1
        elif tur == "SimpleLine":
            if k.widthUnit() in birimler:
                k.setWidth(k.width() * oran)
                sayi += 1
            if k.offsetUnit() in birimler:
                k.setOffset(k.offset() * oran)
                sayi += 1
            if k.useCustomDashPattern() and k.customDashPatternUnit() in birimler:
                vektor = k.customDashVector()
                if vektor:
                    k.setCustomDashVector([v * oran for v in vektor])
                    sayi += 1
            if hasattr(k, "dashPatternOffsetUnit") and k.dashPatternOffsetUnit() in birimler:
                k.setDashPatternOffset(k.dashPatternOffset() * oran)
                sayi += 1
        elif tur == "SimpleFill":
            if k.strokeWidthUnit() in birimler:
                k.setStrokeWidth(k.strokeWidth() * oran)
                sayi += 1
            if k.offsetUnit() in birimler:
                k.setOffset(_nokta_olcekle(k.offset(), oran))
                sayi += 1
        elif tur == "PointPatternFill":
            for ad in ("distanceX", "distanceY", "displacementX", "displacementY", "offsetX", "offsetY"):
                if getattr(k, ad + "Unit")() in birimler:
                    getattr(k, "set" + ad[0].upper() + ad[1:])(getattr(k, ad)() * oran)
                    sayi += 1
        elif tur == "RasterFill":
            if k.sizeUnit() in birimler:
                k.setWidth(k.width() * oran)
                sayi += 1
            if k.offsetUnit() in birimler:
                k.setOffset(_nokta_olcekle(k.offset(), oran))
                sayi += 1
        elif tur == "LinePatternFill":
            if k.distanceUnit() in birimler:
                k.setDistance(k.distance() * oran)
                sayi += 1
            if k.offsetUnit() in birimler:
                k.setOffset(k.offset() * oran)
                sayi += 1
        elif tur == "SVGFill":
            if k.patternWidthUnit() in birimler:
                k.setPatternWidth(k.patternWidth() * oran)
                sayi += 1
        elif tur in ("MarkerLine", "HashLine"):
            if k.intervalUnit() in birimler:
                k.setInterval(k.interval() * oran)
                sayi += 1
            if k.offsetAlongLineUnit() in birimler:
                k.setOffsetAlongLine(k.offsetAlongLine() * oran)
                sayi += 1
            if k.offsetUnit() in birimler:
                k.setOffset(k.offset() * oran)
                sayi += 1
            if tur == "HashLine" and hasattr(k, "hashLengthUnit") and k.hashLengthUnit() in birimler:
                k.setHashLength(k.hashLength() * oran)
                sayi += 1
        sayi += sembol_harita_birimi_olcekle(k.subSymbol(), oran)
    return sayi


def renderer_olcekle(renderer, eski_olcek: int, yeni_olcek: int) -> int:
    """Renderer'ın harita birimli bütün sembollerini ve yol genişlik sembolü sınırını yeni ölçeğe taşır."""
    from qgis.core import QgsRuleBasedRenderer
    from .sld_font_markers import _hedefler
    from .yol_genislik_sembolu import SEMBOL_ETIKETI

    eski = olcek_gecerli(eski_olcek)
    yeni = olcek_gecerli(yeni_olcek)
    if renderer is None or eski == yeni:
        return 0
    oran = yeni / float(eski)
    sayi = 0
    for hedef in _hedefler(renderer):
        sayi += sembol_harita_birimi_olcekle(hedef.symbol(), oran)
    if isinstance(renderer, QgsRuleBasedRenderer):
        en_uzak = float(yol_genislik_en_uzak_olcek(yeni))
        for kural in renderer.rootRule().descendants():
            if kural.label() == SEMBOL_ETIKETI and kural.minimumScale() > 0:
                kural.setMinimumScale(en_uzak)
                sayi += 1
    return sayi


def _pal_olcekle(ayar, oran: float, birimler: tuple) -> int:
    from qgis.core import QgsPalLayerSettings
    degisen = 0
    dd = ayar.dataDefinedProperties() if hasattr(ayar, "dataDefinedProperties") else None
    boyut_ifadeli = bool(dd is not None and dd.isActive(QgsPalLayerSettings.Property.Size))
    fmt = ayar.format()
    if not boyut_ifadeli and fmt.sizeUnit() in birimler:
        fmt.setSize(fmt.size() * oran)
        degisen += 1
    buf = fmt.buffer()
    if buf.enabled() and buf.sizeUnit() in birimler:
        buf.setSize(buf.size() * oran)
        fmt.setBuffer(buf)
        degisen += 1
    if degisen:
        ayar.setFormat(fmt)
    if getattr(ayar, "repeatDistance", 0) > 0 and ayar.repeatDistanceUnit in birimler:
        ayar.repeatDistance = ayar.repeatDistance * oran
        degisen += 1
    return degisen


def etiketleme_olcekle(layer, eski_olcek: int, yeni_olcek: int) -> int:
    """Katmanın harita birimli etiket boyutlarını, tekrar aralıklarını ve sembol ölçek sınırını günceller."""
    from qgis.core import QgsPalLayerSettings, QgsRuleBasedLabeling, QgsVectorLayerSimpleLabeling
    from .yol_genislik_sembolu import SEMBOL_ETIKETI

    eski = olcek_gecerli(eski_olcek)
    yeni = olcek_gecerli(yeni_olcek)
    if layer is None or not layer.labelsEnabled() or layer.labeling() is None or eski == yeni:
        return 0
    oran = yeni / float(eski)
    birimler = _harita_birimleri()
    en_uzak = float(yol_genislik_en_uzak_olcek(yeni))
    etiketleme = layer.labeling()
    degisen = 0
    if isinstance(etiketleme, QgsRuleBasedLabeling):
        kok = etiketleme.rootRule().clone()
        for kural in kok.descendants():
            aciklama = kural.description() or ""
            if aciklama.startswith(SEMBOL_ETIKETI):
                if kural.minimumScale() > 0:
                    kural.setMinimumScale(en_uzak)
                    degisen += 1
                continue
            ayar = kural.settings()
            if ayar is not None:
                kopya = QgsPalLayerSettings(ayar)
                d = _pal_olcekle(kopya, oran, birimler)
                if d:
                    kural.setSettings(kopya)
                    degisen += d
        if degisen:
            layer.setLabeling(QgsRuleBasedLabeling(kok))
    elif isinstance(etiketleme, QgsVectorLayerSimpleLabeling):
        ayar = QgsPalLayerSettings(etiketleme.settings())
        degisen = _pal_olcekle(ayar, oran, birimler)
        if degisen:
            layer.setLabeling(QgsVectorLayerSimpleLabeling(ayar))
    return degisen


def plan_olcegini_uygula(olcek: int, project=None, veritabanina_yaz: bool = False) -> int:
    """Projenin plan ölçeğini değiştirir ve açık MPYY plan katmanlarının stil/etiketlerini günceller.

    Birleşik şemada daraltılmış stil yeni ölçeğin tam_renderer'ından yenilenir; resmî MPYY 1.1.7
    katmanlarında harita birimli ölçüler eski/yeni ölçek oranıyla ölçeklenir. ``veritabanina_yaz``
    True ise açık plan katmanlarının GeoPackage'larındaki ``mpyy_metadata.plan_olcegi`` alanı da
    yeni ölçeğe güncellenir. Dönüş: güncellenen plan katmanı sayısı.
    """
    from qgis.core import QgsProject
    from .nip_birlesik import SINIF_PROPERTY, _LEJANT_DURUM, lejant_daralt

    project = project or QgsProject.instance()
    yeni = proje_olcegi_yaz(olcek, project)
    guncellenen = 0
    for lyr in _plan_katmanlari(project):
        eski = katman_olcegi(lyr)
        sinif = lyr.customProperty(SINIF_PROPERTY)
        if eski == yeni:
            lyr.setCustomProperty(KATMAN_OLCEK_OZELLIGI, yeni)
            continue
        if sinif:
            lyr.setCustomProperty(KATMAN_OLCEK_OZELLIGI, yeni)
            _LEJANT_DURUM.pop(lyr.id(), None)
            lejant_daralt(lyr)
            etiketleme_olcekle(lyr, eski, yeni)
            lyr.triggerRepaint()
        else:
            renderer_olcekle(lyr.renderer(), eski, yeni)
            etiketleme_olcekle(lyr, eski, yeni)
            lyr.setCustomProperty(KATMAN_OLCEK_OZELLIGI, yeni)
            lyr.triggerRepaint()
        guncellenen += 1
    if veritabanina_yaz:
        for gpkg in _proje_plan_gpkgleri(project):
            gpkg_olcegi_yaz(gpkg, yeni)
    return guncellenen


def veritabani_olcegini_uygula(project=None) -> int | None:
    """Açık planın GeoPackage'ındaki kayıtlı ölçeği proje ve katmanlarla eşitler.

    Farklı GeoPackage'lar farklı ölçekteyse ilk plan katmanınınki esas alınır. Kayıtlı ölçek
    katman ya da proje ölçeğinden farklıysa ``plan_olcegini_uygula`` çağrılır ve düzeltilen ölçek
    döndürülür; kayıt yoksa ya da zaten uyumluysa None döner.
    """
    from qgis.core import QgsProject

    project = project or QgsProject.instance()
    katmanlar = _plan_katmanlari(project)
    if not katmanlar:
        return None
    kayitli = proje_veritabani_olcegi(project)
    if kayitli is None:
        return None
    farkli = proje_olcegi(project) != kayitli or any(katman_olcegi(lyr) != kayitli for lyr in katmanlar)
    if not farkli:
        return None
    plan_olcegini_uygula(kayitli, project)
    return kayitli
