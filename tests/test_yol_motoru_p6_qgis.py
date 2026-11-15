# -*- coding: utf-8 -*-
"""QGIS regresyon testleri: yol motorunun gerçek dokularda bulunan dört hatası (F1-F5).

Veriler ``tests/data/p6_*.json``: OSM'den sadeleştirilmiş Türk kent dokusu aksları
(genişlik/kaldırım/refüj/köşe yarıçapı sınıfa göre). Her test düzeltmeden önceki sürümde
(v1.13.1) başarısız olan durumu yeniden üretir.

- F1 Balat: düz devam zinciri kendini kesiyordu (592 m); zincirler artık yalın.
- F2 Balat: kendini kesen aksın platformu yarım kalıyor, hata bildirilmiyordu; her aks örtülü,
  örtülemeyen aks YolYazmaHatasi ile bildirilir.
- F3 Karşıyaka: R = 8 m'de iç yarıçapı 2,5 m olan 108 m²'lik ada köşe dolgusuyla yok oluyordu;
  dolgu adayı yok ediyor ya da bölüyorsa reddedilir, kullanıcı güvenli yarıçapla uyarılır.
- F4 Antalya / Balat: yerel kurma tam kurmadan yüzlerce-binlerce m² farklıydı (zincir üyeliği
  pencere dışında değişiyordu); şimdi aynı (sınırda santimlik dikiş payıyla).
- F5: varsayılan köşe yarıçapı plan pratiğindeki 3 m.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_yol_motoru_p6_qgis
"""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import QgsApplication, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayerUtils  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
_RESULTS = []
# Yerel kurmada pencere sınırında santimlik dikiş payı kalır (tam kurma da aynı aksları farklı
# sırayla keser); düzeltmeden önceki fark 400-6000 m²'ydi.
DIKIS_PAYI = 1.0


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _veri(ad):
    return json.loads((DATA / ad).read_text(encoding="utf-8"))


def _enkesit(W, k, m, R):
    birinci = m > 0
    serit = 2 if birinci else 1
    return {"YolTip": "1DereceYol" if birinci else "2DereceYol", "YolGenisligi": W, "SolSeritSayisi": serit,
            "SagSeritSayisi": serit, "SeritGenisligi": (W - 2 * k - m) / (2 * serit), "RefujGenisligi": m,
            "SolKaldirimGenisligi": k, "SagKaldirimGenisligi": k, "KoseYaricapi": R}


def _profil(W, k, m, R):
    from pln3113_nip.core.mpyy_road import YolProfili
    e = _enkesit(W, k, m, R)
    return YolProfili(yol_tipi=e["YolTip"], serit_sayisi=e["SolSeritSayisi"], serit_genisligi=e["SeritGenisligi"],
                      refuj=m, sol_kaldirim=k, sag_kaldirim=k, kose_yaricapi=R)


def _calisma_alani(tmpdir, ad):
    """Veriden birleşik MPYY çalışma alanı: akslar ve plan sınırı yazılır, ağ ve adalar kurulur."""
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import adalari_uret
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    veri = _veri(ad)
    project = QgsProject.instance()
    project.clear()
    gpkg = os.path.join(tempfile.mkdtemp(dir=tmpdir), ad.replace(".json", ".gpkg"))
    create_nip_workspace(gpkg, crs=veri["crs"], schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    fl = cizgi.fields()
    cizgi.startEditing()
    for wkt, W, k, m, R in veri["axes"]:
        degerler = {fl.indexOf(a): v for a, v in _enkesit(W, k, m, R).items() if fl.indexOf(a) >= 0}
        cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, QgsGeometry.fromWkt(wkt), degerler))
    cizgi.commitChanges()
    fa = alan.fields()
    alan.startEditing()
    alan.addFeature(QgsVectorLayerUtils.createFeature(alan, QgsGeometry.fromWkt(veri["window"]), {
        fa.indexOf("fonksiyon"): "PLAN ONAMA SINIRI", fa.indexOf("mpyy_tur"): "PlanSiniri"}))
    alan.commitChanges()
    sonuc = yol_agini_guncelle()
    adalari_uret()
    return alan, cizgi, sonuc


def _platform(alan):
    tur = {}
    for f in alan.getFeatures():
        if f["mpyy_tur"] == "DigerYolNesneleri":
            tur.setdefault(f["DigerYolNesneTip"], []).append(f.geometry())
    return {k: QgsGeometry.unaryUnion(v) for k, v in tur.items()}


