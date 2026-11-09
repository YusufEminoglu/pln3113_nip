# -*- coding: utf-8 -*-
"""MPYY 1.1.7 tür grupları (QGIS'siz).

MOSAIC_TYPES: plan alanını kaplayan arazi kullanımları (adalar ve yol platformu); birbiriyle çakışmamalı,
plan sınırını boşluksuz doldurmalı. Bunların dışındaki alan türleri statüdür (sınır, koruma, müdahale ...):
adaların üstünde durur, arazi kullanımı değildir (bkz. statu.py).
"""
MOSAIC_TYPES = (
    "AcikYesilAlan",
    "AfetHizmetAlani",
    "AraziKullanimiDevamEttirilerekKorunacakAlanlar",
    "AtikGeriKazTesAlani",
    "AtiksuTesis",
    "DigerYolNesneleri",
    "DogalKarakter",
    "EgitimTesisAlani",
    "EnerjiDagitimDepolama",
    "EnerjiUretim",
    "GelismeKonut",
    "HavaalaniHavalimani",
    "IbadetAlani",
    "IcmesuTesis",
    "KarayoluTesisleri",
    "KatiAtikTesis",
    "KentselCalisma",
    "KiyiKorumaYapilari",
    "KiyiYapilari",
    "KumsalPlaj",
    "Mera",
    "MevcutKonut",
    "Orman",
    "SaglikTesisAlani",
    "SosyalKulturelAlan",
    "SuYuzeyi",
    "Tarim",
    "TehlikeliTesis",
    "TeknikAltyapi",
    "Terminal",
    "TopluTasimaAktarimAlani",
    "TurizmAlani",
    "YapayAda",
)
