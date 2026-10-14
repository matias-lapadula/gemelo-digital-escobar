"""
Simulador climático manual (Módulo 5, pestaña "Simulador").

Qué hace este archivo:
    Calcula qué haría el sistema con un clima elegido a mano, usando
    EXACTAMENTE las mismas funciones que el control real:
        - control.logica.decidir()        → la decisión de atenuación;
        - control.logica.potencias_kw()   → la potencia de cada zona;
        - control.horario.luces_encendidas() → si las luces están encendidas.
    No tiene umbrales propios ni copia la lógica: si se cambia un valor en
    control/parametros.py, cambian a la vez el sistema real y el simulador.
    Nunca escribe en la base de datos.

Cómo arma la simulación:
    1. Construye una "lectura" con la misma forma que una fila de
       lecturas_clima: consulta exitosa, hecha en el mismo momento simulado
       (así no queda vencida por P3), con la visibilidad, la nubosidad y el
       código de condición elegidos.
    2. Para cada zona, calcula con astral si las luces están encendidas en la
       fecha y hora elegidas, en el punto central de la zona.
    3. Transición gradual (D6): llama a decidir() ronda tras ronda, pasándole
       como "decisión anterior" su propio resultado, partiendo de 0 %, hasta
       que el resultado deja de cambiar. Así muestra el nivel en que se
       estabiliza la atenuación y cuántas rondas de 5 minutos tarda.
"""

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from control.horario import ZONA, luces_encendidas, salida_y_puesta
from control.logica import Decision, decidir, potencias_kw
from dashboard import config as C


@dataclass
class ResultadoZona:
    zona_id: int
    nombre: str
    luces_encendidas: bool
    decision: Decision        # decisión en la que se estabiliza
    rondas: int               # rondas hasta llegar a ese nivel
    nominal_kw: float
    estimada_kw: float


def hora_escenario(escenario: dict, fecha: date, zonas: list[dict]) -> str:
    """
    Hora (HH:MM) de un escenario. Si el escenario define "minutos_tras_puesta"
    (Atardecer), es la puesta del sol oficial calculada con astral para esa
    fecha en el centro del partido (promedio de los puntos centrales de las
    zonas), más esos minutos, redondeada hacia arriba al minuto.
    """
    if escenario.get("minutos_tras_puesta") is None:
        return escenario["hora"]
    latitud = sum(z["latitud"] for z in zonas) / len(zonas)
    longitud = sum(z["longitud"] for z in zonas) / len(zonas)
    _, puesta = salida_y_puesta(latitud, longitud, datetime.combine(fecha, time(12), tzinfo=ZONA))
    momento = puesta + timedelta(minutes=escenario["minutos_tras_puesta"])
    minutos = math.ceil((momento.hour * 3600 + momento.minute * 60 + momento.second
                         + momento.microsecond / 1e6) / 60)
    return f"{minutos // 60 % 24:02d}:{minutos % 60:02d}"


def lectura_simulada(visibilidad_m: float, nubosidad_pct: float,
                     condicion_id: int, momento: datetime) -> dict:
    """Lectura con la misma forma que una fila de lecturas_clima."""
    return {
        "id": None,
        "exito": True,
        "consultado_en": momento,   # consultada "ahora": no está vencida (P3)
        "visibilidad_m": visibilidad_m,
        "nubosidad_pct": nubosidad_pct,
        "condicion_id": condicion_id,
    }


def estabilizar(lectura: dict, encendidas: bool, momento: datetime) -> tuple[Decision, int]:
    """
    Repite decidir() con su propio resultado anterior, como harían las rondas
    reales con el clima fijo, hasta que la atenuación deja de cambiar.
    Devuelve (decisión estable, rondas necesarias para llegar a ella).
    """
    decision = decidir(lectura, encendidas, momento, anterior=None, error_base_datos=False)
    rondas = 1
    while rondas < C.MAX_RONDAS_SIMULACION:
        # Misma forma que _anterior_vigente() de ejecutar_control.py
        anterior = {
            "principales": decision.atenuacion["principales"],
            "locales": decision.atenuacion["locales"],
        }
        siguiente = decidir(lectura, encendidas, momento, anterior=anterior, error_base_datos=False)
        if siguiente.atenuacion == decision.atenuacion and siguiente.motivo == decision.motivo:
            break
        decision = siguiente
        rondas += 1
    return decision, rondas


def simular(visibilidad_m: float, nubosidad_pct: float, condicion_id: int,
            fecha: date, hora: time, zonas: list[dict], cantidades: dict) -> list[ResultadoZona]:
    """
    Simula las 7 zonas con el mismo clima.
    cantidades = {zona_id: {grupo: cantidad de luminarias}}.
    """
    momento = datetime.combine(fecha, hora, tzinfo=ZONA)
    lectura = lectura_simulada(visibilidad_m, nubosidad_pct, condicion_id, momento)
    resultados = []
    for zona in zonas:
        encendidas = luces_encendidas(zona["latitud"], zona["longitud"], momento)
        decision, rondas = estabilizar(lectura, encendidas, momento)
        nominal, estimada = potencias_kw(decision, cantidades.get(zona["id"], {}))
        resultados.append(ResultadoZona(zona["id"], zona["nombre"], encendidas,
                                        decision, rondas, nominal, estimada))
    return resultados
