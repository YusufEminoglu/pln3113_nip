# -*- coding: utf-8 -*-
"""QGIS yapı testleri: büyük planda yol motorunun ve canlı izleyicinin düzenleme başına işi.

Süre eşiği yerine yapı denetlenir (aynı sonuç, daha az iş):
- Yerel kurma Yolorta'yı bir kez okur; Kontrol sanal alanını hesaplatan (bütün sütunlu) okuma yapmaz.
  Tam kurma ve adalari_olustur da bütün sütunlu okumaz.
- Kavşak çözümleri: düğümler işlem başına bir kez, kollar dizinle; pencereden uzak düğümlere bakılmaz
  (8 x 8 ağda yerel kurmanın düğüm işi 4 x 4 ağdakiyle aynı kalır). Dizinli sonuçlar düz listeyle aynı.
- Çıkmaz uçlar, yerel pencere ve pencerenin kavşak bölgeleriyle genişlemesi eski (bütün ağı tarayan)
  hesapla aynı geometriyi verir.
- Kavşakta birleştirme ağ boyunca birleşmiş dev parçayı her parçada değil, yalnız yanında aday olan
  parçada kesiştirir; adalari_olustur yinelenen ada sınamasını dizinle yapar.
- Yerel kurmanın eşitlik denetimi (geniş pencere) ada kenarlarını kurmaz; platformu kenarlı kurmayla aynıdır.
- Canlı izleyicinin önbelleği yalnız değişen fid'leri okur ve her adımda (düzenleme, ekleme, silme, kayıt,
  geri alma, vazgeçme, yeniden yükleme) baştan okumayla aynıdır; yavaş kurmadan sonra gecikme uzar.
- Yol aracının ve izleyicinin zaten kurduğu aksların kaydı (geçici fid'ler kalıcı olur) ikinci bir kurma
  başlatmaz; kurulmadan kaydedilen gerçek düzenleme yine kurulur.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_perf_b_qgis
"""
from __future__ import annotations

import math
import os
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (QgsApplication, QgsFeature, QgsFeatureRequest, QgsGeometry, QgsPointXY,  # noqa: E402
                       QgsProject, QgsVectorLayer, QgsVectorLayerUtils, QgsWkbTypes)

_RESULTS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


class _Okumalar:
    """QgsVectorLayer.getFeatures çağrılarını sayar: (katman, çeşit, bütün sütunlu mu)."""

    def __init__(self):
        self.kayit = []

    def __enter__(self):
        self.asil = vars(QgsVectorLayer)["getFeatures"]  # ham tanımlayıcı: geri konunca bağlanmaya devam eder
        kayit, asil = self.kayit, self.asil

        def sarmal(katman, *a, **k):
            istek = a[0] if a and isinstance(a[0], QgsFeatureRequest) else None
            if istek is None:
                cesit = "tam" if not a else "diger"
            elif istek.filterType() in (QgsFeatureRequest.FilterType.FilterFid, QgsFeatureRequest.FilterType.FilterFids):
                cesit = "fid"
            elif not istek.filterRect().isNull():
                cesit = "kutu"
            else:
                cesit = "tam"
            tum = istek is None or not (istek.flags() & QgsFeatureRequest.Flag.SubsetOfAttributes)
            kayit.append((katman.id(), cesit, tum, katman.fields().indexOf("Kontrol") >= 0))
            return asil.__get__(katman, QgsVectorLayer)(*a, **k)
        QgsVectorLayer.getFeatures = sarmal
        return self

    def __exit__(self, *_):
        QgsVectorLayer.getFeatures = self.asil
        return False

    def tam(self, katman):
        return sum(1 for lid, cesit, _t, _k in self.kayit if lid == katman.id() and cesit == "tam")

    def kontrollu(self):
        """Kontrol alanı olan katmanda bütün sütunlu okuma (her nesnede Kontrol hesaplanır)."""
        return sum(1 for _l, _c, tum, kontrol in self.kayit if tum and kontrol)


def _ag(tmpdir, ad, n, enkesit=None):
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara
    return _izgara(tmpdir, ad, n, enkesit)


def _buk(cizgi, satir=1.5):
    """Ortadaki dikey yolun iki kavşak arasındaki parçasını büker; yerel kurmanın eski hali."""
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, _katmanlar_ve_eski, _line, _orta_dikey
    hedef, c, y1, y2 = _orta_dikey(cizgi, satir)
    k, eski = _katmanlar_ve_eski(hedef.id())
    cizgi.startEditing()
    cizgi.changeGeometry(hedef.id(), _line([(c, y1), (c + 20, 50 + satir * ARALIK), (c, y2)]))
    cizgi.commitChanges()
    return k, eski


