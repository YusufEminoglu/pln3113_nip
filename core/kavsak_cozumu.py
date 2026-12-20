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

from .guvenli_dizin import dizine_ekle

TABLO = "pln_kavsak_cozumu"
OZELLIK = "pln3113_kavsak_cozumu"
KATMAN_ADI = "Kavşak çözümleri"

SAG_GIRIS_CIKIS = "SAG_GIRIS_CIKIS"
KANALIZE = "KANALIZE"
KATLI = "KATLI"
DONEL = "DONEL"
TIPLER = {
    SAG_GIRIS_CIKIS: "Sağ giriş – sağ çıkış (refüj sürekli)",
    KANALIZE: "Kanalize kavşak (yan yolda damla adası)",
    DONEL: "Dönel kavşak (merkez ada, dolaşım yolu, ayırıcı adalar)",
    KATLI: "Katlı kesişme (alt/üst geçit, bağlantı yok)",
}
# Tek şeritli kentsel dönel kavşak varsayılanları (Özinal ve Uz 2021, Politeknik Dergisi 24(1): 283-297;
# derlenen kılavuzlar): dıştan dışa çap 26-50 m (Almanya), 27-55 m (ABD), 30-50 m (Fransa); dolaşım yolu
# 5-7 m; giriş yolu yarıçapı 10-30 m; ayırıcı ada en az 15 m; dış çap / merkez ada ~1,4-1,5.
DONEL_VARSAYILAN = {"serit": 1.0, "dis_cap": 36.0, "dolasim": 6.0, "giris_yaricap": 15.0, "ayirici_uzunluk": 15.0,
                    "ayirici_bas": 1.0, "ayirici_genislik": 3.0, "gecis": 15.0}
# Çok şeritli (iki şeritli halka) dönel kavşak: Özinal ve Uz (2021) Çizelge 1'de dıştan dışa çap İngiltere 36-100 m,
# ABD 46-91 m, Almanya 40 m'den başlar; dolaşım yolu şerit başına 3,5-4,9 m. Varsayılan 50 m çap, 2 x 4,5 m dolaşım.
# Kollar ayırıcı adanın yanında halkanın şerit sayısı kadar şeride genişler.
DONEL_COK_SERITLI = {"serit": 2.0, "dis_cap": 50.0, "dolasim": 9.0}
DONEL_SERIT_GENISLIGI = (3.5, 4.9)  # m, şerit başına dolaşım yolu
# Katlı kesişmede üstten geçen yol: yol sınıfı yüksek olan (eşitse geniş olan).
YOL_SINIFI = {"ErismeKontrolluKarayoluOtoyol": 3, "1DereceYol": 2, "2DereceYol": 1}
DAMLA_ADASI = "Damla adası"
AYIRICI_ADA = "Ayırıcı ada"  # dönel kavşağın kollarındaki ada (1.11.0'dan önce "Damla adası" yazılıyordu)
# Damla adası varsayılanları: KGM Karayolu Tasarım El Kitabı (eşdüzey kavşak, damla tasarımı) kopyalarında
# geçen değerler: damla başı R = 1,5 m ve ana yol kenarından 2-4 m geride, baş genişliği 1,5-5 m,
# damla yaklaşık 25 m, sonu R = 0,75 m. Kopyalar sonu yan yol ekseninden 1 m sola kaydırır; varsayılan 0 (aksa hizalı).
DAMLA_VARSAYILAN = {"bas_uzaklik": 3.0, "bas_yaricap": 1.5, "uzunluk": 25.0, "son_yaricap": 0.75,
                    "son_kaydirma": 0.0, "gecis": 15.0}  # gecis: genişlemenin normal yola döndüğü boy (m)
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
    from .ada_hafizasi import gpkg_tablosu_var
    if not olustur and not gpkg_tablosu_var(gpkg, TABLO):
        return None  # henüz çözüm yok: açmayı denemek QGIS günlüğüne "Cannot find layer" yazar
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

    from .compat import FIELD_STRING
    alanlar = QgsFields()
    alanlar.append(QgsField("Tip", FIELD_STRING, len=40))
    alanlar.append(QgsField("Aciklama", FIELD_STRING, len=120))
    alanlar.append(QgsField("Olculer", FIELD_STRING))
    secenek = QgsVectorFileWriter.SaveVectorOptions()
    secenek.driverName = "GPKG"
    secenek.layerName = TABLO
    secenek.layerOptions = ["SPATIAL_INDEX=YES"]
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


class AksDizini(list):
    """Bir işlem boyunca değişmeyen aks listesi [(geometri, profil)] ve önbellekleri.

    Düz liste gibi kullanılır. Yol motoru bir kurma boyunca tek bir AksDizini geçirir: ağın düğümleri
    (dugumler) bir kez hesaplanır, kollar aksların uzamsal diziniyle bulunur ve düğüm başına saklanır;
    her düğümde bütün ağ taranmaz. Sonuçlar düz listeyle aynıdır (aday akslar liste sırasıyla gezilir).
    ``ortak``: aynı geometrileri aynı sırayla taşıyan (yalnız profilleri farklı) başka bir AksDizini;
    uzamsal dizini ve düğümleri onunla paylaşılır.
    """

    def __init__(self, akslar=(), ortak=None):
        super().__init__(akslar)
        self._geo = ortak._geo if ortak is not None else {"dizin": None, "dugumler": None}
        self._kollar = {}
        self._etki = None

    def dizin(self):
        """Aksların sınır kutusu dizini (öğe kimliği listedeki sıra)."""
        if self._geo["dizin"] is None:
            from qgis.core import QgsSpatialIndex
            dizin = QgsSpatialIndex()
            for i, (geom, _p) in enumerate(self):
                if geom is not None and not geom.isEmpty():
                    dizine_ekle(dizin, i, geom.boundingBox())
            self._geo["dizin"] = dizin
        return self._geo["dizin"]


def _yakin_akslar(akslar, kutu):
    """Kutuya değebilecek akslar, liste sırasıyla (AksDizini'nde dizinden, düz listede hepsi)."""
    if isinstance(akslar, AksDizini):
        return [akslar[i] for i in sorted(akslar.dizin().intersects(kutu))]
    return akslar


def en_buyuk_etki(akslar) -> float:
    """Ağdaki herhangi bir düğümün etki yarıçapının (etki_yaricapi) üst sınırı: bütün aksların en büyüğü.
    Bir düğümün bölgesi pencereye ancak bu kadar yakınsa değebilir."""
    if isinstance(akslar, AksDizini) and akslar._etki is not None:
        return akslar._etki
    from .mpyy_road import yari_genislik
    deger = max((yari_genislik(p) + p.kose_yaricapi + max(p.sol_kaldirim, p.sag_kaldirim) for _g, p in akslar),
                default=0.0) + 3.0
    if isinstance(akslar, AksDizini):
        akslar._etki = deger
    return deger


def kollar(nokta: QgsPointXY, akslar) -> list:
    """Düğümden çıkan kollar: [(aks geometrisi, profil, yön açısı derece)]. akslar: [(geometri, profil)]
    (AksDizini ise dizinle bulunur ve noktaya göre saklanır)."""
    onbellek = akslar._kollar if isinstance(akslar, AksDizini) else None
    anahtar = (nokta.x(), nokta.y())
    if onbellek is not None and anahtar in onbellek:
        return list(onbellek[anahtar])
    temas = QgsGeometry.fromPointXY(nokta).buffer(DUGUM_TOLERANSI, 4)
    out = []
    for geom, profil in _yakin_akslar(akslar, temas.boundingBox()):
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
    if onbellek is not None:
        onbellek[anahtar] = out
        return list(out)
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
    """Ağın kavşak düğümleri: en az üç kolun buluştuğu noktalar. Aks ucu bir kol, aksın içinden geçtiği
    nokta iki kol sayılır; böylece henüz bölünmemiş T ve X kesişimleri de düğümdür.
    akslar: [(geometri, profil)]; AksDizini ise işlem başına bir kez hesaplanır."""
    if isinstance(akslar, AksDizini):
        if akslar._geo["dugumler"] is None:
            akslar._geo["dugumler"] = _dugumleri_bul(akslar)
        return list(akslar._geo["dugumler"])
    return _dugumleri_bul(akslar)


