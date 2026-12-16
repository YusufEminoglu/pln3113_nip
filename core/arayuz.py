# -*- coding: utf-8 -*-
"""Sayfaların ortak arayüz yardımcıları (v1.15 ortak temel).

- ``sutun_tahmin`` ve ``sutun_kutusunu_ayarla``: sütun tahmini. Önce tam ad, sonra Türkçe harf ve
  büyük-küçük harf duyarsız eşleşme, en son ad parçası eşleşmesi; sütun türüne bakar; alan, m2,
  area gibi ölçü sütunları sayı aramasında kendiliğinden seçilmez.
- ``islem_calistir`` ve ``katman_ekle``: Processing algoritmasını panelden İptal düğmeli ilerleme
  penceresiyle koşar, algoritmanın uyarılarını toplar, iptalde katman eklemez, önceki çıktıyı
  adıyla değiştirir.
- ``sayi``, ``yuzde``, ``uyari_metni``: Türkçe sayı biçimi (12.345; 36,44; 0,068; %36,44) ve uyarı
  listesi.
- ``hata_goster``: kısa Türkçe ileti; tam iz QgsMessageLog'da "PLN3113 NİP" sekmesinde.

Sütun tahmini ve sayı biçimi QGIS'siz çalışır (saf testler: tests/test_arayuz.py); QGIS'e bağlı
yardımcılar içe aktarmalarını kendi içlerinde yapar.

İşlem çalıştırıcının tasarımı: algoritma ana iş parçacığında, bugünkü ``processing.run`` ile
aynı yerde koşar; QgsProcessingAlgRunnerTask kullanılmaz. Algoritmaların bir kısmı proje
katmanlarını doğrudan okur (parameterAsVectorLayer), biri girdi katmanını düzenler, ikisi
NoThreading bayraklıdır: arka plan iş parçacığı bunlara dokunmamalıdır. Pencere, geri
bildirimin progressChanged sinyaliyle güncellenir ve olaylar orada işlenir (pencere kipli olduğu
için setValue de olayları işler; ilerleme yüzdesi değişmeden uzun süren adımlar için en çok
0,1 saniyede bir ayrıca işlenir). İptal düğmesi geri bildirimi iptal eder; algoritma bir sonraki
ilerleme adımında bunu görür ve durur. Bu düzen offscreen testlerde de aynı çalışır. Bedeli:
algoritma ilerleme bildirmeden uzun süre çalışırsa arayüz o süre boyunca çizilmez; uzun
döngüler ilerleme bildirmelidir.
"""
from __future__ import annotations

import contextlib
import math
import time
import traceback
import unicodedata
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

try:  # QGIS içinde; saf Python testlerinde yalnız tahmin ve biçim işlevleri kullanılır
    from qgis.core import QgsProcessingFeedback as _GeriBildirimTabani
except ImportError:
    _GeriBildirimTabani = object

__all__ = [
    "ALAN_BENZERI",
    "GUNLUK_ETIKETI",
    "IPTAL_METNI",
    "ToplayanGeriBildirim",
    "hata_goster",
    "hata_metni",
    "islem_calistir",
    "katla",
    "katman_ekle",
    "sayi",
    "sutun_kutusunu_ayarla",
    "sutun_tahmin",
    "uyari_metni",
    "yuzde",
]

#: QgsMessageLog sekmesi.
GUNLUK_ETIKETI = "PLN3113 NİP"

#: İptal edilen koşunun uyarı listesine eklenen satır.
IPTAL_METNI = "İşlem iptal edildi; sonuç ve katman eklenmedi."

# ---------------------------------------------------------------------------
# A1. Sütun tahmini
# ---------------------------------------------------------------------------

#: Kendiliğinden seçilmeyen ölçü sütunlarının ad parçaları (kapasite ya da nüfus yerine alan
#: seçilmesin diye). Ad parçasının başında aranır: "alan_m2", "AdaAlani", "Shape_Area" elenir,
#: "kalan_kapasite" elenmez. Yalnız metin olmayan sütunlara uygulanır: "alan_kullanimi" bir
#: kullanım sütunudur ve fonksiyon aramasında seçilebilir.
ALAN_BENZERI = ("alan", "area", "m2", "km2", "hektar", "dekar", "donum", "yuzolcum", "shape",
                "uzunluk", "length", "cevre", "perimeter")

