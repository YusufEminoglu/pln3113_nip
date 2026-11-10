# -*- coding: utf-8 -*-
"""Plan Çiz yardımcı araçlarının işlevleri (harita aracından bağımsız, sınanabilir).

Kavşak alanları: dönel kavşak orta adası ve elle çizilen kavşak (yönlendirme) adası. Mevzuatta
kavşak bir arazi kullanımı olmadığı için bunlar PASİF YEŞİL ALAN olarak yazılır; kavşak bilgisi
ayrı bir nitelikte durur (KavsakTuru). Ada yol platformundan oyulur; yol ağı yeniden kurulunca
da oyuk kalır (mpyy_road._kavsak_adalarini_oy).

Stil boyacısı: bir adanın plan kullanımını (fonksiyon, tür kodları ve plan nitelikleri: emsal,
yükseklik, yoğunluk ...) başka adalara aktarır. Adanın kendine ait bilgileri (ad, çizim bilgisi,
kavşak bilgisi) aktarılmaz.

Yol araçları: paralel yol, yolu uzatma, enkesit aktarma, yol silme. Ada araçları: bölme,
birleştirme, yeşil şerit. Ölçme ve bilgi.
"""
from __future__ import annotations

import json

from qgis.core import QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsProject

KAVSAK_ALANI = "KavsakTuru"
PASIF_YESIL = "PASİF YEŞİL ALAN"
DONEL_KAVSAK = "Dönel kavşak orta adası"
KAVSAK_ADASI = "Kavşak adası"
# Stil boyacısının aktarmadığı, adanın kendine ait alanlar.
AKTARILMAZ = {"fid", "Kontrol", "alan_ha", "uzunluk_m", "cizen", "ilk_tarih", "son_tarih", "Adi", "AlanAdi",
              KAVSAK_ALANI, "symbolizer", "AdaNo"}


# ---------------------------------------------------------------------------
# Katmanlar
# ---------------------------------------------------------------------------
def birlesik_alan(project=None):
    from .nip_birlesik import birlesik_katman
    return birlesik_katman("alan", project or QgsProject.instance())


def ada_katmanlari(project=None) -> list:
    """Adaların bulunduğu katmanlar: birleşik şemada alan katmanı; resmî şemada fonksiyon
    tabloları ve fonksiyonu seçilmemiş adaların ara katmanı."""
    project = project or QgsProject.instance()
    alan = birlesik_alan(project)
    if alan is not None:
        return [alan]
    from ..maptools.mpyy_road_tool import resmi_ada_katmanlari
    return resmi_ada_katmanlari(project)


def _ada_mi(katman, f) -> bool:
    """Birleşik şemada ada türleri ve fonksiyonsuz nesneler; resmî şemada katmanın hepsi."""
    i = katman.fields().indexOf("mpyy_tur")
    if i < 0:
        return True
    from ..maptools.mpyy_road_tool import _ada_turleri
    tur = f.attribute(i)
    return not tur or (hasattr(tur, "isNull") and tur.isNull()) or tur in _ada_turleri()


def ada_bul(nokta: QgsPointXY, project=None, crs=None):
    """Noktanın içinde kaldığı ada: (katman, nesne) ya da (None, None). ``crs``: noktanın KRS'si."""
    from qgis.core import QgsCoordinateTransform
    project = project or QgsProject.instance()
    adaylar = []
    for katman in ada_katmanlari(project):
        p = QgsPointXY(nokta)
        if crs is not None and crs != katman.crs():
            p = QgsCoordinateTransform(crs, katman.crs(), project).transform(p)
        g = QgsGeometry.fromPointXY(p)
        kutu = g.boundingBox()
        kutu.grow(0.01)
        alanlar = [i for i in range(katman.fields().count()) if katman.fields().at(i).name() != "Kontrol"]
        for f in katman.getFeatures(QgsFeatureRequest().setFilterRect(kutu).setSubsetOfAttributes(alanlar)):
            if f.hasGeometry() and f.geometry().contains(g) and _ada_mi(katman, f):
                adaylar.append((f.geometry().area(), katman, f))
    if not adaylar:
        return None, None
    _a, katman, f = min(adaylar, key=lambda t: t[0])  # iç içe ise en küçüğü (ör. kavşak adası)
    return katman, f


