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


def _otoyol_izgarasi(tmpdir, ad):
    """Ortadaki yatay yol otoyol (y = 100), öbürleri ikinci derece; dokuz düğüm, dört ada."""
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci, adalari_uret
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, f"{ad}.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    # Köşe yoklama noktaları 8 m'lik köşe yayına göre seçilmiş (v1.14 öncesi varsayılan).
    otoyol = m.YolProfili(yol_tipi="ErismeKontrolluKarayoluOtoyol", serit_sayisi=3, serit_genisligi=3.75, refuj=4.0,
                          sol_kaldirim=2.0, sag_kaldirim=2.0, kose_yaricapi=8.0)
    yan = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, refuj=2.0, sol_kaldirim=2.0, sag_kaldirim=2.0,
                       kose_yaricapi=8.0)
    for y, p in ((0, yan), (100, otoyol), (220, yan)):
        m.yol_ekle(_line([(0, y), (400, y)]), p, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    for x in (50, 200, 350):
        m.yol_ekle(_line([(x, -40), (x, 260)]), yan, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    yol_agini_guncelle()
    adalari_uret(secimle=False)
    return k


def test_katli(tmpdir):
    """Katlı kesişme: kavşak yok, üst yol kesintisiz, köşeler keskin; adalar köşeyi geri alır."""
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Katlı kesişme (otoyol x ikinci derece yol)")
    k = _otoyol_izgarasi(tmpdir, "katli")
    alan = birlesik_katman("alan", QgsProject.instance())

    def adalar():
        return [f.geometry() for f in alan.getFeatures() if not f["mpyy_tur"]]

    def cakisma():
        a = adalar()
        platform = _birlesim(k, "TasitYolu").combine(_birlesim(k, "Kaldirim")).combine(_birlesim(k, "Refuj"))
        ada_ada = sum(a[i].intersection(a[j]).area() for i in range(len(a)) for j in range(i + 1, len(a)))
        return ada_ada, sum(g.intersection(platform).area() for g in a)
    kose = QgsGeometry.fromPointXY(_nokta(207.5, 116.75))  # otoyol üst kenarı 115,25; yan yol (refüjlü) sağ kenarı 206,5
    once = (_turler(k, 207.5, 116.75), len(adalar()))
    _ok("bölünmemiş aksların X kesişimi de düğümdür: ilk kurmada refüj burunları yarım daire",
        _turler(k, 195.3, 101.8) == ["TasitYolu"] and _turler(k, 194.5, 100.0) == ["Refuj"]
        and _turler(k, 201.8, 106.2) == ["TasitYolu"], f"{_turler(k, 195.3, 101.8)} {_turler(k, 201.8, 106.2)}")
    s = kc.cozum_ata(kc.KATLI, _nokta(201, 101))
    ada_ada, ada_yol = cakisma()
    _ok("varsayılanda köşe yuvarlanmış (köşe noktası kaldırım); katlı kesişmede köşe keskin, nokta adaya geçer",
        once[0] != [] and _turler(k, 207.5, 116.75) == [] and any(g.contains(kose) for g in adalar())
        and not s["uyari"], f"{once} {_turler(k, 207.5, 116.75)} {s['uyari']}")
    _ok("otoyol düğümden kesintisiz geçer: refüjü sürekli, yan yolun refüjü otoyolun altında kalır",
        _turler(k, 200.3, 100.4) == ["Refuj"] and _birlesim(k, "Refuj").contains(_line([(170, 100), (230, 100)]))
        and _turler(k, 200.3, 108.0) == ["TasitYolu"], f"{_turler(k, 200.3, 100.4)} {_turler(k, 200.3, 108.0)}")
    _ok("adalar çakışmaz, platformla çakışmaz; ada sayısı değişmez", ada_ada < 0.05 and ada_yol < 0.05
        and len(adalar()) == once[1], f"{ada_ada:.3f} {ada_yol:.3f} {len(adalar())}/{once[1]}")
    yol_agini_guncelle()
    ada_ada, ada_yol = cakisma()
    _ok("ağ baştan kurulunca katlı kesişme korunur, çakışma yok", _turler(k, 207.5, 116.75) == []
        and _turler(k, 200.3, 100.4) == ["Refuj"] and ada_ada < 0.05 and ada_yol < 0.05,
        f"{_turler(k, 207.5, 116.75)} {ada_ada:.3f} {ada_yol:.3f}")
    try:
        kc.cozum_ata(kc.KATLI, _nokta(200, 220))  # T değil ama dört kollu; geçerli
        kc.cozum_kaldir(_nokta(200, 220))
        hata = ""
        kc.cozum_ata(kc.KATLI, _nokta(125, 160))  # yakında düğüm yok
    except ValueError as exc:
        hata = str(exc)
    _ok("başka dört kollu düğüme verilip kaldırılabilir; düğüm olmayan yerde açık hata", "kavşak düğümü" in hata, hata)
    _ok("çözüm kaldırılınca köşe yeniden yuvarlanır", kc.cozum_kaldir(_nokta(200, 100))
        and _turler(k, 207.5, 116.75) != [] and cakisma()[0] < 0.05 and cakisma()[1] < 0.05,
        str(_turler(k, 207.5, 116.75)))
    QgsProject.instance().clear()


def test_cozum_dugumu_izler(tmpdir):
    """Düğüm kayınca (yan yolun ucu ana yol boyunca kaydırılınca) çözüm yeni düğüme taşınır."""
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.mpyy_road import profil_alanlardan, yari_genislik
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Kavşak çözümü düğümü izler")
    k = _kur(tmpdir, "izler")
    kc.cozum_ata(kc.SAG_GIRIS_CIKIS, _nokta(150, 100))
    yan = next(f for f in k["Yolorta"].getFeatures() if f.geometry().boundingBox().width() < 1
               and abs(f.geometry().boundingBox().xMinimum() - X0 - 150) < 1e-3)
    eski = {yan.id(): (QgsGeometry(yan.geometry()), yari_genislik(profil_alanlardan(yan)))}
    alt = getattr(k["Yolorta"], "layer", k["Yolorta"])
    alt.startEditing()
    alt.changeGeometry(yan.id(), _line([(158, 100), (150, 250)]))
    alt.commitChanges()
    s = yol_agini_guncelle(eski=eski)
    cozumler = kc.cozumleri_oku(kc.cozum_katmani())
    _ok("çözüm 8 m kayan düğüme taşınır ve orada uygulanır (refüj sürekli), uyarı yok",
        s.get("tasinan_cozum") == 1 and len(cozumler) == 1 and cozumler[0].nokta.sqrDist(_nokta(158, 100)) < 1e-6
        and _turler(k, 158.3, 100.4) == ["Refuj"] and not s["hata"],
        f"{s.get('tasinan_cozum')} {[(c.nokta.x() - X0, c.nokta.y() - Y0) for c in cozumler]} {s['hata']}")
    QgsProject.instance().clear()


def test_donel(tmpdir):
    """Dönel kavşak: merkez ada, dolaşım yolu, her kolda ayırıcı ada; çakışma yok; kaldırılınca geri döner."""
    import math
    from qgis.core import QgsSettings
    from qgis.PyQt.QtCore import QTimer
    from qgis.PyQt.QtWidgets import QApplication
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    from pln3113_nip.core.plan_araclari import DONEL_KAVSAK
    from pln3113_nip.maptools.kavsak_cozumu_tool import donel_olculeri
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Dönel kavşak")
    k = _otoyol_izgarasi(tmpdir, "donel")
    alan = birlesik_katman("alan", QgsProject.instance())

    def adalar():
        return [f.geometry() for f in alan.getFeatures() if not f["mpyy_tur"]]

    def kavsak_adalari(tur):
        return [f.geometry() for f in alan.getFeatures() if f["KavsakTuru"] == tur]

    def cakisma():
        a = adalar() + kavsak_adalari(DONEL_KAVSAK) + kavsak_adalari(kc.AYIRICI_ADA)
        platform = _birlesim(k, "TasitYolu").combine(_birlesim(k, "Kaldirim")).combine(_birlesim(k, "Refuj"))
        ada_ada = sum(a[i].intersection(a[j]).area() for i in range(len(a)) for j in range(i + 1, len(a)))
        return ada_ada, sum(g.intersection(platform).area() for g in a)
    once = (_turler(k, 212.0, 232.0), len(adalar()))  # 45°'de merkezden 17 m: köşedeki adada
    s = kc.cozum_ata(kc.DONEL, _nokta(202, 221))
    orta, ayirici = kavsak_adalari(DONEL_KAVSAK), kavsak_adalari(kc.AYIRICI_ADA)
    _ok("merkez ada (24 m çap) ve dört kolda ayırıcı ada, PASİF YEŞİL ALAN; uyarılar tekil",
        len(orta) == 1 and abs(orta[0].area() - math.pi * 12 ** 2) < 5 and len(ayirici) == 4
        and len(s["uyari"]) == len(set(s["uyari"])), f"{len(orta)} {[round(g.area()) for g in orta]} {len(ayirici)}")
    _ok("dolaşım yolu taşıt yolu, merkez ada platformdan oyulmuş; halka köşedeki adadan yer alır",
        _turler(k, 215.0, 220.0) == ["TasitYolu"] and _turler(k, 200.5, 220.5) == [] and once[0] == []
        and _turler(k, 212.0, 232.0) == ["TasitYolu"], f"{_turler(k, 215.0, 220.0)} {once[0]} {_turler(k, 212.0, 232.0)}")
    ada_ada, ada_yol = cakisma()
    _ok("adalar, merkez ada ve ayırıcı adalar çakışmaz; platformla çakışmaz", ada_ada < 0.05 and ada_yol < 0.05,
        f"{ada_ada:.3f} {ada_yol:.3f}")
    yol_agini_guncelle()
    ada_ada, ada_yol = cakisma()
    _ok("ağ baştan kurulunca dönel kavşak korunur", _turler(k, 215.0, 220.0) == ["TasitYolu"]
        and _turler(k, 200.5, 220.5) == [] and ada_ada < 0.05 and ada_yol < 0.05, f"{ada_ada:.3f} {ada_yol:.3f}")
    try:
        kc.cozum_ata(kc.DONEL, _nokta(200, 100), {"dis_cap": 200.0})
        hata = ""
    except ValueError as exc:
        hata = str(exc)
    _ok("komşu kavşağa taşan çapta açık hata (bölge komşuya taşmaz)", "Komşu kavşak çok yakın" in hata, hata)
    _ok("çözüm kaldırılınca merkez ada ve ayırıcı adalar silinir, köşe geri gelir",
        kc.cozum_kaldir(_nokta(200, 220)) and not kavsak_adalari(DONEL_KAVSAK) and not kavsak_adalari(kc.AYIRICI_ADA)
        and _turler(k, 212.0, 232.0) == [] and cakisma()[0] < 0.05 and cakisma()[1] < 0.05
        and len(adalar()) == once[1], f"{_turler(k, 212.0, 232.0)} {len(adalar())}/{once[1]}")
    QgsSettings().setValue("pln3113_nip/donel/dis_cap", 40.0)
    QTimer.singleShot(300, lambda: QApplication.activeModalWidget() and QApplication.activeModalWidget().accept())
    olculer = donel_olculeri()
    _ok("dönel kavşak ölçü penceresi: varsayılanlar ve son girilen çap", olculer is not None
        and olculer["dis_cap"] == 40.0 and olculer["dolasim"] == kc.DONEL_VARSAYILAN["dolasim"], str(olculer))
    QgsSettings().remove("pln3113_nip/donel")
    QgsProject.instance().clear()


def test_geri_alma(tmpdir):
    """Katmanlar düzenlemedeyken kavşak çözümü atama ve kaldırma tek Ctrl+Z ile platform, adalar ve
    çözüm kaydıyla birlikte geri alınır; yinelenir. Yol katmanı kaydedilince çözüm de kaydedilir."""
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici

    def bekle(ms=600):
        dongu = QEventLoop()
        QTimer.singleShot(ms, dongu.quit)
        dongu.exec()

    print("Kavşak çözümü: tek adımda geri alma")
    k = _kur(tmpdir, "geri_alma")
    project = QgsProject.instance()
    alan, cizgi = birlesik_katman("alan", project), birlesik_katman("cizgi", project)

    def durum():
        cozum = kc.cozum_katmani(project)
        return (_birlesim(k, "TasitYolu"), sorted(round(f.geometry().area(), 1) for f in alan.getFeatures()
                                                    if alan.fields().indexOf("KavsakTuru") >= 0
                                                    and f["KavsakTuru"] == kc.DAMLA_ADASI),
                [c.tip for c in kc.cozumleri_oku(cozum)])

    def ayni(a, b):
        return a[0].symDifference(b[0]).area() < 0.01 and a[1:] == b[1:]

    izleyici = YolAgiIzleyici(gecikme_ms=100)
    gelen = []
    izleyici.guncellendi.connect(gelen.append)
    izleyici.etkin(True)
    alan.startEditing()
    cizgi.startEditing()
    once = durum()
    kc.cozum_ata(kc.KANALIZE, _nokta(150, 100))
    bekle()
    sonra = durum()
    cozum = kc.cozum_katmani(project)
    _ok("yol katmanı düzenlemedeyken çözüm kaydı da düzenlemede kalır (kaydedilmez)",
        cozum.isEditable() and sonra[2] == [kc.KANALIZE] and len(sonra[1]) == 1, f"{cozum.isEditable()} {sonra[1:]}")
    alan.undoStack().undo()  # tek Ctrl+Z (Alanlar katmanında)
    bekle()
    geri = durum()
    _ok("tek Ctrl+Z: damla adası, platform ve çözüm kaydı birlikte geri gelir, ağ yeniden kurulmaz",
        ayni(geri, once) and not gelen and not alan.undoStack().canUndo(),
        f"fark {geri[0].symDifference(once[0]).area():.3f} {geri[1:]} kurma {len(gelen)}")
    alan.undoStack().redo()  # tek Ctrl+Y
    bekle()
    ileri = durum()
    _ok("tek Ctrl+Y: çözüm, damla ve platform birlikte yinelenir", ayni(ileri, sonra) and not gelen,
        f"{ileri[1:]} kurma {len(gelen)}")
    kc.cozum_kaldir(_nokta(150, 100))
    bekle()
    _ok("kaldırınca çözüm ve damla gider", durum()[1:] == ([], []), str(durum()[1:]))
    cozum.undoStack().undo()  # çözüm katmanında Ctrl+Z da hepsini geri alır
    bekle()
    _ok("kaldırma tek Ctrl+Z ile (çözüm katmanından) geri alınır", ayni(durum(), sonra) and not gelen,
        f"{durum()[1:]} kurma {len(gelen)}")
    alan.commitChanges()
    cizgi.commitChanges()
    _ok("yol katmanı kaydedilince çözüm katmanı da kaydedilir",
        not cozum.isEditable() and [c.tip for c in kc.cozumleri_oku(cozum)] == [kc.KANALIZE], str(cozum.isEditable()))
    izleyici.etkin(False)
    QgsProject.instance().clear()


def test_iptal(tmpdir):
    """Atama sırasında (ağ kurulurken) iptal: önceki çözüm, adaları, yeni çözüm kaydı ve platform
    işlemden önceki halinde kalır; katmanlar kaydedilmiş, düzenlemede değil."""
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.nip_birlesik import birlesik_katman

    print("Kavşak çözümü: iptal")
    k = _kur(tmpdir, "iptal")
    project = QgsProject.instance()
    alan = birlesik_katman("alan", project)
    kc.cozum_ata(kc.KANALIZE, _nokta(150, 100))

    def durum():
        return (_birlesim(k, "TasitYolu"), sorted(round(f.geometry().area(), 1) for f in alan.getFeatures()
                                                    if f["KavsakTuru"] == kc.DAMLA_ADASI),
                [c.tip for c in kc.cozumleri_oku(kc.cozum_katmani(project))])
    once = durum()
    m._ILERLEME[0] = lambda oran, metin: oran < 0.5  # ağ kurulurken iptal
    hata = None
    try:
        kc.cozum_ata(kc.DONEL, _nokta(150, 100))
    except m.IslemIptal as exc:
        hata = exc
    finally:
        m._ILERLEME[0] = None
    sonra = durum()
    kapali = not alan.isEditable() and not kc.cozum_katmani(project).isEditable()
    _ok("dönel kavşağa çevirirken iptal: kanalize çözüm, damlası ve platform olduğu gibi kalır",
        hata is not None and sonra[0].symDifference(once[0]).area() < 0.01 and sonra[1:] == once[1:] and kapali,
        f"{hata!r} {sonra[1:]} / {once[1:]} kapalı {kapali}")
    QgsProject.instance().clear()


def test_yerel_burun(tmpdir):
    """Varsayılan kavşağın refüj açıklığı ve burunları yerel kurma penceresine bütün olarak girer: pencere
    sınırı bir burnu ortadan kesince yarısı taşıt yolu kalıyordu. Refüjsüz düğüm bölge vermez."""
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Yerel kurma penceresi refüj burunlarını kapsar")
    k = _kur(tmpdir, "burun")
    akslar = [(g, p) for _f, g, p in kc._ag_akslari(k["Yolorta"])]
    bolgeler = kc.tam_erisim_bolgeleri(akslar)
    merkezler = sorted((round(b.centroid().asPoint().x() - X0), round(b.centroid().asPoint().y() - Y0)) for b in bolgeler)
    _ok("yalnız refüjlü ana yoldaki iki T düğümü bölge verir (refüjsüz üst düğümler vermez)",
        merkezler == [(150, 100), (250, 100)], str(merkezler))
    # Üst yolu kısalt: pencere ana yoldaki düğüme yaklaşır; yerel kurma tam kurmayla aynı olmalı.
    yolorta = k["Yolorta"]
    alt = getattr(yolorta, "layer", yolorta)
    f = next(f for f in yolorta.getFeatures() if f.geometry().boundingBox().yMinimum() - Y0 > 240
             and f.geometry().boundingBox().width() > 50)
    eski = {f.id(): (QgsGeometry(f.geometry()), m.yari_genislik(m.profil_alanlardan(f)))}
    alt.startEditing()
    alt.changeGeometry(f.id(), _line([(150, 250), (230, 240), (300, 250)]))
    alt.commitChanges()
    yol_agini_guncelle(eski=eski)
    yerel = {t: _birlesim(k, t) for t in ("TasitYolu", "Refuj", "Kaldirim")}
    yol_agini_guncelle()
    fark = {t: round(yerel[t].symDifference(_birlesim(k, t)).area(), 2) for t in yerel}
    _ok("yerel kurma tam kurmayla aynı (taşıt yolu, refüj, kaldırım)", all(v < 0.05 for v in fark.values()), str(fark))
    QgsProject.instance().clear()


def test_donel_cok_seritli(tmpdir):
    """Çok şeritli dönel kavşak: iki şeritli halka (50 m dış çap, 2 x 4,5 m dolaşım), kollar ayırıcı adanın yanında
    iki şeride genişler; şerit sayısıyla uyuşmayan ölçüler uyarılır (Özinal ve Uz 2021)."""
    import math
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    from pln3113_nip.core.plan_araclari import DONEL_KAVSAK

    print("Çok şeritli dönel kavşak")
    k = _otoyol_izgarasi(tmpdir, "donel_cok")
    alan = birlesik_katman("alan", QgsProject.instance())
    bolge = QgsGeometry.fromPointXY(_nokta(200, 220)).buffer(45.0, 32)

    def tasit():
        return _birlesim(k, "TasitYolu").intersection(bolge).area()
    s = kc.cozum_ata(kc.DONEL, _nokta(200, 220), dict(kc.DONEL_COK_SERITLI, serit=1.0))
    tek = tasit()
    s = kc.cozum_ata(kc.DONEL, _nokta(200, 220), dict(kc.DONEL_COK_SERITLI))
    cift = tasit()
    orta = [f.geometry() for f in alan.getFeatures() if f["KavsakTuru"] == DONEL_KAVSAK]
    _ok("iki şeritli halka: merkez ada 32 m çap (50 - 2 x 9), dolaşım yolu merkezden 20,5 m'de taşıt yolu",
        len(orta) == 1 and abs(orta[0].area() - math.pi * 16 ** 2) < 8 and _turler(k, 220.5, 220.0) == ["TasitYolu"],
        f"{[round(g.area()) for g in orta]} {_turler(k, 220.5, 220.0)}")
    _ok("kollar ayırıcı adanın yanında iki şeride genişler (aynı halkada tek şeritliden fazla taşıt yolu), uyarı yok",
        cift > tek + 20.0 and not [u for u in s["uyari"] if "şerit" in u], f"tek {tek:.0f} m², çift {cift:.0f} m² {s['uyari']}")
    u = kc.donel_uyarilari({"serit": 2.0, "dis_cap": 34.0, "dolasim": 6.0})
    _ok("iki şeritte küçük çap ve dar dolaşım yolu uyarılır; tek şeritte 60 m çap uyarılır",
        len(u) == 2 and "40 m" in u[0] and "7.0-9.8" in u[1]
        and len(kc.donel_uyarilari({"serit": 1.0, "dis_cap": 60.0})) == 1 and not kc.donel_uyarilari({}), str(u))
    kc.cozum_kaldir(_nokta(200, 220))
    QgsProject.instance().clear()


def test_ada_kenari_cozumden_sonra(tmpdir):
    """Kavşak çözümünden sonra platformun dış sınırı ada kenarıyla (cephe çizgisi) örtülü kalır: dönel kavşak ve
    katlı kesişme bölgeyi yeniden yazarken ızgaralı kesişim çizgiyi koleksiyon döndürüyor, ada kenarı hiç
    yazılmıyordu. Platform parçaları arasındaki çatlaklar yolun içinde ada kenarı çizmez."""
    from qgis.core import QgsFeatureRequest
    from pln3113_nip.core import kavsak_cozumu as kc

    print("Kavşak çözümünden sonra ada kenarı")
    k = _otoyol_izgarasi(tmpdir, "ada_kenari")

    def ortusme(x, y, r=35.0):
        b = QgsGeometry.fromPointXY(_nokta(x, y)).buffer(r, 32)
        kenar = QgsGeometry.unaryUnion([f.geometry() for f in k["AdaKenari"].getFeatures(
            QgsFeatureRequest().setFilterRect(b.boundingBox()))])
        platform = QgsGeometry.unaryUnion([f.geometry() for f in k["DigerYolNesneleri"].getFeatures(
            QgsFeatureRequest().setFilterRect(b.boundingBox()))])
        dis = platform.intersection(b).removeInteriorRings()  # kavşak adalarının çevresinde ada kenarı yoktur
        sinir = QgsGeometry(dis.constGet().boundary()).intersection(b.buffer(-1.0, 16))
        ortulu = sinir.intersection(kenar.buffer(0.3, 4)).length()
        yolda = kenar.intersection(b.buffer(-1.0, 16)).difference(QgsGeometry(dis.constGet().boundary()).buffer(0.3, 4)).length()
        return ortulu / max(sinir.length(), 1e-9), yolda
    agiz = _line([(195, 259.5), (205, 259.5)]).buffer(1.0, 4)  # (200, 260) çıkmaz yol ucu, dönel bölgesinde

    def agizda():
        return sum(f.geometry().intersection(agiz).length() for f in k["AdaKenari"].getFeatures(
            QgsFeatureRequest().setFilterRect(agiz.boundingBox())))
    agiz_once = agizda()
    kc.cozum_ata(kc.DONEL, _nokta(200, 220))
    agiz_sonra = agizda()
    kc.cozum_kaldir(_nokta(200, 220))
    _ok("dönel kavşak bölgesindeki çıkmaz yolun ucuna ada kenarı çizilmez (yol açık biter)",
        agiz_once < 0.5 and agiz_sonra < 0.5, f"{agiz_once:.1f} -> {agiz_sonra:.1f} m")
    sonuc = {}
    for ad, tip, x, y in (("dönel", kc.DONEL, 200, 220), ("katlı", kc.KATLI, 200, 100), ("kanalize", kc.KANALIZE, 50, 220)):
        once = ortusme(x, y)
        kc.cozum_ata(tip, _nokta(x, y))
        sonra = ortusme(x, y)
        kc.cozum_kaldir(_nokta(x, y))
        geri = ortusme(x, y)
        sonuc[ad] = [round(once[0], 3), round(sonra[0], 3), round(geri[0], 3), round(sonra[1], 1)]
    _ok("dönel kavşak, katlı kesişme ve kanalize kavşakta (ve kaldırınca) platform sınırının en az %98'i ada kenarı; "
        "yolun içinde ada kenarı yok", all(min(v[:3]) >= 0.98 and v[3] < 0.5 for v in sonuc.values()), str(sonuc))
    QgsProject.instance().clear()


def test_damla_aksa_hizali(tmpdir):
    """Damla adası yan yolun aksına hizalıdır: düz kolda eksene göre simetrik; düğümden hemen sonra kırılan kolda da
    aksın üzerinde kalır (önceden düğümden ilk noktaya giden doğruya oturuyor, eğik görünüyordu)."""
    import pln3113_nip.core.mpyy_road as m
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Damla adası aksa hizalı")
    project = QgsProject.instance()
    project.clear()
    gpkg = os.path.join(tmpdir, "damla_hiza.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    ana = m.YolProfili(yol_tipi="1DereceYol", serit_sayisi=2, serit_genisligi=3.5, refuj=2.0, sol_kaldirim=3.0, sag_kaldirim=3.0)
    yan = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=3.0, sag_kaldirim=3.0)
    m.yol_ekle(_line([(0, 100), (500, 100)]), ana, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    m.yol_ekle(_line([(150, 100), (150, 250)]), yan, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    # Kırık kol: düğümden 3 m sonra 12° döner.
    m.yol_ekle(_line([(350, 100), (350, 103), (381.2, 250)]), yan, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    yol_agini_guncelle()
    alan = birlesik_katman("alan", project)
    kc.cozum_ata(kc.KANALIZE, _nokta(150, 100))
    kc.cozum_ata(kc.KANALIZE, _nokta(350, 100))
    damlalar = [f.geometry() for f in alan.getFeatures() if f["KavsakTuru"] == kc.DAMLA_ADASI]
    duz = next(g for g in damlalar if g.centroid().asPoint().x() < X0 + 250)
    kirik = next(g for g in damlalar if g.centroid().asPoint().x() > X0 + 250)
    b = duz.boundingBox()
    simetri = abs((b.xMinimum() + b.xMaximum()) / 2.0 - (X0 + 150))
    aks = _line([(350, 103), (381.2, 250)])
    # Gövde değişkende tutulur: geçici geometrinin köşe yineleyicisi, geometri toplanınca boşa çıkmış belleği okur (çökme).
    govde = kirik.convexHull()
    uc_uzaklik = max(aks.distance(QgsGeometry.fromPointXY(QgsPointXY(v))) for v in govde.vertices())
    _ok("düz kolda damla eksene göre simetrik (kaydırma varsayılanı 0)", simetri < 0.05 and
        kc.DAMLA_VARSAYILAN["son_kaydirma"] == 0.0, f"{simetri:.3f} m")
    _ok("kırık kolda damla aksın üzerinde kalır (hiçbir noktası aksa baş yarıçapından uzak değil)",
        uc_uzaklik <= kc.DAMLA_VARSAYILAN["bas_yaricap"] + 0.05, f"{uc_uzaklik:.2f} m")
    project.clear()


def run_all(tmpdir):
    test_sag_giris_cikis(tmpdir)
    test_harita_araci(tmpdir)
    test_yol_ciz(tmpdir)
    test_kanalize(tmpdir)
    test_damla_aksa_hizali(tmpdir)
    test_katli(tmpdir)
    test_donel(tmpdir)
    test_donel_cok_seritli(tmpdir)
    test_ada_kenari_cozumden_sonra(tmpdir)
    test_cozum_dugumu_izler(tmpdir)
    test_geri_alma(tmpdir)
    test_iptal(tmpdir)
    test_yerel_burun(tmpdir)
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
