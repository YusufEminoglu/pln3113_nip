# -*- coding: utf-8 -*-
"""PLN3113 NİP eklentisi ikon ve avatar üreticisi.

Üretilen dosyalar (eklentinin icons/ klasörüne; önizleme geçici klasöre, dağıtıma girmez):
  - icon.svg + icon.png     (512x512 RGBA, saydam zemin — eklenti ikonu; metadata.txt icon=icons/icon.png)
  - avatar.svg + avatar.png (512x512 RGBA, saydam zemin — panel başlığı rozeti, dock.py)
  - onizleme.png            (512/64/32/24/16 px açık+koyu zemin + PLN4141 kıyası)

Çalıştırma (monorepo kökünden; PNG için Qt gerekir):
    C:\OSGeo4W\bin\python-qgis-ltr.bat pln3113_nip/tools/ikon_uret.py

Kavram "Stüdyo Paftası" (3. sınıf, 1/5000 Nazım İmar Planı stüdyosu):
  Kardeş PLN4141 ikonu 4. sınıf mezun adayını (havada süzülen mezuniyet kepi,
  üst ölçek ÇDP/MSP) simgeler. PLN3113 bunun bir alt basamağıdır: kep henüz
  yoktur; plancı adayı stüdyo masasında 1/5000 NİP paftası üzerinde çalışır.
  Ortak aile kaidesi üzerinde kalın izometrik 1/5000 NİP paftası (Ek-1e renkleri:
  konut sarısı, park yeşili, eğitim/sağlık mavisi, ticaret kırmızısı; siyah yol
  platformu ve yol aksı üzerinde NİP yol genişlik sembolü olan beyaz daire),
  konut adasında 3 kademeli kil maket yapı grubu (yazısız "3. sınıf" vurgusu)
  ve plancının temel stüdyo araçları: pirinç başlıklı pergel ile üçgen ölçek
  cetveli yer alır.

Ev ikon kuralları (qgis_plugins/*/icons/icon.png, 40+ kardeş eklenti):
  - 512x512 RGBA PNG, saydam zemin (SVG kaynak, PNG yayım).
  - Yazı, harf, rakam yok. Tek bir izometrik "diorama" nesnesi.
  - Ortak aile imzası: koyu petrol yeşili silindir kaide (üst yüz #29665f-#43928a,
    yan yüz soldan sağa koyu-açık-koyu degrade), alt kenarda camgöbeği ışıma
    (#6ff3e3), üst kenarda ince açık halka (#9eeadf).
  - Yüzey gölgeleme: üst yüz %100, sol-ön yan %62, sağ-ön yan %80 parlaklık;
    yumuşak kil maket görünümü, keskin siyah kontur yok.
  - Avatar: aynı kavramın yuvarlak rozet hali; kişi/yüz çizilmez.

Çalıştırma (PNG için QGIS Python gerekir):
    C:\\OSGeo4W\\bin\\python-qgis-ltr.bat ikon_uret.py
"""
import os
import tempfile
import sys

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # eklenti kökü
IKONLAR = os.path.join(KOK, "icons")
ICON_SVG = os.path.join(IKONLAR, "icon.svg")
ICON_PNG = os.path.join(IKONLAR, "icon.png")
AVATAR_SVG = os.path.join(IKONLAR, "avatar.svg")
AVATAR_PNG = os.path.join(IKONLAR, "avatar.png")
ONIZLEME_PNG = os.path.join(tempfile.gettempdir(), "pln3113_ikon_onizleme.png")  # dağıtıma girmez
PLN4141_PNG = os.path.join(os.path.dirname(KOK), "pln4141", "icons", "icon.png")  # kardeş eklenti (kıyas)
BOYUT = 512

KURALLAR = """
  Ev ikon kuralları (qgis_plugins/*/icons/icon.png, 40+ kardeş eklentiden çıkarıldı):
  - 512x512 RGBA PNG, saydam zemin; SVG kaynak, PNG yayımlanır.
  - Yazı/harf/rakam yok. Tek bir izometrik "diorama" nesnesi.
  - Ortak aile imzası: koyu petrol yeşili silindir kaide (üst yüz #29665f-#43928a,
    yan yüz koyu-açık-koyu degrade), alt kenarda camgöbeği ışıma (#6ff3e3),
    üst kenarda ince açık halka (#9eeadf).
  - Yüzey gölgeleme: üst yüz %100, sol-ön yan %62, sağ-ön yan %80 parlaklık;
    yumuşak "kil maket" görünümü, keskin siyah kontur yok.
  - Kardeş PLN4141 (4. sınıf, mezuniyet kepi havada) ile aynı aile; PLN3113
    bunun bir alt sınıfı (3. sınıf NİP stüdyosu: kaideye oturan pafta + pergel + cetvel).
"""

