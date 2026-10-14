"""
Parámetros de la lógica de control (Módulo 3).

Qué es este archivo:
    Reúne TODOS los valores numéricos y listas que usa el algoritmo de control,
    separados de la lógica. Para cambiar un umbral se edita solo este archivo.
    Cada valor indica su fuente (norma, definición meteorológica, tesis) o si
    es un supuesto del MVP. Las claves P1…P13 corresponden a las decisiones
    de diseño del autor.

Convención: "atenuación" = porcentaje de REDUCCIÓN de potencia respecto de la
nominal. 0 % = luminaria al 100 % de potencia; 50 % = luminaria al 50 %.
"""

from datetime import time

# ---------------------------------------------------------------------------
# P1 — Potencia y relación atenuación/potencia
# ---------------------------------------------------------------------------
# Potencia nominal por luminaria. Fuente: Capítulo 5 (promedio de 120 W,
# referencia del recambio LED de CABA, Signify 2025), valor adoptado por el autor.
POTENCIA_NOMINAL_W = 120

# SUPUESTO DEL MVP: la potencia consumida baja en forma proporcional a la
# atenuación: potencia = POTENCIA_NOMINAL_W × (1 − atenuación / 100).
# En la realidad la curva depende del driver LED de cada fabricante.

# ---------------------------------------------------------------------------
# P2 — Luces encendidas / apagadas
# ---------------------------------------------------------------------------
# La función de decisión recibe "luces encendidas sí/no" como dato de entrada.
# En el MVP ese dato se calcula con el horario astronómico (librería astral)
# para el punto central de cada zona, independiente de la API del clima.
# En producción lo informaría la telegestión (estado real de cada luminaria).
#
# SUPUESTO DEL MVP: el encendido y apagado real lo sigue manejando la
# fotocélula existente; el modelo aproxima su comportamiento con el horario
# astronómico. Por eso NO representa encendidos diurnos por tormentas muy
# oscuras (limitación del MVP). El sistema solo decide el nivel de atenuación
# mientras las luces están encendidas.
#
# Definición usada: salida y puesta del sol oficiales (el borde superior del
# sol en el horizonte), que es lo que calcula astral por defecto. Es una
# APROXIMACIÓN del comportamiento de la fotocélula, coherente con el horario
# astronómico que usa el Capítulo 5 para estimar las horas de operación.
ZONA_HORARIA = "America/Argentina/Buenos_Aires"

# Con las luces apagadas: porcentaje_atenuacion = 0 y potencia = 0 (tanto la
# estimada como la de la línea base). Así, al encenderse, la transición
# gradual (P12) arranca desde 0 %.

# ---------------------------------------------------------------------------
# P3 — Antigüedad máxima de una lectura de clima
# ---------------------------------------------------------------------------
# Si la última lectura de una zona es más vieja que esto, se considera vencida
# y activa el protocolo de seguridad (100 % de potencia).
# Criterio: 15 min = 3 rondas de 5 min; tolera hasta 2 rondas perdidas.
# La antigüedad se mide desde "consultado_en" (cuándo se consultó la API), no
# desde "observado_en" (el dt de la API, que puede tener varios minutos de
# atraso aunque la consulta sea reciente).
ANTIGUEDAD_MAXIMA_LECTURA_MIN = 15

# ---------------------------------------------------------------------------
# P4 — Visibilidad mínima (protocolo de seguridad)
# ---------------------------------------------------------------------------
# Por debajo de este valor → 100 % de potencia.
# Fuente: Organización Meteorológica Mundial (OMM): hay niebla cuando la
# visibilidad es menor a 1 km.
VISIBILIDAD_MINIMA_SEGURIDAD_M = 1000

# ---------------------------------------------------------------------------
# P5 — Lectura con datos faltantes
# ---------------------------------------------------------------------------
# Criterio conservador: si la API no informa la visibilidad, la nubosidad o el
# código de condición → 100 % de potencia (sin esos datos no se puede
# confirmar que las condiciones sean seguras para atenuar).
DATO_FALTANTE_ACTIVA_SEGURIDAD = True

# ---------------------------------------------------------------------------
# P6 — Códigos de condición de OpenWeatherMap que fuerzan el 100 %
# ---------------------------------------------------------------------------
# Fuente de los códigos: tabla de condiciones de OpenWeatherMap.
#
# Se EXCLUYEN 701 (neblina) y 721 (bruma): la neblina se controla por
# visibilidad (escalón "neblina" de P11, entre 1.000 y 5.000 m), y el protocolo
# de seguridad queda reservado para fenómenos peligrosos. Si con neblina o
# bruma la visibilidad baja de 1.000 m, igual actúa la seguridad por P4.
CODIGOS_EXCLUIDOS_DE_SEGURIDAD = {701, 721}

