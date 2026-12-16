# -*- coding: utf-8 -*-
"""QGIS testleri: karma alan konut payı, KarmaKademe ve yoğunluk araçları (karar K6b).

- KarmaKademe ve KonutPayi işleyiş alanları yeni birleşik veritabanında vardır, eski veritabanına eklenir; e-Plan
  ön denetimi bunları XSD dışı saymaz.
- "Karma adalara yoğunluk ata": karma adaya en yakın konut adalarının en sık kademesi KarmaKademe olur; yarıçap dışı
  komşusuz kalır, dolu kademe korunur, Shift (uzerine_yaz) ezer; katman düzenlemedeyken tek adımda geri alınır.
- Plan bilançosu ve NİP & DOP aynı toplamı verir: karma alanın konut payı (varsayılan %30, KonutPayi) donatı ve iç yol
  payı alır; brüt toplam = konut + donatı + iç yol. Konut payı belirtilmeyen karma ada %30 uyarısı verir.
- Yoğunluk yazma ve öneriyi uygulama geri alınır.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_karma_yogunluk_qgis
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

from qgis.core import QgsApplication, QgsProject  # noqa: E402

_RESULTS = []
ORTA = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)"
YUKSEK = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) YÜKSEK (251-400 KİŞİ/HA)"
KARMA = "TİCARET-KONUT ALANI"
PARK = "PARK VE YEŞİL ALAN"
ORTA_KOD, YUKSEK_KOD = "Orta121-250HA", "Yuksek251-400HA"


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _matris(alan):
    """3 x 3 adayı (sütun, satır) -> nesne olarak verir: sütun soldan sağa, satır aşağıdan yukarı."""
    adalar = [f for f in alan.getFeatures() if not f["mpyy_tur"]]
    soldan = sorted(adalar, key=lambda f: f.geometry().centroid().asPoint().x())
    out = {}
    for s in range(3):
        sutun = sorted(soldan[s * 3:(s + 1) * 3], key=lambda f: f.geometry().centroid().asPoint().y())
        for r, f in enumerate(sutun):
            out[(s, r)] = f
    return out


def _plan(tmpdir, ad, yerlesim):
    """Yol ağından üretilmiş 3 x 3 ada: yerlesim {(sütun, satır): (fonksiyon, ek nitelik)}; gerisi park."""
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara
    alan, cizgi, _ = _izgara(tmpdir, ad, 4)
    matris = _matris(alan)
    for konum, f in matris.items():
        fonk, ek = yerlesim.get(konum, (PARK, None))
        adalara_fonksiyon_ver(fonk, hedefler=[(alan, [f.id()])], ek_nitelik=ek)
    return alan, cizgi, matris


def _nip_plan(alan, cizgi, hedef=65000):
    from pln3113_nip.core.nip_calculator import NipCalculatorEngine, build_distance_area, ic_yol_orani
    project = QgsProject.instance()
    da, _e, _s = build_distance_area(alan.crs(), project.transformContext(), project.ellipsoid())
    return NipCalculatorEngine.calculate(list(alan.getFeatures()), alan.fields(), "fonksiyon", hedef, da,
                                         ic_yol_orani=ic_yol_orani(cizgi)[0])


def test_alanlar(tmpdir):
    print("KarmaKademe ve KonutPayi: yeni veritabanında var, eskiye eklenir, e-Plan ön denetimi XSD dışı saymaz")
    import sqlite3

    from qgis.core import QgsVectorLayer

    from pln3113_nip.core.nip_birlesik import birlesik_alanlar
    from pln3113_nip.core.nip_workspace import create_nip_workspace, karma_alanlari_tamamla
    yeni = os.path.join(tmpdir, "yeni.gpkg")
    create_nip_workspace(yeni, schema_type="mpyy_birlesik")
    lyr = QgsVectorLayer(f"{yeni}|layername=nip_alan", "a", "ogr")
    _ok("yeni veritabanında iki alan var (tür: metin, ondalık)",
        lyr.fields().indexOf("KarmaKademe") >= 0 and lyr.fields().indexOf("KonutPayi") >= 0
        and lyr.fields().field("KonutPayi").typeName().lower().startswith(("real", "double")))
    _ok("alanlar birleşik şemada 'ek' (işleyiş) alanı: e-Plan'a gitmez",
        {f["name"] for f in birlesik_alanlar("alan") if f.get("ek")} == {"KarmaKademe", "KonutPayi"})
    eski = os.path.join(tmpdir, "eski.gpkg")
    create_nip_workspace(eski, schema_type="mpyy_birlesik")
    con = sqlite3.connect(eski)
    for ad in ("KarmaKademe", "KonutPayi"):
        con.execute(f"ALTER TABLE nip_alan DROP COLUMN {ad}")
    con.commit()
    con.close()
    lyr = QgsVectorLayer(f"{eski}|layername=nip_alan", "a", "ogr")
    _ok("eski veritabanında alanlar yok (sınama düzeni)", lyr.fields().indexOf("KarmaKademe") < 0)
    eklenen = karma_alanlari_tamamla(lyr)
    _ok("eski veritabanına iki alan eklenir, ikinci çağrı bir şey eklemez",
        set(eklenen) == {"KarmaKademe", "KonutPayi"} and lyr.fields().indexOf("KonutPayi") >= 0
        and karma_alanlari_tamamla(lyr) == [])
    from pln3113_nip.core.eplan_denetim import _ISLEYIS_ALANLARI
    _ok("ön denetim işleyiş alanları listesinde", {"karmakademe", "konutpayi"} <= _ISLEYIS_ALANLARI)
    del lyr


def test_kademe_ata(tmpdir):
    print("Karma adalara yoğunluk ata: en yakın konutların en sık kademesi, yarıçap, dolu alan, ezme, geri alma")
    from pln3113_nip.core.yogunluk_araclari import ata_metni, karma_kademesi_ata
    # Sol sütun: orta, orta, yüksek konut; ortadaki sütunda ortada karma A; sağ sütunda ortada karma B; gerisi park.
    yerlesim = {(0, 0): (ORTA, None), (0, 1): (ORTA, None), (0, 2): (YUKSEK, None),
                (1, 1): (KARMA, None), (2, 1): (KARMA, None)}
    alan, _cizgi, m = _plan(tmpdir, "ata", yerlesim)
    a, b = m[(1, 1)].id(), m[(2, 1)].id()
    s = karma_kademesi_ata(yaricap_m=50.0)
    _ok("50 m yarıçap: A üç komşusunun en sık kademesini (orta, 2 / 3) alır; B'nin 50 m içinde konut yok",
        alan.getFeature(a)["KarmaKademe"] == ORTA_KOD and not alan.getFeature(b)["KarmaKademe"]
        and s["atanan"] == 1 and s["karma"] == 2 and len(s["komsusuz"]) == 1 and s["dagilim"] == {ORTA_KOD: 1}, str(s))
    _ok("özet metni komşusuz adayı söyler", "50 m içinde konut adası olmayanlar" in ata_metni(s, 50.0))
    s = karma_kademesi_ata()
    _ok("500 m yarıçap: B de atanır, dolu A'ya dokunulmaz",
        alan.getFeature(b)["KarmaKademe"] == ORTA_KOD and s["atanan"] == 1 and s["dolu"] == 1, str(s))
    alan.startEditing()
    alan.changeAttributeValue(a, alan.fields().indexOf("KarmaKademe"), YUKSEK_KOD)
    alan.commitChanges()
    s = karma_kademesi_ata()
    _ok("dolu KarmaKademe (elle yüksek) korunur", alan.getFeature(a)["KarmaKademe"] == YUKSEK_KOD and s["atanan"] == 0
        and s["dolu"] == 2, str(s))
    s = karma_kademesi_ata(uzerine_yaz=True)
    _ok("uzerine_yaz: A yeniden orta olur", alan.getFeature(a)["KarmaKademe"] == ORTA_KOD and s["atanan"] == 2, str(s))
    # Geri alma: katman düzenlemedeyken çağrı düzenleme tamponuna yazılır ve tek adımda geri alınır
    alan.startEditing()
    i = alan.fields().indexOf("KarmaKademe")
    alan.changeAttributeValue(b, i, None)
    alan.changeAttributeValue(a, i, None)
    adim = alan.undoStack().index()
    s = karma_kademesi_ata()
    _ok("düzenleme açıkken yazılır (kayda geçmez)", alan.isEditable() and alan.getFeature(a)["KarmaKademe"] == ORTA_KOD
        and alan.getFeature(b)["KarmaKademe"] == ORTA_KOD and s["atanan"] == 2)
    alan.undoStack().undo()
    _ok("tek Ctrl+Z iki adayı da eski haline döndürür", alan.undoStack().index() == adim
        and not alan.getFeature(a)["KarmaKademe"] and not alan.getFeature(b)["KarmaKademe"])
    alan.rollBack()


def test_nufus(tmpdir):
    print("Karma konut payı: plan bilançosu ve NİP & DOP aynı toplam; brüt = konut + donatı + iç yol; %30 uyarısı")
    from pln3113_nip.core.plan_bilancosu import KARMA_PAY_UYARISI, ada_etiketi, plan_bilancosu
    from pln3113_nip.core.yogunluk_araclari import yogunluk_yaz
    # Sol sütun üç orta konut; ortada üç karma: biri YogunlukDeger 300 (pay belirtilmedi), biri KarmaKademe orta ve
    # KonutPayi 50, biri hiçbiri (nüfus 0); gerisi park (donatı payı).
    yerlesim = {(0, 0): (ORTA, None), (0, 1): (ORTA, None), (0, 2): (ORTA, None),
                (1, 0): (KARMA, {"YogunlukDeger": 300.0}), (1, 1): (KARMA, {"KarmaKademe": ORTA_KOD, "KonutPayi": 50.0}),
                (1, 2): (KARMA, None)}
    alan, cizgi, m = _plan(tmpdir, "nufus", yerlesim)
    b = plan_bilancosu()
    karma = {k.anahtar[1]: k for k in b.konut if k.karma}
    k300, kkod = karma[m[(1, 0)].id()], karma[m[(1, 1)].id()]
    _ok("üç konut + iki karma nüfus taşır (üçüncü karma yoğunluksuz: 0)", len(b.konut) == 5 and len(karma) == 2
        and m[(1, 2)].id() not in karma)
    _ok("konut payı: belirtilmeyen %30 (varsayılan işaretli), KonutPayi = 50 -> %50",
        abs(k300.konut_orani - 0.3) < 1e-9 and k300.payi_varsayilan and abs(kkod.konut_orani - 0.5) < 1e-9
        and not kkod.payi_varsayilan)
    _ok("KarmaKademe orta: yoğunluk 121-250; YogunlukDeger 300: 300-300",
        (kkod.alt, kkod.ust) == (121.0, 250.0) and (k300.alt, k300.ust) == (300.0, 300.0), f"{kkod.alt}-{kkod.ust}")
    _ok("karma konut kısmı pay alır: brüt = konut alanı x (1 + pay / konut havuzu), eski K6'daki gibi alan değil",
        k300.brut_m2 > k300.konut_alani_m2 * 1.2 and k300.brut_m2 < k300.alan_m2,
        f"brüt {k300.brut_m2:.0f} konut {k300.konut_alani_m2:.0f} alan {k300.alan_m2:.0f}")
    pay = b.donati_m2 + b.ic_yol_m2
    _ok("brüt toplam = konut (karmada alan x konut payı) + donatı + iç yol",
        abs(b.brut_m2 - (b.konut_m2 + pay)) < 0.5, f"{b.brut_m2:.0f} / {b.konut_m2 + pay:.0f}")
    pay_uyari = next((u for u in b.uyarilar if u.startswith(KARMA_PAY_UYARISI)), "")
    _ok("konut payı uyarısı yalnız varsayılan %30 kullanılan adayı adıyla söyler (KonutPayi = 50 olan ada yok)",
        ada_etiketi(m[(1, 0)]) in pay_uyari and ada_etiketi(m[(1, 1)]) not in pay_uyari, pay_uyari)
    _ok("yoğunluksuz karma ada aynı uyarıda 'Karma adalara yoğunluk ata' düğmesini önerir",
        any("Karma adalara yoğunluk ata" in u for u in b.uyarilar))
    items, s = _nip_plan(alan, cizgi)
    _ok("NİP & DOP toplamı plan bilançosuyla aynı",
        (s["toplam_alt_nufus"], s["toplam_ust_nufus"]) == (round(b.alt_nufus), round(b.ust_nufus)),
        f"NİP {s['toplam_alt_nufus']}-{s['toplam_ust_nufus']} bilanço {round(b.alt_nufus)}-{round(b.ust_nufus)}")
    n_pay = next((u for u in s["uyarilar"] if u.startswith(KARMA_PAY_UYARISI)), "")
    _ok("iki hesap aynı konut payı uyarısını verir", n_pay == pay_uyari and bool(n_pay), f"{n_pay!r} / {pay_uyari!r}")
    # Yoğunluk yazma geri alınır
    alan.startEditing()
    adim = alan.undoStack().index()
    n = yogunluk_yaz([(alan, m[(1, 2)].id(), "karma")], deger=200, konut_payi=40)
    f = alan.getFeature(m[(1, 2)].id())
    _ok("yogunluk_yaz karma adaya YogunlukDeger ve KonutPayi yazar", n == 1 and f["YogunlukDeger"] == 200 and f["KonutPayi"] == 40)
    alan.undoStack().undo()
    f = alan.getFeature(m[(1, 2)].id())
    _ok("geri alınır", alan.undoStack().index() == adim and not f["YogunlukDeger"] and not f["KonutPayi"])
    alan.rollBack()


def test_oneriyi_uygula(tmpdir):
    print("Hedef nüfus önerisi: bilançodaki serbest konutlara yazılır, toplam hedefe yaklaşır, geri alınır")
    from pln3113_nip.core.plan_bilancosu import hedef_yogunluk_onerisi, plan_bilancosu
    from pln3113_nip.core.yogunluk_araclari import oneriyi_uygula
    yerlesim = {(0, 0): (ORTA, None), (0, 1): (ORTA, {"YogunlukDeger": 130.0}), (0, 2): (YUKSEK, None)}
    alan, _cizgi, m = _plan(tmpdir, "oneri", yerlesim)
    b = plan_bilancosu()
    alt, ust = b.alt_nufus, b.ust_nufus
    hedef = round((alt + ust) / 2)
    o = hedef_yogunluk_onerisi(b.konut, hedef)
    _ok("YogunlukDeger'i dolu ada sabit: öneri yalnız iki serbest adaya", o["ulasilabilir"]
        and {a for _l, a in o["yogunluk"]} == {m[(0, 0)].id(), m[(0, 2)].id()}, str(o["yogunluk"]))
    alan.startEditing()
    adim = alan.undoStack().index()
    n = oneriyi_uygula(o["yogunluk"])
    f0, f2, f1 = (alan.getFeature(m[k].id()) for k in ((0, 0), (0, 2), (0, 1)))
    _ok("değerler YogunlukDeger'e tam sayı yazıldı, sabit ada değişmedi",
        n == 2 and f0["YogunlukDeger"] == o["yogunluk"][(alan.id(), m[(0, 0)].id())] and f1["YogunlukDeger"] == 130.0
        and f2["YogunlukDeger"] == o["yogunluk"][(alan.id(), m[(0, 2)].id())])
    b2 = plan_bilancosu()
    _ok("yeni bilanço nüfusu hedefe yakın (yuvarlama payı içinde)",
        abs(b2.ust_nufus - hedef) < 0.01 * hedef, f"hedef {hedef}, plan {round(b2.ust_nufus)}")
    alan.undoStack().undo()
    _ok("tek Ctrl+Z öneriyi geri alır", alan.undoStack().index() == adim and not alan.getFeature(m[(0, 0)].id())["YogunlukDeger"])
    alan.rollBack()


def test_kademe_kilidi(tmpdir):
    print("Yalnız yoğunluk: adanın kademesinin dışındaki değer yazılmaz, uyarılır")
    from pln3113_nip.core.yogunluk_araclari import kademe_uyarisi
    from pln3113_nip.maptools.plan_araclari_tool import PlanAraci
    yerlesim = {(0, 0): (ORTA, None), (1, 0): (KARMA, {"KarmaKademe": ORTA_KOD}), (1, 1): (KARMA, None)}
    alan, _cizgi, m = _plan(tmpdir, "kilit", yerlesim)
    konut, karma_kademeli, karma_bos = (alan.getFeature(m[k].id()) for k in ((0, 0), (1, 0), (1, 1)))
    _ok("konut adası orta (121-250) kodunu taşır", konut["GelismeKonutAlaniYogunluk"] == ORTA_KOD,
        str(konut["GelismeKonutAlaniYogunluk"]))
    _ok("aralık içindeki değer (227) serbest, uçlar dahil", all(kademe_uyarisi(alan, konut, "konut", d) is None
                                                               for d in (121, 227, 250)))
    uyari = kademe_uyarisi(alan, konut, "konut", 80)
    _ok("aralık dışındaki değer uyarılır: ada, kademe adı, aralık ve değer metinde",
        uyari is not None and "orta kademede (121–250 kişi/ha)" in uyari and "80 bu aralığın dışında" in uyari
        and "kaydırıcıyı adanın kademesine getirin" in uyari, str(uyari))
    _ok("karma ada: KarmaKademe varsa ona göre denetlenir, yoksa kısıt yok",
        kademe_uyarisi(alan, karma_kademeli, "karma", 300) is not None
        and kademe_uyarisi(alan, karma_kademeli, "karma", 200) is None
        and kademe_uyarisi(alan, karma_bos, "karma", 300) is None)
    _ok("değer yoksa (yalnız konut payı) kısıt yok", kademe_uyarisi(alan, konut, "konut", None) is None)

    # Araç: ada_bul'un bulacağı nokta ve sahte araç; yazma yalnız aralık içinde olur
    class _Arac:
        iface = None
        ayar = {"deger": 227.0}
        yazilan = []

        def __init__(self):
            self.yogunluk = lambda: self.ayar
            self.mesajlar = []

        def _plan_krs(self):
            return alan.crs()

        def _vurgula(self, g):
            pass

        def _bildir(self, metin):
            self.mesajlar.append(metin)
    arac = _Arac()
    nokta = alan.getFeature(m[(0, 0)].id()).geometry().pointOnSurface().asPoint()
    alan.startEditing()
    arac.ayar = {"deger": 80.0}
    try:
        PlanAraci._yogunluk_yaz(arac, nokta)
        engel = False
    except ValueError as exc:
        engel = "bu aralığın dışında" in str(exc)
    f = alan.getFeature(m[(0, 0)].id())
    _ok("araç: orta ada + 80 -> ValueError (uyarı çubuğu), YogunlukDeger yazılmaz", engel and not f["YogunlukDeger"])
    arac.ayar = {"deger": 227.0}
    PlanAraci._yogunluk_yaz(arac, nokta)
    f = alan.getFeature(m[(0, 0)].id())
    _ok("araç: orta ada + 227 -> yazılır", f["YogunlukDeger"] == 227, str(f["YogunlukDeger"]))
    alan.rollBack()


def _palet_dugmesi(dock, fonksiyon):
    return dock._plan_dugmeleri[f"palet:{fonksiyon}"]


def _sahte_boyaci(alan, dock, palet):
    """``PlanAraci._boya`` için sahte araç: palet ve şerit ayarı panelden gelir."""
    class _Arac:
        iface = None
        kaynak = None
        ad = "Palet: " + palet

        def __init__(self):
            self.palet = palet
            self.yogunluk = dock._yogunluk_ayari
            self.mesajlar = []

        def _plan_krs(self):
            return alan.crs()

        def _vurgula(self, g):
            pass

        def _bildir(self, metin):
            self.mesajlar.append(metin)
    return _Arac()


def test_karma_serit(tmpdir):
    print("Yoğunluk şeridi karma palet simgesinde: kademe seçilir, boyama KarmaKademe/KonutPayi/YogunlukDeger yazar")
    from pln3113_nip.maptools.plan_araclari_tool import PlanAraci
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver  # noqa: F401
    from pln3113_nip.tests.test_dock_qgis import Rig, pump
    yerlesim = {(0, 0): (ORTA, None)}
    alan, _cizgi, m = _plan(tmpdir, "karma_serit", yerlesim)
    rig = Rig()
    rig.iface.statusBarIface = rig.window.statusBar  # sınama arayüzünde yok; QGIS'te var
    try:
        dock = rig.dock
        pump(0.1)
        karma_d = _palet_dugmesi(dock, KARMA)
        konut_d = next(d for k, d in dock._plan_dugmeleri.items() if k.startswith("palet:GELİŞME KONUT"))
        from qgis.PyQt.QtCore import Qt
        rig.window.resize(1500, 1800)
        rig.window.resizeDocks([dock], [340], Qt.Orientation.Horizontal)
        dock.set_page(dock.plan_page_index)
        pump(0.3)
        konut_d.click()
        pump(0.3)
        konut_slider = dock.sld_yog.width()
        _ok("konut kipi, 340 px panel (v1.22.1 düzeni): kaydırıcı en az 45 px",
            konut_slider >= 45 and dock.cmb_yog_karma.isHidden(), f"kaydırıcı {konut_slider} px, panel {dock.width()}")
        _ok("konut simgesi: şerit açık, kademe etiketi görünür, karma kademe kutusu gizli",
            not dock.kutu_yogunluk.isHidden() and not dock.lbl_yog_kademe.isHidden() and dock.cmb_yog_karma.isHidden()
            and not dock._yog_karma and dock._yog_konut)
        karma_d.click()
        pump(0.05)
        _ok("karma simgesi (ticaret-konut): şerit karma kipinde açılır; kademe kutusu görünür, etiket gizli, konut payı "
            "düğmesi görünür (%30)",
            not dock.kutu_yogunluk.isHidden() and dock._yog_karma and not dock._yog_konut
            and not dock.cmb_yog_karma.isHidden() and dock.lbl_yog_kademe.isHidden()
            and not dock.btn_yog_pay.isHidden() and dock.btn_yog_pay.text() == "%30",
            f"karma={dock._yog_karma} cmb_gizli={dock.cmb_yog_karma.isHidden()}")
        _ok("kademe kutusu: Ek-1e'nin dokuz kademesi (gelişme ve mevcut), varsayılan Orta121-250HA, adı ve aralığı yazar",
            dock.cmb_yog_karma.count() == 9 and dock.cmb_yog_karma.currentData() == ORTA_KOD
            and dock.cmb_yog_karma.currentText() == "Orta 121–250", dock.cmb_yog_karma.currentText())
        _ok("kaydırıcı seçili kademeyle sınırlı (121-250), değer orta noktada",
            (dock.sld_yog.minimum(), dock.sld_yog.maximum()) == (121, 250) and dock.spn_yog.value() == 186,
            f"{dock.sld_yog.minimum()}-{dock.sld_yog.maximum()} {dock.spn_yog.value()}")
        dock.cmb_yog_karma.setCurrentIndex(dock.cmb_yog_karma.findData(YUKSEK_KOD))
        _ok("kademe değişince kaydırıcı yeni kademede (251-400)",
            (dock.sld_yog.minimum(), dock.sld_yog.maximum()) == (251, 400), f"{dock.sld_yog.minimum()}")
        dock.cmb_yog_karma.setCurrentIndex(dock.cmb_yog_karma.findData(ORTA_KOD))
        ayar = dock._yogunluk_ayari()
        _ok("şerit ayarı: karma kipi, seçili kademe, konut payı %30; YogunlukDeger anahtarı kapalı (düğme kapalı)",
            ayar["karma"] and ayar["kademe"] == ORTA_KOD and ayar["karma_pay"] == 30.0 and not ayar["yaz"], str(ayar))
        pump(0.3)
        _ok("karma kipi, 340 px panel: kademe kutusu kendi satırında (kaydırıcının üstünde, şerit genişliğinde), "
            "kaydırıcı en az 80 px",
            dock.sld_yog.width() >= 80 and dock.cmb_yog_karma.geometry().bottom() < dock.sld_yog.geometry().top()
            and dock.cmb_yog_karma.width() >= dock.kutu_yogunluk.width() - 8,
            f"kaydırıcı {dock.sld_yog.width()} px, kutu {dock.cmb_yog_karma.geometry()}")

        # Boyama: yazılacaklar
        fid = m[(1, 1)].id()
        nokta = alan.getFeature(fid).geometry().pointOnSurface().asPoint()
        arac = _sahte_boyaci(alan, dock, KARMA)
        PlanAraci._boya(arac, nokta)
        f = alan.getFeature(fid)
        _ok("boyama (YogunlukDeger kapalı): fonksiyon karma, KarmaKademe seçilen kademe, KonutPayi 30, YogunlukDeger boş",
            f["fonksiyon"] == KARMA and f["KarmaKademe"] == ORTA_KOD and f["KonutPayi"] == 30.0
            and not f["YogunlukDeger"], f"{f['fonksiyon']} {f['KarmaKademe']} {f['KonutPayi']} {f['YogunlukDeger']}")
        _ok("bildirimde kademe ve konut payı geçer", "kademe Orta" in arac.mesajlar[-1] and "konut payı %30" in arac.mesajlar[-1],
            arac.mesajlar[-1])

        dock.chk_yog_yaz.setChecked(True)
        dock.cmb_yog_karma.setCurrentIndex(dock.cmb_yog_karma.findData(YUKSEK_KOD))
        dock.spn_yog.setValue(300)
        dock.spn_yog_pay.setValue(40)
        fid2 = m[(2, 1)].id()
        nokta2 = alan.getFeature(fid2).geometry().pointOnSurface().asPoint()
        PlanAraci._boya(_sahte_boyaci(alan, dock, KARMA), nokta2)
        f = alan.getFeature(fid2)
        _ok("boyama (YogunlukDeger açık, 300, yüksek kademe, pay %40): dördü de yazılır",
            f["KarmaKademe"] == YUKSEK_KOD and f["KonutPayi"] == 40.0 and f["YogunlukDeger"] == 300.0
            and f["fonksiyon"] == KARMA, f"{f['KarmaKademe']} {f['KonutPayi']} {f['YogunlukDeger']}")

        dock.spn_yog.setValue(200)  # yüksek kademenin (251-400) dışında
        fid3 = m[(2, 2)].id()
        nokta3 = alan.getFeature(fid3).geometry().pointOnSurface().asPoint()
        onceki = alan.getFeature(fid3)["fonksiyon"]
        try:
            PlanAraci._boya(_sahte_boyaci(alan, dock, KARMA), nokta3)
            engel = False
        except ValueError as exc:
            engel = "bu aralığın dışında" in str(exc)
        f = alan.getFeature(fid3)
        _ok("seçili kademenin dışındaki değer (200, yüksek) yazılmaz: uyarı, ada değişmez",
            engel and f["fonksiyon"] == onceki and not f["KarmaKademe"], f"{f['fonksiyon']}")

        dock.cmb_yog_karma.setCurrentIndex(dock.cmb_yog_karma.findData(ORTA_KOD))
        dock.spn_yog.setValue(200)
        dock.spn_yog_pay.setValue(0)  # yazma
        fid4 = m[(0, 2)].id()
        nokta4 = alan.getFeature(fid4).geometry().pointOnSurface().asPoint()
        PlanAraci._boya(_sahte_boyaci(alan, dock, KARMA), nokta4)
        f = alan.getFeature(fid4)
        _ok("konut payı 'yazma' (0): KonutPayi yazılmaz (boş), kademe ve YogunlukDeger yazılır",
            not f["KonutPayi"] and f["KarmaKademe"] == ORTA_KOD and f["YogunlukDeger"] == 200.0,
            f"{f['KonutPayi']} {f['KarmaKademe']} {f['YogunlukDeger']}")
        dock.spn_yog_pay.setValue(30)

        # Konut simgesi eskisi gibi: YogunlukDeger, KarmaKademe yazmaz
        konut_d.click()
        pump(0.05)
        dock.chk_yog_yaz.setChecked(True)
        dock.spn_yog.setValue(180)
        fid5 = m[(1, 2)].id()
        nokta5 = alan.getFeature(fid5).geometry().pointOnSurface().asPoint()
        arac5 = _sahte_boyaci(alan, dock, konut_d.property("palet"))
        PlanAraci._boya(arac5, nokta5)
        f = alan.getFeature(fid5)
        _ok("konut simgesi: YogunlukDeger yazılır, KarmaKademe/KonutPayi yazılmaz",
            f["YogunlukDeger"] == 180.0 and not f["KarmaKademe"] and not f["KonutPayi"],
            f"{f['YogunlukDeger']} {f['KarmaKademe']}")
        dock.chk_yog_yaz.setChecked(False)
        _ok("konut simgesine dönünce karma kutusu yine gizli, kademe etiketi görünür",
            dock.cmb_yog_karma.isHidden() and not dock.lbl_yog_kademe.isHidden())

        # Öner: karma konut payı ve kademesi hedef önerisine katılır
        from pln3113_nip.core.plan_bilancosu import hedef_yogunluk_onerisi, plan_bilancosu
        b = plan_bilancosu(QgsProject.instance())
        karmalar = [k for k in b.konut if k.karma]
        sonuc = hedef_yogunluk_onerisi(b.konut, 20000)
        _ok("Öner: kademeli karma adalar (KarmaKademe dolu, YogunlukDeger boş) öneriye girer, YogunlukDegerli karma sabit kalır",
            len(karmalar) >= 3 and any(k.anahtar in sonuc["yogunluk"] for k in karmalar if k.deger is None)
            and not any(k.anahtar in sonuc["yogunluk"] for k in karmalar if k.deger), f"{len(karmalar)}")
        dock.kutu_yogunluk.setVisible(False)
    finally:
        rig.close()
        QgsProject.instance().clear()


def test_karma_serit_resmi(tmpdir):
    print("Karma palet boyaması resmî şemada: yeni tabloda KarmaKademe ve KonutPayi alanları eklenir ve yazılır")
    from pln3113_nip.core.nip_workspace import create_nip_workspace, find_mpyy_layer, load_nip_layers
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver, imar_adalari_katmani
    from pln3113_nip.maptools.plan_araclari_tool import palet_yogunlugu
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.tests.test_erisim_qgis import _cizgi
    from qgis.core import QgsVectorLayerUtils
    from pln3113_nip.maptools.yol_agi_izleyici import yol_agini_guncelle
    project = QgsProject.instance()
    project.clear()
    QgsApplication.processEvents()
    gpkg = os.path.join(tmpdir, "resmi_karma.gpkg")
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
    fid = sorted(f.id() for f in ara.getFeatures())[0]
    f = ara.getFeature(fid)
    stil = pa.fonksiyon_stili(KARMA, ara)
    ayar = {"karma": True, "kademe": ORTA_KOD, "karma_pay": 30.0, "yaz": True, "deger": 200.0}
    parca = palet_yogunlugu(stil, ara, f, ayar)
    _ok("palet_yogunlugu: karma stil niteliklerine KarmaKademe, KonutPayi, YogunlukDeger girer",
        stil["nitelik"].get("KarmaKademe") == ORTA_KOD and stil["nitelik"].get("KonutPayi") == 30.0
        and stil["nitelik"].get("YogunlukDeger") == 200.0 and len(parca) == 3, str(parca))
    sonuc = pa.stil_uygula(stil, ara, fid)
    yeni_katman = sonuc["yeni"][0][0] if sonuc["yeni"] else None
    yeni_f = next(yeni_katman.getFeatures(), None) if yeni_katman is not None else None
    _ok("resmî şema: ada karma tablosuna taşındı, tabloda KarmaKademe ve KonutPayi alanları var ve dolu",
        yeni_katman is not None and yeni_katman.fields().indexOf("KarmaKademe") >= 0
        and yeni_katman.fields().indexOf("KonutPayi") >= 0 and yeni_f is not None
        and yeni_f["KarmaKademe"] == ORTA_KOD and yeni_f["KonutPayi"] == 30.0,
        f"{None if yeni_katman is None else yeni_katman.name()}")
    project.clear()


def run_all(tmpdir):
    test_alanlar(tmpdir)
    test_kademe_ata(tmpdir)
    test_nufus(tmpdir)
    test_oneriyi_uygula(tmpdir)
    test_kademe_kilidi(tmpdir)
    test_karma_serit(tmpdir)
    test_karma_serit_resmi(tmpdir)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-karma-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-karma-")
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
