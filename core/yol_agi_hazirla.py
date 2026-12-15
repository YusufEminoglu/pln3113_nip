# -*- coding: utf-8 -*-
"""Plan yol ağını hazırla: Yolorta akslarını onarır, temizler ve ağ analizlerine hazır hale getirir.

Öğrencilerin plan aksları ağ araçlarını çökertiyordu: yay ile yol ya da köşesi yuvarlatılmış yol
eğri (CompoundCurve, CircularString) kalıyor, çok parçalı çizgiler, kendine değen çizgiler, yinelenen
köşeler, sıfır uzunluklu ve kopya akslar, birkaç santim açık kalan uçlar ve düğümlenmemiş kesişmeler
ağı kopuk ya da hatalı kuruyordu. Bu adım bunların hepsini tek yerde giderir ve plan veritabanına
dokunmaz: sonuç bellek katmanıdır.

Adımlar (sırayla)
1. Okuma: yalnız gereken öznitelikler (Kontrol sanal alanı hesaplanmaz). Boş ve çizgi olmayan nesne
   atılır; eğri parçalı çizgi düzleştirilir (en çok 2 cm sapma); Z ve M atılır; çok parçalı çizgi tek
   parçalıya ayrılır; yinelenen köşe temizlenir; kendine değen ya da kendini kesen çizgi o noktadan
   bölünür; sıfır uzunluklu parça atılır.
2. Uç birleştirme (``tolerans_m``, varsayılan 0,5 m): birbirine toleranstan yakın uçlar tek noktada
   birleşir; başka bir aksın içine toleranstan yakın kalan uç o akstaki en yakın noktaya oturtulur.
3. Kopya: iki ucu aynı ve aralarındaki en büyük uzaklık toleransı aşmayan akslardan biri kalır (yol
   sınıfı yüksek, eşitse geniş olan).
4. Düğümleme: akslar kesiştikleri yerde bölünür (``planx_engine.baglanti.node_crossings``). Otoyol
   (erişme kontrollü karayolu) bir yolu ortak köşesiz keserse katlı geçiş sayılır ve orada düğüm
   açılmaz; otoyol bir yola uçtan değiyorsa (kavşak) düğüm kalır. ``otoyol_haric`` açıksa otoyol
   hiç alınmaz (yaya ağı).
5. Parçaların bileşenleri sayılır (``graphs.weak_components``).

Çıktı katmanı tek parçalı LineString'dir; ``kaynak_fid``, ``YolTip``, ``YolGenisligi``, ``mpyy_tur`` ve
``fonksiyon`` (kaynakta varsa) ile ``uzunluk_m`` ve ``bilesen`` sütunlarını taşır. PlanX'in ağ
hazırlama aracının ve eklentinin ağ araçlarının kabul ettiği biçimdedir.
"""
from __future__ import annotations

import math
import time

import numpy as np

KATMAN_ADI = "Hazır yol ağı"
VARSAYILAN_TOLERANS_M = 0.5
#: Bu uzunluğun altındaki (yer metresi) parça sıfır uzunluklu sayılır ve atılır.
EN_KISA_M = 0.01
#: Yinelenen köşe: ardışık iki köşe bundan yakınsa ikincisi atılır (yer metresi).
KOSE_ESIGI_M = 0.001
#: Eğri düzleştirmede yaydan en büyük sapma (yer metresi).
EGRI_SAPMASI_M = 0.02
TASINAN_ALANLAR = ("YolTip", "YolGenisligi", "mpyy_tur", "fonksiyon")
_VARSAYILAN_TIP = "2DereceYol"

#: Rapor sayaçları (bir çalıştırmada olmayanlar 0).
SAYACLAR = ("girdi_nesne", "egri_duzlestirilen", "onarilan_gecersiz", "cokparcadan_ayrilan",
            "atilan_bos_sifir", "ayiklanan_kopya", "birlestirilen_uc", "kesisimde_bolunen",
            "sonuc_parca", "bilesen_sayisi", "kopya_kose", "zm_kaldirilan", "otoyol_ayri_kesisim",
            "otoyol_cikarilan", "cizgi_olmayan", "atilan_bos_geometri", "atilan_sifir_uzunluk",
            "atilan_cokan_kisa")


