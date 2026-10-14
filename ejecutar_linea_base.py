"""
Script principal del Módulo 4 (Línea base satelital).

Uso:
    python ejecutar_linea_base.py             -> MODO PRUEBA: calcula todo y lo muestra,
                                                  sin guardar nada en Supabase
    python ejecutar_linea_base.py --guardar   -> calcula y guarda en linea_base_satelital
    Opciones extra:
      --reemplazar         si ya hay filas de 2025 guardadas, las borra y guarda de nuevo
      --actualizar-limite  vuelve a descargar el límite del partido desde Overpass

Es una consulta ÚNICA, no recurrente (decisión del autor): una vez guardado el
resultado, queda en la tabla linea_base_satelital y no se vuelve a consultar
Earth Engine. Desde el 12/10/2026 el dashboard no muestra esta tabla: la línea
base se presenta en la tesis como punto de referencia.
"""

import argparse

from ingesta.cargar_supabase import crear_cliente, obtener_zonas
from satelite import earth_engine as EE
from satelite.areas import a_geojson, area_km2, obtener_limite_partido, zonas_voronoi
from satelite.guardar_supabase import borrar_filas, filas_existentes, insertar_filas

# Validación contra la prueba del Capítulo 4 (Fig. 4.11): valor de UN píxel de
# la mediana 2025, leído con el Inspector cerca del centro de Belén de Escobar.
VALOR_CAPITULO_4 = 76.43
PUNTO_CENTRO_MAPA = (-34.3481, -58.7917)  # (lat, lon) del Map.setCenter del script
NOMBRE_ZONA_BELEN = "Belén de Escobar"

NOMBRE_PARTIDO = "Partido de Escobar"
MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


