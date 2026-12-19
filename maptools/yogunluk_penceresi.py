# -*- coding: utf-8 -*-
"""Açık uçlu kademelere yoğunluk girişi penceresi (Plan Çiz > Plan bilançosu).

Seyrek ve çok yüksek kademelerin Ek-1e aralığının bir ucu açıktır; YogunlukDeger girilmezse nüfus belirsizdir.
Pencere YogunlukDeger'i boş adaları grup (gelişme konut, mevcut konut, karma alan) ve kademe başına listeler;
her satıra bir kişi/ha değeri girilir. Boş bırakılan (0) satır yazılmaz.
"""
from __future__ import annotations


def acik_uclu_penceresi(adalar: dict, parent=None, ac: bool = True):
    """``adalar``: ``yogunluk_araclari.acik_uclu_bos_adalar`` sonucu. Dönüş: {(grup, kod): kişi/ha} (0 olanlar
    hariç) ya da iptalde None. ``ac=False`` pencereyi göstermez (test): QDialog döner (``kutular``, ``degerler``)."""
    from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QVBoxLayout

    from ..core.yogunluk_araclari import ACIK_UCLU_GRUPLARI, acik_uclu_giris_araligi, acik_uclu_grup_adi
    pencere = QDialog(parent)
    pencere.setWindowTitle("Açık uçlu kademelere yoğunluk gir")
    lay = QVBoxLayout(pencere)
    bilgi = QLabel("Bu adalarda YogunlukDeger boş. Seyrek ve çok yüksek kademenin bir sınırı olmadığı için nüfus "
                   "belirsizdir; plan denetimi uyarır. Her satıra planın yoğunluğunu (kişi/ha) girin: değer o "
                   "satırdaki bütün adalara yazılır. 0 bırakılan satır yazılmaz; dolu değerler değişmez.")
    bilgi.setWordWrap(True)
    lay.addWidget(bilgi)
    form = QFormLayout()
    kutular = {}
    sira = list(ACIK_UCLU_GRUPLARI)
    for anahtar in sorted(adalar, key=lambda a: (sira.index(a[0]) if a[0] in sira else 9, a[1])):
        en_az, en_cok = acik_uclu_giris_araligi(anahtar[1])
        kutu = QDoubleSpinBox()
        kutu.setDecimals(0)
        kutu.setRange(0.0, en_cok)
        kutu.setSingleStep(10.0)
        kutu.setSuffix(" kişi/ha")
        kutu.setSpecialValueText("girilmedi")
        kutu.setValue(0.0)
        kutu.setToolTip(f"{int(en_az)}-{int(en_cok)} kişi/ha; 0: yazılmaz.")
        kutu.en_az = en_az
        etiket = QLabel(f"{acik_uclu_grup_adi(anahtar)}: {len(adalar[anahtar])} ada")
        etiket.setWordWrap(True)
        form.addRow(etiket, kutu)
        kutular[anahtar] = kutu
    lay.addLayout(form)
    uyari = QLabel("")
    uyari.setWordWrap(True)
    lay.addWidget(uyari)
    dugmeler = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    dugmeler.button(QDialogButtonBox.StandardButton.Ok).setText("Yaz")
    lay.addWidget(dugmeler)

    def degerler():
        return {a: k.value() for a, k in kutular.items() if k.value() > 0}

    def hatali():
        return [acik_uclu_grup_adi(a) for a, k in kutular.items() if 0 < k.value() < k.en_az]

    def kabul():
        h = hatali()
        if h:
            uyari.setText("Kademenin alt sınırının altında: " + "; ".join(h))
            return
        pencere.accept()
    dugmeler.accepted.connect(kabul)
    dugmeler.rejected.connect(pencere.reject)
    pencere.kutular = kutular
    pencere.degerler = degerler
    pencere.hatali = hatali
    if not ac:
        return pencere
    if pencere.exec() != QDialog.DialogCode.Accepted:
        return None
    return degerler() or None
