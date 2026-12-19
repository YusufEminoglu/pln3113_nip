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
- Karma alan (ticaret + konut ...): konut payı (KonutPayi, boşsa %30; MPYY md. 21/10) kadar konut sayılır,
  bu kısım brüt pay dağıtımına konut gibi girer (karar K6b). Yoğunluk YogunlukDeger'den, o da yoksa
  KarmaKademe'den gelir.
- Karşılaştırma için yalnız konut adası alanı üzerinden nüfus da hesaplanır.

Saf kısım (kademe, dagit) QGIS'siz sınanır; plan_bilancosu katmanları okur.

Ölçüler (ada ve yol platformu parçalarının elipsoit alanı, aks uzunluğu, nesnenin planlama birimi)
nesne başına önbellekte tutulur: plan her kaydedildiğinde yalnız değişen nesneler yeniden ölçülür.
Sonuç baştan hesapla aynıdır (aynı ölçüm, aynı toplama sırası).
"""
from __future__ import annotations

import contextlib
import hashlib
import re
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


def yerel_donati_mi(fonksiyon: str, tur=None) -> bool:
    """Brüt yapı alanına giren yerel donatı mı? ``tur``: biliniyorsa MPYY türü (Ek-2 eşleşmesi türle
    yapılır; NİP & DOP, Ek-2 Kıyas, plan bilançosu ve erişim aynı sonucu alır)."""
    from .ek2_kiyas import esle
    from .tire_constants import norm_tr
    if esle(fonksiyon, tur) is None:
        return False
    ad = norm_tr(fonksiyon)
    return not any(norm_tr(k) in ad for k in YEREL_DONATI_DISI)
IC_YOL_SINIFLARI = ("2DereceYol",)
SAHIPSIZ_PAY_ESIGI = 0.5  # payın bundan fazlası konutsuz birimlerde kalırsa katman uyarılır


def _kisi_ha(v) -> str:
    from .arayuz import sayi
    return sayi(v, 0 if float(v).is_integer() else 1)


def kademe_araligi(kod) -> str:
    """Kademenin Ek-1e aralığı metni: "121-250 kişi/ha", "50 kişi/ha altı", "401 kişi/ha üstü"."""
    alt, ust = YOGUNLUK_KADEMELERI.get(str(kod) if kod else "", (None, None))
    if alt is None and ust is None:
        return ""
    if alt is None:
        return f"{_kisi_ha(ust)} kişi/ha altı"
    if ust is None:
        return f"{_kisi_ha(alt)} kişi/ha üstü"
    return f"{_kisi_ha(alt)}-{_kisi_ha(ust)} kişi/ha"


def kademe(kod, deger=None):
    """(alt, üst, uyarı) kişi/ha. YogunlukDeger (> 0) varsa ikisi de odur; kademenin Ek-1e aralığının
    dışındaysa yine o kullanılır (planlamacının değeri) ama uyarılır (karar K8)."""
    try:
        d = float(deger) if deger not in (None, "") else None
    except (TypeError, ValueError):
        d = None
    alt, ust = YOGUNLUK_KADEMELERI.get(str(kod) if kod else "", (None, None))
    if d is not None and d > 0:
        disinda = (alt is not None and d < alt) or (ust is not None and d > ust)
        uyari = (f"YogunlukDeger ({_kisi_ha(d)} kişi/ha) kademenin Ek-1e aralığının ({kademe_araligi(kod)}) "
                 "dışında; girilen değer kullanıldı") if disinda else None
        return d, d, uyari
    if alt is None and ust is None:
        return 0.0, 0.0, "yoğunluk kademesi seçilmemiş; nüfus sayılmadı"
    uyari = None
    if alt is None:  # seyrek: "50 kişi/ha altında"
        alt, uyari = 0.0, "seyrek kademenin alt sınırı yok (alt nüfus 0); YogunlukDeger girilebilir"
    if ust is None:  # çok yüksek: "... üstünde"
        ust, uyari = alt, "çok yüksek kademenin üst sınırı yok; üst nüfus alt sınırla hesaplandı, YogunlukDeger girin"
    return alt, ust, uyari


# MPYY md. 21(10): "İmar planlarında konutun yer aldığı karma kullanımlarda konut kullanım oranının
# belirtilmediği hallerde en fazla % 30 konut kullanabileceği varsayılır."
VARSAYILAN_KARMA_KONUT_PAYI = 0.30
KARMA_KADEME_ALANI = "KarmaKademe"  # işleyiş alanı (e-Plan'a gitmez): karma alanın yoğunluk kademesi kodu
KARMA_PAY_ALANI = "KonutPayi"  # işleyiş alanı (e-Plan'a gitmez): karma alanda konut payı, yüzde (0-100]
KADEME_ADLARI = {"Seyrek": "Seyrek", "Dusuk": "Düşük", "Orta": "Orta", "Yuksek": "Yüksek", "CokYuksek": "Çok yüksek"}


def kademe_adi(kod) -> str:
    """Kademenin kısa adı: "Orta121-250HA" -> "Orta", "CokYuksek401HAUstunde" -> "Çok yüksek"."""
    ad = re.match(r"[A-Za-z]+", str(kod or ""))
    return KADEME_ADLARI.get(ad.group(0), ad.group(0)) if ad else ""


def kademe_gecerli(kod) -> bool:
    return bool(kod) and str(kod) in YOGUNLUK_KADEMELERI


def karma_konut_orani(ham) -> tuple:
    """KonutPayi (yüzde) -> (konut oranı 0-1, varsayılan mı). (0, 100] dışındaki ve sayı olmayan değer
    belirtilmemiş sayılır: %30 varsayılır (MPYY md. 21/10)."""
    try:
        y = float(ham) if ham not in (None, "") else None
    except (TypeError, ValueError):
        y = None
    if y is not None and y == y and 0.0 < y <= 100.0:
        return y / 100.0, False
    return VARSAYILAN_KARMA_KONUT_PAYI, True


def _sayi_mi(ham):
    """Öznitelik değeri -> (float ya da None, sayı değil mi). Boş değer (None, '', NULL) (None, False) verir."""
    if ham is None or (hasattr(ham, "isNull") and ham.isNull()) or str(ham).strip() in ("", "NULL"):
        return None, False
    try:
        d = float(str(ham).replace(",", ".")) if isinstance(ham, str) else float(ham)
    except (TypeError, ValueError):
        return None, True
    return (d, False) if d == d else (None, True)


def _kisa(v) -> str:
    """Kısa Türkçe ondalık: 0,6; 60; 12,25 (en çok iki basamak, sondaki sıfırlar atılır)."""
    from .arayuz import sayi
    metin = sayi(v, 2)
    return metin.rstrip("0").rstrip(",") if "," in metin else metin


def mevzuat_nufusu(kod, brut_m2: float) -> tuple:
    """Kademenin Ek-1e aralığına göre nüfus, YogunlukDeger'den bağımsız: (alt kişi/ha, üst kişi/ha, alt nüfus,
    üst nüfus). Seyrek kademenin alt sınırı yoktur (0 sayılır); çok yüksek kademenin üst sınırı yoktur (None).
    Kademe yoksa hepsi None."""
    alt, ust = YOGUNLUK_KADEMELERI.get(str(kod) if kod else "", (None, None))
    if alt is None and ust is None:
        return None, None, None, None
    ha = max(0.0, float(brut_m2)) / 1e4
    alt = 0.0 if alt is None else float(alt)
    return alt, ust, ha * alt, None if ust is None else ha * float(ust)


DEGER_GIRILMEDI = "girilmedi"
DEGER_ICINDE = "kademe aralığında"
DEGER_ALTINDA = "kademenin altında"
DEGER_USTUNDE = "kademenin üstünde"
DEGER_KADEMESIZ = "kademe yok"


def deger_durumu(kod, deger) -> str:
    """YogunlukDeger'in kademenin Ek-1e aralığına göre durumu (aralık dışı değer hesapta yine kullanılır, karar K8)."""
    try:
        d = float(deger) if deger not in (None, "") else None
    except (TypeError, ValueError):
        d = None
    if d is None or d <= 0:
        return DEGER_GIRILMEDI
    alt, ust = YOGUNLUK_KADEMELERI.get(str(kod) if kod else "", (None, None))
    if alt is None and ust is None:
        return DEGER_KADEMESIZ
    if alt is not None and d < alt:
        return DEGER_ALTINDA
    if ust is not None and d > ust:
        return DEGER_USTUNDE
    return DEGER_ICINDE