class YolAgiHatasi(ValueError):
    """Yol ağı hazırlanamıyor (kullanıcıya gösterilecek Türkçe ileti)."""


class YolAgiIptal(Exception):
    """Kullanıcı hazırlığı iptal etti."""


class Parca:
    """Hazırlanmış bir yol parçası: iki boyutlu koordinatlar ve kaynak nesnenin öznitelikleri."""

    __slots__ = ("koord", "fid", "oznitelik", "tip", "otoyol", "oncelik")

    def __init__(self, koord, fid, oznitelik, tip, otoyol, oncelik):
        self.koord = koord
        self.fid = fid
        self.oznitelik = oznitelik
        self.tip = tip
        self.otoyol = otoyol
        self.oncelik = oncelik


def _alt(katman):
    return getattr(katman, "layer", katman)


def varsayilan_yolorta(project=None):
    """Planın Yolorta katmanı: resmî şemada Yolorta tablosu, birleşik şemada TurluKatman."""
    from ..maptools.mpyy_road_tool import MpyyYolCizimAraci
    yollar, _eksik = MpyyYolCizimAraci.katmanlari_bul()
    katman = yollar.get("Yolorta") if yollar else None
    if katman is None:
        raise YolAgiHatasi("Projede Yolorta katmanı yok: önce plan veritabanını yükleyin.")
    return katman


class _Ilerleme:
    def __init__(self, gb):
        self.gb = gb

    def kontrol(self):
        if self.gb is not None and self.gb.isCanceled():
            raise YolAgiIptal("Yol ağı hazırlığı iptal edildi.")

    def yuzde(self, deger: float):
        self.kontrol()
        if self.gb is not None:
            self.gb.setProgress(float(deger))


def _yineleneni_at(koord: np.ndarray, esik: float) -> np.ndarray:
    """Ardışık, ``esik``ten yakın köşelerin ilkini tutar; son köşe korunur."""
    if len(koord) < 2:
        return koord
    d = np.hypot(*np.diff(koord, axis=0).T)
    tut = np.concatenate([[True], d > esik])
    if tut.all():
        return koord
    if not tut[-1]:
        tut[-1] = True  # son köşe kalsın, ondan hemen önceki tutulan gitsin
        onceki = np.flatnonzero(tut[:-1])
        if len(onceki):
            tut[onceki[-1]] = False
    return koord[tut]


def _uzunluk(koord: np.ndarray) -> float:
    if len(koord) < 2:
        return 0.0
    return float(np.hypot(*np.diff(koord, axis=0).T).sum())


def _basit_mi(g) -> bool:
    islev = getattr(g, "isSimple", None)
    return True if islev is None else bool(islev())


