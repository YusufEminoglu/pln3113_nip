# -*- coding: utf-8 -*-
"""Plan teslim raporu: öğrencinin teslim edeceği tek dosya (HTML) ve aynı içerik çok sayfalı Excel.

Bölümler (BOLUMLER sırasıyla): künye, plan bilançosu, nüfus ve yoğunluk, DOP hesabı, Ek-2 donatı yeterliliği,
Ek-2 Kıyas, İrdeleme özetleri, plan denetimi bulguları ve varsayımlar.

İki katman:
- Saf derleme (QGIS'siz sınanır, tests/test_teslim_raporu.py): ``*_bolumu`` işlevleri hesaplanmış girdilerden
  (Bilanco, DOP satırları, Ek-2 satırları, senaryolar, irdeleme sonuçları, bulgular) Bolum üretir;
  ``html_metni`` / ``html_yaz`` ve ``excel_yaz`` raporu yazar. Formül yoktur: sayılar eklentinin kendi
  hesaplarından gelir (plan_bilancosu, ek2_ozeti, NİP & DOP motoru, ek2_kiyas.nip_tablosu, irdeleme,
  plan_denetimi).
- QGIS tarafı (``topla``): projeden ve panelin oturumundaki sonuçlardan girdileri toplar, harita küçük
  resmini çizer.

HTML tek başına açılır: satır içi CSS, gömülü PNG harita (base64), dış kaynak yok; tarayıcıda Ctrl+P ile
A4'e basılır (@media print: bölümler sayfa başında, tablo başlıkları her sayfada yinelenir).

Plan denetimi bölümü bir kayıt listesini (DENETIM_KAYNAKLARI) dolaşır: sonradan eklenen bir denetim
``denetim_kaynagi_ekle(ad, islev)`` ile kaydedilir ve rapora kendiliğinden girer. plan_denetimi'nin
bütün bulgu türleri (TURLER, yenileri dahil) özet tablosunda sıfır olsa da listelenir.
"""
from __future__ import annotations

import base64
import datetime
import html
from dataclasses import dataclass, field

from .arayuz import sayi, yuzde

#: (kimlik, başlık): raporun bölümleri, sırasıyla. HTML başlıkları ve Excel sayfa adları bunlardır.
BOLUMLER = (
    ("kunye", "Künye"),
    ("bilanco", "Plan bilançosu"),
    ("nufus", "Nüfus ve yoğunluk"),
    ("dop", "DOP hesabı"),
    ("ek2", "Ek-2 donatı yeterliliği"),
    ("ek2_kiyas", "Ek-2 Kıyas"),
    ("irdeleme", "İrdeleme özetleri"),
    ("denetim", "Plan denetimi bulguları"),
    ("varsayimlar", "Varsayımlar"),
)
BASLIKLAR = dict(BOLUMLER)
HESAPLANMADI = "Hesaplanmadı"
DOP_TAVANI = 45.0  # İmar Kanunu md. 18: DOP en çok %45 (nip_calculator özetindeki yasal_sinir yoksa)
EN_COK_BULGU = 400  # tabloya yazılan en çok bulgu (özet sayıları hepsini sayar)


@dataclass
class Tablo:
    """``ondalik``: sütun başına HTML'de gösterilen ondalık basamak (None: metin). Excel ham sayıyı yazar."""
    baslik: str
    basliklar: list
    satirlar: list
    ondalik: list | None = None
    vurgu_son: bool = False  # son satır toplam satırıdır (kalın)


@dataclass
class Bolum:
    kimlik: str
    baslik: str
    notlar: list = field(default_factory=list)
    tablolar: list = field(default_factory=list)
    uyarilar: list = field(default_factory=list)
    gorseller: list = field(default_factory=list)  # [(başlık, PNG baytları)]
    hesaplandi: bool = True


@dataclass
class TeslimRaporu:
    plan_adi: str
    tarih: str
    bolumler: list = field(default_factory=list)

    def bolum(self, kimlik: str) -> Bolum | None:
        return next((b for b in self.bolumler if b.kimlik == kimlik), None)


def _ha(m2) -> float | None:
    return None if m2 is None else float(m2) / 10000.0


def _bos_bolum(kimlik: str, neden: str) -> Bolum:
    return Bolum(kimlik, BASLIKLAR[kimlik], notlar=[f"{HESAPLANMADI}: {neden}"], hesaplandi=False)


# ---------------------------------------------------------------------------
# Bölümler (saf)
# ---------------------------------------------------------------------------
def kunye_bolumu(plan_adi: str, olcek: int | None, tarih: str, krs: str, onama_m2: float | None,
                 plan_m2: float | None = None, dosya: str = "", harita_png: bytes | None = None) -> Bolum:
    satirlar = [["Plan adı", plan_adi or "-"],
                ["Plan ölçeği", f"1/{int(olcek)}" if olcek else "-"],
                ["Rapor tarihi", tarih],
                ["Koordinat referans sistemi", krs or "-"],
                ["Plan onama sınırı alanı (ha)", sayi(_ha(onama_m2), 2) if onama_m2 else "plan onama sınırı çizilmedi"],
                ["Plan kullanımları toplamı (ha)", sayi(_ha(plan_m2), 2) if plan_m2 is not None else "-"]]
    if dosya:
        satirlar.append(["Plan dosyası", dosya])
    b = Bolum("kunye", BASLIKLAR["kunye"], tablolar=[Tablo("Plan künyesi", ["Bilgi", "Değer"], satirlar)])
    if harita_png:
        b.gorseller.append(("Plan (haritadaki görünür katmanlar, plan kapsamı)", harita_png))
    if not onama_m2:
        b.uyarilar.append("Plan onama sınırı yok: DOP oranı tahminidir, yasal sınırla karşılaştırılmaz.")
    return b


