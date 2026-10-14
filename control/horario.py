"""
Horario astronómico: ¿las luces están encendidas en una zona?

Qué hace este archivo:
    Calcula, con la librería astral, la salida y la puesta del sol oficiales
    para el punto central de una zona, y a partir de eso indica si las luces
    están encendidas (de la puesta a la salida del sol).

    SUPUESTO DEL MVP (P2): esto aproxima el comportamiento de la fotocélula
    existente. No representa encendidos diurnos por tormentas muy oscuras.
    En producción, este dato lo informaría la telegestión.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import sun

from control import parametros as P

ZONA = ZoneInfo(P.ZONA_HORARIA)


def ahora_local() -> datetime:
    """Fecha y hora actual en la zona horaria de Argentina."""
    return datetime.now(ZONA)


def salida_y_puesta(latitud: float, longitud: float, momento: datetime) -> tuple[datetime, datetime]:
    """Salida y puesta del sol oficiales del día de 'momento', en hora local."""
    observador = Observer(latitude=latitud, longitude=longitud)
    datos = sun(observador, date=momento.date(), tzinfo=ZONA)
    return datos["sunrise"], datos["sunset"]


def luces_encendidas(latitud: float, longitud: float, momento: datetime) -> bool:
    """True si 'momento' está entre la puesta del sol y la salida del sol."""
    salida, puesta = salida_y_puesta(latitud, longitud, momento)
    return momento < salida or momento >= puesta
