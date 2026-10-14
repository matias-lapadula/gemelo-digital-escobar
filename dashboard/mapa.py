"""
Mapa operativo de las 42.787 luminarias (Módulo 5).

Qué hace este archivo:
    Arma el mapa con Plotly (tipo "scattermap"), que dibuja los puntos con la
    placa de video (WebGL) sobre un mapa base oscuro de CARTO, sin token.

Cómo se ve cada luminaria ("brillo" según la potencia):
    - Encendida en modo normal: amarillo cálido. Al 100 % de potencia, color
      pleno; cuanto mayor la atenuación, más tenue (el color se mezcla con el
      fondo). La potencia se calcula con potencias_kw() del control (P1).
    - Vías principales: puntos más grandes y más brillantes que las locales.
    - Protocolo de seguridad (100 %): rojo.
    - Luces apagadas: gris oscuro. Sin dato actual: gris claro.
    Un halo semitransparente alrededor de cada punto encendido da el efecto de
    luz sobre el mapa oscuro.

Cómo se evita que el mapa sea lento:
    - Dentro de una zona, todas las luminarias del mismo tipo de vía tienen la
      misma atenuación (el control decide por zona y grupo de vías). Por eso
      las luminarias se agrupan en capas (zona × tipo de vía): color, tamaño y
      texto del tooltip se escriben una vez por capa, y por cada punto viajan
      solo latitud, longitud e ID.
    - La figura se arma a partir de un "resumen" del estado de las zonas. El
      dashboard la guarda en caché con ese resumen como clave, así que solo se
      vuelve a armar cuando llega una ronda que cambia algo.
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from control import parametros as P
from control.logica import Decision, grupo_de
from dashboard import config as C
from dashboard import estado as E

# ---------------------------------------------------------------------------
# Resumen del estado de cada zona (clave de la caché del mapa)
# ---------------------------------------------------------------------------


def resumen_estados(estados: dict) -> tuple:
    """
    Convierte {zona_id: estado} en una tupla ordenada y "hasheable":
    (zona_id, modo, aten. principales, aten. locales, vigente, rótulo, último dato).
    Dos rondas con el mismo resultado dan el mismo resumen: el mapa no se rearma.
    """
    filas = []
    for zona_id in sorted(estados):
        est = estados[zona_id]
        if not est or est.get("decision") is None:
            filas.append((zona_id, None, 0.0, 0.0, False, E.ROTULO_SIN_DATO, "—"))
            continue
        d = est["decision"]
        ultima = E.hora(est["ultima"], True) if est.get("ultima") is not None else "—"
        filas.append((zona_id, d.modo, float(d.atenuacion["principales"]),
                      float(d.atenuacion["locales"]), bool(est["vigente"]), est["rotulo"],
                      ultima if not est["vigente"] else ""))
    return tuple(filas)


# ---------------------------------------------------------------------------
# Color y tamaño de cada capa
# ---------------------------------------------------------------------------
def _mezclar(color: str, fondo: str, intensidad: float) -> str:
    """Mezcla un color con el fondo: intensidad 1 = color pleno, 0 = fondo."""
    c = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    f = [int(fondo[i:i + 2], 16) for i in (1, 3, 5)]
    m = [round(fi + (ci - fi) * intensidad) for ci, fi in zip(c, f)]
    return "#{:02X}{:02X}{:02X}".format(*m)


def intensidad(potencia_relativa: float, grupo: str) -> float:
    """
    Intensidad del amarillo según la potencia relativa (1 = 100 %). Va de
    INTENSIDAD_MINIMA, a la menor potencia posible (100 % − P8), a 1 al 100 %.
    Las locales se ven más tenues (FACTOR_LOCALES).
    """
    minima = 1 - P.ATENUACION_MAXIMA_ABSOLUTA_PCT / 100
    t = (potencia_relativa - minima) / (1 - minima) if minima < 1 else 1.0
    t = max(0.0, min(1.0, t))
    valor = C.INTENSIDAD_MINIMA + (1 - C.INTENSIDAD_MINIMA) * t
    return valor if grupo == "principales" else valor * C.FACTOR_LOCALES


def estilo_capa(fila_resumen: tuple, grupo: str) -> dict:
    """
    Devuelve {clase, color, tamanio, halo, texto} para las luminarias de un
    grupo de vías dentro de una zona.
    """
    zona_id, modo, aten_p, aten_l, vigente, rotulo, ultima = fila_resumen
    principal = grupo == "principales"
    tamanio = C.TAMANIO_PRINCIPAL_PX if principal else C.TAMANIO_LOCAL_PX

    if modo is None:
        return {"clase": C.CLASE_SIN_DATO, "color": C.COLORES_CLASE[C.CLASE_SIN_DATO],
                "tamanio": tamanio * 0.8, "halo": False,
                "texto": "Sin dato actual · no hay decisiones registradas"}
    if not vigente:
        # D11: no se presenta la atenuación como actual
        return {"clase": C.CLASE_SIN_DATO, "color": C.COLORES_CLASE[C.CLASE_SIN_DATO],
                "tamanio": tamanio * 0.8, "halo": False,
                "texto": f"Sin dato actual · último dato {ultima}"}

    decision = Decision(modo, "", None, {"principales": aten_p, "locales": aten_l,
                                         P.GRUPO_OTROS: P.ATENUACION_GRUPO_OTROS_PCT})
    atenuacion = decision.atenuacion.get(grupo, 0.0)
    clase = E.clase_luminaria(modo, atenuacion, True)
    potencia_w = E.potencia_luminaria_w(decision, grupo)
    texto = f"{rotulo}<br>Atenuación {E.pct_aten(atenuacion)} · {E.num(potencia_w, 1)} W"

    if clase == C.CLASE_APAGADA:
        return {"clase": clase, "color": C.COLORES_CLASE[clase], "tamanio": tamanio * 0.8,
                "halo": False, "texto": texto}
    if clase == C.CLASE_SEGURIDAD:
        color = C.COLORES_CLASE[clase] if principal else _mezclar(
            C.COLORES_CLASE[clase], C.COLOR_FONDO, C.FACTOR_LOCALES + (1 - C.FACTOR_LOCALES) / 2)
        return {"clase": clase, "color": color, "tamanio": tamanio, "halo": True, "texto": texto}
    # Encendida en modo normal: amarillo con brillo según la potencia
    relativa = potencia_w / P.POTENCIA_NOMINAL_W
    color = _mezclar(C.COLOR_LUZ, C.COLOR_FONDO, intensidad(relativa, grupo))
    return {"clase": clase, "color": color, "tamanio": tamanio, "halo": True, "texto": texto}


def texto_via(tipo_via: str) -> str:
    """
    Tipo de vía y grupo en palabras: "Calle residencial (calle local)". Si los
    dos dicen lo mismo ("Calle local (calle local)"), se muestra una sola vez.
    """
    nombre = E.nombre_via(tipo_via)
    grupo = C.NOMBRE_GRUPO.get(grupo_de(tipo_via), "")
    return nombre if nombre.lower() == grupo.lower() else f"{nombre} ({grupo})"


# ---------------------------------------------------------------------------
# Figura
# ---------------------------------------------------------------------------
def figura_mapa(inv: pd.DataFrame, resumen: tuple, zonas: list[dict],
                zona_elegida: int | None, alto: int | None = None) -> go.Figure:
    """
    inv: inventario (id, zona_id, latitud, longitud, tipo_via, grupo).
    resumen: salida de resumen_estados().
    zona_elegida: id de la zona a mostrar, o None para todo el partido (D2).
    """
    nombres = {z["id"]: z["nombre"] for z in zonas}
    por_zona = {fila[0]: fila for fila in resumen}
    if zona_elegida is not None:
        inv = inv[inv["zona_id"] == zona_elegida]

    halos, puntos = [], []
    # Las locales se dibujan primero y las principales encima
    capas = sorted(inv.groupby(["zona_id", "tipo_via"], sort=True),
                   key=lambda item: grupo_de(item[0][1]) == "principales")
    for (zona_id, tipo_via), capa in capas:
        fila = por_zona.get(zona_id, (zona_id, None, 0.0, 0.0, False, E.ROTULO_SIN_DATO, "—"))
        estilo = estilo_capa(fila, grupo_de(tipo_via))
        lat = capa["latitud"].to_numpy(dtype=np.float32)
        lon = capa["longitud"].to_numpy(dtype=np.float32)
        if estilo["halo"]:
            halos.append(go.Scattermap(
                lat=lat, lon=lon, mode="markers", hoverinfo="skip", showlegend=False,
                marker={"size": estilo["tamanio"] * C.HALO_FACTOR, "color": estilo["color"],
                        "opacity": C.HALO_OPACIDAD},
            ))
        puntos.append(go.Scattermap(
            lat=lat, lon=lon, customdata=capa["id"].to_numpy(dtype=np.int32),
            mode="markers", showlegend=False,
            marker={"size": estilo["tamanio"], "color": estilo["color"]},
            # Tipo de vía en palabras (regla del autor); el código de OSM, en letra chica
            hovertemplate=(f"<b>Luminaria %{{customdata}}</b><br>"
                           f"{nombres.get(zona_id, zona_id)} · {texto_via(tipo_via)}<br>"
                           f"{estilo['texto']}<br>"
                           f"<span style='font-size:10px;color:{C.COLOR_TEXTO_SUAVE}'>osm: {tipo_via}</span>"
                           f"<extra></extra>"),
        ))
    fig = go.Figure(halos + puntos)

    # Encuadre: la zona elegida (su punto central) o el partido completo
    if zona_elegida is not None:
        zona = next(z for z in zonas if z["id"] == zona_elegida)
        centro, zoom = {"lat": zona["latitud"], "lon": zona["longitud"]}, C.ZOOM_ZONA
    else:
        centro = {"lat": float(inv["latitud"].mean()), "lon": float(inv["longitud"].mean())}
        zoom = C.ZOOM_PARTIDO

    fig.update_layout(
        map={"style": C.ESTILO_MAPA, "center": centro, "zoom": zoom},
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        height=alto,   # None: toma el alto del panel (diseño a pantalla completa)
        paper_bgcolor=C.COLOR_FONDO,
        hoverlabel={"bgcolor": C.COLOR_PANEL, "bordercolor": C.COLOR_BORDE,
                    "font": {"color": C.COLOR_TEXTO, "size": 12}},
        # Conserva el zoom del usuario al refrescar, salvo que cambie la zona
        uirevision=f"mapa-{zona_elegida}",
    )
    return fig


# ---------------------------------------------------------------------------
# Leyenda por estado
# ---------------------------------------------------------------------------
def conteo_por_clase(inv: pd.DataFrame, resumen: tuple, zona_elegida: int | None) -> dict:
    """Cuántas luminarias hay en cada clase de estado (para la leyenda)."""
    por_zona = {fila[0]: fila for fila in resumen}
    if zona_elegida is not None:
        inv = inv[inv["zona_id"] == zona_elegida]
    conteo: dict = {}
    for (zona_id, grupo), n in inv.groupby(["zona_id", "grupo"]).size().items():
        fila = por_zona.get(zona_id, (zona_id, None, 0.0, 0.0, False, "", "—"))
        clase = estilo_capa(fila, grupo)["clase"]
        conteo[clase] = conteo.get(clase, 0) + int(n)
    return conteo