def bilanco_bolumu(b) -> Bolum:
    """``b``: plan_bilancosu.Bilanco. Kullanım alanları, yüzdeleri ve brüt yapı alanının bileşenleri."""
    if b is None:
        return _bos_bolum("bilanco", "projede MPYY ada katmanı yok.")
    toplam = float(b.plan_m2 or 0.0)
    satirlar = []
    for ad, (alan, adet) in sorted(b.kullanim.items(), key=lambda t: -t[1][0]):
        satirlar.append([ad, round(alan), _ha(alan), 100.0 * alan / toplam if toplam else None, adet])
    satirlar.append(["TOPLAM", round(toplam), _ha(toplam), 100.0 if toplam else None,
                     sum(v[1] for v in b.kullanim.values())])
    kullanim = Tablo("Arazi kullanım dağılımı", ["Kullanım", "Alan (m²)", "Alan (ha)", "Pay (%)", "Adet"],
                     satirlar, [None, 0, 2, 2, 0], vurgu_son=True)
    bilesen = Tablo("Brüt yapı alanının bileşenleri", ["Gösterge", "Alan (ha)"], [
        ["Konut alanı (karma alanlarda konut payı kadar)", _ha(b.konut_m2)],
        ["Yerel donatı ve yeşil alan payı", _ha(b.donati_m2)],
        ["İç yol payı (ikinci derece yollar, kavşak adaları)", _ha(b.ic_yol_m2)],
        ["Yol platformu toplamı", _ha(b.yol_m2)],
        ["Brüt yapı alanı (konut + pay)", _ha(b.brut_m2)],
    ], [None, 2])
    return Bolum("bilanco", BASLIKLAR["bilanco"], tablolar=[kullanim, bilesen], uyarilar=list(b.uyarilar))


def _yogunluk(nufus, m2):
    return nufus / (m2 / 10000.0) if m2 else None


def nufus_bolumu(b, onama_m2: float | None = None, birimler: list | None = None, hedef_nufus: int | None = None,
                 ilce_nufusu: int | None = None, projeksiyon: dict | None = None) -> Bolum:
    """Brüt ve net nüfus, yoğunluk; ``birimler`` (planlama_birimi.birim_bilancosu satırları) varsa birim bazında.

    Net yoğunluk: nüfus / konut alanı; brüt yoğunluk: nüfus / brüt yapı alanı (MPYY Ek-1e açıklama 1); plan
    geneli: nüfus / plan onama sınırı alanı."""
    if b is None:
        return _bos_bolum("nufus", "projede MPYY ada katmanı yok.")
    satirlar = [
        ["Nüfus (brüt yapı alanıyla)", b.alt_nufus, b.ust_nufus],
        ["Nüfus (yalnız konut alanıyla)", b.alt_nufus_konut, b.ust_nufus_konut],
        ["Net yoğunluk (kişi/ha, konut alanı)", _yogunluk(b.alt_nufus, b.konut_m2), _yogunluk(b.ust_nufus, b.konut_m2)],
        ["Brüt yoğunluk (kişi/ha, brüt yapı alanı)", _yogunluk(b.alt_nufus, b.brut_m2),
         _yogunluk(b.ust_nufus, b.brut_m2)],
    ]
    if onama_m2:
        satirlar.append(["Plan geneli yoğunluk (kişi/ha, plan onama sınırı)", _yogunluk(b.alt_nufus, onama_m2),
                         _yogunluk(b.ust_nufus, onama_m2)])
    tablolar = [Tablo("Plan geneli", ["Gösterge", "Alt sınır", "Üst sınır"], satirlar, [None, 0, 0])]
    notlar = []
    if hedef_nufus:
        notlar.append(f"Plan hedef nüfusu (NİP & DOP): {sayi(hedef_nufus)} kişi.")
    if ilce_nufusu:
        notlar.append(f"İlçe projeksiyon nüfusu (Ek-2 nüfus grubunu seçer): {sayi(ilce_nufusu)} kişi.")
    if projeksiyon and projeksiyon.get("value") is not None:
        notlar.append(f"Nüfus projeksiyonu ({projeksiyon.get('label') or projeksiyon.get('method') or ''}): "
                      f"{projeksiyon.get('target_year', '')} yılı için {sayi(projeksiyon['value'])} kişi.")
    if birimler:
        rows = []
        for s in birimler:
            ad = s.get("Adi") if s.get("birim_fid") is None else \
                " ".join(str(x) for x in (s.get("BirimNo"), s.get("Adi")) if x) or "(adsız)"
            rows.append([ad, _ha(s.get("alan_m2")), _ha(s.get("konut_m2")), s.get("alt_nufus"), s.get("ust_nufus"),
                         _yogunluk(s.get("ust_nufus") or 0.0, s.get("konut_m2")),
                         _yogunluk(s.get("ust_nufus") or 0.0, s.get("alan_m2"))])
        tablolar.append(Tablo("Planlama birimi bazında", ["Birim", "Birim alanı (ha)", "Konut alanı (ha)", "Alt nüfus",
                                                          "Üst nüfus", "Net yoğunluk (üst, kişi/ha)",
                                                          "Birim yoğunluğu (üst, kişi/ha)"],
                              rows, [None, 2, 2, 0, 0, 0, 0]))
    else:
        notlar.append("Planlama birimi katmanı yok: yoğunluk plan geneli verildi.")
    return Bolum("nufus", BASLIKLAR["nufus"], notlar=notlar, tablolar=tablolar)


def dop_bolumu(dop_satirlari: list | None, dop: dict | None, kaynak: str = "", neden: str = "") -> Bolum:
    """``dop_satirlari``: NİP & DOP tablosunun satırları (parametre, m², ha, oran %, açıklama); ``dop``: motorun
    dop_ozet sözlüğü (dop_orani, yasal_sinir, dop_uygunluk, tahmini)."""
    if not dop_satirlari or not dop:
        return _bos_bolum("dop", neden or "NİP & DOP hesabı yapılamadı.")
    satirlar = [[ad, m2 or None, ha or None, oran, aciklama] for ad, m2, ha, oran, aciklama in dop_satirlari]
    tavan = float(dop.get("yasal_sinir") or DOP_TAVANI)
    oran = float(dop.get("dop_orani") or 0.0)
    if dop.get("tahmini"):
        durum = "plan onama sınırı olmadığından tahmini; yasal sınırla karşılaştırılmadı"
    elif dop.get("sinir_asimi"):
        durum = "adaların toplamı plan onama sınırından büyük: güvenilmez"
    else:
        durum = "tavanın altında" if oran <= tavan else f"tavanı {yuzde(oran - tavan)} aşıyor"
    notlar = [f"DOP oranı (kamu donatısı + yol / DOP esas alanı): {yuzde(oran)}; yasal tavan {yuzde(tavan, 0)} "
              f"(3194 sayılı İmar Kanunu md. 18): {durum}."]
    if dop.get("dop_uygunluk"):
        notlar.append(f"Motorun değerlendirmesi: {dop['dop_uygunluk']}")
    if kaynak:
        notlar.append(kaynak)
    return Bolum("dop", BASLIKLAR["dop"], notlar=notlar, tablolar=[
        Tablo("DOP ve kamu-özel dengesi", ["Gösterge", "Alan (m²)", "Alan (ha)", "Oran (%)", "Açıklama"], satirlar,
              [None, 0, 2, 2, None], vurgu_son=True)])