def _oku(kaynak, otoyol_haric: bool, olcek: float, rapor: dict, ilerleme: _Ilerleme) -> list:
    """Kaynak nesnelerini tek parçalı, iki boyutlu, temiz ``Parca`` listesine çevirir (adım 1)."""
    from qgis.core import QgsAbstractGeometry, QgsGeometry, QgsPointXY, QgsWkbTypes

    from . import erisim as er
    from .kavsak_cozumu import YOL_SINIFI
    from .plan_araclari import _bos

    alanlar = kaynak.fields()
    tasinan = [a for a in TASINAN_ALANLAR if alanlar.indexOf(a) >= 0]
    toplam = max(1, kaynak.featureCount())
    kose_esigi = KOSE_ESIGI_M * olcek
    en_kisa = EN_KISA_M * olcek
    sapma = EGRI_SAPMASI_M * olcek
    tur = getattr(QgsAbstractGeometry, "SegmentationToleranceType", QgsAbstractGeometry)
    fark_turu = getattr(tur, "MaximumDifference")
    cizgi_turu = QgsWkbTypes.GeometryType.LineGeometry
    genislik_i = tasinan.index("YolGenisligi") if "YolGenisligi" in tasinan else -1
    out = []
    for n, f in enumerate(kaynak.getFeatures(er._istek(kaynak, tasinan))):
        if n % 250 == 0:
            ilerleme.yuzde(30.0 * n / toplam)
        rapor["girdi_nesne"] += 1
        if not f.hasGeometry() or f.geometry().isNull() or f.geometry().isEmpty():
            rapor["atilan_bos_sifir"] += 1
            rapor["atilan_bos_geometri"] += 1
            continue
        tip = er._yol_tipi(f)
        otoyol = tip == er.OTOYOL
        if otoyol and otoyol_haric:
            rapor["otoyol_cikarilan"] += 1
            continue
        g = QgsGeometry(f.geometry())
        if QgsWkbTypes.geometryType(g.wkbType()) != cizgi_turu:
            rapor["cizgi_olmayan"] += 1
            rapor["atilan_bos_sifir"] += 1
            continue
        if QgsWkbTypes.hasZ(g.wkbType()) or QgsWkbTypes.hasM(g.wkbType()):
            rapor["zm_kaldirilan"] += 1
        if g.constGet().hasCurvedSegments():
            g = QgsGeometry(g.constGet().segmentize(sapma, fark_turu))
            rapor["egri_duzlestirilen"] += 1
        gecersiz = not g.isGeosValid()
        parcalar = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
        if len(parcalar) > 1:
            rapor["cokparcadan_ayrilan"] += 1
        oznitelik = tuple(None if _bos(f.attribute(a)) else f.attribute(a) for a in tasinan)
        genislik = oznitelik[genislik_i] if genislik_i >= 0 else None
        try:
            genislik = float(genislik) if genislik is not None else 0.0
        except (TypeError, ValueError):
            genislik = 0.0
        oncelik = (YOL_SINIFI.get(tip, 1), genislik)
        yinelenen = False
        for parca in parcalar:
            koord = np.asarray([(p.x(), p.y()) for p in parca], dtype=np.float64).reshape(-1, 2)
            sonlu = np.isfinite(koord).all(axis=1)
            if not sonlu.all():
                gecersiz = True
                koord = koord[sonlu]
            temiz = _yineleneni_at(koord, kose_esigi)
            yinelenen = yinelenen or len(temiz) != len(koord)
            koord = temiz
            if len(koord) < 2 or _uzunluk(koord) <= en_kisa:
                rapor["atilan_bos_sifir"] += 1
                rapor["atilan_sifir_uzunluk"] += 1
                continue
            bolunecek = [koord]
            cizgi = QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in koord])
            if not _basit_mi(cizgi):
                gecersiz = True
                dugumlu = QgsGeometry.unaryUnion([cizgi])
                bolunecek = []
                for p in (dugumlu.asMultiPolyline() if dugumlu.isMultipart() else [dugumlu.asPolyline()]):
                    k = np.asarray([(q.x(), q.y()) for q in p], dtype=np.float64).reshape(-1, 2)
                    if len(k) >= 2 and _uzunluk(k) > en_kisa:
                        bolunecek.append(k)
            for k in bolunecek:
                out.append(Parca(k, f.id(), oznitelik, tip, otoyol, oncelik))
        if gecersiz:
            rapor["onarilan_gecersiz"] += 1
        if yinelenen:
            rapor["kopya_kose"] += 1
    return out


