# -*- coding: utf-8 -*-
"""MPYY 1.1.7 NİP yol platformu: orta akstan Yolorta + DigerYolNesneleri + AdaKenari.

Ek-1e kataloğu NİP'teki yolları (otoyol, birinci ve ikinci derece yol) üç
tabloya birlikte çizilen kayıtlar olarak tanımlar: "Yolorta + AdaKenari +
DigerYolNesneleri". Bu modül planX CAD Drafting Toolset'teki yol aracının
mantığını izler: yol profili (şerit, refüj, kaldırım) verilir, orta aks
çizilir, platform bileşenleri aksa paralel bantlar olarak üretilir.

- Yolorta: orta aks; YolTip ve YolGenisligi (toplam platform genişliği).
- DigerYolNesneleri: TasitYolu, Refuj ve Kaldirim poligonları.
- AdaKenari: platformun iki dış kenarı (AdaKenariCizgiTip = Onerilen).

Yeni yol var olan bir yolu kestiğinde kavşak çözülür: var olan taşıt yolu
korunur, var olan kaldırım ve refüj yeni taşıt yolunun geçtiği yerde açılır,
yeni bileşenler var olanlardan çıkarılır, ada kenarları karşı yolun
platformunda kesilir. Böylece DigerYolNesneleri kendi içinde çakışmaz.
Ardından kavşak köşeleri yuvarlanır (kavsak_yuvarla): ada kenarı köşe
yarıçapıyla, bordür onunla eş merkezli (köşe yarıçapı + kaldırım) yayla.
"""
from __future__ import annotations

import contextlib
import math
from dataclasses import dataclass

from qgis.core import (
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsGeometryParameters,
    QgsPointXY,
    QgsWkbTypes,
)

from .guvenli_dizin import dizine_ekle
from .compat import CAP_FLAT, JOIN_MITER, SIDE_LEFT, SIDE_RIGHT


# Tek adımda geri alma: bir işlemin (yol çizme, ağ kurma, düğümlerde bölme) bütün katmanlardaki
# düzenleme adımları aynı etiketi taşır ("⟨ağ 12⟩"); canlı izleyici bir Ctrl+Z ile hepsini, ağ
# kurmayı tetikleyen aks düzenlemesiyle birlikte geri alır (maptools/yol_agi_izleyici.py).
_ETIKET = [None]  # etkin işlemin etiket numarası
_ETIKET_SAYACI = [0]
KALICI_ETIKETLER = set()  # bir katmanı kaydedilmiş işlemler: geri alınırsa ağ yeniden kurulur
KOMUT_KANCALARI = []  # f(gerçek katman, numara): etiketli düzenleme adımı açılınca


# Uzun işlemlerde ilerleme ve iptal: arayüz bir işlev bağlar (maptools/yol_agi_izleyici.IlerlemePenceresi).
# İşlev False dönerse IslemIptal atılır; ağ yazımı (_Duzenleme) ve kavşak çözümü (tek_islem) değişiklikleri
# geri alır. Bağlı işlev yoksa (canlı izleyici, testler) _ilerle hiçbir şey yapmaz.
_ILERLEME = [None]  # f(oran 0..1, metin) -> bool (False: iptal)


class IslemIptal(Exception):
    """Kullanıcı uzun işlemi iptal etti. ValueError değildir: yol başına yakalanan hatalara karışmaz."""


def _ilerle(oran: float, metin: str = "") -> None:
    f = _ILERLEME[0]
    if f is not None and f(max(0.0, min(1.0, oran)), metin) is False:
        raise IslemIptal("İşlem iptal edildi; değişiklikler geri alındı.")


def etiket_no(metin: str):
    """Düzenleme adımı adındaki etiket numarası; etiketsizse None."""
    i = metin.rfind("⟨ağ ") if metin else -1
    if i < 0 or not metin.endswith("⟩"):
        return None
    try:
        return int(metin[i + 4:-1])
    except ValueError:
        return None


class geri_alma_etiketi:
    """İç içe kullanılabilir: en dıştaki bağlam yeni etiket açar, içtekiler onu paylaşır."""

    def __enter__(self):
        self.yeni = _ETIKET[0] is None
        if self.yeni:
            _ETIKET_SAYACI[0] += 1
            _ETIKET[0] = _ETIKET_SAYACI[0]
        return _ETIKET[0]

    def __exit__(self, *_):
        if self.yeni:
            _ETIKET[0] = None
        return False


# beginEditCommand eklentiden açılırken 1: editCommandStarted'ı dinleyen izleyiciler (yeni ada üstte) komutun
# eklentinin mi, QGIS'in (yapıştırma, nesne ekleme) mi olduğunu buradan ayırır.
EKLENTI_KOMUTU = [0]


def eklenti_komutu_ac(katman, ad: str) -> None:
    """Eklentinin düzenleme komutu: beginEditCommand, eklentiden açıldığı işaretlenerek."""
    EKLENTI_KOMUTU[0] += 1
    try:
        katman.beginEditCommand(ad)
    finally:
        EKLENTI_KOMUTU[0] -= 1


def komut_ac(katman, ad: str) -> None:
    """beginEditCommand; etkin işlem varsa adına etiketi ekler ve kancalara bildirir."""
    n = _ETIKET[0]
    eklenti_komutu_ac(katman, f"{ad} ⟨ağ {n}⟩" if n else ad)
    if n:
        for kanca in list(KOMUT_KANCALARI):
            kanca(_alt(katman), n)


def _kaydedildi(katman) -> None:
    """İşlem projedeki bir katmanı kaydetti: geri alınamaz (geçici kurma katmanları sayılmaz)."""
    from qgis.core import QgsProject
    if _ETIKET[0] and QgsProject.instance().mapLayer(_alt(katman).id()) is not None:
        KALICI_ETIKETLER.add(_ETIKET[0])

YOL_TIPLERI = (
    ("ErismeKontrolluKarayoluOtoyol", "Erişme Kontrollü Karayolu (Otoyol)"),
    ("1DereceYol", "Birinci Derece Yol"),
    ("2DereceYol", "İkinci Derece Yol"),
)
IKINCI_DERECE = "2DereceYol"  # Ek-1e NİP: refüjsüz (cephe çizgisi + kaldırım)

# Çıkmaz uçta dönüş cebi biçimi (Yolorta DonusCebiTipi; alan yoksa ya da boşsa daire). Daire: taşıt yolu
# DonusCebi yarıçaplı daireye açılır. Çekiç (T): yolun ucunda aksa dik iki kol; DonusCebi kol yarı uzunluğu
# (akstan kol ucuna), kol genişliği DonusCebiKolGenisligi (boşsa taşıt yolu genişliği), en az 6,1 m.
# 6,1 m (20 ft): International Fire Code 2021, Appendix D, D103.4 çekiç dönüş alanının kol genişliği
# (zero2urbanplanning HAMMERHEAD_MIN_WIDTH ile aynı kaynak). Kol yarı uzunluğu varsayılanı 9,0 m çalışma
# değeridir (v1.13 geliştirme seti); IFC'nin itfaiye için 120 ft çekici yarıda 18,3 m'dir, gerekirse panelden verilir.
DAIRE, CEKIC = "Daire", "Cekic"
DONUS_CEBI_TIPLERI = ((DAIRE, "Daire"), (CEKIC, "Çekiç (T)"))
CEKIC_KOL_YARI_UZUNLUGU = 9.0
CEKIC_EN_AZ_KOL = 6.1

TASIT_YOLU, REFUJ, KALDIRIM = "TasitYolu", "Refuj", "Kaldirim"
NESNE_TIP_ALANI = "DigerYolNesneTip"
ADA_KENARI_TIPI = "Onerilen"
ADA_KENARI_KALINLIK = 0.8  # Ek-1e NİP cephe çizgisi (mm)

_SEGMENTS = 8
_MITER_LIMIT = 2.0
_EPS_AREA = 0.01
_EPS_LENGTH = 0.01

# Kesişim ve fark 1 µm ızgarada (GEOS sabit hassasiyetli bindirme). Platform bileşenleri
# ayrı tamponlardan üretildiği için ortak kenarları bit düzeyinde çakışmaz; kayan noktalı
# bindirme bu kenarlarda kimi zaman poligon parçası düşürüyordu (döndürülmüş refüjlü ağda bir
# yolun refüjü uzak bir kavşakta kayboluyor, kavşak kutusu ikiye bölünüyordu). Birleşim
# kayan noktada kalır: ızgaralı birleşim büyük ağda dört kat yavaş, parça düşürmesi görülmedi.
_HASSAS = QgsGeometryParameters()
_HASSAS.setGridSize(1e-6)


# Bindirme GEOS hatası verince QGIS sessizce null geometri döndürür (meşru boş sonuç null değildir) ve
# parça kaybolur. İki durum görüldü: sıfır kalınlıklı çatlak taşıyan girdide ızgaralı bindirme (yerel kurmanın
# kırpılmış platformunda L köşesinin kapanış dolgusu kayboluyordu) ve geçersiz bir birleşim (bir yolun bütün
# kaldırımı düşüyordu). Hata olursa sırayla kayan noktada, sonra girdiler onarılarak yeniden hesaplanır.
def _onarilmis(g: QgsGeometry) -> QgsGeometry:
    if g.isNull() or g.isGeosValid():
        return g
    return _polygonal(g.makeValid()) or g


def _bindir(a: QgsGeometry, b: QgsGeometry, islem: str) -> QgsGeometry:
    sonuc = getattr(a, islem)(b, _HASSAS)
    if not sonuc.isNull() or a.isNull() or b.isNull():
        return sonuc
    sonuc = getattr(a, islem)(b)
    if not sonuc.isNull():
        return sonuc
    a, b = _onarilmis(a), _onarilmis(b)
    sonuc = getattr(a, islem)(b, _HASSAS)
    return getattr(a, islem)(b) if sonuc.isNull() else sonuc


def hassas_fark(a: QgsGeometry, b: QgsGeometry) -> QgsGeometry:
    """a - b, 1 µm ızgarada; GEOS hata verirse kayan noktada, o da olmazsa girdiler onarılarak."""
    return _bindir(a, b, "difference")


def hassas_kesisim(a: QgsGeometry, b: QgsGeometry) -> QgsGeometry:
    """a ∩ b, 1 µm ızgarada; GEOS hata verirse kayan noktada, o da olmazsa girdiler onarılarak."""
    return _bindir(a, b, "intersection")


VARSAYILAN_KOSE_YARICAPI = 3.0


@dataclass
class YolProfili:
    """Yol enkesiti. Uzunluklar metredir; şerit sayısı her yön içindir."""

    yol_tipi: str = "2DereceYol"
    serit_sayisi: int = 1
    serit_genisligi: float = 3.5
    refuj: float = 0.0
    sol_kaldirim: float = 2.0
    sag_kaldirim: float = 2.0
    tek_yon: bool = False
    # Kavşakta ada köşesi yarıçapı (m); 0 ise köşe yuvarlanmaz. Varsayılan onaylı imar planlarındaki
    # ada köşesi yaylarının ortancası (2-3 m); 8 m plan pratiğinin üst ondalığındaydı.
    kose_yaricapi: float = VARSAYILAN_KOSE_YARICAPI
    # Çıkmaz uçta dönüş cebi (m); 0 ise yok. Daire: taşıt yolu yarıçapı; çekiç: kol yarı uzunluğu.
    donus_cebi: float = 0.0
    donus_cebi_tipi: str = "Daire"  # DONUS_CEBI_TIPLERI: "Daire" ya da "Cekic" (T biçimli çekiç)
    donus_cebi_kol: float = 0.0  # çekiç kol genişliği (m); 0 ise taşıt yolu genişliği, en az CEKIC_EN_AZ_KOL

    @property
    def tasit_genisligi(self) -> float:
        yon = 1 if self.tek_yon else 2
        return yon * self.serit_sayisi * self.serit_genisligi

    @property
    def toplam_genislik(self) -> float:
        refuj = 0.0 if self.tek_yon else self.refuj
        return self.tasit_genisligi + refuj + self.sol_kaldirim + self.sag_kaldirim

    def dogrula(self) -> list[str]:
        hatalar = []
        if self.yol_tipi not in {kod for kod, _ in YOL_TIPLERI}:
            hatalar.append(f"Bilinmeyen yol tipi: {self.yol_tipi}")
        if self.serit_sayisi < 1:
            hatalar.append("Şerit sayısı en az 1 olmalı.")
        if self.serit_genisligi <= 0:
            hatalar.append("Şerit genişliği 0'dan büyük olmalı.")
        if min(self.refuj, self.sol_kaldirim, self.sag_kaldirim) < 0:
            hatalar.append("Refüj ve kaldırım genişlikleri negatif olamaz.")
        if self.kose_yaricapi < 0:
            hatalar.append("Kavşak köşe yarıçapı negatif olamaz.")
        if self.donus_cebi < 0:
            hatalar.append("Dönüş cebi yarıçapı negatif olamaz.")
        if self.donus_cebi_tipi not in {kod for kod, _ in DONUS_CEBI_TIPLERI}:
            hatalar.append(f"Bilinmeyen dönüş cebi biçimi: {self.donus_cebi_tipi}")
        if self.donus_cebi_kol < 0:
            hatalar.append("Çekiç kol genişliği negatif olamaz.")
        return hatalar

    @classmethod
    def genislikten(cls, yol_tipi: str, toplam: float, kaldirim: float = 0.0, refuj: float = 0.0,
                    kose_yaricapi: float = VARSAYILAN_KOSE_YARICAPI):
        """Yalnız toplam genişliği bilinen bir Yolorta için profil (tek şerit = tüm taşıt yolu)."""
        tasit = toplam - 2 * kaldirim - refuj
        if tasit <= 0:
            raise ValueError(
                f"Toplam genişlik ({toplam:g} m) kaldırım ve refüje yetmiyor; taşıt yolu {tasit:g} m olur."
            )
        return cls(yol_tipi=yol_tipi, serit_sayisi=1, serit_genisligi=tasit / 2.0, refuj=refuj,
                   sol_kaldirim=kaldirim, sag_kaldirim=kaldirim, tek_yon=False, kose_yaricapi=kose_yaricapi)


ENKESIT_ALANLARI = ("YolTip", "YolGenisligi", "SolSeritSayisi", "SagSeritSayisi", "SeritGenisligi",
                    "RefujGenisligi", "SolKaldirimGenisligi", "SagKaldirimGenisligi", "KoseYaricapi", "DonusCebi",
                    "DonusCebiTipi", "DonusCebiKolGenisligi")


def profil_alanlardan(feature, kaldirim: float = 0.0, refuj: float = 0.0,
                      kose_yaricapi: float = VARSAYILAN_KOSE_YARICAPI) -> YolProfili:
    """Yolorta nesnesinin enkesit alanlarından profil; alanlar boşsa YolGenisligi ile genislikten().

    Sol ya da sağ şerit sayısı 0 ise yol tek yönlüdür. Şerit sayıları farklı çift yönlü
    yolda taşıt yolu toplam genişliği korunarak aksa ortalanır.
    """
    adlar = feature.fields().names()

    def deger(ad):
        if ad not in adlar:
            return None
        v = feature[ad]
        if v is None or (hasattr(v, "isNull") and v.isNull()) or str(v) == "":
            return None
        return float(v)

    tip = str(feature["YolTip"]) if "YolTip" in adlar and feature["YolTip"] else "2DereceYol"
    # Kavşak köşe yarıçapı yolun kendi alanından; alan yoksa ya da boşsa verilen değer.
    r = deger("KoseYaricapi")
    kose_yaricapi = kose_yaricapi if r is None else r
    profil = _profil_alanlardan(deger, tip, kaldirim, refuj, kose_yaricapi)
    profil.donus_cebi = deger("DonusCebi") or 0.0
    # Dönüş cebi biçimi: alan yoksa (eski plan) ya da boşsa daire.
    tip = feature["DonusCebiTipi"] if "DonusCebiTipi" in adlar else None
    tip = "" if tip is None or (hasattr(tip, "isNull") and tip.isNull()) else str(tip).strip()
    profil.donus_cebi_tipi = CEKIC if tip.lower() in ("cekic", "çekiç") else DAIRE
    profil.donus_cebi_kol = deger("DonusCebiKolGenisligi") or 0.0
    return profil


def _profil_alanlardan(deger, tip, kaldirim, refuj, kose_yaricapi) -> YolProfili:
    sol, sag, w = deger("SolSeritSayisi"), deger("SagSeritSayisi"), deger("SeritGenisligi")
    if w and (sol or sag):
        sol, sag = int(sol or 0), int(sag or 0)
        sk, gk, rf = deger("SolKaldirimGenisligi"), deger("SagKaldirimGenisligi"), deger("RefujGenisligi")
        ortak = dict(yol_tipi=tip, sol_kaldirim=kaldirim if sk is None else sk,
                     sag_kaldirim=kaldirim if gk is None else gk, kose_yaricapi=kose_yaricapi)
        if sol == 0 or sag == 0:
            return YolProfili(serit_sayisi=sol + sag, serit_genisligi=w, tek_yon=True, **ortak)
        if sol == sag:
            return YolProfili(serit_sayisi=sol, serit_genisligi=w, refuj=refuj if rf is None else rf, **ortak)
        return YolProfili(serit_sayisi=1, serit_genisligi=(sol + sag) * w / 2.0,
                          refuj=refuj if rf is None else rf, **ortak)
    genislik = deger("YolGenisligi")
    if genislik is None:
        raise ValueError("YolGenisligi ve enkesit alanları boş.")
    return YolProfili.genislikten(tip, genislik, kaldirim, refuj, kose_yaricapi)


class TurluKatman:
    """Birleşik şemada tek bir MPYY türünü (ör. alan katmanındaki DigerYolNesneleri)
    ayrı bir katman gibi gösterir: okuma türe göre süzülür, eklenen nesneye tür ve
    plan fonksiyonu yazılır. Diğer bütün çağrılar alttaki katmana gider."""

    def __init__(self, layer, tur: str, sinif: str):
        self.layer = layer
        self.tur = tur
        self.sinif = sinif

    def __getattr__(self, name):
        return getattr(self.layer, name)

    def getFeatures(self, request=None):
        request = QgsFeatureRequest(request) if request is not None else QgsFeatureRequest()
        if request.filterType() in (QgsFeatureRequest.FilterType.FilterFid, QgsFeatureRequest.FilterType.FilterFids):
            # İstek tek süzgeç taşır: ifade eklemek fid süzgecini silerdi; fid'ler zaten açık.
            return self.layer.getFeatures(request)
        request.combineFilterExpression(f"\"mpyy_tur\" = '{self.tur}'")
        if self.tur == "AdaKenari" and self.layer.fields().indexFromName("ElleKenar") >= 0:
            # Elle çizilmiş (yolsuz) ada kenarı yol motorunun değildir: silinmez, kesilmez, yeniden kurulmaz.
            request.combineFilterExpression("coalesce(\"ElleKenar\", 0) = 0")
        return self.layer.getFeatures(request)

    def tur_nitelikleri(self, nitelik: dict) -> dict:
        """Türe ait sabit nitelikler: mpyy_tur, plan fonksiyonu, üst grup ve alt sınıf."""
        from .nip_birlesik import fonksiyon_satiri
        out = {"mpyy_tur": self.tur}
        satir = fonksiyon_satiri(self.tur, {**nitelik, "mpyy_tur": self.tur}, self.sinif)
        if satir:
            out.update({"fonksiyon": satir["fonksiyon"], "ust_grup": satir["detay_sinifi"],
                        "alt_sinif": satir["detay_alt_sinifi"]})
        return out

    def addFeature(self, feature, *args):
        from .nip_birlesik import fonksiyon_satiri
        fields = feature.fields()
        nitelik = {f.name(): feature[f.name()] for f in fields}
        feature.setAttribute(fields.indexOf("mpyy_tur"), self.tur)
        satir = fonksiyon_satiri(self.tur, nitelik, self.sinif)
        if satir:
            for alan, deger in (("fonksiyon", satir["fonksiyon"]), ("ust_grup", satir["detay_sinifi"]),
                                ("alt_sinif", satir["detay_alt_sinifi"])):
                if fields.indexOf(alan) >= 0:
                    feature.setAttribute(fields.indexOf(alan), deger)
        return self.layer.addFeature(feature, *args)


def _alt(katman):
    return getattr(katman, "layer", katman)


_TOPLU = [0]


def _varsayilanlari_yaz(katman, tanimlar) -> None:
    """Varsayılan tanımlarını sinyalsiz yazar: her tanım updatedFields yayar, açık öznitelik tablosu ve form
    yeniden kurulurdu (toplu yazım tanımları işlemin başında kapatıp sonunda geri açar)."""
    if not tanimlar:
        return
    eski = katman.blockSignals(True)
    try:
        for i, tanim in tanimlar:
            katman.setDefaultValueDefinition(i, tanim)
    finally:
        katman.blockSignals(eski)


class toplu_duzenleme:
    """Yol motorunun toplu yazımı: Kontrol hesapları askıda, "güncellemede uygula"
    varsayılanları kapalı.

    Her changeGeometry güncellemede uygulanan varsayılanlar için nesneyi bütün alanlarıyla
    okur; Kontrol sanal alanının çakışma ve sınır denetimleri her parça için yeniden
    hesaplanır. Çıkışta değişen ve eklenen nesnelerin son düzenleme tarihi bir kez yazılır,
    varsayılanlar geri yüklenir. İç içe kullanılabilir; yalnız en dıştaki etkilidir.
    """

    def __init__(self, katmanlar):
        self.katmanlar = []
        for k in katmanlar:
            if k is not None and all(_alt(k) is not x for x in self.katmanlar):
                self.katmanlar.append(_alt(k))

    def __enter__(self):
        _TOPLU[0] += 1
        self.dis = _TOPLU[0] == 1
        if not self.dis:
            return self
        from .nip_checks import kontrolleri_askiya_al
        self._askida = kontrolleri_askiya_al()
        self._askida.__enter__()
        self._eski = []
        self._degisen = {id(k): set() for k in self.katmanlar}
        self._baglar = []
        from qgis.core import QgsDefaultValue
        for k in self.katmanlar:
            kapat = []
            for i in range(k.fields().count()):
                d = k.defaultValueDefinition(i)
                if d.isValid() and d.applyOnUpdate():
                    self._eski.append((k, i, d))
                    kapat.append((i, QgsDefaultValue(d.expression(), False)))
            _varsayilanlari_yaz(k, kapat)
            kume = self._degisen[id(k)]
            for sinyal in (k.geometryChanged, k.featureAdded):
                yuva = (lambda fid, *_a, kume=kume: kume.add(fid))
                sinyal.connect(yuva)
                self._baglar.append((sinyal, yuva))
        return self

    def __exit__(self, *_):
        _TOPLU[0] -= 1
        if not self.dis:
            return False
        for sinyal, yuva in self._baglar:
            try:
                sinyal.disconnect(yuva)
            except (TypeError, RuntimeError):
                pass
        from qgis.PyQt.QtCore import QDateTime
        simdi = QDateTime.currentDateTime()
        for k in self.katmanlar:
            i = k.fields().indexOf("son_tarih")
            if i < 0 or not k.isEditable():
                continue
            fidler = [fid for fid in self._degisen[id(k)] if _geometrisi(k, fid).isValid()]
            # Süren işlemin düzenleme adımı kapandıysa (Yol Çiz: yol_ekle adımını kendisi kapatır) tarihler
            # etiketli ayrı bir adımda yazılır: etiketsiz adım tek Ctrl+Z zincirini yarıda keserdi.
            adim = bool(fidler) and _ETIKET[0] is not None and not k.isEditCommandActive()
            if adim:
                komut_ac(k, "Son düzenleme tarihi")
            for fid in fidler:
                k.changeAttributeValue(fid, i, simdi)
            if adim:
                k.endEditCommand()
        for k in self.katmanlar:
            _varsayilanlari_yaz(k, [(i, d) for k_, i, d in self._eski if k_ is k])
        self._askida.__exit__(None, None, None)
        return False


def _kapali(center: QgsGeometry) -> bool:
    """Başı ve sonu aynı noktada olan (döngü) aks."""
    if center is None or center.isEmpty() or center.isMultipart():
        return False
    n = center.constGet().nCoordinates()
    return n > 3 and QgsPointXY(center.vertexAt(0)).distance(QgsPointXY(center.vertexAt(n - 1))) < 1e-6


def _side_buffer(center: QgsGeometry, distance: float, side) -> QgsGeometry:
    if _kapali(center):
        # Döngü aksında tek taraflı tampon halkanın içini de doldurur; yan, halkanın içi ya da
        # dışıdır. Saat yönünün tersine çizilen halkada sol yan içtir.
        halka = QgsGeometry.fromPolygonXY([[QgsPointXY(v) for v in center.asPolyline()]]).makeValid()
        tampon = center.buffer(distance, _SEGMENTS, CAP_FLAT, JOIN_MITER, _MITER_LIMIT)
        noktalar = center.asPolyline()
        alan2 = sum(a.x() * b.y() - b.x() * a.y() for a, b in zip(noktalar, noktalar[1:]))
        ic = (side == SIDE_LEFT) == (alan2 > 0)
        return hassas_kesisim(tampon, halka) if ic else hassas_fark(tampon, halka)
    return center.singleSidedBuffer(distance, _SEGMENTS, side, JOIN_MITER, _MITER_LIMIT)


def _band(center: QgsGeometry, inner: float, outer: float, side) -> QgsGeometry | None:
    """Aksın bir yanında inner..outer uzaklıkları arasındaki şerit poligonu."""
    if outer - inner <= 1e-6:
        return None
    band = _side_buffer(center, outer, side)
    if inner > 1e-6:
        band = hassas_fark(band, _side_buffer(center, inner, side))
    return band if _has_area(band) else None


def _union(geometries) -> QgsGeometry | None:
    parts = [g for g in geometries if g is not None and not g.isEmpty()]
    if not parts:
        return None
    return QgsGeometry.unaryUnion(parts) if len(parts) > 1 else QgsGeometry(parts[0])


def _has_area(geometry) -> bool:
    return geometry is not None and not geometry.isEmpty() and geometry.area() > _EPS_AREA


def _polygonal(geometry) -> QgsGeometry | None:
    """Fark işlemlerinden kalan çizgi/nokta artıklarını atar, yalnız alan parçalarını tutar."""
    if geometry is None or geometry.isEmpty():
        return None
    parts = [QgsGeometry(p) for p in geometry.asGeometryCollection()
             if p.type() == QgsWkbTypes.GeometryType.PolygonGeometry and p.area() > _EPS_AREA]
    if not parts:
        return None
    merged = QgsGeometry.collectGeometry(parts)
    merged.convertToMultiType()
    # Izgaralı birleşim art arda aynı düğümü bırakabilir (küçük köşe yarıçapında görüldü); QGIS
    # geçerlilik denetimi bunu "duplicate node" diye geçersiz sayar, e-Plan denetimi hata verir.
    merged.removeDuplicateNodes(1e-9)
    return merged


def _line_parts(geometry) -> list[QgsGeometry]:
    if geometry is None or geometry.isEmpty():
        return []
    if geometry.isMultipart() and QgsWkbTypes.flatType(geometry.wkbType()) != QgsWkbTypes.Type.MultiLineString:
        # Izgaralı kesişim çizgiyi GeometryCollection olarak döndürebilir; mergeLines() yalnız MultiLineString
        # birleştirir, koleksiyonda boş döner (dönel kavşak ve katlı kesişmede ada kenarı hiç yazılmıyordu).
        cizgiler = [QgsGeometry(p) for p in geometry.asGeometryCollection()
                    if p.type() == QgsWkbTypes.GeometryType.LineGeometry]
        if not cizgiler:
            return []
        geometry = QgsGeometry.collectGeometry(cizgiler)
    merged = geometry.mergeLines() if geometry.isMultipart() else geometry
    out = []
    for part in merged.asGeometryCollection():
        if part.type() == QgsWkbTypes.GeometryType.LineGeometry and part.length() > _EPS_LENGTH:
            out.append(QgsGeometry(part))
    return out