def ek2_bolumu(ek2_satirlari: list | None, nufus: float | None = None, grup_etiketi: str = "") -> Bolum:
    """``ek2_satirlari``: plan_bilancosu.ek2_ozeti [(kategori, alan, ihtiyaç, fark)] (üst nüfusla)."""
    if not ek2_satirlari:
        return _bos_bolum("ek2", "plan bilançosu hesaplanamadı.")
    satirlar = [[ad, alan, ihtiyac, fark, "yeterli" if fark >= 0 else "açık var"]
                for ad, alan, ihtiyac, fark in ek2_satirlari]
    toplam = [sum(r[i] for r in satirlar) for i in (1, 2, 3)]
    satirlar.append(["TOPLAM", *toplam, ""])
    notlar = []
    if nufus is not None:
        notlar.append(f"İhtiyaç planın üst nüfusuyla ({sayi(nufus)} kişi) hesaplandı.")
    if grup_etiketi:
        notlar.append(f"Ek-2 nüfus grubu: {grup_etiketi}.")
    acik = [r[0] for r in satirlar[:-1] if r[3] < 0]
    if acik:
        notlar.append("Açık olan kategoriler: " + ", ".join(acik) + ".")
    return Bolum("ek2", BASLIKLAR["ek2"], notlar=notlar, tablolar=[
        Tablo("Ek-2 donatı yeterliliği (NİP kademesi)", ["Kategori", "Alan (m²)", "İhtiyaç (m²)", "Fark (m²)", "Durum"],
              satirlar, [None, 0, 0, 0, None], vurgu_son=True)])


def ek2_kiyas_bolumu(senaryolar: list | None, eslesmeler: dict | None = None) -> Bolum:
    """Ek-2 Kıyas sayfasında hesaplanan senaryolar (ek2_kiyas.Senaryo); yoksa "hesaplanmadı"."""
    if not senaryolar:
        return _bos_bolum("ek2_kiyas", "Ek-2 Kıyas sayfasında senaryolar hesaplanmadı (sayfada Hesapla'ya basın, "
                                       "sonra raporu yeniden üretin).")
    from .ek2_kiyas import nip_tablosu
    kunye = Tablo("Senaryolar", ["Senaryo", "Nüfus", "Sınır", "Sınır alanı (ha)"],
                  [[s.ad, s.nufus, s.sinir_adi or "-", _ha(s.sinir_alani_m2)] for s in senaryolar], [None, 0, None, 2])
    basliklar = ["Kategori"]
    for s in senaryolar:
        basliklar += [f"{s.ad}: alan (m²)", f"{s.ad}: ihtiyaç (m²)", f"{s.ad}: fark (m²)"]
    satirlar = []
    for r in nip_tablosu(senaryolar, eslesmeler):
        satir = [r["ad"]]
        for h in r["hucreler"]:
            satir += [h["alan_m2"], h["ihtiyac_m2"], h["fark_m2"]]
        satirlar.append(satir)
    return Bolum("ek2_kiyas", BASLIKLAR["ek2_kiyas"], tablolar=[
        kunye, Tablo("NİP kademesi kıyası", basliklar, satirlar, [None] + [0] * (3 * len(senaryolar)), vurgu_son=True)])


def irdeleme_bolumu(sonuclar: list | None, neden: str = "") -> Bolum:
    """``sonuclar``: irdeleme.IrdelemeSonucu listesi; her irdelemenin özet satırları ve uyarıları."""
    if not sonuclar:
        return _bos_bolum("irdeleme", neden or "irdelemeler çalıştırılmadı.")
    tablolar, uyarilar = [], []
    for s in sonuclar:
        satirlar = [[str(g), d] for g, d in s.ozet]
        satirlar += [["Uyarı", str(u)] for u in s.uyarilar]
        if not satirlar:
            satirlar = [["Sonuç", "özet satırı yok"]]
        tablolar.append(Tablo(s.baslik, ["Gösterge", "Değer"], satirlar, [None, 2]))
        uyarilar += [f"{s.baslik}: {u}" for u in s.uyarilar]
    return Bolum("irdeleme", BASLIKLAR["irdeleme"], tablolar=tablolar, uyarilar=uyarilar,
                 notlar=[f"{len(sonuclar)} irdeleme."])


_SEVIYE_ADI = {"hata": "Hata", "uyari": "Uyarı", "not": "Not"}


def denetim_bolumu(kaynaklar: list, turler: tuple = ()) -> Bolum:
    """``kaynaklar``: [(kaynak adı, bulgu listesi ya da None, hata metni)]; bulgu: plan_denetimi.bulgu sözlüğü
    (seviye, tur, katman, fid, aciklama). ``turler``: sıfır olsa da özet tablosunda listelenecek bulgu türleri."""
    if not kaynaklar:
        return _bos_bolum("denetim", "kayıtlı denetim yok.")
    sayac, satirlar, notlar, gorulen = {}, [], [], set()
    for ad, bulgular, hata in kaynaklar:
        if bulgular is None:
            notlar.append(f"{ad}: çalıştırılamadı ({hata}).")
            continue
        notlar.append(f"{ad}: {len(bulgular)} bulgu.")
        for bl in bulgular:
            anahtar = (bl.get("tur"), bl.get("katman"), bl.get("fid"), bl.get("aciklama"))
            if anahtar in gorulen:  # e-Plan ön denetimi plan denetimini de içerir: aynı bulgu bir kez
                continue
            gorulen.add(anahtar)
            tur = str(bl.get("tur") or "-")
            sayac.setdefault(tur, {"hata": 0, "uyari": 0, "not": 0})
            sayac[tur][bl.get("seviye")] = sayac[tur].get(bl.get("seviye"), 0) + 1
            if len(satirlar) < EN_COK_BULGU:
                satirlar.append([ad, _SEVIYE_ADI.get(bl.get("seviye"), str(bl.get("seviye"))), tur,
                                 str(bl.get("katman") or ""), "" if bl.get("fid") is None else str(bl.get("fid")),
                                 str(bl.get("aciklama") or "")])
    for tur in turler:
        sayac.setdefault(tur, {"hata": 0, "uyari": 0, "not": 0})
    ozet = [[tur, v.get("hata", 0), v.get("uyari", 0), v.get("not", 0)] for tur, v in sayac.items()]
    ozet.sort(key=lambda r: (-r[1], -r[2], -r[3], r[0]))
    toplam = [sum(r[i] for r in ozet) for i in (1, 2, 3)]
    ozet.append(["TOPLAM", *toplam])
    tablolar = [Tablo("Bulgu türleri", ["Tür", "Hata", "Uyarı", "Not"], ozet, [None, 0, 0, 0], vurgu_son=True)]
    if satirlar:
        tablolar.append(Tablo("Bulgular", ["Denetim", "Düzey", "Tür", "Katman", "Nesne", "Açıklama"], satirlar))
    if sum(toplam) > len(satirlar):
        notlar.append(f"Tabloda ilk {len(satirlar)} bulgu var; sayılar hepsini içerir.")
    b = Bolum("denetim", BASLIKLAR["denetim"], notlar=notlar, tablolar=tablolar)
    if toplam[0]:
        b.uyarilar.append(f"{toplam[0]} hata bulgusu var: teslimden önce düzeltin.")
    return b