def _uclari_birlestir(parcalar: list, tol: float, rapor: dict, ilerleme: _Ilerleme) -> None:
    """Toleranstan yakın uçlar tek noktada birleşir (adım 2a; tek bağlantılı öbekleme, öbek merkezi)."""
    if tol <= 0 or not parcalar:
        return
    nokta = []
    for p in parcalar:
        nokta.append(p.koord[0])
        nokta.append(p.koord[-1])
    m = len(nokta)
    ata = list(range(m))

    def kok(x):
        while ata[x] != x:
            ata[x] = ata[ata[x]]
            x = ata[x]
        return x
    izgara = {}
    tol2 = tol * tol
    for i in range(m):
        if i % 2000 == 0:
            ilerleme.kontrol()
        x, y = float(nokta[i][0]), float(nokta[i][1])
        hx, hy = math.floor(x / tol), math.floor(y / tol)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in izgara.get((hx + dx, hy + dy), ()):
                    if (nokta[j][0] - x) ** 2 + (nokta[j][1] - y) ** 2 <= tol2:
                        ata[kok(i)] = kok(j)
        izgara.setdefault((hx, hy), []).append(i)
    obekler = {}
    for i in range(m):
        obekler.setdefault(kok(i), []).append(i)
    for uyeler in obekler.values():
        if len(uyeler) < 2:
            continue
        merkez = np.mean([nokta[i] for i in uyeler], axis=0)
        for i in uyeler:
            if abs(nokta[i][0] - merkez[0]) > 1e-6 or abs(nokta[i][1] - merkez[1]) > 1e-6:
                rapor["birlestirilen_uc"] += 1
            p = parcalar[i // 2]
            p.koord[0 if i % 2 == 0 else -1] = merkez


def _uclari_cizgiye_oturt(parcalar: list, tol: float, rapor: dict, ilerleme: _Ilerleme) -> None:
    """Başka bir aksın içine toleranstan yakın kalan uç o akstaki en yakın noktaya oturur (adım 2b)."""
    from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsRectangle, QgsSpatialIndex
    if tol <= 0 or len(parcalar) < 2:
        return
    geoms = [QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in p.koord]) for p in parcalar]
    dizin = QgsSpatialIndex()
    for i, g in enumerate(geoms):
        f = QgsFeature(i)
        f.setGeometry(g)
        dizin.addFeature(f)
    for i, p in enumerate(parcalar):
        if i % 500 == 0:
            ilerleme.kontrol()
        for son in (0, -1):
            x, y = float(p.koord[son][0]), float(p.koord[son][1])
            nokta = QgsPointXY(x, y)
            en_iyi, en_d, degiyor = None, tol, False
            for j in dizin.intersects(QgsRectangle(x - tol, y - tol, x + tol, y + tol)):
                if j == i:
                    continue
                d2, yakin, _sonraki, _taraf = geoms[j].closestSegmentWithContext(nokta)
                if d2 < 0:
                    continue
                d = math.sqrt(d2)
                if d <= 1e-9:
                    degiyor = True
                    break
                if d <= en_d:
                    en_iyi, en_d = yakin, d
            if not degiyor and en_iyi is not None:
                p.koord[son] = (en_iyi.x(), en_iyi.y())
                rapor["birlestirilen_uc"] += 1


def _kopyalari_ayikla(parcalar: list, tol: float, olcek_sinir: float = 0.0) -> tuple:
    """İki ucu aynı ve en büyük uzaklığı ``tol`` içinde olan akslardan en önemlisi kalır (adım 3).

    Döndürür (kalan parçalar, ayıklanan sayısı). Uç anahtarı tam koordinattır: uçlar birleştirme
    adımında aynı noktaya oturmuş olur."""
    from qgis.core import QgsGeometry, QgsPointXY
    gruplar = {}
    for i, p in enumerate(parcalar):
        a = (float(p.koord[0][0]), float(p.koord[0][1]))
        b = (float(p.koord[-1][0]), float(p.koord[-1][1]))
        gruplar.setdefault((a, b) if a <= b else (b, a), []).append(i)
    atilan = set()
    for uyeler in gruplar.values():
        if len(uyeler) < 2:
            continue
        geoms = {i: QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in parcalar[i].koord])
                 for i in uyeler}
        tutulan = []
        for i in sorted(uyeler, key=lambda k: (parcalar[k].oncelik, -k), reverse=True):
            if any(geoms[i].hausdorffDistance(geoms[j]) <= tol for j in tutulan):
                atilan.add(i)
            else:
                tutulan.append(i)
    return [p for i, p in enumerate(parcalar) if i not in atilan], len(atilan)


