"""
Script principal del Módulo 3 (Lógica de control).

Uso:
    python ejecutar_control.py            -> MODO SIMULACIÓN: calcula y muestra la
                                             decisión de cada zona, sin escribir nada
    python ejecutar_control.py --aplicar  -> calcula, actualiza porcentaje_atenuacion
                                             en las luminarias y guarda la decisión
                                             en decisiones_control (una sola ronda)

Usa la última lectura de clima de cada zona guardada en lecturas_clima
(Módulo 2). Para que haya lecturas recientes, correr antes
ejecutar_clima.py --una-vez (o usar ejecutar_sistema.py, que hace ambas cosas).
"""

import argparse
from datetime import datetime, timedelta

from control import parametros as P
from control.aplicar import (
    aplicar_a_luminarias,
    contar_luminarias,
    guardar_decision,
    ultima_decision,
    ultima_lectura,
)
from control.horario import ahora_local, luces_encendidas
from control.logica import decidir, potencias_kw
from ingesta.cargar_supabase import crear_cliente, obtener_zonas


def _anterior_vigente(fila: dict | None, ahora: datetime) -> dict | None:
    """
    Atenuación de la decisión anterior, solo si es reciente. Si es más vieja
    que ANTIGUEDAD_MAXIMA_DECISION_ANTERIOR_MIN, la transición parte de 0 %.
    """
    if fila is None:
        return None
    calculado_en = datetime.fromisoformat(fila["calculado_en"])
    if ahora - calculado_en > timedelta(minutes=P.ANTIGUEDAD_MAXIMA_DECISION_ANTERIOR_MIN):
        return None
    return {
        "principales": float(fila["atenuacion_principales_pct"]),
        "locales": float(fila["atenuacion_locales_pct"]),
    }


def ejecutar_ronda_control(cliente, zonas: list[dict], cantidades: dict, aplicar: bool) -> None:
    """Decide la atenuación de las 7 zonas y, si aplicar=True, la escribe."""
    ahora = ahora_local()
    modo_texto = "APLICAR" if aplicar else "SIMULACIÓN (no se escribe nada)"
    print(f"\nRonda de control — {ahora:%d/%m/%Y %H:%M:%S} — {modo_texto}")
    print(f"  {'Zona':<22} {'Luces':<6} {'Motivo':<22} {'Princ.':>7} {'Locales':>8} "
          f"{'Potencia estimada / nominal':>30}")

    total_nominal = total_estimada = 0.0
    total_actualizadas = 0
    for zona in zonas:
        zona_id = zona["id"]

        # Si falla la consulta a la base, el protocolo de seguridad lleva la
        # zona al 100 % con el motivo "error_base_datos" (distinto de
        # "sin_lectura", que es cuando la zona no tiene ninguna lectura).
        error_base_datos = False
        try:
            lectura = ultima_lectura(cliente, zona_id)
        except Exception as error:
            print(f"  AVISO {zona['nombre']}: no se pudo leer lecturas_clima ({error})")
            lectura = None
            error_base_datos = True
        try:
            anterior = _anterior_vigente(ultima_decision(cliente, zona_id), ahora)
        except Exception as error:
            print(f"  AVISO {zona['nombre']}: no se pudo leer la decisión anterior ({error})")
            anterior = None

        encendidas = luces_encendidas(zona["latitud"], zona["longitud"], ahora)
        decision = decidir(lectura, encendidas, ahora, anterior, error_base_datos)
        nominal, estimada = potencias_kw(decision, cantidades.get(zona_id, {}))
        total_nominal += nominal
        total_estimada += estimada

        a = decision.atenuacion
        print(f"  {zona['nombre']:<22} {'sí' if encendidas else 'no':<6} {decision.motivo:<22} "
              f"{a['principales']:>6}% {a['locales']:>7}% {estimada:>13.1f} / {nominal:>8.1f} kW")

        if not aplicar:
            continue
        try:
            total_actualizadas += aplicar_a_luminarias(cliente, zona_id, decision)
            guardar_decision(cliente, {
                # Inicio de la ronda: el mismo "ahora" que usó decidir(). Es igual
                # para las 7 zonas y permite agrupar las filas por ronda
                # (curva de consumo del dashboard, Módulo 5).
                "ronda": ahora.isoformat(),
                "zona_id": zona_id,
                "lectura_id": lectura["id"] if lectura else None,
                "luces_encendidas": encendidas,
                "franja": decision.franja,
                "modo": decision.modo,
                "motivo": decision.motivo,
                "atenuacion_principales_pct": a["principales"],
                "atenuacion_locales_pct": a["locales"],
                "potencia_nominal_kw": nominal,
                "potencia_estimada_kw": estimada,
            })
        except Exception as error:
            print(f"  AVISO {zona['nombre']}: no se pudo aplicar o guardar la decisión ({error})")

    if total_nominal > 0:
        ahorro = 100 * (1 - total_estimada / total_nominal)
        print(f"  TOTAL: {total_estimada:.1f} / {total_nominal:.1f} kW — ahorro instantáneo {ahorro:.1f} %")
    else:
        print("  TOTAL: luces apagadas en todas las zonas (potencia 0).")
    if aplicar:
        print(f"  Luminarias actualizadas: {total_actualizadas}. Decisiones guardadas en decisiones_control.")


def preparar(cliente):
    """Lee zonas y cuenta luminarias por zona y grupo (una vez al arrancar)."""
    zonas = obtener_zonas(cliente)
    print("Contando luminarias por zona y tipo de vía...")
    cantidades = contar_luminarias(cliente)
    total = sum(sum(g.values()) for g in cantidades.values())
    print(f"  {total} luminarias en {len(cantidades)} zonas.")
    return zonas, cantidades


def main() -> None:
    parser = argparse.ArgumentParser(description="Lógica de control (Módulo 3)")
    parser.add_argument(
        "--aplicar",
        action="store_true",
        help="Escribir en luminarias y decisiones_control. Sin esta opción solo se simula.",
    )
    args = parser.parse_args()

    cliente = crear_cliente()
    zonas, cantidades = preparar(cliente)
    ejecutar_ronda_control(cliente, zonas, cantidades, aplicar=args.aplicar)


if __name__ == "__main__":
    main()