# ---------------------------------------------------------------------------
# Okumalar
# ---------------------------------------------------------------------------
def test_okumalar(tmpdir):
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Okumalar: yerel kurma Yolorta'yı bir kez okur, Kontrol hesaplatmaz")
    alan, cizgi, _ = _ag(tmpdir, "okuma", 4)
    k, eski = _buk(cizgi)
    alan_yenilenme = []
    for katman in (alan, cizgi):
        katman.updatedFields.connect(lambda katman=katman: alan_yenilenme.append(katman.name()))
    varsayilan_once = [(katman.name(), i, katman.defaultValueDefinition(i).applyOnUpdate())
                       for katman in (alan, cizgi) for i in range(katman.fields().count())]
    with _Okumalar() as o:
        s = yol_agini_guncelle(eski=eski)
    _ok("yerel kurma (çözümler, kurma, düğümlerde bölme): Yolorta katmanı bir kez baştan okunur",
        s.get("yerel") and o.tam(cizgi) == 1, f"{o.tam(cizgi)} tam okuma, yerel {s.get('yerel')}")
    varsayilan_sonra = [(katman.name(), i, katman.defaultValueDefinition(i).applyOnUpdate())
                        for katman in (alan, cizgi) for i in range(katman.fields().count())]
    _ok("toplu yazım varsayılanları sinyalsiz kapatıp açar: alan listesi yenilenmez (açık tablo ve form kurulmaz), "
        "güncellemede uygula tanımları geri gelir",
        not alan_yenilenme and varsayilan_once == varsayilan_sonra and any(a for _k, _i, a in varsayilan_once),
        f"{len(alan_yenilenme)} updatedFields")
    _ok("yerel kurmada Kontrol sanal alanını hesaplatan (bütün sütunlu) okuma yok", o.kontrollu() == 0,
        str(o.kontrollu()))
    with _Okumalar() as o:
        yol_agini_guncelle()
    _ok("tam kurmada da bütün sütunlu okuma yok (adalar, platform, ada kenarları yalnız geometriyle)",
        o.kontrollu() == 0, str(o.kontrollu()))
    with _Okumalar() as o:
        sonuc = mr.adalari_olustur(k[2], k[1])
    _ok("adalari_olustur(kutu=None) Kontrol hesaplatmaz", o.kontrollu() == 0 and len(sonuc["adalar"]) > 0,
        f"{o.kontrollu()} {len(sonuc['adalar'])}")
    # Ada kenarı bölünüp kopyalanırken kopya kaynağı sanal alanlarsız okunur
    kaynak = next(f for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari")
    with _Okumalar() as o:
        kopya = mr._kopya_kaynagi(k[2], kaynak.id())
    tam = cizgi.getFeature(kaynak.id())
    ayni = all(kopya.attribute(i) == tam.attribute(i) for i in range(cizgi.fields().count())
               if cizgi.fields().at(i).name() not in ("Kontrol", "uzunluk_m"))
    _ok("bölünen ada kenarının kopyası: kayıtlı bütün sütunlar aynı, Kontrol okunmaz",
        ayni and o.kontrollu() == 0, f"aynı {ayni} {o.kontrollu()}")


# ---------------------------------------------------------------------------
# Kavşak çözümleri: dizin ve düğümler
# ---------------------------------------------------------------------------
def test_kavsak_dizini(tmpdir):
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core import mpyy_road as mr

    print("Kavşak çözümleri: dizinli kollar ve düğümler düz listeyle aynı")
    enkesit = {"SolSeritSayisi": 2, "SagSeritSayisi": 2, "SeritGenisligi": 3.5, "RefujGenisligi": 2.5,
               "SolKaldirimGenisligi": 3.0, "SagKaldirimGenisligi": 3.0}
    alan, cizgi, _ = _ag(tmpdir, "dizin", 4, enkesit)
    k, _e = _buk(cizgi)  # bükülmüş aks: eğik kollar
    ag = mr.YolAgiAnligi(k[0])
    dizinli = ag.dizin(0.0, 0.0, 8.0)
    duz = [(g, p) for _f, g, p in kc._ag_akslari(k[0])]
    d1, d2 = kc.dugumler(dizinli), kc.dugumler(duz)
    _ok("düğümler aynı (sıra ve koordinat)", [(n.x(), n.y()) for n in d1] == [(n.x(), n.y()) for n in d2] and d1,
        f"{len(d1)} / {len(d2)}")
    farkli = 0
    for n in d2 + [QgsPointXY(n.x() + 3.0, n.y()) for n in d2[:5]]:
        a, b = kc.kollar(n, dizinli), kc.kollar(n, duz)
        if [(g.asWkt(6), p, round(x, 9)) for g, p, x in a] != [(g.asWkt(6), p, round(x, 9)) for g, p, x in b]:
            farkli += 1
    _ok("her düğümde kollar aynı (aks, profil, açı, sıra)", farkli == 0, f"{farkli} farklı düğüm")
    r = kc.en_buyuk_etki(dizinli)
    _ok("en_buyuk_etki her düğümün etki yarıçapından küçük değil", all(kc.etki_yaricapi(n, duz) <= r for n in d2),
        f"{r:.2f}")
    b1 = [g.asWkt(6) for g in kc.tam_erisim_bolgeleri(dizinli)]
    b2 = [g.asWkt(6) for g in kc.tam_erisim_bolgeleri(duz)]
    _ok("varsayılan kavşak bölgeleri aynı", b1 == b2 and len(b1) > 0, f"{len(b1)} / {len(b2)}")
    ortak = ag.dizin(0.0, 0.0, 3.0)
    _ok("köşe varsayılanı farklı iki dizin uzamsal dizini ve düğümleri paylaşır, kolları paylaşmaz",
        ortak._geo is dizinli._geo and ortak._kollar is not dizinli._kollar)


def _yerel_dugum_isi(tmpdir, ad, n):
    """Ortadaki dikey yol bükülünce yerel kurmanın düğüm işi: hesaplanan düğüm kolları ve düğüm aramaları."""
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    enkesit = {"SolSeritSayisi": 2, "SagSeritSayisi": 2, "SeritGenisligi": 3.5, "RefujGenisligi": 2.5,
               "SolKaldirimGenisligi": 3.0, "SagKaldirimGenisligi": 3.0}
    _alan, cizgi, _ = _ag(tmpdir, ad, n, enkesit)
    _k, eski = _buk(cizgi, satir=0.5)
    sayac = {"kollar": 0, "dugumler": 0}
    asil_k, asil_d = kc.kollar, kc._dugumleri_bul

    def kollar(nokta, akslar):
        if not (isinstance(akslar, kc.AksDizini) and (nokta.x(), nokta.y()) in akslar._kollar):
            sayac["kollar"] += 1
        return asil_k(nokta, akslar)

    def dugumleri_bul(akslar):
        sayac["dugumler"] += 1
        return asil_d(akslar)
    kc.kollar, kc._dugumleri_bul = kollar, dugumleri_bul
    try:
        s = yol_agini_guncelle(eski=eski)
    finally:
        kc.kollar, kc._dugumleri_bul = asil_k, asil_d
    return sayac, s


def test_pencere_disi_dugumler(tmpdir):
    print("Yerel kurma: düğümler bir kez, yalnız pencereye yetişebilen düğümlerin kolları")
    kucuk, s1 = _yerel_dugum_isi(tmpdir, "dugum4", 4)
    buyuk, s2 = _yerel_dugum_isi(tmpdir, "dugum8", 8)
    _ok("düğümler işlem başına bir kez hesaplanır (4 x 4 ve 8 x 8 ağ)", kucuk["dugumler"] == 1 and buyuk["dugumler"] == 1,
        f"{kucuk['dugumler']} {buyuk['dugumler']}")
    _ok("8 x 8 ağda hesaplanan düğüm kolu 4 x 4 ağdakinden fazla değil (iş pencereye bağlı, ağa değil)",
        s1.get("yerel") and s2.get("yerel") and buyuk["kollar"] <= kucuk["kollar"] + 4,
        f"4 x 4: {kucuk['kollar']}, 8 x 8: {buyuk['kollar']} (64 kavşak)")


# ---------------------------------------------------------------------------
# Eski (bütün ağı tarayan) hesapla aynı sonuç
# ---------------------------------------------------------------------------
def _bos_uclar_eski(akslar):
    uclar = []
    for i, geom in enumerate(akslar):
        cizgi = geom.asPolyline() if not geom.isMultipart() else [n for p in geom.asMultiPolyline() for n in p]
        if len(cizgi) < 2:
            continue
        for nokta in (cizgi[0], cizgi[-1]):
            temas = QgsGeometry.fromPointXY(nokta).buffer(0.05, 4)
            if not any(j != i and g.boundingBox().intersects(temas.boundingBox()) and g.intersects(temas)
                       for j, g in enumerate(akslar)):
                uclar.append(QgsPointXY(nokta))
    return uclar


def _yerel_pencere_eski(akslar, degisen):
    from pln3113_nip.core.mpyy_road import _etki_yaricapi, hassas_kesisim, yari_genislik
    izler = {fid: (geom, geom.buffer(yari_genislik(p) + 1.0, 8), _etki_yaricapi(p)) for fid, geom, p in akslar}
    parcalar = []
    for fid, geom, yari, etki in degisen:
        kendisi = set(fid) if isinstance(fid, (set, frozenset, tuple)) else {fid}
        iz = geom.buffer(yari + 1.0, 8)
        parcalar.append(iz)
        kutu = iz.boundingBox()
        for diger_fid, (_g, diger_iz, diger_etki) in izler.items():
            if diger_fid in kendisi or not kutu.intersects(diger_iz.boundingBox()):
                continue
            for parca in hassas_kesisim(iz, diger_iz).asGeometryCollection():
                if parca.type() != QgsWkbTypes.GeometryType.PolygonGeometry or parca.area() < 0.5:
                    continue
                b = parca.boundingBox()
                yaricap = (b.width() ** 2 + b.height() ** 2) ** 0.5 / 2.0 + max(etki, diger_etki)
                parcalar.append(parca.centroid().buffer(yaricap, 32))
    return QgsGeometry.unaryUnion(parcalar) if parcalar else None


def _genislet_eski(pencere, ak, cozumler):
    from pln3113_nip.core.kavsak_cozumu import cozum_bolgesi, tam_erisim_bolgeleri
    from pln3113_nip.core.mpyy_road import _polygonal
    bolgeler = [b for b in (cozum_bolgesi(c, ak) for c in cozumler or []) if b is not None]
    bolgeler += tam_erisim_bolgeleri(ak)
    if bolgeler:
        alinan = set()
        for _tur in range(5):
            ek = [i for i, b in enumerate(bolgeler) if i not in alinan and b.intersects(pencere)]
            if not ek:
                break
            alinan.update(ek)
            pencere = _polygonal(QgsGeometry.unaryUnion([pencere] + [bolgeler[i] for i in ek])) or pencere
    return pencere


def test_eski_hesapla_ayni(tmpdir):
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core import mpyy_road as mr

    print("Dizinli hesaplar eski (bütün ağı tarayan) hesapla aynı")
    rnd = random.Random(5)
    akslar = []
    for _ in range(160):
        x, y = rnd.uniform(0, 400), rnd.uniform(0, 400)
        a = rnd.uniform(0, 2 * math.pi)
        b = rnd.uniform(5, 60)
        akslar.append(QgsGeometry.fromPolylineXY([QgsPointXY(x, y), QgsPointXY(x + b * math.cos(a), y + b * math.sin(a))]))
    for i in range(0, 60, 3):  # uç uca ve T bağlantılar
        p = akslar[i].asPolyline()[-1]
        akslar.append(QgsGeometry.fromPolylineXY([QgsPointXY(p), QgsPointXY(p.x() + 20, p.y() + 5)]))
    yeni, eski = mr.bos_uclar(akslar), _bos_uclar_eski(akslar)
    _ok("bos_uclar: dizinli sonuç eskiyle aynı (sıra dahil)", [(p.x(), p.y()) for p in yeni] == [(p.x(), p.y()) for p in eski]
        and len(eski) > 50, f"{len(yeni)} / {len(eski)}")

    enkesit = {"SolSeritSayisi": 2, "SagSeritSayisi": 2, "SeritGenisligi": 3.5, "RefujGenisligi": 2.5,
               "SolKaldirimGenisligi": 3.0, "SagKaldirimGenisligi": 3.0}
    _alan, cizgi, _ = _ag(tmpdir, "esdeger", 5, enkesit)
    k, eski_hal = _buk(cizgi)
    ag = mr.YolAgiAnligi(k[0])
    akslar = ag.akslar(0.0, 0.0, 3.0, {"hata": []})
    yeni_z = mr.zincir_uyeleri(akslar)
    degisen = []
    simdi = {fid: (g, p) for fid, g, p in akslar}
    for fid, (g0, y0) in eski_hal.items():
        degisen.append((fid, g0, y0, mr._etki_yaricapi(simdi[fid][1])))
        degisen.append((fid, simdi[fid][0], y0, mr._etki_yaricapi(simdi[fid][1])))
    degisen += mr._uyeligi_degisen_zincirler(akslar, eski_hal, 3.0, yeni_z=yeni_z)
    p_yeni, p_eski = mr._yerel_pencere(akslar, degisen), _yerel_pencere_eski(akslar, degisen)
    _ok("yerel pencere: yalnız yakın aksların izi hesaplanır, geometri eskiyle aynı",
        p_yeni is not None and p_yeni.asWkt(9) == p_eski.asWkt(9), f"{p_yeni.area():.1f} / {p_eski.area():.1f}")
    _ok("zincirler bir kez: _uyeligi_degisen_zincirler verilen yeni zincirlerle aynı sonucu verir",
        [(sorted(u), g.asWkt(6)) for u, g, _y, _e in mr._uyeligi_degisen_zincirler(akslar, eski_hal, 3.0)]
        == [(sorted(u), g.asWkt(6)) for u, g, _y, _e in mr._uyeligi_degisen_zincirler(akslar, eski_hal, 3.0, yeni_z)])
    ak = ag.dizin(0.0, 0.0, 3.0)
    # Pencereye en yakın düğüm; bölge yarıçapı, bölge pencerenin dışına taşana dek büyütülür (genişleme sınaması
    # anlamlı olsun). Eskiden ortadaki düğüm (dizin // 2) alınıyordu; düğüm sırası ızgarada pencereden uzak
    # bir düğüme denk gelince bölge pencereye değmiyor, genişleme olmuyor ve "alan büyür" koşulu düşüyordu.
    merkez = p_yeni.centroid().asPoint()
    dugum = min(kc.dugumler(ak), key=lambda n: n.sqrDist(merkez))
    cozumler = []
    for yaricap in (30.0, 60.0, 90.0, 120.0, 160.0, 220.0):
        cozumler = [kc.Cozum(dugum, kc.DONEL, {"bolge_r": yaricap})]
        bolge = kc.cozum_bolgesi(cozumler[0], ak)
        if bolge is not None and bolge.intersects(p_yeni) and not p_yeni.contains(bolge):
            break
    g_yeni = mr._bolgelerle_genislet(p_yeni, ak, cozumler)
    g_eski = _genislet_eski(p_eski, [(g, p) for g, p in ak], cozumler)
    _ok("pencerenin kavşak bölgeleriyle genişlemesi (yalnız yakın düğümler) eskiyle aynı",
        g_yeni.asWkt(9) == g_eski.asWkt(9) and g_yeni.area() > p_yeni.area(),
        f"{g_yeni.area():.1f} / {g_eski.area():.1f} (pencere {p_yeni.area():.1f})")


def test_denetim_kurmasi(tmpdir):
    from pln3113_nip.core import mpyy_road as mr

    print("Eşitlik denetimi: ada kenarsız kurulan geniş pencerenin platformu kenarlıyla aynı")
    enkesit = {"SolSeritSayisi": 2, "SagSeritSayisi": 2, "SeritGenisligi": 3.5, "RefujGenisligi": 2.5,
               "SolKaldirimGenisligi": 3.0, "SagKaldirimGenisligi": 3.0}
    _alan, cizgi, _ = _ag(tmpdir, "denetim", 5, enkesit)
    k, eski = _buk(cizgi)
    ag = mr.YolAgiAnligi(k[0])
    akslar = ag.akslar(0.0, 0.0, 3.0, {"hata": []})
    yeni_z = mr.zincir_uyeleri(akslar)
    simdi = {fid: (g, p) for fid, g, p in akslar}
    degisen = []
    for fid, (g0, y0) in eski.items():
        degisen += [(fid, g0, y0, mr._etki_yaricapi(simdi[fid][1])), (fid, simdi[fid][0], y0, mr._etki_yaricapi(simdi[fid][1]))]
    pencere = mr._yerel_pencere(akslar, degisen)
    pay = max(mr._etki_yaricapi(p) for _f, _g, p in akslar)
    seritler = [(f, g, p) for f, g, p, _u in yeni_z]
    cikmazlar = mr.bos_uclar([g for _f, g, _p in seritler])
    kirpma = pencere.buffer(2.0 * pay, 16)
    t = time.perf_counter()
    kenarli, kenar_k, _k1 = mr._pencere_kurulumu(seritler, kirpma, cikmazlar, k[1], k[2], {"yol": 0, "kavsak": 0, "hata": []})
    t_kenarli = time.perf_counter() - t
    t = time.perf_counter()
    kenarsiz, yok, _k2 = mr._pencere_kurulumu(seritler, kirpma, cikmazlar, k[1], k[2], {"yol": 0, "kavsak": 0, "hata": []},
                                               kenarsiz=True)
    t_kenarsiz = time.perf_counter() - t

    def ozet(katman):
        return [(f.id(), f[mr.NESNE_TIP_ALANI], f.geometry().asWkt(9)) for f in katman.getFeatures()]
    _ok("ada kenarsız kurma aynı platformu verir (fid, tür, geometri), kenar katmanı yok",
        ozet(kenarli) == ozet(kenarsiz) and yok is None and kenar_k.featureCount() > 0 and kenarli.featureCount() > 10,
        f"{kenarli.featureCount()} parça, {kenar_k.featureCount()} kenar; {t_kenarli:.2f} s -> {t_kenarsiz:.2f} s")


def test_dev_parca_birlestirme():
    from pln3113_nip.core import mpyy_road as mr

    print("Kavşakta birleştirme: ağ boyunca birleşmiş dev parça yalnız aday olan parçada kesiştirilir")
    katman = QgsVectorLayer("MultiPolygon?crs=EPSG:5253&field=DigerYolNesneTip:string(20)", "dev", "memory")
    halkalar = []
    for i in range(10):
        for j in range(10):
            x, y = i * 100.0, j * 100.0
            dis = QgsGeometry.fromWkt(f"POLYGON(({x} {y},{x + 80} {y},{x + 80} {y + 80},{x} {y + 80},{x} {y}))")
            ic = QgsGeometry.fromWkt(f"POLYGON(({x + 5} {y + 5},{x + 75} {y + 5},{x + 75} {y + 75},{x + 5} {y + 75},"
                                     f"{x + 5} {y + 5}))")
            halkalar.append(dis.difference(ic))
    dev = QgsGeometry.collectGeometry(halkalar)
    yeni = QgsGeometry.fromWkt("POLYGON((78 20,90 20,90 30,78 30,78 20))")  # tek halkaya değer
    nesneler = []
    for g in (dev, yeni):
        f = QgsFeature(katman.fields())
        g = QgsGeometry(g)
        g.convertToMultiType()
        f.setGeometry(g)
        f.setAttributes([mr.KALDIRIM])
        nesneler.append(f)
    katman.dataProvider().addFeatures(nesneler)
    katman.startEditing()
    sayac = [0]
    asil = mr.hassas_kesisim

    def say(a, b):
        sayac[0] += 1
        return asil(a, b)
    mr.hassas_kesisim = say
    try:
        bolge = QgsGeometry.fromRect(dev.boundingBox())
        silinen = mr._kavsakta_birlestir(katman, list(katman.getFeatures()), 0, bolge)
    finally:
        mr.hassas_kesisim = asil
    kalan = [f for f in katman.getFeatures()]
    _ok("100 halkalı dev kaldırım + 1 yeni parça: yalnız değdiği halkada kesişim, birleşip tek nesne",
        silinen == 1 and len(kalan) == 1 and sayac[0] <= 4, f"{sayac[0]} kesişim, {silinen} silinen")
    katman.rollBack()


def test_ayni_sonuc_daha_az_is(tmpdir):
    """Yerel kurmanın ikinci tur işleri: sonuç aynı, iş daha az."""
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.maptools.yol_agi_izleyici import _katmanlar

    print("Yerel kurma: geçici katmanda createFeature'sız nesne aynı; dev parça bir kez birleşir; adalar yalnız gerekeni")
    enkesit = {"SolSeritSayisi": 2, "SagSeritSayisi": 2, "SeritGenisligi": 3.5, "RefujGenisligi": 2.5,
               "SolKaldirimGenisligi": 3.0, "SagKaldirimGenisligi": 3.0}
    _alan, cizgi, _ = _ag(tmpdir, "ikinci_tur", 5, enkesit)
    k, eski = _buk(cizgi)
    ag = mr.YolAgiAnligi(k[0])
    akslar = ag.akslar(0.0, 0.0, 3.0, {"hata": []})
    simdi = {fid: (g, p) for fid, g, p in akslar}
    degisen = []
    for fid, (g0, y0) in eski.items():
        degisen += [(fid, g0, y0, mr._etki_yaricapi(simdi[fid][1])), (fid, simdi[fid][0], y0, mr._etki_yaricapi(simdi[fid][1]))]
    pencere = mr._yerel_pencere(akslar, degisen)
    pay = max(mr._etki_yaricapi(p) for _f, _g, p in akslar)
    seritler = [(f, g, p) for f, g, p, _u in mr.zincir_uyeleri(akslar)]
    cikmazlar = mr.bos_uclar([g for _f, g, _p in seritler])
    kirpma = pencere.buffer(2.0 * pay, 16)

    tek, _yok, _k = mr._pencere_kurulumu(seritler, kirpma, cikmazlar, k[1], k[2], {"yol": 0, "kavsak": 0, "hata": []},
                                         kenarsiz=True)

    # Geçici katmanın nesnesi createFeature'ınkiyle aynı (proje bağlamı kurulmadan).
    g = QgsGeometry.fromWkt("POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))")
    hizli = mr._new_feature(tek, g, {mr.NESNE_TIP_ALANI: mr.KALDIRIM})
    g_ = QgsGeometry(g)
    if QgsWkbTypes.isMultiType(tek.wkbType()):
        g_.convertToMultiType()
    asil = QgsVectorLayerUtils.createFeature(tek, g_, {tek.fields().indexOf(mr.NESNE_TIP_ALANI): mr.KALDIRIM})
    kenar_k = mr._gecici_katmanlar(k[1], k[2])[1]
    cizgi_g = QgsGeometry.fromWkt("LINESTRING(0 0, 10 0)")
    hizli_k = mr._new_feature(kenar_k, cizgi_g, {"AdaKenariCizgiTip": mr.ADA_KENARI_TIPI,
                                                 "CizgiKalinligi": mr.ADA_KENARI_KALINLIK})
    if QgsWkbTypes.isMultiType(kenar_k.wkbType()):
        cizgi_g.convertToMultiType()
    asil_k = QgsVectorLayerUtils.createFeature(kenar_k, cizgi_g, {0: mr.ADA_KENARI_TIPI, 1: mr.ADA_KENARI_KALINLIK})
    _ok("geçici kurma katmanında yeni nesne createFeature'ınkiyle aynı (nitelik, geometri, geçerlilik)",
        hizli.attributes() == asil.attributes() and hizli.geometry().asWkt() == asil.geometry().asWkt()
        and hizli.isValid() == asil.isValid() and hizli_k.attributes() == asil_k.attributes()
        and hizli_k.geometry().asWkt() == asil_k.geometry().asWkt(),
        f"{hizli.attributes()} {hizli_k.attributes()}")

    # Kavşakta birleştirme: üyeler grubun kendisiyse dev parça ikinci kez birleştirilmez.
    katman = QgsVectorLayer("MultiPolygon?crs=EPSG:5253&field=DigerYolNesneTip:string(20)", "dev2", "memory")
    halkalar = []
    for i in range(6):
        for j in range(6):
            x, y = i * 100.0, j * 100.0
            halkalar.append(QgsGeometry.fromWkt(f"POLYGON(({x} {y},{x + 80} {y},{x + 80} {y + 80},{x} {y + 80},{x} {y}),"
                                                f"({x + 5} {y + 5},{x + 75} {y + 5},{x + 75} {y + 75},{x + 5} {y + 75},"
                                                f"{x + 5} {y + 5}))"))
    dev, yeni = QgsGeometry.collectGeometry(halkalar), QgsGeometry.fromWkt("POLYGON((78 20,90 20,90 30,78 30,78 20))")
    beklenen = mr._catlaksiz(mr._polygonal(QgsGeometry.unaryUnion([dev, yeni])))
    nesneler = []
    for gg in (dev, yeni):
        f = QgsFeature(katman.fields())
        gg = QgsGeometry(gg)
        gg.convertToMultiType()
        f.setGeometry(gg)
        f.setAttributes([mr.KALDIRIM])
        nesneler.append(f)
    katman.dataProvider().addFeatures(nesneler)
    katman.startEditing()
    birlesim = [0]
    asil_b = QgsGeometry.unaryUnion

    def say(geometriler, *a):
        birlesim[0] += 1
        return asil_b(geometriler, *a)
    QgsGeometry.unaryUnion = say
    try:
        mr._kavsakta_birlestir(katman, list(katman.getFeatures()), 0, QgsGeometry.fromRect(dev.boundingBox()))
    finally:
        QgsGeometry.unaryUnion = asil_b
    kalan = list(katman.getFeatures())
    _ok("üyeleri grubun kendisi olan parçada dev parça bir kez birleşir, sonuç önceki hesapla aynı",
        birlesim[0] == 1 and len(kalan) == 1 and kalan[0].geometry().asWkt(9) == beklenen.asWkt(9),
        f"{birlesim[0]} birleşim")
    katman.rollBack()

    # adalari_olustur(ilgili=...): dikdörtgene değen adalar aynı (sıra ve şekil), uzak adaylar işlenmez.
    kk = _katmanlar()
    kutu = kk[1].extent()
    kutu.grow(10.0)
    ada = kutu.center()
    ilgili = QgsGeometry.fromPointXY(ada).buffer(20.0, 4).boundingBox()
    fark_sayisi = [0]
    asil_f = mr.hassas_fark

    def say_f(a, b):
        fark_sayisi[0] += 1
        return asil_f(a, b)
    mr.hassas_fark = say_f
    try:
        tum = mr.adalari_olustur(kk[2], kk[1], kk[5], kutu=kutu)["adalar"]
        n_tum, fark_sayisi[0] = fark_sayisi[0], 0
        suzgecli = mr.adalari_olustur(kk[2], kk[1], kk[5], kutu=kutu, ilgili=[ilgili])["adalar"]
        n_suz = fark_sayisi[0]
    finally:
        mr.hassas_fark = asil_f
    dik = QgsGeometry.fromRect(ilgili)
    a_ = [b.asWkt(9) for b in tum if b.intersects(dik)]
    b_ = [b.asWkt(9) for b in suzgecli if b.intersects(dik)]
    _ok("adalari_olustur(ilgili): dikdörtgene değen adalar aynı, uzak adaylar işlenmez",
        a_ == b_ and len(a_) >= 1 and n_suz < n_tum, f"{len(a_)} ada; ada işi {n_tum} -> {n_suz} fark")


def test_adalar_dizinli(tmpdir):
    from pln3113_nip.core import mpyy_road as mr

    print("adalari_olustur: yinelenen ada sınaması dizinle")
    _alan, _cizgi, _ = _ag(tmpdir, "adalar6", 6)
    from pln3113_nip.maptools.yol_agi_izleyici import _katmanlar
    k = _katmanlar()
    sayac = [0]
    asil = vars(QgsGeometry)["intersects"]

    def say(self, *a):
        sayac[0] += 1
        return asil.__get__(self, QgsGeometry)(*a)
    QgsGeometry.intersects = say
    try:
        sonuc = mr.adalari_olustur(k[2], k[1], k[5])
    finally:
        QgsGeometry.intersects = asil
    n = len(sonuc["adalar"]) + sonuc["mevcut"]
    _ok("25 adalı ağda ada başına birkaç sınama (her aday öncekilerin hepsiyle sınanmıyor)",
        n >= 25 and sayac[0] <= 6 * n, f"{n} ada, {sayac[0]} intersects çağrısı (öncekilerin hepsiyle: {n * (n - 1) // 2})")


# ---------------------------------------------------------------------------
# Canlı izleyici
# ---------------------------------------------------------------------------
def _bekle(kosul, en_cok=30.0):
    t = time.perf_counter()
    while time.perf_counter() - t < en_cok:
        QgsApplication.processEvents()
        if kosul():
            return True
        time.sleep(0.01)
    return False


def test_izleyici_onbellek(tmpdir):
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, _line, _orta_dikey
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici

    print("Canlı izleyici: önbellek yalnız değişen fid'leri okur, baştan okumayla hep aynı")
    alan, cizgi, _ = _ag(tmpdir, "onbellek", 4)
    izleyici = YolAgiIzleyici(gecikme_ms=100)
    gelen, hatalar = [], []
    izleyici.guncellendi.connect(gelen.append)
    izleyici.hata.connect(hatalar.append)
    izleyici.etkin(True)
    istekler = []
    asil = izleyici._yollar

    def yollar(istek):
        istekler.append(istek.filterType())
        return asil(istek)
    izleyici._yollar = yollar

    def ayni():
        tam = dict(asil(QgsFeatureRequest()))
        ob = izleyici._onbellek
        return set(tam) == set(ob) and all(tam[f][0].equals(ob[f][0]) and abs(tam[f][1] - ob[f][1]) < 1e-9 for f in tam)

    def kurma_bekle(n):
        return _bekle(lambda: len(gelen) + len(hatalar) >= n and not izleyici._kuruluyor
                      and not izleyici._zamanlayici.isActive())

    adimlar = []
    hedef, c, y1, y2 = _orta_dikey(cizgi)
    cizgi.startEditing()
    cizgi.beginEditCommand("düğüm taşı")
    cizgi.changeGeometry(hedef.id(), _line([(c, y1), (c + 12, 50 + 1.5 * ARALIK), (c, y2)]))
    cizgi.endEditCommand()
    kurma_bekle(1)
    adimlar.append(("düğüm taşıma ve yerel kurma", ayni()))
    yeni = QgsVectorLayerUtils.createFeature(cizgi, _line([(50 + 0.5 * ARALIK, -50), (50 + 0.5 * ARALIK, 2 * ARALIK + 100)]),
                                             {cizgi.fields().indexOf("fonksiyon"): "İKİNCİ DERECE YOL"})
    cizgi.addFeature(yeni)
    kurma_bekle(2)
    adimlar.append(("QGIS aracıyla eklenen aks", ayni()))
    cizgi.commitChanges()
    izleyici._yollari_say()
    adimlar.append(("kayıt (geçici fid'ler kalıcı oldu)", ayni() and all(f >= 0 for f in izleyici._onbellek)))
    cizgi.startEditing()
    silinecek = next(f.id() for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"
                     and abs(f.geometry().boundingBox().xMinimum() - hedef.geometry().boundingBox().xMinimum()) > 1)
    cizgi.beginEditCommand("sil")
    cizgi.deleteFeature(silinecek)
    cizgi.endEditCommand()
    kurma_bekle(3)
    adimlar.append(("aks silme", ayni()))
    cizgi.beginEditCommand("enkesit")
    cizgi.changeAttributeValue(hedef.id(), cizgi.fields().indexOf("SagKaldirimGenisligi"), 4.0)
    cizgi.endEditCommand()
    kurma_bekle(4)
    adimlar.append(("enkesit değişimi", ayni()))
    cizgi.undoStack().undo()
    _bekle(lambda: not izleyici._kuruluyor and not izleyici._zamanlayici.isActive(), 5.0)
    izleyici._yollari_say()
    adimlar.append(("geri alma", ayni()))
    cizgi.rollBack()
    alan.rollBack()
    _bekle(lambda: not izleyici._kuruluyor and not izleyici._zamanlayici.isActive(), 5.0)
    izleyici._yollari_say()
    adimlar.append(("vazgeçme (düzenleme bırakıldı)", ayni()))
    tam_okuma = sum(1 for t in istekler if t != QgsFeatureRequest.FilterType.FilterFids)
    tam_kurma = sum(1 for s in gelen if not s.get("yerel"))
    cizgi.reload()
    QgsApplication.processEvents()
    adimlar.append(("katman yeniden yüklendi", ayni()))
    for ad, sonuc in adimlar:
        _ok(f"önbellek baştan okumayla aynı: {ad}", sonuc)
    _ok("eşitlemeler yalnız değişen fid'leri okur (baştan okuma yalnız bağlanınca ve tam kurmadan sonra)",
        tam_okuma <= 1 + tam_kurma and len(istekler) > tam_okuma and not hatalar,
        f"{tam_okuma} baştan okuma ({tam_kurma} tam kurma), {len(istekler)} okuma {hatalar}")
    izleyici.etkin(False)


def test_kayit_yeniden_kurmaz(tmpdir):
    from qgis.gui import QgsMapCanvas
    from pln3113_nip.core import mpyy_road as m
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _Bar, _line

    print("Canlı izleyici: yol aracının ve kendi kurduğu aksların kaydı yeniden kurma başlatmaz")
    alan, cizgi, _ = _ag(tmpdir, "kayit", 4)
    izleyici = YolAgiIzleyici(gecikme_ms=100)
    gelen = []
    izleyici.guncellendi.connect(lambda s: gelen.append("yerel" if s.get("yerel") else "tam"))
    izleyici.hata.connect(lambda h: gelen.append("hata " + h))
    izleyici.etkin(True)

    def bekle(sn):
        t = time.perf_counter()
        while time.perf_counter() - t < sn:
            QgsApplication.processEvents()
            time.sleep(0.01)

    class _Iface:
        def __init__(self):
            self.c = QgsMapCanvas()
            self.c.setDestinationCrs(cizgi.crs())

        def mapCanvas(self):
            return self.c

        def messageBar(self):
            return _Bar()
    arac = MpyyYolCizimAraci(_Iface(), m.YolProfili())
    arac.activate()
    arac.noktalar = [QgsPointXY(X0 + 125, Y0 + 50), QgsPointXY(X0 + 125, Y0 + 200)]
    arac._bitir()
    bekle(2.0)
    arac.deactivate()
    _ok("Yol Çiz çizgisi: araç çevresini kendisi kurar, kaydından sonra izleyici yeniden kurmaz", gelen == [], str(gelen))
    gelen.clear()
    cizgi.startEditing()
    cizgi.addFeature(QgsVectorLayerUtils.createFeature(
        cizgi, _line([(-50, 50 + 2.5 * ARALIK), (3 * ARALIK + 100, 50 + 2.5 * ARALIK)]),
        {cizgi.fields().indexOf("fonksiyon"): "İKİNCİ DERECE YOL"}))
    bekle(3.0)
    gecici = sum(1 for f in cizgi.getFeatures() if f.id() < 0 and f["mpyy_tur"] == "Yolorta")
    ilk = list(gelen)
    gelen.clear()
    cizgi.commitChanges()
    if alan.isEditable():
        alan.commitChanges()
    bekle(2.0)
    _ok("QGIS aracıyla eklenen aks bir kez kurulur; kurulan parçalar kaydedilince ikinci kurma yok",
        len(ilk) == 1 and gecici > 1 and gelen == [], f"{ilk} {gecici} geçici parça, kayıttan sonra {gelen}")
    gelen.clear()
    cizgi.startEditing()
    yeni = QgsVectorLayerUtils.createFeature(cizgi, _line([(50 + 1.5 * ARALIK, -50), (50 + 1.5 * ARALIK, 3 * ARALIK + 100)]),
                                             {cizgi.fields().indexOf("fonksiyon"): "İKİNCİ DERECE YOL"})
    cizgi.addFeature(yeni)
    cizgi.commitChanges()  # izleyici kurmadan kaydedildi: düzenleme kaybolmaz
    bekle(4.0)
    nokta = QgsGeometry.fromPointXY(QgsPointXY(X0 + 50 + 1.5 * ARALIK + 2, Y0 + 50 + 0.5 * ARALIK))
    platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    _ok("kurulmadan kaydedilen aks yine kurulur (bekleyen düzenleme kayıtta kaybolmaz)",
        len(gelen) == 1 and platform.contains(nokta), str(gelen))
    izleyici.etkin(False)


def test_uyarlanir_gecikme():
    from pln3113_nip.maptools import yol_agi_izleyici as yi

    print("Canlı izleyici: yavaş kurmadan sonra gecikme uzar, hızlı kurmada kısa kalır")
    izleyici = yi.YolAgiIzleyici(gecikme_ms=100)
    izleyici._acik = True
    asil = yi.yol_agini_guncelle
    sure = [0.0]

    def sahte(eski=None, **_k):
        time.sleep(sure[0])
        return {"yerel": True, "hata": []}
    yi.yol_agini_guncelle = sahte
    try:
        sure[0] = yi.YAVAS_KURMA_MS / 1000.0 + 0.1
        izleyici._degisen = {1: (QgsGeometry(), 0.0)}
        izleyici._calistir()
        uzun = izleyici._zamanlayici.interval()
        sure[0] = 0.0
        izleyici._degisen = {1: (QgsGeometry(), 0.0)}
        izleyici._calistir()
        kisa = izleyici._zamanlayici.interval()
    finally:
        yi.yol_agini_guncelle = asil
    _ok("yavaş kurmadan sonra son düzenlemeden 3 s sonra kurulur, hızlı kurmadan sonra kendi gecikmesi (0,1 s)",
        uzun == yi.GECIKME_EN_COK_MS and kisa == 100, f"{uzun} ms, {kisa} ms")


def test_islem_icinde_kurmaz(tmpdir):
    """Bekleyen izleyici düzenlemesi + ilerleme pencereli uzun işlem (Yol ağını kur, kavşak çözümü).

    İlerleme penceresi olay döngüsünü döndürür; izleyicinin zamanlayıcısı işlemin ortasında dolunca ağ işlemin
    içinde, onun geri alma etiketiyle ikinci kez kuruluyordu: işlemin okuduğu ağ eskiyor (platform tam kurmadan
    farklı), bir Ctrl+Z öğrencinin düzenlemesini de geri alıyordu."""
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.maptools import yol_agi_izleyici as yi
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _anlik, _line, _orta_dikey

    print("Canlı izleyici: uzun işlem sürerken kurmaz; bekleyen düzenleme işlemden önce kendi adımında kurulur")
    for islem in ("onar", "cozum"):
        alan, cizgi, _ = _ag(tmpdir, f"icice_{islem}", 4)
        izleyici = yi.YolAgiIzleyici(gecikme_ms=100)
        gelen = []
        izleyici.guncellendi.connect(gelen.append)
        izleyici.hata.connect(lambda h, gelen=gelen: gelen.append({"hata": h}))
        izleyici.etkin(True)
        derinlik, en_derin = [0], [0]
        asil = yi.yol_agini_guncelle

        def sarmal(*a, _asil=asil, **k):
            derinlik[0] += 1
            en_derin[0] = max(en_derin[0], derinlik[0])
            try:
                return _asil(*a, **k)
            finally:
                derinlik[0] -= 1

        def bos():
            return not izleyici._kuruluyor and not izleyici._zamanlayici.isActive()
        yi.yol_agini_guncelle = sarmal
        try:
            hedef, c, y1, y2 = _orta_dikey(cizgi, 1.5)
            buk = _line([(c, y1), (c + 15, (y1 + y2) / 2), (c, y2)])
            cizgi.startEditing()
            cizgi.beginEditCommand("Düğüm taşı")
            cizgi.changeGeometry(hedef.id(), buk)
            cizgi.endEditCommand()
            # Yavaş kurmadan sonraki gecikmenin içinde işlem başlar; zamanlayıcı işlemin ilk olay döngüsünde dolardı.
            izleyici._zamanlayici.setInterval(20)
            bekliyor = bool(izleyici._degisen) and izleyici._zamanlayici.isActive()
            time.sleep(0.05)
            with yi.IlerlemePenceresi("İşlem", None):
                if islem == "onar":
                    with yi.tek_islem():
                        yi.yol_agini_guncelle()
                else:  # bükülen yolun kavşaklarına komşu olmayan bir düğümde dönel kavşak
                    kc.cozum_ata(kc.DONEL, QgsPointXY(X0 + 50 + 3 * ARALIK, Y0 + 50 + 3 * ARALIK),
                                 dict(kc.DONEL_VARSAYILAN))
            _bekle(bos, 20.0)
        finally:
            yi.yol_agini_guncelle = asil
        hatalar = [s["hata"] for s in gelen if "hata" in s and isinstance(s["hata"], str)]
        _ok(f"{islem}: bekleyen düzenleme işlemden önce kurulur, işlemin içinde iç içe kurma yok",
            bekliyor and en_derin[0] == 1 and len(gelen) == 1 and not hatalar,
            f"en derin {en_derin[0]}, izleyici kurması {len(gelen)} {hatalar}")
        if islem == "onar":
            once = _anlik(alan, cizgi)[0]
            izleyici.etkin(False)
            with yi.izleme_disi():
                yi.yol_agini_guncelle()
            sonra = _anlik(alan, cizgi)[0]
            fark = {t: round(once[t].symDifference(sonra[t]).area(), 3) for t in set(once) & set(sonra)}
            _ok("onar: işlemden sonra platform temiz tam kurmayla aynı",
                set(once) == set(sonra) and all(v < 0.01 for v in fark.values()), str(fark))
        else:
            cizgi.undoStack().undo()  # bir Ctrl+Z: yalnız kavşak çözümü (zincir bütün katmanlarda)
            _bekle(bos, 20.0)
            aks = next(cizgi.getFeatures(QgsFeatureRequest(hedef.id())), None)
            cozum_k = kc.cozum_katmani()
            _ok("cozum: bir Ctrl+Z yalnız çözümü geri alır, öğrencinin düzenlemesi kalır",
                aks is not None and aks.geometry().equals(buk) and cozum_k is not None and cozum_k.featureCount() == 0,
                f"aks {'yok' if aks is None else aks.geometry().asWkt(1)[:60]}, "
                f"çözüm {cozum_k.featureCount() if cozum_k is not None else None}")
            izleyici.etkin(False)
        if cizgi.isEditable():
            cizgi.commitChanges()
        if alan.isEditable():
            alan.commitChanges()

    # Zamanlayıcı bir işlemin içinde dolarsa izleyici kurmaz, düzenleme kaybolmaz; işlem bitince kurar.
    alan, cizgi, _ = _ag(tmpdir, "icice_erte", 4)
    izleyici = yi.YolAgiIzleyici(gecikme_ms=20)
    gelen = []
    izleyici.guncellendi.connect(gelen.append)
    izleyici.etkin(True)
    hedef, c, y1, y2 = _orta_dikey(cizgi, 1.5)
    cizgi.startEditing()
    with mr.geri_alma_etiketi():
        cizgi.changeGeometry(hedef.id(), _line([(c, y1), (c - 12, (y1 + y2) / 2), (c, y2)]))
        _bekle(lambda: False, 0.3)  # olay döngüsü döner: zamanlayıcı dolar
        ertelendi = not gelen and bool(izleyici._degisen) and izleyici._zamanlayici.isActive()
    _bekle(lambda: bool(gelen) and not izleyici._kuruluyor, 20.0)
    _ok("işlem sürerken dolan zamanlayıcı kurmayı işlemden sonraya erteler, düzenleme kurulur",
        ertelendi and len(gelen) == 1 and gelen[0].get("yerel"), f"ertelendi {ertelendi}, {len(gelen)} kurma")
    izleyici.etkin(False)
    cizgi.commitChanges()
    if alan.isEditable():
        alan.commitChanges()


def _yolorta_nesnesi(enkesit: dict):
    """Enkesit alanlarıyla bellekte bir Yolorta nesnesi (eski hal için)."""
    from pln3113_nip.core import mpyy_road as mr
    alanlar = "&".join(f"field={a}:{'string' if a in ('YolTip', 'DonusCebiTipi') else 'double'}"
                       for a in mr.ENKESIT_ALANLARI)
    katman = QgsVectorLayer(f"LineString?crs=EPSG:5253&{alanlar}", "eski", "memory")
    f = QgsFeature(katman.fields())
    for ad, v in enkesit.items():
        f[ad] = v
    return f


def test_eski_enkesit(tmpdir):
    """Madde 2: canlı izleyici aksın eski enkesitini (nesnesini) de verir. Eski ağ eski enkesitle kesin kurulur
    (belirsiz düğüm kuralı yok); eski hal eski enkesitin erişimiyle pencereye girer."""
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.maptools import yol_agi_izleyici as yi
    from pln3113_nip.tests.test_yol_agi_qgis import _orta_dikey

    print("Yerel kurma: aksın eski enkesiti bilinir (izleyici nesneyi verir); eski ağ ve eski erişim kesin")
    tali = {"YolTip": "2DereceYol", "SolSeritSayisi": 1, "SagSeritSayisi": 1, "SeritGenisligi": 3.5,
            "RefujGenisligi": 0.0, "SolKaldirimGenisligi": 2.5, "SagKaldirimGenisligi": 2.5, "KoseYaricapi": 3.0}
    p = mr.profil_alanlardan(_yolorta_nesnesi(tali))
    g_eski, y_eski, p_eski = mr._eski_hal((QgsGeometry(), mr.yari_genislik(p), _yolorta_nesnesi(tali)))
    _g, _y, p_yok = mr._eski_hal((QgsGeometry(), mr.yari_genislik(p)))
    _ok("eski hal: nesne verilirse eski profil ondan, verilmezse bilinmiyor",
        p_eski == p and y_eski == mr.yari_genislik(p) and p_yok is None)

    # Düz devam zinciri a-b-c ve b'nin bir ucundan geçen dik yol d. b'nin kaldırımı genişler: a-b-c zinciri bölünür.
    a = QgsGeometry.fromPolylineXY([QgsPointXY(0, 0), QgsPointXY(100, 0)])
    b = QgsGeometry.fromPolylineXY([QgsPointXY(100, 0), QgsPointXY(200, 0)])
    c = QgsGeometry.fromPolylineXY([QgsPointXY(200, 0), QgsPointXY(300, 0)])
    d = QgsGeometry.fromPolylineXY([QgsPointXY(100, -100), QgsPointXY(100, 0)])
    e = QgsGeometry.fromPolylineXY([QgsPointXY(100, 0), QgsPointXY(100, 100)])
    genis = dict(tali, SagKaldirimGenisligi=3.5)
    p_genis = mr.profil_alanlardan(_yolorta_nesnesi(genis))
    akslar = [(1, a, p), (2, b, p_genis), (3, c, p), (4, d, p), (5, e, p)]
    belirsiz = {frozenset(u) for u, *_r in mr._uyeligi_degisen_zincirler(akslar, {2: (b, mr.yari_genislik(p))}, 3.0)}
    kesin = {frozenset(u) for u, *_r in mr._uyeligi_degisen_zincirler(
        akslar, {2: (b, mr.yari_genislik(p), _yolorta_nesnesi(tali))}, 3.0)}
    _ok("eski enkesit biliniyorsa yalnız eşleşmesi gerçekten değişen zincirler (b'nin ucundan geçen d-e girmez)",
        kesin == {frozenset({1, 2, 3}), frozenset({1}), frozenset({2}), frozenset({3})}
        and frozenset({4, 5}) in belirsiz, f"kesin {sorted(map(sorted, kesin))}, belirsiz {sorted(map(sorted, belirsiz))}")
    yari_ayni = dict(tali, KoseYaricapi=12.0)
    akslar_r = [(1, a, p), (2, b, mr.profil_alanlardan(_yolorta_nesnesi(yari_ayni))), (3, c, p), (4, d, p), (5, e, p)]
    eski_r = {2: (b, mr.yari_genislik(p), _yolorta_nesnesi(tali))}
    kesin_r = {frozenset(u) for u, *_r in mr._uyeligi_degisen_zincirler(akslar_r, eski_r, 3.0)}
    once_r = {frozenset(u) for u, *_r in mr._uyeligi_degisen_zincirler(akslar_r, {2: eski_r[2][:2]}, 3.0)}
    _ok("yarı genişliği değişmeyen enkesit değişikliği (köşe yarıçapı) de üyeliği değiştirir; eski nesneyle görülür",
        frozenset({1, 2, 3}) in kesin_r and not once_r, f"kesin {sorted(map(sorted, kesin_r))}, nesnesiz {once_r}")

    # Canlı izleyici: kaldırım genişlerken yerel kurmaya aksın eski nesnesi gider; köşe yarıçapı küçülünce eski hal
    # eski enkesitin erişimiyle pencereye girer.
    _alan, cizgi, _ = _ag(tmpdir, "eski_enkesit", 4, {"KoseYaricapi": 12.0})
    hedef, _c, _y1, _y2 = _orta_dikey(cizgi, 1.5)
    izleyici = yi.YolAgiIzleyici(gecikme_ms=50)
    gelen, eskiler, girisler = [], [], []
    izleyici.guncellendi.connect(gelen.append)
    asil, asil_yp = yi.yol_agini_guncelle, mr._yerel_pencere

    def sarmal(*a_, **k_):
        eskiler.append(k_.get("eski"))
        return asil(*a_, **k_)

    def yp(akslar_, degisen_):
        girisler.append(list(degisen_))
        return asil_yp(akslar_, degisen_)
    yi.yol_agini_guncelle, mr._yerel_pencere = sarmal, yp
    izleyici.etkin(True)
    try:
        cizgi.startEditing()
        cizgi.changeAttributeValue(hedef.id(), cizgi.fields().indexOf("KoseYaricapi"), 3.0)
        _bekle(lambda: bool(gelen) and not izleyici._kuruluyor, 30.0)
    finally:
        yi.yol_agini_guncelle, mr._yerel_pencere = asil, asil_yp
        izleyici.etkin(False)
    v = (eskiler[0] or {}).get(hedef.id()) if eskiler else None
    eski_r = float(v[2]["KoseYaricapi"]) if v is not None and len(v) > 2 else None
    p_once = mr.profil_alanlardan(v[2]) if eski_r is not None else None
    etkiler = [e_ for f_, _g_, _y_, e_ in (girisler[0] if girisler else []) if f_ == hedef.id()]
    _ok("izleyici yerel kurmaya aksın eski nesnesini verir; eski hal eski enkesitin (R = 12 m) erişimiyle girer",
        eski_r == 12.0 and len(etkiler) == 2 and max(etkiler) == mr._etki_yaricapi(p_once) > min(etkiler)
        and len(gelen) == 1, f"eski R {eski_r}, erişim {[round(x, 1) for x in etkiler]}, "
        f"yerel {gelen[0].get('yerel') if gelen else None}")
    cizgi.commitChanges()
    if _alan.isEditable():
        _alan.commitChanges()


def _bellek_platformu(parcalar):
    """[(tür, WKT)] -> geçici kurma katmanı gibi bellek platformu."""
    from pln3113_nip.core import mpyy_road as mr
    katman = mr._gecici_platform(QgsWkbTypes.Type.MultiPolygon, QgsProject.instance().crs())
    katman.startEditing()
    for tur, wkt in parcalar:
        katman.addFeature(mr._new_feature(katman, QgsGeometry.fromWkt(wkt), {mr.NESNE_TIP_ALANI: tur}))
    katman.commitChanges()
    return katman


def _cakisma(katman) -> float:
    """Bellek platformunda farklı türlerin ortak alanı (m²)."""
    from pln3113_nip.core import mpyy_road as mr
    turler = {}
    for f in katman.getFeatures():
        turler.setdefault(f[mr.NESNE_TIP_ALANI], []).append(f.geometry())
    birlesik = {t: QgsGeometry.unaryUnion(v) for t, v in turler.items()}
    adlar = sorted(birlesik)
    return sum(birlesik[x].intersection(birlesik[y]).area() for i, x in enumerate(adlar) for y in adlar[i + 1:])


def test_tur_kaymasi(tmpdir):
    """Madde 3: iki kurma pencerede yalnız küçük parçaların türünde ayrılıyorsa pencerenin kurması kabul edilir,
    parçalar geniş kurmanın türünü alır, türler çakışmaz; tetiklenince QGIS günlüğüne yazılır."""
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.tests.test_yol_agi_qgis import _anlik

    print("Yerel kurma denetimi: yalnız tür kayması kabul edilir, parçalar geniş kurmanın türünü alır, çakışma yok")
    pencere = QgsGeometry.fromWkt("POLYGON((0 0,100 0,100 100,0 100,0 0))")
    tasit = "POLYGON((0 40,100 40,100 60,0 60,0 40))"
    kaldirim = "POLYGON((0 60,100 60,100 64,0 64,0 60))"
    # W2: kaldırımın 1 x 0,4 m'lik ucu taşıt yolunda da var (çakışan türler), W1'de yalnız kaldırım.
    sliver = "POLYGON((50 60,51 60,51 60.4,50 60.4,50 60))"
    w1 = _bellek_platformu([(mr.TASIT_YOLU, tasit), (mr.KALDIRIM, kaldirim)])
    w2 = _bellek_platformu([(mr.TASIT_YOLU, tasit), (mr.TASIT_YOLU, sliver), (mr.KALDIRIM, kaldirim)])
    kayma = mr._tur_kaymasi(w1, w2, pencere)
    if kayma:
        mr._tur_kaymasini_duzelt(w1, kayma)
    turler = mr._pencere_turleri(w1, pencere)
    _ok("tür kayması bulunur, parça geniş kurmanın yol içi türünü alır, türler çakışmaz, türsüz platform aynı",
        kayma is not None and len(kayma) == 1 and set(kayma[0][1]) == {mr.TASIT_YOLU} and _cakisma(w1) < 1e-6
        and abs(turler[mr.TASIT_YOLU].area() - 2000.4) < 1e-6 and abs(turler[mr.KALDIRIM].area() - 399.6) < 1e-6,
        f"{[(round(p.area(), 3), sorted(t)) for p, t in kayma or []]}, çakışma {_cakisma(w1):.6f}")
    buyuk = "POLYGON((50 60,52 60,52 60.6,50 60.6,50 60))"  # 1,2 m²: tür kayması sayılmaz
    w1b = _bellek_platformu([(mr.TASIT_YOLU, tasit), (mr.KALDIRIM, kaldirim)])
    w2b = _bellek_platformu([(mr.TASIT_YOLU, tasit), (mr.TASIT_YOLU, buyuk), (mr.KALDIRIM, kaldirim)])
    w2c = _bellek_platformu([(mr.TASIT_YOLU, tasit), (mr.KALDIRIM, kaldirim),
                             (mr.KALDIRIM, "POLYGON((0 64,1 64,1 64.5,0 64.5,0 64))")])  # türsüz platform farklı
    _ok("1 m²'den büyük parça ya da türsüz platform farkı tür kayması sayılmaz (tam kurma)",
        mr._tur_kaymasi(w1b, w2b, pencere) is None and mr._tur_kaymasi(w1b, w2c, pencere) is None)

    # Yerel kurmanın içinde: geniş kurmaya küçük bir tür kayması verilir; yerel kurma bütün ağı kurmaz, günlüğe yazar.
    from qgis.core import QgsMessageLog
    alan, cizgi, _ = _ag(tmpdir, "tur_kaymasi", 4)
    k, eski = _buk(cizgi)
    asil = mr._pencere_kurulumu
    gunluk = []

    def kurulum(seritler, kirpma, cikmazlar, diger, ada_kenari, sayac, kenarsiz=False):
        d, kk, kirpik = asil(seritler, kirpma, cikmazlar, diger, ada_kenari, sayac, kenarsiz)
        if kenarsiz:  # geniş kurma: pencerenin içinde bir kaldırım parçasının 0,5 m²'si taşıt yoluna da yazılır
            f = next(f for f in d.getFeatures() if f[mr.NESNE_TIP_ALANI] == mr.KALDIRIM
                     and f.geometry().intersects(pencere_[-1]))
            n = mr._polygonal(f.geometry().intersection(pencere_[-1])).pointOnSurface().asPoint()
            kare = QgsGeometry.fromPointXY(n).buffer(0.4, 1)
            parca = mr._polygonal(kare.intersection(f.geometry()))
            d.startEditing()
            d.addFeature(mr._new_feature(d, parca, {mr.NESNE_TIP_ALANI: mr.TASIT_YOLU}))
            d.commitChanges()
        return d, kk, kirpik
    pencere_ = []
    asil_bg = mr._bolgelerle_genislet

    def bg(p, ak, cozumler):
        out = asil_bg(p, ak, cozumler)
        pencere_.append(out)
        return out
    # Günlük iletisi yakalanır, asıl günlüğe de gider. (messageReceived sinyalinin Qt 6'da varsayılan aşırı yüklemesi
    # ileti metnini taşımıyor; doğrudan logMessage yakalanır.)
    asil_log = vars(QgsMessageLog)["logMessage"]

    def log(mesaj, etiket="", *a_, **k_):
        if etiket == "PLN3113 NİP":
            gunluk.append(mesaj)
        asil_log.__get__(None, QgsMessageLog)(mesaj, etiket, *a_, **k_)
    QgsMessageLog.logMessage = staticmethod(log)
    asil_duzelt = mr._tur_kaymasini_duzelt
    mr._pencere_kurulumu, mr._bolgelerle_genislet = kurulum, bg
    try:
        s = mr.yol_agini_yerel_kur(k[0], k[1], k[2], eski, k[3], k[4], k[5])
        gunluk_1 = [g for g in gunluk if "tür kayması" in g]
        tur, _kenar, _ada = _anlik(alan, cizgi)
        # Düzeltme işe yaramazsa (burada hiç düzeltmez) yeniden denetim farkı bulur: bütün ağ kurulur.
        mr._tur_kaymasini_duzelt = lambda katman, parcalar: None
        k2, eski2 = _buk(cizgi, 0.5)
        s2 = mr.yol_agini_yerel_kur(k2[0], k2[1], k2[2], eski2, k2[3], k2[4], k2[5])
    finally:
        mr._pencere_kurulumu, mr._bolgelerle_genislet = asil, asil_bg
        mr._tur_kaymasini_duzelt = asil_duzelt
        QgsMessageLog.logMessage = asil_log
    kayma_2 = [g for g in gunluk if "tür kayması" in g][len(gunluk_1):]
    cakisma = sum(tur[x].intersection(tur[y]).area() for i, x in enumerate(sorted(tur)) for y in sorted(tur)[i + 1:])
    _ok("yerel kurmada tür kayması: düzeltilen kurma yeniden denetlenir, bütün ağ kurulmaz, denetim farkı düzeltmeden "
        "sonraki, günlükte iki fark da var, platformda çakışma yok",
        s.get("yerel") and s.get("tur_kaymasi", 0) >= 1 and s.get("yerel_denetim_farki", 1) <= mr.YEREL_DENETIM_TOL
        and len(gunluk_1) == 1 and "düzeltmeden sonra fark" in gunluk_1[0]
        and "yerel kuruldu" in gunluk_1[0] and cakisma < 0.01,
        f"yerel {s.get('yerel')}, kayma {s.get('tur_kaymasi')} ({s.get('tur_kaymasi_alani')} m²), "
        f"denetim farkı {s.get('yerel_denetim_farki')}, günlük {gunluk_1}, çakışma {cakisma:.4f}")
    _ok("düzeltmeden sonra fark kalırsa bütün ağ kurulur, denetim farkı düzeltmeden sonraki",
        s2.get("yerel") is False and s2.get("yerel_denetim_farki", 0) > mr.YEREL_DENETIM_TOL
        and len(kayma_2) == 1 and "bütün ağ kuruldu" in kayma_2[0],
        f"yerel {s2.get('yerel')}, denetim farkı {s2.get('yerel_denetim_farki')}, günlük {kayma_2}")


def _tursuz_alan(katman, pencere) -> float:
    from pln3113_nip.core import mpyy_road as mr
    turler = mr._pencere_turleri(katman, pencere)
    return QgsGeometry.unaryUnion(list(turler.values())).area() if turler else 0.0


def _kutu(x0, y0, x1, y1):
    return f"POLYGON(({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))"


def test_tur_kaymasi_denetimi(tmpdir):
    """Tur 5 madde 2 (inceleme): tür kayan parçanın her yeri geniş kurmadaki türünü alır (üç türe bölünmüş, yarı
    yarıya iki türlü parça); iki kurmanın da örttüğü alan silinmez, geniş kurmanın örtmediği yer pencerenin türünde
    kalır; düzeltilen kurma geniş kurmayla yeniden karşılaştırılır. Parça sayısı ve toplam alan sınırlı (40 x 0,9 m²
    tam kurma). İncelemenin fid 1 vakası (150 ha) gerçek geometrisiyle."""
    from qgis.core import QgsCoordinateReferenceSystem
    from pln3113_nip.core import mpyy_road as mr

    print("Yerel kurma denetimi: tür kayması düzeltmesi örtülen alanı silmez, düzeltilen kurma yeniden denetlenir")
    t_, r_, k_ = mr.TASIT_YOLU, mr.REFUJ, mr.KALDIRIM
    pencere = QgsGeometry.fromWkt(_kutu(0, 0, 100, 100))
    taban = [(t_, _kutu(0, 40, 100, 60)), (k_, _kutu(0, 60, 100, 64)), (k_, _kutu(0, 36, 100, 40))]

    def dene(ad, w1, w2, pencere_=pencere):
        once = mr._pencere_farki(w1, w2, pencere_)
        tum_once, cakisma_once = _tursuz_alan(w1, pencere_), _cakisma(w1)
        kayma = mr._tur_kaymasi(w1, w2, pencere_)
        if kayma is None:
            return {"ad": ad, "once": once, "kayma": None}
        mr._tur_kaymasini_duzelt(w1, kayma)
        return {"ad": ad, "once": once, "kayma": kayma, "sonra": mr._pencere_farki(w1, w2, pencere_, tek_tur=True),
                "ham": mr._pencere_farki(w1, w2, pencere_), "tum_once": tum_once,
                "tum_sonra": _tursuz_alan(w1, pencere_), "tum_w2": _tursuz_alan(w2, pencere_), "cakisma": _cakisma(w1),
                "cakisma_once": cakisma_once}

    def kabul(v, sonra_en_cok=1e-6):
        # Düzeltme çakışma bırakmaz (pencerenin kurmasında önceden olan çakışma kalır). 1 cm²: 1 µm ızgaranın 70 m'lik
        # ince şerit boyunca bıraktığı gürültü (fid 1: 0,00002 m²).
        return (v["kayma"] is not None and v["sonra"] <= sonra_en_cok and v["tum_sonra"] >= v["tum_once"] - 1e-6
                and v["cakisma"] <= v["cakisma_once"] + 1e-4)

    def ozet(v):
        if v["kayma"] is None:
            return f"önce {v['once']:.3f}, kabul yok"
        return (f"önce {v['once']:.3f}, {len(v['kayma'])} parça {[sorted(t) for _p, t in v['kayma']]}, sonra "
                f"{v['sonra']:.4f} (ham {v['ham']:.4f}), türsüz {v['tum_once']:.3f} -> {v['tum_sonra']:.3f} "
                f"(W2 {v['tum_w2']:.3f}), çakışma {v['cakisma_once']:.6f} -> {v['cakisma']:.6f}")

    # Üç türe bölünmüş parça: W2'de 0,9 m²'lik parça taşıt yolu / refüj / kaldırım (her biri üçte bir), W1'de aynı
    # yer döndürülmüş türlerde. Hiçbir tür yarıyı tutmuyor; eski düzeltme parçayı W1'den siliyordu (0,9 m² delik).
    ust = [(k_, _kutu(0, 60, 50, 64)), (k_, _kutu(50.9, 60, 100, 64)), (k_, _kutu(50, 61, 50.9, 64)), taban[2]]
    v = dene("üç türlü parça",
             _bellek_platformu(taban[:1] + ust + [(k_, _kutu(50, 60, 50.3, 61)), (t_, _kutu(50.3, 60, 50.6, 61)),
                                                  (r_, _kutu(50.6, 60, 50.9, 61))]),
             _bellek_platformu(taban[:1] + ust + [(t_, _kutu(50, 60, 50.3, 61)), (r_, _kutu(50.3, 60, 50.6, 61)),
                                                  (k_, _kutu(50.6, 60, 50.9, 61))]))
    _ok("üç türlü parça: her yeri geniş kurmanın türünü alır, örtülen alan silinmez, düzeltmeden sonra fark yok",
        kabul(v) and len(v["kayma"]) == 1 and set(v["kayma"][0][1]) == {t_, r_, k_}, ozet(v))
    # Yarı yarıya parça: W1 kaldırım, W2 aynı parçanın yarısı taşıt yolu, yarısı refüj. Eski düzeltme bütün parçayı
    # taşıt yolu yapıyordu (refüjün 0,45 m²'si yanlış türde).
    v = dene("yarı yarıya parça", _bellek_platformu(taban + [(k_, _kutu(50, 64, 51.8, 64.5))]),
             _bellek_platformu(taban + [(t_, _kutu(50, 64, 50.9, 64.5)), (r_, _kutu(50.9, 64, 51.8, 64.5))]))
    _ok("yarı yarıya parça: iki yarı geniş kurmadaki türlerini alır, düzeltmeden sonra fark yok",
        kabul(v) and set(v["kayma"][0][1]) == {t_, r_}
        and all(abs(g.area() - 0.45) < 1e-6 for g in v["kayma"][0][1].values()), ozet(v))
    # Geniş kurmanın örtmediği yer (türsüz 0,045 m² fark) pencerenin türünde kalır; fark sınırda.
    v = dene("örtülmeyen yer", _bellek_platformu(taban + [(k_, _kutu(50, 64, 51.8, 64.5)),
                                                          (t_, _kutu(70, 64, 70.09, 64.5))]),
             _bellek_platformu(taban + [(t_, _kutu(50, 64, 51.8, 64.5))]))
    _ok("geniş kurmanın örtmediği yer pencerenin türünde kalır (silinmez); kalan fark yeniden denetimde görülür",
        kabul(v, 0.046) and abs(v["sonra"] - 0.045) < 1e-6 and abs(v["tum_sonra"] - v["tum_once"]) < 1e-6, ozet(v))

    # Sınırlar: 40 x 0,9 m² (36 m²) ya da 11 parça ya da 2 m²'den çok toplam tam kurma; 2 x 0,9 m² kabul.
    def cok(n, en, boy=0.5):
        p1, p2 = list(taban), list(taban)
        for i in range(n):
            x = 2.0 + i * 2.4
            p1.append((k_, _kutu(x, 64, x + en, 64 + boy)))
            p2.append((t_, _kutu(x, 64, x + en, 64 + boy)))
        return dene(f"{n} parça", _bellek_platformu(p1), _bellek_platformu(p2))
    v40, v11, v3, v2 = cok(40, 1.8), cok(11, 0.2), cok(3, 1.6), cok(2, 1.8)
    _ok("40 x 0,9 m², 11 parça ve 2,4 m² toplam tür kayması sayılmaz (tam kurma); 2 x 0,9 m² kabul",
        v40["kayma"] is None and v11["kayma"] is None and v3["kayma"] is None and kabul(v2) and len(v2["kayma"]) == 2,
        f"40: {ozet(v40)}; 11: {ozet(v11)}; 3 x 0,8: {ozet(v3)}; 2 x 0,9: {ozet(v2)}")

    # İncelemenin fid 1 vakası: 150 ha planda fid 1'in sağ kaldırımı 1 m genişler; pencere denetimi 0,107 m² fark
    # bulur (tam kurma eşiği 0,05), fark iki ince şeritte (0,025 m² taşıt yolu, 0,023 m² kaldırım). Parçaların 5 cm
    # çevresi: parçalar geniş kurmanın türlerini alır, düzeltmeden sonra fark kalmaz, örtülen alan silinmez.
    crs = QgsCoordinateReferenceSystem("EPSG:5253")

    def katman(satirlar):
        k = mr._gecici_platform(QgsWkbTypes.Type.MultiPolygon, crs)
        k.startEditing()
        for tur, wkt in satirlar:
            k.addFeature(mr._new_feature(k, QgsGeometry.fromWkt(wkt), {mr.NESNE_TIP_ALANI: tur}))
        k.commitChanges()
        return k
    v = dene("fid 1", katman(_FID1_W1), katman(_FID1_W2), QgsGeometry.fromWkt(_FID1_PENCERE))
    alanlar = sorted((round(g.area(), 3), t) for _p, tur in v["kayma"] or [] for t, g in tur.items())
    _ok("incelemenin fid 1 vakası: iki şerit geniş kurmanın türünü alır, düzeltmeden sonra fark 0,001 m²'den az",
        v["once"] > mr.YEREL_DENETIM_TOL and kabul(v, 0.001) and alanlar == [(0.023, k_), (0.025, t_)], ozet(v))




def _akslar(cizgi):
    from pln3113_nip.core import mpyy_road as mr
    return [(f.id(), QgsGeometry(f.geometry()), mr.profil_alanlardan(f)) for f in cizgi.getFeatures()
            if f["mpyy_tur"] == "Yolorta" and f.hasGeometry()]


def _sakin(izleyici, en_cok=60.0):
    """Zamanlayıcı durup kurma bitene dek olayları işler; kurma başlamadıysa hemen döner."""
    t = time.perf_counter()
    while time.perf_counter() - t < en_cok:
        QgsApplication.processEvents()
        if not izleyici._kuruluyor and not izleyici._zamanlayici.isActive():
            QgsApplication.processEvents()
            if not izleyici._kuruluyor and not izleyici._zamanlayici.isActive():
                return
        time.sleep(0.01)


def _yerel_tam_farki(alan, cizgi):
    """Şimdiki platform ile bütün ağın yeniden kurulmuşu arasındaki tür başına simetrik fark (m²) ve ortak
    adaların farkı; sonunda ağ tam kurulmuş kalır."""
    from pln3113_nip.maptools import yol_agi_izleyici as yi
    from pln3113_nip.tests.test_yol_agi_qgis import _anlik
    yt, _yk, ya = _anlik(alan, cizgi)
    yi.yol_agini_guncelle()
    tt, _tk, ta = _anlik(alan, cizgi)
    fark = {t: round((yt[t].symDifference(tt[t]) if t in yt and t in tt else (yt.get(t) or tt.get(t))).area(), 3)
            for t in set(yt) | set(tt)}
    ada = sum(ya[i].symDifference(ta[i]).area() for i in set(ya) & set(ta)) + 1e6 * len(set(ya) ^ set(ta))
    return fark, round(ada, 3)


def test_yoltip_kurar(tmpdir):
    """Tur 5 madde 1 (inceleme): fonksiyon değişince YolTip güncellemede uygulanan varsayılanla değişir; canlı
    izleyici bunu da kurar (enkesit alanları yol motorununkilerdir). Kurmazsa platform eski tipin zincirleriyle
    kalıyor, zincir başı aksın sonraki kaldırım düzenlemesinde yerel kurma eski ağı yanlış kuruyordu (150 ha planda
    4,9 ha'lık pencere, yerel ile tam kurma farkı 49,9 m²)."""
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.maptools import yol_agi_izleyici as yi

    print("Canlı izleyici: YolTip değişimi (fonksiyondan ya da doğrudan) kurulur; sonraki yerel kurma tam kurmayla aynı")
    alan, cizgi, _ = _ag(tmpdir, "yoltip", 4)
    zincirler = sorted((u for _f, _g, _p, u in mr.zincir_uyeleri(_akslar(cizgi)) if len(u) >= 3), key=min)
    bas = min(zincirler[len(zincirler) // 2])  # bir zincirin başı (en küçük fid'li üyesi)
    ic = sorted(zincirler[0])[1]  # başka bir zincirin baş olmayan üyesi
    izleyici = yi.YolAgiIzleyici(gecikme_ms=50)
    gelen, hatalar = [], []
    izleyici.guncellendi.connect(gelen.append)
    izleyici.hata.connect(hatalar.append)
    izleyici.etkin(True)
    ai = cizgi.fields().indexOf

    def oku(fid):
        f = next(cizgi.getFeatures(QgsFeatureRequest(fid)))
        return f["YolTip"], float(f["SagKaldirimGenisligi"])

    def kaydet():
        cizgi.commitChanges()
        if alan.isEditable():
            alan.commitChanges()
        _sakin(izleyici)

    try:
        cizgi.startEditing()
        once = oku(bas)[0]
        cizgi.changeAttributeValue(bas, ai("fonksiyon"), "BİRİNCİ DERECE YOL")
        _sakin(izleyici)
        tip, sag = oku(bas)
        n1 = len(gelen)
        kaydet()
        n_kayit = len(gelen)
        cizgi.startEditing()
        cizgi.changeAttributeValue(bas, ai("SagKaldirimGenisligi"), sag + 1.0)
        _sakin(izleyici)
        son = gelen[-1] if len(gelen) > n_kayit else {}
        kaydet()
    finally:
        izleyici.etkin(False)
    fark, ada = _yerel_tam_farki(alan, cizgi)
    _ok("fonksiyon değişince YolTip değişir ve izleyici kurar (zincir başı aks)",
        once == "2DereceYol" and tip == "1DereceYol" and n1 == 1 and n_kayit == 1 and not hatalar,
        f"YolTip {once} -> {tip}, kurma {n1}, kayıttan sonra {n_kayit} {hatalar}")
    _ok("sonraki kaldırım düzenlemesi yerel kurulur, sonuç bütün ağın kurulmasıyla aynı",
        son.get("yerel") and all(v < 0.05 for v in fark.values()) and ada < 0.05,
        f"yerel {son.get('yerel')}, pencere {son.get('pencere_alani')} m², fark {fark}, ada {ada}")

    # YolTip doğrudan (öznitelik tablosundan) değişir: kurulur, sonuç tam kurmayla aynı.
    izleyici = yi.YolAgiIzleyici(gecikme_ms=50)
    gelen2 = []
    izleyici.guncellendi.connect(gelen2.append)
    izleyici.hata.connect(hatalar.append)
    izleyici.etkin(True)
    try:
        cizgi.startEditing()
        cizgi.changeAttributeValue(ic, ai("YolTip"), "1DereceYol")
        _sakin(izleyici)
        n2 = len(gelen2)
        cizgi.commitChanges()
        if alan.isEditable():
            alan.commitChanges()
        _sakin(izleyici)
    finally:
        izleyici.etkin(False)
    fark2, ada2 = _yerel_tam_farki(alan, cizgi)
    _ok("yalnız YolTip değişimi de kurulur; sonuç bütün ağın kurulmasıyla aynı",
        n2 == 1 and len(gelen2) == 1 and not hatalar and all(v < 0.05 for v in fark2.values()) and ada2 < 0.05,
        f"kurma {n2} (yerel {gelen2[0].get('yerel') if gelen2 else None}), fark {fark2}, ada {ada2} {hatalar}")


def test_yol_turu_degisimi(tmpdir):
    """Aksın fonksiyonu yol olmayan bir fonksiyona (demiryolu) değişince türü (mpyy_tur) güncellemede uygulanan
    varsayılanla değişir, aks ağdan çıkar: izleyici aksın eski haliyle yerel kurar, platformu kalkar. Yola geri
    dönünce yine kurar (eski hali bilinmez: tam kurma). Önce ikisi de kurulmuyor, platform eski haliyle kalıyordu."""
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.maptools import yol_agi_izleyici as yi
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0, _anlik, _orta_dikey

    print("Canlı izleyici: aks yol olmaktan çıkınca ya da yola dönünce ağ kurulur")
    alan, cizgi, _ = _ag(tmpdir, "yol_turu", 4)
    hedef, c, y1, y2 = _orta_dikey(cizgi, 1.5)
    orta = QgsGeometry.fromPointXY(QgsPointXY(X0 + c, Y0 + (y1 + y2) / 2.0))
    ai = cizgi.fields().indexOf
    sonuclar = []
    for fonksiyon in ("DEMİRYOLU", "İKİNCİ DERECE YOL"):
        izleyici = yi.YolAgiIzleyici(gecikme_ms=50)
        gelen, hatalar = [], []
        izleyici.guncellendi.connect(gelen.append)
        izleyici.hata.connect(hatalar.append)
        izleyici.etkin(True)
        try:
            cizgi.startEditing()
            cizgi.changeAttributeValue(hedef.id(), ai("fonksiyon"), fonksiyon)
            _sakin(izleyici)
            tur = next(cizgi.getFeatures(QgsFeatureRequest(hedef.id())))["mpyy_tur"]
            cizgi.commitChanges()
            if alan.isEditable():
                alan.commitChanges()
            _sakin(izleyici)
        finally:
            izleyici.etkin(False)
        platform, _k, _a = _anlik(alan, cizgi)
        ortada = mr.TASIT_YOLU in platform and platform[mr.TASIT_YOLU].intersects(orta)
        fark, ada = _yerel_tam_farki(alan, cizgi)
        sonuclar.append((fonksiyon, tur, len(gelen), gelen[0].get("yerel") if gelen else None, ortada, fark, ada,
                         hatalar))
    (_f1, tur1, n1, yerel1, orta1, fark1, ada1, h1), (_f2, tur2, n2, yerel2, orta2, fark2, ada2, h2) = sonuclar
    _ok("yol demiryolu olunca (tür güncellemede değişir) izleyici aksın eski haliyle yerel kurar, platformu kalkar",
        tur1 == "Demiryolu" and n1 == 1 and yerel1 and not orta1 and not h1
        and all(v < 0.05 for v in fark1.values()) and ada1 < 0.05,
        f"tür {tur1}, kurma {n1} (yerel {yerel1}), platform ortada {orta1}, tam kurmayla fark {fark1}, ada {ada1} {h1}")
    _ok("yola dönünce izleyici kurar (eski hali bilinmez: tam kurma), platform geri gelir",
        tur2 == "Yolorta" and n2 == 1 and yerel2 is False and orta2 and not h2
        and all(v < 0.05 for v in fark2.values()) and ada2 < 0.05,
        f"tür {tur2}, kurma {n2} (yerel {yerel2}), platform ortada {orta2}, tam kurmayla fark {fark2}, ada {ada2} {h2}")


def test_ada_kutusu_siniri(tmpdir):
    """Tur 5 madde 3a: adalari_olustur(kutu=...) plan sınırını da kutuya kırpar. Kenarlar kutuya kırpılırken sınır
    bütün kalınca kutunun dışında kenar olmadığından sınır, planın bütününü çevreleyen dev bir yüz kapatıyordu
    (inceleme, 150 ha: 1,42 km²); kutuda yalnız tamamı kutunun içinde kalan adalar aranır."""
    from qgis.core import QgsRectangle
    from pln3113_nip.core import mpyy_road as mr

    print("Adalar: kutuda plan sınırı da kırpılır, kutudan taşan dev yüz çıkmaz")
    # 100 x 100 m'lik ada, çevresinde 10 m'lik halka yol; ada kenarları adanın ve yolun dış kenarında; plan sınırı
    # 1,1 km'lik kare.
    kenar = QgsVectorLayer("LineString?crs=EPSG:5253", "kenar", "memory")
    diger = mr._gecici_platform(QgsWkbTypes.Type.MultiPolygon, QgsProject.instance().crs())
    kenar.startEditing()
    for wkt in ("LINESTRING(0 0,100 0,100 100,0 100,0 0)", "LINESTRING(-10 -10,110 -10,110 110,-10 110,-10 -10)"):
        f = QgsFeature(kenar.fields())
        f.setGeometry(QgsGeometry.fromWkt(wkt))
        kenar.addFeature(f)
    kenar.commitChanges()
    diger.startEditing()
    diger.addFeature(mr._new_feature(diger, QgsGeometry.fromWkt(
        "POLYGON((-10 -10,110 -10,110 110,-10 110,-10 -10),(0 0,0 100,100 100,100 0,0 0))"), {mr.NESNE_TIP_ALANI: mr.TASIT_YOLU}))
    diger.commitChanges()
    sinir = QgsGeometry.fromWkt("POLYGON((-500 -500,600 -500,600 600,-500 600,-500 -500))")
    kutu = QgsRectangle(-15, -15, 115, 115)
    sonuclar = {}
    for ad, ilgili in (("ilgilisiz", None), ("ilgili", [QgsRectangle(0, 0, 100, 100)])):
        adalar = mr.adalari_olustur(kenar, diger, sinir, kutu=kutu, ilgili=ilgili)["adalar"]
        genis = QgsGeometry.fromRect(kutu).buffer(0.5, 2)
        sonuclar[ad] = ([round(a.area()) for a in adalar if not genis.contains(a)],
                        [round(a.area()) for a in adalar if genis.contains(a)])
    tum = mr.adalari_olustur(kenar, diger, sinir)["adalar"]  # kutusuz: sınırla kapanan dış yüz de aranır
    _ok("kutuda bulunan adaların hepsi kutunun içinde, kutudaki ada bulunur (ilgili dikdörtgenle de)",
        all(not tasan and len(ic) == 1 and abs(ic[0] - 10000) <= 1 for tasan, ic in sonuclar.values()),
        f"kutudan taşan / içteki: {sonuclar}, kutusuz {sorted(round(a.area()) for a in tum)}")


def test_ada_eslesme_orani(tmpdir):
    """Tur 5 madde 3b: ada, yeni bloğu eski bloğuyla anlamlı örtüşüyorsa alır (kesişim / birleşim >=
    ADA_ESLESME_ORANI). Önce sıfırdan büyük her örtüşme yetiyordu: eski bloğu kalmayan ada, 5 cm'lik tamponla
    değen komşu bloğa (ya da kutudan taşan dev yüze) taşınıyordu."""
    from pln3113_nip.core import mpyy_road as mr

    print("Adalar: eski bloğu kalmayan ada yalnız tamponla değen komşu bloğu almaz")
    crs = QgsProject.instance().crs()
    adalar = QgsVectorLayer("MultiPolygon?crs=EPSG:5253&field=fonksiyon:string", "adalar", "memory")
    kenar = QgsVectorLayer("LineString?crs=EPSG:5253", "kenar", "memory")
    diger = mr._gecici_platform(QgsWkbTypes.Type.MultiPolygon, crs)
    eski = QgsGeometry.fromWkt("POLYGON((0 0,40 0,40 30,0 30,0 0))")
    komsu = QgsGeometry.fromWkt("POLYGON((39.95 0,80 0,80 30,39.95 30,39.95 0))")  # 5 cm'lik bant ortak
    adalar.startEditing()
    f = QgsFeature(adalar.fields())
    f.setGeometry(QgsGeometry(eski))
    f["fonksiyon"] = "KONUT ALANI"
    adalar.addFeature(f)
    adalar.commitChanges()
    fid = next(adalar.getFeatures()).id()
    pencere = QgsGeometry.fromWkt("POLYGON((-5 -5,85 -5,85 35,-5 35,-5 -5))")
    asil = mr.adalari_olustur
    mr.adalari_olustur = lambda *a_, **k_: {"adalar": [QgsGeometry(komsu)], "yol": 0, "mevcut": 0, "mevcut_adalar": []}
    sayac = {"guncellenen_ada": 0, "yeni_ada": 0, "hata": []}
    adalar.startEditing()
    try:
        mr._adalari_uydur(adalar, {(0, fid): eski}, [], kenar, diger, None, sayac, pencere, pencere.boundingBox())
    finally:
        mr.adalari_olustur = asil
    adalar.commitChanges()
    sonra = {g.id(): g.geometry() for g in adalar.getFeatures()}
    oran = mr._ortusme(eski, komsu)
    _ok("eski bloğu kalmayan ada yerinde kalır; tamponla değen komşu blok fonksiyonsuz yeni ada olur",
        oran < mr.ADA_ESLESME_ORANI and sonra[fid].equals(eski) and len(sonra) == 2 and sayac["guncellenen_ada"] == 0
        and sayac["yeni_ada"] == 1,
        f"örtüşme {oran:.4f}, ada {sonra[fid].boundingBox().toString(1)}, {len(sonra)} ada, sayaç {sayac}")


def test_dar_ada_birlesen_blok(tmpdir):
    """Tur 6 (inceleme, rc_ada_senaryo bosblok, ara 219): 1.104 m²'lik dar EĞİTİM adası ile adası olmayan büyük
    blok arasındaki yol silinir. Dar adanın birleşen blokla örtüşmesi eşiğin altında (0,057 < 0,1): ada yerinde
    kalır. Blok yeni ada olarak eklenmeden önce bloktaki adalar ondan çıkarılır: önce 19.313 m²'lik blok dar adanın
    üstüne fonksiyonsuz ada olarak yazılıyordu (1.104 m² ada-ada çakışması)."""
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.core.mpyy_turleri import MOSAIC_TYPES
    from pln3113_nip.core.nip_checks import _is_expression_origin
    from pln3113_nip.maptools import mpyy_road_tool as rt
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0, _line

    print("Adalar: eşleşmeyen dar ada yerinde kalır, birleşen bloğun kalanı fonksiyonsuz ada olur, çakışma yok")
    alan, cizgi, _ = _ag(tmpdir, "dar_ada", 4)
    ara = 219.0
    cizgi.startEditing()
    cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line([(ara, 200), (ara, 350)]),
                                                       {cizgi.fields().indexOf("fonksiyon"): "İKİNCİ DERECE YOL"}))
    cizgi.commitChanges()
    yol_agini_guncelle()
    rt.adalari_uret()
    alanlar = alan.fields()
    okunan = [i for i in range(alanlar.count()) if not _is_expression_origin(alanlar.fieldOrigin(i))]

    def adalar():
        out = {}
        for f in alan.getFeatures(QgsFeatureRequest().setSubsetOfAttributes(okunan)):
            t = f["mpyy_tur"]
            if f.hasGeometry() and ((t in MOSAIC_TYPES and t != "DigerYolNesneleri") or not t):
                out[f.id()] = (QgsGeometry(f.geometry()), [f.attribute(i) for i in okunan], f["fonksiyon"])
        return out

    def bul(x, y):
        n = QgsGeometry.fromPointXY(QgsPointXY(X0 + x, Y0 + y))
        return next(fid for fid, (g, _n, _f) in adalar().items() if g.contains(n))
    dar, buyuk = bul((200 + ara) / 2.0, 275), bul(290, 275)
    rt.adalara_fonksiyon_ver("EĞİTİM ALANI", hedefler=[(alan, [dar])])
    if alan.isEditable():
        alan.commitChanges()
    alan.startEditing()
    alan.deleteFeature(buyuk)
    alan.commitChanges()
    once = adalar()
    ek = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"
          and abs(f.geometry().boundingBox().xMinimum() - X0 - ara) < 1 and f.geometry().boundingBox().width() < 1]
    eski = {f.id(): (QgsGeometry(f.geometry()), mr.yari_genislik(mr.profil_alanlardan(f)), QgsFeature(f)) for f in ek}
    cizgi.startEditing()
    for f in ek:
        cizgi.deleteFeature(f.id())
    cizgi.commitChanges()
    s = yol_agini_guncelle(eski=eski)
    for k in (alan, cizgi):
        if k.isEditable():
            k.commitChanges()
    sonra = adalar()
    platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    liste = list(sonra.values())
    ada_ada = sum(liste[i][0].intersection(liste[j][0]).area() for i in range(len(liste)) for j in range(i + 1, len(liste))
                  if liste[i][0].intersects(liste[j][0]))
    ada_yol = sum(g.intersection(platform).area() for g, _n, _f in liste)
    yeniler = [(g, f) for fid, (g, _n, f) in sonra.items() if fid not in once]
    g_once, n_once, f_once = once[dar]
    g_sonra, n_sonra, f_sonra = sonra.get(dar, (QgsGeometry(), None, None))
    birlesen = g_sonra.area() + sum(g.area() for g, _f in yeniler)
    _ok("dar EĞİTİM adası yerinde (alan ve nitelikler aynı), birleşen bloğun kalanı tek fonksiyonsuz ada, çakışma yok",
        s.get("yerel") and g_once.area() / birlesen < mr.ADA_ESLESME_ORANI and f_once == "EĞİTİM ALANI"
        and abs(g_sonra.area() - g_once.area()) < 0.01 and n_sonra == n_once and len(yeniler) == 1
        and not yeniler[0][1] and ada_ada < 0.01 and ada_yol < 0.01,
        f"yerel {s.get('yerel')}, dar ada {g_once.area():.1f} -> {g_sonra.area():.1f} m² ({f_sonra}), nitelikler aynı "
        f"{n_sonra == n_once}, oran {g_once.area() / birlesen:.3f}, yeni {[(round(g.area()), f) for g, f in yeniler]}, "
        f"ada-ada {ada_ada:.2f} m², ada-yol {ada_yol:.2f} m²")


