# -*- coding: utf-8 -*-
"""MPYY Yol Çiz enkesit paneli: panele gömülü, kaydırıcılı, canlı enkesit çizimli.

Değerler çizim sırasında da değiştirilebilir; araç profili anında alır ve
haritadaki önizleme güncellenir. Son profil QGIS ayarlarında saklanır.
"""
from __future__ import annotations

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QRectF, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QFont, QPainter, QPen
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from ..core.arayuz import sayi
from ..core.mpyy_road import (
    CEKIC,
    CEKIC_EN_AZ_KOL,
    CEKIC_KOL_YARI_UZUNLUGU,
    DAIRE,
    DONUS_CEBI_TIPLERI,
    IKINCI_DERECE,
    YOL_TIPLERI,
    YolProfili,
)

_AYAR = "pln3113_nip/mpyy_yol/"
_ALANLAR = ("yol_tipi", "serit_sayisi", "serit_genisligi", "refuj", "sol_kaldirim", "sag_kaldirim",
            "tek_yon", "kose_yaricapi", "donus_cebi", "donus_cebi_tipi", "donus_cebi_kol")
_KOL_OTOMATIK = 6.0  # kol genişliği kutusunun "Otomatik" değeri (profilde 0: taşıt yolu, en az 6,1 m)


def kayitli_profil() -> YolProfili:
    """Son kullanılan profil; kayıt yoksa varsayılan (1+1 şerit x 3,50 m, kaldırım 2 m)."""
    ayar = QgsSettings()
    p = YolProfili()
    if not ayar.value(_AYAR + "kayitli", False, type=bool):
        return p
    tipler = {kod for kod, _ in YOL_TIPLERI}
    tip = ayar.value(_AYAR + "yol_tipi", p.yol_tipi)
    cep_tipi = ayar.value(_AYAR + "donus_cebi_tipi", p.donus_cebi_tipi)
    return YolProfili(
        yol_tipi=tip if tip in tipler else p.yol_tipi,
        serit_sayisi=ayar.value(_AYAR + "serit_sayisi", p.serit_sayisi, type=int),
        serit_genisligi=ayar.value(_AYAR + "serit_genisligi", p.serit_genisligi, type=float),
        refuj=ayar.value(_AYAR + "refuj", p.refuj, type=float),
        sol_kaldirim=ayar.value(_AYAR + "sol_kaldirim", p.sol_kaldirim, type=float),
        sag_kaldirim=ayar.value(_AYAR + "sag_kaldirim", p.sag_kaldirim, type=float),
        tek_yon=ayar.value(_AYAR + "tek_yon", p.tek_yon, type=bool),
        kose_yaricapi=ayar.value(_AYAR + "kose_yaricapi", p.kose_yaricapi, type=float),
        donus_cebi=ayar.value(_AYAR + "donus_cebi", p.donus_cebi, type=float),
        donus_cebi_tipi=cep_tipi if cep_tipi in {kod for kod, _ in DONUS_CEBI_TIPLERI} else DAIRE,
        donus_cebi_kol=ayar.value(_AYAR + "donus_cebi_kol", p.donus_cebi_kol, type=float),
    )


def profili_kaydet(p: YolProfili) -> None:
    ayar = QgsSettings()
    ayar.setValue(_AYAR + "kayitli", True)
    for ad in _ALANLAR:
        ayar.setValue(_AYAR + ad, getattr(p, ad))


def olcu_metni(deger) -> str:
    """Enkesit ölçüsü Türkçe ve kısa (arayuz.sayi): 12,5; 12; 3,25. En çok iki ondalık, sondaki sıfırlar
    yazılmaz."""
    metin = sayi(deger, 2)
    return metin.rstrip("0").rstrip(",") if "," in metin else metin


