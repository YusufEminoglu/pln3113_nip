# -*- coding: utf-8 -*-
"""QGIS testleri: büyük planda çizim başına iş (stil, lejant, varsayılanlar) yapısal olarak sınırlı.

- Plan katmanlarının stilleri "bütün öznitelikler"i istemez: çizim ve yakalama dizini Kontrol
  sanal alanını hesaplatmaz (kavşak adası süzgeçleri doğrudan alan başvurusu).
- KavsakTuru alanı olmayan planda sonuç aynı (pasif yeşil alan kendi satırında); eski sürümün
  kaydettiği resmî şema stili yüklenirken yenilenir.
- Lejant daraltma Kontrol'ü hesaplatmaz; kullanılan kurallar değişmediyse stile dokunmaz;
  lejantta kapatılan kural sonraki daraltmada eskisi gibi açılır; son düzenleme tarihi değişimi
  zamanlayıcıyı başlatmaz, toplu yazım bitince bir kez çalışır.
- Güncellenen varsayılanlar QGIS'in kendi yoluyla; tür ve kod ifadeleri 1.13'tekilerle aynı değeri verir,
  boş kod alanları her düzenlemede "değişti" diye yeniden yazılmaz.
- Hızlı çizimde ilk kez çizilen tür saklanan tam stile girer: proje kaydında, yeniden açınca, pafta ve
  kapatınca çizilir; proje okununca lejant izlenir.
- Eklenti kaldırılınca lejant izleme bağlantıları çözülür.
- Yol genişlik sembolü ve yazıları 1:15.000'den uzakta çizilmez; 1:10.000 ve yakında aynı.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_perf_a1_qgis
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
    QgsExpression,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsRenderContext,
    QgsRuleBasedLabeling,
    QgsRuleBasedRenderer,
    QgsVectorLayer,
    QgsVectorLayerUtils,
    qgsfunction,
)
from qgis.PyQt.QtCore import QEventLoop, QTimer  # noqa: E402

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0
ALL = QgsFeatureRequest.ALL_ATTRIBUTES
SAYAC = {"kontrol": 0}


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


@qgsfunction(args="auto", group="PLN3113 NİP test", handlesnull=True, referenced_columns=[])
def perf_a1_say(deger, feature, parent):
    SAYAC["kontrol"] += 1
    return deger


def _bekle(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _kare(x, y, b=50.0):
    g = QgsGeometry.fromRect(QgsRectangle(X0 + x, Y0 + y, X0 + x + b, Y0 + y + b))
    g.convertToMultiType()
    return g


def _ekle(layer, geom, fonksiyon=None, **nitelik):
    alanlar = layer.fields()
    degerler = {alanlar.indexOf("fonksiyon"): fonksiyon} if fonksiyon else {}
    degerler.update({alanlar.indexOf(k): v for k, v in nitelik.items() if alanlar.indexOf(k) >= 0})
    f = QgsVectorLayerUtils.createFeature(layer, geom, degerler)
    if not layer.isEditable():
        layer.startEditing()
    layer.addFeature(f)
    layer.commitChanges()
    return max(x.id() for x in layer.getFeatures(QgsFeatureRequest().setNoAttributes()))


def _kontrolu_say(layer):
    """Kontrol sanal alanını sayan sarmalayıcı (hesaplandıkça SAYAC artar)."""
    i = layer.fields().indexOf("Kontrol")
    layer.updateExpressionField(i, f"perf_a1_say({layer.expressionField(i)})")


def _plan(tmpdir, ad):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.nip_workspace import create_nip_workspace, load_nip_layers
    project = QgsProject.instance()
    project.clear()
    gpkg = os.path.join(tmpdir, f"{ad}.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_birlesik")
    load_nip_layers(gpkg, project=project)
    return project, nb.birlesik_katman("alan", project), nb.birlesik_katman("cizgi", project)


def test_tum_oznitelik_yok(tmpdir):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core import plan_araclari as pa

    print("Stiller bütün öznitelikleri istemez")
    for sinif in ("alan", "cizgi", "nokta"):
        kullanilan = nb.tam_renderer(sinif).usedAttributes(QgsRenderContext())
        _ok(f"tam stil ({sinif}): usedAttributes içinde '#!allattributes!#' yok", ALL not in kullanilan,
            str(sorted(kullanilan)[:8]))
    project, alan, cizgi = _plan(tmpdir, "tum")
    _ekle(alan, _kare(0, 0), "PASİF YEŞİL ALAN")
    _ekle(alan, _kare(100, 0), "EĞİTİM ALANI", Adi="Okul")
    pa.kavsak_adasi_ekle(_kare(200, 0, 10), pa.DONEL_KAVSAK, project, oy=False)
    _ekle(cizgi, QgsGeometry.fromPolylineXY([QgsPointXY(X0, Y0 + 300), QgsPointXY(X0 + 200, Y0 + 300)]),
          "İKİNCİ DERECE YOL", SembolKonumu=0.5)
    nb.lejant_daralt(alan)
    nb.lejant_daralt(cizgi)
    etiketler = [r.label() for r in alan.renderer().rootRule().descendants()]
    _ok("kavşak adası ve pasif yeşil alan ayrı satırlar", "DÖNEL KAVŞAK ORTA ADASI" in etiketler
        and "PASİF YEŞİL ALAN" in etiketler, str(etiketler))
    for lyr in (alan, cizgi, nb.birlesik_katman("nokta", project)):
        kullanilan = lyr.renderer().usedAttributes(QgsRenderContext())
        _ok(f"{lyr.name()}: katman stilinin usedAttributes içinde '#!allattributes!#' yok", ALL not in kullanilan,
            str(sorted(kullanilan)[:8]))
        ctx = QgsRenderContext()
        alanlar = set()
        if lyr.labelsEnabled() and isinstance(lyr.labeling(), QgsRuleBasedLabeling):
            for kural in lyr.labeling().rootRule().descendants():
                if kural.settings() is not None:
                    alanlar |= set(kural.settings().referencedFields(ctx))
                if kural.filterExpression():
                    alanlar |= set(QgsExpression(kural.filterExpression()).referencedColumns())
        _ok(f"{lyr.name()}: etiketler bütün öznitelikleri istemez", ALL not in alanlar, str(sorted(alanlar)[:8]))

    # Çizim (yakalama dizini de aynı isteği kullanır) Kontrol'ü hesaplatmaz.
    from qgis.core import QgsMapRendererCustomPainterJob, QgsMapSettings
    from qgis.PyQt.QtCore import QSize
    from qgis.PyQt.QtGui import QColor, QImage, QPainter
    _kontrolu_say(alan)
    ayar = QgsMapSettings()
    ayar.setLayers([cizgi, alan])
    ayar.setDestinationCrs(alan.crs())
    ayar.setExtent(alan.extent())
    ayar.setOutputSize(QSize(400, 300))
    resim = QImage(ayar.outputSize(), QImage.Format.Format_ARGB32_Premultiplied)
    resim.fill(QColor("white"))
    boya = QPainter(resim)
    SAYAC["kontrol"] = 0
    QgsMapRendererCustomPainterJob(ayar, boya).renderSynchronously()
    boya.end()
    _ok("alan katmanı çizilirken Kontrol hesaplanmaz", SAYAC["kontrol"] == 0, f"{SAYAC['kontrol']} kez")

    # Eski sürümün kaydettiği stil (resmî şema): yüklenirken doğrudan başvuruya çevrilir.
    eski = QgsRuleBasedRenderer(QgsRuleBasedRenderer.Rule(None))
    eski.rootRule().appendChild(QgsRuleBasedRenderer.Rule(
        None, 0, 0, f"(YesilTip = 'PasifYesilAlan') AND {nb._ESKI_KAVSAK_TURU} = 'Damla adası'", "x"))
    once = ALL in eski.usedAttributes(QgsRenderContext())
    _ok("eski kavşak süzgeci yenilenir: bütün öznitelik isteği kalkar",
        once and nb.kavsak_suzgeclerini_yenile(eski) == 1 and ALL not in eski.usedAttributes(QgsRenderContext()))
    project.clear()


def test_resmi_sema(tmpdir):
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    print("Resmî şema: AcikYesilAlan stili bütün öznitelikleri istemez")
    project = QgsProject.instance()
    project.clear()
    gpkg = os.path.join(tmpdir, "resmi.gpkg")
    create_nip_workspace(gpkg, schema_type="mpyy_117")
    load_nip_layers(gpkg, project=project)
    yesil = find_mpyy_layer("AcikYesilAlan", project)
    kullanilan = yesil.renderer().usedAttributes(QgsRenderContext())
    etiketler = [r.label() for r in yesil.renderer().rootRule().descendants()]
    _ok("AcikYesilAlan: kavşak adası satırları var, '#!allattributes!#' yok",
        ALL not in kullanilan and "DÖNEL KAVŞAK ORTA ADASI" in etiketler, str(sorted(kullanilan)))
    hepsi = [lyr.name() for lyr in project.mapLayers().values() if isinstance(lyr, QgsVectorLayer)
             and lyr.isSpatial() and lyr.renderer() is not None
             and ALL in lyr.renderer().usedAttributes(QgsRenderContext())]
    _ok("resmî şemanın hiçbir katman stili bütün öznitelikleri istemez", not hepsi, str(hepsi))
    project.clear()


def test_kavsak_alani_yok(tmpdir):
    from pln3113_nip.core import nip_birlesik as nb
    print("KavsakTuru alanı olmayan plan: sonuç aynı")
    project, alan, _cizgi = _plan(tmpdir, "alansiz")
    pasif = _ekle(alan, _kare(0, 0), "PASİF YEŞİL ALAN")
    _ok("katmanda KavsakTuru alanı yok", alan.fields().indexOf("KavsakTuru") < 0)
    nb.lejant_daralt(alan)
    ust = [r for r in alan.renderer().rootRule().children() if "AcikYesilAlan" in r.filterExpression()]
    satirlar = [c.label() for c in ust[0].children()] if ust else []
    _ok("tek pasif yeşil alan lejantta kendi satırında (kavşak satırı yok)", satirlar == ["PASİF YEŞİL ALAN"],
        str(satirlar))
    r = alan.renderer()
    ctx = QgsRenderContext()
    r.startRender(ctx, alan.fields())
    f = alan.getFeature(pasif)
    anahtarlar = r.legendKeysForFeature(f, ctx)
    etiket = {k.ruleKey(): k.label() for k in r.rootRule().descendants()}
    ciziliyor = r.willRenderFeature(f, ctx)
    r.stopRender(ctx)
    _ok("pasif yeşil alan çizilir, kendi kuralıyla", ciziliyor and "PASİF YEŞİL ALAN" in
        [etiket.get(k) for k in anahtarlar], str([etiket.get(k) for k in anahtarlar]))
    project.clear()


def test_lejant(tmpdir):
    from pln3113_nip.core import mpyy_road
    from pln3113_nip.core import nip_birlesik as nb
    print("Lejant daraltma: okunan sütunlar, dokunmama, taslak kipi, zamanlayıcı")
    project, alan, _cizgi = _plan(tmpdir, "lejant")
    egitim = _ekle(alan, _kare(0, 0), "EĞİTİM ALANI", Adi="Okul")
    _ekle(alan, _kare(100, 0), "PARK VE YEŞİL ALAN")
    _kontrolu_say(alan)
    degisim = []
    alan.rendererChanged.connect(lambda: degisim.append(1))
    SAYAC["kontrol"] = 0
    n = nb.lejant_daralt(alan)
    _ok("lejant daraltma Kontrol'ü hesaplatmaz", SAYAC["kontrol"] == 0 and n == 2, f"{SAYAC['kontrol']} kez, {n} tür")
    degisim.clear()
    nb.lejant_daralt(alan)
    _ok("kullanılan kurallar aynıysa stile dokunulmaz (yeniden çizim, yakalama dizini korunur)", not degisim)
    _ekle(alan, _kare(200, 0), "TİCARET ALANI")
    degisim.clear()
    nb.lejant_daralt(alan)
    turler = sorted(r.label() for r in alan.renderer().rootRule().children())
    _ok("yeni tür çizilince stil bir kez yenilenir, yeni satır gelir", len(degisim) == 1 and len(turler) == 3,
        f"{len(degisim)} {turler}")
    # Lejantta kapatılan kural (QGIS: kural pasif, styleChanged) sonraki daraltmada eskisi gibi açılır.
    kural = alan.renderer().rootRule().children()[0]
    alan.renderer().checkLegendSymbolItem(kural.ruleKey(), False)
    alan.emitStyleChanged()
    nb.lejant_daralt(alan)
    _ok("lejantta kapatılan kural sonraki daraltmada açılır (eskisi gibi)",
        all(r.active() for r in alan.renderer().rootRule().descendants()))

    # Taslak (hızlı çizim) kipi: geçici stile dokunulmaz
    from qgis.core import QgsSingleSymbolRenderer, QgsFillSymbol
    alan.setCustomProperty(nb.HIZLI_CIZIM, True)
    alan.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple({})))
    _ekle(alan, _kare(300, 0), "SAĞLIK ALANI")
    sonuc = nb.lejant_daralt(alan)
    _bekle(700)
    _ok("hızlı çizimdeki katmanın sade stiline dokunulmaz, daraltılmış stil özelliğe yazılır", sonuc == 4
        and isinstance(alan.renderer(), QgsSingleSymbolRenderer)
        and "'SaglikTesisAlani'" in (alan.customProperty(nb.HIZLI_CIZIM_STILI) or ""))
    alan.removeCustomProperty(nb.HIZLI_CIZIM)
    alan.removeCustomProperty(nb.HIZLI_CIZIM_STILI)
    nb.lejant_daralt(alan)
    _ok("taslak kipi bitince daraltma tam stile döner", isinstance(alan.renderer(), QgsRuleBasedRenderer)
        and len(alan.renderer().rootRule().children()) == 4)

    # Zamanlayıcı: son düzenleme tarihi değişimi başlatmaz, tür değişimi başlatır
    zaman = nb._LEJANT_ZAMANLAYICI[alan.id()]
    alan.startEditing()
    zaman.stop()
    alan.changeAttributeValue(egitim, alan.fields().indexOf("Adi"), "Lise", None, True)
    _ok("lejantı değiştiremeyen alan (Adi) zamanlayıcıyı başlatmaz", not zaman.isActive())
    alan.changeAttributeValue(egitim, alan.fields().indexOf("mpyy_tur"), "SaglikTesisAlani", None, True)
    _ok("tür değişimi zamanlayıcıyı başlatır", zaman.isActive())
    alan.rollBack()
    zaman.stop()
    calisma = []
    asil = nb.lejant_daralt

    def sayan(katman, *a, **k):
        calisma.append(katman.id())
        return asil(katman, *a, **k)
    nb.lejant_daralt = sayan
    try:
        with mpyy_road.toplu_duzenleme([alan]):
            alan.startEditing()
            zaman.start()
            _bekle(800)
            ara = len(calisma)
            alan.rollBack()
        _bekle(800)
    finally:
        nb.lejant_daralt = asil
    _ok("toplu yazım sürerken beklenir, bitince bir kez çalışır", ara == 0 and len(calisma) == 1,
        f"arada {ara}, sonra {len(calisma)}")
    project.clear()


def _guncellenen(layer):
    return sorted(layer.fields().at(i).name() for i in range(layer.fields().count())
                  if layer.defaultValueDefinition(i).isValid() and layer.defaultValueDefinition(i).applyOnUpdate())


def _bos(v):
    return v is None or v == "" or (hasattr(v, "isNull") and v.isNull())


def _eski_ifade(ifade: str) -> str | None:
    """1.13'teki varsayılan ifadesi (tür: attribute(...); kod: coalesce(map_get(...), "X")); karşılaştırma için."""
    import re
    m = re.fullmatch(r"with_variable\('nip_tur', (.*), if\(@nip_tur IS NULL AND (\"[^\"]+\") IS NULL, \2, @nip_tur\)\)",
                     ifade, re.S)
    if m:
        return m.group(1)
    m = re.fullmatch(r"with_variable\('nip_kod', (.*), if\(@nip_kod IS NULL, (\"[^\"]+\"), @nip_kod\)\)", ifade, re.S)
    if m:
        return f"coalesce({m.group(1)}, {m.group(2)})"
    return None