# Ek-1e (1/5000 Nazım İmar Planı) resmi renk paleti (pln3113_nip/resources/yerel_nip/alanlar-5000.qml)
KONUT_YUKSEK = (255, 238, 69)    # Gelişme Konut (Yüksek) #ffee45
KONUT_ORTA = (227, 186, 69)      # Mevcut Konut (Orta)    #e3ba45
PARK = (36, 156, 34)             # Park ve Yeşil Alan     #249c22
EGITIM = (0, 143, 255)           # Eğitim Alanı           #008fff
SAGLIK = (0, 169, 230)           # Sağlık / Sosyal Donatı #00a9e6
TICARET = (224, 0, 33)           # Ticaret / Pazar Alanı  #e00021
YOL = (26, 28, 32)               # Siyah yol platformu    #1a1c20
PAFTA_KAGIT = (246, 242, 232)    # Pafta kenar boşluğu    #f6f2e8
TAHTA_KENAR = (54, 68, 82)       # Çizim tahtası yan yüzü #364452
KIL_ACIK = (238, 200, 144)       # 3 kademeli kil maket blokları
KIL_ORTA = (222, 172, 110)
KIL_KOYU = (200, 142, 82)


def hx(c):
    if isinstance(c, str):
        return c
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in c)


def sh(c, f):
    if f <= 1:
        return hx([v * f for v in c])
    return hx([v + (255 - v) * (f - 1) for v in c])


class Iso:
    """2:1 izometrik izdüşüm; (u, v) ∈ [-1, 1]², z piksel cinsinden yükseklik."""

    def __init__(self, cx, cy, a, b):
        self.cx, self.cy, self.a, self.b = cx, cy, a, b

    def p(self, u, v, z=0.0):
        return (self.cx + (u - v) * self.a, self.cy + (u + v) * self.b - z)

    def poly(self, pts, z=0.0):
        return " ".join("%.1f,%.1f" % self.p(u, v, z) for u, v in pts)


def dortgen(u0, u1, v0, v1):
    return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]


def duz(iso, u0, u1, v0, v1, z, renk, ek=""):
    return '<polygon points="%s" fill="%s"%s/>' % (iso.poly(dortgen(u0, u1, v0, v1), z), hx(renk), ek)


def kutu(iso, u0, u1, v0, v1, z0, h, renk):
    o = [
        '<polygon points="%s %s" fill="%s"/>' % (
            iso.poly([(u0, v1), (u1, v1)], z0),
            iso.poly([(u1, v1), (u0, v1)], z0 + h),
            sh(renk, 0.62),
        ),
        '<polygon points="%s %s" fill="%s"/>' % (
            iso.poly([(u1, v1), (u1, v0)], z0),
            iso.poly([(u1, v0), (u1, v1)], z0 + h),
            sh(renk, 0.80),
        ),
        duz(iso, u0, u1, v0, v1, z0 + h, renk),
    ]
    return "\n".join(o)


