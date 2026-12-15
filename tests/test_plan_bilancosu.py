# -*- coding: utf-8 -*-
"""Plan bilançosu: yoğunluk kademeleri ve brüt yapı alanı dağıtımı (QGIS'siz).

Çalıştırma: py -3 -m pytest pln3113_nip/tests/test_plan_bilancosu.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pln3113_nip.core.plan_bilancosu import (  # noqa: E402
    KonutAdasi,
    dagit,
    hedef_yogunluk_onerisi,
    kademe,
    kademe_adi,
    kademe_slider_araligi,
    karma_konut_adasi,
    karma_konut_orani,
    karma_pay_uyarisi,
    karma_uyarisi,
    oneri_metni,
)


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
    # K6b: karma alanın konut payı (varsayılan %30, MPYY md. 21/10) konut gibi paya katılır ve pay alır; nüfusu
    # brüt konut alanı x YogunlukDeger. K8: düzeysiz konut YogunlukDeger'le ya da varsayılan orta kademeyle,
    # uyarıyla. Pay (1 ha) bölge None'daki üç parçaya: konut 1 ha + düzeysiz 1 ha + karma konut kısmı 0,3 ha = 2,3 ha.
    konut = KonutAdasi("k", "KONUT", "Orta121-250HA", None, 10000.0)
    karma = KonutAdasi("m", "TİCARET-KONUT ALANI", None, 300, 10000.0, karma=True)
    duzeysiz = KonutAdasi("d", "Konut Alanı", "Orta151-300HA", None, 10000.0, duzeysiz=True)
    degerli = KonutAdasi("v", "Konut Alanı", "Orta151-300HA", 80, 10000.0, duzeysiz=True, bolge=2)
    dagit([konut, karma, duzeysiz, degerli], {None: 10000.0})
    carpan = 1.0 + 10000.0 / 23000.0
    assert konut.brut_m2 == pytest.approx(10000.0 * carpan) and duzeysiz.brut_m2 == pytest.approx(10000.0 * carpan)
    assert karma.brut_m2 == pytest.approx(3000.0 * carpan)  # eski K6'da 10000 (pay almazdı)
    assert (karma.alt_nufus, karma.ust_nufus) == pytest.approx((0.3 * carpan * 300.0, 0.3 * carpan * 300.0))
    assert (karma.alt_nufus, karma.ust_nufus) == pytest.approx((129.13, 129.13), abs=0.01)
    assert (duzeysiz.alt, duzeysiz.ust) == (151.0, 300.0) and "orta kademe (151-300 kişi/ha) varsayıldı" in duzeysiz.uyari
    assert (degerli.alt, degerli.ust) == (80.0, 80.0) and "YogunlukDeger (80 kişi/ha) kullanıldı" in degerli.uyari


@pytest.mark.parametrize("ham, oran, varsayilan", [
    (None, 0.30, True), ("", 0.30, True), (0, 0.30, True), (-5, 0.30, True), (101, 0.30, True), ("abc", 0.30, True),
    (float("nan"), 0.30, True), (50, 0.50, False), ("40", 0.40, False), (100, 1.0, False), (0.5, 0.005, False),
])
def test_karma_konut_orani(ham, oran, varsayilan):
    assert karma_konut_orani(ham) == (pytest.approx(oran), varsayilan)


def test_karma_varsayilan_yuzde_30_dagitimi():
    # 2 ha orta konut + 1 ha karma (YogunlukDeger 200, konut payı belirtilmedi: %30 = 0,3 ha); pay 1,5 ha.
    # Konut havuzu 2,3 ha: çarpan 1 + 1,5/2,3. Konut brüt 3,30435 ha, karma brüt 0,49565 ha.
    konut = KonutAdasi("k", "KONUT", "Orta121-250HA", None, 20000.0)
    karma = karma_konut_adasi("m", "TİCARET-KONUT ALANI", None, 200, None, 10000.0)
    assert karma.karma and karma.payi_varsayilan and karma.konut_orani == pytest.approx(0.3)
    dagit([konut, karma], {None: 15000.0})
    assert konut.brut_m2 == pytest.approx(33043.478, abs=0.001) and karma.brut_m2 == pytest.approx(4956.522, abs=0.001)
    assert (konut.alt_nufus, konut.ust_nufus) == pytest.approx((399.83, 826.09), abs=0.01)
    assert karma.alt_nufus == pytest.approx(99.13, abs=0.01) and karma.ust_nufus == pytest.approx(99.13, abs=0.01)
    assert karma.alt_nufus_konut == pytest.approx(60.0)  # yalnız konut alanı: 0,3 ha x 200
    assert karma.konut_alani_m2 == pytest.approx(3000.0)


def test_karma_konut_payi_girilmis():
    # Aynı plan, KonutPayi = 50: karma konut kısmı 0,5 ha, havuz 2,5 ha, çarpan 1,6 (tam sayılar).
    konut = KonutAdasi("k", "KONUT", "Orta121-250HA", None, 20000.0)
    karma = karma_konut_adasi("m", "TİCARET-KONUT ALANI", None, 200, 50, 10000.0)
    assert not karma.payi_varsayilan and karma.konut_orani == pytest.approx(0.5)
    dagit([konut, karma], {None: 15000.0})
    assert konut.brut_m2 == pytest.approx(32000.0) and karma.brut_m2 == pytest.approx(8000.0)
    assert karma.ust_nufus == pytest.approx(160.0) and konut.alt_nufus == pytest.approx(3.2 * 121)


def test_karma_kademesi_ve_yogunluk_degeri_onceligi():
    # KarmaKademe yalnız YogunlukDeger yokken geçerli; ikisi de yoksa nüfus 0 (None döner, karma_uyarisi)
    kademeli = karma_konut_adasi("m", "TİCARET-KONUT ALANI", "Orta121-250HA", None, None, 10000.0)
    assert kademeli.kod == "Orta121-250HA" and kademeli.deger is None
    dagit([kademeli], {})  # pay yok: brüt = konut kısmı 0,3 ha
    assert kademeli.brut_m2 == pytest.approx(3000.0)
    assert (kademeli.alt_nufus, kademeli.ust_nufus) == pytest.approx((0.3 * 121, 0.3 * 250))
    ikisi = karma_konut_adasi("m", "TİCARET-KONUT ALANI", "Orta121-250HA", 300, None, 10000.0)
    assert ikisi.kod is None and ikisi.deger == 300  # YogunlukDeger kazanır
    dagit([ikisi], {})
    assert (ikisi.alt, ikisi.ust) == (300.0, 300.0) and ikisi.uyari is None
    assert karma_konut_adasi("m", "TİCARET-KONUT ALANI", None, None, None, 10000.0) is None
    assert karma_konut_adasi("m", "TİCARET-KONUT ALANI", "Yok", 0, None, 10000.0) is None  # geçersiz kod, değer 0


def test_karma_uyarilari():
    a = karma_konut_adasi("a", "TİCARET-KONUT ALANI", None, 200, None, 10000.0, ada="ada 3")
    b = karma_konut_adasi("b", "TİCARET-KONUT ALANI", None, 200, 40, 10000.0, ada="ada 4")
    metin = karma_pay_uyarisi([a, b])
    assert "%30 varsayıldı (MPYY md. 21/10)" in metin and "ada 3" in metin and "ada 4" not in metin
    assert karma_pay_uyarisi([b]) is None
    assert "Karma adalara yoğunluk ata" in karma_uyarisi([("TİCARET-KONUT ALANI", "ada 8")])


def _hedef_plani():
    # a: 1 ha orta, b: 2 ha yüksek (serbest); c: 1 ha orta, YogunlukDeger 100 (sabit). Pay yok: brüt = alan.
    a = KonutAdasi("a", "ORTA", "Orta121-250HA", None, 10000.0)
    b = KonutAdasi("b", "YÜKSEK", "Yuksek251-400HA", None, 20000.0)
    c = KonutAdasi("c", "ORTA", "Orta121-250HA", 100, 10000.0)
    dagit([a, b, c], {})
    return a, b, c


def test_hedef_onerisi_ulasilabilir():
    a, b, c = _hedef_plani()
    # alt toplam 121 + 2x251 + 100 = 723, üst 250 + 2x400 + 100 = 1150; hedef 1000 -> t = 277/427
    s = hedef_yogunluk_onerisi([a, b, c], 1000)
    assert s["ulasilabilir"] and s["alt_toplam"] == pytest.approx(723.0) and s["ust_toplam"] == pytest.approx(1150.0)
    assert s["t"] == pytest.approx(277.0 / 427.0)
    assert s["yogunluk"] == {"a": 205, "b": 348}  # 121 + 0,6487 x 129 = 204,7; 251 + 0,6487 x 149 = 347,7
    assert s["sabit_nufus"] == pytest.approx(100.0) and s["yuvarlanmis_nufus"] == pytest.approx(205 + 2 * 348 + 100)
    metin = oneri_metni(s)
    assert "%65 noktası" in metin and "Orta adalarda 205 kişi/ha" in metin and "Yüksek adalarda 348 kişi/ha" in metin


def test_hedef_onerisi_ulasilamaz():
    a, b, c = _hedef_plani()
    alt = hedef_yogunluk_onerisi([a, b, c], 600)  # alt sınır 723: 123 kişi eksik
    assert not alt["ulasilabilir"] and alt["yon"] == "alt" and alt["t"] == 0.0 and alt["fark"] == pytest.approx(-123.0)
    assert alt["yogunluk"] == {"a": 121, "b": 251}
    assert "ulaşılamıyor" in oneri_metni(alt) and "123 kişi altında" in oneri_metni(alt)
    ust = hedef_yogunluk_onerisi([a, b, c], 1300)  # üst sınır 1150: 150 kişi fazla
    assert not ust["ulasilabilir"] and ust["yon"] == "ust" and ust["t"] == 1.0 and ust["fark"] == pytest.approx(150.0)
    assert ust["yogunluk"] == {"a": 250, "b": 400} and "150 kişi üstünde" in oneri_metni(ust)


def test_hedef_onerisi_sabit_adalar():
    a, b, c = _hedef_plani()
    # c sabit (YogunlukDeger dolu) hiç değişmez; açıkça sabitlenen a da kendi alt nüfusuyla (121) toplama girer
    s = hedef_yogunluk_onerisi([a, b, c], 1000, sabitler={"a", "c"})
    assert set(s["yogunluk"]) == {"b"} and s["sabit_nufus"] == pytest.approx(221.0)
    assert s["alt_toplam"] == pytest.approx(221.0 + 502.0) and s["ust_toplam"] == pytest.approx(221.0 + 800.0)
    assert s["yogunluk"]["b"] == round(251 + (1000 - 723) / (1021 - 723) * 149)
    hepsi = hedef_yogunluk_onerisi([a, b, c], 1000, sabitler={"a", "b", "c"})
    assert hepsi["yogunluk"] == {} and "serbest konut adası yok" in oneri_metni(hepsi)


def test_kademe_slider_araligi_ve_adi():
    assert kademe_slider_araligi("Seyrek50HAAltinda") == (1.0, 50.0)
    assert kademe_slider_araligi("Orta151-300HA") == (151.0, 300.0)
    assert kademe_slider_araligi("CokYuksek601HAUstunde") == (601.0, 1202.0)
    assert kademe_slider_araligi(None) == (0.0, 0.0)
    assert [kademe_adi(k) for k in ("Dusuk51-120HA", "CokYuksek401HAUstunde", "Orta151-300HA")] == [
        "Düşük", "Çok yüksek", "Orta"]