def test_varsayilanlar(tmpdir):
    from qgis.core import QgsExpressionContext, QgsExpressionContextUtils
    print("Güncellemede uygulanan varsayılanlar: QGIS'in kendi yolu; boş kod alanı yeniden yazılmaz, değerler aynı")
    project, alan, _cizgi = _plan(tmpdir, "varsayilan")
    a = _ekle(alan, _kare(0, 0), "EĞİTİM ALANI", Adi="Okul")
    b = _ekle(alan, _kare(100, 0), "PARK VE YEŞİL ALAN")
    c = _ekle(alan, _kare(200, 0))
    alan.dataProvider().changeAttributeValues({b: {alan.fields().indexOf("YesilTip"): "PasifYesilAlan",
                                                   alan.fields().indexOf("EgitimTesisTip"): "EgitimAlani"}})
    guncellenen = _guncellenen(alan)
    # Tür ve kod ifadeleri 1.13'tekilerle aynı değeri verir (yalnız boş değer alanın kendi boş değeri)
    ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(alan))
    karsilastirilan = farkli = 0
    for fid in (a, b, c):
        f = alan.getFeature(fid)
        for i in range(alan.fields().count()):
            tanim = alan.defaultValueDefinition(i)
            eski = _eski_ifade(tanim.expression()) if tanim.isValid() and tanim.applyOnUpdate() else None
            if eski is None:
                continue
            ctx.setFeature(f)
            yeni_deger = alan.defaultValue(i, f, ctx)
            e = QgsExpression(eski)
            e.prepare(ctx)
            eski_deger = e.evaluate(ctx)
            karsilastirilan += 1
            if not ((_bos(yeni_deger) and _bos(eski_deger)) or yeni_deger == eski_deger):
                farkli += 1
    # Tür ifadesi 1.15.5'ten beri 1.13 biçiminde değildir (fonksiyon boşalınca tür de temizlenir, katalog yoksa tür
    # korunur): karşılaştırma dışındadır. Kod alanlarının hepsi (son_tarih ve tür dışındaki her alan) karşılaştırılır.
    _ok("kod varsayılanları 1.13 ifadeleriyle aynı değeri verir (3 nesne: tutarlı, tutarsız, fonksiyonsuz)",
        karsilastirilan == 3 * (len(guncellenen) - 2) and farkli == 0, f"{karsilastirilan} karşılaştırma, {farkli} farklı")

    _kontrolu_say(alan)
    alan.startEditing()
    sinyal = []
    alan.attributeValueChanged.connect(lambda fid_, i, v: sinyal.append((fid_, alan.fields().at(i).name())))

    def tasi(fid, dx=1.0):
        g = QgsGeometry(next(alan.getFeatures(QgsFeatureRequest(fid).setNoAttributes())).geometry())
        v = g.vertexAt(0)
        g.moveVertex(v.x() + dx, v.y(), 0)
        g.moveVertex(v.x() + dx, v.y(), len(list(g.vertices())) - 1)
        SAYAC["kontrol"] = 0
        alan.beginEditCommand("Moved vertex")
        alan.changeGeometry(fid, g)
        alan.endEditCommand()
        return SAYAC["kontrol"]

    once = alan.getFeature(a)["son_tarih"]
    sinyal.clear()
    k = tasi(a)
    _ok("düğüm taşıma: QGIS'in kendi yolu (1 + 39 okuma), yalnız son düzenleme tarihi yazılır",
        sinyal == [(a, "son_tarih")] and k == 1 + len(guncellenen) and alan.getFeature(a)["son_tarih"] != once,
        f"{sinyal[:4]} kontrol={k}")
    _ok("geri alma adımında 2 alt adım (eskiden boş alanlarla 38)",
        alan.undoStack().command(alan.undoStack().count() - 1).childCount() == 2)
    alan.undoStack().undo()
    _ok("geri alındı: son düzenleme tarihi eski, bekleyen değişiklik yok", alan.getFeature(a)["son_tarih"] == once
        and not alan.editBuffer().changedAttributeValues())
    alan.undoStack().redo()
    sinyal.clear()
    tasi(c)
    _ok("fonksiyonsuz nesnede de yalnız tarih", sinyal == [(c, "son_tarih")], str(sinyal[:4]))
    sinyal.clear()
    tasi(b)
    fb = alan.getFeature(b)
    _ok("tutarsız kod düzenlemede fonksiyona döner, fonksiyonun belirlemediği kod korunur (eskisi gibi)",
        fb["YesilTip"] == "ParkVeYesilAlan" and fb["EgitimTesisTip"] == "EgitimAlani"
        and sorted(n for _f, n in sinyal) == ["YesilTip", "son_tarih"], f"{fb['YesilTip']} {sinyal}")
    alan.beginEditCommand("Fonksiyon")
    alan.changeAttributeValues(a, {alan.fields().indexOf("fonksiyon"): "PARK VE YEŞİL ALAN",
                                   alan.fields().indexOf("ust_grup"): "ALAN KULLANIMLARI"})
    alan.endEditCommand()
    fa = alan.getFeature(a)
    _ok("fonksiyon değişince tür ve kod gelir, eski kod korunur (eskisi gibi)",
        fa["mpyy_tur"] == "AcikYesilAlan" and fa["YesilTip"] == "ParkVeYesilAlan" and fa["EgitimTesisTip"] == "EgitimAlani",
        f"{fa['mpyy_tur']} {fa['YesilTip']} {fa['EgitimTesisTip']}")
    alan.changeAttributeValue(a, alan.fields().indexOf("fonksiyon"), None)
    _ok("fonksiyon silinince tür boşalır (eskisi gibi)", _bos(alan.getFeature(a)["mpyy_tur"]))
    alan.rollBack()
    _ok("varsayılanlar QGIS'te açık kalır (adım yazıcısı yok)", _guncellenen(alan) == guncellenen)
    project.clear()


