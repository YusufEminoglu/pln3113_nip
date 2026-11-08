# -*- coding: utf-8 -*-
"""SLD dosyalarını Qt XML ile okur (eklentinin kendi SLD'leri; harici XML ayrıştırıcısı yok)."""
from __future__ import annotations

from qgis.PyQt.QtXml import QDomDocument


def dom(text: str) -> QDomDocument:
    doc = QDomDocument()
    doc.setContent(text)  # ad alanı işleme kapalı: etiketler önekleriyle ("ogc:Filter")
    return doc


def tum(parent, ad: str) -> list:
    """Altındaki bütün ad etiketli öğeler (sırayla)."""
    nodes = parent.elementsByTagName(ad)
    return [nodes.at(i).toElement() for i in range(nodes.count())]


def cocuk(parent, ad: str):
    """Doğrudan çocuklar arasında ilk ad etiketli öğe; yoksa None."""
    node = parent.firstChildElement(ad)
    return None if node.isNull() else node


def metin(el) -> str:
    return el.text().strip() if el is not None and not el.isNull() else ""
