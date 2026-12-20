# -*- coding: utf-8 -*-
"""Başka katmandan statü getir (Plan Çiz > Statü ata menüsü).

Başka bir poligon katmanındaki (kurum verisi, meri plan, çizilmiş sınır ...) nesneler seçilen statü olarak plana
yazılır: geometri olduğu gibi alınır, fonksiyon ve MPYY türü statünün kendisidir. Adalara dokunulmaz (statü arazi
kullanımı değildir; "Yeni ada üstte" kesimi çalışmaz). Yazma ``core.plan_araclari.katmandan_statu_al``, tek Ctrl+Z.

Statü listesi aramalıdır; kaynak nesnelerin nitelik değerleri bir statünün adını taşıyorsa ("KENTSEL SİT" gibi)
o statü önceden seçilir.
"""
from __future__ import annotations

from qgis.core import QgsProject, QgsVectorLayer
from qgis.gui import QgsMapLayerComboBox
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)


class StatuGetirPenceresi(QDialog):
    def __init__(self, parent=None, project=None):
        super().__init__(parent)
        from ..core import plan_araclari as pa
        from ..core.compat import katman_suzgeci
        self._proje = project or QgsProject.instance()
        self.setWindowTitle("Başka katmandan statü getir")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        aciklama = QLabel(
            "Başka bir poligon katmanındaki nesneler (kentsel sit, koruma kuşağı, afete maruz bölge ...) seçtiğiniz "
            "statü olarak plana yazılır. Geometri olduğu gibi alınır; altındaki adalara dokunulmaz. Ctrl+Z geri alır.")
        aciklama.setWordWrap(True)
        lay.addWidget(aciklama)
        form = QFormLayout()
        self.cmb_kaynak = QgsMapLayerComboBox()
        self.cmb_kaynak.setFilters(katman_suzgeci("poligon"))
        haric = [k for k in self._proje.mapLayers().values()
                 if isinstance(k, QgsVectorLayer) and pa.plan_katmani_mi(k, self._proje)]
        self.cmb_kaynak.setExceptedLayerList(haric)
        form.addRow("Kaynak katman:", self.cmb_kaynak)
        self.chk_secili = QCheckBox()
        form.addRow("", self.chk_secili)
        self.cmb_statu = QComboBox()
        self.cmb_statu.setEditable(True)
        self.cmb_statu.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        tamamlayici = self.cmb_statu.completer()
        tamamlayici.setFilterMode(Qt.MatchFlag.MatchContains)
        tamamlayici.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        for satir in pa.statu_fonksiyonlari():
            grup = satir["detay_alt_sinifi"] or satir["detay_sinifi"] or ""
            self.cmb_statu.addItem(satir["fonksiyon"], satir["fonksiyon"])
            self.cmb_statu.setItemData(self.cmb_statu.count() - 1, grup, Qt.ItemDataRole.ToolTipRole)
        form.addRow("Statü:", self.cmb_statu)
        self.lbl_oneri = QLabel()
        self.lbl_oneri.setWordWrap(True)
        self.lbl_oneri.setStyleSheet("color: #4b5563;")
        form.addRow("", self.lbl_oneri)
        self.chk_birlestir = QCheckBox("Tek statü olarak birleştir")
        self.chk_birlestir.setToolTip("İşaretsizse her kaynak nesne ayrı statü nesnesi olur.")
        form.addRow("", self.chk_birlestir)
        self.chk_kirp = QCheckBox("Plan onama sınırıyla kırp")
        self.chk_kirp.setToolTip("Statü yalnız plan sınırının içinde kalan kısmıyla alınır.")
        try:
            sinir_var = pa.plan_siniri(self._proje) is not None
        except Exception:  # yol katmanları yoksa sınır okunamaz
            sinir_var = False
        self.chk_kirp.setEnabled(sinir_var)
        self.chk_kirp.setChecked(sinir_var)
        if not sinir_var:
            self.chk_kirp.setToolTip("Planda onama sınırı yok: statü olduğu gibi alınır.")
        form.addRow("", self.chk_kirp)
        lay.addLayout(form)
        dugmeler = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        dugmeler.button(QDialogButtonBox.StandardButton.Ok).setText("Getir")
        dugmeler.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
        dugmeler.accepted.connect(self.accept)
        dugmeler.rejected.connect(self.reject)
        lay.addWidget(dugmeler)
        self.cmb_kaynak.layerChanged.connect(self._kaynak_degisti)
        etkin = parent.iface.activeLayer() if parent is not None and getattr(parent, "iface", None) else None
        if isinstance(etkin, QgsVectorLayer) and etkin not in haric and self.cmb_kaynak.findText(etkin.name()) >= 0:
            self.cmb_kaynak.setLayer(etkin)
        self._kaynak_degisti(self.cmb_kaynak.currentLayer())

    def _kaynak_degisti(self, katman) -> None:
        from ..core import plan_araclari as pa
        n = katman.selectedFeatureCount() if isinstance(katman, QgsVectorLayer) else 0
        self.chk_secili.setText(f"Yalnız seçili nesneler ({n})" if n else "Yalnız seçili nesneler (seçim yok: hepsi)")
        self.chk_secili.setEnabled(n > 0)
        self.chk_secili.setChecked(n > 0)
        if not isinstance(katman, QgsVectorLayer):
            self.lbl_oneri.setText("")
            return
        try:
            oneri = pa.statu_onerisi(katman, katman.selectedFeatureIds() if n else None)
        except Exception:  # öneri yalnız kolaylıktır
            oneri = None
        i = self.cmb_statu.findData(oneri) if oneri else -1
        if i >= 0:
            self.cmb_statu.setCurrentIndex(i)
            self.lbl_oneri.setText(f"Nitelik değerlerinden önerildi: {oneri}")
        else:
            self.lbl_oneri.setText("Nitelik değerlerinde statü adı bulunamadı; listeden seçin (yazarak arayabilirsiniz).")

    def secim(self) -> dict | None:
        """Kullanıcının seçimi ya da None (geçersiz statü)."""
        metin = self.cmb_statu.currentText().strip()
        i = self.cmb_statu.findText(metin, Qt.MatchFlag.MatchFixedString)
        if i < 0:
            return None
        return {"fonksiyon": self.cmb_statu.itemData(i), "kaynak": self.cmb_kaynak.currentLayer(),
                "sadece_secili": self.chk_secili.isChecked(), "birlestir": self.chk_birlestir.isChecked(),
                "kirp": self.chk_kirp.isChecked() and self.chk_kirp.isEnabled()}