def _cizilen_turler(layer):
    ctx = QgsRenderContext()
    r = layer.renderer().clone()
    r.startRender(ctx, layer.fields())
    out = {}
    for f in layer.getFeatures():
        ctx.expressionContext().setFeature(f)
        out[f["mpyy_tur"]] = r.willRenderFeature(f, ctx)
    r.stopRender(ctx)
    return out


def test_hizli_cizim(tmpdir):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core import pafta as pf
    from pln3113_nip.core.hizli_cizim import RENDERER_OZELLIGI, HizliCizim
    print("Hızlı çizim: ilk kez çizilen tür saklanan tam stilde; proje kaydı, yeniden açma, pafta")
    project, alan, _cizgi = _plan(tmpdir, "hizli")
    _ekle(alan, _kare(0, 0), "EĞİTİM ALANI", Adi="Okul")
    _ekle(alan, _kare(-200, -200, 600), "PLAN ONAMA SINIRI", PlanAdi="Deneme", Pin=1.0)
    _bekle(700)
    yonetici1 = HizliCizim(None, None, project)
    _ok("hızlı çizim açıldı", yonetici1.ac() == 3 and nb.hizli_cizimde(alan))
    sade = nb._stil_adresi(alan)
    _ekle(alan, _kare(200, 0), "PARK VE YEŞİL ALAN")
    _bekle(700)
    _ok("hızlı çizimde sade stile dokunulmaz", nb._stil_adresi(alan) == sade)
    _ok("ilk kez çizilen tür saklanan tam stilde (lejant_daralt özelliğe yazar)",
        "'AcikYesilAlan'" in (alan.customProperty(RENDERER_OZELLIGI) or ""))
    # Zamanlayıcı beklemeden kaydedilse de (yazımdan önce güncellenir)
    _ekle(alan, _kare(300, 0), "SAĞLIK ALANI")
    qgs = os.path.join(tmpdir, "hizli.qgs")
    _ok("proje kaydedildi", project.write(qgs))
    project.clear()
    project.read(qgs)
    alan = nb.birlesik_katman("alan", project)
    turler = _cizilen_turler(alan)
    etiketler = [r.label() for r in alan.renderer().rootRule().children()]
    _ok("yeniden açılınca hızlı çizimde çizilen türler çizilir ve lejantta",
        turler.get("AcikYesilAlan") and turler.get("SaglikTesisAlani") and turler.get("EgitimTesisAlani")
        and "AÇIK VE YEŞİL ALANLAR" in etiketler and "SAĞLIK ALANI" in etiketler, f"{turler} {etiketler}")
    _ok("proje okununca lejant izlenir", alan.id() in nb._LEJANT_ZAMANLAYICI)
    _ekle(alan, _kare(400, 0), "TİCARET ALANI")
    _bekle(700)
    _ok("yeniden açılan projede yeni tür lejanta girer", _cizilen_turler(alan).get("KentselCalisma") is True)

    # Hızlı çizimde yeni tür, tam stille pafta
    yonetici1.coz()
    yonetici = HizliCizim(None, None, project)
    yonetici.ac()
    _ekle(alan, _kare(0, 200), "SPOR ALANI")
    with yonetici.tam_stille():
        tam_turler = _cizilen_turler(alan)
        kapsam = pf.pafta_alani(project)
        duzen = pf.pafta_duzeni(project, pf.paftalar(kapsam, 5000, "A3", yatay=False)[0], 5000, "A3", yatay=False)
        leg = pf.lejant_ogesi(duzen)
        leg.updateFilterByMap(False)
        model = leg.model()
        yazilar = [n.data(0) for nl in model.rootGroup().findLayers() for n in model.layerLegendNodes(nl)]
    _ok("hızlı çizimde çizilen tür tam stille paftada çizilir ve lejantında",
        tam_turler.get("SosyalKulturelAlan") is True and any("SPOR ALANI" in (y or "") for y in yazilar),
        f"{tam_turler} {[y for y in yazilar if y][:12]}")
    _ok("pafta bitince sade görünüme dönülür", nb.hizli_cizimde(alan))
    yonetici.kapat()
    yonetici.coz()
    _ok("hızlı çizim kapanınca tam stil güncel", _cizilen_turler(alan).get("SosyalKulturelAlan") is True
        and not nb.hizli_cizimde(alan))
    project.clear()