def platform_uret(center: QgsGeometry, profil: YolProfili) -> dict:
    """Orta akstan platform bileşenlerini üretir (geometriler aksın KRS'sinde, metre).

    Dönüş: {"TasitYolu": poligon, "Refuj": poligon|None, "Kaldirim": poligon|None,
            "kenarlar": [sol kenar, sağ kenar]}
    """
    if profil.tek_yon:
        ic, yari = 0.0, profil.tasit_genisligi / 2.0
    else:
        ic, yari = profil.refuj / 2.0, profil.serit_sayisi * profil.serit_genisligi
    dis_sol = ic + yari + profil.sol_kaldirim
    dis_sag = ic + yari + profil.sag_kaldirim

    tasit = _union([_band(center, ic, ic + yari, SIDE_LEFT), _band(center, ic, ic + yari, SIDE_RIGHT)])
    refuj = _union([_band(center, 0.0, ic, SIDE_LEFT), _band(center, 0.0, ic, SIDE_RIGHT)])
    kaldirim = _union([
        _band(center, ic + yari, dis_sol, SIDE_LEFT),
        _band(center, ic + yari, dis_sag, SIDE_RIGHT),
    ])
    kenarlar = [
        center.offsetCurve(dis_sol, _SEGMENTS, JOIN_MITER, _MITER_LIMIT),
        center.offsetCurve(-dis_sag, _SEGMENTS, JOIN_MITER, _MITER_LIMIT),
    ]
    return {
        TASIT_YOLU: _polygonal(tasit),
        REFUJ: _polygonal(refuj),
        KALDIRIM: _polygonal(kaldirim),
        "kenarlar": [k for k in kenarlar if k is not None and not k.isEmpty()],
    }


def bos_uclar(akslar) -> list:
    """Başka hiçbir aksa değmeyen aks uçları (çıkmaz sokak sonu). akslar: [geometri].
    Uca değebilecek akslar uzamsal dizinle bulunur (her uçta bütün ağ taranmaz)."""
    from qgis.core import QgsSpatialIndex
    akslar = list(akslar)
    dizin = QgsSpatialIndex()
    for i, geom in enumerate(akslar):
        if not geom.isEmpty():
            dizine_ekle(dizin, i, geom.boundingBox())
    uclar = []
    for i, geom in enumerate(akslar):
        cizgi = geom.asPolyline() if not geom.isMultipart() else [n for p in geom.asMultiPolyline() for n in p]
        if len(cizgi) < 2:
            continue
        for nokta in (cizgi[0], cizgi[-1]):
            temas = QgsGeometry.fromPointXY(nokta).buffer(0.05, 4)
            kutu = temas.boundingBox()
            if not any(j != i and akslar[j].boundingBox().intersects(kutu) and akslar[j].intersects(temas)
                       for j in dizin.intersects(kutu)):
                uclar.append(QgsPointXY(nokta))
    return uclar


def _uc_yonu(center: QgsGeometry, nokta: QgsPointXY):
    """Aksın ``nokta`` ucundaki birim yön (aks boyunca uca doğru); uç bulunamazsa None."""
    cizgi = center.asPolyline() if not center.isMultipart() else [n for p in center.asMultiPolyline() for n in p]
    if len(cizgi) < 2:
        return None
    for uc, onceki in ((cizgi[-1], cizgi[-2]), (cizgi[0], cizgi[1])):
        if QgsPointXY(uc).sqrDist(nokta) < 1e-4:
            dx, dy = uc.x() - onceki.x(), uc.y() - onceki.y()
            boy = (dx * dx + dy * dy) ** 0.5
            return (dx / boy, dy / boy) if boy > 0 else None
    return None


def _tasit_yarisi(profil: YolProfili) -> float:
    """Akstan taşıt yolunun dış kenarına uzaklık (refüjün yarısı dahil), m."""
    if profil.tek_yon:
        return profil.tasit_genisligi / 2.0
    return profil.refuj / 2.0 + profil.serit_sayisi * profil.serit_genisligi


def cekic_olculeri(profil: YolProfili) -> tuple:
    """Çekiç dönüş cebinin (kol yarı uzunluğu, kol genişliği) m. Yarı uzunluk taşıt yolunun yarısını en az
    1 m aşar; kol genişliği verilmemişse taşıt yolu genişliği, her durumda en az CEKIC_EN_AZ_KOL."""
    uzunluk = max(float(profil.donus_cebi), _tasit_yarisi(profil) + 1.0)
    genislik = max(float(profil.donus_cebi_kol) or profil.tasit_genisligi, CEKIC_EN_AZ_KOL)
    return uzunluk, genislik


def cekic_kollari(nokta: QgsPointXY, yon, uzunluk: float, genislik: float) -> QgsGeometry:
    """Çekiç cebinin taşıt yolu: uçta aksa dik, 2 x ``uzunluk`` boyunda, ``genislik`` eninde dikdörtgen;
    arka kenarı yolun ucuyla aynı hizada (yol gövdesi kolların ortasına girer)."""
    ux, uy = yon
    nx, ny = -uy, ux
    x, y = nokta.x(), nokta.y()
    kose = [QgsPointXY(x + nx * uzunluk, y + ny * uzunluk), QgsPointXY(x - nx * uzunluk, y - ny * uzunluk),
            QgsPointXY(x - nx * uzunluk - ux * genislik, y - ny * uzunluk - uy * genislik),
            QgsPointXY(x + nx * uzunluk - ux * genislik, y + ny * uzunluk - uy * genislik)]
    return QgsGeometry.fromPolygonXY([kose + [kose[0]]])


def donus_cebi_ekle(yeni: dict, center: QgsGeometry, profil: YolProfili, uclar) -> int:
    """Çıkmaz uçlara dönüş cebi. Daire: taşıt yolu R yarıçaplı daire, kaldırım onun çevresinde halka.
    Çekiç (``profil.donus_cebi_tipi == CEKIC``): uçta aksa dik iki kol (cekic_kollari), kaldırım kolların
    çevresinde. İkisinde de cebin gövdeye bağlandığı içbükey köşeler kavşak köşesi gibi yuvarlanır, ada
    kenarı platformun dış çizgisi ile yolun iki kenarı tek çizgide. Dönüş: eklenen cep sayısı."""
    r = float(profil.donus_cebi)
    if r <= 0 or not uclar:
        return 0
    kaldirim = max(profil.sol_kaldirim, profil.sag_kaldirim)
    rb = float(profil.kose_yaricapi)
    cekic = profil.donus_cebi_tipi == CEKIC
    platform = _union([yeni[TASIT_YOLU], yeni[REFUJ], yeni[KALDIRIM]])
    for nokta in uclar:
        merkez = QgsGeometry.fromPointXY(nokta)
        yon = _uc_yonu(center, nokta) if cekic else None
        rb_cep = rb
        if yon is not None:
            uzunluk, genislik = cekic_olculeri(profil)
            ic = cekic_kollari(nokta, yon, uzunluk, genislik)
            dis = ic.buffer(kaldirim, _SEGMENTS, CAP_FLAT, JOIN_MITER, _MITER_LIMIT) if kaldirim > 0 else ic
            erisim = (uzunluk * uzunluk + genislik * genislik) ** 0.5
            # Kol ile gövde arasındaki köşe en çok kolun gövdeden taşan boyunun yarısına kadar yuvarlanır
            # (taşıt yolu yayı rb + kaldırım): kolun dış yarısı tam genişlikte, kenarları aksa dik kalır.
            rb_cep = min(rb, max(0.0, (uzunluk - _tasit_yarisi(profil)) / 2.0 - kaldirim))
        else:
            ic = merkez.buffer(r, 32)
            dis = merkez.buffer(r + kaldirim, 32) if kaldirim > 0 else ic
            erisim = r
        yeni[TASIT_YOLU] = _polygonal(_union([yeni[TASIT_YOLU], ic]))
        if yeni[REFUJ] is not None:  # refüj cebin içinde biter
            yeni[REFUJ] = _polygonal(hassas_fark(yeni[REFUJ], ic))
        platform = _union([platform, dis])
        if rb_cep > 0:
            # Boyun: cebin yol gövdesine bağlandığı içbükey köşeler kavşak köşesi gibi yuvarlanır;
            # platform köşe yarıçapıyla, taşıt yolu onunla eş merkezli (yarıçap + kaldırım).
            yakin = merkez.buffer(erisim + kaldirim + 2.0 * rb_cep + 1.0, 32)
            boyun = _polygonal(hassas_fark(hassas_kesisim(_closing(platform, rb_cep), yakin), platform))
            if boyun is not None:
                platform = _union([platform, boyun])
            yol_ici = _union([yeni[TASIT_YOLU], yeni[REFUJ]])
            ty = hassas_kesisim(hassas_kesisim(_closing(yol_ici, rb_cep + kaldirim), yakin), platform)
            ty = _polygonal(hassas_fark(ty, yol_ici))
            if ty is not None:
                yeni[TASIT_YOLU] = _polygonal(_union([yeni[TASIT_YOLU], ty]))
    platform = platform.removeInteriorRings()  # birleşimin bıraktığı kıl delikleri; platformda delik olmaz
    # Cep (daire ya da çekiç kolu) ile eğik yol bandının kenarları 1 µm ızgarada (yerel kurmanın kırptığı aks) tam
    # çakışmayınca birleşim dış sınırda sıfır kalınlıklı çentik bırakıyor, ada kenarında köşenin eski hali artık
    # parça olarak kalıyordu: 1 cm'lik kapanış çentiği kapatır, köşeler sivri kalır.
    platform = _catlaksiz(platform)
    yol_ici = _union([yeni[TASIT_YOLU], yeni[REFUJ]])
    yeni[KALDIRIM] = _polygonal(hassas_fark(platform, yol_ici)) if kaldirim > 0 else None
    if kaldirim <= 0:
        yeni[TASIT_YOLU] = _polygonal(hassas_fark(platform, yeni[REFUJ])) if yeni[REFUJ] else platform
    # Ada kenarı: platformun dış çizgisi; cep açılmayan uçtaki düz kapak çizgisi kenar değildir.
    cizgi = center.asPolyline() if not center.isMultipart() else [n for p in center.asMultiPolyline() for n in p]
    kapaklar = []
    for uc, onceki in ((cizgi[0], cizgi[1]), (cizgi[-1], cizgi[-2])):
        if any(QgsPointXY(uc).sqrDist(u) < 1e-4 for u in uclar):
            continue
        dx, dy = uc.x() - onceki.x(), uc.y() - onceki.y()
        boy = (dx * dx + dy * dy) ** 0.5 or 1.0
        w = yari_genislik(profil) + 1.0
        nx, ny = -dy / boy * w, dx / boy * w
        kapaklar.append(QgsGeometry.fromPolylineXY([QgsPointXY(uc.x() - nx, uc.y() - ny),
                                                     QgsPointXY(uc.x() + nx, uc.y() + ny)]).buffer(0.01, 2))
    sinir = QgsGeometry(platform.constGet().boundary()) if not platform.isMultipart() else         QgsGeometry.unaryUnion([QgsGeometry(p.constGet().boundary()) for p in platform.asGeometryCollection()])
    if kapaklar:
        sinir = hassas_fark(sinir, QgsGeometry.unaryUnion(kapaklar))
    parcalar = _line_parts(sinir)
    parcalar = [p for p in parcalar if p.length() >= 0.5] or parcalar  # boyun birleşiminin kıl çıkıntıları
    if len(parcalar) > 1:  # halkanın başlangıç noktası ve boyun düğümleri kenarı bölmesin
        parcalar = _line_parts(QgsGeometry.unaryUnion(parcalar).mergeLines()) or parcalar
    yeni["kenarlar"] = parcalar or yeni["kenarlar"]
    return len(uclar)


def _features_near(layer, rect, attributes=None):
    """Kutudaki nesneler. attributes verilirse yalnız o sütunlar okunur; böylece
    katmandaki "Kontrol" sanal alanı boşuna hesaplanmaz."""
    request = QgsFeatureRequest().setFilterRect(rect)
    if attributes is not None:
        request.setSubsetOfAttributes(attributes, layer.fields())
    return [f for f in layer.getFeatures(request) if f.hasGeometry()]


def _geometrisi(layer, fid):
    """Nesne yalnız geometrisiyle: bütün sütunlarla okumak Kontrol sanal alanını hesaplatır
    (kayıtlı katmanda nesne başına ~50 ms)."""
    return next(_alt(layer).getFeatures(QgsFeatureRequest(fid).setNoAttributes()), QgsFeature())


def _kopya_kaynagi(layer, fid):
    """Parçası ayrı nesne olarak eklenecek nesne: kayıtlı bütün sütunlarıyla, sanal (ifade) alanlar okunmaz.
    getFeature() Kontrol'ü de hesaplatırdı; kopyanın sanal alanları zaten okunurken yeniden hesaplanır."""
    from .nip_checks import _is_expression_origin
    alt = _alt(layer)
    alanlar = alt.fields()
    okunan = [i for i in range(alanlar.count()) if not _is_expression_origin(alanlar.fieldOrigin(i))]
    return next(alt.getFeatures(QgsFeatureRequest(fid).setSubsetOfAttributes(okunan)), QgsFeature())


def _set(feature, layer, name, value):
    index = layer.fields().indexOf(name)
    if index >= 0:
        feature.setAttribute(index, value)


def _new_feature(layer, geometry, attributes):
    """Katmanın varsayılan değerleriyle yeni nesne (çizen, ilk çizim, enkesit varsayılanları ...).

    Tür nitelikleri (birleşik şemada mpyy_tur ve plan fonksiyonu) önce verilir; varsayılanlar
    alan sırasıyla bu bağlamda hesaplanır, ör. ada kenarına Yolorta enkesit değeri yazılmaz.
    """
    from qgis.core import QgsVectorLayerUtils
    geometry = QgsGeometry(geometry)
    if QgsWkbTypes.isMultiType(layer.wkbType()):
        geometry.convertToMultiType()
    elif geometry.isMultipart():
        geometry.convertToSingleType()
    attributes = dict(attributes)
    if hasattr(layer, "tur_nitelikleri"):
        attributes.update(layer.tur_nitelikleri(attributes))
    gercek = _alt(layer)
    fields = gercek.fields()
    degerler = {fields.indexOf(ad): deger for ad, deger in attributes.items() if fields.indexOf(ad) >= 0}
    if gercek.customProperty(_GECICI):
        # Pencere kurmasının bellek katmanı: varsayılanı ve kısıtı yok, createFeature'ın vereceği nesne budur
        # (verilen nitelikler ve geometri). Proje ve katman ifade bağlamı her nesne için yeniden kurulmaz.
        feature = QgsFeature(fields)
        feature.setValid(True)
        feature.setGeometry(geometry)
        for i, deger in degerler.items():
            feature.setAttribute(i, deger)
        return feature
    feature = QgsVectorLayerUtils.createFeature(gercek, geometry, degerler)
    fid = fields.indexOf("fid")
    if fid >= 0 and fid not in degerler:
        feature.setAttribute(fid, None)  # GeoPackage anahtarı kayıtta atanır
    return feature


class YolYazmaHatasi(RuntimeError):
    pass


# Platformun örtmediği aks boyu bu payı (aks boyuna oran) aşarsa yol yazılmaz, hata bildirilir.
PLATFORMSUZ_PAY = 0.1


class PlatformsuzYolHatasi(YolYazmaHatasi, ValueError):
    """Platform aksı örtmüyor (ör. kendini kesen aks): yol yazılmaz. Girdi hatası olduğu için
    ValueError'dır da; Processing algoritmaları ve araçlar bu aksı atlayıp uyarır, işlemi kesmez."""


def _platformsuz_boy(center: QgsGeometry, platform: QgsGeometry | None) -> float:
    """Aksın platformla (5 cm payla) örtülmeyen boyu (m)."""
    if center is None or center.isEmpty():
        return 0.0
    if platform is None or platform.isEmpty():
        return center.length()
    disari = center.difference(platform.buffer(0.05, 4))
    return 0.0 if disari is None or disari.isEmpty() else disari.length()


def platformsuz_akslar(akslar, diger) -> list:
    """Platformu (DigerYolNesneleri) aksın PLATFORMSUZ_PAY'ından fazlasını örtmeyen akslar: [(fid, eksik boy)].
    ``akslar``: [(fid, geometri, profil)]."""
    out = []
    for fid, geom, _p in akslar:
        if geom is None or geom.isEmpty() or geom.length() <= 0:
            continue
        kutu = geom.boundingBox()
        kutu.grow(1.0)
        yakin = _union([_kirp(f.geometry(), kutu) for f in _features_near(diger, kutu, [])])
        eksik = _platformsuz_boy(geom, yakin)
        if eksik > PLATFORMSUZ_PAY * geom.length():
            out.append((fid, eksik))
    return out


def yol_ekle(center: QgsGeometry, profil: YolProfili, yolorta, diger, ada_kenari,
             yolorta_yaz: bool = True, komut: bool = True) -> dict:
    """Bir yolu üç MPYY katmanına yazar ve kavşakları çözer (bkz. _yol_ekle)."""
    with geri_alma_etiketi(), toplu_duzenleme([yolorta if yolorta_yaz else None, diger, ada_kenari]):
        return _yol_ekle(center, profil, yolorta, diger, ada_kenari, yolorta_yaz, komut)


def _yol_ekle(center: QgsGeometry, profil: YolProfili, yolorta, diger, ada_kenari,
              yolorta_yaz: bool = True, komut: bool = True) -> dict:
    """Bir yolu üç MPYY katmanına yazar ve kavşakları çözer.

    center katmanların KRS'sinde olmalı (üç katman aynı GeoPackage'tan, aynı
    KRS'de beklenir) ve KRS metre birimli izdüşümlü olmalıdır. Düzenleme
    kipinde olmayan katmanlar düzenlemeye açılır ve sonunda kaydedilir; zaten
    düzenlenen katmanlar düzenleme kipinde bırakılır (geri al kullanılabilir).
    Hata olursa bu çağrının açtığı katmanlardaki değişiklikler geri alınır.

    Dönüş: eklenen/değiştirilen nesne sayıları.
    """
    hatalar = profil.dogrula()
    if hatalar:
        raise ValueError(" ".join(hatalar))
    if yolorta_yaz and yolorta is not None and profil.donus_cebi > 0:
        # Biçimi saklayamayan (alanı olmayan eski) planda cep daire çizilir: ağ yeniden kurulunca da öyle çıkar.
        from dataclasses import replace
        alanlar = yolorta.fields()
        if profil.donus_cebi_tipi != DAIRE and alanlar.indexOf("DonusCebiTipi") < 0:
            profil = replace(profil, donus_cebi_tipi=DAIRE, donus_cebi_kol=0.0)
        elif profil.donus_cebi_kol > 0 and alanlar.indexOf("DonusCebiKolGenisligi") < 0:
            profil = replace(profil, donus_cebi_kol=0.0)
    if center is None or center.isEmpty() or center.length() <= 0:
        raise ValueError("Orta aks boş.")
    katmanlar = [k for k in (yolorta if yolorta_yaz else None, diger, ada_kenari) if k is not None]
    for katman in katmanlar:
        crs = katman.crs()
        if crs.isGeographic():
            raise ValueError(f"{katman.name()} coğrafi KRS'de; yol ölçüleri metre olduğu için izdüşümlü KRS gerekir.")
        if crs != katmanlar[0].crs():
            raise ValueError("Yolorta, DigerYolNesneleri ve AdaKenari aynı KRS'de olmalı.")

    if center.isMultipart():
        parcalar = center.asGeometryCollection()
        if len(parcalar) != 1:
            raise ValueError("Orta aks tek parça çizgi olmalı.")
        center = QgsGeometry(parcalar[0])

    yeni = platform_uret(center, profil)
    if yeni[TASIT_YOLU] is None:
        raise ValueError("Taşıt yolu üretilemedi (orta aks geçersiz olabilir).")
    if profil.donus_cebi > 0:
        cepler = _cikmaz_uclar(center, yolorta)
        cep_sayisi = donus_cebi_ekle(yeni, center, profil, cepler)
    else:
        cep_sayisi = 0
    yeni_tum = _union([yeni[TASIT_YOLU], yeni[REFUJ], yeni[KALDIRIM]])
    eksik = _platformsuz_boy(center, yeni_tum)
    if eksik > PLATFORMSUZ_PAY * center.length():
        # Kendini kesen aksta tek taraflı tampon yarım şerit döndürür; sessizce yarım yol yazılmaz.
        raise PlatformsuzYolHatasi(f"Platform aksın {eksik:.0f} m'sini örtmüyor (aks kendini kesiyor olabilir).")
    kutu = yeni_tum.boundingBox()
    kutu.grow(1.0)

    # Birleşik şemada birden çok tür aynı katmandadır: düzenleme alttaki katmanda bir kez açılır.
    katmanlar = list({id(_alt(k)): _alt(k) for k in katmanlar}.values())
    acilan = []
    for katman in katmanlar:
        if not katman.isEditable():
            if not katman.startEditing():
                raise YolYazmaHatasi(f"{katman.name()} düzenlemeye açılamadı.")
            acilan.append(katman)
    if komut:  # yol ağı yeniden kurulurken bütün yollar tek geri alma adımıdır
        for katman in katmanlar:
            komut_ac(katman, "MPYY yol platformu")
    komut_acik = komut

    sayac = {"Yolorta": 0, TASIT_YOLU: 0, REFUJ: 0, KALDIRIM: 0, "AdaKenari": 0,
             "degisen_platform": 0, "silinen_platform": 0, "degisen_kenar": 0}
    try:
        tip_index = diger.fields().indexOf(NESNE_TIP_ALANI)
        if tip_index < 0:
            raise YolYazmaHatasi(f"{diger.name()} katmanında {NESNE_TIP_ALANI} alanı yok.")
        var_olan = _features_near(diger, kutu, [NESNE_TIP_ALANI])
        eski_tasit = _union([f.geometry() for f in var_olan if f.attribute(tip_index) == TASIT_YOLU])
        eski_platform = _union([f.geometry() for f in var_olan])
        # Yol içi: taşıt yolu + refüj. Refüjlü yollar kesiştiğinde kavşak kutusu iki yolun
        # yol içlerinin ortak alanıdır; refüjler kavşakta kesilir, kutunun tamamı taşıt yoludur.
        eski_yol_ici = _union([f.geometry() for f in var_olan if f.attribute(tip_index) in (TASIT_YOLU, REFUJ)])
        yeni_yol_ici = _union([yeni[TASIT_YOLU], yeni[REFUJ]])
        kavsak_ici = None
        if eski_yol_ici is not None:
            # Var olan parçalar arasındaki sıfır kalınlıklı çatlak kutuyu ikiye bölmesin: bölünen
            # kutuda bordür köşelerinin bir kısmı reddedilir (refüjlü yolda, ağ kurulurken).
            kavsak_ici = _catlaksiz(_polygonal(hassas_kesisim(yeni_yol_ici, eski_yol_ici)))

        # Kavşaklar: iki yolun yol içlerinin kesiştiği kutular (refüj karesi dahil, tek kutu).
        kavsaklar = []
        if kavsak_ici is not None:
            for parca in kavsak_ici.asGeometryCollection():
                if parca.type() == QgsWkbTypes.GeometryType.PolygonGeometry and parca.area() > 1.0 \
                        and eski_tasit is not None and parca.intersects(eski_tasit):
                    kavsaklar.append(QgsGeometry(parca))

        # 1. Yeni taşıt yolu (kavşak kutusu dahil) var olan taşıt yolundan çıkarılır: kutunun
        # var olan taşıt yolunda olmayan kısmı (refüjlerin kesiştiği kare) yeni taşıt yoluna girer.
        tasit = _union([yeni[TASIT_YOLU], kavsak_ici])
        if eski_tasit is not None:
            tasit = _polygonal(hassas_fark(tasit, eski_tasit))

        # 2. Var olan kaldırım ve refüj, yeni yolun yol içinin (taşıt yolu + refüj) geçtiği yerde
        # açılır; yalnız taşıt yoluyla açılınca refüjün altına denk gelen kaldırım kavşakta kalırdı.
        acilacak = _union([tasit, yeni[REFUJ]])
        if acilacak is not None:
            for feature in var_olan:
                if feature.attribute(tip_index) == TASIT_YOLU or not feature.geometry().intersects(acilacak):
                    continue
                kalan = _polygonal(hassas_fark(feature.geometry(), acilacak))
                if kalan is None:
                    diger.deleteFeature(feature.id())
                    sayac["silinen_platform"] += 1
                elif abs(kalan.area() - feature.geometry().area()) > _EPS_AREA:
                    diger.changeGeometry(feature.id(), kalan)
                    sayac["degisen_platform"] += 1

        # 3. Yeni refüj var olan yol içinde ve kavşak kutusunda biter (burnu karşı yolun bordür
        # hizasında); yeni kaldırım var olan platformla ve yeni yol içiyle çakışmaz.
        refuj = yeni[REFUJ]
        engel = _union([eski_yol_ici, tasit])
        if refuj is not None and engel is not None:
            refuj = _polygonal(hassas_fark(refuj, engel))
        kaldirim = yeni[KALDIRIM]
        engel = _union([eski_platform, tasit, refuj])
        if kaldirim is not None and engel is not None:
            kaldirim = _polygonal(hassas_fark(kaldirim, engel))

        for tip, geometri in ((TASIT_YOLU, tasit), (REFUJ, refuj), (KALDIRIM, kaldirim)):
            if geometri is None:
                continue
            if not diger.addFeature(_new_feature(diger, geometri, {NESNE_TIP_ALANI: tip})):
                raise YolYazmaHatasi(f"{tip} eklenemedi.")
            sayac[tip] += 1

        # 4. Ada kenarları: yeni kenar karşı yolun platformunda, var olan kenar yeni platformda kesilir.
        if ada_kenari is not None:
            for feature in _features_near(ada_kenari, kutu, []):
                geometri = feature.geometry()
                if not geometri.intersects(yeni_tum):
                    continue
                parcalar = _line_parts(hassas_fark(geometri, yeni_tum))
                if not parcalar:
                    ada_kenari.deleteFeature(feature.id())
                elif len(parcalar) == 1 and abs(parcalar[0].length() - geometri.length()) <= _EPS_LENGTH:
                    continue
                else:
                    ada_kenari.changeGeometry(feature.id(), _single_like(ada_kenari, parcalar[0]))
                    tam = _kopya_kaynagi(ada_kenari, feature.id())
                    for parca in parcalar[1:]:
                        ek = QgsFeature(tam)
                        ek.setGeometry(_single_like(ada_kenari, parca))
                        _clear_fid(ek, ada_kenari)
                        ada_kenari.addFeature(ek)
                sayac["degisen_kenar"] += 1
            for kenar in yeni["kenarlar"]:
                parcalar = _line_parts(hassas_fark(kenar, eski_platform) if eski_platform is not None else kenar)
                for parca in parcalar:
                    ozellik = {"AdaKenariCizgiTip": ADA_KENARI_TIPI, "CizgiKalinligi": ADA_KENARI_KALINLIK}
                    if not ada_kenari.addFeature(_new_feature(ada_kenari, parca, ozellik)):
                        raise YolYazmaHatasi("AdaKenari eklenemedi.")
                    sayac["AdaKenari"] += 1
            if komut:
                # Motorun görmediği yolsuz ada kenarı da yeni platformda kesilir (aynı geri alma adımı). Ağ
                # yeniden kurulurken (komut=False) bütün yollar bitince yol_agini_guncelle keser.
                sayac["kesilen_elle_kenar"] = elle_kenarlari_kirp(ada_kenari, diger, kutu, komut=False)

        # 5. Kavşak köşeleri yuvarlanır (bordür ve ada kenarı eş merkezli yaylar). Yarıçap ve
        # kaldırım kavşakta buluşan bütün yollardan gelir: yarıçap en büyükleri (ana yolun geniş
        # köşesi ara sokağın küçük yarıçapına düşmez), kaldırım ortalamaları.
        for kutu_k in kavsaklar:
            r_k, kaldirim_k = kavsak_olculeri(kutu_k, profil, yolorta)
            if r_k <= 0:
                continue
            sonuc = kavsak_yuvarla(diger, ada_kenari, kutu_k, r_k, kaldirim_k)
            sayac["kavsak"] = sayac.get("kavsak", 0) + 1
            sayac["kose_alani"] = round(sayac.get("kose_alani", 0.0) + sonuc["eklenen_alan"], 2)
            sayac["bordur_kose"] = sayac.get("bordur_kose", 0) + sonuc["bordur"]
            _koruma_topla(sayac, sonuc)
        if cep_sayisi:
            sayac["donus_cebi"] = cep_sayisi

        if yolorta_yaz and yolorta is not None:
            ozellik = _yolorta_ozellikleri(profil)
            if not yolorta.addFeature(_new_feature(yolorta, center, ozellik)):
                raise YolYazmaHatasi("Yolorta eklenemedi.")
            sayac["Yolorta"] += 1

        if komut:
            for katman in katmanlar:
                katman.endEditCommand()
        komut_acik = False
        for katman in acilan:
            _kaydedildi(katman)
            if not katman.commitChanges():
                raise YolYazmaHatasi(f"{katman.name()} kaydedilemedi: " + "; ".join(katman.commitErrors()))
    except Exception:
        if komut_acik:
            for katman in katmanlar:
                katman.destroyEditCommand()
        for katman in acilan:
            if katman.isEditable():
                katman.rollBack()
        raise

    for katman in katmanlar:
        katman.triggerRepaint()
    return sayac


