# -*- coding: utf-8 -*-
"""Processing provider for PLN3113 Tire NİP ve Kentsel Analiz Stüdyosu."""
from __future__ import annotations

import os
from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .algorithms.alg_geometry_clean import GeometryCleanAlgorithm
from .algorithms.alg_nip_workspace import NipWorkspaceAlgorithm
from .algorithms.alg_nip_denetim import NipDenetimAlgorithm
from .algorithms.alg_birlesik_disa_aktar import BirlesikDisaAktarAlgorithm
from .algorithms.alg_meri_aktar import MeriAktarAlgorithm
from .algorithms.alg_mpyy_yol_platform import MpyyYolPlatformAlgorithm
from .algorithms.alg_yol_platform import YolPlatformAlgorithm
from .algorithms.alg_yol_kavsak import YolKavsakTrimAlgorithm
from .algorithms.alg_yol_poligonlasma import YolPoligonlasmaAlgorithm
from .algorithms.alg_nip_population import NipPopulationAlgorithm
from .algorithms.alg_saha_bina_analysis import SahaBinaAnalysisAlgorithm
from .algorithms.alg_on_cephe_bulucu import OnCepheBulucuAlgorithm
from .algorithms.alg_erisme_havzasi import ErismeHavzasiAlgorithm
from .algorithms.alg_space_syntax import SpaceSyntaxAlgorithm
from .algorithms.alg_network_centrality import NetworkCentralityAlgorithm
from .algorithms.alg_od_matrix import ODMatrixAlgorithm
from .algorithms.alg_service_areas import ServiceAreasAlgorithm
from .algorithms.alg_facility_adequacy import FacilityAdequacyAlgorithm
from .algorithms.alg_scenario_compare import ScenarioCompareAlgorithm
from .algorithms.alg_nufus_projeksiyonu import NufusProjeksiyonuAlgorithm
from .algorithms.alg_kohort_projeksiyonu import KohortProjeksiyonuAlgorithm
from .algorithms.alg_mahalle_dagitimi import MahalleDagitimiAlgorithm
from .algorithms.alg_kirilganlik_endeksi import KirilganlikEndeksiAlgorithm
from .algorithms.alg_yol_agi_hazirla import YolAgiHazirlaAlgorithm

PLUGIN_DIR = os.path.dirname(__file__)

# Processing grupları: her grup kimliğinin tek adı, her grup adının tek kimliği vardır. PlanX
# tabanlı algoritmalar grup adını GROUP ile değiştirip kimliği taban sınıftan (05_...) alıyordu:
# "04. NİP Nüfus..." ve "06. Plan Raporlama..." adları 05 kimliğine düşüyordu. Kimlik adına göre
# verilir; sınıf kendi GROUP_ID'sini tanımlıyorsa ona dokunulmaz (B1 dosyalarına taşınabilir).
GRUP_KIMLIKLERI = {
    "04. NİP Nüfus, Donatı ve DOP Analizi": "04_nip_nufus_donati_dop",
    "05. Ulaşım ve Ağ Analizleri": "05_ulasim_network_analizleri",
    "06. Plan Raporlama ve Senaryo Analizleri": "06_plan_raporlama_senaryo",
}

for _sinif in (SpaceSyntaxAlgorithm, NetworkCentralityAlgorithm, ODMatrixAlgorithm, ServiceAreasAlgorithm,
               FacilityAdequacyAlgorithm, ScenarioCompareAlgorithm):
    _ad = getattr(_sinif, "GROUP", None)
    if _ad in GRUP_KIMLIKLERI and "GROUP_ID" not in vars(_sinif):
        _sinif.GROUP_ID = GRUP_KIMLIKLERI[_ad]


def _nip_nufus_yardimi(_self):
    return (
        "Nazım imar planının (ya da fiziki mevcut durumun) fonksiyon poligonlarından plan nüfusunu, "
        "donatı alanlarını, kamu-özel dağılımını ve düzenleme ortaklık payını (DOP) hesaplar.\n\n"
        "• Nüfus: konut adalarında Ek-1e yoğunluk kademesine göre.\n"
        "• Donatı: MPYY Ek-2 kişi başı standartlarıyla yeterlilik tablosu.\n"
        "• DOP: plan onama sınırı verilirse yol alanı sınırdan ölçülür; verilmezse yol payı tahmin edilir "
        "ve sonuç TAHMİNİ etiketlenir.\n\n"
        "Birincil fonksiyon sütunu (ör. tucbs_sinifi, Ort__Detay) seçilmelidir; yol aksları ve yol "
        "platformu poligonları isteğe bağlıdır. Çıktılar: analiz katmanı, DOP özeti, kent karakteri, "
        "fonksiyon dağılımı, Ek-2 yeterliliği ve nüfus kıyas tabloları.")


if "shortHelpString" not in vars(NipPopulationAlgorithm):  # sınıf yardım metni tanımlarsa o geçerlidir
    NipPopulationAlgorithm.shortHelpString = _nip_nufus_yardimi


class NipEklentiProvider(QgsProcessingProvider):

    def loadAlgorithms(self):
        # 01. Geometri ve Topoloji Onarımı
        self.addAlgorithm(GeometryCleanAlgorithm())

        # 02. NİP Çizim Veritabanı ve Şablonu
        self.addAlgorithm(NipWorkspaceAlgorithm())
        self.addAlgorithm(NipDenetimAlgorithm())
        self.addAlgorithm(BirlesikDisaAktarAlgorithm())
        self.addAlgorithm(MeriAktarAlgorithm())

        # 03. Yol Platformu ve Geometri Üretimi
        self.addAlgorithm(MpyyYolPlatformAlgorithm())
        self.addAlgorithm(YolPlatformAlgorithm())
        self.addAlgorithm(YolKavsakTrimAlgorithm())
        self.addAlgorithm(YolPoligonlasmaAlgorithm())

        # 04. NİP Nüfus, Donatı ve DOP Analizi
        self.addAlgorithm(NipPopulationAlgorithm())
        self.addAlgorithm(SahaBinaAnalysisAlgorithm())

        # 05. Ulaşım ve Ağ Analizleri
        self.addAlgorithm(YolAgiHazirlaAlgorithm())
        self.addAlgorithm(OnCepheBulucuAlgorithm())
        self.addAlgorithm(ErismeHavzasiAlgorithm())

        # 06. PlanX Kentsel Ağ ve Mekânsal Erişim Analizleri
        self.addAlgorithm(SpaceSyntaxAlgorithm())
        self.addAlgorithm(NetworkCentralityAlgorithm())
        self.addAlgorithm(ODMatrixAlgorithm())
        self.addAlgorithm(ServiceAreasAlgorithm())
        self.addAlgorithm(FacilityAdequacyAlgorithm())
        self.addAlgorithm(ScenarioCompareAlgorithm())

        # 07. Nüfus Projeksiyonu, Dağıtım ve Kırılganlık
        self.addAlgorithm(NufusProjeksiyonuAlgorithm())
        self.addAlgorithm(KohortProjeksiyonuAlgorithm())
        self.addAlgorithm(MahalleDagitimiAlgorithm())
        self.addAlgorithm(KirilganlikEndeksiAlgorithm())

    def id(self):
        return 'pln3113'

    def name(self):
        return 'PLN3113 NİP Stüdyosu'

    def longName(self):
        return 'PLN3113 1/5000 NİP ve Kentsel Analiz Araçları'

    def icon(self):
        icon_path = os.path.join(PLUGIN_DIR, "icons", "icon.png")
        if os.path.exists(icon_path):
            return QIcon(icon_path)
        return super().icon()


NipProvider = NipEklentiProvider
