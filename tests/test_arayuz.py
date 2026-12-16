# -*- coding: utf-8 -*-
"""Ortak arayüz yardımcıları, QGIS'siz: sütun tahmini, Türkçe sayı ve yüzde biçimi.

Çalıştırma: py -3 -m pytest pln3113_nip/tests/test_arayuz.py
"""
from __future__ import annotations

import math
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pln3113_nip.core.arayuz import (  # noqa: E402
    ALAN_BENZERI,
    hata_metni,
    katla,
    sayi,
    sutun_tahmin,
    uyari_metni,
    yuzde,
)

# 2SFCA, nüfus ve fonksiyon sayfalarının aday listeleri (B aşamasında sayfalara taşınacak biçim)
KAPASITE = ("kapasite", "capacity", "ogrenci", "yatak", "kontenjan")
NUFUS = ("nufus", "pop", "population", "brut_nufus", "bagimsizbolumsayi", "hane")
FONKSIYON = ("Ort__Detay", "Ort_Detay", "nipfonksiyon", "plan_fonksiyon", "fonksiyon", "kullanim")
ESKI_2SFCA_KAPASITE = KAPASITE + ("alan",)  # bugünkü listede "alan" da var


# ---------------------------------------------------------------------------
# Kabul ölçütleri (DEVELOPMENT_SET_v1.15 A1)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ad", ["kapasite", "KAPASİTE", "Kapasite", "KAPASITE", "kapasıte"])
def test_kapasite_her_yazimda_secilir(ad):
    alanlar = [("id", "sayi"), ("alan_m2", "sayi"), ("ad", "metin"), (ad, "sayi")]
    assert sutun_tahmin(alanlar, KAPASITE, "sayi") == ad


@pytest.mark.parametrize("ad", ["NÜFUS", "Nüfus", "nufus", "NUFUS"])
def test_nufus_her_yazimda_secilir(ad):
    alanlar = [("fid", "sayi"), ("alan_m2", "sayi"), (ad, "sayi")]
    assert sutun_tahmin(alanlar, NUFUS, "sayi") == ad


@pytest.mark.parametrize("ad", ["Fonksiyon", "FONKSİYON", "plan_fonksiyon", "Plan_Fonksiyon"])
def test_fonksiyon_secilir_id_secilmez(ad):
    alanlar = [("id", "sayi"), ("alan_m2", "sayi"), (ad, "metin")]
    assert sutun_tahmin(alanlar, FONKSIYON, "metin") == ad


def test_alan_m2_kapasite_ve_nufus_icin_secilmez():
    alanlar = [("id", "sayi"), ("ad", "metin"), ("alan_m2", "sayi")]
    assert sutun_tahmin(alanlar, ESKI_2SFCA_KAPASITE, "sayi") is None
    assert sutun_tahmin(alanlar, NUFUS, "sayi") is None
    # türü bilinmeyen ad listesinde de (QGIS'siz) alan sütunu elenir
    assert sutun_tahmin(["id", "alan_m2"], ESKI_2SFCA_KAPASITE) is None


def test_sayisal_sutun_fonksiyon_icin_secilmez():
    alanlar = [("fonksiyon", "sayi"), ("fonksiyon_kodu", "sayi"), ("id", "sayi")]
    assert sutun_tahmin(alanlar, FONKSIYON, "metin") is None


# ---------------------------------------------------------------------------
# Sıra ve ayrıntılar
# ---------------------------------------------------------------------------

def test_tam_ad_katlanmis_addan_once_gelir():
    alanlar = [("Nufus", "sayi"), ("nufus", "sayi")]
    assert sutun_tahmin(alanlar, ("nufus",), "sayi") == "nufus"


def test_aday_sirasi_onceliklidir():
    alanlar = [("yatak", "sayi"), ("kapasite", "sayi")]
    assert sutun_tahmin(alanlar, KAPASITE, "sayi") == "kapasite"


def test_ayrac_ve_buyuk_harf_duyarsiz_tam_ad():
    alanlar = [("BagimsizBolumSayi", "sayi")]
    assert sutun_tahmin(alanlar, ("bagimsiz_bolum_sayi",), "sayi") == "BagimsizBolumSayi"
    assert sutun_tahmin([("Ort_Detay", "metin")], ("Ort__Detay",), "metin") == "Ort_Detay"


