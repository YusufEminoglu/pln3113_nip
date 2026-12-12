# -*- coding: utf-8 -*-
"""Planları birleştir penceresi: ayrı dosyalarda çizilmiş planları tarayıp tek plan GeoPackage'ında toplar.

Akış: dosyalar eklenir (listedeki sıra önceliktir: çakışmada üstteki dosyanın nesnesi kalır), "Tara" bütün
dosyaları okur ve bulguları listeler (hata, uyarı, düzeltildi, not). "Birleştir" yeni dosyayı yazar; taramada
hata kaldıysa öğrenciden onay ister. İsteğe bağlı olarak birleşik plan projeye yüklenir ve yol ağı dikişlerde
akslardan yeniden kurulur (Yol Ağını Onar). Satır seçilince harita bulgunun yerine yaklaşır.
"""
from __future__ import annotations

import os

from qgis.core import QgsProject
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QBrush, QColor
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..core.plan_birlestir import DUZELTILDI, SEVIYE_ADI, Ayarlar, birlesik_plani_yukle, birlestir, rapor_metni, tara
from ..core.plan_denetimi import HATA, NOT, UYARI
from .denetim_penceresi import bulguyu_goster, seviye_simgesi

SEVIYE_TONU = {HATA: "bad", UYARI: "warn", DUZELTILDI: "ok", NOT: "info"}
SATIR_ROLU = Qt.ItemDataRole.UserRole


def _proje_planlari(project=None) -> list:
    """Projede yüklü plan GeoPackage'ları (birleşik alan katmanı ya da resmî Yolorta)."""
    from ..core.plan_surumu import plan_gpkg
    yol = plan_gpkg(project or QgsProject.instance())
    return [yol] if yol else []


