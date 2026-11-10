# -*- coding: utf-8 -*-
"""QGIS değer testleri: 1/5000 plan paftası (yazdırma düzeni ve PDF).

- Pafta alanı: plan onama sınırı yokken plan katmanlarının kapsamı, varken sınırın kendisi.
- Pafta ızgarası sınırı örter, her hücre sınıra değer; bilinmeyen kağıtta açık hata.
- Düzen: harita ölçeği tam 1/5000, lejant haritaya bağlı ve süzgeçli, kuzey oku, çizgi ölçeği, künye.
- PDF: %PDF ile başlar, 10 KB'tan büyük; her pafta için bir PDF, düzen yöneticisinde aynı adlı düzen
  değiştirilir.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_pafta_qgis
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


def _sinir_ekle(alan, x0, y0, x1, y1):
    g = QgsGeometry.fromPolygonXY([[QgsPointXY(x0, y0), QgsPointXY(x1, y0), QgsPointXY(x1, y1),
                                    QgsPointXY(x0, y1), QgsPointXY(x0, y0)]])
    alan.startEditing()
    f = QgsVectorLayerUtils.createFeature(alan, g, {alan.fields().indexOf("fonksiyon"): "PLAN ONAMA SINIRI",
                                                    alan.fields().indexOf("PlanAdi"): "Deneme Mahallesi",
                                                    alan.fields().indexOf("Pin"): 1.0})
    alan.addFeature(f)
    alan.commitChanges()
    return g


def _lejant_girdileri(leg):
    model = leg.model()
    return sum(len(model.layerLegendNodes(nl)) for nl in model.rootGroup().findLayers())


def test_pafta(tmpdir):
    from pln3113_nip.core import pafta as pf
    from pln3113_nip.core.nip_birlesik import lejant_daralt
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _izgara

    print("Pafta alanı ve ızgara")
    alan, _cizgi, _ = _izgara(tmpdir, "pafta", 3)
    project = QgsProject.instance()
    kapsam = pf.pafta_alani(project)
    _ok("sınır yokken pafta alanı plan katmanlarının kapsamıdır", not kapsam.isEmpty()
        and kapsam.boundingBox().contains(alan.extent()), kapsam.boundingBox().toString(1))

    uzun = 2 * ARALIK + 100
    sinir = _sinir_ekle(alan, X0 - 60, Y0 - 60, X0 + uzun + 10, Y0 + uzun + 10)
    lejant_daralt(alan)
    kapsam = pf.pafta_alani(project)
    _ok("pafta alanı plan onama sınırıdır", kapsam.symDifference(sinir).area() < 0.01, f"{kapsam.area():.0f} m²")
    _ok("plan adı sınırın PlanAdi niteliğinden", pf._plan_adi(project) == "Deneme Mahallesi", pf._plan_adi(project))

    hucreler = pf.paftalar(kapsam, 5000, "A3", yatay=False)
    birlesim = QgsGeometry.unaryUnion([QgsGeometry.fromRect(h) for h in hucreler])
    g_mm, y_mm = pf.harita_alani_mm("A3", False)
    _ok("1/5000 A3 dikey: en az bir pafta, birleşimi sınırı örter", len(hucreler) >= 1
        and birlesim.contains(kapsam), f"{len(hucreler)} pafta, çerçeve {g_mm:.0f}x{y_mm:.0f} mm")
    _ok("çerçeve boyutu = harita alanı mm x ölçek / 1000", all(
        abs(h.width() - g_mm * 5) < 1e-6 and abs(h.height() - y_mm * 5) < 1e-6 for h in hucreler))
    _ok("hiçbir pafta sınırı ıskalamaz", all(kapsam.intersects(QgsGeometry.fromRect(h)) for h in hucreler))

    cok = pf.paftalar(kapsam, 1000, "A3", yatay=False)
    birlesim = QgsGeometry.unaryUnion([QgsGeometry.fromRect(h) for h in cok])
    adlar = [h.ad for h in cok]
    _ok("1/1000: çok pafta, sınırı örter, her biri sınıra değer, adlar tekil (A1, A2 ...)", len(cok) > 1
        and birlesim.contains(kapsam) and all(kapsam.intersection(QgsGeometry.fromRect(h)).area() > 0 for h in cok)
        and len(set(adlar)) == len(adlar) and adlar[0] == "A1", str(adlar))

    try:
        pf.paftalar(kapsam, 5000, "B4")
        _ok("bilinmeyen kağıt boyutunda açık hata", False, "hata verilmedi")
    except ValueError as e:
        _ok("bilinmeyen kağıt boyutunda açık hata", "B4" in str(e) and "A1" in str(e), str(e))

    print("Yazdırma düzeni")
    duzen = pf.pafta_duzeni(project, hucreler[0], 5000, "A3", yatay=False,
                            kunye={"hazirlayan": "Plancı", "pafta": hucreler[0].ad})
    harita = pf.harita_ogesi(duzen)
    _ok("harita ölçeği 1/5000 (± 0,5)", harita is not None and abs(harita.scale() - 5000) <= 0.5,
        f"{harita.scale():.3f}" if harita else "harita yok")
    _ok("harita paftanın merkezinde", harita.extent().center().distance(hucreler[0].center()) < 0.01)
    _ok("harita plan katmanlarını gösterir", alan in harita.layers(), str([lyr.name() for lyr in harita.layers()]))
    _ok("haritanın çerçevesi var", harita.frameEnabled())
    leg = pf.lejant_ogesi(duzen)
    girdi = _lejant_girdileri(leg) if leg else 0
    _ok("lejant var, haritaya bağlı, haritaya göre süzülür, en az bir girdi", leg is not None
        and leg.linkedMap() is harita and leg.legendFilterByMapEnabled() and girdi >= 1, f"{girdi} girdi")
    ogeler = {i.id(): i for i in duzen.items() if hasattr(i, "id")}
    from qgis.core import Qgis, QgsLayoutItemPicture, QgsLayoutItemScaleBar
    ok = ogeler.get("kuzey_oku")
    _ok("kuzey oku (QGIS SVG'si ya da 'K ↑' yazısı)", ok is not None and (
        not isinstance(ok, QgsLayoutItemPicture) or os.path.isfile(ok.picturePath())),
        ok.picturePath() if isinstance(ok, QgsLayoutItemPicture) else "yazı")
    sb = ogeler.get("olcek_cubugu")
    _ok("çizgi ölçeği metre, 100 m'lik parçalar", isinstance(sb, QgsLayoutItemScaleBar)
        and sb.units() == Qgis.DistanceUnit.Meters and sb.unitsPerSegment() == 100 and sb.numberOfSegments() >= 1,
        f"{sb.unitsPerSegment()} x {sb.numberOfSegments()}" if sb else "yok")
    kunye = {k: ogeler[k].text() for k in ogeler if k.startswith("kunye_") and hasattr(ogeler[k], "text")}
    _ok("künye: plan adı, 1/5000 Nazım İmar Planı, pafta, tarih, hazırlayan",
        kunye.get("kunye_plan_adi") == "Deneme Mahallesi" and kunye.get("kunye_baslik") == "1/5000 Nazım İmar Planı"
        and hucreler[0].ad in kunye.get("kunye_pafta", "") and "Tarih" in kunye.get("kunye_tarih", "")
        and "Plancı" in kunye.get("kunye_hazirlayan", ""), str(kunye))

    print("PDF")
    yol = pf.pdf_yaz(duzen, os.path.join(tmpdir, "tek", "pafta.pdf"))
    with open(yol, "rb") as f:
        bas = f.read(4)
    boyut = os.path.getsize(yol)
    _ok("PDF yazıldı: %PDF ile başlar, 10 KB'tan büyük", bas == b"%PDF" and boyut > 10 * 1024, f"{boyut} bayt")
    try:
        pf.pdf_yaz(duzen, os.path.join(yol, "olmaz.pdf"))  # klasör yerine dosya: yazılamaz
        _ok("yazılamayan yolda Türkçe ValueError", False, "hata verilmedi")
    except ValueError as e:
        _ok("yazılamayan yolda Türkçe ValueError", "PDF" in str(e), str(e))

    klasor = os.path.join(tmpdir, "paftalar")
    yollar = pf.paftalari_yaz(project, klasor, 1000, "A3", yatay=False, kunye={"hazirlayan": "Plancı"})
    dosyalar = sorted(p.name for p in Path(klasor).glob("*.pdf"))
    _ok("her pafta için bir PDF", len(yollar) == len(cok) == len(dosyalar)
        and all(os.path.getsize(p) > 10 * 1024 for p in yollar), str(dosyalar))
    yonetici = project.layoutManager()
    adlar = sorted(d.name() for d in yonetici.printLayouts())
    pf.paftalari_yaz(project, klasor, 1000, "A3", yatay=False)
    adlar2 = sorted(d.name() for d in yonetici.printLayouts())
    _ok("düzenler düzen yöneticisinde; yeniden yazınca aynı adlılar değiştirilir", len(adlar) == len(cok)
        and adlar == adlar2, str(adlar2))
    yollar = pf.paftalari_yaz(project, os.path.join(tmpdir, "yatay"), 5000, "A1", yatay=True, yoneticiye_ekle=False)
    _ok("A1 yatay 1/5000: tek pafta, düzen yöneticisine eklenmedi", len(yollar) == 1
        and os.path.getsize(yollar[0]) > 10 * 1024 and len(yonetici.printLayouts()) == len(cok), str(yollar))


def test_kavsak_adasi_lejanti(tmpdir):
    """Kavşak adaları (PASİF YEŞİL ALAN, türü KavsakTuru'nda) lejantta ayrı satırdır: dönel kavşak orta adası,
    ayırıcı ada, damla adası, kavşak adası. Kavşak adası olmayan pasif yeşil alan kendi satırında kalır;
    yalnız çizilen türler görünür; paftanın lejantı da aynı satırları gösterir."""
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core import pafta as pf
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.core.nip_birlesik import KAVSAK_ADASI_TURLERI, lejant_daralt
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci, adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _izgara

    print("Pafta lejantında kavşak adaları")
    alan, _cizgi, _ = _izgara(tmpdir, "kavsak_lejant", 3)
    k, _e = MpyyYolCizimAraci.katmanlari_bul()
    etiket = dict(KAVSAK_ADASI_TURLERI)

    def satirlar():
        lejant_daralt(alan)
        ust = next(r for r in alan.renderer().rootRule().children() if "AcikYesilAlan" in r.filterExpression())
        return [c.label() for c in ust.children()]

    def ucgen(x, y):
        return QgsGeometry.fromPolygonXY([[QgsPointXY(X0 + 50 + x + a, Y0 + 50 + y + b)
                                           for a, b in ((-2, 2), (2, 2), (0, -2), (-2, 2))]])
    orta = QgsPointXY(X0 + 50 + ARALIK, Y0 + 50 + ARALIK)
    daire, _m = pa.donel_kavsak_adasi(k["Yolorta"], orta, 4.0)
    pa.kavsak_adasi_ekle(daire, pa.DONEL_KAVSAK)
    pa.kavsak_adasi_ekle(ucgen(2 * ARALIK, ARALIK), kc.DAMLA_ADASI)
    _ok("yalnız çizilen kavşak adası türleri lejantta, kendi adlarıyla; düz pasif yeşil satırı yok",
        satirlar() == [etiket[pa.DONEL_KAVSAK], etiket[kc.DAMLA_ADASI]], str(satirlar()))
    pa.kavsak_adasi_ekle(ucgen(ARALIK, 2 * ARALIK), kc.AYIRICI_ADA)
    pa.kavsak_adasi_ekle(ucgen(2 * ARALIK, 2 * ARALIK), pa.KAVSAK_ADASI)
    ada = next(f for f in alan.getFeatures() if not f["mpyy_tur"])
    adalara_fonksiyon_ver(pa.PASIF_YESIL, hedefler=[(alan, [ada.id()])])
    beklenen = ["PASİF YEŞİL ALAN"] + [e for _t, e in KAVSAK_ADASI_TURLERI]
    _ok("dört kavşak adası türü ve düz pasif yeşil alan ayrı satırlar (orta ada, ayırıcı, damla, kavşak adası)",
        satirlar() == beklenen, str(satirlar()))
    anahtarlar = [r.ruleKey() for r in alan.renderer().rootRule().descendants()]
    _ok("kural anahtarları tekil (lejant satırı açılıp kapanabilir)", len(anahtarlar) == len(set(anahtarlar)))
    kapsam = pf.pafta_alani(QgsProject.instance())
    duzen = pf.pafta_duzeni(QgsProject.instance(), pf.paftalar(kapsam, 5000, "A3", yatay=False)[0], 5000, "A3",
                            yatay=False)
    leg = pf.lejant_ogesi(duzen)
    leg.updateFilterByMap(False)
    model = leg.model()
    yazilar = [n.data(0) for nl in model.rootGroup().findLayers() for n in model.layerLegendNodes(nl)]
    _ok("pafta lejantında kavşak adası satırları var", all(any(e in (y or "") for y in yazilar) for e in beklenen[1:]),
        str([y for y in yazilar if y and ("ADA" in y or "YEŞİL" in y)]))
    QgsProject.instance().clear()

    # Resmî şema: AcikYesilAlan katmanının e-Plan SLD stilinde de aynı satırlar.
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    gpkg = os.path.join(tmpdir, "resmi_lejant.gpkg")
    create_nip_workspace(gpkg)
    load_nip_layers(gpkg, project=QgsProject.instance())
    yesil = find_mpyy_layer("AcikYesilAlan")
    etiketler = [r.label() for r in yesil.renderer().rootRule().children()]
    i = etiketler.index("PASIF_YESIL_ALAN") if "PASIF_YESIL_ALAN" in etiketler else -1
    _ok("resmî şemada da kavşak adaları pasif yeşil alanın hemen ardından ayrı satırlar",
        i >= 0 and etiketler[i + 1:i + 5] == [e for _t, e in KAVSAK_ADASI_TURLERI], str(etiketler[max(i, 0):i + 5]))
    QgsProject.instance().clear()


def run_all(tmpdir):
    test_pafta(tmpdir)
    test_kavsak_adasi_lejanti(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-pafta-")
    if owns:
        os.environ.setdefault("QGIS_CUSTOM_CONFIG_PATH", profile.name)
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-pafta-")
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
