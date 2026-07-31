# INSTRUCTIVO DE DESARROLLO: Módulo de Scraping y Cotización RAG para Ford Taunus

## OBJETIVO DEL PROYECTO
Desarrollar un módulo de extracción de datos (Web Scraping) que consulte la disponibilidad y precios de repuestos para un Ford Taunus modelo 1979 en dos sitios web específicos. Los datos deben guardarse en un archivo JSON unificado. Posteriormente, actualizar la aplicación base en Streamlit (`app.py`) para cruzar la pieza identificada por el modelo de visión (Gemini) con este nuevo catálogo de mercado utilizando coincidencias aproximadas (Fuzzy Matching).

## STACK TECNOLÓGICO REQUERIDO
*   **Lenguaje:** Python 3.10+
*   **Scraping:** `requests`, `beautifulsoup4` (o `playwright` si se requiere renderizado JS).
*   **Coincidencia de Textos:** `thefuzz` (anteriormente fuzzywuzzy) y `python-Levenshtein`.
*   **Interfaz Gráfica:** `streamlit`

---

## FASE 1: Script de Scraping y Consolidación (`scraper_precios.py`)

El script debe estar diseñado para ejecutarse de forma desatendida (headless), ideal para ser programado como un cronjob en un servidor Linux.

### 1. Extracción de Sitios Web
El script debe raspar los siguientes e-commerce:
*   **Proveedor 1 (Juan y Juan):** `https://juanyjuan.com.ar/products/?search=taunus&page=1&ordering=-id` (Debe incluir lógica para iterar la paginación de ser necesario).
*   **Proveedor 2 (Cirigliano Repuestos):** `https://ciriglianorepuestos.com.ar/RR/Resultado.asp?IDModelo=2&DetalleM=TAUNUS&Anio=1979&txtBuscar=`

### 2. Estructura de Datos
Extraer de cada producto listado la siguiente información y normalizarla en una lista de diccionarios:
*   `proveedor`: String ("Juan y Juan" o "Cirigliano Repuestos").
*   `nombre_publicacion`: String con el título del producto.
*   `precio`: String o número con el valor actualizado (o "Consultar" si no está visible).
*   `link`: URL completa y absoluta hacia la publicación del repuesto.

### 3. Guardado y Ejecución
*   Incluir `User-Agent` en las peticiones HTTP y pausas (`time.sleep`) entre peticiones para evitar bloqueos del servidor.
*   Manejar excepciones de red y errores de parseo HTML de forma robusta.
*   Guardar la lista resultante en el archivo local `stock_mercado.json`.

---

## FASE 2: Actualización de la Interfaz (`app.py`)

El agente debe proporcionar el código para actualizar la aplicación existente en Streamlit, integrando la lectura del nuevo JSON y mostrando las ofertas.

### 1. Carga de Datos Dual
*   Cargar en memoria al iniciar la app tanto `catalogo_taunus.json` (el manual de despiece) como `stock_mercado.json`.

### 2. Integración de Fuzzy Matching
*   Una vez que el motor RAG identifica una pieza (por ejemplo, el usuario sube una foto y Gemini determina que es el "Electroventilador" del manual), el sistema debe tomar ese nombre base.
*   Usar la librería `thefuzz` para comparar el nombre de la pieza del manual contra el campo `nombre_publicacion` del archivo `stock_mercado.json`.
*   Filtrar y seleccionar las coincidencias con un score superior al 65-70%.

### 3. Renderizado de Cotizaciones en Streamlit
*   Debajo del bloque donde se muestra la información técnica del manual y la página, agregar un expansor (`st.expander` o columnas) llamado "Disponibilidad en Mercado Actual".
*   Iterar sobre las coincidencias encontradas por `thefuzz` y mostrarlas utilizando componentes visuales limpios (ej. tarjetas o `st.metric`).
*   Incluir botones con formato Markdown (`[Comprar]({link})`) o `st.link_button` que dirijan al usuario directamente a la tienda del repuesto.

## ENTREGABLES ESPERADOS DEL AGENTE LLM
1. El código Python completo para `scraper_precios.py`, incluyendo comentarios para identificar dónde se deben ajustar las clases HTML.
2. El bloque de código Python necesario para integrar la lógica de `thefuzz` y renderizado en el script `app.py` existente.
3. Actualización de dependencias sugeridas (`requirements.txt`).