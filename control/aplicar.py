"""
Conexión de la lógica de control con Supabase.

Qué hace este archivo:
    - Cuenta cuántas luminarias hay por zona y por grupo de vías (se hace una
      sola vez al arrancar, porque el inventario no cambia entre rondas).
    - Lee la última lectura de clima y la última decisión de cada zona.
    - Aplica la decisión a las luminarias (columna porcentaje_atenuacion).
    - Guarda la decisión en la tabla decisiones_control.

La lógica en sí (qué porcentaje corresponde) está en control/logica.py.
"""

from collections import defaultdict
from datetime import datetime, timezone

from postgrest.types import CountMethod, ReturnMethod
from supabase import Client

from control import parametros as P
from control.logica import Decision, grupo_de

# Filas por pedido al leer luminarias (límite habitual de la API de Supabase)
FILAS_POR_PAGINA = 1000

# Todos los tipos de vía que pertenecen a algún grupo conocido
TIPOS_CONOCIDOS = sorted(set().union(*P.GRUPOS_TIPO_VIA.values()))


def contar_luminarias(cliente: Client) -> dict:
    """
    Devuelve {zona_id: {grupo: cantidad}} recorriendo la tabla luminarias
    de a páginas (solo lee zona_id y tipo_via).
    """
    cantidades = defaultdict(lambda: defaultdict(int))
    inicio = 0
    while True:
        pagina = (
            cliente.table("luminarias")
            .select("zona_id, tipo_via")
            .order("id")
            .range(inicio, inicio + FILAS_POR_PAGINA - 1)
            .execute()
            .data
        )
        for fila in pagina:
            cantidades[fila["zona_id"]][grupo_de(fila["tipo_via"])] += 1
        if len(pagina) < FILAS_POR_PAGINA:
            break
        inicio += FILAS_POR_PAGINA
    return {zona: dict(grupos) for zona, grupos in cantidades.items()}


def ultima_lectura(cliente: Client, zona_id: int) -> dict | None:
    """Última fila de lecturas_clima de la zona, o None si no hay ninguna."""
    filas = (
        cliente.table("lecturas_clima")
        .select("*")
        .eq("zona_id", zona_id)
        .order("consultado_en", desc=True)
        .limit(1)
        .execute()
        .data
    )
    return filas[0] if filas else None


def ultima_decision(cliente: Client, zona_id: int) -> dict | None:
    """Última fila de decisiones_control de la zona, o None si no hay ninguna."""
    filas = (
        cliente.table("decisiones_control")
        .select("calculado_en, atenuacion_principales_pct, atenuacion_locales_pct")
        .eq("zona_id", zona_id)
        .order("calculado_en", desc=True)
        .limit(1)
        .execute()
        .data
    )
    return filas[0] if filas else None


def aplicar_a_luminarias(cliente: Client, zona_id: int, decision: Decision) -> int:
    """
    Escribe el porcentaje de atenuación en las luminarias de la zona: un
    UPDATE por grupo de vías (principales, locales y otros).
    Devuelve la cantidad de luminarias actualizadas.
    """
    ahora = datetime.now(timezone.utc).isoformat()
    actualizadas = 0
    for grupo, valor in decision.atenuacion.items():
        consulta = cliente.table("luminarias").update(
            {"porcentaje_atenuacion": valor, "actualizado_en": ahora},
            count=CountMethod.exact,
            returning=ReturnMethod.minimal,  # no devolver las filas, solo contarlas
        ).eq("zona_id", zona_id)
        if grupo == P.GRUPO_OTROS:
            consulta = consulta.not_.in_("tipo_via", TIPOS_CONOCIDOS)
        else:
            consulta = consulta.in_("tipo_via", sorted(P.GRUPOS_TIPO_VIA[grupo]))
        actualizadas += consulta.execute().count or 0
    return actualizadas


def guardar_decision(cliente: Client, fila: dict) -> None:
    """Inserta una fila en decisiones_control."""
    cliente.table("decisiones_control").insert(fila, returning=ReturnMethod.minimal).execute()
