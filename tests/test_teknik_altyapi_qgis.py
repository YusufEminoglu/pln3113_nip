# -*- coding: utf-8 -*-
"""QGIS değer testleri: teknik altyapı adaları görünür, seçilir ve bilgi aracında çıkar (v1.15.1).

Öğrenci bildirimi (21 Kas 2026): hızlı paletle TEKNİK ALTYAPI ALANI verilen ada haritadan kayboluyor,
seçim ve bilgi (i) aracı da onu bulamıyordu. Nedeni: e-Plan stilinde bu türün yalnız alt türlü
(AltyapiTur) kuralları vardı; alt türü boş ada hiçbir kurala uymadığı için çizilmiyor, QGIS çizilmeyen
nesneyi seçim ve bilgi araçlarında da atlıyordu. Geometri ve nitelikler yerindeydi.

- Alt türü boş teknik altyapı, içme suyu ve atıksu adası tam ve daraltılmış stilde çizilir
  (willRenderFeature), lejantta kendi adıyla görünür; geometri ve ada sayısı değişmez.
- Eski stille kaydedilmiş projede lejant eksik sayılır ve daraltma kuralı ekler.
- Hızlı paletin teknik altyapı grubu (su deposu, arıtma, terfi, haberleşme) alt tür kodunu yazar;
  her düğmenin e-Plan sembolü vardır, adaya verilen kod o sembolle çizilir.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_teknik_altyapi_qgis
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

from qgis.core import QgsApplication, QgsProject, QgsRenderContext  # noqa: E402

_RESULTS = []
TEKNIK = "TEKNİK ALTYAPI ALANI"
ICMESU = "İÇME SUYU TESİSLERİ ALANI (DEPOLAMA-ARITMA-TERFİ MERKEZİ)"
ATIKSU = "ATIKSU TESİSLERİ ALANI (ARITMA-TERFİ MERKEZİ)"


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _cizilir(renderer, katman, fid) -> bool:
    """QGIS'in seçim ve bilgi araçlarının da kullandığı sınama: stil bu nesneyi çiziyor mu."""
    ctx = QgsRenderContext()
    r = renderer.clone()
    r.startRender(ctx, katman.fields())
    try:
        return bool(r.willRenderFeature(katman.getFeature(fid), ctx))
    finally:
        r.stopRender(ctx)


def test_gorunurluk(tmpdir):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara

    print("Alt türü seçilmemiş teknik altyapı adası çizilir, seçilir, bilgi aracında çıkar")
    alan, _cizgi, _ = _izgara(tmpdir, "teknik", 4)
    adalar = sorted((f for f in alan.getFeatures() if not f["mpyy_tur"]), key=lambda f: f.id())
    sayi_once = alan.featureCount()
    alanlar_once = {f.id(): f.geometry().area() for f in adalar[:3]}
    for f, fonk in zip(adalar[:3], (TEKNIK, ICMESU, ATIKSU)):
        pa.stil_uygula(pa.fonksiyon_stili(fonk, alan), alan, f.id())
    sonuc = [alan.getFeature(f.id()) for f in adalar[:3]]
    _ok("palet teknik altyapı, içme suyu ve atıksu verir; ada silinmez, geometrisi aynı kalır",
        alan.featureCount() == sayi_once
        and [f["fonksiyon"] for f in sonuc] == [TEKNIK, ICMESU, ATIKSU]
        and all(abs(f.geometry().area() - alanlar_once[f.id()]) < 1e-6 for f in sonuc),
        str([(f["fonksiyon"], f["mpyy_tur"]) for f in sonuc]))
    tam = nb.tam_renderer("alan")
    _ok("tam stil alt türü boş üç adayı da çizer (seçim ve bilgi aracı bulur)",
        all(_cizilir(tam, alan, f.id()) for f in sonuc))
    nb.lejant_daralt(alan)
    _ok("daraltılmış stil de üçünü çizer", all(_cizilir(alan.renderer(), alan, f.id()) for f in sonuc))
    etiketler = {c.label() for u in alan.renderer().rootRule().children() for c in u.children()}
    _ok("lejantta TEKNİK ALTYAPI ALANI kendi adıyla", TEKNIK in etiketler, str(sorted(etiketler))[:300])

    # Eski sürümle kaydedilmiş stil (yedek kuralı yok): lejant eksik sayılır, daraltma kuralı ekler.
    eski = alan.renderer().clone()
    for ust in eski.rootRule().children():
        for c in list(ust.children()):
            if c.label() == TEKNIK or "alt türü" in c.label().lower():
                ust.removeChild(c)
    alan.setRenderer(eski)
    _ok("eski stil: teknik altyapı adası çizilmiyordu (hatanın kendisi)", not _cizilir(alan.renderer(), alan,
                                                                                        sonuc[0].id()))
    _ok("eski stil lejant eksik sayılır", nb.lejant_eksik_mi(alan))
    nb._LEJANT_DURUM.pop(alan.id(), None)
    nb.lejant_daralt(alan)
    _ok("projeyi açınca/düzenleyince daraltma yedek kuralı ekler, ada yeniden görünür",
        all(_cizilir(alan.renderer(), alan, f.id()) for f in sonuc))
    return alan, adalar


