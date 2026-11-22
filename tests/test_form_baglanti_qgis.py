# -*- coding: utf-8 -*-
"""QGIS testi: kopyalanan / yeniden adlandırılan birleşik GeoPackage'ın açılır listeleri kendi dosyasına bağlanır.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_form_baglanti_qgis
"""
from __future__ import annotations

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

_RESULTS = []


def _ok(name, condition, detail=""):
    print(f"  [{'PASS' if condition else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))


def _kaynaklar(layer):
    out = set()
    for i in range(layer.fields().count()):
        kur = layer.editorWidgetSetup(i)
        if kur.type() == "ValueRelation":
            out.add(kur.config().get("LayerSource", "").split("|")[0])
    return out


def _stil_kaynaklari(path, tablo):
    con = sqlite3.connect(path)
    try:
        q = con.execute("SELECT styleQML FROM layer_styles WHERE f_table_name = ? AND useAsDefault = 1 "
                        "ORDER BY id DESC LIMIT 1", (tablo,)).fetchone()[0]
    finally:
        con.close()
    import re
    out = set()
    for m in re.finditer(r"<Option [^>]*>", q):
        tag = m.group(0)
        if 'name="LayerSource"' in tag:
            v = re.search(r'value="([^"]*)"', tag)
            if v:
                out.add(v.group(1).split("|")[0])
    return out


def main():
    app = QgsApplication([], False)
    app.initQgis()
    from pln3113_nip.core.nip_birlesik import (baglantilari_coz, create_birlesik_workspace,
                                                form_baglantilarini_izle, form_stillerini_yenile)
    tmp = Path(tempfile.mkdtemp(prefix="nip_form_"))
    try:
        ilk = create_birlesik_workspace(str(tmp / "ilk.gpkg"))
        kopya = tmp / "kopya_onarilmis.gpkg"
        shutil.copy(ilk, kopya)
        os.remove(ilk)  # eski dosya artık yok: stil hâlâ onu gösteriyor
        _ok("kopyanın varsayılan stili eski dosyayı gösterir",
            any(Path(s).name == "ilk.gpkg" for s in _stil_kaynaklari(str(kopya), "nip_cizgi")))

        project = QgsProject.instance()
        form_baglantilarini_izle(project)
        lyr = QgsVectorLayer(f"{kopya}|layername=nip_cizgi", "kopya — nip_cizgi", "ogr")
        project.addMapLayer(lyr)
        ks = _kaynaklar(lyr)
        _ok("eklenen katmanın listeleri kendi dosyasına bağlı",
            ks and all(os.path.samefile(k, kopya) for k in ks), str(ks))

        n = form_stillerini_yenile(str(kopya))
        _ok("form stilleri üç katmana yeniden yazıldı", n == 3, str(n))
        for t in ("nip_alan", "nip_cizgi", "nip_nokta"):
            ss = _stil_kaynaklari(str(kopya), t)
            _ok(f"{t}: kayıtlı stil kopyanın kendisini gösterir",
                ss and all(os.path.samefile(s, kopya) for s in ss), str(ss))
        project.clear()
        baglantilari_coz()
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{sum(_RESULTS)}/{len(_RESULTS)} PASS")
    app.exitQgis()
    sys.exit(0 if all(_RESULTS) else 1)


if __name__ == "__main__":
    main()
