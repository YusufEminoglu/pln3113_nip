# -*- coding: utf-8 -*-
"""İrdeleme: E2SFCA çekirdeği ve tanım tabloları (QGIS'siz).

El hesabı örneği: iki donatı (arz 100 ve 60 kişi), üç konut (talep 200, 100, 100), mesafeler (m)
    konut 0: donatı 0 = 300, donatı 1 = 900
    konut 1: donatı 0 = 600, donatı 1 = 1200
    konut 2: donatı 0 ulaşılamaz, donatı 1 = 400

Çalıştırma: py -3 -m pytest pln3113_nip/tests/test_irdeleme.py
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pln3113_nip.core import irdeleme as ir  # noqa: E402
from pln3113_nip.core.erisim import MESAFELER  # noqa: E402

ARZ = [100.0, 60.0]
TALEP = [200.0, 100.0, 100.0]
MESAFE = [[300.0, 900.0], [600.0, 1200.0], [math.inf, 400.0]]


def test_agirlik_klasik():
    assert ir.agirlik(0, 1000, "klasik") == 1.0
    assert ir.agirlik(1000, 1000, "klasik") == 1.0
    assert ir.agirlik(1000.5, 1000, "klasik") == 0.0


def test_agirlik_bant_luo_qi():
    # eşiğin üçte biri 1,00; üçte ikisi 0,68; eşik 0,22; ötesi 0
    assert ir.agirlik(300, 900, "bant") == 1.0
    assert ir.agirlik(300.1, 900, "bant") == 0.68
    assert ir.agirlik(600, 900, "bant") == 0.68
    assert ir.agirlik(600.1, 900, "bant") == 0.22
    assert ir.agirlik(900, 900, "bant") == 0.22
    assert ir.agirlik(900.1, 900, "bant") == 0.0


def test_agirlik_gauss_uc_noktalar():
    assert ir.agirlik(0, 800, "gauss") == pytest.approx(1.0)
    assert ir.agirlik(800, 800, "gauss") == pytest.approx(0.01)
    assert ir.agirlik(400, 800, "gauss") == pytest.approx(100 ** -0.25)   # W = 100^-(d/d0)^2
    assert ir.agirlik(800.1, 800, "gauss") == 0.0
    deger = [ir.agirlik(d, 800, "gauss") for d in range(0, 801, 50)]
    assert all(a > b for a, b in zip(deger, deger[1:]))                    # azalan


@pytest.mark.parametrize("d", [None, math.inf, float("nan")])
def test_agirlik_ulasilamaz(d):
    assert ir.agirlik(d, 500, "bant") == 0.0


def test_agirlik_gecersiz_yontem():
    with pytest.raises(ValueError):
        ir.agirlik(10, 100, "yok")


def test_2sfca_klasik_el_hesabi():
    # eşik 1000, W = 1 içinde: donatı 0'a konut 0 ve 1, donatı 1'e konut 0, 1 (1200 > 1000 dışı: yok) ve 2
    r = ir.e2sfca(ARZ, TALEP, MESAFE, 1000.0, "klasik")
    assert r.hizmet == pytest.approx([300.0, 300.0])       # donatı 0: 200 + 100; donatı 1: 200 + 100 (konut 2)
    assert r.R == pytest.approx([100 / 300, 60 / 300])
    assert r.A == pytest.approx([100 / 300 + 60 / 300, 100 / 300, 60 / 300])
    assert r.yuk == pytest.approx([3.0, 5.0])


def test_e2sfca_bant_el_hesabi():
    # eşik 900: bantlar 300 / 600 / 900 -> 1,00 / 0,68 / 0,22
    r = ir.e2sfca(ARZ, TALEP, MESAFE, 900.0, "bant")
    h0 = 200 * 1.0 + 100 * 0.68            # konut 0 (300 m), konut 1 (600 m)
    h1 = 200 * 0.22 + 100 * 0.68           # konut 0 (900 m), konut 2 (400 m); konut 1 (1200 m) dışarıda
    assert r.hizmet == pytest.approx([h0, h1])
    assert h0 == pytest.approx(268.0) and h1 == pytest.approx(112.0)
    R0, R1 = 100 / 268, 60 / 112
    assert r.R == pytest.approx([R0, R1])
    assert r.A == pytest.approx([R0 * 1.0 + R1 * 0.22, R0 * 0.68, R1 * 0.68])
    assert r.yuk == pytest.approx([268 / 100, 112 / 60])


def test_e2sfca_donati_basina_esik():
    ayri = ir.e2sfca(ARZ, TALEP, MESAFE, [1000.0, 500.0], "klasik")
    # donatı 1'in eşiği 500: konut 0 (900 m) dışarıda, yalnız konut 2 (400 m)
    assert ayri.hizmet == pytest.approx([300.0, 100.0])
    assert ayri.A == pytest.approx([100 / 300, 100 / 300, 60 / 100])


def _klasik_2sfca(arz, talep, mesafe, d0):
    """Luo ve Wang 2003 doğrudan: bağımsız (ağırlıksız) yazım."""
    n_i, n_j = len(talep), len(arz)
    R = []
    for j in range(n_j):
        kapsanan = [i for i in range(n_i) if mesafe[i][j] <= d0]
        pay = sum(talep[i] for i in kapsanan)
        R.append(arz[j] / pay if pay > 0 else 0.0)
    return [sum(R[j] for j in range(n_j) if mesafe[i][j] <= d0) for i in range(n_i)]


@pytest.mark.parametrize("d0", [350.0, 650.0, 1000.0, 5000.0])
def test_klasik_2sfca_ile_ayni(d0):
    r = ir.e2sfca(ARZ, TALEP, MESAFE, d0, "klasik")
    assert r.A == pytest.approx(_klasik_2sfca(ARZ, TALEP, MESAFE, d0))


@pytest.mark.parametrize("yontem", ir.AZALMA_YONTEMLERI)
def test_yalitilmis_cift_standart_karsilanir(yontem):
    # arz = talep: standart tam karşılanır; A = 1 (ağırlık ne olursa olsun, kapsam içindeyse)
    r = ir.e2sfca([250.0], [250.0], [[120.0]], 500.0, yontem)
    assert r.A == pytest.approx([1.0])
    # yük oranı ağırlıklı talebin arza oranıdır: talep kadar arzda W kadar (W = 1 ilk bantta ve klasikte)
    assert r.yuk == pytest.approx([ir.agirlik(120.0, 500.0, yontem)])
    # arz talebin yarısı: A = 0,5
    assert ir.e2sfca([125.0], [250.0], [[120.0]], 500.0, yontem).A == pytest.approx([0.5])


@pytest.mark.parametrize("yontem", ir.AZALMA_YONTEMLERI)
def test_arz_korunur(yontem):
    # talep ağırlıklı A toplamı, talebi olan donatıların arzı toplamına eşittir (kapasite yaratılmaz ya da yitirilmez)
    r = ir.e2sfca(ARZ, TALEP, MESAFE, 900.0, yontem)
    agirlikli = sum(a * p for a, p in zip(r.A, TALEP))
    erisilen = sum(s for s, h in zip(ARZ, r.hizmet) if h > 0)
    # bantlı/Gauss ağırlıkta toplam, her donatıda sum_i P_i W R_j = S_j olduğundan eşittir
    assert agirlikli == pytest.approx(erisilen)


def test_erisilemeyen_donati_sifir():
    r = ir.e2sfca([100.0], [50.0, 50.0], [[2000.0], [3000.0]], 800.0, "bant")
    assert r.R == [0.0] and r.A == [0.0, 0.0] and r.yuk == [0.0]


def test_arzsiz_donati_yuk_yok():
    r = ir.e2sfca([0.0], [50.0], [[100.0]], 800.0, "klasik")
    assert r.yuk == [None] and r.A == [0.0]


def test_boyut_uyusmazligi():
    with pytest.raises(ValueError):
        ir.e2sfca(ARZ, TALEP, [[1.0, 2.0]], 500.0)
    with pytest.raises(ValueError):
        ir.e2sfca(ARZ, TALEP, MESAFE, [500.0])


def test_tanimlar():
    kodlar = [k for k, *_ in ir.IRDELEMELER]
    assert len(kodlar) == len(set(kodlar)) == 14
    assert set(kodlar) == {"ulasim", "merkezilik", "yesil", "sosyal", "e2sfca", "yesil_kisibasi", "izokron", "od",
                           "konut", "okul_kapasite", "ticaret", "birim_ek2", "afet", "ada_kunyesi"}
    assert kodlar.index("ada_kunyesi") == kodlar.index("konut") + 1
    gruplar = {k: g for k, _b, _a, g in ir.IRDELEMELER}
    assert gruplar["merkezilik"] == "Ağ" and gruplar["od"] == "Erişim" and gruplar["izokron"] == "Erişim"
    assert gruplar["afet"] == "Erişim" and gruplar["ada_kunyesi"] == "Konut" and kodlar[-1] == "birim_ek2"
    assert all(len(t) == 4 and t[3] in {"Ağ", "Erişim", "Konut", "İlişkiler"} for t in ir.IRDELEMELER)
    assert all(t[1] and t[2] for t in ir.IRDELEMELER)
    assert issubclass(ir.IrdelemeHatasi, ValueError) and issubclass(ir.IrdelemeIptal, Exception)


def test_varsayilan_ayarlar():
    a = ir.VARSAYILAN_AYARLAR
    assert a["azalma"] in ir.AZALMA_YONTEMLERI and a["nufus"] == "ust" and a["otoyol_haric"] is True
    assert a["yesil_yaricap_m"] == 500
    assert set(a["e2sfca_esik_m"]) == set(MESAFELER)                    # MPYY md. 12 anahtarları
    assert a["e2sfca_esik_m"]["egitim"] == 500 and a["e2sfca_esik_m"]["egitim_lise"] == 2500
    birlesik = ir._ayarlari_birlestir({"azalma": "gauss", "e2sfca_esik_m": {"saglik": 750}})
    assert birlesik["azalma"] == "gauss" and birlesik["e2sfca_esik_m"]["saglik"] == 750
    assert birlesik["e2sfca_esik_m"]["egitim"] == 500
    assert a["e2sfca_esik_m"]["saglik"] == 500                          # varsayılanlar değişmedi
    # afet: literatür değerleri (mevzuatta sabit değil); parklar varsayılan toplanma, 10 ha ve üstü barınma
    assert a["afet_esik_m"] == 500.0 and a["afet_kisi_basi_m2"] == 1.5 and a["afet_yesil_toplanma"] is True
    assert a["afet_barinma_esik_ha"] == 10.0 and a["afet_barinma_kisi_basi_m2"] == 45.0
    assert a["afet_barinma_mesafe_m"] == 2000.0 and "afet_yesil_dahil" not in a
    assert "JICA" in ir.AFET_KAYNAGI and "Çınar" in ir.AFET_KAYNAGI
    assert "Sphere" in ir.BARINMA_KAYNAGI and "MLIT" in ir.BARINMA_KAYNAGI and "Türk mevzuatı değil" in ir.BARINMA_KAYNAGI
    assert ir.AFET_UYARI_ONEKI.startswith("Mevzuatta sabit değil; literatür")
    # 1.25 anahtarı afet_yesil_dahil hâlâ okunur; yeni anahtar verilmişse o geçerli
    assert ir._ayarlari_birlestir({"afet_yesil_dahil": False})["afet_yesil_toplanma"] is False
    assert "afet_yesil_dahil" not in ir._ayarlari_birlestir({"afet_yesil_dahil": False})
    assert ir._ayarlari_birlestir({"afet_yesil_dahil": False, "afet_yesil_toplanma": True})["afet_yesil_toplanma"]


def test_barinma_alanlari():
    from types import SimpleNamespace as N
    adaylar = [N(alt="yesil", alan_m2=120_000.0), N(alt="yesil", alan_m2=99_999.0), N(alt="yesil", alan_m2=100_000.0),
               N(alt="toplanma", alan_m2=200_000.0), N(alt="barinma", alan_m2=5_000.0)]
    secilen = ir._barinma_alanlari(adaylar, 10.0)
    # 10 ha ve üstü park ile ayrılmış barınma alanı (büyüklükten bağımsız); toplanma alanı barınma sayılmaz
    assert [t.alan_m2 for t in secilen] == [120_000.0, 100_000.0, 5_000.0]
    assert [t.alan_m2 for t in ir._barinma_alanlari(adaylar, 1.0)] == [120_000.0, 99_999.0, 100_000.0, 5_000.0]


def test_guzergah_sinifi_ve_okul_cagi_paylari():
    from pln3113_nip.core.tire_constants import OKUL_CAGI_PAYLARI
    assert ir.VARSAYILAN_AYARLAR["guzergah_dolambac_esigi"] == ir.DOLAMBAC_ESIGI == 1.5
    assert [ir.guzergah_sinifi(x) for x in (1.0, 1.19, 1.2, 1.49, 1.5, 2.3)] == [
        "doğrudan", "doğrudan", "kabul edilebilir", "kabul edilebilir", "dolambaçlı", "dolambaçlı"]
    assert ir.guzergah_sinifi(1.35, 1.3) == "dolambaçlı" and ir.guzergah_sinifi(1.1, 1.15) == "doğrudan"
    assert ir.guzergah_sinifi(1.1, 1.05) == "dolambaçlı"            # eşik 1,2 altındaysa sınıflar çakışmaz
    assert set(OKUL_CAGI_PAYLARI) == {"anaokulu", "ilkokul", "ortaokul", "lise"}
    assert 0.18 < sum(OKUL_CAGI_PAYLARI.values()) < 0.26            # 3-17 yaş, toplam nüfusun beşte biri civarı
    p = dict(OKUL_CAGI_PAYLARI)
    assert ir._okul_cagi_payi("Anaokulu", p, "?") == p["anaokulu"] and ir._okul_cagi_payi("İlkokul", p, "?") == p["ilkokul"]
    assert ir._okul_cagi_payi("Ortaokul", p, "?") == p["ortaokul"] and ir._okul_cagi_payi("Gündüzlü lise", p, "?") == p["lise"]
    assert ir._okul_cagi_payi("?", p, "?") == sum(p.values()) and ir._okul_cagi_payi("Halk eğitim merkezi", p, "?") is None


def test_izokron_ayarlari_ve_saf_yardimcilar():
    from pln3113_nip.core import hizmet_alani as ha
    a = ir.VARSAYILAN_AYARLAR
    assert tuple(a["izokron_bantlari_m"]) == (400.0, 800.0, 1200.0) == ha.IZOKRON_BANTLARI_M
    assert a["hizmet_alani_yontemi"] == 3 and a["hizmet_alani_tampon_m"] == ha.TAMPON_M == 35.0
    assert [ha.sure_dk(b) for b in a["izokron_bantlari_m"]] == [5.0, 10.0, 15.0]     # 4,8 km/sa
    assert ha.yontem_adi(0) == "Yol tamponu" and ha.yontem_adi(1) == "İçbükey zarf"
    renkler = ir._bant_renkleri("#3E9B4F", 3)
    assert renkler[0] == "#3E9B4F" and renkler[0] != renkler[-1] and len(set(renkler)) == 3   # iç bant koyu, dış açık


def test_nicel_araliklar_kapsar():
    degerler = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0]
    # renk rampası QGIS'siz çalışır; aralıklar veriyi baştan sona örter
    ar = ir._nicel_araliklar(degerler, 5)
    assert ar[0][0] == 0.0 and ar[-1][1] == 9.0
    assert all(a[1] == b[0] for a, b in zip(ar, ar[1:]))
    assert ir._nicel_araliklar([3.0, 3.0], 5)[0][:2] == (3.0, 3.0)
    assert ir._nicel_araliklar([], 5) == []
