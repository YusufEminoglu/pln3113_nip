# -*- coding: utf-8 -*-
"""Plan Çiz yardımcı araçları (harita araçları) ve simgeleri.

İki sıra, altışar araç: yol ve kavşak (dönel kavşak, kavşak adası, paralel yol, uzat / kırp, enkesit
aktar, yol sil) ile ada ve ölçme (ada böl, ada birleştir, yeşil şerit, mesafe, alan, ada bilgisi);
üçüncü sıra: dik yol, adayı eşit böl, plan sınırını ötele. Ayrıca stil boyacısı. İşlerin kendisi core/plan_araclari.py'dedir; burada tıklama, çizim ve
önizleme vardır. Sol tık: nokta ya da seçim; sağ tık ya da Enter: çizimi bitir (boyacıda yeni
kaynak); Backspace: son noktayı geri al; Esc: aracı kapat.
"""
from __future__ import annotations

from contextlib import suppress

from qgis.core import QgsCoordinateTransform, QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsProject, QgsWkbTypes
from qgis.gui import QgsMapTool, QgsRubberBand
from qgis.PyQt.QtCore import QPointF, QRectF, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

TUTMA_PIKSEL = 12

# kod: (ad, ipucu, kip, ölçü etiketi ya da None, varsayılan ölçü)
ARACLAR = {
    "donel": ("Dönel kavşak", "Kavşağa tıklayın: o düğümde verilen yarıçapta orta ada çizilir. Ada PASİF YEŞİL ALAN "
              "olur, kavşak bilgisi KavsakTuru niteliğinde durur; yol platformundan oyulur.", "tikla", "Yarıçap", 8.0),
    "kavsak_adasi": ("Kavşak adası", "Yol platformunun içinde ada çizin (yönlendirme adası, üçgen ada): sol tık nokta, "
                     "sağ tık bitir. PASİF YEŞİL ALAN olur, kavşak bilgisi KavsakTuru'nda.", "poligon", None, 0.0),
    "paralel": ("Paralel yol", "Bir yol aksına, sonra yeni yolun gideceği yana tıklayın: verilen mesafede, aynı "
                "enkesitte paralel yol çizilir ve kesiştiği yollarla bağlanır.", "tikla", "Mesafe", 100.0),
    "uzat": ("Uzat / kırp", "Bir yolun ucuna yakın tıklayın. Uç başka bir yolu geçmiş ve fazlası verilen sınırdan "
             "kısaysa fazlası kesişimde kırpılır (kavşağı geçen kısa taşma parçası da kalkar); geçmemişse yol, "
             "doğrultusunda ilk kestiği yola kadar uzar.", "tikla", "Kırpma sınırı", 20.0),
    "enkesit": ("Enkesit aktar", "Kaynak yola, sonra enkesitini alacak yollara tıklayın (yol tipi, şerit, refüj, "
                "kaldırım, köşe yarıçapı). Sağ tık: yeni kaynak.", "tikla", None, 0.0),
    "yol_sil": ("Yol sil", "Silinecek yol parçasına tıklayın; platform, kavşaklar ve adalar güncellenir. Birden "
                "çok yol için Yolorta'da yolları seçip Delete'e basın: ağ bir kez kurulur.", "tikla", None, 0.0),
    "ada_bol": ("Ada böl", "Adayı baştan sona kesen çizgiyi çizin (sağ tık bitir): parçalar aynı niteliklerle "
                "ayrı ada olur.", "cizgi", None, 0.0),
    "ada_birlestir": ("Ada birleştir", "Birleşecek komşu adalara tıklayın, sağ tıkla birleştirin. İlk tıklanan "
                      "adanın nitelikleri kalır.", "tikla", None, 0.0),
    "yesil_serit": ("Yeşil şerit", "Adaya tıklayın: kenarı boyunca verilen genişlikte PASİF YEŞİL ALAN şeridi "
                    "ayrılır, ada içe küçülür.", "tikla", "Şerit", 5.0),
    "mesafe": ("Mesafe ölç", "Noktalara tıklayın; toplam uzunluk, son parçanın uzunluğu ve yön açısı (kuzeyden "
               "saat yönünde) durum çubuğunda. Sağ tık: bitir.", "cizgi", None, 0.0),
    "alan": ("Alan ölç", "Köşelere tıklayın; alan ve çevre durum çubuğunda. Sağ tık: bitir.", "poligon", None, 0.0),
    "bilgi": ("Ada bilgisi", "Adaya tıklayın: fonksiyon, alan, çevre ve plan nitelikleri.", "tikla", None, 0.0),
    "statu": ("Statü", "Statünün sınırını çizin (sol tık nokta, sağ tık bitir). Haritada ada seçiliyse düğme "
              "statüyü doğrudan seçili adalardan kurar. Statü arazi kullanımı değildir: DOP'a, Ek-2'ye girmez.",
              "poligon", None, 0.0),
    "hat": ("Hat çiz", "Demiryolu, raylı toplu taşıma, enerji nakil, boru hattı vb. çizgisel kullanım çizin "
            "(sol tık nokta, Backspace geri al, sağ tık / Enter bitir, Esc kapat). Yol ağına karışmaz.",
            "cizgi", None, 0.0),
    "dik_yol": ("Dik yol", "Bir yol aksına, sonra bir noktaya tıklayın: noktadan aksa dik inen yol çizilir. Aksın "
                "üzerine tıklarsanız bir de yana tıklayın: o yana verilen uzunlukta dik yol. Yeni yol kaynak aksın "
                "enkesitini alır ve kesiştiği yollarla bağlanır. Sağ tık: yeni aks.", "tikla", "Uzunluk", 50.0),
    "esit_bol": ("Eşit böl", "Adaya tıklayın: ada, uzun kenarına dik kesimlerle verilen sayıda eşit alanlı şeride "
                 "bölünür; parçalar aynı niteliklerle ayrı ada olur.", "tikla", "Parça sayısı", 2.0),
    "sinir_otele": ("Sınırı ötele", "Plan onama sınırının içine tıklarsanız sınır verilen mesafede içe, dışına "
                    "tıklarsanız dışa ötelenir. Sonuç 'Ötelenmiş sınır' geçici çizgi katmanına yazılır (koruma "
                    "kuşağı ya da statü sınırı için kılavuz); plan sınırı değişmez.", "tikla", "Mesafe", 10.0),
    "yogunluk": ("Yalnız yoğunluk", "Konut ya da karma (ticaret-konut ...) adaya tıklayın: yalnız YogunlukDeger "
                 "(karma adada ayrıca konut payı) yazılır, fonksiyona dokunulmaz. Esc: kapat.", "tikla", None, 0.0),
    "boyaci": ("Stil boyacısı", "Önce kullanımını almak istediğiniz adaya, sonra boyanacak adalara tıklayın; "
               "istediğiniz kadar. Fonksiyon, tür kodları ve plan nitelikleri (emsal, yükseklik, yoğunluk) aktarılır, "
               "adanın adı aktarılmaz. Sağ tık: yeni kaynak.", "tikla", None, 0.0),
}
# Hızlı fonksiyon paleti: gruplar ve (kısa ad, Ek-1e fonksiyonu). Simge e-Plan sembolünden çizilir.
_GK = "GELİŞME KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) "
_MK = "MEVCUT KONUT ALANI (BRÜT YOĞUNLUĞUNA GÖRE) "
_IS = "İÇME SUYU TESİSLERİ ALANI (DEPOLAMA-ARITMA-TERFİ MERKEZİ)"
_AS = "ATIKSU TESİSLERİ ALANI (ARITMA-TERFİ MERKEZİ)"
PALET_GRUPLARI = (
    ("Gelişme konut", (
        ("Seyrek (< 50 kişi/ha)", _GK + "SEYREK (50 KİŞİ/HA ALTINDA)"),
        ("Düşük (51-120)", _GK + "DÜŞÜK (51-120 KİŞİ/HA)"),
        ("Orta (121-250)", _GK + "ORTA (121-250 KİŞİ/HA)"),
        ("Yüksek (251-400)", _GK + "YÜKSEK (251-400 KİŞİ/HA)"),
        ("Çok yüksek (> 401)", _GK + "ÇOK YÜKSEK (401 KİŞİ/HA ÜSTÜNDE)"),
    )),
    ("Yerleşik (mevcut) konut", (
        ("Seyrek (< 50 kişi/ha)", _MK + "SEYREK (50 KİŞİ/HA ALTINDA )"),
        ("Düşük (51-150)", _MK + "DÜŞÜK (51-150 KİŞİ/HA)"),
        ("Orta (151-300)", _MK + "ORTA (151-300 KİŞİ/HA)"),
        ("Yüksek (301-600)", _MK + "YÜKSEK (301-600 KİŞİ/HA)"),
        ("Çok yüksek (> 601)", _MK + "ÇOK YÜKSEK (601 KİŞİ/HA ÜSTÜNDE)"),
    )),
    ("Ek-2 donatı (NİP)", (
        ("Eğitim", "EĞİTİM ALANI"),
        ("Sağlık", "SAĞLIK ALANI"),
        ("Sosyal tesis", "SOSYAL TESİS ALANI"),
        ("Kültürel tesis", "KÜLTÜREL TESİS ALANI"),
        ("İbadet", "İBADET ALANI"),
        ("Park ve yeşil alan", "PARK VE YEŞİL ALAN"),
        ("Semt spor (Ek-2 yeşil)", "SEMT SPOR ALANI"),
        ("Teknik altyapı", "TEKNİK ALTYAPI ALANI"),
    )),
    # Alt türlü teknik altyapı: fonksiyon + alt tür kodu (palet anahtarı "FONKSİYON|Alan=Kod").
    ("Teknik altyapı", (
        ("Su deposu", _IS + "|IcmesuTur=Depolama"),
        ("İçme suyu arıtma", _IS + "|IcmesuTur=Aritma"),
        ("İçme suyu terfi", _IS + "|IcmesuTur=TerfiMerkezi"),
        ("Atıksu arıtma", _AS + "|AtiksuTur=Aritma"),
        ("Atıksu terfi", _AS + "|AtiksuTur=TerfiMerkezi"),
        ("Haberleşme", "ELEKTRONİK HABERLEŞME ALTYAPI ALANI"),
    )),
    ("Çalışma", (
        ("Ticaret", "TİCARET ALANI"),
        ("Ticaret-konut", "TİCARET-KONUT ALANI"),
        ("Belediye hizmet", "BELEDİYE HİZMET ALANI"),
    )),
)
PALET = tuple(o for _g, ogeler in PALET_GRUPLARI for o in ogeler)