class _TekerlekSecince:
    """Tekerlek yalnız seçili (tıklanmış) denetimde değer değiştirir; seçili değilse panel kayar.

    Paneli tekerlekle kaydırırken imlecin altından geçen kaydırıcı ya da sayı kutusu değeri
    istemeden değiştiriyordu."""

    def _tekerlek_kur(self):
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event):  # noqa: N802
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class Kaydirici(_TekerlekSecince, QSlider):
    """Çubukta tıklanan yere doğrudan giden, metre çizgili kaydırıcı."""

    def __init__(self, *args):
        super().__init__(Qt.Orientation.Horizontal, *args)
        self._tekerlek_kur()
        self.setTickPosition(QSlider.TickPosition.TicksBelow)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.maximum() > self.minimum():
            konum = event.position().x() if hasattr(event, "position") else event.x()
            tutamak = self.style().pixelMetric(QStyle.PixelMetric.PM_SliderLength, None, self)
            deger = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(),
                                                   int(konum - tutamak / 2), max(1, self.width() - tutamak))
            self.setValue(deger)
        super().mousePressEvent(event)


class _OndalikKutu(_TekerlekSecince, QDoubleSpinBox):
    def __init__(self, *args):
        super().__init__(*args)
        self._tekerlek_kur()


class _TamKutu(_TekerlekSecince, QSpinBox):
    def __init__(self, *args):
        super().__init__(*args)
        self._tekerlek_kur()


class OlcuKaydirici(QWidget):
    """Kaydırıcı + sayı kutusu. Kaydırıcı adım adım, kutu hassas değer için; ikisi eşlenir.

    Kutu kaydırıcı aralığının dışına çıkabilir (ör. 5,20 m şerit); kaydırıcı uçta kalır.
    """

    degisti = pyqtSignal(float)

    def __init__(self, en_az, en_cok, adim, kutu_en_cok=None, ondalik=2, birim=" m", parent=None):
        super().__init__(parent)
        self._adim = adim
        self._en_az = en_az
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.kaydirici = Kaydirici()
        self.kaydirici.setRange(0, int(round((en_cok - en_az) / adim)))
        metre = max(1, int(round(1.0 / adim)))
        self.kaydirici.setPageStep(metre)
        # Çizgi her metrede; geniş aralıkta (ör. 0-30 m köşe yarıçapı) her 5 metrede.
        self.kaydirici.setTickInterval(metre * (5 if en_cok - en_az > 15 else 1))
        self.kaydirici.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.kutu = _OndalikKutu()
        self.kutu.setDecimals(ondalik)
        self.kutu.setRange(en_az, kutu_en_cok if kutu_en_cok is not None else en_cok)
        self.kutu.setSingleStep(adim)
        self.kutu.setSuffix(birim)
        self.kutu.setFixedWidth(84)
        self.kutu.setKeyboardTracking(False)
        lay.addWidget(self.kaydirici, 1)
        lay.addWidget(self.kutu)
        self.kaydirici.valueChanged.connect(self._kaydiricidan)
        self.kutu.valueChanged.connect(self._kutudan)

    def deger(self) -> float:
        return self.kutu.value()

    def ayarla(self, deger: float) -> None:
        self.kutu.setValue(deger)

    def _kaydiricidan(self, adim_sayisi):
        deger = round(self._en_az + adim_sayisi * self._adim, 4)
        if abs(deger - self.kutu.value()) > 1e-9:
            self.kutu.setValue(deger)

    def _kutudan(self, deger):
        self.kaydirici.blockSignals(True)
        self.kaydirici.setValue(int(round((deger - self._en_az) / self._adim)))
        self.kaydirici.blockSignals(False)
        self.degisti.emit(deger)


