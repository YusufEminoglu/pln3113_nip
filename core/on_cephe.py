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
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

#: Ön cephe aramasının varsayılan azami mesafesi (yer metresi); aracın varsayılanıyla aynı.
ON_CEPHE_AZAMI_M = 100.0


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


__all__ = ["ON_CEPHE_AZAMI_M", "OnCephe", "OnCepheSonucu", "dis_halka_kenarlari", "on_cephe_bul"]