def varsayimlar_bolumu(satirlar: list) -> Bolum:
    """``satirlar``: [(konu, değer, kaynak / açıklama)]."""
    return Bolum("varsayimlar", BASLIKLAR["varsayimlar"], tablolar=[
        Tablo("Hesapta kullanılan ayarlar ve varsayımlar", ["Konu", "Değer", "Kaynak"],
              [[str(a), str(b), str(c)] for a, b, c in satirlar])])


def rapor_kur(plan_adi: str, bolumler: list, tarih: str | None = None) -> TeslimRaporu:
    """Bölümleri BOLUMLER sırasına koyar; verilmeyen bölüm "hesaplanmadı" olarak eklenir."""
    tarih = tarih or datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    eldeki = {b.kimlik: b for b in bolumler}
    sirali = [eldeki.get(k) or _bos_bolum(k, "bu rapor için girdi verilmedi.") for k, _b in BOLUMLER]
    return TeslimRaporu(plan_adi, tarih, sirali)


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------
_CSS = """
:root{--ink:#1f2933;--muted:#52606d;--line:#d9e2ec;--head:#0b3c5d;--band:#f0f4f8;--bad:#a61b1b;--ok:#1d6b3a}
*{box-sizing:border-box}
body{font-family:"Segoe UI",Arial,sans-serif;color:var(--ink);background:#fff;margin:0;padding:24px 32px;
font-size:10.5pt;line-height:1.45}
header{border-bottom:3px solid var(--head);padding-bottom:10px;margin-bottom:16px}
h1{font-size:19pt;margin:0;color:var(--head)}
.alt{color:var(--muted);margin-top:4px}
nav ol{columns:3;margin:8px 0 18px;padding-left:20px}
nav a{color:var(--head);text-decoration:none}
section{margin:0 0 26px}
h2{font-size:14pt;color:var(--head);border-bottom:1px solid var(--line);padding-bottom:4px;margin:18px 0 8px}
h3{font-size:11pt;margin:12px 0 6px}
table{border-collapse:collapse;width:100%;margin:4px 0 10px;font-size:9.5pt}
th,td{border:1px solid var(--line);padding:3px 6px;vertical-align:top}
th{background:var(--band);text-align:left}
td.s{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
tr.toplam td{font-weight:600;background:var(--band)}
.not{color:var(--muted);margin:4px 0}
.hesaplanmadi{color:var(--muted);font-style:italic}
.uyari{border-left:4px solid var(--bad);background:#fdf2f2;padding:6px 10px;margin:8px 0}
.uyari li{margin:2px 0}
figure{margin:8px 0}
figure img{max-width:100%;border:1px solid var(--line)}
figcaption{color:var(--muted);font-size:9pt}
footer{color:var(--muted);font-size:8.5pt;border-top:1px solid var(--line);margin-top:24px;padding-top:6px}
@media print{
 @page{size:A4;margin:14mm 12mm}
 body{padding:0;font-size:9.5pt}
 nav{display:none}
 section{page-break-before:always;break-before:page}
 section#b-kunye{page-break-before:avoid;break-before:avoid}
 thead{display:table-header-group}
 tr,figure{page-break-inside:avoid;break-inside:avoid}
 a{color:inherit;text-decoration:none}
}
"""


def _hucre(deger, ondalik) -> tuple:
    """(metin, sayı mı)."""
    if deger is None or deger == "":
        return ("-" if deger is None else "", False)
    if isinstance(deger, bool):
        return ("evet" if deger else "hayır", False)
    if isinstance(deger, (int, float)):
        return (sayi(deger, 2 if ondalik is None and isinstance(deger, float) else (ondalik or 0)), True)
    return (str(deger), False)


