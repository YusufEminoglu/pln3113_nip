# -*- coding: utf-8 -*-
"""Plan teslim raporunun derlenmesi (core/teslim_raporu.py), QGIS'siz: bölümler, HTML ve Excel.

Çalıştırma: py -3 -m pytest pln3113_nip/tests/test_teslim_raporu.py
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pln3113_nip.core import teslim_raporu as tr  # noqa: E402
from pln3113_nip.core.ek2_kiyas import Senaryo  # noqa: E402
from pln3113_nip.core.plan_bilancosu import Bilanco, KonutAdasi  # noqa: E402


@dataclass
class _Sonuc:  # irdeleme.IrdelemeSonucu ile aynı alanlar (QGIS'siz)
    kod: str
    baslik: str
    ozet: list = field(default_factory=list)
    uyarilar: list = field(default_factory=list)


def _png() -> bytes:
    """1 x 1 beyaz PNG."""
    import struct
    import zlib

    def parca(tur, veri):
        return struct.pack(">I", len(veri)) + tur + veri + struct.pack(">I", zlib.crc32(tur + veri) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + parca(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + parca(b"IDAT", zlib.compress(b"\x00\xff\xff\xff")) + parca(b"IEND", b""))


def _bilanco():
    b = Bilanco()
    k = KonutAdasi("k1", "GELİŞME KONUT ALANI ORTA", "Orta121-250HA", None, 20000.0, alt=121, ust=250,
                   brut_m2=30000.0, alt_nufus=363.0, ust_nufus=750.0, alt_nufus_konut=242.0, ust_nufus_konut=500.0)
    b.konut = [k]
    b.kullanim = {"GELİŞME KONUT ALANI ORTA": [20000.0, 1], "PARK VE YEŞİL ALAN": [6000.0, 2],
                  "İLKOKUL ALANI": [4000.0, 1]}
    b.plan_m2 = 30000.0
    b.donati_m2, b.ic_yol_m2, b.yol_m2 = 6000.0, 4000.0, 8000.0
    b.uyarilar = ["örnek uyarı"]
    return b


DOP = {"dop_orani": 41.25, "yasal_sinir": 45.0, "dop_uygunluk": "Yasal sınır içinde", "tahmini": False}
DOP_SATIRLARI = [("Plan Onama Sınırı / Toplam Alan", 40000.0, 4.0, 100.0, "Plan Onama Sınırına Göre"),
                 ("Toplam Kamu Kesintisi (Donatı + Yol)", 16500.0, 1.65, 41.25, "Donatılar + Yol Ağı"),
                 ("HESAPLANAN DOP ORANI (%)", 0.0, 0.0, 41.25, "Yasal sınır içinde")]
EK2 = [("EĞİTİM TESİSLERİ ALANI", 4000.0, 3000.0, 1000.0), ("AÇIK VE YEŞİL ALANLAR", 6000.0, 7500.0, -1500.0)]


def _rapor(**degistir):
    b = _bilanco()
    s = Senaryo("revizyon", "Revizyon planı", 750, [("İLKOKUL ALANI", 4000.0), ("PARK VE YEŞİL ALAN", 6000.0)],
                "Plan onama sınırı", 40000.0)
    bolumler = [
        tr.kunye_bolumu("deneme", 5000, "16.12.2026 10:00", "EPSG:5253", 40000.0, b.plan_m2, harita_png=_png()),
        tr.bilanco_bolumu(b),
        tr.nufus_bolumu(b, 40000.0, birimler=[{"birim_fid": 1, "BirimNo": "1", "Adi": "Kuzey", "alan_m2": 25000.0,
                                               "konut_m2": 20000.0, "alt_nufus": 363.0, "ust_nufus": 750.0}]),
        tr.dop_bolumu(DOP_SATIRLARI, DOP, "NİP & DOP sayfasındaki son hesaptan."),
        tr.ek2_bolumu(EK2, 750, "50.000 altı"),
        tr.ek2_kiyas_bolumu(degistir.get("senaryolar", [s])),
        tr.irdeleme_bolumu(degistir.get("irdeleme", [_Sonuc("konut", "Konut yoğunluğu", [("Konut adası", "1")],
                                                            ["örnek irdeleme uyarısı"])])),
        tr.denetim_bolumu([("Plan denetimi", [{"seviye": "uyari", "tur": "ince ada", "katman": "alan", "fid": 3,
                                                "aciklama": "ince"}], ""),
                           ("e-Plan ön denetimi", None, "dosya yok")], ("ince ada", "numarasız ada", "yeni tür")),
        tr.varsayimlar_bolumu([("Karma alanda konut payı", "%30", "MPYY md. 21/10")]),
    ]
    return tr.rapor_kur("deneme", bolumler, "16.12.2026 10:00")


def test_bolum_sirasi_ve_basliklar():
    r = _rapor()
    assert [b.kimlik for b in r.bolumler] == [k for k, _b in tr.BOLUMLER]
    metin = tr.html_metni(r)
    for _k, baslik in tr.BOLUMLER:
        assert f". {baslik}</h2>" in metin


def test_html_kendine_yeter_ve_basilir():
    metin = tr.html_metni(_rapor())
    assert "@media print" in metin and "page-break-before" in metin
    assert "data:image/png;base64," in metin
    assert not re.search(r"""(src|href)=["'](https?:)?//""", metin), "dış kaynak var"
    assert "<script" not in metin