def ortak_defs(ek=""):
    return (
        "<defs>"
        '<linearGradient id="kyan" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#163b3c"/><stop offset="0.45" stop-color="#2c6a66"/>'
        '<stop offset="0.72" stop-color="#245a58"/><stop offset="1" stop-color="#113132"/></linearGradient>'
        '<radialGradient id="kust" cx="0.42" cy="0.38" r="0.72">'
        '<stop offset="0" stop-color="#43928a"/><stop offset="1" stop-color="#29665f"/></radialGradient>'
        '<linearGradient id="parilti" x1="0" y1="0" x2="0.6" y2="1">'
        '<stop offset="0" stop-color="#ffffff" stop-opacity="0.22"/>'
        '<stop offset="0.55" stop-color="#ffffff" stop-opacity="0"/></linearGradient>'
        '<linearGradient id="pirinc" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#ffe58f"/><stop offset="0.45" stop-color="#f5a81c"/>'
        '<stop offset="1" stop-color="#b87100"/></linearGradient>'
        '<linearGradient id="celik_sol" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#1c2736"/><stop offset="0.45" stop-color="#4c627e"/>'
        '<stop offset="1" stop-color="#263345"/></linearGradient>'
        '<linearGradient id="celik_sag" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#2b3a50"/><stop offset="0.52" stop-color="#6e89aa"/>'
        '<stop offset="1" stop-color="#314157"/></linearGradient>'
        '<radialGradient id="rozet_bg" cx="0.44" cy="0.34" r="0.70">'
        '<stop offset="0" stop-color="#38857d"/><stop offset="0.62" stop-color="#1d4f4e"/>'
        '<stop offset="1" stop-color="#0d292b"/></radialGradient>'
        '<linearGradient id="rozet_halka" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#52afa4"/><stop offset="0.5" stop-color="#215754"/>'
        '<stop offset="1" stop-color="#113234"/></linearGradient>'
        + ek
        + "</defs>"
    )


def kaide(cx=256, cy=338, rx=238, ry=112, h=60):
    o = []
    for w, a in ((24, 0.05), (15, 0.09), (8, 0.18), (3, 0.60)):
        o.append(
            '<path d="M %.1f %.1f A %d %d 0 0 0 %.1f %.1f" fill="none" stroke="#6ff3e3" '
            'stroke-width="%d" stroke-opacity="%.2f" stroke-linecap="round"/>'
            % (cx - rx + 6, cy + h - 4, rx - 6, ry - 3, cx + rx - 6, cy + h - 4, w, a)
        )
    o.append(
        '<path d="M %d %d L %d %d A %d %d 0 0 0 %d %d L %d %d A %d %d 0 0 1 %d %d Z" fill="url(#kyan)"/>'
        % (cx - rx, cy, cx - rx, cy + h, rx, ry, cx + rx, cy + h, cx + rx, cy, rx, ry, cx - rx, cy)
    )
    o.append('<ellipse cx="%d" cy="%d" rx="%d" ry="%d" fill="url(#kust)"/>' % (cx, cy, rx, ry))
    o.append(
        '<ellipse cx="%d" cy="%d" rx="%d" ry="%d" fill="none" stroke="#9eeadf" '
        'stroke-opacity="0.6" stroke-width="3"/>' % (cx, cy, rx - 2, ry - 1)
    )
    # Kaide üst yüzeyinde ince kesikli plan onama sınırı halkası (PLN4141 dış halkasıyla aile uyumu)
    o.append(
        '<ellipse cx="%d" cy="%d" rx="218" ry="102" fill="none" stroke="#9eeadf" '
        'stroke-opacity="0.32" stroke-width="3" stroke-dasharray="18 11"/>' % (cx, cy)
    )
    return "\n".join(o)


