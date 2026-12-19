# -*- coding: utf-8 -*-
"""QGIS değer testleri: yeni ada üstte (yapıştırılan / çizilen ada alttaki adaları keser).

- QGIS komutuyla (yapıştırma gibi) eklenen ada olduğu gibi kalır; örtüştüğü adalardan ortak alan çıkar,
  yol platformu kesilmez, ada-ada çakışması kalmaz.
- Ortadan geçen yeni ada alttakini ikiye böler: parçalar aynı niteliklerle ayrı satır, AdaNo en büyükte.
- Tamamen örtülen ada silinmez, dokunulmaz, uyarılır.
- Bir Ctrl+Z kesimi, ikincisi yapıştırmayı geri alır.
- Eklentinin kendi komutu, komut dışı ekleme, kapalı ayar ve aynı anda eklenen adalar birbirini kesmez.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_ada_ustte_qgis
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

from qgis.core import QgsApplication, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayerUtils  # noqa: E402

_RESULTS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _kare(x1, y1, x2, y2):
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0
    return QgsGeometry.fromPolygonXY([[QgsPointXY(X0 + x, Y0 + y) for x, y in
                                       ((x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1))]])


def _adalar(alan):
    return {f.id(): f for f in alan.getFeatures() if not f["mpyy_tur"]}


def _ada_at(alan, x, y):
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0
    p = QgsGeometry.fromPointXY(QgsPointXY(X0 + x, Y0 + y))
    return next(f for f in _adalar(alan).values() if f.geometry().contains(p))


def _platform_alani(alan):
    return sum(f.geometry().area() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri")


def _cakisma(alan, haric=()):
    adalar = [f for f in _adalar(alan).values() if f.id() not in haric]
    t = 0.0
    for i, a in enumerate(adalar):
        for b in adalar[i + 1:]:
            if a.geometry().intersects(b.geometry()):
                t += a.geometry().intersection(b.geometry()).area()
    return t


def _yapistir(alan, geomlar, fonksiyon="PARK ALANI", komut="Features pasted"):
    """QGIS'in yapıştırması gibi: tek komutta nesne ekler, olay döngüsünü işletir. Dönüş: yeni fid'ler."""
    yeni = []
    baglanti = alan.featureAdded.connect(yeni.append)
    alan.beginEditCommand(komut)
    for g in geomlar:
        alan.addFeature(QgsVectorLayerUtils.createFeature(alan, g, {alan.fields().indexOf("fonksiyon"): fonksiyon}))
    alan.endEditCommand()
    alan.featureAdded.disconnect(baglanti)
    for _ in range(3):
        QgsApplication.processEvents()
    return yeni


def test_ada_ustte(tmpdir):
    from pln3113_nip.core import ada_ustte
    from pln3113_nip.core.mpyy_road import komut_ac
    from pln3113_nip.maptools.ada_ustte_izleyici import AdaUstteIzleyici
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara

    print("Yeni ada üstte: yapıştırılan ada alttakini keser")
    alan, _cizgi, _ = _izgara(tmpdir, "ustte", 3)
    ada_ustte.ayarla(True)
    izleyici = AdaUstteIzleyici()
    sonuclar = []
    izleyici.sonuc.connect(sonuclar.append)
    izleyici.etkin(True)
    for _ in range(3):
        QgsApplication.processEvents()
    if not alan.isEditable():
        alan.startEditing()
    platform = _platform_alani(alan)
    a, b = _ada_at(alan, 125, 125), _ada_at(alan, 275, 125)
    a_alan, b_alan = a.geometry().area(), b.geometry().area()
    _ok("başlangıçta ada-ada çakışması yok", _cakisma(alan) < 0.01)

    # 1) İki adaya ve aradaki yola taşan yeni ada
    yeni_g = _kare(150, 100, 250, 150)
    beklenen_a = a.geometry().intersection(yeni_g).area()
    beklenen_b = b.geometry().intersection(yeni_g).area()
    yeni = _yapistir(alan, [yeni_g])
    y = alan.getFeature(yeni[0])
    _ok("yeni ada olduğu gibi kalır", len(yeni) == 1 and abs(y.geometry().area() - yeni_g.area()) < 0.01,
        f"{y.geometry().area():.2f}")
    a2, b2 = alan.getFeature(a.id()), alan.getFeature(b.id())
    _ok("alttaki iki adadan ortak alan çıkar", abs(a2.geometry().area() - (a_alan - beklenen_a)) < 0.05
        and abs(b2.geometry().area() - (b_alan - beklenen_b)) < 0.05,
        f"{a2.geometry().area():.1f}/{a_alan - beklenen_a:.1f} {b2.geometry().area():.1f}/{b_alan - beklenen_b:.1f}")
    _ok("yol platformu kesilmez", abs(_platform_alani(alan) - platform) < 0.01)
    _ok("ada-ada çakışması kalmaz", _cakisma(alan) < 0.05, f"{_cakisma(alan):.3f}")
    _ok("sonuç iletisi: 2 ada kesildi", sonuclar and sonuclar[-1]["kesilen"] == 2
        and abs(sonuclar[-1]["alan_m2"] - (beklenen_a + beklenen_b)) < 0.1, str(sonuclar[-1:]))
    duzey, metin = ada_ustte.sonuc_metni(sonuclar[-1])
    _ok("ileti metni", duzey == "bilgi" and "2 adadan" in metin and "Ctrl+Z" in metin, metin)

    # 2) Bir Ctrl+Z kesimi, ikincisi yapıştırmayı geri alır
    yigin = alan.undoStack()
    yigin.undo()
    _ok("Ctrl+Z: kesim geri alınır, yeni ada durur",
        abs(alan.getFeature(a.id()).geometry().area() - a_alan) < 0.01
        and abs(alan.getFeature(b.id()).geometry().area() - b_alan) < 0.01 and alan.getFeature(yeni[0]).isValid())
    yigin.undo()
    for _ in range(3):
        QgsApplication.processEvents()
    _ok("ikinci Ctrl+Z: yapıştırma geri alınır, yeniden kesilmez",
        not alan.getFeature(yeni[0]).isValid() and abs(alan.getFeature(a.id()).geometry().area() - a_alan) < 0.01)
    yigin.redo()
    for _ in range(3):
        QgsApplication.processEvents()
    _ok("ileri alma (Ctrl+Y) yapıştırmayı yineler, kesim tek başına yinelenmez",
        alan.getFeature(yeni[0]).isValid() and abs(alan.getFeature(a.id()).geometry().area() - a_alan) < 0.01)
    yigin.redo()
    _ok("ikinci Ctrl+Y kesimi yineler", abs(alan.getFeature(a.id()).geometry().area() - (a_alan - beklenen_a)) < 0.05)
    yigin.undo()
    yigin.undo()

    # 3) Ortadan geçen şerit: ada ikiye bölünür, nitelikler korunur, AdaNo en büyükte
    ai = alan.fields().indexOf("Adi")
    ni = alan.fields().indexOf("AdaNo")
    alan.changeAttributeValue(a.id(), ai, "Test adası")
    if ni >= 0:
        alan.changeAttributeValue(a.id(), ni, 7)
    once = set(_adalar(alan))
    serit = _yapistir(alan, [_kare(40, 115, 210, 135)])
    parcalar = [f for f in _adalar(alan).values() if f["Adi"] == "Test adası"]
    yeni_satir = set(_adalar(alan)) - once - set(serit)
    _ok("şerit adayı ikiye böler: iki satır, adı ikisinde de", len(parcalar) == 2 and len(yeni_satir) == 1,
        f"{len(parcalar)} {len(yeni_satir)}")
    if ni >= 0 and len(parcalar) == 2:
        buyuk = max(parcalar, key=lambda f: f.geometry().area())
        kucuk = min(parcalar, key=lambda f: f.geometry().area())
        _ok("AdaNo en büyük parçada kalır, yeni parça numarasız", buyuk["AdaNo"] == 7
            and (kucuk["AdaNo"] is None or str(kucuk["AdaNo"]) in ("", "NULL")), f"{buyuk['AdaNo']} {kucuk['AdaNo']}")
    _ok("bölünen adada çok parçalı satır yok", all(len(f.geometry().asGeometryCollection()) == 1 for f in parcalar))
    yigin.undo()
    yigin.undo()

    # 4) Tamamen örtülen ada silinmez, uyarılır
    n_once = len(sonuclar)
    ortu = _yapistir(alan, [_kare(40, 40, 210, 210)])
    _ok("tamamen örtülen ada dokunulmadan durur", abs(alan.getFeature(a.id()).geometry().area() - a_alan) < 0.01)
    _ok("örtülen ada uyarısı", len(sonuclar) > n_once and len(sonuclar[-1]["ortulen"]) == 1
        and ada_ustte.sonuc_metni(sonuclar[-1])[0] == "uyari", str(sonuclar[-1:]))
    alan.deleteFeature(ortu[0])

    # 5) Kesmeyenler: eklenti komutu, komut dışı ekleme, kapalı ayar, aynı anda eklenen adalar
    def eklenti():
        komut_ac(alan, "Eklenti işlemi")
        f = QgsVectorLayerUtils.createFeature(alan, _kare(150, 100, 250, 150), {})
        alan.addFeature(f)
        alan.endEditCommand()
        for _ in range(3):
            QgsApplication.processEvents()
    eklenti()
    _ok("eklentinin kendi komutu kesmez", abs(alan.getFeature(a.id()).geometry().area() - a_alan) < 0.01)
    yigin.undo()
    alan.addFeature(QgsVectorLayerUtils.createFeature(alan, _kare(150, 100, 250, 150), {}))
    for _ in range(3):
        QgsApplication.processEvents()
    _ok("komut dışı ekleme kesmez", abs(alan.getFeature(a.id()).geometry().area() - a_alan) < 0.01)
    alan.rollBack()
    alan.startEditing()
    ada_ustte.ayarla(False)
    kapali = _yapistir(alan, [_kare(150, 100, 250, 150)])
    _ok("ayar kapalıyken kesmez", abs(alan.getFeature(a.id()).geometry().area() - a_alan) < 0.01)
    alan.deleteFeature(kapali[0])
    ada_ustte.ayarla(True)
    ikili = _yapistir(alan, [_kare(70, 70, 120, 120), _kare(100, 100, 150, 150)])
    g1, g2 = (alan.getFeature(i).geometry() for i in ikili)
    _ok("aynı anda yapıştırılan iki ada birbirini kesmez, alttakini keser",
        abs(g1.area() - 2500) < 0.01 and abs(g2.area() - 2500) < 0.01
        and alan.getFeature(a.id()).geometry().area() < a_alan - 4000, f"{g1.area():.0f} {g2.area():.0f}")
    alan.rollBack()

    # 6) İzleyici kapanınca bağ kalmaz
    izleyici.etkin(False)
    alan.startEditing()
    _yapistir(alan, [_kare(150, 100, 250, 150)])
    _ok("izleyici kapalıyken kesmez", abs(alan.getFeature(a.id()).geometry().area() - a_alan) < 0.01)
    alan.rollBack()


def test_dugme():
    from pln3113_nip.core import ada_ustte
    from pln3113_nip.maptools.plan_araclari_tool import arac_simgesi
    print("Yeni ada üstte: ayar ve simge")
    ada_ustte.ayarla(False)
    _ok("ayar kapatılır", ada_ustte.acik_mi() is False)
    ada_ustte.ayarla(True)
    _ok("ayar açılır", ada_ustte.acik_mi() is True)
    _ok("simge çizilir", not arac_simgesi("ust_kes").isNull())


def run_all(tmpdir):
    test_ada_ustte(tmpdir)
    test_dugme()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-ustte-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-ustte-")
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
