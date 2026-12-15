# -*- coding: utf-8 -*-
"""QGIS testi: yolsuz (elle çizilmiş) ada kenarı.

Yol olmayan yerde adayı kapatan çizgi: AdaKenari (ÖNERİLEN), ElleKenar = 1.
- Doğusu açık blok (iki yatay yol, batıda dikey yol) elle kenarla kapanınca ada olur.
- Yol Ağını Onar (tam kurma) elle kenarı silmez; ada yerinde kalır.
- Adayı baştan sona kesen ikinci elle kenar adayı böler (parçalar aynı nitelikle).
- Yol platformunun içinde kalan kısım atılır; tamamen platformdaki çizgi reddedilir.
- Ucu hiçbir kenara değmeyen kenar açık uç sayılır (araç uyarır), ada oluşmaz.
- Sonradan üstünden yol geçerse (ağ kurma, Yol Ağını Onar, yol aracı) kenarın platformdaki kısmı kesilir;
  Ctrl+Z yolu ve kesimi birlikte geri alır.
- Eski veritabanında ElleKenar alanı yoksa eklenir; e-Plan ön denetimi alanı XSD dışı saymaz.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_elle_ada_kenari_qgis
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import QgsApplication, QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayerUtils  # noqa: E402

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0


def _ok(name, condition, detail=""):
    print(f"  [{'PASS' if condition else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))


def _line(pts):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in pts])


def _elle(cizgi):
    return [f for f in cizgi.getFeatures(QgsFeatureRequest().setFilterExpression(
        "\"mpyy_tur\" = 'AdaKenari' AND \"ElleKenar\" = 1"))]


def _adalar(alan):
    return [f for f in alan.getFeatures() if not f["mpyy_tur"] or f["mpyy_tur"] not in
            ("DigerYolNesneleri", "PlanSiniri")]


def run_all(tmp):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    project = QgsProject.instance()
    gpkg = os.path.join(tmp, "plan.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    _ok("yeni veritabanında ElleKenar alanı var", cizgi.fields().indexOf("ElleKenar") >= 0)
    fi = cizgi.fields().indexOf("fonksiyon")
    cizgi.startEditing()
    for pts in ([(-50, 0), (450, 0)], [(-50, 200), (450, 200)], [(0, -50), (0, 250)]):
        cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line(pts), {fi: "İKİNCİ DERECE YOL"}))
    cizgi.commitChanges()
    yol_agini_guncelle()
    once = len(_adalar(alan))
    print("Yolsuz ada kenarı:", once, "ada")

    try:
        pa.elle_ada_kenari_ekle(_line([(100, -3), (200, -3)]))
        reddedildi = False
    except ValueError:
        reddedildi = True
    _ok("tamamen yol platformundaki çizgi reddedilir", reddedildi)

    s = pa.hat_ekle(pa.ELLE_ADA_KENARI, _line([(300, -20), (300, 220)]))
    elle = _elle(cizgi)
    _ok("elle kenar yazıldı (AdaKenari, ÖNERİLEN, ElleKenar=1)", len(elle) == 1
        and elle[0]["fonksiyon"] == "ADA KENARI (ÖNERİLEN)" and elle[0]["AdaKenariCizgiTip"] == "Onerilen")
    ust, alt_ = elle[0].geometry().boundingBox().yMaximum() - Y0, elle[0].geometry().boundingBox().yMinimum() - Y0
    _ok("yol platformundaki uçlar kırpıldı", 180 < ust < 200 and 0 < alt_ < 20, f"{alt_:.1f}..{ust:.1f}")
    adalar = _adalar(alan)
    kapali = [f for f in adalar if f.geometry().boundingBox().xMaximum() <= X0 + 300.5
              and f.geometry().boundingBox().xMinimum() >= X0 - 0.5 and f.geometry().area() > 20000]
    _ok("açık blok kapandı: yeni ada", s["yeni_ada"] >= 1 and len(kapali) == 1,
        f"yeni {s['yeni_ada']}, {[round(f.geometry().area()) for f in adalar]}")
    ada_alani = kapali[0].geometry().area() if kapali else 0

    yol_agini_guncelle()  # Yol Ağını Onar: tam kurma
    _ok("Yol Ağını Onar elle kenarı silmez", len(_elle(cizgi)) == 1)
    kapali2 = [f for f in _adalar(alan) if abs(f.geometry().area() - ada_alani) < 50]
    _ok("ada onarımdan sonra yerinde", len(kapali2) == 1, str([round(f.geometry().area()) for f in _adalar(alan)]))

    s2 = pa.elle_ada_kenari_ekle(_line([(150, -20), (150, 220)]))
    parcalar = [f for f in _adalar(alan) if f.geometry().boundingBox().xMaximum() <= X0 + 300.5
                and f.geometry().area() > 5000]
    _ok("ikinci elle kenar adayı böler", s2["bolunen_ada"] == 1 and len(parcalar) == 2,
        f"{s2} {[round(f.geometry().area()) for f in parcalar]}")

    from pln3113_nip.core.eplan_denetim import eplan_on_denetim
    bulgular = eplan_on_denetim().get("bulgular", [])
    _ok("e-Plan ön denetimi ElleKenar'ı XSD dışı saymaz", not any("ElleKenar" in str(b.get("aciklama", ""))
                                                               for b in bulgular))

    # Regresyon: çizginin uçları ada sınırından ~1e-7 m ayrık (yol platformunda kırpılan çizgide olur): düğümleme
    # değme saymaz, uç sarkık kalır ve ada sessizce bölünmezdi.
    sol = [f for f in _adalar(alan) if f.geometry().boundingBox().xMaximum() <= X0 + 150.5
           and f.geometry().boundingBox().xMinimum() >= X0 - 0.5 and f.geometry().area() > 5000]
    _ok("yakın ucu sınaması için sol ada var", len(sol) == 1, str(len(sol)))
    if sol:
        kutu = sol[0].geometry().boundingBox()
        kenar_once = len(_elle(cizgi))
        hat = QgsGeometry.fromPolylineXY([QgsPointXY(X0 + 75.0, kutu.yMinimum() + 3e-7),
                                          QgsPointXY(X0 + 75.0, kutu.yMaximum() - 3e-7)])
        s4 = pa.elle_ada_kenari_ekle(hat)
        _ok("uçları sınırdan 3e-7 m ayrık elle kenar adayı böler", s4["bolunen_ada"] == 1 and not s4["bolunemeyen"],
            str(s4))
        cizgi.startEditing()
        cizgi.deleteFeatures([f.id() for f in _elle(cizgi) if f.geometry().boundingBox().xMaximum() < X0 + 100])
        cizgi.commitChanges()
        _ok("sınama kenarı temizlendi", len(_elle(cizgi)) == kenar_once, str(len(_elle(cizgi))))

    # Bölme yine de başarısız olursa kenar kalmaz ve kullanıcıya nedeni söylenir (eskiden sessizce yutulurdu).
    once_fid = {f.id() for f in _elle(cizgi)}
    ada_once = len(_adalar(alan))
    asil_bol = pa.ada_bol

    def bozuk(*_a, **_k):
        raise ValueError("deneme hatası")
    pa.ada_bol = bozuk
    try:
        try:
            pa.elle_ada_kenari_ekle(_line([(225, -20), (225, 220)]))
            mesaj = None
        except ValueError as exc:
            mesaj = str(exc)
    finally:
        pa.ada_bol = asil_bol
    _ok("bölünemeyen elle kenar reddedilir, neden söylenir", mesaj is not None and "deneme hatası" in mesaj, str(mesaj))
    _ok("bölünemeyen elle kenar katmanda kalmaz", {f.id() for f in _elle(cizgi)} == once_fid and len(_adalar(alan)) == ada_once)

    # Açık uç: kenar yolun ada kenarına ya da plan sınırına yakalanmazsa blok kapanmaz, araç uyarır.
    _ok("yakalanmış elle kenarlar açık uç saymaz", s["acik_uc"] == 0 and s2["acik_uc"] == 0,
        f"{s['acik_uc']} {s2['acik_uc']}")
    ada_sayisi = len(_adalar(alan))
    s3 = pa.elle_ada_kenari_ekle(_line([(380, -5), (380, ust - 3)]))
    _ok("ucu 3 m açık kenar uyarı verir, ada oluşmaz", s3["acik_uc"] == 1 and s3["yeni_ada"] == 0
        and len(_adalar(alan)) == ada_sayisi, str(s3))
    cizgi.startEditing()
    cizgi.deleteFeatures([f.id() for f in _elle(cizgi) if f.geometry().boundingBox().xMinimum() > X0 + 350])
    cizgi.commitChanges()

    _yol_elle_kenari_keser(project, alan, cizgi, fi)

    # Eski veritabanı: alan yok -> eklenir
    from pln3113_nip.core.nip_workspace import elle_kenar_alani_tamamla
    from qgis.core import QgsVectorLayer
    eski = os.path.join(tmp, "eski.gpkg")
    create_nip_workspace(eski, schema_type="mpyy_birlesik")
    import sqlite3
    con = sqlite3.connect(eski)
    con.execute("ALTER TABLE nip_cizgi DROP COLUMN ElleKenar")
    con.commit()
    con.close()
    lyr = QgsVectorLayer(f"{eski}|layername=nip_cizgi", "c", "ogr")
    _ok("eski veritabanında alan yok (sınama düzeni)", lyr.fields().indexOf("ElleKenar") < 0)
    _ok("eski veritabanına alan eklenir", elle_kenar_alani_tamamla(lyr) and lyr.fields().indexOf("ElleKenar") >= 0)
    del lyr
    project.clear()
    return all(_RESULTS)


def _platform(alan):
    return QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures(QgsFeatureRequest().setFilterExpression(
        "\"mpyy_tur\" = 'DigerYolNesneleri'"))])


def _yoldaki_boy(alan, cizgi):
    p = _platform(alan)
    return sum(f.geometry().intersection(p).length() for f in _elle(cizgi))


def _yol_elle_kenari_keser(project, alan, cizgi, fi):
    """Elle kenarların (x = 150 ve x = 300) üstünden sonradan yol geçer: yol platformundaki kısım kesilir."""
    from qgis.PyQt.QtCore import QEventLoop, QTimer

    from pln3113_nip.core import mpyy_road as m
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici, yol_agini_guncelle

    def bekle(ms=1500):
        dongu = QEventLoop()
        QTimer.singleShot(ms, dongu.quit)
        dongu.exec()

    def durum():
        return sorted((round(f.geometry().length(), 3), f.geometry().asWkt(3)) for f in _elle(cizgi))

    print("Yol elle kenarın üstünden geçer")
    once = durum()
    toplam = sum(b for b, _w in once)
    izleyici = YolAgiIzleyici(gecikme_ms=100)
    gelen, hatalar = [], []
    izleyici.guncellendi.connect(gelen.append)
    izleyici.hata.connect(hatalar.append)
    izleyici.etkin(True)
    alan.startEditing()
    cizgi.startEditing()
    cizgi.beginEditCommand("yol çiz")
    cizgi.addFeature(QgsVectorLayerUtils.createFeature(cizgi, _line([(0, 100), (450, 100)]),
                                                       {fi: "İKİNCİ DERECE YOL"}))
    cizgi.endEditCommand()
    bekle()
    sonra = durum()
    yoldaki = _yoldaki_boy(alan, cizgi)
    kalan = sum(b for b, _w in sonra)
    _ok("ağ kurulunca elle kenarın yoldaki boyu 0", len(gelen) == 1 and not hatalar and yoldaki < 0.01,
        f"kurma {len(gelen)} hata {hatalar} yoldaki {yoldaki:.3f}")
    _ok("yolun iki yanındaki parçalar kalır", len(sonra) == 2 * len(once) and toplam - 60 < kalan < toplam - 10,
        f"{len(once)} -> {len(sonra)} parça, {toplam:.1f} -> {kalan:.1f} m")
    gelen.clear()
    cizgi.undoStack().undo()  # tek Ctrl+Z: yol, ağ ve elle kenar kesimi birlikte
    bekle(800)
    _ok("tek Ctrl+Z yolu ve elle kenar kesimini birlikte geri alır", durum() == once and not gelen,
        f"{len(durum())} parça, kurma {len(gelen)}")
    cizgi.undoStack().redo()
    bekle(800)
    _ok("Ctrl+Y kesimi yineler", durum() == sonra, str(len(durum())))
    izleyici.etkin(False)
    alan.commitChanges()
    cizgi.commitChanges()

    yol_agini_guncelle()  # Yol Ağını Onar: tam kurma
    onar = durum()
    _ok("Yol Ağını Onar sonrası aynı sonuç", len(onar) == len(sonra) and _yoldaki_boy(alan, cizgi) < 0.01
        and abs(sum(b for b, _w in onar) - kalan) < 0.05, f"{len(onar)} parça {sum(b for b, _w in onar):.2f} m")

    # Plan Çiz yol aracının yolu (yol_ekle): ağ kurulmadan, yolun kendi düzenleme adımında kesilir.
    k, _eksik = MpyyYolCizimAraci.katmanlari_bul()
    p = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=2.0, sag_kaldirim=2.0, kose_yaricapi=4.0)
    sayi = len(onar)
    cizgi.startEditing()
    alan.startEditing()
    sayac = m.yol_ekle(_line([(120, 160), (330, 160)]), p, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    yoldaki = _yoldaki_boy(alan, cizgi)
    _ok("yol aracının yolu elle kenarı keser", sayac.get("kesilen_elle_kenar") == 2 and yoldaki < 0.01
        and len(_elle(cizgi)) == sayi + 2, f"{sayac.get('kesilen_elle_kenar')} yoldaki {yoldaki:.3f} "
        f"{sayi} -> {len(_elle(cizgi))}")
    # Kesim yolun "MPYY yol platformu" adımındadır; aynı ⟨ağ n⟩ etiketli tarih adımıyla (AgGeriAlma) tek Ctrl+Z.
    yigin = cizgi.undoStack()
    etiket = yigin.text(yigin.index() - 1).rsplit("⟨", 1)[-1]
    _ok("kesim yolun düzenleme adımında", any(yigin.text(i).startswith("MPYY yol platformu")
                                             for i in range(yigin.count())) and yigin.count() <= 2,
        str([yigin.text(i) for i in range(yigin.count())]))
    while yigin.canUndo() and yigin.text(yigin.index() - 1).endswith(etiket):
        yigin.undo()
    _ok("yol aracında Ctrl+Z kesimi de geri alır", durum() == onar, str(len(durum())))
    cizgi.rollBack()
    alan.rollBack()

    # Yerel kurma: var olan aks taşınır, yalnız çevresi kurulur; elle kenar yeni yerde de kesilir.
    aks = next(f for f in cizgi.getFeatures(QgsFeatureRequest().setFilterExpression("\"mpyy_tur\" = 'Yolorta'"))
               if abs(f.geometry().boundingBox().yMinimum() - (Y0 + 100)) < 0.01
               and f.geometry().boundingBox().height() < 0.01)
    g = aks.geometry()
    g.translate(0, 30)
    izleyici.etkin(True)
    gelen.clear()
    alan.startEditing()
    cizgi.startEditing()
    cizgi.beginEditCommand("aks taşı")
    cizgi.changeGeometry(aks.id(), g)
    cizgi.endEditCommand()
    bekle()
    yoldaki = _yoldaki_boy(alan, cizgi)
    _ok("yerel kurmada da elle kenarın yoldaki boyu 0", len(gelen) == 1 and gelen[0].get("yerel") and yoldaki < 0.01,
        f"kurma {len(gelen)} yerel {gelen[0].get('yerel') if gelen else None} yoldaki {yoldaki:.3f} {hatalar}")
    izleyici.etkin(False)
    alan.commitChanges()
    cizgi.commitChanges()


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-elle-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmp = tempfile.mkdtemp(prefix="nip-elle-")
    try:
        return run_all(tmp)
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"\n{sum(_RESULTS)}/{len(_RESULTS)} PASS")
        if owns:
            app.exitQgis()
        profile.cleanup()


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
