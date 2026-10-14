"""
Piezas de interfaz en HTML (diseño tipo "sala de control").

Qué hace este archivo:
    Arma, como texto HTML, las piezas visuales del tablero: marca, franja de
    estado, tarjetas KPI, encabezados de panel, leyenda y telemetría sobre el
    mapa, franja inferior de la curva y tabla compacta por zona. Solo arma
    texto: los valores los calcula app.py con dashboard/estado.py. Los estilos
    están en dashboard/estilos.py.
"""

import re
from html import escape

from dashboard import config as C
from dashboard import estado as E

# Íconos simples (trazos), en el color del texto suave
_SVG = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="{c}" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{p}</svg>')
ICONOS = {
    "ahorro": '<polyline points="3 7 9 13 13 9 21 17"/><polyline points="15 17 21 17 21 11"/>',
    "red": '<circle cx="12" cy="12" r="2"/><path d="M8.5 8.5a5 5 0 0 0 0 7"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/>'
           '<path d="M5.5 5.5a9 9 0 0 0 0 13"/><path d="M18.5 5.5a9 9 0 0 1 0 13"/>',
    "potencia": '<polygon points="13 2 4 14 12 14 11 22 20 10 12 10 13 2"/>',
    "co2": '<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.5 19 2c1 2 2 4.2 1 8-1.4 5.5-5.4 10-9 10z"/>'
           '<path d="M2 21c0-3 1.9-5.4 5.1-6"/>',
    "tiempo": '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 14"/>',
    "foco": '<path d="M9 18h6"/><path d="M10 22h4"/><path d="M12 2a7 7 0 0 0-4 12.7V17h8v-2.3A7 7 0 0 0 12 2z"/>',
}


def icono(nombre: str, color: str = C.COLOR_TEXTO_SUAVE) -> str:
    return _SVG.format(c=color, p=ICONOS[nombre])


# ---------------------------------------------------------------------------
# Barra superior
# ---------------------------------------------------------------------------
def marca() -> str:
    return (f'<div class="marca"><div class="marca-icono">{icono("foco", C.COLOR_ACENTO)}</div>'
            f'<div><div class="marca-sub">Gemelo digital · {C.PIE_CORTO}</div>'
            '<div class="marca-nom">Alumbrado Público · Escobar</div></div></div>')


def reloj(ahora, detenido: bool) -> str:
    pastilla = ('<span class="pastilla mal"><i></i>Sistema detenido</span>' if detenido
                else '<span class="pastilla ok"><i></i>Sistema activo</span>')
    return (f'<div class="reloj">{pastilla}<br><b>{ahora:%d/%m/%Y}</b> · {ahora:%H:%M:%S}</div>')


# ---------------------------------------------------------------------------
# Franja de estado (una sola línea, como la del prototipo)
# ---------------------------------------------------------------------------
def franja(color: str, titulo: str, descripcion: str, codigo: str, detalle: str = "") -> str:
    """
    Franja de una línea. A la derecha va el nombre legible del estado
    (C.NOMBRE_ESTADO); el código interno y las referencias a parámetros quedan
    en el texto emergente (tooltip), junto con el detalle por zona.
    """
    emergente = f"Código: {codigo}" + (f" · {detalle}" if detalle else "")
    title = escape(re.sub(r"<[^>]+>", "", emergente), quote=True)   # texto emergente sin etiquetas
    return (f'<div class="franja {color}" title="{title}"><span class="tit">{titulo}</span>'
            f'<span class="desc">{descripcion}</span>'
            f'<span class="proto"><b>{C.NOMBRE_ESTADO.get(codigo, codigo)}</b></span></div>')


# ---------------------------------------------------------------------------
# Tarjetas KPI
# ---------------------------------------------------------------------------
def kpi(rotulo: str, valor: str, sub: str, icono_nombre: str, color: str = "",
        texto: bool = False, etiqueta: str = "", clase_etiqueta: str = "ok",
        chico: str = "", barra: str = "", title_valor: str = "") -> str:
    """
    Tarjeta KPI. 'chico' es un rótulo pequeño junto al número grande ("AHORA",
    "NOCHE dd/mm"); 'barra' es HTML opcional debajo del número (barra de
    potencia); 'title_valor' es el texto emergente del número.
    """
    etq = f'<span class="etq {clase_etiqueta}">{etiqueta}</span>' if etiqueta else ""
    rot_chico = f'<span class="val-rot">{chico}</span>' if chico else ""
    # Los saltos de línea van como entidad: una línea en blanco cortaría el HTML en Markdown
    tv = f' title="{escape(title_valor, quote=True).replace(chr(10), "&#10;")}"' if title_valor else ""
    if barra:
        # Con barra: el rótulo chico y la barra van a la derecha del número, en la
        # misma altura, para que la tarjeta no crezca (entra en 1366×768).
        bloque = (f'<div class="val con-barra"{tv}><span class="num">{valor}</span>'
                  f'<span class="lado">{rot_chico}{barra}</span></div>')
    else:
        bloque = f'<div class="val{" txt" if texto else ""}"{tv}>{valor}{rot_chico}</div>'
    return (f'<div class="kpi {color}"><div class="rot">{rotulo}{etq}</div>'
            f'<div class="ico">{icono(icono_nombre)}</div>{bloque}'
            f'<div class="sub">{sub}</div></div>')


