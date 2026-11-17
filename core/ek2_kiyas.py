# -*- coding: utf-8 -*-
"""Ek-2 kıyas tablosu: fiziki mevcut durum, meri plan ve revizyon planı.

Mekânsal Planlar Yapım Yönetmeliği EK-2 (Değişik: RG 17.05.2017/30069): kişi başı
standartlar (m²/kişi) ve asgari birim alanlar, nüfus grubuna göre. Her senaryo kendi
sınırı (çalışma alanı, meri plan sınırı, plan onama sınırı) ve o sınırdaki nüfusla
hesaplanır; nüfus grubu da o nüfustan seçilir.

İki kademe:
- Ayrıntılı (uygulama imar planı kademesi): Ek-2'nin alt kullanımları (anaokulu,
  ilkokul, park, aile sağlık merkezi ...). Alt türü adından anlaşılamayan alan
  (ör. NİP'teki "EĞİTİM ALANI") kategorinin "alt türü belirtilmemiş" satırına girer;
  asgari denetiminde kategorinin en küçük asgarisi kullanılır.
- NİP kademesi: altı ana kullanım; ihtiyaç = nüfus x kategori standardı.

Bu modül QGIS'ten bağımsızdır: girdi her senaryo için (kullanım adı, alan m²) listesidir.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .kullanim_sinifi import EK2_DISI_SOZCUKLER, ek2_esle
from .tire_constants import (
    MPYY_DONATI_STANDARTLARI,
    ek2_nufus_grubu,
)

KAPASITE = "kapasite"  # asgarisi alan değil kapasite (ünit, yatak) ile tanımlı
BELIRSIZ = "Alt türü belirtilmemiş"

# Ek-2 tablosunun satırları. std: m²/kişi (nüfus gruplarına göre) ya da None (kategori
# toplamına girer); asgari: asgari birim alan (m², aralığın alt sınırı) ya da KAPASITE;
# anahtar: adda arandığında bu alt türü gösteren sözcükler (norm_tr ile, sırayla denenir).
KATEGORILER = (
    ("EGITIM", "EĞİTİM TESİSLERİ ALANI", (
        ("Anaokulu", (0.5, 0.5, 0.6, 0.6), (1500, 1500, 1500, 2000), None, ("ANAOKUL",)),
        ("İlkokul", (2, 2, 2, 2), (5000,) * 4, None, ("ILKOKUL", "ILKOGRETIM")),
        ("Ortaokul", (2, 2, 2, 2), (6000,) * 4, None, ("ORTAOKUL",)),
        ("Yatılı lise", None, (10000,) * 4, None, ("YATILI", "FEN LISESI", "SOSYAL BILIMLER", "GUZEL SANATLAR",
                                                   "SPOR LISESI", "OGRETMEN LISESI")),
        ("Endüstri meslek lisesi, çok programlı lise", None, (10000,) * 4, None,
         ("MESLEK", "ENDUSTRI", "COK PROGRAMLI", "TEKNIK LISE")),
        ("Gündüzlü lise", (2, 2, 2, 2), (6000,) * 4, None, ("LISE", "ORTAOGRETIM")),
        ("Özel eğitim, rehabilitasyon ve rehberlik merkezi", None, (2000,) * 4, None,
         ("REHABILITASYON", "REHBERLIK", "IS UYGULAMA", "OZEL EGITIM VE", "OZEL EGITIM MERKEZ")),
        ("Halk eğitim merkezi, olgunlaşma enstitüsü", None, (3000,) * 4, None, ("HALK EGITIM", "OLGUNLASMA")),
    )),
    ("YESIL_ALAN", "AÇIK VE YEŞİL ALANLAR", (
        ("Çocuk bahçesi", None, None, None, ("COCUK BAHCE", "OYUN ALAN")),
        ("Meydan", None, None, None, ("MEYDAN",)),
        ("Semt spor alanı", None, None, None, ("SPOR",)),
        ("Botanik parkı", None, None, None, ("BOTANIK",)),
        ("Mesire yeri", None, None, None, ("MESIRE",)),
        ("Rekreasyon", None, None, None, ("REKREASYON",)),
        ("Park", None, None, None, ("PARK", "YESIL", "MILLET BAHCE")),
    )),
    ("SAGLIK", "SAĞLIK TESİSLERİ ALANI", (
        ("Aile sağlık merkezi", (1.5, 1.5, 1.5, 1.6), (750,) * 4, None, ("AILE SAGLIG", " ASM ")),
        ("Basamak sağlık tesisleri", None, (3000,) * 4, None, ("BASAMAK", "TOPLUM SAGLIG", "ACIL", "112")),
        ("Ağız ve diş sağlığı merkezi", None, KAPASITE, "ünit × 110 m²", ("AGIZ", "DIS SAGLIG")),
        ("Doğum ve çocuk bakım evi", None, KAPASITE, "yatak × 130 m²", ("DOGUM",)),
        ("İhtisas, eğitim ve araştırma hastanesi", None, None, None, ("IHTISAS", "ARASTIRMA")),
        ("Fizik tedavi ve rehabilitasyon hastanesi", None, None, None, ("FIZIK TEDAVI", "REHABILITASYON")),
        ("Sağlık kampüsü", None, KAPASITE, "yatak × 220 m²", ("KAMPUS",)),
        ("Devlet hastanesi", None, None, None, ("HASTANE",)),
    )),
    ("SOSYAL_KULTUREL", "SOSYAL VE KÜLTÜREL TESİSLER ALANI", (
        ("Sosyal ve kültürel tesis", None, None, None, ("",)),
    )),
    ("IBADET", "İBADET YERİ", (
        ("Büyük ibadet yeri ve külliyesi", None, (10000, 10000, 15000, 15000), None, ("BUYUK", "KULLIYE")),
        ("Orta ibadet yeri", None, (2500,) * 4, None, ("ORTA ",)),
        ("Küçük ibadet yeri", (0.5, 0.5, 0.75, 0.75), (1000,) * 4, None, ("KUCUK", "MESCIT")),
    )),
    ("TEKNIK_ALTYAPI", "TEKNİK ALTYAPI (yol ve otopark hariç)", (
        ("Teknik altyapı alanları", None, None, None, ("",)),
    )),
)

# Ek-2 tablosundaki satır sırası (anahtar sırası eşleşme önceliğidir, tablo sırası bu)
SATIR_SIRASI = {
    "EGITIM": ("Anaokulu", "İlkokul", "Ortaokul", "Gündüzlü lise", "Yatılı lise",
               "Endüstri meslek lisesi, çok programlı lise",
               "Özel eğitim, rehabilitasyon ve rehberlik merkezi", "Halk eğitim merkezi, olgunlaşma enstitüsü"),
    "YESIL_ALAN": ("Çocuk bahçesi", "Park", "Meydan", "Semt spor alanı", "Botanik parkı", "Mesire yeri",
                   "Rekreasyon"),
    "SAGLIK": ("Aile sağlık merkezi", "Basamak sağlık tesisleri", "Ağız ve diş sağlığı merkezi",
               "Doğum ve çocuk bakım evi", "Devlet hastanesi", "İhtisas, eğitim ve araştırma hastanesi",
               "Fizik tedavi ve rehabilitasyon hastanesi", "Sağlık kampüsü"),
    "SOSYAL_KULTUREL": ("Sosyal ve kültürel tesis",),
    "IBADET": ("Küçük ibadet yeri", "Orta ibadet yeri", "Büyük ibadet yeri ve külliyesi"),
    "TEKNIK_ALTYAPI": ("Teknik altyapı alanları",),
}


@dataclass(frozen=True)
class AltKullanim:
    kategori: str
    ad: str
    std: tuple | None
    asgari: tuple | str | None
    not_: str | None = None

    def asgari_m2(self, grup: int):
        if self.asgari is None or self.asgari == KAPASITE:
            return self.asgari
        return self.asgari[grup]


def _alt_kullanimlar():
    out = {}
    for kat, _baslik, satirlar in KATEGORILER:
        for ad, std, asgari, not_, _anahtar in satirlar:
            out[(kat, ad)] = AltKullanim(kat, ad, std, asgari, not_)
    return out


ALT_KULLANIMLAR = _alt_kullanimlar()
KATEGORI_BASLIKLARI = {kat: baslik for kat, baslik, _ in KATEGORILER}


def kategori_en_kucuk_asgari(kategori: str, grup: int):
    """Kategorinin alan ile tanımlı en küçük asgarisi (alt türü belirsiz alanlar için); yoksa None."""
    degerler = [a.asgari_m2(grup) for a in ALT_KULLANIMLAR.values()
                if a.kategori == kategori and isinstance(a.asgari, tuple)]
    return min(degerler) if degerler else None


# Adda geçince Ek-2 donatısı sayılmayan sözcükler (tek sınıflamadan, eski adıyla)
ESLE_DISI = EK2_DISI_SOZCUKLER


def esle(ad: str, tur=None):
    """Kullanım adı -> (kategori, alt kullanım adı) ya da Ek-2 dışıysa None.

    Tek sınıflama (kullanim_sinifi.ek2_esle): NİP & DOP'un Ek-2 tablosu, plan bilançosunun yerel donatısı
    ve erişim aynı sonucu alır. Alt türü adından anlaşılamayan ad (kategori, BELIRSIZ) olur. ``tur``:
    biliniyorsa MPYY türü (mpyy_tur).
    """
    return ek2_esle(ad, tur)


# ---------------------------------------------------------------------------
# Ek-2 nüfus grubu: ilçe projeksiyon nüfusu (karar K4)
# ---------------------------------------------------------------------------
# EK-2 Açıklama 1: nüfus grubu ilçe projeksiyon nüfusuna göre seçilir. Tek girdi NİP & DOP ve Ek-2 Kıyas
# sayfalarında; varsayılanı hedef + kırsal nüfus (yalnız değer hiç girilmemişse). Değer projeyle saklanır,
# plan bilançosu, erişim ve NİP algoritması da okur. İkinci kayıt değerin elle (ya da projeksiyondan
# aktarılarak) girildiğini söyler: elle girilen değer hedef değişince değişmez.
ILCE_NUFUSU_OZELLIGI = ("pln3113", "ilce_projeksiyon_nufusu")
ILCE_ELLE_OZELLIGI = ("pln3113", "ilce_projeksiyon_nufusu_elle")


def ilce_projeksiyon_nufusu(project=None):
    """Projede saklanan ilçe projeksiyon nüfusu (kişi) ya da girilmemişse None. QGIS yoksa None."""
    try:
        from qgis.core import QgsProject
    except ImportError:
        return None
    project = project or QgsProject.instance()
    deger, ok = project.readNumEntry(*ILCE_NUFUSU_OZELLIGI, 0)
    return int(deger) if ok and deger and int(deger) > 0 else None


def ilce_nufusu_elle_mi(project=None):
    """Projedeki ilçe projeksiyon nüfusu elle (ya da projeksiyondan aktarılarak) mı girildi? Kayıt yoksa None
    (bu kayıttan önce saklanmış değer elle girilmiş sayılır)."""
    try:
        from qgis.core import QgsProject
    except ImportError:
        return None
    project = project or QgsProject.instance()
    deger, ok = project.readBoolEntry(*ILCE_ELLE_OZELLIGI, False)
    return bool(deger) if ok else None


def ilce_projeksiyon_nufusu_yaz(nufus, project=None, elle=None) -> None:
    """İlçe projeksiyon nüfusunu projeye yazar (0 ya da boş: girilmedi, iki kayıt da silinir). ``elle``
    verilirse değerin elle girilip girilmediği de yazılır."""
    from qgis.core import QgsProject
    project = project or QgsProject.instance()
    deger = int(nufus or 0)
    if deger > 0:
        project.writeEntry(ILCE_NUFUSU_OZELLIGI[0], ILCE_NUFUSU_OZELLIGI[1], deger)
        if elle is not None:
            project.writeEntry(ILCE_ELLE_OZELLIGI[0], ILCE_ELLE_OZELLIGI[1], bool(elle))
    else:
        project.removeEntry(*ILCE_NUFUSU_OZELLIGI)
        project.removeEntry(*ILCE_ELLE_OZELLIGI)


@dataclass
class Senaryo:
    """Bir senaryonun girdisi: ad, nüfus ve (kullanım adı, alan m²) listesi.

    ``nufus`` ihtiyacı (nüfus x standart) ve kişi başı alanı verir. ``grup_nufusu`` Ek-2 nüfus grubunu
    seçen ilçe projeksiyon nüfusudur (EK-2 Açıklama 1; karar K4: üç senaryo ve NİP & DOP aynı grubu
    kullanır); verilmezse grup senaryonun kendi nüfusundan seçilir. ``turler``: kullanım adı -> MPYY türü
    (mpyy_tur); Ek-2 eşleşmesi NİP & DOP'taki gibi türle yapılır.
    """
    kimlik: str
    ad: str
    nufus: int
    alanlar: list = field(default_factory=list)  # [(kullanım adı, alan m²)]
    sinir_adi: str = ""
    sinir_alani_m2: float | None = None
    grup_nufusu: int | None = None
    turler: dict = field(default_factory=dict)  # kullanım adı -> MPYY türü

    @property
    def grup(self) -> int:
        return ek2_nufus_grubu(self.grup_nufusu if self.grup_nufusu else self.nufus)


def senaryo_dagilimi(senaryo: Senaryo, eslesmeler: dict | None = None) -> dict:
    """(kategori, alt) -> alan listesi (m²). ``eslesmeler``: ad -> (kategori, alt) ya da None
    (Ek-2 dışı) kullanıcı düzeltmeleri; verilmeyen adlar esle() ile."""
    eslesmeler = eslesmeler or {}
    out = {}
    for ad, alan in senaryo.alanlar:
        hedef = eslesmeler[ad] if ad in eslesmeler else esle(ad, senaryo.turler.get(ad))
        if hedef is None or alan <= 0:
            continue
        out.setdefault(tuple(hedef), []).append(float(alan))
    return out


def _hucre(alanlar, nufus, std, asgari):
    toplam = sum(alanlar)
    out = {"alan_m2": toplam, "adet": len(alanlar), "kisi_basi": toplam / nufus if nufus else None,
           "fark_m2": (toplam - nufus * std) if std is not None else None,
           "saglayan": None, "saglamayan": None, "kapasite": asgari == KAPASITE}
    if isinstance(asgari, (int, float)) and alanlar:
        out["saglayan"] = sum(1 for a in alanlar if a >= asgari)
        out["saglamayan"] = len(alanlar) - out["saglayan"]
    elif isinstance(asgari, (int, float)):
        out["saglayan"] = out["saglamayan"] = 0
    return out


def ayrintili_tablo(senaryolar: list, eslesmeler: dict | None = None) -> list:
    """Ayrıntılı (UİP kademesi) satırlar: kategori başlığı, alt kullanımlar, alt türü belirsizler.

    Her satır: {"tur": "kategori"|"alt", "kategori", "ad", "std": [s_i], "asgari": [a_i],
    "not", "hucreler": [her senaryo için _hucre]}; std ve asgari senaryonun grubuna göre."""
    dagilim = [senaryo_dagilimi(s, eslesmeler) for s in senaryolar]
    satirlar = []
    for kat, baslik, _ in KATEGORILER:
        kat_std = MPYY_DONATI_STANDARTLARI[kat]["kademeler"]
        satirlar.append({"tur": "kategori", "kategori": kat, "ad": baslik,
                         "std": [kat_std[s.grup] for s in senaryolar], "asgari": [None] * len(senaryolar)})
        adlar = list(SATIR_SIRASI[kat])
        if any((kat, BELIRSIZ) in d for d in dagilim):
            adlar.append(BELIRSIZ)
        for alt in adlar:
            tanim = ALT_KULLANIMLAR.get((kat, alt))
            std, asgari, hucreler = [], [], []
            for s, d in zip(senaryolar, dagilim):
                if tanim is None:  # alt türü belirsiz: kategorinin en küçük asgarisi
                    s_std, s_asg = None, kategori_en_kucuk_asgari(kat, s.grup)
                else:
                    s_std = tanim.std[s.grup] if tanim.std else None
                    s_asg = tanim.asgari_m2(s.grup)
                std.append(s_std)
                asgari.append(s_asg)
                hucreler.append(_hucre(d.get((kat, alt), []), s.nufus, s_std, s_asg))
            satirlar.append({"tur": "alt", "kategori": kat, "ad": alt, "std": std, "asgari": asgari,
                             "not": tanim.not_ if tanim else "kategorinin en küçük asgarisi",
                             "hucreler": hucreler})
    return satirlar


def nip_tablosu(senaryolar: list, eslesmeler: dict | None = None) -> list:
    """NİP kademesi: altı ana kullanım ve toplam. Hücre: alan, kişi başı, ihtiyaç, fark,
    asgariyi sağlayan / sağlamayan (her alanın kendi alt türünün asgarisiyle; alt türü
    belirsizde kategorinin en küçüğüyle; kapasiteye bağlılar sayılmaz)."""
    dagilim = [senaryo_dagilimi(s, eslesmeler) for s in senaryolar]
    satirlar = []
    toplamlar = [{"alan_m2": 0.0, "ihtiyac_m2": 0.0} for _ in senaryolar]
    for kat, baslik, _ in KATEGORILER:
        kat_std = MPYY_DONATI_STANDARTLARI[kat]["kademeler"]
        hucreler = []
        for i, (s, d) in enumerate(zip(senaryolar, dagilim)):
            std = kat_std[s.grup]
            alan = 0.0
            saglayan = saglamayan = 0
            denetlenen = False
            for (k, alt), alanlar in d.items():
                if k != kat:
                    continue
                alan += sum(alanlar)
                tanim = ALT_KULLANIMLAR.get((k, alt))
                asg = tanim.asgari_m2(s.grup) if tanim else kategori_en_kucuk_asgari(k, s.grup)
                if isinstance(asg, (int, float)):
                    denetlenen = True
                    saglayan += sum(1 for a in alanlar if a >= asg)
                    saglamayan += sum(1 for a in alanlar if a < asg)
            ihtiyac = s.nufus * std
            toplamlar[i]["alan_m2"] += alan
            toplamlar[i]["ihtiyac_m2"] += ihtiyac
            asgari_var = kategori_en_kucuk_asgari(kat, s.grup) is not None
            hucreler.append({"alan_m2": alan, "kisi_basi": alan / s.nufus if s.nufus else None,
                             "ihtiyac_m2": ihtiyac, "fark_m2": alan - ihtiyac, "std": std,
                             "saglayan": saglayan if (denetlenen or asgari_var) else None,
                             "saglamayan": saglamayan if (denetlenen or asgari_var) else None})
        satirlar.append({"tur": "kategori", "kategori": kat, "ad": baslik,
                         "std": [h["std"] for h in hucreler],
                         "asgari": [kategori_en_kucuk_asgari(kat, s.grup) for s in senaryolar],
                         "hucreler": hucreler})
    satirlar.append({"tur": "toplam", "kategori": None, "ad": "Toplam sosyal ve teknik altyapı",
                     "std": [None] * len(senaryolar), "asgari": [None] * len(senaryolar),
                     "hucreler": [{"alan_m2": t["alan_m2"],
                                   "kisi_basi": t["alan_m2"] / s.nufus if s.nufus else None,
                                   "ihtiyac_m2": t["ihtiyac_m2"], "fark_m2": t["alan_m2"] - t["ihtiyac_m2"],
                                   "saglayan": None, "saglamayan": None}
                                  for s, t in zip(senaryolar, toplamlar)]})
    return satirlar


def tr_baslik(metin: str) -> str:
    """Türkçe büyük harf düzeltmeli başlık: "EĞİTİM TESİSLERİ ALANI" -> "Eğitim Tesisleri Alanı".
    str.title() Türkçede İ ve I harflerini bozar ("Eği̇ti̇m")."""
    def kucuk(s):
        return s.replace("I", "ı").replace("İ", "i").lower()

    def buyuk(c):
        return {"i": "İ", "ı": "I"}.get(c, c.upper())
    return " ".join(buyuk(k[0]) + kucuk(k[1:]) if k else k for k in metin.split(" "))


def eslesme_secenekleri() -> list:
    """Eşleşme düzenleyicisi için seçenekler: [(etiket, (kategori, alt) ya da None)]."""
    out = [("Ek-2 dışı (sayılmaz)", None)]
    for kat, baslik, _ in KATEGORILER:
        for alt in SATIR_SIRASI[kat] + (BELIRSIZ,):
            if alt == BELIRSIZ and len(SATIR_SIRASI[kat]) == 1:
                continue
            out.append((f"{tr_baslik(baslik.split(' (')[0])} / {alt}", (kat, alt)))
    return out


# ---------------------------------------------------------------------------
# Elle eşleşmeler: dışa / içe aktarma (CSV, ; ayraçlı; Excel'de açılır)
# ---------------------------------------------------------------------------
EK2_DISI = "EK2_DISI"


def eslesme_csv_yaz(yol: str, eslesmeler: dict) -> str:
    """Elle eşleşmeleri CSV'ye yazar: kullanım;kategori;alt kullanım (Ek-2 dışı: kategori EK2_DISI)."""
    import csv
    if not yol.lower().endswith(".csv"):
        yol += ".csv"
    with open(yol, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["kullanim", "kategori", "alt_kullanim"])
        for ad in sorted(eslesmeler):
            hedef = eslesmeler[ad]
            w.writerow([ad, hedef[0], hedef[1]] if hedef else [ad, EK2_DISI, ""])
    return yol


def eslesme_csv_oku(yol: str) -> dict:
    """CSV'deki eşleşmeler: {kullanım: (kategori, alt) ya da None}. Bilinmeyen satır ValueError verir."""
    import csv
    gecerli = {h for _e, h in eslesme_secenekleri() if h}
    out = {}
    with open(yol, newline="", encoding="utf-8-sig") as f:
        for i, satir in enumerate(csv.DictReader(f, delimiter=";"), start=2):
            ad = (satir.get("kullanim") or "").strip()
            if not ad:
                continue
            kat = (satir.get("kategori") or "").strip()
            alt = (satir.get("alt_kullanim") or "").strip()
            if kat == EK2_DISI:
                out[ad] = None
                continue
            if (kat, alt) not in gecerli:
                raise ValueError(f"{i}. satır: '{kat} / {alt}' bir Ek-2 satırı değil.")
            out[ad] = (kat, alt)
    return out
