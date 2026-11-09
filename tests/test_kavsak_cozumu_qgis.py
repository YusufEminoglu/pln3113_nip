# -*- coding: utf-8 -*-
"""Kavşak çözümleri: düğüme sonradan uygulanan kavşak tipi (QGIS ile)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qgis.core import QgsApplication, QgsGeometry, QgsPointXY, QgsProject  # noqa: E402

X0, Y0 = 500000.0, 4200000.0
_RESULTS: list[bool] = []


def _ok(name, condition, detail=""):
    _RESULTS.append(bool(condition))
    print(f"  [{'PASS' if condition else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


def _line(pts):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in pts])


def _nokta(x, y):
    return QgsPointXY(X0 + x, Y0 + y)


def _kur(tmpdir, ad):
    """Refüjlü ana yol (doğu-batı) ve kuzeyden ona bağlanan, refüjsüz yan yol; ağ kurulmuş."""
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, f"{ad}.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    ana = m.YolProfili(yol_tipi="1DereceYol", serit_sayisi=2, serit_genisligi=3.5, refuj=2.0,
                       sol_kaldirim=3.0, sag_kaldirim=3.0)
    yan = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=2.0, sag_kaldirim=2.0)
    m.yol_ekle(_line([(0, 100), (300, 100)]), ana, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    m.yol_ekle(_line([(150, 100), (150, 250)]), yan, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    m.yol_ekle(_line([(250, 100), (250, 250)]), yan, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    m.yol_ekle(_line([(150, 250), (300, 250)]), yan, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    yol_agini_guncelle()  # düğümlerde bölme
    return k


def _turler(k, x, y):
    n = QgsGeometry.fromPointXY(_nokta(x, y))
    return sorted(f["DigerYolNesneTip"] for f in k["DigerYolNesneleri"].getFeatures() if f.geometry().contains(n))


def _birlesim(k, tip):
    return QgsGeometry.unaryUnion([f.geometry() for f in k["DigerYolNesneleri"].getFeatures()
                                   if f["DigerYolNesneTip"] == tip])


def test_sag_giris_cikis(tmpdir):
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Sağ giriş – sağ çıkış: ana yolun refüjü kavşakta kesintisiz")
    k = _kur(tmpdir, "sgsc")
    _ok("varsayılan kavşakta ana yolun refüjü düğümde açıktır (taşıt yolu)", _turler(k, 150.3, 100.4) == ["TasitYolu"],
        str(_turler(k, 150.3, 100.4)))
    _ok("varsayılan T kavşağında açıklık refüjün tam genişliğinden geçer (aksın öbür yanı da taşıt yolu)",
        _turler(k, 150.3, 99.3) == ["TasitYolu"], str(_turler(k, 150.3, 99.3)))
    _ok("açıklığın iki ucunda refüj burnu yarım daire: köşe taşıt yolu, burnun ucu refüj",
        _turler(k, 146.3, 99.2) == ["TasitYolu"] and _turler(k, 153.7, 100.8) == ["TasitYolu"]
        and _turler(k, 146.3, 100.0) == ["Refuj"] and _turler(k, 153.7, 100.0) == ["Refuj"],
        f"{_turler(k, 146.3, 99.2)} {_turler(k, 146.3, 100.0)}")
    s = kc.cozum_ata(kc.SAG_GIRIS_CIKIS, _nokta(153, 104))
    refuj = _birlesim(k, "Refuj")
    hat = _line([(120, 100), (180, 100)])
    cakisma = _birlesim(k, "TasitYolu").intersection(refuj).area()
    _ok("çözüm düğüme oturur; refüj düğümden kesintisiz geçer, taşıt yoluyla çakışmaz",
        s["nokta"].sqrDist(_nokta(150, 100)) < 1e-6 and _turler(k, 150.3, 100.4) == ["Refuj"]
        and refuj.contains(hat) and cakisma < 0.01, f"{_turler(k, 150.3, 100.4)} çakışma {cakisma:.3f}")
    _ok("yan yol kendi tarafındaki taşıt yoluna bağlanır, köşeleri yuvarlı kalır; karşı taraf değişmez",
        _turler(k, 150, 104) == ["TasitYolu"] and _turler(k, 150, 96) == ["TasitYolu"]
        and _turler(k, 150, 90.5) == ["Kaldirim"], f"{_turler(k, 150, 104)} {_turler(k, 150, 90.5)}")
    katman = kc.cozum_katmani()
    _ok("çözüm GeoPackage'taki kavşak çözümü tablosunda saklanır (tek nokta)",
        katman is not None and katman.featureCount() == 1 and kc.TABLO in katman.source())
    yol_agini_guncelle()  # tam kurma
    _ok("ağ baştan kurulunca çözüm yeniden uygulanır", _turler(k, 150.3, 100.4) == ["Refuj"]
        and _birlesim(k, "Refuj").contains(hat), str(_turler(k, 150.3, 100.4)))
    # Yan yolun aksı biraz bükülünce yerel kurma çözümü korur.
    from pln3113_nip.core.mpyy_road import profil_alanlardan, yari_genislik
    yan = next(f for f in k["Yolorta"].getFeatures() if f.geometry().boundingBox().width() < 1
               and abs(f.geometry().boundingBox().xMinimum() - X0 - 150) < 1e-3)
    eski = {yan.id(): (QgsGeometry(yan.geometry()), yari_genislik(profil_alanlardan(yan)))}
    alt = getattr(k["Yolorta"], "layer", k["Yolorta"])
    alt.startEditing()
    alt.changeGeometry(yan.id(), _line([(150, 100), (155, 175), (150, 250)]))
    alt.commitChanges()
    yol_agini_guncelle(eski=eski)
    _ok("yan yol aksı değişince yerel kurmada da refüj sürekli kalır", _turler(k, 150.3, 100.4) == ["Refuj"]
        and _birlesim(k, "Refuj").contains(hat), str(_turler(k, 150.3, 100.4)))
    # Refüjsüz yolların düğümüne uygulanamaz.
    try:
        kc.cozum_ata(kc.SAG_GIRIS_CIKIS, _nokta(250, 250))
        hata = ""
    except ValueError as exc:
        hata = str(exc)
    _ok("refüjlü ana yolu olmayan düğümde açık hata verir", "refüj" in hata, hata)
    _ok("çözüm kaldırılınca düğüm varsayılan kavşağa döner (refüj yeniden açılır)",
        kc.cozum_kaldir(_nokta(150, 100)) and _turler(k, 150.3, 100.4) == ["TasitYolu"]
        and katman.featureCount() == 0, str(_turler(k, 150.3, 100.4)))
    QgsProject.instance().clear()


def test_harita_araci(tmpdir):
    """Plan Çiz aracı: düğüm üzerinde işaret, tıklayınca çözüm atanır; kaldır kipinde kalkar."""
    from qgis.gui import QgsMapMouseEvent
    from qgis.PyQt.QtCore import QEvent, QPoint, QSize, Qt
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.maptools.kavsak_cozumu_tool import KALDIR, KavsakCozumuAraci
    from pln3113_nip.tests.test_yol_agi_qgis import _iface

    print("Kavşak çözümü harita aracı (fare olaylarıyla)")
    k = _kur(tmpdir, "arac")
    iface = _iface()
    canvas = iface.mapCanvas()
    canvas.resize(QSize(1000, 1000))
    canvas.setDestinationCrs(k["Yolorta"].crs())
    canvas.setExtent(k["Yolorta"].extent())
    canvas.refresh()

    def olay(arac, tur, x, y, dugme=Qt.MouseButton.LeftButton):
        p = canvas.getCoordinateTransform().transform(_nokta(x, y))
        e = QgsMapMouseEvent(canvas, tur, QPoint(int(round(p.x())), int(round(p.y()))), dugme, dugme,
                             Qt.KeyboardModifier.NoModifier)
        (arac.canvasMoveEvent if tur == QEvent.Type.MouseMove else arac.canvasReleaseEvent)(e)

    arac = KavsakCozumuAraci(iface, kc.SAG_GIRIS_CIKIS)
    arac.activate()
    olay(arac, QEvent.Type.MouseMove, 154, 103)
    gorunur = arac.isaret.isVisible() and arac.isaret.center().sqrDist(_nokta(150, 100)) < 1e-6
    olay(arac, QEvent.Type.MouseButtonRelease, 154, 103)
    _ok("imleç düğüme yaklaşınca işaret düğüme oturur; tıklayınca çözüm uygulanır",
        gorunur and _turler(k, 150.3, 100.4) == ["Refuj"], f"{gorunur} {_turler(k, 150.3, 100.4)}")
    arac.deactivate()
    kaldir = KavsakCozumuAraci(iface, KALDIR)
    kaldir.activate()
    olay(kaldir, QEvent.Type.MouseButtonRelease, 151, 99)
    _ok("kaldır kipinde tıklanan düğümün çözümü kalkar", _turler(k, 150.3, 100.4) == ["TasitYolu"]
        and kc.cozum_katmani().featureCount() == 0, str(_turler(k, 150.3, 100.4)))
    kaldir.deactivate()
    # Kanalize: ölçü penceresi (son değerler hatırlanır) ve araçla atama.
    from qgis.core import QgsSettings
    from qgis.PyQt.QtCore import QTimer
    from qgis.PyQt.QtWidgets import QApplication
    from pln3113_nip.maptools.kavsak_cozumu_tool import damla_olculeri
    QgsSettings().setValue("pln3113_nip/damla/uzunluk", 22.0)
    QTimer.singleShot(300, lambda: QApplication.activeModalWidget() and QApplication.activeModalWidget().accept())
    olculer = damla_olculeri()
    _ok("damla ölçü penceresi: KGM varsayılanları, son girilen uzunluk hatırlanır",
        olculer is not None and olculer["uzunluk"] == 22.0 and olculer["bas_yaricap"] == kc.DAMLA_VARSAYILAN["bas_yaricap"],
        str(olculer))
    kanal = KavsakCozumuAraci(iface, kc.KANALIZE, olculer)
    kanal.activate()
    olay(kanal, QEvent.Type.MouseButtonRelease, 152, 102)
    damla = [f for f in kc.cozumleri_oku(kc.cozum_katmani()) if f.tip == kc.KANALIZE]
    _ok("araçla kanalize kavşak: çözüm ölçüleri ve damla geometrisi saklanır",
        len(damla) == 1 and damla[0].olculer.get("uzunluk") == 22.0 and len(damla[0].olculer.get("adalar", [])) == 1,
        str([c.olculer.get("uzunluk") for c in damla]))
    kanal.deactivate()
    QgsSettings().remove("pln3113_nip/damla")
    QgsProject.instance().clear()


def test_yol_ciz(tmpdir):
    """Yol Çiz ile refüjlü yola bağlanan yol: açıklık hemen tam genişlikte ve burunlu, tek Ctrl+Z."""
    import pln3113_nip.core.mpyy_road as m
    from qgis.PyQt.QtCore import QSize
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.tests.test_yol_agi_qgis import _iface

    print("Yol Çiz: yeni T kavşağında refüj açıklığı")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "yolciz.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    ana = m.YolProfili(yol_tipi="1DereceYol", serit_sayisi=2, serit_genisligi=3.5, refuj=2.0,
                       sol_kaldirim=3.0, sag_kaldirim=3.0)
    m.yol_ekle(_line([(0, 100), (300, 100)]), ana, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    iface = _iface()
    iface.mapCanvas().resize(QSize(800, 800))
    iface.mapCanvas().setDestinationCrs(k["Yolorta"].crs())
    iface.mapCanvas().setExtent(k["Yolorta"].extent())
    arac = MpyyYolCizimAraci(iface, m.YolProfili(serit_sayisi=1, serit_genisligi=3.5,
                                                  sol_kaldirim=2.0, sag_kaldirim=2.0))
    arac.activate()
    arac.noktalar = [_nokta(150, 250), _nokta(150, 100)]
    arac._bitir()
    _ok("Yol Çiz'den hemen sonra açıklık refüjün tam genişliğinden geçer, uçları burunlu",
        _turler(k, 150.3, 99.3) == ["TasitYolu"] and _turler(k, 146.3, 99.2) == ["TasitYolu"]
        and _turler(k, 146.3, 100.0) == ["Refuj"], f"{_turler(k, 150.3, 99.3)} {_turler(k, 146.3, 99.2)}")
    arac.deactivate()
    QgsProject.instance().clear()


def test_kanalize(tmpdir):
    """Kanalize kavşak: yan kolda damla adası (PASİF YEŞİL ALAN), iki yanında şerit; kaldırılınca geri döner."""
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Kanalize kavşak: damla adası")
    k = _kur(tmpdir, "kanalize")
    alan = birlesik_katman("alan", QgsProject.instance())
    once = _turler(k, 154.5, 120)
    s = kc.cozum_ata(kc.KANALIZE, _nokta(151, 101))
    damlalar = [f for f in alan.getFeatures() if f["KavsakTuru"] == kc.DAMLA_ADASI]
    bas = QgsGeometry.fromPointXY(_nokta(150, 112.5))
    _ok("yan kolda bir damla adası: PASİF YEŞİL ALAN, başı ana yol kenarından 3 m geride, yaklaşık 25 m",
        len(damlalar) == 1 and damlalar[0]["fonksiyon"] == "PASİF YEŞİL ALAN" and damlalar[0].geometry().contains(bas)
        and 24.0 < damlalar[0].geometry().boundingBox().height() < 26.0, f"{len(damlalar)} {s['uyari']}")
    _ok("damla platformdan oyulur; iki yanında şerit kalır (kaldırımdan alınır); refüj açıklığı tam",
        _turler(k, 150, 112.5) == [] and once == ["Kaldirim"] and _turler(k, 154.5, 120) == ["TasitYolu"]
        and _turler(k, 152.6, 112.5) == ["TasitYolu"] and _turler(k, 150.3, 99.3) == ["TasitYolu"],
        f"{_turler(k, 150, 112.5)} {once} {_turler(k, 154.5, 120)} {_turler(k, 150.3, 99.3)}")
    yol_agini_guncelle()
    _ok("ağ baştan kurulunca damla oyuğu ve genişleme korunur", _turler(k, 150, 112.5) == []
        and _turler(k, 154.5, 120) == ["TasitYolu"], f"{_turler(k, 150, 112.5)} {_turler(k, 154.5, 120)}")
    kc.cozum_ata(kc.KANALIZE, _nokta(150, 100), {"uzunluk": 20.0})
    damlalar = [f for f in alan.getFeatures() if f["KavsakTuru"] == kc.DAMLA_ADASI]
    _ok("yeniden atanınca eski damla silinir, yeni ölçüyle (20 m) tek damla kalır",
        len(damlalar) == 1 and 19.0 < damlalar[0].geometry().boundingBox().height() < 21.0, str(len(damlalar)))
    _ok("çözüm kaldırılınca damla silinir, kaldırım geri gelir",
        kc.cozum_kaldir(_nokta(150, 100)) and not [f for f in alan.getFeatures() if f["KavsakTuru"] == kc.DAMLA_ADASI]
        and _turler(k, 154.5, 120) == ["Kaldirim"] and _turler(k, 150, 112.5) == ["TasitYolu"],
        f"{_turler(k, 154.5, 120)} {_turler(k, 150, 112.5)}")
    QgsProject.instance().clear()


def run_all(tmpdir):
    test_sag_giris_cikis(tmpdir)
    test_harita_araci(tmpdir)
    test_yol_ciz(tmpdir)
    test_kanalize(tmpdir)
    QgsProject.instance().clear()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-kavsak-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-kavsak-")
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
