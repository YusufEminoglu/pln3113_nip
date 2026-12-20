# -*- coding: utf-8 -*-
"""Plan Çiz yardımcı araçlarının işlevleri (harita aracından bağımsız, sınanabilir).

Kavşak alanları: dönel kavşak orta adası ve elle çizilen kavşak (yönlendirme) adası. Mevzuatta
kavşak bir arazi kullanımı olmadığı için bunlar PASİF YEŞİL ALAN olarak yazılır; kavşak bilgisi
ayrı bir nitelikte durur (KavsakTuru). Ada yol platformundan oyulur; yol ağı yeniden kurulunca
da oyuk kalır (mpyy_road._kavsak_adalarini_oy).

Stil boyacısı: bir adanın plan kullanımını (fonksiyon, tür kodları ve plan nitelikleri: emsal,
yükseklik, yoğunluk ...) başka adalara aktarır. Adanın kendine ait bilgileri (ad, çizim bilgisi,
kavşak bilgisi) aktarılmaz.

Yol araçları: paralel yol, dik yol, uzat / kırp, enkesit aktarma, yol silme. Ada araçları: bölme,
N eşit parçaya bölme, birleştirme, yeşil şerit. Plan sınırını öteleme (geçici çizgi katmanına).
Ölçme (son parça ve yön açısı) ve bilgi.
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
              KAVSAK_ALANI, "symbolizer", "AdaNo", "KarmaKademe", "KonutPayi"}


# ---------------------------------------------------------------------------
# Katmanlar
# ---------------------------------------------------------------------------
def birlesik_alan(project=None):
    from .nip_birlesik import birlesik_katman
    return birlesik_katman("alan", project or QgsProject.instance())


def birlesik_cizgi(project=None):
    from .nip_birlesik import birlesik_katman
    return birlesik_katman("cizgi", project or QgsProject.instance())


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


def palet_coz(anahtar: str) -> tuple:
    """Palet anahtarı -> (fonksiyon, {kod alanı: kod}). "FONKSİYON|IcmesuTur=Depolama" biçiminde
    fonksiyonun kendisinin belirlemediği alt tür kodu da taşınır (su deposu, arıtma, terfi)."""
    fonksiyon, *kodlar = str(anahtar).split("|")
    return fonksiyon, dict(k.split("=", 1) for k in kodlar if "=" in k)


def fonksiyon_stili(fonksiyon: str, katman) -> dict:
    """Hızlı palet için stil: fonksiyon (ve palet anahtarındaki alt tür kodu); hedefin önceki kullanımından
    kalan plan nitelikleri boşalır."""
    from .nip_checks import _is_expression_origin
    fonksiyon, kodlar = palet_coz(fonksiyon)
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
    nitelik.update({k: v for k, v in kodlar.items() if alanlar.indexOf(k) >= 0})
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

    from .compat import FIELD_STRING
    if katman is None or katman.fields().indexOf(KAVSAK_ALANI) >= 0:
        return False
    try:
        if katman.dataProvider().addAttributes([QgsField(KAVSAK_ALANI, FIELD_STRING)]):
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
def _sutunlar(katman) -> list:
    """Katmanın Kontrol sanal alanı dışındaki sütunları (Kontrol nesne başına pahalıdır)."""
    return [i for i in range(katman.fields().count()) if katman.fields().at(i).name() != "Kontrol"]


def _geometri(katman, fid) -> QgsGeometry:
    """Nesnenin yalnız geometrisi (bütün sütunlarla okumak Kontrol sanal alanını hesaplatır)."""
    f = next(katman.getFeatures(QgsFeatureRequest(fid).setNoAttributes()), None)
    return QgsGeometry(f.geometry()) if f is not None else QgsGeometry()


def en_yakin_aks(yolorta, nokta: QgsPointXY, tol: float):
    """(nesne, uzaklık) ya da (None, None). Adaylar yalnız geometriyle okunur; seçilen aks Kontrol dışındaki
    bütün sütunlarıyla döner."""
    p = QgsGeometry.fromPointXY(nokta)
    kutu = p.boundingBox()
    kutu.grow(tol)
    adaylar = [(f.geometry().distance(p), f) for f in yolorta.getFeatures(
        QgsFeatureRequest().setFilterRect(kutu).setNoAttributes()) if f.hasGeometry()]
    adaylar = [t for t in adaylar if t[0] <= tol]
    if not adaylar:
        return None, None
    d, f = min(adaylar, key=lambda t: t[0])
    alt = getattr(yolorta, "layer", yolorta)
    tam = next(alt.getFeatures(QgsFeatureRequest(f.id()).setSubsetOfAttributes(_sutunlar(alt))), None)
    return (tam if tam is not None else f), d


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


def _cizgi_noktalari(g: QgsGeometry) -> list:
    if g is None or g.isEmpty():
        return []
    pl = g.asMultiPolyline()[0] if g.isMultipart() else g.asPolyline()
    return [QgsPointXY(p) for p in pl]


def _kesisim_noktalari(g: QgsGeometry, akslar) -> list:
    out = []
    for a in akslar:
        if a is None or a.isEmpty():
            continue
        k = g.intersection(a)
        if not k.isEmpty():
            out += [QgsPointXY(v.x(), v.y()) for v in k.vertices()]
    return out


def _alt_cizgi(g: QgsGeometry, d0: float, d1: float) -> QgsGeometry:
    """Çizginin baştan ``d0`` ile ``d1`` metre arasındaki kısmı."""
    pl = _cizgi_noktalari(g)
    out = [QgsPointXY(g.interpolate(d0).asPoint())]
    yol = 0.0
    for a, b in zip(pl, pl[1:]):
        yol += a.distance(b)
        if d0 < yol < d1:
            out.append(QgsPointXY(b))
    out.append(QgsPointXY(g.interpolate(d1).asPoint()))
    return QgsGeometry.fromPolylineXY(out)


def dik_aks(aks: QgsGeometry, nokta: QgsPointXY, uzunluk: float = 0.0, yan_nokta: QgsPointXY | None = None,
            tol: float = 0.01) -> QgsGeometry:
    """Aksa dik yeni aks; başı aks üzerindeki ayak noktasıdır.

    ``nokta`` aksa ``tol``'den uzaksa: ayak noktasından ``nokta``'ya (noktadan aksa inen dik).
    Aks üzerindeyse: ayak noktasından ``yan_nokta``nın bulunduğu yana ``uzunluk`` metre. Ayak aks
    parçasının ucuna düşüyorsa (dik inilemiyorsa) ValueError."""
    import math
    sq, ayak, sonraki, _sol = aks.closestSegmentWithContext(nokta)
    if sq < 0 or sonraki < 1:
        raise ValueError("Yol aksı seçilmedi.")
    ayak = QgsPointXY(ayak)
    a, b = QgsPointXY(aks.vertexAt(sonraki - 1)), QgsPointXY(aks.vertexAt(sonraki))
    boy = a.distance(b)
    if boy < 1e-9:
        raise ValueError("Aks parçası belirsiz.")
    ux, uy = (b.x() - a.x()) / boy, (b.y() - a.y()) / boy
    nx, ny = -uy, ux
    uzak = math.sqrt(sq)
    if uzak > tol:
        if min(ayak.distance(a), ayak.distance(b)) < 1e-6:
            raise ValueError("Noktadan bu aks parçasına dik inilemiyor (ayak parçanın dışına düşüyor).")
        return QgsGeometry.fromPolylineXY([ayak, QgsPointXY(nokta)])
    if uzunluk <= 0:
        raise ValueError("Aks üzerinden başlayan dik yol için uzunluk verin.")
    if yan_nokta is None:
        raise ValueError("Dik yolun gideceği yana tıklayın.")
    if (yan_nokta.x() - ayak.x()) * nx + (yan_nokta.y() - ayak.y()) * ny < 0:
        nx, ny = -nx, -ny
    return QgsGeometry.fromPolylineXY([ayak, QgsPointXY(ayak.x() + nx * uzunluk, ayak.y() + ny * uzunluk)])


def kesisme_acisi(a: QgsGeometry, b: QgsGeometry, nokta: QgsPointXY) -> float:
    """İki çizginin ``nokta``ya en yakın parçaları arasındaki açı (0-90°)."""
    import math

    def yon(g):
        _sq, _p, s, _l = g.closestSegmentWithContext(nokta)
        p1, p2 = g.vertexAt(s - 1), g.vertexAt(s)
        return math.atan2(p2.y() - p1.y(), p2.x() - p1.x())
    d = abs(math.degrees(yon(a) - yon(b))) % 180.0
    return min(d, 180.0 - d)


def aks_kirp(aks: QgsGeometry, akslar, nokta: QgsPointXY):
    """Tıklanan uç, kestiği son aksta kırpılır. Dönüş: (yeni geometri, kırpılan m).
    Uç bir aksı geçmiyorsa ValueError."""
    pl = _cizgi_noktalari(aks)
    if len(pl) < 2:
        raise ValueError("Aks belirsiz.")
    g = QgsGeometry.fromPolylineXY(pl)
    toplam = g.length()
    bas = pl[0].distance(nokta) <= pl[-1].distance(nokta)
    kesimler = sorted(g.lineLocatePoint(QgsGeometry.fromPointXY(p)) for p in _kesisim_noktalari(g, akslar))
    kesimler = [c for c in kesimler if 1e-3 < c < toplam - 1e-3]
    if not kesimler:
        raise ValueError("Bu uç başka bir aksı geçmiyor.")
    yeni = _alt_cizgi(g, kesimler[0], toplam) if bas else _alt_cizgi(g, 0.0, kesimler[-1])
    return yeni, toplam - yeni.length()


def tasma(aks: QgsGeometry, akslar, nokta: QgsPointXY):
    """Tıklanan ucun son kesişimden sonraki fazlalığı (m); uç bir aksı geçmiyorsa None."""
    pl = _cizgi_noktalari(aks)
    if len(pl) < 2:
        return None
    g = QgsGeometry.fromPolylineXY(pl)
    toplam = g.length()
    kesimler = [c for c in sorted(g.lineLocatePoint(QgsGeometry.fromPointXY(p)) for p in _kesisim_noktalari(g, akslar))
                if 1e-3 < c < toplam - 1e-3]
    if not kesimler:
        return None
    return kesimler[0] if pl[0].distance(nokta) <= pl[-1].distance(nokta) else toplam - kesimler[-1]


def tasan_parca_mi(aks: QgsGeometry, akslar, nokta: QgsPointXY, kirp_siniri: float) -> bool:
    """Düğümlerde bölünmüş ağda kavşağı geçen kısa taşma parçası mı: tıklanan uç boşta, öbür uç
    bir düğümde ve o düğümde parçayı aynı doğrultuda sürdüren (±10°) bir aks var; boyu sınırdan kısa."""
    import math
    pl = _cizgi_noktalari(aks)
    if len(pl) < 2 or aks.length() > kirp_siniri:
        return False
    bas = pl[0].distance(nokta) <= pl[-1].distance(nokta)
    uc, kok, kok_komsu = (pl[0], pl[-1], pl[-2]) if bas else (pl[-1], pl[0], pl[1])
    uc_g = QgsGeometry.fromPointXY(uc)
    if any(a.distance(uc_g) <= 0.05 for a in akslar):
        return False
    yon = math.atan2(kok.y() - kok_komsu.y(), kok.x() - kok_komsu.x())  # parçanın içinden köke
    yon = math.atan2(-math.sin(yon), -math.cos(yon))  # kökten uca
    for a in akslar:
        apl = _cizgi_noktalari(a)
        if len(apl) < 2:
            continue
        for u, k in ((apl[0], apl[1]), (apl[-1], apl[-2])):
            if u.distance(kok) > 0.05:
                continue
            # Sürdüren aks köke gelir: doğrultusu (komşu → kök) parçanın (kök → uç) doğrultusuyla aynı.
            ay = math.atan2(u.y() - k.y(), u.x() - k.x())
            fark = abs((math.degrees(ay - yon) + 180.0) % 360.0 - 180.0)
            if fark <= 10.0:
                return True
    return False


def aks_uzat_kirp(aks: QgsGeometry, akslar, nokta: QgsPointXY, kirp_siniri: float = 20.0, en_cok: float = 500.0):
    """Uzat/kırp tek işlem. Tıklanan uç bir aksı geçmiş ve son kesişimden sonraki fazlalık
    ``kirp_siniri``ndan kısaysa kırpılır; düğümlerde bölünmüş ağda kavşağı geçen kısa taşma parçası
    bütünüyle kalkar; öbür durumlarda uç, doğrultusunda ilk kestiği aksa uzar (``aks_uzat``).

    Dönüş: (yeni geometri ya da parça silinecekse None, "kirpildi" | "silindi" | "uzatildi", m)."""
    pl = _cizgi_noktalari(aks)
    if len(pl) < 2:
        raise ValueError("Aks belirsiz.")
    uc = pl[0] if pl[0].distance(nokta) <= pl[-1].distance(nokta) else pl[-1]
    degiyor = any(a.distance(QgsGeometry.fromPointXY(uc)) <= 0.05 for a in akslar if a is not None and not a.isEmpty())
    fazla = tasma(aks, akslar, nokta)
    if fazla is not None and not degiyor and fazla <= kirp_siniri:
        yeni, m = aks_kirp(aks, akslar, nokta)
        return yeni, "kirpildi", m
    if fazla is None and tasan_parca_mi(aks, akslar, nokta, kirp_siniri):
        return None, "silindi", aks.length()
    yeni, m = aks_uzat(aks, akslar, nokta, en_cok)
    return yeni, "uzatildi", m


def yol_ekle_parcala(aks: QgsGeometry, profil) -> dict:
    """Yeni Yolorta'yı platformuyla yazar, kesişimlerde böler ve yeni yolun değdiği aksların çevresini
    yerel olarak yeniden kurar: MPYY Yol Çiz'in yazma yolunun aynısı (``MpyyYolCizimAraci._yaz``).
    Tek Ctrl+Z için çağıran ``geri_alma_etiketi`` içinde çağırır."""
    from types import SimpleNamespace

    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        raise ValueError("Projede bulunamayan katman: " + ", ".join(eksik))
    return MpyyYolCizimAraci._yaz(SimpleNamespace(katmanlar=katmanlar, profil=profil), aks, {})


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
def _uclari_sinira_yasla(g: QgsGeometry, cizgi: QgsGeometry, tol: float = 0.01):
    """Çizgi uçlarından ada sınırına ``tol``'den yakın ama tam değmeyenleri sınırdaki en yakın noktaya taşır ve o
    noktayı adanın sınırına köşe olarak ekler. Çizgi yol platformunda kırpılınca ucu, adanın sınırından
    ~1e-7 m ayrık kalabilir (iki sınır ayrı işlemlerle üretilmiştir); düğümleme bunu değme saymaz, uç sarkık
    kalır ve ada bölünmez. Dönüş: (ada, çizgi) kopyaları."""
    g, cizgi = QgsGeometry(g), QgsGeometry(cizgi)
    sinir = QgsGeometry(g.constGet().boundary())
    yeni_parcalar = []
    for parca in cizgi.asGeometryCollection():
        noktalar = [QgsPointXY(n) for n in (parca.asPolyline() if not parca.isMultipart() else parca.asMultiPolyline()[0])]
        if len(noktalar) < 2:
            yeni_parcalar.append(parca)
            continue
        for i in (0, len(noktalar) - 1):
            nokta = QgsGeometry.fromPointXY(noktalar[i])
            uzaklik = sinir.distance(nokta)
            if uzaklik <= 0.0 or uzaklik > tol:
                continue
            _kare, en_yakin, sonraki, _taraf = g.closestSegmentWithContext(noktalar[i])
            if sonraki < 0:
                continue
            if QgsGeometry.fromPointXY(en_yakin).distance(nokta) > tol:
                continue
            if not any(abs(v.x() - en_yakin.x()) < 1e-12 and abs(v.y() - en_yakin.y()) < 1e-12 for v in g.vertices()):
                g.insertVertex(en_yakin.x(), en_yakin.y(), sonraki)
            noktalar[i] = en_yakin
        yeni_parcalar.append(QgsGeometry.fromPolylineXY(noktalar))
    return g, (QgsGeometry.collectGeometry(yeni_parcalar) if len(yeni_parcalar) > 1 else yeni_parcalar[0])


def ada_bol(katman, fid, cizgi: QgsGeometry) -> int:
    """Adayı çizgiyle böler; parçalar aynı niteliklerle ayrı ada olur. Dönüş: parça sayısı."""
    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import _alt, _parcalara_yaz
    alt = _alt(katman)
    g = _geometri(alt, fid)
    g, cizgi = _uclari_sinira_yasla(g, cizgi)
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


def uzun_eksen(geom: QgsGeometry) -> tuple:
    """Adanın en küçük döndürülmüş sınırlayıcı dikdörtgeninin uzun kenarı doğrultusunda birim vektör.
    (Kırık çok köşeli kenarlarda en uzun tek kenardan daha kararlıdır.)"""
    sonuc = geom.orientedMinimumBoundingBox()
    kutu = sonuc[0] if isinstance(sonuc, tuple) else sonuc
    halka = kutu.asPolygon()[0] if not kutu.isMultipart() else kutu.asMultiPolygon()[0][0]
    if len(halka) < 4:
        return 1.0, 0.0
    a, b = max(((halka[i], halka[i + 1]) for i in range(len(halka) - 1)), key=lambda e: e[0].distance(e[1]))
    boy = a.distance(b)
    return ((b.x() - a.x()) / boy, (b.y() - a.y()) / boy) if boy > 0 else (1.0, 0.0)


def esit_parcalar(geom: QgsGeometry, n: int, dogrultu: tuple | None = None, tolerans: float = 1e-5) -> list:
    """Adayı ``n`` eşit alanlı şeride böler. Kesimler ``dogrultu`` (birim vektör; verilmezse adanın
    uzun ekseni) doğrultusuna diktir: şeritler uzun kenar boyunca sıralanır. Her kesim ikiye bölme
    aramasıyla bulunur (alan farkı toplamın ``tolerans`` katından küçük). Dönüş: n poligon."""
    from .mpyy_road import hassas_kesisim, _polygonal
    n = int(n)
    if n < 2:
        raise ValueError("En az iki parçaya bölünür.")
    g = _polygonal(QgsGeometry(geom).makeValid())
    if g is None or g.area() < 1.0:
        raise ValueError("Ada alanı belirsiz.")
    ux, uy = dogrultu if dogrultu is not None else uzun_eksen(g)
    boy = (ux * ux + uy * uy) ** 0.5
    if boy == 0:
        raise ValueError("Doğrultu belirsiz.")
    ux, uy = ux / boy, uy / boy
    vx, vy = -uy, ux
    koseler = [QgsPointXY(v.x(), v.y()) for v in g.vertices()]
    us = [p.x() * ux + p.y() * uy for p in koseler]
    vs = [p.x() * vx + p.y() * vy for p in koseler]
    umin, umax, vmin, vmax = min(us) - 1.0, max(us) + 1.0, min(vs) - 1.0, max(vs) + 1.0
    toplam = g.area()

    def nk(u, v):
        return QgsPointXY(u * ux + v * vx, u * uy + v * vy)

    def serit(u0, u1):
        kutu = QgsGeometry.fromPolygonXY([[nk(u0, vmin), nk(u1, vmin), nk(u1, vmax), nk(u0, vmax), nk(u0, vmin)]])
        k = hassas_kesisim(g, kutu)
        return _polygonal(k) if k is not None and not k.isEmpty() else None

    def oncesi(u):
        s = serit(umin, u)
        return s.area() if s is not None else 0.0

    kesimler = [umin]
    for k in range(1, n):
        hedef = toplam * k / n
        alt, ust = kesimler[-1], umax
        orta = (alt + ust) / 2
        for _i in range(100):
            orta = (alt + ust) / 2
            a = oncesi(orta)
            if abs(a - hedef) <= toplam * tolerans:
                break
            if a < hedef:
                alt = orta
            else:
                ust = orta
        kesimler.append(orta)
    kesimler.append(umax)
    parcalar = [serit(u0, u1) for u0, u1 in zip(kesimler, kesimler[1:])]
    if any(p is None or p.area() < 1e-6 for p in parcalar):
        raise ValueError("Ada bu doğrultuda eşit parçalara bölünemedi.")
    return parcalar


def ada_esit_bol(katman, fid, n: int, dogrultu: tuple | None = None) -> list:
    """Adayı ``n`` eşit alanlı şeride böler; parçalar aynı niteliklerle ayrı ada olur (``ada_bol`` gibi:
    AdaNo en büyük parçada kalır, öbürleri sonraki numaralandırmada numara alır). Tek geri alma adımı.
    Dönüş: parça alanları (m²)."""
    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import _alt, _parcalara_yaz
    alt = _alt(katman)
    parcalar = esit_parcalar(_geometri(alt, fid), n, dogrultu)
    _duzenle(alt, f"Adayı {int(n)} eşit parçaya böl", lambda: _parcalara_yaz(katman, fid, parcalar))
    return [p.area() for p in parcalar]


def ada_birlestir(katman, fidler: list) -> QgsGeometry:
    """Adaları ilkinde birleştirir (ilkinin nitelikleri kalır), diğerleri silinir."""
    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import _alt, _polygonal, _yazilabilir
    alt = _alt(katman)
    if len(fidler) < 2:
        raise ValueError("Birleştirmek için en az iki ada seçin.")
    geomlar = [_geometri(alt, fid) for fid in fidler]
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
    g = _geometri(alt, fid)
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


def _statu_hedefi(fonksiyon: str, project):
    """(statü katalog satırı, yazılacak katman)."""
    from .nip_workspace import find_mpyy_layer
    satir = next((s for s in statu_fonksiyonlari() if s["fonksiyon"] == fonksiyon), None)
    if satir is None:
        raise ValueError(f"Bir statü değil: {fonksiyon}")
    alan = birlesik_alan(project)
    hedef = alan if alan is not None else find_mpyy_layer(satir["mpyy_tur"], project)
    if hedef is None:
        raise ValueError(f"{satir['mpyy_tur']} tablosu projede yüklü değil.")
    return satir, hedef


def _statu_yaz(fonksiyon: str, geomlar: list, project, komut: str) -> tuple:
    """Statü nesnelerini tek geri alma adımıyla yazar. Dönüş: (katman, [yazılan geometri])."""
    from qgis.core import QgsVectorLayerUtils

    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import _alt, _yazilabilir
    satir, hedef = _statu_hedefi(fonksiyon, project)
    alanlar = hedef.fields()
    degerler = dict(json.loads(satir["kosullar"]))
    if alanlar.indexOf("fonksiyon") >= 0:
        degerler.update({"fonksiyon": fonksiyon, "ust_grup": satir["detay_sinifi"],
                         "alt_sinif": satir["detay_alt_sinifi"], "mpyy_tur": satir["mpyy_tur"]})
    nitelik = {alanlar.indexOf(k): v for k, v in degerler.items() if alanlar.indexOf(k) >= 0}
    nesneler = []
    for geom in geomlar:
        nesne = QgsVectorLayerUtils.createFeature(_alt(hedef), _yazilabilir(hedef, geom), nitelik)
        if alanlar.indexOf("fid") >= 0:
            nesne.setAttribute(alanlar.indexOf("fid"), None)
        nesneler.append(nesne)

    def ekle():
        for nesne in nesneler:
            if not _alt(hedef).addFeature(nesne):
                raise ValueError(f"{hedef.name()} katmanına yazılamadı.")
    _duzenle(_alt(hedef), komut, ekle)
    _alt(hedef).triggerRepaint()
    return _alt(hedef), geomlar


def statu_ekle(fonksiyon: str, geom: QgsGeometry, project=None) -> dict:
    """Statüyü kendi türüne yazar (birleşik şemada alan katmanı, resmî şemada türün tablosu).
    Adalara dokunmaz; statü arazi kullanımı değildir. Dönüş: {"katman", "alan_m2"}."""
    from .mpyy_road import _polygonal
    project = project or QgsProject.instance()
    _statu_hedefi(fonksiyon, project)
    geom = _polygonal(QgsGeometry(geom).makeValid())
    if geom is None or geom.area() < 1.0:
        raise ValueError("Statü alanı en az 1 m² olmalı.")
    katman, _g = _statu_yaz(fonksiyon, [geom], project, f"Statü: {fonksiyon}")
    return {"katman": katman, "alan_m2": round(geom.area(), 1)}


def plan_katmani_mi(katman, project=None) -> bool:
    """Katman planın kendi katmanı mı (birleşik nip_* ya da resmî şemanın MPYY tabloları, ara katman)?"""
    from .nip_birlesik import birlesik_katman
    project = project or QgsProject.instance()
    kimlikler = {k.id() for k in ada_katmanlari(project)}
    for sinif in ("alan", "cizgi", "nokta"):
        k = birlesik_katman(sinif, project)
        if k is not None:
            kimlikler.add(k.id())
    if katman.id() in kimlikler:
        return True
    try:
        from .nip_workspace import find_mpyy_layer
        return any(find_mpyy_layer(s["mpyy_tur"], project) is katman for s in statu_fonksiyonlari())
    except Exception:  # resmî şema taraması yarım projede okunamayabilir
        return False


def statu_onerisi(kaynak, fidler=None) -> str | None:
    """Kaynak nesnelerin nitelik değerlerinden statü önerisi: değeri bir statünün adını (ya da adın tamamını
    içeren) metin olan en sık statü. "KENTSEL SİT", "Kentsel sit alanı", "III. derece arkeolojik sit" gibi."""
    from collections import Counter

    from .tire_constants import norm_tr
    adlar = [(norm_tr(s["fonksiyon"]), s["fonksiyon"]) for s in statu_fonksiyonlari()]
    kisalar = [(a.replace(" ALANI", "").replace(" SINIRI", "").strip(), f) for a, f in adlar]
    metin_alanlari = [i for i in range(kaynak.fields().count()) if not kaynak.fields().at(i).isNumeric()]
    if not metin_alanlari:
        return None
    sayac = Counter()
    istek = QgsFeatureRequest().setSubsetOfAttributes(metin_alanlari).setFlags(QgsFeatureRequest.Flag.NoGeometry)
    if fidler:
        istek.setFilterFids(list(fidler))
    istek.setLimit(500)
    for f in kaynak.getFeatures(istek):
        for i in metin_alanlari:
            v = f.attribute(i)
            if v is None or (hasattr(v, "isNull") and v.isNull()) or not str(v).strip():
                continue
            d = norm_tr(str(v))
            en = None
            for (a, fonk), (k, _f) in zip(adlar, kisalar):
                if d == a or d == k:
                    en = (1000, fonk)
                    break
                if len(k) >= 6 and k in d and (en is None or len(k) > en[0]):
                    en = (len(k), fonk)
            if en:
                sayac[en[1]] += 1
    return sayac.most_common(1)[0][0] if sayac else None


def katmandan_statu_al(fonksiyon: str, kaynak, sadece_secili: bool | None = None, birlestir: bool = False,
                       kirp: bool = False, project=None) -> dict:
    """Başka bir poligon katmanının nesnelerinden statü (sit alanı, koruma kuşağı ...): geometri olduğu gibi
    alınır, fonksiyon ve MPYY türü statünün kendisidir. Adalara dokunmaz, tek geri alma adımıdır.

    ``sadece_secili`` None ise kaynakta seçim varsa yalnız seçililer, yoksa hepsi. ``birlestir``: tek statü
    nesnesi. ``kirp``: plan onama sınırıyla kırp (sınır yoksa kırpılmaz). Dönüş: {"eklenen", "kaynak",
    "atlanan", "alan_m2", "kirpildi"}."""
    from qgis.core import QgsCoordinateTransform, QgsWkbTypes

    from .mpyy_road import _polygonal, hassas_kesisim
    project = project or QgsProject.instance()
    _satir, hedef = _statu_hedefi(fonksiyon, project)
    if kaynak is None or not kaynak.isValid():
        raise ValueError("Kaynak katman yok.")
    if QgsWkbTypes.geometryType(kaynak.wkbType()) != QgsWkbTypes.GeometryType.PolygonGeometry:
        raise ValueError(f"{kaynak.name()} poligon katmanı değil.")
    if plan_katmani_mi(kaynak, project):
        raise ValueError("Kaynak, planın kendi katmanı olamaz: planın adalarından statü kurmak için adaları "
                         "seçip Statü ata menüsünden statüyü seçin.")
    if sadece_secili is None:
        sadece_secili = kaynak.selectedFeatureCount() > 0
    istek = QgsFeatureRequest().setNoAttributes()
    if sadece_secili:
        if not kaynak.selectedFeatureCount():
            raise ValueError(f"{kaynak.name()} katmanında seçili nesne yok.")
        istek.setFilterFids(list(kaynak.selectedFeatureIds()))
    donusum = QgsCoordinateTransform(kaynak.crs(), hedef.crs(), project) if kaynak.crs() != hedef.crs() else None
    sinir = plan_siniri(project, hedef.crs()) if kirp else None
    geomlar, atlanan, toplam = [], 0, 0
    for f in kaynak.getFeatures(istek):
        toplam += 1
        if not f.hasGeometry() or f.geometry().isEmpty():
            atlanan += 1
            continue
        g = QgsGeometry(f.geometry())
        if donusum is not None:
            try:
                g.transform(donusum)
            except Exception:  # dönüştürülemeyen nesne atlanır, sayısı bildirilir
                atlanan += 1
                continue
        g = _polygonal(g.makeValid())
        if g is not None and sinir is not None:
            g = _polygonal(hassas_kesisim(g, sinir)) if g.intersects(sinir) else None
        if g is None or g.area() < 1.0:
            atlanan += 1
            continue
        geomlar.append(g)
    if not geomlar:
        raise ValueError(f"{kaynak.name()}: statüye çevrilecek alan bulunamadı ({atlanan} nesne atlandı).")
    if birlestir and len(geomlar) > 1:
        geomlar = [_polygonal(QgsGeometry.unaryUnion(geomlar))]
    _statu_yaz(fonksiyon, geomlar, project, f"Statü getir: {fonksiyon} ({kaynak.name()})")
    return {"eklenen": len(geomlar), "kaynak": toplam, "atlanan": atlanan,
            "alan_m2": round(sum(g.area() for g in geomlar), 1), "kirpildi": sinir is not None}


# ---------------------------------------------------------------------------
# Çizgisel kullanımlar (demiryolu, raylı toplu taşıma, enerji/boru hattı ...)
# ---------------------------------------------------------------------------
def hat_fonksiyonlari() -> list:
    """Çizilebilecek yol dışı çizgisel kullanımlar (Ek-1e çizgi satırları; Yolorta ve AdaKenari hariç)."""
    from .nip_birlesik import katalog_satirlari
    return [s for s in katalog_satirlari()
            if s["geometri"] == "cizgi" and s["mpyy_tur"] not in ("Yolorta", "AdaKenari")]


def hat_ekle(fonksiyon: str, geom: QgsGeometry, project=None) -> dict:
    """Çizgisel kullanımı (demiryolu, raylı hat, enerji nakil, boru hattı ...) kendi türüne yazar.

    Birleşik şemada çizgi katmanına (mpyy_tur != 'Yolorta' olduğundan yol motoruna karışmaz), resmî
    şemada türün tablosuna yazar. Dönüş: {"katman", "uzunluk_m"}.
    """
    from qgis.core import QgsVectorLayerUtils

    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import _alt, _yazilabilir
    from .nip_workspace import find_mpyy_layer
    project = project or QgsProject.instance()
    if fonksiyon == ELLE_ADA_KENARI:
        return elle_ada_kenari_ekle(geom, project)
    satir = next((s for s in hat_fonksiyonlari() if s["fonksiyon"] == fonksiyon), None)
    if satir is None:
        raise ValueError(f"Çizilebilir bir hat fonksiyonu değil: {fonksiyon}")
    geom = QgsGeometry(geom)
    if geom is None or geom.isEmpty() or geom.length() < 0.5:
        raise ValueError("Hat en az 0,5 m uzunluğunda olmalı.")
    cizgi = birlesik_cizgi(project)
    hedef = cizgi if cizgi is not None else find_mpyy_layer(satir["mpyy_tur"], project)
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
    _duzenle(_alt(hedef), f"Hat: {fonksiyon}", ekle)
    _alt(hedef).triggerRepaint()
    return {"katman": _alt(hedef), "uzunluk_m": round(geom.length(), 1)}


# ---------------------------------------------------------------------------
# Yolsuz ada kenarı: yol olmayan yerde adayı kapatan çizgi
# ---------------------------------------------------------------------------
ELLE_ADA_KENARI = "ADA KENARI (ÖNERİLEN)"


def elle_ada_kenari_ekle(geom: QgsGeometry, project=None, adalari_kur: bool = True) -> dict:
    """Yol olmayan yerde (yeşil alan, dere, kullanım sınırı ...) adayı kapatan ada kenarını çizer.

    Birleşik şemada çizgi katmanına AdaKenari (ÖNERİLEN) olarak, ``ElleKenar = 1`` işaretiyle yazılır. Yol
    motoru bu kenarı görmez: Yol Ağını Onar onu silmez ya da yeniden kurmaz; ada üretimi onu yol kenarları gibi
    kapatıcı çizgi sayar. Çizginin yol platformunun içinde kalan kısmı atılır. ``adalari_kur`` ise çizginin
    baştan sona kestiği adalar bölünür (parçalar aynı niteliklerle) ve çizginin kapattığı yeni bloklar
    fonksiyonsuz ada olarak üretilir. Silmek için çizgiyi öznitelik tablosundan ya da haritadan silin.

    Dönüş: {"katman", "uzunluk_m", "parca", "bolunen_ada", "yeni_ada"}."""
    from qgis.core import QgsVectorLayerUtils

    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import ADA_KENARI_KALINLIK, ADA_KENARI_TIPI, _line_parts, _uc_noktalari, _union, _yazilabilir
    from .nip_birlesik import birlesik_katman, fonksiyon_satiri
    from .nip_workspace import ELLE_KENAR, elle_kenar_alani_tamamla
    project = project or QgsProject.instance()
    cizgi = birlesik_cizgi(project)
    alan = birlesik_katman("alan", project)
    if cizgi is None or alan is None:
        raise ValueError("Yolsuz ada kenarı birleşik şemada çizilir: birleşik plan veritabanını yükleyin.")
    geom = QgsGeometry(geom)
    if geom is None or geom.isEmpty() or geom.length() < 0.5:
        raise ValueError("Ada kenarı en az 0,5 m uzunluğunda olmalı.")
    istek = QgsFeatureRequest().setFilterRect(geom.boundingBox()).setFilterExpression(
        "\"mpyy_tur\" = 'DigerYolNesneleri'").setSubsetOfAttributes(["mpyy_tur"], alan.fields())
    platform = _union([f.geometry() for f in alan.getFeatures(istek) if f.hasGeometry()])
    ham = QgsGeometry(geom)  # öğrencinin çizdiği çizgi (uçları)
    if platform is not None and not platform.isEmpty():
        geom = geom.difference(platform)
    parcalar = [p for p in _line_parts(geom) if p.length() >= 0.5] if geom is not None else []
    if platform is not None and not platform.isEmpty() and len(parcalar) > 1:
        # Yolun öte yanına taşan uç (çizgi yolu geçip biraz uzamış): öğrencinin çizgisinin ucunu taşıyan,
        # öbür ucu platforma dayanan ve kısa parça kenar sayılmaz.
        toplam = sum(p.length() for p in parcalar)
        uclar = [QgsGeometry.fromPointXY(QgsPointXY(u)) for u in _uc_noktalari(ham)]

        def tasma(p):
            return (p.length() < 0.2 * toplam and any(u.distance(p) < 1e-6 for u in uclar)
                    and p.distance(platform) < 1e-3)
        parcalar = [p for p in parcalar if not tasma(p)] or parcalar
    if not parcalar:
        raise ValueError("Çizgi tamamen yol platformunun içinde: yolsuz ada kenarı yol olmayan yere çizilir.")
    acik_uc = _acik_uclar(cizgi, platform, parcalar, project)
    elle_kenar_alani_tamamla(cizgi)
    alanlar = cizgi.fields()
    satir = fonksiyon_satiri("AdaKenari", {"AdaKenariCizgiTip": ADA_KENARI_TIPI}, "cizgi") or {}
    degerler = {"fonksiyon": satir.get("fonksiyon", ELLE_ADA_KENARI), "mpyy_tur": "AdaKenari",
                "ust_grup": satir.get("detay_sinifi"), "alt_sinif": satir.get("detay_alt_sinifi"),
                "AdaKenariCizgiTip": ADA_KENARI_TIPI, "CizgiKalinligi": ADA_KENARI_KALINLIK, ELLE_KENAR: 1}
    nesneler = []
    for p in parcalar:
        n = QgsVectorLayerUtils.createFeature(
            cizgi, _yazilabilir(cizgi, p), {alanlar.indexOf(k): v for k, v in degerler.items() if alanlar.indexOf(k) >= 0})
        if alanlar.indexOf("fid") >= 0:
            n.setAttribute(alanlar.indexOf("fid"), None)
        nesneler.append(n)

    def ekle():
        for n in nesneler:
            if not cizgi.addFeature(n):
                raise ValueError(f"{cizgi.name()} katmanına yazılamadı.")
    onceki = _elle_kenar_fidleri(cizgi)
    _duzenle(cizgi, "Yolsuz ada kenarı", ekle)
    sonuc = {"katman": cizgi, "uzunluk_m": round(sum(p.length() for p in parcalar), 1), "parca": len(parcalar),
             "bolunen_ada": 0, "yeni_ada": 0, "acik_uc": acik_uc}
    if adalari_kur:
        sonuc.update(_elle_kenar_adalari(alan, parcalar, project))
        if sonuc["bolunemeyen"] and not acik_uc:
            # Çizgi adanın içinden geçiyor, uçları da bir kenara değiyor ama ada bölünemedi: kenar bırakılırsa
            # ada sessizce bütün kalır. Kenarı kaldır, nedenini söyle.
            _elle_kenarlari_sil(cizgi, _elle_kenar_fidleri(cizgi) - onceki)
            fid, neden = sonuc["bolunemeyen"][0]
            raise ValueError(f"Yolsuz ada kenarı {fid} numaralı adayı bölemedi ({neden}); kenar eklenmedi. "
                             "Uçlarını adanın kenarına ya da yolun ada kenarına yakalayıp yeniden çizin.")
    cizgi.triggerRepaint()
    return sonuc


def _elle_kenar_fidleri(cizgi) -> set:
    from .mpyy_road import _alt
    alt = _alt(cizgi)
    if alt.fields().indexOf("ElleKenar") < 0:
        return set()
    istek = QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry).setSubsetOfAttributes(["ElleKenar"], alt.fields())
    return {f.id() for f in alt.getFeatures(istek) if f["ElleKenar"] == 1}


def _elle_kenarlari_sil(cizgi, fidler) -> None:
    from ..maptools.mpyy_road_tool import _duzenle
    from .mpyy_road import _alt
    alt = _alt(cizgi)
    _duzenle(alt, "Yolsuz ada kenarı geri al", lambda: alt.deleteFeatures(list(fidler)))


def _acik_uclar(cizgi, platform, parcalar, project, tol: float = 1e-3) -> int:
    """Hiçbir kenara değmeyen uç sayısı: ucun yol platformuna (yolun ada kenarı onun sınırıdır), bir ada kenarına
    (motorun ya da elle), plan sınırına ya da aynı çizginin başka bir parçasına ``tol``'den yakın olması gerekir.
    Açık uçlu kenar bloğu kapatmaz."""
    from .mpyy_road import _alt, _uc_noktalari
    kutu = QgsGeometry.unaryUnion(parcalar).boundingBox()
    kutu.grow(1.0)
    dayanak = [platform] if platform is not None and not platform.isEmpty() else []
    alt = _alt(cizgi)
    istek = QgsFeatureRequest().setFilterRect(kutu).setFilterExpression("\"mpyy_tur\" = 'AdaKenari'") \
        .setSubsetOfAttributes(["mpyy_tur"], alt.fields())
    dayanak += [QgsGeometry(f.geometry()) for f in alt.getFeatures(istek) if f.hasGeometry()]
    sinir = plan_siniri(project, alt.crs())
    if sinir is not None and not sinir.isEmpty():
        dayanak.append(QgsGeometry(sinir.constGet().boundary()))
    acik = 0
    for p in parcalar:
        for i, u in enumerate(_uc_noktalari(p)):
            u = QgsGeometry.fromPointXY(QgsPointXY(u))
            if any(d.distance(u) <= tol for d in dayanak) or _kendine_degiyor(p, i == 0, u, tol):
                continue
            acik += 1
    return acik


def _kendine_degiyor(parca: QgsGeometry, bas: bool, u: QgsGeometry, tol: float) -> bool:
    """Uç, çizginin kendisine (öteki ucuna ya da gövdesine) değiyor mu: halka ya da kendine dönen çizgi. Ucun
    bağlı olduğu ilk (son) doğru parçası sayılmaz."""
    noktalar = parca.asMultiPolyline()[0] if parca.isMultipart() else parca.asPolyline()
    govde = noktalar[1:] if bas else noktalar[:-1]
    if len(govde) == 1:
        return QgsGeometry.fromPointXY(QgsPointXY(govde[0])).distance(u) <= tol
    return len(govde) >= 2 and QgsGeometry.fromPolylineXY([QgsPointXY(n) for n in govde]).distance(u) <= tol


def _elle_kenar_adalari(alan, parcalar, project) -> dict:
    """Yolsuz ada kenarının baştan sona kestiği adalar bölünür, kapattığı yeni bloklar ada olur."""
    from ..maptools.mpyy_road_tool import adalari_uret
    from .mpyy_turleri import MOSAIC_TYPES
    bolunen = 0
    basarisiz = []  # çizginin içinden geçtiği ama bölemediği adalar [(fid, neden)]
    cizgi = QgsGeometry.unaryUnion(parcalar)
    mozaik = ", ".join(f"'{t}'" for t in MOSAIC_TYPES if t != "DigerYolNesneleri")
    istek = QgsFeatureRequest().setFilterRect(cizgi.boundingBox()).setFilterExpression(
        f"\"mpyy_tur\" IN ({mozaik}) OR coalesce(\"mpyy_tur\", '') = ''").setSubsetOfAttributes(
        ["mpyy_tur"], alan.fields())
    for f in list(alan.getFeatures(istek)):
        if not f.hasGeometry() or not f.geometry().intersects(cizgi):
            continue
        try:
            if ada_bol(alan, f.id(), cizgi) > 1:
                bolunen += 1
        except ValueError as exc:
            # Çizgi adanın kenarına değiyorsa sorun yok; adanın içinden geçip bölemediyse bu bir hatadır.
            g = f.geometry()
            if cizgi.difference(QgsGeometry(g.constGet().boundary())).intersection(g).length() >= 0.5:
                basarisiz.append((f.id(), str(exc)))
    yeni = 0
    try:
        yeni = int((adalari_uret(project, secimle=False, yerel=cizgi.boundingBox().buffered(5.0)) or {})
                   .get("eklenen", 0) or 0)
    except ValueError:
        pass
    return {"bolunen_ada": bolunen, "yeni_ada": yeni, "bolunemeyen": basarisiz}


# ---------------------------------------------------------------------------
# Plan sınırını öteleme: sonuç geçici bir çizgi katmanına; plan sınırı değişmez
# ---------------------------------------------------------------------------
OTELENMIS_SINIR = "Ötelenmiş sınır"
OTELENMIS_OZELLIGI = "pln3113_nip/otelenmis_sinir"


def plan_siniri(project=None, crs=None):
    """Plan onama sınırlarının (PlanSiniri; birleşik şemada alan katmanında ``mpyy_tur``, resmî şemada
    kendi tablosu) birleşimi; ``crs`` verilmezse yol katmanlarının KRS'sinde. Yoksa None."""
    from qgis.core import QgsCoordinateTransform
    from .pafta import _sinir_nesneleri
    project = project or QgsProject.instance()
    if crs is None:
        from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        crs = katmanlar["Yolorta"].crs() if not eksik else None
    parcalar = []
    for katman, geomlar in _sinir_nesneleri(project):
        for g in geomlar:
            g = QgsGeometry(g)
            if crs is not None and katman.crs() != crs:
                g.transform(QgsCoordinateTransform(katman.crs(), crs, project))
            if not g.isEmpty():
                parcalar.append(g)
    if not parcalar:
        return None
    return QgsGeometry.unaryUnion(parcalar)


