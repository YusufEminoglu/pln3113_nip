# -*- coding: utf-8 -*-
"""Kullanım rehberini açar: eklentiyle gelen HTML (çevrimdışı da açılır), yoksa geophilo.com."""
from __future__ import annotations

from pathlib import Path

REHBER_DOSYASI = Path(__file__).resolve().parent.parent / "docs" / "kullanim_rehberi.html"
CEVRIMICI = "https://geophilo.com/pln3113_nip/"


def rehber_adresi(bolum: str = ""):
    from qgis.PyQt.QtCore import QUrl
    if REHBER_DOSYASI.is_file():
        url = QUrl.fromLocalFile(str(REHBER_DOSYASI))
        if bolum:
            url.setFragment(bolum)
        return url
    return QUrl(CEVRIMICI + (f"#{bolum}" if bolum else ""))


def rehberi_ac(bolum: str = "") -> None:
    from qgis.PyQt.QtGui import QDesktopServices
    QDesktopServices.openUrl(rehber_adresi(bolum))
