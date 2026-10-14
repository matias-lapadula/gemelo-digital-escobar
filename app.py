"""
Dashboard del Gemelo Digital de Alumbrado Público de Escobar (Módulo 5).

Uso (en la carpeta del proyecto):
    streamlit run app.py        (pensado para pantalla completa: F11)

Qué hace este archivo:
    Arma el tablero con un diseño tipo "sala de control", basado en el
    prototipo de Emergent:
    - Barra superior: marca, secciones, zona del mapa, noche a analizar,
      botón de informe y estado del sistema con la hora.
    - Operación (entra en una sola pantalla): franja de estado, 4 KPIs, mapa
      grande a la izquierda y, a la derecha, la curva de consumo nocturno y un
      resumen por zona (la tabla detallada se abre con "Detalle").
    - Simulador: clima elegido a mano o con escenarios, calculado con la misma
      función decidir() del control. No escribe nada.
    - Línea base y validación satelital: comparación del modelo con VIIRS y
      línea base 2025.

    Rendimiento: la franja y los KPIs se vuelven a consultar cada 60 s; el
    mapa se rearma solo cuando llega una ronda que cambia el estado de alguna
    zona. Solo se ejecuta la sección visible.

    Es la capa de presentación (Cap. 4): no toma decisiones de control. Lee de
    Supabase lo que decidió el control y, en el simulador, llama a las mismas
    funciones del backend (control/logica.py).
"""

from datetime import time

import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Gemelo Digital · Alumbrado Escobar",
    page_icon="💡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

from control import parametros as P  # noqa: E402  (después de set_page_config)
from control.horario import ahora_local, salida_y_puesta  # noqa: E402
from control.logica import FRANJA_PRIMERA  # noqa: E402
from dashboard import config as C  # noqa: E402
from dashboard import datos as D  # noqa: E402
from dashboard import estado as E  # noqa: E402
from dashboard import estilos as S  # noqa: E402
from dashboard import graficos as G  # noqa: E402
from dashboard import mapa as M  # noqa: E402
from dashboard import simulador as SIM  # noqa: E402
from dashboard import ui  # noqa: E402

st.markdown(S.css(), unsafe_allow_html=True)

# Configuración de Plotly: sin barra de herramientas; zoom con la rueda en mapas
CFG_MAPA = {"scrollZoom": True, "displayModeBar": False, "responsive": True}
CFG_GRAF = {"displayModeBar": False, "responsive": True}
ALTO_MAPA_CSS = "calc(100vh - var(--sup) - 3.2rem)"

# Código interno del estado de la franja (en pantalla se muestra C.NOMBRE_ESTADO)
PROTOCOLO = {
    E.ROTULO_NIEBLA: "SEGURIDAD_NIEBLA",
    E.ROTULO_TORMENTA: "SEGURIDAD_TORMENTA",
    E.ROTULO_CLIMA_ADVERSO: "SEGURIDAD_CLIMA",
    E.ROTULO_FALLA_DATOS: "SEGURIDAD_DATOS",
    E.ROTULO_NEBLINA: "ATENUACION_NEBLINA",
    E.ROTULO_APAGADAS: "LUCES_APAGADAS",
}


# ---------------------------------------------------------------------------
# Funciones de apoyo
# ---------------------------------------------------------------------------
def estados_reales(ultimas: dict, vigencia: E.Vigencia) -> dict:
    """{zona_id: estado} a partir de la última decisión de cada zona."""
    estados = {}
    for zona_id, fila in ultimas.items():
        if fila is None:
            estados[zona_id] = None
            continue
        lectura = fila.get("lectura") or {}
        estados[zona_id] = {
            "decision": E.decision_desde_fila(fila),
            "vigente": vigencia.por_zona.get(zona_id, False),
            "rotulo": E.rotulo(fila["motivo"], lectura.get("condicion_id")),
            "ultima": fila["calculado_en"],
            "fila": fila,
        }
        # ¿Ya llegó a su nivel objetivo o todavía sube por la transición gradual (P12)?
        # El "✓ nivel objetivo" (verde) es solo para zonas que atenúan (también con
        # neblina, que desde el cambio de P11 atenúa a la mitad); en seguridad se
        # indica por qué están al 100 %; con luces apagadas, nada.
        if estados[zona_id]["vigente"]:
            decision = estados[zona_id]["decision"]
            if decision.modo == "seguridad":
                progreso = (E.PROGRESO_SEGURIDAD, "100 % por seguridad",
                            "Protocolo de seguridad: luminarias al 100 % de potencia")
            elif decision.modo == "apagadas":
                progreso = None
            else:
                progreso = E.progreso(decision, E.objetivo_zona(fila))
            estados[zona_id]["progreso"] = progreso
    return estados


def resumen_progreso(estados: dict) -> tuple[int, int]:
    """(zonas atenuando que ya están en su nivel objetivo, zonas que todavía suben)."""
    en_obj = subiendo = 0
    for est in estados.values():
        if est and est.get("vigente") and est["rotulo"] in E.ROTULOS_ATENUANDO and est.get("progreso"):
            if est["progreso"][0] == E.PROGRESO_OBJETIVO:
                en_obj += 1
            else:
                subiendo += 1
    return en_obj, subiendo


def clase_zona(est: dict | None) -> str:
    """Clase de estado de una zona (color del punto en la tabla por zona)."""
    if not est or est.get("decision") is None or not est["vigente"]:
        return C.CLASE_SIN_DATO
    d = est["decision"]
    maximo = max(d.atenuacion["principales"], d.atenuacion["locales"])
    return E.clase_luminaria(d.modo, maximo, True)