def nip_paftasi(iso, z0=0, kalinlik=20):
    """Kaideye oturan kalın 1/5000 NİP çizim tahtası ve Ek-1e adaları."""
    o = []
    # Yumuşak temas gölgesi
    o.append(
        '<polygon points="%s" fill="#06191a" fill-opacity="0.36"/>'
        % iso.poly(dortgen(-1.04, 1.06, -1.03, 1.07), z0 - 2)
    )
    # Kalın çizim tahtası gövdesi (koyu arduvaz yan yüzler)
    o.append(
        '<polygon points="%s %s" fill="%s"/>'
        % (iso.poly([(-1, 1), (1, 1)], z0), iso.poly([(1, 1), (-1, 1)], z0 + kalinlik), sh(TAHTA_KENAR, 0.62))
    )
    o.append(
        '<polygon points="%s %s" fill="%s"/>'
        % (iso.poly([(1, 1), (1, -1)], z0), iso.poly([(1, -1), (1, 1)], z0 + kalinlik), sh(TAHTA_KENAR, 0.80))
    )
    z = z0 + kalinlik
    # Pafta kağıdı tabanı (fildişi kenar boşluğu)
    o.append(duz(iso, -1, 1, -1, 1, z, PAFTA_KAGIT))

    # Ek-1e pafta içi alan [-0.90, 0.90]²
    m = 0.90
    ru, rv = -0.04, 0.06
    wu, wv = 0.13, 0.14

    # 1. Arka-sol (en tepe): Mevcut Konut (Orta) + Gelişme Konut (Yüksek)
    o.append(duz(iso, -m, ru - wu, -m, rv - wv, z, KONUT_ORTA))
    o.append(duz(iso, -m, -0.50, -0.46, rv - wv, z, KONUT_YUKSEK))

    # 2. Arka-sağ: Gelişme Konut (Yüksek) + Eğitim Alanı (Mavi)
    o.append(duz(iso, ru + wu, m, -m, -0.40, z, KONUT_YUKSEK))
    o.append(duz(iso, ru + wu, m, -0.40, rv - wv, z, EGITIM))

    # 3. Ön-sol: Park ve Yeşil Alan
    o.append(duz(iso, -m, ru - wu, rv + wv, m, z, PARK))
    o.append(duz(iso, -0.78, -0.30, 0.34, 0.78, z, sh(PARK, 1.18)))

    # 4. Ön-sağ: Ticaret Alanı (Kırmızı) + Sağlık/Sosyal Donatı (Açık Mavi)
    o.append(duz(iso, ru + wu, 0.48, rv + wv, m, z, TICARET))
    o.append(duz(iso, 0.48, m, rv + wv, m, z, SAGLIK))

    # İnce ada sınır çizgileri
    for a, b in (
        ((-0.50, -0.46), (-0.50, rv - wv)),
        ((-m, -0.46), (ru - wu, -0.46)),
        ((ru + wu, -0.40), (m, -0.40)),
        ((0.48, rv + wv), (0.48, m)),
    ):
        x1, y1 = iso.p(a[0], a[1], z)
        x2, y2 = iso.p(b[0], b[1], z)
        o.append(
            '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#ffffff" '
            'stroke-opacity="0.78" stroke-width="2"/>' % (x1, y1, x2, y2)
        )

    # Siyah NİP yol platformu (ana arter + toplayıcı)
    o.append(duz(iso, ru - wu, ru + wu, -m, m, z, YOL))
    o.append(duz(iso, -m, m, rv - wv, rv + wv, z, YOL))

    # NİP Yol Genişlik Sembolü: yol aksı üzerinde siyah konturlu beyaz daire (yazısız!)
    # İki açık yol kolu üzerinde, pergel ayaklarından tamamen bağımsız konumlandırıldı
    for (su, sv), r in (((0.48, rv), 15.0), ((ru, 0.58), 14.0)):
        sx, sy = iso.p(su, sv, z)
        o.append(
            '<ellipse cx="%.1f" cy="%.1f" rx="%.1f" ry="%.1f" fill="#ffffff" '
            'stroke="#1a1c20" stroke-width="3.2"/>' % (sx, sy, r, r * 0.52)
        )

    # Pafta iç çerçeve çizgisi
    o.append(
        '<polygon points="%s" fill="none" stroke="#2c4a4c" stroke-opacity="0.45" stroke-width="2"/>'
        % iso.poly(dortgen(-m, m, -m, m), z)
    )

    # 3 kademeli kil maket yapı grubu (yazısız "3. sınıf" vurgusu — arka konut adasında)
    bloklar = [
        (-0.84, -0.58, -0.84, -0.56, 44, KIL_KOYU),   # 3. kademe (en yüksek)
        (-0.52, -0.26, -0.82, -0.54, 30, KIL_ORTA),   # 2. kademe (orta)
        (-0.82, -0.56, -0.48, -0.22, 18, KIL_ACIK),   # 1. kademe (kısa)
    ]
    for u0, u1, v0, v1, h, renk in bloklar:
        o.append(kutu(iso, u0, u1, v0, v1, z, h, renk))

    # Hafif yüzey parıltısı ve üst kenar ışığı
    o.append('<polygon points="%s" fill="url(#parilti)"/>' % iso.poly(dortgen(-1, 1, -1, 1), z))
    o.append(
        '<polyline points="%s" fill="none" stroke="#ffffff" stroke-opacity="0.72" '
        'stroke-width="2.2" stroke-linejoin="round"/>' % iso.poly([(-1, 1), (-1, -1), (1, -1)], z)
    )
    return "\n".join(o)


