# -*- coding: utf-8 -*-
"""Meri planı aktarma sihirbazı (Yol Araçları > "Meri planı aktar…").

Dört sekme: 1) kaynak katmanlar ve alanlar, 2) eşleme tablosu (kaynak metin, ada sayısı, ha, kip, hedef;
otomatik eşleme, JSON kaydet/yükle), 3) seçenekler (genişlik tahmini, standart genişlikler, 1. derece eşiği,
varsayılan yoğunluk kademeleri, en küçük parça, hedef: yeni GeoPackage ya da yüklü plan), 4) çalıştır ve
rapor. İş core/meri_aktar.py'dedir; uzun işlem IlerlemePenceresi ile iptal edilebilir.
"""
from __future__ import annotations

import json
import os

from qgis.core import QgsMapLayerProxyModel, QgsProject, QgsSettings
from qgis.gui import QgsFieldComboBox, QgsFileWidget, QgsMapLayerComboBox
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QBrush, QColor
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core import meri_aktar as ma

SECENEK_ANAHTARI = ma.AYAR_ANAHTARI + "secenekler"
SUTUNLAR = ("Kaynak metin", "Ada", "ha", "Kip", "Ada fonksiyonu", "Statü", "Not")
ALAN_TAHMINLERI = {"fonk": ("plan_fonksiyon", "fonksiyon", "plan_fonk", "kullanim", "kullanım"),
                   "yedek": ("nipfonksiyon", "nip_fonksiyon", "fonksiyon2", "aciklama"),
                   "adano": ("adano", "ada_no", "adano_", "AdaNo")}


def _tahmin(katman, adlar) -> str:
    if katman is None:
        return ""
    var = {f.name().lower(): f.name() for f in katman.fields()}
    return next((var[a.lower()] for a in adlar if a.lower() in var), "")


