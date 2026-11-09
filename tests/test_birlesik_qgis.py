# -*- coding: utf-8 -*-
"""QGIS değer testleri: birleşik MPYY NİP şeması (alan, çizgi, nokta).

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_birlesik_qgis
"""
from __future__ import annotations

import math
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

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
    QgsVectorLayerUtils,
)

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _rect(x0, y0, x1, y1):
    g = QgsGeometry.fromRect(QgsRectangle(X0 + x0, Y0 + y0, X0 + x1, Y0 + y1))
    g.convertToMultiType()
    return g


def _line(*pts):
    return QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x, Y0 + y) for x, y in pts])


def _text(v):
    return "" if v is None or (hasattr(v, "isNull") and v.isNull()) else str(v)


def _ciz(layer, geom, fonksiyon=None, **attrs):
    """Formdan çizer gibi: nesne fonksiyonla oluşturulur, sonra alanlar tek tek girilir.

    Her değişiklikte "güncellemede uygula" varsayılanları (fonksiyondan tür ve kodlar,
    enkesitten YolGenisligi) yeniden hesaplanır; QGIS formu da böyle çalışır.
    """
    fields = layer.fields()
    vals = {fields.indexOf("fonksiyon"): fonksiyon} if fonksiyon is not None else {}
    f = QgsVectorLayerUtils.createFeature(layer, geom, vals)
    if not layer.isEditable():
        layer.startEditing()
    layer.addFeature(f)
    gecici = f.id()  # düzenleme tamponunda negatif kimlik
    for k, v in attrs.items():
        layer.changeAttributeValue(gecici, fields.indexOf(k), v)
    layer.commitChanges()
    return max(x.id() for x in layer.getFeatures())


