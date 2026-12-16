# -*- coding: utf-8 -*-
"""Planlama birimleri: mahalle, alt bölge ve bölge poligonları ile birim başına bilanço.

Birimler plan GeoPackage'ında MPYY dışı bir tabloda durur (``pln_planlama_birimi``); e-Plan
aktarımı ve e-Plan ön denetimi yalnız MPYY tablolarını (birleşik şemada nip_alan / nip_cizgi /
nip_nokta, resmî şemada XSD tür tabloları) okuduğu için birimler e-Plan'a gitmez. Plan bir
GeoPackage'da değilse birim katmanı bellekte açılır.

Birim elle çizilir ya da seçili adalardan türetilir: seçili adalar ile aralarındaki yol platformu
tek poligon olur: morfolojik kapanış (dışa ve içe tampon) ile birbirine 2 x boşluk mesafesindeki her
iki seçili adanın dışbükey zarfı (aradaki yol ve köşe yuvarlatmalı kavşak ağızları; seçilmemiş bir
adaya değen zarf alınmaz). Sonuç seçili adaların dışbükey zarfını ve seçilmemiş adaları aşmaz.

Numaralama ada numaralandırmasının sıra kuralını izler (ada_no._sira: birim boyunun yarısı
yüksekliğindeki yatay şeritler içinde soldan sağa, yukarıdan aşağıya).

Birim bilançosu: her ada en çok örtüştüğü birime atanır; yol platformu birimlerle kesilerek
bölüşülür (üst üste binen birimlerde önce numarası küçük olan alır). Hiçbir birime düşmeyen alan
"Birim dışı" satırındadır; satırların toplamı plan bilançosunun toplamına eşittir. Konut
nüfusu plan_bilancosu'ndan gelir (brüt yapı alanı payı birim içinde dağıtılır).
"""
from __future__ import annotations

import re

from qgis.core import QgsFeatureRequest, QgsGeometry, QgsProject, QgsVectorLayer

TABLO = "pln_planlama_birimi"
OZELLIK = "pln3113_planlama_birimi"
KATMAN_ADI = "Planlama birimleri"
TURLER = ("Mahalle", "Alt bölge", "Bölge")
BIRIM_DISI = "Birim dışı"
FONKSIYONSUZ = "FONKSİYONU SEÇİLMEMİŞ"
YOL = "YOL (PLATFORM)"
# Kapanış yarıçapı ayarı (m); boşsa plandaki en geniş yolun yarısı + 1 m.
BOSLUK_AYARI = "pln3113_nip/planlama_birimi/bosluk"
EN_AZ_BOSLUK, EN_COK_BOSLUK, VARSAYILAN_BOSLUK = 5.0, 40.0, 16.0


# ---------------------------------------------------------------------------
# Katman
# ---------------------------------------------------------------------------
BIRIM_ADI_PARCALARI = ("birim", "mahalle", "bölge")


def birim_adayi_mi(katman) -> bool:
    """Plan bilançosunun planlama birimi kutusunda seçilebilir mi? Evet: eklentinin planlama birimi katmanı,
    ``BirimNo`` alanı ya da ``Adi`` ile ``Turu`` alanları olan poligon katman, adında birim / mahalle / bölge
    geçen poligon katman. Plan blokları gibi başka poligonlar (mevcut durum, çalışma alanı sınırı ...) hayır."""
    from .tire_constants import norm_tr
    if not isinstance(katman, QgsVectorLayer):
        return False
    if katman.customProperty(OZELLIK):
        return True
    alanlar = {norm_tr(a) for a in katman.fields().names()}
    if "BIRIMNO" in alanlar or {"ADI", "TURU"} <= alanlar:
        return True
    ad = norm_tr(katman.name())
    return any(norm_tr(p) in ad for p in BIRIM_ADI_PARCALARI)


