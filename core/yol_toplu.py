# -*- coding: utf-8 -*-
"""Processing yol algoritmalarından Plan Çiz yol kurucusu (mpyy_road._yollari_kur).

Kavşak Kırpma (2. aşama) ve "MPYY Yolorta'dan Yol Platformu" aksları tek tek yol_ekle ile
ekliyordu: her yolda kavşak bölgeleri yeniden birleştiriliyor (312 parçalı ızgarada 46-92 s), yol
başına kayıt ya da geri alma adımı açılıyor, iptal yarım ağı bırakıyordu. Burada akslar Plan Çiz'in
ağ kurmasıyla aynı kurucuya verilir: kavşak birleştirmesi sonda bir kez yapılır ve bütün yazım tek
düzenlemedir (_Duzenleme): katmanlar düzenlemede değilse açılır ve sonda bir kez kaydedilir,
düzenlemedeyse her katmanda tek geri alma adımı kalır. İlerleme Processing geri bildirimine (ve
varsa dıştaki ilerleme penceresine) gider; iptal edilince motor IslemIptal atar, _Duzenleme bütün
değişiklikleri geri alır ve istisna çağırana geçer.

mpyy_road değiştirilmez; yalnız var olan API'si (_ILERLEME, KOMUT_KANCALARI, _Duzenleme, _yollari_kur)
kullanılır. Kurucu modül düzeyinde durum tuttuğu için çağrı ana iş parçacığında yapılmalıdır
(algoritmalar NoThreading bayraklıdır).
"""
from __future__ import annotations

from . import mpyy_road as mr


def yol_agini_kur(akslar, diger, ada_kenari, feedback=None, ad: str = "Yol platformu",
                  geri_alma_zinciri: bool = True, cikmazlar=None, birlestir: bool = True) -> dict:
    """Aksları [(fid, tek parça geometri, YolProfili)] platform ve ada kenarı katmanlarına kurar.

    ``geri_alma_zinciri``: False ise (ara bellek katmanları) adımlar Plan Çiz'in tek Ctrl+Z
    zincirine bağlanmaz. ``cikmazlar``: ağın çıkmaz uçları; verilmezse aksların kendisinden.
    ``birlestir``: kavşaklardaki aynı türden platform parçalarının sonda birleştirilmesi (Plan Çiz);
    yalnız çizgi çıktısı alınan ara katmanlarda gerekmez (ada kenarı ve bordür bundan etkilenmez).
    Dönüş: sayaç {"yol", "kavsak", "hata": [...], ...}. İptalde mr.IslemIptal atılır (geri alınmış).
    """
    sayac = {"yol": 0, "kavsak": 0, "hata": []}
    dis = mr._ILERLEME[0]

    def ilerle(oran, metin=""):
        devam = True
        if feedback is not None:
            feedback.setProgress(100.0 * oran)
            if metin:
                feedback.setProgressText(metin)
            devam = not feedback.isCanceled()
        if dis is not None and dis(oran, metin) is False:
            devam = False
        return devam

    kancalar = list(mr.KOMUT_KANCALARI)
    if not geri_alma_zinciri:
        mr.KOMUT_KANCALARI.clear()
    mr._ILERLEME[0] = ilerle
    try:
        mr._ilerle(0.0, ad)  # başlamadan iptal edilmişse hiçbir katman açılmaz
        with mr._Duzenleme((diger, ada_kenari), ad):
            mr._yollari_kur(akslar, diger, ada_kenari, sayac, birlestir=birlestir, cikmazlar=cikmazlar)
    finally:
        mr._ILERLEME[0] = dis
        mr.KOMUT_KANCALARI[:] = kancalar
    return sayac