def _fmt(valor, decimales=2):
    return "sin dato" if valor is None else f"{valor:,.{decimales}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def validar_pixel(zonas: list[dict]) -> None:
    """Muestra la mediana 2025 de un píxel, con y sin filtro, para comparar con 76,43."""
    print(f"\n=== Validación contra el Capítulo 4 (valor de referencia: {_fmt(VALOR_CAPITULO_4)}) ===")
    puntos = [("Centro del Map.setCenter del script", *PUNTO_CENTRO_MAPA)]
    belen = next((z for z in zonas if z["nombre"] == NOMBRE_ZONA_BELEN), None)
    if belen:
        puntos.append((f"Punto de {NOMBRE_ZONA_BELEN} (tabla zonas)", belen["latitud"], belen["longitud"]))
    else:
        print(f"  AVISO: no se encontró la zona '{NOMBRE_ZONA_BELEN}' en la tabla zonas.")

    sin_filtro = EE.imagen_mediana_anual(filtrar=False)
    con_filtro = EE.imagen_mediana_anual(filtrar=True)
    print(f"  {'Punto':<42} {'lat, lon':<24} {'Sin filtro':>11} {'Con filtro':>11}")
    for nombre, lat, lon in puntos:
        v1 = EE.valor_en_punto(sin_filtro, lat, lon)
        v2 = EE.valor_en_punto(con_filtro, lat, lon)
        print(f"  {nombre:<42} {f'{lat}, {lon}':<24} {_fmt(v1):>11} {_fmt(v2):>11}")
    print("  (Sin filtro = igual que el script del Cap. 4. Con filtro = descarta meses con cf_cvg = 0.)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Línea base satelital (Módulo 4)")
    parser.add_argument("--guardar", action="store_true", help="Guardar en Supabase.")
    parser.add_argument("--reemplazar", action="store_true", help="Reemplazar filas existentes de 2025.")
    parser.add_argument("--actualizar-limite", action="store_true", help="Descargar de nuevo el límite de OSM.")
    args = parser.parse_args()

    proyecto = EE.inicializar()
    print(f"Conectado a Earth Engine (proyecto {proyecto}).")
    cantidad = EE.cantidad_de_imagenes()
    print(f"Imágenes mensuales de {EE.ANIO} en {EE.COLECCION}: {cantidad}")
    if cantidad != 12:
        print("  AVISO: se esperaban 12 imágenes (una por mes).")
    grilla = EE.proyeccion_nativa()
    print(f"Grilla original de VIIRS usada en todos los cálculos: {grilla['crs']}, "
          f"transformación {grilla['transform']}")

    cliente = crear_cliente()
    zonas = obtener_zonas(cliente)

    # 1. Validación del píxel contra el Cap. 4
    validar_pixel(zonas)

    # 2. Áreas: partido (OSM) + 7 zonas (Voronoi recortado al partido)
    limite = obtener_limite_partido(actualizar=args.actualizar_limite)
    regiones = zonas_voronoi(zonas, limite)
    areas = [{"area_nombre": NOMBRE_PARTIDO, "area_tipo": "partido", "zona_id": None,
              "geojson": a_geojson(limite), "area_km2": area_km2(limite)}]
    for r in regiones:
        areas.append({"area_nombre": r["nombre"], "area_tipo": "zona", "zona_id": r["zona_id"],
                      "geojson": a_geojson(r["geometria"]), "area_km2": r["area_km2"]})
    suma_zonas_km2 = sum(r["area_km2"] for r in regiones)
    print(f"\n=== Áreas ===")
    for a in areas:
        print(f"  {a['area_nombre']:<25} {_fmt(a['area_km2'], 1):>8} km²")
    print(f"  (Suma de las 7 zonas: {_fmt(suma_zonas_km2, 1)} km²; debe coincidir con el partido.)")

    # 3. Línea base anual: mediana por píxel de 2025, con filtro
    print("\nCalculando la línea base anual (mediana 2025 por píxel)...")
    anual = EE.estadisticas_por_area(EE.imagen_mediana_anual(filtrar=True), areas)

    # 4. Serie mensual
    mensual = {}
    for mes in range(1, 13):
        print(f"  Calculando {MESES[mes - 1]} {EE.ANIO}...")
        mensual[mes] = EE.estadisticas_por_area(EE.imagen_mensual(mes), areas)

    # 5. Resultados en pantalla
    print(f"\n=== Línea base anual {EE.ANIO} (mediana por píxel, nW/cm²/sr) ===")
    print(f"  {'Área':<25} {'Media':>9} {'Suma':>12} {'Píxeles':>8} {'Cobertura':>10}")
    for a in areas:
        e = anual[a["area_nombre"]]
        print(f"  {a['area_nombre']:<25} {_fmt(e['radiancia_media']):>9} {_fmt(e['radiancia_suma'], 1):>12} "
              f"{str(e['pixeles']):>8} {_fmt(e['cobertura_media'], 1):>10}")
    suma_zonas = sum((anual[r["nombre"]]["radiancia_suma"] or 0) for r in regiones)
    print(f"  (Suma de las 7 zonas: {_fmt(suma_zonas, 1)}; debe coincidir con la del partido.)")

    # Control de grilla: la mediana anual y los meses deben usar los mismos píxeles
    print("\n=== Control de grilla: píxeles de la línea base anual vs. los meses ===")
    distintos = 0
    for a in areas:
        n_anual = anual[a["area_nombre"]]["pixeles"]
        n_meses = sorted({mensual[m][a["area_nombre"]]["pixeles"] for m in range(1, 13)})
        ok = n_meses == [n_anual]
        distintos += not ok
        print(f"  {a['area_nombre']:<25} anual {n_anual:>5}   meses {n_meses}   {'OK' if ok else 'DISTINTO'}")
    if distintos:
        print("  (Si hay DISTINTOS, puede ser porque el filtro de cf_cvg = 0 descartó píxeles en algún mes.)")

    print(f"\n=== Serie mensual {EE.ANIO}: radiancia media por área ===")
    print(f"  {'Área':<22}" + "".join(f"{m:>7}" for m in MESES))
    for a in areas:
        valores = [mensual[m][a["area_nombre"]]["radiancia_media"] for m in range(1, 13)]
        print(f"  {a['area_nombre'][:21]:<22}" + "".join(
            f"{'—' if v is None else _fmt(v, 1):>7}" for v in valores))

    # 6. Guardado
    filas = []
    for a in areas:
        base = {"area_tipo": a["area_tipo"], "zona_id": a["zona_id"], "area_nombre": a["area_nombre"],
                "anio": EE.ANIO, "coleccion": EE.COLECCION, "banda": EE.BANDA}
        filas.append({**base, "periodo": "anual", "mes": None, **anual[a["area_nombre"]]})
        for mes in range(1, 13):
            filas.append({**base, "periodo": "mensual", "mes": mes, **mensual[mes][a["area_nombre"]]})

    if not args.guardar:
        print(f"\nMODO PRUEBA: no se guardó nada ({len(filas)} filas listas).")
        print("Para guardar: python ejecutar_linea_base.py --guardar")
        return

    existentes = filas_existentes(cliente, EE.ANIO, EE.COLECCION)
    if existentes and not args.reemplazar:
        print(f"\nYa hay {existentes} filas de {EE.ANIO} en linea_base_satelital. Guardado cancelado.")
        print("Para reemplazarlas: python ejecutar_linea_base.py --guardar --reemplazar")
        return
    if existentes:
        borrar_filas(cliente, EE.ANIO, EE.COLECCION)
        print(f"\nSe borraron las {existentes} filas anteriores de {EE.ANIO}.")
    insertar_filas(cliente, filas)
    print(f"Guardadas {len(filas)} filas en linea_base_satelital.")


if __name__ == "__main__":
    main()
