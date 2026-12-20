# -*- coding: utf-8 -*-
"""Var olan (meri) planı birleşik MPYY veritabanına aktarma.

Öğrencinin elindeki meri plan: imar adası poligonları (fonksiyonu serbest metin), elle sayısallaştırılmış
niteliksiz yol aksları, plan onama sınırı ve isteğe bağlı statü poligonları. Aktarım sonunda yol aksları
genişlik ve tipiyle Yolorta'dadır; platform, kavşak köşeleri, ada kenarı ve bloklar eklentinin kendi yol
motoruyla (mpyy_road) kurulur; bloklar meri fonksiyonlarını alır (gerekirse meri sınırlarından bölünür);
statüler statü, plan sınırı PlanSiniri olarak yazılır. Plan Çiz'in canlı yol ağıyla düzenlenebilir.

Adımlar saf ve ayrı sınanabilir işlevlerdir; ``meri_aktar`` hepsini sırayla çalıştırır:
1. kaynak okuma (boş atılır, geçersiz onarılır, çok parçalı ayrılır),
2. fonksiyon eşleme (``otomatik_esleme``; tablo JSON olarak kaydedilir/yüklenir),
3. ada temizliği (``mozaik_kur``: kopyalar ayıklanır, küçük poligon üstte, kıymık atılır),
4. yollar (``akslari_temizle``: uçlar mpyy_road.uclari_bagla ile bağlanır; ``genislikleri_tahmin``:
   adalar arası boşluktan genişlik, standart genişliğe yuvarlama, düz devam eden parçalarda yumuşatma),
5-6. hedef veritabanı ve ağ kurma (mpyy_road.dugumlerde_bol, yol_agini_yeniden_kur),
7. fonksiyonun bloklara aktarımı (``blok_parcalari``; mpyy_road_tool.adalara_fonksiyon_ver),
8. statüler (plan_araclari.statu_ekle), 9. numaralama (ada_no.numarala), 10. rapor (plan_farki,
   plan_denetimi, eplan_denetim).

İşlem tek parça yapılır: katmanlar düzenleme kipinde tutulur, sonda kaydedilir. İptal (mpyy_road.IslemIptal)
ya da hata olursa düzenlemeler geri alınır, yeni GeoPackage silinir.
"""
from __future__ import annotations

import json
import math
import os
import re
import statistics
import time
from contextlib import suppress
from dataclasses import dataclass, field

from qgis.core import (
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsSpatialIndex,
    QgsWkbTypes,
)

from .guvenli_dizin import dizine_ekle
from . import mpyy_road as mr
from .tire_constants import norm_tr

# ---------------------------------------------------------------------------
# Sabitler
# ---------------------------------------------------------------------------
KIP_ADA = "ada"
KIP_STATU = "statu"
KIP_ADA_STATU = "ada+statu"
KIP_ATLA = "atla"
KIP_FONKSIYONSUZ = "fonksiyonsuz"
KIPLER = (KIP_ADA, KIP_STATU, KIP_ADA_STATU, KIP_ATLA, KIP_FONKSIYONSUZ)
KIP_ADLARI = {KIP_ADA: "Ada", KIP_STATU: "Statü", KIP_ADA_STATU: "Ada + statü", KIP_ATLA: "Atla",
              KIP_FONKSIYONSUZ: "Fonksiyonsuz ada"}

STANDART_GENISLIKLER = (7, 10, 12, 15, 20, 25, 30, 35, 40, 50)
KADEMELER = ("SEYREK", "DÜŞÜK", "ORTA", "YÜKSEK", "ÇOK YÜKSEK")
AYAR_ANAHTARI = "pln3113_nip/meri_aktar/"  # QgsSettings: esleme (JSON), secenekler (JSON)
ESLEME_SURUMU = 1
AYRAC = " | "  # birincil ve yedek metin farklıysa eşleme anahtarı "birincil | yedek"

SANAYI = "SANAYİ ALANI"
OSB = "ORGANİZE SANAYİ BÖLGESİ"
ONLEMLI = "ÖNLEMLİ ALAN"
EGITIM = "EĞİTİM ALANI"
KAMU = "KAMU HİZMET ALANI"
_GEREKCE_KAMU = ("Ek-1e'de ayrı bir idari tesis alanı yok; resmî kurum ve idari tesisler kentsel çalışma "
                 "alanları altındaki KAMU HİZMET ALANI'dır. Sosyal tesis ağırlıklıysa SOSYAL TESİS ALANI seçin.")

# Eş anlamlılar: (normalize metinde aranan parçalar, kip, ada hedefi, statü hedefi, gerekçe). Sıra önemlidir:
# daha özgül olan önce. "MEVCUT KONUT" ve "GELİŞME KONUT" hedefleri yoğunluk kademesiyle tamamlanır.
_MEVCUT_KONUT = "MEVCUT KONUT"
_GELISME_KONUT = "GELİŞME KONUT"
ONCELIKLI_ES_ANLAMLILAR = (
    (("ORGANIZE SANAYI",), KIP_ADA_STATU, SANAYI, OSB,
     "OSB MPYY'de statüdür (İlan Edilen Çalışma Alanı); içindeki adalar SANAYİ ALANI kullanımıdır."),
    (("ONLEMLI ALAN",), KIP_STATU, None, ONLEMLI, "Önlemli alan arazi kullanımı değil, statüdür."),
    (("FONKSIYONSUZ",), KIP_FONKSIYONSUZ, None, None, ""),
)
ES_ANLAMLILAR = (
    (("PARK VE COCUK OYUN", "COCUK OYUN"), KIP_ADA, "PARK VE YEŞİL ALAN", None, ""),
    (("YUKSEK OGRETIM", "YUKSEKOGRETIM", "UNIVERSITE"), KIP_ADA, "YÜKSEK ÖĞRETİM ALANI", None, ""),
    (("ILKOKUL", "ILKOGRETIM", "ORTAOKUL", "ORTAOGRETIM", "LISE", "ANAOKUL", "MESLEKI VE TEKNIK OGRETIM",
      "EGITIM TESIS", "OKUL"), KIP_ADA, EGITIM, None, ""),
    (("YERLESIK", "MESKUN", "MEVCUT KONUT"), KIP_ADA, _MEVCUT_KONUT, None, ""),
    (("GELISME KONUT",), KIP_ADA, _GELISME_KONUT, None, ""),
    (("DERE", "SU KANALI", "SU YUZEYI", "GOL", "GOLET"), KIP_ADA, "SU YÜZEYİ", None, ""),
    (("TRAFO",), KIP_ADA, "TEKNİK ALTYAPI ALANI", None, ""),
    (("SU DEPOSU", "ICME SUYU", "SU TESIS"), KIP_ADA,
     "İÇME SUYU TESİSLERİ ALANI (DEPOLAMA-ARITMA-TERFİ MERKEZİ)", None, ""),
    (("KATLI OTOPARK",), KIP_ADA, "KATLI OTOPARK", None, ""),
    (("OTOPARK",), KIP_ADA, "GENEL OTOPARK ALANI", None, ""),
    (("REFUJ", "YOL BOYU YESIL"), KIP_ADA, "PASİF YEŞİL ALAN", None, ""),
    (("RESMI KURUM", "IDARI"), KIP_ADA, KAMU, None, _GEREKCE_KAMU),
    (("SAGLIK",), KIP_ADA, "SAĞLIK ALANI", None, ""),
    (("SPOR",), KIP_ADA, "SPOR ALANI", None, ""),
    (("TURIZM TESIS",), KIP_ADA, "TURİZM ALANI", None, ""),
    (("KUCUK SANAYI",), KIP_ADA, "KÜÇÜK SANAYİ ALANI", None, ""),
    (("TICARET KONUT", "TICK"), KIP_ADA, "TİCARET-KONUT ALANI", None, ""),
    (("YENILENEBILIR ENERJI", "GUNES ENERJISI", "RUZGAR ENERJISI", "GES"), KIP_ADA,
     "YENİLENEBİLİR ENERJİ KAYNAKLARINA DAYALI ÜRETİM TESİSİ ALANI", None, ""),
    (("OTOBUS TERMINAL", "OTOBUS TERMINALI", "OTOGAR"), KIP_ADA, "TERMİNAL (OTOGAR)", None, ""),
    (("TIR PARKI", "KAMYON GARAJ", "KAMYON PARKI"), KIP_ADA, "TIR, KAMYON, MAKİNE PARKI VE GARAJ ALANI", None, ""),
    (("AKARYAKIT",), KIP_ADA, "AKARYAKIT VE SERVİS İSTASYONU ALANI", None, ""),
    (("AGACLANDIRILACAK",), KIP_ADA, "AĞAÇLANDIRILACAK ALAN", None, ""),
)


# ---------------------------------------------------------------------------
# Metin normalleştirme ve katalog
# ---------------------------------------------------------------------------
def normal(metin, parantezsiz: bool = False) -> str:
    """Karşılaştırma biçimi: Türkçe harfler sadeleşir (İ/I/ı -> I), büyük harf, noktalama boşluk olur.
    ``parantezsiz``: parantez içleri ((BHA), (HEYELAN) ...) atılır."""
    if metin is None:
        return ""
    t = str(metin)
    if parantezsiz:
        t = re.sub(r"\([^)]*\)", " ", t)
    t = norm_tr(t)
    t = re.sub(r"[^0-9A-Z]+", " ", t)
    return " ".join(t.split())