def _otoyol_gecisleri(parcalar_k: list, sahip, parca_otoyol: list) -> tuple:
    """Otoyolun bir yolu ortak köşesiz kestiği (katlı geçiş) düğümlerde iki aksın bölünmüş parçalarını
    geri birleştirir. Düğümü yalnız bir otoyol ve bir otoyol olmayan aks keserse (ikisinin de iç
    noktası) birleştirilir; ucu değen kavşaklar ve yol-yol kesişmeleri olduğu gibi kalır.
    Döndürür (koordinatlar, sahip, geçiş sayısı)."""
    sirali = {}
    for i, o in enumerate(sahip):
        sirali.setdefault(int(o), []).append(i)

    def anahtar(p):
        return (round(float(p[-1][0]), 5), round(float(p[-1][1]), 5))
    kesim = {}
    for o, idx in sirali.items():
        for k in range(len(idx) - 1):
            kesim.setdefault(anahtar(parcalar_k[idx[k]]), ([], []))[0 if parca_otoyol[o] else 1].append(o)
    gecis = {a for a, (oto, yol) in kesim.items() if len(set(oto)) == 1 and len(set(yol)) == 1}
    if not gecis:
        return parcalar_k, sahip, 0
    yeni, yeni_sahip = [], []
    for o in sorted(sirali):
        idx = sirali[o]
        gecerli = parcalar_k[idx[0]]
        for k in range(1, len(idx)):
            if anahtar(gecerli) in gecis:
                gecerli = np.vstack([gecerli, parcalar_k[idx[k]][1:]])
            else:
                yeni.append(gecerli)
                yeni_sahip.append(o)
                gecerli = parcalar_k[idx[k]]
        yeni.append(gecerli)
        yeni_sahip.append(o)
    return yeni, np.asarray(yeni_sahip, dtype=np.int64), len(gecis)


def _ozet_metni(rapor: dict) -> str:
    from .arayuz import sayi
    s = [f"Yol ağı hazır: {sayi(rapor['girdi_nesne'])} nesneden {sayi(rapor['sonuc_parca'])} parça, "
         f"{sayi(rapor['bilesen_sayisi'])} bileşen."]
    duzeltme = onarim_ozeti(rapor, kesisim=True)
    if duzeltme:
        s.append("Düzeltilen: " + duzeltme + ".")
    else:
        s.append("Düzeltilecek bir sorun bulunmadı.")
    if rapor.get("bilesen_sayisi", 0) > 1:
        s.append(f"Ağ {sayi(rapor['bilesen_sayisi'])} ayrık parçadan oluşuyor; en büyüğü ağ uzunluğunun "
                 f"%{sayi(rapor.get('ana_bilesen_payi', 0), 1)}'ini taşıyor.")
    return " ".join(s)


def onarim_ozeti(rapor: dict, kesisim: bool = False) -> str:
    """Yapılan düzeltmelerin kısa Türkçe dökümü; düzeltme yoksa boş metin. Kesişimde bölme (T kavşağı
    dahil, planda olağan) yalnız ``kesisim`` açıksa sayılır."""
    from .arayuz import sayi
    ogeler = (("egri_duzlestirilen", "eğri düzleştirildi"), ("onarilan_gecersiz", "geçersiz çizgi onarıldı"),
              ("cokparcadan_ayrilan", "çok parçalı çizgi ayrıldı"), ("kopya_kose", "yinelenen köşeli çizgi temizlendi"),
              ("atilan_bos_sifir", "boş ya da sıfır uzunluklu çizgi atıldı"),
              ("ayiklanan_kopya", "kopya aks ayıklandı"), ("birlestirilen_uc", "uç birleştirildi"),
              ("kesisimde_bolunen", "çizgi kesişimde bölündü"), ("zm_kaldirilan", "Z ya da M değeri atıldı"))
    return ", ".join(f"{sayi(rapor.get(k, 0))} {metin}" for k, metin in ogeler
                     if rapor.get(k, 0) and (kesisim or k != "kesisimde_bolunen"))