def _plan_katmani(project):
    """Planın GeoPackage'ını ve KRS'sini veren katman: birleşik alan ya da resmî Yolorta."""
    from .nip_birlesik import birlesik_katman
    from .nip_workspace import find_mpyy_layer
    return birlesik_katman("alan", project) or find_mpyy_layer("Yolorta", project) \
        or birlesik_katman("cizgi", project)


def _gpkg(katman) -> str | None:
    if katman is None or katman.providerType() != "ogr":
        return None
    yol = katman.source().split("|")[0]
    return yol if yol.lower().endswith(".gpkg") else None


def _tablo_ac(gpkg: str, crs) -> bool:
    from qgis.core import QgsCoordinateTransformContext, QgsField, QgsFields, QgsVectorFileWriter, QgsWkbTypes

    from .ada_hafizasi import gpkg_tablosu_var
    from .compat import FIELD_STRING
    if gpkg_tablosu_var(gpkg, TABLO):
        return False  # tablo var ama açılamadı: kullanıcının çizdiği birimler silinmesin
    alanlar = QgsFields()
    alanlar.append(QgsField("BirimNo", FIELD_STRING, len=20))
    alanlar.append(QgsField("Adi", FIELD_STRING, len=120))
    alanlar.append(QgsField("Turu", FIELD_STRING, len=20))
    alanlar.append(QgsField("Aciklama", FIELD_STRING, len=254))
    secenek = QgsVectorFileWriter.SaveVectorOptions()
    secenek.driverName = "GPKG"
    secenek.layerName = TABLO
    secenek.layerOptions = ["SPATIAL_INDEX=YES"]
    secenek.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
    yazici = QgsVectorFileWriter.create(gpkg, alanlar, QgsWkbTypes.Type.MultiPolygon, crs,
                                        QgsCoordinateTransformContext(), secenek)
    if yazici is None or yazici.hasError() != QgsVectorFileWriter.WriterError.NoError:
        return False
    del yazici
    return True


def _bellek_katmani(crs):
    katman = QgsVectorLayer("MultiPolygon?field=BirimNo:string(20)&field=Adi:string(120)"
                            "&field=Turu:string(20)&field=Aciklama:string(254)", KATMAN_ADI, "memory")
    katman.setCrs(crs)
    return katman


def stil_kur(katman) -> None:
    """Saydam dolgu, kesikli mor sınır; etiket "BirimNo Adi"."""
    from qgis.core import (QgsFillSymbol, QgsPalLayerSettings, QgsSingleSymbolRenderer, QgsTextBufferSettings,
                           QgsTextFormat, QgsVectorLayerSimpleLabeling)
    from qgis.PyQt.QtGui import QColor, QFont
    sembol = QgsFillSymbol.createSimple({"color": "124,58,237,25", "outline_color": "#7c3aed",
                                         "outline_width": "0.8", "outline_style": "dash"})
    katman.setRenderer(QgsSingleSymbolRenderer(sembol))
    ayar = QgsPalLayerSettings()
    ayar.isExpression = True
    ayar.fieldName = "trim(coalesce(\"BirimNo\", '') || ' ' || coalesce(\"Adi\", ''))"
    fmt = QgsTextFormat()
    fmt.setFont(QFont("Arial"))
    fmt.setSize(10)
    fmt.setColor(QColor(91, 33, 182))
    hale = QgsTextBufferSettings()
    hale.setEnabled(True)
    hale.setSize(1.0)
    hale.setColor(QColor(255, 255, 255))
    fmt.setBuffer(hale)
    ayar.setFormat(fmt)
    katman.setLabeling(QgsVectorLayerSimpleLabeling(ayar))
    katman.setLabelsEnabled(True)


