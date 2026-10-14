"""
Estilos del dashboard (diseño tipo "sala de control", basado en el prototipo).

Qué hace este archivo:
    Devuelve el CSS que se inyecta en la página:
    - oculta el menú, la barra superior, la barra lateral y el pie de Streamlit;
    - reduce márgenes y espacios para que la pestaña Operación entre en una
      sola pantalla (pensada para pantalla completa, F11), tanto en 1366×768
      como en 1920×1080;
    - define paneles, tarjetas, franja de estado y tipografías (Space Grotesk
      para títulos y números, JetBrains Mono para rótulos), servidas desde
      static/fuentes para no depender de internet.

Cómo entra todo en una pantalla:
    El tamaño de letra base crece con el ancho de la pantalla (clamp). Todos
    los altos de la parte superior (barra, franja, KPIs) están en "rem", así
    que la altura disponible para el mapa se calcula como 100vh menos una
    cantidad fija de rem, y se adapta sola a 768 o 1080 píxeles de alto.
"""

from dashboard import config as C

# Alto que ocupan la barra superior, la franja de estado y los KPIs (en rem).
# El mapa y los paneles de la derecha usan el resto de la pantalla.
ALTO_SUPERIOR_REM = 16.1


def _fuentes() -> str:
    reglas = []
    for peso in (400, 500, 600, 700):
        reglas.append(
            "@font-face{font-family:'Space Grotesk';font-style:normal;font-display:swap;"
            f"font-weight:{peso};src:url('app/static/fuentes/space-grotesk-latin-{peso}-normal.woff2') format('woff2');}}")
    for peso in (400, 500, 600):
        reglas.append(
            "@font-face{font-family:'JetBrains Mono';font-style:normal;font-display:swap;"
            f"font-weight:{peso};src:url('app/static/fuentes/jetbrains-mono-latin-{peso}-normal.woff2') format('woff2');}}")
    return "\n".join(reglas)


