# -*- coding: utf-8 -*-
"""Kullanım rehberinin (docs/kullanim_rehberi.html) tutarlılığı, QGIS'siz.

- panel sayfalarının rehber çapaları (dock düğmeleri bunlara açılır) ve yan menü bağlantıları;
- her iç bağlantının (#...) bir hedefi olması;
- matematiğin KaTeX ile önceden işlenmiş olması: KaTeX çıktısı dışında ham $...$, \\( \\), \\[ \\] ya da
  TeX komutu, düz metinde formül işareti (×, −, ≤, π ...) ya da <sub>/<sup> ile yazılmış formül kalmaması;
- kalın etiketli satır başı (<strong>Başlık:</strong> cümle) ve ünlemle biten cümle olmaması;
- rehberin anlattığı sürümün 1.15.0 olması;
- rehberdeki düğme adlarının (<kbd>) eklentinin kodunda geçmesi (geliştirme seti v1.15, C4 kabul ölçütü).

Çalıştırma: py -3 -m pytest pln3113_nip/tests/test_rehber_tutarlilik.py
"""
from __future__ import annotations

import ast
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

KOK = Path(__file__).resolve().parents[1]
REHBER = KOK / "docs" / "kullanim_rehberi.html"
SURUM = "1.15.0"

#: Panel sayfası -> rehberdeki bölümün çapası (dock'taki rehber düğmeleri bunlara açılır).
SAYFA_CAPALARI = {
    "Geometri": "t-geometri",
    "Veritabanı": "t-veritabani",
    "Plan Çiz": "t-plan-ciz",
    "Yollar": "t-yollar",
    "Nüfus": "t-nufus",
    "NİP & DOP": "t-nip-dop",
    "İrdeleme": "t-irdeleme",
    "Ek-2 Kıyas": "t-ek2",
    "Saha/Yapı": "t-saha",
    "Network": "t-ag",
    "Rehber": "teorik",
}

#: Kodda düğme olarak aranmayan <kbd> etiketleri: klavye tuşları ve QGIS'in kendi menüsü.
KLAVYE_VE_QGIS = {"Ctrl", "Shift", "Alt", "Esc", "Enter", "Backspace", "Tab", "Delete", "Z", "Y",
                  "Ctrl+Z", "Ctrl+Y", "Eklentiler"}

BOS_ETIKETLER = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param",
                 "source", "track", "wbr"}
GORUNMEYEN = {"script", "style"}
KOD = {"code", "pre", "kbd"}


