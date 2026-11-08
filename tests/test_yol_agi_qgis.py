# -*- coding: utf-8 -*-
"""QGIS değer testleri: yol ağının yeniden kurulması (birleşik MPYY şeması).

- Yerel yeniden kurma (yalnız değişen aksın çevresi) tam kurmayla aynı platformu, ada
  kenarlarını ve adaları verir: aks bükülünce, silinince, enkesiti değişince.
- Canlı izleyici aks düzenlenince yerel kurmayı kullanır.
- Refüjlü yollardan kurulan ağda kavşak kutusu bölünmez, her kavşakta dört bordür köşesi.
- Büyük ağda süre: 16 aks, 64 kavşak.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_yol_agi_qgis
"""
from __future__ import annotations

import math
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import QgsApplication, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayerUtils  # noqa: E402

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0
ARALIK = 150.0


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _line(pts, aci=0.0):
    a = math.radians(aci)
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x * math.cos(a) - y * math.sin(a),
                                                  Y0 + x * math.sin(a) + y * math.cos(a)) for x, y in pts])


def _izgara(tmpdir, ad, n, enkesit=None, aci=0.0):
    """n x n ızgara yol ağı (aci derece döndürülmüş): yeni GeoPackage, akslar, ağ ve adalar kurulmuş."""
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import adalari_uret
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    project = QgsProject.instance()
    project.clear()
    gpkg = os.path.join(tmpdir, f"{ad}.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    alanlar = cizgi.fields()
    uzun = (n - 1) * ARALIK + 100
    cizgi.startEditing()
    for i in range(n):
        c = 50 + i * ARALIK
        for pts in ([(-50, c), (uzun, c)], [(c, -50), (c, uzun)]):
            degerler = {alanlar.indexOf("fonksiyon"): "İKİNCİ DERECE YOL"}
            for k, v in (enkesit or {}).items():
                degerler[alanlar.indexOf(k)] = v
            cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line(pts, aci), degerler))
    cizgi.commitChanges()
    kurma = time.perf_counter()
    yol_agini_guncelle()
    sure = time.perf_counter() - kurma
    adalari_uret()
    return alan, cizgi, sure