def franja_estado(vigencia: E.Vigencia, estados: dict, ahora) -> str:
    """
    Franja de una línea: sistema detenido (D11) o estado vigente (D10). Todo en
    palabras: el código interno, los motivos tal como se guardan y las
    referencias a los parámetros quedan en el texto emergente (tooltip).
    """
    if vigencia.detenido:
        if vigencia.ultima is None:
            return ui.franja("rojo", "Sistema de control detenido",
                             "No hay decisiones registradas.", "CONTROL_DETENIDO")
        return ui.franja(
            "rojo", f"Sistema de control detenido desde las {E.hora(vigencia.ultima)} "
                    f"del {vigencia.ultima:%d/%m}",
            f"La última ronda tiene más de {P.ANTIGUEDAD_MAXIMA_LECTURA_MIN} min: los valores de "
            "atenuación no son actuales y nadie aplica el protocolo de seguridad.",
            "CONTROL_DETENIDO", f"Antigüedad máxima: P3 ({P.ANTIGUEDAD_MAXIMA_LECTURA_MIN} min)")

    por_rotulo: dict = {}
    for zona_id, est in estados.items():
        if est and est["vigente"]:
            lec = est["fila"].get("lectura") or {}
            por_rotulo.setdefault(est["rotulo"], []).append(
                (zona_id, est["fila"]["motivo"], lec.get("condicion_id")))
    sin_dato = [z for z, v in vigencia.por_zona.items() if not v]

    def lista(ternas, codigos: bool = False):
        """Zonas con el motivo en palabras (en pantalla) o con el código (en el tooltip)."""
        if codigos:
            return ", ".join(f"{NOMBRES[z]} ({m})" for z, m, _ in ternas)
        return ", ".join(f'{NOMBRES[z]} <span class="motivo">({E.nombre_motivo(m, c).lower()})</span>'
                         for z, m, c in ternas)

    seguridad = [r for r in por_rotulo if r.startswith("Seguridad")]
    neblina = por_rotulo.get(E.ROTULO_NEBLINA, [])
    # Zonas que atenúan: activas (óptimo o intermedio) y con neblina (cambio de P11)
    activas = [t for r in E.ROTULOS_ATENUANDO for t in por_rotulo.get(r, [])]
    en_obj, subiendo = resumen_progreso(estados)

    def detalle(codigos: bool) -> str:
        partes = [f"<b>{rot}</b>: {lista(por_rotulo[rot], codigos)}" for rot in seguridad]
        if neblina:
            partes.append(f"<b>Neblina (atenuación reducida)</b>: {lista(neblina, codigos)}")
        if sin_dato:
            partes.append("<b>Sin dato actual</b>: " + ", ".join(
                f"{NOMBRES[z]} ({E.hora(vigencia.ultima_por_zona[z])})" for z in sin_dato))
        if activas:
            partes.append(f"<b>Atenuando</b>: {len(activas)} de {len(NOMBRES)} zonas · "
                          + E.texto_nivel(en_obj, subiendo, len(NOMBRES)))
        return " · ".join(partes)

    en_pantalla = detalle(False)
    emergente = detalle(True) + " · " + E.referencias_atenuacion()

    n_seg = sum(len(por_rotulo[r]) for r in seguridad)
    if seguridad and n_seg == len(NOMBRES):
        # Todo el partido en seguridad: rojo
        titulo = seguridad[0] if len(seguridad) == 1 else "Protocolo de seguridad"
        codigo = PROTOCOLO.get(seguridad[0], "SEGURIDAD") if len(seguridad) == 1 else "SEGURIDAD_100"
        return ui.franja("rojo", f"{titulo} · 100 % de potencia en todo el partido", en_pantalla, codigo, emergente)
    if seguridad:
        # Solo algunas zonas en seguridad: estado mixto, ámbar
        resumen = [f"{len(activas)} atenuando" + (f" ({len(neblina)} con neblina)" if neblina else "")]
        if sin_dato:
            resumen.append(f"{len(sin_dato)} sin dato")
        titulo = f"Seguridad en {n_seg} de {len(NOMBRES)} zonas · " + " · ".join(resumen)
        return ui.franja("ambar", titulo, en_pantalla, "SEGURIDAD_PARCIAL", emergente)
    if sin_dato:
        return ui.franja("ambar", f"Sin dato actual en {len(sin_dato)} zona(s)", en_pantalla,
                         "VERIFICAR_CONTROL", emergente)
    if set(por_rotulo) == {E.ROTULO_APAGADAS}:
        # De día: cuándo se encienden (la primera zona en hacerlo), con control/horario.py (punto 5)
        puesta = min(salida_y_puesta(z["latitud"], z["longitud"], ahora)[1] for z in ZONAS)
        texto = "Horario diurno: sin atenuación." + (
            f" Encendido previsto hoy a las {puesta:%H:%M}" if puesta > ahora else "")
        return ui.franja("gris", "Luces apagadas", texto, "LUCES_APAGADAS",
                         "Horario de salida y puesta del sol en el punto central de cada zona (P2)")
    motivos: dict = {}
    for _, m, _c in activas:
        motivos[m] = motivos.get(m, 0) + 1
    codigo = {frozenset({"optimo"}): "ATENUACION_OPTIMA",
              frozenset({"intermedio"}): "ATENUACION_INTERMEDIA",
              frozenset({"neblina"}): "ATENUACION_NEBLINA"}.get(frozenset(motivos), "ATENUACION_ACTIVA")
    # Franja horaria vigente: la que guardó el control en las decisiones (P10)
    franjas = [estados[z]["fila"].get("franja") for z, _, _ in activas]
    primera = max(set(franjas), key=franjas.count) == FRANJA_PRIMERA if franjas else False
    descr = E.texto_atenuacion(motivos, primera, en_obj, subiendo, len(NOMBRES))
    return ui.franja("verde", "Atenuación activa", descr, codigo, emergente)


def resumen_red(estados: dict, vigencia: E.Vigencia) -> tuple[str, str, str]:
    """(texto principal, detalle, color) de la tarjeta "Estado de la red"."""
    if vigencia.detenido:
        return "Sistema detenido", f"último dato {E.hora(vigencia.ultima, True)}", "rojo"
    vigentes = [e for e in estados.values() if e and e["vigente"]]
    n_seg = sum(e["decision"].modo == "seguridad" for e in vigentes)
    n_act = sum(e["rotulo"] in E.ROTULOS_ATENUANDO for e in vigentes)   # incluye neblina
    n_neb = sum(e["rotulo"] == E.ROTULO_NEBLINA for e in vigentes)
    n_apa = sum(e["decision"].modo == "apagadas" for e in vigentes)
    if vigentes and n_apa == len(vigentes):
        principal, color = "Luces apagadas", "gris"
    elif n_seg == len(estados):
        principal, color = "Seguridad en todo el partido", "rojo"
    elif n_seg:
        principal, color = f"Seguridad en {n_seg} de {len(estados)} zonas", "ambar"
    elif len(vigentes) < len(estados):
        principal, color = f"Atenuación en {n_act} de {len(estados)} zonas", "ambar"
    else:
        principal, color = "Atenuación activa", ""
    # Solo las categorías con valor mayor que 0 (punto 8)
    n_sin = len(estados) - len(vigentes)
    partes = []
    if n_act:
        partes.append(f"{n_act} atenuando" + (f" ({n_neb} con neblina)" if n_neb else ""))
    if n_seg:
        partes.append(f"{n_seg} en seguridad")
    if n_sin:
        partes.append(f"{n_sin} sin dato")
    total = f"{len(vigentes)} de {len(estados)} zonas con dato actual"
    detalle = (" · ".join(partes) + "<br>" + total) if partes else total
    return principal, detalle, color