def con_tooltip(texto: str, emergente: str) -> str:
    """Texto con un texto emergente (subrayado punteado para indicar que hay más información)."""
    return f'<span class="con-tip" title="{escape(emergente, quote=True)}">{texto}</span>'


def barra_potencia(nivel_pct: float, minimo_pct: float) -> str:
    """
    Barra horizontal del mínimo posible de la red a 100 %, con una marca en el
    nivel actual (punto 9). El mínimo sale de estado.potencia_minima_red_pct().
    """
    rango = 100 - minimo_pct
    pos = 0.0 if rango <= 0 else max(0.0, min(1.0, (nivel_pct - minimo_pct) / rango))
    tip = (f"Nivel actual {E.num(nivel_pct)} %. La barra va del mínimo posible de la red "
           f"({E.num(minimo_pct)} %, todas las calles en su tope de atenuación) al 100 %.")
    return (f'<div class="barra-pot" title="{escape(tip, quote=True)}">'
            f'<span class="ext">máx. ahorro {E.num(minimo_pct)} %</span>'
            f'<span class="pista"><span class="relleno" style="width:{100 * pos:.1f}%"></span>'
            f'<span class="marca-pot" style="left:{100 * pos:.1f}%"></span></span>'
            f'<span class="ext">sin ahorro 100 %</span></div>')


def fila_kpis(tarjetas: list[str]) -> str:
    return '<div class="kpis">' + "".join(tarjetas) + "</div>"


# ---------------------------------------------------------------------------
# Paneles
# ---------------------------------------------------------------------------
def cabecera(titulo: str, subtitulo: str, derecha: str = "") -> str:
    return (f'<div class="cab"><div><div class="t">{titulo}</div><div class="s">{subtitulo}</div></div>'
            f'<div class="d">{derecha}</div></div>')


def sobre_mapa(conteo: dict, telemetria: list[tuple[str, str]], insignia: tuple[str, str] | None,
               alto_css: str) -> str:
    """
    Leyenda (abajo a la izquierda), telemetría (abajo a la derecha) e insignia
    de estado (arriba a la derecha), superpuestas sobre el mapa. Se dibujan en
    un bloque de alto 0 ubicado justo después del mapa, subido con 'bottom'.
    """
    tenue = _mezcla_css()
    muestras = {
        C.CLASE_SIN_ATENUAR: f"background:{C.COLOR_LUZ};box-shadow:0 0 6px {C.COLOR_LUZ}",
        C.CLASE_ACTIVA: f"background:linear-gradient(90deg,{tenue},{C.COLOR_LUZ});width:1.1rem;border-radius:.3rem",
        C.CLASE_SEGURIDAD: f"background:{C.COLORES_CLASE[C.CLASE_SEGURIDAD]};"
                           f"box-shadow:0 0 6px {C.COLORES_CLASE[C.CLASE_SEGURIDAD]}",
        C.CLASE_APAGADA: f"background:{C.COLORES_CLASE[C.CLASE_APAGADA]}",
        C.CLASE_SIN_DATO: f"background:{C.COLORES_CLASE[C.CLASE_SIN_DATO]}",
    }
    filas = "".join(
        f'<div class="fila"><span class="p" style="{muestras[c]}"></span>{C.LEYENDA_CLASE[c]}'
        f'<span class="n">{E.num(conteo.get(c, 0), 0)}</span></div>'
        for c in (C.CLASE_SIN_ATENUAR, C.CLASE_ACTIVA, C.CLASE_SEGURIDAD, C.CLASE_APAGADA, C.CLASE_SIN_DATO)
        # "Al 100 %, sin atenuar" solo aparece si hay alguna (vías del grupo "otros", P9)
        if c != C.CLASE_SIN_ATENUAR or conteo.get(c, 0) > 0
    )
    leyenda = (f'<div class="caja" style="left:.8rem;bottom:.8rem;"><div class="ct">Leyenda</div>{filas}'
               '<div class="nota">● grande = principal · • chico = local<br>más tenue = más atenuación</div></div>')
    tele = "".join(f'<div class="fila">{k}<span class="n">{v}</span></div>' for k, v in telemetria)
    # Más arriba que la leyenda: deja visible la atribución "© CARTO, © OpenStreetMap" (punto 17)
    telem = (f'<div class="caja" style="right:.8rem;bottom:2rem;min-width:11rem;">'
             f'<div class="ct">Telemetría</div>{tele}</div>')
    ins = ""
    if insignia:
        ins = (f'<div class="insignia-mapa {insignia[0]}" style="top:calc(-1 * {alto_css} + .8rem);">'
               f'● {insignia[1]}</div>')
    return f'<div class="sobre">{ins}{leyenda}{telem}</div>'


