"""
Verificación de los indicadores livianos con la base REAL (Módulo 6).

Uso:
    py verificar_indicadores.py

Qué hace: calcula con los datos reales de Supabase los tres indicadores que
usan todo el historial, de las dos formas:
  - forma vieja: lee todas las filas de decisiones_control y lecturas_clima;
  - forma nueva: la vista resumen_energia_acumulada, solo las lecturas que
    podrían ser críticas y los conteos que hace Supabase.
y compara los resultados. Termina con código 1 si algo no coincide o si la
vista todavía no existe (en ese caso el dashboard usaría la forma vieja).

Solo lee la base: no escribe nada.
"""

import logging
import sys
import time

# Fuera de "streamlit run", la caché de Streamlit avisa que no hay servidor: se silencia
logging.getLogger("streamlit.runtime.caching.cache_data_api").addFilter(
    lambda registro: "No runtime found" not in registro.getMessage())

from dashboard import datos as D  # noqa: E402
from dashboard import estado as E  # noqa: E402
from dashboard import indicadores as IND  # noqa: E402

TOLERANCIA_KWH = 1e-6     # diferencias de redondeo de las sumas (invisibles en pantalla)


def medir(funcion):
    inicio = time.perf_counter()
    resultado = funcion()
    return resultado, time.perf_counter() - inicio


def main() -> int:
    problemas = []

    # 1. Acumulado de energía
    print("1. Acumulado de energía (tarjeta de CO₂, \"Total desde\")")
    (viejo, desde_v), t_v = medir(IND.acumulado_viejo)
    resumen = D.energia_acumulada_resumen()
    if resumen is None:
        print("   La vista resumen_energia_acumulada NO está disponible: el dashboard usaría la forma vieja.")
        problemas.append("falta la vista")
    else:
        (nuevo, desde_n), t_n = medir(lambda: E.energia_acumulada(*resumen))
        print(f"   Forma vieja: {viejo.filas} filas · ahorro {viejo.ahorro_kwh:.6f} kWh · "
              f"CO₂ {E.co2_kg(viejo.ahorro_kwh):.3f} kg · desde {desde_v}")
        print(f"   Forma nueva: {nuevo.filas} filas · ahorro {nuevo.ahorro_kwh:.6f} kWh · "
              f"CO₂ {E.co2_kg(nuevo.ahorro_kwh):.3f} kg · desde {desde_n}")
        iguales = (viejo.filas == nuevo.filas and desde_v == desde_n
                   and abs(viejo.nominal_kwh - nuevo.nominal_kwh) < TOLERANCIA_KWH
                   and abs(viejo.estimada_kwh - nuevo.estimada_kwh) < TOLERANCIA_KWH)
        print("   " + ("COINCIDEN" if iguales else "NO COINCIDEN"))
        if not iguales:
            problemas.append("acumulado")

    # 2 y 3. Respuesta crítica y Cumplimiento vial
    print("2. Respuesta crítica y 3. Cumplimiento vial")
    (resp_v, vial_v, desde_v), t_vi = medir(IND.indicadores_viejos)
    (resp_n, vial_n, desde_n), t_ni = medir(IND.indicadores_cap2)
    print(f"   Respuesta crítica, vieja: {resp_v}")
    print(f"   Respuesta crítica, nueva: {resp_n}")
    print(f"   Cumplimiento vial, viejo: {vial_v}")
    print(f"   Cumplimiento vial, nuevo: {vial_n}")
    for nombre, a, b in (("respuesta crítica", resp_v, resp_n), ("cumplimiento vial", vial_v, vial_n),
                         ("fecha desde", desde_v, desde_n)):
        if a != b:
            problemas.append(nombre)
    print("   " + ("COINCIDEN" if not {"respuesta crítica", "cumplimiento vial", "fecha desde"} & set(problemas)
                    else "NO COINCIDEN"))

    print(f"\nTiempo de lectura: forma vieja {t_v + t_vi:.1f} s, forma nueva {t_ni + (t_n if resumen else 0):.1f} s "
          "(la nueva incluye solo los indicadores; la vista ya estaba leída).")
    if problemas:
        print(f"\nRESULTADO: hay diferencias o falta algo: {', '.join(problemas)}.")
        return 1
    print("\nRESULTADO: los tres indicadores dan lo mismo de las dos formas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