def _yol_agi_parcalari(project=None, kaynak=None, tolerans_m: float = VARSAYILAN_TOLERANS_M,
                       otoyol_haric: bool = False, geri_bildirim=None) -> tuple:
    """Hazır parçalar (``Parca`` listesi), rapor ve KRS: katmansız çekirdek."""
    from . import erisim as er
    t0 = time.perf_counter()
    ilerleme = _Ilerleme(geri_bildirim)
    if kaynak is None:
        kaynak = varsayilan_yolorta(project)
    alt = _alt(kaynak)
    crs = alt.crs()
    if not er._metrik_mi(crs):
        raise YolAgiHatasi(
            f"Yol katmanının KRS'si ({crs.authid() or 'tanımsız'}) metre birimli bir projeksiyon değil: "
            "tolerans ve uzunluk metre olarak ölçülemez. Planı metrik KRS'de (ör. TM ya da UTM) çizin.")
    olcek = er._yer_metresi_olcegi(crs, alt.extent(), project)
    tol = max(0.0, float(tolerans_m or 0.0)) * olcek
    rapor = {k: 0 for k in SAYACLAR}
    rapor["tolerans_m"] = float(tolerans_m or 0.0)
    rapor["otoyol_haric"] = bool(otoyol_haric)

    parcalar = _oku(kaynak, otoyol_haric, olcek, rapor, ilerleme)
    ilerleme.yuzde(30)
    _uclari_birlestir(parcalar, tol, rapor, ilerleme)
    ilerleme.yuzde(40)
    _uclari_cizgiye_oturt(parcalar, tol, rapor, ilerleme)
    en_kisa = EN_KISA_M * olcek
    kalan = [p for p in parcalar if _uzunluk(p.koord) > en_kisa]  # uçları çakışan kısa bağlantılar çöker
    rapor["atilan_bos_sifir"] += len(parcalar) - len(kalan)
    rapor["atilan_cokan_kisa"] += len(parcalar) - len(kalan)
    parcalar = kalan
    ilerleme.yuzde(55)
    parcalar, atilan = _kopyalari_ayikla(parcalar, max(tol, 1e-6 * olcek))
    rapor["ayiklanan_kopya"] += atilan
    ilerleme.yuzde(65)

    # Düğümleme
    from .planx_engine import baglanti, graphs
    dugum_tol = 0.01 * olcek
    nihai, sahip = [], np.zeros(0, dtype=np.int64)
    if parcalar:
        koordlar = [p.koord for p in parcalar]
        kesilen, sahip, _bolunen = baglanti.node_crossings(koordlar, dugum_tol)
        kesilen = list(kesilen)
        if not otoyol_haric and any(p.otoyol for p in parcalar) and not all(p.otoyol for p in parcalar):
            kesilen, sahip, gecis = _otoyol_gecisleri(kesilen, sahip, [p.otoyol for p in parcalar])
            rapor["otoyol_ayri_kesisim"] = gecis
        ilerleme.yuzde(80)
        ayri = np.bincount(sahip, minlength=len(parcalar))
        rapor["kesisimde_bolunen"] = int((ayri > 1).sum())
        gecici = []
        for k, o in zip(kesilen, sahip):
            if _uzunluk(k) > en_kisa:
                gecici.append((k, int(o)))
            else:
                rapor["atilan_bos_sifir"] += 1
                rapor["atilan_cokan_kisa"] += 1
        # Bölünme kopya üretebilir (iki aks aynı parçada çakışıyorsa): parça düzeyinde yeniden ayıklanır
        ara = [Parca(k, parcalar[o].fid, parcalar[o].oznitelik, parcalar[o].tip, parcalar[o].otoyol,
                     parcalar[o].oncelik) for k, o in gecici]
        nihai, atilan = _kopyalari_ayikla(ara, max(tol, 1e-6 * olcek))
        rapor["ayiklanan_kopya"] += atilan
    rapor["sonuc_parca"] = len(nihai)
    if nihai:
        graf = graphs.build_node_graph([p.koord for p in nihai], tolerance=dugum_tol)
        etiket, sayi_ = graphs.weak_components(graf)
        rapor["bilesen_sayisi"] = int(sayi_)
        uzun = graf.edge_len / olcek
        bil_uzun = np.bincount(etiket[graf.edge_from], weights=uzun, minlength=int(sayi_))
        sira = np.argsort(-bil_uzun, kind="stable")
        numara = np.empty(int(sayi_), dtype=np.int32)
        numara[sira] = np.arange(1, int(sayi_) + 1)
        rapor["bilesen_no"] = [int(numara[etiket[graf.edge_from[i]]]) for i in range(len(nihai))]
        rapor["ana_bilesen_payi"] = 100.0 * float(bil_uzun.max() / bil_uzun.sum()) if bil_uzun.sum() > 0 else 100.0
        rapor["uzunluk_km"] = float(uzun.sum()) / 1000.0
    ilerleme.yuzde(95)
    rapor["sure_s"] = time.perf_counter() - t0
    rapor["ozet_metni"] = _ozet_metni(rapor)
    return nihai, rapor, crs, olcek