def test_bas_sozcuk_sondadir():
    # Türkçe ad tamlamasında baş sözcük sondadır: "toplam_nufus" nüfus, "nufus_yogunlugu" yoğunluk.
    alanlar = [("nufus_yogunlugu", "sayi"), ("toplam_nufus", "sayi")]
    assert sutun_tahmin(alanlar, ("nufus",), "sayi") == "toplam_nufus"
    assert sutun_tahmin([("okul_kapasitesi", "sayi")], KAPASITE, "sayi") == "okul_kapasitesi"
    assert sutun_tahmin([("nufus_2025", "sayi")], NUFUS, "sayi") == "nufus_2025"


def test_parca_siniri_son_care():
    assert sutun_tahmin([("nufus_toplam", "sayi")], ("nufus",), "sayi") == "nufus_toplam"
    assert sutun_tahmin([("kapasite_sayisi", "sayi")], KAPASITE, "sayi") == "kapasite_sayisi"


def test_kisa_aday_yalniz_tam_parcayla_eslesir():
    alanlar = [("idari_birim", "metin"), ("kadastro_id", "sayi")]
    assert sutun_tahmin(alanlar, ("id",)) == "kadastro_id"
    assert sutun_tahmin([("population", "sayi")], ("pop",), "sayi") is None
    assert sutun_tahmin([("pop_2025", "sayi")], ("pop",), "sayi") == "pop_2025"


def test_alt_dize_esleşmez():
    # "kalan" içinde "alan" geçer ama ayrı bir parça değildir: yasak değildir.
    alanlar = [("kalan_kapasite", "sayi")]
    assert sutun_tahmin(alanlar, KAPASITE, "sayi") == "kalan_kapasite"
    assert sutun_tahmin([("toplamnufus", "sayi")], ("nufus",), "sayi") is None


@pytest.mark.parametrize("ad", ["alan_m2", "Alan", "ALANI", "AdaAlani", "Shape_Area", "SHAPE_Leng",
                                "area", "m2", "alanm2", "yuzolcumu", "Alan_Hektar", "yol_uzunluğu",
                                "Cevresi"])
def test_alan_benzeri_sayisal_sutun_elenir(ad):
    assert sutun_tahmin([(ad, "sayi")], (ad,), "sayi") is None
    assert sutun_tahmin([(ad, "sayi")], (ad,)) is None


def test_yasak_metin_sutununa_uygulanmaz():
    alanlar = [("alan_m2", "sayi"), ("alan_kullanimi", "metin")]
    assert sutun_tahmin(alanlar, ("kullanim",), "metin") == "alan_kullanimi"


def test_yasak_bos_verilirse_alan_secilir():
    alanlar = [("id", "sayi"), ("alan_m2", "sayi")]
    assert sutun_tahmin(alanlar, ("alan",), "sayi", yasak=()) == "alan_m2"


def test_ek_yasak_sozcugu():
    alanlar = [("nufus_yogunlugu", "sayi")]
    assert sutun_tahmin(alanlar, NUFUS, "sayi") == "nufus_yogunlugu"
    assert sutun_tahmin(alanlar, NUFUS, "sayi", yasak=ALAN_BENZERI + ("yogunluk",)) is None


def test_tur_bilinmeyen_ad_her_ture_uyar():
    assert sutun_tahmin(["id", "Kapasite"], KAPASITE, "sayi") == "Kapasite"
    assert sutun_tahmin(["id", "Fonksiyon"], FONKSIYON, "metin") == "Fonksiyon"


def test_bos_girdiler():
    assert sutun_tahmin(None, KAPASITE) is None
    assert sutun_tahmin([], KAPASITE) is None
    assert sutun_tahmin([("kapasite", "sayi")], ()) is None
    assert sutun_tahmin([("kapasite", "sayi")], None) is None


def test_gecersiz_tur_reddedilir():
    with pytest.raises(ValueError):
        sutun_tahmin([("a", "sayi")], ("a",), "number")


def test_katla():
    assert katla("KAPASİTE") == katla("Kapasite") == katla("kapasıte") == "kapasite"
    assert katla("ÇİĞDEM ŞÖLEN ÜÇ") == "cigdem solen uc"
    assert katla("İ".lower()) == "i"  # Python'un "i̇" (noktalı) küçültmesi de tek i olur