def palet_sembolu(fonksiyon: str):
    """Fonksiyonun birleşik stildeki e-Plan sembolünün kopyası (aynı adlı ya da aynı kodlu kural);
    yoksa None. Palet anahtarı alt tür kodu taşıyorsa (su deposu) o koda uyan alt kuralın sembolü."""
    import json
    from ..core.nip_birlesik import tam_renderer
    from ..core.plan_araclari import fonksiyon_satiri, palet_coz
    renderer = tam_renderer("alan")  # kural ağacı renderer'a aittir: referans tutulur
    kok = renderer.rootRule()
    fonksiyon, kodlar = palet_coz(fonksiyon)
    satir = fonksiyon_satiri(fonksiyon)
    tum_kodlar = {}
    if satir is not None and satir.get("kosullar"):
        try:
            tum_kodlar.update(json.loads(satir["kosullar"]))
        except (TypeError, ValueError):
            pass
    if kodlar:
        tum_kodlar.update(kodlar)
    if tum_kodlar and satir is not None:
        for ust in kok.children():
            if f"'{satir['mpyy_tur']}'" not in ust.filterExpression():
                continue
            for kural in ust.children():
                suzgec = kural.filterExpression()
                if kural.symbol() is not None and all(ad in suzgec and f"'{kod}'" in suzgec
                                                      for ad, kod in tum_kodlar.items()):
                    return kural.symbol().clone()
    for kural in kok.descendants():
        if kural.label() == fonksiyon and kural.symbol() is not None:
            return kural.symbol().clone()
    # Adı kurallarda geçmeyen fonksiyon: türünün ilk sembolü.
    if satir is not None:
        for ust in kok.children():
            if f"'{satir['mpyy_tur']}'" in ust.filterExpression():
                for kural in [ust] + list(ust.descendants()):
                    if kural.symbol() is not None:
                        return kural.symbol().clone()
    return None


_PALET_SIMGE_ONBELLEGI = {}


def palet_simgesi(fonksiyon: str, boyut: int = 32) -> QIcon:
    """Düğme simgesi: fonksiyonun e-Plan sembolünün önizlemesi (taramalı dolgular da), çerçeveli."""
    anahtar = (str(fonksiyon), int(boyut))
    if anahtar in _PALET_SIMGE_ONBELLEGI:
        return _PALET_SIMGE_ONBELLEGI[anahtar]
    from qgis.core import QgsRenderContext, QgsSymbolLayerUtils
    from qgis.PyQt.QtCore import QSize
    pm = QPixmap(boyut, boyut)
    pm.fill(Qt.GlobalColor.transparent)
    sembol = palet_sembolu(fonksiyon)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if sembol is not None:
        onizleme = QgsSymbolLayerUtils.symbolPreviewPixmap(sembol, QSize(boyut - 6, boyut - 6), 0,
                                                          QgsRenderContext())
        p.drawPixmap(3, 3, onizleme)
    else:
        p.setBrush(QColor("#9ca3af"))
    p.setPen(QPen(QColor("#374151"), 1.5))
    if sembol is not None:
        p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(3, 3, boyut - 6, boyut - 6), 4, 4)
    p.end()
    simge = QIcon(pm)
    _PALET_SIMGE_ONBELLEGI[anahtar] = simge
    return simge