def _yolorta_ozellikleri(profil: YolProfili) -> dict:
    """Yolorta nesnesine yazılan enkesit ve kavşak öznitelikleri."""
    return {
        "YolTip": profil.yol_tipi,
        "YolGenisligi": round(profil.toplam_genislik, 2),
        "SolSeritSayisi": profil.serit_sayisi,
        "SagSeritSayisi": 0 if profil.tek_yon else profil.serit_sayisi,
        "SeritGenisligi": profil.serit_genisligi,
        "RefujGenisligi": 0.0 if profil.tek_yon else profil.refuj,
        "SolKaldirimGenisligi": profil.sol_kaldirim,
        "SagKaldirimGenisligi": profil.sag_kaldirim,
        "KoseYaricapi": profil.kose_yaricapi,
        "DonusCebi": profil.donus_cebi if profil.donus_cebi > 0 else None,
        "DonusCebiTipi": profil.donus_cebi_tipi if profil.donus_cebi > 0 else None,
        "DonusCebiKolGenisligi": (profil.donus_cebi_kol if profil.donus_cebi > 0 and profil.donus_cebi_tipi
                                  == CEKIC and profil.donus_cebi_kol > 0 else None),
    }


def taslak_yol_ekle(center: QgsGeometry, profil: YolProfili, yolorta, komut: bool = True) -> dict:
    """Ultra hızlı taslak kipinde yalnız Yolorta aksını yazar (platform, kavşak ve ada kenarı kurmaz).

    Aksın bütün enkesit alanları normal yol_ekle ile aynıdır; sonrasında 'Ağı kur' (yol_agini_guncelle)
    çalıştırılınca platform, kavşak köşeleri, ada kenarları ve adalar tek seferde üretilir.
    """
    hatalar = profil.dogrula()
    if hatalar:
        raise ValueError(" ".join(hatalar))
    if center is None or center.isEmpty() or center.length() <= 0:
        raise ValueError("Orta aks boş.")
    if yolorta is None:
        raise ValueError("Yolorta katmanı bulunamadı.")
    if yolorta.crs().isGeographic():
        raise ValueError(f"{yolorta.name()} coğrafi KRS'de; yol ölçüleri metre olduğu için izdüşümlü KRS gerekir.")
    if center.isMultipart():
        parcalar = center.asGeometryCollection()
        if len(parcalar) != 1:
            raise ValueError("Orta aks tek parça çizgi olmalı.")
        center = QgsGeometry(parcalar[0])

    alt = _alt(yolorta)
    acildi = False
    if not alt.isEditable():
        if not alt.startEditing():
            raise YolYazmaHatasi(f"{alt.name()} düzenlemeye açılamadı.")
        acildi = True
    if komut:
        komut_ac(alt, "Taslak yol aksı")
    komut_acik = komut
    try:
        if not yolorta.addFeature(_new_feature(yolorta, center, _yolorta_ozellikleri(profil))):
            raise YolYazmaHatasi("Yolorta eklenemedi.")
        if komut:
            alt.endEditCommand()
        komut_acik = False
        if acildi:
            _kaydedildi(alt)
            if not alt.commitChanges():
                raise YolYazmaHatasi(f"{alt.name()} kaydedilemedi: " + "; ".join(alt.commitErrors()))
    except Exception:
        if komut_acik:
            alt.destroyEditCommand()
        if acildi and alt.isEditable():
            alt.rollBack()
        raise
    alt.triggerRepaint()
    return {"Yolorta": 1, TASIT_YOLU: 0, REFUJ: 0, KALDIRIM: 0, "AdaKenari": 0, "taslak": True}


def _koruma_topla(sayac: dict, sonuc: dict) -> None:
    """Adayı korumak için reddedilen köşe dolgularını ve en küçük güvenli yarıçapı toplar."""
    if sonuc.get("ada_korundu"):
        sayac["ada_korundu"] = sayac.get("ada_korundu", 0) + sonuc["ada_korundu"]
    if "guvenli_yaricap" in sonuc:
        sayac["guvenli_yaricap"] = min(sayac.get("guvenli_yaricap", sonuc["guvenli_yaricap"]), sonuc["guvenli_yaricap"])


def koruma_uyarisi(sayac: dict, kose: float | None = None) -> str | None:
    """Köşe yarıçapı bitişik adanın iç yarıçapını aşınca (ada kapanışta yok olur ya da bölünür)
    köşe sivri bırakılır; kullanıcıya güvenli yarıçapla birlikte söylenir."""
    n = sayac.get("ada_korundu", 0)
    if not n:
        return None
    metin = f"{n} kavşak köşesi yuvarlanmadı: köşe yarıçapı bitişik adayı yok edecek ya da bölecekti"
    if "guvenli_yaricap" in sayac:
        metin += f" (güvenli yarıçap ≤ {sayac['guvenli_yaricap']:g} m)"
    return metin + ", ada korundu."


def _single_like(layer, geometry):
    geometry = QgsGeometry(geometry)
    if QgsWkbTypes.isMultiType(layer.wkbType()):
        geometry.convertToMultiType()
    return geometry


def _clear_fid(feature, layer):
    index = layer.fields().indexOf("fid")
    if index >= 0:
        feature.setAttribute(index, None)


# ---------------------------------------------------------------------------
# Kavşak köşesi
# ---------------------------------------------------------------------------
_ARC_SEGMENTS = 16


def _closing(geometry: QgsGeometry, radius: float) -> QgsGeometry:
    """Morfolojik kapanış: içbükey köşeleri radius yarıçaplı yayla doldurur, dışbükeyleri korur."""
    return geometry.buffer(radius, _ARC_SEGMENTS).buffer(-radius, _ARC_SEGMENTS)


def _pieces(geometry, min_area=0.5, kil=0.0):
    """Poligon parçaları. kil > 0 ise önce açılış: eğik kenarlarda kapanışın bıraktığı kıl
    inceliğindeki şeritler köşe dolgusunu bölge sınırına bağlamasın."""
    if geometry is None or geometry.isEmpty():
        return []
    if kil > 0:
        geometry = geometry.buffer(-kil, 2, CAP_FLAT, JOIN_MITER, 4.0).buffer(kil, 2, CAP_FLAT, JOIN_MITER, 4.0)
    return [QgsGeometry(p) for p in geometry.asGeometryCollection()
            if p.type() == QgsWkbTypes.GeometryType.PolygonGeometry and p.area() >= min_area]


def _catlaksiz(geometry):
    """1 cm'lik kapanış (köşeler sivri kalır): birleşen parçalar arasında kalan sıfır kalınlıklı
    çatlakları kapatır. Çatlak sınır çizgisi olarak görünür ve ada kenarı kolunu "sınırda"
    gösterip silinmesini engeller."""
    if geometry is None or geometry.isEmpty():
        return geometry
    kapali = _polygonal(geometry.buffer(0.01, 2, CAP_FLAT, JOIN_MITER, 4.0).buffer(-0.01, 2, CAP_FLAT, JOIN_MITER, 4.0))
    # Kapanış yalnız santimlik çatlakları kapatır, alan kaybettirmez. GEOS tamponu karmaşık
    # birleşimlerde parça düşürebilir (bükülen yolda kavşakta 9700 m² kayboldu): o zaman
    # birleşim olduğu gibi kullanılır.
    if kapali is None or not kapali.isGeosValid() or kapali.area() < geometry.area() - max(0.5, 1e-4 * geometry.area()):
        return geometry
    return kapali


def _kirp(geometry, kutu):
    """Geometrinin kutudaki kısmı. Uzun bir yolun ya da birleşmiş ağın bütün poligonu
    yerine yalnız kavşak çevresi tamponlanır, birleştirilir; sonuç kutunun içinde aynıdır."""
    if geometry is None or geometry.isEmpty():
        return None
    if kutu.contains(geometry.boundingBox()):
        return geometry
    if not kutu.intersects(geometry.boundingBox()):
        return None
    return _polygonal(hassas_kesisim(geometry, QgsGeometry.fromRect(kutu)))


def _kesisim(a: QgsGeometry, b: QgsGeometry) -> QgsGeometry | None:
    """a ile b'nin ortak alanı, GEOS sağlamlık hatasına karşı korumalı.

    Eğik kavşakta bordür dolgusu ile platformun kesişimi, dolgu platformun içindeyken
    alansız dönebiliyor (aynı geometriler ızgaraya oturtulunca doğru çıkıyor). Sonuç a'dan
    küçükse 1 µm, 0,1 mm ve 1 mm ızgarada yeniden hesaplanır, en büyüğü alınır.
    """
    sonuc = _polygonal(hassas_kesisim(a, b))
    alan = sonuc.area() if sonuc is not None else 0.0
    for adim in (1e-6, 1e-4, 1e-3):
        if alan >= a.area() - _EPS_AREA:
            break
        izgara = _polygonal(hassas_kesisim(a.snappedToGrid(adim, adim), b.snappedToGrid(adim, adim)))
        if izgara is not None and izgara.area() > alan + _EPS_AREA:
            sonuc, alan = izgara, izgara.area()
    return sonuc


def _merge_into(layer, features, piece, prefer_types, tip_index):
    """Parçayı, en uzun ortak kenarı paylaştığı tercih edilen türdeki nesneye katar."""
    best, best_len = None, 0.0
    edge = QgsGeometry(piece.constGet().boundary())
    yakin = piece.boundingBox()
    yakin.grow(1.0)
    for wanted in prefer_types:
        for feature in features:
            if feature.attribute(tip_index) != wanted:
                continue
            kirpik = _kirp(feature.geometry(), yakin)
            if kirpik is None:
                continue
            shared = hassas_kesisim(edge, kirpik.buffer(0.01, 2)).length()
            if shared > best_len:
                best, best_len = feature, shared
        if best is not None:
            break
    if best is None:
        return False
    merged = _catlaksiz(_polygonal(QgsGeometry.unaryUnion([best.geometry(), piece])))
    if merged is None:
        return False
    layer.changeGeometry(best.id(), merged)
    best.setGeometry(merged)
    return True


# Dar açı: 15°'ye kadar kavşak köşesi yuvarlanır. Dolgu alanı sınırı (r² katı) ve köşe bölgesinin
# yarıçapı (bordür yarıçapı katı; 15°'de teğet noktası köşeden cot(7,5°) ≈ 7,6 R uzakta).
KOSE_DOLGU_SINIRI = 6.5
KOSE_BOLGESI = 8.0

_BOS_UCLAR = [None]  # yol ağı kurulurken bütün ağın çıkmaz uçları (kırpılmış aksın kesik ucu çıkmaz değildir)


def _cikmaz_uclar(center: QgsGeometry, yolorta=None) -> list:
    """Aksın çıkmaz uçları: yol ağı kurulurken ağın çıkmaz uç listesinden, tek yol çizilirken
    Yolorta katmanındaki öbür akslardan."""
    cizgi = center.asPolyline() if not center.isMultipart() else [n for p in center.asMultiPolyline() for n in p]
    if len(cizgi) < 2:
        return []
    uclar = [QgsPointXY(cizgi[0]), QgsPointXY(cizgi[-1])]
    if _BOS_UCLAR[0] is not None:
        return [u for u in uclar if any(u.sqrDist(b) < 1e-4 for b in _BOS_UCLAR[0])]
    if yolorta is None:
        return uclar
    out = []
    for u in uclar:
        temas = QgsGeometry.fromPointXY(u).buffer(0.05, 4)
        istek = QgsFeatureRequest().setFilterRect(temas.boundingBox()).setNoAttributes()
        if not any(f.hasGeometry() and f.geometry().intersects(temas) for f in yolorta.getFeatures(istek)):
            out.append(u)
    return out


_AKS_KAYNAGI = [None]  # yol ağı kurulurken bütün akslar [(geometri, profil)]; Yolorta katmanı yerine
_AKS_IZLERI = [None]  # yol ağı kurulurken aksların yarı genişlikli izleri: id(geometri) -> tampon (_bolge_adalari)


def kavsak_olculeri(kavsak: QgsGeometry, profil: YolProfili, yolorta=None) -> tuple:
    """Kavşakta buluşan yolların köşe yarıçapı (en büyüğü) ve kaldırım genişliği (ortalaması).

    Kavşak kutusuna değen akslar yol ağı kurulurken bellekteki listeden, tek yol çizilirken
    Yolorta katmanından okunur; eklenen yolun kendi profili her zaman sayılır. Herhangi bir
    yolun yarıçapı 0 ise (köşe yuvarlanmasın) kavşak yuvarlanmaz.
    """
    profiller = [profil]
    temas = kavsak.buffer(0.5, 4)
    if _AKS_KAYNAGI[0] is not None:
        kutu = temas.boundingBox()  # GEOS sınamasından önce kutu: ağ kurulurken her kavşakta bütün akslar
        profiller += [p for g, p in _AKS_KAYNAGI[0]
                      if g.boundingBox().intersects(kutu) and g.intersects(temas) and p is not profil]
    elif yolorta is not None:
        adlar = [a for a in ENKESIT_ALANLARI if yolorta.fields().indexOf(a) >= 0]
        istek = QgsFeatureRequest().setFilterRect(temas.boundingBox()).setSubsetOfAttributes(adlar, yolorta.fields())
        for f in yolorta.getFeatures(istek):
            if not f.hasGeometry() or not f.geometry().intersects(temas):
                continue
            try:
                profiller.append(profil_alanlardan(f, profil.sol_kaldirim, profil.refuj, profil.kose_yaricapi))
            except ValueError:
                continue
    if any(p.kose_yaricapi <= 0 for p in profiller):
        return 0.0, 0.0
    kaldirimlar = [k for p in profiller for k in (p.sol_kaldirim, p.sag_kaldirim)]
    return max(p.kose_yaricapi for p in profiller), sum(kaldirimlar) / len(kaldirimlar)


def _corner_fill(parca: QgsGeometry, kavsak: QgsGeometry, yaricap: float, temas: float,
                 bolge_siniri: QgsGeometry | None = None) -> bool:
    """Kapanış dolgusu gerçek bir köşe dolgusu mu?

    Köşe dolgusu kavşak kutusuna bitişiktir (bordür dolgusu kutunun köşesine,
    ada köşesi dolgusu kaldırım genişliği kadar ötesine değer) ve alanı açıya
    bağlıdır: 90°'de r²(1 - π/4) ≈ 0,21 r², 30°'de ≈ 2,4 r², 20°'de ≈ 4,3 r², 15°'de ≈ 6,2 r².
    Kavşağa değmeyen ya da 6,5 r²'den büyük dolgular, yakın iki yol arasındaki dar adayı ya da yakın
    yol uçlarını yutan kapanış artıklarıdır ve kabul edilmez. Gerçek köşe dolgusu
    kavşak bölgesinin içinde kalır; bölge sınırına dayanan dolgu, dar bir adayı
    bölge boyunca yutan kapanıştır.
    """
    if bolge_siniri is not None and parca.intersects(bolge_siniri):
        return False
    return parca.area() <= KOSE_DOLGU_SINIRI * yaricap * yaricap and parca.intersects(kavsak.buffer(temas, 4))


# Köşe dolgusunun adayı yok etmediği / bölmediği tam koşul (kapanış = adaların açılışı):
# dolgu bir adanın en az ADA_YUTMA_PAYI'nı örterse (ada yok olur, r_in < R) ya da adanın parça
# sayısını artırırsa (boyun kesilir) reddedilir. Alan sınırı (KOSE_DOLGU_SINIRI) ikincil kalır.
ADA_YUTMA_PAYI = 0.95
_ADA_EN_AZ = 0.5  # m²; bundan küçük boşluk ada sayılmaz
_BOYUN_KIL = 0.05  # m; bundan ince bağlantı adayı bir arada tutmaz


def _ada_parca_sayisi(geom) -> int:
    return len(_pieces(geom, min_area=_ADA_EN_AZ, kil=_BOYUN_KIL)) if geom is not None and not geom.isEmpty() else 0


def _bolge_adalari(bolge: QgsGeometry, platform: QgsGeometry, bolge_siniri) -> list:
    """Kavşak bölgesinde platformun dışında kalan parçalar: [{geom, alan, ic, n}]. ``ic``: bölge
    sınırına değmeyen, bütünüyle bölgede kalan ada (yalnız onun yok olması sınanabilir).

    Yol ağı kurulurken henüz kurulmamış yollar da düşülür (aks + yarı genişlik): ada, ağ
    tamamlandığında kalacak bloktur, sonradan yol geçecek boşluk değil."""
    out = []
    engel = platform
    if _AKS_KAYNAGI[0] is not None:
        kutu = bolge.boundingBox()
        izler = []
        tampon = _AKS_IZLERI[0]  # aksın izi kurma boyunca bir kez tamponlanır (uzun aks her kavşakta yeniden)
        for g, p in _AKS_KAYNAGI[0]:
            if g.boundingBox().intersects(kutu):
                tam = tampon.get(id(g)) if tampon is not None else None
                if tam is None:
                    tam = g.buffer(yari_genislik(p), _SEGMENTS, CAP_FLAT, JOIN_MITER, _MITER_LIMIT)
                    if tampon is not None:
                        tampon[id(g)] = tam
                iz = _kirp(tam, kutu)
                if iz is not None:
                    izler.append(iz)
        engel = _union([platform] + izler) or platform
    for parca in _pieces(hassas_fark(bolge, engel), min_area=_ADA_EN_AZ):
        out.append({"geom": parca, "alan": parca.area(), "ic": not parca.intersects(bolge_siniri),
                    "n": _ada_parca_sayisi(parca)})
    return out


def _adayi_bozar(parca: QgsGeometry, adalar):
    """Dolgu bir adayı yok ediyor ya da bölüyorsa (ada, "yok" | "bol"); yoksa None."""
    for ada in adalar:
        g = ada["geom"]
        if g is None or not g.boundingBox().intersects(parca.boundingBox()) or not g.intersects(parca):
            continue
        kalan = _polygonal(hassas_fark(g, parca))
        kalan_alan = kalan.area() if kalan is not None else 0.0
        if kalan_alan <= _EPS_AREA:
            if ada["ic"]:
                return ada, "yok"
            continue
        if ada["ic"] and kalan_alan < (1.0 - ADA_YUTMA_PAYI) * ada["alan"]:
            return ada, "yok"
        if _ada_parca_sayisi(kalan) > ada["n"]:
            return ada, "bol"
    return None


def _adalardan_dus(parca: QgsGeometry, adalar) -> None:
    """Kabul edilen dolgu adalardan düşülür: sonraki dolgular kalan adaya göre sınanır."""
    for ada in adalar:
        g = ada["geom"]
        if g is None or not g.boundingBox().intersects(parca.boundingBox()) or not g.intersects(parca):
            continue
        ada["geom"] = _polygonal(hassas_fark(g, parca))


def _ada_korunsun_mu(parca: QgsGeometry, adalar, sonuc: dict) -> bool:
    """Dolgu bir adayı bozuyorsa True (dolgu reddedilir); yok olacak adanın iç yarıçapı güvenli yarıçap olur."""
    bozulan = _adayi_bozar(parca, adalar)
    if bozulan is None:
        return False
    ada, neden = bozulan
    sonuc["ada_korundu"] = sonuc.get("ada_korundu", 0) + 1
    if neden == "yok":  # yok olan adada güvenli yarıçap adanın iç yarıçapıdır (bölünmede boyun belirler)
        with contextlib.suppress(Exception):  # GEOS iç yarıçapı hesaplayamazsa yalnız sayılır
            r_in = ada["geom"].poleOfInaccessibility(0.05)[1]
            if r_in > 0:
                sonuc["guvenli_yaricap"] = round(min(sonuc.get("guvenli_yaricap", r_in), r_in), 1)
    return True


def _centikler(geom: QgsGeometry, kavsak: QgsGeometry, bolge: QgsGeometry, bolge_siniri, sinir: float) -> list:
    """Kavşak kutusuna değen üçgen çentikleri (düz uçların buluştuğu dış köşe) paralelkenara tamamlar."""
    if geom is None:
        return []
    kabuk = hassas_kesisim(geom, bolge).convexHull()
    kabuk_siniri = QgsGeometry(kabuk.constGet().boundary())
    out = []
    # Açılış: bir yol kenarı kabuğun kenarına denk gelince fark çentiğe sıfır kalınlıklı bir diken
    # ekleyebilir (kayan nokta gürültüsü); dikenli çentik üçgen sayılmaz, dış köşe sarılmazdı.
    for parca in _pieces(hassas_fark(kabuk, geom), kil=0.005):
        if parca.area() > sinir or parca.intersects(bolge_siniri) or not parca.intersects(kavsak.buffer(0.5, 4)):
            continue
        sade = parca.simplify(0.01)  # vertices() geçici geometride sarkan işaretçi bırakır
        noktalar = [QgsPointXY(v) for v in sade.vertices()][:-1]
        if len(noktalar) != 3:
            continue
        # Çentiğin iç köşesi dışbükey kabuğun sınırında olmayan köşedir.
        noktalar.sort(key=lambda n: QgsGeometry.fromPointXY(n).distance(kabuk_siniri))
        a, b, v = noktalar
        d = QgsPointXY(a.x() + b.x() - v.x(), a.y() + b.y() - v.y())
        dortgen = _polygonal(QgsGeometry.fromPolygonXY([[v, a, d, b, v]]).makeValid())
        if dortgen is not None and dortgen.area() <= 2.0 * sinir:
            out.append(_polygonal(hassas_fark(dortgen, geom)) or parca)
    return out


def _en_dar_aci(kavsak: QgsGeometry) -> float:
    """Kavşak kutusunun (iki yol içinin kesişimi, kabaca paralelkenar) en dar iç açısı (derece):
    yolların kesişme açısı. Hesaplanamazsa 90."""
    import math
    halka = kavsak.convexHull().simplify(0.05)
    if halka.isEmpty() or halka.type() != QgsWkbTypes.GeometryType.PolygonGeometry:
        return 90.0
    nok = halka.asPolygon()[0][:-1] if not halka.isMultipart() else halka.asMultiPolygon()[0][0][:-1]
    if len(nok) < 3:
        return 90.0
    en_dar = 180.0
    for i, b in enumerate(nok):
        a, c = nok[i - 1], nok[(i + 1) % len(nok)]
        v1, v2 = (a.x() - b.x(), a.y() - b.y()), (c.x() - b.x(), c.y() - b.y())
        n1, n2 = math.hypot(*v1), math.hypot(*v2)
        if n1 < 1e-6 or n2 < 1e-6:
            continue
        cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
        en_dar = min(en_dar, math.degrees(math.acos(cos)))
    return en_dar


def kavsak_yuvarla(diger, ada_kenari, kavsak: QgsGeometry, kose_yaricapi: float, kaldirim: float) -> dict:
    """Bir kavşağın köşelerini yuvarlar. Katmanlar düzenleme kipinde olmalı.

    kavsak: iki taşıt yolunun ortak alanı (kavşak kutusu). Kutunun çevresindeki
    bölgede taşıt yolu bordür yarıçapı (köşe yarıçapı + kaldırım) ile, platformun
    tamamı köşe yarıçapı ile kapanır (eş merkezli yaylar). Bordür dolgusu
    kaldırımdan alınıp taşıt yoluna, ada köşesi dolgusu kaldırıma (kaldırım
    yoksa taşıt yoluna) katılır. Ada kenarlarında köşe kolları silinir, yerine
    köşe yayı eklenir ve kollarla tek çizgide birleştirilir.
    """
    tip_index = diger.fields().indexOf(NESNE_TIP_ALANI)
    rb = float(kose_yaricapi)
    kaldirim = max(0.0, float(kaldirim))
    rc = rb + kaldirim
    box = kavsak.boundingBox()
    diag = (box.width() ** 2 + box.height() ** 2) ** 0.5
    # Bölge dar açılı köşelerin teğet noktalarını da içerir (15°'de köşeden ~7,6 R, 35°'de ~3,2 R).
    # Kapanış bölgenin alanıyla pahalılaşır: geniş bölge yalnız dar açılı kavşakta kullanılır.
    carpan = KOSE_BOLGESI if _en_dar_aci(kavsak) < 35.0 else 5.0
    bolge = kavsak.centroid().buffer(diag / 2.0 + carpan * rc + kaldirim + 3.0, 64)
    bolge_siniri = QgsGeometry(bolge.constGet().boundary()).buffer(0.05, 2)
    alan = bolge.boundingBox()
    alan.grow(2.0 * rc + 1.0)
    sonuc = {"eklenen_alan": 0.0, "bordur": 0, "kose": 0, "reddedilen": 0}

    feats = _features_near(diger, alan, [NESNE_TIP_ALANI])
    # Hesap bölgenin çevresinde (alan kutusu) yapılır: kapanış bölge içinde kutu kenarından en
    # az 2 rc uzaktaki geometriye bakar, sonuç kutunun tamamıyla aynıdır.
    # Refüj taşıt yoluyla birlikte kapanır; yoksa bölünmüş yolda refüj boşluğu dolardı.
    # Her nesne kutuya bir kez kırpılır: yol içi ve bütün platform aynı kırpılmış parçalardan birleşir.
    kirpik = [_kirp(f.geometry(), alan) for f in feats]
    yol_ici = _union([k for f, k in zip(feats, kirpik) if f.attribute(tip_index) in (TASIT_YOLU, REFUJ)])
    tum = _union(kirpik)
    if yol_ici is None or tum is None:
        return sonuc
    tum_once = tum

    # 0. Dış köşe çentiği: iki yol aynı noktada düz uçla bittiğinde (L kavşak) dış köşede
    # boşluk kalır; kapanış onu içe oyuk bir yayla doldururdu. Çentik paralelkenara
    # tamamlanır: platformunki kaldırıma, taşıt yolununki taşıt yoluna katılır, köşe sivri kalır.
    sinir = max(rb * rb, box.width() * box.height())
    # Bölgedeki adalar (platform dışı parçalar): hiçbir dolgu bir adayı yok edemez ya da bölemez.
    adalar = _bolge_adalari(bolge, tum, bolge_siniri)
    koseler = []
    for parca in _centikler(tum, kavsak, bolge, bolge_siniri, sinir):
        if _ada_korunsun_mu(parca, adalar, sonuc):
            sonuc["reddedilen"] += 1
            continue
        _adalardan_dus(parca, adalar)
        koseler.append(parca)
    if koseler:
        tum = _union([tum] + koseler)
    ty_centik = _centikler(yol_ici, kavsak, bolge, bolge_siniri, sinir)
    if ty_centik:
        yol_ici = _union([yol_ici] + ty_centik)

    # 1. Ada köşesi: özgün platformun kapanışı (R). Bordürden önce hesaplanır; bordür dolgusu
    # dar açıda ada köşesinin ötesine taşar ve ondan sonra hesaplanan ada yayı kaybolurdu.
    for parca in _pieces(hassas_fark(hassas_kesisim(_closing(tum, rb), bolge), tum), kil=0.02):
        if (not _corner_fill(parca, kavsak, rb, rc + kaldirim + 1.0, bolge_siniri)
                or _ada_korunsun_mu(parca, adalar, sonuc)):
            sonuc["reddedilen"] += 1
            continue
        _adalardan_dus(parca, adalar)
        koseler.append(parca)
    son_platform = _union([tum] + koseler)

    # 2. Bordür: taşıt yolu + refüj kapanışı (R + kaldırım, eş merkezli). Yalnız ada köşesi
    # yuvarlanan köşede; kaldırım yoksa iki yay aynıdır. Dolgu ada yayının içinde kalır.
    # Asimetrik kaldırımda her köşenin kendi kaldırımı var: ada köşesi dolgusunun yol içine
    # uzaklığı. Bordür her köşede ada yayıyla eş merkezli olsun diye kapanış her kaldırım
    # genişliği için ayrı yapılır; köşe, kendi kaldırımına ait bordür dolgusunu alır.
    yerel = {i: round(k.distance(yol_ici), 2) for i, k in enumerate(koseler)} if kaldirim > 0 else {}
    genislikler = sorted(set(yerel.values())) or [kaldirim]
    bordurler = [p for p in (_polygonal(hassas_kesisim(c, tum)) for c in ty_centik) if p is not None]
    for kd in genislikler:
        rc_k = rb + kd
        for parca in _pieces(hassas_fark(hassas_kesisim(_closing(yol_ici, rc_k), bolge), yol_ici),
                             kil=0.02):
            if yerel:
                i = min(yerel, key=lambda j: parca.distance(koseler[j]))
                if abs(yerel[i] - kd) > 0.05:
                    continue  # bu köşenin bordürü kendi kaldırımıyla kurulur
                yakin = parca.distance(koseler[i]) <= kd + 0.5
            else:
                yakin = kaldirim <= 0
            if not yakin or not _corner_fill(parca, kavsak, rc_k, 0.5, bolge_siniri):
                sonuc["reddedilen"] += 1
                continue
            parca = _kesisim(parca, son_platform)
            if parca is not None:
                bordurler.append(parca)

    # Yazım: ada köşesi dolgusu kaldırıma (kaldırım yoksa taşıt yoluna); bordür dolgusu
    # kaldırımdan alınıp taşıt yoluna katılır.
    for parca in koseler:
        if _merge_into(diger, feats, parca, (KALDIRIM, TASIT_YOLU), tip_index):
            sonuc["kose"] += 1
    for parca in bordurler:
        for feature in feats:
            if feature.attribute(tip_index) != KALDIRIM or not feature.hasGeometry()                     or not feature.geometry().intersects(parca):
                continue
            kalan = _polygonal(hassas_fark(feature.geometry(), parca))
            if kalan is None:
                diger.deleteFeature(feature.id())
                feature.setGeometry(QgsGeometry())
            else:
                diger.changeGeometry(feature.id(), kalan)
                feature.setGeometry(kalan)
        feats = [f for f in feats if f.hasGeometry() and not f.geometry().isEmpty()]
        if _merge_into(diger, feats, parca, (TASIT_YOLU,), tip_index):
            sonuc["bordur"] += 1
    feats = [f for f in feats if f.hasGeometry() and not f.geometry().isEmpty()]
    tum = _union([_kirp(f.geometry(), alan) for f in feats])
    sonuc["eklenen_alan"] = tum.area() - tum_once.area()
    if _ERTELENEN[0] is not None:
        _ERTELENEN[0].append(bolge)  # yol ağı kurulurken birleştirme sonda bir kez yapılır
        sonuc["birlesen"] = 0
    else:
        sonuc["birlesen"] = _kavsakta_birlestir(diger, feats, tip_index, bolge)

    if ada_kenari is not None:
        _ada_kenari_yuvarla(ada_kenari, tum, tum_once, koseler, bolge)
    return sonuc


