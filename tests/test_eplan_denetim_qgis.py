# -*- coding: utf-8 -*-
"""QGIS değer testleri: e-Plan uygunluk ön denetimi (core/eplan_denetim.py).

- Bütün adalarına fonksiyon verilmiş temiz plan hazırdır; fonksiyonsuz adalar sayısıyla uyarılır.
- Kod listesinde olmayan değer, kendini kesen poligon ve arazi kullanımı çakışması hatadır.
- Tek parçalı tabloya (BoruHatti: LineString) gidecek çok parçalı çizgi bildirilir.
- XSD dışı alanlar (Yolorta enkesiti) bilgi uyarısıdır; KRS denetimi yalnız uyarır ya da
  coğrafi KRS'yi hata sayar.
- Resmî şemada ara katmanda bekleyen fonksiyonsuz adalar uyarılır.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_eplan_denetim_qgis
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

from qgis.core import QgsApplication, QgsFeature, QgsGeometry, QgsPointXY, QgsProject  # noqa: E402

_RESULTS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _turler(sonuc, seviye=None):
    return [b for b in sonuc["bulgular"] if seviye is None or b["seviye"] == seviye]


def _hatalar(sonuc):
    return [(b["tur"], b["katman"], b["fid"], b["aciklama"]) for b in _turler(sonuc, "hata")]


def _poligon(pts):
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0
    return QgsGeometry.fromPolygonXY([[QgsPointXY(X0 + x, Y0 + y) for x, y in pts]])


def _ekle(lyr, geom, degerler):
    """Varsayılan değer ifadelerini atlayarak doğrudan veri sağlayıcıya nesne ekler; fid döner."""
    f = QgsFeature(lyr.dataProvider().fields())
    f.setGeometry(geom)
    for ad, v in degerler.items():
        f.setAttribute(ad, v)
    ok, eklenen = lyr.dataProvider().addFeatures([f])
    assert ok, lyr.dataProvider().lastError()
    return eklenen[0].id()


def _sinir_ekle(project=None):
    """Plan onama sınırı: adaların ve yol platformunun birleşimi (boşluk bırakmaz); zorunlu Pin ve PlanAdi dolu.
    Birleşik şemada alan katmanına, resmî şemada PlanSiniri tablosuna yazılır."""
    from qgis.core import QgsWkbTypes
    from pln3113_nip.core.nip_birlesik import birlesik_katman
    from pln3113_nip.core.nip_workspace import find_mpyy_layer
    from pln3113_nip.maptools.mpyy_road_tool import imar_adalari_katmani
    project = project or QgsProject.instance()
    alan = birlesik_katman("alan", project)
    nitelik = {"Pin": 1001.0, "PlanAdi": "Prova planı"}
    if alan is not None:
        geom = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures()]).removeInteriorRings()
        return _ekle(alan, geom, {"mpyy_tur": "PlanSiniri", "fonksiyon": "PLAN ONAMA SINIRI", **nitelik})
    parcalar = [f.geometry() for k in (find_mpyy_layer("DigerYolNesneleri", project),
                                       imar_adalari_katmani(project, olustur=False)) if k is not None
                for f in k.getFeatures()]
    geom = QgsGeometry.unaryUnion(parcalar).removeInteriorRings()
    lyr = find_mpyy_layer("PlanSiniri", project)
    if lyr.geometryType() == QgsWkbTypes.GeometryType.LineGeometry:
        geom = QgsGeometry(geom.constGet().boundary())
    return _ekle(lyr, geom, {k: v for k, v in nitelik.items() if lyr.fields().indexOf(k) >= 0})


def _temiz_plan(tmpdir, ad):
    """3 x 3 ızgara yol ağı, bütün adalar AĞAÇLANDIRILACAK ALAN (AcikYesilAlan)."""
    from pln3113_nip.maptools.mpyy_road_tool import ada_fonksiyonlari, adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara, json_kos

    alan, cizgi, _ = _izgara(tmpdir, ad, 3)
    satir = next(s for s in ada_fonksiyonlari() if s["mpyy_tur"] == "AcikYesilAlan" and json_kos(s))
    alan.selectByIds([f.id() for f in alan.getFeatures() if not f["mpyy_tur"]])
    adalara_fonksiyon_ver(satir["fonksiyon"])
    alan.removeSelection()
    _sinir_ekle()
    return alan, cizgi, satir


def test_birlesik(tmpdir):
    from pln3113_nip.core.eplan_denetim import eplan_on_denetim, rapor_metni
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara, _line

    print("Birleşik şema: fonksiyonsuz adalar")
    alan, cizgi, _ = _izgara(tmpdir, "fonksiyonsuz", 3)
    s = eplan_on_denetim()
    _ok("plan onama sınırı olmayan plan hazır değildir (tek hata, açıklamalı)",
        not s["hazir"] and [h[0] for h in _hatalar(s)] == ["plan sınırı yok"],
        str(_hatalar(s)))
    _sinir_ekle()
    s = eplan_on_denetim()
    ada = [b for b in s["bulgular"] if b["tur"] == "fonksiyonsuz ada"]
    _ok("4 fonksiyonsuz ada tek uyarıda sayısıyla bildirilir", len(ada) == 1 and ada[0]["seviye"] == "uyari"
        and "4 nesne" in ada[0]["aciklama"], str(ada))
    _ok("fonksiyonsuz adalar hata değildir: plan yine hazır", s["hazir"], str(_hatalar(s)))

    print("Birleşik şema: temiz plan")
    alan, cizgi, satir = _temiz_plan(tmpdir, "temiz")
    s = eplan_on_denetim()
    _ok("bütün adaları fonksiyonlu temiz plan hazır (hata yok)", s["hazir"] and not _hatalar(s), str(_hatalar(s)))
    _ok("fonksiyonsuz ada uyarısı kalmadı", "fonksiyonsuz ada" not in s["ozet"], str(s["ozet"]))
    ek = [b for b in s["bulgular"] if b["tur"] == "XSD dışı alan"]
    _ok("Yolorta enkesit alanları tek XSD dışı alan uyarısında toplanır, e-Plan'a gitmez",
        ek and all(b["seviye"] == "uyari" for b in ek)
        and sum("SeritGenisligi" in b["aciklama"] for b in ek) == 1
        and any("Yol enkesiti alanları" in b["aciklama"] and "KoseYaricapi" in b["aciklama"] for b in ek),
        str([b["aciklama"][:60] for b in ek]))
    _ok("varsayılan KRS (EPSG:5253) için KRS bulgusu yok", "KRS" not in s["ozet"], str(s["ozet"]))
    s_dosya = eplan_on_denetim(gpkg=alan.source().split("|")[0])
    _ok("gpkg yolu verilince kayıtlı dosyadan aynı sonuç", s_dosya["hazir"] and s_dosya["ozet"] == s["ozet"],
        f"{s_dosya['ozet']} / {s['ozet']}")

    print("Kod listesi")
    hedef = next(f for f in alan.getFeatures() if f["mpyy_tur"] == "AcikYesilAlan")
    yesil_tip = alan.fields().indexOf("YesilTip")

    def yaz(deger):
        # Katman düzenlemesinde fonksiyonun belirlediği kod varsayılan değer ifadesiyle geri yazılır;
        # değer, dışarıdan gelmiş (içe aktarılmış ya da başka araçla düzenlenmiş) gibi sağlayıcıya yazılır.
        alan.dataProvider().changeAttributeValues({hedef.id(): {yesil_tip: deger}})

    yaz("YanlisKod")
    s = eplan_on_denetim()
    kod = [b for b in s["bulgular"] if b["tur"] == "kod listesi"]
    _ok("kod listesinde olmayan 'YanlisKod' hata, alan adı ve nesne bildirilir; plan hazır değil",
        not s["hazir"] and len(kod) == 1 and kod[0]["seviye"] == "hata" and "YesilTip" in kod[0]["aciklama"]
        and "YanlisKod" in kod[0]["aciklama"] and kod[0]["fid"] == hedef.id(), str(kod))
    metin = rapor_metni(s)
    _ok("rapor metni hazır değil der, türe göre sayıları ve bulguyu içerir",
        "hazır değil" in metin and "kod listesi: 1 (hata)" in metin
        and f"XSD dışı alan: {s['ozet']['XSD dışı alan']}" in metin and "YanlisKod" in metin
        and f"{sum(1 for b in s['bulgular'] if b['seviye'] == 'hata')} hata" in metin, metin)
    yaz("AgaclandirilacakAlan")
    _ok("geçerli koda dönünce plan yine hazır", eplan_on_denetim()["hazir"])

    print("Zorunlu alan")
    yaz(None)
    s = eplan_on_denetim()
    eksik = [b for b in s["bulgular"] if b["tur"] == "eksik öznitelik"]
    _ok("zorunlu kod alanı boş: eksik öznitelik hatası (tek bulgu, topoloji denetimiyle yinelenmez)",
        not s["hazir"] and len(eksik) == 1 and "YesilTip" in eksik[0]["aciklama"], str(eksik))
    yaz("AgaclandirilacakAlan")
    _ok("kod geri yazılınca plan yine hazır", eplan_on_denetim()["hazir"])

    print("Geometri ve çakışma")
    yesil = {"fonksiyon": satir["fonksiyon"], "mpyy_tur": "AcikYesilAlan", "YesilTip": "AgaclandirilacakAlan"}
    papyon = _ekle(alan, _poligon([(800, 0), (900, 100), (900, 0), (800, 100), (800, 0)]), yesil)
    s = eplan_on_denetim()
    geo = [b for b in s["bulgular"] if b["tur"] == "geçersiz geometri"]
    _ok("kendini kesen poligon: geçersiz geometri hatası", not s["hazir"] and geo
        and all(b["seviye"] == "hata" for b in geo) and any(b["fid"] == papyon for b in geo), str(geo))
    alan.dataProvider().deleteFeatures([papyon])

    from pln3113_nip.core.nip_workspace import get_nip_schema
    yogunluk = get_nip_schema()["codelists"]["GelismeKonutAlaniYogunlukTip"][0]
    konut = {"fonksiyon": "GELİŞME KONUT", "mpyy_tur": "GelismeKonut",
             "GelismeKonutAlaniYogunluk": yogunluk, "YogunlukDeger": 200}
    a = _ekle(alan, _poligon([(800, 0), (900, 0), (900, 100), (800, 100), (800, 0)]), yesil)
    b = _ekle(alan, _poligon([(850, 50), (950, 50), (950, 150), (850, 150), (850, 50)]), konut)
    s = eplan_on_denetim()
    cak = [x for x in s["bulgular"] if x["tur"] in ("çakışma", "aynı katmanda çakışma")]
    _ok("iki arazi kullanımı 2500 m² çakışır: çakışma hatası", not s["hazir"] and len(cak) == 1
        and cak[0]["seviye"] == "hata" and cak[0]["fid"] in (a, b) and "2500" in cak[0]["aciklama"], str(cak))
    _ok("çakışan nesnelerin kod değerleri geçerli (kod listesi hatası yok)", "kod listesi" not in s["ozet"],
        str(s["ozet"]))
    alan.dataProvider().deleteFeatures([a, b])

    print("Tek parçalı tablo")
    s = eplan_on_denetim()
    _ok("çok parçalı nesne yokken denetim çalışır ve bulgu vermez", s["hazir"]
        and "çok parçalı geometri" not in s["ozet"], str(s["ozet"]))
    iki = QgsGeometry.collectGeometry([_line([(800, 0), (900, 0)]), _line([(800, 50), (900, 50)])])
    boru = _ekle(cizgi, iki, {"mpyy_tur": "BoruHatti", "fonksiyon": "BORU HATTI"})
    tek = _ekle(cizgi, QgsGeometry.collectGeometry([_line([(800, 80), (900, 80)])]),
                {"mpyy_tur": "BoruHatti", "fonksiyon": "BORU HATTI"})
    s = eplan_on_denetim()
    cok = [x for x in s["bulgular"] if x["tur"] == "çok parçalı geometri"]
    _ok("tek parçalı BoruHatti tablosuna gidecek 2 parçalı çizgi bildirilir (tek parçalısı değil)",
        len(cok) == 1 and cok[0]["fid"] == boru and "2 parçalı" in cok[0]["aciklama"] and cok[0]["fid"] != tek,
        str(cok))
    cizgi.dataProvider().deleteFeatures([boru, tek])
    QgsProject.instance().clear()


def test_krs(tmpdir):
    from pln3113_nip.core.eplan_denetim import eplan_on_denetim
    from pln3113_nip.core.nip_workspace import create_nip_workspace

    print("KRS")
    sonuc = {}
    for kod in ("EPSG:5254", "EPSG:3857", "EPSG:4326"):
        gpkg = os.path.join(tmpdir, f"krs_{kod.split(':')[1]}.gpkg")
        create_nip_workspace(gpkg, crs=kod, schema_type="mpyy_birlesik")
        s = eplan_on_denetim(gpkg=gpkg)
        sonuc[kod] = [b for b in s["bulgular"] if b["tur"] == "KRS"]
        if kod == "EPSG:5254":
            _ok("boş plan hazır değil ('boş plan' hatası), topoloji denetimi çalıştırılmaz",
                not s["hazir"] and s["ozet"].get("boş plan") == 1 and "denetim" not in s["ozet"], str(s["ozet"]))
    _ok("TUREF/TM30 (EPSG:5254) için KRS bulgusu yok", not sonuc["EPSG:5254"], str(sonuc["EPSG:5254"]))
    _ok("izdüşümlü metrik ama liste dışı EPSG:3857 yalnız uyarı",
        len(sonuc["EPSG:3857"]) == 1 and sonuc["EPSG:3857"][0]["seviye"] == "uyari", str(sonuc["EPSG:3857"]))
    _ok("coğrafi EPSG:4326 hata", any(b["seviye"] == "hata" for b in sonuc["EPSG:4326"]), str(sonuc["EPSG:4326"]))


def test_resmi(tmpdir):
    from pln3113_nip.core.eplan_denetim import eplan_on_denetim, rapor_metni
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import imar_adalari_katmani
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, _line
    from qgis.core import QgsVectorLayerUtils

    print("Resmî şema: ara katmandaki fonksiyonsuz adalar")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "resmi.gpkg")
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
    _sinir_ekle(project)
    ara = imar_adalari_katmani(project, olustur=False)
    s = eplan_on_denetim()
    ada = [b for b in s["bulgular"] if b["tur"] == "fonksiyonsuz ada"]
    _ok("ara katmandaki 4 ada sayısıyla uyarılır", ara is not None and len(ada) == 1
        and ada[0]["seviye"] == "uyari" and "4 ada" in ada[0]["aciklama"], str(ada))
    _ok("resmî şemada yol ağı hatasız: plan hazır", s["hazir"], str(_hatalar(s)))
    _ok("resmî Yolorta tablosundaki enkesit alanları XSD dışı alan uyarısı",
        any(b["tur"] == "XSD dışı alan" and "SeritGenisligi" in b["aciklama"] for b in s["bulgular"]),
        str(s["ozet"]))

    fid = next(yo.getFeatures()).id()
    yo.startEditing()
    yo.changeAttributeValue(fid, alanlar.indexOf("YolTip"), "YanlisKod")
    yo.commitChanges()
    s = eplan_on_denetim()
    kod = [b for b in s["bulgular"] if b["tur"] == "kod listesi"]
    _ok("resmî şemada Yolorta.YolTip = 'YanlisKod' kod listesi hatası", not s["hazir"] and len(kod) == 1
        and "YolTip" in kod[0]["aciklama"] and kod[0]["fid"] == fid, str(kod))
    _ok("rapor metni sayıları içerir", "kod listesi: 1 (hata)" in rapor_metni(s)
        and "fonksiyonsuz ada: 1" in rapor_metni(s), rapor_metni(s))
    project.clear()


def test_otoyol_hemzemin(tmpdir):
    """Otoyolun başka yolla hemzemin buluştuğu, katlı kesişme çözümü olmayan düğümler uyarılır; katlı kesişme
    verilen düğüm düşer; hemzemin bir çözüm atanan düğüm ayrı açıklamayla kalır. Uyarı planı hazır olmaktan
    çıkarmaz."""
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.eplan_denetim import eplan_on_denetim
    from pln3113_nip.tests.test_kavsak_cozumu_qgis import _nokta, _otoyol_izgarasi

    print("Otoyolda hemzemin kesişme")
    _otoyol_izgarasi(tmpdir, "otoyol_hemzemin")

    def uyarilar():
        s = eplan_on_denetim()
        return s, sorted(b["aciklama"] for b in s["bulgular"] if b["tur"] == "otoyol hemzemin")
    s, u = uyarilar()
    _ok("otoyolu ikinci derece yolların kestiği üç düğüm uyarılır (uyarı, hata değil)",
        len(u) == 3 and all("ikinci derece yol ile hemzemin" in a and "çözümü verilmemiş" in a for a in u)
        and all(b["seviye"] == "uyari" for b in s["bulgular"] if b["tur"] == "otoyol hemzemin"), str(u))
    kc.cozum_ata(kc.KATLI, _nokta(200, 100))
    kc.cozum_ata(kc.SAG_GIRIS_CIKIS, _nokta(50, 100))
    _s, u = uyarilar()
    _ok("katlı kesişme verilen düğüm düşer; sağ giriş - sağ çıkış verilen düğüm hemzemin bağlantı olarak kalır",
        len(u) == 2 and sum("Sağ giriş" in a and "de hemzemin bağlantıdır" in a for a in u) == 1
        and not any("(500200.0, 4200100.0)" in a for a in u), str(u))
    QgsProject.instance().clear()


def test_kavsak_araligi(tmpdir):
    """Birinci derece yolda ardışık kavşaklar eşikten (varsayılan 200 m) yakınsa uyarılır. Refüjlü yolda sağ giriş -
    sağ çıkış (refüj açıklığı yok) ve katlı kesişme sayılmaz. Eşik pencereden değişir, 0 denetlemez."""
    import pln3113_nip.core.mpyy_road as m
    from qgis.core import QgsSettings
    from pln3113_nip.core import kavsak_cozumu as kc
    from pln3113_nip.core.eplan_denetim import eplan_on_denetim
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    from pln3113_nip.maptools.kavsak_cozumu_tool import kavsak_araligi_penceresi
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_kavsak_cozumu_qgis import _line, _nokta

    print("Ana yolda kavşak aralığı")
    project = QgsProject.instance()
    project.clear()
    gpkg = os.path.join(tmpdir, "kavsak_araligi.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    k, _ = MpyyYolCizimAraci.katmanlari_bul()
    ana = m.YolProfili(yol_tipi="1DereceYol", serit_sayisi=2, serit_genisligi=3.5, refuj=2.0,
                       sol_kaldirim=3.0, sag_kaldirim=3.0)
    yan = m.YolProfili(serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=2.0, sag_kaldirim=2.0)
    m.yol_ekle(_line([(0, 100), (600, 100)]), ana, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    for x in (100, 160, 400):
        m.yol_ekle(_line([(x, 100), (x, 250)]), yan, k["Yolorta"], k["DigerYolNesneleri"], k["AdaKenari"])
    yol_agini_guncelle()

    def uyarilar():
        return [b["aciklama"] for b in eplan_on_denetim()["bulgular"] if b["tur"] == "kavşak aralığı"]
    QgsSettings().remove(kc.KAVSAK_ARALIGI_AYARI)
    u = uyarilar()
    _ok("60 m arayla iki kavşak uyarılır (240 m'lik aralık uyarılmaz), eşik ve uzaklık yazılır",
        len(u) == 1 and "60 m arayla" in u[0] and "eşik 200 m" in u[0] and "birinci derece yol" in u[0], str(u))
    from pln3113_nip.core.eplan_denetim import kavsak_denetimi
    kd = kavsak_denetimi()
    _ok("kavşak denetimi (Aralık eşikleri düğmesi) ön denetimle aynı aralık bulgusunu verir, başka madde yok",
        [b["aciklama"] for b in kd["bulgular"]] == u and all(b["tur"] == "kavşak aralığı" for b in kd["bulgular"])
        and kd["bulgular"][0].get("geometri") is not None, str(kd["ozet"]))
    kc.cozum_ata(kc.SAG_GIRIS_CIKIS, _nokta(160, 100))
    _ok("refüjlü yolda sağ giriş - sağ çıkış (refüj açıklığı yok) sayılmaz", uyarilar() == [], str(uyarilar()))
    kc.cozum_kaldir(_nokta(160, 100))
    pencere = kavsak_araligi_penceresi(ac=False)
    pencere.kutular["1DereceYol"].setValue(50.0)
    pencere.kaydet()
    _ok("eşik pencereden 50 m yapılınca uyarı kalkar", uyarilar() == [] and kc.kavsak_araligi_esikleri()["1DereceYol"] == 50.0,
        str(uyarilar()))
    pencere.kutular["1DereceYol"].setValue(300.0)
    pencere.kaydet()
    _ok("eşik 300 m: iki aralık da uyarılır", len(uyarilar()) == 2, str(uyarilar()))
    QgsSettings().remove(kc.KAVSAK_ARALIGI_AYARI)
    project.clear()


def run_all(tmpdir):
    test_birlesik(tmpdir)
    test_krs(tmpdir)
    test_resmi(tmpdir)
    test_otoyol_hemzemin(tmpdir)
    test_kavsak_araligi(tmpdir)
    passed = sum(_RESULTS)
    print(f"\n{passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-eplan-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-eplan-")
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