def _aralik_disi(d, kod) -> bool:
    alt, ust = YOGUNLUK_KADEMELERI[str(kod)]
    return (alt is not None and d < alt) or (ust is not None and d > ust)


# Açık uçlu kademede (seyrek, çok yüksek) YogunlukDeger boşsa nüfus belirsizdir: uyarı (hata değil).
ACIK_UCLU_UYARI = ("YogunlukDeger boş; açık uçlu {kademe} kademede ({aralik}) planın yoğunluğu belirsiz, nüfus "
                   "kademenin bilinen sınırıyla hesaplanır. Değeri girin: Plan Çiz > Plan bilançosu > \"Açık uçlu "
                   "yoğunluk gir\".")


def yogunluk_sorunlari(sinif, kod, deger, konut_payi=None) -> list:
    """Elle girilmiş yoğunluk değerlerinin denetimi (plan denetimi "yoğunluk değeri" bulgusu); saf.

    ``sinif``: "konut" (gelişme ya da mevcut konut; ``kod`` konut kodu alanındaki Ek-1e kademesi) ya da "karma"
    (ticaret-konut ...; ``kod`` KarmaKademe, ``konut_payi`` KonutPayi). ``deger``: YogunlukDeger (kişi/ha).
    Dönüş: [(seviye "uyari" | "not", metin)]. Ölçütler plan bilançosunun hesabıyla aynıdır (kademe,
    karma_konut_adasi, karma_konut_orani): bilanço kademe dışındaki değeri yine kullanır ama uyarır, 0 ya da boş
    değeri girilmemiş sayar; KonutPayi yüzdedir, (0, 100] dışındaki değer belirtilmemiş sayılır (%30)."""
    out = []
    d, bozuk = _sayi_mi(deger)
    kod = None if kod is None or str(kod).strip() in ("", "NULL") else str(kod)
    gecerli = kod in YOGUNLUK_KADEMELERI if kod else False
    aralik = kademe_araligi(kod).replace("-", "–") if gecerli else ""
    sifir = d is not None and d <= 0
    if bozuk:
        out.append(("uyari", f"YogunlukDeger ({deger}) sayı değil; bilanço boş sayar."))
    elif d is not None and d <= 0:
        out.append(("uyari", f"YogunlukDeger {_kisi_ha(d)}: sıfır ya da eksi yoğunluk girilmiş sayılmaz; bilanço "
                             "kademenin aralığını kullanır. Değeri düzeltin ya da silin."))
        d = None
    if sinif == "konut":
        if gecerli and d is not None and _aralik_disi(d, kod):
            out.append(("uyari", f"YogunlukDeger {_kisi_ha(d)} kişi/ha, {kademe_adi(kod).lower()} kademenin Ek-1e "
                                 f"aralığının ({aralik}) dışında. Kademeyi ya da değeri düzeltin; bilanço girilen "
                                 "değeri kullanır."))
        elif not gecerli and d is None:
            out.append(("uyari", "Yoğunluk kademesi seçilmemiş ve YogunlukDeger boş: nüfus 0 sayılır."))
        elif gecerli and d is None and not bozuk and not sifir:
            alt, ust = YOGUNLUK_KADEMELERI[kod]
            if alt is None or ust is None:
                out.append(("uyari", ACIK_UCLU_UYARI.format(kademe=kademe_adi(kod).lower(), aralik=aralik)))
            else:
                out.append(("not", f"YogunlukDeger boş; nüfus {kademe_adi(kod).lower()} kademenin aralığıyla "
                                   f"({aralik}) alt-üst olarak hesaplanır."))
        return out
    # karma alan
    if kod and not gecerli:
        out.append(("uyari", f"KarmaKademe ({kod}) Ek-1e yoğunluk kademelerinden biri değil; kademe yok sayılır."))
    if gecerli and d is not None and _aralik_disi(d, kod):
        out.append(("uyari", f"KarmaKademe {kademe_adi(kod).lower()} ({aralik}) ile YogunlukDeger {_kisi_ha(d)} "
                             "kişi/ha uyuşmuyor; bilanço YogunlukDeger'i kullanır. Kademeyi ya da değeri düzeltin."))
    if gecerli and d is None and not bozuk and not sifir and None in YOGUNLUK_KADEMELERI[kod]:
        out.append(("uyari", ACIK_UCLU_UYARI.format(kademe=kademe_adi(kod).lower(), aralik=aralik)))
    if d is None and not gecerli:
        out.append(("uyari", "Karma alanda YogunlukDeger ve geçerli KarmaKademe yok: nüfus 0 sayılır. Plan Çiz "
                             "sayfasındaki \"Karma adalara yoğunluk ata\" komşu konutun kademesini atar."))
    p, p_bozuk = _sayi_mi(konut_payi)
    if p_bozuk:
        out.append(("uyari", f"KonutPayi ({konut_payi}) sayı değil; belirtilmemiş sayılır, %30 varsayılır "
                             "(MPYY md. 21/10)."))
    elif p is not None and not 0.0 < p <= 100.0:
        out.append(("uyari", f"KonutPayi {_kisa(p)} yüzde olarak 0-100 aralığının dışında (0 hariç); belirtilmemiş sayılır, "
                             "%30 varsayılır (MPYY md. 21/10)."))
    elif p is not None and p <= 1.0:
        out.append(("not", f"KonutPayi {_kisa(p)} yüzde olarak okunur (%{_kisa(p)}). Oran olarak girildiyse (ör. 0,6) "
                           f"yüzdesini yazın ({_kisa(p * 100)})."))
    return out


@dataclass
class KonutAdasi:
    """Nüfus taşıyan ada. ``karma``: karma alan (ticaret-konut ...; karar K6b): yalnız konut payı (``konut_payi``,
    boşsa %30) kadar konut sayılır, o kısım donatı ve iç yol payını konut alanıyla orantılı alır; yoğunluk
    YogunlukDeger'den (``deger``), o da yoksa ``kod`` (KarmaKademe) kademesinden gelir. ``duzeysiz``: adında
    yoğunluk kademesi olmayan konut (karar K8): YogunlukDeger varsa o, yoksa orta kademe, uyarıyla. ``ada``:
    uyarılarda adanın adı ("ada 12", "nesne 7"). ``konut_payi``: 0-1 oran; boşsa düz konutta 1, karmada %30."""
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
    karma: bool = False
    duzeysiz: bool = False
    ada: str | None = None
    konut_payi: float | None = None
    payi_varsayilan: bool = False  # karma alanda konut payı belirtilmedi, %30 varsayıldı

    @property
    def konut_orani(self) -> float:
        if self.konut_payi is not None:
            return self.konut_payi
        return VARSAYILAN_KARMA_KONUT_PAYI if self.karma else 1.0

    @property
    def konut_alani_m2(self) -> float:
        """Konut sayılan alan: düz konutta adanın tamamı, karmada alan x konut payı."""
        return self.alan_m2 * self.konut_orani


def karma_konut_adasi(anahtar, fonksiyon, kod, deger, konut_payi_ham, alan_m2, bolge=None, ada=None):
    """Karma alanı KonutAdasi yapar (plan bilançosu ve NİP & DOP aynı kuralı kullanır, karar K6b).
    Yoğunluk: YogunlukDeger (> 0) kazanır; yoksa geçerli ``kod`` (KarmaKademe) kademesi. İkisi de yoksa
    None: nüfus 0 sayılır, ``karma_uyarisi`` ile bildirilir."""
    pozitif = kademe(None, deger)[0] > 0
    kod = str(kod) if kademe_gecerli(kod) and not pozitif else None
    if not pozitif and kod is None:
        return None
    oran, varsayilan = karma_konut_orani(konut_payi_ham)
    return KonutAdasi(anahtar, fonksiyon, kod, deger if pozitif else None, alan_m2, bolge, karma=True, ada=ada,
                      konut_payi=oran, payi_varsayilan=varsayilan)