def simge_ortalama_rengi(simge: QIcon, boyut: int = 32) -> str:
    """Simgenin iç bölgesinin ortalama rengi (sınama ve ayırt etme için)."""
    img = simge.pixmap(boyut, boyut).toImage()
    r = g = b = n = 0
    for x in range(8, boyut - 8):
        for y in range(8, boyut - 8):
            c = img.pixelColor(x, y)
            if c.alpha() > 0:
                r, g, b, n = r + c.red(), g + c.green(), b + c.blue(), n + 1
    return QColor(r // max(n, 1), g // max(n, 1), b // max(n, 1)).name()


SIRA_1 = ("donel", "kavsak_adasi", "paralel", "uzat", "enkesit", "yol_sil")
SIRA_2 = ("ada_bol", "ada_birlestir", "yesil_serit", "mesafe", "alan", "bilgi")
SIRA_3 = ("dik_yol", "esit_bol", "sinir_otele")  # v1.13 çizim yardımcıları (dock üçüncü sıra)


# Hızlı hat paleti: demiryolu, raylı toplu taşıma ve başlıca altyapı hatları.
HIZLI_HATLAR = (
    ("Demiryolu", "DEMİRYOLU"),
    ("Hızlı tren", "HIZLI TREN HATTI"),
    ("Raylı toplu taşıma", "RAYLI TOPLU TAŞIMA HATTI"),
    ("Enerji nakil", "ENERJİ NAKİL HATTI"),
    ("Boru hattı", "BORU HATTI"),
    ("İçme suyu ana hat", "İÇME SUYU ANA İLETİM HATTI"),
)
_HAT_SIMGE_ONBELLEGI = {}


def hat_sembolu(fonksiyon: str):
    """Çizgisel kullanımın birleşik çizgi stilindeki e-Plan sembolünün kopyası; yoksa None."""
    import json
    from ..core.nip_birlesik import tam_renderer
    from ..core.plan_araclari import hat_fonksiyonlari
    satir = next((s for s in hat_fonksiyonlari() if s["fonksiyon"] == fonksiyon), None)
    if satir is None:
        return None
    renderer = tam_renderer("cizgi")
    kok = renderer.rootRule()
    kodlar = {}
    if satir.get("kosullar"):
        try:
            kodlar.update(json.loads(satir["kosullar"]))
        except (TypeError, ValueError):
            pass
    if kodlar:
        for ust in kok.children():
            if f"'{satir['mpyy_tur']}'" not in ust.filterExpression():
                continue
            for kural in ust.children():
                suzgec = kural.filterExpression()
                if kural.symbol() is not None and all(ad in suzgec and f"'{kod}'" in suzgec
                                                      for ad, kod in kodlar.items()):
                    return kural.symbol().clone()
    for kural in kok.descendants():
        if kural.label() == fonksiyon and kural.symbol() is not None:
            return kural.symbol().clone()
    for ust in kok.children():
        if f"'{satir['mpyy_tur']}'" in ust.filterExpression():
            for kural in [ust] + list(ust.descendants()):
                if kural.symbol() is not None:
                    return kural.symbol().clone()
    return None


def hat_simgesi(fonksiyon: str | None, boyut: int = 28, renk: str = "#1f2937") -> QIcon:
    """Hat düğmesi simgesi: e-Plan çizgi sembolünün önizlemesi; None ise 'Diğer hatlar' simgesi."""
    anahtar = (fonksiyon, int(boyut), str(renk))
    if anahtar in _HAT_SIMGE_ONBELLEGI:
        return _HAT_SIMGE_ONBELLEGI[anahtar]
    from qgis.core import QgsRenderContext, QgsSymbolLayerUtils
    from qgis.PyQt.QtCore import QSize
    pm = QPixmap(boyut, boyut)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if fonksiyon is None:
        kalem = QPen(QColor(renk), 2.0)
        p.setPen(kalem)
        p.drawLine(QPointF(4, boyut * 0.35), QPointF(boyut - 4, boyut * 0.35))
        kalem.setStyle(Qt.PenStyle.DashLine)
        p.setPen(kalem)
        p.drawLine(QPointF(4, boyut * 0.68), QPointF(boyut - 4, boyut * 0.68))
    else:
        sembol = hat_sembolu(fonksiyon)
        if sembol is not None:
            onizleme = QgsSymbolLayerUtils.symbolPreviewPixmap(sembol, QSize(boyut - 4, boyut - 4), 0,
                                                              QgsRenderContext())
            p.drawPixmap(2, 2, onizleme)
        else:
            p.setPen(QPen(QColor(renk), 2.2))
            p.drawLine(QPointF(4, boyut / 2), QPointF(boyut - 4, boyut / 2))
        p.setPen(QPen(QColor("#374151"), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(2, 2, boyut - 4, boyut - 4), 4, 4)
    p.end()
    simge = QIcon(pm)
    _HAT_SIMGE_ONBELLEGI[anahtar] = simge
    return simge


def palet_yogunlugu(stil, katman, f, ayar) -> list:
    """Palet boyarken stile yoğunluk niteliklerini ekler (fonksiyonla aynı geri alma adımında yazılır) ve
    bildirim parçalarını döndürür. Konut kademesinde: YogunlukDeger (şerit açıksa). Karma simgede: KarmaKademe
    (seçilen kademe), KonutPayi (>0 ise) ve YogunlukDeger (şerit açıksa, seçilen kademenin aralığında)."""
    from ..core.yogunluk_araclari import kademe_uyarisi
    from ..core.plan_bilancosu import kademe_adi
    if not ayar:
        return []
    nitelik, parca = stil["nitelik"], []
    karma = bool(ayar.get("karma"))
    deger = float(ayar["deger"]) if ayar.get("yaz") else None
    if karma:
        kod = ayar.get("kademe")
        uyari = kademe_uyarisi(katman, f, "karma", deger, kod=kod) if kod else None
        if uyari:  # kademe dışı değer sessizce yazılmaz
            raise ValueError(uyari)
        if kod:
            nitelik["KarmaKademe"] = kod
            parca.append(f"kademe {kademe_adi(kod)}")
        if ayar.get("karma_pay"):
            nitelik["KonutPayi"] = float(ayar["karma_pay"])
            parca.append(f"konut payı %{float(ayar['karma_pay']):g}")
    if deger is not None and (karma or katman.fields().indexOf("YogunlukDeger") >= 0):
        nitelik["YogunlukDeger"] = deger
        parca.append(f"YogunlukDeger = {deger:g}")
    return parca


class PlanAraci(QgsMapTool):
    mesaj = pyqtSignal(str)

    def __init__(self, iface, kod: str, olcu=lambda: 0.0, palet: str | None = None,
                 statu: str | None = None, hat: str | None = None, yogunluk=None):
        super().__init__(iface.mapCanvas())
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.kod = kod
        self.ad, self.ipucu, self.kip, _e, _v = ARACLAR[kod]
        self.olcu = olcu
        self.noktalar = []
        self.secim = []  # (katman, nesne) ya da yol nesnesi
        self.kaynak = None
        self.ayak = None  # dik yol: aks üzerinde tıklanan başlangıç
        self.palet = palet  # hızlı palet: kaynak adası yerine bu fonksiyon boyanır
        self.statu = statu  # çizilecek statü (Ek-1e adı)
        self.hat = hat  # çizilecek çizgisel kullanım (demiryolu, raylı hat, altyapı ...)
        # Yoğunluk şeridi: () -> {"yaz": palet boyarken YogunlukDeger de yazılsın mı, "deger": kişi/ha,
        # "karma_pay": karma adada konut payı % ya da None}; yoksa araç yalnız fonksiyon boyar.
        self.yogunluk = yogunluk
        self._cift_tik_yut = False  # sol çift tıkla bitirince ardından gelen 2. release yutulur
        if statu:
            self.ad = statu
        if hat:
            self.ad = hat
            self.ipucu = "Sol tık: nokta, Backspace: geri al, çift tık / sağ tık / Enter: bitir, Esc: kapat."
        if palet:
            from ..core.plan_araclari import palet_coz
            fonk, kodlar = palet_coz(palet)
            self.ad = f"Palet: {fonk}" + "".join(f" ({k} = {v})" for k, v in kodlar.items())
            self.ipucu = "Boyanacak adalara tıklayın. Esc: kapat."
        self.rb = None
        self.rb_secim = None
        # Araç etkinken plan KRS'si ve dönüşümler önbellekte (her harekette her köşe için katmanlar aranmaz);
        # proje katmanları, tuvalin ya da yol katmanının KRS'si değişince unutulur.
        self._krs_onb = None  # (tuval KRS, plan KRS, tuval -> plan, plan -> tuval, yol katmanı)
        self._baglar = []
        self.setCursor(Qt.CursorShape.CrossCursor)

    # -- yaşam döngüsü ---------------------------------------------------
    def activate(self):
        super().activate()
        tur = QgsWkbTypes.GeometryType.PolygonGeometry if self.kip == "poligon" else QgsWkbTypes.GeometryType.LineGeometry
        self.rb = QgsRubberBand(self.canvas, tur)
        self.rb.setColor(QColor(37, 99, 235))
        self.rb.setFillColor(QColor(37, 99, 235, 40))
        self.rb.setWidth(2)
        self.rb_secim = QgsRubberBand(self.canvas, QgsWkbTypes.GeometryType.PolygonGeometry)
        self.rb_secim.setColor(QColor(217, 119, 6))
        self.rb_secim.setFillColor(QColor(217, 119, 6, 50))
        self.rb_secim.setWidth(2)
        self._krs_unut()
        proje = QgsProject.instance()
        for sinyal in (self.canvas.destinationCrsChanged, proje.layersAdded, proje.layersRemoved,
                       proje.transformContextChanged):
            sinyal.connect(self._krs_unut)
            self._baglar.append((sinyal, self._krs_unut))
        self.mesaj.emit(f"{self.ad}: {self.ipucu}")

    def deactivate(self):
        for sinyal, yuva in self._baglar:
            with suppress(TypeError, RuntimeError):
                sinyal.disconnect(yuva)
        self._baglar = []
        self._krs_unut()
        for rb in (self.rb, self.rb_secim):
            if rb is not None:
                self.canvas.scene().removeItem(rb)
        self.rb = self.rb_secim = None
        self.noktalar, self.secim, self.kaynak, self.ayak = [], [], None, None
        self._cift_tik_yut = False
        super().deactivate()

    # -- yardımcılar -----------------------------------------------------
    def _yollar(self):
        from .mpyy_road_tool import MpyyYolCizimAraci
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        if eksik:
            raise ValueError("Projede bulunamayan katman: " + ", ".join(eksik))
        return katmanlar

    def _krs_unut(self, *_):
        onb, self._krs_onb = self._krs_onb, None
        if onb is not None and onb[4] is not None:
            with suppress(TypeError, RuntimeError):
                onb[4].crsChanged.disconnect(self._krs_unut)

    def _krs(self):
        """(tuval KRS, plan KRS, tuval -> plan, plan -> tuval, yol katmanı); araç etkinken önbellekte."""
        if self._krs_onb is not None:
            return self._krs_onb
        tuval = self.canvas.mapSettings().destinationCrs()
        yol = None
        try:
            yolorta = self._yollar()["Yolorta"]
            plan, yol = yolorta.crs(), getattr(yolorta, "layer", yolorta)
        except ValueError:
            plan = tuval
        onb = (tuval, plan, QgsCoordinateTransform(tuval, plan, QgsProject.instance()),
               QgsCoordinateTransform(plan, tuval, QgsProject.instance()), yol)
        if self._baglar:  # yalnız araç etkinken (sinyaller bağlıyken) saklanır
            self._krs_onb = onb
            if yol is not None:
                yol.crsChanged.connect(self._krs_unut)
        return onb

    def _plan_krs(self):
        return self._krs()[1]

    def _plana(self, p: QgsPointXY) -> QgsPointXY:
        tuval, plan, ileri, _geri, _yol = self._krs()
        if tuval == plan:
            return QgsPointXY(p)
        return ileri.transform(p)

    def _tuvale(self, g: QgsGeometry) -> QgsGeometry:
        tuval, plan, _ileri, geri, _yol = self._krs()
        g = QgsGeometry(g)
        if tuval != plan:
            g.transform(geri)
        return g

    def _tol(self) -> float:
        return TUTMA_PIKSEL * self.canvas.mapUnitsPerPixel()

    def _uyar(self, metin):
        self.iface.messageBar().pushWarning(self.ad, metin)

    def _bildir(self, metin):
        self.iface.messageBar().pushSuccess(self.ad, metin)

    def _vurgula(self, geomlar):
        if self.rb_secim is None:
            return
        self.rb_secim.reset(QgsWkbTypes.GeometryType.PolygonGeometry)
        for g in geomlar:
            self.rb_secim.addGeometry(self._tuvale(g.buffer(0.5, 4) if g.type() != QgsWkbTypes.GeometryType.PolygonGeometry
                                                   else g), None)

    def _ag_guncelle(self, eski: dict):
        """Aks değişikliğinden sonra yalnız değişen çevre kurulur (canlı izleyiciden bağımsız)."""
        from .yol_agi_izleyici import yol_agini_guncelle
        return yol_agini_guncelle(eski=eski)

    @staticmethod
    def _eski(f):
        from ..core.mpyy_road import profil_alanlardan, yari_genislik
        try:
            yari = yari_genislik(profil_alanlardan(f))
        except ValueError:
            yari = 0.0
        return {f.id(): (QgsGeometry(f.geometry()), yari)}

    @staticmethod
    def _enkesitli(katman, fid, ek=()):
        """Aks parçası yalnız enkesit alanlarıyla (ve ``ek`` alanlarla): bütün sütunlar Kontrol sanal alanını
        hesaplatır (yol aksında platform oranı, büyük planda nesne başına yüzlerce ms)."""
        from ..core.mpyy_road import ENKESIT_ALANLARI
        adlar = [a for a in (*ENKESIT_ALANLARI, *ek) if katman.fields().indexOf(a) >= 0]
        istek = QgsFeatureRequest(fid).setSubsetOfAttributes(adlar, katman.fields())
        f = next(katman.getFeatures(istek), None)
        return f if f is not None else katman.getFeature(fid)

    # -- olaylar -----------------------------------------------------------
    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.canvas.unsetMapTool(self)
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._bitir()
        elif e.key() == Qt.Key.Key_Backspace and self.noktalar:
            self.noktalar.pop()
            self._ciz()

    def canvasMoveEvent(self, e):
        if self.kip in ("cizgi", "poligon") and self.noktalar:
            self._ciz(QgsPointXY(e.mapPoint()))
        elif self.kod == "dik_yol" and self.kaynak is not None:
            self._dik_onizle(QgsPointXY(e.mapPoint()))

    def _dik_yolu(self, p: QgsPointXY) -> QgsGeometry:
        """Dik yol aracının imleçteki (plan KRS'sinde) aksı."""
        from ..core import plan_araclari as pa
        geom = self.kaynak.geometry()
        tol = max(self._tol(), 0.01)
        if self.ayak is not None:
            return pa.dik_aks(geom, self.ayak, self.olcu(), p, tol=tol)
        return pa.dik_aks(geom, p, self.olcu(), None, tol=tol)

    def _dik_onizle(self, imlec: QgsPointXY):
        if self.rb is None:
            return
        self.rb.reset(QgsWkbTypes.GeometryType.LineGeometry)
        try:
            yeni = self._dik_yolu(self._plana(imlec))
        except ValueError:
            return
        self.rb.setToGeometry(self._tuvale(yeni), None)
        self.rb.show()

    def canvasPressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._cift_tik_yut = False

    def canvasDoubleClickEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self.kip not in ("cizgi", "poligon"):
            return
        asgari = 3 if self.kip == "poligon" else 2
        if len(self.noktalar) >= asgari:
            self._cift_tik_yut = True
            self._bitir()

    def canvasReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._cift_tik_yut:
            self._cift_tik_yut = False
            return
        p = QgsPointXY(e.mapPoint())
        if e.button() == Qt.MouseButton.RightButton:
            self._bitir()
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.kip in ("cizgi", "poligon"):
            self.noktalar.append(p)
            self._ciz()
            return
        try:
            self._tikla(self._plana(p))
        except ValueError as exc:
            self._uyar(str(exc))

    def _ciz(self, imlec=None):
        if self.rb is None:
            return
        tur = QgsWkbTypes.GeometryType.PolygonGeometry if self.kip == "poligon" else QgsWkbTypes.GeometryType.LineGeometry
        self.rb.reset(tur)
        for n in self.noktalar + ([imlec] if imlec is not None else []):
            self.rb.addPoint(n, False)
        self.rb.show()
        self.rb.updatePosition()
        self.rb.update()
        if self.kod not in ("mesafe", "alan"):
            return  # canlı ölçü yalnız ölçme araçlarında; köşeler plan KRS'sine boşuna dönüştürülmez
        pts = [self._plana(n) for n in self.noktalar + ([imlec] if imlec is not None else [])]
        if self.kod == "mesafe" and len(pts) >= 2:
            from ..core.plan_araclari import olcum_metni
            self.mesaj.emit(olcum_metni(pts))
        elif self.kod == "alan" and len(pts) >= 3:
            g = QgsGeometry.fromPolygonXY([pts + [pts[0]]])
            self.mesaj.emit(f"Alan: {g.area():,.1f} m² ({g.area() / 10000:.4f} ha), çevre {g.length():,.1f} m"
                            .replace(",", " "))

    def _bitir(self):
        from ..core import plan_araclari as pa
        if self.kip in ("cizgi", "poligon"):
            pts = [self._plana(n) for n in self.noktalar]
            self.noktalar = []
            self._ciz()
            try:
                self._cizim_bitti(pts)
            except ValueError as exc:
                self._uyar(str(exc))
            return
        if self.kod == "ada_birlestir" and self.secim:
            katman = self.secim[0][0]
            try:
                pa.ada_birlestir(katman, [f.id() for _k, f in self.secim])
                self._bildir(f"{len(self.secim)} ada birleştirildi.")
            except ValueError as exc:
                self._uyar(str(exc))
            self.secim = []
            self._vurgula([])
        elif self.kod in ("boyaci", "enkesit", "paralel", "dik_yol"):
            self.kaynak, self.secim, self.ayak = None, [], None
            self._vurgula([])
            if self.rb is not None:
                self.rb.reset(QgsWkbTypes.GeometryType.LineGeometry)
            self.mesaj.emit(f"{self.ad}: yeni kaynak seçin.")

    # -- araçlar -----------------------------------------------------------
    def _cizim_bitti(self, pts):
        from ..core import plan_araclari as pa
        if self.kod == "statu":
            if len(pts) < 3:
                raise ValueError("Statü sınırı için en az üç nokta.")
            s = pa.statu_ekle(self.statu, QgsGeometry.fromPolygonXY([pts + [pts[0]]]))
            self._bildir(f"{self.statu} çizildi ({s['alan_m2'] / 10000:.2f} ha). Statü arazi kullanımı değildir.")
            return
        if self.kod == "hat":
            if len(pts) < 2:
                raise ValueError("Hat için en az iki nokta.")
            s = pa.hat_ekle(self.hat, QgsGeometry.fromPolylineXY(pts))
            if self.hat == pa.ELLE_ADA_KENARI:
                if s.get("acik_uc"):
                    self.iface.messageBar().pushWarning(
                        self.ad, f"Yolsuz ada kenarı çizildi ({s['uzunluk_m']:.1f} m), ama {s['acik_uc']} uç hiçbir "
                        "kenara değmiyor; blok kapanmadı. Uçları yolun ada kenarına ya da plan sınırına yakalayın.")
                    return
                self._bildir(f"Yolsuz ada kenarı çizildi ({s['uzunluk_m']:.1f} m): {s['bolunen_ada']} ada bölündü, "
                             f"{s['yeni_ada']} yeni ada oluştu. Yol Ağını Onar bu kenara dokunmaz.")
                return
            self._bildir(f"{self.hat} çizildi ({s['uzunluk_m']:.1f} m).")
            return
        if self.kod == "kavsak_adasi":
            if len(pts) < 3:
                raise ValueError("Kavşak adası için en az üç nokta.")
            s = pa.kavsak_adasi_ekle(QgsGeometry.fromPolygonXY([pts + [pts[0]]]), pa.KAVSAK_ADASI)
            self._bildir(f"Kavşak adası eklendi ({s['alan_m2']} m², PASİF YEŞİL ALAN); platformdan {s['oyulan_m2']} m² oyuldu.")
        elif self.kod == "ada_bol":
            if len(pts) < 2:
                raise ValueError("Kesme çizgisi için en az iki nokta.")
            cizgi = QgsGeometry.fromPolylineXY(pts)
            katman, f = pa.ada_bul(QgsPointXY(cizgi.interpolate(cizgi.length() / 2).asPoint()), crs=self._plan_krs())
            if f is None:
                raise ValueError("Çizginin ortası bir adanın içinde olmalı.")
            n = pa.ada_bol(katman, f.id(), cizgi)
            self._bildir(f"Ada {n} parçaya bölündü; parçalar aynı niteliklerle ayrı satır.")
        elif self.kod == "mesafe" and len(pts) >= 2:
            self._bildir(pa.olcum_metni(pts))
        elif self.kod == "alan" and len(pts) >= 3:
            g = QgsGeometry.fromPolygonXY([pts + [pts[0]]])
            self._bildir(f"Alan {g.area():,.1f} m² ({g.area() / 10000:.4f} ha), çevre {g.length():,.1f} m".replace(",", " "))

    def _tikla(self, p: QgsPointXY):
        from ..core import plan_araclari as pa
        if self.kod == "donel":
            yollar = self._yollar()
            daire, _m = pa.donel_kavsak_adasi(yollar["Yolorta"], p, self.olcu(), max(30.0, self._tol()))
            s = pa.kavsak_adasi_ekle(daire, pa.DONEL_KAVSAK)
            self._bildir(f"Dönel kavşak orta adası eklendi (R = {self.olcu():g} m, PASİF YEŞİL ALAN).")
            return s
        if self.kod in ("uzat", "yol_sil", "enkesit", "paralel", "dik_yol"):
            return self._yol_tikla(p)
        if self.kod == "boyaci":
            return self._boya(p)
        if self.kod == "yogunluk":
            return self._yogunluk_yaz(p)
        if self.kod == "sinir_otele":
            sinir = pa.plan_siniri(crs=self._plan_krs())
            if sinir is None:
                raise ValueError("Planda plan onama sınırı (PlanSiniri) yok.")
            mesafe = self.olcu() if sinir.contains(QgsGeometry.fromPointXY(p)) else -self.olcu()
            s = pa.otelenmis_sinir_ekle(mesafe, sinir=sinir, crs=self._plan_krs())
            yon = "içe" if mesafe > 0 else "dışa"
            self._bildir(f"Plan sınırı {abs(mesafe):g} m {yon} ötelendi: {s['cizgi']} çizgi, "
                         f"{s['uzunluk_m']:.1f} m ({pa.OTELENMIS_SINIR} katmanı; plan sınırı değişmedi).")
            return s
        katman, f = pa.ada_bul(p, crs=self._plan_krs())
        if f is None:
            raise ValueError("Tıklanan yerde ada yok.")
        if self.kod == "bilgi":
            self.iface.messageBar().pushInfo("Ada bilgisi", pa.ada_bilgisi(katman, f))
            self._vurgula([f.geometry()])
        elif self.kod == "esit_bol":
            n = max(2, int(round(self.olcu())))
            alanlar = pa.ada_esit_bol(katman, f.id(), n)
            fark = (max(alanlar) - min(alanlar)) / (sum(alanlar) / len(alanlar)) * 100
            self._bildir(f"Ada {n} eşit parçaya bölündü (her biri {sum(alanlar) / n:.0f} m², fark %{fark:.2f}); "
                         "parçalar aynı niteliklerle ayrı ada.")
        elif self.kod == "yesil_serit":
            s = pa.yesil_serit(katman, f.id(), self.olcu())
            self._bildir(f"{self.olcu():g} m yeşil şerit: {s['serit_m2']} m² PASİF YEŞİL ALAN, ada {s['ada_m2']} m².")
        elif self.kod == "ada_birlestir":
            if self.secim and katman is not self.secim[0][0]:
                raise ValueError("Birleşecek adalar aynı katmanda olmalı (resmî şemada önce aynı fonksiyonu verin).")
            if all(g.id() != f.id() for _k, g in self.secim):
                self.secim.append((katman, f))
            self._vurgula([g.geometry() for _k, g in self.secim])
            self.mesaj.emit(f"Ada birleştir: {len(self.secim)} ada seçili; sağ tık ya da Enter ile birleştirin.")

    def _yol_tikla(self, p):
        from ..core import plan_araclari as pa
        from ..core.mpyy_road import _alt, profil_alanlardan
        from .yol_agi_izleyici import izleme_disi
        from ..core.mpyy_road import geri_alma_etiketi
        yolorta = self._yollar()["Yolorta"]
        f, _d = pa.en_yakin_aks(yolorta, p, max(self._tol(), 2.0))
        if self.kod == "paralel" and self.kaynak is not None:
            yeni = pa.paralel_aks(self.kaynak.geometry(), p, self.olcu())
            with geri_alma_etiketi():  # yol, platform ve bölme tek Ctrl+Z
                pa.yol_ekle_parcala(yeni, profil_alanlardan(self.kaynak))
            self._bildir(f"Paralel yol çizildi ({self.olcu():g} m).")
            self.kaynak = None
            self._vurgula([])
            return
        if self.kod == "dik_yol" and self.kaynak is not None:
            tol = max(self._tol(), 0.01)
            if self.ayak is None and self.kaynak.geometry().distance(QgsGeometry.fromPointXY(p)) <= tol:
                self.ayak = p  # aks üzerinden başlanır: sırada yan
                self.mesaj.emit(f"Dik yol: yolun gideceği yana tıklayın ({self.olcu():g} m).")
                return
            yeni = self._dik_yolu(p)
            with geri_alma_etiketi():
                pa.yol_ekle_parcala(yeni, profil_alanlardan(self.kaynak))
            self._bildir(f"Dik yol çizildi ({yeni.length():.1f} m).")
            self.kaynak, self.ayak = None, None
            self._vurgula([])
            if self.rb is not None:
                self.rb.reset(QgsWkbTypes.GeometryType.LineGeometry)
            return
        if f is None:
            raise ValueError("Yakında yol aksı yok.")
        if self.kod == "dik_yol":
            self.kaynak = f
            self._vurgula([f.geometry()])
            self.mesaj.emit("Dik yol: noktaya tıklayın (aksın üzerine tıklarsanız sonra yana tıklayın).")
        elif self.kod == "paralel":
            self.kaynak = f
            self._vurgula([f.geometry()])
            self.mesaj.emit("Paralel yol: yeni yolun gideceği yana tıklayın.")
        elif self.kod == "enkesit":
            if self.kaynak is None:
                self.kaynak = pa.enkesit_al(_alt(yolorta), self._enkesitli(_alt(yolorta), f.id(),
                                                                         ("fonksiyon", "ust_grup", "alt_sinif")))
                self._vurgula([f.geometry()])
                self.mesaj.emit("Enkesit aktar: enkesitini alacak yollara tıklayın; sağ tık yeni kaynak.")
                return
            eski = self._eski(self._enkesitli(_alt(yolorta), f.id()))
            with izleme_disi():
                pa.enkesit_uygula(yolorta, f.id(), self.kaynak)
            self._ag_guncelle(eski)
            self._bildir("Enkesit aktarıldı.")
        elif self.kod == "yol_sil":
            from ..core import ultra_mod
            if ultra_mod.etkin_mi():
                # Ultra hızlı taslak kipi: yalnız aks silinir, platform ve adalar 'Ağı kur'a kalır (Yol Çiz gibi).
                with izleme_disi():
                    pa.yol_sil(yolorta, f.id())
                ultra_mod.taslak_aks_eklendi(1)
                self._bildir("Yol aksı silindi; platform ve adalar 'Ağı kur' ile güncellenir.")
                return
            eski = self._eski(self._enkesitli(_alt(yolorta), f.id()))
            with izleme_disi():
                pa.yol_sil(yolorta, f.id())
            self._ag_guncelle(eski)
            self._bildir("Yol silindi; ağ güncellendi.")
        elif self.kod == "uzat":
            # Akslar yalnız geometriyle okunur (bütün sütunlar her aksın Kontrol'ünü hesaplatırdı).
            akslar = [g.geometry() for g in yolorta.getFeatures(QgsFeatureRequest().setNoAttributes())
                      if g.id() != f.id() and g.hasGeometry()]
            yeni, islem, metre = pa.aks_uzat_kirp(f.geometry(), akslar, p, self.olcu())
            eski = self._eski(self._enkesitli(_alt(yolorta), f.id()))
            from ..maptools.mpyy_road_tool import _duzenle
            from ..core.mpyy_road import _single_like
            alt = _alt(yolorta)
            with geri_alma_etiketi():  # aks ve ağın yeniden kurulması tek Ctrl+Z
                with izleme_disi():
                    if yeni is None:
                        _duzenle(alt, "Taşan parçayı kırp", lambda: alt.deleteFeature(f.id()))
                    else:
                        _duzenle(alt, "Yolu kırp" if islem == "kirpildi" else "Yolu uzat",
                                 lambda: alt.changeGeometry(f.id(), _single_like(alt, yeni)))
                self._ag_guncelle(eski)
            self._bildir({"uzatildi": f"Yol {metre:.2f} m uzatıldı.",
                          "kirpildi": f"Yolun ucu kesişimde kırpıldı ({metre:.2f} m).",
                          "silindi": f"Kavşağı geçen {metre:.2f} m'lik taşma parçası kaldırıldı."}[islem])

    def _yogunluk_yaz(self, p):
        """Yalnız yoğunluk kipi: tıklanan konut ya da karma adaya YogunlukDeger (karmada KonutPayi da) yazılır."""
        from ..core import plan_araclari as pa
        from ..core.yogunluk_araclari import ada_sinifi, kademe_uyarisi, yogunluk_yaz
        katman, f = pa.ada_bul(p, crs=self._plan_krs())
        if f is None:
            raise ValueError("Tıklanan yerde ada yok.")
        sinif = ada_sinifi(katman, f)
        if sinif is None:
            raise ValueError("Tıklanan ada konut ya da karma (ticaret-konut ...) değil; yoğunluk yalnız onlara yazılır.")
        ayar = self.yogunluk() if self.yogunluk else {}
        deger = float(ayar.get("deger", 0.0)) or None
        pay = ayar.get("karma_pay") if sinif == "karma" else None
        if deger is None and pay is None:
            raise ValueError("Yazılacak yoğunluk değeri yok.")
        uyari = kademe_uyarisi(katman, f, sinif, deger)
        if uyari:  # başka kademedeki adaya değer sessizce yazılmaz
            raise ValueError(uyari)
        yogunluk_yaz([(katman, f.id(), sinif)], deger, pay)
        self._vurgula([f.geometry()])
        parca = [f"YogunlukDeger = {deger:g}"] if deger else []
        if pay is not None:
            parca.append(f"konut payı %{pay:g}")
        self._bildir(f"{pa.ada_fonksiyonu(katman, f) or 'Ada'}: " + ", ".join(parca) + ".")

    def _boya(self, p):
        from ..core import plan_araclari as pa
        katman, f = pa.ada_bul(p, crs=self._plan_krs())
        if f is None:
            raise ValueError("Tıklanan yerde ada yok.")
        if self.palet:
            stil = pa.fonksiyon_stili(self.palet, katman)
            ayar = self.yogunluk() if self.yogunluk else None
            parca = palet_yogunlugu(stil, katman, f, ayar)
            pa.stil_uygula(stil, katman, f.id())
            self._bildir(f"Ada: {self.ad.removeprefix('Palet: ')}" + "".join(f", {x}" for x in parca) + ".")
            return
        if self.kaynak is None:
            self.kaynak = pa.stil_al(katman, f)
            self._vurgula([f.geometry()])
            self.mesaj.emit(f"Stil boyacısı: {self.kaynak['fonksiyon']} — boyanacak adalara tıklayın; sağ tık yeni kaynak.")
            return
        pa.stil_uygula(self.kaynak, katman, f.id())
        self._bildir(f"Ada boyandı: {self.kaynak['fonksiyon']}.")


# ---------------------------------------------------------------------------
# Simgeler
# ---------------------------------------------------------------------------
def arac_simgesi(kod: str, renk: str = "#1f2937") -> QIcon:
    """48 piksellik sade simgeler (tema rengiyle)."""
    pm = QPixmap(48, 48)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    kalem = QPen(QColor(renk))
    kalem.setWidthF(3.0)
    kalem.setCapStyle(Qt.PenCapStyle.RoundCap)
    kalem.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(kalem)
    yesil = QColor(22, 163, 74)

    def yol(x1, y1, x2, y2, w=10):
        k = QPen(QColor(renk))
        k.setWidthF(w)
        k.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(k)
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
        p.setPen(kalem)

    if kod == "donel":
        yol(0, 24, 48, 24)
        yol(24, 0, 24, 48)
        p.setBrush(QColor(renk))
        p.drawEllipse(QRectF(9, 9, 30, 30))
        p.setBrush(yesil)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(16, 16, 16, 16))
    elif kod == "kavsak_adasi":
        yol(0, 24, 48, 24, 16)
        p.setBrush(yesil)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF([QPointF(14, 20), QPointF(34, 20), QPointF(24, 30)]))
    elif kod == "paralel":
        yol(4, 14, 44, 14, 6)
        k = QPen(QColor(renk))
        k.setWidthF(6)
        k.setStyle(Qt.PenStyle.DashLine)
        p.setPen(k)
        p.drawLine(QPointF(4, 36), QPointF(44, 36))
    elif kod == "uzat":  # uzat / kırp: kesik uzantı ve aksın ötesinde kırpılan uç (kırmızı)
        yol(4, 24, 28, 24, 6)
        yol(38, 4, 38, 44, 6)
        k = QPen(QColor(220, 38, 38))
        k.setWidthF(3)
        p.setPen(k)
        p.drawLine(QPointF(42, 24), QPointF(47, 24))
        p.setPen(kalem)
        k = QPen(QColor(renk))
        k.setWidthF(3)
        k.setStyle(Qt.PenStyle.DotLine)
        p.setPen(k)
        p.drawLine(QPointF(30, 24), QPointF(35, 24))
    elif kod == "enkesit":
        for y, w in ((14, 8), (34, 8)):
            yol(4, y, 30, y, w)
        p.drawLine(QPointF(36, 12), QPointF(44, 20))
        p.drawLine(QPointF(44, 20), QPointF(36, 28))
        p.drawLine(QPointF(36, 36), QPointF(44, 36))
    elif kod == "yol_sil":
        yol(4, 24, 44, 24, 10)
        k = QPen(QColor(220, 38, 38))
        k.setWidthF(4)
        p.setPen(k)
        p.drawLine(QPointF(14, 10), QPointF(34, 38))
        p.drawLine(QPointF(34, 10), QPointF(14, 38))
    elif kod in ("ada_bol", "ada_birlestir", "yesil_serit", "bilgi", "boyaci"):
        p.drawRoundedRect(QRectF(6, 8, 36, 32), 4, 4)
        if kod == "ada_bol":
            k = QPen(QColor(220, 38, 38))
            k.setWidthF(3)
            k.setStyle(Qt.PenStyle.DashLine)
            p.setPen(k)
            p.drawLine(QPointF(30, 4), QPointF(18, 44))
        elif kod == "ada_birlestir":
            p.drawLine(QPointF(24, 8), QPointF(24, 40))
            k = QPen(QColor(22, 163, 74))
            k.setWidthF(3.5)
            p.setPen(k)
            p.drawLine(QPointF(17, 24), QPointF(31, 24))
            p.drawLine(QPointF(24, 17), QPointF(24, 31))
        elif kod == "yesil_serit":
            k = QPen(yesil)
            k.setWidthF(6)
            p.setPen(k)
            p.drawRoundedRect(QRectF(10, 12, 28, 24), 2, 2)
        elif kod == "bilgi":  # "i" şekille: yazı tipine bağlı değil
            p.setBrush(QColor(renk))
            p.drawEllipse(QRectF(21.5, 13, 5, 5))
            k = QPen(QColor(renk))
            k.setWidthF(4.5)
            p.setPen(k)
            p.drawLine(QPointF(24, 22), QPointF(24, 34))
        else:  # boyacı: fırça
            p.setBrush(QColor(234, 179, 8))
            p.drawRect(QRectF(14, 2, 20, 12))
            p.setBrush(QColor(renk))
            p.drawRect(QRectF(21, 14, 6, 20))
            yol_ = QPainterPath()
            yol_.addRoundedRect(QRectF(18, 34, 12, 10), 2, 2)
            p.drawPath(yol_)
    elif kod == "dik_yol":  # yatay yol, ona dik inen kesik yol ve dik açı işareti
        yol(4, 36, 44, 36, 6)
        k = QPen(QColor(renk))
        k.setWidthF(5)
        k.setStyle(Qt.PenStyle.DashLine)
        p.setPen(k)
        p.drawLine(QPointF(22, 33), QPointF(22, 4))
        p.setPen(kalem)
        p.drawPolyline(QPolygonF([QPointF(22, 25), QPointF(30, 25), QPointF(30, 33)]))
    elif kod == "esit_bol":  # ada ve iki kesik kesimle üç eşit şerit
        p.drawRoundedRect(QRectF(4, 10, 40, 28), 4, 4)
        k = QPen(QColor(220, 38, 38))
        k.setWidthF(3)
        k.setStyle(Qt.PenStyle.DashLine)
        p.setPen(k)
        for x in (17.3, 30.7):
            p.drawLine(QPointF(x, 6), QPointF(x, 42))
    elif kod == "ust_kes":  # yeni ada (dolu, üstte) alttaki adayı (çerçeve) keser
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(4, 4, 26, 26))
        p.setBrush(QColor(renk))
        p.drawRect(QRectF(18, 18, 26, 26))
    elif kod == "sinir_otele":  # plan sınırı ve içinde ötelenmiş kesik sınır
        p.drawRect(QRectF(4, 4, 40, 40))
        k = QPen(QColor(220, 38, 38))
        k.setWidthF(3)
        k.setStyle(Qt.PenStyle.DashLine)
        p.setPen(k)
        p.drawRect(QRectF(13, 13, 22, 22))
    elif kod == "mesafe":
        p.drawLine(QPointF(4, 30), QPointF(44, 30))
        for x in (4, 14, 24, 34, 44):
            p.drawLine(QPointF(x, 30), QPointF(x, 22 if x in (4, 24, 44) else 26))
    elif kod == "alan":
        p.setBrush(QColor(37, 99, 235, 60))
        p.drawPolygon(QPolygonF([QPointF(6, 38), QPointF(14, 8), QPointF(40, 14), QPointF(42, 40)]))
    p.end()
    return QIcon(pm)