def _bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")


def ada_fonksiyonu(katman, f) -> str | None:
    """Adanın plan fonksiyonu: birleşik şemada fonksiyon alanı; resmî şemada tablonun türü ve
    tür kodlarından katalog satırı."""
    if katman.fields().indexOf("fonksiyon") >= 0:
        v = f.attribute(katman.fields().indexOf("fonksiyon"))
        return None if _bos(v) else str(v)
    from ..maptools.mpyy_road_tool import ARA_KATMAN_OZELLIGI, ada_fonksiyonlari
    if katman.customProperty(ARA_KATMAN_OZELLIGI):
        return None
    from .nip_workspace import MPYY_TYPE_PROPERTY
    tur = katman.customProperty(MPYY_TYPE_PROPERTY) or katman.name()
    adaylar = [s for s in ada_fonksiyonlari() if s["mpyy_tur"] == tur]
    for s in adaylar:
        kosul = json.loads(s["kosullar"])
        if all(katman.fields().indexOf(k) >= 0 and str(f.attribute(katman.fields().indexOf(k))) == str(v)
               for k, v in kosul.items()):
            return s["fonksiyon"]
    return adaylar[0]["fonksiyon"] if adaylar else None


def fonksiyon_satiri(fonksiyon: str):
    from ..maptools.mpyy_road_tool import ada_fonksiyonlari
    return next((s for s in ada_fonksiyonlari() if s["fonksiyon"] == fonksiyon), None)


# ---------------------------------------------------------------------------
# Stil boyacısı
# ---------------------------------------------------------------------------
def stil_al(katman, f) -> dict:
    """Adanın aktarılacak stili: {"fonksiyon", "nitelik": {ad: değer}}. Fonksiyonsuz adadan stil alınmaz."""
    fonksiyon = ada_fonksiyonu(katman, f)
    if fonksiyon is None:
        raise ValueError("Bu adanın plan fonksiyonu yok; stil, fonksiyonu verilmiş bir adadan alınır.")
    from .nip_checks import _is_expression_origin
    alanlar = katman.fields()
    nitelik = {}
    for i in range(alanlar.count()):
        ad = alanlar.at(i).name()
        if ad in AKTARILMAZ or ad in ("fonksiyon", "ust_grup", "alt_sinif", "mpyy_tur") \
                    or _is_expression_origin(alanlar.fieldOrigin(i)):
            continue
        nitelik[ad] = f.attribute(i)
    return {"fonksiyon": fonksiyon, "nitelik": nitelik, "kaynak": katman.name()}


def fonksiyon_stili(fonksiyon: str, katman) -> dict:
    """Hızlı palet için stil: yalnız fonksiyon; hedefin önceki kullanımından kalan plan nitelikleri boşalır."""
    from .nip_checks import _is_expression_origin
    if fonksiyon_satiri(fonksiyon) is None:
        raise ValueError(f"Adaya verilebilecek bir plan fonksiyonu değil: {fonksiyon}")
    alanlar = katman.fields()
    nitelik = {}
    if alanlar.indexOf("fonksiyon") >= 0:  # birleşik: aynı katmanda kalan önceki kodlar silinir
        for i in range(alanlar.count()):
            ad = alanlar.at(i).name()
            if ad in AKTARILMAZ or ad in ("fonksiyon", "ust_grup", "alt_sinif", "mpyy_tur") \
                    or _is_expression_origin(alanlar.fieldOrigin(i)):
                continue
            nitelik[ad] = None
    return {"fonksiyon": fonksiyon, "nitelik": nitelik, "kaynak": "palet"}


def stil_uygula(stil: dict, katman, fid, project=None) -> dict:
    """Stili bir adaya aktarır: fonksiyon (resmî şemada adanın tablosu da değişir) ve plan nitelikleri.
    Birleşik şemada stilin boş bıraktığı nitelikler de boşalır: ada önceki kullanımın kodlarını taşımaz."""
    from ..maptools.mpyy_road_tool import adalara_fonksiyon_ver
    return adalara_fonksiyon_ver(stil["fonksiyon"], project, hedefler=[(katman, [fid])],
                                 ek_nitelik=stil["nitelik"])