@dataclass
class Bilanco:
    konut: list = field(default_factory=list)
    kullanim: dict = field(default_factory=dict)  # fonksiyon -> [alan m², adet]
    yol_m2: float = 0.0
    ic_yol_m2: float = 0.0
    donati_m2: float = 0.0
    plan_m2: float = 0.0
    uyarilar: list = field(default_factory=list)
    turler: dict = field(default_factory=dict)  # fonksiyon -> MPYY türü (Ek-2 eşleşmesi türle yapılır)

    @property
    def konut_m2(self):
        return sum(k.konut_alani_m2 for k in self.konut)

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
    """Brüt yapı alanı: her bölgedeki pay (donatı + iç yol, m²) o bölgedeki konut alanına oranla dağıtılır;
    nüfus = brüt alan (ha) x yoğunluk. ``pay_m2``: bölge -> m² (None: plan geneli).
    Karma alanın konut kısmı (alan x konut payı, boşsa %30) da konut gibi paya katılır ve pay alır (karar K6b;
    eski K6'da karma alan pay almazdı); yoğunluğu YogunlukDeger'den, o da yoksa KarmaKademe'den gelir.
    Adında kademe olmayan konut YogunlukDeger'le, o da yoksa orta kademeyle hesaplanır ve uyarılır (karar K8).
    Dönüş: konut adası olmayan bölgelerin dağıtılamayan payı (bölge -> m²)."""
    konut_bolge = {}
    for k in konutlar:
        konut_bolge[k.bolge] = konut_bolge.get(k.bolge, 0.0) + k.konut_alani_m2
    sahipsiz = {b: m2 for b, m2 in pay_m2.items() if m2 > 0 and konut_bolge.get(b, 0.0) <= 0}
    for k in konutlar:
        if k.duzeysiz and k.deger not in (None, "") and kademe(None, k.deger)[0] > 0:
            k.alt, k.ust, _u = kademe(None, k.deger)
            k.uyari = f"adında yoğunluk kademesi yok; YogunlukDeger ({_kisi_ha(k.alt)} kişi/ha) kullanıldı"
        elif k.duzeysiz:
            k.alt, k.ust, _u = kademe(k.kod)
            k.uyari = (f"adında yoğunluk kademesi yok; orta kademe ({kademe_araligi(k.kod)}) varsayıldı. "
                       "Kademeyi seçin ya da YogunlukDeger girin")
        else:
            k.alt, k.ust, k.uyari = kademe(k.kod, k.deger)
        konut = k.konut_alani_m2
        toplam = konut_bolge.get(k.bolge, 0.0)
        pay = pay_m2.get(k.bolge, 0.0)
        k.brut_m2 = konut * (1.0 + pay / toplam) if toplam > 0 else konut
        k.alt_nufus = k.brut_m2 / 10000.0 * k.alt
        k.ust_nufus = k.brut_m2 / 10000.0 * k.ust
        k.alt_nufus_konut = konut / 10000.0 * k.alt
        k.ust_nufus_konut = konut / 10000.0 * k.ust
    return sahipsiz


# ---------------------------------------------------------------------------
# Hedef nüfus için yoğunluk önerisi (saf; son bilançonun konut adalarından)
# ---------------------------------------------------------------------------
def kademe_slider_araligi(kod) -> tuple:
    """Kademenin yoğunluk girişi için pratik (en az, en çok) kişi/ha aralığı: seyrek 1-50; açık uçlu çok
    yüksek kademede alt sınırın iki katına dek (giriş kutusu daha yükseğine izin verir)."""
    alt, ust = YOGUNLUK_KADEMELERI.get(str(kod) if kod else "", (None, None))
    if alt is None and ust is None:
        return 0.0, 0.0
    if alt is None:
        return 1.0, float(ust)
    if ust is None:
        return float(alt), float(alt) * 2.0
    return float(alt), float(ust)


def hedef_yogunluk_onerisi(konutlar, hedef, sabitler=None) -> dict:
    """Plan nüfusu ``hedef`` olsun diye YogunlukDeger'i boş konut adalarına tek ortak ``t`` (0-1) ile kademelerinin
    içinde yoğunluk önerir: ``yoğunluk = en az + t x (en çok - en az)`` (``kademe_slider_araligi``), böylece
    Σ brüt x yoğunluk = hedef. ``konutlar``: son bilançonun KonutAdasi listesi (brüt alan dağıtılmış).
    ``sabitler``: yoğunluğu değişmeyecek adaların anahtarları; verilmezse YogunlukDeger'i (> 0) dolu olanlar. Sabit
    adalar kendi alt nüfuslarıyla (alt = üst = girilen değer) toplama girer.

    Dönüş: {"t", "ulasilabilir", "yon" ("alt"/"ust"/None), "hedef", "alt_toplam", "ust_toplam" (serbest adaların
    ulaşabileceği en az / en çok toplam nüfus, sabitler dahil), "fark" (ulaşılamıyorsa kişi), "sabit_nufus",
    "yogunluk" {anahtar: kişi/ha, tam sayıya yuvarlı}, "kademeler" {kod: kişi/ha}, "yuvarlanmis_nufus",
    "atlanan" (kademesi olmayan serbest ada sayısı)}. Serbest ada yoksa "yogunluk" boş."""
    if sabitler is None:
        sabit = {k.anahtar for k in konutlar if kademe(None, k.deger)[0] > 0}
    else:
        sabit = set(sabitler)
    sabit_nufus = sum(k.brut_m2 / 10000.0 * k.alt for k in konutlar if k.anahtar in sabit)
    serbest, atlanan = [], 0
    for k in konutlar:
        if k.anahtar in sabit:
            continue
        en_az, en_cok = kademe_slider_araligi(k.kod)
        if en_cok <= 0:
            atlanan += 1
            continue
        serbest.append((k, en_az, en_cok))
    alt = sabit_nufus + sum(k.brut_m2 / 10000.0 * a for k, a, _u in serbest)
    ust = sabit_nufus + sum(k.brut_m2 / 10000.0 * u for k, _a, u in serbest)
    sonuc = {"t": None, "ulasilabilir": False, "yon": None, "hedef": float(hedef), "alt_toplam": alt,
             "ust_toplam": ust, "fark": 0.0, "sabit_nufus": sabit_nufus, "yogunluk": {}, "kademeler": {},
             "yuvarlanmis_nufus": sabit_nufus, "atlanan": atlanan}
    if not serbest:
        sonuc["fark"] = float(hedef) - sabit_nufus
        return sonuc
    if hedef < alt:
        t, sonuc["yon"], sonuc["fark"] = 0.0, "alt", float(hedef) - alt
    elif hedef > ust:
        t, sonuc["yon"], sonuc["fark"] = 1.0, "ust", float(hedef) - ust
    else:
        t = (hedef - alt) / (ust - alt) if ust > alt else 0.0
        sonuc["ulasilabilir"] = True
    sonuc["t"] = t
    toplam = sabit_nufus
    for k, en_az, en_cok in serbest:
        d = min(max(round(en_az + t * (en_cok - en_az)), round(en_az)), round(en_cok))
        sonuc["yogunluk"][k.anahtar] = d
        if k.kod:
            sonuc["kademeler"][k.kod] = en_az + t * (en_cok - en_az)
        toplam += k.brut_m2 / 10000.0 * d
    sonuc["yuvarlanmis_nufus"] = toplam
    return sonuc