def birim_katmani(kaynak=None, olustur: bool = True):
    """Planlama birimi katmanı. ``kaynak``: plan GeoPackage yolu ya da proje (varsayılan: etkin proje).

    Projede varsa o döner. Yoksa plan GeoPackage'ında tablo varsa yüklenir; yoksa ve ``olustur``
    ise tablo açılır. Plan GeoPackage'da değilse (``olustur`` ise) bellek katmanı açılır.
    Katman stillenir ve projeye eklenir. Bulunamazsa None."""
    if isinstance(kaynak, str):
        gpkg, project = kaynak, QgsProject.instance()
    else:
        project = kaynak or QgsProject.instance()
        gpkg = None
    for katman in project.mapLayers().values():
        if isinstance(katman, QgsVectorLayer) and katman.customProperty(OZELLIK):
            if gpkg is None or _gpkg(katman) in (None, gpkg):
                return katman
    for katman in project.mapLayers().values():
        if isinstance(katman, QgsVectorLayer) and katman.providerType() == "ogr" \
                and re.search(rf"\|layername={TABLO}(\||$)", katman.source()) \
                and (gpkg is None or _gpkg(katman) == gpkg):
            katman.setCustomProperty(OZELLIK, True)
            return katman
    plan = _plan_katmani(project)
    if gpkg is None:
        gpkg = _gpkg(plan)
    crs = plan.crs() if plan is not None else project.crs()
    if gpkg is None:
        if not olustur:
            return None
        katman = _bellek_katmani(crs)
    else:
        katman = QgsVectorLayer(f"{gpkg}|layername={TABLO}", KATMAN_ADI, "ogr")
        if not katman.isValid():
            if not olustur or not _tablo_ac(gpkg, crs):
                return None
            katman = QgsVectorLayer(f"{gpkg}|layername={TABLO}", KATMAN_ADI, "ogr")
            if not katman.isValid():
                return None
    katman.setCustomProperty(OZELLIK, True)
    stil_kur(katman)
    project.addMapLayer(katman)
    return katman


# ---------------------------------------------------------------------------
# Seçili adalardan birim
# ---------------------------------------------------------------------------
def varsayilan_bosluk(project=None) -> float:
    """Kapanış yarıçapı: ayar varsa o; yoksa plandaki en geniş yolun yarısı + 1 m (5-40 m)."""
    from qgis.core import QgsSettings
    try:
        ayar = float(QgsSettings().value(BOSLUK_AYARI, 0.0) or 0.0)
    except (TypeError, ValueError):
        ayar = 0.0
    if ayar > 0:
        return ayar
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    project = project or QgsProject.instance()
    if project is not QgsProject.instance():
        return VARSAYILAN_BOSLUK
    yollar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        return VARSAYILAN_BOSLUK
    en_genis = 0.0
    yolorta = yollar["Yolorta"]
    if yolorta.fields().indexOf("YolGenisligi") < 0:
        return VARSAYILAN_BOSLUK
    # Yalnız genişlik okunur: bütün sütunlar Kontrol sanal alanını hesaplatır.
    adlar = [a for a in ("YolGenisligi", "mpyy_tur") if yolorta.fields().indexOf(a) >= 0]
    istek = QgsFeatureRequest().setSubsetOfAttributes(adlar, yolorta.fields())
    istek.setFlags(istek.flags() | QgsFeatureRequest.Flag.NoGeometry)  # alt küme bayrağı korunur
    for f in yolorta.getFeatures(istek):
        try:
            en_genis = max(en_genis, float(f["YolGenisligi"] or 0.0))
        except (KeyError, TypeError, ValueError):
            continue
    if en_genis <= 0:
        return VARSAYILAN_BOSLUK
    return min(EN_COK_BOSLUK, max(EN_AZ_BOSLUK, en_genis / 2.0 + 1.0))


