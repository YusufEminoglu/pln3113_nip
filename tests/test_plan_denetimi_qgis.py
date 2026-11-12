# -*- coding: utf-8 -*-
"""QGIS değer testleri: plan denetimi (core/plan_denetimi.py) ve denetim penceresi (maptools/denetim_penceresi.py).

- Saf işlevler: yakalanmamış uç (kısa kalan ve geçen), örtüşen aks (tam ve kısmi), ince ada (alan, genişlik),
  kullanım - yol kademesi kuralları.
- 3 x 3 ızgara birleşik planda (4 ada, numaralı, fonksiyonlu) bulgu yok; her denetim türü bilinen hatalı
  nesneyi bulur; kavşak adası ve açık yeşil alan istisnaları; topoloji denetimiyle çift bulgu yok; eşik
  QgsSettings'ten okunur; çok sayıda numarasız ada tek bulguda toplanır.
- e-Plan ön denetimi yeni bulguları geometriyle taşır, rapor metni notları sayar.
- Pencere: satır seçilince nesne katmanda seçili, tuval (farklı KRS'de) nesneyi kapsıyor; süzgeç, panoya
  kopyalama, yeniden denetle; dosyadan okunan denetimin bulgusu projedeki katmanda seçilir.
- Resmî şemada ara katmandaki adalar fonksiyonsuz ve numarasız bulunur.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_plan_denetimi_qgis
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


def _xy(x, y):
    from pln3113_nip.tests.test_yol_agi_qgis import X0, Y0
    return QgsPointXY(X0 + x, Y0 + y)


def _cizgi(pts):
    return QgsGeometry.fromPolylineXY([_xy(x, y) for x, y in pts])


def _kare(x1, y1, x2, y2):
    return QgsGeometry.fromPolygonXY([[_xy(x1, y1), _xy(x2, y1), _xy(x2, y2), _xy(x1, y2), _xy(x1, y1)]])


def _ekle(lyr, geom, degerler):
    """Varsayılan değer ifadelerini atlayarak doğrudan veri sağlayıcıya nesne ekler; fid döner."""
    f = QgsFeature(lyr.dataProvider().fields())
    f.setGeometry(geom)
    for ad, v in degerler.items():
        f.setAttribute(ad, v)
    ok, eklenen = lyr.dataProvider().addFeatures([f])
    assert ok, lyr.dataProvider().lastError()
    return eklenen[0].id()


def _yaz(lyr, fid, degerler):
    alanlar = lyr.fields()
    lyr.dataProvider().changeAttributeValues({fid: {alanlar.indexOf(k): v for k, v in degerler.items()}})


def _tur(bulgular, tur):
    return [b for b in bulgular if b["tur"] == tur]


def _ozet(bulgular):
    return sorted((b["tur"], b["seviye"], tuple(b["fidler"])) for b in bulgular)


# ---------------------------------------------------------------------------
# Saf işlevler
# ---------------------------------------------------------------------------
def test_saf():
    from pln3113_nip.core import plan_denetimi as pd

    print("Saf işlevler")
    yatay = ("y", _cizgi([(0, 0), (100, 0)]))
    kisa = ("k", _cizgi([(50, 50), (50, 3)]))       # aksa 3 m kala duruyor
    gecen = ("g", _cizgi([(80, 40), (80, -2.5)]))   # aksı 2,5 m geçiyor
    bagli = ("b", _cizgi([(20, 0), (20, 60)]))       # aksın üstünde başlıyor
    uzak = ("u", _cizgi([(30, 60), (30, 12)]))       # aksa 12 m: eşiğin dışında
    sonuc = {(a, t): round(o, 2) for a, t, o, _p in pd.yakalanmamis_uclar([yatay, kisa, gecen, bagli, uzak])}
    _ok("kısa kalan uç 3 m, geçen uç 2,5 m bulunur; bağlı ve eşik dışı uç bulunmaz",
        sonuc == {("k", "kısa"): 3.0, ("g", "geçiyor"): 2.5}, str(sonuc))
    bolunmus = [yatay, ("s1", _cizgi([(60, 40), (60, 0)])), ("s2", _cizgi([(60, 0), (60, -4)]))]
    sonuc = [(a, t, round(o, 2)) for a, t, o, _p in pd.yakalanmamis_uclar(bolunmus)]
    _ok("düğümde bölünmüş ağda 4 m'lik sarkan parça 'geçiyor' bulunur", sonuc == [("s2", "geçiyor", 4.0)], str(sonuc))
    _ok("kisa_haric: topoloji eşiğinden kısa aksın sarkan ucu atlanır",
        pd.yakalanmamis_uclar(bolunmus, kisa_haric=5.0) == [])

    ort = pd.ortusen_akslar([yatay, ("kopya", _cizgi([(0, 0), (100, 0)])), ("parca", _cizgi([(40, 0), (70, 0)])),
                             ("dik", _cizgi([(10, -10), (10, 10)]))])
    sonuc = sorted((a, b, round(u, 1), t) for a, b, u, _g, t in ort)
    _ok("tam örtüşme (kopya) ve 30 m kısmi örtüşme bulunur; dik kesişme örtüşme değildir",
        sonuc == [("kopya", "parca", 30.0, False), ("y", "kopya", 100.0, True), ("y", "parca", 30.0, False)],
        str(sonuc))

    i1 = pd.ince_mi(_kare(0, 0, 4, 60))
    i2 = pd.ince_mi(_kare(0, 0, 12, 12))
    i3 = pd.ince_mi(_kare(0, 0, 40, 40))
    _ok("4 x 60 m şerit genişlikten, 12 x 12 m kare alandan ince; 40 x 40 m değil",
        i1[0] and abs(i1[2] - 4.0) < 0.1 and i2[0] and abs(i2[1] - 144) < 1e-6 and not i3[0],
        f"{i1} {i2} {i3}")

    k = pd.kullanim_yol_kurallari
    _ok("kullanım - yol kademesi kuralları",
        [s for s, _m in k("KentselCalisma", {"2DereceYol"})] == ["not"]
        and k("KentselCalisma", {"2DereceYol", "1DereceYol"}) == []
        and [s for s, _m in k("EgitimTesisAlani", {"ErismeKontrolluKarayoluOtoyol", "1DereceYol"})] == ["uyari"]
        and [s for s, _m in k("EgitimTesisAlani", {"1DereceYol"})] == ["not"]
        and [s for s, _m in k("GelismeKonut", {"ErismeKontrolluKarayoluOtoyol"})] == ["uyari"]
        and [s for s, _m in k("MevcutKonut", {"ErismeKontrolluKarayoluOtoyol"})] == ["uyari"]
        and k("GelismeKonut", {"1DereceYol"}) == [] and k("AcikYesilAlan", {"ErismeKontrolluKarayoluOtoyol"}) == [])


# ---------------------------------------------------------------------------
# Birleşik plan
# ---------------------------------------------------------------------------
def _satir(tur):
    from pln3113_nip.maptools.mpyy_road_tool import ada_fonksiyonlari
    from pln3113_nip.tests.test_yol_agi_qgis import json_kos
    return next(s for s in ada_fonksiyonlari() if s["mpyy_tur"] == tur and json_kos(s))


def _fonksiyon(alan, fid, tur):
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    adalara_fonksiyon_ver(_satir(tur)["fonksiyon"], hedefler=[(alan, [fid])])


def _temiz_plan(tmpdir, ad):
    """3 x 3 ızgara (4 ada) bütün adalar AcikYesilAlan ve numaralı. Dönüş: alan, çizgi, {konum: fid}."""
    from pln3113_nip.core.ada_no import numarala
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara

    alan, cizgi, _ = _izgara(tmpdir, ad, 3)
    ada = {}
    for f in alan.getFeatures():
        if f["mpyy_tur"]:
            continue
        c = f.geometry().centroid().asPoint()
        ada[("G" if c.y() < _xy(0, 200).y() else "K") + ("B" if c.x() < _xy(200, 0).x() else "D")] = f.id()
    adalara_fonksiyon_ver(_satir("AcikYesilAlan")["fonksiyon"], hedefler=[(alan, list(ada.values()))])
    numarala()
    return alan, cizgi, ada


def _aks_ekle(cizgi, pts, tip="2DereceYol"):
    return _ekle(cizgi, _cizgi(pts), {"mpyy_tur": "Yolorta", "fonksiyon": "İKİNCİ DERECE YOL", "YolTip": tip,
                                      "YolGenisligi": 11.0})


def test_birlesik(tmpdir):
    from qgis.core import QgsSettings
    from pln3113_nip.core import plan_denetimi as pd
    from pln3113_nip.core.eplan_denetim import eplan_on_denetim, rapor_metni

    print("Birleşik şema: temiz plan")
    alan, cizgi, ada = _temiz_plan(tmpdir, "denetim")
    _ok("ızgarada 4 ada bulundu", sorted(ada) == ["GB", "GD", "KB", "KD"], str(ada))
    temiz = pd.plan_denetimi()
    _ok("temiz planda (fonksiyonlu, numaralı, bağlı akslar) bulgu yok", temiz == [], str(_ozet(temiz)))
    s = eplan_on_denetim()
    _ok("e-Plan ön denetiminde de yeni denetim türlerinden bulgu yok",
        not set(s["ozet"]) & set(pd.TURLER), str(s["ozet"]))

    print("Yakalanmamış yol ucu")
    k = _aks_ekle(cizgi, [(125, 120), (125, 197)])
    b = _tur(pd.plan_denetimi(), pd.TUR_YAKALANMAMIS)
    _ok("aksa 3 m kala duran uç: uyarı, nesne ve uzaklık", len(b) == 1 and b[0]["fidler"] == [k]
        and b[0]["seviye"] == "uyari" and "3.00 m kala" in b[0]["aciklama"] and b[0]["geometri"] is not None
        and b[0]["geometri"].boundingBox().contains(_xy(125, 197)), str(_ozet(b)))
    cizgi.dataProvider().deleteFeatures([k])
    g = _aks_ekle(cizgi, [(275, 300), (275, 353)])
    b = _tur(pd.plan_denetimi(), pd.TUR_YAKALANMAMIS)
    _ok("aksı 3 m geçen uç: uyarı, 'geçip duruyor'", len(b) == 1 and b[0]["fidler"] == [g]
        and "3.00 m geçip" in b[0]["aciklama"], str([x["aciklama"] for x in b]))
    cizgi.dataProvider().deleteFeatures([g])

    print("Örtüşen aks")
    kaynak = next(f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta" and abs(f.geometry().length() - 150) < 0.01)
    kopya = _ekle(cizgi, kaynak.geometry(), {"mpyy_tur": "Yolorta", "YolTip": "2DereceYol", "YolGenisligi": 11.0})
    parca = _aks_ekle(cizgi, [(50, 60), (50, 120)])
    b = pd.plan_denetimi()
    o = _tur(b, pd.TUR_ORTUSEN)
    tam = [x for x in o if kopya in x["fidler"] and kaynak.id() in x["fidler"]]
    kismi = [x for x in o if parca in x["fidler"]]
    _ok("iki kez çizilmiş aks hata: iki nesne, 'üst üste'", len(tam) == 1 and tam[0]["seviye"] == "hata"
        and "üst üste" in tam[0]["aciklama"], str(_ozet(o)))
    _ok("60 m'si ortak aks hata: 'm'si ortak', ortak geometri çizgi", len(kismi) == 1
        and "60.0 m'si ortak" in kismi[0]["aciklama"] and abs(kismi[0]["geometri"].length() - 60) < 0.01,
        str(_ozet(o)))
    _ok("örtüşen akslarda yakalanmamış uç bulgusu yok (uçlar aksın üstünde)", not _tur(b, pd.TUR_YAKALANMAMIS),
        str(_ozet(b)))
    cizgi.dataProvider().deleteFeatures([kopya, parca])

    print("Cephesiz ada")
    eski = {f.id(): QgsGeometry(f.geometry()) for f in alan.getFeatures() if f.id() == ada["KD"]}
    kare = _kare(260, 260, 290, 290)
    alan.dataProvider().changeGeometryValues({ada["KD"]: eski[ada["KD"]].difference(kare)})
    ic = _ekle(alan, kare, {"mpyy_tur": "GelismeKonut", "fonksiyon": _satir("GelismeKonut")["fonksiyon"], "AdaNo": "99"})
    b = pd.plan_denetimi()
    c = _tur(b, pd.TUR_CEPHESIZ)
    _ok("yola ve ada kenarına değmeyen iç ada cephesiz (uyarı, Ada 99)", len(c) == 1 and c[0]["fidler"] == [ic]
        and c[0]["seviye"] == "uyari" and "Ada 99" in c[0]["aciklama"], str(_ozet(b)))
    _ok("oyulan dış ada cephesiz sayılmaz, başka bulgu yok", _ozet(b) == _ozet(c), str(_ozet(b)))
    QgsSettings().setValue(pd.AYAR_KOKU + "ince_alan", 1000.0)
    b2 = pd.plan_denetimi()
    QgsSettings().remove(pd.AYAR_KOKU + "ince_alan")
    _ok("eşik QgsSettings'ten: ince_alan 1000 m² iken 900 m²'lik ada ince",
        [x["fidler"] for x in _tur(b2, pd.TUR_INCE)] == [[ic]] and "< 1000 m²" in _tur(b2, pd.TUR_INCE)[0]["aciklama"],
        str(_ozet(b2)))
    _ok("ayar silinince varsayılana (200 m²) döner", not _tur(pd.plan_denetimi(), pd.TUR_INCE))
    _yaz(alan, ic, {"mpyy_tur": "AcikYesilAlan", "fonksiyon": _satir("AcikYesilAlan")["fonksiyon"]})
    _ok("açık yeşil alan cephesiz olabilir: bulgu yok", not _tur(pd.plan_denetimi(), pd.TUR_CEPHESIZ))
    _yaz(alan, ic, {"mpyy_tur": "GelismeKonut", "fonksiyon": _satir("GelismeKonut")["fonksiyon"]})

    print("Pencere")
    test_pencere(alan, ic, kare)
    alan.dataProvider().deleteFeatures([ic])
    alan.dataProvider().changeGeometryValues(eski)

    print("İnce ada")
    from pln3113_nip.core.plan_araclari import kavsak_alani_tamamla
    kavsak_alani_tamamla(alan)
    yesil = {"mpyy_tur": "AcikYesilAlan", "fonksiyon": _satir("AcikYesilAlan")["fonksiyon"]}
    serit = _ekle(alan, _kare(205.5, 80, 209.5, 140), dict(yesil, AdaNo="98"))
    kucuk = _ekle(alan, _kare(220, 55.5, 232, 67.5), dict(yesil, AdaNo="97"))
    kavsak = _ekle(alan, _kare(240, 55.5, 252, 67.5), dict(yesil, KavsakTuru="Dönel kavşak orta adası"))
    minik = _ekle(alan, _kare(260, 55.5, 265, 60.5), dict(yesil, AdaNo="96"))
    b = _tur(pd.plan_denetimi(), pd.TUR_INCE)
    bul = {x["fidler"][0]: x["aciklama"] for x in b}
    _ok("4 m genişlikteki şerit (genişlikten) ve 144 m²'lik kare (alandan) ince",
        serit in bul and "en geniş yeri 4.0 m" in bul[serit] and kucuk in bul and "alanı 144 m²" in bul[kucuk],
        str(bul))
    _ok("kavşak adası ince sayılmaz", kavsak not in bul, str(bul))
    _ok("topoloji denetimi yokken 25 m²'lik ada da ince", minik in bul, str(bul))
    b = _tur(pd.plan_denetimi(topoloji_ile=True), pd.TUR_INCE)
    _ok("topoloji denetimiyle: 'çok küçük parça' (< 50 m²) olan ada yinelenmez, ötekiler kalır",
        sorted(x["fidler"][0] for x in b) == sorted([serit, kucuk]), str(_ozet(b)))
    s = eplan_on_denetim()
    kp = [x for x in s["bulgular"] if x["tur"] == "çok küçük parça" and x["fid"] == minik]
    ince = [x["fid"] for x in s["bulgular"] if x["tur"] == pd.TUR_INCE]
    _ok("e-Plan ön denetiminde 25 m²'lik ada yalnız 'çok küçük parça' (topoloji) olarak bir kez görünür",
        len(kp) == 1 and minik not in ince and serit in ince and kucuk in ince, f"{kp} {ince}")
    alan.dataProvider().deleteFeatures([serit, kucuk, kavsak, minik])

    print("Kullanım ile yol kademesi")
    _fonksiyon(alan, ada["GB"], "KentselCalisma")
    _fonksiyon(alan, ada["KB"], "EgitimTesisAlani")
    b = _tur(pd.plan_denetimi(), pd.TUR_KULLANIM_YOL)
    _ok("yalnız 2. derece yola cephe veren kentsel çalışma: not; 2. derece yoldaki eğitim: bulgu yok",
        [(x["fidler"], x["seviye"]) for x in b] == [([ada["GB"]], "not")], str(_ozet(b)))
    alt = [f.id() for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"
           and abs(f.geometry().boundingBox().yMaximum() - _xy(0, 50).y()) < 0.01
           and abs(f.geometry().boundingBox().yMinimum() - _xy(0, 50).y()) < 0.01]

    def kademe(tip):
        for fid in alt:
            _yaz(cizgi, fid, {"YolTip": tip})
    kademe("ErismeKontrolluKarayoluOtoyol")
    _ok("güneydeki aks otoyol olunca kentsel çalışma notu kalkar", not _tur(pd.plan_denetimi(), pd.TUR_KULLANIM_YOL))
    _fonksiyon(alan, ada["GB"], "EgitimTesisAlani")
    b = _tur(pd.plan_denetimi(), pd.TUR_KULLANIM_YOL)
    _ok("otoyola cephe veren eğitim: uyarı; kuzeydeki eğitim adası (otoyola cephesi yok) bulgusuz",
        [(x["fidler"], x["seviye"]) for x in b] == [([ada["GB"]], "uyari")] and "otoyola" in b[0]["aciklama"],
        str(_ozet(b)))
    _fonksiyon(alan, ada["GB"], "GelismeKonut")
    b = _tur(pd.plan_denetimi(), pd.TUR_KULLANIM_YOL)
    _ok("otoyola doğrudan cephe veren konut: uyarı", [(x["fidler"], x["seviye"]) for x in b] == [([ada["GB"]], "uyari")]
        and "Konut" in b[0]["aciklama"], str(_ozet(b)))
    kademe("1DereceYol")
    _fonksiyon(alan, ada["GB"], "EgitimTesisAlani")
    b = _tur(pd.plan_denetimi(), pd.TUR_KULLANIM_YOL)
    _ok("1. derece yola cephe veren eğitim: not", [(x["fidler"], x["seviye"]) for x in b] == [([ada["GB"]], "not")],
        str(_ozet(b)))
    _fonksiyon(alan, ada["GD"], "GelismeKonut")
    _ok("1. derece yoldaki konut bulgusuz", [x["fidler"] for x in _tur(pd.plan_denetimi(), pd.TUR_KULLANIM_YOL)]
        == [[ada["GB"]]])
    kademe("2DereceYol")
    for yer in ("GB", "KB", "GD"):
        _fonksiyon(alan, ada[yer], "AcikYesilAlan")

    print("Fonksiyonsuz ve numarasız ada")
    _yaz(alan, ada["GD"], {"mpyy_tur": None, "fonksiyon": None})
    _yaz(alan, ada["KB"], {"AdaNo": None})
    b = pd.plan_denetimi()
    _ok("fonksiyonsuz ada uyarı, numarasız ada not; ikisi de doğru nesnede",
        _ozet(b) == sorted([(pd.TUR_FONKSIYONSUZ, "uyari", (ada["GD"],)), (pd.TUR_NUMARASIZ, "not", (ada["KB"],))]),
        str(_ozet(b)))
    s = eplan_on_denetim()
    f = [x for x in s["bulgular"] if x["tur"] == pd.TUR_FONKSIYONSUZ]
    n = [x for x in s["bulgular"] if x["tur"] == pd.TUR_NUMARASIZ]
    _ok("e-Plan ön denetimi: fonksiyonsuz ada tek bulguda (çift değil), nesnesi ve geometrisiyle",
        len(f) == 1 and f[0]["fidler"] == [ada["GD"]] and f[0]["geometri"] is not None, str(f))
    _ok("e-Plan ön denetimi: numarasız ada notu; rapor metni notu sayar ve 'Not' etiketini yazar",
        len(n) == 1 and n[0]["seviye"] == "not" and "1 not." in rapor_metni(s, 50) and "[Not] numarasız ada"
        in rapor_metni(s, 50), rapor_metni(s, 50))
    _ok("bütün e-Plan bulgularının nesnesi olan her birinde geometri ve KRS var",
        all(x["geometri"] is not None and x["krs"] is not None for x in s["bulgular"] if x["fidler"]),
        str([(x["tur"], x["fidler"]) for x in s["bulgular"] if x["fidler"] and x["geometri"] is None]))
    _ok("bulgu metne çevrilince veri kaynağı (dosya yolu) ve geometri görünmez",
        all(".gpkg" not in str(x) and "QgsGeometry" not in str(x) and "aciklama" in str(x) for x in s["bulgular"]),
        str(s["bulgular"][:1]))
    _yaz(alan, ada["GD"], {"mpyy_tur": "AcikYesilAlan", "fonksiyon": _satir("AcikYesilAlan")["fonksiyon"]})
    for fid in ada.values():
        _yaz(alan, fid, {"AdaNo": None})
    b = pd.plan_denetimi(esik={"toplu_esik": 2})
    _ok("eşikten çok numarasız ada tek notta toplanır (4 nesne, birleşik geometri)",
        len(b) == 1 and sorted(b[0]["fidler"]) == sorted(ada.values()) and "4 ada" in b[0]["aciklama"]
        and b[0]["geometri"].isMultipart(), str(_ozet(b)))
    QgsProject.instance().clear()


def test_pencere(alan, fid, geom):
    """Cephesiz ada bulgusu pencerede: satır seçilince nesne seçili, tuval (EPSG:3857) nesneyi kapsıyor."""
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsRectangle
    from qgis.gui import QgsMapCanvas
    from qgis.PyQt.QtWidgets import QApplication
    from pln3113_nip.core.eplan_denetim import eplan_on_denetim
    from pln3113_nip.core.plan_denetimi import plan_denetimi
    from pln3113_nip.maptools.denetim_penceresi import DenetimPenceresi

    tuval = QgsMapCanvas()
    tuval.resize(800, 600)
    hedef = QgsCoordinateReferenceSystem("EPSG:3857")
    tuval.setDestinationCrs(hedef)
    tuval.setExtent(QgsRectangle(0, 0, 1000, 1000))
    don = QgsCoordinateTransform(alan.crs(), hedef, QgsProject.instance())
    kutu = don.transformBoundingBox(geom.boundingBox())

    class Arayuz:
        def mapCanvas(self):
            return tuval

    sonuc = eplan_on_denetim()
    pencere = DenetimPenceresi(sonuc, Arayuz())
    satirlar = [r for r in range(pencere.tablo.rowCount()) if pencere.satir_bulgusu(r)["tur"] == "cephesiz ada"]
    _ok("pencerede cephesiz ada satırı var; satır sayısı bulgu sayısı", len(satirlar) == 1
        and pencere.tablo.rowCount() == len(sonuc["bulgular"]), f"{satirlar} {pencere.tablo.rowCount()}")
    alan.removeSelection()
    pencere.satiri_sec(satirlar[0])
    _ok("satır seçilince ada katmanda seçili", alan.selectedFeatureIds() == [fid], str(alan.selectedFeatureIds()))
    _ok("tuval kapsamı (EPSG:3857) adayı içeriyor", tuval.extent().contains(kutu),
        f"{tuval.extent().toString(1)} / {kutu.toString(1)}")

    pencere.suzgec.setCurrentIndex(1)  # Hatalar
    hatalar = [pencere.satir_bulgusu(r)["seviye"] for r in range(pencere.tablo.rowCount())]
    _ok("seviye süzgeci: 'Hatalar' yalnız hataları gösterir",
        hatalar and set(hatalar) == {"hata"} and len(hatalar) == sum(b["seviye"] == "hata" for b in sonuc["bulgular"]),
        str(hatalar))
    pencere.suzgec.setCurrentIndex(3)  # Notlar
    _ok("seviye süzgeci: not yokken 'Notlar' boş", pencere.tablo.rowCount() == 0, str(pencere.tablo.rowCount()))
    pencere.suzgec.setCurrentIndex(2)  # Uyarılar
    metin = pencere.panoya_kopyala()
    _ok("panoya kopyala görünen satırları yazar (uyarılar, not yok)", "cephesiz ada" in metin and "[Not]" not in metin
        and QApplication.clipboard().text() == metin, metin[:200])
    pencere.suzgec.setCurrentIndex(0)

    # Dosyadan okunan denetimin bulgusu projedeki katmanda seçilir (kaynakla eşleşir).
    dosya = eplan_on_denetim(gpkg=alan.source().split("|")[0])
    tuval.setExtent(QgsRectangle(0, 0, 1000, 1000))
    p2 = DenetimPenceresi(dosya, tuval)  # iface yerine doğrudan tuval
    r = next(r for r in range(p2.tablo.rowCount()) if p2.satir_bulgusu(r)["tur"] == "cephesiz ada")
    alan.removeSelection()
    p2.satiri_sec(r)
    _ok("dosyadan okunan bulgu projedeki ada katmanında seçilir, tuval yaklaşır",
        alan.selectedFeatureIds() == [fid] and tuval.extent().contains(kutu), str(alan.selectedFeatureIds()))

    cagri = []
    p3 = DenetimPenceresi({"bulgular": plan_denetimi()}, tuval, yeniden=lambda: cagri.append(1) or {"bulgular": []})
    once = p3.tablo.rowCount()
    p3.yeniden_dugmesi.click()
    _ok("'Yeniden denetle' geri çağrıyı çalıştırır ve listeyi yeniler", once == 1 and cagri == [1]
        and p3.tablo.rowCount() == 0 and p3.durum.text() == "Bulgu yok.", f"{once} {cagri} {p3.durum.text()}")
    for p in (pencere, p2, p3):
        p.deleteLater()
    alan.removeSelection()


# ---------------------------------------------------------------------------
# Resmî şema
# ---------------------------------------------------------------------------
def test_resmi(tmpdir):
    from qgis.core import QgsVectorLayerUtils
    from pln3113_nip.core import plan_denetimi as pd
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import imar_adalari_katmani
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, _line

    print("Resmî şema")
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "resmi_denetim.gpkg")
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
    b = pd.plan_denetimi()
    fidler = sorted(f.id() for f in ara.getFeatures())
    _ok("ara katmandaki 4 ada fonksiyonsuz (uyarı) ve numarasız (not); başka bulgu yok",
        len(fidler) == 4 and _ozet(b) == sorted([(pd.TUR_FONKSIYONSUZ, "uyari", (f,)) for f in fidler]
                                               + [(pd.TUR_NUMARASIZ, "not", (f,)) for f in fidler]),
        str(_ozet(b)))
    _ok("resmî şemada bulgu katmanı ara katman", all(x["katman_id"] == ara.id() for x in b))
    from pln3113_nip.core.ada_no import numarala
    numarala()
    # ada_no ara katmanın iç sıra alanıdır; plan numarası numarala'nın eklediği AdaNo alanındadır.
    nolar = [f["AdaNo"] for f in ara.getFeatures()]
    b = pd.plan_denetimi()
    _ok("ara katman numaralanınca (AdaNo alanı) numarasız ada bulgusu kalmaz",
        all(n not in (None, "") for n in nolar) and not [x for x in b if x["tur"] == pd.TUR_NUMARASIZ],
        f"{nolar} {_ozet(b)}")
    project.clear()


def run_all(tmpdir):
    test_saf()
    test_birlesik(tmpdir)
    test_resmi(tmpdir)
    passed = sum(_RESULTS)
    print(f"\n{passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-denetim-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-denetim-")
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