def oneri_metni(sonuc: dict) -> str:
    """``hedef_yogunluk_onerisi`` sonucunun kısa açıklaması."""
    if not sonuc["yogunluk"]:
        return "Yoğunluğu serbest konut adası yok (hepsinde YogunlukDeger dolu ya da kademe seçilmemiş)."
    parcalar = ", ".join(f"{kademe_adi(kod)} adalarda {_kisi_ha(round(d))} kişi/ha"
                         for kod, d in sorted(sonuc["kademeler"].items()))
    if sonuc["ulasilabilir"]:
        return f"Kademelerin %{round(sonuc['t'] * 100)} noktası: {parcalar}."
    fark = abs(round(sonuc["fark"]))
    alt_mi = sonuc["yon"] == "alt"
    sinir = sonuc["alt_toplam"] if alt_mi else sonuc["ust_toplam"]
    return (f"Hedef kademelerin içinde ulaşılamıyor: en {'az' if alt_mi else 'çok'} {_kisi_ha(round(sinir))} kişi "
            f"({'alt' if alt_mi else 'üst'} sınır), hedef {_kisi_ha(fark)} kişi {'altında' if alt_mi else 'üstünde'}. "
            f"En yakın öneri ({'alt' if alt_mi else 'üst'} sınır): {parcalar}.")


# ---------------------------------------------------------------------------
# Ada adlarıyla uyarılar (NİP & DOP ve plan bilançosu aynı metin)
# ---------------------------------------------------------------------------
KARMA_UYARISI = "Karma alanda YogunlukDeger ve KarmaKademe girilmedi; nüfus 0 sayıldı"
KARMA_PAY_UYARISI = "Karma alanda konut payı belirtilmedi, %30 varsayıldı (MPYY md. 21/10)"
EN_COK_ADA = 6  # bir uyarıda adı yazılan en çok ada


def ada_etiketi(f) -> str:
    """Uyarıda adanın adı: AdaNo doluysa "ada 12", değilse nesne kimliği ("nesne 7")."""
    i = f.fields().indexOf("AdaNo")
    v = f.attribute(i) if i >= 0 else None
    bos = v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")
    return f"nesne {f.id()}" if bos else f"ada {str(v).strip()}"


def ada_listesi(adlar) -> str:
    adlar = [a for a in adlar if a]
    if not adlar:
        return ""
    metin = ", ".join(adlar[:EN_COK_ADA])
    if len(adlar) > EN_COK_ADA:
        metin += f" ve {len(adlar) - EN_COK_ADA} ada daha"
    return metin


def ada_uyarilari(konutlar) -> list:
    """Nüfus taşıyan adaların uyarıları: aynı fonksiyon ve aynı uyarı bir satırda, adalar adlarıyla."""
    gruplar = {}
    for k in konutlar:
        if k.uyari:
            gruplar.setdefault((k.fonksiyon or "Konut alanı", k.uyari), []).append(k.ada)
    out = []
    for (fonksiyon, uyari), adalar in gruplar.items():
        liste = ada_listesi(adalar)
        out.append(f"{fonksiyon}: {uyari}" + (f" ({liste})" if liste else ""))
    return out


def _fonksiyon_adalari(cift) -> str:
    gruplar = {}
    for fonksiyon, ada in cift:
        gruplar.setdefault(fonksiyon, []).append(ada)
    parcalar = []
    for fonksiyon, adalar in gruplar.items():
        liste = ada_listesi(adalar)
        parcalar.append(f"{fonksiyon}" + (f" ({liste})" if liste else ""))
    return "; ".join(parcalar)


def karma_uyarisi(eksikler) -> str | None:
    """Yoğunluğu (YogunlukDeger, KarmaKademe) boş karma alanlar [(fonksiyon, ada adı)] -> tek uyarı (karar K6) ya
    da None. Çözüm önerisi: Plan Çiz sayfasındaki "Karma adalara yoğunluk ata" düğmesi."""
    if not eksikler:
        return None
    return (f"{KARMA_UYARISI}: {_fonksiyon_adalari(eksikler)}. Plan Çiz sayfasındaki \"Karma adalara yoğunluk ata\" "
            "düğmesiyle komşu konutun kademesini atayabilir ya da YogunlukDeger girebilirsiniz.")


def karma_pay_uyarisi(konutlar) -> str | None:
    """Konut payı belirtilmediği için %30 varsayılan karma adalar tek uyarıda (MPYY md. 21/10) ya da None."""
    varsayilan = [(k.fonksiyon or "Karma alan", k.ada) for k in konutlar if k.karma and k.payi_varsayilan]
    if not varsayilan:
        return None
    return f"{KARMA_PAY_UYARISI}: {_fonksiyon_adalari(varsayilan)}."


# ---------------------------------------------------------------------------
# QGIS: katmanlardan bilanço
# ---------------------------------------------------------------------------
def _olcer(katman, project):
    from qgis.core import QgsDistanceArea
    da = QgsDistanceArea()
    da.setSourceCrs(katman.crs(), project.transformContext())
    da.setEllipsoid(_elipsoit(project))
    return da


def _elipsoit(project) -> str:
    return project.ellipsoid() if project.ellipsoid() not in ("", "NONE") else "GRS80"


def _alan_imzasi(katman, project) -> tuple:
    """Elipsoit alanını belirleyen her şey: katmanın KRS'si, elipsoit ve projenin dönüşüm seçimleri."""
    islemler = ""
    with contextlib.suppress(Exception):
        islemler = repr(sorted(project.transformContext().coordinateOperations().items()))
    return "alan", katman.crs().toWkt(), _elipsoit(project), islemler


def _onama_siniri(project, krs):
    """Plan onama sınırı (PlanSiniri) nesnelerinin birleşimi, ``krs``'de; yoksa None. pafta._sinir_nesneleri ile
    aynı yerlerden, ama yalnız tür sütunuyla okunur (Kontrol sanal alanı hesaplanmaz)."""
    from qgis.core import QgsCoordinateTransform, QgsFeatureRequest, QgsGeometry

    from .nip_birlesik import birlesik_katman
    from .nip_workspace import find_mpyy_layer
    kaynaklar = []
    alan = birlesik_katman("alan", project)
    if alan is not None and alan.fields().indexFromName("mpyy_tur") >= 0:
        istek = QgsFeatureRequest().setFilterExpression("\"mpyy_tur\" = 'PlanSiniri'")
        istek.setSubsetOfAttributes(["mpyy_tur"], alan.fields())
        kaynaklar.append((alan, [f.geometry() for f in alan.getFeatures(istek) if f.hasGeometry()]))
    sinir = find_mpyy_layer("PlanSiniri", project)
    if sinir is not None and sinir is not alan:
        istek = QgsFeatureRequest().setSubsetOfAttributes([], sinir.fields())
        kaynaklar.append((sinir, [f.geometry() for f in sinir.getFeatures(istek) if f.hasGeometry()]))
    parcalar = []
    for katman, geomlar in kaynaklar:
        for g in geomlar:
            g = QgsGeometry(g)
            if katman.crs() != krs:
                g.transform(QgsCoordinateTransform(katman.crs(), krs, project))
            if not g.isEmpty():
                parcalar.append(g)
    return QgsGeometry.unaryUnion(parcalar) if parcalar else None


def _sinir_imzasi(sinir) -> str:
    """Plan onama sınırının geometri özeti ('' = sınır yok): sınır değişince yol platformu ölçüleri düşer."""
    if sinir is None:
        return ""
    return hashlib.blake2b(bytes(sinir.asWkb()), digest_size=20).hexdigest()


def _sinirda_alan(olcer, sinir):
    """Platform parçasının alanı; sınır varsa yalnız sınır içinde kalan kısmı (NİP & DOP'un
    measure_road_polygons'u ile aynı: yollari_sinirda_kes kapalıyken platform sınırın ~70 m dışına uzar)."""
    if sinir is None:
        return olcer.measureArea

    def olc(g):
        if sinir.contains(g):
            return olcer.measureArea(g)
        kesisim = g.intersection(sinir)
        if kesisim.isNull() or kesisim.isEmpty():
            kesisim = g.makeValid().intersection(sinir)
        return olcer.measureArea(kesisim) if not kesisim.isNull() and not kesisim.isEmpty() else 0.0
    return olc


def _bolge_imzasi(bolgeler) -> tuple:
    """Planlama birimlerinin (kimlik, geometri) özeti: birim katmanı değişince birim atamaları düşer."""
    ozet = hashlib.blake2b(digest_size=20)
    for anahtar, bg in bolgeler:
        ozet.update(repr(anahtar).encode("utf-8"))
        ozet.update(bytes(bg.asWkb()))
    return "bolge", ozet.hexdigest()