# ---------------------------------------------------------------------------
# Kavşak adaları (pasif yeşil alan, kavşak bilgisi ayrı nitelikte)
# ---------------------------------------------------------------------------
def kavsak_alani_tamamla(katman) -> bool:
    """Katmanda KavsakTuru alanı yoksa ekler (eski veritabanı). Eklendiyse True."""
    from qgis.core import QgsField
    from qgis.PyQt.QtCore import QVariant
    if katman is None or katman.fields().indexOf(KAVSAK_ALANI) >= 0:
        return False
    try:
        if katman.dataProvider().addAttributes([QgsField(KAVSAK_ALANI, QVariant.String)]):
            katman.updateFields()
            return True
    except Exception:  # salt okunur dosya: kavşak bilgisi yazılamaz, ada yine eklenir
        return False
    return False


def _yesil_hedef(project):
    """Pasif yeşil alanın yazılacağı katman (birleşik: alan; resmî: AcikYesilAlan)."""
    alan = birlesik_alan(project)
    if alan is not None:
        return alan
    from .nip_workspace import find_mpyy_layer
    katman = find_mpyy_layer("AcikYesilAlan", project)
    if katman is None:
        raise ValueError("AcikYesilAlan tablosu projede yüklü değil.")
    return katman


def kavsak_adasi_ekle(geom: QgsGeometry, tur: str, project=None, oy: bool = True) -> dict:
    """Kavşak adasını PASİF YEŞİL ALAN olarak yazar, yol platformundan oyar.

    ``geom`` yol katmanlarının KRS'sinde. Dönüş: {"katman", "alan_m2", "oyulan_m2"}."""
    from qgis.core import QgsVectorLayerUtils

    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci, _duzenle
    from .mpyy_road import _alt, _polygonal, _yazilabilir
    project = project or QgsProject.instance()
    geom = _polygonal(QgsGeometry(geom).makeValid())
    if geom is None or geom.area() < 1.0:
        raise ValueError("Kavşak adası en az 1 m² olmalı.")
    satir = fonksiyon_satiri(PASIF_YESIL)
    hedef = _yesil_hedef(project)
    kavsak_alani_tamamla(hedef)
    alanlar = hedef.fields()
    degerler = dict(json.loads(satir["kosullar"]))
    if alanlar.indexOf("fonksiyon") >= 0:
        degerler.update({"fonksiyon": PASIF_YESIL, "ust_grup": satir["detay_sinifi"],
                         "alt_sinif": satir["detay_alt_sinifi"], "mpyy_tur": satir["mpyy_tur"]})
    degerler[KAVSAK_ALANI] = tur
    nesne = QgsVectorLayerUtils.createFeature(
        hedef, _yazilabilir(hedef, geom),
        {alanlar.indexOf(k): v for k, v in degerler.items() if alanlar.indexOf(k) >= 0})
    if alanlar.indexOf("fid") >= 0:
        nesne.setAttribute(alanlar.indexOf("fid"), None)
    def ekle():
        if not hedef.addFeature(nesne):
            raise ValueError(f"{hedef.name()} katmanına yazılamadı.")
    _duzenle(hedef, f"Kavşak adası: {tur}", ekle)
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    oyulan = 0.0
    if not eksik and oy:  # oy=False: ardından ağ yeniden kurulur, ada orada oyulur
        diger = katmanlar["DigerYolNesneleri"]
        oyulan = _platformdan_oy(diger, [geom])
    hedef.triggerRepaint()
    return {"katman": _alt(hedef), "alan_m2": round(geom.area(), 2), "oyulan_m2": round(oyulan, 2)}


def _platformdan_oy(diger, adalar) -> float:
    """Yol platformu parçalarından kavşak adalarını çıkarır. Dönüş: çıkarılan alan (m²)."""
    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import hassas_fark, hassas_kesisim, _alt, _features_near, _polygonal, _single_like
    oyulan = [0.0]
    alt = _alt(diger)

    def oy():
        for ada in adalar:
            for f in _features_near(diger, ada.boundingBox(), []):
                g = f.geometry()
                if not g.intersects(ada):
                    continue
                ortak = hassas_kesisim(g, ada).area()
                if ortak < 0.01:
                    continue
                kalan = _polygonal(hassas_fark(g, ada))
                if kalan is None:
                    alt.deleteFeature(f.id())
                else:
                    alt.changeGeometry(f.id(), _single_like(alt, kalan))
                oyulan[0] += ortak
    _duzenle(alt, "Kavşak adası: platformdan oy", oy)
    alt.triggerRepaint()
    return oyulan[0]


