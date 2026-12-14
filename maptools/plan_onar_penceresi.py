# -*- coding: utf-8 -*-
"""Veritabanını onar ve içe aktar penceresi: bir plan GeoPackage'ını güncel eklentinin temiz veritabanına taşır.

Akış: dosya seçilir (projede açık plan kendiliğinden gelir), hedef şema seçilir (dosyanın şeması önerilir),
"Tara" dosyayı okur ve bulguları listeler. "Onar ve içe aktar" seçilen şemanın boş veritabanını kurar, onarılmış
veriyi yazar; isterse eski dosyanın katmanlarını projeden kaldırıp onarılmış planı boş veritabanındaki grup ve
katman adlarıyla yükler ve yol ağını akslardan yeniden kurar. Kaynak dosyaya dokunulmaz.
"""
from __future__ import annotations

import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
)

from ..core.plan_denetimi import HATA, UYARI
from ..core.plan_birlestir import DUZELTILDI
from ..core.plan_onar import (kaydedilmemis_var, onar, onarilmis_plani_yukle, onarim_cikti_yolu, sema_adi,
                              tara_onar)
from .plan_birlestir_penceresi import PlanBirlestirPenceresi, _proje_planlari

BASLIK = "Veritabanını onar ve içe aktar"


class PlanOnarPenceresi(PlanBirlestirPenceresi):
    """Birleştirme penceresinin bulgu listesini (doldurma, haritada gösterme, panoya kopyalama) kullanır."""

    def __init__(self, iface=None, parent=None):
        QDialog.__init__(self, parent)
        from ..core.nip_workspace import SCHEMA_BIRLESIK, SCHEMA_MPYY_117
        from ..ui_theme import studio_stylesheet, text_css
        self.iface = iface
        self.tuval = iface.mapCanvas() if iface is not None and hasattr(iface, "mapCanvas") else None
        self.sonuc = None
        self._secili = None
        self._otomatik_cikti = ""
        self._son_kaynak = None
        self.setObjectName("nipRoot")
        self.setStyleSheet(studio_stylesheet())
        self.setWindowTitle(BASLIK)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        aciklama = QLabel(
            "Eski sürümde kurulmuş, elle birleştirilmiş ya da bozulmuş plan dosyasını seçin. Seçilen şemanın boş "
            "veritabanı \"Veritabanını oluştur\" ile aynı biçimde (katalog, formlar, stiller, ölçek) yeniden kurulur "
            "ve plan verisi onarılarak bu veritabanına aktarılır. Kaynak dosyaya dokunulmaz; onarılmış plan yeni "
            "bir dosyaya yazılır ve boş veritabanındaki grup ve katman adlarıyla projeye yüklenir.")
        aciklama.setWordWrap(True)
        aciklama.setStyleSheet(text_css("subtle", "8.5pt"))
        lay.addWidget(aciklama)

        satir = QHBoxLayout()
        satir.addWidget(QLabel("Plan dosyası:"))
        self.kaynak = QLineEdit()
        self.kaynak.setPlaceholderText("C:/Projeler/Plan.gpkg")
        self.kaynak.setToolTip("Onarılacak plan GeoPackage'ı. Projede açıksa kaydedilmemiş düzenlemeler de okunur.")
        self.kaynak.editingFinished.connect(self._kaynak_degisti)
        satir.addWidget(self.kaynak, 1)
        gozat = QPushButton("...")
        gozat.setFixedWidth(32)
        gozat.clicked.connect(self.dosya_sec)
        satir.addWidget(gozat)
        lay.addLayout(satir)

        satir = QHBoxLayout()
        satir.addWidget(QLabel("Veritabanı türü:"))
        self.cmb_sema = QComboBox()
        self.cmb_sema.addItem("Birleşik MPYY (alan, çizgi, nokta; çizim için)", SCHEMA_BIRLESIK)
        self.cmb_sema.addItem("Resmî MPYY 1.1.7 (e-Plan tabloları)", SCHEMA_MPYY_117)
        self.cmb_sema.setToolTip("Onarılmış planın kurulacağı şema. Dosyanın kendi şeması seçili gelir; öteki "
                                 "seçilirse veri o şemaya dönüştürülür.")
        self.cmb_sema.currentIndexChanged.connect(self._sonucu_unut)
        satir.addWidget(self.cmb_sema, 1)
        self.lbl_kaynak_sema = QLabel("")
        self.lbl_kaynak_sema.setStyleSheet(text_css("subtle", "8.5pt"))
        satir.addWidget(self.lbl_kaynak_sema)
        lay.addLayout(satir)

        satir = QHBoxLayout()
        satir.addWidget(QLabel("Onarılmış plan:"))
        self.cikti = QLineEdit()
        self.cikti.setPlaceholderText("C:/Projeler/Plan_onarilmis.gpkg")
        self.cikti.setToolTip("Yazılacak yeni GeoPackage; bu adla dosya varsa yazılmaz.")
        satir.addWidget(self.cikti, 1)
        gozat = QPushButton("...")
        gozat.setFixedWidth(32)
        gozat.clicked.connect(self._cikti_sec)
        satir.addWidget(gozat)
        lay.addLayout(satir)

        self.chk_yukle = QCheckBox("Onarılmış planı projeye yükle")
        self.chk_yukle.setChecked(True)
        self.chk_kaldir = QCheckBox("Eski dosyanın katmanlarını projeden kaldır")
        self.chk_kaldir.setToolTip("Kaydedilmemiş düzenlemeler onarılmış plana aktarılmıştır; eski dosyaya "
                                   "kaydedilmez.")
        self.chk_kaldir.setChecked(True)
        self.chk_onar = QCheckBox("Yükledikten sonra yol ağını onar (platform ve ada kenarları akslardan kurulur)")
        self.chk_onar.setChecked(True)
        for c in (self.chk_kaldir, self.chk_onar):
            self.chk_yukle.toggled.connect(c.setEnabled)
        for c in (self.chk_yukle, self.chk_kaldir, self.chk_onar):
            lay.addWidget(c)

        self.durum = QLabel("Plan dosyasını seçip Tara'ya basın.")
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
        self.btn_tara.setToolTip("Dosyayı okur ve denetler; dosyaya yazmaz.")
        self.btn_tara.clicked.connect(self.tara)
        self.btn_onar = QPushButton("Onar ve içe aktar")
        self.btn_onar.setObjectName("PrimaryButton")
        self.btn_onar.setEnabled(False)
        self.btn_onar.clicked.connect(self.onar)
        self.btn_birlestir = self.btn_onar  # üst sınıfın _sonucu_unut'u bu düğmeyi kapatır
        kopya = QPushButton("Panoya kopyala")
        kopya.setToolTip("Tarama raporunu metin olarak panoya kopyalar.")
        kopya.clicked.connect(self.panoya_kopyala)
        kapat = QPushButton("Kapat")
        kapat.clicked.connect(self.close)
        for d in (self.btn_tara, self.btn_onar, kopya):
            alt.addWidget(d)
        alt.addStretch(1)
        alt.addWidget(kapat)
        lay.addLayout(alt)
        self.resize(900, 600)
        planlar = _proje_planlari()
        if planlar:
            self.kaynak_ayarla(planlar[0])

    # -- dosya ----------------------------------------------------------------
    def kaynak_ayarla(self, yol: str) -> None:
        self.kaynak.setText(yol.replace("\\", "/"))
        self._kaynak_degisti()

    def dosya_sec(self) -> None:
        yol, _ = QFileDialog.getOpenFileName(self, "Onarılacak plan dosyası", self.kaynak.text(), "GeoPackage (*.gpkg)")
        if yol:
            self.kaynak_ayarla(yol)

    def _kaynak_degisti(self) -> None:
        from ..core.nip_workspace import detect_nip_schema
        yol = self.kaynak.text().strip()
        norm = os.path.normcase(os.path.abspath(yol)) if yol else ""
        if norm == self._son_kaynak:
            return  # odak değişti, yol aynı: seçilen şema korunur
        self._son_kaynak = norm
        self.lbl_kaynak_sema.setText("")
        if yol and os.path.isfile(yol):
            try:
                sema = detect_nip_schema(yol)
            except Exception:  # noqa: BLE001 - okunamayan dosyayı tarama bildirir
                sema = None
            i = self.cmb_sema.findData(sema)
            if i >= 0:
                self.cmb_sema.setCurrentIndex(i)
                self.lbl_kaynak_sema.setText(f"dosya: {sema_adi(sema)}")
            # Çıktı adı kullanıcı yazmadıysa kaynağın yanına önerilir.
            if not self.cikti.text().strip() or self.cikti.text().strip() == self._otomatik_cikti:
                self._otomatik_cikti = onarim_cikti_yolu(yol)
                self.cikti.setText(self._otomatik_cikti)
        self._sonucu_unut()

    def hedef_sema(self):
        return self.cmb_sema.currentData()

    # -- tarama ---------------------------------------------------------------
    def tara(self):
        from ..ui_theme import text_css
        yol = self.kaynak.text().strip()
        if not yol:
            QMessageBox.information(self, BASLIK, "Onarılacak plan dosyasını seçin.")
            return None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.sonuc = tara_onar(yol, self.hedef_sema())
        except Exception as exc:  # noqa: BLE001 - öğrenciye açık mesaj
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, BASLIK, f"Taranamadı: {exc}")
            return None
        QApplication.restoreOverrideCursor()
        s = self.sonuc.sayilar()
        if not self.sonuc.birlestirilebilir:
            metin, ton = "Dosya aktarılamıyor: listedeki hatalara bakın.", "bad"
        elif s[HATA]:
            metin, ton = (f"{s[HATA]} hata, {s[UYARI]} uyarı; {s[DUZELTILDI]} sorun düzeltildi. Hatalarla da "
                          "aktarabilirsiniz (onay istenir)."), "bad"
        elif s[UYARI]:
            metin, ton = f"Aktarılabilir: {s[UYARI]} uyarı, {s[DUZELTILDI]} sorun düzeltildi.", "warn"
        else:
            metin, ton = f"Aktarmaya hazır: {s[DUZELTILDI]} sorun düzeltildi.", "ok"
        self.durum.setText(metin)
        self.durum.setStyleSheet(text_css(ton, bold=True))
        self._doldur()
        self.btn_onar.setEnabled(self.sonuc.birlestirilebilir)
        return self.sonuc

    # -- onarım ---------------------------------------------------------------
    def onar(self, onayli: bool | None = None):
        if self.sonuc is None:
            return None
        cikti = self.cikti.text().strip()
        if not cikti:
            QMessageBox.information(self, BASLIK, "Onarılmış planın dosya yolunu yazın.")
            return None
        if not cikti.lower().endswith(".gpkg"):
            cikti += ".gpkg"
        if os.path.exists(cikti) and cikti == self._otomatik_cikti:
            # Önerilen ad önceki onarımda kullanıldı: yeni boş ad.
            self._otomatik_cikti = cikti = onarim_cikti_yolu(self.sonuc.kaynaklar[0].yol)
            self.cikti.setText(cikti)
        if kaydedilmemis_var(self.sonuc.kaynaklar[0].yol):
            # Tara'dan sonra yapılmış düzenlemeler de aktarılsın.
            self.sonuc = tara_onar(self.sonuc.kaynaklar[0].yol, self.hedef_sema())
            self._doldur()
            if not self.sonuc.birlestirilebilir:
                return None
        zorla = False
        if self.sonuc.hata_var:
            if onayli is None:
                yanit = QMessageBox.question(
                    self, "Hatalarla aktar",
                    f"Taramada {self.sonuc.sayilar()[HATA]} hata kaldı (listede kırmızı). Plan bu hatalarla "
                    "aktarılır; hatalar 'Onarım bulguları' katmanında da görünür.\n\nYine de aktarılsın mı?")
                onayli = yanit == QMessageBox.StandardButton.Yes
            if not onayli:
                return None
            zorla = True
        kaynak = self.sonuc.kaynaklar[0].yol
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            sonuc = onar(self.sonuc, cikti, zorla=zorla)
            yuklenen = None
            if self.chk_yukle.isChecked():
                yuklenen = onarilmis_plani_yukle(kaynak, cikti, eskiyi_kaldir=self.chk_kaldir.isChecked(),
                                                 onar_yol=self.chk_onar.isChecked())
        except Exception as exc:  # noqa: BLE001 - öğrenciye açık mesaj
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, BASLIK, f"Aktarılamadı: {exc}")
            return None
        QApplication.restoreOverrideCursor()
        toplam = sum(sonuc["tablolar"].values())
        metin = (f"Onarılmış plan yazıldı: {os.path.basename(cikti)} ({toplam} kayıt, {sema_adi(self.sonuc.sema)}). "
                 f"Rapor: {os.path.basename(sonuc['rapor'])}.")
        yuklenen = yuklenen or {}
        if yuklenen.get("kaldirilan"):
            metin += f" Eski dosyanın {yuklenen['kaldirilan']} katmanı projeden kaldırıldı."
        if yuklenen.get("onar_atlandi"):
            metin += " " + yuklenen["onar_atlandi"]
        yol = yuklenen.get("yol_agi")
        if yol and yol.get("hata"):
            metin += f" Yol ağı kuruldu, {len(yol['hata'])} uyarı: Plan Çiz > Onarım'dan denetleyin."
        self.durum.setText(metin)
        self.btn_onar.setEnabled(False)
        if self.iface is not None:
            self.iface.messageBar().pushSuccess(BASLIK, metin)
        return sonuc


__all__ = ["PlanOnarPenceresi"]