def _tablo_html(t: Tablo) -> str:
    e = html.escape
    out = [f"<h3>{e(t.baslik)}</h3>", "<table><thead><tr>"]
    out += [f"<th>{e(str(b))}</th>" for b in t.basliklar]
    out.append("</tr></thead><tbody>")
    for i, satir in enumerate(t.satirlar):
        sinif = ' class="toplam"' if t.vurgu_son and i == len(t.satirlar) - 1 else ""
        out.append(f"<tr{sinif}>")
        for j, deger in enumerate(satir):
            ond = t.ondalik[j] if t.ondalik and j < len(t.ondalik) else None
            metin, sayisal = _hucre(deger, ond)
            out.append(f'<td class="s">{e(metin)}</td>' if sayisal else f"<td>{e(metin)}</td>")
        out.append("</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def html_metni(rapor: TeslimRaporu, surum: str = "") -> str:
    e = html.escape
    parcalar = ["<!DOCTYPE html><html lang=\"tr\"><head><meta charset=\"utf-8\">",
                "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
                f"<title>Plan teslim raporu: {e(rapor.plan_adi)}</title><style>{_CSS}</style></head><body>",
                f"<header><h1>Plan teslim raporu: {e(rapor.plan_adi)}</h1>",
                f"<div class=\"alt\">{e(rapor.tarih)} · PLN3113 NİP ve Kentsel Analiz Stüdyosu"
                f"{' v' + e(surum) if surum else ''}</div></header>",
                "<nav><ol>"]
    parcalar += [f"<li><a href=\"#b-{b.kimlik}\">{e(b.baslik)}</a></li>" for b in rapor.bolumler]
    parcalar.append("</ol></nav>")
    for n, b in enumerate(rapor.bolumler, 1):
        parcalar.append(f"<section id=\"b-{b.kimlik}\"><h2>{n}. {e(b.baslik)}</h2>")
        for metin in b.notlar:
            sinif = "hesaplanmadi" if not b.hesaplandi else "not"
            parcalar.append(f"<p class=\"{sinif}\">{e(str(metin))}</p>")
        for baslik, png in b.gorseller:
            veri = base64.b64encode(png).decode("ascii")
            parcalar.append(f"<figure><img alt=\"{e(baslik)}\" src=\"data:image/png;base64,{veri}\">"
                            f"<figcaption>{e(baslik)}</figcaption></figure>")
        for t in b.tablolar:
            parcalar.append(_tablo_html(t))
        if b.uyarilar:
            parcalar.append("<div class=\"uyari\"><b>Uyarılar</b><ul>")
            parcalar += [f"<li>{e(str(u))}</li>" for u in b.uyarilar]
            parcalar.append("</ul></div>")
        parcalar.append("</section>")
    parcalar.append("<footer>Bu rapor eklentinin hesaplarından üretilmiştir; sayılar plan veritabanının rapor "
                    "anındaki durumunu gösterir. Varsayımlar bölümündeki ayarlar değişirse sonuçlar da değişir."
                    "</footer></body></html>")
    return "".join(parcalar)


def html_yaz(yol: str, rapor: TeslimRaporu, surum: str = "") -> str:
    if not yol.lower().endswith((".html", ".htm")):
        yol += ".html"
    with open(yol, "w", encoding="utf-8") as f:
        f.write(html_metni(rapor, surum))
    return yol


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------
def _excel_degeri(deger, ondalik):
    if isinstance(deger, float):
        return round(deger, 2 if ondalik is None else max(ondalik, 0) + 1)
    return deger


def excel_yaz(yol: str, rapor: TeslimRaporu) -> str:
    """Bölüm başına bir sayfa (BOLUMLER başlıklarıyla): notlar, tablolar, uyarılar; harita künye sayfasına
    eklenir (openpyxl görsel desteği varsa). openpyxl yoksa bütün tablolar tek CSV'ye yazılır."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
    except ImportError:
        import csv
        yol = (yol[:-5] if yol.lower().endswith(".xlsx") else yol) + ".csv"
        with open(yol, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            for b in rapor.bolumler:
                w.writerow([b.baslik])
                for m in b.notlar:
                    w.writerow([m])
                for t in b.tablolar:
                    w.writerow([t.baslik])
                    w.writerow(t.basliklar)
                    w.writerows(t.satirlar)
                for u in b.uyarilar:
                    w.writerow(["Uyarı", u])
                w.writerow([])
        return yol
    wb = Workbook()
    kalin, baslik_font = Font(bold=True), Font(bold=True, size=13)
    bant = PatternFill("solid", fgColor="F0F4F8")
    ilk = True
    for b in rapor.bolumler:
        ws = wb.active if ilk else wb.create_sheet()
        ilk = False
        ws.title = b.baslik[:31]
        ws.append([b.baslik])
        ws.cell(ws.max_row, 1).font = baslik_font
        if b.kimlik == "kunye":
            ws.append(["Plan teslim raporu", rapor.plan_adi])
        for m in b.notlar:
            ws.append([str(m)])
        for t in b.tablolar:
            ws.append([])
            ws.append([t.baslik])
            ws.cell(ws.max_row, 1).font = kalin
            ws.append([str(x) for x in t.basliklar])
            for c in ws[ws.max_row]:
                c.font, c.fill = kalin, bant
            for i, satir in enumerate(t.satirlar):
                ws.append([_excel_degeri(v, t.ondalik[j] if t.ondalik and j < len(t.ondalik) else None)
                           for j, v in enumerate(satir)])
                if t.vurgu_son and i == len(t.satirlar) - 1:
                    for c in ws[ws.max_row]:
                        c.font = kalin
        if b.uyarilar:
            ws.append([])
            ws.append(["Uyarılar"])
            ws.cell(ws.max_row, 1).font = kalin
            for u in b.uyarilar:
                ws.append([str(u)])
        ws.column_dimensions["A"].width = 46
        for sutun in "BCDEFG":
            ws.column_dimensions[sutun].width = 18
        if b.gorseller:
            _excel_gorsel(ws, b.gorseller[0][1])
    if not yol.lower().endswith(".xlsx"):
        yol += ".xlsx"
    wb.save(yol)
    return yol


def _excel_gorsel(ws, png: bytes) -> None:
    """Harita küçük resmi künye sayfasının sağına (Pillow yoksa eklenmez; HTML'de her zaman var)."""
    import importlib.util
    import io
    if importlib.util.find_spec("PIL") is None:
        return
    from openpyxl.drawing.image import Image
    try:
        resim = Image(io.BytesIO(png))
    except (OSError, ValueError):  # okunamayan resim: Excel haritasız yazılır (HTML'de var)
        from .gunluk import hata_kaydet
        hata_kaydet("Plan teslim raporu: harita Excel'e eklenemedi")
        return
    oran = 520.0 / max(resim.width, 1)
    resim.width, resim.height = int(resim.width * oran), int(resim.height * oran)
    ws.add_image(resim, "D2")


# ---------------------------------------------------------------------------
# Denetim kaydı (sonradan eklenen denetimler kendiliğinden rapora girer)
# ---------------------------------------------------------------------------
def _plan_denetimi(project):
    from .nip_checks import kontrol_etkin
    from .plan_denetimi import plan_denetimi
    with kontrol_etkin():
        return plan_denetimi(project)


def _eplan_denetimi(project):
    from .eplan_denetim import eplan_on_denetim
    from .nip_checks import kontrol_etkin
    with kontrol_etkin():
        return eplan_on_denetim(project)["bulgular"]


#: [(ad, işlev(project) -> bulgu listesi)]: plan denetimi bölümü bu listeyi dolaşır.
DENETIM_KAYNAKLARI = [("Plan denetimi (yol ağı ve adalar)", _plan_denetimi),
                      ("e-Plan ön denetimi", _eplan_denetimi)]


def denetim_kaynagi_ekle(ad: str, islev) -> None:
    """Yeni bir denetimi rapora kaydeder: ``islev(project)`` plan_denetimi.bulgu sözlüklerinin listesini döndürür.
    Aynı adla yeniden kaydedilirse eskisinin yerine geçer."""
    for i, (mevcut, _f) in enumerate(DENETIM_KAYNAKLARI):
        if mevcut == ad:
            DENETIM_KAYNAKLARI[i] = (ad, islev)
            return
    DENETIM_KAYNAKLARI.append((ad, islev))


def denetimleri_calistir(project) -> list:
    """Kayıtlı her denetimi çalıştırır: [(ad, bulgular ya da None, hata metni)]. Bir denetimin hatası öbürlerini
    durdurmaz; iz günlüğe yazılır, bölümde "çalıştırılamadı" diye geçer."""
    from .gunluk import hata_kaydet
    out = []
    for ad, islev in list(DENETIM_KAYNAKLARI):
        try:
            out.append((ad, list(islev(project) or []), ""))
        except Exception as exc:  # noqa: BLE001 - bir denetimin hatası raporu durdurmaz; iz günlükte
            hata_kaydet(f"Plan teslim raporu: {ad}")
            out.append((ad, None, str(exc) or type(exc).__name__))
    return out


def denetim_turleri() -> tuple:
    """plan_denetimi'nin bütün bulgu türleri (yeni eklenenler dahil, TURLER'den okunur)."""
    from . import plan_denetimi
    return tuple(getattr(plan_denetimi, "TURLER", ()))


# ---------------------------------------------------------------------------
# QGIS: girdileri toplama
# ---------------------------------------------------------------------------
def harita_png(project=None, genislik: int = 1400, yukseklik: int = 900) -> bytes | None:
    """Planın kapsamında (plan onama sınırı, yoksa ada katmanları) görünür katmanların PNG küçük resmi."""
    from qgis.core import (QgsCoordinateTransform, QgsMapRendererCustomPainterJob, QgsMapSettings, QgsProject,
                           QgsRectangle)
    from qgis.PyQt.QtCore import QBuffer, QByteArray, QIODevice, QSize
    from qgis.PyQt.QtGui import QColor, QImage, QPainter

    from . import plan_araclari as pa
    project = project or QgsProject.instance()
    adalar = [getattr(k, "layer", k) for k in pa.ada_katmanlari(project)]
    if not adalar:
        return None
    krs = adalar[0].crs()
    kapsam = QgsRectangle()
    for k in adalar:
        if not k.extent().isEmpty():
            kutu = k.extent() if k.crs() == krs else \
                QgsCoordinateTransform(k.crs(), krs, project).transformBoundingBox(k.extent())
            kapsam.combineExtentWith(kutu)
    if kapsam.isEmpty():
        return None
    kapsam.scale(1.05)
    katmanlar = [k for k in project.layerTreeRoot().checkedLayers() if k is not None and k.isValid()]
    if not katmanlar:
        katmanlar = list(adalar)
    ayar = QgsMapSettings()
    ayar.setLayers(katmanlar)
    ayar.setDestinationCrs(krs)
    ayar.setTransformContext(project.transformContext())
    ayar.setOutputSize(QSize(genislik, yukseklik))
    ayar.setExtent(kapsam)
    ayar.setBackgroundColor(QColor(255, 255, 255))
    resim = QImage(QSize(genislik, yukseklik), QImage.Format.Format_ARGB32_Premultiplied)
    resim.fill(QColor(255, 255, 255))
    boyaci = QPainter(resim)
    is_ = QgsMapRendererCustomPainterJob(ayar, boyaci)
    is_.start()
    is_.waitForFinished()
    boyaci.end()
    bayt = QByteArray()
    tampon = QBuffer(bayt)
    tampon.open(QIODevice.OpenModeFlag.WriteOnly)
    resim.save(tampon, "PNG")
    tampon.close()
    return bytes(bayt)


def plan_dop_ozeti(project=None) -> tuple:
    """NİP & DOP sayfası çalıştırılmadıysa: planın ada katmanından (birleşik şema) motorun DOP özeti, plan
    onama sınırıyla. Dönüş: (dop_ozet sözlüğü ya da None, açıklama)."""
    from qgis.core import QgsProject

    from . import plan_araclari as pa
    from .arayuz import sutun_tahmin
    from .ek2_kiyas_qgis import katman_nip_ozeti
    from .plan_bilancosu import _onama_siniri
    project = project or QgsProject.instance()
    adalar = pa.ada_katmanlari(project)
    if len(adalar) != 1:
        return None, ("resmî şemada ada katmanları ayrı tablolarda: NİP & DOP sayfasında analiz katmanını seçip "
                      "hesaplayın, sonra raporu yeniden üretin.")
    katman = getattr(adalar[0], "layer", adalar[0])
    sutun = sutun_tahmin(katman, ("fonksiyon", "kullanim", "fonk"), tur="metin")
    if not sutun:
        return None, "ada katmanında fonksiyon sütunu bulunamadı."
    sinir = _onama_siniri(project, katman.crs())
    ozet, _uyarilar = katman_nip_ozeti(katman, sutun, sinir, project)
    return ozet.get("dop_ozet"), ("NİP & DOP sayfası bu oturumda çalıştırılmadı: DOP plan veritabanından varsayılan "
                                  "ayarlarla (kırpma kipi, varsayılan kural tablosu) hesaplandı.")


def _kademe_metni() -> str:
    from .plan_bilancosu import YOGUNLUK_KADEMELERI, kademe_adi, kademe_araligi
    return "; ".join(f"{kademe_adi(k)} {kademe_araligi(k)}" for k in YOGUNLUK_KADEMELERI)


def afet_varsayim_satirlari(ayar: dict | None = None) -> list:
    """Afet toplanma ve barınma ölçütleri (konu, değer, kaynak); boş ayarlar İrdeleme varsayılanlarıyla dolar. Hepsi
    mevzuatta sabit olmayan literatür değerleridir."""
    from . import irdeleme as ird
    a = ird._ayarlari_birlestir(ayar)
    onek = ird.AFET_UYARI_ONEKI
    return [
        ("Afet toplanma yürüme eşiği", f"{sayi(float(a['afet_esik_m']))} m",
         f"{onek} (Çınar, Akgün ve Maral 2018, Planlama 28(2); Japonya NILIM 500 m havzası)"),
        ("Afet toplanma alanında kişi başı alan", f"{sayi(float(a['afet_kisi_basi_m2']), 1)} m²/kişi",
         f"{onek} (JICA ve İBB 2002, Vol. 2 s. 10-26, brüt; alternatif 2,0 İstanbul AFAD 2020)"),
        ("Parklar afet toplanma alanı sayılır", "evet" if a["afet_yesil_toplanma"] else "hayır",
         "İrdeleme sayfası ayarı; mezarlık, kent ormanı, pasif yeşil ve afet lojistik merkezi sayılmaz"),
        ("Geçici barınma alanı büyüklük eşiği (park)", f"{sayi(float(a['afet_barinma_esik_ha']), 1)} ha",
         f"{onek} (Japonya MLIT geniş alan tahliye yeri normu; Türk mevzuatı değil)"),
        ("Barınma alanında kişi başı alan", f"{sayi(float(a['afet_barinma_kisi_basi_m2']), 1)} m²/kişi",
         f"{onek} (Sphere Handbook 2018, Shelter std. 2; ortak hizmetler dışarıdaysa 30)"),
        ("Barınma alanına ağ mesafesi sınıf sınırı", f"{sayi(float(a['afet_barinma_mesafe_m']))} m",
         f"{onek} (Japonya NILIM afet üssü havzası benzetmesi; yalnız bilgi)"),
    ]


def kunye_varsayim_satirlari(ayar: dict | None = None) -> list:
    """Ada künyesi katsayıları (konu, değer, kaynak): su, atık, yolculuk uzunluğu ve emisyon."""
    from . import ada_kunyesi as ak
    k = ak.kunye_ayari((ayar or {}).get("kunye_katsayilari"))
    out = []
    for ad, (etiket, birim) in ak.KUNYE_ETIKETLERI.items():
        deger = f"{k[ad]:g}".replace(".", ",") + (f" {birim}" if birim else "")
        out.append((f"Ada künyesi: {etiket.lower()}", deger, f"{ak.UYARI_ONEKI} ({ak.KAYNAKLAR[ad]})"))
    return out


def varsayim_satirlari(bolge_adi: str = "", donati_dahil: bool = True, yol_dahil: bool = True,
                       irdeleme_ayarlari: dict | None = None, dop: dict | None = None, olcek: int | None = None,
                       ilce_nufusu: int | None = None, ek=()) -> list:
    """Raporun varsayımlar tablosu: kullanılan ayarlar ve mevzuat değerleri (konu, değer, kaynak)."""
    from .erisim import MESAFELER
    from .plan_bilancosu import IC_YOL_SINIFLARI, VARSAYILAN_KARMA_KONUT_PAYI
    from .tire_constants import ek2_nufus_grubu_etiketi
    satirlar = [
        ("Karma alanda konut payı (KonutPayi boşsa)", yuzde(VARSAYILAN_KARMA_KONUT_PAYI, 0, oran=True),
         "MPYY md. 21/10"),
        ("Yoğunluk kademeleri (kişi/ha)", _kademe_metni(), "MPYY Ek-1e"),
        ("Brüt yapı alanına yerel donatı payı", "dahil" if donati_dahil else "dahil değil", "Plan bilançosu ayarı"),
        ("Brüt yapı alanına iç yol payı", "dahil" if yol_dahil else "dahil değil",
         "Plan bilançosu ayarı; iç yol sınıfları: " + ", ".join(IC_YOL_SINIFLARI)),
        ("Planlama birimi katmanı", bolge_adi or "yok (plan geneli)", "Plan bilançosu ayarı"),
        ("Plan ölçeği", f"1/{olcek}" if olcek else "-", "Proje ayarı"),
        ("İlçe projeksiyon nüfusu", sayi(ilce_nufusu) if ilce_nufusu else "girilmedi (plan nüfusu kullanıldı)",
         "Ek-2 nüfus grubunu seçer (EK-2 açıklama 1)"),
    ]
    if ilce_nufusu:
        satirlar.append(("Ek-2 nüfus grubu", ek2_nufus_grubu_etiketi(ilce_nufusu), "MPYY Ek-2"))
    satirlar.append(("DOP yasal tavanı", yuzde(float((dop or {}).get("yasal_sinir") or DOP_TAVANI), 0),
                     "3194 sayılı İmar Kanunu md. 18"))
    ayar = irdeleme_ayarlari or {}
    esikler = dict(ayar.get("e2sfca_esik_m") or {})
    for anahtar, (varsayilan, kaynak, oneri) in MESAFELER.items():
        deger = esikler.get(anahtar, varsayilan)
        satirlar.append((f"Yürüme eşiği: {anahtar.replace('_', ' ')}", f"{sayi(deger)} m",
                         ("ÖNERİ, mevzuatta yok. " if oneri else "") + kaynak.split(":")[0]))
    adlar = {"nufus": "İrdeleme nüfus sınırı", "azalma": "E2SFCA mesafe azalması", "yesil_yaricap_m":
             "Kişi başı yeşil yarıçapı (m)", "otoyol_haric": "Yaya ağında otoyol yürünmez", "ag_yaricap_m":
             "Ağ merkeziliği yerel yarıçapı (m)", "izokron_bantlari_m": "İzokron bantları (m)",
             "hizmet_alani_yontemi": "Hizmet alanı yöntemi (0 tampon, 1 içbükey, 2 dışbükey, 3 ızgara)",
             "yoldan_tasma_m": "Ağ ızgarasında yoldan taşma (m)", "guzergah_dolambac_esigi": "OD dolambaç eşiği"}
    for anahtar, ad in adlar.items():
        if anahtar in ayar and ayar[anahtar] is not None:
            deger = ayar[anahtar]
            if isinstance(deger, bool):
                deger = "evet" if deger else "hayır"
            elif isinstance(deger, (tuple, list)):
                deger = ", ".join(sayi(v) for v in deger)
            elif isinstance(deger, float):
                deger = sayi(deger, 2)
            satirlar.append((ad, str(deger), "İrdeleme sayfası ayarı"))
    satirlar.extend(afet_varsayim_satirlari(ayar))
    satirlar.extend(kunye_varsayim_satirlari(ayar))
    try:
        from .plan_denetimi import esikler as denetim_esikleri
        for anahtar, deger in denetim_esikleri().items():
            satirlar.append((f"Plan denetimi eşiği: {anahtar.replace('_', ' ')}", sayi(deger, 2),
                             "Plan denetimi ayarı"))
    except ImportError:  # QGIS'siz ortam: denetim eşikleri yok
        satirlar.append(("Plan denetimi eşikleri", "-", "QGIS'siz ortam"))
    satirlar.extend(ek)
    return satirlar


def topla(project=None, *, bolge_katmani=None, donati_dahil: bool = True, yol_dahil: bool = True,
          nip_ozeti: dict | None = None, ek2_senaryolar=None, ek2_eslesmeler=None, irdeleme_sonuclari=None,
          irdeleme_nedeni: str = "", irdeleme_ayarlari: dict | None = None, projeksiyon: dict | None = None,
          hedef_nufus: int | None = None, harita: bool = True, denetim: bool = True) -> TeslimRaporu:
    """Projedeki plandan ve panelin oturum sonuçlarından raporu kurar.

    ``nip_ozeti``: NİP & DOP sayfasının son özeti (yoksa DOP plan_dop_ozeti ile); ``ek2_senaryolar``: Ek-2 Kıyas
    sayfasında hesaplanan senaryolar; ``irdeleme_sonuclari``: irdeleme sonuçları (yoksa ``irdeleme_nedeni``
    "hesaplanmadı" notu olur). Her bölüm ötekinden bağımsızdır: birinin hatası raporu durdurmaz."""
    import os

    from qgis.core import QgsProject

    from . import plan_araclari as pa
    from .ek2_kiyas import ilce_projeksiyon_nufusu
    from .gunluk import hata_kaydet
    from .plan_bilancosu import _onama_siniri, ek2_ozeti, plan_bilancosu
    from .plan_olcegi import proje_olcegi
    from .tire_constants import ek2_nufus_grubu_etiketi
    project = project or QgsProject.instance()
    adalar = pa.ada_katmanlari(project)
    if not adalar:
        raise ValueError("Projede MPYY ada katmanı yok: birleşik ya da resmî NİP veritabanını yükleyin.")
    katman = getattr(adalar[0], "layer", adalar[0])
    krs = katman.crs()
    kaynak = katman.source().split("|")[0]
    plan_adi = project.baseName() or os.path.splitext(os.path.basename(kaynak))[0] or katman.name()
    olcek = proje_olcegi(project)
    ilce = ilce_projeksiyon_nufusu(project)
    bolumler = []

    onama = _onama_siniri(project, krs)
    onama_m2 = None
    if onama is not None:
        from .plan_bilancosu import _olcer
        onama_m2 = _olcer(katman, project).measureArea(onama)

    b = plan_bilancosu(project, bolge_katmani=bolge_katmani, donati_dahil=donati_dahil, yol_dahil=yol_dahil)
    png = None
    if harita:
        try:
            png = harita_png(project)
        except Exception:  # noqa: BLE001 - harita yalnız süs: rapor onsuz da yazılır; iz günlükte
            hata_kaydet("Plan teslim raporu: harita çizilemedi")
    bolumler.append(kunye_bolumu(plan_adi, olcek, datetime.datetime.now().strftime("%d.%m.%Y %H:%M"),
                                 f"{krs.authid()} {krs.description()}".strip(), onama_m2, b.plan_m2,
                                 kaynak if os.path.exists(kaynak) else "", png))
    bolumler.append(bilanco_bolumu(b))

    birimler = None
    if bolge_katmani is not None:
        from .planlama_birimi import birim_bilancosu
        try:
            birimler = birim_bilancosu(project, birim_katmani=bolge_katmani)
        except Exception:  # noqa: BLE001 - birim tablosu olmadan plan geneli verilir; iz günlükte
            hata_kaydet("Plan teslim raporu: birim bilançosu")
    bolumler.append(nufus_bolumu(b, onama_m2, birimler, hedef_nufus=hedef_nufus, ilce_nufusu=ilce,
                                 projeksiyon=projeksiyon))

    dop, dop_kaynagi = None, ""
    if nip_ozeti and nip_ozeti.get("dop_ozet"):
        dop, dop_kaynagi = nip_ozeti["dop_ozet"], "NİP & DOP sayfasındaki son hesaptan."
    else:
        try:
            dop, dop_kaynagi = plan_dop_ozeti(project)
        except Exception as exc:  # noqa: BLE001 - DOP bölümü "hesaplanmadı" olur; iz günlükte
            hata_kaydet("Plan teslim raporu: DOP")
            dop, dop_kaynagi = None, f"DOP hesaplanamadı ({exc})."
    if dop:
        from ..dock import TireNipDockWidget  # tablo satırları NİP & DOP sayfasıyla aynı yerden
        bolumler.append(dop_bolumu(TireNipDockWidget._dop_rows(dop), dop, dop_kaynagi))
    else:
        bolumler.append(dop_bolumu(None, None, neden=dop_kaynagi))

    grup = ek2_nufus_grubu_etiketi(ilce or b.ust_nufus) if (ilce or b.ust_nufus) else ""
    bolumler.append(ek2_bolumu(ek2_ozeti(b, eslesmeler=ek2_eslesmeler), b.ust_nufus, grup))
    bolumler.append(ek2_kiyas_bolumu(ek2_senaryolar, ek2_eslesmeler))
    bolumler.append(irdeleme_bolumu(irdeleme_sonuclari, irdeleme_nedeni))
    if denetim:
        bolumler.append(denetim_bolumu(denetimleri_calistir(project), denetim_turleri()))
    bolumler.append(varsayimlar_bolumu(varsayim_satirlari(
        bolge_katmani.name() if bolge_katmani is not None else "", donati_dahil, yol_dahil, irdeleme_ayarlari, dop,
        olcek, ilce, ek=[("DOP kaynağı", dop_kaynagi or "-", "")])))
    return rapor_kur(plan_adi, bolumler)


def yaz(taban_yol: str, rapor: TeslimRaporu, surum: str = "") -> tuple:
    """HTML ve Excel'i aynı adla yazar: (html yolu, excel yolu)."""
    import os
    taban = os.path.splitext(taban_yol)[0]
    return html_yaz(taban + ".html", rapor, surum), excel_yaz(taban + ".xlsx", rapor)


__all__ = ["BOLUMLER", "Bolum", "DENETIM_KAYNAKLARI", "HESAPLANMADI", "Tablo", "TeslimRaporu", "bilanco_bolumu",
           "denetim_bolumu", "denetim_kaynagi_ekle", "denetimleri_calistir", "dop_bolumu", "ek2_bolumu",
           "ek2_kiyas_bolumu", "excel_yaz", "harita_png", "html_metni", "html_yaz", "irdeleme_bolumu",
           "kunye_bolumu", "nufus_bolumu", "plan_dop_ozeti", "rapor_kur", "topla", "varsayim_satirlari",
           "varsayimlar_bolumu", "yaz"]