def test_bilanco_yuzdeleri_ve_toplam():
    b = tr.bilanco_bolumu(_bilanco())
    t = b.tablolar[0]
    assert t.satirlar[0][0] == "GELİŞME KONUT ALANI ORTA"
    assert t.satirlar[0][3] == pytest.approx(100 * 20000 / 30000)
    assert t.satirlar[-1][0] == "TOPLAM" and t.satirlar[-1][2] == pytest.approx(3.0) and t.satirlar[-1][4] == 4
    assert b.uyarilar == ["örnek uyarı"]


def test_nufus_yogunluklari():
    b = tr.nufus_bolumu(_bilanco(), 40000.0)
    satirlar = {r[0]: r for r in b.tablolar[0].satirlar}
    assert satirlar["Net yoğunluk (kişi/ha, konut alanı)"][2] == pytest.approx(750 / 2.0)
    assert satirlar["Brüt yoğunluk (kişi/ha, brüt yapı alanı)"][2] == pytest.approx(250.0)
    assert satirlar["Plan geneli yoğunluk (kişi/ha, plan onama sınırı)"][1] == pytest.approx(363 / 4.0)
    assert any("Planlama birimi katmanı yok" in n for n in b.notlar)


def test_dop_tavan_ve_hesaplanmadi():
    b = tr.dop_bolumu(DOP_SATIRLARI, DOP)
    assert "%41,25" in b.notlar[0] and "tavanın altında" in b.notlar[0]
    asim = tr.dop_bolumu(DOP_SATIRLARI, dict(DOP, dop_orani=50.0))
    assert "aşıyor" in asim.notlar[0]
    bos = tr.dop_bolumu(None, None, neden="denendi")
    assert not bos.hesaplandi and bos.notlar[0].startswith(tr.HESAPLANMADI)


def test_ek2_acik_ve_toplam():
    b = tr.ek2_bolumu(EK2, 750)
    assert b.tablolar[0].satirlar[1][4] == "açık var"
    assert b.tablolar[0].satirlar[-1][1:4] == [10000.0, 10500.0, -500.0]
    assert any("AÇIK VE YEŞİL" in n for n in b.notlar)


def test_ek2_kiyas_hesaplanmadi_notu():
    r = _rapor(senaryolar=None, irdeleme=None)
    assert r.bolum("ek2_kiyas").notlar[0].startswith(tr.HESAPLANMADI)
    assert r.bolum("irdeleme").notlar[0].startswith(tr.HESAPLANMADI)
    metin = tr.html_metni(r)
    assert "Hesaplanmadı: Ek-2 Kıyas sayfasında" in metin