def ucgen_cetvel(iso, z):
    """Paftanın ön-sol kenarında duran 3D üçgen ölçek cetveli (yazısız, çentikli)."""
    o = []
    u0, u1 = -1.02, 0.08
    vc, vw, h = 0.78, 0.14, 17.0

    # Cetvel altında yumuşak temas gölgesi
    o.append(
        '<polygon points="%s" fill="#06191a" fill-opacity="0.32"/>'
        % iso.poly([(u0 + 0.04, vc - vw + 0.04), (u1 + 0.06, vc - vw + 0.04),
                    (u1 + 0.06, vc + vw + 0.08), (u0 + 0.04, vc + vw + 0.08)], z)
    )

    p_a0 = iso.p(u0, vc - vw, z)
    p_a1 = iso.p(u1, vc - vw, z)
    p_o0 = iso.p(u0, vc + vw, z)
    p_o1 = iso.p(u1, vc + vw, z)
    p_t0 = iso.p(u0, vc, z + h)
    p_t1 = iso.p(u1, vc, z + h)

    # Arka eğik yüz (parlak fildişi)
    o.append(
        '<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="#f7f4ec"/>'
        % (p_a0[0], p_a0[1], p_a1[0], p_a1[1], p_t1[0], p_t1[1], p_t0[0], p_t0[1])
    )
    # Ön eğik yüz (gölgeli krem)
    o.append(
        '<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="#d9d2c3"/>'
        % (p_o0[0], p_o0[1], p_o1[0], p_o1[1], p_t1[0], p_t1[1], p_t0[0], p_t0[1])
    )
    # Sağ-ön üçgen kesit kapağı
    o.append(
        '<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="#9c9588"/>'
        % (p_a1[0], p_a1[1], p_o1[0], p_o1[1], p_t1[0], p_t1[1])
    )

    # Renkli oluk şeridi (mavi)
    g0 = iso.p(u0 + 0.03, vc + vw * 0.42, z + h * 0.56)
    g1 = iso.p(u1 - 0.02, vc + vw * 0.42, z + h * 0.56)
    o.append(
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#008fff" '
        'stroke-width="4" stroke-linecap="round"/>' % (g0[0], g0[1], g1[0], g1[1])
    )

    # Sırt çizgisi
    o.append(
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#ffffff" '
        'stroke-opacity="0.85" stroke-width="2" stroke-linecap="round"/>'
        % (p_t0[0], p_t0[1], p_t1[0], p_t1[1])
    )

    # Ölçü çentikleri (yazısız)
    for i in range(1, 11):
        t = i / 11.0
        u = u0 + (u1 - u0) * t
        uzun = 0.36 if i % 3 == 0 else 0.22
        c1 = iso.p(u, vc + vw, z)
        c2 = iso.p(u, vc + vw * (1.0 - uzun), z + h * uzun)
        o.append(
            '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#2c333d" '
            'stroke-width="%s" stroke-linecap="round"/>'
            % (c1[0], c1[1], c2[0], c2[1], "2.2" if i % 3 == 0 else "1.4")
        )
    return "\n".join(o)