_ERTELENEN = [None]  # yol ağı kurulurken kavşak bölgeleri; birleştirme sonda


def _ertelenenleri_birlestir(diger, bolgeler) -> int:
    """Ağ kurulurken ertelenen birleştirme: bütün kavşak bölgelerinde bir kez.

    Kavşakta birleşen parçalar ağ boyunca zincirlenir; her kavşakta birleştirilince taşıt
    yolu bütün ağı kaplayan tek poligona dönüşür ve sonraki her kavşak onu yeniden
    tamponlar (30 aks, 225 kavşakta 220 s). Parçalar kurma boyunca yol başına kalır.
    """
    if not bolgeler:
        return 0
    bolge = QgsGeometry.unaryUnion(bolgeler)
    tip_index = diger.fields().indexOf(NESNE_TIP_ALANI)
    feats = _features_near(diger, bolge.boundingBox(), [NESNE_TIP_ALANI])
    return _kavsakta_birlestir(diger, feats, tip_index, bolge)


def _kavsakta_birlestir(diger, feats, tip_index, bolge) -> int:
    """Kavşak bölgesinde birbirine değen aynı türden parçaları tek poligonda birleştirir.

    Kavşak kutusu bir yolun, ağız ve köşe dolguları öbür yolların taşıt yoluna ya da
    kaldırımına kalır; ayrı nesneler oldukları için kavşağın içinde parça sınırları
    çizgi olarak görünür. Birleşen nesnelerden ilki kalır, diğerleri silinir.
    """
    silinen = 0
    for tip in (TASIT_YOLU, KALDIRIM, REFUJ):
        grup = [f for f in feats if f.hasGeometry() and not f.geometry().isEmpty()
                and f.attribute(tip_index) == tip and f.geometry().intersects(bolge)]
        if len(grup) < 2:
            continue
        birlesim = QgsGeometry.unaryUnion([f.geometry() for f in grup])
        degismedi = True  # bu türde henüz birleşen yok: grubun geometrileri birlesim'i kuranlarla aynı
        for parca in birlesim.asGeometryCollection():
            # Kutusu parçanınkine değmeyen nesnenin parçayla ortak alanı olamaz. Ağ boyunca tek nesneye
            # birleşmiş taşıt yolu ya da kaldırım her parçada değil, yalnız yanında başka aday bulunan
            # parçada kesiştirilir (büyük planda parça sayısı kadar dev kesişim yapılıyordu).
            kutu = parca.boundingBox()
            adaylar = [f for f in grup if f.geometry().boundingBox().intersects(kutu)]
            if len(adaylar) < 2:
                continue
            uyeler = []
            hepsi_icinde = True
            for f in adaylar:
                ortak = hassas_kesisim(f.geometry(), parca).area()
                if ortak > _EPS_AREA:
                    uyeler.append(f)
                    hepsi_icinde = hepsi_icinde and ortak >= f.geometry().area() - _EPS_AREA
            if len(uyeler) < 2:
                continue
            # Üyeler bu parçanın içindeyse birleşimleri parçanın kendisidir.
            if hepsi_icinde:
                birlesen = _polygonal(parca)
            elif degismedi and len(uyeler) == len(grup):
                # Üyeler grubun kendisi (aynı sıra, değişmemiş geometriler): birleşimleri az önce kurulan
                # birlesim'dir. Ağ boyunca birleşmiş dev parça ikinci kez birleştirilmez.
                birlesen = _polygonal(birlesim)
            else:
                birlesen = _polygonal(QgsGeometry.unaryUnion([f.geometry() for f in uyeler]))
            yeni = _catlaksiz(birlesen)
            if yeni is None:
                continue
            degismedi = False
            diger.changeGeometry(uyeler[0].id(), yeni)
            uyeler[0].setGeometry(yeni)
            for f in uyeler[1:]:
                diger.deleteFeature(f.id())
                f.setGeometry(QgsGeometry())
                silinen += 1
    return silinen


def _ada_kenari_yuvarla(ada_kenari, platform: QgsGeometry, platform_once: QgsGeometry, koseler, bolge) -> None:
    """Köşe kollarını siler, köşe yaylarını ekler ve kollarla birleştirir.

    Kollar yeni platformun içinde kaldığı için 2 cm içe daraltılmış platformla
    farkı alınarak silinir; sınırda kalan kenarlar ve yol uçları dokunulmaz.
    Yay, köşe dolgusunun eski platforma değmeyen kenarıdır.
    """
    ic = _catlaksiz(platform).buffer(-0.02, 4)
    kutu = bolge.boundingBox()
    for feature in _features_near(ada_kenari, kutu, []):
        geometri = feature.geometry()
        if not geometri.intersects(ic):
            continue
        parcalar = _line_parts(hassas_fark(geometri, ic))
        if not parcalar:
            ada_kenari.deleteFeature(feature.id())
            continue
        ada_kenari.changeGeometry(feature.id(), _single_like(ada_kenari, parcalar[0]))
        tam = _kopya_kaynagi(ada_kenari, feature.id()) if len(parcalar) > 1 else None
        for parca in parcalar[1:]:
            ek = QgsFeature(tam)
            ek.setGeometry(_single_like(ada_kenari, parca))
            _clear_fid(ek, ada_kenari)
            ada_kenari.addFeature(ek)

    eski = platform_once.buffer(0.02, 4)
    for kose in koseler:
        sinir = QgsGeometry(kose.constGet().boundary())
        for yay in _line_parts(hassas_fark(sinir, eski)):
            n = yay.constGet().nCoordinates()
            uclar = [QgsGeometry.fromPointXY(QgsPointXY(yay.vertexAt(0))),
                     QgsGeometry.fromPointXY(QgsPointXY(yay.vertexAt(n - 1)))]
            ara = yay.boundingBox()
            ara.grow(0.5)
            # Yay önce bir ucundaki, sonra öbür ucundaki kola ikili olarak eklenir.
            hedef = None
            for uc in uclar:
                for f in _features_near(ada_kenari, ara, []):
                    if hedef is not None and f.id() == hedef.id():
                        continue
                    if f.geometry().distance(uc) > 0.3:
                        continue
                    parcalar = [hedef.geometry() if hedef is not None else yay, f.geometry()]
                    birlesik = _join_lines(parcalar, tol=0.3)
                    if birlesik is None:
                        continue
                    if hedef is None:
                        ada_kenari.changeGeometry(f.id(), _single_like(ada_kenari, birlesik))
                        hedef = _geometrisi(ada_kenari, f.id())
                    else:
                        ada_kenari.changeGeometry(hedef.id(), _single_like(ada_kenari, birlesik))
                        ada_kenari.deleteFeature(f.id())
                        hedef = _geometrisi(ada_kenari, hedef.id())
                    break
            if hedef is not None:
                # Yollarla çevrili adanın son köşesi: çizginin iki ucu buluşur, halka kapanır.
                halka = hedef.geometry().asPolyline() if not hedef.geometry().isMultipart() else []
                if len(halka) > 3 and 0 < halka[0].distance(halka[-1]) <= 0.3:
                    ada_kenari.changeGeometry(hedef.id(), _single_like(
                        ada_kenari, QgsGeometry.fromPolylineXY(halka + [halka[0]])))
                continue
            ozellik = {"AdaKenariCizgiTip": ADA_KENARI_TIPI, "CizgiKalinligi": ADA_KENARI_KALINLIK}
            ada_kenari.addFeature(_new_feature(ada_kenari, yay, ozellik))
    # Kesme ve birleştirmeden kalan santimlik kenar artıkları
    for feature in _features_near(ada_kenari, kutu, []):
        if feature.geometry().length() < 0.5:
            ada_kenari.deleteFeature(feature.id())


def _join_lines(lines, tol: float = 0.01):
    """Uçları tol içinde çakışan çizgileri köşe listesi üzerinden tek çizgiye zincirler.

    unaryUnion + mergeLines büyük koordinatlarda (TM, 10^6 m) milimetre altı uç
    farklarını birleştiremez; burada uçlar doğrudan eşlenir. Hepsi tek zincire
    girmezse None döner.
    """
    def pts(g):
        return [QgsPointXY(p) for p in (g.asPolyline() if not g.isMultipart() else g.asMultiPolyline()[0])]

    if any(g.isMultipart() and len(g.asMultiPolyline()) != 1 for g in lines):
        return None
    chain = pts(lines[0])
    rest = [pts(g) for g in lines[1:]]
    while rest:
        for i, other in enumerate(rest):
            if other[0].distance(chain[-1]) <= tol:
                chain = chain + other[1:]
            elif other[-1].distance(chain[-1]) <= tol:
                chain = chain + other[::-1][1:]
            elif other[-1].distance(chain[0]) <= tol:
                chain = other[:-1] + chain
            elif other[0].distance(chain[0]) <= tol:
                chain = other[::-1][:-1] + chain
            else:
                continue
            rest.pop(i)
            break
        else:
            return None
    return QgsGeometry.fromPolylineXY(chain)


# ---------------------------------------------------------------------------
# Ada kenarlarından imar adaları
# ---------------------------------------------------------------------------
def _hazir(geometri):
    """Çok kez "değiyor mu" diye sınanacak büyük geometrinin hazırlanmış GEOS motoru; geometri yoksa None."""
    if geometri is None or geometri.isEmpty():
        return None
    motor = QgsGeometry.createGeometryEngine(geometri.constGet())
    motor.prepareGeometry()
    return motor


def _degiyor(motor, geometri, aday) -> bool:
    """aday.intersects(geometri): hazırlanmış motorla, motor yoksa doğrudan (aynı yüklem)."""
    if motor is None:
        return aday.intersects(geometri)
    return motor.intersects(aday.constGet())


def _kirintisiz(geometry, en_az=50.0):
    """Ada parçalarından 50 m²'den küçük kırıntıları atar (Kontrol: 'çok küçük parça')."""
    if geometry is None:
        return None
    parcalar = [QgsGeometry(p) for p in geometry.asGeometryCollection() if p.area() >= en_az]
    if not parcalar:
        return None
    out = QgsGeometry.collectGeometry(parcalar)
    out.convertToMultiType()
    return out


def _ilgili_adaylar(adaylar, ilgili, pay: float = 1.0) -> set:
    """adalari_olustur'un ``ilgili`` dikdörtgenleri için işlenecek adayların sıraları.

    Bir adaydan çıkan ada adayın 5 cm tamponunun içindedir (gönye sınırıyla en çok 20 cm): kutusu ``pay``
    kadar büyütülmüş aday kutusunun dışına taşmaz. Dikdörtgenlere değen kutular ve onlara zincirle değen
    kutular alınır: aynı adayı ikinci kez bulmayı eleyen karşılaştırma (ekle) yalnız kutusu değen adaylar
    arasındadır, alınan adayların sonucu bütün adaylar işlenince alınacak sonuçla aynıdır."""
    from qgis.core import QgsRectangle, QgsSpatialIndex
    dizin = QgsSpatialIndex()
    kutular = []
    for no, aday in enumerate(adaylar):
        kutu = QgsRectangle(aday.boundingBox())
        kutu.grow(pay)
        kutular.append(kutu)
        dizine_ekle(dizin, no, kutu)
    alinan, bekleyen = set(), []
    for dikdortgen in ilgili:
        for no in dizin.intersects(dikdortgen):
            if no not in alinan:
                alinan.add(no)
                bekleyen.append(no)
    while bekleyen:
        for no in dizin.intersects(kutular[bekleyen.pop()]):
            if no not in alinan:
                alinan.add(no)
                bekleyen.append(no)
    return alinan


def elle_kenarlar(ada_kenari, kutu=None) -> list:
    """Elle çizilmiş (yolsuz) ada kenarları: yol motorunun ada kenarı görünümü (TurluKatman) bunları göstermez;
    ada üretimi kapatıcı çizgi olarak ekler. ``kutu`` verilirse ona kırpılır."""
    alt = _alt(ada_kenari)
    if alt is None or alt.fields().indexFromName("ElleKenar") < 0:
        return []
    # Yalnız tür ve işaret sütunu: bütün sütunlarla okuma her nesnede Kontrol sanal alanını hesaplatır.
    istek = QgsFeatureRequest().setFilterExpression("\"mpyy_tur\" = 'AdaKenari' AND \"ElleKenar\" = 1")
    istek.setSubsetOfAttributes(["mpyy_tur", "ElleKenar"], alt.fields())
    if kutu is not None:
        istek.setFilterRect(kutu)
    out = []
    for f in alt.getFeatures(istek):
        if not f.hasGeometry():
            continue
        g = f.geometry() if kutu is None else hassas_kesisim(f.geometry(), QgsGeometry.fromRect(kutu))
        if g is not None and not g.isEmpty():
            out.append(g)
    return out


def _elle_kenar_istegi(alt, kutu=None):
    istek = QgsFeatureRequest().setFilterExpression("\"mpyy_tur\" = 'AdaKenari' AND \"ElleKenar\" = 1")
    istek.setSubsetOfAttributes(["mpyy_tur", "ElleKenar"], alt.fields())
    if kutu is not None:
        istek.setFilterRect(kutu)
    return istek


def elle_kenarlari_kirp(ada_kenari, diger, kutu=None, sinir: QgsGeometry | None = None, komut: bool = True) -> int:
    """Yolsuz (elle çizilmiş) ada kenarının sonradan üstünden geçen yolun platformunda kalan kısmı atılır.

    Yol motoru elle kenarı görmez (TurluKatman): yeni yol ya da yeniden kurulan ağ onu kesmez. Kenar
    platformla farkına indirilir; platformun öte yanına taşan kısa uç (öğrencinin çizdiği serbest ucu taşıyan,
    öbür ucu platforma dayanan parça) atılır. Uç platforma, başka bir elle kenara ya da plan sınırına
    dayanıyorsa parça kalır. Parçalar aynı niteliklerle ayrı nesne olur, hiçbir şey kalmazsa kenar silinir.
    ``komut``: kendi geri alma adımını açar (katman düzenlemede değilse açılıp kaydedilir); False ise çağıranın
    açık düzenleme komutuna yazar. Dönüş: değişen ya da silinen kenar sayısı."""
    alt = _alt(ada_kenari)
    if alt is None or diger is None or alt.fields().indexFromName("ElleKenar") < 0:
        return 0
    kenarlar = {f.id(): QgsGeometry(f.geometry()) for f in alt.getFeatures(_elle_kenar_istegi(alt, kutu))
                if f.hasGeometry()}
    if not kenarlar:
        return 0
    sinir_kenari = None
    if sinir is not None and not sinir.isEmpty():
        sinir_kenari = QgsGeometry(sinir.constGet().boundary())
    plan = {}
    for fid, g in kenarlar.items():
        cevre = g.boundingBox()
        cevre.grow(1.0)
        platform = _union([f.geometry() for f in _features_near(diger, cevre, [])])
        if platform is None or platform.isEmpty() or not g.intersects(platform):
            continue
        kalan = hassas_fark(g, platform)
        parcalar = [p for p in _line_parts(kalan) if p.length() >= 0.5] if kalan is not None else []
        if len(parcalar) == 1 and abs(parcalar[0].length() - g.length()) <= _EPS_LENGTH:
            continue  # kenar platforma yalnız değiyor (ucu yolun ada kenarına yakalanmış)
        if len(parcalar) > 1:
            komsu = [QgsGeometry(f.geometry()) for f in alt.getFeatures(_elle_kenar_istegi(alt, cevre))
                     if f.hasGeometry() and f.id() != fid]
            dayanak = [platform] + komsu + ([sinir_kenari] if sinir_kenari is not None else [])
            toplam = sum(p.length() for p in parcalar)
            serbest = [u for u in (QgsGeometry.fromPointXY(QgsPointXY(n)) for n in _uc_noktalari(g))
                       if min(d.distance(u) for d in dayanak) > 1e-3]

            def tasma(p):
                return (p.length() < 0.2 * toplam and any(u.distance(p) < 1e-6 for u in serbest)
                        and p.distance(platform) < 1e-3)
            parcalar = [p for p in parcalar if not tasma(p)] or parcalar
        plan[fid] = parcalar
    if not plan:
        return 0
    acildi = komut and not alt.isEditable()
    if acildi and not alt.startEditing():
        raise YolYazmaHatasi(f"{alt.name()} düzenlemeye açılamadı.")
    if komut:
        komut_ac(alt, "Yolsuz ada kenarını yolda kes")
    try:
        for fid, parcalar in plan.items():
            if not parcalar:
                alt.deleteFeature(fid)
                continue
            tam = _kopya_kaynagi(alt, fid) if len(parcalar) > 1 else None
            alt.changeGeometry(fid, _single_like(alt, parcalar[0]))
            for parca in parcalar[1:]:
                ek = QgsFeature(tam)
                ek.setGeometry(_single_like(alt, parca))
                _clear_fid(ek, alt)
                if not alt.addFeature(ek):
                    raise YolYazmaHatasi("Yolsuz ada kenarı parçası eklenemedi.")
        if komut:
            alt.endEditCommand()
        if acildi:
            _kaydedildi(alt)
            if not alt.commitChanges():
                raise YolYazmaHatasi(f"{alt.name()} kaydedilemedi: " + "; ".join(alt.commitErrors()))
    except Exception:
        if komut:
            alt.destroyEditCommand()
        if acildi:
            alt.rollBack()
        raise
    return len(plan)


def _uc_noktalari(g: QgsGeometry) -> list:
    out = []
    for parca in (g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]):
        if len(parca) >= 2:
            out.extend([parca[0], parca[-1]])
    return out


def adalari_olustur(ada_kenari, diger, sinir: QgsGeometry | None = None, mevcut: QgsGeometry | None = None,
                    secili: QgsGeometry | None = None, kutu=None, ilgili=None) -> dict:
    """Ada kenarlarının çevrelediği alanları imar adası poligonu olarak döndürür.

    Ada kenarları (varsa plan onama sınırının kenarıyla birlikte) düğümlenip
    poligonlaştırılır. Yol platformundan (DigerYolNesneleri) oluşan parçalar
    atılır; kalan adadan platformla ortak kısım çıkarılır, ada ile yol bindirmez.
    Sınır verilirse yalnız sınırın içindeki adalar alınır. Yol ağının kenarında
    açık kalan adalar ancak sınırla kapanır; hiç ada kenarına değmeyen parça (yalnız
    sınırla çevrili alan) ada sayılmaz. ``mevcut``: daha önce çizilmiş adalar; alanının
    yarısından fazlası bunlarla örtüşen ada üretilmez, daha azı örtüşüyorsa ortak kısım çıkarılır.

    ``secili``: seçili ada kenarları; verilirse yalnız bunlara değen adalar üretilir.

    ``kutu``: verilirse yalnız tamamı bu dikdörtgenin içinde kalan adalar aranır (yerel
    yeniden kurma); kenarlar ve platform kutuya kırpılır.

    ``ilgili``: dikdörtgenler; verilirse çağıran yalnız bunlara değen adaları kullanır. Ancak onlara değebilecek
    adaylar ve (aynı adanın iki kez bulunmasını eleyen karşılaştırma için) kutuları bunlara zincirle değen
    adaylar işlenir: dönen listenin dikdörtgenlere değen adaları, sırası ve şekilleriyle, ``ilgili``
    verilmeden dönenlerle aynıdır; öbürleri eksik olabilir, "yol" ve "mevcut" sayıları da kısmidir.

    Dönüş: {"adalar": [poligon], "yol": atılan yol parçası, "mevcut": atlanan ada}
    """
    from qgis.core import QgsSpatialIndex
    if kutu is None:
        # Yalnız geometri: bütün sütunlarla okumak her nesnede Kontrol sanal alanını hesaplatır.
        istek = QgsFeatureRequest().setNoAttributes()
        cizgiler = [f.geometry() for f in ada_kenari.getFeatures(QgsFeatureRequest(istek)) if f.hasGeometry()]
        platform = _union([f.geometry() for f in diger.getFeatures(QgsFeatureRequest(istek)) if f.hasGeometry()])
    else:
        dikdortgen = QgsGeometry.fromRect(kutu)
        cizgiler = [g for g in (hassas_kesisim(f.geometry(), dikdortgen) for f in _features_near(ada_kenari, kutu, []))
                    if not g.isEmpty()]
        platform = _union([_kirp(f.geometry(), kutu) for f in _features_near(diger, kutu, [])])
    cizgiler += elle_kenarlar(ada_kenari, kutu)
    kenarlar = _union(cizgiler).buffer(0.05, 2) if cizgiler else None
    sonuc = {"adalar": [], "yol": 0, "mevcut": 0, "mevcut_adalar": []}
    # Platform ve mevcut adalarla "değiyor mu" sınamaları hazırlanmış geometriyle (sonuç aynı, her adayda
    # bütün platform yeniden GEOS'a çevrilmez).
    platform_motoru = _hazir(platform)
    mevcut_motoru = _hazir(mevcut)

    gorulen = []  # aynı ada hem delikten hem kenarlardan bulunur; bir kez sayılır
    gorulen_dizini = QgsSpatialIndex()  # gorulen'in sınır kutuları: her aday öncekilerin hepsiyle sınanmaz

    secim = secili.buffer(0.5, 2) if secili is not None and not secili.isEmpty() else None

    def ekle(aday):
        """Adayı mevcut ve önceden bulunan adalarla karşılaştırıp ekler."""
        if secim is not None and hassas_kesisim(QgsGeometry(aday.constGet().boundary()), secim).length() < 1.0:
            return
        for i in sorted(gorulen_dizini.intersects(aday.boundingBox())):  # ilk bulunan, eklenme sırasıyla
            onceki = gorulen[i]
            if aday.intersects(onceki) and hassas_kesisim(aday, onceki).area() > 0.5 * min(aday.area(), onceki.area()):
                return
        dizine_ekle(gorulen_dizini, len(gorulen), aday.boundingBox())
        gorulen.append(aday)
        if mevcut is not None and _degiyor(mevcut_motoru, mevcut, aday):
            if hassas_kesisim(aday, mevcut).area() > 0.5 * aday.area():
                sonuc["mevcut"] += 1
                sonuc["mevcut_adalar"].append(aday)
                return
            # Önceden çizilmiş adayla kısmen örtüşen parça: yalnız boş kalan kısım ada olur.
            aday = _polygonal(hassas_fark(aday, mevcut))
            if aday is None:
                return
        sonuc["adalar"].append(aday)

    # Adaylar işlenme sırasıyla: önce platformun delikleri, sonra ada kenarlarının çevrelediği yüzler.
    # 1. Yollarla tamamen çevrili adalar: platformun içindeki delikler. Ada kenarı halkasının
    # kusursuz birleşmesine bağlı değildir; ada platformla aynı sınırı paylaşır.
    delikler = []
    if platform is not None:
        kapali = platform.buffer(0.05, 2, CAP_FLAT, JOIN_MITER, 4.0).buffer(-0.05, 2, CAP_FLAT, JOIN_MITER, 4.0)
        for parca in kapali.asGeometryCollection():
            if parca.type() != QgsWkbTypes.GeometryType.PolygonGeometry:
                continue
            halkalar = parca.asPolygon()
            for halka in halkalar[1:]:
                delik = QgsGeometry.fromPolygonXY([halka])
                if delik.area() >= 1.0:
                    delikler.append(delik)
    sinirli = sinir is not None and not sinir.isEmpty()
    if sinirli:
        for parca in sinir.asGeometryCollection():
            if parca.type() == QgsWkbTypes.GeometryType.PolygonGeometry:
                halka = QgsGeometry(parca.constGet().boundary())
                if kutu is None:
                    cizgiler.append(halka)
                    continue
                # Kenarlar gibi plan sınırı da kutuya kırpılır (kayan noktada: kutunun içindeki köşeler aynı kalır).
                # Kırpılmamış sınır, kutunun dışında kenar kalmadığı için planın bütününü çevreleyen dev bir yüz
                # kapatıyordu (150 ha: 1,42 km²); kutuda yalnız tamamı kutunun içinde kalan adalar aranır.
                cizgiler += [QgsGeometry(p) for p in halka.intersection(dikdortgen).asGeometryCollection()
                             if p.type() == QgsWkbTypes.GeometryType.LineGeometry]
    # 2. Ada kenarı ve plan sınırının çevrelediği adalar (yol ağının kenarı sınırla kapanır).
    yuzler = []
    if cizgiler:
        dugumlu = QgsGeometry.unaryUnion(cizgiler)
        yuzler = [QgsGeometry(p) for p in QgsGeometry.polygonize([dugumlu]).asGeometryCollection()]
    islenecek = _ilgili_adaylar(delikler + yuzler, ilgili) if ilgili is not None else None
    ic_sinir = sinir.buffer(0.05, 2) if sinirli else None  # delikte de aynı tampon: bir kez

    for no, delik in enumerate(delikler):
        if islenecek is not None and no not in islenecek:
            continue
        aday = hassas_fark(delik.buffer(0.05, 2, CAP_FLAT, JOIN_MITER, 4.0), platform)
        if sinirli:
            if not ic_sinir.contains(delik.pointOnSurface()):
                continue
            aday = hassas_kesisim(aday, sinir)
        aday = _kirintisiz(_polygonal(aday))
        if aday is not None:
            ekle(aday)
    if not cizgiler:
        return sonuc
    for no, aday in enumerate(yuzler, len(delikler)):
        if islenecek is not None and no not in islenecek:
            continue
        alan = aday.area()
        if alan < 1.0:
            continue
        if ic_sinir is not None and not ic_sinir.contains(aday.pointOnSurface()):
            continue
        if (platform is not None and _degiyor(platform_motoru, platform, aday)
                and hassas_kesisim(aday, platform).area() > 0.5 * alan):
            sonuc["yol"] += 1
            continue
        # Ada kenarı ile platform sınırı arasında santimlik kıl boşluk kalmasın: ada 5 cm
        # genişletilip platform ve sınır dışı çıkarılır, ada ile yol ortak sınırı paylaşır.
        aday = aday.buffer(0.05, 2, CAP_FLAT, JOIN_MITER, 4.0)
        if platform is not None:
            aday = hassas_fark(aday, platform)
        if sinir is not None and not sinir.isEmpty():
            aday = hassas_kesisim(aday, sinir)
        aday = _polygonal(aday)
        if aday is None:
            continue
        aday = _kirintisiz(aday)
        if aday is None:
            continue
        # Ada en az bir kenarından ada kenarıyla sınırlanır; yalnız plan sınırıyla çevrili alan ada değildir.
        if kenarlar is None or hassas_kesisim(QgsGeometry(aday.constGet().boundary()), kenarlar).length() < 1.0:
            continue
        ekle(aday)
    return sonuc


