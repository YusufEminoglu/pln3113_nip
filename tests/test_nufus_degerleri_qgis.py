# -*- coding: utf-8 -*-
"""QGIS değer testleri: Nüfus, NİP & DOP ve Ek-2 Kıyas sayfaları (v1.15, B2).

Sayılar elle hesaplanmış fikstürlerle denetlenir; sayfaların aynı sınıfı ve aynı nüfusu verdiği
gerçek panelde de sınanır.

- Tek kullanım sınıflaması: Ek-1e kataloğunun 199 adı NİP & DOP (DOP sınıfı, Ek-2 grubu, kurallar
  tablosu varsayılanı), Ek-2 Kıyas ve plan bilançosunda aynı sınıfı alır; karar K1: MİA'lı plan DOP %40;
  karar K5: günübirlik tesis, endüstriyel gelişme, tuzla, rafineri, türbin, doğalgaz ve regülatör tahsis,
  makilik ve korunacak alanlar harice (düzenekte DOP %70 -> %37,5).
- Tek nüfus hesabı (B2.1): NİP & DOP ile plan bilançosu aynı planda aynı toplamı verir (brüt yapı
  alanı, kademe ve dagit); karar K3: açık uçlu kademe ("Çok Yüksek" 401) ve YogunlukDeger.
- Karar K4: 65.000 + 26.000 ilçe projeksiyon nüfusu "75.001-150.000" grubunu üç sayfada ve donatı
  erişiminde seçer.
- Sessiz yanlış sonuçlar: sınır kutusu boş başlar, nüfus girişinde belirsiz yazım reddedilir, kurallar
  kutusu açılınca sonuç değişmez, sınır kiplerinde poligon parçası korunur ve sınırı aşan toplam
  uyarılır, göç oranı ve hedef 0 reddedilir, eksik kırılganlık göstergesi nötr puan alır.
- Kırılganlık EPSG:3857 ve 5253'te aynı puan; kohort durağan nüfusta 80+ korunur.
- Çıktılar: tekrar koşuda katman çoğalmaz, Excel'de sayılar sayıdır, panoda kimlik ve renk, açık-yeşil
  göstergesi Ek-2 yeterliliği (K2), sütun tahmini ve yanlış sütun reddi, Ek-2 Kıyas durum satırı.
- Düzeltme turu: fonksiyonu değişen adanın eski kademe kodu nüfus vermez; yol aksı kutusu boşken iç yol
  payı planın Yolorta'sından; ilçe nüfusu açılan projeden okunur ve projeksiyon aktarılınca ilçe nüfusu
  olur; karma alan (K6), md. 18 dışı kullanımlar (K7), YogunlukDeger uyarıları (K8), sınıflama boşlukları,
  göç hızı uyarısı, tahmini yol, pano metinleri, NİP aracında zorunlu hedef nüfus.

Çalıştırma (monorepo kökünden, offscreen):
    python-qgis-ltr.bat -m pln3113_nip.tests.test_nufus_degerleri_qgis
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PLUGIN_DIR = Path(__file__).resolve().parent.parent
if str(PLUGIN_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR.parent))

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCoordinateTransformContext,
    QgsDistanceArea,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProcessingUtils,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)

_RESULTS = []
X0, Y0 = 500000.0, 4200000.0  # EPSG:5253 (TM27) merkez meridyeni: ölçek ~1
ORTA = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ORTA (121-250 KİŞİ/HA)"
COK_YUKSEK = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) ÇOK YÜKSEK (401 KİŞİ/HA ÜSTÜNDE)"
SEYREK = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) SEYREK (50 KİŞİ/HA ALTINDA)"
MIA = "MERKEZİ İŞ ALANI (MİA) (1.DERECE MERKEZ)"
PARK = "PARK VE YEŞİL ALAN"
# Karar K5 (17 Kasım 2026): kamu kesintisi sayılmayan katalog adları
K5_TAHSIS = ("GÜNÜBİRLİK TESİS ALANI", "ENDÜSTRİYEL GELİŞME BÖLGESİ", "TUZLA ALANI", "RAFİNERİ-PETROKİMYA TESİSİ ALANI",
             "TÜRBİN ALANI", "DOĞALGAZ İLETİM/DAĞITIM TESİSİ ALANI", "REGÜLATÖR ALANI")
K5_HARICE = ("MAKİLİK- FUNDALIK ALAN", "DOĞAL VE EKOLOJİK YAPISI KORUNACAK ALAN", "EKOLOJİK ÖNEME SAHİP ALAN")
KAMU = "DOP İÇİ - KAMU (KESİNTİ)"
OZEL = "DOP İÇİ - ÖZEL (TAHSİS)"
DISI = "DOP DIŞI (HARİÇ)"
_PROVIDERS = []


def _ok(name, condition, detail=""):
    tag = "PASS" if condition else "FAIL"
    print(f"  [{tag}] {name}" + (f" - {detail}" if detail else ""))
    _RESULTS.append(bool(condition))
    return bool(condition)


def _kare(x, y, w, h, x0=X0, y0=Y0):
    return QgsGeometry.fromRect(QgsRectangle(x0 + x, y0 + y, x0 + x + w, y0 + y + h))


def _katman(satirlar, ad="adalar", crs="EPSG:5253", alanlar=("fonk:string",)):
    """Bellek poligon katmanı: satırlar [(geometri, [değerler])]."""
    uri = f"Polygon?crs={crs}" + "".join(f"&field={a}" for a in alanlar)
    lyr = QgsVectorLayer(uri, ad, "memory")
    feats = []
    for g, degerler in satirlar:
        f = QgsFeature(lyr.fields())
        f.setGeometry(g)
        f.setAttributes(list(degerler))
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    lyr.updateExtents()
    return lyr


def _da(lyr):
    da = QgsDistanceArea()
    da.setSourceCrs(lyr.crs(), QgsCoordinateTransformContext())
    da.setEllipsoid("EPSG:7019")
    return da


def _hesap(lyr, sutun="fonk", hedef=65000, **kw):
    from pln3113_nip.core.nip_calculator import NipCalculatorEngine
    return NipCalculatorEngine.calculate(list(lyr.getFeatures()), lyr.fields(), sutun, hedef, _da(lyr), **kw)


def _katalog_adlari():
    yol = PLUGIN_DIR / "resources" / "mpyy_117" / "mpyy_detail_hierarchy.json"
    return [r["sembol_adi"] for r in json.loads(yol.read_text(encoding="utf-8"))["records"]]


def _alg(alg_id):
    reg = QgsApplication.processingRegistry()
    if reg.providerById("pln3113") is None:
        from pln3113_nip.provider import NipEklentiProvider
        _PROVIDERS.append(NipEklentiProvider())
        reg.addProvider(_PROVIDERS[-1])
    return reg.createAlgorithmById(alg_id)


def _rig():
    from pln3113_nip.tests.test_dock_qgis import Rig
    return Rig()


def _pump(s=0.1):
    from pln3113_nip.tests.test_dock_qgis import pump
    pump(s)


def _nip_kos(dock, katman, sutun="fonk", sinir=None, yol=None):
    """Paneldeki NİP & DOP koşusu (gerçek düğme)."""
    dock.set_page(dock.nip_page_index)
    dock.cmb_nip_layer.setLayer(katman)
    _pump(0.1)
    i = dock.cmb_fonk_field.findText(sutun)
    dock.cmb_fonk_field.setCurrentIndex(i)
    dock.cmb_sinir_layer.setLayer(sinir)
    dock.cmb_yol_layer.setLayer(yol)
    _pump(0.1)
    dock.btn_run_nip.click()
    _pump(0.2)
    return getattr(dock, "_last_nip_summary", None)


# ---------------------------------------------------------------------------
# B2.2 + K1: tek kullanım sınıflaması
# ---------------------------------------------------------------------------
def test_katalog_siniflari():
    print("Tek kullanım sınıflaması: Ek-1e kataloğunun 199 adı")
    from pln3113_nip.core.ek2_kiyas import esle, nip_tablosu
    from pln3113_nip.core.ek2_kiyas_qgis import senaryo_olustur
    from pln3113_nip.core.kullanim_sinifi import dop_turu
    from pln3113_nip.core.plan_bilancosu import yerel_donati_mi
    from pln3113_nip.core.statu import statu_mu
    from pln3113_nip.core.tire_constants import get_default_dop_rule, identify_facility_category

    adlar = _katalog_adlari()
    lyr = _katman([(_kare((i % 20) * 30, (i // 20) * 30, 20, 20), [ad]) for i, ad in enumerate(adlar)], "katalog")
    items, s = _hesap(lyr)
    statuler = [ad for ad in adlar if statu_mu(ad)]
    _ok("199 ad: statüler (sınır, koruma, müdahale, çizgi türleri) bütün sayfalarda hesap dışı, gerisi işlenir",
        len(adlar) == 199 and len(items) == 199 - len(statuler) and s["elenen_ada"]["statu"] == len(statuler)
        and all(esle(ad) is None and identify_facility_category(ad) is None for ad in statuler),
        f"{len(items)} işlendi, {len(statuler)} statü")
    farklar = []
    for it in items:
        ad = it["fonk_raw"]
        e = esle(ad)
        if it["donati_kategori"] != (e[0] if e else None) or identify_facility_category(ad) != it["donati_kategori"]:
            farklar.append(f"Ek-2 {ad}: {it['donati_kategori']} / {e}")
        if it["dop_turu"] != get_default_dop_rule(ad)[2] or it["dop_turu"] != dop_turu(ad):
            farklar.append(f"DOP {ad}: {it['dop_turu']} / {get_default_dop_rule(ad)[2]}")
        if it["yerel_donati"] != (yerel_donati_mi(ad) and not it["is_konut"]):
            farklar.append(f"yerel donatı {ad}")
    _ok("NİP & DOP: her adın DOP sınıfı kurallar tablosu varsayılanıyla, Ek-2 grubu Ek-2 Kıyas ve plan "
        "bilançosuyla aynı", not farklar, "; ".join(farklar[:4]))
    senaryo, _u = senaryo_olustur("revizyon", "Revizyon", lyr, "fonk", None, 65000)
    kiyas = {r["kategori"]: r["hucreler"][0]["alan_m2"] for r in nip_tablosu([senaryo]) if r["tur"] == "kategori"}
    nip = {r["kategori_id"]: r["toplam_m2"] for r in s["ek2_rapor"]}
    _ok("Ek-2 Kıyas ve NİP & DOP Ek-2 tablosu aynı katmanda her kategoride aynı alanı sayar",
        set(kiyas) == set(nip) and all(abs(kiyas[k] - nip[k]) < 1.0 for k in nip),
        str({k: (round(kiyas[k]), round(nip[k])) for k in nip}))
    beklenen = {"TIR, KAMYON, MAKİNE PARKI VE GARAJ ALANI": (OZEL, None),
                "ENERJİ ÜRETİM ALANI": (OZEL, None),
                "YENİLENEBİLİR ENERJİ KAYNAKLARINA DAYALI ÜRETİM TESİSİ ALANI": (OZEL, None),
                "İÇME SUYU TESİSLERİ ALANI (DEPOLAMA-ARITMA-TERFİ MERKEZİ)": (KAMU, "TEKNIK_ALTYAPI"),
                "AFET ARAMA KURTARMA HİZMET LOJİSTİK MERKEZLERİ ALANI": (KAMU, None),
                "PARK VE YEŞİL ALAN": (KAMU, "YESIL_ALAN"),
                "SEMT SPOR ALANI": (KAMU, "YESIL_ALAN")}
    by_ad = {it["fonk_raw"]: it for it in items}
    yanlis = {ad: (by_ad[ad]["dop_turu"], by_ad[ad]["donati_kategori"]) for ad, b in beklenen.items()
              if (by_ad[ad]["dop_turu"], by_ad[ad]["donati_kategori"]) != b}
    _ok("çakışmalar: TIR parkı yeşil ve kamu değil, enerji üretimi teknik altyapı değil, içme suyu tesisi "
        "kamu (DEPOLAMA sözcüğü özel yapmaz), afet lojistik merkezi kamu", not yanlis, str(yanlis))
    k1 = {ad: by_ad[ad]["dop_turu"] for ad in (MIA, "LOJİSTİK TESİS ALANI", "TOPLU İŞYERLERİ", "YÜKSEK ÖĞRETİM ALANI",
                                               "TERMİNAL (OTOGAR)", "KUMSAL- PLAJ")}
    _ok("K1: MİA, lojistik, toplu işyerleri, yükseköğretim ve terminal kamu kesintisi değil tahsis; kumsal-plaj "
        "harice ayrılır", all(v == OZEL for a, v in k1.items() if a != "KUMSAL- PLAJ") and k1["KUMSAL- PLAJ"] == DISI,
        str(k1))
    # Serbest metin: ilköğretim NİP & DOP'ta da eğitimdir (eskiden yalnız Ek-2 Kıyas'ta)
    serbest = _katman([(_kare(0, 0, 50, 100), ["İLKÖĞRETİM ALANI"]), (_kare(100, 0, 50, 100), ["Otogar"]),
                       (_kare(200, 0, 50, 100), ["MİA"])], "serbest")
    items2, _s2 = _hesap(serbest)
    sinif2 = {it["fonk_raw"]: (it["dop_turu"], it["donati_kategori"]) for it in items2}
    _ok("serbest metin: İLKÖĞRETİM ALANI eğitim (kamu), Otogar ve MİA tahsis",
        sinif2 == {"İLKÖĞRETİM ALANI": (KAMU, "EGITIM"), "Otogar": (OZEL, None), "MİA": (OZEL, None)}, str(sinif2))


def test_k1_mia_dop():
    print("K1: MİA'lı düzenekte DOP %40 (bugün %50)")
    from pln3113_nip.core.tire_constants import norm_tr
    lyr = _katman([(_kare(0, 0, 50, 100), [ORTA]), (_kare(50, 0, 30, 100), [PARK]), (_kare(80, 0, 10, 100), [MIA])])
    sinir = _kare(0, 0, 100, 100)  # 10.000 m²; adalar 9.000 -> yol 1.000
    _i, s = _hesap(lyr, sinir_geom=sinir)
    d = s["dop_ozet"]
    # kamu = park 3.000 + yol 1.000 = 4.000 / 10.000 = %40
    _ok("MİA tahsis sayılır: DOP = (park 3.000 + yol 1.000) / 10.000 = %40", abs(d["dop_orani"] - 40.0) < 0.01
        and abs(d["toplam_ozel_tahsis_m2"] - 6000.0) < 2.0, f"%{d['dop_orani']}")
    eski = {"dop": {norm_tr(MIA): {"include": True, "dop_turu": KAMU}}}
    _i, s_eski = _hesap(lyr, sinir_geom=sinir, rules_config=eski)
    _ok("eski sınıflama (MİA kamu kesintisi) aynı düzenekte %50 verirdi",
        abs(s_eski["dop_ozet"]["dop_orani"] - 50.0) < 0.01, f"%{s_eski['dop_ozet']['dop_orani']}")


def test_k5_dop_siniflari():
    print("K5: günübirlik tesis, endüstriyel gelişme, tuzla, rafineri, türbin, doğalgaz ve regülatör tahsis; "
          "makilik ve korunacak alanlar harice")
    from pln3113_nip.core.kullanim_sinifi import dop_turu
    from pln3113_nip.core.tire_constants import get_default_dop_rule
    beklenen = {**{ad: OZEL for ad in K5_TAHSIS}, **{ad: DISI for ad in K5_HARICE}}
    lyr = _katman([(_kare(i * 30, 0, 20, 20), [ad]) for i, ad in enumerate(beklenen)], "k5")
    items, _s = _hesap(lyr)
    nip = {it["fonk_raw"]: (it["dop_turu"], it["dop_durumu"]) for it in items}
    yanlis = {}
    for ad, sinif in beklenen.items():
        durum = "DOP DIŞI" if sinif == DISI else "DOP İÇİ"
        if (nip.get(ad) != (sinif, durum) or dop_turu(ad) != sinif
                or get_default_dop_rule(ad) != (sinif != DISI, durum, sinif)):
            yanlis[ad] = (nip.get(ad), get_default_dop_rule(ad))
    _ok("katalogdaki 10 ad: yedisi tahsis (kesinti dışı), üçü harice; NİP & DOP ve kurallar tablosu varsayılanı aynı",
        len(items) == 10 and not yanlis, str(yanlis))
    serbest = {("Makilik", None): DISI, ("Maki", "DogalKarakter"): DISI,
               ("Tarımsal niteliği korunacak alan", "AraziKullanimiDevamEttirilerekKorunacakAlanlar"): DISI,
               ("Rüzgar türbini", None): OZEL, ("Doğal gaz regülatörü", None): OZEL,
               ("Günübirlik alan", None): OZEL, ("Tuzla", None): OZEL,
               ("İçme suyu regülatörü", None): KAMU, ("Park", None): KAMU}
    yanlis2 = {k: dop_turu(*k) for k, v in serbest.items() if dop_turu(*k) != v}
    _ok("serbest metin ve tür: makilik ve korunacak alan türü harice; türbin, doğalgaz, günübirlik ve tuzla tahsis; "
        "içme suyu regülatörü ve park kamu kalır", not yanlis2, str(yanlis2))


def test_k5_dop_degisimi():
    print("K5: günübirlik tesisli ve makilikli düzenekte DOP %37,5 (bugün %70)")
    from pln3113_nip.core.tire_constants import norm_tr
    gunubirlik, makilik = K5_TAHSIS[0], K5_HARICE[0]
    lyr = _katman([(_kare(0, 0, 30, 100), [ORTA]), (_kare(30, 0, 20, 100), [PARK]),
                   (_kare(50, 0, 20, 100), [gunubirlik]), (_kare(70, 0, 20, 100), [makilik])])
    sinir = _kare(0, 0, 100, 100)  # 10.000 m²; adalar 9.000 -> yol 1.000
    _i, s = _hesap(lyr, sinir_geom=sinir)
    d = s["dop_ozet"]
    # makilik 2.000 harice -> DOP esas alanı 8.000; kamu = park 2.000 + yol 1.000 = 3.000 -> %37,5
    _ok("makilik harice (esas alan 8.000 m²), günübirlik tesis tahsis (konutla 5.000 m²): DOP = 3.000 / 8.000 "
        "= %37,5, yasal sınırda", abs(d["dop_orani"] - 37.5) < 0.01 and abs(d["dop_disi_alan_m2"] - 2000.0) < 2.0
        and abs(d["dop_esas_alan_m2"] - 8000.0) < 3.0 and abs(d["toplam_ozel_tahsis_m2"] - 5000.0) < 2.0
        and "UYGUN" in d["dop_uygunluk"], f"%{d['dop_orani']} {d['dop_uygunluk']}")
    eski = {"dop": {norm_tr(ad): {"include": True, "dop_turu": KAMU} for ad in (gunubirlik, makilik)}}
    _i, s_eski = _hesap(lyr, sinir_geom=sinir, rules_config=eski)
    _ok("eski sınıflama (ikisi de kamu kesintisi) aynı düzenekte %70 verirdi ve yasal sınırı aşardı",
        abs(s_eski["dop_ozet"]["dop_orani"] - 70.0) < 0.01 and "AŞIYOR" in s_eski["dop_ozet"]["dop_uygunluk"],
        f"%{s_eski['dop_ozet']['dop_orani']}")


# ---------------------------------------------------------------------------
# B2.1 + K3: tek nüfus hesabı
# ---------------------------------------------------------------------------
def test_tek_nufus_hesabi(tmpdir):
    print("Tek nüfus hesabı: NİP & DOP ile plan bilançosu aynı planda aynı toplam")
    from pln3113_nip.core.nip_calculator import build_distance_area, ic_yol_orani
    from pln3113_nip.core.plan_bilancosu import plan_bilancosu
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara

    # Denetimdeki örnek: 10 ha orta konut + 5 ha park; net ada x yoğunluk 1.210-2.500 kişi verirdi
    lyr = _katman([(_kare(0, 0, 500, 200), [ORTA]), (_kare(600, 0, 250, 200), [PARK])])
    _i, s = _hesap(lyr)
    _ok("brüt yapı alanı: (10 ha konut + 5 ha park) x 121-250 = 1.815-3.750 kişi (net ada 1.210-2.500 değil)",
        (s["toplam_alt_nufus"], s["toplam_ust_nufus"]) == (1815, 3750) and abs(s["toplam_brut_alani_ha"] - 15.0) < 0.01,
        f"{s['toplam_alt_nufus']}-{s['toplam_ust_nufus']}, brüt {s['toplam_brut_alani_ha']} ha")

    alan, cizgi, _ = _izgara(tmpdir, "nufus", 3)
    adalar = sorted((f for f in alan.getFeatures() if not f["mpyy_tur"]), key=lambda f: f.id())
    adalara_fonksiyon_ver(ORTA, hedefler=[(alan, [adalar[0].id(), adalar[1].id()])])
    adalara_fonksiyon_ver(ORTA, hedefler=[(alan, [adalar[2].id()])], ek_nitelik={"YogunlukDeger": 300.0})
    adalara_fonksiyon_ver(PARK, hedefler=[(alan, [adalar[3].id()])])
    b = plan_bilancosu()
    project = QgsProject.instance()
    da, _e, _s = build_distance_area(alan.crs(), project.transformContext(), project.ellipsoid())
    oran, _tipsiz = ic_yol_orani(cizgi)
    from pln3113_nip.core.nip_calculator import NipCalculatorEngine
    _i, s = NipCalculatorEngine.calculate(list(alan.getFeatures()), alan.fields(), "fonksiyon", 65000, da,
                                          ic_yol_orani=oran)
    _ok("aynı plan: NİP & DOP toplamı plan bilançosuyla aynı (brüt yapı alanı, YogunlukDeger 300 dahil)",
        (s["toplam_alt_nufus"], s["toplam_ust_nufus"]) == (round(b.alt_nufus), round(b.ust_nufus))
        and abs(s["brut_yapi"]["brut_m2"] - b.brut_m2) < 1.0 and b.ust_nufus > 0,
        f"NİP {s['toplam_alt_nufus']}-{s['toplam_ust_nufus']} / bilanço {round(b.alt_nufus)}-{round(b.ust_nufus)}")
    rig = _rig()
    try:
        dock = rig.dock
        ozet = _nip_kos(dock, alan, "fonksiyon", yol=cizgi)
        _ok("panelde de aynı: NİP & DOP sayfası plan bilançosunun nüfusunu verir",
            ozet is not None and abs(ozet["toplam_ust_nufus"] - round(b.ust_nufus)) <= 1
            and abs(ozet["toplam_alt_nufus"] - round(b.alt_nufus)) <= 1,
            f"{ozet and (ozet['toplam_alt_nufus'], ozet['toplam_ust_nufus'])} / {round(b.alt_nufus)}-{round(b.ust_nufus)}")
    finally:
        rig.close()
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()


def test_platform_sinirda_kesilir(tmpdir):
    print("Yol platformu plan sınırının dışına uzar: bilanço da NİP & DOP gibi sınırda keser")
    from qgis.core import QgsVectorLayerUtils

    from pln3113_nip.core.nip_calculator import NipCalculatorEngine, build_distance_area, ic_yol_orani, measure_road_polygons
    from pln3113_nip.core.plan_bilancosu import _OLCULER, plan_bilancosu
    alan, cizgi, adalar = _izgara_plani(tmpdir, "sinirda", [(ORTA, None)] * 9)
    project = QgsProject.instance()
    da, _e, _s = build_distance_area(alan.crs(), project.transformContext(), project.ellipsoid())
    ham = sum(da.measureArea(f.geometry()) for f in alan.getFeatures() if f["mpyy_tur"] == "DigerYolNesneleri")
    ada_birlesim = QgsGeometry.unaryUnion([f.geometry() for f in adalar])
    sinir = QgsGeometry.fromRect(ada_birlesim.boundingBox())  # dış yol yarıları sınırın dışında kalır
    b0 = plan_bilancosu()  # sınır yok: bütün platform
    _ok("sınırsız plan: bilanço bütün platformu sayar", abs(b0.yol_m2 - ham) < 1.0, f"{b0.yol_m2:.0f} / {ham:.0f}")
    alan.startEditing()
    alan.addFeature(QgsVectorLayerUtils.createFeature(alan, sinir, {alan.fields().indexOf("mpyy_tur"): "PlanSiniri",
                                                                    alan.fields().indexOf("fonksiyon"): "PLAN ONAMA SINIRI"}))
    alan.commitChanges()
    b = plan_bilancosu()
    kes, _n, _u = measure_road_polygons(alan, alan.crs(), project.transformContext(), da, sinir)
    _ok("platform sınırın dışına uzuyor (düzenek)", kes < ham - 100.0, f"{kes:.0f} < {ham:.0f}")
    _ok("sınır eklenince bilanço platformu sınırda keser (NİP & DOP'un measure_road_polygons'u ile aynı)",
        abs(b.yol_m2 - kes) < 1.0 and abs(b.yol_m2 - ham) > 100.0, f"bilanço {b.yol_m2:.0f} / NİP {kes:.0f} / ham {ham:.0f}")
    oran = ic_yol_orani(cizgi)[0]
    _i, s = NipCalculatorEngine.calculate(list(alan.getFeatures()), alan.fields(), "fonksiyon", 65000, da,
                                          sinir_geom=sinir, sinir_modu="clip", ic_yol_orani=oran)
    _ok("sınır dışı platformda bilanço ve NİP & DOP nüfusu aynı",
        (s["toplam_alt_nufus"], s["toplam_ust_nufus"]) == (round(b.alt_nufus), round(b.ust_nufus)),
        f"NİP {s['toplam_alt_nufus']}-{s['toplam_ust_nufus']} / bilanço {round(b.alt_nufus)}-{round(b.ust_nufus)}"
        f"")
    b2 = plan_bilancosu()
    _ok("ikinci hesap önbellekten aynı sonucu verir", abs(b2.yol_m2 - b.yol_m2) < 1e-6 and b2.ust_nufus == b.ust_nufus)
    _OLCULER.bosalt()


def test_k3_acik_uclu_kademe():
    print("K3: açık uçlu kademeler (seyrek, çok yüksek) ve YogunlukDeger")
    lyr = _katman([(_kare(0, 0, 100, 100), [COK_YUKSEK])])
    items, s = _hesap(lyr)
    _ok("YogunlukDeger'siz çok yüksek ada: alt ve üst 401 kişi/ha, uyarılır (uydurma 600 üst sınırı yok)",
        (items[0]["alt_snr"], items[0]["ust_snr"]) == (401.0, 401.0)
        and (s["toplam_alt_nufus"], s["toplam_ust_nufus"]) == (401, 401)
        and any("üst sınırı yok" in u for u in s["uyarilar"]), str(s["uyarilar"][:2]))
    lyr2 = _katman([(_kare(0, 0, 100, 100), [COK_YUKSEK, 500])], alanlar=("fonk:string", "YogunlukDeger:double"))
    items2, s2 = _hesap(lyr2)
    _ok("YogunlukDeger 500 girilmişse alt ve üst nüfus 500 kişi/ha, uyarı yok",
        (s2["toplam_alt_nufus"], s2["toplam_ust_nufus"]) == (500, 500)
        and not any("sınırı yok" in u for u in s2["uyarilar"]))
    lyr3 = _katman([(_kare(0, 0, 100, 100), ["Gelişme Konut Alanı (Çok Yüksek)"]), (_kare(200, 0, 100, 100), [SEYREK])])
    items3, s3 = _hesap(lyr3)
    snr = {it["fonk_raw"]: (it["alt_snr"], it["ust_snr"]) for it in items3}
    _ok("'Ç' katlanır: serbest metindeki '(Çok Yüksek)' 401 (eskiden 251-400); seyrek 0-50 (uydurma 25 yok)",
        snr == {"Gelişme Konut Alanı (Çok Yüksek)": (401.0, 401.0), SEYREK: (0.0, 50.0)}
        and any("alt sınırı yok" in u for u in s3["uyarilar"]), str(snr))


def test_k4_ek2_grubu():
    print("K4: tek ilçe projeksiyon nüfusu; 65.000 + 26.000 -> 75.001-150.000, üç sayfada aynı grup")
    from pln3113_nip.core.ek2_kiyas import ilce_projeksiyon_nufusu
    from pln3113_nip.core.plan_bilancosu import Bilanco, ek2_ozeti
    QgsProject.instance().clear()
    lyr = _katman([(_kare(0, 0, 100, 100), [ORTA]), (_kare(200, 0, 100, 100), ["SOSYAL TESİS ALANI"])], "k4")
    QgsProject.instance().addMapLayer(lyr)
    rig = _rig()
    try:
        dock = rig.dock
        dock.spn_proj_nufus.setValue(65000)
        dock.spn_kirsal_nufus.setValue(26000)
        _pump(0.05)
        _ok("ilçe projeksiyon nüfusu varsayılanı hedef + kırsal = 91.000; iki sayfadaki kutu ve proje aynı değer",
            dock.spn_ilce_nufus.value() == 91000 and dock.spn_ek2_ilce_nufus.value() == 91000
            and ilce_projeksiyon_nufusu() == 91000 and "75.001-150.000" in dock.lbl_ilce_grup.text(),
            f"{dock.spn_ilce_nufus.value()} {dock.lbl_ilce_grup.text()!r}")
        ozet = _nip_kos(dock, lyr)
        _ok("NİP & DOP: Ek-2 nüfus grubu 75.001-150.000 (sosyal tesis standardı 1,0 m²/kişi)",
            ozet["ek2_nufus_grubu"] == "75.001-150.000"
            and next(r for r in ozet["ek2_rapor"] if r["kategori_id"] == "SOSYAL_KULTUREL")["standart_m2"] == 1.0,
            ozet["ek2_nufus_grubu"])
        g = dock._ek2_girdiler["revizyon"]
        g["katman"].setLayer(lyr)
        _pump(0.2)
        g["sutun"].setField("fonk")
        g["nufus"].setValue(30000)  # senaryonun kendi nüfusu 0-75.000 grubunda
        dock._on_ek2_hesapla()
        s = dock._ek2_senaryolar[0]
        _ok("Ek-2 Kıyas: senaryo nüfusu 30.000 olsa da grup ilçe projeksiyon nüfusundan (75.001-150.000); durum "
            "satırı eşleşen alan payını söyler", s.grup == 1 and s.nufus == 30000
            and "75.001-150.000" in dock.lbl_ek2_durum.text() and "Ek-2 donatısına eşleşen alan" in dock.lbl_ek2_durum.text(),
            dock.lbl_ek2_durum.text()[:160])
        b = Bilanco()
        b.kullanim = {"SOSYAL TESİS ALANI": [5000.0, 1]}
        sosyal = next(r for r in ek2_ozeti(b, nufus=30000) if r[0].startswith("SOSYAL"))
        _ok("plan bilançosu: Ek-2 özeti projedeki ilçe nüfusunun grubunu kullanır (30.000 x 1,0 = 30.000 m² ihtiyaç)",
            abs(sosyal[2] - 30000.0) < 0.5, str(sosyal))
        dock.spn_ilce_nufus.setValue(0)  # varsayılana döner
        _pump(0.05)
        dock.spn_ilce_nufus.setValue(160000)
        _pump(0.05)
        dock.spn_proj_nufus.setValue(70000)
        _pump(0.05)
        _ok("elle girilen ilçe nüfusu korunur (hedef değişince güncellenmez); 0 yazılınca hedef + kırsala döner",
            dock.spn_ilce_nufus.value() == 160000 and dock.spn_ek2_ilce_nufus.value() == 160000,
            str(dock.spn_ilce_nufus.value()))
    finally:
        rig.close()
        QgsProject.instance().clear()


def test_k4_erisim_grubu(tmpdir):
    print("K4: donatı erişiminin Ek-2 standardı da ilçe projeksiyon nüfusunun grubundan")
    from pln3113_nip.core import erisim as er
    from pln3113_nip.core.ek2_kiyas import ilce_projeksiyon_nufusu, ilce_projeksiyon_nufusu_yaz
    from pln3113_nip.core.plan_bilancosu import ek2_ozeti, plan_bilancosu
    from pln3113_nip.maptools.erisim_penceresi import ErisimPenceresi
    from pln3113_nip.tests.test_erisim_qgis import _el_plani

    # 1.000 kişilik el hesabı planı (planın nüfusu 0-75.000 grubunda); eğitim adasına yalnız K2 erişir
    _alan, _cizgi, fid = _el_plani(tmpdir, "k4_erisim")
    mesafe = {"acik_yesil": 800.0, "egitim": 500.0}

    def std(s):
        return {k.anahtar: k.standart_m2_kisi for k in s.kategoriler}

    pencere = None
    try:
        ilce_projeksiyon_nufusu_yaz(0)
        s0 = er.erisim_hesapla(mesafeler=mesafe)
        _ok("ilçe nüfusu girilmemişse grup planın üst nüfusundan (1.000 -> 0-75.000), uyarıyla",
            ilce_projeksiyon_nufusu() is None and s0.grup_etiketi == "0-75.000"
            and std(s0)["sosyal_kulturel"] == 0.75
            and any("İlçe projeksiyon nüfusu girilmedi" in u for u in s0.uyarilar), s0.grup_etiketi)
        ilce_projeksiyon_nufusu_yaz(65000 + 26000)  # NİP & DOP ve Ek-2 Kıyas'taki kutunun yazdığı girdi
        s1 = er.erisim_hesapla(mesafeler=mesafe)
        b = plan_bilancosu(QgsProject.instance())
        sosyal = next(r for r in ek2_ozeti(b) if r[0].startswith("SOSYAL"))
        _ok("65.000 + 26.000: erişim 75.001-150.000 grubunun standardını kullanır (sosyal-kültürel 1,0 m²/kişi); "
            "plan bilançosunun Ek-2 özeti aynı grup; uyarı yok",
            s1.grup_etiketi == "75.001-150.000" and s1.grup_nufusu == 91000
            and std(s1) == {"egitim": 6.5, "saglik": 1.5, "acik_yesil": 10.0, "ibadet": 0.5, "sosyal_kulturel": 1.0}
            and abs(sosyal[2] - round(b.ust_nufus) * 1.0) < 0.5
            and not any("İlçe projeksiyon" in u for u in s1.uyarilar), f"{s1.grup_etiketi} {std(s1)} {sosyal}")
        ilce_projeksiyon_nufusu_yaz(200000)
        s2 = er.erisim_hesapla(mesafeler=mesafe, nufus="alt")
        k2 = next(a for a in s2.adalar if a.anahtar[1] == fid["K2"])
        _ok("200.000: 150.001-500.000 grubu, eğitim standardı 6,6; K2'nin eğitim endeksi 20 / 6,6 (planın nüfusu "
            "ve nüfus kipi grubu değiştirmez)", s2.grup_etiketi == "150.001-500.000" and std(s2)["egitim"] == 6.6
            and abs(k2.endeks["egitim"] - 20 / 6.6) < 5e-3, f"{s2.grup_etiketi} {k2.endeks['egitim']:.4f}")
        pencere = ErisimPenceresi()
        pencere.hesapla()
        _ok("erişim penceresi kullandığı Ek-2 grubunu yazar; sayılar Türkçe ('3 konut adası, 1.000 kişi')",
            "Ek-2 standardı 150.001-500.000 nüfus grubundan" in pencere.durum.text()
            and pencere.durum.text().startswith("3 konut adası, 1.000 kişi; "), pencere.durum.text()[:200])
    finally:
        if pencere is not None:
            pencere.close()
            pencere.deleteLater()
        ilce_projeksiyon_nufusu_yaz(0)
        QgsProject.instance().clear()


# ---------------------------------------------------------------------------
# Sessiz yanlış sonuçlar
# ---------------------------------------------------------------------------
def test_sinir_kutusu_bos_baslar():
    print("Sınır kutusu kendiliğinden ada katmanını seçmez")
    QgsProject.instance().clear()
    ada = _katman([(_kare(0, 0, 100, 100), [ORTA]), (_kare(200, 0, 100, 100), [PARK])], "a_adalar")
    baska = _katman([(_kare(-50, -50, 400, 200), ["x"])], "b_poligon")
    QgsProject.instance().addMapLayer(ada)
    QgsProject.instance().addMapLayer(baska)
    rig = _rig()  # panel katmanlar eklendikten sonra kurulur
    try:
        dock = rig.dock
        _ok("panel açılınca plan onama sınırı ve yol aksı kutuları boş",
            dock.cmb_sinir_layer.currentLayer() is None and dock.cmb_yol_layer.currentLayer() is None)
        dock.set_page(dock.nip_page_index)
        dock.cmb_nip_layer.setLayer(ada)
        _pump(0.1)
        dock.cmb_fonk_field.setCurrentIndex(dock.cmb_fonk_field.findText("fonk"))
        dock.btn_run_nip.click()
        _pump(0.2)
        ozet = dock._last_nip_summary
        _ok("sınır seçilmeden koşu: DOP tahmini (yasal hüküm yok), rozet TAHMİNİ",
            ozet["dop_ozet"]["tahmini"] and "TAHMİNİ" in dock.lbl_dop_badge.text(), dock.lbl_dop_badge.text())
        rig.boxes.shown.clear()
        dock._last_nip_summary = None
        dock.cmb_sinir_layer.setLayer(ada)
        _pump(0.1)
        dock.btn_run_nip.click()
        _pump(0.2)
        _ok("analiz katmanı sınır olarak seçilirse koşu reddedilir: 'Plan onama sınırı olarak analiz katmanı seçili'",
            dock._last_nip_summary is None
            and any("Plan onama sınırı olarak analiz katmanı seçili" in t for _k, t in rig.boxes.shown),
            str(rig.boxes.shown[-1:]))
    finally:
        rig.close()
        QgsProject.instance().clear()


def test_projeksiyon_girdisi():
    print("Nüfus projeksiyonu: belirsiz nüfus yazımı reddedilir, aşırı değişim uyarılır")
    from qgis.PyQt.QtWidgets import QTableWidgetItem
    rig = _rig()
    try:
        dock = rig.dock
        dock.set_page(dock.projection_page_index)

        def doldur(satirlar):
            dock.tbl_proj_input.setRowCount(len(satirlar))
            for r, (y, p) in enumerate(satirlar):
                dock.tbl_proj_input.setItem(r, 0, QTableWidgetItem(str(y)))
                dock.tbl_proj_input.setItem(r, 1, QTableWidgetItem(str(p)))
        doldur([(1990, "77314"), (2015, "82.102"), (2025, "87571.0")])
        dock.btn_proj_run.click()
        _pump(0.05)
        m1 = html.unescape(re.sub(r"<[^>]+>", "", dock.lbl_proj_result.text()))
        aktar1 = dock.btn_proj_apply.isEnabled()
        doldur([(1990, "77314"), (2015, "82102"), (2025, "87,571")])
        dock.btn_proj_run.click()
        _pump(0.05)
        m2 = html.unescape(re.sub(r"<[^>]+>", "", dock.lbl_proj_result.text()))
        _ok("'87571.0' ve '87,571' anlaşılmadı iletisi verir, doğru yazımı önerir; Aktar kapalı kalır",
            "3. satır '87571.0' anlaşılmadı: 87.571 ya da 87571 yazın." in m1
            and "3. satır '87,571' anlaşılmadı: 87.571 ya da 87571 yazın." in m2
            and not aktar1 and not dock.btn_proj_apply.isEnabled(), f"{m1!r} | {m2!r}")
        doldur([(1990, "77.314"), (2015, "82 102"), (2025, "875710")])
        dock.cmb_proj_method.setCurrentIndex(dock.cmb_proj_method.findData("geometrik"))
        dock.btn_proj_run.click()
        _pump(0.05)
        m3 = html.unescape(re.sub(r"<[^>]+>", "", dock.lbl_proj_result.text()))
        _ok("Türkçe binlik (77.314) ve boşluklu (82 102) yazım okunur; yılda ±%10'u aşan değişim uyarılır",
            "2015-2025 arasında nüfus yılda %26" in m3 and "denetleyin" in m3, m3[:200])
        once = dock.spn_proj_nufus.value()
        ust = dock.spn_proj_nufus.maximum()
        dock._last_projection = {"value": 60000000.0}
        dock._apply_projection_to_target()
        _ok("50 milyonu aşan sonuç hedef nüfusa aktarılmaz, kutunun üst sınırı büyütülmez",
            dock.spn_proj_nufus.value() == once and dock.spn_proj_nufus.maximum() == ust
            and "aktarılmadı" in dock.lbl_proj_result.text())
        _ok("hedef nüfusun varsayılanı yok (öğrenci girer)", once == 0
            and dock.spn_proj_nufus.specialValueText() == "Girilmedi")
    finally:
        rig.close()


def test_kural_kutusu_ayni_sonuc():
    print("Kurallar kutusu açılıp düzenlenmeden hesaplanınca sonuç değişmez")
    QgsProject.instance().clear()
    adlar = [ORTA, "SPOR ALANI", "SU YÜZEYİ", "TİCARET ALANI", PARK, "EĞİTİM ALANI", "GENEL OTOPARK ALANI",
             MIA, "Sanayi", "Tarım Alanı", "KONUT DIŞI KENTSEL ÇALIŞMA ALANI", "TİCARET-KONUT ALANI"]
    lyr = _katman([(_kare(i * 150, 0, 100, 100), [ad]) for i, ad in enumerate(adlar)], "kurallar")
    QgsProject.instance().addMapLayer(lyr)
    rig = _rig()
    try:
        dock = rig.dock
        kapali = _nip_kos(dock, lyr)
        dock.box_rules.setChecked(True)
        dock._load_rules_table_from_layer(preserve_custom=False)
        _pump(0.1)
        acik = _nip_kos(dock, lyr)

        def ozet(s):
            return (s["toplam_istihdam"], s["toplam_gunluk_arac"], s["toplam_gunluk_yaya"], s["dop_ozet"]["dop_orani"],
                    sorted((f["fonksiyon"], f["dop_turu"]) for f in s["fonksiyon_dagilim"]))
        _ok("kutu kapalı ve düzenlemeden açık: istihdam, araç, yaya, DOP ve sınıflar aynı (yaya oranı sütunda)",
            ozet(kapali) == ozet(acik) and dock.tbl_rules.columnCount() == 10,
            f"{ozet(kapali)[:4]} / {ozet(acik)[:4]}")
        # İstihdam ve yolculuk elle (alan elipsoit üzerinde ~10.000 m²): ticaret alan x 0,75 / 30 m²/çalışan,
        # 100 m² başına 15 araç ve 12 yaya; gelişme konut 2,5 araç ve 4 yaya, istihdam yok
        items, s = _hesap(_katman([(_kare(0, 0, 100, 100), ["TİCARET ALANI"]), (_kare(200, 0, 100, 100), [ORTA])]))
        tic, kon = items
        beklenen = (int(tic["alan_m2"] * 0.75 / 30.0), round(tic["alan_m2"] / 100 * 15, 1),
                    round(tic["alan_m2"] / 100 * 12, 1), 0, round(kon["alan_m2"] / 100 * 2.5, 1),
                    round(kon["alan_m2"] / 100 * 4.0, 1))
        gercek = (tic["istihdam"], tic["gunluk_arac"], tic["gunluk_yaya"], kon["istihdam"], kon["gunluk_arac"],
                  kon["gunluk_yaya"])
        _ok("istihdam ve yolculuk elle: ticaret 1 ha ~250 çalışan, 1.500 araç, 1.200 yaya; konut 1 ha 250 araç, 400 "
            "yaya", gercek == beklenen and 249 <= gercek[0] <= 250 and abs(gercek[1] - 1500) < 1
            and abs(gercek[5] - 400) < 1, str(gercek))
    finally:
        rig.close()
        QgsProject.instance().clear()


def test_sinir_kipleri():
    print("Sınır kipleri: poligon parçası korunur, sınırı aşan toplam uyarılır")
    lyr = _katman([(_kare(0, 0, 100, 100), [ORTA])])
    # Sınır: adanın sağ yarısını örter ve üst kenarına 40 m boyunca değer -> kesişim poligon + çizgi
    sinir = QgsGeometry.unaryUnion([_kare(50, 0, 100, 100), _kare(-50, 100, 90, 100)])
    ham = next(lyr.getFeatures()).geometry().intersection(sinir)
    items, s = _hesap(lyr, sinir_geom=sinir, sinir_modu="clip")
    _ok("kırpma: sınırla kesişim poligon + çizgi (GeometryCollection) olsa da 5.000 m²'lik poligon parçası "
        "hesaba girer (eskiden 'sınır dışı' atılırdı)",
        ham.asWkt(0).startswith("GeometryCollection") and len(items) == 1
        and abs(items[0]["alan_m2"] - 5000.0) < 5.0 and s["elenen_ada"]["sinir_disi"] == 0,
        f"{ham.asWkt(0)[:40]}; {len(items)} ada, {items[0]['alan_m2'] if items else 0:.0f} m²")
    iki = _katman([(_kare(0, 0, 100, 100), [ORTA]), (_kare(100, 0, 100, 100), [PARK])])
    sinir2 = _kare(20, 0, 150, 100)  # 15.000 m² < adalar 20.000 m²
    for kip in ("intersect", "centroid"):
        _i, s2 = _hesap(iki, sinir_geom=sinir2, sinir_modu=kip)
        d = s2["dop_ozet"]
        _ok(f"{kip}: adaların toplamı sınırdan büyük -> uyarı, DOP güvenilmez (yasal hüküm yok)",
            any("Adaların toplamı" in u and "plan onama sınırından büyük" in u for u in s2["uyarilar"])
            and d["sinir_asimi"] and "GÜVENİLMEZ" in d["dop_uygunluk"], d["dop_uygunluk"])


def test_sinirsiz_girdiler():
    print("Sınırsız girdiler: göç oranı, hedef 0, eksik kırılganlık göstergesi")
    from pln3113_nip.core import allocation as al
    from pln3113_nip.core import cohort as co
    from pln3113_nip.core import vulnerability as vu
    base = {"year": 2025, "male": [3000.0] * 17, "female": [3000.0] * 17}
    try:
        co.project_cohort(base, {"migration_mode": "oran", "migration_value": 1.0}, 2045)
        ileti = ""
    except co.CohortError as exc:
        ileti = str(exc)
    r = co.project_cohort(base, {"migration_mode": "oran", "migration_value": 0.01}, 2045)
    _ok("göç oranı 1 reddedilir: 'Yıllık net göç hızı oran olmalı (0,01 = %1)'; 0,01 çalışır",
        "Yıllık net göç hızı oran olmalı (0,01 = %1)" in ileti and r["target"]["total"] < 200000, ileti)
    try:
        al.allocate(["a", "b"], [100, 200], 0)
        ileti = ""
    except al.AllocationError as exc:
        ileti = str(exc)
    alg = _alg("pln3113:mahalle_dagitimi")
    mah = QgsVectorLayer("Point?crs=EPSG:5253&field=kod:string&field=nufus:double", "mah", "memory")
    for k, n in (("a", 100.0), ("b", 200.0)):
        f = QgsFeature(mah.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(X0, Y0)))
        f.setAttributes([k, n])
        mah.dataProvider().addFeature(f)
    ctx = QgsProcessingContext()
    ctx.setProject(QgsProject.instance())
    fb = QgsProcessingFeedback()
    _res, ok = alg.run({"GIRDI": mah, "ANAHTAR": "kod", "NUFUS": "nufus", "HEDEF": 0, "YONTEM": 0,
                        "OUTPUT": "TEMPORARY_OUTPUT"}, ctx, fb)
    _ok("hedef 0: 'Hedef toplam nüfus girilmedi' (dağıtım algoritması da çıktı yazmaz)",
        "Hedef toplam nüfus girilmedi" in ileti and not ok, ileti)
    inds = vu.parse_indicators("A | a | pay | alan:a | yuvarla\nB | b | pay | alan:b | yuvarla\n"
                               "C | c | payda | alan:c | yuvarla")
    res = vu.compute_index(inds, {"A": [4, 4, 4], "B": [4, 4, None], "C": [3, 3, None]})
    _ok("eksik gösterge nötr puan alır: 3. bölge K'sı eşit verili bölgelerle aynı (puan 1 ile pay ¼, payda x3 olurdu)",
        abs(res["index"][2] - res["index"][0]) < 1e-9 and res["missing_count"][2] == 2, str(res["index"]))


def test_kirilganlik_krs():
    print("Kırılganlık: EPSG:3857 ile EPSG:5253 aynı puan")
    x0, y0 = 503000.0, 4218000.0  # Tire, TM27
    ozel = ("FD | Dereye uzaklık | pay | uzaklik:dere | <=100:5; <=250:4; <=500:3; <=1000:2; *:1\n"
            "SN | Yoğunluk | pay | yogunluk | <=60:1; <=120:2; <=250:3; <=400:4; *:5")

    def katmanlar(crs):
        tr = None if crs == "EPSG:5253" else QgsCoordinateTransform(
            QgsCoordinateReferenceSystem("EPSG:5253"), QgsCoordinateReferenceSystem(crs), QgsProject.instance())

        def g(geom):
            if tr is not None:
                geom.transform(tr)
            return geom
        bolge = QgsVectorLayer(f"Polygon?crs={crs}&field=mah:string&field=nufus:double", "bolge", "memory")
        for ad, x, n in (("A", 0, 125.0), ("B", 400, 30.0)):
            f = QgsFeature(bolge.fields())
            f.setGeometry(g(_kare(x, 0, 100, 100, x0, y0)))
            f.setAttributes([ad, n])
            bolge.dataProvider().addFeature(f)
        dere = QgsVectorLayer(f"LineString?crs={crs}&field=ad:string", "dere", "memory")
        f = QgsFeature(dere.fields())
        f.setGeometry(g(QgsGeometry.fromPolylineXY([QgsPointXY(x0 - 90, y0 - 500), QgsPointXY(x0 - 90, y0 + 500)])))
        f.setAttributes(["d"])
        dere.dataProvider().addFeature(f)
        return bolge, dere

    sonuc = {}
    for crs in ("EPSG:5253", "EPSG:3857"):
        bolge, dere = katmanlar(crs)
        alg = _alg("pln3113:kirilganlik_endeksi")
        ctx = QgsProcessingContext()
        ctx.setProject(QgsProject.instance())
        res, ok = alg.run({"BOLGE": bolge, "ANAHTAR": "mah", "TEHLIKELER": [], "OZEL": ozel, "NUFUS_ALANI": "nufus",
                           "DERE": dere, "OUTPUT": "TEMPORARY_OUTPUT"}, ctx, QgsProcessingFeedback())
        out = QgsProcessingUtils.mapLayerFromString(res["OUTPUT"], ctx) if ok else None
        sonuc[crs] = {f["mah"]: (f["K_O_FD"], f["K_O_SN"]) for f in out.getFeatures()} if out else None
    _ok("aynı bölgeler: dereye 90 m -> 5, 490 m -> 3; 125 kişi/ha -> 3 her iki KRS'de (3857'de eskiden 114 m -> 4, "
        "78 kişi/ha -> 2)", sonuc["EPSG:5253"] == sonuc["EPSG:3857"] == {"A": (5, 3), "B": (3, 1)}, str(sonuc))


def test_kohort_durgun():
    print("Kohort: 75-79'dan 80+'ya geçiş 5L80/5L75; durağan girdide 80+ korunur")
    from pln3113_nip.core import cohort as co
    d = co.load_defaults()
    w_e, w_k = co.stationary_weights(d["sx_male"]), co.stationary_weights(d["sx_female"])
    base = {"year": 2025, "male": [1000.0 * x for x in w_e], "female": [1000.0 * x for x in w_k]}
    r = co.project_cohort(base, {"asfr": [0.0] * 7}, 2030)
    sapma = [abs(r[c][2030][16] / (1000.0 * w[16]) - 1.0) for c, w in (("male", w_e), ("female", w_k))]
    etkin = (co.etkin_sx(d["sx_male"])[15], co.etkin_sx(d["sx_female"])[15])
    _ok("durağan nüfusta 5 yıl sonra 80+ ±%0,1 içinde; etkin 75-79 yaşama oranı 0,704 / 0,788 (E/K)",
        max(sapma) < 0.001 and abs(etkin[0] - 0.704) < 0.001 and abs(etkin[1] - 0.788) < 0.001,
        f"sapma {max(sapma):.2e}, etkin {etkin[0]:.4f}/{etkin[1]:.4f}")


# ---------------------------------------------------------------------------
# Çıktılar ve kullanım
# ---------------------------------------------------------------------------
def test_ciktilar(tmpdir):
    print("Çıktılar: katman çoğalmaz, Excel sayısal, pano kimlik ve renk, açık-yeşil göstergesi (K2)")
    QgsProject.instance().clear()
    # Ek-2'ye uyan düzenek: 1 ha konut + 0,5 ha park; brüt 1,5 ha x 250 = 375 kişi, ihtiyaç 3.750 < 5.000 m²
    uyan = _katman([(_kare(0, 0, 100, 100), [ORTA]), (_kare(200, 0, 50, 100), [PARK]),
                    (_kare(400, 0, 50, 50), ["PLAN ONAMA SINIRI"])], "uyan")
    eksik = _katman([(_kare(0, 0, 100, 100), [ORTA]), (_kare(200, 0, 10, 100), [PARK])], "eksik")
    for k in (uyan, eksik):
        QgsProject.instance().addMapLayer(k)
    rig = _rig()
    try:
        dock = rig.dock
        dock.spn_proj_nufus.setValue(400)
        ozet = _nip_kos(dock, uyan)
        say1 = len(QgsProject.instance().mapLayers())
        _nip_kos(dock, uyan)
        say2 = len(QgsProject.instance().mapLayers())
        _ok("ikinci koşu katman eklemez: aynı adlı çıktılar yerine geçer", say1 == say2 == 2 + 5, f"{say1} -> {say2}")
        _ok("K2: Ek-2'ye uyan düzenekte açık-yeşil göstergesi %100 YETERLİ (otopark park sayılmaz, eşik %75 değil)",
            dock.bar_yesil.value() == 100 and "YETERLİ" in dock.lbl_yesil_badge.text()
            and "%100" in dock.lbl_yesil_badge.text(), dock.lbl_yesil_badge.text())
        from pln3113_nip.core.nip_dashboard_builder import build_nip_dashboard_html
        pano = build_nip_dashboard_html(ozet, dock._last_nip_items)
        _ok("pano: 'zorunludur', PAİY %75 eşiği ve dayanaksız 'ideal %40-45' / %25 özel tahsis önerisi yok",
            not any(m in pano for m in ("zorunludur", "PAİY", "ideal aralığında", "%25'i geçmeyecek")))
        veri = json.loads(re.search(r"const DATA = (\{.*?\});\nconst IDEAL_DOP", pano, re.S).group(1))
        ozellik = [f["properties"] for f in veri["ada_geojson"]["features"]]
        park = next(p for p in ozellik if p["fonksiyon"] == PARK)
        _ok("pano: her adanın kendi kimliği (fid hep 0 değil), park yeşil (#22c55e, camgöbeği değil)",
            len({p["fid"] for p in ozellik}) == len(ozellik) == 2 and park["color"] == "#22c55e",
            str([(p["fid"], p["color"]) for p in ozellik]))
        rapor = dock.txt_nip_results.toPlainText()
        _ok("rapor: statü nesnesi Türkçe adıyla (ham 'statu' anahtarı yok)",
            "statü (sınır) nesnesi" in rapor and not re.search(r"\bstatu\b", rapor))
        from pln3113_nip.core.nip_calculator import nip_tablolari_yaz
        import openpyxl
        yol = nip_tablolari_yaz(os.path.join(tmpdir, "nip"), ozet, dock._dop_rows(ozet["dop_ozet"]))[0]
        wb = openpyxl.load_workbook(yol)
        dop_hucre = [r[3] for r in wb["DOP ve kamu-özel"].iter_rows(min_row=2, values_only=True)]
        _ok("Excel: beş sayfa; DOP oranları sayı (Türkçe Excel'de '46.24' metni yok)",
            wb.sheetnames == ["DOP ve kamu-özel", "Kent karakteri", "Ek-2", "Fonksiyon dağılımı", "Uyarılar"]
            and all(isinstance(v, (int, float)) for v in dop_hucre), str(dop_hucre[:4]))
        _nip_kos(dock, eksik)
        _ok("açık-yeşil eksik düzenek: 1.000 m² / 2.750 m² ihtiyaç -> %36 EKSİK",
            dock.bar_yesil.value() == 36 and "EKSİK" in dock.lbl_yesil_badge.text(), dock.lbl_yesil_badge.text())
    finally:
        rig.close()
        QgsProject.instance().clear()


def test_fonksiyon_sutunu():
    print("Fonksiyon sütunu: ortak tahmin; değerlerin çoğu tanınmazsa koşu reddedilir")
    QgsProject.instance().clear()
    lyr = _katman([(_kare(0, 0, 100, 100), [1, ORTA, "A-1"]), (_kare(200, 0, 100, 100), [2, PARK, "A-2"])], "sutun",
                  alanlar=("id:integer", "Fonksiyon:string", "ada_no:string"))
    QgsProject.instance().addMapLayer(lyr)
    rig = _rig()
    try:
        dock = rig.dock
        dock.set_page(dock.nip_page_index)
        dock.cmb_nip_layer.setLayer(lyr)
        _pump(0.2)
        secilen = dock.cmb_fonk_field.currentText()
        rig.boxes.shown.clear()
        dock.cmb_fonk_field.setCurrentIndex(dock.cmb_fonk_field.findText("ada_no"))
        dock._last_nip_summary = None
        dock.btn_run_nip.click()
        _pump(0.2)
        ileti = " ".join(t for _k, t in rig.boxes.shown)
        _ok("'Fonksiyon' sütunu kendiliğinden seçilir (eskiden 'id': 0 kişi, DOP %100)", secilen == "Fonksiyon", secilen)
        _ok("yanlış sütun (ada_no): alanın yarısından azı tanınır -> koşu reddedilir, eşleşmeyen değerler listelenir",
            dock._last_nip_summary is None and "tanınmadı" in ileti and "'A-1'" in ileti and "'A-2'" in ileti, ileti[:200])
    finally:
        rig.close()
        QgsProject.instance().clear()


def test_krs_bagimsiz_nufus():
    print("Nüfus KRS'den bağımsız: aynı adalar EPSG:5253 ve EPSG:3857'de aynı nüfus")
    tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:5253"), QgsCoordinateReferenceSystem("EPSG:3857"),
                                QgsProject.instance())
    satirlar = [(_kare(0, 0, 200, 100), [ORTA]), (_kare(300, 0, 100, 100), [PARK])]
    a = _katman(satirlar)
    satirlar_3857 = []
    for g, d in satirlar:
        g2 = QgsGeometry(g)
        g2.transform(tr)
        satirlar_3857.append((g2, d))
    b = _katman(satirlar_3857, crs="EPSG:3857")
    _i, s1 = _hesap(a)
    _i, s2 = _hesap(b)
    _ok("elipsoit alanı: 5253 ve 3857'de nüfus ±%0,5 içinde aynı (3 ha brüt x 121-250)",
        abs(s1["toplam_ust_nufus"] - s2["toplam_ust_nufus"]) <= 0.005 * s1["toplam_ust_nufus"]
        and s1["toplam_ust_nufus"] == 750, f"{s1['toplam_ust_nufus']} / {s2['toplam_ust_nufus']}")


# ---------------------------------------------------------------------------
# Düzeltme turu (b2-r): eski kod, ilçe nüfusu, iç yol payı, kararlar K6-K8, sınıflama
# ---------------------------------------------------------------------------
class _Toplayan(QgsProcessingFeedback):
    def __init__(self):
        super().__init__()
        self.iletiler = []

    def pushInfo(self, info):  # noqa: N802
        self.iletiler.append(str(info))
        super().pushInfo(info)

    def pushWarning(self, warning):  # noqa: N802
        self.iletiler.append(str(warning))
        super().pushWarning(warning)

    def reportError(self, error, fatalError=False):  # noqa: N802,N803
        self.iletiler.append(str(error))
        super().reportError(error, fatalError)


def _izgara_plani(tmpdir, ad, fonksiyonlar):
    """Yol ağından üretilmiş birleşik plan (dört akslı ızgara, 3 x 3 ada, yollar ikinci derece); adalara sırayla
    fonksiyon verilir: [(fonksiyon, ek nitelik ya da None)]. Dönüş: (alan, çizgi, adalar)."""
    from pln3113_nip.maptools.mpyy_road_tool import adalara_fonksiyon_ver
    from pln3113_nip.tests.test_yol_agi_qgis import _izgara
    alan, cizgi, _ = _izgara(tmpdir, ad, 4)
    adalar = sorted((f for f in alan.getFeatures() if not f["mpyy_tur"]), key=lambda f: f.id())
    for f, (fonk, ek) in zip(adalar, fonksiyonlar):
        adalara_fonksiyon_ver(fonk, hedefler=[(alan, [f.id()])], ek_nitelik=ek)
    return alan, cizgi, adalar


def _nip_plan(alan, cizgi=None, hedef=65000):
    from pln3113_nip.core.nip_calculator import NipCalculatorEngine, build_distance_area, ic_yol_orani
    project = QgsProject.instance()
    da, _e, _s = build_distance_area(alan.crs(), project.transformContext(), project.ellipsoid())
    oran = ic_yol_orani(cizgi)[0] if cizgi is not None else None
    return NipCalculatorEngine.calculate(list(alan.getFeatures()), alan.fields(), "fonksiyon", hedef, da,
                                         ic_yol_orani=oran)


def test_eski_kod_ve_ic_yol(tmpdir):
    print("Fonksiyonu değişen adada eski kademe kodu nüfus vermez; yol aksı kutusu boşken iç yol payı planın "
          "Yolorta'sından")
    from pln3113_nip.core.plan_bilancosu import plan_bilancosu
    alan, cizgi, adalar = _izgara_plani(tmpdir, "eski_kod", [(ORTA, None)] * 9)
    # Öğrenci öznitelik tablosunda iki adayı park ve ticarete çevirir; form eski kademe kodunu korur
    i = alan.fields().indexOf("fonksiyon")
    alan.startEditing()
    alan.changeAttributeValue(adalar[-1].id(), i, PARK)
    alan.changeAttributeValue(adalar[-2].id(), i, "TİCARET ALANI")
    alan.commitChanges()
    park, ticaret = alan.getFeature(adalar[-1].id()), alan.getFeature(adalar[-2].id())
    _ok("düzenek: park ve ticaret adalarında eski 'Orta121-250HA' kodu duruyor, tür güncel",
        park["GelismeKonutAlaniYogunluk"] == "Orta121-250HA" and ticaret["GelismeKonutAlaniYogunluk"] == "Orta121-250HA"
        and park["mpyy_tur"] == "AcikYesilAlan" and ticaret["mpyy_tur"] == "KentselCalisma",
        f"{park['GelismeKonutAlaniYogunluk']} {park['mpyy_tur']} / {ticaret['mpyy_tur']}")
    b = plan_bilancosu()
    items, s = _nip_plan(alan, cizgi)
    nufus = {it["fid"]: it["ust_nufus"] for it in items}
    _ok("park ve ticaret adası nüfus almaz (eskiden 624,5'er kişi); NİP & DOP toplamı plan bilançosuyla aynı",
        nufus[park.id()] == 0.0 and nufus[ticaret.id()] == 0.0 and len(b.konut) == 7
        and (s["toplam_alt_nufus"], s["toplam_ust_nufus"]) == (round(b.alt_nufus), round(b.ust_nufus)),
        f"park {nufus[park.id()]}, ticaret {nufus[ticaret.id()]}; NİP {s['toplam_ust_nufus']} / "
        f"bilanço {round(b.ust_nufus)}")
    rig = _rig()
    try:
        dock = rig.dock
        dock.spn_proj_nufus.setValue(65000)
        ozet = _nip_kos(dock, alan, "fonksiyon")  # yol aksı kutusu boş (varsayılan)
        _i0, s_eksik = _nip_plan(alan)  # iç yol payı olmadan (eski varsayılan panel)
        _ok("varsayılan koşu (yol aksı kutusu boş): iç yol payı planın Yolorta'sından, toplam bilançoyla aynı "
            "(payı olmadan 3.863 kişi), iç yol uyarısı yok",
            ozet is not None and (ozet["toplam_alt_nufus"], ozet["toplam_ust_nufus"]) == (round(b.alt_nufus), round(b.ust_nufus))
            and s_eksik["toplam_ust_nufus"] < ozet["toplam_ust_nufus"]
            and not any("iç yol payı brüt yapı alanına katılmadı" in u for u in ozet["uyarilar"]),
            f"panel {ozet and ozet['toplam_ust_nufus']} / bilanço {round(b.ust_nufus)} / payısız "
            f"{s_eksik['toplam_ust_nufus']}")
    finally:
        rig.close()
        from pln3113_nip.core.nip_checks import register_functions
        register_functions()


def test_ilce_nufusu_projeyle(tmpdir):
    print("İlçe projeksiyon nüfusu açılan projeden okunur, yeni projede sıfırlanır; projeksiyon aktarılınca "
          "ilçe nüfusu olur (kırsal iki kez eklenmez)")
    from pln3113_nip.core.ek2_kiyas import ilce_nufusu_elle_mi, ilce_projeksiyon_nufusu, ilce_projeksiyon_nufusu_yaz
    proje = QgsProject.instance()
    proje.clear()
    ilce_projeksiyon_nufusu_yaz(160000)  # önceki oturumda kaydedilmiş değer (elle kaydı yok)
    yol = os.path.join(tmpdir, "ilce_160.qgz")
    proje.write(yol)
    proje.clear()
    rig = _rig()
    try:
        dock = rig.dock
        bas = dock.ilce_projeksiyon_nufusu()
        proje.read(yol)
        _pump(0.2)
        _ok("panel açıkken kaydedilmiş proje açılınca 160.000 okunur (iki sayfadaki kutu ve grup etiketi)",
            bas is None and dock.ilce_projeksiyon_nufusu() == 160000 and dock.spn_ilce_nufus.value() == 160000
            and dock.spn_ek2_ilce_nufus.value() == 160000 and "150.001-500.000" in dock.lbl_ilce_grup.text(),
            f"{bas} -> {dock.ilce_projeksiyon_nufusu()} {dock.lbl_ilce_grup.text()!r}")
        dock.spn_proj_nufus.setValue(65000)
        _pump(0.05)
        _ok("hedef yazılınca kayıtlı değer ezilmez (projede de 160.000)",
            dock.ilce_projeksiyon_nufusu() == 160000 and ilce_projeksiyon_nufusu() == 160000,
            f"{dock.ilce_projeksiyon_nufusu()} / {ilce_projeksiyon_nufusu()}")
        proje.clear()  # Yeni proje
        _pump(0.1)
        _ok("yeni projede eski değer kalmaz: kutular varsayılanı (hedef + kırsal) gösterir, proje temiz kalır",
            dock.ilce_projeksiyon_nufusu() == 65000 and dock.spn_ilce_nufus.value() == 65000
            and ilce_projeksiyon_nufusu() is None and not proje.isDirty(),
            f"{dock.ilce_projeksiyon_nufusu()} / proje {ilce_projeksiyon_nufusu()}")
        dock.spn_kirsal_nufus.setValue(26000)
        dock._last_projection = {"value": 110000.0}
        dock._apply_projection_to_target()
        _pump(0.05)
        _ok("Hedef Nüfusa Aktar: projeksiyon ilçe toplamıdır, ilçe nüfusu 110.000 (kırsal yeniden eklenmez: "
            "136.000 değil), hedef de 110.000",
            dock.ilce_projeksiyon_nufusu() == 110000 and dock.spn_proj_nufus.value() == 110000
            and ilce_projeksiyon_nufusu() == 110000 and ilce_nufusu_elle_mi() is True,
            f"ilçe {dock.ilce_projeksiyon_nufusu()}, hedef {dock.spn_proj_nufus.value()}")
        dock.spn_proj_nufus.setValue(90000)
        _pump(0.05)
        _ok("aktarılan ilçe nüfusu hedef değişince değişmez (varsayılan yalnız hiç girilmemişken)",
            dock.ilce_projeksiyon_nufusu() == 110000, str(dock.ilce_projeksiyon_nufusu()))
    finally:
        rig.close()
        ilce_projeksiyon_nufusu_yaz(0)
        proje.clear()


def test_k6_karma(tmpdir):
    print("K6b: karma alanda nüfus = brüt konut kısmı (alan x %30) x YogunlukDeger; boşsa 0, adlarıyla uyarılır "
          "(NİP & DOP ve bilanço)")
    from pln3113_nip.core.plan_bilancosu import KARMA_UYARISI, plan_bilancosu
    karma = "TİCARET-KONUT ALANI"
    lyr = _katman([(_kare(0, 0, 100, 100), [ORTA, None, "1"]), (_kare(100, 0, 100, 100), [PARK, None, "2"]),
                   (_kare(200, 0, 100, 100), [karma, 300.0, "7"]), (_kare(300, 0, 100, 100), [karma, None, "8"])],
                  "karma", alanlar=("fonk:string", "YogunlukDeger:double", "AdaNo:string"))
    items, s = _hesap(lyr)
    by = {it["ada"]: it for it in items}
    # K6b (eski K6: karma pay almazdı, 300 kişi, toplam 542-800): konut payı %30 = 0,3 ha; konut havuzu 1 + 0,3 = 1,3 ha,
    # pay (park) 1 ha, çarpan 1 + 1/1,3. Konut brüt 1,76923 ha: 214,08-442,31; karma brüt 0,53077 ha x 300 = 159,23;
    # toplam 373,31-601,54 -> 373-602.
    _ok("1 ha karma ada YogunlukDeger 300 ile %30 konut payı ve pay alarak 159,2 kişi; boş karma ada 0; konut 1 ha + park "
        "1 ha; toplam 373-602",
        abs(by["ada 7"]["ust_nufus"] - 159.2) < 0.06 and abs(by["ada 7"]["alt_nufus"] - 159.2) < 0.06
        and by["ada 8"]["ust_nufus"] == 0.0 and (s["toplam_alt_nufus"], s["toplam_ust_nufus"]) == (373, 602),
        f"{by['ada 7']['ust_nufus']} / {by['ada 8']['ust_nufus']} / {s['toplam_alt_nufus']}-{s['toplam_ust_nufus']}")
    uyari = next((u for u in s["uyarilar"] if u.startswith(KARMA_UYARISI)), "")
    _ok("uyarı adayı adıyla söyler: 'Karma alanda YogunlukDeger girilmedi; nüfus 0 sayıldı: ... (ada 8)'",
        "ada 8" in uyari and "ada 7" not in uyari, uyari)
    ek = [(ORTA, None), (karma, {"YogunlukDeger": 300.0}), (karma, None), (PARK, None)]
    alan, cizgi, adalar = _izgara_plani(tmpdir, "karma", ek)
    b = plan_bilancosu()
    _i, s2 = _nip_plan(alan, cizgi)
    b_uyari = next((u for u in b.uyarilar if u.startswith(KARMA_UYARISI)), "")
    n_uyari = next((u for u in s2["uyarilar"] if u.startswith(KARMA_UYARISI)), "")
    karma_b = [k for k in b.konut if k.karma]
    _ok("plan bilançosu da aynı: karma ada brüt konut kısmı x 300 (pay alır, %30 varsayılan), boş karma adası aynı "
        "uyarıda; NİP & DOP toplamı eşit",
        len(karma_b) == 1 and abs(karma_b[0].ust_nufus - karma_b[0].brut_m2 / 10000.0 * 300.0) < 0.5
        and abs(karma_b[0].konut_alani_m2 - 0.3 * karma_b[0].alan_m2) < 0.01
        and karma_b[0].brut_m2 > karma_b[0].konut_alani_m2 and b_uyari and b_uyari == n_uyari
        and (s2["toplam_alt_nufus"], s2["toplam_ust_nufus"]) == (round(b.alt_nufus), round(b.ust_nufus)),
        f"{b_uyari!r} / NİP {s2['toplam_ust_nufus']} bilanço {round(b.ust_nufus)}")


def test_k7_dop():
    print("K7: gar, raylı sistem ve havaray istasyonu, şarj, fuar, tehlikeli atık, hayvan barınağı ve kamu "
          "hizmet alanı tahsis; mezarlık harice")
    from pln3113_nip.core.kullanim_sinifi import dop_turu
    from pln3113_nip.core.tire_constants import get_default_dop_rule, norm_tr
    k7 = ("ANA İSTASYON (GAR)", "RAYLI TOPLU TAŞIMA İSTASYONU", "HAVARAY İSTASYONU", "ELEKTRİKLİ ARAÇ ŞARJ İSTASYONU",
          "FUAR, PANAYIR VE FESTİVAL/GÖSTERİ ALANI", "TEHLİKELİ ATIK TESİSLERİ ALANI (BERTARAF VE DEPOLAMA)",
          "SOKAK HAYVANLARI BARINAĞI ALANI", "KAMU HİZMET ALANI", "HAVAİ HAT İSTASYONU",
          "TOPLUTAŞIM TÜRLERİ ARASI DEĞİŞİM VE AKTARMA ALANI")
    beklenen = {**{ad: OZEL for ad in k7}, "MEZARLIK ALANI": DISI, "BELEDİYE HİZMET ALANI": KAMU,
                "GENEL OTOPARK ALANI": KAMU}
    lyr = _katman([(_kare(i * 30, 0, 20, 20), [ad]) for i, ad in enumerate(beklenen)], "k7")
    items, _s = _hesap(lyr)
    nip = {it["fonk_raw"]: it["dop_turu"] for it in items}
    yanlis = {ad: nip.get(ad) for ad, sinif in beklenen.items()
              if nip.get(ad) != sinif or dop_turu(ad) != sinif or get_default_dop_rule(ad)[2] != sinif}
    _ok("on ad tahsis, mezarlık harice; belediye hizmet alanı ve genel otopark kamu kalır (NİP & DOP ve kurallar "
        "tablosu aynı)", not yanlis, str(yanlis))
    gar, kurum = k7[0], k7[7]
    lyr = _katman([(_kare(0, 0, 30, 100), [ORTA]), (_kare(30, 0, 20, 100), [PARK]),
                   (_kare(50, 0, 20, 100), [gar]), (_kare(70, 0, 20, 100), [kurum])])
    sinir = _kare(0, 0, 100, 100)  # 10.000 m²; adalar 9.000 -> yol 1.000
    _i, s = _hesap(lyr, sinir_geom=sinir)
    eski = {"dop": {norm_tr(ad): {"include": True, "dop_turu": KAMU} for ad in (gar, kurum)}}
    _i, s_eski = _hesap(lyr, sinir_geom=sinir, rules_config=eski)
    _ok("düzenek: DOP = (park 2.000 + yol 1.000) / 10.000 = %30 (gar ve kurum kesinti sayılınca %70)",
        abs(s["dop_ozet"]["dop_orani"] - 30.0) < 0.01 and abs(s_eski["dop_ozet"]["dop_orani"] - 70.0) < 0.01,
        f"%{s['dop_ozet']['dop_orani']} / eski %{s_eski['dop_ozet']['dop_orani']}")


def test_k8_yogunluk():
    print("K8: kademe aralığı dışındaki YogunlukDeger ada adıyla uyarılır; adında kademe olmayan konut sessizce "
          "orta sayılmaz")
    lyr = _katman([(_kare(0, 0, 100, 100), [ORTA, 300.0, "12"]), (_kare(100, 0, 100, 100), ["Konut Alanı", None, "13"]),
                   (_kare(200, 0, 100, 100), ["Konut Alanı", 80.0, "14"]), (_kare(300, 0, 100, 100), ["Konut 2025", None, "15"])],
                  "k8", alanlar=("fonk:string", "YogunlukDeger:double", "AdaNo:string"))
    items, s = _hesap(lyr)
    by = {it["ada"]: it for it in items}
    disinda = next((u for u in s["uyarilar"] if "kademenin Ek-1e aralığının" in u), "")
    _ok("orta kademede YogunlukDeger 300: değer kullanılır (300 kişi/ha), uyarı adayı adıyla söyler",
        by["ada 12"]["ust_snr"] == 300.0 and "121-250 kişi/ha" in disinda and "(ada 12)" in disinda, disinda)
    duzeysiz = [u for u in s["uyarilar"] if "adında yoğunluk kademesi yok" in u]
    _ok("'Konut Alanı': YogunlukDeger yoksa orta (151-300) varsayılır, varsa o (80) kullanılır; ikisi de uyarılır",
        (by["ada 13"]["alt_snr"], by["ada 13"]["ust_snr"]) == (151.0, 300.0) and by["ada 14"]["ust_snr"] == 80.0
        and any("orta kademe (151-300 kişi/ha) varsayıldı" in u and "ada 13" in u for u in duzeysiz)
        and any("YogunlukDeger (80 kişi/ha) kullanıldı" in u and "ada 14" in u for u in duzeysiz), str(duzeysiz))
    _ok("'Konut 2025' seyrek sayılmaz (sayı kademe sınırı değil): orta, uyarıyla",
        (by["ada 15"]["alt_snr"], by["ada 15"]["ust_snr"]) == (151.0, 300.0)
        and any("ada 15" in u for u in duzeysiz), f"{by['ada 15']['alt_snr']}-{by['ada 15']['ust_snr']}")


def test_siniflama_bosluklari():
    print("Sınıflama: tarım ve hayvancılık tesisi tahsis, haberleşme altyapısı Ek-2 teknik altyapı, Ek-2 eşleşmesi "
          "her sayfada türle")
    from pln3113_nip.core.ek2_kiyas import nip_tablosu
    from pln3113_nip.core.ek2_kiyas_qgis import senaryo_olustur
    from pln3113_nip.core.kullanim_sinifi import dop_turu, ek2_kategorisi
    from pln3113_nip.core.plan_bilancosu import Bilanco, ek2_ozeti, yerel_donati_mi
    haberlesme = "ELEKTRONİK HABERLEŞME ALTYAPI ALANI"
    _ok("TARIM VE HAYVANCILIK TESİS ALANI (kentsel çalışma) tahsis, harice değil; haberleşme altyapısı Ek-2 teknik "
        "altyapı ve yerel donatı",
        dop_turu("TARIM VE HAYVANCILIK TESİS ALANI") == OZEL and ek2_kategorisi(haberlesme) == "TEKNIK_ALTYAPI"
        and yerel_donati_mi(haberlesme), dop_turu("TARIM VE HAYVANCILIK TESİS ALANI"))
    # Katalogda olmayan ad, türüyle: NİP & DOP, Ek-2 Kıyas ve plan bilançosu aynı Ek-2 grubunu verir
    lyr = _katman([(_kare(0, 0, 50, 100), ["Gençlik merkezi", "SosyalKulturelAlan"]),
                   (_kare(100, 0, 50, 100), [haberlesme, "TeknikAltyapi"])],
                  "turlu", alanlar=("fonk:string", "mpyy_tur:string"))
    items, s = _hesap(lyr)
    nip = {r["kategori_id"]: r["toplam_m2"] for r in s["ek2_rapor"]}
    senaryo, _u = senaryo_olustur("revizyon", "Revizyon", lyr, "fonk", None, 30000)
    kiyas = {r["kategori"]: r["hucreler"][0]["alan_m2"] for r in nip_tablosu([senaryo]) if r["tur"] == "kategori"}
    b = Bilanco(kullanim={"Gençlik merkezi": [5000.0, 1], haberlesme: [5000.0, 1]},
                turler={"Gençlik merkezi": "SosyalKulturelAlan", haberlesme: "TeknikAltyapi"})
    bilanco = {ad: alan for ad, alan, _i, _f in ek2_ozeti(b, nufus=30000)}
    _ok("'Gençlik merkezi' (SosyalKulturelAlan) üç sayfada sosyal-kültürel: NİP & DOP, Ek-2 Kıyas ve bilanço 5.000 m²",
        abs(nip["SOSYAL_KULTUREL"] - 5000.0) < 2.0 and abs(kiyas["SOSYAL_KULTUREL"] - 5000.0) < 2.0
        and abs(bilanco["SOSYAL VE KÜLTÜREL TESİSLER ALANI"] - 5000.0) < 0.5
        and senaryo.turler.get("Gençlik merkezi") == "SosyalKulturelAlan"
        and abs(nip["TEKNIK_ALTYAPI"] - 5000.0) < 2.0 and abs(kiyas["TEKNIK_ALTYAPI"] - 5000.0) < 2.0,
        f"NİP {round(nip['SOSYAL_KULTUREL'])} Kıyas {round(kiyas['SOSYAL_KULTUREL'])} "
        f"bilanço {bilanco.get('SOSYAL VE KÜLTÜREL TESİSLER ALANI')}")


def test_goc_hizi():
    print("Göç hızı: yılda %3'ü aşan oran uyarılır, sonuçta 'yılda %X' yazılır; 0,2 ve üstü reddedilir")
    from pln3113_nip.core import cohort as co
    base = {"year": 2025, "male": [3000.0] * 17, "female": [3000.0] * 17}
    r1 = co.project_cohort(base, {"migration_mode": "oran", "migration_value": 0.02}, 2045)
    r2 = co.project_cohort(base, {"migration_mode": "oran", "migration_value": 0.035}, 2045)
    try:
        co.project_cohort(base, {"migration_mode": "oran", "migration_value": 0.2}, 2045)
        red = False
    except co.CohortError:
        red = True
    _ok("0,02 uyarısız, 0,035 uyarılır; sonuç 'Net göç: yılda %3,5 (oran 0,035)'; 0,2 reddedilir",
        not any("%3'ü aşan" in w for w in r1["warnings"]) and any("%3'ü aşan" in w for w in r2["warnings"])
        and r2["goc_metni"] == "Net göç: yılda %3,5 (oran 0,035)" and red, r2["goc_metni"])
    alg = _alg("pln3113:kohort_projeksiyonu")
    ctx = QgsProcessingContext()
    ctx.setProject(QgsProject.instance())
    fb = _Toplayan()
    res, ok = alg.run({"BAZ_YIL": 2025, "HEDEF_YIL": 2045, "ERKEK": ",".join(["3000"] * 17),
                       "KADIN": ",".join(["3000"] * 17), "GOC_TURU": 1, "GOC_DEGERI": 0.035,
                       "OUTPUT": "TEMPORARY_OUTPUT", "GOSTERGELER": "TEMPORARY_OUTPUT"}, ctx, fb)
    _ok("kohort aracı: sonuçta ve günlükte 'yılda %3,5', uyarı günlükte",
        ok and res.get("GOC") == "Net göç: yılda %3,5 (oran 0,035)" and any("yılda %3,5" in m for m in fb.iletiler)
        and any("%3'ü aşan" in m for m in fb.iletiler), str(res.get("GOC")))


def test_tahmini_yol_ve_pano():
    print("Sınırsız koşuda tahmini yol harice ayrılanlar dışındaki adalardan; pano metinleri")
    from pln3113_nip.core.nip_dashboard_builder import build_nip_dashboard_html
    lyr = _katman([(_kare(0, 0, 100, 100), [ORTA]), (_kare(200, 0, 100, 100), [PARK]),
                   (_kare(400, 0, 100, 100), ["ORMAN ALANI"])])
    items, s = _hesap(lyr)
    d = s["dop_ozet"]
    # yol = 0,18 x (30.000 - orman 10.000) = 3.600; esas = 33.600 - 10.000 = 23.600; (10.000 + 3.600)/23.600
    _ok("tahmini yol 0,18 x (adalar - harice) = 3.600 m² (eskiden 5.400); DOP %57,63",
        abs(d["hesaplanan_yol_m2"] - 3600.0) < 1.0 and abs(d["dop_esas_alan_m2"] - 23600.0) < 2.0
        and abs(d["dop_orani"] - 57.63) < 0.01, f"{d['hesaplanan_yol_m2']} {d['dop_orani']}")
    h = build_nip_dashboard_html(s, items)
    _ok("pano: brüt yoğunluk Ek-1e tanımıyla (üst nüfus / brüt yapı alanı), 'Tavsiyeleri' ve 'Sit, Koruma' yok",
        "Brüt yoğunluk (üst nüfus / brüt yapı alanı)" in h and "toplam_brut_alani_ha" in h
        and "Tavsiyeleri" not in h and "Akıllı Öneriler" not in h and "Sit, Koruma" not in h
        and "statüler kullanım değildir" in h, "")


def test_alg_hedef_ve_ilce():
    print("NİP aracı: hedef nüfus zorunlu (65.000 varsayılanı yok), ilçe nüfusunun varsayılanı projedeki değer")
    from pln3113_nip.core.ek2_kiyas import ilce_projeksiyon_nufusu_yaz
    proje = QgsProject.instance()
    proje.clear()
    lyr = _katman([(_kare(0, 0, 100, 100), [ORTA]), (_kare(200, 0, 100, 100), [PARK])], "alg")
    proje.addMapLayer(lyr)
    try:
        ilce_projeksiyon_nufusu_yaz(160000)
        alg = _alg("pln3113:tire_nip_nufus_hesapla")
        hedef = alg.parameterDefinition("PROJ_NUFUS")
        ilce = alg.parameterDefinition("ILCE_NUFUS")
        ctx = QgsProcessingContext()
        ctx.setProject(proje)
        temel = {"INPUT": lyr, "FONKSIYON_FIELD": "fonk", "OUTPUT_LAYER": "TEMPORARY_OUTPUT",
                 "OUTPUT_DOP": "TEMPORARY_OUTPUT", "OUTPUT_KIYAS": "TEMPORARY_OUTPUT"}
        fb0 = _Toplayan()
        _r0, ok0 = alg.run(dict(temel), ctx, fb0)
        fb = _Toplayan()
        _r, ok = alg.run(dict(temel, PROJ_NUFUS=65000), ctx, fb)
        _ok("hedef nüfusun varsayılanı yok, girilmezse araç koşmaz; ilçe nüfusunun varsayılanı projedeki 160.000",
            hedef.defaultValue() is None and not ok0 and ilce.defaultValue() == 160000,
            f"hedef {hedef.defaultValue()} ilçe {ilce.defaultValue()} koşu {ok0}")
        _ok("ilçe nüfusu girilmeden koşu: Ek-2 grubu projedeki değerden (150.001-500.000)",
            ok and any("Ek-2 nüfus grubu: 150.001-500.000" in m for m in fb.iletiler),
            " | ".join(m for m in fb.iletiler if "Ek-2 nüfus grubu" in m))
    finally:
        ilce_projeksiyon_nufusu_yaz(0)
        proje.clear()


def run_all(tmpdir):
    test_katalog_siniflari()
    test_k1_mia_dop()
    test_k5_dop_siniflari()
    test_k5_dop_degisimi()
    test_k3_acik_uclu_kademe()
    test_tek_nufus_hesabi(tmpdir)
    test_k4_ek2_grubu()
    test_k4_erisim_grubu(tmpdir)
    test_sinir_kutusu_bos_baslar()
    test_projeksiyon_girdisi()
    test_kural_kutusu_ayni_sonuc()
    test_sinir_kipleri()
    test_sinirsiz_girdiler()
    test_kirilganlik_krs()
    test_kohort_durgun()
    test_ciktilar(tmpdir)
    test_fonksiyon_sutunu()
    test_krs_bagimsiz_nufus()
    test_eski_kod_ve_ic_yol(tmpdir)
    test_platform_sinirda_kesilir(tmpdir)
    test_ilce_nufusu_projeyle(tmpdir)
    test_k6_karma(tmpdir)
    test_k7_dop()
    test_k8_yogunluk()
    test_siniflama_bosluklari()
    test_goc_hizi()
    test_tahmini_yol_ve_pano()
    test_alg_hedef_ve_ilce()
    passed = sum(_RESULTS)
    print("-" * 60)
    print(f"  {passed}/{len(_RESULTS)} passed")
    return passed == len(_RESULTS)


def main():
    app = QgsApplication.instance()
    owns = app is None
    profile = tempfile.TemporaryDirectory(prefix="pln3113_nip-nufus-")
    if owns:
        app = QgsApplication([], True, profile.name, "external")
        app.initQgis()
    tmpdir = tempfile.mkdtemp(prefix="nip-nufus-")
    try:
        return run_all(tmpdir)
    finally:
        QgsProject.instance().clear()
        shutil.rmtree(tmpdir, ignore_errors=True)
        if owns:
            app.exitQgis()
        profile.cleanup()


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