def _adalar(alan):
    return [f.geometry() for f in alan.getFeatures() if not f["mpyy_tur"]]


def _aks_ortusmesi(alan, cizgi):
    """Platformun aksın %10'undan fazlasını örtmediği Yolorta akslarının fid'leri (motordan bağımsız)."""
    plat = QgsGeometry.unaryUnion(list(_platform(alan).values())).buffer(0.05, 4)
    eksik = []
    for f in cizgi.getFeatures():
        if f["mpyy_tur"] != "Yolorta":
            continue
        g = f.geometry()
        disari = g.difference(plat)
        if not disari.isEmpty() and disari.length() > 0.1 * g.length():
            eksik.append(f.id())
    return eksik


# ---------------------------------------------------------------------------
# F1: kendini kesen düz devam zinciri
# ---------------------------------------------------------------------------
def test_balat_zinciri():
    from pln3113_nip.core.mpyy_road import _kapali, seritlere_birlestir

    veri = _veri("p6_istanbul_balat.json")
    akslar = []
    for i, (wkt, W, k, m, R) in enumerate(veri["axes"]):
        akslar.append((i, QgsGeometry.fromWkt(wkt), _profil(W, k, m, R)))
    zincirler = seritlere_birlestir(akslar)
    yalin_degil = [(fid, round(g.length(), 1)) for fid, g, _p in zincirler if not g.isSimple()]
    _ok("F1 Balat: bütün düz devam zincirleri yalın (kendini kesen zincir yok)", not yalin_degil, str(yalin_degil))
    halka = [fid for fid, g, _p in zincirler if _kapali(g)]
    _ok("F1 Balat: kapanan halka zinciri yok", not halka, str(halka))
    toplam = sum(g.length() for _f, g, _p in zincirler)
    aks_toplam = sum(g.length() for _f, g, _p in akslar)
    _ok("F1 Balat: zincirler aksların tamamını bir kez kapsar (toplam boy aynı)",
        abs(toplam - aks_toplam) < 0.01, f"{toplam:.2f} / {aks_toplam:.2f}")


