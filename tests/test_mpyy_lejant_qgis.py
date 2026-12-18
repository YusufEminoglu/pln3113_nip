# -*- coding: utf-8 -*-
"""QGIS değer testleri: MPYY 1.1.7 uyumlu lejant (core/mpyy_lejant.py).

- Ağaç: "MPYY 1.1.7 Lejantı" grubu en üstte; üst konu grupları katalog sırasıyla; tek geometrili alt sınıf
  üst grubun altında alt sınıf adlı katman, çok geometrili alt sınıf (KARAYOLLARI) grup ve geometri katmanları.
- Sunum katmanı: işaretli, salt okunur, "fonksiyon" süzgeçli; nesne sayısı plan katmanındaki o fonksiyonların
  sayısı; lejantı yalnız çizilmiş fonksiyonlar (tür başlığı yok, tek düzey).
- Plan katmanları gizlenir; birlesik_katman yine plan katmanını bulur; sürükle-bırak düzeni sunum katmanlarını
  kaldırmaz. Katman sırası: noktalar, çizgiler, alanlar. Çizim plan katmanlarınınkiyle aynıdır.
- Yeniden çalıştırma grubu yeniler (tek grup); kaydedilmemiş düzenlemede açık hata.
- Pafta lejantı sunum ağacıyla kurulur.
- Kaldırma: grup ve katmanlar gider, görünürlük ve katman sırası eski haline döner.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_mpyy_lejant_qgis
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

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsGeometry,
    QgsLayerTreeGroup,
    QgsLayerTreeLayer,
    QgsMapRendererSequentialJob,
    QgsMapSettings,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsVectorLayerUtils,
)
from qgis.PyQt.QtCore import QSize  # noqa: E402
from qgis.PyQt.QtGui import QColor  # noqa: E402

_RESULTS = []

PARK = "PARK VE YEŞİL ALAN"
KONUT = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)"
TICARET = "TİCARET ALANI"


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _goruntu(katmanlar, kapsam):
    ayar = QgsMapSettings()
    ayar.setLayers(katmanlar)
    ayar.setDestinationCrs(katmanlar[0].crs())
    ayar.setOutputSize(QSize(400, 400))
    ayar.setExtent(kapsam)
    ayar.setBackgroundColor(QColor(255, 255, 255))
    is_ = QgsMapRendererSequentialJob(ayar)
    is_.start()
    is_.waitForFinished()
    return is_.renderedImage()


def _fark_orani(a, b) -> float:
    fark = toplam = 0
    for y in range(0, a.height(), 2):
        for x in range(0, a.width(), 2):
            toplam += 1
            if a.pixel(x, y) != b.pixel(x, y):
                fark += 1
    return fark / max(toplam, 1)


def _plan(tmpdir):
    """Izgara yol ağı (yol aksı, platform, ada kenarı), adalara konut, park, ticaret; plan sınırı ve bir nokta."""
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _izgara
    alan, cizgi, _ = _izgara(tmpdir, "lejant", 3)
    project = QgsProject.instance()
    adalar = sorted(f.id() for f in alan.getFeatures() if not f["fonksiyon"])
    fi = alan.fields().indexOf("fonksiyon")
    alan.startEditing()
    for fid, fonk in zip(adalar, (KONUT, KONUT, PARK, TICARET)):
        alan.changeAttributeValue(fid, fi, fonk)
    uzun = 2 * ARALIK + 100
    sinir = QgsGeometry.fromPolygonXY([[QgsPointXY(X0 - 60, Y0 - 60), QgsPointXY(X0 + uzun, Y0 - 60),
                                        QgsPointXY(X0 + uzun, Y0 + uzun), QgsPointXY(X0 - 60, Y0 + uzun),
                                        QgsPointXY(X0 - 60, Y0 - 60)]])
    alan.addFeature(QgsVectorLayerUtils.createFeature(alan, sinir, {fi: "PLAN ONAMA SINIRI"}))
    alan.commitChanges()
    nokta = nb.birlesik_katman("nokta", project)
    nokta_fonk = next(s["fonksiyon"] for s in nb.katalog_satirlari() if s["geometri"] == "nokta")
    nokta.startEditing()
    nokta.addFeature(QgsVectorLayerUtils.createFeature(
        nokta, QgsGeometry.fromPointXY(QgsPointXY(X0 + ARALIK / 2, Y0 + ARALIK / 2)),
        {nokta.fields().indexOf("fonksiyon"): nokta_fonk}))
    nokta.commitChanges()
    return alan, cizgi, nokta, len(adalar) - 4, nokta_fonk


def test_mpyy_lejant(tmpdir):
    from pln3113_nip.core import mpyy_lejant as ml
    from pln3113_nip.core import nip_birlesik as nb

    print("MPYY lejantı: ağaç")
    alan, cizgi, nokta, bos_ada, nokta_fonk = _plan(tmpdir)
    project = QgsProject.instance()
    kok = project.layerTreeRoot()
    _ok("adalara atanan fonksiyonun türü doldu", all(f["mpyy_tur"] for f in alan.getFeatures() if f["fonksiyon"]))
    for lyr in (alan, cizgi, nokta):  # plan katmanlarının stili çizilen türlere (olay döngüsü yok); seçim yok
        nb.lejant_daralt(lyr)
        lyr.removeSelection()
    plan_goruntusu = _goruntu([nokta, cizgi, alan], alan.extent().buffered(20))

    sonuc = ml.mpyy_lejanti_olustur(project)
    grup = ml.sunum_grubu(project)
    _ok("sunum grubu katman ağacının en üstünde", grup is not None and kok.children()[0] is grup
        and grup.name() == ml.GRUP_ADI)
    ustler = [g.name() for g in grup.children()]
    _ok("üst konu grupları katalog sırasıyla (ALAN KULLANIMLARI, SINIRLAR)",
        ustler[:1] == ["ALAN KULLANIMLARI"] and "SINIRLAR" in ustler, str(ustler))
    alan_k = grup.findGroup("ALAN KULLANIMLARI")
    alt_adlar = [d.name() for d in alan_k.children()]
    _ok("tek geometrili alt sınıflar alt sınıf adlı katman",
        {"KONUT ALANLARI", "AÇIK VE YEŞİL ALANLAR", "KENTSEL ÇALIŞMA ALANLARI"} <= set(alt_adlar)
        and all(isinstance(alan_k.children()[alt_adlar.index(a)], QgsLayerTreeLayer)
                for a in ("KONUT ALANLARI", "AÇIK VE YEŞİL ALANLAR")), str(alt_adlar))
    karayolu = alan_k.findGroup("KARAYOLLARI")
    _ok("KARAYOLLARI (platform alanı ve yol aksı) grup, içinde Noktalar/Çizgiler/Alanlar katmanları",
        karayolu is not None and {d.name() for d in karayolu.children()} == {"Çizgiler", "Alanlar"},
        str([d.name() for d in karayolu.children()]) if karayolu else "yok")
    _ok("sayılar", sonuc["secilmemis"] == bos_ada and sonuc["ust"] == len(ustler) and sonuc["katman"] == len(
        grup.findLayers()), str(sonuc))

    print("MPYY lejantı: sunum katmanları")
    sunum = [d.layer() for d in grup.findLayers()]
    _ok("hepsi işaretli, salt okunur, süzgeçli", all(ml.sunum_katmani_mi(k) and k.readOnly()
                                                     and k.subsetString().startswith('"fonksiyon" IN') for k in sunum))
    konut = next(d.layer() for d in alan_k.children() if d.name() == "KONUT ALANLARI")
    _ok("konut katmanında yalnız konut adaları", konut.featureCount() == 2
        and {f["fonksiyon"] for f in konut.getFeatures()} == {KONUT}, str(konut.featureCount()))
    etiketler = [r.label() for r in konut.renderer().rootRule().children()]
    _ok("konut lejantı tek düzey, tür başlığı yok", len(etiketler) >= 1 and not any(
        r.children() for r in konut.renderer().rootRule().children())
        and nb.tur_etiketi("GelismeKonut") not in etiketler[1:], str(etiketler))
    yesil = next(d.layer() for d in alan_k.children() if d.name() == "AÇIK VE YEŞİL ALANLAR")
    _ok("park lejantında yalnız park (öbür yeşil alan fonksiyonları yok)",
        [r.label() for r in yesil.renderer().rootRule().children()] == [PARK],
        str([r.label() for r in yesil.renderer().rootRule().children()]))
    toplam = sum(k.featureCount() for k in sunum)
    atanmis = sum(1 for lyr in (alan, cizgi, nokta) for f in lyr.getFeatures() if f["fonksiyon"])
    _ok("fonksiyonu atanmış her nesne bir sunum katmanında", toplam == atanmis, f"{toplam} / {atanmis}")
    _ok("nokta fonksiyonu kendi alt sınıfında", any(k.featureCount() == 1 and nb.SINIFLAR["nokta"]["tablo"] in
                                                    k.source() for k in sunum), nokta_fonk)

    print("MPYY lejantı: plan katmanları ve eklentinin öbür araçları")
    _ok("plan katmanları gizlendi", not any(kok.findLayer(k.id()).itemVisibilityChecked()
                                            for k in (alan, cizgi, nokta)))
    _ok("birlesik_katman yine plan katmanını bulur", nb.birlesik_katman("alan", project) is alan
        and nb.birlesik_katman("cizgi", project) is cizgi)
    _ok("sunum katmanı birleşik plan tablosu sayılmaz", not any(nb._birlesik_tablo_mu(k) for k in sunum))
    gpkg = nb._gpkg_ve_tablo(alan.source())[0]
    nb.birlesik_dosyayi_duzenle(gpkg, project)
    _ok("sürükle-bırak düzeni sunum katmanlarını kaldırmaz",
        all(project.mapLayer(k.id()) is not None for k in sunum) and nb.birlesik_katman("alan", project) is alan)
    sira = [k for k in kok.layerOrder() if ml.sunum_katmani_mi(k)]
    siniflar = [k.customProperty(nb.SUNUM_PROPERTY) for k in sira]
    _ok("çizim sırası noktalar, çizgiler, alanlar", kok.hasCustomLayerOrder()
        and siniflar == sorted(siniflar, key=ml.SINIF_SIRASI.index), str(siniflar))
    alanlar = [k.name() for k in sira if k.customProperty(nb.SUNUM_PROPERTY) == "alan"]
    _ok("sınır alanları (plan onama sınırı) öbür alanların üstünde", alanlar[:1] == ["PLANLAMA SINIRLARI"],
        str(alanlar))
    sunum_goruntusu = _goruntu(sira, alan.extent().buffered(20))
    oran = _fark_orani(plan_goruntusu, sunum_goruntusu)
    if os.environ.get("NIP_LEJANT_GORUNTU"):
        plan_goruntusu.save(os.path.join(os.environ["NIP_LEJANT_GORUNTU"], "plan.png"))
        sunum_goruntusu.save(os.path.join(os.environ["NIP_LEJANT_GORUNTU"], "sunum.png"))
    _ok("sunumun çizimi plan katmanlarınınkiyle aynı (pikseller %1'den az farklı)", oran < 0.01, f"{oran:.4f}")

    print("MPYY lejantı: yenileme, pafta, kaldırma")
    sunum_kimlik = [k.id() for k in sunum]
    ml.mpyy_lejanti_olustur(project)
    _ok("yeniden çalıştırma grubu yeniler (tek grup)", sum(
        1 for d in kok.children() if isinstance(d, QgsLayerTreeGroup) and d.name() == ml.GRUP_ADI) == 1
        and all(project.mapLayer(k) is None for k in sunum_kimlik))
    _ok("yenilemeden sonra da plan katmanları gizli ve kaydedilen eski sıra özel değil",
        not kok.findLayer(alan.id()).itemVisibilityChecked() and '"ozel": false' in
        ml.sunum_grubu(project).customProperty(ml.SIRA_OZELLIGI))

    from pln3113_nip.core import pafta as pf
    kapsam = pf.pafta_alani(project).boundingBox()
    duzen = pf.pafta_duzeni(project, QgsRectangle(kapsam), 5000, "A3", False)
    lejant = pf.lejant_ogesi(duzen)
    ad = [d.name() for d in lejant.model().rootGroup().children()]
    _ok("pafta lejantı üst konu gruplarıyla", ad[:1] == ["ALAN KULLANIMLARI"] and "SINIRLAR" in ad, str(ad))
    _ok("pafta lejantında plan katmanları ayrıca yok", not any(
        n.layerId() in (alan.id(), cizgi.id(), nokta.id()) for n in lejant.model().rootGroup().findLayers()))

    alan.startEditing()
    alan.changeAttributeValue(next(alan.getFeatures()).id(), alan.fields().indexOf("fonksiyon"), PARK)
    try:
        ml.mpyy_lejanti_olustur(project)
        hata = ""
    except ValueError as exc:
        hata = str(exc)
    alan.rollBack()
    _ok("kaydedilmemiş düzenlemede açık hata", "kaydedilmemiş" in hata, hata[:60])

    _ok("kaldırma", ml.mpyy_lejanti_kaldir(project) and ml.sunum_grubu(project) is None
        and not any(ml.sunum_katmani_mi(k) for k in project.mapLayers().values()))
    _ok("plan katmanları yeniden görünür, özel katman sırası kapandı",
        all(kok.findLayer(k.id()).itemVisibilityChecked() for k in (alan, cizgi, nokta))
        and not kok.hasCustomLayerOrder())
    _ok("lejant yokken kaldırma False", ml.mpyy_lejanti_kaldir(project) is False)
    QgsProject.instance().clear()


def test_plan_yok():
    from pln3113_nip.core import mpyy_lejant as ml
    print("MPYY lejantı: plan yok")
    QgsProject.instance().clear()
    try:
        ml.mpyy_lejanti_olustur(QgsProject.instance())
        hata = ""
    except ValueError as exc:
        hata = str(exc)
    _ok("plan yokken açık hata", "bulunamadı" in hata, hata[:60])


def run_all(tmpdir):
    test_mpyy_lejant(tmpdir)
    test_plan_yok()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-lejant-")
    if owns:
        os.environ.setdefault("QGIS_CUSTOM_CONFIG_PATH", profile.name)
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-lejant-")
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
