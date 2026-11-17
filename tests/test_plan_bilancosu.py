# -*- coding: utf-8 -*-
"""Plan bilançosu: yoğunluk kademeleri ve brüt yapı alanı dağıtımı (QGIS'siz).

Çalıştırma: py -3 -m pytest pln3113_nip/tests/test_plan_bilancosu.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pln3113_nip.core.plan_bilancosu import KonutAdasi, dagit, kademe  # noqa: E402


@pytest.mark.parametrize("kod, deger, beklenen", [
    ("Dusuk51-120HA", None, (51.0, 120.0)),
    ("Orta121-250HA", None, (121.0, 250.0)),
    ("Yuksek251-400HA", "", (251.0, 400.0)),
    ("Orta121-250HA", 180, (180.0, 180.0)),     # YogunlukDeger kademenin yerine geçer
    ("Orta151-300HA", None, (151.0, 300.0)),    # mevcut konut
    ("Seyrek50HAAltinda", None, (0.0, 50.0)),   # alt sınır yok
    ("CokYuksek401HAUstunde", None, (401.0, 401.0)),  # üst sınır yok: alt sınırla
    ("CokYuksek401HAUstunde", 500, (500.0, 500.0)),
    (None, None, (0.0, 0.0)),
])
def test_kademe(kod, deger, beklenen):
    assert kademe(kod, deger)[:2] == beklenen


def test_kademe_uyarilari():
    assert "üst sınırı yok" in kademe("CokYuksek401HAUstunde")[2]
    assert "alt sınırı yok" in kademe("Seyrek50HAAltinda")[2]
    assert "seçilmemiş" in kademe(None)[2]
    assert kademe("Orta121-250HA")[2] is None


def test_brut_yapi_alani_dagitimi():
    # 2 ha orta + 1 ha düşük konut; pay (donatı + iç yol) 1,5 ha: konut alanına oranla 1 ha ve 0,5 ha.
    a = KonutAdasi("a", "ORTA", "Orta121-250HA", None, 20000.0)
    b = KonutAdasi("b", "DÜŞÜK", "Dusuk51-120HA", None, 10000.0)
    dagit([a, b], {None: 15000.0})
    assert a.brut_m2 == pytest.approx(30000.0) and b.brut_m2 == pytest.approx(15000.0)
    assert (a.alt_nufus, a.ust_nufus) == pytest.approx((3 * 121, 3 * 250))
    assert (b.alt_nufus, b.ust_nufus) == pytest.approx((1.5 * 51, 1.5 * 120))
    # Karşılaştırma: yalnız konut adası
    assert (a.alt_nufus_konut, a.ust_nufus_konut) == pytest.approx((2 * 121, 2 * 250))


def test_bolgeye_gore_dagitim():
    # Pay yalnız aynı planlama birimindeki konuta gider.
    a = KonutAdasi("a", "ORTA", "Orta121-250HA", None, 10000.0, bolge=1)
    b = KonutAdasi("b", "ORTA", "Orta121-250HA", None, 10000.0, bolge=2)
    dagit([a, b], {1: 10000.0})
    assert a.brut_m2 == pytest.approx(20000.0) and b.brut_m2 == pytest.approx(10000.0)


def test_pay_yoksa_brut_konut_alanidir():
    a = KonutAdasi("a", "ORTA", "Orta121-250HA", None, 10000.0)
    dagit([a], {})
    assert a.brut_m2 == 10000.0 and a.ust_nufus == pytest.approx(250.0)


def test_kademe_disindaki_yogunluk_degeri_uyarilir():
    # K8: planlamacının değeri kullanılır, kademenin Ek-1e aralığı dışındaysa uyarılır
    alt, ust, uyari = kademe("Orta121-250HA", 300)
    assert (alt, ust) == (300.0, 300.0) and "121-250 kişi/ha" in uyari and "dışında" in uyari
    assert kademe("Orta121-250HA", 180)[2] is None
    assert "50 kişi/ha altı" in kademe("Seyrek50HAAltinda", 80)[2]
    assert "401 kişi/ha üstü" in kademe("CokYuksek401HAUstunde", 300)[2]
    assert kademe("CokYuksek401HAUstunde", 500)[2] is None


def test_karma_ve_duzeysiz_konut_dagitimi():
    # K6: karma alan pay almaz, nüfusu alanı x YogunlukDeger. K8: düzeysiz konut YogunlukDeger'le ya da
    # varsayılan orta kademeyle, uyarıyla. Pay (1 ha) yalnız iki konut adasına: brüt 1,5'er ha.
    konut = KonutAdasi("k", "KONUT", "Orta121-250HA", None, 10000.0)
    karma = KonutAdasi("m", "TİCARET-KONUT ALANI", None, 300, 10000.0, karma=True)
    duzeysiz = KonutAdasi("d", "Konut Alanı", "Orta151-300HA", None, 10000.0, duzeysiz=True)
    degerli = KonutAdasi("v", "Konut Alanı", "Orta151-300HA", 80, 10000.0, duzeysiz=True, bolge=2)
    dagit([konut, karma, duzeysiz, degerli], {None: 10000.0})
    assert karma.brut_m2 == 10000.0 and (karma.alt_nufus, karma.ust_nufus) == pytest.approx((300.0, 300.0))
    assert konut.brut_m2 == pytest.approx(15000.0) and duzeysiz.brut_m2 == pytest.approx(15000.0)
    assert (duzeysiz.alt, duzeysiz.ust) == (151.0, 300.0) and "orta kademe (151-300 kişi/ha) varsayıldı" in duzeysiz.uyari
    assert (degerli.alt, degerli.ust) == (80.0, 80.0) and "YogunlukDeger (80 kişi/ha) kullanıldı" in degerli.uyari
