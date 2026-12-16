# -*- coding: utf-8 -*-
"""Ada künyesinin QGIS'siz hesapları (core/ada_kunyesi.py): nüfus kaynağı, kendi payları, ihtiyaçlar, emisyon.

Çalıştırma: py -3 -m pytest pln3113_nip/tests/test_ada_kunyesi.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pln3113_nip.core import ada_kunyesi as ak  # noqa: E402
from pln3113_nip.core.tire_constants import OKUL_CAGI_PAYLARI  # noqa: E402


def test_ada_nufusu_yogunluk_degeri_ve_kademe_ortasi():
    # 1,5 ha brüt, YogunlukDeger 200: 300 kişi
    assert ak.ada_nufusu(15000.0, 200.0, 200.0, True) == (pytest.approx(300.0), "YogunlukDeger")
    # boş değer: orta kademe 120-250'nin ortası 185 kişi/ha
    n, kaynak = ak.ada_nufusu(15000.0, 120.0, 250.0, False)
    assert kaynak == "kademe ortası" and n == pytest.approx(1.5 * 185.0)
    assert ak.ada_nufusu(-5.0, 100.0, 100.0, True)[0] == 0.0


def test_kendi_paylari():
    # brüt 15.000, konut 10.000: 5.000 m² pay; plan donatı 30.000, iç yol 10.000 -> 3/4 donatı, 1/4 yol
    d, y = ak.kendi_paylari(15000.0, 10000.0, 30000.0, 10000.0)
    assert d == pytest.approx(3750.0) and y == pytest.approx(1250.0) and d + y == pytest.approx(5000.0)
    assert ak.kendi_paylari(10000.0, 10000.0, 1.0, 1.0) == (0.0, 0.0)
    assert ak.kendi_paylari(12000.0, 10000.0, 0.0, 0.0) == (0.0, 0.0)


def test_dop_adlari_ve_girer_mi():
    assert ak.dop_sinifi_adi("DOP İÇİ - KAMU (KESİNTİ)") == "kamu (kesinti)"
    assert ak.dop_sinifi_adi("DOP İÇİ - ÖZEL (TAHSİS)") == "özel (tahsis)"
    assert ak.dop_sinifi_adi("DOP DIŞI (HARİÇ)") == "harice"
    assert ak.dop_sinifi_adi("DOP İÇİ - KAMU (KESİNTİ)", True).startswith("kamu (kesinti) (ad tanınmadı")
    assert ak.dop_girer_mi("DOP İÇİ", "DOP İÇİ - ÖZEL (TAHSİS)")
    assert not ak.dop_girer_mi("DOP DIŞI", "DOP DIŞI (HARİÇ)")
    assert not ak.dop_girer_mi("DOP İÇİ", "FONKSİYONSUZ (HESAP DIŞI)")


def test_ihtiyaclar_emisyon_otopark():
    k = ak.kunye_ayari()
    assert k == ak.KUNYE_VARSAYILANLARI
    su, atiksu, atik = ak.gunluk_ihtiyac(1000.0, k)
    assert su == pytest.approx(120.0) and atiksu == pytest.approx(96.0) and atik == pytest.approx(1090.0)
    km, co2, nox, pm = ak.emisyon(100.0, k)
    assert km == pytest.approx(1000.0) and co2 == pytest.approx(182.0) and nox == pytest.approx(0.41)
    assert pm == pytest.approx(0.016)
    arac, genel, m2 = ak.otopark(1000.0, {"arac_sahipligi": 200.0, "genel_pay": 15.0, "birim_alan": 20.0})
    assert (arac, genel, m2) == (pytest.approx(200.0), pytest.approx(30.0), pytest.approx(600.0))
    o = ak.okul_cagi(1000.0, OKUL_CAGI_PAYLARI)
    assert o["toplam"] == pytest.approx(1000.0 * sum(OKUL_CAGI_PAYLARI.values()))


def test_kunye_ayari_ve_kaynaklar():
    # okunamayan, sıfır ve eksi değer varsayılana döner; geçerli değer kullanılır
    k = ak.kunye_ayari({"su_l_kisi_gun": "x", "co2_g_km": 0, "nox_g_km": -1, "yolculuk_km": 7})
    assert k["su_l_kisi_gun"] == 120.0 and k["co2_g_km"] == 182.0 and k["nox_g_km"] == 0.41 and k["yolculuk_km"] == 7.0
    assert set(ak.KAYNAKLAR) == set(ak.KUNYE_VARSAYILANLARI) == set(ak.KUNYE_ETIKETLERI)
    assert "İller Bankası" in ak.KAYNAKLAR["su_l_kisi_gun"] and "TÜİK" in ak.KAYNAKLAR["kati_atik_kg_kisi_gun"]
    assert "EMEP/EEA" in ak.KAYNAKLAR["co2_g_km"] and "JICA" in ak.KAYNAKLAR["yolculuk_km"]
    assert "doğrulanmadı" in ak.KAYNAKLAR["atiksu_orani"]
    metin = ak.varsayim_metni(k)
    assert metin.startswith("Mevzuatta sabit değil; literatür değeri: ") and "Ayarlar" in metin


def test_teslim_raporu_kunye_satirlari():
    from pln3113_nip.core import teslim_raporu as tr
    satir = {k: (d, kay) for k, d, kay in tr.kunye_varsayim_satirlari({"kunye_katsayilari": {"yolculuk_km": 12}})}
    assert satir["Ada künyesi: ortalama otomobil yolculuğu"][0] == "12 km"
    assert satir["Ada künyesi: su ihtiyacı"][0] == "120 l/kişi/gün"
    assert all(kay.startswith("Mevzuatta sabit değil") for _d, kay in satir.values())