# ---------------------------------------------------------------------------
# Datos base (con caché)
# ---------------------------------------------------------------------------
try:
    ZONAS = D.zonas()
    INVENTARIO = D.inventario()
except Exception as error:  # sin conexión o sin credenciales
    st.error("No se pudo conectar con la base de datos. Revisá la conexión a internet y las credenciales.")
    with st.expander("Detalle técnico"):
        st.code(f"{type(error).__name__}: {error}")
    st.stop()

NOMBRES = {z["id"]: z["nombre"] for z in ZONAS}
IDS_ZONAS = tuple(NOMBRES)
CANTIDADES = D.cantidades(INVENTARIO)
# Potencia mínima posible de la red (todas las calles en su tope), para la barra
# de la tarjeta de nivel de potencia (punto 9). Con el inventario actual: 53,4 %.
MINIMO_RED_PCT = E.potencia_minima_red_pct(CANTIDADES)
# Texto que explica el ahorro máximo posible (punto 35), calculado con el inventario y los topes
COMPOSICION_RED = E.composicion_red(CANTIDADES)
AHORA = ahora_local()


@st.cache_data(max_entries=16, show_spinner=False)
def figura_mapa_cache(resumen: tuple, zona_elegida: int | None):
    """
    Mapa en caché con el resumen del estado de las zonas como clave: solo se
    vuelve a armar cuando llega una ronda que cambia algo (o cambia la zona
    elegida). El refresco de 60 s no lo toca.
    """
    return M.figura_mapa(D.inventario(), resumen, D.zonas(), zona_elegida)


@st.cache_data(max_entries=16, show_spinner=False)
def conteo_cache(resumen: tuple, zona_elegida: int | None) -> dict:
    return M.conteo_por_clase(D.inventario(), resumen, zona_elegida)


def mostrar_mapa(resumen: tuple, clave: str, insignia) -> None:
    """Mapa con leyenda, telemetría e insignia superpuestas (como el prototipo)."""
    st.plotly_chart(figura_mapa_cache(resumen, ZONA_ELEGIDA), config=CFG_MAPA,
                    height="stretch", key=clave)
    conteo = conteo_cache(resumen, ZONA_ELEGIDA)
    total = sum(conteo.values())
    encendidas = conteo.get(C.CLASE_ACTIVA, 0) + conteo.get(C.CLASE_SIN_ATENUAR, 0)
    telemetria = [
        ("Luminarias", E.num(total, 0)),
        ("Encendidas", E.num(encendidas + conteo.get(C.CLASE_SEGURIDAD, 0), 0)),
        ("Atenuadas", E.num(conteo.get(C.CLASE_ACTIVA, 0), 0)),
        ("En seguridad", E.num(conteo.get(C.CLASE_SEGURIDAD, 0), 0)),
        ("Sin dato", E.num(conteo.get(C.CLASE_SIN_DATO, 0), 0)),
    ]
    st.markdown(ui.sobre_mapa(conteo, telemetria, insignia, ALTO_MAPA_CSS), unsafe_allow_html=True)


def encuadre_texto() -> str:
    if ZONA_ELEGIDA is None:
        lat = INVENTARIO["latitud"].mean()
        lon = INVENTARIO["longitud"].mean()
    else:
        z = next(z for z in ZONAS if z["id"] == ZONA_ELEGIDA)
        lat, lon = z["latitud"], z["longitud"]
    return f"LAT <b>{lat:.4f}</b> · LNG <b>{lon:.4f}</b>"


# ---------------------------------------------------------------------------
# Barra superior
# ---------------------------------------------------------------------------
# La pestaña "Validación satelital" se sacó el 12/10/2026 (simplificar el
# dashboard para la defensa); la línea base sigue en Supabase y en el Módulo 4.
PAGINAS = ["Operación", "Simulador"]
if st.session_state.get("nav") not in (None, *PAGINAS):   # sesión abierta con la pestaña vieja
    st.session_state["nav"] = PAGINAS[0]


@st.fragment(run_every=C.REFRESCO_S)
def reloj() -> None:
    ahora = ahora_local()
    vigencia = E.evaluar_vigencia(D.ultimas_decisiones(IDS_ZONAS), ahora)
    st.markdown(ui.reloj(ahora, vigencia.detenido), unsafe_allow_html=True)


with st.container(key="barra"):
    # La columna vacía separa las secciones de la marca (punto 3)
    c = st.columns([2.05, 0.45, 1.85, 2.0, 1.45, 1.15, 1.35], vertical_alignment="center", gap="small")
    c[0].markdown(ui.marca(), unsafe_allow_html=True)
    c = c[:1] + c[2:]
    with c[1]:
        PAGINA = st.segmented_control("Sección", PAGINAS, default=PAGINAS[0], key="nav",
                                      label_visibility="collapsed") or PAGINAS[0]
    with c[2]:
        opciones_zona = [C.TODAS_LAS_ZONAS] + [z["nombre"] for z in ZONAS]
        nombre_zona = st.selectbox("Zona del mapa", opciones_zona, index=0, key="zona",
                                   label_visibility="collapsed")
        ZONA_ELEGIDA = None if nombre_zona == C.TODAS_LAS_ZONAS else next(
            z["id"] for z in ZONAS if z["nombre"] == nombre_zona)
    with c[3]:
        # Punto 11: si el usuario no eligió otra fecha, la noche pasa sola a la
        # nueva cuando se pone el sol (astral, centro de la primera zona). La
        # recarga la dispara panel_estado() al detectar el cambio.
        noche_auto = E.ultima_noche(AHORA, ZONAS[0]["latitud"], ZONAS[0]["longitud"])
        st.session_state["noche"] = E.noche_a_mostrar(st.session_state.get("noche"),
                                                      st.session_state.get("_noche_auto"), noche_auto)
        st.session_state["_noche_auto"] = noche_auto
        FECHA_NOCHE = st.date_input("Noche a analizar", max_value=AHORA.date(),
                                    format="DD/MM/YYYY", key="noche", label_visibility="collapsed",
                                    help="Noche a analizar: del mediodía del día elegido al mediodía siguiente. "
                                         "Si no se cambia, pasa sola a la noche nueva al ponerse el sol.")
    with c[4]:
        # Botón de informe: imprime la sección visible con la impresión del
        # navegador (D15). Se usa st.html (sin iframe), que reemplaza al
        # obsoleto st.components.v1.html (E5). st.html BORRA los atributos
        # "onclick" por seguridad (por eso el botón dejó de funcionar); el clic
        # se escucha con un script, una sola vez por página (punto 33).
        st.html('<button class="boton-informe" '
                'title="Imprime la sección visible (para PDF: Guardar como PDF)">⎙ INFORME</button>'
                '<script>(function () {'
                '  if (window.__informeListo) return; window.__informeListo = true;'
                '  document.addEventListener("click", function (e) {'
                '    if (e.target.closest && e.target.closest(".boton-informe")) window.print();'
                '  });'
                '})();</script>',
                unsafe_allow_javascript=True)
    with c[5]:
        reloj()