class MeriAktarPenceresi(QDialog):
    """Meri plan aktarma sihirbazı. ``iface`` verilirse sonuç projeye yüklenince harita ona yaklaşır."""

    def __init__(self, iface=None, parent=None):
        super().__init__(parent)
        from ..ui_theme import studio_stylesheet, text_css
        self.iface = iface
        self.rapor = None
        self._esleme = {}  # anahtar -> kayıt (tablodaki son durum)
        self._ozet_anahtari = None
        self.setWindowTitle("Meri planı birleşik veritabanına aktar")
        self.setStyleSheet(studio_stylesheet())
        self.resize(900, 620)
        kok = QVBoxLayout(self)
        self.sekmeler = QTabWidget()
        kok.addWidget(self.sekmeler)
        self._text_css = text_css
        self.sekmeler.addTab(self._kaynak_sekmesi(), "1. Kaynak")
        self.sekmeler.addTab(self._esleme_sekmesi(), "2. Eşleme")
        self.sekmeler.addTab(self._secenek_sekmesi(), "3. Seçenekler")
        self.sekmeler.addTab(self._calistir_sekmesi(), "4. Çalıştır")
        self.sekmeler.currentChanged.connect(self._sekme_degisti)
        alt = QHBoxLayout()
        self.btn_geri = QPushButton("← Geri")
        self.btn_ileri = QPushButton("İleri →")
        self.btn_kapat = QPushButton("Kapat")
        self.btn_geri.clicked.connect(lambda: self.sekmeler.setCurrentIndex(max(0, self.sekmeler.currentIndex() - 1)))
        self.btn_ileri.clicked.connect(lambda: self.sekmeler.setCurrentIndex(
            min(self.sekmeler.count() - 1, self.sekmeler.currentIndex() + 1)))
        self.btn_kapat.clicked.connect(self.close)
        alt.addWidget(self.btn_geri)
        alt.addWidget(self.btn_ileri)
        alt.addStretch(1)
        alt.addWidget(self.btn_kapat)
        kok.addLayout(alt)
        self._secenekleri_yukle()
        self._ada_degisti()

    # -- 1. kaynak ----------------------------------------------------------
    def _kaynak_sekmesi(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        aciklama = QLabel(
            "Meri planın katmanlarını seçin: imar adaları (fonksiyonu serbest metin), yol aksları (nitelik "
            "gerekmez), plan onama sınırı ve varsa statü katmanları. Kaynak KRS korunur; metrik olmalı.")
        aciklama.setWordWrap(True)
        aciklama.setStyleSheet(self._text_css("subtle", "8.5pt"))
        lay.addWidget(aciklama)
        form = QFormLayout()
        self.cmb_ada = QgsMapLayerComboBox()
        self.cmb_ada.setFilters(QgsMapLayerProxyModel.Filter.PolygonLayer)
        self.cmb_ada.setToolTip("Meri planın imar adası poligonları")
        self.fld_fonk = QgsFieldComboBox()
        self.fld_fonk.setToolTip("Plan kararının yazılı olduğu alan (ör. plan_fonksiyon)")
        self.fld_yedek = QgsFieldComboBox()
        self.fld_yedek.setAllowEmptyFieldName(True)
        self.fld_yedek.setToolTip("Aynı kararın başka yazımı (ör. nipfonksiyon); yoğunluk kademesi ya da daha iyi "
                                  "eşleşme varsa o kullanılır")
        self.fld_adano = QgsFieldComboBox()
        self.fld_adano.setAllowEmptyFieldName(True)
        self.fld_adano.setToolTip("Seçilirse AdaNo bu alandan; seçilmezse adalar numaralanır")
        self.cmb_yol = QgsMapLayerComboBox()
        self.cmb_yol.setFilters(QgsMapLayerProxyModel.Filter.LineLayer)
        self.cmb_yol.setAllowEmptyLayer(True)
        self.cmb_yol.setToolTip("Elle sayısallaştırılmış yol orta aksları (niteliksiz olabilir)")
        self.cmb_sinir = QgsMapLayerComboBox()
        self.cmb_sinir.setFilters(QgsMapLayerProxyModel.Filter.PolygonLayer)
        self.cmb_sinir.setAllowEmptyLayer(True)
        self.cmb_sinir.setToolTip("Plan onama sınırı; PlanSiniri olarak yazılır, dışı atılır")
        form.addRow("İmar adaları", self.cmb_ada)
        form.addRow("Fonksiyon alanı", self.fld_fonk)
        form.addRow("Yedek fonksiyon alanı", self.fld_yedek)
        form.addRow("Ada numarası alanı", self.fld_adano)
        form.addRow("Yol aksları", self.cmb_yol)
        form.addRow("Plan onama sınırı", self.cmb_sinir)
        lay.addLayout(form)
        baslik = QLabel("Ek statü katmanları (her biri bir statüyle)")
        baslik.setStyleSheet(self._text_css(bold=True))
        lay.addWidget(baslik)
        satir = QHBoxLayout()
        self.cmb_statu_katman = QgsMapLayerComboBox()
        self.cmb_statu_katman.setFilters(QgsMapLayerProxyModel.Filter.PolygonLayer)
        self.cmb_statu_fonk = QComboBox()
        self.cmb_statu_fonk.addItems(ma.katalog()["statu"])
        btn_ekle = QPushButton("Ekle")
        btn_sil = QPushButton("Sil")
        btn_ekle.clicked.connect(self._statu_ekle)
        btn_sil.clicked.connect(lambda: self.tbl_statu.removeRow(self.tbl_statu.currentRow()))
        satir.addWidget(self.cmb_statu_katman, 2)
        satir.addWidget(self.cmb_statu_fonk, 3)
        satir.addWidget(btn_ekle)
        satir.addWidget(btn_sil)
        lay.addLayout(satir)
        self.tbl_statu = QTableWidget(0, 2)
        self.tbl_statu.setHorizontalHeaderLabels(["Katman", "Statü"])
        self.tbl_statu.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_statu.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_statu.setMaximumHeight(120)
        lay.addWidget(self.tbl_statu)
        lay.addStretch(1)
        self.cmb_ada.layerChanged.connect(self._ada_degisti)
        return w

    def _ada_degisti(self, *_):
        k = self.cmb_ada.currentLayer()
        for cmb, anahtar_ in ((self.fld_fonk, "fonk"), (self.fld_yedek, "yedek"), (self.fld_adano, "adano")):
            cmb.setLayer(k)
            cmb.setField(_tahmin(k, ALAN_TAHMINLERI[anahtar_]))

    def _statu_ekle(self):
        k = self.cmb_statu_katman.currentLayer()
        if k is None:
            return
        n = self.tbl_statu.rowCount()
        self.tbl_statu.insertRow(n)
        oge = QTableWidgetItem(k.name())
        oge.setData(Qt.ItemDataRole.UserRole, k.id())
        self.tbl_statu.setItem(n, 0, oge)
        self.tbl_statu.setItem(n, 1, QTableWidgetItem(self.cmb_statu_fonk.currentText()))

    def statu_katmanlari(self) -> list:
        out = []
        for n in range(self.tbl_statu.rowCount()):
            k = QgsProject.instance().mapLayer(self.tbl_statu.item(n, 0).data(Qt.ItemDataRole.UserRole))
            if k is not None:
                out.append((k, self.tbl_statu.item(n, 1).text()))
        return out

    # -- 2. eşleme ----------------------------------------------------------
    def _esleme_sekmesi(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        aciklama = QLabel(
            "Her kaynak metnin planda neye dönüşeceği. Kip: Ada (kullanım), Statü (ör. önlemli alan), Ada + statü "
            "(ör. OSB: sanayi alanı ve OSB statüsü), Atla, Fonksiyonsuz ada. Eşleşmeyen metinler sarıdır. Tabloyu "
            "kaydedip stüdyoda herkesle paylaşabilirsiniz; son tablo hatırlanır.")
        aciklama.setWordWrap(True)
        aciklama.setStyleSheet(self._text_css("subtle", "8.5pt"))
        lay.addWidget(aciklama)
        dugmeler = QHBoxLayout()
        self.btn_otomatik = QPushButton("Otomatik eşle")
        self.btn_otomatik.setToolTip("Tabloyu baştan otomatik eşler (elle yaptığınız değişiklikler silinir)")
        self.btn_kaydet = QPushButton("JSON kaydet…")
        self.btn_yukle = QPushButton("JSON yükle…")
        self.btn_otomatik.clicked.connect(lambda: self.tabloyu_doldur(otomatik=True))
        self.btn_kaydet.clicked.connect(self._json_kaydet)
        self.btn_yukle.clicked.connect(self._json_yukle)
        for b in (self.btn_otomatik, self.btn_kaydet, self.btn_yukle):
            dugmeler.addWidget(b)
        dugmeler.addStretch(1)
        lay.addLayout(dugmeler)
        self.tbl = QTableWidget(0, len(SUTUNLAR))
        self.tbl.setHorizontalHeaderLabels(SUTUNLAR)
        bas = self.tbl.horizontalHeader()
        bas.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        bas.setStretchLastSection(True)
        self.tbl.setColumnWidth(0, 230)
        self.tbl.setColumnWidth(1, 45)
        self.tbl.setColumnWidth(2, 60)
        self.tbl.setColumnWidth(3, 120)
        self.tbl.setColumnWidth(4, 260)
        self.tbl.setColumnWidth(5, 170)
        lay.addWidget(self.tbl, 1)
        self.lbl_esleme = QLabel("")
        self.lbl_esleme.setWordWrap(True)
        lay.addWidget(self.lbl_esleme)
        return w

    def _sekme_degisti(self, i):
        if i == 1:
            anahtar_ = (self.cmb_ada.currentLayer().id() if self.cmb_ada.currentLayer() else None,
                        self.fld_fonk.currentField(), self.fld_yedek.currentField())
            if anahtar_ != self._ozet_anahtari:
                self.tabloyu_doldur()
        self.btn_geri.setEnabled(i > 0)
        self.btn_ileri.setEnabled(i < self.sekmeler.count() - 1)

    def tabloyu_doldur(self, otomatik: bool = False, esleme: dict | None = None):
        """Kaynak özetinden tabloyu kurar. Kayıtlı (son ya da yüklenen) eşleme otomatik eşlemenin üstüne yazılır."""
        k, alan = self.cmb_ada.currentLayer(), self.fld_fonk.currentField()
        self.tbl.setRowCount(0)
        if k is None or not alan:
            self.lbl_esleme.setText("Önce ada katmanını ve fonksiyon alanını seçin.")
            return
        yedek = self.fld_yedek.currentField() or None
        self._ozet_anahtari = (k.id(), alan, self.fld_yedek.currentField())
        ozet = ma.kaynak_ozeti(k, alan, yedek)
        oto = ma.otomatik_esleme(ozet, self.cmb_kademe_mevcut.currentText(), self.cmb_kademe_gelisme.currentText())
        ust = {} if otomatik else (esleme if esleme is not None else {**ma.son_esleme(), **self._esleme})
        kat = ma.katalog()
        self.tbl.setRowCount(len(ozet))
        for n, s in enumerate(ozet):
            kayit = {**oto[s["anahtar"]], **ust.get(s["anahtar"], {})}
            if s["anahtar"] in ust:
                kayit["otomatik"] = False
            self._satir_kur(n, s, kayit, kat)
        self._esleme = self.esleme()
        self._esleme_ozeti()

    def _satir_kur(self, n, s, kayit, kat):
        for sutun, deger in ((0, s["anahtar"]), (1, str(s["ada"])), (2, f"{s['ha']:.2f}")):
            oge = QTableWidgetItem(deger)
            oge.setFlags(oge.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if sutun:
                oge.setTextAlignment(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
            self.tbl.setItem(n, sutun, oge)
        kip = QComboBox()
        for k in ma.KIPLER:
            kip.addItem(ma.KIP_ADLARI[k], k)
        kip.setCurrentIndex(max(0, kip.findData(kayit.get("kip"))))
        self.tbl.setCellWidget(n, 3, kip)
        for sutun, liste, deger in ((4, kat["ada"], kayit.get("hedef")), (5, kat["statu"], kayit.get("statu"))):
            c = QComboBox()
            c.setEditable(True)
            c.addItem("")
            c.addItems(liste)
            tamamla = QCompleter(liste, c)
            tamamla.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            tamamla.setFilterMode(Qt.MatchFlag.MatchContains)
            c.setCompleter(tamamla)
            c.setCurrentText(deger or "")
            c.currentTextChanged.connect(self._esleme_ozeti)
            self.tbl.setCellWidget(n, sutun, c)
        notlar = []
        if kayit.get("eslesmedi") and kayit.get("otomatik", True):
            notlar.append("eşleşmedi")
        if kayit.get("yogunluk_varsayilan"):
            notlar.append("yoğunluk varsayılan")
        if kayit.get("gerekce"):
            notlar.append(kayit["gerekce"])
        oge = QTableWidgetItem("; ".join(notlar))
        oge.setToolTip(oge.text())
        oge.setFlags(oge.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.tbl.setItem(n, 6, oge)
        if kayit.get("eslesmedi") and kayit.get("otomatik", True):
            from ..ui_theme import hex_colors
            renk = QBrush(QColor(hex_colors().get("warn", "#f59e0b")).lighter(170))
            for sutun in (0, 1, 2, 6):
                self.tbl.item(n, sutun).setBackground(renk)
        kip.currentIndexChanged.connect(self._esleme_ozeti)

    def esleme(self) -> dict:
        """Tablodaki eşleme: {anahtar: {kip, hedef, statu}}."""
        out = {}
        for n in range(self.tbl.rowCount()):
            k = self.tbl.item(n, 0).text()
            kip = self.tbl.cellWidget(n, 3).currentData()
            hedef = self.tbl.cellWidget(n, 4).currentText().strip() or None
            statu = self.tbl.cellWidget(n, 5).currentText().strip() or None
            out[k] = {"kip": kip, "hedef": hedef if kip in (ma.KIP_ADA, ma.KIP_ADA_STATU) else None,
                      "statu": statu if kip in (ma.KIP_STATU, ma.KIP_ADA_STATU) else None}
        return out

    def _esleme_ozeti(self, *_):
        e = self.esleme()
        hatalar = ma.esleme_dogrula(e)
        eslesmeyen = sum(1 for n in range(self.tbl.rowCount()) if "eşleşmedi" in (self.tbl.item(n, 6).text() or ""))
        metin = f"{len(e)} kaynak metin; {eslesmeyen} otomatik eşleşmedi."
        if hatalar:
            metin += " Düzeltilecek: " + "; ".join(hatalar[:3])
            self.lbl_esleme.setStyleSheet(self._text_css("bad"))
        else:
            self.lbl_esleme.setStyleSheet(self._text_css("subtle"))
        self.lbl_esleme.setText(metin)

    def _json_kaydet(self):
        yol, _f = QFileDialog.getSaveFileName(self, "Eşleme tablosunu kaydet", "meri_esleme.json", "JSON (*.json)")
        if yol:
            ma.esleme_kaydet(yol, self.esleme())

    def _json_yukle(self):
        yol, _f = QFileDialog.getOpenFileName(self, "Eşleme tablosunu yükle", "", "JSON (*.json)")
        if not yol:
            return
        try:
            e = ma.esleme_yukle(yol)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Eşleme tablosu", str(exc))
            return
        self.tabloyu_doldur(esleme=e)

    # -- 3. seçenekler ------------------------------------------------------
    def _sayi(self, deger, en_az, en_cok, adim=1.0, ondalik=1, birim=" m"):
        s = QDoubleSpinBox()
        s.setRange(en_az, en_cok)
        s.setDecimals(ondalik)
        s.setSingleStep(adim)
        s.setSuffix(birim)
        s.setValue(deger)
        return s

    def _secenek_sekmesi(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        form = QFormLayout()
        self.txt_genislikler = QLineEdit(", ".join(str(x) for x in ma.STANDART_GENISLIKLER))
        self.txt_genislikler.setToolTip("Ölçülen genişlik en yakın standart genişliğe yuvarlanır (en az listenin en "
                                        "küçüğü)")
        self.spn_esik = self._sayi(20.0, 7.0, 100.0)
        self.spn_esik.setToolTip("Bu genişlik ve üstü 1. derece yol (refüjlü); altı 2. derece yol")
        self.spn_refuj = self._sayi(2.0, 0.0, 20.0, 0.5)
        self.spn_varsayilan = self._sayi(10.0, 5.0, 60.0)
        self.spn_varsayilan.setToolTip("Adalar arası boşluk ölçülemeyen yolun genişliği")
        self.spn_aralik = self._sayi(20.0, 5.0, 200.0)
        self.spn_isin = self._sayi(60.0, 10.0, 200.0)
        self.spn_uzatma = self._sayi(5.0, 0.0, 50.0, 0.5)
        self.spn_uzatma.setToolTip("Bir aksa bu kadar kala duran yol ucu aksa uzatılır; kesişimi bu kadar geçen kısa "
                                   "taşma kırpılır (0,5 m içindeki uç doğrudan birleştirilir)")
        self.cmb_kademe_mevcut = QComboBox()
        self.cmb_kademe_gelisme = QComboBox()
        for c in (self.cmb_kademe_mevcut, self.cmb_kademe_gelisme):
            c.addItems(ma.KADEMELER)
            c.setCurrentText("DÜŞÜK")
            c.setToolTip("Kaynak metinde yoğunluk yoksa kullanılan kademe; raporda uyarılır")
        self.spn_parca = self._sayi(200.0, 0.0, 10000.0, 50.0, 0, " m²")
        self.spn_parca.setToolTip("Blok meri sınırlarından bölünürken bundan küçük parça komşusuna katılır")
        self.spn_pay = self._sayi(90.0, 50.0, 100.0, 1.0, 0, " %")
        self.spn_pay.setToolTip("Tek kullanım bloğun bu kadarını kaplıyorsa blok bütünüyle onun olur")
        self.cmb_oncelik = QComboBox()
        self.cmb_oncelik.addItem("Daha çok alanı dolu olan", "dolu")
        self.cmb_oncelik.addItem("İlk çizilen (fid)", "ilk")
        self.cmb_oncelik.setToolTip("Kopya adalardan hangisi kalsın")
        self.chk_sinirda_kes = QCheckBox("Yolları plan sınırında kes")
        self.chk_sinirda_kes.setChecked(True)
        self.chk_numarala = QCheckBox("Numarası olmayan adaları numarala")
        self.chk_numarala.setChecked(True)
        form.addRow("Standart genişlikler (m)", self.txt_genislikler)
        form.addRow("1. derece yol eşiği", self.spn_esik)
        form.addRow("1. derece yol refüjü", self.spn_refuj)
        form.addRow("Ölçülemeyen yol genişliği", self.spn_varsayilan)
        form.addRow("Ölçüm istasyon aralığı", self.spn_aralik)
        form.addRow("En uzun ölçüm ışını", self.spn_isin)
        form.addRow("Yol ucu uzatma / taşma", self.spn_uzatma)
        form.addRow("Mevcut konut varsayılan kademe", self.cmb_kademe_mevcut)
        form.addRow("Gelişme konut varsayılan kademe", self.cmb_kademe_gelisme)
        form.addRow("En küçük ada parçası", self.spn_parca)
        form.addRow("Tek fonksiyon payı", self.spn_pay)
        form.addRow("Kopya önceliği", self.cmb_oncelik)
        form.addRow("", self.chk_sinirda_kes)
        form.addRow("", self.chk_numarala)
        lay.addLayout(form)
        baslik = QLabel("Hedef")
        baslik.setStyleSheet(self._text_css(bold=True))
        lay.addWidget(baslik)
        self.rad_yeni = QRadioButton("Yeni birleşik GeoPackage")
        self.rad_yuklu = QRadioButton("Projede yüklü birleşik plan")
        self.rad_yeni.setChecked(True)
        self.fw_hedef = QgsFileWidget()
        self.fw_hedef.setStorageMode(QgsFileWidget.StorageMode.SaveFile)
        self.fw_hedef.setFilter("GeoPackage (*.gpkg)")
        self.chk_ekleme = QCheckBox("Yüklü plan boş değilse meri planı ekle")
        self.chk_yukle = QCheckBox("Sonucu projeye yükle")
        self.chk_yukle.setChecked(True)
        lay.addWidget(self.rad_yeni)
        lay.addWidget(self.fw_hedef)
        lay.addWidget(self.rad_yuklu)
        lay.addWidget(self.chk_ekleme)
        lay.addWidget(self.chk_yukle)
        lay.addStretch(1)
        from ..core.nip_birlesik import birlesik_katman
        self.rad_yuklu.setEnabled(birlesik_katman("alan") is not None)
        return w

    def secenekler(self) -> dict:
        return {"genislikler": self.txt_genislikler.text(), "esik": self.spn_esik.value(),
                "refuj": self.spn_refuj.value(), "varsayilan": self.spn_varsayilan.value(),
                "aralik": self.spn_aralik.value(), "isin": self.spn_isin.value(), "uzatma": self.spn_uzatma.value(),
                "kademe_mevcut": self.cmb_kademe_mevcut.currentText(),
                "kademe_gelisme": self.cmb_kademe_gelisme.currentText(), "parca": self.spn_parca.value(),
                "pay": self.spn_pay.value(), "oncelik": self.cmb_oncelik.currentData(),
                "sinirda_kes": self.chk_sinirda_kes.isChecked(), "numarala": self.chk_numarala.isChecked()}

    def _secenekleri_yukle(self):
        try:
            s = json.loads(QgsSettings().value(SECENEK_ANAHTARI, "", type=str) or "{}")
        except ValueError:
            s = {}
        if not isinstance(s, dict):
            return
        for anahtar_, spn in (("esik", self.spn_esik), ("refuj", self.spn_refuj), ("varsayilan", self.spn_varsayilan),
                              ("aralik", self.spn_aralik), ("isin", self.spn_isin), ("uzatma", self.spn_uzatma),
                              ("parca", self.spn_parca), ("pay", self.spn_pay)):
            if isinstance(s.get(anahtar_), (int, float)):
                spn.setValue(float(s[anahtar_]))
        if s.get("genislikler"):
            self.txt_genislikler.setText(str(s["genislikler"]))
        for anahtar_, c in (("kademe_mevcut", self.cmb_kademe_mevcut), ("kademe_gelisme", self.cmb_kademe_gelisme)):
            if s.get(anahtar_) in ma.KADEMELER:
                c.setCurrentText(s[anahtar_])
        i = self.cmb_oncelik.findData(s.get("oncelik"))
        if i >= 0:
            self.cmb_oncelik.setCurrentIndex(i)
        for anahtar_, chk in (("sinirda_kes", self.chk_sinirda_kes), ("numarala", self.chk_numarala)):
            if isinstance(s.get(anahtar_), bool):
                chk.setChecked(s[anahtar_])

    # -- 4. çalıştır --------------------------------------------------------
    def _calistir_sekmesi(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        aciklama = QLabel(
            "Aktarım: adalar temizlenir, yol genişlikleri adalar arası boşluktan tahmin edilir, platform, kavşak, "
            "ada kenarı ve bloklar Plan Çiz'in yol motoruyla kurulur, bloklar meri fonksiyonlarını alır, statüler "
            "statü olarak yazılır. Büyük planda birkaç dakika sürebilir; iptal edilirse yarım veritabanı kalmaz. "
            "Sonra Plan Çiz > Planı denetle ile bulguları gözden geçirin.")
        aciklama.setWordWrap(True)
        aciklama.setStyleSheet(self._text_css("subtle", "8.5pt"))
        lay.addWidget(aciklama)
        dugmeler = QHBoxLayout()
        self.btn_aktar = QPushButton("Aktar")
        self.btn_aktar.setObjectName("PrimaryButton")
        self.btn_aktar.clicked.connect(self._aktar_tikla)
        self.btn_csv = QPushButton("Raporu CSV kaydet…")
        self.btn_csv.setEnabled(False)
        self.btn_csv.clicked.connect(self._csv_kaydet)
        dugmeler.addWidget(self.btn_aktar)
        dugmeler.addWidget(self.btn_csv)
        dugmeler.addStretch(1)
        lay.addLayout(dugmeler)
        self.txt_rapor = QPlainTextEdit()
        self.txt_rapor.setReadOnly(True)
        lay.addWidget(self.txt_rapor, 1)
        return w

    def ayarlar(self) -> ma.MeriAyarlari:
        """Pencereden MeriAyarlari; eksikse ValueError."""
        k = self.cmb_ada.currentLayer()
        if k is None or not self.fld_fonk.currentField():
            raise ValueError("Ada katmanını ve fonksiyon alanını seçin.")
        if self.tbl.rowCount() == 0 or self._ozet_anahtari != (k.id(), self.fld_fonk.currentField(),
                                                               self.fld_yedek.currentField()):
            self.tabloyu_doldur()
        esleme = self.esleme()
        hatalar = ma.esleme_dogrula(esleme)
        if hatalar:
            raise ValueError("Eşleme tablosunda hata:\n" + "\n".join(hatalar[:10]))
        try:
            genislikler = tuple(float(x) for x in self.txt_genislikler.text().replace(";", ",").split(",") if x.strip())
        except ValueError as exc:
            raise ValueError("Standart genişlikler sayı listesi olmalı (ör. 7, 10, 12).") from exc
        hedef_gpkg = None
        if self.rad_yeni.isChecked():
            hedef_gpkg = self.fw_hedef.filePath().strip()
            if not hedef_gpkg:
                raise ValueError("Yeni GeoPackage için bir dosya yolu seçin (3. Seçenekler).")
            if not hedef_gpkg.lower().endswith(".gpkg"):
                hedef_gpkg += ".gpkg"
            if os.path.exists(hedef_gpkg):
                raise ValueError(f"Dosya zaten var: {hedef_gpkg}. Başka bir ad seçin.")
        s = self.secenekler()
        return ma.MeriAyarlari(
            k, self.fld_fonk.currentField(), yedek_alan=self.fld_yedek.currentField() or None,
            ada_no_alani=self.fld_adano.currentField() or None, yol_katmani=self.cmb_yol.currentLayer(),
            sinir_katmani=self.cmb_sinir.currentLayer(), statu_katmanlari=self.statu_katmanlari(), esleme=esleme,
            hedef_gpkg=hedef_gpkg, hedef_proje=None if hedef_gpkg else QgsProject.instance(),
            ekleme_onayli=self.chk_ekleme.isChecked(), kademe_mevcut=s["kademe_mevcut"],
            kademe_gelisme=s["kademe_gelisme"], kopya_onceligi=s["oncelik"],
            standart_genislikler=genislikler or ma.STANDART_GENISLIKLER, birinci_derece_esigi=s["esik"],
            birinci_derece_refuj=s["refuj"], varsayilan_genislik=s["varsayilan"], istasyon_araligi=s["aralik"],
            en_cok_isin=s["isin"], uc_uzatma=s["uzatma"], sinirda_kes=s["sinirda_kes"],
            tek_fonksiyon_payi=s["pay"] / 100.0, en_kucuk_parca=s["parca"], numarala=s["numarala"])

    def aktar(self, ilerleme_penceresi: bool = True) -> dict:
        """Aktarımı çalıştırır, raporu gösterir; sonuç projeye yüklenir (seçiliyse). Dönüş: rapor."""
        from ..core.mpyy_road import IslemIptal
        from .yol_agi_izleyici import IlerlemePenceresi
        ayar = self.ayarlar()
        QgsSettings().setValue(SECENEK_ANAHTARI, json.dumps(self.secenekler(), ensure_ascii=False))
        ma.son_eslemeyi_kaydet(ayar.esleme)
        try:
            if ilerleme_penceresi:
                with IlerlemePenceresi("Meri plan aktarılıyor", self):
                    rapor = ma.meri_aktar(ayar)
            else:
                rapor = ma.meri_aktar(ayar)
        except IslemIptal:
            self.txt_rapor.setPlainText("İptal edildi; yarım veritabanı bırakılmadı.")
            raise
        self.rapor = rapor
        self.txt_rapor.setPlainText(ma.rapor_metni(rapor))
        self.btn_csv.setEnabled(True)
        if ayar.hedef_gpkg and self.chk_yukle.isChecked():
            from ..core.nip_workspace import load_nip_layers
            from .yol_agi_izleyici import SINIRDA_KES_OZELLIGI
            katmanlar = load_nip_layers(rapor["hedef"], project=QgsProject.instance())
            QgsProject.instance().writeEntry(*SINIRDA_KES_OZELLIGI, bool(ayar.sinirda_kes))
            if self.iface is not None:
                alan = next((k for k in katmanlar.values() if k.name() == "Alanlar"), None)
                if alan is not None:
                    self.iface.mapCanvas().setExtent(alan.extent())
                    self.iface.mapCanvas().refresh()
        return rapor

    def _aktar_tikla(self):
        from ..core.mpyy_road import IslemIptal
        try:
            self.aktar()
        except IslemIptal:
            return
        except (ValueError, FileExistsError, RuntimeError) as exc:
            QMessageBox.warning(self, "Meri plan aktarımı", str(exc))

    def _csv_kaydet(self):
        if self.rapor is None:
            return
        yol, _f = QFileDialog.getSaveFileName(self, "Aktarım raporu", "meri_aktarim_raporu.csv", "CSV (*.csv)")
        if yol:
            ma.rapor_csv(yol, self.rapor)


def meri_aktar_penceresi_ac(iface=None, parent=None) -> MeriAktarPenceresi:
    """Sihirbazı modsuz açar (harita incelenebilir). Çağıran pencereyi bir değişkende tutmalıdır."""
    p = MeriAktarPenceresi(iface, parent)
    p.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    p.show()
    return p
