"""
Interpretación de los datos del sistema para mostrarlos en el dashboard.

Qué hace este archivo:
    Funciones "puras" (sin Streamlit ni base de datos), que se pueden probar
    con datos simulados:
    - Rótulo de estado de cada decisión (D10) y clase de color del mapa (D3).
    - Vigencia: si el sistema de control está detenido, en forma global y por
      zona (D11). Usa la MISMA constante de 15 minutos que P3.
    - Agrupación de las filas de decisiones_control por ronda (D12).
    - Energía, ahorro y cobertura de una noche (D13) y emisiones de CO₂ (D14).

    No decide nada del control: solo lee lo que el control ya decidió. La
    potencia de cada luminaria se calcula con potencias_kw() de
    control/logica.py, la misma función que usa el sistema real.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import pandas as pd

from control import parametros as P
from control import logica as L
from control.horario import ZONA, salida_y_puesta
from dashboard import config as C
from ejecutar_clima import ATRASO_PARA_AVISO_S, INTERVALO_S

# ---------------------------------------------------------------------------
# Rótulos de estado (D10)
# ---------------------------------------------------------------------------
ROTULO_APAGADAS = "Luces apagadas"
ROTULO_ACTIVA = "Atenuación activa"
ROTULO_NEBLINA = "Atenuación reducida (neblina)"
ROTULO_NIEBLA = "Seguridad: Niebla"
ROTULO_TORMENTA = "Seguridad: Tormenta"
ROTULO_CLIMA_ADVERSO = "Seguridad: Clima adverso"
ROTULO_FALLA_DATOS = "Seguridad: Falla de datos"
ROTULO_SIN_DATO = "Sin dato actual"
# Rótulos de las zonas que atenúan. Desde el cambio de P11 del 01/10/2026 la
# neblina también atenúa (la mitad del máximo), con su rótulo propio.
ROTULOS_ATENUANDO = (ROTULO_ACTIVA, ROTULO_NEBLINA)

# Código de OpenWeatherMap de la niebla (fog)
CODIGO_NIEBLA = 741

MOTIVOS_FALLA_DE_DATOS = {
    L.MOTIVO_ERROR_BASE_DATOS,
    L.MOTIVO_SIN_LECTURA,
    L.MOTIVO_LECTURA_FALLIDA,
    L.MOTIVO_LECTURA_VENCIDA,
    L.MOTIVO_VISIBILIDAD_SIN_DATO,
    L.MOTIVO_NUBOSIDAD_SIN_DATO,
    L.MOTIVO_CONDICION_SIN_DATO,
}


def rotulo(motivo: str, condicion_id: int | None = None) -> str:
    """
    Texto de estado de una decisión, según D10. Para 'condicion_critica' el
    fenómeno se obtiene del código de condición de la lectura usada.
    """
    if motivo == L.MOTIVO_APAGADAS:
        return ROTULO_APAGADAS
    if motivo in (L.MOTIVO_OPTIMO, L.MOTIVO_INTERMEDIO):
        return ROTULO_ACTIVA
    if motivo == L.MOTIVO_NEBLINA:
        return ROTULO_NEBLINA
    if motivo == L.MOTIVO_VISIBILIDAD_BAJA:
        return ROTULO_NIEBLA
    if motivo == L.MOTIVO_CONDICION_CRITICA:
        if condicion_id == CODIGO_NIEBLA:
            return ROTULO_NIEBLA
        if condicion_id is not None and 200 <= condicion_id < 300:
            return ROTULO_TORMENTA
        # 502, 503, 504, 522, 531, 6xx y los demás 7xx críticos
        return ROTULO_CLIMA_ADVERSO
    if motivo in MOTIVOS_FALLA_DE_DATOS:
        return ROTULO_FALLA_DATOS
    return f"Motivo desconocido ({motivo})"


# Rótulos cortos para la tabla compacta "Estado por zona" (punto 15 de la
# revisión del 01/10/2026): el texto completo queda en el tooltip.
ROTULO_CORTO = {
    ROTULO_ACTIVA: "Atenuando",
    ROTULO_NEBLINA: "Neblina",
    ROTULO_NIEBLA: "Seg. niebla",
    ROTULO_TORMENTA: "Seg. tormenta",
    ROTULO_CLIMA_ADVERSO: "Seg. clima",
    ROTULO_FALLA_DATOS: "Seg. datos",
    ROTULO_APAGADAS: "Apagadas",
}


def rotulo_corto(rot: str) -> str:
    return ROTULO_CORTO.get(rot, rot)


def nombre_condicion(codigo, descripcion: str | None = None, corto: bool = False) -> str:
    """
    Condición de OpenWeatherMap en palabras; si el código no está en la tabla,
    la descripción de la API. corto=True saca la aclaración entre paréntesis
    ("Muy nublado (85–100 %)" → "Muy nublado"), para la tabla de detalle.
    """
    if codigo is None or (isinstance(codigo, float) and pd.isna(codigo)):
        return "—"
    nombre = C.NOMBRE_CONDICION.get(int(codigo))
    if nombre:
        return nombre.split(" (")[0] if corto else nombre
    return (descripcion or f"condición {int(codigo)}").capitalize()


def nombre_motivo(motivo: str | None, condicion_id=None) -> str:
    """Motivo de decisiones_control en palabras (con el fenómeno si es una condición peligrosa)."""
    if motivo is None:
        return "—"
    texto = C.NOMBRE_MOTIVO.get(motivo, motivo).format(vis=num(P.VISIBILIDAD_MINIMA_SEGURIDAD_M, 0))
    if motivo == L.MOTIVO_CONDICION_CRITICA and condicion_id is not None \
            and not (isinstance(condicion_id, float) and pd.isna(condicion_id)):
        texto += ": " + nombre_condicion(condicion_id).lower()
    return texto


def nombre_via(tipo_via: str | None) -> str:
    """Tipo de vía de OpenStreetMap en palabras."""
    return C.NOMBRE_TIPO_VIA.get(tipo_via, C.NOMBRE_TIPO_VIA_OTRO)


def clase_luminaria(modo: str | None, atenuacion: float, vigente: bool) -> str:
    """Clase de color del mapa (D3) para una luminaria."""
    if not vigente or modo is None:
        return C.CLASE_SIN_DATO
    if modo == "apagadas":
        return C.CLASE_APAGADA
    if modo == "seguridad":
        return C.CLASE_SEGURIDAD
    return C.CLASE_ACTIVA if atenuacion > 0 else C.CLASE_SIN_ATENUAR


def decision_desde_fila(fila: dict) -> L.Decision:
    """
    Reconstruye el objeto Decision de control/logica.py a partir de una fila
    de decisiones_control, para poder usar potencias_kw() sin reescribirla.
    La tabla guarda principales y locales; el grupo "otros" no se guarda
    porque su atenuación es siempre ATENUACION_GRUPO_OTROS_PCT (0 %, P9).
    """
    return L.Decision(
        modo=fila["modo"],
        motivo=fila["motivo"],
        franja=fila.get("franja"),
        atenuacion={
            "principales": float(fila["atenuacion_principales_pct"]),
            "locales": float(fila["atenuacion_locales_pct"]),
            P.GRUPO_OTROS: P.ATENUACION_GRUPO_OTROS_PCT,
        },
    )


def potencia_luminaria_w(decision: L.Decision, grupo: str) -> float:
    """Potencia estimada de UNA luminaria del grupo, en W (misma función P1)."""
    _, estimada_kw = L.potencias_kw(decision, {grupo: 1})
    return estimada_kw * 1000


# ---------------------------------------------------------------------------
# Vigencia: ¿el sistema de control está funcionando? (D11)
# ---------------------------------------------------------------------------
LIMITE_VIGENCIA = timedelta(minutes=P.ANTIGUEDAD_MAXIMA_LECTURA_MIN)  # P3


@dataclass
class Vigencia:
    detenido: bool                  # True si la última fila tiene más de 15 min
    ultima: datetime | None         # hora de la última fila (cualquier zona)
    por_zona: dict                  # {zona_id: True si la zona tiene dato actual}
    ultima_por_zona: dict           # {zona_id: hora de su última fila o None}


def evaluar_vigencia(ultimas: dict, ahora: datetime) -> Vigencia:
    """
    ultimas = {zona_id: fila de decisiones_control (con 'calculado_en' como
    datetime) o None}. Una zona sin fila, o con una fila de más de 15 minutos,
    no tiene dato actual.
    """
    ultima_por_zona = {z: (f["calculado_en"] if f else None) for z, f in ultimas.items()}
    por_zona = {
        z: (t is not None and ahora - t <= LIMITE_VIGENCIA)
        for z, t in ultima_por_zona.items()
    }
    horas = [t for t in ultima_por_zona.values() if t is not None]
    ultima = max(horas) if horas else None
    detenido = ultima is None or ahora - ultima > LIMITE_VIGENCIA
    return Vigencia(detenido, ultima, por_zona, ultima_por_zona)


# ---------------------------------------------------------------------------
# Noches y rondas (D12, D13)
# ---------------------------------------------------------------------------
HORAS_POR_RONDA = INTERVALO_S / 3600          # cada ronda cuenta 5 min (D13)
HUECO_ENTRE_RONDAS = timedelta(seconds=INTERVALO_S + ATRASO_PARA_AVISO_S)


def a_hora_argentina(valor) -> datetime:
    """
    Fecha de la base (texto ISO, Timestamp o datetime) en hora de Argentina.
    Supabase devuelve las fechas en UTC; las funciones del control (franja
    horaria P10, horario astronómico) leen la hora del reloj, así que hay que
    pasarles la hora local. Una fecha sin zona horaria se toma como UTC, el
    mismo criterio que datos._a_hora_local().
    """
    momento = pd.Timestamp(valor)
    if momento.tzinfo is None:
        momento = momento.tz_localize("UTC")
    return momento.tz_convert(ZONA).to_pydatetime()


def rango_noche(fecha: date) -> tuple[datetime, datetime]:
    """
    La "noche del día D" va del mediodía de D al mediodía de D+1 (hora local).
    Las luces nunca están encendidas al mediodía, así que el corte no parte
    ninguna noche (mismo criterio que franja_horaria() del control).
    """
    inicio = datetime.combine(fecha, time(12, 0), tzinfo=ZONA)
    return inicio, inicio + timedelta(days=1)


def ultima_noche(ahora: datetime, latitud: float, longitud: float) -> date:
    """La noche en curso si ya se puso el sol hoy; si no, la de ayer."""
    _, puesta_hoy = salida_y_puesta(latitud, longitud, ahora)
    if ahora >= puesta_hoy:
        return ahora.date()
    return ahora.date() - timedelta(days=1)


def asignar_rondas(df: pd.DataFrame) -> pd.DataFrame:
    """
    Agrega la columna 'ronda_efectiva'. Si la fila tiene 'ronda' (desde el
    Módulo 5), se usa esa. Las filas anteriores no la tienen: se reconstruye
    recorriéndolas en orden de 'calculado_en'. Dentro de una ronda cada zona
    aparece una sola vez, así que cuando una zona se repite empieza otra ronda
    (si se repite en la fila siguiente, es un duplicado de la misma ronda).
    La ronda reconstruida toma la hora de su primera fila.
    """
    df = df.sort_values("calculado_en").copy()
    # Columna de salida con la misma zona horaria que calculado_en
    efectiva = pd.Series(pd.NaT, index=df.index, dtype=df["calculado_en"].dtype)
    ronda = df["ronda"] if "ronda" in df else pd.Series(pd.NaT, index=df.index)
    con_ronda = ronda.notna()
    if con_ronda.any():
        efectiva[con_ronda] = pd.to_datetime(ronda[con_ronda], utc=True).dt.tz_convert(ZONA)
    df["ronda_efectiva"] = efectiva
    sin_ronda = df[~con_ronda]
    grupo, vistas, grupos, anterior = 0, set(), [], None
    for zona_id in sin_ronda["zona_id"]:
        # Una zona repetida empieza otra ronda, salvo que sea la misma zona que
        # la fila inmediatamente anterior: eso es una fila duplicada (E4).
        if zona_id in vistas and zona_id != anterior:
            grupo += 1
            vistas = set()
        vistas.add(zona_id)
        grupos.append(grupo)
        anterior = zona_id
    if grupos:
        inicio = sin_ronda.groupby(pd.Series(grupos, index=sin_ronda.index))["calculado_en"].transform("min")
        df.loc[sin_ronda.index, "ronda_efectiva"] = inicio
    return df


# Con más motivos que este número, el tooltip de la curva pone uno por línea
# (así no se sale del gráfico en 1366×768). Valor de visualización.
MOTIVOS_EN_UNA_LINEA = 2


def motivos_de_la_ronda(filas: pd.DataFrame, total_zonas: int | None = None) -> str:
    """
    Texto del tooltip de la curva con el motivo de las zonas de UNA ronda, en
    palabras (los mismos nombres de la franja y de la tabla de zonas) y en
    cuántas zonas: "Motivo: clima favorable en 5 zonas, neblina en 2 zonas".
    filas: las filas con luces encendidas de esa ronda. Si una zona aparece dos
    veces (fila duplicada), cuenta la última, igual que la energía.
    total_zonas: zonas del partido; si un solo motivo las cubre a todas, dice
    "en las 7 zonas". Solo visualización: no cambia ningún cálculo.
    """
    if filas.empty or "motivo" not in filas:
        return ""
    ultimas = filas.sort_values("calculado_en").drop_duplicates(subset=["zona_id"], keep="last")
    cuenta = ultimas["motivo"].map(lambda m: nombre_motivo(m).lower()).value_counts()
    orden = sorted(cuenta.items(), key=lambda par: (-par[1], par[0]))
    if len(orden) == 1 and total_zonas and orden[0][1] == total_zonas:
        return f"Motivo: {orden[0][0]} en las {total_zonas} zonas"
    partes = [f"{nombre} en {n} {'zona' if n == 1 else 'zonas'}" for nombre, n in orden]
    if len(partes) > MOTIVOS_EN_UNA_LINEA:
        return "Motivo:<br>" + "<br>".join(f"· {p}" for p in partes)
    return "Motivo: " + ", ".join(partes)


def curva_por_ronda(df: pd.DataFrame, total_zonas: int | None = None) -> pd.DataFrame:
    """
    Suma por ronda la potencia estimada y la nominal de las zonas con luces
    encendidas. Si entre dos rondas pasó más que el intervalo más el atraso
    que el sistema ya considera "pausa" (ATRASO_PARA_AVISO_S), se inserta un
    hueco para que la línea se corte (D12). La columna "motivo" es solo el
    texto del tooltip (motivos_de_la_ronda); los números no dependen de ella.
    """
    encendidas = df[df["luces_encendidas"]]
    if encendidas.empty:
        return pd.DataFrame(columns=["ronda", "estimada_kw", "nominal_kw", "zonas", "motivo"])
    motivos = {ronda: motivos_de_la_ronda(grupo, total_zonas)
               for ronda, grupo in encendidas.groupby("ronda_efectiva")}
    curva = (
        encendidas.groupby("ronda_efectiva")
        .agg(estimada_kw=("potencia_estimada_kw", "sum"),
             nominal_kw=("potencia_nominal_kw", "sum"),
             zonas=("zona_id", "nunique"))
        .reset_index()
        .rename(columns={"ronda_efectiva": "ronda"})
        .sort_values("ronda")
    )
    curva["motivo"] = curva["ronda"].map(motivos)
    filas = []
    anterior = None
    for fila in curva.to_dict("records"):
        if anterior is not None and fila["ronda"] - anterior > HUECO_ENTRE_RONDAS:
            filas.append({"ronda": anterior + (fila["ronda"] - anterior) / 2,
                          "estimada_kw": None, "nominal_kw": None, "zonas": None, "motivo": None})
        filas.append(fila)
        anterior = fila["ronda"]
    return pd.DataFrame(filas)


@dataclass
class Energia:
    nominal_kwh: float        # red tradicional al 100 %
    estimada_kwh: float       # con el gemelo digital
    ahorro_kwh: float
    ahorro_pct: float | None  # None si no hubo luces encendidas
    filas: int                # filas (zona × ronda) con luces encendidas


def una_fila_por_zona_y_ronda(df: pd.DataFrame) -> pd.DataFrame:
    """
    Deja una sola fila por zona y ronda (la última guardada). Si por algún
    motivo una ronda quedó guardada dos veces para la misma zona (por ejemplo,
    dos procesos de control a la vez), la energía no se cuenta doble (E4).
    """
    if df.empty or "zona_id" not in df:
        return df
    if "ronda_efectiva" not in df:
        df = asignar_rondas(df)
    return (df.sort_values("calculado_en")
              .drop_duplicates(subset=["zona_id", "ronda_efectiva"], keep="last"))


def energia(df: pd.DataFrame) -> Energia:
    """
    Energía de un conjunto de filas: cada ronda cuenta 5 minutos (D13), con una
    sola fila por zona y ronda.
    """
    df = una_fila_por_zona_y_ronda(df)
    encendidas = df[df["luces_encendidas"]] if not df.empty else df
    nominal = float(encendidas["potencia_nominal_kw"].sum()) * HORAS_POR_RONDA if not df.empty else 0.0
    estimada = float(encendidas["potencia_estimada_kw"].sum()) * HORAS_POR_RONDA if not df.empty else 0.0
    ahorro = nominal - estimada
    pct = 100 * ahorro / nominal if nominal > 0 else None
    return Energia(nominal, estimada, ahorro, pct, len(encendidas))


def energia_acumulada(resumen: dict, filas_sin_ronda: pd.DataFrame) -> tuple[Energia, object]:
    """
    Acumulado de energía desde el inicio, en dos partes (Módulo 6):
      - resumen: las sumas de la vista resumen_energia_acumulada (filas con
        columna "ronda", una por zona y ronda, ya sumadas por Supabase);
      - filas_sin_ronda: las filas viejas sin columna "ronda", que se cuentan
        con energia() (reconstrucción de rondas, una fila por zona y ronda).
    Devuelve (Energia, fecha de la primera fila con luces) y da lo mismo que
    energia() con todas las filas, porque las rondas de una parte nunca
    coinciden con las de la otra.
    """
    vieja = energia(filas_sin_ronda)
    nominal = resumen["nominal_kw_suma"] * HORAS_POR_RONDA + vieja.nominal_kwh
    estimada = resumen["estimada_kw_suma"] * HORAS_POR_RONDA + vieja.estimada_kwh
    ahorro = nominal - estimada
    pct = 100 * ahorro / nominal if nominal > 0 else None
    return Energia(nominal, estimada, ahorro, pct, resumen["filas"] + vieja.filas), resumen["desde"]


@dataclass
class Cobertura:
    pct: float                 # % registrado / esperado (con tolerancia de una ronda)
    registrado_h: float        # horas registradas POR ZONA (promedio de las zonas con luces)
    esperado_h: float          # horas de noche esperadas POR ZONA, hasta ahora si está en curso
    en_curso: bool             # la noche todavía no terminó (no salió el sol)
    exceso: bool               # más rondas que el tiempo transcurrido (más de una ronda de margen)


def cobertura_noche(df: pd.DataFrame, zonas: list[dict], fecha: date, ahora: datetime) -> Cobertura | None:
    """
    Cobertura de la noche (D13): tiempo cubierto por las filas con luces
    encendidas (5 min cada una, una por zona y ronda) sobre el tiempo con luces
    encendidas según astral, de la puesta a la salida del sol de cada zona (o
    hasta ahora si la noche está en curso).

    Tolerancia (punto 19 de la revisión del 01/10/2026): cada ronda cuenta
    5 minutos "hacia adelante", así que en una noche en curso lo registrado
    puede adelantarse hasta una ronda a lo esperado. Solo hay exceso si lo
    registrado supera lo esperado en más de una ronda por zona; dentro de ese
    margen se informa 100 %. El exceso no se recorta: indica datos duplicados.

    Los tiempos se devuelven POR ZONA (divididos por la cantidad de zonas con
    luces), para mostrarlos como horas de la noche y no como suma de 7 zonas.
    """
    df = una_fila_por_zona_y_ronda(df)
    esperado_h, zonas_con_luces, salidas = 0.0, 0, []
    for zona in zonas:
        _, puesta = salida_y_puesta(zona["latitud"], zona["longitud"],
                                    datetime.combine(fecha, time(12), tzinfo=ZONA))
        salida, _ = salida_y_puesta(zona["latitud"], zona["longitud"],
                                    datetime.combine(fecha + timedelta(days=1), time(12), tzinfo=ZONA))
        salidas.append(salida)
        fin = min(salida, ahora)
        if fin > puesta:
            esperado_h += (fin - puesta).total_seconds() / 3600
            zonas_con_luces += 1
    if esperado_h <= 0:
        return None
    registrado_h = (df["luces_encendidas"].sum() if not df.empty else 0) * HORAS_POR_RONDA
    tolerancia_h = HORAS_POR_RONDA * zonas_con_luces
    exceso = registrado_h - esperado_h > tolerancia_h + 1e-9
    pct = 100 * registrado_h / esperado_h
    if not exceso:
        # Dentro de la tolerancia se informa 100 %, y el tiempo registrado se
        # muestra igual al esperado (no "3 h 10 min de 3 h 07 min").
        pct = min(pct, 100.0)
        registrado_h = min(registrado_h, esperado_h)
    return Cobertura(pct, registrado_h / zonas_con_luces, esperado_h / zonas_con_luces,
                     ahora < max(salidas), exceso)


def duracion(horas: float) -> str:
    """'3 h 05 min' (o '45 min' si es menos de una hora)."""
    minutos = int(round(horas * 60))
    return f"{minutos // 60} h {minutos % 60:02d} min" if minutos >= 60 else f"{minutos} min"


TEXTO_EXCESO = "⚠ hay más rondas que el tiempo transcurrido: revisar datos duplicados"


def texto_registrado(cob: Cobertura | None, con_pct: bool = True) -> str:
    """'Registrado: 3 h 05 min de 3 h 10 min (97 %) (en curso)', con el aviso si hay exceso."""
    if cob is None:
        return "Registrado: —"
    texto = f"Registrado: {duracion(cob.registrado_h)} de {duracion(cob.esperado_h)}"
    if con_pct:
        texto += f" ({num(cob.pct, 0)} %)"
    if cob.en_curso:
        texto += " (en curso)"
    if cob.exceso:
        texto += f" {TEXTO_EXCESO}"
    return texto


def potencia_minima_red_pct(cantidades: dict) -> float | None:
    """
    Potencia mínima posible de la red completa, en % de la nominal: cada grupo
    de vías en su tope (P9, sin pasar P8; el grupo "otros" siempre al 100 %).
    cantidades = {zona_id: {grupo: cantidad}}. Con el inventario actual da
    53,4 %: las vías principales no bajan de 75 % y las locales de 50 %.
    """
    total = minima = 0.0
    for por_grupo in cantidades.values():
        for grupo, n in por_grupo.items():
            tope = (min(P.ATENUACION_MAXIMA_POR_GRUPO_PCT[grupo], P.ATENUACION_MAXIMA_ABSOLUTA_PCT)
                    if grupo in P.ATENUACION_MAXIMA_POR_GRUPO_PCT else P.ATENUACION_GRUPO_OTROS_PCT)
            total += n
            minima += n * (1 - tope / 100)
    return 100 * minima / total if total else None


def noche_a_mostrar(elegida: date | None, auto_anterior: date | None, auto_nuevo: date) -> date:
    """
    Fecha del selector "Noche a analizar" (punto 11 de la revisión del
    01/10/2026): si el usuario no la cambió a mano (sigue igual a la que se puso
    sola la última vez), pasa sola a la noche nueva cuando se pone el sol; si
    eligió otra fecha, se respeta.
    """
    if elegida is None or elegida == auto_anterior:
        return auto_nuevo
    return elegida


def co2_kg(ahorro_kwh: float) -> float | None:
    """Emisiones evitadas (P14). None mientras el factor oficial esté pendiente."""
    if P.FACTOR_EMISION_KG_CO2_POR_KWH is None:
        return None
    return ahorro_kwh * P.FACTOR_EMISION_KG_CO2_POR_KWH


# ---------------------------------------------------------------------------
# Formato de números y horas en castellano (1.234,5)
# ---------------------------------------------------------------------------
def num(valor: float | None, decimales: int = 1) -> str:
    if valor is None or pd.isna(valor):
        return "—"
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def pct_aten(valor: float) -> str:
    """Atenuación con los decimales que haga falta (6,25 %, 12,5 %, 50 %)."""
    texto = f"{valor:.2f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",") + " %"


def hora(momento: datetime | None, con_fecha: bool = False) -> str:
    if momento is None or pd.isna(momento):
        return "—"
    momento = momento.astimezone(ZONA)
    return momento.strftime("%d/%m %H:%M" if con_fecha else "%H:%M")


def rango(valores: list, decimales: int = 0) -> str:
    """'a–b' o un solo valor si el mínimo y el máximo son iguales (punto 5)."""
    if not valores:
        return "—"
    minimo, maximo = min(valores), max(valores)
    if num(minimo, decimales) == num(maximo, decimales):
        return num(minimo, decimales)
    return f"{num(minimo, decimales)}–{num(maximo, decimales)}"


# ---------------------------------------------------------------------------
# Validación cruzada: Módulo 1 (luminarias) vs Módulo 4 (radiancia VIIRS)
# ---------------------------------------------------------------------------
# Grilla nativa de VIIRS (Módulo 4): píxel de 15 segundos de arco.
PIXEL_VIIRS_GRADOS = 0.0041666667
RADIO_TIERRA_KM = 6371.0072   # radio de la esfera de igual área (autálica)


def area_pixel_km2(latitud: float) -> float:
    """
    Superficie de un píxel VIIRS a esa latitud. El Módulo 4 cuenta los píxeles
    cuyo centro cae dentro de cada zona de Voronoi, así que píxeles × área del
    píxel da la superficie de la zona (el partido da 301,7 km² contra 301,9 km²
    del límite de OSM, y Belén 122,8 contra 122,7 km²).
    """
    import math
    medio = PIXEL_VIIRS_GRADOS / 2
    return (RADIO_TIERRA_KM ** 2 * math.radians(PIXEL_VIIRS_GRADOS)
            * abs(math.sin(math.radians(latitud + medio)) - math.sin(math.radians(latitud - medio))))


# Nivel de significación: convención estadística habitual (5 %).
NIVEL_SIGNIFICACION = 0.05
# Con pocas zonas se calcula la prueba de permutación exacta (n! ordenamientos).
MAX_N_PERMUTACION_EXACTA = 8


def _pearson(x: list[float], y: list[float]) -> float:
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sx = sum((a - mx) ** 2 for a in x) ** 0.5
    sy = sum((b - my) ** 2 for b in y) ** 0.5
    return sxy / (sx * sy) if sx and sy else float("nan")


def _rangos(valores: list[float]) -> list[float]:
    """Rangos (1 = menor); los empates reciben el rango promedio."""
    orden = sorted(range(len(valores)), key=lambda i: valores[i])
    rangos = [0.0] * len(valores)
    i = 0
    while i < len(orden):
        j = i
        while j + 1 < len(orden) and valores[orden[j + 1]] == valores[orden[i]]:
            j += 1
        for k in range(i, j + 1):
            rangos[orden[k]] = (i + j) / 2 + 1
        i = j + 1
    return rangos


def correlacion(x: list[float], y: list[float], metodo: str = "pearson") -> tuple[float, float | None]:
    """
    Coeficiente de correlación (Pearson o Spearman) y su valor p de dos colas,
    calculado con una prueba de permutación EXACTA: se prueban todos los
    ordenamientos posibles de y (con 7 zonas, 7! = 5.040) y se cuenta en
    cuántos la correlación es al menos tan fuerte como la observada. No supone
    ninguna distribución. Con más de MAX_N_PERMUTACION_EXACTA zonas no calcula p.
    """
    from itertools import permutations

    if metodo == "spearman":
        x, y = _rangos(x), _rangos(y)
    r = _pearson(x, y)
    n = len(x)
    if n > MAX_N_PERMUTACION_EXACTA or r != r:   # r != r: NaN
        return r, None
    extremos = total = 0
    for orden in permutations(y):
        total += 1
        if abs(_pearson(x, list(orden))) >= abs(r) - 1e-12:
            extremos += 1
    return r, extremos / total


@dataclass
class Validacion:
    tabla: pd.DataFrame
    r_pearson: float | None = None        # principal: densidad vs radiancia media
    p_pearson: float | None = None
    rho_spearman: float | None = None     # misma relación, por rangos
    p_spearman: float | None = None
    r_porcentajes: float | None = None    # secundario: % luminarias vs % radiancia


def validacion_cruzada(cantidad_por_zona: dict, linea_base: pd.DataFrame,
                       nombres: dict, latitud_ref: float) -> Validacion:
    """
    Compara, por zona, la distribución de luminarias del modelo con la luz que
    ve el satélite (línea base anual). Devuelve una Validacion con:
        - tabla: zona, % de luminarias, % de la radiancia suma, área (km²),
          densidad (luminarias/km²) y radiancia media;
        - indicador PRINCIPAL: correlación entre densidad de luminarias y
          radiancia media (Pearson y Spearman, con valor p);
        - indicador SECUNDARIO: correlación entre % de luminarias y % de la
          radiancia suma. Está influido por el tamaño de las zonas (una zona
          grande concentra a la vez muchas luminarias y mucha radiancia).
    """
    anual = linea_base[(linea_base["periodo"] == "anual") & (linea_base["area_tipo"] == "zona")]
    anual = anual[anual["anio"] == anual["anio"].max()]
    total_lum = sum(cantidad_por_zona.values())
    total_rad = anual["radiancia_suma"].sum()
    km2_pixel = area_pixel_km2(latitud_ref)
    filas = []
    for f in anual.to_dict("records"):
        zona_id = int(f["zona_id"])
        n = cantidad_por_zona.get(zona_id, 0)
        area = f["pixeles"] * km2_pixel
        filas.append({
            "zona_id": zona_id, "zona": nombres.get(zona_id, f["area_nombre"]),
            "luminarias": n,
            "pct_luminarias": 100 * n / total_lum if total_lum else None,
            "pct_radiancia": 100 * f["radiancia_suma"] / total_rad if total_rad else None,
            "area_km2": area, "densidad": n / area if area else None,
            "radiancia_media": f["radiancia_media"],
        })
    tabla = pd.DataFrame(filas).sort_values("zona_id").reset_index(drop=True)
    if len(tabla) < 3:
        return Validacion(tabla)
    dens, media = tabla["densidad"].tolist(), tabla["radiancia_media"].tolist()
    r, p = correlacion(dens, media, "pearson")
    rho, p_rho = correlacion(dens, media, "spearman")
    r_pct = _pearson(tabla["pct_luminarias"].tolist(), tabla["pct_radiancia"].tolist())
    return Validacion(tabla, r, p, rho, p_rho, r_pct)


# Nota (12/10/2026): la validación satelital ya no se muestra en el dashboard.
# Las funciones de cálculo de arriba (validacion_cruzada, correlacion,
# area_pixel_km2) quedan sin usarse en pantalla; las que armaban los textos de
# esa pestaña se sacaron.


# ---------------------------------------------------------------------------
# Composición de la red (punto 35): explica el ahorro máximo posible
# ---------------------------------------------------------------------------
def composicion_red(cantidades: dict) -> str:
    """
    "Red modelada: N luminarias en calles locales (pueden bajar hasta X %) y M
    en vías principales (hasta Y %). Por eso el ahorro máximo posible es Z %."
    Todo sale del inventario (cantidades = {zona: {grupo: n}}) y de los topes de
    control/parametros.py (P8, P9); Z = 100 − potencia mínima de la red.
    """
    por_grupo: dict = {}
    for grupos in cantidades.values():
        for g, n in grupos.items():
            por_grupo[g] = por_grupo.get(g, 0) + n

    def tope(g):
        return min(P.ATENUACION_MAXIMA_POR_GRUPO_PCT[g], P.ATENUACION_MAXIMA_ABSOLUTA_PCT)

    texto = (f"Red modelada: {num(por_grupo.get('locales', 0), 0)} luminarias en calles locales "
             f"(pueden bajar hasta {pct_aten(tope('locales'))}) y {num(por_grupo.get('principales', 0), 0)} "
             f"en vías principales (hasta {pct_aten(tope('principales'))})")
    if por_grupo.get(P.GRUPO_OTROS):
        texto += f", más {num(por_grupo[P.GRUPO_OTROS], 0)} en otras vías, que no se atenúan"
    minima = potencia_minima_red_pct(cantidades)
    texto += "." if minima is None else f". Por eso el ahorro máximo posible es {num(100 - minima)} %."
    return texto


# ---------------------------------------------------------------------------
# Nivel objetivo de cada zona (¿ya llegó o todavía sube por P12?)
# ---------------------------------------------------------------------------
PROGRESO_OBJETIVO = "objetivo"   # ya está en el nivel objetivo
PROGRESO_SUBIENDO = "subiendo"   # la transición gradual (P12) todavía sube
PROGRESO_SEGURIDAD = "seguridad" # protocolo de seguridad: 100 % (no es un nivel de atenuación)


def objetivo_zona(fila: dict) -> L.Decision | None:
    """
    Nivel objetivo de una zona: la atenuación máxima que permiten P9, P10 y P11
    con los datos de su última decisión (la misma lectura, las mismas luces y
    el mismo momento). No se reescribe ninguna regla: se usa estabilizar() del
    simulador, que llama a decidir() ronda tras ronda hasta que el resultado
    deja de subir (D6). Devuelve None si no se puede reconstruir con certeza
    (por ejemplo, si el motivo recalculado no coincide con el guardado).
    """
    from dashboard.simulador import estabilizar   # import local: evita dependencia circular

    if fila is None:
        return None
    if fila["motivo"] == L.MOTIVO_ERROR_BASE_DATOS:
        return decision_desde_fila(fila)          # seguridad: el 100 % es inmediato
    ahora = fila.get("ronda")
    if ahora is None or pd.isna(ahora):
        ahora = fila["calculado_en"]
    ahora = a_hora_argentina(ahora)       # la franja (P10) depende de la hora local
    lectura = fila.get("lectura")
    if lectura is not None and lectura.get("consultado_en") is not None:
        lectura = dict(lectura, consultado_en=a_hora_argentina(lectura["consultado_en"]))
    objetivo, _ = estabilizar(lectura, bool(fila["luces_encendidas"]), ahora)
    if objetivo.motivo != fila["motivo"]:
        return None
    return objetivo


def progreso(actual: L.Decision, objetivo: L.Decision | None) -> tuple[str, str, str] | None:
    """
    Compara la atenuación actual con la objetivo. Devuelve (tipo, texto corto,
    texto completo para el tooltip), o None si no se sabe:
        (PROGRESO_OBJETIVO, "✓ nivel objetivo", …)
        (PROGRESO_SUBIENDO, "↑ 10/10 → 12,5/25 %", …)       los dos grupos suben
        (PROGRESO_SUBIENDO, "↑ locales 10 → 12,5 %", …)     sube un solo grupo
    Los textos cortos entran en la tabla compacta sin cortarse (punto 15).
    """
    if objetivo is None:
        return None
    faltan = [g for g in ("principales", "locales")
              if round(actual.atenuacion[g], 2) != round(objetivo.atenuacion[g], 2)]
    if not faltan:
        return PROGRESO_OBJETIVO, "✓ nivel objetivo", "Ya está en su nivel objetivo"

    def sin_pct(v):
        return pct_aten(v)[:-2]

    if len(faltan) == 2:
        corto = (f"↑ {sin_pct(actual.atenuacion['principales'])}/{sin_pct(actual.atenuacion['locales'])} → "
                 f"{sin_pct(objetivo.atenuacion['principales'])}/{pct_aten(objetivo.atenuacion['locales'])}")
        completo = (f"Subiendo hacia su nivel objetivo: vías principales {pct_aten(actual.atenuacion['principales'])}"
                    f" → {pct_aten(objetivo.atenuacion['principales'])}, calles locales "
                    f"{pct_aten(actual.atenuacion['locales'])} → {pct_aten(objetivo.atenuacion['locales'])}")
    else:
        g = faltan[0]
        nombre = "princ." if g == "principales" else "locales"
        corto = f"↑ {nombre} {sin_pct(actual.atenuacion[g])} → {pct_aten(objetivo.atenuacion[g])}"
        completo = (f"Subiendo hacia su nivel objetivo: "
                    f"{'vías principales' if g == 'principales' else 'calles locales'} "
                    f"{pct_aten(actual.atenuacion[g])} → {pct_aten(objetivo.atenuacion[g])}")
    paso = num(P.MAX_AUMENTO_ATENUACION_POR_RONDA_PCT, 0)
    return PROGRESO_SUBIENDO, corto, completo + f" ({paso} puntos cada {int(HORAS_POR_RONDA * 60)} min)"


# ---------------------------------------------------------------------------
# Texto de la franja de estado en palabras (punto 24 de la revisión)
# ---------------------------------------------------------------------------
def _fraccion(factor: float) -> str:
    """'el máximo', 'la mitad del máximo', 'un cuarto del máximo' u 'el X % del máximo'."""
    nombres = {1.0: "el máximo", 0.5: "la mitad del máximo", 0.25: "un cuarto del máximo"}
    return nombres.get(round(factor, 4), f"el {num(100 * factor, 0)} % del máximo")


def _hora_corte() -> str:
    return P.HORA_CORTE_FRANJA.strftime("%H:%M")


def _texto_franja_horaria(factor_clima: float, primera_franja: bool, hasta: bool) -> str:
    """Cuánto se permite atenuar, en palabras, según el escalón climático y la franja horaria."""
    if primera_franja:
        f = factor_clima * P.FACTOR_PRIMERA_FRANJA
        return f"{'hasta ' if hasta else ''}{_fraccion(f)} antes de las {_hora_corte()}"
    if factor_clima >= 1:
        return "atenuación máxima permitida por tipo de calle"
    return f"{_fraccion(factor_clima)} por tipo de calle"


def texto_nivel(en_objetivo: int, subiendo: int, total: int) -> str:
    """Cola de la franja: cuántas zonas ya llegaron a su nivel objetivo."""
    ritmo = f"({num(P.MAX_AUMENTO_ATENUACION_POR_RONDA_PCT, 0)} puntos cada {int(HORAS_POR_RONDA * 60)} min)"
    if not subiendo:
        return "todas las zonas en su nivel objetivo"
    if not en_objetivo:
        return f"{subiendo} de {total} zonas subiendo hacia su nivel objetivo {ritmo}"
    return f"{en_objetivo} de {total} en nivel objetivo, {subiendo} subiendo {ritmo}"


def texto_atenuacion(motivos: dict, primera_franja: bool, en_objetivo: int, subiendo: int,
                     total: int) -> str:
    """
    Descripción de la franja cuando hay zonas atenuando, sin códigos ni
    referencias a parámetros (punto 24). motivos = {motivo: cantidad de zonas}.
    Las fracciones salen de los factores de control/parametros.py (P10, P11) y
    la hora del corte de HORA_CORTE_FRANJA.
    """
    vis_min = num(P.VISIBILIDAD_MINIMA_SEGURIDAD_M, 0)
    vis_max = num(P.VISIBILIDAD_NEBLINA_MAX_M, 0)
    nivel = texto_nivel(en_objetivo, subiendo, total)
    if set(motivos) == {L.MOTIVO_OPTIMO}:
        cabeza = "Condiciones favorables · " + _texto_franja_horaria(1.0, primera_franja, hasta=True)
    elif set(motivos) == {L.MOTIVO_INTERMEDIO}:
        cabeza = (f"{C.NOMBRE_MOTIVO[L.MOTIVO_INTERMEDIO]} · "
                  + _texto_franja_horaria(P.FACTOR_ESCALON_INTERMEDIO, primera_franja, hasta=False))
    elif set(motivos) == {L.MOTIVO_NEBLINA}:
        cabeza = (f"Neblina (visibilidad {vis_min}–{vis_max} m) · "
                  + _texto_franja_horaria(P.FACTOR_ESCALON_NEBLINA, primera_franja, hasta=False))
    else:
        nombres = {L.MOTIVO_OPTIMO: "con clima favorable",
                   L.MOTIVO_INTERMEDIO: "con cielo totalmente cubierto",
                   L.MOTIVO_NEBLINA: "con neblina"}
        partes = [f"{n} {nombres.get(m, m)}" for m, n in sorted(motivos.items(), key=lambda x: -x[1])]
        cabeza = (f"Atenuando {sum(motivos.values())} de {total} zonas: " + ", ".join(partes)
                  + " · " + _texto_franja_horaria(1.0, primera_franja, hasta=True))
    return f"{cabeza} · {nivel}"


def referencias_atenuacion() -> str:
    """Referencias a los parámetros, para el tooltip de la franja (no van en pantalla)."""
    return (f"Reglas: P8 y P9 (tope por tipo de vía), P10 (corte {_hora_corte()}: antes, "
            f"{_fraccion(P.FACTOR_PRIMERA_FRANJA)}), P11 (escalón climático), "
            f"P12 (+{num(P.MAX_AUMENTO_ATENUACION_POR_RONDA_PCT, 0)} puntos por ronda)")


# ---------------------------------------------------------------------------
# Indicadores del Capítulo 2: Respuesta crítica y Cumplimiento vial (C2)
# ---------------------------------------------------------------------------
@dataclass
class RespuestaCritica:
    criticas: int          # lecturas críticas o fallidas con luces encendidas
    con_decision: int      # de ellas, las que usó alguna decisión
    en_seguridad: int      # de ellas, las que terminaron en seguridad en esa ronda
    sin_decision: int      # nunca las usó una decisión (por ejemplo, control detenido)

    @property
    def pct(self) -> float | None:
        return 100 * self.en_seguridad / self.con_decision if self.con_decision else None


def respuesta_critica(lecturas: pd.DataFrame, decisiones: pd.DataFrame, zonas: list[dict]) -> RespuestaCritica:
    """
    "Respuesta crítica" (Cap. 2): de las lecturas críticas o fallidas tomadas
    con las luces encendidas, qué porcentaje terminó en protocolo de seguridad
    en la ronda que las usó.

    - Lectura crítica o fallida: la que haría actuar el protocolo de seguridad
      por su propio contenido (falla, dato faltante, código crítico o
      visibilidad < 1 km). Se determina con la MISMA función del control
      (control.logica._chequeo_seguridad), evaluada en el momento de la
      consulta, así que no se duplica ninguna regla ni cuenta como vencida.
    - Luces encendidas: horario astronómico de la zona (control.horario).
    - La ronda que la usó: la primera decisión con ese lectura_id.
    """
    from control.horario import luces_encendidas

    coords = {z["id"]: (z["latitud"], z["longitud"]) for z in zonas}
    primera = (decisiones.dropna(subset=["lectura_id"]).sort_values("calculado_en")
               .drop_duplicates(subset=["lectura_id"], keep="first").set_index("lectura_id"))
    criticas = con_decision = en_seguridad = sin_decision = 0
    for lec in lecturas.to_dict("records"):
        momento = a_hora_argentina(lec["consultado_en"])
        lat, lon = coords.get(lec["zona_id"], (None, None))
        if lat is None or not luces_encendidas(lat, lon, momento):
            continue
        lectura = {k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in lec.items()}
        if L._chequeo_seguridad(lectura, momento) is None:
            continue
        criticas += 1
        if lec["id"] in primera.index:
            con_decision += 1
            if primera.loc[lec["id"], "modo"] == "seguridad":
                en_seguridad += 1
        else:
            sin_decision += 1
    return RespuestaCritica(criticas, con_decision, en_seguridad, sin_decision)


@dataclass
class CumplimientoVial:
    max_principales: float | None
    max_locales: float | None
    tope_principales: float        # min(P9 principales, P8)
    tope_locales: float            # min(P9 locales, P8)
    excesos: int                   # filas que superaron algún tope
    filas: int

    @property
    def cumple(self) -> bool:
        return self.excesos == 0


def topes_viales() -> tuple[float, float]:
    """Topes de atenuación (principales, locales): el de P9 por grupo, nunca más que P8."""
    return (min(P.ATENUACION_MAXIMA_POR_GRUPO_PCT["principales"], P.ATENUACION_MAXIMA_ABSOLUTA_PCT),
            min(P.ATENUACION_MAXIMA_POR_GRUPO_PCT["locales"], P.ATENUACION_MAXIMA_ABSOLUTA_PCT))


def cumplimiento_desde_resumen(resumen: dict) -> CumplimientoVial:
    """
    "Cumplimiento vial" con los números que ya calculó Supabase
    (datos.resumen_cumplimiento): da lo mismo que cumplimiento_vial() con
    todas las filas (Módulo 6).
    """
    tope_p, tope_l = topes_viales()
    if resumen["filas"] == 0:
        return CumplimientoVial(None, None, tope_p, tope_l, 0, 0)
    return CumplimientoVial(resumen["max_principales"], resumen["max_locales"], tope_p, tope_l,
                            resumen["excesos"], resumen["filas"])


def cumplimiento_vial(decisiones: pd.DataFrame) -> CumplimientoVial:
    """
    "Cumplimiento vial" (Cap. 2): la máxima atenuación registrada en
    decisiones_control frente a los topes de P8 (absoluto) y P9 (por tipo de
    vía). Cuenta las filas que superaron algún tope.
    """
    tope_p, tope_l = topes_viales()
    if decisiones.empty:
        return CumplimientoVial(None, None, tope_p, tope_l, 0, 0)
    p = pd.to_numeric(decisiones["atenuacion_principales_pct"])
    l_ = pd.to_numeric(decisiones["atenuacion_locales_pct"])
    excesos = int(((p > tope_p + 1e-9) | (l_ > tope_l + 1e-9)).sum())
    return CumplimientoVial(float(p.max()), float(l_.max()), tope_p, tope_l, excesos, len(decisiones))