class _Olculer:
    """Nesne başına ölçü önbelleği: katman kimliği -> {imza: {fid: değer}}.

    Değer, nesnenin geometrisinden hesaplanır (elipsoit alanı, uzunluk, planlama birimi); geometrisiz
    nesnede None. Kayıt, nesnenin geometrisi değişince, nesne eklenip silinince düşer (kaydetmede yeni
    fid'ler featureAdded ile gelir); geri almada (rollBack) ve katman yeniden yüklenince (dataChanged)
    katmanın bütün kayıtları düşer. Tek adım geri almada (undo) bu düzenlemede geometrisi değişen nesnelerin
    kayıtları düşer: QGIS, sağlayıcıda geometrisi NULL olan nesneye verilen geometriyi geri alırken
    geometryChanged yaymaz. Öznitelikler her hesapta yeniden okunur, önbellekte tutulmaz. Bellek katmanı
    önbelleğe alınmaz: resmî şemanın ara katmanına sağlayıcıdan doğrudan yazılır, katman sinyal vermez.
    """

    def __init__(self):
        self._katmanlar = {}
        self._bagli = set()  # sinyallerine bağlanılmış katmanlar (önbellek boşaltılsa da bağlı kalır)

    def _tablolar(self, katman) -> dict:
        lid = katman.id()
        if lid not in self._bagli:
            self._bagli.add(lid)
            yigin = katman.undoStack()
            # Geri alma yığınının son konumu ve bu düzenlemede (kayda ya da geri almaya dek) geometrisi değişenler.
            oturum = {"konum": yigin.index() if yigin is not None else 0, "degisen": set()}

            def dus(fid, *_a, lid=lid):
                for tablo in self._katmanlar.get(lid, {}).values():
                    tablo.pop(fid, None)

            def geometri(fid, *_a, oturum=oturum):
                oturum["degisen"].add(fid)
                dus(fid)

            def degisenler_dussun(*_a, oturum=oturum):
                for fid in oturum["degisen"]:
                    dus(fid)

            def konum(yeni, oturum=oturum):
                if yeni < oturum["konum"]:  # geri alındı (yineleme ve yeni komut geometryChanged yayar)
                    degisenler_dussun()
                oturum["konum"] = yeni

            def oturum_bitti(*_a, oturum=oturum):
                oturum["degisen"].clear()
                oturum["konum"] = 0

            def temizle(*_a, lid=lid):
                self._katmanlar.pop(lid, None)

            def birak(lid=lid):
                self._katmanlar.pop(lid, None)
                self._bagli.discard(lid)

            katman.geometryChanged.connect(geometri)
            katman.featureAdded.connect(dus)
            katman.featureDeleted.connect(dus)
            if yigin is not None:
                yigin.indexChanged.connect(konum)
            katman.editCommandDestroyed.connect(degisenler_dussun)  # iptal edilen komut kendi içinde geri alınır
            katman.afterCommitChanges.connect(oturum_bitti)  # kayıtta geri alma yığını boşalır
            katman.afterRollBack.connect(temizle)
            katman.afterRollBack.connect(oturum_bitti)
            katman.dataChanged.connect(temizle)
            katman.willBeDeleted.connect(birak)
        return self._katmanlar.setdefault(lid, {})

    def soguk(self, katman, imza) -> bool:
        """Önbellekte bu ölçüden kayıt yok: çağıran nesneleri geometrileriyle okuyup ``geometriler``
        olarak verir (ikinci bir okuma olmaz)."""
        return katman.providerType() == "memory" or not self._katmanlar.get(katman.id(), {}).get(imza)

    def degerler(self, katman, fidler, imza, hesapla, geometriler=None) -> dict:
        """{fid: hesapla(geometri) ya da None}; önbellekte olmayanlar ölçülür. ``geometriler``
        ({fid: geometri ya da None}) verilmişse eksikler oradan, değilse katmandan fid ile okunur."""
        if katman.providerType() == "memory":
            tablo = {}
        else:
            tablolar = self._tablolar(katman)
            if imza not in tablolar:  # aynı türden eski imza (ör. değişen birim katmanı) bırakılır
                for eski in [i for i in tablolar if i[0] == imza[0]]:
                    del tablolar[eski]
            tablo = tablolar.setdefault(imza, {})
        eksik = [fid for fid in fidler if fid not in tablo]
        if eksik and geometriler is not None:
            for fid in eksik:
                if fid in geometriler:
                    g = geometriler[fid]
                    tablo[fid] = hesapla(g) if g is not None else None
            eksik = [fid for fid in eksik if fid not in tablo]
        if eksik:
            tablo.update(self._olc(katman, eksik, hesapla, toplam=len(fidler)))
        return tablo

    @staticmethod
    def _olc(katman, fidler, hesapla, toplam=None) -> dict:
        from qgis.core import QgsFeatureRequest
        istenen = set(fidler)
        istek = QgsFeatureRequest().setNoAttributes()
        if toplam is None or len(istenen) * 2 <= toplam:
            istek.setFilterFids(list(istenen))  # az nesne: fid ile; çoğu eksikse katman bir kez taranır
        return {f.id(): (hesapla(f.geometry()) if f.hasGeometry() else None)
                for f in katman.getFeatures(istek) if f.id() in istenen}

    def bosalt(self) -> None:
        self._katmanlar.clear()

    def kayit_sayisi(self, katman) -> int:
        return sum(len(t) for t in self._katmanlar.get(katman.id(), {}).values())


_OLCULER = _Olculer()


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


def _istek(geometrili: bool):
    """Okuma isteği: önbellek soğuksa geometriyle (tek okuma), değilse geometrisiz. Sütunlar sonra
    verilir: setFlags bütün bayrakları değiştirir, önce verilen SubsetOfAttributes'ı silerdi."""
    from qgis.core import QgsFeatureRequest
    istek = QgsFeatureRequest()
    if not geometrili:
        istek.setFlags(QgsFeatureRequest.Flag.NoGeometry)
    return istek


def _birimler(bolge_katmani, krs, project) -> list:
    """Planlama birimleri [(fid, geometri)] verilen KRS'de."""
    from qgis.core import QgsCoordinateTransform, QgsGeometry
    if bolge_katmani is None:
        return []
    don = QgsCoordinateTransform(bolge_katmani.crs(), krs, project)
    out = []
    for bf in bolge_katmani.getFeatures():
        if bf.hasGeometry():
            bg = QgsGeometry(bf.geometry())
            bg.transform(don)
            out.append((bf.id(), bg))
    return out


