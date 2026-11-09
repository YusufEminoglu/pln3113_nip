# -*- coding: utf-8 -*-
"""Statü (sınır) türleri arazi kullanımı değildir: ad ve türden ayırt edilir (QGIS'siz).

Çalıştırma: py -3 -m pytest pln3113_nip/tests/test_statu.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pln3113_nip.core.ek2_kiyas import esle  # noqa: E402
from pln3113_nip.core.statu import MUDAHALE, statu_mu, statu_turu_mu  # noqa: E402


@pytest.mark.parametrize("ad, beklenen", [
    ("YENİDEN DÜZENLENECEK ALAN SINIRI", True),
    ("MEVCUT PLANDAKİ DURUMU KORUNACAK ALAN SINIRI", True),
    ("SAĞLIKLAŞTIRMA ALANI SINIRI", True),
    ("ASKERİ YASAK VE GÜVENLİK BÖLGESİ", True),
    ("KENTSEL SİT ALANI", True),
    ("AFETE MARUZ BÖLGE", True),
    ("ÖZEL PROJE ALANI SINIRI", True),
    ("ETAPLAMA SINIRI", True),
    ("YER ALTI SU KAYNAKLARI KORUMA KUŞAĞI", True),
    ("TOPLU KONUT ALANI SINIRI", True),
    ("MİLLİ PARK", True),
    # arazi kullanımları
    ("ASKERİ ALAN", False),
    ("PARK VE YEŞİL ALAN", False),
    ("EĞİTİM ALANI", False),
    ("SAĞLIK ALANI", False),
    ("DOĞAL VE EKOLOJİK YAPISI KORUNACAK ALAN", False),
    ("GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)", False),
    ("TARIM ALANI", False),
    ("", False),
    (None, False),
])
def test_statu_mu(ad, beklenen):
    assert statu_mu(ad) is beklenen


def test_tur_adi_ezer():
    assert statu_mu("SAĞLIK", "MudahaleSiniri") and not statu_mu("SAĞLIKLAŞTIRMA ALANI SINIRI", "SaglikTesisAlani")
    assert statu_turu_mu("SitAlanlari") and statu_turu_mu("PlanSiniri") and not statu_turu_mu("GelismeKonut")


def test_statu_ek2ye_girmez():
    # "sağlıklaştırma" sözcüğü sağlık donatısı, "milli park" park sayılmamalı
    assert esle("SAĞLIKLAŞTIRMA ALANI SINIRI") is None
    assert esle("MİLLİ PARK") is None and esle("TABİAT PARKI ALANI") is None
    assert esle("SAĞLIK ALANI") is not None


def test_mudahale_uclusu():
    assert [h for h, _a in MUDAHALE] == ["Y", "K", "S"]
    assert all(statu_mu(a) for _h, a in MUDAHALE)