class _Rehber(HTMLParser):
    """Rehberi okur: kimlikler, bağlantılar, yan menü, görünen metin parçaları ve sıralı etiket akışı."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.yigin = []           # açık etiketler: (etiket, katex mi)
        self.katex_derinligi = None
        self.kimlikler = set()
        self.baglantilar = []     # (href, satır)
        self.yan_menu = []        # .nav-list içindeki href'ler
        self.metinler = []        # (metin, satır): betik, stil, kod ve KaTeX dışındaki görünen metin
        self.kbd = []
        self.akis = []            # ("ac"/"kapa"/"metin", değer, satır): kalın etiket denetimi için
        self.katex_sayisi = 0
        self.katex_aciklamali = 0
        self.alt_ust = []         # KaTeX dışında <sub>/<sup> (düz metin formül) satırları
        self._kbd_metin = None
        self._nav_derinligi = None

    def _icinde(self, kume) -> bool:
        return any(e in kume for e, _k in self.yigin)

    def handle_starttag(self, etiket, nitelikler):
        n = dict(nitelikler)
        satir = self.getpos()[0]
        if n.get("id"):
            self.kimlikler.add(n["id"])
        if etiket == "a" and n.get("href"):
            self.baglantilar.append((n["href"], satir))
            if self._nav_derinligi is not None:
                self.yan_menu.append(n["href"])
        siniflar = (n.get("class") or "").split()
        katex = "katex" in siniflar
        if katex and self.katex_derinligi is None:
            self.katex_derinligi = len(self.yigin)
            self.katex_sayisi += 1
        if self.katex_derinligi is not None and etiket == "annotation" \
                and n.get("encoding") == "application/x-tex":
            self.katex_aciklamali += 1
        if etiket == "ul" and "nav-list" in siniflar and self._nav_derinligi is None:
            self._nav_derinligi = len(self.yigin)
        if etiket == "kbd":
            self._kbd_metin = ""
        if self.katex_derinligi is None:
            self.akis.append(("ac", etiket, satir))
            if etiket in ("sub", "sup"):
                self.alt_ust.append(satir)
        if etiket not in BOS_ETIKETLER:
            self.yigin.append((etiket, katex))

    def handle_startendtag(self, etiket, nitelikler):
        n = dict(nitelikler)
        if n.get("id"):
            self.kimlikler.add(n["id"])

    def handle_endtag(self, etiket):
        if etiket in BOS_ETIKETLER:
            return
        while self.yigin:
            e, _k = self.yigin.pop()
            if self.katex_derinligi is not None and len(self.yigin) == self.katex_derinligi:
                self.katex_derinligi = None
            if self._nav_derinligi is not None and len(self.yigin) == self._nav_derinligi:
                self._nav_derinligi = None
            if e == "kbd" and self._kbd_metin is not None:
                self.kbd.append(self._kbd_metin.strip())
                self._kbd_metin = None
            if e == etiket:
                break
        if self.katex_derinligi is None:
            self.akis.append(("kapa", etiket, self.getpos()[0]))

    def handle_data(self, veri):
        if self._kbd_metin is not None:
            self._kbd_metin += veri
        if self.katex_derinligi is not None or self._icinde(GORUNMEYEN):
            return
        self.akis.append(("metin", veri, self.getpos()[0]))
        if not self._icinde(KOD):
            self.metinler.append((veri, self.getpos()[0]))


@pytest.fixture(scope="module")
def ham() -> str:
    return REHBER.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def rehber(ham) -> _Rehber:
    p = _Rehber()
    p.feed(ham)
    p.close()
    return p


# ---------------------------------------------------------------------------
# Çapalar ve bağlantılar
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("sayfa,capa", sorted(SAYFA_CAPALARI.items()))
def test_sayfa_capasi_var(rehber, sayfa, capa):
    assert capa in rehber.kimlikler, f"{sayfa} sayfasının çapası #{capa} rehberde yok"


@pytest.mark.parametrize("sayfa,capa", sorted((s, c) for s, c in SAYFA_CAPALARI.items() if c != "teorik"))
def test_sayfa_yan_menude(rehber, sayfa, capa):
    assert f"#{capa}" in rehber.yan_menu, f"{sayfa} sayfası (#{capa}) yan menüde yok"


def test_ic_baglantilarin_hedefi_var(rehber):
    eksik = sorted({(h, s) for h, s in rehber.baglantilar
                    if h.startswith("#") and len(h) > 1 and h[1:] not in rehber.kimlikler})
    assert not eksik, f"hedefi olmayan iç bağlantılar: {eksik}"


def test_kimlikler_tekil(ham):
    kimlikler = re.findall(r'\sid="([^"]+)"', ham)
    tekrar = sorted({k for k in kimlikler if kimlikler.count(k) > 1})
    assert not tekrar, f"birden çok kez kullanılan kimlikler: {tekrar}"


# ---------------------------------------------------------------------------
# Matematik: KaTeX
# ---------------------------------------------------------------------------

def test_katex_islenmis(ham, rehber):
    assert "katex@0.16.21/dist/katex.min.css" in ham, "KaTeX 0.16.21 stil dosyası bağlı değil"
    assert rehber.katex_sayisi >= 50, f"KaTeX ile işlenmiş formül az: {rehber.katex_sayisi}"
    assert rehber.katex_aciklamali == rehber.katex_sayisi, "her formül TeX kaynağını (annotation) taşımalı"
    assert "katex-error" not in ham, "KaTeX'in işleyemediği formül var"


_HAM_LATEX = (
    re.compile(r"\$[^$\n]+\$"),                 # $...$
    re.compile(r"\\[()\[\]]"),                  # \( \) \[ \]
    re.compile(r"\\[A-Za-z]{2,}"),              # \Delta, \frac ...
)


def test_ham_latex_yok(rehber):
    bulunan = [(s, m.group(0)) for metin, s in rehber.metinler for r in _HAM_LATEX for m in r.finditer(metin)]
    assert not bulunan, f"KaTeX dışında ham LaTeX: {bulunan[:10]}"


#: Düz metinde formül işareti: çarpı, eksi, eşitsizlikler, toplam, pi, Yunan harfleri, kök.
_DUZ_MATEMATIK = re.compile(r"[×−≤≥≈±√ΣΔβπ∑∏∆]")


def test_duz_metin_matematik_yok(rehber):
    """Her sembol ve formül KaTeX'tir: düz metinde formül işareti ya da <sub>/<sup> ile yazılmış formül yok."""
    bulunan = [(s, metin.strip()[:50]) for metin, s in rehber.metinler if _DUZ_MATEMATIK.search(metin)]
    assert not bulunan, f"KaTeX dışında formül işareti: {bulunan[:10]}"
    assert not rehber.alt_ust, f"KaTeX dışında <sub>/<sup>: satır {rehber.alt_ust[:10]}"