def statu_simgesi(harf: str | None, renk: str = "#1f2937") -> QIcon:
    """Statü düğmesi: kesik çizgili sınır ve plan notlarındaki kısa ad (Y, K, S); harf yoksa bayrak (Statü ata)."""
    from qgis.PyQt.QtGui import QFont
    pm = QPixmap(48, 48)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    kalem = QPen(QColor(renk))
    kalem.setWidthF(3.0)
    kalem.setStyle(Qt.PenStyle.DashLine)
    p.setPen(kalem)
    p.drawRoundedRect(QRectF(4, 4, 40, 40), 6, 6)
    if harf:
        yazi = QFont("Arial")
        yazi.setPixelSize(24)
        yazi.setBold(True)
        p.setFont(yazi)
        p.setPen(QPen(QColor(renk)))
        p.drawText(QRectF(4, 4, 40, 40), Qt.AlignmentFlag.AlignCenter, harf)
    else:  # bayrak: başka statü ata
        p.setPen(QPen(QColor(renk), 3.0))
        p.drawLine(QPointF(17, 12), QPointF(17, 36))
        p.setBrush(QColor(renk))
        p.drawPolygon(QPolygonF([QPointF(17, 12), QPointF(33, 17), QPointF(17, 23)]))
    p.end()
    return QIcon(pm)