def test_palet(alan, adalar):
    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core import plan_araclari as pa
    from pln3113_nip.maptools.plan_araclari_tool import PALET_GRUPLARI, palet_sembolu, palet_simgesi, \
        simge_ortalama_rengi

    print("Hızlı paletin teknik altyapı grubu alt tür kodunu yazar")
    grup = dict(PALET_GRUPLARI)["Teknik altyapı"]
    beklenen = {"Su deposu": ("IcmesuTur", "Depolama"), "İçme suyu arıtma": ("IcmesuTur", "Aritma"),
                "İçme suyu terfi": ("IcmesuTur", "TerfiMerkezi"), "Atıksu arıtma": ("AtiksuTur", "Aritma"),
                "Atıksu terfi": ("AtiksuTur", "TerfiMerkezi")}
    _ok("grupta su deposu, arıtma, terfi ve haberleşme düğmeleri", set(beklenen) <= {k for k, _a in grup}
        and any(pa.palet_coz(a)[0] == "ELEKTRONİK HABERLEŞME ALTYAPI ALANI" for _k, a in grup), str(grup))
    _ok("her düğmenin fonksiyonu katalogda ve e-Plan sembolü var",
        all(pa.fonksiyon_satiri(pa.palet_coz(a)[0]) is not None and palet_sembolu(a) is not None for _k, a in grup))
    renkler = {simge_ortalama_rengi(palet_simgesi(a)) for _k, a in grup}
    _ok("simgeler e-Plan sembolünden çizilir (yedek gri dolgu değil)", "#9ca3af" not in renkler, str(renkler))
    hedefler = adalar[3:3 + len(beklenen)]
    _ok("sınama için yeterli ada", len(hedefler) == len(beklenen), str(len(adalar)))
    for f, (kisa, anahtar) in zip(hedefler, [(k, a) for k, a in grup if k in beklenen]):
        pa.stil_uygula(pa.fonksiyon_stili(anahtar, alan), alan, f.id())
        g = alan.getFeature(f.id())
        alan_adi, kod = beklenen[kisa]
        _ok(f"{kisa}: {alan_adi} = {kod}", g[alan_adi] == kod and g["fonksiyon"] == pa.palet_coz(anahtar)[0],
            f"{g['fonksiyon']} {g[alan_adi]}")
    nb.lejant_daralt(alan)
    _ok("alt türlü adalar kendi e-Plan kuralıyla çizilir",
        all(_cizilir(alan.renderer(), alan, f.id()) for f in hedefler))
    # Su deposu verilmiş adaya genel teknik altyapı verilince eski alt tür kodu silinir.
    pa.stil_uygula(pa.fonksiyon_stili(TEKNIK, alan), alan, hedefler[0].id())
    g = alan.getFeature(hedefler[0].id())
    _ok("palet önceki alt tür kodunu siler", g["fonksiyon"] == TEKNIK and (g["IcmesuTur"] in (None, "")
                                                                        or str(g["IcmesuTur"]) == "NULL"),
        str(g["IcmesuTur"]))


def test_cift_cizim_yok():
    """Yedek kural kardeşlerle örtüşmez: boş Nitelikli plan sınırı tek kuralla çizilir."""
    from qgis.core import QgsExpression, QgsExpressionContext, QgsFeature, QgsField, QgsFields

    from pln3113_nip.core import nip_birlesik as nb
    from pln3113_nip.core.compat import FIELD_STRING

    print("Yedek kural kardeş kurallarla örtüşmez")
    ust = next(u for u in nb.tam_renderer("alan").rootRule().children()
               if f"'{nb.PLAN_BOUNDARY_TYPE}'" in u.filterExpression())
    alanlar = QgsFields()
    for ad in ("mpyy_tur", "Nitelik"):
        alanlar.append(QgsField(ad, FIELD_STRING))
    sonuc = {}
    for deger in (None, "", "Plan", "Revizyon", "BilinmeyenKod"):
        f = QgsFeature(alanlar)
        f.setAttributes([nb.PLAN_BOUNDARY_TYPE, deger])
        ctx = QgsExpressionContext()
        ctx.setFeature(f)
        sonuc[deger] = [c.label() for c in ust.children() if QgsExpression(c.filterExpression()).evaluate(ctx)]
    _ok("plan sınırı: boş, bilinen ve bilinmeyen Nitelik her biri tam bir kurala uyar",
        all(len(v) == 1 for v in sonuc.values()), str(sonuc))


def run_all(tmpdir):
    test_cift_cizim_yok()
    alan, adalar = test_gorunurluk(tmpdir)
    test_palet(alan, adalar)
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-ta-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-ta-")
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
