# -*- coding: utf-8 -*-
"""Yutulan hataların günlüğü: "PLN3113 NİP" sekmesine (QgsMessageLog) iz yazar.

Panelin geniş ``except Exception`` blokları öğrenciye kısa bir ileti gösterir ya da hiçbir şey göstermeden
(yardımcı bir uyarı, kaldırma adımı ...) devam eder. Hatanın izi kaybolmasın diye bu bloklar
``hata_kaydet(baglam)`` çağırır: tam iz (traceback.format_exc) Görünüm > Paneller > Mesaj Kayıtları'nda
"PLN3113 NİP" sekmesine Uyarı düzeyinde yazılır; kullanıcıya görünen davranış değişmez.

``uyari_goster``: öğrenciye açık iletili bloklar için. Hata bir programlama hatasıysa (AttributeError,
TypeError, NameError ...: eklentinin kendi kusuru, öğrencinin girdisi değil) ham metin yerine
``arayuz.hata_goster``'in "Beklenmeyen bir hata" iletisi çıkar; öbür hatalarda ileti eskisi gibidir.
İkisinde de iz günlüğe yazılır.

``hatayi_kaydet_ve_gec(baglam)``: ``contextlib.suppress(Exception)`` yerine; hatayı yutmadan önce günlüğe yazar
(kaldırma ve temizleme adımları yarıda kalmasın diye).
"""
from __future__ import annotations

import contextlib
import traceback

GUNLUK_ETIKETI = "PLN3113 NİP"

#: Eklentinin kendi kusurunu gösteren hata türleri: öğrenciye ham metinleriyle gösterilmez.
PROGRAMLAMA_HATALARI = (AttributeError, TypeError, NameError, KeyError, IndexError, AssertionError,
                        ZeroDivisionError)


def _yaz(metin: str, duzey: str = "Warning") -> None:
    try:
        from qgis.core import Qgis, QgsMessageLog
    except ImportError:  # saf Python testleri: QGIS yok, günlük de yok
        return
    QgsMessageLog.logMessage(metin, GUNLUK_ETIKETI, getattr(Qgis.MessageLevel, duzey))


def hata_kaydet(baglam: str, duzey: str = "Warning") -> str:
    """O an işlenen hatanın izini ``baglam`` başlığıyla günlüğe yazar ve izi döndürür. ``except`` bloğunda çağrılır."""
    iz = traceback.format_exc()
    _yaz(f"{baglam}: {iz}", duzey)
    return iz


def programlama_hatasi_mi(exc) -> bool:
    return isinstance(exc, PROGRAMLAMA_HATALARI)


def uyari_goster(ebeveyn, baslik: str, exc, metin: str | None = None) -> str:
    """Öğrenciye açık iletili ``except`` blokları için: iz günlüğe; programlama hatasında "Beklenmeyen bir hata"
    (hata_goster), öbür hatalarda ``metin`` (verilmezse ``str(exc)``) uyarı penceresinde. Gösterilen metni döndürür."""
    if programlama_hatasi_mi(exc):
        from .arayuz import hata_goster
        return hata_goster(ebeveyn, baslik, exc)
    hata_kaydet(baslik)
    from qgis.PyQt.QtWidgets import QMessageBox
    metin = str(exc) if metin is None else metin
    QMessageBox.warning(ebeveyn, baslik, metin)
    return metin


@contextlib.contextmanager
def hatayi_kaydet_ve_gec(baglam: str):
    """``contextlib.suppress(Exception)`` gibi devam eder, ama hatanın izini günlüğe yazar."""
    try:
        yield
    except Exception:  # noqa: BLE001 - kaldırma ve temizleme yarıda kalmasın; iz günlükte
        hata_kaydet(baglam)


__all__ = ["GUNLUK_ETIKETI", "PROGRAMLAMA_HATALARI", "hata_kaydet", "hatayi_kaydet_ve_gec", "programlama_hatasi_mi",
           "uyari_goster"]
