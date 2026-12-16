# -*- coding: utf-8 -*-
"""QGIS testi: Veritabanını onar ve içe aktar (core.plan_onar, maptools.plan_onar_penceresi).

Kurgu: öğrencinin birleşik planı (1/5.000) bozulmuş:
- iki ada kenarı yol ortasına dönmüş (sahte aks), bir ada kenarına yol fonksiyonu yazılmış;
- kendini kesen ada, birebir iki kez çizilmiş ada, aynı yere iki kez çizilmiş aks (şeridi farklı);
- QGIS birleştirme kalıntısı ``layer`` sütunu; türü boşalmış iki ada (biri eski katalog adıyla);
- mpyy_metadata'da ölçek sütunu yok (1.15.4 öncesi dosya).
Onarım yeni dosyaya yazılır, kaynak değişmez; birleşik -> resmî ve resmî -> birleşik dönüşümü sınanır;
yüklenen plan boş veritabanıyla aynı grup ve katman adlarını taşır.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_plan_onar_qgis
"""
from __future__ import annotations

import hashlib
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

from qgis.core import QgsApplication, QgsProject, QgsVectorLayer  # noqa: E402

from pln3113_nip.tests.test_plan_birlestir_qgis import _fonk, _kutu, _line, _plan, _poly  # noqa: E402

_RESULTS = []


