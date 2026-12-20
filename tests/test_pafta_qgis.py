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


def test_ozel_boy_anahtar_elle(tmpdir):
    """A0'a sığmayan alan: özel boy tek sayfa, paftalı çıktıda pafta anahtarı, ölçeği kilitli elle düzen."""
    from qgis.core import QgsLayoutItemPolygon, QgsLayoutSize, QgsRectangle
    from pln3113_nip.core import pafta as pf
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _izgara

    print("Özel boy (saf)")
    genis = QgsGeometry.fromRect(QgsRectangle(0, 0, 8000, 3000))
    (g, y), yatay = pf.ozel_kagit(genis, 5000)
    _ok("8 x 3 km, 1/5000: yatay, sayfa harita + şerit kadar (1820 x 640 mm), A0'dan büyük",
        yatay and (g, y) == (1820.0, 640.0) and g > 1189, f"{g:.0f} x {y:.0f}")
    hg, hy = pf.harita_alani_mm((g, y), yatay)
    _ok("özel boyda harita çerçevesi sınır kutusunu ölçekte örter", hg >= 8000 / 5 and hy >= 3000 / 5,
        f"{hg:.0f} x {hy:.0f} mm")
    (g2, y2), yatay2 = pf.ozel_kagit(QgsGeometry.fromRect(QgsRectangle(0, 0, 3000, 8000)), 25000)
    _ok("dikey alan 1/25000: dikey, en kısa kenar 420 mm", not yatay2 and g2 == 420.0 and y2 < 841, f"{g2} x {y2}")
    try:
        pf.ozel_kagit(QgsGeometry.fromRect(QgsRectangle(0, 0, 30000, 1000)), 5000)
        _ok("PDF sınırını aşan özel boyda açık hata", False, "hata verilmedi")
    except ValueError as e:
        _ok("PDF sınırını aşan özel boyda açık hata", "paftalı" in str(e), str(e))
    _ok("rulo uyarısı: 900 mm sessiz, 1000 mm 1067 rulo, 1500 mm paftalı öner",
        pf.rulo_uyarisi((1820, 900)) == "" and "1067" in pf.rulo_uyarisi((1820, 1000))
        and "paftalı" in pf.rulo_uyarisi((2000, 1500)))

    print("Özel boy, pafta anahtarı ve ölçek kilidi (QGIS)")
    alan, _cizgi, _ = _izgara(tmpdir, "ozel", 3)
    uzun = 2 * ARALIK + 100
    _sinir_ekle(alan, X0 - 60, Y0 - 60, X0 + uzun + 10, Y0 + uzun + 10)
    project = QgsProject.instance()
    kapsam = pf.pafta_alani(project)
    yollar = pf.paftalari_yaz(project, os.path.join(tmpdir, "ozel"), 1000, pf.OZEL, yoneticiye_ekle=True, ad="Özel")
    duzen = project.layoutManager().layoutByName("Özel 1")
    harita = pf.harita_ogesi(duzen) if duzen else None
    sayfa = duzen.pageCollection().page(0).pageSize() if duzen else None
    (og, oy), _y = pf.ozel_kagit(kapsam, 1000)
    _ok("özel boy: tek PDF, sayfa ozel_kagit boyunda, harita bütün sınırı gösterir, ölçek 1/1000",
        len(yollar) == 1 and os.path.getsize(yollar[0]) > 10 * 1024 and sayfa is not None
        and abs(sayfa.width() - og) < 0.01 and abs(sayfa.height() - oy) < 0.01
        and harita.extent().contains(kapsam.boundingBox()) and abs(harita.scale() - 1000) <= 0.5,
        f"{sayfa.width():.0f} x {sayfa.height():.0f} mm" if sayfa else "düzen yok")

    harita.setScale(10000)
    harita.refresh()
    harita.attemptResize(QgsLayoutSize(harita.rect().width() * 0.5, harita.rect().height() * 0.5))
    _ok("ölçek kilitli: setScale ve çerçeve küçültmeden sonra yine 1/1000", abs(harita.scale() - 1000) <= 0.5
        and harita.dataDefinedProperties().isActive(pf.olcek_ozelligi()), f"{harita.scale():.2f}")

    pf.paftalari_yaz(project, os.path.join(tmpdir, "anahtar"), 1000, "A3", yatay=False, ad="Anahtar")
    cok = pf.paftalar(kapsam, 1000, "A3", yatay=False)
    d1 = project.layoutManager().layoutByName(f"Anahtar {cok[0].ad}")
    kimlikler = {i.id() for i in d1.items() if hasattr(i, "id")}
    _ok("çok paftada her paftada pafta anahtarı: bütün paftaların hücresi, sınır çokgeni",
        all(f"pafta_anahtari_{h.ad}" in kimlikler for h in cok)
        and any(isinstance(i, QgsLayoutItemPolygon) for i in d1.items()), f"{len(cok)} pafta")
    tek = project.layoutManager().layoutByName("Özel 1")
    _ok("tek paftada anahtar yok", not any(i.id().startswith("pafta_anahtari") for i in tek.items()
                                           if hasattr(i, "id")))

    print("Elle düzen")
    for olcek in (5000, 25000):
        d = pf.elle_duzen(project, olcek, "A3", yatay=True)
        h = pf.harita_ogesi(d)
        h.setScale(olcek * 3)
        h.refresh()
        _ok(f"elle düzen 1/{olcek}: düzen yöneticisinde, ölçek kilitli, alanın ortasında",
            project.layoutManager().layoutByName("Pafta (elle)") is d and abs(h.scale() - olcek) <= 0.5
            and h.extent().center().distance(kapsam.boundingBox().center()) < 0.01, f"{h.scale():.2f}")
    adet = sum(1 for d in project.layoutManager().printLayouts() if d.name() == "Pafta (elle)")
    _ok("elle düzen yeniden kurulunca aynı adlı değiştirilir", adet == 1, str(adet))
    d = pf.elle_duzen(project, 1000, pf.OZEL)
    s = d.pageCollection().page(0).pageSize()
    _ok("elle düzen özel boyda sayfayı alana göre açar", abs(s.width() - og) < 0.01, f"{s.width():.0f} mm")

    print("Çıktı biçimleri")
    _ok("raster DPI: A0 300 dpi kalır, 1820 x 1000 mm düşer",
        pf.raster_dpi((1189, 841)) == 300 and pf.raster_dpi((1820, 1000)) < 300, str(pf.raster_dpi((1820, 1000))))
    imza = {"png": b"\x89PNG", "jpg": b"\xff\xd8", "tif": (b"II*\x00", b"MM\x00*")}
    for bicim in ("png", "jpg", "tif"):
        sonuc = pf.paftalari_disa_aktar(project, os.path.join(tmpdir, bicim), 1000, "A3", yatay=False, bicim=bicim,
                                        dpi=50, yoneticiye_ekle=False)
        yollar = sonuc["yollar"]
        with open(yollar[0], "rb") as f:
            bas = f.read(4)
        beklenen = imza[bicim] if isinstance(imza[bicim], tuple) else (imza[bicim],)
        dunya = os.path.splitext(yollar[0])[0] + {"png": ".pgw", "jpg": ".jgw", "tif": ".tfw"}[bicim]
        piksel = None
        if os.path.isfile(dunya):
            with open(dunya, encoding="ascii") as f:
                piksel = float(f.readline())
        # 1/1000, 50 dpi: bir piksel 1000 x 0,0254 / 50 = 0,508 m
        _ok(f"{bicim.upper()}: her pafta bir dosya, imza doğru, dünya dosyası 0,508 m/piksel (ölçek doğru)",
            len(yollar) == len(cok) and any(bas.startswith(b) for b in beklenen) and piksel is not None
            and abs(piksel - 0.508) < 1e-3, f"{len(yollar)} dosya, {bas!r}, piksel {piksel}")
    yollar = pf.paftalari_yaz(project, os.path.join(tmpdir, "svg"), 1000, "A3", yatay=False, bicim="svg",
                              yoneticiye_ekle=False)
    with open(yollar[0], encoding="utf-8", errors="replace") as f:
        svg = f.read()
    _ok("SVG: her pafta bir dosya, <svg> belgesi", len(yollar) == len(cok) and "<svg" in svg, f"{len(svg)} karakter")
    sonuc = pf.paftalari_disa_aktar(project, os.path.join(tmpdir, "html"), 1000, "A3", yatay=False, bicim="jpeg",
                                    dpi=40, yoneticiye_ekle=False)
    _ok("'jpeg' de kabul edilir (.jpg yazılır)", sonuc["yollar"][0].endswith(".jpg"))
    sonuc = pf.paftalari_disa_aktar(project, os.path.join(tmpdir, "html"), 1000, "A3", yatay=False, bicim="html",
                                    yoneticiye_ekle=False)
    with open(sonuc["yollar"][0], encoding="utf-8") as f:
        sayfa_html = f.read()
    _ok("HTML: tek dosya, her pafta gömülü PNG, plan adı ve ölçek, ekran notu", len(sonuc["yollar"]) == 1
        and sayfa_html.count('src="data:image/png;base64,') == len(cok) and "Deneme Mahallesi" in sayfa_html
        and "1/1.000" in sayfa_html and "PDF" in sayfa_html, f"{len(sayfa_html) // 1024} KB")
    try:
        pf.paftalari_yaz(project, tmpdir, 1000, "A3", bicim="dwg")
        _ok("bilinmeyen biçimde açık hata", False, "hata verilmedi")
    except ValueError as e:
        _ok("bilinmeyen biçimde açık hata", "dwg" in str(e) and "pdf" in str(e), str(e))

    print("MPYY lejantıyla pafta")
    from pln3113_nip.core.mpyy_lejant import mpyy_lejanti_kaldir, sunum_grubu
    mpyy_lejanti_kaldir(project)
    sonuc = pf.paftalari_disa_aktar(project, os.path.join(tmpdir, "mpyy"), 1000, pf.OZEL, ad="MPYY",
                                    mpyy_lejanti=True)
    leg = pf.lejant_ogesi(project.layoutManager().layoutByName("MPYY 1"))
    gruplar = [g.name() for g in leg.model().rootGroup().children() if g.nodeType() == 0]
    _ok("mpyy_lejanti=True: sunum grubu kurulur, pafta lejantı üst konu gruplarıyla", sonuc["mpyy"]
        and sunum_grubu(project) is not None and len(gruplar) >= 1, str(gruplar))
    kimlikler = [d.layerId() for d in sunum_grubu(project).findLayers()]
    sunum_grubu(project).setItemVisibilityChecked(False)
    pf.paftalari_disa_aktar(project, os.path.join(tmpdir, "mpyy1"), 1000, pf.OZEL, ad="MPYY", mpyy_lejanti=True)
    _ok("lejant varken yeniden kurulur (plan değiştiyse güncel), gizliyse görünür olur",
        [d.layerId() for d in sunum_grubu(project).findLayers()] != kimlikler
        and sunum_grubu(project).itemVisibilityChecked())
    mpyy_lejanti_kaldir(project)
    pf.paftalari_disa_aktar(project, os.path.join(tmpdir, "mpyy2"), 1000, pf.OZEL, ad="Duz")
    _ok("mpyy_lejanti=False: sunum grubu kurulmaz", sunum_grubu(project) is None)
    QgsProject.instance().clear()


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


