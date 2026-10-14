"""
Lectura de datos desde Supabase para el dashboard (solo lectura).

Qué hace este archivo:
    - Crea la conexión a Supabase. Las credenciales se leen de los "secrets" de
      Streamlit (cuando esté publicado en Streamlit Community Cloud) o, si no
      existen, del archivo .env local. Nunca están escritas en el código.
    - Lee cada tabla que usa el dashboard y guarda el resultado en caché
      (st.cache_data), para no repetir consultas en cada interacción:
        * zonas y el inventario de luminarias: casi nunca cambian (caché larga);
        * decisiones_control: cambia cada 5 minutos (caché corta).
    - Convierte las fechas a la hora de Argentina (Supabase las guarda en UTC y
      el servidor de Streamlit Cloud también corre en UTC).

    El dashboard NUNCA escribe en la base.
"""

import logging
import os
from datetime import datetime

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from supabase import Client, create_client

from control import parametros as P
from control.horario import ZONA
from control.logica import grupo_de

# Registro de la app (en Streamlit Cloud: "Manage app" → registro). Se usa para
# avisar, sin mostrarlo en pantalla, cuando un indicador vuelve al método viejo.
registro = logging.getLogger("gemelo.dashboard")
if not registro.handlers:
    _manejador = logging.StreamHandler()
    _manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    registro.addHandler(_manejador)
    registro.setLevel(logging.INFO)
    registro.propagate = False

# Filas por pedido (límite habitual de la API de Supabase)
FILAS_POR_PAGINA = 1000

# Tiempos de caché (segundos). Son valores técnicos de rendimiento.
CACHE_ESTATICA_S = 24 * 3600      # zonas, inventario, línea base satelital
CACHE_ESTADO_S = 30               # últimas decisiones (se refresca cada 60 s)
CACHE_HISTORIA_S = 120            # decisiones de la noche en curso (además se renueva con cada ronda)
CACHE_CERRADA_S = 6 * 3600        # una noche ya terminada no cambia
CACHE_ACUMULADO_S = 600           # acumulado desde el inicio (crece lento)
# Filas recientes que se piden de una vez para encontrar la última decisión de
# cada zona (7 zonas por ronda: alcanzan de sobra para las últimas rondas).
FILAS_RECIENTES = 70


# ---------------------------------------------------------------------------
# Conexión
# ---------------------------------------------------------------------------
def _credencial(nombre: str) -> str | None:
    """Busca la credencial en st.secrets y, si no está, en el .env."""
    try:
        if nombre in st.secrets:
            return st.secrets[nombre]
    except Exception:
        pass  # no hay archivo de secrets (ejecución local): se usa el .env
    load_dotenv()
    return os.getenv(nombre)


@st.cache_resource
def cliente() -> Client:
    url = _credencial("SUPABASE_URL")
    clave = _credencial("SUPABASE_KEY")
    if not url or not clave:
        raise RuntimeError(
            "Faltan SUPABASE_URL o SUPABASE_KEY (en .env o en los secrets de Streamlit)."
        )
    return create_client(url, clave)


def _paginado(consulta_base) -> list[dict]:
    """Lee todas las filas de una consulta de a páginas de 1.000."""
    filas, inicio = [], 0
    while True:
        pagina = consulta_base().range(inicio, inicio + FILAS_POR_PAGINA - 1).execute().data
        filas.extend(pagina)
        if len(pagina) < FILAS_POR_PAGINA:
            return filas
        inicio += FILAS_POR_PAGINA


def _a_hora_local(serie: pd.Series) -> pd.Series:
    return pd.to_datetime(serie, utc=True, format="ISO8601").dt.tz_convert(ZONA)


# ---------------------------------------------------------------------------
# Tablas estáticas
# ---------------------------------------------------------------------------
@st.cache_data(ttl=CACHE_ESTATICA_S, show_spinner=False)
def zonas() -> list[dict]:
    """Las 7 zonas con su punto central, ordenadas por id."""
    return (
        cliente().table("zonas").select("id, nombre, latitud, longitud")
        .order("id").execute().data
    )


@st.cache_data(ttl=CACHE_ESTATICA_S, show_spinner="Cargando el inventario de luminarias…")
def inventario() -> pd.DataFrame:
    """
    Inventario de luminarias (D1): id, zona, coordenadas y tipo de vía, más el
    grupo de vías (principales / locales / otros) calculado con grupo_de() de
    control/logica.py. No incluye la atenuación: esa sale de las decisiones.
    """
    filas = _paginado(lambda: cliente().table("luminarias")
                      .select("id, zona_id, latitud, longitud, tipo_via").order("id"))
    df = pd.DataFrame(filas)
    df["grupo"] = df["tipo_via"].map(grupo_de)
    return df