def plan_bilancosu(project=None, bolge_katmani=None, ic_yol_siniflari=IC_YOL_SINIFLARI,
                   donati_dahil: bool = True, yol_dahil: bool = True) -> Bilanco:
    """Projedeki MPYY planından bilanço. Alanlar elipsoit üzerinde (m²).

    Nesneler önce geometrisiz ve yalnız kayıtlı sütunlarla okunur (Kontrol ve öbür ifade alanları
    hesaplanmaz); alan, uzunluk ve birim ataması _OLCULER önbelleğinden gelir, yalnız değişen nesneler
    yeniden ölçülür. Toplamlar eskisi gibi nesne sırasıyla yapılır: sonuç baştan hesapla aynıdır."""
    from qgis.core import QgsProject

    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    from . import plan_araclari as pa
    from .kullanim_sinifi import karma_mi, konut_kademesi
    from .mpyy_road import _alt
    from .nip_checks import _is_expression_origin
    from .nip_workspace import MPYY_TYPE_PROPERTY
    project = project or QgsProject.instance()
    b = Bilanco()
    katmanlar = pa.ada_katmanlari(project)
    if not katmanlar:
        raise ValueError("Projede MPYY ada katmanı yok: birleşik ya da resmî NİP veritabanını yükleyin.")
    pay = {}
    donati = {}  # (fonksiyon, tür) -> yerel donatı mı (aynı kullanım bu hesapta bir kez sınıflanır)
    karma = {}  # (fonksiyon, tür) -> karma alan mı
    karma_eksik = []  # YogunlukDeger'i boş karma alanlar [(fonksiyon, ada adı)]
    for katman in katmanlar:
        da = _olcer(katman, project)
        bolgeler = _birimler(bolge_katmani, katman.crs(), project)
        alanlar = katman.fields()
        okunan = [i for i in range(alanlar.count()) if not _is_expression_origin(alanlar.fieldOrigin(i))]
        katman_turu = katman.customProperty(MPYY_TYPE_PROPERTY)
        imza = _alan_imzasi(katman, project)
        b_imza = _bolge_imzasi(bolgeler) if bolgeler else None
        soguk = _OLCULER.soguk(_alt(katman), imza) or (b_imza is not None and _OLCULER.soguk(_alt(katman), b_imza))
        adalar = [f for f in katman.getFeatures(_istek(soguk).setSubsetOfAttributes(okunan)) if pa._ada_mi(katman, f)]
        fidler = [f.id() for f in adalar]
        geometriler = {f.id(): (f.geometry() if f.hasGeometry() else None) for f in adalar} if soguk else None
        olcu = _OLCULER.degerler(_alt(katman), fidler, imza, da.measureArea, geometriler)
        if bolgeler:
            birim = _OLCULER.degerler(_alt(katman), fidler, b_imza,
                                      lambda g, bolgeler=bolgeler: _bolge_bul(bolgeler, g), geometriler)
        for f in adalar:
            alan = olcu.get(f.id())
            if alan is None:  # geometrisiz nesne
                continue
            fonksiyon = pa.ada_fonksiyonu(katman, f) or "FONKSİYONU SEÇİLMEMİŞ"
            kayit = b.kullanim.setdefault(fonksiyon, [0.0, 0])
            kayit[0] += alan
            kayit[1] += 1
            tur = f.attribute(alanlar.indexOf("mpyy_tur")) if alanlar.indexOf("mpyy_tur") >= 0 else katman_turu
            tur = None if pa._bos(tur) else str(tur)
            if tur and fonksiyon not in b.turler:
                b.turler[fonksiyon] = tur
            bolge = birim.get(f.id()) if bolgeler else None
            kavsak = alanlar.indexOf(pa.KAVSAK_ALANI) >= 0 and not pa._bos(f.attribute(alanlar.indexOf(pa.KAVSAK_ALANI)))
            i_deger = alanlar.indexOf("YogunlukDeger")
            deger = f.attribute(i_deger) if i_deger >= 0 else None
            deger = None if pa._bos(deger) else deger
            if (fonksiyon, tur) not in karma:
                karma[(fonksiyon, tur)] = tur not in KONUT_TURLERI and karma_mi(fonksiyon, tur)
            if tur in KONUT_TURLERI:
                i_kod = alanlar.indexOf(KONUT_TURLERI[tur])
                kod = f.attribute(i_kod) if i_kod >= 0 else None
                kod = None if pa._bos(kod) else str(kod)
                duzeysiz = False
                if i_kod < 0:
                    # Kod sütunu olmayan katman: kademe NİP & DOP'taki gibi adından, yoksa orta (karar K8)
                    kk = konut_kademesi(fonksiyon, tur)
                    kod, duzeysiz = kk.kod, kk.duzeysiz
                b.konut.append(KonutAdasi((_alt(katman).id(), f.id()), fonksiyon, kod, deger, alan, bolge,
                                          duzeysiz=duzeysiz, ada=ada_etiketi(f)))
            elif karma[(fonksiyon, tur)]:
                # K6b: karma alanın konut payı (KonutPayi, boşsa %30) konut gibi pay alır; yoğunluk YogunlukDeger,
                # o da yoksa KarmaKademe; ikisi de boşsa nüfus 0 ve adlarıyla uyarılır.
                i_kk, i_kp = alanlar.indexOf(KARMA_KADEME_ALANI), alanlar.indexOf(KARMA_PAY_ALANI)
                kk = f.attribute(i_kk) if i_kk >= 0 else None
                kp = f.attribute(i_kp) if i_kp >= 0 else None
                ka = karma_konut_adasi((_alt(katman).id(), f.id()), fonksiyon, None if pa._bos(kk) else str(kk),
                                       deger, None if pa._bos(kp) else kp, alan, bolge, ada_etiketi(f))
                if ka is not None:
                    b.konut.append(ka)
                else:
                    karma_eksik.append((fonksiyon, ada_etiketi(f)))
            elif kavsak:
                b.ic_yol_m2 += alan
                if yol_dahil:
                    pay[bolge] = pay.get(bolge, 0.0) + alan
            elif donati_dahil:
                if (fonksiyon, tur) not in donati:
                    donati[(fonksiyon, tur)] = yerel_donati_mi(fonksiyon, tur)
                if donati[(fonksiyon, tur)]:
                    b.donati_m2 += alan
                    pay[bolge] = pay.get(bolge, 0.0) + alan
    # Yollar: platform alanı, yol sınıflarına aksların uzunluk x genişlik payıyla bölünür.
    yollar, eksik = MpyyYolCizimAraci.katmanlari_bul()
    if eksik and yol_dahil:
        b.uyarilar.append("Yol katmanları (DigerYolNesneleri, Yolorta) bulunamadı: iç yol payı brüt yapı "
                          "alanına katılmadı, nüfus eksik çıkabilir.")
    if not eksik:
        diger, yolorta = yollar["DigerYolNesneleri"], yollar["Yolorta"]
        da = _olcer(_alt(diger), project)
        # Plan onama sınırı varsa platform sınırda kırpılır (NİP & DOP ile aynı nüfus); önbellek sınıra bağlıdır.
        sinir = _onama_siniri(project, _alt(diger).crs())
        # Ayrı imza türü: adaların "alan" kayıtlarıyla aynı katmanda durur, biri ötekini düşürmez.
        imza = ("yol_alan",) + _alan_imzasi(_alt(diger), project)[1:] + (_sinir_imzasi(sinir),)
        soguk = _OLCULER.soguk(_alt(diger), imza)
        parcalar = list(diger.getFeatures(_istek(soguk).setNoAttributes()))
        geometriler = {f.id(): (f.geometry() if f.hasGeometry() else None) for f in parcalar} if soguk else None
        parcalar = [f.id() for f in parcalar]
        olcu = _OLCULER.degerler(_alt(diger), parcalar, imza, _sinirda_alan(da, sinir), geometriler)
        b.yol_m2 = sum(olcu[fid] for fid in parcalar if olcu.get(fid) is not None)
        agirlik = {}
        tipsiz = 0
        yol_bolgeleri = _birimler(bolge_katmani, _alt(yolorta).crs(), project)
        b_imza = _bolge_imzasi(yol_bolgeleri) if yol_bolgeleri else None
        soguk = _OLCULER.soguk(_alt(yolorta), ("uzunluk",)) or (
            b_imza is not None and _OLCULER.soguk(_alt(yolorta), b_imza))
        # Yalnız genişlik ve tip okunur: bütün sütunlar Kontrol sanal alanını hesaplatır.
        y_alanlar = yolorta.fields()
        istek = _istek(soguk).setSubsetOfAttributes(
            [a for a in ("YolGenisligi", "YolTip", "mpyy_tur") if y_alanlar.indexOf(a) >= 0], y_alanlar)
        akslar = list(yolorta.getFeatures(istek))
        fidler = [f.id() for f in akslar]
        geometriler = {f.id(): (f.geometry() if f.hasGeometry() else None) for f in akslar} if soguk else None
        uzunluk = _OLCULER.degerler(_alt(yolorta), fidler, ("uzunluk",), lambda g: g.length(), geometriler)
        if yol_bolgeleri:
            birim = _OLCULER.degerler(_alt(yolorta), fidler, b_imza,
                                      lambda g, bolgeler=yol_bolgeleri: _bolge_bul(bolgeler, g), geometriler)
        for f in akslar:
            if uzunluk.get(f.id()) is None:  # geometrisiz aks
                continue
            try:
                w = float(f["YolGenisligi"] or 0.0)
            except (KeyError, TypeError, ValueError):
                w = 0.0
            if f.fields().indexOf("YolTip") >= 0 and not pa._bos(f["YolTip"]):
                tip = str(f["YolTip"])
            else:
                tip, tipsiz = "2DereceYol", tipsiz + 1
            bolge = birim.get(f.id()) if yol_bolgeleri else None
            agirlik.setdefault(bolge, {}).setdefault(tip, 0.0)
            agirlik[bolge][tip] += uzunluk[f.id()] * w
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
    toplam_pay, kayip_pay = sum(v for v in pay.values() if v > 0), sum(sahipsiz.values())
    if bolge_katmani is not None and toplam_pay > 0 and kayip_pay > toplam_pay * SAHIPSIZ_PAY_ESIGI:
        # Poligon katmanı planlama birimi değilse (plan katmanı gibi) her nesne ayrı birim sayılır: pay kaybolur.
        b.uyarilar.append(
            f"Seçilen '{bolge_katmani.name()}' katmanındaki birimlerin çoğunda konut adası yok: donatı ve yol "
            f"payının %{kayip_pay / toplam_pay * 100:.0f}'i ({kayip_pay / 10000:.2f} ha) hiçbir konuta dağıtılmadı, "
            "nüfus eksik çıkar. Birimler konut adalarını kapsamıyor ya da bu katman planlama birimi katmanı değil: "
            "'Planlama birimleri' katmanını seçin ya da planlama birimi kutusunu boş bırakın (plan geneli).")
        sahipsiz = {}
    for bolge, m2 in sahipsiz.items():
        yer = "planlama birimlerinin dışında" if bolge is None else f"{bolge} numaralı planlama biriminde"
        b.uyarilar.append(f"{yer} konut adası yok: {m2 / 10000:.2f} ha donatı ve yol payı hiçbir konuta dağıtılmadı")
    b.plan_m2 = sum(v[0] for v in b.kullanim.values())
    b.uyarilar.extend(ada_uyarilari(b.konut))
    if karma_eksik:
        b.uyarilar.append(karma_uyarisi(karma_eksik))
    if karma_pay_uyarisi(b.konut):
        b.uyarilar.append(karma_pay_uyarisi(b.konut))
    b.uyarilar = sorted(set(b.uyarilar))
    return b