_TR_KATLAMA = str.maketrans({
    "İ": "i", "I": "i", "ı": "i", "Ç": "c", "ç": "c", "Ğ": "g", "ğ": "g", "Ö": "o", "ö": "o",
    "Ş": "s", "ş": "s", "Ü": "u", "ü": "u", "Â": "a", "â": "a", "Î": "i", "î": "i", "Û": "u",
    "û": "u"})

_METIN_TURU = 10  # QMetaType::QString == QVariant::String
_ON_EK_UZUNLUGU = 4  # bu uzunluktan kısa aday ve yasak sözcükleri yalnız tam parça eşleşir


def katla(metin) -> str:
    """Türkçe harf ve büyük-küçük harf duyarsız karşılaştırma biçimi.

    "KAPASİTE", "Kapasite", "KAPASITE" ve "kapasıte" -> "kapasite"; "NÜFUS" -> "nufus".
    """
    s = unicodedata.normalize("NFKD", str(metin).translate(_TR_KATLAMA))
    return "".join(c for c in s if not unicodedata.combining(c)).casefold()


def _parcalar(ad) -> list:
    """Ad parçaları: ayraçta (_ - boşluk .) ve küçük->büyük harf geçişinde bölünür, katlanır.

    "AdaAlani" -> ["ada", "alani"]; "NUFUSYogunluk" -> ["nufus", "yogunluk"]; "alan_m2" ->
    ["alan", "m2"]; "KAPASİTE" -> ["kapasite"].
    """
    s = str(ad)
    parcalar, simdiki, onceki = [], "", ""
    for i, c in enumerate(s):
        if not c.isalnum():
            if simdiki:
                parcalar.append(simdiki)
            simdiki, onceki = "", ""
            continue
        sonraki = s[i + 1] if i + 1 < len(s) else ""
        if simdiki and c.isupper() and (onceki.islower() or (onceki.isupper() and sonraki.islower())):
            parcalar.append(simdiki)
            simdiki = ""
        simdiki += c
        onceki = c
    if simdiki:
        parcalar.append(simdiki)
    return [katla(p) for p in parcalar]


_YUMUSAMA = {"k": "g", "p": "b", "t": "d"}  # ünsüz yumuşaması (katlanmış): uzunluk -> uzunluğu


def _parca_uyar(aday: str, parca: str) -> bool:
    """Aday parça ad parçasına uyar mı: aynısı ya da (4+ harfte) ekli hali.

    "kapasite"/"kapasitesi", "alan"/"alani"; son ünsüzü yumuşayan ek de sayılır:
    "uzunluk"/"uzunlugu", "yogunluk"/"yogunlugu".
    """
    if parca == aday:
        return True
    if len(aday) < _ON_EK_UZUNLUGU or len(parca) <= len(aday):
        return False
    if parca.startswith(aday):
        return True
    yumusak = _YUMUSAMA.get(aday[-1])
    return yumusak is not None and parca.startswith(aday[:-1] + yumusak)


def _dizi_eslesir(aday_p: list, alan_p: list, yalniz_son: bool) -> bool:
    """Aday parçaları ad parçaları içinde ardışık mı (son aday parçası ekli olabilir).

    ``yalniz_son``: yalnız adın sonundaki (sayı olmayan son parçada biten) dizi sayılır; Türkçe ad
    tamlamasında baş sözcük sondadır ("toplam_nufus" nüfustur, "nufus_yogunlugu" yoğunluktur).
    """
    k = len(aday_p)
    if yalniz_son:
        while alan_p and alan_p[-1].isdigit():
            alan_p = alan_p[:-1]
    if not k or k > len(alan_p):
        return False
    baslangiclar = [len(alan_p) - k] if yalniz_son else range(len(alan_p) - k + 1)
    for j in baslangiclar:
        if (all(aday_p[i] == alan_p[j + i] for i in range(k - 1))
                and _parca_uyar(aday_p[-1], alan_p[j + k - 1])):
            return True
    return False