def run_all(tmpdir):
    test_okumalar(tmpdir)
    test_kavsak_dizini(tmpdir)
    test_pencere_disi_dugumler(tmpdir)
    test_eski_hesapla_ayni(tmpdir)
    test_denetim_kurmasi(tmpdir)
    test_dev_parca_birlestirme()
    test_ayni_sonuc_daha_az_is(tmpdir)
    test_adalar_dizinli(tmpdir)
    test_izleyici_onbellek(tmpdir)
    test_kayit_yeniden_kurmaz(tmpdir)
    test_uyarlanir_gecikme()
    test_islem_icinde_kurmaz(tmpdir)
    test_eski_enkesit(tmpdir)
    test_tur_kaymasi(tmpdir)
    test_tur_kaymasi_denetimi(tmpdir)
    test_yoltip_kurar(tmpdir)
    test_yol_turu_degisimi(tmpdir)
    test_ada_kutusu_siniri(tmpdir)
    test_ada_eslesme_orani(tmpdir)
    test_dar_ada_birlesen_blok(tmpdir)
    QgsProject.instance().clear()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


# Tur 5 madde 2, incelemenin fid 1 vakası (150 ha plan, fid 1 sağ kaldırım +1): pencerenin kurması (W1) ile geniş
# kurmanın (W2) tür kayan iki parçasının 5 cm çevresi; yerel koordinat (X - 500000, Y - 4200000), 1 µm.
_FID1_PENCERE = (
    "MultiPolygon (((513.952039 552.972214, 515.362527 596.469798, 516.022594 616.82541,"
    " 516.038377 616.860273, 516.074188 616.873764, 516.109051 616.857981, 516.122542 616.82217,"
    " 515.2874 591.067483, 514.055257 553.069703, 514.075291 553.061338, 514.090037 553.026618,"
    " 514.093252 552.810331, 514.186924 551.963188, 514.360754 551.128796, 514.613165 550.314722,"
    " 514.941869 549.52835, 515.343883 548.776811, 515.815563 548.066919, 516.352631 547.405114,"
    " 516.825145 546.92459, 516.841512 546.907945, 516.841513 546.907945, 516.950216 546.797398,"
    " 517.602899 546.249281, 518.30476 545.765733, 519.049434 545.351141, 519.83017 545.009265,"
    " 520.639885 544.743203, 521.471237 544.555371, 521.565111 544.543391, 521.59796 544.524857,"
    " 521.608515 544.488647, 521.604789 544.452639, 521.587043 544.419356, 521.551094 544.407942,"
    " 521.54852 544.408147, 521.514052 544.426001, 521.506776 544.4499, 521.453571 544.45669,"
    " 521.448882 544.457517, 520.612859 544.646408, 520.608269 544.647678, 519.794004 544.91524,"
    " 519.789557 544.91694, 519.004437 545.260745, 519.000171 545.26286, 518.251316 545.679791,"
    " 518.24727 545.682303, 517.541471 546.168578, 517.537683 546.171463, 516.881341 546.722672,"
    " 516.877845 546.725905, 516.851975 546.752214, 516.78993 544.838831, 516.774147 544.803969,"
    " 516.738336 544.790478, 516.703473 544.806261, 516.689982 544.842072, 516.755116 546.850719,"
    " 516.276914 547.337049, 516.273741 547.340599, 515.733669 548.006135, 515.730848 548.009971,"
    " 515.256535 548.723863, 515.254092 548.72795, 514.849838 549.483725, 514.847794 549.488026,"
    " 514.517267 550.278827, 514.515642 550.283303, 514.261839 551.101961, 514.260648 551.106571,"
    " 514.08587 551.945659, 514.085122 551.950362, 514.033967 552.413146, 513.796072 545.076761,"
    " 513.780289 545.041898, 513.744478 545.028407, 513.709615 545.04419, 513.696124 545.080001,"
    " 513.952043 552.972206, 513.952039 552.972214)),((163.051489 538.414041, 162.749332 539.242186,"
    " 162.367171 540.036589, 161.908712 540.789541, 161.378403 541.493738, 160.781389 542.142349,"
    " 160.440227 542.446593, 160.123462 542.729081, 159.411005 543.248242, 158.650932 543.694794,"
    " 157.850613 544.064404, 157.017816 544.353489, 156.160618 544.559244, 155.287338 544.67967,"
    " 155.135632 544.685513, 155.101287 544.701058, 155.087561 544.736169, 155.088061 544.772236,"
    " 155.088061 544.772242, 155.102758 544.806955, 155.137518 544.82154, 160.460451 544.878864,"
    " 163.460322 544.91117, 163.495929 544.896812, 163.510859 544.86144, 163.555943 536.415372,"
    " 163.874607 476.716305, 163.858824 476.679579, 163.821171 476.666156, 163.788148 476.681822,"
    " 163.774608 476.715771, 163.456185 536.369705, 163.436022 536.377221, 163.419935 536.411319,"
    " 163.404863 536.688912, 163.270708 537.560188, 163.051489 538.414041),(156.179494 544.657988,"
    " 156.184333 544.657076, 157.046349 544.450159, 157.051076 544.448775, 157.888553 544.158056,"
    " 157.89312 544.156214, 158.697933 543.784514, 158.702297 543.782231, 159.466638 543.333156,"
    " 159.470757 543.330455, 160.18721 542.808362, 160.191042 542.805269, 160.506772 542.523693,"
    " 160.852656 542.215224, 160.856166 542.211769, 161.45652 541.559497, 161.459673 541.555713,"
    " 161.992945 540.847541, 161.99571 540.843466, 162.456724 540.086266, 162.459075 540.081938,"
    " 162.843358 539.283056, 162.845272 539.278518, 163.149097 538.445706, 163.150555 538.441002,"
    " 163.370974 537.58234, 163.371962 537.577515, 163.452532 537.054106, 163.411129 544.810635,"
    " 160.461528 544.778869, 160.461527 544.778869, 155.676607 544.727339, 156.179494 544.657988)))")
