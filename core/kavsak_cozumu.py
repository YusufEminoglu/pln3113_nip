# -*- coding: utf-8 -*-
"""Kavşak çözümleri: yol ağı kurulduktan sonra bir düğüme uygulanan kavşak tipi.

Ağ kurulurken her aks kesişimi tam erişimli hemzemin kavşak olarak çözülür (kavşak
kutusu açılır, köşeler yuvarlanır, refüj kesilir). Bir düğümün gerçekte nasıl bir
kavşak olduğu plan kararıdır ve ayrı bir adımda verilir: çözüm düğümdeki bir noktada
saklanır ve ağ her yeniden kurulduğunda (tam ya da yerel) o düğüme yeniden uygulanır.
Çözüm kaldırılınca düğüm varsayılan kavşağa döner.

Çözümler GeoPackage'ta MPYY dışı bir tabloda durur (``pln_kavsak_cozumu``); e-Plan'a
aktarılmaz. Kavşak çözümünün ürettiği adalar (su damlası, orta ada) MPYY'de PASİF YEŞİL
ALAN olarak yazılır.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field

from qgis.core import QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer

TABLO = "pln_kavsak_cozumu"
OZELLIK = "pln3113_kavsak_cozumu"
KATMAN_ADI = "Kavşak çözümleri"

SAG_GIRIS_CIKIS = "SAG_GIRIS_CIKIS"
TIPLER = {
    SAG_GIRIS_CIKIS: "Sağ giriş – sağ çıkış (refüj sürekli)",
}
DUGUM_TOLERANSI = 0.05  # m: aks ucunun düğüme oturduğu sayılan uzaklık
KARSI_ACI = 150.0  # derece: ana yolun iki kolu arasındaki açı en az bu kadar (düz geçiş)


@dataclass
class Cozum:
    nokta: QgsPointXY
    tip: str
    olculer: dict = field(default_factory=dict)
    fid: int | None = None


# ---------------------------------------------------------------------------
# Katman
# ---------------------------------------------------------------------------
def cozum_katmani(project=None, olustur: bool = False, yolorta=None):
    """Projedeki kavşak çözümü katmanı. Yoksa Yolorta'nın GeoPackage'ında tablo varsa yüklenir;
    yoksa ve ``olustur`` ise tablo açılır. GeoPackage dışındaki projede None."""
    project = project or QgsProject.instance()
    for katman in project.mapLayers().values():
        if isinstance(katman, QgsVectorLayer) and katman.customProperty(OZELLIK):
            return katman
    for katman in project.mapLayers().values():
        if isinstance(katman, QgsVectorLayer) and katman.providerType() == "ogr" \
                and re.search(rf"\|layername={TABLO}(\||$)", katman.source()):
            katman.setCustomProperty(OZELLIK, True)
            return katman
    if yolorta is None:
        from .nip_workspace import find_mpyy_layer
        yolorta = find_mpyy_layer("Yolorta", project)
        if yolorta is None:
            from .nip_birlesik import birlesik_katman
            yolorta = birlesik_katman("cizgi", project)
    if yolorta is None or yolorta.providerType() != "ogr":
        return None
    gpkg = yolorta.source().split("|")[0]
    if not gpkg.lower().endswith(".gpkg"):
        return None
    katman = QgsVectorLayer(f"{gpkg}|layername={TABLO}", KATMAN_ADI, "ogr")
    if not katman.isValid():
        if not olustur:
            return None
        if not _tablo_ac(gpkg, yolorta.crs()):
            return None
        katman = QgsVectorLayer(f"{gpkg}|layername={TABLO}", KATMAN_ADI, "ogr")
        if not katman.isValid():
            return None
    katman.setCustomProperty(OZELLIK, True)
    _stil(katman)
    project.addMapLayer(katman)
    return katman


def _tablo_ac(gpkg: str, crs) -> bool:
    from qgis.core import QgsCoordinateTransformContext, QgsField, QgsFields, QgsVectorFileWriter, QgsWkbTypes
    from qgis.PyQt.QtCore import QVariant
    alanlar = QgsFields()
    alanlar.append(QgsField("Tip", QVariant.String, len=40))
    alanlar.append(QgsField("Aciklama", QVariant.String, len=120))
    alanlar.append(QgsField("Olculer", QVariant.String, len=1000))
    secenek = QgsVectorFileWriter.SaveVectorOptions()
    secenek.driverName = "GPKG"
    secenek.layerName = TABLO
    secenek.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
    yazici = QgsVectorFileWriter.create(gpkg, alanlar, QgsWkbTypes.Type.Point, crs,
                                        QgsCoordinateTransformContext(), secenek)
    if yazici is None or yazici.hasError() != QgsVectorFileWriter.WriterError.NoError:
        return False
    del yazici
    return True


def _stil(katman) -> None:
    """Düğümde içi boş daire ve kısa tip etiketi; çizim dışı yardımcı katman."""
    from qgis.core import QgsMarkerSymbol, QgsSingleSymbolRenderer
    sembol = QgsMarkerSymbol.createSimple({"name": "circle", "color": "0,0,0,0", "outline_color": "#c2410c",
                                           "outline_width": "0.6", "size": "4"})
    katman.setRenderer(QgsSingleSymbolRenderer(sembol))


def cozumleri_oku(katman, pencere: QgsGeometry | None = None) -> list:
    if katman is None:
        return []
    istek = QgsFeatureRequest()
    if pencere is not None:
        istek.setFilterRect(pencere.boundingBox())
    out = []
    for f in katman.getFeatures(istek):
        if not f.hasGeometry() or not f["Tip"]:
            continue
        try:
            olculer = json.loads(f["Olculer"]) if f["Olculer"] and str(f["Olculer"]) != "NULL" else {}
        except (TypeError, ValueError):
            olculer = {}
        out.append(Cozum(QgsPointXY(f.geometry().asPoint()), str(f["Tip"]), olculer, f.id()))
    return out


# ---------------------------------------------------------------------------
# Düğüm ve kollar
# ---------------------------------------------------------------------------
def _noktalar(geom: QgsGeometry) -> list:
    return geom.asPolyline() if not geom.isMultipart() else [n for p in geom.asMultiPolyline() for n in p]


def kollar(nokta: QgsPointXY, akslar) -> list:
    """Düğümden çıkan kollar: [(aks geometrisi, profil, yön açısı derece)]. akslar: [(geometri, profil)]."""
    temas = QgsGeometry.fromPointXY(nokta).buffer(DUGUM_TOLERANSI, 4)
    out = []
    for geom, profil in akslar:
        if not geom.boundingBox().intersects(temas.boundingBox()) or not geom.intersects(temas):
            continue
        pl = _noktalar(geom)
        if len(pl) < 2:
            continue
        if pl[0].sqrDist(nokta) <= DUGUM_TOLERANSI ** 2:
            out.append((geom, profil, _aci(nokta, pl[1])))
        elif pl[-1].sqrDist(nokta) <= DUGUM_TOLERANSI ** 2:
            out.append((geom, profil, _aci(nokta, pl[-2])))
        else:  # aks düğümden geçiyor: iki kol
            uzunluk = geom.lineLocatePoint(QgsGeometry.fromPointXY(nokta))
            ileri = geom.interpolate(min(geom.length(), uzunluk + 1.0)).asPoint()
            geri = geom.interpolate(max(0.0, uzunluk - 1.0)).asPoint()
            out.append((geom, profil, _aci(nokta, QgsPointXY(ileri))))
            out.append((geom, profil, _aci(nokta, QgsPointXY(geri))))
    return out


def _aci(a: QgsPointXY, b: QgsPointXY) -> float:
    return math.degrees(math.atan2(b.y() - a.y(), b.x() - a.x())) % 360.0


def _fark(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def ana_yol(kol_listesi) -> tuple | None:
    """Düğümden düz geçen ana yolun iki kolu (sıraları); refüjlü ve en geniş olan çift.
    Refüjlü düz geçiş yoksa None."""
    en_iyi, anahtar = None, None
    for i in range(len(kol_listesi)):
        for j in range(i + 1, len(kol_listesi)):
            pi, ai = kol_listesi[i][1], kol_listesi[i][2]
            pj, aj = kol_listesi[j][1], kol_listesi[j][2]
            if _fark(ai, aj) < KARSI_ACI:
                continue
            refuj = min(0.0 if pi.tek_yon else pi.refuj, 0.0 if pj.tek_yon else pj.refuj)
            if refuj <= 0:
                continue
            k = (refuj, min(pi.toplam_genislik, pj.toplam_genislik))
            if anahtar is None or k > anahtar:
                en_iyi, anahtar = (i, j), k
    return en_iyi


def dugumler(akslar) -> list:
    """Ağın kavşak düğümleri: en az üç kolun buluştuğu noktalar. Aks ucu başka bir aksın ortasına
    değiyorsa (henüz bölünmemiş T kavşağı) o aks iki kol sayılır. akslar: [(geometri, profil)]."""
    sayac = {}
    for geom, _p in akslar:
        pl = _noktalar(geom)
        if len(pl) < 2:
            continue
        for u in (pl[0], pl[-1]):
            anahtar = (round(u.x(), 2), round(u.y(), 2))
            sayac.setdefault(anahtar, [QgsPointXY(u), 0])[1] += 1
    out = []
    for n, adet in sayac.values():
        if adet < 3:
            temas = QgsGeometry.fromPointXY(n).buffer(DUGUM_TOLERANSI, 4)
            for geom, _p in akslar:
                if not geom.boundingBox().intersects(temas.boundingBox()) or not geom.intersects(temas):
                    continue
                pl = _noktalar(geom)
                if pl[0].sqrDist(n) > DUGUM_TOLERANSI ** 2 and pl[-1].sqrDist(n) > DUGUM_TOLERANSI ** 2:
                    adet += 2
        if adet >= 3:
            out.append(n)
    return out


# ---------------------------------------------------------------------------
# Uygulama (yol motoru ağı kurduktan sonra çağırır)
# ---------------------------------------------------------------------------
def etki_yaricapi(nokta: QgsPointXY, akslar) -> float:
    """Çözümün platformu değiştirdiği bölgenin yarıçapı: kolların yarı genişliği, köşe yarıçapı ve kaldırım."""
    from .mpyy_road import yari_genislik
    kl = kollar(nokta, akslar)
    if not kl:
        return 0.0
    return max(yari_genislik(p) + p.kose_yaricapi + max(p.sol_kaldirim, p.sag_kaldirim) for _g, p, _a in kl) + 3.0


def uygula(diger, cozumler, akslar, pencere: QgsGeometry | None = None) -> dict:
    """Kavşak çözümlerini kurulmuş platforma uygular. Katman düzenleme kipinde olmalı.

    Çözümü olmayan düğümler varsayılan tam erişimli kavşaktır: ana yolun refüjü açıklıkta
    tam genişlikte kesilir (T kavşağında yan yol aksı ana yolun aksında bittiği için kurma
    refüjü yalnız aksa kadar oyar) ve açıklığın iki ucundaki refüj burnu yarım daireyle biter.
    Dönüş: {"uygulanan": n, "uyari": [metin]}."""
    sonuc = {"uygulanan": 0, "uyari": []}
    atanmis = []
    for cozum in cozumler or []:
        atanmis.append(cozum.nokta)
        if pencere is not None and not _pencerede(cozum.nokta, akslar, pencere):
            continue
        if cozum.tip == SAG_GIRIS_CIKIS:
            uyari = _sag_giris_cikis(diger, cozum.nokta, akslar)
        else:
            uyari = f"Bilinmeyen kavşak çözümü: {cozum.tip}"
        if uyari:
            sonuc["uyari"].append(uyari)
        else:
            sonuc["uygulanan"] += 1
    for dugum in dugumler(akslar):
        if any(dugum.sqrDist(n) <= DUGUM_TOLERANSI ** 2 for n in atanmis):
            continue
        if pencere is not None and not _pencerede(dugum, akslar, pencere):
            continue
        _tam_erisim(diger, dugum, akslar)
    return sonuc


def _pencerede(nokta, akslar, pencere) -> bool:
    r = etki_yaricapi(nokta, akslar)
    return QgsGeometry.fromPointXY(nokta).buffer(r, 8).intersects(pencere)


def _yon(aci: float, uzunluk: float, nokta: QgsPointXY) -> QgsPointXY:
    a = math.radians(aci)
    return QgsPointXY(nokta.x() + uzunluk * math.cos(a), nokta.y() + uzunluk * math.sin(a))


def _tam_erisim(diger, nokta: QgsPointXY, akslar) -> None:
    """Varsayılan kavşak: refüj açıklığı tam genişlikte, uçları yarım daire burunlu."""
    from .mpyy_road import (KALDIRIM, NESNE_TIP_ALANI, REFUJ, TASIT_YOLU, _alt, _features_near, _HASSAS,
                            _merge_into, _polygonal, _single_like, platform_uret)
    kl = kollar(nokta, akslar)
    if len(kl) < 3:
        return
    refujlu = [(g, p, a) for g, p, a in kl if not p.tek_yon and p.refuj > 0]
    if not refujlu:
        return
    alt = _alt(diger)
    tip_index = alt.fields().indexOf(NESNE_TIP_ALANI)
    r = etki_yaricapi(nokta, akslar)
    daire = QgsGeometry.fromPointXY(nokta).buffer(r, 32)
    genis = max(p.refuj for _g, p, _a in refujlu)

    def refuj_nesneleri():
        return [f for f in _features_near(diger, daire.boundingBox(), [NESNE_TIP_ALANI])
                if f.attribute(tip_index) == REFUJ and f.geometry().intersects(daire)]

    def tasita_kat(parca):
        """Refüjden alınan parça taşıt yoluna katılır (kaldırıma değil)."""
        for f in refuj_nesneleri():
            if not f.geometry().intersects(parca):
                continue
            kalan = _polygonal(f.geometry().difference(parca, _HASSAS))
            if kalan is None:
                alt.deleteFeature(f.id())
            else:
                alt.changeGeometry(f.id(), _single_like(alt, kalan))
        feats = [f for f in _features_near(diger, parca.boundingBox(), [NESNE_TIP_ALANI])
                 if f.attribute(tip_index) == TASIT_YOLU]
        _merge_into(alt, feats, parca, (TASIT_YOLU, KALDIRIM), tip_index)

    # 1. Karşısında kol olmayan yan kol (T kavşağı): açıklık refüjün öbür yarısından da geçer.
    for g, p, a in kl:
        if any(_fark(a, b) >= KARSI_ACI for _g2, _p2, b in kl if b != a):
            continue  # düz devam eden kol: karşısı zaten açık ya da ana yolun kendisi
        uzun = genis / 2.0 + 0.5
        hat = QgsGeometry.fromPolylineXY([_yon(a, 1.0, nokta), _yon(a + 180.0, uzun, nokta)])
        yeni = platform_uret(hat, p)
        bant = QgsGeometry.unaryUnion([x for x in (yeni[TASIT_YOLU], yeni[REFUJ]) if x is not None])
        oyuk = [_polygonal(f.geometry().intersection(bant, _HASSAS)) for f in refuj_nesneleri()]
        oyuk = [o for o in oyuk if o is not None and o.area() > 0.001]
        if oyuk:
            tasita_kat(_polygonal(QgsGeometry.unaryUnion(oyuk)))

    # 2. Refüj burnu: açıklıktaki düz uç yarım daireye yuvarlanır (açılış, yarıçap refüjün yarısı).
    yerel = QgsGeometry.fromPointXY(nokta).buffer(r + 3.0 * genis, 32)
    for f in refuj_nesneleri():
        g = _polygonal(f.geometry().intersection(yerel, _HASSAS))  # uzun refüjün yalnız düğüm çevresi
        if g is None:
            continue
        w = genis / 2.0 * 0.98
        acilis = g.buffer(-w, 16).buffer(w, 16)
        artik = _polygonal(g.difference(acilis, _HASSAS).intersection(daire, _HASSAS)) if acilis is not None else None
        if artik is None or artik.area() < 0.01:
            continue
        # Kurmanın kestiği daire kenarındaki uçlar burun değildir: dairenin içinde kalan artıklar alınır.
        artik = _polygonal(artik.intersection(QgsGeometry.fromPointXY(nokta).buffer(r - 2.0 * genis, 32), _HASSAS))
        if artik is not None and artik.area() > 0.01:
            tasita_kat(artik)


def _sag_giris_cikis(diger, nokta: QgsPointXY, akslar) -> str | None:
    """Ana yolun refüjü düğümde kesintisiz geçer; yan yollar yalnız kendi tarafındaki taşıt
    yoluna bağlanır (sola dönüş ve karşıya geçiş yok). Dönüş: uyarı ya da None."""
    from .mpyy_road import (NESNE_TIP_ALANI, REFUJ, TASIT_YOLU, _alt, _features_near, _HASSAS, _new_feature,
                            _polygonal, _single_like, platform_uret)
    kl = kollar(nokta, akslar)
    if len(kl) < 3:
        return f"({nokta.x():.1f}, {nokta.y():.1f}) bir kavşak düğümü değil; sağ giriş – sağ çıkış uygulanmadı."
    cift = ana_yol(kl)
    if cift is None:
        return (f"({nokta.x():.1f}, {nokta.y():.1f}) düğümünden refüjlü bir ana yol düz geçmiyor; "
                "sağ giriş – sağ çıkış için ana yolun refüjü olmalı.")
    r = etki_yaricapi(nokta, akslar)
    daire = QgsGeometry.fromPointXY(nokta).buffer(r, 32)
    genis = QgsGeometry.fromPointXY(nokta).buffer(r + 10.0, 8)
    i, j = cift
    profil = kl[i][1]
    hat = QgsGeometry.unaryUnion([kl[i][0].intersection(genis), kl[j][0].intersection(genis)]).mergeLines()
    parcalar = [g for g in hat.asGeometryCollection() if g.length() > 0] if hat.isMultipart() else [hat]
    hat = next((g for g in parcalar if g.distance(QgsGeometry.fromPointXY(nokta)) < DUGUM_TOLERANSI), None)
    if hat is None:
        return f"({nokta.x():.1f}, {nokta.y():.1f}) ana yol aksı birleştirilemedi."
    refuj = platform_uret(hat, profil)[REFUJ]
    if refuj is None:
        return None
    bant = _polygonal(refuj.intersection(daire, _HASSAS))
    if bant is None:
        return None
    alt = _alt(diger)
    tip_index = alt.fields().indexOf(NESNE_TIP_ALANI)
    yakin = _features_near(diger, bant.boundingBox(), [NESNE_TIP_ALANI])
    refujler = []
    for f in yakin:
        g = f.geometry()
        tip = f.attribute(tip_index)
        if tip == REFUJ:
            if g.intersects(bant.buffer(0.01, 2)):
                refujler.append(f)
            continue
        if tip != TASIT_YOLU or not g.intersects(bant) or g.intersection(bant, _HASSAS).area() < 0.001:
            continue
        kalan = _polygonal(g.difference(bant, _HASSAS))
        if kalan is None:
            alt.deleteFeature(f.id())
        else:
            alt.changeGeometry(f.id(), _single_like(alt, kalan))
    if refujler:
        birlesik = _polygonal(QgsGeometry.unaryUnion([f.geometry() for f in refujler] + [bant]))
        alt.changeGeometry(refujler[0].id(), _single_like(alt, birlesik))
        for f in refujler[1:]:
            alt.deleteFeature(f.id())
    elif not diger.addFeature(_new_feature(diger, bant, {NESNE_TIP_ALANI: REFUJ})):
        return "Refüj yazılamadı."
    return None


# ---------------------------------------------------------------------------
# Atama (Plan Çiz aracı ve testler)
# ---------------------------------------------------------------------------
def _ag_akslari(yolorta) -> list:
    """Yolorta aksları: [(fid, geometri, profil)]; profili okunamayan aks atlanır."""
    from .mpyy_road import _akslar
    return _akslar(yolorta, 0.0, 0.0, 8.0, {"hata": []})


def dugum_bul(yolorta, nokta: QgsPointXY, tolerans: float = 15.0):
    """Tıklanan noktaya en yakın kavşak düğümü (tolerans içinde) ya da None."""
    akslar = [(g, p) for _f, g, p in _ag_akslari(yolorta)]
    adaylar = [(n.sqrDist(nokta), n) for n in dugumler(akslar)]
    adaylar = [a for a in adaylar if a[0] <= tolerans * tolerans]
    return min(adaylar, key=lambda a: a[0])[1] if adaylar else None


def _yeniden_kur(yolorta, nokta: QgsPointXY) -> dict:
    """Düğüme değen aksların çevresi yeniden kurulur (çözüm uygulanır ya da kalkar)."""
    from .mpyy_road import yari_genislik
    from ..maptools.yol_agi_izleyici import yol_agini_guncelle
    akslar = _ag_akslari(yolorta)
    temas = QgsGeometry.fromPointXY(nokta).buffer(DUGUM_TOLERANSI, 4)
    eski = {fid: (QgsGeometry(g), yari_genislik(p)) for fid, g, p in akslar if g.intersects(temas)}
    return yol_agini_guncelle(eski=eski or None)


def cozum_ata(tip: str, nokta: QgsPointXY, olculer: dict | None = None, project=None) -> dict:
    """Düğüme kavşak çözümü atar (varsa öncekinin yerine) ve düğümün çevresini yeniden kurar.
    Dönüş: {"nokta": düğüm, "uyari": [..]}."""
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    if tip not in TIPLER:
        raise ValueError(f"Bilinmeyen kavşak çözümü: {tip}")
    project = project or QgsProject.instance()
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        raise ValueError("MPYY yol katmanları projede bulunamadı.")
    yolorta = katmanlar["Yolorta"]
    dugum = dugum_bul(yolorta, nokta)
    if dugum is None:
        raise ValueError("Tıklanan yerin yakınında bir kavşak düğümü yok (en az üç yol kolunun buluştuğu nokta).")
    akslar = [(g, p) for _f, g, p in _ag_akslari(yolorta)]
    if tip == SAG_GIRIS_CIKIS and ana_yol(kollar(dugum, akslar)) is None:
        raise ValueError("Bu düğümden refüjlü bir ana yol düz geçmiyor. Sağ giriş – sağ çıkış, ana yolun "
                         "refüjü kavşakta kesilmeden geçsin diye kullanılır.")
    katman = cozum_katmani(project, olustur=True, yolorta=getattr(yolorta, "layer", yolorta))
    if katman is None:
        raise ValueError("Kavşak çözümü yalnız GeoPackage çalışma alanında saklanabilir.")
    _yaz(katman, dugum, tip, olculer or {})
    sonuc = _yeniden_kur(yolorta, dugum)
    return {"nokta": dugum, "uyari": [h for h in sonuc.get("hata", []) if "kavşak" in h.lower() or "refüj" in h.lower()]}


def cozum_kaldir(nokta: QgsPointXY, project=None) -> bool:
    """Düğümdeki kavşak çözümünü kaldırır; düğüm varsayılan (tam erişimli) kavşağa döner."""
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    project = project or QgsProject.instance()
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        return False
    yolorta = katmanlar["Yolorta"]
    katman = cozum_katmani(project, yolorta=getattr(yolorta, "layer", yolorta))
    dugum = dugum_bul(yolorta, nokta) or nokta
    if katman is None or not _sil(katman, dugum):
        return False
    _yeniden_kur(yolorta, dugum)
    return True


def _duzenleyerek(katman, islem) -> None:
    acildi = not katman.isEditable()
    if acildi and not katman.startEditing():
        raise ValueError(f"{katman.name()} düzenlemeye açılamadı.")
    katman.beginEditCommand("Kavşak çözümü")
    try:
        islem()
    except Exception:
        katman.destroyEditCommand()
        if acildi:
            katman.rollBack()
        raise
    katman.endEditCommand()
    if acildi and not katman.commitChanges():
        raise ValueError(f"{katman.name()} kaydedilemedi: " + "; ".join(katman.commitErrors()))


def _yakindakiler(katman, nokta: QgsPointXY) -> list:
    kutu = QgsGeometry.fromPointXY(nokta).buffer(0.5, 4).boundingBox()
    return [f.id() for f in katman.getFeatures(QgsFeatureRequest().setFilterRect(kutu).setNoAttributes())]


def _yaz(katman, nokta: QgsPointXY, tip: str, olculer: dict) -> None:
    from qgis.core import QgsVectorLayerUtils
    alanlar = katman.fields()

    def islem():
        katman.deleteFeatures(_yakindakiler(katman, nokta))
        f = QgsVectorLayerUtils.createFeature(katman, QgsGeometry.fromPointXY(nokta), {
            alanlar.indexOf("Tip"): tip, alanlar.indexOf("Aciklama"): TIPLER[tip],
            alanlar.indexOf("Olculer"): json.dumps(olculer, ensure_ascii=False)})
        if not katman.addFeature(f):
            raise ValueError("Kavşak çözümü yazılamadı.")
    _duzenleyerek(katman, islem)


def _sil(katman, nokta: QgsPointXY) -> bool:
    fidler = _yakindakiler(katman, nokta)
    if not fidler:
        return False
    _duzenleyerek(katman, lambda: katman.deleteFeatures(fidler))
    return True