def yol_agi_hazirla(project=None, kaynak=None, tolerans_m: float = VARSAYILAN_TOLERANS_M,
                    otoyol_haric: bool = False, geri_bildirim=None) -> tuple:
    """Plan yol aksını onarır, temizler ve düğümler. Döndürür ``(bellek katmanı "Hazır yol ağı", rapor)``.

    ``kaynak``: Yolorta ya da herhangi bir çizgi katmanı (boşsa planın Yolorta'sı; birleşik şemada
    TurluKatman). Kaynak ve plan veritabanı değişmez. ``tolerans_m``: uç birleştirme (0 kapatır).
    ``otoyol_haric``: erişme kontrollü karayolu (otoyol) hiç alınmaz (yaya ağı). ``geri_bildirim``:
    isCanceled ve setProgress'li nesne; iptalde ``YolAgiIptal``. Yol aksı yoksa ``YolAgiHatasi``.

    Rapor sayaçları: girdi_nesne, egri_duzlestirilen, onarilan_gecersiz, cokparcadan_ayrilan,
    atilan_bos_sifir, ayiklanan_kopya, birlestirilen_uc, kesisimde_bolunen, sonuc_parca, bilesen_sayisi,
    ayrıca kopya_kose, zm_kaldirilan, otoyol_ayri_kesisim, otoyol_cikarilan, ana_bilesen_payi (%),
    uzunluk_km, sure_s ve ``ozet_metni``.
    """
    from qgis.core import QgsFeature, QgsField, QgsGeometry, QgsPointXY, QgsVectorLayer

    from .compat import FIELD_DOUBLE, FIELD_INT, FIELD_LONG
    parcalar, rapor, crs, olcek = _yol_agi_parcalari(project, kaynak, tolerans_m, otoyol_haric, geri_bildirim)
    if not parcalar:
        raise YolAgiHatasi("Yol katmanında kullanılabilir bir yol aksı yok: önce yol akslarını çizin.")
    kaynak = kaynak if kaynak is not None else varsayilan_yolorta(project)
    alanlar = kaynak.fields()
    tasinan = [a for a in TASINAN_ALANLAR if alanlar.indexOf(a) >= 0]
    katman = QgsVectorLayer("LineString", KATMAN_ADI, "memory")
    katman.setCrs(crs)
    sag = katman.dataProvider()
    yeni = [QgsField("kaynak_fid", FIELD_LONG)]
    for a in tasinan:
        yeni.append(QgsField(alanlar.at(alanlar.indexOf(a))))
    yeni += [QgsField("uzunluk_m", FIELD_DOUBLE), QgsField("bilesen", FIELD_INT)]
    sag.addAttributes(yeni)
    katman.updateFields()
    bilesen = rapor.pop("bilesen_no", [])
    nesneler = []
    for i, p in enumerate(parcalar):
        f = QgsFeature(katman.fields())
        f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(float(x), float(y)) for x, y in p.koord]))
        oz = list(p.oznitelik)
        if "YolTip" in tasinan and p.tip and oz[tasinan.index("YolTip")] is None:
            oz[tasinan.index("YolTip")] = p.tip
        f.setAttributes([p.fid] + oz + [round(_uzunluk(p.koord) / olcek, 3), bilesen[i] if i < len(bilesen) else 1])
        nesneler.append(f)
    sag.addFeatures(nesneler)
    katman.updateExtents()
    return katman, rapor