def yogunluk_simgesi(kod: str, renk: str = "#1f2937") -> QIcon:
    """Yoğunluk şeridi düğmeleri (48 piksel, tema rengiyle): yaz (kalem ve sayı), yalniz (damla), oner (ampul),
    uygula (onay işareti)."""
    from qgis.PyQt.QtGui import QFont
    pm = QPixmap(48, 48)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    kalem = QPen(QColor(renk))
    kalem.setWidthF(3.5)
    kalem.setCapStyle(Qt.PenCapStyle.RoundCap)
    kalem.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(kalem)
    mavi = QColor(37, 99, 235)
    if kod == "yaz":  # eğik kalem (sağ üst) ve altta sayı
        gov = QPolygonF([QPointF(26, 22), QPointF(36, 4), QPointF(44, 9), QPointF(34, 27)])
        p.setBrush(QColor(renk))
        p.drawPolygon(gov)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(QPointF(26, 22), QPointF(22, 30))
        p.drawLine(QPointF(22, 30), QPointF(34, 27))
        yazi = QFont("Arial")
        yazi.setPixelSize(22)
        yazi.setBold(True)
        p.setFont(yazi)
        p.drawText(QRectF(2, 24, 26, 22), Qt.AlignmentFlag.AlignCenter, "12")
    elif kod == "yalniz":  # damla: alt yarısı dolu
        damla = QPainterPath()
        damla.moveTo(24, 4)
        damla.cubicTo(24, 4, 8, 22, 8, 31)
        damla.cubicTo(8, 40, 15, 45, 24, 45)
        damla.cubicTo(33, 45, 40, 40, 40, 31)
        damla.cubicTo(40, 22, 24, 4, 24, 4)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(damla)
        p.save()
        p.setClipRect(QRectF(0, 28, 48, 20))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(mavi)
        p.drawPath(damla)
        p.restore()
    elif kod == "oner":  # ampul
        p.setBrush(QColor(234, 179, 8, 150))
        p.drawEllipse(QRectF(10, 4, 28, 28))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(QPointF(17, 38), QPointF(31, 38))
        p.drawLine(QPointF(19, 44), QPointF(29, 44))
        p.drawLine(QPointF(18, 31), QPointF(18, 38))
        p.drawLine(QPointF(30, 31), QPointF(30, 38))
    elif kod == "uygula":  # onay işareti
        k = QPen(QColor(22, 163, 74))
        k.setWidthF(6)
        k.setCapStyle(Qt.PenCapStyle.RoundCap)
        k.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(k)
        p.drawPolyline(QPolygonF([QPointF(8, 25), QPointF(19, 36), QPointF(40, 11)]))
    p.end()
    return QIcon(pm)


