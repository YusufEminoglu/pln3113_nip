# -*- coding: utf-8 -*-
"""Ada künyesi (İrdeleme "ada_kunyesi") için QGIS'siz hesaplar ve varsayım katsayıları.

Her ada için tek satır: nüfus (YogunlukDeger'e göre; boşsa kademe ortası), istihdam ve yolculuk (NİP & DOP ile aynı
işlevler: nip_calculator.ada_istihdam, ada_yolculuk), DOP sınıfı (nip_calculator.ada_dop_sinifi), brüt yapı alanına
girip girmediği ve konut adasına düşen donatı ve yol payı (plan_bilancosu.dagit ile aynı), meri plana ve fiziki
mevcut duruma göre nüfus artışı, okul çağı nüfusu, su, atık su ve katı atık ihtiyacı, tahmini otomobil ve genel
otopark ihtiyacı (plan bilançosu otopark varsayımları) ve taşıt emisyonu.

Nüfus ve formüller mevzuattan ya da eklentinin mevcut hesaplarından gelir. Su, atık su, katı atık ve emisyon
katsayıları mevzuatta sabit olmayan literatür değerleridir: Ayarlar'dan değişir, her çıktıda kaynağıyla yazılır.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Varsayım katsayıları (literatür değeri; kaynakları KAYNAKLAR'da)
# ---------------------------------------------------------------------------
KUNYE_VARSAYILANLARI = {
    "su_l_kisi_gun": 120.0,          # içme ve kullanma suyu, l/kişi/gün (net, kayıpsız)
    "atiksu_orani": 0.80,            # atık su / su
    "kati_atik_kg_kisi_gun": 1.09,   # belediye katı atığı, kg/kişi/gün
    "yolculuk_km": 10.0,             # ortalama kentiçi otomobil yolculuğu, km
    "co2_g_km": 182.0,               # otomobil CO2, g/taşıt-km (Türkiye filosu, türetilmiş)
    "nox_g_km": 0.41,                # otomobil NOx, g/taşıt-km (türetilmiş)
    "pm_g_km": 0.016,                # otomobil egzoz PM, g/taşıt-km (türetilmiş)
}
KUNYE_ETIKETLERI = {
    "su_l_kisi_gun": ("Su ihtiyacı", "l/kişi/gün"),
    "atiksu_orani": ("Atık su / su oranı", ""),
    "kati_atik_kg_kisi_gun": ("Katı atık", "kg/kişi/gün"),
    "yolculuk_km": ("Ortalama otomobil yolculuğu", "km"),
    "co2_g_km": ("Otomobil CO2 salımı", "g/taşıt-km"),
    "nox_g_km": ("Otomobil NOx salımı", "g/taşıt-km"),
    "pm_g_km": ("Otomobil PM2,5 salımı (egzoz)", "g/taşıt-km"),
}
# Kaynaklar (16 Aralık 2026 literatür taraması). EMEP/EEA Tier 1 katsayıları yakıt kg'ı başınadır; g/km değerleri
# Tablo 3-15'teki tipik yakıt tüketimiyle (benzin 61,9, dizel 56,8, LPG 58,1 g/km) ve TÜİK 2024 sonu otomobil
# filosuyla (dizel yüzde 34,1, LPG 31,9, benzin 30,2, hibrit 2,4 benzin sayıldı, elektrikli 1,1 sıfır) türetilmiştir.
KAYNAKLAR = {
    "su_l_kisi_gun": "İller Bankası 2013, İçmesuyu Tesisleri ... Teknik Şartname, md. 4.5.1, Tablo 4.2: nüfusu 100 "
                     "binin üstünde 120-140, 50-100 bin 100-120, 50 binin altında 80-100",
    "atiksu_orani": "uygulamada yaygın oran, birincil kaynağı doğrulanmadı; Atıksu Arıtma Tesisleri Teknik Usuller "
                    "Tebliği (2010) Tablo 2.1 nüfusa göre 80-100 l/kişi/gün verir",
    "kati_atik_kg_kisi_gun": "TÜİK, Atık İstatistikleri 2024 (2022: 1,03)",
    "yolculuk_km": "JICA ve İBB 2009, İstanbul Ulaşım Ana Planı Ara Rapor, Tablo 12.3.2: otomobil 10,1 km (2006); "
                   "2023 senaryolarında 13,3-16,5",
    "co2_g_km": "EMEP/EEA Guidebook 2023 (2026 güncellemesi), 1.A.3.b, Tablo 3-12 ve 3-15, Türkiye filosuyla türetildi; "
                "yeni AB otomobilleri 2023 ortalaması 106,6",
    "nox_g_km": "EMEP/EEA Guidebook 2023 (2026 güncellemesi), 1.A.3.b, Tablo 3-6 ve 3-15, Türkiye filosuyla türetildi",
    "pm_g_km": "EMEP/EEA Guidebook 2023 (2026 güncellemesi), 1.A.3.b, Tablo 3-6 ve 3-15, Türkiye filosuyla türetildi",
}
UYARI_ONEKI = "Mevzuatta sabit değil; literatür değeri"

# DOP sınıfı kısa adları (nip_calculator / kullanim_sinifi türleri)
_DOP_ADLARI = {"DOP İÇİ - KAMU (KESİNTİ)": "kamu (kesinti)", "DOP İÇİ - ÖZEL (TAHSİS)": "özel (tahsis)",
               "DOP DIŞI (HARİÇ)": "harice", "FONKSİYONSUZ (HESAP DIŞI)": "fonksiyonsuz"}

# Brüt yapı alanı bileşenleri (plan_bilancosu.plan_bilancosu sınıflamasıyla aynı)
BRUT_KONUT = "konut"
BRUT_KARMA = "karma (konut payı)"
BRUT_DONATI = "yerel donatı payı"
BRUT_KAVSAK = "iç yol (kavşak adası)"
BRUT_YOK = "girmez"
BRUT_BILESENLERI = (BRUT_KONUT, BRUT_KARMA, BRUT_DONATI, BRUT_KAVSAK, BRUT_YOK)


def kunye_ayari(ham: dict | None = None) -> dict:
    """Katsayılar: ``ham`` (ya da varsayılanlar); okunamayan ya da sıfır ve altı değer varsayılana döner."""
    out = {}
    for ad, varsayilan in KUNYE_VARSAYILANLARI.items():
        try:
            v = float((ham or {}).get(ad, varsayilan))
        except (TypeError, ValueError):
            v = varsayilan
        out[ad] = v if v > 0 else varsayilan
    return out


def ada_nufusu(brut_m2: float, alt: float, ust: float, deger_gecerli: bool) -> tuple:
    """(nüfus, kaynak): brüt yapı alanı (ha) x yoğunluk. YogunlukDeger geçerliyse (``alt == ust == değer``) odur;
    boşsa kademe aralığının ortası ((alt + üst) / 2) ve kaynak "kademe ortası" olur (uyarılır)."""
    ha = max(0.0, float(brut_m2)) / 1e4
    if deger_gecerli:
        return ha * float(ust), "YogunlukDeger"
    return ha * (float(alt) + float(ust)) / 2.0, "kademe ortası"


def kendi_paylari(brut_m2: float, konut_m2: float, donati_m2: float, ic_yol_m2: float) -> tuple:
    """Konut adasına düşen (donatı payı, iç yol payı) m²: brüt - konut alanı, plandaki yerel donatı ve iç yol
    payının oranıyla bölünür (plan_bilancosu.dagit tek bölgede bu oranla dağıtır)."""
    pay = max(0.0, float(brut_m2) - float(konut_m2))
    toplam = max(0.0, float(donati_m2)) + max(0.0, float(ic_yol_m2))
    if pay <= 0 or toplam <= 0:
        return 0.0, 0.0
    d = pay * max(0.0, float(donati_m2)) / toplam
    return d, pay - d


def dop_sinifi_adi(dop_turu: str, taninmadi: bool = False) -> str:
    ad = _DOP_ADLARI.get(dop_turu, dop_turu.lower() if dop_turu else "")
    return ad + (" (ad tanınmadı, kamu sayıldı)" if taninmadi else "")


def dop_girer_mi(dop_durumu: str, dop_turu: str) -> bool:
    """DOP esas alanına girer mi: DOP içi ve fonksiyonu seçilmiş (fonksiyonsuz ada esas alandan düşer)."""
    return dop_durumu == "DOP İÇİ" and dop_turu != "FONKSİYONSUZ (HESAP DIŞI)"


def okul_cagi(nufus: float, paylar: dict) -> dict:
    """Kademe başına okul çağı nüfusu ve toplamı: {kademe: kişi, "toplam": kişi}."""
    out = {k: float(nufus) * float(p) for k, p in paylar.items()}
    out["toplam"] = sum(out.values())
    return out


def gunluk_ihtiyac(nufus: float, ayar: dict) -> tuple:
    """(su m³/gün, atık su m³/gün, katı atık kg/gün)."""
    su = float(nufus) * ayar["su_l_kisi_gun"] / 1000.0
    return su, su * ayar["atiksu_orani"], float(nufus) * ayar["kati_atik_kg_kisi_gun"]


def emisyon(arac_yolculuk: float, ayar: dict) -> tuple:
    """Günlük taşıt-km ve salım: (taşıt-km, CO2 kg, NOx kg, PM kg). Araç yolculuğu x ortalama yolculuk uzunluğu
    x salım katsayısı (doluluk ayrıca uygulanmaz: NİP & DOP yolculuk oranı araç yolculuğudur)."""
    km = max(0.0, float(arac_yolculuk)) * ayar["yolculuk_km"]
    return km, km * ayar["co2_g_km"] / 1000.0, km * ayar["nox_g_km"] / 1000.0, km * ayar["pm_g_km"] / 1000.0


def otopark(nufus: float, otopark_ayar: dict) -> tuple:
    """(tahmini otomobil, genel otoparkta karşılanacak araç, genel otopark alanı m²): plan bilançosunun otopark
    varsayımlarıyla (araç sahipliği / 1000 kişi, genel otopark payı %, araç başı m²)."""
    arac = float(nufus) * otopark_ayar["arac_sahipligi"] / 1000.0
    genel = arac * otopark_ayar["genel_pay"] / 100.0
    return arac, genel, genel * otopark_ayar["birim_alan"]


def varsayim_metni(ayar: dict) -> str:
    """Çıktılara yazılan tek satır: katsayılar ve kaynakları."""
    parca = []
    for ad, (etiket, birim) in KUNYE_ETIKETLERI.items():
        deger = f"{ayar[ad]:g}".replace(".", ",")
        parca.append(f"{etiket.lower()} {deger}{(' ' + birim) if birim else ''} ({KAYNAKLAR[ad]})")
    return f"{UYARI_ONEKI}: " + "; ".join(parca) + ". Ayarlar'dan değişir."
