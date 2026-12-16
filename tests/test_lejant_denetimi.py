# -*- coding: utf-8 -*-
"""Lejant uyumu denetiminin saf karşılaştırması (core/lejant_denetimi.py), QGIS'siz.

Çalıştırma: py -3 -m pytest pln3113_nip/tests/test_lejant_denetimi.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pln3113_nip.core.lejant_denetimi import (  # noqa: E402
    FARKLI,
    LEJANTSIZ,
    RESMI_YOK,
    UYUMLU,
    nesne_karsilastir,
    renk_farki,
    renk_metni,
    sembol_farklari,
    stil_resmi_degil,
)

YESIL = (152, 230, 0, 255)


def _dolgu(renk=YESIL, kenar=(0, 0, 0, 255), sinif="SimpleFill", desen="style=solid", alt=None, opaklik=1.0):
    return {"tur": "alan", "opaklik": opaklik,
            "katmanlar": [{"sinif": sinif, "renk": renk, "kenar": kenar, "desen": desen, "alt": alt}]}


def test_renk_farki():
    assert renk_farki(YESIL, YESIL) == 0
    assert renk_farki(YESIL, (150, 232, 3, 255)) == 3
    assert renk_farki(YESIL, (0, 230, 0, 255)) == 152
    assert renk_farki(None, None) == 0 and renk_farki(None, YESIL) == 255
    assert renk_farki((1, 2, 3, 0), (200, 100, 50, 0)) == 0  # ikisi de tamamen saydam
    assert renk_metni((255, 0, 16, 255)) == "#ff0010" and "opak" in renk_metni((255, 0, 0, 128))


def test_ayni_sembol_ve_tolerans():
    assert sembol_farklari(_dolgu(), _dolgu()) == []
    assert sembol_farklari(_dolgu((157, 225, 4, 255)), _dolgu()) == []  # 5 birim: tolerans içinde
    farklar = sembol_farklari(_dolgu((200, 0, 0, 255)), _dolgu())
    assert len(farklar) == 1 and "renk #c80000" in farklar[0] and "resmî #98e600" in farklar[0]
    assert sembol_farklari(_dolgu((157, 225, 4, 255)), _dolgu(), tolerans=2) != []


def test_farklar():
    assert "kenar rengi" in sembol_farklari(_dolgu(kenar=(255, 0, 0, 255)), _dolgu())[0]
    assert "resim taraması" in sembol_farklari(_dolgu(sinif="RasterFill"), _dolgu())[0]
    assert "desen" in sembol_farklari(_dolgu(desen="style=dense4"), _dolgu())[0]
    assert "opaklık" in sembol_farklari(_dolgu(opaklik=0.5), _dolgu())[0]
    iki = dict(_dolgu(), katmanlar=_dolgu()["katmanlar"] * 2)
    assert "sembol katmanı" in sembol_farklari(_dolgu(), iki)[0]
    cizgi = {"tur": "cizgi", "opaklik": 1.0, "katmanlar": []}
    assert "sembol türü" in sembol_farklari(cizgi, _dolgu())[0]
    alt_g = {"tur": "nokta", "opaklik": 1.0, "katmanlar": [
        {"sinif": "FontMarker", "renk": (0, 0, 0, 255), "kenar": None, "desen": "chr=A", "alt": None}]}
    alt_r = {"tur": "nokta", "opaklik": 1.0, "katmanlar": [
        {"sinif": "FontMarker", "renk": (0, 0, 0, 255), "kenar": None, "desen": "chr=B", "alt": None}]}
    f = sembol_farklari(_dolgu(sinif="CentroidFill", alt=alt_g), _dolgu(sinif="CentroidFill", alt=alt_r))
    assert len(f) == 1 and f[0].startswith("alt sembol") and "desen" in f[0]


def test_nesne_karsilastir():
    assert nesne_karsilastir([_dolgu()], [_dolgu()]) == (UYUMLU, [])
    assert nesne_karsilastir([_dolgu()], []) == (RESMI_YOK, [])
    assert nesne_karsilastir([], []) == (UYUMLU, [])  # ikisi de çizmiyor
    assert nesne_karsilastir([], [_dolgu()]) == (LEJANTSIZ, [])
    assert nesne_karsilastir([_dolgu()], [_dolgu()], lejantta=False) == (LEJANTSIZ, [])
    durum, farklar = nesne_karsilastir([_dolgu((0, 0, 0, 255))], [_dolgu()])
    assert durum == FARKLI and farklar
    durum, farklar = nesne_karsilastir([_dolgu(), _dolgu()], [_dolgu()])
    assert durum == FARKLI and "2 sembolle" in farklar[0]


def test_stil_resmi_degil():
    assert not stil_resmi_degil([], True)
    assert not stil_resmi_degil([UYUMLU, UYUMLU, FARKLI], True)        # azınlık uyumsuz
    assert stil_resmi_degil([UYUMLU, FARKLI], True)                     # yarısı ve tür farklı
    assert not stil_resmi_degil([UYUMLU, FARKLI], False)                # yarısı ama tür aynı, tek kullanım
    assert stil_resmi_degil([FARKLI, LEJANTSIZ, FARKLI, UYUMLU], False)  # en az üç uyumsuz, çoğunluk
    assert not stil_resmi_degil([RESMI_YOK, RESMI_YOK], True)           # resmî gösterimi olmayan sayılmaz