# ---------------------------------------------------------------------------
# Sección 1: Operación (una sola pantalla)
# ---------------------------------------------------------------------------
@st.fragment(run_every=C.REFRESCO_S)
def panel_estado() -> None:
    """
    Franja de estado y KPIs. Se vuelve a ejecutar solo cada 60 s (D11). Si
    llegó una ronda nueva o cambió qué zonas tienen dato actual, recarga la
    página para que el mapa, la curva y la tabla también se actualicen.
    """
    ahora = ahora_local()
    ultimas = D.ultimas_decisiones(IDS_ZONAS)
    vigencia = E.evaluar_vigencia(ultimas, ahora)
    # También se recarga si se puso el sol y la noche por defecto cambió (punto 11)
    noche_auto = E.ultima_noche(ahora, ZONAS[0]["latitud"], ZONAS[0]["longitud"])
    firma = (str(vigencia.ultima), tuple(sorted(z for z, v in vigencia.por_zona.items() if v)), noche_auto)
    anterior = st.session_state.get("firma_estado")
    st.session_state["firma_estado"] = firma
    if anterior is not None and anterior != firma:
        st.rerun(scope="app")

    estados = estados_reales(ultimas, vigencia)
    st.markdown(franja_estado(vigencia, estados, ahora), unsafe_allow_html=True)

    # Valores instantáneos (D11): con el sistema detenido, "—". Si solo faltan
    # algunas zonas, se calculan con las zonas que tienen dato actual y se aclara.
    vigentes = [e for e in estados.values() if e and e["vigente"]]
    todas = not vigencia.detenido          # hay dato actual para mostrar
    nominal = sum(e["fila"]["potencia_nominal_kw"] for e in vigentes)
    estimada = sum(e["fila"]["potencia_estimada_kw"] for e in vigentes)
    ultimo = f"último dato {E.hora(vigencia.ultima, True)}"
    parcial = len(vigentes) < len(estados)
    ahora_txt = f"AHORA ({len(vigentes)} de {len(estados)} zonas)" if parcial else "AHORA"
    tip_ahora = (f"Última ronda: {E.hora(vigencia.ultima)}"
                 + (f" · calculado con las {len(vigentes)} zonas con dato actual" if parcial else ""))

    # Noche elegida: la caché se renueva con cada ronda nueva (punto 12)
    desde, hasta = E.rango_noche(FECHA_NOCHE)
    noche = D.decisiones_entre(desde, hasta, vigencia.ultima)
    en_noche = E.energia(noche)
    cobertura = E.cobertura_noche(noche, ZONAS, FECHA_NOCHE, ahora)
    filas_acum = D.energia_acumulada_filas()
    acumulado = E.energia(filas_acum)
    # El acumulado es desde la primera decisión registrada con luces encendidas (C8)
    desde_acum = (f"desde {filas_acum['calculado_en'].min():%d/%m}" if not filas_acum.empty
                  else "sin datos")
    tip_noche = ("Ahorro de la noche sobre las rondas registradas: energía tradicional (100 %) menos la del "
                 f"gemelo digital, contando {int(E.HORAS_POR_RONDA * 60)} minutos por ronda. Las horas sin "
                 "rondas no se estiman: se excluyen y se informan como 'Registrado'.")
    txt_noche = ui.con_tooltip(
        f"Noche {FECHA_NOCHE:%d/%m}: {E.num(en_noche.ahorro_pct)} % · {E.num(en_noche.ahorro_kwh, 0)} kWh ahorrados"
        if en_noche.ahorro_pct is not None else f"Noche {FECHA_NOCHE:%d/%m}: sin rondas con luces", tip_noche)
    txt_registrado = E.texto_registrado(cobertura)

    tarjetas = []
    # 1. Ahorro energético (punto 7)
    if todas and nominal > 0:
        tarjetas.append(ui.kpi("Ahorro energético", f"{E.num(100 * (1 - estimada / nominal))}<small>%</small>",
                               f"{txt_noche}<br>{txt_registrado}", "ahorro", chico=ahora_txt,
                               title_valor=f"{tip_ahora}\n\n{COMPOSICION_RED}"))
    else:
        tarjetas.append(ui.kpi("Ahorro energético", "—",
                               (f"{txt_noche}<br>{txt_registrado}" if todas
                                else f"{ultimo}<br>{txt_noche}"), "ahorro",
                               color="" if todas else "gris", chico="luces apagadas" if todas else ""))
    # 2. Estado de la red (punto 8)
    principal, detalle, color = resumen_red(estados, vigencia)
    # "100 % pot." solo si las 7 zonas están en seguridad; detenido = "sin control" (E1)
    if vigencia.detenido:
        etiqueta = ("sin control", "mal")
    else:
        etiqueta = {"rojo": ("100 % pot.", "mal"), "ambar": ("mixto", "ambar"), "": ("activo", "ok")}.get(color)
    tarjetas.append(ui.kpi("Estado de la red", principal, detalle, "red", color=color, texto=True,
                           etiqueta=etiqueta[0] if etiqueta else "", clase_etiqueta=etiqueta[1] if etiqueta else "ok"))
    # 3. Nivel de potencia actual (punto 9): barra del mínimo de la red a 100 %
    if todas and nominal > 0:
        nivel = 100 * estimada / nominal
        lecturas = [e["fila"]["lectura"] for e in vigentes if e["fila"].get("lectura")]
        vis = [lec["visibilidad_m"] for lec in lecturas if lec.get("visibilidad_m") is not None]
        nub = [lec["nubosidad_pct"] for lec in lecturas if lec.get("nubosidad_pct") is not None]
        clima = (f"Clima usado: visibilidad {E.rango(vis)} m · nubes {E.rango(nub)} %" if vis and nub
                 else "Clima usado: sin lecturas")
        tarjetas.append(ui.kpi("Nivel de potencia actual", f"{E.num(nivel)}<small>%</small>",
                               f"{E.num(estimada)} / {E.num(nominal)} kW<br>{clima}", "potencia",
                               chico=ahora_txt, title_valor=tip_ahora,
                               barra=ui.barra_potencia(nivel, MINIMO_RED_PCT)))
    else:
        tarjetas.append(ui.kpi("Nivel de potencia actual", "—", "" if todas else ultimo, "potencia",
                               color="" if todas else "gris", chico="luces apagadas" if todas else ""))
    # 4. Reducción de emisiones de CO2 (P14, punto 10): el número grande es de la
    # noche elegida; debajo, el total desde el primer registro y el factor.
    co2_noche = E.co2_kg(en_noche.ahorro_kwh)
    if co2_noche is None:
        tarjetas.append(ui.kpi("Reducción emisiones CO₂", "Factor pendiente",
                               f"falta el factor oficial de emisión<br>ahorro {desde_acum}: "
                               f"{E.num(acumulado.ahorro_kwh, 0)} kWh", "co2", color="gris", texto=True))
    else:
        factor = ui.con_tooltip(
            f"Factor: {E.num(P.FACTOR_EMISION_KG_CO2_POR_KWH, 4)} kg CO₂ por kWh ({P.FACTOR_EMISION_FUENTE_CORTA})",
            f"{P.FACTOR_EMISION_FUENTE} (P14). {P.FACTOR_EMISION_CITA}")
        tarjetas.append(ui.kpi("Reducción emisiones CO₂", f"{E.num(co2_noche)}<small>kg</small>",
                               f"Total {desde_acum}: {E.num(E.co2_kg(acumulado.ahorro_kwh), 0)} kg<br>{factor}",
                               "co2", chico=f"NOCHE {FECHA_NOCHE:%d/%m}"))
    st.markdown(ui.fila_kpis(tarjetas), unsafe_allow_html=True)