# ---------------------------------------------------------------------------
# Düzenlenebilir hızlı fonksiyon paleti (varsayılan PALET_GRUPLARI korunur)
# ---------------------------------------------------------------------------
PALET_AYAR_ANAHTARI = "pln3113_nip/hizli_palet_ozel"


def palet_secenekleri() -> list:
    """Palet düzenleyicide seçilebilecek bütün fonksiyonlar: [(grup_adi, [(kisa_ad, anahtar), ...])].

    Önce varsayılan PALET_GRUPLARI sırasıyla gelir; ardından katalogdaki diğer bütün ada fonksiyonları
    alt sınıfına göre gruplanır. Aynı anahtar yinelenmez.
    """
    from .mpyy_road_tool import ada_fonksiyonlari
    gruplar = []
    gorulen = set()
    for grup, ogeler in PALET_GRUPLARI:
        liste = []
        for kisa, anahtar in ogeler:
            gorulen.add(anahtar)
            liste.append((kisa, anahtar))
        gruplar.append([grup, liste])
    diger = {}
    for satir in ada_fonksiyonlari():
        fonk = satir["fonksiyon"]
        if fonk in gorulen:
            continue
        gorulen.add(fonk)
        grup_adi = (satir.get("detay_alt_sinifi") or satir.get("detay_sinifi") or "Diğer").strip()
        diger.setdefault(grup_adi, []).append((fonk, fonk))
    for grup_adi in sorted(diger):
        gruplar.append([grup_adi, diger[grup_adi]])
    return [(g, tuple(ogeler)) for g, ogeler in gruplar]