def secili_adalardan_birim(ada_katmanlari, secili, bosluk: float | None = None) -> QgsGeometry:
    """Seçili adalar ve aralarındaki yol platformu tek poligon (kapanış).

    ``ada_katmanlari``: adaların katmanları (plan_araclari.ada_katmanlari); ``secili``:
    [(katman, [fid])]. Sonuç ilk seçili katmanın KRS'sinde; adaların dışbükey zarfını ve
    seçilmemiş adaları aşmaz. ``bosluk``: kapanış yarıçapı (m), en çok 2 x bosluk genişliğindeki
    yollar kapanır."""
    from qgis.core import QgsCoordinateTransform

    from . import plan_araclari as pa
    from .compat import CAP_FLAT, JOIN_MITER
    from .mpyy_road import _alt, _polygonal, hassas_fark
    secili = [(k, list(fidler)) for k, fidler in secili if fidler]
    if not secili:
        raise ValueError("Önce birim olacak adaları seçin.")
    krs = secili[0][0].crs()
    project = QgsProject.instance()
    secilen = set()
    geomlar = []
    for katman, fidler in secili:
        don = QgsCoordinateTransform(katman.crs(), krs, project) if katman.crs() != krs else None
        for f in katman.getFeatures(QgsFeatureRequest().setFilterFids(fidler).setNoAttributes()):
            if f.hasGeometry():
                g = QgsGeometry(f.geometry()).makeValid()
                if don is not None:
                    g.transform(don)
                geomlar.append(g)
                secilen.add((_alt(katman).id(), f.id()))
    if not geomlar:
        raise ValueError("Seçili adaların geometrisi yok.")
    d = varsayilan_bosluk() if bosluk is None else float(bosluk)
    birlesim = QgsGeometry.unaryUnion(geomlar)
    zarf = birlesim.convexHull()
    # Seçilmemiş adalar (zarfın çevresinde).
    kutu = zarf.boundingBox()
    kutu.grow(2 * d)
    digerleri = []
    for katman in ada_katmanlari:
        if katman is None:
            continue
        don = QgsCoordinateTransform(katman.crs(), krs, project) if katman.crs() != krs else None
        istek_kutu = kutu
        if don is not None:
            istek_kutu = QgsCoordinateTransform(krs, katman.crs(), project).transformBoundingBox(kutu)
        alanlar = [i for i in range(katman.fields().count()) if katman.fields().at(i).name() != "Kontrol"]
        for f in katman.getFeatures(QgsFeatureRequest().setFilterRect(istek_kutu).setSubsetOfAttributes(alanlar)):
            if not f.hasGeometry() or (_alt(katman).id(), f.id()) in secilen or not pa._ada_mi(katman, f):
                continue
            g = QgsGeometry(f.geometry()).makeValid()
            if don is not None:
                g.transform(don)
            digerleri.append(g)
    diger_birlesim = QgsGeometry.unaryUnion(digerleri) if digerleri else None
    # Kapanış: aralığı en çok 2 x d olan yollar kapanır.
    kapali = birlesim.buffer(d, 8, CAP_FLAT, JOIN_MITER, 3.0).buffer(-d, 8, CAP_FLAT, JOIN_MITER, 3.0)
    parcalar = [_polygonal(kapali.makeValid()) or birlesim, birlesim]
    # Komşu iki adanın zarfı: aradaki yol ve kavşak ağızları (köşe yuvarlatmaları). Zarf seçilmemiş
    # bir adaya değiyorsa (çapraz komşular arasında başka ada) eklenmez.
    for i in range(len(geomlar)):
        for j in range(i + 1, len(geomlar)):
            gi, gj = geomlar[i], geomlar[j]
            if gi.distance(gj) > 2 * d:
                continue
            cift = QgsGeometry.unaryUnion([gi, gj]).convexHull()
            if diger_birlesim is not None and cift.intersects(diger_birlesim):
                ortak = _polygonal(cift.intersection(diger_birlesim))
                if ortak is not None and ortak.area() >= 1.0:
                    continue
            parcalar.append(cift)
    kapali = _polygonal(QgsGeometry.unaryUnion(parcalar).makeValid()) or birlesim
    if not zarf.isEmpty():
        kapali = _polygonal(kapali.intersection(zarf)) or kapali
    # Seçilmemiş adalara taşmaz.
    if diger_birlesim is not None and kapali.intersects(diger_birlesim):
        kapali = _polygonal(hassas_fark(kapali, diger_birlesim)) or kapali
    # Kırıntılar (köşede kalan şeritler) atılır.
    parcalar = [QgsGeometry(p) for p in kapali.asGeometryCollection() if QgsGeometry(p).area() >= 1.0]
    sonuc = QgsGeometry.unaryUnion(parcalar) if parcalar else kapali
    sonuc = sonuc.makeValid()
    sonuc.convertToMultiType()
    return sonuc


