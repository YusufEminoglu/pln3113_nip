# -*- coding: utf-8 -*-
"""PLN3113 NİP ve Kentsel Analiz DockWidget Arayüzü.

PLN3113 - pln3113_nip
"""
from __future__ import annotations

import contextlib
import html
import os
import time
try:
    import processing
except ImportError:
    processing = None
from qgis.PyQt.QtCore import QSize, Qt, QTimer, QUrl
from qgis.PyQt.QtGui import QColor, QDesktopServices, QFont, QIcon
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QStyledItemDelegate,
    QTabWidget,
    QTableWidget,
    QToolButton,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QWidgetAction
)
from qgis.core import (
    NULL,
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsFillSymbol,
    QgsGeometry,
    QgsGraduatedSymbolRenderer,
    QgsMarkerSymbol,
    QgsPointXY,
    QgsProject,
    QgsSettings,
    QgsRasterLayer,
    QgsRendererCategory,
    QgsRendererRange,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.gui import QgsFieldComboBox, QgsMapLayerComboBox, QgsProjectionSelectionWidget

from .core.arayuz import sayi, sutun_kutusunu_ayarla, yuzde
from .core.compat import (
    FIELD_DOUBLE,
    FIELD_INT,
    FIELD_STRING,
    katman_suzgeci,
    mekansal_indeks_olustur,
    mekansal_indeks_var_mi,
    ozellik_istegi,
    silindi_mi,
)
from .core.cleaner import GeometryCleanerEngine
from .core.field_estimator import FieldEstimatorEngine
from .core.gunluk import hata_kaydet, hatayi_kaydet_ve_gec, uyari_goster
from .core.nip_calculator import (
    ONERILEN_SINIR_KIPI,
    SINIR_KIPI_ACIKLAMALARI,
    SINIR_KIPLERI,
    NipCalculatorEngine,
    build_distance_area,
    measure_road_polygons,
    yol_kirilim_satirlari,
    prepare_boundary_and_roads,
    yol_alani_aciklamasi,
)
from .core.nip_dashboard_builder import EXTERNAL_HOSTS, open_nip_dashboard, build_nip_dashboard_html
from .core.nip_workspace import (
    create_nip_workspace,
    load_nip_layers,
    SCHEMA_MPYY_117,
    SCHEMA_BIRLESIK,
    SCHEMA_YEREL_NIP,
    create_nip_drawing_workspace,
    find_mpyy_layer,
    load_nip_drawing_layers,
)
from .maptools.mpyy_road_panel import YolProfilPaneli
from .maptools.mpyy_road_tool import MpyyYolCizimAraci
from .core.symbology_manager import (
    apply_mpyy_qml_style,
    style_detour_barrier,
    style_facility_adequacy_points,
    style_fca_demand_points,
    style_front_facade,
    style_isochrone_bands,
    style_nip_denetim,
    style_od_and_centrality,
    style_road_junctions,
    style_road_platform,
    style_road_polygons,
    style_scenario_diff_network,
    style_service_area,
    style_space_syntax,
    style_validity_error_points,
)
from .core.tire_constants import (
    get_default_dop_rule,
    get_default_employment_rule,
    get_default_trip_rule,
    norm_tr
)
from .ui_theme import (
    apply_native_editor_theme,
    chip_css,
    chunk_css,
    hex_colors,
    note_css,
    studio_stylesheet,
    tekerlek_korumasi,
    text_css,
)

# Scoped Qt enums (fully compatible across Qt5 and Qt6)
_POINTING_HAND = Qt.CursorShape.PointingHandCursor
_CHECKED = Qt.CheckState.Checked
_UNCHECKED = Qt.CheckState.Unchecked
_ITEM_USER_CHECKABLE = Qt.ItemFlag.ItemIsUserCheckable
_ITEM_EDITABLE = Qt.ItemFlag.ItemIsEditable
_ALIGN_CENTER = Qt.AlignmentFlag.AlignCenter
_SCROLL_OFF = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
_NO_FRAME = QFrame.Shape.NoFrame
_VIEW_MODE_ICON = QListView.ViewMode.IconMode
_MOVEMENT_STATIC = QListView.Movement.Static

class _KisaEtiket(QLabel):
    """Tek satırlık, genişliğe göre kısaltılan etiket: text() tam metni verir, ipucu (belirtilmedikçe) tam metindir."""

    def __init__(self, metin="", gizle_bos=False, parent=None):
        super().__init__(parent)
        self._gizle_bos = gizle_bos
        self._tam = ""
        self._ozel_ipucu = False
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(8)
        self.setText(metin)

    def text(self):
        return self._tam

    def setText(self, metin):
        self._tam = metin
        if self._gizle_bos:
            self.setVisible(bool(metin))
        self._kisalt()

    def setOzelIpucu(self, ipucu):
        """Tam metinden farklı bir ipucu (boş: tam metin)."""
        self._ozel_ipucu = bool(ipucu)
        self.setToolTip(ipucu or self._tam)

    def resizeEvent(self, olay):
        super().resizeEvent(olay)
        self._kisalt()

    def _kisalt(self):
        QLabel.setText(self, self.fontMetrics().elidedText(self._tam, Qt.TextElideMode.ElideRight, max(self.width(), 8)))
        if not self._ozel_ipucu:
            self.setToolTip(self._tam)


PLUGIN_DIR = os.path.dirname(__file__)


DOCK_TITLE = "PLN3113 NİP Analiz Stüdyosu"

# Contract C1 methods (core/projection.py) with their Turkish labels.
PROJECTION_METHODS = (
    ("aritmetik", "Aritmetik (doğrusal artış)"),
    ("geometrik", "Geometrik (sabit oranlı artış)"),
    ("iller_bankasi", "İller Bankası yöntemi"),
    ("regresyon", "En küçük kareler (doğrusal regresyon)"),
    ("polinom", "Polinom (2. derece)"),
    ("lojistik", "Lojistik (doyum sınırlı)"),
)

# Processing tools reached from the projection page (contract C1 ids).
LINKED_ALGORITHMS = (
    ("nufus_projeksiyonu", "Projeksiyon aracı (tablo çıktısı)",
     "Aynı projeksiyonu bütün yöntemler için Processing aracıyla tablo olarak üretir."),
    ("kohort_projeksiyonu", "Kohort-bileşen projeksiyonu",
     "Yaş gruplarıyla, doğum, ölüm ve göçle beş yıllık adımlarla projeksiyon."),
    ("mahalle_dagitimi", "Mahalle dağıtımı",
     "Hedef nüfusu mahallelere oransal, bölge payına ya da kapasiteye göre dağıtır."),
    ("kirilganlik_endeksi", "Kırılganlık endeksi",
     "Pay ve payda göstergelerinden bileşik kırılganlık endeksini mahalle katmanına yazar."),
)


def _get_plugin_version() -> str:
    """Read version dynamically from metadata.txt."""
    meta_path = os.path.join(PLUGIN_DIR, "metadata.txt")
    if os.path.exists(meta_path):
        import configparser
        cp = configparser.ConfigParser()
        with contextlib.suppress(OSError, UnicodeError, configparser.Error):  # okunamayan metadata: varsayılan
            cp.read(meta_path, encoding="utf-8")
            return cp.get("general", "version", fallback="1.1.3")
    return "1.1.3"


YENI_SATIR = chr(10)

class _TabsAdapter:
    """Compatibility adapter for test suites or scripts calling dock.tabs."""

    def __init__(self, dock):
        self._dock = dock

    def count(self) -> int:
        return self._dock.nav_list.count()

    def currentIndex(self) -> int:
        return self._dock.main_stack.currentIndex()

    def setCurrentIndex(self, index: int) -> None:
        self._dock.set_page(index)

    def tabText(self, index: int) -> str:
        item = self._dock.nav_list.item(index)
        return item.text() if item else ""


class _SayfaYigini(QStackedWidget):
    """Kaydırma alanındaki sayfa yığını. QStackedLayout yüksekliği bütün sayfaların en uzununa göre verir
    (heightForWidth); kısa sayfa o boya uzar, altında boş kaydırma kalır, tablolu kutular boşluğu doldururdu.
    Burada yükseklik yalnız görünen sayfaya göredir."""

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt adı
        sayfa = self.currentWidget()
        if sayfa is None:
            return super().heightForWidth(width)
        yukseklik = sayfa.heightForWidth(width) if sayfa.hasHeightForWidth() else -1
        return yukseklik if yukseklik >= 0 else sayfa.sizeHint().height()


DOP_SINIFI_SECENEKLERI = (
    "Tahsis (özel)",
    "Kamu kesintisi",
    "Harice ayrılan (DOP dışı)",
)


def _dop_sinifi_indeksi(item: QTableWidgetItem | None) -> int:
    """Kurallar tablosundaki DOP sınıfı hücresinin seçenek indeksi (0, 1, 2)."""
    if item is None:
        return 0
    veri = item.data(Qt.ItemDataRole.UserRole)
    if isinstance(veri, int) and 0 <= veri < len(DOP_SINIFI_SECENEKLERI):
        return veri
    metin = item.text().strip()
    if metin in DOP_SINIFI_SECENEKLERI:
        return DOP_SINIFI_SECENEKLERI.index(metin)
    return 0


class _DopSinifiDelegate(QStyledItemDelegate):
    """Kurallar tablosunun DOP sınıfı sütununda yalnız düzenlenirken açılan açılır kutu.

    Her satıra kalıcı QComboBox (cellWidget) koymak yerine hafif QTableWidgetItem kullanılır;
    kullanıcı hücreye tıklayınca düzenleyici açılır ve seçimi modele yazar.
    """

    def createEditor(self, parent, option, index):  # noqa: N802 - Qt adı
        combo = QComboBox(parent)
        combo.addItems(list(DOP_SINIFI_SECENEKLERI))
        combo.setToolTip(
            "Fonksiyonun DOP sınıfı: tahsis edilen özel alan, kamu kesintisi ya da "
            "düzenleme sahası dışında kalan alan.")
        combo.activated.connect(lambda _i, ed=combo: self._secildi(ed))
        return combo

    def _secildi(self, editor: QComboBox) -> None:
        self.commitData.emit(editor)
        self.closeEditor.emit(editor)

    def setEditorData(self, editor, index):  # noqa: N802 - Qt adı
        veri = index.data(Qt.ItemDataRole.UserRole)
        if not isinstance(veri, int) or not (0 <= veri < len(DOP_SINIFI_SECENEKLERI)):
            metin = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            veri = DOP_SINIFI_SECENEKLERI.index(metin) if metin in DOP_SINIFI_SECENEKLERI else 0
        editor.blockSignals(True)
        editor.setCurrentIndex(veri)
        editor.blockSignals(False)

    def setModelData(self, editor, model, index):  # noqa: N802 - Qt adı
        secilen = editor.currentIndex()
        model.setData(index, editor.currentText(), Qt.ItemDataRole.DisplayRole)
        model.setData(index, secilen, Qt.ItemDataRole.UserRole)

    def updateEditorGeometry(self, editor, option, index):  # noqa: N802 - Qt adı
        editor.setGeometry(option.rect)


class TireNipDockWidget(QDockWidget):
    """PLN3113 NİP ve Kentsel Analiz Stüdyosu ana dock paneli.

    (Sınıf ve nesne adı eski sürümlerle uyum ve kayıtlı pencere düzeni için korunur.)
    """

    #: Büyük katman eşiği: bu sayının üstünde ağır otomatik taramalar kullanıcı onayına bırakılır.
    BUYUK_KATMAN_ESIGI = 5000

    def __init__(self, iface, parent=None):
        super().__init__(DOCK_TITLE, parent)
        self.iface = iface
        self.setObjectName("TireNipDockWidget")
        self._c = hex_colors()
        self.setStyleSheet(studio_stylesheet())
        self._last_projection = None
        self._pending_handlers = []
        self._ui_hazirlaniyor = True
        self._hazir_sayfalar = set()
        self._rules_dirty = True
        self._ag_gorevi = None
        self._ag_durumu_damga = None
        self._hizli_oneri_gosterildi = False
        self._indeks_uyarilan = set()
        self._olcek_esitleniyor = False
        self._olcek_esitleme_bekliyor = False

        self._last_nip_summary = None
        self._last_nip_html = ""
        self.last_field_out_layer = None

        self._setup_ui()
        # Plan bilançosu sayfası görünür olunca eskimiş özet hesaplanır (panel açılınca da).
        self.visibilityChanged.connect(self._bilanco_sayfa_degisti)

    def set_page(self, index: int) -> None:
        """Switch current navigation page."""
        if 0 <= index < self.nav_list.count():
            self.nav_list.setCurrentRow(index)
            self.main_stack.setCurrentIndex(index)

    def _setup_ui(self):
        container = QWidget()
        container.setObjectName("nipRoot")
        main_layout = QVBoxLayout(container)
        main_layout.setContentsMargins(4, 4, 4, 4)
        main_layout.setSpacing(4)

        # 1. HEADER BANNER
        header_frame = QFrame()
        header_frame.setObjectName("nipHeaderFrame")
        header_layout = QHBoxLayout(header_frame)
        header_layout.setContentsMargins(6, 4, 6, 4)
        header_layout.setSpacing(8)

        icon_label = QLabel()
        icon_label.setObjectName("nipAvatarLabel")
        avatar_path = os.path.join(PLUGIN_DIR, "icons", "avatar.png")
        if not os.path.exists(avatar_path):
            avatar_path = os.path.join(PLUGIN_DIR, "icons", "icon.png")
        if os.path.exists(avatar_path):
            icon_label.setPixmap(QIcon(avatar_path).pixmap(34, 34))
        icon_label.setToolTip("Stüdyo Koordinatörü & PlanX Studio")
        header_layout.addWidget(icon_label)

        title_box = QVBoxLayout()
        title_box.setSpacing(1)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        lbl_title = QLabel(DOCK_TITLE)
        lbl_title.setObjectName("nipHeroTitle")
        title_row.addWidget(lbl_title, 1)

        badge_version = QLabel(f"v{_get_plugin_version()}")
        badge_version.setObjectName("nipVersionBadge")
        title_row.addWidget(badge_version)
        title_box.addLayout(title_row)

        lbl_sub = QLabel("PLN3113 Şehir Planlama Projesi III")
        lbl_sub.setObjectName("nipHeaderSubtitle")
        title_box.addWidget(lbl_sub)
        header_layout.addLayout(title_box, 1)

        main_layout.addWidget(header_frame)

        # 2. BODY SPLIT: VERTICAL NAV RAIL + CONTENT STACK
        body_widget = QWidget()
        body_layout = QHBoxLayout(body_widget)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(4)

        # Vertical Navigation Rail (scrolls when the dock is short)
        self.nav_list = QListWidget()
        self.nav_list.setObjectName("nipNavRail")
        self.nav_list.setFixedWidth(64)
        self.nav_list.setViewMode(_VIEW_MODE_ICON)
        self.nav_list.setIconSize(QSize(22, 22))
        self.nav_list.setMovement(_MOVEMENT_STATIC)
        self.nav_list.setHorizontalScrollBarPolicy(_SCROLL_OFF)
        self.nav_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.nav_list.setSpacing(2)

        nav_items = [
            ("nav_geometry.png", "Geometri", "1. Geometri onarımı ve kopya ayıklama", self._create_tab_cleaner),
            ("nav_database.png", "Veritabanı", "2. Plan veritabanı (GeoPackage), denetim ve e-Plan aktarımı",
             self._create_tab_database),
            ("nav_draw.png", "Plan Çiz", "3. Plan Çiz: yollar, kavşaklar, adalar ve plan fonksiyonu", self._create_tab_plan),
            ("nav_roads.png", "Yollar", "4. Yol araçları: toplu platform, ada kenarlarından ada, meri plan aktarımı, "
                                        "MPYY dışı aks katmanları", self._create_tab_roads),
            ("nav_population.png", "Nüfus", "5. Nüfus projeksiyonu, kohort, mahalle dağıtımı ve kırılganlık",
             self._create_tab_projection),
            ("nav_nip.png", "NİP & DOP", "6. NİP nüfusu, Ek-2 donatı yeterliliği ve DOP", self._create_tab_nip),
            ("nav_irdeleme.png", "İrdeleme", "7. İrdeleme: plan veritabanından tek tıkla ağ, erişim, konut ve "
                                             "ilişki irdelemeleri", self._create_tab_irdeleme),
            ("nav_ek2.png", "Ek-2 Kıyas", "8. Ek-2 kıyası: fiziki mevcut durum, meri plan ve revizyon planı",
             self._create_tab_ek2),
            ("nav_building.png", "Saha/Yapı", "9. Saha ve yapı: fiili nüfus, istihdam ve yapılaşma", self._create_tab_field),
            ("nav_network.png", "Ağ", "10. Ulaşım ağı: Space Syntax, merkezilik, OD, izokron, 2SFCA, A/B ve ön cephe",
             self._create_tab_network),
            ("nav_guide.png", "Rehber", "11. Kullanım rehberi, Ek-2 standartları ve mevzuat", self._create_tab_guide),
        ]

        self.main_stack = _SayfaYigini()
        self.main_stack.setObjectName("nipMainStack")
        for icon_file, text, tip, factory in nav_items:
            icon_p = os.path.join(PLUGIN_DIR, "icons", icon_file)
            item = QListWidgetItem(QIcon(icon_p) if os.path.exists(icon_p) else QIcon(), text)
            item.setToolTip(tip)
            item.setTextAlignment(_ALIGN_CENTER)
            item.setSizeHint(QSize(56, 46))
            self.nav_list.addItem(item)
            self.main_stack.addWidget(factory())
        sayfalar = [f for _i, _t, _tip, f in nav_items]
        self.plan_page_index = sayfalar.index(self._create_tab_plan)
        self.roads_page_index = sayfalar.index(self._create_tab_roads)
        self.projection_page_index = sayfalar.index(self._create_tab_projection)
        self.nip_page_index = sayfalar.index(self._create_tab_nip)
        self.irdeleme_page_index = sayfalar.index(self._create_tab_irdeleme)
        self.field_page_index = sayfalar.index(self._create_tab_field)
        self.ek2_page_index = sayfalar.index(self._create_tab_ek2)
        self.network_page_index = sayfalar.index(self._create_tab_network)

        body_layout.addWidget(self.nav_list)

        stack_scroll = QScrollArea()
        stack_scroll.setObjectName("nipStackScroll")
        stack_scroll.setWidgetResizable(True)
        stack_scroll.setFrameShape(_NO_FRAME)
        stack_scroll.setWidget(self.main_stack)
        body_layout.addWidget(stack_scroll, 1)

        main_layout.addWidget(body_widget, 1)

        self.nav_list.currentRowChanged.connect(self.main_stack.setCurrentIndex)
        self.main_stack.currentChanged.connect(self._fit_stack_to_page)
        self.main_stack.currentChanged.connect(self._sayfa_hazirla)
        self.main_stack.currentChanged.connect(self._bilanco_sayfa_degisti)
        self.nav_list.setCurrentRow(self.plan_page_index)  # açılış sayfası: Plan Çiz
        self._fit_stack_to_page(self.main_stack.currentIndex())

        self.tabs = _TabsAdapter(self)

        self._fit_narrow(container)
        apply_native_editor_theme(container)
        self.setWidget(container)
        tekerlek_korumasi(self)
        self._pending_handlers.clear()
        self._ui_hazirlaniyor = False
        self._sayfa_hazirla(self.main_stack.currentIndex())
        QTimer.singleShot(0, self._buyuk_katmanlari_denetle)
        QTimer.singleShot(0, self._plan_olcegi_proje_degisti)

    # Layer combo handlers run after the event: on QGIS 4 layerChanged arrives (with
    # None) before the combo's current layer is updated. Bound methods, so PyQt drops
    # the connections and timers together with the dock.
    def _deferred(self, handler) -> None:
        if getattr(self, "_ui_hazirlaniyor", False):
            return
        if handler not in self._pending_handlers:
            self._pending_handlers.append(handler)
        QTimer.singleShot(0, self._run_deferred)

    def _run_deferred(self) -> None:
        if silindi_mi(self):
            return
        pending, self._pending_handlers = self._pending_handlers, []
        for handler in pending:
            handler()

    def _sayfa_hazirla(self, index: int) -> None:
        """Tembel sayfa başlatma: açılışta yalnız etkin sayfa hazırlanır; öbür sayfaların
        katman/sütun tarama kancaları sayfa ilk kez görünür olduğunda çalışır."""
        if getattr(self, "_ui_hazirlaniyor", False) or index in self._hazir_sayfalar:
            return
        self._hazir_sayfalar.add(index)
        if index == getattr(self, "roads_page_index", -1):
            self._on_road_layer_changed()
        elif index == getattr(self, "nip_page_index", -1):
            self._fill_benchmark_table()
            self._on_nip_layer_changed()
        elif index == getattr(self, "field_page_index", -1):
            self._saha_sutunlarini_yenile()
        elif index == getattr(self, "network_page_index", -1):
            self._refresh_fca_fac_fields()
            self._refresh_fca_dem_fields()

    def _nip_layer_combo_changed(self, _layer=None) -> None:
        self._deferred(self._on_nip_layer_changed)

    def _sinir_layer_combo_changed(self, _layer=None) -> None:
        self._deferred(self._on_sinir_layer_changed)

    def _road_layer_combo_changed(self, _layer=None) -> None:
        self._deferred(self._on_road_layer_changed)

    def _fca_fac_combo_changed(self, _layer=None) -> None:
        self._deferred(self._refresh_fca_fac_fields)

    def _fca_dem_combo_changed(self, _layer=None) -> None:
        self._deferred(self._refresh_fca_dem_fields)

    def _refresh_fca_fac_fields(self) -> None:
        self._on_fca_fac_layer_changed(self.cmb_fca_facilities.currentLayer())

    def _refresh_fca_dem_fields(self) -> None:
        self._on_fca_dem_layer_changed(self.cmb_fca_demand.currentLayer())

    def _fit_stack_to_page(self, index: int) -> None:
        """Only the visible page sizes the stack: hidden pages neither widen the dock
        nor lengthen its scroll range."""
        for i in range(self.main_stack.count()):
            policy = QSizePolicy.Policy.Preferred if i == index else QSizePolicy.Policy.Ignored
            self.main_stack.widget(i).setSizePolicy(policy, policy)
        self.main_stack.updateGeometry()

    @staticmethod
    def _fit_narrow(root: QWidget) -> None:
        """Lets every page shrink to a ~340 px dock: labels wrap, combo boxes do not
        demand their longest item, form rows put long labels above the field, tab bars scroll."""
        for label in root.findChildren(QLabel):
            if label.pixmap() is None or label.pixmap().isNull():
                label.setWordWrap(True)
        for combo in root.findChildren(QComboBox):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8)
            combo.setSizePolicy(QSizePolicy.Policy.Expanding, combo.sizePolicy().verticalPolicy())
        for form in root.findChildren(QFormLayout):
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for tabs in root.findChildren(QTabWidget):
            # Sekme adları kısaltılmaz (Ağ sayfasında yedi sekme "2. …" olurdu); sığmayanlar oklarla kayar.
            tabs.setUsesScrollButtons(True)
            tabs.setElideMode(Qt.TextElideMode.ElideNone)
        for button in root.findChildren(QPushButton):
            if not button.toolTip():
                button.setToolTip(button.text().strip())

    # -----------------------------------------------------------------
    # Ortak sayfa parçaları (Plan Çiz düzeni): tanım kartı, rehber düğmesi, ilk koşuya kadar gizli sonuçlar
    # -----------------------------------------------------------------
    def _rehberi_ac(self, bolum: str = "teorik") -> None:
        """Kullanım rehberini (eklentiyle gelen docs/kullanim_rehberi.html; yoksa geophilo.com) bölümünde açar."""
        from .core.rehber import rehberi_ac
        rehberi_ac(bolum)

    def _open_theoretical_guide(self):
        """Kullanım rehberinin yöntem bölümünü (#teorik) varsayılan tarayıcıda açar."""
        self._rehberi_ac("teorik")

    def _rehber_dugmesi(self, bolum: str, metin: str = "Rehber") -> QPushButton:
        """Kullanım rehberini ``bolum`` çapasında açan düğme (sayfanın rehberdeki bölümü)."""
        dugme = QPushButton(metin)
        dugme.setObjectName("nipRehberDugmesi")
        dugme.setProperty("rehber_bolumu", bolum)
        dugme.setIcon(QgsApplication.getThemeIcon("/mActionHelpContents.svg"))
        dugme.setCursor(_POINTING_HAND)
        dugme.setToolTip("Kullanım rehberini bu sayfanın bölümünde açar.")
        dugme.clicked.connect(lambda _c=False, b=bolum: self._rehberi_ac(b))
        return dugme

    def _tanim_karti(self, layout, baslik: str, metin: str, bolum: str | None) -> QFrame:
        """Sayfanın üstündeki kısa tanım kartı: başlık, bir iki cümle ve rehberde bu sayfanın bölümü."""
        kart = QFrame()
        kart.setObjectName("nipAccentCard")
        lay = QVBoxLayout(kart)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(4)
        satir = QHBoxLayout()
        satir.setSpacing(6)
        t_lbl = QLabel(baslik)
        t_lbl.setStyleSheet(text_css("accent", "10pt", bold=True))
        satir.addWidget(t_lbl, 1)
        if bolum:
            satir.addWidget(self._rehber_dugmesi(bolum), 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(satir)
        d_lbl = QLabel(metin)
        d_lbl.setWordWrap(True)
        d_lbl.setStyleSheet(text_css("subtle", "8.5pt"))
        lay.addWidget(d_lbl)
        layout.addWidget(kart)
        return kart

    @staticmethod
    def _sonuc_alani(*parcalar) -> QWidget:
        """İlk koşuya kadar gizli sonuç alanı: verilen widget ve düzenler alt alta; koşu bitince görünür yapılır."""
        alan = QWidget()
        lay = QVBoxLayout(alan)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        for parca in parcalar:
            if isinstance(parca, QWidget):
                lay.addWidget(parca)
            else:
                lay.addLayout(parca)
        alan.setVisible(False)
        return alan

    def _create_tab_guide(self) -> QWidget:
        """Rehber sayfası: kullanım rehberi, hesapta kullanılan Ek-2 değerleri, DOP ve saha nüfusu yöntemi."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)

        kart = self._tanim_karti(
            layout, "📚 Kullanım rehberi",
            "Sayfaların adımları, yöntemleri ve dayanakları eklentiyle gelen rehberde; rehber internet "
            "bağlantısı olmadan da açılır. Aşağıda hesapta kullanılan Ek-2 değerleri ve yöntemlerin özeti var.",
            None)
        self.btn_rehber_ac = self._rehber_dugmesi("teorik", "Rehberi tarayıcıda aç")
        self.btn_rehber_ac.setObjectName("PrimaryButton")
        self.btn_rehber_ac.setToolTip("Kullanım rehberini yöntemler bölümünde açar.")
        kart.layout().addWidget(self.btn_rehber_ac)

        box_links = QGroupBox("Mevzuat bağlantıları")
        box_links.setToolTip("Resmî metinler mevzuat.gov.tr ve Bakanlık sitesinde açılır.")
        links_lay = QVBoxLayout(box_links)
        links_lay.setSpacing(6)
        links_data = [
            ("Mekânsal Planlar Yapım Yön.",
             "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=19788&MevzuatTur=7&MevzuatTertip=5",
             "Mekânsal Planlar Yapım Yönetmeliği (MPYY): plan yapım ilkeleri ve Ek-2 kişi başı donatı "
             "standartları."),
            ("Planlı Alanlar İmar Yön.",
             "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=23722&MevzuatTur=7&MevzuatTertip=5",
             "Planlı Alanlar İmar Yönetmeliği: yapılaşma koşulları, TAKS, KAKS (emsal), kat yükseklikleri ve "
             "çekme mesafeleri."),
            ("3194 sayılı İmar Kanunu",
             "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=3194&MevzuatTur=1&MevzuatTertip=5",
             "Md. 18: arazi ve arsa düzenlemesi, düzenleme ortaklık payı (en çok %45) ve kamuya ayrılan alanlar."),
            ("Plan gösterimleri (Bakanlık)",
             "https://mpgm.csb.gov.tr/plan-gosterimleri-4926",
             "Çevre, Şehircilik ve İklim Değişikliği Bakanlığı plan gösterimleri (lejant) ve renk kodları."),
        ]
        for title, url, desc in links_data:
            btn_link = QPushButton(title)
            btn_link.setCursor(_POINTING_HAND)
            btn_link.setToolTip(f"{desc}\n\nTarayıcıda açılır: {url}")
            btn_link.clicked.connect(lambda checked=False, target_url=url: QDesktopServices.openUrl(QUrl(target_url)))
            links_lay.addWidget(btn_link)
        layout.addWidget(box_links)

        box_ek2 = QGroupBox("1. Ek-2 donatı standartları")
        box_ek2.setToolTip("MPYY Ek-2 kişi başı donatı alanları: eklentinin hesapta kullandığı değerler.")
        ek2_lay = QVBoxLayout(box_ek2)
        ek2_lay.setSpacing(6)
        tablo = self._ek2_standart_tablosu()
        if tablo is not None:
            ek2_lay.addWidget(tablo)
        ek2_not = QLabel(
            "Kişi başı m². Nüfus grubu ilçe projeksiyon nüfusundan seçilir (Ek-2 açıklama 1). Teknik altyapıya "
            "yol ve otopark girmez; semt spor alanı açık ve yeşil alana sayılır; özel eğitim, sağlık, sosyal ve "
            "kültürel tesisler standarda dahildir (açıklama 8 ve 9). Kaynak: MPYY (RG 14.06.2014/29030) md. 11 "
            "ve Ek-2 (değişik: RG 17.05.2017/30069)."
            if tablo is not None else "Ek-2 standart tablosu bu kurulumda okunamadı.")
        ek2_not.setWordWrap(True)
        ek2_not.setStyleSheet(text_css("subtle", "8pt"))
        ek2_lay.addWidget(ek2_not)
        layout.addWidget(box_ek2)

        box_nip = QGroupBox("2. NİP nüfusu")
        box_nip.setToolTip("NİP & DOP sayfasındaki ve Plan Çiz'deki plan bilançosundaki hesap.")
        nip_lay = QVBoxLayout(box_nip)
        nip_info = QLabel(
            "Nüfus = brüt yapı alanı × Ek-1e yoğunluk kademesi (kişi/ha); alt ve üst nüfus kademenin "
            "sınırlarından bulunur. Brüt yapı alanı konut adasıyla birlikte kendi kullanımı için yerel donatıyı, "
            "yeşil alanı ve iç yol payını kapsar (Ek-1e açıklama 1). YogunlukDeger girilmiş adada kademe yerine o "
            "değer kullanılır. Açık uçlu kademelerde (seyrek 50 altı; çok yüksek gelişme konutunda 401, mevcut "
            "konutta 601 üstü) YogunlukDeger boşsa uyarılır ve kademenin bilinen sınırı alınır (seyrek 0-50, çok "
            "yüksekte alt sınır). NİP & DOP ve plan bilançosu aynı hesabı kullanır.<br><br>"
            "Açık ve yeşil alan göstergesi Ek-2 standardının karşılanma oranıdır: mevcut alan ÷ (üst nüfus × "
            "kişi başı standart); %100 standart karşılanıyor demektir.")
        nip_info.setWordWrap(True)
        nip_lay.addWidget(nip_info)
        layout.addWidget(box_nip)

        box_dop = QGroupBox("3. Düzenleme ortaklık payı")
        box_dop.setToolTip("3194 sayılı İmar Kanunu md. 18; NİP & DOP sayfasındaki hesap.")
        dop_lay = QVBoxLayout(box_dop)
        dop_info = QLabel(
            "DOP oranı = (kamu donatı alanları + yol alanı) ÷ düzenleme sahası. Düzenleme sahası, plan onama "
            "sınırı içindeki alandan harice ayrılan alanlar çıkarılarak bulunur. Kanun'a göre oran en çok %45'tir. "
            "Plan onama sınırı verilmezse yol alanı tahmin edilir; oran tahmin olarak gösterilir ve yasal "
            "değerlendirme yapılmaz.<br><br>"
            "Yol, meydan, park ve yeşil alan, eğitim, sağlık, ibadet, sosyal ve kültürel tesis, teknik altyapı ve "
            "afet hizmet alanları kamu kesintisi sayılır. Konut, ticaret ve çalışma alanları; merkezi iş alanı, "
            "lojistik, toplu işyeri, yükseköğretim ve terminal; günübirlik tesis, endüstriyel gelişme bölgesi, "
            "tuzla, rafineri, türbin, doğalgaz ve regülatör alanları ile adında “özel” geçen eğitim, sağlık ve "
            "sosyal tesisler tahsis edilir, kesintiye girmez. Orman, tarım, mera, su yüzeyi, kumsal ve plaj, "
            "makilik-fundalık ve arazi kullanımı devam ettirilerek korunacak alanlar harice ayrılır.")
        dop_info.setWordWrap(True)
        dop_lay.addWidget(dop_info)
        layout.addWidget(box_dop)

        box_field = QGroupBox("4. Saha nüfusu kestirimi")
        box_field.setToolTip("Saha/Yapı sayfasındaki hesap.")
        field_lay = QVBoxLayout(box_field)
        field_info = QLabel(
            "Her bina, ağırlık merkezinin düştüğü adaya bağlanır. Brüt inşaat alanı taban alanı × kat sayısıdır; "
            "KAKS ve ortalama kat brüt alandan, konut sayısı, istihdam ve yolculuk net alandan (brüt alan × net "
            "alan oranı) hesaplanır. Konut sayısı bağımsız bölüm sütunundan okunur; bu sütun yoksa 1-2 katlı "
            "binada kat başına bir konut, daha yüksek binada net alan ÷ ortalama daire alanı alınır. Nüfus, "
            "konut sayısı × hanehalkı büyüklüğüdür ve yalnız konut ve karma (ticaret + konut) adalarında "
            "hesaplanır; karma adada zemin kat iş yeri sayılır. İstihdam ada başına toplanan net alandan bir kez "
            "hesaplanır.<br><br>"
            "Kat sayısı boş ya da geçersiz bina 1 katlı sayılır; kaç bina olduğu sonuçta uyarılır. Kat sütunu "
            "seçilmezse bütün binalar 1 katlı sayılır. Bağımsız bölümü olmayan 35 m²'den küçük yapılar "
            "(sundurma, müştemilat) hesaba girmez. Ada katmanının koordinat sistemi metre birimli olmalı; "
            "aynı katman hem ada hem bina olamaz.")
        field_info.setWordWrap(True)
        field_lay.addWidget(field_info)
        layout.addWidget(box_field)

        layout.addStretch(1)
        return page

    def _ek2_standart_tablosu(self) -> QTableWidget | None:
        """Rehber sayfasındaki Ek-2 tablosu: hesapta kullanılan kişi başı değerler, nüfus grubuna göre."""
        try:
            from .core.tire_constants import EK2_NUFUS_GRUPLARI as groups
            from .core.tire_constants import MPYY_DONATI_STANDARTLARI as table
            satirlar = [(str(v.get("adi", k)).split(" (")[0], [float(x) for x in v["kademeler"]])
                        for k, v in table.items()]
            gruplar = [str(etiket) for _ust, etiket in groups]
        except (ImportError, AttributeError, KeyError, TypeError, ValueError):
            return None
        if not satirlar or not gruplar:
            return None
        toplam = [sum(degerler[i] for _ad, degerler in satirlar) for i in range(len(gruplar))]
        satirlar.append(("Toplam", toplam))
        tablo = QTableWidget(len(satirlar), 1 + len(gruplar))
        tablo.setObjectName("nipEk2StandartTablosu")
        tablo.setHorizontalHeaderLabels(["Donatı", *gruplar])
        tablo.verticalHeader().setVisible(False)
        tablo.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tablo.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        kalin = QFont()
        kalin.setBold(True)
        for r, (ad, degerler) in enumerate(satirlar):
            hucre = QTableWidgetItem(ad)
            if ad == "Toplam":
                hucre.setFont(kalin)
            tablo.setItem(r, 0, hucre)
            for c, deger in enumerate(degerler, start=1):
                hucre = QTableWidgetItem(sayi(deger, 2))
                hucre.setTextAlignment(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
                if ad == "Toplam":
                    hucre.setFont(kalin)
                tablo.setItem(r, c, hucre)
        tablo.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        tablo.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tablo.resizeRowsToContents()
        # Bütün satırlar görünsün: panelin yazı tipi sonra uygulanır, birkaç piksel pay bırakılır.
        yukseklik = (tablo.horizontalHeader().sizeHint().height() + 2 * tablo.frameWidth()
                     + sum(tablo.rowHeight(r) + 2 for r in range(tablo.rowCount()))
                     + tablo.horizontalScrollBar().sizeHint().height() + 6)
        tablo.setFixedHeight(yukseklik)
        return tablo

    # -----------------------------------------------------------------
    # SAYFA 1: GEOMETRİ ONARIMI VE KOPYA AYIKLAMA
    # -----------------------------------------------------------------
    def _create_tab_cleaner(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)

        self._tanim_karti(
            layout, "🧹 Geometri onarımı",
            "Poligon katmanındaki geçersiz geometrileri ve kopya poligonları bulur, onarılmış yeni bir katman "
            "üretir; girdi katmanı değişmez.", "t-geometri")

        box_input = QGroupBox("1. Poligon katmanı")
        box_layout = QVBoxLayout(box_input)
        self.cmb_clean_layer = QgsMapLayerComboBox()
        self.cmb_clean_layer.setFilters(katman_suzgeci("poligon"))
        self.cmb_clean_layer.setToolTip("Denetlenecek ve onarılacak poligon katmanı (ör. adalar ya da plan "
                                        "kullanım alanları). Katmanın kendisi değişmez.")
        box_layout.addWidget(self.cmb_clean_layer)
        layout.addWidget(box_input)

        box_check = QGroupBox("2. Hataları denetle")
        box_check.setToolTip("Geometri geçerliliği (GEOS) ve kopya poligon taraması; katman değişmez.")
        check_layout = QVBoxLayout(box_check)
        info_check = QLabel("Kendini kesen halkaları, hatalı düğümleri ve kopya poligonları listeler.")
        info_check.setWordWrap(True)
        info_check.setStyleSheet(text_css("subtle", "8pt"))
        check_layout.addWidget(info_check)

        self.btn_run_check_validity = QPushButton("Geçerliliği denetle")
        self.btn_run_check_validity.setToolTip("Geçersiz geometrileri ve kopya poligonları bulur; bulgular "
                                               "aşağıdaki tabloda listelenir.")
        self.btn_run_check_validity.setObjectName("CleanButton")
        self.btn_run_check_validity.setCursor(_POINTING_HAND)
        self.btn_run_check_validity.clicked.connect(self._run_geometry_check_validity)
        check_layout.addWidget(self.btn_run_check_validity)

        # Sonuçlar (ilk denetime kadar gizli): sayılar, bulgu tablosu, hata noktaları
        grid_metrics = QGridLayout()
        grid_metrics.setSpacing(6)
        self.lbl_metric_total = QLabel("Toplam: -")
        self.lbl_metric_total.setStyleSheet(chip_css())
        self.lbl_metric_total.setAlignment(_ALIGN_CENTER)
        self.lbl_metric_invalid = QLabel("Geçersiz: -")
        self.lbl_metric_invalid.setStyleSheet(chip_css("bad"))
        self.lbl_metric_invalid.setAlignment(_ALIGN_CENTER)
        self.lbl_metric_duplicate = QLabel("Kopya: -")
        self.lbl_metric_duplicate.setStyleSheet(chip_css("warn"))
        self.lbl_metric_duplicate.setAlignment(_ALIGN_CENTER)
        self.lbl_metric_valid = QLabel("Geçerli: -")
        self.lbl_metric_valid.setStyleSheet(chip_css("ok"))
        self.lbl_metric_valid.setAlignment(_ALIGN_CENTER)
        grid_metrics.addWidget(self.lbl_metric_total, 0, 0)
        grid_metrics.addWidget(self.lbl_metric_invalid, 0, 1)
        grid_metrics.addWidget(self.lbl_metric_duplicate, 1, 0)
        grid_metrics.addWidget(self.lbl_metric_valid, 1, 1)

        self.tbl_clean_errors = QTableWidget()
        self.tbl_clean_errors.setColumnCount(4)
        self.tbl_clean_errors.setHorizontalHeaderLabels(["fid", "Hata türü", "Açıklama", "Konum (x; y)"])
        self.tbl_clean_errors.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_clean_errors.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_clean_errors.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tbl_clean_errors.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_clean_errors.setMinimumHeight(130)
        self.tbl_clean_errors.setMaximumHeight(180)
        self.tbl_clean_errors.cellClicked.connect(self._on_clean_error_row_clicked)

        lbl_zoom_hint = QLabel("Satıra tıklayınca harita o nesneye gider.")
        lbl_zoom_hint.setStyleSheet(text_css("subtle", "8pt"))

        self.btn_add_error_points = QPushButton("Hata noktalarını haritaya ekle")
        self.btn_add_error_points.setToolTip("Bulguların yerlerini daire işaretli bir nokta katmanı olarak ekler.")
        self.btn_add_error_points.setCursor(_POINTING_HAND)
        self.btn_add_error_points.setEnabled(False)
        self.btn_add_error_points.clicked.connect(self._add_error_points_to_map)
        self.wdg_clean_denetim = self._sonuc_alani(grid_metrics, self.tbl_clean_errors, lbl_zoom_hint,
                                                   self.btn_add_error_points)
        check_layout.addWidget(self.wdg_clean_denetim)
        layout.addWidget(box_check)

        box_fix = QGroupBox("3. Onar ve kopyaları ayıkla")
        box_fix.setToolTip("Onarım GEOS makeValid ile (gerekirse sıfır tampon); yalnız poligon parçaları tutulur.")
        fix_layout = QVBoxLayout(box_fix)
        info_fix = QLabel(
            "Geçersiz geometriler onarılır. Geometrisi ve öznitelikleri aynı kopyalar ayıklanır; öznitelikleri "
            "farklı kopyalar korunur ve uyarılır. Sonuç yeni katman olarak eklenir ve NİP & DOP sayfasında seçilir.")
        info_fix.setWordWrap(True)
        info_fix.setStyleSheet(text_css("subtle", "8pt"))
        fix_layout.addWidget(info_fix)

        self.btn_run_clean = QPushButton("Onar ve kopyaları ayıkla")
        self.btn_run_clean.setToolTip("Onarılmış ve kopyaları ayıklanmış katmanı '<katman>_TEMIZLENMIS' adıyla ekler. "
                                      "Onarılamayan poligonlar çıktıya alınmaz; fid'leri sonuçta listelenir.")
        self.btn_run_clean.setObjectName("PrimaryButton")
        self.btn_run_clean.setCursor(_POINTING_HAND)
        clean_icon_path = os.path.join(PLUGIN_DIR, "icons", "clean.png")
        if os.path.exists(clean_icon_path):
            self.btn_run_clean.setIcon(QIcon(clean_icon_path))
        self.btn_run_clean.clicked.connect(self._run_geometry_clean)
        fix_layout.addWidget(self.btn_run_clean)

        self.clean_progress = QProgressBar()
        self.clean_progress.setVisible(False)
        fix_layout.addWidget(self.clean_progress)

        self.txt_clean_log = QTextEdit()
        self.txt_clean_log.setReadOnly(True)
        self.txt_clean_log.setMaximumHeight(130)
        self.wdg_clean_sonuc = self._sonuc_alani(self.txt_clean_log)
        fix_layout.addWidget(self.wdg_clean_sonuc)

        layout.addWidget(box_fix)
        layout.addStretch(1)
        return tab

    def _run_geometry_check_validity(self):
        """1. Aşama: Katmanda geometri geçerlilik denetimi ve duplike taraması yapar."""
        layer = self.cmb_clean_layer.currentLayer()
        if not layer or not isinstance(layer, QgsVectorLayer):
            QMessageBox.warning(self, "Geometri denetimi", "Denetlenecek poligon katmanını seçin.")
            return

        from .core.arayuz import hata_goster, sayi
        self.btn_run_check_validity.setEnabled(False)
        self.tbl_clean_errors.setRowCount(0)
        try:
            stats = GeometryCleanerEngine.check_validity(layer)
            self._last_validity_errors = stats.get("hatalar", [])

            self.lbl_metric_total.setText(f"Toplam: {sayi(stats['toplam_girdi'])}")
            self.lbl_metric_invalid.setText(f"Geçersiz: {sayi(stats['gecersiz_adet'])}")
            self.lbl_metric_duplicate.setText(f"Kopya: {sayi(stats['duplike_adet'])}")
            self.lbl_metric_valid.setText(f"Geçerli: {sayi(stats['gecerli_adet'])}")

            hatalar = stats.get("hatalar", [])
            self.tbl_clean_errors.setRowCount(len(hatalar))

            for r_idx, h in enumerate(hatalar):
                item_fid = QTableWidgetItem(str(h["fid"]))
                item_fid.setFlags(item_fid.flags() & ~_ITEM_EDITABLE)

                item_tur = QTableWidgetItem(h["hata_turu"])
                item_tur.setFlags(item_tur.flags() & ~_ITEM_EDITABLE)
                if "Geçersiz" in h["hata_turu"]:
                    item_tur.setForeground(QColor(self._c["bad"]))
                elif "Mükerrer" in h["hata_turu"] or "Çakışan" in h["hata_turu"]:
                    item_tur.setForeground(QColor(self._c["warn"]))

                item_detay = QTableWidgetItem(h["detay"])
                item_detay.setFlags(item_detay.flags() & ~_ITEM_EDITABLE)

                coord_txt = (f"{sayi(h['x'], 2)}; {sayi(h['y'], 2)}"
                             if (h.get("x") is not None and h.get("y") is not None) else "-")
                item_coord = QTableWidgetItem(coord_txt)
                item_coord.setFlags(item_coord.flags() & ~_ITEM_EDITABLE)

                self.tbl_clean_errors.setItem(r_idx, 0, item_fid)
                self.tbl_clean_errors.setItem(r_idx, 1, item_tur)
                self.tbl_clean_errors.setItem(r_idx, 2, item_detay)
                self.tbl_clean_errors.setItem(r_idx, 3, item_coord)

            has_errors = len(hatalar) > 0
            self.btn_add_error_points.setEnabled(has_errors)
            self.wdg_clean_denetim.setVisible(True)

            if has_errors:
                cakisan = stats.get("cakisan_kopya_adet", 0)
                QMessageBox.warning(
                    self, "Geometri denetimi",
                    f"'{layer.name()}' katmanında ({sayi(stats['toplam_girdi'])} nesne):\n\n"
                    f"• {sayi(stats['gecersiz_adet'])} geçersiz geometri.\n"
                    f"• {sayi(stats['duplike_adet'])} kopya poligon (geometrisi ve öznitelikleri aynı; "
                    f"temizleme siler).\n"
                    + (f"• {sayi(cakisan)} çakışan kopya (geometrisi aynı, öznitelikleri farklı; temizleme "
                       f"korur, hangisinin kalacağına siz karar verin).\n" if cakisan else "")
                    + "\nBulgular aşağıdaki tabloda. Satıra tıklayınca harita o nesneye gider; 'Hata noktalarını "
                    "haritaya ekle' hepsini nokta katmanı olarak ekler."
                )
            else:
                QMessageBox.information(
                    self, "Geometri denetimi",
                    f"'{layer.name()}' katmanındaki {sayi(stats['toplam_girdi'])} poligonun hepsi geçerli; "
                    f"kopya poligon yok."
                )
        except Exception as e:  # beklenmeyen hata: kısa ileti, iz günlüğe
            hata_goster(self, "Geometri denetimi", e)
        finally:
            self.btn_run_check_validity.setEnabled(True)

    def _on_clean_error_row_clicked(self, row: int, col: int):
        """Hata satırına tıklandığında harita tuvalinde ilgili geometriye/noktaya zoom yapar."""
        fid_item = self.tbl_clean_errors.item(row, 0)
        layer = self.cmb_clean_layer.currentLayer()
        if not fid_item or not layer or not isinstance(layer, QgsVectorLayer):
            return
        try:
            fid = int(fid_item.text())
        except ValueError:
            return
        feat = layer.getFeature(fid)
        if feat.isValid() and feat.hasGeometry() and not feat.geometry().isEmpty():
            box = feat.geometry().boundingBox()
            box.grow(box.width() * 0.35 if box.width() > 0 else 25.0)
            if self.iface:
                self.iface.mapCanvas().setExtent(box)
                self.iface.mapCanvas().refresh()


    def _add_error_points_to_map(self):
        """Tespit edilen hata noktalarını haritaya kırmızı ikaz sembolojisiyle bellek katmanı olarak ekler."""
        if not hasattr(self, "_last_validity_errors") or not self._last_validity_errors:
            QMessageBox.information(self, "Hata noktaları", "Haritaya eklenecek geometri hatası yok; önce "
                                                         "geçerliliği denetleyin.")
            return

        from qgis.core import QgsMemoryProviderUtils
        layer = self.cmb_clean_layer.currentLayer()
        # KRS nesnesiyle kurulur: authid'si olmayan (özel) KRS adla verilince geçersiz kalırdı.
        crs = layer.crs() if layer else QgsCoordinateReferenceSystem("EPSG:5253")
        alanlar = QgsFields()
        for alan in (QgsField("hata_no", FIELD_INT), QgsField("poligon_fid", FIELD_INT),
                     QgsField("hata_turu", FIELD_STRING), QgsField("detay", FIELD_STRING)):
            alanlar.append(alan)
        err_layer = QgsMemoryProviderUtils.createMemoryLayer(
            f"{layer.name() if layer else 'Plan'}_GEOMETRI_HATALARI", alanlar, QgsWkbTypes.Type.Point, crs)
        prov = err_layer.dataProvider()

        feats = []
        for idx, h in enumerate(self._last_validity_errors):
            x = h.get("x")
            y = h.get("y")
            if x is not None and y is not None:
                pt_feat = QgsFeature(err_layer.fields())
                pt_feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
                pt_feat.setAttribute("hata_no", idx + 1)
                pt_feat.setAttribute("poligon_fid", h["fid"])
                pt_feat.setAttribute("hata_turu", h["hata_turu"])
                pt_feat.setAttribute("detay", h["detay"])
                feats.append(pt_feat)

        if not feats:
            QMessageBox.warning(self, "Hata noktaları", "Bulguların hiçbirinin konumu belirlenemedi.")
            return

        prov.addFeatures(feats)
        err_layer.updateExtents()

        symbol = QgsMarkerSymbol.createSimple({
            "name": "circle",
            "color": "#dc2626",
            "outline_color": "#ffffff",
            "outline_width": "0.8",
            "size": "4.5"
        })
        err_layer.setRenderer(QgsSingleSymbolRenderer(symbol))
        QgsProject.instance().addMapLayer(err_layer)

        if self.iface:
            self.iface.mapCanvas().setExtent(err_layer.extent())
            self.iface.mapCanvas().refresh()

        QMessageBox.information(
            self, "Hata noktaları",
            f"{sayi(len(feats))} hata noktası '{err_layer.name()}' katmanı olarak haritaya eklendi."
        )

    def _run_geometry_clean(self):
        layer = self.cmb_clean_layer.currentLayer()
        if not layer or not isinstance(layer, QgsVectorLayer):
            QMessageBox.warning(self, "Geometri temizleme", "Onarılacak poligon katmanını seçin.")
            return

        from qgis.core import QgsMemoryProviderUtils
        from .core.arayuz import hata_goster, sayi, uyari_metni
        orig_layer_name = layer.name()

        self.btn_run_clean.setEnabled(False)
        self.clean_progress.setVisible(True)
        self.clean_progress.setRange(0, 0)
        self.txt_clean_log.clear()
        self.wdg_clean_sonuc.setVisible(True)
        self.txt_clean_log.append(f"Katman taranıyor: {html.escape(orig_layer_name)} "
                                  f"({sayi(layer.featureCount())} nesne)...")

        try:
            cleaned_feats, stats = GeometryCleanerEngine.clean_layer(layer)

            # Yeni bellek katmanı: KRS nesnesiyle (özel KRS adla verilince geçersiz kalırdı).
            out_name = f"{orig_layer_name}_TEMIZLENMIS"
            out_layer = QgsMemoryProviderUtils.createMemoryLayer(out_name, layer.fields(),
                                                                 QgsWkbTypes.Type.MultiPolygon, layer.crs())
            out_prov = out_layer.dataProvider()
            out_prov.addFeatures(cleaned_feats)
            out_layer.updateExtents()
            cikan = out_layer.featureCount()

            QgsProject.instance().addMapLayer(out_layer)

            # cmb_clean_layer'ın yeni katmana otomatik kaymasını önle:
            # Orijinal girdi katmanını listede seçili tutuyoruz
            self.cmb_clean_layer.setLayer(layer)

            # NİP & DOP sayfasının analiz katmanı yeni temiz katmana geçer
            self.cmb_nip_layer.setLayer(out_layer)

            dup_oran = sayi(stats.get('duplike_orani', 0.0), 1)
            onarilamayan = len(stats.get("onarilamayan", []))
            cakisan = len(stats.get("cakisan_kopyalar", []))
            uyarilar = stats.get("uyarilar", [])

            log_text = (
                f"Temizleme tamamlandı.<br>"
                f"• Girdi katmanı: {html.escape(orig_layer_name)}<br>"
                f"• Taranan nesne: {sayi(stats['toplam_girdi'])}<br>"
                f"• Ayıklanan kopya (geometrisi ve öznitelikleri aynı): "
                f"<span style='color:{self._c['bad']};'>{sayi(stats['duplike_elenen'])}</span> (%{dup_oran})<br>"
                f"• Onarılan geçersiz geometri: {sayi(stats['gecersiz_onarilan'])}<br>"
                + (f"• Onarılamayan, çıktıya alınmayan: {sayi(onarilamayan)}<br>" if onarilamayan else "")
                + (f"• Çakışan kopya (öznitelikleri farklı, korundu): {sayi(cakisan)}<br>" if cakisan else "")
                + f"• Temiz çıktı nesne sayısı: <span style='color:{self._c['ok']};'>{sayi(cikan)}</span><br>"
                f"Yeni katman '{html.escape(out_name)}' haritaya eklendi ve NİP & DOP sayfası için seçildi."
            )
            self.txt_clean_log.setHtml(log_text)

            if stats['duplike_elenen'] or stats['gecersiz_onarilan'] or onarilamayan or cakisan:
                QMessageBox.information(
                    self, "Geometri temizleme",
                    f"Girdi katmanı: {orig_layer_name} ({sayi(stats['toplam_girdi'])} nesne)\n\n"
                    f"• {sayi(stats['duplike_elenen'])} kopya poligon ayıklandı (%{dup_oran}).\n"
                    f"• {sayi(stats['gecersiz_onarilan'])} geçersiz geometri onarıldı.\n\n"
                    f"Temiz çıktı: '{out_name}' katmanında {sayi(cikan)} nesne." + uyari_metni(uyarilar)
                )
            else:
                extra = ""
                if "_TEMIZLENMIS" in orig_layer_name:
                    extra = ("\n\nSeçili katman daha önce temizlenmiş bir katman. Ham katmanı temizlemek için "
                             "açılır kutudan onu seçin.")
                QMessageBox.information(
                    self, "Geometri temizleme",
                    f"'{orig_layer_name}' katmanında ({sayi(stats['toplam_girdi'])} nesne) kopya poligon ya da "
                    f"geçersiz geometri yok.{extra}"
                )

        except Exception as e:  # beklenmeyen hata: kısa ileti, iz günlüğe
            kisa = hata_goster(self, "Geometri temizleme", e)
            self.txt_clean_log.append(f"<span style='color:{self._c['bad']};'>Hata: {html.escape(kisa)}</span>")
        finally:
            self.btn_run_clean.setEnabled(True)
            self.clean_progress.setVisible(False)

    # -----------------------------------------------------------------
    # SAYFA 2: PLAN VERİTABANI (GEOPACKAGE), DENETİM VE e-PLAN AKTARIMI
    # -----------------------------------------------------------------
    #: Şema seçilince "Şemanın katmanları" kutusunda görünen açıklama.
    DB_SEMA_ACIKLAMALARI = {
        SCHEMA_MPYY_117: (
            "Resmî MPYY 1.1.7 NİP katmanları",
            "87 katman: 58 alan katmanı (GelismeKonut, MevcutKonut, KentselCalisma, AcikYesilAlan, "
            "EgitimTesisAlani, SaglikTesisAlani, PlanSiniri, YolDuzenlemeAlanlari, AfetHizmetAlani ve ötekiler), "
            "23 çizgi katmanı (KarayoluGuzergahi, Demiryolu, AdaKenari, ManiaSiniri ve ötekiler) ve 6 nokta "
            "katmanı (Heliport, Merkez ve ötekiler). Ek-1e sembol kataloğu (199 kayıt), resmî e-Plan renkleri ve "
            "taramaları, kod listeli öznitelik formları da kurulur."),
        SCHEMA_BIRLESIK: (
            "Resmî MPYY 1.1.7 şeması, geometri başına tek katmanda",
            "Bütün plan üç katmanda çizilir: alanlar, çizgiler ve noktalar. Her nesneye Ek-1e listesinden plan "
            "fonksiyonu seçilir; MPYY türü ve tür kodları kendiliğinden dolar, form yalnız o türün alanlarını "
            "gösterir. Lejantta yalnız çizilen türler görünür. Yolorta'ya şerit sayısı ve şerit, refüj, kaldırım "
            "genişlikleri girilir; YolGenisligi bunlardan hesaplanır. e-Plan teslimi için 'Resmî MPYY'ye aktar' "
            "nesneleri 87 XSD tablosuna dağıtır."),
        SCHEMA_YEREL_NIP: (
            "PLN3113 yerel NİP (MpyyNipDB) katmanları",
            "alanlar-5000 (poligon): 1/5000 arazi kullanım kararları. cizgiler_5000_v2 (çizgi): yol aksları, plan "
            "onama sınırı, koruma kuşakları ve hatlar. fonksiyonlar-5000_tablo: 1-N ilişkili çoklu fonksiyon ve "
            "lejant kodları. 5000_revizyon_planonama_snr ve yollar_ve_Adalar_icin_cizgiler: yardımcı sınır ve aks "
            "katmanları. Renk paleti, formlar ve ilişkiler GeoPackage'a gömülüdür."),
    }

    def _create_tab_database(self) -> QWidget:
        from qgis.gui import QgsCollapsibleGroupBox
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)

        self._tanim_karti(
            layout, "🗄️ Plan veritabanı",
            "Planı çizeceğiniz GeoPackage'ı MPYY şemasıyla kurar: katmanlar, lejant, formlar ve kod listeleri "
            "hazır gelir.", "t-veritabani")

        box_db = QGroupBox("1. Şema ve dosya")
        lay_db = QVBoxLayout(box_db)
        lay_db.setSpacing(6)
        form_db = QFormLayout()
        form_db.setSpacing(8)

        self.cmb_db_schema = QComboBox()
        for simge, metin, sema in (
                ("schema_resmi.png", "Resmî MPYY 1.1.7 XSD (87 katman)", SCHEMA_MPYY_117),
                ("schema_birlesik.png", "Birleşik MPYY (alan, çizgi, nokta)", SCHEMA_BIRLESIK),
                ("schema_yerel.png", "PLN3113 yerel NİP (MpyyNipDB 1/5000)", SCHEMA_YEREL_NIP)):
            self.cmb_db_schema.addItem(QIcon(os.path.join(PLUGIN_DIR, "icons", simge)), metin, sema)
        self.cmb_db_schema.setIconSize(QSize(20, 20))
        self.cmb_db_schema.setToolTip("Resmî MPYY 1.1.7 XSD (Bakanlık e-Plan ve Ek-1e, 87 katman), aynı şemanın "
                                      "üç katmanlı birleşik çizim biçimi ya da PLN3113 yerel NİP şablonu (5 katman "
                                      "ve tablo).")
        self.cmb_db_schema.currentIndexChanged.connect(self._on_db_schema_changed)
        form_db.addRow("Şema:", self.cmb_db_schema)

        from .core.plan_olcegi import PLAN_OLCEKLERI, VARSAYILAN_OLCEK, olcek_etiketi
        self.cmb_db_olcek = QComboBox()
        for o in PLAN_OLCEKLERI:
            self.cmb_db_olcek.addItem(olcek_etiketi(o), o)
        self.cmb_db_olcek.setCurrentIndex(self.cmb_db_olcek.findData(VARSAYILAN_OLCEK))
        self.cmb_db_olcek.setToolTip(
            "Plan ölçeği: merkez sembolleri, taramalar, sınır yazıları ve paftalar bu ölçeğe göre kurulur "
            "(MPYY Ek-1e). Yerel şablon yalnız 1/5.000 içindir.")
        self.cmb_db_olcek.currentIndexChanged.connect(self._on_db_olcek_changed)
        form_db.addRow("Ölçek:", self.cmb_db_olcek)

        path_box = QHBoxLayout()
        self.txt_db_path = QLineEdit()
        self.txt_db_path.setPlaceholderText("C:/Projeler/1_5000_Nazim_Imar_Plani.gpkg")
        self.txt_db_path.setToolTip("Oluşturulacak GeoPackage dosyası. Bu adla bir dosya varsa veritabanı "
                                    "yazılmaz; başka bir ad seçin.")
        default_dir = QgsProject.instance().homePath() or os.path.expanduser("~/Documents")
        default_file = os.path.join(default_dir, "1_5000_Nazim_Imar_Plani.gpkg").replace("\\", "/")
        self.txt_db_path.setText(default_file)
        self.btn_db_browse = QPushButton("...")
        self.btn_db_browse.setToolTip("Dosya konumunu seçin")
        self.btn_db_browse.setFixedWidth(32)
        self.btn_db_browse.setCursor(_POINTING_HAND)
        self.btn_db_browse.clicked.connect(self._browse_db_path)
        path_box.addWidget(self.txt_db_path)
        path_box.addWidget(self.btn_db_browse)
        form_db.addRow("Dosya:", path_box)

        self.crs_db_selector = QgsProjectionSelectionWidget()
        self.crs_db_selector.setCrs(QgsCoordinateReferenceSystem("EPSG:5253"))
        self.crs_db_selector.setToolTip("Planın koordinat sistemi: metre birimli bir TM dilimi (ör. EPSG:5253). "
                                        "Coğrafi (derece) KRS kabul edilmez.")
        form_db.addRow("Koordinat sistemi:", self.crs_db_selector)
        lay_db.addLayout(form_db)

        box_opts = QgsCollapsibleGroupBox("Seçenekler")
        box_opts.setToolTip("Hepsi açık başlar; kapatılan adım atlanır.")
        opts_lay = QVBoxLayout(box_opts)
        opts_lay.setSpacing(6)
        self.chk_db_load_layers = QCheckBox("Katmanları projeye ekle")
        self.chk_db_load_layers.setToolTip("Oluşturulan katmanları projeye ekler; kapalıysa yalnız dosya yazılır.")
        self.chk_db_load_layers.setChecked(True)
        opts_lay.addWidget(self.chk_db_load_layers)
        self.chk_db_apply_styles = QCheckBox("Resmî lejant stillerini bağla")
        self.chk_db_apply_styles.setToolTip("Katmanlara resmî e-Plan renklerini ve taramalarını bağlar.")
        self.chk_db_apply_styles.setChecked(True)
        opts_lay.addWidget(self.chk_db_apply_styles)
        self.chk_db_setup_forms = QCheckBox("Öznitelik formlarını kur")
        self.chk_db_setup_forms.setToolTip("Kod listeli açılır kutularla öznitelik formlarını kurar.")
        self.chk_db_setup_forms.setChecked(True)
        opts_lay.addWidget(self.chk_db_setup_forms)
        self.chk_db_setup_relations = QCheckBox("Fonksiyon ilişkilerini kur")
        self.chk_db_setup_relations.setToolTip("Yerel NİP şemasında alanlar-5000 ile fonksiyon tablosu arasındaki "
                                               "1-N ilişkiyi kurar.")
        self.chk_db_setup_relations.setChecked(True)
        opts_lay.addWidget(self.chk_db_setup_relations)
        box_opts.setCollapsed(True)
        lay_db.addWidget(box_opts)

        self.btn_create_db = QPushButton("Veritabanını oluştur")
        self.btn_create_db.setObjectName("PrimaryButton")
        self.btn_create_db.setCursor(_POINTING_HAND)
        self.btn_create_db.clicked.connect(self._on_create_database)
        lay_db.addWidget(self.btn_create_db)
        layout.addWidget(box_db)

        box_denetim = QGroupBox("2. Denetim ve e-Plan teslimi")
        box_denetim.setToolTip("Projede yüklü plan veritabanı denetlenir ve aktarılır.")
        lay_den = QVBoxLayout(box_denetim)
        lay_den.setSpacing(6)
        self.btn_nip_audit = QPushButton("NİP denetimi")
        self.btn_nip_audit.setToolTip(
            "Yüklü MPYY 1.1.7 NİP veritabanını baştan sona denetler; bulguları haritaya ekler. "
            "Her katmanın öznitelik tablosundaki ⚠ Kontrol sütunu da nesne başına sorunu gösterir.")
        self.btn_nip_audit.setObjectName("SecondaryButton")
        self.btn_nip_audit.setCursor(_POINTING_HAND)
        self.btn_nip_audit.clicked.connect(self._on_run_nip_audit)
        lay_den.addWidget(self.btn_nip_audit)
        self.btn_eplan_denetim = QPushButton("e-Plan'a hazır mı? (ön denetim)")
        self.btn_eplan_denetim.setToolTip(
            "Aktarımdan önce planı denetler: kod listesi değerleri, eksik zorunlu öznitelik, fonksiyonu "
            "seçilmemiş adalar, tek parçalı tabloya gidecek çok parçalı nesneler, koordinat sistemi, geçersiz "
            "geometri, çakışma ve boşluk; e-Plan'a gitmeyecek ek alanlar da listelenir. Yol ağı, adalar, yoğunluk "
            "değerleri ve lejant uyumu da denetlenir. Bulgular listede açılır; satıra tıklayınca nesne seçilir ve harita ona yaklaşır.")
        self.btn_eplan_denetim.setObjectName("SecondaryButton")
        self.btn_eplan_denetim.setCursor(_POINTING_HAND)
        self.btn_eplan_denetim.clicked.connect(self._on_eplan_denetim)
        lay_den.addWidget(self.btn_eplan_denetim)
        self.btn_birlesik_aktar = QPushButton("Resmî MPYY'ye aktar (e-Plan)")
        self.btn_birlesik_aktar.setToolTip(
            "Birleşik şemada çizilen planı MPYY 1.1.7 XSD tablolarına dağıtır; plan fonksiyonu, Kontrol ve "
            "Yolorta enkesit alanları atılır. Kaydedilmemiş düzenleme varsa önce uyarır.")
        self.btn_birlesik_aktar.setObjectName("SecondaryButton")
        self.btn_birlesik_aktar.setCursor(_POINTING_HAND)
        self.btn_birlesik_aktar.clicked.connect(self._on_birlesik_aktar)
        lay_den.addWidget(self.btn_birlesik_aktar)
        layout.addWidget(box_denetim)

        box_onar = QGroupBox("3. Veritabanını onar ve içe aktar")
        box_onar.setToolTip("Eski, elle birleştirilmiş ya da bozulmuş plan dosyası temiz veritabanına taşınır.")
        lay_onar = QVBoxLayout(box_onar)
        lay_onar.setSpacing(6)
        self.btn_plan_onar = QPushButton("Veritabanını onar ve içe aktar…")
        self.btn_plan_onar.setToolTip(
            "Plan dosyasını seçin, veritabanı türünü (birleşik ya da resmî MPYY) belirleyin. Seçilen şemanın boş "
            "veritabanı Veritabanını oluştur ile aynı biçimde yeniden kurulur, plan verisi onarılarak aktarılır: "
            "geçersiz ve boş geometri, kopya nesne, çift ve sahte aks, türü boşalmış nesne, eksik ya da artık "
            "sütun. Kaynak dosyaya dokunulmaz; onarılmış plan boş veritabanındaki grup ve katman adlarıyla yüklenir.")
        self.btn_plan_onar.setObjectName("SecondaryButton")
        self.btn_plan_onar.setCursor(_POINTING_HAND)
        self.btn_plan_onar.clicked.connect(self._on_plan_onar)
        lay_onar.addWidget(self.btn_plan_onar)
        layout.addWidget(box_onar)

        box_birlestir = QGroupBox("4. Planları birleştir")
        box_birlestir.setToolTip("Ayrı dosyalarda çizilmiş planlar tek planda toplanır.")
        lay_bir = QVBoxLayout(box_birlestir)
        lay_bir.setSpacing(6)
        self.btn_plan_birlestir = QPushButton("Planları birleştir…")
        self.btn_plan_birlestir.setToolTip(
            "Aynı veritabanı türünde (birleşik ya da resmî MPYY; 1/5.000, 1/10.000, 1/25.000) ayrı ayrı çizilmiş "
            "plan dosyalarını seçin. Bütün dosyalar önce taranır: koordinat sistemi, ölçek, geçersiz geometri, "
            "kopya nesne, iki kez çizilmiş aks, dikişte açık aks ucu, ada çakışması, plan sınırı ve ada numarası. "
            "Düzeltilebilenler düzeltilir, düzeltilemeyenler listelenir; birleşik plan yeni dosyaya yazılır.")
        self.btn_plan_birlestir.setObjectName("SecondaryButton")
        self.btn_plan_birlestir.setCursor(_POINTING_HAND)
        self.btn_plan_birlestir.clicked.connect(self._on_plan_birlestir)
        lay_bir.addWidget(self.btn_plan_birlestir)
        layout.addWidget(box_birlestir)

        self.box_schema = QGroupBox("Şemanın katmanları")
        schema_lay = QVBoxLayout(self.box_schema)
        self.schema_html = QLabel("")
        self.schema_html.setWordWrap(True)
        schema_lay.addWidget(self.schema_html)
        layout.addWidget(self.box_schema)

        layout.addStretch(1)
        self._on_db_schema_changed()
        return tab

    def _on_db_schema_changed(self, index=0):
        schema_type = self.cmb_db_schema.currentData()
        ipucu, metin = self.DB_SEMA_ACIKLAMALARI.get(schema_type, self.DB_SEMA_ACIKLAMALARI[SCHEMA_MPYY_117])
        self.btn_create_db.setText("Veritabanını oluştur")
        self.btn_create_db.setToolTip("Seçilen şemada boş plan veritabanını oluşturur ve katmanları projeye ekler.")
        self.box_schema.setToolTip(ipucu)
        self.schema_html.setText(metin)
        if schema_type == SCHEMA_BIRLESIK:
            self.chk_db_setup_relations.setEnabled(False)
            self.cmb_db_olcek.setEnabled(True)
            return
        if schema_type == SCHEMA_YEREL_NIP:
            self.chk_db_setup_relations.setEnabled(True)
            self.chk_db_setup_relations.setChecked(True)
            idx = self.cmb_db_olcek.findData(5000)
            if idx >= 0:
                self.cmb_db_olcek.setCurrentIndex(idx)
            self.cmb_db_olcek.setEnabled(False)
            return
        self.cmb_db_olcek.setEnabled(True)

    def _on_db_olcek_changed(self, _index=0):
        from .core.plan_olcegi import varsayilan_dosya_guncelle
        olcek = self.cmb_db_olcek.currentData() or 5000
        guncel = varsayilan_dosya_guncelle(self.txt_db_path.text().strip(), olcek)
        if guncel and guncel != self.txt_db_path.text().strip():
            self.txt_db_path.setText(guncel)

    def _browse_db_path(self):
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Plan veritabanı dosyası",
            self.txt_db_path.text() or "",
            "GeoPackage (*.gpkg)"
        )
        if filename:
            if not filename.lower().endswith(".gpkg"):
                filename += ".gpkg"
            self.txt_db_path.setText(filename)

    def _on_create_database(self):
        gpkg_path = self.txt_db_path.text().strip()
        if not gpkg_path:
            QMessageBox.warning(self, "Plan veritabanı", "GeoPackage dosyasının yolunu yazın ya da seçin.")
            return

        from .core.arayuz import hata_goster
        from .core.nip_workspace import plan_krs
        # KRS nesnesi geçirilir: authid'si olmayan özel KRS adla verilince EPSG:5253'e düşüyordu.
        # Boşsa EPSG:5253; coğrafi KRS reddedilir (Processing aracıyla aynı ileti).
        try:
            crs = plan_krs(self.crs_db_selector.crs())
        except ValueError as e:
            QMessageBox.warning(self, "Koordinat sistemi", str(e))
            return
        crs_adi = crs.authid() or crs.description() or "özel KRS"
        schema_type = self.cmb_db_schema.currentData() or SCHEMA_MPYY_117

        # Hedef dosyadan projede açık katman varsa durulur: açık bağlantı eski veritabanının
        # günlüğünü (-wal) yeni dosyaya taşıyıp onu bozabilir.
        hedef = os.path.normcase(os.path.abspath(gpkg_path))
        acik = [lyr.name() for lyr in QgsProject.instance().mapLayers().values()
                if os.path.normcase(os.path.abspath(lyr.source().split("|")[0])) == hedef]
        if acik:
            QMessageBox.warning(
                self, "Dosya açık",
                f"{os.path.basename(gpkg_path)} dosyasından projede {sayi(len(acik))} katman açık "
                f"({', '.join(acik[:4])}{' ...' if len(acik) > 4 else ''}).\n\nYeni veritabanını başka bir "
                "adla oluşturun ya da önce bu katmanları projeden kaldırıp dosyayı silin.")
            return

        load_layers = self.chk_db_load_layers.isChecked()
        apply_styles = self.chk_db_apply_styles.isChecked()
        setup_forms = self.chk_db_setup_forms.isChecked()
        setup_relations = self.chk_db_setup_relations.isChecked()
        from .core.plan_olcegi import olcek_etiketi
        olcek = 5000 if schema_type == SCHEMA_YEREL_NIP else int(self.cmb_db_olcek.currentData() or 5000)

        try:
            self.btn_create_db.setEnabled(False)
            create_nip_workspace(gpkg_path, crs=crs, schema_type=schema_type, olcek=olcek)

            loaded_names = []
            if load_layers:
                layers_dict = load_nip_layers(
                    gpkg_path,
                    project=QgsProject.instance(),
                    schema_type=schema_type,
                    olcek=olcek,
                    apply_styles=apply_styles,
                    setup_forms=setup_forms,
                    setup_relations=setup_relations
                )
                loaded_names = list(layers_dict.keys())
                if hasattr(self, "cmb_plan_olcek"):
                    self._plan_olcegi_kutusunu_yaz(olcek)

            schema_name = {SCHEMA_MPYY_117: "Resmî MPYY 1.1.7 XSD", SCHEMA_BIRLESIK: "Birleşik MPYY 1.1.7"}.get(
                schema_type, "PLN3113 Yerel NİP (MpyyNipDB)")
            msg = (
                f"{olcek_etiketi(olcek)} NİP çizim veritabanı ({schema_name}) oluşturuldu.\n\n"
                f"Dosya: {gpkg_path}\n"
                f"Koordinat sistemi: {crs_adi}\n"
            )
            if loaded_names:
                msg += f"Projeye yüklenen katmanlar ({sayi(len(loaded_names))}):\n- " + "\n- ".join(loaded_names[:15])
                if len(loaded_names) > 15:
                    msg += f"\n... ve {sayi(len(loaded_names) - 15)} katman daha."

            QMessageBox.information(self, "Veritabanı hazır", msg)

        except (ValueError, FileExistsError) as e:  # coğrafi ya da okunamayan KRS, var olan dosya
            QMessageBox.warning(self, "Veritabanı oluşturulamadı", str(e))
        except Exception as e:  # beklenmeyen hata: kısa ileti, iz günlüğe
            hata_goster(self, "Veritabanı oluşturulamadı", e)
        finally:
            self.btn_create_db.setEnabled(True)

    # -----------------------------------------------------------------
    # SEKME 3: YOL PLATFORMU, BORDÜR VE KAVŞAK GEOMETRİSİ
    # -----------------------------------------------------------------
    def _create_tab_plan(self) -> QWidget:
        """Planı baştan sona çizme: yollar, kavşaklar, adalar ve plan fonksiyonu."""
        tab = QWidget()
        self._plan_sayfasi = tab  # plan bilançosu yalnız bu sayfa görünürken kendiliğinden yenilenir
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)

        from .maptools.yol_sembol_tool import sembol_simgesi
        renk = self.palette().color(self.foregroundRole()).name()  # simge rengi temaya uyar

        self._tanim_karti(
            layout, "✏️ Plan Çiz",
            "Planı yol aksıyla kurun: yolları çizin, kavşakları ve aksları tutup kaydırın; yolların "
            "kapattığı bloklar kendiliğinden ada olur. Sonra adaları seçip plan fonksiyonunu verin. "
            "Platform, kavşak köşeleri, ada kenarları ve adalar akslar değiştikçe güncellenir.", "t-plan-ciz")

        box_ciz = QGroupBox("1. Yolları çiz ve düzenle")
        box_ciz.setToolTip("Ek-1e: NİP yolları Yolorta + AdaKenari + DigerYolNesneleri olarak birlikte çizilir")
        lay_ciz = QVBoxLayout(box_ciz)
        lay_ciz.setSpacing(6)
        from .maptools.mpyy_road_tool import DUZ, YAY, YUVARLAK, cizim_simgesi
        satir_ciz = QHBoxLayout()
        satir_ciz.setSpacing(0)

        def ciz_dugmesi(kod, ipucu, tiklaninca):
            d = QToolButton()
            d.setIcon(cizim_simgesi(kod, renk))
            d.setIconSize(QSize(22, 22))
            d.setToolTip(ipucu)
            d.setCheckable(True)
            d.setAutoRaise(True)
            d.setCursor(_POINTING_HAND)
            d.clicked.connect(tiklaninca)
            satir_ciz.addWidget(d)
            return d
        kisayol = "Backspace: son noktayı geri al, Esc: çizimi temizle. Enkesit paneli açılır; değerler çizerken de değişir."
        self.btn_mpyy_road = ciz_dugmesi(
            DUZ, f"<b>MPYY Yol Çiz</b><br>Sol tık: nokta, Shift: açı kilidi, çift tık / sağ tık / Enter: yolu yaz. {kisayol}",
            lambda: self._on_mpyy_road_draw(DUZ))
        self.btn_mpyy_yay = ciz_dugmesi(
            YAY, f"<b>Yay ile yol çiz</b><br>Başlangıcı, yayın geçeceği bir noktayı ve bitişi tıklayın; üçüncü tıkta "
                 f"yol yazılır. Uçlar yakındaki akslara yakalanır. {kisayol}", lambda: self._on_mpyy_road_draw(YAY))
        self.btn_mpyy_yuvarlak = ciz_dugmesi(
            YUVARLAK, f"<b>Köşeleri yuvarlatılmış yol</b><br>Kırık çizgiyi çizin; her köşe yandaki R yarıçapıyla teğet "
                      f"yaya çevrilir (kısa parçada yarıçap küçülür). Çift tık / sağ tık / Enter: yolu yaz. {kisayol}",
            lambda: self._on_mpyy_road_draw(YUVARLAK))
        self.spn_mpyy_yaricap = QDoubleSpinBox()
        self.spn_mpyy_yaricap.setRange(5.0, 2000.0)
        self.spn_mpyy_yaricap.setDecimals(0)
        self.spn_mpyy_yaricap.setSingleStep(5.0)
        self.spn_mpyy_yaricap.setPrefix("R ")
        self.spn_mpyy_yaricap.setSuffix(" m")
        self.spn_mpyy_yaricap.setToolTip("Köşeleri yuvarlatılmış yolda köşe yarıçapı (aks üzerinde).")
        self.spn_mpyy_yaricap.setMaximumWidth(74)  # dar panelde (258 px) satır sığsın
        self.spn_mpyy_yaricap.setValue(QgsSettings().value("pln3113_nip/yol/kose_yaricapi", 30.0, type=float))
        self.spn_mpyy_yaricap.valueChanged.connect(self._on_mpyy_yaricap)
        satir_ciz.addWidget(self.spn_mpyy_yaricap)
        satir_ciz.addSpacing(4)
        self.btn_mpyy_tasi = ciz_dugmesi(
            "tasi", "<b>Kavşak / Aks Taşı</b><br>Bir kavşağa tıklayıp sürükleyince oradan geçen bütün akslar birlikte "
                    "kayar; aksın başka bir yerine tıklayıp sürükleyince oraya düğüm eklenir ve aks bükülür. Bırakınca "
                    "platform, kavşaklar, ada kenarları ve adalar yeni şekle uyar. Esc: iptal.", self._on_mpyy_tasi)
        satir_ciz.addStretch(1)
        lay_ciz.addLayout(satir_ciz)
        # Enkesit paneli: araç etkinken açık; kaydırıcılar çizim sırasında da profili değiştirir.
        self.pnl_mpyy_profil = YolProfilPaneli()
        self._enkesit_ipuclari(self.pnl_mpyy_profil)
        self.pnl_mpyy_profil.setVisible(False)
        self.pnl_mpyy_profil.profilDegisti.connect(self._on_mpyy_profil_changed)
        lay_ciz.addWidget(self.pnl_mpyy_profil)
        self.chk_mpyy_canli = QCheckBox("Aks düzenlenince ağı güncelle")
        self.chk_mpyy_canli.setToolTip(
            "Düğüm Aracı ile bir yol aksının düğümünü taşıyın, çift tıklayıp yeni düğüm ekleyin ya da "
            "enkesit alanlarını değiştirin: platform, kavşaklar, ada kenarları ve yollara bağlı adalar "
            "kendiliğinden yeniden kurulur. Adaların fonksiyonu ve bilgileri korunur.")
        self.chk_mpyy_canli.setChecked(True)
        self.chk_mpyy_canli.toggled.connect(self._on_mpyy_canli)
        lay_ciz.addWidget(self.chk_mpyy_canli)
        # Hızlı çizim: büyük planda plan katmanları sade görünümle çizilir; çıktıda tam stil kendiliğinden.
        from .core.hizli_cizim import HizliCizim
        self._hizli_cizim = HizliCizim(self.iface, self)
        self._hizli_cizim.durumDegisti.connect(self._hizli_cizim_durumu)
        # Seçim vurgusu: taramalı plan alanlarında seçili nesne sarı (açık plana, açılan projeye, renk değişince);
        # üstteki alanların örttüğü seçim (resmî şemada ada kenarı gibi) tuval çizilince en üste.
        from .core.secim_vurgusu import SecimVurgusu
        self._secim_vurgusu = SecimVurgusu(self, canvas=self.iface.mapCanvas() if self.iface else None)
        self.chk_hizli_cizim = QCheckBox("Hızlı çizim (sade görünüm)")
        self.chk_hizli_cizim.setToolTip(
            "Büyük planda çizerken haritayı hızlandırır: plan katmanları taramasız, sembolsüz ve yazısız, "
            "kullanımın rengiyle düz dolgu ve ince kenarla çizilir. Yalnız görünüm sadeleşir, plan verisi "
            "değişmez. Pafta, düzen ve e-Plan çıktısında, sürüm kaydında ve proje kaydedilirken tam stil "
            "kendiliğinden kullanılır. Kapatınca tam stil ve lejant geri gelir.")
        self.chk_hizli_cizim.toggled.connect(self._on_hizli_cizim)
        lay_ciz.addWidget(self.chk_hizli_cizim)
        from .core.ultra_mod import UltraMod
        self._ultra_mod = UltraMod(self._hizli_cizim, self._secim_vurgusu, self.iface, self)
        self._ultra_mod.durumDegisti.connect(self._ultra_durumu_degisti)
        self._ultra_mod.bekleyenDegisti.connect(self._ultra_bekleyen_degisti)
        self.chk_ultra_hizli = QCheckBox("Ultra hızlı taslak kipi")
        self.chk_ultra_hizli.setToolTip(
            "Büyük planda ve dev harici katmanlarda en yüksek çizim hızı: kenarsız düz dolgu, C++ geometri "
            "sadeleştirme, 1:10.000 üstünde yol detayı gizleme, Kontrol denetimini ve otomatik yol/bilanço "
            "güncellemesini geçici duraklatma. Çizilen yollar yalnız aks olarak eklenir, silinen yolların yalnız "
            "aksı kalkar; bitince Ağı kur ile platform ve adalar tek seferde kurulur. Proje kaydı ve çıktılar her zaman tam stille yapılır.")
        self.chk_ultra_hizli.toggled.connect(self._on_ultra_hizli)
        lay_ciz.addWidget(self.chk_ultra_hizli)
        self.wdg_ultra_serit = QWidget()
        satir_ultra = QHBoxLayout(self.wdg_ultra_serit)
        satir_ultra.setContentsMargins(0, 0, 0, 0)
        satir_ultra.setSpacing(4)
        self.lbl_ultra_durum = QLabel("Taslak kipi açık: yol platformu, Kontrol ve otomatik bilanço duraklatıldı.")
        self.lbl_ultra_durum.setWordWrap(True)
        self.lbl_ultra_durum.setStyleSheet(note_css("warn", "8pt"))
        self.btn_ultra_agi_kur = QPushButton("Ağı kur")
        self.btn_ultra_agi_kur.setObjectName("SecondaryButton")
        self.btn_ultra_agi_kur.setCursor(_POINTING_HAND)
        self.btn_ultra_agi_kur.setToolTip(
            "Taslak kipinde çizilen ve silinen akslardan sonra bütün yol akslarından platformu, kavşakları, ada kenarlarını ve adaları "
            "tek seferde kurar.")
        self.btn_ultra_agi_kur.clicked.connect(self._on_ultra_agi_kur)
        satir_ultra.addWidget(self.lbl_ultra_durum, 1)
        satir_ultra.addWidget(self.btn_ultra_agi_kur)
        self.wdg_ultra_serit.setVisible(False)
        lay_ciz.addWidget(self.wdg_ultra_serit)
        from .maptools.mpyy_road_tool import ACI_ADIMLARI, aci_adimi
        satir_aci = QHBoxLayout()
        satir_aci.addWidget(QLabel("Shift açı adımı:"))
        self.cmb_aci_adimi = QComboBox()
        for derece in ACI_ADIMLARI:
            self.cmb_aci_adimi.addItem(f"{derece}°", derece)
        self.cmb_aci_adimi.setCurrentIndex(max(0, self.cmb_aci_adimi.findData(aci_adimi())))
        self.cmb_aci_adimi.setToolTip("Yol çizerken Shift basılıyken parça bu açının katlarına kilitlenir (önceki "
                                      "parçaya ya da yakalanan aksa göre).")
        self.cmb_aci_adimi.currentIndexChanged.connect(self._on_aci_adimi)
        satir_aci.addWidget(self.cmb_aci_adimi)
        satir_aci.addStretch(1)
        lay_ciz.addLayout(satir_aci)

        box_ada = QGroupBox("Seçili adalara fonksiyon ver")
        lay_ada = QVBoxLayout(box_ada)
        lay_ada.setSpacing(6)
        lbl_ada = QLabel(
            "Yolların kapattığı bloklar fonksiyonu seçilmemiş ada olur (turuncu kesik çizgi). Haritada "
            "adaları seçin, plan fonksiyonunu seçip yandaki simgeye basın.")
        lbl_ada.setWordWrap(True)
        lbl_ada.setStyleSheet(text_css("subtle", "8.5pt"))
        lay_ada.addWidget(lbl_ada)
        # Seçili adalara plan fonksiyonu: iki şemada aynı iş (resmî şemada ada tablosuna geçer).
        self.cmb_mpyy_ada_fonksiyon = QComboBox()
        self.cmb_mpyy_ada_fonksiyon.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_mpyy_ada_fonksiyon.setMinimumContentsLength(12)
        from .maptools.mpyy_road_tool import ada_fonksiyonlari
        for satir in ada_fonksiyonlari():
            self.cmb_mpyy_ada_fonksiyon.addItem(satir["fonksiyon"], satir["fonksiyon"])
            self.cmb_mpyy_ada_fonksiyon.setItemData(
                self.cmb_mpyy_ada_fonksiyon.count() - 1,
                f"{satir['detay_sinifi']} / {satir['detay_alt_sinifi']} → {satir['mpyy_tur']}",
                Qt.ItemDataRole.ToolTipRole)
        self.cmb_mpyy_ada_fonksiyon.setToolTip("Seçili adalara verilecek plan fonksiyonu (Ek-1e).")
        from .maptools.mpyy_road_tool import cizim_simgesi as _simge
        self.btn_mpyy_ada_tasi = QToolButton()
        self.btn_mpyy_ada_tasi.setIcon(_simge("fonksiyon", renk))
        self.btn_mpyy_ada_tasi.setIconSize(QSize(24, 24))
        self.btn_mpyy_ada_tasi.setAutoRaise(True)
        self.btn_mpyy_ada_tasi.setToolTip(
            "Yollar çizildikçe kapanan bloklar fonksiyonu seçilmemiş ada olur (turuncu kesik çizgi). "
            "Haritada adaları seçin, listeden plan fonksiyonunu seçin ve basın. Fonksiyonu verilmiş "
            "bir ada da başka fonksiyona çevrilebilir. Resmî (88 tablolu) şemada ada, fonksiyonun "
            "MPYY tablosuna kendiliğinden geçer.")
        self.btn_mpyy_ada_tasi.setToolTip("<b>Seçili adalara fonksiyon ver</b><br>" + self.btn_mpyy_ada_tasi.toolTip())
        self.btn_mpyy_ada_tasi.setCursor(_POINTING_HAND)
        self.btn_mpyy_ada_tasi.clicked.connect(self._on_mpyy_ada_tasi)
        satir_fonk = QHBoxLayout()
        satir_fonk.addWidget(self.cmb_mpyy_ada_fonksiyon, 1)
        satir_fonk.addWidget(self.btn_mpyy_ada_tasi)
        lay_ada.addLayout(satir_fonk)
        # Ada numaraları: soldan sağa, yukarıdan aşağıya; var olan numaralar korunur.
        satir_no = QHBoxLayout()
        self.txt_ada_onek = QLineEdit()
        self.txt_ada_onek.setPlaceholderText("Önek")
        self.txt_ada_onek.setMaximumWidth(48)
        self.txt_ada_onek.setToolTip("Ada numarasının öneki (ör. A → A1, A2 …). Plan bilançosundaki planlama "
                                     "birimi seçiliyse birimin sırası da öneke eklenir.")
        self.btn_ada_numarala = QToolButton()
        self.btn_ada_numarala.setIcon(_simge("numarala", renk))
        self.btn_ada_numarala.setIconSize(QSize(24, 24))
        self.btn_ada_numarala.setAutoRaise(True)
        self.btn_ada_numarala.setCursor(_POINTING_HAND)
        self.btn_ada_numarala.setToolTip(
            "Adalara soldan sağa, yukarıdan aşağıya sıra numarası verir (AdaNo). Var olan numaralar korunur, "
            "yalnız numarasız adalar (ör. bölünen adanın yeni parçası) sıradaki numarayı alır. Shift ile "
            "basılırsa bütün adalar baştan numaralanır. Kavşak adaları numaralanmaz.")
        self.btn_ada_numarala.setToolTip("<b>Adaları numarala</b><br>" + self.btn_ada_numarala.toolTip())
        self.btn_ada_numarala.clicked.connect(self._on_ada_numarala)
        self.btn_ada_no_goster = QToolButton()
        self.btn_ada_no_goster.setCheckable(True)
        self.btn_ada_no_goster.setChecked(True)
        self.btn_ada_no_goster.setAutoRaise(True)
        self.btn_ada_no_goster.setIcon(sembol_simgesi("goster", renk))
        self.btn_ada_no_goster.setToolTip("Ada numaralarını göster / gizle")
        self.btn_ada_no_goster.clicked.connect(self._on_ada_no_goster)
        satir_no.addWidget(QLabel("Ada no öneki:"))
        satir_no.addWidget(self.txt_ada_onek)
        satir_no.addStretch(1)
        satir_no.addWidget(self.btn_ada_numarala)
        satir_no.addWidget(self.btn_ada_no_goster)
        lay_ada.addLayout(satir_no)

        # Ek-1e NİP yol genişlik sembolü: genişliğin değiştiği yollara kendiliğinden, elle ekle/kaldır.
        box_sembol = QGroupBox("Yol genişlik sembolü")
        box_sembol.setToolTip(
            "Ek-1e NİP: aksın üzerinde, çapı yol genişliğinin 1,65 katı olan daire; içinde yol beyaz "
            "görünür, genişliğin tam kısmı sol ortada, küsurat sağ üstte altı çizili yazılır (12,50 m: 12 ve 50; 12 m: 12 ve 00).")
        lay_sembol = QHBoxLayout(box_sembol)
        lay_sembol.setSpacing(6)
        def sembol_dugmesi(simge, ipucu, tiklaninca, isaretlenir=False):
            d = QToolButton()
            d.setIcon(sembol_simgesi(simge, renk))
            d.setIconSize(QSize(26, 26))
            d.setToolTip(ipucu)
            d.setCheckable(isaretlenir)
            d.setAutoRaise(True)
            d.setCursor(_POINTING_HAND)
            d.clicked.connect(tiklaninca)
            lay_sembol.addWidget(d)
            return d

        self.btn_sembol_ata = sembol_dugmesi(
            "ata", "Sembolleri ata: düz devam eden aynı genişlikli akslar bir yol sayılır; genişliği komşu "
                   "yoldan farklı olan her yolun en uzun parçasının ortasına sembol konur (hepsi aynı "
                   "genişlikteki bir yol grubunda en uzun yola bir sembol). Elle eklenen ve elle "
                   "kaldırılan sembollere dokunulmaz.", self._on_sembol_ata)
        self.btn_sembol_goster = sembol_dugmesi(
            "goster", "Sembolleri göster / gizle (veri silinmez).", self._on_sembol_goster, True)
        self.btn_sembol_ekle = sembol_dugmesi(
            "ekle", "Elle sembol ekle: yol aksına tıklayın, sembol tıkladığınız yere konur.",
            self._on_sembol_ekle, True)
        self.btn_sembol_kaldir = sembol_dugmesi(
            "kaldir", "Elle sembol kaldır: sembole tıklayın; otomatik atama onu bir daha koymaz.",
            self._on_sembol_kaldir, True)
        lay_sembol.addStretch(1)
        from .core.yol_genislik_sembolu import gorunur_mu
        self.btn_sembol_goster.setChecked(gorunur_mu(QgsProject.instance()))
        self.btn_sembol_goster.setIcon(sembol_simgesi("goster" if self.btn_sembol_goster.isChecked() else "gizle",
                                                      renk))

        # Hafif çizim yardımcıları: iki sıra, altışar simge düğmesi (planX CAD araçlarından uyarlandı).
        from .maptools.plan_araclari_tool import ARACLAR, SIRA_1, SIRA_2, SIRA_3, arac_simgesi
        self._plan_dugmeleri = {}
        box_arac = QGroupBox("2. Çizim yardımcıları")
        box_arac.setToolTip("Dönel kavşak ve kavşak adası PASİF YEŞİL ALAN olur, kavşak bilgisi KavsakTuru "
                            "niteliğinde durur. Sağ tık ya da Enter: çizimi bitir; Esc: aracı kapat.")
        lay_arac = QVBoxLayout(box_arac)
        lay_arac.setSpacing(4)
        izgara_arac = QGridLayout()
        izgara_arac.setSpacing(0)

        def arac_dugmesi(kod):
            ad, ipucu, _kip, olcu, _v = ARACLAR[kod]
            d = QToolButton()
            d.setIcon(arac_simgesi(kod, renk))
            d.setIconSize(QSize(20, 20))
            d.setToolTip(f"<b>{ad}</b><br>{ipucu}")
            d.setCheckable(True)
            d.setAutoRaise(True)
            d.setCursor(_POINTING_HAND)
            d.setProperty("plan_araci", kod)
            d.clicked.connect(self._on_plan_araci)
            self._plan_dugmeleri[kod] = d
            return d
        for satir, kodlar in enumerate((SIRA_1, SIRA_2, SIRA_3)):
            for sutun, kod in enumerate(kodlar):
                izgara_arac.addWidget(arac_dugmesi(kod), satir, sutun)
        # Yeni ada üstte: araç değil, açık/kapalı ayar (varsayılan açık); üçüncü sıranın sonunda.
        from .core import ada_ustte
        self.btn_ada_ustte = QToolButton()
        self.btn_ada_ustte.setIcon(arac_simgesi("ust_kes", renk))
        self.btn_ada_ustte.setIconSize(QSize(20, 20))
        self.btn_ada_ustte.setToolTip(
            "<b>Yeni ada üstte: alttakini kes</b> (açık/kapalı)<br>Başka katmandan kopyalayıp yapıştırdığınız ya da "
            "QGIS'in poligon ekleme aracıyla çizdiğiniz ada olduğu gibi kalır; altında kalan adalardan ortak alan "
            "çıkarılır, ayrılan parçalar aynı niteliklerle ayrı ada olur. Yol platformu ve plan sınırı kesilmez; "
            "tamamen örtülen ada silinmez, uyarılır. Fonksiyonu boş yapıştırılan nesne fonksiyon verilene kadar "
            "kesmez; statü (sit alanı, koruma kuşağı ...) olursa hiç kesmez. Ctrl+Z kesimi geri alır.")
        self.btn_ada_ustte.setCheckable(True)
        self.btn_ada_ustte.setChecked(ada_ustte.acik_mi())
        self.btn_ada_ustte.setAutoRaise(True)
        self.btn_ada_ustte.setCursor(_POINTING_HAND)
        self.btn_ada_ustte.toggled.connect(self._on_ada_ustte)
        izgara_arac.addWidget(self.btn_ada_ustte, 2, len(SIRA_3))
        from .maptools.ada_ustte_izleyici import AdaUstteIzleyici
        self._ada_ustte = AdaUstteIzleyici(self)
        self._ada_ustte.sonuc.connect(self._on_ada_ustte_sonuc)
        self._ada_ustte.hata.connect(
            lambda m: self.iface.messageBar().pushWarning("Yeni ada üstte", m) if self.iface else None)
        self._ada_ustte.bilgi.connect(
            lambda m: self.iface.messageBar().pushInfo("Yeni ada üstte", m) if self.iface else None)
        self._ada_ustte.etkin(ada_ustte.acik_mi())
        lay_arac.addLayout(izgara_arac)
        olcu_satiri = QHBoxLayout()
        self.lbl_plan_olcu = QLabel("Ölçü:")
        self.spn_plan_olcu = QDoubleSpinBox()
        self.spn_plan_olcu.setRange(0.5, 2000.0)
        self.spn_plan_olcu.setDecimals(1)
        self.spn_plan_olcu.setSuffix(" m")
        self.spn_plan_olcu.setToolTip("Seçili aracın ölçüsü: dönel kavşak yarıçapı, paralel yol mesafesi, yeşil şerit "
                                      "genişliği, dik yol uzunluğu, kırpma sınırı, eşit bölmede parça sayısı, "
                                      "plan sınırını öteleme mesafesi.")
        olcu_satiri.addWidget(self.lbl_plan_olcu)
        olcu_satiri.addWidget(self.spn_plan_olcu, 1)
        lay_arac.addLayout(olcu_satiri)
        self._plan_olcu_goster(None)

        box_boya = QGroupBox("Stil boyacısı")
        lay_boya = QHBoxLayout(box_boya)
        lay_boya.setSpacing(6)
        lay_boya.addWidget(arac_dugmesi("boyaci"))
        lbl_boya = QLabel("Bir adanın kullanımını alıp tıkladığınız adalara aktarır; öznitelikler de güncellenir.")
        lbl_boya.setWordWrap(True)
        lbl_boya.setStyleSheet(text_css("subtle", "8.5pt"))
        lay_boya.addWidget(lbl_boya, 1)
        # Hızlı fonksiyon paleti: renge tıklayınca fırça o kullanımla boyar (kaynak ada gerekmez).
        box_palet = QGroupBox("Hızlı fonksiyon paleti")
        box_palet.setToolTip("Bir simgeye tıklayın, sonra o kullanımı vermek istediğiniz adalara tıklayın; adanın "
                             "önceki kullanımından kalan kodlar silinir. Aynı simgeye yeniden basmak ya da Esc kapatır.")
        self._lay_palet = QVBoxLayout(box_palet)
        self._lay_palet.setSpacing(2)
        ust_palet = QHBoxLayout()
        ust_palet.setContentsMargins(0, 0, 0, 2)
        lbl_palet_ipucu = QLabel("Tıklayıp adaları boyayın; istediğiniz kullanımları ekleyebilirsiniz.")
        lbl_palet_ipucu.setStyleSheet(text_css("subtle", "8pt"))
        lbl_palet_ipucu.setWordWrap(True)
        ust_palet.addWidget(lbl_palet_ipucu, 1)
        self.btn_palet_duzenle = QPushButton("Düzenle…")
        self.btn_palet_duzenle.setObjectName("SecondaryButton")
        self.btn_palet_duzenle.setCursor(_POINTING_HAND)
        self.btn_palet_duzenle.setToolTip("Hızlı fonksiyon paletinde hangi kullanımların görüneceğini seçin.")
        self.btn_palet_duzenle.clicked.connect(self._on_palet_duzenle)
        ust_palet.addWidget(self.btn_palet_duzenle)
        self._lay_palet.addLayout(ust_palet)
        self._palet_icerik = QVBoxLayout()
        self._palet_icerik.setSpacing(2)
        self._lay_palet.addLayout(self._palet_icerik)
        self._paleti_doldur()
        self._yogunluk_seridi_kur(self._lay_palet)

        # Statüler: arazi kullanımı değil, adaların üstünde sınır. DOP'a, Ek-2'ye, bilançoya girmez.
        from .core.statu import MUDAHALE
        from .maptools.plan_araclari_tool import statu_simgesi
        box_statu = QGroupBox("Statü (sınır)")
        box_statu.setToolTip(
            "Statü bir arazi kullanımı değildir; altında kalan adalar gerçek imar adalarıdır. Bu yüzden DOP'a, Ek-2 "
            "kıyasına, plan bilançosuna girmez, Kontrol'de çakışma sayılmaz. Haritada ada seçiliyse statü seçili "
            "adalardan kurulur, değilse sınırı çizersiniz.")
        lay_statu = QHBoxLayout(box_statu)
        lay_statu.setSpacing(2)
        aciklama = {
            "Y": "Yeniden düzenlenecek alan sınırı: mevcut yapılaşmaya esas onaylı alt ölçekli plan (1/5000 NİP, "
                 "1/1000 UİP) kararlarının kapsamlı biçimde değiştirilmesi, yenilenmesi öngörülen alan.",
            "K": "Mevcut plandaki durumu korunacak alan sınırı: onaylı alt ölçekli plan kararlarının genel olarak "
                 "korunması öngörülen alan. Korunacak olan plan kararıdır; doğal, kültürel ya da arkeolojik koruma "
                 "değildir.",
            "S": "Sağlıklaştırma alanı sınırı: onaylı alt ölçekli plan kararlarının dokunun iyileştirilmesi, "
                 "sağlıklaştırılması (fiziki, sosyal ve teknik altyapı) amacıyla değiştirilmesi öngörülen alan."}
        for harf, fonksiyon in MUDAHALE:
            d = QToolButton()
            d.setIcon(statu_simgesi(harf, renk))
            d.setIconSize(QSize(22, 22))
            d.setToolTip(f"<b>{fonksiyon} ({harf})</b><br>{aciklama[harf]}")
            d.setAutoRaise(True)
            d.setCursor(_POINTING_HAND)
            d.setProperty("statu", fonksiyon)
            d.clicked.connect(self._on_statu_dugme)
            lay_statu.addWidget(d)
        self.btn_statu_ata = QToolButton()
        self.btn_statu_ata.setIcon(statu_simgesi(None, renk))
        self.btn_statu_ata.setIconSize(QSize(22, 22))
        self.btn_statu_ata.setToolTip("<b>Statü ata</b><br>Askeri yasak bölge, sit alanları, koruma kuşakları, afete "
                                      "maruz bölge, özel proje alanı, etaplama, kentsel dönüşüm sınırları ...")
        self.btn_statu_ata.setAutoRaise(True)
        self.btn_statu_ata.setCursor(_POINTING_HAND)
        self.btn_statu_ata.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.mnu_statu = QMenu(self.btn_statu_ata)
        self.act_statu_getir = self.mnu_statu.addAction(
            QgsApplication.getThemeIcon("/mActionEditPaste.svg"), "Başka katmandan statü getir…")
        self.act_statu_getir.setToolTip("Başka bir poligon katmanındaki nesneleri (kentsel sit, koruma kuşağı ...) "
                                        "seçilen statü olarak plana alır; adalara dokunmaz.")
        self.act_statu_getir.triggered.connect(self._on_statu_getir)
        self.mnu_statu.addSeparator()
        from .core.plan_araclari import statu_fonksiyonlari
        mudahale = {f for _h, f in MUDAHALE}
        gruplar = {}
        for satir in statu_fonksiyonlari():
            if satir["fonksiyon"] in mudahale:
                continue
            gruplar.setdefault(satir["detay_alt_sinifi"] or satir["detay_sinifi"], []).append(satir["fonksiyon"])
        for grup in sorted(gruplar):
            alt = self.mnu_statu.addMenu(grup)
            for fonksiyon in gruplar[grup]:
                eylem = alt.addAction(fonksiyon)
                eylem.setData(fonksiyon)
        self.mnu_statu.triggered.connect(self._on_statu_menu)
        self.btn_statu_ata.setMenu(self.mnu_statu)
        lay_statu.addWidget(self.btn_statu_ata)
        lay_statu.addStretch(1)

        # Kavşak çözümü: ağ her düğümü tam erişimli kavşak kurar; düğümün gerçek tipi sonradan verilir.
        from .core.kavsak_cozumu import TIPLER
        from .maptools.kavsak_cozumu_tool import KALDIR
        box_kc = QGroupBox("3. Kavşak çözümü")
        box_kc.setToolTip(
            "Ağ kurulurken her kesişim tam erişimli hemzemin kavşaktır: refüj açıklıkta tam genişlikte kesilir, "
            "uçları burunlu biter. Bir düğümün gerçek kavşak tipini burada seçip düğüme tıklayın. Çözüm düğümde "
            "saklanır ve ağ her yeniden kurulduğunda yeniden uygulanır; e-Plan'a aktarılmaz.")
        lay_kc = QHBoxLayout(box_kc)
        lay_kc.setSpacing(0)
        from .maptools.kavsak_cozumu_tool import ARALIK, cozum_simgesi
        kc_ogeleri = list(TIPLER.items()) + [(KALDIR, "Çözümü kaldır (tam erişimli kavşak): düğüm varsayılan kavşağa döner.")]
        for kod, ad in kc_ogeleri:
            d = QToolButton()
            d.setIcon(cozum_simgesi(kod, renk))
            d.setIconSize(QSize(24, 24))
            d.setToolTip(f"<b>{ad}</b><br>Seçip kavşak düğümüne tıklayın; imleç düğüme yaklaşınca düğüm işaretlenir.")
            d.setCheckable(True)
            d.setAutoRaise(True)
            d.setCursor(_POINTING_HAND)
            d.clicked.connect(lambda _c=False, k=kod: self._kavsak_cozumu_baslat(k))
            self._plan_dugmeleri[f"kavsak:{kod}"] = d
            lay_kc.addWidget(d)
        lay_kc.addSpacing(8)
        self.btn_kavsak_araligi = QToolButton()
        self.btn_kavsak_araligi.setIcon(cozum_simgesi(ARALIK, renk))
        self.btn_kavsak_araligi.setIconSize(QSize(24, 24))
        self.btn_kavsak_araligi.setToolTip(
            "<b>Kavşak aralığı eşikleri ve kavşak denetimi</b><br>Ana yolda ardışık kavşaklar arasındaki en az uzaklığı "
            "(yol tipine göre) girin, \"Kaydet ve denetle\"ye basın: eşikten yakın kavşaklar ve otoyolda katlı olmayan "
            "kesişmeler bir listede çıkar, satıra tıklayınca haritada gösterilir. e-Plan ön denetimi de aynı eşikleri kullanır.")
        self.btn_kavsak_araligi.setAutoRaise(True)
        self.btn_kavsak_araligi.setCursor(_POINTING_HAND)
        self.btn_kavsak_araligi.clicked.connect(self._on_kavsak_araligi)
        lay_kc.addWidget(self.btn_kavsak_araligi)
        lay_kc.addStretch(1)

        # Plan bilançosu: konut adalarının brüt yapı alanı x yoğunluk kademesi = alt-üst nüfus, Ek-2 açığı.
        box_bil = QGroupBox("6. Plan bilançosu")
        box_bil.setToolTip(
            "Brüt nüfus yoğunluğu (MPYY Ek-1e açıklama 1): bir hektar brüt yapı alanına düşen nüfus. Brüt yapı "
            "alanı = konut adası + kendi kullanımı için yerel donatı (Ek-2 kategorileri), yeşil alan ve iç "
            "yollar (ikinci derece yollar). Pay, konut adalarına alanlarıyla orantılı dağıtılır; planlama birimi "
            "seçilirse yalnız aynı birim içinde. YogunlukDeger girilmiş adada kademe yerine o değer kullanılır.")
        lay_bil = QVBoxLayout(box_bil)
        lay_bil.setSpacing(4)
        self.cmb_bil_bolge = QgsMapLayerComboBox()
        self.cmb_bil_bolge.setFilters(katman_suzgeci("poligon"))
        self.cmb_bil_bolge.setAllowEmptyLayer(True)
        self.cmb_bil_bolge.setLayer(None)
        self.cmb_bil_bolge.setToolTip("Planlama birimi (mahalle, bölge) katmanı: donatı ve yol payı yalnız aynı "
                                      "birimdeki konut adalarına dağıtılır. Boşsa plan geneli. Yalnız birim "
                                      "benzeri katmanlar listelenir: Planlama birimleri, BirimNo ya da Adi + Turu "
                                      "alanı olan ya da adında birim, mahalle, bölge geçen katman. Plan katmanları "
                                      "ve mevcut durum gibi bloklar yoktur.")
        self._bil_bolge_istisnalari()
        for sinyal in (QgsProject.instance().readProject, QgsProject.instance().layersAdded):
            sinyal.connect(self._bil_bolge_istisnalari)
        lay_bil.addWidget(QLabel("Planlama birimi (isteğe bağlı):"))
        lay_bil.addWidget(self.cmb_bil_bolge)
        # Planlama birimleri: plan dosyasında e-Plan'a gitmeyen tablo; seçili adalardan türetilir.
        satir_birim = QHBoxLayout()
        satir_birim.setSpacing(0)

        def birim_dugmesi(simge, ipucu, tiklaninca):
            d = QToolButton()
            d.setIcon(QgsApplication.getThemeIcon(simge))
            d.setIconSize(QSize(20, 20))
            d.setToolTip(ipucu)
            d.setAutoRaise(True)
            d.setCursor(_POINTING_HAND)
            d.clicked.connect(tiklaninca)
            satir_birim.addWidget(d)
            return d
        self.btn_birim_katmani = birim_dugmesi(
            "/mActionAddPolygon.svg", "<b>Birim katmanı</b><br>Planlama birimlerini plan dosyasında e-Plan'a "
            "gitmeyen ayrı bir tabloda açar ve yukarıda seçer. Birimi elle çizmek için katmanı düzenlemeye açıp "
            "QGIS'in poligon ekleme aracını kullanın.", self._on_birim_katmani)
        self.btn_birim_secili = birim_dugmesi(
            "/mActionSelectFreehand.svg", "<b>Seçili adalardan birim</b><br>Seçili adalar ve aralarındaki yollar tek "
            "birim olur; seçilmeyen adalara taşmaz. Birimin adı ve türü sorulur.", self._on_birim_secili)
        self.btn_birim_numarala = birim_dugmesi(
            "/mActionLabeling.svg", "<b>Birimleri numarala</b><br>Soldan sağa, yukarıdan aşağıya; var olan numaralar "
            "korunur. Shift ile basılırsa hepsi baştan numaralanır.", self._on_birim_numarala)
        self.btn_birim_bilanco = birim_dugmesi(
            "/mActionCalculateField.svg", "<b>Birim bilançosu (Excel)</b><br>Birim başına alan, kullanım dağılımı, "
            "alt-üst nüfus ve Ek-2 açığı; birim dışı satırıyla toplam plana eşit.", self._on_birim_bilanco)
        satir_birim.addStretch(1)
        lay_bil.addLayout(satir_birim)
        satir_pay = QHBoxLayout()
        self.chk_bil_donati = QCheckBox("Donatı payı")
        self.chk_bil_donati.setChecked(True)
        self.chk_bil_donati.setToolTip("Yerel donatı ve yeşil alanlar (Ek-2 kategorileri) brüt yapı alanına girer.")
        self.chk_bil_yol = QCheckBox("İç yol payı")
        self.chk_bil_yol.setChecked(True)
        self.chk_bil_yol.setToolTip("İkinci derece yollar ve kavşak adaları brüt yapı alanına girer; birinci derece "
                                    "ve erişme kontrollü yollar girmez.")
        satir_pay.addWidget(self.chk_bil_donati)
        satir_pay.addWidget(self.chk_bil_yol)
        satir_pay.addStretch(1)
        self.btn_otopark_varsayim = QPushButton("Otopark varsayımları…")
        self.btn_otopark_varsayim.setObjectName("SecondaryButton")
        self.btn_otopark_varsayim.setCursor(_POINTING_HAND)
        self.btn_otopark_varsayim.setToolTip(
            "Genel otopark ihtiyacının tahmini için varsayımlar: araç sahipliği, genel otoparkta karşılanan pay, "
            "birim park alanı (Otopark Yönetmeliği md. 4: manevra dahil en az 20 m²) ve ticaret-merkez alanı ek "
            "ihtiyacı. Otopark Yönetmeliği bölge ve genel otoparkı ihtiyaca göre plana bırakır, nüfusa bağlı yasal "
            "standart yoktur: sonuç yasal gereklilik değil, tahmindir.")
        self.btn_otopark_varsayim.clicked.connect(self._on_otopark_varsayim)
        lay_bil.addLayout(satir_pay)
        self.btn_acik_uclu = QPushButton("Açık uçlu yoğunluk gir…")
        self.btn_acik_uclu.setObjectName("SecondaryButton")
        self.btn_acik_uclu.setCursor(_POINTING_HAND)
        self.btn_acik_uclu.setToolTip(
            "Seyrek (50 kişi/ha altı) ve çok yüksek (gelişmede 401, mevcutta 601 kişi/ha üstü) kademelerin bir ucu "
            "açıktır; YogunlukDeger girilmezse nüfus belirsizdir ve plan denetimi uyarır. Bu pencere YogunlukDeger'i "
            "boş bu adaları gelişme konut, mevcut konut ve karma alan için ayrı ayrı listeler; her biri için bir "
            "kişi/ha değeri girersiniz, değer o adaların hepsine yazılır (tek Ctrl+Z). Dolu değerler değişmez.")
        self.btn_acik_uclu.clicked.connect(self._on_acik_uclu)
        lay_bil.addWidget(self.btn_acik_uclu)
        self.lbl_bilanco = QLabel("Planı çizip Hesapla'ya basın.")
        self.lbl_bilanco.setWordWrap(True)
        self.lbl_bilanco.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay_bil.addWidget(self.lbl_bilanco)
        self.btn_bilanco = QPushButton("Hesapla")
        self.btn_bilanco.setObjectName("SecondaryButton")
        self.btn_bilanco.setCursor(_POINTING_HAND)
        self.btn_bilanco.clicked.connect(self._on_bilanco)
        self.btn_bilanco_rapor = QPushButton("Rapor (Excel)…")
        self.btn_bilanco_rapor.setObjectName("SecondaryButton")
        self.btn_bilanco_rapor.setCursor(_POINTING_HAND)
        self.btn_bilanco_rapor.setToolTip("Plan açıklama raporu tabloları: arazi kullanım dağılımı, yoğunluk ve "
                                          "nüfus, Ek-2 (NİP kademesi, üst nüfusla) ve genel otopark (varsayıma "
                                          "dayalı tahmin).")
        self.btn_bilanco_rapor.clicked.connect(self._on_bilanco_rapor)
        self.btn_erisim = QPushButton("Donatı erişimi…")
        self.btn_erisim.setObjectName("SecondaryButton")
        self.btn_erisim.setCursor(_POINTING_HAND)
        self.btn_erisim.setToolTip(
            "Konut adalarından eğitim, sağlık, açık-yeşil, ibadet ve sosyal-kültürel donatılara yol ağı üzerinden "
            "yürüme erişimi (MPYY md. 12 mesafeleri; sosyal-kültürel mesafe mevzuatta yok, öneridir; hepsi "
            "değiştirilebilir). Otoyol yürünmez. Sonuç: erişen nüfus ve alan "
            "payı, 2SFCA sunum endeksi (1 = Ek-2 standardı karşılanıyor), erişim alanı ve erişemeyen adalar katmanları.")
        self.btn_erisim.clicked.connect(self._on_erisim)
        self.btn_karma_ata = QPushButton("Karma adalara yoğunluk ata")
        self.btn_karma_ata.setObjectName("SecondaryButton")
        self.btn_karma_ata.setCursor(_POINTING_HAND)
        self.btn_karma_ata.setToolTip(
            "Ticaret-konut gibi karma adaların nüfusu için yoğunluk kademesi atar: her karma adaya çevresindeki "
            "en yakın 5 konut adasından (en çok 500 m) en sık kademe KarmaKademe olarak yazılır. YogunlukDeger "
            "girilmiş adada o değer geçerlidir. KarmaKademe'si dolu adalara dokunulmaz; Shift ile basarsanız "
            "üzerine yazılır. Tek adımda geri alınır.")
        self.btn_karma_ata.clicked.connect(self._on_karma_ata)
        lay_bil.addWidget(self.btn_bilanco)
        lay_bil.addWidget(self.btn_karma_ata)
        lay_bil.addWidget(self.btn_bilanco_rapor)
        lay_bil.addWidget(self.btn_otopark_varsayim)
        lay_bil.addWidget(self.btn_erisim)

        # Plan ölçeği ve pafta: plan sınırını kaplayan paftalar, her biri PDF ve QGIS düzeni.
        box_pafta = QGroupBox("7. Çıktı ve sürümler")
        box_pafta.setToolTip("Plan onama sınırını (yoksa planın kapsamını) seçilen ölçekte kaplayan paftalar: "
                             "harita, lejant (yalnız çizilen türler), kuzey oku, ölçek çubuğu ve künye. Her pafta "
                             "seçilen biçimde (PDF, PNG, JPG, TIFF, SVG, HTML) yazılır ve Düzen Yöneticisi'ne "
                             "eklenir, orada ölçeği kilitli olarak elle düzenlenebilir.")
        lay_pafta_dis = QVBoxLayout(box_pafta)
        lay_pafta_dis.setSpacing(4)
        lay_pafta = QHBoxLayout()
        lay_pafta.setSpacing(4)
        from .core.plan_olcegi import PLAN_OLCEKLERI, olcek_etiketi, proje_olcegi
        self.cmb_plan_olcek = QComboBox()
        for o in PLAN_OLCEKLERI:
            self.cmb_plan_olcek.addItem(olcek_etiketi(o), o)
        self._plan_olcegi_kutusunu_yaz(proje_olcegi(QgsProject.instance()))
        self.cmb_plan_olcek.setToolTip(
            "Plan ve pafta ölçeği: değişince açık planın sembolleri, taramaları, sınır yazıları ve ada "
            "numaraları seçilen ölçeğe uyarlanır; paftalar bu ölçekte üretilir.")
        self.cmb_plan_olcek.currentIndexChanged.connect(self._on_plan_olcek_degisti)
        QgsProject.instance().readProject.connect(self._plan_olcegi_proje_degisti)
        QgsProject.instance().cleared.connect(self._plan_olcegi_proje_degisti)
        QgsProject.instance().layersAdded.connect(self._plan_olcegi_proje_degisti)
        self.cmb_pafta_kagit = QComboBox()
        for kagit in ("A0", "A1", "A2", "A3"):
            for yon, yatay in (("yatay", True), ("dikey", False)):
                self.cmb_pafta_kagit.addItem(f"{kagit} {yon}", (kagit, yatay))
        self.cmb_pafta_kagit.addItem("Özel boy (tek sayfa)", ("OZEL", True))
        self.cmb_pafta_kagit.setCurrentIndex(self.cmb_pafta_kagit.findText("A1 yatay"))
        self.cmb_pafta_kagit.setToolTip(
            "Kağıt boyutu ve yönü. Alan seçilen kağıda sığmazsa paftalara bölünür (A1, A2, B1 ...; her paftada "
            "pafta anahtarı). 'Özel boy': plan sınırının tamamı ölçekte tek sayfaya sığar, sayfa buna göre "
            "büyütülür (plotter rulosu için). Ölçek her durumda seçilen plan ölçeğidir.")
        self.cmb_pafta_bicim = QComboBox()
        for etiket, bicim in (("PDF", "pdf"), ("PNG", "png"), ("JPG / JPEG", "jpg"), ("TIFF", "tif"), ("SVG", "svg"),
                              ("HTML (ekran)", "html")):
            self.cmb_pafta_bicim.addItem(etiket, bicim)
        self.cmb_pafta_bicim.setToolTip(
            "Paftaların dosya biçimi. PDF ve SVG vektördür. PNG, JPG ve TIFF 300 dpi'dır (çok büyük özel boyda "
            "bellek için düşer), yanlarına dünya dosyası yazılır, QGIS'te koordinatlı açılır. HTML paftaları tek "
            "sayfada gösterir; ekran ve paylaşım içindir, ölçekli baskı için PDF alın.")
        self.chk_pafta_mpyy = QCheckBox("MPYY lejantıyla")
        self.chk_pafta_mpyy.setChecked(True)
        self.chk_pafta_mpyy.setToolTip(
            "Açıksa pafta ve elle düzenden önce MPYY 1.1.7 lejantı (üst konu grubu > alt sınıf > fonksiyon) "
            "planın kaydedilmiş haliyle kurulur (varsa yenilenir); lejant bu ağaçla basılır. Plan katmanları gizli "
            "kalır, çizime dönmek için 'MPYY lejantını kaldır'a basın. Resmî şemada etkisizdir.")
        self.chk_pafta_kenar_aks = QCheckBox("Ada kenarı ve yol aksıyla")
        self.chk_pafta_kenar_aks.setChecked(False)
        self.chk_pafta_kenar_aks.setToolTip(
            "Kapalıysa (varsayılan) Çizgiler katmanının ADA KENARI ve YOL ORTA AKSI çizgileri paftada ve lejantında "
            "çizilmez: ada kenarı yalnız geometri bölmeleri içindir, MPYY'de sembolü yoktur. Yol genişlik sembolü "
            "basılır. Plan stili ve ekran değişmez.")
        self.btn_pafta = QPushButton("Paftaları üret…")
        self.btn_pafta.setObjectName("SecondaryButton")
        self.btn_pafta.setCursor(_POINTING_HAND)
        self.btn_pafta.clicked.connect(self._on_pafta)
        self.btn_elle_duzen = QPushButton("Düzeni elle ayarla…")
        self.btn_elle_duzen.setObjectName("SecondaryButton")
        self.btn_elle_duzen.setCursor(_POINTING_HAND)
        self.btn_elle_duzen.setToolTip(
            "Tek bir yazdırma düzeni kurar ve Düzen Tasarımcısı'nda açar: harita plan sınırının ortasında, ölçek "
            "seçilen plan ölçeğine kilitli. Sayfa boyunu (Sayfa Özellikleri), harita çerçevesini ve içeriğin yerini "
            "elle değiştirin; ölçek değişmez. PDF, PNG, JPG, TIFF ya da SVG'yi tasarımcıdan alın.")
        self.btn_elle_duzen.clicked.connect(self._on_elle_duzen)
        self.btn_teslim_raporu = QPushButton("Plan teslim raporu…")
        self.btn_teslim_raporu.setObjectName("SecondaryButton")
        self.btn_teslim_raporu.setCursor(_POINTING_HAND)
        self.btn_teslim_raporu.setToolTip(
            "Teslim edilecek tek dosya: künye ve harita, plan bilançosu, nüfus ve yoğunluk, DOP, Ek-2 yeterliliği, "
            "Ek-2 Kıyas, İrdeleme özetleri, plan denetimi bulguları ve varsayımlar. Tarayıcıda açılan, Ctrl+P ile "
            "basılan bir HTML ve aynı içerikte çok sayfalı bir Excel yazılır. Eksik irdelemeler önce çalıştırılır.")
        self.btn_teslim_raporu.clicked.connect(self._on_teslim_raporu)
        lay_olcek = QHBoxLayout()
        lay_olcek.setSpacing(4)
        lay_olcek.addWidget(QLabel("Ölçek:"))
        lay_olcek.addWidget(self.cmb_plan_olcek, 1)
        lay_pafta.addWidget(QLabel("Kağıt:"))
        lay_pafta.addWidget(self.cmb_pafta_kagit, 1)
        lay_pafta_dis.addLayout(lay_olcek)
        lay_pafta_dis.addLayout(lay_pafta)
        lay_bicim = QHBoxLayout()
        lay_bicim.setSpacing(4)
        lay_bicim.addWidget(QLabel("Biçim:"))
        lay_bicim.addWidget(self.cmb_pafta_bicim, 1)
        lay_pafta_dis.addLayout(lay_bicim)
        lay_pafta_dis.addWidget(self.chk_pafta_mpyy)
        lay_pafta_dis.addWidget(self.chk_pafta_kenar_aks)
        lay_pafta_dis.addWidget(self.btn_pafta)
        lay_pafta_dis.addWidget(self.btn_elle_duzen)
        # MPYY 1.1.7 lejantı: üst konu grubu > alt sınıf > fonksiyon (isteğe bağlı sunum görünümü). Düğmeler alt
        # alta: yan yana dar panelde (258 px) sayfayı genişletiyordu.
        self.btn_mpyy_lejanti = QPushButton("MPYY uyumlu lejant oluştur")
        self.btn_mpyy_lejanti.setObjectName("SecondaryButton")
        self.btn_mpyy_lejanti.setCursor(_POINTING_HAND)
        self.btn_mpyy_lejanti.setToolTip(
            "Lejantı fonksiyon formundaki seçim zinciriyle kurar: üst konu grubu > alt sınıf > plan fonksiyonu "
            "(MPYY 1.1.7, Ek-1e). Katman ağacının en üstüne 'MPYY 1.1.7 Lejantı' grubu açılır; katmanlar planın "
            "salt okunur görünümleridir, veri ve üç plan katmanı değişmez. Sunum açıkken plan katmanları gizlenir, "
            "paftalar bu lejantla üretilir. Plan değişince yeniden basın; düzenlemeye dönmek için lejantı kaldırın.")
        self.btn_mpyy_lejanti.clicked.connect(self._on_mpyy_lejanti)
        self.btn_mpyy_lejanti_kaldir = QPushButton("MPYY lejantını kaldır")
        self.btn_mpyy_lejanti_kaldir.setObjectName("SecondaryButton")
        self.btn_mpyy_lejanti_kaldir.setCursor(_POINTING_HAND)
        self.btn_mpyy_lejanti_kaldir.setToolTip(
            "MPYY lejantı grubunu kaldırır; plan katmanları yeniden görünür, katman sırası eski haline döner.")
        self.btn_mpyy_lejanti_kaldir.clicked.connect(self._on_mpyy_lejanti_kaldir)
        lay_pafta_dis.addWidget(self.btn_mpyy_lejanti)
        lay_pafta_dis.addWidget(self.btn_mpyy_lejanti_kaldir)
        lay_pafta_dis.addWidget(self.btn_teslim_raporu)
        # Plan sürümleri: planın o anki hali ayrı bir GeoPackage; şimdiki planla karşılaştırma.
        self.btn_surum_kaydet = QPushButton("Sürüm kaydet")
        self.btn_surum_kaydet.setObjectName("SecondaryButton")
        self.btn_surum_kaydet.setCursor(_POINTING_HAND)
        self.btn_surum_kaydet.setToolTip(
            "Planın şimdiki halini (kaydedilmemiş düzenlemeler dahil) plan dosyasının yanına tarih-saatli ayrı bir "
            "GeoPackage olarak yazar (<plan>_surum_YYYYAAGG_SSDD.gpkg).")
        self.btn_surum_kaydet.clicked.connect(self._on_surum_kaydet)
        self.btn_surum_karsilastir = QPushButton("Sürümle karşılaştır…")
        self.btn_surum_karsilastir.setObjectName("SecondaryButton")
        self.btn_surum_karsilastir.setCursor(_POINTING_HAND)
        self.btn_surum_karsilastir.setToolTip(
            "Seçilen sürüm meri, şimdiki plan revizyon sayılır: kullanım geçişleri, eklenen ve kalkan adalar, ada "
            "numarası eşleşmesi. Sonuç katmanları projeye eklenir; isterseniz Excel'e yazılır.")
        self.btn_surum_karsilastir.clicked.connect(self._on_surum_karsilastir)
        lay_pafta_dis.addWidget(self.btn_surum_kaydet)
        lay_pafta_dis.addWidget(self.btn_surum_karsilastir)

        box_onar = QGroupBox("5. Onarım ve denetim")
        lay_onar = QVBoxLayout(box_onar)
        lay_onar.setSpacing(6)
        self.btn_mpyy_agi_kur = QPushButton("🔧 Yol Ağını Onar")
        self.btn_mpyy_agi_kur.setToolTip(
            "Onarım düğmesidir, her yoldan sonra basılmaz. Platformu, kavşakları ve ada kenarlarını "
            "bütün Yolorta akslarından baştan kurar; adalar yeni blok şekillerine uyar, fonksiyonları "
            "korunur. Ne zaman: plan eski sürümle çizildiyse; 'Aks düzenlenince ağı güncelle' kapalıyken "
            "akslar değiştiyse; platform ya da ada kenarları elle bozulduysa. Platformda elle yapılan "
            "düzeltmeler silinir.")
        self.btn_mpyy_agi_kur.setObjectName("SecondaryButton")
        self.btn_mpyy_agi_kur.setCursor(_POINTING_HAND)
        self.btn_mpyy_agi_kur.clicked.connect(self._on_mpyy_agi_kur)
        lay_onar.addWidget(self.btn_mpyy_agi_kur)
        self.chk_sinirda_kes = QCheckBox("Yolları plan sınırında kes")
        self.chk_sinirda_kes.setToolTip(
            "Açıkken yol platformu ve ada kenarları plan onama sınırında (PlanSiniri) kesilir; aks sınırın dışına "
            "uzasa da yol sınırda biter. Ağ bir sonraki güncellemede kurulurken uygulanır; hemen uygulamak için "
            "Yol Ağını Onar'a basın. Projeyle saklanır.")
        from .maptools.yol_agi_izleyici import SINIRDA_KES_OZELLIGI
        self.chk_sinirda_kes.setChecked(QgsProject.instance().readBoolEntry(*SINIRDA_KES_OZELLIGI, False)[0])
        self.chk_sinirda_kes.toggled.connect(self._on_sinirda_kes)
        lay_onar.addWidget(self.chk_sinirda_kes)
        self.btn_plan_denetle = QPushButton("🔎 Planı denetle")
        self.btn_plan_denetle.setToolTip(
            "Yol ağını ve adaları denetler: yakalanmamış yol ucu, örtüşen aks, cephesiz ve ince ada, kullanım ile "
            "yol kademesi, fonksiyonsuz ve numarasız ada, elle girilen yoğunluk değerleri (kademe dışı YogunlukDeger, "
            "KarmaKademe, KonutPayi) ve lejantın resmî MPYY gösterimleriyle uyumu. Bulgular listede açılır; satıra "
            "tıklayınca nesne seçilir ve harita ona yaklaşır.")
        self.btn_plan_denetle.setObjectName("SecondaryButton")
        self.btn_plan_denetle.setCursor(_POINTING_HAND)
        self.btn_plan_denetle.clicked.connect(self._on_plan_denetle)
        lay_onar.addWidget(self.btn_plan_denetle)
        self.btn_stil_yenile = QPushButton("🎨 Stilleri ve formları yenile")
        self.btn_stil_yenile.setToolTip(
            "Semboloji, etiketler ya da öznitelik formu bozulduysa: projedeki plan katmanlarının resmî MPYY "
            "stilini, etiketlerini, formunu, değer listelerini, ⚠ Kontrol ve ölçü alanlarını eklentinin tanımıyla "
            "yeniden kurar. Veriye dokunmaz. Yeni stil plan dosyasına da varsayılan stil olarak yazılır. Tablolar "
            "silinmiş ya da adları değişmişse (Package Layers) Veritabanı > 'Veritabanını onar ve içe aktar…' "
            "kullanın.")
        self.btn_stil_yenile.setObjectName("SecondaryButton")
        self.btn_stil_yenile.setCursor(_POINTING_HAND)
        self.btn_stil_yenile.clicked.connect(self._on_stil_yenile)
        lay_onar.addWidget(self.btn_stil_yenile)
        self.lbl_ag_durumu = QLabel("")
        self.lbl_ag_durumu.setWordWrap(True)
        self.lbl_ag_durumu.setStyleSheet(note_css("warn"))
        self.lbl_ag_durumu.setVisible(False)
        lay_onar.addWidget(self.lbl_ag_durumu)
        self._ag_durumu_zamanlayici = QTimer(self)
        self._ag_durumu_zamanlayici.setSingleShot(True)
        self._ag_durumu_zamanlayici.setInterval(1500)
        self._ag_durumu_zamanlayici.timeout.connect(self._ag_durumu_zamani)
        self._ag_bekleyen = set()
        QgsProject.instance().layersAdded.connect(self._ag_durumu_zamanla)
        from .maptools.yol_agi_izleyici import YolAgiIzleyici
        self._yol_izleyici = YolAgiIzleyici(self)
        self._yol_izleyici.guncellendi.connect(self._on_yol_agi_guncellendi)
        self._yol_izleyici.hata.connect(
            lambda m: self.iface.messageBar().pushWarning("Yol ağı", m) if self.iface else None)
        self._yol_izleyici.etkin(True)
        # Bölüm sırası: 1 yollar, 2 çizim yardımcıları, 3 kavşak çözümü, 4 adalar (fonksiyon, palet, stil boyacısı,
        # statü), 5 onarım, 6 plan bilançosu, 7 çıktı. Genişlik sembolü yolların bölümünde.
        lay_ciz.addWidget(box_sembol)
        # Hatlar: demiryolu, raylı toplu taşıma, enerji/boru hattı ve diğer çizgisel kullanımlar (yol ağına karışmaz).
        from .core.plan_araclari import hat_fonksiyonlari
        from .maptools.plan_araclari_tool import HIZLI_HATLAR, hat_simgesi
        box_hat = QGroupBox("Hatlar ve yolsuz ada kenarı")
        box_hat.setToolTip(
            "İlk düğme yolsuz ada kenarıdır: yol olmayan yerde (yeşil alan, dere, kullanım sınırı) adayı kapatan "
            "çizgi; kestiği adayı böler, kapattığı bloğu ada yapar, Yol Ağını Onar ona dokunmaz (birleşik şema). "
            "Ötekiler karayolu dışındaki çizgisel kullanımlardır: demiryolu, hızlı tren, raylı toplu taşıma, "
            "enerji nakil, boru ve içme suyu hatları, tünel, kıyı kenar çizgisi ... Çizgi katmanına yazılır, "
            "karayolu ağına ve adalara karışmaz.")
        lay_hat_dis = QVBoxLayout(box_hat)
        lay_hat_dis.setSpacing(4)
        from .core.plan_araclari import ELLE_ADA_KENARI
        self.btn_elle_kenar = QPushButton("Yolsuz ada kenarı")
        self.btn_elle_kenar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # dar panel
        self.btn_elle_kenar.setIcon(hat_simgesi(ELLE_ADA_KENARI, 24, renk))
        self.btn_elle_kenar.setToolTip(
            "<b>Yolsuz ada kenarı</b><br>Yol olmayan yerde (yeşil alan, dere, kullanım sınırı) adayı kapatan ada "
            "kenarı. Kestiği adayı böler, kapattığı bloğu ada yapar; Yol Ağını Onar ona dokunmaz.<br>"
            "Sol tık: nokta, Backspace: geri al, çift tık / sağ tık / Enter: bitir.")
        self.btn_elle_kenar.setObjectName("SecondaryButton")
        self.btn_elle_kenar.setCheckable(True)
        self.btn_elle_kenar.setCursor(_POINTING_HAND)
        self.btn_elle_kenar.setProperty("hat", ELLE_ADA_KENARI)
        self.btn_elle_kenar.clicked.connect(self._on_hat_dugme)
        lay_hat_dis.addWidget(self.btn_elle_kenar)
        # İkonlar dörderli satırlarda: tek satır dar panelde (258 px) sığmıyordu.
        lay_hat = QGridLayout()
        lay_hat.setSpacing(2)
        lay_hat_dis.addLayout(lay_hat)
        hat_sirasi = [0]

        def hat_yerlestir(w):
            lay_hat.addWidget(w, hat_sirasi[0] // 4, hat_sirasi[0] % 4)
            hat_sirasi[0] += 1
        self._hat_dugmeleri = {ELLE_ADA_KENARI: self.btn_elle_kenar}
        hizli_hat_kume = set()
        for kisa, fonksiyon in HIZLI_HATLAR:
            hizli_hat_kume.add(fonksiyon)
            d = QToolButton()
            d.setIcon(hat_simgesi(fonksiyon, 24, renk))
            d.setIconSize(QSize(22, 22))
            d.setToolTip(f"<b>{kisa}</b><br>{fonksiyon}<br>Sol tık: nokta, Backspace: geri al, çift tık / sağ tık / Enter: bitir.")
            d.setCheckable(True)
            d.setAutoRaise(True)
            d.setCursor(_POINTING_HAND)
            d.setProperty("hat", fonksiyon)
            d.clicked.connect(self._on_hat_dugme)
            self._hat_dugmeleri[fonksiyon] = d
            hat_yerlestir(d)
        self.btn_hat_diger = QToolButton()
        self.btn_hat_diger.setIcon(hat_simgesi(None, 24, renk))
        self.btn_hat_diger.setIconSize(QSize(22, 22))
        self.btn_hat_diger.setToolTip("<b>Diğer hatlar</b><br>Havaray, havai hat, triyaj, tünel, deniz/su ulaşımı, "
                                      "soğutma suyu hattı, kıyı kenar çizgisi, sahil şeridi, mania sınırı ...")
        self.btn_hat_diger.setAutoRaise(True)
        self.btn_hat_diger.setCursor(_POINTING_HAND)
        self.btn_hat_diger.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.mnu_hat = QMenu(self.btn_hat_diger)
        hat_gruplari = {}
        for satir in hat_fonksiyonlari():
            if satir["fonksiyon"] in hizli_hat_kume:
                continue
            hat_gruplari.setdefault(satir["detay_alt_sinifi"] or satir["detay_sinifi"], []).append(satir["fonksiyon"])
        for grup in sorted(hat_gruplari):
            alt = self.mnu_hat.addMenu(grup)
            for fonksiyon in hat_gruplari[grup]:
                eylem = alt.addAction(hat_simgesi(fonksiyon, 20, renk), fonksiyon)
                eylem.setData(fonksiyon)
        self.mnu_hat.triggered.connect(self._on_hat_menu)
        self.btn_hat_diger.setMenu(self.mnu_hat)
        hat_yerlestir(self.btn_hat_diger)
        lay_hat.setColumnStretch(4, 1)
        lay_ciz.addWidget(box_hat)
        box_adalar = QGroupBox("4. Adalar: fonksiyon, stil ve statü")
        lay_adalar = QVBoxLayout(box_adalar)
        lay_adalar.setSpacing(6)
        lay_adalar.setContentsMargins(2, 6, 2, 4)  # iç içe kutular dar panelde (258 px) sığsın
        for alt in (box_ada, box_palet, box_boya, box_statu):
            m = alt.layout().contentsMargins()
            alt.layout().setContentsMargins(4, m.top(), 4, m.bottom())
            lay_adalar.addWidget(alt)
        for kutu in (box_ciz, box_arac, box_kc, box_adalar, box_onar, box_bil, box_pafta):
            layout.addWidget(kutu)
        layout.addStretch(1)
        return tab

    @staticmethod
    def _enkesit_ipuclari(panel) -> None:
        """Enkesit panelinin (maptools/mpyy_road_panel.py) ipucu olmayan girdilerine ipucu. Panel refüjün
        bileşik ipucunu kendisi değiştirdiği için refüjde iç kutuya ve kaydırıcıya yazılır."""
        refuj = "Orta refüj genişliği; tek yönlü ve ikinci derece yolda refüj olmaz."
        serit = "Her yöndeki şerit sayısı (tek yönlü yolda toplam)."
        ipuclari = (
            (panel.cmb_tip, "Yol tipi (Ek-1e): taşıt yolu, refüj ve kaldırım varsayılanları buna göre; ikinci "
                            "derece yolda refüj olmaz."),
            (panel.chk_tek, "Tek yönlü yolda şerit sayısı toplamdır ve refüj olmaz."),
            (panel.spn_serit, serit),
            (panel.sld_serit, serit),
            (panel.serit_gen, "Bir şeridin genişliği."),
            (panel.refuj.kutu, refuj),
            (panel.refuj.kaydirici, refuj),
            (panel.sol, "Aks yönüne göre sol kaldırım genişliği."),
            (panel.sag, "Aks yönüne göre sağ kaldırım genişliği."),
            (panel.chk_esit, "Açıkken bir kaldırım değişince öteki de aynı değeri alır."),
        )
        for girdi, ipucu in ipuclari:
            if not girdi.toolTip():
                girdi.setToolTip(ipucu)

    def _create_tab_roads(self) -> QWidget:
        from qgis.gui import QgsCollapsibleGroupBox
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)

        self._tanim_karti(
            layout, "🛣️ Yol araçları",
            "Toplu yol işleri ve meri plan aktarımı; planı çizmek için Plan Çiz sayfasını kullanın.",
            "t-yollar")

        # MPYY katmanlarında toplu işler; plan çizimi "Plan Çiz" sayfasındadır.
        box_mpyy = QGroupBox("1. MPYY katmanlarında toplu işler")
        box_mpyy.setToolTip("Var olan Yolorta aksları ve elle çizilmiş ada kenarları için toplu işler.")
        lay_mpyy = QVBoxLayout(box_mpyy)
        lay_mpyy.setSpacing(6)
        self.btn_mpyy_platform = QPushButton("Yolorta'dan platform")
        self.btn_mpyy_platform.setToolTip(
            "Platformu olmayan Yolorta akslarına YolGenisligi ve enkesit alanlarından taşıt yolu, refüj, kaldırım "
            "ve ada kenarlarını Plan Çiz'in yol motoruyla kurar. Processing penceresinde açılır; tek düzenleme "
            "olarak yazılır, iptal edilirse katmanlar değişmez.")
        self.btn_mpyy_platform.setObjectName("PrimaryButton")
        self.btn_mpyy_platform.setCursor(_POINTING_HAND)
        self.btn_mpyy_platform.clicked.connect(self._on_mpyy_platform_batch)
        lay_mpyy.addWidget(self.btn_mpyy_platform)
        self.btn_mpyy_adalar = QPushButton("Ada kenarlarından adaları oluştur")
        self.btn_mpyy_adalar.setToolTip(
            "Yolların çevrelediği alanlar (kaldırımın iç tarafı) imar adası poligonu olur; ada ile yol "
            "platformu aynı sınırı paylaşır. Çizgiler katmanında ada kenarı seçiliyse yalnız seçili "
            "kenarların sınırladığı adalar oluşur, seçim yoksa hepsi. MPYY Yol Çiz ve canlı yol ağı "
            "adaları kendiliğinden oluşturur; bu düğme ada kenarlarını QGIS araçlarıyla elle "
            "çizdiğinizde gerekir. Önceden oluşturulmuş adalar yeniden eklenmez.")
        self.btn_mpyy_adalar.setObjectName("SecondaryButton")
        self.btn_mpyy_adalar.setCursor(_POINTING_HAND)
        self.btn_mpyy_adalar.clicked.connect(self._on_mpyy_adalar)
        lay_mpyy.addWidget(self.btn_mpyy_adalar)
        layout.addWidget(box_mpyy)

        # Var olan (meri) planın birleşik veritabanına aktarımı (core/meri_aktar.py, sihirbaz penceresi).
        box_meri = QGroupBox("2. Meri planı aktarma")
        box_meri.setToolTip("Meri planın adalarını, yol akslarını, plan sınırını ve statülerini Plan Çiz'de "
                            "düzenlenebilir birleşik plana aktarır.")
        lay_meri = QVBoxLayout(box_meri)
        lay_meri.setSpacing(6)
        lbl_meri = QLabel(
            "Fonksiyonu yazılı imar adaları, niteliksiz yol aksları ve plan onama sınırı birleşik veritabanına "
            "aktarılır. Yol genişlikleri adalar arası boşluktan tahmin edilir; platform ve bloklar Plan Çiz'in yol "
            "motoruyla kurulur, bloklar meri fonksiyonlarını alır.")
        lbl_meri.setWordWrap(True)
        lbl_meri.setStyleSheet(text_css("subtle", "8.5pt"))
        lay_meri.addWidget(lbl_meri)
        self.btn_meri_aktar = QPushButton("Meri planı aktar…")
        self.btn_meri_aktar.setToolTip(
            "Sihirbaz: kaynak katmanlar, fonksiyon eşleme tablosu (JSON kaydet/yükle), seçenekler (standart yol "
            "genişlikleri, 1. derece eşiği, yoğunluk kademeleri), aktarım ve rapor. Aynı iş Processing'de "
            "'Meri planı birleşik veritabanına aktar' algoritmasıdır.")
        self.btn_meri_aktar.setObjectName("SecondaryButton")
        self.btn_meri_aktar.setCursor(_POINTING_HAND)
        self.btn_meri_aktar.clicked.connect(self._on_meri_aktar)
        lay_meri.addWidget(self.btn_meri_aktar)
        layout.addWidget(box_meri)

        # MPYY dışı çizgi katmanları için üç aşama. MPYY katmanlarında aynı işi MPYY Yol Çiz,
        # Yolorta'dan platform ve Ada kenarlarından adaları oluştur yapar; bu yüzden kapalı başlar.
        box_eski = QgsCollapsibleGroupBox("3. MPYY dışı aks katmanları")
        box_eski.setToolTip(
            "Herhangi bir yol aksı çizgi katmanından (ör. CAD ya da OSM aksları) çizgi tabanlı platform, "
            "kavşak ve poligon üretir. MPYY katmanlarında yukarıdaki araçları kullanın.")
        lay_eski = QVBoxLayout(box_eski)
        lbl_eski = QLabel(
            "MPYY katmanlarıyla çalışıyorsanız bunlara gerek yok: Plan Çiz aynı işi MPYY poligonlarıyla yapar ve "
            "adaları kendiliğinden oluşturur. Bu üç aşama MPYY dışı bir aks katmanı için çizgi tabanlı sonuç üretir.")
        lbl_eski.setWordWrap(True)
        lbl_eski.setStyleSheet(text_css("subtle", "8.5pt"))
        lay_eski.addWidget(lbl_eski)

        box_plat = QGroupBox("1. aşama: yol platformu")
        box_plat.setToolTip("Aksın iki yanına taşıt yolu, refüj ve kaldırım (bordür) çizgileri üretir.")
        lay_plat = QVBoxLayout(box_plat)
        lay_plat.setSpacing(6)
        form_plat = QFormLayout()
        form_plat.setSpacing(6)
        self.cmb_road_layer = QgsMapLayerComboBox()
        self.cmb_road_layer.setFilters(katman_suzgeci("cizgi"))
        self.cmb_road_layer.setToolTip("Yol orta çizgisi (aks) katmanı.")
        form_plat.addRow("Aks katmanı:", self.cmb_road_layer)
        self.cmb_road_width_field = QComboBox()
        self.cmb_road_width_field.setToolTip("Yolun toplam genişliğini yazan sütun; ondalık virgül okunur (12,5). "
                                             "Okunamayan değerde (ör. \"20 m\") varsayılan genişlik alınır ve "
                                             "uyarılır; genişliği 0 olan yol atlanır.")
        self.cmb_road_layer.layerChanged.connect(self._road_layer_combo_changed)
        form_plat.addRow("Genişlik sütunu:", self.cmb_road_width_field)
        self.spn_default_road_width = QDoubleSpinBox()
        self.spn_default_road_width.setRange(3.0, 100.0)
        self.spn_default_road_width.setValue(12.0)
        self.spn_default_road_width.setSuffix(" m")
        self.spn_default_road_width.setToolTip("Genişlik sütunu seçilmezse ya da değer okunamazsa kullanılan "
                                               "toplam yol genişliği.")
        form_plat.addRow("Varsayılan genişlik:", self.spn_default_road_width)
        self.spn_sidewalk_width = QDoubleSpinBox()
        self.spn_sidewalk_width.setRange(0.0, 20.0)
        self.spn_sidewalk_width.setValue(2.0)
        self.spn_sidewalk_width.setSuffix(" m")
        self.spn_sidewalk_width.setToolTip("Her iki yandaki kaldırım (bordür) genişliği.")
        form_plat.addRow("Kaldırım genişliği:", self.spn_sidewalk_width)
        self.spn_median_width = QDoubleSpinBox()
        self.spn_median_width.setRange(0.0, 20.0)
        self.spn_median_width.setValue(0.0)
        self.spn_median_width.setSuffix(" m")
        self.spn_median_width.setToolTip("Orta refüj genişliği; 0: refüj yok.")
        form_plat.addRow("Orta refüj:", self.spn_median_width)
        lay_plat.addLayout(form_plat)
        self.btn_run_platform = QPushButton("Platform ve kaldırımı üret")
        self.btn_run_platform.setToolTip("Yol platformu, refüj ve kaldırım çizgilerini yeni katman olarak üretir; "
                                         "çıktı 2. aşamada seçilir.")
        self.btn_run_platform.setObjectName("SecondaryButton")
        self.btn_run_platform.setCursor(_POINTING_HAND)
        self.btn_run_platform.clicked.connect(self._on_run_road_platform)
        lay_plat.addWidget(self.btn_run_platform)
        lay_eski.addWidget(box_plat)

        box_kavsak = QGroupBox("2. aşama: kavşak kırpma")
        box_kavsak.setToolTip("Kavşak içindeki sınır ve bordür çizgilerini siler, köşeleri yuvarlar.")
        lay_kavsak = QVBoxLayout(box_kavsak)
        lay_kavsak.setSpacing(6)
        form_kavsak = QFormLayout()
        form_kavsak.setSpacing(6)
        self.cmb_kavsak_layer = QgsMapLayerComboBox()
        self.cmb_kavsak_layer.setFilters(katman_suzgeci("cizgi"))
        self.cmb_kavsak_layer.setToolTip("1. aşamanın ürettiği platform çizgileri.")
        form_kavsak.addRow("Platform çizgileri:", self.cmb_kavsak_layer)
        self.spn_kavsak_trim = QDoubleSpinBox()
        self.spn_kavsak_trim.setRange(0.0, 50.0)
        self.spn_kavsak_trim.setValue(8.0)
        self.spn_kavsak_trim.setSuffix(" m")
        self.spn_kavsak_trim.setToolTip("Ada köşesi yarıçapı; bordür yayı bu yarıçap + kaldırım genişliğidir. "
                                        "0: köşe yuvarlanmaz.")
        form_kavsak.addRow("Köşe yarıçapı:", self.spn_kavsak_trim)
        lay_kavsak.addLayout(form_kavsak)
        self.btn_run_kavsak = QPushButton("Kavşak hatlarını kırp")
        self.btn_run_kavsak.setToolTip("Kavşak içindeki çizgileri siler ve köşeleri yuvarlar; çıktı 3. aşamada "
                                       "seçilir.")
        self.btn_run_kavsak.setObjectName("SecondaryButton")
        self.btn_run_kavsak.setCursor(_POINTING_HAND)
        self.btn_run_kavsak.clicked.connect(self._on_run_kavsak_trim)
        lay_kavsak.addWidget(self.btn_run_kavsak)
        lay_eski.addWidget(box_kavsak)

        box_poly = QGroupBox("3. aşama: poligonlaştırma")
        box_poly.setToolTip("Kapanmış yol sınır çizgilerini poligona çevirir ve plan fonksiyonlarıyla eşleştirir.")
        lay_poly = QVBoxLayout(box_poly)
        lay_poly.setSpacing(6)
        form_poly = QFormLayout()
        form_poly.setSpacing(6)
        self.cmb_poly_road_layer = QgsMapLayerComboBox()
        self.cmb_poly_road_layer.setFilters(katman_suzgeci("cizgi"))
        self.cmb_poly_road_layer.setToolTip("2. aşamanın ürettiği kapanmış yol sınır çizgileri.")
        form_poly.addRow("Yol sınır çizgileri:", self.cmb_poly_road_layer)
        self.cmb_poly_plan_layer = QgsMapLayerComboBox()
        self.cmb_poly_plan_layer.setFilters(katman_suzgeci("poligon"))
        self.cmb_poly_plan_layer.setToolTip("Fonksiyonları poligonlara aktarılacak NİP plan kullanım katmanı.")
        form_poly.addRow("Plan kullanım katmanı:", self.cmb_poly_plan_layer)
        lay_poly.addLayout(form_poly)
        self.btn_run_poly = QPushButton("Yolları poligonlaştır")
        self.btn_run_poly.setToolTip("Yol ve ada poligonlarını üretir ve plan fonksiyonlarına bağlar.")
        self.btn_run_poly.setObjectName("SecondaryButton")
        self.btn_run_poly.setCursor(_POINTING_HAND)
        self.btn_run_poly.clicked.connect(self._on_run_road_polygonize)
        lay_poly.addWidget(self.btn_run_poly)
        lay_eski.addWidget(box_poly)
        box_eski.setCollapsed(True)
        layout.addWidget(box_eski)

        layout.addStretch(1)
        return tab

    def _mpyy_cizim_dugmeleri(self):
        from .maptools.mpyy_road_tool import DUZ, YAY, YUVARLAK
        return {DUZ: self.btn_mpyy_road, YAY: self.btn_mpyy_yay, YUVARLAK: self.btn_mpyy_yuvarlak}

    def _on_mpyy_yaricap(self, deger):
        QgsSettings().setValue("pln3113_nip/yol/kose_yaricapi", float(deger))
        tool = getattr(self, "_mpyy_road_tool", None)
        if tool is not None:
            tool.yaricap = float(deger)
            tool._ciz(tool._imlec)
            tool._durum()

    def _on_mpyy_road_draw(self, kip="duz"):
        tool = getattr(self, "_mpyy_road_tool", None)
        if tool is not None:
            if tool.kip == kip:
                self._mpyy_road_stop()
                return
            tool.kip = kip  # çizim sürerken kip değişir
            tool._temizle()
            tool._durum()
            for k, d in self._mpyy_cizim_dugmeleri().items():
                d.setChecked(k == kip)
            return
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        if eksik:
            QMessageBox.warning(
                self, "MPYY Yol",
                "Projede bulunamayan katman: " + ", ".join(eksik)
                + "\n\nÖnce Veritabanı sayfasında plan veritabanını (resmî ya da birleşik MPYY) oluşturup "
                  "yükleyin.")
            self._mpyy_cizim_dugmeleri()[kip].setChecked(False)
            return
        if not self.iface:
            self._mpyy_cizim_dugmeleri()[kip].setChecked(False)
            return
        self.pnl_mpyy_profil.setVisible(True)
        for k, d in self._mpyy_cizim_dugmeleri().items():
            d.setChecked(k == kip)
        self._mpyy_road_tool = MpyyYolCizimAraci(self.iface, self.pnl_mpyy_profil.profil(), kip,
                                                 self.spn_mpyy_yaricap.value())
        self._mpyy_road_tool.mesaj.connect(lambda text: self.iface.statusBarIface().showMessage(text))
        canvas = self.iface.mapCanvas()
        canvas.setMapTool(self._mpyy_road_tool)
        canvas.setFocus()
        with contextlib.suppress(TypeError, RuntimeError):
            canvas.mapToolSet.disconnect(self._on_mpyy_tool_changed)
        canvas.mapToolSet.connect(self._on_mpyy_tool_changed)

    def _on_mpyy_tasi(self):
        from .maptools.kavsak_tasi_tool import KavsakTasimaAraci
        if not self.iface:
            self.btn_mpyy_tasi.setChecked(False)
            return
        canvas = self.iface.mapCanvas()
        mevcut = getattr(self, "_mpyy_tasi_tool", None)
        if mevcut is not None and canvas.mapTool() is mevcut:
            canvas.unsetMapTool(mevcut)
            return
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        if eksik:
            QMessageBox.warning(self, "Kavşak / Aks Taşı", "Projede bulunamayan katman: " + ", ".join(eksik))
            self.btn_mpyy_tasi.setChecked(False)
            return
        self._mpyy_tasi_tool = KavsakTasimaAraci(self.iface)
        self._mpyy_tasi_tool.mesaj.connect(lambda text: self.iface.statusBarIface().showMessage(text))
        self._mpyy_tasi_tool.deactivated.connect(lambda: self.btn_mpyy_tasi.setChecked(False))
        canvas.setMapTool(self._mpyy_tasi_tool)
        canvas.setFocus()

    def _on_mpyy_profil_changed(self, profil):
        tool = getattr(self, "_mpyy_road_tool", None)
        if tool is not None and not profil.dogrula():
            tool.profil_ayarla(profil)

    def _mpyy_road_stop(self):
        """Paneli kapatır, düğmeyi eski haline getirir; araç etkinse bırakılır."""
        tool = getattr(self, "_mpyy_road_tool", None)
        self._mpyy_road_tool = None
        self.pnl_mpyy_profil.setVisible(False)
        for d in self._mpyy_cizim_dugmeleri().values():
            d.setChecked(False)
        if self.iface and tool is not None and self.iface.mapCanvas().mapTool() is tool:
            self.iface.mapCanvas().unsetMapTool(tool)

    def _on_mpyy_tool_changed(self, new_tool, *_):
        if new_tool is not getattr(self, "_mpyy_road_tool", None):
            with contextlib.suppress(TypeError, RuntimeError):
                self.iface.mapCanvas().mapToolSet.disconnect(self._on_mpyy_tool_changed)
            self._mpyy_road_stop()

    def _on_meri_aktar(self):
        from .maptools.meri_aktar_penceresi import meri_aktar_penceresi_ac
        # Modsuz pencere: başvuru tutulur, yoksa çöp toplayıcı kapatır.
        self._meri_penceresi = meri_aktar_penceresi_ac(self.iface, self.iface.mainWindow() if self.iface else self)

    def _on_mpyy_adalar(self):
        from .core.arayuz import hata_goster
        from .maptools.mpyy_road_tool import adalari_uret
        try:
            sonuc = adalari_uret()
        except (ValueError, RuntimeError) as exc:  # öğrenciye açık mesaj (ör. katman bulunamadı)
            QMessageBox.warning(self, "İmar adaları", str(exc))
            return
        except Exception as exc:  # beklenmeyen hata: kısa ileti, iz günlüğe
            hata_goster(self, "İmar adaları", exc)
            return
        kapsam = (f"seçili {sonuc['secili_kenar']} ada kenarına değen" if sonuc.get("secili_kenar")
                  else "yollarla çevrili bütün")
        satirlar = [f"{kapsam.capitalize()} alanlardan {sonuc['eklenen']} ada oluşturuldu "
                    f"({sonuc['katman'].name()}). Yeni adalar seçili ve turuncu kesik çizgiyle gösteriliyor."
                    if sonuc["eklenen"] else f"Yeni ada oluşturulmadı ({sonuc['katman'].name()})."]
        if sonuc.get("secilmemis"):
            satirlar.append(f"{sonuc['secilmemis']} ada daha önce oluşturulmuş ama fonksiyonu seçilmemiş: "
                            "haritada seçili ve turuncu kesik çizgiyle gösteriliyor. Katman düzenleme kipindeyse "
                            "kaydetmeyi unutmayın.")
        diger_mevcut = sonuc["mevcut"] - sonuc.get("secilmemis", 0)
        if diger_mevcut > 0:
            satirlar.append(f"{diger_mevcut} alanda fonksiyonu seçilmiş bir ada zaten var; yeniden eklenmedi.")
        if not sonuc["eklenen"] and not sonuc["mevcut"]:
            satirlar.append("Yollarla her yandan çevrili bir alan bulunamadı. Ada, yolların tamamen "
                            "çevirdiği alandır; yol ağının kenarında bir yanı açık kalan alanlar (ör. tek bir "
                            "kavşağın dört yanı) ada olmaz. Bu alanları ada yapmak için yanlarını bir yolla "
                            "kapatın" + ("." if sonuc["sinir"] else " ya da isterseniz plan onama sınırı çizin."))
        if sonuc.get("kaydedildi"):
            satirlar.append("Adalar kaydedildi (fid atandı, çizen ve ilk çizim dolu). Şimdi her adanın "
                            "plan fonksiyonunu seçin.")
        elif sonuc["eklenen"] and sonuc["katman"].isEditable():
            satirlar.append("Katman zaten düzenleme kipinde olduğu için adalar kaydedilmedi; fid, katmanı "
                            "kaydettiğinizde atanır. Fonksiyonlarını seçip katmanı kaydedin.")
        if self.iface:
            self.iface.setActiveLayer(sonuc["katman"])
        QMessageBox.information(self, "İmar adaları", "\n\n".join(satirlar))

    def _on_mpyy_ada_tasi(self):
        from .maptools.mpyy_road_tool import adalara_fonksiyon_ver
        fonksiyon = self.cmb_mpyy_ada_fonksiyon.currentData()
        try:
            sonuc = adalara_fonksiyon_ver(fonksiyon)
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "İmar adaları", exc)
            return
        if self.iface:
            self.iface.messageBar().pushSuccess(
                "İmar adaları", f"{sonuc['ada']} adaya '{fonksiyon}' verildi ({sonuc['tablo']}).")

    def _on_mpyy_canli(self, acik):
        self._yol_izleyici.etkin(acik)

    def _on_hizli_cizim(self, acik):
        """Hızlı çizim anahtarı: plan katmanları sade görünüme alınır ya da tam stile döner."""
        try:
            sayi = self._hizli_cizim.ac() if acik else self._hizli_cizim.kapat()
        except Exception as exc:  # öğrenciye açık mesaj; anahtar katmanların durumuna döner
            uyari_goster(self, "Hızlı çizim", exc)
            self._hizli_cizim_durumu(self._hizli_cizim.istenen)
            return
        if acik and not sayi:
            self._hizli_cizim_durumu(False)
            if self.iface:
                self.iface.messageBar().pushInfo("Hızlı çizim", "Projede plan katmanı yok: önce planı yükleyin.")
            return
        if self.iface:
            self.iface.messageBar().pushInfo(
                "Hızlı çizim", f"{sayi} plan katmanı sade görünümde; pafta ve e-Plan çıktısı tam stille yazılır."
                if acik else "Plan katmanları tam stile döndü.")

    def _hizli_cizim_durumu(self, acik):
        """Anahtarı katmanların durumuna getirir (proje kapanınca, açılınca), işlem yapmadan."""
        self.chk_hizli_cizim.blockSignals(True)
        self.chk_hizli_cizim.setChecked(bool(acik))
        self.chk_hizli_cizim.blockSignals(False)

    def _tam_stille(self):
        """Pafta, e-Plan aktarımı, sürüm kaydı ve ada numarası etiketi tam stille ve tam Kontrol ile çalışır:
        hızlı çizim veya ultra taslak kipi açıksa geçici tam duruma döner, iş bitince geri gelir."""
        ultra = getattr(self, "_ultra_mod", None)
        if ultra is not None:
            return ultra.tam_kip()
        yonetici = getattr(self, "_hizli_cizim", None)
        return yonetici.tam_stille() if yonetici is not None else contextlib.nullcontext()

    def _on_ultra_hizli(self, acik):
        """Ultra hızlı taslak kipi anahtarı."""
        ultra = getattr(self, "_ultra_mod", None)
        if ultra is None:
            return
        if acik:
            onceki_hizli = self.chk_hizli_cizim.isChecked()
            onceki_canli = self.chk_mpyy_canli.isChecked()
            try:
                sonuc = ultra.ac(onceki_hizli=onceki_hizli, onceki_canli=onceki_canli)
            except Exception as exc:  # öğrenciye açık mesaj
                uyari_goster(self, "Ultra hızlı taslak kipi", exc)
                self._ultra_durumu_degisti(False)
                return
            if not sonuc["plan"] and not sonuc["harici"]:
                self._ultra_durumu_degisti(False)
                if self.iface:
                    self.iface.messageBar().pushInfo(
                        "Ultra hızlı taslak kipi",
                        "Projede plan katmanı ya da büyük vektör katmanı yok: önce veriyi yükleyin.")
                return
            if sonuc["plan"]:
                self._hizli_cizim_durumu(True)
                self.chk_hizli_cizim.setEnabled(False)
            self.chk_mpyy_canli.blockSignals(True)
            self.chk_mpyy_canli.setChecked(False)
            self.chk_mpyy_canli.setEnabled(False)
            self.chk_mpyy_canli.blockSignals(False)
            self._yol_izleyici.etkin(False)
            self.wdg_ultra_serit.setVisible(True)
            self._ultra_bekleyen_degisti(ultra.bekleyen_aks)
            if self.iface:
                parca = []
                if sonuc["plan"]:
                    parca.append(f"{sonuc['plan']} plan katmanı")
                if sonuc["harici"]:
                    parca.append(f"{sonuc['harici']} büyük harici katman")
                self.iface.messageBar().pushInfo(
                    "Ultra hızlı taslak kipi",
                    f"Etkin ({', '.join(parca)}): yol platformu, Kontrol ve otomatik bilanço duraklatıldı.")
        else:
            bekleyen = ultra.kapat(hizliyi_geri_al=True)
            self.chk_hizli_cizim.setEnabled(True)
            self._hizli_cizim_durumu(self._hizli_cizim.istenen)
            self.chk_mpyy_canli.setEnabled(True)
            self.chk_mpyy_canli.blockSignals(True)
            self.chk_mpyy_canli.setChecked(ultra.onceki_canli)
            self.chk_mpyy_canli.blockSignals(False)
            self._yol_izleyici.etkin(ultra.onceki_canli)
            self.wdg_ultra_serit.setVisible(False)
            if getattr(self, "_bilanco_eski", False) and self._bilanco_gorunur():
                self._bilanco_sayfa_degisti()
            if bekleyen > 0:
                if self.iface and hasattr(self.iface, "mainWindow"):
                    cevap = QMessageBox.question(
                        self, "Ultra hızlı taslak kipi",
                        f"Taslak kipinde {sayi(bekleyen)} yol değişikliği (eklenen ya da silinen aks) bekliyor; "
                        "platform ve adalar şimdi kurulsun mu?")
                    if cevap == QMessageBox.StandardButton.Yes:
                        self._on_ultra_agi_kur()
                    else:
                        ultra.bekleyen_sifirla()
                        self.iface.messageBar().pushInfo(
                            "Ultra hızlı taslak kipi",
                            "Bekleyen aksları istediğiniz zaman Plan Çiz > Onarım > Yol Ağını Onar ile kurabilirsiniz.")
                else:
                    ultra.bekleyen_sifirla()
            elif self.iface:
                self.iface.messageBar().pushInfo("Ultra hızlı taslak kipi", "Kapatıldı; normal görünüm ve denetimler etkin.")

    def _ultra_durumu_degisti(self, acik):
        """Proje açılıp kapanınca ultra anahtarını ve bağlı kutuları sinyalsiz sıfırlar."""
        self.chk_ultra_hizli.blockSignals(True)
        self.chk_ultra_hizli.setChecked(bool(acik))
        self.chk_ultra_hizli.blockSignals(False)
        if not acik:
            self.chk_hizli_cizim.setEnabled(True)
            ultra = getattr(self, "_ultra_mod", None)
            onceki_canli = ultra.onceki_canli if ultra is not None else True
            self.chk_mpyy_canli.setEnabled(True)
            self.chk_mpyy_canli.blockSignals(True)
            self.chk_mpyy_canli.setChecked(onceki_canli)
            self.chk_mpyy_canli.blockSignals(False)
            self._yol_izleyici.etkin(onceki_canli)
            self.wdg_ultra_serit.setVisible(False)

    def _ultra_bekleyen_degisti(self, adet: int):
        if silindi_mi(getattr(self, "lbl_ultra_durum", None)):
            return
        if adet > 0:
            self.lbl_ultra_durum.setText(
                f"Taslak kipi açık ({sayi(adet)} bekleyen yol değişikliği): platform ve adalar için Ağı kur "
                "düğmesine basın.")
        else:
            self.lbl_ultra_durum.setText(
                "Taslak kipi açık: yol platformu, Kontrol ve otomatik bilanço duraklatıldı.")

    def _on_ultra_agi_kur(self, *_):
        self._on_mpyy_agi_kur()

    def _on_yol_agi_guncellendi(self, sonuc):
        if not self.iface:
            return
        if sonuc.get("yerel"):
            metin = f"Değişen yolun çevresi yeniden kuruldu ({sonuc['kavsak']} kavşak)"
        else:
            metin = f"{sonuc['yol']} yol, {sonuc['kavsak']} kavşak yeniden kuruldu"
        if sonuc["guncellenen_ada"] or sonuc["yeni_ada"]:
            metin += f"; {sonuc['guncellenen_ada']} ada yeni şekline uydu"
            if sonuc["yeni_ada"]:
                metin += f", {sonuc['yeni_ada']} yeni ada (fonksiyonu seçilmemiş)"
        if sonuc.get("hafizadan_ada"):
            metin += f"; {sonuc['hafizadan_ada']} ada hafızadan nitelikleriyle geri geldi"
        if sonuc["kesilen"]:
            metin += f"; {sonuc['kesilen']} kullanım poligonu yol platformundan kesildi"
        if sonuc["hata"]:
            self.iface.messageBar().pushWarning("Yol ağı", metin + ". Sorun: " + "; ".join(sonuc["hata"][:3]))
        else:
            self.iface.messageBar().pushSuccess("Yol ağı", metin + ".")

    def _on_statu_dugme(self, *_):
        dugme = self.sender()
        if dugme is not None and dugme.property("statu"):
            self._statu_baslat(dugme.property("statu"))

    def _on_statu_getir(self, *_):
        """Başka bir poligon katmanından statü: pencere, sonra tek geri alma adımıyla yazım."""
        from .core import plan_araclari as pa
        from .maptools.statu_getir_penceresi import StatuGetirPenceresi
        pencere = StatuGetirPenceresi(self)
        if not pencere.exec():
            return None
        secim = pencere.secim()
        if secim is None:
            uyari_goster(self, "Statü", ValueError("Listeden bir statü seçin."))
            return None
        try:
            s = pa.katmandan_statu_al(secim["fonksiyon"], secim["kaynak"], secim["sadece_secili"],
                                      secim["birlestir"], secim["kirp"])
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Statü", exc)
            return None
        if self.iface:
            ek = f", {s['atlanan']} nesne atlandı" if s["atlanan"] else ""
            self.iface.messageBar().pushSuccess(
                "Statü", f"{secim['fonksiyon']}: {secim['kaynak'].name()} katmanından {s['eklenen']} statü "
                f"({sayi(s['alan_m2'] / 10000, 2)} ha){ek}. Adalara dokunulmadı.")
        return s

    def _on_statu_menu(self, eylem):
        if eylem is not None and eylem.data():
            self._statu_baslat(eylem.data())

    def _on_hat_dugme(self, *_):
        dugme = self.sender()
        if dugme is not None and dugme.property("hat"):
            self._hat_baslat(dugme.property("hat"))

    def _on_hat_menu(self, eylem):
        if eylem is not None and eylem.data():
            self._hat_baslat(eylem.data())

    def _hat_baslat(self, fonksiyon: str):
        """Demiryolu, raylı toplu taşıma, altyapı vb. çizgisel kullanım çizim aracını açar."""
        from .maptools.plan_araclari_tool import PlanAraci
        if not self.iface:
            dugme = self._hat_dugmeleri.get(fonksiyon)
            if dugme is not None:
                dugme.setChecked(False)
            return
        canvas = self.iface.mapCanvas()
        mevcut = getattr(self, "_plan_araci", None)
        if isinstance(mevcut, PlanAraci) and canvas.mapTool() is mevcut and mevcut.kod == "hat" and mevcut.hat == fonksiyon:
            canvas.unsetMapTool(mevcut)
            return
        for d in self._plan_dugmeleri.values():
            d.setChecked(False)
        for f_adi, d in self._hat_dugmeleri.items():
            d.setChecked(f_adi == fonksiyon)
        self._plan_olcu_goster("hat")
        self._plan_araci = PlanAraci(self.iface, "hat", self._plan_olcusu, hat=fonksiyon)
        self._plan_araci.mesaj.connect(self._sembol_mesaji)
        self._plan_araci.deactivated.connect(self._plan_araci_kapandi)
        canvas.setMapTool(self._plan_araci)

    def _on_ada_ustte(self, acik):
        from .core import ada_ustte
        ada_ustte.ayarla(acik)
        self._ada_ustte.etkin(acik)
        if self.iface:
            self.iface.messageBar().pushInfo(
                "Yeni ada üstte", "Açık: yapıştırılan ya da çizilen ada altındaki adaları keser." if acik
                else "Kapalı: yeni ada mevcut adaları kesmez (çakışma Kontrol'de görünür).")

    def _on_ada_ustte_sonuc(self, sonuc):
        from .core.ada_ustte import sonuc_metni
        duzey, metin = sonuc_metni(sonuc)
        if not metin or not self.iface:
            return
        bar = self.iface.messageBar()
        (bar.pushWarning if duzey == "uyari" else bar.pushSuccess)("Yeni ada üstte", metin)

    def _on_kavsak_araligi(self):
        """Aralık eşikleri penceresi; "Kaydet ve denetle" eşikleri kaydeder ve kavşak denetimini hemen çalıştırır."""
        from .maptools.kavsak_cozumu_tool import kavsak_araligi_penceresi
        if kavsak_araligi_penceresi(self) is None:
            return None
        return self._on_kavsak_denetimi()

    def _on_kavsak_denetimi(self):
        from .core.arayuz import hata_goster
        from .core.eplan_denetim import kavsak_denetimi
        try:
            sonuc = kavsak_denetimi()
        except Exception as exc:  # beklenmeyen hata: kısa ileti, iz günlüğe
            hata_goster(self, "Kavşak denetimi", exc)
            return None
        if self.iface:
            n = len(sonuc["bulgular"])
            (self.iface.messageBar().pushWarning if n else self.iface.messageBar().pushSuccess)(
                "Kavşak denetimi", f"{n} bulgu: yakın kavşaklar ve otoyolda hemzemin kesişme." if n
                else "Kavşaklar eşiklere uyuyor; otoyolda hemzemin kesişme yok.")
        return self._denetim_penceresini_ac(sonuc, kavsak_denetimi, "Kavşak denetimi")

    def _kavsak_cozumu_baslat(self, kod: str):
        """Kavşak çözümü düğmesi: ölçü penceresi (kanalize, dönel), sonra düğüme tıklama aracı. Etkin
        düğmeye yeniden basmak aracı kapatır."""
        anahtar = f"kavsak:{kod}"
        dugme = self._plan_dugmeleri.get(anahtar)
        if not self.iface:
            if dugme is not None:
                dugme.setChecked(False)
            return
        from .core.kavsak_cozumu import DONEL, KANALIZE
        from .maptools.kavsak_cozumu_tool import KavsakCozumuAraci, damla_olculeri, donel_olculeri
        canvas = self.iface.mapCanvas()
        mevcut = getattr(self, "_plan_araci", None)
        if isinstance(mevcut, KavsakCozumuAraci) and canvas.mapTool() is mevcut and mevcut.tip == kod:
            canvas.unsetMapTool(mevcut)
            return
        olculer = None
        if kod in (KANALIZE, DONEL):
            olculer = damla_olculeri(self) if kod == KANALIZE else donel_olculeri(self)
            if olculer is None:
                if dugme is not None:
                    dugme.setChecked(False)
                return
        for k, d in self._plan_dugmeleri.items():
            d.setChecked(k == anahtar)
        self._plan_araci = KavsakCozumuAraci(self.iface, kod, olculer)
        self._plan_araci.mesaj.connect(self._sembol_mesaji)
        self._plan_araci.deactivated.connect(self._plan_araci_kapandi)
        self.iface.mapCanvas().setMapTool(self._plan_araci)

    def _statu_baslat(self, fonksiyon: str):
        """Seçili ada varsa statüyü onlardan kurar; yoksa sınır çizim aracını açar."""
        from .core import plan_araclari as pa
        from .maptools.plan_araclari_tool import PlanAraci
        try:
            secim = pa.secili_adalarin_birlesimi()
            if secim is not None:
                s = pa.statu_ekle(fonksiyon, secim)
                if self.iface:
                    self.iface.messageBar().pushSuccess(
                        "Statü", f"{fonksiyon}: seçili adalardan kuruldu ({sayi(s['alan_m2'] / 10000, 2)} ha).")
                return
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Statü", exc)
            return
        if not self.iface:
            return
        for d in self._plan_dugmeleri.values():
            d.setChecked(False)
        self._plan_araci = PlanAraci(self.iface, "statu", self._plan_olcusu, statu=fonksiyon)
        self._plan_araci.mesaj.connect(self._sembol_mesaji)
        self._plan_araci.deactivated.connect(self._plan_araci_kapandi)
        self.iface.mapCanvas().setMapTool(self._plan_araci)

    def _plan_olcu_goster(self, kod):
        from .maptools.plan_araclari_tool import ARACLAR
        etiket = ARACLAR[kod][3] if kod else None
        for w in (self.lbl_plan_olcu, self.spn_plan_olcu):
            w.setVisible(etiket is not None)
        if etiket is not None:
            self.lbl_plan_olcu.setText(f"{etiket}:")
            adet = etiket == "Parça sayısı"  # eşit bölme: birimsiz tam sayı
            self.spn_plan_olcu.setDecimals(0 if adet else 1)
            self.spn_plan_olcu.setSuffix("" if adet else " m")
            self.spn_plan_olcu.setRange(*((2.0, 50.0) if adet else (0.5, 2000.0)))
            onceki = getattr(self, "_plan_olculeri", {}).get(kod, ARACLAR[kod][4])
            self.spn_plan_olcu.setValue(onceki)

    def _on_plan_araci(self, *_):
        from .maptools.plan_araclari_tool import PlanAraci
        dugme = self.sender()
        kod = dugme.property("plan_araci") if dugme is not None else None
        if kod is None:
            return
        palet = dugme.property("palet") or None
        anahtar = f"palet:{palet}" if palet else kod
        if not self.iface:
            dugme.setChecked(False)
            return
        canvas = self.iface.mapCanvas()
        mevcut = getattr(self, "_plan_araci", None)
        # Açık araç kavşak çözümü de olabilir (aynı yuvayı paylaşırlar); onda kod ve palet yoktur.
        if (isinstance(mevcut, PlanAraci) and canvas.mapTool() is mevcut and mevcut.kod == kod
                and mevcut.palet == palet):
            canvas.unsetMapTool(mevcut)
            return
        for k, d in self._plan_dugmeleri.items():
            d.setChecked(k == anahtar)
        for d in getattr(self, "_hat_dugmeleri", {}).values():
            d.setChecked(False)
        self._plan_olcu_goster(kod)
        self._plan_araci = PlanAraci(self.iface, kod, self._plan_olcusu, palet, yogunluk=self._yogunluk_ayari)
        self._plan_araci.mesaj.connect(self._sembol_mesaji)
        self._plan_araci.deactivated.connect(self._plan_araci_kapandi)
        canvas.setMapTool(self._plan_araci)
        self._yogunluk_seridi_guncelle()

    def _paleti_doldur(self):
        """Hızlı fonksiyon paletinin düğmelerini etkin (varsayılan ya da özel) seçimden kurar."""
        from .core.plan_araclari import palet_coz
        from .maptools.plan_araclari_tool import aktif_palet_gruplari, palet_simgesi

        def _temizle(duzen):
            while duzen.count():
                oge = duzen.takeAt(0)
                if oge.widget() is not None:
                    oge.widget().deleteLater()
                elif oge.layout() is not None:
                    _temizle(oge.layout())

        for k in [k for k in self._plan_dugmeleri if k.startswith("palet:")]:
            self._plan_dugmeleri.pop(k, None)
        _temizle(self._palet_icerik)

        for grup, ogeler in aktif_palet_gruplari():
            lbl_grup = QLabel(grup)
            lbl_grup.setStyleSheet(text_css("subtle", "8pt", bold=True))
            self._palet_icerik.addWidget(lbl_grup)
            izgara_palet = QGridLayout()
            izgara_palet.setSpacing(0)
            for i, (kisa, fonksiyon) in enumerate(ogeler):
                d = QToolButton()
                d.setIcon(palet_simgesi(fonksiyon))
                d.setIconSize(QSize(18, 18))
                fonk_adi, kodlar = palet_coz(fonksiyon)
                d.setToolTip(f"<b>{grup}: {kisa}</b><br>{fonk_adi}"
                             + "".join(f"<br>{k} = {v}" for k, v in kodlar.items()))
                d.setCheckable(True)
                d.setAutoRaise(True)
                d.setCursor(_POINTING_HAND)
                d.setProperty("plan_araci", "boyaci")
                d.setProperty("palet", fonksiyon)
                d.clicked.connect(self._on_plan_araci)
                self._plan_dugmeleri[f"palet:{fonksiyon}"] = d
                izgara_palet.addWidget(d, i // 8, i % 8)
            satir_palet = QHBoxLayout()
            satir_palet.addLayout(izgara_palet)
            satir_palet.addStretch(1)
            self._palet_icerik.addLayout(satir_palet)

    def _on_palet_duzenle(self):
        from .maptools.plan_araclari_tool import PlanAraci, palet_ayari_kaydet, palet_duzenle_penceresi
        secilenler = palet_duzenle_penceresi(self)
        if secilenler is None:
            return
        palet_ayari_kaydet(secilenler)
        self._paleti_doldur()
        # Etkin palet fırçası varsa düğme durumunu eşitle (çıkarıldıysa aracı kapat).
        mevcut = getattr(self, "_plan_araci", None)
        if self.iface and isinstance(mevcut, PlanAraci) and mevcut.palet and self.iface.mapCanvas().mapTool() is mevcut:
            dugme = self._plan_dugmeleri.get(f"palet:{mevcut.palet}")
            if dugme is not None:
                dugme.setChecked(True)
            else:
                self.iface.mapCanvas().unsetMapTool(mevcut)

    def _plan_olcusu(self) -> float:
        arac = getattr(self, "_plan_araci", None)
        if arac is not None and hasattr(arac, "kod"):
            if not hasattr(self, "_plan_olculeri"):
                self._plan_olculeri = {}
            self._plan_olculeri[arac.kod] = self.spn_plan_olcu.value()
        return self.spn_plan_olcu.value()

    def _plan_araci_kapandi(self):
        arac = getattr(self, "_plan_araci", None)
        if arac is not None and self.iface and self.iface.mapCanvas().mapTool() is arac:
            return
        for d in self._plan_dugmeleri.values():
            d.setChecked(False)
        for d in getattr(self, "_hat_dugmeleri", {}).values():
            d.setChecked(False)
        self._plan_olcu_goster(None)
        self._yogunluk_seridi_guncelle()

    # -- Yoğunluk şeridi (hızlı fonksiyon paleti): kademe sınırlı yoğunluk, yalnız yoğunluk kipi, hedef nüfus ----
    def _yogunluk_seridi_kur(self, lay):
        """Palet kutusunun altındaki şerit: konut kademesi simgesi seçiliyken ya da Yalnız yoğunluk kipinde görünür.
        Hiçbir hesap canlı değildir: durum satırı son bilançodan, öneri Öner düğmesiyle üretilir."""
        self._yog_kod = None  # şeridin sınırlarını belirleyen konut kademesi kodu
        self._yog_oneri = None
        self._yog_konut = False  # etkin palet simgesi bir konut kademesi mi (YogunlukDeger yalnız konuta yazılır)
        self._yog_karma = False  # etkin palet simgesi karma (ticaret-konut ...) mı: kademe seçilir, KarmaKademe yazılır
        self.kutu_yogunluk = QFrame()
        self.kutu_yogunluk.setVisible(False)
        v = QVBoxLayout(self.kutu_yogunluk)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(3)
        from .maptools.plan_araclari_tool import yogunluk_simgesi
        renk = self.palette().color(self.foregroundRole()).name()  # simge rengi temaya uyar

        def simge_dugmesi(ad, ipucu, kod, checkable=False):
            d = QToolButton()
            d.setIcon(yogunluk_simgesi(kod, renk))
            d.setIconSize(QSize(16, 16))
            d.setAutoRaise(True)
            d.setCheckable(checkable)
            d.setCursor(_POINTING_HAND)
            d.setFixedSize(22, 22)
            d.setToolTip(ipucu)
            d.setAccessibleName(ad)
            return d

        # Satır 1: kademe, kaydırıcı, değer, [adaya yaz] [yalnız yoğunluk] [karma payı]
        satir = QHBoxLayout()
        satir.setSpacing(2)
        self.lbl_yog_kademe = QLabel("Yoğunluk")
        self.lbl_yog_kademe.setStyleSheet(text_css("subtle", "8pt"))
        self.lbl_yog_kademe.setToolTip("Yoğunluk (kişi/ha): seçili konut kademesi.")
        self.lbl_yog_kademe.setWordWrap(False)
        self.lbl_yog_kademe.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        from .core.plan_bilancosu import YOGUNLUK_KADEMELERI, kademe_adi, kademe_araligi
        self.cmb_yog_karma = QComboBox()  # karma kipinde etiketin yerini alır: KarmaKademe seçimi
        self.cmb_yog_karma.setFont(self.lbl_yog_kademe.font())
        # Karma kipinde şeridin kendi satırı (satır 0, tam genişlik); konut kipinde gizli, yer tutmaz
        self.cmb_yog_karma.setStyleSheet("QComboBox { font-size: 8pt; min-height: 18px; }")
        for kod in YOGUNLUK_KADEMELERI:
            aralik = kademe_araligi(kod).replace(" kişi/ha", "").replace("-", "–")
            self.cmb_yog_karma.addItem(f"{kademe_adi(kod)} {aralik}", kod)
            self.cmb_yog_karma.setItemData(self.cmb_yog_karma.count() - 1,
                                           f"{kademe_adi(kod)} kademe, {kademe_araligi(kod)}", Qt.ItemDataRole.ToolTipRole)
        self.cmb_yog_karma.setCurrentIndex(max(0, self.cmb_yog_karma.findData("Orta121-250HA")))
        self.cmb_yog_karma.setToolTip("Karma alanın yoğunluk kademesi (KarmaKademe): paletle boyanan karma adaya yazılır; "
                                      "kaydırıcı bu kademenin aralığındadır.")
        self.cmb_yog_karma.view().setMinimumWidth(self.cmb_yog_karma.view().sizeHintForColumn(0) + 24)
        self.cmb_yog_karma.setVisible(False)
        self.cmb_yog_karma.currentIndexChanged.connect(self._yog_karma_kademesi_degisti)
        self.sld_yog = QSlider(Qt.Orientation.Horizontal)
        self.sld_yog.setMinimumWidth(24)
        self.sld_yog.setToolTip("Seçili konut kademesinin Ek-1e aralığında yoğunluk (kişi/ha). Seyrek 1-50; çok yüksek "
                                "kademede alt sınırın iki katına dek, kutuya daha yüksek değer de yazılabilir.")
        self.spn_yog = QDoubleSpinBox()
        self.spn_yog.setDecimals(0)
        self.spn_yog.setRange(1, 5000)
        self.spn_yog.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spn_yog.setFixedWidth(40)
        self.spn_yog.setToolTip("Yoğunluk, kişi/ha. " + self.sld_yog.toolTip())
        satir.addWidget(self.lbl_yog_kademe)
        satir.addWidget(self.sld_yog, 1)
        satir.addWidget(self.spn_yog)
        self.sld_yog.valueChanged.connect(self._yog_slider_degisti)
        self.spn_yog.valueChanged.connect(self._yog_spin_degisti)
        self.chk_yog_yaz = simge_dugmesi(
            "Adaya YogunlukDeger de yaz",
            "Adaya YogunlukDeger de yaz: açıkken paletle tıklanan ya da boyanan adaya, fonksiyonla aynı geri alma "
            "adımında, buradaki yoğunluk YogunlukDeger olarak da yazılır. Kapalıyken yalnız fonksiyon verilir "
            "(kademe aralığı bilançoda kullanılır). Karma simgede kademe (KarmaKademe) ve konut payı her zaman "
            "yazılır.", "yaz", True)
        self.btn_yog_yalniz = simge_dugmesi(
            "Yalnız yoğunluk",
            "Yalnız yoğunluk: açıkken haritada konut ya da karma adaya tıklayınca yalnız YogunlukDeger (karma "
            "adada ayrıca konut payı) yazılır; fonksiyona dokunulmaz. Esc ya da yeniden basmak kapatır.",
            "yalniz", True)
        self.btn_yog_yalniz.clicked.connect(self._on_yogunluk_yalniz)
        self.spn_yog_pay = QSpinBox()
        self.spn_yog_pay.setRange(0, 100)
        self.spn_yog_pay.setValue(30)
        self.spn_yog_pay.setSpecialValueText("yazma")
        self.spn_yog_pay.setSuffix(" %")
        self.lbl_yog_pay = QLabel("Karma konut payı")
        self.lbl_yog_pay.setStyleSheet(text_css("subtle", "8pt"))
        self.btn_yog_pay = QToolButton()
        self.btn_yog_pay.setAutoRaise(True)
        self.btn_yog_pay.setCursor(_POINTING_HAND)
        self.btn_yog_pay.setFixedSize(32, 22)
        self.btn_yog_pay.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        yazi = self.btn_yog_pay.font()
        yazi.setPointSize(8)
        yazi.setBold(True)
        self.btn_yog_pay.setFont(yazi)
        self.btn_yog_pay.setToolTip(
            "Karma konut payı (%): Karma simgeyle boyanan ya da Yalnız yoğunluk kipinde tıklanan karma adaya yazılacak "
            "konut payı. Boş bırakılırsa %30 varsayılır (MPYY md. 21/10); 0 (yazma) konut payına dokunmaz. "
            "Değiştirmek için tıklayın.")
        self.mnu_yog_pay = QMenu(self.btn_yog_pay)
        pay_kutusu = QWidget()
        pay_lay = QHBoxLayout(pay_kutusu)
        pay_lay.setContentsMargins(8, 4, 8, 4)
        pay_lay.addWidget(self.lbl_yog_pay)
        pay_lay.addWidget(self.spn_yog_pay)
        pay_eylem = QWidgetAction(self.mnu_yog_pay)
        pay_eylem.setDefaultWidget(pay_kutusu)
        self.mnu_yog_pay.addAction(pay_eylem)
        self.btn_yog_pay.setMenu(self.mnu_yog_pay)
        self.spn_yog_pay.valueChanged.connect(self._yog_pay_etiketi)
        self._yog_pay_etiketi()
        for d in (self.chk_yog_yaz, self.btn_yog_yalniz, self.btn_yog_pay):
            satir.addWidget(d)
        v.addWidget(self.cmb_yog_karma)  # satır 0 (karma kipinde)
        v.addLayout(satir)

        # Satır 2: hedef nüfus, fark, [öner] [öneriyi uygula]
        satir = QHBoxLayout()
        satir.setSpacing(2)
        lbl_hedef = QLabel("Hedef")
        lbl_hedef.setStyleSheet(text_css("subtle", "8pt"))
        self.spn_yog_hedef = QSpinBox()
        self.spn_yog_hedef.setRange(0, self.NUFUS_UST_SINIRI)
        self.spn_yog_hedef.setSpecialValueText("Girilmedi")
        self.spn_yog_hedef.setSingleStep(1000)
        self.spn_yog_hedef.setGroupSeparatorShown(True)
        self.spn_yog_hedef.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.spn_yog_hedef.setToolTip("Hedef nüfus (kişi): plan için istenen nüfus. Varsayılan: projede saklanan ilçe "
                                      "projeksiyon nüfusu.")
        self.spn_yog_hedef.valueChanged.connect(self._yogunluk_durumu_guncelle)
        self.lbl_yog_durum = _KisaEtiket("")
        self.lbl_yog_durum.setStyleSheet(text_css("subtle", "8pt"))
        self.btn_yog_oner = simge_dugmesi(
            "Öner",
            "Öner: son bilançodaki konut ve karma (konut payı kadar) adalardan, YogunlukDeger'i boş olanlara hedef "
            "nüfusu tutturacak tek bir oranla kademeleri içinde yoğunluk önerir. Dolu YogunlukDeger sabit kalır. "
            "Hiçbir şey yazmaz.", "oner")
        self.btn_yog_oner.clicked.connect(self._on_yogunluk_oner)
        self.btn_yog_uygula = simge_dugmesi(
            "Öneriyi uygula",
            "Öneriyi uygula: önerilen yoğunlukları (tam sayıya yuvarlı) adaların YogunlukDeger alanına yazar; tek "
            "adımda geri alınır. Önce Öner'e basın.", "uygula")
        self.btn_yog_uygula.setEnabled(False)
        self.btn_yog_uygula.clicked.connect(self._on_yogunluk_uygula)
        satir.addWidget(lbl_hedef)
        satir.addWidget(self.spn_yog_hedef, 3)
        satir.addWidget(self.lbl_yog_durum, 2)
        satir.addWidget(self.btn_yog_oner)
        satir.addWidget(self.btn_yog_uygula)
        v.addLayout(satir)

        # Satır 3: öneri özeti (tek satır, tam metin ipucunda)
        self.lbl_yog_oneri = _KisaEtiket("", gizle_bos=True)
        self.lbl_yog_oneri.setStyleSheet(text_css("subtle", "8pt"))
        v.addWidget(self.lbl_yog_oneri)
        lay.addWidget(self.kutu_yogunluk)

    def _yog_pay_etiketi(self, *_):
        """Karma payı düğmesinin yazısı: %30; 0 (yazma) ise %-."""
        p = self.spn_yog_pay.value()
        self.btn_yog_pay.setText(f"%{p}" if p else "%-")

    def _yog_slider_degisti(self, x):
        self.spn_yog.blockSignals(True)
        self.spn_yog.setValue(x)
        self.spn_yog.blockSignals(False)

    def _yog_spin_degisti(self, x):
        self.sld_yog.blockSignals(True)
        self.sld_yog.setValue(int(x))  # kademe aralığının dışındaysa kaydırıcı ucunda durur
        self.sld_yog.blockSignals(False)

    def _yogunluk_ayari(self) -> dict:
        """Palet ve Yalnız yoğunluk araçlarının okuduğu şerit ayarı."""
        return {"yaz": self.chk_yog_yaz.isChecked() and (self._yog_konut or self._yog_karma),
                "deger": self.spn_yog.value(),
                "karma_pay": float(self.spn_yog_pay.value()) if self.spn_yog_pay.value() > 0 else None,
                "karma": self._yog_karma, "kademe": self.cmb_yog_karma.currentData()}

    def _yog_kademe_kur(self, kod):
        """Kaydırıcıyı ve kutuyu ``kod`` kademesinin aralığına kurar (değer orta noktaya gelir)."""
        from .core.plan_bilancosu import kademe_slider_araligi
        self._yog_kod = kod
        en_az, en_cok = kademe_slider_araligi(kod)
        self.sld_yog.blockSignals(True)
        self.sld_yog.setRange(int(en_az), int(en_cok))
        self.sld_yog.blockSignals(False)
        self.spn_yog.setValue(round((en_az + en_cok) / 2))  # orta nokta

    def _yog_karma_kademesi_degisti(self, *_):
        if self._yog_karma:
            self._yog_kademe_kur(self.cmb_yog_karma.currentData())

    def _yogunluk_seridi_guncelle(self):
        """Etkin araca göre şeridi gösterir/gizler ve kademe sınırlarını kurar."""
        from .core.kullanim_sinifi import karma_mi, konut_kademesi
        from .core.plan_araclari import palet_coz
        from .core.plan_bilancosu import kademe_adi, kademe_araligi
        from .maptools.plan_araclari_tool import PlanAraci
        arac = getattr(self, "_plan_araci", None)
        etkin = (arac is not None and isinstance(arac, PlanAraci) and self.iface
                 and self.iface.mapCanvas().mapTool() is arac)
        kod = None
        karma = False
        if etkin and arac.palet:
            fonk = palet_coz(arac.palet)[0]
            kk = konut_kademesi(fonk)
            kod = kk.kod if kk is not None and not kk.duzeysiz else None
            karma = kod is None and karma_mi(fonk)
        yalniz = bool(etkin and arac.kod == "yogunluk")
        self._yog_konut = kod is not None
        self._yog_karma = karma
        self.btn_yog_yalniz.blockSignals(True)
        self.btn_yog_yalniz.setChecked(yalniz)
        self.btn_yog_yalniz.blockSignals(False)
        self.cmb_yog_karma.setVisible(karma)
        self.lbl_yog_kademe.setVisible(not karma)
        if karma:
            kod_k = self.cmb_yog_karma.currentData()
            if kod_k != self._yog_kod:
                self._yog_kademe_kur(kod_k)
        elif kod is not None:
            if kod != self._yog_kod:
                self._yog_kademe_kur(kod)
            aralik = kademe_araligi(kod).replace(" kişi/ha", "").replace("-", "–")
            self.lbl_yog_kademe.setText(f"{kademe_adi(kod)} {aralik}")
            self.lbl_yog_kademe.setToolTip(f"Yoğunluk (kişi/ha): {kademe_adi(kod)} kademe, {kademe_araligi(kod)}.")
        gorunur = kod is not None or karma or yalniz
        if gorunur and not self.spn_yog_hedef.value():
            from .core.ek2_kiyas import ilce_projeksiyon_nufusu
            self.spn_yog_hedef.setValue(int(ilce_projeksiyon_nufusu() or 0))
        self.kutu_yogunluk.setVisible(gorunur)
        if gorunur:
            self._yogunluk_durumu_guncelle()

    def _on_yogunluk_yalniz(self, acik):
        """Yalnız yoğunluk kipini açar ya da kapatır (palet seçimi kapanır; şerit kalır)."""
        from .maptools.plan_araclari_tool import PlanAraci
        if not self.iface:
            self.btn_yog_yalniz.setChecked(False)
            return
        canvas = self.iface.mapCanvas()
        mevcut = getattr(self, "_plan_araci", None)
        if not acik:
            if isinstance(mevcut, PlanAraci) and canvas.mapTool() is mevcut and mevcut.kod == "yogunluk":
                canvas.unsetMapTool(mevcut)
            return
        for d in self._plan_dugmeleri.values():
            d.setChecked(False)
        for d in getattr(self, "_hat_dugmeleri", {}).values():
            d.setChecked(False)
        self._plan_olcu_goster("yogunluk")
        self._plan_araci = PlanAraci(self.iface, "yogunluk", self._plan_olcusu, None, yogunluk=self._yogunluk_ayari)
        self._plan_araci.mesaj.connect(self._sembol_mesaji)
        self._plan_araci.deactivated.connect(self._plan_araci_kapandi)
        canvas.setMapTool(self._plan_araci)
        self.kutu_yogunluk.setVisible(True)  # setMapTool önceki araç kapanırken şeridi gizlemiş olabilir
        self._yogunluk_seridi_guncelle()

    def _yogunluk_durumu_guncelle(self, *_):
        """Plan nüfusu ile hedefin farkı: yalnız son bilançodan okunur (yeni hesap yok)."""
        b = getattr(self, "_son_bilanco", None)
        hedef = self.spn_yog_hedef.value()
        if b is None or not b.konut:
            self.lbl_yog_durum.setText("–")
            self.lbl_yog_durum.setOzelIpucu("Plan nüfusu için önce Plan bilançosunda Hesapla'ya basın.")
            self.lbl_yog_durum.setStyleSheet(text_css("subtle", "8pt"))
            return

        def fark(nufus):
            if not hedef:
                return ""
            d = nufus - hedef
            return f", hedefe {'+' if d >= 0 else '-'}{self._sayi(abs(d))} kişi (%{sayi(abs(d) / hedef * 100, 1)})"
        tam = f"Plan nüfusu: üst {self._sayi(b.ust_nufus)}{fark(b.ust_nufus)}; alt {self._sayi(b.alt_nufus)}{fark(b.alt_nufus)}."
        if not hedef:
            self.lbl_yog_durum.setText(self._sayi(b.ust_nufus))
            self.lbl_yog_durum.setStyleSheet(text_css("subtle", "8pt"))
        else:
            d = b.ust_nufus - hedef
            self.lbl_yog_durum.setText(f"{'+' if d >= 0 else '-'}{self._sayi(abs(d))} · %{sayi(abs(d) / hedef * 100, 1)}")
            # hedef planın alt-üst nüfus aralığındaysa iyi, dışındaysa kötü
            rol = "ok" if b.alt_nufus <= hedef <= b.ust_nufus else "bad"
            self.lbl_yog_durum.setStyleSheet(text_css(rol, "8pt", bold=True))
        self.lbl_yog_durum.setOzelIpucu(tam + " Yeşil: hedef alt-üst aralığında; kırmızı: dışında.")

    def _on_yogunluk_oner(self, *_):
        from .core.plan_bilancosu import hedef_yogunluk_onerisi, oneri_metni
        b = getattr(self, "_son_bilanco", None)
        hedef = self.spn_yog_hedef.value()
        self._yog_oneri = None
        self.btn_yog_uygula.setEnabled(False)
        if b is None or not b.konut:
            self.lbl_yog_oneri.setText("Önce Plan bilançosunda Hesapla'ya basın: öneri son bilançodaki konut adalarından "
                                       "hesaplanır.")
            return
        if not hedef:
            self.lbl_yog_oneri.setText("Hedef nüfusu girin.")
            return
        sonuc = hedef_yogunluk_onerisi(b.konut, hedef)
        self.lbl_yog_oneri.setText(oneri_metni(sonuc))
        if sonuc["yogunluk"]:
            self._yog_oneri = sonuc
            self.btn_yog_uygula.setEnabled(True)
            self.btn_yog_uygula.setToolTip(
                f"{len(sonuc['yogunluk'])} adanın YogunlukDeger alanına yazar (yuvarlı toplam "
                f"{self._sayi(sonuc['yuvarlanmis_nufus'])} kişi); tek adımda geri alınır.")

    def _on_yogunluk_uygula(self, *_):
        from .core.yogunluk_araclari import oneriyi_uygula
        sonuc = getattr(self, "_yog_oneri", None)
        if not sonuc or not sonuc["yogunluk"]:
            return
        try:
            n = oneriyi_uygula(sonuc["yogunluk"])
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Yoğunluk önerisi", exc)
            return
        self._yog_oneri = None
        self.btn_yog_uygula.setEnabled(False)
        self.lbl_yog_oneri.setText("")
        if self.iface:
            self.iface.messageBar().pushSuccess("Yoğunluk önerisi", f"{n} adanın YogunlukDeger alanı yazıldı (Ctrl+Z geri alır).")
        self._on_bilanco()

    def _on_karma_ata(self, *_):
        from qgis.PyQt.QtWidgets import QApplication

        from .core.yogunluk_araclari import ata_metni, karma_kademesi_ata
        uzerine = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        try:
            sonuc = karma_kademesi_ata(uzerine_yaz=uzerine)
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Karma adalar", exc)
            return
        if self.iface:
            mesaj = ata_metni(sonuc)
            if sonuc["komsusuz"] or not sonuc["karma"]:
                self.iface.messageBar().pushWarning("Karma adalar", mesaj)
            else:
                self.iface.messageBar().pushSuccess("Karma adalar", mesaj)
        if sonuc["atanan"]:
            self._on_bilanco()  # nüfus değişti: özet bir kez yenilenir

    def _bil_bolge_istisnalari(self, *_):
        """Planlama birimi kutusunda yalnız birim benzeri katmanlar kalır (planlama birimleri katmanı, BirimNo ya da
        Adi + Turu alanlı, adında birim / mahalle / bölge geçen poligonlar). Planın kendi katmanları (ada, çizgi,
        nokta: her nesnesi ayrı birim olur, pay dağıtılamaz) ve plan blokları gibi başka poligonlar (mevcut durum,
        çalışma alanı sınırı ...) çıkarılır."""
        from .core import plan_araclari as pa
        from .core.nip_birlesik import birlesik_katman
        from .core.planlama_birimi import birim_adayi_mi
        if silindi_mi(self):
            return
        proje = QgsProject.instance()
        katmanlar = {}
        for k in list(pa.ada_katmanlari(proje)) + [birlesik_katman(s, proje) for s in ("alan", "cizgi", "nokta")]:
            if k is not None:
                katmanlar[k.id()] = k
        for k in proje.mapLayers().values():
            if isinstance(k, QgsVectorLayer) and k.id() not in katmanlar and not birim_adayi_mi(k):
                katmanlar[k.id()] = k
        self.cmb_bil_bolge.setExceptedLayerList(list(katmanlar.values()))
        if self.cmb_bil_bolge.currentLayer() is not None and self.cmb_bil_bolge.currentLayer().id() in katmanlar:
            self.cmb_bil_bolge.setLayer(None)

    def _bilanco(self):
        from .core.plan_bilancosu import plan_bilancosu
        return plan_bilancosu(bolge_katmani=self.cmb_bil_bolge.currentLayer(),
                              donati_dahil=self.chk_bil_donati.isChecked(), yol_dahil=self.chk_bil_yol.isChecked())

    @staticmethod
    def _sayi(v) -> str:
        return f"{v:,.0f}".replace(",", ".")

    def _on_bilanco(self, *_):
        from .core.plan_bilancosu import ek2_ozeti
        try:
            b = self._bilanco()
        except Exception as exc:  # öğrenciye açık mesaj; iz günlüğe
            hata_kaydet("Plan bilançosu")
            self.lbl_bilanco.setText(f"Hesaplanamadı: {exc}")
            self._bilanco_eski = False  # yeni bir kayda kadar yeniden denenmez
            return None
        self._son_bilanco = b
        self._bilanco_eski = False
        self._bilancoyu_izle()
        acik = [f"{ad.split(' (')[0]} {self._sayi(fark)} m²" for ad, _a, _i, fark in ek2_ozeti(b) if fark < 0]
        metin = (f"Konut alanı {sayi(b.konut_m2 / 10000, 2)} ha, brüt yapı alanı {sayi(b.brut_m2 / 10000, 2)} ha "
                 f"(donatı {sayi(b.donati_m2 / 10000, 2)}, iç yol {sayi(b.ic_yol_m2 / 10000, 2)} ha)." + YENI_SATIR
                 + f"Nüfus {self._sayi(b.alt_nufus)} – {self._sayi(b.ust_nufus)} kişi "
                 f"(yalnız konut alanı: {self._sayi(b.alt_nufus_konut)} – {self._sayi(b.ust_nufus_konut)}).")
        if acik:
            metin += YENI_SATIR + "Ek-2 açığı (üst nüfus): " + "; ".join(acik) + "."
        elif b.konut:
            metin += YENI_SATIR + "Ek-2: bütün kategoriler üst nüfusa yetiyor."
        if b.konut:
            from .core.plan_bilancosu import otopark_ayarlari, otopark_metni, otopark_ozeti
            metin += YENI_SATIR + otopark_metni(otopark_ozeti(b, ayar=otopark_ayarlari()))
        if b.uyarilar:
            metin += YENI_SATIR + "⚠ " + " | ".join(b.uyarilar)
        self.lbl_bilanco.setText(metin)
        if hasattr(self, "lbl_yog_durum"):  # önceki öneri yeni bilançonun ada anahtarlarına uymayabilir
            self._yog_oneri = None
            self.btn_yog_uygula.setEnabled(False)
            self.lbl_yog_oneri.setText("")
            self._yogunluk_durumu_guncelle()
        return b

    # Son kayıttan sonra bekleme: çizim sürerken (kayıtlar art arda) bilanço hesaplanmaz.
    BILANCO_GECIKMESI_MS = 3000

    def _bilancoyu_izle(self):
        """Hesapla'dan sonra plan katmanları kaydedildikçe özet kendiliğinden yenilenir: son kayıttan 3 sn
        sonra ve yalnız Plan Çiz sayfası görünürken. Sayfa (ya da panel) gizliyken özet eskimiş sayılır,
        sayfa açılınca hesaplanır. Değişmeyen adaların alanı önbellekten gelir (plan_bilancosu)."""
        from .core import plan_araclari as pa
        from .maptools.mpyy_road_tool import MpyyYolCizimAraci
        if not hasattr(self, "_bilanco_zamanlayici"):
            self._bilanco_zamanlayici = QTimer(self)
            self._bilanco_zamanlayici.setSingleShot(True)
            self._bilanco_zamanlayici.setInterval(self.BILANCO_GECIKMESI_MS)
            self._bilanco_zamanlayici.timeout.connect(self._bilanco_zamani)
            self._bilanco_izlenen = set()
        katmanlar = list(pa.ada_katmanlari())
        yollar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        if not eksik:
            katmanlar += [getattr(yollar[k], "layer", yollar[k]) for k in ("Yolorta", "DigerYolNesneleri")]
        for katman in katmanlar:
            if katman is None or katman.id() in self._bilanco_izlenen:
                continue
            self._bilanco_izlenen.add(katman.id())
            katman.afterCommitChanges.connect(self._bilanco_degisti)

    def _bilanco_gorunur(self) -> bool:
        """Plan bilançosunun özeti ekranda mı: panel açık ve Plan Çiz sayfası seçili."""
        return self.isVisible() and self.main_stack.currentWidget() is getattr(self, "_plan_sayfasi", None)

    def _bilanco_degisti(self, *_):
        """Plan katmanı kaydedildi: özet eskidi. Sayfa görünürse sayaç her kayıtta baştan kurulur."""
        self._bilanco_eski = True
        self._bilanco_son_kayit = time.monotonic()
        if getattr(self, "_ultra_mod", None) is not None and self._ultra_mod.etkin:
            return
        if self._bilanco_gorunur():
            self._bilanco_zamanlayici.start(self.BILANCO_GECIKMESI_MS)

    def _bilanco_zamani(self):
        if getattr(self, "_ultra_mod", None) is not None and self._ultra_mod.etkin:
            return
        if getattr(self, "_bilanco_eski", False) and self._bilanco_gorunur():
            self._on_bilanco()

    def _bilanco_sayfa_degisti(self, *_):
        """Sayfa ya da panel görünür oldu: eskimiş özet hesaplanır; son kayıttan 3 sn geçmediyse kalanı beklenir."""
        if getattr(self, "_ultra_mod", None) is not None and self._ultra_mod.etkin:
            return
        if not getattr(self, "_bilanco_eski", False) or not self._bilanco_gorunur():
            return
        gecen = (time.monotonic() - getattr(self, "_bilanco_son_kayit", 0.0)) * 1000.0
        self._bilanco_zamanlayici.start(max(0, int(self.BILANCO_GECIKMESI_MS - gecen)))

    def _on_acik_uclu(self, *_):
        """Açık uçlu kademelerde (seyrek, çok yüksek) YogunlukDeger'i boş adalara grup başına bir değer yazar."""
        from .core.yogunluk_araclari import acik_uclu_bos_adalar, acik_uclu_yaz
        from .maptools.yogunluk_penceresi import acik_uclu_penceresi
        try:
            adalar = acik_uclu_bos_adalar()
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Açık uçlu kademeler", exc)
            return None
        if not adalar:
            if self.iface:
                self.iface.messageBar().pushSuccess(
                    "Açık uçlu kademeler", "Seyrek ve çok yüksek kademeli bütün adalarda YogunlukDeger girilmiş.")
            return None
        degerler = acik_uclu_penceresi(adalar, self)
        if not degerler:
            return None
        try:
            n = acik_uclu_yaz(adalar, degerler)
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Açık uçlu kademeler", exc)
            return None
        if self.iface:
            self.iface.messageBar().pushSuccess("Açık uçlu kademeler",
                                                f"{n} adanın YogunlukDeger alanı yazıldı (Ctrl+Z geri alır).")
        return n

    def _on_otopark_varsayim(self, *_):
        """Genel otopark varsayımları penceresi; kaydedilince bilanço yenilenir. Dönüş: kaydedilen değerler ya da
        None (vazgeçildi). Testte (iface yok) pencere açılmaz, yalnız oluşturulup döndürülür."""
        from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout

        from .core.plan_bilancosu import (OTOPARK_ETIKETLERI, OTOPARK_KAYNAK, OTOPARK_VARSAYILANLARI,
                                          otopark_ayarlari, otopark_ayarlarini_kaydet)
        pencere = QDialog(self)
        pencere.setWindowTitle("Genel otopark varsayımları")
        form = QFormLayout(pencere)
        bilgi = QLabel(OTOPARK_KAYNAK)
        bilgi.setWordWrap(True)
        form.addRow(bilgi)
        kutular = {}
        mevcut = otopark_ayarlari()
        ust = {"arac_sahipligi": 1000.0, "genel_pay": 100.0, "birim_alan": 60.0, "merkez_arac_ha": 500.0}
        for ad, (etiket, birim) in OTOPARK_ETIKETLERI.items():
            kutu = QDoubleSpinBox()
            kutu.setRange(0.0, ust[ad])
            kutu.setDecimals(1)
            kutu.setSuffix(f" {birim}")
            kutu.setValue(mevcut[ad])
            kutu.setToolTip(f"{etiket}; varsayılan {OTOPARK_VARSAYILANLARI[ad]:g} {birim}.")
            form.addRow(etiket, kutu)
            kutular[ad] = kutu
        dugmeler = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                                    | QDialogButtonBox.StandardButton.RestoreDefaults)
        dugmeler.accepted.connect(pencere.accept)
        dugmeler.rejected.connect(pencere.reject)
        dugmeler.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(
            lambda: [kutular[a].setValue(v) for a, v in OTOPARK_VARSAYILANLARI.items()])
        form.addRow(dugmeler)
        self._otopark_penceresi = pencere
        if not self.iface:
            return None
        if pencere.exec() != QDialog.DialogCode.Accepted:
            return None
        kayit = otopark_ayarlarini_kaydet({a: k.value() for a, k in kutular.items()})
        if getattr(self, "_son_bilanco", None) is not None:
            self._on_bilanco()
        return kayit

    def _on_bilanco_rapor(self, *_):
        from .core.plan_bilancosu import ek2_ozeti, otopark_ayarlari, otopark_ozeti, rapor_yaz
        b = self._on_bilanco()
        if b is None:
            return
        yol, _f = QFileDialog.getSaveFileName(self, "Plan raporu tabloları", "plan_raporu.xlsx", "Excel (*.xlsx)")
        if not yol:
            return
        try:
            yazilan = rapor_yaz(yol, b, ek2_ozeti(b), otopark_ozeti(b, ayar=otopark_ayarlari()))
        except Exception as exc:
            uyari_goster(self, "Plan raporu", exc)
            return
        if self.iface:
            self.iface.messageBar().pushSuccess("Plan raporu", f"Yazıldı: {yazilan}")

    # -- Plan teslim raporu: tek HTML ve aynı içerik Excel (core/teslim_raporu.py) ----------------------
    def _teslim_irdelemeleri(self):
        """Rapora girecek irdeleme sonuçları: oturumda hepsi varsa onlar, yoksa eksikler tümüyle çalıştırılır
        (İrdeleme sayfasındaki gibi, katmanlar İrdeleme grubuna). Dönüş: (sonuçlar ya da None, neden)."""
        ird = self._irdeleme_modulu()
        if ird is None:
            return None, "irdeleme motoru bu kurulumda yok."
        hazir, neden = ird.plan_hazir_mi(QgsProject.instance())
        if not hazir:
            return None, str(neden)
        eldeki = getattr(self, "_irdeleme_sonuclari", {})
        if any(k not in eldeki for k, _b, _a, _g in ird.IRDELEMELER):
            sonuclar = self._irdeleme_kos(
                "İrdeleme (tümü)", lambda fb: ird.tumunu_calistir(QgsProject.instance(), self._irdeleme_ayarlari(), fb))
            if sonuclar:
                self._irdeleme_sonuclari_kaydet(list(sonuclar))
                eldeki = self._irdeleme_sonuclari
        sirali = [eldeki[k] for k, _b, _a, _g in ird.IRDELEMELER if k in eldeki]
        return (sirali or None), ("" if sirali else "irdelemeler çalıştırılamadı ya da iptal edildi.")

    def _on_teslim_raporu(self, *_):
        """Plan teslim raporu: HTML (tek dosya, yazdırılabilir) ve aynı adla Excel; HTML tarayıcıda açılır."""
        from .core import plan_araclari as pa
        from .core import teslim_raporu as tr
        baslik = "Plan teslim raporu"
        if not pa.ada_katmanlari(QgsProject.instance()):
            QMessageBox.warning(self, baslik, "Projede MPYY ada katmanı yok: birleşik ya da resmî NİP veritabanını "
                                              "yükleyin.")
            return None
        yol, _f = QFileDialog.getSaveFileName(self, baslik, "plan_teslim_raporu.html", "HTML (*.html)")
        if not yol:
            return None
        sonuclar, neden = self._teslim_irdelemeleri()
        senaryolar = getattr(self, "_ek2_senaryolar", None) or None
        try:
            rapor = tr.topla(
                QgsProject.instance(), bolge_katmani=self.cmb_bil_bolge.currentLayer(),
                donati_dahil=self.chk_bil_donati.isChecked(), yol_dahil=self.chk_bil_yol.isChecked(),
                nip_ozeti=self._last_nip_summary, ek2_senaryolar=senaryolar,
                ek2_eslesmeler=self._ek2_etkin_eslesmeler() if senaryolar else None,
                irdeleme_sonuclari=sonuclar, irdeleme_nedeni=neden, irdeleme_ayarlari=self._irdeleme_ayarlari(),
                projeksiyon=self._last_projection,
                hedef_nufus=self.spn_proj_nufus.value() if self._last_nip_summary else None)
            html_yolu, excel_yolu = tr.yaz(yol, rapor, _get_plugin_version())
        except OSError as exc:  # ör. dosya Excel'de açık
            QMessageBox.warning(self, baslik, f"Dosya yazılamadı: {exc}")
            return None
        except Exception as exc:  # öğrenciye açık mesaj; programlama hatası "beklenmeyen hata" olur
            uyari_goster(self, baslik, exc)
            return None
        if self.iface:
            self.iface.messageBar().pushSuccess(baslik, f"Yazıldı: {html_yolu} ve {os.path.basename(excel_yolu)}")
        QDesktopServices.openUrl(QUrl.fromLocalFile(html_yolu))
        return html_yolu, excel_yolu

    # -- Donatı erişimi, planlama birimleri, plan sürümleri ----------------------------------------------
    def _on_erisim(self, *_):
        from .maptools.erisim_penceresi import ErisimPenceresi
        pencere = getattr(self, "_erisim_penceresi", None)
        if pencere is None:
            pencere = ErisimPenceresi(self.iface, self.iface.mainWindow() if self.iface else self, bilanco=self._bilanco)
            self._erisim_penceresi = pencere
        pencere.show()
        pencere.raise_()
        return pencere

    def _on_birim_katmani(self, *_):
        from .core import planlama_birimi as pb
        try:
            katman = pb.birim_katmani(QgsProject.instance(), olustur=True)
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Planlama birimleri", exc)
            return None
        if katman is not None:
            self.cmb_bil_bolge.setLayer(katman)
        return katman

    def _on_birim_secili(self, *_, adi=None, turu=None):
        from qgis.PyQt.QtWidgets import QInputDialog

        from .core import plan_araclari as pa
        from .core import planlama_birimi as pb
        from .maptools.mpyy_road_tool import _secili_adalar
        proje = QgsProject.instance()
        try:
            geometri = pb.secili_adalardan_birim(pa.ada_katmanlari(proje), _secili_adalar(proje))
        except Exception as exc:  # seçim yok ya da geometri kurulamadı
            uyari_goster(self, "Planlama birimi", exc)
            return None
        if adi is None:
            adi, tamam = QInputDialog.getText(self, "Planlama birimi", "Birimin adı:")
            if not tamam:
                return None
        if turu is None:
            turu, tamam = QInputDialog.getItem(self, "Planlama birimi", "Türü:", list(pb.TURLER), 0, False)
            if not tamam:
                return None
        katman = self._on_birim_katmani()
        if katman is None:
            return None
        try:
            fid = pb.birim_ekle(katman, geometri, adi=adi.strip() or None, turu=turu)
            pb.birimleri_numarala(katman)
        except Exception as exc:
            uyari_goster(self, "Planlama birimi", exc)
            return None
        if self.iface:
            self.iface.messageBar().pushSuccess("Planlama birimi", f"Birim eklendi: {adi or turu}")
        return fid

    def _on_birim_numarala(self, *_):
        from qgis.PyQt.QtWidgets import QApplication

        from .core import planlama_birimi as pb
        katman = pb.birim_katmani(QgsProject.instance(), olustur=False)
        if katman is None:
            QMessageBox.information(self, "Planlama birimleri", "Önce birim katmanını açın ya da birim ekleyin.")
            return 0
        hepsi = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        n = pb.birimleri_numarala(katman, hepsini=hepsi)
        if self.iface:
            self.iface.messageBar().pushInfo("Planlama birimleri", f"{n} birim numaralandı.")
        return n

    def _on_birim_bilanco(self, *_):
        from .core import planlama_birimi as pb
        katman = self.cmb_bil_bolge.currentLayer() or pb.birim_katmani(QgsProject.instance(), olustur=False)
        if katman is None:
            QMessageBox.information(self, "Birim bilançosu", "Önce planlama birimi katmanını açıp birim ekleyin.")
            return
        try:
            satirlar = pb.birim_bilancosu(birim_katmani=katman)
        except Exception as exc:
            uyari_goster(self, "Birim bilançosu", exc)
            return
        yol, _f = QFileDialog.getSaveFileName(self, "Birim bilançosu", "birim_bilancosu.xlsx", "Excel (*.xlsx)")
        if not yol:
            return
        try:
            yazilan = pb.excel_yaz(yol, satirlar)
        except Exception as exc:
            uyari_goster(self, "Birim bilançosu", exc)
            return
        if self.iface:
            self.iface.messageBar().pushSuccess("Birim bilançosu", f"Yazıldı: {yazilan}")

    def _on_surum_kaydet(self, *_):
        from .core import plan_surumu as ps
        try:
            with self._tam_stille():
                yol = ps.surum_kaydet(QgsProject.instance())
        except Exception as exc:  # plan yok ya da gpkg'de değil
            uyari_goster(self, "Sürüm kaydet", exc)
            return None
        if self.iface:
            self.iface.messageBar().pushSuccess("Plan sürümü", f"Kaydedildi: {os.path.basename(yol)}")
        return yol

    def _on_surum_karsilastir(self, *_, surum=None):
        from qgis.PyQt.QtWidgets import QInputDialog

        from .core import plan_farki
        from .core import plan_surumu as ps
        proje = QgsProject.instance()
        if surum is None:
            gpkg = ps.plan_gpkg(proje)
            liste = ps.surumler(gpkg) if gpkg else []
            if not liste:
                QMessageBox.information(self, "Sürümle karşılaştır", "Bu planın kayıtlı sürümü yok: önce 'Sürüm kaydet'.")
                return None
            adlar = [f"{t:%d.%m.%Y %H:%M} · {os.path.basename(y)}" for y, t in liste]
            secilen, tamam = QInputDialog.getItem(self, "Sürümle karşılaştır", "Sürüm (meri):", adlar, 0, False)
            if not tamam:
                return None
            surum = liste[adlar.index(secilen)][0]
        try:
            sonuc = ps.surumle_karsilastir(surum, proje)
        except Exception as exc:
            uyari_goster(self, "Sürümle karşılaştır", exc)
            return None
        ad = os.path.splitext(os.path.basename(surum))[0]
        for katman in (plan_farki.fark_katmani(sonuc["fark"], sonuc["krs"], f"Kullanım değişiklikleri ({ad} → şimdi)"),
                       ps.ada_katmani(sonuc)):
            if katman is not None:
                proje.addMapLayer(katman)
        oz = sonuc["ozet"]
        metin = (f"Eklenen ada {sayi(oz['eklenen'])}, kalkan ada {sayi(oz['kalkan'])}, kullanımı değişen "
                 f"{sayi(oz['kullanimi_degisen'])}, numarası değişen {sayi(oz['numarasi_degisen'])}; değişen alan "
                 f"{sayi(oz['degisen_m2'] / 10000, 2)} ha.")
        if self.iface:  # testte (iface yok) soru sorulmaz
            cevap = QMessageBox.question(self, "Sürümle karşılaştır", metin + "\n\nSonuç Excel'e yazılsın mı?")
            if cevap == QMessageBox.StandardButton.Yes:
                yol, _f = QFileDialog.getSaveFileName(self, "Sürüm farkı", f"{ad}_fark.xlsx", "Excel (*.xlsx)")
                if yol:
                    try:
                        ps.excel_yaz(yol, sonuc)
                    except Exception as exc:
                        uyari_goster(self, "Sürüm farkı", exc)
        return sonuc

    def _on_plan_denetle(self, *_):
        from .core.nip_checks import kontrol_etkin
        from .core.plan_denetimi import plan_denetimi

        def denetle():
            with kontrol_etkin():
                return {"bulgular": plan_denetimi()}
        try:
            sonuc = denetle()
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Plan denetimi", exc)
            return None
        return self._denetim_penceresini_ac(sonuc, denetle, "Plan denetimi")

    def _denetim_penceresini_ac(self, sonuc, yeniden, baslik):
        from .maptools.denetim_penceresi import DenetimPenceresi
        pencere = getattr(self, "_denetim_penceresi", None)
        if pencere is not None and pencere.windowTitle() == baslik:
            pencere.yeniden = yeniden
            pencere.sonucu_ayarla(sonuc)
        else:
            if pencere is not None:
                pencere.close()
                pencere.deleteLater()
            pencere = DenetimPenceresi(sonuc, self.iface or self, parent=self.iface.mainWindow() if self.iface else self,
                                       yeniden=yeniden, baslik=baslik)
            self._denetim_penceresi = pencere
        pencere.show()
        pencere.raise_()
        return pencere

    def temizle(self) -> None:
        """Eklenti kaldırılırken: canlı izleyici kapanır, proje ve tuval sinyalleri çözülür, Plan Çiz araçları
        ve pencereleri bırakılır. Silinmiş nesneye bağlı sinyal ya da yol motorunda ölü kanca kalmaz."""
        izleyici = getattr(self, "_yol_izleyici", None)
        if izleyici is not None:
            with contextlib.suppress(RuntimeError):
                izleyici.etkin(False)
        ustte = getattr(self, "_ada_ustte", None)
        if ustte is not None:
            with contextlib.suppress(RuntimeError):
                ustte.etkin(False)
        ultra = getattr(self, "_ultra_mod", None)
        if ultra is not None:
            with hatayi_kaydet_ve_gec("Panel kapatılırken ultra hızlı kip çözülemedi"):
                ultra.coz()
        hizli = getattr(self, "_hizli_cizim", None)
        if hizli is not None:  # sade görünüm eklentiyle gider: katmanlar tam stile döner, kancalar çözülür
            with hatayi_kaydet_ve_gec("Panel kapatılırken hızlı çizim kapatılamadı"):  # kaldırma yarıda kalmasın
                hizli.kapat()
            with contextlib.suppress(RuntimeError):
                hizli.coz()
        vurgu = getattr(self, "_secim_vurgusu", None)
        if vurgu is not None:
            with contextlib.suppress(RuntimeError):
                vurgu.coz()
        with contextlib.suppress(TypeError, RuntimeError):
            QgsProject.instance().layersAdded.disconnect(self._ag_durumu_zamanla)
        for sinyal in (QgsProject.instance().readProject, QgsProject.instance().cleared):
            with contextlib.suppress(TypeError, RuntimeError):
                sinyal.disconnect(self._ilce_proje_degisti)
        for sinyal in (QgsProject.instance().readProject, QgsProject.instance().cleared,
                       QgsProject.instance().layersAdded):
            with contextlib.suppress(TypeError, RuntimeError):
                sinyal.disconnect(self._plan_olcegi_proje_degisti)
        if self.iface:
            canvas = self.iface.mapCanvas()
            with contextlib.suppress(TypeError, RuntimeError):
                canvas.mapToolSet.disconnect(self._on_mpyy_tool_changed)
            for ad in ("_mpyy_road_tool", "_mpyy_tasi_tool", "_plan_araci", "_sembol_araci"):
                arac = getattr(self, ad, None)
                if arac is not None:
                    with contextlib.suppress(RuntimeError):
                        if canvas.mapTool() is arac:
                            canvas.unsetMapTool(arac)
        for ad in ("_denetim_penceresi", "_erisim_penceresi"):
            pencere = getattr(self, ad, None)
            if pencere is not None:
                with contextlib.suppress(RuntimeError):
                    pencere.close()
                    pencere.deleteLater()
                setattr(self, ad, None)
        gorev = getattr(self, "_ag_gorevi", None)
        if gorev is not None:
            self._ag_gorevi = None
            with contextlib.suppress(RuntimeError):
                gorev.cancel()
        for ad in ("_ag_durumu_zamanlayici", "_bilanco_zamanlayici"):
            zamanlayici = getattr(self, ad, None)
            if zamanlayici is not None:
                with contextlib.suppress(RuntimeError):
                    zamanlayici.stop()

    def _on_aci_adimi(self, *_):
        from .maptools.mpyy_road_tool import aci_adimi_kaydet
        aci_adimi_kaydet(int(self.cmb_aci_adimi.currentData()))

    def _on_ek2_fark(self, *_):
        from .core.plan_farki import excel_yaz, fark_katmani, plan_farki
        meri, rev = self._ek2_girdiler.get("meri"), self._ek2_girdiler.get("revizyon")
        if not meri or not rev or meri["katman"].currentLayer() is None or rev["katman"].currentLayer() is None:
            QMessageBox.warning(self, "Plan farkı", "Meri plan ve revizyon planı katmanlarını seçin.")
            return
        try:
            # sınır kutusu katman değil seçim kutusudur (plandan / katman / yok): Ek-2 hesabıyla aynı sınır
            sinir, _ad = self._ek2_sinir_degeri(rev, rev["katman"].currentLayer())
            fark = plan_farki(meri["katman"].currentLayer(), meri["sutun"].currentField(),
                              rev["katman"].currentLayer(), rev["sutun"].currentField(), sinir)
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Plan farkı", exc)
            return
        try:
            katman = fark_katmani(fark, rev["katman"].currentLayer().crs())
        except Exception as exc:
            uyari_goster(self, "Plan farkı", exc)
            return
        QgsProject.instance().addMapLayer(katman)
        self.lbl_ek2_durum.setText(
            f"Kullanımı değişen alan {sayi(fark.degisen_m2 / 10000, 2)} ha ({sayi(len(fark.degisen))} parça); "
            f"karşılaştırılan alan {sayi(fark.toplam_m2 / 10000, 2)} ha. Değişiklikler haritaya eklendi.")
        yol, _f = QFileDialog.getSaveFileName(self, "Plan farkı tabloları", "plan_farki.xlsx", "Excel (*.xlsx)")
        if yol:
            try:
                yazilan = excel_yaz(yol, fark)
            except Exception as exc:  # ör. dosya Excel'de açık
                uyari_goster(self, "Plan farkı", exc, f"Excel yazılamadı: {exc}")
                return
            if self.iface:
                self.iface.messageBar().pushSuccess("Plan farkı", f"Yazıldı: {yazilan}")

    def _on_ek2_plandan(self, *_):
        """Sekmede seçili katmanın nüfusu: planın kendi ada katmanıysa plan bilançosundan, başka katmansa
        (meri plan, fiziki mevcut durum) katmandaki yoğunluklardan NİP & DOP motoruyla."""
        dugme = self.sender()
        kimlik = dugme.property("ek2_senaryo") if dugme is not None else None
        if kimlik not in self._ek2_girdiler:
            return
        from .core import plan_araclari as pa
        from .core.mpyy_road import _alt
        g = self._ek2_girdiler[kimlik]
        katman = g["katman"].currentLayer()
        planin = {_alt(k).id() for k in pa.ada_katmanlari()}
        if katman is None or _alt(katman).id() in planin:
            try:
                b = self._bilanco()
            except Exception as exc:
                uyari_goster(self, "Ek-2 kıyası", exc, f"Plandan nüfus alınamadı: {exc}")
                return
            g["nufus"].setValue(int(round(b.ust_nufus)))
            if self.iface:
                self.iface.messageBar().pushInfo(
                    "Ek-2 Kıyas",
                    f"Plan nüfusu {self._sayi(b.alt_nufus)} – {self._sayi(b.ust_nufus)}; üst sınır yazıldı.")
            return
        from .core.ek2_kiyas_qgis import katman_nufusu
        sutun = g["sutun"].currentField()
        if not sutun:
            QMessageBox.warning(self, "Ek-2 kıyası", "Önce kullanım sütununu seçin.")
            return
        try:
            sinir, _ad = self._ek2_sinir_degeri(g, katman)
            sonuc = katman_nufusu(katman, sutun, sinir)
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Ek-2 kıyası", exc, f"Katmandan nüfus alınamadı: {exc}")
            return
        if sonuc["ust"] <= 0:
            if self.iface:
                self.iface.messageBar().pushWarning(
                    "Ek-2 Kıyas", "Bu katmanda yoğunluğu olan konut alanı yok; nüfusu elle girin "
                                  "(fiziki mevcut durumda sayım nüfusu).")
            return
        g["nufus"].setValue(int(round(sonuc["ust"])))
        if self.iface:
            self.iface.messageBar().pushInfo(
                "Ek-2 Kıyas", f"{katman.name()} katmanındaki yoğunluklardan: üst {self._sayi(sonuc['ust'])} "
                              f"(alt {self._sayi(sonuc['alt'])}); üst sınır yazıldı.")

    def _on_ada_numarala(self, *_):
        from qgis.PyQt.QtWidgets import QApplication

        from .core import plan_araclari as pa
        from .core.ada_no import etiket_kur, numarala
        from .core.mpyy_road import _alt
        yeniden = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        # Numara etiketi tam stilin etiketlemesine eklenir: hızlı çizim açıksa etiket saklanan stile girer.
        with self._tam_stille():
            try:
                s = numarala(onek=self.txt_ada_onek.text().strip(), bolge_katmani=self.cmb_bil_bolge.currentLayer(),
                             yeniden=yeniden)
            except Exception as exc:  # öğrenciye açık mesaj
                uyari_goster(self, "Ada numaraları", exc)
                return
            for k in pa.ada_katmanlari():
                etiket_kur(_alt(k))
        if self.iface:
            self.iface.messageBar().pushSuccess(
                "Ada numaraları", f"{s['numaralanan']} ada numaralandı" + (f", {s['korunan']} numara korundu" if s["korunan"]
                                                                          else "") + ".")

    def _on_ada_no_goster(self, acik):
        from qgis.core import QgsExpressionContextUtils

        from .core import plan_araclari as pa
        from .core.ada_no import GORUNUR_DEGISKENI
        from .maptools.yol_sembol_tool import sembol_simgesi
        QgsExpressionContextUtils.setProjectVariable(QgsProject.instance(), GORUNUR_DEGISKENI, 1 if acik else 0)
        self.btn_ada_no_goster.setIcon(sembol_simgesi("goster" if acik else "gizle",
                                                      self.palette().color(self.foregroundRole()).name()))
        for k in pa.ada_katmanlari():
            k.triggerRepaint()

    def _plan_olcegi_kutusunu_yaz(self, olcek: int) -> None:
        from .core.plan_olcegi import olcek_etiketi, olcek_gecerli
        deger = olcek_gecerli(olcek)
        eski = self.cmb_plan_olcek.blockSignals(True)
        try:
            idx = self.cmb_plan_olcek.findData(deger)
            if idx < 0:
                self.cmb_plan_olcek.addItem(olcek_etiketi(deger), deger)
                idx = self.cmb_plan_olcek.findData(deger)
            if idx >= 0:
                self.cmb_plan_olcek.setCurrentIndex(idx)
        finally:
            self.cmb_plan_olcek.blockSignals(eski)

    def _secili_plan_olcegi(self) -> int:
        from .core.plan_olcegi import olcek_gecerli
        return olcek_gecerli(self.cmb_plan_olcek.currentData()) if hasattr(self, "cmb_plan_olcek") else 5000

    def _plan_olcegi_proje_degisti(self, *_):
        if silindi_mi(self):
            for sinyal in (QgsProject.instance().readProject, QgsProject.instance().cleared,
                           QgsProject.instance().layersAdded):
                with contextlib.suppress(TypeError, RuntimeError):
                    sinyal.disconnect(self._plan_olcegi_proje_degisti)
            return
        if getattr(self, "_olcek_esitleniyor", False):
            return
        if not getattr(self, "_olcek_esitleme_bekliyor", False):
            self._olcek_esitleme_bekliyor = True
            QTimer.singleShot(0, self._plan_olcegi_veritabanindan_esitle)

    def _plan_olcegi_veritabanindan_esitle(self) -> None:
        self._olcek_esitleme_bekliyor = False
        if silindi_mi(self) or getattr(self, "_olcek_esitleniyor", False):
            return
        from .core.plan_olcegi import olcek_etiketi, proje_olcegi, veritabani_olcegini_uygula
        self._olcek_esitleniyor = True
        try:
            project = QgsProject.instance()
            with self._tam_stille():
                duzeltilen = veritabani_olcegini_uygula(project)
            if silindi_mi(self):
                return
            if duzeltilen is not None and self.iface:
                self.iface.messageBar().pushInfo(
                    "Plan ölçeği",
                    f"Plan ölçeği veritabanındaki {olcek_etiketi(duzeltilen)}'e göre yeniden kuruldu.")
            if hasattr(self, "cmb_plan_olcek"):
                self._plan_olcegi_kutusunu_yaz(proje_olcegi(project))
        finally:
            self._olcek_esitleniyor = False

    def _olcek_degisimi_onayla(self, eski: int, yeni: int) -> bool:
        from .core.plan_olcegi import olcek_etiketi
        cevap = QMessageBox.question(
            self,
            "Plan ölçeğini değiştir",
            f"Bu plan {olcek_etiketi(eski)} ölçeğinde oluşturuldu. Semboller, taramalar, yazılar ve "
            f"paftalar {olcek_etiketi(yeni)}'e göre yeniden kurulacak ve plan veritabanına "
            f"{olcek_etiketi(yeni)} yazılacak.\n\nDevam edilsin mi?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return cevap == QMessageBox.StandardButton.Yes

    def _on_plan_olcek_degisti(self, _index=0):
        from .core.plan_olcegi import (
            olcek_etiketi,
            plan_olcegini_uygula,
            proje_olcegi,
            proje_veritabani_olcegi,
        )
        project = QgsProject.instance()
        olcek = self._secili_plan_olcegi()
        kayitli = proje_veritabani_olcegi(project)
        veritabanina_yaz = False
        if kayitli is not None and kayitli != olcek:
            if not self._olcek_degisimi_onayla(kayitli, olcek):
                self._plan_olcegi_kutusunu_yaz(kayitli)
                return
            veritabanina_yaz = True
        try:
            with self._tam_stille():
                guncellenen = plan_olcegini_uygula(olcek, project, veritabanina_yaz=veritabanina_yaz)
        except Exception as exc:
            self._plan_olcegi_kutusunu_yaz(proje_olcegi(project))
            uyari_goster(self, "Plan ölçeği", exc)
            return
        if self.iface and guncellenen:
            self.iface.messageBar().pushInfo(
                "Plan ölçeği",
                f"Plan ölçeği {olcek_etiketi(olcek)} olarak güncellendi ({sayi(guncellenen)} katman).")

    def _on_pafta(self, *_):
        from .core.pafta import OZEL, RASTER_DPI, mpyy_lejantini_hazirla, paftalari_disa_aktar, rulo_uyarisi
        klasor = QFileDialog.getExistingDirectory(self, "Paftaların yazılacağı klasör")
        if not klasor:
            return
        try:
            kagit, yatay = self.cmb_pafta_kagit.currentData()
            bicim = self.cmb_pafta_bicim.currentData()
            olcek = self._secili_plan_olcegi()
            # MPYY lejantı "MPYY uyumlu lejant oluştur" gibi tam stil bloğunun dışında kurulur (yoksa).
            mpyy = self.chk_pafta_mpyy.isChecked() and mpyy_lejantini_hazirla(QgsProject.instance())
            with self._tam_stille():  # hızlı çizim açıksa pafta yine tam stille
                sonuc = paftalari_disa_aktar(QgsProject.instance(), klasor, olcek=olcek, kagit=kagit, yatay=yatay,
                                             bicim=bicim, kenar_aks=self.chk_pafta_kenar_aks.isChecked())
            sonuc["mpyy"] = mpyy
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Pafta", exc)
            return
        if not self.iface:
            return
        g, y = sonuc["kagit"]
        ek = [f"Sayfa {g:.0f} x {y:.0f} mm."] if kagit == OZEL else []
        if kagit == OZEL and rulo_uyarisi((g, y)):
            ek.append(rulo_uyarisi((g, y)))
        if bicim in ("png", "jpg", "tif") and sonuc["dpi"] < RASTER_DPI:
            ek.append(f"Sayfa büyük olduğu için {sonuc['dpi']} dpi yazıldı.")
        if sonuc["mpyy"]:
            ek.append("Lejant MPYY 1.1.7 ağacıyla; çizime dönmek için 'MPYY lejantını kaldır'.")
        ne = "HTML sayfası" if bicim == "html" else f"{sayi(len(sonuc['yollar']))} pafta ({bicim.upper()})"
        self.iface.messageBar().pushSuccess(
            "Pafta", f"{ne} yazıldı ({klasor}); düzenler Düzen Yöneticisi'nde, ölçek kilitli. " + " ".join(ek))

    def _on_elle_duzen(self, *_):
        from .core.pafta import elle_duzen, mpyy_lejantini_hazirla
        from .core.plan_olcegi import olcek_etiketi
        try:
            kagit, yatay = self.cmb_pafta_kagit.currentData()
            olcek = self._secili_plan_olcegi()
            if self.chk_pafta_mpyy.isChecked():  # yoksa kurulur, tam stil bloğunun dışında (bkz. _on_pafta)
                mpyy_lejantini_hazirla(QgsProject.instance())
            with self._tam_stille():
                duzen = elle_duzen(QgsProject.instance(), olcek=olcek, kagit=kagit, yatay=yatay,
                                   kenar_aks=self.chk_pafta_kenar_aks.isChecked())
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Pafta", exc)
            return
        if self.iface:
            self.iface.openLayoutDesigner(duzen)
            self.iface.messageBar().pushInfo(
                "Pafta", f"'{duzen.name()}' düzeni açıldı; ölçek {olcek_etiketi(olcek)} kilitli. Sayfa boyunu ve "
                "harita çerçevesini elle değiştirin; PDF, PNG, JPG, TIFF ya da SVG'yi tasarımcının Düzen menüsünden "
                "alın.")

    def _on_mpyy_lejanti(self, *_):
        from .core.mpyy_lejant import mpyy_lejanti_olustur
        try:
            sonuc = mpyy_lejanti_olustur(QgsProject.instance())
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "MPYY lejantı", exc)
            return
        if self.iface:
            ek = (f" Fonksiyonu seçilmemiş {sayi(sonuc['secilmemis'])} nesne lejanta girmedi."
                  if sonuc["secilmemis"] else "")
            self.iface.messageBar().pushSuccess(
                "MPYY lejantı", f"{sayi(sonuc['ust'])} üst konu grubu, {sayi(sonuc['alt'])} alt sınıf, "
                f"{sayi(sonuc['fonksiyon'])} fonksiyon. Plan katmanları gizlendi; düzenlemek için "
                f"'MPYY lejantını kaldır'a basın.{ek}")

    def _on_mpyy_lejanti_kaldir(self, *_):
        from .core.mpyy_lejant import mpyy_lejanti_kaldir
        if not mpyy_lejanti_kaldir(QgsProject.instance()):
            if self.iface:
                self.iface.messageBar().pushInfo("MPYY lejantı", "Projede MPYY lejantı yok.")
            return
        if self.iface:
            self.iface.messageBar().pushSuccess("MPYY lejantı", "Lejant kaldırıldı; plan katmanları yeniden görünür.")

    def _on_sinirda_kes(self, acik):
        from .maptools.yol_agi_izleyici import SINIRDA_KES_OZELLIGI
        QgsProject.instance().writeEntry(*SINIRDA_KES_OZELLIGI, bool(acik))

    def _ag_durumu_zamanla(self, katmanlar=None, *_):
        if silindi_mi(self):  # panel kapandı: proje sinyalinden çıkılır
            with contextlib.suppress(TypeError, RuntimeError):
                QgsProject.instance().layersAdded.disconnect(self._ag_durumu_zamanla)
            return
        self._ag_bekleyen |= {k.id() for k in (katmanlar or []) if k is not None}
        self._ag_durumu_zamanlayici.start()
        if katmanlar:
            QTimer.singleShot(0, lambda ks=list(katmanlar): self._buyuk_katmanlari_denetle(ks))

    def _ag_durumu_zamani(self):
        """Eklenen katmanlar arasında planın yol katmanı varsa ağ denetlenir (bütün akslar okunur). Erişim,
        sürüm farkı gibi sonuç katmanları eklenince ağ yeniden okunmaz; plan yüklenince ve onarımda okunur.
        Katman özellikleri yükleyicinin işi bitince bakılır (birleşik şemada sınıf, eklendikten sonra yazılır)."""
        from .core.nip_birlesik import SINIF_PROPERTY
        from .core.nip_workspace import MPYY_TYPE_PROPERTY
        bekleyen, self._ag_bekleyen = self._ag_bekleyen, set()
        proje = QgsProject.instance()

        def yol_katmani(lyr):
            return lyr is not None and (lyr.customProperty(SINIF_PROPERTY) in ("alan", "cizgi")
                                        or lyr.customProperty(MPYY_TYPE_PROPERTY) in ("Yolorta", "DigerYolNesneleri"))
        if bekleyen and not any(yol_katmani(proje.mapLayer(lid)) for lid in bekleyen):
            return
        self._ag_durumunu_goster()

    def _ag_durumunu_goster(self, zorla: bool = False):
        """Eski sürümle çizilmiş ya da onarım isteyen ağ için Plan Çiz'de uyarı (bir kez mesaj çubuğunda).

        Aks kesişim taraması QgsTask ile arka plan iş parçacığında yürütülür; ana arayüz kilitlenmez.
        """
        from .maptools import yol_agi_izleyici as yai
        if yai.ag_durumu is not yai._ASIL_AG_DURUMU:
            try:
                durum = yai.ag_durumu()
            except Exception:  # uyarı yalnız yardımcıdır; okuma hatası paneli bozmasın, iz günlüğe
                hata_kaydet("Yol ağı durumu okunamadı")
                durum = None
            self._ag_durumu_uygula(durum)
            return
        onceki = getattr(self, "_ag_gorevi", None)
        if onceki is not None:
            self._ag_gorevi = None
            with contextlib.suppress(RuntimeError):
                onceki.cancel()
        try:
            tur, veri, damga = yai.ag_durumu_kaynagi()
        except Exception:  # uyarı yalnız yardımcıdır; okuma hatası paneli bozmasın, iz günlüğe
            hata_kaydet("Yol ağı durumu okunamadı")
            self._ag_durumu_uygula(None)
            return
        if tur == "sonuc":
            self._ag_durumu_damga = damga
            self._ag_durumu_uygula(veri)
            return
        if not zorla and damga is not None and damga == getattr(self, "_ag_durumu_damga", None):
            return
        self._ag_durumu_damga = damga
        gorev = yai.AgDurumuGorevi(veri[0], veri[1], self._ag_gorevi_bitti)
        self._ag_gorevi = gorev
        QgsApplication.taskManager().addTask(gorev)

    def _ag_gorevi_bitti(self, gorev, durum) -> None:
        """Arka plan ağ durumu görevi bitince ana iş parçacığında etiketi günceller."""
        if silindi_mi(self) or silindi_mi(getattr(self, "lbl_ag_durumu", None)):
            return
        if gorev is not getattr(self, "_ag_gorevi", None):
            return
        self._ag_gorevi = None
        self._ag_durumu_uygula(durum)

    def _ag_durumu_uygula(self, durum: str | None) -> None:
        if silindi_mi(self) or silindi_mi(getattr(self, "lbl_ag_durumu", None)):
            return
        self.lbl_ag_durumu.setVisible(durum is not None)
        if durum is None:
            return
        self.lbl_ag_durumu.setText(f"⚠ {durum} 'Yol Ağını Onar' ile ağ akslardan yeniden kurulur.")
        if self.iface and getattr(self, "_ag_uyarisi", None) != durum:
            self._ag_uyarisi = durum
            self.iface.messageBar().pushWarning("Yol ağı", f"{durum} Plan Çiz > Onarım > Yol Ağını Onar önerilir.")

    def _buyuk_katmanlari_denetle(self, katmanlar=None) -> None:
        """Büyük katmanlar için (nesne okumadan, yalnız üst veriden) hızlı çizim ve mekânsal indeks önerisi."""
        if silindi_mi(self) or not self.iface:
            return
        from .core import hizli_cizim as hc
        adaylar = list(katmanlar) if katmanlar is not None else list(QgsProject.instance().mapLayers().values())
        if not self._hizli_oneri_gosterildi and not getattr(self._hizli_cizim, "istenen", False):
            plan_k = hc.plan_katmanlari()
            buyuk_plan = [k for k in plan_k if k.featureCount() > self.BUYUK_KATMAN_ESIGI]
            if buyuk_plan:
                self._hizli_oneri_gosterildi = True
                toplam = sum(max(0, k.featureCount()) for k in plan_k)
                self._hizli_cizimi_oner(toplam)
        for k in adaylar:
            if silindi_mi(k) or not isinstance(k, QgsVectorLayer) or not k.isValid() or not k.isSpatial():
                continue
            if k.id() in self._indeks_uyarilan or k.featureCount() <= self.BUYUK_KATMAN_ESIGI:
                continue
            if mekansal_indeks_var_mi(k) is False:
                self._indeks_uyarilan.add(k.id())
                self._indeks_uyarisi_goster(k)

    def _hizli_cizimi_oner(self, toplam_nesne: int) -> None:
        bar = self.iface.messageBar() if self.iface else None
        if bar is None:
            return
        metin = (f"Büyük plan algılandı ({sayi(toplam_nesne)} nesne). Daha akıcı harita görünümü için "
                 "Hızlı çizim (sade görünüm) açılabilir.")
        if hasattr(bar, "createMessage") and hasattr(bar, "pushWidget"):
            from qgis.core import Qgis
            widget = bar.createMessage("PLN3113 NİP", metin)
            dugme = QPushButton("Hızlı çizimi aç")
            dugme.setToolTip("Plan katmanlarını geçici sade görünüme alır; veri değişmez.")
            dugme.clicked.connect(lambda _c=False: self._hizli_cizimi_ac_oneriden(widget))
            widget.layout().addWidget(dugme)
            if toplam_nesne > 15000:
                dugme_u = QPushButton("Ultra taslak aç")
                dugme_u.setToolTip("Ultra hızlı taslak kipini açar; yol platformu ve Kontrol geçici duraklatılır.")
                dugme_u.clicked.connect(lambda _c=False: self._ultra_ac_oneriden(widget))
                widget.layout().addWidget(dugme_u)
            bar.pushWidget(widget, Qgis.MessageLevel.Info, duration=12)
        else:
            bar.pushInfo("PLN3113 NİP", metin)

    def _hizli_cizimi_ac_oneriden(self, widget=None) -> None:
        if silindi_mi(self) or silindi_mi(getattr(self, "chk_hizli_cizim", None)):
            return
        self.chk_hizli_cizim.setChecked(True)
        bar = self.iface.messageBar() if self.iface else None
        if widget is not None and bar is not None and hasattr(bar, "popWidget"):
            with contextlib.suppress(RuntimeError):
                bar.popWidget(widget)

    def _ultra_ac_oneriden(self, widget=None) -> None:
        if silindi_mi(self) or silindi_mi(getattr(self, "chk_ultra_hizli", None)):
            return
        self.chk_ultra_hizli.setChecked(True)
        bar = self.iface.messageBar() if self.iface else None
        if widget is not None and bar is not None and hasattr(bar, "popWidget"):
            with contextlib.suppress(RuntimeError):
                bar.popWidget(widget)

    def _indeks_uyarisi_goster(self, katman: QgsVectorLayer) -> None:
        bar = self.iface.messageBar() if self.iface else None
        if bar is None:
            return
        lid = katman.id()
        ad = katman.name()
        metin = (f"'{ad}' katmanında ({sayi(katman.featureCount())} nesne) GeoPackage mekânsal indeksi yok; "
                 "harita kaydırma ve sorgular yavaşlayabilir.")
        if hasattr(bar, "createMessage") and hasattr(bar, "pushWidget"):
            from qgis.core import Qgis
            widget = bar.createMessage("PLN3113 NİP", metin)
            dugme = QPushButton("Mekânsal indeks oluştur")
            dugme.setToolTip("Katman dosyasında R-tree mekânsal indeksi oluşturur.")
            dugme.clicked.connect(lambda _c=False, k_id=lid, w=widget: self._indeks_olustur_tiklandi(k_id, w))
            widget.layout().addWidget(dugme)
            bar.pushWidget(widget, Qgis.MessageLevel.Warning, duration=15)
        else:
            bar.pushWarning("PLN3113 NİP", metin)

    def _indeks_olustur_tiklandi(self, lid: str, widget=None) -> None:
        if silindi_mi(self):
            return
        bar = self.iface.messageBar() if self.iface else None
        if widget is not None and bar is not None and hasattr(bar, "popWidget"):
            with contextlib.suppress(RuntimeError):
                bar.popWidget(widget)
        katman = QgsProject.instance().mapLayer(lid)
        if katman is None:
            return
        if mekansal_indeks_olustur(katman):
            if bar is not None:
                bar.pushSuccess("PLN3113 NİP", f"'{katman.name()}' için mekânsal indeks oluşturuldu.")
        elif bar is not None:
            bar.pushWarning("PLN3113 NİP", f"'{katman.name()}' için mekânsal indeks oluşturulamadı (dosya salt okunur olabilir).")

    def _on_sembol_ata(self):
        from .core.mpyy_road import sembolleri_ata
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        if eksik:
            QMessageBox.warning(self, "Yol genişlik sembolü", "Projede bulunamayan katman: " + ", ".join(eksik))
            return
        try:
            sonuc = sembolleri_ata(katmanlar["Yolorta"])
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Yol genişlik sembolü", exc)
            return
        if self.iface:
            self.iface.messageBar().pushSuccess(
                "Yol genişlik sembolü",
                f"{sonuc['yol']} yol; {sonuc['eklenen']} sembol eklendi, {sonuc['kaldirilan']} kaldırıldı.")

    def _on_sembol_goster(self, acik):
        from .core.yol_genislik_sembolu import gorunur_yap
        from .maptools.yol_sembol_tool import sembol_simgesi
        gorunur_yap(QgsProject.instance(), acik)
        self.btn_sembol_goster.setIcon(sembol_simgesi("goster" if acik else "gizle",
                                                      self.palette().color(self.foregroundRole()).name()))
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        if not eksik:
            getattr(katmanlar["Yolorta"], "layer", katmanlar["Yolorta"]).triggerRepaint()

    def _on_sembol_elle(self, ekle):
        from .maptools.yol_sembol_tool import YolSembolAraci
        dugme, diger = ((self.btn_sembol_ekle, self.btn_sembol_kaldir) if ekle
                        else (self.btn_sembol_kaldir, self.btn_sembol_ekle))
        if not self.iface:
            dugme.setChecked(False)
            return
        canvas = self.iface.mapCanvas()
        mevcut = getattr(self, "_sembol_araci", None)
        if mevcut is not None and canvas.mapTool() is mevcut and mevcut.ekle == ekle:
            canvas.unsetMapTool(mevcut)
            return
        diger.setChecked(False)
        self._sembol_araci = YolSembolAraci(self.iface, ekle)
        self._sembol_araci.mesaj.connect(self._sembol_mesaji)
        self._sembol_araci.deactivated.connect(self._sembol_araci_kapandi)
        canvas.setMapTool(self._sembol_araci)
        dugme.setChecked(True)

    def _on_sembol_ekle(self, *_):
        self._on_sembol_elle(True)

    def _on_sembol_kaldir(self, *_):
        self._on_sembol_elle(False)

    def _sembol_araci_kapandi(self):
        arac = getattr(self, "_sembol_araci", None)
        if arac is not None and self.iface and self.iface.mapCanvas().mapTool() is arac:
            return
        self.btn_sembol_ekle.setChecked(False)
        self.btn_sembol_kaldir.setChecked(False)

    def _sembol_mesaji(self, text):
        if self.iface:
            self.iface.statusBarIface().showMessage(text, 5000)

    def _on_stil_yenile(self, *_args) -> None:
        """Plan katmanlarının stilini ve formunu eklentinin tanımıyla yerinde yeniden kurar."""
        from .core.nip_birlesik import proje_stillerini_yenile
        sayi, uyarilar = proje_stillerini_yenile(QgsProject.instance())
        bar = self.iface.messageBar() if self.iface is not None else None
        if bar is None:
            return
        for u in uyarilar:
            bar.pushWarning("Stilleri ve formları yenile", u)
        if sayi:
            bar.pushSuccess("Stilleri ve formları yenile", f"{sayi} plan katmanının stili ve formu yenilendi.")

    def _on_mpyy_agi_kur(self):
        from .core.mpyy_road import IslemIptal
        from .maptools.yol_agi_izleyici import IlerlemePenceresi, tek_islem, yol_agini_guncelle
        try:
            # Büyük ağda birkaç saniye sürer: ilerleme ve iptal; iptalde ağ olduğu gibi kalır.
            with IlerlemePenceresi("Yol ağı kuruluyor", self.iface.mainWindow() if self.iface else self), tek_islem():
                sonuc = yol_agini_guncelle()
        except IslemIptal as exc:
            if self.iface:
                self.iface.messageBar().pushInfo("Yol ağı", str(exc))
            return
        except Exception as exc:  # öğrenciye açık mesaj
            uyari_goster(self, "Yol ağı", exc)
            return
        if getattr(self, "_ultra_mod", None) is not None:
            self._ultra_mod.bekleyen_sifirla()
        self._on_yol_agi_guncellendi(sonuc)
        self._ag_durumunu_goster(zorla=True)

    def _on_mpyy_platform_batch(self):
        katmanlar, eksik = MpyyYolCizimAraci.katmanlari_bul()
        if eksik:
            QMessageBox.warning(self, "Yolorta'dan platform", "Projede bulunamayan katman: " + ", ".join(eksik))
            return
        processing.execAlgorithmDialog("pln3113:nip_mpyy_yol_platform", {
            "YOLORTA": getattr(katmanlar["Yolorta"], "layer", katmanlar["Yolorta"]),
            "DIGER": getattr(katmanlar["DigerYolNesneleri"], "layer", katmanlar["DigerYolNesneleri"]),
            "ADA": getattr(katmanlar["AdaKenari"], "layer", katmanlar["AdaKenari"]),
        })

    def _nip_gpkg(self):
        """Yüklü MPYY NİP veritabanının dosyası (resmî ya da birleşik), yoksa paneldeki yol."""
        from .core.nip_birlesik import birlesik_katman
        ref = find_mpyy_layer("GelismeKonut") or find_mpyy_layer("PlanSiniri") or birlesik_katman("alan")
        return ref.source().split("|")[0] if ref is not None else self.txt_db_path.text().strip()

    def _on_plan_onar(self, *_):
        from .maptools.plan_onar_penceresi import PlanOnarPenceresi
        pencere = getattr(self, "_plan_onar_penceresi", None)
        if pencere is None:
            pencere = PlanOnarPenceresi(self.iface, self.iface.mainWindow() if self.iface else self)
            self._plan_onar_penceresi = pencere
        pencere.show()
        pencere.raise_()
        pencere.activateWindow()

    def _on_plan_birlestir(self, *_):
        from .maptools.plan_birlestir_penceresi import PlanBirlestirPenceresi
        pencere = getattr(self, "_plan_birlestir_penceresi", None)
        if pencere is None:
            pencere = PlanBirlestirPenceresi(self.iface, self.iface.mainWindow() if self.iface else self)
            self._plan_birlestir_penceresi = pencere
        pencere.show()
        pencere.raise_()
        pencere.activateWindow()

    def _on_eplan_denetim(self, *_):
        from .core.arayuz import hata_goster
        from .core.eplan_denetim import eplan_on_denetim
        from .core.nip_checks import kontrol_etkin

        def denetle():
            with kontrol_etkin():
                return eplan_on_denetim()
        try:
            sonuc = denetle()
        except (ValueError, RuntimeError) as exc:  # öğrenciye açık mesaj (ör. veritabanı bulunamadı)
            QMessageBox.warning(self, "e-Plan ön denetimi", str(exc))
            return None
        except Exception as exc:  # beklenmeyen hata: kısa ileti, iz günlüğe
            hata_goster(self, "e-Plan ön denetimi", exc)
            return None
        return self._denetim_penceresini_ac(sonuc, denetle, "e-Plan ön denetimi")

    def _on_birlesik_aktar(self):
        from .algorithms.alg_birlesik_disa_aktar import dosyadan_katmanlar, kaydedilmemis_metni
        from .core.nip_workspace import detect_nip_schema
        gpkg = self._nip_gpkg()
        if not gpkg or not os.path.exists(gpkg) or detect_nip_schema(gpkg) != SCHEMA_BIRLESIK:
            QMessageBox.warning(self, "Resmî MPYY'ye aktar", "Yüklü bir birleşik MPYY NİP veritabanı bulunamadı.")
            return
        # Aktarım diskteki kaydı okur: kaydedilmemiş düzenleme sessizce dışarıda kalmasın.
        degisen = [k for k in dosyadan_katmanlar(QgsProject.instance(), gpkg)
                   if isinstance(k, QgsVectorLayer) and k.isModified()]
        if degisen:
            QMessageBox.warning(self, "Resmî MPYY'ye aktar", kaydedilmemis_metni(degisen))
        hedef = os.path.splitext(gpkg)[0] + "_eplan_mpyy117.gpkg"
        with self._tam_stille():  # e-Plan aktarımı tam stille (pencere kapanınca sade görünüme dönülür)
            processing.execAlgorithmDialog("pln3113:nip_birlesik_disa_aktar", {"INPUT": gpkg, "OUTPUT": hedef})

    def _on_run_nip_audit(self):
        from .core.arayuz import islem_calistir, uyari_metni
        from .core.nip_birlesik import birlesik_katman
        ref = find_mpyy_layer("GelismeKonut") or find_mpyy_layer("PlanSiniri") or birlesik_katman("alan")
        gpkg = ref.source().split("|")[0] if ref is not None else self.txt_db_path.text().strip()
        if not gpkg or not os.path.exists(gpkg):
            QMessageBox.warning(self, "NİP denetimi", "Denetlenecek MPYY 1.1.7 NİP GeoPackage bulunamadı.")
            return
        project = QgsProject.instance()
        unsaved = [lyr.name() for lyr in project.mapLayers().values()
                   if isinstance(lyr, QgsVectorLayer) and lyr.isModified() and lyr.source().split("|")[0] == gpkg]
        if unsaved:
            QMessageBox.information(
                self, "NİP denetimi",
                "Denetim kayıtlı veriyi okur; şu katmanlarda kaydedilmemiş düzenleme var:\n- "
                + "\n- ".join(unsaved[:10]) + "\n\nSonuç bu düzenlemeleri içermeyecek.")
        self.btn_nip_audit.setEnabled(False)
        try:
            # İlerleme ve İptal; hata kısa iletiyle gösterilir, iz günlüğe; önceki bulgu katmanının yerine geçer.
            ok, res, uyarilar = islem_calistir(
                self, "pln3113:nip_mpyy_denetim", {"INPUT": gpkg, "OUTPUT": "TEMPORARY_OUTPUT"},
                baslik="NİP denetimi", katmanlar={"OUTPUT": "NİP Denetim Bulguları"},
                hazirla=lambda _anahtar, katman: style_nip_denetim(katman))
        finally:
            self.btn_nip_audit.setEnabled(True)
        if not ok:
            return
        count = int(res.get("BULGU_SAYISI") or 0)
        if count:
            QMessageBox.information(
                self, "NİP denetimi",
                f"{sayi(count)} bulgu 'NİP Denetim Bulguları' katmanına eklendi.\n"
                "Katmanın öznitelik tablosunda bir satırı seçip 'Seçili nesneye yakınlaştır' ile yerine gidebilirsiniz."
                + uyari_metni(uyarilar))
        else:
            QMessageBox.information(self, "NİP denetimi", "Bulgu yok: çizim denetimden geçti." + uyari_metni(uyarilar))

    def _on_road_layer_changed(self):
        if not hasattr(self, "cmb_road_width_field"):
            return
        self.cmb_road_width_field.clear()
        self.cmb_road_width_field.addItem("Sütun yok: varsayılan genişlik", "")
        layer = self.cmb_road_layer.currentLayer()
        if layer and isinstance(layer, QgsVectorLayer):
            for field in layer.fields():
                self.cmb_road_width_field.addItem(field.name(), field.name())
            for candidate in ["yolGenislik2", "genislik", "GENISLIK", "width", "WIDTH", "yol_genisligi"]:
                idx = self.cmb_road_width_field.findText(candidate)
                if idx >= 0:
                    self.cmb_road_width_field.setCurrentIndex(idx)
                    break

    def _yol_asamasi(self, dugme, algoritma, params, baslik, ad, stil):
        """Eski yol araçlarının bir aşamasını İptal düğmeli ilerleme penceresiyle koşar; çıktı aynı adlı
        önceki katmanın yerine geçer. Dönüş: (eklenen katman ya da None, uyarılar)."""
        from .core.arayuz import IPTAL_METNI, islem_calistir
        dugme.setEnabled(False)
        try:
            ok, res, uyarilar = islem_calistir(self, algoritma, params, baslik=baslik, katmanlar={"OUTPUT": ad},
                                               hazirla=lambda _anahtar, katman: stil(katman))
        finally:
            dugme.setEnabled(True)
        if not ok:
            if IPTAL_METNI in uyarilar and self.iface:
                self.iface.messageBar().pushInfo(baslik, IPTAL_METNI)
            return None, uyarilar
        return res.get("OUTPUT"), uyarilar

    def _on_run_road_platform(self):
        from .core.arayuz import sayi, uyari_metni
        layer = self.cmb_road_layer.currentLayer()
        if not layer or not isinstance(layer, QgsVectorLayer):
            QMessageBox.warning(self, "Yol platformu", "Yol orta çizgisi katmanını seçin.")
            return

        width_field = self.cmb_road_width_field.currentData() or ""
        default_width = self.spn_default_road_width.value()

        params = {
            'INPUT': layer,
            'FIELD_GENISLIK': width_field if width_field else None,
            'DEFAULT_GENISLIK': default_width,
            'DEFAULT_KALDIRIM': self.spn_sidewalk_width.value(),
            'DEFAULT_REFUJ': self.spn_median_width.value(),
            'OUTPUT': 'TEMPORARY_OUTPUT'
        }
        out_layer, uyarilar = self._yol_asamasi(self.btn_run_platform, "pln3113:nip_yol_platform_uretici", params,
                                                "Yol platformu", f"Yol Platformu ({layer.name()})",
                                                style_road_platform)
        if out_layer is None:
            return
        self.cmb_kavsak_layer.setLayer(out_layer)
        QMessageBox.information(
            self, "Yol platformu",
            f"Yol platformu, refüj ve bordür çizgileri üretildi.\n"
            f"Katman: {out_layer.name()}\n"
            f"Nesne sayısı: {sayi(out_layer.featureCount())}" + uyari_metni(uyarilar)
        )

    def _on_run_kavsak_trim(self):
        from .core.arayuz import sayi, uyari_metni
        layer = self.cmb_kavsak_layer.currentLayer()
        if not layer or not isinstance(layer, QgsVectorLayer):
            QMessageBox.warning(self, "Kavşak kırpma", "Yol platformu çizgilerini (1. aşama çıktısı) seçin.")
            return

        params = {
            'INPUT': layer,
            'RADIUS': self.spn_kavsak_trim.value(),
            'OUTPUT': 'TEMPORARY_OUTPUT'
        }
        out_layer, uyarilar = self._yol_asamasi(self.btn_run_kavsak, "pln3113:nip_yol_kavsak_trim", params,
                                                "Kavşak kırpma", f"Kavşak kırpma ({layer.name()})",
                                                style_road_junctions)
        if out_layer is None:
            return
        self.cmb_poly_road_layer.setLayer(out_layer)
        QMessageBox.information(
            self, "Kavşak kırpma",
            f"Kavşak içindeki çizgiler silindi, köşeler yuvarlandı.\n"
            f"Katman: {out_layer.name()}\n"
            f"Nesne sayısı: {sayi(out_layer.featureCount())}" + uyari_metni(uyarilar)
        )

    def _on_run_road_polygonize(self):
        from .core.arayuz import sayi, uyari_metni
        road_layer = self.cmb_poly_road_layer.currentLayer()
        if not road_layer or not isinstance(road_layer, QgsVectorLayer):
            QMessageBox.warning(self, "Poligonlaştırma", "Kapanmış yol dış sınır çizgileri katmanını seçin.")
            return

        plan_layer = self.cmb_poly_plan_layer.currentLayer()
        if not plan_layer or not isinstance(plan_layer, QgsVectorLayer):
            QMessageBox.warning(self, "Poligonlaştırma", "NİP plan kullanım katmanını seçin.")
            return

        params = {
            'INPUT_LINES': road_layer,
            'INPUT_ZONES': plan_layer,
            'INCLUDE_MANUAL': True,
            'OUTPUT': 'TEMPORARY_OUTPUT'
        }
        out_layer, uyarilar = self._yol_asamasi(self.btn_run_poly, "pln3113:nip_yol_poligonlasma_esleme", params,
                                                "Poligonlaştırma",
                                                f"Poligonlaşan Yollar/Adalar ({road_layer.name()})",
                                                style_road_polygons)
        if out_layer is None:
            return
        QMessageBox.information(
            self, "Poligonlaştırma",
            f"Yol sınırları poligonlaştırıldı ve plan fonksiyonları eşleştirildi.\n"
            f"Katman: {out_layer.name()}\n"
            f"Poligon sayısı: {sayi(out_layer.featureCount())}" + uyari_metni(uyarilar)
        )

    # -----------------------------------------------------------------
    # SEKME 4: NİP PLAN NÜFUSU, DONATI, KAMU-ÖZEL & DOP ANALİZİ
    # -----------------------------------------------------------------
    # -----------------------------------------------------------------
    # SEKME: NÜFUS PROJEKSİYONU (C1 core/projection.py; formül dock'ta yok)
    # -----------------------------------------------------------------
    def _create_tab_projection(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)

        self._tanim_karti(
            layout, "📈 Nüfus projeksiyonu",
            "Sayım ya da ADNKS verisinden hedef yıl nüfusunu kestirir; sonuç NİP & DOP'taki hedef nüfusa "
            "aktarılabilir.", "t-nufus")

        box = QGroupBox("1. Nüfus projeksiyonu")
        box.setToolTip("Yıl ve nüfus verisinden hedef yıl nüfusu; yöntemin uyarıları sonuçla birlikte yazılır.")
        lay = QVBoxLayout(box)
        lay.setSpacing(6)

        lbl_in = QLabel("Yıl ve nüfus (en az iki yıl):")
        lay.addWidget(lbl_in)
        self.tbl_proj_input = QTableWidget(4, 2)
        self.tbl_proj_input.setHorizontalHeaderLabels(["Yıl", "Nüfus"])
        self.tbl_proj_input.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_proj_input.verticalHeader().setVisible(False)
        self.tbl_proj_input.setToolTip("Nüfus tam sayıdır: 87571, 87.571 ya da 87 571. Ondalıklı yazım (87571.0) "
                                       "ve virgüllü binlik (87,571) satır numarasıyla reddedilir.")
        self.tbl_proj_input.setMinimumHeight(120)
        self.tbl_proj_input.setMaximumHeight(150)
        lay.addWidget(self.tbl_proj_input)

        row_btns = QHBoxLayout()
        btn_add = QPushButton("Ekle")
        btn_add.setToolTip("Tabloya yeni bir yıl satırı ekler.")
        btn_add.clicked.connect(lambda: self.tbl_proj_input.insertRow(self.tbl_proj_input.rowCount()))
        btn_del = QPushButton("Sil")
        btn_del.setToolTip("Seçili (ya da son) satırı siler.")
        btn_del.clicked.connect(self._proj_remove_row)
        self.btn_proj_example = QPushButton("Örnek: Tire")
        self.btn_proj_example.setToolTip("Örnek veri: Tire (İzmir) ilçe toplamı; 1990 DİE sayımı, 2015 ve 2025 TÜİK "
                                         "ADNKS. Kendi yerleşmenizin değerleriyle değiştirin.")
        self.btn_proj_example.clicked.connect(self._proj_fill_example)
        row_btns.addWidget(btn_add)
        row_btns.addWidget(btn_del)
        row_btns.addWidget(self.btn_proj_example)
        lay.addLayout(row_btns)

        form = QFormLayout()
        self.cmb_proj_method = QComboBox()
        for key, label in PROJECTION_METHODS:
            self.cmb_proj_method.addItem(label, key)
        self.cmb_proj_method.setToolTip("İller Bankası yöntemi ilk ve son gözlemden yıllık artış oranını bulur. "
                                        "Oran sınırlandığında ya da lojistik model doyum sınırına yaklaştığında "
                                        "sonuçla birlikte uyarı verilir.")
        form.addRow("Yöntem:", self.cmb_proj_method)
        self.spn_proj_target_year = QSpinBox()
        self.spn_proj_target_year.setRange(1950, 2200)
        self.spn_proj_target_year.setValue(2045)
        self.spn_proj_target_year.setToolTip("Nüfusu kestirilecek yıl; son veri yılından sonra olmalı.")
        form.addRow("Hedef yıl:", self.spn_proj_target_year)
        lay.addLayout(form)

        self.btn_proj_run = QPushButton("Projeksiyonu hesapla")
        self.btn_proj_run.setToolTip("Hedef yıl nüfusu, R², geriye dönük sınama hatası ve uyarılar aşağıda yazılır.")
        self.btn_proj_run.setObjectName("PrimaryButton")
        self.btn_proj_run.setCursor(_POINTING_HAND)
        self.btn_proj_run.clicked.connect(self._run_projection)
        lay.addWidget(self.btn_proj_run)

        # Sonuç (ilk hesaba kadar gizli)
        self.lbl_proj_result = QLabel("")
        self.lbl_proj_result.setWordWrap(True)
        self.lbl_proj_result.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_proj_result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_proj_result.setStyleSheet(note_css("info"))
        self.btn_proj_apply = QPushButton("Hedef nüfusa aktar")
        self.btn_proj_apply.setToolTip("Hesaplanan nüfusu NİP & DOP sayfasında hedef nüfusa ve ilçe projeksiyon "
                                       "nüfusuna (Ek-2 nüfus grubunu seçen değer) yazar ve o sayfayı açar. "
                                       "Projeksiyon ilçe toplamı sayılır; kırsal nüfus eklenmez.")
        self.btn_proj_apply.setEnabled(False)
        self.btn_proj_apply.clicked.connect(self._apply_projection_to_target)
        self.wdg_proj_sonuc = self._sonuc_alani(self.lbl_proj_result, self.btn_proj_apply)
        lay.addWidget(self.wdg_proj_sonuc)
        layout.addWidget(box)

        box_tools = QGroupBox("2. İleri nüfus araçları")
        box_tools.setToolTip("Processing araç kutusundaki algoritmaları iletişim penceresiyle açar.")
        tools_lay = QVBoxLayout(box_tools)
        tools_lay.setSpacing(4)
        for alg_name, title, tip in LINKED_ALGORITHMS:
            btn = QPushButton(title)
            btn.setToolTip(tip)
            btn.setCursor(_POINTING_HAND)
            btn.clicked.connect(lambda _checked=False, n=alg_name: self._open_algorithm_dialog(n))
            setattr(self, f"btn_open_{alg_name}", btn)
            tools_lay.addWidget(btn)
        self.lbl_proj_tools_status = QLabel("")
        self.lbl_proj_tools_status.setWordWrap(True)
        self.lbl_proj_tools_status.setStyleSheet(text_css("subtle", "8pt"))
        tools_lay.addWidget(self.lbl_proj_tools_status)
        layout.addWidget(box_tools)

        layout.addStretch(1)
        return tab

    def _proj_remove_row(self):
        table = self.tbl_proj_input
        row = table.currentRow() if table.currentRow() >= 0 else table.rowCount() - 1
        if row >= 0:
            table.removeRow(row)

    def _proj_fill_example(self):
        """Örnek ön ayar: Tire (İzmir) ilçe toplamı (yalnızca örnek)."""
        rows = []
        try:
            from .core.tire_constants import TIRE_POPULATION_BENCHMARKS as bench
            for key, year in (("plan_1997_die", 1990), ("tuik_2015_kesin", 2015), ("tuik_2026_guncel", 2025)):
                if key in bench:
                    rows.append((year, int(bench[key]["ilce"])))
        except (ImportError, KeyError, TypeError, ValueError):
            rows = []
        table = self.tbl_proj_input
        table.setRowCount(max(len(rows), 2))
        for r, (year, pop) in enumerate(rows):
            table.setItem(r, 0, QTableWidgetItem(str(year)))
            table.setItem(r, 1, QTableWidgetItem(str(pop)))

    def _projection_input(self):
        """Tablodaki yıl/nüfus satırlarını okur. Dönüş: (yıllar, nüfuslar, hata_metni).

        Nüfus tam sayıdır (87571, 87.571 ya da 87 571). Ondalıklı ya da virgüllü yazım (87571.0, 87,571)
        belirsizdir ve satır numarasıyla reddedilir: eskiden noktalar silinip 87571.0 -> 875.710 olurdu."""
        from .core.projection import ProjectionError, nufus_degeri
        pairs, hatalar = [], []
        table = self.tbl_proj_input
        for r in range(table.rowCount()):
            cells = [table.item(r, c).text().strip() if table.item(r, c) else "" for c in range(2)]
            if not any(cells):
                continue
            try:
                year = int(cells[0])
            except ValueError:
                hatalar.append(f"{r + 1}. satır yılı '{cells[0]}' anlaşılmadı: yılı rakamla yazın (ör. 2025).")
                continue
            try:
                pop = nufus_degeri(cells[1])
            except ProjectionError as exc:
                hatalar.append(f"{r + 1}. satır {exc}")
                continue
            pairs.append((year, pop))
        if hatalar:
            return [], [], " ".join(hatalar)
        pairs.sort()
        years = [p[0] for p in pairs]
        if len(set(years)) < 2:
            return [], [], "En az iki farklı yıl ve nüfus girin."
        if len(set(years)) != len(years):
            return [], [], "Aynı yıl birden çok kez girilmiş."
        return years, [p[1] for p in pairs], ""

    def _run_projection(self):
        """C1 project_trend'i çağırır; sonucu ve uyarıları dock'ta gösterir."""
        self._last_projection = None
        self.btn_proj_apply.setEnabled(False)
        years, pops, error = self._projection_input()
        target_year = self.spn_proj_target_year.value()
        if not error and target_year <= years[-1]:
            error = f"Hedef yıl son veri yılından ({years[-1]}) sonra olmalı."
        if error:
            self._show_projection_message(error, "warn")
            return
        method = self.cmb_proj_method.currentData()
        try:
            from .core import projection
            result = projection.project_trend(years, pops, method, target_year)
        except ImportError:
            self._show_projection_message("Projeksiyon modülü (core/projection.py) bu kurulumda yok.", "bad")
            return
        except (ValueError, ZeroDivisionError, OverflowError, TypeError) as exc:
            self._show_projection_message(f"Bu verilerle {self.cmb_proj_method.currentText()} hesaplanamadı: {exc}", "bad")
            return
        self._last_projection = dict(result, method=method, target_year=target_year)
        lines = [f"<b>{target_year} nüfusu: {sayi(result['value'])} kişi</b> "
                 f"({html.escape(str(result.get('label') or self.cmb_proj_method.currentText()))})"]
        if result.get("params_text"):
            lines.append(html.escape(str(result["params_text"])))
        if result.get("r2") is not None:
            lines.append(f"R² = {sayi(result['r2'], 3)}")
        if result.get("backtest_pct") is not None:
            lines.append(f"Geriye dönük sınama hatası: {yuzde(result['backtest_pct'], 1)}")
        warnings = [str(w) for w in (result.get("warnings") or [])]
        for warning in warnings:
            lines.append(f"⚠ {html.escape(warning)}")
        self._show_projection_message("<br>".join(lines), "warn" if warnings else "ok", rich=True)
        self.btn_proj_apply.setEnabled(True)

    def _show_projection_message(self, text: str, tone: str, rich: bool = False):
        self.lbl_proj_result.setStyleSheet(note_css(tone))
        self.lbl_proj_result.setText(text if rich else html.escape(text))
        self.wdg_proj_sonuc.setVisible(True)

    def _apply_projection_to_target(self):
        """Projeksiyon sonucunu NİP hedef nüfus kutusuna aktarır ve NİP sayfasını açar. Kutunun üst sınırı
        (50 milyon) büyütülmez: daha büyük sonuç yanlış girişin işaretidir, aktarılmaz."""
        from .core.arayuz import sayi
        if not self._last_projection:
            return
        value = int(round(float(self._last_projection["value"])))
        if value <= 0 or value > self.spn_proj_nufus.maximum():
            self._show_projection_message(
                f"{sayi(value)} kişi hedef nüfus olarak aktarılmadı: sonuç 1 ile "
                f"{sayi(self.spn_proj_nufus.maximum())} arasında olmalı. Nüfus girişini denetleyin.", "bad")
            self.btn_proj_apply.setEnabled(False)
            return
        # Projeksiyon ilçe toplamıdır: Ek-2 grubunu seçen ilçe projeksiyon nüfusu da odur (kırsal eklenmez).
        self._ilce_elle = True
        self._ilce_nufusu_ayarla(value)
        self.spn_proj_nufus.setValue(value)
        self.set_page(self.nip_page_index)

    @staticmethod
    def _algorithm_id(name: str) -> str | None:
        """Bu eklentinin sağlayıcısındaki algoritma kimliği (sağlayıcı kimliğinden bağımsız)."""
        from qgis.core import QgsApplication
        registry = QgsApplication.processingRegistry()
        for provider_id in ("pln3113", "pln3113_nip"):
            alg = registry.algorithmById(f"{provider_id}:{name}")
            if alg is not None:
                return alg.id()
        return None

    def _open_algorithm_dialog(self, name: str):
        alg_id = self._algorithm_id(name)
        if alg_id is None or processing is None or not hasattr(processing, "execAlgorithmDialog"):
            self.lbl_proj_tools_status.setText(
                f"“{name}” algoritması Processing araç kutusunda bulunamadı; eklentiyi yeniden yükleyin.")
            return
        self.lbl_proj_tools_status.setText("")
        processing.execAlgorithmDialog(alg_id, {})

    # -----------------------------------------------------------------
    # İlçe projeksiyon nüfusu (karar K4): Ek-2 nüfus grubunu seçen tek girdi
    # -----------------------------------------------------------------
    NUFUS_UST_SINIRI = 50000000

    def _ilce_nufusu_kutusu(self):
        """İlçe projeksiyon nüfusu kutusu ve grup etiketi. NİP & DOP ve Ek-2 Kıyas'taki kutular aynı değeri
        gösterir; değer projeyle saklanır (plan bilançosu da okur). Varsayılanı hedef + kırsal nüfustur:
        öğrenci kutuyu değiştirene kadar hedef ya da kırsal nüfus değişince güncellenir."""
        kutu = QSpinBox()
        kutu.setRange(0, self.NUFUS_UST_SINIRI)
        kutu.setSingleStep(1000)
        kutu.setGroupSeparatorShown(True)
        kutu.setSuffix(" kişi")
        kutu.setSpecialValueText("Girilmedi")
        kutu.setToolTip("Ek-2 nüfus grubunu seçen ilçe projeksiyon nüfusu (MPYY Ek-2 Açıklama 1). Varsayılanı "
                        "hedef nüfus ile kırsal nüfusun toplamıdır; elle değiştirilebilir, 0 yazılınca "
                        "varsayılana döner. NİP & DOP, Ek-2 Kıyas ve plan bilançosu aynı grubu kullanır.")
        etiket = QLabel("")
        etiket.setStyleSheet(text_css("subtle", "8.5pt"))
        if not hasattr(self, "_ilce_kutulari"):
            self._ilce_kutulari = []
            self._ilce_projeden_oku()
            # Proje açılınca ve yeni projede (temizlenince) değer o projeden yeniden okunur.
            QgsProject.instance().readProject.connect(self._ilce_proje_degisti)
            QgsProject.instance().cleared.connect(self._ilce_proje_degisti)
        self._ilce_kutulari.append((kutu, etiket))
        kutu.setValue(self._ilce_deger)
        kutu.valueChanged.connect(self._ilce_nufusu_degisti)
        self._ilce_etiketlerini_yaz()
        return kutu, etiket

    def _ilce_varsayilan(self) -> int:
        hedef = self.spn_proj_nufus.value() if hasattr(self, "spn_proj_nufus") else 0
        kirsal = self.spn_kirsal_nufus.value() if hasattr(self, "spn_kirsal_nufus") else 0
        return int(hedef + kirsal)

    def _ilce_projeden_oku(self) -> None:
        """İlçe nüfusunu açık projeden okur (projeye yazmaz): saklanan değer varsa o (elle girildiyse hedef
        değişince değişmez), yoksa varsayılan hedef + kırsal. Proje açılınca, temizlenince ve hesaptan önce."""
        from .core.ek2_kiyas import ilce_nufusu_elle_mi, ilce_projeksiyon_nufusu
        saklanan = ilce_projeksiyon_nufusu() or 0
        if saklanan > 0:
            elle = ilce_nufusu_elle_mi()
            self._ilce_elle = True if elle is None else elle
            self._ilce_deger = saklanan
        else:
            self._ilce_elle = False
            self._ilce_deger = self._ilce_varsayilan()

    def _ilce_kutularini_yaz(self) -> None:
        for kutu, _etiket in getattr(self, "_ilce_kutulari", []):
            if kutu.value() != self._ilce_deger:
                kutu.blockSignals(True)
                kutu.setValue(self._ilce_deger)
                kutu.blockSignals(False)
        self._ilce_etiketlerini_yaz()

    def _ilce_proje_degisti(self, *_):
        from qgis.PyQt import sip
        if sip.isdeleted(self):  # panel kapandı: proje sinyallerinden çıkılır
            for sinyal in (QgsProject.instance().readProject, QgsProject.instance().cleared):
                with contextlib.suppress(TypeError, RuntimeError):
                    sinyal.disconnect(self._ilce_proje_degisti)
            return
        self._ilce_projeden_oku()
        self._ilce_kutularini_yaz()

    def _ilce_hesap_degeri(self) -> int | None:
        """Hesapta kullanılacak ilçe nüfusu, açık projeden (hesap anında okunur). Projede yoksa varsayılan
        (hedef + kırsal) projeye yazılır: plan bilançosu ve erişim aynı grubu kullanır."""
        from .core.ek2_kiyas import ilce_projeksiyon_nufusu, ilce_projeksiyon_nufusu_yaz
        self._ilce_projeden_oku()
        self._ilce_kutularini_yaz()
        if self._ilce_deger > 0 and not ilce_projeksiyon_nufusu():
            ilce_projeksiyon_nufusu_yaz(self._ilce_deger, elle=False)
        return self.ilce_projeksiyon_nufusu()

    def _ilce_nufusu_ayarla(self, deger: int) -> None:
        """Bütün ilçe nüfusu kutularını (sinyalsiz) ve projedeki değeri günceller."""
        from .core.ek2_kiyas import ilce_projeksiyon_nufusu_yaz
        self._ilce_deger = int(deger)
        self._ilce_kutularini_yaz()
        ilce_projeksiyon_nufusu_yaz(self._ilce_deger, elle=bool(getattr(self, "_ilce_elle", False)))

    def _ilce_varsayilani_guncelle(self, *_):
        if not getattr(self, "_ilce_elle", False):
            self._ilce_nufusu_ayarla(self._ilce_varsayilan())

    def _ilce_nufusu_degisti(self, deger):
        """Kutu elle değişti: 0 varsayılana (hedef + kırsal) döndürür, başka değer elle girilmiş sayılır."""
        if int(deger) <= 0:
            self._ilce_elle = False
            self._ilce_nufusu_ayarla(self._ilce_varsayilan())
            return
        self._ilce_elle = int(deger) != self._ilce_varsayilan()
        self._ilce_nufusu_ayarla(int(deger))

    def _ilce_etiketlerini_yaz(self) -> None:
        from .core.tire_constants import ek2_nufus_grubu_etiketi
        deger = getattr(self, "_ilce_deger", 0)
        metin = (f"Ek-2 grubu {ek2_nufus_grubu_etiketi(deger)}" if deger > 0
                 else "Ek-2 grubu: hedef nüfus girilince seçilir")
        for _kutu, etiket in getattr(self, "_ilce_kutulari", []):
            etiket.setText(metin)

    def ilce_projeksiyon_nufusu(self) -> int | None:
        """Ek-2 nüfus grubunu seçen ilçe projeksiyon nüfusu ya da girilmemişse None."""
        deger = int(getattr(self, "_ilce_deger", 0) or 0)
        return deger if deger > 0 else None

    def _create_tab_nip(self) -> QWidget:
        from qgis.gui import QgsCollapsibleGroupBox
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)

        self._tanim_karti(
            layout, "🏘️ NİP & DOP",
            "Plan nüfusunu (Ek-1e kademeleri), Ek-2 donatı yeterliliğini ve DOP'u hesaplar.", "t-nip-dop")

        # 1. Katman ve nüfus
        box_nip = QGroupBox("1. Katman ve nüfus")
        box_nip.setToolTip("Plan kullanım (ya da fiziki mevcut durum) poligonları, kullanımı yazan sütun, plan "
                           "onama sınırı ve nüfus girdileri.")
        f_layout = QFormLayout(box_nip)

        self.cmb_nip_layer = QgsMapLayerComboBox()
        self.cmb_nip_layer.setFilters(katman_suzgeci("poligon"))
        self.cmb_nip_layer.setToolTip("Plan kullanım poligonları (imar adaları ya da kullanım alanları).")
        self.cmb_nip_layer.layerChanged.connect(self._nip_layer_combo_changed)
        f_layout.addRow("Analiz katmanı:", self.cmb_nip_layer)

        self.cmb_fonk_field = QComboBox()
        self.cmb_fonk_field.setToolTip("Plan fonksiyonunu (ya da TUCBS sınıfını) yazan metin sütunu; katman seçilince "
                                       "tahmin edilir. Alanın yarısından azı tanınırsa analiz yapılmaz ve tanınmayan "
                                       "değerler listelenir.")
        self.cmb_fonk_field.currentTextChanged.connect(self._on_fonk_col_changed)
        f_layout.addRow("Fonksiyon sütunu:", self.cmb_fonk_field)

        self.cmb_sinir_layer = QgsMapLayerComboBox()
        self.cmb_sinir_layer.setFilters(katman_suzgeci("poligon"))
        self.cmb_sinir_layer.setAllowEmptyLayer(True)
        # Boş başlar: kutu ilk poligon katmanını (çoğu kez ada katmanını) kendiliğinden seçerse ada
        # katmanı sınır olur, yol alanı 0 ve DOP "yasal uygun" görünürdü.
        self.cmb_sinir_layer.setLayer(None)
        self.cmb_sinir_layer.setToolTip("Plan onama sınırı poligonu. Verilirse yol alanı sınır ile adalar arasındaki "
                                        "boşluktan ölçülür ve DOP oranı yasal sınırla karşılaştırılır. Verilmezse "
                                        "yol alanı tahmin edilir; DOP oranı tahmin olarak gösterilir ve yasal "
                                        "değerlendirme yapılmaz. Sınırı kesen adalar Ayrıntılar'daki kesişim "
                                        "kipine göre sayılır.")
        self.cmb_sinir_layer.layerChanged.connect(self._sinir_layer_combo_changed)
        f_layout.addRow("Plan onama sınırı:", self.cmb_sinir_layer)

        self.lbl_sinir_foolproof = QLabel(self.SINIR_YOK_NOTU)
        self.lbl_sinir_foolproof.setWordWrap(True)
        self.lbl_sinir_foolproof.setStyleSheet(note_css("info", "8pt"))
        f_layout.addRow(self.lbl_sinir_foolproof)

        # Hedef nüfus öğrencinin girdisidir: varsayılan değer yok (0 = girilmedi).
        self.spn_proj_nufus = QSpinBox()
        self.spn_proj_nufus.setRange(0, self.NUFUS_UST_SINIRI)
        self.spn_proj_nufus.setValue(0)
        self.spn_proj_nufus.setSpecialValueText("Girilmedi")
        self.spn_proj_nufus.setSingleStep(1000)
        self.spn_proj_nufus.setGroupSeparatorShown(True)
        self.spn_proj_nufus.setSuffix(" kişi")
        self.spn_proj_nufus.setToolTip("Plan hedef yılı nüfusu; Nüfus sayfasındaki projeksiyondan aktarılabilir. "
                                       "Girilmezse hedefe göre kişi başı alan ve Ek-2 durumu hesaplanmaz.")
        self.btn_go_projection = QToolButton()
        self.btn_go_projection.setIcon(QIcon(os.path.join(PLUGIN_DIR, "icons", "nav_population.png")))
        self.btn_go_projection.setAutoRaise(True)
        self.btn_go_projection.setToolTip("Nüfus sayfasını açar: yıl ve nüfus verisinden hedef nüfusu kestirip "
                                          "buraya aktarın.")
        self.btn_go_projection.setCursor(_POINTING_HAND)
        self.btn_go_projection.clicked.connect(lambda: self.set_page(self.projection_page_index))
        satir_hedef = QHBoxLayout()
        satir_hedef.addWidget(self.spn_proj_nufus, 1)
        satir_hedef.addWidget(self.btn_go_projection)
        f_layout.addRow("Hedef nüfus:", satir_hedef)

        self.spn_kirsal_nufus = QSpinBox()
        self.spn_kirsal_nufus.setRange(0, self.NUFUS_UST_SINIRI)
        self.spn_kirsal_nufus.setValue(0)
        self.spn_kirsal_nufus.setSingleStep(1000)
        self.spn_kirsal_nufus.setGroupSeparatorShown(True)
        self.spn_kirsal_nufus.setSuffix(" kişi")
        self.spn_kirsal_nufus.setToolTip("İlçe toplamı için NİP nüfusuna eklenecek kırsal nüfus (yoksa 0).")
        f_layout.addRow("Kırsal nüfus:", self.spn_kirsal_nufus)

        # Ek-2 nüfus grubu (karar K4): tek girdi, NİP & DOP, Ek-2 Kıyas ve plan bilançosu aynı grubu kullanır.
        self.spn_ilce_nufus, self.lbl_ilce_grup = self._ilce_nufusu_kutusu()
        f_layout.addRow("İlçe projeksiyon nüfusu:", self.spn_ilce_nufus)
        f_layout.addRow(self.lbl_ilce_grup)
        self.spn_proj_nufus.valueChanged.connect(self._ilce_varsayilani_guncelle)
        self.spn_kirsal_nufus.valueChanged.connect(self._ilce_varsayilani_guncelle)
        layout.addWidget(box_nip)

        # 2. Ayrıntılar (isteğe bağlı): analiz türü, ikincil sütun, sınır kipi, yollar, kurallar, kıyas
        box_ayrinti = QgsCollapsibleGroupBox("2. Ayrıntılar (isteğe bağlı)")
        box_ayrinti.setToolTip("Analiz türü, ikincil sütun, sınır kesişimi, yol katmanları, hesap kuralları ve "
                               "nüfus kıyaslaması. Varsayılanlarla boş bırakılabilir.")
        lay_ayrinti = QVBoxLayout(box_ayrinti)
        lay_ayrinti.setSpacing(6)
        f_ayrinti = QFormLayout()

        self.cmb_analysis_mode = QComboBox()
        self.cmb_analysis_mode.addItem("Nazım imar planı (öneri ya da revizyon)")
        self.cmb_analysis_mode.addItem("Fiziki mevcut durum (TUCBS arazi kullanımı)")
        self.cmb_analysis_mode.setToolTip("Katman seçilince adından ve sütunlarından tahmin edilir. Fiziki mevcut "
                                          "durumda kullanım TUCBS sınıflarından okunur.")
        self.cmb_analysis_mode.currentIndexChanged.connect(self._on_analysis_mode_changed)
        f_ayrinti.addRow("Analiz türü:", self.cmb_analysis_mode)

        self.cmb_secondary_fonk_field = QComboBox()
        self.cmb_secondary_fonk_field.setToolTip("Fonksiyon sütunu boş olan nesnelerde okunacak ikinci sütun.")
        self.cmb_secondary_fonk_field.currentTextChanged.connect(self._on_fonk_col_changed)
        f_ayrinti.addRow("İkincil sütun:", self.cmb_secondary_fonk_field)

        self.cmb_sinir_modu = QComboBox()
        for veri, metin in SINIR_KIPLERI.items():  # adlar ve açıklamalar core.nip_calculator'dan (tek yer)
            self.cmb_sinir_modu.addItem(metin + (" (önerilen)" if veri == ONERILEN_SINIR_KIPI else ""), veri)
            self.cmb_sinir_modu.setItemData(self.cmb_sinir_modu.count() - 1, SINIR_KIPI_ACIKLAMALARI[veri],
                                            Qt.ItemDataRole.ToolTipRole)
        self.cmb_sinir_modu.setToolTip("Plan onama sınırını kesen adaların nasıl sayılacağı. Sınırın tamamen "
                                       "dışındaki adalar her kipte analize girmez.")
        f_ayrinti.addRow("Sınır kesişimi:", self.cmb_sinir_modu)

        self.cmb_yol_layer = QgsMapLayerComboBox()
        self.cmb_yol_layer.setFilters(katman_suzgeci("cizgi"))
        self.cmb_yol_layer.setAllowEmptyLayer(True)
        self.cmb_yol_layer.setLayer(None)
        self.cmb_yol_layer.setToolTip(
            "Yol aksları: uzunlukları ortalama yol genişliğini, YolTip ve YolGenisligi alanları çizilmiş yol "
            "platformunun iç yol (ikinci derece yol) payını verir; bu pay brüt yapı alanına girer (plan "
            "bilançosuyla aynı). Birleşik şemanın çizgi katmanında yalnız yol aksları okunur.")
        f_ayrinti.addRow("Yol aksları:", self.cmb_yol_layer)

        self.cmb_yol_poligon_layer = QgsMapLayerComboBox()
        self.cmb_yol_poligon_layer.setFilters(katman_suzgeci("poligon"))
        self.cmb_yol_poligon_layer.setAllowEmptyLayer(True)
        self.cmb_yol_poligon_layer.setLayer(None)
        self.cmb_yol_poligon_layer.setToolTip(
            "MPYY Yol Çiz ya da Yolorta'dan platform çıktısı: resmî şemada DigerYolNesneleri, birleşik şemada "
            "alan katmanı (yalnız yol platformu parçaları sayılır). Verilirse yol alanı tahmin ya da "
            "sınır boşluğu yerine bu poligonlardan ölçülür. Ada katmanındaki TAŞIT YOLU, KALDIRIM ve "
            "REFÜJ poligonları zaten yol sayılır; aynı katmanı burada seçmek gerekmez.")
        f_ayrinti.addRow("Yol platformu:", self.cmb_yol_poligon_layer)
        lay_ayrinti.addLayout(f_ayrinti)

        # Hesap kuralları: işaretliyken tablodaki seçimler kullanılır; işaretsizken içerik gizlenir.
        self.box_rules = QGroupBox("Hesap kuralları")
        self.box_rules.setToolTip("İşaretliyken tablodaki DOP sınıfı, istihdam ve yolculuk katsayıları hesapta "
                                  "kullanılır; işaretsizken varsayılanlar.")
        self.box_rules.setCheckable(True)
        self.box_rules.setChecked(False)
        rules_dis = QVBoxLayout(self.box_rules)
        rules_dis.setContentsMargins(4, 4, 4, 4)
        self.wdg_rules = QWidget()
        rules_layout = QVBoxLayout(self.wdg_rules)
        rules_layout.setContentsMargins(0, 0, 0, 0)
        lbl_rules_info = QLabel(
            "Kutu kapalıyken de aynı varsayılanlar kullanılır. Açınca her fonksiyonun DOP sınıfını (kamu "
            "kesintisi, tahsis ya da harice), istihdam ve yolculuk katsayılarını değiştirebilirsiniz.")
        lbl_rules_info.setWordWrap(True)
        lbl_rules_info.setStyleSheet(text_css("subtle", "8pt"))
        rules_layout.addWidget(lbl_rules_info)
        btn_rules_bar = QHBoxLayout()
        self.btn_load_fonks = QPushButton("Katmandan oku")
        self.btn_load_fonks.setToolTip("Katmandaki fonksiyonları tabloya okur; yaptığınız değişiklikler korunur.")
        self.btn_load_fonks.clicked.connect(lambda _c=False: self._load_rules_table_from_layer(preserve_custom=True))
        self.btn_reset_rules = QPushButton("Varsayılana döndür")
        self.btn_reset_rules.setToolTip("Tabloyu varsayılan kurallarla yeniden doldurur.")
        self.btn_reset_rules.clicked.connect(self._reset_rules_to_defaults)
        btn_rules_bar.addWidget(self.btn_load_fonks)
        btn_rules_bar.addWidget(self.btn_reset_rules)
        rules_layout.addLayout(btn_rules_bar)
        self.lbl_rules_buyuk = QLabel("")
        self.lbl_rules_buyuk.setWordWrap(True)
        self.lbl_rules_buyuk.setStyleSheet(note_css("info", "8pt"))
        self.lbl_rules_buyuk.setVisible(False)
        rules_layout.addWidget(self.lbl_rules_buyuk)
        self.tbl_rules = QTableWidget()
        self.tbl_rules.setColumnCount(10)
        self.tbl_rules.setHorizontalHeaderLabels([
            "Plan fonksiyonu", "DOP içi", "DOP sınıfı", "İstihdam", "m²/çalışan", "Verim (0-1)",
            "Araç", "Yaya", "Araç (100 m²)", "Yaya (100 m²)"
        ])
        self.tbl_rules.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_rules.horizontalHeader().setStretchLastSection(True)
        self.tbl_rules.verticalHeader().setVisible(False)
        self.tbl_rules.setMinimumHeight(150)
        self.tbl_rules.setMaximumHeight(230)
        self.tbl_rules.setItemDelegateForColumn(2, _DopSinifiDelegate(self.tbl_rules))
        self.tbl_rules.cellClicked.connect(self._on_rules_cell_clicked)
        self.tbl_rules.itemChanged.connect(self._on_rules_table_item_changed)
        rules_layout.addWidget(self.tbl_rules)
        rules_dis.addWidget(self.wdg_rules)
        self.wdg_rules.setVisible(False)
        self.box_rules.toggled.connect(self._on_box_rules_toggled)
        lay_ayrinti.addWidget(self.box_rules)

        # Nüfus kıyaslaması (ön ayar; Tire yalnızca örnek)
        box_bench = QGroupBox("Nüfus kıyaslaması")
        box_bench.setToolTip("Tarihsel nüfus ve plan hedefleriyle kıyas; hazır veri yalnız örnektir.")
        bench_layout = QVBoxLayout(box_bench)
        self.cmb_kiyas_preset = QComboBox()
        self.cmb_kiyas_preset.addItem("Kıyas verisi yok", "yok")
        self.cmb_kiyas_preset.addItem("Örnek: Tire (İzmir) tarihsel nüfusu", "tire")
        self.cmb_kiyas_preset.setToolTip("Raporda hesaplanan nüfusla birlikte gösterilecek kıyas verisi (örnek).")
        self.cmb_kiyas_preset.currentIndexChanged.connect(self._fill_benchmark_table)
        bench_layout.addWidget(self.cmb_kiyas_preset)
        self.tbl_benchmark = QTableWidget(0, 3)
        self.tbl_benchmark.setHorizontalHeaderLabels(["Kapsam", "Kentsel merkez", "İlçe toplamı"])
        self.tbl_benchmark.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_benchmark.verticalHeader().setVisible(False)
        self.tbl_benchmark.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_benchmark.setMaximumHeight(150)
        bench_layout.addWidget(self.tbl_benchmark)
        self.lbl_bench_note = QLabel("")
        self.lbl_bench_note.setWordWrap(True)
        self.lbl_bench_note.setStyleSheet(text_css("subtle", "8pt"))
        bench_layout.addWidget(self.lbl_bench_note)
        lay_ayrinti.addWidget(box_bench)
        box_ayrinti.setCollapsed(True)
        layout.addWidget(box_ayrinti)

        self.btn_run_nip = QPushButton("NİP analizini başlat")
        self.btn_run_nip.setToolTip("Nüfus, Ek-2 donatı yeterliliği, kamu-özel dengesi ve DOP hesaplanır; analiz "
                                    "katmanı ve dört tablo projeye eklenir.")
        self.btn_run_nip.setObjectName("PrimaryButton")
        plan_icon_path = os.path.join(PLUGIN_DIR, "icons", "plan.png")
        if os.path.exists(plan_icon_path):
            self.btn_run_nip.setIcon(QIcon(plan_icon_path))
        self.btn_run_nip.clicked.connect(self._run_nip_analysis)
        layout.addWidget(self.btn_run_nip)

        # Sonuçlar (ilk analize kadar gizli)
        box_kpi_gauges = QGroupBox("DOP ve açık-yeşil göstergeleri")
        lay_kpi = QVBoxLayout(box_kpi_gauges)
        lay_kpi.setSpacing(4)
        lbl_dop_bar = QLabel("DOP oranı (Kanun'daki üst sınır %45):")
        lbl_dop_bar.setStyleSheet("font-weight: 600;")
        lay_kpi.addWidget(lbl_dop_bar)
        row_dop_bar = QHBoxLayout()
        self.bar_dop = QProgressBar()
        self.bar_dop.setRange(0, 80)
        self.bar_dop.setValue(0)
        self.bar_dop.setTextVisible(True)
        self.bar_dop.setFormat("%%v / üst sınır %45")
        self.bar_dop.setStyleSheet(chunk_css("ok"))
        self.lbl_dop_badge = QLabel("-")
        self.lbl_dop_badge.setStyleSheet(chip_css())
        row_dop_bar.addWidget(self.bar_dop, 1)
        row_dop_bar.addWidget(self.lbl_dop_badge)
        lay_kpi.addLayout(row_dop_bar)
        # Karar K2: Ek-2 açık ve yeşil alan standardının (10 m²/kişi, Açıklama 9) karşılanma oranı.
        lbl_yesil_bar = QLabel("Açık ve yeşil alan yeterliliği (Ek-2, üst nüfusa göre):")
        lbl_yesil_bar.setStyleSheet("font-weight: 600;")
        lbl_yesil_bar.setToolTip("Mevcut açık ve yeşil alan / gerekli alan (planın üst nüfusu x Ek-2 standardı). "
                                 "%100 standart karşılanıyor demektir.")
        lay_kpi.addWidget(lbl_yesil_bar)
        row_yesil_bar = QHBoxLayout()
        self.bar_yesil = QProgressBar()
        self.bar_yesil.setRange(0, 100)
        self.bar_yesil.setValue(0)
        self.bar_yesil.setTextVisible(True)
        self.bar_yesil.setFormat("%%v")
        self.bar_yesil.setStyleSheet(chunk_css("ok"))
        self.lbl_yesil_badge = QLabel("-")
        self.lbl_yesil_badge.setStyleSheet(chip_css())
        row_yesil_bar.addWidget(self.bar_yesil, 1)
        row_yesil_bar.addWidget(self.lbl_yesil_badge)
        lay_kpi.addLayout(row_yesil_bar)

        export_bar = QHBoxLayout()
        self.btn_export_csv = QPushButton("Excel'e kaydet…")
        self.btn_export_csv.setToolTip("DOP, kent karakteri, Ek-2 ve fonksiyon dağılımı tablolarını tek bir Excel "
                                       "dosyasına (sayılar sayı olarak) kaydeder.")
        self.btn_export_csv.clicked.connect(self._export_nip_tables_csv)
        self.btn_export_csv.setEnabled(False)
        self.btn_export_html = QPushButton("HTML raporu kaydet…")
        self.btn_export_html.setToolTip("Etkileşimli raporu HTML dosyası olarak kaydeder.")
        self.btn_export_html.clicked.connect(self._export_nip_report_html)
        self.btn_export_html.setEnabled(False)
        export_bar.addWidget(self.btn_export_csv)
        export_bar.addWidget(self.btn_export_html)

        self.btn_open_dashboard = QPushButton("Etkileşimli raporu aç")
        self.btn_open_dashboard.setToolTip("NİP & DOP raporunu grafik ve haritayla tarayıcıda açar (Plotly ve Leaflet).")
        self.btn_open_dashboard.setObjectName("SecondaryButton")
        self.btn_open_dashboard.setCursor(_POINTING_HAND)
        self.btn_open_dashboard.setEnabled(False)
        self.btn_open_dashboard.clicked.connect(self._open_nip_dashboard)
        self.lbl_dashboard_network = QLabel(
            "Etkileşimli rapor tarayıcıda açılırken plotly, Leaflet ve OpenStreetMap karolarını "
            f"internetten yükler ({', '.join(EXTERNAL_HOSTS)}).")
        self.lbl_dashboard_network.setWordWrap(True)
        self.lbl_dashboard_network.setStyleSheet(text_css("subtle", "8pt"))

        style_nip_bar = QHBoxLayout()
        self.btn_style_density = QPushButton("Yoğunluk stili")
        self.btn_style_density.setToolTip("Analiz katmanını üst yoğunluğa (UST_SNR, kişi/ha) göre renklendirir.")
        self.btn_style_density.setCursor(_POINTING_HAND)
        self.btn_style_density.setEnabled(False)
        self.btn_style_density.clicked.connect(self._apply_density_style_nip)
        self.btn_style_mpyy = QPushButton("MPYY lejantı")
        self.btn_style_mpyy.setToolTip("Analiz katmanına resmî MPYY lejantını uygular.")
        self.btn_style_mpyy.setCursor(_POINTING_HAND)
        self.btn_style_mpyy.setEnabled(False)
        self.btn_style_mpyy.clicked.connect(self._apply_mpyy_style_nip)
        style_nip_bar.addWidget(self.btn_style_density)
        style_nip_bar.addWidget(self.btn_style_mpyy)

        self.tabs_nip_results = QTabWidget()
        self.tabs_nip_results.setMinimumHeight(280)
        self.tbl_dop = QTableWidget()
        self.tbl_dop.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_dop.verticalHeader().setVisible(False)
        self.tabs_nip_results.addTab(self.tbl_dop, "Kamu-özel ve DOP")
        self.tbl_kent_karakter = QTableWidget()
        self.tbl_kent_karakter.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_kent_karakter.verticalHeader().setVisible(False)
        self.tabs_nip_results.addTab(self.tbl_kent_karakter, "Kent karakteri")
        self.tbl_ek2 = QTableWidget()
        self.tbl_ek2.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_ek2.verticalHeader().setVisible(False)
        self.tabs_nip_results.addTab(self.tbl_ek2, "Ek-2 donatı")
        self.tbl_fonk_dagilim = QTableWidget()
        self.tbl_fonk_dagilim.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_fonk_dagilim.verticalHeader().setVisible(False)
        self.tabs_nip_results.addTab(self.tbl_fonk_dagilim, "Fonksiyon dağılımı")
        self.txt_nip_results = QTextEdit()
        self.txt_nip_results.setReadOnly(True)
        self.tabs_nip_results.addTab(self.txt_nip_results, "Ayrıntılı rapor")

        self.wdg_nip_sonuc = self._sonuc_alani(box_kpi_gauges, export_bar, self.btn_open_dashboard,
                                               self.lbl_dashboard_network, style_nip_bar, self.tabs_nip_results)
        layout.addWidget(self.wdg_nip_sonuc)

        layout.addStretch(1)
        return tab

    #: Plan onama sınırı notu (sınır seçilince ikincisi).
    SINIR_YOK_NOTU = "Sınır verilmezse DOP oranı tahmindir."
    SINIR_VAR_NOTU = "Sınır dışındaki adalar analize girmez."

    NIP_FONKSIYON_ADAYLARI = ("Ort__Detay", "Ort_Detay", "nipfonksiyon", "plan_fonksiyon", "fonksiyon",
                              "Kullan__m_", "kullanim", "plan_fonk", "fonk")
    NIP_FIZIKI_ADAYLARI = ("tucbs_sinifi", "arazi_kullanim_tanimi", "arazi_kullanim", "kullanim", "fonksiyon")

    def _on_box_rules_toggled(self, acik: bool) -> None:
        self.wdg_rules.setVisible(acik)
        if acik and getattr(self, "_rules_dirty", True):
            self._load_rules_table_from_layer(otomatik=True)

    def _on_rules_cell_clicked(self, row: int, col: int) -> None:
        """DOP sınıfı hücresine tek tıklamayla delegate açılır kutusunu açar."""
        if col == 2:
            item = self.tbl_rules.item(row, col)
            if item is not None:
                self.tbl_rules.editItem(item)

    def _on_analysis_mode_changed(self, idx: int):
        self._rules_dirty = True
        self._load_rules_table_from_layer(otomatik=True)

    def _on_nip_layer_changed(self):
        layer = self.cmb_nip_layer.currentLayer()
        self.cmb_fonk_field.blockSignals(True)
        self.cmb_secondary_fonk_field.blockSignals(True)
        self.cmb_analysis_mode.blockSignals(True)
        try:
            self.cmb_fonk_field.clear()
            self.cmb_secondary_fonk_field.clear()
            self.cmb_secondary_fonk_field.addItem("<Yok / İkincil Sütun Yok>")
            if not layer or not isinstance(layer, QgsVectorLayer) or not layer.isValid():
                self.tbl_rules.blockSignals(True)
                self.tbl_rules.setRowCount(0)
                self.tbl_rules.blockSignals(False)
                self.lbl_rules_buyuk.setVisible(False)
                self._rules_dirty = False
                return

            fields = [f.name() for f in layer.fields()]
            self.cmb_fonk_field.addItems(fields)
            self.cmb_secondary_fonk_field.addItems(fields)

            fields_lower = {f.lower(): f for f in fields}
            layer_name_lower = layer.name().lower()

            # Otomatik Mod ve Sütun Tespiti
            is_fiziki = (
                "tucbs_sinifi" in fields_lower
                or "arazi_kullanim_tanimi" in fields_lower
                or "kadastro" in layer_name_lower
                or "fiziki" in layer_name_lower
                or "mevcut" in layer_name_lower
            )

            # Fonksiyon sütunu ortak tahminle (core.arayuz): büyük-küçük harf ve Türkçe harf duyarsız,
            # yalnız metin sütunu; uygun sütun yoksa kutu boş kalır ve koşu "sütunu seçin" der.
            if is_fiziki:
                self.cmb_analysis_mode.setCurrentIndex(1)
                sutun_kutusunu_ayarla(self.cmb_fonk_field, layer, self.NIP_FIZIKI_ADAYLARI, tur="metin")
                if "arazi_kullanim_tanimi" in fields_lower and self.cmb_fonk_field.currentText() != fields_lower["arazi_kullanim_tanimi"]:
                    self.cmb_secondary_fonk_field.setCurrentText(fields_lower["arazi_kullanim_tanimi"])
            else:
                self.cmb_analysis_mode.setCurrentIndex(0)
                sutun_kutusunu_ayarla(self.cmb_fonk_field, layer, self.NIP_FONKSIYON_ADAYLARI, tur="metin")
                self.cmb_secondary_fonk_field.setCurrentIndex(0)
        finally:
            self.cmb_fonk_field.blockSignals(False)
            self.cmb_secondary_fonk_field.blockSignals(False)
            self.cmb_analysis_mode.blockSignals(False)

        self._rules_dirty = True
        # Kurallar tablosu yalnız açıksa (ve büyük katman eşiğinin altındaysa) kendiliğinden okunur.
        self._load_rules_table_from_layer(otomatik=True)

    def _on_fonk_col_changed(self, col_name: str = ""):
        self._rules_dirty = True
        self._load_rules_table_from_layer(preserve_custom=False, otomatik=True)

    def _on_sinir_layer_changed(self):
        has_sinir = (self.cmb_sinir_layer.currentLayer() is not None)
        self.cmb_sinir_modu.setEnabled(has_sinir)
        if hasattr(self, 'lbl_sinir_foolproof'):
            self.lbl_sinir_foolproof.setText(self.SINIR_VAR_NOTU if has_sinir else self.SINIR_YOK_NOTU)
            self.lbl_sinir_foolproof.setStyleSheet(note_css("warn" if has_sinir else "info", "8pt"))

    def _load_rules_table_from_layer(self, preserve_custom: bool = True, otomatik: bool = False):
        """Seçili katmandaki fonksiyonları okuyup kurallar tablosuna doldurur.
        Daha önce yapılmış kullanıcı özelleştirmeleri varsa korur, yeni fonksiyonlar için varsayılanları atar.
        ``otomatik=True`` iken kutu kapalıysa ya da katman büyük eşiği aşıyorsa otomatik tarama yapılmaz.
        """
        layer = self.cmb_nip_layer.currentLayer()
        col = self.cmb_fonk_field.currentText()
        if not layer or not isinstance(layer, QgsVectorLayer) or not layer.isValid() or not col:
            self.tbl_rules.blockSignals(True)
            self.tbl_rules.setRowCount(0)
            self.tbl_rules.blockSignals(False)
            self.lbl_rules_buyuk.setVisible(False)
            self._rules_dirty = False
            return

        if otomatik:
            if not self.box_rules.isChecked():
                self._rules_dirty = True
                return
            nesne_sayisi = layer.featureCount()
            if nesne_sayisi > self.BUYUK_KATMAN_ESIGI:
                self._rules_dirty = True
                self.lbl_rules_buyuk.setText(
                    f"Büyük katman algılandı ({sayi(nesne_sayisi)} nesne). Otomatik kural taraması "
                    "duraklatıldı; tabloyu doldurmak için 'Katmandan oku' düğmesine basın.")
                self.lbl_rules_buyuk.setVisible(True)
                return

        self.lbl_rules_buyuk.setVisible(False)
        self._rules_dirty = False

        idx = layer.fields().indexOf(col)
        if idx == -1:
            return

        sec_col = self.cmb_secondary_fonk_field.currentText() if hasattr(self, 'cmb_secondary_fonk_field') else ""
        sec_idx = layer.fields().indexOf(sec_col) if sec_col and not sec_col.startswith("<") else -1

        unique_fonks_set = set()
        turler = {}  # fonksiyon -> ilk nesnenin MPYY türü (birleşik şema): varsayılan DOP sınıfı türe göre
        tur_idx = layer.fields().indexOf("mpyy_tur")
        from .core.nip_workspace import MPYY_TYPE_PROPERTY
        katman_turu = layer.customProperty(MPYY_TYPE_PROPERTY)
        katman_turu_temiz = None if katman_turu is None or str(katman_turu).strip() in ("", "NULL") else str(katman_turu)
        MAX_SAFE_FONKS = 120
        # Halihazır, kadastro veya ham CAD katmanlarında binlerce benzersiz ID/kot/etiket olabilir.
        # NİP plan fonksiyonları asla 60-80'i geçmez. 120'den fazlası bir fonksiyon sütunu değil sayısal/ID verisidir.
        if sec_idx == -1 and tur_idx == -1:
            # Sağlayıcı/SQLite seviyesinde hızlı DISTINCT (geometri ve öbür sütunlar hiç okunmaz).
            for ham in layer.uniqueValues(idx, limit=MAX_SAFE_FONKS + 20):
                if ham is None or (hasattr(ham, "isNull") and ham.isNull()):
                    continue
                val = str(ham).strip()
                if val in ("", "NULL", "None"):
                    continue
                unique_fonks_set.add(val)
                turler[val] = katman_turu_temiz
                if len(unique_fonks_set) > MAX_SAFE_FONKS:
                    break
        else:
            # Geometri ve gereksiz/sanal (Kontrol) sütunlar dışarıda bırakılır.
            sutunlar = [i for i in (idx, sec_idx, tur_idx) if i >= 0]
            istek = ozellik_istegi(sutunlar, geometri=False)
            for i, feat in enumerate(layer.getFeatures(istek)):
                val1 = feat.attribute(idx)
                val = None
                if val1 is not None and not (hasattr(val1, "isNull") and val1.isNull()):
                    s1 = str(val1).strip()
                    if s1 not in ("", "NULL", "None"):
                        val = s1
                if val is None and sec_idx != -1:
                    val2 = feat.attribute(sec_idx)
                    if val2 is not None and not (hasattr(val2, "isNull") and val2.isNull()):
                        s2 = str(val2).strip()
                        if s2 not in ("", "NULL", "None"):
                            val = s2
                if val:
                    unique_fonks_set.add(val)
                    if val not in turler:
                        tur = feat.attribute(tur_idx) if tur_idx >= 0 else katman_turu_temiz
                        turler[val] = (None if tur is None or (hasattr(tur, "isNull") and tur.isNull())
                                       or str(tur).strip() in ("", "NULL") else str(tur))
                    if len(unique_fonks_set) > MAX_SAFE_FONKS:
                        break
                if i > 50000:
                    break

        if len(unique_fonks_set) > MAX_SAFE_FONKS:
            # Sütun bir fonksiyon sütunu değil (ID veya kot gibi benzersiz veri). Tabloyu doldurma (çökme koruması).
            self.tbl_rules.blockSignals(True)
            self.tbl_rules.setRowCount(0)
            self.tbl_rules.blockSignals(False)
            return

        unique_fonks = sorted(list(unique_fonks_set))
        if not unique_fonks:
            self.tbl_rules.blockSignals(True)
            self.tbl_rules.setRowCount(0)
            self.tbl_rules.blockSignals(False)
            return

        # Mevcut kullanıcı düzenlemelerini fonksiyon adına göre sakla
        existing_custom = {}
        if preserve_custom and self.tbl_rules.rowCount() > 0:
            for r in range(self.tbl_rules.rowCount()):
                f_item = self.tbl_rules.item(r, 0)
                if not f_item:
                    continue
                f_txt = f_item.text().strip()
                d_item = self.tbl_rules.item(r, 1)
                c_item = self.tbl_rules.item(r, 2)
                e_item = self.tbl_rules.item(r, 3)
                s_item = self.tbl_rules.item(r, 4)
                ef_item = self.tbl_rules.item(r, 5)
                a_item = self.tbl_rules.item(r, 6)
                y_item = self.tbl_rules.item(r, 7)
                ra_item = self.tbl_rules.item(r, 8)
                ry_item = self.tbl_rules.item(r, 9)
                existing_custom[f_txt] = {
                    "dop_inc": (d_item.checkState() == _CHECKED) if d_item else True,
                    "dop_combo_idx": _dop_sinifi_indeksi(c_item),
                    "emp_inc": (e_item.checkState() == _CHECKED) if e_item else True,
                    "std_m2": s_item.text().strip() if s_item else "50.0",
                    "eff": ef_item.text().strip() if ef_item else "0.50",
                    "tr_arac": (a_item.checkState() == _CHECKED) if a_item else True,
                    "tr_yaya": (y_item.checkState() == _CHECKED) if y_item else True,
                    "r_arac": ra_item.text().strip() if ra_item else "1.0",
                    "r_yaya": ry_item.text().strip() if ry_item else "2.0",
                }

        self.tbl_rules.blockSignals(True)
        self.tbl_rules.setRowCount(len(unique_fonks))
        for r_idx, fonk in enumerate(unique_fonks):
            # 0. Fonksiyon adı (Salt okunur)
            item_f = QTableWidgetItem(fonk)
            item_f.setFlags(item_f.flags() & ~_ITEM_EDITABLE)
            self.tbl_rules.setItem(r_idx, 0, item_f)

            if fonk in existing_custom:
                saved = existing_custom[fonk]
                dop_inc = saved["dop_inc"]
                combo_idx = saved["dop_combo_idx"]
                emp_inc = saved["emp_inc"]
                std_m2_str = saved["std_m2"]
                eff_str = saved["eff"]
                tr_arac = saved["tr_arac"]
                tr_yaya = saved["tr_yaya"]
                r_arac_str = saved["r_arac"]
                r_yaya_str = saved["r_yaya"]
            else:
                # Varsayılanlar kutu kapalıyken yapılan hesabın kendisidir (aynı işlevler): kutu açılıp
                # düzenlenmeden hesaplanınca sonuç değişmez.
                dop_inc, dop_durumu, dop_turu = get_default_dop_rule(fonk, turler.get(fonk))
                if not dop_inc or "HARİÇ" in dop_turu.upper() or "HARIC" in norm_tr(dop_turu):
                    combo_idx = 2
                elif "ÖZEL" in dop_turu.upper():
                    combo_idx = 0
                else:
                    combo_idx = 1

                emp_inc, std_m2, eff = get_default_employment_rule(fonk)
                std_m2_str = str(std_m2) if std_m2 > 0 else "50.0"
                eff_str = str(eff) if eff > 0 else "0.50"

                tr_arac, tr_yaya, r_arac, r_yaya = get_default_trip_rule(fonk)
                r_arac_str = str(r_arac) if r_arac > 0 else "1.0"
                r_yaya_str = str(r_yaya) if r_yaya > 0 else "2.0"

            # 1-2. DOP Dahil / Hariç ve DOP Sınıfı (delegate ile açılır kutu, kalıcı widget yok)
            item_dop = QTableWidgetItem("DOP içi" if dop_inc else "DOP dışı")
            item_dop.setFlags(item_dop.flags() | _ITEM_USER_CHECKABLE)
            item_dop.setCheckState(_CHECKED if dop_inc else _UNCHECKED)
            item_dop.setToolTip("İşaretliyse düzenleme sahasına girer (DOP içi); işaretsizse harice ayrılır "
                                "(DOP dışı).")
            self.tbl_rules.setItem(r_idx, 1, item_dop)

            item_sinif = QTableWidgetItem(DOP_SINIFI_SECENEKLERI[combo_idx])
            item_sinif.setData(Qt.ItemDataRole.UserRole, combo_idx)
            item_sinif.setToolTip("Fonksiyonun DOP sınıfı: tahsis edilen özel alan, kamu kesintisi ya da "
                                  "düzenleme sahası dışında kalan alan. Değiştirmek için tıklayın.")
            self.tbl_rules.setItem(r_idx, 2, item_sinif)

            # 3-5. İstihdam varsayılanları
            item_emp = QTableWidgetItem("Dahil" if emp_inc else "Hariç")
            item_emp.setFlags(item_emp.flags() | _ITEM_USER_CHECKABLE)
            item_emp.setCheckState(_CHECKED if emp_inc else _UNCHECKED)
            self.tbl_rules.setItem(r_idx, 3, item_emp)

            item_std = QTableWidgetItem(std_m2_str)
            self.tbl_rules.setItem(r_idx, 4, item_std)

            item_eff = QTableWidgetItem(eff_str)
            self.tbl_rules.setItem(r_idx, 5, item_eff)

            # 6-8. Yolculuk varsayılanları
            item_arac = QTableWidgetItem("Dahil" if tr_arac else "Hariç")
            item_arac.setFlags(item_arac.flags() | _ITEM_USER_CHECKABLE)
            item_arac.setCheckState(_CHECKED if tr_arac else _UNCHECKED)
            self.tbl_rules.setItem(r_idx, 6, item_arac)

            item_yaya = QTableWidgetItem("Dahil" if tr_yaya else "Hariç")
            item_yaya.setFlags(item_yaya.flags() | _ITEM_USER_CHECKABLE)
            item_yaya.setCheckState(_CHECKED if tr_yaya else _UNCHECKED)
            self.tbl_rules.setItem(r_idx, 7, item_yaya)

            item_r_arac = QTableWidgetItem(r_arac_str)
            self.tbl_rules.setItem(r_idx, 8, item_r_arac)

            item_r_yaya = QTableWidgetItem(r_yaya_str)
            self.tbl_rules.setItem(r_idx, 9, item_r_yaya)

        self.tbl_rules.blockSignals(False)

    def _on_rules_table_item_changed(self, item: QTableWidgetItem):
        """Kullanıcı kurallar tablosunda onay kutusunu ya da DOP sınıfını değiştirdiğinde ilgili hücreleri eşler."""
        col = item.column()
        row = item.row()

        if col == 1:  # DOP İçi (Dahil)?
            is_checked = (item.checkState() == _CHECKED)
            self.tbl_rules.blockSignals(True)
            item.setText("DOP içi" if is_checked else "DOP dışı")
            c_item = self.tbl_rules.item(row, 2)
            if c_item is not None:
                mevcut = _dop_sinifi_indeksi(c_item)
                if not is_checked:
                    yeni = 2  # nDOP - DOP Dışı (Hariç)
                elif mevcut == 2:
                    f_item = self.tbl_rules.item(row, 0)
                    fonk = f_item.text().strip() if f_item else ""
                    _, _, def_turu = get_default_dop_rule(fonk)
                    yeni = 0 if "ÖZEL" in def_turu.upper() else 1
                else:
                    yeni = mevcut
                c_item.setText(DOP_SINIFI_SECENEKLERI[yeni])
                c_item.setData(Qt.ItemDataRole.UserRole, yeni)
            self.tbl_rules.blockSignals(False)

        elif col == 2:  # DOP sınıfı (delegate üzerinden değiştirildi)
            self._on_dop_combo_changed(row, _dop_sinifi_indeksi(item))

        elif col == 3:  # İstihdam Dahil?
            self.tbl_rules.blockSignals(True)
            item.setText("Dahil" if item.checkState() == _CHECKED else "Hariç")
            self.tbl_rules.blockSignals(False)

        elif col == 6:  # Araç Dahil?
            self.tbl_rules.blockSignals(True)
            item.setText("Dahil" if item.checkState() == _CHECKED else "Hariç")
            self.tbl_rules.blockSignals(False)

        elif col == 7:  # Yaya Dahil?
            self.tbl_rules.blockSignals(True)
            item.setText("Dahil" if item.checkState() == _CHECKED else "Hariç")
            self.tbl_rules.blockSignals(False)

    def _on_dop_combo_changed(self, row: int, index: int):
        """DOP Türü açılır kutusu değiştiğinde DOP İçi (Dahil)? onay kutusunu senkronize eder."""
        item_dop = self.tbl_rules.item(row, 1)
        if not item_dop:
            return
        self.tbl_rules.blockSignals(True)
        if index == 2:  # nDOP - DOP Dışı (Hariç)
            item_dop.setCheckState(_UNCHECKED)
            item_dop.setText("DOP dışı")
        else:
            item_dop.setCheckState(_CHECKED)
            item_dop.setText("DOP içi")
        self.tbl_rules.blockSignals(False)

    def _reset_rules_to_defaults(self):
        """Kurallar tablosunu sıfırlayıp katmandan varsayılanlarla yeniden doldurur."""
        self._load_rules_table_from_layer(preserve_custom=False)

    def _get_rules_config(self) -> dict | None:
        """Kullanıcının kurallar tablosundaki seçimlerini dict olarak çıkarır."""
        if not self.box_rules.isChecked() or self.tbl_rules.rowCount() == 0:
            return None

        dop_rules = {}
        emp_rules = {}
        trip_rules = {}

        for r in range(self.tbl_rules.rowCount()):
            f_item = self.tbl_rules.item(r, 0)
            if not f_item:
                continue
            fonk = f_item.text().strip()
            fn = norm_tr(fonk)

            # 1. DOP Kuralı (DOP İçi vs nDOP / Harice Ayrılan)
            dop_item = self.tbl_rules.item(r, 1)
            inc_dop = (dop_item.checkState() == _CHECKED) if dop_item else True
            c_item = self.tbl_rules.item(r, 2)
            if c_item is not None:
                c_idx = _dop_sinifi_indeksi(c_item)
                if c_idx == 0:
                    dop_durumu_val = "DOP İÇİ"
                    dop_turu_val = "DOP İÇİ - ÖZEL (TAHSİS)"
                elif c_idx == 1:
                    dop_durumu_val = "DOP İÇİ"
                    dop_turu_val = "DOP İÇİ - KAMU (KESİNTİ)"
                else:
                    dop_durumu_val = "DOP DIŞI"
                    dop_turu_val = "DOP DIŞI (HARİÇ)"
                    inc_dop = False
            else:
                dop_durumu_val = "DOP İÇİ" if inc_dop else "DOP DIŞI"
                dop_turu_val = "DOP İÇİ - ÖZEL (TAHSİS)" if inc_dop else "DOP DIŞI (HARİÇ)"

            if not inc_dop:
                dop_durumu_val = "DOP DIŞI"
                dop_turu_val = "DOP DIŞI (HARİÇ)"

            dop_rules[fn] = {
                "include": inc_dop,
                "dop_durumu": dop_durumu_val,
                "dop_turu": dop_turu_val
            }

            # 2. İstihdam Kuralı
            emp_item = self.tbl_rules.item(r, 3)
            inc_emp = (emp_item.checkState() == _CHECKED) if emp_item else True
            try:
                std_m2 = float(self.tbl_rules.item(r, 4).text().strip().replace(",", "."))
            except (ValueError, AttributeError):
                std_m2 = 50.0
            try:
                eff = float(self.tbl_rules.item(r, 5).text().strip().replace(",", "."))
            except (ValueError, AttributeError):
                eff = 0.5

            emp_rules[fn] = {"include": inc_emp, "m2_per_worker": std_m2, "eff": eff}

            # 3. Yolculuk Kuralı
            arac_item = self.tbl_rules.item(r, 6)
            yaya_item = self.tbl_rules.item(r, 7)
            inc_arac = (arac_item.checkState() == _CHECKED) if arac_item else True
            inc_yaya = (yaya_item.checkState() == _CHECKED) if yaya_item else True
            try:
                r_arac = float(self.tbl_rules.item(r, 8).text().strip().replace(",", "."))
            except (ValueError, AttributeError):
                r_arac = 1.0
            try:
                r_yaya = float(self.tbl_rules.item(r, 9).text().strip().replace(",", "."))
            except (ValueError, AttributeError):
                r_yaya = 2.0

            trip_rules[fn] = {
                "include_arac": inc_arac,
                "include_yaya": inc_yaya,
                "rate_arac": r_arac,
                "rate_yaya": r_yaya
            }

        return {"dop": dop_rules, "employment": emp_rules, "trips": trip_rules}

    def _populate_table(self, tbl: QTableWidget, headers: list[str], rows: list[list]):
        """QTableWidget tablosunu verilen başlık ve satırlarla doldurur."""
        tbl.clear()
        tbl.setColumnCount(len(headers))
        tbl.setRowCount(len(rows))
        tbl.setHorizontalHeaderLabels(headers)
        for r_idx, row in enumerate(rows):
            for c_idx, val in enumerate(row):
                item = QTableWidgetItem(str(val))
                tbl.setItem(r_idx, c_idx, item)
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        tbl.horizontalHeader().setStretchLastSection(True)

    # -----------------------------------------------------------------
    # NİP: kıyaslama ön ayarı, DOP satırları (tek kaynak), analiz
    # -----------------------------------------------------------------
    def _kiyas_referanslari(self) -> dict:
        """Seçili kıyaslama ön ayarının satırları (Tire yalnızca örnek)."""
        key = self.cmb_kiyas_preset.currentData() if hasattr(self, "cmb_kiyas_preset") else "yok"
        if key in (None, "yok"):
            return {}
        try:
            from .core.tire_constants import NUFUS_KIYAS_ONAYARLARI
            return dict(NUFUS_KIYAS_ONAYARLARI.get(key) or {})
        except ImportError:
            from .core.tire_constants import TIRE_POPULATION_BENCHMARKS
            return dict(TIRE_POPULATION_BENCHMARKS) if key == "tire" else {}

    @staticmethod
    def _fmt_pop(value) -> str:
        if isinstance(value, (int, float)):
            return sayi(value)
        return str(value)

    def _fill_benchmark_table(self, *_args, kiyaslama: list | None = None):
        """Kıyaslama tablosunu ön ayardan ya da analiz özetindeki 'kiyaslama' listesinden doldurur."""
        if kiyaslama is None:
            kiyaslama = [dict(v) for v in self._kiyas_referanslari().values()]
        self.tbl_benchmark.setRowCount(len(kiyaslama))
        for r, row in enumerate(kiyaslama):
            for c, key in enumerate(("kapsam", "merkez", "ilce")):
                item = QTableWidgetItem(self._fmt_pop(row.get(key, "-")))
                item.setToolTip(str(row.get("kaynak", "")))
                self.tbl_benchmark.setItem(r, c, item)
        key = self.cmb_kiyas_preset.currentData()
        if key == "tire":
            self.lbl_bench_note.setText(
                "Örnek veri: Tire (İzmir); 1997 planı (1990 DİE), 2015 ve 2025 TÜİK ADNKS. 6360 sayılı "
                "Kanun sonrası kentsel merkez, yerleşik lekedeki mahallelerin toplamıdır. Kendi yerleşmeniz "
                "için kıyas verisi yoksa “Kıyas verisi yok” seçin.")
        else:
            self.lbl_bench_note.setText("Kıyas için hazır veri seçilmedi; analizden sonra hesaplanan "
                                        "NİP nüfusu burada görünür.")

    @staticmethod
    def _dop_rows(dop: dict) -> list[tuple]:
        """DOP ve kamu-özel dengesi satırları: (parametre, alan_m2, alan_ha, oran_yuzde, açıklama).

        Tablo, katman, Excel ve rapor bu tek listeden yazılır. Plan onama sınırı
        yoksa DOP oranı tahminidir ve öyle adlandırılır.
        """
        from .core.arayuz import sayi
        p_m2 = dop["toplam_plan_alani_m2"]
        e_m2 = dop["dop_esas_alan_m2"]
        tahmini = bool(dop.get("tahmini"))
        sinir_aciklama = ("Plan Onama Sınırına Göre" if dop.get("sinir_katmani_kullanildi")
                          else "İmar Adaları Toplamı Esas Alındı")
        yol_aciklama = yol_alani_aciklamasi(dop)
        rows = [
            ("Plan Onama Sınırı / Toplam Alan", p_m2, dop["toplam_plan_alani_ha"], 100.0, sinir_aciklama),
            ("İmar Adaları (Kullanım Poligonları)", dop["adalar_toplam_m2"], dop["adalar_toplam_ha"],
             round(dop["adalar_toplam_m2"] / max(1, p_m2) * 100.0, 2), "Plan Fonksiyon Blokları"),
            ("Net Yol ve Ulaşım Ağı Alanı", dop["hesaplanan_yol_m2"], dop["hesaplanan_yol_ha"],
             dop["yol_orani_yuzde"], yol_aciklama),
            ("DOP Dışı Alanlar (Harice Ayrılan)", dop["dop_disi_alan_m2"], round(dop["dop_disi_alan_m2"] / 10000.0, 2),
             round(dop["dop_disi_alan_m2"] / max(1, p_m2) * 100.0, 2), "Orman, Tarım, Su, Kumsal vb."),
            ("Düzenleme Sahası (DOP Esas Alan)", e_m2, round(e_m2 / 10000.0, 2),
             round(e_m2 / max(1, p_m2) * 100.0, 2), "Düzenlemeye Giren Net Saha"),
            ("Toplam Özel Mülkiyet (Tahsis)", dop["toplam_ozel_tahsis_m2"], round(dop["toplam_ozel_tahsis_m2"] / 10000.0, 2),
             round(dop["toplam_ozel_tahsis_m2"] / max(1, e_m2) * 100.0, 2),
             "Konut, ticaret, sanayi, MİA, terminal, yükseköğretim vb. (kamu kesintisi dışı)"),
            ("Kamu Poligon Donatıları", dop["kamu_poligonlar_m2"], round(dop["kamu_poligonlar_m2"] / 10000.0, 2),
             round(dop["kamu_poligonlar_m2"] / max(1, e_m2) * 100.0, 2), "Eğitim, Sağlık, Yeşil vb."),
            ("Toplam Kamu Kesintisi (Donatı + Yol)", dop["toplam_kamu_kesinti_m2"],
             round(dop["toplam_kamu_kesinti_m2"] / 10000.0, 2), dop["dop_orani"], "Donatılar + Yol Ağı"),
            ("Kamu / Özel Mülkiyet Oranı", 0.0, 0.0, dop.get("kamu_ozel_orani", 0.0), "Kamu Kesintisi / Özel Tahsis"),
            ("TAHMİNİ DOP ORANI (%)" if tahmini else "HESAPLANAN DOP ORANI (%)", 0.0, 0.0,
             dop["dop_orani"], dop.get("dop_uygunluk", "")),
        ]
        f_m2 = dop.get("fonksiyonsuz_alan_m2") or 0.0
        if f_m2 > 0:  # DOP Dışı satırının altında: esas alandan düşülen ikinci kalem
            rows.insert(4, ("Fonksiyonsuz Adalar (Hesap Dışı)", f_m2, round(f_m2 / 10000.0, 2),
                            round(f_m2 / max(1, p_m2) * 100.0, 2), "Fonksiyon verilmedi; DOP esas alanından düşüldü"))
        if dop.get("ortalama_yol_genisligi_m"):
            rows.insert(3, ("Ortalama Fiili Yol Genişliği (m)", 0.0, 0.0, dop["ortalama_yol_genisligi_m"],
                            f"{sayi(dop.get('yol_agi_uzunlugu_km') or 0, 2)} km Yol Ağı / Yol Alanı"))
        # Çizilmiş platformun parçaları yol satırının hemen altında
        rows[3:3] = yol_kirilim_satirlari(dop, dop.get("nufus_ust") or 0)
        return rows

    def _dop_tone(self, dop: dict) -> str | None:
        """Yasal sınır renklendirmesi: tahminde ve adalar sınırdan büyükken renk yok (None)."""
        if dop.get("tahmini") or dop.get("sinir_asimi"):
            return None
        limit = float(dop.get("yasal_sinir", 45.0) or 45.0)
        return "ok" if dop["dop_orani"] <= limit else "bad"

    def _populate_dop_table(self, dop: dict):
        """DOP ve Kamu-Özel Dengesi Tablosunu oluşturur ve biçimlendirir."""
        from .core.arayuz import sayi, yuzde
        headers = ["Gösterge", "Alan (m²)", "Alan (ha)", "Oran", "Açıklama ve yasal durum"]
        rows = []
        for name, m2, ha, pct, note in self._dop_rows(dop):
            rows.append([name, f"{sayi(m2)} m²" if m2 else "-", f"{sayi(ha, 2)} ha" if ha else "-",
                         yuzde(pct), note])
        self._populate_table(self.tbl_dop, headers, rows)
        bold_font = QFont()
        bold_font.setBold(True)
        tone = self._dop_tone(dop)
        last_idx = len(rows) - 1
        for col in range(5):
            it = self.tbl_dop.item(last_idx, col)
            if it:
                it.setFont(bold_font)
                if tone:
                    it.setForeground(QColor(self._c[tone]))

    def _populate_kk_table(self, kk_list: list):
        """Kent Karakteri Tablosunu oluşturur."""
        from .core.arayuz import sayi
        headers = ["Plan fonksiyonu", "Toplam alan (m²)", "Alt nüfus (m²/kişi)", "Üst nüfus (m²/kişi)",
                   "Hedef nüfus (m²/kişi)"]
        rows = []
        for it in kk_list:
            rows.append([
                it["fonksiyon"],
                f"{sayi(it['toplam_m2'])} m²",
                f"{sayi(it['alt_nufus_m2_kisi'], 2)} m²/k",
                f"{sayi(it['ust_nufus_m2_kisi'], 2)} m²/k",
                f"{sayi(it['proj_nufus_m2_kisi'], 2)} m²/k" if it["proj_nufus_m2_kisi"] is not None else "-"
            ])
        self._populate_table(self.tbl_kent_karakter, headers, rows)

    def _populate_ek2_table(self, ek2_list: list):
        """MPYY Ek-2 Donatı Dengesi Tablosu: hedef (projeksiyon) nüfusuna ve planın üst nüfusuna göre."""
        from .core.arayuz import sayi
        headers = ["Donatı grubu", "Mevcut alan", "Ek-2 standardı", "Hedef nüfusa göre", "Durum (hedef)",
                   "Üst nüfusa göre", "Durum (üst)"]
        rows = []
        for ek in ek2_list:
            rows.append([
                ek["kategori_adi"],
                f"{sayi(ek['toplam_m2'])} m²",
                f"{sayi(ek['standart_m2'], 2)} m²/k",
                f"{sayi(ek['kb_proj'], 2)} m²/k" if ek["kb_proj"] is not None else "-",
                ek["durum_proj"],
                f"{sayi(ek['kb_ust'], 2)} m²/k",
                ek["durum_ust"]
            ])
        self._populate_table(self.tbl_ek2, headers, rows)
        font = QFont()
        font.setBold(True)
        for r_idx, ek in enumerate(ek2_list):
            for col, durum in ((4, ek["durum_proj"]), (6, ek["durum_ust"])):
                it = self.tbl_ek2.item(r_idx, col)
                if it and durum in ("YETERLİ", "YETERSİZ"):
                    it.setForeground(QColor(self._c["ok"] if durum == "YETERLİ" else self._c["bad"]))
                    it.setFont(font)

    def _populate_fd_table(self, fd_list: list):
        """Detaylı Fonksiyon Dağılım Tablosunu oluşturur."""
        from .core.arayuz import sayi, yuzde
        headers = ["Plan fonksiyonu", "DOP durumu", "DOP sınıfı", "Adet", "Alan (ha)", "Kişi başı (m²)", "Plan payı"]
        rows = []
        for fd in fd_list:
            rows.append([
                fd["fonksiyon"],
                fd["dop_durumu"],
                fd["dop_turu"],
                sayi(fd["adet"]),
                f"{sayi(fd['alan_ha'], 2)} ha",
                f"{sayi(fd['kisi_basi_m2'], 2)} m²/k",
                yuzde(fd['tum_plan_yuzdesi'])
            ])
        self._populate_table(self.tbl_fonk_dagilim, headers, rows)

    def _nip_katmanlari_ekle(self, grup_adi: str, katmanlar: list) -> None:
        """Analiz çıktıları: aynı adlı önceki çıktının yerine geçer (her koşu katman çoğaltmaz); ilk koşuda
        katmanlar "PLN3113 ... Analiz Çıktıları" grubuna girer."""
        from .core.arayuz import katman_ekle
        proje = QgsProject.instance()
        kok = proje.layerTreeRoot()
        grup = kok.findGroup(grup_adi)
        for katman in katmanlar:
            if proje.mapLayersByName(katman.name()):
                katman_ekle(katman, degistir=True)
                continue
            if grup is None:
                grup = kok.insertGroup(0, grup_adi)
            proje.addMapLayer(katman, False)
            grup.addLayer(katman)

    def _yesil_gostergesi(self, summary: dict) -> None:
        """Karar K2: Ek-2 açık ve yeşil alan standardının (10 m²/kişi) planın üst nüfusuna göre karşılanma
        oranı. %100 standart karşılanıyor demektir; çubuk %100'de durur, fazlası Ek-2 tablosundadır."""
        from .core.arayuz import sayi, yuzde
        yesil = next((r for r in summary.get("ek2_rapor", []) if r["kategori_id"] == "YESIL_ALAN"), None)
        gerekli = (yesil or {}).get("gerekli_ust") or 0.0
        if not yesil or gerekli <= 0:
            self.bar_yesil.setValue(0)
            self.bar_yesil.setStyleSheet(chunk_css("subtle"))
            self.lbl_yesil_badge.setText("-")
            self.lbl_yesil_badge.setToolTip("Planda konut nüfusu yok: açık ve yeşil alan ihtiyacı hesaplanmadı.")
            self.lbl_yesil_badge.setStyleSheet(chip_css())
            return
        oran = yesil["toplam_m2"] / gerekli * 100.0
        gosterilen = min(100.0, oran)
        self.bar_yesil.setValue(int(gosterilen))
        yeterli = oran >= 100.0 - 1e-9
        self.bar_yesil.setStyleSheet(chunk_css("ok" if yeterli else "warn"))
        self.lbl_yesil_badge.setText(f"{yuzde(gosterilen, 0)} {'YETERLİ' if yeterli else 'EKSİK'}")
        self.lbl_yesil_badge.setStyleSheet(chip_css("ok" if yeterli else "warn"))
        self.lbl_yesil_badge.setToolTip(
            f"Mevcut açık ve yeşil alan {sayi(yesil['toplam_m2'])} m², gerekli {sayi(gerekli)} m² "
            f"({sayi(yesil['standart_m2'], 2)} m²/kişi x {sayi(summary.get('toplam_ust_nufus', 0))} kişi).")

    def _run_nip_analysis(self):
        from .core.arayuz import hata_goster, sayi, yuzde
        from .core.nip_calculator import ASGARI_TANINAN_PAY, FonksiyonSutunuHatasi, ic_yol_orani, plan_yolortasi
        from .core.nip_workspace import MPYY_TYPE_PROPERTY
        layer = self.cmb_nip_layer.currentLayer()
        fonk_col = self.cmb_fonk_field.currentText()
        proj_nufus = self.spn_proj_nufus.value()

        sec_col_text = self.cmb_secondary_fonk_field.currentText() if hasattr(self, 'cmb_secondary_fonk_field') else ""
        secondary_fonk_col = sec_col_text if sec_col_text and not sec_col_text.startswith("<") else None

        mode_idx = self.cmb_analysis_mode.currentIndex() if hasattr(self, 'cmb_analysis_mode') else 0
        analysis_mode = "TUCBS" if mode_idx == 1 else "NIP"
        mode_title = "Fiziki Mevcut Durum (TUCBS)" if analysis_mode == "TUCBS" else "1/5000 NİP"

        if not layer or not isinstance(layer, QgsVectorLayer):
            QMessageBox.warning(self, "NİP & DOP", "Analiz katmanını seçin.")
            return
        if not fonk_col:
            QMessageBox.warning(self, "NİP & DOP", "Fonksiyon sütununu seçin: plan fonksiyonlarının (ya da TUCBS "
                                                   "sınıflarının) yazılı olduğu sütun.")
            return
        sinir_layer = self.cmb_sinir_layer.currentLayer()
        if isinstance(sinir_layer, QgsVectorLayer) and sinir_layer.id() == layer.id():
            QMessageBox.warning(self, "NİP & DOP", "Plan onama sınırı olarak analiz katmanı seçili. Plan onama "
                                                   "sınırı poligonunu seçin ya da kutuyu boş bırakın.")
            return

        self.btn_run_nip.setEnabled(False)
        self.txt_nip_results.clear()
        self.txt_nip_results.append(f"<i>{mode_title} analizi hesaplanıyor…</i>")

        try:
            project = QgsProject.instance()
            context = project.transformContext()
            # Alan ve uzunluklar her zaman elipsoit üzerinde ölçülür (proje elipsoidi 'NONE' olsa da).
            da, _ellipsoid, _fixed = build_distance_area(layer.crs(), context, project.ellipsoid())

            # Plan onama sınırı ve yol aksları ada katmanının KRS'sine dönüştürülür.
            yol_layer = self.cmb_yol_layer.currentLayer()
            yol_layer = yol_layer if isinstance(yol_layer, QgsVectorLayer) else None
            sinir_geom, yol_uzunlugu_m, input_warnings = prepare_boundary_and_roads(
                layer.crs(), context, da,
                sinir_layer=sinir_layer if isinstance(sinir_layer, QgsVectorLayer) else None,
                yol_layer=yol_layer,
            )
            input_warnings = list(input_warnings)
            # Brüt yapı alanı: çizilmiş yolların iç yol (ikinci derece) payı aksların tip ve genişliğinden.
            # Yol aksı kutusu boşsa planın kendi Yolorta'sı (birleşik şemada çizgi katmanı) kullanılır.
            oran, tipsiz = ic_yol_orani(yol_layer or plan_yolortasi(layer, project))
            if tipsiz:
                input_warnings.append(f"{tipsiz} yol aksının tipi boş; ikinci derece (iç yol) sayıldı.")

            sinir_modu = "clip"
            if hasattr(self, 'cmb_sinir_modu'):
                cur_data = self.cmb_sinir_modu.currentData()
                if cur_data:
                    sinir_modu = str(cur_data)

            rules_config = self._get_rules_config()

            # Otomatik duplike kontrolü ve geometri temizliği
            feats, clean_stats = GeometryCleanerEngine.clean_layer(layer)
            if clean_stats["duplike_elenen"] > 0:
                self.txt_nip_results.append(
                    f"<p style='color:{self._c['warn']};'><i>Katmanda {sayi(clean_stats['duplike_elenen'])} "
                    f"kopya poligon ayıklandı; hesap {sayi(clean_stats['temiz_cikan'])} tekil ada üzerinden "
                    "yapıldı.</i></p>")

            yol_alani_m2 = 0.0
            yol_kirilim = {}
            yol_poligon_layer = self.cmb_yol_poligon_layer.currentLayer()
            if isinstance(yol_poligon_layer, QgsVectorLayer) and yol_poligon_layer.id() != layer.id():
                yol_alani_m2, _adet, yol_uyarilari = measure_road_polygons(
                    yol_poligon_layer, layer.crs(), context, da, sinir_geom, kirilim=yol_kirilim)
                input_warnings += yol_uyarilari

            try:
                parsed_items, summary = NipCalculatorEngine.calculate(
                    feats, layer.fields(), fonk_col, proj_nufus or None, da,
                    sinir_geom=sinir_geom,
                    sinir_modu=sinir_modu,
                    yol_uzunlugu_m=yol_uzunlugu_m,
                    rules_config=rules_config,
                    secondary_fonk_col=secondary_fonk_col,
                    analysis_mode=analysis_mode,
                    kirsal_nufus=self.spn_kirsal_nufus.value(),
                    kiyas_referanslari=self._kiyas_referanslari(),
                    yol_alani_m2=yol_alani_m2,
                    yol_kirilim_m2=yol_kirilim,
                    ek2_nufus=self._ilce_hesap_degeri(),
                    ic_yol_orani=oran,
                    katman_turu=layer.customProperty(MPYY_TYPE_PROPERTY),
                    asgari_taninan_pay=ASGARI_TANINAN_PAY,
                )
            except FonksiyonSutunuHatasi as exc:
                self.txt_nip_results.setPlainText(str(exc))
                QMessageBox.warning(self, "NİP & DOP", str(exc))
                return
            warnings = input_warnings + [str(w) for w in summary.get("uyarilar", [])]

            # 4. Ana Poligon Analiz Katmanı
            uri = f"MultiPolygon?crs={layer.crs().authid()}"
            out_layer = QgsVectorLayer(uri, f"{layer.name()}_{analysis_mode}_ANALIZ", "memory")
            out_prov = out_layer.dataProvider()

            out_fields = QgsFields(layer.fields())
            out_fields.append(QgsField('AlanHa', FIELD_DOUBLE))
            out_fields.append(QgsField('ALT_SNR', FIELD_DOUBLE))
            out_fields.append(QgsField('UST_SNR', FIELD_DOUBLE))
            out_fields.append(QgsField('ALT_NUFUS', FIELD_DOUBLE))
            out_fields.append(QgsField('UST_NUFUS', FIELD_DOUBLE))
            out_fields.append(QgsField('k_m2_ALT_NUFUS', FIELD_DOUBLE))
            out_fields.append(QgsField('k_m2_UST_NUFUS', FIELD_DOUBLE))
            out_fields.append(QgsField('T_ISTIHDAM', FIELD_INT))
            out_fields.append(QgsField('GUNLUK_ARAC', FIELD_DOUBLE))
            out_fields.append(QgsField('GUNLUK_YAYA', FIELD_DOUBLE))
            out_fields.append(QgsField('DOP_DURUMU', FIELD_STRING))
            out_fields.append(QgsField('DOP_TURU', FIELD_STRING))
            out_fields.append(QgsField('DONATI_KATEGORI', FIELD_STRING))
            out_fields.append(QgsField('BRUT_HA', FIELD_DOUBLE))

            out_prov.addAttributes(out_fields)
            out_layer.updateFields()

            new_feats = []
            for it in parsed_items:
                feat = it["feat"]
                nf = QgsFeature(out_fields)
                nf.setGeometry(it["geom"])
                attrs = feat.attributes()
                attrs.extend([
                    round(it["alan_ha"], 4),
                    it["alt_snr"] if it["alt_snr"] is not None else 0.0,
                    it["ust_snr"] if it["ust_snr"] is not None else 0.0,
                    it["alt_nufus"],
                    it["ust_nufus"],
                    it["km2_alt_nufus"] if it["km2_alt_nufus"] is not None else NULL,
                    it["km2_ust_nufus"] if it["km2_ust_nufus"] is not None else NULL,
                    it["istihdam"],
                    it["gunluk_arac"],
                    it["gunluk_yaya"],
                    it["dop_durumu"],
                    it["dop_turu"],
                    it["donati_kategori"] or "",
                    round(it["brut_m2"] / 10000.0, 4) if it.get("brut_m2") else NULL,
                ])
                nf.setAttributes(attrs)
                new_feats.append(nf)

            out_prov.addFeatures(new_feats)
            out_layer.updateExtents()
            self._apply_nip_styling(out_layer)

            # 5. DOP ve Kamu-Özel Dengesi Tablosu Katmanı (NoGeometry)
            tbl_dop_layer = QgsVectorLayer("None", f"PLN3113_{analysis_mode}_2_DOP_ve_Kamu_Ozel_Dengesi", "memory")
            tbl_dop_pr = tbl_dop_layer.dataProvider()
            tbl_dop_pr.addAttributes([
                QgsField('parametre', FIELD_STRING),
                QgsField('alan_m2', FIELD_DOUBLE),
                QgsField('alan_ha', FIELD_DOUBLE),
                QgsField('oran_yuzde', FIELD_DOUBLE),
                QgsField('aciklama', FIELD_STRING)
            ])
            tbl_dop_layer.updateFields()

            dop = summary["dop_ozet"]
            dop_rows = self._dop_rows(dop)
            dop_feats = []
            for r in dop_rows:
                df = QgsFeature(tbl_dop_layer.fields())
                df.setAttributes(list(r))
                dop_feats.append(df)
            tbl_dop_pr.addFeatures(dop_feats)

            # 6. Kent Karakteri Tablosu Katmanı (NoGeometry)
            tbl_kk_layer = QgsVectorLayer("None", f"PLN3113_{analysis_mode}_3_Kent_Karakter_Tablosu", "memory")
            tbl_kk_pr = tbl_kk_layer.dataProvider()
            tbl_kk_pr.addAttributes([
                QgsField('nip_fonksiyon', FIELD_STRING),
                QgsField('toplam_m2', FIELD_DOUBLE),
                QgsField('alt_nufus_m2_kisi', FIELD_DOUBLE),
                QgsField('ust_nufus_m2_kisi', FIELD_DOUBLE),
                QgsField('proj_nufus_m2_kisi', FIELD_DOUBLE)
            ])
            tbl_kk_layer.updateFields()
            kk_feats = []
            for kk in summary["kent_karakter"]:
                kf = QgsFeature(tbl_kk_layer.fields())
                kf.setAttributes([kk["fonksiyon"], kk["toplam_m2"], kk["alt_nufus_m2_kisi"], kk["ust_nufus_m2_kisi"],
                                  kk["proj_nufus_m2_kisi"] if kk["proj_nufus_m2_kisi"] is not None else NULL])
                kk_feats.append(kf)
            tbl_kk_pr.addFeatures(kk_feats)

            # 7. MPYY Ek-2 Donatı Tablosu Katmanı (NoGeometry)
            tbl_ek2_layer = QgsVectorLayer("None", f"PLN3113_{analysis_mode}_4_Ek2_Donati_Dengesi", "memory")
            tbl_ek2_pr = tbl_ek2_layer.dataProvider()
            tbl_ek2_pr.addAttributes([
                QgsField('donati_turu', FIELD_STRING),
                QgsField('toplam_m2', FIELD_DOUBLE),
                QgsField('mpyy_standart_m2', FIELD_DOUBLE),
                QgsField('mevcut_m2_alt_nufus', FIELD_DOUBLE),
                QgsField('mevcut_m2_ust_nufus', FIELD_DOUBLE),
                QgsField('durum_ust_nufus', FIELD_STRING),
                QgsField('mevcut_m2_hedef_nufus', FIELD_DOUBLE),
                QgsField('durum_hedef_nufus', FIELD_STRING),
            ])
            tbl_ek2_layer.updateFields()
            ek2_feats = []
            for ek in summary["ek2_rapor"]:
                ef = QgsFeature(tbl_ek2_layer.fields())
                ef.setAttributes([ek["kategori_adi"], ek["toplam_m2"], ek["standart_m2"], ek["kb_alt"], ek["kb_ust"],
                                  ek["durum_ust"], ek["kb_proj"] if ek["kb_proj"] is not None else NULL,
                                  ek["durum_proj"]])
                ek2_feats.append(ef)
            tbl_ek2_pr.addFeatures(ek2_feats)

            # 8. Detaylı Fonksiyon Dağılım Tablosu Katmanı (NoGeometry)
            tbl_fd_layer = QgsVectorLayer("None", f"PLN3113_{analysis_mode}_5_Fonksiyon_Dagilim_Tablosu", "memory")
            tbl_fd_pr = tbl_fd_layer.dataProvider()
            tbl_fd_pr.addAttributes([
                QgsField('nip_fonksiyon', FIELD_STRING),
                QgsField('dop_durumu', FIELD_STRING),
                QgsField('alan_turu', FIELD_STRING),
                QgsField('adet', FIELD_INT),
                QgsField('alan_m2', FIELD_DOUBLE),
                QgsField('alan_ha', FIELD_DOUBLE),
                QgsField('kisi_basi_m2', FIELD_DOUBLE),
                QgsField('tum_plan_yuzdesi', FIELD_DOUBLE),
                QgsField('dop_ici_yuzde', FIELD_DOUBLE)
            ])
            tbl_fd_layer.updateFields()
            fd_feats = []
            for fd in summary["fonksiyon_dagilim"]:
                ff = QgsFeature(tbl_fd_layer.fields())
                ff.setAttributes([
                    fd["fonksiyon"], fd["dop_durumu"], fd["dop_turu"], fd["adet"],
                    fd["alan_m2"], fd["alan_ha"], fd["kisi_basi_m2"], fd["tum_plan_yuzdesi"], fd["dop_ici_yuzde"]
                ])
                fd_feats.append(ff)
            tbl_fd_pr.addFeatures(fd_feats)

            # Katmanlar: önceki koşunun aynı adlı çıktılarının yerine (çoğalmaz)
            self._nip_katmanlari_ekle(f"PLN3113 {mode_title} Analiz Çıktıları ({layer.name()})",
                                      [out_layer, tbl_dop_layer, tbl_kk_layer, tbl_ek2_layer, tbl_fd_layer])

            # DockWidget Tablolarını Doldur
            self._populate_dop_table(dop)
            self._populate_kk_table(summary["kent_karakter"])
            self._populate_ek2_table(summary["ek2_rapor"])
            self._populate_fd_table(summary["fonksiyon_dagilim"])

            alt_str = sayi(summary['toplam_alt_nufus'])
            ust_str = sayi(summary['toplam_ust_nufus'])

            # Kıyaslama tablosu: özetteki liste (ön ayar + hesaplanan satır)
            self._fill_benchmark_table(kiyaslama=summary.get("kiyaslama") or [])

            self._last_nip_html = self._nip_report_html(summary, dop_rows, mode_title, warnings)
            self.txt_nip_results.setHtml(self._last_nip_html)

            # Durumu Sakla ve Dışa Aktarmayı Etkinleştir
            self._last_nip_summary = summary
            self._last_nip_items = parsed_items
            self._last_nip_sinir_geom = sinir_geom
            self._last_nip_crs = layer.crs()
            self._last_nip_out_layer = out_layer
            self._last_nip_warnings = warnings
            self.btn_export_csv.setEnabled(True)
            self.btn_export_html.setEnabled(True)
            self.btn_open_dashboard.setEnabled(True)
            self.btn_style_density.setEnabled(True)
            self.btn_style_mpyy.setEnabled(True)
            self.wdg_nip_sonuc.setVisible(True)

            # Göstergeler
            dop_val = dop.get('dop_orani', 0.0)
            limit = float(dop.get("yasal_sinir", 45.0) or 45.0)
            self.bar_dop.setValue(min(80, max(0, int(round(dop_val)))))
            tone = self._dop_tone(dop)
            if dop.get("sinir_asimi"):
                self.bar_dop.setStyleSheet(chunk_css("subtle"))
                self.lbl_dop_badge.setText(f"{yuzde(dop_val)} GÜVENİLMEZ")
                self.lbl_dop_badge.setToolTip("Adaların toplamı plan onama sınırından büyük: yol alanı ve DOP "
                                              f"oranı güvenilir değil. '{SINIR_KIPLERI[ONERILEN_SINIR_KIPI]}' "
                                              "kipini kullanın.")
                self.lbl_dop_badge.setStyleSheet(chip_css())
            elif tone is None:
                self.bar_dop.setStyleSheet(chunk_css("subtle"))
                self.lbl_dop_badge.setText(f"{yuzde(dop_val)} TAHMİNİ")
                self.lbl_dop_badge.setToolTip("Plan onama sınırı verilmedi: yol alanı tahmin edildi, "
                                              "yasal sınır değerlendirmesi yapılmadı.")
                self.lbl_dop_badge.setStyleSheet(chip_css())
            elif tone == "ok":
                self.bar_dop.setStyleSheet(chunk_css("ok"))
                self.lbl_dop_badge.setText(f"{yuzde(dop_val)} YASAL UYGUN")
                self.lbl_dop_badge.setToolTip("")
                self.lbl_dop_badge.setStyleSheet(chip_css("ok"))
            else:
                self.bar_dop.setStyleSheet(chunk_css("bad"))
                self.lbl_dop_badge.setText(f"{yuzde(dop_val)} AŞIM (+{yuzde(dop_val - limit)})")
                self.lbl_dop_badge.setToolTip("")
                self.lbl_dop_badge.setStyleSheet(chip_css("bad"))

            self._yesil_gostergesi(summary)

            dop_name = "Tahmini DOP oranı" if dop.get("tahmini") else "Hesaplanan DOP oranı"
            warn_text = ("\n\nUyarılar:\n• " + "\n• ".join(warnings)) if warnings else ""
            QMessageBox.information(
                self, f"{mode_title} analizi",
                f"{mode_title} nüfusu: alt sınır {alt_str}, üst sınır {ust_str} kişi.\n\n"
                f"{dop_name}: {yuzde(dop['dop_orani'])} ({dop.get('dop_uygunluk', '')})\n"
                f"Net yol alanı: {sayi(dop['hesaplanan_yol_ha'], 2)} ha ({yuzde(dop['yol_orani_yuzde'])})\n\n"
                f"Analiz katmanı ve dört tablo (DOP, kent karakteri, Ek-2 ve fonksiyon dağılımı) "
                f"'PLN3113 {mode_title} Analiz Çıktıları' grubunda; önceki koşunun çıktılarının yerine geçti.{warn_text}"
            )

        except Exception as e:
            kisa = hata_goster(self, "NİP & DOP", e)
            self.txt_nip_results.append(f"<span style='color:{self._c['bad']};'>{html.escape(kisa)}</span>")
        finally:
            self.btn_run_nip.setEnabled(True)

    # Raporda "hesap dışı kalan" kalemlerinin adları (özetteki anahtarlar ham yazılmaz)
    ELENEN_ETIKETLERI = {"bos_geometri": "boş/geçersiz geometri", "sifir_alan": "sıfır alan",
                         "sinir_disi": "sınır dışı", "fonksiyonu_bos": "fonksiyonu boş (NULL)",
                         "statu": "statü (sınır) nesnesi, arazi kullanımı değil"}

    def _nip_report_html(self, summary: dict, dop_rows: list, mode_title: str, warnings: list) -> str:
        """Dock içindeki ayrıntılı rapor (tema renkleriyle; metinler kaçışlanır)."""
        from .core.arayuz import sayi, yuzde
        c = self._c
        esc = html.escape
        dop = summary["dop_ozet"]
        alt_str, ust_str = sayi(summary['toplam_alt_nufus']), sayi(summary['toplam_ust_nufus'])
        head = f"background:{c['primary']}; color:{c['on_accent']};"
        out = [f"<h3>{esc(mode_title)} analizi</h3>"]

        if warnings:
            items = "".join(f"<li>{esc(str(w))}</li>" for w in warnings)
            out.append(f"<h4>Uyarılar</h4><div style='color:{c['warn']};'><ul>{items}</ul></div>")
        elenen = summary.get("elenen_ada") or {}
        elenen_parts = [f"{sayi(n)} ada {self.ELENEN_ETIKETLERI.get(k, k)}" for k, n in elenen.items() if n]
        if elenen_parts:
            out.append(f"<p style='color:{c['warn']};'>Hesap dışı kalan ya da eksik veri: {esc(', '.join(elenen_parts))}</p>")

        out.append("<h4>Nüfus kıyaslaması</h4>")
        out.append(f"<table border='1' cellpadding='4' style='border-collapse:collapse; width:100%;'>"
                   f"<tr style='{head}'><th>Kapsam</th><th>Kentsel merkez</th><th>İlçe toplamı</th></tr>")
        kiyaslama = summary.get("kiyaslama") or [{"kapsam": f"Hesaplanan {mode_title} nüfusu",
                                                   "merkez": f"{alt_str} - {ust_str}", "ilce": "-"}]
        for row in kiyaslama:
            out.append(f"<tr><td>{esc(str(row.get('kapsam', '')))}</td><td>{esc(self._fmt_pop(row.get('merkez', '-')))}</td>"
                       f"<td>{esc(self._fmt_pop(row.get('ilce', '-')))}</td></tr>")
        out.append("</table>")
        hedef = summary.get("projeksiyon_nufus")
        out.append(f"<p>Hedef (projeksiyon) nüfusu: <b>{sayi(hedef) + ' kişi' if hedef else 'girilmedi'}</b>; "
                   f"Ek-2 nüfus grubu {esc(str(summary.get('ek2_nufus_grubu', '-')))} "
                   f"(ilçe projeksiyon nüfusu {sayi(summary.get('ek2_grup_nufusu') or 0)} kişi).</p>")

        s_stats = summary.get("sinir_filtre_ozet")
        if s_stats and s_stats.get("aktif"):
            mod_names = SINIR_KIPLERI
            elenen_tone = c["bad"] if s_stats.get('sinir_disi_elenen', 0) > 0 else c["ok"]
            out.append(
                f"<h4>Plan onama sınırı</h4><p>"
                f"Kesişim kipi: {esc(str(mod_names.get(s_stats.get('mod'), s_stats.get('mod'))))}<br>"
                f"• Girdi ada: {sayi(s_stats.get('toplam_girdi_ada', 0))}<br>"
                f"• Hesaba alınan: {sayi(s_stats.get('islenen_ada_sayisi', 0))}<br>"
                f"• Tamamı sınır içinde: {sayi(s_stats.get('tamamen_icinde', 0))}<br>"
                f"• Sınırı kesen: {sayi(s_stats.get('kesisen_islenen', 0))}<br>"
                f"• Sınır dışında kalan: <b style='color:{elenen_tone};'>"
                f"{sayi(s_stats.get('sinir_disi_elenen', 0))} ada</b></p>")

        brut = summary.get("brut_yapi") or {}
        out.append(f"<h4>1. Nüfus, alan ve ulaşım</h4>"
                   f"<table border='1' cellpadding='4' style='border-collapse:collapse; width:100%;'>"
                   f"<tr style='{head}'><th>Gösterge</th><th>Alt sınır</th><th>Üst sınır</th></tr>"
                   f"<tr><td><b>Plan nüfusu</b></td><td><b>{alt_str} kişi</b></td><td><b>{ust_str} kişi</b></td></tr>"
                   f"<tr><td><b>Konut alanı</b></td><td colspan='2'>{sayi(summary['toplam_konut_alani_ha'], 2)} ha</td></tr>"
                   f"<tr><td><b>Brüt yapı alanı</b></td><td colspan='2'>{sayi(summary.get('toplam_brut_alani_ha', 0), 2)} ha "
                   f"(yerel donatı {sayi((brut.get('yerel_donati_m2') or 0) / 10000.0, 2)} ha, iç yol ve kavşak "
                   f"{sayi(((brut.get('ic_yol_m2') or 0) + (brut.get('kavsak_m2') or 0)) / 10000.0, 2)} ha payı)</td></tr>"
                   f"<tr><td><b>Tahmini istihdam</b></td><td colspan='2'>{sayi(summary['toplam_istihdam'])} çalışan</td></tr>"
                   f"<tr><td><b>Günlük araç yolculuğu</b></td><td colspan='2'>{sayi(summary['toplam_gunluk_arac'])} araç</td></tr>"
                   f"<tr><td><b>Günlük yaya yolculuğu</b></td><td colspan='2'>{sayi(summary['toplam_gunluk_yaya'])} yaya</td></tr>"
                   f"</table>"
                   f"<p><i>Nüfus = brüt yapı alanı x Ek-1e yoğunluk kademesi (MPYY Ek-1e açıklama 1; Plan Çiz'deki "
                   f"plan bilançosuyla aynı hesap).</i></p>")

        tone = self._dop_tone(dop)
        verdict_style = f"color:{c[tone]}; font-weight:bold;" if tone else "font-weight:bold;"
        out.append(f"<h4>2. Kamu-özel dengesi ve DOP</h4>"
                   f"<table border='1' cellpadding='4' style='border-collapse:collapse; width:100%;'>"
                   f"<tr style='{head}'><th>Gösterge</th><th>Alan (m²)</th><th>Alan (ha)</th><th>Oran</th><th>Açıklama</th></tr>")
        for i, (name, m2, ha, pct, note) in enumerate(dop_rows):
            last = i == len(dop_rows) - 1
            style = f" style='{verdict_style}'" if last else ""
            out.append(f"<tr><td><b>{esc(name)}</b></td><td>{(sayi(m2) if m2 else '-')}</td>"
                       f"<td>{(sayi(ha, 2) if ha else '-')}</td><td{style}>{yuzde(pct)}</td><td{style}>{esc(str(note))}</td></tr>")
        out.append("</table>")

        out.append(f"<h4>3. Ek-2 donatı yeterliliği</h4>"
                   f"<table border='1' cellpadding='3' style='border-collapse:collapse; width:100%;'>"
                   f"<tr style='{head}'><th>Donatı grubu</th><th>Mevcut alan</th><th>Ek-2 standardı</th>"
                   f"<th>Hedef nüfusa göre</th><th>Durum (hedef)</th><th>Üst nüfusa göre</th><th>Durum (üst)</th></tr>")
        for ek in summary["ek2_rapor"]:
            hucreler = []
            for kb, durum in ((ek["kb_proj"], ek["durum_proj"]), (ek["kb_ust"], ek["durum_ust"])):
                renk = c["ok"] if durum == "YETERLİ" else (c["bad"] if durum == "YETERSİZ" else c["warn"])
                hucreler.append(f"<td>{sayi(kb, 2) + ' m²/k' if kb is not None else '-'}</td>"
                                f"<td style='color:{renk}; font-weight:bold;'>{esc(str(durum))}</td>")
            out.append(f"<tr><td>{esc(str(ek['kategori_adi']))}</td><td>{sayi(ek['toplam_m2'])} m²</td>"
                       f"<td>{sayi(ek['standart_m2'], 2)} m²/k</td>{''.join(hucreler)}</tr>")
        out.append("</table>")
        return "\n".join(out)

    def _export_nip_tables_csv(self):
        """Hesaplanan tabloları tek bir Excel dosyasına yazar (sayılar sayı olarak; Türkçe Excel'de "46.24"
        metin ya da tarih olarak okunmaz). openpyxl yoksa ";" ayraçlı, ondalık virgüllü CSV'lere."""
        from .core.arayuz import hata_goster
        from .core.nip_calculator import nip_tablolari_yaz
        if not self._last_nip_summary:
            QMessageBox.warning(self, "NİP & DOP", "Önce NİP analizini çalıştırın.")
            return
        yol, _f = QFileDialog.getSaveFileName(self, "NİP & DOP tablolarını kaydet", "pln3113_nip_tablolari.xlsx",
                                              "Excel (*.xlsx)")
        if not yol:
            return
        try:
            yazilan = nip_tablolari_yaz(yol, self._last_nip_summary, self._dop_rows(self._last_nip_summary["dop_ozet"]),
                                        getattr(self, "_last_nip_warnings", None))
        except OSError as exc:  # ör. dosya Excel'de açık
            QMessageBox.warning(self, "NİP & DOP", f"Dosya yazılamadı: {exc}")
            return
        except Exception as exc:
            hata_goster(self, "NİP & DOP", exc)
            return
        QMessageBox.information(self, "NİP & DOP", "Tablolar kaydedildi:\n" + "\n".join(yazilan))

    def _open_nip_dashboard(self):
        """Etkileşimli (Plotly + Leaflet) NİP & DOP raporunu tarayıcıda açar."""
        from .core.arayuz import hata_goster
        if not self._last_nip_summary or not hasattr(self, "_last_nip_items"):
            QMessageBox.warning(self, "NİP & DOP", "Önce NİP analizini çalıştırın.")
            return

        try:
            open_nip_dashboard(
                self._last_nip_summary,
                self._last_nip_items,
                sinir_geom=self._last_nip_sinir_geom,
                crs=self._last_nip_crs,
                ideal_dop=45.0
            )
        except Exception as e:
            hata_goster(self, "Etkileşimli rapor", e)

    def _export_nip_report_html(self):
        """Etkileşimli (Plotly + Leaflet) NİP & DOP raporunu HTML dosyası olarak kaydeder."""
        from .core.arayuz import hata_goster
        if not self._last_nip_summary or not hasattr(self, "_last_nip_items"):
            QMessageBox.warning(self, "NİP & DOP", "Önce NİP analizini çalıştırın.")
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self, "Etkileşimli NİP & DOP raporunu kaydet",
            "pln3113_nip_dashboard.html", "HTML Dosyaları (*.html)"
        )
        if not file_path:
            return

        if not file_path.lower().endswith(".html"):
            file_path += ".html"

        try:
            html_content = build_nip_dashboard_html(
                self._last_nip_summary,
                self._last_nip_items,
                sinir_geom=self._last_nip_sinir_geom,
                crs=self._last_nip_crs,
                ideal_dop=45.0
            )
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(html_content)

            reply = QMessageBox.question(
                self, "Etkileşimli rapor",
                f"Rapor kaydedildi:\n{file_path}\n\nTarayıcıda açılsın mı?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl.fromLocalFile(file_path))
        except OSError as e:
            QMessageBox.warning(self, "Etkileşimli rapor", f"Dosya yazılamadı: {e}")
        except Exception as e:
            hata_goster(self, "Etkileşimli rapor", e)

    def _apply_nip_styling(self, layer: QgsVectorLayer):
        """UST_SNR yoğunluk değerlerine göre katmana şık bir graduated semboloji atar."""
        # Üst yoğunluğa (UST_SNR, kişi/ha) göre; sınırlar MPYY Ek-1e kademeleridir (çok yüksek kademenin üst
        # sınırı yoktur: YogunlukDeger girilmişse odur).
        ranges = [
            QgsRendererRange(0, 0, QgsFillSymbol.createSimple({'color': '#94a3b8', 'outline_color': '#64748b'}), "Donatı / Çalışma"),
            QgsRendererRange(0.001, 50, QgsFillSymbol.createSimple({'color': '#fef08a', 'outline_color': '#ca8a04'}), "Seyrek konut (50 kişi/ha altı)"),
            QgsRendererRange(50.001, 150, QgsFillSymbol.createSimple({'color': '#fde047', 'outline_color': '#ca8a04'}), "Düşük (51-150 kişi/ha)"),
            QgsRendererRange(150.001, 300, QgsFillSymbol.createSimple({'color': '#fb923c', 'outline_color': '#ea580c'}), "Orta (151-300 kişi/ha)"),
            QgsRendererRange(300.001, 600, QgsFillSymbol.createSimple({'color': '#f87171', 'outline_color': '#dc2626'}), "Yüksek (301-600 kişi/ha)"),
            QgsRendererRange(600.001, 1000000, QgsFillSymbol.createSimple({'color': '#b91c1c', 'outline_color': '#7f1d1d'}), "Çok yüksek (601 kişi/ha üstü)")
        ]
        renderer = QgsGraduatedSymbolRenderer("UST_SNR", ranges)
        layer.setRenderer(renderer)
        layer.triggerRepaint()

    def _apply_density_style_nip(self):
        """Hesaplanan son NİP katmanına nüfus yoğunluğu (UST_SNR) kademeli stilini uygular."""
        if hasattr(self, "_last_nip_out_layer") and self._last_nip_out_layer:
            self._apply_nip_styling(self._last_nip_out_layer)
            if self.iface and hasattr(self.iface, "layerTreeView") and self.iface.layerTreeView():
                self.iface.layerTreeView().refreshLayerSymbology(self._last_nip_out_layer.id())

    def _apply_mpyy_style_nip(self):
        """Hesaplanan son NİP katmanına resmî MPYY alanlar-5000 QML lejant stilini uygular."""
        if hasattr(self, "_last_nip_out_layer") and self._last_nip_out_layer:
            apply_mpyy_qml_style(self._last_nip_out_layer, "alanlar-5000.qml")
            if self.iface and hasattr(self.iface, "layerTreeView") and self.iface.layerTreeView():
                self.iface.layerTreeView().refreshLayerSymbology(self._last_nip_out_layer.id())


    # -----------------------------------------------------------------
    # SEKME 3: SAHA & BİNA BAZLI FİİLİ NÜFUS
    # -----------------------------------------------------------------
    # -----------------------------------------------------------------
    # İRDELEME: plan veritabanından tek tıkla irdelemeler (motor: core/irdeleme.py)
    # -----------------------------------------------------------------
    IRDELEME_ONEK = "irdeleme/"  # proje girdileri: pln3113/irdeleme/...
    IRDELEME_AZALMA = (("bant", "Bant (E2SFCA, Luo ve Qi 2009)"), ("gauss", "Gauss"), ("klasik", "Klasik 2SFCA"))
    IRDELEME_NUFUS = (("ust", "Üst nüfus"), ("alt", "Alt nüfus"), ("orta", "Orta nüfus"))
    # Hizmet alanı poligonu: Ağ sayfası "4. İzokron" aracının yöntemleri (0 yol tamponu: aracın varsayılanı)
    IRDELEME_YONTEM = ((0, "Yol tamponu"), (1, "İçbükey zarf"), (2, "Dışbükey zarf"), (3, "Ağ ızgarası (Valhalla)"))
    # Düğmede kısa ad (iki düğme yan yana sığsın); tam başlık ve açıklama ipucunda.
    IRDELEME_KISA_ADLAR = {"ulasim": "Ulaşım ağı", "merkezilik": "Merkezilik", "yesil": "Yeşil erişim",
                           "sosyal": "Sosyal donatı", "izokron": "İzokron", "od": "OD matrisi",
                           "e2sfca": "E2SFCA", "yesil_kisibasi": "Kişi başı yeşil", "konut": "Konut yoğunluğu",
                           "okul_kapasite": "Okul kapasitesi", "ticaret": "Ticaret erişimi", "birim_ek2": "Birim Ek-2",
                           "afet": "Afet ve barınma", "ada_kunyesi": "Ada künyesi"}
    IRDELEME_GRUP_IKONLARI = {"Ağ": "nav_network.png", "Erişim": "nav_roads.png", "Konut": "nav_building.png",
                              "İlişkiler": "nav_nip.png"}

    @staticmethod
    def _irdeleme_modulu():
        """İrdeleme motoru; yoksa None (sayfa yine açılır, düğmeler kapalı kalır)."""
        try:
            from .core import irdeleme
        except ImportError:
            return None
        return irdeleme

    def _create_tab_irdeleme(self) -> QWidget:
        from qgis.gui import QgsCollapsibleGroupBox
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)
        self._irdeleme_sonuclari = {}  # kod -> IrdelemeSonucu (bu oturumda üretilenler, çalışma sırasıyla)
        ird = self._irdeleme_modulu()

        self._tanim_karti(
            layout, "🔎 İrdeleme",
            "Plan veritabanından tek tıkla irdeleme: ağ, erişim, konut ve ilişkiler.", "t-irdeleme")

        self.lbl_irdeleme_durum = QLabel("")
        self.lbl_irdeleme_durum.setWordWrap(True)
        layout.addWidget(self.lbl_irdeleme_durum)

        # 1. Tek tıkla irdelemeler
        box = QGroupBox("1. Tek tıkla irdelemeler")
        box.setToolTip("Her düğme bir irdelemeyi plan veritabanından çalıştırır; katmanlar İrdeleme grubuna eklenir.")
        lay = QVBoxLayout(box)
        lay.setSpacing(4)
        self.btn_irdeleme_tumu = QPushButton("Tümünü çalıştır")
        self.btn_irdeleme_tumu.setObjectName("PrimaryButton")
        self.btn_irdeleme_tumu.setCursor(_POINTING_HAND)
        self.btn_irdeleme_tumu.setToolTip("Bütün irdelemeleri sırayla çalıştırır; İptal ile yarıda kesilebilir.")
        self.btn_irdeleme_tumu.clicked.connect(self._on_irdeleme_tumu)
        self.btn_irdeleme_on_kontrol = QPushButton("Ön kontrol")
        self.btn_irdeleme_on_kontrol.setCursor(_POINTING_HAND)
        self.btn_irdeleme_on_kontrol.setToolTip(
            "<b>Veri ön kontrolü</b><br>Geçersiz ve boş geometri, KRS uyuşmazlığı, alt türü belirsiz eğitim ve ibadet "
            "adaları, tanınmayan fonksiyon adları. Her irdeleme bunu başta bir kez yapar ve sonuçlara uyarı olarak ekler; "
            "geçersiz geometri yalnız hesapta (bellekte) onarılır, plan dosyası değişmez.")
        self.btn_irdeleme_on_kontrol.clicked.connect(self._on_irdeleme_on_kontrol)
        satir_tumu = QHBoxLayout()
        satir_tumu.setSpacing(4)
        satir_tumu.addWidget(self.btn_irdeleme_tumu, 1)
        satir_tumu.addWidget(self.btn_irdeleme_on_kontrol)
        lay.addLayout(satir_tumu)
        self.lbl_irdeleme_on_kontrol = QLabel("")
        self.lbl_irdeleme_on_kontrol.setWordWrap(True)
        self.lbl_irdeleme_on_kontrol.setStyleSheet(text_css("subtle", "8pt"))
        self.lbl_irdeleme_on_kontrol.setVisible(False)
        lay.addWidget(self.lbl_irdeleme_on_kontrol)
        self._irdeleme_dugmeleri = {}
        if ird is None:
            self.btn_irdeleme_tumu.setEnabled(False)
            eksik = QLabel("İrdeleme motoru (core/irdeleme.py) bu kurulumda yok.")
            eksik.setStyleSheet(text_css("bad", "8.5pt"))
            lay.addWidget(eksik)
        else:
            gruplar = []
            for kod, baslik, aciklama, grup in ird.IRDELEMELER:
                if grup not in [g for g, _l in gruplar]:
                    gruplar.append((grup, []))
                dict(gruplar)[grup].append((kod, baslik, aciklama))
            for grup, ogeler in gruplar:
                etiket = QLabel(grup)
                etiket.setStyleSheet(text_css("text", "9pt", bold=True))
                lay.addWidget(etiket)
                izgara = QGridLayout()
                izgara.setSpacing(4)
                ikon = os.path.join(PLUGIN_DIR, "icons", self.IRDELEME_GRUP_IKONLARI.get(grup, "nav_nip.png"))
                for i, (kod, baslik, aciklama) in enumerate(ogeler):
                    dugme = QPushButton(self.IRDELEME_KISA_ADLAR.get(kod, baslik))
                    dugme.setIcon(QIcon(ikon))
                    dugme.setIconSize(QSize(13, 13))
                    dugme.setCursor(_POINTING_HAND)
                    dugme.setToolTip(f"<b>{baslik}</b><br>{aciklama}")
                    dugme.setStyleSheet("padding: 3px 2px; font-size: 7.5pt; font-weight: 500; text-align: left;")
                    dugme.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                    dugme.clicked.connect(lambda _c=False, k=kod: self._on_irdeleme_calistir(k))
                    izgara.addWidget(dugme, i // 2, i % 2)
                    self._irdeleme_dugmeleri[kod] = dugme
                izgara.setColumnStretch(0, 1)
                izgara.setColumnStretch(1, 1)
                lay.addLayout(izgara)
        layout.addWidget(box)

        # 2. Sonuç (ilk koşuya kadar gizli)
        box_sonuc = QGroupBox("2. Sonuç")
        box_sonuc.setToolTip("Bu oturumda çalıştırılan irdelemelerin özeti, uyarıları ve tablosu.")
        lay_s = QVBoxLayout(box_sonuc)
        lay_s.setSpacing(6)
        self.cmb_irdeleme_sonuc = QComboBox()
        self.cmb_irdeleme_sonuc.setToolTip("Bu oturumda üretilen irdelemeler; seçilenin sonucu aşağıda görünür.")
        self.cmb_irdeleme_sonuc.currentIndexChanged.connect(self._irdeleme_sonucu_goster)
        lay_s.addWidget(self.cmb_irdeleme_sonuc)

        self.tbl_irdeleme_ozet = QTableWidget(0, 2)
        self.tbl_irdeleme_ozet.horizontalHeader().setVisible(False)
        self.tbl_irdeleme_ozet.verticalHeader().setVisible(False)
        self.tbl_irdeleme_ozet.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_irdeleme_ozet.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tbl_irdeleme_ozet.setWordWrap(True)
        self.tbl_irdeleme_ozet.setVerticalScrollBarPolicy(_SCROLL_OFF)
        self.tbl_irdeleme_ozet.setHorizontalScrollBarPolicy(_SCROLL_OFF)
        self.tbl_irdeleme_ozet.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_irdeleme_ozet.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        lay_s.addWidget(self.tbl_irdeleme_ozet)

        self.lbl_irdeleme_uyari = QLabel("")
        self.lbl_irdeleme_uyari.setWordWrap(True)
        self.lbl_irdeleme_uyari.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_irdeleme_uyari.setStyleSheet(note_css("warn", "8.5pt"))
        self.lbl_irdeleme_uyari.setVisible(False)
        lay_s.addWidget(self.lbl_irdeleme_uyari)

        self.tbl_irdeleme_tablo = QTableWidget(0, 0)
        self.tbl_irdeleme_tablo.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_irdeleme_tablo.setMinimumHeight(180)
        self.tbl_irdeleme_tablo.setMaximumHeight(260)
        self.tbl_irdeleme_tablo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.tbl_irdeleme_tablo.setStyleSheet("font-size: 8pt;")
        lay_s.addWidget(self.tbl_irdeleme_tablo)

        izgara_d = QGridLayout()
        izgara_d.setSpacing(4)
        self.btn_irdeleme_excel = QPushButton("Excel'e kaydet…")
        self.btn_irdeleme_excel.setCursor(_POINTING_HAND)
        self.btn_irdeleme_excel.setToolTip("Bu oturumdaki bütün irdeleme sonuçlarını tek Excel dosyasına yazar.")
        self.btn_irdeleme_excel.clicked.connect(self._on_irdeleme_excel)
        izgara_d.addWidget(self.btn_irdeleme_excel, 0, 0)
        self.btn_irdeleme_katmanlar = QPushButton("Katmanları göster")
        self.btn_irdeleme_katmanlar.setCursor(_POINTING_HAND)
        self.btn_irdeleme_katmanlar.setToolTip("Seçili sonucun katmanlarını açar ve haritayı onlara yaklaştırır.")
        self.btn_irdeleme_katmanlar.clicked.connect(self._on_irdeleme_katmanlari_goster)
        izgara_d.addWidget(self.btn_irdeleme_katmanlar, 0, 1)
        for dugme in (self.btn_irdeleme_excel, self.btn_irdeleme_katmanlar):
            dugme.setStyleSheet("padding: 3px 3px; font-size: 8pt;")
            dugme.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        lay_s.addLayout(izgara_d)
        self.wdg_irdeleme_sonuc = self._sonuc_alani(box_sonuc)
        layout.addWidget(self.wdg_irdeleme_sonuc)

        # 3. Ayarlar (kapalı)
        box_ayar = QgsCollapsibleGroupBox("3. Ayarlar")
        box_ayar.setToolTip("Nüfus, azalma yöntemi, erişim yarıçapı, izokron bantları ve hizmet alanı; proje dosyasıyla saklanır.")
        f_ayar = QFormLayout(box_ayar)
        self.cmb_irdeleme_nufus = QComboBox()
        for anahtar, ad in self.IRDELEME_NUFUS:
            self.cmb_irdeleme_nufus.addItem(ad, anahtar)
        self.cmb_irdeleme_nufus.setToolTip("Kişi başı hesaplarda kullanılacak plan nüfusu: üst, alt ya da orta.")
        f_ayar.addRow("Nüfus:", self.cmb_irdeleme_nufus)
        self.cmb_irdeleme_azalma = QComboBox()
        for anahtar, ad in self.IRDELEME_AZALMA:
            self.cmb_irdeleme_azalma.addItem(ad, anahtar)
        self.cmb_irdeleme_azalma.setToolTip("Erişim ağırlığının uzaklıkla azalma yöntemi: bant (E2SFCA, Luo ve Qi "
                                            "2009), Gauss ya da klasik 2SFCA.")
        f_ayar.addRow("Azalma yöntemi:", self.cmb_irdeleme_azalma)
        self.spn_irdeleme_yesil = QSpinBox()
        self.spn_irdeleme_yesil.setRange(50, 5000)
        self.spn_irdeleme_yesil.setSingleStep(50)
        self.spn_irdeleme_yesil.setSuffix(" m")
        self.spn_irdeleme_yesil.setToolTip("Yeşil alana erişimde yürüme uzaklığı sınırı.")
        f_ayar.addRow("Yeşil erişim yarıçapı:", self.spn_irdeleme_yesil)
        baslik_iso = QLabel("İzokron (Ağ sayfası 4. araç gibi)")
        baslik_iso.setStyleSheet(text_css("subtle", "8pt", bold=True))
        f_ayar.addRow(baslik_iso)
        self.txt_irdeleme_bantlar = QLineEdit("400, 800, 1200")
        self.txt_irdeleme_bantlar.setToolTip("İzokron irdelemesinin yürüme bantları (m), virgülle; Ağ sayfasındaki "
                                             "izokron aracıyla aynı: 5, 10 ve 15 dakika (4,8 km/sa).")
        f_ayar.addRow("Yürüme eşikleri (m):", self.txt_irdeleme_bantlar)
        self.cmb_irdeleme_yontem = QComboBox()
        for anahtar, ad in self.IRDELEME_YONTEM:
            self.cmb_irdeleme_yontem.addItem(ad, anahtar)
        self.cmb_irdeleme_yontem.setToolTip("İzokron ve hizmet alanı poligonunun üretim yöntemi (yeşil, sosyal "
                                            "donatı, izokron, afet): Ağ sayfası izokron aracının yöntemleri. İrdeleme "
                                            "varsayılanı ağ ızgarası (Valhalla); değeri Ağ sayfasından ayrı saklanır.")
        f_ayar.addRow("İzokron yöntemi:", self.cmb_irdeleme_yontem)
        self.spn_irdeleme_tasma = QDoubleSpinBox()
        self.spn_irdeleme_tasma.setRange(5.0, 300.0)
        self.spn_irdeleme_tasma.setDecimals(0)
        self.spn_irdeleme_tasma.setSingleStep(5.0)
        self.spn_irdeleme_tasma.setSuffix(" m")
        self.spn_irdeleme_tasma.setValue(50.0)
        self.spn_irdeleme_tasma.setToolTip("Ağ ızgarası yönteminde hizmet alanının yoldan en çok ne kadar taşacağı "
                                           "(ArcGIS Pro hizmet alanı çözümlemesindeki kırpma mesafesi, Valhalla "
                                           "komşuluğu). Varsayılan 50 m; yol tamponu yönteminde tampon genişliği "
                                           "ayrı bir ayardır.")
        f_ayar.addRow("Yoldan taşma (m):", self.spn_irdeleme_tasma)
        self.spn_irdeleme_dolambac = QDoubleSpinBox()
        self.spn_irdeleme_dolambac.setRange(1.05, 5.0)
        self.spn_irdeleme_dolambac.setSingleStep(0.05)
        self.spn_irdeleme_dolambac.setDecimals(2)
        self.spn_irdeleme_dolambac.setValue(1.5)
        self.spn_irdeleme_dolambac.setToolTip("OD matrisinde sapma oranı (ağ mesafesi / kuş uçuşu) bu değer ve üstü olan "
                                              "güzergâh dolambaçlıdır; 1,2 altı doğrudan, arası kabul edilebilir. "
                                              "Varsayılan 1,5 (Hess ve ark. 1997; Dill 2004).")
        baslik_od = QLabel("OD matrisi (Ağ sayfası 3. araç gibi)")
        baslik_od.setStyleSheet(text_css("subtle", "8pt", bold=True))
        f_ayar.addRow(baslik_od)
        self.chk_irdeleme_od_rota = QCheckBox("En kısa yol rotalarını üret")
        self.chk_irdeleme_od_rota.setChecked(True)
        self.chk_irdeleme_od_rota.setToolTip("Ağ üzerindeki en kısa yol rotalarını çizgi katmanı olarak üretir.")
        f_ayar.addRow(self.chk_irdeleme_od_rota)
        self.chk_irdeleme_od_arzu = QCheckBox("Arzu hatları ve engeller")
        self.chk_irdeleme_od_arzu.setChecked(True)
        self.chk_irdeleme_od_arzu.setToolTip("Kuş uçuşu arzu hatlarını (konut ön cephesinden en yakın donatı girişine) "
                                             "ve sapma oranını üretir; eşik aşağıdaki doğrusallık eşiğidir.")
        f_ayar.addRow(self.chk_irdeleme_od_arzu)
        f_ayar.addRow("Güzergâh doğrusallığı eşiği:", self.spn_irdeleme_dolambac)
        baslik_diger = QLabel("Afet ve diğer")
        baslik_diger.setStyleSheet(text_css("subtle", "8pt", bold=True))
        f_ayar.addRow(baslik_diger)
        self.spn_irdeleme_afet_esik = QSpinBox()
        self.spn_irdeleme_afet_esik.setRange(50, 5000)
        self.spn_irdeleme_afet_esik.setSingleStep(50)
        self.spn_irdeleme_afet_esik.setSuffix(" m")
        self.spn_irdeleme_afet_esik.setValue(500)
        self.spn_irdeleme_afet_esik.setToolTip("Afet toplanma alanına ağ üzerinden yürüme eşiği. Mevzuatta sabit "
                                               "değil; literatür değeri: 500 m (Çınar, Akgün ve Maral 2018, Planlama "
                                               "28(2); Japonya NILIM 500 m havzası). Alternatif 300 m.")
        f_ayar.addRow("Afet toplanma eşiği:", self.spn_irdeleme_afet_esik)
        self.spn_irdeleme_afet_m2 = QDoubleSpinBox()
        self.spn_irdeleme_afet_m2.setRange(0.5, 20.0)
        self.spn_irdeleme_afet_m2.setSingleStep(0.5)
        self.spn_irdeleme_afet_m2.setDecimals(1)
        self.spn_irdeleme_afet_m2.setSuffix(" m²/kişi")
        self.spn_irdeleme_afet_m2.setValue(1.5)
        self.spn_irdeleme_afet_m2.setToolTip("Toplanma alanında kişi başı alan; kapasite = alan / bu değer. Mevzuatta "
                                             "sabit değil; literatür değeri: 1,5 m² brüt (JICA ve İBB 2002, Vol. 2 "
                                             "s. 10-26). Alternatifler: 2,0 (İstanbul AFAD 2020 hedefi), 4,0 (İzmir İl "
                                             "Afet Müdahale Planı).")
        f_ayar.addRow("Toplanma kişi başı:", self.spn_irdeleme_afet_m2)
        self.chk_irdeleme_afet_yesil = QCheckBox("Parkları toplanma alanı say")
        self.chk_irdeleme_afet_yesil.setChecked(True)
        self.chk_irdeleme_afet_yesil.setToolTip("Açıkken (varsayılan) park, çocuk bahçesi, oyun alanı, rekreasyon, "
                                                "meydan gibi açık-yeşil alanlar toplanma alanıdır; mezarlık, kent "
                                                "ormanı, ağaçlandırma, pasif ve ekolojik yeşil sayılmaz. Kapalıyken "
                                                "yalnız adında TOPLANMA geçen ayrılmış alanlar sayılır. MPYY afet "
                                                "arama kurtarma lojistik merkezi hiçbir zaman toplanma alanı sayılmaz.")
        f_ayar.addRow(self.chk_irdeleme_afet_yesil)
        self.spn_irdeleme_barinma_ha = QDoubleSpinBox()
        self.spn_irdeleme_barinma_ha.setRange(0.5, 100.0)
        self.spn_irdeleme_barinma_ha.setSingleStep(0.5)
        self.spn_irdeleme_barinma_ha.setDecimals(1)
        self.spn_irdeleme_barinma_ha.setSuffix(" ha")
        self.spn_irdeleme_barinma_ha.setValue(10.0)
        self.spn_irdeleme_barinma_ha.setToolTip("Bu büyüklükte ve üstündeki park geçici barınma (çadırkent) alanıdır; "
                                                "adında BARINMA ya da ÇADIRKENT geçen ayrılmış alan her büyüklükte "
                                                "sayılır. Mevzuatta sabit değil; literatür değeri: 10 ha (Japonya MLIT "
                                                "geniş alan tahliye yeri normu; Türk mevzuatı değil). Alternatifler: "
                                                "1 ha (MLIT birincil), 2 ha (NILIM).")
        f_ayar.addRow("Barınma alanı eşiği:", self.spn_irdeleme_barinma_ha)
        self.spn_irdeleme_barinma_m2 = QDoubleSpinBox()
        self.spn_irdeleme_barinma_m2.setRange(5.0, 150.0)
        self.spn_irdeleme_barinma_m2.setSingleStep(5.0)
        self.spn_irdeleme_barinma_m2.setDecimals(1)
        self.spn_irdeleme_barinma_m2.setSuffix(" m²/kişi")
        self.spn_irdeleme_barinma_m2.setValue(45.0)
        self.spn_irdeleme_barinma_m2.setToolTip("Barınma alanında kişi başı alan; kapasite = alan / bu değer. Mevzuatta "
                                                "sabit değil; literatür değeri: 45 m² hizmetler dahil (Sphere Handbook "
                                                "2018, Shelter std. 2, s. 250-251); ortak hizmetler dışarıdaysa 30. "
                                                "Türkiye uygulaması daha düşüktür (JICA ve İBB 2002: 9-10 m²).")
        f_ayar.addRow("Barınma kişi başı:", self.spn_irdeleme_barinma_m2)
        self.spn_irdeleme_barinma_mesafe = QSpinBox()
        self.spn_irdeleme_barinma_mesafe.setRange(250, 20000)
        self.spn_irdeleme_barinma_mesafe.setSingleStep(250)
        self.spn_irdeleme_barinma_mesafe.setSuffix(" m")
        self.spn_irdeleme_barinma_mesafe.setValue(2000)
        self.spn_irdeleme_barinma_mesafe.setToolTip("Konut adasından en yakın barınma alanına ağ mesafesinin sınıf "
                                                    "sınırı (yalnız bilgi). Türkiye'de ve Sphere'de sayısal standart "
                                                    "yok; 2 km Japonya NILIM bölge afet üssü havzasının benzetmesidir.")
        f_ayar.addRow("Barınma mesafesi:", self.spn_irdeleme_barinma_mesafe)
        baslik_kunye = QLabel("Ada künyesi varsayımları")
        baslik_kunye.setStyleSheet(text_css("subtle", "8pt", bold=True))
        f_ayar.addRow(baslik_kunye)
        from .core import ada_kunyesi as _ak
        self.spn_irdeleme_kunye = {}
        for ad, (etiket, birim) in _ak.KUNYE_ETIKETLERI.items():
            kutu = QDoubleSpinBox()
            varsayilan = _ak.KUNYE_VARSAYILANLARI[ad]
            kutu.setDecimals(3 if varsayilan < 1 else 2 if varsayilan < 10 else 1)
            kutu.setRange(0.001, 10000.0)
            kutu.setSingleStep(0.01 if varsayilan < 1 else 0.1 if varsayilan < 10 else 1.0)
            kutu.setValue(varsayilan)
            if birim:
                kutu.setSuffix(f" {birim}")
            kutu.setToolTip(f"{etiket}. Mevzuatta sabit değil; literatür değeri: {varsayilan:g} ({_ak.KAYNAKLAR[ad]}).")
            f_ayar.addRow(f"{etiket}:", kutu)
            self.spn_irdeleme_kunye[ad] = kutu
        self.chk_irdeleme_otoyol = QCheckBox("Yaya ağında otoyolu dışla")
        self.chk_irdeleme_otoyol.setToolTip("Açıkken otoyol ve benzeri yaya geçişine kapalı yollar yaya ağına "
                                            "alınmaz.")
        f_ayar.addRow(self.chk_irdeleme_otoyol)
        layout.addWidget(box_ayar)
        box_ayar.setCollapsed(True)
        self._irdeleme_ayarlari_oku()
        for sinyal in (self.cmb_irdeleme_nufus.currentIndexChanged, self.cmb_irdeleme_azalma.currentIndexChanged,
                       self.spn_irdeleme_yesil.valueChanged, self.chk_irdeleme_otoyol.toggled,
                       self.cmb_irdeleme_yontem.currentIndexChanged, self.txt_irdeleme_bantlar.editingFinished,
                       self.spn_irdeleme_dolambac.valueChanged, self.spn_irdeleme_tasma.valueChanged,
                       self.spn_irdeleme_afet_esik.valueChanged, self.spn_irdeleme_afet_m2.valueChanged,
                       self.chk_irdeleme_afet_yesil.toggled, self.spn_irdeleme_barinma_ha.valueChanged,
                       self.spn_irdeleme_barinma_m2.valueChanged, self.spn_irdeleme_barinma_mesafe.valueChanged,
                       self.chk_irdeleme_od_rota.toggled, self.chk_irdeleme_od_arzu.toggled,
                       *[k.valueChanged for k in self.spn_irdeleme_kunye.values()]):
            sinyal.connect(self._irdeleme_ayarlari_yaz)
        QgsProject.instance().readProject.connect(self._irdeleme_proje_degisti)
        QgsProject.instance().cleared.connect(self._irdeleme_proje_degisti)

        ipucu = QLabel("Ağ sayfasındaki araçlar dış katmanlar (mevcut durum, OSM) içindir; plan dosyanız için bu "
                       "sayfayı kullanın.")
        ipucu.setStyleSheet(text_css("subtle", "8pt", italic=True))
        layout.addWidget(ipucu)
        layout.addStretch()
        self._irdeleme_durumu_guncelle()
        return tab

    # -- ayarlar ve durum ----------------------------------------------------
    def _irdeleme_ayarlari_oku(self) -> None:
        """Ayarları proje girdilerinden (yoksa motorun varsayılanlarından) kutulara yükler."""
        ird = self._irdeleme_modulu()
        varsayilan = dict(getattr(ird, "VARSAYILAN_AYARLAR", {}) or {})
        proje = QgsProject.instance()
        kutular = (self.cmb_irdeleme_nufus, self.cmb_irdeleme_azalma, self.spn_irdeleme_yesil,
                   self.chk_irdeleme_otoyol, self.cmb_irdeleme_yontem, self.txt_irdeleme_bantlar,
                   self.spn_irdeleme_dolambac, self.spn_irdeleme_tasma, self.spn_irdeleme_afet_esik,
                   self.spn_irdeleme_afet_m2, self.chk_irdeleme_afet_yesil, self.spn_irdeleme_barinma_ha,
                   self.spn_irdeleme_barinma_m2, self.spn_irdeleme_barinma_mesafe, self.chk_irdeleme_od_rota,
                   self.chk_irdeleme_od_arzu, *self.spn_irdeleme_kunye.values())
        for k in kutular:
            k.blockSignals(True)
        try:
            def metin(ad, yedek):
                return proje.readEntry("pln3113", self.IRDELEME_ONEK + ad, "")[0] or str(yedek)
            for kutu, ad, yedek in ((self.cmb_irdeleme_nufus, "nufus", "ust"),
                                    (self.cmb_irdeleme_azalma, "azalma", "bant")):
                i = kutu.findData(metin(ad, varsayilan.get(ad, yedek)))
                kutu.setCurrentIndex(max(i, 0))
            self.spn_irdeleme_yesil.setValue(
                proje.readNumEntry("pln3113", self.IRDELEME_ONEK + "yesil_yaricap_m",
                                   int(varsayilan.get("yesil_yaricap_m", 500)))[0])
            self.chk_irdeleme_otoyol.setChecked(
                proje.readBoolEntry("pln3113", self.IRDELEME_ONEK + "otoyol_haric",
                                    bool(varsayilan.get("otoyol_haric", True)))[0])
            self.cmb_irdeleme_yontem.setCurrentIndex(max(self.cmb_irdeleme_yontem.findData(
                proje.readNumEntry("pln3113", self.IRDELEME_ONEK + "hizmet_alani_yontemi",
                                   int(varsayilan.get("hizmet_alani_yontemi", 3)))[0]), 0))
            self.spn_irdeleme_dolambac.setValue(
                proje.readDoubleEntry("pln3113", self.IRDELEME_ONEK + "guzergah_dolambac_esigi",
                                      float(varsayilan.get("guzergah_dolambac_esigi", 1.5)))[0])
            self.spn_irdeleme_tasma.setValue(
                proje.readDoubleEntry("pln3113", self.IRDELEME_ONEK + "yoldan_tasma_m",
                                      float(varsayilan.get("yoldan_tasma_m", 50.0)))[0])
            self.spn_irdeleme_afet_esik.setValue(
                proje.readNumEntry("pln3113", self.IRDELEME_ONEK + "afet_esik_m",
                                   int(varsayilan.get("afet_esik_m", 500)))[0])
            self.spn_irdeleme_afet_m2.setValue(
                proje.readDoubleEntry("pln3113", self.IRDELEME_ONEK + "afet_kisi_basi_m2",
                                      float(varsayilan.get("afet_kisi_basi_m2", 1.5)))[0])
            # 1.26: yeni anahtar; 1.25'in "afet_yesil_dahil" girdisi (varsayılanı kapalıydı) okunmaz, parklar
            # kullanıcı kararıyla varsayılan toplanma alanıdır
            self.chk_irdeleme_afet_yesil.setChecked(
                proje.readBoolEntry("pln3113", self.IRDELEME_ONEK + "afet_yesil_toplanma",
                                    bool(varsayilan.get("afet_yesil_toplanma", True)))[0])
            self.spn_irdeleme_barinma_ha.setValue(
                proje.readDoubleEntry("pln3113", self.IRDELEME_ONEK + "afet_barinma_esik_ha",
                                      float(varsayilan.get("afet_barinma_esik_ha", 10.0)))[0])
            self.spn_irdeleme_barinma_m2.setValue(
                proje.readDoubleEntry("pln3113", self.IRDELEME_ONEK + "afet_barinma_kisi_basi_m2",
                                      float(varsayilan.get("afet_barinma_kisi_basi_m2", 45.0)))[0])
            self.chk_irdeleme_od_rota.setChecked(
                proje.readBoolEntry("pln3113", self.IRDELEME_ONEK + "od_rotalar",
                                    bool(varsayilan.get("od_rotalar", True)))[0])
            self.chk_irdeleme_od_arzu.setChecked(
                proje.readBoolEntry("pln3113", self.IRDELEME_ONEK + "od_arzu_hatlari",
                                    bool(varsayilan.get("od_arzu_hatlari", True)))[0])
            from .core.ada_kunyesi import KUNYE_VARSAYILANLARI
            for ad, kutu in self.spn_irdeleme_kunye.items():
                kutu.setValue(proje.readDoubleEntry("pln3113", self.IRDELEME_ONEK + "kunye_" + ad,
                                                    float(KUNYE_VARSAYILANLARI[ad]))[0])
            self.spn_irdeleme_barinma_mesafe.setValue(
                proje.readNumEntry("pln3113", self.IRDELEME_ONEK + "afet_barinma_mesafe_m",
                                   int(varsayilan.get("afet_barinma_mesafe_m", 2000)))[0])
            bantlar = ", ".join(f"{b:g}" for b in varsayilan.get("izokron_bantlari_m", (400, 800, 1200)))
            self.txt_irdeleme_bantlar.setText(
                proje.readEntry("pln3113", self.IRDELEME_ONEK + "izokron_bantlari_m", "")[0] or bantlar)
        finally:
            for k in kutular:
                k.blockSignals(False)

    def _irdeleme_ayarlari_yaz(self, *_args) -> None:
        proje = QgsProject.instance()
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "nufus", self.cmb_irdeleme_nufus.currentData())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "azalma", self.cmb_irdeleme_azalma.currentData())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "yesil_yaricap_m", self.spn_irdeleme_yesil.value())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "otoyol_haric", self.chk_irdeleme_otoyol.isChecked())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "hizmet_alani_yontemi", self.cmb_irdeleme_yontem.currentData())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "izokron_bantlari_m", self.txt_irdeleme_bantlar.text().strip())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "guzergah_dolambac_esigi", self.spn_irdeleme_dolambac.value())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "yoldan_tasma_m", self.spn_irdeleme_tasma.value())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "afet_esik_m", self.spn_irdeleme_afet_esik.value())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "afet_kisi_basi_m2", self.spn_irdeleme_afet_m2.value())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "afet_yesil_toplanma", self.chk_irdeleme_afet_yesil.isChecked())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "afet_barinma_esik_ha", self.spn_irdeleme_barinma_ha.value())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "afet_barinma_kisi_basi_m2", self.spn_irdeleme_barinma_m2.value())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "afet_barinma_mesafe_m", self.spn_irdeleme_barinma_mesafe.value())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "od_rotalar", self.chk_irdeleme_od_rota.isChecked())
        proje.writeEntry("pln3113", self.IRDELEME_ONEK + "od_arzu_hatlari", self.chk_irdeleme_od_arzu.isChecked())
        for ad, kutu in self.spn_irdeleme_kunye.items():
            proje.writeEntry("pln3113", self.IRDELEME_ONEK + "kunye_" + ad, kutu.value())

    def _irdeleme_nip_kurallari(self):
        """Ada künyesi için NİP & DOP kurallar tablosu (kutu açıksa; yoksa None: varsayılan oranlar)."""
        if not hasattr(self, "tbl_rules"):
            return None
        return self._get_rules_config()

    def _irdeleme_kiyas_katmanlari(self) -> dict:
        """Ada künyesi için Ek-2 Kıyas sekmelerindeki meri plan ve mevcut durum katmanları: {kimlik: (kimlik, sütun)}."""
        out = {}
        for kimlik, g in (getattr(self, "_ek2_girdiler", None) or {}).items():
            if kimlik not in ("meri", "fiziki"):
                continue
            katman, sutun = g["katman"].currentLayer(), g["sutun"].currentField()
            if katman is not None and sutun:
                out[kimlik] = (katman.id(), sutun)
        return out

    def _irdeleme_ayarlari(self) -> dict:
        """Motora verilen ayar sözlüğü: motorun varsayılanları, üstüne kutulardaki değerler."""
        ird = self._irdeleme_modulu()
        ayar = dict(getattr(ird, "VARSAYILAN_AYARLAR", {}) or {})
        ayar.update(nufus=self.cmb_irdeleme_nufus.currentData(), azalma=self.cmb_irdeleme_azalma.currentData(),
                    yesil_yaricap_m=self.spn_irdeleme_yesil.value(), otoyol_haric=self.chk_irdeleme_otoyol.isChecked(),
                    hizmet_alani_yontemi=self.cmb_irdeleme_yontem.currentData(),
                    guzergah_dolambac_esigi=self.spn_irdeleme_dolambac.value(),
                    yoldan_tasma_m=self.spn_irdeleme_tasma.value(),
                    afet_esik_m=float(self.spn_irdeleme_afet_esik.value()),
                    afet_kisi_basi_m2=self.spn_irdeleme_afet_m2.value(),
                    afet_yesil_toplanma=self.chk_irdeleme_afet_yesil.isChecked(),
                    afet_barinma_esik_ha=self.spn_irdeleme_barinma_ha.value(),
                    afet_barinma_kisi_basi_m2=self.spn_irdeleme_barinma_m2.value(),
                    afet_barinma_mesafe_m=float(self.spn_irdeleme_barinma_mesafe.value()),
                    od_rotalar=self.chk_irdeleme_od_rota.isChecked(),
                    od_arzu_hatlari=self.chk_irdeleme_od_arzu.isChecked(),
                    kunye_katsayilari={ad: k.value() for ad, k in self.spn_irdeleme_kunye.items()},
                    nip_kurallari=self._irdeleme_nip_kurallari(),
                    kiyas_katmanlari=self._irdeleme_kiyas_katmanlari())
        # Ağ sayfası izokron aracıyla aynı ayrıştırma; geçersizse (QgsProcessingException) motorun varsayılan
        # bantları kalır
        from qgis.core import QgsProcessingException

        from .algorithms.alg_service_areas import parse_breaks
        with contextlib.suppress(QgsProcessingException):
            ayar["izokron_bantlari_m"] = tuple(parse_breaks(self.txt_irdeleme_bantlar.text().strip() or "400, 800, 1200"))
        return ayar

    def _irdeleme_proje_degisti(self, *_args) -> None:
        """Proje açılınca ya da temizlenince: ayarlar yeniden okunur, önceki projenin sonuçları atılır."""
        if silindi_mi(self):
            return
        self._irdeleme_ayarlari_oku()
        self._irdeleme_sonuclari = {}
        self.lbl_irdeleme_on_kontrol.setVisible(False)
        self._irdeleme_kutuyu_doldur()
        self._irdeleme_durumu_guncelle()

    def _irdeleme_durumu_guncelle(self) -> None:
        """Durum satırı: plan hazırsa dosya adı (soluk), değilse nedeni (kırmızı); hazır değilse düğmeler kapanır."""
        ird = self._irdeleme_modulu()
        if ird is None:
            self.lbl_irdeleme_durum.setText("İrdeleme motoru bu kurulumda yok.")
            self.lbl_irdeleme_durum.setStyleSheet(text_css("bad", "8.5pt"))
            return
        try:
            hazir, ileti = ird.plan_hazir_mi(QgsProject.instance())
        except Exception as exc:  # durum satırı sayfayı düşürmesin; iz günlüğe
            hata_kaydet("İrdeleme: plan denetlenemedi")
            hazir, ileti = False, f"Plan denetlenemedi ({type(exc).__name__})."
        if hazir:
            ad = os.path.basename(str(ileti or "")) or QgsProject.instance().baseName()
            self.lbl_irdeleme_durum.setText(f"Plan: {ad}" if ad else "Plan hazır.")
            self.lbl_irdeleme_durum.setStyleSheet(text_css("subtle", "8.5pt"))
        else:
            self.lbl_irdeleme_durum.setText(str(ileti))
            self.lbl_irdeleme_durum.setStyleSheet(text_css("bad", "8.5pt"))
        for dugme in [self.btn_irdeleme_tumu, self.btn_irdeleme_on_kontrol, *self._irdeleme_dugmeleri.values()]:
            dugme.setEnabled(bool(hazir))

    # -- çalıştırma ----------------------------------------------------------
    def _irdeleme_kos(self, baslik: str, islev):
        """``islev(geri_bildirim)``'i İptal düğmeli ilerleme penceresiyle koşar ve sonucunu döndürür; motorun
        IrdelemeIptal ve IrdelemeHatasi istisnaları ile öteki hatalar iletiye çevrilir. Başarısızlıkta None."""
        from qgis.PyQt.QtCore import QCoreApplication
        from qgis.PyQt.QtWidgets import QProgressDialog

        from .core.arayuz import ToplayanGeriBildirim, hata_goster
        ird = self._irdeleme_modulu()
        if getattr(self, "_irdeleme_calisiyor", False):
            return None
        bar = self.iface.messageBar() if self.iface else None
        ok, neden = ird.plan_hazir_mi(QgsProject.instance())
        if not ok:
            if bar:
                bar.pushWarning("İrdeleme", str(neden))
            return None
        fb = ToplayanGeriBildirim()
        pencere = QProgressDialog(f"{baslik} sürüyor…", "İptal", 0, 100, self)
        pencere.setWindowTitle(baslik)
        pencere.setWindowModality(Qt.WindowModality.ApplicationModal)
        pencere.setMinimumDuration(0)
        pencere.setAutoClose(False)
        pencere.setAutoReset(False)
        pencere.setValue(0)
        pencere.canceled.connect(fb.cancel)
        fb.progressChanged.connect(lambda v: pencere.setValue(int(max(0.0, min(100.0, float(v))))))
        fb.metin_dinleyici = pencere.setLabelText
        pencere.show()
        QCoreApplication.processEvents()
        self._irdeleme_calisiyor = True
        sonuc, hata, iptal = None, None, False
        try:
            sonuc = islev(fb)
        except ird.IrdelemeIptal:
            iptal = True
        except Exception as exc:  # IrdelemeHatasi ve beklenmeyenler: aşağıda bildirilir
            hata = exc
        finally:
            self._irdeleme_calisiyor = False
            iptal = iptal or fb.isCanceled()
            with contextlib.suppress(TypeError, RuntimeError):
                pencere.canceled.disconnect(fb.cancel)
            fb.metin_dinleyici = None
            pencere.hide()
            pencere.deleteLater()
        if iptal:
            if bar:
                bar.pushInfo(baslik, "İptal edildi.")
            return None
        if hata is not None:
            if isinstance(hata, ird.IrdelemeHatasi):
                if bar:
                    bar.pushWarning(baslik, str(hata))
                else:
                    QMessageBox.warning(self, baslik, str(hata))
            else:
                hata_goster(self, baslik, hata)
            return None
        return sonuc

    def _irdeleme_on_kontrol_goster(self, satirlar) -> None:
        """Ön kontrol satırı: sorunlu göstergelerin kısa özeti, ayrıntılar ipucunda."""
        sorunlu = [g for g, d in satirlar if d not in ("yok", "uygun")]
        self.lbl_irdeleme_on_kontrol.setText(
            "Veri ön kontrolü: sorun yok." if not sorunlu else
            "Veri ön kontrolü: " + "; ".join(g.lower() for g in sorunlu) + " (ayrıntı ipucunda ve uyarılarda).")
        self.lbl_irdeleme_on_kontrol.setToolTip("<br>".join(f"{html.escape(str(g))}: {html.escape(str(d))}"
                                                            for g, d in satirlar))
        self.lbl_irdeleme_on_kontrol.setStyleSheet(text_css("warn" if sorunlu else "subtle", "8pt"))
        self.lbl_irdeleme_on_kontrol.setVisible(True)

    def _on_irdeleme_on_kontrol(self) -> None:
        ird = self._irdeleme_modulu()
        if ird is None:
            return
        ok = self._irdeleme_kos("Veri ön kontrolü",
                                lambda fb: ird.on_kontrol_calistir(QgsProject.instance(), self._irdeleme_ayarlari(), fb))
        if ok is not None:
            self._irdeleme_on_kontrol_goster(ok.satirlar())

    def _irdeleme_sonuclari_kaydet(self, sonuclar) -> None:
        """Sonuçları projeye ekler, oturum listesine koyar ve ilkini gösterir."""
        ird = self._irdeleme_modulu()
        ilk_ok = next((s.on_kontrol for s in sonuclar if s.on_kontrol), None)
        if ilk_ok:
            self._irdeleme_on_kontrol_goster(ilk_ok)
        ird.projeye_ekle(sonuclar, grup_adi="İrdeleme", project=QgsProject.instance())
        for s in sonuclar:
            self._irdeleme_sonuclari.pop(s.kod, None)
            self._irdeleme_sonuclari[s.kod] = s
        self._irdeleme_kutuyu_doldur(sonuclar[0].kod if sonuclar else None)
        if self.iface and sonuclar:
            adlar = ", ".join(s.baslik for s in sonuclar[:3]) + (" ..." if len(sonuclar) > 3 else "")
            self.iface.messageBar().pushInfo("İrdeleme", f"{adlar}: katmanlar İrdeleme grubuna eklendi.")

    def _on_irdeleme_calistir(self, kod: str) -> None:
        ird = self._irdeleme_modulu()
        if ird is None:
            return
        baslik = next((b for k, b, _a, _g in ird.IRDELEMELER if k == kod), kod)
        sonuc = self._irdeleme_kos(
            baslik, lambda fb: ird.calistir(kod, QgsProject.instance(), self._irdeleme_ayarlari(), fb))
        if sonuc is not None:
            self._irdeleme_sonuclari_kaydet([sonuc])

    def _on_irdeleme_tumu(self) -> None:
        ird = self._irdeleme_modulu()
        if ird is None:
            return
        sonuclar = self._irdeleme_kos(
            "İrdeleme (tümü)", lambda fb: ird.tumunu_calistir(QgsProject.instance(), self._irdeleme_ayarlari(), fb))
        if sonuclar:
            self._irdeleme_sonuclari_kaydet(list(sonuclar))

    # -- sonuç gösterimi -----------------------------------------------------
    def _irdeleme_kutuyu_doldur(self, secili: str | None = None) -> None:
        self.cmb_irdeleme_sonuc.blockSignals(True)
        self.cmb_irdeleme_sonuc.clear()
        for kod, s in self._irdeleme_sonuclari.items():
            self.cmb_irdeleme_sonuc.addItem(s.baslik, kod)
        i = self.cmb_irdeleme_sonuc.findData(secili) if secili else self.cmb_irdeleme_sonuc.count() - 1
        self.cmb_irdeleme_sonuc.setCurrentIndex(max(i, 0))
        self.cmb_irdeleme_sonuc.blockSignals(False)
        self.wdg_irdeleme_sonuc.setVisible(bool(self._irdeleme_sonuclari))
        self._irdeleme_sonucu_goster()

    def _irdeleme_secili(self):
        return self._irdeleme_sonuclari.get(self.cmb_irdeleme_sonuc.currentData())

    @staticmethod
    def _irdeleme_hucre(deger) -> str:
        if isinstance(deger, float):
            return f"{deger:.2f}".replace(".", ",")
        return "" if deger is None else str(deger)

    def _irdeleme_sonucu_goster(self, *_args) -> None:
        s = self._irdeleme_secili()
        ozet = list(s.ozet) if s is not None else []
        tablo = self.tbl_irdeleme_ozet
        tablo.setRowCount(len(ozet))
        for r, (anahtar, deger) in enumerate(ozet):
            tablo.setItem(r, 0, QTableWidgetItem(str(anahtar)))
            tablo.setItem(r, 1, QTableWidgetItem(self._irdeleme_hucre(deger)))
        tablo.resizeRowsToContents()
        tablo.setFixedHeight(sum(tablo.rowHeight(r) for r in range(tablo.rowCount())) + 4)
        uyarilar = list(s.uyarilar) if s is not None else []
        self.lbl_irdeleme_uyari.setText("<br>".join("⚠ " + html.escape(str(u)) for u in uyarilar))
        self.lbl_irdeleme_uyari.setVisible(bool(uyarilar))
        if s is not None:
            self._populate_table(self.tbl_irdeleme_tablo, [str(b) for b in s.tablo_basliklari],
                                 [[self._irdeleme_hucre(v) for v in satir] for satir in s.tablo])
        else:
            self.tbl_irdeleme_tablo.clear()
            self.tbl_irdeleme_tablo.setRowCount(0)

    def _on_irdeleme_excel(self) -> None:
        from .core.arayuz import hata_goster
        ird = self._irdeleme_modulu()
        if ird is None or not self._irdeleme_sonuclari:
            QMessageBox.warning(self, "İrdeleme", "Önce bir irdeleme çalıştırın.")
            return
        yol, _f = QFileDialog.getSaveFileName(self, "İrdeleme sonuçlarını kaydet", "irdeleme.xlsx", "Excel (*.xlsx)")
        if not yol:
            return
        try:
            yazilan = ird.excel_yaz(yol, list(self._irdeleme_sonuclari.values()))
        except OSError as exc:  # ör. dosya Excel'de açık
            QMessageBox.warning(self, "İrdeleme", f"Dosya yazılamadı: {exc}")
            return
        except Exception as exc:
            hata_goster(self, "İrdeleme", exc)
            return
        QMessageBox.information(self, "İrdeleme", f"Sonuçlar kaydedildi:\n{yazilan or yol}")

    def _on_irdeleme_katmanlari_goster(self) -> None:
        """Seçili sonucun katmanlarını açar ve haritayı onların toplam kapsamına yaklaştırır."""
        from qgis.core import QgsCoordinateTransform, QgsRectangle
        s = self._irdeleme_secili()
        if s is None:
            return
        proje = QgsProject.instance()
        kok = proje.layerTreeRoot()
        kapsam, tuval = QgsRectangle(), (self.iface.mapCanvas() if self.iface else None)
        for oge in s.katmanlar:
            katman = next((x for x in oge if hasattr(x, "extent")), None) if isinstance(oge, (tuple, list)) else oge
            try:
                if katman is None or proje.mapLayer(katman.id()) is None:
                    bulunan = proje.mapLayersByName(katman.name()) if katman is not None else []
                    katman = bulunan[0] if bulunan else None
                if katman is None:
                    continue
                dugum = kok.findLayer(katman.id())
                if dugum is not None:
                    dugum.setItemVisibilityCheckedParentRecursive(True)
                if tuval is not None and not katman.extent().isEmpty():
                    kutu = QgsCoordinateTransform(katman.crs(), tuval.mapSettings().destinationCrs(),
                                                  proje).transformBoundingBox(katman.extent())
                    kapsam.combineExtentWith(kutu)
            except RuntimeError:  # katman projeden kalkmış
                continue
        if tuval is not None and not kapsam.isEmpty():
            kapsam.scale(1.1)
            tuval.setExtent(kapsam)
            tuval.refresh()

    # -----------------------------------------------------------------
    # EK-2 KIYAS: FİZİKİ MEVCUT DURUM, MERİ PLAN, REVİZYON PLANI
    # -----------------------------------------------------------------
    EK2_SENARYOLAR = (("fiziki", "Fiziki mevcut durum", "Çalışma alanı sınırı"),
                      ("meri", "Meri plan", "Meri plan sınırı"),
                      ("revizyon", "Revizyon planı", "Plan onama sınırı"))
    EK2_ESLESME_OZELLIGI = ("pln3113", "ek2_eslesme")  # proje girdisi: eşleşmeler projeyle saklanır
    EK2_GELISMIS_OZELLIGI = ("pln3113", "ek2_gelismis")  # elle eşleştirme kipi açık mı
    EK2_OTOMATIK = "__otomatik__"
    EK2_SEKME_ADLARI = {"fiziki": "Mevcut durum", "meri": "Meri plan", "revizyon": "Revizyon"}

    def _create_tab_ek2(self) -> QWidget:
        """Ek-2 standartlarına göre üç senaryonun kıyası (ayrıntılı ve NİP kademesi)."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)

        self._tanim_karti(
            layout, "📊 Ek-2 kıyası",
            "Mevcut durum, meri plan ve revizyon planındaki donatı alanlarını Ek-2 standartlarıyla kıyaslar.",
            "t-ek2")

        box_sen = QGroupBox("1. Senaryolar")
        box_sen.setToolTip("Her senaryonun ihtiyacı kendi sınırındaki nüfusla hesaplanır. Kullanmadığınız "
                           "senaryonun katmanını boş bırakın; o senaryo hesaba girmez.")
        lay_sen = QVBoxLayout(box_sen)
        lay_sen.setContentsMargins(4, 6, 4, 4)
        self.tabs_ek2_senaryo = QTabWidget()
        self._ek2_girdiler = {}
        for kimlik, ad, sinir_adi in self.EK2_SENARYOLAR:
            sayfa = QWidget()
            form = QFormLayout(sayfa)
            form.setSpacing(6)
            form.setContentsMargins(4, 6, 4, 4)  # dar panelde (258 px) sekme çerçevesiyle sığsın
            katman = QgsMapLayerComboBox()
            katman.setFilters(katman_suzgeci("poligon"))
            katman.setAllowEmptyLayer(True)
            katman.setLayer(None)
            katman.setToolTip(f"{ad}: kullanım poligonları. Boş bırakılırsa bu senaryo hesaba girmez.")
            sutun = QgsFieldComboBox()
            sutun.setToolTip("Kullanımı yazan metin sütunu; katman seçilince tahmin edilir.")
            katman.layerChanged.connect(self._ek2_katman_degisti)
            sutun.fieldChanged.connect(self._ek2_katman_degisti)  # gelişmiş kipte değer listesi yenilenir
            sinir = QComboBox()  # plan onama sınırı (plandan), sınır yok ya da bir poligon katmanı
            sinir.setToolTip(f"{sinir_adi}. 'Plan onama sınırı (plandan)' plan veritabanındaki PlanSiniri "
                             "nesnesini kullanır; 'Sınır yok' katmanın bütününü sayar.")
            sinir.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            sinir.setMinimumContentsLength(8)  # dar panelde (258 px) uzun adlar sığmayı bozmasın
            sinir.activated.connect(self._ek2_sinir_secildi)
            nufus = QSpinBox()
            nufus.setRange(0, 20000000)
            nufus.setSingleStep(1000)
            nufus.setGroupSeparatorShown(True)
            nufus.setSuffix(" kişi")
            nufus.setToolTip(f"{sinir_adi} içindeki nüfus: Ek-2 ihtiyacı (nüfus x standart) ve kişi başı alan "
                             "bununla hesaplanır. Nüfus grubu ilçe projeksiyon nüfusundan seçilir.")
            form.addRow("Katman:", katman)
            form.addRow("Kullanım sütunu:", sutun)
            form.addRow("Sınır:", sinir)
            ipucu = QLabel("")
            ipucu.setWordWrap(True)
            ipucu.setStyleSheet(text_css("subtle", "8.5pt"))
            ipucu.setVisible(False)
            form.addRow(ipucu)
            nufus_satiri = QHBoxLayout()
            nufus_satiri.addWidget(nufus, 1)
            plandan = QPushButton("Plandan")
            plandan.setObjectName("SecondaryButton")
            plandan.setCursor(_POINTING_HAND)
            plandan.setToolTip(
                "Bu sekmede seçili katmanın nüfusunu yazar (üst sınır). Planın kendi katmanıysa: konut adalarının "
                "brüt yapı alanı x yoğunluk kademesi (Plan Çiz > Plan bilançosu ile aynı hesap). Başka katmansa: "
                "katmandaki yoğunluklardan (NİP & DOP hesabı)."
                + (" Mevcut durum için katmandaki yoğunluklardan tahmin edilir; sayım nüfusunu girmeniz önerilir."
                   if kimlik == "fiziki" else ""))
            plandan.setProperty("ek2_senaryo", kimlik)
            plandan.clicked.connect(self._on_ek2_plandan)
            nufus_satiri.addWidget(plandan)
            form.addRow("Nüfus:", nufus_satiri)
            self.tabs_ek2_senaryo.addTab(sayfa, self.EK2_SEKME_ADLARI.get(kimlik, ad))
            self.tabs_ek2_senaryo.setTabToolTip(self.tabs_ek2_senaryo.count() - 1, ad)
            self._ek2_girdiler[kimlik] = {"ad": ad, "katman": katman, "sutun": sutun, "sinir": sinir, "nufus": nufus,
                                        "ipucu": ipucu}
        lay_sen.addWidget(self.tabs_ek2_senaryo)
        layout.addWidget(box_sen)
        self._ek2_sinir_acik = {}  # sekme -> kullanıcının elle seçtiği sınır (yoksa otomatik varsayılan)
        self._ek2_sinir_yukle()
        self._ek2_sinir_eski = True
        QgsProject.instance().readProject.connect(self._ek2_sinir_proje_degisti)
        QgsProject.instance().cleared.connect(self._ek2_sinir_proje_degisti)
        QgsProject.instance().layersAdded.connect(self._ek2_sinir_proje_degisti)
        QgsProject.instance().layersRemoved.connect(self._ek2_sinir_proje_degisti)
        self.main_stack.currentChanged.connect(self._ek2_sayfa_degisti)

        # Ek-2 nüfus grubu (karar K4): NİP & DOP sayfasındaki kutuyla aynı değer, projeyle saklanır.
        kutu_grup = QGroupBox("2. İlçe projeksiyon nüfusu")
        kutu_grup.setToolTip("Ek-2 nüfus grubunu seçer. NİP & DOP ve Ek-2 Kıyas aynı değeri ve aynı grubu "
                             "kullanır.")
        form_grup = QVBoxLayout(kutu_grup)
        form_grup.setSpacing(4)
        self.spn_ek2_ilce_nufus, self.lbl_ek2_ilce_grup = self._ilce_nufusu_kutusu()
        form_grup.addWidget(self.spn_ek2_ilce_nufus)
        form_grup.addWidget(self.lbl_ek2_ilce_grup)
        layout.addWidget(kutu_grup)

        self.btn_ek2_hesapla = QPushButton("Kıyas tablosunu hesapla")
        self.btn_ek2_hesapla.setToolTip("Katmanı seçili senaryoların Ek-2 kıyasını ayrıntılı (UİP) ve NİP kademesi "
                                        "tablolarına yazar.")
        self.btn_ek2_hesapla.setObjectName("PrimaryButton")
        self.btn_ek2_hesapla.setCursor(_POINTING_HAND)
        self.btn_ek2_hesapla.clicked.connect(self._on_ek2_hesapla)
        layout.addWidget(self.btn_ek2_hesapla)
        self.lbl_ek2_durum = QLabel("")
        self.lbl_ek2_durum.setWordWrap(True)
        self.lbl_ek2_durum.setStyleSheet(text_css("subtle", "8.5pt"))
        layout.addWidget(self.lbl_ek2_durum)

        # Sonuçlar (ilk hesaba kadar gizli; gelişmiş eşleştirme açıkken Eşleşmeler sekmesi için görünür)
        self.tabs_ek2 = QTabWidget()
        self.tbl_ek2_ayrintili = QTableWidget()
        self.tbl_ek2_nip = QTableWidget()
        self.tbl_ek2_eslesme = QTableWidget()
        for t in (self.tbl_ek2_ayrintili, self.tbl_ek2_nip, self.tbl_ek2_eslesme):
            t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            t.verticalHeader().setVisible(False)
            t.setMinimumHeight(260)
        self.tabs_ek2.addTab(self.tbl_ek2_ayrintili, "Ayrıntılı (UİP)")
        self.tabs_ek2.addTab(self.tbl_ek2_nip, "NİP kademesi")
        self.tabs_ek2.addTab(self.tbl_ek2_eslesme, "Eşleşmeler")
        self.tabs_ek2.setToolTip(
            "Eşleşmeler sekmesinde katmanlardaki her kullanım adının hangi Ek-2 satırına sayıldığını "
            "görür ve değiştirirsiniz; değişiklik tabloları hemen yeniler ve projeyle saklanır.")
        self.btn_ek2_excel = QPushButton("Excel'e kaydet…")
        self.btn_ek2_excel.setToolTip("Ayrıntılı ve NİP kademesi tablolarını ve senaryo künyesini Excel "
                                      "dosyasına yazar.")
        self.btn_ek2_excel.setObjectName("SecondaryButton")
        self.btn_ek2_excel.setCursor(_POINTING_HAND)
        self.btn_ek2_excel.setEnabled(False)
        self.btn_ek2_excel.clicked.connect(self._on_ek2_excel)
        self.wdg_ek2_sonuc = self._sonuc_alani(self.tabs_ek2, self.btn_ek2_excel)
        layout.addWidget(self.wdg_ek2_sonuc)

        # Gelişmiş kip: katmanlardaki benzersiz kullanım değerleri Ek-2 satırlarıyla elle eşleştirilir.
        # Kapalıyken eşleştirme bütünüyle otomatiktir (elle seçimler saklanır ama kullanılmaz).
        box_gel = QGroupBox("3. Kullanım eşleştirmesi")
        box_gel.setToolTip("Kullanım adlarının Ek-2 satırlarına eşleşmesi kendiliğindendir; gerekirse elle "
                           "değiştirilir.")
        lay_gel_dis = QVBoxLayout(box_gel)
        lay_gel_dis.setSpacing(6)
        self.chk_ek2_gelismis = QCheckBox("Elle eşleştirme")
        self.chk_ek2_gelismis.setToolTip(
            "Açıkken seçili sütunlardaki her benzersiz kullanım değeri listelenir ve hangi Ek-2 satırına "
            "sayılacağı elle seçilir ('Otomatik' seçeneği otomatik eşleşmeye döndürür; elle eşleşenler kalın). "
            "Kapalıyken eşleştirme otomatiktir. Seçimler projeyle saklanır, CSV olarak başka projeye taşınır.")
        self.chk_ek2_gelismis.setChecked(QgsProject.instance().readBoolEntry(*self.EK2_GELISMIS_OZELLIGI, False)[0])
        self.chk_ek2_gelismis.toggled.connect(self._on_ek2_gelismis)
        lay_gel_dis.addWidget(self.chk_ek2_gelismis)
        self.wdg_ek2_gelismis = QWidget()
        lay_gel = QGridLayout(self.wdg_ek2_gelismis)
        lay_gel.setContentsMargins(0, 0, 0, 0)
        lay_gel.setSpacing(4)
        for i, (metin, ipucu, yuva) in enumerate((
                ("Değerleri oku", "Seçili katman ve sütunlardaki benzersiz kullanım değerlerini listeler.",
                 self._on_ek2_degerleri_oku),
                ("Otomatiğe dön", "Bütün elle eşleşmeleri siler; hepsi otomatik eşleşmeye döner.",
                 self._on_ek2_otomatige_don),
                ("Dışa aktar…", "Elle eşleşmeleri CSV'ye yazar (başka projede İçe aktar ile kullanılır).",
                 self._on_ek2_eslesme_disa),
                ("İçe aktar…", "CSV'deki elle eşleşmeleri bu projeye ekler.", self._on_ek2_eslesme_ice))):
            d = QPushButton(metin)
            d.setObjectName("SecondaryButton")
            d.setCursor(_POINTING_HAND)
            d.setToolTip(ipucu)
            d.clicked.connect(yuva)
            lay_gel.addWidget(d, i // 2, i % 2)
        lay_gel_dis.addWidget(self.wdg_ek2_gelismis)
        layout.addWidget(box_gel)

        box_fark = QGroupBox("4. Meri ve revizyon farkı")
        box_fark.setToolTip("Kullanımı değişen alanlar ve kullanım geçişleri.")
        lay_fark = QVBoxLayout(box_fark)
        self.btn_ek2_fark = QPushButton("Meri → revizyon farkı…")
        self.btn_ek2_fark.setObjectName("SecondaryButton")
        self.btn_ek2_fark.setCursor(_POINTING_HAND)
        self.btn_ek2_fark.setToolTip(
            "Meri plan ve revizyon planı katmanlarını (seçili sütunlarıyla) çakıştırır: kullanımı değişen "
            "alanlar haritaya ayrı katman olarak eklenir, kullanım geçiş matrisi ve kullanım farkı Excel'e "
            "yazılır. Revizyonun sınırı seçiliyse yalnız onun içi.")
        self.btn_ek2_fark.clicked.connect(self._on_ek2_fark)
        lay_fark.addWidget(self.btn_ek2_fark)
        layout.addWidget(box_fark)
        layout.addStretch(1)

        self._ek2_senaryolar = []
        self._ek2_gelismis_goster()
        return tab

    EK2_SINIR_OZELLIGI = ("pln3113", "ek2_sinir")  # proje girdisi: elle seçilen sınırlar {sekme: seçim}
    EK2_SINIR_PLANDAN = "__plandan__"
    EK2_SINIR_YOK = "__yok__"
    EK2_SINIR_PLANDAN_METNI = "Plan onama sınırı (plandan)"
    EK2_SINIR_YOK_METNI = "Sınır yok (katmanın tamamı)"

    @staticmethod
    def _ek2_poligon_katmanlari() -> list:
        return [k for k in QgsProject.instance().mapLayers().values()
                if isinstance(k, QgsVectorLayer) and k.geometryType() == QgsWkbTypes.GeometryType.PolygonGeometry]

    def _ek2_plan_siniri_var_mi(self) -> bool:
        """Yüklü planda plan onama sınırı (PlanSiniri) nesnesi var mı."""
        from .core.plan_bilancosu import _onama_siniri
        proje = QgsProject.instance()
        try:
            return _onama_siniri(proje, proje.crs()) is not None
        except Exception:  # yarım yüklenmiş plan: sınır yok sayılır; iz günlüğe
            hata_kaydet("Ek-2 Kıyas: plan onama sınırı okunamadı")
            return False

    def _ek2_calisma_alani_katmani(self):
        """Çalışma alanı sınırı katmanı: pln3113_nip/calisma_alani özelliği işaretli poligon katmanı, yoksa
        adında 'çalışma alanı' geçen (plan veritabanı katmanı olmayan) poligon katmanı; adında 'sınır' geçen öne
        alınır."""
        from .core.nip_birlesik import SINIF_PROPERTY
        from .core.nip_workspace import MPYY_TYPE_PROPERTY
        from .core.tire_constants import norm_tr
        poligonlar = self._ek2_poligon_katmanlari()
        for k in poligonlar:
            if str(k.customProperty("pln3113_nip/calisma_alani") or "").lower() in ("1", "true"):
                return k
        adaylar = [k for k in poligonlar if "CALISMA ALANI" in norm_tr(k.name()).replace("_", " ")
                   and not k.customProperty(SINIF_PROPERTY) and not k.customProperty(MPYY_TYPE_PROPERTY)]
        adaylar.sort(key=lambda k: "SINIR" not in norm_tr(k.name()))
        return adaylar[0] if adaylar else None

    def _ek2_sinir_yukle(self) -> None:
        import json
        ham = QgsProject.instance().readEntry(*self.EK2_SINIR_OZELLIGI, "")[0] or "{}"
        try:
            kayit = json.loads(ham)
        except (ValueError, TypeError):
            kayit = {}
        self._ek2_sinir_acik = {k: v for k, v in kayit.items()
                                if k in self._ek2_girdiler and isinstance(v, str)}

    def _ek2_sinir_kaydet(self) -> None:
        import json
        QgsProject.instance().writeEntry(*self.EK2_SINIR_OZELLIGI, json.dumps(self._ek2_sinir_acik))

    def _ek2_sinir_yenile(self) -> None:
        """Sınır kutularını doldurur; elle seçilmemiş sekmelere otomatik varsayılanı yazar. Revizyon ve meri
        plan: plan onama sınırı. Fiziki mevcut durum: çalışma alanı sınırı katmanı, yoksa plan onama sınırı."""
        self._ek2_sinir_eski = False
        plan_var = self._ek2_plan_siniri_var_mi()
        calisma = self._ek2_calisma_alani_katmani()
        katmanlar = self._ek2_poligon_katmanlari()
        for kimlik, g in self._ek2_girdiler.items():
            kutu = g["sinir"]
            kutu.blockSignals(True)
            kutu.clear()
            if plan_var:
                kutu.addItem(self.EK2_SINIR_PLANDAN_METNI, self.EK2_SINIR_PLANDAN)
            kutu.addItem(self.EK2_SINIR_YOK_METNI, self.EK2_SINIR_YOK)
            for k in katmanlar:
                kutu.addItem(k.name(), k.id())
            secim = self._ek2_sinir_acik.get(kimlik)
            if secim is not None and kutu.findData(secim) < 0:
                secim = None  # seçilen katman ya da plan sınırı artık yok: otomatik varsayılana dönülür
            ipucu = False
            if secim is None:
                if kimlik == "fiziki":
                    if calisma is not None:
                        secim = calisma.id()
                    elif plan_var:
                        secim, ipucu = self.EK2_SINIR_PLANDAN, True
                elif plan_var:
                    secim = self.EK2_SINIR_PLANDAN
            kutu.setCurrentIndex(max(0, kutu.findData(secim if secim is not None else self.EK2_SINIR_YOK)))
            kutu.blockSignals(False)
            g["ipucu"].setText("Çalışma alanı sınırı bulunamadı; plan onama sınırı kullanıldı, isterseniz "
                               "değiştirin." if ipucu else "")
            g["ipucu"].setVisible(ipucu)

    def _ek2_sinir_secildi(self, _indeks=None) -> None:
        """Kullanıcı bir sınır seçti: seçim bu sekme için sabitlenir (otomatik varsayılan artık ezmez)."""
        for kimlik, g in self._ek2_girdiler.items():
            if g["sinir"] is self.sender():
                self._ek2_sinir_acik[kimlik] = g["sinir"].currentData()
                g["ipucu"].setVisible(False)
        self._ek2_sinir_kaydet()

    def _ek2_sinir_proje_degisti(self, *_) -> None:
        from qgis.PyQt import sip
        if sip.isdeleted(self):  # panel kapandı: proje sinyallerinden çıkılır
            for sinyal in (QgsProject.instance().readProject, QgsProject.instance().cleared,
                           QgsProject.instance().layersAdded, QgsProject.instance().layersRemoved):
                with contextlib.suppress(TypeError, RuntimeError):
                    sinyal.disconnect(self._ek2_sinir_proje_degisti)
            return
        self._ek2_sinir_yukle()
        self._ek2_sinir_eski = True
        if self.main_stack.currentIndex() == self.ek2_page_index:
            self._deferred(self._ek2_sinir_yenile)

    def _ek2_sayfa_degisti(self, indeks: int) -> None:
        if indeks == self.ek2_page_index and self._ek2_sinir_eski:
            self._ek2_sinir_yenile()

    def _ek2_sinir_degeri(self, g, katman):
        """Hesap için sınır: (plan onama sınırı geometrisi, poligon katmanı ya da None; künyedeki ad)."""
        veri = g["sinir"].currentData()
        if veri == self.EK2_SINIR_PLANDAN:
            from .core.plan_bilancosu import _onama_siniri
            return _onama_siniri(QgsProject.instance(), katman.crs()), "Plan onama sınırı"
        if veri in (None, self.EK2_SINIR_YOK):
            return None, None
        return QgsProject.instance().mapLayer(veri), None

    def _ek2_katman_degisti(self, _layer=None) -> None:
        self._deferred(self._ek2_sutunlari_yenile)

    def _ek2_sutunlari_yenile(self) -> None:
        """Katmanı değişen senaryonun sütun listesini yeniler ve kullanım sütununu tahmin eder."""
        for g in self._ek2_girdiler.values():
            katman = g["katman"].currentLayer()
            if g["sutun"].layer() is not katman:
                g["sutun"].setLayer(katman)
                self._ek2_sutun_sec(katman, g["sutun"])
        if getattr(self, "chk_ek2_gelismis", None) is not None and self.chk_ek2_gelismis.isChecked():
            self._on_ek2_degerleri_oku()

    EK2_KULLANIM_ADAYLARI = ("fonksiyon", "Ort_Detay", "Ort__Detay", "nipfonksiyon", "kullanim", "fonk")

    @staticmethod
    def _ek2_sutun_sec(layer, combo):
        """Katman seçilince kullanım sütununu ortak tahminle seçer (core.arayuz.sutun_tahmin).

        Büyük-küçük harf ve Türkçe harf duyarsızdır ("FONKSİYON", "Kullanım"), yalnız metin sütunu
        seçer; uygun sütun yoksa kutu boş kalır ve hesap "kullanım sütununu seçin" der."""
        sutun_kutusunu_ayarla(combo, layer, TireNipDockWidget.EK2_KULLANIM_ADAYLARI, tur="metin")

    def _ek2_eslesmeleri(self) -> dict:
        import json
        ham = QgsProject.instance().readEntry(*self.EK2_ESLESME_OZELLIGI, "")[0] or "{}"
        try:
            return {k: (tuple(v) if v else None) for k, v in json.loads(ham).items()}
        except (ValueError, TypeError):
            return {}

    def _ek2_etkin_eslesmeler(self) -> dict:
        """Hesapta kullanılan elle eşleşmeler: gelişmiş kip kapalıyken hiçbiri (bütünüyle otomatik)."""
        return self._ek2_eslesmeleri() if self.chk_ek2_gelismis.isChecked() else {}

    def _ek2_gelismis_goster(self):
        acik = self.chk_ek2_gelismis.isChecked()
        self.wdg_ek2_gelismis.setVisible(acik)
        # Sonuç sekmeleri ilk hesaptan sonra, elle eşleştirmede Eşleşmeler sekmesi için hemen görünür.
        self.wdg_ek2_sonuc.setVisible(acik or bool(self._ek2_senaryolar))
        i = self.tabs_ek2.indexOf(self.tbl_ek2_eslesme)
        if hasattr(self.tabs_ek2, "setTabVisible"):
            self.tabs_ek2.setTabVisible(i, acik)
        else:
            self.tabs_ek2.setTabEnabled(i, acik)

    def _on_ek2_gelismis(self, acik):
        QgsProject.instance().writeEntry(*self.EK2_GELISMIS_OZELLIGI, bool(acik))
        self._ek2_gelismis_goster()
        if acik:
            self._on_ek2_degerleri_oku()
            self.tabs_ek2.setCurrentWidget(self.tbl_ek2_eslesme)
        if self._ek2_senaryolar:
            self._ek2_tablolari_doldur()

    def _ek2_kullanim_degerleri(self) -> dict:
        """Senaryo katmanlarının seçili sütunlarındaki benzersiz değerler: {değer: {senaryo: adet}}.
        Statüler (sınırlar) listelenmez."""
        from qgis.core import QgsFeatureRequest

        from .core.statu import statu_mu
        degerler = {}
        for kimlik, _ad, _sinir in self.EK2_SENARYOLAR:
            g = self._ek2_girdiler[kimlik]
            katman, sutun = g["katman"].currentLayer(), g["sutun"].currentField()
            if katman is None or not sutun or katman.fields().indexOf(sutun) < 0:
                continue
            i = katman.fields().indexOf(sutun)
            # Önce bayrak, sonra sütun: setFlags bayrakları değiştirir, alt kümeyi silip Kontrol'ü hesaplatırdı.
            istek = QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry).setSubsetOfAttributes([i])
            for f in katman.getFeatures(istek):
                v = f.attribute(i)
                if v is None or (hasattr(v, "isNull") and v.isNull()) or str(v).strip() in ("", "NULL"):
                    continue
                ad = str(v).strip()
                if statu_mu(ad):  # statü arazi kullanımı değil: eşleştirilecek bir şey yok
                    continue
                degerler.setdefault(ad, {}).setdefault(kimlik, 0)
                degerler[ad][kimlik] += 1
        return degerler

    def _on_ek2_degerleri_oku(self, *_):
        self._ek2_eslesme_tablosu(self._ek2_kullanim_degerleri())

    def _on_ek2_otomatige_don(self, *_):
        self._ek2_eslesme_kaydet({})
        self._on_ek2_degerleri_oku()
        if self._ek2_senaryolar:
            self._ek2_tablolari_doldur()
        self.lbl_ek2_durum.setText("Bütün elle eşleşmeler silindi; eşleştirme otomatik.")

    def _on_ek2_eslesme_disa(self, *_):
        from .core.ek2_kiyas import eslesme_csv_yaz
        elle = self._ek2_eslesmeleri()
        if not elle:
            QMessageBox.information(self, "Ek-2 eşleşmeleri", "Elle eşleşme yok; hepsi otomatik.")
            return
        yol, _f = QFileDialog.getSaveFileName(self, "Ek-2 eşleşmelerini kaydet", "ek2_eslesmeler.csv", "CSV (*.csv)")
        if yol:
            try:
                yazilan = eslesme_csv_yaz(yol, elle)
            except OSError as exc:
                QMessageBox.warning(self, "Ek-2 eşleşmeleri", str(exc))
                return
            self.lbl_ek2_durum.setText(f"{sayi(len(elle))} elle eşleşme yazıldı: {yazilan}")

    def _on_ek2_eslesme_ice(self, *_):
        from .core.ek2_kiyas import eslesme_csv_oku
        yol, _f = QFileDialog.getOpenFileName(self, "Ek-2 eşleşmelerini yükle", "", "CSV (*.csv)")
        if not yol:
            return
        try:
            gelen = eslesme_csv_oku(yol)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Ek-2 eşleşmeleri", str(exc))
            return
        eslesmeler = self._ek2_eslesmeleri()
        eslesmeler.update(gelen)
        self._ek2_eslesme_kaydet(eslesmeler)
        self._on_ek2_degerleri_oku()
        if self._ek2_senaryolar:
            self._ek2_tablolari_doldur()
        self.lbl_ek2_durum.setText(f"{sayi(len(gelen))} elle eşleşme yüklendi.")

    def _ek2_eslesme_kaydet(self, eslesmeler: dict) -> None:
        import json
        QgsProject.instance().writeEntry(
            *self.EK2_ESLESME_OZELLIGI, json.dumps({k: list(v) if v else None for k, v in eslesmeler.items()},
                                                   ensure_ascii=False))

    def _ek2_eslesme_ozeti(self, senaryo) -> str:
        """Durum satırı: senaryonun alanının ne kadarı Ek-2 donatısına eşleşti; kullanım değerlerinin çoğu
        tanınmıyorsa (yanlış sütun) uyarı."""
        from .core.arayuz import sayi, yuzde
        from .core.ek2_kiyas import esle
        from .core.kullanim_sinifi import taninir_mi
        eslesmeler = self._ek2_etkin_eslesmeler()
        toplam = sum(a for _ad, a in senaryo.alanlar)
        if toplam <= 0:
            return f"{senaryo.ad}: sınır içinde kullanımı dolu alan yok."
        turler = senaryo.turler
        ek2 = sum(a for ad, a in senaryo.alanlar
                  if (eslesmeler[ad] if ad in eslesmeler else esle(ad, turler.get(ad))))
        taninan = sum(a for ad, a in senaryo.alanlar if taninir_mi(ad, turler.get(ad)))
        metin = (f"{senaryo.ad}: {sayi(toplam / 10000.0, 2)} ha; Ek-2 donatısına eşleşen alan "
                 f"{yuzde(ek2 / toplam * 100.0, 1)} ({sayi(ek2 / 10000.0, 2)} ha).")
        if taninan / toplam < 0.5:
            metin += (f" Kullanım değerlerinin çoğu tanınmadı (alanın yalnız {yuzde(taninan / toplam * 100.0, 0)}'i): "
                      "kullanım sütununu denetleyin.")
        return metin

    def _on_ek2_hesapla(self):
        from .core.ek2_kiyas_qgis import senaryo_olustur
        from .core.tire_constants import ek2_nufus_grubu_etiketi
        grup_nufusu = self._ilce_hesap_degeri()
        senaryolar, uyarilar = [], []
        for kimlik, ad, _sinir in self.EK2_SENARYOLAR:
            g = self._ek2_girdiler[kimlik]
            katman = g["katman"].currentLayer()
            if katman is None:
                continue
            if not g["sutun"].currentField():
                QMessageBox.warning(self, "Ek-2 kıyası", f"{ad}: kullanım sütununu seçin.")
                return
            if g["nufus"].value() <= 0:
                QMessageBox.warning(self, "Ek-2 kıyası", f"{ad}: nüfusu girin; Ek-2 ihtiyacı ve kişi başı alan "
                                                        "bu nüfusla hesaplanır.")
                return
            sinir, sinir_adi = self._ek2_sinir_degeri(g, katman)
            try:
                s, u = senaryo_olustur(kimlik, ad, katman, g["sutun"].currentField(), sinir,
                                       g["nufus"].value(), grup_nufusu=grup_nufusu, sinir_adi=sinir_adi)
            except ValueError as exc:
                QMessageBox.warning(self, "Ek-2 kıyası", str(exc))
                return
            senaryolar.append(s)
            uyarilar += u
        if not senaryolar:
            QMessageBox.information(self, "Ek-2 kıyası", "En az bir senaryonun katmanını seçin.")
            return
        self._ek2_senaryolar = senaryolar
        self._ek2_tablolari_doldur()
        self.btn_ek2_excel.setEnabled(True)
        self.wdg_ek2_sonuc.setVisible(True)
        if grup_nufusu:
            grup = (f"Ek-2 nüfus grubu {ek2_nufus_grubu_etiketi(grup_nufusu)} (ilçe projeksiyon nüfusu, üç "
                    "senaryoda aynı).")
        else:
            grup = ("İlçe projeksiyon nüfusu girilmedi: Ek-2 nüfus grubu her senaryonun kendi nüfusundan "
                    "seçildi.")
        self.lbl_ek2_durum.setText(" ".join([self._ek2_eslesme_ozeti(s) for s in senaryolar] + [grup] + uyarilar))

    def _ek2_tablolari_doldur(self):
        from qgis.PyQt.QtGui import QColor
        from .core.ek2_kiyas import ayrintili_tablo, esle, eslesme_secenekleri, nip_tablosu
        from .core.ek2_kiyas_qgis import (AYRINTILI_SUTUNLAR, NIP_SUTUNLAR, _asgari_metni, _std_metni,
                                          ayrintili_hucre_degerleri, nip_hucre_degerleri)
        senaryolar = self._ek2_senaryolar
        eslesmeler = self._ek2_etkin_eslesmeler()
        eksik = QColor(self._c["bad"])

        def yaz(tablo, satirlar, sutunlar, std_basliklari, degerler):
            basliklar = ["Kullanım", *std_basliklari] + [f"{s.ad}\n{c}" for s in senaryolar for c in sutunlar]
            tablo.clear()
            tablo.setColumnCount(len(basliklar))
            tablo.setHorizontalHeaderLabels(basliklar)
            tablo.setRowCount(len(satirlar))
            for i, r in enumerate(satirlar):
                ad = QTableWidgetItem(("   " if r["tur"] == "alt" else "") + r["ad"])
                if r["tur"] != "alt":
                    f = ad.font()
                    f.setBold(True)
                    ad.setFont(f)
                tablo.setItem(i, 0, ad)
                tablo.setItem(i, 1, QTableWidgetItem(_std_metni(r["std"])))
                tablo.setItem(i, 2, QTableWidgetItem(_asgari_metni(r["asgari"], r.get("not"))))
                for j, h in enumerate(r.get("hucreler", [])):
                    for k, v in enumerate(degerler(h)):
                        if v is None or v == "":
                            metin = "—"
                        elif isinstance(v, float):
                            metin = (f"{v:,.2f}" if sutunlar[k] == "m²/kişi" else f"{v:,.0f}")
                            metin = metin.replace(",", "X").replace(".", ",").replace("X", ".")
                        else:
                            metin = str(v)
                        item = QTableWidgetItem(metin)
                        item.setTextAlignment(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
                        if sutunlar[k].startswith("Fark") and isinstance(v, (int, float)) and v < 0:
                            item.setForeground(eksik)
                        tablo.setItem(i, 3 + j * len(sutunlar) + k, item)
            tablo.resizeColumnsToContents()

        yaz(self.tbl_ek2_ayrintili, ayrintili_tablo(senaryolar, eslesmeler), AYRINTILI_SUTUNLAR,
            ("m²/kişi", "Asgari (m²)"), ayrintili_hucre_degerleri)
        yaz(self.tbl_ek2_nip, nip_tablosu(senaryolar, eslesmeler), NIP_SUTUNLAR,
            ("m²/kişi", "En küçük asgari (m²)"), nip_hucre_degerleri)

        # Eşleşmeler sekmesi: hesaplanan senaryoların kullanım adları (gelişmiş kipte okunanlarla birlikte)
        degerler = self._ek2_kullanim_degerleri()
        for sen in senaryolar:
            for ad, _alan in sen.alanlar:
                degerler.setdefault(ad, {})
        self._ek2_eslesme_tablosu(degerler)

    def _ek2_eslesme_tablosu(self, degerler: dict):
        """Benzersiz kullanım değerleri ve Ek-2 satırı seçimi. İlk seçenek 'Otomatik: ...' (elle değil)."""
        from .core.ek2_kiyas import esle, eslesme_secenekleri
        elle = self._ek2_eslesmeleri()
        secenekler = eslesme_secenekleri()
        etiket = {h: e for e, h in secenekler}
        turler = {}  # kullanım adı -> MPYY türü (hesaplanan senaryolardan): otomatik eşleşme türle
        for sen in getattr(self, "_ek2_senaryolar", None) or []:
            for ad_, tur_ in sen.turler.items():
                turler.setdefault(ad_, tur_)
        t = self.tbl_ek2_eslesme
        t.clear()
        basliklar = ["Kullanım değeri"] + [ad.split(" ")[0] for _k, ad, _s in self.EK2_SENARYOLAR] + ["Ek-2 satırı"]
        t.setColumnCount(len(basliklar))
        t.setHorizontalHeaderLabels(basliklar)
        t.setRowCount(len(degerler))
        for i, ad in enumerate(sorted(degerler)):
            oge = QTableWidgetItem(ad)
            if ad in elle:
                f = oge.font()
                f.setBold(True)
                oge.setFont(f)
                oge.setToolTip("Elle eşleştirildi")
            t.setItem(i, 0, oge)
            for j, (kimlik, _a, _s) in enumerate(self.EK2_SENARYOLAR):
                n = degerler[ad].get(kimlik)
                hucre = QTableWidgetItem(str(n) if n else "")
                hucre.setTextAlignment(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
                t.setItem(i, 1 + j, hucre)
            secim = QComboBox()
            oto = esle(ad, turler.get(ad))
            secim.addItem(f"Otomatik: {etiket.get(oto, 'Ek-2 dışı (sayılmaz)')}", self.EK2_OTOMATIK)
            for e, h in secenekler:
                secim.addItem(e, h)
            if ad in elle:
                secim.setCurrentIndex(next((k + 1 for k, (_e, h) in enumerate(secenekler) if h == elle[ad]), 0))
            secim.setProperty("ek2_ad", ad)
            secim.currentIndexChanged.connect(self._on_ek2_eslesme_secildi)
            t.setCellWidget(i, len(basliklar) - 1, secim)
        t.resizeColumnsToContents()

    def _on_ek2_eslesme_secildi(self, _i=None) -> None:
        secim = self.sender()
        if secim is not None:
            self._on_ek2_eslesme(secim.property("ek2_ad"), secim.currentData())

    def _on_ek2_eslesme(self, ad, hedef):
        eslesmeler = self._ek2_eslesmeleri()
        if hedef == self.EK2_OTOMATIK:
            eslesmeler.pop(ad, None)  # otomatik eşleşmeye dön
        else:
            eslesmeler[ad] = tuple(hedef) if hedef else None
        self._ek2_eslesme_kaydet(eslesmeler)
        # Eşleşme sekmesi yeniden kurulurken açık açılır liste silinmesin diye tablolar sonra yenilenir
        QTimer.singleShot(0, self._ek2_tablolari_doldur if self._ek2_senaryolar else self._on_ek2_degerleri_oku)

    def _on_ek2_excel(self):
        from .core.ek2_kiyas_qgis import excel_yaz
        if not self._ek2_senaryolar:
            return
        yol, _ = QFileDialog.getSaveFileName(self, "Ek-2 kıyas tablosunu kaydet", "ek2_kiyas.xlsx",
                                             "Excel (*.xlsx)")
        if not yol:
            return
        try:
            yazilan = excel_yaz(yol, self._ek2_senaryolar, self._ek2_etkin_eslesmeler())
        except OSError as exc:
            QMessageBox.warning(self, "Ek-2 kıyası", f"Dosya yazılamadı: {exc}")
            return
        self.lbl_ek2_durum.setText(f"Kaydedildi: {yazilan}")

    def _create_tab_field(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)

        self._tanim_karti(
            layout, "🏢 Saha ve yapı",
            "Ada ve bina katmanından fiili nüfusu, istihdamı ve yapılaşmayı (TAKS, KAKS, ortalama kat) hesaplar. "
            "Nüfus yalnız konut ve karma adalarda sayılır.", "t-saha")

        box_field = QGroupBox("1. Ada ve bina katmanları")
        box_field.setToolTip("Koordinat sistemi metre birimli olmalı; ada ve bina aynı katman olamaz.")
        f_layout = QFormLayout(box_field)
        self.cmb_ada_layer = QgsMapLayerComboBox()
        self.cmb_ada_layer.setFilters(katman_suzgeci("poligon"))
        self.cmb_ada_layer.setToolTip("Kadastro ya da saha adaları (poligon); koordinat sistemi metre birimli olmalı.")
        f_layout.addRow("Ada katmanı:", self.cmb_ada_layer)

        self.cmb_field_fonk = QgsFieldComboBox()
        self.cmb_field_fonk.setToolTip(
            "Adanın kullanımını (fonksiyonunu) yazan sütun. Nüfus yalnız konut ve karma (ticaret + konut) "
            "adalarında hesaplanır; sütun ada katmanında aranır, bulunamazsa siz seçin.")
        f_layout.addRow("Kullanım sütunu:", self.cmb_field_fonk)

        # Bina katmanı boş başlar: iki kutu aynı (ilk) poligon katmanına düşünce TAKS 1,000 çıkıyordu.
        self.cmb_bina_layer = QgsMapLayerComboBox()
        self.cmb_bina_layer.setFilters(katman_suzgeci("poligon"))
        self.cmb_bina_layer.setAllowEmptyLayer(True)
        self.cmb_bina_layer.setLayer(None)
        self.cmb_bina_layer.setToolTip("Bina taban poligonları; her bina ağırlık merkezinin düştüğü adaya bağlanır. "
                                       "Adında bina, yapı ya da building geçen katman kendiliğinden seçilir.")
        f_layout.addRow("Bina katmanı:", self.cmb_bina_layer)

        self.cmb_field_kat = QgsFieldComboBox()
        self.cmb_field_kat.setAllowEmptyFieldName(True)
        self.cmb_field_kat.setToolTip("Binanın kat sayısı sütunu. Değeri boş ya da geçersiz bina 1 katlı sayılır ve "
                                      "uyarılır; sütun seçilmezse bütün binalar 1 katlı sayılır.")
        f_layout.addRow("Kat sayısı sütunu:", self.cmb_field_kat)

        self.cmb_ada_layer.layerChanged.connect(self._saha_katmani_degisti)
        self.cmb_bina_layer.layerChanged.connect(self._saha_katmani_degisti)
        layout.addWidget(box_field)

        box_hane = QGroupBox("2. Konut varsayımları")
        box_hane.setToolTip("Konut sayısı ve nüfus bu değerlerle hesaplanır.")
        lay_hane = QVBoxLayout(box_hane)
        lay_hane.setSpacing(6)
        f_hane = QFormLayout()
        self.spn_hh = QDoubleSpinBox()
        self.spn_hh.setRange(1.0, 8.0)
        self.spn_hh.setValue(2.85)
        self.spn_hh.setSingleStep(0.05)
        self.spn_hh.setSuffix(" kişi")
        self.spn_hh.setToolTip("Konut başına kişi (ortalama hanehalkı büyüklüğü, TÜİK).")
        f_hane.addRow("Hanehalkı büyüklüğü:", self.spn_hh)
        self.spn_daire_m2 = QDoubleSpinBox()
        self.spn_daire_m2.setRange(40.0, 300.0)
        self.spn_daire_m2.setValue(110.0)
        self.spn_daire_m2.setSuffix(" m²")
        self.spn_daire_m2.setToolTip("Bağımsız bölüm sütunu yoksa üç ve daha çok katlı binada konut sayısı = net "
                                     "inşaat alanı ÷ ortalama daire alanı.")
        f_hane.addRow("Ortalama daire alanı:", self.spn_daire_m2)
        self.spn_net_oran = QDoubleSpinBox()
        self.spn_net_oran.setRange(0.5, 1.0)
        self.spn_net_oran.setValue(0.85)
        self.spn_net_oran.setSingleStep(0.05)
        self.spn_net_oran.setToolTip("Net alan = brüt inşaat alanı × bu oran. Konut sayısı, istihdam ve yolculuk net "
                                     "alandan; KAKS ve ortalama kat brüt alandan hesaplanır.")
        f_hane.addRow("Net alan oranı:", self.spn_net_oran)
        lay_hane.addLayout(f_hane)

        self.btn_run_field = QPushButton("Fiili nüfusu hesapla")
        self.btn_run_field.setToolTip("Ada katmanının '_FIILI_NUFUS' adlı kopyasına nüfus, istihdam ve yapılaşma "
                                      "ölçülerini yazar; aynı adlı önceki çıktının yerine geçer.")
        self.btn_run_field.setObjectName("FieldButton")
        field_icon_path = os.path.join(PLUGIN_DIR, "icons", "field.png")
        if os.path.exists(field_icon_path):
            self.btn_run_field.setIcon(QIcon(field_icon_path))
        self.btn_run_field.clicked.connect(self._run_field_analysis)
        lay_hane.addWidget(self.btn_run_field)
        layout.addWidget(box_hane)

        self.field_progress = QProgressBar()
        self.field_progress.setVisible(False)
        layout.addWidget(self.field_progress)

        # Sonuçlar (ilk hesaba kadar gizli): tematik stiller ve rapor
        self.box_field_styles = QGroupBox("Tematik stiller")
        self.box_field_styles.setToolTip("Hesaplanan ada katmanını tek tıkla renklendirir.")
        st_layout = QVBoxLayout(self.box_field_styles)
        st_layout.setSpacing(4)
        btn_grid = QGridLayout()
        btn_grid.setSpacing(4)
        self.btn_style_pop = QPushButton("Nüfus yoğunluğu")
        self.btn_style_pop.setToolTip("Brüt nüfus yoğunluğu kademeleri (kişi/ha): 0, 1-50, 51-150, 151-300, 301-600, "
                                      "600 üstü.")
        self.btn_style_pop.clicked.connect(self._apply_style_pop)
        self.btn_style_taks = QPushButton("TAKS")
        self.btn_style_taks.setToolTip("Taban alanı katsayısı: 0,20 altı, 0,20-0,40, 0,40-0,60, 0,60 üstü.")
        self.btn_style_taks.clicked.connect(self._apply_style_taks)
        self.btn_style_kaks = QPushButton("KAKS (emsal)")
        self.btn_style_kaks.setToolTip("Kat alanı katsayısı (brüt inşaat alanı ÷ ada alanı): 0,60 altı, 0,60-1,20, "
                                       "1,20-2,00, 2,00-3,50, 3,50 üstü.")
        self.btn_style_kaks.clicked.connect(self._apply_style_kaks)
        self.btn_style_kat = QPushButton("Ortalama kat")
        self.btn_style_kat.setToolTip("Ortalama kat = brüt inşaat alanı ÷ taban alanı.")
        self.btn_style_kat.clicked.connect(self._apply_style_ort_kat)
        self.btn_style_open = QPushButton("Açık alan")
        self.btn_style_open.setToolTip("Ada zemininde yapısız kalan alanın payı (%100 − TAKS × 100).")
        self.btn_style_open.clicked.connect(self._apply_style_open)
        self.btn_style_nizam = QPushButton("Yapı nizamı")
        self.btn_style_nizam.setToolTip("Ayrık, bitişik ya da blok, karma ve boş ada.")
        self.btn_style_nizam.clicked.connect(self._apply_style_nizam)
        self.btn_style_doku = QPushButton("Doku tipi")
        self.btn_style_doku.setToolTip("Spacematrix doku tipi: seyrek bahçeli, orta yoğunluk, kompakt blok, kule blok "
                                       "ve geleneksel doku.")
        self.btn_style_doku.clicked.connect(self._apply_style_doku)
        style_buttons = (self.btn_style_pop, self.btn_style_taks, self.btn_style_kaks, self.btn_style_kat,
                         self.btn_style_open, self.btn_style_nizam, self.btn_style_doku)
        for n, btn in enumerate(style_buttons):
            btn_grid.addWidget(btn, n // 2, n % 2)
        st_layout.addLayout(btn_grid)
        self.box_field_styles.setVisible(False)

        self.txt_field_results = QTextEdit()
        self.txt_field_results.setReadOnly(True)
        self.txt_field_results.setMinimumHeight(200)
        self.wdg_saha_sonuc = self._sonuc_alani(self.box_field_styles, self.txt_field_results)
        layout.addWidget(self.wdg_saha_sonuc)

        layout.addStretch(1)
        return tab

    def _saha_bina_tahmini(self, haric=None):
        """Projede adı bina katmanına en çok benzeyen poligon katmanı (bina/building, sonra yapı; adında ada
        geçen değil: "Yapı Adaları"); yoksa None."""
        from .core.field_estimator import bina_katmani_sec
        return bina_katmani_sec([k for k in QgsProject.instance().mapLayers().values()
                                 if isinstance(k, QgsVectorLayer)
                                 and k.geometryType() == QgsWkbTypes.GeometryType.PolygonGeometry], haric)

    def _saha_katmani_degisti(self, _layer=None) -> None:
        self._deferred(self._saha_sutunlarini_yenile)

    def _saha_sutunlarini_yenile(self) -> None:
        """Kullanım ve kat sütunu kutuları seçili katmanlardan ortak tahminle (Türkçe harf ve büyük-küçük
        harf duyarsız: "KULLANIM", "KAT" de bulunur); bina katmanı boşsa adından tahmin edilir."""
        from .core.field_estimator import FONKSIYON_ADAYLARI, KAT_ADAYLARI
        ada = self.cmb_ada_layer.currentLayer()
        if self.cmb_bina_layer.currentLayer() is None:
            tahmin = self._saha_bina_tahmini(haric=ada)
            if tahmin is not None:
                self.cmb_bina_layer.setLayer(tahmin)
        bina = self.cmb_bina_layer.currentLayer()
        if isinstance(ada, QgsVectorLayer):
            sutun_kutusunu_ayarla(self.cmb_field_fonk, ada, FONKSIYON_ADAYLARI, tur="metin")
        else:
            self.cmb_field_fonk.setLayer(None)
        if isinstance(bina, QgsVectorLayer):
            sutun_kutusunu_ayarla(self.cmb_field_kat, bina, KAT_ADAYLARI)
        else:
            self.cmb_field_kat.setLayer(None)

    def _saha_cikti_hazirla(self, _anahtar, katman) -> None:
        self.last_field_out_layer = katman
        self._apply_style_pop()

    def _run_field_analysis(self):
        """Saha/Yapı: Processing algoritmasını (tire_saha_bina_nufus) İptal düğmeli ilerleme penceresiyle
        koşar; KRS denetimi, elipsoit üzerinde alan ve algoritmanın uyarıları panelde de aynıdır."""
        from .algorithms.alg_saha_bina_analysis import AYNI_KATMAN, OZET_CIKTILARI, metre_krs_iletisi
        from .core.arayuz import IPTAL_METNI, islem_calistir, sayi, uyari_metni, yuzde
        from .core.field_estimator import FONKSIYON_ADAYLARI, FONKSIYON_SUTUNU_YOK
        from .core.nip_calculator import metre_birimli_mi
        baslik = "Saha/Yapı fiili nüfus"
        ada_layer = self.cmb_ada_layer.currentLayer()
        bina_layer = self.cmb_bina_layer.currentLayer()
        hh = self.spn_hh.value()
        daire_m2 = self.spn_daire_m2.value()
        net_oran = self.spn_net_oran.value()

        if not isinstance(ada_layer, QgsVectorLayer) or not isinstance(bina_layer, QgsVectorLayer):
            QMessageBox.warning(self, baslik, "Ada katmanını ve bina katmanını seçin.")
            return
        if ada_layer.id() == bina_layer.id():
            QMessageBox.warning(self, baslik, AYNI_KATMAN)
            return
        if not metre_birimli_mi(ada_layer.crs()):
            QMessageBox.warning(self, baslik, metre_krs_iletisi(ada_layer.crs()))
            return
        fonk = self.cmb_field_fonk.currentField()
        if not fonk:
            QMessageBox.warning(self, baslik, FONKSIYON_SUTUNU_YOK.format(aranan=", ".join(FONKSIYON_ADAYLARI)))
            return

        params = {
            "ADA_LAYER": ada_layer,
            "FONKSIYON_ALANI": fonk,
            "BINA_LAYER": bina_layer,
            "KAT_ALANI": self.cmb_field_kat.currentField() or None,
            "HANEHALKI": hh,
            "DAIRE_M2": daire_m2,
            "NET_ORAN": net_oran,
            "OUTPUT_ADA": "TEMPORARY_OUTPUT",
            "OUTPUT_OZET": "TEMPORARY_OUTPUT",
        }
        # Önceki çıktı üzerinde yeniden koşu: çıktı aynı adı alır ve önceki çıktının yerine geçer.
        ad = ada_layer.name() if ada_layer.name().endswith("_FIILI_NUFUS") else f"{ada_layer.name()}_FIILI_NUFUS"

        self.btn_run_field.setEnabled(False)
        self.txt_field_results.clear()
        self.wdg_saha_sonuc.setVisible(True)
        self.txt_field_results.append("<i>Binalar adalarla eşleştiriliyor, fiili nüfus ve yapılaşma "
                                      "ölçüleri hesaplanıyor…</i>")
        try:
            ok, sonuc, uyarilar = islem_calistir(self, "pln3113:tire_saha_bina_nufus", params, baslik=baslik,
                                                 katmanlar={"OUTPUT_ADA": ad}, hazirla=self._saha_cikti_hazirla)
        finally:
            self.btn_run_field.setEnabled(True)
        if not ok:
            neden = IPTAL_METNI if IPTAL_METNI in uyarilar else (uyarilar[-1] if uyarilar else "Hesap yapılamadı.")
            self.txt_field_results.setHtml(f"<span style='color:{self._c['bad']};'>{html.escape(neden)}</span>")
            return
        out_layer = sonuc.get("OUTPUT_ADA")
        if out_layer is None:
            return
        self.last_field_out_layer = out_layer
        self.box_field_styles.setVisible(True)
        stats = {anahtar: sonuc.get(ad_) for ad_, _aciklama, anahtar in OZET_CIKTILARI}
        uyari_html = "".join(f"<li>{html.escape(u)}</li>" for u in uyarilar)

        # Raporlama
        report_text = f"""
        <h3>Mevcut durum fiili nüfus ve yapılaşma</h3>
        <table border="1" cellpadding="4" style="border-collapse:collapse; width:100%; margin-bottom:8px;">
            <tr style="background:{self._c['accent_amber']}; color:{self._c['on_amber']};"><th colspan="2">1. Nüfus ve yapılaşma kapasitesi</th></tr>
            <tr><td>İncelenen ada</td><td>{sayi(stats['toplam_ada_sayisi'])}</td></tr>
            <tr><td>Eşleşen bina</td><td>{sayi(stats['toplam_eslesen_bina'])}</td></tr>
            <tr><td>Tahmini konut (bağımsız bölüm)</td><td>{sayi(stats['toplam_konut_birimi'])}</td></tr>
            <tr><td>Tahmini fiili nüfus</td><td style="color:{self._c['warn']}; font-weight:bold;">{sayi(stats['toplam_fiili_nufus'])} kişi</td></tr>
            <tr><td>Tahmini fiili istihdam</td><td>{sayi(stats['toplam_fiili_istihdam'])} çalışan</td></tr>
            <tr><td>Ortalama hanehalkı büyüklüğü</td><td>{sayi(hh, 2)} kişi/hane (daire: {sayi(daire_m2)} m²)</td></tr>
        </table>

        <table border="1" cellpadding="4" style="border-collapse:collapse; width:100%;">
            <tr style="background:{self._c['primary']}; color:{self._c['on_accent']};"><th colspan="2">2. Yapılaşma (TAKS, KAKS, Spacematrix)</th></tr>
            <tr><td>Toplam bina taban alanı</td><td>{sayi(stats['toplam_taban_m2'], 1)} m²</td></tr>
            <tr><td>Toplam brüt inşaat alanı</td><td>{sayi(stats['toplam_insaat_m2'], 1)} m²</td></tr>
            <tr><td>Ortalama TAKS</td><td style="font-weight:bold; color:{self._c['accent']};">{sayi(stats['ortalama_taks'], 3)}</td></tr>
            <tr><td>Ortalama KAKS (emsal)</td><td style="font-weight:bold; color:{self._c['accent']};">{sayi(stats['ortalama_kaks'], 3)}</td></tr>
            <tr><td>Ortalama kat (brüt inşaat / taban)</td><td>{sayi(stats['ortalama_kat'], 1)} kat</td></tr>
            <tr><td>Ortalama açık alan</td><td>{yuzde(stats['ortalama_acik_alan_yuzde'], 1)}</td></tr>
        </table>
        {f'<p>Uyarılar:</p><ul>{uyari_html}</ul>' if uyari_html else ''}
        <div style="font-size:10px; color:{self._c['subtle']}; margin-top:6px;">
            <i>KAKS ve ortalama kat brüt inşaat alanından (taban × kat); konut sayısı ve istihdam net alandan. Tematik stil düğmeleriyle haritayı renklendirebilirsiniz.</i>
        </div>
        """
        self.txt_field_results.setHtml(report_text)

        QMessageBox.information(
            self, baslik,
            f"Tahmini fiili nüfus: {sayi(stats['toplam_fiili_nufus'])} kişi\n"
            f"Ortalama TAKS: {sayi(stats['ortalama_taks'], 3)} | KAKS: {sayi(stats['ortalama_kaks'], 3)}\n"
            f"Tahmini istihdam: {sayi(stats['toplam_fiili_istihdam'])} çalışan\n\n"
            f"Ada katmanı '{out_layer.name()}' haritaya eklendi." + uyari_metni(uyarilar)
        )

    def _apply_style_pop(self):
        if not self.last_field_out_layer or not self.last_field_out_layer.isValid():
            QMessageBox.warning(self, "Tematik stil", "Renklendirilecek ada katmanı yok; önce fiili "
                                                     "nüfusu hesaplayın.")
            return
        ranges = [
            QgsRendererRange(0.0, 0.0, QgsFillSymbol.createSimple({'color': '#cbd5e1', 'outline_color': '#94a3b8'}), "0 (konut dışı ya da boş)"),
            QgsRendererRange(0.1, 50.0, QgsFillSymbol.createSimple({'color': '#d9f99d', 'outline_color': '#65a30d'}), "1-50 kişi/ha (seyrek)"),
            QgsRendererRange(50.1, 150.0, QgsFillSymbol.createSimple({'color': '#fde047', 'outline_color': '#ca8a04'}), "51-150 kişi/ha (düşük)"),
            QgsRendererRange(150.1, 300.0, QgsFillSymbol.createSimple({'color': '#fb923c', 'outline_color': '#ea580c'}), "151-300 kişi/ha (orta)"),
            QgsRendererRange(300.1, 600.0, QgsFillSymbol.createSimple({'color': '#f87171', 'outline_color': '#dc2626'}), "301-600 kişi/ha (yüksek)"),
            QgsRendererRange(600.1, 5000.0, QgsFillSymbol.createSimple({'color': '#991b1b', 'outline_color': '#450a0a'}), "600 kişi/ha üstü (çok yüksek)")
        ]
        self.last_field_out_layer.setRenderer(QgsGraduatedSymbolRenderer("FIILI_BRUT_YOGUNLUK_HA", ranges))
        self.last_field_out_layer.triggerRepaint()
        if self.iface and hasattr(self.iface, "layerTreeView") and self.iface.layerTreeView():
            self.iface.layerTreeView().refreshLayerSymbology(self.last_field_out_layer.id())

    def _apply_style_taks(self):
        if not self.last_field_out_layer or not self.last_field_out_layer.isValid():
            QMessageBox.warning(self, "Tematik stil", "Renklendirilecek ada katmanı yok; önce fiili "
                                                     "nüfusu hesaplayın.")
            return
        ranges = [
            QgsRendererRange(0.0, 0.0, QgsFillSymbol.createSimple({'color': '#f1f5f9', 'outline_color': '#cbd5e1'}), "0,00 (taban yok)"),
            QgsRendererRange(0.001, 0.20, QgsFillSymbol.createSimple({'color': '#dcfce7', 'outline_color': '#16a34a'}), "0,01-0,20 (çok düşük doluluk)"),
            QgsRendererRange(0.201, 0.40, QgsFillSymbol.createSimple({'color': '#fef08a', 'outline_color': '#ca8a04'}), "0,21-0,40 (düşük-orta doluluk)"),
            QgsRendererRange(0.401, 0.60, QgsFillSymbol.createSimple({'color': '#fdba74', 'outline_color': '#ea580c'}), "0,41-0,60 (orta-yüksek doluluk)"),
            QgsRendererRange(0.601, 1.00, QgsFillSymbol.createSimple({'color': '#ef4444', 'outline_color': '#b91c1c'}), "0,61-1,00 (bitişik ya da yoğun)")
        ]
        self.last_field_out_layer.setRenderer(QgsGraduatedSymbolRenderer("FIILI_TAKS", ranges))
        self.last_field_out_layer.triggerRepaint()
        if self.iface and hasattr(self.iface, "layerTreeView") and self.iface.layerTreeView():
            self.iface.layerTreeView().refreshLayerSymbology(self.last_field_out_layer.id())

    def _apply_style_kaks(self):
        if not self.last_field_out_layer or not self.last_field_out_layer.isValid():
            QMessageBox.warning(self, "Tematik stil", "Renklendirilecek ada katmanı yok; önce fiili "
                                                     "nüfusu hesaplayın.")
            return
        ranges = [
            QgsRendererRange(0.0, 0.0, QgsFillSymbol.createSimple({'color': '#f1f5f9', 'outline_color': '#cbd5e1'}), "0,00 (inşaat yok)"),
            QgsRendererRange(0.001, 0.60, QgsFillSymbol.createSimple({'color': '#dbeafe', 'outline_color': '#2563eb'}), "0,01-0,60 (düşük emsal)"),
            QgsRendererRange(0.601, 1.20, QgsFillSymbol.createSimple({'color': '#93c5fd', 'outline_color': '#1d4ed8'}), "0,61-1,20 (orta-düşük emsal)"),
            QgsRendererRange(1.201, 2.00, QgsFillSymbol.createSimple({'color': '#fde047', 'outline_color': '#ca8a04'}), "1,21-2,00 (orta emsal)"),
            QgsRendererRange(2.001, 3.50, QgsFillSymbol.createSimple({'color': '#fb923c', 'outline_color': '#ea580c'}), "2,01-3,50 (yüksek emsal)"),
            QgsRendererRange(3.501, 25.0, QgsFillSymbol.createSimple({'color': '#dc2626', 'outline_color': '#991b1b'}), "3,50 üstü (çok yüksek emsal)")
        ]
        self.last_field_out_layer.setRenderer(QgsGraduatedSymbolRenderer("FIILI_KAKS", ranges))
        self.last_field_out_layer.triggerRepaint()
        if self.iface and hasattr(self.iface, "layerTreeView") and self.iface.layerTreeView():
            self.iface.layerTreeView().refreshLayerSymbology(self.last_field_out_layer.id())

    def _apply_style_ort_kat(self):
        if not self.last_field_out_layer or not self.last_field_out_layer.isValid():
            QMessageBox.warning(self, "Tematik stil", "Renklendirilecek ada katmanı yok; önce fiili "
                                                     "nüfusu hesaplayın.")
            return
        ranges = [
            QgsRendererRange(0.0, 0.0, QgsFillSymbol.createSimple({'color': '#f1f5f9', 'outline_color': '#cbd5e1'}), "0 (yapısız ada)"),
            QgsRendererRange(0.1, 1.5, QgsFillSymbol.createSimple({'color': '#e0e7ff', 'outline_color': '#4338ca'}), "1 kat"),
            QgsRendererRange(1.51, 2.5, QgsFillSymbol.createSimple({'color': '#a5b4fc', 'outline_color': '#4338ca'}), "2 kat"),
            QgsRendererRange(2.51, 4.5, QgsFillSymbol.createSimple({'color': '#818cf8', 'outline_color': '#3730a3'}), "3-4 kat"),
            QgsRendererRange(4.51, 6.5, QgsFillSymbol.createSimple({'color': '#f59e0b', 'outline_color': '#b45309'}), "5-6 kat"),
            QgsRendererRange(6.51, 50.0, QgsFillSymbol.createSimple({'color': '#dc2626', 'outline_color': '#991b1b'}), "7 kat ve üstü")
        ]
        self.last_field_out_layer.setRenderer(QgsGraduatedSymbolRenderer("ORT_KAT", ranges))
        self.last_field_out_layer.triggerRepaint()
        if self.iface and hasattr(self.iface, "layerTreeView") and self.iface.layerTreeView():
            self.iface.layerTreeView().refreshLayerSymbology(self.last_field_out_layer.id())

    def _apply_style_open(self):
        if not self.last_field_out_layer or not self.last_field_out_layer.isValid():
            QMessageBox.warning(self, "Tematik stil", "Renklendirilecek ada katmanı yok; önce fiili "
                                                     "nüfusu hesaplayın.")
            return
        ranges = [
            QgsRendererRange(0.0, 25.0, QgsFillSymbol.createSimple({'color': '#ef4444', 'outline_color': '#b91c1c'}), "%0-25 (çok az açık alan)"),
            QgsRendererRange(25.01, 50.0, QgsFillSymbol.createSimple({'color': '#f97316', 'outline_color': '#c2410c'}), "%25-50 (düşük)"),
            QgsRendererRange(50.01, 70.0, QgsFillSymbol.createSimple({'color': '#facc15', 'outline_color': '#a16207'}), "%50-70 (orta)"),
            QgsRendererRange(70.01, 85.0, QgsFillSymbol.createSimple({'color': '#86efac', 'outline_color': '#16a34a'}), "%70-85 (yüksek)"),
            QgsRendererRange(85.01, 100.0, QgsFillSymbol.createSimple({'color': '#22c55e', 'outline_color': '#15803d'}), "%85-100 (geniş, bahçeli)")
        ]
        self.last_field_out_layer.setRenderer(QgsGraduatedSymbolRenderer("ACIK_ALAN_YUZDE", ranges))
        self.last_field_out_layer.triggerRepaint()
        if self.iface and hasattr(self.iface, "layerTreeView") and self.iface.layerTreeView():
            self.iface.layerTreeView().refreshLayerSymbology(self.last_field_out_layer.id())

    def _apply_style_nizam(self):
        if not self.last_field_out_layer or not self.last_field_out_layer.isValid():
            QMessageBox.warning(self, "Tematik stil", "Renklendirilecek ada katmanı yok; önce fiili "
                                                     "nüfusu hesaplayın.")
            return
        categories = [
            QgsRendererCategory("Ayrık", QgsFillSymbol.createSimple({'color': '#3b82f6', 'outline_color': '#1d4ed8'}), "Ayrık"),
            QgsRendererCategory("Bitişik / Blok", QgsFillSymbol.createSimple({'color': '#ef4444', 'outline_color': '#b91c1c'}), "Bitişik / Blok"),
            QgsRendererCategory("Karma (Ayrık + Bitişik)", QgsFillSymbol.createSimple({'color': '#f59e0b', 'outline_color': '#b45309'}), "Karma (Ayrık + Bitişik)"),
            QgsRendererCategory("Boş Ada", QgsFillSymbol.createSimple({'color': '#94a3b8', 'outline_color': '#64748b'}), "Boş Ada")
        ]
        self.last_field_out_layer.setRenderer(QgsCategorizedSymbolRenderer("YAPI_NIZAMI", categories))
        self.last_field_out_layer.triggerRepaint()
        if self.iface and hasattr(self.iface, "layerTreeView") and self.iface.layerTreeView():
            self.iface.layerTreeView().refreshLayerSymbology(self.last_field_out_layer.id())

    def _apply_style_doku(self):
        if not self.last_field_out_layer or not self.last_field_out_layer.isValid():
            QMessageBox.warning(self, "Tematik stil", "Renklendirilecek ada katmanı yok; önce fiili "
                                                     "nüfusu hesaplayın.")
            return
        categories = [
            QgsRendererCategory("Seyrek / Az Katlı Bahçeli", QgsFillSymbol.createSimple({'color': '#10b981', 'outline_color': '#047857'}), "Seyrek / Az Katlı Bahçeli"),
            QgsRendererCategory("Orta Yoğunluklu Doku", QgsFillSymbol.createSimple({'color': '#3b82f6', 'outline_color': '#1d4ed8'}), "Orta Yoğunluklu Doku"),
            QgsRendererCategory("Yüksek Yoğunluklu / Kompakt Blok", QgsFillSymbol.createSimple({'color': '#ef4444', 'outline_color': '#b91c1c'}), "Yüksek Yoğunluklu / Kompakt Blok"),
            QgsRendererCategory("Nokta / Kule Bloklar", QgsFillSymbol.createSimple({'color': '#8b5cf6', 'outline_color': '#6d28d9'}), "Nokta / Kule Bloklar"),
            QgsRendererCategory("Geleneksel / Karma Kentsel Doku", QgsFillSymbol.createSimple({'color': '#f59e0b', 'outline_color': '#b45309'}), "Geleneksel / Karma Kentsel Doku"),
            QgsRendererCategory("Boş / Yapılaşmamış Ada", QgsFillSymbol.createSimple({'color': '#94a3b8', 'outline_color': '#64748b'}), "Boş / Yapılaşmamış Ada")
        ]
        self.last_field_out_layer.setRenderer(QgsCategorizedSymbolRenderer("DOKU_TIPI", categories))
        self.last_field_out_layer.triggerRepaint()
        if self.iface and hasattr(self.iface, "layerTreeView") and self.iface.layerTreeView():
            self.iface.layerTreeView().refreshLayerSymbology(self.last_field_out_layer.id())

    # -----------------------------------------------------------------
    # SAYFA 9: ULAŞIM AĞI, ERİŞİM VE ÖN CEPHE (Ağ)
    # -----------------------------------------------------------------
    def _create_tab_network(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        self._tanim_karti(
            layout, "🌐 Ulaşım ağı ve erişim",
            "Yol ağında erişim ve ağ analizleri.", "t-ag")
        ters_ipucu = QLabel("Dış katmanlar (mevcut durum, OSM) içindir; plan dosyanız: İrdeleme.")
        ters_ipucu.setStyleSheet(text_css("subtle", "8pt", italic=True))
        ters_ipucu.setToolTip("Bu sayfadaki araçlar dış katmanlar içindir; plan dosyanız için İrdeleme sayfasını kullanın.")

        # Plan yol ağını hazırla: Yolorta'yı onarıp düğümler; sonuç aşağıdaki yol ağı kutularında seçilir.
        hazirla_satiri = QHBoxLayout()
        self.btn_yol_agi_hazirla = QPushButton("Plandan yol ağı hazırla")
        self.btn_yol_agi_hazirla.setCursor(_POINTING_HAND)
        self.btn_yol_agi_hazirla.setToolTip(
            "Plan veritabanındaki Yolorta akslarını onarır (eğri, çok parçalı, geçersiz, kopya, açık uç, "
            "düğümlenmemiş kesişme) ve 'Hazır yol ağı' katmanı olarak ekler; veritabanı değişmez. Katman bu "
            "sayfadaki yol ağı kutularında seçilir.")
        self.btn_yol_agi_hazirla.clicked.connect(self._on_yol_agi_hazirla)
        hazirla_satiri.addWidget(self.btn_yol_agi_hazirla)
        ters_ipucu.setText("Dış katmanlar içindir; planınız: İrdeleme.")
        ters_ipucu.setWordWrap(True)
        hazirla_satiri.addWidget(ters_ipucu, 1)
        layout.addLayout(hazirla_satiri)
        self.lbl_yol_agi_ozet = QLabel("")
        self.lbl_yol_agi_ozet.setWordWrap(True)
        self.lbl_yol_agi_ozet.setStyleSheet(text_css("subtle", "8pt", italic=True))
        self.lbl_yol_agi_ozet.setVisible(False)
        layout.addWidget(self.lbl_yol_agi_ozet)

        sub_tabs = QTabWidget()
        sub_tabs.setObjectName("nipNetworkSubTabs")

        def yol_agi_kutusu():
            kutu = QgsMapLayerComboBox()
            kutu.setFilters(katman_suzgeci("cizgi"))
            kutu.setToolTip("Yol aksları (çizgi). Mesafe aks uzunluğundan ölçülür; katmandaki hazır maliyet "
                            "sütunları kullanılmaz.")
            return kutu

        def ipucu_etiketi(metin):
            etiket = QLabel(metin)
            etiket.setStyleSheet(text_css("subtle", "8pt", italic=True))
            return etiket

        # 1. Space Syntax (açısal segment analizi)
        w_syntax = QWidget()
        l_syntax = QVBoxLayout(w_syntax)
        f_syntax = QFormLayout()
        self.cmb_syntax_roads = yol_agi_kutusu()
        f_syntax.addRow("Yol ağı katmanı:", self.cmb_syntax_roads)
        self.txt_syntax_radii = QLineEdit("400, 800, 1200, n")
        self.txt_syntax_radii.setToolTip(
            "Virgülle ayrılmış yarıçaplar (m): 400 ve 800 yaya, 1200 mahalle ölçeği; n bütün ağ "
            "(büyük ağda uzun sürer)")
        f_syntax.addRow("Yarıçaplar (m):", self.txt_syntax_radii)
        l_syntax.addLayout(f_syntax)
        l_syntax.addWidget(ipucu_etiketi("Çıktı: her yarıçap için NAIN (varış potansiyeli) ve NACH (geçiş "
                                         "potansiyeli)."))
        self.btn_run_syntax = QPushButton("Space Syntax çalıştır")
        self.btn_run_syntax.setToolTip("Açısal segment analizi: NAIN ve NACH değerleri yol parçalarına yazılır.")
        self.btn_run_syntax.setObjectName("PrimaryButton")
        self.btn_run_syntax.setCursor(_POINTING_HAND)
        self.btn_run_syntax.clicked.connect(self._on_run_space_syntax)
        l_syntax.addWidget(self.btn_run_syntax)
        l_syntax.addStretch()
        sub_tabs.addTab(w_syntax, "1. Space Syntax")

        # 2. Ağ merkeziliği (aradalık, yakınlık, doğrusallık)
        w_cent = QWidget()
        l_cent = QVBoxLayout(w_cent)
        f_cent = QFormLayout()
        self.cmb_cent_roads = yol_agi_kutusu()
        f_cent.addRow("Yol ağı katmanı:", self.cmb_cent_roads)
        self.txt_cent_radii = QLineEdit("800")
        self.txt_cent_radii.setToolTip(
            "Yarıçap (m): 800 yaya ve ticaret koridorları, 5000 taşıt koridorları; n bütün ağ. "
            "Virgülle birkaç yarıçap yazılırsa her biri ayrı katman üretir.")
        f_cent.addRow("Yarıçap (m):", self.txt_cent_radii)
        self.spn_cent_samples = QSpinBox()
        self.spn_cent_samples.setRange(0, 10000000)
        self.spn_cent_samples.setValue(0)
        self.spn_cent_samples.setSpecialValueText("Otomatik")
        self.spn_cent_samples.setSuffix(" düğüm")
        self.spn_cent_samples.setToolTip(
            "Aradalık (betweenness) için kaynak düğüm sayısı. Otomatik: 5.000 düğüme kadar tam hesap, üstünde "
            "eşit aralıklı 1.000 kaynak. Düğüm sayısından büyük bir sayı tam hesap demektir.")
        f_cent.addRow("Aradalık örneklemi:", self.spn_cent_samples)
        self.chk_cent_edges = QCheckBox("Aks merkezilikleri")
        self.chk_cent_edges.setToolTip("Yol parçalarının (aksların) merkeziliklerini ayrı katman olarak üretir.")
        self.chk_cent_edges.setChecked(True)
        f_cent.addRow(self.chk_cent_edges)
        self.chk_cent_nodes = QCheckBox("Kavşak merkezilikleri")
        self.chk_cent_nodes.setToolTip("Kavşak düğümlerinin merkeziliklerini ayrı katman olarak üretir.")
        self.chk_cent_nodes.setChecked(True)
        f_cent.addRow(self.chk_cent_nodes)
        l_cent.addLayout(f_cent)
        l_cent.addWidget(ipucu_etiketi("Çıktı: aradalık (betweenness), yakınlık (closeness) ve doğrusallık "
                                       "(straightness)."))
        self.btn_run_cent = QPushButton("Merkezilikleri hesapla")
        self.btn_run_cent.setToolTip("Seçilen yarıçaplarda aks ve kavşak merkeziliklerini hesaplar.")
        self.btn_run_cent.setObjectName("PrimaryButton")
        self.btn_run_cent.setCursor(_POINTING_HAND)
        self.btn_run_cent.clicked.connect(self._on_run_network_centrality)
        l_cent.addWidget(self.btn_run_cent)
        l_cent.addStretch()
        sub_tabs.addTab(w_cent, "2. Merkezilik")

        # 3. OD matrisi, rotalar ve engeller
        w_od = QWidget()
        l_od = QVBoxLayout(w_od)
        f_od = QFormLayout()
        self.cmb_od_origins = QgsMapLayerComboBox()
        self.cmb_od_origins.setFilters(katman_suzgeci("nokta"))
        self.cmb_od_origins.setToolTip("Yolculukların başladığı noktalar (ör. konut adası merkezleri ya da ön cephe "
                                       "servis noktaları).")
        f_od.addRow("Başlangıç noktaları:", self.cmb_od_origins)
        self.cmb_od_destinations = QgsMapLayerComboBox()
        self.cmb_od_destinations.setFilters(katman_suzgeci("nokta"))
        self.cmb_od_destinations.setToolTip("Yolculukların gittiği noktalar (ör. donatılar). Başlangıçla aynı katman "
                                            "seçilirse bir noktanın kendisiyle çifti atlanır.")
        f_od.addRow("Hedef noktaları:", self.cmb_od_destinations)
        self.cmb_od_road = yol_agi_kutusu()
        f_od.addRow("Yol ağı katmanı:", self.cmb_od_road)
        self.chk_od_routes = QCheckBox("En kısa yol rotalarını üret")
        self.chk_od_routes.setToolTip("Ağ üzerindeki en kısa yol rotalarını çizgi katmanı olarak üretir.")
        self.chk_od_routes.setChecked(True)
        f_od.addRow(self.chk_od_routes)
        self.chk_od_desire = QCheckBox("Arzu hatları ve engeller")
        self.chk_od_desire.setToolTip("Kuş uçuşu arzu hatlarını ve sapma oranını üretir; 1,5 ve üstü engel sayılır "
                                      "(Hess ve ark. 1997, Dill 2004; İrdeleme OD matrisiyle aynı eşik).")
        self.chk_od_desire.setChecked(True)
        f_od.addRow(self.chk_od_desire)
        l_od.addLayout(f_od)
        l_od.addWidget(ipucu_etiketi("Sapma oranı = ağ mesafesi ÷ kuş uçuşu mesafe; 1,5 ve üstü kopukluk ya da "
                                     "engel işaretidir."))
        self.btn_run_od = QPushButton("OD rotalarını üret")
        self.btn_run_od.setToolTip("OD mesafe matrisini, rotaları ve arzu hatlarını üretir.")
        self.btn_run_od.setObjectName("PrimaryButton")
        self.btn_run_od.setCursor(_POINTING_HAND)
        self.btn_run_od.clicked.connect(self._on_run_od_rotalama)
        l_od.addWidget(self.btn_run_od)
        l_od.addStretch()
        sub_tabs.addTab(w_od, "3. OD ve rota")

        # 4. Yürüme izokronları ve pedshed
        w_iso = QWidget()
        l_iso = QVBoxLayout(w_iso)
        f_iso = QFormLayout()
        self.cmb_iso_facilities = QgsMapLayerComboBox()
        self.cmb_iso_facilities.setFilters(katman_suzgeci("nokta", "poligon"))
        self.cmb_iso_facilities.setToolTip("Donatı noktaları ya da poligonları; poligon donatıya sınırından erişilir.")
        f_iso.addRow("Donatı katmanı:", self.cmb_iso_facilities)
        self.cmb_iso_roads = yol_agi_kutusu()
        f_iso.addRow("Yol ağı katmanı:", self.cmb_iso_roads)
        self.txt_iso_breaks = QLineEdit("400, 800, 1200")
        self.txt_iso_breaks.setToolTip("Virgülle ayrılmış yürüme mesafeleri (m), ör. 200, 400, 600 ya da 400, 800, "
                                       "1200.")
        f_iso.addRow("Yürüme eşikleri (m):", self.txt_iso_breaks)
        self.cmb_iso_method = QComboBox()
        for metin, ipucu in (
                ("Yol tamponu (önerilen)", "Erişilen yol parçaları tamponlanır; alan yol ağını izler."),
                ("İçbükey zarf", "Erişilen noktaların içbükey zarfı."),
                ("Dışbükey zarf", "Erişilen noktaların dışbükey zarfı; alanı en geniş gösterir."),
                ("Ağ ızgarası (Valhalla yöntemi)", "Yol ağı 10 m aralıkla örneklenir, maliyet 10 m hücreli bir ızgaraya "
                 "yayılır (ağdan en fazla 50 m yürüyerek); eşik konturu alan olur. Yolu ve blok kenarlarını izler.")):
            self.cmb_iso_method.addItem(metin)
            self.cmb_iso_method.setItemData(self.cmb_iso_method.count() - 1, ipucu, Qt.ItemDataRole.ToolTipRole)
        self.cmb_iso_method.setToolTip("İzokron poligonunun üretim yöntemi.")
        f_iso.addRow("İzokron yöntemi:", self.cmb_iso_method)
        l_iso.addLayout(f_iso)
        l_iso.addWidget(ipucu_etiketi("Yürüyüş hızı 4,8 km/sa. Pedshed 0,40 altındaki donatı izole sayılır."))
        self.btn_run_iso = QPushButton("İzokronları üret")
        self.btn_run_iso.setToolTip("Yürüme izokronlarını, erişilen yol parçalarını, mevzuat etki dairelerini ve "
                                    "pedshed karnesini üretir.")
        self.btn_run_iso.setObjectName("PrimaryButton")
        self.btn_run_iso.setCursor(_POINTING_HAND)
        self.btn_run_iso.clicked.connect(self._on_run_hizmet_izokron)
        l_iso.addWidget(self.btn_run_iso)
        l_iso.addStretch()
        sub_tabs.addTab(w_iso, "4. İzokron")

        # 5. 2SFCA donatı yeterliliği (kapasite ve mesafe)
        w_fca = QWidget()
        l_fca = QVBoxLayout(w_fca)
        f_fca = QFormLayout()
        self.cmb_fca_facilities = QgsMapLayerComboBox()
        self.cmb_fca_facilities.setFilters(katman_suzgeci("nokta", "poligon"))
        self.cmb_fca_facilities.setToolTip("Donatı noktaları ya da poligonları; poligon donatıya sınırından erişilir.")
        f_fca.addRow("Donatı katmanı:", self.cmb_fca_facilities)
        self.cmb_fca_id_field = QgsFieldComboBox()
        self.cmb_fca_id_field.setAllowEmptyFieldName(True)
        self.cmb_fca_id_field.setToolTip("Donatının adı ya da kimliği (sonuç tablosunda görünür); boşsa sıra numarası.")
        f_fca.addRow("Ad sütunu:", self.cmb_fca_id_field)
        self.cmb_fca_cap_field = QgsFieldComboBox()
        self.cmb_fca_cap_field.setAllowEmptyFieldName(True)
        self.cmb_fca_cap_field.setToolTip("Donatının kapasitesi (ör. öğrenci, yatak, m²). Alan sütunu kapasite diye "
                                          "kendiliğinden seçilmez; değeri boş donatı varsayılan kapasiteyi alır ve "
                                          "uyarılır.")
        f_fca.addRow("Kapasite sütunu:", self.cmb_fca_cap_field)
        self.spn_fca_default_cap = QDoubleSpinBox()
        self.spn_fca_default_cap.setRange(1.0, 1000000.0)
        self.spn_fca_default_cap.setValue(100.0)
        self.spn_fca_default_cap.setSuffix(" birim")
        self.spn_fca_default_cap.setToolTip("Kapasite sütunu seçilmezse ya da değeri boşsa kullanılan kapasite.")
        f_fca.addRow("Varsayılan kapasite:", self.spn_fca_default_cap)
        self.cmb_fca_demand = QgsMapLayerComboBox()
        self.cmb_fca_demand.setFilters(katman_suzgeci("nokta", "poligon"))
        self.cmb_fca_demand.setToolTip("Talep: konut adaları ya da nüfus noktaları; poligonun merkezi ağa bağlanır.")
        f_fca.addRow("Talep katmanı:", self.cmb_fca_demand)
        self.cmb_fca_pop_field = QgsFieldComboBox()
        self.cmb_fca_pop_field.setAllowEmptyFieldName(True)
        self.cmb_fca_pop_field.setToolTip("Talebin nüfusu (zorunlu); alan, yoğunluk ve oran sütunları nüfus diye "
                                          "kendiliğinden seçilmez.")
        f_fca.addRow("Nüfus sütunu:", self.cmb_fca_pop_field)
        self.cmb_fca_roads = yol_agi_kutusu()
        f_fca.addRow("Yol ağı katmanı:", self.cmb_fca_roads)
        self.spn_fca_cost = QDoubleSpinBox()
        self.spn_fca_cost.setRange(50.0, 10000.0)
        self.spn_fca_cost.setValue(800.0)
        self.spn_fca_cost.setSuffix(" m")
        self.spn_fca_cost.setToolTip("Ağ üzerinde azami erişim mesafesi (d0); ötesindeki donatı talebe hizmet vermez.")
        f_fca.addRow("Azami mesafe:", self.spn_fca_cost)
        self.cmb_fca_facilities.layerChanged.connect(self._fca_fac_combo_changed)
        self.cmb_fca_demand.layerChanged.connect(self._fca_dem_combo_changed)
        l_fca.addLayout(f_fca)
        l_fca.addWidget(ipucu_etiketi("Mesafe azalımı exp(−β(d/d0)²), β = 1. Azami mesafede donatıya ulaşamayan "
                                      "talep kırmızıdır."))
        self.btn_run_fca = QPushButton("2SFCA çalıştır")
        self.btn_run_fca.setToolTip("Donatı yükü ve kapasite yeterliliği ile talep kapsamasını hesaplar.")
        self.btn_run_fca.setObjectName("PrimaryButton")
        self.btn_run_fca.setCursor(_POINTING_HAND)
        self.btn_run_fca.clicked.connect(self._on_run_2sfca)
        l_fca.addWidget(self.btn_run_fca)
        l_fca.addStretch()
        sub_tabs.addTab(w_fca, "5. 2SFCA")

        # 6. A/B karşılaştırması (mevcut ve öneri yol ağı)
        w_scen = QWidget()
        l_scen = QVBoxLayout(w_scen)
        f_scen = QFormLayout()
        self.cmb_scen_road_a = yol_agi_kutusu()
        self.cmb_scen_road_a.setToolTip("A: mevcut (ya da meri) yol ağı.")
        f_scen.addRow("A: mevcut yol ağı:", self.cmb_scen_road_a)
        self.cmb_scen_road_b = yol_agi_kutusu()
        self.cmb_scen_road_b.setToolTip("B: öneri yol ağı. Aynı aks iki ağda da varsa eşlenir; A ile B aynıysa fark "
                                        "çıkmaz.")
        f_scen.addRow("B: öneri yol ağı:", self.cmb_scen_road_b)
        self.spn_scen_radius = QDoubleSpinBox()
        self.spn_scen_radius.setRange(200.0, 5000.0)
        self.spn_scen_radius.setValue(800.0)
        self.spn_scen_radius.setSuffix(" m")
        self.spn_scen_radius.setToolTip("İki ağda NACH ve NAIN bu yarıçapla hesaplanıp karşılaştırılır.")
        f_scen.addRow("Kıyas yarıçapı:", self.spn_scen_radius)
        l_scen.addLayout(f_scen)
        l_scen.addWidget(ipucu_etiketi("Çıktı: NACH ve NAIN farkı ile plan kararı grupları (kademelenme, "
                                       "yayalaştırma, yeni bağlantı)."))
        self.btn_run_scen = QPushButton("A/B fark haritası")
        self.btn_run_scen.setToolTip("A ve B ağlarını karşılaştırır; fark haritasını ve karşılaştırma karnesini üretir.")
        self.btn_run_scen.setObjectName("PrimaryButton")
        self.btn_run_scen.setCursor(_POINTING_HAND)
        self.btn_run_scen.clicked.connect(self._on_run_scenario_compare)
        l_scen.addWidget(self.btn_run_scen)
        l_scen.addStretch()
        sub_tabs.addTab(w_scen, "6. A/B")

        # 7. Ön cephe ve servis noktası
        w_cephe = QWidget()
        l_cephe = QVBoxLayout(w_cephe)
        f_cephe = QFormLayout()
        self.cmb_cephe_poly = QgsMapLayerComboBox()
        self.cmb_cephe_poly.setFilters(katman_suzgeci("poligon"))
        self.cmb_cephe_poly.setToolTip("Ön cephesi bulunacak ada, parsel ya da bina poligonları.")
        f_cephe.addRow("Ada, parsel ya da bina:", self.cmb_cephe_poly)
        self.cmb_cephe_road = yol_agi_kutusu()
        f_cephe.addRow("Yol ağı katmanı:", self.cmb_cephe_road)
        self.spn_cephe_dist = QDoubleSpinBox()
        self.spn_cephe_dist.setRange(5.0, 500.0)
        self.spn_cephe_dist.setValue(100.0)
        self.spn_cephe_dist.setSuffix(" m")
        self.spn_cephe_dist.setToolTip("Poligon ile yol arasındaki en büyük uzaklık; daha uzaktaki yol ön cephe "
                                       "sayılmaz.")
        f_cephe.addRow("Azami arama mesafesi:", self.spn_cephe_dist)
        l_cephe.addLayout(f_cephe)
        l_cephe.addWidget(ipucu_etiketi("Servis noktaları OD sekmesinde başlangıç katmanı olarak seçilir."))
        self.btn_run_cephe = QPushButton("Ön cepheleri üret")
        self.btn_run_cephe.setToolTip("Ön cephe parçalarını ve servis noktalarını üretir.")
        self.btn_run_cephe.setObjectName("PrimaryButton")
        self.btn_run_cephe.setCursor(_POINTING_HAND)
        self.btn_run_cephe.clicked.connect(self._on_run_on_cephe)
        l_cephe.addWidget(self.btn_run_cephe)
        l_cephe.addStretch()
        sub_tabs.addTab(w_cephe, "7. Ön cephe")

        layout.addWidget(sub_tabs)
        layout.addStretch(1)
        return tab

    # -----------------------------------------------------------------
    # NETWORK ANALİZ TETİKLEYİCİLERİ
    # -----------------------------------------------------------------
    #: Ağ sayfası çıktılarının katman ağacındaki grubu; her araç bir alt grup.
    AG_GRUBU = "Ulaşım ve ağ analizleri"
    #: Bu parça sayısının üstünde Space Syntax ve merkezilik süreyi söyleyip onay ister.
    AG_BUYUK_PARCA = 5000

    def _ag_katman(self, kutu, baslik, ne):
        """Kutudaki geçerli vektör katmanı; yoksa "<ne> seçin." uyarısı ve None."""
        katman = kutu.currentLayer()
        if not katman or not isinstance(katman, QgsVectorLayer) or not katman.isValid():
            QMessageBox.warning(self, baslik, f"{ne} seçin.")
            return None
        return katman

    @staticmethod
    def _ag_sure_metni(saniye: float) -> str:
        from .core.arayuz import sayi
        if saniye < 90.0:
            return f"{sayi(max(1, round(saniye)))} saniye"
        if saniye < 90.0 * 60.0:
            return f"{sayi(round(saniye / 60.0))} dakika"
        return f"{sayi(saniye / 3600.0, 1)} saat"

    @contextlib.contextmanager
    def _ag_bekle(self):
        """Süre ölçümü gibi kısa ama ilerlemesiz işlerde bekleme imleci."""
        from qgis.PyQt.QtWidgets import QApplication
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            yield
        finally:
            QApplication.restoreOverrideCursor()

    def _ag_buyuk_ag_onayi(self, baslik, parca, saniye, ek="") -> bool:
        """Büyük ağda tahmini süreyi söyler, onay ister; onaylanırsa True."""
        from .core.arayuz import sayi
        metin = (f"Yol ağında {sayi(parca)} parça var. {baslik} bu bilgisayarda yaklaşık "
                 f"{self._ag_sure_metni(saniye)} sürer. Bu sürede QGIS meşgul kalır; ilerleme "
                 "penceresindeki İptal düğmesiyle durdurabilirsiniz.")
        if ek:
            metin += "\n\n" + ek
        metin += "\n\nDevam edilsin mi?"
        yanit = QMessageBox.question(
            self, baslik, metin,
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        return yanit == QMessageBox.StandardButton.Ok

    def _ag_grubuna_koy(self, katmanlar, alt_grup):
        """Katmanları "Ulaşım ve ağ analizleri" grubunun ``alt_grup`` alt grubuna taşır.

        ``katmanlar`` üstten alta sırasıyladır. Önceki koşunun aynı adlı katmanının yerine geçen
        katman zaten gruptadır ve yerinde kalır (core.arayuz.katman_ekle)."""
        proje = QgsProject.instance()
        kok = proje.layerTreeRoot()
        grup = kok.findGroup(self.AG_GRUBU)
        if grup is None:
            grup = kok.insertGroup(0, self.AG_GRUBU)
        alt = grup.findGroup(alt_grup)
        if alt is None:
            alt = grup.addGroup(alt_grup)
        for katman in katmanlar:
            if katman is None or alt.findLayer(katman.id()) is not None:
                continue
            dugum = kok.findLayer(katman.id())
            if dugum is None or dugum.parent() is None:
                continue
            ebeveyn = dugum.parent()
            alt.addChildNode(dugum.clone())
            ebeveyn.removeChildNode(dugum)

    def _ag_calistir(self, algoritma, parametreler, baslik, katmanlar, stiller=None, alt_grup=None,
                     sira=None):
        """Ağ aracını ortak işlem çalıştırıcıyla koşar (core.arayuz.islem_calistir).

        İlerleme penceresi ve İptal düğmesi vardır; iptalde katman eklenmez; algoritmanın uyarıları
        döner. ``katmanlar``: {çıktı: katman adı}; ``stiller``: {çıktı: stil işlevi(katman)};
        ``sira``: katman ağacında üstten alta çıktı sırası. Başarıda katmanlar "Ulaşım ve ağ
        analizleri" grubunun ``alt_grup`` alt grubuna konur. Döndürür (ok, sonuçlar, uyarılar)."""
        from .core.arayuz import IPTAL_METNI, islem_calistir

        def hazirla(anahtar, katman):
            stil = (stiller or {}).get(anahtar)
            if stil is not None:
                stil(katman)

        ok, sonuc, uyarilar = islem_calistir(self, algoritma, parametreler, baslik=baslik,
                                             katmanlar=katmanlar, hazirla=hazirla)
        if ok:
            anahtarlar = sira or list(katmanlar)
            self._ag_grubuna_koy([sonuc.get(a) for a in anahtarlar if isinstance(sonuc.get(a), QgsVectorLayer)],
                                 alt_grup or baslik)
        elif IPTAL_METNI in uyarilar and self.iface:
            self.iface.messageBar().pushInfo(baslik, "İşlem iptal edildi; katman eklenmedi.")
        return ok, sonuc, uyarilar

    @staticmethod
    def _ag_say(katman, alan, deger) -> int:
        """Katmanda ``alan`` = ``deger`` olan nesne sayısı (alan yoksa 0)."""
        if katman is None or katman.fields().indexOf(alan) < 0:
            return 0
        idx = katman.fields().indexOf(alan)
        return sum(1 for f in katman.getFeatures(ozellik_istegi([idx], geometri=False)) if f.attribute(idx) == deger)

    @staticmethod
    def _syntax_stil_alani(yaricaplar) -> str:
        """Space Syntax katmanının renklendirileceği alan: NACH_800 varsa o, yoksa ilk yarıçap."""
        from .core.planx_engine import syntax
        etiketler = [syntax.radius_label(r) for r in yaricaplar]
        return "NACH_800" if "800" in etiketler else f"NACH_{etiketler[0]}"

    def _on_run_space_syntax(self):
        from qgis.core import QgsProcessingException

        from .algorithms.alg_space_syntax import parse_radii_text, sure_tahmini
        from .core.arayuz import sayi, uyari_metni
        baslik = "Space Syntax"
        road_layer = self._ag_katman(self.cmb_syntax_roads, baslik, "Yol ağı katmanı")
        if road_layer is None:
            return
        radii_text = self.txt_syntax_radii.text().strip() or "400, 800, 1200, n"
        try:
            radii = parse_radii_text(radii_text)
        except QgsProcessingException as exc:  # Türkçe ileti
            QMessageBox.warning(self, baslik, str(exc))
            return
        if road_layer.featureCount() > self.AG_BUYUK_PARCA:
            with self._ag_bekle():
                saniye, _n = sure_tahmini(road_layer, radii, QgsProject.instance().transformContext())
            ek = ("Global yarıçap (n) en uzun kısımdır; yalnız metrik yarıçaplar ya da çalışma alanına "
                  "kırpılmış bir ağ çok daha kısa sürer.") if None in radii else ""
            if not self._ag_buyuk_ag_onayi(baslik, road_layer.featureCount(), saniye, ek):
                return
        alan = self._syntax_stil_alani(radii)
        ad = f"Space Syntax - NAIN ve NACH ({road_layer.name()})"
        params = {'NETWORK': road_layer, 'RADII': radii_text, 'OUTPUT': 'TEMPORARY_OUTPUT'}
        self.btn_run_syntax.setEnabled(False)
        try:
            ok, sonuc, uyarilar = self._ag_calistir(
                "pln3113:nip_space_syntax", params, baslik, {"OUTPUT": ad},
                {"OUTPUT": lambda k: style_space_syntax(k, alan)})
        finally:
            self.btn_run_syntax.setEnabled(True)
        if not ok:
            return
        katman = sonuc["OUTPUT"]
        QMessageBox.information(
            self, baslik,
            f"Space Syntax tamamlandı: {sayi(katman.featureCount())} segment, yarıçaplar {radii_text} m.\n"
            f"Harita {alan} değerine göre eşit sayıda segment içeren beş dilimle renklendirildi. "
            "NAIN varış, NACH geçiş potansiyelidir." + uyari_metni(uyarilar))

    def _on_run_network_centrality(self):
        from qgis.core import QgsProcessingException

        from .algorithms.alg_network_centrality import BUYUK_AG_DUGUM, BUYUK_AG_ORNEK, sure_tahmini
        from .core.arayuz import sayi, uyari_metni
        from .core.planx_engine.planx_base import parse_number_list
        baslik = "Ağ merkeziliği"
        road_layer = self._ag_katman(self.cmb_cent_roads, baslik, "Yol ağı katmanı")
        if road_layer is None:
            return
        aks, kavsak = self.chk_cent_edges.isChecked(), self.chk_cent_nodes.isChecked()
        if not aks and not kavsak:
            QMessageBox.warning(self, baslik, "Aks ya da kavşak merkeziliklerinden en az birini işaretleyin.")
            return
        radii_text = self.txt_cent_radii.text().strip() or "800"
        try:
            radii = parse_number_list(radii_text, "Yarıçap", "800 ya da 800, n", allow_global=True,
                                      unit_suffixes=("m",))
        except QgsProcessingException as exc:  # Türkçe ileti
            QMessageBox.warning(self, baslik, str(exc))
            return
        ornek = self.spn_cent_samples.value()
        if road_layer.featureCount() > self.AG_BUYUK_PARCA:
            toplam, dugum = 0.0, 0
            with self._ag_bekle():
                for r in radii:
                    saniye, dugum = sure_tahmini(road_layer, r, ornek or BUYUK_AG_ORNEK,
                                                 QgsProject.instance().transformContext())
                    toplam += saniye
            ek = ""
            if ornek == 0 and dugum > BUYUK_AG_DUGUM:
                ornek = BUYUK_AG_ORNEK
                ek = (f"Ağda {sayi(dugum)} düğüm var: betweenness eşit aralıklı {sayi(ornek)} kaynak "
                      "düğümle örneklenir. Tam hesap için örneklemi düğüm sayısından büyük girin.")
            if not self._ag_buyuk_ag_onayi(baslik, road_layer.featureCount(), toplam, ek):
                return
        satirlar, tum_uyarilar = [], []
        self.btn_run_cent.setEnabled(False)
        try:
            for r in radii:
                lab = "n" if r is None else f"{r:g}"
                katmanlar = {}
                if aks:
                    katmanlar["EDGES"] = f"Ağ merkeziliği R{lab} - akslar ({road_layer.name()})"
                if kavsak:
                    katmanlar["NODES"] = f"Ağ merkeziliği R{lab} - kavşaklar ({road_layer.name()})"
                params = {'NETWORK': road_layer, 'RADIUS': r or 0.0, 'SAMPLES': ornek,
                          'EDGES': 'TEMPORARY_OUTPUT' if aks else None,
                          'NODES': 'TEMPORARY_OUTPUT' if kavsak else None}
                ok, sonuc, uyarilar = self._ag_calistir(
                    "pln3113:nip_network_centrality", params, f"{baslik} (R = {lab} m)", katmanlar,
                    {"EDGES": lambda k: style_od_and_centrality(centrality_layer=k),
                     "NODES": lambda k: style_od_and_centrality(centrality_layer=k)},
                    alt_grup=baslik, sira=["NODES", "EDGES"])
                tum_uyarilar += uyarilar
                if not ok:
                    return
                parca = []
                if aks:
                    parca.append(f"{sayi(sonuc['EDGES'].featureCount())} aks")
                if kavsak:
                    parca.append(f"{sayi(sonuc['NODES'].featureCount())} kavşak düğümü")
                satirlar.append(f"R = {lab} m: " + ", ".join(parca))
        finally:
            self.btn_run_cent.setEnabled(True)
        orneklem = (f"Betweenness {sayi(ornek)} eşit aralıklı kaynak düğümle örneklendi."
                    if ornek else "Betweenness tam hesaplandı.")
        QMessageBox.information(
            self, baslik,
            "Ağ merkeziliği tamamlandı.\n" + "\n".join(satirlar) + f"\n{orneklem} Akslar ve kavşaklar "
            "betw_norm değerine göre eşit sayıda nesne içeren beş dilimle renklendirildi."
            + uyari_metni(tum_uyarilar))

    def _on_run_od_rotalama(self):
        from .core.arayuz import sayi, uyari_metni
        baslik = "OD matrisi ve rota"
        orig_layer = self._ag_katman(self.cmb_od_origins, baslik, "Başlangıç noktaları katmanı")
        if orig_layer is None:
            return
        dest_layer = self._ag_katman(self.cmb_od_destinations, baslik, "Hedef noktaları katmanı")
        if dest_layer is None:
            return
        road_layer = self._ag_katman(self.cmb_od_road, baslik, "Yol ağı katmanı")
        if road_layer is None:
            return
        rota, arzu = self.chk_od_routes.isChecked(), self.chk_od_desire.isChecked()
        params = {
            'NETWORK': road_layer,
            'ORIGINS': orig_layer,
            'DESTINATIONS': dest_layer,
            'OUTPUT_DESIRE': 'TEMPORARY_OUTPUT' if arzu else None,
            'OUTPUT_ROUTES': 'TEMPORARY_OUTPUT' if rota else None,
            'OUTPUT_MATRIX': 'TEMPORARY_OUTPUT',
        }
        cift = f"{orig_layer.name()} - {dest_layer.name()}"
        katmanlar = {"OUTPUT_MATRIX": f"OD mesafe matrisi ({cift})"}
        if rota:
            katmanlar["OUTPUT_ROUTES"] = f"En kısa ağ rotaları ({cift})"
        if arzu:
            katmanlar["OUTPUT_DESIRE"] = f"Arzu hatları ve engeller ({cift})"
        self.btn_run_od.setEnabled(False)
        try:
            ok, sonuc, uyarilar = self._ag_calistir(
                "pln3113:nip_od_rotalama", params, baslik, katmanlar,
                {"OUTPUT_ROUTES": lambda k: style_od_and_centrality(routes_layer=k),
                 "OUTPUT_DESIRE": style_detour_barrier},
                sira=["OUTPUT_ROUTES", "OUTPUT_DESIRE", "OUTPUT_MATRIX"])
        finally:
            self.btn_run_od.setEnabled(True)
        if not ok:
            return
        matris = sonuc.get("OUTPUT_MATRIX")
        satir = matris.featureCount() if matris is not None else 0
        engel = self._ag_say(matris, "is_barrier", 1)
        kopuk = self._ag_say(matris, "ulasilamaz", 1)
        metin = (f"OD matrisi tamamlandı: {sayi(satir)} çift.\n"
                 f"Sapma oranı 1,5 ve üstü olan {sayi(engel - kopuk)} çift engel sayıldı "
                 "(arzu hatlarında kırmızı kesikli).")
        if kopuk:
            metin += f"\n{sayi(kopuk)} çift yol ağı üzerinden ulaşılamaz (ulasilamaz = 1)."
        QMessageBox.information(self, baslik, metin + uyari_metni(uyarilar))

    def _on_run_hizmet_izokron(self):
        from qgis.core import QgsProcessingException

        from .algorithms.alg_service_areas import ALL_LABEL, parse_breaks
        from .core.arayuz import sayi, uyari_metni
        baslik = "Yürüme izokronları"
        fac_layer = self._ag_katman(self.cmb_iso_facilities, baslik, "Donatı katmanı")
        if fac_layer is None:
            return
        road_layer = self._ag_katman(self.cmb_iso_roads, baslik, "Yol ağı katmanı")
        if road_layer is None:
            return
        breaks_text = self.txt_iso_breaks.text().strip() or "400, 800, 1200"
        try:
            esikler = parse_breaks(breaks_text)
        except QgsProcessingException as exc:  # Türkçe ileti
            QMessageBox.warning(self, baslik, str(exc))
            return
        params = {
            'NETWORK': road_layer,
            'FACILITIES': fac_layer,
            'BREAKS': breaks_text,
            'METHOD': self.cmb_iso_method.currentIndex(),
            'AREAS': 'TEMPORARY_OUTPUT',
            'CIRCLES': 'TEMPORARY_OUTPUT',
            'EDGES': 'TEMPORARY_OUTPUT',
            'SUMMARY': 'TEMPORARY_OUTPUT'
        }
        katmanlar = {
            "SUMMARY": f"Pedshed erişilebilirlik karnesi ({fac_layer.name()})",
            "EDGES": f"Erişilen yol parçaları ({fac_layer.name()})",
            "AREAS": f"Yürüme izokronları ({fac_layer.name()})",
            "CIRCLES": f"Mevzuat etki daireleri ({fac_layer.name()})",
        }
        self.btn_run_iso.setEnabled(False)
        try:
            ok, sonuc, uyarilar = self._ag_calistir(
                "pln3113:nip_hizmet_izokron", params, baslik, katmanlar,
                {"AREAS": lambda k: style_isochrone_bands(k, custom_breaks=esikler),
                 "EDGES": lambda k: style_service_area(roads_layer=k),
                 "CIRCLES": lambda k: style_service_area(buffer_layer=k)})
        finally:
            self.btn_run_iso.setEnabled(True)
        if not ok:
            return
        satirlar = []
        ozet = sonuc.get("SUMMARY")
        if ozet is not None:
            for f in sorted((f for f in ozet.getFeatures() if f["donati"] == ALL_LABEL),
                            key=lambda f: f["mesafe_m"]):
                satirlar.append(f"{sayi(f['mesafe_m'])} m ({sayi(f['sure_dk'], 1)} dk): pedshed "
                                f"{sayi(f['pedshed'], 2)}, erişilen yol {sayi(f['yol_uzunlugu_m'])} m")
        QMessageBox.information(
            self, baslik,
            "Yürüme izokronları tamamlandı (4,8 km/sa yürüyüş).\n" + "\n".join(satirlar)
            + "\nPedshed 0,40 altındaki donatılar 'İzole' etiketlendi." + uyari_metni(uyarilar))

    def _on_fca_fac_layer_changed(self, layer):
        """Donatı katmanı seçilince ad ve kapasite sütunlarını ortak tahminle seçer.

        Türkçe harf ve büyük-küçük harf duyarsızdır (KAPASİTE, Kapasite); alan_m2 gibi ölçü
        sütunları kapasite diye seçilmez, uygun sütun yoksa kutu boş kalır."""
        if not layer or not isinstance(layer, QgsVectorLayer) or not layer.isValid():
            self.cmb_fca_id_field.setLayer(None)
            self.cmb_fca_cap_field.setLayer(None)
            return
        from .algorithms.alg_facility_adequacy import KAPASITE_ADAYLARI, KIMLIK_ADAYLARI
        sutun_kutusunu_ayarla(self.cmb_fca_id_field, layer, KIMLIK_ADAYLARI, yasak=())
        sutun_kutusunu_ayarla(self.cmb_fca_cap_field, layer, KAPASITE_ADAYLARI, tur="sayi")

    def _on_fca_dem_layer_changed(self, layer):
        """Talep katmanı seçilince nüfus sütununu ortak tahminle seçer (NÜFUS, FIILI_TAHMINI_NUFUS).

        Alan, yoğunluk ve oran sütunları nüfus diye seçilmez; uygun sütun yoksa kutu boş kalır ve
        çalıştırırken nüfus sütunu istenir."""
        if not layer or not isinstance(layer, QgsVectorLayer) or not layer.isValid():
            self.cmb_fca_pop_field.setLayer(None)
            return
        from .algorithms.alg_facility_adequacy import NUFUS_ADAYLARI, NUFUS_YASAK
        from .core.arayuz import ALAN_BENZERI
        sutun_kutusunu_ayarla(self.cmb_fca_pop_field, layer, NUFUS_ADAYLARI, tur="sayi",
                              yasak=ALAN_BENZERI + NUFUS_YASAK)

    def _on_run_2sfca(self):
        from .algorithms.alg_facility_adequacy import DURUM_ASIRI, DURUM_KULLANILMAYAN
        from .core.arayuz import sayi, uyari_metni, yuzde
        baslik = "2SFCA"
        fac_layer = self._ag_katman(self.cmb_fca_facilities, baslik, "Donatı katmanı")
        if fac_layer is None:
            return
        dem_layer = self._ag_katman(self.cmb_fca_demand, baslik, "Talep (nüfus) katmanı")
        if dem_layer is None:
            return
        road_layer = self._ag_katman(self.cmb_fca_roads, baslik, "Yol ağı katmanı")
        if road_layer is None:
            return

        fac_id = self.cmb_fca_id_field.currentField().strip() or None
        cap_field = self.cmb_fca_cap_field.currentField().strip() or None
        pop_field = self.cmb_fca_pop_field.currentField().strip() or None
        default_cap = self.spn_fca_default_cap.value()
        if not pop_field:
            QMessageBox.warning(
                self, baslik,
                "Nüfus sütununu seçin. 2SFCA her talep noktasını nüfusuyla tartar; sütun boş "
                "kalırsa her ada 1 kişi sayılır.")
            return

        is_dem_poly = (QgsWkbTypes.geometryType(dem_layer.wkbType()) == QgsWkbTypes.GeometryType.PolygonGeometry)
        is_fac_poly = (QgsWkbTypes.geometryType(fac_layer.wkbType()) == QgsWkbTypes.GeometryType.PolygonGeometry)
        esik = self.spn_fca_cost.value()
        params = {
            'NETWORK': road_layer,
            'FACILITIES': fac_layer,
            'FACILITY_ID': fac_id,
            'CAPACITY_FIELD': cap_field,
            'DEFAULT_CAPACITY': default_cap,
            'DEMAND': dem_layer,
            'POP_FIELD': pop_field,
            'MAX_COST': esik,
            'FCA_DECAY': 1.0,
            'OUT_FACILITIES': 'TEMPORARY_OUTPUT',
            'OUT_DEMAND': 'TEMPORARY_OUTPUT',
            'OUT_DEMAND_POINTS': 'TEMPORARY_OUTPUT' if is_dem_poly else None,
            'OUT_FACILITY_POINTS': 'TEMPORARY_OUTPUT' if is_fac_poly else None,
        }
        katmanlar = {"OUT_FACILITIES": f"2SFCA donatı yeterliliği ({fac_layer.name()})",
                     "OUT_DEMAND": f"2SFCA talep kapsaması ({dem_layer.name()})"}
        if is_fac_poly:
            katmanlar["OUT_FACILITY_POINTS"] = f"2SFCA donatı giriş noktaları ({fac_layer.name()})"
        if is_dem_poly:
            katmanlar["OUT_DEMAND_POINTS"] = f"2SFCA talep merkez noktaları ({dem_layer.name()})"
        self.btn_run_fca.setEnabled(False)
        try:
            ok, sonuc, uyarilar = self._ag_calistir(
                "pln3113:nip_2sfca_yeterlilik", params, baslik, katmanlar,
                {"OUT_FACILITIES": style_facility_adequacy_points,
                 "OUT_FACILITY_POINTS": style_facility_adequacy_points,
                 "OUT_DEMAND": style_fca_demand_points,
                 "OUT_DEMAND_POINTS": style_fca_demand_points},
                sira=["OUT_FACILITY_POINTS", "OUT_FACILITIES", "OUT_DEMAND_POINTS", "OUT_DEMAND"])
        finally:
            self.btn_run_fca.setEnabled(True)
        if not ok:
            return
        talep, donati = sonuc["OUT_DEMAND"], sonuc["OUT_FACILITIES"]
        toplam_ada = talep.featureCount()
        kapsanan_ada, toplam_nufus, kapsanan_nufus = 0, 0.0, 0.0
        pop_idx = talep.fields().indexOf(pop_field)
        kap_idx = talep.fields().indexOf("kapsandi")
        sutunlar = [i for i in (pop_idx, kap_idx) if i >= 0]
        for f in talep.getFeatures(ozellik_istegi(sutunlar, geometri=False)):
            nufus = f.attribute(pop_idx) if pop_idx >= 0 else None
            try:
                nufus = float(nufus) if nufus is not None else 0.0
            except (TypeError, ValueError):
                nufus = 0.0
            toplam_nufus += nufus
            if kap_idx >= 0 and f.attribute(kap_idx) == 1:
                kapsanan_ada += 1
                kapsanan_nufus += nufus
        asiri = self._ag_say(donati, "durum", DURUM_ASIRI)
        bos = self._ag_say(donati, "durum", DURUM_KULLANILMAYAN)
        metin = (
            f"2SFCA tamamlandı (azami mesafe {sayi(esik)} m).\n"
            f"Kapsanan ada: {sayi(kapsanan_ada)} / {sayi(toplam_ada)} "
            f"({yuzde(kapsanan_ada / toplam_ada if toplam_ada else 0.0, oran=True)})\n"
            f"Kapsanan nüfus: {sayi(kapsanan_nufus)} / {sayi(toplam_nufus)} "
            f"({yuzde(kapsanan_nufus / toplam_nufus if toplam_nufus else 0.0, oran=True)})\n"
            f"Aşırı yüklü donatı: {sayi(asiri)} / {sayi(donati.featureCount())}; kullanılmayan: {sayi(bos)}.\n"
            "Durum her adanın en yakın donatıya atanmasıyla bulunur (atanan nüfus / kapasite); "
            "arz_orani_R ve fca_erisim_skoru 2SFCA değerleridir.")
        QMessageBox.information(self, baslik, metin + uyari_metni(uyarilar))

    def _on_run_scenario_compare(self):
        from .algorithms import alg_scenario_compare as sc
        from .core.arayuz import sayi, uyari_metni
        baslik = "A/B senaryo karşılaştırması"
        road_a = self._ag_katman(self.cmb_scen_road_a, baslik, "A (mevcut) yol ağı katmanı")
        if road_a is None:
            return
        road_b = self._ag_katman(self.cmb_scen_road_b, baslik, "B (öneri) yol ağı katmanı")
        if road_b is None:
            return
        radius = self.spn_scen_radius.value()
        params = {
            'NETWORK_A': road_a,
            'NETWORK_B': road_b,
            'RADIUS': radius,
            'DIFF_NETWORK': 'TEMPORARY_OUTPUT',
            'SUMMARY_TABLE': 'TEMPORARY_OUTPUT'
        }
        katmanlar = {"DIFF_NETWORK": f"A/B fark haritası ({road_a.name()} - {road_b.name()})",
                     "SUMMARY_TABLE": "A/B karşılaştırma karnesi (tablo)"}
        self.btn_run_scen.setEnabled(False)
        try:
            ok, sonuc, uyarilar = self._ag_calistir(
                "pln3113:nip_scenario_compare", params, baslik, katmanlar,
                {"DIFF_NETWORK": style_scenario_diff_network}, sira=["DIFF_NETWORK", "SUMMARY_TABLE"])
        finally:
            self.btn_run_scen.setEnabled(True)
        if not ok:
            return
        fark = sonuc["DIFF_NETWORK"]
        say = {}
        grup_idx = fark.fields().indexOf("plan_karar_grubu")
        if grup_idx >= 0:
            for f in fark.getFeatures(ozellik_istegi([grup_idx], geometri=False)):
                val = f.attribute(grup_idx)
                say[val] = say.get(val, 0) + 1
        yeni = say.get("Stratejik Yeni Bağlantı Aksı", 0) + say.get("İşlemeyen Öneri Yol (Kademelenme Revizyonu)", 0)
        QMessageBox.information(
            self, baslik,
            f"A/B karşılaştırması tamamlandı (R = {sayi(radius)} m).\n"
            f"Yük artışı (kademelenme revizyonu): {sayi(say.get(sc.DECISION_UPGRADE, 0))} aks\n"
            f"Sakinleşen (yayalaştırma): {sayi(say.get(sc.DECISION_CALM, 0))} aks\n"
            f"Değişmeyen: {sayi(say.get('Mevcut Karakter Korunacak', 0))} aks\n"
            f"B'de yeni: {sayi(yeni)} aks; A'dan kaldırılan: {sayi(say.get('Yayalaştırma / Yol Kapatma', 0))} aks"
            + uyari_metni(uyarilar))

    #: "Plandan yol ağı hazırla" sonucunun seçileceği Ağ sayfası yol ağı kutuları (A/B'nin B'si hariç:
    #: öneri ağı ayrı seçilir).
    _YOL_AGI_KUTULARI = ("cmb_syntax_roads", "cmb_cent_roads", "cmb_od_road", "cmb_iso_roads", "cmb_fca_roads",
                         "cmb_scen_road_a", "cmb_cephe_road")

    def _on_yol_agi_hazirla(self):
        """Plan Yolorta'sından hazır yol ağı: İptal düğmeli ilerleme, "Ulaşım ve ağ analizleri / Ağ" grubu,
        sayfadaki yol ağı kutularında seçim."""
        from .core.arayuz import uyari_metni
        from .core.yol_agi_hazirla import KATMAN_ADI, YolAgiHatasi, varsayilan_yolorta
        baslik = "Plan yol ağını hazırla"
        try:
            varsayilan_yolorta()
        except YolAgiHatasi as hata:
            QMessageBox.warning(self, baslik, str(hata))
            return
        params = {"INPUT": None, "TOLERANCE": 0.5, "OTOYOL_HARIC": False, "OUTPUT": "TEMPORARY_OUTPUT"}
        self.btn_yol_agi_hazirla.setEnabled(False)
        try:
            ok, sonuc, uyarilar = self._ag_calistir("pln3113:nip_yol_agi_hazirla", params, baslik,
                                                    {"OUTPUT": KATMAN_ADI}, alt_grup="Ağ")
        finally:
            self.btn_yol_agi_hazirla.setEnabled(True)
        if not ok:
            return
        katman = sonuc.get("OUTPUT")
        if isinstance(katman, QgsVectorLayer):
            for ad in self._YOL_AGI_KUTULARI:
                kutu = getattr(self, ad, None)
                if kutu is not None:
                    kutu.setLayer(katman)
        ozet = str(sonuc.get("RAPOR") or "")
        self.lbl_yol_agi_ozet.setText(ozet + uyari_metni(uyarilar))
        self.lbl_yol_agi_ozet.setVisible(True)
        if self.iface:
            self.iface.messageBar().pushSuccess(baslik, ozet)

    def _on_run_on_cephe(self):
        from .core.arayuz import sayi, uyari_metni
        baslik = "Ön cephe"
        poly_layer = self._ag_katman(self.cmb_cephe_poly, baslik, "Ada, parsel ya da bina katmanı")
        if poly_layer is None:
            return
        road_layer = self._ag_katman(self.cmb_cephe_road, baslik, "Yol ağı katmanı")
        if road_layer is None:
            return
        params = {
            'INPUT_POLYGONS': poly_layer,
            'INPUT_ROADS': road_layer,
            'MAX_DISTANCE': self.spn_cephe_dist.value(),
            'OUTPUT_LINES': 'TEMPORARY_OUTPUT',
            'OUTPUT_POINTS': 'TEMPORARY_OUTPUT'
        }
        katmanlar = {"OUTPUT_POINTS": f"Ön cephe servis noktaları ({poly_layer.name()})",
                     "OUTPUT_LINES": f"Servis bağlantı çizgileri ({poly_layer.name()})"}
        self.btn_run_cephe.setEnabled(False)
        try:
            ok, sonuc, uyarilar = self._ag_calistir(
                "pln3113:on_cephe_ve_servis_noktasi_bulucu",
                params, baslik, katmanlar,
                {"OUTPUT_POINTS": lambda k: style_front_facade(points_layer=k),
                 "OUTPUT_LINES": lambda k: style_front_facade(lines_layer=k)})
        finally:
            self.btn_run_cephe.setEnabled(True)
        if not ok:
            return
        noktalar, cizgiler = sonuc.get("OUTPUT_POINTS"), sonuc.get("OUTPUT_LINES")
        if noktalar is not None:
            self.cmb_od_origins.setLayer(noktalar)
        QMessageBox.information(
            self, baslik,
            f"Ön cephe tamamlandı: {sayi(noktalar.featureCount() if noktalar else 0)} servis noktası, "
            f"{sayi(cizgiler.featureCount() if cizgiler else 0)} bağlantı çizgisi "
            f"({sayi(poly_layer.featureCount())} poligondan).\n"
            "Servis noktaları OD sekmesinde başlangıç katmanı olarak seçildi." + uyari_metni(uyarilar))