def ek2_ozeti(b: Bilanco, nufus: int | None = None, eslesmeler=None, grup_nufusu: int | None = None) -> list:
    """Planın NİP kademesi Ek-2 tablosu (üst nüfusla): [(kategori adı, alan, ihtiyaç, fark)].

    Ek-2 nüfus grubu ilçe projeksiyon nüfusundan seçilir (EK-2 Açıklama 1, karar K4; NİP & DOP ve Ek-2
    Kıyas ile aynı grup): ``grup_nufusu`` verilmezse projede saklanan ilçe projeksiyon nüfusu, o da
    girilmemişse plan nüfusu."""
    from .ek2_kiyas import Senaryo, ilce_projeksiyon_nufusu, nip_tablosu
    nufus = int(round(nufus if nufus is not None else b.ust_nufus))
    if grup_nufusu is None:
        grup_nufusu = ilce_projeksiyon_nufusu()
    alanlar = []
    for fonksiyon, (alan, _adet) in b.kullanim.items():
        alanlar.append((fonksiyon, alan))
    s = Senaryo("plan", "Plan", nufus, alanlar, grup_nufusu=grup_nufusu, turler=dict(b.turler))
    out = []
    for r in nip_tablosu([s], eslesmeler):
        if r["tur"] == "toplam" or "hucreler" not in r:
            continue
        h = r["hucreler"][0]
        out.append((r["ad"], h["alan_m2"], h["ihtiyac_m2"], h["fark_m2"]))
    return out


# ---------------------------------------------------------------------------
# Genel otopark: plandaki alan ve varsayıma dayalı tahmini ihtiyaç (yasal standart değildir)
# ---------------------------------------------------------------------------
# Mevzuat: Otopark Yönetmeliği (RG 22.02.2018/30340; son değişiklik RG 27.12.2025/33120) md. 3(1)(e) ve md. 6:
# bölge ve genel otoparklar şehrin "mevcut ve gelecekteki şartları ile ihtiyaçları" dikkate alınarak imar
# planlarıyla belirlenir; yönetmelik plan nüfusuna bağlı bir alan standardı (m²/kişi) vermez. Ek-1'in otopark
# miktarları yapı ve parsel ölçeğindedir (bağımsız bölüm, inşaat alanı). MPYY Ek-2'de teknik altyapı standardı
# "yol ve otopark hariç"tir. Bu yüzden ihtiyaç burada açık bir varsayımla tahmin edilir: araç sahipliği x genel
# otoparkta karşılanacak pay x birim park alanı (Otopark Yönetmeliği md. 4(1)(ç): binek otosu için manevra dahil
# en az 20 m²). Değerler QgsSettings "pln3113_nip/otopark/<ad>" altında, panelden değiştirilir. NİP & DOP'a girmez.
OTOPARK_AYAR_KOKU = "pln3113_nip/otopark/"
OTOPARK_VARSAYILANLARI = {
    "arac_sahipligi": 200.0,      # otomobil / 1000 kişi (TÜİK motorlu kara taşıtları, Türkiye ortalamasına yakın)
    "genel_pay": 15.0,            # %: plan nüfusunun otomobillerinden genel otoparkta karşılanacak pay
    "birim_alan": 20.0,           # m² / araç, manevra dahil (Otopark Yönetmeliği md. 4(1)(ç) alt sınırı)
    "merkez_arac_ha": 0.0,        # araç / ha ticaret ve merkez alanı (ziyaretçi); 0: sayılmaz
}
OTOPARK_ETIKETLERI = {
    "arac_sahipligi": ("Araç sahipliği", "otomobil / 1000 kişi"),
    "genel_pay": ("Genel otoparkta karşılanan pay", "%"),
    "birim_alan": ("Birim park alanı (manevra dahil)", "m² / araç"),
    "merkez_arac_ha": ("Ticaret ve merkez alanı ek ihtiyacı", "araç / ha"),
}
OTOPARK_KAYNAK = ("Otopark Yönetmeliği (RG 22.02.2018/30340) md. 3(1)(e) ve md. 6: bölge ve genel otoparklar ihtiyaca "
                  "göre imar planlarıyla belirlenir, plan nüfusuna bağlı yasal bir alan standardı yoktur. md. 4(1)(ç): "
                  "binek otosu birim park alanı manevra dahil en az 20 m². MPYY Ek-2 teknik altyapı standardı yol ve "
                  "otopark hariçtir. Tahmin, plancının değiştirebileceği varsayımlara dayanır; yasal gereklilik değildir.")


def otopark_ayari(ham: dict | None = None) -> dict:
    """Varsayımlar: ``ham`` (ya da varsayılanlar) okunamayan ya da eksi değerde varsayılana döner; pay 0-100."""
    out = {}
    for ad, varsayilan in OTOPARK_VARSAYILANLARI.items():
        d, _bozuk = _sayi_mi((ham or {}).get(ad, varsayilan))
        out[ad] = d if d is not None and d >= 0 else float(varsayilan)
    out["genel_pay"] = min(out["genel_pay"], 100.0)
    return out


def otopark_ayarlari() -> dict:
    """QgsSettings'ten okunan varsayımlar (QGIS gerekir)."""
    from qgis.core import QgsSettings
    ayar = QgsSettings()
    return otopark_ayari({ad: ayar.value(OTOPARK_AYAR_KOKU + ad, v) for ad, v in OTOPARK_VARSAYILANLARI.items()})


def otopark_ayarlarini_kaydet(degerler: dict) -> dict:
    from qgis.core import QgsSettings
    temiz = otopark_ayari(degerler)
    ayar = QgsSettings()
    for ad, v in temiz.items():
        ayar.setValue(OTOPARK_AYAR_KOKU + ad, v)
    return temiz