class PlanBirlestirPenceresi(QDialog):
    def __init__(self, iface=None, parent=None):
        super().__init__(parent)
        from ..ui_theme import studio_stylesheet, text_css
        self.iface = iface
        self.tuval = iface.mapCanvas() if iface is not None and hasattr(iface, "mapCanvas") else None
        self.sonuc = None
        self._secili = None
        self.setObjectName("nipRoot")
        self.setStyleSheet(studio_stylesheet())
        self.setWindowTitle("Planları birleştir")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        aciklama = QLabel(
            "Aynı veritabanı türünde (birleşik ya da resmî MPYY) ayrı ayrı çizilmiş plan dosyalarını seçin. Önce "
            "bütün dosyalar taranır: düzeltilebilen sorunlar düzeltilir, düzeltilemeyenler listelenir. Kaynak "
            "dosyalara dokunulmaz; birleşik plan yeni bir dosyaya yazılır. Listedeki sıra önceliktir: iki dosya "
            "aynı yerde çakışırsa üstteki dosyanın nesnesi kalır. QGIS'in Vektör katmanlarını birleştir aracıyla "
            "toplanmış tek dosyayı da ekleyebilirsiniz: parçaları ayrı dosya gibi taranır ve onarılır.")
        aciklama.setWordWrap(True)
        aciklama.setStyleSheet(text_css("subtle", "8.5pt"))
        lay.addWidget(aciklama)

        ust = QHBoxLayout()
        self.liste = QListWidget()
        self.liste.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.liste.setToolTip("Birleştirilecek plan dosyaları; üstteki önceliklidir.")
        self.liste.setMinimumHeight(110)
        ust.addWidget(self.liste, 1)
        dugmeler = QVBoxLayout()
        for metin, ipucu, yuva in (
                ("Dosya ekle…", "Bir ya da birden çok plan GeoPackage'ı seçin.", self.dosya_ekle),
                ("Projedeki planı ekle", "Projede yüklü planı ekler (kaydedilmemiş düzenlemeler dahil okunur).",
                 self.proje_planini_ekle),
                ("Yukarı", "Seçili dosyanın önceliğini artırır.", lambda: self._tasi(-1)),
                ("Aşağı", "Seçili dosyanın önceliğini azaltır.", lambda: self._tasi(1)),
                ("Çıkar", "Seçili dosyaları listeden çıkarır.", self._cikar)):
            d = QPushButton(metin)
            d.setToolTip(ipucu)
            d.clicked.connect(yuva)
            dugmeler.addWidget(d)
        dugmeler.addStretch(1)
        ust.addLayout(dugmeler)
        lay.addLayout(ust)

        cikti = QHBoxLayout()
        cikti.addWidget(QLabel("Birleşik plan:"))
        self.cikti = QLineEdit()
        self.cikti.setPlaceholderText("C:/Projeler/Birlesik_Plan.gpkg")
        self.cikti.setToolTip("Yazılacak yeni GeoPackage; bu adla dosya varsa yazılmaz.")
        cikti.addWidget(self.cikti, 1)
        gozat = QPushButton("...")
        gozat.setFixedWidth(32)
        gozat.clicked.connect(self._cikti_sec)
        cikti.addWidget(gozat)
        lay.addLayout(cikti)

        self.chk_uc = QCheckBox("Dikişte açık aks uçlarını öteki dosyanın aksına bağla")
        self.chk_uc.setToolTip("Uç, öteki dosyanın aksına yakalama mesafesindeyse (1/5.000'de 2 m, ölçekle "
                               "büyür) aksa taşınır.")
        self.chk_uc.setChecked(True)
        self.chk_kes = QCheckBox("Çakışan adayı öncelikli dosyaya göre kes")
        self.chk_kes.setToolTip("Kapalıysa iki dosyanın üst üste binen adaları hata olarak listelenir.")
        self.chk_sinir = QCheckBox("Plan sınırlarını tek sınırda birleştir")
        self.chk_sinir.setChecked(True)
        self.chk_yukle = QCheckBox("Birleşik planı projeye yükle")
        self.chk_yukle.setChecked(True)
        self.chk_onar = QCheckBox("Yükledikten sonra yol ağını onar (platform ve ada kenarları akslardan kurulur)")
        self.chk_onar.setChecked(True)
        self.chk_yukle.toggled.connect(self.chk_onar.setEnabled)
        yakala = QHBoxLayout()
        yakala.setContentsMargins(22, 0, 0, 0)
        yakala.addWidget(QLabel("Yakalama mesafesi:"))
        self.yakalama = QDoubleSpinBox()
        self.yakalama.setRange(0.0, 50.0)
        self.yakalama.setDecimals(1)
        self.yakalama.setSingleStep(1.0)
        self.yakalama.setSuffix(" m")
        self.yakalama.setSpecialValueText("ölçeğe göre")
        self.yakalama.setValue(0.0)
        self.yakalama.setToolTip("Açık aks ucunun öteki dosyanın aksına taşındığı en büyük uzaklık. Ölçeğe göre: "
                                 "1/5.000'de 2 m. Öğrenciler ada kenarına yakalayıp aks çizdiyse açıklık 7-10 m "
                                 "olabilir; büyük değer bilerek bırakılmış çıkmaz yolu da bağlar, Dikiş bulgularına "
                                 "bakın.")
        yakala.addWidget(self.yakalama)
        yakala.addStretch(1)
        self.chk_uc.toggled.connect(self.yakalama.setEnabled)
        for c in (self.chk_uc, self.chk_kes, self.chk_sinir, self.chk_yukle, self.chk_onar):
            lay.addWidget(c)
            if c is self.chk_uc:
                lay.addLayout(yakala)
        for c in (self.chk_uc, self.chk_kes, self.chk_sinir):
            c.toggled.connect(self._sonucu_unut)
        self.yakalama.valueChanged.connect(self._sonucu_unut)

        self.durum = QLabel("Dosyaları ekleyip Tara'ya basın.")
        self.durum.setWordWrap(True)
        self.durum.setStyleSheet(text_css(bold=True))
        lay.addWidget(self.durum)

        self.tablo = QTableWidget(0, 4)
        self.tablo.setHorizontalHeaderLabels(["Seviye", "Tür", "Dosya / tablo", "Açıklama"])
        self.tablo.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tablo.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tablo.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tablo.setWordWrap(True)
        self.tablo.verticalHeader().setVisible(False)
        bas = self.tablo.horizontalHeader()
        for i in range(3):
            bas.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        bas.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tablo.itemSelectionChanged.connect(self._secildi)
        lay.addWidget(self.tablo, 1)

        alt = QHBoxLayout()
        self.btn_tara = QPushButton("Tara")
        self.btn_tara.setObjectName("SecondaryButton")
        self.btn_tara.setToolTip("Bütün dosyaları okur ve denetler; dosyalara yazmaz.")
        self.btn_tara.clicked.connect(self.tara)
        self.btn_birlestir = QPushButton("Birleştir")
        self.btn_birlestir.setObjectName("PrimaryButton")
        self.btn_birlestir.setEnabled(False)
        self.btn_birlestir.clicked.connect(self.birlestir)
        kopya = QPushButton("Panoya kopyala")
        kopya.setToolTip("Tarama raporunu metin olarak panoya kopyalar.")
        kopya.clicked.connect(self.panoya_kopyala)
        kapat = QPushButton("Kapat")
        kapat.clicked.connect(self.close)
        alt.addWidget(self.btn_tara)
        alt.addWidget(self.btn_birlestir)
        alt.addWidget(kopya)
        alt.addStretch(1)
        alt.addWidget(kapat)
        lay.addLayout(alt)
        self.resize(900, 640)
        for yol in _proje_planlari():
            self._ekle(yol)

    # -- dosyalar ------------------------------------------------------------
    def dosyalar(self) -> list:
        return [self.liste.item(i).data(SATIR_ROLU) for i in range(self.liste.count())]

    def _ekle(self, yol: str) -> None:
        norm = os.path.normcase(os.path.abspath(yol))
        if any(os.path.normcase(os.path.abspath(y)) == norm for y in self.dosyalar()):
            return
        from qgis.PyQt.QtWidgets import QListWidgetItem
        oge = QListWidgetItem(os.path.basename(yol))
        oge.setToolTip(yol)
        oge.setData(SATIR_ROLU, yol)
        self.liste.addItem(oge)
        if not self.cikti.text().strip():
            self.cikti.setText(os.path.join(os.path.dirname(yol), "Birlesik_Plan.gpkg").replace("\\", "/"))
        self._sonucu_unut()

    def dosya_ekle(self) -> None:
        yollar, _ = QFileDialog.getOpenFileNames(self, "Plan dosyalarını seçin", "", "GeoPackage (*.gpkg)")
        for yol in yollar:
            self._ekle(yol)

    def proje_planini_ekle(self) -> None:
        planlar = _proje_planlari()
        if not planlar:
            QMessageBox.information(self, "Planları birleştir", "Projede yüklü plan veritabanı yok.")
        for yol in planlar:
            self._ekle(yol)

    def _tasi(self, yon: int) -> None:
        satir = self.liste.currentRow()
        hedef = satir + yon
        if satir < 0 or not (0 <= hedef < self.liste.count()):
            return
        oge = self.liste.takeItem(satir)
        self.liste.insertItem(hedef, oge)
        self.liste.setCurrentRow(hedef)
        self._sonucu_unut()

    def _cikar(self) -> None:
        for oge in self.liste.selectedItems():
            self.liste.takeItem(self.liste.row(oge))
        self._sonucu_unut()

    def _cikti_sec(self) -> None:
        yol, _ = QFileDialog.getSaveFileName(self, "Birleşik plan", self.cikti.text(), "GeoPackage (*.gpkg)")
        if yol:
            self.cikti.setText(yol if yol.lower().endswith(".gpkg") else yol + ".gpkg")

    def ayarlar(self) -> Ayarlar:
        return Ayarlar(uclari_yakala=self.chk_uc.isChecked(), ada_cakismasini_kes=self.chk_kes.isChecked(),
                       plan_sinirlarini_birlestir=self.chk_sinir.isChecked(),
                       yakalama=self.yakalama.value() or None)

    def _sonucu_unut(self, *_):
        """Liste ya da seçenek değişti: eski tarama geçersizdir, yeniden taranmadan birleştirilmez."""
        if self.sonuc is not None:
            self.durum.setText("Liste ya da seçenekler değişti; yeniden tarayın.")
        self.sonuc = None
        self.btn_birlestir.setEnabled(False)

    # -- tarama ---------------------------------------------------------------
    def tara(self):
        from ..ui_theme import text_css
        yollar = self.dosyalar()
        if not yollar:
            QMessageBox.information(self, "Planları birleştir", "Birleştirmek için plan dosyalarını ekleyin (iki ya "
                                    "da daha çok dosya, ya da QGIS ile elle birleştirilmiş tek dosya).")
            return None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.sonuc = tara(yollar, self.ayarlar())
        except Exception as exc:  # noqa: BLE001 - öğrenciye açık mesaj
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Planları birleştir", f"Taranamadı: {exc}")
            return None
        QApplication.restoreOverrideCursor()
        s = self.sonuc.sayilar()
        if not self.sonuc.birlestirilebilir:
            metin, ton = "Birleştirilecek dosya kalmadı: hataları giderin.", "bad"
        elif s[HATA]:
            metin, ton = (f"{s[HATA]} hata, {s[UYARI]} uyarı; {s[DUZELTILDI]} sorun düzeltildi. Hatalarla da "
                          "birleştirebilirsiniz (onay istenir), önerilen kaynak dosyalarda düzeltip yeniden "
                          "taramaktır."), "bad"
        elif s[UYARI]:
            metin, ton = f"Birleştirilebilir: {s[UYARI]} uyarı, {s[DUZELTILDI]} sorun düzeltildi.", "warn"
        else:
            metin, ton = f"Birleştirmeye hazır: {s[DUZELTILDI]} sorun düzeltildi.", "ok"
        self.durum.setText(metin)
        self.durum.setStyleSheet(text_css(ton, bold=True))
        self._doldur()
        self.btn_birlestir.setEnabled(self.sonuc.birlestirilebilir)
        return self.sonuc

    def _doldur(self):
        from .denetim_penceresi import _renkler
        renk = _renkler()
        self.tablo.blockSignals(True)
        self.tablo.clearContents()
        bulgular = self.sonuc.bulgular if self.sonuc else []
        self.tablo.setRowCount(len(bulgular))
        for r, b in enumerate(bulgular):
            ton = renk.get(SEVIYE_TONU.get(b["seviye"], "info"), "#555555")
            seviye = QTableWidgetItem(seviye_simgesi(ton), SEVIYE_ADI.get(b["seviye"], b["seviye"]))
            seviye.setForeground(QBrush(QColor(ton)))
            seviye.setData(SATIR_ROLU, r)
            yer = " / ".join(p for p in (b.get("dosya"), b.get("tablo")) if p)
            hucreler = [seviye, QTableWidgetItem(b.get("tur", "")), QTableWidgetItem(yer),
                        QTableWidgetItem(b.get("aciklama", ""))]
            hucreler[3].setToolTip(b.get("aciklama", ""))
            for c, h in enumerate(hucreler):
                self.tablo.setItem(r, c, h)
        self.tablo.blockSignals(False)
        self.tablo.resizeRowsToContents()

    def _secildi(self):
        satirlar = {i.row() for i in self.tablo.selectedItems()}
        if not satirlar or self.sonuc is None:
            return
        h = self.tablo.item(min(satirlar), 0)
        i = h.data(SATIR_ROLU) if h is not None else None
        if i is None or not (0 <= int(i) < len(self.sonuc.bulgular)):
            return
        b = dict(self.sonuc.bulgular[int(i)])
        b["fidler"], b["fid"] = [], None  # kaynak dosyalar projede değil: yalnız haritada yaklaşılır
        self._secili = bulguyu_goster(b, self.tuval, onceki=self._secili)

    def panoya_kopyala(self) -> str:
        metin = rapor_metni(self.sonuc) if self.sonuc is not None else self.durum.text()
        QApplication.clipboard().setText(metin)
        return metin

    # -- birleştirme ----------------------------------------------------------
    def birlestir(self, onayli: bool | None = None):
        if self.sonuc is None:
            return None
        cikti = self.cikti.text().strip()
        if not cikti:
            QMessageBox.information(self, "Planları birleştir", "Birleşik planın dosya yolunu yazın.")
            return None
        if not cikti.lower().endswith(".gpkg"):
            cikti += ".gpkg"
        zorla = False
        if self.sonuc.hata_var:
            if onayli is None:
                yanit = QMessageBox.question(
                    self, "Hatalarla birleştir",
                    f"Taramada {self.sonuc.sayilar()[HATA]} hata kaldı (listede kırmızı). Birleşik plan bu "
                    "hatalarla yazılır; hatalar birleşik planın 'Birleştirme bulguları' katmanında da görünür.\n\n"
                    "Yine de birleştirilsin mi?")
                onayli = yanit == QMessageBox.StandardButton.Yes
            if not onayli:
                return None
            zorla = True
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            sonuc = birlestir(self.sonuc, cikti, zorla=zorla)
            yuklenen = None
            if self.chk_yukle.isChecked():
                yuklenen = birlesik_plani_yukle(cikti, onar=self.chk_onar.isChecked())
        except Exception as exc:  # noqa: BLE001 - öğrenciye açık mesaj
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Planları birleştir", f"Birleştirilemedi: {exc}")
            return None
        QApplication.restoreOverrideCursor()
        toplam = sum(sonuc["tablolar"].values())
        metin = f"Birleşik plan yazıldı: {os.path.basename(cikti)} ({toplam} kayıt). Rapor: {os.path.basename(sonuc['rapor'])}."
        yol = (yuklenen or {}).get("yol_agi")
        if (yuklenen or {}).get("onar_atlandi"):
            metin += " " + yuklenen["onar_atlandi"]
        if yol and yol.get("hata"):
            metin += f" Yol ağı kuruldu, {len(yol['hata'])} uyarı: Plan Çiz > Onarım'dan denetleyin."
        self.durum.setText(metin)
        self.btn_birlestir.setEnabled(False)
        if self.iface is not None:
            self.iface.messageBar().pushSuccess("Planları birleştir", metin)
        return sonuc


__all__ = ["PlanBirlestirPenceresi"]