def cantidades(inv: pd.DataFrame) -> dict:
    """{zona_id: {grupo: cantidad}}, igual que contar_luminarias() del control."""
    conteo = inv.groupby(["zona_id", "grupo"]).size()
    resultado: dict = {}
    for (zona_id, grupo), n in conteo.items():
        resultado.setdefault(int(zona_id), {})[grupo] = int(n)
    return resultado


@st.cache_data(ttl=CACHE_ESTATICA_S, show_spinner=False)
def linea_base() -> pd.DataFrame:
    """Línea base satelital (Módulo 4): anual y mensual por área."""
    filas = (
        cliente().table("linea_base_satelital")
        .select("area_tipo, zona_id, area_nombre, anio, periodo, mes, "
                "radiancia_media, radiancia_suma, pixeles, cobertura_media")
        .execute().data
    )
    return pd.DataFrame(filas)


# ---------------------------------------------------------------------------
# Decisiones de control
# ---------------------------------------------------------------------------
COLUMNAS_DECISION = (
    "id, ronda, calculado_en, zona_id, lectura_id, luces_encendidas, franja, modo, motivo, "
    "atenuacion_principales_pct, atenuacion_locales_pct, potencia_nominal_kw, potencia_estimada_kw"
)


COLUMNAS_SIN_RONDA = COLUMNAS_DECISION.replace("ronda, ", "")


@st.cache_data(ttl=CACHE_ESTATICA_S, show_spinner=False)
def existe_columna_ronda() -> bool:
    """
    True si decisiones_control ya tiene la columna 'ronda' (SQL del Módulo 5).
    Si todavía no se agregó, el dashboard funciona igual: reconstruye las
    rondas a partir de calculado_en.
    """
    try:
        cliente().table("decisiones_control").select("ronda").limit(1).execute()
        return True
    except Exception:
        return False


def _columnas() -> str:
    return COLUMNAS_DECISION if existe_columna_ronda() else COLUMNAS_SIN_RONDA


