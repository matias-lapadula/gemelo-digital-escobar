"""
Script principal del Módulo 1 (Ingesta).

Uso:
    python ejecutar_ingesta.py            -> MODO PRUEBA: solo muestra números, no guarda nada
    python ejecutar_ingesta.py --cargar   -> genera las luminarias y las inserta en Supabase
    python ejecutar_ingesta.py --actualizar -> ignora el caché local y vuelve a descargar de Overpass
                                               (se puede combinar con --cargar)

Por seguridad, el modo por defecto es el de prueba. Además, si la tabla
luminarias ya tiene datos, la carga se cancela para no duplicar.
"""

import argparse
from collections import Counter

from ingesta.cargar_supabase import (
    contar_luminarias,
    crear_cliente,
    insertar_luminarias,
    obtener_zonas,
)
from ingesta.generar_luminarias import a_lat_lon, asignar_zonas, generar_luminarias
from ingesta.overpass import descargar_calles

# Cantidad real aproximada de luminarias del partido (Capítulo 5 de la tesis,
# Municipalidad de Escobar, 2025). Se usa solo como referencia de comparación.
LUMINARIAS_REALES_REFERENCIA = 40_000


def mostrar_resumen(luminarias: list[dict], zonas: list[dict]) -> None:
    """Imprime el total, el desglose por tipo de vía y por zona."""
    total = len(luminarias)
    print("\n" + "=" * 55)
    print(f" TOTAL DE LUMINARIAS GENERADAS: {total:,}".replace(",", "."))
    print(f" Referencia real (Cap. 5): ~{LUMINARIAS_REALES_REFERENCIA:,}".replace(",", "."))
    print(f" Relación generadas / reales: {total / LUMINARIAS_REALES_REFERENCIA:.2f}")
    print("=" * 55)

    print("\nPor tipo de vía (tag highway de OSM):")
    for tipo, cantidad in Counter(l["tipo_via"] for l in luminarias).most_common():
        print(f"  {tipo:<20} {cantidad:>8,}  ({cantidad / total:5.1%})".replace(",", "."))

    nombres = {z["id"]: z["nombre"] for z in zonas}
    print("\nPor zona (localidad más cercana):")
    for zona_id, cantidad in Counter(l["zona_id"] for l in luminarias).most_common():
        print(f"  {nombres[zona_id]:<25} {cantidad:>8,}".replace(",", "."))
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingesta de luminarias (Módulo 1)")
    parser.add_argument(
        "--cargar",
        action="store_true",
        help="Insertar en Supabase. Sin esta opción solo se muestran los números.",
    )
    parser.add_argument(
        "--actualizar",
        action="store_true",
        help="Ignorar el caché local (datos/) y descargar las calles de nuevo desde Overpass.",
    )
    args = parser.parse_args()

    cliente = crear_cliente()
    zonas = obtener_zonas(cliente)

    calles = descargar_calles(actualizar=args.actualizar)
    print("Generando luminarias cada 30 m...")
    luminarias = generar_luminarias(calles)
    asignar_zonas(luminarias, zonas)
    a_lat_lon(luminarias)

    mostrar_resumen(luminarias, zonas)

    if not args.cargar:
        print("MODO PRUEBA: no se insertó nada en Supabase.")
        print("Para cargar de verdad: python ejecutar_ingesta.py --cargar")
        return

    existentes = contar_luminarias(cliente)
    if existentes > 0:
        print(f"La tabla luminarias ya tiene {existentes} filas. Carga cancelada "
              "para no duplicar. Vaciar la tabla antes de volver a cargar.")
        return

    print("Insertando en Supabase...")
    insertar_luminarias(cliente, luminarias)
    print("Carga completa.")


if __name__ == "__main__":
    main()
