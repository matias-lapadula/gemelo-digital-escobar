"""
Gráficos del dashboard con Plotly (D16).

Qué hace este archivo:
    - Curva de consumo nocturno, en % de la potencia nominal (D12). La red
      tradicional es siempre el 100 %; el gemelo digital baja según la
      atenuación. El eje va de 50 % (el piso de P8) a 100 %, para que se vean
      la bajada gradual y los cambios. Los huecos sin rondas se cortan.
    (Los gráficos de la validación satelital y de la radiancia mensual se
    sacaron el 12/10/2026, junto con su pestaña.)
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from control import parametros as P
from dashboard import config as C



def _estilo(fig: go.Figure, alto: int | None, titulo_y: str, leyenda: bool = True) -> go.Figure:
    fig.update_layout(
        height=alto,
        margin={"l": 6, "r": 10, "t": 28 if leyenda else 8, "b": 6},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": C.COLOR_TEXTO_SUAVE, "size": 11},
        showlegend=leyenda,
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.0, "x": 0,
                "font": {"color": C.COLOR_TEXTO, "size": 11}, "bgcolor": "rgba(0,0,0,0)"},
        hoverlabel={"bgcolor": C.COLOR_PANEL, "bordercolor": C.COLOR_BORDE,
                    "font": {"color": C.COLOR_TEXTO}},
        separators=",.",   # coma decimal y punto de miles
    )
    fig.update_xaxes(showgrid=False, linecolor=C.COLOR_BORDE, zeroline=False)
    fig.update_yaxes(title_text=titulo_y, gridcolor=C.COLOR_BORDE, zeroline=False,
                     title_font={"size": 11})
    return fig


# ---------------------------------------------------------------------------
# Curva de consumo nocturno (en % de la potencia nominal)
# ---------------------------------------------------------------------------
def _momento_corte(curva: pd.DataFrame):
    """
    Hora del corte de franja (HORA_CORTE_FRANJA, P10) dentro de la noche de la
    curva, o None si la curva no llega hasta ahí.
    """
    rondas = curva["ronda"].dropna()
    if rondas.empty:
        return None
    inicio, fin = rondas.min(), rondas.max()
    corte = pd.Timestamp.combine(inicio.date(), P.HORA_CORTE_FRANJA).tz_localize(inicio.tz)
    if corte < inicio:
        corte += pd.Timedelta(days=1)
    return corte if corte <= fin else None


def _linea_motivo(curva: pd.DataFrame) -> np.ndarray:
    """Línea "Motivo: …" del tooltip (con su salto de línea), o vacío si no hay."""
    if "motivo" not in curva:
        return np.full(len(curva), "", dtype=object)
    return np.array([f"<br>{m}" if isinstance(m, str) and m else "" for m in curva["motivo"]], dtype=object)


def figura_curva(curva: pd.DataFrame, alto: int | None = None) -> go.Figure:
    """curva: columnas ronda, estimada_kw, nominal_kw, zonas (ver estado.curva_por_ronda)."""
    pct = 100 * curva["estimada_kw"] / curva["nominal_kw"]
    tradicional = np.where(curva["nominal_kw"].notna(), 100.0, np.nan)
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=curva["ronda"], y=tradicional, name="Tradicional (100 %)",
        mode="lines", line={"color": C.COLOR_CURVA_TRADICIONAL, "width": 1.4, "dash": "dash"},
        connectgaps=False, customdata=curva["nominal_kw"],
        hovertemplate="100 % · %{customdata:,.1f} kW<extra>Tradicional</extra>",
    ))
    fig.add_trace(go.Scatter(
        x=curva["ronda"], y=pct, name="Gemelo digital",
        mode="lines", line={"color": C.COLOR_CURVA_GEMELO, "width": 2.2, "shape": "hv"},
        # Área del ahorro entre las dos líneas, más visible en un proyector (punto 18)
        fill="tonexty", fillcolor="rgba(34,192,138,0.22)",
        connectgaps=False,
        customdata=np.stack([curva["estimada_kw"], curva["zonas"], 100 - pct, _linea_motivo(curva)], axis=-1),
        hovertemplate="%{y:,.1f} % · %{customdata[0]:,.1f} kW · %{customdata[1]} zonas"
                      "<br>Ahorro: %{customdata[2]:,.1f} %%{customdata[3]}<extra>Gemelo digital</extra>",
    ))
    piso = 100 - P.ATENUACION_MAXIMA_ABSOLUTA_PCT   # 50 %: menor potencia posible (P8)
    fig.update_layout(hovermode="x unified")
    fig.update_xaxes(tickformat="%H:%M")
    _estilo(fig, alto, "% de la potencia nominal")
    # Leyenda arriba, fuera del área del gráfico: no tapa la línea del 100 %
    fig.update_layout(legend={"y": 1.02, "yanchor": "bottom", "x": 1, "xanchor": "right"},
                      margin={"t": 30})
    fig.update_yaxes(range=[piso - 1, 101], ticksuffix=" %", dtick=10)

    # Línea vertical en la hora del corte de franja, leída de HORA_CORTE_FRANJA
    corte = _momento_corte(curva)
    if corte is not None:
        fig.add_shape(type="line", x0=corte, x1=corte, xref="x", y0=0, y1=1, yref="paper",
                      line={"color": C.COLOR_TEXTO_SUAVE, "width": 1, "dash": "dot"})
        # Rótulo a la izquierda de la línea, abajo: ahí no hay curva (la potencia no baja del 50 %)
        fig.add_annotation(x=corte, y=0.02, xref="x", yref="paper", text=f"corte {P.HORA_CORTE_FRANJA:%H:%M}",
                           showarrow=False, xanchor="right", yanchor="bottom", xshift=-4,
                           font={"size": 10, "color": C.COLOR_TEXTO_SUAVE})
    return fig