def _mezcla_css() -> str:
    from dashboard.mapa import _mezclar
    return _mezclar(C.COLOR_LUZ, C.COLOR_FONDO, C.INTENSIDAD_MINIMA)


def indicadores(celdas: list[tuple]) -> str:
    """
    Franja de indicadores del Cap. 2: [(rótulo, valor, detalle, clase ok/mal/'', tooltip)].
    El tooltip (opcional) explica el indicador y queda en toda la celda.
    """
    partes = "".join(
        f'<div title="{escape(c[4], quote=True) if len(c) > 4 else ""}"><div class="r">{c[0]}</div>'
        f'<div class="v {c[3]}">{c[1]}</div><div class="dt">{c[2]}</div></div>'
        for c in celdas)
    return f'<div class="indic">{partes}</div>'


def pie3(celdas: list[tuple[str, str, str, bool]]) -> str:
    """Franja inferior de la curva: [(rótulo, valor, unidad, resaltar)]."""
    partes = "".join(
        f'<div><div class="r">{r}</div><div class="v{" ok" if ok else ""}">{v}<small>{u}</small></div></div>'
        for r, v, u, ok in celdas)
    return f'<div class="pie3">{partes}</div>'


def tabla_zonas(filas: list[dict], compacta: bool = False) -> str:
    """
    Tabla compacta por zona: [{nombre, clase, estado, estado_completo, principales, locales, nivel}].
    - El punto de color usa los colores de estado aprobados.
    - "estado" es el rótulo corto (punto 15); "estado_completo", el texto del
      tooltip (rótulo completo y motivo en palabras, con el código interno).
    - "nivel" (opcional) = (tipo, texto corto, texto completo) de
      estado.progreso(): "✓ nivel objetivo" en verde, "↑ …" en ámbar y
      "100 % por seguridad" en rojo.
    - En la versión "compacta" (panel angosto del simulador) el estado va solo
      en el punto y en el texto que aparece al pasar el cursor.
    """
    con_nivel = not compacta and any(f.get("nivel") for f in filas)
    enc = ['<td>Zona</td>']
    if not compacta:
        enc.append('<td>Estado</td>')
    enc.append('<td class="a">Princ. / Locales</td>')
    if con_nivel:
        enc.append('<td class="n">Nivel</td>')
    cuerpo = ['<tr class="enc">' + "".join(enc) + '</tr>']
    for f in filas:
        color = C.COLORES_CLASE[f["clase"]]
        estado = escape(f["estado"])
        completo = escape(f.get("estado_completo") or f["estado"], quote=True)
        celda_estado = "" if compacta else f'<td class="e" title="{completo}">{estado}</td>'
        celda_nivel = ""
        if con_nivel:
            nivel = f.get("nivel")
            if nivel:
                tipo, texto = nivel[0], nivel[1]
                tip = nivel[2] if len(nivel) > 2 else texto
                clase = {E.PROGRESO_OBJETIVO: "ok", E.PROGRESO_SEGURIDAD: "seg"}.get(tipo, "sube")
                celda_nivel = (f'<td class="n {clase}" title="{escape(tip, quote=True)}">'
                               f'{escape(texto)}</td>')
            else:
                celda_nivel = '<td class="n">—</td>'
        cuerpo.append(
            f'<tr title="{completo}"><td><span class="p" style="background:{color};box-shadow:0 0 5px {color}"></span>'
            f'{escape(f["nombre"])}</td>{celda_estado}'
            f'<td class="a">{f["principales"]} / {f["locales"]}</td>{celda_nivel}</tr>')
    return '<table class="zonas">' + "".join(cuerpo) + "</table>"