def test_baglantilar(tmpdir):
    from pln3113_nip.core import nip_birlesik as nb
    print("Eklenti kaldırılınca lejant izleme bağlantıları çözülür")
    project, alan, _cizgi = _plan(tmpdir, "baglanti")
    _ok("yükleyici lejantı izler", alan.id() in nb._LEJANT_ZAMANLAYICI and nb._BAGLAR)
    gercek = sys.modules[nb.__name__]
    sys.modules[nb.__name__] = type(sys)("yerine")  # eklenti kaldırıldı: modül artık sys.modules'ta değil
    try:
        nb._LEJANT_ZAMANLAYICI[alan.id()].start()
        _bekle(700)
        cozuldu = not nb._BAGLAR and not nb._LEJANT_ZAMANLAYICI
    finally:
        sys.modules[nb.__name__] = gercek
    _ok("eski modülün yuvası bağlantıları kendisi çözer (paketi yeniden yüklemez)", cozuldu)
    nb.lejanti_izle(alan)
    nb.baglantilari_coz()
    degisim = []
    alan.rendererChanged.connect(lambda: degisim.append(1))
    _ekle(alan, _kare(0, 0), "TİCARET ALANI")
    _bekle(700)
    _ok("baglantilari_coz sonrası katman sinyalleri lejantı tetiklemez", not degisim and not nb._BAGLAR
        and not nb._LEJANT_ZAMANLAYICI)
    project.clear()