def _ok(name, condition, detail=""):
    print(f"  [{'PASS' if condition else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _ozet(yol):
    return hashlib.sha256(Path(yol).read_bytes()).hexdigest()


def _katman_agaci(project):
    """Projedeki grup -> katman adları (sıra korunur)."""
    out = []

    def gez(dugum, yol):
        for c in dugum.children():
            if hasattr(c, "layer"):
                out.append((yol, c.name()))
            else:
                gez(c, yol + (c.name(),))
    gez(project.layerTreeRoot(), ())
    return out


def run_all(tmp):
    from pln3113_nip.core import plan_birlestir as pb
    from pln3113_nip.core import plan_onar as po
    from pln3113_nip.core.nip_workspace import (SCHEMA_BIRLESIK, SCHEMA_MPYY_117, create_nip_workspace,
                                                detect_nip_schema, load_nip_layers)
    from pln3113_nip.core.plan_denetimi import HATA
    from pln3113_nip.core.plan_olcegi import gpkg_kayitli_olcek

    yol2, konut, sinir = "İKİNCİ DERECE YOL", _fonk("alan", "GelismeKonut"), _fonk("alan", "PlanSiniri")
    egitim = _fonk("alan", "EgitimTesisAlani")

    def ciz(alan, cizgi, ekle):
        ekle(cizgi, _line([(-50, 100), (300, 100)]), {"fonksiyon": yol2})
        ekle(cizgi, _line([(150, -50), (150, 300)]), {"fonksiyon": yol2})
        ekle(alan, _kutu(-60, -60, 300, 320), {"fonksiyon": sinir})
        ekle(alan, _kutu(10, 120, 130, 220), {"fonksiyon": konut, "AdaNo": "101"})
        ekle(alan, _kutu(170, 120, 290, 220), {"fonksiyon": egitim, "AdaNo": "102"})
        ekle(alan, _kutu(10, 10, 130, 80), {"fonksiyon": konut, "AdaNo": "103"})
        ekle(alan, _kutu(10, 10, 130, 80), {"fonksiyon": konut, "AdaNo": "103"})  # birebir kopya
        ekle(alan, _poly([(170, 10), (290, 80), (290, 10), (170, 80)]), {"fonksiyon": konut})  # kendini kesen

    kaynak = _plan(tmp, "ogrenci", ciz)

    print("Dosyayı bozma")
    cizgi = QgsVectorLayer(f"{kaynak}|layername=nip_cizgi", "c", "ogr")
    i_t, i_f = cizgi.fields().indexOf("mpyy_tur"), cizgi.fields().indexOf("fonksiyon")
    kenar = [f for f in cizgi.getFeatures() if f["mpyy_tur"] == "AdaKenari"]
    cizgi.dataProvider().changeAttributeValues({kenar[0].id(): {i_t: "Yolorta", i_f: "BİRİNCİ DERECE YOL"},
                                                kenar[1].id(): {i_t: "Yolorta", i_f: "BİRİNCİ DERECE YOL"},
                                                kenar[2].id(): {i_f: "BİRİNCİ DERECE YOL"}})
    aks = next(f for f in cizgi.getFeatures() if f["mpyy_tur"] == "Yolorta" and f["SolSeritSayisi"])
    from qgis.core import QgsFeature, QgsField
    from pln3113_nip.core.compat import FIELD_STRING
    ikiz = QgsFeature(aks)
    ikiz.setAttribute(cizgi.fields().indexOf("fid"), None)
    ikiz.setAttribute(cizgi.fields().indexOf("SolSeritSayisi"), int(aks["SolSeritSayisi"]) + 1)
    cizgi.dataProvider().addFeatures([ikiz])
    cizgi.dataProvider().addAttributes([QgsField("layer", FIELD_STRING)])
    del cizgi
    alan = QgsVectorLayer(f"{kaynak}|layername=nip_alan", "a", "ogr")
    i_t, i_f = alan.fields().indexOf("mpyy_tur"), alan.fields().indexOf("fonksiyon")
    adalar = {f["AdaNo"]: f.id() for f in alan.getFeatures() if f["AdaNo"] in ("101", "102")}
    alan.dataProvider().changeAttributeValues({adalar["101"]: {i_t: None},
                                               adalar["102"]: {i_t: None, i_f: "ESKİ EĞİTİM ADI"}})
    del alan
    con = sqlite3.connect(kaynak)
    try:
        con.execute("INSERT INTO nip_fonksiyon_katalogu (anahtar, fonksiyon, geometri, mpyy_tur, kosullar) "
                    "VALUES ('ESKİ EĞİTİM ADI|alan', 'ESKİ EĞİTİM ADI', 'alan', 'EgitimTesisAlani', '{}')")
        con.commit()
        try:
            con.execute("ALTER TABLE mpyy_metadata DROP COLUMN plan_olcegi")
            con.commit()
            eski_dosya = True
        except sqlite3.Error:
            eski_dosya = False
    finally:
        con.close()
    ozet = _ozet(kaynak)

    print("Tarama (birleşik -> birleşik)")
    sonuc = po.tara_onar(kaynak)
    turler = {(b["seviye"], b["tur"]) for b in sonuc.bulgular}
    for b in sonuc.bulgular:
        print("   ", pb.SEVIYE_ADI[b["seviye"]], "|", b["tur"], "|", b.get("tablo"), "|", b["aciklama"][:110])
    _ok("tek dosya: 'en az iki dosya' bulgusu yok", not any(b["tur"] == "Dosya" for b in sonuc.bulgular))
    _ok("işlem onarım", sonuc.islem == "onarim" and sonuc.sema == SCHEMA_BIRLESIK)
    _ok("sahte aks ayıklandı", (pb.DUZELTILDI, "Sahte aks") in turler)
    _ok("ada kenarı fonksiyonu geri yazıldı", (pb.DUZELTILDI, "Ada kenarı fonksiyonu") in turler)
    _ok("geçersiz ada onarıldı", (pb.DUZELTILDI, "Geçersiz geometri") in turler)
    _ok("kopya ada ayıklandı", (pb.DUZELTILDI, "Kopya nesne") in turler)
    _ok("dosya içinde çift aks ayıklandı", (pb.DUZELTILDI, "Çift aks") in turler)
    _ok("türü boşalmış ada türünü aldı (güncel katalog)", (pb.DUZELTILDI, "Nesne türü") in turler)
    _ok("öğrenciye birleştirme sözcükleri gösterilmez",
        not any("birleştirmeye" in b["aciklama"] or "birleşik planda" in b["aciklama"] for b in sonuc.bulgular))
    _ok("hata yok", not sonuc.hata_var, str([b["aciklama"] for b in sonuc.bulgular if b["seviye"] == HATA]))

    cikti = po.onarim_cikti_yolu(kaynak)
    _ok("önerilen çıktı adı", cikti.endswith("ogrenci_onarilmis.gpkg"), cikti)
    out = po.onar(sonuc, cikti)
    _ok("onarılmış plan ve rapor yazıldı", os.path.exists(cikti) and out["rapor"].endswith("_onarim_raporu.txt")
        and os.path.exists(out["rapor"]), str(out["tablolar"]))
    _ok("rapor başlığı onarım", open(out["rapor"], encoding="utf-8").read().startswith("Plan onarım raporu"))
    _ok("kaynak dosya değişmedi", _ozet(kaynak) == ozet)
    _ok("çıktı birleşik şema", detect_nip_schema(cikti) == SCHEMA_BIRLESIK)
    _ok("ölçek kaydı yazıldı", gpkg_kayitli_olcek(cikti) == 5000, str(gpkg_kayitli_olcek(cikti)))
    if eski_dosya:
        _ok("kaynak ölçek sütunsuz (1.15.4 öncesi) idi", gpkg_kayitli_olcek(kaynak) == 5000)
    c = QgsVectorLayer(f"{cikti}|layername=nip_cizgi", "c", "ogr")
    a = QgsVectorLayer(f"{cikti}|layername=nip_alan", "a", "ogr")
    _ok("layer kalıntı sütunu atıldı", c.fields().indexOf("layer") < 0)
    akslar = [f for f in c.getFeatures() if f["mpyy_tur"] == "Yolorta"]
    _ok("sahte aks yok", all(not f["AdaKenariCizgiTip"] for f in akslar))
    yatay = [f for f in akslar if abs(f.geometry().boundingBox().height()) < 0.01]
    _ok("yatay aks çift değil", sum(f.geometry().length() for f in yatay) < 351,
        f"{sum(f.geometry().length() for f in yatay):.1f} m")
    tur = {f["AdaNo"]: f["mpyy_tur"] for f in a.getFeatures() if f["AdaNo"]}
    _ok("türü boşalan ada: güncel katalogdan", tur.get("101") == "GelismeKonut", str(tur.get("101")))
    _ok("türü boşalan ada: dosyanın eski kataloğundan", tur.get("102") == "EgitimTesisAlani", str(tur.get("102")))
    _ok("kopya ada bir kez", sum(1 for f in a.getFeatures() if f["AdaNo"] == "103") == 1)
    _ok("bütün alanlar geçerli", all(f.geometry().isGeosValid() for f in a.getFeatures()))
    _ok("AdaNo sütunu taşındı", a.fields().indexOf("AdaNo") >= 0)
    katalog = QgsVectorLayer(f"{cikti}|layername=nip_fonksiyon_katalogu", "k", "ogr")
    _ok("katalog güncel sürümden (eski satır yok)", katalog.isValid()
        and not any(f["fonksiyon"] == "ESKİ EĞİTİM ADI" for f in katalog.getFeatures()))
    del c, a, katalog

    print("Yükleme: grup ve katman adları boş veritabanıyla aynı")
    project = QgsProject.instance()
    bos = os.path.join(tmp, "bos.gpkg")
    create_nip_workspace(bos, schema_type=SCHEMA_BIRLESIK)
    load_nip_layers(bos, project=project)
    beklenen = _katman_agaci(project)
    project.clear()
    load_nip_layers(kaynak, project=project)
    _ok("kaynak projede açık", bool(po.dosyanin_katmanlari(kaynak)))
    r = po.onarilmis_plani_yukle(kaynak, cikti, onar_yol=True)
    _ok("eski dosyanın katmanları kaldırıldı", r["kaldirilan"] > 0 and not po.dosyanin_katmanlari(kaynak),
        str(r["kaldirilan"]))
    agac = [x for x in _katman_agaci(project) if x[1] != po.RAPOR_KATMANI]
    _ok("grup, hiyerarşi ve katman adları boş veritabanıyla aynı", agac == beklenen,
        f"\n      beklenen {beklenen}\n      gelen    {agac}")
    _ok("onarım bulguları katmanı yüklendi", any(x[1] == po.RAPOR_KATMANI for x in _katman_agaci(project)))
    yol = r.get("yol_agi") or {}
    _ok("yol ağı onarıldı", r.get("onar_atlandi") is None and yol is not None and not yol.get("hata"),
        str(r.get("onar_atlandi") or yol.get("hata")))
    project.clear()
    _ok("kaynak dosya yüklemeden sonra da değişmedi", _ozet(kaynak) == ozet)

    print("Birleşik -> resmî")
    s2 = po.tara_onar(kaynak, SCHEMA_MPYY_117)
    _ok("dönüşüm bulgusu", any(b["tur"] == "Şema" and b["seviye"] == pb.DUZELTILDI for b in s2.bulgular))
    resmi = os.path.join(tmp, "resmi_onarilmis.gpkg")
    po.onar(s2, resmi, zorla=s2.hata_var)
    _ok("çıktı resmî şema", detect_nip_schema(resmi) == SCHEMA_MPYY_117)
    yolorta = QgsVectorLayer(f"{resmi}|layername=Yolorta", "y", "ogr")
    konut_t = QgsVectorLayer(f"{resmi}|layername=GelismeKonut", "k", "ogr")
    egitim_t = QgsVectorLayer(f"{resmi}|layername=EgitimTesisAlani", "e", "ogr")
    _ok("akslar Yolorta tablosunda", yolorta.isValid() and yolorta.featureCount() >= 2, str(yolorta.featureCount()))
    _ok("konut adaları GelismeKonut tablosunda", konut_t.featureCount() >= 2, str(konut_t.featureCount()))
    _ok("eğitim adası EgitimTesisAlani tablosunda", egitim_t.featureCount() == 1, str(egitim_t.featureCount()))
    _ok("resmî tabloda plan fonksiyonu sütunu yok", yolorta.fields().indexOf("fonksiyon") < 0)
    _ok("yol enkesiti resmî Yolorta'da korundu", yolorta.fields().indexOf("SolSeritSayisi") >= 0
        and all(f["SolSeritSayisi"] for f in yolorta.getFeatures()))
    del yolorta, konut_t, egitim_t

    print("Resmî -> birleşik")
    s3 = po.tara_onar(resmi, SCHEMA_BIRLESIK)
    geri = os.path.join(tmp, "geri_birlesik.gpkg")
    po.onar(s3, geri, zorla=s3.hata_var)
    _ok("çıktı birleşik şema", detect_nip_schema(geri) == SCHEMA_BIRLESIK)
    a3 = QgsVectorLayer(f"{geri}|layername=nip_alan", "a", "ogr")
    c3 = QgsVectorLayer(f"{geri}|layername=nip_cizgi", "c", "ogr")
    konutlar = [f for f in a3.getFeatures() if f["mpyy_tur"] == "GelismeKonut"]
    _ok("konut adaları türü ve fonksiyonuyla", len(konutlar) >= 2 and all(f["fonksiyon"] == konut for f in konutlar),
        str({f["fonksiyon"] for f in konutlar}))
    _ok("üst grup dolu", all(f["ust_grup"] for f in konutlar))
    _ok("akslar nip_cizgi'de, enkesitiyle", sum(1 for f in c3.getFeatures() if f["mpyy_tur"] == "Yolorta"
                                                  and f["SolSeritSayisi"]) >= 2)
    _ok("enkesiti dolu akslar için 'enkesit boş' notu yok", not any(b["tur"] == "Yol ağı" for b in s3.bulgular))
    del a3, c3

    print("Pencere")
    from pln3113_nip.maptools.plan_onar_penceresi import PlanOnarPenceresi
    p = PlanOnarPenceresi(None)
    p.kaynak_ayarla(resmi)
    _ok("pencere: dosyanın şeması seçili gelir", p.hedef_sema() == SCHEMA_MPYY_117)
    _ok("pencere: çıktı adı önerilir", p.cikti.text().endswith("resmi_onarilmis_onarilmis.gpkg"), p.cikti.text())
    p.kaynak_ayarla(kaynak)
    _ok("pencere: kaynak değişince şema ve çıktı yenilenir", p.hedef_sema() == SCHEMA_BIRLESIK
        and p.cikti.text().endswith("ogrenci_onarilmis_2.gpkg"), p.cikti.text())
    p.chk_yukle.setChecked(False)
    s4 = p.tara()
    _ok("pencere: tarama listesi dolu, düğme açık", s4 is not None and p.tablo.rowCount() == len(s4.bulgular)
        and p.btn_onar.isEnabled())
    p.cmb_sema.setCurrentIndex(p.cmb_sema.findData(SCHEMA_MPYY_117))
    _ok("pencere: şema değişince yeniden tarama istenir", p.sonuc is None and not p.btn_onar.isEnabled())
    p.cmb_sema.setCurrentIndex(p.cmb_sema.findData(SCHEMA_BIRLESIK))
    p.tara()
    p.tablo.selectRow(0)
    out4 = p.onar(onayli=True)
    _ok("pencere: onarılmış plan yazıldı", out4 is not None and os.path.exists(p.cikti.text()))
    _ok("pencere: rapor panoya kopyalanır", "Plan onarım raporu" in p.panoya_kopyala())
    p.deleteLater()
    _inceleme_denetimleri(tmp, kaynak, resmi)
    _paketlenmis_denetimi(tmp, kaynak)
    return all(_RESULTS)


def _paketlenmis_denetimi(tmp, kaynak):
    """QGIS 'Katmanları paketle' gibi: tablolar katman adıyla (Alanlar, Çizgiler, Noktalar) yazılmış, fonksiyon
    kataloğu pakete girmemiş dosya onarılır; onarılan planda stil ve form bozulunca 'Stilleri ve formları yenile'
    geri kurar."""
    from qgis.core import QgsCoordinateTransformContext, QgsSingleSymbolRenderer, QgsSymbol, QgsVectorFileWriter

    from pln3113_nip.core import plan_birlestir as pb
    from pln3113_nip.core import plan_onar as po
    from pln3113_nip.core.nip_birlesik import load_birlesik_layers, proje_stillerini_yenile
    from pln3113_nip.core.nip_workspace import SCHEMA_BIRLESIK

    print("Package Layers ile adı değişmiş tablolar")
    paket = os.path.join(tmp, "paketlenmis.gpkg")
    adlar = {"nip_alan": "Alanlar", "nip_cizgi": "Çizgiler", "nip_nokta": "Noktalar"}
    sayilar = {}
    for i, (tablo, ad) in enumerate(adlar.items()):
        lyr = QgsVectorLayer(f"{kaynak}|layername={tablo}", ad, "ogr")
        sayilar[tablo] = lyr.featureCount()
        sec = QgsVectorFileWriter.SaveVectorOptions()
        sec.driverName, sec.layerName = "GPKG", ad
        sec.actionOnExistingFile = (QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile if i == 0
                                    else QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer)
        hata = QgsVectorFileWriter.writeAsVectorFormatV3(lyr, paket, QgsCoordinateTransformContext(), sec)
        del lyr
        if hata[0] != QgsVectorFileWriter.WriterError.NoError:
            _ok(f"paket tablosu yazıldı: {ad}", False, str(hata))
            return
    eslesme = pb.yeniden_adlandirilmis_tablolar(paket, pb._tablolar(paket))
    _ok("adı değişmiş tablolar içerikten tanındı (Alanlar, Çizgiler, Noktalar)", eslesme == {
        "nip_alan": "Alanlar", "nip_cizgi": "Çizgiler", "nip_nokta": "Noktalar"}, str(eslesme))
    s8 = po.tara_onar(paket)
    turler = {(b["seviye"], b["tur"]) for b in s8.bulgular}
    _ok("paket: 'plan tablosu yok' hatası yok, birleşik şema, tablo adı düzeltildi bulgusu",
        s8.sema == SCHEMA_BIRLESIK and (pb.DUZELTILDI, "Tablo adı") in turler
        and not any(b["tur"] == "Dosya" and b["seviye"] == pb.HATA for b in s8.bulgular), str(sorted(turler)))
    alinan = sum(1 for r in s8.kayitlar.get("nip_alan", []) if r.alindi)
    _ok("paket: adalar beklenen adla okundu", alinan > 0 and len(s8.kayitlar.get("nip_alan", [])) == sayilar["nip_alan"],
        f"{alinan} / {sayilar['nip_alan']}")
    cikti8 = os.path.join(tmp, "paketlenmis_onarilmis.gpkg")
    po.onar(s8, cikti8, zorla=s8.hata_var)
    a8 = QgsVectorLayer(f"{cikti8}|layername=nip_alan", "a", "ogr")
    k8 = QgsVectorLayer(f"{cikti8}|layername=nip_fonksiyon_katalogu", "k", "ogr")
    _ok("paket: onarılan dosyada nip_alan dolu ve katalog yeniden kuruldu",
        a8.isValid() and a8.featureCount() > 0 and k8.isValid() and k8.featureCount() > 0,
        f"{a8.featureCount() if a8.isValid() else 'yok'}")
    del a8, k8

    print("Stilleri ve formları yenile")
    proje = QgsProject.instance()
    proje.clear()
    yuklu = load_birlesik_layers(cikti8, proje)
    alan = next(l for l in yuklu.values() if l.source().endswith("layername=nip_alan"))
    dogru = type(alan.renderer()).__name__
    alan.setRenderer(QgsSingleSymbolRenderer(QgsSymbol.defaultSymbol(alan.geometryType())))
    i_k = alan.fields().indexOf("Kontrol")
    if i_k >= 0:
        alan.removeExpressionField(i_k)
    i_f = alan.fields().indexOf("fonksiyon")
    from qgis.core import QgsEditorWidgetSetup
    alan.setEditorWidgetSetup(i_f, QgsEditorWidgetSetup("TextEdit", {}))
    bozuk = type(alan.renderer()).__name__
    sayi, uyarilar = proje_stillerini_yenile(proje)
    _ok("stil yenile: bozulan semboloji, Kontrol alanı ve fonksiyon listesi geri geldi",
        sayi >= 1 and not uyarilar and bozuk == "QgsSingleSymbolRenderer"
        and type(alan.renderer()).__name__ == dogru and alan.fields().indexOf("Kontrol") >= 0
        and alan.editorWidgetSetup(alan.fields().indexOf("fonksiyon")).type() == "ValueRelation",
        f"{sayi} {uyarilar} {dogru} -> {type(alan.renderer()).__name__}")
    # tabloları eklentinin adlarını taşımayan katman (paketlenmiş dosya doğrudan açılmış): uyarı, değişiklik yok
    proje.clear()
    katalogsuz = QgsVectorLayer(f"{paket}|layername=Alanlar", "Alanlar", "ogr")
    proje.addMapLayer(katalogsuz)
    sayi0, uyari0 = proje_stillerini_yenile(proje)
    _ok("stil yenile: eklentinin plan katmanı yoksa uyarır, bir şey yapmaz",
        sayi0 == 0 and len(uyari0) == 1 and "plan katmanı yok" in uyari0[0], str(uyari0))
    proje.clear()


def _inceleme_denetimleri(tmp, kaynak, resmi):
    """Bağımsız incelemenin bulguları: kaydedilmemiş düzenleme, şema dönüşümü, çıktı adı, şema seçimi."""
    from qgis.core import QgsFeature, QgsVectorLayerUtils
    from pln3113_nip.core import plan_onar as po
    from pln3113_nip.core.nip_workspace import SCHEMA_BIRLESIK, SCHEMA_MPYY_117, load_nip_layers
    from pln3113_nip.core import nip_birlesik as nb
    project = QgsProject.instance()

    print("Tara'dan sonra yapılan düzenleme aktarılır")
    kopya = os.path.join(tmp, "duzenlenen.gpkg")
    shutil.copy(kaynak, kopya)
    load_nip_layers(kopya, project=project)
    from pln3113_nip.maptools.plan_onar_penceresi import PlanOnarPenceresi
    p = PlanOnarPenceresi(None)
    p.kaynak_ayarla(kopya)
    p.chk_onar.setChecked(False)
    p.tara()
    alan = nb.birlesik_katman("alan", project)
    alan.startEditing()
    f = QgsVectorLayerUtils.createFeature(alan, _kutu(400, 400, 450, 450),
                                          {alan.fields().indexOf("fonksiyon"): _fonk("alan", "GelismeKonut"),
                                           alan.fields().indexOf("AdaNo"): "999"})
    alan.addFeature(f)
    out = p.onar(onayli=True)
    yazilan = p.cikti.text()
    a2 = QgsVectorLayer(f"{yazilan}|layername=nip_alan", "a", "ogr")
    _ok("Tara'dan sonraki kaydedilmemiş ada onarılmış planda", out is not None
        and any(x["AdaNo"] == "999" for x in a2.getFeatures()))
    _ok("eski dosyanın katmanları kaldırıldı", not po.dosyanin_katmanlari(kopya))
    del a2
    p.tara()
    out2 = p.onar(onayli=True)
    _ok("ikinci onarımda önerilen ad yenilenir (dosya var hatası yok)", out2 is not None
        and p.cikti.text() != yazilan and os.path.exists(p.cikti.text()), p.cikti.text())
    p.kaynak.setText(kopya)
    p.cmb_sema.setCurrentIndex(p.cmb_sema.findData(SCHEMA_MPYY_117))
    p._kaynak_degisti()  # odak kaybı: yol aynı
    _ok("yol değişmeden odak kaybı şema seçimini sıfırlamaz", p.hedef_sema() == SCHEMA_MPYY_117)
    p.deleteLater()
    project.clear()

    print("Süzgeçli katmandaki düzenleme kaybolmaz")
    suz = QgsVectorLayer(f"{kopya}|layername=nip_alan", "Süzgeçli", "ogr")
    suz.setSubsetString("\"AdaNo\" = '101'")
    project.addMapLayer(suz)
    suz.startEditing()
    suz.addFeature(QgsVectorLayerUtils.createFeature(suz, _kutu(500, 500, 520, 520), {}))
    s5 = po.tara_onar(kopya)
    cikti5 = os.path.join(tmp, "suzgecli.gpkg")
    po.onar(s5, cikti5, zorla=s5.hata_var)
    r5 = po.onarilmis_plani_yukle(kopya, cikti5, onar_yol=True)
    _ok("taramaya girmeyen düzenlemeli katman projede kaldı", r5["korunan"] == 1 and suz.id() in project.mapLayers()
        and suz.isModified())
    _ok("bu durumda yol ağı onarılmaz, nedeni söylenir", r5["yol_agi"] is None and "kaydedilmemiş" in
        (r5["onar_atlandi"] or ""), str(r5["onar_atlandi"]))
    suz.rollBack()
    project.clear()

    print("Geometrisi türüne uymayan nesne ve PlanNotu")
    bozuk = os.path.join(tmp, "tur_uyumsuz.gpkg")
    shutil.copy(kaynak, bozuk)
    al = QgsVectorLayer(f"{bozuk}|layername=nip_alan", "a", "ogr")
    i_t, i_f = al.fields().indexOf("mpyy_tur"), al.fields().indexOf("fonksiyon")
    fid = next(x.id() for x in al.getFeatures() if x["AdaNo"] == "103")
    al.dataProvider().changeAttributeValues({fid: {i_t: "Yolorta", i_f: None}})
    del al
    s6 = po.tara_onar(bozuk, SCHEMA_MPYY_117)
    cikti6 = os.path.join(tmp, "tur_uyumsuz_resmi.gpkg")
    try:
        po.onar(s6, cikti6, zorla=s6.hata_var)
        yazildi = True
    except Exception as exc:  # noqa: BLE001
        yazildi = False
        print("   ", exc)
    _ok("çizgi türü yazılmış alan resmî aktarımı durdurmaz", yazildi)
    _ok("uyumsuz nesne 'türü belirsiz' olarak bildirilir", any(b["tur"] == "Türü belirsiz" for b in s6.bulgular))
    if yazildi:
        y6 = QgsVectorLayer(f"{cikti6}|layername=Yolorta", "y", "ogr")
        _ok("Yolorta tablosuna alan geometrisi girmedi", all(x.geometry().type() == 1 for x in y6.getFeatures()))
        del y6

    notlu = os.path.join(tmp, "notlu_resmi.gpkg")
    shutil.copy(resmi, notlu)
    pn = QgsVectorLayer(f"{notlu}|layername=PlanNotu", "n", "ogr")
    if pn.isValid():
        f = QgsFeature(pn.fields())
        ok, _ = pn.dataProvider().addFeatures([f])
        del pn
        s7 = po.tara_onar(notlu, SCHEMA_BIRLESIK)
        cikti7 = os.path.join(tmp, "notlu_birlesik.gpkg")
        po.onar(s7, cikti7, zorla=s7.hata_var)
        n7 = QgsVectorLayer(f"{cikti7}|layername=PlanNotu", "n", "ogr")
        _ok("PlanNotu resmîden birleşiğe taşındı", ok and n7.isValid() and n7.featureCount() == 1,
            str(n7.featureCount() if n7.isValid() else "yok"))
        del n7
    else:
        _ok("resmî şemada PlanNotu tablosu var", False)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-onar-")
    if owns:
        app = QgsApplication([], False, profile.name, "external")
        app.initQgis()
    tmp = tempfile.mkdtemp(prefix="nip-onar-")
    try:
        return run_all(tmp)
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"\n{sum(_RESULTS)}/{len(_RESULTS)} PASS")
        if owns:
            app.exitQgis()
        profile.cleanup()


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
