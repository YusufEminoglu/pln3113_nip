# -*- coding: utf-8 -*-
"""QGIS değer testleri: yol ağının yeniden kurulması (birleşik MPYY şeması).

- Yerel yeniden kurma (yalnız değişen aksın çevresi) tam kurmayla aynı platformu, ada
  kenarlarını ve adaları verir: aks bükülünce, silinince, enkesiti değişince.
- Canlı izleyici aks düzenlenince yerel kurmayı kullanır.
- Refüjlü yollardan kurulan ağda kavşak kutusu bölünmez, her kavşakta dört bordür köşesi.
- Büyük ağda süre: 16 aks, 64 kavşak.
- Yollar düğümden düğüme parçalıdır; yolun böldüğü ada ayrı satırlara bölünür.
- Yol genişlik sembolü: otomatik atama, elle ekle/kaldır, bölmede korunması, göster/gizle.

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


def _orta_dikey(cizgi, satir=1.5):
    """Ortadaki dikey yolun iki kavşak arasındaki parçası (yollar düğümden düğüme parçalıdır):
    ``satir`` yüksekliğinden (ARALIK biriminde) geçen parça. Dönüş: (nesne, x, alt y, üst y)."""
    dikey = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta" and f.geometry().boundingBox().width() < 1]
    xler = sorted({round(f.geometry().boundingBox().xMinimum() - X0, 3) for f in dikey})
    c = xler[len(xler) // 2]
    y = 50 + satir * ARALIK
    f = next(f for f in dikey if abs(f.geometry().boundingBox().xMinimum() - X0 - c) < 1e-3
             and f.geometry().boundingBox().yMinimum() - Y0 < y < f.geometry().boundingBox().yMaximum() - Y0)
    b = f.geometry().boundingBox()
    return f, c, b.yMinimum() - Y0, b.yMaximum() - Y0


def test_yerel_tam(tmpdir):
    from pln3113_nip.core.mpyy_road import yol_agini_yerel_kur
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    n = 4
    for senaryo in ("bükme", "silme", "enkesit", "cep"):
        print(f"Yerel kurma = tam kurma: {senaryo}")
        alan, cizgi, _ = _izgara(tmpdir, f"yerel_{n}_{senaryo}", n)
        hedef, c, y1, y2 = _orta_dikey(cizgi)
        if senaryo == "cep":  # alttaki yatay yolun batı ucundaki parça (çıkmaz uç)
            hedef = next(f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"
                         and abs(f.geometry().boundingBox().xMinimum() - X0 + 50) < 1e-3
                         and abs(f.geometry().boundingBox().yMinimum() - Y0 - 50) < 1e-3)
        k, eski = _katmanlar_ve_eski(hedef.id())
        cizgi.startEditing()
        if senaryo == "bükme":  # iki kavşak arasındaki parçanın ortası kaydırılır
            cizgi.changeGeometry(hedef.id(), _line([(c, y1), (c + 20, 50 + 1.5 * ARALIK), (c, y2)]))
        elif senaryo == "silme":
            cizgi.deleteFeature(hedef.id())
        elif senaryo == "cep":
            cizgi.changeAttributeValue(hedef.id(), cizgi.fields().indexOf("DonusCebi"), 9.0)
        else:
            cizgi.changeAttributeValue(hedef.id(), cizgi.fields().indexOf("SagKaldirimGenisligi"), 5.0)
        cizgi.commitChanges()
        s = yol_agini_yerel_kur(k[0], k[1], k[2], eski, k[3], k[4], k[5])
        _ok(f"{senaryo}: yalnız pencere kuruldu (ağın yarısından küçük)", s["yerel"] and not s["hata"],
            str({a: v for a, v in s.items() if a != "hata"}))
        yerel = _anlik(alan, cizgi)
        yol_agini_guncelle()
        _karsilastir(senaryo, yerel, _anlik(alan, cizgi))


def test_izleyici_iki_plan(tmpdir):
    """Projede iki plan varken izlenen planın katmanları kaldırılınca izleyici kalan plana geçer;
    kapatılınca proje sinyallerinden çözülür."""
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici

    print("İki planlı projede canlı izleyici")
    project = QgsProject.instance()
    _izgara(tmpdir, "iki_plan_a", 2)
    ikinci = os.path.join(tmpdir, "iki_plan_b.gpkg")
    create_nip_workspace(ikinci, schema_type="mpyy_birlesik")
    load_nip_layers(ikinci, project=project)
    izleyici = YolAgiIzleyici(gecikme_ms=100)
    izleyici.etkin(True)

    def dosya(k):
        return os.path.normcase(k.source().split("|")[0]) if k is not None else None
    ilk = dosya(izleyici._katman)
    # Kaldırılan planda bekleyen aks değişikliği (zamanlayıcı dolmadan plan kaldırıldı) öbür planda kurma yaptırmaz.
    gelen = []
    izleyici.guncellendi.connect(gelen.append)
    izleyici._degisen = {1: None}
    izleyici._zamanlayici.start()
    project.removeMapLayers([k.id() for k in project.mapLayers().values() if dosya(k) == ilk])
    dongu = QEventLoop()
    QTimer.singleShot(300, dongu.quit)
    dongu.exec()
    sonra = dosya(izleyici._katman)
    _ok("izlenen plan kaldırılınca izleyici öbür plana bağlanır", ilk is not None and sonra is not None and sonra != ilk,
        f"{ilk} -> {sonra}")
    _ok("kaldırılan planın bekleyen değişikliği öbür planda ağ kurdurmaz", not gelen and not izleyici._degisen,
        f"{len(gelen)} kurma, bekleyen {izleyici._degisen}")
    izleyici.etkin(False)
    _ok("kapatılan izleyici katmandan ve projeden çözülür", izleyici._katman is None)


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
    hedef, c, y1, y2 = _orta_dikey(cizgi)
    cizgi.startEditing()
    cizgi.beginEditCommand("düğüm taşı")
    cizgi.changeGeometry(hedef.id(), _line([(c, y1), (c - 15, 50 + 1.5 * ARALIK), (c, y2)]))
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


def test_tek_adimda_geri_al(tmpdir):
    """Bir Ctrl+Z aksı, platformu ve adaları birlikte geri alır; yineleme de birlikte."""
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici

    def bekle(ms=1500):
        dongu = QEventLoop()
        QTimer.singleShot(ms, dongu.quit)
        dongu.exec()

    def durum():
        platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures()
                                           if f["mpyy_tur"] == "DigerYolNesneleri"])
        adalar = sorted(round(f.geometry().area(), 1) for f in alan.getFeatures() if not f["mpyy_tur"])
        return platform, adalar, QgsGeometry(cizgi.getFeature(hedef.id()).geometry())

    print("Tek adımda geri alma (aks + yol ağı)")
    alan, cizgi, _ = _izgara(tmpdir, "geri", 4)
    izleyici = YolAgiIzleyici(gecikme_ms=100)
    gelen, hatalar = [], []
    izleyici.guncellendi.connect(gelen.append)
    izleyici.hata.connect(hatalar.append)
    izleyici.etkin(True)
    hedef, c, y1, y2 = _orta_dikey(cizgi)
    alan.startEditing()
    cizgi.startEditing()
    once = durum()
    cizgi.beginEditCommand("düğüm taşı")
    cizgi.changeGeometry(hedef.id(), _line([(c, y1), (c - 15, 50 + 1.5 * ARALIK), (c, y2)]))
    cizgi.endEditCommand()
    bekle()
    sonra = durum()
    _ok("aks taşınınca ağ bir kez kurulur", len(gelen) == 1 and not hatalar
        and not sonra[0].equals(once[0]), str(hatalar))
    gelen.clear()
    cizgi.undoStack().undo()  # tek Ctrl+Z (yığının üstündeki ağ adımı)
    bekle(800)
    geri = durum()
    fark = geri[0].symDifference(once[0]).area()
    _ok("tek Ctrl+Z: aks, platform ve adalar eski haline döner, ağ yeniden kurulmaz",
        geri[2].equals(once[2]) and fark < 0.01 and geri[1] == once[1] and not gelen and not alan.undoStack().canUndo(),
        f"aks {geri[2].equals(once[2])} fark {fark:.3f} ada {geri[1] == once[1]} kurma {len(gelen)}")
    cizgi.undoStack().redo()  # tek Ctrl+Y
    bekle(800)
    ileri = durum()
    fark = ileri[0].symDifference(sonra[0]).area()
    _ok("tek Ctrl+Y: aks ve ağ birlikte yinelenir", ileri[2].equals(sonra[2]) and fark < 0.01
        and ileri[1] == sonra[1] and not gelen, f"aks {ileri[2].equals(sonra[2])} fark {fark:.3f} kurma {len(gelen)}")
    alan.undoStack().undo()  # öbür katmandan Ctrl+Z da hepsini geri alır
    bekle(800)
    geri = durum()
    _ok("Alanlar katmanında Ctrl+Z da aksı ve ağı birlikte geri alır", geri[2].equals(once[2])
        and geri[0].symDifference(once[0]).area() < 0.01 and not gelen, str(len(gelen)))
    izleyici.etkin(False)
    cizgi.rollBack()
    alan.rollBack()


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
    hedef, c, y1, y2 = _orta_dikey(cizgi, 3.5)
    k, eski = _katmanlar_ve_eski(hedef.id())
    cizgi.startEditing()
    cizgi.changeGeometry(hedef.id(), _line([(c, y1), (c + 20, 50 + 3.5 * ARALIK), (c, y2)]))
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
    from pln3113_nip.maptools.mpyy_road_tool import (ada_fonksiyonlari, adalara_fonksiyon_ver, adalari_uret,
                                                      imar_adalari_katmani)
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Resmî şema: adalar kendiliğinden, fonksiyon verince tabloya geçer, canlı ağ")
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
    s0 = yol_agini_guncelle()
    ara = imar_adalari_katmani(project, olustur=False)
    _ok("ağ kurulunca kapanan 4 blok kendiliğinden ada olur (ara katmanda)", ara is not None
        and s0["yeni_ada"] == 4 and ara.featureCount() == 4, str(s0.get("yeni_ada")))
    s2 = adalari_uret()
    _ok("Ada Kenarlarından Adaları Oluştur: aynı ara katman, yeni ada yok", s2["eklenen"] == 0 and s2["katman"] is ara
        and len([k for k in project.mapLayers().values() if k.name() == ara.name()]) == 1, str(s2["eklenen"]))
    _ok("yeniden kurmak adaları çoğaltmaz", yol_agini_guncelle()["yeni_ada"] == 0 and ara.featureCount() == 4)

    satir = next(s for s in ada_fonksiyonlari() if s["mpyy_tur"] == "GelismeKonut" and json_kos(s))
    konut = find_mpyy_layer("GelismeKonut", project)
    once = konut.featureCount()
    sol_alt = sorted(ara.getFeatures(), key=lambda f: (f.geometry().centroid().asPoint().x(),
                                                        f.geometry().centroid().asPoint().y()))[:2]
    ara.selectByIds([f.id() for f in sol_alt])
    sonuc = adalara_fonksiyon_ver(satir["fonksiyon"], project)
    yeni = [f for f in konut.getFeatures()][once:]
    kod, deger = next(iter(json_kos(satir).items()))
    _ok(f"seçili iki adaya '{satir['fonksiyon']}' verilince GelismeKonut tablosuna geçer ({kod} = {deger})",
        sonuc["ada"] == 2 and len(yeni) == 2 and all(str(f[kod]) == str(deger) for f in yeni)
        and ara.featureCount() == 2 and not konut.isEditable(), f"{len(yeni)} {[str(f[kod]) for f in yeni]}")
    _ok("fonksiyonu verilen adalar yeniden üretilmez", adalari_uret()["eklenen"] == 0
        and yol_agini_guncelle()["yeni_ada"] == 0)
    # Fonksiyonu değiştirmek: konut adalarından biri parka döner, tablodan tabloya geçer.
    park_satir = next(s for s in ada_fonksiyonlari() if s["mpyy_tur"] == "AcikYesilAlan")
    park = find_mpyy_layer("AcikYesilAlan", project)
    park_once = park.featureCount()
    konut.selectByIds([yeni[0].id()])
    adalara_fonksiyon_ver(park_satir["fonksiyon"], project)
    konut.removeSelection()
    _ok(f"fonksiyon değişince ada GelismeKonut'tan AcikYesilAlan'a geçer ('{park_satir['fonksiyon']}')",
        konut.featureCount() == once + 1 and park.featureCount() == park_once + 1,
        f"{konut.featureCount()} {park.featureCount()}")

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
    cakisma += sum(f.geometry().intersection(platform).area() for f in park.getFeatures())
    _ok("aks bükülünce fonksiyon tablosundaki ada yeni bloğa uyar, adalar platformla çakışmaz",
        s["guncellenen_ada"] >= 2 and len(degisen) >= 1 and cakisma < 0.05 and not konut.isEditable(),
        f"{ {a: v for a, v in s.items() if a != 'hata'} } değişen {len(degisen)} çakışma {cakisma:.3f}")
    project.clear()


def test_birlesik_fonksiyon(tmpdir):
    from pln3113_nip.maptools.mpyy_road_tool import ada_fonksiyonlari, adalara_fonksiyon_ver

    print("Birleşik şema: seçili adalara fonksiyon ver")
    alan, cizgi, _ = _izgara(tmpdir, "fonksiyon", 3)
    adalar = [f for f in alan.getFeatures() if not f["mpyy_tur"]]
    _ok("ağ kurulunca 4 fonksiyonsuz ada", len(adalar) == 4, str(len(adalar)))
    satir = next(s for s in ada_fonksiyonlari() if s["mpyy_tur"] == "GelismeKonut" and json_kos(s))
    kod, deger = next(iter(json_kos(satir).items()))
    alan.selectByIds([f.id() for f in adalar[:2]])
    sonuc = adalara_fonksiyon_ver(satir["fonksiyon"])
    secilen = [alan.getFeature(f.id()) for f in adalar[:2]]
    _ok("iki adaya fonksiyon, tür, üst grup, alt sınıf ve kod yazıldı; katman kaydedildi",
        sonuc["ada"] == 2 and not alan.isEditable()
        and all(f["fonksiyon"] == satir["fonksiyon"] and f["mpyy_tur"] == "GelismeKonut"
                and f["ust_grup"] == satir["detay_sinifi"] and str(f[kod]) == str(deger) for f in secilen),
        str([(f["mpyy_tur"], str(f[kod])) for f in secilen]))
    alan.selectByIds([f.id() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"][:1])
    try:
        adalara_fonksiyon_ver(satir["fonksiyon"])
        hata = ""
    except ValueError as exc:
        hata = str(exc)
    _ok("yol platformu seçiliyse fonksiyon verilmez", "seçili ada yok" in hata, hata)
    alan.removeSelection()


def test_uclari_bagla():
    from pln3113_nip.core.mpyy_road import uclari_bagla

    print("Yol Çiz: uçlar aksa bağlanır")
    yatay = _line([(0, 0), (200, 0)])

    def uc(aks):
        return QgsPointXY(aks.asPolyline()[0])

    for ad, y, beklenen in (("0,3 m kala biten uç aksa birleşir", 0.3, 0.0),
                            ("1,5 m kısa kalan uç aksa uzatılır", 1.5, 0.0),
                            ("3 m uzaktaki uç değişmez", 3.0, 3.0),
                            ("aksın üzerindeki uç değişmez", 0.0, 0.0)):
        aks, notlar = uclari_bagla(_line([(100, y), (100, 80)]), [yatay])
        _ok(ad, abs(uc(aks).y() - Y0 - beklenen) < 1e-6 and abs(uc(aks).x() - X0 - 100) < 1e-6
            and (bool(notlar) == (0 < y < 3)), f"{uc(aks).y() - Y0:.3f} {notlar}")
    aks, notlar = uclari_bagla(_line([(200.3, 0.2), (200.3, 80)]), [yatay])
    _ok("aks ucuna 0,4 m yakın uç o uca birleşir (L köşe)",
        uc(aks).distance(QgsPointXY(X0 + 200, Y0)) < 1e-6, str(notlar))
    aks, notlar = uclari_bagla(_line([(150, -0.4), (150, 0.4)]), [yatay])
    _ok("aksı kesen kısa parça (iki ucu da 0,5 m içinde) iki ucu aksın üzerine taşımaz",
        aks.length() > 0.1, f"{aks.length():.3f} {notlar}")


def test_yakalama(tmpdir):
    from qgis.gui import QgsMapCanvas
    from qgis.PyQt.QtCore import QSize
    from pln3113_nip.core.mpyy_road import YolProfili
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci

    print("Yol Çiz: yalnız Yolorta'ya yakalama, Shift ile açı kilidi")
    alan, cizgi, _ = _izgara(tmpdir, "yakalama", 2)
    canvas = QgsMapCanvas()
    canvas.resize(QSize(1000, 1000))
    canvas.setDestinationCrs(cizgi.crs())
    canvas.setLayers([cizgi, alan])
    canvas.setExtent(_line([(0, 0), (100, 100)]).boundingBox())  # 1 piksel ≈ 0,1 m
    canvas.refresh()

    class _Bar:
        def __getattr__(self, _ad):
            return lambda *a, **k: None

    class _Iface:
        def mapCanvas(self):
            return canvas

        def messageBar(self):
            return _Bar()

    class _Olay:
        def __init__(self, x, y):
            p = canvas.getCoordinateTransform().transform(QgsPointXY(X0 + x, Y0 + y))
            from qgis.PyQt.QtCore import QPoint
            self._p = QPoint(int(round(p.x())), int(round(p.y())))

        def pos(self):
            return self._p

    arac = MpyyYolCizimAraci(_Iface(), YolProfili())
    arac.activate()
    # Offscreen tuval çizilmez; QGIS çizilmemiş nesnelere yakalamayı varsayılan olarak kapatır.
    arac._yakalama.setEnableSnappingForInvisibleFeature(True)
    # Yatay aks y = 50; kaldırımın dış kenarı (ada kenarı) y = 50 + 5,5.
    m = arac._eslesme(_Olay(30, 51.0))
    _ok("aksa 1 m yakın imleç aksa yakalanır", m.isValid() and abs(m.point().y() - Y0 - 50) < 1e-6,
        str(m.point().y() - Y0 if m.isValid() else None))
    m = arac._eslesme(_Olay(30, 55.5))
    _ok("ada kenarı / bordür üzerindeki imleç ona yakalanmaz (aks 5,5 m uzakta)", not m.isValid(),
        str(m.point().y() - Y0 if m.isValid() else None))
    m = arac._eslesme(_Olay(50.5, 50.4))
    _ok("kavşakta aksların kesişimine ya da köşesine yakalanır",
        m.isValid() and m.point().distance(QgsPointXY(X0 + 50, Y0 + 50)) < 1e-6,
        str((m.point().x() - X0, m.point().y() - Y0) if m.isValid() else None))
    arac.noktalar = [QgsPointXY(X0 + 20, Y0 + 50)]
    arac._ilk_yon = 0.0
    kilitli = arac._kilitle(QgsPointXY(X0 + 22, Y0 + 70), m.__class__())
    _ok("Shift: 84°'lik parça aksa dik (90°) kilitlenir", abs(kilitli.x() - X0 - 20) < 1e-6
        and kilitli.y() > Y0 + 60, f"{kilitli.x() - X0:.3f}, {kilitli.y() - Y0:.3f}")
    # Gerçek tıklamalar: ilk nokta aksın kenarına (açı kilidi yönü kenardan), Shift'li ikinci nokta
    from qgis.gui import QgsMapMouseEvent
    from qgis.PyQt.QtCore import QEvent, Qt

    def tikla(x, y, shift=False):
        olay = _Olay(x, y)
        kip = Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier
        e = QgsMapMouseEvent(canvas, QEvent.Type.MouseButtonPress, olay.pos(), Qt.MouseButton.LeftButton,
                             Qt.MouseButton.LeftButton, kip)
        arac.canvasPressEvent(e)
    arac.noktalar = []
    tikla(30, 50.4)
    tikla(33, 80, shift=True)
    _ok("kenara tıklanan ilk nokta aksa oturur, Shift'li ikinci nokta aksa dik kilitlenir (hata vermez)",
        len(arac.noktalar) == 2 and abs(arac.noktalar[0].y() - Y0 - 50) < 1e-6
        and abs(arac.noktalar[1].x() - arac.noktalar[0].x()) < 1e-6,
        str([(round(p.x() - X0, 3), round(p.y() - Y0, 3)) for p in arac.noktalar]))
    # Yolu yazınca yeni aks ve kestiği akslar kesişimlerde bölünür.
    arac.noktalar = [QgsPointXY(X0 + 125, Y0 - 50), QgsPointXY(X0 + 125, Y0 + 250)]
    arac._bitir()
    yollar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"]
    _ok("Yol Çiz: yazılan yol ve kestiği iki yatay aks düğümlerde bölünür (düğümde dört parça)",
        all(sum(1 for f in yollar if f.geometry().distance(QgsGeometry.fromPointXY(QgsPointXY(X0 + 125, Y0 + y))) < 1e-6)
            == 4 for y in (50, 200)) and not _ic_kesisim([f.geometry() for f in yollar]), str(len(yollar)))
    arac.deactivate()
    canvas.setLayers([])


class _Bar:
    def __init__(self):
        self.log = []

    def __getattr__(self, ad):
        return lambda *a, **k: self.log.append((ad, a))


def _iface():
    from qgis.gui import QgsMapCanvas
    canvas = QgsMapCanvas()
    bar = _Bar()

    class _Iface:
        def mapCanvas(self):
            return canvas

        def messageBar(self):
            return bar

        def mainWindow(self):  # noqa: N802
            return None
    return _Iface()


def test_kavsak_tasi(tmpdir):
    from pln3113_nip.core.mpyy_road import tasima_hedefleri
    from pln3113_nip.maptools.kavsak_tasi_tool import KavsakTasimaAraci
    from pln3113_nip.maptools.yol_agi_izleyici import _katmanlar, yol_agini_guncelle

    print("Kavşak / Aks Taşı")
    yatay, dikey = _line([(0, 100), (300, 100)]), _line([(100, 0), (100, 300)])
    tutamak, tur, hedefler = tasima_hedefleri({1: yatay, 2: dikey}, QgsPointXY(X0 + 101, Y0 + 99), 3.0)
    _ok("kavşağa tıklanınca iki aks kesişimde tutulur (düğüm eklenir)", tur == "kavsak" and len(hedefler) == 2
        and tutamak.distance(QgsPointXY(X0 + 100, Y0 + 100)) < 1e-6
        and all(g.constGet().nCoordinates() == 3 for _f, g, _n in hedefler), f"{tur} {len(hedefler)}")
    tutamak, tur, hedefler = tasima_hedefleri({1: yatay, 2: dikey}, QgsPointXY(X0 + 200, Y0 + 101), 3.0)
    _ok("aksın ortasına tıklanınca yalnız o aks, tıklanan yerde tutulur", tur == "aks" and len(hedefler) == 1
        and hedefler[0][0] == 1 and tutamak.distance(QgsPointXY(X0 + 200, Y0 + 100)) < 1e-6)

    alan, cizgi, _ = _izgara(tmpdir, "tasi", 3)
    ada_once = {f.id(): f.geometry().area() for f in alan.getFeatures() if not f["mpyy_tur"]}
    arac = KavsakTasimaAraci(_iface())
    arac.activate()
    orta = QgsPointXY(X0 + 50 + ARALIK, Y0 + 50 + ARALIK)  # 3 x 3 ağın ortadaki kavşağı
    akslar = arac._yakin_akslar(orta, 3.0)
    tutamak, tur, hedefler = tasima_hedefleri(akslar, orta, 3.0)
    yeni = QgsPointXY(orta.x() + 12, orta.y() - 9)
    s = arac.uygula((tutamak, tur, hedefler, {f: QgsGeometry(akslar[f]) for f, _g, _n in hedefler}), yeni)
    platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    ada_sonra = {f.id(): f.geometry().area() for f in alan.getFeatures() if not f["mpyy_tur"]}
    _ok("kavşak taşındı: dört aks parçası yeni düğümde buluşur, platform orada, 4 ada da yeni şekle uydu",
        s.get("guncellenen_ada") == 4 and platform.contains(QgsGeometry.fromPointXY(yeni))
        and sum(1 for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"
                and f.geometry().distance(QgsGeometry.fromPointXY(yeni)) < 1e-6) == 4
        and set(ada_sonra) == set(ada_once) and all(abs(ada_sonra[i] - ada_once[i]) > 10 for i in ada_once),
        str({a: v for a, v in s.items() if a != "hata"}))
    _ok("taşınan aks katmanı kaydedildi (düzenleme kipinde kalmadı)", not cizgi.isEditable())
    yerel = _anlik(alan, cizgi)
    yol_agini_guncelle()
    _karsilastir("kavşak taşıma", yerel, _anlik(alan, cizgi))
    # Aksın ortasından tutup kaydırma: yalnız o aks bükülür
    k = _katmanlar()
    nokta = QgsPointXY(X0 + 50 + 1.5 * ARALIK, Y0 + 50)  # alttaki yatay aksın iki kavşak arası
    akslar = arac._yakin_akslar(nokta, 3.0)
    tutamak, tur, hedefler = tasima_hedefleri(akslar, nokta, 3.0)
    s = arac.uygula((tutamak, tur, hedefler, {f: QgsGeometry(akslar[f]) for f, _g, _n in hedefler}),
                    QgsPointXY(nokta.x(), nokta.y() + 15))
    bukuk = [f for f in k[0].getFeatures() if f.geometry().distance(QgsGeometry.fromPointXY(
        QgsPointXY(nokta.x(), nokta.y() + 15))) < 1e-6]
    _ok("aksın ortası tutulup kaydırılınca aks oradan bükülür, ağ yerel kurulur", tur == "aks" and len(bukuk) == 1
        and s.get("yerel"), f"{tur} {len(bukuk)}")
    arac.deactivate()


def test_elle_cizilen_aks(tmpdir):
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici

    print("QGIS araçlarıyla çizilen Yolorta da plana dönüşür")
    alan, cizgi, _ = _izgara(tmpdir, "elle", 3)
    izleyici = YolAgiIzleyici(gecikme_ms=100)
    gelen = []
    izleyici.guncellendi.connect(gelen.append)
    izleyici.etkin(True)
    adalar_once = sum(1 for f in alan.getFeatures() if not f["mpyy_tur"])
    cizgi.startEditing()  # kullanıcı Çizgiler katmanında çizgi ekler (Yolorta varsayılanıyla)
    yeni = QgsVectorLayerUtils.createFeature(cizgi, _line([(50 + 0.5 * ARALIK, -50), (50 + 0.5 * ARALIK, 2 * ARALIK + 100)]),
                                             {cizgi.fields().indexOf("fonksiyon"): "İKİNCİ DERECE YOL"})
    cizgi.addFeature(yeni)
    dongu = QEventLoop()
    QTimer.singleShot(3000, dongu.quit)
    dongu.exec()
    nokta = QgsGeometry.fromPointXY(QgsPointXY(X0 + 50 + 0.5 * ARALIK + 2, Y0 + 50 + 0.5 * ARALIK))
    platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    adalar_sonra = sum(1 for f in alan.getFeatures() if not f["mpyy_tur"])
    _ok("elle eklenen aksın platformu kendiliğinden kurulur, böldüğü adalar ikiye ayrılır",
        len(gelen) == 1 and platform.contains(nokta) and adalar_sonra == adalar_once + 2,
        f"{[{a: v for a, v in g.items() if a != 'hata'} for g in gelen]} ada {adalar_once}->{adalar_sonra}")
    izleyici.etkin(False)
    cizgi.commitChanges()
    alan.commitChanges()


def test_kose_yaricapi(tmpdir):
    import sqlite3
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Kavşak köşe yarıçapı yolda saklanır")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "kose.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    cizgi = nb.birlesik_katman("cizgi", project)
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    yaricaplar = []
    asil = m.kavsak_yuvarla

    def izle(diger, ada, kavsak, r, kaldirim):
        yaricaplar.append(r)
        return asil(diger, ada, kavsak, r, kaldirim)
    m.kavsak_yuvarla = izle
    try:
        p = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=2.0, sag_kaldirim=2.0, kose_yaricapi=1.0)
        m.yol_ekle(_line([(0, 100), (300, 100)]), p, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
        m.yol_ekle(_line([(100, 0), (100, 300)]), p, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
        yazilan = sorted(f["KoseYaricapi"] for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta")
        cizim = list(yaricaplar)
        yaricaplar.clear()
        yol_agini_guncelle()
    finally:
        m.kavsak_yuvarla = asil
    _ok("Yol Çiz yarıçapı (1 m) Yolorta'ya yazılır, yeniden kurmada da 1 m kalır (önceden 8 m'ye dönüyordu)",
        yazilan == [1.0, 1.0] and cizim == [1.0] and yaricaplar == [1.0], f"{yazilan} {cizim} {yaricaplar}")
    project.clear()
    QgsApplication.processEvents()

    # Eski sürümle oluşturulmuş veritabanı: KoseYaricapi sütunu yok, yüklenince eklenir.
    eski = os.path.join(tmpdir, "kose_eski.gpkg")
    create_nip_workspace(eski, schema_type="mpyy_birlesik")
    con = sqlite3.connect(eski)
    con.execute("ALTER TABLE nip_cizgi DROP COLUMN KoseYaricapi")
    con.execute("ALTER TABLE nip_cizgi DROP COLUMN DonusCebi")
    con.commit()
    con.close()
    load_nip_layers(eski, project=project)
    cizgi = nb.birlesik_katman("cizgi", project)
    _ok("eski veritabanına KoseYaricapi ve DonusCebi sütunları eklenir, yeni Yolorta'da köşe varsayılanı 3 m",
        cizgi.fields().indexOf("KoseYaricapi") >= 0 and cizgi.fields().indexOf("DonusCebi") >= 0
        and QgsVectorLayerUtils.createFeature(cizgi, _line([(0, 0), (10, 0)]), {
            cizgi.fields().indexOf("fonksiyon"): "İKİNCİ DERECE YOL"})["KoseYaricapi"] == 3.0)
    project.clear()


def test_kaydirici():
    from qgis.PyQt.QtCore import QPoint, Qt
    from qgis.PyQt.QtTest import QTest
    from pln3113_nip.maptools.mpyy_road_panel import OlcuKaydirici

    print("Enkesit kaydırıcısı")
    olcu = OlcuKaydirici(0.0, 8.0, 0.25)
    olcu.resize(400, 40)
    olcu.show()
    olcu.ayarla(2.0)
    QgsApplication.processEvents()

    class _Tekerlek:
        yoksayildi = False

        def ignore(self):
            self.yoksayildi = True
    olay = _Tekerlek()
    olcu.kaydirici.clearFocus()
    olcu.kaydirici.wheelEvent(olay)
    olcu.kutu.wheelEvent(olay)
    _ok("seçili değilken tekerlek değeri değiştirmez, panel kayar", olay.yoksayildi and olcu.deger() == 2.0,
        f"{olcu.deger()}")
    k = olcu.kaydirici
    QTest.mouseClick(k, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(int(k.width() * 0.75), k.height() // 2))
    QgsApplication.processEvents()
    _ok("çubukta tıklanan yere gider (%75 -> ~6 m)", abs(olcu.deger() - 6.0) <= 0.5, f"{olcu.deger()}")
    olcu.close()


def test_sembol_birimleri():
    from qgis.core import Qgis
    from pln3113_nip.core import nip_birlesik as nb

    print("Semboller ve yazılar harita biriminde (1:5000 zemin metresi)")
    metre = Qgis.RenderUnit.MetersInMapUnits
    kagit = []

    def tara(sym, yol):
        for i in range(sym.symbolLayerCount()):
            k = sym.symbolLayer(i)
            t = k.layerType()
            if t in ("FontMarker", "SvgMarker", "SimpleMarker") and k.sizeUnit() != metre:
                kagit.append(f"{yol}:{t}")
            if t == "RasterFill" and k.sizeUnit() != metre:
                kagit.append(f"{yol}:{t}")
            if k.subSymbol():
                tara(k.subSymbol(), yol)
    for sinif in ("alan", "nokta"):
        for kural in nb.tam_renderer(sinif).rootRule().descendants():
            if kural.symbol():
                tara(kural.symbol(), kural.label())
    _ok("merkez sembolleri ve taramalar zemin metresinde (kâğıt biriminde kalan yok)", not kagit, str(kagit[:5]))

    def merkez_boyu(etiket):
        for kural in nb.tam_renderer("alan").rootRule().descendants():
            if kural.label() == etiket and kural.symbol():
                for i in range(kural.symbol().symbolLayerCount()):
                    k = kural.symbol().symbolLayer(i)
                    if k.layerType() == "CentroidFill":
                        return max(k.subSymbol().symbolLayer(j).size() for j in range(k.subSymbol().symbolLayerCount()))
        return None
    egitim, park = merkez_boyu("EĞİTİM ALANI"), merkez_boyu("PARK VE YEŞİL ALAN")
    _ok("NİP sembol büyüklüğü 7 mm (1:5000'de 35 m); PARK yazısı 3 mm yükseklikte (~15 m)",
        egitim is not None and abs(egitim - 35.0) < 1.0 and park is not None and abs(park - 15.0) < 1.0,
        f"eğitim {egitim}, park {park}")


def json_kos(satir):
    import json
    return json.loads(satir["kosullar"])


def _ic_kesisim(geomlar) -> list:
    """Bir parçayı içinden (iki parçanın da ucu olmayan yerde) kesen kesişim noktaları."""
    out = []
    for i, a in enumerate(geomlar):
        for b in geomlar[i + 1:]:
            if not a.boundingBox().intersects(b.boundingBox()) or not a.intersects(b):
                continue
            uclar = []
            for g in (a, b):
                pl = g.asMultiPolyline()[0] if g.isMultipart() else g.asPolyline()
                uclar += [QgsPointXY(pl[0]), QgsPointXY(pl[-1])]
            kesisim = a.intersection(b)  # geçici geometrinin köşeleri gezilirken silinmesin
            for v in list(kesisim.vertices()):
                p = QgsPointXY(v)
                if min(p.distance(u) for u in uclar) > 1e-3:
                    out.append((round(p.x() - X0, 2), round(p.y() - Y0, 2)))
    return out


def test_dugumden_dugume(tmpdir):
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.maptools.yol_agi_izleyici import _katmanlar, yol_agini_guncelle

    print("Düğümden düğüme yol parçaları ve adaların bölünmesi")
    alan, cizgi, _ = _izgara(tmpdir, "dugum", 3)
    yollar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"]
    _ok("3 x 3 ağ: 6 aks kesişimlerde 24 parçaya bölündü, hiçbir parça başka bir parçayı içinden kesmez",
        len(yollar) == 24 and not _ic_kesisim([f.geometry() for f in yollar]),
        f"{len(yollar)} {_ic_kesisim([f.geometry() for f in yollar])[:4]}")
    _ok("parçalar aksın niteliklerini taşır (fonksiyon, enkesit, ilk çizim)",
        all(f["fonksiyon"] == "İKİNCİ DERECE YOL" and f["SeritGenisligi"] == 3.5 and str(f["ilk_tarih"]) not in ("", "NULL", "None")
            for f in yollar))
    k = _katmanlar()
    _ok("ikinci kez bölmek bir şey değiştirmez", mr.dugumlerde_bol(k[0]) == {"bolunen": 0, "eklenen": 0})

    # Adalar: fonksiyonu verilmiş (bloğa bağlı) ada ve bloğa denk gelmeyen elle çizilmiş ada.
    adi = alan.fields().indexOf("Adi")
    t = next(f for f in alan.getFeatures() if not f["mpyy_tur"]
             and f.geometry().contains(QgsGeometry.fromPointXY(QgsPointXY(X0 + 125, Y0 + 125))))
    alan.startEditing()
    alan.changeAttributeValue(t.id(), adi, "T")
    elle = QgsVectorLayerUtils.createFeature(alan, QgsGeometry.fromRect(_line([(70, 260), (180, 330)]).boundingBox()),
                                             {adi: "K"})
    alan.addFeature(elle)
    alan.commitChanges()
    cizgi.startEditing()
    cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line([(125, -50), (125, 400)]),
                                                       {cizgi.fields().indexOf("fonksiyon"): "İKİNCİ DERECE YOL"}))
    cizgi.commitChanges()
    yol_agini_guncelle()
    t_ler = [f for f in alan.getFeatures() if f["Adi"] == "T"]
    k_ler = [f for f in alan.getFeatures() if f["Adi"] == "K"]
    _ok("yolun böldüğü ada iki ayrı ada olur, ikisi de niteliklerini taşır (tek satırda iki poligon değil)",
        len(t_ler) == 2 and all(not f.geometry().isMultipart() or len(f.geometry().asGeometryCollection()) == 1
                                for f in t_ler), str([(f.id(), round(f.geometry().area())) for f in t_ler]))
    _ok("elle çizilmiş ada da iki ayrı satıra bölünür",
        len(k_ler) == 2 and all(len(f.geometry().asGeometryCollection()) == 1 for f in k_ler),
        str([(f.id(), round(f.geometry().area())) for f in k_ler]))
    yollar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"]
    _ok("yeni aks ve kestiği yatay akslar da düğümlerde bölündü", not _ic_kesisim([f.geometry() for f in yollar])
        and sum(1 for f in yollar
                if f.geometry().distance(QgsGeometry.fromPointXY(QgsPointXY(X0 + 125, Y0 + 50))) < 1e-6) == 4,
        str(len(yollar)))
    return alan, cizgi


def test_bos_geometri_dizini():
    """QgsSpatialIndex'e boş geometrinin null kutusu QGIS 3.44'ü düşürür (1.30'da öğrenci çökmesi, ağ durumu
    görevi): kutuyla eklemeler guvenli_dizin'den geçer, ağ durumu boş aksları atlar."""
    from qgis.core import QgsRectangle, QgsSpatialIndex
    from pln3113_nip.core.guvenli_dizin import dizine_ekle, kutu_gecerli
    from pln3113_nip.maptools.yol_agi_izleyici import ag_durumu_geometrilerden

    print("Boş geometri ve uzamsal dizin")
    bos = QgsGeometry.fromWkt("LineString EMPTY")
    _ok("null, NaN ve aşırı büyük kutu geçersiz; sıfır genişlikli (düz yol) geçerli",
        not kutu_gecerli(bos.boundingBox()) and not kutu_gecerli(QgsRectangle(float("nan"), 0, 1, 1))
        and not kutu_gecerli(QgsRectangle(-1e308, -1e308, 1e308, 1e308))
        and kutu_gecerli(QgsRectangle(5, 0, 5, 100)))
    dizin = QgsSpatialIndex()
    eklenen = sum(dizine_ekle(dizin, i, (bos if i % 7 == 0 else _line([(i, 0), (i + 30, 1)])).boundingBox())
                  for i in range(3000))
    _ok("boş geometrili 3000 kutu dizine düşmeden eklenir, boşlar atlanır", eklenen == 3000 - 429, str(eklenen))
    akslar = [_line([(0, 0), (100, 0)]), _line([(50, -50), (50, 50)]), bos, QgsGeometry()]
    _ok("ağ durumu boş aksı atlar, bölünmemiş kesişimi yine bulur",
        "bölünmemiş" in (ag_durumu_geometrilerden(akslar) or ""), str(ag_durumu_geometrilerden(akslar)))


