# -*- coding: utf-8 -*-
"""QGIS değer testleri: planlama birimleri (madde 6).

- Birim katmanı plan GeoPackage'ında MPYY dışı tablo (pln_planlama_birimi); e-Plan ön denetimi ve
  e-Plan aktarımı tabloyu görmez.
- Seçili adalardan türetilen birim adaları ve aradaki yolu kapsar, seçilmemiş adalara taşmaz.
- Numaralama soldan sağa, yukarıdan aşağıya; var olan numaralar korunur.
- Birim bilançosu: ada en çok örtüştüğü birime; birim dışı satırıyla toplamlar plan toplamına eşit;
  Ek-2 açığı; Excel.
- Resmî şemada duman testi.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_planlama_birimi_qgis
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import QgsApplication, QgsGeometry, QgsPointXY, QgsProject, QgsRectangle, QgsVectorLayer  # noqa: E402

_RESULTS = []
ORTA = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)"
PARK = "PARK VE YEŞİL ALAN"


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _tablolar(gpkg):
    con = sqlite3.connect(gpkg)
    try:
        return {r[0] for r in con.execute("SELECT table_name FROM gpkg_contents").fetchall()}
    finally:
        con.close()


def _sirala(nesneler):
    """Adalar satır satır (yukarıdan aşağıya), satır içinde soldan sağa (ızgara aralığı 150 m)."""
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, Y0
    return sorted(nesneler, key=lambda f: (-round((f.geometry().centroid().asPoint().y() - Y0) / ARALIK),
                                           f.geometry().centroid().asPoint().x()))


def _bulgular(sonuc):
    return sorted((b["seviye"], b["tur"], b["katman"]) for b in sonuc["bulgular"])


def test_birlesik(tmpdir):
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.core import planlama_birimi as pb
    from pln3113_nip.core.eplan_denetim import eplan_on_denetim
    from pln3113_nip.core.plan_bilancosu import _olcer, plan_bilancosu
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci, adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara

    print("Planlama birimleri (birleşik şema)")
    alan, cizgi, _ = _izgara(tmpdir, "birim", 4)
    project = QgsProject.instance()
    gpkg = alan.source().split("|")[0]
    adalar = [f for f in alan.getFeatures() if not f["mpyy_tur"]]
    adalar = _sirala(adalar)
    _ok("ızgara: 3 x 3 = 9 ada", len(adalar) == 9, str(len(adalar)))
    ids = [f.id() for f in adalar]  # 0 1 2 / 3 4 5 / 6 7 8 (üst satır önce)
    adalara_fonksiyon_ver(ORTA, hedefler=[(alan, [ids[0], ids[1], ids[3], ids[8]])])
    adalara_fonksiyon_ver(PARK, hedefler=[(alan, [ids[4]])])
    denetim_once = _bulgular(eplan_on_denetim(project))

    katman = pb.birim_katmani(project)
    _ok("birim katmanı plan GeoPackage'ında MPYY dışı tablo, projede, alanları doğru",
        katman is not None and katman.isValid() and pb.TABLO in _tablolar(gpkg)
        and project.mapLayer(katman.id()) is not None
        and [f.name() for f in katman.fields()][-4:] == ["BirimNo", "Adi", "Turu", "Aciklama"],
        str([f.name() for f in katman.fields()]) if katman else "yok")
    _ok("ikinci çağrı aynı katmanı döner; gpkg yoluyla da bulunur",
        pb.birim_katmani(project) is katman and pb.birim_katmani(gpkg) is katman)

    # Seçili iki üst sol adadan birim: adalar + aradaki dikey yol.
    g = pb.secili_adalardan_birim(pa.ada_katmanlari(project), [(alan, [ids[0], ids[1]])])
    a0, a1 = alan.getFeature(ids[0]).geometry(), alan.getFeature(ids[1]).geometry()
    orta = QgsPointXY((a0.boundingBox().xMaximum() + a1.boundingBox().xMinimum()) / 2,
                      a0.centroid().asPoint().y())
    yol_k, _e = MpyyYolCizimAraci.katmanlari_bul()
    platform = QgsGeometry.unaryUnion([f.geometry() for f in yol_k["DigerYolNesneleri"].getFeatures()])
    aradaki = platform.intersection(QgsGeometry.unaryUnion([a0, a1]).convexHull())
    tasma = sum(g.intersection(alan.getFeature(i).geometry()).area() for i in ids[2:])
    _ok("türetilen birim iki adayı ve aradaki yolu kapsar",
        a0.difference(g).area() < 0.01 and a1.difference(g).area() < 0.01
        and g.contains(QgsGeometry.fromPointXY(orta)) and aradaki.area() > 100
        and aradaki.difference(g).area() < 1.0,
        f"aradaki yol {aradaki.area():.0f} m², kapsanmayan {aradaki.difference(g).area():.1f} m²")
    _ok("seçilmemiş adalara taşmaz, zarfı aşmaz", tasma < 0.01
        and g.difference(QgsGeometry.unaryUnion([a0, a1]).convexHull()).area() < 0.01, f"taşma {tasma:.3f} m²")
    # L biçimli seçim: çapraz komşuların (1 ve 3) zarfı aradaki seçilmemiş adayı (4) kapsadığı için eklenmez.
    gl = pb.secili_adalardan_birim(pa.ada_katmanlari(project), [(alan, [ids[0], ids[1], ids[3]])])
    a4 = alan.getFeature(ids[4]).geometry()
    _ok("L biçimli seçim: tek parça, köşedeki seçilmemiş adaya taşmaz, onun çevresindeki yolu sarmaz",
        (not gl.isMultipart() or len(gl.asGeometryCollection()) == 1)
        and gl.intersection(a4).area() < 0.01 and gl.intersection(a4.buffer(12, 4)).area() < 0.3 * 12 * a4.length(),
        f"{gl.intersection(a4.buffer(12, 4)).area():.0f} m²")
    try:
        pb.secili_adalardan_birim(pa.ada_katmanlari(project), [])
        hata = None
    except ValueError as exc:
        hata = str(exc)
    _ok("seçim yoksa açık uyarı", hata is not None and "seç" in hata, str(hata))

    # Birimler numara sırasına ters eklenir: B (alt sağ + alt ortanın %70'i), C (orta sol), A (üst iki).
    a7 = alan.getFeature(ids[7]).geometry().boundingBox()
    a8 = alan.getFeature(ids[8]).geometry().boundingBox()
    b_geom = QgsGeometry.fromRect(QgsRectangle(a7.xMinimum() + 0.3 * a7.width(), a8.yMinimum() - 1,
                                               a8.xMaximum() + 1, a8.yMaximum() + 1))
    c_geom = pb.secili_adalardan_birim(pa.ada_katmanlari(project), [(alan, [ids[3]])])
    fb = pb.birim_ekle(katman, b_geom, "Güney", "Alt bölge")
    fc = pb.birim_ekle(katman, c_geom, "Batı")
    fa = pb.birim_ekle(katman, g, "Kuzey")
    _ok("birimler eklendi, kaydedildi (düzenleme kapalı), tür ve ad yazıldı",
        katman.featureCount() == 3 and not katman.isEditable()
        and katman.getFeature(fb)["Turu"] == "Alt bölge" and katman.getFeature(fc)["Turu"] == "Mahalle"
        and katman.getFeature(fa)["Adi"] == "Kuzey", f"{katman.featureCount()} {fa} {fb} {fc}")
    # Tablo var ama katman açılamadıysa (kilit) yeniden yaratılmaz: CreateOrOverwriteLayer birimleri silerdi.
    yazildi = pb._tablo_ac(gpkg, katman.crs())
    sonra = QgsVectorLayer(f"{gpkg}|layername={pb.TABLO}", "kontrol", "ogr").featureCount()
    _ok("var olan birim tablosunun üzerine yazılmaz (birimler kalır)", not yazildi and sonra == 3, f"{yazildi} {sonra}")
    try:
        pb.birim_ekle(katman, b_geom, "x", "Ilce")
        hata = None
    except ValueError as exc:
        hata = str(exc)
    _ok("geçersiz tür reddedilir", hata is not None)

    n = pb.birimleri_numarala(katman)
    no = {fid: katman.getFeature(fid)["BirimNo"] for fid in (fa, fb, fc)}
    _ok("numaralama soldan sağa, yukarıdan aşağıya: üstteki 1, ortadaki 2, alttaki 3",
        n == 3 and no == {fa: "1", fc: "2", fb: "3"}, str(no))
    katman.startEditing()
    katman.changeAttributeValue(fc, katman.fields().indexOf("BirimNo"), None)
    katman.commitChanges()
    n2 = pb.birimleri_numarala(katman)
    _ok("boş numara sıradakini alır (4), diğerleri korunur", n2 == 1 and katman.getFeature(fc)["BirimNo"] == "4"
        and katman.getFeature(fa)["BirimNo"] == "1" and katman.getFeature(fb)["BirimNo"] == "3")
    pb.birimleri_numarala(katman, hepsini=True)
    _ok("hepsini: baştan 1-2-3", [katman.getFeature(f)["BirimNo"] for f in (fa, fc, fb)] == ["1", "2", "3"])

    # Bilanço
    satirlar = pb.birim_bilancosu(project, katman)
    b = plan_bilancosu(project, bolge_katmani=katman)
    da = _olcer(alan, project)
    adlar = [s["Adi"] for s in satirlar]
    _ok("satırlar numara sırasıyla, sonda birim dışı", adlar == ["Kuzey", "Batı", "Güney", pb.BIRIM_DISI], str(adlar))
    toplam = sum(s["toplam_m2"] for s in satirlar)
    _ok("birim toplamları (birim dışı dahil) plan toplamına eşit", abs(toplam - b.plan_m2) < 0.01,
        f"{toplam:.3f} / {b.plan_m2:.3f}")
    _ok("her ada bir satırda; nüfus toplamı plan bilançosuna eşit",
        sum(s["ada_sayisi"] for s in satirlar) == 9 and abs(sum(s["ust_nufus"] for s in satirlar) - b.ust_nufus) < 0.01
        and abs(sum(s["alt_nufus"] for s in satirlar) - b.alt_nufus) < 0.01,
        f"{sum(s['ust_nufus'] for s in satirlar):.1f} / {b.ust_nufus:.1f}")
    for fonk in set(b.kullanim):
        if abs(sum(s["kullanim"].get(fonk, 0.0) for s in satirlar) - b.kullanim[fonk][0]) > 0.01:
            _ok(f"kullanım toplamı ({fonk})", False)
    kuzey, bati, guney, disi = satirlar
    kuzey_konut = da.measureArea(a0) + da.measureArea(a1)
    _ok("Kuzey: iki konut adası tam alanla, arada yol; üst nüfus > 0; Ek-2 açığı var (donatı yok)",
        kuzey["ada_sayisi"] == 2 and abs(kuzey["kullanim"].get(ORTA, 0) - kuzey_konut) < 0.01
        and kuzey["kullanim"].get(pb.YOL, 0) > 100 and kuzey["ust_nufus"] > 0 and kuzey["ek2_acik"]
        and all(a["acik_m2"] > 0 for a in kuzey["ek2_acik"]),
        f"{kuzey['ust_nufus']:.0f} kişi, açık: {[a['kategori'] for a in kuzey['ek2_acik']]}")
    _ok("Güney: alt sağ ada ve %70'i içinde kalan alt orta ada en çok örtüştüğü birime",
        guney["ada_sayisi"] == 2
        and abs(guney["kullanim"].get(ORTA, 0) - da.measureArea(alan.getFeature(ids[8]).geometry())) < 0.01,
        str({k: round(v) for k, v in guney["kullanim"].items()}))
    _ok("birim dışı: kalan 4 ada (park dahil) ve kalan yol",
        disi["ada_sayisi"] == 4 and disi["kullanim"].get(PARK, 0) > 0 and disi["kullanim"].get(pb.YOL, 0) > 0
        and disi["alan_m2"] is None and bati["ada_sayisi"] == 1)
    # Birimin %30'u: ada birim dışına (daha çok dışarıda).
    katman.startEditing()
    katman.changeGeometry(fb, QgsGeometry.fromRect(QgsRectangle(a7.xMinimum() + 0.7 * a7.width(), a8.yMinimum() - 1,
                                                                a8.xMaximum() + 1, a8.yMaximum() + 1)))
    satirlar2 = pb.birim_bilancosu(project, katman)
    _ok("adanın %30'u birimde (kaydedilmemiş düzenleme): ada birim dışında sayılır",
        satirlar2[2]["ada_sayisi"] == 1 and satirlar2[3]["ada_sayisi"] == 5
        and abs(sum(s["toplam_m2"] for s in satirlar2) - b.plan_m2) < 0.01,
        str([s["ada_sayisi"] for s in satirlar2]))
    katman.rollBack()

    import openpyxl
    yol = pb.excel_yaz(os.path.join(tmpdir, "birim_bilancosu"), satirlar)
    wb = openpyxl.load_workbook(yol)
    ws = wb["Birimler"]
    son = [c.value for c in ws[ws.max_row]]
    _ok("Excel: birimler, kullanım dağılımı, Ek-2 açığı; TOPLAM satırı plan toplamı",
        wb.sheetnames == ["Birimler", "Kullanım dağılımı (ha)", "Ek-2 açığı"] and son[0] == "TOPLAM"
        and abs(son[4] - round(b.plan_m2 / 1e4, 3)) < 0.002 and ws.max_row == 6, str(son))

    # e-Plan: ön denetim ve aktarım tabloyu görmez.
    denetim_sonra = _bulgular(eplan_on_denetim(project))
    _ok("e-Plan ön denetimi birim tablosundan etkilenmez (bulgular aynı, birimden söz yok)",
        denetim_sonra == denetim_once
        and not any(pb.TABLO in str(x) or pb.KATMAN_ADI in str(x) for x in denetim_sonra),
        f"{len(denetim_once)}/{len(denetim_sonra)}")
    denetim_dosya = eplan_on_denetim(project, gpkg=gpkg)
    _ok("dosyadan ön denetim de birimden söz etmez",
        not any(pb.TABLO in str(b_) or pb.KATMAN_ADI in str(b_) for b_ in denetim_dosya["bulgular"]))
    from qgis.core import QgsProcessingContext, QgsProcessingFeedback
    from pln3113_nip.algorithms.alg_birlesik_disa_aktar import BirlesikDisaAktarAlgorithm
    out = os.path.join(tmpdir, "birim_eplan.gpkg")
    alg = BirlesikDisaAktarAlgorithm()
    alg.initAlgorithm()
    alg.run({"INPUT": gpkg, "OUTPUT": out}, QgsProcessingContext(), QgsProcessingFeedback())
    _ok("e-Plan aktarımında birim tablosu yok", os.path.exists(out) and pb.TABLO not in _tablolar(out)
        and "GelismeKonut" in _tablolar(out))

    # Planın kendi katmanı birim diye seçilirse: her nesne ayrı birim, pay dağıtılamaz -> açık uyarı
    genel = plan_bilancosu()
    kendi = plan_bilancosu(bolge_katmani=alan)
    uyari = next((u for u in kendi.uyarilar if "birimlerin çoğunda konut adası yok" in u), "")
    _ok("plan katmanı birim seçilince: payın çoğu dağıtılamaz, uyarı katmanı adıyla anar ve birim katmanını önerir",
        kendi.ust_nufus < genel.ust_nufus and f"'{alan.name()}'" in uyari and "Planlama birimleri" in uyari
        and not any("numaralı planlama biriminde konut adası yok" in u for u in kendi.uyarilar),
        f"{kendi.ust_nufus:.0f} < {genel.ust_nufus:.0f} {uyari[:60]}")
    _ok("plan geneli (birim yok) bu uyarıyı vermez",
        not any("birimlerin çoğunda konut adası yok" in u for u in genel.uyarilar))
    # Panel: birim kutusunda planın kendi katmanları yok, birim katmanı seçilebilir
    from pln3113_nip.tests.test_dock_qgis import Rig
    # Birim olmayan poligonlar (plan blokları) ve birim benzeri olanlar

    def _poligon(ad, alanlar=""):
        k = QgsVectorLayer(f"MultiPolygon?crs={alan.crs().authid()}{alanlar}", ad, "memory")
        project.addMapLayer(k)
        return k
    meri, fiziki, calisma = (_poligon(ad) for ad in ("Meri plan", "Fiziki mevcut durum", "Çalışma alanı sınırı"))
    mahalle = _poligon("Mahalle sınırları")
    birimno = _poligon("sayim_bloklari", "&field=BirimNo:string")
    adi_turu = _poligon("bloklar_x", "&field=Adi:string&field=Turu:string")
    sadece_adi = _poligon("bloklar_y", "&field=Adi:string")
    bolge = _poligon("Planlama Bölgesi")
    rig = Rig()
    try:
        rig.dock._bil_bolge_istisnalari()
        kutu0 = rig.dock.cmb_bil_bolge
        sunulan0 = {kutu0.layer(i).id() for i in range(kutu0.count()) if kutu0.layer(i) is not None}
        _ok("birim kutusu: meri plan, fiziki mevcut durum, çalışma alanı sınırı ve alanı olmayan ya da yalnız Adi alanlı "
            "bloklar listede yok",
            not ({meri.id(), fiziki.id(), calisma.id(), sadece_adi.id()} & sunulan0), str(sorted(sunulan0)))
        _ok("birim kutusu: planlama birimleri katmanı, adında mahalle ya da bölge geçen, BirimNo ya da Adi + Turu "
            "alanı olan poligonlar listede",
            {katman.id(), mahalle.id(), birimno.id(), adi_turu.id(), bolge.id()} <= sunulan0, str(sorted(sunulan0)))
        kutu0.setLayer(calisma)
        _ok("listede olmayan katman seçilemez (kutu boş kalır = plan geneli)", kutu0.currentLayer() is None)
        kutu = rig.dock.cmb_bil_bolge
        kutu.setLayer(alan)
        sunulan = {kutu.layer(i).id() for i in range(kutu.count()) if kutu.layer(i) is not None}
        kutu.setLayer(katman)
        _ok("birim kutusu: plan ada/çizgi katmanları listede yok (seçilemez), birim katmanı var",
            alan.id() not in sunulan and cizgi.id() not in sunulan and katman.id() in sunulan
            and kutu.currentLayer() is katman, str(sorted(sunulan)))
    finally:
        rig.close()
    project.clear()


def test_resmi(tmpdir):
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.core import planlama_birimi as pb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    from pln3113_nip.core.plan_bilancosu import plan_bilancosu
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver, imar_adalari_katmani
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, _line
    from qgis.core import QgsVectorLayerUtils

    print("Planlama birimleri (resmî şema, duman)")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "birim_resmi.gpkg")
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
    ara = imar_adalari_katmani(project, olustur=False)
    adalar = _sirala(ara.getFeatures())
    adalara_fonksiyon_ver(ORTA, project, hedefler=[(ara, [adalar[0].id()])])
    katman = pb.birim_katmani(project)
    _ok("resmî: birim tablosu Yolorta'nın GeoPackage'ında", katman is not None and pb.TABLO in _tablolar(gpkg))
    sol_alt = [f.id() for f in ara.getFeatures()]
    sol_alt = sorted(sol_alt, key=lambda i: (ara.getFeature(i).geometry().centroid().asPoint().y(),
                                             ara.getFeature(i).geometry().centroid().asPoint().x()))[:2]
    g = pb.secili_adalardan_birim(pa.ada_katmanlari(project), [(ara, sol_alt)])
    konut = find_mpyy_layer("GelismeKonut", project)
    tasma = sum(g.intersection(f.geometry()).area() for f in konut.getFeatures())
    _ok("resmî: ara katmandaki iki adadan birim, konut adasına taşmaz",
        all(ara.getFeature(i).geometry().difference(g).area() < 0.01 for i in sol_alt) and tasma < 0.01,
        f"taşma {tasma:.3f}")
    pb.birim_ekle(katman, g, "Alt")
    pb.birimleri_numarala(katman)
    satirlar = pb.birim_bilancosu(project, katman)
    b = plan_bilancosu(project, bolge_katmani=katman)
    _ok("resmî: birim + birim dışı toplamı plan toplamı; birimde 2 ada, dışarıda 2 ada",
        len(satirlar) == 2 and abs(sum(s["toplam_m2"] for s in satirlar) - b.plan_m2) < 0.01
        and satirlar[0]["ada_sayisi"] == 2 and satirlar[1]["ada_sayisi"] == 2 and satirlar[0]["BirimNo"] == "1",
        str([(s["Adi"], s["ada_sayisi"], round(s["toplam_m2"])) for s in satirlar]))
    project.clear()


def run_all(tmpdir):
    test_birlesik(tmpdir)
    test_resmi(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-birim-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-birim-")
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