# ---------------------------------------------------------------------------
# Ekleme ve numaralama
# ---------------------------------------------------------------------------
def birim_ekle(katman, geometri: QgsGeometry, adi: str | None = None, turu: str = "Mahalle"):
    """Birimi tek geri alma adımıyla ekler (katman düzenlemede değilse kaydedilir). Dönüş: fid."""
    from qgis.core import QgsVectorLayerUtils

    from ..maptools.mpyy_road_tool import _duzenle
    if turu not in TURLER:
        raise ValueError(f"Birim türü {', '.join(TURLER)} olmalı: {turu}")
    g = QgsGeometry(geometri).makeValid()
    if g.isEmpty() or g.area() < 1.0:
        raise ValueError("Birim en az 1 m² olmalı.")
    g.convertToMultiType()
    alanlar = katman.fields()
    degerler = {alanlar.indexOf("Turu"): turu}
    if adi:
        degerler[alanlar.indexOf("Adi")] = adi
    eklenen = []
    var_olan = set(katman.allFeatureIds())

    def ekle():
        f = QgsVectorLayerUtils.createFeature(katman, g, degerler)
        if not katman.addFeature(f):
            raise ValueError("Birim eklenemedi.")
        eklenen.append(f.id())
    _duzenle(katman, "Planlama birimi ekle", ekle)
    if katman.isEditable():
        return eklenen[0]
    yeni = set(katman.allFeatureIds()) - var_olan
    return max(yeni) if yeni else eklenen[0]


def _no_sayi(v):
    from . import plan_araclari as pa
    if pa._bos(v):
        return None
    try:
        return int(str(v).strip())
    except ValueError:
        return None


def birimleri_numarala(katman, hepsini: bool = False) -> int:
    """Birimlere BirimNo verir: soldan sağa, yukarıdan aşağıya (ada numaralandırmasının sıra kuralı).
    Var olan numaralar korunur, boşlar sıradaki sayıyı alır; ``hepsini`` ise hepsi 1'den.
    Dönüş: numaralanan birim sayısı."""
    from ..maptools.mpyy_road_tool import _duzenle
    from . import plan_araclari as pa
    from .ada_no import _sira, sira_bandi
    ni = katman.fields().indexOf("BirimNo")
    if ni < 0:
        raise ValueError(f"{katman.name()} katmanında BirimNo alanı yok.")
    adaylar, boylar, en_buyuk = [], [], 0
    for f in katman.getFeatures():
        if not f.hasGeometry():
            continue
        g = f.geometry()
        boylar.append(g.area() ** 0.5)
        no = f.attribute(ni)
        if not hepsini and not pa._bos(no):
            en_buyuk = max(en_buyuk, _no_sayi(no) or 0)
            continue
        p = g.pointOnSurface().asPoint()
        adaylar.append((f.id(), p.x(), p.y()))
    if not adaylar:
        return 0
    sira = _sira(adaylar, sira_bandi(boylar))
    yazilacak = {fid: str(en_buyuk + i + 1) for i, fid in enumerate(sira)}
    _duzenle(katman, "Planlama birimlerini numarala",
             lambda: [katman.changeAttributeValue(fid, ni, no) for fid, no in yazilacak.items()])
    katman.triggerRepaint()
    return len(yazilacak)