def _preparar_decisiones(filas: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(filas)
    if df.empty:
        return pd.DataFrame(columns=[c.strip() for c in COLUMNAS_DECISION.split(",")])
    df["calculado_en"] = _a_hora_local(df["calculado_en"])
    if "ronda" in df:
        df["ronda"] = _a_hora_local(df["ronda"])
    else:
        df["ronda"] = pd.Series(pd.NaT, index=df.index, dtype=f"datetime64[ns, {ZONA.key}]")
    for col in ("atenuacion_principales_pct", "atenuacion_locales_pct",
                "potencia_nominal_kw", "potencia_estimada_kw"):
        df[col] = pd.to_numeric(df[col])
    df["luces_encendidas"] = df["luces_encendidas"].astype(bool)
    return df


@st.cache_data(ttl=CACHE_ESTADO_S, show_spinner=False)
def ultimas_decisiones(ids_zonas: tuple[int, ...]) -> dict:
    """
    Última fila de decisiones_control de cada zona, con los datos de la
    lectura de clima que usó. Devuelve {zona_id: dict o None}.
    Se piden de una vez las filas más recientes (1 consulta); solo si alguna
    zona no aparece entre ellas (zona sin dato hace rato) se la busca aparte.
    """
    columnas = _columnas()
    recientes = (
        cliente().table("decisiones_control").select(columnas)
        .order("calculado_en", desc=True).limit(FILAS_RECIENTES).execute().data
    )
    resultado: dict = {z: None for z in ids_zonas}
    for fila in recientes:                       # de la más nueva a la más vieja
        if fila["zona_id"] in resultado and resultado[fila["zona_id"]] is None:
            resultado[fila["zona_id"]] = fila
    for zona_id in [z for z, f in resultado.items() if f is None]:
        filas = (
            cliente().table("decisiones_control").select(columnas)
            .eq("zona_id", zona_id).order("calculado_en", desc=True).limit(1)
            .execute().data
        )
        resultado[zona_id] = filas[0] if filas else None

    ids_lecturas = []
    for zona_id, fila in resultado.items():
        if fila is not None:
            fila = _preparar_decisiones([fila]).iloc[0].to_dict()
            resultado[zona_id] = fila
            if fila.get("lectura_id") is not None and not pd.isna(fila["lectura_id"]):
                ids_lecturas.append(int(fila["lectura_id"]))

    lecturas = {}
    if ids_lecturas:
        for lectura in (
            cliente().table("lecturas_clima")
            .select("id, consultado_en, exito, visibilidad_m, nubosidad_pct, "
                    "condicion_id, condicion_descripcion")
            .in_("id", ids_lecturas).execute().data
        ):
            lectura["consultado_en"] = pd.Timestamp(lectura["consultado_en"]).tz_convert(ZONA)
            lecturas[lectura["id"]] = lectura
    for fila in resultado.values():
        if fila is not None:
            lid = fila.get("lectura_id")
            fila["lectura"] = lecturas.get(int(lid)) if lid is not None and not pd.isna(lid) else None
    return resultado


def decisiones_entre(desde: datetime, hasta: datetime, ultima_ronda=None) -> pd.DataFrame:
    """
    Filas de decisiones_control con calculado_en en [desde, hasta). Si la
    noche ya terminó, el resultado no cambia y se guarda en caché por horas.
    Si está en curso, la caché usa además 'ultima_ronda' (la hora de la fila
    más reciente) como parte de la clave: una ronda nueva la invalida en el
    acto, así el total de la noche, la curva y el CO₂ se actualizan en el mismo
    refresco que la tarjeta (punto 12 de la revisión del 01/10/2026; antes
    podían atrasarse hasta ~3 min por la caché de 120 s).
    """
    if hasta <= datetime.now(ZONA):
        return _decisiones_noche_cerrada(desde, hasta)
    return _decisiones_noche_en_curso(desde, hasta, str(ultima_ronda))


@st.cache_data(ttl=CACHE_CERRADA_S, show_spinner=False)
def _decisiones_noche_cerrada(desde: datetime, hasta: datetime) -> pd.DataFrame:
    return _leer_decisiones(desde, hasta)


@st.cache_data(ttl=CACHE_HISTORIA_S, show_spinner=False, max_entries=4)
def _decisiones_noche_en_curso(desde: datetime, hasta: datetime, clave_ronda: str) -> pd.DataFrame:
    # clave_ronda no se usa adentro: solo forma parte de la clave de la caché
    # (sin "_" adelante, porque Streamlit no usa esos argumentos en la clave).
    return _leer_decisiones(desde, hasta)


def _leer_decisiones(desde: datetime, hasta: datetime) -> pd.DataFrame:
    columnas = _columnas()
    filas = _paginado(lambda: cliente().table("decisiones_control").select(columnas)
                      .gte("calculado_en", desde.isoformat())
                      .lt("calculado_en", hasta.isoformat())
                      .order("id"))
    return _preparar_decisiones(filas)


def _columnas_acumulado() -> str:
    """Lo mínimo para el acumulado: potencias, zona y ronda (para no contar doble)."""
    base = "id, calculado_en, zona_id, luces_encendidas, potencia_nominal_kw, potencia_estimada_kw"
    return base + (", ronda" if existe_columna_ronda() else "")


@st.cache_data(ttl=CACHE_ACUMULADO_S, show_spinner=False)
def energia_acumulada_filas() -> pd.DataFrame:
    """Todas las filas con luces encendidas (solo potencias) para el acumulado."""
    filas = _paginado(lambda: cliente().table("decisiones_control")
                      .select(_columnas_acumulado())
                      .eq("luces_encendidas", True).order("id"))
    df = pd.DataFrame(filas)
    if df.empty:
        return pd.DataFrame(columns=["zona_id", "ronda", "luces_encendidas", "potencia_nominal_kw",
                                     "potencia_estimada_kw", "calculado_en"])
    df["calculado_en"] = _a_hora_local(df["calculado_en"])
    if "ronda" in df:
        df["ronda"] = _a_hora_local(df["ronda"])
    else:
        df["ronda"] = pd.Series(pd.NaT, index=df.index, dtype=f"datetime64[ns, {ZONA.key}]")
    for col in ("potencia_nominal_kw", "potencia_estimada_kw"):
        df[col] = pd.to_numeric(df[col])
    df["luces_encendidas"] = df["luces_encendidas"].astype(bool)
    return df


# ---------------------------------------------------------------------------
# Datos para los indicadores del Cap. 2 (Respuesta crítica, Cumplimiento vial)
# ---------------------------------------------------------------------------
@st.cache_data(ttl=CACHE_ACUMULADO_S, show_spinner=False)
def decisiones_indicadores() -> pd.DataFrame:
    """Todas las decisiones (solo lo necesario para los indicadores)."""
    filas = _paginado(lambda: cliente().table("decisiones_control")
                      .select("id, calculado_en, zona_id, lectura_id, luces_encendidas, modo, "
                              "atenuacion_principales_pct, atenuacion_locales_pct")
                      .order("id"))
    df = pd.DataFrame(filas)
    if df.empty:
        return pd.DataFrame(columns=["id", "calculado_en", "zona_id", "lectura_id", "luces_encendidas",
                                     "modo", "atenuacion_principales_pct", "atenuacion_locales_pct"])
    df["calculado_en"] = _a_hora_local(df["calculado_en"])
    return df


@st.cache_data(ttl=CACHE_ACUMULADO_S, show_spinner=False)
def lecturas_indicadores() -> pd.DataFrame:
    """Todas las lecturas de clima (solo lo que usa el protocolo de seguridad)."""
    filas = _paginado(lambda: cliente().table("lecturas_clima")
                      .select("id, zona_id, consultado_en, exito, visibilidad_m, nubosidad_pct, condicion_id")
                      .order("id"))
    df = pd.DataFrame(filas)
    if df.empty:
        return pd.DataFrame(columns=["id", "zona_id", "consultado_en", "exito", "visibilidad_m",
                                     "nubosidad_pct", "condicion_id"])
    df["consultado_en"] = _a_hora_local(df["consultado_en"])
    return df


# ---------------------------------------------------------------------------
# Lecturas livianas de los indicadores (Módulo 6, 14/10/2026)
#
# Antes, cada 10 minutos se releían completas decisiones_control y
# lecturas_clima (decenas de miles de filas, cada vez más). Ahora cada
# indicador pide solo lo que necesita. Los cálculos siguen siendo las mismas
# funciones de dashboard/estado.py y del control; las funciones de arriba
# (energia_acumulada_filas, decisiones_indicadores, lecturas_indicadores)
# quedan como método viejo, para la vuelta atrás y para verificar_indicadores.py.
# ---------------------------------------------------------------------------
VISTA_ENERGIA = "resumen_energia_acumulada"     # sql/resumen_energia_acumulada.sql
LECTURAS_POR_PEDIDO_IN = 300                    # ids por pedido en los filtros "in"
TOLERANCIA_TOPE = 1e-9                          # la misma de estado.cumplimiento_vial()


@st.cache_data(ttl=CACHE_ACUMULADO_S, show_spinner=False)
def energia_acumulada_resumen() -> tuple[dict, pd.DataFrame] | None:
    """
    Acumulado de energía en dos partes, o None si no se pudo (el dashboard
    vuelve entonces al método viejo y lo anota en el registro):
      1. la vista resumen_energia_acumulada: una fila con las sumas de todas
         las rondas con columna "ronda" (Supabase hace la suma);
      2. las filas con luces encendidas SIN columna "ronda" (anteriores al
         Módulo 5): son pocas, no crecen, y se calculan en Python con la
         reconstrucción de rondas de siempre.
    """
    try:
        if not existe_columna_ronda():
            raise RuntimeError("decisiones_control todavía no tiene la columna 'ronda'")
        filas = cliente().table(VISTA_ENERGIA).select("*").execute().data
        if len(filas) != 1:
            raise RuntimeError(f"la vista devolvió {len(filas)} filas (se esperaba 1)")
        resumen = filas[0]
        sin_ronda = _paginado(lambda: cliente().table("decisiones_control")
                              .select(_columnas_acumulado())
                              .eq("luces_encendidas", True).is_("ronda", "null").order("id"))
    except Exception as error:
        registro.warning("Acumulado de energía: se usa el método viejo (lee todas las filas) "
                         "porque la vista %s no está disponible: %s: %s",
                         VISTA_ENERGIA, type(error).__name__, error)
        return None
    resumen = {
        "filas": int(resumen["filas"]),
        "nominal_kw_suma": float(resumen["nominal_kw_suma"]),
        "estimada_kw_suma": float(resumen["estimada_kw_suma"]),
        "desde": (_a_hora_local(pd.Series([resumen["desde"]])).iloc[0]
                  if resumen.get("desde") is not None else None),
    }
    return resumen, _filas_acumulado(sin_ronda)


def _filas_acumulado(filas: list[dict]) -> pd.DataFrame:
    """Mismo formato que energia_acumulada_filas() (filas → DataFrame)."""
    df = pd.DataFrame(filas)
    if df.empty:
        return pd.DataFrame(columns=["zona_id", "ronda", "luces_encendidas", "potencia_nominal_kw",
                                     "potencia_estimada_kw", "calculado_en"])
    df["calculado_en"] = _a_hora_local(df["calculado_en"])
    if "ronda" in df and df["ronda"].notna().any():
        df["ronda"] = _a_hora_local(df["ronda"])
    else:
        df["ronda"] = pd.Series(pd.NaT, index=df.index, dtype=f"datetime64[ns, {ZONA.key}]")
    for col in ("potencia_nominal_kw", "potencia_estimada_kw"):
        df[col] = pd.to_numeric(df[col])
    df["luces_encendidas"] = df["luces_encendidas"].astype(bool)
    return df


def filtro_candidatas_criticas() -> str:
    """
    Filtro previo de "Respuesta crítica": las lecturas que PODRÍAN activar el
    protocolo de seguridad. Es un conjunto más amplio que el de
    control.logica._chequeo_seguridad(), que sigue siendo la que decide (la
    prueba test_indicadores_livianos lo garantiza para todos los códigos).
    Una lectura queda afuera solo si es exitosa, está completa, tiene
    visibilidad ≥ P4 y un código que no está en P6: esas nunca son críticas.
    """
    codigos = ",".join(str(c) for c in sorted(P.CODIGOS_CRITICOS))
    return ",".join([
        "exito.is.false", "exito.is.null",
        "visibilidad_m.is.null", "nubosidad_pct.is.null", "condicion_id.is.null",
        f"visibilidad_m.lt.{P.VISIBILIDAD_MINIMA_SEGURIDAD_M}",
        f"condicion_id.in.({codigos})",
    ])


@st.cache_data(ttl=CACHE_ACUMULADO_S, show_spinner=False)
def lecturas_candidatas_criticas() -> pd.DataFrame:
    """Solo las lecturas que podrían ser críticas (mismo formato que lecturas_indicadores)."""
    filas = _paginado(lambda: cliente().table("lecturas_clima")
                      .select("id, zona_id, consultado_en, exito, visibilidad_m, nubosidad_pct, condicion_id")
                      .or_(filtro_candidatas_criticas())
                      .order("id"))
    df = pd.DataFrame(filas)
    if df.empty:
        return pd.DataFrame(columns=["id", "zona_id", "consultado_en", "exito", "visibilidad_m",
                                     "nubosidad_pct", "condicion_id"])
    df["consultado_en"] = _a_hora_local(df["consultado_en"])
    return df


def decisiones_de_lecturas(ids_lecturas: list[int]) -> pd.DataFrame:
    """Las decisiones que usaron esas lecturas (para saber en qué terminó cada una)."""
    filas = []
    ids = sorted({int(i) for i in ids_lecturas})
    for inicio in range(0, len(ids), LECTURAS_POR_PEDIDO_IN):
        tramo = ids[inicio:inicio + LECTURAS_POR_PEDIDO_IN]
        filas += _paginado(lambda: cliente().table("decisiones_control")
                           .select("id, calculado_en, lectura_id, modo")
                           .in_("lectura_id", tramo).order("id"))
    df = pd.DataFrame(filas)
    if df.empty:
        return pd.DataFrame(columns=["id", "calculado_en", "lectura_id", "modo"])
    df["calculado_en"] = _a_hora_local(df["calculado_en"])
    return df


def _contar(consulta) -> int:
    """Cantidad de filas de una consulta, sin traerlas (la cuenta Supabase)."""
    return consulta.limit(1).execute().count or 0


def _maximo(columna: str):
    filas = (cliente().table("decisiones_control").select(columna)
             .not_.is_(columna, "null").order(columna, desc=True).limit(1).execute().data)
    return float(filas[0][columna]) if filas else None


@st.cache_data(ttl=CACHE_ACUMULADO_S, show_spinner=False)
def resumen_cumplimiento(tope_principales: float, tope_locales: float) -> dict:
    """
    Lo que necesita "Cumplimiento vial", calculado por Supabase sin traer filas:
    cantidad de decisiones, atenuación máxima de cada grupo, cuántas filas
    superan algún tope (la misma comparación que estado.cumplimiento_vial(),
    con la misma tolerancia) y la fecha de la primera decisión.
    """
    tabla = lambda: cliente().table("decisiones_control")  # noqa: E731
    filas = _contar(tabla().select("id", count="exact"))
    excesos = _contar(tabla().select("id", count="exact").or_(
        f"atenuacion_principales_pct.gt.{tope_principales + TOLERANCIA_TOPE!r},"
        f"atenuacion_locales_pct.gt.{tope_locales + TOLERANCIA_TOPE!r}"))
    primera = tabla().select("calculado_en").order("calculado_en").limit(1).execute().data
    return {
        "filas": filas,
        "max_principales": _maximo("atenuacion_principales_pct"),
        "max_locales": _maximo("atenuacion_locales_pct"),
        "excesos": excesos,
        "desde": _a_hora_local(pd.Series([primera[0]["calculado_en"]])).iloc[0] if primera else None,
    }