@st.cache_data(ttl=600, show_spinner=False)
def indicadores_cap2() -> tuple:
    """Respuesta crítica y Cumplimiento vial (Cap. 2), con todo el historial (C2)."""
    decisiones = D.decisiones_indicadores()
    lecturas = D.lecturas_indicadores()
    desde = decisiones["calculado_en"].min() if not decisiones.empty else None
    return (E.respuesta_critica(lecturas, decisiones, D.zonas()),
            E.cumplimiento_vial(decisiones), desde)


def celdas_indicadores() -> list[tuple]:
    """Las dos celdas de la franja de indicadores del Cap. 2, en palabras y con su tooltip."""
    resp, vial, desde = indicadores_cap2()
    periodo = f"desde {desde:%d/%m}" if desde is not None else "sin datos"
    # Respuesta crítica (punto 22)
    if resp.pct is None:
        v_resp, c_resp = "—", ""
    else:
        v_resp, c_resp = f"{E.num(resp.pct, 0)} %", "ok" if resp.en_seguridad == resp.con_decision else "mal"
    d_resp = f"{resp.en_seguridad} de {resp.con_decision} alertas respondidas<br>con 100 % de potencia"
    if resp.sin_decision:
        d_resp += f" · {resp.sin_decision} sin decisión"
    t_resp = ("Lecturas de clima tomadas con las luces encendidas que exigían el protocolo de seguridad "
              "(falla de consulta, dato faltante, código crítico o visibilidad menor a "
              f"{E.num(P.VISIBILIDAD_MINIMA_SEGURIDAD_M, 0)} m), y qué porcentaje terminó en 100 % de potencia "
              "en la ronda que las usó. Las lecturas sin decisión se informan aparte. (P3 a P6)")
    # Cumplimiento vial (punto 23): topes leídos de control/parametros.py
    tope_p, tope_l = E.pct_aten(vial.tope_principales), E.pct_aten(vial.tope_locales)
    if vial.max_principales is None:
        v_vial, c_vial, d_vial = "—", "", "sin decisiones"
    else:
        v_vial = "Cumple" if vial.cumple else f"{vial.excesos} excesos"
        c_vial = "ok" if vial.cumple else "mal"
        # Dos renglones para que entre en 1366×768 sin cortarse
        d_vial = (f"Vías principales: máx. {E.pct_aten(vial.max_principales)} (tope {tope_p})<br>"
                  f"Calles locales: máx. {E.pct_aten(vial.max_locales)} (tope {tope_l})")
    t_vial = (f"Topes de EN 13201-2: una categoría de reducción en vías principales ({tope_p}) y dos en "
              f"calles locales ({tope_l}, también tope absoluto) (P8, P9). La franja horaria y el escalón "
              "climático se verifican con las pruebas automáticas y la prueba de reproducibilidad.")
    return [(f"Respuesta crítica · {periodo}", v_resp, d_resp, c_resp, t_resp),
            (f"Cumplimiento vial · {periodo}", v_vial, d_vial, c_vial, t_vial)]


def tabla_detalle(estados: dict) -> pd.DataFrame:
    """
    Tabla detallada por zona (botón "Detalle", punto 20), con todo en palabras.
    Las columnas "Código motivo" y "Código condición" no se muestran en pantalla:
    quedan para la descarga CSV (regla del autor: el código original se conserva).
    Al final, una fila "Total partido" que coincide con la tarjeta de nivel de potencia.
    """
    filas = []
    tot_est = tot_nom = 0.0
    for zona in ZONAS:
        est = estados.get(zona["id"])
        if est is None:
            filas.append({"Zona": zona["nombre"], "Estado": E.ROTULO_SIN_DATO})
            continue
        f, lec = est["fila"], est["fila"].get("lectura") or {}
        vig = est["vigente"]
        cond = lec.get("condicion_id")
        if vig:
            tot_est += f["potencia_estimada_kw"]
            tot_nom += f["potencia_nominal_kw"]
        pct = (f" ({E.num(100 * f['potencia_estimada_kw'] / f['potencia_nominal_kw'])} %)"
               if vig and f["potencia_nominal_kw"] else "")
        filas.append({
            "Zona": zona["nombre"],
            "Estado": est["rotulo"] if vig else E.ROTULO_SIN_DATO,
            # Sin dato actual: no se muestra el motivo de una decisión vieja
            "Motivo": (E.nombre_motivo(f["motivo"], cond) if vig
                       else f"— (último dato {E.hora(f['calculado_en'])})"),
            "Principales": E.pct_aten(f["atenuacion_principales_pct"]) if vig else "—",
            "Locales": E.pct_aten(f["atenuacion_locales_pct"]) if vig else "—",
            "Potencia (kW)": (f"{E.num(f['potencia_estimada_kw'])} / {E.num(f['potencia_nominal_kw'])}{pct}"
                              if vig else "—"),
            "Visibilidad (m)": E.num(lec.get("visibilidad_m"), 0) if lec else "—",
            "Nubosidad (%)": E.num(lec.get("nubosidad_pct"), 0) if lec else "—",
            "Condición": E.nombre_condicion(cond, lec.get("condicion_descripcion"), corto=True) if lec else "—",
            "Lectura": E.hora(lec.get("consultado_en"), True) if lec else "—",
            "Decisión": E.hora(f["calculado_en"], True),
            "Código motivo": f["motivo"],
            "Código condición": "" if cond is None else str(int(cond)),
        })
    pct_tot = f" ({E.num(100 * tot_est / tot_nom)} %)" if tot_nom else ""
    filas.append({"Zona": "Total partido", "Estado": "",
                  "Potencia (kW)": f"{E.num(tot_est)} / {E.num(tot_nom)}{pct_tot}" if tot_nom else "—"})
    return pd.DataFrame(filas).fillna("")


