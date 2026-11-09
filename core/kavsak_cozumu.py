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
KANALIZE = "KANALIZE"
TIPLER = {
    SAG_GIRIS_CIKIS: "Sağ giriş – sağ çıkış (refüj sürekli)",
    KANALIZE: "Kanalize kavşak (yan yolda damla adası)",
}
DAMLA_ADASI = "Damla adası"
# Damla adası varsayılanları: KGM Karayolu Tasarım El Kitabı (eşdüzey kavşak, damla tasarımı) kopyalarında
# geçen değerler: damla başı R = 1,5 m ve ana yol kenarından 2-4 m geride, baş genişliği 1,5-5 m,
# damla yaklaşık 25 m, sonu yan yol ekseninden 1 m sola kaydırılmış ve R = 0,75 m.
DAMLA_VARSAYILAN = {"bas_uzaklik": 3.0, "bas_yaricap": 1.5, "uzunluk": 25.0, "son_yaricap": 0.75,
                    "son_kaydirma": 1.0, "gecis": 15.0}  # gecis: genişlemenin normal yola döndüğü boy (m)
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
    alanlar.append(QgsField("Olculer", QVariant.String))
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


def ana_yol(kol_listesi, refujlu: bool = True) -> tuple | None:
    """Düğümden düz geçen ana yolun iki kolu (sıraları); refüjlü ve en geniş olan çift.
    ``refujlu`` ise refüjsüz düz geçiş sayılmaz. Düz geçiş yoksa None."""
    en_iyi, anahtar = None, None
    for i in range(len(kol_listesi)):
        for j in range(i + 1, len(kol_listesi)):
            pi, ai = kol_listesi[i][1], kol_listesi[i][2]
            pj, aj = kol_listesi[j][1], kol_listesi[j][2]
            if _fark(ai, aj) < KARSI_ACI:
                continue
            refuj = min(0.0 if pi.tek_yon else pi.refuj, 0.0 if pj.tek_yon else pj.refuj)
            if refujlu and refuj <= 0:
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
        elif cozum.tip == KANALIZE:
            _tam_erisim(diger, cozum.nokta, akslar)
            uyari = _damla_genislet(diger, cozum, akslar)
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


def damla_adalari(nokta: QgsPointXY, akslar, olculer: dict | None = None) -> tuple:
    """Kanalize kavşakta her yan kola bir damla adası. Dönüş: ([(geometri, yan kol profili)], [uyarı]).

    Damla yan yol ekseni üzerindedir: başı (geniş ucu) ana yolun taşıt yolu kenarından
    ``bas_uzaklik`` geride, ``bas_yaricap`` yarıçaplı; sonu baştan ``uzunluk`` ötede, ``son_yaricap``
    yarıçaplı ve ana yola doğru bakan sürücünün soluna ``son_kaydirma`` kadar kaydırılmış.
    Ada iki dairenin dışbükey zarfıdır."""
    o = dict(DAMLA_VARSAYILAN, **(olculer or {}))
    kl = kollar(nokta, akslar)
    cift = ana_yol(kl, refujlu=False)
    if len(kl) < 3 or cift is None:
        return [], ["Kanalize kavşak için düğümden düz geçen bir ana yol ve en az bir yan kol gerekir."]
    _ga, pa_, aa = kl[cift[0]]
    yari_ana = (pa_.tasit_genisligi / 2.0) if pa_.tek_yon else (pa_.refuj / 2.0 + pa_.serit_sayisi * pa_.serit_genisligi)
    out, uyari = [], []
    for k, (g, p, a) in enumerate(kl):
        if k in cift:
            continue
        sin_t = abs(math.sin(math.radians(_fark(a, aa))))
        if sin_t < 0.26:  # 15°'den dar bağlantıda damla kurulmaz
            uyari.append("Yan kol ana yola çok dar açıyla bağlanıyor; damla adası kurulmadı.")
            continue
        s0 = yari_ana / sin_t
        ux, uy = math.cos(math.radians(a)), math.sin(math.radians(a))
        lx, ly = uy, -ux  # ana yola bakan sürücünün solu
        s_bas = s0 + o["bas_uzaklik"] + o["bas_yaricap"]
        s_son = s0 + o["bas_uzaklik"] + o["uzunluk"] - o["son_yaricap"]
        if s_son + o["son_yaricap"] > g.length() - 1.0:
            uyari.append(f"Yan kol {g.length():.0f} m; {o['uzunluk']:.0f} m'lik damla adasına yetmiyor.")
            continue
        bas = QgsPointXY(nokta.x() + ux * s_bas, nokta.y() + uy * s_bas)
        son = QgsPointXY(nokta.x() + ux * s_son + lx * o["son_kaydirma"], nokta.y() + uy * s_son + ly * o["son_kaydirma"])
        ada = QgsGeometry.unaryUnion([QgsGeometry.fromPointXY(bas).buffer(o["bas_yaricap"], 16),
                                      QgsGeometry.fromPointXY(son).buffer(o["son_yaricap"], 8)]).convexHull()
        out.append((ada, p))
        # Damlanın iki yanında birer şerit kaldırımdan alınır: kalan kaldırım genişliği.
        yan = max(abs((QgsPointXY(v).x() - nokta.x()) * lx + (QgsPointXY(v).y() - nokta.y()) * ly)
                  for v in ada.asPolygon()[0])
        kalan = p.tasit_genisligi / 2.0 + min(p.sol_kaldirim, p.sag_kaldirim) - (yan + p.serit_genisligi)
        if kalan < 1.5:
            uyari.append(f"Damla adasının yanında kaldırım {max(kalan, 0.0):.1f} m'ye iniyor; yan yol "
                         f"{p.toplam_genislik:.1f} m. Yolu genişletmeyi ya da damlayı küçültmeyi düşünün.")
    return out, uyari