def test_eski_sembol_orani(tmpdir):
    """Eski sürümün kaydettiği stilde (çap 1,40) yol genişlik sembolü güncel orana döner; güncel stile dokunulmaz."""
    from pln3113_nip.core.yol_genislik_sembolu import CAP_ORANI, SEMBOL_ETIKETI, eski_orani_yenile, sembol_kurali_ekle
    _alan, cizgi, _ = _izgara(tmpdir, "eski_oran", 2)
    suzgec = "\"mpyy_tur\" = 'Yolorta'"
    sembol_kurali_ekle(cizgi, suzgec)

    def ifadeler():
        kural = next(k for k in cizgi.renderer().rootRule().children() if k.label() == SEMBOL_ETIKETI)
        sym = kural.symbol()
        return [sym.symbolLayer(i) for i in range(sym.symbolLayerCount())
                if hasattr(sym.symbolLayer(i), "geometryExpression")]
    guncel, eski = f"* {CAP_ORANI})", "* 1.4)"
    _ok("güncel stil yenilenmez", not eski_orani_yenile(cizgi, suzgec))
    for sl in ifadeler():
        sl.setGeometryExpression(sl.geometryExpression().replace(guncel, eski))
    _ok("düzenek: sembol eski oranda", all(eski in sl.geometryExpression() for sl in ifadeler()))
    _ok("eski oran güncel orana çevrilir, tek kural kalır",
        eski_orani_yenile(cizgi, suzgec)
        and all(guncel in sl.geometryExpression() and eski not in sl.geometryExpression() for sl in ifadeler())
        and len([k for k in cizgi.renderer().rootRule().children() if k.label() == SEMBOL_ETIKETI]) == 1)

    # 1.30'un sembolü: çerçeve kalınlığı daireye oranlı değil -> daireyle ölçeklenen çerçeve. Stil XML'de
    # değiştirilip yeniden yüklenir: alt sembol katmanlarına Python sarmalayıcı zinciriyle yerinde dokunmak test
    # sürecinde ara sıra yığını bozuyordu (sonraki project.clear() erişim ihlali).
    from qgis.core import QgsFeatureRenderer, QgsReadWriteContext
    from qgis.PyQt.QtXml import QDomDocument
    from pln3113_nip.core.nip_birlesik import _renderer_xml
    from pln3113_nip.core.yol_genislik_sembolu import CERCEVE_ORANI
    oranli = f"{CERCEVE_ORANI} * "

    def oranli_sayisi():
        return _renderer_xml(cizgi.renderer()).count(oranli)
    _ok("düzenek: çerçeve ve küsurat çizgisi daireyle ölçeklenir", oranli_sayisi() == 2, str(oranli_sayisi()))
    belge = QDomDocument()
    belge.setContent(_renderer_xml(cizgi.renderer()).replace(oranli, ""))
    cizgi.setRenderer(QgsFeatureRenderer.load(belge.documentElement(), QgsReadWriteContext()))
    _ok("düzenek: 1.30 çerçevesi (orana bağlı değil)", oranli_sayisi() == 0)
    _ok("orana bağlı olmayan çerçeve ölçeklenen çerçeveye çevrilir", eski_orani_yenile(cizgi, suzgec)
        and oranli_sayisi() == 2, str(oranli_sayisi()))