COLUMNAS_CODIGO = ["Código motivo", "Código condición"]


@st.dialog("Estado por zona · detalle", width="large")
def ventana_detalle(detalle: pd.DataFrame) -> None:
    """Tabla de detalle (punto 20). En pantalla, sin las columnas de códigos; el CSV propio las incluye."""
    # El rango de nubes de cada condición (por ejemplo "Muy nublado: 85–100 %") va en el
    # texto emergente del encabezado, para que la columna no se corte
    aclaraciones = " · ".join(f"{n.split(' (')[0]}: {n.split(' (')[1].rstrip(')')} de nubes"
                              for c, n in C.NOMBRE_CONDICION.items() if " (" in n)
    st.dataframe(detalle, hide_index=True, width="stretch",
                 column_order=[c for c in detalle.columns if c not in COLUMNAS_CODIGO],
                 column_config={"Condición": st.column_config.TextColumn(
                     "Condición", help=f"Condición que informa el servicio de clima. {aclaraciones}.")})
    pie, desc = st.columns([3, 1], vertical_alignment="center")
    pie.caption(f"Las zonas sin una decisión en los últimos {P.ANTIGUEDAD_MAXIMA_LECTURA_MIN} "
                "minutos se muestran como 'sin dato actual'.")
    desc.download_button("CSV con códigos", detalle.to_csv(index=False).encode("utf-8-sig"),
                         file_name=f"estado_por_zona_{ahora_local():%Y%m%d_%H%M}.csv",
                         mime="text/csv", width="stretch", on_click="ignore",
                         help="Descarga la tabla con los códigos internos (motivo y condición).")