def otopark_alani_mi(fonksiyon) -> bool:
    """Genel otopark ya da katlı otopark alanı (fonksiyon adında OTOPARK; makine parkı değil)."""
    from .tire_constants import norm_tr
    return "OTOPARK" in norm_tr(str(fonksiyon or ""))


def merkez_alani_mi(fonksiyon, tur=None) -> bool:
    """Ticaret ve merkez alanı (KentselCalisma içinde TİCARET ya da MERKEZ geçen fonksiyonlar)."""
    from .tire_constants import norm_tr
    if tur is not None and tur != "KentselCalisma":
        return False
    ad = norm_tr(str(fonksiyon or ""))
    return "TICARET" in ad or "MERKEZ" in ad


def otopark_ozeti(b: Bilanco, nufus: float | None = None, ayar: dict | None = None) -> dict:
    """Plan otopark alanı ve varsayıma dayalı genel otopark ihtiyacı (saf).

    İhtiyaç (araç) = nüfus x araç sahipliği / 1000 x pay / 100 + ticaret-merkez alanı (ha) x araç/ha;
    ihtiyaç (m²) = araç x birim park alanı. ``nufus`` verilmezse bilançonun üst nüfusu. Dönüş: {"plan_m2",
    "ihtiyac_m2", "fark_m2", "arac", "nufus", "merkez_m2", "m2_kisi", "ayar", "fonksiyonlar"}."""
    a = otopark_ayari(ayar)
    nufus = float(b.ust_nufus if nufus is None else nufus)
    plan_m2, merkez_m2, fonksiyonlar = 0.0, 0.0, []
    for fonksiyon, (alan, _adet) in b.kullanim.items():
        if otopark_alani_mi(fonksiyon):
            plan_m2 += alan
            fonksiyonlar.append(fonksiyon)
        elif merkez_alani_mi(fonksiyon, b.turler.get(fonksiyon)):
            merkez_m2 += alan
    arac = nufus * a["arac_sahipligi"] / 1000.0 * a["genel_pay"] / 100.0 + merkez_m2 / 10000.0 * a["merkez_arac_ha"]
    ihtiyac = arac * a["birim_alan"]
    return {"plan_m2": plan_m2, "ihtiyac_m2": ihtiyac, "fark_m2": plan_m2 - ihtiyac, "arac": arac, "nufus": nufus,
            "merkez_m2": merkez_m2, "m2_kisi": ihtiyac / nufus if nufus > 0 else 0.0, "ayar": a,
            "fonksiyonlar": sorted(fonksiyonlar)}


def otopark_varsayim_metni(a: dict) -> str:
    """Varsayımların kısa metni: "200 otomobil/1000 kişi, genel otoparkta karşılanan pay %15, 20 m²/araç"."""
    a = otopark_ayari(a)
    metin = (f"{_kisa(a['arac_sahipligi'])} otomobil/1000 kişi, genel otoparkta karşılanan pay %{_kisa(a['genel_pay'])}, "
             f"{_kisa(a['birim_alan'])} m²/araç")
    if a["merkez_arac_ha"] > 0:
        metin += f", ticaret ve merkez alanında {_kisa(a['merkez_arac_ha'])} araç/ha"
    return metin


def otopark_metni(oz: dict) -> str:
    """Panel satırı: plandaki alan, tahmini ihtiyaç ve varsayım (yasal standart olmadığı açıkça)."""
    from .arayuz import sayi
    durum = "karşılıyor" if oz["fark_m2"] >= 0 else f"{sayi(-oz['fark_m2'])} m² eksik"
    return (f"Genel otopark: planda {sayi(oz['plan_m2'])} m², tahmini ihtiyaç {sayi(oz['ihtiyac_m2'])} m² "
            f"({sayi(oz['arac'])} araç; {durum}). Varsayım, yasal standart değil: {otopark_varsayim_metni(oz['ayar'])}.")


def rapor_yaz(yol: str, b: Bilanco, ek2: list, otopark: dict | None = None) -> str:
    """Plan açıklama raporu tabloları (Excel; openpyxl yoksa CSV): arazi kullanımı, nüfus, Ek-2 ve genel otopark
    (varsayıma dayalı tahmin; ``otopark`` verilmezse varsayılan varsayımlarla ``otopark_ozeti``)."""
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
            oz = otopark if otopark is not None else otopark_ozeti(b)
            w.writerow([])
            w.writerow(["Genel otopark (varsayım)", "Plan (m²)", "Tahmini ihtiyaç (m²)", "Varsayım"])
            w.writerow(["", round(oz["plan_m2"]), round(oz["ihtiyac_m2"]), otopark_varsayim_metni(oz["ayar"])])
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
    ws2.append(["Konut alanı", "Alt yoğunluk (kişi/ha)", "Üst yoğunluk (kişi/ha)", "Konut payı (%)", "Konut alanı (ha)",
                "Brüt yapı alanı (ha)", "Alt nüfus", "Üst nüfus", "Alt nüfus (yalnız konut alanı)",
                "Üst nüfus (yalnız konut alanı)", "Not"])
    for k in sorted(b.konut, key=lambda k: (k.fonksiyon, -k.alan_m2)):
        pay = round(100 * k.konut_orani, 1) if k.karma else None  # karma alanda konut payı
        notlar = "; ".join(x for x in (k.uyari, "konut payı belirtilmedi, %30 varsayıldı (MPYY md. 21/10)"
                                       if k.karma and k.payi_varsayilan else None) if x)
        ws2.append([k.fonksiyon, k.alt, k.ust, pay, round(k.konut_alani_m2 / 10000, 3), round(k.brut_m2 / 10000, 3),
                    round(k.alt_nufus), round(k.ust_nufus), round(k.alt_nufus_konut), round(k.ust_nufus_konut),
                    notlar])
    ws2.append(["TOPLAM", None, None, None, round(b.konut_m2 / 10000, 3), round(b.brut_m2 / 10000, 3),
                round(b.alt_nufus), round(b.ust_nufus), round(b.alt_nufus_konut), round(b.ust_nufus_konut), ""])
    ws3 = wb.create_sheet("Ek-2 (NİP)")
    ws3.append(["Kullanım", "Alan (m²)", "İhtiyaç (m²)", "Fark (m²)"])
    for ad, alan, ihtiyac, fark in ek2:
        ws3.append([ad, round(alan), round(ihtiyac), round(fark)])
    for sayfa in (ws, ws2, ws3):
        for c in sayfa[1]:
            c.font = kalin
        sayfa.column_dimensions["A"].width = 52
    oz = otopark if otopark is not None else otopark_ozeti(b)
    ws4 = wb.create_sheet("Otopark (varsayım)")
    ws4.append(["Genel otopark", "Değer", "Birim"])
    ws4.append(["Plandaki otopark alanı", round(oz["plan_m2"]), "m²"])
    ws4.append(["Tahmini ihtiyaç", round(oz["ihtiyac_m2"]), "m²"])
    ws4.append(["Fark (plan - ihtiyaç)", round(oz["fark_m2"]), "m²"])
    ws4.append(["Tahmini araç", round(oz["arac"]), "araç"])
    ws4.append(["Nüfus (üst)", round(oz["nufus"]), "kişi"])
    ws4.append(["Kişi başı ihtiyaç", round(oz["m2_kisi"], 2), "m² / kişi"])
    ws4.append(["Ticaret ve merkez alanı", round(oz["merkez_m2"]), "m²"])
    ws4.append([])
    ws4.append(["Varsayımlar (panelden değiştirilir)", None, None])
    for ad, (etiket, birim) in OTOPARK_ETIKETLERI.items():
        ws4.append([etiket, oz["ayar"][ad], birim])
    ws4.append([])
    ws4.append(["Kaynak ve not", OTOPARK_KAYNAK, None])
    ws4.append(["Sayılan fonksiyonlar", ", ".join(oz["fonksiyonlar"]) or "-", None])
    ws4["A11"].font = kalin
    ws4.column_dimensions["A"].width = 44
    ws4.column_dimensions["B"].width = 16
    for c in ws4[1]:
        c.font = kalin
    if not yol.lower().endswith(".xlsx"):
        yol += ".xlsx"
    wb.save(yol)
    return yol