# ---------------------------------------------------------------------------
# Birim bilançosu
# ---------------------------------------------------------------------------
def _birimler(birim_katmani, krs, project) -> list:
    """[(fid, BirimNo, Adi, Turu, geometri krs'de)] numara sırasıyla (sayısal, sonra fid)."""
    from qgis.core import QgsCoordinateTransform

    from . import plan_araclari as pa
    don = QgsCoordinateTransform(birim_katmani.crs(), krs, project) if birim_katmani.crs() != krs else None
    out = []
    for f in birim_katmani.getFeatures():
        if not f.hasGeometry():
            continue
        g = QgsGeometry(f.geometry()).makeValid()
        if don is not None:
            g.transform(don)

        def deger(ad):
            i = f.fields().indexOf(ad)
            v = f.attribute(i) if i >= 0 else None
            return None if pa._bos(v) else str(v)
        out.append((f.id(), deger("BirimNo"), deger("Adi"), deger("Turu"), g))
    return sorted(out, key=lambda t: (_no_sayi(t[1]) is None, _no_sayi(t[1]) or 0, t[1] or "", t[0]))


def _ek2_acigi(kullanim: dict, konutlar: list, nufus: float, turler: dict | None = None) -> tuple:
    """(Ek-2 satırları, açık olanlar) birimin üst nüfusuyla. ``turler``: kullanım -> MPYY türü (plan
    bilançosundaki gibi Ek-2 eşleşmesi türle yapılır)."""
    from .plan_bilancosu import Bilanco, ek2_ozeti
    b = Bilanco(konut=list(konutlar), kullanim={k: [v, 0] for k, v in kullanim.items()}, turler=dict(turler or {}))
    satirlar = ek2_ozeti(b, nufus=nufus)
    acik = [{"kategori": ad, "alan_m2": alan, "ihtiyac_m2": ihtiyac, "acik_m2": -fark}
            for ad, alan, ihtiyac, fark in satirlar if fark < -0.5]
    return satirlar, acik


