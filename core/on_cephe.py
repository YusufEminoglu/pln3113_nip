# -*- coding: utf-8 -*-
"""Ön cephe bulucu: ada, parsel ya da bina poligonunun yola bakan cephesi ve servis noktası.

Ağ sayfasının "7. Ön cephe ve servis noktası" aracı (algorithms/alg_on_cephe_bulucu.py) ile İrdeleme ve
Plan Çiz "Donatı erişimi" aynı işlevi kullanır; ada başlangıç ve hedef noktaları her yerde buradan gelir
(ada ağırlık merkezi, iç nokta ya da sınır örneklemesi değil).

Kural (aracın kendi kuralı): her poligon için tek sonuç. Dış halkanın her kenarının orta noktası yol ağına
ölçülür; yola en yakın olan kenar ön cephedir, servis noktası o kenarın orta noktasıdır. Azami arama
mesafesinden (varsayılan 100 m) uzak poligonun ön cephesi bulunmaz. Çok parçalı poligonda bütün
parçaların dış halkaları birlikte aranır, yine tek nokta çıkar.

Ağa bağlanma da aynı sorguyla yapılır: servis noktasının yol kenarındaki izdüşümü (kenar, kenar boyunca
kesir) ve bağlanma mesafesi sonuçta durur; ağ mesafesine iki uçta da bu yürüyüş eklenir. Konut adasının
nüfusu tek servis noktasında toplanır (bölünmez, çift sayılmaz).

Donatı tarafı (park, okul, sağlık...) tek noktadan değil, yola bakan bütün cephesinden başlar
(``cephe_girisleri_toplu``): ArcGIS Pro hizmet alanı çözümlemesinde olduğu gibi bantlar tesisin geometrisi
çevresinde adım adım büyür. Cephe boyunca ``GIRIS_ADIMI_M`` aralıkla örneklenen sınır noktalarından yola
``ON_CEPHE_AZAMI_M`` içinde olanlar, her biri yola oturtulmuş giriş olur; klasik ön cephe noktası her zaman
ilk girişidir.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

#: Ön cephe aramasının varsayılan azami mesafesi (yer metresi); aracın varsayılanıyla aynı.
ON_CEPHE_AZAMI_M = 100.0
#: Donatı cephesi boyunca giriş noktası aralığı (yer metresi).
GIRIS_ADIMI_M = 20.0
#: Bir donatıda örneklenen en çok sınır noktası (çok uzun sınırlarda aralık büyütülür).
GIRIS_EN_COK = 240


@dataclass
class OnCephe:
    """Bir poligonun ön cephesi (koordinatlar katman biriminde, mesafe ve izdüşüm yol KRS'sinde)."""
    nokta: tuple          # servis noktası: ön cephe kenarının orta noktası (x, y)
    yol: tuple            # servis noktasının en yakın yol kenarındaki izdüşümü (x, y)
    mesafe: float         # servis noktasından yola (katman birimi)
    kenar: int            # en yakın yol kenarı (ağ grafındaki kenar dizini)
    kesir: float          # yol kenarı boyunca 0-1 konum

    def erisim(self) -> list:
        """Ağa bağlanma girişi: [(kenar, kesir, bağlanma mesafesi)] (baglanti.access_entries biçimi)."""
        return [(int(self.kenar), float(self.kesir), float(self.mesafe))]


@dataclass
class OnCepheSonucu:
    noktalar: list        # girdiyle aynı sırada: OnCephe ya da None (geçersiz ya da yola uzak)
    gecerli: int = 0      # dış halkası olan poligon sayısı
    uzak: int = 0         # bunlardan yola azami mesafeden uzak olanlar


def dis_halka_kenarlari(geom):
    """Poligonun (çok parçalıysa her parçanın) dış halka kenarları: (a, b) uç dizileri."""
    from qgis.core import QgsGeometry
    g = QgsGeometry(geom)
    if g.constGet() is not None and g.constGet().hasCurvedSegments():
        g = QgsGeometry(g.constGet().segmentize())
    parcalar = g.asGeometryCollection() if g.isMultipart() else [g]
    a, b = [], []
    for parca in parcalar:
        halkalar = parca.asPolygon()
        if not halkalar or len(halkalar[0]) < 2:
            continue
        xy = np.asarray([(p.x(), p.y()) for p in halkalar[0]], dtype=np.float64)
        a.append(xy[:-1])
        b.append(xy[1:])
    if not a:
        return np.zeros((0, 2)), np.zeros((0, 2))
    return np.concatenate(a), np.concatenate(b)


def on_cephe_bul(geometriler, index, birim: float = 1.0, azami_m: float = ON_CEPHE_AZAMI_M) -> OnCepheSonucu:
    """Poligonların ön cephe servis noktaları.

    ``geometriler``: QgsGeometry listesi (None ya da boş olanlar atlanır, sonuçta None); ``index``:
    ``baglanti.EdgeIndex`` (yol parçaları, poligonlarla aynı KRS); ``birim``: bir yer metresinin katman
    birimi karşılığı; ``azami_m``: arama mesafesi (yer metresi). Algoritma ile aynı kural ve aynı sorgu."""
    sonuclar = [None] * len(geometriler)
    sahip_no, orta, sira = [], [], []
    for i, g in enumerate(geometriler):
        if g is None or g.isNull() or g.isEmpty():
            continue
        a, b = dis_halka_kenarlari(g)
        if len(a) == 0:
            continue
        sahip_no.append(np.full(len(a), len(sira), dtype=np.int64))
        orta.append((a + b) / 2.0)
        sira.append(i)
    if not sira:
        return OnCepheSonucu(sonuclar)
    orta = np.concatenate(orta)
    sahip = np.concatenate(sahip_no)
    kenar, kesir, mesafe, iz = index.nearest(orta)
    # Her poligonun yola en yakın kenarı: (poligon, mesafe) sırasında ilk kayıt.
    sirali = np.lexsort((mesafe, sahip))
    ilk = np.ones(len(sirali), dtype=bool)
    ilk[1:] = sahip[sirali][1:] != sahip[sirali][:-1]
    en_iyi = sirali[ilk]
    sinir = azami_m * birim
    icinde = en_iyi[(mesafe[en_iyi] <= sinir) & (kenar[en_iyi] >= 0)]
    for k in icinde:
        sonuclar[sira[int(sahip[k])]] = OnCephe(
            (float(orta[k, 0]), float(orta[k, 1])), (float(iz[k, 0]), float(iz[k, 1])), float(mesafe[k]),
            int(kenar[k]), float(kesir[k]))
    return OnCepheSonucu(sonuclar, gecerli=len(en_iyi), uzak=len(en_iyi) - len(icinde))


def sinir_ornekleri(geom, adim: float, en_cok: int = GIRIS_EN_COK):
    """Poligon dış halkası boyunca en çok ``adim`` aralıklı noktalar (N, 2); köşeler dahil. Çok uzun sınırda
    nokta sayısı ``en_cok``u geçmesin diye aralık büyütülür."""
    a, b = dis_halka_kenarlari(geom)
    if len(a) == 0:
        return np.zeros((0, 2))
    uzun = np.hypot(*(b - a).T)
    adim = max(float(adim), 1e-9)
    n = np.maximum(1, np.ceil(uzun / adim)).astype(np.int64)
    if n.sum() > en_cok:
        adim *= float(n.sum()) / en_cok
        n = np.maximum(1, np.ceil(uzun / adim)).astype(np.int64)
    sahip = np.repeat(np.arange(len(a)), n)
    k = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)
    t = (k / n[sahip])[:, None]
    return a[sahip] + (b[sahip] - a[sahip]) * t


