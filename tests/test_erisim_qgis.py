# -*- coding: utf-8 -*-
"""QGIS değer testleri: donatı erişim denetimi (core/erisim.py).

El hesabı planı (birleşik şema, koordinatlar X0, Y0'a göre, adalar 100 x 100 m):
- S1: y = 0, x 0..1200 (ikinci derece); x = 600'de güneye çıkmaz yol (T kavşak, düğümlenmeli).
- S2: y = 500, x 0..250 (ikinci derece); S1'e yalnız x = 250'deki otoyolla bağlı.
- K1 konut x 0..100, y 10..110 (200 kişi/ha); K2 konut x 700..800 (300 kişi/ha);
  K3 konut x 50..150, y 510..610 (100 kişi/ha, yalnız S2'ye cephe: otoyol yürünmediği için bağlantısız).
- P park x 300..400; E eğitim alanı x 1100..1200 (ikisi de y 10..110).
Konut adası tek ön cephe servis noktası alır (core/on_cephe.py, Ağ sayfası "7. Ön cephe" ile aynı işlev): yola en
yakın dış kenarın orta noktası, aksa 10 m (x = ada ortası). Donatı adası (P, E) ise yola bakan bütün cephesinden
başlar: ön cephe noktası artı sınır boyunca 20 m aralıklı girişler (yola 100 m içinde); ağ mesafesi girişlerin en
yakınıyla ölçülür. Tek ön cephe noktasıyla değerler 320 / 420 / 420 / 1120 m idi.
- K1 -> P = 10 + 250 + 10 = 270 m (P'nin x = 300 girişi), K2 -> P = 10 + 350 + 10 = 370 m (x = 400 girişi), K2 -> E = 370 m
  (E'nin x = 1100 girişi), K1 -> E = 10 + 1050 + 10 = 1070 m.
- Brüt yapı alanı: konut 30.000 m² + yerel donatı 20.000 m² (yol platformu yok) -> çarpan 5/3;
  nüfus K1 333,3, K2 500, K3 166,7, toplam 1.000 (Ek-2 1. grup: yeşil 10, eğitim 6,5 m²/kişi).
- Park 800 m: K1 ve K2 erişir; R = 10.000 / 833,3 = 12 m²/kişi, endeks 1,2; ortalama 1,0; nüfus payı 5/6.
- Eğitim 500 m: yalnız K2; R = 10.000 / 500 = 20, endeks 20 / 6,5; ortalama 0,5 x 20 / 6,5; nüfus payı 0,5.
- Otoyol yürünebilseydi K3 -> P = 10 + 150 + 390 + 50 + 20 = 620 m (< 800) olurdu: K3'ün servis noktası (100, 510),
  S2'de x = 250'ye, otoyolda y = 110'a inilir; P'nin sol kenarı (x = 300) otoyola 50 m olduğundan y = 110 girişi
  otoyola oturur (tek ön cephe noktasında 770 m: S1'de x = 350'ye gidilirdi). Otoyol yürünmezken P'nin sol girişleri
  ağa bağlanmaz (indeks yalnız yürünebilir akslardır).

Ayrıca: KRS metrik değilse anlamlı hata; resmî şemada ve ağ kurulmuş ızgarada duman testi (< 2 s).

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_erisim_qgis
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
X0, Y0 = 500000.0, 4200000.0
ORTA = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)"
PARK = "PARK VE YEŞİL ALAN"
EGITIM = "EĞİTİM ALANI"
OTOYOL_FONK = "ERİŞME KONTROLLÜ KARAYOLU (OTOYOL)"


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _cizgi(pts):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in pts])


def _kare(x1, y1, x2, y2):
    return QgsGeometry.fromPolygonXY([[QgsPointXY(X0 + x, Y0 + y) for x, y in
                                       ((x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1))]])


def _yakin(a, b, tol):
    return a is not None and b is not None and abs(a - b) <= tol


def _el_plani(tmpdir, ad, crs="EPSG:5253"):
    """Birleşik şemada el hesabı planı. Dönüş: (alan, cizgi, {ad: fid})."""
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver

    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, f"{ad}.gpkg")
    create_nip_workspace(gpkg, crs=crs, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    ca = cizgi.fields()
    cizgi.startEditing()
    for pts, fonk, tip in (([(0, 0), (1200, 0)], "İKİNCİ DERECE YOL", "2DereceYol"),
                           ([(600, 0), (600, -200)], "İKİNCİ DERECE YOL", "2DereceYol"),
                           ([(0, 500), (250, 500)], "İKİNCİ DERECE YOL", "2DereceYol"),
                           ([(250, 0), (250, 500)], OTOYOL_FONK, "ErismeKontrolluKarayoluOtoyol")):
        cizgi.addFeature(QgsVectorLayerUtils.createFeature(
            cizgi, _cizgi(pts), {ca.indexOf("fonksiyon"): fonk, ca.indexOf("YolTip"): tip}))
    cizgi.commitChanges()
    kutular = (("K1", (0, 10, 100, 110)), ("K2", (700, 10, 800, 110)), ("K3", (50, 510, 150, 610)),
               ("P", (300, 10, 400, 110)), ("E", (1100, 10, 1200, 110)))
    alan.startEditing()
    for _ad, kutu in kutular:
        alan.addFeature(QgsVectorLayerUtils.createFeature(alan, _kare(*kutu), {}))
    alan.commitChanges()
    eslesme = {}
    for f in alan.getFeatures():
        merkez = f.geometry().centroid().asPoint()
        for ad_, kutu in kutular:
            if (abs(merkez.x() - X0 - (kutu[0] + kutu[2]) / 2) < 1
                    and abs(merkez.y() - Y0 - (kutu[1] + kutu[3]) / 2) < 1):
                eslesme[ad_] = f.id()
    for ad_, yog in (("K1", 200.0), ("K2", 300.0), ("K3", 100.0)):
        adalara_fonksiyon_ver(ORTA, project, hedefler=[(alan, [eslesme[ad_]])], ek_nitelik={"YogunlukDeger": yog})
    adalara_fonksiyon_ver(PARK, project, hedefler=[(alan, [eslesme["P"]])])
    adalara_fonksiyon_ver(EGITIM, project, hedefler=[(alan, [eslesme["E"]])])
    return alan, cizgi, eslesme


def test_el_hesabi(tmpdir):
    from pln3113_nip.core import erisim as er

    print("El hesabı planı (birleşik şema): ağ mesafesi, kapsama payı, 2SFCA")
    alan, cizgi, fid = _el_plani(tmpdir, "el")
    s = er.erisim_hesapla(mesafeler={"acik_yesil": 800.0, "egitim": 500.0}, nufus="ust")
    ada = {a.anahtar[1]: a for a in s.adalar}
    k1, k2, k3 = ada[fid["K1"]], ada[fid["K2"]], ada[fid["K3"]]
    park, egitim = s.kategori("acik_yesil"), s.kategori("egitim")

    _ok("üç konut adası, nüfus brüt yapı alanından (çarpan 5/3): 333,3 / 500 / 166,7, toplam 1.000",
        len(s.adalar) == 3 and _yakin(k1.nufus, 1000 / 3, 0.5) and _yakin(k2.nufus, 500, 0.5)
        and _yakin(k3.nufus, 500 / 3, 0.5) and _yakin(s.toplam_nufus, 1000, 1.0),
        f"{k1.nufus:.1f} {k2.nufus:.1f} {k3.nufus:.1f}")
    _ok("konut kapısı: ön cephe servis noktasından aksa 10 m (iç nokta değil), servis noktası ada kenarında",
        _yakin(k1.kapi_m, 10, 0.5) and _yakin(k3.kapi_m, 10, 0.5) and k1.on_cephe is not None
        and _yakin(k1.on_cephe.nokta[0], X0 + 50, 0.5) and _yakin(k1.on_cephe.nokta[1], Y0 + 10, 0.5),
        f"{k1.kapi_m:.2f} {k3.kapi_m:.2f} {k1.on_cephe.nokta}")
    _ok("ağ mesafesi ±1 m, donatının bütün cephe girişlerinden en yakını: K1->park 270, K2->park 370, K2->eğitim 370 "
        "(tek ön cephe noktasında 320 / 420 / 420)",
        _yakin(k1.mesafe["acik_yesil"], 270, 1) and _yakin(k2.mesafe["acik_yesil"], 370, 1)
        and _yakin(k2.mesafe["egitim"], 370, 1),
        f"{k1.mesafe['acik_yesil']} {k2.mesafe['acik_yesil']} {k2.mesafe['egitim']}")
    _ok("erişim mesafesi dışındaki donatı: K1->eğitim (1.070 m > 500 m) erişilemez, mesafe yok",
        not k1.erisir["egitim"] and k1.mesafe["egitim"] is None)
    _ok("otoyol yürünmez: K3 (yalnız otoyolla bağlı) parka 800 m içinde erişemez",
        not k3.erisir["acik_yesil"] and k3.mesafe["acik_yesil"] is None and fid["K3"] in
        [a[1] for a in park.erisilemeyen])
    _ok("kapsama payı: park nüfus 5/6, alan 2/3; eğitim nüfus 1/2, alan 1/3",
        _yakin(park.nufus_payi, 5 / 6, 1e-3) and _yakin(park.alan_payi, 2 / 3, 1e-3)
        and _yakin(egitim.nufus_payi, 0.5, 1e-3) and _yakin(egitim.alan_payi, 1 / 3, 1e-3),
        f"{park.nufus_payi:.4f} {park.alan_payi:.4f} {egitim.nufus_payi:.4f} {egitim.alan_payi:.4f}")
    _ok("2SFCA park: standart 10 m²/kişi, K1 = K2 = 1,2, K3 = 0, nüfus ağırlıklı ortalama 1,0",
        park.standart_m2_kisi == 10.0 and _yakin(k1.endeks["acik_yesil"], 1.2, 2e-3)
        and _yakin(k2.endeks["acik_yesil"], 1.2, 2e-3) and k3.endeks["acik_yesil"] == 0.0
        and _yakin(park.endeks_ortalama, 1.0, 2e-3),
        f"{k1.endeks['acik_yesil']:.4f} {park.endeks_ortalama:.4f}")
    _ok("2SFCA eğitim: K2 = 20 / 6,5, ortalama yarısı; en düşük 0, en yüksek K2",
        _yakin(k2.endeks["egitim"], 20 / 6.5, 5e-3) and _yakin(egitim.endeks_ortalama, 10 / 6.5, 5e-3)
        and egitim.endeks_en_dusuk == 0.0 and _yakin(egitim.endeks_en_yuksek, 20 / 6.5, 5e-3),
        f"{k2.endeks['egitim']:.4f} {egitim.endeks_ortalama:.4f}")
    _ok("donatısız kategoriler: tesis 0, pay 0, uyarı var",
        s.kategori("saglik").tesis_sayisi == 0 and s.kategori("saglik").nufus_payi == 0.0
        and any("Sağlık" in u for u in s.uyarilar))

    s2 = er.erisim_hesapla(mesafeler={"acik_yesil": 800.0, "egitim": 2000.0})
    k1b = next(a for a in s2.adalar if a.anahtar[1] == fid["K1"])
    k3b = next(a for a in s2.adalar if a.anahtar[1] == fid["K3"])
    _ok("uzun mesafede K1->eğitim 1.070 m ±1; bağlantısız K3 yine erişemez",
        _yakin(k1b.mesafe["egitim"], 1070, 1) and not k3b.erisir["egitim"], f"{k1b.mesafe['egitim']}")
    alt = er.erisim_hesapla(mesafeler={"acik_yesil": 800.0}, nufus="orta")
    _ok("nüfus kipi: YogunlukDeger girildiği için alt = üst, 'orta' aynı toplamı verir",
        _yakin(alt.toplam_nufus, s.toplam_nufus, 0.01))
    try:
        er.erisim_hesapla(nufus="hepsi")
        _ok("geçersiz nüfus kipi reddedilir", False)
    except ValueError:
        _ok("geçersiz nüfus kipi reddedilir", True)

    _ok("varsayılan hizmet alanı yöntemi ağ ızgarası (İrdeleme gibi), yol tamponu 35 m",
        s.hizmet_yontemi == 3 and s.tampon_m == 35.0 and er.hizmet_ayari_oku()[0] == 3, str(s.hizmet_yontemi))
    from pln3113_nip.core import irdeleme as ir
    katmanlar = er.erisim_katmanlari(s, s.krs)
    erisemeyen = katmanlar[0]
    adlar = [k.name() for k in katmanlar]
    esas = {"Açık-yeşil alan", "Eğitim tesisi"}
    _ok("katmanlar: erişemeyen adalar + park ve eğitim için üçer hizmet alanı katmanı (birleşik, donatı başına, "
        "MPYY etki çapı), İrdeleme ile aynı yapı; ad ön eki yok",
        len(katmanlar) == 7 and all(f"{e} · hizmet alanı (birleşik)" in adlar for e in esas)
        and all(f"{e} · hizmet alanı (donatı başına)" in adlar for e in esas)
        and all(f"{e} · MPYY etki çapı (çokgen)" in adlar for e in esas)
        and not any(ad.startswith(ir.ONEK) for ad in adlar), str(adlar))
    gizli = {k.name(): bool(k.customProperty(ir.GIZLI_OZELLIK)) for k in katmanlar}
    _ok("birleşik açık, donatı başına ve etki çapı gizli (İrdeleme gibi)",
        not any(v for ad, v in gizli.items() if "(birleşik)" in ad)
        and all(v for ad, v in gizli.items() if "(donatı başına)" in ad or "MPYY etki çapı" in ad), str(gizli))
    p_kutu = alan.getFeature(fid["P"]).geometry()
    park_birlesik = next(k for k in katmanlar if k.name().startswith("Açık-yeşil") and "(birleşik)" in k.name())
    birlesim = QgsGeometry.unaryUnion([f.geometry() for f in park_birlesik.getFeatures()])
    birlesim = QgsGeometry.unaryUnion([f.geometry() for f in park_birlesik.getFeatures()])
    kutu = birlesim.boundingBox()
    mesafeler = sorted(round(f["mesafe_m"]) for f in park_birlesik.getFeatures())
    _ok("park birleşik hizmet alanı (içbükey zarf): 800 m eşiğinin 1/3, 2/3 ve tamamı olmak üzere üç bant halkası; "
        "alan S1 aksı boyunca uzanır, S2'ye (y = 500) ve ötesine geçmez",
        mesafeler == [267, 533, 800] and not birlesim.isEmpty() and kutu.xMinimum() < X0 + 50
        and kutu.xMaximum() > X0 + 1000 and kutu.yMaximum() < Y0 + 400, f"{mesafeler} {kutu.toString()}")
    eksik = sorted(f["eksik_sayisi"] for f in erisemeyen.getFeatures())
    _ok("erişemeyen adalar katmanı: donatısız üç kategori herkeste eksik; K2 +0, K1 +eğitim, K3 +park +eğitim; stilli",
        erisemeyen.featureCount() == 3 and eksik == [3, 4, 5] and erisemeyen.renderer() is not None
        and park_birlesik.renderer() is not None, str(eksik))
    # Yöntem seçimi: yol tamponu verilince aynı yapı, farklı poligon (konut erişimi yöntemden bağımsız)
    s_tampon = er.erisim_hesapla(mesafeler={"acik_yesil": 800.0, "egitim": 500.0}, hizmet_yontemi=0, tampon_m=35.0)
    kt = next(k for k in er.erisim_katmanlari(s_tampon, s_tampon.krs)
              if k.name().startswith("Açık-yeşil") and "(birleşik)" in k.name())
    kt_alan = sum(f.geometry().area() for f in kt.getFeatures())
    ic_alan = sum(f.geometry().area() for f in park_birlesik.getFeatures())
    tampon_birlesim = QgsGeometry.unaryUnion([f.geometry() for f in kt.getFeatures()])
    _ok("yol tamponu yöntemi de üç katman kurar; birleşik alan K1'in kapısını ve parkı örter, S2'deki noktayı örtmez; "
        "poligon içbükey zarftan farklı, konut erişimi aynı",
        s_tampon.hizmet_yontemi == 0 and kt.featureCount() >= 2
        and tampon_birlesim.contains(QgsGeometry.fromPointXY(QgsPointXY(X0 + 50, Y0)))
        and tampon_birlesim.intersects(p_kutu)
        and not tampon_birlesim.contains(QgsGeometry.fromPointXY(QgsPointXY(X0 + 100, Y0 + 500)))
        and abs(kt_alan - ic_alan) > 1.0
        and _yakin(s_tampon.kategori("acik_yesil").nufus_payi, park.nufus_payi, 1e-9), f"{kt_alan:.0f} {ic_alan:.0f}")
    try:
        er.erisim_hesapla(hizmet_yontemi=5)
        _ok("geçersiz hizmet alanı yöntemi reddedilir", False)
    except ValueError:
        _ok("geçersiz hizmet alanı yöntemi reddedilir", True)
    satirlar = er.rapor_satirlari(s)
    _ok("rapor satırları: beş kategori, başlık sayısı kadar sütun, park satırı 83,3 %",
        len(satirlar) == 5 and all(len(r) == len(er.RAPOR_BASLIKLARI) for r in satirlar)
        and next(r for r in satirlar if r[0].startswith("Açık"))[4] == 83.3, str(satirlar[2]))
    _ok("rapor: mesafe dayanağı sütunu (sosyal-kültürel varsayım, ötekiler MPYY md. 12); kademesiz eğitim uyarısı mesafeyi söyler",
        next(r for r in satirlar if r[0].startswith("Sosyal"))[-1].startswith("Varsayım: mevzuatta mesafe yok")
        and next(r for r in satirlar if r[0].startswith("Eğitim"))[-1] == "MPYY md. 12"
        and any("eğitim adasının alt türü" in u and "ilkokul kademesiyle 500 m" in u for u in s.uyarilar),
        str([u for u in s.uyarilar if "eğitim" in u]))
    _ok("küçük plan < 2 s", s.sure_s < 2.0, f"{s.sure_s:.3f} s, {s.dugum} düğüm {s.kenar} kenar")

    # Otoyol yürünebilir (ikinci derece) olsaydı K3 parka 620 m'de erişirdi: dışlamanın etkisi.
    cizgi.startEditing()
    for f in cizgi.getFeatures():
        if f["YolTip"] == "ErismeKontrolluKarayoluOtoyol":
            cizgi.changeAttributeValue(f.id(), cizgi.fields().indexOf("YolTip"), "2DereceYol")
            cizgi.changeAttributeValue(f.id(), cizgi.fields().indexOf("fonksiyon"), "İKİNCİ DERECE YOL")
    cizgi.commitChanges()
    s3 = er.erisim_hesapla(mesafeler={"acik_yesil": 800.0})
    k3c = next(a for a in s3.adalar if a.anahtar[1] == fid["K3"])
    _ok("karşı sınama: aynı aks ikinci derece yol olunca K3 -> park 620 m ±1 (park girişi otoyola oturur), erişir",
        _yakin(k3c.mesafe["acik_yesil"], 620, 1) and k3c.erisir["acik_yesil"], f"{k3c.mesafe['acik_yesil']}")


def test_ayarlar():
    from qgis.core import QgsSettings
    from pln3113_nip.core import erisim as er

    print("Erişim mesafeleri: varsayılanlar, kaynaklar ve QgsSettings")
    v = er.varsayilan_mesafeler()
    _ok("varsayılanlar MPYY md. 12: ilkokul/ASM/çocuk bahçesi 500, ortaokul 1.000, lise 2.500, cami 400/250",
        v["egitim"] == 500 and v["saglik"] == 500 and v["acik_yesil"] == 500 and v["egitim_ortaokul"] == 1000
        and v["egitim_lise"] == 2500 and v["ibadet"] == 400 and v["ibadet_kucuk"] == 250)
    _ok("her mesafenin kaynağı yazılı; mevzuatta olmayan (sosyal-kültürel) 'öneri' işaretli",
        all(k and len(k) > 20 for _d, k, _o in er.MESAFELER.values())
        and er.MESAFELER["sosyal_kulturel"][2] and "ÖNERİ" in er.MESAFELER["sosyal_kulturel"][1]
        and not any(o for a, (_d, _k, o) in er.MESAFELER.items() if a != "sosyal_kulturel"))
    _ok("alt türe göre mesafe anahtarı", er.tesis_mesafe_anahtari("EGITIM", "Ortaokul") == "egitim_ortaokul"
        and er.tesis_mesafe_anahtari("EGITIM", "Gündüzlü lise") == "egitim_lise"
        and er.tesis_mesafe_anahtari("EGITIM", "Alt türü belirtilmemiş") == "egitim"
        and er.tesis_mesafe_anahtari("IBADET", "Küçük ibadet yeri") == "ibadet_kucuk")
    ayar = QgsSettings()
    eski = ayar.value(f"{er.AYAR_KOKU}/saglik", None)
    try:
        er.mesafeleri_yaz({"saglik": 750.0})
        okunan = er.mesafeleri_oku()
        ayar.setValue(f"{er.AYAR_KOKU}/saglik", "bozuk")
        bozuk = er.mesafeleri_oku()
        _ok("QgsSettings pln3113_nip/erisim/saglik okunur; geçersiz değer varsayılana döner",
            okunan["saglik"] == 750.0 and bozuk["saglik"] == 500.0)
    finally:
        if eski is None:
            ayar.remove(f"{er.AYAR_KOKU}/saglik")
        else:
            ayar.setValue(f"{er.AYAR_KOKU}/saglik", eski)


def test_hizmet_ayari_ve_pencere(tmpdir):
    from qgis.core import QgsSettings
    from pln3113_nip.core import erisim as er
    from pln3113_nip.maptools.erisim_penceresi import ErisimPenceresi

    print("Hizmet alanı yöntemi: QgsSettings, pencere varsayılanı içbükey zarf")
    ayar = QgsSettings()
    eski = (ayar.value(er.HIZMET_YONTEMI_ANAHTARI, None), ayar.value(er.HIZMET_TAMPONU_ANAHTARI, None),
            ayar.value(er.YOLDAN_TASMA_ANAHTARI, None))
    pencere = None
    try:
        ayar.remove(er.HIZMET_YONTEMI_ANAHTARI)
        ayar.remove(er.HIZMET_TAMPONU_ANAHTARI)
        ayar.remove(er.YOLDAN_TASMA_ANAHTARI)
        _ok("ayar yokken yöntem 3 (ağ ızgarası), tampon 35 m, yoldan taşma 50 m",
            er.hizmet_ayari_oku() == (3, 35.0) and er.yoldan_tasma_oku() == 50.0)
        ayar.setValue(er.YOLDAN_TASMA_ANAHTARI, 1000)
        _ok("aralık dışı yoldan taşma (1000 m) varsayılana döner", er.yoldan_tasma_oku() == 50.0)
        ayar.remove(er.YOLDAN_TASMA_ANAHTARI)
        ayar.setValue(er.HIZMET_YONTEMI_ANAHTARI, "bozuk")
        _ok("bozuk değer varsayılana döner", er.hizmet_ayari_oku()[0] == 3)
        ayar.setValue(er.HIZMET_YONTEMI_ANAHTARI, 7)
        _ok("aralık dışı yöntem (7) varsayılana döner", er.hizmet_ayari_oku()[0] == 3)
        ayar.remove(er.HIZMET_YONTEMI_ANAHTARI)
        _el_plani(tmpdir, "pencere")
        pencere = ErisimPenceresi()
        yontemler = [pencere.cmb_yontem.itemData(i) for i in range(pencere.cmb_yontem.count())]
        adlar = [pencere.cmb_yontem.itemText(i) for i in range(pencere.cmb_yontem.count())]
        _ok("pencere: dört yöntem (yol tamponu, içbükey, dışbükey zarf, ağ ızgarası), varsayılan ağ ızgarası; tampon "
            "yalnız yol tamponunda açık",
            yontemler == [0, 1, 2, 3]
            and adlar == ["Yol tamponu", "İçbükey zarf", "Dışbükey zarf", "Ağ ızgarası (Valhalla)"]
            and pencere.cmb_yontem.currentData() == 3 and not pencere.spn_tampon.isEnabled(), str(adlar))
        pencere.cmb_yontem.setCurrentIndex(pencere.cmb_yontem.findData(0))
        _ok("yol tamponu seçilince tampon kutusu açılır", pencere.spn_tampon.isEnabled())
        pencere.spn_tampon.setValue(60.0)
        _ok("yoldan taşma kutusu: varsayılan 50 m; yalnız ağ ızgarasında açık", pencere.spn_tasma.value() == 50.0
            and not pencere.spn_tasma.isEnabled())
        pencere.cmb_yontem.setCurrentIndex(pencere.cmb_yontem.findData(3))
        _ok("ağ ızgarası seçilince yoldan taşma kutusu açılır", pencere.spn_tasma.isEnabled())
        pencere.spn_tasma.setValue(30.0)
        pencere.cmb_yontem.setCurrentIndex(pencere.cmb_yontem.findData(2))
        pencere.hesapla()
        sonuc = pencere.sonuc
        _ok("hesaplayınca seçim kaydedilir (2, 60 m) ve hesaba geçer",
            er.hizmet_ayari_oku() == (2, 60.0) and sonuc is not None and sonuc.hizmet_yontemi == 2
            and sonuc.tampon_m == 60.0, str(er.hizmet_ayari_oku()))
        _ok("yoldan taşma (30 m) kaydedilir ve hesaba geçer",
            er.yoldan_tasma_oku() == 30.0 and sonuc.yoldan_tasma_m == 30.0)
        grup = QgsProject.instance().layerTreeRoot().findGroup(er.GRUP_ADI)
        dugumler = grup.findLayers() if grup is not None else []
        gorunur = {d.layer().name(): d.isVisible() for d in dugumler}
        _ok("projede 'Donatı erişimi' grubu: erişemeyen adalar + park/eğitim için üçer katman; yalnız birleşik açık",
            len(dugumler) == 7 and gorunur.get("Açık-yeşil alan · hizmet alanı (birleşik)") is True
            and gorunur.get("Açık-yeşil alan · hizmet alanı (donatı başına)") is False
            and gorunur.get("Açık-yeşil alan · MPYY etki çapı (çokgen)") is False, str(gorunur))
        yeni = ErisimPenceresi()
        _ok("pencere yeniden açılınca son seçimi hatırlar",
            yeni.cmb_yontem.currentData() == 2 and yeni.spn_tampon.value() == 60.0 and yeni.spn_tasma.value() == 30.0)
        yeni.close()
        yeni.deleteLater()
    finally:
        for anahtar, deger in zip((er.HIZMET_YONTEMI_ANAHTARI, er.HIZMET_TAMPONU_ANAHTARI, er.YOLDAN_TASMA_ANAHTARI), eski):
            if deger is None:
                ayar.remove(anahtar)
            else:
                ayar.setValue(anahtar, deger)
        if pencere is not None:
            pencere.close()
            pencere.deleteLater()
        QgsProject.instance().clear()


def test_metrik_degil(tmpdir):
    from pln3113_nip.core import erisim as er

    print("KRS metrik değil: anlamlı hata")
    project = QgsProject.instance()
    project.clear()
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    gpkg = os.path.join(tmpdir, "cografi.gpkg")
    create_nip_workspace(gpkg, crs="EPSG:4326", schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    cizgi = nb.birlesik_katman("cizgi", project)
    cizgi.startEditing()
    cizgi.addFeature(QgsVectorLayerUtils.createFeature(
        cizgi, QgsGeometry.fromPolylineXY([QgsPointXY(29.0, 41.0), QgsPointXY(29.01, 41.0)]),
        {cizgi.fields().indexOf("fonksiyon"): "İKİNCİ DERECE YOL"}))
    cizgi.commitChanges()
    try:
        er.erisim_hesapla()
        _ok("coğrafi KRS'de ErisimHatasi", False, "hata yok")
    except er.ErisimHatasi as e:
        _ok("coğrafi KRS'de ErisimHatasi, iletide KRS ve 'metre'", "EPSG:4326" in str(e) and "metre" in str(e), str(e))
    project.clear()
    try:
        er.erisim_hesapla()
        _ok("planı olmayan projede ErisimHatasi", False)
    except er.ErisimHatasi as e:
        _ok("planı olmayan projede ErisimHatasi", "ada katmanı" in str(e), str(e))


def test_izgara_birlesik(tmpdir):
    from pln3113_nip.core import erisim as er
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara

    print("Duman (birleşik, ağ kurulmuş 5 x 5 ızgara): komşu adalar, süre")
    alan, _cizgi, _ = _izgara(tmpdir, "erisim_izgara", 5)
    adalar = sorted((f for f in alan.getFeatures() if not f["mpyy_tur"]), key=lambda f: f.id())
    adalara_fonksiyon_ver(ORTA, hedefler=[(alan, [f.id() for f in adalar[:-1]])])
    adalara_fonksiyon_ver(PARK, hedefler=[(alan, [adalar[-1].id()])])
    s = er.erisim_hesapla()
    park = s.kategori("acik_yesil")
    _ok("15 konut adası; park erişimi bir kısmına; endeks pozitif; erişim hesabı < 2 s (bilanço hariç)",
        len(s.adalar) == 15 and 0 < park.nufus_payi <= 1 and park.endeks_ortalama > 0
        and s.sure_s - s.bilanco_s < 2.0,
        f"pay {park.nufus_payi:.2f} endeks {park.endeks_ortalama:.2f} erişim {s.sure_s - s.bilanco_s:.3f} s, "
        f"bilanço {s.bilanco_s:.3f} s")


def test_resmi(tmpdir):
    from pln3113_nip.core import erisim as er
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver, imar_adalari_katmani
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle

    print("Duman (resmî şema): 3 x 3 ızgara, konut, park, eğitim")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "resmi_erisim.gpkg")
    create_nip_workspace(gpkg)
    load_nip_layers(gpkg, project=project)
    yo = find_mpyy_layer("Yolorta", project)
    alanlar = yo.fields()
    yo.startEditing()
    for i in range(3):
        c = 50 + i * 150
        for pts in ([(-50, c), (400, c)], [(c, -50), (c, 400)]):
            yo.addFeature(QgsVectorLayerUtils.createFeature(yo, _cizgi(pts), {alanlar.indexOf("YolTip"): "2DereceYol"}))
    yo.commitChanges()
    yol_agini_guncelle()
    ara = imar_adalari_katmani(project, olustur=False)
    adalar = sorted(ara.getFeatures(), key=lambda f: f.geometry().centroid().asPoint().x() * 1e-3
                    + f.geometry().centroid().asPoint().y())
    k = [f.id() for f in adalar]
    adalara_fonksiyon_ver(ORTA, project, hedefler=[(ara, [k[0], k[1]])], ek_nitelik={"YogunlukDeger": 200.0})
    adalara_fonksiyon_ver(PARK, project, hedefler=[(ara, [k[2]])])
    adalara_fonksiyon_ver(EGITIM, project, hedefler=[(ara, [k[3]])])
    s = er.erisim_hesapla()
    park, egitim = s.kategori("acik_yesil"), s.kategori("egitim")
    _ok("resmî şema: iki konut adası (GelismeKonut tablosu), park ve eğitim birer tesis, ikisi de 500 m içinde",
        len(s.adalar) == 2 and park.tesis_sayisi == 1 and egitim.tesis_sayisi == 1
        and park.nufus_payi == 1.0 and egitim.nufus_payi == 1.0 and s.toplam_nufus > 0,
        f"{len(s.adalar)} {park.tesis_sayisi} {egitim.tesis_sayisi} {park.nufus_payi} {egitim.nufus_payi}")
    katmanlar = er.erisim_katmanlari(s, s.krs, kategori="acik_yesil")
    _ok("resmî şema: katmanlar oluşur (tek kategori süzgeci): erişemeyen adalar boş + park için üç hizmet katmanı",
        len(katmanlar) == 4 and katmanlar[0].featureCount() == 0 and katmanlar[1].featureCount() >= 1
        and all(k.name().startswith("Açık-yeşil") for k in katmanlar[1:]), str([k.name() for k in katmanlar]))
    project.clear()


def run_all(tmpdir):
    # Kullanıcının kalıcı hizmet alanı ayarı (önceki oturumlardan) varsayılan sınamalarını bozmasın
    from qgis.core import QgsSettings

    from pln3113_nip.core import erisim as er
    ayar = QgsSettings()
    eski = (ayar.value(er.HIZMET_YONTEMI_ANAHTARI, None), ayar.value(er.HIZMET_TAMPONU_ANAHTARI, None))
    ayar.remove(er.HIZMET_YONTEMI_ANAHTARI)
    ayar.remove(er.HIZMET_TAMPONU_ANAHTARI)
    try:
        _tum(tmpdir)
    finally:
        for anahtar, deger in zip((er.HIZMET_YONTEMI_ANAHTARI, er.HIZMET_TAMPONU_ANAHTARI), eski):
            if deger is None:
                ayar.remove(anahtar)
            else:
                ayar.setValue(anahtar, deger)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def _tum(tmpdir):
    test_el_hesabi(tmpdir)
    test_ayarlar()
    test_hizmet_ayari_ve_pencere(tmpdir)
    test_metrik_degil(tmpdir)
    test_izgara_birlesik(tmpdir)
    test_resmi(tmpdir)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-erisim-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-erisim-")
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