def test_workspace(tmpdir):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, detect_nip_schema, load_nip_layers

    print("Birleşik şema: oluşturma ve yükleme")
    gpkg = os.path.join(tmpdir, "birlesik.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    _ok("şema algılanır", detect_nip_schema(gpkg) == "mpyy_birlesik")
    con = sqlite3.connect(gpkg)
    tablolar = {r[0] for r in con.execute("SELECT table_name FROM gpkg_contents")}
    n_kat = con.execute("SELECT count(*) FROM nip_fonksiyon_katalogu").fetchone()[0]
    qml = con.execute("SELECT styleQML FROM layer_styles WHERE f_table_name='nip_alan'").fetchone()[0]
    cols = [r[1] for r in con.execute("PRAGMA table_info('nip_cizgi')")]
    con.close()
    _ok("üç katman ve katalog", {"nip_alan", "nip_cizgi", "nip_nokta", "nip_fonksiyon_katalogu"} <= tablolar)
    _ok("katalogda 214 fonksiyon satırı", n_kat == 214, str(n_kat))
    _ok("kayıtlı stil: tür kuralları ve Kontrol", "mpyy_tur" in qml and 'name="Kontrol"' in qml
        and "EgitimTesisAlani" in qml)
    _ok("çizgi katmanında Yolorta enkesit alanları",
        all(a in cols for a in ("SolSeritSayisi", "SagSeritSayisi", "SeritGenisligi", "RefujGenisligi",
                                "SolKaldirimGenisligi", "SagKaldirimGenisligi")))
    kurallar = nb.tam_renderer("alan").rootRule().children()
    _ok("tam stil: alan katmanında 71 tür kuralı + 'fonksiyonu seçilmemiş' kuralı",
        len(kurallar) == 72 and kurallar[-1].label() == nb.SECILMEMIS_ETIKET, str(len(kurallar)))
    sit = [r for r in nb.tam_renderer("alan").rootRule().children() if "'SitAlanlari'" in r.filterExpression()][0]
    ks = [c for c in sit.children() if c.label() == "KENTSEL SİT ALANI"]
    katmanlar = [ks[0].symbol().symbolLayer(i).layerType() for i in range(ks[0].symbol().symbolLayerCount())] if ks else []
    _ok("kentsel sit sınırı MPYY Studio kataloğundan (glif yerine çizgi + nokta, zemin metresi)",
        "GeometryGenerator" in katmanlar and "MarkerLine" not in katmanlar, str(katmanlar))
    yazilar = {y for _, y, _ in nb._SINIR_YAZILARI.get("alan", [])}
    _ok("sınır yazıları KS ve KA etiket kuralı olur", {"KS", "KA"} <= yazilar, str(sorted(yazilar)))

    def katman_turleri(rule):
        out = []
        for alt in [rule] + rule.descendants():
            sym = alt.symbol()
            stack = [sym] if sym else []
            while stack:
                s_ = stack.pop()
                for i in range(s_.symbolLayerCount()):
                    sl = s_.symbolLayer(i)
                    out.append((sl.layerType(), getattr(sl, "fontFamily", lambda: "")()))
                    if sl.subSymbol():
                        stack.append(sl.subSymbol())
        return out
    kurallar = {r.label(): r for r in nb.tam_renderer("alan").rootRule().children()}
    egitim_tipleri = katman_turleri(kurallar[nb.tur_etiketi("EgitimTesisAlani")])
    _ok("ttf merkez sembolü yazı tipi işaretine çevrildi (daire kalmadı)",
        any(t == "FontMarker" and f for t, f in egitim_tipleri) and not any(t == "SimpleMarker" for t, _ in egitim_tipleri),
        str(egitim_tipleri[:4]))
    _ok("Türkçe lejant: tür 'EĞİTİM TESİSLERİ ALANI', alt kural 'TAŞIT YOLU'",
        "EĞİTİM TESİSLERİ ALANI" in kurallar
        and "TAŞIT YOLU" in [c.label() for c in kurallar[nb.tur_etiketi("DigerYolNesneleri")].children()],
        str(sorted(kurallar)[:6]))
    cizgi_kurallari = {r.label(): r for r in nb.tam_renderer("cizgi").rootRule().children()}
    _ok("Yolorta yedek stille görünür (e-Plan SLD'si aks çizmez)",
        "YOL ORTA AKSI" in cizgi_kurallari and cizgi_kurallari["YOL ORTA AKSI"].symbol() is not None)

    project = QgsProject.instance()
    project.clear()
    load_nip_layers(gpkg, project=project)
    alan, cizgi = nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)
    _ok("katmanlar yüklendi", alan is not None and cizgi is not None and nb.birlesik_katman("nokta", project))
    _ok("boş katmanın lejantı boş", len(alan.renderer().rootRule().children()) == 0)
    _ok("yakalama ve topolojik düzenleme açık", project.snappingConfig().enabled() and project.topologicalEditing())
    tipler = [alan.editorWidgetSetup(alan.fields().indexOf(a)) for a in ("ust_grup", "alt_sinif", "fonksiyon")]
    _ok("üç açılır liste: üst konu grubu > alt sınıf > plan fonksiyonu",
        all(w.type() == "ValueRelation" and not w.config().get("UseCompleter") for w in tipler)
        and "current_value('ust_grup')" in tipler[1].config()["FilterExpression"]
        and "current_value('alt_sinif')" in tipler[2].config()["FilterExpression"],
        str([w.type() for w in tipler]))
    ust = QgsProject.instance().mapLayersByName("Üst konu grupları")[0]
    _ok("üst grup listesi tekrarsız (alan: 3 grup)",
        sorted(f["ust_grup"] for f in ust.getFeatures() if f["geometri"] == "alan")
        == ["ALAN KULLANIMLARI", "KENTSEL ÇALIŞMA ALANLARI", "SINIRLAR"])
    _ok("katalogda üst konu grubu boş satır yok", all(s["detay_sinifi"] for s in nb.katalog_satirlari()))
    from pln3113_nip.core.yol_genislik_sembolu import SEMBOL_ETIKETI
    etiketler = [r.description() for r in cizgi.labeling().rootRule().children()] if cizgi.labeling() else []
    sembol = [r for r in cizgi.renderer().rootRule().children() if r.label() == SEMBOL_ETIKETI]         if hasattr(cizgi.renderer(), "rootRule") else []
    kusurat = [r for r in cizgi.labeling().rootRule().children() if "KÜSURAT" in r.description()]
    _ok("Yol genişlik sembolü: stilde kural, iki etiket kuralı (tam kısım, küsurat; tam sayıda da 00), "
        "sembollü aks katmanda en son çizilir; aks etiketi yok",
        cizgi.labelsEnabled() and len(etiketler) == 2 and SEMBOL_ETIKETI in etiketler
        and kusurat and "* 100) > 0" not in kusurat[0].filterExpression()
        and cizgi.renderer().orderByEnabled() and nb.tam_renderer("cizgi").orderByEnabled()
        and any(r.label() == SEMBOL_ETIKETI for r in nb.tam_renderer("cizgi").rootRule().children()),
        f"{etiketler} {len(sembol)} {[k.filterExpression()[-40:] for k in kusurat]} "
        f"{cizgi.renderer().orderByEnabled()} {nb.tam_renderer('cizgi').orderByEnabled()}")
    return gpkg, project, alan, cizgi


