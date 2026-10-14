"""
Prueba de reproducibilidad del control: ¿las funciones del control, llamadas
de nuevo con los mismos datos, reproducen exactamente las decisiones guardadas?

Uso:
    python verificar_simulador.py

Termina con código 0 si todas las filas coinciden y con código 1 si hay
alguna diferencia o fila que no se pudo reconstruir (útil para automatizarla).

Qué hace:
    El simulador del dashboard usa las mismas funciones que el control real:
    decidir(), potencias_kw() y luces_encendidas(). Esta prueba lo demuestra con
    datos reales: toma cada decisión guardada en decisiones_control que tenga la
    columna 'ronda' (el "ahora" exacto de esa ronda), reconstruye los datos con
    que se decidió y vuelve a llamar a esas funciones. El resultado tiene que
    coincidir fila por fila con lo guardado:
        - luces encendidas (astral, en el punto central de la zona);
        - modo, motivo y franja horaria;
        - atenuación de vías principales y locales;
        - potencia nominal y estimada de la zona.

    Datos de entrada reconstruidos:
        - la lectura de clima: la fila de lecturas_clima indicada por lectura_id;
        - la decisión anterior: la fila previa de la misma zona, con la misma
          regla de antigüedad que usa ejecutar_control.py (_anterior_vigente);
        - error_base_datos: True si el motivo guardado es "error_base_datos"
          (esa falla no queda en ninguna tabla, así que no se puede reconstruir
          de otro modo; se verifica que el resultado sea el 100 %).

    Hora: Supabase devuelve las fechas en UTC (por ejemplo
    "2026-09-29T00:03:04+00:00"). El control decidió con la hora de Argentina
    (21:03 del 28/09), y la franja horaria (P10) y el horario astronómico se
    calculan con la hora del reloj local. Por eso, antes de recalcular, 'ronda'
    se convierte a America/Argentina/Buenos_Aires (a_hora_argentina). Una fecha
    sin zona horaria no se adivina: la fila se informa como no reconstruida.

    Cambio de regla (P11, 01/10/2026): las filas guardadas antes del cambio se
    decidieron con la regla anterior. Para no perder su verificación sin
    copiar la lógica del control, cada fila se recalcula con la MISMA función
    decidir(), pero con los valores de P11 vigentes en su ronda: si la ronda
    es anterior a P.P11_REGLA_NUEVA_DESDE, se cargan por un momento en el
    módulo de parámetros los valores de P.REGLA_P11_ANTERIOR y después se
    restauran (regla_p11_vigente_en). El resultado informa cuántas filas se
    verificaron con cada regla. Mientras P11_REGLA_NUEVA_DESDE no esté
    cargado, la prueba avisa y no compara.

    Solo lee de Supabase; no escribe nada. Las filas anteriores a la columna
    'ronda' no se comparan, porque no guardan el "ahora" exacto.
"""

import sys
from collections import Counter
from contextlib import contextmanager
from datetime import datetime

from control import parametros as P

from control.aplicar import contar_luminarias
from control.horario import ZONA, luces_encendidas
from control.logica import MOTIVO_ERROR_BASE_DATOS, decidir, potencias_kw
from ejecutar_control import _anterior_vigente
from ingesta.cargar_supabase import crear_cliente, obtener_zonas

FILAS_POR_PAGINA = 1000
TOLERANCIA = 1e-6  # para comparar números con decimales


def leer_todo(cliente, tabla: str, columnas: str) -> list[dict]:
    filas, inicio = [], 0
    while True:
        pagina = (cliente.table(tabla).select(columnas).order("id")
                  .range(inicio, inicio + FILAS_POR_PAGINA - 1).execute().data)
        filas.extend(pagina)
        if len(pagina) < FILAS_POR_PAGINA:
            return filas
        inicio += FILAS_POR_PAGINA