# ---------------------------------------------------------------------------
# Üslup: kalın etiketli satır başı ve ünlem
# ---------------------------------------------------------------------------

def _kalin_etiketler(akis):
    """Kalın (strong/b) öğelerin metni ve kapanıştan sonraki ilk metin: [(metin, sonraki, satır)]."""
    sonuc = []
    for i, (tur, deger, satir) in enumerate(akis):
        if tur != "ac" or deger not in ("strong", "b"):
            continue
        metin, j, derinlik = "", i + 1, 1
        while j < len(akis) and derinlik:
            t2, d2, _s = akis[j]
            if t2 == "ac" and d2 == deger:
                derinlik += 1
            elif t2 == "kapa" and d2 == deger:
                derinlik -= 1
            elif t2 == "metin":
                metin += d2
            j += 1
        sonraki = akis[j][1] if j < len(akis) and akis[j][0] == "metin" else ""
        sonuc.append((metin.strip(), sonraki, satir))
    return sonuc


def test_kalin_etiketli_satir_basi_yok(rehber):
    etiketler = [(m, s) for m, sonraki, s in _kalin_etiketler(rehber.akis)
                 if m.endswith((":", ".")) or sonraki.lstrip().startswith(":")]
    assert not etiketler, f"kalın etiketli satır başı: {etiketler[:10]}"


_UNLEM = re.compile(r"!(?=\s|$|[\"'”’)\]])")


def test_unlemle_biten_cumle_yok(rehber):
    bulunan = [(s, metin.strip()[:60]) for metin, s in rehber.metinler if _UNLEM.search(metin)]
    assert not bulunan, f"ünlemle biten cümle: {bulunan[:10]}"


# ---------------------------------------------------------------------------
# Sürüm
# ---------------------------------------------------------------------------

def test_surum(ham):
    assert re.search(r"Sürüm\s*<strong>" + re.escape(SURUM) + r"</strong>", ham), "başlıktaki sürüm"
    assert re.findall(r"<td>Sürüm</td><td>([^<]+)</td>", ham) == [SURUM], "künyedeki sürüm"
    assert f"eklentinin {SURUM} sürümünü tanımlar" in ham, "künyenin altındaki sürüm cümlesi"


# ---------------------------------------------------------------------------
# Düğme adları (C4: rehberdeki her düğme adı eklentide vardır)
# ---------------------------------------------------------------------------

def _kod_metinleri() -> set:
    """Eklentinin Python dosyalarındaki bütün dize sabitleri (testler hariç)."""
    metinler = set()
    for yol in KOK.rglob("*.py"):
        if "tests" in yol.relative_to(KOK).parts:
            continue
        agac = ast.parse(yol.read_text(encoding="utf-8"), filename=str(yol))
        for dugum in ast.walk(agac):
            if isinstance(dugum, ast.Constant) and isinstance(dugum.value, str):
                metinler.add(dugum.value)
    return metinler


def test_kbd_etiketleri_kodda_var(rehber):
    # Tam eşleşme: rehberdeki düğme adı koddaki bir dizenin kendisidir (simgesi ve büyük-küçük harfiyle);
    # başka bir metnin parçası ya da simgesi atılmış hali sayılmaz.
    kod = {m.strip() for m in _kod_metinleri()}
    eksik = sorted({e for e in rehber.kbd if e and e not in KLAVYE_VE_QGIS and e not in kod})
    assert not eksik, f"kodda bulunmayan düğme adları: {eksik}"