def _dugumleri_bul(akslar) -> list:
    from qgis.core import QgsFeature, QgsSpatialIndex
    adaylar = {}

    def ekle(n):
        adaylar.setdefault((round(n.x(), 2), round(n.y(), 2)), QgsPointXY(n))
    geomlar = [g for g, _p in akslar]
    dizin = QgsSpatialIndex()
    for i, g in enumerate(geomlar):
        pl = _noktalar(g)
        if len(pl) >= 2:
            ekle(pl[0])
            ekle(pl[-1])
        f = QgsFeature(i)
        f.setGeometry(g)
        dizin.addFeature(f)
    for i, g in enumerate(geomlar):  # bölünmemiş aksların kesişimleri
        for j in dizin.intersects(g.boundingBox()):
            if j <= i or not g.intersects(geomlar[j]):
                continue
            kesisim = g.intersection(geomlar[j])
            for p in kesisim.vertices():
                ekle(QgsPointXY(p.x(), p.y()))
    out = []
    for n in adaylar.values():
        temas = QgsGeometry.fromPointXY(n).buffer(DUGUM_TOLERANSI, 4)
        adet = 0
        for j in dizin.intersects(temas.boundingBox()):
            g = geomlar[j]
            if not g.intersects(temas):
                continue
            pl = _noktalar(g)
            uc = len(pl) >= 2 and (pl[0].sqrDist(n) <= DUGUM_TOLERANSI ** 2 or pl[-1].sqrDist(n) <= DUGUM_TOLERANSI ** 2)
            adet += 1 if uc else 2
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


def uygula(diger, cozumler, akslar, pencere: QgsGeometry | None = None, ada_kenari=None) -> dict:
    """Kavşak çözümlerini kurulmuş platforma uygular. Katman düzenleme kipinde olmalı.

    Çözümü olmayan düğümler varsayılan tam erişimli kavşaktır: ana yolun refüjü açıklıkta
    tam genişlikte kesilir (T kavşağında yan yol aksı ana yolun aksında bittiği için kurma
    refüjü yalnız aksa kadar oyar) ve açıklığın iki ucundaki refüj burnu yarım daireyle biter.
    Dönüş: {"uygulanan": n, "uyari": [metin]}."""
    sonuc = {"uygulanan": 0, "uyari": []}
    atanmis = []
    for cozum in cozumler or []:
        atanmis.append(cozum.nokta)
        if pencere is not None:
            bolge = cozum_bolgesi(cozum, akslar)
            if bolge is None or not bolge.intersects(pencere):
                continue
        if cozum.tip == SAG_GIRIS_CIKIS:
            uyari = _sag_giris_cikis(diger, cozum.nokta, akslar)
        elif cozum.tip == KANALIZE:
            _tam_erisim(diger, cozum.nokta, akslar)
            uyari = _damla_genislet(diger, cozum, akslar)
        elif cozum.tip == KATLI:
            uyari = _katli(diger, ada_kenari, cozum.nokta, akslar)
        elif cozum.tip == DONEL:
            uyari = _donel(diger, ada_kenari, cozum, akslar)
            if not uyari:
                uyari = _damla_genislet(diger, cozum, akslar)
        else:
            uyari = f"Bilinmeyen kavşak çözümü: {cozum.tip}"
        if uyari:
            sonuc["uyari"].append(uyari)
        else:
            sonuc["uygulanan"] += 1
    noktalar = dugumler(akslar)
    if pencere is not None:
        # Etki dairesi pencereye değemeyecek kadar uzak düğümler baştan elenir (_pencerede onları zaten atlar);
        # kalanlar düğüm sırasıyla işlenir.
        kutu = pencere.boundingBox()
        kutu.grow(en_buyuk_etki(akslar) + 1.0)
        noktalar = [n for n in noktalar if kutu.contains(n)]
    for dugum in noktalar:
        if any(dugum.sqrDist(n) <= DUGUM_TOLERANSI ** 2 for n in atanmis):
            continue
        if pencere is not None and not _pencerede(dugum, akslar, pencere):
            continue
        _tam_erisim(diger, dugum, akslar)
    return sonuc


def cozum_bolgesi(cozum: Cozum, akslar) -> QgsGeometry | None:
    """Çözümün platformu değiştirdiği bölge ve adaları (yerel kurma penceresi bunları kapsamalı)."""
    r = etki_yaricapi(cozum.nokta, akslar)
    if cozum.tip == DONEL:
        r = max(r, donel_yaricapi(cozum.nokta, akslar, cozum.olculer)[0])
    elif cozum.tip == KATLI:
        r += 2.0
    try:
        r = max(r, float(cozum.olculer.get("bolge_r", 0.0)))  # atandığı andaki bölge
    except (TypeError, ValueError):
        pass
    if r <= 0:
        return None
    parcalar = [QgsGeometry.fromPointXY(cozum.nokta).buffer(r + 1.0, 32)]
    for wkt in list(cozum.olculer.get("adalar", [])) + ([cozum.olculer["orta"]] if cozum.olculer.get("orta") else []):
        g = QgsGeometry.fromWkt(wkt)
        if g is not None and not g.isEmpty():
            parcalar.append(g.buffer(3.0, 8))
    return QgsGeometry.unaryUnion(parcalar)


def tam_erisim_bolgeleri(akslar) -> list:
    """Varsayılan kavşağın (_tam_erisim) refüj açıklığını ve burunlarını yazdığı bölgeler: refüjlü kolu olan
    her düğümün etki dairesi. Yerel kurma penceresi bunları bütün olarak kapsar."""
    return [b for b in (tam_erisim_bolgesi(n, akslar) for n in dugumler(akslar)) if b is not None]


def tam_erisim_bolgesi(n: QgsPointXY, akslar) -> QgsGeometry | None:
    """Bir düğümün tam_erisim_bolgeleri'ndeki bölgesi; refüjlü kolu olan kavşak değilse None. Yarıçap en çok
    en_buyuk_etki + 1 m: yerel kurma yalnız pencereye o kadar yakın düğümlere bakar."""
    kl = kollar(n, akslar)
    if len(kl) >= 3 and any(not p.tek_yon and p.refuj > 0 for _g, p, _a in kl):
        return QgsGeometry.fromPointXY(n).buffer(etki_yaricapi(n, akslar) + 1.0, 32)
    return None


def _pencerede(nokta, akslar, pencere) -> bool:
    r = etki_yaricapi(nokta, akslar)
    return QgsGeometry.fromPointXY(nokta).buffer(r, 8).intersects(pencere)


def _yon(aci: float, uzunluk: float, nokta: QgsPointXY) -> QgsPointXY:
    a = math.radians(aci)
    return QgsPointXY(nokta.x() + uzunluk * math.cos(a), nokta.y() + uzunluk * math.sin(a))