def sinir_otele(sinir: QgsGeometry, mesafe: float, sapma: float = 0.005) -> list:
    """Alanın sınırı ``mesafe`` metre içe (+) ya da dışa (−) ötelenir; kapalı çizgiler listesi.

    Ötelenmiş çizginin her noktası sınıra tam ``mesafe`` uzaklıktadır: köşelerde yay kullanılır
    (dışa ötelemede dışbükey köşeler, içe ötelemede içbükey köşeler yuvarlanır; öbür köşeler keskin
    kalır). Yayın kirişi yaydan en çok ``sapma`` metre uzaklaşacak kadar sık bölünür."""
    import math
    from .mpyy_road import _polygonal
    if sinir is None or sinir.isEmpty():
        raise ValueError("Planda plan onama sınırı (PlanSiniri) yok.")
    if abs(mesafe) < 1e-9:
        raise ValueError("Öteleme mesafesi 0 olamaz.")
    d = abs(mesafe)
    dilim = 8 if sapma >= d else max(8, min(256, math.ceil(math.pi / (4 * math.acos(1 - sapma / d)))))
    oteli = _polygonal(QgsGeometry(sinir).buffer(-mesafe, dilim))
    if oteli is None or oteli.isEmpty():
        raise ValueError(f"Sınır {d:g} m içe ötelenince kayboluyor; daha küçük bir mesafe verin.")
    cizgiler = []
    for p in oteli.asGeometryCollection():
        for halka in QgsGeometry(p).asPolygon():
            if len(halka) >= 4:
                cizgiler.append(QgsGeometry.fromPolylineXY(halka))
    return cizgiler