# ---------------------------------------------------------------------------
# Yol ağını akslardan yeniden kurma (yol düzenlenince platform, kavşak ve adalar izler)
# ---------------------------------------------------------------------------
def _ortusme(a: QgsGeometry, b: QgsGeometry) -> float:
    """Kesişim / birleşim (IoU): iki alanın ne kadar aynı olduğu, 0-1."""
    if a is None or b is None or not a.intersects(b):
        return 0.0
    kesisim = hassas_kesisim(a, b).area()
    birlesim = a.area() + b.area() - kesisim
    return kesisim / birlesim if birlesim > 0 else 0.0


def _ada_katmanlari(adalar) -> list:
    """Ada katmanları listesi: tek katman (birleşik şemada alan katmanı) ya da resmî şemanın
    fonksiyon tabloları ve "İmar Adaları" ara katmanı."""
    if adalar is None:
        return []
    return [k for k in (adalar if isinstance(adalar, (list, tuple)) else [adalar]) if k is not None]


def _adalari_bagla(adalar, ada_suzgeci, ada_kenari, diger, sinir, pencere=None):
    """Önceki ağın blokları ve onlara bağlı adalar (düzenlemeden önceki platformla).

    Dönüş: (bagli: (katman sırası, fid) -> eski blok, kesilecek: bloğa denk gelmeyen adalar,
    kutu). ``pencere`` verilirse yalnız ona değen adalar.
    """
    bagli, kesilecek, kutu = {}, [], None
    adaylar = []
    for no, katman in enumerate(_ada_katmanlari(adalar)):
        istek = QgsFeatureRequest().setSubsetOfAttributes([])
        if ada_suzgeci:
            istek.setFilterExpression(ada_suzgeci)
        if pencere is not None:
            istek.setFilterRect(pencere.boundingBox())
        adaylar += [((no, f.id()), f.geometry()) for f in katman.getFeatures(istek)
                    if f.hasGeometry() and (pencere is None or f.geometry().intersects(pencere))]
    if pencere is not None:
        # Pencereye değen bloklar pencerenin ve ona değen adaların kutusundan taşmaz: yol
        # silinince birleşen blok iki eski bloğun birleşimidir.
        kutu = pencere.boundingBox()
        for _anahtar, g in adaylar:
            kutu.combineExtentWith(g.boundingBox())
        kutu.grow(10.0)
    # Yalnız adaylara değen bloklar eşleşebilir (ortüşmesi 0 olan blok seçilmez): öbürleri işlenmez.
    ilgili = [g.boundingBox() for _a, g in adaylar] if pencere is not None else None
    eski_bloklar = adalari_olustur(ada_kenari, diger, sinir, kutu=kutu, ilgili=ilgili)["adalar"] if adaylar else []
    for anahtar, g in adaylar:
        en_iyi = max(eski_bloklar, key=lambda b: _ortusme(g, b), default=None)
        if en_iyi is not None and _ortusme(g, en_iyi) > 0.9:
            bagli[anahtar] = en_iyi
        else:
            kesilecek.append(anahtar)
    return bagli, kesilecek, kutu


def _plan_hafizasi(adalar, ada_kenari):
    """Ada katmanı verilmişse planın ada hafızası (core/ada_hafizasi.py), yoksa None."""
    if not _ada_katmanlari(adalar):
        return None
    from .ada_hafizasi import plan_hafizasi
    return plan_hafizasi(ada_kenari)


def _duzenlenecek_ada_katmanlari(adalar, bagli, kesilecek, hafiza=None, pencere=None) -> list:
    """Yalnız adası değişebilecek katmanlar düzenlemeye açılır (resmî şemada onlarca tablo var).
    ``hafiza``: ada hafızası; pencereye değen kayıtların katmanları da açılır (geri getirilen ada
    kendi fonksiyon tablosuna, işlemin geri alma adımında yazılır)."""
    katmanlar = _ada_katmanlari(adalar)
    if len(katmanlar) == 1:
        return katmanlar
    nolar = {no for no, _fid in list(bagli) + list(kesilecek)}
    if hafiza is not None:
        from .ada_hafizasi import katman_anahtari
        anahtarlar = hafiza.katman_anahtarlari(pencere)
        if anahtarlar:
            nolar |= {no for no, k in enumerate(katmanlar) if katman_anahtari(k) in anahtarlar}
    return [k for no, k in enumerate(katmanlar) if no in nolar]


# Ada yeni bloğu, eski bloğuyla en az bu kadar örtüşüyorsa (kesişim / birleşim) alır. Yalnız 5 cm'lik tamponla değen
# komşu blok ya da kutunun dışına taşan dev yüz (oran 0,01'den az) adayı alamaz; yol silinince birleşen bloklar,
# yolun böldüğü parçalar ve daralan blok bunun çok üstündedir.
ADA_ESLESME_ORANI = 0.1


def _adalari_uydur(adalar, bagli, kesilecek, ada_kenari, diger, sinir, sayac, pencere=None, kutu=None,
                   ada_hedefi=None, ada_suzgeci=None, hafiza=None) -> None:
    """Adalar yeni bloklara uyar; yeni kapanan ya da yolun böldüğü bloklar fonksiyonsuz ada
    olur (bir adanın zaten kapladığı blok hariç); bloğa denk gelmeyen kullanım poligonlarının
    platforma taşan kısmı kesilir.

    ``ada_hedefi``: yeni blokların yazılacağı katmanı veren işlev (resmî şemada "İmar Adaları"
    ara katmanı, gerekirse açılır); verilmezse ilk ada katmanı.

    ``hafiza``: ada hafızası (core/ada_hafizasi.py). Platformun ya da bir kavşak adasının altında
    kalıp silinen ada nitelikleriyle hafızaya yazılır; yeni blok hafızadaki bir kayda uyarsa
    (IoU ≥ 0,9) fonksiyonsuz ada yerine kaydın katmanına (resmî şemada fonksiyon tablosu; tablo
    projede yoksa ara katman) kaydın nitelikleriyle yazılır. Verilmezse ada kenarının planından alınır."""
    katmanlar = _ada_katmanlari(adalar)
    if hafiza is None and katmanlar:
        from .ada_hafizasi import plan_hafizasi
        hafiza = plan_hafizasi(ada_kenari)
    # Pencerede yalnız ona değen bloklar kullanılır: öbürleri işlenmez (değenler aynı çıkar).
    ilgili = [pencere.boundingBox()] if pencere is not None else None
    yeni_bloklar = adalari_olustur(ada_kenari, diger, sinir, kutu=kutu, ilgili=ilgili)["adalar"]
    if pencere is not None:
        yeni_bloklar = [b for b in yeni_bloklar if b.intersects(pencere)]
    kullanilan = set()
    sahip = {}  # yeni blok -> (katman sırası, fid): bloğu alan ada
    ortaklar = {}  # yeni blok -> [(katman sırası, fid, kendi parçası)]: aynı bloğa düşen öbür adalar
    # Büyük ada önce: yol silinip iki blok birleşince birleşen bloğu büyük ada alır.
    for (no, fid), eski in sorted(bagli.items(), key=lambda t: -t[1].area()):
        adaylar = [(i, _ortusme(eski, b)) for i, b in enumerate(yeni_bloklar) if i not in kullanilan]
        i, oran = max(adaylar, key=lambda t: t[1]) if adaylar else (None, 0.0)
        if i is None or oran < ADA_ESLESME_ORANI:
            # Bloğu başka bir ada aldıysa (birleşen bloklar): bu ada kendi parçasını korur, sahibinden çıkar.
            ev = next((j for j in sahip if yeni_bloklar[j].intersects(eski)
                       and hassas_kesisim(yeni_bloklar[j], eski).area() > 0.5 * eski.area()), None)
            if ev is not None:
                parca = _polygonal(hassas_kesisim(eski, yeni_bloklar[ev]))
                if parca is not None:
                    ortaklar.setdefault(ev, []).append((no, fid, parca))
            continue
        # Yol adanın bloğunu böldüyse parçaların her biri bu adanın niteliklerini taşıyan ayrı
        # ada olur (bölme): blok alanının yarısından çoğu eski bloğun içinde kalan yeni bloklar.
        parcalar = [j for j, b in enumerate(yeni_bloklar) if j not in kullanilan and j != i and b.intersects(eski)
                    and hassas_kesisim(eski, b).area() > 0.5 * b.area()]
        kullanilan.update([i, *parcalar])
        sahip[i] = (no, fid, [yeni_bloklar[j] for j in parcalar])
        sayac["guncellenen_ada"] += 1
    sahipler = {(no, fid) for no, fid, _e in sahip.values()}
    for i, (no, fid, ek_parcalar) in sahip.items():
        blok = yeni_bloklar[i]
        if i in ortaklar:  # birleşen blok: öbür adaların parçaları sahibin bloğundan çıkarılır
            blok = _polygonal(hassas_fark(blok, QgsGeometry.unaryUnion([p for _n, _f, p in ortaklar[i]])))
            for o_no, o_fid, parca in ortaklar[i]:
                _alt(katmanlar[o_no]).changeGeometry(o_fid, _yazilabilir(katmanlar[o_no], parca))
                sayac["guncellenen_ada"] += 1
            if blok is None:
                continue
        # Blokta başka adalar da durabilir (bir bloğu paylaşan, bloğa bağlanmayan adalar: ör. park ve eğitim
        # alanı aynı blokta). Yol silinip bloklar birleşince bloğu alan ada onların üstüne binmesin.
        ortak_fid = {(n_, f_) for n_, f_, _p in ortaklar.get(i, [])}
        dolu = []
        for k_no, katman in enumerate(katmanlar):
            istek = QgsFeatureRequest().setFilterRect(blok.boundingBox()).setSubsetOfAttributes([])
            if ada_suzgeci:
                istek.setFilterExpression(ada_suzgeci)
            for f in katman.getFeatures(istek):
                if (k_no, f.id()) in sahipler or (k_no, f.id()) in ortak_fid or not f.hasGeometry():
                    continue
                g = f.geometry()
                if not g.intersects(blok):
                    continue
                kesit = _polygonal(hassas_kesisim(g, blok))
                if kesit is not None and kesit.area() > 0.01:  # yerinde kalan adanın her parçası korunur
                    dolu.append(kesit)
        if dolu:
            blok = _polygonal(hassas_fark(blok, QgsGeometry.unaryUnion(dolu)))
            if blok is None:
                continue
        _parcalara_yaz(katmanlar[no], fid, [blok] + ek_parcalar, sayac)
    yeni = [b for i, b in enumerate(yeni_bloklar) if i not in kullanilan]
    if yeni:
        # Bir adanın (ör. bloğa bağlanamayan elle çizilmiş kullanım) zaten kapladığı blok eklenmez.
        kapsam = yeni[0].boundingBox()
        for b in yeni[1:]:
            kapsam.combineExtentWith(b.boundingBox())
        var_olan = []
        for katman in katmanlar:
            istek = QgsFeatureRequest().setFilterRect(kapsam).setSubsetOfAttributes([])
            if ada_suzgeci:
                istek.setFilterExpression(ada_suzgeci)
            var_olan += [f.geometry() for f in katman.getFeatures(istek) if f.hasGeometry()]
        kalan = []
        for b in yeni:
            kesitler = [hassas_kesisim(g, b) for g in var_olan if g.intersects(b)]
            if sum(k.area() for k in kesitler) >= 0.5 * b.area():
                continue
            # Blokta duran adalar (ör. bloğu eşleşme oranının altında kalan dar ada) bloktan çıkarılır, bloğu alan
            # adadaki gibi: yeni ada onların üstüne binmez, 50 m²'den küçük kırıntı ada olmaz, kalan her parça ayrı
            # ada olur. Önce dar ada yerinde kalıyor, birleşen blok bütünüyle üstüne yeni ada olarak yazılıyordu
            # (inceleme: 1.104 m² çakışma).
            dolu = [k for k in (_polygonal(k_) for k_ in kesitler) if k is not None and k.area() > 0.01]
            if not dolu:
                kalan.append(b)
                continue
            b = _kirintisiz(_polygonal(hassas_fark(b, QgsGeometry.unaryUnion(dolu))))
            if b is not None:
                kalan += [QgsGeometry(p) for p in b.asGeometryCollection()]
        yeni = kalan
    if yeni:
        from qgis.core import QgsVectorLayerUtils
        # Hafızadaki bir adaya uyan blok o adanın katmanına, nitelikleriyle (AdaNo boşsa) geri gelir.
        geri_gelen, yeni = _hafizadan_ayir(hafiza, yeni, katmanlar, ada_hedefi)
        gruplar = {}
        for hedef, f in geri_gelen:
            gruplar.setdefault(id(_alt(hedef)), (hedef, []))[1].append(f)
        if yeni:
            hedef = ada_hedefi() if ada_hedefi is not None else katmanlar[0]
            nesneler = [QgsVectorLayerUtils.createFeature(_alt(hedef), _yazilabilir(hedef, b)) for b in yeni]
            gruplar.setdefault(id(_alt(hedef)), (hedef, []))[1].extend(nesneler)
        for hedef, nesneler in gruplar.values():
            if _alt(hedef).isEditable():
                for f in nesneler:
                    _alt(hedef).addFeature(f)
            else:  # resmî şemanın bellekteki ara katmanı
                _alt(hedef).dataProvider().addFeatures(nesneler)
                _alt(hedef).triggerRepaint()
        sayac["yeni_ada"] += len(yeni)
        if geri_gelen:
            sayac["hafizadan_ada"] = sayac.get("hafizadan_ada", 0) + len(geri_gelen)
    kutu = pencere.boundingBox() if pencere is not None else None
    platform = _union([f.geometry() for f in (_features_near(diger, kutu, []) if kutu is not None
                                              else diger.getFeatures(QgsFeatureRequest().setNoAttributes()))
                       if f.hasGeometry()])
    if platform is not None:
        # Ada hiçbir zaman yol platformuyla ya da bir kavşak adasıyla (merkez ada, ayırıcı/damla ada) çakışmaz:
        # bloğa bağlanmayan kullanım poligonlarının yanında, pencerede bunlara taşan her ada kesilir; tamamen
        # altlarında kalan ada (ör. kavşak bölgesinde kalmış küçük parça) silinir ve bildirilir.
        kapsam = kutu if kutu is not None else platform.boundingBox()
        kavsak_adalari = {}
        for no, katman in enumerate(katmanlar):
            if katman.fields().indexOf(KAVSAK_ALANI) < 0:
                continue
            istek = (QgsFeatureRequest().setFilterRect(kapsam).setFilterExpression(f'"{KAVSAK_ALANI}" IS NOT NULL')
                     .setSubsetOfAttributes([]))
            for f in katman.getFeatures(istek):
                if f.hasGeometry():
                    kavsak_adalari[(no, f.id())] = f.geometry()
        engel = _union([platform] + list(kavsak_adalari.values()))
        motor = QgsGeometry.createGeometryEngine(engel.constGet())
        motor.prepareGeometry()
        adaylar = [a for a in dict.fromkeys(kesilecek) if a not in kavsak_adalari]
        for no, katman in enumerate(katmanlar):
            istek = QgsFeatureRequest().setFilterRect(kapsam).setNoAttributes()
            if ada_suzgeci:
                istek = (QgsFeatureRequest().setFilterRect(kapsam).setFilterExpression(ada_suzgeci)
                         .setSubsetOfAttributes([]))
            for f in katman.getFeatures(istek):
                if not f.hasGeometry() or (no, f.id()) in adaylar or (no, f.id()) in kavsak_adalari:
                    continue
                # Kenardan değmek çakışma değildir: 5 cm içeri alınmış ada engele değiyorsa taşmıştır.
                ic = f.geometry().buffer(-0.05, 2)
                if not ic.isEmpty() and motor.intersects(ic.constGet()):
                    adaylar.append((no, f.id()))
        yutulan = []
        for no, fid in adaylar:
            katman = katmanlar[no]
            g = _geometrisi(katman, fid).geometry()
            if g is None or not g.intersects(engel) or hassas_kesisim(g, engel).area() < 0.5:
                continue
            kalan = _polygonal(hassas_fark(g, engel))
            parcalar = [p for p in kalan.asGeometryCollection() if p.area() >= 0.5] if kalan is not None else []
            if parcalar:
                _parcalara_yaz(katman, fid, parcalar, sayac)
                sayac["kesilen"] += 1
            else:
                if hafiza is not None:  # yol ya da çözüm kalkınca ada nitelikleriyle geri gelir
                    from .ada_hafizasi import katman_anahtari, nitelikleri_oku
                    hafiza.hatirla(katman_anahtari(katman), g, nitelikleri_oku(katman, fid))
                _alt(katman).deleteFeature(fid)
                yutulan.append(round(g.area()))
        if yutulan:
            sayac["yutulan_ada"] = len(yutulan)
            sayac["hata"].append(f"{len(yutulan)} ada tamamen yol platformunun ya da bir kavşak adasının altında kaldı "
                                 f"ve silindi ({', '.join(f'{a} m²' for a in yutulan[:5])}); Ctrl+Z ile geri "
                                 "alınabilir. Ada hafızaya alındı: yol ya da kavşak çözümü kalkınca aynı yerde "
                                 "nitelikleriyle geri gelir.")


def _hafizadan_ayir(hafiza, bloklar, katmanlar, ada_hedefi) -> tuple:
    """Yeni bloklardan ada hafızasındaki bir kayda uyanları ayırır.

    Dönüş: ([(hedef katman, yeni nesne)], hafızaya uymayan bloklar). Hedef, kaydın katmanıdır
    (anahtarla bulunur); katman artık yoksa yeni blokların katmanı (resmî şemada ara katman).
    Kaydın AdaNo'su başka bir adada kullanılıyorsa nesnede boş kalır."""
    if hafiza is None or not bloklar or not hafiza.kayitlar():
        return [], list(bloklar)
    from .ada_hafizasi import katman_anahtari, nitelikleri_yaz
    anahtarlar = {katman_anahtari(k): k for k in katmanlar}
    ada_nolari = None
    geri, kalan, kullanilan = [], [], set()
    for b in bloklar:
        kayit = hafiza.bul(b, kullanilan)
        if kayit is None:
            kalan.append(b)
            continue
        if ada_nolari is None:  # bütün adalardaki dolu AdaNo'lar (bir kez okunur)
            ada_nolari = set()
            for k in katmanlar:
                i = next((j for j in range(k.fields().count())
                          if k.fields().at(j).name().lower().replace("_", "") == "adano"), -1)
                if i < 0:
                    continue
                # setFlags bayrakların hepsini değiştirir: önce verilirse sütun alt kümesi korunur (sonra verilince
                # bütün sütunlar, Kontrol sanal alanı dahil, her adada okunuyordu).
                istek = QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry).setSubsetOfAttributes([i])
                ada_nolari |= {str(f.attribute(i)) for f in _alt(k).getFeatures(istek)
                               if f.attribute(i) is not None and not (hasattr(f.attribute(i), "isNull")
                                                                      and f.attribute(i).isNull())
                               and str(f.attribute(i)) not in ("", "NULL")}
        hedef = anahtarlar.get(kayit["katman"])
        if hedef is None:
            hedef = ada_hedefi() if ada_hedefi is not None else katmanlar[0]
        f = nitelikleri_yaz(hedef, kayit["nitelik"], _yazilabilir(hedef, b), ada_nolari)
        no = next((v for a, v in kayit["nitelik"].items() if a.lower().replace("_", "") == "adano"), None)
        if no is not None and str(no) not in ada_nolari:
            ada_nolari.add(str(no))
        kullanilan.add(kayit["sira"])
        geri.append((hedef, f))
    return geri, kalan


KAVSAK_ALANI = "KavsakTuru"


def _sinirda_kes(diger, ada_kenari, sinir, pencere=None) -> int:
    """Yol platformu ve ada kenarları plan onama sınırında kesilir (dışarıda kalan kısım silinir).
    Dönüş: değişen nesne sayısı."""
    sayi = 0
    kutu = pencere.boundingBox() if pencere is not None else None
    for katman, cizgi in ((diger, False), (ada_kenari, True)):
        if katman is None:
            continue
        alt = _alt(katman)
        nesneler = _features_near(katman, kutu, []) if kutu is not None else list(katman.getFeatures(
            QgsFeatureRequest().setNoAttributes()))
        for f in nesneler:
            g = f.geometry()
            if g is None or g.isEmpty() or sinir.contains(g):
                continue
            if not g.intersects(sinir):
                alt.deleteFeature(f.id())
                sayi += 1
                continue
            ic = hassas_kesisim(g, sinir)
            parca = _line_parts(ic) if cizgi else ([_polygonal(ic)] if _polygonal(ic) is not None else [])
            if not parca:
                alt.deleteFeature(f.id())
            else:
                yeni = QgsGeometry.unaryUnion(parca) if cizgi else parca[0]
                alt.changeGeometry(f.id(), _single_like(alt, QgsGeometry(yeni.mergeLines()) if cizgi else yeni))
            sayi += 1
    return sayi


def _kavsak_adalarini_oy(adalar, diger, pencere=None) -> int:
    """Kavşak adaları (KavsakTuru dolu pasif yeşil alanlar: dönel kavşak orta adası, yönlendirme
    adası) yol platformundan oyulur. Yeniden kurulan platform onları yeniden kaplar; oyulunca
    ada platformdaki bir delik, yani kendi bloğu olur. Dönüş: oyulan ada sayısı."""
    oyuklar = []
    for katman in _ada_katmanlari(adalar):
        if katman.fields().indexOf(KAVSAK_ALANI) < 0:
            continue
        istek = QgsFeatureRequest().setFilterExpression(f"\"{KAVSAK_ALANI}\" IS NOT NULL").setSubsetOfAttributes([])
        if pencere is not None:
            istek.setFilterRect(pencere.boundingBox())
        oyuklar += [f.geometry() for f in katman.getFeatures(istek)
                    if f.hasGeometry() and (pencere is None or f.geometry().intersects(pencere))]
    alt = _alt(diger)
    for ada in oyuklar:
        for f in _features_near(diger, ada.boundingBox(), []):
            g = f.geometry()
            if not g.intersects(ada) or hassas_kesisim(g, ada).area() < 0.01:
                continue
            kalan = _polygonal(hassas_fark(g, ada))
            if kalan is None:
                alt.deleteFeature(f.id())
            else:
                alt.changeGeometry(f.id(), _single_like(alt, kalan))
    return len(oyuklar)


def _parcalara_yaz(katman, fid, parcalar, sayac=None) -> int:
    """Adanın yeni şekli birden çok parçaysa en büyüğü adanın kendisinde kalır, her diğer parça
    aynı niteliklerle ayrı ada olur (QGIS'in nesne bölmesi gibi; tek satırda çok parçalı
    poligon kalmaz). Dönüş: eklenen ada sayısı."""
    parcalar = sorted((QgsGeometry(p) for p in parcalar), key=lambda p: -p.area())
    alt = _alt(katman)
    alt.changeGeometry(fid, _yazilabilir(katman, parcalar[0]))
    if len(parcalar) == 1:
        return 0
    from qgis.core import QgsVectorLayerUtils

    from .nip_checks import _is_expression_origin
    alanlar = alt.fields()
    okunan = [i for i in range(alanlar.count()) if not _is_expression_origin(alanlar.fieldOrigin(i))]
    kaynak = next(alt.getFeatures(QgsFeatureRequest(fid).setSubsetOfAttributes(okunan)))
    # Ada numarası en büyük parçada kalır; yeni parçalar bir sonraki numaralandırmada numara alır.
    degerler = {i: kaynak.attribute(i) for i in range(alanlar.count())
                if not _is_expression_origin(alanlar.fieldOrigin(i)) and alanlar.at(i).name() not in ("fid", "AdaNo")}
    nesneler = [QgsVectorLayerUtils.createFeature(alt, _yazilabilir(katman, p), degerler) for p in parcalar[1:]]
    if alt.isEditable():
        for f in nesneler:
            alt.addFeature(f)
    else:  # resmî şemanın bellekteki ara katmanı
        alt.dataProvider().addFeatures(nesneler)
    if sayac is not None:
        sayac["bolunen_ada"] = sayac.get("bolunen_ada", 0) + len(nesneler)
    return len(nesneler)


def _yazilabilir(katman, geometri):
    """Katmanın geometri tipine uygun: çok parçalı tipe çevrilir; tek parçalı tablo (resmî
    şemanın kimi XSD tipleri) tek parçalı geometri alır, birden çok parça varsa en büyüğü."""
    geometri = QgsGeometry(geometri)
    tip = _alt(katman).wkbType()
    # Z/M'li kaynak (ör. 3B dışa aktarılmış CAD poligonu) Z/M'siz tabloya yazılamaz: sağlayıcı nesneyi reddeder.
    if geometri.constGet() is not None:
        if geometri.constGet().is3D() and not QgsWkbTypes.hasZ(tip):
            geometri.get().dropZValue()
        if geometri.constGet().isMeasure() and not QgsWkbTypes.hasM(tip):
            geometri.get().dropMValue()
    if QgsWkbTypes.isMultiType(tip):
        geometri.convertToMultiType()
    elif geometri.isMultipart():
        parcalar = geometri.asGeometryCollection()
        geometri = QgsGeometry(max(parcalar, key=lambda p: p.area())) if parcalar else geometri
    return geometri


def _akslar(yolorta, kaldirim, refuj, kose, sayac, ag=None):
    """Yolorta aksları fid sırasıyla: [(fid, tek parça geometri, profil)]. ``ag``: işlemin Yolorta okuması
    (YolAgiAnligi); verilmezse katman şimdi okunur."""
    return (ag if ag is not None else YolAgiAnligi(yolorta)).akslar(kaldirim, refuj, kose, sayac)