def _damla_genislet(diger, cozum: Cozum, akslar) -> str | None:
    """Damla adasının iki yanında birer şerit kalsın diye yan yolun taşıt yolu genişler; genişleme
    kaldırımdan alınır. Ada platformdan sonra oyulur (kavşak adaları gibi)."""
    from .mpyy_road import (KALDIRIM, NESNE_TIP_ALANI, TASIT_YOLU, _alt, _features_near, _HASSAS, _merge_into,
                            _polygonal, _single_like)
    adalar = []
    for wkt in cozum.olculer.get("adalar", []):
        g = QgsGeometry.fromWkt(wkt)
        if g is not None and not g.isEmpty():
            adalar.append(g)
    if not adalar:
        return None
    from .mpyy_road import platform_uret
    kl = kollar(cozum.nokta, akslar)
    gecis = float(cozum.olculer.get("gecis", DAMLA_VARSAYILAN["gecis"]))
    alt = _alt(diger)
    tip_index = alt.fields().indexOf(NESNE_TIP_ALANI)
    dar = False
    w = 3.5
    for ada in adalar:
        # Adanın oturduğu yan kol: yönü düğümden ada merkezine en yakın kol.
        merkez = ada.centroid().asPoint()
        yon = _aci(cozum.nokta, QgsPointXY(merkez))
        if not kl:
            continue
        g, p, a = min(kl, key=lambda kol: _fark(kol[2], yon))
        w = p.serit_genisligi
        # Damlanın iki yanında birer şerit; ucundan sonra yol "gecis" boyunca normal genişliğe döner.
        ux, uy = math.cos(math.radians(a)), math.sin(math.radians(a))
        uc = max((QgsPointXY(v).x() - cozum.nokta.x()) * ux + (QgsPointXY(v).y() - cozum.nokta.y()) * uy
                 for v in ada.convexHull().asPolygon()[0])
        dus = QgsGeometry.fromPolylineXY([_yon(a, uc, cozum.nokta), _yon(a, uc + max(gecis, 0.1), cozum.nokta)])
        normal = platform_uret(dus, p)[TASIT_YOLU]
        bolge = QgsGeometry.unaryUnion([ada.buffer(w, 16)] + ([normal] if normal is not None else [])).convexHull()
        feats = _features_near(diger, bolge.boundingBox(), [NESNE_TIP_ALANI])
        platform = QgsGeometry.unaryUnion([f.geometry() for f in feats])
        if bolge.difference(platform, _HASSAS).area() > 0.5:
            dar = True
        alinan = []
        for f in feats:
            if f.attribute(tip_index) != KALDIRIM or not f.geometry().intersects(bolge):
                continue
            parca = _polygonal(f.geometry().intersection(bolge, _HASSAS))
            if parca is None or parca.area() < 0.001:
                continue
            kalan = _polygonal(f.geometry().difference(bolge, _HASSAS))
            if kalan is None:
                alt.deleteFeature(f.id())
            else:
                alt.changeGeometry(f.id(), _single_like(alt, kalan))
            alinan.append(parca)
        if alinan:
            tasitlar = [f for f in _features_near(diger, bolge.boundingBox(), [NESNE_TIP_ALANI])
                        if f.attribute(tip_index) == TASIT_YOLU]
            _merge_into(alt, tasitlar, _polygonal(QgsGeometry.unaryUnion(alinan)), (TASIT_YOLU,), tip_index)
    if dar:
        return (f"({cozum.nokta.x():.1f}, {cozum.nokta.y():.1f}) yan yol damla adası için dar: adanın iki yanında "
                f"{w:.2f} m'lik şerit platforma sığmıyor, kaldırım yetmedi. Yan yolu genişletin ya da damlayı küçültün.")
    return None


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
    olculer = dict(olculer or {})
    uyarilar = []
    _damlalari_sil(dugum, katman, project)  # önceki çözümün adaları
    if tip == KANALIZE:
        from .plan_araclari import kavsak_adasi_ekle
        adalar, uyarilar = damla_adalari(dugum, akslar, olculer)
        if not adalar:
            raise ValueError(" ".join(uyarilar) or "Damla adası kurulamadı.")
        for ada, _p in adalar:
            kavsak_adasi_ekle(ada, DAMLA_ADASI, project)
        olculer = dict(DAMLA_VARSAYILAN, **olculer)
        olculer["adalar"] = [ada.asWkt(2) for ada, _p in adalar]
    _yaz(katman, dugum, tip, olculer)
    sonuc = _yeniden_kur(yolorta, dugum)
    uyarilar += [h for h in sonuc.get("hata", []) if "kavşak" in h.lower() or "refüj" in h.lower() or "damla" in h.lower()]
    return {"nokta": dugum, "uyari": uyarilar}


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
    if katman is None:
        return False
    _damlalari_sil(dugum, katman, project)
    if not _sil(katman, dugum):
        return False
    _yeniden_kur(yolorta, dugum)
    return True