def css() -> str:
    return f"""
<style>
{_fuentes()}
:root {{
  --fondo:{C.COLOR_FONDO}; --panel:{C.COLOR_PANEL}; --borde:{C.COLOR_BORDE};
  --texto:{C.COLOR_TEXTO}; --suave:{C.COLOR_TEXTO_SUAVE}; --acento:{C.COLOR_ACENTO};
  --ambar:{C.COLORES_CLASE[C.CLASE_SIN_ATENUAR]}; --rojo:{C.COLORES_CLASE[C.CLASE_SEGURIDAD]};
  --titulos:'Space Grotesk', 'Segoe UI', sans-serif;
  --mono:'JetBrains Mono', ui-monospace, 'Cascadia Mono', Consolas, monospace;
  --sup:{ALTO_SUPERIOR_REM}rem;
}}
/* Tamaño base: crece con el ancho de la pantalla (1366 → ~11,5 px; 1920 → ~15,5 px) */
html {{ font-size: clamp(12px, 0.84vw, 15.5px); }}

/* ---------- Ocultar lo propio de Streamlit ---------- */
header[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"],
#MainMenu, footer, [data-testid="stStatusWidget"], [data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"], [data-testid="stAppDeployButton"] {{ display:none !important; }}

/* ---------- Fondo con grilla tenue y márgenes mínimos ---------- */
.stApp {{
  background-color: var(--fondo);
  background-image: linear-gradient(rgba(255,255,255,.022) 1px, transparent 1px),
                    linear-gradient(90deg, rgba(255,255,255,.022) 1px, transparent 1px);
  background-size: 2.4rem 2.4rem;
  font-family: var(--titulos);
}}
[data-testid="stMainBlockContainer"], .block-container {{
  padding: .55rem .9rem .3rem .9rem !important; max-width: 100% !important;
}}
[data-testid="stVerticalBlock"] {{ gap: .5rem !important; }}
[data-testid="stHorizontalBlock"] {{ gap: .65rem !important; }}
[data-testid="stAppViewContainer"] > .main {{ overflow-x: hidden; }}

/* Streamlit pone un margen inferior negativo al último elemento de cada bloque
   de texto: se anula para que los paneles no se monten unos sobre otros. */
[data-testid="stMarkdownContainer"] {{ margin-bottom: 0 !important; }}

/* ---------- Barra superior ---------- */
.st-key-barra {{
  background: var(--panel); border: 1px solid var(--borde); border-radius: .5rem;
  padding: .3rem .7rem !important; min-height: 2.9rem;
}}
.marca {{ display:flex; align-items:center; gap:.6rem; white-space:nowrap; }}
.marca-icono {{ width:2rem; height:2rem; border-radius:.45rem; border:1px solid rgba(34,192,138,.45);
  background: rgba(34,192,138,.10); display:flex; align-items:center; justify-content:center; }}
.marca-sub {{ font: 500 .62rem var(--mono); letter-spacing:.18em; color: var(--suave); text-transform:uppercase; }}
.marca-nom {{ font: 700 .98rem var(--titulos); color: var(--texto); letter-spacing:.01em; }}
.st-key-barra [data-testid="stWidgetLabel"] {{ display:none; }}
.st-key-barra [data-baseweb="select"] > div, .st-key-barra [data-baseweb="input"] {{
  min-height: 2.1rem !important; background: var(--fondo) !important; border-color: var(--borde) !important;
  font: 500 .8rem var(--mono) !important;
}}
.st-key-barra input {{ font: 500 .8rem var(--mono) !important; padding: .25rem .5rem !important; }}
.st-key-barra [data-testid="stButtonGroup"] button, .st-key-nav button {{
  font: 500 .74rem var(--mono) !important; letter-spacing:.06em; text-transform: uppercase;
  min-height: 2.1rem !important; padding: 0 .75rem !important;
}}
.boton-informe {{ width:100%; height:2.3rem; border-radius:.4rem; border:1px solid rgba(34,192,138,.5);
  background: rgba(34,192,138,.08); color: var(--acento); cursor:pointer;
  font: 600 .72rem var(--mono); letter-spacing:.08em; }}
.boton-informe:hover {{ background: rgba(34,192,138,.16); }}
.reloj {{ text-align:right; font: 500 .72rem var(--mono); color: var(--suave); white-space:nowrap; line-height:1.35; }}
.reloj b {{ color: var(--texto); font-weight:600; }}
.pastilla {{ display:inline-flex; align-items:center; gap:.35rem; padding:.12rem .5rem; border-radius:.3rem;
  font: 600 .64rem var(--mono); letter-spacing:.12em; text-transform:uppercase; border:1px solid; }}
.pastilla i {{ width:.45rem; height:.45rem; border-radius:50%; display:inline-block; }}
.pastilla.ok {{ color: var(--acento); border-color: rgba(34,192,138,.45); background: rgba(34,192,138,.08); }}
.pastilla.ok i {{ background: var(--acento); box-shadow: 0 0 6px var(--acento); }}
.pastilla.mal {{ color: #FF8A8E; border-color: rgba(229,72,77,.55); background: rgba(229,72,77,.10); }}
.pastilla.mal i {{ background: var(--rojo); box-shadow: 0 0 6px var(--rojo); }}

/* ---------- Franja de estado (protocolo) ---------- */
.franja {{ display:flex; align-items:center; gap:.8rem; height:2.3rem; padding:0 .9rem; border-radius:.45rem;
  border:1px solid; overflow:hidden; white-space:nowrap; }}
.franja .tit {{ font: 600 .76rem var(--mono); letter-spacing:.16em; text-transform:uppercase; }}
.franja .desc {{ font: 400 .8rem var(--titulos); color: var(--texto); overflow:hidden; text-overflow:ellipsis; flex:1; }}
.franja .desc .motivo {{ font: 400 .7rem var(--mono); color: var(--suave); }}
.franja .proto {{ font: 500 .66rem var(--mono); letter-spacing:.12em; color: var(--suave); text-transform:uppercase; }}
.franja .proto b {{ font-weight:600; }}
.franja.verde {{ background: rgba(34,192,138,.07); border-color: rgba(34,192,138,.40); }}
.franja.verde .tit, .franja.verde .proto b {{ color: var(--acento); }}
.franja.ambar {{ background: rgba(236,158,0,.08); border-color: rgba(236,158,0,.45); }}
.franja.ambar .tit, .franja.ambar .proto b {{ color: #F5B83D; }}
.franja.rojo {{ background: rgba(229,72,77,.10); border-color: rgba(229,72,77,.55); }}
.franja.rojo .tit, .franja.rojo .proto b {{ color: #FF8A8E; }}
.franja.gris {{ background: rgba(139,147,161,.07); border-color: var(--borde); }}
.franja.gris .tit {{ color: var(--texto); }}

/* ---------- Tarjetas KPI ---------- */
.kpis {{ display:grid; grid-template-columns: repeat(4, 1fr); gap:.65rem; }}
.kpi {{ position:relative; background: var(--panel); border:1px solid var(--borde); border-radius:.5rem;
  padding:.7rem .9rem .6rem .9rem; height:7.3rem; overflow:hidden; }}
.kpi::before {{ content:""; position:absolute; left:0; top:0; height:2px; width:38%; background: var(--acento); }}
.kpi.rojo::before {{ background: var(--rojo); }} .kpi.ambar::before {{ background: var(--ambar); }}
.kpi.gris::before {{ background: var(--suave); }}
.kpi .rot {{ font: 500 .64rem var(--mono); letter-spacing:.14em; text-transform:uppercase; color: var(--suave); }}
.kpi .ico {{ position:absolute; right:.8rem; top:.65rem; opacity:.85; }}
.kpi .val {{ font: 700 2.35rem/1.05 var(--titulos); color: var(--texto); margin:.35rem 0 .25rem 0;
  letter-spacing:-.01em; white-space:nowrap; }}
.kpi .val small {{ font: 500 1rem var(--titulos); color: var(--suave); margin-left:.15rem; }}
.kpi .val.txt {{ font-size: 1.45rem; line-height:1.15; margin:.55rem 0 .3rem 0; white-space:normal; }}
.kpi .sub {{ font: 400 .7rem/1.35 var(--mono); color: var(--suave); overflow:hidden;
  display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; }}
.kpi .val .val-rot {{ font: 500 .56rem var(--mono); letter-spacing:.14em; color: var(--suave);
  text-transform:uppercase; margin-left:.55rem; vertical-align: .55rem; white-space:nowrap; }}
.con-tip {{ cursor: help; border-bottom: 1px dotted var(--suave); }}
/* Barra de potencia: del mínimo posible de la red a 100 % (punto 9) */
.kpi .val.con-barra {{ display:flex; align-items:center; gap:.7rem; }}
.kpi .val.con-barra .lado {{ flex:1; min-width:0; display:flex; flex-direction:column; gap:.25rem; padding-right:1.4rem; }}
.kpi .val.con-barra .val-rot {{ margin-left:0; vertical-align:baseline; }}
.barra-pot {{ display:flex; align-items:center; gap:.4rem; margin:0;
  font: 400 .56rem var(--mono); color: var(--suave); cursor: help; }}
.barra-pot .pista {{ position:relative; flex:1; height:.28rem; border-radius:.2rem; background: var(--borde); }}
.barra-pot .relleno {{ position:absolute; left:0; top:0; bottom:0; border-radius:.2rem;
  background: rgba(34,192,138,.45); }}
.barra-pot .marca-pot {{ position:absolute; top:-.2rem; width:.16rem; height:.68rem; margin-left:-.08rem;
  border-radius:.1rem; background: var(--texto); }}
.kpi .etq {{ display:inline-block; font: 600 .6rem var(--mono); letter-spacing:.1em; padding:.08rem .35rem;
  border-radius:.25rem; margin-left:.4rem; vertical-align:middle; text-transform:uppercase; }}
.etq.ok {{ color: var(--acento); background: rgba(34,192,138,.12); }}
.etq.mal {{ color: #FF8A8E; background: rgba(229,72,77,.14); }}
.etq.ambar {{ color: #F5B83D; background: rgba(236,158,0,.14); }}

/* ---------- Paneles ---------- */
.st-key-panel_mapa, .st-key-panel_curva, .st-key-panel_zonas, .st-key-panel_sim_mapa,
.st-key-panel_sim_ctrl {{
  background: var(--panel); border:1px solid var(--borde); border-radius:.5rem;
  padding: 0 !important; overflow:hidden; gap: 0 !important;
}}
.cab {{ display:flex; align-items:flex-start; justify-content:space-between; gap:.6rem;
  padding:.55rem .85rem .45rem .85rem; border-bottom:1px solid var(--borde); }}
.cab .t {{ font: 600 .95rem var(--titulos); color: var(--texto); line-height:1.2; }}
.cab .s {{ font: 500 .6rem var(--mono); letter-spacing:.08em; text-transform:uppercase; color: var(--suave); margin-top:.15rem; }}
.cab .d {{ font: 500 .66rem var(--mono); color: var(--suave); white-space:nowrap; text-align:right; }}
.cab .d b {{ color: var(--texto); font-weight:500; }}
.insignia {{ font: 600 .66rem var(--mono); letter-spacing:.08em; padding:.28rem .5rem; border-radius:.3rem;
  border:1px solid rgba(34,192,138,.45); color: var(--acento); background: rgba(34,192,138,.08); white-space:nowrap; }}

/* Alturas: el mapa usa todo el alto disponible; a la derecha, curva y zonas.
   flex:none para que Streamlit no reparta el alto por su cuenta. */
.st-key-panel_mapa, .st-key-panel_curva, .st-key-panel_zonas, .st-key-panel_sim_mapa {{ flex: none !important; }}
.st-key-panel_mapa {{ height: calc(100vh - var(--sup)) !important; }}
.st-key-panel_mapa [data-testid="stPlotlyChart"] {{ height: calc(100vh - var(--sup) - 3.2rem) !important; }}
.st-key-panel_curva {{ height: calc((100vh - var(--sup)) * .56) !important; }}
.st-key-panel_curva [data-testid="stPlotlyChart"] {{ height: calc((100vh - var(--sup)) * .56 - 8rem) !important; }}
.st-key-panel_zonas {{ height: calc((100vh - var(--sup)) * .44 - .5rem) !important; }}
.st-key-panel_sim_mapa {{ height: calc(100vh - var(--sup)) !important; }}
.st-key-panel_sim_mapa [data-testid="stPlotlyChart"] {{ height: calc(100vh - var(--sup) - 3.2rem) !important; }}
.st-key-panel_sim_ctrl {{ height: calc(100vh - 4.1rem); overflow-y:auto; }}
[data-testid="stPlotlyChart"] > div, [data-testid="stPlotlyChart"] .js-plotly-plot,
[data-testid="stPlotlyChart"] .plot-container, [data-testid="stPlotlyChart"] .svg-container {{ height: 100% !important; }}

/* El mapa (MapLibre) dentro de Plotly no se agranda solo al alto del panel:
   se le fuerza el alto; MapLibre detecta el cambio y redibuja. */
[data-testid="stPlotlyChart"] .maplibregl-map {{ height: 100% !important; }}

/* Superposiciones sobre el mapa (leyenda, telemetría, insignia) */
.sobre {{ position:relative; height:0; z-index:5; pointer-events:none; }}
.caja {{ position:absolute; background: rgba(9,10,12,.86); border:1px solid var(--borde); border-radius:.45rem;
  padding:.5rem .7rem; backdrop-filter: blur(2px); }}
.caja .ct {{ font: 500 .58rem var(--mono); letter-spacing:.18em; color: var(--suave); text-transform:uppercase; margin-bottom:.3rem; }}
.caja .fila {{ display:flex; align-items:center; gap:.45rem; font: 400 .72rem var(--titulos); color: var(--texto); line-height:1.55; }}
.caja .fila .n {{ margin-left:auto; padding-left:.8rem; font: 500 .68rem var(--mono); color: var(--suave); }}
.caja .p {{ width:.6rem; height:.6rem; border-radius:50%; display:inline-block; flex:none; }}
.caja .nota {{ font: 400 .6rem var(--mono); color: var(--suave); margin-top:.25rem; }}
.insignia-mapa {{ position:absolute; right:.8rem; font: 600 .66rem var(--mono); letter-spacing:.12em;
  text-transform:uppercase; padding:.35rem .6rem; border-radius:.35rem; border:1px solid; background: rgba(9,10,12,.85); }}
.insignia-mapa.rojo {{ color:#FF8A8E; border-color: rgba(229,72,77,.6); }}
.insignia-mapa.gris {{ color: var(--texto); border-color: var(--borde); }}

/* Franja inferior de la curva (Tradicional / Gemelo / Ahorro) */
.pie3 {{ display:grid; grid-template-columns: repeat(3,1fr); border-top:1px solid var(--borde); }}
.pie3 div {{ padding:.4rem .75rem; border-right:1px solid var(--borde); }}
.pie3 div:last-child {{ border-right:none; }}
.pie3 .r {{ font: 500 .56rem var(--mono); letter-spacing:.14em; color: var(--suave); text-transform:uppercase; }}
.pie3 .v {{ font: 700 1.05rem var(--titulos); color: var(--texto); }}
.pie3 .v small {{ font: 400 .68rem var(--mono); color: var(--suave); margin-left:.2rem; }}
.pie3 .v.ok {{ color: var(--acento); }}

/* Indicadores del Cap. 2 (debajo de la tabla por zona) */
.indic {{ display:grid; grid-template-columns: 1fr 1fr; border-top:1px solid var(--borde); }}
.indic > div {{ padding:.25rem .85rem .2rem .85rem; border-right:1px solid var(--borde); }}
.indic > div:last-child {{ border-right:none; }}
.indic .r {{ font: 500 .56rem var(--mono); letter-spacing:.14em; color: var(--suave); text-transform:uppercase; }}
.indic .v {{ font: 700 .9rem/1.15 var(--titulos); color: var(--texto); }}
.indic .v.ok {{ color: var(--acento); }} .indic .v.mal {{ color: #FF8A8E; }}
.indic .dt {{ font: 400 .6rem/1.25 var(--mono); color: var(--suave); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.indic > div[title] {{ cursor: help; }}
/* Curva sin datos: mensaje centrado (punto 16) */
.curva-vacia {{ display:flex; align-items:center; justify-content:center; text-align:center; min-height: 14rem;
  height: calc(100vh - var(--sup) - 24rem); font: 400 .8rem var(--mono); color: var(--suave); }}

/* Tabla compacta por zona */
.zonas {{ width:100%; border-collapse:collapse; }}
.zonas td {{ padding: .26rem .85rem; border-bottom:1px solid rgba(31,36,46,.7); font: 400 .78rem var(--titulos);
  color: var(--texto); white-space:nowrap; }}
.zonas tr:last-child td {{ border-bottom:none; }}
.zonas td.e {{ font: 400 .7rem var(--mono); color: var(--suave); overflow:hidden; text-overflow:ellipsis; max-width:7rem; }}
.zonas td.a {{ text-align:right; font: 500 .74rem var(--mono); }}
.zonas td.n {{ font: 500 .68rem var(--mono); color: var(--suave); overflow:hidden; text-overflow:ellipsis;
  max-width:14rem; padding-left:.5rem; }}
.zonas td.n.ok {{ color: var(--acento); }}
.zonas td.n.sube {{ color: #F5B83D; }}
.zonas td.n.seg {{ color: #FF8A8E; }}
.zonas .p {{ width:.55rem; height:.55rem; border-radius:50%; display:inline-block; margin-right:.5rem; }}
.zonas .enc td {{ font: 500 .56rem var(--mono); letter-spacing:.14em; color: var(--suave); text-transform:uppercase;
  padding-top:.35rem; padding-bottom:.3rem; }}

/* Popover y botones */
.st-key-panel_zonas [data-testid="stPopover"] button, .st-key-panel_zonas button {{
  font: 500 .64rem var(--mono) !important; letter-spacing:.1em; text-transform:uppercase;
  min-height: 1.7rem !important; padding: 0 .55rem !important;
}}
[data-testid="stPopoverBody"] {{ max-width: 92vw !important; }}
/* Ventana del detalle por zona: ancha, para ver todas las columnas sin desplazar */
[data-testid="stDialog"] > div {{ width: 95vw !important; max-width: 95vw !important; }}
[data-testid="stDialog"] [role="dialog"] {{ width: 100% !important; max-width: 100% !important; }}
[data-testid="stDownloadButton"] button {{ font: 500 .74rem var(--mono); letter-spacing:.04em;
  color: var(--texto) !important; background: var(--panel) !important; border:1px solid var(--borde) !important; }}
[data-testid="stDownloadButton"] button p {{ color: var(--texto) !important; }}
.stButton button {{ font: 500 .74rem var(--mono); letter-spacing:.04em; }}

/* Simulador: controles */
.st-key-panel_sim_ctrl [data-testid="stVerticalBlock"] {{ gap:.35rem !important; }}
.st-key-sim_cuerpo {{ padding: .3rem .85rem .6rem .85rem !important; }}
.sec {{ font: 500 .6rem var(--mono); letter-spacing:.18em; text-transform:uppercase; color: var(--suave); margin:.35rem 0 .1rem 0; }}
.st-key-panel_sim_ctrl [data-testid="stWidgetLabel"] p {{ font: 500 .78rem var(--titulos) !important; }}
.st-key-panel_sim_ctrl .stButton button {{ min-height: 2rem; padding: .2rem .4rem; width:100%; }}
/* Formulario del simulador (punto 32): botón "Aplicar" y aviso de cambios sin aplicar */
.st-key-panel_sim_ctrl [data-testid="stForm"] {{ padding: 0 !important; }}
.st-key-panel_sim_ctrl [data-testid="stFormSubmitButton"] button {{ min-height: 2rem; font: 600 .74rem var(--mono);
  letter-spacing:.06em; }}
.st-key-panel_sim_ctrl [data-testid="stForm"].sin-aplicar [data-testid="stFormSubmitButton"] button {{
  background: var(--ambar) !important; border-color: var(--ambar) !important; color: #111 !important;
  box-shadow: 0 0 10px rgba(236,158,0,.45); }}
.st-key-panel_sim_ctrl [data-testid="stForm"].sin-aplicar [data-testid="stFormSubmitButton"]::after {{
  content: "cambios sin aplicar"; display:block; text-align:center; margin-top:.2rem;
  font: 500 .62rem var(--mono); letter-spacing:.08em; color: var(--ambar); }}
.sim-aplicados {{ display:none; }}
.st-key-panel_sim_ctrl [data-testid="stSliderThumbValue"], .st-key-panel_sim_ctrl [data-testid="stSliderTickBar"] {{ font-family: var(--mono) !important; }}

.pie-app {{ font: 400 .6rem var(--mono); color: var(--suave); letter-spacing:.08em; text-align:right; }}

/* Tablas de datos (detalle por zona) */
[data-testid="stDataFrame"] {{ font-family: var(--mono); }}

/* ---------- Impresión (botón "Informe") ---------- */
@media print {{
  .st-key-barra, .boton-informe {{ display:none !important; }}
  .st-key-panel_mapa, .st-key-panel_curva, .st-key-panel_zonas {{ height:auto !important; }}
  .stApp {{ background-image:none; }}
}}
</style>
"""