class YolAgiAnligi:
    """Bir işlemin tek Yolorta okuması: akslar enkesit alanlarıyla bir kez okunur.

    Yol ağını güncellemek (canlı izleyici, Yol Çiz, kavşak çözümü) Yolorta'yı her adımda baştan sona okuyordu:
    çözümlerin düğümleri, yerel ya da tam kurma, düğümlerde bölme. Hepsi bu okumadan türetilir; kavşak
    çözümlerine giden AksDizini'nin uzamsal dizini ve düğümleri de bir kez kurulur. Yolorta'yı değiştirmeyen
    bir işlem boyunca geçerlidir (yeniden kurma yalnız platformu, ada kenarlarını ve adaları yazar);
    aksları bölen dugumlerde_bol işlemin son adımıdır.
    """

    def __init__(self, yolorta):
        alanlar = yolorta.fields()
        adlar = [a for a in ENKESIT_ALANLARI if alanlar.indexOf(a) >= 0]
        istek = QgsFeatureRequest().setSubsetOfAttributes(adlar, alanlar)
        self.nesneler = [f for f in yolorta.getFeatures(istek) if f.hasGeometry()]  # katmanın okuma sırasıyla
        self._akslar = {}
        self._dizinler = {}

    def akslar(self, kaldirim, refuj, kose, sayac) -> list:
        """_akslar ile aynı liste; profili okunamayan aksın hatası her çağrıda sayac["hata"]'ya eklenir."""
        anahtar = (kaldirim, refuj, kose)
        if anahtar not in self._akslar:
            out, hatalar = [], []
            for f in sorted(self.nesneler, key=lambda f: f.id()):
                try:
                    profil = profil_alanlardan(f, kaldirim, refuj, kose)
                except ValueError as exc:
                    hatalar.append(f"Yolorta {f.id()}: {exc}")
                    continue
                geom = f.geometry()
                if geom.isMultipart() and len(geom.asGeometryCollection()) == 1:
                    geom = QgsGeometry(geom.asGeometryCollection()[0])
                out.append((f.id(), geom, profil))
            self._akslar[anahtar] = (out, hatalar)
        out, hatalar = self._akslar[anahtar]
        sayac["hata"].extend(hatalar)
        return [(fid, QgsGeometry(g), p) for fid, g, p in out]

    def dizin(self, kaldirim, refuj, kose):
        """Kavşak çözümlerinin aks listesi [(geometri, profil)] (kavsak_cozumu.AksDizini). Aynı aksları veren
        profil varsayılanları (çözümlerde köşe 8 m, kurmada 3 m) uzamsal dizini ve düğümleri paylaşır."""
        from .kavsak_cozumu import AksDizini
        anahtar = (kaldirim, refuj, kose)
        if anahtar not in self._dizinler:
            akslar = self.akslar(kaldirim, refuj, kose, {"hata": []})
            fidler = tuple(f for f, _g, _p in akslar)
            ortak = next((d for f, d in self._dizinler.values() if f == fidler), None)
            self._dizinler[anahtar] = (fidler, AksDizini([(g, p) for _f, g, p in akslar], ortak=ortak))
        return self._dizinler[anahtar][1]

    def geometriler(self) -> dict:
        """dugumlerde_bol'un aksları: fid -> geometri, okuma sırasıyla (en az iki noktalı)."""
        return {f.id(): QgsGeometry(f.geometry()) for f in self.nesneler if len(_noktalari(f.geometry())) >= 2}


def _yollari_kur(akslar, diger, ada_kenari, sayac, birlestir: bool = True, seritle: bool = True,
                 cikmazlar=None) -> None:
    """Aksları sırayla ekler; kavşak birleştirmesi sonda bir kez yapılır (birlestir=False:
    hiç yapılmaz, yerel kurmada parçalar gerçek katmana aktarıldıktan sonra birleşir).
    Düğümden düğüme parçalar önce düz devam ettikleri yerde tek aksa birleşir (seritle=False:
    akslar zaten birleştirilmiş, yerel kurmada kırpılmış)."""
    _ERTELENEN[0] = []
    seritler = seritlere_birlestir(akslar) if seritle else akslar
    _AKS_KAYNAGI[0] = [(geom, profil) for _f, geom, profil in seritler]
    _AKS_IZLERI[0] = {}
    _BOS_UCLAR[0] = cikmazlar if cikmazlar is not None else bos_uclar([g for _f, g, _p in seritler])
    try:
        for i, (fid, geom, profil) in enumerate(seritler):
            _ilerle(0.08 + 0.62 * i / max(1, len(seritler)), f"Yollar kuruluyor ({i + 1}/{len(seritler)})")
            try:
                s_ = yol_ekle(geom, profil, None, diger, ada_kenari, yolorta_yaz=False, komut=False)
                sayac["yol"] += 1
                sayac["kavsak"] += s_.get("kavsak", 0)
                _koruma_topla(sayac, s_)
            except (ValueError, YolYazmaHatasi) as exc:
                sayac["hata"].append(f"Yolorta {fid}: {exc}")
        bolgeler = _ERTELENEN[0]
    finally:
        _ERTELENEN[0] = None
        _AKS_KAYNAGI[0] = None
        _AKS_IZLERI[0] = None
        _BOS_UCLAR[0] = None
    if birlestir:
        _ilerle(0.7, "Kavşaklar birleştiriliyor")
        _ertelenenleri_birlestir(diger, bolgeler)


class _Duzenleme:
    """Yol ağı yazımı: katmanlar düzenlemede değilse açılır ve sonunda kaydedilir;
    düzenlemedeyse her katmanda tek geri alma adımı olarak kalır. Hata olursa geri alınır."""

    def __init__(self, katmanlar, ad):
        self.katmanlar = []
        for k in katmanlar:
            if k is not None and all(_alt(k) is not x for x in self.katmanlar):
                self.katmanlar.append(_alt(k))
        self.ad = ad

    def __enter__(self):
        self.etiket = geri_alma_etiketi()
        self.etiket.__enter__()
        try:
            return self._baslat()
        except Exception:
            self.etiket.__exit__(None, None, None)
            raise

    def _baslat(self):
        self.acilan = []
        for katman in self.katmanlar:
            if not katman.isEditable():
                if not katman.startEditing():
                    raise YolYazmaHatasi(f"{katman.name()} düzenlemeye açılamadı.")
                self.acilan.append(katman)
        for katman in self.katmanlar:
            komut_ac(katman, self.ad)
        self.toplu = toplu_duzenleme(self.katmanlar)
        self.toplu.__enter__()
        self.toplu_acik = True
        return self

    def __exit__(self, tur, *_):
        try:
            return self._bitir(tur)
        finally:
            self.etiket.__exit__(None, None, None)

    def _bitir(self, tur):
        if tur is None:
            self.toplu_acik = False
            self.toplu.__exit__(None, None, None)  # son düzenleme tarihleri kayıttan önce yazılır
            for katman in self.katmanlar:
                katman.endEditCommand()
            for katman in self.acilan:
                _kaydedildi(katman)
                if not katman.commitChanges():
                    hata = YolYazmaHatasi(f"{katman.name()} kaydedilemedi: " + "; ".join(katman.commitErrors()))
                    self._geri_al()
                    raise hata
            for katman in self.katmanlar:
                katman.triggerRepaint()
            return False
        self._geri_al()
        return False

    def _geri_al(self):
        if self.toplu_acik:
            self.toplu_acik = False
            self.toplu.__exit__(None, None, None)
        for katman in self.katmanlar:
            if katman.isEditable():
                katman.destroyEditCommand()
        for katman in self.acilan:
            if katman.isEditable():
                katman.rollBack()


def yol_agini_yeniden_kur(yolorta, diger, ada_kenari, adalar=None, ada_suzgeci=None, sinir=None,
                          kaldirim: float = 0.0, refuj: float = 0.0, kose: float = VARSAYILAN_KOSE_YARICAPI,
                          ada_hedefi=None,
                          sinirda_kes: bool = False, cozumler=None, ag=None) -> dict:
    """Yol ağını Yolorta akslarından ve enkesit alanlarından baştan kurar.

    Yol aksları planın iskeletidir: bir aksın düğümü taşınınca, düğüm eklenince ya da
    enkesiti değişince platform (DigerYolNesneleri) ve ada kenarları silinip bütün
    akslardan kavşaklarıyla birlikte yeniden üretilir.

    ``adalar``: arazi kullanım (ada) poligonlarının katmanı ya da katmanları (resmî şemada
    fonksiyon tabloları ve "İmar Adaları" ara katmanı); ``ada_suzgeci`` hangi nesnelerin
    ada sayıldığını söyleyen ifade (birleşik şemada mozaik türler ve fonksiyonsuz adalar);
    ``ada_hedefi`` yeni blokların yazılacağı katmanı veren işlev.
    Önceki ağın bir bloğuyla örtüşen ada (IoU > 0,9) yeni bloğun şeklini alır, nitelikleri
    korunur. Yolun böldüğü yeni bloklar fonksiyonsuz ada olarak eklenir. Bir bloğa denk
    gelmeyen elle çizilmiş kullanım poligonlarının yalnız yeni yol platformuna taşan kısmı kesilir.

    Katmanlar düzenlemede değilse açılır ve sonunda kaydedilir; düzenlemedeyse her katmanda
    tek geri alma adımı olarak kalır. ``ag``: işlemin Yolorta okuması (YolAgiAnligi). Dönüş: sayılar.
    """
    sayac = {"yol": 0, "kavsak": 0, "guncellenen_ada": 0, "yeni_ada": 0, "kesilen": 0, "hata": [], "yerel": False}
    _ilerle(0.0, "Adalar okunuyor")
    bagli, kesilecek, _kutu = _adalari_bagla(adalar, ada_suzgeci, ada_kenari, diger, sinir)
    hafiza = _plan_hafizasi(adalar, ada_kenari)
    duzenlenecek = _duzenlenecek_ada_katmanlari(adalar, bagli, kesilecek, hafiza)
    with _Duzenleme((yolorta, diger, ada_kenari, *duzenlenecek), "Yol ağını yeniden kur"):
        # 1. Türetilmiş katmanlar boşaltılır, akslardan baştan kurulur.
        for katman in (diger, ada_kenari):
            # Bayraklar önce: setFlags sonra verilince alt küme düşer, her nesne Kontrol'üyle okunurdu.
            idler = [f.id() for f in katman.getFeatures(QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry)
                                                        .setNoAttributes())]
            _alt(katman).deleteFeatures(idler)
        ag = ag if ag is not None else YolAgiAnligi(yolorta)
        akslar = _akslar(yolorta, kaldirim, refuj, kose, sayac, ag)
        _yollari_kur(akslar, diger, ada_kenari, sayac)
        # Platformu kurulamayan aks sessiz kalmaz: kurulduktan sonra her aksın örtüldüğü denetlenir.
        for fid, eksik in platformsuz_akslar(akslar, diger):
            sayac["hata"].append(f"Yolorta {fid}: platform aksın {eksik:.0f} m'sini örtmüyor.")
        uyari = koruma_uyarisi(sayac)
        if uyari:
            sayac["hata"].append(uyari)
        if sinirda_kes and sinir is not None:
            _sinirda_kes(diger, ada_kenari, sinir)
        # Kavşak çözümleri (ör. sağ giriş - sağ çıkış) düğümlerine yeniden uygulanır; çözümü
        # olmayan düğümde refüj açıklığı tam genişlikte ve burunlu olur.
        from .kavsak_cozumu import uygula
        _ilerle(0.82, "Kavşak çözümleri uygulanıyor")
        s_ = uygula(diger, cozumler, ag.dizin(kaldirim, refuj, kose), ada_kenari=ada_kenari)
        sayac["kavsak_cozumu"] = s_["uygulanan"]
        sayac["hata"] += s_["uyari"]
        # 2. Kavşak adaları (pasif yeşil) platformdan yeniden oyulur; adalar yeni bloklara uyar.
        if adalar is not None:
            _ilerle(0.9, "Adalar yeni bloklara uyduruluyor")
            _kavsak_adalarini_oy(adalar, diger)
            _adalari_uydur(adalar, bagli, kesilecek, ada_kenari, diger, sinir, sayac, ada_hedefi=ada_hedefi,
                           ada_suzgeci=ada_suzgeci, hafiza=hafiza)
    return sayac


# ---------------------------------------------------------------------------
# Yerel yeniden kurma: yalnız değişen aksın çevresi
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Yeni aksın uçlarını var olan akslara bağlama (MPYY Yol Çiz)
# ---------------------------------------------------------------------------
def uclari_bagla(aks: QgsGeometry, akslar, birlesme: float = 0.5, uzatma: float = 2.0):
    """Yeni aksın iki ucunu var olan akslara bağlar; T ve L kavşakta uç tam aksın üzerine oturur.

    Her uç için sırayla: bir aks ucuna ``birlesme`` (m) içindeyse o uca taşınır; bir aksa
    ``birlesme`` içindeyse aksın en yakın noktasına taşınır; son parçanın uzantısı ``uzatma``
    içinde bir aksı kesiyorsa uç kesişime uzatılır. Zaten aksın üzerindeki uç değişmez.
    Kapalı (döngü) aks değişmez. ``akslar``: var olan aksların geometrileri (aynı KRS, metre).

    Dönüş: (yeni aks, ["başta: aksa birleştirildi", ...]).
    """
    noktalar = [QgsPointXY(p) for p in (aks.asPolyline() if not aks.isMultipart() else aks.asMultiPolyline()[0])]
    if len(noktalar) < 2 or _kapali(aks):
        return aks, []
    akslar = [g for g in akslar if g is not None and not g.isEmpty()]
    uc_noktalari = []
    for g in akslar:
        for parca in (g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]):
            if len(parca) > 1:
                uc_noktalari += [QgsPointXY(parca[0]), QgsPointXY(parca[-1])]
    notlar = []
    for bas in (True, False):
        uc, onceki = (noktalar[0], noktalar[1]) if bas else (noktalar[-1], noktalar[-2])
        ad = "başta" if bas else "sonda"
        nokta = QgsGeometry.fromPointXY(uc)
        yakin = [g for g in akslar if g.distance(nokta) <= max(birlesme, uzatma)]
        if not yakin or min(g.distance(nokta) for g in yakin) < 1e-6:
            continue
        yeni = None
        komsu = min(uc_noktalari, key=lambda p: p.distance(uc), default=None)
        if komsu is not None and 0 < komsu.distance(uc) <= birlesme:
            yeni, notlar_ek = komsu, f"{ad}: aks ucuna birleştirildi"
        else:
            g = min(yakin, key=lambda g: g.distance(nokta))
            if g.distance(nokta) <= birlesme:
                yeni, notlar_ek = QgsPointXY(g.nearestPoint(nokta).asPoint()), f"{ad}: aksa birleştirildi"
            else:
                dx, dy = uc.x() - onceki.x(), uc.y() - onceki.y()
                boy = (dx * dx + dy * dy) ** 0.5
                if boy > 0:
                    isin = QgsGeometry.fromPolylineXY(
                        [uc, QgsPointXY(uc.x() + dx / boy * uzatma, uc.y() + dy / boy * uzatma)])
                    kesisimler = []
                    for h in yakin:
                        k = isin.intersection(h)
                        kesisimler += [QgsPointXY(v) for v in k.vertices()] if not k.isEmpty() else []
                    kesisimler = [p for p in kesisimler if p.distance(uc) > 1e-6]
                    if kesisimler:
                        yeni = min(kesisimler, key=lambda p: p.distance(uc))
                        notlar_ek = f"{ad}: aksa {yeni.distance(uc):.2f} m uzatıldı"
        if yeni is None or yeni.distance(onceki) < 1e-3:
            continue
        noktalar[0 if bas else -1] = yeni
        notlar.append(notlar_ek)
    if not notlar:
        return aks, []
    return QgsGeometry.fromPolylineXY(noktalar), notlar


# ---------------------------------------------------------------------------
# Kavisli aks: üç noktalı yay ve köşeleri yuvarlatılmış kırık çizgi (MPYY Yol Çiz kipleri)
# ---------------------------------------------------------------------------
def yay_noktalari(bas: QgsPointXY, ara: QgsPointXY, son: QgsPointXY, adim: float = 2.0) -> list:
    """Baştan aradaki noktadan geçip sona giden çember yayı; yay boyunca en çok ``adim`` metrede bir nokta.
    Üç nokta doğrusal ya da çakışıksa düz çizgi [baş, son]."""
    ax, ay, bx, by, cx, cy = bas.x(), bas.y(), ara.x(), ara.y(), son.x(), son.y()
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9 or bas.distance(son) < 1e-6:
        return [QgsPointXY(bas), QgsPointXY(son)]
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    t0, t1, t2 = (math.atan2(y - uy, x - ux) for x, y in ((ax, ay), (bx, by), (cx, cy)))

    def ileri(t):  # t0'dan saat yönünün tersine açı farkı
        return (t - t0) % (2.0 * math.pi)
    sapma = ileri(t2)
    if ileri(t1) > sapma:  # ara nokta öbür yönde: saat yönünde git
        sapma -= 2.0 * math.pi
    adet = max(2, int(math.ceil(abs(sapma) * r / max(adim, 0.1))))
    out = [QgsPointXY(ux + r * math.cos(t0 + sapma * i / adet), uy + r * math.sin(t0 + sapma * i / adet))
           for i in range(adet + 1)]
    out[0], out[-1] = QgsPointXY(bas), QgsPointXY(son)
    return out


def koseleri_yuvarla(noktalar: list, yaricap: float, adim: float = 2.0) -> list:
    """Kırık çizginin her iç köşesini ``yaricap`` yarıçaplı teğet yayla yuvarlar. Komşu parçalar kısaysa yarıçap
    o köşede küçülür (teğet noktası parçanın yarısını geçmez). Düz köşeye dokunulmaz."""
    if yaricap <= 0 or len(noktalar) < 3:
        return [QgsPointXY(n) for n in noktalar]
    out = [QgsPointXY(noktalar[0])]
    for i in range(1, len(noktalar) - 1):
        a, b, c = noktalar[i - 1], noktalar[i], noktalar[i + 1]
        u1x, u1y = a.x() - b.x(), a.y() - b.y()
        u2x, u2y = c.x() - b.x(), c.y() - b.y()
        l1, l2 = math.hypot(u1x, u1y), math.hypot(u2x, u2y)
        if l1 < 1e-6 or l2 < 1e-6:
            continue
        u1x, u1y, u2x, u2y = u1x / l1, u1y / l1, u2x / l2, u2y / l2
        aci = math.acos(max(-1.0, min(1.0, u1x * u2x + u1y * u2y)))  # köşenin iç açısı
        if aci > math.pi - 1e-3 or aci < 1e-6:  # düz devam; ya da aynı doğrultuda geri dönüş (yuvarlanamaz)
            out.append(QgsPointXY(b))
            continue
        tan_yarim = math.tan(aci / 2.0)
        t = yaricap / tan_yarim  # köşeden teğet noktasına
        t = min(t, 0.5 * l1 if i > 1 else l1, 0.5 * l2 if i < len(noktalar) - 2 else l2)
        p1 = QgsPointXY(b.x() + u1x * t, b.y() + u1y * t)
        p2 = QgsPointXY(b.x() + u2x * t, b.y() + u2y * t)
        orta_yon = (u1x + u2x, u1y + u2y)
        boy = math.hypot(*orta_yon)
        r = t * tan_yarim
        merkez_uzak = math.hypot(t, r)
        merkez = QgsPointXY(b.x() + orta_yon[0] / boy * merkez_uzak, b.y() + orta_yon[1] / boy * merkez_uzak)
        # Yayın ortası: merkezden köşeye doğru r uzakta.
        mx, my = b.x() - merkez.x(), b.y() - merkez.y()
        mb = math.hypot(mx, my)
        ara = QgsPointXY(merkez.x() + mx / mb * r, merkez.y() + my / mb * r)
        out += yay_noktalari(p1, ara, p2, adim)
    out.append(QgsPointXY(noktalar[-1]))
    # Ardışık çakışan noktalar atılır.
    temiz = [out[0]]
    for n in out[1:]:
        if n.distance(temiz[-1]) > 1e-6:
            temiz.append(n)
    return temiz


# ---------------------------------------------------------------------------
# Kavşağı ya da aksın bir noktasını tutup taşıma (Kavşak / Aks Taşı aracı)
# ---------------------------------------------------------------------------
def tasima_hedefleri(akslar: dict, nokta: QgsPointXY, tol: float):
    """Tıklanan yere göre taşınacak aks düğümleri.

    ``akslar``: fid -> aks geometrisi (katman KRS'si). Tıklanan yerin ``tol`` (m) içinde iki
    ya da daha çok aksın kesiştiği ya da buluştuğu bir nokta varsa kavşaktır: oradan geçen
    bütün akslar o noktada birlikte taşınır. Yoksa en yakın aksın tıklanan yere en yakın
    noktası tutulur (tol'ün üçte biri içinde bir düğüm varsa o düğüm). Akslarda o noktada
    düğüm yoksa eklenir.

    Dönüş: (tutulan nokta ya da None, "kavsak" | "aks" | None,
            [(fid, düğüm eklenmiş geometri, düğüm sırası)])
    """
    tik = QgsGeometry.fromPointXY(nokta)
    yakin = {fid: g for fid, g in akslar.items() if g is not None and not g.isEmpty() and g.distance(tik) <= tol}
    if not yakin:
        return None, None, []
    adaylar = []
    idler = sorted(yakin)
    for i, a in enumerate(idler):
        for b in idler[i + 1:]:
            ortak = yakin[a].intersection(yakin[b])
            if ortak.isEmpty() or ortak.type() != QgsWkbTypes.GeometryType.PointGeometry:
                continue
            adaylar += [QgsPointXY(v) for v in ortak.vertices()]
    adaylar = [p for p in adaylar if p.distance(nokta) <= tol]
    if adaylar:
        tutamak, tur = min(adaylar, key=lambda p: p.distance(nokta)), "kavsak"
    else:
        fid = min(yakin, key=lambda f: yakin[f].distance(tik))
        g = yakin[fid]
        tutamak = QgsPointXY(g.nearestPoint(tik).asPoint())
        dugum, _no, _o, _s, kare = g.closestVertex(nokta)
        if kare ** 0.5 <= tol / 3.0:
            tutamak = QgsPointXY(dugum)
        tur = "aks"
        yakin = {fid: g}
    hedefler = []
    for fid, g in yakin.items():
        if g.distance(QgsGeometry.fromPointXY(tutamak)) > 1e-3:
            continue
        g = QgsGeometry(g)
        dugum, no, _o, _s, kare = g.closestVertex(tutamak)
        if kare ** 0.5 > 1e-3:
            _uzaklik, _p, sonraki, _sol = g.closestSegmentWithContext(tutamak)
            g.insertVertex(tutamak.x(), tutamak.y(), sonraki)
            no = sonraki
        hedefler.append((fid, g, no))
    return tutamak, tur, hedefler


def hedefleri_tasi(hedefler, yeni: QgsPointXY) -> dict:
    """Hedeflerdeki düğümleri yeni noktaya taşır: fid -> yeni geometri."""
    out = {}
    for fid, g, no in hedefler:
        g = QgsGeometry(g)
        g.moveVertex(yeni.x(), yeni.y(), no)
        out[fid] = g
    return out


def yari_genislik(profil: YolProfili) -> float:
    """Aksın iki yanındaki platform genişliğinin büyüğü (m)."""
    if profil.tek_yon:
        ic = profil.tasit_genisligi / 2.0
    else:
        ic = profil.refuj / 2.0 + profil.serit_sayisi * profil.serit_genisligi
    cep = cekic_olculeri(profil)[0] if profil.donus_cebi > 0 and profil.donus_cebi_tipi == CEKIC else profil.donus_cebi
    return max(ic, cep) + max(profil.sol_kaldirim, profil.sag_kaldirim)


def _etki_yaricapi(profil: YolProfili) -> float:
    """Kavşak bölgesinin kavşak kutusu dışındaki yarıçapı (kavsak_yuvarla ile aynı) ve
    kapanışın okuduğu pay (2 rc)."""
    k = max(profil.sol_kaldirim, profil.sag_kaldirim)
    rc = profil.kose_yaricapi + k
    return KOSE_BOLGESI * rc + k + 3.0 + 2.0 * rc + 1.0


def _yerel_pencere(akslar, degisen):
    """Yeniden kurulacak pencere: değişen aksların (eski ve yeni hali) platformu ve
    başka akslarla kesiştikleri her yerde kavşak bölgesi.

    ``degisen``: [(fid ya da zincirin üye fid'leri, geometri, yarı genişlik, etki yarıçapı)].
    Aksların izi (tamponu) yalnız değişen aksın izine kutusu değebilenler için, bir kez hesaplanır."""
    from qgis.core import QgsSpatialIndex
    akslar = list(akslar)
    dizin = QgsSpatialIndex()
    for i, (_fid, geom, p) in enumerate(akslar):
        if not geom.isEmpty():
            kutu = geom.boundingBox()
            kutu.grow(yari_genislik(p) + 1.0 + 0.01)  # tamponun kutusu bunun içinde kalır
            dizine_ekle(dizin, i, kutu)
    izler = {}  # sıra -> (iz, etki yarıçapı)
    parcalar = []
    for fid, geom, yari, etki in degisen:
        kendisi = set(fid) if isinstance(fid, (set, frozenset, tuple)) else {fid}  # zincir: bütün üyeleri
        iz = geom.buffer(yari + 1.0, 8)
        parcalar.append(iz)
        kutu = iz.boundingBox()
        for i in sorted(dizin.intersects(kutu)):  # akslar sırasıyla
            diger_fid, diger_geom, p = akslar[i]
            if diger_fid in kendisi:
                continue
            if i not in izler:
                izler[i] = (diger_geom.buffer(yari_genislik(p) + 1.0, 8), _etki_yaricapi(p))
            diger_iz, diger_etki = izler[i]
            if not kutu.intersects(diger_iz.boundingBox()):
                continue
            ortak = hassas_kesisim(iz, diger_iz)
            for parca in ortak.asGeometryCollection():
                if parca.type() != QgsWkbTypes.GeometryType.PolygonGeometry or parca.area() < 0.5:
                    continue
                b = parca.boundingBox()
                yaricap = (b.width() ** 2 + b.height() ** 2) ** 0.5 / 2.0 + max(etki, diger_etki)
                parcalar.append(parca.centroid().buffer(yaricap, 32))
    return QgsGeometry.unaryUnion(parcalar) if parcalar else None


def _bolgelerle_genislet(pencere, ak, cozumler):
    """Pencereye değen kavşak çözümü bölgeleri ve varsayılan kavşağın bölgeleri (refüjlü kolu olan düğümler)
    pencereye katılır; genişleyen pencere başka bir bölgeye değebilir (en çok beş tur).

    Bölgelerin sırası: çözümler, sonra düğüm sırasıyla varsayılan kavşaklar. Varsayılan kavşak bölgesi
    yalnız pencereye en_buyuk_etki + 2 m'den yakın düğümlerde hesaplanır: daha uzaktaki düğümün dairesi
    pencereye değemez (bütün düğümlerde hesaplamakla aynı sonuç). ``ak``: kavsak_cozumu.AksDizini."""
    from .kavsak_cozumu import cozum_bolgesi, dugumler, en_buyuk_etki, tam_erisim_bolgesi
    cozum_b = [b for b in (cozum_bolgesi(c, ak) for c in cozumler or []) if b is not None]
    noktalar = dugumler(ak)
    pay = en_buyuk_etki(ak) + 2.0
    tam_b = {}  # düğüm sırası -> bölge ya da None
    alinan = set()
    for _tur in range(5):  # zincir: genişleyen pencere başka bir çözümün bölgesine değebilir
        kutu = pencere.boundingBox()
        kutu.grow(pay)
        for j, n in enumerate(noktalar):
            if j not in tam_b and kutu.contains(n):
                tam_b[j] = tam_erisim_bolgesi(n, ak)
        adaylar = [((0, i), b) for i, b in enumerate(cozum_b)]
        adaylar += [((1, j), tam_b[j]) for j in sorted(tam_b) if tam_b[j] is not None]
        ek = [(k, b) for k, b in adaylar if k not in alinan and b.intersects(pencere)]
        if not ek:
            break
        alinan.update(k for k, _b in ek)
        pencere = _polygonal(QgsGeometry.unaryUnion([pencere] + [b for _k, b in ek])) or pencere
    return pencere


def _eski_hal(v, kaldirim: float = 0.0, refuj: float = 0.0, kose: float = VARSAYILAN_KOSE_YARICAPI) -> tuple:
    """Yerel kurmanın ``eski[fid]`` değeri -> (eski geometri, eski yarı genişlik, eski profil ya da None).

    Değer (geometri, yarı genişlik) ya da (geometri, yarı genişlik, aksın düzenlemeden önceki nesnesi) olabilir;
    canlı izleyici nesneyi de verir. Profil o nesnenin enkesit alanlarından kurmanın varsayılanlarıyla okunur;
    okunamazsa None (eski enkesit bilinmiyor)."""
    profil = None
    if len(v) > 2 and v[2] is not None:
        with contextlib.suppress(ValueError):
            profil = profil_alanlardan(v[2], kaldirim, refuj, kose)
    return v[0], v[1], profil