def _damlalari_sil(dugum: QgsPointXY, katman, project) -> int:
    """Düğümdeki önceki çözümün damla adalarını siler (çözümde saklanan geometrilerle örtüşen
    KavsakTuru = Damla adası nesneleri; komşu düğümlerin adalarına dokunulmaz)."""
    from .mpyy_road import KAVSAK_ALANI
    from .plan_araclari import ada_katmanlari
    from ..maptools.mpyy_road_tool import _duzenle
    eskiler = []
    for c in cozumleri_oku(katman):
        if c.nokta.sqrDist(dugum) <= 0.25:
            eskiler += [g for g in (QgsGeometry.fromWkt(w) for w in c.olculer.get("adalar", [])) if not g.isEmpty()]
    if not eskiler:
        return 0
    silinen = 0
    for ada_katmani in ada_katmanlari(project):
        if ada_katmani.fields().indexOf(KAVSAK_ALANI) < 0:
            continue
        fidler = []
        for eski in eskiler:
            istek = QgsFeatureRequest().setFilterRect(eski.boundingBox())
            for f in ada_katmani.getFeatures(istek):
                if f[KAVSAK_ALANI] == DAMLA_ADASI and f.hasGeometry() and f.geometry().intersects(eski)                         and f.geometry().intersection(eski).area() > 0.5 * eski.area():
                    fidler.append(f.id())
        if fidler:
            _duzenle(ada_katmani, "Damla adalarını sil", lambda k=ada_katmani, ids=fidler: k.deleteFeatures(ids))
            silinen += len(fidler)
    return silinen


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