def pergel(iso, z, tepe_x=276.0, tepe_y=84.0):
    """Geniş açılı (Λ), pirinç başlıklı ve ayar tekerlekli plancı pergeli.

    16-24 px boyutlarda bile hemen seçilecek genişlikte ters-V silueti kurar.
    """
    o = []
    # İki ayak ucu pafta üzerinde geniş açıyla durur:
    # Sol (iğne) ucu: sol-orta (-0.36, 0.30) — park/yol köşesine yakın
    # Sağ (çizim) ucu: sağ-arka (0.74, -0.26) — eğitim/konut sınırında geniş yay çizer, yol sembolünü kapatmaz
    ux1, uy1 = iso.p(-0.36, 0.30, z)
    ux2, uy2 = iso.p(0.74, -0.26, z)

    # Pafta üzerinde pergelin çizdiği ince yay (stüdyo çizim hissi)
    o.append(
        '<path d="M %.1f %.1f A 104 52 0 0 1 %.1f %.1f" fill="none" stroke="#ffffff" '
        'stroke-opacity="0.78" stroke-width="2.8" stroke-dasharray="10 7" stroke-linecap="round"/>'
        % (ux1 + 10, uy1 - 44, ux2, uy2)
    )
    # Ayak gölgeleri
    o.append('<ellipse cx="%.1f" cy="%.1f" rx="16" ry="7" fill="#06191a" fill-opacity="0.34"/>' % (ux1 + 3, uy1 + 2))
    o.append('<ellipse cx="%.1f" cy="%.1f" rx="16" ry="7" fill="#06191a" fill-opacity="0.30"/>' % (ux2 + 3, uy2 + 2))

    hx0, hy0 = tepe_x, tepe_y

    # Sol bacak (iğne ayağı) — geniş açılı, dolgun konik çelik bacak
    bx1, by1 = ux1 + 14, uy1 - 32
    o.append(
        '<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="url(#celik_sol)"/>'
        % (hx0 - 18, hy0 + 4, hx0 - 1, hy0 + 14, bx1 + 8, by1 + 3, bx1 - 8, by1 - 3)
    )
    o.append(
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#96aecb" stroke-opacity="0.80" stroke-width="2.4"/>'
        % (hx0 - 15, hy0 + 7, bx1 - 6, by1 - 2)
    )
    # Sol iğne ucu
    o.append(
        '<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="#dce6f2"/>'
        % (bx1 - 5, by1 - 2, bx1 + 6, by1 + 2, ux1, uy1)
    )

    # Sağ bacak (çizim ayağı) — geniş açılı, parlak çelik
    bx2, by2 = ux2 - 14, uy2 - 32
    o.append(
        '<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="url(#celik_sag)"/>'
        % (hx0 + 2, hy0 + 13, hx0 + 19, hy0 + 3, bx2 + 8, by2 - 3, bx2 - 8, by2 + 3)
    )
    o.append(
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#cadbf0" stroke-opacity="0.82" stroke-width="2.4"/>'
        % (hx0 + 16, hy0 + 6, bx2 + 6, by2 - 2)
    )
    # Sağ çizim ucu (rapido/uç tutucu + pirinç kelepçe)
    o.append(
        '<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="#18202b"/>'
        % (bx2 - 6, by2 + 2, bx2 + 6, by2 - 2, ux2, uy2)
    )
    o.append(
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#f5a81c" stroke-width="5.5" stroke-linecap="round"/>'
        % (bx2 - 6, by2 + 2, bx2 + 6, by2 - 2)
    )

    # Yatay ayar mili ve ortada pirinç ayar tekerleği (geniş açıklıkta çok belirgin!)
    t_mil = 0.50
    mx1 = (hx0 - 9) + (bx1 - (hx0 - 9)) * t_mil
    my1 = (hy0 + 9) + (by1 - (hy0 + 9)) * t_mil
    mx2 = (hx0 + 10) + (bx2 - (hx0 + 10)) * t_mil
    my2 = (hy0 + 8) + (by2 - (hy0 + 8)) * t_mil
    o.append(
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#182230" stroke-width="9" stroke-linecap="round"/>'
        % (mx1, my1, mx2, my2)
    )
    o.append(
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#d0deed" stroke-width="4.5" stroke-linecap="round"/>'
        % (mx1, my1, mx2, my2)
    )
    wx, wy = (mx1 + mx2) / 2.0, (my1 + my2) / 2.0
    o.append(
        '<ellipse cx="%.1f" cy="%.1f" rx="12" ry="17" fill="url(#pirinc)" stroke="#fff3c4" stroke-width="2.2"/>'
        % (wx, wy)
    )
    o.append(
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#9e5e00" stroke-width="2.2"/>'
        % (wx, wy - 12, wx, wy + 12)
    )

    # Üst tutamak (pirinç silindir sap)
    o.append(
        '<rect x="%.1f" y="%.1f" width="18" height="36" rx="8" fill="url(#pirinc)" '
        'stroke="#fff3c4" stroke-width="2"/>' % (hx0 - 9, hy0 - 46)
    )
    # Baş eklem dairesi (büyük pirinç disk + koyu vida merkezi)
    o.append(
        '<circle cx="%.1f" cy="%.1f" r="24" fill="url(#pirinc)" stroke="#fff5cc" stroke-width="2.8"/>'
        % (hx0, hy0)
    )
    o.append('<circle cx="%.1f" cy="%.1f" r="9" fill="#202e40" stroke="#ffe494" stroke-width="2"/>' % (hx0, hy0))
    return "\n".join(o)


