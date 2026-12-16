# -*- coding: utf-8 -*-
"""Ağ merkeziliği ve OD (menşe-hedef) hesapları: Ağ sayfası araçlarının İrdeleme için çağrılabilir hâli.

Hesap motoru Ağ sayfasının "2. Merkezilik" (algorithms/alg_network_centrality.py) ve "3. OD ve rota"
(algorithms/alg_od_matrix.py) araçlarıyla aynıdır (planx_engine.centrality, planx_engine.baglanti; aynı
yarıçap, aynı örnekleme, aynı rota kurma); girdi katman değil ``hizmet_alani.YayaGrafi``dir ve noktalar ön
cephe servis noktalarıdır (core/on_cephe.py). Mesafeler yer metresidir.
"""
from __future__ import annotations

import numpy as np

#: Bu düğüm sayısının üstünde aradalık örneklemle hesaplanır (alg_network_centrality ile aynı).
BUYUK_AG_DUGUM = 5000
BUYUK_AG_ORNEK = 1000


def merkezilik(yaya, yaricap_m=None, iptal=None, ilerleme=None) -> dict:
    """Yol ağı merkezilikleri (Ağ sayfası 2. araç, aynı hesap).

    Döndürür: ``yaricap_m``, ``ornek`` (kaynak sayısı ya da None), ``dugum``/``kenar`` sayıları ve her kenar için
    ``betweenness``, ``betw_norm``, ``clo_mean`` (iki ucun yakınlık ortalaması), ``str_mean``; her düğüm için
    ``closeness``, ``harmonic``, ``reach``. ``yaricap_m`` None: bütün ağ."""
    from .planx_engine import centrality

    g = yaya.graf
    n = g.num_nodes
    birim = yaya.olcek
    w = g.adj_cost / birim if birim != 1.0 else g.adj_cost
    xy = g.node_xy / birim if birim != 1.0 else g.node_xy
    yaricap = float(yaricap_m) if yaricap_m else None
    clo = centrality.closeness_straightness(
        g.indptr, g.adj_node, w, n, node_xy=xy, radius=yaricap, cancel=iptal, progress=ilerleme)
    from ..algorithms.alg_network_centrality import sample_sources
    kaynaklar = sample_sources(n, BUYUK_AG_ORNEK if n > BUYUK_AG_DUGUM else 0)
    node_bc, edge_bc, _ = centrality.brandes_betweenness(
        g.indptr, g.adj_node, w, n, adj_edge=g.adj_edge, num_edges=g.num_edges,
        w_prune=w if yaricap else None, radius=yaricap, sources=kaynaklar, cancel=iptal, progress=None)
    u, v = g.edge_from, g.edge_to
    kenar_en_yuksek = float(edge_bc.max()) if edge_bc is not None and len(edge_bc) and edge_bc.max() > 0 else 1.0
    return {
        "yaricap_m": yaricap, "ornek": None if kaynaklar is None else len(kaynaklar), "dugum": n,
        "kenar": g.num_edges, "betweenness": np.asarray(edge_bc, dtype=np.float64),
        "betw_norm": np.asarray(edge_bc, dtype=np.float64) / kenar_en_yuksek,
        "clo_mean": (clo["closeness"][u] + clo["closeness"][v]) / 2.0,
        "str_mean": (clo["straightness"][u] + clo["straightness"][v]) / 2.0,
        "closeness": clo["closeness"], "harmonic": clo["harmonic"], "reach": clo["reach"],
        "node_betweenness": node_bc,
    }