def birim_bilancosu(project=None, birim_katmani=None) -> list:
    """Birim başına bilanço. Dönüş: birim satırları (numara sırasıyla) ve sonda "Birim dışı" satırı.

    Satır: {"birim_fid", "BirimNo", "Adi", "Turu", "alan_m2" (birim poligonu; birim dışında None),
    "toplam_m2" (birime düşen kullanım alanı), "kullanim" {fonksiyon: m²}, "ada_sayisi", "konut_m2",
    "alt_nufus", "ust_nufus", "ek2" [(kategori, alan, ihtiyaç, fark)], "ek2_acik" [{"kategori",
    "alan_m2", "ihtiyac_m2", "acik_m2"}]}. Satırların toplam_m2 ve nüfus toplamları plan bilançosuna eşittir."""
    from qgis.core import QgsCoordinateTransform, QgsSpatialIndex

    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    from . import plan_araclari as pa
    from .mpyy_road import _alt, _polygonal, hassas_fark, hassas_kesisim
    from .plan_bilancosu import _olcer, plan_bilancosu
    project = project or QgsProject.instance()
    if birim_katmani is None:
        birim_katmani = globals()["birim_katmani"](project, olustur=False)
    if birim_katmani is None:
        raise ValueError("Planlama birimi katmanı yok.")
    bilanco = plan_bilancosu(project, bolge_katmani=birim_katmani)
    katmanlar = pa.ada_katmanlari(project)
    krs = katmanlar[0].crs()
    birimler = _birimler(birim_katmani, krs, project)
    dizin = QgsSpatialIndex()
    from qgis.core import QgsFeature
    for i, (_fid, _no, _ad, _tur, g) in enumerate(birimler):
        f = QgsFeature(i)
        f.setGeometry(g)
        dizin.addFeature(f)
    satirlar = []
    for fid, no, ad, tur, g in birimler:
        satirlar.append({"birim_fid": fid, "BirimNo": no, "Adi": ad, "Turu": tur,
                         "alan_m2": _olcer(katmanlar[0], project).measureArea(g), "kullanim": {},
                         "ada_sayisi": 0, "konut_m2": 0.0, "alt_nufus": 0.0, "ust_nufus": 0.0, "_konut": []})
    disari = {"birim_fid": None, "BirimNo": None, "Adi": BIRIM_DISI, "Turu": None, "alan_m2": None, "kullanim": {},
              "ada_sayisi": 0, "konut_m2": 0.0, "alt_nufus": 0.0, "ust_nufus": 0.0, "_konut": []}

    def birim_bul(g):
        """En çok örtüşülen birimin satırı. "Birim dışı" da bir birim gibi yarışır: adanın hiçbir
        birime düşmeyen kısmı en büyük örtüşmeden büyükse ada birim dışında sayılır."""
        en, en_alan = None, 0.0
        ortaklar = []
        for i in dizin.intersects(g.boundingBox()):
            bg = birimler[i][4]
            if not bg.intersects(g):
                continue
            ortak = _polygonal(hassas_kesisim(g, bg))
            if ortak is None:
                continue
            ortaklar.append(ortak)
            if ortak.area() > en_alan:
                en, en_alan = i, ortak.area()
        if en is None:
            return disari
        disi = g.area() - QgsGeometry.unaryUnion(ortaklar).area()
        return disari if disi > en_alan else satirlar[en]

    # Adalar: plan bilançosunun okuduğu katmanlar, aynı ölçerle.
    ada_birimi = {}
    for katman in katmanlar:
        da = _olcer(katman, project)
        don = QgsCoordinateTransform(katman.crs(), krs, project) if katman.crs() != krs else None
        alanlar = katman.fields()
        okunan = [i for i in range(alanlar.count()) if alanlar.at(i).name() != "Kontrol"]
        for f in katman.getFeatures(QgsFeatureRequest().setSubsetOfAttributes(okunan)):
            if not f.hasGeometry() or not pa._ada_mi(katman, f):
                continue
            g = f.geometry()
            alan = da.measureArea(g)
            fonksiyon = pa.ada_fonksiyonu(katman, f) or FONKSIYONSUZ
            g2 = QgsGeometry(g)
            if don is not None:
                g2.transform(don)
            satir = birim_bul(g2.makeValid())
            satir["kullanim"][fonksiyon] = satir["kullanim"].get(fonksiyon, 0.0) + alan
            satir["ada_sayisi"] += 1
            ada_birimi[(_alt(katman).id(), f.id())] = satir
    for k in bilanco.konut:
        satir = ada_birimi.get(k.anahtar, disari)
        satir["konut_m2"] += k.konut_alani_m2
        satir["alt_nufus"] += k.alt_nufus
        satir["ust_nufus"] += k.ust_nufus
        satir["_konut"].append(k)
    # Yol platformu birimlerle kesilerek bölüşülür.
    yollar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if not eksik:
        diger = yollar["DigerYolNesneleri"]
        da = _olcer(_alt(diger), project)
        don = QgsCoordinateTransform(krs, _alt(diger).crs(), project) if _alt(diger).crs() != krs else None
        yol_birimleri = []
        for _fid, _no, _ad, _tur, g in birimler:
            g2 = QgsGeometry(g)
            if don is not None:
                g2.transform(don)
            yol_birimleri.append(g2)
        for f in diger.getFeatures(QgsFeatureRequest().setNoAttributes()):
            if not f.hasGeometry():
                continue
            g = f.geometry()
            toplam = da.measureArea(g)
            dagitilan = 0.0
            kalan = QgsGeometry(g).makeValid()
            for satir, bg in zip(satirlar, yol_birimleri):
                if kalan is None or not kalan.boundingBox().intersects(bg.boundingBox()) or not kalan.intersects(bg):
                    continue
                parca = _polygonal(hassas_kesisim(kalan, bg))
                if parca is None:
                    continue
                alan = min(da.measureArea(parca), toplam - dagitilan)
                satir["kullanim"][YOL] = satir["kullanim"].get(YOL, 0.0) + alan
                dagitilan += alan
                kalan = _polygonal(hassas_fark(kalan, bg))
            # Kalan (birim dışı) fark olarak yazılır: toplam, plan bilançosundaki ölçümle aynı kalır.
            disari["kullanim"][YOL] = disari["kullanim"].get(YOL, 0.0) + max(0.0, toplam - dagitilan)
    for satir in satirlar + [disari]:
        satir["toplam_m2"] = sum(satir["kullanim"].values())
        satir["ek2"], satir["ek2_acik"] = _ek2_acigi(satir["kullanim"], satir.pop("_konut"), satir["ust_nufus"],
                                                    bilanco.turler)
    return satirlar + [disari]


