# Gemelo digital del alumbrado público de Escobar

Autor: Matías La Padula

Proyecto Final de Ingeniería en Informática de la Universidad del Salvador (USAL), 2026.

## Descripción

El proyecto es un gemelo digital del alumbrado público del partido de Escobar, provincia de Buenos Aires. Reproduce la red de luminarias a partir de la cartografía de OpenStreetMap y decide, cada cinco minutos y para cada una de las siete localidades del partido, el nivel de atenuación de las luminarias según el clima observado, el horario astronómico y la categoría de cada vía. Los topes de atenuación siguen la norma EN 13201-2 y, ante baja visibilidad, condiciones climáticas peligrosas o falta de datos, el sistema aplica un protocolo de seguridad que lleva las luminarias al 100 % de su potencia.

Un tablero web muestra el estado de la red en tiempo real, el ahorro energético y las emisiones de CO₂ evitadas, y ofrece un simulador para evaluar el comportamiento del control ante escenarios climáticos definidos por el usuario.

## Tecnologías

El sistema está escrito en Python. Los datos se guardan en Supabase (PostgreSQL); la red vial se obtiene de OpenStreetMap mediante la API Overpass y el clima de OpenWeatherMap. El horario de encendido se calcula con la biblioteca astral y el tablero está construido con Streamlit y Plotly. La línea base de luminosidad nocturna se obtuvo una única vez de imágenes satelitales VIIRS mediante Google Earth Engine.

En la nube, la consulta del clima y el control se ejecutan en GitHub Actions y el tablero se publica en Streamlit Community Cloud.

## Fuentes de datos y licencias

Cartografía © colaboradores de OpenStreetMap (ODbL). Mapa base © CARTO. Factor de emisión de CO₂: Secretaría de Energía de la Nación, «Cálculo del Factor de Emisión de CO2 de la Red Argentina de Energía Eléctrica» (CC BY 4.0). Datos históricos de nubosidad: Open-Meteo (CC BY 4.0). Tipografías Space Grotesk y JetBrains Mono (SIL Open Font License).

Código fuente: © 2026 Matías La Padula. Todos los derechos reservados. Prohibida su reproducción, distribución o uso comercial sin autorización expresa del autor.
