# -*- coding: utf-8 -*-
"""QGIS değer testleri: açık uçlu kademeler (seyrek, çok yüksek; gelişme ve mevcut) ve YogunlukDeger.

- YogunlukDeger'i boş açık uçlu kademeli konut adası plan denetiminde UYARI'dır (hata değil); orta kademede not kalır.
- "Açık uçlu yoğunluk gir" adaları gelişme ve mevcut için ayrı listeler (seyrek ikisinde aynı kod), grup başına
  yazılan değer o adalara gelir, dolu değer değişmez, aralık dışı reddedilir; tek Ctrl+Z.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_acik_uclu_yogunluk_qgis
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

from qgis.core import QgsApplication, QgsGeometry, QgsPointXY, QgsProject  # noqa: E402

_RESULTS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _fonk(tur, kod):
    from pln3113_nip.maptools.mpyy_road_tool import ada_fonksiyonlari
    return next(s["fonksiyon"] for s in ada_fonksiyonlari() if s["mpyy_tur"] == tur and kod in s["kosullar"])


def test_acik_uclu(tmpdir):
    from pln3113_nip.core.plan_denetimi import TUR_YOGUNLUK, UYARI, plan_denetimi
    from pln3113_nip.core.yogunluk_araclari import acik_uclu_bos_adalar, acik_uclu_grup_adi, acik_uclu_yaz
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    from pln3113_nip.maptools.yogunluk_penceresi import acik_uclu_penceresi
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0, _izgara

    print("Açık uçlu kademeler: uyarı ve yoğunluk girişi")
    alan, _c, _ = _izgara(tmpdir, "acik_uclu", 4)

    def ada(x, y):
        p = QgsGeometry.fromPointXY(QgsPointXY(X0 + x, Y0 + y))
        return next(f.id() for f in alan.getFeatures() if not f["mpyy_tur"] and f.geometry().contains(p))
    atama = {
        ("GelismeKonut", "Seyrek50HAAltinda"): ada(125, 125),
        ("GelismeKonut", "CokYuksek401HAUstunde"): ada(275, 125),
        ("MevcutKonut", "Seyrek50HAAltinda"): ada(425, 125),
        ("MevcutKonut", "CokYuksek601HAUstunde"): ada(125, 275),
        ("GelismeKonut", "Orta121-250HA"): ada(275, 275),
    }
    for (tur, kod), fid in atama.items():
        adalara_fonksiyon_ver(_fonk(tur, kod), hedefler=[(alan, [fid])])
    dolu = ada(425, 275)
    adalara_fonksiyon_ver(_fonk("GelismeKonut", "Seyrek50HAAltinda"), hedefler=[(alan, [dolu])])
    alan.startEditing()
    alan.changeAttributeValue(dolu, alan.fields().indexOf("YogunlukDeger"), 30.0)
    alan.commitChanges()

    def yogunluk_bulgulari():
        return [b for b in plan_denetimi() if b["tur"] == TUR_YOGUNLUK]
    bul = yogunluk_bulgulari()
    acik = [b for b in bul if "açık uçlu" in b["aciklama"]]
    acik_fid = {f for b in acik for f in b["fidler"]}
    _ok("boş değerli açık uçlu dört ada UYARI (hata değil), dolu seyrek ve orta uyarılmaz",
        acik and all(b["seviye"] == UYARI for b in acik)
        and acik_fid == {fid for (t, k), fid in atama.items() if k != "Orta121-250HA"},
        f"{[(b['seviye'], b['fidler']) for b in acik]}")
    _ok("orta kademede boş değer not olarak kalır",
        any(b["seviye"] == "not" and atama[("GelismeKonut", "Orta121-250HA")] in b["fidler"] for b in bul))

    adalar = acik_uclu_bos_adalar()
    _ok("gelişme ve mevcut seyrek ayrı grup; dört grup, dolu ada listede yok",
        set(adalar) == {a for a in atama if a[1] != "Orta121-250HA"}
        and all(len(v) == 1 for v in adalar.values()) and all(dolu != f for v in adalar.values() for _k, f in v),
        str({acik_uclu_grup_adi(a): len(v) for a, v in adalar.items()}))
    _ok("grup adı okunur", acik_uclu_grup_adi(("MevcutKonut", "CokYuksek601HAUstunde"))
        == "Mevcut konut, çok yüksek (601 kişi/ha üstü)", acik_uclu_grup_adi(("MevcutKonut", "CokYuksek601HAUstunde")))

    pencere = acik_uclu_penceresi(adalar, ac=False)
    pencere.kutular[("MevcutKonut", "CokYuksek601HAUstunde")].setValue(450)
    _ok("pencere kademe alt sınırının altını reddeder (mevcut çok yüksek 601)", pencere.hatali() != [])
    pencere.kutular[("MevcutKonut", "CokYuksek601HAUstunde")].setValue(700)
    pencere.kutular[("GelismeKonut", "Seyrek50HAAltinda")].setValue(40)
    pencere.kutular[("MevcutKonut", "Seyrek50HAAltinda")].setValue(20)
    _ok("pencere değerleri: 0 bırakılan satır yok", set(pencere.degerler()) == {
        ("MevcutKonut", "CokYuksek601HAUstunde"), ("GelismeKonut", "Seyrek50HAAltinda"),
        ("MevcutKonut", "Seyrek50HAAltinda")} and not pencere.hatali())
    try:
        acik_uclu_yaz(adalar, {("GelismeKonut", "CokYuksek401HAUstunde"): 300})
        reddetti = False
    except ValueError:
        reddetti = True
    _ok("aralık dışı değer (çok yüksekte 300) yazılmaz", reddetti)
    n = acik_uclu_yaz(adalar, pencere.degerler())
    yi = alan.fields().indexOf("YogunlukDeger")
    d = {a: alan.getFeature(fid).attribute(yi) for a, fid in atama.items()}
    _ok("üç ada yazıldı, gelişme ve mevcut seyrek ayrı değer aldı, dolu değer aynı",
        n == 3 and d[("GelismeKonut", "Seyrek50HAAltinda")] == 40 and d[("MevcutKonut", "Seyrek50HAAltinda")] == 20
        and d[("MevcutKonut", "CokYuksek601HAUstunde")] == 700 and alan.getFeature(dolu).attribute(yi) == 30,
        str(d))
    kalan = [b for b in yogunluk_bulgulari() if "açık uçlu" in b["aciklama"]]
    _ok("değeri girilmeyen tek ada (gelişme çok yüksek) uyarılmaya devam eder",
        {f for b in kalan for f in b["fidler"]} == {atama[("GelismeKonut", "CokYuksek401HAUstunde")]})
    _ok("artık listede yalnız o grup var", set(acik_uclu_bos_adalar()) == {("GelismeKonut", "CokYuksek401HAUstunde")})


def run_all(tmpdir):
    test_acik_uclu(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-acik-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-acik-")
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
