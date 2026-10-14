"""
Script del sistema completo: clima (Módulo 2) + control (Módulo 3).

Uso:
    python ejecutar_sistema.py --una-vez   -> una ronda de clima y una de control
    python ejecutar_sistema.py             -> modo continuo: cada 5 minutos consulta
                                              el clima de las 7 zonas y aplica la
                                              atenuación (Ctrl+C para detener)
    python ejecutar_sistema.py --max-horas 5.75
                                           -> modo continuo que termina solo al final
                                              de la primera ronda en que la siguiente
                                              ya pasaría ese límite (Módulo 6: así lo
                                              corre GitHub Actions, que corta cada
                                              trabajo a las 6 horas)

El ciclo usa la misma regla que ejecutar_clima.py: cada ronda se programa desde
el inicio real de la anterior, así nunca pasan menos de 5 minutos entre dos
rondas, y después de una pausa (compu suspendida) se hace una sola ronda.

Espera inicial (Módulo 6): al arrancar en modo continuo, se lee la última ronda
guardada en decisiones_control. Si empezó hace menos de 5 minutos (por ejemplo,
porque otra ejecución acaba de terminar), se espera hasta completar los 5
minutos. Así la regla "nunca menos de 5 minutos entre dos rondas" se cumple
también entre dos ejecuciones distintas, como en el relevo de la nube.
"""

import argparse
import time
import traceback
from datetime import datetime, timezone

from clima.openweather import obtener_api_key
from ejecutar_clima import ATRASO_PARA_AVISO_S, INTERVALO_S, TRAMO_ESPERA_S, ejecutar_ronda
from ejecutar_control import ejecutar_ronda_control, preparar
from ingesta.cargar_supabase import crear_cliente


def ultima_ronda_guardada(cliente) -> datetime | None:
    """
    Inicio de la última ronda guardada en decisiones_control (columna ronda),
    o None si no hay ninguna o si la consulta falla. Solo lee la base.
    """
    try:
        filas = (
            cliente.table("decisiones_control")
            .select("ronda")
            .not_.is_("ronda", "null")
            .order("ronda", desc=True)
            .limit(1)
            .execute()
            .data
        )
        if filas:
            return datetime.fromisoformat(filas[0]["ronda"])
    except Exception as error:
        # Sin el dato no se espera: la ronda arranca enseguida, como antes.
        print(f"  AVISO: no se pudo leer la última ronda guardada ({type(error).__name__}).")
    return None


def espera_inicial_s(ultima_ronda: datetime | None, ahora: datetime) -> float:
    """
    Segundos que hay que esperar para que la primera ronda empiece al menos
    5 minutos (INTERVALO_S) después de la última ronda guardada. Devuelve 0 si
    no hay ronda guardada, si ya pasaron los 5 minutos o si la fecha guardada
    no tiene zona horaria (no se adivina).
    """
    if ultima_ronda is None or ultima_ronda.tzinfo is None:
        return 0.0
    falta = INTERVALO_S - (ahora - ultima_ronda).total_seconds()
    # Si falta más de un intervalo, la ronda guardada está "en el futuro"
    # (reloj desfasado): no se espera, para no frenar el sistema.
    return falta if 0 < falta <= INTERVALO_S else 0.0


def debe_terminar(inicio_proceso: float, inicio_ronda: float, max_horas: float | None) -> bool:
    """
    True si la próxima ronda (inicio_ronda + 5 min) ya pasaría el límite de
    horas desde que arrancó el proceso. Se evalúa al terminar cada ronda, así
    el proceso nunca se corta en medio de una ronda.
    """
    if max_horas is None:
        return False
    return (inicio_ronda + INTERVALO_S) - inicio_proceso > max_horas * 3600


def ronda_completa(cliente, zonas, cantidades, api_key) -> None:
    """Primero el clima (guarda lecturas) y después el control (las usa)."""
    ejecutar_ronda(cliente, zonas, api_key)
    ejecutar_ronda_control(cliente, zonas, cantidades, aplicar=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Clima + control cada 5 minutos")
    parser.add_argument("--una-vez", action="store_true", help="Una sola ronda y terminar.")
    parser.add_argument("--max-horas", type=float, default=None,
                        help="Modo continuo que termina solo, al final de una ronda, "
                             "antes de pasar esta cantidad de horas.")
    args = parser.parse_args()

    api_key = obtener_api_key()
    cliente = crear_cliente()
    zonas, cantidades = preparar(cliente)

    if args.una_vez:
        ronda_completa(cliente, zonas, cantidades, api_key)
        return

    print(f"Modo continuo: una ronda cada {INTERVALO_S // 60} minutos. Ctrl+C para detener.")
    if args.max_horas is not None:
        print(f"Termina solo antes de {args.max_horas:g} horas (relevo en la nube).")
    inicio_proceso = time.time()

    # Espera inicial: nunca menos de 5 minutos desde la última ronda guardada,
    # aunque la haya hecho otra ejecución (relevo de GitHub Actions).
    ultima = ultima_ronda_guardada(cliente)
    espera = espera_inicial_s(ultima, datetime.now(timezone.utc))
    if espera > 0:
        print(f"La última ronda guardada empezó a las {ultima.astimezone():%H:%M:%S}: "
              f"se esperan {espera:.0f} s para respetar los 5 minutos entre rondas.")
        while (falta := inicio_proceso + espera - time.time()) > 0:
            time.sleep(min(falta, TRAMO_ESPERA_S))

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

            # Un error inesperado en una ronda (red, base de datos, formato) se
            # registra en pantalla y el ciclo sigue: el proceso no termina. Si
            # el control no llegó a decidir, la próxima ronda lo hace, y
            # mientras tanto el dashboard muestra la antigüedad de los datos.
            try:
                ronda_completa(cliente, zonas, cantidades, api_key)
            except Exception as error:
                print(f"\nERROR en la ronda de las {datetime.fromtimestamp(ahora):%H:%M:%S} "
                      f"({type(error).__name__}). El sistema sigue con la próxima ronda.")
                traceback.print_exc(limit=3)

            if debe_terminar(inicio_proceso, inicio_anterior, args.max_horas):
                print(f"\nSe alcanzó el límite de {args.max_horas:g} horas: el proceso "
                      "termina después de esta ronda (la próxima la hace el relevo).")
                return

            proxima = inicio_anterior + INTERVALO_S
            print(f"  Próxima ronda a las {datetime.fromtimestamp(proxima):%H:%M:%S}.")
            while (falta := proxima - time.time()) > 0:
                time.sleep(min(falta, TRAMO_ESPERA_S))
    except KeyboardInterrupt:
        print("\nSistema detenido por el usuario.")


if __name__ == "__main__":
    main()
