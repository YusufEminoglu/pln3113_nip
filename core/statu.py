# -*- coding: utf-8 -*-
"""Statü (sınır) türleri: arazi kullanımı değildir, imar adalarının üstünde bir statüdür.

Müdahale sınırları (MPYY Ek-1e, MudahaleSiniri), mevcut yapılaşmaya esas onaylı alt ölçekli planların
(1/5000 NİP, 1/1000 UİP) kararlarına göre tanımlanır:
- Mevcut plandaki durumu korunacak alan (K): bu kararların genel olarak korunması öngörülen alan. "Korunacak"
  plan kararının korunmasıdır; doğal, kültürel ya da arkeolojik koruma değildir.
- Yeniden düzenlenecek alan (Y): bu kararların kapsamlı biçimde değiştirilmesi, yenilenmesi öngörülen alan;
  plan kararıyla fiziki doku ve işlevler yeniden yapılandırılır.
- Sağlıklaştırma alanı (S): bu kararların dokunun iyileştirilmesi, sağlıklaştırılması amacıyla değiştirilmesi
  öngörülen alan; fiziki, sosyal ve teknik altyapı iyileştirilir.
Diğer statüler: askeri yasak ve güvenlik bölgesi, sit alanları, koruma kuşakları, afete maruz bölge, özel proje
alanı, etaplama, kentsel dönüşüm sınırları ...

Statünün altında ya da içinde kalan adalar gerçek imar adalarıdır. Bu yüzden statüler DOP'a, Ek-2 kıyasına,
plan bilançosuna ve plan farkına girmez; Kontrol'de çakışma sayılmaz. Bu modül QGIS'siz çalışır.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .mpyy_turleri import MOSAIC_TYPES
from .tire_constants import norm_tr

_KATALOG = Path(__file__).resolve().parent.parent / "resources" / "mpyy_117" / "mpyy_detail_hierarchy.json"

MUDAHALE = (
    ("Y", "YENİDEN DÜZENLENECEK ALAN SINIRI"),
    ("K", "MEVCUT PLANDAKİ DURUMU KORUNACAK ALAN SINIRI"),
    ("S", "SAĞLIKLAŞTIRMA ALANI SINIRI"),
)
# Ad kataloğda bulunamazsa statü sayılan ad parçaları
_AD_IPUCLARI = ("SINIRI", "SİT ALANI", "KORUMA KUŞAĞI", "KORUMA ALANI", "AFETE MARUZ", "ASKERİ YASAK", "ETAPLAMA",
                "ÖZEL PROJE", "RİSKLİ ALAN", "REZERV YAPI", "YENİLEME ALANI", "MİLLİ PARK", "TABİAT PARKI",
                "TABİATI KORUMA", "ÖZEL ÇEVRE KORUMA", "SULAK ALAN", "MANİA", "HAVA KORİDORU")


@lru_cache(maxsize=1)
def _katalog_turleri() -> dict:
    """Ek-1e adı (normalize) -> MPYY türü."""
    try:
        d = json.loads(_KATALOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    satirlar = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list)), [])
    return {norm_tr(r.get("sembol_adi", "")): r.get("plan_gml_tipi") for r in satirlar if r.get("sembol_adi")}


def statu_turu_mu(tur) -> bool:
    """MPYY alan türü bir statü mü (arazi kullanımı değil)? Plan onama sınırı da statüdür."""
    return bool(tur) and str(tur) not in MOSAIC_TYPES


def statu_mu(ad, tur=None) -> bool:
    """Kullanım adı (ve biliniyorsa MPYY türü) bir statüyü mü gösteriyor?"""
    if tur:
        return statu_turu_mu(tur)
    if ad is None:
        return False
    ad_n = norm_tr(str(ad))
    if not ad_n:
        return False
    katalog_turu = _katalog_turleri().get(ad_n)
    if katalog_turu:
        return statu_turu_mu(katalog_turu)
    return any(norm_tr(k) in ad_n for k in _AD_IPUCLARI)