def excel_yaz(yol: str, satirlar: list) -> str:
    """Birim bilançosu tabloları (Excel; openpyxl yoksa CSV): birimler, kullanım dağılımı, Ek-2 açığı."""
    def etiket(s):
        return s["Adi"] if s["birim_fid"] is None else " ".join(x for x in (s["BirimNo"], s["Adi"]) if x) or "(adsız)"

    basliklar = ["Birim No", "Adı", "Türü", "Birim alanı (ha)", "Kullanım toplamı (ha)", "Konut alanı (ha)",
                 "Ada sayısı", "Alt nüfus", "Üst nüfus", "Ek-2 açığı olan kategoriler"]

    def birim_satiri(s):
        return [s["BirimNo"] or "", s["Adi"] or "", s["Turu"] or "",
                None if s["alan_m2"] is None else round(s["alan_m2"] / 1e4, 3), round(s["toplam_m2"] / 1e4, 3),
                round(s["konut_m2"] / 1e4, 3), s["ada_sayisi"], round(s["alt_nufus"]), round(s["ust_nufus"]),
                ", ".join(a["kategori"] for a in s["ek2_acik"])]
    toplam_satiri = ["TOPLAM", "", "", None, round(sum(s["toplam_m2"] for s in satirlar) / 1e4, 3),
                     round(sum(s["konut_m2"] for s in satirlar) / 1e4, 3), sum(s["ada_sayisi"] for s in satirlar),
                     round(sum(s["alt_nufus"] for s in satirlar)), round(sum(s["ust_nufus"] for s in satirlar)), ""]
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError:
        import csv
        yol = (yol[:-5] if yol.lower().endswith(".xlsx") else (yol[:-4] if yol.lower().endswith(".csv") else yol)) + ".csv"
        with open(yol, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(basliklar)
            for s in satirlar:
                w.writerow(birim_satiri(s))
            w.writerow(toplam_satiri)
        return yol
    wb = Workbook()
    kalin = Font(bold=True)
    ws = wb.active
    ws.title = "Birimler"
    ws.append(basliklar)
    for s in satirlar:
        ws.append(birim_satiri(s))
    ws.append(toplam_satiri)
    ws2 = wb.create_sheet("Kullanım dağılımı (ha)")
    kullanimlar = sorted({k for s in satirlar for k in s["kullanim"]},
                         key=lambda k: -sum(s["kullanim"].get(k, 0.0) for s in satirlar))
    ws2.append(["Kullanım"] + [etiket(s) for s in satirlar] + ["TOPLAM"])
    for k in kullanimlar:
        degerler = [s["kullanim"].get(k, 0.0) for s in satirlar]
        ws2.append([k] + [round(v / 1e4, 3) or None for v in degerler] + [round(sum(degerler) / 1e4, 3)])
    ws2.append(["TOPLAM"] + [round(s["toplam_m2"] / 1e4, 3) for s in satirlar]
               + [round(sum(s["toplam_m2"] for s in satirlar) / 1e4, 3)])
    ws3 = wb.create_sheet("Ek-2 açığı")
    ws3.append(["Birim", "Kategori", "Alan (m²)", "İhtiyaç (m²)", "Açık (m²)"])
    for s in satirlar:
        for a in s["ek2_acik"]:
            ws3.append([etiket(s), a["kategori"], round(a["alan_m2"]), round(a["ihtiyac_m2"]), round(a["acik_m2"])])
    for sayfa in (ws, ws2, ws3):
        for c in sayfa[1]:
            c.font = kalin
        sayfa.column_dimensions["A"].width = 40
    if not yol.lower().endswith(".xlsx"):
        yol += ".xlsx"
    wb.save(yol)
    return yol