def _kayitli_palet_anahtarlari(settings=None) -> list | None:
    """QSettings'te saklı özel palet anahtarları listesi; özel ayar yoksa None."""
    import json
    from qgis.PyQt.QtCore import QSettings
    s = settings if settings is not None else QSettings()
    ham = s.value(PALET_AYAR_ANAHTARI, None)
    if not ham:
        return None
    try:
        veri = json.loads(ham) if isinstance(ham, str) else list(ham)
        if isinstance(veri, list) and veri:
            return [str(x) for x in veri if str(x).strip()]
    except (TypeError, ValueError):
        pass
    return None


def palet_ayari_kaydet(anahtarlar: list | None, settings=None) -> None:
    """Özel palet seçimini QSettings'e yazar; None ya da varsayılanla aynıysa ayarı temizler."""
    import json
    from qgis.PyQt.QtCore import QSettings
    s = settings if settings is not None else QSettings()
    varsayilan = [f for _k, f in PALET]
    if not anahtarlar or list(anahtarlar) == varsayilan:
        s.remove(PALET_AYAR_ANAHTARI)
    else:
        s.setValue(PALET_AYAR_ANAHTARI, json.dumps(list(anahtarlar), ensure_ascii=False))


def aktif_palet_gruplari(settings=None) -> tuple:
    """Hızlı fonksiyon paletinde gösterilecek gruplar. Özel seçim yoksa PALET_GRUPLARI aynen döner."""
    secili = _kayitli_palet_anahtarlari(settings)
    if not secili:
        return PALET_GRUPLARI
    secili_kume = set(secili)
    out = []
    for grup, ogeler in palet_secenekleri():
        kalan = tuple((kisa, an) for kisa, an in ogeler if an in secili_kume)
        if kalan:
            out.append((grup, kalan))
    return tuple(out) if out else PALET_GRUPLARI