def cephe_girisleri_toplu(geometriler, index, birim: float = 1.0, adim_m: float = GIRIS_ADIMI_M,
                          azami_m: float = ON_CEPHE_AZAMI_M, ana: list | None = None) -> list:
    """Donatı poligonlarının cephe girişleri: her poligon için [OnCephe] (ilki klasik ön cephe noktası).

    Poligon sınırı ``adim_m`` aralıkla örneklenir; yola ``azami_m`` içinde olan her nokta en yakın yol kenarına
    oturtulur (aynı kenar ve kesir tek giriş sayılır). ``ana``: girdiyle aynı sırada klasik ön cephe sonuçları
    (``on_cephe_bul(...).noktalar``; verilmezse hesaplanır). Ön cephesi bulunamayan poligon (yola uzak) boş liste
    alır: ağ dışıdır. ``adim_m <= 0``: yalnız klasik nokta."""
    if ana is None:
        ana = on_cephe_bul(geometriler, index, birim, azami_m).noktalar
    sonuc = [[oc] if oc is not None else [] for oc in ana]
    if adim_m is None or adim_m <= 0:
        return sonuc
    noktalar, sahip = [], []
    for i, (g, oc) in enumerate(zip(geometriler, ana)):
        if oc is None or g is None or g.isNull() or g.isEmpty():
            continue
        p = sinir_ornekleri(g, adim_m * birim)
        if len(p):
            noktalar.append(p)
            sahip.append(np.full(len(p), i, dtype=np.int64))
    if not noktalar:
        return sonuc
    xy, sahip = np.concatenate(noktalar), np.concatenate(sahip)
    kenar, kesir, mesafe, iz = index.nearest(xy)
    sinir = azami_m * birim
    goruldu = {i: {(oc.kenar, round(oc.kesir, 3))} for i, oc in enumerate(ana) if oc is not None}
    for k in np.nonzero((kenar >= 0) & (mesafe <= sinir))[0]:
        i = int(sahip[k])
        anahtar = (int(kenar[k]), round(float(kesir[k]), 3))
        if anahtar in goruldu[i]:
            continue
        goruldu[i].add(anahtar)
        sonuc[i].append(OnCephe((float(xy[k, 0]), float(xy[k, 1])), (float(iz[k, 0]), float(iz[k, 1])),
                                float(mesafe[k]), int(kenar[k]), float(kesir[k])))
    return sonuc


def cephe_girisleri(geom, index, birim: float = 1.0, adim_m: float = GIRIS_ADIMI_M,
                    azami_m: float = ON_CEPHE_AZAMI_M) -> list:
    """Tek poligonun cephe girişleri ([OnCephe], ilki klasik ön cephe; yola uzaksa boş). ``index``:
    ``baglanti.EdgeIndex`` (yol parçaları)."""
    return cephe_girisleri_toplu([geom], index, birim, adim_m, azami_m)[0]


def giris_erisimi(girisler: list) -> list:
    """Girişlerin ağa bağlanma listesi: [(kenar, kesir, bağlanma mesafesi)] (baglanti.access_entries biçimi)."""
    return [e for g in girisler for e in g.erisim()]


__all__ = ["GIRIS_ADIMI_M", "GIRIS_EN_COK", "sinir_ornekleri", "cephe_girisleri", "cephe_girisleri_toplu", "giris_erisimi", "ON_CEPHE_AZAMI_M", "OnCephe", "OnCepheSonucu", "dis_halka_kenarlari", "on_cephe_bul"]