class EnkesitCizimi(QWidget):
    """Yolun enkesiti gerçek oranlarla: kaldırım | şeritler | refüj | şeritler | kaldırım."""

    RENK = {"kaldirim": QColor("#f2dc9b"), "serit": QColor("#a3a7ad"), "refuj": QColor("#8fbf7a")}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.profil = YolProfili()
        self.setMinimumHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def ayarla(self, profil: YolProfili) -> None:
        self.profil = profil
        self.update()

    def bantlar(self):
        """(tür, genişlik, şerit sayısı) soldan sağa."""
        p = self.profil
        out = []
        if p.sol_kaldirim > 0:
            out.append(("kaldirim", p.sol_kaldirim, 0))
        if p.tek_yon:
            out.append(("serit", p.tasit_genisligi, p.serit_sayisi))
        else:
            out.append(("serit", p.serit_sayisi * p.serit_genisligi, p.serit_sayisi))
            if p.refuj > 0:
                out.append(("refuj", p.refuj, 0))
            out.append(("serit", p.serit_sayisi * p.serit_genisligi, p.serit_sayisi))
        if p.sag_kaldirim > 0:
            out.append(("kaldirim", p.sag_kaldirim, 0))
        return out

    def paintEvent(self, _event):
        bantlar = self.bantlar()
        toplam = sum(g for _, g, _ in bantlar)
        if toplam <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        kenar = 4.0
        genislik = self.width() - 2 * kenar
        ust, yukseklik = 4.0, 30.0
        font = QFont(self.font())
        font.setPointSizeF(max(6.5, font.pointSizeF() - 1.5))
        painter.setFont(font)
        x = kenar
        for tur, g, seritler in bantlar:
            w = genislik * g / toplam
            painter.setPen(QPen(QColor("#6b6b6b"), 0.8))
            painter.setBrush(self.RENK[tur])
            painter.drawRect(QRectF(x, ust, w, yukseklik))
            if tur == "serit" and seritler > 1:
                painter.setPen(QPen(QColor("white"), 1.2, Qt.PenStyle.DashLine))
                for i in range(1, seritler):
                    xi = x + w * i / seritler
                    painter.drawLine(int(xi), int(ust + 3), int(xi), int(ust + yukseklik - 3))
            painter.setPen(QColor(self.palette().color(self.foregroundRole())))
            metin = olcu_metni(g)
            if painter.fontMetrics().horizontalAdvance(metin) < w + 4:
                painter.drawText(QRectF(x - 2, ust + yukseklik + 2, w + 4, 16),
                                 int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop), metin)
            x += w
        # Orta aks
        painter.setPen(QPen(QColor("#b3261e"), 1.2, Qt.PenStyle.DashDotLine))
        sol = self.profil.sol_kaldirim
        orta = kenar + genislik * (sol + (toplam - sol - self.profil.sag_kaldirim) / 2.0) / toplam
        painter.drawLine(int(orta), int(ust - 3), int(orta), int(ust + yukseklik + 3))
        painter.end()


