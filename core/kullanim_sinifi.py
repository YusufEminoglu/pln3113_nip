# -*- coding: utf-8 -*-
"""Tek kullanım sınıflaması: DOP sınıfı, Ek-2 donatı grubu ve konut yoğunluk kademesi (QGIS'siz).

NİP & DOP, Ek-2, Ek-2 Kıyas, plan bilançosu ve erişim sayfaları bir kullanımın sınıfını yalnız buradan
alır; aynı ad her sayfada aynı sınıfı alır.

Sınıf MPYY türüne (mpyy_tur) göre verilir. Tür bilinmiyorsa ad Ek-1e kataloğunda (199 ad, MPYY 1.1.7)
aranır ve kataloğun türü kullanılır; katalogda olmayan ad (TUCBS sınıfı, öğrencinin serbest metni) için
addaki anahtar sözcüklere bakılır. Statü türleri (sınır, koruma, müdahale ...) arazi kullanımı değildir:
DOP'a, Ek-2'ye ve nüfusa girmez (bkz. statu.py).

DOP (3194 sayılı Kanun md. 18): kamu kesintisi yalnız umumi hizmet alanlarıdır. Karar K1 (16 Kasım
2026): merkezi iş alanı (MİA), lojistik, toplu işyerleri, yükseköğretim ve terminal (otogar) kamu
kesintisi değildir, düzenleme sahasında tahsis (kesinti dışı) sayılır; kumsal-plaj parsele dağıtılamaz,
harice ayrılır. Karar K5 (17 Kasım 2026): günübirlik tesis, endüstriyel gelişme bölgesi, tuzla,
rafineri-petrokimya, türbin, doğalgaz ve regülatör alanları da tahsistir; makilik-fundalık ve arazi
kullanımı devam ettirilerek korunacak alanlar (doğal ve ekolojik yapısı korunacak alan, ekolojik öneme
sahip alan) kumsal-plaj gibi harice ayrılır, DOP esas alanına girmez. Karar K7 (17 Kasım 2026, master
kararı): yalnız md. 18'deki umumi hizmetler kesintidir; gar, raylı sistem ve havaray istasyonu, şarj
istasyonu, fuar, tehlikeli atık tesisi, sokak hayvanları barınağı ve kamu hizmet alanı (resmî kurum) da
tahsistir; mezarlık harice kalır. Ad içindeki başka bir sözcüğün sınıf vermesi (TIR, KAMYON, MAKİNE
PARKI'ndaki PARK, İÇME SUYU TESİSLERİ'ndeki DEPOLAMA) önlenir; türü kentsel çalışma olan addaki TARIM
sözcüğü (tarım ve hayvancılık tesisi) tarım arazisi sayılmaz.

Konut kademesi: MPYY Ek-1e brüt yoğunluk kademeleri (plan_bilancosu.YOGUNLUK_KADEMELERI kodları). Nüfus
plan_bilancosu.kademe() ve dagit() ile hesaplanır; burada yalnız kademe bulunur.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .plan_bilancosu import KONUT_TURLERI, YOGUNLUK_KADEMELERI
from .statu import _katalog_turleri, statu_mu, statu_turu_mu
from .tire_constants import (
    DOP_DISI_ANAHTARLAR,
    EK2_OZEL_SAYILAN_GRUPLAR,
    MPYY_DONATI_STANDARTLARI,
    OZEL_TAHSIS_ANAHTARLAR,
    get_tucbs_info,
    norm_tr,
)

KAMU = "DOP İÇİ - KAMU (KESİNTİ)"
OZEL = "DOP İÇİ - ÖZEL (TAHSİS)"
DISI = "DOP DIŞI (HARİÇ)"
YOL_PLATFORMU = "DigerYolNesneleri"


def _metin(ad) -> str:
    """Sözcük araması için: Türkçe harfleri katlanmış, noktalamasız, başı sonu boşluklu büyük harf."""
    return " " + re.sub(r"[^A-Z0-9]+", " ", norm_tr(str(ad or ""))).strip() + " "


def tur_bul(ad, tur=None):
    """Kullanımın MPYY türü: verilmişse o; değilse Ek-1e kataloğundan (adla); bulunamazsa None."""
    if tur not in (None, "") and str(tur).strip() and str(tur) != "NULL":
        return str(tur).strip()
    if not ad:
        return None
    return _katalog_turleri().get(norm_tr(str(ad)))


def katalog_adi_mi(ad) -> bool:
    return bool(ad) and norm_tr(str(ad)) in _katalog_turleri()


# ---------------------------------------------------------------------------
# DOP
# ---------------------------------------------------------------------------
# Addaki sözcüklere göre sırayla denenir; eski anahtar sözcük kurallarından (TUCBS sözlüğü, DOP dışı ve
# özel tahsis sözcükleri) önce gelir. (sözcükler, sınıf, geçerse kuralı uygulatmayan sözcükler)
_DOP_ONCELIKLI = (
    # K1: kumsal-plaj düzenleme sahasına girmez
    ((" PLAJ ", " KUMSAL ", "KUMSAL PLAJ"), DISI, ()),
    # K1: umumi hizmet listesinde olmayan kullanımlar kesinti değil tahsistir (afet lojistik merkezi
    # afet hizmet alanıdır, kamu kesintisi kalır)
    ((" MERKEZI IS ALANI", " MIA ", " LOJISTIK", " TOPLU ISYER", "YUKSEK OGRETIM", "YUKSEKOGRETIM",
      " UNIVERSITE", " TERMINAL", " OTOGAR"), OZEL, (" AFET",)),
    # Sözcük çakışmaları: makine parkı park, enerji üretimi teknik altyapı değildir
    ((" TIR KAMYON", " MAKINE PARKI", " KAMYON PARKI", " TIR PARKI", " ENERJI URETIM",
      "YENILENEBILIR ENERJI"), OZEL, ()),
    # K7: md. 18'deki umumi hizmetlerden olmayan ulaşım, fuar, atık ve kurum alanları tahsistir
    ((" GAR ", " GARI ", " RAYLI TOPLU TASIMA ISTASYON", " RAYLI SISTEM ISTASYON", " HAVARAY ISTASYON",
      " HAVAI HAT ISTASYON", " AKTARMA ALANI", " SARJ ", " FUAR", " TEHLIKELI ATIK", " SOKAK HAYVAN", " HAYVAN BARINAG", " KAMU HIZMET ALANI",
      " RESMI KURUM"), OZEL, ()),
    # İçme suyu, atıksu ve atık tesisleri teknik altyapıdır; addaki DEPOLAMA özel depolama değildir
    ((" ICME SUYU", " ICMESUYU", " ATIKSU", " ATIK SU ", " KATI ATIK", " COP ", " ATIK GERI KAZANIM"), KAMU,
     ()),
    # K5: makilik-fundalık ve arazi kullanımı devam ettirilerek korunacak alanlar harice ayrılır
    ((" MAKILIK", " FUNDALIK", " EKOLOJIK ONEME SAHIP", " EKOLOJIK YAPISI KORUNACAK",
      " ARAZI KULLANIMI DEVAM ETTIRILEREK"), DISI, ()),
    # K5: umumi hizmet olmayan tesis ve çalışma alanları kesinti değil tahsistir
    ((" GUNUBIRLIK", " ENDUSTRIYEL GELISME", " TUZLA ", " RAFINERI", " PETROKIMYA", " TURBIN",
      " DOGALGAZ", " DOGAL GAZ", " REGULATOR"), OZEL, ()),
)


def _oncelikli(ad):
    """Karar ve çakışma kurallarından biri uyuyorsa sınıfı, yoksa None."""
    metin = _metin(ad)
    for sozcukler, sinif, haric in _DOP_ONCELIKLI:
        if any(s in metin for s in sozcukler) and not any(h in metin for h in haric):
            return sinif
    return None

# Türü bilinip adı katalogda olmayan kullanımlar (birleşik şemada elle yazılmış fonksiyon adı,
# resmî şemada tür kodu) için türün sınıfı. Karışık türlerde (enerji dağıtım/depolama, kıyı yapıları)
# ada bakılır.
_TUR_DOP = {
    "AcikYesilAlan": KAMU, "AfetHizmetAlani": KAMU, "AtikGeriKazTesAlani": KAMU, "AtiksuTesis": KAMU,
    "EgitimTesisAlani": KAMU, "IbadetAlani": KAMU, "IcmesuTesis": KAMU, "KatiAtikTesis": KAMU,
    "KarayoluTesisleri": KAMU, "SaglikTesisAlani": KAMU, "SosyalKulturelAlan": KAMU, "TeknikAltyapi": KAMU,
    "TopluTasimaAktarimAlani": KAMU, "TehlikeliTesis": OZEL, "Terminal": OZEL, "KiyiKorumaYapilari": KAMU,
    "AraziKullanimiDevamEttirilerekKorunacakAlanlar": DISI, "DogalKarakter": DISI,  # K5
    "GelismeKonut": OZEL, "MevcutKonut": OZEL, "KentselCalisma": OZEL, "TurizmAlani": OZEL,
    "EnerjiUretim": OZEL, "HavaalaniHavalimani": OZEL, "YapayAda": OZEL,
    "Mera": DISI, "Orman": DISI, "SuYuzeyi": DISI, "Tarim": DISI, "KumsalPlaj": DISI,
}


# Türü kentsel çalışma olan adda TARIM sözcüğü tarım arazisi demek değildir (TARIM VE HAYVANCILIK TESİS
# ALANI bir işletme alanıdır): sınıfı türünden gelir.
_CALISMA_TURLERI = ("KentselCalisma",)


def _dop_addan(ad, taninmayan=KAMU):
    sinif = _oncelikli(ad)
    if sinif is not None:
        return sinif
    tucbs = get_tucbs_info(ad)
    if tucbs:
        return DISI if tucbs["dop_durumu"] == "DOP DIŞI" else tucbs["dop_turu"]
    fn = norm_tr(str(ad))
    if any(k in fn for k in DOP_DISI_ANAHTARLAR):
        return DISI
    if any(k in fn for k in OZEL_TAHSIS_ANAHTARLAR):
        return OZEL
    return taninmayan


def dop_turu(ad, tur=None) -> str:
    """Kullanımın DOP sınıfı: KAMU (kesinti), OZEL (tahsis, kesinti dışı) ya da DISI (harice ayrılan).

    Statü (arazi kullanımı değil) DISI döner; hesaplarda statüler zaten ayrıca elenir. Hiçbir kurala
    uymayan ad KAMU sayılır (bkz. ``dop_taninmadi_mi``).
    """
    return _dop_turu(ad, tur, KAMU)


def dop_taninmadi_mi(ad, tur=None) -> bool:
    """Ad ve tür hiçbir DOP kuralına uymadı mı? ``dop_turu`` böyle adı varsayılan olarak KAMU sayar;
    hesaplar bu adları kullanıcıya sınıfını denetlemesi için bildirir."""
    if not ad:
        return False
    if tur_bul(ad, tur) in _TUR_DOP:  # katalog adı ya da türü bilinen kullanım (ör. TEKNİK ALTYAPI ALANI)
        return False
    return _dop_turu(ad, tur, None) is None


def _dop_turu(ad, tur, taninmayan):
    t = tur_bul(ad, tur)
    if t and statu_turu_mu(t):
        return DISI
    if t is None and statu_mu(ad):
        return DISI
    if t == YOL_PLATFORMU:
        return KAMU
    if not ad:
        return DISI
    if t in _CALISMA_TURLERI and " TARIM" in _metin(ad) and _oncelikli(ad) is None:
        return _TUR_DOP[t]
    if t is not None and not katalog_adi_mi(ad) and t in _TUR_DOP:
        sinif = _oncelikli(ad)  # elle yazılmış adda karar sözcükleri yine geçerli
        if sinif is not None:
            return sinif
        if "OZEL" in norm_tr(str(ad)) and _TUR_DOP[t] == KAMU:
            return OZEL  # adında ÖZEL geçen eğitim/sağlık/sosyal tesis tahsistir (Ek-2 Açıklama 8)
        return _TUR_DOP[t]
    return _dop_addan(ad, taninmayan)


def dop_sinifi(ad, tur=None) -> tuple:
    """(DOP'a dahil mi, "DOP İÇİ"/"DOP DIŞI", sınıf metni): kurallar tablosunun varsayılanı da budur."""
    sinif = dop_turu(ad, tur)
    return (sinif != DISI, "DOP DIŞI" if sinif == DISI else "DOP İÇİ", sinif)


# ---------------------------------------------------------------------------
# Ek-2 donatı grubu
# ---------------------------------------------------------------------------
# Adda geçince Ek-2 donatısı sayılmayan sözcükler (çakışmalar): makine parkı (PARK), endüstriyel bölge
# (ENDÜSTRİ meslek lisesi), çöp alanı rehabilitasyonu (REHABİLİTASYON), enerji üretim tesisleri.
EK2_DISI_SOZCUKLER = ("MAKİNE PARKI", "GARAJ", "ENDÜSTRİYEL", "ÇÖP", "ENERJİ ÜRETİM", "YENİLENEBİLİR ENERJİ")

# Türü bilinip adı anlaşılmayan kullanımın Ek-2 grubu
_TUR_EK2 = {
    "EgitimTesisAlani": "EGITIM", "SaglikTesisAlani": "SAGLIK", "IbadetAlani": "IBADET",
    "SosyalKulturelAlan": "SOSYAL_KULTUREL", "TeknikAltyapi": "TEKNIK_ALTYAPI",
    "AtiksuTesis": "TEKNIK_ALTYAPI", "IcmesuTesis": "TEKNIK_ALTYAPI",
}


def _anahtar_kategori(ad):
    """Addaki sözcüklerden Ek-2 grubu (eski identify_facility_category kuralları)."""
    tucbs = get_tucbs_info(ad)
    if tucbs and tucbs["donati"]:
        return tucbs["donati"]
    upper = norm_tr(ad)
    ozel = "OZEL" in upper
    # Otopark (EK-2 teknik altyapı "yol ve otopark hariç") ve makine parkı sayılmaz
    if "OTOPARK" in upper or "MAKINE PARKI" in upper:
        return None
    # EK-2 Açıklama 9: semt spor alanı açık-yeşil alan standardındadır; genel spor alanı / spor
    # kompleksi için EK-2'de kişi başı standart yoktur.
    if "SEMT SPOR" in upper:
        return None if ozel else "YESIL_ALAN"
    if "SPOR" in upper:
        return None
    for cat_id, info in MPYY_DONATI_STANDARTLARI.items():
        if any(norm_tr(k) in upper for k in info["anahtarlar"]):
            # EK-2 Açıklama 8: ÖZEL eğitim/sağlık/sosyal/kültürel tesis standarda sayılır
            if ozel and cat_id not in EK2_OZEL_SAYILAN_GRUPLAR:
                return None
            return cat_id
    if "PARK" in upper and "MAKINE" not in upper and not ozel:
        return "YESIL_ALAN"
    return None


def _alt_tur(kategori, upper):
    from .ek2_kiyas import BELIRSIZ, KATEGORILER
    for kat, _baslik, satirlar in KATEGORILER:
        if kat != kategori:
            continue
        for alt, _std, _asgari, _not, anahtarlar in satirlar:
            if any(a == "" or a in upper for a in anahtarlar):
                return kat, alt
    return kategori, BELIRSIZ


def _ek2_addan(ad):
    from .ek2_kiyas import KATEGORILER
    upper = " " + norm_tr(ad) + " "
    if any(norm_tr(k) in upper for k in EK2_DISI_SOZCUKLER):
        return None
    kategori = _anahtar_kategori(ad)
    if kategori is None:
        # "İlköğretim", "ortaöğretim" gibi adlarda "eğitim" sözcüğü geçmez. Yalnız eğitimin alt türlerine
        # bakılır: "otopark"taki PARK ya da "acil toplanma"daki ACİL eşleşmesin.
        egitim = next(s for k, _b, s in KATEGORILER if k == "EGITIM")
        if not any(a and a in upper for *_x, anahtarlar in egitim for a in anahtarlar):
            return None
        kategori = "EGITIM"
    return _alt_tur(kategori, upper)


def ek2_esle(ad, tur=None):
    """Kullanım -> (Ek-2 kategorisi, alt kullanım) ya da Ek-2 dışıysa None.

    Ek-2 kıyası, NİP & DOP'un Ek-2 tablosu, plan bilançosunun yerel donatısı ve erişim aynı sonucu alır.
    """
    if not ad or not str(ad).strip():
        return None
    t = tur_bul(ad, tur)
    if (t and statu_turu_mu(t)) or (t is None and statu_mu(ad)):
        return None
    if t == YOL_PLATFORMU:
        return None
    sonuc = _ek2_addan(ad)
    if sonuc is not None or t is None or katalog_adi_mi(ad):
        return sonuc
    kategori = _TUR_EK2.get(t)
    if kategori is None:
        return None
    upper = " " + norm_tr(ad) + " "
    if any(norm_tr(k) in upper for k in EK2_DISI_SOZCUKLER) or "YUKSEK OGRETIM" in upper \
            or "UNIVERSITE" in upper:
        return None
    return _alt_tur(kategori, upper)


def ek2_kategorisi(ad, tur=None):
    """Ek-2 donatı grubu kimliği (EGITIM, SAGLIK, ...) ya da None."""
    sonuc = ek2_esle(ad, tur)
    return sonuc[0] if sonuc else None


# ---------------------------------------------------------------------------
# Konut yoğunluk kademesi
# ---------------------------------------------------------------------------
_GELISME = {"CokYuksek": "CokYuksek401HAUstunde", "Yuksek": "Yuksek251-400HA", "Orta": "Orta121-250HA",
            "Dusuk": "Dusuk51-120HA", "Seyrek": "Seyrek50HAAltinda"}
_MEVCUT = {"CokYuksek": "CokYuksek601HAUstunde", "Yuksek": "Yuksek301-600HA", "Orta": "Orta151-300HA",
           "Dusuk": "Dusuk51-151HA", "Seyrek": "Seyrek50HAAltinda"}
_DUZEY_ADI = {"CokYuksek": "ÇOK YÜKSEK", "Yuksek": "YÜKSEK", "Orta": "ORTA", "Dusuk": "DÜŞÜK",
              "Seyrek": "SEYREK"}
_KOD_DUZEYI = {kod: duzey for tablo in (_GELISME, _MEVCUT) for duzey, kod in tablo.items()}
_KOD_KATLAMA = {re.sub(r"[^A-Z0-9]", "", k.upper()): k for k in YOGUNLUK_KADEMELERI}


@dataclass(frozen=True)
class KonutKademesi:
    """Konut alanının Ek-1e kademesi: kod (YOGUNLUK_KADEMELERI anahtarı ya da None) ve türü. ``duzeysiz``:
    adında kademe yok, orta varsayıldı (karar K8: YogunlukDeger varsa o kullanılır; iki durumda da uyarılır)."""
    kod: str | None
    gelisme: bool
    duzeysiz: bool = False

    @property
    def etiket(self) -> str:
        tur = "GELİŞME" if self.gelisme else "MEVCUT"
        duzey = _DUZEY_ADI.get(_KOD_DUZEYI.get(self.kod or ""), "")
        return f"{tur} KONUT ALANI ({duzey})" if duzey else f"{tur} KONUT ALANI"


def kademe_kodu(deger):
    """Değer bir Ek-1e kademe koduysa (ör. "Orta121-250HA", "orta121250ha") kodun kendisi; değilse None."""
    if deger is None:
        return None
    anahtar = re.sub(r"[^A-Z0-9]", "", norm_tr(str(deger)))
    return _KOD_KATLAMA.get(anahtar)


def _duzey(ad):
    """Addaki yoğunluk düzeyi: sözcükle (ÇOK YÜKSEK, YÜKSEK, ORTA, DÜŞÜK, SEYREK, KIRSAL) ya da Ek-1e kademe
    sınırı olan bir sayıyla (401, 251, 121, 51 ...). Sayı bütün olarak aranır: "Konut 2025" düzey vermez."""
    metin = norm_tr(str(ad or ""))
    metin_sik = re.sub(r"[^A-Z0-9]", "", metin)
    for sozcuk, duzey in (("COKYUKSEK", "CokYuksek"), ("YUKSEK", "Yuksek"), ("ORTA", "Orta"),
                          ("DUSUK", "Dusuk"), ("SEYREK", "Seyrek"), ("KIRSAL", "Seyrek")):
        if sozcuk in metin_sik:
            return duzey
    sayilar = set(re.findall(r"\d+", metin))
    for sayi, duzey in (("401", "CokYuksek"), ("601", "CokYuksek"), ("251", "Yuksek"), ("301", "Yuksek"),
                        ("121", "Orta"), ("151", "Orta"), ("51", "Dusuk"), ("50", "Seyrek")):
        if sayi in sayilar:
            return duzey
    return None


def karma_mi(ad, tur=None) -> bool:
    """Ticaret-konut, ticaret-turizm-konut gibi karma kullanım mı? MPYY bu alanlara yoğunluk kademesi
    vermez; plan bilançosunda olduğu gibi nüfusa katılmaz."""
    t = tur_bul(ad, tur)
    if t in KONUT_TURLERI:
        return False
    n = norm_tr(str(ad or ""))
    if "KONUT" in n and ("TICARET" in n or "TURIZM" in n):
        return True
    return "KARMA" in n


def _gelisme_mi(kod, tur) -> bool:
    if tur == "GelismeKonut":
        return True
    if tur == "MevcutKonut":
        return False
    return kod in _GELISME.values() and kod not in _MEVCUT.values()


def konut_kademesi(ad, tur=None, kod=None, kod_alani_var=False):
    """Konut alanının kademesi (KonutKademesi) ya da konut değilse None.

    Türü bilinen konut dışı kullanım (park, ticaret ...) konut değildir: birleşik şemanın formu fonksiyon
    değişince kod alanındaki eski kodu korur, o kod okunmaz (plan bilançosu da yalnız konut türünün kod
    alanını okur). Sıra: kod alanı (GelismeKonutAlaniYogunluk / MevcutKonutYogunluk) -> kod alanı olan
    şemada (birleşik, resmî) kod boşsa kademe seçilmemiştir, plan bilançosundaki gibi nüfus sayılmaz (kod
    None) -> adın kendisi bir kodsa o -> MPYY türü ve addaki düzey -> addaki sözcükler (TUCBS sınıfları ve
    serbest metin). Adında düzey yoksa orta, ``duzeysiz`` (karar K8). Ticaret-konut gibi karma kullanımlar
    konut değildir (nüfusları YogunlukDeger'le hesaplanır, karar K6).
    """
    t = tur_bul(ad, tur)
    if t is not None and t not in KONUT_TURLERI:
        return None
    k = kademe_kodu(kod)
    if k is not None:
        return KonutKademesi(k, _gelisme_mi(k, t))
    if t in KONUT_TURLERI and kod_alani_var:
        return KonutKademesi(None, t == "GelismeKonut")
    k = kademe_kodu(ad)
    if k is not None:
        return KonutKademesi(k, _gelisme_mi(k, t))
    sik = re.sub(r"[^A-Z0-9]", "", norm_tr(str(ad or "")))
    if t in KONUT_TURLERI:
        tablo = _GELISME if t == "GelismeKonut" else _MEVCUT
        duzey = _duzey(ad)
        return KonutKademesi(tablo[duzey or "Orta"], t == "GelismeKonut", duzeysiz=duzey is None)
    if not sik or karma_mi(ad) or "KONUTDISI" in sik:
        return None
    tucbs_konut = False
    if "KONUT" not in sik:  # TUCBS sözlüğünde konut sınıfı (ör. "kırsal gelişme alanı")
        tucbs = get_tucbs_info(ad)
        tucbs_konut = bool(tucbs) and "KONUT ALANI" in str(tucbs["kategori"])
        if not tucbs_konut:
            return None
    gelisme = "GELISME" in sik and not tucbs_konut
    tablo = _GELISME if gelisme else _MEVCUT
    duzey = _duzey(ad)
    return KonutKademesi(tablo[duzey or "Orta"], gelisme, duzeysiz=duzey is None)


# ---------------------------------------------------------------------------
# Tanınan kullanım (yanlış sütun seçimini yakalamak için)
# ---------------------------------------------------------------------------
# Bir sözcüğün başında geçince adı plan fonksiyonu ya da arazi kullanımı olarak tanıtan parçalar
_TANINAN_SOZCUKLER = (
    "KONUT", "TICARET", "SANAYI", "TURIZM", "OTEL", "DEPO", "AKARYAKIT", "EGITIM", "OKUL", "ILKOKUL",
    "ORTAOKUL", "ANAOKUL", "LISE", "ILKOGRETIM", "SAGLIK", "HASTANE", "PARK", "YESIL", "SPOR", "IBADET",
    "CAMI", "MESCIT", "SOSYAL", "KULTUR", "BELEDIYE", "KAMU", "RESMI", "TEKNIK", "ALTYAPI", "TRAFO",
    "OTOPARK", "YOL", "TASIT", "KALDIRIM", "REFUJ", "MEYDAN", "TARIM", "ORMAN", "MERA", "ZEYTIN",
    "MEZARLIK", "ASKERI", "ARSA", "DERE", "IMALAT", "OSB", "MIA", "MERKEZ", "TERMINAL", "OTOGAR",
    "LOJISTIK", "PAZAR", "KARMA", "REKREASYON", "MESIRE", "BAHCE", "KRES", "YURT", "MUZE", "PLAJ",
    "KUMSAL", "LIMAN", "ENERJI", "ARITMA", "ATIK", "GELISME", "MEVCUT",
)


def taninir_mi(ad, tur=None) -> bool:
    """Ad (ya da türü) bilinen bir plan fonksiyonu / arazi kullanımı mı? Kimlik, ada numarası ya da
    sayı gibi değerler tanınmaz (yanlış sütun seçimini yakalamak için)."""
    if not ad or not str(ad).strip():
        return False
    if tur_bul(ad, tur) is not None or kademe_kodu(ad) is not None:
        return True
    if get_tucbs_info(ad) is not None:
        return True
    metin = _metin(ad)
    return any(" " + s in metin for s in _TANINAN_SOZCUKLER)


# ---------------------------------------------------------------------------
# Afet ve acil durum alanları (İrdeleme "afet")
# ---------------------------------------------------------------------------
# MPYY Ek-1e kataloğunda afet toplanma alanı sembolü yoktur; tek afet donatısı "AFET ARAMA KURTARMA HİZMET
# LOJİSTİK MERKEZLERİ ALANI"dır (AfetHizmetAlani). Bu bir hizmet ve lojistik alanıdır (arama kurtarma ekipleri,
# malzeme deposu, araç parkı): halkın toplanacağı alan değildir, bu yüzden toplanma alanı sayılmaz (1.26). Toplanma
# alanı planlarda serbest metinle yazılır ("AFET TOPLANMA ALANI", "ACİL DURUM TOPLANMA ALANI", "AFET VE ACİL DURUM
# TOPLANMA ALANI"); geçici barınma alanı da öyle ("AFET BARINMA ALANI", "ÇADIRKENT ALANI"). Açık-yeşil alanlar (Ek-2
# açık ve yeşil alan grubu: park, çocuk bahçesi, oyun alanı, rekreasyon, mesire, meydan, semt spor alanı) varsayılan
# olarak toplanma alanıdır; mezarlık, kent ormanı, ağaçlandırma, pasif ve ekolojik yeşil alan sayılmaz (çoğu Ek-2'ye
# de girmez). İtfaiye için katalogda ad yoktur (belediye ya da kamu hizmet alanı içinde kalır), bu yüzden ayrı bir
# itfaiye erişimi kurulmaz.
AFET_TOPLANMA = "toplanma"
AFET_BARINMA = "barinma"
AFET_YESIL = "yesil"
AFET_LOJISTIK = "lojistik"   # yalnız afet_lojistik_mi için ad; afet_alani_turu bunu döndürmez
_AFET_TURU = "AfetHizmetAlani"
# Açık-yeşil olsa da toplanma ve barınma alanı sayılmayanlar (sözcük başı)
_AFET_YESIL_DISI = (" MEZARLIK", " ORMAN", " AGACLANDIR", " PASIF ", " EKOLOJIK", " KORU ", " KORULUK", " MAKI")


def afet_lojistik_mi(ad, tur=None) -> bool:
    """MPYY afet hizmet alanı (AFET ARAMA KURTARMA HİZMET LOJİSTİK MERKEZLERİ ALANI, AfetHizmetAlani) mı?
    Toplanma ya da barınma adı taşımıyorsa toplanma alanı sayılmaz; İrdeleme bunu yalnız bilgi olarak yazar."""
    if not ad or not str(ad).strip():
        return False
    metin = _metin(ad)
    if " TOPLANMA " in metin or " BARINMA " in metin:
        return False
    return tur_bul(ad, tur) == _AFET_TURU or (" AFET " in metin and " LOJISTIK" in metin)


def afet_alani_turu(ad, tur=None, yesil_dahil: bool = True, ek2=None):
    """Kullanım afet toplanma (ya da barınma) alanı sayılır mı: ``AFET_TOPLANMA`` (adında TOPLANMA geçen ayrılmış
    alan), ``AFET_BARINMA`` (adında BARINMA ya da ÇADIRKENT geçen ayrılmış geçici barınma alanı), ``AFET_YESIL``
    (``yesil_dahil`` ise: Ek-2 açık-yeşil grubundaki park, çocuk bahçesi, oyun alanı, millet bahçesi, rekreasyon,
    mesire ...; mezarlık, kent ormanı, ağaçlandırma, pasif ve ekolojik yeşil sayılmaz) ya da None. MPYY afet hizmet
    alanı (arama kurtarma lojistik merkezi) toplanma alanı değildir: None (``afet_lojistik_mi``). ``ek2``: hazır
    Ek-2 eşleşmesi (kategori, alt) (Ek-2 kıyasındaki elle eşleşmeler; verilmezse ``ek2_esle``)."""
    if not ad or not str(ad).strip():
        return None
    metin = _metin(ad)
    t = tur_bul(ad, tur)
    if t and statu_turu_mu(t):
        return None
    for soz, sonuc in ((" TOPLANMA ", AFET_TOPLANMA), (" BARINMA ", AFET_BARINMA), (" CADIRKENT ", AFET_BARINMA),
                       (" CADIR KENT ", AFET_BARINMA)):
        if soz in metin:
            if " AFET " not in metin and " ACIL " not in metin \
                    and t not in (None, _AFET_TURU, "AcikYesilAlan"):
                return None  # ör. yağmur suyu toplanma, barınma evi: başka türde aynı sözcük
            return sonuc
    if t == _AFET_TURU or (" AFET " in metin and " LOJISTIK" in metin):
        return None  # arama kurtarma lojistik merkezi: hizmet alanı, toplanma alanı değil
    if yesil_dahil and not any(s in metin for s in _AFET_YESIL_DISI):
        e = ek2 if ek2 is not None else ek2_esle(ad, tur)
        if e and e[0] == "YESIL_ALAN":
            return AFET_YESIL
    return None