def test_ek2_kiyas_sayilari_nip_tablosundan():
    from pln3113_nip.core.ek2_kiyas import nip_tablosu
    r = _rapor()
    s = Senaryo("revizyon", "Revizyon planı", 750, [("İLKOKUL ALANI", 4000.0), ("PARK VE YEŞİL ALAN", 6000.0)])
    beklenen = {x["ad"]: x["hucreler"][0]["ihtiyac_m2"] for x in nip_tablosu([s])}
    tablo = r.bolum("ek2_kiyas").tablolar[1]
    assert {row[0]: row[2] for row in tablo.satirlar} == pytest.approx(beklenen)


def test_denetim_kayit_listesi_ve_turler():
    b = _rapor().bolum("denetim")
    turler = [r[0] for r in b.tablolar[0].satirlar]
    assert {"ince ada", "numarasız ada", "yeni tür", "TOPLAM"} <= set(turler)
    assert any("çalıştırılamadı" in n for n in b.notlar)
    onceki = list(tr.DENETIM_KAYNAKLARI)
    try:
        tr.denetim_kaynagi_ekle("Lejant uyumu", lambda _p: [])
        tr.denetim_kaynagi_ekle("Lejant uyumu", lambda _p: [{"tur": "x"}])
        assert [a for a, _f in tr.DENETIM_KAYNAKLARI].count("Lejant uyumu") == 1
    finally:
        tr.DENETIM_KAYNAKLARI[:] = onceki


def test_yinelenen_bulgu_bir_kez():
    bl = {"seviye": "hata", "tur": "örtüşen aks", "katman": "cizgi", "fid": 1, "aciklama": "a"}
    b = tr.denetim_bolumu([("A", [bl], ""), ("B", [dict(bl)], "")])
    assert b.tablolar[0].satirlar[-1][1] == 1 and b.uyarilar


def test_excel_sayfalari(tmp_path):
    pytest.importorskip("openpyxl")
    import openpyxl
    yol = tr.excel_yaz(str(tmp_path / "teslim"), _rapor())
    wb = openpyxl.load_workbook(yol)
    assert wb.sheetnames == [b[:31] for _k, b in tr.BOLUMLER]
    hucreler = [c.value for row in wb["Plan bilançosu"].iter_rows() for c in row if c.value is not None]
    assert "TOPLAM" in hucreler and 30000 in hucreler


def test_html_yaz(tmp_path):
    yol = tr.html_yaz(str(tmp_path / "teslim"), _rapor(), "1.24.0")
    metin = Path(yol).read_text(encoding="utf-8")
    assert yol.endswith(".html") and "v1.24.0" in metin and "&lt;" not in tr.BASLIKLAR["kunye"]


def test_afet_varsayim_satirlari():
    satirlar = {k: (d, kay) for k, d, kay in tr.afet_varsayim_satirlari()}
    assert satirlar["Afet toplanma yürüme eşiği"][0] == "500 m"
    assert satirlar["Afet toplanma alanında kişi başı alan"][0] == "1,5 m²/kişi"
    assert satirlar["Parklar afet toplanma alanı sayılır"][0] == "evet"
    assert satirlar["Geçici barınma alanı büyüklük eşiği (park)"][0] == "10,0 ha"
    assert satirlar["Barınma alanında kişi başı alan"][0] == "45,0 m²/kişi"
    assert satirlar["Barınma alanına ağ mesafesi sınıf sınırı"][0] == "2.000 m"
    # literatür değerleri kaynağıyla ve "mevzuatta sabit değil" diye yazılır
    for konu in ("Afet toplanma yürüme eşiği", "Afet toplanma alanında kişi başı alan",
                 "Geçici barınma alanı büyüklük eşiği (park)", "Barınma alanında kişi başı alan"):
        assert satirlar[konu][1].startswith("Mevzuatta sabit değil; literatür değeri ("), konu
    assert "Sphere" in satirlar["Barınma alanında kişi başı alan"][1]
    # kullanıcı ayarı ve 1.25 anahtarı
    a = {k: d for k, d, _ in tr.afet_varsayim_satirlari({"afet_barinma_esik_ha": 5.0, "afet_yesil_dahil": False})}
    assert a["Geçici barınma alanı büyüklük eşiği (park)"] == "5,0 ha" and a["Parklar afet toplanma alanı sayılır"] == "hayır"
    assert any(k == "Barınma alanında kişi başı alan" for k, *_ in tr.varsayim_satirlari())