def otelenmis_sinir_katmani(project=None, crs=None, olustur: bool = True):
    """Ötelenmiş sınırların geçici (bellek) çizgi katmanı; projede yoksa oluşturulur. Plan
    veritabanına yazılmaz: kılavuz, yakalama ya da statü çizimi için kullanılır."""
    from qgis.core import QgsField, QgsVectorLayer
    from .compat import FIELD_DOUBLE
    project = project or QgsProject.instance()
    for katman in project.mapLayers().values():
        if katman.customProperty(OTELENMIS_OZELLIGI):
            return katman
    if not olustur:
        return None
    tanim = "LineString" + (f"?crs={crs.authid()}" if crs is not None and crs.authid() else "")
    katman = QgsVectorLayer(tanim, OTELENMIS_SINIR, "memory")
    if crs is not None and not crs.authid():
        katman.setCrs(crs)
    katman.dataProvider().addAttributes([QgsField("mesafe_m", FIELD_DOUBLE)])
    katman.updateFields()
    katman.setCustomProperty(OTELENMIS_OZELLIGI, True)
    import contextlib
    with contextlib.suppress(Exception):  # sembol yalnız görünüş içindir
        from qgis.core import QgsLineSymbol
        katman.renderer().setSymbol(QgsLineSymbol.createSimple(
            {"color": "220,38,38", "width": "0.5", "line_style": "dash"}))
    project.addMapLayer(katman)
    return katman