def test_fonksiyon_ve_kontrol(alan, cizgi):
    from pln3113_nip.core import nip_birlesik as nb

    print("Plan fonksiyonu, kontrol, lejant")
    egitim = _ciz(alan, _rect(0, 0, 100, 100), "EĞİTİM ALANI")
    f = alan.getFeature(egitim)
    _ok("fonksiyondan tür ve kod", f["mpyy_tur"] == "EgitimTesisAlani" and f["EgitimTesisTip"] == "EgitimAlani",
        f"{f['mpyy_tur']} / {f['EgitimTesisTip']}")
    _ok("zorunlu alan boşsa 'eksik: Adi'", _text(f["Kontrol"]) == "eksik: Adi", _text(f["Kontrol"]))
    alan.startEditing()
    alan.changeAttributeValue(egitim, alan.fields().indexOf("Adi"), "Atatürk İlkokulu")
    alan.commitChanges()
    _ok("Adi girilince temiz", _text(alan.getFeature(egitim)["Kontrol"]) == "")
    e = alan.getFeature(egitim)
    _ok("grup ve alt sınıf fonksiyondan doldu", e["ust_grup"] == "ALAN KULLANIMLARI"
        and e["alt_sinif"] == "EĞİTİM TESİSLERİ ALANI", f"{e['ust_grup']} / {e['alt_sinif']}")
    _ok("Alan (ha) = 100 x 100 m = 1 ha", abs(float(e["alan_ha"]) - 1.0) < 1e-9, str(e["alan_ha"]))
    _ok("çizen ve tarih dolu", _text(e["cizen"]) != "" and _text(e["ilk_tarih"]) != "", f"{e['cizen']} {e['ilk_tarih']}")
    yeni = QgsVectorLayerUtils.createFeature(alan, _rect(500, 500, 520, 520), {})
    _ok("yeni nesnede üst konu grubu varsayılan 'ALAN KULLANIMLARI'", yeni["ust_grup"] == "ALAN KULLANIMLARI",
        _text(yeni["ust_grup"]))
    yc = QgsVectorLayerUtils.createFeature(cizgi, _line((0, 900), (50, 900)), {})
    _ok("yeni çizgi varsayılan: KARAYOLLARI > BİRİNCİ DERECE YOL (Yolorta, 1DereceYol)",
        (yc["ust_grup"], yc["alt_sinif"], yc["fonksiyon"], yc["mpyy_tur"], yc["YolTip"])
        == ("ALAN KULLANIMLARI", "KARAYOLLARI", "BİRİNCİ DERECE YOL", "Yolorta", "1DereceYol"),
        str((yc["ust_grup"], yc["alt_sinif"], yc["fonksiyon"], yc["mpyy_tur"], yc["YolTip"])))
    _ok("yeni Yolorta: 1+1 şerit x 3,50, kaldırım 2+2, refüj 0 -> YolGenisligi 11 m",
        (yc["SolSeritSayisi"], yc["SagSeritSayisi"], yc["SeritGenisligi"], yc["RefujGenisligi"],
         yc["SolKaldirimGenisligi"], yc["SagKaldirimGenisligi"]) == (1, 1, 3.5, 0.0, 2.0, 2.0)
        and abs(float(yc["YolGenisligi"]) - 11.0) < 1e-9, str(yc["YolGenisligi"]))
    ym = QgsVectorLayerUtils.createFeature(cizgi, _line((0, 950), (50, 950)), {cizgi.fields().indexOf("fonksiyon"): "BORU HATTI"})
    _ok("başka çizgi türünde enkesit boş kalır", _text(ym["SeritGenisligi"]) == "" and ym["mpyy_tur"] == "BoruHatti",
        f"{ym['mpyy_tur']} {ym['SeritGenisligi']}")
    _ok("YolGenisligi formda salt okunur", cizgi.editFormConfig().readOnly(cizgi.fields().indexOf("YolGenisligi")))
    etiketler_tum = [nb.tur_etiketi(ft["name"]) for s_ in ("alan", "cizgi", "nokta") for ft in nb.turler(s_)]
    _ok("tür adları tekil", len(etiketler_tum) == len(set(etiketler_tum)),
        str([e for e in etiketler_tum if etiketler_tum.count(e) > 1]))
    alan.startEditing()
    alan.changeAttributeValue(egitim, alan.fields().indexOf("alt_sinif"), "AÇIK VE YEŞİL ALANLAR")
    alan.commitChanges()
    _ok("alt sınıf fonksiyonla uyuşmazsa Kontrol uyarır",
        "uyuşmuyor" in _text(alan.getFeature(egitim)["Kontrol"]), _text(alan.getFeature(egitim)["Kontrol"]))
    alan.startEditing()
    alan.changeAttributeValue(egitim, alan.fields().indexOf("alt_sinif"), "EĞİTİM TESİSLERİ ALANI")
    alan.commitChanges()

    konut = _ciz(alan, _rect(80, 0, 200, 100), "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) DÜŞÜK (51-120 KİŞİ/HA)", YogunlukDeger=100)
    k = _text(alan.getFeature(konut)["Kontrol"])
    _ok("arazi kullanımları çakışıyor: 'çakışma: EĞİTİM TESİSLERİ ALANI'", "çakışma: EĞİTİM TESİSLERİ ALANI" in k, k)
    sit = _ciz(alan, _rect(50, 50, 150, 150), "1.DERECE ARKEOLOJİK SİT ALANI")
    s = _text(alan.getFeature(sit)["Kontrol"])
    _ok("sit alanı (bindirme) arazi kullanımıyla çakışabilir", "çakışma" not in s, s)
    _ciz(alan, _rect(-10, -10, 300, 300), "PLAN ONAMA SINIRI", Pin=1.0, PlanAdi="Test")
    disari = _ciz(alan, _rect(280, 0, 350, 50), "EĞİTİM ALANI", Adi="Lise")
    _ok("plan sınırı dışına taşıyor", "plan sınırı dışına" in _text(alan.getFeature(disari)["Kontrol"]))
    tursuz = _ciz(alan, _rect(0, 200, 50, 250))
    _ok("fonksiyonsuz nesne: 'plan fonksiyonu seçilmedi'",
        "plan fonksiyonu seçilmedi" in _text(alan.getFeature(tursuz)["Kontrol"]))

    nb.lejant_daralt(alan)
    etiketler = sorted(r.label() for r in alan.renderer().rootRule().children())
    beklenen = sorted([nb.tur_etiketi(t) for t in ("EgitimTesisAlani", "GelismeKonut", "SitAlanlari", "PlanSiniri")]
                      + [nb.SECILMEMIS_ETIKET])  # fonksiyonsuz nesne de görünür
    _ok("lejant yalnız çizilen türler (fonksiyonsuz nesne dahil)", etiketler == beklenen, str(etiketler))
    alt = [c.label() for r in alan.renderer().rootRule().children() if r.label() == "EĞİTİM TESİSLERİ ALANI"
           for c in r.children()]
    _ok("lejantta yalnız kullanılan alt kural (EĞİTİM ALANI)", alt == ["EĞİTİM ALANI"], str(alt))

    yid = _ciz(cizgi, _line((0, 400), (100, 400)), "İKİNCİ DERECE YOL", SolSeritSayisi=1, SagSeritSayisi=1,
               SeritGenisligi=3.5, RefujGenisligi=2.0, SolKaldirimGenisligi=2.0, SagKaldirimGenisligi=3.0)
    y = cizgi.getFeature(yid)
    _ok("Yolorta: YolTip ve YolGenisligi = 2 x 3,5 + 2 + 2 + 3 = 14", y["YolTip"] == "2DereceYol"
        and abs(float(y["YolGenisligi"]) - 14.0) < 1e-9, f"{y['YolTip']} {y['YolGenisligi']}")
    cizgi.startEditing()
    cizgi.deleteFeature(yid)
    cizgi.commitChanges()


