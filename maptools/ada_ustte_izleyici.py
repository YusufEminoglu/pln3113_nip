# -*- coding: utf-8 -*-
"""Yeni ada üstte izleyicisi: ada katmanlarına QGIS'ten (yapıştırma, poligon ekleme) gelen adaları yakalar,
komut bitince alttaki adaları keser (core/ada_ustte).

Eklentinin kendi düzenlemeleri (yol motoru, ada bölme, kavşak adası ...) kesilmez: eklentinin komutları
``mpyy_road.eklenti_komutu_ac`` ile açılır ve editCommandStarted anında işaretlidir. Komut dışında gelen
featureAdded (kayıtta geçici fid'in kalıcı olması, ileri alma) da kesilmez.
"""
from __future__ import annotations

from qgis.core import QgsProject
from qgis.PyQt.QtCore import QObject, QTimer, pyqtSignal


class AdaUstteIzleyici(QObject):
    """``sonuc(dict)``: bir kesim yapıldı (ya da örtülen ada uyarısı var)."""

    sonuc = pyqtSignal(dict)
    hata = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bagli = {}  # katman kimliği -> [(sinyal, yuva)]
        self._katmanlar = {}  # katman kimliği -> katman (sinyalinden ayrılırken hâlâ yaşıyor mu)
        self._komut = {}  # katman kimliği -> True (QGIS komutu) / False (eklenti komutu); yoksa komut dışı
        self._bekleyen = {}  # katman kimliği -> [fid]
        self._acik = False
        self._isleniyor = False

    # -- bağlantı ---------------------------------------------------------
    def etkin(self, acik: bool) -> None:
        proje = QgsProject.instance()
        if acik == self._acik:
            if acik:
                self._yeniden_bagla()
            return
        self._acik = acik
        sinyaller = (proje.layersAdded, proje.layersRemoved, proje.readProject, proje.cleared)
        for sinyal in sinyaller:
            try:
                if acik:
                    sinyal.connect(self._zamanla)
                else:
                    sinyal.disconnect(self._zamanla)
            except (TypeError, RuntimeError):
                pass
        if acik:
            self._yeniden_bagla()
        else:
            self._coz()

    def acik_mi(self) -> bool:
        return self._acik

    def _zamanla(self, *_a) -> None:
        # Katman eklenince türü (birleşik sınıf özelliği) yükleme bitince yazılır: bir sonraki turda bağlanır.
        QTimer.singleShot(0, self._yeniden_bagla)

    def _yasiyor(self, lid) -> bool:
        """Katman projede ve C++ nesnesi yerinde mi. Projeyle yüklenen (C++'ta kurulan) katman silinince SIP
        haberdar olmayabilir; ölü katmanın sinyalinden ayrılmak RuntimeError değil erişim ihlali verir."""
        from qgis.PyQt import sip
        katman = self._katmanlar.get(lid)
        return katman is not None and not sip.isdeleted(katman) and QgsProject.instance().mapLayer(lid) is katman

    def _ayril(self, lid) -> None:
        baglar = self._bagli.pop(lid, [])
        if self._yasiyor(lid):
            for sinyal, yuva in baglar:
                try:
                    sinyal.disconnect(yuva)
                except (TypeError, RuntimeError):
                    pass
        self._katmanlar.pop(lid, None)
        self._komut.pop(lid, None)
        self._bekleyen.pop(lid, None)

    def _gidiyor(self, lid) -> None:
        """Katman silinmek üzere: bağlantılar onunla ölür, yalnız kayıt düşer."""
        self._bagli.pop(lid, None)
        self._katmanlar.pop(lid, None)
        self._komut.pop(lid, None)
        self._bekleyen.pop(lid, None)

    def _coz(self) -> None:
        for lid in list(self._bagli):
            self._ayril(lid)
        self._bagli.clear()
        self._katmanlar.clear()
        self._komut.clear()
        self._bekleyen.clear()

    def _yeniden_bagla(self, *_a) -> None:
        if not self._acik:
            return
        from ..core.plan_araclari import ada_katmanlari
        try:
            katmanlar = {k.id(): k for k in ada_katmanlari(QgsProject.instance())}
        except Exception:  # resmî şemada katman taraması: proje yarım yüklüyken okunamayabilir
            katmanlar = {}
        for lid in [lid for lid in self._bagli if lid not in katmanlar]:
            self._ayril(lid)
        for lid, katman in katmanlar.items():
            if lid in self._bagli:
                continue
            baglar = [(katman.editCommandStarted, lambda _t, lid=lid: self._basladi(lid)),
                      (katman.editCommandEnded, lambda lid=lid: self._bitti(lid)),
                      (katman.editCommandDestroyed, lambda lid=lid: self._vazgecildi(lid)),
                      (katman.featureAdded, lambda fid, lid=lid: self._eklendi(lid, fid)),
                      (katman.willBeDeleted, lambda lid=lid: self._gidiyor(lid))]
            for sinyal, yuva in baglar:
                sinyal.connect(yuva)
            self._bagli[lid] = baglar
            self._katmanlar[lid] = katman

    # -- sinyaller ----------------------------------------------------------
    def _basladi(self, lid) -> None:
        from ..core.mpyy_road import EKLENTI_KOMUTU
        self._komut[lid] = not (EKLENTI_KOMUTU[0] or self._isleniyor)

    def _eklendi(self, lid, fid) -> None:
        if self._komut.get(lid):
            self._bekleyen.setdefault(lid, []).append(fid)

    def _bitti(self, lid) -> None:
        self._komut.pop(lid, None)
        if self._bekleyen.get(lid):
            QTimer.singleShot(0, self._isle)

    def _vazgecildi(self, lid) -> None:
        self._komut.pop(lid, None)
        self._bekleyen.pop(lid, None)

    # -- kesim --------------------------------------------------------------
    def _isle(self) -> None:
        from ..core import ada_ustte
        bekleyen, self._bekleyen = self._bekleyen, {}
        if not bekleyen or not self._acik or not ada_ustte.acik_mi():
            return
        proje = QgsProject.instance()
        yeniler = {}
        for lid, fidler in bekleyen.items():
            katman = proje.mapLayer(lid)
            if katman is not None and katman.isEditable():
                yeniler[katman] = fidler
        if not yeniler:
            return
        self._isleniyor = True
        try:
            sonuc = ada_ustte.alttaki_adalari_kes(yeniler, proje)
        except Exception as e:  # kesim yapılamadıysa ada yine yapıştırılmış durur; öğrenci uyarılır
            self.hata.emit(f"Alttaki adalar kesilemedi: {e}")
            return
        finally:
            self._isleniyor = False
        if sonuc["kesilen"] or sonuc["ortulen"]:
            self.sonuc.emit(sonuc)