def _bos(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL")


def katalog() -> dict:
    """{"ada": [fonksiyon], "statu": [fonksiyon], "satir": {fonksiyon: katalog satırı}} (Ek-1e alan satırları)."""
    from .nip_birlesik import katalog_satirlari
    from .nip_checks import MOSAIC_TYPES
    from .statu import statu_turu_mu
    ada, statu, satir = [], [], {}
    for s in katalog_satirlari():
        if s["geometri"] != "alan":
            continue
        tur = s["mpyy_tur"]
        if tur in MOSAIC_TYPES and tur != "DigerYolNesneleri":
            ada.append(s["fonksiyon"])
        elif statu_turu_mu(tur) and tur != "PlanSiniri":
            statu.append(s["fonksiyon"])
        else:
            continue
        satir.setdefault(s["fonksiyon"], s)
    return {"ada": ada, "statu": statu, "satir": satir}


def _dizin(adlar) -> dict:
    """normalize ad (parantezli ve parantezsiz) -> ad."""
    out = {}
    for ad in adlar:
        for n in (normal(ad), normal(ad, True)):
            if n:
                out.setdefault(n, ad)
    return out


def kademe_bul(metin) -> str | None:
    """Metindeki konut yoğunluk kademesi (SEYREK, DÜŞÜK, ORTA, YÜKSEK, ÇOK YÜKSEK) ya da None."""
    n = f" {normal(metin)} "
    for kademe in ("ÇOK YÜKSEK", "SEYREK", "DÜŞÜK", "ORTA", "YÜKSEK"):
        if f" {normal(kademe)} " in n:
            return kademe
    return None


def konut_hedefi(temel: str, kademe: str, kat: dict | None = None) -> str | None:
    """MEVCUT KONUT / GELİŞME KONUT ve kademeden Ek-1e fonksiyon adı."""
    kat = kat or katalog()
    bas, k = normal(temel), normal(kademe)
    for ad in kat["ada"]:
        n = normal(ad)
        if n.startswith(bas) and f" GORE {k} " in f"{n} " and not (k == "YUKSEK" and " GORE COK YUKSEK" in n):
            return ad
    return None


def metni_esle(metin, kat: dict | None = None) -> dict:
    """Tek kaynak metni için otomatik eşleme. Dönüş: {kip, hedef, statu, puan (0-3), gerekce, kademe}.
    Puan: 3 birebir (ya da öncelikli eş anlamlı), 2 eş anlamlı, 1 alt dize, 0 eşleşmedi."""
    kat = kat or katalog()
    n, n0 = normal(metin), normal(metin, True)
    bos = {"kip": KIP_FONKSIYONSUZ, "hedef": None, "statu": None, "puan": 0, "gerekce": "", "kademe": None}
    if not n:
        return bos

    def icerir(parcalar):
        return any(f" {p} " in f" {n} " for p in parcalar)
    for parcalar, kip, hedef, statu, gerekce in ONCELIKLI_ES_ANLAMLILAR:
        if icerir(parcalar):
            return {**bos, "kip": kip, "hedef": hedef, "statu": statu, "puan": 3, "gerekce": gerekce}
    ada_d, statu_d = _dizin(kat["ada"]), _dizin(kat["statu"])
    for anahtar in (n, n0):
        if anahtar in ada_d:
            return {**bos, "kip": KIP_ADA, "hedef": ada_d[anahtar], "puan": 3}
        if anahtar in statu_d:
            return {**bos, "kip": KIP_STATU, "statu": statu_d[anahtar], "puan": 3}
    for parcalar, kip, hedef, statu, gerekce in ES_ANLAMLILAR:
        if icerir(parcalar):
            return {**bos, "kip": kip, "hedef": hedef, "statu": statu, "puan": 2, "gerekce": gerekce}
    # Alt dize: kaynakta geçen en uzun katalog adı (en az iki sözcük)
    adaylar = [(len(k), ad, kip) for d, kip in ((ada_d, KIP_ADA), (statu_d, KIP_STATU))
               for k, ad in d.items() if " " in k and len(k) >= 8 and f" {k} " in f" {n0} "]
    if adaylar:
        _l, ad, kip = max(adaylar)
        return {**bos, "kip": kip, "hedef": ad if kip == KIP_ADA else None,
                "statu": ad if kip == KIP_STATU else None, "puan": 1,
                "gerekce": f"Kaynak metinde '{ad}' geçiyor; kontrol edin."}
    return bos


def esle(birincil, yedek=None, kademe_mevcut: str = "DÜŞÜK", kademe_gelisme: str = "DÜŞÜK",
         kat: dict | None = None) -> dict:
    """Birincil ve (varsa) yedek metinden eşleme kaydı. Yedek metin daha iyi eşleşiyorsa ya da eşit
    eşleşip yoğunluk kademesi taşıyorsa o kullanılır. Konut hedefinde kademe metinden; yoksa varsayılan
    kademe ve ``yogunluk_varsayilan`` True."""
    kat = kat or katalog()
    a = metni_esle(birincil, kat)
    secilen, kaynak = a, birincil
    if not _bos(yedek):
        b = metni_esle(yedek, kat)
        if b["puan"] > a["puan"] or (b["puan"] == a["puan"] and b["puan"] > 0 and kademe_bul(yedek)
                                     and not kademe_bul(birincil)):
            secilen, kaynak = b, yedek
    kayit = {"kip": secilen["kip"], "hedef": secilen["hedef"], "statu": secilen["statu"],
             "gerekce": secilen["gerekce"], "yogunluk_varsayilan": False, "otomatik": True,
             "eslesmedi": secilen["puan"] == 0 and secilen["kip"] == KIP_FONKSIYONSUZ
             and normal(birincil) != "" and "FONKSIYONSUZ" not in normal(birincil)}
    if kayit["hedef"] in (_MEVCUT_KONUT, _GELISME_KONUT):
        kademe = kademe_bul(kaynak) or kademe_bul(birincil) or kademe_bul(yedek)
        if kademe is None:
            kademe = kademe_mevcut if kayit["hedef"] == _MEVCUT_KONUT else kademe_gelisme
            kayit["yogunluk_varsayilan"] = True
            kayit["gerekce"] = f"Yoğunluk kaynakta yok; varsayılan kademe {kademe}. Kontrol edin."
        kayit["hedef"] = konut_hedefi(kayit["hedef"], kademe, kat)
    return kayit


def anahtar(birincil, yedek=None) -> str:
    """Eşleme tablosu anahtarı: birincil metin; yedek farklıysa "birincil | yedek"."""
    b = "" if _bos(birincil) else str(birincil).strip()
    if _bos(yedek) or normal(yedek) == normal(b):
        return b
    return f"{b}{AYRAC}{str(yedek).strip()}"


def kaynak_ozeti(katman, fonksiyon_alani: str, yedek_alan: str | None = None) -> list:
    """Kaynak metinlerin özeti: [{anahtar, birincil, yedek, ada, ha}] alan büyüklüğüne göre."""
    fi = katman.fields().indexOf(fonksiyon_alani)
    if fi < 0:
        raise ValueError(f"{katman.name()} katmanında '{fonksiyon_alani}' alanı yok.")
    yi = katman.fields().indexOf(yedek_alan) if yedek_alan else -1
    ozet = {}
    for f in katman.getFeatures(QgsFeatureRequest().setSubsetOfAttributes([i for i in (fi, yi) if i >= 0])):
        if not f.hasGeometry() or f.geometry().isEmpty():
            continue
        b = f.attribute(fi)
        y = f.attribute(yi) if yi >= 0 else None
        k = anahtar(b, y)
        s = ozet.setdefault(k, {"anahtar": k, "birincil": None if _bos(b) else str(b).strip(),
                                "yedek": None if _bos(y) else str(y).strip(), "ada": 0, "ha": 0.0})
        s["ada"] += 1
        s["ha"] += f.geometry().area() / 1e4
    return sorted(ozet.values(), key=lambda s: -s["ha"])


def otomatik_esleme(ozet: list, kademe_mevcut: str = "DÜŞÜK", kademe_gelisme: str = "DÜŞÜK") -> dict:
    """Kaynak özetinden eşleme tablosu: {anahtar: kayıt}."""
    kat = katalog()
    return {s["anahtar"]: esle(s["birincil"], s["yedek"], kademe_mevcut, kademe_gelisme, kat) for s in ozet}


def esleme_dogrula(esleme: dict) -> list:
    """Tablodaki geçersiz hedefler (katalogda olmayan ada/statü fonksiyonu): [metin]."""
    kat = katalog()
    ada, statu = set(kat["ada"]), set(kat["statu"])
    hatalar = []
    for k, e in esleme.items():
        kip = e.get("kip")
        if kip not in KIPLER:
            hatalar.append(f"{k}: bilinmeyen kip '{kip}'")
            continue
        if kip in (KIP_ADA, KIP_ADA_STATU) and e.get("hedef") not in ada:
            hatalar.append(f"{k}: ada fonksiyonu katalogda yok: {e.get('hedef')}")
        if kip in (KIP_STATU, KIP_ADA_STATU) and e.get("statu") not in statu:
            hatalar.append(f"{k}: statü katalogda yok: {e.get('statu')}")
    return hatalar


def esleme_json(esleme: dict) -> str:
    return json.dumps({"surum": ESLEME_SURUMU, "eslemeler": esleme}, ensure_ascii=False, indent=1)


def esleme_coz(metin: str) -> dict:
    d = json.loads(metin)
    if isinstance(d, dict) and "eslemeler" in d:
        d = d["eslemeler"]
    if not isinstance(d, dict):
        raise ValueError("Eşleme dosyası {anahtar: {kip, hedef, statu}} biçiminde olmalı.")
    return {str(k): dict(v) for k, v in d.items()}


def esleme_kaydet(yol: str, esleme: dict) -> None:
    with open(yol, "w", encoding="utf-8") as f:
        f.write(esleme_json(esleme))


def esleme_yukle(yol: str) -> dict:
    with open(yol, encoding="utf-8") as f:
        return esleme_coz(f.read())


def son_esleme() -> dict:
    """QgsSettings'teki son eşleme tablosu (yoksa boş)."""
    from qgis.core import QgsSettings
    metin = QgsSettings().value(AYAR_ANAHTARI + "esleme", "", type=str)
    if not metin:
        return {}
    try:
        return esleme_coz(metin)
    except (ValueError, TypeError):
        return {}


def son_eslemeyi_kaydet(esleme: dict) -> None:
    from qgis.core import QgsSettings
    QgsSettings().setValue(AYAR_ANAHTARI + "esleme", esleme_json(esleme))


# ---------------------------------------------------------------------------
# Ayarlar
# ---------------------------------------------------------------------------
@dataclass
class MeriAyarlari:
    """Aktarım girdileri ve seçenekleri. Katmanlar QgsVectorLayer; uzunluklar metre, alanlar m²."""

    ada_katmani: object
    fonksiyon_alani: str
    yedek_alan: str | None = None
    ada_no_alani: str | None = None
    yol_katmani: object = None
    sinir_katmani: object = None
    statu_katmanlari: list = field(default_factory=list)  # [(katman, statü fonksiyonu)]
    esleme: dict | None = None  # None: otomatik; eksik anahtar otomatik tamamlanır
    hedef_gpkg: str | None = None  # yeni birleşik GeoPackage
    hedef_proje: object = None  # hedef_gpkg yoksa: bu projede yüklü birleşik plan
    ekleme_onayli: bool = False  # yüklü plan boş değilse eklemeye izin
    kademe_mevcut: str = "DÜŞÜK"
    kademe_gelisme: str = "DÜŞÜK"
    kopya_iou: float = 0.95
    kopya_onceligi: str = "dolu"  # "dolu": daha çok alanı dolu olan; "ilk": fid sırası
    kiymik_alan: float = 20.0
    standart_genislikler: tuple = STANDART_GENISLIKLER
    birinci_derece_esigi: float = 20.0
    varsayilan_genislik: float = 10.0
    istasyon_araligi: float = 20.0
    en_cok_isin: float = 60.0
    en_az_olcum: float = 5.0
    kaldirim: float | None = None  # None: Yol Çiz'in kayıtlı profili
    birinci_derece_refuj: float = 2.0
    kose_yaricapi: float | None = None
    uc_birlesme: float = 0.5
    uc_uzatma: float = 5.0
    sinirda_kes: bool = True
    tek_fonksiyon_payi: float = 0.9
    en_kucuk_parca: float = 200.0
    numarala: bool = True


# ---------------------------------------------------------------------------
# 1-3. Kaynak okuma ve ada mozaiği
# ---------------------------------------------------------------------------
@dataclass
class Parca:
    geom: QgsGeometry
    anahtar: str
    kip: str
    hedef: str | None
    statu: str | None
    fid: int
    dolu: int = 0
    ada_no: object = None


def _alan_parcalari(geom: QgsGeometry) -> list:
    """Onarılmış geometrinin tek parça poligonları."""
    if geom is None or geom.isEmpty():
        return []
    g = QgsGeometry(geom)
    g.get().dropZValue()  # 3B kaynak (CAD dışa aktarımı) planda 2B yazılır
    g.get().dropMValue()
    if not g.isGeosValid():
        g = g.makeValid()
    g = mr._polygonal(g)
    if g is None:
        return []
    return [QgsGeometry(p) for p in g.asGeometryCollection() if p.area() > 0.01]


def kaynak_parcalari(katman, fonksiyon_alani, esleme: dict, yedek_alan=None, ada_no_alani=None,
                     donusum=None) -> tuple:
    """Kaynak adaları eşlemeyle birlikte tek parça poligonlar olarak okur.
    Dönüş: ([Parca], {"girdi", "bos", "cok_parcali", "onarilan"})."""
    alanlar = katman.fields()
    fi, yi = alanlar.indexOf(fonksiyon_alani), alanlar.indexOf(yedek_alan) if yedek_alan else -1
    ni = alanlar.indexOf(ada_no_alani) if ada_no_alani else -1
    parcalar, s = [], {"girdi": 0, "bos": 0, "cok_parcali": 0, "onarilan": 0}
    for f in katman.getFeatures():
        s["girdi"] += 1
        if not f.hasGeometry() or f.geometry().isEmpty():
            s["bos"] += 1
            continue
        g = QgsGeometry(f.geometry())
        if donusum is not None:
            g.transform(donusum)
        if not g.isGeosValid():
            s["onarilan"] += 1
        ps = _alan_parcalari(g)
        if len(ps) > 1:
            s["cok_parcali"] += 1
        k = anahtar(f.attribute(fi), f.attribute(yi) if yi >= 0 else None)
        e = esleme.get(k) or {"kip": KIP_FONKSIYONSUZ}
        dolu = sum(1 for v in f.attributes() if not _bos(v))
        for p in ps:
            parcalar.append(Parca(p, k, e.get("kip", KIP_FONKSIYONSUZ), e.get("hedef"), e.get("statu"), f.id(),
                                  dolu, f.attribute(ni) if ni >= 0 else None))
    return parcalar, s


def iou(a: QgsGeometry, b: QgsGeometry) -> float:
    return mr._ortusme(a, b)


def _kiymik_mi(g: QgsGeometry, en_az: float) -> bool:
    """Kıymık: alanı en_az'dan küçük ya da 1 m'lik içe tamponda (her yandan 0,5 m) kaybolan parça."""
    if g is None or g.isEmpty() or g.area() < en_az:
        return True
    return g.buffer(-0.5, 2).isEmpty()


def mozaik_kur(parcalar: list, kopya_iou: float = 0.95, kiymik_alan: float = 20.0,
               oncelik: str = "dolu") -> tuple:
    """Ada mozaiği: kopyalar ayıklanır, çakışmalar küçük poligon üstte çözülür, kıymıklar atılır.

    Statü ve atla kipindeki parçalar mozaiğe girmez. Kopya: IoU > ``kopya_iou``; aynı hedef ise biri
    kalır (öncelik: "dolu" daha çok alanı dolu, eşitse ilk fid; "ilk" fid sırası), hedefler farklıysa da
    öncelikli olan kalır ve çelişki raporlanır. Çakışma: alan küçükten büyüğe, her parça kendinden önce
    kabul edilenler çıkarılarak alınır. Dönüş: ([Parca], rapor)."""
    adaylar = [p for p in parcalar if p.kip in (KIP_ADA, KIP_ADA_STATU, KIP_FONKSIYONSUZ)]
    r = {"aday": len(adaylar), "kopya": 0, "kopya_ha": 0.0, "celisen_kopya": 0, "celiskiler": {},
         "oyulan": 0, "oyulan_ha": 0.0, "kiymik": 0, "kiymik_ha": 0.0, "parca": 0}
    sira = sorted(adaylar, key=(lambda p: (-p.dolu, p.fid)) if oncelik == "dolu" else (lambda p: p.fid))
    kalan, dizin = [], QgsSpatialIndex()
    for p in sira:
        es = None
        for i in dizin.intersects(p.geom.boundingBox()):
            if iou(p.geom, kalan[i].geom) > kopya_iou:
                es = kalan[i]
                break
        if es is not None:
            r["kopya"] += 1
            r["kopya_ha"] += p.geom.area() / 1e4
            if (es.kip, es.hedef) != (p.kip, p.hedef):
                r["celisen_kopya"] += 1
                c = f"{es.anahtar} ⟷ {p.anahtar}"
                r["celiskiler"][c] = r["celiskiler"].get(c, 0) + 1
            continue
        dizine_ekle(dizin, len(kalan), p.geom.boundingBox())
        kalan.append(p)
    # Küçük üstte: alan küçükten büyüğe, öncekilerin birleşimi çıkarılır.
    kabul, kdizin = [], QgsSpatialIndex()
    for p in sorted(kalan, key=lambda p: p.geom.area()):
        g = p.geom
        ustte = [kabul[i].geom for i in kdizin.intersects(g.boundingBox()) if kabul[i].geom.intersects(g)]
        if ustte:
            once = g.area()
            g = mr._polygonal(mr.hassas_fark(g, QgsGeometry.unaryUnion(ustte)))
            kayip = once - (g.area() if g is not None else 0.0)
            if kayip > 1.0:
                r["oyulan"] += 1
                r["oyulan_ha"] += kayip / 1e4
        for q in ([QgsGeometry(x) for x in g.asGeometryCollection()] if g is not None else []):
            if _kiymik_mi(q, kiymik_alan):
                r["kiymik"] += 1
                r["kiymik_ha"] += q.area() / 1e4
                continue
            dizine_ekle(kdizin, len(kabul), q.boundingBox())
            kabul.append(Parca(q, p.anahtar, p.kip, p.hedef, p.statu, p.fid, p.dolu, p.ada_no))
    r["parca"] = len(kabul)
    return kabul, r


# ---------------------------------------------------------------------------
# 4. Yollar
# ---------------------------------------------------------------------------
def _cizgiler(geom: QgsGeometry) -> list:
    """Tek parça çizgiler (çok parçalı ayrılır)."""
    if geom is None or geom.isEmpty():
        return []
    out = []
    for p in geom.asGeometryCollection():
        if p.type() != QgsWkbTypes.GeometryType.LineGeometry:
            continue
        pl = [QgsPointXY(v) for v in p.vertices()]
        temiz = [pl[0]] if pl else []
        for v in pl[1:]:
            if v.distance(temiz[-1]) > 1e-6:
                temiz.append(v)
        if len(temiz) >= 2:
            out.append(QgsGeometry.fromPolylineXY(temiz))
    return out


def ayni_aks(a: QgsGeometry, b: QgsGeometry, tol: float = 0.5) -> bool:
    """İki aks aynı çizgi mi (yön önemsiz): Hausdorff uzaklığı tol'dan, uzunluk farkı 2 tol'dan küçük."""
    return abs(a.length() - b.length()) < 2 * tol and a.hausdorffDistance(b) < tol


def akslari_temizle(akslar: list, birlesme: float = 0.5, uzatma: float = 5.0) -> tuple:
    """Kopyaları ayıklar, uçları komşu akslara bağlar (mpyy_road.uclari_bagla). Dönüş: ([aks], rapor)."""
    r = {"kopya": 0, "baglanan_uc": 0, "uzatilan_uc": 0}
    kalan, dizin = [], QgsSpatialIndex()
    for g in akslar:
        if any(ayni_aks(g, kalan[i]) for i in dizin.intersects(g.boundingBox())):
            r["kopya"] += 1
            continue
        dizine_ekle(dizin, len(kalan), g.boundingBox())
        kalan.append(g)
    pay = max(birlesme, uzatma) + 1.0
    for i, g in enumerate(kalan):
        kutu = g.boundingBox()
        kutu.grow(pay)
        komsular = [kalan[j] for j in dizin.intersects(kutu) if j != i]
        yeni, notlar = mr.uclari_bagla(g, komsular, birlesme, uzatma)
        if notlar:
            kalan[i] = yeni
            r["baglanan_uc"] += len(notlar)
            r["uzatilan_uc"] += sum(1 for n in notlar if "uzatıldı" in n)
    return kalan, r


def standart_genislik(w: float, liste=STANDART_GENISLIKLER) -> float:
    """En yakın standart genişlik; en az listenin en küçüğü."""
    liste = sorted(float(x) for x in liste)
    if w is None:
        return liste[0]
    return min(liste, key=lambda s: (abs(s - w), s)) if w >= liste[0] else liste[0]


class GenislikOlcer:
    """Aks boyunca dik ışınla iki yandaki ilk ada kenarına uzaklık (adalar arası boşluk = yol genişliği)."""

    def __init__(self, adalar: list, en_cok_isin: float = 60.0, en_az: float = 5.0):
        self.adalar = [QgsGeometry(g) for g in adalar]
        self.motorlar = {}
        self.dizin = QgsSpatialIndex()
        for i, g in enumerate(self.adalar):
            dizine_ekle(self.dizin, i, g.boundingBox())
        self.isin, self.en_az = en_cok_isin, en_az

    def _motor(self, i):
        m = self.motorlar.get(i)
        if m is None:
            m = QgsGeometry.createGeometryEngine(self.adalar[i].constGet())
            m.prepareGeometry()
            self.motorlar[i] = m
        return m

    def yan(self, p: QgsPointXY, nx: float, ny: float):
        """p'den (nx, ny) yönünde ilk ada kenarına uzaklık; ada içindeyse 0, yoksa None."""
        uc = QgsPointXY(p.x() + nx * self.isin, p.y() + ny * self.isin)
        isin = QgsGeometry.fromPolylineXY([p, uc])
        nokta = QgsGeometry.fromPointXY(p)
        en = None
        for i in self.dizin.intersects(isin.boundingBox()):
            m = self._motor(i)
            if not m.intersects(isin.constGet()):
                continue
            if m.contains(nokta.constGet()):
                return 0.0
            d = self.adalar[i].distance(nokta)
            en = d if en is None else min(en, d)
        return en

    def istasyon(self, aks: QgsGeometry, d: float):
        """Bir istasyonda genişlik ya da None. Tek yan bulunursa 2 x o yan (plan kenarı); iki yan çok
        farklıysa (biri öbürünün 2,5 katından ve 10 m'den fazla) kısa yan esas alınır (açık alan)."""
        p = QgsPointXY(aks.interpolate(d).asPoint())
        a = aks.interpolateAngle(d)  # kuzeyden saat yönünde, radyan
        dx, dy = math.sin(a), math.cos(a)
        sol, sag = self.yan(p, -dy, dx), self.yan(p, dy, -dx)
        if (sol is not None and sol < 0.5) or (sag is not None and sag < 0.5):
            return None  # aks ada içinde ya da kenarında: bu istasyon ölçülmez
        if sol is None and sag is None:
            return None
        if sol is None or sag is None:
            w = 2 * (sol if sag is None else sag)
        else:
            kisa, uzun = min(sol, sag), max(sol, sag)
            w = 2 * kisa if uzun > 2.5 * kisa and uzun - kisa > 10.0 else sol + sag
        return w if w >= self.en_az else None

    def olc(self, aks: QgsGeometry, aralik: float = 20.0):
        """Aksın istasyonlarındaki genişliklerin medyanı ya da None. İstasyonlar uçlardan uzak tutulur."""
        boy = aks.length()
        if boy <= 0:
            return None
        n = max(3, int(round(boy / aralik)))
        pay = min(8.0, 0.25 * boy)
        degerler = []
        for k in range(n):
            d = pay + (boy - 2 * pay) * (k + 0.5) / n
            w = self.istasyon(aks, d)
            if w is not None:
                degerler.append(w)
        return statistics.median(degerler) if degerler else None


def zincirler(segmentler: list, aci: float = mr._SERIT_ACISI) -> list:
    """Düz devam eden (sapma <= aci) segment zincirleri; mpyy_road._uc_baglari ile. ``segmentler``:
    [nokta listesi]. Dönüş: [[segment sırası]]."""
    profil = mr.YolProfili()
    parcalar = [(i, pl, profil) for i, pl in enumerate(segmentler)]
    gecerli = [i for i, pl in enumerate(segmentler) if len(pl) >= 2 and pl[0].distance(pl[-1]) > mr._DUGUM_TOL]
    bag = mr._uc_baglari(parcalar, gecerli, aci)
    gezildi, out = set(), []

    def yuru(i, giris_bas):
        sira, simdiki, bas = [], i, giris_bas
        while simdiki not in gezildi:
            gezildi.add(simdiki)
            sira.append(simdiki)
            sonraki = bag.get((simdiki, not bas))
            if sonraki is None:
                break
            simdiki, bas = sonraki
        return sira
    for i in gecerli:
        if i not in gezildi and not ((i, True) in bag and (i, False) in bag):
            out.append(yuru(i, (i, True) not in bag))
    for i in gecerli:
        if i not in gezildi:
            out.append(yuru(i, True))
    out += [[i] for i in range(len(segmentler)) if i not in gezildi]
    return out


def _agirlikli_medyan(degerler) -> float:
    """[(değer, ağırlık)] ağırlıklı medyan."""
    degerler = sorted(degerler)
    toplam = sum(a for _v, a in degerler)
    birikim = 0.0
    for v, a in degerler:
        birikim += a
        if birikim >= toplam / 2:
            return v
    return degerler[-1][0]


def yumusat(ham: list, boylar: list, zincir_listesi: list, esik: float = 3.0, oran: float = 0.25) -> list:
    """Zincir boyunca genişlik gürültüsünü giderir: ardışık segmentler, ham değer koşunun (uzunluk ağırlıklı)
    medyanından belirgin farklı (> max(esik, oran x medyan)) olmadıkça aynı koşudadır; koşunun bütün
    segmentleri koşu medyanını alır. Ölçülemeyen (None) segment içinde bulunduğu koşunun değerini alır.
    Dönüş: segment başına genişlik ya da None (zincirin hiçbir segmenti ölçülemedi)."""
    out = [None] * len(ham)
    for zincir in zincir_listesi:
        kosular, simdiki = [], []
        for i in zincir:
            w = ham[i]
            if w is not None and simdiki:
                olculen = [(ham[j], boylar[j]) for j in simdiki if ham[j] is not None]
                if olculen:
                    m = _agirlikli_medyan(olculen)
                    if abs(w - m) > max(esik, oran * m):
                        kosular.append(simdiki)
                        simdiki = []
            simdiki.append(i)
        if simdiki:
            kosular.append(simdiki)
        for kosu in kosular:
            olculen = [(ham[j], boylar[j]) for j in kosu if ham[j] is not None]
            if olculen:
                m = _agirlikli_medyan(olculen)
                for j in kosu:
                    out[j] = m
        # Ölçülemeyen koşu komşu koşunun değerini alır.
        for n, kosu in enumerate(kosular):
            if out[kosu[0]] is None:
                komsu = next((out[k[0]] for k in (kosular[n - 1:n] + kosular[n + 1:n + 2]) if out[k[0]] is not None),
                             None)
                for j in kosu:
                    out[j] = komsu
    return out


def genislikleri_tahmin(segmentler: list, adalar: list, ayar: MeriAyarlari) -> tuple:
    """Segment başına (genişlik, tahmin edildi mi). ``segmentler``: [QgsGeometry] düğümden düğüme."""
    olcer = GenislikOlcer(adalar, ayar.en_cok_isin, ayar.en_az_olcum)
    ham = []
    for i, g in enumerate(segmentler):
        if i % 50 == 0:
            mr._ilerle(i / max(1, len(segmentler)), f"Yol genişlikleri ölçülüyor ({i}/{len(segmentler)})")
        ham.append(olcer.olc(g, ayar.istasyon_araligi))
    noktalar = [mr._noktalari(g) for g in segmentler]
    yumusak = yumusat(ham, [g.length() for g in segmentler], zincirler(noktalar))
    out = []
    for w in yumusak:
        if w is None:
            out.append((standart_genislik(ayar.varsayilan_genislik, ayar.standart_genislikler), False))
        else:
            out.append((standart_genislik(w, ayar.standart_genislikler), True))
    return out, ham


def yol_profili(genislik: float, ayar: MeriAyarlari, kayitli=None) -> mr.YolProfili:
    """Genişlikten enkesit (Yol Çiz varsayılanlarıyla): eşik ve üstü 1. derece (refüjlü), altı 2. derece."""
    if kayitli is None:
        from ..maptools.mpyy_road_panel import kayitli_profil
        kayitli = kayitli_profil()
    birinci = genislik >= ayar.birinci_derece_esigi
    tip = "1DereceYol" if birinci else "2DereceYol"
    refuj = ayar.birinci_derece_refuj if birinci else 0.0
    kaldirim = kayitli.sol_kaldirim if ayar.kaldirim is None else ayar.kaldirim
    kaldirim = max(0.0, min(kaldirim, (genislik - refuj - 5.0) / 2.0))  # taşıt yolu en az 5 m
    kose = kayitli.kose_yaricapi if ayar.kose_yaricapi is None else ayar.kose_yaricapi
    return mr.YolProfili.genislikten(tip, genislik, kaldirim, refuj, kose)


def enkesit_degerleri(profil: mr.YolProfili) -> dict:
    """Yolorta enkesit alanları (Yol Çiz'in yazdığı alanlar)."""
    return {"YolTip": profil.yol_tipi, "YolGenisligi": round(profil.toplam_genislik, 2),
            "SolSeritSayisi": profil.serit_sayisi, "SagSeritSayisi": profil.serit_sayisi,
            "SeritGenisligi": profil.serit_genisligi, "RefujGenisligi": profil.refuj,
            "SolKaldirimGenisligi": profil.sol_kaldirim, "SagKaldirimGenisligi": profil.sag_kaldirim,
            "KoseYaricapi": profil.kose_yaricapi}


# ---------------------------------------------------------------------------
# 7. Blok parçaları
# ---------------------------------------------------------------------------
_BOSLUK = object()  # blokta meri kullanımı olmayan kalan


def _ortak_kenar(a: QgsGeometry, b: QgsGeometry) -> float:
    if not a.boundingBox().buffered(0.2).intersects(b.boundingBox()):
        return 0.0
    k = mr.hassas_kesisim(QgsGeometry(a.constGet().boundary()), b.buffer(0.05, 2))
    return k.length() if k is not None and not k.isEmpty() else 0.0


def blok_parcalari(blok: QgsGeometry, kullanimlar: list, pay: float = 0.9, en_kucuk: float = 200.0) -> tuple:
    """Bloğu meri kullanımlarına göre paylaştırır.

    ``kullanimlar``: [(hedef, geometri)] bloğa değen mozaik parçaları (hedef None: fonksiyonsuz).
    Tek kullanım bloğun >= ``pay`` kadarını kaplıyorsa blok bütünüyle onun olur. Değilse blok meri
    sınırlarından bölünür: aynı hedefin parçaları birleşir; ``en_kucuk``'ten küçük parça ve küçük ya da
    ince (2 m'den dar) boşluk en uzun ortak kenarı paylaştığı parçaya katılır; büyük boşluk fonksiyonsuz
    parça olarak kalır. Dönüş: (tür: "tek" | "bolunen" | "bos", [(hedef, geometri)])."""
    alan = blok.area()
    toplam = {}
    kesitler = []
    for hedef, g in kullanimlar:
        if not g.intersects(blok):
            continue
        k = mr._polygonal(mr.hassas_kesisim(blok, g))
        if k is None or k.area() < 0.01:
            continue
        kesitler.append((hedef, k))
        toplam[hedef] = toplam.get(hedef, 0.0) + k.area()
    if not kesitler:
        return "bos", [(None, blok)]
    en, en_alan = max(toplam.items(), key=lambda t: t[1])
    if en_alan >= pay * alan:
        return "tek", [(en, blok)]
    gruplar = {}
    for hedef, k in kesitler:
        gruplar.setdefault(hedef, []).append(k)
    parcalar = []
    for hedef, gs in gruplar.items():
        b = mr._polygonal(QgsGeometry.unaryUnion(gs))
        parcalar += [(hedef, QgsGeometry(p)) for p in (b.asGeometryCollection() if b is not None else [])]
    dolu = QgsGeometry.unaryUnion([k for _h, k in kesitler])
    bosluk = mr._polygonal(mr.hassas_fark(blok, dolu))
    for p in (bosluk.asGeometryCollection() if bosluk is not None else []):
        p = QgsGeometry(p)
        parcalar.append((_BOSLUK if (p.area() < en_kucuk or p.buffer(-1.0, 2).isEmpty()) else None, p))
    # Küçük parçalar ve küçük boşluklar komşuya katılır: küçükten büyüğe tek geçiş; her biri en uzun ortak
    # kenarı paylaştığı (boşluk olmayan, henüz katılmamış) parçaya bağlanır, zincirler köke çözülür.
    dizin = QgsSpatialIndex()
    for i, (_h, g) in enumerate(parcalar):
        dizine_ekle(dizin, i, g.boundingBox())
    kucukler = sorted((i for i, (h, g) in enumerate(parcalar) if h is _BOSLUK or g.area() < en_kucuk),
                      key=lambda i: parcalar[i][1].area())
    baglanan = {}
    for i in kucukler:
        g = parcalar[i][1]
        kutu = g.boundingBox()
        kutu.grow(0.2)
        komsu = [(j, _ortak_kenar(g, parcalar[j][1])) for j in dizin.intersects(kutu)
                 if j != i and parcalar[j][0] is not _BOSLUK and j not in baglanan]
        komsu = [t for t in komsu if t[1] > 0.1]
        if komsu:
            baglanan[i] = max(komsu, key=lambda t: t[1])[0]

    def kok(i):
        while i in baglanan:
            i = baglanan[i]
        return i
    toplanan = {}
    for i in range(len(parcalar)):
        toplanan.setdefault(kok(i), []).append(parcalar[i][1])
    parcalar = [(None if parcalar[k][0] is _BOSLUK else parcalar[k][0],
                 gs[0] if len(gs) == 1 else QgsGeometry.unaryUnion(gs)) for k, gs in toplanan.items()]
    # Aynı hedefin bitişik parçaları tek parça olur.
    gruplar = {}
    for h, g in parcalar:
        gruplar.setdefault(h, []).append(g)
    out = []
    for h, gs in gruplar.items():
        b = mr._polygonal(QgsGeometry.unaryUnion(gs))
        out += [(h, QgsGeometry(p)) for p in (b.asGeometryCollection() if b is not None else [])]
    out.sort(key=lambda t: -t[1].area())
    return ("tek" if len(out) == 1 else "bolunen"), out


# ---------------------------------------------------------------------------
# Hedef katmanlar
# ---------------------------------------------------------------------------
class _Hedef:
    """Birleşik planın alan, çizgi ve nokta katmanları; özel QgsProject'te (yeni gpkg) ya da kullanıcının
    projesinde (yüklü plan). ``ac`` düzenlemeyi başlatır, ``kaydet``/``geri_al`` bitirir."""

    def __init__(self, ayar: MeriAyarlari, krs):
        from qgis.core import QgsProject, QgsVectorLayer

        from .nip_birlesik import SINIF_PROPERTY, SINIFLAR, birlesik_katman
        self.yeni_dosya = None
        if ayar.hedef_gpkg:
            from .nip_workspace import SCHEMA_BIRLESIK, create_nip_workspace
            if os.path.exists(ayar.hedef_gpkg):
                raise FileExistsError(f"Hedef dosya zaten var: {ayar.hedef_gpkg}")
            self.yol = create_nip_workspace(ayar.hedef_gpkg, crs=krs.authid() or krs.toWkt(),
                                            schema_type=SCHEMA_BIRLESIK)
            self.yeni_dosya = self.yol
            self.proje = QgsProject()
            self.katmanlar = {}
            for sinif, spec in SINIFLAR.items():
                k = QgsVectorLayer(f"{self.yol}|layername={spec['tablo']}", spec["ad"], "ogr")
                if not k.isValid():
                    raise RuntimeError(f"{spec['tablo']} açılamadı.")
                k.setCustomProperty(SINIF_PROPERTY, sinif)
                self.katmanlar[sinif] = k
            self.proje.addMapLayers(list(self.katmanlar.values()))
        else:
            self.proje = ayar.hedef_proje or QgsProject.instance()
            self.katmanlar = {s: birlesik_katman(s, self.proje) for s in ("alan", "cizgi", "nokta")}
            if self.katmanlar["alan"] is None or self.katmanlar["cizgi"] is None:
                raise ValueError("Projede yüklü birleşik plan yok. Yeni bir GeoPackage yolu seçin.")
            self.yol = self.katmanlar["alan"].source().split("|")[0]
            for k in self.katmanlar.values():
                if k is not None and k.isEditable() and k.isModified():
                    raise ValueError(f"{k.name()} katmanında kaydedilmemiş düzenleme var; önce kaydedin ya da "
                                     "vazgeçin.")
            dolu = sum(k.featureCount() for k in (self.katmanlar["alan"], self.katmanlar["cizgi"]))
            if dolu and not ayar.ekleme_onayli:
                raise ValueError(f"Yüklü plan boş değil ({dolu} nesne). Meri planı eklemek için onay verin ya da "
                                 "yeni bir GeoPackage seçin.")
            krs_hedef = self.katmanlar["alan"].crs()
            if krs_hedef.isGeographic():
                raise ValueError("Yüklü planın KRS'si coğrafi; metrik izdüşümlü KRS gerekir.")
        self.alan, self.cizgi = self.katmanlar["alan"], self.katmanlar["cizgi"]
        self.acilan = []

    def ac(self):
        from .ada_no import ada_no_alani_tamamla
        ada_no_alani_tamamla(self.alan)
        for k in (self.alan, self.cizgi):
            if not k.isEditable():
                if not k.startEditing():
                    raise RuntimeError(f"{k.name()} düzenlemeye açılamadı.")
                self.acilan.append(k)

    def kaydet(self):
        for k in self.acilan:
            if not k.commitChanges():
                raise RuntimeError(f"{k.name()} kaydedilemedi: " + "; ".join(k.commitErrors()))
        self.acilan = []

    def geri_al(self):
        for k in self.acilan:
            with suppress(RuntimeError):
                if k.isEditable():
                    k.rollBack()
        self.acilan = []

    def kapat(self, sil: bool = False):
        """Yeni dosyanın özel projesini kapatır; ``sil`` ise dosyayı siler."""
        if self.yeni_dosya is None:
            return
        self.proje.removeAllMapLayers()
        self.katmanlar, self.alan, self.cizgi = {}, None, None
        self.proje.clear()
        if sil:
            import gc
            gc.collect()
            for ek in ("", "-wal", "-shm", "-journal"):
                with suppress(OSError):
                    os.remove(self.yeni_dosya + ek)


def _yaz(katman, geom, degerler: dict):
    """Katmana yeni nesne (nitelikler ad -> değer). Dönüş: geçici fid."""
    f = QgsFeature(katman.fields())
    f.setGeometry(mr._yazilabilir(katman, geom))
    for ad, v in degerler.items():
        i = katman.fields().indexOf(ad)
        if i >= 0:
            f.setAttribute(i, v)
    if katman.fields().indexOf("fid") >= 0:
        f.setAttribute(katman.fields().indexOf("fid"), None)
    if not katman.addFeature(f):
        raise RuntimeError(f"{katman.name()} katmanına yazılamadı.")
    return f.id()


def _tur_degerleri(fonksiyon: str) -> dict:
    """Katalog satırından fonksiyon, üst grup, alt sınıf, MPYY türü ve kodlar."""
    from .nip_birlesik import katalog_satirlari
    s = next((s for s in katalog_satirlari() if s["fonksiyon"] == fonksiyon), None)
    if s is None:
        raise ValueError(f"Katalogda yok: {fonksiyon}")
    return {"fonksiyon": fonksiyon, "ust_grup": s["detay_sinifi"], "alt_sinif": s["detay_alt_sinifi"],
            "mpyy_tur": s["mpyy_tur"], **json.loads(s["kosullar"])}


class _Asama:
    """Motorun kendi 0-1 ilerlemesini dış ilerlemenin [bas, son] aralığına taşır."""

    def __init__(self, bas: float, son: float):
        self.bas, self.son = bas, son

    def __enter__(self):
        self.dis = mr._ILERLEME[0]
        if self.dis is not None:
            mr._ILERLEME[0] = lambda o, m="": self.dis(self.bas + (self.son - self.bas) * o, m)
        return self

    def __exit__(self, *_):
        mr._ILERLEME[0] = self.dis
        return False


# ---------------------------------------------------------------------------
# Orkestra
# ---------------------------------------------------------------------------
def meri_aktar(ayar: MeriAyarlari, ilerleme=None) -> dict:
    """Meri planı birleşik veritabanına aktarır ve rapor döndürür (bkz. ``rapor_metni``).

    ``ilerleme``: f(oran 0..1, metin) -> bool (False: iptal). Verilmezse mpyy_road._ILERLEME'ye bağlı işlev
    (IlerlemePenceresi) kullanılır. İptal ya da hata: düzenlemeler geri alınır, yeni GeoPackage silinir,
    istisna yeniden atılır (iptalde mpyy_road.IslemIptal)."""
    from ..maptools.yol_agi_izleyici import izleme_disi
    t0 = time.perf_counter()
    eski_ilerleme = mr._ILERLEME[0]
    if ilerleme is not None:
        mr._ILERLEME[0] = ilerleme
    kancalar = list(mr.KOMUT_KANCALARI)
    mr.KOMUT_KANCALARI.clear()  # aktarım Plan Çiz'in geri alma zincirine girmez
    hedef = None
    try:
        with izleme_disi():
            krs = ayar.ada_katmani.crs()
            if not krs.isValid() or krs.isGeographic():
                raise ValueError(f"{ayar.ada_katmani.name()} katmanının KRS'si ({krs.authid() or 'tanımsız'}) metrik "
                                 "değil. Meri planı önce metrik bir izdüşümlü KRS'ye (ör. TUREF TM) dönüştürün.")
            hedef = _Hedef(ayar, krs)
            rapor = _aktar(ayar, hedef, krs)
            mr._ilerle(0.97, "Kaydediliyor")
            hedef.kaydet()
            rapor["hedef"] = hedef.yol
            mr._ilerle(0.98, "Denetleniyor")
            _denetim_raporu(rapor, hedef)
    except BaseException:
        if hedef is not None:
            hedef.geri_al()
            hedef.kapat(sil=True)
        raise
    finally:
        mr.KOMUT_KANCALARI[:] = kancalar
        mr._ILERLEME[0] = eski_ilerleme
    if hedef is not None:
        hedef.kapat()
    rapor["sure_s"] = round(time.perf_counter() - t0, 1)
    return rapor


def _aktar(ayar: MeriAyarlari, hedef: _Hedef, krs) -> dict:
    from qgis.core import QgsCoordinateTransform

    from ..maptools.mpyy_road_tool import adalara_fonksiyon_ver
    from .plan_araclari import statu_ekle

    proje = hedef.proje
    alan, cizgi = hedef.alan, hedef.cizgi
    hedef_krs = alan.crs()

    def donusum(katman):
        if katman is None or katman.crs() == hedef_krs:
            return None
        return QgsCoordinateTransform(katman.crs(), hedef_krs, proje)

    rapor = {"krs": hedef_krs.authid()}
    # 1-2. Kaynak ve eşleme
    mr._ilerle(0.0, "Kaynak okunuyor")
    ozet = kaynak_ozeti(ayar.ada_katmani, ayar.fonksiyon_alani, ayar.yedek_alan)
    esleme = otomatik_esleme(ozet, ayar.kademe_mevcut, ayar.kademe_gelisme)
    for k, v in (ayar.esleme or {}).items():
        if k in esleme:
            esleme[k] = {**esleme[k], **v, "otomatik": False}
    hatalar = esleme_dogrula(esleme)
    if hatalar:
        raise ValueError("Eşleme tablosunda hata:\n" + "\n".join(hatalar[:10]))
    rapor["esleme"] = [{"anahtar": s["anahtar"], "ada": s["ada"], "ha": round(s["ha"], 2), **esleme[s["anahtar"]]}
                       for s in ozet]
    rapor["eslesmeyen"] = [e for e in rapor["esleme"] if e.get("eslesmedi") and e.get("otomatik", True)]
    vars_ = [e for e in rapor["esleme"] if e.get("yogunluk_varsayilan")]
    rapor["yogunluk_varsayilan"] = {"ada": sum(e["ada"] for e in vars_), "ha": round(sum(e["ha"] for e in vars_), 2),
                                    "metinler": [e["anahtar"] for e in vars_]}
    parcalar, rapor["kaynak"] = kaynak_parcalari(ayar.ada_katmani, ayar.fonksiyon_alani, esleme, ayar.yedek_alan,
                                                 ayar.ada_no_alani, donusum(ayar.ada_katmani))
    # 3. Mozaik
    mr._ilerle(0.03, "Adalar temizleniyor (kopya, çakışma)")
    mozaik, rapor["mozaik"] = mozaik_kur(parcalar, ayar.kopya_iou, ayar.kiymik_alan, ayar.kopya_onceligi)
    rapor["mozaik"]["atlanan"] = sum(1 for p in parcalar if p.kip == KIP_ATLA)
    # Plan sınırı
    sinir, plan_adi = None, None
    if ayar.sinir_katmani is not None:
        d = donusum(ayar.sinir_katmani)
        gs = []
        adlar = {a.name().lower(): a.name() for a in ayar.sinir_katmani.fields()}
        ad_alani = next((adlar[a] for a in ("planadi", "plan_adi", "adi", "ad") if a in adlar), None)
        for f in ayar.sinir_katmani.getFeatures():
            if ad_alani and plan_adi is None and not _bos(f[ad_alani]):
                plan_adi = str(f[ad_alani]).strip()
            if f.hasGeometry():
                g = QgsGeometry(f.geometry())
                if d is not None:
                    g.transform(d)
                gs += _alan_parcalari(g)
        sinir = mr._polygonal(QgsGeometry.unaryUnion(gs)) if gs else None
    with mr.toplu_duzenleme([alan, cizgi]):
        hedef.ac()
        sinir_degerleri = _tur_degerleri("PLAN ONAMA SINIRI")
        if plan_adi:
            sinir_degerleri["PlanAdi"] = plan_adi  # kaynak sınırın ad alanından (e-Plan zorunlu alanı)
        if sinir is not None:
            for p in sinir.asGeometryCollection():
                _yaz(alan, QgsGeometry(p), sinir_degerleri)
        rapor["sinir_ha"] = round(sinir.area() / 1e4, 2) if sinir is not None else 0.0
        # 4. Yollar
        rapor["yol"] = _yollari_yaz(ayar, hedef, mozaik, donusum(ayar.yol_katmani))
        # 6. Ağ kurma (eklentinin motoru)
        if rapor["yol"]["segment"]:
            from .nip_checks import MOSAIC_TYPES
            mozaik_turleri = ", ".join(f"'{t}'" for t in MOSAIC_TYPES if t != "DigerYolNesneleri")
            suzgec = f"\"mpyy_tur\" IN ({mozaik_turleri}) OR coalesce(\"mpyy_tur\", '') = ''"
            yolorta = mr.TurluKatman(cizgi, "Yolorta", "cizgi")
            diger = mr.TurluKatman(alan, "DigerYolNesneleri", "alan")
            ada_kenari = mr.TurluKatman(cizgi, "AdaKenari", "cizgi")
            with _Asama(0.25, 0.80):
                ag = mr.yol_agini_yeniden_kur(yolorta, diger, ada_kenari, alan, suzgec, sinir,
                                              sinirda_kes=ayar.sinirda_kes)
            rapor["ag"] = {k: v for k, v in ag.items() if k != "hata"}
            rapor["ag"]["uyari"] = list(ag.get("hata", []))
        else:
            rapor["ag"] = {"yol": 0, "uyari": []}
        # 7. Fonksiyonlar bloklara
        mr._ilerle(0.80, "Fonksiyonlar bloklara aktarılıyor")
        atama, rapor["blok"] = _bloklara_dagit(ayar, hedef, mozaik, sinir)
        for fonksiyon, fidler in sorted(atama.items()):
            adalara_fonksiyon_ver(fonksiyon, project=proje, hedefler=[(alan, fidler)])
        # 8. Statüler
        mr._ilerle(0.92, "Statüler yazılıyor")
        rapor["statu"] = _statuleri_yaz(ayar, parcalar, sinir, proje, donusum, statu_ekle)
        # 9. Numaralama
        mr._ilerle(0.94, "Adalar numaralanıyor")
        rapor["ada_no"] = _numarala(ayar, hedef, mozaik)
    mr._ilerle(0.95, "Kullanım alanı farkı hesaplanıyor")
    rapor["fark"] = _fark(mozaik, alan, proje)
    rapor["platform_ha"] = round(sum(f.geometry().area() for f in mr.TurluKatman(alan, "DigerYolNesneleri", "alan")
                                     .getFeatures(QgsFeatureRequest().setNoAttributes()) if f.hasGeometry()) / 1e4, 2)
    return rapor


def _yollari_yaz(ayar, hedef: _Hedef, mozaik, donusum) -> dict:
    """Aksları okur, temizler, Yolorta'ya yazar, düğümlerde böler, genişlik ve enkesit verir."""
    cizgi = hedef.cizgi
    r = {"girdi": 0, "bos": 0, "segment": 0, "km": 0.0, "tasma_kirpilan": 0, "kopya_segment": 0,
         "genislik": {}, "tahmin_edilemeyen": 0, "tip": {}}
    if ayar.yol_katmani is None:
        return r
    mr._ilerle(0.15, "Yol aksları okunuyor")
    akslar = []
    for f in ayar.yol_katmani.getFeatures(QgsFeatureRequest().setNoAttributes()):
        r["girdi"] += 1
        g = QgsGeometry(f.geometry()) if f.hasGeometry() else None
        if g is None or g.isEmpty() or g.length() <= 0:
            r["bos"] += 1
            continue
        if donusum is not None:
            g.transform(donusum)
        akslar += _cizgiler(g)
    akslar, t = akslari_temizle(akslar, ayar.uc_birlesme, ayar.uc_uzatma)
    r.update(t)
    yolorta = mr.TurluKatman(cizgi, "Yolorta", "cizgi")
    gecici = {**yolorta.tur_nitelikleri({"YolTip": "2DereceYol"}), "YolTip": "2DereceYol",
              "YolGenisligi": float(ayar.varsayilan_genislik)}
    for g in akslar:
        _yaz(cizgi, g, gecici)
    mr._ilerle(0.18, "Yol aksları düğümlerde bölünüyor")
    r["bolunen"] = mr.dugumlerde_bol(yolorta)["bolunen"]
    # Bölmeden sonra: üst üste binen parçalar ve kesişimi kısa geçen taşmalar ayıklanır.
    segler = {f.id(): QgsGeometry(f.geometry()) for f in yolorta.getFeatures(QgsFeatureRequest().setNoAttributes())
              if f.hasGeometry()}
    sil = set()
    dizin = QgsSpatialIndex()
    for fid, g in segler.items():
        dizine_ekle(dizin, fid, g.boundingBox())
    for fid in sorted(segler):
        if fid in sil:
            continue
        for o in dizin.intersects(segler[fid].boundingBox()):
            if o != fid and o not in sil and o > fid and ayni_aks(segler[fid], segler[o]):
                sil.add(o)
    r["kopya_segment"] = len(sil)
    derece = {}
    for fid, g in segler.items():
        if fid in sil:
            continue
        pl = mr._noktalari(g)
        for p in (pl[0], pl[-1]):
            derece[mr._dugum_anahtari(p)] = derece.get(mr._dugum_anahtari(p), 0) + 1
    for fid, g in segler.items():
        if fid in sil or g.length() >= ayar.uc_uzatma:
            continue
        pl = mr._noktalari(g)
        d = [derece.get(mr._dugum_anahtari(p), 0) for p in (pl[0], pl[-1])]
        if min(d) == 1 and max(d) >= 3:  # kesişimi kısa geçen taşma (overshoot)
            sil.add(fid)
            r["tasma_kirpilan"] += 1
    if sil:
        cizgi.deleteFeatures(list(sil))
    fidler = [fid for fid in sorted(segler) if fid not in sil]
    geomlar = [segler[fid] for fid in fidler]
    r["segment"] = len(fidler)
    r["km"] = round(sum(g.length() for g in geomlar) / 1000, 2)
    with _Asama(0.20, 0.25):
        sonuc, _ham = genislikleri_tahmin(geomlar, [p.geom for p in mozaik], ayar)
    from ..maptools.mpyy_road_panel import kayitli_profil
    kayitli = kayitli_profil()
    for fid, (w, tahmin) in zip(fidler, sonuc):
        profil = yol_profili(w, ayar, kayitli)
        degerler = {**yolorta.tur_nitelikleri({"YolTip": profil.yol_tipi}), **enkesit_degerleri(profil)}
        cizgi.changeAttributeValues(fid, {cizgi.fields().indexOf(k): v for k, v in degerler.items()
                                          if cizgi.fields().indexOf(k) >= 0})
        r["genislik"][w] = r["genislik"].get(w, 0) + 1
        r["tip"][profil.yol_tipi] = r["tip"].get(profil.yol_tipi, 0) + 1
        if not tahmin:
            r["tahmin_edilemeyen"] += 1
    r["genislik"] = dict(sorted(r["genislik"].items()))
    return r


def _bloklar(alan):
    """Fonksiyonsuz adalar (mpyy_tur boş): {fid: geometri}."""
    istek = QgsFeatureRequest().setFilterExpression("coalesce(\"mpyy_tur\", '') = ''").setNoAttributes()
    return {f.id(): QgsGeometry(f.geometry()) for f in alan.getFeatures(istek) if f.hasGeometry()}


def _bloklara_dagit(ayar, hedef: _Hedef, mozaik, sinir) -> tuple:
    alan = hedef.alan
    r = {"blok": 0, "tek_fonksiyon": 0, "bolunen": 0, "parca": 0, "bos_blok": 0, "fonksiyonsuz_parca": 0,
         "fonksiyonsuz_ha": 0.0, "kalan_ada": 0, "kalan_ha": 0.0, "kalan_atilan_ha": 0.0}
    dizin = QgsSpatialIndex()
    for i, p in enumerate(mozaik):
        dizine_ekle(dizin, i, p.geom.boundingBox())
    atama = {}
    bloklar = _bloklar(alan)
    r["blok"] = len(bloklar)
    yeni_bloklar = {}
    for n, (fid, blok) in enumerate(sorted(bloklar.items())):
        if n % 50 == 0:
            mr._ilerle(0.80 + 0.10 * n / max(1, len(bloklar)), f"Fonksiyonlar bloklara aktarılıyor ({n}/{len(bloklar)})")
        kullanimlar = [(mozaik[i].hedef, mozaik[i].geom) for i in dizin.intersects(blok.boundingBox())]
        tur, parcalar = blok_parcalari(blok, kullanimlar, ayar.tek_fonksiyon_payi, ayar.en_kucuk_parca)
        if tur == "bos":
            r["bos_blok"] += 1
            r["fonksiyonsuz_ha"] += blok.area() / 1e4
            yeni_bloklar[fid] = blok
            continue
        if tur == "tek":
            r["tek_fonksiyon"] += 1
        else:
            r["bolunen"] += 1
            r["parca"] += len(parcalar)
        for k, (h, g) in enumerate(parcalar):
            if k == 0:
                alan.changeGeometry(fid, mr._yazilabilir(alan, g))
                yeni = fid
            else:
                yeni = _yaz(alan, g, {})
            yeni_bloklar[yeni] = g
            if h is None:
                r["fonksiyonsuz_parca"] += 1
                r["fonksiyonsuz_ha"] += g.area() / 1e4
            else:
                atama.setdefault(h, []).append(yeni)
    # Hiçbir bloğa düşmeyen mozaik alanı (yolla kapanmayan kırsal alan): platformdan arındırılıp ada olur.
    mr._ilerle(0.90, "Bloklara düşmeyen meri alanları ekleniyor")
    bdizin = QgsSpatialIndex()
    for fid, g in yeni_bloklar.items():
        dizine_ekle(bdizin, fid, g.boundingBox())
    engel = [QgsGeometry(f.geometry()) for f in mr.TurluKatman(alan, "DigerYolNesneleri", "alan").getFeatures()
             if f.hasGeometry()]
    edizin = QgsSpatialIndex()
    for i, g in enumerate(engel):
        dizine_ekle(edizin, i, g.boundingBox())
    for p in mozaik:
        if p.hedef is None:
            continue
        g = p.geom
        if sinir is not None:
            if not g.intersects(sinir):
                r["kalan_atilan_ha"] += g.area() / 1e4
                continue
            g = mr._polygonal(mr.hassas_kesisim(g, sinir))
            if g is None:
                continue
        ortu = [yeni_bloklar[i] for i in bdizin.intersects(g.boundingBox()) if yeni_bloklar[i].intersects(g)]
        ortu += [engel[i] for i in edizin.intersects(g.boundingBox()) if engel[i].intersects(g)]
        kalan = mr._polygonal(mr.hassas_fark(g, QgsGeometry.unaryUnion(ortu))) if ortu else g
        for q in (kalan.asGeometryCollection() if kalan is not None else []):
            q = QgsGeometry(q)
            if q.area() < ayar.en_kucuk_parca or q.buffer(-1.0, 2).isEmpty():
                continue
            yeni = _yaz(alan, q, {})
            atama.setdefault(p.hedef, []).append(yeni)
            r["kalan_ada"] += 1
            r["kalan_ha"] += q.area() / 1e4
    for k in ("fonksiyonsuz_ha", "kalan_ha", "kalan_atilan_ha"):
        r[k] = round(r[k], 2)
    return atama, r


def _statuleri_yaz(ayar, parcalar, sinir, proje, donusum, statu_ekle) -> dict:
    """Statü kipindeki parçalar (ve ada+statü'nün statü yanı) ile ek statü katmanları: statü fonksiyonu
    başına birleşim, plan sınırına kırpılır, her parça ayrı statü nesnesi."""
    gruplar = {}
    for p in parcalar:
        if p.kip in (KIP_STATU, KIP_ADA_STATU) and p.statu:
            gruplar.setdefault(p.statu, []).append(p.geom)
    for katman, fonksiyon in ayar.statu_katmanlari or []:
        d = donusum(katman)
        for f in katman.getFeatures():
            if f.hasGeometry():
                g = QgsGeometry(f.geometry())
                if d is not None:
                    g.transform(d)
                gruplar.setdefault(fonksiyon, []).extend(_alan_parcalari(g))
    out = {}
    for fonksiyon, gs in gruplar.items():
        b = mr._polygonal(QgsGeometry.unaryUnion(gs))
        if b is not None and sinir is not None:
            b = mr._polygonal(mr.hassas_kesisim(b, sinir))
        adet, ha = 0, 0.0
        for q in (b.asGeometryCollection() if b is not None else []):
            q = QgsGeometry(q)
            if q.area() < 1.0:
                continue
            statu_ekle(fonksiyon, q, proje)
            adet += 1
            ha += q.area() / 1e4
        out[fonksiyon] = {"adet": adet, "ha": round(ha, 2), "kaynak": len(gs)}
    return out


def _numarala(ayar, hedef: _Hedef, mozaik) -> dict:
    """AdaNo: kaynakta ada numarası alanı seçildiyse en çok örtüşen meri parçasının numarası; kalanlar
    ada_no.numarala ile (soldan sağa, yukarıdan aşağı)."""
    from .ada_no import ADA_NO, numarala
    alan = hedef.alan
    r = {"kaynaktan": 0, "numaralanan": 0}
    ni = alan.fields().indexOf(ADA_NO)
    if ayar.ada_no_alani and ni >= 0:
        dizin = QgsSpatialIndex()
        for i, p in enumerate(mozaik):
            dizine_ekle(dizin, i, p.geom.boundingBox())
        from .nip_checks import MOSAIC_TYPES
        turler = ", ".join(f"'{t}'" for t in MOSAIC_TYPES if t != "DigerYolNesneleri")
        istek = QgsFeatureRequest().setFilterExpression(f"\"mpyy_tur\" IN ({turler})").setNoAttributes()
        kullanilan = set()
        for f in alan.getFeatures(istek):
            g = f.geometry()
            adaylar = [(mr.hassas_kesisim(g, mozaik[i].geom).area(), i) for i in dizin.intersects(g.boundingBox())
                       if not _bos(mozaik[i].ada_no) and mozaik[i].geom.intersects(g)]
            if not adaylar:
                continue
            a, i = max(adaylar)
            no = str(mozaik[i].ada_no).strip()
            if a > 0.5 * g.area() and no not in kullanilan:
                kullanilan.add(no)
                alan.changeAttributeValue(f.id(), ni, no)
                r["kaynaktan"] += 1
    if ayar.numarala:
        r["numaralanan"] = numarala(hedef.proje)["numaralanan"]
    return r


def _bellek_katmani(krs, ogeler, ad):
    """[(geometri, fonksiyon)] -> bellek katmanı (plan_farki girdisi)."""
    from qgis.core import QgsVectorLayer
    k = QgsVectorLayer("MultiPolygon?field=fonksiyon:string(254)", ad, "memory")
    k.setCrs(krs)
    nesneler = []
    for g, fonk in ogeler:
        f = QgsFeature(k.fields())
        g = QgsGeometry(g)
        g.convertToMultiType()
        f.setGeometry(g)
        f.setAttribute(0, fonk or "")
        nesneler.append(f)
    k.dataProvider().addFeatures(nesneler)
    return k


def _fark(mozaik, alan, proje) -> list:
    """Meri mozaiği (hedef fonksiyonlarıyla) ile yeni planın adalarının kullanım bazında alan farkı (plan_farki).
    Yol platformu karşılaştırmaya girmez (bütün ağı kaplayan tek taşıt yolu poligonu farkı çok yavaşlatır);
    meride bir kullanımın platforma kalan alanı o kullanımın kaybı olarak görünür."""
    from .nip_checks import MOSAIC_TYPES
    from .plan_farki import plan_farki
    turler = ", ".join(f"'{t}'" for t in MOSAIC_TYPES if t != "DigerYolNesneleri")
    istek = QgsFeatureRequest().setFilterExpression(
        f"\"mpyy_tur\" IN ({turler}) OR coalesce(\"mpyy_tur\", '') = ''").setSubsetOfAttributes(
        ["fonksiyon", "mpyy_tur"], alan.fields())
    yeni = [(f.geometry(), f["fonksiyon"] if not _bos(f["fonksiyon"]) else "") for f in alan.getFeatures(istek)
            if f.hasGeometry()]
    fark = plan_farki(_bellek_katmani(alan.crs(), [(p.geom, p.hedef) for p in mozaik], "meri mozaik"), "fonksiyon",
                      _bellek_katmani(alan.crs(), yeni, "yeni plan"), "fonksiyon", project=proje)
    return [{"kullanim": a, "meri_ha": round(m / 1e4, 3), "yeni_ha": round(y / 1e4, 3), "fark_ha": round(d / 1e4, 3)}
            for a, m, y, d in fark.kullanim_farki()]


def _denetim_raporu(rapor: dict, hedef: _Hedef) -> None:
    """Kaydedilmiş planda plan denetimi (Plan Çiz > Planı denetle) ve e-Plan ön denetimi özetleri."""
    from .eplan_denetim import eplan_on_denetim
    from .nip_workspace import SCHEMA_BIRLESIK
    from .plan_denetimi import plan_denetimi
    try:
        bulgular = plan_denetimi(katmanlar={"alan": hedef.alan, "cizgi": hedef.cizgi}, sema_turu=SCHEMA_BIRLESIK,
                                 project=hedef.proje)
        ozet = {}
        for b in bulgular:
            anahtar_ = (b["seviye"], b["tur"])
            ozet[anahtar_] = ozet.get(anahtar_, 0) + 1
        rapor["plan_denetimi"] = {f"{s}: {t}": n for (s, t), n in sorted(ozet.items())}
    except Exception as exc:  # denetim aktarımı bozmaz; rapora yazılır
        rapor["plan_denetimi"] = {"denetim çalışmadı": str(exc)}
    try:
        e = eplan_on_denetim(project=hedef.proje, gpkg=hedef.yol)
        rapor["eplan"] = {"hazir": e["hazir"], "ozet": dict(e["ozet"])}
    except Exception as exc:  # denetim aktarımı bozmaz
        rapor["eplan"] = {"hazir": False, "ozet": {"denetim çalışmadı": str(exc)}}


# ---------------------------------------------------------------------------
# Rapor
# ---------------------------------------------------------------------------
def rapor_metni(r: dict, en_cok: int = 12) -> str:
    """Aktarım raporu düz metin."""
    s = []
    s.append(f"Meri plan aktarımı: {r.get('hedef', '')}")
    s.append(f"Süre: {r.get('sure_s', 0)} s · KRS: {r.get('krs', '')} · plan sınırı {r.get('sinir_ha', 0)} ha")
    k = r.get("kaynak", {})
    s.append(f"\nKaynak: {k.get('girdi', 0)} ada ({k.get('bos', 0)} boş geometri atıldı, {k.get('onarilan', 0)} geçersiz "
             f"onarıldı, {k.get('cok_parcali', 0)} çok parçalı ayrıldı).")
    s.append("\nEşleme (kaynak metin → hedef · ada · ha):")
    for e in r.get("esleme", []):
        hedef = {KIP_ADA: e.get("hedef"), KIP_STATU: f"statü {e.get('statu')}",
                 KIP_ADA_STATU: f"{e.get('hedef')} + statü {e.get('statu')}", KIP_ATLA: "(atlandı)",
                 KIP_FONKSIYONSUZ: "(fonksiyonsuz ada)"}.get(e.get("kip"), "?")
        isaret = " [yoğunluk varsayılan]" if e.get("yogunluk_varsayilan") else ""
        s.append(f"  {e['anahtar']} → {hedef} · {e['ada']} · {e['ha']:.2f}{isaret}")
    if r.get("eslesmeyen"):
        s.append("Eşleşmeyen (fonksiyonsuz ada olarak aktarıldı; tabloda hedef seçin): "
                 + "; ".join(f"{e['anahtar']} ({e['ada']} ada, {e['ha']:.2f} ha)" for e in r["eslesmeyen"]))
    y = r.get("yogunluk_varsayilan", {})
    if y.get("ada"):
        s.append(f"Yoğunluk varsayılan, kontrol edin: {y['ada']} ada, {y['ha']} ha ({'; '.join(y['metinler'])}).")
    m = r.get("mozaik", {})
    s.append(f"\nAda temizliği: {m.get('aday', 0)} parça; kopya {m.get('kopya', 0)} ({m.get('kopya_ha', 0):.2f} ha; "
             f"hedefi farklı {m.get('celisen_kopya', 0)}), oyulan {m.get('oyulan', 0)} "
             f"({m.get('oyulan_ha', 0):.2f} ha), kıymık {m.get('kiymik', 0)} ({m.get('kiymik_ha', 0):.3f} ha); "
             f"mozaikte {m.get('parca', 0)} parça.")
    for c, n in list(m.get("celiskiler", {}).items())[:5]:
        s.append(f"  hedefi farklı kopya: {c} ({n})")
    yr = r.get("yol", {})
    s.append(f"\nYollar: {yr.get('girdi', 0)} aks ({yr.get('bos', 0)} boş, {yr.get('kopya', 0)} kopya atıldı); "
             f"{yr.get('baglanan_uc', 0)} uç bağlandı ({yr.get('uzatilan_uc', 0)} uzatma); "
             f"{yr.get('tasma_kirpilan', 0)} kısa taşma kırpıldı; {yr.get('segment', 0)} segment, {yr.get('km', 0)} km.")
    s.append("  Genişlik dağılımı (m: segment): " + ", ".join(f"{w:g}: {n}" for w, n in yr.get("genislik", {}).items()))
    s.append(f"  Tahmin edilemeyen (varsayılan genişlik): {yr.get('tahmin_edilemeyen', 0)} segment")
    s.append("  Yol tipi: " + ", ".join(f"{t}: {n}" for t, n in yr.get("tip", {}).items()))
    ag = r.get("ag", {})
    s.append(f"  Ağ: {ag.get('yol', 0)} yol, {ag.get('kavsak', 0)} kavşak kuruldu; {ag.get('yeni_ada', 0)} blok.")
    for u in ag.get("uyari", [])[:5]:
        s.append(f"  uyarı: {u}")
    b = r.get("blok", {})
    s.append(f"\nBloklar: {b.get('blok', 0)}; tek fonksiyon {b.get('tek_fonksiyon', 0)}, bölünen {b.get('bolunen', 0)} "
             f"({b.get('parca', 0)} parça), meri kullanımı olmayan {b.get('bos_blok', 0)}; fonksiyonsuz kalan "
             f"{b.get('fonksiyonsuz_parca', 0) + b.get('bos_blok', 0)} ada, {b.get('fonksiyonsuz_ha', 0)} ha. "
             f"Bloğa düşmeyen meri alanından {b.get('kalan_ada', 0)} ada eklendi ({b.get('kalan_ha', 0)} ha); "
             f"plan sınırı dışında {b.get('kalan_atilan_ha', 0)} ha atıldı.")
    for f_, v in r.get("statu", {}).items():
        s.append(f"Statü {f_}: {v['adet']} nesne, {v['ha']} ha ({v['kaynak']} kaynak parça).")
    n = r.get("ada_no", {})
    s.append(f"Ada numarası: kaynaktan {n.get('kaynaktan', 0)}, numaralanan {n.get('numaralanan', 0)}.")
    s.append(f"\nKullanım alanı farkı (meri mozaik → yeni planın adaları, en büyük {min(10, en_cok)}; yol platformu "
             f"{r.get('platform_ha', 0)} ha ayrı):")
    for e in r.get("fark", [])[:10]:
        s.append(f"  {e['kullanim']}: {e['meri_ha']:.2f} → {e['yeni_ha']:.2f} ha ({e['fark_ha']:+.2f})")
    if r.get("plan_denetimi") is not None:
        s.append("\nPlan denetimi (Plan Çiz > Planı denetle): " + (", ".join(
            f"{t} {n}" for t, n in r["plan_denetimi"].items()) or "bulgu yok"))
    if r.get("eplan") is not None:
        e = r["eplan"]
        s.append(f"e-Plan ön denetimi: {'hazır' if e.get('hazir') else 'hazır değil'}; "
                 + ", ".join(f"{t} {n}" for t, n in e.get("ozet", {}).items()))
    return "\n".join(s)


def rapor_csv(yol: str, r: dict) -> str:
    """Eşleme, yol genişliği ve kullanım farkı tablolarını CSV'ye (UTF-8, noktalı virgül) yazar."""
    import csv
    with open(yol, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["tablo", "anahtar", "kip", "hedef", "statu", "ada", "ha", "not"])
        for e in r.get("esleme", []):
            w.writerow(["esleme", e["anahtar"], e.get("kip"), e.get("hedef") or "", e.get("statu") or "", e["ada"],
                        e["ha"], "yoğunluk varsayılan" if e.get("yogunluk_varsayilan") else ""])
        for gw, n in r.get("yol", {}).get("genislik", {}).items():
            w.writerow(["yol_genisligi", gw, "", "", "", n, "", ""])
        for e in r.get("fark", []):
            w.writerow(["kullanim_farki", e["kullanim"], "", "", "", "", e["fark_ha"],
                        f"meri {e['meri_ha']} ha, yeni {e['yeni_ha']} ha"])
    return yol