def od_hesapla(yaya, orijinler, hedefler, rota: str = "yok", iptal=None) -> dict:
    """Orijin ve hedef noktaları arasında ağ mesafesi ve rotalar (Ağ sayfası 3. araç, aynı hesap).

    ``orijinler``: her biri erişim girişleri listesi [(kenar, kesir, bağlanma mesafesi)] (ya da boş: ağ
    dışı); ``hedefler``: her biri aynı biçimde. Hedefte birden çok giriş varsa (donatının bütün cephesi) hedefe
    en yakın girişle gidilir; mesafe girişler üzerinden en küçüğüdür. ``rota``: ``"yok"``, ``"en_yakin"`` (her
    orijin için en yakın hedefin rotası) ya da ``"hepsi"``. Döndürür ``mesafe`` (n_o, n_d; yer metresi, ulaşılamayan
    inf) ve ``rotalar`` {(i, j): (k, 2) koordinat dizisi}."""
    if any(len(h) > 1 for h in hedefler):
        sahip = [j for j, h in enumerate(hedefler) for _ in (h or [None])]
        duz = [[g] if g is not None else [] for h in hedefler for g in (h or [None])]
        sonuc = _od_hesapla(yaya, orijinler, duz, rota, iptal)
        sahip = np.asarray(sahip, dtype=np.int64)
        m = sonuc["mesafe"]
        cost = np.full((m.shape[0], len(hedefler)), np.inf)
        kazanan = np.full((m.shape[0], len(hedefler)), -1, dtype=np.int64)
        for k in range(m.shape[1]):
            j = int(sahip[k])
            iyi = m[:, k] < cost[:, j]
            cost[iyi, j] = m[iyi, k]
            kazanan[iyi, j] = k
        rotalar = {}
        for (i, k), cizgi in sonuc["rotalar"].items():
            j = int(sahip[k])
            if kazanan[i, j] == k:
                rotalar[(i, j)] = cizgi
        return {"mesafe": cost, "rotalar": rotalar}
    return _od_hesapla(yaya, orijinler, hedefler, rota, iptal)


def _od_hesapla(yaya, orijinler, hedefler, rota: str = "yok", iptal=None) -> dict:
    """``od_hesapla``nın tek girişli hedef çekirdeği (hedefin ilk girişi kullanılır)."""
    from ..algorithms.alg_od_matrix import ODCostMatrixAlgorithm, _edge_lookup
    from .planx_engine import Cancelled, baglanti

    g = yaya.graf
    n = g.num_nodes
    n_o, n_d = len(orijinler), len(hedefler)
    cost = np.full((n_o, n_d), np.inf)
    rotalar = {}
    if n_o == 0 or n_d == 0:
        return {"mesafe": cost, "rotalar": rotalar}
    src_entries = []
    for items in orijinler:
        girisler = []
        for e, f, c in items:
            girisler.extend(baglanti.access_entries(g, e, f, c))
        src_entries.append(girisler)
    hedef = [items[0] if items else (-1, 0.0, 0.0) for items in hedefler]
    t_edge = np.asarray([t[0] for t in hedef], dtype=np.int64)
    t_frac = np.asarray([t[1] for t in hedef], dtype=np.float64)
    t_snap = np.asarray([t[2] for t in hedef], dtype=np.float64)
    t_nodes, t_costs = baglanti.target_arrays(g, t_edge, t_frac, t_snap)
    by_edge = {}
    for j in range(n_d):
        if t_edge[j] >= 0:
            by_edge.setdefault(int(t_edge[j]), []).append(j)
    rota_iste = rota in ("en_yakin", "hepsi")
    edge_of = _edge_lookup(g) if rota_iste else None
    how = np.full((n_o, n_d), -1, dtype=np.int8)
    try:
        for idx, dist, pred in baglanti.source_node_costs(
                g, g.adj_cost, src_entries, None, iptal, None, predecessors=rota_iste):
            via = np.stack([dist[:, t_nodes[:, 0]] + t_costs[:, 0], dist[:, t_nodes[:, 1]] + t_costs[:, 1]], axis=2)
            choice = np.argmin(via, axis=2)
            block = np.take_along_axis(via, choice[:, :, None], axis=2)[:, :, 0]
            for row, i in enumerate(idx):
                best = block[row]
                pick = choice[row].astype(np.int8)
                for e, f, c in orijinler[i]:
                    for j in by_edge.get(int(e), ()):
                        direct = c + baglanti.same_edge_cost(g, e, f, t_frac[j]) + t_snap[j]
                        if direct < best[j]:
                            best[j] = direct
                            pick[j] = 2
                best[t_edge < 0] = np.inf
                cost[i] = best
                how[i] = np.where(np.isfinite(best), pick, -1)
                if rota_iste:
                    if rota == "hepsi":
                        secilen = np.nonzero(np.isfinite(best))[0]
                    else:
                        secilen = [int(np.argmin(best))] if np.isfinite(best).any() else []
                    for j in secilen:
                        cizgi = ODCostMatrixAlgorithm._route(
                            g, yaya.parcalar, edge_of, pred[row], n + i, orijinler[i], hedef[j], int(how[i, j]),
                            t_nodes[j])
                        if cizgi is not None:
                            rotalar[(int(i), int(j))] = cizgi
    except Cancelled:
        raise InterruptedError("iptal") from None
    return {"mesafe": cost / yaya.olcek, "rotalar": rotalar}


__all__ = ["merkezilik", "od_hesapla", "BUYUK_AG_DUGUM", "BUYUK_AG_ORNEK"]