def icon_svg_uret():
    iso = Iso(256, 326, 108, 54)
    z_ust = 20
    o = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">',
        "<!-- PLN3113 NİP Stüdyosu — eklenti ikonu kaynağı (ikon_uret.py üretir)." + KURALLAR +
        "  Kavram: 3. sınıf 1/5000 NİP stüdyosu — kaide üstünde Ek-1e NİP paftası,\n"
        "  siyah yol platformu ve beyaz daire yol genişlik sembolü, 3 kademeli kil\n"
        "  maket blokları, üçgen ölçek cetveli ve pirinç başlıklı pergel.\n-->",
        ortak_defs(),
        kaide(),
        nip_paftasi(iso, z0=0, kalinlik=z_ust),
        ucgen_cetvel(iso, z=z_ust),
        pergel(iso, z=z_ust, tepe_x=276.0, tepe_y=84.0),
        "</svg>",
    ]
    return "\n".join(o) + "\n"


def avatar_svg_uret():
    """Panel başlığı rozeti: yuvarlak çerçeve içinde aynı NİP stüdyo dioramasının yakın çekimi."""
    # Tüm elemanlar r=224 rozet içine temiz ve dengeli sığacak biçimde konumlandırılır
    iso = Iso(256, 352, 98, 49)
    z_ust = 19
    o = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">',
        "<!-- PLN3113 NİP Stüdyosu — panel başlığı rozeti (ikon_uret.py üretir)." + KURALLAR +
        "  Avatar: kişi/yüz yok; yuvarlak petrol yeşili rozet çerçevesi içinde aynı\n"
        "  1/5000 NİP stüdyosu dioramasının yakın çekimi.\n-->",
        ortak_defs('<clipPath id="rozet_kes"><circle cx="256" cy="256" r="224"/></clipPath>'),
        # Dış camgöbeği ışıma (kaide aile imzası)
        '<circle cx="256" cy="256" r="244" fill="none" stroke="#6ff3e3" stroke-width="10" stroke-opacity="0.14"/>',
        '<circle cx="256" cy="256" r="240" fill="none" stroke="#6ff3e3" stroke-width="4" stroke-opacity="0.50"/>',
        # Dış koyu petrol çerçeve
        '<circle cx="256" cy="256" r="238" fill="url(#rozet_halka)"/>',
        '<circle cx="256" cy="256" r="224" fill="url(#rozet_bg)"/>',
        # Rozet içi içerik
        '<g clip-path="url(#rozet_kes)">',
    ]
    # Arka planda çok hafif izometrik kılavuz çizgileri (daire içinde kalacak biçimde)
    for k in range(-3, 4):
        y_off = 256 + k * 54
        o.append(
            '<line x1="60" y1="%d" x2="452" y2="%d" stroke="#9eeadf" stroke-opacity="0.09" stroke-width="1.5"/>'
            % (y_off - 98, y_off + 98)
        )
        o.append(
            '<line x1="60" y1="%d" x2="452" y2="%d" stroke="#9eeadf" stroke-opacity="0.09" stroke-width="1.5"/>'
            % (y_off + 98, y_off - 98)
        )
    # Rozet içinde ince kesikli plan sınırı halkası
    o.append(
        '<circle cx="256" cy="256" r="208" fill="none" stroke="#9eeadf" '
        'stroke-opacity="0.22" stroke-width="2.5" stroke-dasharray="14 10"/>'
    )
    o.append(nip_paftasi(iso, z0=0, kalinlik=z_ust))
    o.append(ucgen_cetvel(iso, z=z_ust))
    o.append(pergel(iso, z=z_ust, tepe_x=274.0, tepe_y=114.0))
    o.append("</g>")
    # Rozet iç parlak camgöbeği halka
    o.append('<circle cx="256" cy="256" r="224" fill="none" stroke="#9eeadf" stroke-opacity="0.82" stroke-width="4"/>')
    o.append('<circle cx="256" cy="256" r="238" fill="none" stroke="#113132" stroke-opacity="0.65" stroke-width="2"/>')
    o.append("</svg>")
    return "\n".join(o) + "\n"