_FID1_W1 = [
    ("TasitYolu",
     "MultiPolygon (((163.102125 538.42857, 162.7983 539.261382, 162.414017 540.060264, 161.953003 540.817464,"
     " 161.419731 541.525636, 160.819377 542.177908, 160.473493 542.486377, 160.157763 542.767953,"
     " 159.44131 543.290046, 158.676969 543.739121, 157.872156 544.110821, 157.034679 544.40154,"
     " 156.172663 544.608457, 155.294473 544.729564, 155.140241 544.735505, 155.140741 544.771571,"
     " 163.46086 544.861173, 163.460593 544.91106, 163.495929 544.896812, 163.510859 544.86144,"
     " 163.555943 536.415372, 163.874607 476.716305, 163.858824 476.679579, 163.821171 476.666156,"
     " 163.791027 476.680456, 163.796407 476.717974, 163.824607 476.716038, 163.505645 536.470979,"
     " 163.469559 536.469904, 163.457417 536.693726, 163.322544 537.569908,"
     " 163.102125 538.42857),(156.179494 544.657988, 156.184333 544.657076, 157.046349 544.450159,"
     " 157.051076 544.448775, 157.888553 544.158056, 157.89312 544.156214, 158.697933 543.784514,"
     " 158.702297 543.782231, 159.466638 543.333156, 159.470757 543.330455, 160.18721 542.808362,"
     " 160.191042 542.805269, 160.506772 542.523693, 160.852656 542.215224, 160.856166 542.211769,"
     " 161.45652 541.559497, 161.459673 541.555713, 161.992945 540.847541, 161.99571 540.843466,"
     " 162.456724 540.086266, 162.459075 540.081938, 162.843358 539.283056, 162.845272 539.278518,"
     " 163.149097 538.445706, 163.150555 538.441002, 163.370974 537.58234, 163.371962 537.577515,"
     " 163.452532 537.054106, 163.411129 544.810635, 160.461528 544.778869, 160.461527 544.778869,"
     " 155.676607 544.727339, 156.179494 544.657988)))"),
    ("Kaldirim",
     "MultiPolygon (((160.473493 542.486377, 160.819377 542.177908, 161.419731 541.525636,"
     " 161.953003 540.817464, 162.414017 540.060264, 162.7983 539.261382, 163.102125 538.42857,"
     " 163.322544 537.569908, 163.457417 536.693726, 163.469559 536.469904, 163.505645 536.470979,"
     " 163.46086 544.861173, 163.824608 476.716038, 163.796407 476.717974, 163.791027 476.680456,"
     " 163.788148 476.681822, 163.774608 476.715771, 163.456185 536.369705, 163.436022 536.377221,"
     " 163.419935 536.411319, 163.404863 536.688912, 163.270708 537.560188, 163.051489 538.414041,"
     " 162.749332 539.242186, 162.367171 540.036589, 161.908712 540.789541, 161.378403 541.493738,"
     " 160.781389 542.142349, 160.473865 542.416595, 160.473493 542.486377)))"),
    ("TasitYolu",
     "MultiPolygon (((516.101106 616.820823, 516.072568 616.82379, 514.003817 553.026193,"
     " 514.040043 553.025875, 514.043293 552.807205, 514.137489 551.955324, 514.312291 551.116265,"
     " 514.566114 550.297638, 514.896656 549.506868, 515.300919 548.751125, 515.775237 548.037263,"
     " 516.315309 547.371757, 516.789494 546.889533, 516.916236 546.760642, 517.572569 546.209459,"
     " 518.278356 545.723207, 519.027195 545.306296, 519.812297 544.962508, 520.626541 544.694958,"
     " 521.462543 544.506075, 521.558781 544.493793, 521.555055 544.457785, 521.389445 544.470946,"
     " 520.612859 544.646408, 520.608269 544.647678, 519.794004 544.91524, 519.789557 544.91694,"
     " 519.004437 545.260745, 519.000171 545.26286, 518.251316 545.679791, 518.24727 545.682303,"
     " 517.541471 546.168578, 517.537683 546.171463, 516.881341 546.722672, 516.877845 546.725905,"
     " 516.851975 546.752214, 516.78993 544.838831, 516.788902 544.836562, 516.750403 544.839622,"
     " 516.690058 544.844417, 516.755116 546.850719, 516.276914 547.337049, 516.273741 547.340599,"
     " 515.733669 548.006135, 515.730848 548.009971, 515.256535 548.723863, 515.254092 548.72795,"
     " 514.849838 549.483725, 514.847794 549.488026, 514.517267 550.278827, 514.515642 550.283303,"
     " 514.261839 551.101961, 514.260648 551.106571, 514.08587 551.945659, 514.085122 551.950362,"
     " 514.033967 552.413146, 513.796072 545.076761, 513.795044 545.074491, 513.746095 545.078381,"
     " 513.744474 545.028409, 513.709615 545.04419, 513.696124 545.080001, 513.952043 552.972206,"
     " 513.952039 552.972214, 515.362527 596.469798, 516.022594 616.82541, 516.038377 616.860273,"
     " 516.074188 616.873764, 516.107771 616.85856, 516.101106 616.820823)))"),
    ("Kaldirim",
     "MultiPolygon (((516.072568 616.82379, 516.101106 616.820823, 516.107771 616.85856, 516.109051 616.857981,"
     " 516.122542 616.82217, 515.2874 591.067483, 514.055257 553.069703, 514.075291 553.061338,"
     " 514.090037 553.026618, 514.093252 552.810331, 514.186924 551.963188, 514.360754 551.128796,"
     " 514.613165 550.314722, 514.941869 549.52835, 515.343883 548.776811, 515.815563 548.066919,"
     " 516.352631 547.405114, 516.808101 546.941924, 516.805862 546.872888, 516.739956 544.840452,"
     " 516.805861 546.872888, 516.315309 547.371757, 515.775237 548.037263, 515.300919 548.751125,"
     " 514.896656 549.506868, 514.566114 550.297638, 514.312291 551.116265, 514.137489 551.955324,"
     " 514.043293 552.807205, 514.040043 553.025875, 514.00382 553.026193, 513.746098 545.078381,"
     " 516.074187 616.873763, 516.074188 616.873764, 516.072568 616.82379)))"),
    ("TasitYolu",
     "MultiPolygon (((163.46086 544.861174, 163.46086 544.861173, 155.088044 544.771004, 155.088061 544.772236,"
     " 155.088061 544.772242, 155.102758 544.806955, 155.137518 544.82154, 160.460451 544.878864,"
     " 163.460322 544.91117, 163.460594 544.91106, 163.46086 544.861174)))"),
    ("Kaldirim",
     "MultiPolygon (((521.555055 544.457785, 521.558781 544.493793, 521.462543 544.506075,"
     " 520.626541 544.694958, 519.812297 544.962508, 519.027195 545.306296, 518.278356 545.723207,"
     " 517.572569 546.209459, 516.916236 546.760642, 516.805862 546.872888, 516.808101 546.941924,"
     " 516.825145 546.92459, 516.841512 546.907945, 516.841513 546.907945, 516.950216 546.797398,"
     " 517.602899 546.249281, 518.30476 545.765733, 519.049434 545.351141, 519.83017 545.009265,"
     " 520.639885 544.743203, 521.471237 544.555371, 521.565111 544.543391, 521.59796 544.524857,"
     " 521.608515 544.488647, 521.604912 544.453823, 521.555055 544.457785)),((155.294473 544.729564,"
     " 156.172663 544.608457, 157.034679 544.40154, 157.872156 544.110821, 158.676969 543.739121,"
     " 159.44131 543.290046, 160.157763 542.767953, 160.473493 542.486377, 160.473865 542.416595,"
     " 160.440227 542.446593, 160.123462 542.729081, 159.411005 543.248242, 158.650932 543.694794,"
     " 157.850613 544.064404, 157.017816 544.353489, 156.160618 544.559244, 155.287338 544.67967,"
     " 155.135632 544.685513, 155.101287 544.701058, 155.087561 544.736169, 155.088044 544.771004,"
     " 160.460989 544.828867, 160.460989 544.828866, 155.140741 544.771571, 155.140241 544.735505,"
     " 155.294473 544.729564)))"),
]
_FID1_W2 = [
    ("TasitYolu",
     "MultiPolygon (((163.796407 476.717974, 163.824608 476.716038, 163.505944 536.415105,"
     " 163.469861 536.41403, 163.454656 536.694084, 163.31975 537.570234, 163.099305 538.428863,"
     " 162.795458 539.26164, 162.41116 540.060486, 161.950136 540.81765, 161.416861 541.525786,"
     " 160.816508 542.178025, 160.473506 542.48391, 160.154901 542.768039, 159.438459 543.290103,"
     " 158.674134 543.739153, 157.869339 544.110831, 157.031883 544.401533, 156.169891 544.608438,"
     " 155.291726 544.729538, 155.137556 544.735476, 155.138056 544.771543, 155.382101 544.774171,"
     " 160.460989 544.828867, 163.46086 544.861174, 163.460594 544.91106, 163.495929 544.896812,"
     " 163.510859 544.86144, 163.555943 536.415372, 163.874607 476.716305, 163.858824 476.679579,"
     " 163.821171 476.666156, 163.791027 476.680456, 163.796407 476.717974),(156.179494 544.657988,"
     " 156.184333 544.657076, 157.046349 544.450159, 157.051076 544.448775, 157.888553 544.158056,"
     " 157.89312 544.156214, 158.697933 543.784514, 158.702297 543.782231, 159.466638 543.333156,"
     " 159.470757 543.330455, 160.18721 542.808362, 160.191042 542.805269, 160.506772 542.523693,"
     " 160.852656 542.215224, 160.856166 542.211769, 161.45652 541.559497, 161.459673 541.555713,"
     " 161.992945 540.847541, 161.99571 540.843466, 162.456724 540.086266, 162.459075 540.081938,"
     " 162.843358 539.283056, 162.845272 539.278518, 163.149097 538.445706, 163.150555 538.441002,"
     " 163.370974 537.58234, 163.371962 537.577515, 163.452532 537.054106, 163.411129 544.810635,"
     " 160.461528 544.778869, 160.461527 544.778869, 155.676607 544.727339, 156.179494 544.657988)))"),
    ("Kaldirim",
     "MultiPolygon (((160.473506 542.48391, 160.816508 542.178025, 161.416861 541.525786, 161.950136 540.81765,"
     " 162.41116 540.060486, 162.795458 539.26164, 163.099305 538.428863, 163.31975 537.570234,"
     " 163.454656 536.694084, 163.469861 536.41403, 163.505944 536.415105, 163.824608 476.716038,"
     " 163.796407 476.717974, 163.791027 476.680456, 163.788148 476.681822, 163.774608 476.715771,"
     " 163.456185 536.369705, 163.436022 536.377221, 163.419935 536.411319, 163.404863 536.688912,"
     " 163.270708 537.560188, 163.051489 538.414041, 162.749332 539.242186, 162.367171 540.036589,"
     " 161.908712 540.789541, 161.378403 541.493738, 160.781389 542.142349, 160.473865 542.416595,"
     " 160.473506 542.48391)))"),
    ("TasitYolu",
     "MultiPolygon (((516.101106 616.820822, 516.072568 616.82379, 514.002013 552.970594,"
     " 514.038243 552.970275, 514.040652 552.807763, 514.134819 551.955855, 514.309597 551.116767,"
     " 514.5634 550.298109, 514.893927 549.507308, 515.298181 548.751533, 515.772494 548.037641,"
     " 516.312566 547.372105, 516.913497 546.760961, 517.569839 546.209752, 518.275638 545.723477,"
     " 519.024493 545.306546, 519.809613 544.962741, 520.623878 544.695179, 521.459901 544.506288,"
     " 521.556207 544.493997, 521.552481 544.457989, 521.389449 544.470946, 520.612859 544.646408,"
     " 520.608269 544.647678, 519.794004 544.91524, 519.789557 544.91694, 519.004437 545.260745,"
     " 519.000171 545.26286, 518.251316 545.679791, 518.24727 545.682303, 517.541471 546.168578,"
     " 517.537683 546.171463, 516.881341 546.722672, 516.877845 546.725905, 516.851975 546.752214,"
     " 516.78993 544.838831, 516.788902 544.836562, 516.739956 544.840452, 516.690058 544.844417,"
     " 516.755116 546.850719, 516.276914 547.337049, 516.273741 547.340599, 515.733669 548.006135,"
     " 515.730848 548.009971, 515.256535 548.723863, 515.254092 548.72795, 514.849838 549.483725,"
     " 514.847794 549.488026, 514.517267 550.278827, 514.515642 550.283303, 514.261839 551.101961,"
     " 514.260648 551.106571, 514.08587 551.945659, 514.085122 551.950362, 514.033967 552.413146,"
     " 513.796072 545.076761, 513.795044 545.074491, 513.746094 545.078381, 513.744474 545.028409,"
     " 513.709615 545.04419, 513.696124 545.080001, 513.952043 552.972206, 513.952039 552.972214,"
     " 515.362527 596.469798, 516.022594 616.82541, 516.038377 616.860273, 516.074188 616.873764,"
     " 516.107771 616.85856, 516.101106 616.820822)))"),
    ("Kaldirim",
     "MultiPolygon (((516.805784 546.870504, 516.312566 547.372105, 515.772494 548.037641,"
     " 515.298181 548.751533, 514.893927 549.507308, 514.5634 550.298109, 514.309597 551.116767,"
     " 514.134819 551.955855, 514.040652 552.807763, 514.038243 552.970275, 514.002013 552.970594,"
     " 516.072568 616.82379, 516.101106 616.820822, 516.107771 616.85856, 516.109051 616.857981,"
     " 516.122542 616.82217, 515.2874 591.067483, 514.055257 553.069703, 514.075291 553.061338,"
     " 514.090037 553.026618, 514.093252 552.810331, 514.186924 551.963188, 514.360754 551.128796,"
     " 514.613165 550.314722, 514.941869 549.52835, 515.343883 548.776811, 515.815563 548.066919,"
     " 516.352631 547.405114, 516.8081 546.941924, 516.805784 546.870504)))"),
    ("TasitYolu",
     "MultiPolygon (((163.46086 544.861174, 155.088044 544.771005, 155.088061 544.772236,"
     " 155.088061 544.772242, 155.102758 544.806955, 155.137518 544.82154, 160.460451 544.878864,"
     " 163.460322 544.91117, 163.460594 544.91106, 163.46086 544.861174)))"),
    ("Kaldirim",
     "MultiPolygon (((521.552481 544.457989, 521.556207 544.493997, 521.459901 544.506288,"
     " 520.623878 544.695179, 519.809613 544.962741, 519.024493 545.306546, 518.275638 545.723477,"
     " 517.569839 546.209752, 516.913497 546.760961, 516.805784 546.870505, 516.8081 546.941924,"
     " 516.825145 546.92459, 516.841512 546.907945, 516.841513 546.907945, 516.950216 546.797398,"
     " 517.602899 546.249281, 518.30476 545.765733, 519.049434 545.351141, 519.83017 545.009265,"
     " 520.639885 544.743203, 521.471237 544.555371, 521.565111 544.543391, 521.59796 544.524857,"
     " 521.608515 544.488647, 521.604912 544.453822, 521.552481 544.457989)),((155.138056 544.771543,"
     " 155.137556 544.735476, 155.291726 544.729538, 156.169891 544.608438, 157.031883 544.401533,"
     " 157.869339 544.110831, 158.674134 543.739153, 159.438459 543.290103, 160.154901 542.768039,"
     " 160.473506 542.483911, 160.473506 542.48391, 160.473865 542.416595, 160.440227 542.446593,"
     " 160.123462 542.729081, 159.411005 543.248242, 158.650932 543.694794, 157.850613 544.064404,"
     " 157.017816 544.353489, 156.160618 544.559244, 155.287338 544.67967, 155.135632 544.685513,"
     " 155.101287 544.701058, 155.087561 544.736169, 155.088044 544.771004, 155.138056 544.771543)))"),
]


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-perfb-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-perfb-")
    try:
        ok = run_all(tmpdir)
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmpdir, ignore_errors=True)
    sys.stdout.flush()
    os._exit(0 if ok else 1)  # QGIS kapanışına girilmez, karar çıkış kodudur


if __name__ == "__main__":
    main()