def palet_duzenle_penceresi(parent=None, settings=None):
    """Kullanıcının hızlı fonksiyon paletinde hangi kullanımların görüneceğini seçeceği pencere.

    Onaylanırsa seçili anahtarlar listesini döndürür; iptal edilirse None.
    """
    from qgis.PyQt.QtCore import QSize
    from qgis.PyQt.QtWidgets import (
        QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    )
    from ..core.plan_araclari import palet_coz
    from ..core.tire_constants import norm_tr

    dlg = QDialog(parent)
    dlg.setWindowTitle("Hızlı Fonksiyon Paletini Düzenle")
    dlg.resize(520, 560)
    lay = QVBoxLayout(dlg)
    lay.setSpacing(8)

    aciklama = QLabel("Hızlı fonksiyon paletinde görünmesini istediğiniz arazi kullanımlarını işaretleyin. "
                      "Seçiminiz kaydedilir; istediğiniz zaman varsayılana dönebilirsiniz.")
    aciklama.setWordWrap(True)
    lay.addWidget(aciklama)

    txt_ara = QLineEdit()
    txt_ara.setPlaceholderText("Kullanım ara (ör. sanayi, otopark, park, konut)...")
    txt_ara.setClearButtonEnabled(True)
    lay.addWidget(txt_ara)

    agac = QTreeWidget()
    agac.setHeaderHidden(True)
    agac.setIconSize(QSize(18, 18))
    agac.setRootIsDecorated(True)
    lay.addWidget(agac, 1)

    aktif_kume = {an for _g, ogeler in aktif_palet_gruplari(settings) for _k, an in ogeler}
    varsayilan_kume = {f for _k, f in PALET}
    tum_ogeler = []

    for grup, ogeler in palet_secenekleri():
        ust = QTreeWidgetItem([grup])
        ust.setFlags(ust.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        font = ust.font(0)
        font.setBold(True)
        ust.setFont(0, font)
        agac.addTopLevelItem(ust)
        any_checked = False
        for kisa, anahtar in ogeler:
            fonk_adi, kodlar = palet_coz(anahtar)
            etiket = kisa if kisa == fonk_adi else f"{kisa} — {fonk_adi}"
            cocuk = QTreeWidgetItem([etiket])
            cocuk.setFlags(cocuk.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            sec = anahtar in aktif_kume
            cocuk.setCheckState(0, Qt.CheckState.Checked if sec else Qt.CheckState.Unchecked)
            cocuk.setData(0, Qt.ItemDataRole.UserRole, anahtar)
            cocuk.setIcon(0, palet_simgesi(anahtar, 24))
            cocuk.setToolTip(0, fonk_adi + "".join(f"\n{k} = {v}" for k, v in kodlar.items()))
            ust.addChild(cocuk)
            tum_ogeler.append((ust, cocuk, norm_tr(f"{grup} {etiket} {fonk_adi}")))
            if sec:
                any_checked = True
        ust.setExpanded(any_checked)

    lbl_sayac = QLabel()
    lay.addWidget(lbl_sayac)

    alt_bar = QHBoxLayout()
    btn_varsayilan = QPushButton("Varsayılana döndür")
    btn_iptal = QPushButton("İptal")
    btn_kaydet = QPushButton("Kaydet")
    btn_kaydet.setDefault(True)
    alt_bar.addWidget(btn_varsayilan)
    alt_bar.addStretch(1)
    alt_bar.addWidget(btn_iptal)
    alt_bar.addWidget(btn_kaydet)
    lay.addLayout(alt_bar)

    def _sayac_guncelle(*_):
        n = sum(1 for _u, c, _t in tum_ogeler if c.checkState(0) == Qt.CheckState.Checked)
        lbl_sayac.setText(f"Seçili kullanım: {n}" if n else "En az bir kullanım seçin.")
        btn_kaydet.setEnabled(n > 0)

    agac.itemChanged.connect(_sayac_guncelle)
    _sayac_guncelle()

    def _filtrele(metin: str):
        q = norm_tr(metin)
        gorunen_ust = set()
        for ust, cocuk, aranacak in tum_ogeler:
            uyar = (not q) or (q in aranacak)
            cocuk.setHidden(not uyar)
            if uyar:
                gorunen_ust.add(id(ust))
        for i in range(agac.topLevelItemCount()):
            ust = agac.topLevelItem(i)
            gorunur = id(ust) in gorunen_ust
            ust.setHidden(not gorunur)
            if q and gorunur:
                ust.setExpanded(True)

    txt_ara.textChanged.connect(_filtrele)

    def _varsayilana_don():
        agac.blockSignals(True)
        for _u, cocuk, _t in tum_ogeler:
            an = cocuk.data(0, Qt.ItemDataRole.UserRole)
            cocuk.setCheckState(0, Qt.CheckState.Checked if an in varsayilan_kume else Qt.CheckState.Unchecked)
        agac.blockSignals(False)
        _sayac_guncelle()

    btn_varsayilan.clicked.connect(_varsayilana_don)
    btn_iptal.clicked.connect(dlg.reject)
    btn_kaydet.clicked.connect(dlg.accept)

    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    secilenler = [c.data(0, Qt.ItemDataRole.UserRole) for _u, c, _t in tum_ogeler
                  if c.checkState(0) == Qt.CheckState.Checked]
    return secilenler if secilenler else None