def _alan_turu(alan):
    """QgsField -> "sayi", "metin" ya da "diger"."""
    with contextlib.suppress(AttributeError, TypeError):
        if alan.isNumeric():
            return "sayi"
    tur = None
    with contextlib.suppress(AttributeError, TypeError, ValueError):
        t = alan.type()
        tur = int(getattr(t, "value", t))
    return "metin" if tur == _METIN_TURU else "diger"


def _alan_listesi(kaynak) -> list:
    """Katman, QgsFields, QgsField dizisi, ad dizisi ya da (ad, tür) dizisi -> [(ad, tür)].

    Ad dizisinde tür bilinmez (None): tür süzgeci uygulanmaz, yasak sözcükler uygulanır.
    """
    if kaynak is None:
        return []
    alanlar = getattr(kaynak, "fields", None)
    if callable(alanlar):
        kaynak = alanlar()
    sonuc = []
    for alan in kaynak:
        if isinstance(alan, str):
            sonuc.append((alan, None))
        elif isinstance(alan, (tuple, list)):
            sonuc.append((str(alan[0]), alan[1] if len(alan) > 1 else None))
        else:
            sonuc.append((alan.name(), _alan_turu(alan)))
    return sonuc


def sutun_tahmin(kaynak, adaylar, tur=None, yasak=ALAN_BENZERI):
    """Aday adlardan katmanda bulunan en uygun sütunun adını döndürür; uygun sütun yoksa None.

    kaynak: QgsVectorLayer, QgsFields, QgsField dizisi; QGIS'siz testlerde ad dizisi ya da
    ("ad", "sayi"/"metin") çiftleri.
    adaylar: öncelik sırasıyla aday adlar ("kapasite", "capacity", "ogrenci" ...).
    tur: "metin" yalnız metin sütunu, "sayi" yalnız sayısal sütun seçer; None türe bakmaz.
    yasak: ALAN_BENZERI gibi ad parçaları; böyle adlı metin olmayan sütun hiç seçilmez. Gerçekten
    alan sütunu aranıyorsa ``yasak=()`` verin.

    Sıra: (1) tam ad; (2) Türkçe harf, büyük-küçük harf ve ayraç duyarsız tam ad ("KAPASİTE",
    "Kapasite", "brut nufus" / "BrutNufus"); (3) aday adın sonunda baş sözcük olarak geçtiği ad
    ("toplam_nufus", "okul_kapasitesi", "plan_fonksiyon"); (4) aday adın parça sınırında geçtiği ad
    ("nufus_toplam"). Her basamakta adaylar sırayla, sütunlar katmandaki sırayla denenir.
    """
    if tur not in (None, "metin", "sayi"):
        raise ValueError(f"sutun_tahmin: tur 'metin', 'sayi' ya da None olmalı, {tur!r} verildi.")
    yasak_p = [p for p in (_parcalar(y) for y in (yasak or ())) if p]
    uygun = []
    for ad, alan_turu in _alan_listesi(kaynak):
        if tur is not None and alan_turu is not None and alan_turu != tur:
            continue
        parcalar = _parcalar(ad)
        if alan_turu != "metin" and any(_dizi_eslesir(y, parcalar, False) for y in yasak_p):
            continue
        uygun.append((ad, parcalar))
    adaylar = [str(a) for a in (adaylar or ()) if str(a).strip()]
    if not uygun or not adaylar:
        return None
    for aday in adaylar:  # 1. tam ad
        for ad, _p in uygun:
            if ad == aday:
                return ad
    for aday in adaylar:  # 2. katlanmış, ayraçsız tam ad
        birlesik = "".join(_parcalar(aday))
        for ad, parcalar in uygun:
            if birlesik and "".join(parcalar) == birlesik:
                return ad
    for yalniz_son in (True, False):  # 3. baş sözcük, 4. parça sınırı
        for aday in adaylar:
            aday_p = _parcalar(aday)
            for ad, parcalar in uygun:
                if _dizi_eslesir(aday_p, parcalar, yalniz_son):
                    return ad
    return None


