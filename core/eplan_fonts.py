# -*- coding: utf-8 -*-
"""e-Plan merkez sembolü yazı tiplerini MPYY Studio eklentisinden yükler.

Resmî SLD'lerdeki merkez sembolleri e-Plan yazı tiplerinin glifleridir
(ttf://NIP_10_2#0x0062 gibi). Bu yazı tiplerinin yeniden dağıtım hakkı
doğrulanmadığı için pln3113_nip onları içermez; MPYY Studio eklentisi
(planx_mpyy_studio) kurulu olmalıdır. metadata.txt bu yüzden
plugin_dependencies=MPYY Studio bildirir. Yazı tipi bulunamazsa QGIS sembolü
düz bir daire olarak çizer.
"""
from __future__ import annotations

import contextlib
import re
from functools import lru_cache
from pathlib import Path

from qgis.PyQt.QtGui import QFontDatabase

from .nip_workspace import SLD_DIR

STUDIO_KLASORU = "planx_mpyy_studio"
# SLD'deki aile adı -> MPYY Studio'daki dosyanın gerçek aile adı
AILE_ESLEME = {"Intelli Eplan": "Intelli Eplan Extra"}
_YUKLENEN = {}


@lru_cache(maxsize=None)
def gerekli_aileler() -> tuple:
    """SLD'lerin başvurduğu yazı tipi aileleri (Tahoma gibi sistem fontları hariç)."""
    aileler = set()
    for sld in SLD_DIR.glob("*.sld"):
        aileler |= set(re.findall(r"ttf://([^#<]+)#", sld.read_text(encoding="utf-8")))
    return tuple(sorted(a for a in aileler if a not in ("Tahoma", "Arial")))


def studio_font_klasoru() -> Path | None:
    """MPYY Studio'nun resources/fonts klasörü: QGIS eklenti yolları, sonra kardeş klasör."""
    adaylar = []
    with contextlib.suppress(Exception):  # qgis.utils QGIS masaüstü dışında eksik olabilir
        import qgis.utils
        adaylar += [Path(p) / STUDIO_KLASORU for p in qgis.utils.plugin_paths]
        adaylar.append(Path(qgis.utils.home_plugin_path) / STUDIO_KLASORU)
    adaylar.append(Path(__file__).resolve().parents[2] / STUDIO_KLASORU)
    for aday in adaylar:
        klasor = aday / "resources" / "fonts"
        if klasor.is_dir():
            return klasor
    return None


def _mevcut_aileler() -> set:
    try:  # Qt6 (QGIS 4): statik
        return set(QFontDatabase.families())
    except TypeError:  # Qt5: örnek üzerinden
        return set(QFontDatabase().families())


def eplan_fontlarini_yukle() -> dict:
    """Eksik e-Plan ailelerini MPYY Studio klasöründen uygulamaya kaydeder.

    Dönüş: {"studio": klasör ya da None, "yuklenen": [...], "eksik": [...]}.
    Uygulamanın varsayılan yazı tipi korunur (sembol fontları arayüzü bozmasın).
    """
    gerekli = gerekli_aileler()
    mevcut = _mevcut_aileler()
    klasor = studio_font_klasoru()
    yuklenen = []
    if klasor is not None:
        from qgis.PyQt.QtWidgets import QApplication
        app = QApplication.instance()
        once = app.font() if app is not None else None
        dosyalar = {p.stem.lower(): p for p in klasor.glob("*") if p.suffix.lower() in (".ttf", ".otf")}
        for aile in gerekli:
            if aile in mevcut or AILE_ESLEME.get(aile) in mevcut:
                continue
            adaylar = [p for stem, p in dosyalar.items() if stem == aile.lower() or stem.startswith(aile.lower())]
            for yol in adaylar:
                if str(yol) in _YUKLENEN:
                    continue
                font_id = QFontDatabase.addApplicationFont(str(yol))
                if font_id >= 0:
                    _YUKLENEN[str(yol)] = font_id
                    yuklenen += QFontDatabase.applicationFontFamilies(font_id)
        if app is not None and once is not None and app.font().family() != once.family():
            app.setFont(once)
        mevcut = _mevcut_aileler()
    eksik = [a for a in gerekli if a not in mevcut and AILE_ESLEME.get(a) not in mevcut]
    return {"studio": str(klasor) if klasor else None, "yuklenen": sorted(set(yuklenen)), "eksik": eksik}


def sld_aile_esle(text: str) -> str:
    """SLD'de kurulu olmayan aile adını MPYY Studio'daki gerçek adla değiştirir."""
    mevcut = _mevcut_aileler()
    for sld_adi, gercek in AILE_ESLEME.items():
        if sld_adi not in mevcut and gercek in mevcut:
            text = text.replace(f"ttf://{sld_adi}#", f"ttf://{gercek}#")
    return text
