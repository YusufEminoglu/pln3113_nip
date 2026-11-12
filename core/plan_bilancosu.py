# -*- coding: utf-8 -*-
"""Plan bilançosu: arazi kullanım dağılımı ve konut adalarının brüt yoğunluktan nüfusu.

Mevzuat (MPYY Ek-1e, açıklama 1): brüt nüfus yoğunluğu, nazım imar planında bir hektar "brüt yapı
alanı"na düşen nüfustur. Brüt yapı alanı, imar parsellerinin tamamı ile bunların kendi kullanımları
için gerektirdiği yeşil alanlar, kentsel sosyal ve teknik altyapı alanları ve iç yolların toplamıdır.

Uygulama:
- Konut adasının yoğunluk kademesi (GelismeKonutAlaniYogunluk, MevcutKonutYogunluk) alt ve üst sınırı
  verir. YogunlukDeger girilmişse alt ve üst odur (seyrek kademede alt, çok yüksek kademede üst sınır yoktur).
- Brüt yapı alanı = konut adası + yerel donatı (Ek-2 kategorileri) ve iç yolların (ikinci derece yollar,
  kavşak adaları) konut alanına oranla dağıtılan payı. Bölge katmanı verilirse pay yalnız aynı planlama
  birimi içinde dağıtılır.
- Karşılaştırma için yalnız konut adası alanı üzerinden nüfus da hesaplanır.

Saf kısım (kademe, dagit) QGIS'siz sınanır; plan_bilancosu katmanları okur.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# Kod -> (alt, üst) kişi/ha; None: sınır yok
YOGUNLUK_KADEMELERI = {
    "Seyrek50HAAltinda": (None, 50.0),
    "Dusuk51-120HA": (51.0, 120.0),
    "Orta121-250HA": (121.0, 250.0),
    "Yuksek251-400HA": (251.0, 400.0),
    "CokYuksek401HAUstunde": (401.0, None),
    # Mevcut konut (Ek-1e)
    "Dusuk51-151HA": (51.0, 150.0),
    "Orta151-300HA": (151.0, 300.0),
    "Yuksek301-600HA": (301.0, 600.0),
    "CokYuksek601HAUstunde": (601.0, None),
}
KONUT_TURLERI = {"GelismeKonut": "GelismeKonutAlaniYogunluk", "MevcutKonut": "MevcutKonutYogunluk"}
# Brüt yapı alanına giren yerel donatı: konut alanının "kendi kullanımı için" gerektirdikleri. Kent ölçekli
# kullanımlar (rekreasyon, mesire, millet bahçesi, arıtma ve içme suyu tesisleri) Ek-2'de sayılır ama
# konut adasının brüt alanına girmez.
YEREL_DONATI_DISI = ("REKREASYON", "MESİRE", "MİLLET BAHÇESİ", "ATIKSU", "İÇME SUYU", "YÜKSEK ÖĞRETİM", "FUAR")


def yerel_donati_mi(fonksiyon: str) -> bool:
    from .ek2_kiyas import esle
    from .tire_constants import norm_tr
    if esle(fonksiyon) is None:
        return False
    ad = norm_tr(fonksiyon)
    return not any(norm_tr(k) in ad for k in YEREL_DONATI_DISI)
IC_YOL_SINIFLARI = ("2DereceYol",)


def kademe(kod, deger=None):
    """(alt, üst, uyarı) kişi/ha. YogunlukDeger (> 0) varsa ikisi de odur."""
    try:
        d = float(deger) if deger not in (None, "") else None
    except (TypeError, ValueError):
        d = None
    if d is not None and d > 0:
        return d, d, None
    alt, ust = YOGUNLUK_KADEMELERI.get(str(kod) if kod else "", (None, None))
    if alt is None and ust is None:
        return 0.0, 0.0, "yoğunluk kademesi seçilmemiş; nüfus sayılmadı"
    uyari = None
    if alt is None:  # seyrek: "50 kişi/ha altında"
        alt, uyari = 0.0, "seyrek kademenin alt sınırı yok (alt nüfus 0); YogunlukDeger girilebilir"
    if ust is None:  # çok yüksek: "... üstünde"
        ust, uyari = alt, "çok yüksek kademenin üst sınırı yok; üst nüfus alt sınırla hesaplandı, YogunlukDeger girin"
    return alt, ust, uyari


@dataclass
class KonutAdasi:
    anahtar: object
    fonksiyon: str
    kod: str | None
    deger: float | None
    alan_m2: float
    bolge: object = None
    alt: float = 0.0
    ust: float = 0.0
    uyari: str | None = None
    brut_m2: float = 0.0
    alt_nufus: float = 0.0
    ust_nufus: float = 0.0
    alt_nufus_konut: float = 0.0
    ust_nufus_konut: float = 0.0


@dataclass
class Bilanco:
    konut: list = field(default_factory=list)
    kullanim: dict = field(default_factory=dict)  # fonksiyon -> [alan m², adet]
    yol_m2: float = 0.0
    ic_yol_m2: float = 0.0
    donati_m2: float = 0.0
    plan_m2: float = 0.0
    uyarilar: list = field(default_factory=list)

    @property
    def konut_m2(self):
        return sum(k.alan_m2 for k in self.konut)

    @property
    def brut_m2(self):
        return sum(k.brut_m2 for k in self.konut)

    @property
    def alt_nufus(self):
        return sum(k.alt_nufus for k in self.konut)

    @property
    def ust_nufus(self):
        return sum(k.ust_nufus for k in self.konut)

    @property
    def alt_nufus_konut(self):
        return sum(k.alt_nufus_konut for k in self.konut)

    @property
    def ust_nufus_konut(self):
        return sum(k.ust_nufus_konut for k in self.konut)


def dagit(konutlar: list, pay_m2: dict) -> dict:
    """Brüt yapı alanı: her bölgedeki pay (donatı + iç yol, m²) o bölgedeki konut adalarına alanlarıyla
    orantılı dağıtılır; nüfus = brüt alan (ha) x yoğunluk. ``pay_m2``: bölge -> m² (None: plan geneli).
    Dönüş: konut adası olmayan bölgelerin dağıtılamayan payı (bölge -> m²)."""
    konut_bolge = {}
    for k in konutlar:
        konut_bolge[k.bolge] = konut_bolge.get(k.bolge, 0.0) + k.alan_m2
    sahipsiz = {b: m2 for b, m2 in pay_m2.items() if m2 > 0 and konut_bolge.get(b, 0.0) <= 0}
    for k in konutlar:
        k.alt, k.ust, k.uyari = kademe(k.kod, k.deger)
        toplam = konut_bolge.get(k.bolge, 0.0)
        pay = pay_m2.get(k.bolge, 0.0)
        k.brut_m2 = k.alan_m2 * (1.0 + pay / toplam) if toplam > 0 else k.alan_m2
        k.alt_nufus = k.brut_m2 / 10000.0 * k.alt
        k.ust_nufus = k.brut_m2 / 10000.0 * k.ust
        k.alt_nufus_konut = k.alan_m2 / 10000.0 * k.alt
        k.ust_nufus_konut = k.alan_m2 / 10000.0 * k.ust
    return sahipsiz


# ---------------------------------------------------------------------------
# QGIS: katmanlardan bilanço
# ---------------------------------------------------------------------------
def _olcer(katman, project):
    from qgis.core import QgsDistanceArea
    da = QgsDistanceArea()
    da.setSourceCrs(katman.crs(), project.transformContext())
    da.setEllipsoid(project.ellipsoid() if project.ellipsoid() not in ("", "NONE") else "GRS80")
    return da


def _bolge_bul(bolgeler, g):
    """Nesnenin en çok örtüştüğü planlama birimi (planlama_birimi.birim_bilancosu ile aynı kural): birimlerin
    dışında kalan kısmı en büyük örtüşmeden büyükse birim dışıdır (None). Çizgide uzunluk, poligonda alan."""
    if not bolgeler:
        return None
    from qgis.core import QgsWkbTypes
    cizgi = g.type() == QgsWkbTypes.GeometryType.LineGeometry
    olcu = (lambda x: x.length()) if cizgi else (lambda x: x.area())
    toplam = olcu(g)
    if toplam <= 0:
        p = g.pointOnSurface()
        return next((anahtar for anahtar, bg in bolgeler if bg.contains(p)), None)
    en_iyi, en_cok, kapsanan = None, 0.0, 0.0
    orta = g.interpolate(toplam / 2.0) if cizgi else g.pointOnSurface()
    for anahtar, bg in bolgeler:
        if not bg.boundingBox().intersects(g.boundingBox()) or not bg.intersects(g):
            continue
        ortak = olcu(g.intersection(bg))
        kapsanan += ortak
        # Eşitlik (ör. iki birimin ortak sınırındaki aks): orta noktası birimde kalan alır, sıra keyfi olmaz.
        if ortak > en_cok + 1e-6 or (abs(ortak - en_cok) <= 1e-6 and en_iyi is not None and bg.contains(orta)):
            en_iyi, en_cok = anahtar, ortak
    return en_iyi if en_cok >= toplam - kapsanan - 1e-6 else None


def plan_bilancosu(project=None, bolge_katmani=None, ic_yol_siniflari=IC_YOL_SINIFLARI,
                   donati_dahil: bool = True, yol_dahil: bool = True) -> Bilanco:
    """Projedeki MPYY planından bilanço. Alanlar elipsoit üzerinde (m²)."""
    from qgis.core import QgsCoordinateTransform, QgsFeatureRequest, QgsGeometry, QgsProject

    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    from . import plan_araclari as pa
    from .mpyy_road import _alt
    project = project or QgsProject.instance()
    b = Bilanco()
    katmanlar = pa.ada_katmanlari(project)
    if not katmanlar:
        raise ValueError("Projede MPYY ada katmanı yok: birleşik ya da resmî NİP veritabanını yükleyin.")
    bolgeler = []
    pay = {}
    for katman in katmanlar:
        da = _olcer(katman, project)
        if bolge_katmani is not None:
            don = QgsCoordinateTransform(bolge_katmani.crs(), katman.crs(), project)
            bolgeler = []
            for bf in bolge_katmani.getFeatures():
                if bf.hasGeometry():
                    bg = QgsGeometry(bf.geometry())
                    bg.transform(don)
                    bolgeler.append((bf.id(), bg))
        alanlar = katman.fields()
        okunan = [i for i in range(alanlar.count()) if alanlar.at(i).name() != "Kontrol"]
        from .nip_workspace import MPYY_TYPE_PROPERTY
        katman_turu = katman.customProperty(MPYY_TYPE_PROPERTY)
        for f in katman.getFeatures(QgsFeatureRequest().setSubsetOfAttributes(okunan)):
            if not f.hasGeometry() or not pa._ada_mi(katman, f):
                continue
            g = f.geometry()
            alan = da.measureArea(g)
            fonksiyon = pa.ada_fonksiyonu(katman, f) or "FONKSİYONU SEÇİLMEMİŞ"
            kayit = b.kullanim.setdefault(fonksiyon, [0.0, 0])
            kayit[0] += alan
            kayit[1] += 1
            tur = f.attribute(alanlar.indexOf("mpyy_tur")) if alanlar.indexOf("mpyy_tur") >= 0 else katman_turu
            bolge = _bolge_bul(bolgeler, g)
            kavsak = alanlar.indexOf(pa.KAVSAK_ALANI) >= 0 and not pa._bos(f.attribute(alanlar.indexOf(pa.KAVSAK_ALANI)))
            if tur in KONUT_TURLERI:
                kod_alani = KONUT_TURLERI[tur]
                kod = f.attribute(alanlar.indexOf(kod_alani)) if alanlar.indexOf(kod_alani) >= 0 else None
                deger = f.attribute(alanlar.indexOf("YogunlukDeger")) if alanlar.indexOf("YogunlukDeger") >= 0 else None
                b.konut.append(KonutAdasi((_alt(katman).id(), f.id()), fonksiyon, None if pa._bos(kod) else str(kod),
                                          None if pa._bos(deger) else deger, alan, bolge))
            elif kavsak:
                b.ic_yol_m2 += alan
                if yol_dahil:
                    pay[bolge] = pay.get(bolge, 0.0) + alan
            elif donati_dahil and yerel_donati_mi(fonksiyon):
                b.donati_m2 += alan
                pay[bolge] = pay.get(bolge, 0.0) + alan
    # Yollar: platform alanı, yol sınıflarına aksların uzunluk x genişlik payıyla bölünür.
    yollar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if not eksik:
        diger, yolorta = yollar["DigerYolNesneleri"], yollar["Yolorta"]
        da = _olcer(_alt(diger), project)
        parcalar = [f.geometry() for f in diger.getFeatures(QgsFeatureRequest().setNoAttributes()) if f.hasGeometry()]
        b.yol_m2 = sum(da.measureArea(g) for g in parcalar)
        agirlik = {}
        tipsiz = 0
        yol_bolgeleri = []
        if bolge_katmani is not None:
            don = QgsCoordinateTransform(bolge_katmani.crs(), _alt(yolorta).crs(), project)
            for bf in bolge_katmani.getFeatures():
                if bf.hasGeometry():
                    bg = QgsGeometry(bf.geometry())
                    bg.transform(don)
                    yol_bolgeleri.append((bf.id(), bg))
        # Yalnız genişlik ve tip okunur: bütün sütunlar Kontrol sanal alanını hesaplatır.
        y_alanlar = yolorta.fields()
        istek = QgsFeatureRequest().setSubsetOfAttributes(
            [a for a in ("YolGenisligi", "YolTip", "mpyy_tur") if y_alanlar.indexOf(a) >= 0], y_alanlar)
        for f in yolorta.getFeatures(istek):
            if not f.hasGeometry():
                continue
            try:
                w = float(f["YolGenisligi"] or 0.0)
            except (KeyError, TypeError, ValueError):
                w = 0.0
            if f.fields().indexOf("YolTip") >= 0 and not pa._bos(f["YolTip"]):
                tip = str(f["YolTip"])
            else:
                tip, tipsiz = "2DereceYol", tipsiz + 1
            bolge = _bolge_bul(yol_bolgeleri, f.geometry())
            agirlik.setdefault(bolge, {}).setdefault(tip, 0.0)
            agirlik[bolge][tip] += f.geometry().length() * w
        toplam_agirlik = sum(v for d in agirlik.values() for v in d.values())
        for bolge, tipler in agirlik.items():
            ic = sum(v for t, v in tipler.items() if t in ic_yol_siniflari)
            ic_m2 = b.yol_m2 * ic / toplam_agirlik if toplam_agirlik > 0 else 0.0
            b.ic_yol_m2 += ic_m2
            if yol_dahil:
                pay[bolge] = pay.get(bolge, 0.0) + ic_m2
        b.kullanim.setdefault("YOL (PLATFORM)", [0.0, 0])[0] += b.yol_m2
        if tipsiz:
            b.uyarilar.append(f"{tipsiz} yol aksının tipi boş; ikinci derece (iç yol) sayıldı")
    sahipsiz = dagit(b.konut, pay)
    for bolge, m2 in sahipsiz.items():
        yer = "planlama birimlerinin dışında" if bolge is None else f"{bolge} numaralı planlama biriminde"
        b.uyarilar.append(f"{yer} konut adası yok: {m2 / 10000:.2f} ha donatı ve yol payı hiçbir konuta dağıtılmadı")
    b.plan_m2 = sum(v[0] for v in b.kullanim.values())
    for k in b.konut:
        if k.uyari:
            b.uyarilar.append(f"{k.fonksiyon}: {k.uyari}")
    b.uyarilar = sorted(set(b.uyarilar))
    return b


def ek2_ozeti(b: Bilanco, nufus: int | None = None, eslesmeler=None) -> list:
    """Planın NİP kademesi Ek-2 tablosu (üst nüfusla): [(kategori adı, alan, ihtiyaç, fark)]."""
    from .ek2_kiyas import Senaryo, nip_tablosu
    nufus = int(round(nufus if nufus is not None else b.ust_nufus))
    alanlar = []
    for fonksiyon, (alan, _adet) in b.kullanim.items():
        alanlar.append((fonksiyon, alan))
    s = Senaryo("plan", "Plan", nufus, alanlar)
    out = []
    for r in nip_tablosu([s], eslesmeler):
        if r["tur"] == "toplam" or "hucreler" not in r:
            continue
        h = r["hucreler"][0]
        out.append((r["ad"], h["alan_m2"], h["ihtiyac_m2"], h["fark_m2"]))
    return out


def rapor_yaz(yol: str, b: Bilanco, ek2: list) -> str:
    """Plan açıklama raporu tabloları (Excel; openpyxl yoksa CSV): arazi kullanımı, nüfus, Ek-2."""
    satirlar_kullanim = sorted(b.kullanim.items(), key=lambda t: -t[1][0])
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError:
        import csv
        yol = yol[:-5] + ".csv" if yol.lower().endswith(".xlsx") else (yol if yol.lower().endswith(".csv") else yol + ".csv")
        with open(yol, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Arazi kullanımı", "Alan (ha)", "Pay (%)", "Adet"])
            for ad, (alan, adet) in satirlar_kullanim:
                w.writerow([ad, round(alan / 10000, 3), round(100 * alan / max(1, b.plan_m2), 2), adet])
        return yol
    wb = Workbook()
    kalin = Font(bold=True)
    ws = wb.active
    ws.title = "Arazi kullanımı"
    ws.append(["Arazi kullanımı", "Alan (ha)", "Pay (%)", "Adet"])
    for ad, (alan, adet) in satirlar_kullanim:
        ws.append([ad, round(alan / 10000, 3), round(100 * alan / max(1, b.plan_m2), 2), adet])
    ws.append(["TOPLAM", round(b.plan_m2 / 10000, 3), 100.0, sum(v[1] for v in b.kullanim.values())])
    ws2 = wb.create_sheet("Nüfus")
    ws2.append(["Konut alanı", "Alt yoğunluk (kişi/ha)", "Üst yoğunluk (kişi/ha)", "Konut alanı (ha)",
                "Brüt yapı alanı (ha)", "Alt nüfus", "Üst nüfus", "Alt nüfus (yalnız konut alanı)",
                "Üst nüfus (yalnız konut alanı)", "Not"])
    for k in sorted(b.konut, key=lambda k: (k.fonksiyon, -k.alan_m2)):
        ws2.append([k.fonksiyon, k.alt, k.ust, round(k.alan_m2 / 10000, 3), round(k.brut_m2 / 10000, 3),
                    round(k.alt_nufus), round(k.ust_nufus), round(k.alt_nufus_konut), round(k.ust_nufus_konut),
                    k.uyari or ""])
    ws2.append(["TOPLAM", None, None, round(b.konut_m2 / 10000, 3), round(b.brut_m2 / 10000, 3),
                round(b.alt_nufus), round(b.ust_nufus), round(b.alt_nufus_konut), round(b.ust_nufus_konut), ""])
    ws3 = wb.create_sheet("Ek-2 (NİP)")
    ws3.append(["Kullanım", "Alan (m²)", "İhtiyaç (m²)", "Fark (m²)"])
    for ad, alan, ihtiyac, fark in ek2:
        ws3.append([ad, round(alan), round(ihtiyac), round(fark)])
    for sayfa in (ws, ws2, ws3):
        for c in sayfa[1]:
            c.font = kalin
        sayfa.column_dimensions["A"].width = 52
    if not yol.lower().endswith(".xlsx"):
        yol += ".xlsx"
    wb.save(yol)
    return yol