def test_yol(alan, cizgi):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.mpyy_road import TurluKatman, YolProfili, yol_ekle
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci

    print("Birleşik şemada yol ve kavşak")
    katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    _ok("yol aracı birleşik katmanları bulur", not eksik and isinstance(katmanlar["Yolorta"], TurluKatman))
    p = YolProfili(yol_tipi="2DereceYol", serit_sayisi=1, serit_genisligi=3.5, sol_kaldirim=2.0,
                   sag_kaldirim=2.0, kose_yaricapi=8.0)
    yol_ekle(_line((1300, 500), (1700, 500)), p, katmanlar["Yolorta"], katmanlar["DigerYolNesneleri"],
             katmanlar["AdaKenari"])
    s = yol_ekle(_line((1500, 300), (1500, 700)), p, katmanlar["Yolorta"], katmanlar["DigerYolNesneleri"],
                 katmanlar["AdaKenari"])
    _ok("X kavşağı yuvarlandı", s.get("kavsak") == 1, str(s))
    yollar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"]
    _ok("Yolorta: 2 nesne, fonksiyon 'İKİNCİ DERECE YOL', enkesit alanları dolu",
        len(yollar) == 2 and all(f["fonksiyon"] == "İKİNCİ DERECE YOL" and f["SeritGenisligi"] == 3.5
                                 and f["ust_grup"] == "ALAN KULLANIMLARI" and f["alt_sinif"] == "KARAYOLLARI"
                                 and f["SagKaldirimGenisligi"] == 2.0 for f in yollar))
    kenar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari"]
    platform_n = [f for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"]
    _ok("yol aracının yazdığı her nesnede fid ve çizim bilgileri (ilk çizim, son düzenleme) dolu",
        all(_text(f["fid"]) != "" and _text(f["ilk_tarih"]) != "" and _text(f["son_tarih"]) != ""
            for f in yollar + kenar + platform_n),
        str([(f["mpyy_tur"], _text(f["fid"]), _text(f["ilk_tarih"])[:10]) for f in (yollar + kenar + platform_n)][:3]))
    _ok("ada kenarı ve platforma Yolorta enkesit değeri yazılmaz",
        all(_text(f["SeritGenisligi"]) == "" and _text(f["SolSeritSayisi"]) == "" for f in kenar))
    tek = 2 * 194.5 - (2 * 8 - math.pi / 2 * 8)
    _ok(f"AdaKenari: 4 sürekli çizgi x {tek:.2f} m, 'ADA KENARI (ONERILEN)'",
        len(kenar) == 4 and all(abs(f.geometry().length() - tek) < 0.1 and f["fonksiyon"].startswith("ADA KENARI")
                                for f in kenar), str([round(f.geometry().length(), 2) for f in kenar]))
    platform = [f for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"]
    alan_top = QgsGeometry.unaryUnion([f.geometry() for f in platform]).area()
    beklenen = 2 * 400 * 11 - 121 + 4 * 64 * (1 - math.pi / 4)
    _ok(f"platform alanı {beklenen:.2f} m²", abs(alan_top - beklenen) < 1.0, f"{alan_top:.2f}")
    _ok("refüj 0: refüj parçası yok", not any(f["DigerYolNesneTip"] == "Refuj" for f in platform))
    _ok("platform parçalarında fonksiyon (TAŞIT YOLU / KALDIRIM)",
        {f["fonksiyon"] for f in platform} == {"TAŞIT YOLU", "KALDIRIM"}, str({f["fonksiyon"] for f in platform}))
    _ok("Yolorta Kontrol temiz", all(_text(f["Kontrol"]) == "" for f in yollar),
        str([_text(f["Kontrol"]) for f in yollar]))
    ilk = yollar[0]
    cizgi.dataProvider().changeAttributeValues({ilk.id(): {cizgi.fields().indexOf("RefujGenisligi"): 2.0}})
    kontrol = _text(cizgi.getFeature(ilk.id())["Kontrol"])
    _ok("Kontrol: 2. derece yolda refüj olmaz (Ek-1e)", "refüj olmaz" in kontrol, kontrol)
    cizgi.dataProvider().changeAttributeValues({ilk.id(): {cizgi.fields().indexOf("RefujGenisligi"): 0.0}})

    from qgis.PyQt.QtCore import Qt

    def genislikler(kural):
        out = {}
        for c in kural.children() or [kural]:
            sl = c.symbol().symbolLayer(0)
            g = sl.width() if hasattr(sl, "width") and sl.layerType() == "SimpleLine" else (
                sl.strokeWidth() if sl.layerType() == "SimpleFill" and sl.strokeStyle() != Qt.PenStyle.NoPen else None)
            out[c.label()] = (None if g is None else round(g, 3), sl.color().name())
        return out
    alan_k = {r.label(): r for r in nb.tam_renderer("alan").rootRule().children()}
    cizgi_k = {r.label(): r for r in nb.tam_renderer("cizgi").rootRule().children()}
    yolg = genislikler(alan_k[nb.tur_etiketi("DigerYolNesneleri")])
    keng = genislikler([r for k, r in cizgi_k.items() if k.startswith("ADA KENARI")][0])
    _ok("Ek-1e NİP: taşıt yolu siyah dolgu, kaldırım 0,3 mm siyah, cephe çizgisi 0,8 mm siyah",
        yolg.get("TAŞIT YOLU", (0,))[0] is None and yolg.get("TAŞIT YOLU")[1] == "#000000"
        and yolg.get("KALDIRIM") == (0.3, "#000000") and yolg.get("REFÜJ") == (0.3, "#000000")
        and all(v == (0.8, "#000000") for v in keng.values()), f"{yolg} {keng}")
    diger_tur = [f for f in cizgi.getFeatures() if f["mpyy_tur"] not in ("Yolorta", "AdaKenari")]
    _ok("yol aracı başka türdeki çizgilere dokunmaz", not diger_tur)


def test_adalar(alan, cizgi):
    from pln3113_nip.maptools.mpyy_road_tool import adalari_uret
    from pln3113_nip.core import nip_birlesik as nb

    def adalar():
        return [f for f in alan.getFeatures() if _text(f["mpyy_tur"]) == "" and f.geometry().area() > 10000]

    def sil(nesneler):
        alan.startEditing()
        alan.deleteFeatures([f.id() for f in nesneler])
        alan.commitChanges()

    print("Ada kenarlarından imar adaları")
    sonuc = adalari_uret()
    _ok("plan sınırı yokken X kavşağında kapalı ada yok", sonuc["eklenen"] == 0 and not alan.isEditable(),
        str({k: v for k, v in sonuc.items() if k != "katman"}))
    _ciz(alan, _rect(1350, 350, 1650, 650), "PLAN ONAMA SINIRI", Pin=1.0, PlanAdi="Ada testi")
    sonuc = adalari_uret()
    yeni = adalar()
    tek = 144.5 * 144.5 - 64 * (1 - math.pi / 4)
    _ok(f"sınırla dört ada, her biri {tek:.1f} m² (yol platformu dışında)", sonuc["eklenen"] == 4
        and len(yeni) == 4 and all(abs(f.geometry().area() - tek) < 5.0 for f in yeni),
        str([round(f.geometry().area(), 1) for f in yeni]))
    _ok("katmanı işlem açtı: adalar kaydedildi, fid atandı",
        sonuc["kaydedildi"] and not alan.isEditable() and all(f.id() > 0 and _text(f["fid"]) != "" for f in yeni),
        str([_text(f["fid"]) for f in yeni]))
    _ok("çizim bilgileri dolu (ilk çizim, son düzenleme)",
        all(_text(f["ilk_tarih"]) != "" and _text(f["son_tarih"]) != "" for f in yeni))
    _ok("yeni adalar seçili gelir", sorted(alan.selectedFeatureIds()) == sorted(f.id() for f in yeni),
        f"{sorted(alan.selectedFeatureIds())} {[f.id() for f in yeni]}")
    _ok("fonksiyonu seçilmemiş adalar haritada görünür (lejantta kendi kuralı)",
        any(r.label() == nb.SECILMEMIS_ETIKET for r in alan.renderer().rootRule().children()))
    platform = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    _ok("adalar yol platformuyla bindirmez", all(f.geometry().intersection(platform).area() < 0.01 for f in yeni))
    _ok("üst grup ALAN KULLANIMLARI, fonksiyon boş, Kontrol 'plan fonksiyonu seçilmedi' der",
        all(f["ust_grup"] == "ALAN KULLANIMLARI" and _text(f["fonksiyon"]) == ""
            and "plan fonksiyonu seçilmedi" in _text(f["Kontrol"]) for f in yeni),
        str([_text(f["Kontrol"]) for f in yeni][:1]))
    alan.removeSelection()
    tekrar = adalari_uret()
    _ok("ikinci çalıştırmada önceden üretilen fonksiyonsuz adalar seçilir, yeniden eklenmez",
        tekrar["eklenen"] == 0 and tekrar["secilmemis"] == 4 and len(alan.selectedFeatureIds()) == 4,
        str({k: v for k, v in tekrar.items() if k != "katman"}))
    sil(yeni)

    # Kullanıcı zaten düzenliyorsa onun yerine kaydedilmez
    alan.startEditing()
    acik = adalari_uret()
    _ok("katman zaten düzenleme kipindeyse adalar kaydedilmez", acik["eklenen"] == 4 and not acik["kaydedildi"]
        and alan.isEditable())
    alan.rollBack()

    # Ada kenarı seçimi: yalnız seçili kenara değen adalar
    cizgi.selectByIds([min(f.id() for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari")])
    secimli = adalari_uret()
    _ok("seçili tek ada kenarı -> yalnız o kenarın adası", secimli["eklenen"] == 1 and secimli["secili_kenar"] == 1,
        str({k: v for k, v in secimli.items() if k != "katman"}))
    cizgi.removeSelection()
    sil(adalar())
    sinir = [f for f in alan.getFeatures() if _text(f["PlanAdi"]) == "Ada testi"]
    sil(sinir)


def test_canli(alan, cizgi):
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    from pln3113_nip.maptools.yol_agi_izleyici import YolAgiIzleyici, yol_agini_guncelle

    print("Yol aksı düzenlenince ağ güncellenir")
    izleyici = YolAgiIzleyici(gecikme_ms=100)
    gelen = []
    izleyici.guncellendi.connect(gelen.append)
    izleyici.etkin(True)
    yatay = next(f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta"
                 and f.geometry().boundingBox().height() < 1)
    once = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    cizgi.startEditing()
    cizgi.beginEditCommand("düğüm taşı")  # Düğüm Aracı da tek komutla geometriyi değiştirir
    cizgi.changeGeometry(yatay.id(), _line((1300, 500), (1450, 515), (1700, 500)))
    cizgi.endEditCommand()
    dongu = QEventLoop()
    QTimer.singleShot(1500, dongu.quit)
    dongu.exec()
    sonra = QgsGeometry.unaryUnion([f.geometry() for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"])
    _ok("düğüm taşınınca izleyici ağı kendiliğinden yeniden kurdu (2 yol, 1 kavşak)",
        len(gelen) == 1 and gelen[0]["yol"] == 2 and gelen[0]["kavsak"] == 1, str(gelen))
    nokta = QgsGeometry.fromPointXY(QgsPointXY(X0 + 1450, Y0 + 518))  # kıvrık aksın 3 m kuzeyi
    _ok("platform yeni aksı izler (x = 1450'de aks 15 m kuzeye kaydı)",
        not once.contains(nokta) and sonra.contains(nokta))
    kenar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari"]
    ic = sonra.buffer(-0.1, 4)
    _ok("güncellenen ağda kavşak içinde ada kenarı kalmaz",
        sum(f.geometry().intersection(ic).length() for f in kenar) < 0.01)
    izleyici.etkin(False)
    cizgi.rollBack()
    yol_agini_guncelle()


def test_toplu(alan, cizgi):
    from pln3113_nip.algorithms.alg_mpyy_yol_platform import MpyyYolPlatformAlgorithm

    print("Birleşik şemada Yolorta'dan platform")
    _ciz(cizgi, _line((2000, 500), (2200, 500)), "BİRİNCİ DERECE YOL", SolSeritSayisi=2, SagSeritSayisi=2,
         SeritGenisligi=3.0, RefujGenisligi=2.0, SolKaldirimGenisligi=3.0, SagKaldirimGenisligi=3.0)
    once = sum(1 for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri")
    alg = MpyyYolPlatformAlgorithm()
    alg.initAlgorithm()
    ctx = QgsProcessingContext()
    ctx.setProject(QgsProject.instance())
    res = alg.run({"YOLORTA": cizgi, "DIGER": alan, "ADA": cizgi, "KALDIRIM": 0.0, "REFUJ": 0.0, "KOSE": 8.0,
                   "SADECE_EKSIK": True}, ctx, QgsProcessingFeedback())[0]
    _ok("yalnız platformsuz aks işlendi", res["URETILEN"] == 1, str(res))
    yeni = [f for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri"][once:]
    alanlar = {f["DigerYolNesneTip"]: f.geometry().area() for f in yeni}
    _ok("enkesit alanlarından: taşıt 200 x 12, refüj 200 x 2, kaldırım 200 x 6",
        abs(alanlar.get("TasitYolu", 0) - 2400) < 0.5 and abs(alanlar.get("Refuj", 0) - 400) < 0.5
        and abs(alanlar.get("Kaldirim", 0) - 1200) < 0.5, str({k: round(v, 1) for k, v in alanlar.items()}))


def test_disa_aktar(gpkg, tmpdir):
    from pln3113_nip.algorithms.alg_birlesik_disa_aktar import BirlesikDisaAktarAlgorithm
    from pln3113_nip.algorithms.alg_nip_denetim import NipDenetimAlgorithm

    print("e-Plan dışa aktarımı ve denetim")
    out = os.path.join(tmpdir, "eplan.gpkg")
    alg = BirlesikDisaAktarAlgorithm()
    alg.initAlgorithm()
    res = alg.run({"INPUT": gpkg, "OUTPUT": out}, QgsProcessingContext(), QgsProcessingFeedback())[0]
    _ok("fonksiyonsuz 1 nesne atlandı", res["ATLANAN"] == 1, str(res))

    def tablo(ad):
        return QgsVectorLayer(f"{out}|layername={ad}", ad, "ogr")
    eg = tablo("EgitimTesisAlani")
    _ok("EgitimTesisAlani: 2 nesne, Adi ve kod taşındı", eg.featureCount() == 2
        and {f["EgitimTesisTip"] for f in eg.getFeatures()} == {"EgitimAlani"}
        and {f["Adi"] for f in eg.getFeatures()} == {"Atatürk İlkokulu", "Lise"})
    yo = tablo("Yolorta")
    # X kavşağındaki iki yol ağ güncellenince düğümde dört parçaya bölündü: 4 + 1 nesne.
    _ok("Yolorta: 5 nesne (düğümden düğüme), XSD dışı alan yok", yo.featureCount() == 5
        and yo.fields().indexOf("SeritGenisligi") < 0 and yo.fields().indexOf("mpyy_tur") < 0,
        f"{yo.featureCount()} {[f.name() for f in yo.fields()]}")
    ak = tablo("AdaKenari")
    _ok("AdaKenari tek parçalı çizgi", ak.featureCount() >= 4
        and all(not f.geometry().isMultipart() for f in ak.getFeatures()))
    _ok("Gelisme Konut ve Plan Siniri aktarıldı", tablo("GelismeKonut").featureCount() == 1
        and tablo("PlanSiniri").featureCount() == 1)

    audit = NipDenetimAlgorithm()
    audit.initAlgorithm()
    b = os.path.join(tmpdir, "bulgu.gpkg")
    r = audit.run({"INPUT": gpkg, "OUTPUT": b}, QgsProcessingContext(), QgsProcessingFeedback())[0]
    bl = QgsVectorLayer(r["OUTPUT"], "b", "ogr")
    kinds = {f["kontrol"] for f in bl.getFeatures()}
    _ok("denetim birleşik şemayı okur: çakışma, plan dışı, fonksiyonsuz",
        {"çakışma", "plan sınırı dışında", "plan fonksiyonu seçilmedi"} <= kinds, str(kinds))
    del bl


def test_resmi_yolorta(tmpdir):
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers

    print("Resmî şemada Yolorta enkesit alanları")
    gpkg = os.path.join(tmpdir, "resmi.gpkg")
    create_nip_workspace(gpkg)
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()  # önceki projenin GeoPackage bağlantıları kapansın
    load_nip_layers(gpkg, project=project)
    yo = find_mpyy_layer("Yolorta", project)
    _ok("Yolorta tablosunda enkesit alanları", yo.fields().indexOf("SolKaldirimGenisligi") >= 0)
    fid = _ciz(yo, _line((0, 0), (100, 0)), None, YolTip="1DereceYol", SolSeritSayisi=2, SagSeritSayisi=2,
               SeritGenisligi=3.5, RefujGenisligi=4.0, SolKaldirimGenisligi=3.0, SagKaldirimGenisligi=3.0)
    _ok("YolGenisligi = 4 x 3,5 + 4 + 3 + 3 = 24", abs(float(yo.getFeature(fid)["YolGenisligi"]) - 24.0) < 1e-9,
        str(yo.getFeature(fid)["YolGenisligi"]))
    ikinci = _ciz(yo, _line((0, 20), (100, 20)), None, YolTip="2DereceYol", SolSeritSayisi=1, SagSeritSayisi=1,
                  SeritGenisligi=3.5, RefujGenisligi=2.0, SolKaldirimGenisligi=2.0, SagKaldirimGenisligi=2.0)
    _ok("Kontrol: 2. derece yolda refüj işaretlenir, 1. derecede işaretlenmez",
        "refüj olmaz" in _text(yo.getFeature(ikinci)["Kontrol"])
        and "refüj olmaz" not in _text(yo.getFeature(fid)["Kontrol"]),
        f"{_text(yo.getFeature(ikinci)['Kontrol'])} / {_text(yo.getFeature(fid)['Kontrol'])}")
    yv = QgsVectorLayerUtils.createFeature(yo, _line((0, 50), (100, 50)), {})
    _ok("resmî şema: yeni Yolorta varsayılan enkesitle 11 m", abs(float(yv["YolGenisligi"]) - 11.0) < 1e-9,
        str(yv["YolGenisligi"]))
    project.clear()


def test_fontlar():
    from pln3113_nip.core.eplan_fonts import eplan_fontlarini_yukle, gerekli_aileler

    print("e-Plan yazı tipleri (MPYY Studio)")
    sonuc = eplan_fontlarini_yukle()
    print("    ", sonuc)
    _ok("SLD'ler 17 e-Plan ailesine başvurur", len(gerekli_aileler()) == 17, str(gerekli_aileler()))
    _ok("MPYY Studio yazı tipi klasörü bulundu", sonuc["studio"] is not None)
    _ok("gereken aileler yüklendi", not sonuc["eksik"], str(sonuc["eksik"]))


def test_eski_wal(tmpdir):
    from pln3113_nip.core.nip_workspace import create_nip_workspace, detect_nip_schema

    print("Silinen GeoPackage'tan kalan -wal yeni veritabanını bozmaz")
    yol = os.path.join(tmpdir, "ayni_ad.gpkg")
    create_nip_workspace(yol, schema_type="mpyy_birlesik")
    # QGIS açıkken olduğu gibi: WAL kipinde yazılmış, günlüğü diske aktarılmamış bir bağlantı
    con = sqlite3.connect(yol)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA wal_autocheckpoint=0")
    for i in range(200):
        con.execute("INSERT INTO nip_fonksiyon_katalogu(anahtar) VALUES (?)", (f"eski-{i}",))
    con.commit()
    shutil.copy(yol + "-wal", yol + ".wal.yedek")
    con.close()
    os.remove(yol)
    shutil.move(yol + ".wal.yedek", yol + "-wal")  # dosya silindi, günlüğü kaldı
    create_nip_workspace(yol, schema_type="mpyy_birlesik")
    try:
        con = sqlite3.connect(f"file:{yol}?mode=ro", uri=True)
        tablolar = {r[0] for r in con.execute("SELECT table_name FROM gpkg_contents")}
        eski = con.execute("SELECT count(*) FROM nip_fonksiyon_katalogu WHERE anahtar LIKE 'eski-%'").fetchone()[0]
        con.close()
        hata = ""
    except sqlite3.DatabaseError as exc:
        tablolar, eski, hata = set(), -1, str(exc)
    _ok("aynı adla yeni veritabanı sağlam: üç katman var, eski günlük uygulanmadı",
        {"nip_alan", "nip_cizgi", "nip_nokta"} <= tablolar and eski == 0
        and detect_nip_schema(yol) == "mpyy_birlesik", hata or f"eski satır {eski}")


def run_all(tmpdir):
    test_eski_wal(tmpdir)
    gpkg, project, alan, cizgi = test_workspace(tmpdir)
    test_fonksiyon_ve_kontrol(alan, cizgi)
    test_yol(alan, cizgi)
    test_adalar(alan, cizgi)
    test_canli(alan, cizgi)
    test_toplu(alan, cizgi)
    project.clear()
    test_disa_aktar(gpkg, tmpdir)
    test_resmi_yolorta(tmpdir)
    test_fontlar()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-birlesik-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-birlesik-")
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