def test_genislik_sembolu_olcegi():
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.yol_genislik_sembolu import EN_UZAK_OLCEK, SEMBOL_ETIKETI, etiket_kurallari
    print("Yol genişlik sembolü: 1:15.000'den uzakta çizilmez, 1:10.000 ve yakında aynı")
    kural = next(r for r in nb.tam_renderer("cizgi").rootRule().children() if r.label() == SEMBOL_ETIKETI)
    _ok("sembol kuralı 1:1000, 1:5000 ve 1:10.000'de etkin, 1:20.000'de değil",
        kural.isScaleOK(1000) and kural.isScaleOK(5000) and kural.isScaleOK(10000) and not kural.isScaleOK(20000),
        f"{kural.minimumScale()} {kural.maximumScale()}")
    etiketler = etiket_kurallari("\"mpyy_tur\" = 'Yolorta'")
    _ok("sembol yazıları aynı ölçek sınırında", all(e.minimumScale() == EN_UZAK_OLCEK and e.maximumScale() == 0
                                                     for e in etiketler))
    kullanilan = kural.symbol().usedAttributes(QgsRenderContext())
    _ok("sembolün geometri üreticileri bütün öznitelikleri istemez", ALL not in kullanilan, str(sorted(kullanilan)))


def run_all(tmpdir):
    test_tum_oznitelik_yok(tmpdir)
    test_resmi_sema(tmpdir)
    test_kavsak_alani_yok(tmpdir)
    test_lejant(tmpdir)
    test_varsayilanlar(tmpdir)
    test_hizli_cizim(tmpdir)
    test_genislik_sembolu_olcegi()
    test_baglantilar(tmpdir)
    QgsProject.instance().clear()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-perf-a1-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-perf-a1-")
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