def otelenmis_sinir_ekle(mesafe: float, project=None, sinir: QgsGeometry | None = None, crs=None) -> dict:
    """Plan sınırını ``mesafe`` metre ötelenmiş çizgi olarak geçici katmana yazar (tek geri alma
    adımı; katman düzenlemedeyse Ctrl+Z ile geri alınır). Plan sınırı değişmez.
    Dönüş: {"katman", "cizgi": sayı, "uzunluk_m"}."""
    from qgis.core import QgsFeature
    from ..maptools.mpyy_road_tool import _duzenle
    project = project or QgsProject.instance()
    if sinir is None:
        sinir = plan_siniri(project, crs)
    cizgiler = sinir_otele(sinir, mesafe)
    katman = otelenmis_sinir_katmani(project, crs)
    nesneler = []
    for c in cizgiler:
        f = QgsFeature(katman.fields())
        f.setGeometry(c)
        f.setAttribute("mesafe_m", float(mesafe))
        nesneler.append(f)

    def ekle():
        if not katman.addFeatures(nesneler):
            raise ValueError(f"{katman.name()} katmanına yazılamadı.")
    _duzenle(katman, f"Plan sınırını ötele ({mesafe:g} m)", ekle)
    katman.triggerRepaint()
    return {"katman": katman, "cizgi": len(cizgiler), "uzunluk_m": round(sum(c.length() for c in cizgiler), 2)}


