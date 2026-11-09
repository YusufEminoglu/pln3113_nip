# -*- coding: utf-8 -*-
"""Ek-2 kıyas tablosu: ad eşleşmesi, ayrıntılı ve NİP kademesi hesapları (QGIS'siz).

Çalıştırma: py -3 -m pytest pln3113_nip/tests/test_ek2_kiyas.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pln3113_nip.core.ek2_kiyas import (  # noqa: E402
    BELIRSIZ,
    Senaryo,
    ayrintili_tablo,
    esle,
    nip_tablosu,
)


@pytest.mark.parametrize("ad, beklenen", [
    ("ANAOKULU ALANI", ("EGITIM", "Anaokulu")),
    ("İLKOKUL ALANI", ("EGITIM", "İlkokul")),
    ("İlköğretim Alanı", ("EGITIM", "İlkokul")),
    ("ORTAOKUL", ("EGITIM", "Ortaokul")),
    ("LİSE ALANI", ("EGITIM", "Gündüzlü lise")),
    ("MESLEK LİSESİ", ("EGITIM", "Endüstri meslek lisesi, çok programlı lise")),
    ("FEN LİSESİ", ("EGITIM", "Yatılı lise")),
    ("EĞİTİM ALANI", ("EGITIM", BELIRSIZ)),
    ("ÖZEL EĞİTİM ALANI", ("EGITIM", BELIRSIZ)),  # özel okul; Açıklama 8 ile standarda sayılır
    ("PARK VE YEŞİL ALAN", ("YESIL_ALAN", "Park")),
    ("ÇOCUK BAHÇESİ", ("YESIL_ALAN", "Çocuk bahçesi")),
    ("SEMT SPOR ALANI", ("YESIL_ALAN", "Semt spor alanı")),
    ("MEYDAN", ("YESIL_ALAN", "Meydan")),
    ("AİLE SAĞLIĞI MERKEZİ", ("SAGLIK", "Aile sağlık merkezi")),
    ("DEVLET HASTANESİ", ("SAGLIK", "Devlet hastanesi")),
    ("SAĞLIK ALANI", ("SAGLIK", BELIRSIZ)),
    ("SOSYAL TESİS ALANI", ("SOSYAL_KULTUREL", "Sosyal ve kültürel tesis")),
    ("CAMİ", ("IBADET", BELIRSIZ)),
    ("KÜÇÜK İBADET YERİ", ("IBADET", "Küçük ibadet yeri")),
    ("TRAFO ALANI", ("TEKNIK_ALTYAPI", "Teknik altyapı alanları")),
    ("OTOPARK", None),  # Ek-2 teknik altyapısına yol ve otopark girmez
    ("GELİŞME KONUT ALANI", None),
    ("SPOR ALANI", None),  # genel spor alanının Ek-2'de standardı yok
    # Sözcük çakışmaları donatı sayılmaz
    ("TIR, KAMYON, MAKİNE PARKI VE GARAJ ALANI", None),
    ("ENDÜSTRİYEL GELİŞME BÖLGESİ", None),
    ("VAHŞİ ÇÖP DEPOLAMA REHABİLİTASYON VE KAPATMA ALANI", None),
    ("ENERJİ ÜRETİM ALANI", None),
    ("YENİLENEBİLİR ENERJİ KAYNAKLARINA DAYALI ÜRETİM TESİSİ ALANI", None),
])
def test_esle(ad, beklenen):
    assert esle(ad) == beklenen


def _senaryolar():
    fiziki = Senaryo("fiziki", "Fiziki mevcut durum", 41250, [
        ("ANAOKULU", 1200), ("ANAOKULU", 1800), ("İLKOKUL", 4200), ("İLKOKUL", 6100), ("İLKOKUL", 7400),
        ("PARK", 5200), ("PARK", 8400), ("AİLE SAĞLIĞI MERKEZİ", 620), ("AİLE SAĞLIĞI MERKEZİ", 900),
        ("CAMİ", 800), ("CAMİ", 1200), ("EĞİTİM ALANI", 1400), ("KONUT", 50000)])
    revizyon = Senaryo("revizyon", "Revizyon planı", 86400, [
        ("ANAOKULU", 1800), ("ANAOKULU", 2200), ("İLKOKUL", 6200), ("PARK", 26500), ("SOSYAL TESİS ALANI", 9200)])
    return [fiziki, revizyon]


def test_ayrintili_tablo():
    fiziki, revizyon = _senaryolar()
    satirlar = ayrintili_tablo([fiziki, revizyon])
    bul = {(r["kategori"], r["ad"]): r for r in satirlar if r["tur"] == "alt"}
    anaokulu = bul[("EGITIM", "Anaokulu")]
    h = anaokulu["hucreler"][0]
    assert (h["alan_m2"], h["adet"], h["saglayan"], h["saglamayan"]) == (3000, 2, 1, 1)  # asgari 1.500 m²
    assert h["fark_m2"] == pytest.approx(3000 - 41250 * 0.5)
    assert anaokulu["hucreler"][1]["saglayan"] == 2
    ilkokul = bul[("EGITIM", "İlkokul")]["hucreler"][0]
    assert (ilkokul["saglayan"], ilkokul["saglamayan"]) == (2, 1)  # 4.200 < 5.000
    # Alt türü belirsiz eğitim alanı: kategorinin en küçük asgarisi (anaokulu, 1.500 m²)
    belirsiz = bul[("EGITIM", BELIRSIZ)]
    assert belirsiz["asgari"][0] == 1500 and belirsiz["hucreler"][0]["saglamayan"] == 1
    # Kapasiteye bağlı asgari denetlenmez
    assert bul[("SAGLIK", "Ağız ve diş sağlığı merkezi")]["hucreler"][0]["kapasite"]


def test_nufus_grubu_senaryoya_gore():
    fiziki, revizyon = _senaryolar()
    satirlar = nip_tablosu([fiziki, revizyon])
    sosyal = next(r for r in satirlar if r["kategori"] == "SOSYAL_KULTUREL")
    # fiziki 41.250 -> 0-75.000 grubu 0,75; revizyon 86.400 -> 75.001-150.000 grubu 1,0 m²/kişi
    assert sosyal["std"] == [0.75, 1.0]
    assert sosyal["hucreler"][1]["ihtiyac_m2"] == pytest.approx(86400)
    assert sosyal["hucreler"][1]["fark_m2"] == pytest.approx(9200 - 86400)


def test_nip_tablosu():
    fiziki, _ = _senaryolar()
    satirlar = nip_tablosu([fiziki])
    egitim = next(r for r in satirlar if r["kategori"] == "EGITIM")["hucreler"][0]
    assert egitim["alan_m2"] == 3000 + 17700 + 1400
    assert egitim["ihtiyac_m2"] == pytest.approx(41250 * 6.5)
    # anaokulu 1/2, ilkokul 2/3, belirsiz eğitim 0/1 -> 3 sağlayan, 3 sağlamayan
    assert (egitim["saglayan"], egitim["saglamayan"]) == (3, 3)
    ibadet = next(r for r in satirlar if r["kategori"] == "IBADET")["hucreler"][0]
    assert (ibadet["saglayan"], ibadet["saglamayan"]) == (1, 1)  # cami: en küçük asgari 1.000 m²
    toplam = satirlar[-1]["hucreler"][0]
    assert toplam["alan_m2"] == pytest.approx(3000 + 17700 + 1400 + 13600 + 1520 + 2000)  # konut sayılmaz


def test_kullanici_eslesmesi_onceliklidir():
    fiziki, _ = _senaryolar()
    duzeltme = {"EĞİTİM ALANI": ("EGITIM", "Ortaokul"), "PARK": None}
    satirlar = nip_tablosu([fiziki], duzeltme)
    yesil = next(r for r in satirlar if r["kategori"] == "YESIL_ALAN")["hucreler"][0]
    assert yesil["alan_m2"] == 0  # park Ek-2 dışı sayıldı
    bul = {(r["kategori"], r["ad"]): r for r in ayrintili_tablo([fiziki], duzeltme) if r["tur"] == "alt"}
    assert bul[("EGITIM", "Ortaokul")]["hucreler"][0]["saglamayan"] == 1  # 1.400 < 6.000


def test_eslesme_csv(tmp_path):
    from pln3113_nip.core.ek2_kiyas import eslesme_csv_oku, eslesme_csv_yaz
    elle = {"EĞİTİM ALANI": ("EGITIM", "Ortaokul"), "PARK": None, "SAĞLIK ALANI": ("SAGLIK", "Aile sağlık merkezi")}
    yol = eslesme_csv_yaz(str(tmp_path / "eslesme"), elle)
    assert eslesme_csv_oku(yol) == elle


def test_eslesme_csv_gecersiz_satir(tmp_path):
    from pln3113_nip.core.ek2_kiyas import eslesme_csv_oku
    yol = tmp_path / "bozuk.csv"
    yol.write_text("kullanim;kategori;alt_kullanim\nX;EGITIM;Olmayan\n", encoding="utf-8-sig")
    with pytest.raises(ValueError):
        eslesme_csv_oku(str(yol))



def test_tr_baslik():
    from pln3113_nip.core.ek2_kiyas import eslesme_secenekleri, tr_baslik
    assert tr_baslik("EĞİTİM TESİSLERİ ALANI") == "Eğitim Tesisleri Alanı"
    assert tr_baslik("AÇIK VE YEŞİL ALANLAR") == "Açık Ve Yeşil Alanlar"
    assert not any("i\u0307" in e for e, _h in eslesme_secenekleri())  # noktalı i bozulması yok