def donel_kavsak_adasi(yolorta, nokta: QgsPointXY, yaricap: float, tol: float = 30.0):
    """Tıklanan yere en yakın kavşak düğümünde (en az üç aks parçasının ucu) yarıçaplı daire.

    Dönüş: (daire, merkez) ya da düğüm bulunamazsa ValueError."""
    if yaricap <= 0:
        raise ValueError("Yarıçap 0'dan büyük olmalı.")
    p = QgsGeometry.fromPointXY(nokta)
    kutu = p.boundingBox()
    kutu.grow(tol)
    uclar = {}
    for f in yolorta.getFeatures(QgsFeatureRequest().setFilterRect(kutu).setNoAttributes()):
        if not f.hasGeometry():
            continue
        g = f.geometry()
        pl = g.asMultiPolyline()[0] if g.isMultipart() else g.asPolyline()
        for u in (pl[0], pl[-1]):
            k = (round(u.x(), 2), round(u.y(), 2))
            uclar.setdefault(k, [QgsPointXY(u), 0])[1] += 1
    dugumler = [u for u, n in uclar.values() if n >= 3 and u.distance(nokta) <= tol]
    if not dugumler:
        raise ValueError("Yakında kavşak düğümü yok (en az üç yol parçasının buluştuğu nokta).")
    merkez = min(dugumler, key=lambda u: u.distance(nokta))
    return QgsGeometry.fromPointXY(merkez).buffer(yaricap, 32), merkez


# ---------------------------------------------------------------------------
# Yol araçları
# ---------------------------------------------------------------------------
def en_yakin_aks(yolorta, nokta: QgsPointXY, tol: float):
    """(nesne, uzaklık) ya da (None, None)."""
    p = QgsGeometry.fromPointXY(nokta)
    kutu = p.boundingBox()
    kutu.grow(tol)
    adaylar = [(f.geometry().distance(p), f) for f in yolorta.getFeatures(QgsFeatureRequest().setFilterRect(kutu))
               if f.hasGeometry()]
    adaylar = [t for t in adaylar if t[0] <= tol]
    if not adaylar:
        return None, None
    d, f = min(adaylar, key=lambda t: t[0])
    return f, d


def paralel_aks(aks: QgsGeometry, yan_nokta: QgsPointXY, mesafe: float) -> QgsGeometry:
    """Aksın tıklanan yanında, ``mesafe`` uzaklıkta paralel aks."""
    if mesafe <= 0:
        raise ValueError("Mesafe 0'dan büyük olmalı.")
    from .compat import JOIN_MITER
    sol = aks.offsetCurve(mesafe, 8, JOIN_MITER, 2.0)
    sag = aks.offsetCurve(-mesafe, 8, JOIN_MITER, 2.0)
    p = QgsGeometry.fromPointXY(yan_nokta)
    return sol if sol.distance(p) <= sag.distance(p) else sag


def aks_uzat(aks: QgsGeometry, akslar, nokta: QgsPointXY, en_cok: float = 500.0):
    """Tıklanan uca en yakın aks ucu, doğrultusunda ilk kestiği aksa kadar uzatılır.

    Dönüş: (yeni geometri, uzama m). Kesecek aks yoksa ValueError."""
    pl = [QgsPointXY(p) for p in (aks.asMultiPolyline()[0] if aks.isMultipart() else aks.asPolyline())]
    bas = pl[0].distance(nokta) <= pl[-1].distance(nokta)
    uc, onceki = (pl[0], pl[1]) if bas else (pl[-1], pl[-2])
    dx, dy = uc.x() - onceki.x(), uc.y() - onceki.y()
    boy = (dx * dx + dy * dy) ** 0.5
    if boy == 0:
        raise ValueError("Aks ucu belirsiz.")
    isin = QgsGeometry.fromPolylineXY([uc, QgsPointXY(uc.x() + dx / boy * en_cok, uc.y() + dy / boy * en_cok)])
    kesisimler = []
    for g in akslar:
        if g.distance(QgsGeometry.fromPointXY(uc)) < 1e-6:
            continue  # bu ucun zaten değdiği aks
        k = isin.intersection(g)
        if not k.isEmpty():
            kesisimler += [QgsPointXY(v) for v in list(k.vertices())]
    kesisimler = [p for p in kesisimler if p.distance(uc) > 1e-3]
    if not kesisimler:
        raise ValueError(f"Uç doğrultusunda {en_cok:g} m içinde kesilecek yol yok.")
    yeni_uc = min(kesisimler, key=lambda p: p.distance(uc))
    if bas:
        pl[0] = yeni_uc
    else:
        pl[-1] = yeni_uc
    return QgsGeometry.fromPolylineXY(pl), yeni_uc.distance(uc)