def leer_lecturas(cliente, ids: list[int]) -> dict:
    lecturas = {}
    for inicio in range(0, len(ids), 200):
        for fila in (cliente.table("lecturas_clima").select("*")
                     .in_("id", ids[inicio:inicio + 200]).execute().data):
            lecturas[fila["id"]] = fila
    return lecturas


def a_hora_argentina(valor) -> datetime:
    """
    Convierte una fecha de Supabase (texto ISO con zona horaria, en general
    UTC) a la hora de Argentina, que es la que usó el control al decidir.
    Si la fecha no trae zona horaria, no se puede saber a qué hora local
    corresponde: se lanza un error y la fila queda como no reconstruida.
    """
    momento = valor if isinstance(valor, datetime) else datetime.fromisoformat(valor)
    if momento.tzinfo is None:
        raise ValueError(f"fecha sin zona horaria: {valor}")
    return momento.astimezone(ZONA)


@contextmanager
def regla_p11_vigente_en(ahora: datetime):
    """
    Deja cargados en control/parametros.py los valores de P11 que regían en
    'ahora' mientras dura el bloque 'with', y después restaura los vigentes.
    decidir() lee los parámetros en el momento de la llamada, así que se usa
    la misma función del control sin duplicar ninguna regla.
    Devuelve el nombre de la regla usada: "anterior" o "vigente".
    """
    if ahora >= a_hora_argentina(P.P11_REGLA_NUEVA_DESDE):
        yield "vigente"
        return
    guardados = {nombre: getattr(P, nombre) for nombre in P.REGLA_P11_ANTERIOR}
    try:
        for nombre, valor in P.REGLA_P11_ANTERIOR.items():
            setattr(P, nombre, valor)
        yield "anterior"
    finally:
        for nombre, valor in guardados.items():
            setattr(P, nombre, valor)


def _clave_orden(fila: dict) -> tuple:
    """Clave para ordenar por calculado_en; una fecha ilegible va al final sin cortar la prueba."""
    try:
        return (0, a_hora_argentina(fila["calculado_en"]).timestamp())
    except (TypeError, ValueError, KeyError):
        return (1, 0.0)


def igual(guardado, calculado) -> bool:
    """Compara un valor guardado (puede venir NULL de la base) con el recalculado."""
    if guardado is None or calculado is None:
        return guardado is None and calculado is None
    if isinstance(calculado, (int, float)) and not isinstance(calculado, bool):
        try:
            return abs(float(guardado) - float(calculado)) <= TOLERANCIA
        except (TypeError, ValueError):
            return False
    return guardado == calculado