def _anlik(alan, cizgi):
    tur = {}
    for f in alan.getFeatures():
        if f["mpyy_tur"] == "DigerYolNesneleri":
            tur.setdefault(f["DigerYolNesneTip"], []).append(f.geometry())
    tur = {k: QgsGeometry.unaryUnion(v) for k, v in tur.items()}
    kenar = [f.geometry() for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari"]
    adalar = {f.id(): f.geometry() for f in alan.getFeatures() if not f["mpyy_tur"]}
    return tur, kenar, adalar


def _karsilastir(ad, yerel, tam):
    """Yerel kurmanın sonucu tam kurmanınkiyle aynı mı (platform, ada kenarı, ada)."""
    yt, yk, ya = yerel
    tt, tk, ta = tam
    fark = {k: round(yt[k].symDifference(tt[k]).area(), 3) for k in set(yt) & set(tt)}
    _ok(f"{ad}: platform türleri tam kurmayla aynı (simetrik fark < 0,05 m²)",
        set(yt) == set(tt) and all(v < 0.05 for v in fark.values()), str(fark))

    def es(g, liste):
        return any(abs(g.length() - h.length()) < 0.05 and g.hausdorffDistance(h) < 0.05 for h in liste)
    # Tam kurma köşe yayında 3 cm'lik açık bıraktığı halkayı yerel kurma kapatabilir.
    eslesmeyen = [round(g.length(), 1) for g in yk if not es(g, tk)]
    karsi = [round(g.length(), 1) for g in tk if not es(g, yk)]
    ayni_uzunluk = abs(sum(g.length() for g in yk) - sum(g.length() for g in tk)) < 0.5
    _ok(f"{ad}: ada kenarları aynı (sayı, uzunluk; çizgi çizgi en çok bir kapanan halka)",
        len(yk) == len(tk) and ayni_uzunluk and len(eslesmeyen) <= 1 and len(karsi) <= 1,
        f"{len(yk)}/{len(tk)} {eslesmeyen} {karsi}")
    ada_fark = sum(ya[i].symDifference(ta[i]).area() for i in ya if i in ta)
    _ok(f"{ad}: adalar aynı (fid ve geometri)", set(ya) == set(ta) and ada_fark < 0.05, f"{ada_fark:.3f}")


def _katmanlar_ve_eski(fid):
    from pln3113_nip.core.mpyy_road import profil_alanlardan, yari_genislik
    from pln3113_nip.maptools.yol_agi_izleyici import _katmanlar
    k = _katmanlar()
    f = next(f for f in k[0].getFeatures() if f.id() == fid)
    return k, {fid: (QgsGeometry(f.geometry()), yari_genislik(profil_alanlardan(f)))}


def _orta_dikey(cizgi):
    dikey = sorted((f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"
                    and f.geometry().boundingBox().width() < 1), key=lambda f: f.geometry().boundingBox().xMinimum())
    return dikey[len(dikey) // 2]


def test_yerel_tam(tmpdir):
    from pln3113_nip.core.mpyy_road import yol_agini_yerel_kur
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    n = 4
    uzun = (n - 1) * ARALIK + 100
    for senaryo in ("bükme", "silme", "enkesit"):
        print(f"Yerel kurma = tam kurma: {senaryo}")
        alan, cizgi, _ = _izgara(tmpdir, f"yerel_{n}_{senaryo}", n)
        hedef = _orta_dikey(cizgi)
        k, eski = _katmanlar_ve_eski(hedef.id())
        c = hedef.geometry().boundingBox().xMinimum() - X0
        cizgi.startEditing()
        if senaryo == "bükme":
            cizgi.changeGeometry(hedef.id(), _line([(c, -50), (c + 20, 50 + 1.5 * ARALIK), (c, uzun)]))
        elif senaryo == "silme":
            cizgi.deleteFeature(hedef.id())
        else:
            cizgi.changeAttributeValue(hedef.id(), cizgi.fields().indexOf("SagKaldirimGenisligi"), 5.0)
        cizgi.commitChanges()
        s = yol_agini_yerel_kur(k[0], k[1], k[2], eski, k[3], k[4], k[5])
        _ok(f"{senaryo}: yalnız pencere kuruldu (ağın yarısından küçük)", s["yerel"] and not s["hata"],
            str({a: v for a, v in s.items() if a != "hata"}))
        yerel = _anlik(alan, cizgi)
        yol_agini_guncelle()
        _karsilastir(senaryo, yerel, _anlik(alan, cizgi))


def test_izleyici(tmpdir):
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici

    print("Canlı izleyici değişen aksın çevresini kurar")
    alan, cizgi, _ = _izgara(tmpdir, "izleyici", 4)
    izleyici = YolAgiIzleyici(gecikme_ms=100)
    gelen, hatalar = [], []
    izleyici.guncellendi.connect(gelen.append)
    izleyici.hata.connect(hatalar.append)
    izleyici.etkin(True)
    hedef = _orta_dikey(cizgi)
    c = hedef.geometry().boundingBox().xMinimum() - X0
    uzun = 3 * ARALIK + 100
    cizgi.startEditing()
    cizgi.beginEditCommand("düğüm taşı")
    cizgi.changeGeometry(hedef.id(), _line([(c, -50), (c - 15, 50 + 1.5 * ARALIK), (c, uzun)]))
    cizgi.endEditCommand()
    dongu = QEventLoop()
    QTimer.singleShot(3000, dongu.quit)
    dongu.exec()
    _ok("izleyici bir kez ve yerel kurdu", len(gelen) == 1 and gelen[0].get("yerel") and not hatalar,
        str([{a: v for a, v in g.items() if a != "hata"} for g in gelen]) + str(hatalar))
    nokta = QgsGeometry.fromPointXY(QgsPointXY(X0 + c - 15, Y0 + 50 + 1.5 * ARALIK))
    platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    eski_yer = QgsGeometry.fromPointXY(QgsPointXY(X0 + c + 3, Y0 + 50 + 1.5 * ARALIK))
    _ok("platform yeni aksı izler, eski yerinde platform kalmaz",
        platform.contains(nokta) and not platform.contains(eski_yer))
    # Geri al: aks eski haline, ağ da onu izler. Birleşik şemada ada kenarları aksla aynı
    # katmanda olduğu için yığının üstünde önce ağ güncellemesinin adımı vardır.
    gelen.clear()
    for _ in range(3):
        cizgi.undoStack().undo()
        if cizgi.getFeature(hedef.id()).geometry().equals(hedef.geometry()):
            break
    dongu = QEventLoop()
    QTimer.singleShot(3000, dongu.quit)
    dongu.exec()
    platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    _ok("geri alınınca ağ da eski haline döner", len(gelen) == 1 and gelen[0].get("yerel")
        and platform.contains(eski_yer) and not platform.contains(nokta), str(len(gelen)))
    izleyici.etkin(False)
    cizgi.rollBack()


def test_refujlu_ag(tmpdir):
    import pln3113_nip.core.mpyy_road as m

    print("Refüjlü yollardan döndürülmüş ağ: kavşak kutusu bölünmez")
    kararlar = []
    asil = m.kavsak_yuvarla

    def izle(*args):
        sonuc = asil(*args)
        kararlar.append((sonuc["kose"], sonuc["bordur"], sonuc["reddedilen"]))
        return sonuc
    m.kavsak_yuvarla = izle
    try:
        enkesit = {"SolSeritSayisi": 2, "SagSeritSayisi": 2, "SeritGenisligi": 3.5, "RefujGenisligi": 2.5,
                   "SolKaldirimGenisligi": 4.75, "SagKaldirimGenisligi": 4.0}
        # 17° döndürülmüş ağda v1.4.0 kutuyu çatlaktan bölüyordu: 12 kavşaktan 6'sında
        # bordür köşelerinin yarısı yuvarlanmıyordu.
        _izgara(tmpdir, "refujlu", 3, enkesit, aci=17.0)
    finally:
        m.kavsak_yuvarla = asil
    _ok("9 kavşak, her birinde 4 ada köşesi ve 4 bordür köşesi", len(kararlar) == 9
        and all(k == (4, 4, 0) for k in kararlar), str(sorted(kararlar)))


def test_buyuk_ag(tmpdir):
    from pln3113_nip.core.mpyy_road import yol_agini_yerel_kur

    print("Büyük ağ: 16 aks, 64 kavşak")
    alan, cizgi, tam = _izgara(tmpdir, "buyuk", 8)
    # Önceki sürüm 18 s sürüyordu: her kavşakta bütün ağı kaplayan birleşik taşıt yolu yeniden
    # tamponlanıyor, nesneler Kontrol sanal alanıyla birlikte okunuyordu.
    _ok("tam kurma 10 s'den kısa", tam < 10.0, f"{tam:.2f} s")
    hedef = _orta_dikey(cizgi)
    k, eski = _katmanlar_ve_eski(hedef.id())
    c = hedef.geometry().boundingBox().xMinimum() - X0
    cizgi.startEditing()
    cizgi.changeGeometry(hedef.id(), _line([(c, -50), (c + 20, 50 + 3.5 * ARALIK), (c, 7 * ARALIK + 100)]))
    cizgi.commitChanges()
    basla = time.perf_counter()
    s = yol_agini_yerel_kur(k[0], k[1], k[2], eski, k[3], k[4], k[5])
    yerel = time.perf_counter() - basla
    # Ağ boyunca tek parça olan taşıt yolu pencere sınırında yeniden birleştiği için süre
    # kavşak sayısıyla orantılı düşmez; kurulan kavşaklar ve süre ayrı denetlenir.
    _ok("bir aks bükülünce yalnız çevresi kurulur: 64 kavşağın yarısından azı, tam kurmadan kısa",
        s["yerel"] and s["kavsak"] < 32 and yerel < tam, f"yerel {yerel:.2f} s, tam {tam:.2f} s, {s['kavsak']} kavşak")


def test_resmi_sema(tmpdir):
    from pln3113_nip.core.mpyy_road import profil_alanlardan, yari_genislik
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import (ada_fonksiyonlari, adalari_tabloya_tasi, adalari_uret,
                                                      imar_adalari_katmani)
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Resmî şema: ara katman, fonksiyon tablosuna taşıma, canlı ağ")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "resmi_ag.gpkg")
    create_nip_workspace(gpkg)
    load_nip_layers(gpkg, project=project)
    yo = find_mpyy_layer("Yolorta", project)
    alanlar = yo.fields()
    uzun = 2 * ARALIK + 100
    yo.startEditing()
    for i in range(3):
        c = 50 + i * ARALIK
        for pts in ([(-50, c), (uzun, c)], [(c, -50), (c, uzun)]):
            yo.addFeature(QgsVectorLayerUtils.createFeature(yo, _line(pts), {alanlar.indexOf("YolTip"): "2DereceYol"}))
    yo.commitChanges()
    yol_agini_guncelle()
    s1 = adalari_uret()
    ara = imar_adalari_katmani(project, olustur=False)
    _ok("adalar tek ara katmana yazılır ve seçili gelir", ara is not None and s1["eklenen"] == 4
        and ara.featureCount() == 4 and len(ara.selectedFeatureIds()) == 4, str(s1["eklenen"]))
    s2 = adalari_uret()
    _ok("ikinci kez: aynı ara katman, yeni ada yok", s2["eklenen"] == 0 and s2["katman"] is ara
        and len([k for k in project.mapLayers().values() if k.name() == ara.name()]) == 1, str(s2["eklenen"]))

    satir = next(s for s in ada_fonksiyonlari() if s["mpyy_tur"] == "GelismeKonut" and json_kos(s))
    konut = find_mpyy_layer("GelismeKonut", project)
    once = konut.featureCount()
    sol_alt = sorted(ara.getFeatures(), key=lambda f: (f.geometry().centroid().asPoint().x(),
                                                        f.geometry().centroid().asPoint().y()))[:2]
    sonuc = adalari_tabloya_tasi(satir["fonksiyon"], project, [f.id() for f in sol_alt])
    yeni = [f for f in konut.getFeatures()][once:]
    kod, deger = next(iter(json_kos(satir).items()))
    _ok(f"iki ada '{satir['fonksiyon']}' olarak GelismeKonut tablosuna taşındı ({kod} = {deger})",
        sonuc["tasinan"] == 2 and len(yeni) == 2 and all(str(f[kod]) == str(deger) for f in yeni)
        and ara.featureCount() == 2 and not konut.isEditable(), f"{len(yeni)} {[str(f[kod]) for f in yeni]}")
    _ok("taşınan adalar yeniden üretilmez", adalari_uret()["eklenen"] == 0)

    # Orta dikey aks bükülür: GelismeKonut tablosundaki ve ara katmandaki adalar yeni bloğa uyar.
    hedef = sorted((f for f in yo.getFeatures() if f.geometry().boundingBox().width() < 1),
                   key=lambda f: f.geometry().boundingBox().xMinimum())[1]
    eski = {hedef.id(): (QgsGeometry(hedef.geometry()), yari_genislik(profil_alanlardan(hedef)))}
    c = hedef.geometry().boundingBox().xMinimum() - X0
    yo.startEditing()
    yo.changeGeometry(hedef.id(), _line([(c, -50), (c + 15, 50 + 0.5 * ARALIK), (c, uzun)]))
    yo.commitChanges()
    konut_once = {f.id(): f.geometry().area() for f in konut.getFeatures()}
    s = yol_agini_guncelle(eski=eski)
    konut_sonra = {f.id(): f.geometry().area() for f in konut.getFeatures()}
    degisen = [i for i in konut_once if abs(konut_once[i] - konut_sonra.get(i, 0)) > 1.0]
    platform = QgsGeometry.unaryUnion([f.geometry() for f in find_mpyy_layer("DigerYolNesneleri", project).getFeatures()])
    cakisma = sum(f.geometry().intersection(platform).area() for k in (konut, ara) for f in k.getFeatures())
    _ok("aks bükülünce fonksiyon tablosundaki ada yeni bloğa uyar, adalar platformla çakışmaz",
        s["guncellenen_ada"] >= 2 and len(degisen) >= 1 and cakisma < 0.05 and not konut.isEditable(),
        f"{ {a: v for a, v in s.items() if a != 'hata'} } değişen {len(degisen)} çakışma {cakisma:.3f}")
    project.clear()


def json_kos(satir):
    import json
    return json.loads(satir["kosullar"])


def run_all(tmpdir):
    test_resmi_sema(tmpdir)
    test_yerel_tam(tmpdir)
    test_izleyici(tmpdir)
    test_refujlu_ag(tmpdir)
    test_buyuk_ag(tmpdir)
    QgsProject.instance().clear()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-yolagi-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-yolagi-")
    try:
        return run_all(tmpdir)
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmpdir, ignore_errors=True)
        if owns:
            app.exitQgis()
        profile.cleanup()


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
