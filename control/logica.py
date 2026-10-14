"""
Lógica de control: decide el porcentaje de atenuación de una zona.

Qué hace este archivo:
    Contiene la función decidir(), que es el núcleo del algoritmo de control
    por parámetros límite (Capítulo 3 de la tesis). Es una función "pura": no
    consulta internet ni la base de datos; recibe los datos y devuelve la
    decisión. Por eso se puede probar con casos simulados y la va a poder usar
    también el simulador del dashboard (Módulo 5).

Orden de evaluación (el primer paso que se cumple decide):
    1. Luces apagadas → no se atenúa (0 %) y la potencia es 0.
    2. Protocolo de seguridad → 100 % de potencia (0 % de atenuación) si:
       no se pudo consultar la base de datos, no hay lectura, la lectura
       falló, está vencida, falta un dato clave, el código de condición es
       crítico o la visibilidad es menor a 1 km.
    3. Escalón por clima (óptimo / intermedio / neblina) dentro del máximo
       permitido por tipo de vía (P9) y franja horaria (P10).
    4. Topes: atenuación máxima absoluta (P8) y transición gradual (P12).

Todos los umbrales vienen de control/parametros.py.
"""

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from control import parametros as P

# Motivos posibles de cada decisión (se guardan en decisiones_control.motivo)
MOTIVO_APAGADAS = "luces_apagadas"
MOTIVO_ERROR_BASE_DATOS = "error_base_datos"   # falló la consulta de la última lectura
MOTIVO_SIN_LECTURA = "sin_lectura"             # la zona no tiene ninguna lectura guardada
MOTIVO_LECTURA_FALLIDA = "lectura_fallida"
MOTIVO_LECTURA_VENCIDA = "lectura_vencida"
MOTIVO_VISIBILIDAD_SIN_DATO = "visibilidad_sin_dato"
MOTIVO_NUBOSIDAD_SIN_DATO = "nubosidad_sin_dato"
MOTIVO_CONDICION_SIN_DATO = "condicion_sin_dato"
MOTIVO_CONDICION_CRITICA = "condicion_critica"
MOTIVO_VISIBILIDAD_BAJA = "visibilidad_baja"
MOTIVO_OPTIMO = "optimo"
MOTIVO_INTERMEDIO = "intermedio"
MOTIVO_NEBLINA = "neblina"

FRANJA_PRIMERA = "atardecer_a_corte"
FRANJA_SEGUNDA = "corte_a_amanecer"

# Todos los grupos de vías, incluido "otros"
GRUPOS = list(P.ATENUACION_MAXIMA_POR_GRUPO_PCT) + [P.GRUPO_OTROS]


@dataclass
class Decision:
    """Resultado de decidir() para una zona."""
    modo: str                      # 'apagadas' / 'normal' / 'seguridad'
    motivo: str                    # uno de los MOTIVO_*
    franja: str | None             # FRANJA_* o None si las luces están apagadas
    atenuacion: dict = field(default_factory=dict)  # {grupo: % de atenuación}


def grupo_de(tipo_via: str | None) -> str:
    """Devuelve el grupo (principales / locales / otros) de un tipo de vía."""
    for grupo, tipos in P.GRUPOS_TIPO_VIA.items():
        if tipo_via in tipos:
            return grupo
    return P.GRUPO_OTROS


def _todo_en(valor: float) -> dict:
    return {grupo: valor for grupo in GRUPOS}


def _a_datetime(valor) -> datetime | None:
    """Acepta un datetime o un texto ISO (como lo devuelve Supabase)."""
    if valor is None or isinstance(valor, datetime):
        return valor
    return datetime.fromisoformat(valor)


def franja_horaria(ahora: datetime) -> str:
    """
    Indica en qué franja nocturna está 'ahora' (hora local), con las luces
    encendidas. Se usa el mediodía para separar la noche que empieza (tarde)
    de la que termina (mañana), ya que las luces nunca están encendidas al
    mediodía.
    """
    hora = ahora.time()
    corte = P.HORA_CORTE_FRANJA
    mediodia = time(12, 0)
    if corte <= mediodia:
        # Corte después de medianoche (ej. 00:00): primera franja = tarde/noche
        es_primera = hora >= mediodia or hora < corte
    else:
        # Corte antes de medianoche (ej. 23:00)
        es_primera = mediodia <= hora < corte
    return FRANJA_PRIMERA if es_primera else FRANJA_SEGUNDA


def _chequeo_seguridad(lectura: dict | None, ahora: datetime) -> str | None:
    """Devuelve el motivo si corresponde el protocolo de seguridad, o None."""
    if lectura is None:
        return MOTIVO_SIN_LECTURA
    if not lectura.get("exito"):
        return MOTIVO_LECTURA_FALLIDA

    consultado_en = _a_datetime(lectura.get("consultado_en"))
    limite = timedelta(minutes=P.ANTIGUEDAD_MAXIMA_LECTURA_MIN)
    if consultado_en is None or ahora - consultado_en > limite:
        return MOTIVO_LECTURA_VENCIDA

    if P.DATO_FALTANTE_ACTIVA_SEGURIDAD:
        if lectura.get("visibilidad_m") is None:
            return MOTIVO_VISIBILIDAD_SIN_DATO
        if lectura.get("nubosidad_pct") is None:
            return MOTIVO_NUBOSIDAD_SIN_DATO
        if lectura.get("condicion_id") is None:
            return MOTIVO_CONDICION_SIN_DATO

    if lectura["condicion_id"] in P.CODIGOS_CRITICOS:
        return MOTIVO_CONDICION_CRITICA
    if lectura["visibilidad_m"] < P.VISIBILIDAD_MINIMA_SEGURIDAD_M:
        return MOTIVO_VISIBILIDAD_BAJA
    return None