class YolProfilPaneli(QWidget):
    """MPYY yol enkesiti; her değişiklikte profilDegisti(YolProfili) yayar."""

    profilDegisti = pyqtSignal(object)

    def __init__(self, profil: YolProfili | None = None, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(6)

        self.cizim = EnkesitCizimi()
        lay.addWidget(self.cizim)
        self.lbl_toplam = QLabel()
        self.lbl_toplam.setWordWrap(True)
        self.lbl_toplam.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_toplam)

        izgara = QGridLayout()
        izgara.setHorizontalSpacing(8)
        izgara.setVerticalSpacing(4)
        izgara.setColumnStretch(1, 1)
        satir = 0

        def ekle(etiket, widget):
            nonlocal satir
            lbl = QLabel(etiket)
            izgara.addWidget(lbl, satir, 0)
            izgara.addWidget(widget, satir, 1)
            satir += 1
            return lbl

        self.cmb_tip = QComboBox()
        for kod, ad in YOL_TIPLERI:
            self.cmb_tip.addItem(ad, kod)
        ekle("Yol tipi:", self.cmb_tip)
        self.chk_tek = QCheckBox("Tek yönlü")
        ekle("Yön:", self.chk_tek)

        serit = QWidget()
        serit_lay = QHBoxLayout(serit)
        serit_lay.setContentsMargins(0, 0, 0, 0)
        self.sld_serit = Kaydirici()
        self.sld_serit.setRange(1, 6)
        self.sld_serit.setTickInterval(1)
        self.spn_serit = _TamKutu()
        self.spn_serit.setRange(1, 6)
        self.spn_serit.setFixedWidth(84)
        serit_lay.addWidget(self.sld_serit, 1)
        serit_lay.addWidget(self.spn_serit)
        self.sld_serit.valueChanged.connect(self.spn_serit.setValue)
        self.spn_serit.valueChanged.connect(self.sld_serit.setValue)
        self.lbl_serit = ekle("Şerit (her yön):", serit)

        self.serit_gen = OlcuKaydirici(2.50, 4.50, 0.25, kutu_en_cok=10.0)
        ekle("Şerit genişliği:", self.serit_gen)
        self.refuj = OlcuKaydirici(0.0, 10.0, 0.5, kutu_en_cok=40.0)
        self.lbl_refuj = ekle("Orta refüj:", self.refuj)
        self.sol = OlcuKaydirici(0.0, 8.0, 0.25, kutu_en_cok=30.0)
        ekle("Sol kaldırım:", self.sol)
        self.sag = OlcuKaydirici(0.0, 8.0, 0.25, kutu_en_cok=30.0)
        ekle("Sağ kaldırım:", self.sag)
        self.chk_esit = QCheckBox("Sol ve sağ kaldırım eşit")
        ekle("", self.chk_esit)
        self.kose = OlcuKaydirici(0.0, 30.0, 0.5, kutu_en_cok=50.0, ondalik=1)
        self.kose.setToolTip("Kavşakta ada köşesi yarıçapı; bordür bununla eş merkezli "
                             "(yarıçap + kaldırım) yuvarlanır. 0: köşe yuvarlanmaz.")
        ekle("Kavşak köşe yarıçapı:", self.kose)
        self.cmb_cep_tipi = QComboBox()
        for kod, ad in DONUS_CEBI_TIPLERI:
            self.cmb_cep_tipi.addItem(ad, kod)
        self.cmb_cep_tipi.setToolTip(
            "Çıkmaz uçtaki dönüş cebinin biçimi. Daire: taşıt yolu daireye açılır. Çekiç (T): yolun ucunda "
            "aksa dik iki kol; araç kollardan birine geri girip döner. Kol genişliği en az 6,1 m (IFC 2021 "
            "D103.4). Varsayılan 9 m kol yarı uzunluğu binek araç içindir; itfaiye çekici IFC'de kol başına "
            "18,3 m ister. Dar parselli konut sokaklarında daireden az yer kaplar.")
        ekle("Dönüş cebi biçimi:", self.cmb_cep_tipi)
        self.cep = OlcuKaydirici(0.0, 20.0, 0.5, kutu_en_cok=30.0, ondalik=1)
        self.lbl_cep = ekle("Çıkmaz uçta dönüş cebi:", self.cep)
        self.cep_kol = _OndalikKutu()
        self.cep_kol.setDecimals(1)
        self.cep_kol.setRange(_KOL_OTOMATIK, 30.0)
        self.cep_kol.setSingleStep(0.1)
        self.cep_kol.setSuffix(" m")
        self.cep_kol.setSpecialValueText("Otomatik")
        self.cep_kol.setKeyboardTracking(False)
        self.cep_kol.setToolTip("Çekiç kollarının genişliği (aks yönünde). Otomatik: taşıt yolu genişliği, "
                                f"en az {olcu_metni(CEKIC_EN_AZ_KOL)} m (IFC 2021 D103.4). Elle verilen değer de "
                                f"{olcu_metni(CEKIC_EN_AZ_KOL)} m'nin altına inmez.")
        self.lbl_cep_kol = ekle("Çekiç kol genişliği:", self.cep_kol)
        lay.addLayout(izgara)

        self._yukleniyor = False
        self.profil_ayarla(profil or kayitli_profil())
        self.cmb_tip.currentIndexChanged.connect(self._degisti)
        self.chk_tek.toggled.connect(self._degisti)
        self.spn_serit.valueChanged.connect(self._degisti)
        for olcu in (self.serit_gen, self.refuj, self.kose, self.cep):
            olcu.degisti.connect(self._degisti)
        self.cmb_cep_tipi.currentIndexChanged.connect(self._cep_tipi_degisti)
        self.cep_kol.valueChanged.connect(self._degisti)
        self.sol.degisti.connect(lambda v: self._kaldirim(self.sol, self.sag, v))
        self.sag.degisti.connect(lambda v: self._kaldirim(self.sag, self.sol, v))
        self.chk_esit.toggled.connect(lambda on: on and self._kaldirim(self.sol, self.sag, self.sol.deger()))

    def profil(self) -> YolProfili:
        return YolProfili(
            yol_tipi=self.cmb_tip.currentData(),
            serit_sayisi=self.spn_serit.value(),
            serit_genisligi=self.serit_gen.deger(),
            refuj=self.refuj.deger(),
            sol_kaldirim=self.sol.deger(),
            sag_kaldirim=self.sag.deger(),
            tek_yon=self.chk_tek.isChecked(),
            kose_yaricapi=self.kose.deger(),
            donus_cebi=self.cep.deger(),
            donus_cebi_tipi=self.cmb_cep_tipi.currentData() or DAIRE,
            donus_cebi_kol=0.0 if self.cep_kol.value() <= _KOL_OTOMATIK + 1e-9 else self.cep_kol.value(),
        )

    def profil_ayarla(self, p: YolProfili) -> None:
        self._yukleniyor = True
        self.cmb_tip.setCurrentIndex(max(0, self.cmb_tip.findData(p.yol_tipi)))
        self.chk_tek.setChecked(p.tek_yon)
        self.spn_serit.setValue(p.serit_sayisi)
        self.serit_gen.ayarla(p.serit_genisligi)
        self.refuj.ayarla(p.refuj)
        self.sol.ayarla(p.sol_kaldirim)
        self.sag.ayarla(p.sag_kaldirim)
        self.chk_esit.setChecked(abs(p.sol_kaldirim - p.sag_kaldirim) < 1e-9)
        self.kose.ayarla(p.kose_yaricapi)
        self.cep.ayarla(p.donus_cebi)
        self.cmb_cep_tipi.setCurrentIndex(max(0, self.cmb_cep_tipi.findData(p.donus_cebi_tipi)))
        self.cep_kol.setValue(max(p.donus_cebi_kol, CEKIC_EN_AZ_KOL) if p.donus_cebi_kol > 0 else _KOL_OTOMATIK)
        self._yukleniyor = False
        self._degisti()

    def _cep_tipi_degisti(self, *_):
        # Çekiç seçilince cep kapalıysa varsayılan kol yarı uzunluğuyla açılır.
        if not self._yukleniyor and self.cmb_cep_tipi.currentData() == CEKIC and self.cep.deger() <= 0:
            self._yukleniyor = True
            self.cep.ayarla(CEKIC_KOL_YARI_UZUNLUGU)
            self._yukleniyor = False
        self._degisti()

    def _kaldirim(self, kaynak, diger, deger):
        if self.chk_esit.isChecked() and abs(diger.deger() - deger) > 1e-9:
            diger.ayarla(deger)
        self._degisti()

    def _degisti(self, *_):
        if self._yukleniyor:
            return
        tek = self.chk_tek.isChecked()
        # Ek-1e NİP: ikinci derece yolda refüj gösterilmez; seçilince refüj 0'a iner.
        ikinci = self.cmb_tip.currentData() == IKINCI_DERECE
        if ikinci and self.refuj.deger() > 0:
            self._yukleniyor = True
            self.refuj.ayarla(0.0)
            self._yukleniyor = False
        self.refuj.setEnabled(not tek and not ikinci)
        self.lbl_refuj.setEnabled(not tek and not ikinci)
        self.refuj.setToolTip("İkinci derece yolda refüj olmaz (Ek-1e NİP)." if ikinci else "")
        self.lbl_serit.setText("Şerit (toplam):" if tek else "Şerit (her yön):")
        cekic = self.cmb_cep_tipi.currentData() == CEKIC
        self.lbl_cep.setText("Çekiç kol yarı uzunluğu:" if cekic else "Çıkmaz uçta dönüş cebi:")
        self.cep.setToolTip(
            "Çekiç (T) dönüş cebi: akstan kol ucuna uzunluk (varsayılan 9,0 m). Yalnız başka bir yola "
            "değmeyen uca uygulanır. 0: cep yok." if cekic else
            "Çıkmaz sokak sonunda dönüş cebi: taşıt yolu bu yarıçapla daireye açılır, kaldırım çevresinden "
            "dolanır. Yalnız başka bir yola değmeyen uca uygulanır. 0: cep yok.")
        self.cep_kol.setEnabled(cekic)
        self.lbl_cep_kol.setEnabled(cekic)
        p = self.profil()
        self.cizim.ayarla(p)
        self.lbl_toplam.setText(
            f"<b>Toplam {olcu_metni(p.toplam_genislik)} m</b> &nbsp;·&nbsp; taşıt {olcu_metni(p.tasit_genisligi)}"
            + ("" if p.tek_yon or p.refuj <= 0 else f" + refüj {olcu_metni(p.refuj)}")
            + f" + kaldırım {olcu_metni(p.sol_kaldirim)} / {olcu_metni(p.sag_kaldirim)} m")
        profili_kaydet(p)
        self.profilDegisti.emit(p)