CODIGOS_CRITICOS = (
    set(range(200, 300))                 # 2xx: tormentas eléctricas
    | set(range(600, 700))               # 6xx: nieve
    | set(range(700, 800))               # 7xx: fenómenos atmosféricos (humo,
                                         #      polvo, niebla, ráfagas, tornado)
    | {502, 503, 504, 522, 531}          # lluvia intensa, muy intensa, extrema,
                                         # chaparrón intenso y chaparrón irregular
) - CODIGOS_EXCLUIDOS_DE_SEGURIDAD

# ---------------------------------------------------------------------------
# P7 — Humedad y precipitación
# ---------------------------------------------------------------------------
# Se guardan en lecturas_clima pero NO participan de la decisión. (El efecto
# de la humedad sobre la visibilidad ya lo captan P4 y P11.)

# ---------------------------------------------------------------------------
# P8 — Atenuación máxima absoluta (piso de potencia)
# ---------------------------------------------------------------------------
# Ninguna combinación de condiciones puede superar este valor.
# Fuente: EN 13201-2, reducción de dos categorías de iluminación
# (M3: 1,0 cd/m² → M5: 0,5 cd/m²); UNI 11248 admite hasta dos categorías de
# reducción.
# SUPUESTO DEL MVP: todas las calles del partido parten de la categoría M3 de
# EN 13201-2 (1,0 cd/m²). No hay un relevamiento de la categoría real de cada
# calle de Escobar; con otra categoría de partida, el porcentaje equivalente a
# "dos categorías" sería distinto. En producción se usaría la categoría de
# cada calle según el proyecto de iluminación del municipio.
ATENUACION_MAXIMA_ABSOLUTA_PCT = 50.0

# ---------------------------------------------------------------------------
# P9 — Atenuación máxima por tipo de vía
# ---------------------------------------------------------------------------
# Agrupación de los valores de tipo_via (tag highway de OSM).
GRUPOS_TIPO_VIA = {
    "principales": {
        "primary", "secondary", "tertiary",
        "primary_link", "secondary_link", "tertiary_link",
    },
    "locales": {"residential", "unclassified", "living_street"},
}

# Fuente: EN 13201-2 / UNI 11248.
#   Principales: una categoría de reducción → 25 %.
#   Locales: dos categorías de reducción → 50 %.
# Mismo SUPUESTO que P8: todas las calles parten de M3 (1,0 cd/m²); una
# categoría menos (M4, 0,75 cd/m²) equivale a −25 % y dos (M5, 0,5 cd/m²) a −50 %.
ATENUACION_MAXIMA_POR_GRUPO_PCT = {
    "principales": 25.0,
    "locales": 50.0,
}

# Cualquier tipo_via que no esté en los grupos anteriores (por ejemplo, un tipo
# nuevo que aparezca en una descarga futura de OSM) se trata como grupo
# "otros" y recibe 0 % de atenuación (criterio conservador).
GRUPO_OTROS = "otros"
ATENUACION_GRUPO_OTROS_PCT = 0.0

# ---------------------------------------------------------------------------
# P10 — Franjas horarias
# ---------------------------------------------------------------------------
# Del atardecer a HORA_CORTE_FRANJA: se permite FACTOR_PRIMERA_FRANJA × máximo
# de P9 (principales 12,5 %, locales 25 %). De HORA_CORTE_FRANJA al amanecer:
# máximo completo de P9.
# SUPUESTO DEL MVP: el corte a las 00:00 representa la caída del tránsito
# nocturno. En producción se calibraría con conteos de tránsito del municipio.
HORA_CORTE_FRANJA = time(0, 0)
FACTOR_PRIMERA_FRANJA = 0.5

# ---------------------------------------------------------------------------
# P11 — Escalones según el clima
# ---------------------------------------------------------------------------
# Fuente de los umbrales de visibilidad: codificación de los reportes
# meteorológicos de aviación (METAR). La niebla (FG) se informa con
# visibilidad menor a 1.000 m y la neblina (BR) con visibilidad entre 1.000 y
# 5.000 m; por encima de 5.000 m ya no se informa neblina.
#   MeteoSwiss, "With autumn comes the return of the foggy season",
#   Stay Safe – Safety Promotion for General Aviation, 17/10/2025.
#   https://staysafe.aero/en/gastbeitrag-meteoschweiz-mit-dem-herbst-beginnt-auch-wieder-die-nebelsaison/
# Por eso una visibilidad entre 5.000 y 10.000 m no baja el escalón: sin
# fenómeno de neblina reportado, el escalón lo decide la nubosidad.