def yol_ekle_parcala(aks: QgsGeometry, profil) -> dict:
    """Yeni Yolorta'yı platformuyla yazar ve kesişimlerde böler (MPYY Yol Çiz ile aynı)."""
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    from ..maptools.yol_agi_izleyici import izleme_disi
    from .mpyy_road import dugumlerde_bol, yol_ekle
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        raise ValueError("Projede bulunamayan katman: " + ", ".join(eksik))
    sayac = yol_ekle(aks, profil, katmanlar["Yolorta"], katmanlar["DigerYolNesneleri"], katmanlar["AdaKenari"])
    kutu = aks.boundingBox()
    kutu.grow(1.0)
    yakin = [f.id() for f in katmanlar["Yolorta"].getFeatures(QgsFeatureRequest().setFilterRect(kutu).setNoAttributes())]
    with izleme_disi():
        dugumlerde_bol(katmanlar["Yolorta"], yakin)
    return sayac


def enkesit_al(yolorta, f) -> dict:
    """Yol parçasının enkesiti; birleşik şemada yol tipi plan fonksiyonundan geldiği için fonksiyon da."""
    from .mpyy_road import ENKESIT_ALANLARI
    adlar = list(ENKESIT_ALANLARI) + ["fonksiyon", "ust_grup", "alt_sinif"]
    alanlar = f.fields()
    return {ad: f.attribute(ad) for ad in adlar if alanlar.indexOf(ad) >= 0}


def enkesit_uygula(yolorta, fid, enkesit: dict) -> None:
    """Enkesiti bir yol parçasına yazar; canlı izleyici yolu yeniden kurar."""
    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import _alt
    alt = _alt(yolorta)
    degerler = {alt.fields().indexOf(k): v for k, v in enkesit.items()
                if alt.fields().indexOf(k) >= 0 and k != "YolGenisligi"}
    _duzenle(alt, "Enkesit aktar", lambda: alt.changeAttributeValues(fid, degerler))


def yol_sil(yolorta, fid) -> None:
    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import _alt
    alt = _alt(yolorta)
    _duzenle(alt, "Yol sil", lambda: alt.deleteFeature(fid))


# ---------------------------------------------------------------------------
# Ada araçları
# ---------------------------------------------------------------------------
def ada_bol(katman, fid, cizgi: QgsGeometry) -> int:
    """Adayı çizgiyle böler; parçalar aynı niteliklerle ayrı ada olur. Dönüş: parça sayısı."""
    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import _alt, _parcalara_yaz
    alt = _alt(katman)
    g = QgsGeometry(alt.getFeature(fid).geometry())
    # Ada sınırı ve kesme çizgisi düğümlenip poligonlaştırılır: parçalar adayı tam olarak bölüşür.
    halkalar = [QgsGeometry(p.constGet().boundary()) for p in g.asGeometryCollection()]
    yuzler = QgsGeometry.polygonize([QgsGeometry.unaryUnion(halkalar + [cizgi])]).asGeometryCollection()
    parcalar = [QgsGeometry(p) for p in yuzler if p.area() >= 1.0 and g.contains(QgsGeometry(p).pointOnSurface())]
    if len(parcalar) < 2:
        raise ValueError("Çizgi adayı ikiye bölmüyor: adayı baştan sona kesmeli.")
    # Delikli adada delik poligonlaştırmada ayrı yüz olur; parçalardan çıkarılır.
    parcalar = [p.intersection(g) for p in parcalar]
    _duzenle(alt, "Ada böl", lambda: _parcalara_yaz(katman, fid, parcalar))
    return len(parcalar)


