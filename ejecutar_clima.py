"""
Script principal del Módulo 2 (Clima).

Uso:
    python ejecutar_clima.py --una-vez   -> una sola ronda (7 zonas) y termina
    python ejecutar_clima.py             -> modo continuo: una ronda cada 5 minutos
                                            (se detiene con Ctrl+C)

En cada ronda se consulta OpenWeatherMap para las 7 zonas y se guardan las
lecturas en la tabla lecturas_clima de Supabase. Consumo: 7 consultas cada
5 minutos = 60.480 consultas por mes (Capítulo 5), muy por debajo del límite
del plan gratuito (1.000.000 por mes y 60 por minuto).
Si Supabase no responde, las lecturas de la ronda se guardan en
datos/lecturas_pendientes.jsonl y se suben en la próxima ronda en que Supabase
funcione.
"""

import argparse
import time
import traceback
from datetime import datetime

from clima.guardar_supabase import (
    cantidad_pendientes,
    guardar_en_pendientes,
    guardar_lecturas,
    subir_pendientes,
)
from clima.openweather import consultar_zona, obtener_api_key
from ingesta.cargar_supabase import crear_cliente, obtener_zonas

# Intervalo entre rondas (decisión del proyecto: cada 5 minutos por zona).
INTERVALO_S = 5 * 60

# Mientras espera la próxima ronda, el script duerme de a tramos cortos y
# vuelve a mirar el reloj. Así, si la compu estuvo suspendida, lo detecta en
# menos de este tiempo después de despertar.
TRAMO_ESPERA_S = 30

# Si una ronda arranca con más de este atraso respecto de su horario, se avisa
# en pantalla que hubo una pausa (valor técnico, solo afecta al aviso).
ATRASO_PARA_AVISO_S = 60


def _mostrar_lectura(nombre: str, lectura: dict) -> None:
    """Imprime una línea con el resultado de una zona."""
    if not lectura["exito"]:
        print(f"  {nombre:<22} FALLA: {lectura['error']}")
        return
    visibilidad = lectura["visibilidad_m"]
    texto_visibilidad = f"{visibilidad} m" if visibilidad is not None else "sin dato"
    print(
        f"  {nombre:<22} visibilidad {texto_visibilidad:>9} | "
        f"nubes {lectura['nubosidad_pct']}% | humedad {lectura['humedad_pct']}% | "
        f"{lectura['condicion_descripcion']} (código {lectura['condicion_id']})"
    )


def ejecutar_ronda(cliente, zonas: list[dict], api_key: str) -> list[dict]:
    """Consulta las 7 zonas, muestra el resultado y guarda las lecturas."""
    hora = datetime.now().astimezone().strftime("%d/%m/%Y %H:%M:%S")
    print(f"\nRonda de clima — {hora}")

    lecturas = []
    for zona in zonas:
        lectura = consultar_zona(zona, api_key)
        _mostrar_lectura(zona["nombre"], lectura)
        lecturas.append(lectura)

    fallas = sum(1 for l in lecturas if not l["exito"])
    print(f"  Resultado: {len(lecturas) - fallas} zonas OK, {fallas} con falla.")

    # Si Supabase falla, la ronda no se pierde: las lecturas se guardan en el
    # respaldo local (datos/lecturas_pendientes.jsonl) y se suben en la
    # próxima ronda en que Supabase responda.
    try:
        guardar_lecturas(cliente, lecturas)
        print("  Lecturas guardadas en Supabase (lecturas_clima).")
    except Exception as error:
        print(f"  AVISO: no se pudieron guardar las lecturas en Supabase: {error}")
        try:
            guardar_en_pendientes(lecturas)
            print(f"  Lecturas guardadas en el respaldo local ({cantidad_pendientes()} pendientes); "
                  "se subirán en la próxima ronda en que Supabase responda.")
        except Exception as error_local:
            print(f"  AVISO: tampoco se pudo escribir el respaldo local: {error_local}")
        return lecturas

    # Supabase respondió: se aprovecha para subir las lecturas pendientes
    try:
        subidas = subir_pendientes(cliente)
        if subidas:
            print(f"  Se subieron {subidas} lecturas pendientes de rondas anteriores.")
    except Exception as error:
        print(f"  AVISO: no se pudieron subir las lecturas pendientes ({error}); "
              "se reintenta en la próxima ronda.")

    return lecturas


def main() -> None:
    parser = argparse.ArgumentParser(description="Consulta del clima por zona (Módulo 2)")
    parser.add_argument(
        "--una-vez",
        action="store_true",
        help="Hacer una sola ronda y terminar (para probar).",
    )
    args = parser.parse_args()

    api_key = obtener_api_key()
    cliente = crear_cliente()
    zonas = obtener_zonas(cliente)  # coordenadas leídas de la tabla zonas
    print(f"Zonas cargadas desde Supabase: {len(zonas)}")

    if args.una_vez:
        ejecutar_ronda(cliente, zonas, api_key)
        return

    print(f"Modo continuo: una ronda cada {INTERVALO_S // 60} minutos. Ctrl+C para detener.")

    # Regla: la próxima ronda se programa SIEMPRE desde el inicio real de la
    # ronda anterior. Así entre el inicio de dos rondas nunca pasan menos de
    # 5 minutos, y después de una pausa (compu suspendida, demora) se hace una
    # sola ronda, sin rondas de "recuperación".
    # Se usa la hora del reloj (time.time) porque, según el sistema operativo,
    # el contador interno de Python puede no avanzar durante la suspensión.
    inicio_anterior = None
    try:
        while True:
            ahora = time.time()
            if inicio_anterior is not None:
                atraso = ahora - (inicio_anterior + INTERVALO_S)
                if atraso > ATRASO_PARA_AVISO_S:
                    print(
                        f"\nSe detectó una pausa de {atraso / 60:.0f} minutos "
                        "(compu suspendida o demora). Se reanuda el ciclo con una "
                        "sola ronda y se reprograma cada 5 minutos desde ahora."
                    )
            inicio_anterior = ahora

            # Un error inesperado en una ronda se registra y el ciclo sigue:
            # el proceso no termina por un error de red o de la base.
            try:
                ejecutar_ronda(cliente, zonas, api_key)
            except Exception as error:
                print(f"\nERROR en la ronda ({type(error).__name__}). Se sigue con la próxima ronda.")
                traceback.print_exc(limit=3)

            proxima = inicio_anterior + INTERVALO_S
            hora_proxima = datetime.fromtimestamp(proxima).astimezone().strftime("%H:%M:%S")
            print(f"  Próxima ronda a las {hora_proxima}.")
            # Espera de a tramos cortos, mirando el reloj en cada tramo
            while (falta := proxima - time.time()) > 0:
                time.sleep(min(falta, TRAMO_ESPERA_S))
    except KeyboardInterrupt:
        print("\nConsulta continua detenida por el usuario.")


if __name__ == "__main__":
    main()