def _escalon(lectura: dict) -> tuple[str, float]:
    """Devuelve (motivo, factor) del escalón climático (P11)."""
    visibilidad = lectura["visibilidad_m"]
    nubosidad = lectura["nubosidad_pct"]
    if visibilidad >= P.VISIBILIDAD_OPTIMA_M and nubosidad < P.NUBOSIDAD_LIMITE_PCT:
        return MOTIVO_OPTIMO, 1.0
    if visibilidad >= P.VISIBILIDAD_NEBLINA_MAX_M:
        # Visibilidad ≥ 5.000 m (sin neblina) pero cielo cubierto: nubosidad ≥ NUBOSIDAD_LIMITE_PCT
        return MOTIVO_INTERMEDIO, P.FACTOR_ESCALON_INTERMEDIO
    # Neblina: 1.000 ≤ visibilidad < 5.000 (lo menor ya lo atrapó la seguridad)
    return MOTIVO_NEBLINA, P.FACTOR_ESCALON_NEBLINA


def decidir(
    lectura: dict | None,
    luces_encendidas: bool,
    ahora: datetime,
    anterior: dict | None = None,
    error_base_datos: bool = False,
) -> Decision:
    """
    Decide la atenuación de una zona.

    Parámetros:
        lectura: última fila de lecturas_clima de la zona (o None si no hay).
        luces_encendidas: dato de entrada. En el MVP lo calcula el horario
            astronómico; en producción lo informaría la telegestión.
        ahora: fecha y hora actual con zona horaria.
        anterior: atenuación de la decisión anterior por grupo, por ejemplo
            {"principales": 10.0, "locales": 20.0}, o None. Se usa para la
            transición gradual (P12).
        error_base_datos: True si no se pudo consultar la última lectura en la
            base de datos. Activa el protocolo de seguridad con su propio
            motivo, distinto de "sin_lectura" (la zona no tiene lecturas).
    """
    # 1. Luces apagadas
    if not luces_encendidas:
        return Decision("apagadas", MOTIVO_APAGADAS, None, _todo_en(0.0))

    franja = franja_horaria(ahora)

    # 2. Protocolo de seguridad: 100 % de potencia, inmediato
    if error_base_datos:
        return Decision("seguridad", MOTIVO_ERROR_BASE_DATOS, franja, _todo_en(0.0))
    motivo_seguridad = _chequeo_seguridad(lectura, ahora)
    if motivo_seguridad:
        return Decision("seguridad", motivo_seguridad, franja, _todo_en(0.0))

    # 3. Escalón climático dentro del máximo por grupo y franja
    motivo, factor_clima = _escalon(lectura)
    factor_franja = P.FACTOR_PRIMERA_FRANJA if franja == FRANJA_PRIMERA else 1.0

    atenuacion = {}
    for grupo in GRUPOS:
        if grupo == P.GRUPO_OTROS:
            maximo = P.ATENUACION_GRUPO_OTROS_PCT
        else:
            maximo = P.ATENUACION_MAXIMA_POR_GRUPO_PCT[grupo]
        objetivo = maximo * factor_franja * factor_clima

        # 4a. Tope absoluto (P8)
        objetivo = min(objetivo, P.ATENUACION_MAXIMA_ABSOLUTA_PCT)

        # 4b. Transición gradual (P12): solo limita los AUMENTOS de atenuación
        previo = (anterior or {}).get(grupo, 0.0)
        if objetivo > previo:
            objetivo = min(objetivo, previo + P.MAX_AUMENTO_ATENUACION_POR_RONDA_PCT)

        atenuacion[grupo] = round(objetivo, 2)

    return Decision("normal", motivo, franja, atenuacion)


def potencias_kw(decision: Decision, cantidades: dict) -> tuple[float, float]:
    """
    Calcula (potencia nominal, potencia estimada) de una zona en kW.
    cantidades = {grupo: cantidad de luminarias}.
    Supuesto P1: la potencia baja en proporción a la atenuación.
    Con las luces apagadas, ambas potencias son 0.
    """
    if decision.modo == "apagadas":
        return 0.0, 0.0
    nominal_w = 0.0
    estimada_w = 0.0
    for grupo, cantidad in cantidades.items():
        nominal_w += cantidad * P.POTENCIA_NOMINAL_W
        atenuacion = decision.atenuacion.get(grupo, 0.0)
        estimada_w += cantidad * P.POTENCIA_NOMINAL_W * (1 - atenuacion / 100)
    return round(nominal_w / 1000, 3), round(estimada_w / 1000, 3)
