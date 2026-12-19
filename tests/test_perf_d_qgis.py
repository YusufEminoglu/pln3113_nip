# -*- coding: utf-8 -*-
"""Büyük plan başarımı (D): plan bilançosu, hızlı çizim ve panelin düzenleme sonrası işleri.

- Plan bilançosu: önbellekli hesap baştan hesapla bit bit aynı (düzenleme, kayıt, geri alma, yeniden
  yükleme, planlama birimi); tek ada değişince yalnız o ada yeniden ölçülür; okuma isteği geometrisiz ve
  yalnız kayıtlı sütunlarla (Kontrol hesaplanmaz). setFlags(NoGeometry) alt küme bayrağını silmez: panelin
  Ek-2 değerleri, planlama birimi boşluğu ve e-Plan ek alan denetimi (kaynakta ve çalışırken).
- Panel: Hesapla'dan sonra art arda kayıtlarda hesap yapılmaz; son kayıttan en az 3 sn sonra ve yalnız Plan
  Çiz sayfası görünürken bir kez; sayfa ya da panel gizliyken özet eskimiş sayılır, açılınca hesaplanır.
  Ağ durumu yalnız planın yol katmanı eklenince okunur.
- Hızlı çizim: sade stil (kategorili, yalın semboller, etiket yok; usedAttributes'ta Kontrol ve
  #!allattributes!# yok); kapatınca renderer ve etiket XML'i aynen; proje kaydında dosyada tam stil;
  proje açılırken özelliği taşıyan katman tam stile döner; pafta, sürüm kaydı, e-Plan aktarımı, ada
  numarası ve düzen tasarımcısı tam stille; resmî şema.
- NIP_PERF_OLC=1 ise çizim süresi bilgi olarak yazılır (tam stil ve hızlı çizim, 1:5000 ve tam kapsam); eşik yok.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_perf_d_qgis
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_SYSTEM_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_SYSTEM_FONTS):
    os.environ.setdefault("QT_QPA_FONTDIR", _SYSTEM_FONTS)

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (QgsApplication, QgsFeature, QgsFeatureRequest, QgsGeometry, QgsPointXY,  # noqa: E402
                       QgsProject, QgsReadWriteContext, QgsRectangle, QgsVectorLayer)

_RESULTS = []
ORTA = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)"
DUSUK = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) DÜŞÜK (51-120 KİŞİ/HA)"
PARK = "PARK VE YEŞİL ALAN"
EGITIM = "EĞİTİM ALANI"
TICARET = "TİCARET ALANI"
SADE_KATMANLAR = {"SimpleFill", "SimpleLine", "SimpleMarker"}


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""), flush=True)
    _RESULTS.append(bool(condition))
    return bool(condition)


def _bos(v):
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v) in ("", "NULL", "None")


def _xml(nesne) -> str:
    from qgis.PyQt.QtXml import QDomDocument
    if nesne is None:
        return ""
    belge = QDomDocument()
    belge.appendChild(nesne.save(belge, QgsReadWriteContext()))
    return belge.toString()


def _anahtarsiz(xml: str) -> str:
    """Kural anahtarları (lejant_daralt her klonda yenisini üretir) dışında karşılaştırma için."""
    return re.sub(r'\skey="[^"]*"', "", xml)


def _stil(katman) -> tuple:
    return _xml(katman.renderer()), _xml(katman.labeling()), bool(katman.labelsEnabled())


def _kanonik(stil) -> tuple:
    """Stilin QGIS okuma-yazma biçimi. Bellekte kurulan stil ilk okumada varsayılanları da yazar
    (customdash "" -> "0", text-style stretchFactor="100"); bir okumadan sonra XML sabittir. Proje
    kaydedilip açılınca da stil bu biçime gelir."""
    from pln3113_nip.core import hizli_cizim as hc
    renderer, etiket, acik = stil
    return _xml(hc._renderer_yukle(renderer)), (_xml(hc._etiket_yukle(etiket)) if etiket else ""), acik


def _aynen(katman, asil) -> bool:
    """Katmanın stili asıl stilin okuma-yazma biçimiyle aynı ve o biçimde sabit (bir tur daha değişmez)."""
    simdi = _stil(katman)
    return simdi == _kanonik(asil) and _kanonik(simdi) == simdi


def _plan(tmpdir, ad, n=4):
    """n x n ızgara plan: konut (orta, biri YogunlukDeger'li, düşük), park, eğitim, ticaret, fonksiyonsuz
    ada, bir kavşak adası (KavsakTuru dolu: tam stilde kavşak kuralları) ve ada numaraları (etiket)."""
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.core.ada_no import etiket_kur, numarala
    from pln3113_nip.maptools.mpyy_road_tool import MpyyYolCizimAraci, adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import ARALIK, X0, Y0, _izgara
    alan, cizgi, _ = _izgara(tmpdir, ad, n)
    adalar = sorted(f.id() for f in alan.getFeatures() if not f["mpyy_tur"])
    adalara_fonksiyon_ver(ORTA, hedefler=[(alan, adalar[0:2])])
    adalara_fonksiyon_ver(ORTA, hedefler=[(alan, adalar[2:3])], ek_nitelik={"YogunlukDeger": 300.0})
    adalara_fonksiyon_ver(DUSUK, hedefler=[(alan, adalar[3:4])])
    adalara_fonksiyon_ver(PARK, hedefler=[(alan, adalar[4:5])])
    adalara_fonksiyon_ver(EGITIM, hedefler=[(alan, adalar[5:6])])
    adalara_fonksiyon_ver(TICARET, hedefler=[(alan, adalar[6:7])])
    k, _e = MpyyYolCizimAraci.katmanlari_bul()
    orta = QgsPointXY(X0 + 50 + ARALIK, Y0 + 50 + ARALIK)
    daire, _merkez = pa.donel_kavsak_adasi(k["Yolorta"], QgsPointXY(orta.x() + 4, orta.y() - 3), 4.0)
    pa.kavsak_adasi_ekle(daire, pa.DONEL_KAVSAK)
    numarala(onek="A")
    etiket_kur(alan)
    return alan, cizgi


# ---------------------------------------------------------------------------
# D1: plan bilançosu
# ---------------------------------------------------------------------------
def _ozet(b):
    return (sorted((k, tuple(v)) for k, v in b.kullanim.items()), b.yol_m2, b.ic_yol_m2, b.donati_m2, b.plan_m2,
            sorted(b.uyarilar),
            [(k.anahtar, k.fonksiyon, k.kod, k.deger, k.alan_m2, k.bolge, k.alt, k.ust, k.brut_m2, k.alt_nufus,
              k.ust_nufus, k.alt_nufus_konut, k.ust_nufus_konut, k.uyari) for k in b.konut])


class _SayanOlcer:
    """QgsDistanceArea yerine: measureArea çağrılarını sayar, gerçek ölçere iletir."""
    sayi = 0

    def __init__(self, da):
        self._da = da

    def measureArea(self, g):  # noqa: N802 - QGIS adı
        _SayanOlcer.sayi += 1
        return self._da.measureArea(g)


def test_bilanco(tmpdir):
    from pln3113_nip.core import plan_bilancosu as pb
    print("Plan bilançosu: önbellek baştan hesapla aynı, yalnız değişen nesne ölçülür")
    alan, cizgi = _plan(tmpdir, "perf_d_bilanco")

    def ayni(etiket, **kw):
        sicak = _ozet(pb.plan_bilancosu(**kw))
        pb._OLCULER.bosalt()
        taze = _ozet(pb.plan_bilancosu(**kw))
        return _ok(f"önbellekli = baştan: {etiket}", sicak == taze,
                   "" if sicak == taze else next(f"{a}"[:120] + " | " + f"{b}"[:120]
                                                  for a, b in zip(sicak, taze) if a != b))

    pb.plan_bilancosu()
    ayni("ilk")
    ayni("donatı ve yol payı kapalı", donati_dahil=False, yol_dahil=False)
    ext = alan.extent()
    birim = QgsVectorLayer(f"Polygon?crs={alan.crs().authid()}&field=ad:string", "birim", "memory")
    for x0, x1 in ((ext.xMinimum() - 10, ext.center().x()), (ext.center().x(), ext.xMaximum() + 10)):
        f = QgsFeature(birim.fields())
        f.setGeometry(QgsGeometry.fromRect(QgsRectangle(x0, ext.yMinimum() - 10, x1, ext.yMaximum() + 10)))
        birim.dataProvider().addFeature(f)
    ayni("planlama birimi", bolge_katmani=birim)
    konutlar = [f for f in alan.getFeatures() if f["mpyy_tur"] == "GelismeKonut"]
    alan.startEditing()
    alan.changeGeometry(konutlar[0].id(), QgsGeometry(konutlar[0].geometry()).buffer(-3.0, 4))
    alan.changeAttributeValue(konutlar[1].id(), alan.fields().indexOf("YogunlukDeger"), 333.0)
    ayni("düzenlemede (geometri ve yoğunluk)", bolge_katmani=birim)
    yeni = QgsFeature(alan.fields())
    yeni.setGeometry(QgsGeometry(konutlar[2].geometry()).buffer(-20.0, 4))
    for ad in ("fonksiyon", "mpyy_tur", "GelismeKonutAlaniYogunluk"):
        yeni.setAttribute(alan.fields().indexOf(ad), konutlar[2][ad])
    alan.addFeature(yeni)
    alan.deleteFeature(konutlar[3].id())
    ayni("ada eklendi ve silindi")
    alan.commitChanges()
    ayni("kaydedildi (yeni fid)", bolge_katmani=birim)
    alan.startEditing()
    alan.changeGeometry(konutlar[1].id(), QgsGeometry(konutlar[1].geometry()).buffer(-6.0, 4))
    pb.plan_bilancosu()
    alan.rollBack()
    ayni("geri alındı")
    birim.startEditing()
    bf = next(birim.getFeatures())
    birim.changeGeometry(bf.id(), QgsGeometry(bf.geometry()).buffer(120.0, 4))
    birim.commitChanges()
    ayni("birim katmanı değişti", bolge_katmani=birim)
    alan.reload()
    ayni("katman yeniden yüklendi")

    # Yalnız değişen nesne ölçülür (measureArea çağrı sayısı).
    asil = pb._olcer
    pb._olcer = lambda k, p: _SayanOlcer(asil(k, p))
    try:
        pb._OLCULER.bosalt()
        _SayanOlcer.sayi = 0
        pb.plan_bilancosu()
        soguk = _SayanOlcer.sayi
        _SayanOlcer.sayi = 0
        pb.plan_bilancosu()
        sicak = _SayanOlcer.sayi
        alan.startEditing()
        ada = next(f for f in alan.getFeatures() if f["mpyy_tur"] == "EgitimTesisAlani")
        alan.changeGeometry(ada.id(), QgsGeometry(ada.geometry()).buffer(-2.0, 4))
        _SayanOlcer.sayi = 0
        pb.plan_bilancosu()
        tek = _SayanOlcer.sayi
        alan.rollBack()
    finally:
        pb._olcer = asil
    n_ada = sum(1 for f in alan.getFeatures() if f["mpyy_tur"] != "DigerYolNesneleri")
    _ok("elipsoit alanı: soğukta her ada ve platform parçası bir kez, sıcakta hiç, tek ada değişince bir kez",
        soguk >= n_ada and sicak == 0 and tek == 1, f"soğuk {soguk}, sıcak {sicak}, tek değişiklik {tek}")
    istek = pb._istek(False).setSubsetOfAttributes([0])
    _ok("okuma isteği geometrisiz ve alt kümeli (setFlags SubsetOfAttributes'ı silmez)",
        bool(istek.flags() & QgsFeatureRequest.Flag.NoGeometry)
        and bool(istek.flags() & QgsFeatureRequest.Flag.SubsetOfAttributes))
    _geri_alma(alan)
    _alt_kume_korunur(alan)
    return alan, cizgi


def _geri_alma(alan):
    """QGIS, sağlayıcıda geometrisi NULL olan nesneye düzenlemede verilen geometrinin geri alınmasında
    geometryChanged yaymaz. Önbellekte o geometrinin alanı kalmamalı: geri alınca, yinelenince ve hiç
    ölçülmemişken (önbellek soğukken) geometri verilip geri alınınca sonuç baştan hesapla aynı."""
    from pln3113_nip.core import plan_bilancosu as pb
    alan.startEditing()
    alan.addFeature(QgsFeature(alan.fields()))  # geometrisiz, fonksiyonsuz ada
    alan.commitChanges()
    fid = next(f.id() for f in alan.getFeatures() if not f.hasGeometry())
    m = alan.extent().center()
    kare = QgsGeometry.fromRect(QgsRectangle(m.x() - 20, m.y() - 20, m.x() + 20, m.y() + 20))

    def ozetler():
        sicak = _ozet(pb.plan_bilancosu())
        pb._OLCULER.bosalt()
        taze = _ozet(pb.plan_bilancosu())
        return sicak, taze

    pb.plan_bilancosu()  # önbellekte nesne geometrisiz
    alan.startEditing()
    alan.beginEditCommand("geometri ver")  # araçlardaki gibi tek geri alma adımı (güncellemede varsayılanlar dahil)
    alan.changeGeometry(fid, kare)
    alan.endEditCommand()
    verilmis = _ozet(pb.plan_bilancosu())  # verilen geometrinin alanı önbellekte
    alan.undoStack().undo()
    geri_sicak, geri_taze = ozetler()
    alan.undoStack().redo()
    ileri_sicak, ileri_taze = ozetler()
    alan.undoStack().undo()
    pb._OLCULER.bosalt()
    alan.undoStack().redo()  # önbellek soğukken geometri verildi: ilk ölçüm düzenleme tamponundan
    pb.plan_bilancosu()
    alan.undoStack().undo()
    soguk_sicak, soguk_taze = ozetler()
    alan.rollBack()
    alan.startEditing()
    alan.deleteFeature(fid)
    alan.commitChanges()
    _ok("geometrisi dosyada NULL olan nesneye verilen geometri geri alınınca, yinelenince ve önbellek soğukken "
        "geri alınınca bilanço baştan hesapla aynı",
        verilmis != geri_taze and geri_sicak == geri_taze and ileri_sicak == ileri_taze == verilmis
        and soguk_sicak == soguk_taze == geri_taze,
        f"geri {geri_sicak == geri_taze}, yineleme {ileri_sicak == ileri_taze}, soğuk {soguk_sicak == soguk_taze}")


def _alt_kume_korunur(alan):
    """setSubsetOfAttributes/setNoAttributes'tan sonra setFlags(NoGeometry) alt küme bayrağını siler, bütün
    sütunlar (Kontrol) okunur. Panel, planlama birimi boşluğu ve e-Plan ek alan denetimi bayrağı korur."""
    from pln3113_nip.core import eplan_denetim, nip_birlesik, planlama_birimi
    kaynaklar = ("dock.py", "core/plan_bilancosu.py", "core/hizli_cizim.py", "core/planlama_birimi.py",
                 "core/eplan_denetim.py")
    tuzak = re.compile(r"(setSubsetOfAttributes\([^\n]*\)|setNoAttributes\(\))\s*\.setFlags\(")
    bulunan = []
    for ad in kaynaklar:
        satirlar = (PLUGIN_DIR / ad).read_text(encoding="utf-8").splitlines()
        for i, s in enumerate(satirlar):
            if tuzak.search(s):
                bulunan.append(f"{ad}:{i + 1}")
            m = re.match(r"\s*(\w+)\s*=\s*QgsFeatureRequest\(\)[^\n]*(setSubsetOfAttributes|setNoAttributes)", s)
            if m and any(re.search(rf"\b{m.group(1)}\.setFlags\(", t) and f"{m.group(1)}.flags()" not in t
                         for t in satirlar[i + 1:i + 4]):
                bulunan.append(f"{ad}:{i + 2}")
    istekler = []
    katmanlar = {s: nip_birlesik.birlesik_katman(s) for s in ("alan", "cizgi")}

    def kaydedici(katman):
        asil = katman.getFeatures

        def kaydet(istek=None, *a, **k):
            if isinstance(istek, QgsFeatureRequest):
                istekler.append(istek.flags())
            return asil(istek, *a, **k) if istek is not None else asil(*a, **k)
        return kaydet
    for katman in katmanlar.values():  # yalnız bu nesnelerde (sınıfın yöntemine dokunulmaz)
        katman.getFeatures = kaydedici(katman)
    try:
        planlama_birimi.varsayilan_bosluk()
        eplan_denetim._ek_alanlar(katmanlar, True, None, lambda *a, **k: None)
    finally:
        for katman in katmanlar.values():
            del katman.getFeatures
    geometrisiz = [f for f in istekler if f & QgsFeatureRequest.Flag.NoGeometry]
    _ok("setFlags tuzağı yok: geometrisiz istekler alt kümeyi korur (planlama birimi boşluğu, e-Plan ek alanları; "
        "kaynakta panel, bilanço, hızlı çizim)",
        not bulunan and geometrisiz and all(f & QgsFeatureRequest.Flag.SubsetOfAttributes for f in geometrisiz),
        f"kaynakta {bulunan}; {len(geometrisiz)} geometrisiz istek")


# ---------------------------------------------------------------------------
# D1 + D3: panel zamanlaması
# ---------------------------------------------------------------------------
def test_panel(alan):
    from pln3113_nip.core import plan_bilancosu as pb
    from pln3113_nip.maptools import yol_agi_izleyici as yai
    from pln3113_nip.tests.test_dock_qgis import Rig, pump

    print("Panel: bilanço son kayıttan 3 sn sonra, yalnız Plan Çiz görünürken")
    asil = pb.plan_bilancosu
    sayac = [0]

    def sayan(*a, **k):
        sayac[0] += 1
        return asil(*a, **k)
    pb.plan_bilancosu = sayan
    asil_ag = yai.ag_durumu
    ag = [0]

    def sayan_ag(*a, **k):
        ag[0] += 1
        return asil_ag(*a, **k)
    yai.ag_durumu = sayan_ag
    rig = Rig()
    try:
        dock = rig.dock
        plan = next(i for i in range(dock.main_stack.count()) if dock.main_stack.widget(i) is dock._plan_sayfasi)
        dock.set_page(plan)
        pump(0.1)
        dock.btn_bilanco.click()
        pump(0.1)
        ilk = sayac[0]
        yi = alan.fields().indexOf("YogunlukDeger")
        konut = next(f for f in alan.getFeatures() if f["mpyy_tur"] == "GelismeKonut")

        def kaydet(deger):
            alan.startEditing()
            alan.changeAttributeValue(konut.id(), yi, deger)
            alan.commitChanges()
        kaydet(410.0)
        pump(1.5)
        kaydet(420.0)
        pump(2.0)
        arada = sayac[0] - ilk
        pump(1.6)
        sonra = sayac[0] - ilk
        beklenen = f"{asil().ust_nufus:,.0f}".replace(",", ".")
        _ok("art arda iki kayıt: 3 sn dolmadan hesap yok, ikinci kayıttan 3 sn sonra bir kez; özet yenilendi",
            arada == 0 and sonra == 1 and beklenen in dock.lbl_bilanco.text(), f"{arada} {sonra} {beklenen}")
        dock.set_page(dock.nip_page_index)
        pump(0.1)
        once = sayac[0]
        kaydet(430.0)
        pump(3.4)
        gizli = sayac[0] - once
        eski = getattr(dock, "_bilanco_eski", False)
        dock.set_page(plan)
        pump(0.3)
        beklenen = f"{asil().ust_nufus:,.0f}".replace(",", ".")
        _ok("sayfa gizliyken hesap yok (özet eskimiş sayılır), sayfa açılınca hemen hesaplanır",
            gizli == 0 and eski and sayac[0] - once == 1 and beklenen in dock.lbl_bilanco.text(),
            f"gizli {gizli}, eski {eski}, açılınca {sayac[0] - once}")
        dock.set_page(dock.nip_page_index)
        once = sayac[0]
        kaydet(440.0)
        pump(0.5)
        dock.set_page(plan)
        pump(1.0)
        erken = sayac[0] - once
        pump(2.2)
        _ok("kayıttan hemen sonra sayfa açılırsa son kayıttan 3 sn dolunca hesaplanır",
            erken == 0 and sayac[0] - once == 1, f"{erken} {sayac[0] - once}")
        dock.hide()
        pump(0.1)
        once = sayac[0]
        kaydet(450.0)
        pump(3.4)
        kapali = sayac[0] - once
        dock.show()
        pump(0.4)
        _ok("panel kapalıyken hesap yok, açılınca hesaplanır", kapali == 0 and sayac[0] - once == 1,
            f"{kapali} {sayac[0] - once}")
        # D3: ağ durumu yalnız planın yol katmanı eklenince okunur.
        ag[0] = 0
        sonuc = QgsVectorLayer("Point?crs=EPSG:5253", "erişim sonucu", "memory")
        QgsProject.instance().addMapLayer(sonuc)
        pump(1.8)
        ilgisiz = ag[0]
        QgsProject.instance().removeMapLayer(sonuc.id())
        yol = QgsVectorLayer("LineString?crs=EPSG:5253", "Yolorta", "memory")
        yol.setCustomProperty("nip/mpyy_type", "Yolorta")  # resmî şemanın yol katmanı gibi
        QgsProject.instance().addMapLayer(yol)
        pump(1.8)
        _ok("ağ durumu: sonuç katmanı eklenince akslar okunmaz, planın yol katmanı eklenince okunur",
            ilgisiz == 0 and ag[0] == 1, f"ilgisiz {ilgisiz}, plan {ag[0]}")
        QgsProject.instance().removeMapLayer(yol.id())
    finally:
        pb.plan_bilancosu = asil
        yai.ag_durumu = asil_ag
        rig.close()
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()


# ---------------------------------------------------------------------------
# D2: hızlı çizim
# ---------------------------------------------------------------------------
def _sade_mi(katman) -> tuple:
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRenderContext
    r = katman.renderer()
    tipler = {sl.layerType() for s in r.symbols(QgsRenderContext()) for sl in s.symbolLayers()}
    kullanilan = set(r.usedAttributes(QgsRenderContext()))
    return (isinstance(r, QgsCategorizedSymbolRenderer) and tipler <= SADE_KATMANLAR
            and not katman.labelsEnabled() and "Kontrol" not in kullanilan
            and "#!allattributes!#" not in kullanilan), tipler, kullanilan


def test_hizli_cizim(tmpdir, alan, cizgi):
    from qgis.core import QgsRenderContext

    from pln3113_nip.core import hizli_cizim as hc
    from pln3113_nip.core import nip_birlesik as nb
    print("Hızlı çizim: sade stil, aynen geri dönüş")
    katmanlar = hc.plan_katmanlari()
    nokta = nb.birlesik_katman("nokta")
    asil = {k.id(): _stil(k) for k in katmanlar}
    tam_kullanilan = set(alan.renderer().usedAttributes(QgsRenderContext()))
    print(f"  [INFO] tam stil alan usedAttributes: {sorted(tam_kullanilan)[:6]}{'...' if len(tam_kullanilan) > 6 else ''}")
    n = hc.ac()
    sonuc = {k.name(): _sade_mi(k) for k in katmanlar}
    _ok("üç plan katmanı sade görünümde: kategorili, yalnız düz dolgu/çizgi/nokta, etiket yok, "
        "usedAttributes'ta Kontrol ve #!allattributes!# yok",
        n == 3 and all(s[0] for s in sonuc.values()) and all(hc.acik_mi(k) for k in katmanlar),
        "; ".join(f"{a}: {sorted(s[1])} {sorted(s[2])[:4]}" for a, s in sonuc.items() if not s[0]) or str(n))
    _ok("sözleşme özellikleri: işaret ve saklanan tam renderer XML'i (asıl XML ile aynı)",
        all(k.customProperty(hc.OZELLIK) is True or str(k.customProperty(hc.OZELLIK)).lower() == "true"
            for k in katmanlar)
        and all(k.customProperty(hc.RENDERER_OZELLIGI) == asil[k.id()][0] for k in katmanlar)
        and all(k.customProperty(hc.ETIKET_OZELLIGI) == asil[k.id()][1] for k in katmanlar))
    from qgis.core import QgsRenderContext as _Rc
    r = alan.renderer()
    ctx = _Rc()
    r.startRender(ctx, alan.fields())
    secilmemis = next(f for f in alan.getFeatures() if _bos(f["mpyy_tur"]))
    konut = next(f for f in alan.getFeatures() if f["mpyy_tur"] == "GelismeKonut")
    s1, s2 = r.symbolForFeature(secilmemis, ctx), r.symbolForFeature(konut, ctx)
    renk1 = s1.symbolLayer(0).strokeColor().name() if s1 else None
    renk2 = s2.color().name() if s2 else None
    r.stopRender(ctx)
    _ok("fonksiyonu seçilmemiş ada turuncu kesik kenarlı, gelişme konut tam stilin sarısıyla düz dolgu",
        renk1 == "#d97706" and s2 is not None and s2.color().red() > 200 and s2.color().green() > 150
        and s2.color().blue() < s2.color().green() - 40, f"{renk1} {renk2}")
    hc.ac()
    _ok("ikinci kez açmak saklanan tam stili ezmez",
        all(k.customProperty(hc.RENDERER_OZELLIGI) == asil[k.id()][0] for k in katmanlar))
    hc.kapat(daralt=False)
    _ok("kapatınca saklanan renderer ve etiket XML'i aynen geri (QGIS okuma-yazma biçimi), etiket açık bilgisi "
        "aynen; özellikler silindi",
        all(_aynen(k, asil[k.id()]) for k in katmanlar)
        and not any(k.customProperty(o) is not None for k in katmanlar for o in hc.OZELLIKLER),
        str([k.name() for k in katmanlar if not _aynen(k, asil[k.id()])]))
    from pln3113_nip.tests.test_dock_qgis import pump
    hc.ac()
    nb.lejant_daralt(alan)  # dışarıdan tam stil kuran kod (sade katmanı atlamayan bir lejant_daralt gibi)
    pump(0.2)
    sade = hc.acik_mi(alan) and _sade_mi(alan)[0]
    hc.kapat(daralt=False)
    _ok("sade görünümdeki katmana dışarıdan tam stil kurulursa o saklanır, sade görünüm geri gelir; kapatınca "
        "o stil döner", sade and _anahtarsiz(_kanonik(_stil(alan))[0]) == _anahtarsiz(_kanonik(asil[alan.id()])[0]))
    cagri = []
    asil_daralt = nb.lejant_daralt

    def daralt(katman):
        cagri.append((katman.name(), hc.acik_mi(katman)))
        return asil_daralt(katman)
    nb.lejant_daralt = daralt
    try:
        hc.ac()
        hc.kapat()
    finally:
        nb.lejant_daralt = asil_daralt
    _ok("kapatınca lejant_daralt özellik silindikten sonra çağrılır; renderer kural anahtarları dışında aynı",
        len(cagri) == 3 and not any(a for _n, a in cagri)
        and all(_anahtarsiz(_stil(k)[0]) == _anahtarsiz(asil[k.id()][0])
                and _stil(k)[1:] == _kanonik(asil[k.id()])[1:] for k in katmanlar), str(cagri))
    _ok("nokta katmanı (boş) da sade görünüme girer ve döner", nokta is not None and nokta in katmanlar)
    return asil


def _dosya_xml(yol) -> str:
    with zipfile.ZipFile(yol) as z:
        ad = next(n for n in z.namelist() if n.endswith(".qgs"))
        return z.read(ad).decode("utf-8")


def _katman_elemani(xml: str, lid: str):
    from qgis.PyQt.QtXml import QDomDocument
    belge = QDomDocument()
    belge.setContent(xml)
    dugumler = belge.elementsByTagName("maplayer")
    for i in range(dugumler.count()):
        e = dugumler.at(i).toElement()
        if e.firstChildElement("id").text() == lid:
            return e
    return None


def _eleman_stili(eleman) -> tuple:
    from qgis.core import QgsAbstractVectorLayerLabeling, QgsFeatureRenderer
    baglam = QgsReadWriteContext()
    baglam.setPathResolver(QgsProject.instance().pathResolver())
    r = QgsFeatureRenderer.load(eleman.firstChildElement("renderer-v2"), baglam)
    e = eleman.firstChildElement("labeling")
    lb = QgsAbstractVectorLayerLabeling.create(e, baglam) if not e.isNull() else None
    return _xml(r), _xml(lb), eleman.attribute("labelsEnabled") == "1"


def test_proje(tmpdir):
    from pln3113_nip.core import hizli_cizim as hc
    print("Hızlı çizim: proje kaydında tam stil, açılınca tam stil")
    proje = QgsProject.instance()
    yonetici = hc.HizliCizim()
    try:
        katmanlar = hc.plan_katmanlari()
        kimlik = {k.name(): k.id() for k in katmanlar}
        asil_kimlikli = {k.id(): _stil(k) for k in katmanlar}
        yonetici.ac()
        yol = os.path.join(tmpdir, "perf_d_hizli.qgz")
        _ok("proje yazıldı", proje.write(yol), yol)
        xml = _dosya_xml(yol)
        dosyada = {lid: _eleman_stili(_katman_elemani(xml, lid)) for lid in kimlik.values()}
        _ok("hızlı çizim açıkken kaydedilen dosyada tam stil: renderer, etiket ve etiket açık bilgisi aynen",
            all(dosyada[lid] == _kanonik(asil_kimlikli[lid]) for lid in dosyada),
            str([n for n, lid in kimlik.items() if dosyada[lid] != _kanonik(asil_kimlikli[lid])]))
        _ok("dosyada hızlı çizim özelliği ve sade stil yok; açık katmanlar sade görünümde kalır",
            "pln3113/hizli_cizim" not in xml and all(hc.acik_mi(k) for k in katmanlar))
        yonetici.kapat()
        yonetici.ac()
        _ok("kayıtlı projede anahtarı kapatıp açmak projeyi kaydedilmemiş saymaz", not proje.isDirty())
        _ok("proje yeniden açıldı", proje.read(yol))
        _ok("açılan projede katmanlar tam stilde (aynen), anahtar kapalı",
            all(_aynen(k, asil_kimlikli[k.id()]) for k in hc.plan_katmanlari()) and not yonetici.istenen
            and not any(hc.acik_mi(k) for k in hc.plan_katmanlari()),
            str([k.name() for k in hc.plan_katmanlari() if not _aynen(k, asil_kimlikli[k.id()])]))
        # Kanca olmadan (ör. eski oturum) sade görünümde kaydedilmiş proje: açılınca tam stile döner.
        yonetici.coz()
        hc.ac()
        eski = os.path.join(tmpdir, "perf_d_sade.qgz")
        proje.write(eski)
        _ok("kancasız kayıtta dosyada sade stil var (sınamanın ön koşulu)", "pln3113/hizli_cizim" in _dosya_xml(eski))
        hc.kapat()
        yonetici = hc.HizliCizim()
        proje.read(eski)
        katmanlar = hc.plan_katmanlari()
        def benzer(k):  # lejant_daralt yeni kural anahtarları üretir
            simdi, asil = _kanonik(_stil(k)), _kanonik(asil_kimlikli[k.id()])
            return _anahtarsiz(simdi[0]) == _anahtarsiz(asil[0]) and simdi[1:] == asil[1:]
        _ok("özelliği taşıyan katman proje açılınca tam stile döner (kural anahtarları dışında aynen)",
            not any(hc.acik_mi(k) for k in katmanlar) and all(benzer(k) for k in katmanlar),
            str([k.name() for k in katmanlar if hc.acik_mi(k) or not benzer(k)]))
    finally:
        yonetici.coz()


def test_tam_stil_isleri(tmpdir):
    from qgis.PyQt.QtCore import QObject, pyqtSignal
    from qgis.PyQt.QtWidgets import QFileDialog

    from pln3113_nip import dock as dock_modulu
    from pln3113_nip.core import hizli_cizim as hc
    from pln3113_nip.core import pafta, plan_surumu
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    print("Hızlı çizim: pafta, sürüm, e-Plan aktarımı, ada numarası ve düzen tasarımcısı tam stille")
    rig = Rig()
    gorulen = []

    def kaydedici(ad, asil):
        def sar(*a, **k):
            gorulen.append((ad, [hc.acik_mi(x) for x in hc.plan_katmanlari()]))
            return asil(*a, **k) if asil is not None else None
        return sar
    asil_surum, asil_pafta = plan_surumu.surum_kaydet, pafta.paftalari_disa_aktar
    asil_dizin, asil_isleme = QFileDialog.getExistingDirectory, dock_modulu.processing
    try:
        dock = rig.dock
        katmanlar = hc.plan_katmanlari()
        alan = next(k for k in katmanlar if k.customProperty("nip/birlesik") == "alan")
        alan.setLabeling(None)  # ada numarası etiketi hızlı çizim açıkken kurulacak
        alan.setLabelsEnabled(False)
        dock.chk_hizli_cizim.setChecked(True)
        pump(0.1)
        _ok("anahtar açılınca plan katmanları sade görünümde", all(hc.acik_mi(k) for k in katmanlar))
        plan_surumu.surum_kaydet = kaydedici("sürüm", asil_surum)
        pafta.paftalari_disa_aktar = kaydedici("pafta", lambda *a, **k: {"yollar": [], "kagit": (841.0, 594.0),
                                                                         "dpi": None, "mpyy": False})
        dock.chk_pafta_mpyy.setChecked(False)  # MPYY lejantı bu testin konusu değil
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: tmpdir)

        class _Isleme:
            execAlgorithmDialog = staticmethod(kaydedici("e-Plan", None))
        dock_modulu.processing = _Isleme
        yol = dock._on_surum_kaydet()
        dock._on_pafta()
        dock._on_birlesik_aktar()
        _ok("sürüm kaydı, pafta ve e-Plan aktarımı sırasında katmanlar tam stilde, sonra yine sade",
            [a for a, _d in gorulen] == ["sürüm", "pafta", "e-Plan"] and all(not any(d) for _a, d in gorulen)
            and all(hc.acik_mi(k) for k in katmanlar) and yol and os.path.exists(yol), str(gorulen))
        dock.txt_ada_onek.setText("B")
        dock._on_ada_numarala()
        saklanan = alan.customProperty(hc.ETIKET_OZELLIGI) or ""
        _ok("ada numarası etiketi tam stile eklenir (saklanan etiket, etkin); katman sade görünümde, etiket kapalı",
            'description="ADA NO"' in saklanan and hc._evet(alan.customProperty(hc.ETIKET_ACIK_OZELLIGI))
            and hc.acik_mi(alan) and not alan.labelsEnabled(), saklanan[:80])

        class _Iface(QObject):
            layoutDesignerOpened = pyqtSignal(object)
            layoutDesignerWillBeClosed = pyqtSignal(object)
        sahte = _Iface()
        tasarim = hc.HizliCizim(sahte)  # kurulurken kalan sade görünümü temizler: yeniden açılır
        tasarim.istenen = True
        hc.ac()
        sahte.layoutDesignerOpened.emit(None)
        acikken = [hc.acik_mi(k) for k in katmanlar]
        sahte.layoutDesignerWillBeClosed.emit(None)
        _ok("düzen tasarımcısı açıkken tam stil, kapanınca sade görünüm",
            not any(acikken) and all(hc.acik_mi(k) for k in katmanlar), str(acikken))
        tasarim.coz()
        dock.chk_hizli_cizim.setChecked(False)
        pump(0.1)
        etiket = alan.labeling()
        _ok("anahtar kapanınca tam stil; ada numarası etiketi etkin",
            not any(hc.acik_mi(k) for k in katmanlar) and alan.labelsEnabled() and etiket is not None)
        dock.chk_hizli_cizim.setChecked(True)
        QgsProject.instance().clear()
        pump(0.1)
        _ok("proje kapanınca anahtar kapanır", not dock.chk_hizli_cizim.isChecked())
    finally:
        plan_surumu.surum_kaydet, pafta.paftalari_disa_aktar = asil_surum, asil_pafta
        QFileDialog.getExistingDirectory, dock_modulu.processing = asil_dizin, asil_isleme
        rig.close()
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()


def test_resmi_sema(tmpdir):
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRenderContext, QgsSingleSymbolRenderer

    from pln3113_nip.core import hizli_cizim as hc
    from pln3113_nip.core.nip_workspace import SCHEMA_MPYY_117, create_nip_workspace, load_nip_layers
    print("Hızlı çizim: resmî (87 tablolu) şema")
    proje = QgsProject.instance()
    proje.clear()
    gpkg = os.path.join(tmpdir, "perf_d_resmi.gpkg")
    create_nip_workspace(gpkg, schema_type=SCHEMA_MPYY_117)
    load_nip_layers(gpkg, project=proje)
    katmanlar = hc.plan_katmanlari()
    asil = {k.id(): _stil(k) for k in katmanlar}
    t = time.perf_counter()
    n = hc.ac()
    sure = time.perf_counter() - t
    yolorta = next((k for k in katmanlar if k.customProperty("nip/mpyy_type") == "Yolorta"), None)
    tipler = set()
    for k in katmanlar:
        for s in k.renderer().symbols(QgsRenderContext()):
            tipler |= {sl.layerType() for sl in s.symbolLayers()}
    _ok("resmî şemada bütün mekânsal MPYY katmanları sade: tek sembol, Yolorta yol tipine göre; etiket yok",
        n == len(katmanlar) > 80 and isinstance(yolorta.renderer(), QgsCategorizedSymbolRenderer)
        and all(isinstance(k.renderer(), QgsSingleSymbolRenderer) for k in katmanlar if k is not yolorta)
        and tipler <= SADE_KATMANLAR and not any(k.labelsEnabled() for k in katmanlar),
        f"{n}/{len(katmanlar)} katman {sure:.2f} sn, {sorted(tipler)}")
    hc.kapat(daralt=False)
    _ok("resmî şemada kapatınca stil aynen", all(_aynen(k, asil[k.id()]) for k in katmanlar),
        str([k.name() for k in katmanlar if not _aynen(k, asil[k.id()])][:5]))
    proje.clear()


# ---------------------------------------------------------------------------
# Çizim süresi (bilgi)
# ---------------------------------------------------------------------------
def _cizim_suresi(katmanlar, kapsam, tekrar=5) -> float:
    from qgis.core import QgsMapRendererSequentialJob, QgsMapSettings
    from qgis.PyQt.QtCore import QSize
    ayar = QgsMapSettings()
    ayar.setLayers(katmanlar)
    ayar.setDestinationCrs(katmanlar[0].crs())
    ayar.setOutputSize(QSize(1600, 1000))
    ayar.setOutputDpi(96)
    ayar.setExtent(kapsam)
    sureler = []
    for _i in range(tekrar):
        is_ = QgsMapRendererSequentialJob(ayar)
        t = time.perf_counter()
        is_.start()
        is_.waitForFinished()
        sureler.append((time.perf_counter() - t) * 1000.0)
    return min(sureler)


def test_cizim_suresi(tmpdir):
    from qgis.core import QgsRectangle

    from pln3113_nip.core import hizli_cizim as hc
    print("Çizim süresi (bilgi; eşik yok)")
    _plan(tmpdir, "perf_d_cizim", 6)
    katmanlar = hc.plan_katmanlari()
    tam = QgsRectangle()
    tam.setNull()
    for k in katmanlar:
        k.updateExtents()
        if not k.extent().isNull():
            tam.combineExtentWith(k.extent())
    m = tam.center()
    g, y = 1600 / 96 * 0.0254 * 5000 / 2, 1000 / 96 * 0.0254 * 5000 / 2
    kapsamlar = {"1:5000": QgsRectangle(m.x() - g, m.y() - y, m.x() + g, m.y() + y), "tam kapsam": tam}
    for ad, kapsam in kapsamlar.items():
        _cizim_suresi(katmanlar, kapsam, 1)
        once = _cizim_suresi(katmanlar, kapsam)
        hc.ac()
        sade = _cizim_suresi(katmanlar, kapsam)
        hc.kapat(daralt=False)
        print(f"  [INFO] {ad}: tam stil {once:.1f} ms, hızlı çizim {sade:.1f} ms "
              f"({tam.width() * tam.height() / 10000:.0f} ha, en iyi 5 çizim)")


def run_all(tmpdir):
    alan, cizgi = test_bilanco(tmpdir)
    test_panel(alan)
    test_hizli_cizim(tmpdir, alan, cizgi)
    test_proje(tmpdir)
    test_tam_stil_isleri(tmpdir)
    test_resmi_sema(tmpdir)
    if os.environ.get("NIP_PERF_OLC"):  # isteğe bağlı ölçüm (küçük planda süre farkı gürültüde kalır)
        test_cizim_suresi(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-perf-d-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    sys.path.append(os.path.join(QgsApplication.prefixPath(), "python", "plugins"))
    from processing.core.Processing import Processing
    from qgis.analysis import QgsNativeAlgorithms
    QgsApplication.processingRegistry().addProvider(QgsNativeAlgorithms())
    Processing.initialize()
    from pln3113_nip.core.nip_checks import register_functions
    register_functions()
    tmpdir = tempfile.mkdtemp(prefix="nip-perf-d-")
    started = time.monotonic()
    try:
        ok = run_all(tmpdir)
    except Exception:
        import traceback
        traceback.print_exc()
        ok = False
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"  {time.monotonic() - started:.0f} s - {'PASS' if ok else 'FAIL'}")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()
