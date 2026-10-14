"""
Configuración visual y opciones del dashboard (Módulo 5).

Qué es este archivo:
    Reúne los colores, los textos fijos y las opciones de la interfaz. NO tiene
    parámetros de control: los umbrales de atenuación, el protocolo de seguridad
    y la antigüedad máxima (15 min) se leen de control/parametros.py, igual que
    el sistema real. Así el dashboard nunca "piensa distinto" que el control.
"""

# ---------------------------------------------------------------------------
# Colores (D3). Propuesta basada en las capturas del prototipo de Emergent.
# Verde, ámbar y rojo, pensados para distinguirse sobre el fondo oscuro.
# ---------------------------------------------------------------------------
COLOR_FONDO = "#090A0C"
COLOR_PANEL = "#11141B"
COLOR_BORDE = "#1F242E"
COLOR_TEXTO = "#E6E8EB"
COLOR_TEXTO_SUAVE = "#8B93A1"
COLOR_ACENTO = "#22C08A"

# Clases de estado de una luminaria en el mapa
CLASE_ACTIVA = "activa"            # atenuación > 0 %
CLASE_SIN_ATENUAR = "sin_atenuar"  # modo normal con 0 % (solo vías del grupo "otros", P9)
CLASE_SEGURIDAD = "seguridad"      # protocolo de seguridad: 100 %
CLASE_APAGADA = "apagada"          # luces apagadas (horario diurno)
CLASE_SIN_DATO = "sin_dato"        # la zona no tiene una decisión actual

COLORES_CLASE = {
    CLASE_ACTIVA: "#22C08A",
    CLASE_SIN_ATENUAR: "#EC9E00",
    CLASE_SEGURIDAD: "#E5484D",
    CLASE_APAGADA: "#4B5563",
    CLASE_SIN_DATO: "#9CA3AF",
}

LEYENDA_CLASE = {
    CLASE_ACTIVA: "Atenuación activa",
    CLASE_SIN_ATENUAR: "Al 100 %, sin atenuar",
    CLASE_SEGURIDAD: "Seguridad (100 %)",
    CLASE_APAGADA: "Luces apagadas",
    CLASE_SIN_DATO: "Sin dato actual",
}

# Curva de consumo nocturno
COLOR_CURVA_GEMELO = COLOR_ACENTO
COLOR_CURVA_TRADICIONAL = COLOR_TEXTO

# ---------------------------------------------------------------------------
# Mapa: "brillo" de cada luminaria según su potencia (punto 3 del autor)
# ---------------------------------------------------------------------------
# Las luminarias encendidas se dibujan en amarillo cálido. La intensidad del
# color sigue a la potencia: 100 % = color pleno; con más atenuación, más
# tenue (se mezcla con el fondo). Son valores de visualización.
COLOR_LUZ = "#FFC94A"
INTENSIDAD_MINIMA = 0.30      # intensidad a la menor potencia posible (50 %, P8)
FACTOR_LOCALES = 0.72         # las locales se ven más tenues que las principales
TAMANIO_PRINCIPAL_PX = 5.5
TAMANIO_LOCAL_PX = 3.2
HALO_FACTOR = 2.4             # halo alrededor de cada punto (efecto de brillo)
HALO_OPACIDAD = 0.08

# ---------------------------------------------------------------------------
# Refresco (D11): el panel de estado se vuelve a consultar cada 60 segundos.
# ---------------------------------------------------------------------------
REFRESCO_S = 60

# ---------------------------------------------------------------------------
# Mapa (D2): vista del partido completo o de una zona. Son valores de
# visualización (encuadre), no parámetros del sistema.
# ---------------------------------------------------------------------------
ESTILO_MAPA = "carto-darkmatter"   # mapa base oscuro de CARTO, sin token
ZOOM_PARTIDO = 10.6
ZOOM_ZONA = 12.6
TODAS_LAS_ZONAS = "Todo el partido"

# ---------------------------------------------------------------------------
# Simulador (D5, D7, D9)
# ---------------------------------------------------------------------------
# Condiciones del selector: código de condición de OpenWeatherMap.
# En pantalla va el nombre en castellano (regla del autor: ningún código interno
# a la vista); el número queda en el tooltip y en la guía.
CONDICIONES_SIMULADOR = {
    "Despejado": 800,
    "Muy nublado (85–100 %)": 804,
    "Lluvia moderada": 501,
    "Lluvia intensa": 502,
    "Tormenta": 211,
    "Niebla": 741,
}

# Escenarios preconfigurados (definidos por el autor):
# visibilidad (m), nubosidad (%), código de condición y hora (HH:MM), o bien
# "minutos_tras_puesta" para una hora relativa a la puesta del sol.
ESCENARIOS = {
    "Noche Clara": {"visibilidad": 10000, "nubosidad": 10, "codigo": 800, "hora": "02:00"},
    "Noche Nublada": {"visibilidad": 10000, "nubosidad": 100, "codigo": 804, "hora": "02:00"},
    "Niebla Densa": {"visibilidad": 300, "nubosidad": 100, "codigo": 741, "hora": "02:00"},
    # Atardecer: la hora no es fija, es la puesta del sol + 30 min, calculada
    # con astral para la fecha elegida en el simulador (ver simulador.hora_escenario).
    "Atardecer": {"visibilidad": 10000, "nubosidad": 20, "codigo": 800, "hora": None,
                  "minutos_tras_puesta": 30},
    "Tormenta": {"visibilidad": 4000, "nubosidad": 100, "codigo": 211, "hora": "23:00"},
    "Día": {"visibilidad": 10000, "nubosidad": 10, "codigo": 800, "hora": "14:00"},
}

