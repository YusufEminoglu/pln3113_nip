# -*- coding: utf-8 -*-
"""QGIS testi: plan teslim raporu (core/teslim_raporu.py) küçük bir planda ve panelden.

- El hesabı planı (test_irdeleme_qgis): rapor yazılır, HTML'de her bölüm başlığı, Excel'de her bölüm sayfası
  var; sayılar kaynak işlevlerle aynı (plan_bilancosu, ek2_ozeti, NİP & DOP motoru, nip_tablosu, irdeleme).
- Panel: "Plan teslim raporu…" düğmesi (dosya penceresi yamalı) HTML ve Excel'i yazar, eksik irdelemeleri
  çalıştırır, Ek-2 Kıyas senaryosunu rapora koyar.
- İsteğe bağlı: NIP_SENTETIK_QGZ ve NIP_TESLIM_CIKTI ortam değişkenleri verilirse o projenin raporu da yazılır
  (ders sentetik planı; proje kaydedilmez).

Çalıştırma (eklenti klasörünü içeren klasörden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_teslim_raporu_qgis
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("QGIS_CUSTOM_CONFIG_PATH"):
    os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp(prefix="nip-teslim-profil-")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import QgsApplication, QgsProject  # noqa: E402

_RESULTS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""), flush=True)
    _RESULTS.append(bool(condition))
    return bool(condition)


def _hucreler(wb, sayfa):
    return [c.value for row in wb[sayfa].iter_rows() for c in row if c.value is not None]


def _bolumler_tamam(html_yolu, excel_yolu, ad):
    from pln3113_nip.core import teslim_raporu as tr
    metin = Path(html_yolu).read_text(encoding="utf-8")
    eksik = [b for _k, b in tr.BOLUMLER if f". {b}</h2>" not in metin]
    _ok(f"{ad}: HTML yazıldı, her bölüm başlığı var, harita gömülü, dış kaynak yok",
        not eksik and "data:image/png;base64," in metin and not re.search(r"(src|href)=[\"'](https?:)?//", metin)
        and "<script" not in metin,
        f"eksik {eksik}, {len(metin) // 1024} KB")
    try:
        import openpyxl
    except ImportError:
        _ok(f"{ad}: openpyxl yok, CSV yazıldı", excel_yolu.endswith(".csv") and os.path.exists(excel_yolu))
        return None
    wb = openpyxl.load_workbook(excel_yolu)
    _ok(f"{ad}: Excel'de bölüm başına bir sayfa", wb.sheetnames == [b[:31] for _k, b in tr.BOLUMLER], str(wb.sheetnames))
    return wb


def test_plan(tmpdir):
    from pln3113_nip.core import irdeleme as ird
    from pln3113_nip.core import teslim_raporu as tr
    from pln3113_nip.core.arayuz import yuzde
    from pln3113_nip.core.ek2_kiyas import nip_tablosu
    from pln3113_nip.core.ek2_kiyas_qgis import senaryo_olustur
    from pln3113_nip.core.plan_bilancosu import ek2_ozeti, plan_bilancosu

    from .test_irdeleme_qgis import _el_plani

    print("Teslim raporu: el hesabı planı")
    alan, _cizgi, _fid = _el_plani(tmpdir, ad="teslim")
    b = plan_bilancosu()
    sonuclar = ird.tumunu_calistir(QgsProject.instance())
    s, _u = senaryo_olustur("revizyon", "Revizyon planı", alan, "fonksiyon", None, int(round(b.ust_nufus)))
    rapor = tr.topla(QgsProject.instance(), irdeleme_sonuclari=sonuclar, ek2_senaryolar=[s],
                     irdeleme_ayarlari=dict(ird.VARSAYILAN_AYARLAR))
    html_yolu, excel_yolu = tr.yaz(os.path.join(tmpdir, "teslim"), rapor, "test")
    wb = _bolumler_tamam(html_yolu, excel_yolu, "el planı")

    bil = rapor.bolum("bilanco").tablolar[0]
    _ok("bilanço: TOPLAM satırı plan_bilancosu ile aynı, payların toplamı %100",
        bil.satirlar[-1][1] == round(b.plan_m2) and abs(sum(r[3] for r in bil.satirlar[:-1]) - 100.0) < 1e-6,
        f"{bil.satirlar[-1][1]} / {round(b.plan_m2)}")
    nuf = {r[0]: r for r in rapor.bolum("nufus").tablolar[0].satirlar}
    _ok("nüfus: alt ve üst nüfus bilançoyla aynı",
        abs(nuf["Nüfus (brüt yapı alanıyla)"][1] - b.alt_nufus) < 1e-6
        and abs(nuf["Nüfus (brüt yapı alanıyla)"][2] - b.ust_nufus) < 1e-6, str(nuf["Nüfus (brüt yapı alanıyla)"]))
    ek2 = rapor.bolum("ek2").tablolar[0].satirlar[:-1]
    _ok("Ek-2: satırlar ek2_ozeti ile aynı", [tuple(r[:4]) for r in ek2] == [tuple(x) for x in ek2_ozeti(b)])
    dop, _neden = tr.plan_dop_ozeti(QgsProject.instance())
    dop_b = rapor.bolum("dop")
    _ok("DOP: oran motorun özetiyle aynı (NİP & DOP sayfası çalışmadan, plan veritabanından)",
        dop is not None and dop_b.hesaplandi and yuzde(dop["dop_orani"]) in dop_b.notlar[0], dop_b.notlar[0][:120])
    kiyas = rapor.bolum("ek2_kiyas").tablolar[1]
    beklenen = [r["hucreler"][0]["fark_m2"] for r in nip_tablosu([s])]
    _ok("Ek-2 Kıyas: farklar nip_tablosu ile aynı", [r[3] for r in kiyas.satirlar] == beklenen)
    ird_b = rapor.bolum("irdeleme")
    _ok("İrdeleme: her irdelemenin özeti ve uyarıları", [t.baslik for t in ird_b.tablolar] == [x.baslik for x in sonuclar]
        and all(any(u in " ".join(map(str, sum(t.satirlar, []))) for u in x.uyarilar) or not x.uyarilar
                for t, x in zip(ird_b.tablolar, sonuclar)), f"{len(ird_b.tablolar)} irdeleme")
    den = rapor.bolum("denetim")
    turler = {r[0] for r in den.tablolar[0].satirlar}
    _ok("Plan denetimi: kayıtlı her denetim ve plan_denetimi'nin bütün türleri",
        all(any(n.startswith(ad) for n in den.notlar) for ad, _f in tr.DENETIM_KAYNAKLARI)
        and set(tr.denetim_turleri()) <= turler, "; ".join(den.notlar))
    var = {r[0] for r in rapor.bolum("varsayimlar").tablolar[0].satirlar}
    _ok("Varsayımlar: karma konut payı, yürüme eşikleri, irdeleme ayarları, DOP tavanı",
        {"Karma alanda konut payı (KonutPayi boşsa)", "DOP yasal tavanı", "İrdeleme nüfus sınırı"} <= var
        and any(v.startswith("Yürüme eşiği") for v in var))
    if wb is not None:
        _ok("Excel: bilanço sayfasında toplam alan", round(b.plan_m2) in _hucreler(wb, "Plan bilançosu"))

    # yeni bir denetim kaydedilince rapora kendiliğinden girer
    onceki = list(tr.DENETIM_KAYNAKLARI)
    try:
        tr.denetim_kaynagi_ekle("Deneme denetimi", lambda _p: [{"seviye": "not", "tur": "deneme türü", "katman": "x",
                                                                 "fid": 1, "aciklama": "deneme"}])
        r2 = tr.topla(QgsProject.instance(), harita=False)
        _ok("sonradan kaydedilen denetim rapora girer", "deneme türü" in
            {r[0] for r in r2.bolum("denetim").tablolar[0].satirlar}
            and r2.bolum("irdeleme").notlar[0].startswith(tr.HESAPLANMADI)
            and r2.bolum("ek2_kiyas").notlar[0].startswith(tr.HESAPLANMADI))
    finally:
        tr.DENETIM_KAYNAKLARI[:] = onceki
    QgsProject.instance().clear()


def test_panel(tmpdir):
    from qgis.PyQt.QtWidgets import QFileDialog

    from .test_dock_qgis import OFFLINE, Rig, pump
    from .test_irdeleme_qgis import _el_plani

    print("Teslim raporu: panel düğmesi")
    OFFLINE.install()
    alan, _cizgi, _fid = _el_plani(tmpdir, ad="panel")
    hedef = os.path.join(tmpdir, "panel_teslim.html")
    eski = QFileDialog.getSaveFileName
    QFileDialog.getSaveFileName = staticmethod(lambda *_a, **_k: (hedef, ""))
    rig = Rig()
    try:
        dock = rig.dock
        g = dock._ek2_girdiler["revizyon"]
        g["katman"].setLayer(alan)
        g["nufus"].setValue(800)
        pump(0.2)
        dock._on_ek2_hesapla()
        _ok("düğme Plan Çiz sayfasında, pafta düğmesinin altında",
            dock._plan_sayfasi.isAncestorOf(dock.btn_teslim_raporu)
            and dock.btn_pafta.parentWidget() is dock.btn_teslim_raporu.parentWidget())
        dock.btn_teslim_raporu.click()
        pump(0.3)
        excel = os.path.splitext(hedef)[0] + ".xlsx"
        _ok("panel: HTML ve Excel yazıldı, tarayıcıda açıldı", os.path.exists(hedef) and os.path.exists(excel)
            and any("panel_teslim.html" in u for u in OFFLINE.opened), str(rig.boxes.shown[-2:]))
        metin = Path(hedef).read_text(encoding="utf-8") if os.path.exists(hedef) else ""
        _ok("panel: eksik irdelemeler çalıştırıldı, Ek-2 Kıyas senaryosu raporda",
            len(dock._irdeleme_sonuclari) >= 10 and "Revizyon planı" in metin and "Hesaplanmadı: irdeleme" not in metin,
            f"{len(dock._irdeleme_sonuclari)} irdeleme")
        _bolumler_tamam(hedef, excel, "panel")
    finally:
        QFileDialog.getSaveFileName = eski
        rig.close()
        QgsProject.instance().clear()


def sentetik_rapor():
    """NIP_SENTETIK_QGZ projesinin raporu NIP_TESLIM_CIKTI'ya (gözden geçirme örneği; proje kaydedilmez)."""
    qgz, cikti = os.environ.get("NIP_SENTETIK_QGZ"), os.environ.get("NIP_TESLIM_CIKTI")
    if not qgz or not cikti or not os.path.exists(qgz):
        return
    from pln3113_nip.core import irdeleme as ird
    from pln3113_nip.core import teslim_raporu as tr
    print(f"Teslim raporu: {qgz}")
    proje = QgsProject.instance()
    proje.read(qgz)
    sonuclar = None
    with contextlib.suppress(ird.IrdelemeHatasi):
        sonuclar = ird.tumunu_calistir(proje)
    rapor = tr.topla(proje, irdeleme_sonuclari=sonuclar, irdeleme_ayarlari=dict(ird.VARSAYILAN_AYARLAR))
    html_yolu, excel_yolu = tr.yaz(cikti, rapor, "örnek")
    _bolumler_tamam(html_yolu, excel_yolu, "sentetik plan")
    proje.clear()


def run_all(tmpdir):
    from qgis.PyQt.QtGui import QFont

    QgsApplication.instance().setFont(QFont("Segoe UI", 9))
    sys.path.append(os.path.join(QgsApplication.prefixPath(), "python", "plugins"))
    from processing.core.Processing import Processing
    from qgis.analysis import QgsNativeAlgorithms
    QgsApplication.processingRegistry().addProvider(QgsNativeAlgorithms())
    Processing.initialize()
    test_plan(tmpdir)
    test_panel(tmpdir)
    sentetik_rapor()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("NIP_HANG_DUMP_S") or 1200), exit=True)
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(errors="backslashreplace")
    app = QgsApplication([], True)
    app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-teslim-")
    try:
        ok = run_all(tmpdir)
    except Exception:
        import traceback
        traceback.print_exc()
        ok = False
    shutil.rmtree(tmpdir, ignore_errors=True)
    sys.stdout.flush()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()
