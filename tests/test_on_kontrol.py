# -*- coding: utf-8 -*-
"""Veri ön kontrolü (core/on_kontrol.py), afet alanı tanıma ve mesafe dayanağı işaretleri (QGIS'siz).

Çalıştırma: py -3 -m pytest pln3113_nip/tests/test_on_kontrol.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pln3113_nip.core import erisim as er  # noqa: E402
from pln3113_nip.core import on_kontrol as ok  # noqa: E402
from pln3113_nip.core.kullanim_sinifi import (  # noqa: E402
    AFET_BARINMA,
    AFET_TOPLANMA,
    AFET_YESIL,
    afet_alani_turu,
    afet_lojistik_mi,
    dop_taninmadi_mi,
)


def test_temiz_on_kontrol():
    o = ok.OnKontrol()
    assert o.temiz and o.uyarilar() == [] and o.kisa_ozet() == "Veri ön kontrolü: sorun yok."
    satirlar = dict(o.satirlar())
    assert len(satirlar) == 6 and set(satirlar.values()) <= {"yok", "uygun"}


def test_bulgular_uyari_ve_satir():
    o = ok.OnKontrol(gecersiz={"Ada katmanı (alan)": ["12", "#7"]}, bos={"Yol katmanı (Yolorta)": 2},
                     belirsiz_egitim=["E1"], belirsiz_ibadet=["C1", "C2"], taninmayan=["XYZ"],
                     krs=ok.krs_sorunlari([("Ada", "EPSG:5253", True), ("Yol", "EPSG:5253", True)]))
    u = o.uyarilar()
    assert not o.temiz and all(x.startswith(ok.ONEK) for x in u) and len(u) == 5
    assert "2 geçersiz geometri (12, #7)" in u[0] and "makeValid" in u[0] and "plan dosyası değişmedi" in u[0]
    assert "2 nesnenin geometrisi yok" in u[1]
    # kademesi belirsiz: hangi mesafeyle denetlendiği yazılır
    assert any("1 eğitim adasının alt türü" in x and "ilkokul kademesiyle 500 m" in x for x in u)
    assert any("2 ibadet adasının" in x and "400 m" in x for x in u)
    assert any("1 fonksiyon adı tanınmadı (XYZ)" in x for x in u)
    s = dict(o.satirlar())
    assert s["Alt türü belirsiz eğitim adası"] == "1 (E1): 500 m ile denetlendi"
    assert s["Geçersiz geometri (bellekte onarıldı)"] == "Ada katmanı (alan): 2 (12, #7)"
    assert s["KRS (uyuşmazlık, metrik olmayan)"] == "uygun"
    assert "2 geçersiz geometri" in o.kisa_ozet() and "1 tanınmayan ad" in o.kisa_ozet()


def test_uzun_liste_kisalir():
    o = ok.OnKontrol(belirsiz_egitim=[str(i) for i in range(12)])
    assert "(+4)" in dict(o.satirlar())["Alt türü belirsiz eğitim adası"]


def test_krs_sorunlari():
    assert ok.krs_sorunlari([("Ada", "EPSG:5253", True), ("Yol", "EPSG:5253", True)]) == []
    k = ok.krs_sorunlari([("Ada", "EPSG:5253", True), ("Yol", "EPSG:4326", False)])
    assert len(k) == 2 and "Yol KRS'si (EPSG:4326) metre birimli değil" in k[0] and "farklı" in k[1]
    assert "tanımsız" in ok.krs_sorunlari([("Sınır", "", False)])[0]


def test_belirsiz_uyarilari_plan_ciz_ile_ayni():
    # Plan Çiz donatı erişimi ve İrdeleme ön kontrolü aynı metni üretir (uyarılar tekilleşir)
    a = ok.belirsiz_uyarilari(["E1"], [], 500.0, 400.0)
    b = ok.OnKontrol(belirsiz_egitim=["E1"]).uyarilar()
    assert a == b and ok.belirsiz_uyarilari([], []) == []
    assert "1.000 m" in ok.belirsiz_uyarilari(["E"], [], 1000.0)[0]


def test_afet_alani_tanima():
    assert afet_alani_turu("AFET TOPLANMA ALANI") == AFET_TOPLANMA
    assert afet_alani_turu("ACİL DURUM TOPLANMA ALANI") == AFET_TOPLANMA
    assert afet_alani_turu("AFET VE ACİL DURUM TOPLANMA ALANI") == AFET_TOPLANMA
    # MPYY afet hizmet (arama kurtarma lojistik) alanı toplanma alanı değildir, yalnız bilgi olarak sayılır
    assert afet_alani_turu("AFET ARAMA KURTARMA HİZMET LOJİSTİK MERKEZLERİ ALANI") is None
    assert afet_alani_turu("Lojistik", "AfetHizmetAlani") is None
    assert afet_lojistik_mi("AFET ARAMA KURTARMA HİZMET LOJİSTİK MERKEZLERİ ALANI")
    assert afet_lojistik_mi("Lojistik", "AfetHizmetAlani")
    assert not afet_lojistik_mi("AFET TOPLANMA ALANI") and not afet_lojistik_mi("PARK") and not afet_lojistik_mi("")
    # ayrılmış geçici barınma (çadırkent) alanı
    assert afet_alani_turu("AFET BARINMA ALANI") == AFET_BARINMA
    assert afet_alani_turu("AFET ÇADIRKENT ALANI") == AFET_BARINMA
    assert afet_alani_turu("YAŞLI BARINMA EVİ", "SosyalAlan") is None
    # park varsayılan toplanma; ayar kapalıyken değil; pasif yeşil, mezarlık, kent ormanı, statü ve itfaiye hiç
    assert afet_alani_turu("PARK VE YEŞİL ALAN") == AFET_YESIL
    assert afet_alani_turu("PARK VE YEŞİL ALAN", yesil_dahil=False) is None
    assert afet_alani_turu("PARK VE YEŞİL ALAN", yesil_dahil=True) == AFET_YESIL
    assert afet_alani_turu("ÇOCUK BAHÇESİ") == AFET_YESIL
    assert afet_alani_turu("KENT ORMANI") is None and afet_alani_turu("AĞAÇLANDIRILACAK ALAN") is None
    assert afet_alani_turu("MİLLET BAHÇESİ", yesil_dahil=True) == AFET_YESIL
    assert afet_alani_turu("PASİF YEŞİL ALAN", yesil_dahil=True) is None
    assert afet_alani_turu("MEZARLIK ALANI", yesil_dahil=True) is None
    assert afet_alani_turu("AFETE MARUZ BÖLGE") is None
    assert afet_alani_turu("İTFAİYE ALANI") is None and afet_alani_turu("") is None
    # elle Ek-2 eşleşmesi verilirse o kullanılır
    assert afet_alani_turu("YEŞİL KUŞAK", yesil_dahil=True, ek2=("YESIL_ALAN", "Park")) == AFET_YESIL
    # serbest metin toplanma adı DOP kuralına uymaz; ön kontrol bunu "tanınmayan" saymaz (afet olarak tanınır)
    assert dop_taninmadi_mi("AFET TOPLANMA ALANI") and afet_alani_turu("AFET TOPLANMA ALANI")


def test_mesafe_dayanagi_varsayim():
    assert er.varsayim_mi("sosyal_kulturel") and not er.varsayim_mi("egitim") and not er.varsayim_mi("yok")
    assert er.mesafe_dayanagi("egitim") == "MPYY md. 12"
    assert er.mesafe_dayanagi("sosyal_kulturel") == "Varsayım: " + er.VARSAYIM_NOTU
    assert "mevzuatta mesafe yok" in er.VARSAYIM_NOTU and "Ayarlar" in er.VARSAYIM_NOTU
    assert er.varsayim_uyarisi("Sosyal-kültürel tesis", 1000.0) == (
        "Sosyal-kültürel tesis: erişim mesafesi 1.000 m, " + er.VARSAYIM_NOTU + ".")
    assert er.RAPOR_BASLIKLARI[-1] == "Mesafe dayanağı"
    # öneri işaretli tek mesafe sosyal-kültürel; ötekiler MPYY md. 12
    assert [k for k in er.MESAFELER if er.varsayim_mi(k)] == ["sosyal_kulturel"]