# ---------------------------------------------------------------------------
# Ölçme
# ---------------------------------------------------------------------------
def yon_acisi(a: QgsPointXY, b: QgsPointXY) -> float:
    """a'dan b'ye yön açısı: kuzeyden saat yönünde, 0-360°."""
    import math
    return (math.degrees(math.atan2(b.x() - a.x(), b.y() - a.y())) + 360.0) % 360.0


def olcum(noktalar: list) -> dict:
    """Tıklama yolunun toplam uzunluğu, son parçanın uzunluğu ve yön açısı (iki noktadan az: 0, None)."""
    out = {"uzunluk": 0.0, "son_parca": 0.0, "yon": None}
    if len(noktalar) >= 2:
        out["uzunluk"] = sum(a.distance(b) for a, b in zip(noktalar, noktalar[1:]))
        out["son_parca"] = noktalar[-2].distance(noktalar[-1])
        out["yon"] = yon_acisi(noktalar[-2], noktalar[-1])
    return out


def olcum_metni(noktalar: list) -> str:
    """Durum çubuğu metni: "Mesafe: 120.50 m · son parça 50.00 m, yön 36.9°"."""
    o = olcum(noktalar)
    def m(v):
        return f"{v:,.2f}".replace(",", " ")
    metin = f"Mesafe: {m(o['uzunluk'])} m"
    if o["yon"] is not None:
        metin += f" · son parça {m(o['son_parca'])} m, yön {o['yon']:.1f}°"
    return metin