def main() -> None:
    if P.P11_REGLA_NUEVA_DESDE is None:
        print("AVISO: falta cargar P11_REGLA_NUEVA_DESDE en control/parametros.py (la hora en que "
              "el sistema empezó a usar la regla nueva de P11). Sin ese dato no se sabe con qué "
              "regla se decidió cada fila, así que no se compara nada.")
        sys.exit(1)
    cliente = crear_cliente()
    zonas = {z["id"]: z for z in obtener_zonas(cliente)}
    print("Contando luminarias por zona y tipo de vía...")
    cantidades = contar_luminarias(cliente)

    decisiones = leer_todo(cliente, "decisiones_control", "*")
    # Orden por momento real (no por el texto de la fecha)
    decisiones.sort(key=_clave_orden)
    con_ronda = [f for f in decisiones if f.get("ronda")]
    print(f"Decisiones: {len(decisiones)} en total, {len(con_ronda)} con columna 'ronda' (se comparan).")
    if not con_ronda:
        print("No hay filas con 'ronda' todavía: correr el sistema al menos una ronda después del cambio.")
        return

    lecturas = leer_lecturas(cliente, sorted({f["lectura_id"] for f in con_ronda if f["lectura_id"]}))

    anterior_por_zona: dict = {}
    previa = {}
    for fila in decisiones:            # fila previa de la misma zona
        previa[fila["id"]] = anterior_por_zona.get(fila["zona_id"])
        anterior_por_zona[fila["zona_id"]] = fila

    coincidencias, diferencias, no_reconstruidas = 0, [], []
    por_regla: Counter = Counter()      # filas verificadas con cada regla de P11
    for fila in con_ronda:
        # Una fila con datos incompletos (NULL) no debe cortar la prueba: se
        # informa como "no se pudo reconstruir" y se sigue con las demás.
        try:
            ahora = a_hora_argentina(fila["ronda"])      # UTC → hora de Argentina
            zona = zonas[fila["zona_id"]]
            lectura = lecturas.get(fila["lectura_id"]) if fila.get("lectura_id") else None
            if lectura is not None:
                lectura = dict(lectura, consultado_en=a_hora_argentina(lectura["consultado_en"]))
            error_bd = fila.get("motivo") == MOTIVO_ERROR_BASE_DATOS
            anterior = _anterior_vigente(previa[fila["id"]], ahora)

            encendidas = luces_encendidas(zona["latitud"], zona["longitud"], ahora)
            with regla_p11_vigente_en(ahora) as regla:   # la regla de P11 de esa ronda
                decision = decidir(lectura, encendidas, ahora, anterior, error_bd)
            nominal, estimada = potencias_kw(decision, cantidades.get(fila["zona_id"], {}))
            por_regla[regla] += 1
        except Exception as error:
            no_reconstruidas.append((fila, f"{type(error).__name__}: {error}"))
            continue

        calculado = {
            "luces_encendidas": encendidas,
            "modo": decision.modo,
            "motivo": decision.motivo,
            "franja": decision.franja,
            "atenuacion_principales_pct": decision.atenuacion["principales"],
            "atenuacion_locales_pct": decision.atenuacion["locales"],
            "potencia_nominal_kw": nominal,
            "potencia_estimada_kw": estimada,
        }
        distintos = {k: (fila.get(k), v) for k, v in calculado.items() if not igual(fila.get(k), v)}
        if distintos:
            diferencias.append((fila, distintos))
        else:
            coincidencias += 1

    print(f"\nResultado: {coincidencias} de {len(con_ronda)} filas coinciden exactamente.")
    desde = a_hora_argentina(P.P11_REGLA_NUEVA_DESDE)
    print(f"Regla de P11 usada: {por_regla['anterior']} filas con la anterior (rondas antes del "
          f"{desde:%d/%m/%Y %H:%M:%S}) y {por_regla['vigente']} con la vigente.")
    for fila, motivo in no_reconstruidas[:20]:
        print(f"  NO SE PUDO RECONSTRUIR fila {fila.get('id')} (zona {fila.get('zona_id')}): {motivo}")
    for fila, distintos in diferencias[:20]:
        print(f"  DIFERENCIA fila {fila['id']} (zona {fila['zona_id']}, ronda {fila['ronda']} = "
              f"{a_hora_argentina(fila['ronda']):%d/%m %H:%M:%S} hora de Argentina):")
        for campo, (guardado, recalculado) in distintos.items():
            print(f"      {campo}: guardado={guardado}  recalculado={recalculado}")
    if diferencias:
        # Solo datos verificados: qué campos difieren y en qué horario. No se
        # sugieren causas: hay que revisarlas fila por fila.
        campos = Counter(campo for _, distintos in diferencias for campo in distintos)
        horas = sorted(a_hora_argentina(f["ronda"]) for f, _ in diferencias)
        print("\nCampos con diferencias (cantidad de filas): "
              + ", ".join(f"{c} ({n})" for c, n in campos.most_common()))
        print(f"Rondas con diferencias: de {horas[0]:%d/%m %H:%M} a {horas[-1]:%d/%m %H:%M} (hora de Argentina).")
    if diferencias or no_reconstruidas:
        sys.exit(1)


if __name__ == "__main__":
    main()