def pestania_operacion() -> None:
    panel_estado()

    ultimas = D.ultimas_decisiones(IDS_ZONAS)
    vigencia = E.evaluar_vigencia(ultimas, ahora_local())
    estados = estados_reales(ultimas, vigencia)
    resumen = M.resumen_estados(estados)

    col_mapa, col_der = st.columns([1.72, 1], gap="small")
    with col_mapa, st.container(key="panel_mapa"):
        titulo = "Partido de Escobar" if ZONA_ELEGIDA is None else NOMBRES[ZONA_ELEGIDA]
        st.markdown(ui.cabecera(f"Mapa operativo · {titulo}",
                                f"Red de alumbrado público · {E.num(len(INVENTARIO), 0)} luminarias",
                                encuadre_texto()), unsafe_allow_html=True)
        insignia = None
        if vigencia.detenido:
            insignia = ("rojo", "Control detenido")
        else:
            seguridad = sorted({e["rotulo"] for e in estados.values()
                                if e and e["vigente"] and e["decision"].modo == "seguridad"})
            if seguridad:
                insignia = ("rojo", " · ".join(seguridad))
        mostrar_mapa(resumen, "mapa_real", insignia)

    with col_der:
        desde, hasta = E.rango_noche(FECHA_NOCHE)
        noche = D.decisiones_entre(desde, hasta, vigencia.ultima)   # misma caché que la tarjeta (punto 12)
        hay_noche = not noche.empty and noche["luces_encendidas"].any()
        with st.container(key="panel_curva"):
            if hay_noche:
                noche = E.asignar_rondas(noche)
                en_noche = E.energia(noche)
                cob = E.cobertura_noche(noche, ZONAS, FECHA_NOCHE, ahora_local())
                # Encabezado (punto 19): mismo formato y tolerancia que la tarjeta de ahorro
                sub = f"Noche {FECHA_NOCHE:%d/%m}" + (" (en curso)" if cob and cob.en_curso else "")
                if cob:
                    sub += f" · registrado {E.duracion(cob.registrado_h)} de {E.duracion(cob.esperado_h)}"
                    if cob.exceso:
                        sub += f" {E.TEXTO_EXCESO}"
                st.markdown(ui.cabecera(
                    "Curva de consumo nocturno", sub,
                    f'<span class="insignia">Ahorro de la noche: {E.num(en_noche.ahorro_pct)} %</span>'),
                    unsafe_allow_html=True)
                st.plotly_chart(G.figura_curva(E.curva_por_ronda(noche)), config=CFG_GRAF,
                                height="stretch", key="curva")
                st.markdown(ui.pie3([
                    ("Tradicional", E.num(en_noche.nominal_kwh, 0), "kWh", False),
                    ("Gemelo digital", E.num(en_noche.estimada_kwh, 0), "kWh", False),
                    ("Ahorro", E.num(en_noche.ahorro_kwh, 0), "kWh", True),
                ]), unsafe_allow_html=True)
            else:
                # Punto 16: mensaje centrado en lugar del recuadro vacío
                st.markdown(ui.cabecera("Curva de consumo nocturno", f"Noche {FECHA_NOCHE:%d/%m}")
                            + f'<div class="curva-vacia">Sin rondas con luces encendidas en la noche '
                              f'{FECHA_NOCHE:%d/%m}</div>', unsafe_allow_html=True)
        with st.container(key="panel_zonas"):
            cab, boton = st.columns([3, 1.25], vertical_alignment="center", gap="small")
            cab.markdown(ui.cabecera("Estado por zona", "Última decisión de cada zona").replace(
                'class="cab"', 'class="cab" style="border-bottom:none"'), unsafe_allow_html=True)
            # La tabla detallada se abre en una ventana centrada: en 1366×768 el
            # desplegable anterior quedaba cortado abajo (no se veía el total)
            if boton.button("Detalle", width="stretch", key="abrir_detalle"):
                ventana_detalle(tabla_detalle(estados))
            filas = []
            for zona in ZONAS:
                est = estados.get(zona["id"])
                clase = clase_zona(est)
                nivel = None
                if clase == C.CLASE_SIN_DATO:
                    estado_txt = "Sin dato"          # la hora del último dato va en el tooltip
                    completo = (f"{E.ROTULO_SIN_DATO} · último dato {E.hora(est['ultima'], True)}"
                                if est else E.ROTULO_SIN_DATO)
                    p = loc = "—"
                else:
                    d = est["decision"]
                    motivo = est["fila"]["motivo"]
                    cond = (est["fila"].get("lectura") or {}).get("condicion_id")
                    # Texto corto en la celda (punto 15); el completo, con el código, en el tooltip
                    estado_txt = E.rotulo_corto(est["rotulo"])
                    completo = f"{est['rotulo']} · {E.nombre_motivo(motivo, cond)} (motivo: {motivo})"
                    p, loc = E.pct_aten(d.atenuacion["principales"]), E.pct_aten(d.atenuacion["locales"])
                    nivel = est.get("progreso")
                filas.append({"nombre": zona["nombre"], "clase": clase, "estado": estado_txt,
                              "estado_completo": completo, "principales": p, "locales": loc, "nivel": nivel})
            st.markdown(ui.tabla_zonas(filas) + ui.indicadores(celdas_indicadores()), unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Sección 2: Simulador
# ---------------------------------------------------------------------------
HORAS = [f"{h:02d}:{m:02d}" for h in range(24) for m in range(0, 60, C.PASO_HORA_MIN)]
CODIGO_A_NOMBRE = {v: k for k, v in C.CONDICIONES_SIMULADOR.items()}


# Streamlit borra el valor de un control cuando no se dibuja (por ejemplo, al
# pasar a otra sección). Por eso cada valor del simulador se guarda también en
# una copia propia ("_sim_…") y se restaura al volver a la sección.
CLAVES_SIM = ("sim_vis", "sim_nub", "sim_cond", "sim_hora", "sim_fecha")


def _fijar(clave: str, valor) -> None:
    st.session_state[clave] = valor
    st.session_state["_" + clave] = valor


def _aplicar() -> None:
    """
    Botón "Aplicar" del formulario (punto 32): copia los valores elegidos a la
    copia propia, que es la que usa la simulación. Hasta apretarlo, mover un
    control no recalcula nada.
    """
    for clave in CLAVES_SIM:
        st.session_state["_" + clave] = st.session_state[clave]
    st.session_state["_sim_aplicados"] = st.session_state.get("_sim_aplicados", 0) + 1


# Script que marca "cambios sin aplicar" al tocar un control del formulario del
# simulador: resalta el botón "Aplicar" (clase CSS en el formulario). Streamlit no
# avisa nada mientras se mueve un control dentro de un formulario, por eso se
# hace en el navegador. La marca se borra cada vez que se aplica o se carga un
# escenario (el número cambia, así el script vuelve a ejecutarse).
SCRIPT_SIN_APLICAR = """<span class="sim-aplicados" data-n="{n}"></span><script>(function () {{
  const form = document.querySelector('.st-key-panel_sim_ctrl [data-testid="stForm"]');
  if (!form) return;
  form.classList.remove('sin-aplicar');
  if (form.dataset.vigilado) return;
  form.dataset.vigilado = '1';
  const marcar = function (e) {{
    if (e.target.closest && e.target.closest('[data-testid="stFormSubmitButton"]')) return;
    form.classList.add('sin-aplicar');
  }};
  ['input', 'change', 'pointerup', 'keyup'].forEach(function (t) {{ form.addEventListener(t, marcar, true); }});
}})();</script>"""


def cargar_escenario(nombre: str) -> None:
    """Carga los valores de un escenario en los controles (D9)."""
    e = C.ESCENARIOS[nombre]
    _fijar("sim_vis", e["visibilidad"])
    _fijar("sim_nub", e["nubosidad"])
    _fijar("sim_cond", CODIGO_A_NOMBRE[e["codigo"]])
    fecha = st.session_state.get("_sim_fecha", AHORA.date())
    _fijar("sim_fecha", fecha)        # descarta una fecha elegida pero no aplicada
    _fijar("sim_hora", SIM.hora_escenario(e, fecha, ZONAS))   # Atardecer: puesta + 30 min
    st.session_state["_sim_aplicados"] = st.session_state.get("_sim_aplicados", 0) + 1


if "_sim_vis" not in st.session_state:   # valores iniciales: Noche Clara, hoy
    cargar_escenario("Noche Clara")
    _fijar("sim_fecha", AHORA.date())


@st.fragment
def pestania_simulador() -> None:
    """
    Se recalcula solo esta sección (no recarga la página), y solo al apretar
    "Aplicar" o un escenario: los controles manuales están en un formulario.
    """
    for clave in CLAVES_SIM:                     # restaurar los valores guardados
        st.session_state[clave] = st.session_state["_" + clave]
    if st.session_state["sim_cond"] not in C.CONDICIONES_SIMULADOR:   # nombre de una versión anterior
        _fijar("sim_cond", next(iter(C.CONDICIONES_SIMULADOR)))
    col_ctrl, col_res = st.columns([1, 2.9], gap="small")
    with col_ctrl, st.container(key="panel_sim_ctrl"):
        st.markdown(ui.cabecera("Simulador climático", "Usa las mismas reglas que el sistema real"),
                    unsafe_allow_html=True)
        cuerpo = st.container(key="sim_cuerpo")
        with cuerpo:
            st.markdown('<div class="sec">Escenarios preconfigurados</div>', unsafe_allow_html=True)
            b1, b2 = st.columns(2, gap="small")
            for i, nombre in enumerate(C.ESCENARIOS):
                (b1 if i % 2 == 0 else b2).button(nombre, on_click=cargar_escenario, args=(nombre,),
                                                  width="stretch", key=f"esc_{nombre}")
            st.markdown('<div class="sec">Variables</div>', unsafe_allow_html=True)
            # Punto 32: los controles manuales van en un formulario. Mientras se
            # mueven no se recalcula nada; "Aplicar" recalcula y redibuja una vez.
            with st.form("form_sim", border=False):
                st.selectbox("Condición del cielo", list(C.CONDICIONES_SIMULADOR), key="sim_cond",
                             help="Tipo de cielo que informaría el servicio de clima. Tormenta, lluvia "
                                  "intensa y niebla activan el protocolo de seguridad (100 %). Las demás "
                                  "condiciones dependen de la visibilidad y la nubosidad.")
                st.slider("Visibilidad horizontal (m)", 0, C.VISIBILIDAD_MAXIMA_API_M,
                          step=C.PASO_VISIBILIDAD_M, key="sim_vis")
                st.slider("Nubosidad (%)", 0, 100, step=1, key="sim_nub")
                f1, f2 = st.columns(2, gap="small")
                f1.date_input("Fecha", key="sim_fecha", format="DD/MM/YYYY")
                # Horas de a 15 min (D7); si un escenario fijó una hora exacta
                # (Atardecer = puesta + 30 min), se agrega a la lista.
                opciones_hora = sorted(set(HORAS) | {st.session_state["sim_hora"]})
                f2.selectbox("Hora", opciones_hora, key="sim_hora")
                st.form_submit_button("Aplicar", on_click=_aplicar, width="stretch", type="primary")
            st.html(SCRIPT_SIN_APLICAR.format(n=st.session_state.get("_sim_aplicados", 0)),
                    unsafe_allow_javascript=True)

    # La simulación usa los valores APLICADOS (copia propia), no los que se
    # están moviendo en el formulario.
    aplicado = {clave: st.session_state["_" + clave] for clave in CLAVES_SIM}

    hora = time(*map(int, aplicado["sim_hora"].split(":")))
    codigo = C.CONDICIONES_SIMULADOR[aplicado["sim_cond"]]
    resultados = SIM.simular(aplicado["sim_vis"], aplicado["sim_nub"], codigo,
                             aplicado["sim_fecha"], hora, ZONAS, CANTIDADES)
    estados = {r.zona_id: {"decision": r.decision, "vigente": True,
                           "rotulo": E.rotulo(r.decision.motivo, codigo), "ultima": None}
               for r in resultados}

    with col_res:
        nominal = sum(r.nominal_kw for r in resultados)
        estimada = sum(r.estimada_kw for r in resultados)
        rotulos = sorted({estados[r.zona_id]["rotulo"] for r in resultados})
        rondas = max(r.rondas for r in resultados)
        st.markdown(ui.franja(
            "gris", "Simulación · no es el estado real",
            f"{aplicado['sim_fecha']:%d/%m/%Y} {aplicado['sim_hora']} · "
            f"{aplicado['sim_cond']} · vis. {E.num(aplicado['sim_vis'], 0)} m · "
            f"nub. {aplicado['sim_nub']} %", "SIMULADOR"), unsafe_allow_html=True)
        seguridad = any(r.decision.modo == "seguridad" for r in resultados)
        color_estado = "rojo" if seguridad else ("gris" if nominal == 0 else "")
        t1 = ui.kpi("Estado", " / ".join(rotulos),
                    "motivo: " + ", ".join(sorted({E.nombre_motivo(r.decision.motivo, codigo).lower()
                                                   for r in resultados})),
                    "red", color=color_estado, texto=True)
        t2 = ui.kpi("Ahorro al estabilizarse",
                    f"{E.num(100 * (1 - estimada / nominal))}<small>%</small>" if nominal > 0 else "—",
                    "respecto de la red al 100 %" if nominal > 0 else "luces apagadas", "ahorro",
                    title_valor=COMPOSICION_RED)          # punto 35
        t3 = ui.kpi("Nivel de potencia",
                    f"{E.num(100 * estimada / nominal)}<small>%</small>" if nominal > 0 else "—",
                    f"{E.num(estimada)} / {E.num(nominal)} kW", "potencia")
        if rondas <= 1:
            t4 = ui.kpi("Tiempo hasta estabilizarse", "Inmediato", "se alcanza en la primera ronda",
                        "tiempo", texto=True)
        else:
            t4 = ui.kpi("Tiempo hasta estabilizarse", f"{rondas}<small>rondas</small>",
                        f"{rondas} rondas de {int(E.HORAS_POR_RONDA * 60)} min desde 0 % · "
                        f"+{E.num(P.MAX_AUMENTO_ATENUACION_POR_RONDA_PCT, 0)} puntos cada "
                        f"{int(E.HORAS_POR_RONDA * 60)} min", "tiempo")
        st.markdown(ui.fila_kpis([t1, t2, t3, t4]), unsafe_allow_html=True)

        with st.container(key="panel_sim_mapa"):
            titulo = "Partido de Escobar" if ZONA_ELEGIDA is None else NOMBRES[ZONA_ELEGIDA]
            st.markdown(ui.cabecera(f"Mapa simulado · {titulo}",
                                    "Resultado con el clima elegido", encuadre_texto()),
                        unsafe_allow_html=True)
            insignia = ("rojo", " · ".join(r for r in rotulos if r.startswith("Seguridad"))) if seguridad else None
            mostrar_mapa(M.resumen_estados(estados), "mapa_sim", insignia)

    with cuerpo:
        st.markdown('<div class="sec">Resultado por zona</div>', unsafe_allow_html=True)
        st.markdown(ui.tabla_zonas(compacta=True, filas=[{
            "nombre": r.nombre, "clase": clase_zona(estados[r.zona_id]),
            "estado": f"{estados[r.zona_id]['rotulo']} · {E.nombre_motivo(r.decision.motivo, codigo)}",
            "principales": E.pct_aten(r.decision.atenuacion["principales"]),
            "locales": E.pct_aten(r.decision.atenuacion["locales"]),
        } for r in resultados]), unsafe_allow_html=True)
        with st.popover("Detalle por zona", width="stretch"):
            st.dataframe(pd.DataFrame([{
                "Zona": r.nombre,
                "Luces": "encendidas" if r.luces_encendidas else "apagadas",
                "Estado": estados[r.zona_id]["rotulo"],
                "Motivo": E.nombre_motivo(r.decision.motivo, codigo),
                "Principales": E.pct_aten(r.decision.atenuacion["principales"]),
                "Locales": E.pct_aten(r.decision.atenuacion["locales"]),
                "Rondas": r.rondas,
                "Potencia (kW)": f"{E.num(r.estimada_kw)} / {E.num(r.nominal_kw)}",
            } for r in resultados]), hide_index=True, width=900)


if PAGINA == PAGINAS[0]:
    pestania_operacion()
else:
    pestania_simulador()