def test_genislik_sembolu(tmpdir):
    from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils
    from pln3113_nip.core import mpyy_road as mr
    from pln3113_nip.core.yol_genislik_sembolu import gorunur_yap, sembol_suzgeci
    from pln3113_nip.maptools.yol_agi_izleyici import _katmanlar

    print("Yol genişlik sembolü")
    alan, cizgi, _ = _izgara(tmpdir, "sembol", 3)
    k = _katmanlar()
    orta = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"
            and f.geometry().boundingBox().height() < 1 and abs(f.geometry().boundingBox().yMinimum() - Y0 - 200) < 1e-3]
    cizgi.startEditing()
    for f in orta:  # ortadaki yatay yol 16 m: kaldırımlar 4,5 m
        for ad in ("SolKaldirimGenisligi", "SagKaldirimGenisligi"):
            cizgi.changeAttributeValue(f.id(), cizgi.fields().indexOf(ad), 4.5)
    cizgi.commitChanges()

    def semboller():
        return {f.id(): (float(f["SembolKonumu"]), f["YolGenisligi"], round(f.geometry().length(), 1), f["SembolDurumu"])
                for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta" and str(f["SembolKonumu"]) not in ("", "NULL", "None")}
    s = mr.sembolleri_ata(k[0])
    var = semboller()
    genis = [v for v in var.values() if v[1] == 16.0]
    _ok("genişliği değişen yollara sembol: 16 m yatay ve ona değen 3 dikey (4); 16 m yolda iki kavşak arası "
        "parçanın ortasında", s["yol"] == 6 and len(var) == 4 and len(genis) == 1 and genis[0][0] == 0.5
        and genis[0][2] == 150.0, f"{s} {var}")
    _ok("yeniden atamak bir şey değiştirmez", mr.sembolleri_ata(k[0])["eklenen"] == 0 and semboller() == var)
    fid16, (oran, _w, boy, _d) = next((i, v) for i, v in var.items() if v[1] == 16.0)
    g16 = cizgi.getFeature(fid16).geometry()
    yer = QgsPointXY(g16.interpolate(oran * g16.length()).asPoint())
    _ok("elle kaldır: sembole tıklanınca kalkar, otomatik atama bir daha koymaz",
        mr.sembol_kaldir(k[0], QgsPointXY(yer.x() + 3, yer.y() + 2), 25.0) == fid16
        and mr.sembolleri_ata(k[0]) is not None and fid16 not in semboller()
        and cizgi.getFeature(fid16)["SembolDurumu"] == -1)
    tik = QgsPointXY(X0 + 100, Y0 + 50.5)  # alttaki yatay yolun x = 50..200 parçası
    fid = mr.sembol_koy(k[0], tik, 2.0)
    _ok("elle ekle: tıklanan yerde, aksın üzerinde; otomatik atama korur",
        fid is not None and cizgi.getFeature(fid)["SembolDurumu"] == 1 and mr.sembolleri_ata(k[0]) is not None
        and abs(semboller()[fid][0] - 1 / 3) < 1e-3, str(semboller().get(fid)))
    # Bu parçayı x = 125'te kesen yeni aks: sembol düştüğü (x = 50..125) parçada kalır.
    cizgi.startEditing()
    cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line([(125, -50), (125, 120)]),
                                                       {cizgi.fields().indexOf("fonksiyon"): "İKİNCİ DERECE YOL"}))
    cizgi.commitChanges()
    mr.dugumlerde_bol(k[0])
    parca = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta" and f.geometry().boundingBox().height() < 1
             and abs(f.geometry().boundingBox().yMinimum() - Y0 - 50) < 1e-3
             and f.geometry().boundingBox().xMinimum() - X0 > 49 and f.geometry().boundingBox().xMaximum() - X0 < 201]
    sembollu = [f for f in parca if str(f["SembolKonumu"]) not in ("", "NULL", "None")]
    _ok("aks bölününce sembol düştüğü parçada kalır (yeri değişmez)",
        len(parca) == 2 and len(sembollu) == 1 and sembollu[0].id() == fid
        and abs(sembollu[0].geometry().interpolate(float(sembollu[0]["SembolKonumu"]) * sembollu[0].geometry().length())
                .asPoint().x() - X0 - 100) < 1e-3, str([(f.id(), f["SembolKonumu"]) for f in parca]))
    # Göster / gizle: proje değişkeni kural süzgecine girer. Her çizimde ifade yeniden hazırlanır;
    # QGIS proje değişkenini hazırlıkta sabit sayar, bu yüzden her değerlendirmede yeni ifade.

    def gorunur():
        ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(cizgi))
        ctx.setFeature(cizgi.getFeature(fid))
        return bool(QgsExpression(sembol_suzgeci("\"mpyy_tur\" = 'Yolorta'")).evaluate(ctx))
    gorunur_yap(QgsProject.instance(), False)
    gizli = gorunur()
    gorunur_yap(QgsProject.instance(), True)
    _ok("göster / gizle: sembol kuralı proje değişkenine uyar", not gizli and gorunur())