def sutun_kutusunu_ayarla(kutu, katman, adaylar, tur=None, yasak=ALAN_BENZERI, bos_birak=True):
    """Sütun kutusunu tahmine göre ayarlar; seçilen sütun adını (ya da None) döndürür.

    kutu: QgsFieldComboBox (katman verilirse ona bağlanır) ya da sütun adlarıyla dolu QComboBox.
    Tahmin yoksa ve ``bos_birak`` açıksa kutu boş bırakılır (QgsFieldComboBox'ta boş seçime izin
    verilir): ilk sütunun (ör. alan_m2) sessizce seçili kalması yerine sayfa "sütun seçin" der.
    Kutunun kendi süzgeci tahmin edilen sütunu göstermiyorsa tahmin yok sayılır; ``tur`` kutunun
    süzgeciyle uyumlu verilmelidir (sayısal süzgeçli kutuya ``tur="sayi"``).
    """
    if hasattr(kutu, "setField"):  # QgsFieldComboBox
        if katman is not None and (kutu.layer() is None or kutu.layer().id() != katman.id()):
            kutu.setLayer(katman)
        ad = sutun_tahmin(katman if katman is not None else kutu.layer(), adaylar, tur, yasak)
        if ad:
            kutu.setField(ad)
            if kutu.currentField() == ad:
                return ad
            ad = None
        if bos_birak:
            kutu.setAllowEmptyFieldName(True)
            kutu.setField("")
        return ad
    ad = sutun_tahmin(katman, adaylar, tur, yasak)
    i = kutu.findText(ad) if ad else -1
    if i >= 0:
        kutu.setCurrentIndex(i)
        return ad
    if bos_birak:
        kutu.setCurrentIndex(-1)
    return None


# ---------------------------------------------------------------------------
# A3. Türkçe sayı biçimi
# ---------------------------------------------------------------------------

def _ondalik(x):
    """Sayıyı Decimal'e çevirir; None, NULL, NaN, sonsuz ve sayı olmayan değer için None."""
    if x is None or (hasattr(x, "isNull") and not isinstance(x, (int, float)) and x.isNull()):
        return None
    try:
        if isinstance(x, Decimal):
            return x if x.is_finite() else None
        if isinstance(x, int):
            return Decimal(x)
        f = float(x)
    except (TypeError, ValueError, InvalidOperation):
        return None
    if not math.isfinite(f):
        return None
    return Decimal(repr(f))


def sayi(x, basamak: int = 0) -> str:
    """Türkçe sayı: binlik nokta, ondalık virgül, sabit basamak.

    sayi(12345) -> "12.345"; sayi(36.444, 2) -> "36,44"; sayi(0.068, 3) -> "0,068";
    sayi(-1234.5, 1) -> "-1.234,5". Yarım değer yukarı yuvarlanır (Excel gibi: 2,675 -> 2,68).
    None, NULL, NaN ve sayı olmayan değer "-" olur.
    """
    d = _ondalik(x)
    if d is None:
        return "-"
    basamak = max(0, int(basamak))
    q = d.quantize(Decimal(1).scaleb(-basamak), rounding=ROUND_HALF_UP)
    if q == 0:
        q = abs(q)  # "-0,00" yazılmaz
    metin = f"{q:,.{basamak}f}"
    return metin.replace(",", "\0").replace(".", ",").replace("\0", ".")


def yuzde(x, basamak: int = 2, oran: bool = False, isaret: bool = False) -> str:
    """Türkçe yüzde, işaret yüzde simgesinin önünde: yuzde(36.444) -> "%36,44".

    ``x`` yüzde birimindedir (36,44); 0-1 arası oran için ``oran=True`` (yuzde(0.3644, oran=True)
    -> "%36,44"). Eksi değer "-%5,00" yazılır (yüzde işaretinden sonra değil); ``isaret=True`` artıyı da
    yazar ("+%5,00"); boş değer "-".
    """
    d = _ondalik(x)
    if d is None:
        return "-"
    if oran:
        d = d * 100
    metin = sayi(abs(d), basamak)
    eksi = d < 0 and metin.strip("0,.") != ""
    return ("-%" if eksi else "+%" if isaret and d > 0 and metin.strip("0,.") != "" else "%") + metin


