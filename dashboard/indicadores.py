"""
Indicadores que usan todo el historial: acumulado de energía (tarjeta de CO₂,
"Total desde dd/mm"), Respuesta crítica y Cumplimiento vial (Cap. 2).

Qué hace este archivo (Módulo 6, 14/10/2026):
    Junta las lecturas livianas de dashboard/datos.py con las mismas funciones
    de cálculo de dashboard/estado.py. Antes, cada 10 minutos se releían
    completas decisiones_control y lecturas_clima; ahora se pide solo lo
    necesario y los números dan lo mismo (pruebas/test_indicadores_livianos.py
    y verificar_indicadores.py lo comprueban).

    Si la forma nueva falla (por ejemplo, porque todavía no se creó la vista
    resumen_energia_acumulada), se usa la forma vieja y queda anotado en el
    registro de la app, sin mostrar nada en pantalla.
"""

from dashboard import datos as D
from dashboard import estado as E


def acumulado_total() -> tuple:
    """Energía acumulada desde el inicio y la fecha de la primera fila con luces."""
    resumen = D.energia_acumulada_resumen()      # None si la vista no está (ya anotado)
    if resumen is not None:
        return E.energia_acumulada(*resumen)
    return acumulado_viejo()


def acumulado_viejo() -> tuple:
    """Forma vieja: todas las filas con luces encendidas."""
    filas = D.energia_acumulada_filas()
    return E.energia(filas), (filas["calculado_en"].min() if not filas.empty else None)


def indicadores_cap2() -> tuple:
    """(Respuesta crítica, Cumplimiento vial, fecha de la primera decisión)."""
    try:
        candidatas = D.lecturas_candidatas_criticas()
        decisiones = D.decisiones_de_lecturas(candidatas["id"].tolist())
        resumen = D.resumen_cumplimiento(*E.topes_viales())
        return (E.respuesta_critica(candidatas, decisiones, D.zonas()),
                E.cumplimiento_desde_resumen(resumen), resumen["desde"])
    except Exception as error:
        D.registro.warning("Indicadores del Cap. 2: se usa el método viejo (lee todas las filas): %s: %s",
                           type(error).__name__, error)
    return indicadores_viejos()


def indicadores_viejos() -> tuple:
    """Forma vieja: todas las decisiones y todas las lecturas."""
    decisiones = D.decisiones_indicadores()
    lecturas = D.lecturas_indicadores()
    desde = decisiones["calculado_en"].min() if not decisiones.empty else None
    return (E.respuesta_critica(lecturas, decisiones, D.zonas()),
            E.cumplimiento_vial(decisiones), desde)