def ada_birlestir(katman, fidler: list) -> QgsGeometry:
    """Adaları ilkinde birleştirir (ilkinin nitelikleri kalır), diğerleri silinir."""
    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import _alt, _polygonal, _yazilabilir
    alt = _alt(katman)
    if len(fidler) < 2:
        raise ValueError("Birleştirmek için en az iki ada seçin.")
    geomlar = [alt.getFeature(fid).geometry() for fid in fidler]
    birlesik = _polygonal(QgsGeometry.unaryUnion(geomlar).buffer(0.01, 2).buffer(-0.01, 2))
    if birlesik is None:
        raise ValueError("Adalar birleştirilemedi.")
    if birlesik.isMultipart() and len(birlesik.asGeometryCollection()) > 1:
        raise ValueError("Adalar birbirine değmiyor; yalnız komşu adalar birleşir.")

    def yaz():
        alt.changeGeometry(fidler[0], _yazilabilir(katman, birlesik))
        alt.deleteFeatures(fidler[1:])
    _duzenle(alt, "Ada birleştir", yaz)
    return birlesik


def yesil_serit(katman, fid, genislik: float, project=None) -> dict:
    """Adanın kenarı boyunca içte ``genislik`` metrelik PASİF YEŞİL ALAN şeridi; ada içeride kalan
    kısma küçülür. Dönüş: {"serit_m2", "ada_m2"}."""
    from qgis.core import QgsVectorLayerUtils

    from ..maptools.mpyy_road_tool import _duzenle
    from .compat import CAP_FLAT, JOIN_MITER
    from .mpyy_road import hassas_fark, _alt, _polygonal, _yazilabilir
    if genislik <= 0:
        raise ValueError("Şerit genişliği 0'dan büyük olmalı.")
    alt = _alt(katman)
    g = QgsGeometry(alt.getFeature(fid).geometry())
    ic = _polygonal(g.buffer(-genislik, 8, CAP_FLAT, JOIN_MITER, 3.0))
    if ic is None or ic.area() < 1.0:
        raise ValueError("Şerit adanın tamamını kaplıyor; daha dar bir şerit verin.")
    serit = _polygonal(hassas_fark(g, ic))
    satir = fonksiyon_satiri(PASIF_YESIL)
    project = project or QgsProject.instance()
    hedef = _yesil_hedef(project)
    alanlar = hedef.fields()
    degerler = dict(json.loads(satir["kosullar"]))
    if alanlar.indexOf("fonksiyon") >= 0:
        degerler.update({"fonksiyon": PASIF_YESIL, "ust_grup": satir["detay_sinifi"],
                         "alt_sinif": satir["detay_alt_sinifi"], "mpyy_tur": satir["mpyy_tur"]})
    nesne = QgsVectorLayerUtils.createFeature(
        _alt(hedef), _yazilabilir(hedef, serit),
        {alanlar.indexOf(k): v for k, v in degerler.items() if alanlar.indexOf(k) >= 0})
    if alanlar.indexOf("fid") >= 0:
        nesne.setAttribute(alanlar.indexOf("fid"), None)
    if _alt(hedef) is alt:
        def yaz():
            alt.changeGeometry(fid, _yazilabilir(katman, ic))
            alt.addFeature(nesne)
        _duzenle(alt, "Yeşil şerit", yaz)
    else:
        _duzenle(alt, "Yeşil şerit", lambda: alt.changeGeometry(fid, _yazilabilir(katman, ic)))
        _duzenle(_alt(hedef), "Yeşil şerit", lambda: _alt(hedef).addFeature(nesne))
    return {"serit_m2": round(serit.area(), 1), "ada_m2": round(ic.area(), 1)}