def test_halka_kapanir():
    """Başlangıç düğümüne dönen yalın halka (dönel kavşak parçaları) tek zincir olarak kalır;
    sekiz biçiminde düğüme geri dönen zincir bölünür."""
    from pln3113_nip.core.mpyy_road import YolProfili, _kapali, seritlere_birlestir

    p = YolProfili()
    r = 30.0
    noktalar = [QgsPointXY(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in range(0, 361, 10)]
    dortte = [noktalar[i:i + 10] for i in range(0, 36, 9)]
    dortte[-1] = noktalar[27:]
    parcalar = [(i, QgsGeometry.fromPolylineXY(pl), p) for i, pl in enumerate(dortte)]
    z = seritlere_birlestir(parcalar)
    _ok("F1: dört parçalı yalın halka tek kapalı zincir", len(z) == 1 and _kapali(z[0][1]), str(len(z)))

    # Sekiz: iki halka ortadaki düğümde birleşir; düz devam kuralı ikisini tek zincire bağlardı.
    sekiz = [QgsPointXY(0, 0), QgsPointXY(40, 40), QgsPointXY(80, 0), QgsPointXY(40, -40), QgsPointXY(0, 0),
             QgsPointXY(-40, 40), QgsPointXY(-80, 0), QgsPointXY(-40, -40), QgsPointXY(0, 0)]
    parca8 = [(i, QgsGeometry.fromPolylineXY(sekiz[i * 2:i * 2 + 3]), p) for i in range(4)]
    z8 = seritlere_birlestir(parca8)
    _ok("F1: sekiz biçimli devam düğüme geri dönmez (her zincir yalın)",
        all(g.isSimple() for _f, g, _p in z8) and len(z8) >= 2, str([round(g.length(), 1) for _f, g, _p in z8]))


# ---------------------------------------------------------------------------
# F2: platformu kurulamayan aks sessiz kalmaz
# ---------------------------------------------------------------------------
def test_balat_platform(tmpdir):
    alan, cizgi, sonuc = _calisma_alani(tmpdir, "p6_istanbul_balat.json")
    eksik = _aks_ortusmesi(alan, cizgi)
    _ok("F1/F2 Balat: her Yolorta aksı platformla örtülü (eksik yol yok)", not eksik, str(eksik[:10]))
    ortmuyor = [h for h in sonuc["hata"] if "örtmüyor" in h]
    _ok("F2 Balat: örtme hatası bildirilmedi", not ortmuyor, str(ortmuyor[:3]))


def test_platformsuz_aks_hatasi(tmpdir):
    from pln3113_nip.core.mpyy_road import YolProfili, YolYazmaHatasi, _platformsuz_boy, platformsuz_akslar

    g = QgsGeometry.fromPolylineXY([QgsPointXY(0, 0), QgsPointXY(100, 0)])
    yarim = QgsGeometry.fromRect(QgsGeometry.fromPolylineXY([QgsPointXY(0, -5), QgsPointXY(40, 5)]).boundingBox())
    _ok("F2: örtülmeyen aks boyu ölçülür", abs(_platformsuz_boy(g, yarim) - 60.0) < 0.1,
        f"{_platformsuz_boy(g, yarim):.2f}")

    class _Katman:  # _features_near'ın beklediği kadarı
        def __init__(self, geoms):
            self._g = geoms

        def fields(self):
            from qgis.core import QgsFields
            return QgsFields()

        def getFeatures(self, _istek=None):
            from qgis.core import QgsFeature
            for geom in self._g:
                f = QgsFeature()
                f.setGeometry(geom)
                yield f

    eksik = platformsuz_akslar([(7, g, YolProfili())], _Katman([yarim]))
    _ok("F2: platformsuz_akslar yarım platformlu aksı bildirir", [f for f, _e in eksik] == [7], str(eksik))
    _ok("F2: YolYazmaHatasi _yollari_kur'un topladığı hata türü", issubclass(YolYazmaHatasi, RuntimeError))
    from pln3113_nip.core.mpyy_road import PlatformsuzYolHatasi
    _ok("F2: platform hatası ValueError da (Processing ve araçlar aksı atlar, işlemi kesmez)",
        issubclass(PlatformsuzYolHatasi, YolYazmaHatasi) and issubclass(PlatformsuzYolHatasi, ValueError))


# ---------------------------------------------------------------------------
# F3: köşe dolgusu adayı yok edemez / bölemez
# ---------------------------------------------------------------------------
def test_karsiyaka_dar_ada(tmpdir):
    veri = _veri("p6_izmir_karsiyaka_dar_ada.json")
    nokta = QgsGeometry.fromPointXY(QgsPointXY(509367.2, 4256184.0))
    yol = QgsGeometry.unaryUnion([QgsGeometry.fromWkt(w).buffer(W / 2.0, 8) for w, W, _k, _m, _R in veri["axes"]])
    referans = next(p for p in QgsGeometry.fromWkt(veri["window"]).difference(yol).asGeometryCollection()
                    if p.intersects(nokta.buffer(3.0, 8)))
    r_in = referans.poleOfInaccessibility(0.05)[1]
    alan, cizgi, sonuc = _calisma_alani(tmpdir, "p6_izmir_karsiyaka_dar_ada.json")
    plat = QgsGeometry.unaryUnion(list(_platform(alan).values()))
    kalan = referans.difference(plat).area() / referans.area()
    # Denetimin ölçütü: adanın %5'inden azı kalırsa ada kayıptır (düzeltmeden önce 0,000). Öbür
    # köşeleri yine yuvarlanır; yalnız adayı yok edecek dolgu reddedilir.
    _ok(f"F3 Karşıyaka: dar ada (iç yarıçap {r_in:.1f} m < R = 8 m) köşe dolgusuyla yok olmaz",
        kalan >= 0.5, f"kalan {kalan:.3f} / alan {referans.area():.0f} m²")
    uyari = [h for h in sonuc["hata"] if "güvenli yarıçap" in h]
    _ok("F3/F5 Karşıyaka: kullanıcı güvenli yarıçapla uyarılır", bool(uyari), str(sonuc["hata"][:3]))
    ada_var = any(a.intersects(nokta) for a in _adalar(alan))
    _ok("F3 Karşıyaka: dar ada ada katmanında var", ada_var)


def test_adayi_bozar():
    """Kesin kabul kuralı: dolgu adanın %95'ini örterse (C1) ya da adayı bölerse (C2) reddedilir."""
    from pln3113_nip.core.mpyy_road import _adayi_bozar, _bolge_adalari

    bolge = QgsGeometry.fromPointXY(QgsPointXY(0, 0)).buffer(100, 32)
    siniri = QgsGeometry(bolge.constGet().boundary()).buffer(0.05, 2)
    ada = QgsGeometry.fromWkt("POLYGON((-10 -4,10 -4,10 4,-10 4,-10 -4))")
    platform = bolge.difference(ada)
    adalar = _bolge_adalari(bolge, platform, siniri)
    _ok("F3: bölgedeki ada bulunur, iç ada", len(adalar) == 1 and adalar[0]["ic"], str(len(adalar)))
    yutan = QgsGeometry.fromWkt("POLYGON((-11 -5,11 -5,11 5,-11 5,-11 -5))")
    bolen = QgsGeometry.fromWkt("POLYGON((-1 -5,1 -5,1 5,-1 5,-1 -5))")
    kose = QgsGeometry.fromWkt("POLYGON((8 2,10 2,10 4,8 4,8 2))")
    r1, r2, r3 = _adayi_bozar(yutan, adalar), _adayi_bozar(bolen, adalar), _adayi_bozar(kose, adalar)
    _ok("F3: adayı yutan dolgu reddedilir (C1)", r1 is not None and r1[1] == "yok", str(r1 and r1[1]))
    _ok("F3: adayı bölen dolgu reddedilir (C2)", r2 is not None and r2[1] == "bol", str(r2 and r2[1]))
    _ok("F3: köşe dolgusu kabul edilir", r3 is None)


# ---------------------------------------------------------------------------
# F4: yerel kurma = tam kurma
# ---------------------------------------------------------------------------
def _yerel_tam(tmpdir, ad, fid, duzenle):
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    alan, cizgi, _s = _calisma_alani(tmpdir, ad)
    f = next(x for x in cizgi.getFeatures() if x.id() == fid)
    eski = {fid: (QgsGeometry(f.geometry()), mr.yari_genislik(mr.profil_alanlardan(f)))}
    cizgi.startEditing()
    duzenle(cizgi, f)
    cizgi.commitChanges()
    sonuc = yol_agini_guncelle(eski=eski)
    yerel, yerel_ada = _platform(alan), _adalar(alan)
    yol_agini_guncelle()
    tam, tam_ada = _platform(alan), _adalar(alan)
    fark = {k: round(yerel[k].symDifference(tam[k]).area(), 3) for k in set(yerel) & set(tam)}
    ada_fark = QgsGeometry.unaryUnion(yerel_ada).symDifference(QgsGeometry.unaryUnion(tam_ada)).area()
    return sonuc, fark, set(yerel) == set(tam), ada_fark, (len(yerel_ada), len(tam_ada))


def test_antalya_yerel_tam(tmpdir):
    def kaldirim(cizgi, f):
        W, m = float(f["YolGenisligi"]), float(f["RefujGenisligi"] or 0.0)
        for a, v in _enkesit(W, min(2.5, (W - m - 5.0) / 2.0), m, float(f["KoseYaricapi"])).items():
            cizgi.changeAttributeValue(f.id(), cizgi.fields().indexOf(a), v)

    sonuc, fark, turler, ada_fark, n = _yerel_tam(tmpdir, "p6_antalya_muratpasa.json", 51, kaldirim)
    _ok("F4 Antalya (kaldırım 2,5 m, aks 51): yerel kurma platformu tam kurmayla aynı",
        turler and sum(fark.values()) < DIKIS_PAYI, f"{fark} yerel={sonuc.get('yerel')}")
    _ok("F4 Antalya: adalar aynı (sayı ve alan)", n[0] == n[1] and ada_fark < DIKIS_PAYI, f"{n} {ada_fark:.3f}")


def test_balat_yerel_tam(tmpdir):
    def buk(cizgi, f):
        g = QgsGeometry(f.geometry())
        d = 0.5 * g.length()
        p, aci = g.interpolate(d).asPoint(), g.interpolateAngle(d)
        q = QgsPointXY(p.x() - 5.93 * math.cos(aci), p.y() + 5.93 * math.sin(aci))
        _d, _p, sonra, _s = g.closestSegmentWithContext(QgsPointXY(p))
        g.insertVertex(q.x(), q.y(), sonra)
        cizgi.changeGeometry(f.id(), g)

    sonuc, fark, turler, ada_fark, n = _yerel_tam(tmpdir, "p6_istanbul_balat.json", 13, buk)
    _ok("F4 Balat (aks 13 büküldü): yerel kurma platformu tam kurmayla aynı",
        turler and sum(fark.values()) < DIKIS_PAYI, f"{fark} yerel={sonuc.get('yerel')}")
    _ok("F4 Balat: adalar aynı (sayı ve alan)", n[0] == n[1] and ada_fark < DIKIS_PAYI, f"{n} {ada_fark:.3f}")


def test_uyelik_degisimi():
    """Aks silinince komşu iki zincirin eşleşmesi değişir; değişen zincirler pencereye girer."""
    from pln3113_nip.core.mpyy_road import YolProfili, _uyeligi_degisen_zincirler, yari_genislik

    p = YolProfili()
    a = QgsGeometry.fromPolylineXY([QgsPointXY(0, 0), QgsPointXY(100, 0)])
    b = QgsGeometry.fromPolylineXY([QgsPointXY(100, 0), QgsPointXY(200, 0)])
    c = QgsGeometry.fromPolylineXY([QgsPointXY(100, 0), QgsPointXY(190, 30)])
    # c silindi: önce a-b düz devam ediyordu, c'nin silinmesi eşleşmeyi değiştirmez;
    # b silinince a ile c (18°) eşleşir ve a+c zinciri yeni olur.
    akslar = [(1, a, p), (3, c, p)]
    degisen = _uyeligi_degisen_zincirler(akslar, {2: (b, yari_genislik(p))}, 3.0)
    uyeler = {frozenset(u) for u, *_r in degisen}
    _ok("F4: silinen aks komşu zincirin üyeliğini değiştirince zincir pencereye girer",
        frozenset({1, 3}) in uyeler and frozenset({1, 2}) in uyeler, str(sorted(map(sorted, uyeler))))


# ---------------------------------------------------------------------------
# F5: varsayılan köşe yarıçapı
# ---------------------------------------------------------------------------
def test_varsayilan_yaricap():
    from pln3113_nip.algorithms.alg_mpyy_yol_platform import MpyyYolPlatformAlgorithm
    from pln3113_nip.core.mpyy_road import VARSAYILAN_KOSE_YARICAPI, YolProfili, koruma_uyarisi
    from pln3113_nip.core.nip_workspace import YOLORTA_VARSAYILAN

    _ok("F5: varsayılan köşe yarıçapı 3 m (plan pratiği)", VARSAYILAN_KOSE_YARICAPI == 3.0
        and YolProfili().kose_yaricapi == 3.0 and YolProfili.genislikten("2DereceYol", 10.0, 2.0).kose_yaricapi == 3.0)
    _ok("F5: yeni Yolorta'nın KoseYaricapi varsayılanı 3 m", YOLORTA_VARSAYILAN["KoseYaricapi"] == 3.0)
    alg = MpyyYolPlatformAlgorithm()
    alg.initAlgorithm()
    _ok("F5: Processing yol platformu köşe yarıçapı varsayılanı 3 m",
        alg.parameterDefinition(alg.KOSE).defaultValue() == 3.0)
    _ok("F5: uyarı yokken boş", koruma_uyarisi({}) is None)
    metin = koruma_uyarisi({"ada_korundu": 2, "guvenli_yaricap": 2.5})
    _ok("F5: uyarı güvenli yarıçapı söyler", metin is not None and "2.5 m" in metin and "2 kavşak" in metin, str(metin))


def run_all(tmpdir):
    test_varsayilan_yaricap()
    test_balat_zinciri()
    test_halka_kapanir()
    test_platformsuz_aks_hatasi(tmpdir)
    test_adayi_bozar()
    test_uyelik_degisimi()
    test_karsiyaka_dar_ada(tmpdir)
    test_balat_platform(tmpdir)
    test_antalya_yerel_tam(tmpdir)
    test_balat_yerel_tam(tmpdir)
    QgsProject.instance().clear()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-p6-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-p6-")
    try:
        ok = run_all(tmpdir)
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmpdir, ignore_errors=True)
    sys.stdout.flush()
    os._exit(0 if ok else 1)  # TRAPS 4.6: QGIS kapanışına girilmez, karar çıkış kodudur


if __name__ == "__main__":
    main()