def test_ada_birlesmesi(tmpdir):
    """Yol silinip iki blok birleşince: biri bloğu alır, öbürü kendi parçasını korur, çakışma olmaz."""
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci, adalara_fonksiyon_ver
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Yol silinince ada birleşmesi")
    alan, cizgi, _ = _izgara(tmpdir, "birlesme", 3)
    adalar = {round(f.geometry().centroid().asPoint().x() - X0): f for f in alan.getFeatures() if not f["mpyy_tur"]
              and f.geometry().centroid().asPoint().y() - Y0 < 200}
    sol, sag = adalar[125], adalar[275]
    adalara_fonksiyon_ver("GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)",
                          hedefler=[(alan, [sol.id()])])
    adalara_fonksiyon_ver("PARK VE YEŞİL ALAN", hedefler=[(alan, [sag.id()])])
    k, _e = MpyyYolCizimAraci.katmanlari_bul()
    aks, _d = pa.en_yakin_aks(k["Yolorta"], QgsPointXY(X0 + 200, Y0 + 125), 2.0)
    pa.yol_sil(k["Yolorta"], aks.id())
    s = yol_agini_guncelle()
    sol2, sag2 = alan.getFeature(sol.id()), alan.getFeature(sag.id())
    cakisma = sol2.geometry().intersection(sag2.geometry()).area()
    platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures()
                                       if f["mpyy_tur"] and f.id() not in (sol.id(), sag.id())
                                       and f.geometry().intersects(sol2.geometry().combine(sag2.geometry()))])
    yol_ustu = sol2.geometry().combine(sag2.geometry()).intersection(platform).area()
    # Hangisinin şeridi alacağı eşit alanlı iki adada beraberlik bozmadır (köşe yarıçapına göre değişir).
    def korur_alir(a, a2, b, b2):
        return abs(a2.geometry().area() - a.geometry().area()) < 0.5 and b2.geometry().area() > b.geometry().area() + 1000
    _ok("iki ada da kalır, çakışmaz; biri kendi alanını korur, öbürü eski yol şeridini alır",
        not s["hata"] and cakisma < 0.05 and (korur_alir(sol, sol2, sag, sag2) or korur_alir(sag, sag2, sol, sol2)),
        f"{cakisma:.2f} {sol2.geometry().area():.0f} {sag2.geometry().area():.0f}")
    _ok("birleşen adalar platformla çakışmaz", yol_ustu < 0.5, f"{yol_ustu:.2f}")