def _uyeligi_degisen_zincirler(akslar, eski: dict, kose: float, yeni_z=None, kaldirim: float = 0.0,
                               refuj: float = 0.0) -> list:
    """Düzenlemenin zincir üyeliğini değiştirdiği zincirler (eski ve yeni halleri):
    [(üye fid'leri, geometri, yarı genişlik, etki yarıçapı)].

    Düz devam eşleşmesi (seritlere_birlestir) bir düğümdeki uçlara bakar; düzenleme değişen
    aksın düğümlerinde eşleşmeyi değiştirip pencere dışına uzanan bir zincirin üyeliğini,
    dolayısıyla platformunu değiştirebilir. Eski ağ değişen aksların eski geometrisi ve eski
    enkesitiyle kurulur (``eski`` aksın eski nesnesini de veriyorsa, bkz. _eski_hal). Eski enkesiti
    bilinmeyen aksın (silinen ya da enkesiti değişen) düğümünden geçen bütün yeni zincirler de değişmiş
    sayılır. ``yeni_z``: zincir_uyeleri(akslar), çağıran hesapladıysa (yerel kurma aynı zincirleri kurmada da
    kullanır)."""
    simdi = {fid: (g, p) for fid, g, p in akslar}
    eski_ag, belirsiz = [], []
    for fid, g, p in akslar:
        if fid not in eski:
            eski_ag.append((fid, g, p))
            continue
        eski_geom, eski_yari, eski_p = _eski_hal(eski[fid], kaldirim, refuj, kose)
        if eski_p is not None:  # eski enkesit biliniyor: eski ağ kesin, belirsiz düğüm yok
            if eski_geom is not None and not eski_geom.isEmpty():
                eski_ag.append((fid, eski_geom, eski_p))
            continue
        enkesit_degisti = abs(eski_yari - yari_genislik(p)) > 1e-6
        if eski_geom is not None and not eski_geom.isEmpty():
            eski_ag.append((fid, eski_geom, p))
            if enkesit_degisti:
                belirsiz.append(eski_geom)
        if enkesit_degisti:
            belirsiz.append(g)
    for fid, v in eski.items():
        eski_geom, _y, eski_p = _eski_hal(v, kaldirim, refuj, kose)
        if fid not in simdi and eski_geom is not None and not eski_geom.isEmpty():
            if eski_p is not None:
                eski_ag.append((fid, eski_geom, eski_p))
                continue
            eski_ag.append((fid, eski_geom, YolProfili(kose_yaricapi=kose)))
            belirsiz.append(eski_geom)
    eski_z = zincir_uyeleri(eski_ag)
    yeni_z = zincir_uyeleri(akslar) if yeni_z is None else yeni_z
    eski_k = {frozenset(u) for *_x, u in eski_z}
    yeni_k = {frozenset(u) for *_x, u in yeni_z}
    dugumler = []
    for g in belirsiz:
        noktalar = _noktalari(g)
        dugumler += [QgsGeometry.fromPointXY(n).buffer(10 * _DUGUM_TOL, 4) for n in noktalar[:1] + noktalar[-1:]]
    out = []
    for _fid, g, p, uyeler in yeni_z:
        if frozenset(uyeler) not in eski_k or any(g.intersects(d) for d in dugumler):
            out.append((frozenset(uyeler), g, yari_genislik(p), _etki_yaricapi(p)))
    for _fid, g, p, uyeler in eski_z:
        if frozenset(uyeler) not in yeni_k:
            out.append((frozenset(uyeler), g, yari_genislik(p), _etki_yaricapi(p)))
    return out


def _pencere_kurulumu(seritler, kirpma, cikmazlar, diger, ada_kenari, sayac, kenarsiz: bool = False):
    """Kırpma bölgesine değen zincirler kırpılıp bellek katmanlarında tam kurmanın sırasıyla kurulur.

    ``kenarsiz``: ada kenarları kurulmaz (geçici kenar katmanı None). Platform ada kenarını hiç okumaz
    (kenarlar yalnız yazılır), bu yüzden platform aynı çıkar; eşitlik denetiminin kurması yalnız platforma bakar."""
    kirpik = _kirpilmis(seritler, kirpma)
    gecici_d, gecici_k = _gecici_katmanlar(diger, None if kenarsiz else ada_kenari)
    _yollari_kur(kirpik, gecici_d, gecici_k, sayac, birlestir=False, seritle=False, cikmazlar=cikmazlar)
    return gecici_d, gecici_k, kirpik


def _kirpilmis(seritler, kirpma) -> list:
    """Kırpma bölgesine değen zincirlerin içerideki parçaları (1 m'den kısalar atılır), zincir sırasıyla."""
    kirpik = []
    for fid, geom, p in seritler:
        if not geom.boundingBox().intersects(kirpma.boundingBox()) or not geom.intersects(kirpma):
            continue
        for parca in _line_parts(hassas_kesisim(geom, kirpma)):
            if parca.length() > 1.0:
                kirpik.append((fid, parca, p))
    return kirpik


# Yerel kurmanın kabulü: pencerenin içi daha geniş kırpmayla kurulanla bu kadar (m², tür başına toplam) örtüşmeli.
YEREL_DENETIM_TOL = 0.05


def _pencere_turleri(katman, pencere) -> dict:
    """Bellek platformunun pencere içindeki tür başına birleşimi. Yalnız kutusu pencereninkine değen parçalar
    okunur (öbürlerinin pencerede payı yoktur)."""
    out = {}
    for f in katman.getFeatures(QgsFeatureRequest().setFilterRect(pencere.boundingBox())):
        ic = _polygonal(hassas_kesisim(f.geometry(), pencere))
        if ic is not None:
            out.setdefault(f[NESNE_TIP_ALANI], []).append(ic)
    return {t: QgsGeometry.unaryUnion(v) for t, v in out.items()}


def _tek_turlu(turler: dict) -> dict:
    """Tür başına geometrilerde türlerin çakıştığı yer tek türe iner: yol içi önce (taşıt yolu, refüj, kaldırım),
    sonra öbür türler adlarına göre. Dönüşte her nokta en çok bir türdedir."""
    sira = [t for t in _TUR_ONCELIGI if t in turler] + sorted((t for t in turler if t not in _TUR_ONCELIGI), key=str)
    out, dolu = {}, None
    for t in sira:
        g = turler[t]
        kalan = _polygonal(hassas_fark(g, dolu)) if dolu is not None else _polygonal(g)
        if kalan is not None:
            out[t] = kalan
        dolu = QgsGeometry(g) if dolu is None else QgsGeometry.unaryUnion([dolu, g])
    return out


def _turler_farki(ta: dict, tb: dict) -> float:
    toplam = 0.0
    for t in set(ta) | set(tb):
        ga, gb = ta.get(t), tb.get(t)
        if ga is None or gb is None:
            toplam += (ga or gb).area()
        else:
            toplam += ga.symDifference(gb).area()
    return toplam


def _pencere_farki(a, b, pencere, tek_tur: bool = False) -> float:
    """İki bellek platformunun pencere içindeki tür başına simetrik fark alanlarının toplamı (m²).

    ``tek_tur``: iki yanda da türlerin çakıştığı yer önce tek türe iner (_tek_turlu). Tür kayması düzeltmesinden
    sonraki denetim böyle bakar: düzeltme çakışma bırakmaz, geniş kurmanın kendi çakışması fark sayılmaz."""
    ta, tb = _pencere_turleri(a, pencere), _pencere_turleri(b, pencere)
    if tek_tur:
        ta, tb = _tek_turlu(ta), _tek_turlu(tb)
    return _turler_farki(ta, tb)


_GECICI = "pln3113/gecici_kurma"  # pencere kurmasının bellek katmanı (varsayılanı, kısıtı, projesi yok)


# Denetimde tür kayması: iki kurmanın platformu türsüz aynıysa, türü ayrılan her parça en çok TUR_KAYMASI_PARCA m²,
# parçalar birlikte en çok TUR_KAYMASI_TOPLAM m² ve en çok TUR_KAYMASI_SAYI taneyse parçalar geniş kurmanın türlerini
# alır; düzeltilen kurma geniş kurmayla yeniden karşılaştırılır, fark YEREL_DENETIM_TOL içindeyse kabul edilir.
TUR_KAYMASI_PARCA = 1.0
TUR_KAYMASI_TOPLAM = 2.0
TUR_KAYMASI_SAYI = 10
_TUR_ONCELIGI = (TASIT_YOLU, REFUJ, KALDIRIM)  # geniş kurmada bir yer birden çok türdeyse yol içi önce


def _tur_kaymasi(a, b, pencere) -> list | None:
    """Pencerenin kurması (a) ile geniş kurma (b) pencerede yalnız türde mi ayrılıyor?

    Türsüz platformları aynıysa (simetrik fark <= YEREL_DENETIM_TOL) ve tür başına farkların birleşimindeki parçalar
    sınırlar içindeyse (her biri <= TUR_KAYMASI_PARCA m², toplam <= TUR_KAYMASI_TOPLAM m², en çok TUR_KAYMASI_SAYI
    parça) [(parça, {tür: geniş kurmanın parçadaki o türü})] döner, değilse None. Parçanın her yeri geniş kurmadaki
    türünü alır (üç türe bölünmüş ya da yarı yarıya iki türlü parça da); geniş kurmada türler çakışmışsa yol içi
    önce gelir: taşıt yolu, refüj, kaldırım.

    Görülen durum (300 ha, düğüm taşıma): bir zincir pencerede 504 m, geniş kurmada 731 m kırpılır; geniş
    kurmada 256 m ötedeki bir kavşağın bordür dolgusu zincirin taşıt yoluna katılınca bütün poligonun 1 cm'lik
    kapanışı (_catlaksiz) pencerenin içindeki bir köşede 1 cm x 10 m'lik kaldırım boşluğunu taşıt yoluna katar.
    Pencerenin kurması o kavşağı kurmaz; iki kurma 0,10 m²'lik parçanın türünde ayrılır."""
    ta, tb = _pencere_turleri(a, pencere), _pencere_turleri(b, pencere)
    if not ta or not tb:
        return None
    tum_a, tum_b = QgsGeometry.unaryUnion(list(ta.values())), QgsGeometry.unaryUnion(list(tb.values()))
    if tum_a.symDifference(tum_b).area() > YEREL_DENETIM_TOL:
        return None
    farklar = []
    for t in set(ta) | set(tb):
        ga, gb = ta.get(t), tb.get(t)
        d = ga.symDifference(gb) if ga is not None and gb is not None else (ga or gb)
        if d is not None and not d.isEmpty():
            farklar.append(d)
    bolge = _polygonal(QgsGeometry.unaryUnion(farklar)) if farklar else None
    if bolge is None:
        return None
    parcalar = [QgsGeometry(p) for p in bolge.asGeometryCollection()]
    if (len(parcalar) > TUR_KAYMASI_SAYI or any(p.area() > TUR_KAYMASI_PARCA for p in parcalar)
            or sum(p.area() for p in parcalar) > TUR_KAYMASI_TOPLAM):
        return None
    tek = _tek_turlu(tb)
    out = []
    for parca in parcalar:
        turler = {}
        for t, g in tek.items():
            ic = _polygonal(hassas_kesisim(g, parca))
            if ic is not None:
                turler[t] = ic
        out.append((parca, turler))
    return out


def _tur_kaymasini_duzelt(katman, parcalar) -> None:
    """Pencerenin bellek platformunda tür kayan parçalara geniş kurmanın türlerini verir: parçanın geniş kurmanın
    örttüğü yeri pencerenin nesnelerinden çıkarılır, geniş kurmadaki türleriyle eklenir. Geniş kurmanın örtmediği
    yer pencerenin türünde kalır; iki kurmanın da örttüğü alan silinmez, türler çakışmaz."""
    katman.startEditing()
    for _parca, turler in parcalar:
        if not turler:
            continue
        ortu = QgsGeometry.unaryUnion(list(turler.values()))
        for f in _features_near(katman, ortu.boundingBox(), [NESNE_TIP_ALANI]):
            if not f.geometry().intersects(ortu):
                continue
            kalan = _polygonal(hassas_fark(f.geometry(), ortu))
            if kalan is None:
                katman.deleteFeature(f.id())
            else:
                katman.changeGeometry(f.id(), _single_like(katman, kalan))
        for tur, g in turler.items():
            katman.addFeature(_new_feature(katman, g, {NESNE_TIP_ALANI: tur}))
    katman.commitChanges()


def _tur_kaymasini_bildir(fark: float, parcalar, sonra: float) -> str:
    from qgis.core import Qgis, QgsMessageLog
    alanlar = sorted((round(p.area(), 3) for p, _t in parcalar), reverse=True)
    sonuc = ("pencere yerel kuruldu" if sonra <= YEREL_DENETIM_TOL
             else f"fark {YEREL_DENETIM_TOL} m²'den büyük kaldı, bütün ağ kuruldu")
    metin = (f"Yerel kurma denetimi {fark:.3f} m² fark buldu; fark tür kayması ({len(parcalar)} parça, toplam "
             f"{sum(alanlar):.3f} m², en büyüğü {alanlar[0] if alanlar else 0} m²). Kayan parçalar geniş kurmanın "
             f"türlerini aldı; düzeltmeden sonra fark {sonra:.3f} m²: {sonuc}.")
    QgsMessageLog.logMessage(metin, "PLN3113 NİP", Qgis.MessageLevel.Info)
    return metin


def _gecici_katman(tur, crs, alanlar: str, ad: str):
    from qgis.core import QgsVectorLayer
    k = QgsVectorLayer(f"{QgsWkbTypes.displayString(tur)}?{alanlar}", ad, "memory")
    k.setCrs(crs)
    k.setCustomProperty(_GECICI, True)
    return k


def _gecici_platform(tur, crs):
    return _gecici_katman(tur, crs, f"field={NESNE_TIP_ALANI}:string(20)", "gecici_platform")


def _gecici_katmanlar(diger, ada_kenari):
    """Pencerenin bağımsız kurulduğu bellek katmanları (gerçek katmanlarla aynı geometri tipi); ada_kenari
    None ise kenar katmanı da None."""
    alt_d = _alt(diger)
    d = _gecici_platform(alt_d.wkbType(), alt_d.crs())
    if ada_kenari is None:
        return d, None
    alt_k = _alt(ada_kenari)
    k = _gecici_katman(alt_k.wkbType(), alt_k.crs(), "field=AdaKenariCizgiTip:string(20)&field=CizgiKalinligi:double",
                       "gecici_kenar")
    return d, k


def _kenar_dikislerini_kapat(ada_kenari, pencere, tol: float = 0.05) -> None:
    """Pencere sınırında kesilip içte yeniden kurulan ada kenarlarını uçlarından birleştirir;
    uçları buluşan çizgi halkaya kapanır."""
    sinir = QgsGeometry(pencere.constGet().boundary()).buffer(0.05, 2)
    cizgiler = {f.id(): f.geometry() for f in _features_near(ada_kenari, sinir.boundingBox(), [])
                if f.geometry().intersects(sinir)}

    def uclar(g):
        if g.isMultipart():
            parca = g.asMultiPolyline()
            if len(parca) != 1:
                return []
            noktalar = parca[0]
        else:
            noktalar = g.asPolyline()
        return [noktalar[0], noktalar[-1]] if len(noktalar) > 1 else []

    uc = {fid: uclar(g) for fid, g in cizgiler.items()}
    degisti = True
    while degisti:
        degisti = False
        for a in list(cizgiler):
            if a not in cizgiler:
                continue
            for b in list(cizgiler):
                if b == a or b not in cizgiler:
                    continue
                if not any(p.distance(q) <= tol for p in uc[a] for q in uc[b]):
                    continue
                birlesik = _join_lines([cizgiler[a], cizgiler[b]], tol=tol)
                if birlesik is None:
                    continue
                ada_kenari.changeGeometry(a, _single_like(ada_kenari, birlesik))
                ada_kenari.deleteFeature(b)
                cizgiler[a], uc[a] = birlesik, uclar(birlesik)
                del cizgiler[b], uc[b]
                degisti = True
    for fid, g in cizgiler.items():
        noktalar = g.asPolyline() if not g.isMultipart() else []
        if len(noktalar) > 3 and 0 < noktalar[0].distance(noktalar[-1]) <= tol:
            ada_kenari.changeGeometry(fid, _single_like(ada_kenari, QgsGeometry.fromPolylineXY(noktalar + [noktalar[0]])))


def yol_agini_yerel_kur(yolorta, diger, ada_kenari, eski: dict, adalar=None, ada_suzgeci=None, sinir=None,
                        kaldirim: float = 0.0, refuj: float = 0.0, kose: float = VARSAYILAN_KOSE_YARICAPI,
                        tam_oran: float = 0.5, ada_hedefi=None, sinirda_kes: bool = False, cozumler=None,
                        denetle: bool = True, ag=None) -> dict:
    """Yalnız değişen aksların çevresini yeniden kurar; sonuç tam kurmayla aynıdır.

    ``eski``: değişen aksların fid'i -> (eski geometri ya da None, eski yarı genişlik).
    Silinen aks yalnız eski haliyle, yeni çizilen (QGIS çizim araçlarıyla eklenen) yalnız yeni
    haliyle girer.

    Pencere, değişen aksların eski ve yeni platformu ile başka akslarla kesiştikleri her
    yerdeki kavşak bölgesidir. Pencereye değen akslar pencerenin bir kavşak bölgesi
    ötesine kadar kırpılıp bellek katmanlarında tam kurmanın sırasıyla kurulur; gerçek
    katmanlarda pencerenin içi bununla değiştirilir, sınırdaki parçalar ve ada kenarları
    yeniden birleştirilir. Kavşak motoru bir kavşağın çevresinden öteye dokunmadığı için
    pencerenin içi tam kurmayla aynı çıkar. Pencere ağın büyük kısmını kaplarsa (``tam_oran``)
    tam kurma yapılır.

    Düzenleme düz devam eşleşmesini değiştirirse üyeliği değişen zincirler bütünüyle pencereye
    girer. ``denetle`` açıkken pencere iki kat payla kırpılarak yeniden kurulur; içi
    YEREL_DENETIM_TOL'dan fazla farklıysa yerel sonuç bırakılır, bütün ağ kurulur.

    ``ag``: işlemin Yolorta okuması (YolAgiAnligi); verilmezse burada okunur. Ağın tamamına bakan
    adımlar (zincirler, düğümler, çıkmaz uçlar) bir kez, uzamsal dizinle; kavşak çözümü ve
    varsayılan kavşak bölgeleri yalnız pencereye yetişebilen düğümlerde hesaplanır.
    """
    sayac = {"yol": 0, "kavsak": 0, "guncellenen_ada": 0, "yeni_ada": 0, "kesilen": 0, "hata": [], "yerel": True}
    ag = ag if ag is not None else YolAgiAnligi(yolorta)
    akslar = _akslar(yolorta, kaldirim, refuj, kose, sayac, ag)
    simdi = {fid: (geom, p) for fid, geom, p in akslar}
    if any(v[0] is None and fid not in simdi for fid, v in eski.items()):
        # Yeni çizilen aks kurulmadan kaydedildi (fid değişti): yeri bilinmiyor, bütün ağ kurulur.
        return yol_agini_yeniden_kur(yolorta, diger, ada_kenari, adalar, ada_suzgeci, sinir, kaldirim, refuj, kose,
                                     ada_hedefi, sinirda_kes, cozumler, ag=ag)
    degisen = []
    for fid, v in eski.items():
        eski_geom, eski_yari, eski_p = _eski_hal(v, kaldirim, refuj, kose)
        yeni = simdi.get(fid)
        etki = _etki_yaricapi(yeni[1]) if yeni else _etki_yaricapi(YolProfili(kose_yaricapi=kose))
        # Eski hal eski enkesitin erişimiyle (biliniyorsa): köşe yarıçapı ya da kaldırım küçülünce eski köşe
        # dolguları yeni enkesitin kavşak bölgesinden taşabilir.
        eski_etki = max(etki, _etki_yaricapi(eski_p)) if eski_p is not None else etki
        if eski_geom is not None and not eski_geom.isEmpty():
            degisen.append((fid, eski_geom, max(eski_yari, yari_genislik(yeni[1]) if yeni else 0.0), eski_etki))
        if yeni is not None:
            degisen.append((fid, yeni[0], max(eski_yari, yari_genislik(yeni[1])), etki))
    # Düzenleme düz devam eşleşmesini değiştirdiyse üyeliği değişen zincirler bütünüyle pencereye girer.
    # Ağın zincirleri bir kez kurulur: üyelik karşılaştırması ve pencerenin kurulması aynı zincirleri kullanır.
    yeni_z = zincir_uyeleri(akslar)
    degisen += _uyeligi_degisen_zincirler(akslar, eski, kose, yeni_z=yeni_z, kaldirim=kaldirim, refuj=refuj)
    pencere = _yerel_pencere(akslar, degisen)
    if pencere is None:
        return sayac
    # Pencereye değen kavşak çözümlerinin yeniden yazdığı bölgeler (dönel kavşak, katlı kesişme) ve adaları
    # da pencereye girer: bölge pencereden taşarsa dışında kalan kavşak adaları oyulmaz, adalar uymazdı.
    # Varsayılan kavşağın refüj açıklığı ve burunları da: sınır burnu ortadan kesince yarısı taşıt yolu kalıyordu.
    pencere = _bolgelerle_genislet(pencere, ag.dizin(kaldirim, refuj, kose), cozumler)
    ag_kutusu = None
    for _fid, geom, p in akslar:
        b = geom.boundingBox()
        b.grow(yari_genislik(p))
        if ag_kutusu is None:
            ag_kutusu = b
        else:
            ag_kutusu.combineExtentWith(b)
    if ag_kutusu is None or pencere.area() > tam_oran * ag_kutusu.area():
        return yol_agini_yeniden_kur(yolorta, diger, ada_kenari, adalar, ada_suzgeci, sinir, kaldirim, refuj, kose,
                                     ada_hedefi, sinirda_kes, cozumler, ag=ag)

    # 1. Pencereye değen akslar, pencerenin bir kavşak bölgesi ötesine kadar kırpılıp ayrı kurulur.
    pay = max(_etki_yaricapi(p) for _f, _g, p in akslar)
    kirpma = pencere.buffer(pay, 16)
    # Parçalar tam kurmadaki gibi önce yollara birleşir, sonra kırpılır: kurma sırası ve
    # düğümlerdeki eşleşme tam kurmayla aynı kalır.
    seritler = [(fid, geom, profil) for fid, geom, profil, _u in yeni_z]
    cikmazlar = bos_uclar([g for _f, g, _p in seritler])  # kırpma sınırındaki kesik uç çıkmaz değildir
    gecici_d, gecici_k, kirpik = _pencere_kurulumu(seritler, kirpma, cikmazlar, diger, ada_kenari, sayac)
    if denetle:
        # Eşitlik denetimi: pencere iki kat payla kırpılarak bir kez daha kurulur. İçi aynı değilse
        # kırpma sonucu etkilemiştir (kesik uç, eşleşme, kurma sırası): bütün ağ kurulur. Denetim yalnız platforma
        # bakar; platform ada kenarını okumadığı için bu kurmada ada kenarları üretilmez (aynı platform, daha az iş).
        sayac_d = {"yol": 0, "kavsak": 0, "hata": []}
        genis_d, _genis_k, _k = _pencere_kurulumu(seritler, pencere.buffer(2.0 * pay, 16), cikmazlar, diger,
                                                  ada_kenari, sayac_d, kenarsiz=True)
        fark = _pencere_farki(gecici_d, genis_d, pencere)
        # Fark yalnız birkaç küçük parçanın türündeyse (iki kurma türsüz aynı) parçalar geniş kurmanın türlerini
        # alır ve düzeltilen kurma yeniden denetlenir; bütün ağın kurulması (büyük planda dakikalar) gerekmez.
        kayma = _tur_kaymasi(gecici_d, genis_d, pencere) if fark > YEREL_DENETIM_TOL else None
        if kayma:
            _tur_kaymasini_duzelt(gecici_d, kayma)
            sonra = _pencere_farki(gecici_d, genis_d, pencere, tek_tur=True)
            _tur_kaymasini_bildir(fark, kayma, sonra)
            fark = sonra
        if fark > YEREL_DENETIM_TOL:
            sonuc = yol_agini_yeniden_kur(yolorta, diger, ada_kenari, adalar, ada_suzgeci, sinir, kaldirim, refuj,
                                          kose, ada_hedefi, sinirda_kes, cozumler, ag=ag)
            sonuc["yerel_denetim_farki"] = round(fark, 3)
            return sonuc
        if kayma:
            sayac["tur_kaymasi"] = len(kayma)
            sayac["tur_kaymasi_alani"] = round(sum(p.area() for p, _t in kayma), 3)
        sayac["yerel_denetim_farki"] = round(fark, 3)
    icteki = [(f, hassas_kesisim(g, pencere), p) for f, g, p in akslar
              if g.boundingBox().intersects(pencere.boundingBox()) and g.intersects(pencere)]
    for fid, eksik in platformsuz_akslar(icteki, gecici_d):
        sayac["hata"].append(f"Yolorta {fid}: platform aksın {eksik:.0f} m'sini örtmüyor.")
    uyari = koruma_uyarisi(sayac)
    if uyari:
        sayac["hata"].append(uyari)

    _ilerle(0.72, "Pencere yazılıyor")
    bagli, kesilecek, kutu = _adalari_bagla(adalar, ada_suzgeci, ada_kenari, diger, sinir, pencere)
    hafiza = _plan_hafizasi(adalar, ada_kenari)
    duzenlenecek = _duzenlenecek_ada_katmanlari(adalar, bagli, kesilecek, hafiza, pencere)
    with _Duzenleme((yolorta, diger, ada_kenari, *duzenlenecek), "Yol ağını güncelle"):
        # 2. Platform: pencerenin dışı kalır, içi ayrı kurulandan gelir; sınırda birleşir.
        tip_index = diger.fields().indexOf(NESNE_TIP_ALANI)
        for f in _features_near(diger, pencere.boundingBox(), [NESNE_TIP_ALANI]):
            g = f.geometry()
            if not g.intersects(pencere):
                continue
            kalan = _polygonal(hassas_fark(g, pencere))
            if kalan is None:
                _alt(diger).deleteFeature(f.id())
            else:
                _alt(diger).changeGeometry(f.id(), _single_like(diger, kalan))
        for f in gecici_d.getFeatures():
            ic = _polygonal(hassas_kesisim(f.geometry(), pencere))
            if ic is not None and not diger.addFeature(_new_feature(diger, ic, {NESNE_TIP_ALANI: f[NESNE_TIP_ALANI]})):
                raise YolYazmaHatasi(f"{f[NESNE_TIP_ALANI]} eklenemedi.")
        bolge = pencere.buffer(0.1, 8)
        _kavsakta_birlestir(diger, _features_near(diger, bolge.boundingBox(), [NESNE_TIP_ALANI]), tip_index, bolge)

        # 3. Ada kenarları: pencerede kesilir, içi ayrı kurulandan gelir, uçlar birleşir.
        for f in _features_near(ada_kenari, pencere.boundingBox(), []):
            g = f.geometry()
            if not g.intersects(pencere):
                continue
            parcalar = _line_parts(hassas_fark(g, pencere))
            if not parcalar:
                ada_kenari.deleteFeature(f.id())
                continue
            ada_kenari.changeGeometry(f.id(), _single_like(ada_kenari, parcalar[0]))
            tam = _kopya_kaynagi(ada_kenari, f.id()) if len(parcalar) > 1 else None
            for parca in parcalar[1:]:
                ek = QgsFeature(tam)
                ek.setGeometry(_single_like(ada_kenari, parca))
                _clear_fid(ek, ada_kenari)
                ada_kenari.addFeature(ek)
        ozellik = {"AdaKenariCizgiTip": ADA_KENARI_TIPI, "CizgiKalinligi": ADA_KENARI_KALINLIK}
        for f in gecici_k.getFeatures():
            for parca in _line_parts(hassas_kesisim(f.geometry(), pencere)):
                if not ada_kenari.addFeature(_new_feature(ada_kenari, parca, ozellik)):
                    raise YolYazmaHatasi("AdaKenari eklenemedi.")
        _kenar_dikislerini_kapat(ada_kenari, pencere)

        if sinirda_kes and sinir is not None:
            _sinirda_kes(diger, ada_kenari, sinir, pencere)
        from .kavsak_cozumu import uygula
        _ilerle(0.82, "Kavşak çözümleri uygulanıyor")
        s_ = uygula(diger, cozumler, ag.dizin(kaldirim, refuj, kose), pencere, ada_kenari=ada_kenari)
        sayac["kavsak_cozumu"] = s_["uygulanan"]
        sayac["hata"] += s_["uyari"]
        # 4. Kavşak adaları platformdan yeniden oyulur; pencereye değen adalar yeni bloklara uyar.
        if adalar is not None:
            _ilerle(0.9, "Adalar yeni bloklara uyduruluyor")
            _kavsak_adalarini_oy(adalar, diger, pencere)
            _adalari_uydur(adalar, bagli, kesilecek, ada_kenari, diger, sinir, sayac, pencere, kutu, ada_hedefi,
                           ada_suzgeci, hafiza=hafiza)
    sayac["pencere_alani"] = round(pencere.area(), 1)
    return sayac


