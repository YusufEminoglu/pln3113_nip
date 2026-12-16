# -*- coding: utf-8 -*-
"""Donatı erişimi penceresi: erişim mesafeleri (kaynaklarıyla), nüfus kipi, sonuç tablosu ve katmanlar.

Hesap core/erisim.py'dedir. Mesafeler düzenlenince QgsSettings'e yazılır; "Varsayılanlar" MPYY md. 12
değerlerine döndürür. Hizmet alanı yöntemi (yol tamponu / içbükey zarf / dışbükey zarf) da aynı yerde saklanır
(varsayılan içbükey zarf, İrdeleme gibi). Hesaplanınca erişemeyen konut adaları ve her donatı için üç hizmet alanı
katmanı (birleşik / donatı başına / MPYY etki çapı, İrdeleme ile aynı) "Donatı erişimi" grubuna eklenir.
"""
from __future__ import annotations

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..core import erisim
from ..core.arayuz import sayi

MESAFE_ADLARI = {
    "egitim": "Eğitim (ilkokul kademesi)",
    "egitim_ortaokul": "Eğitim: ortaokul",
    "egitim_lise": "Eğitim: lise",
    "saglik": "Sağlık (aile sağlık merkezi)",
    "acik_yesil": "Açık-yeşil alan",
    "ibadet": "İbadet (semt camisi)",
    "ibadet_kucuk": "İbadet: küçük cami",
    "sosyal_kulturel": "Sosyal-kültürel (varsayım)",
}
NUFUS_ADLARI = (("ust", "Üst nüfus (plan kapasitesi)"), ("orta", "Alt ve üst nüfusun ortalaması"),
                ("alt", "Alt nüfus"))