def uyari_metni(uyarilar, en_fazla: int = 8) -> str:
    """Sonuç penceresine eklenecek uyarı bölümü: "\\n\\nUyarılar:\\n- ..."; uyarı yoksa "".

    Aynı satır bir kez yazılır; ``en_fazla`` satırdan sonrası "(+N uyarı daha)" olur.
    """
    tekil = []
    for u in uyarilar or ():
        u = str(u).strip()
        if u and u not in tekil:
            tekil.append(u)
    if not tekil:
        return ""
    satirlar = [f"- {u}" for u in tekil[:en_fazla]]
    if len(tekil) > en_fazla:
        satirlar.append(f"(+{len(tekil) - en_fazla} uyarı daha)")
    return "\n\nUyarılar:\n" + "\n".join(satirlar)


# ---------------------------------------------------------------------------
# A3. Hata iletisi
# ---------------------------------------------------------------------------

def hata_metni(exc) -> str:
    """Hatanın kısa Türkçe metni (iz olmadan).

    QgsProcessingException algoritmanın kendi iletisidir ve olduğu gibi gösterilir; Processing
    Python hatasını izle iletirse yalnız son satır alınır. Öteki hatalar beklenmeyen hatadır.
    """
    ileti = str(exc).strip()
    satirlar = [s.strip() for s in ileti.splitlines() if s.strip()]
    if satirlar and satirlar[0].startswith("Traceback"):
        return f"Beklenmeyen bir hata oluştu ({satirlar[-1][:200]})."
    if type(exc).__name__ == "QgsProcessingException" and ileti:
        return ileti if len(ileti) <= 600 else ileti[:600] + "…"
    ayrinti = f"{type(exc).__name__}: {ileti}" if ileti else type(exc).__name__
    return f"Beklenmeyen bir hata oluştu ({ayrinti[:200]})."


def _gunluge_yaz(metin: str, duzey: str = "Critical") -> None:
    from qgis.core import Qgis, QgsMessageLog
    QgsMessageLog.logMessage(metin, GUNLUK_ETIKETI, getattr(Qgis.MessageLevel, duzey))


def hata_goster(ebeveyn, baslik: str, exc) -> str:
    """Kısa Türkçe hata iletisi gösterir, tam izi QgsMessageLog'a ("PLN3113 NİP") yazar.

    Gösterilen kısa metni döndürür (sonuç penceresine ya da uyarı listesine eklemek için).
    """
    from qgis.PyQt.QtWidgets import QMessageBox
    iz = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    _gunluge_yaz(f"{baslik}: {iz}")
    metin = hata_metni(exc)
    QMessageBox.critical(ebeveyn, baslik, metin + "\n\nAyrıntı: Görünüm > Paneller > Mesaj "
                                                  f"Kayıtları, '{GUNLUK_ETIKETI}' sekmesi.")
    return metin


# ---------------------------------------------------------------------------
# A2. İşlem çalıştırıcı
# ---------------------------------------------------------------------------