def png_yaz(svg_yolu, png_yolu, boyut=BOYUT):
    from qgis.PyQt.QtCore import QRectF, Qt
    from qgis.PyQt.QtGui import QGuiApplication, QImage, QPainter
    from qgis.PyQt.QtSvg import QSvgRenderer

    uyg = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841
    cizici = QSvgRenderer(svg_yolu)
    im = QImage(boyut, boyut, QImage.Format.Format_ARGB32)
    im.fill(Qt.GlobalColor.transparent)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    cizici.render(p, QRectF(0, 0, boyut, boyut))
    p.end()
    return im.save(png_yolu)


def onizleme_uret():
    """icon, avatar ve PLN4141 ikonunu 512/64/32/24/16 px açık+koyu zeminlerde yan yana dizer."""
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter

    uyg = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841
    im_icon = QImage(ICON_PNG)
    im_avatar = QImage(AVATAR_PNG)
    im_4141 = QImage(PLN4141_PNG)

    W, H = 1660, 1080
    tuval = QImage(W, H, QImage.Format.Format_ARGB32)
    tuval.fill(QColor("#eceff2"))
    p = QPainter(tuval)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    baslik_font = QFont("Arial", 14, QFont.Weight.Bold)
    kucuk_font = QFont("Arial", 11)
    p.setFont(baslik_font)

    kartlar = [
        ("PLN3113 icon.png (512 px)", im_icon, 30),
        ("PLN3113 avatar.png (512 px)", im_avatar, 574),
        ("PLN4141 icon.png (Kardeş, 512 px)", im_4141, 1118),
    ]
    for ad, im, x in kartlar:
        p.fillRect(x, 48, 512, 512, QColor("#ffffff"))
        p.setPen(QColor("#cbd5e1"))
        p.drawRect(x, 48, 512, 512)
        if not im.isNull():
            p.drawImage(x, 48, im)
        p.setPen(QColor("#1e293b"))
        p.drawText(x, 36, ad)

    boyutlar = [64, 32, 24, 16]
    satirlar = [
        ("PLN3113 icon", im_icon),
        ("PLN3113 avatar", im_avatar),
        ("PLN4141 icon", im_4141),
    ]
    paneller = [
        ("Açık Zemin (QGIS Light)", 30, QColor("#f8fafc"), QColor("#1e293b"), QColor("#cbd5e1")),
        ("Koyu Zemin (QGIS Dark)", 845, QColor("#1e2329"), QColor("#e2e8f0"), QColor("#334155")),
    ]
    for baslik, px0, bg, fg, brd in paneller:
        p.fillRect(px0, 588, 785, 464, bg)
        p.setPen(brd)
        p.drawRect(px0, 588, 785, 464)
        p.setFont(baslik_font)
        p.setPen(fg)
        p.drawText(px0 + 20, 622, baslik)

        p.setFont(kucuk_font)
        xs = [220, 340, 440, 530]
        for bx, b in zip(xs, boyutlar):
            p.drawText(px0 + bx, 656, f"{b} px")
        p.drawText(px0 + 615, 656, "24 px (2x)")

        for idx, (etiket, im) in enumerate(satirlar):
            ry = 686 + idx * 118
            p.setPen(fg)
            p.drawText(px0 + 20, ry + 38, etiket)
            if im.isNull():
                continue
            for bx, b in zip(xs, boyutlar):
                k = im.scaled(b, b, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                oy = ry + (64 - b) // 2
                p.drawImage(px0 + bx, oy, k)
            k24 = im.scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            k24_2x = k24.scaled(48, 48, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)
            p.drawImage(px0 + 620, ry + 8, k24_2x)

    p.end()
    return tuval.save(ONIZLEME_PNG)


if __name__ == "__main__":
    # Windows'ta fontların da basılabilmesi için varsayılan platformu kullan; headless ortamda offscreen'e düşer
    if sys.platform != "win32":
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    with open(ICON_SVG, "w", encoding="utf-8") as f:
        f.write(icon_svg_uret())
    with open(AVATAR_SVG, "w", encoding="utf-8") as f:
        f.write(avatar_svg_uret())
    print("SVG:", ICON_SVG, "|", AVATAR_SVG)
    try:
        ok1 = png_yaz(ICON_SVG, ICON_PNG)
        ok2 = png_yaz(AVATAR_SVG, AVATAR_PNG)
        ok3 = onizleme_uret()
        print("PNG:", ok1, ok2, "| Onizleme:", ok3)
    except ImportError as e:
        print("Qt bulunamadi, yalnizca SVG yazildi:", e)