# ---------------------------------------------------------------------------
# Türkçe sayı ve yüzde (A3)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("deger, basamak, beklenen", [
    (12345, 0, "12.345"),
    (12345.0, 0, "12.345"),
    (36.444, 2, "36,44"),
    (36.4, 2, "36,40"),
    (0.068, 3, "0,068"),
    (1234567.891, 2, "1.234.567,89"),
    (-1234.5, 1, "-1.234,5"),
    (2.675, 2, "2,68"),      # yarım yukarı (Excel gibi), ikili kayan noktada 2,67 olmaz
    (0.5, 0, "1"),
    (-0.001, 2, "0,00"),     # "-0,00" yazılmaz
    (999.996, 2, "1.000,00"),
    (Decimal("1.005"), 2, "1,01"),
    ("87571.0", 0, "87.571"),
])
def test_sayi(deger, basamak, beklenen):
    assert sayi(deger, basamak) == beklenen


@pytest.mark.parametrize("deger", [None, float("nan"), float("inf"), "abc", object()])
def test_sayi_bos(deger):
    assert sayi(deger, 2) == "-"


def test_sayi_ondalik_nokta_birakmaz():
    import re
    for x in (0.068, 36.44, 12345.678, 1e7 / 3):
        assert not re.search(r"\d\.\d{1,2}$", sayi(x, 2)), sayi(x, 2)


def test_yuzde():
    assert yuzde(36.444) == "%36,44"
    assert yuzde(0.3644, oran=True) == "%36,44"
    assert yuzde(5, 0) == "%5"
    assert yuzde(-5) == "-%5,00"
    assert yuzde(-0.0001) == "%0,00"
    assert yuzde(1234.5, 1) == "%1.234,5"
    assert yuzde(None) == "-"
    assert yuzde(math.nan) == "-"


def test_yuzde_eksi_isaret_yuzdeden_once():
    """Eksi değer Türkçe yazımla "-%4,1" olur; "%-4,1" yazılmaz (nüfus sayfası geriye dönük sınama hatası)."""
    assert yuzde(-4.1, 1) == "-%4,1"
    assert yuzde(-2.393333, 1) == "-%2,4"
    assert yuzde(-1234.5, 1) == "-%1.234,5"
    assert "%-" not in yuzde(-0.5, 3)
    assert yuzde(-0.04, 1) == "%0,0"          # sıfıra yuvarlanan eksi değer işaretsiz
    assert yuzde(4.1, 1, isaret=True) == "+%4,1"
    assert yuzde(-4.1, 1, isaret=True) == "-%4,1"
    assert yuzde(0, 1, isaret=True) == "%0,0"
    assert yuzde(0.0003, 1, isaret=True) == "%0,0"
    assert yuzde(-0.03, 1, oran=True) == "-%3,0"


def test_uyari_metni():
    assert uyari_metni([]) == ""
    assert uyari_metni(None) == ""
    metin = uyari_metni(["kapasite değeri boş: 2 donatı", "kapasite değeri boş: 2 donatı", " ", "b"])
    assert metin == "\n\nUyarılar:\n- kapasite değeri boş: 2 donatı\n- b"
    uzun = uyari_metni([f"u{i}" for i in range(12)], en_fazla=3)
    assert uzun.endswith("(+9 uyarı daha)") and "- u2" in uzun and "- u3" not in uzun


def test_hata_metni():
    class QgsProcessingException(Exception):  # QGIS'siz: ad üzerinden tanınır
        pass

    assert hata_metni(QgsProcessingException("Kapasite sütunu boş.")) == "Kapasite sütunu boş."
    iz = "Traceback (most recent call last):\n  File \"x.py\", line 1\nKeyError: 'kapasite'"
    assert hata_metni(QgsProcessingException(iz)) == "Beklenmeyen bir hata oluştu (KeyError: 'kapasite')."
    assert hata_metni(KeyError("x")) == "Beklenmeyen bir hata oluştu (KeyError: 'x')."
    assert hata_metni(RuntimeError()) == "Beklenmeyen bir hata oluştu (RuntimeError)."