class ErisimPenceresi(QDialog):
    """``bilanco``: son hesaplanan plan bilançosunu veren işlev (yoksa erişim hesabı bilançoyu kendi kurar)."""

    def __init__(self, iface=None, parent=None, bilanco=None):
        super().__init__(parent)
        from ..ui_theme import studio_stylesheet, text_css
        self.iface = iface
        self.bilanco = bilanco
        self.sonuc = None
        self.setObjectName("nipRoot")
        self.setStyleSheet(studio_stylesheet())
        self.setWindowTitle("Donatı erişimi")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        aciklama = QLabel(
            "Konut adalarından donatı adalarına yol ağı üzerinden yürüme mesafesi (otoyol yürünmez). Sunum endeksi "
            "2SFCA'dır: donatı alanı erişim alanındaki nüfusa bölünür, Ek-2 standardına oranlanır; 1 standardın "
            "karşılandığını gösterir. MPYY md. 12/4: brüt yoğunluğu 100 kişi/ha ve altındaki alanlarda mesafeler "
            "artırılabilir. Turuncu etiketli değer için mevzuatta mesafe yok: varsayımdır (buradan değişir); tablonun "
            "'Mesafe dayanağı' sütunu ve uyarılar bunu belirtir.")
        aciklama.setWordWrap(True)
        aciklama.setStyleSheet(text_css("subtle", "8.5pt"))
        lay.addWidget(aciklama)

        form = QFormLayout()
        form.setSpacing(4)
        self.kutular = {}
        mesafeler = erisim.mesafeleri_oku()
        for anahtar, (_v, kaynak, oneri) in erisim.MESAFELER.items():
            k = QDoubleSpinBox()
            k.setRange(50.0, 10000.0)
            k.setDecimals(0)
            k.setSingleStep(50.0)
            k.setSuffix(" m")
            k.setValue(mesafeler[anahtar])
            k.setToolTip(kaynak + (f" ({erisim.VARSAYIM_NOTU})" if oneri else ""))
            etiket = QLabel(MESAFE_ADLARI.get(anahtar, anahtar) + ":")
            etiket.setToolTip(kaynak)
            if oneri:
                etiket.setStyleSheet(text_css("warn"))
            form.addRow(etiket, k)
            self.kutular[anahtar] = k
        self.cmb_nufus = QComboBox()
        for kod, ad in NUFUS_ADLARI:
            self.cmb_nufus.addItem(ad, kod)
        self.cmb_nufus.setToolTip("Ek-2 donatı alanı plan kapasitesine göre ayrıldığı için varsayılan üst nüfustur.")
        form.addRow(QLabel("Nüfus:"), self.cmb_nufus)
        from ..core.hizmet_alani import TAMPON_M, YONTEMLER
        yontem, tampon = erisim.hizmet_ayari_oku()
        self.cmb_yontem = QComboBox()
        for kod, ad in YONTEMLER:
            self.cmb_yontem.addItem(ad, kod)
        self.cmb_yontem.setCurrentIndex(max(0, self.cmb_yontem.findData(yontem)))
        self.cmb_yontem.setToolTip("Hizmet alanı poligonunun kurulumu (Ağ sayfası 4. İzokron ve İrdeleme ile aynı): "
                                   "yol tamponu, içbükey zarf, dışbükey zarf ya da ağ ızgarası (Valhalla yöntemi, varsayılan). Konut adalarının "
                                   "erişimi ağ mesafesine göre hesaplanır; yöntem yalnız alan katmanlarını değiştirir.")
        form.addRow(QLabel("Hizmet alanı yöntemi:"), self.cmb_yontem)
        self.spn_tampon = QDoubleSpinBox()
        self.spn_tampon.setRange(5.0, 200.0)
        self.spn_tampon.setDecimals(0)
        self.spn_tampon.setSuffix(" m")
        self.spn_tampon.setValue(tampon if tampon > 0 else TAMPON_M)
        self.spn_tampon.setToolTip("Yol tamponu yönteminde yolun iki yanındaki tampon genişliği.")
        form.addRow(QLabel("Yol tamponu:"), self.spn_tampon)
        self.spn_tasma = QDoubleSpinBox()
        self.spn_tasma.setRange(5.0, 300.0)
        self.spn_tasma.setDecimals(0)
        self.spn_tasma.setSuffix(" m")
        self.spn_tasma.setValue(erisim.yoldan_tasma_oku())
        self.spn_tasma.setToolTip("Ağ ızgarası yönteminde hizmet alanının yoldan en çok ne kadar taşacağı "
                                  "(ArcGIS Pro'daki kırpma mesafesi). Varsayılan 50 m.")
        form.addRow(QLabel("Yoldan taşma:"), self.spn_tasma)
        self.cmb_yontem.currentIndexChanged.connect(self._yontem_degisti)
        self._yontem_degisti()
        lay.addLayout(form)

        dugmeler = QHBoxLayout()
        self.btn_varsayilan = QPushButton("Varsayılanlar")
        self.btn_varsayilan.setToolTip("Mesafeleri MPYY md. 12 değerlerine döndürür.")
        self.btn_varsayilan.clicked.connect(self.varsayilanlara_don)
        self.btn_hesapla = QPushButton("Hesapla")
        self.btn_hesapla.setObjectName("PrimaryButton")
        self.btn_hesapla.clicked.connect(self.hesapla)
        dugmeler.addWidget(self.btn_varsayilan)
        dugmeler.addStretch(1)
        dugmeler.addWidget(self.btn_hesapla)
        lay.addLayout(dugmeler)

        self.durum = QLabel("")
        self.durum.setWordWrap(True)
        lay.addWidget(self.durum)
        self.tablo = QTableWidget(0, len(erisim.RAPOR_BASLIKLARI))
        self.tablo.setHorizontalHeaderLabels(list(erisim.RAPOR_BASLIKLARI))
        self.tablo.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tablo.verticalHeader().setVisible(False)
        self.tablo.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        lay.addWidget(self.tablo, 1)
        kaynaklar = QLabel("Kaynaklar: " + " · ".join(k.split(", http")[0] for k in erisim.KAYNAKLAR))
        kaynaklar.setWordWrap(True)
        kaynaklar.setToolTip("\n".join(erisim.KAYNAKLAR))
        kaynaklar.setStyleSheet(text_css("subtle", "8pt"))
        lay.addWidget(kaynaklar)
        self.resize(720, 560)

    def _yontem_degisti(self, *_):
        self.spn_tampon.setEnabled(self.cmb_yontem.currentData() == 0)
        self.spn_tasma.setEnabled(self.cmb_yontem.currentData() == 3)

    def mesafeler(self) -> dict:
        return {k: kutu.value() for k, kutu in self.kutular.items()}

    def varsayilanlara_don(self) -> None:
        for k, v in erisim.varsayilan_mesafeler().items():
            self.kutular[k].setValue(v)

    def hesapla(self):
        mesafeler = self.mesafeler()
        erisim.mesafeleri_yaz(mesafeler)
        yontem, tampon = self.cmb_yontem.currentData(), self.spn_tampon.value()
        erisim.hizmet_ayari_yaz(yontem, tampon)
        tasma = self.spn_tasma.value()
        erisim.yoldan_tasma_yaz(tasma)
        bilanco = None
        if self.bilanco is not None:
            try:
                bilanco = self.bilanco()
            except Exception:  # noqa: BLE001 - bilanço kurulamazsa erişim hesabı kendisi kurar ve hatayı söyler
                bilanco = None
        try:
            self.sonuc = erisim.erisim_hesapla(mesafeler=mesafeler, nufus=self.cmb_nufus.currentData(),
                                               bilanco=bilanco, hizmet_yontemi=yontem, tampon_m=tampon,
                                               yoldan_tasma_m=tasma)
        except ValueError as exc:
            self.sonuc = None
            self.durum.setText(f"Hesaplanamadı: {exc}")
            self.tablo.setRowCount(0)
            return None
        satirlar = erisim.rapor_satirlari(self.sonuc)
        self.tablo.setRowCount(len(satirlar))
        for i, satir in enumerate(satirlar):
            for j, deger in enumerate(satir):
                if isinstance(deger, float):
                    metin = f"{deger:,.2f}".replace(",", " ") if abs(deger) < 100 else f"{deger:,.0f}".replace(",", " ")
                else:
                    metin = "" if deger is None else str(deger)
                oge = QTableWidgetItem(metin)
                if j > 0:
                    oge.setTextAlignment(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
                self.tablo.setItem(i, j, oge)
        katmanlar = erisim.erisim_katmanlari(self.sonuc)
        erisim.projeye_ekle(katmanlar)
        metin = (f"{len(self.sonuc.adalar)} konut adası, {sayi(self.sonuc.toplam_nufus)} kişi; "
                 f"{sayi(self.sonuc.sure_s, 2)} s. Katmanlar '{erisim.GRUP_ADI}' grubuna eklendi. "
                 f"Ek-2 standardı {self.sonuc.grup_etiketi} nüfus grubundan.")
        if self.sonuc.uyarilar:
            metin += "\n⚠ " + " | ".join(self.sonuc.uyarilar)
        self.durum.setText(metin)
        return self.sonuc