def _tam_erisim(diger, nokta: QgsPointXY, akslar) -> None:
    """Varsayılan kavşak: refüj açıklığı tam genişlikte, uçları yarım daire burunlu."""
    from .mpyy_road import (KALDIRIM, NESNE_TIP_ALANI, REFUJ, TASIT_YOLU, _alt, _features_near, hassas_fark, hassas_kesisim,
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
            kalan = _polygonal(hassas_fark(f.geometry(), parca))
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
        oyuk = [_polygonal(hassas_kesisim(f.geometry(), bant)) for f in refuj_nesneleri()]
        oyuk = [o for o in oyuk if o is not None and o.area() > 0.001]
        if oyuk:
            tasita_kat(_polygonal(QgsGeometry.unaryUnion(oyuk)))

    # 2. Refüj burnu: açıklıktaki düz uç yarım daireye yuvarlanır (açılış, yarıçap refüjün yarısı).
    yerel = QgsGeometry.fromPointXY(nokta).buffer(r + 3.0 * genis, 32)
    for f in refuj_nesneleri():
        g = _polygonal(hassas_kesisim(f.geometry(), yerel))  # uzun refüjün yalnız düğüm çevresi
        if g is None:
            continue
        # Burun yarıçapı her refüj parçasının kendi genişliğinin yarısı. Şeridin genişliği alan ve çevreden:
        # dikdörtgende Ç = 2(U + G), A = U G  =>  G = (Ç - kök(Ç² - 16 A)) / 4.
        artiklar = []
        for parca in (g.asGeometryCollection() if g.isMultipart() else [g]):
            if parca.area() <= 0:
                continue
            cevre = QgsGeometry(parca.constGet().boundary()).length()
            w = min(genis, (cevre - math.sqrt(max(cevre * cevre - 16.0 * parca.area(), 0.0))) / 4.0) / 2.0 * 0.98
            acilis = parca.buffer(-w, 16).buffer(w, 16)
            if acilis is None:
                continue
            artiklar.append(hassas_fark(parca, acilis))
        artik = _polygonal(hassas_kesisim(QgsGeometry.unaryUnion(artiklar), daire)) if artiklar else None
        if artik is None or artik.area() < 0.01:
            continue
        # Kurmanın kestiği daire kenarındaki uçlar burun değildir: dairenin içinde kalan artıklar alınır.
        artik = _polygonal(hassas_kesisim(artik, QgsGeometry.fromPointXY(nokta).buffer(r - 2.0 * genis, 32)))
        if artik is not None and artik.area() > 0.01:
            tasita_kat(artik)


def _kol_boyunca(nokta: QgsPointXY, g: QgsGeometry, aci: float, uzaklik: float) -> tuple:
    """Kolun aksı üzerinde düğümden ``uzaklik`` metre ötedeki nokta ve oradaki dışa doğru birim yön (ux, uy).
    Aks düğümden geçiyorsa ``aci`` (kolun düğümdeki yönü) hangi yana gidileceğini seçer."""
    m0 = g.lineLocatePoint(QgsGeometry.fromPointXY(nokta))
    ileri = g.interpolate(min(g.length(), m0 + 1.0)).asPoint()
    isaret = 1.0 if _fark(_aci(nokta, QgsPointXY(ileri)), aci) < 90.0 or m0 <= 1e-6 else -1.0
    if m0 >= g.length() - 1e-6:
        isaret = -1.0
    m = max(0.0, min(g.length(), m0 + isaret * uzaklik))
    p = QgsPointXY(g.interpolate(m).asPoint())
    q = QgsPointXY(g.interpolate(max(0.0, min(g.length(), m + isaret * 0.5))).asPoint())
    r = QgsPointXY(g.interpolate(max(0.0, min(g.length(), m - isaret * 0.5))).asPoint())
    dx, dy = q.x() - r.x(), q.y() - r.y()
    boy = math.hypot(dx, dy)
    if boy < 1e-9:
        return p, math.cos(math.radians(aci)), math.sin(math.radians(aci))
    return p, dx / boy, dy / boy


def damla_adalari(nokta: QgsPointXY, akslar, olculer: dict | None = None, halka: float | None = None) -> tuple:
    """Kanalize kavşakta her yan kola bir damla adası. Dönüş: ([(geometri, yan kol profili)], [uyarı]).

    Damla yan yolun aksı boyuncadır (aks kırılsa da izler): başı (geniş ucu) ana yolun taşıt yolu kenarından
    ``bas_uzaklik`` geride, ``bas_yaricap`` yarıçaplı; sonu baştan ``uzunluk`` ötede, ``son_yaricap``
    yarıçaplı ve ana yola doğru bakan sürücünün soluna ``son_kaydirma`` kadar kaydırılmış.
    Ada iki dairenin dışbükey zarfıdır."""
    o = dict(DAMLA_VARSAYILAN, **(olculer or {}))
    kl = kollar(nokta, akslar)
    if halka is not None:  # dönel kavşak: her kolda ayırıcı ada, başı dolaşım yolunun dış kenarından ölçülür
        cift, aa, yari_ana = (), 0.0, 0.0
        if len(kl) < 3:
            return [], ["Dönel kavşak için en az üç kolun buluştuğu bir düğüm gerekir."]
    else:
        cift = ana_yol(kl, refujlu=False)
        if len(kl) < 3 or cift is None:
            return [], ["Kanalize kavşak için düğümden düz geçen bir ana yol ve en az bir yan kol gerekir."]
        _ga, pa_, aa = kl[cift[0]]
        yari_ana = (pa_.tasit_genisligi / 2.0) if pa_.tek_yon else (pa_.refuj / 2.0 + pa_.serit_sayisi * pa_.serit_genisligi)
    out, uyari = [], []
    for k, (g, p, a) in enumerate(kl):
        if k in cift:
            continue
        if halka is not None:
            s0 = halka
        else:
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
        # Baş ve son aksın üzerinde; son, oradaki aks yönüne göre sürücünün soluna kaydırılır (varsayılan 0).
        bas, _bx, _by = _kol_boyunca(nokta, g, a, s_bas)
        son_aks, sx, sy = _kol_boyunca(nokta, g, a, s_son)
        son = QgsPointXY(son_aks.x() + sy * o["son_kaydirma"], son_aks.y() - sx * o["son_kaydirma"])
        ada = QgsGeometry.unaryUnion([QgsGeometry.fromPointXY(bas).buffer(o["bas_yaricap"], 16),
                                      QgsGeometry.fromPointXY(son).buffer(o["son_yaricap"], 8)]).convexHull()
        out.append((ada, p))
        # Damlanın (ayırıcı adanın) iki yanında birer (çok şeritli dönelde halkanın şerit sayısı kadar) şerit
        # kaldırımdan alınır: kalan kaldırım genişliği.
        yan = max(abs((QgsPointXY(v).x() - nokta.x()) * lx + (QgsPointXY(v).y() - nokta.y()) * ly)
                  for v in ada.asPolygon()[0])
        kalan = p.tasit_genisligi / 2.0 + min(p.sol_kaldirim, p.sag_kaldirim) - (yan + o.get("serit", 1) * p.serit_genisligi)
        if kalan < 1.5:
            uyari.append(f"Damla adasının yanında kaldırım {max(kalan, 0.0):.1f} m'ye iniyor; yan yol "
                         f"{p.toplam_genislik:.1f} m. Yolu genişletmeyi ya da damlayı küçültmeyi düşünün.")
    return out, uyari


def _damla_genislet(diger, cozum: Cozum, akslar) -> str | None:
    """Damla adasının iki yanında birer şerit kalsın diye yan yolun taşıt yolu genişler; genişleme
    kaldırımdan alınır. Ada platformdan sonra oyulur (kavşak adaları gibi)."""
    from .mpyy_road import (KALDIRIM, NESNE_TIP_ALANI, TASIT_YOLU, _alt, _features_near, hassas_fark, hassas_kesisim, _merge_into,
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
    w = 3.5
    # Dönel kavşakta kol, ayırıcı adanın yanında halkanın şerit sayısı kadar şeride genişler; damlada bir şerit.
    serit = max(1, int(round(float(cozum.olculer.get("serit", 1))))) if cozum.tip == DONEL else 1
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
        bolge = QgsGeometry.unaryUnion([ada.buffer(serit * w, 16)] + ([normal] if normal is not None else [])).convexHull()
        feats = _features_near(diger, bolge.boundingBox(), [NESNE_TIP_ALANI])
        alinan = []
        for f in feats:
            if f.attribute(tip_index) != KALDIRIM or not f.geometry().intersects(bolge):
                continue
            parca = _polygonal(hassas_kesisim(f.geometry(), bolge))
            if parca is None or parca.area() < 0.001:
                continue
            kalan = _polygonal(hassas_fark(f.geometry(), bolge))
            if kalan is None:
                alt.deleteFeature(f.id())
            else:
                alt.changeGeometry(f.id(), _single_like(alt, kalan))
            alinan.append(parca)
        if alinan:
            tasitlar = [f for f in _features_near(diger, bolge.boundingBox(), [NESNE_TIP_ALANI])
                        if f.attribute(tip_index) == TASIT_YOLU]
            _merge_into(alt, tasitlar, _polygonal(QgsGeometry.unaryUnion(alinan)), (TASIT_YOLU,), tip_index)
    return None


def katli_ciftler(kl) -> tuple | None:
    """Katlı kesişmenin üst ve alt yolu: dört kollu düğümde birbirini düz kesen iki yol ((i, j), (k, l)).
    Üstteki yol sınıfı yüksek olandır, eşitse geniş olan. Uygun değilse None."""
    if len(kl) != 4:
        return None
    ciftler = [(i, j) for i in range(4) for j in range(i + 1, 4) if _fark(kl[i][2], kl[j][2]) >= KARSI_ACI]
    for a in ciftler:
        b = tuple(k for k in range(4) if k not in a)
        if b in ciftler:
            def anahtar(c):
                p = kl[c[0]][1]
                return (YOL_SINIFI.get(p.yol_tipi, 0), p.toplam_genislik)
            return (a, b) if anahtar(a) >= anahtar(b) else (b, a)
    return None


def _katli(diger, ada_kenari, nokta: QgsPointXY, akslar) -> str | None:
    """Katlı kesişme: düğümde kavşak yoktur. Üstten geçen yolun platformu kesintisiz, alttaki yol onun
    altında kalır; köşeler yuvarlanmaz, ada kenarları keskin köşeyle kapanır. Düğümün çevresi (bir
    daire) iki yolun düz bantlarından yeniden yazılır."""
    from .mpyy_road import KALDIRIM, REFUJ, TASIT_YOLU, hassas_fark, hassas_kesisim, _polygonal, platform_uret
    kl = kollar(nokta, akslar)
    ciftler = katli_ciftler(kl)
    if ciftler is None:
        return (f"({nokta.x():.1f}, {nokta.y():.1f}) katlı kesişme için iki yolun birbirini düz kestiği dört "
                "kollu bir düğüm olmalı.")
    r = etki_yaricapi(nokta, akslar) + 2.0
    daire = QgsGeometry.fromPointXY(nokta).buffer(r, 64)
    genis = QgsGeometry.fromPointXY(nokta).buffer(r + 15.0, 16)

    def bant(cift):
        i, j = cift
        hat = QgsGeometry.unaryUnion([kl[i][0].intersection(genis), kl[j][0].intersection(genis)]).mergeLines()
        parcalar = hat.asGeometryCollection() if hat.isMultipart() else [hat]
        hat = next((g for g in parcalar if g.distance(QgsGeometry.fromPointXY(nokta)) < DUGUM_TOLERANSI), None)
        if hat is None:
            return None
        yeni_ = platform_uret(hat, kl[i][1])
        return {t: _polygonal(hassas_kesisim(yeni_[t], daire)) if yeni_[t] is not None else None
                for t in (TASIT_YOLU, REFUJ, KALDIRIM)}
    ust, alttaki_yol = bant(ciftler[0]), bant(ciftler[1])
    if ust is None or alttaki_yol is None:
        return f"({nokta.x():.1f}, {nokta.y():.1f}) katlı kesişmenin yol aksları birleştirilemedi."
    ayak = QgsGeometry.unaryUnion([g for g in ust.values() if g is not None])
    yeni = {}
    for t in (TASIT_YOLU, REFUJ, KALDIRIM):
        alttaki = _polygonal(hassas_fark(alttaki_yol[t], ayak)) if alttaki_yol[t] is not None else None
        parcalar = [g for g in (ust[t], alttaki) if g is not None]
        yeni[t] = _polygonal(QgsGeometry.unaryUnion(parcalar)) if parcalar else None

    return _bolgeyi_yaz(diger, ada_kenari, daire, genis, yeni, "Katlı kesişme", akslar)


def donel_uyarilari(olculer: dict) -> list:
    """Dönel kavşak ölçülerinin şerit sayısıyla uyumu (Özinal ve Uz 2021): çok şeritli halkada dış çap en az ~40 m
    ve dolaşım yolu şerit başına 3,5-4,9 m; tek şeritlide 5-7 m dolaşım, dış çap 40-55 m'yi geçerse çok şeritli
    düşünülmeli. Engellemez, uyarır."""
    o = dict(DONEL_VARSAYILAN, **olculer)
    serit = max(1, int(round(float(o.get("serit", 1)))))
    cap, dolasim = float(o["dis_cap"]), float(o["dolasim"])
    out = []
    if serit >= 2:
        if cap < 40.0:
            out.append(f"{cap:.0f} m dış çap iki şeritli dönel kavşak için küçük; kılavuzlar 40 m'den (Almanya), "
                       "46 m'den (ABD) başlar.")
        en_az, en_cok = (serit * DONEL_SERIT_GENISLIGI[0], serit * DONEL_SERIT_GENISLIGI[1])
        if not en_az <= dolasim <= en_cok:
            out.append(f"{serit} şeritli halkada dolaşım yolu {en_az:.1f}-{en_cok:.1f} m olmalı (şerit başına "
                       f"3,5-4,9 m); girilen {dolasim:.1f} m.")
    elif cap > 55.0:
        out.append(f"{cap:.0f} m dış çap tek şeritli dönel kavşak için büyük (en çok 50-55 m); iki şeritli halka düşünün.")
    return out


def donel_yaricapi(nokta: QgsPointXY, akslar, olculer: dict) -> tuple:
    """Dönel kavşağın yeniden kurulduğu bölgenin yarıçapı ve sınırı aşıp aşmadığı: (yarıçap, uyarı).
    Bölge halka + kaldırım + iki giriş yarıçapı kadardır; komşu kavşağın bölgesine taşmaz."""
    o = dict(DONEL_VARSAYILAN, **olculer)
    kl = kollar(nokta, akslar)
    if len(kl) < 3:
        return 0.0, "Dönel kavşak için en az üç kolun buluştuğu bir düğüm gerekir."
    kaldirim = max(max(p.sol_kaldirim, p.sag_kaldirim) for _g, p, _a in kl)
    istenen = o["dis_cap"] / 2.0 + kaldirim + 2.0 * o["giris_yaricap"] + 5.0
    sinir = istenen
    # Uzaklığı istenen + en büyük etki yarıçapını aşan düğüm sınırı düşüremez: yalnız yakındakiler hesaplanır.
    uzak = (istenen + en_buyuk_etki(akslar) + 1.0) ** 2
    for n in dugumler(akslar):
        if n.sqrDist(nokta) <= DUGUM_TOLERANSI ** 2 or n.sqrDist(nokta) > uzak:
            continue
        sinir = min(sinir, math.sqrt(n.sqrDist(nokta)) - etki_yaricapi(n, akslar))
    en_az = o["dis_cap"] / 2.0 + kaldirim + 3.0
    if sinir < en_az:
        return 0.0, (f"Komşu kavşak çok yakın: {o['dis_cap']:.0f} m çaplı dönel kavşak ona taşar. Dış çapı "
                     "küçültün ya da komşu kavşağı uzaklaştırın.")
    return sinir, None


def _donel(diger, ada_kenari, cozum: Cozum, akslar) -> str | None:
    """Dönel kavşak: düğümün çevresi kolların bantları ve dolaşım halkasından yeniden yazılır. Kol ağızları
    giriş yarıçapıyla yuvarlanır, bordür onunla eş merkezli; merkez ada ve ayırıcı adalar kavşak adası
    olarak (PASİF YEŞİL ALAN) platformdan oyulur."""
    from .mpyy_road import (KALDIRIM, REFUJ, TASIT_YOLU, _closing, hassas_fark, hassas_kesisim, _polygonal, platform_uret)
    nokta = cozum.nokta
    o = dict(DONEL_VARSAYILAN, **cozum.olculer)
    r, uyari = donel_yaricapi(nokta, akslar, o)
    if uyari:
        return f"({nokta.x():.1f}, {nokta.y():.1f}) {uyari}"
    kl = kollar(nokta, akslar)
    merkez = QgsGeometry.fromPointXY(nokta)
    daire = merkez.buffer(r, 64)
    genis = merkez.buffer(r + 15.0, 16)
    r_dis = o["dis_cap"] / 2.0
    kaldirim = max(max(p.sol_kaldirim, p.sag_kaldirim) for _g, p, _a in kl)
    rg = o["giris_yaricap"]
    tasit, refuj, kald = [], [], []
    for g, p, _a in kl:
        hat = g.intersection(genis)
        for parca in (hat.asGeometryCollection() if hat.isMultipart() else [hat]):
            if parca.isEmpty() or parca.distance(merkez) > DUGUM_TOLERANSI:
                continue
            yeni = platform_uret(parca, p)
            tasit += [yeni[TASIT_YOLU]] if yeni[TASIT_YOLU] is not None else []
            refuj += [yeni[REFUJ]] if yeni[REFUJ] is not None else []
            kald += [yeni[KALDIRIM]] if yeni[KALDIRIM] is not None else []
    halka_dis = merkez.buffer(r_dis, 64)
    platform0 = QgsGeometry.unaryUnion(tasit + refuj + kald + [merkez.buffer(r_dis + kaldirim, 64)])
    platform = _polygonal(hassas_kesisim(_closing(platform0, rg), daire))
    yol_ici0 = QgsGeometry.unaryUnion(tasit + refuj + [halka_dis])
    yol_ici = _polygonal(hassas_kesisim(_closing(yol_ici0, rg + kaldirim), platform)) if platform else None
    if platform is None or yol_ici is None:
        return f"({nokta.x():.1f}, {nokta.y():.1f}) dönel kavşak platformu kurulamadı."
    # Refüj ayırıcı adanın ucunda biter; ada ile halka arasını ayırıcı ada alır.
    refuj_kes = merkez.buffer(r_dis + o["ayirici_bas"] + o["ayirici_uzunluk"], 64)
    refuj_g = _polygonal(hassas_fark(QgsGeometry.unaryUnion(refuj), refuj_kes)) if refuj else None
    if refuj_g is not None:
        refuj_g = _polygonal(hassas_kesisim(refuj_g, yol_ici))
    yeni = {TASIT_YOLU: _polygonal(hassas_fark(yol_ici, refuj_g)) if refuj_g is not None else yol_ici,
            REFUJ: refuj_g, KALDIRIM: _polygonal(hassas_fark(platform, yol_ici))}
    return _bolgeyi_yaz(diger, ada_kenari, daire, genis, yeni, "Dönel kavşak", akslar)


def _cikmaz_agizlari(akslar, daire) -> QgsGeometry | None:
    """Dairedeki çıkmaz yol uçlarının ağzı (yolun ucunu enine kesen kısa bant): platformun dış çizgisi orada
    ada kenarı değildir, yol açık biter."""
    from .mpyy_road import bos_uclar, yari_genislik
    if not akslar:
        return None
    # Dairedeki bir ucun çıkmaz olup olmadığına yalnız daireye değen akslar karar verir (uca 5 cm'den yakın aks).
    kutu = daire.boundingBox()
    kutu.grow(1.0)
    akslar = [(g, p) for g, p in _yakin_akslar(akslar, kutu) if g.boundingBox().intersects(kutu)]
    uclar = [u for u in bos_uclar([g for g, _p in akslar]) if daire.contains(QgsGeometry.fromPointXY(u))]
    bantlar = []
    for u in uclar:
        for g, p in akslar:
            pl = _noktalar(g)
            if len(pl) < 2:
                continue
            if pl[0].sqrDist(u) < 1e-4:
                a, b = pl[0], pl[1]
            elif pl[-1].sqrDist(u) < 1e-4:
                a, b = pl[-1], pl[-2]
            else:
                continue
            dx, dy = a.x() - b.x(), a.y() - b.y()
            boy = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / boy, dx / boy
            w = yari_genislik(p) + 1.0
            agiz = QgsGeometry.fromPolylineXY([QgsPointXY(a.x() - nx * w, a.y() - ny * w),
                                               QgsPointXY(a.x() + nx * w, a.y() + ny * w)])
            bantlar.append(agiz.buffer(0.3, 2))
    return QgsGeometry.unaryUnion(bantlar) if bantlar else None


def _bolgeyi_yaz(diger, ada_kenari, daire, genis, yeni: dict, ad: str, akslar=None) -> str | None:
    """Dairenin içindeki platformu yeni parçalarla değiştirir; ada kenarını platformun yeni dış çizgisiyle
    yeniler ve dairenin sınırında dikiş yerlerini birleştirir. Çıkmaz yol uçlarının ağzına ada kenarı çizilmez
    (``akslar``: [(geometri, profil)])."""
    from qgis.core import QgsFeature
    from .mpyy_road import (ADA_KENARI_KALINLIK, ADA_KENARI_TIPI, NESNE_TIP_ALANI, _alt, _features_near, hassas_fark, hassas_kesisim,
                            _kenar_dikislerini_kapat, _kopya_kaynagi, _line_parts, _merge_into, _new_feature, _polygonal,
                            _single_like)
    katman = _alt(diger)
    tip_index = katman.fields().indexOf(NESNE_TIP_ALANI)
    for f in _features_near(diger, daire.boundingBox(), [NESNE_TIP_ALANI]):
        g = f.geometry()
        if not g.intersects(daire):
            continue
        kalan = _polygonal(hassas_fark(g, daire))
        if kalan is None:
            katman.deleteFeature(f.id())
        else:
            katman.changeGeometry(f.id(), _single_like(katman, kalan))
    for t, g in yeni.items():
        if g is None:
            continue
        feats = [f for f in _features_near(diger, g.boundingBox(), [NESNE_TIP_ALANI]) if f.attribute(tip_index) == t]
        if not _merge_into(katman, feats, g, (t,), tip_index):
            if not diger.addFeature(_new_feature(diger, g, {NESNE_TIP_ALANI: t})):
                return f"{ad} platformu yazılamadı."
    if ada_kenari is None:
        return None
    akatman = _alt(ada_kenari)
    fi = akatman.fields().indexOf("fid")
    for f in _features_near(ada_kenari, daire.boundingBox(), []):
        g = f.geometry()
        if not g.intersects(daire):
            continue
        parcalar = _line_parts(hassas_fark(g, daire))
        if not parcalar:
            akatman.deleteFeature(f.id())
            continue
        akatman.changeGeometry(f.id(), _single_like(akatman, parcalar[0]))
        for parca in parcalar[1:]:
            ek = QgsFeature(_kopya_kaynagi(akatman, f.id()))
            ek.setGeometry(_single_like(akatman, parca))
            if fi >= 0:
                ek.setAttribute(fi, None)
            akatman.addFeature(ek)
    # Parçalar arasındaki sıfır kalınlıklı çatlaklar sınır sayılıp yolun içinde ada kenarı çizmesin (1 cm kapanış).
    from .mpyy_road import _catlaksiz
    platform = QgsGeometry.unaryUnion([f.geometry().intersection(genis) for f in
                                       _features_near(diger, genis.boundingBox(), [])])
    platform = (_catlaksiz(_polygonal(platform)) or platform).removeInteriorRings()
    cizgi = QgsGeometry.unaryUnion([QgsGeometry(p.constGet().boundary()) for p in
                                    (platform.asGeometryCollection() if platform.isMultipart() else [platform])])
    ozellik = {"AdaKenariCizgiTip": ADA_KENARI_TIPI, "CizgiKalinligi": ADA_KENARI_KALINLIK}
    agizlar = _cikmaz_agizlari(akslar, daire)
    if agizlar is not None:
        cizgi = hassas_fark(cizgi, agizlar)
    for parca in _line_parts(hassas_kesisim(cizgi, daire)):
        if not ada_kenari.addFeature(_new_feature(ada_kenari, parca, ozellik)):
            return f"{ad} ada kenarı yazılamadı."
    _kenar_dikislerini_kapat(ada_kenari, daire)
    return None


def _sag_giris_cikis(diger, nokta: QgsPointXY, akslar) -> str | None:
    """Ana yolun refüjü düğümde kesintisiz geçer; yan yollar yalnız kendi tarafındaki taşıt
    yoluna bağlanır (sola dönüş ve karşıya geçiş yok). Dönüş: uyarı ya da None."""
    from .mpyy_road import (NESNE_TIP_ALANI, REFUJ, TASIT_YOLU, _alt, _features_near, hassas_fark, hassas_kesisim, _new_feature,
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
    bant = _polygonal(hassas_kesisim(refuj, daire))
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
        if tip != TASIT_YOLU or not g.intersects(bant) or hassas_kesisim(g, bant).area() < 0.001:
            continue
        kalan = _polygonal(hassas_fark(g, bant))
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
# Denetim: otoyolda hemzemin kesişme
# ---------------------------------------------------------------------------
OTOYOL = "ErismeKontrolluKarayoluOtoyol"


def otoyol_hemzemin(akslar, cozumler) -> list:
    """Otoyolun (erişme kontrollü karayolu) hemzemin buluştuğu düğümler: katlı kesişme çözümü olmayan ve
    otoyolun en az bir kolu olan her düğüm; yalnız otoyolların buluştuğu düğüm de (hemzemin otoyol kavşağı).
    akslar: [(geometri, profil)]; cozumler: [Cozum]. Dönüş: [(düğüm, çözüm tipi ya da None, öbür yol tipleri)];
    öbür yol tipleri boşsa düğümde yalnız otoyollar buluşur."""
    out = []
    for n in dugumler(akslar):
        tipler = [p.yol_tipi for _g, p, _a in kollar(n, akslar)]
        if OTOYOL not in tipler:
            continue
        cozum = next((c for c in cozumler or [] if c.nokta.sqrDist(n) <= 0.25), None)
        if cozum is not None and cozum.tip == KATLI:
            continue
        out.append((n, cozum.tip if cozum is not None else None, sorted({t for t in tipler if t != OTOYOL})))
    return out


# ---------------------------------------------------------------------------
# Denetim: ana yolda ardışık kavşakların aralığı
# ---------------------------------------------------------------------------
# Kentsel arterde ardışık kavşak ve refüj açıklığı aralığı için resmî bir Türkiye eşiği bulunamadı. Varsayılanlar
# Karayolları Kenarında Yapılacak ve Açılacak Tesisler Hakkında Yönetmelik md. 17'deki tesis bağlantısı - kavşak
# uzaklıklarından benzetmedir: bölünmüş devlet yolunda en az 200 m, diğer il yollarında en az 100 m. Aynı madde,
# bölünmüş yolda ayırıcıda açıklık bırakmadan yalnız sağdan bağlanan yolları sayıma katmaz. Eşikler ayarlanabilir.
KAVSAK_ARALIGI_VARSAYILAN = {"1DereceYol": 200.0, "2DereceYol": 100.0}
KAVSAK_ARALIGI_AYARI = "pln3113_nip/kavsak_araligi/"


def kavsak_araligi_esikleri() -> dict:
    """Yol tipi -> en az kavşak aralığı (m); 0 olan tip denetlenmez. Ayarlardan, yoksa varsayılan."""
    from qgis.core import QgsSettings
    ayar = QgsSettings()
    return {t: ayar.value(KAVSAK_ARALIGI_AYARI + t, v, type=float) for t, v in KAVSAK_ARALIGI_VARSAYILAN.items()}


def kavsak_araliklari(akslar, cozumler, esikler: dict | None = None) -> list:
    """Ana yol boyunca ardışık bağlantı noktaları eşikten yakın mı.

    akslar: [(fid, geometri, profil)]. Yollar düz devam ettikleri yerde (aynı enkesit) tek aksa birleşir; her
    birleşik aks boyunca kavşak düğümleri sıralanır. Katlı kesişme (bağlantı yok) ve refüjlü yolda sağ giriş -
    sağ çıkış (refüj açıklığı yok) sayılmaz. Dönüş: [(düğüm 1, düğüm 2, aks boyunca uzaklık, yol tipi, eşik)]."""
    from .mpyy_road import seritlere_birlestir
    esikler = kavsak_araligi_esikleri() if esikler is None else esikler
    ak = [(g, p) for _f, g, p in akslar]
    noktalar = dugumler(ak)
    out, gorulen = [], set()
    for _fid, g, p in seritlere_birlestir(akslar):
        esik = float(esikler.get(p.yol_tipi, 0.0) or 0.0)
        if esik <= 0:
            continue
        refujlu = not p.tek_yon and p.refuj > 0
        sirali = []
        for n in noktalar:
            if g.distance(QgsGeometry.fromPointXY(n)) > DUGUM_TOLERANSI:
                continue
            cozum = next((c for c in cozumler or [] if c.nokta.sqrDist(n) <= 0.25), None)
            if cozum is not None and (cozum.tip == KATLI or (cozum.tip == SAG_GIRIS_CIKIS and refujlu)):
                continue
            sirali.append((g.lineLocatePoint(QgsGeometry.fromPointXY(n)), n))
        sirali.sort(key=lambda t: t[0])
        for (m1, n1), (m2, n2) in zip(sirali, sirali[1:]):
            anahtar = tuple(sorted(((round(n1.x(), 2), round(n1.y(), 2)), (round(n2.x(), 2), round(n2.y(), 2)))))
            if m2 - m1 < esik and anahtar not in gorulen:
                gorulen.add(anahtar)
                out.append((n1, n2, m2 - m1, p.yol_tipi, esik))
    return out


# ---------------------------------------------------------------------------
# Atama (Plan Çiz aracı ve testler)
# ---------------------------------------------------------------------------
def _ag_akslari(yolorta) -> list:
    """Yolorta aksları: [(fid, geometri, profil)]; profili okunamayan aks atlanır."""
    from .mpyy_road import _akslar
    return _akslar(yolorta, 0.0, 0.0, 8.0, {"hata": []})


def dugum_bul(yolorta, nokta: QgsPointXY, tolerans: float = 15.0, ag=None):
    """Tıklanan noktaya en yakın kavşak düğümü (tolerans içinde) ya da None. ``ag``: işlemin Yolorta okuması
    (mpyy_road.YolAgiAnligi); verilmezse katman okunur."""
    akslar = ag.dizin(0.0, 0.0, 8.0) if ag is not None else [(g, p) for _f, g, p in _ag_akslari(yolorta)]
    adaylar = [(n.sqrDist(nokta), n) for n in dugumler(akslar)]
    adaylar = [a for a in adaylar if a[0] <= tolerans * tolerans]
    return min(adaylar, key=lambda a: a[0])[1] if adaylar else None


def _yeniden_kur(yolorta, nokta: QgsPointXY, ag=None) -> dict:
    """Düğüme değen aksların çevresi yeniden kurulur (çözüm uygulanır ya da kalkar). ``ag``: işlemin baştaki
    Yolorta okuması; çözüm yazımı aksları değiştirmediği için yeniden okunmaz."""
    from .mpyy_road import YolAgiAnligi, yari_genislik
    from ..maptools.yol_agi_izleyici import yol_agini_guncelle
    ag = ag if ag is not None else YolAgiAnligi(yolorta)
    akslar = ag.akslar(0.0, 0.0, 8.0, {"hata": []})
    temas = QgsGeometry.fromPointXY(nokta).buffer(DUGUM_TOLERANSI, 4)
    eski = {fid: (QgsGeometry(g), yari_genislik(p)) for fid, g, p in akslar if g.intersects(temas)}
    return yol_agini_guncelle(eski=eski or None, ag=ag)


def cozum_ata(tip: str, nokta: QgsPointXY, olculer: dict | None = None, project=None) -> dict:
    """Düğüme kavşak çözümü atar (varsa öncekinin yerine) ve düğümün çevresini yeniden kurar.
    Çözüm kaydı, adaları ve platform tek geri alma etiketi taşır: bir Ctrl+Z hepsini geri alır.
    Dönüş: {"nokta": düğüm, "uyari": [..]}."""
    from .mpyy_road import geri_alma_etiketi
    with geri_alma_etiketi():
        return _cozum_ata(tip, nokta, olculer, project)


def _cozum_ata(tip: str, nokta: QgsPointXY, olculer: dict | None, project) -> dict:
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    if tip not in TIPLER:
        raise ValueError(f"Bilinmeyen kavşak çözümü: {tip}")
    project = project or QgsProject.instance()
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        raise ValueError("MPYY yol katmanları projede bulunamadı.")
    yolorta = katmanlar["Yolorta"]
    from .mpyy_road import YolAgiAnligi
    ag = YolAgiAnligi(yolorta)  # aksları işlem boyunca bir kez oku: çözüm yazımı aksları değiştirmez
    dugum = dugum_bul(yolorta, nokta, ag=ag)
    if dugum is None:
        raise ValueError("Tıklanan yerin yakınında bir kavşak düğümü yok (en az üç yol kolunun buluştuğu nokta).")
    akslar = ag.dizin(0.0, 0.0, 8.0)
    if tip == KATLI and katli_ciftler(kollar(dugum, akslar)) is None:
        raise ValueError("Katlı kesişme, iki yolun birbirini düz kestiği dört kollu bir düğüme verilir "
                         "(alt/üst geçit; T ya da çok kollu düğümde kurulamaz).")
    if tip == SAG_GIRIS_CIKIS and ana_yol(kollar(dugum, akslar)) is None:
        raise ValueError("Bu düğümden refüjlü bir ana yol düz geçmiyor. Sağ giriş – sağ çıkış, ana yolun "
                         "refüjü kavşakta kesilmeden geçsin diye kullanılır.")
    katman = cozum_katmani(project, olustur=True, yolorta=getattr(yolorta, "layer", yolorta))
    if katman is None:
        raise ValueError("Kavşak çözümü yalnız GeoPackage çalışma alanında saklanabilir.")
    olculer = dict(olculer or {})
    if tip == DONEL:
        _r, uyari = donel_yaricapi(dugum, akslar, olculer)
        if uyari:
            raise ValueError(uyari)
    from ..maptools.yol_agi_izleyici import tek_islem
    # Hata ya da iptal olursa (uzun kurmada) çözüm, adaları ve platform işlemden önceki haline döner.
    with tek_islem(project, ek=[katman]):
        _damlalari_sil(dugum, katman, project)  # önceki çözümün adaları
        olculer, uyarilar = _adalari_kur(tip, dugum, akslar, olculer, project)
        if tip == DONEL:
            uyarilar = donel_uyarilari(olculer) + uyarilar
        # Bölgenin o anki yarıçapı saklanır: düğümün kolları sonradan değişse de yerel kurma bölgenin tamamını kapsar.
        bolge = cozum_bolgesi(Cozum(dugum, tip, olculer), akslar)
        if bolge is not None:
            b = bolge.boundingBox()
            olculer["bolge_r"] = round(max(b.width(), b.height()) / 2.0, 2)
        _yaz(katman, dugum, tip, olculer)
        sonuc = _yeniden_kur(yolorta, dugum, ag=ag)
    uyarilar += [h for h in sonuc.get("hata", []) if "kavşak" in h.lower() or "refüj" in h.lower() or "damla" in h.lower()]
    return {"nokta": dugum, "uyari": list(dict.fromkeys(uyarilar))}  # aynı uyarı kol başına yinelenmesin


def _adalari_kur(tip: str, dugum: QgsPointXY, akslar, olculer: dict, project) -> tuple:
    """Çözümün kavşak adalarını (kanalize: damla; dönel: merkez ada ve ayırıcı adalar) PASİF YEŞİL ALAN
    olarak yazar; geometrileri ölçülerde saklanır. Dönüş: (ölçüler, uyarılar)."""
    from .plan_araclari import DONEL_KAVSAK, kavsak_adasi_ekle
    olculer = dict(olculer)
    if tip == KANALIZE:
        adalar, uyarilar = damla_adalari(dugum, akslar, olculer)
        if not adalar:
            raise ValueError(" ".join(uyarilar) or "Damla adası kurulamadı.")
        _cakisan_kavsak_adalarini_sil([a for a, _p in adalar], project)
        for ada, _p in adalar:
            kavsak_adasi_ekle(ada, DAMLA_ADASI, project, oy=False)
        olculer = dict(DAMLA_VARSAYILAN, **olculer)
        olculer["adalar"] = [ada.asWkt(2) for ada, _p in adalar]
        return olculer, uyarilar
    if tip == DONEL:
        o = dict(DONEL_VARSAYILAN, **olculer)
        r_ic = o["dis_cap"] / 2.0 - o["dolasim"]
        if r_ic < 2.0:
            raise ValueError("Dolaşım yolu dış çapa göre çok geniş: merkez ada kalmıyor.")
        orta = QgsGeometry.fromPointXY(dugum).buffer(r_ic, 64)
        damla = {"bas_uzaklik": o["ayirici_bas"], "bas_yaricap": o["ayirici_genislik"] / 2.0,
                 "uzunluk": o["ayirici_uzunluk"], "son_yaricap": 0.5, "son_kaydirma": 0.0, "gecis": o["gecis"],
                 "serit": max(1, int(round(float(o.get("serit", 1)))))}
        adalar, uyarilar = damla_adalari(dugum, akslar, damla, halka=o["dis_cap"] / 2.0)
        _cakisan_kavsak_adalarini_sil([orta] + [a for a, _p in adalar], project)
        kavsak_adasi_ekle(orta, DONEL_KAVSAK, project, oy=False)
        for ada, _p in adalar:
            kavsak_adasi_ekle(ada, AYIRICI_ADA, project, oy=False)
        o["adalar"] = [ada.asWkt(2) for ada, _p in adalar]
        o["orta"] = orta.asWkt(2)
        o["gecis"] = damla["gecis"]
        return o, uyarilar
    return olculer, []


def _cakisan_kavsak_adalarini_sil(yeni_adalar, project) -> int:
    """Çözümün yeni adalarıyla çakışan eski kavşak adalarını (ör. aynı kavşağa çizim yardımcısıyla elle çizilmiş
    dönel kavşak orta adası) siler; aynı kavşağın adası iki kez yazılmaz."""
    from .mpyy_road import KAVSAK_ALANI
    from .plan_araclari import ada_katmanlari
    from ..maptools.mpyy_road_tool import _duzenle
    silinen = 0
    for katman in ada_katmanlari(project):
        if katman.fields().indexOf(KAVSAK_ALANI) < 0:
            continue
        fidler = set()
        for yeni in yeni_adalar:
            istek = QgsFeatureRequest().setFilterRect(yeni.boundingBox()).setFilterExpression(
                f'"{KAVSAK_ALANI}" IS NOT NULL').setSubsetOfAttributes([])
            for f in katman.getFeatures(istek):
                g = f.geometry()
                if (f.hasGeometry() and g.intersects(yeni)
                        and g.intersection(yeni).area() > 0.1 * min(g.area(), yeni.area())):
                    fidler.add(f.id())
        if fidler:
            _duzenle(katman, "Eski kavşak adalarını sil", lambda k=katman, ids=sorted(fidler): k.deleteFeatures(ids))
            silinen += len(fidler)
    return silinen


def cozum_kaldir(nokta: QgsPointXY, project=None) -> bool:
    """Düğümdeki kavşak çözümünü kaldırır; düğüm varsayılan (tam erişimli) kavşağa döner.
    Atama gibi tek geri alma adımıdır."""
    from .mpyy_road import geri_alma_etiketi
    with geri_alma_etiketi():
        return _cozum_kaldir(nokta, project)


def _cozum_kaldir(nokta: QgsPointXY, project) -> bool:
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    project = project or QgsProject.instance()
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        return False
    yolorta = katmanlar["Yolorta"]
    katman = cozum_katmani(project, yolorta=getattr(yolorta, "layer", yolorta))
    from .mpyy_road import YolAgiAnligi
    ag = YolAgiAnligi(yolorta)
    dugum = dugum_bul(yolorta, nokta, ag=ag) or nokta
    if katman is None:
        return False
    if not _yakindakiler(katman, dugum):
        return False
    from ..maptools.yol_agi_izleyici import tek_islem
    with tek_islem(project, ek=[katman]):
        _damlalari_sil(dugum, katman, project)
        _sil(katman, dugum)
        _yeniden_kur(yolorta, dugum, ag=ag)
    return True


def _damlalari_sil(dugum: QgsPointXY, katman, project) -> int:
    """Düğümdeki önceki çözümün damla adalarını siler (çözümde saklanan geometrilerle örtüşen
    KavsakTuru = Damla adası nesneleri; komşu düğümlerin adalarına dokunulmaz)."""
    from .mpyy_road import KAVSAK_ALANI
    from .plan_araclari import ada_katmanlari
    from ..maptools.mpyy_road_tool import _duzenle
    from .plan_araclari import DONEL_KAVSAK
    eskiler = []
    for c in cozumleri_oku(katman):
        if c.nokta.sqrDist(dugum) <= 0.25:
            wkt = list(c.olculer.get("adalar", [])) + ([c.olculer["orta"]] if c.olculer.get("orta") else [])
            eskiler += [g for g in (QgsGeometry.fromWkt(w) for w in wkt) if not g.isEmpty()]
    if not eskiler:
        return 0
    silinen = 0
    for ada_katmani in ada_katmanlari(project):
        if ada_katmani.fields().indexOf(KAVSAK_ALANI) < 0:
            continue
        fidler = []
        for eski in eskiler:
            istek = QgsFeatureRequest().setFilterRect(eski.boundingBox()).setSubsetOfAttributes(
                [KAVSAK_ALANI], ada_katmani.fields())
            for f in ada_katmani.getFeatures(istek):
                if f[KAVSAK_ALANI] in (DAMLA_ADASI, AYIRICI_ADA, DONEL_KAVSAK) and f.hasGeometry()                         and f.geometry().intersects(eski) and f.geometry().intersection(eski).area() > 0.5 * eski.area():
                    fidler.append(f.id())
        if fidler:
            _duzenle(ada_katmani, "Damla adalarını sil", lambda k=ada_katmani, ids=fidler: k.deleteFeatures(ids))
            silinen += len(fidler)
    return silinen


def _yol_katmani(project=None):
    """Yolorta'nın asıl (düzenlenen) katmanı ya da None."""
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik:
        return None
    yolorta = katmanlar["Yolorta"]
    return getattr(yolorta, "layer", yolorta)


def _oturuma_bagla(katman, yol) -> None:
    """Çözüm katmanı yol katmanının düzenleme oturumunu izler: yol kaydedilince kaydedilir,
    düzenleme bırakılınca (geri alınınca) o da geri alınır."""
    if yol is None or katman.customProperty("pln3113_yol_oturumu") == yol.id():
        return
    katman.setCustomProperty("pln3113_yol_oturumu", yol.id())

    lid = yol.id()

    def bagli():
        try:
            return katman.isEditable() and katman.customProperty("pln3113_yol_oturumu") == lid
        except RuntimeError:  # katman projeden kalktı
            return False

    def kaydet():
        if bagli():
            katman.commitChanges()

    def birak():
        if bagli():
            katman.rollBack()
    yol.afterCommitChanges.connect(kaydet)
    yol.afterRollBack.connect(birak)


def _duzenleyerek(katman, islem) -> None:
    """Çözüm tablosuna tek düzenleme adımı. Adım süren yol işleminin geri alma etiketini taşır:
    bir Ctrl+Z çözümü platformla birlikte geri alır. Yol katmanı düzenlemedeyse çözüm katmanı da
    düzenlemeye açılır ve kaydedilmez (yol kaydedilince birlikte kaydedilir); değilse kaydedilir."""
    from .mpyy_road import _kaydedildi, komut_ac
    acildi = not katman.isEditable()
    yol = _yol_katmani()
    birlikte = acildi and yol is not None and yol.isEditable()
    if acildi and not katman.startEditing():
        raise ValueError(f"{katman.name()} düzenlemeye açılamadı.")
    komut_ac(katman, "Kavşak çözümü")
    try:
        islem()
    except Exception:
        katman.destroyEditCommand()
        if acildi:
            katman.rollBack()
        raise
    katman.endEditCommand()
    if birlikte:
        _oturuma_bagla(katman, yol)
    elif acildi:
        _kaydedildi(katman)
        if not katman.commitChanges():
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


def cozumleri_dugumlere_tasi(katman, akslar, project=None, en_cok: float = 15.0, bildirim=None) -> int:
    """Düğümü taşınan (Kavşak / Aks Taşı, düğüm aracı) çözüm, en_cok metre içindeki en yakın çözümsüz
    düğüme taşınır; kanalize ve dönel kavşağın adaları yeni düğüme göre yeniden kurulur. Düğümü kalmayan
    (ör. yol silindi) ve yakında düğüm bulunmayan çözüm adalarıyla birlikte kaldırılır; ``bildirim`` listesine
    yazılır. Dönüş: taşınan ya da kaldırılan çözüm sayısı (ağın tamamı yeniden kurulmalı)."""
    cozumler = cozumleri_oku(katman)
    if not cozumler:
        return 0
    noktalar = dugumler(akslar)
    dolu = {(round(n.x(), 2), round(n.y(), 2)) for n in noktalar
            if any(c.nokta.sqrDist(n) <= DUGUM_TOLERANSI ** 2 for c in cozumler)}
    tasinan = 0
    for c in cozumler:
        if any(c.nokta.sqrDist(n) <= DUGUM_TOLERANSI ** 2 for n in noktalar):
            continue
        adaylar = [(n.sqrDist(c.nokta), n) for n in noktalar
                   if (round(n.x(), 2), round(n.y(), 2)) not in dolu and n.sqrDist(c.nokta) <= en_cok ** 2]
        if not adaylar:
            # Düğüm yok oldu: çözüm anlamını yitirdi; adalarıyla kaldırılır, kalıntı ve yinelenen uyarı kalmaz.
            _damlalari_sil(c.nokta, katman, project or QgsProject.instance())
            _duzenleyerek(katman, lambda fid=c.fid: katman.deleteFeature(fid))
            tasinan += 1
            if bildirim is not None:
                bildirim.append(f"{TIPLER.get(c.tip, c.tip)} çözümünün düğümü kalmadı ({c.nokta.x():.1f}, "
                                f"{c.nokta.y():.1f}); çözüm kaldırıldı.")
            continue
        yeni = min(adaylar, key=lambda a: a[0])[1]
        dolu.add((round(yeni.x(), 2), round(yeni.y(), 2)))
        olculer = {k: v for k, v in c.olculer.items() if k not in ("adalar", "orta")}
        if c.tip in (KANALIZE, DONEL):
            _damlalari_sil(c.nokta, katman, project or QgsProject.instance())
            try:
                olculer, _u = _adalari_kur(c.tip, yeni, akslar, olculer, project or QgsProject.instance())
            except ValueError:
                continue
        alanlar = katman.fields()

        def islem(fid=c.fid, n=yeni, o=olculer):
            katman.changeGeometry(fid, QgsGeometry.fromPointXY(n))
            katman.changeAttributeValue(fid, alanlar.indexOf("Olculer"), json.dumps(o, ensure_ascii=False))
        _duzenleyerek(katman, islem)
        tasinan += 1
    return tasinan