def test_kavsak_sinifi(tmpdir):
    """Kavşak köşesi buluşan yolların en büyük yarıçapıyla yuvarlanır; dar açıda köşe dolgusu reddedilmez."""
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Kavşak yarıçapı yol sınıfına göre, dar açı")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "kose_sinif.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    kayit = []
    asil = m.kavsak_yuvarla

    def izle(diger, ada, kavsak, r, kaldirim):
        kayit.append((r, kaldirim))
        sonuc = asil(diger, ada, kavsak, r, kaldirim)
        kayit[-1] += (sonuc["reddedilen"], sonuc["kose"])
        return sonuc
    m.kavsak_yuvarla = izle
    try:
        ana = m.YolProfili(serit_sayisi=2, serit_genisligi=3.5, sol_kaldirim=4.0, sag_kaldirim=4.0, kose_yaricapi=12.0)
        ara = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=2.0, sag_kaldirim=2.0, kose_yaricapi=4.0)
        m.yol_ekle(_line([(0, 100), (300, 100)]), ana, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
        m.yol_ekle(_line([(100, 0), (100, 300)]), ara, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
        cizim = list(kayit)
        kayit.clear()
        yol_agini_guncelle()
        kurma = list(kayit)
    finally:
        m.kavsak_yuvarla = asil
    _ok("ara sokak ana yolu kesince köşe ana yolun yarıçapıyla (12 m), kaldırım ortalamayla (3 m) yuvarlanır; "
        "ağ yeniden kurulunca da aynı", [c[:2] for c in cizim] == [(12.0, 3.0)] and [c[:2] for c in kurma] == [(12.0, 3.0)],
        f"{cizim} {kurma}")
    project.clear()
    QgsApplication.processEvents()

    # Dar açı: ikinci yol birinciyi 20 derecede keser. Dar köşelerde dolgu reddedilmez.
    gpkg = os.path.join(tmpdir, "dar_aci.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    m.kavsak_yuvarla = izle
    kayit.clear()
    try:
        p = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=2.0, sag_kaldirim=2.0, kose_yaricapi=8.0)
        m.yol_ekle(_line([(0, 100), (400, 100)]), p, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
        m.yol_ekle(_line([(12.06, 31.6), (387.94, 168.4)]), p, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    finally:
        m.kavsak_yuvarla = asil
    _ok("20° kavşakta iki dar köşe de yuvarlanır, dolgu reddedilmez", len(kayit) == 1 and kayit[0][3] >= 2
        and kayit[0][2] == 0, str(kayit))
    project.clear()
    QgsApplication.processEvents()


# Gerçek plandaki L köşesinin platformu (10 Kasım, dayanıklılık testi tohum 31, 77. işlem), (500000,
# 4200000) çevresine ötelenmiş. Kaldırım ve taşıt yolu birleşiminde çentiğin kenarından yolun içine giden
# 40 m'lik sıfır kalınlıklı bir yarık (diken) var; tam duyarlıkta kalmalı, yuvarlanınca GEOS onu temizler.
_L_KOSESI_PLATFORM = (
    "Polygon ((500000.84556200000224635 4199993.57001399993896484, "
    "500000.82343300001230091 4199996.56993199978023767, "
    "500000.79761700000381097 4200000.06983700022101402, "
    "499997.31267199997091666 4200000.39412700012326241, "
    "500001.10462910472415388 4200041.14392891526222229, "
    "499997.31267000001389533 4200000.39412400033324957, "
    "499994.32557400001678616 4200000.67208999954164028, "
    "500002.4988710000179708 4200088.50540500041097403, "
    "500005.51183299999684095 4200088.50540500041097403, "
    "500005.51183500001206994 4200088.50540500041097403, "
    "500012.54207399999722838 4200088.50540500041097403, "
    "500012.54207500000484288 4200088.50540500041097403, "
    "500015.55503599997609854 4200088.50540500041097403, "
    "500007.93547302600927651 4200006.62266500014811754, "
    "500089.38544099999126047 4200007.22347099985927343, "
    "500089.38544099999126047 4200004.2233899999409914, "
    "500089.38544099999126047 4199997.22319899965077639, "
    "500089.38544099999126047 4199994.22311799973249435, "
    "500000.84556200000224635 4199993.57001399993896484),(500004.64107599999988452 4200003.59828300029039383, "
    "500004.64107800141209736 4200003.59828301519155502, "
    "500010.03601059503853321 4200061.57429007906466722, "
    "500004.28256100002909079 4199999.74554700031876564, "
    "500004.64107599999988452 4200003.59828300029039383))")
_L_KOSESI_KUTU = (
    "Polygon ((500000.77179999998770654 4200003.5697419997304678, "
    "500004.64107599999988452 4200003.59828300029039383, "
    "500004.28256100002909079 4199999.74554700031876564, "
    "500000.79761700000381097 4200000.06983700022101402, "
    "500000.77179999998770654 4200003.5697419997304678))")


def test_ilerleme_ve_iptal(tmpdir):
    """Yol Ağını Onar: ilerleme bildirilir; iptal edilince ağ, adalar ve aks işlemden önceki halinde kalır
    (katmanlar düzenlemede değilken de, düzenlemedeyken de)."""
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.maptools.yol_agi_izleyici import IlerlemePenceresi, tek_islem, yol_agini_guncelle

    print("Uzun işlemde ilerleme ve iptal")
    alan, cizgi, _ = _izgara(tmpdir, "iptal", 4)

    def durum():
        t, kenar, adalar = _anlik(alan, cizgi)
        return QgsGeometry.unaryUnion(list(t.values())), round(sum(g.length() for g in kenar), 2),             sorted(round(g.area(), 1) for g in adalar.values()), cizgi.featureCount() + alan.featureCount()

    def ayni(a, b):
        return a[0].symDifference(b[0]).area() < 0.01 and a[1:] == b[1:]

    oranlar = []

    def say(oran, metin):
        oranlar.append((oran, metin))
        return True
    m._ILERLEME[0] = say
    try:
        with tek_islem():
            yol_agini_guncelle()
    finally:
        m._ILERLEME[0] = None
    sirali = all(a[0] <= b[0] for a, b in zip(oranlar, oranlar[1:]))
    _ok("tam kurma ilerlemeyi sırayla bildirir: yol yol, sonra çözümler ve adalar",
        len(oranlar) > 10 and sirali and oranlar[-1][0] >= 0.9 and any("Yollar kuruluyor" in t for _o, t in oranlar),
        f"{len(oranlar)} sıralı {sirali} son {oranlar[-1] if oranlar else None}")

    once = durum()
    for duzenlemede in (False, True):
        if duzenlemede:
            alan.startEditing()
            cizgi.startEditing()
            yiginlar = (alan.undoStack().index(), cizgi.undoStack().index())
        cagri = [0]

        def iptal(oran, metin):
            cagri[0] += 1
            return cagri[0] < 8  # yolların ortasında iptal
        m._ILERLEME[0] = iptal
        hata = None
        try:
            with tek_islem():
                yol_agini_guncelle()
        except m.IslemIptal as exc:
            hata = exc
        finally:
            m._ILERLEME[0] = None
        sonra = durum()
        if duzenlemede:
            temiz = (alan.undoStack().index(), cizgi.undoStack().index()) == yiginlar
        else:
            temiz = not alan.isEditable() and not cizgi.isEditable()
        _ok(f"iptal ({'düzenlemede' if duzenlemede else 'düzenlemede değil'}): ağ, ada kenarları ve adalar "
            "olduğu gibi kalır" + (", geri alma yığını değişmez" if duzenlemede else ", katmanlar kapalı kalır"),
            hata is not None and ayni(sonra, once) and temiz,
            f"{hata!r} fark {sonra[0].symDifference(once[0]).area():.3f} {sonra[1:] == once[1:]} temiz {temiz}")
    alan.rollBack()
    cizgi.rollBack()

    # Pencere: kısa işlemde görünmez; İptal'e basılınca bildirim False döner, bağ kalkar.
    with IlerlemePenceresi("Yol ağı kuruluyor") as p:
        bagli = m._ILERLEME[0] == p.bildir
        devam = p.bildir(0.5, "Yollar kuruluyor (1/2)")
        p.pencere.cancel()
        dur = p.bildir(0.6, "")
    _ok("ilerleme penceresi bağlanır, İptal'de işlemi durdurur, kapanınca bağı kaldırır",
        bagli and devam and not dur and m._ILERLEME[0] is None, f"{bagli} {devam} {dur}")
    QgsProject.instance().clear()


# Yerel kurmanın geçici katmanında bir L köşesinin platformu (10 Kasım, tohum 31, her işlemde karşılaştırma,
# 71. işlem), (500000, 4200000) çevresine ötelenmiş. Parçalar arasında sıfır kalınlıklı çatlak var: 1 µm ızgaralı
# GEOS farkı hata verip null döndürüyor, köşenin kapanış dolgusu kayboluyordu.
_CATLAKLI_PLATFORM = (
    "MultiPolygon (((500092.03831799997715279 4199988.14015599992126226, "
    "500000.22008499997900799 4199988.71032899990677834, "
    "500000.23871399997733533 4199991.71027099993079901, "
    "500092.03831799997715279 4199991.14021299965679646, "
    "500092.03831799997715279 4199988.14015599992126226)),((500000.23871399997733533 4199991.71027099993079901, "
    "500000.28218199999537319 4199998.71013600006699562, "
    "500000.29304900002898648 4200000.46010200027376413, "
    "499996.86800600000424311 4200001.18057200033217669, "
    "499993.93225399998482317 4200001.79811799991875887, "
    "500013.41432799998437986 4200094.41392599977552891, "
    "500016.47998200001893565 4200094.41392599977552891, "
    "500023.63317699998151511 4200094.41392599977552891, "
    "500005.70320908795110881 4200009.17667441815137863, "
    "500006.33345899998676032 4200012.17281800042837858, "
    "500092.03831799997715279 4200011.64060899987816811, "
    "500092.03831799997715279 4200008.64055099990218878, "
    "500092.03831799997715279 4200008.64054999966174364, "
    "500092.03831799997715279 4200001.64041600003838539, "
    "500092.03831799997715279 4199998.14034899976104498, "
    "500092.03831799997715279 4199991.14021399989724159, "
    "500000.23871399997733533 4199991.71027099993079901)),((500009.39511400001356378 4200012.1538060000166297, "
    "500006.33345899998676032 4200012.17281800042837858, "
    "500023.63317699998151511 4200094.41392599977552891, "
    "500026.6988310000160709 4200094.41392599977552891, "
    "500009.39511400001356378 4200012.1538060000166297)))")


def test_izgarali_bindirme_hatasi():
    """Izgaralı fark GEOS hatası verince (null) kayan noktada yeniden hesaplanır: L köşesinin kapanış
    dolgusu (iç köşe yayı ve dış köşe) yerel kurmada da tam kurmadaki gibi bulunur."""
    import pln3113_nip.core.mpyy_road as m

    print("Izgaralı bindirme hatasında kayan noktaya dönüş")
    platform = QgsGeometry.fromWkt(_CATLAKLI_PLATFORM)
    bolge = QgsGeometry.fromPointXY(QgsPointXY(500002.6, 4200005.0)).buffer(70.0, 64)
    kapanis = m._closing(platform, 8.0).intersection(bolge, m._HASSAS)
    ham = kapanis.difference(platform, m._HASSAS)
    dolgu = [round(p.area(), 2) for p in m._pieces(m.hassas_fark(kapanis, platform), kil=0.02)]
    _ok("çatlaklı platformda kapanış dolgusu bulunur (iç köşe 21,7 m², dış köşe 8,5 m²)", dolgu == [21.73, 8.48],
        f"{dolgu}; ızgaralı fark null: {ham.isNull()}")
    # Geçersiz engel (kendini kesen poligon): ızgaralı da ızgarasız da fark null döner; girdi onarılarak hesaplanır.
    # Gerçek planda bir aksın enkesiti değişince komşu yolun bütün kaldırımı böyle düşüyordu (tohum 7, 53. işlem).
    kaldirim = QgsGeometry.fromWkt("Polygon ((0 0, 10 0, 10 2, 0 2, 0 0))")
    papyon = QgsGeometry.fromWkt("Polygon ((4 -1, 6 3, 6 -1, 4 3, 4 -1))")
    ham = kaldirim.difference(papyon)
    onarilan = m.hassas_fark(kaldirim, papyon)
    _ok("geçersiz engelle fark null kalmaz: kaldırımın engel dışı kısmı döner",
        not onarilan.isNull() and 16.0 < onarilan.area() < 20.0,
        f"ham null {ham.isNull()}, sonuç {onarilan.area():.2f} m²")
    # Izgaralı kesişim çizgiyi GeometryCollection olarak döndürebiliyor; _line_parts onu da çizgilere ayırır
    # (önceden mergeLines() boş döndürüyor, dönel kavşak ve katlı kesişmede ada kenarı hiç yazılmıyordu).
    koleksiyon = QgsGeometry.fromWkt("GeometryCollection (LineString (0 0, 1 0), LineString (1 0, 2 0), "
                                     "LineString (5 5, 5 6), Point (9 9))")
    parcalar = sorted(round(p.length(), 3) for p in m._line_parts(koleksiyon))
    _ok("çizgi koleksiyonu parçalara ayrılır, uç uca olanlar birleşir, nokta atılır", parcalar == [1.0, 2.0], str(parcalar))
    bos = m.hassas_fark(QgsGeometry.fromWkt("Polygon ((0 0, 1 0, 1 1, 0 1, 0 0))"),
                        QgsGeometry.fromWkt("Polygon ((0 0, 2 0, 2 2, 0 2, 0 0))"))
    _ok("meşru boş fark boş kalır (null değil)", not bos.isNull() and bos.isEmpty(), bos.asWkt())


def test_kavisli_yol(tmpdir):
    """Yol Çiz kipleri: üç noktalı yay (çember yayı, ara noktadan geçer) ve köşeleri yuvarlatılmış yol (teğet yay,
    kısa parçada yarıçap küçülür); araç yolu kavisli aksla yazar."""
    from pln3113_nip.core import mpyy_road as m
    from pln3113_nip.maptools.mpyy_road_tool import YAY, YUVARLAK, MpyyYolCizimAraci

    print("Kavisli yol: yay ve köşeleri yuvarlatılmış yol")
    P = QgsPointXY
    yay = m.yay_noktalari(P(0, 0), P(10, 10), P(20, 0), adim=1.0)
    uzunluk = QgsGeometry.fromPolylineXY(yay).length()
    _ok("üç noktalı yay: bütün noktalar merkezden 10 m, ara noktadan geçer, boyu yarım çember (31,4 m)",
        all(abs(q.distance(P(10, 0)) - 10.0) < 1e-6 for q in yay) and min(q.distance(P(10, 10)) for q in yay) < 0.6
        and abs(uzunluk - math.pi * 10) < 0.3 and yay[0] == P(0, 0) and yay[-1] == P(20, 0), f"{uzunluk:.2f}")
    ters = m.yay_noktalari(P(0, 0), P(10, -10), P(20, 0), adim=1.0)
    _ok("ara nokta öbür yandaysa yay o yandan geçer; doğrusal üç nokta düz çizgi",
        min(q.y() for q in ters) < -9.9 and len(m.yay_noktalari(P(0, 0), P(5, 0), P(10, 0))) == 2)
    kose = m.koseleri_yuvarla([P(0, 0), P(100, 0), P(100, 100)], 20.0, adim=1.0)
    g = QgsGeometry.fromPolylineXY(kose)
    beklenen = 80 + math.pi / 2 * 20 + 80
    _ok("köşe R = 20 m teğet yayla yuvarlanır: teğet noktaları (80, 0) ve (100, 20), boy 80 + πR/2 + 80",
        abs(g.length() - beklenen) < 0.3 and min(q.distance(P(80, 0)) for q in kose) < 1e-6
        and min(q.distance(P(100, 20)) for q in kose) < 1e-6
        and g.distance(QgsGeometry.fromPointXY(P(100, 0))) > 5.0, f"{g.length():.2f} / {beklenen:.2f}")
    kisa = m.koseleri_yuvarla([P(0, 0), P(10, 0), P(10, 10), P(20, 10)], 50.0, adim=1.0)
    _ok("kısa parçada yarıçap küçülür, çizgi uçları yerinde kalır", kisa[0] == P(0, 0) and kisa[-1] == P(20, 10)
        and QgsGeometry.fromPolylineXY(kisa).length() < 30.0)

    alan, cizgi, _ = _izgara(tmpdir, "kavisli", 2)

    class _Iface:
        def __init__(self):
            from qgis.gui import QgsMapCanvas
            self.c = QgsMapCanvas()
            self.c.setDestinationCrs(cizgi.crs())

        def mapCanvas(self):
            return self.c

        def messageBar(self):
            return _Bar()
    iface = _Iface()
    once = {f.id() for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"}
    arac = MpyyYolCizimAraci(iface, m.YolProfili(), YAY)
    arac.activate()
    arac.noktalar = [QgsPointXY(X0 + 80, Y0 + 110),
                     QgsPointXY(X0 + 125, Y0 + 140), QgsPointXY(X0 + 170, Y0 + 110)]
    arac._bitir()
    yeni = [f.geometry() for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta" and f.id() not in once]
    boy = sum(g.length() for g in yeni)
    _ok("Yay kipi: aks kavisli yazılır (kirişten uzun, ara noktadan geçer)", len(yeni) == 1 and boy > 95.0
        and yeni[0].distance(QgsGeometry.fromPointXY(QgsPointXY(X0 + 125, Y0 + 140))) < 0.6, f"{len(yeni)} {boy:.1f}")
    arac.deactivate()
    once = {f.id() for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"}
    arac = MpyyYolCizimAraci(iface, m.YolProfili(), YUVARLAK, yaricap=15.0)
    arac.activate()
    arac.noktalar = [QgsPointXY(X0 + 260, Y0 + 80), QgsPointXY(X0 + 300, Y0 + 80), QgsPointXY(X0 + 300, Y0 + 170)]
    arac._bitir()
    yeni = [f.geometry() for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta" and f.id() not in once]
    _ok("Köşeleri yuvarlatılmış kip: köşe aksta yuvarlanır (köşe noktasından uzak geçer)", len(yeni) == 1
        and yeni[0].distance(QgsGeometry.fromPointXY(QgsPointXY(X0 + 300, Y0 + 80))) > 3.0,
        str([round(g.length(), 1) for g in yeni]))
    arac.deactivate()
    QgsProject.instance().clear()


def test_l_kosesi_diken():
    """L köşesinde (iki yol aynı düğümde düz uçla biter) dış çentik, platformda sıfır kalınlıklı bir
    diken olsa da paralelkenara tamamlanır. Önceden diken çentiği üçgen olmaktan çıkarıyordu: uzaktaki
    bir aks değişince tam kurma köşeyi sarmıyor, yerel kurmayla ~30 m² fark kalıyordu."""
    import pln3113_nip.core.mpyy_road as m

    print("L köşesi: dikenli dış çentik")
    kavsak = QgsGeometry.fromWkt(_L_KOSESI_KUTU)
    bolge = kavsak.centroid().buffer(63.73, 64)
    bolge_siniri = QgsGeometry(bolge.constGet().boundary()).buffer(0.05, 2)
    platform = QgsGeometry.fromWkt(_L_KOSESI_PLATFORM)
    centik = [round(c.area(), 2) for c in m._centikler(platform, kavsak, bolge, bolge_siniri, 64.0)]
    _ok("dikenli platformda dış çentik paralelkenara tamamlanır (42 m²)", centik == [42.04], str(centik))


def test_donus_cebi(tmpdir):
    """Çıkmaz sokak sonunda dönüş cebi: yalnız boş uçta, Yol Çiz'de ve ağ yeniden kurulunca aynı."""
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Çıkmaz sokakta dönüş cebi")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "cep.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    cizgi = nb.birlesik_katman("cizgi", project)
    # Cep boynu yoklama noktası (155,5; 238,8) 8 m'lik köşe yayına göre seçilmiş (v1.14 öncesi varsayılan).
    ana = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=2.0, sag_kaldirim=2.0, kose_yaricapi=8.0)
    sokak = m.YolProfili(serit_sayisi=1, serit_genisligi=3.0, sol_kaldirim=2.0, sag_kaldirim=2.0, donus_cebi=10.0,
                         kose_yaricapi=8.0)
    m.yol_ekle(_line([(0, 100), (300, 100)]), ana, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    s = m.yol_ekle(_line([(150, 100), (150, 250)]), sokak, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])

    def nokta(x, y):
        return QgsGeometry.fromPointXY(QgsPointXY(X0 + x, Y0 + y))

    def tur(x, y):
        return [f["DigerYolNesneTip"] for f in k["DigerYolNesneleri"].getFeatures() if f.geometry().contains(nokta(x, y))]

    def durum():
        kenar = [f.geometry() for f in k["AdaKenari"].getFeatures()
                 if f.geometry().distance(nokta(150, 262)) < 0.1]
        return (tur(158, 250), tur(161, 250), tur(150, 263), len(kenar),
                kenar[0].length() if kenar else 0.0, tur(158, 108), tur(155.5, 238.8))
    cizim = durum()
    _ok("Yol Çiz: çıkmaz uçta 10 m taşıt dairesi ve 2 m kaldırım halkası, kenar tek çizgi; kavşak ucunda cep yok",
        s.get("donus_cebi") == 1 and cizim[0] == ["TasitYolu"] and cizim[1] == ["Kaldirim"] and cizim[2] == []
        and cizim[3] == 1 and cizim[4] > 100 and cizim[5] == [], str(cizim))
    _ok("cebin boynu köşe yarıçapıyla yuvarlanır (gövdeyle daire arasındaki çentik kaldırımla dolar)",
        cizim[6] == ["Kaldirim"], str(cizim[6]))
    yazilan = [f["DonusCebi"] for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta" and f["DonusCebi"]]
    yol_agini_guncelle()
    kurma = durum()
    _ok("cep yarıçapı Yolorta'ya yazılır, ağ yeniden kurulunca cep aynı çıkar", yazilan == [10.0]
        and kurma[:4] == cizim[:4] and abs(kurma[4] - cizim[4]) < 0.5, f"{yazilan} {kurma}")
    # Yol Çiz'in yaptığı gibi: yeni yol çıkmaz uca bağlanınca oradaki cep kalkar.
    from pln3113_nip.maptools.mpyy_road_tool import _ucu_kapanan_cepler
    yeni = _line([(150, 250), (150, 400)])
    cepler = _ucu_kapanan_cepler(k["Yolorta"], yeni)
    m.yol_ekle(yeni, ana, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    yol_agini_guncelle(eski=cepler)
    _ok("yeni yol çıkmaz uca bağlanınca dönüş cebi kalkar, yol düz devam eder",
        len(cepler) == 1 and tur(158, 250) == [] and tur(150, 262) == ["TasitYolu"], f"{len(cepler)} {tur(158, 250)} {tur(150, 262)}")
    project.clear()
    QgsApplication.processEvents()


def test_asimetrik_kaldirim(tmpdir):
    """Asimetrik kaldırımda her kavşak köşesinin bordürü kendi kaldırımıyla eş merkezli yuvarlanır."""
    import pln3113_nip.core.mpyy_road as m
    from qgis.core import QgsRectangle
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci

    print("Asimetrik kaldırımda köşe başına bordür")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "asimetrik.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    # Doğuya giden yolun solu (kuzey) 5 m, sağı 1 m; kuzeye giden yolun solu (batı) 5 m, sağı 1 m.
    # Kuzeybatı köşesi iki yandan 5 m, güneydoğu köşesi 1 m kaldırımlı.
    a = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=5.0, sag_kaldirim=1.0, kose_yaricapi=8.0)
    sonuc = m.yol_ekle(_line([(0, 150), (300, 150)]), a, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    sonuc = m.yol_ekle(_line([(150, 0), (150, 300)]), a, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    tasit = QgsGeometry.unaryUnion([f.geometry() for f in k["DigerYolNesneleri"].getFeatures()
                                    if f["DigerYolNesneTip"] == "TasitYolu"])
    kenar = QgsGeometry.unaryUnion([f.geometry() for f in k["AdaKenari"].getFeatures()])
    merkez = QgsGeometry.fromPointXY(QgsPointXY(X0 + 150, Y0 + 150))

    def genislik(dx, dy):
        kutu = QgsRectangle(X0 + 150, Y0 + 150, X0 + 150 + 40 * dx, Y0 + 150 + 40 * dy)
        kutu.normalize()
        parca = kenar.intersection(QgsGeometry.fromRect(kutu))
        nokta = parca.nearestPoint(merkez)  # köşe yayının ortası
        return nokta.distance(tasit)
    kb, gd = genislik(-1, 1), genislik(1, -1)
    _ok("kuzeybatı köşesinde kaldırım 5 m, güneydoğuda 1 m kalır (bordür köşe başına eş merkezli)",
        sonuc.get("bordur_kose") == 4 and abs(kb - 5.0) < 0.3 and abs(gd - 1.0) < 0.3,
        f"bordür {sonuc.get('bordur_kose')} kb {kb:.2f} gd {gd:.2f}")
    project.clear()
    QgsApplication.processEvents()


def test_resmi_cep_ve_geri_al(tmpdir):
    """Resmî şemada (ayrı katmanlar) dönüş cebi ve tek adımda geri alma."""
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import imar_adalari_katmani
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici, yol_agini_guncelle

    def bekle(ms=1500):
        dongu = QEventLoop()
        QTimer.singleShot(ms, dongu.quit)
        dongu.exec()

    print("Resmî şema: dönüş cebi ve tek adımda geri alma")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "resmi_geri.gpkg")
    create_nip_workspace(gpkg)
    load_nip_layers(gpkg, project=project)
    yo = find_mpyy_layer("Yolorta", project)
    alanlar = yo.fields()
    uzun = 2 * ARALIK + 100
    yo.startEditing()
    for i in range(3):
        c = 50 + i * ARALIK
        for pts in ([(-50, c), (uzun, c)], [(c, -50), (c, uzun)]):
            degerler = {alanlar.indexOf("YolTip"): "2DereceYol"}
            if i == 0 and pts[0][0] == -50:
                degerler[alanlar.indexOf("DonusCebi")] = 8.0
            yo.addFeature(QgsVectorLayerUtils.createFeature(yo, _line(pts), degerler))
    yo.commitChanges()
    yol_agini_guncelle()
    diger, kenar = find_mpyy_layer("DigerYolNesneleri", project), find_mpyy_layer("AdaKenari", project)
    ara = imar_adalari_katmani(project, olustur=False)

    def tur(x, y):
        n = QgsGeometry.fromPointXY(QgsPointXY(X0 + x, Y0 + y))
        return [f["DigerYolNesneTip"] for f in diger.getFeatures() if f.geometry().contains(n)]
    _ok("resmî şemada DonusCebi verilen yolun iki çıkmaz ucunda cep açılır, öbür yolların ucunda açılmaz",
        tur(-50, 56) == ["TasitYolu"] and tur(uzun, 56) == ["TasitYolu"] and tur(-50, 50 + ARALIK + 6) == [],
        f"{tur(-50, 56)} {tur(uzun, 56)} {tur(-50, 50 + ARALIK + 6)}")

    def durum():
        platform = QgsGeometry.unaryUnion([f.geometry() for f in diger.getFeatures()])
        adalar = sorted(round(f.geometry().area(), 1) for f in ara.getFeatures())
        kenarlar = round(sum(f.geometry().length() for f in kenar.getFeatures()), 2)
        return platform, adalar, kenarlar
    x = 50 + ARALIK
    hedef = next(f for f in yo.getFeatures() if f.geometry().boundingBox().width() < 1
                 and abs(f.geometry().boundingBox().xMinimum() - X0 - x) < 1e-3
                 and f.geometry().boundingBox().yMinimum() - Y0 < 50 + 1.5 * ARALIK < f.geometry().boundingBox().yMaximum() - Y0)
    b = hedef.geometry().boundingBox()
    izleyici = YolAgiIzleyici(gecikme_ms=100)
    gelen = []
    izleyici.guncellendi.connect(gelen.append)
    izleyici.etkin(True)
    for k in (yo, diger, kenar, ara):
        k.startEditing()
    once, once_aks = durum(), QgsGeometry(hedef.geometry())
    yo.beginEditCommand("düğüm taşı")
    yo.changeGeometry(hedef.id(), _line([(x, b.yMinimum() - Y0), (x - 15, 50 + 1.5 * ARALIK), (x, b.yMaximum() - Y0)]))
    yo.endEditCommand()
    bekle()
    sonra = durum()
    gelen_kurma = len(gelen)
    gelen.clear()
    yo.undoStack().undo()
    bekle(800)
    geri = durum()
    fark = geri[0].symDifference(once[0]).area()
    _ok("resmî şema: tek Ctrl+Z aksı, platformu, ada kenarlarını ve ara katmandaki adaları birlikte geri alır",
        gelen_kurma == 1 and not sonra[0].equals(once[0]) and yo.getFeature(hedef.id()).geometry().equals(once_aks)
        and fark < 0.01 and geri[1] == once[1] and abs(geri[2] - once[2]) < 0.01 and not gelen,
        f"kurma {gelen_kurma} fark {fark:.3f} ada {geri[1] == once[1]} kenar {geri[2]}/{once[2]} sonra {len(gelen)}")
    izleyici.etkin(False)
    for k in (yo, diger, kenar, ara):
        k.rollBack()
    project.clear()
    QgsApplication.processEvents()


def test_ada_birlesmesi_paylasilan_blok(tmpdir):
    """Komşu blok iki adaya bölünmüşken (park ve eğitim, bloğa bağlanmayan adalar) aradaki yol silinince
    bloğu alan konut adası onların üstüne binmez (gerçek plan dayanıklılık testinde bulundu)."""
    from qgis.core import QgsVectorLayerUtils
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci, adalara_fonksiyon_ver
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Yol silinince birleşen blokta, bloğu paylaşan adalar")
    alan, cizgi, _ = _izgara(tmpdir, "paylasilan", 3)
    adalar = {round(f.geometry().centroid().asPoint().x() - X0): f for f in alan.getFeatures() if not f["mpyy_tur"]
              and f.geometry().centroid().asPoint().y() - Y0 < 200}
    sol, sag = adalar[125], adalar[275]
    adalara_fonksiyon_ver("GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)", hedefler=[(alan, [sol.id()])])
    # Sağdaki blok ikiye bölünür: alt yarısı park, üst yarısı eğitim (ikisi de bloğa bağlanmaz).
    b = sag.geometry().boundingBox()
    orta = (b.yMinimum() + b.yMaximum()) / 2.0
    from qgis.core import QgsRectangle
    alt_yari = sag.geometry().intersection(QgsGeometry.fromRect(QgsRectangle(b.xMinimum(), b.yMinimum(), b.xMaximum(), orta)))
    ust_yari = sag.geometry().intersection(QgsGeometry.fromRect(QgsRectangle(b.xMinimum(), orta, b.xMaximum(), b.yMaximum())))
    alan.startEditing()
    alan.changeGeometry(sag.id(), alt_yari)
    yeni = QgsVectorLayerUtils.createFeature(alan, ust_yari)
    alan.addFeature(yeni)
    alan.commitChanges()
    ust = next((f for f in alan.getFeatures() if not f["mpyy_tur"] and f.geometry().intersects(ust_yari)
                and f.geometry().intersection(ust_yari).area() > 0.9 * ust_yari.area()), None)
    adalara_fonksiyon_ver("PARK VE YEŞİL ALAN", hedefler=[(alan, [sag.id()])])
    if ust is not None:
        adalara_fonksiyon_ver("EĞİTİM ALANI", hedefler=[(alan, [ust.id()])])
    k, _e = MpyyYolCizimAraci.katmanlari_bul()
    aks, _d = pa.en_yakin_aks(k["Yolorta"], QgsPointXY(X0 + 200, Y0 + 125), 2.0)
    pa.yol_sil(k["Yolorta"], aks.id())
    s = yol_agini_guncelle()
    kalan = [f for f in alan.getFeatures() if f["mpyy_tur"] and f["mpyy_tur"] != "DigerYolNesneleri"]
    cakisma = sum(kalan[i].geometry().intersection(kalan[j].geometry()).area()
                  for i in range(len(kalan)) for j in range(i + 1, len(kalan)))
    konut = alan.getFeature(sol.id()).geometry().area()
    _ok("bloğu alan konut adası, bloğu paylaşan park ve eğitim alanının üstüne binmez",
        not s["hata"] and ust is not None and cakisma < 0.05 and konut > sol.geometry().area() + 1000,
        f"çakışma {cakisma:.1f} m², konut {sol.geometry().area():.0f} -> {konut:.0f}, eğitim {ust is not None}")


def _cekic_plani(tmpdir, ad, alansiz=False):
    """Birleşik plan; ``alansiz``: v1.13'ten önceki plan gibi dönüş cebi biçimi alanları silinir."""
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, f"{ad}.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    cizgi = nb.birlesik_katman("cizgi", project)
    if alansiz:
        silinecek = [cizgi.fields().indexOf(a) for a in ("DonusCebiTipi", "DonusCebiKolGenisligi")]
        cizgi.dataProvider().deleteAttributes([i for i in silinecek if i >= 0])
        cizgi.updateFields()
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    return k, cizgi


def _cep_olcumu(k, uc):
    """Çıkmaz uç çevresi (40 m'lik kutu): taşıt yolu, bütün platform, kutuya değen ada kenarları."""
    kutu = QgsGeometry.fromPointXY(uc).buffer(20, 64)  # daire: kesim kenarları kısa kalır, ölçülen kenarlara karışmaz
    tasit = QgsGeometry.unaryUnion([f.geometry() for f in k["DigerYolNesneleri"].getFeatures()
                                    if f["DigerYolNesneTip"] == "TasitYolu"]).intersection(kutu)
    platform = QgsGeometry.unaryUnion([f.geometry() for f in k["DigerYolNesneleri"].getFeatures()])
    kenar = [f.geometry() for f in k["AdaKenari"].getFeatures() if f.geometry().intersects(kutu)]
    return tasit, platform, kenar


def _kenar_acilari(g, aks_aci, en_az=5.0):
    """Poligon kenarlarından en_az metreden uzun olanların (uzunluk, aksa göre açı 0-90°)."""
    out = []
    g = g.simplify(0.001)  # birleşimin düz kenarda bıraktığı ara düğümler
    for parca in (g.asGeometryCollection() if g.isMultipart() else [g]):
        for halka in parca.asPolygon():
            for a, b in zip(halka, halka[1:]):
                if a.distance(b) >= en_az:
                    aci = abs(math.degrees(math.atan2(b.y() - a.y(), b.x() - a.x())) - aks_aci) % 180.0
                    out.append((round(a.distance(b), 2), round(min(aci, 180.0 - aci), 4)))
    return out


def test_daire_cebi_egik(tmpdir):
    """Eğik (60°) çıkmaz yolda daire dönüş cebi: ada kenarı cebin çevresini tek çizgide izler, platform dışında
    kenar parçası kalmaz; Yol Çiz = tam kurma = yerel kurma (ada kenarı uzunluğu)."""
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Eğik çıkmaz yolda daire dönüş cebi")
    k, cizgi = _cekic_plani(tmpdir, "daire_egik")
    ana = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=2.0, sag_kaldirim=2.0, kose_yaricapi=8.0)
    sokak = m.YolProfili(serit_sayisi=1, serit_genisligi=3.0, sol_kaldirim=2.0, sag_kaldirim=2.0, donus_cebi=9.0,
                         kose_yaricapi=8.0)
    m.yol_ekle(_line([(-500, 100), (1500, 100)]), ana, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    a = math.radians(60.0)
    uc_xy = (150 + 150 * math.cos(a), 100 + 150 * math.sin(a))
    m.yol_ekle(_line([(150, 100), uc_xy]), sokak, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    uc = QgsPointXY(X0 + uc_xy[0], Y0 + uc_xy[1])

    def olc():
        _t, platform, kenar = _cep_olcumu(k, uc)
        sinir = QgsGeometry(platform.constGet().boundary())
        disarida = sum(g.difference(sinir.buffer(0.05, 4)).length() for g in kenar)
        yakin = [g for g in kenar if g.distance(QgsGeometry.fromPointXY(uc)) < 15]
        return disarida, len(yakin), sum(g.length() for g in kenar)
    cizim = olc()
    yol_agini_guncelle()
    tam = olc()
    sokak_f = next(f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta" and f["DonusCebi"])
    yol_agini_guncelle(eski={sokak_f.id(): (QgsGeometry(sokak_f.geometry()), m.yari_genislik(sokak))})
    yerel = olc()
    _ok("daire cebi (60°): platform sınırı dışında ada kenarı yok, cebin çevresinde tek kenar (Yol Çiz, tam, yerel)",
        all(x[0] < 0.05 and x[1] == 1 for x in (cizim, tam, yerel)), f"{cizim} {tam} {yerel}")
    _ok("daire cebi (60°): Yol Çiz = tam = yerel kurma (ada kenarı uzunluğu ± 0,05 m)",
        abs(cizim[2] - tam[2]) < 0.05 and abs(yerel[2] - tam[2]) < 0.05, f"{cizim[2]:.3f} {tam[2]:.3f} {yerel[2]:.3f}")


def test_cekic_cebi(tmpdir):
    """Çıkmaz uçta çekiç (T) biçimli dönüş cebi: kollar aksa dik, kol genişliği >= 6,1 m, platform tek
    parça, ada kenarı cebi izler, Yol Çiz = tam kurma = yerel kurma; alanı olmayan eski planda daire."""
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Çıkmaz uçta çekiç (T) biçimli dönüş cebi")
    k, cizgi = _cekic_plani(tmpdir, "cekic")
    ana = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=2.0, sag_kaldirim=2.0)
    sokak = m.YolProfili(serit_sayisi=1, serit_genisligi=3.0, sol_kaldirim=2.0, sag_kaldirim=2.0,
                         donus_cebi=m.CEKIC_KOL_YARI_UZUNLUGU, donus_cebi_tipi=m.CEKIC)
    m.yol_ekle(_line([(-500, 100), (1500, 100)]), ana, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    # Eğik sokak (aks 60°): kolların aksa dikliği koordinat eksenlerinden bağımsız ölçülür.
    a = math.radians(60.0)
    ux, uy = math.cos(a), math.sin(a)
    uc_xy = (150 + 150 * ux, 100 + 150 * uy)
    s = m.yol_ekle(_line([(150, 100), uc_xy]), sokak, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    uc = QgsPointXY(X0 + uc_xy[0], Y0 + uc_xy[1])
    L, W = m.cekic_olculeri(sokak)
    tasit, platform, kenar = _cep_olcumu(k, uc)

    def p(boy, en):  # uçtan aks boyunca ``boy`` (ileri +) ve aksa dik ``en`` (sol +) uzaktaki nokta
        return QgsPointXY(uc.x() + ux * boy - uy * en, uc.y() + uy * boy + ux * en)

    def nokta(boy, en):
        return QgsGeometry.fromPointXY(p(boy, en))
    acilar = _kenar_acilari(tasit, 60.0)
    on_kenar = max(acilar, default=(0, 0))
    # Kol genişliği: kol ucunun 0,3 m içinde aks yönündeki kesitin taşıt yolundaki uzunluğu (iki kolda).
    kesitler = [round(QgsGeometry.fromPolylineXY([p(2, en), p(-14, en)]).intersection(tasit).length(), 3)
                for en in (L - 0.3, -(L - 0.3))]
    _ok("çekiç: 1 cep; ön kenar 2 x 9 m ve aksa dik (± 0,5°); cebin bütün düz kenarları aksa dik ya da paralel",
        s.get("donus_cebi") == 1 and abs(on_kenar[0] - 2 * L) < 0.05 and abs(on_kenar[1] - 90.0) <= 0.5
        and all(min(abs(x - 90.0), x) <= 0.5 for _u, x in acilar), f"L {L} W {W} kenarlar {acilar}")
    _ok(f"kol genişliği >= 6,1 m (6,0 m taşıt yolunda 6,1'e çıkar); iki kolda da {W:g} m",
        W == m.CEKIC_EN_AZ_KOL and all(abs(x - W) < 0.02 for x in kesitler), f"{kesitler}")
    ic = [tasit.contains(nokta(-0.3, L - 0.3)), tasit.contains(nokta(-W + 0.3, -(L - 0.3)))]
    dis = [not tasit.contains(nokta(0.5, 0)), not tasit.contains(nokta(-W - 3.0, L - 0.3))]
    parcalar = platform.asGeometryCollection() if platform.isMultipart() else [platform]
    # Bileşenlerin birleşiminde kalan sıfır alanlı kıl boşluklar delik sayılmaz.
    delikler = [QgsGeometry.fromPolygonXY([h]).area() for h in parcalar[0].asPolygon()[1:]] if parcalar else []
    _ok("kol uçları taşıt yolu, kolların önü ve arkası değil; platform tek parça, deliksiz",
        all(ic) and all(dis) and len(parcalar) == 1 and all(a < 0.01 for a in delikler),
        f"{ic} {dis} parça {len(parcalar)} delik {max(delikler, default=0):.4f}")
    # Köşe yuvarlama cebi izler: kol ile gövde arasındaki içbükey köşeler yuvarlanır (platform 1 m: kolun gövdeden
    # taşan 6 m'sinin yarısı eksi kaldırım; taşıt yolu onunla eş merkezli 3 m), kolun dış yarısı tam genişlikte.
    kb = sokak.sol_kaldirim
    platform_kose = [platform.contains(nokta(-W - kb - 0.1, en * (3.0 + kb + 0.1))) for en in (1, -1)]
    tasit_kose = [tasit.contains(nokta(-W - 0.2, en * 3.2)) for en in (1, -1)]
    _ok("kol ile gövde arasındaki köşeler yuvarlanır: platformda ve taşıt yolunda eş merkezli dolgu (iki yanda)",
        all(platform_kose) and all(tasit_kose), f"platform {platform_kose} taşıt {tasit_kose}")
    # Ada kenarı cebi izler: cebin çevresindeki platform sınırının tamamı ada kenarı, ön kenar kaldırım kadar önde.
    dis_halka = QgsGeometry.fromPolylineXY(parcalar[0].asPolygon()[0])
    sinir = dis_halka.intersection(QgsGeometry.fromPointXY(uc).buffer(16, 32))
    acik = sinir.difference(QgsGeometry.unaryUnion(kenar).buffer(0.05, 4)).length()
    yakin = [g for g in kenar if g.distance(QgsGeometry.fromPointXY(uc)) < 15]
    _ok("ada kenarı cebin çevresini tek çizgide izler (platform sınırında açık yok), kaldırım 2 m",
        acik < 0.1 and len(yakin) == 1 and yakin[0].distance(nokta(2.0, 0)) < 0.02
        and yakin[0].distance(nokta(-1.0, L + 2.0)) < 0.02, f"açık {acik:.3f} m, {len(yakin)} kenar")
    yazilan = [(f["DonusCebi"], f["DonusCebiTipi"]) for f in cizgi.getFeatures()
               if f["mpyy_tur"] == "Yolorta" and f["DonusCebi"]]

    def anlik():
        tur = {}
        for f in k["DigerYolNesneleri"].getFeatures():
            tur.setdefault(f["DigerYolNesneTip"], []).append(f.geometry())
        kenar_ = [f.geometry() for f in k["AdaKenari"].getFeatures()]
        return {t: QgsGeometry.unaryUnion(v) for t, v in tur.items()}, sum(g.length() for g in kenar_)

    def fark(x, y):
        return max(x[0][t].symDifference(y[0][t]).area() for t in x[0]) if set(x[0]) == set(y[0]) else 1e9
    cizim = anlik()
    s_tam = yol_agini_guncelle()
    tam = anlik()
    sokak_f = next(f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta" and f["DonusCebi"])
    s_yerel = yol_agini_guncelle(eski={sokak_f.id(): (QgsGeometry(sokak_f.geometry()),
                                                     m.yari_genislik(m.profil_alanlardan(sokak_f)))})
    yerel = anlik()
    _ok("DonusCebiTipi = Cekic yazılır; Yol Çiz, tam kurma ve yerel kurma aynı cebi verir",
        yazilan == [(m.CEKIC_KOL_YARI_UZUNLUGU, m.CEKIC)] and fark(cizim, tam) < 0.05 and fark(tam, yerel) < 0.05
        and abs(cizim[1] - tam[1]) < 0.5 and abs(tam[1] - yerel[1]) < 0.05 and s_yerel.get("yerel")
        and not s_tam["hata"], f"{yazilan} {fark(cizim, tam):.3f} {fark(tam, yerel):.3f} yerel {s_yerel.get('yerel')} "
        f"kenar {cizim[1]:.2f}/{tam[1]:.2f}/{yerel[1]:.2f} {s_tam['hata']}")

    # Elle kol genişliği 8 m: alana yazılır, ağ kurulunca da 8 m.
    s2 = m.YolProfili(**{**sokak.__dict__, "donus_cebi_kol": 8.0})
    m.yol_ekle(_line([(800, 100), (800, 220)]), s2, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    yol_agini_guncelle()
    uc2 = QgsPointXY(X0 + 800, Y0 + 220)
    tasit2 = _cep_olcumu(k, uc2)[0]
    kesit = QgsGeometry.fromPolylineXY([QgsPointXY(uc2.x() + L - 0.3, uc2.y() + 2),
                                        QgsPointXY(uc2.x() + L - 0.3, uc2.y() - 14)]).intersection(tasit2).length()
    kol = [f["DonusCebiKolGenisligi"] for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"
           and f["DonusCebi"] and f.geometry().boundingBox().xMinimum() - X0 > 790]
    _ok("elle verilen 8 m kol genişliği alana yazılır, ağ yeniden kurulunca kol 8 m",
        kol == [8.0] and abs(kesit - 8.0) < 0.02, f"{kol} {kesit:.3f}")

    # Eski plan (alan yok): çekiç seçilse de cep daire; alanlı plandaki daire cebiyle aynı.
    daire = m.YolProfili(**{**sokak.__dict__, "donus_cebi_tipi": m.DAIRE})
    k2, cizgi2 = _cekic_plani(tmpdir, "cekic_eski", alansiz=True)
    m.yol_ekle(_line([(-500, 100), (1500, 100)]), ana, k2["Yolorta"], k2["DigerYolNesneleri"], k2["AdaKenari"])
    m.yol_ekle(_line([(150, 100), (150, 250)]), sokak, k2["Yolorta"], k2["DigerYolNesneleri"], k2["AdaKenari"])
    uc3 = QgsPointXY(X0 + 150, Y0 + 250)
    eski_cizim = _cep_olcumu(k2, uc3)[0]
    yol_agini_guncelle()
    eski_tam = _cep_olcumu(k2, uc3)[0]
    alanlar_yok = "DonusCebiTipi" not in cizgi2.fields().names()
    k3, _c3 = _cekic_plani(tmpdir, "cekic_daire")
    m.yol_ekle(_line([(-500, 100), (1500, 100)]), ana, k3["Yolorta"], k3["DigerYolNesneleri"], k3["AdaKenari"])
    m.yol_ekle(_line([(150, 100), (150, 250)]), daire, k3["Yolorta"], k3["DigerYolNesneleri"], k3["AdaKenari"])
    yol_agini_guncelle()
    yeni_daire = _cep_olcumu(k3, uc3)[0]
    yuvarlak = eski_tam.contains(QgsGeometry.fromPointXY(QgsPointXY(uc3.x() + 6.3, uc3.y() + 6.3)))
    _ok("alanı olmayan eski planda cep daire (Yol Çiz ve tam kurma), alanlı plandaki daireyle aynı",
        alanlar_yok and yuvarlak and eski_cizim.symDifference(eski_tam).area() < 0.05
        and eski_tam.symDifference(yeni_daire).area() < 0.05,
        f"alan yok {alanlar_yok} {eski_cizim.symDifference(eski_tam).area():.3f} "
        f"{eski_tam.symDifference(yeni_daire).area():.3f}")
    QgsProject.instance().clear()
    QgsApplication.processEvents()


def test_cep_paneli():
    from qgis.core import QgsSettings
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.maptools.mpyy_road_panel import YolProfilPaneli, kayitli_profil

    print("Yol Çiz paneli: dönüş cebi biçimi")
    panel = YolProfilPaneli(m.YolProfili())
    gelen = []
    panel.profilDegisti.connect(gelen.append)
    panel.cmb_cep_tipi.setCurrentIndex(panel.cmb_cep_tipi.findData(m.CEKIC))
    p = panel.profil()
    deger = QgsSettings().value("pln3113_nip/mpyy_yol/donus_cebi_tipi")
    _ok("Çekiç seçilince cep 9,0 m kol yarı uzunluğuyla açılır, kol genişliği etkin, ayara yazılır",
        p.donus_cebi_tipi == m.CEKIC and p.donus_cebi == 9.0 and panel.cep_kol.isEnabled() and bool(gelen)
        and deger == m.CEKIC and panel.lbl_cep.text().startswith("Çekiç"), f"{p} {deger}")
    panel.cep_kol.setValue(7.5)
    yeni = YolProfilPaneli()
    k = kayitli_profil()
    _ok("biçim ve kol genişliği QgsSettings ile hatırlanır (yeni panel Çekiç, 7,5 m açılır)",
        k.donus_cebi_tipi == m.CEKIC and k.donus_cebi_kol == 7.5 and yeni.profil().donus_cebi_tipi == m.CEKIC
        and yeni.profil().donus_cebi_kol == 7.5, str(k))
    yeni.cep_kol.setValue(6.0)
    yeni.cmb_cep_tipi.setCurrentIndex(yeni.cmb_cep_tipi.findData(m.DAIRE))
    _ok("Otomatik kol genişliği profilde 0; Daire seçilince kol genişliği devre dışı",
        yeni.profil().donus_cebi_kol == 0.0 and not yeni.cep_kol.isEnabled()
        and kayitli_profil().donus_cebi_tipi == m.DAIRE)
    yeni.cep.ayarla(0.0)
    panel.deleteLater()
    yeni.deleteLater()


def run_all(tmpdir):
    test_kaydirici()
    test_sembol_birimleri()
    test_kose_yaricapi(tmpdir)
    test_kavsak_sinifi(tmpdir)
    test_l_kosesi_diken()
    test_kavisli_yol(tmpdir)
    test_izgarali_bindirme_hatasi()
    test_ilerleme_ve_iptal(tmpdir)
    test_donus_cebi(tmpdir)
    test_daire_cebi_egik(tmpdir)
    test_cekic_cebi(tmpdir)
    test_cep_paneli()
    test_asimetrik_kaldirim(tmpdir)
    test_resmi_cep_ve_geri_al(tmpdir)
    test_resmi_sema(tmpdir)
    test_birlesik_fonksiyon(tmpdir)
    test_uclari_bagla()
    test_yakalama(tmpdir)
    test_kavsak_tasi(tmpdir)
    test_elle_cizilen_aks(tmpdir)
    test_yerel_tam(tmpdir)
    test_izleyici(tmpdir)
    test_izleyici_iki_plan(tmpdir)
    test_tek_adimda_geri_al(tmpdir)
    test_refujlu_ag(tmpdir)
    test_buyuk_ag(tmpdir)
    test_dugumden_dugume(tmpdir)
    test_genislik_sembolu(tmpdir)
    test_eski_sembol_orani(tmpdir)
    test_bos_geometri_dizini()
    test_ada_birlesmesi(tmpdir)
    test_ada_birlesmesi_paylasilan_blok(tmpdir)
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