class ToplayanGeriBildirim(_GeriBildirimTabani):
    """pushInfo, pushWarning ve reportError metinlerini toplayan QgsProcessingFeedback.

    ``bilgiler``, ``uyarilar``, ``hatalar``: gelen metinler, geliş sırasıyla. ``metin_dinleyici``
    verilirse setProgressText metni ona da gider (ilerleme penceresinin etiketi).
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.bilgiler = []
        self.uyarilar = []
        self.hatalar = []
        self.metin_dinleyici = None

    def pushInfo(self, info):
        self.bilgiler.append(str(info))
        super().pushInfo(info)

    def pushWarning(self, warning):
        self.uyarilar.append(str(warning))
        super().pushWarning(warning)

    def reportError(self, error, fatalError=False):
        self.hatalar.append(str(error))
        super().reportError(error, fatalError)

    def setProgressText(self, text):
        if self.metin_dinleyici is not None:
            self.metin_dinleyici(str(text))
        super().setProgressText(text)


_OLAY_ARALIGI = 0.1  # s; ilerleme yüzdesi değişmese de olaylar en çok bu aralıkla işlenir
_calisiyor = [False]  # iç içe koşuyu önler (olay işlenirken ikinci bir düğme tıklaması)


def _tekil(satirlar) -> list:
    sonuc = []
    for s in satirlar:
        s = str(s).strip()
        if s and s not in sonuc:
            sonuc.append(s)
    return sonuc


def _algoritma_adi(algoritma) -> str:
    if hasattr(algoritma, "displayName"):
        return algoritma.displayName()
    from qgis.core import QgsApplication
    alg = QgsApplication.processingRegistry().algorithmById(str(algoritma))
    return alg.displayName() if alg is not None else str(algoritma)


def _katmana_cevir(deger, ad: str):
    """Processing çıktısı (katman, katman kimliği ya da dosya yolu) -> geçerli QgsMapLayer ya da None."""
    import os

    from qgis.core import QgsMapLayer, QgsProject, QgsVectorLayer
    if isinstance(deger, QgsMapLayer):
        return deger if deger.isValid() else None
    if isinstance(deger, str) and deger:
        katman = QgsProject.instance().mapLayer(deger)
        if katman is not None and katman.isValid():
            return katman
        if os.path.exists(deger.split("|")[0]):
            katman = QgsVectorLayer(deger, ad, "ogr")
            if katman.isValid():
                return katman
    return None


def katman_ekle(katman, ad=None, degistir=True, hazirla=None):
    """Katmanı projeye ekler; ``degistir`` açıksa aynı adlı önceki katmanlar kaldırılır.

    Yeni katman, yerini aldığı ilk katmanın katman ağacındaki yerine (aynı grup, aynı sıra)
    girer; önceki yoksa projeye olağan biçimde eklenir. ``hazirla(katman)`` eklemeden önce
    çağrılır (stil). Eklenen katmanı döndürür.
    """
    from qgis.core import QgsProject
    proje = QgsProject.instance()
    if ad:
        katman.setName(ad)
    if hazirla is not None:
        hazirla(katman)
    eskiler = [k for k in proje.mapLayersByName(katman.name()) if k.id() != katman.id()] if degistir else []
    if katman.id() in proje.mapLayers():
        for eski in eskiler:
            proje.removeMapLayer(eski.id())
        return katman
    grup, sira = None, -1
    if eskiler:
        eski_kimlik = eskiler[0].id()
        dugum = proje.layerTreeRoot().findLayer(eski_kimlik)
        if dugum is not None and dugum.parent() is not None:
            grup = dugum.parent()
            sira = next((i for i, c in enumerate(grup.children())
                         if getattr(c, "layerId", lambda: None)() == eski_kimlik), -1)
    if grup is not None:
        proje.addMapLayer(katman, False)
        grup.insertLayer(sira, katman)
    else:
        proje.addMapLayer(katman)
    for eski in eskiler:  # kimlik önceden okundu: removeMapLayer nesneyi siler
        proje.removeMapLayer(eski.id())
    return katman


def islem_calistir(ebeveyn, algoritma, parametreler, *, baslik=None, katmanlar=None,
                   degistir=True, hazirla=None, geri_bildirim=None, hata_bildir=True):
    """Processing algoritmasını panelden İptal düğmeli ilerleme penceresiyle koşar.

    Döndürür ``(ok, sonuclar, uyarilar)``:
    - başarı: ``(True, sonuçlar, uyarılar)``; geçici çıktılar katman nesnesidir;
    - iptal: ``(False, {}, uyarılar + [IPTAL_METNI])``; algoritma yarım çıktıyla dönse bile hiçbir
      katman eklenmez, çıktı atılır;
    - hata: ``(False, {}, uyarılar + [kısa hata metni])``; ``hata_bildir`` açıksa hata_goster ile
      gösterilir, iz günlüğe yazılır.
    ``uyarilar``: algoritmanın pushWarning ve reportError metinleri (tekil, geliş sırasıyla);
    pushInfo satırları ``geri_bildirim.bilgiler`` içindedir.

    algoritma: "pln3113:nip_2sfca_yeterlilik" gibi kimlik ya da algoritma nesnesi.
    katmanlar: {çıktı adı: katman adı}; başarıda bu çıktılar adlandırılır, ``hazirla(çıktı adı,
    katman)`` ile stillenir ve projeye eklenir (``degistir`` açıksa aynı adlı önceki katmanın
    yerine). Eklenen katmanlar ``sonuclar`` içinde de katman nesnesi olarak döner.
    geri_bildirim: ToplayanGeriBildirim (bilgi satırları ya da ek sinyaller için); verilmezse
    yenisi kurulur.
    """
    from qgis.PyQt.QtCore import QCoreApplication, Qt
    from qgis.PyQt.QtWidgets import QProgressDialog

    if _calisiyor[0]:
        return False, {}, ["Başka bir işlem sürüyor; önce onun bitmesini bekleyin."]
    fb = geri_bildirim if geri_bildirim is not None else ToplayanGeriBildirim()
    baslik = baslik or _algoritma_adi(algoritma)

    pencere = QProgressDialog(f"{baslik} sürüyor…", "İptal", 0, 100, ebeveyn)
    pencere.setWindowTitle(baslik)
    pencere.setWindowModality(Qt.WindowModality.ApplicationModal)
    pencere.setMinimumDuration(0)
    pencere.setAutoClose(False)
    pencere.setAutoReset(False)
    pencere.setValue(0)
    son_olay = [time.monotonic()]

    def ilerleme(deger):
        pencere.setValue(int(max(0.0, min(100.0, float(deger)))))  # kipli: olayları da işler
        simdi = time.monotonic()
        if simdi - son_olay[0] >= _OLAY_ARALIGI:
            son_olay[0] = simdi
            QCoreApplication.processEvents()

    pencere.canceled.connect(fb.cancel)
    fb.progressChanged.connect(ilerleme)
    if hasattr(fb, "metin_dinleyici"):
        fb.metin_dinleyici = pencere.setLabelText
    pencere.show()
    QCoreApplication.processEvents()

    sonuclar, hata = {}, None
    _calisiyor[0] = True
    try:
        import processing
        sonuclar = processing.run(algoritma, parametreler, feedback=fb)
    except Exception as exc:  # algoritma ya da Processing hatası: aşağıda bildirilir
        hata = exc
    finally:
        _calisiyor[0] = False
        iptal = fb.isCanceled()
        # Önce bağlar kopar: QProgressDialog kapanırken canceled yayar, başarıyı iptale çevirmesin.
        with contextlib.suppress(TypeError, RuntimeError):
            fb.progressChanged.disconnect(ilerleme)
        with contextlib.suppress(TypeError, RuntimeError):
            pencere.canceled.disconnect(fb.cancel)
        if hasattr(fb, "metin_dinleyici"):
            fb.metin_dinleyici = None
        pencere.hide()
        pencere.deleteLater()

    uyarilar = _tekil(list(getattr(fb, "uyarilar", [])) + list(getattr(fb, "hatalar", [])))
    if iptal:
        sonuclar = {}  # yarım çıktı atılır; geçici katmanlar Python'a aitti, burada silinir
        _gunluge_yaz(f"{baslik}: kullanıcı iptal etti; çıktı eklenmedi.", "Info")
        return False, {}, uyarilar + [IPTAL_METNI]
    if hata is not None:
        kisa = hata_goster(ebeveyn, baslik, hata) if hata_bildir else hata_metni(hata)
        if not hata_bildir:
            _gunluge_yaz(f"{baslik}: " + "".join(
                traceback.format_exception(type(hata), hata, hata.__traceback__)))
        return False, {}, _tekil(uyarilar + [kisa])

    sonuclar = dict(sonuclar or {})
    for anahtar, ad in (katmanlar or {}).items():
        katman = _katmana_cevir(sonuclar.get(anahtar), ad)
        if katman is None:
            continue
        katman_ekle(katman, ad, degistir,
                    (lambda k, a=anahtar: hazirla(a, k)) if hazirla is not None else None)
        sonuclar[anahtar] = katman
    return True, sonuclar, uyarilar