# CAMBIO DEL 01/10/2026 (decisión del autor). Regla vigente:
#   visibilidad < 1.000 m, código crítico o falta de datos → seguridad (P4-P6)
#   1.000 a 4.999 m, cualquier nubosidad      → la mitad del máximo ("neblina")
#   ≥ 5.000 m y nubosidad = 100 %             → la mitad del máximo ("intermedio")
#   ≥ 5.000 m y nubosidad < 100 %             → el máximo ("optimo")
# Justificación:
#   - La seguridad sigue en la definición de niebla de la OMM: visibilidad
#     menor a 1.000 m (METAR: FG).
#   - Entre 1.000 y 5.000 m es neblina (METAR: BR, misma fuente de arriba). La
#     visibilidad es muy superior a la distancia de frenado urbana, así que se
#     atenúa con precaución (la mitad del máximo) en lugar de no atenuar.
#   - El intermedio por nubes queda solo con cielo cubierto (8 octas = 100 %).
#     La reducción por nubosidad tiene respaldo físico limitado: EN 13201-2
#     fija la luminancia mínima de cada categoría sin considerar la nubosidad,
#     y los topes de P9 garantizan la norma con cualquier cielo.
#   - El cambio reduce algo el margen respecto de la regla anterior (antes, con
#     neblina no se atenuaba); se considera suficiente porque la niebla
#     peligrosa (< 1.000 m) sigue yendo al 100 %.

# Límite inferior de la neblina (BR) y superior de la niebla (FG): coincide con
# VISIBILIDAD_MINIMA_SEGURIDAD_M (P4).
# Límite superior de la neblina (BR):
VISIBILIDAD_NEBLINA_MAX_M = 5000

# Óptimo: visibilidad ≥ VISIBILIDAD_OPTIMA_M y nubosidad < NUBOSIDAD_LIMITE_PCT
#         → máximo permitido por P9 y P10.
#   Es el mismo límite que el de la neblina: desde 5.000 m no se reporta
#   neblina y la visibilidad se considera suficiente para atenuar.
VISIBILIDAD_OPTIMA_M = VISIBILIDAD_NEBLINA_MAX_M

# Intermedio: visibilidad ≥ VISIBILIDAD_OPTIMA_M y nubosidad ≥ NUBOSIDAD_LIMITE_PCT
#             → la mitad del máximo permitido (motivo "intermedio").
#   100 % = 8 octas (cielo totalmente cubierto): 99 % es óptimo, 100 % intermedio.
#   (Hasta el 01/10/2026 era 87,5 % = 7 octas.)
NUBOSIDAD_LIMITE_PCT = 100.0
FACTOR_ESCALON_INTERMEDIO = 0.5

# Neblina: VISIBILIDAD_MINIMA_SEGURIDAD_M (P4) ≤ visibilidad < VISIBILIDAD_NEBLINA_MAX_M
#          → la mitad del máximo permitido (motivo "neblina"), con cualquier
#          nubosidad. 1.000 m exactos es neblina (P4 activa la seguridad solo
#          por debajo de 1 km); 5.000 m exactos ya no es neblina.
#   Se mantiene un motivo propio, distinto de "intermedio", para que el
#   dashboard y las estadísticas muestren por qué se atenuó menos.
#   (Hasta el 01/10/2026 era 0 %: con neblina no se atenuaba.)
FACTOR_ESCALON_NEBLINA = 0.5

# Historial de P11 (lo usa SOLO la prueba de reproducibilidad del control,
# verificar_simulador.py, para recalcular cada decisión guardada con la regla
# que estaba vigente en su ronda; el control usa siempre los valores de arriba).
# P11_REGLA_NUEVA_DESDE: momento en que el sistema empezó a usar la regla
# nueva, es decir, cuando se cortó ejecutar_sistema.py para reiniciarlo con
# estos valores. Las rondas anteriores se decidieron con REGLA_P11_ANTERIOR.
# Mientras sea None, la prueba de reproducibilidad no compara (avisa que falta).
# Corte de ejecutar_sistema.py: 21:18:15 del 01/10/2026 (última ronda con la
# regla anterior: 21:17:15). Las rondas desde el reinicio usan la regla nueva.
P11_REGLA_NUEVA_DESDE = "2026-10-01T21:18:15-03:00"
REGLA_P11_ANTERIOR = {
    "NUBOSIDAD_LIMITE_PCT": 87.5,     # 7 octas
    "FACTOR_ESCALON_NEBLINA": 0.0,    # con neblina no se atenuaba
}

# Menos de VISIBILIDAD_MINIMA_SEGURIDAD_M → protocolo de seguridad (P4).

