# -*- coding: utf-8 -*-
"""pln3113_nip main plugin entry point.

PLN3113 - NİP Analiz Stüdyosu
"""
from __future__ import annotations

import os
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction
from qgis.core import QgsApplication

from .provider import NipEklentiProvider

PLUGIN_DIR = os.path.dirname(__file__)
MENU_NAME = "&PLN3113 NİP Stüdyosu"

class NipEklentiPlugin:
    """PLN3113 NİP ve Kentsel Analiz Eklentisi Ana Sınıfı."""

    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.dock = None
        self.action = None
        self.action_guide = None

    def initProcessing(self):
        """Processing sağlayıcısını QGIS'e kaydeder."""
        if self.provider is None:
            self.provider = NipEklentiProvider()
            QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):
        """Arayüz ikonlarını ve menü butonlarını oluşturur."""
        self.initProcessing()
        from .core.nip_checks import register_functions
        register_functions()
        # Kopyalanan / yeniden adlandırılan plan dosyasının açılır listeleri kendi dosyasına bağlanır.
        from .core.nip_birlesik import form_baglantilarini_izle, surukle_birak_izle
        form_baglantilarini_izle()
        # Sürüklenen birleşik plan dosyası "Birleşik veritabanı" yüklemesinin düzeniyle yeniden açılır.
        surukle_birak_izle()
        self._eplan_fontlari()

        icon_path = os.path.join(PLUGIN_DIR, "icons", "icon.png")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()

        self.action = QAction(icon, "PLN3113 NİP ve Kentsel Analiz Stüdyosu", self.iface.mainWindow())
        self.action.setObjectName("actionTireNipStudio")
        self.action.setToolTip("PLN3113 NİP nüfus, donatı ve mevcut kent analiz panelini aç")
        self.action.triggered.connect(self.open_dock)

        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu(MENU_NAME, self.action)

        # Metodoloji ve Teorik Rehber Menüsü
        self.action_guide = QAction("📚 Metodoloji ve Stüdyo Rehberi", self.iface.mainWindow())
        self.action_guide.setObjectName("actionTireNipGuide")
        self.action_guide.setToolTip("A'dan Z'ye NİP analiz ve metodoloji el kitabını aç")
        self.action_guide.triggered.connect(self.open_guide)
        self.iface.addPluginToMenu(MENU_NAME, self.action_guide)

    def _eplan_fontlari(self):
        """Merkez sembolü yazı tiplerini MPYY Studio'dan yükler; yoksa kullanıcıyı uyarır."""
        from .core.eplan_fonts import eplan_fontlarini_yukle
        try:
            sonuc = eplan_fontlarini_yukle()
        except Exception as exc:  # yazı tipi yüklenemezse eklenti yine açılır
            sonuc = {"studio": None, "eksik": [str(exc)]}
        if sonuc["studio"] is None:
            self.iface.messageBar().pushWarning(
                "PLN3113 NİP",
                "e-Plan merkez sembolleri için MPYY Studio eklentisi gerekli. Eklentiler menüsünden "
                "'MPYY Studio'yu kurun; kurulana kadar semboller düz daire olarak görünür.")
        elif sonuc["eksik"]:
            self.iface.messageBar().pushWarning(
                "PLN3113 NİP", "MPYY Studio'da bulunamayan e-Plan yazı tipleri: " + ", ".join(sonuc["eksik"]))

    def open_dock(self):
        """Dock panelini ekrana getirir."""
        if self.dock is None:
            from .dock import TireNipDockWidget
            self.dock = TireNipDockWidget(self.iface, self.iface.mainWindow())
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.dock.show()
        self.dock.raise_()

    def open_guide(self):
        """Metodoloji rehberini açar."""
        # Kullanım rehberi eklentiyle gelir (docs/kullanim_rehberi.html); yoksa geophilo.com'daki sayfa.
        from .core.rehber import rehberi_ac
        rehberi_ac("teorik")

    def unload(self):
        """Eklenti kapatılırken temizlik yapar."""
        from .core.nip_birlesik import baglantilari_coz
        from .core.nip_checks import unregister_functions
        unregister_functions()
        baglantilari_coz()  # lejant izlemenin katman sinyallerine bağları
        if self.action_guide:
            self.iface.removePluginMenu(MENU_NAME, self.action_guide)
            del self.action_guide
            self.action_guide = None

        if self.action:
            self.iface.removePluginMenu(MENU_NAME, self.action)
            self.iface.removeToolBarIcon(self.action)
            del self.action
            self.action = None

        if self.provider:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

        if self.dock:
            self.dock.temizle()
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