# Rango de los controles: OpenWeatherMap informa la visibilidad hasta
# 10.000 m y la nubosidad de 0 a 100 %. La hora va de a 15 minutos (D7).
VISIBILIDAD_MAXIMA_API_M = 10000
PASO_VISIBILIDAD_M = 100
PASO_HORA_MIN = 15

# Tope de seguridad del bucle que busca el nivel de estabilización (D6).
# Con los parámetros actuales se estabiliza en 10 rondas o menos.
MAX_RONDAS_SIMULACION = 200

# ---------------------------------------------------------------------------
# Nombres en castellano de los códigos internos (regla del autor, 01/10/2026):
# en pantalla no se muestra ningún código tal cual, pero tampoco se pierde la
# información: se muestra con un nombre común. El código original queda en el
# tooltip, en la guía del dashboard y en la descarga CSV del detalle.
# ---------------------------------------------------------------------------
# Estado de la red (rótulo de la derecha de la franja)
NOMBRE_ESTADO = {
    "CONTROL_DETENIDO": "Control detenido",
    "SEGURIDAD_NIEBLA": "Seguridad: niebla",
    "SEGURIDAD_TORMENTA": "Seguridad: tormenta",
    "SEGURIDAD_CLIMA": "Seguridad: clima adverso",
    "SEGURIDAD_DATOS": "Seguridad: falla de datos",
    "SEGURIDAD_100": "Seguridad: todo el partido",
    "SEGURIDAD_PARCIAL": "Seguridad parcial",
    "VERIFICAR_CONTROL": "Zonas sin dato",
    "LUCES_APAGADAS": "Horario diurno",
    "ATENUACION_OPTIMA": "Clima favorable",
    "ATENUACION_INTERMEDIA": "Cielo totalmente cubierto",
    "ATENUACION_NEBLINA": "Neblina",
    "ATENUACION_ACTIVA": "Climas mixtos",
    "SIMULADOR": "Simulación",
}

# Motivos de decisiones_control. "{vis}" se completa con P4 (visibilidad mínima).
NOMBRE_MOTIVO = {
    "luces_apagadas": "Luces apagadas (de día)",
    "optimo": "Clima favorable",
    "intermedio": "Cielo totalmente cubierto",
    "neblina": "Neblina",
    "error_base_datos": "Falla al consultar la base de datos",
    "sin_lectura": "Sin lecturas de clima",
    "lectura_fallida": "Falló la consulta del clima",
    "lectura_vencida": "Lectura de clima vencida",
    "visibilidad_sin_dato": "Falta el dato de visibilidad",
    "nubosidad_sin_dato": "Falta el dato de nubosidad",
    "condicion_sin_dato": "Falta el tipo de cielo",
    "condicion_critica": "Condición climática peligrosa",
    "visibilidad_baja": "Visibilidad menor a {vis} m",
}

# Condiciones de OpenWeatherMap. Si llega un código que no está acá, se
# muestra la descripción que da la API.
NOMBRE_CONDICION = {
    200: "Tormenta con lluvia débil", 201: "Tormenta con lluvia", 202: "Tormenta con lluvia intensa",
    210: "Tormenta débil", 211: "Tormenta", 212: "Tormenta fuerte", 221: "Tormenta irregular",
    230: "Tormenta con llovizna débil", 231: "Tormenta con llovizna", 232: "Tormenta con llovizna intensa",
    300: "Llovizna débil", 301: "Llovizna", 302: "Llovizna intensa", 310: "Llovizna débil con lluvia",
    311: "Llovizna con lluvia", 312: "Llovizna intensa con lluvia", 313: "Lluvia y llovizna",
    314: "Lluvia intensa y llovizna", 321: "Chaparrón de llovizna",
    500: "Lluvia débil", 501: "Lluvia moderada", 502: "Lluvia intensa", 503: "Lluvia muy intensa",
    504: "Lluvia extrema", 511: "Lluvia helada", 520: "Chaparrón débil", 521: "Chaparrón",
    522: "Chaparrón intenso", 531: "Chaparrones irregulares",
    600: "Nevada débil", 601: "Nieve", 602: "Nevada intensa", 611: "Aguanieve",
    612: "Chaparrón débil de aguanieve", 613: "Chaparrón de aguanieve", 615: "Lluvia débil y nieve",
    616: "Lluvia y nieve", 620: "Chaparrón débil de nieve", 621: "Chaparrón de nieve",
    622: "Chaparrón intenso de nieve",
    701: "Neblina", 711: "Humo", 721: "Bruma", 731: "Remolinos de arena o polvo", 741: "Niebla",
    751: "Arena", 761: "Polvo", 762: "Ceniza volcánica", 771: "Ráfagas", 781: "Tornado",
    800: "Despejado", 801: "Pocas nubes", 802: "Nubes dispersas", 803: "Mayormente nublado",
    804: "Muy nublado (85–100 %)",
}

# Tipos de vía de OpenStreetMap (tag highway) y grupos de P9
NOMBRE_TIPO_VIA = {
    "primary": "Avenida principal",
    "primary_link": "Acceso a avenida principal",
    "secondary": "Avenida secundaria",
    "secondary_link": "Acceso a avenida secundaria",
    "tertiary": "Calle principal",
    "tertiary_link": "Acceso a calle principal",
    "residential": "Calle residencial",
    "unclassified": "Calle local",
    "living_street": "Calle de convivencia (prioridad peatonal)",
}
NOMBRE_TIPO_VIA_OTRO = "Otra vía"
NOMBRE_GRUPO = {"principales": "vía principal", "locales": "calle local", "otros": "otra vía, sin atenuación"}

# ---------------------------------------------------------------------------
# Textos fijos
# ---------------------------------------------------------------------------
PIE = "Proyecto Final de Ingeniería en Informática · USAL 2026"
PIE_CORTO = "Proyecto Final USAL 2026"