# ---------------------------------------------------------------------------
# P12 — Transición gradual
# ---------------------------------------------------------------------------
# Máximo aumento de atenuación entre una ronda y la siguiente (cada 5 min).
# Solo limita los aumentos de atenuación (menos luz); las bajas de atenuación
# (más luz) y el paso al 100 % por seguridad son inmediatos.
# PARÁMETRO DE DISEÑO configurable.
MAX_AUMENTO_ATENUACION_POR_RONDA_PCT = 5.0

# La transición parte de la atenuación de la decisión anterior de la zona.
# Si esa decisión es más vieja que este valor (por ejemplo, el proceso estuvo
# detenido toda la noche), se parte de 0 % para no saltar de golpe a un nivel
# alto. Se usa el mismo valor que P3 (definido por el autor).
ANTIGUEDAD_MAXIMA_DECISION_ANTERIOR_MIN = 15

# ---------------------------------------------------------------------------
# P13 — Rampa de crepúsculo
# ---------------------------------------------------------------------------
# No se usa: la transición gradual de P12 ya genera la subida progresiva de la
# atenuación después del atardecer (arranca en 0 % al encenderse las luces).

# ---------------------------------------------------------------------------
# P14 — Factor de emisión de CO₂ de la red eléctrica (lo usa el dashboard)
# ---------------------------------------------------------------------------
# Decisión del autor (Módulo 5): MARGEN COMBINADO del ÚLTIMO AÑO PUBLICADO en
# el dataset oficial de la Secretaría de Energía.
# Unidad: kg de CO₂ por kWh (es el mismo número que t CO₂ por MWh).
#
# Fuente: Secretaría de Energía, «Cálculo del Factor de Emisión de CO2 de la
#   Red Argentina de Energía Eléctrica», recurso «Cálculo del factor de emisión
#   de la red 2013 a 2023», actualizado el 18/05/2026, licencia CC BY 4.0.
#   http://datos.energia.gob.ar/dataset/calculo-del-factor-de-emision-de-co2-de-la-red-argentina-de-energia-electrica
#   Copia local: referencias/factor_de_emision_2013_a_2023.xlsx,
#   hoja «Resumen Factores», fila «Margen Combinado», WOM = 0,5 WBM = 0,5, año 2023.
# Metodología: UNFCCC, «Tool to calculate the emission factor for an
#   electricity system», versión 7 (la que usa el archivo).
# Año: 2023 (el más reciente del archivo).
# Pesos: 0,5 margen de operación (Simple OM, 0,4293) + 0,5 margen de
#   construcción (0,0860). Es el caso «otros proyectos» de la herramienta
#   (primer período de acreditación): el proyecto es de eficiencia del lado de
#   la demanda, no una planta eólica ni solar (esas usan 0,75 / 0,25 → 0,3435).
#   Además es el valor más conservador de los dos que trae el archivo.
#   El valor se copió del archivo tal cual (no se recalculó): 0,2576 redondeado.
#
# Limitaciones:
#   (1) El margen de construcción cae de 0,2919 (2022) a 0,0860 (2023), lo que
#       baja el combinado de 0,3709 (2022) a 0,2576 (2023). No se investigó la
#       causa; el margen de construcción se calcula con las últimas unidades de
#       generación incorporadas a la red.
#   (2) La propia hoja aclara que la herramienta fue diseñada para proyectos de
#       reducción de emisiones tipo MDL y recomienda «la reconsideración de los
#       factores a utilizar [...] en caso de otros usos (por ejemplo la
#       estimación de la huella de carbono en el caso del consumo electrico
#       proveniente de la red)». Su aplicabilidad incluye proyectos de
#       eficiencia energética del lado de la demanda.
FACTOR_EMISION_KG_CO2_POR_KWH = 0.257644336922959
# Fuente con el detalle del margen (va en el tooltip de la tarjeta de CO₂)
FACTOR_EMISION_FUENTE = "SE 2023 · margen combinado (0,5/0,5)"
# Nombre corto de la fuente para la tarjeta (el resto va en el tooltip)
FACTOR_EMISION_FUENTE_CORTA = "Sec. de Energía 2023"
# Cita completa (se muestra al pasar el mouse sobre la fuente en la tarjeta)
FACTOR_EMISION_CITA = (
    "Secretaría de Energía, «Cálculo del Factor de Emisión de CO2 de la Red Argentina de "
    "Energía Eléctrica», recurso «Cálculo del factor de emisión de la red 2013 a 2023», "
    "actualizado el 18/05/2026, CC BY 4.0. Margen combinado 2023, pesos 0,5/0,5 "
    "(UNFCCC, Tool to calculate the emission factor for an electricity system, v7). "
    "http://datos.energia.gob.ar/dataset/calculo-del-factor-de-emision-de-co2-de-la-red-argentina-de-energia-electrica"
)