def test_kenar_aks_ve_birimler(tmpdir):
    """Ada kenarı ve yol aksı çıktıda varsayılan kapalı (stil geçersiz kılması, lejantta yok), yol genişlik
    sembolü basılır, plan stili değişmez; kenar_aks=True ile görünür. Tam stilde piksel birimi kalmaz."""
    from qgis.core import Qgis
    from pln3113_nip.core import pafta as pf
    from pln3113_nip.core.nip_birlesik import lejant_daralt, tam_renderer
    from pln3113_nip.core.sld_font_markers import _hedefler
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _izgara

    print("Çıktıda ada kenarı ve yol aksı; piksel birimi")
    alan, cizgi, _ = _izgara(tmpdir, "kenar_aks", 3)
    uzun = 2 * ARALIK + 100
    _sinir_ekle(alan, X0 - 60, Y0 - 60, X0 + uzun + 10, Y0 + uzun + 10)
    cizgi.startEditing()
    yolorta = next(f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta")
    cizgi.changeAttributeValue(yolorta.id(), cizgi.fields().indexOf("SembolKonumu"), 0.5)
    cizgi.commitChanges()
    lejant_daralt(cizgi)
    lejant_daralt(alan)
    project = QgsProject.instance()
    hucre = pf.paftalar(pf.pafta_alani(project), 5000, "A3", yatay=False)[0]

    def satirlar(duzen):
        model = pf.lejant_ogesi(duzen).model()
        return [str(n.data(0)) for nl in model.rootGroup().findLayers() for n in model.layerLegendNodes(nl)]
    for kenar in (False, True):
        duzen = pf.pafta_duzeni(project, hucre, 5000, "A3", yatay=False, kenar_aks=kenar)
        harita = pf.harita_ogesi(duzen)
        s = satirlar(duzen)
        gorunur = "ADA KENARI" in s and "YOL ORTA AKSI" in s
        _ok(f"kenar_aks={kenar}: ada kenarı ve yol aksı {'basılır' if kenar else 'basılmaz, lejantta yok'}; "
            "yol genişlik sembolü lejantta", gorunur == kenar and "YOL GENİŞLİK SEMBOLÜ" in s
            and (cizgi.id() in harita.layerStyleOverrides()) != kenar, str(s))
    _ok("plan stilinde kapalı kural yok", all(r.active() for r in cizgi.renderer().rootRule().descendants()))

    piksel = Qgis.RenderUnit.Pixels
    kalan = []
    for sinif in ("alan", "cizgi", "nokta"):
        for hedef in _hedefler(tam_renderer(sinif, 5000)):
            yigin = [hedef.symbol()]
            while yigin:
                sym = yigin.pop()
                for i in range(sym.symbolLayerCount()):
                    k = sym.symbolLayer(i)
                    for ad in ("width", "strokeWidth", "offset", "customDashPattern"):
                        f = getattr(k, ad + "Unit", None)
                        if f is not None and f() == piksel:
                            kalan.append(f"{sinif}:{hedef.label()}:{k.layerType()}.{ad}")
                    if k.subSymbol() is not None:
                        yigin.append(k.subSymbol())
    _ok("tam stilde piksel birimli kalınlık, ofset ya da desen yok (çıktı her biçimde aynı ölçüde)", not kalan,
        ", ".join(kalan[:5]))
    sayim = {"RasterFill": 0, "SVGFill": 0}
    for hedef in _hedefler(tam_renderer("alan", 5000)):
        yigin = [hedef.symbol()]
        while yigin:
            sym = yigin.pop()
            for i in range(sym.symbolLayerCount()):
                k = sym.symbolLayer(i)
                if k.layerType() in sayim:
                    sayim[k.layerType()] += 1
                if k.subSymbol() is not None:
                    yigin.append(k.subSymbol())
    _ok("e-Plan PNG taramaları vektör SVG dolgusu (yalnız vektörü kötü çıkan 1 karo PNG kalır)",
        sayim["SVGFill"] >= 150 and sayim["RasterFill"] <= 2, str(sayim))


def test_cizim_sirasi(tmpdir):
    """Statüler adaların üstünde çizilir (kentsel sit sınırı paftada adaların altında kalmasın): birleşik alan
    stilinde kademe çizim sırası, hızlı çizimde de; resmî şemada noktalar, çizgiler, alanlar ve alanlarda statüler
    üstte; eski sıralı ağaç açılışta düzelir, katman kaybolmaz."""
    from qgis.core import QgsExpression, QgsExpressionContext, QgsFeature, QgsFields, QgsField, QgsVectorLayer
    from qgis.PyQt.QtCore import QVariant
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core import nip_workspace as nw

    print("Çizim sırası: statüler üstte")
    r = nb.tam_renderer("alan", 5000)
    maddeler = r.orderBy().list()
    ifade = maddeler[0].expression().expression() if r.orderByEnabled() and maddeler else ""
    alanlar = QgsFields()
    alanlar.append(QgsField(nb.TUR, QVariant.String))

    def kademe(tur):
        f = QgsFeature(alanlar)
        f.setAttribute(0, tur)
        ctx = QgsExpressionContext()
        ctx.setFeature(f)
        return QgsExpression(ifade).evaluate(ctx)
    _ok("tam alan stilinde çizim sırası açık; sit alanı ve plan onama sınırı en üstte (2), afet tehlikeli alan "
        "adaların üstünde (1), konut ve fonksiyonsuz ada altta (0)", bool(ifade) and kademe("SitAlanlari") == 2
        and kademe("PlanSiniri") == 2 and kademe("AfetTehlikeliAlanlar") == 1 and kademe("GelismeKonut") == 0
        and kademe(None) == 0, f"{kademe('SitAlanlari')} {kademe('PlanSiniri')} {kademe('AfetTehlikeliAlanlar')} "
        f"{kademe('GelismeKonut')}")
    _ok("sıra zaten kuruluysa yeniden kurulmaz", not nb.statuleri_uste_al(r))
    eski = r.clone()
    eski.setOrderByEnabled(False)
    _ok("1.31 öncesi stile (sırasız) açılışta kurulur", nb.statuleri_uste_al(eski) and eski.orderByEnabled())

    from pln3113_nip.core.hizli_cizim import sade_renderer
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara
    alan, _cizgi, _ = _izgara(tmpdir, "sira", 2)
    sade = sade_renderer(alan)
    _ok("hızlı çizimin sade alan stilinde de aynı sıra", sade is not None and sade.orderByEnabled()
        and sade.orderBy().list()[0].expression().expression() == ifade)

    project = QgsProject.instance()
    project.clear()
    kok = project.layerTreeRoot()
    base = kok.insertGroup(0, nw.GROUP_NAME)
    katmanlar = {}
    for grup_adi, turler in (("Alanlar (Poligonlar)", ("GelismeKonut", "SitAlanlari", "AfetTehlikeliAlanlar")),
                             ("Çizgiler (Ulaşım, Hatlar ve Sınırlar)", ("Yolorta",)),
                             ("Noktalar (Özel Tesis ve Donatılar)", ("Trafo",)), ("Tablolar", ())):
        g = base.addGroup(grup_adi)
        for tur in turler:
            lyr = QgsVectorLayer("Polygon?crs=EPSG:5253", tur, "memory")
            lyr.setCustomProperty(nw.MPYY_TYPE_PROPERTY, tur)
            project.addMapLayer(lyr, False)
            g.addLayer(lyr)
            katmanlar[tur] = lyr.id()
    _ok("eski sıralı resmî ağaç düzeltilir", nw.resmi_katman_sirasini_duzelt(project))
    gruplar = [d.name() for d in base.children()]
    alan_sirasi = [d.layer().customProperty(nw.MPYY_TYPE_PROPERTY) for d in base.findGroup("Alanlar (Poligonlar)").children()]
    _ok("resmî şemada noktalar, çizgiler, alanlar; alanlarda sit (sınır) en üstte, afet sonra, konut altta; "
        "katman kaybolmaz", gruplar == list(nw.RESMI_GRUP_SIRASI) and alan_sirasi == ["SitAlanlari",
                                                                                      "AfetTehlikeliAlanlar",
                                                                                      "GelismeKonut"]
        and all(project.mapLayer(k) is not None for k in katmanlar.values()), f"{gruplar} {alan_sirasi}")
    _ok("sıra doğruysa dokunulmaz", not nw.resmi_katman_sirasini_duzelt(project))
    project.clear()


def run_all(tmpdir):
    test_pafta(tmpdir)
    test_ozel_boy_anahtar_elle(tmpdir)
    test_kavsak_adasi_lejanti(tmpdir)
    test_kenar_aks_ve_birimler(tmpdir)
    test_cizim_sirasi(tmpdir)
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