# ---------------------------------------------------------------------------
# Düğümden düğüme yol parçaları
# ---------------------------------------------------------------------------
# Her kesişim bir düğümdür; Yolorta iki düğüm arasındaki parçalardan oluşur. Platform
# kurulurken parçalar düz devam ettikleri yerde (aynı enkesit, sapma <= _SERIT_ACISI)
# yeniden tek aks olur: parça parça kurulan yolun kavşak motoru bütün aksla aynı çalışır.
SEMBOL_KONUMU = "SembolKonumu"
SEMBOL_DURUMU = "SembolDurumu"
_DUGUM_TOL = 1e-3
_SERIT_ACISI = 60.0


def _bos_mu(v) -> bool:
    return v is None or (hasattr(v, "isNull") and v.isNull()) or str(v) in ("", "NULL")


def _noktalari(geom: QgsGeometry) -> list:
    if geom is None or geom.isEmpty():
        return []
    if geom.isMultipart():
        parcalar = geom.asMultiPolyline()
        return [QgsPointXY(p) for p in parcalar[0]] if len(parcalar) == 1 else []
    return [QgsPointXY(p) for p in geom.asPolyline()]


def _kesim_noktalari(g: QgsGeometry, komsular) -> list:
    """g'nin iç noktalarından komşu akslarla kesiştiği yerler: [(aks boyunca uzaklık, nokta)]."""
    noktalar = _noktalari(g)
    if len(noktalar) < 2:
        return []
    uclar = (noktalar[0], noktalar[-1])
    adaylar = []
    for h in komsular:
        if not g.boundingBox().intersects(h.boundingBox()) or not g.intersects(h):
            continue
        k = g.intersection(h)
        if k.isEmpty():
            continue
        if k.type() == QgsWkbTypes.GeometryType.LineGeometry:  # üst üste binen akslar: yalnız uçlar
            for parca in _line_parts(k):
                pl = _noktalari(parca)
                adaylar += [pl[0], pl[-1]] if pl else []
        else:
            adaylar += [QgsPointXY(v) for v in k.vertices()]
    out = []
    boy = g.length()
    for p in adaylar:
        if min(p.distance(u) for u in uclar) <= _DUGUM_TOL:
            continue
        d = g.lineLocatePoint(QgsGeometry.fromPointXY(p))
        if d <= _DUGUM_TOL or d >= boy - _DUGUM_TOL:
            continue
        if all(abs(d - e) > _DUGUM_TOL for e, _p in out):
            out.append((d, p))
    return sorted(out, key=lambda t: t[0])


def _cizgiyi_bol(noktalar: list, kesimler: list) -> list:
    """Nokta dizisini verilen uzaklıklarda (kesim noktası tam koordinatıyla) parçalara böler."""
    parcalar, simdiki, birikim, k = [], [noktalar[0]], 0.0, 0
    for a, b in zip(noktalar, noktalar[1:]):
        boy = a.distance(b)
        while k < len(kesimler) and kesimler[k][0] <= birikim + boy + 1e-9:
            p = kesimler[k][1]
            simdiki.append(p)
            parcalar.append(simdiki)
            simdiki = [p]
            k += 1
        simdiki.append(b)
        birikim += boy
    parcalar.append(simdiki)
    temiz = []
    for parca in parcalar:
        pl = [parca[0]]
        for p in parca[1:]:
            if p.distance(pl[-1]) > 1e-9:
                pl.append(p)
        if len(pl) >= 2 and QgsGeometry.fromPolylineXY(pl).length() > _DUGUM_TOL:
            temiz.append(pl)
    return temiz


def dugumlerde_bol(yolorta, fidler=None, ag=None) -> dict:
    """Yolorta akslarını her kesişimde böler: her parça iki düğüm arasındadır (node to node).

    Parçaların ilki aksın kendisinde kalır (fid, çizim bilgisi), diğerleri aynı niteliklerle
    eklenir. Genişlik sembolü sembolün düştüğü parçada kalır. ``fidler`` verilirse yalnız o
    akslar ve onlarla kesişen akslar bölünür. Katman düzenlemede değilse açılıp kaydedilir.
    ``ag``: aksları o andan beri değişmemiş işlemin Yolorta okuması (YolAgiAnligi); yeniden okunmaz.
    Dönüş: {"bolunen": aks sayısı, "eklenen": yeni parça sayısı}.
    """
    from qgis.core import QgsSpatialIndex, QgsVectorLayerUtils

    from .nip_checks import _is_expression_origin
    alt = _alt(yolorta)
    if ag is not None:
        akslar = ag.geometriler()
    else:
        istek = QgsFeatureRequest().setSubsetOfAttributes([])
        akslar = {f.id(): QgsGeometry(f.geometry()) for f in yolorta.getFeatures(istek)
                  if f.hasGeometry() and len(_noktalari(f.geometry())) >= 2}
    dizin = QgsSpatialIndex()
    for fid, g in akslar.items():
        dizine_ekle(dizin, fid, g.boundingBox())
    if fidler is None:
        hedefler = set(akslar)
    else:
        hedefler = set()
        for fid in fidler:
            if fid in akslar:
                hedefler.add(fid)
                hedefler.update(o for o in dizin.intersects(akslar[fid].boundingBox()) if o in akslar)
    plan = {}
    for fid in sorted(hedefler):
        g = akslar[fid]
        komsular = [akslar[o] for o in dizin.intersects(g.boundingBox()) if o != fid and o in akslar]
        kesimler = _kesim_noktalari(g, komsular)
        if kesimler:
            parcalar = _cizgiyi_bol(_noktalari(g), kesimler)
            if len(parcalar) > 1:
                plan[fid] = parcalar
    sonuc = {"bolunen": 0, "eklenen": 0}
    if not plan:
        return sonuc
    acildi = not alt.isEditable()
    if acildi and not alt.startEditing():
        raise YolYazmaHatasi(f"{alt.name()} düzenlemeye açılamadı.")
    alanlar = alt.fields()
    kopyalanmaz = {i for i in range(alanlar.count())
                   if _is_expression_origin(alanlar.fieldOrigin(i)) or alanlar.at(i).name() == "fid"}
    ki, di = alanlar.indexOf(SEMBOL_KONUMU), alanlar.indexOf(SEMBOL_DURUMU)
    from .nip_checks import kontrolleri_askiya_al
    askida = kontrolleri_askiya_al()
    askida.__enter__()  # her changeGeometry Kontrol'ü hesaplatmasın
    komut_ac(alt, "Yolları düğümlerde böl")
    try:
        okunan = [i for i in range(alanlar.count()) if not _is_expression_origin(alanlar.fieldOrigin(i))]
        for fid, parcalar in plan.items():
            # Kontrol sanal alanı okunmaz (nesne başına onlarca ms).
            kaynak = next(alt.getFeatures(QgsFeatureRequest(fid).setSubsetOfAttributes(okunan)))
            degerler = {i: kaynak.attribute(i) for i in range(alanlar.count()) if i not in kopyalanmaz}
            # Sembolün aks boyunca yeri: düştüğü parçada kalır, diğer parçalarda boştur.
            sembol = None
            if ki >= 0 and not _bos_mu(kaynak.attribute(ki)):
                sembol = float(kaynak.attribute(ki)) * akslar[fid].length()
            bas = 0.0
            for n, pl in enumerate(parcalar):
                geom = _single_like(alt, QgsGeometry.fromPolylineXY(pl))
                boy = geom.length()
                yerel = {}
                if ki >= 0:
                    icinde = sembol is not None and bas - 1e-9 <= sembol <= bas + boy + 1e-9 and boy > 0
                    yerel[ki] = round((sembol - bas) / boy, 6) if icinde else None
                    if di >= 0 and not icinde and kaynak.attribute(di) == 1:
                        yerel[di] = None  # elle eklenen sembol öteki parçada
                    sembol = None if icinde else sembol
                if n == 0:
                    alt.changeGeometry(fid, geom)
                    for i, v in yerel.items():
                        if _bos_mu(v) != _bos_mu(kaynak.attribute(i)) or (not _bos_mu(v) and v != kaynak.attribute(i)):
                            alt.changeAttributeValue(fid, i, v)
                else:
                    f = QgsVectorLayerUtils.createFeature(alt, geom, {**degerler, **yerel})
                    if alanlar.indexOf("fid") >= 0:
                        f.setAttribute(alanlar.indexOf("fid"), None)
                    if not alt.addFeature(f):
                        raise YolYazmaHatasi("Yolorta parçası eklenemedi.")
                    sonuc["eklenen"] += 1
                bas += boy
            sonuc["bolunen"] += 1
        alt.endEditCommand()
        if acildi:
            _kaydedildi(alt)
        if acildi and not alt.commitChanges():
            raise YolYazmaHatasi(f"{alt.name()} kaydedilemedi: " + "; ".join(alt.commitErrors()))
    except Exception:
        alt.destroyEditCommand()
        if acildi:
            alt.rollBack()
        raise
    finally:
        askida.__exit__(None, None, None)
    return sonuc


def _ters_profil(p: YolProfili) -> YolProfili:
    from dataclasses import replace
    return replace(p, sol_kaldirim=p.sag_kaldirim, sag_kaldirim=p.sol_kaldirim)


def _yon(noktalar, bas: bool):
    """Uçtan aksın içine doğru birim vektör."""
    a = noktalar[0] if bas else noktalar[-1]
    for b in (noktalar[1:] if bas else list(reversed(noktalar[:-1]))):
        dx, dy = b.x() - a.x(), b.y() - a.y()
        boy = (dx * dx + dy * dy) ** 0.5
        if boy > 1e-9:
            return dx / boy, dy / boy
    return 0.0, 0.0


def _dugum_anahtari(p) -> tuple:
    return round(p.x() / _DUGUM_TOL), round(p.y() / _DUGUM_TOL)


def _uc_baglari(parcalar, gecerli, aci):
    """Her düğümde en düz devam eden aynı enkesitli parça uçlarını eşler: {(i, bas): (j, bas)}."""
    import math
    dugumler = {}
    for i in gecerli:
        pl = parcalar[i][1]
        for bas in (True, False):
            dugumler.setdefault(_dugum_anahtari(pl[0] if bas else pl[-1]), []).append((i, bas))
    bag = {}
    for uclar in dugumler.values():
        if len(uclar) < 2:
            continue
        ciftler = []
        for a in range(len(uclar)):
            for b in range(a + 1, len(uclar)):
                (i, bi), (j, bj) = uclar[a], uclar[b]
                if i == j:
                    continue
                vi, vj = _yon(parcalar[i][1], bi), _yon(parcalar[j][1], bj)
                cos = max(-1.0, min(1.0, -(vi[0] * vj[0] + vi[1] * vj[1])))
                sapma = math.degrees(math.acos(cos))
                if sapma > aci:
                    continue
                # i düğüme girer, j düğümden çıkar: enkesitler bu yönde aynı olmalı.
                pi = parcalar[i][2] if not bi else _ters_profil(parcalar[i][2])
                pj = parcalar[j][2] if bj else _ters_profil(parcalar[j][2])
                if pi == pj:
                    ciftler.append((sapma, a, b))
        kullanildi = set()
        for _s, a, b in sorted(ciftler):
            if a in kullanildi or b in kullanildi:
                continue
            kullanildi.update((a, b))
            bag[uclar[a]] = uclar[b]
            bag[uclar[b]] = uclar[a]
    return bag


def _yalniz_noktalarda(a: QgsGeometry, b: QgsGeometry, noktalar) -> bool:
    """a ile b yalnız verilen noktalarda (düğüm toleransıyla) mı buluşuyor? Ortak çizgi parçası olamaz."""
    kutu = a.boundingBox()
    kutu.grow(_DUGUM_TOL)
    if not kutu.intersects(b.boundingBox()) or not a.intersects(b):
        return True
    ortak = a.intersection(b)
    if ortak.isEmpty():
        return True
    if any(p.type() != QgsWkbTypes.GeometryType.PointGeometry for p in ortak.asGeometryCollection()):
        return False
    tol = 10 * _DUGUM_TOL
    return all(any(QgsPointXY(v).distance(n) <= tol for n in noktalar) for v in ortak.vertices())


def _zincire_eklenir(izler, iz: QgsGeometry, pl) -> bool:
    """Parça (yönlü nokta dizisi ``pl``) zincirin ucuna eklenince zincir yalın kalır mı?

    ``izler``: zincirdeki parçalar sırayla [(geometri, nokta dizisi)]. Parça son parçaya yalnız
    ortak düğümde, ilk parçaya (halka kapanıyorsa) yalnız başlangıç düğümünde değebilir;
    öbür parçalara hiç değemez (düğüme geri dönüş ya da kesişme)."""
    eklem, bas_nokta = pl[0], izler[0][1][0]
    kapanir = pl[-1].distance(bas_nokta) <= _DUGUM_TOL
    son = len(izler) - 1
    for k, (onceki, _pl) in enumerate(izler):
        izinli = []
        if k == son:
            izinli.append(eklem)
        if k == 0 and kapanir:
            izinli.append(bas_nokta)
        if not _yalniz_noktalarda(onceki, iz, izinli):
            return False
    return True


def _zincir_geometrisi(parcalar, sira) -> QgsGeometry:
    noktalar = []
    for i, ters in sira:
        pl = parcalar[i][1][::-1] if ters else parcalar[i][1]
        noktalar += pl if not noktalar else pl[1:]
    return QgsGeometry.fromPolylineXY(noktalar)


def seritlere_birlestir(akslar, aci: float = _SERIT_ACISI) -> list:
    """Düğümde düz devam eden aynı enkesitli parçaları tek aksa birleştirir.

    ``akslar``: [(fid, geometri, profil)]. Her düğümde parça uçları en düz devamdan başlayarak
    eşlenir (sapma <= ``aci`` derece, enkesit yönüyle birlikte aynı). Zincir her zaman yalın bir
    çizgidir: kendini kesecek ya da bir düğüme geri dönecek parçada durur, o parça yeni zincir
    başlatır (yalnız başlangıç düğümüne dönen yalın halka kapanabilir). Dönüş aynı biçimde;
    birleşen aksın fid'i en küçük parça fid'idir, sıra fid sırasıdır.
    """
    return [(fid, geom, profil) for fid, geom, profil, _u in zincir_uyeleri(akslar, aci)]


def zincir_uyeleri(akslar, aci: float = _SERIT_ACISI) -> list:
    """seritlere_birlestir ile aynı zincirler, üyeleriyle: [(fid, geometri, profil, üye fid'leri)].
    Üyeler zincir boyunca sıralıdır; yerel kurma düzenlemenin zincir üyeliğini değiştirip
    değiştirmediğine bununla bakar."""
    akslar = list(akslar)
    parcalar = [(fid, _noktalari(g), p) for fid, g, p in akslar]
    gecerli = [i for i, (_f, pl, _p) in enumerate(parcalar)
               if len(pl) >= 2 and pl[0].distance(pl[-1]) > _DUGUM_TOL]
    bag = _uc_baglari(parcalar, gecerli, aci)
    gezildi, zincirler = set(), []

    def zincir(i, giris_bas):
        # Zincir yalnız yalın (kendini kesmeyen) çizgi olarak büyür: sıradaki parça biriken
        # çizgiye yalnız ortak düğümde değebilir (kapanan halkada bir de başlangıç düğümünde).
        # Düz devam kuralı tek başına düğüme geri dönen ya da önceki parçaları kesen zincir
        # kurabiliyordu (Balat: 592 m'lik kendini kesen aks, platformu yarım kaldı).
        sira, simdiki, bas, izler = [], i, giris_bas, []
        while simdiki not in gezildi:
            ters = not bas  # sondan girilen parça ters yönde gezilir
            pl = parcalar[simdiki][1][::-1] if ters else parcalar[simdiki][1]
            iz = QgsGeometry.fromPolylineXY(pl)
            if izler and not _zincire_eklenir(izler, iz, pl):
                break
            gezildi.add(simdiki)
            sira.append((simdiki, ters))
            izler.append((iz, pl))
            sonraki = bag.get((simdiki, not bas))
            if sonraki is None:
                break
            simdiki, bas = sonraki
        return sira

    for i in gecerli:
        if i in gezildi or ((i, True) in bag and (i, False) in bag):
            continue
        zincirler.append(zincir(i, (i, True) not in bag))
    for i in gecerli:  # kalanlar kapalı halka
        if i not in gezildi:
            zincirler.append(zincir(i, True))
    sonuc = []
    for sira in list(zincirler):
        if len(sira) > 1 and not _zincir_geometrisi(parcalar, sira).isSimple():
            # Son güvence: yalın olmayan zincir parçalarına ayrılır, her parça kendi aksıdır.
            zincirler.remove(sira)
            zincirler += [[t] for t in sira]
    for sira in zincirler:
        noktalar = []
        for i, ters in sira:
            pl = parcalar[i][1][::-1] if ters else parcalar[i][1]
            noktalar += pl if not noktalar else pl[1:]
        i0, ters0 = sira[0]
        profil = _ters_profil(parcalar[i0][2]) if ters0 else parcalar[i0][2]
        geom = akslar[i0][1] if len(sira) == 1 and not ters0 else QgsGeometry.fromPolylineXY(noktalar)
        uyeler = tuple(parcalar[i][0] for i, _t in sira)
        sonuc.append((min(uyeler), geom, profil, uyeler))
    gecerli_k = set(gecerli)
    sonuc += [(*akslar[i], (akslar[i][0],)) for i in range(len(akslar)) if i not in gecerli_k]
    return sorted(sonuc, key=lambda t: t[0])


# ---------------------------------------------------------------------------
# Yol genişlik sembolü: genişliğin değiştiği yollara kendiliğinden
# ---------------------------------------------------------------------------
def _genislik(f) -> float | None:
    try:
        return round(float(f["YolGenisligi"]), 2)
    except (KeyError, TypeError, ValueError):
        return None


def sembolleri_ata(yolorta, aci: float = _SERIT_ACISI) -> dict:
    """Yol genişlik sembollerini kendiliğinden yerleştirir.

    Akslar düz devam ettikleri ve genişlikleri aynı kaldığı sürece tek yol sayılır (düğümden
    düğüme parçaların zinciri). Bir yol, uçlarında ya da bir düğümünde genişliği farklı bir
    yola değiyorsa en uzun parçasının ortasına sembol alır; genişliği bir komşusundan farklı
    olmayan aynı genişlikli yollar topluluğunda en uzun yol yine bir sembol alır (genişlik
    planda bir yerde okunur). Elle eklenen (durum 1) ve elle kaldırılan (durum -1) sembollere
    dokunulmaz. Dönüş: {"eklenen", "kaldirilan", "yol"}.
    """
    alt = _alt(yolorta)
    alanlar = alt.fields()
    ki, di = alanlar.indexOf(SEMBOL_KONUMU), alanlar.indexOf(SEMBOL_DURUMU)
    if ki < 0:
        raise ValueError("Yolorta katmanında SembolKonumu alanı yok; veritabanı eski sürümle oluşturulmuş "
                         "olabilir (katmanı yeniden yükleyin).")
    adlar = [a for a in ("YolGenisligi", SEMBOL_KONUMU, SEMBOL_DURUMU) if alanlar.indexOf(a) >= 0]
    nesneler = [f for f in yolorta.getFeatures(QgsFeatureRequest().setSubsetOfAttributes(adlar, alanlar))
                if f.hasGeometry() and len(_noktalari(f.geometry())) >= 2]
    # Zincirleme: yön ve genişlik (enkesit yerine genişlik) aynıysa düz devam eden parçalar tek yol.
    parcalar = [(f.id(), _noktalari(f.geometry()), _genislik(f)) for f in nesneler]
    gecerli = [i for i, (_f, pl, _w) in enumerate(parcalar) if pl[0].distance(pl[-1]) > _DUGUM_TOL]
    bag = _uc_baglari_genislik(parcalar, gecerli, aci)
    yollar, gezildi = [], set()
    for i in gecerli:
        if i in gezildi:
            continue
        # Zincirin bir ucuna git, oradan topla.
        bas, simdiki, gorulen = True, i, {i}
        while (simdiki, bas) in bag:
            j, bj = bag[(simdiki, bas)]
            if j in gorulen:
                break
            gorulen.add(j)
            simdiki, bas = j, not bj
        sira, s, giris = [], simdiki, bas
        while s not in gezildi:
            gezildi.add(s)
            sira.append(s)
            sonraki = bag.get((s, not giris))
            if sonraki is None:
                break
            s, giris = sonraki
        yollar.append(sira)
    # Düğüm -> o düğüme değen yollar
    yol_no = {i: n for n, sira in enumerate(yollar) for i in sira}
    dugum_yollari = {}
    for i in gecerli:
        pl = parcalar[i][1]
        for u in (pl[0], pl[-1]):
            dugum_yollari.setdefault(_dugum_anahtari(u), set()).add(yol_no[i])
    genislik = {n: parcalar[sira[0]][2] for n, sira in enumerate(yollar)}
    farkli = set()
    komsu = {n: set() for n in range(len(yollar))}
    for yollar_d in dugum_yollari.values():
        for a in yollar_d:
            for b in yollar_d:
                if a != b:
                    komsu[a].add(b)
                    if genislik[a] != genislik[b]:
                        farkli.add(a)
    # Aynı genişlikli bağlı topluluklarda sembolsüz kalan varsa en uzun yol.
    secilen = set(farkli)
    gorulen = set()
    for n in range(len(yollar)):
        if n in gorulen:
            continue
        topluluk, yigin = set(), [n]
        while yigin:
            m = yigin.pop()
            if m in topluluk:
                continue
            topluluk.add(m)
            yigin += [k for k in komsu[m] if genislik[k] == genislik[n] and k not in topluluk]
        gorulen |= topluluk
        if not topluluk & secilen:
            secilen.add(max(topluluk, key=lambda m: sum(QgsGeometry.fromPolylineXY(parcalar[i][1]).length()
                                                         for i in yollar[m])))
    # Seçilen yolun en uzun parçasının (iki düğüm arası) ortası: sembol kavşağa düşmez.
    hedef = {}
    for n in secilen:
        i = max(yollar[n], key=lambda i: QgsGeometry.fromPolylineXY(parcalar[i][1]).length())
        hedef[parcalar[i][0]] = 0.5
    sonuc = {"eklenen": 0, "kaldirilan": 0, "yol": len(yollar)}
    acildi = not alt.isEditable()
    if acildi and not alt.startEditing():
        raise YolYazmaHatasi(f"{alt.name()} düzenlemeye açılamadı.")
    eklenti_komutu_ac(alt, "Yol genişlik sembollerini ata")
    try:
        for f in nesneler:
            durum = f.attribute(di) if di >= 0 else None
            if durum in (1, -1):
                continue
            simdi = None if _bos_mu(f.attribute(ki)) else float(f.attribute(ki))
            yeni = hedef.get(f.id())
            if yeni is None and simdi is not None:
                alt.changeAttributeValue(f.id(), ki, None)
                sonuc["kaldirilan"] += 1
            elif yeni is not None and (simdi is None or abs(simdi - yeni) > 1e-4):
                alt.changeAttributeValue(f.id(), ki, yeni)
                sonuc["eklenen"] += 1 if simdi is None else 0
        alt.endEditCommand()
        if acildi and not alt.commitChanges():
            raise YolYazmaHatasi(f"{alt.name()} kaydedilemedi: " + "; ".join(alt.commitErrors()))
    except Exception:
        alt.destroyEditCommand()
        if acildi:
            alt.rollBack()
        raise
    yolorta.triggerRepaint()
    return sonuc


def _uc_baglari_genislik(parcalar, gecerli, aci):
    """_uc_baglari'nın genişlik karşılaştıran sürümü (enkesit yönü önemsiz)."""
    import math
    dugumler = {}
    for i in gecerli:
        pl = parcalar[i][1]
        for bas in (True, False):
            dugumler.setdefault(_dugum_anahtari(pl[0] if bas else pl[-1]), []).append((i, bas))
    bag = {}
    for uclar in dugumler.values():
        ciftler = []
        for a in range(len(uclar)):
            for b in range(a + 1, len(uclar)):
                (i, bi), (j, bj) = uclar[a], uclar[b]
                if i == j or not parcalar[i][2] == parcalar[j][2]:
                    continue
                vi, vj = _yon(parcalar[i][1], bi), _yon(parcalar[j][1], bj)
                cos = max(-1.0, min(1.0, -(vi[0] * vj[0] + vi[1] * vj[1])))
                sapma = math.degrees(math.acos(cos))
                if sapma <= aci:
                    ciftler.append((sapma, a, b))
        kullanildi = set()
        for _s, a, b in sorted(ciftler):
            if a in kullanildi or b in kullanildi:
                continue
            kullanildi.update((a, b))
            bag[uclar[a]] = uclar[b]
            bag[uclar[b]] = uclar[a]
    return bag


def sembol_koy(yolorta, nokta: QgsPointXY, tol: float) -> int | None:
    """Tıklanan noktaya en yakın aksa (``tol`` içinde) elle sembol koyar; aksın fid'i ya da None."""
    return _sembol_elle(yolorta, nokta, tol, ekle=True)


def sembol_kaldir(yolorta, nokta: QgsPointXY, tol: float) -> int | None:
    """Tıklanan noktaya en yakın sembolü (ya da aksı) elle kaldırır; aksın fid'i ya da None."""
    return _sembol_elle(yolorta, nokta, tol, ekle=False)


def _sembol_elle(yolorta, nokta, tol, ekle):
    alt = _alt(yolorta)
    ki, di = alt.fields().indexOf(SEMBOL_KONUMU), alt.fields().indexOf(SEMBOL_DURUMU)
    if ki < 0 or di < 0:
        raise ValueError("Yolorta katmanında sembol alanları yok.")
    p = QgsGeometry.fromPointXY(nokta)
    kutu = p.boundingBox()
    kutu.grow(tol)
    adlar = [a for a in (SEMBOL_KONUMU, SEMBOL_DURUMU) if alt.fields().indexOf(a) >= 0]
    adaylar = []
    for f in yolorta.getFeatures(QgsFeatureRequest().setFilterRect(kutu)
                                 .setSubsetOfAttributes(adlar, alt.fields())):
        if not f.hasGeometry():
            continue
        g = f.geometry()
        if ekle:
            mesafe = g.distance(p)
        else:  # kaldırırken sembolün kendisine en yakın aks
            if _bos_mu(f.attribute(ki)):
                continue
            mesafe = g.interpolate(float(f.attribute(ki)) * g.length()).distance(p)
        if mesafe <= tol:
            adaylar.append((mesafe, f))
    if not adaylar:
        return None
    _m, f = min(adaylar, key=lambda t: t[0])
    acildi = not alt.isEditable()
    if acildi:
        alt.startEditing()
    eklenti_komutu_ac(alt, "Yol genişlik sembolü " + ("ekle" if ekle else "kaldır"))
    if ekle:
        g = f.geometry()
        oran = g.lineLocatePoint(p) / g.length() if g.length() > 0 else 0.5
        alt.changeAttributeValue(f.id(), ki, round(oran, 6))
        alt.changeAttributeValue(f.id(), di, 1)
    else:
        alt.changeAttributeValue(f.id(), ki, None)
        alt.changeAttributeValue(f.id(), di, -1)
    alt.endEditCommand()
    if acildi:
        alt.commitChanges()
    yolorta.triggerRepaint()
    return f.id()