def ada_bilgisi(katman, f) -> str:
    """Adanın kısa özeti: fonksiyon, alan, çevre ve dolu plan nitelikleri."""
    g = f.geometry()
    satirlar = [ada_fonksiyonu(katman, f) or "Fonksiyonu seçilmemiş ada",
                f"{g.area() / 10000:.3f} ha ({g.area():,.0f} m²), çevre {g.length():,.1f} m".replace(",", ".")]
    for ad in ("Emsal", "EmsalTip", "YapiYuksekligi", "YapiYuksekligiTip", "YogunlukDeger", "MinimumIfraz",
               "Adi", KAVSAK_ALANI):
        i = katman.fields().indexOf(ad)
        if i >= 0 and not _bos(f.attribute(i)):
            satirlar.append(f"{ad}: {f.attribute(i)}")
    return " · ".join(satirlar)


# ---------------------------------------------------------------------------
# Statüler: arazi kullanımı değil, adaların üstünde sınır (müdahale, sit, koruma, afet, etaplama ...)
# ---------------------------------------------------------------------------
def statu_fonksiyonlari() -> list:
    """Çizilebilecek statüler (Ek-1e alan satırları, arazi kullanımı olmayan türler), katalog sırasıyla."""
    from .nip_birlesik import katalog_satirlari
    from .statu import statu_turu_mu
    return [s for s in katalog_satirlari() if s["geometri"] == "alan" and statu_turu_mu(s["mpyy_tur"])
            and s["mpyy_tur"] != "PlanSiniri"]


def secili_adalarin_birlesimi(project=None):
    """Haritada seçili adaların birleşimi (statüyü adalardan kurmak için) ya da None."""
    from .mpyy_road import _polygonal
    project = project or QgsProject.instance()
    geomlar = []
    for katman in ada_katmanlari(project):
        if not katman.selectedFeatureCount():
            continue
        for f in katman.getFeatures(QgsFeatureRequest().setFilterFids(katman.selectedFeatureIds()).setNoAttributes()):
            if f.hasGeometry() and _ada_mi(katman, f):
                geomlar.append(f.geometry())
    if not geomlar:
        return None
    # Komşu adalar arasındaki yol boşluğu kapatılmaz: statü adaların kendisini kaplar.
    return _polygonal(QgsGeometry.unaryUnion(geomlar))


def statu_ekle(fonksiyon: str, geom: QgsGeometry, project=None) -> dict:
    """Statüyü kendi türüne yazar (birleşik şemada alan katmanı, resmî şemada türün tablosu).
    Adalara dokunmaz; statü arazi kullanımı değildir. Dönüş: {"katman", "alan_m2"}."""
    from qgis.core import QgsVectorLayerUtils

    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import _alt, _polygonal, _yazilabilir
    from .nip_workspace import find_mpyy_layer
    project = project or QgsProject.instance()
    satir = next((s for s in statu_fonksiyonlari() if s["fonksiyon"] == fonksiyon), None)
    if satir is None:
        raise ValueError(f"Bir statü değil: {fonksiyon}")
    geom = _polygonal(QgsGeometry(geom).makeValid())
    if geom is None or geom.area() < 1.0:
        raise ValueError("Statü alanı en az 1 m² olmalı.")
    alan = birlesik_alan(project)
    hedef = alan if alan is not None else find_mpyy_layer(satir["mpyy_tur"], project)
    if hedef is None:
        raise ValueError(f"{satir['mpyy_tur']} tablosu projede yüklü değil.")
    alanlar = hedef.fields()
    degerler = dict(json.loads(satir["kosullar"]))
    if alanlar.indexOf("fonksiyon") >= 0:
        degerler.update({"fonksiyon": fonksiyon, "ust_grup": satir["detay_sinifi"],
                         "alt_sinif": satir["detay_alt_sinifi"], "mpyy_tur": satir["mpyy_tur"]})
    nesne = QgsVectorLayerUtils.createFeature(
        _alt(hedef), _yazilabilir(hedef, geom),
        {alanlar.indexOf(k): v for k, v in degerler.items() if alanlar.indexOf(k) >= 0})
    if alanlar.indexOf("fid") >= 0:
        nesne.setAttribute(alanlar.indexOf("fid"), None)

    def ekle():
        if not _alt(hedef).addFeature(nesne):
            raise ValueError(f"{hedef.name()} katmanına yazılamadı.")
    _duzenle(_alt(hedef), f"Statü: {fonksiyon}", ekle)
    _alt(hedef).triggerRepaint()
    return {"katman": _alt(hedef), "alan_m2": round(geom.area(), 1)}
