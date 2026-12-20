# -*- coding: utf-8 -*-
"""Kural tabanlı stil ve etiket kurallarını C++ kopyasıyla ağaca sokma.

Python'dan ``QgsRuleBasedRenderer.Rule(...)`` (ya da ``QgsRuleBasedLabeling.Rule(...)``) çağrılınca SIP türetilmiş
bir C++ sınıfı ayırır ve nesnenin sonuna Python sarmalayıcısının adresini (``sipPySelf``) yazar. ``Rule`` yıkıcısı
sanal olmadığından kural, ağacı silen C++ kodu (katman, renderer ya da proje temizlenirken) tarafından silinince
SIP haberdar olmaz; sarmalayıcı sonradan yok edilirken serbest bırakılmış ve çoğu kez başka nesneye verilmiş
belleğe yazar, QGIS rastgele yerde düşer (1.27-1.30 MPYY lejantı ve yol genişlik sembolü çökmeleri).

``cpp_kopya`` kuralın ``clone()`` kopyasını döndürür: kopya C++'ta ``new`` ile kurulur, türetilmiş sınıf ve
``sipPySelf`` taşımaz. Python'daki asıl Python'a aittir, sarmalayıcısı ölünce SIP doğru yıkıcıyla siler.
Ağaca (appendChild, insertChild, renderer ya da etiketleme kurucusu) yalnız kopyalar girer.
"""
from __future__ import annotations


def cpp_kopya(kural):
    """Python'da kurulan kuralın C++ kopyası (sembol, süzgeç, ölçek aralığı, etiket ve alt kurallar aynı)."""
    return kural.clone()
