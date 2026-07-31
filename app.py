#!/usr/bin/env python3
"""
app.py - Interfaz Gráfica y Motor de Consulta (RAG Multimodal) en Streamlit.

Integra:
1. Búsqueda visual mediante carga de archivo O foto en vivo tomada con la cámara del celular (`st.camera_input`)
2. Catálogo Técnico de Piezas (`catalogo_taunus.json`)
3. Manual de Taller y Despiece en Texto Markdown (`ilide_info_ford_taunus_2_0_2_3_manual_de_taller_y_despiece_pr_e.ocr.md`)
4. Cotizaciones y Stock de Mercado Real (`stock_mercado.json`) con Fuzzy Matching (`thefuzz`)
5. Motores de IA: Groq (Qwen Vision / Llama 3.3 70B) & Gemini 1.5
"""

import os
import sys
import json
import re
import base64
import subprocess
import tempfile
import warnings
from pathlib import Path
from PIL import Image

warnings.filterwarnings("ignore")

import streamlit as st
from dotenv import load_dotenv
from thefuzz import fuzz
from context_builder import build_catalog_context
from media_utils import image_to_base64_data_url
from rag_prompts import GROUNDED_CHAT_SYSTEM_INSTRUCTION, build_grounded_rag_prompt

# Cargar variables de entorno (.env)
load_dotenv()

GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.6-27b")
GROQ_CHAT_MODEL = os.getenv("GROQ_CHAT_MODEL", "llama-3.3-70b-versatile")


def asset_data_url(asset_path: str) -> str:
    path = Path(asset_path)
    if not path.exists():
        return ""

    suffix = path.suffix.lower()
    mime_type = {
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".gif": "image/gif",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(suffix, "application/octet-stream")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"

# Configuración de página de Streamlit
st.set_page_config(
    page_title="Ford Taunus - Manual RAG & Cotizador de Repuestos",
    page_icon="🚗",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Estilos CSS personalizados para estética premium automotriz
st.markdown("""
<style>
    :root {
        --ford-blue: #003478;
        --ford-blue-2: #0055a5;
        --ford-sky: #d7ebff;
        --ford-ink: #10233f;
        --ford-line: #c5d7ed;
        --gt-red: #b4161b;
        --surface: #ffffff;
        --surface-soft: #f4f8fd;
    }
    .stApp {
        background:
            linear-gradient(180deg, rgba(215, 235, 255, 0.74) 0%, rgba(255, 255, 255, 0) 260px),
            #ffffff;
        color: var(--ford-ink);
    }
    .main {
        background-color: transparent;
    }
    .stAppHeader {
        background-color: rgba(255, 255, 255, 0.92);
        border-bottom: 1px solid rgba(0, 52, 120, 0.12);
    }
    .header-card {
        background:
            linear-gradient(135deg, rgba(255, 255, 255, 0.98) 0%, rgba(215, 235, 255, 0.92) 100%);
        padding: 22px 24px;
        border-radius: 8px;
        border: 1px solid var(--ford-line);
        border-left: 8px solid var(--ford-blue);
        margin-bottom: 24px;
        box-shadow: 0 14px 30px -24px rgba(0, 52, 120, 0.75);
    }
    .brand-strip {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 22px;
        margin-bottom: 18px;
        padding-bottom: 14px;
        border-bottom: 1px solid rgba(0, 52, 120, 0.14);
    }
    .brand-strip img {
        display: block;
        object-fit: contain;
        filter: drop-shadow(0 6px 10px rgba(0, 52, 120, 0.12));
    }
    .brand-ford {
        width: min(210px, 34vw);
        height: 58px;
    }
    .brand-taunus {
        width: min(230px, 36vw);
        height: 72px;
    }
    .brand-gt {
        width: min(96px, 18vw);
        height: 70px;
    }
    .header-copy {
        display: grid;
        gap: 6px;
    }
    .header-title {
        color: var(--ford-blue);
        font-size: 2.2rem;
        font-weight: 700;
        margin: 0;
        display: flex;
        align-items: center;
        gap: 12px;
    }
    .header-subtitle {
        color: #36536f;
        font-size: 1.05rem;
        margin-top: 6px;
    }
    .market-card {
        background-color: var(--surface);
        border: 1px solid var(--ford-line);
        border-left: 4px solid var(--ford-blue-2);
        border-radius: 8px;
        padding: 14px;
        margin-bottom: 10px;
        box-shadow: 0 8px 24px -22px rgba(0, 52, 120, 0.8);
    }
    .market-title {
        color: var(--ford-ink);
        font-weight: 600;
        font-size: 1rem;
        margin-bottom: 4px;
    }
    .market-price {
        color: var(--gt-red);
        font-weight: 700;
        font-size: 1.15rem;
    }
    .provider-badge {
        background-color: var(--ford-blue);
        color: #ffffff;
        padding: 2px 8px;
        border-radius: 6px;
        font-size: 0.8rem;
        font-weight: 600;
    }
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, var(--ford-blue) 0%, #022458 100%);
    }
    section[data-testid="stSidebar"] * {
        color: #ffffff;
    }
    input,
    textarea,
    [contenteditable="true"],
    div[data-baseweb="input"] input,
    div[data-baseweb="textarea"] textarea,
    div[data-testid="stChatInput"] textarea,
    section[data-testid="stSidebar"] input,
    section[data-testid="stSidebar"] textarea {
        background-color: #ffffff !important;
        color: var(--ford-ink);
    }
    input::placeholder,
    textarea::placeholder,
    div[data-testid="stChatInput"] textarea::placeholder {
        color: #60758f !important;
        opacity: 1;
    }
    div[data-baseweb="input"],
    div[data-baseweb="textarea"],
    div[data-testid="stChatInput"] {
        background-color: #ffffff !important;
        color: var(--ford-ink) !important;
        border-color: var(--ford-line) !important;
    }
    div[data-testid="stChatMessage"] {
        background-color: #ffffff !important;
        border: 1px solid var(--ford-line);
        border-radius: 8px;
        color: var(--ford-ink) !important;
        box-shadow: 0 8px 24px -24px rgba(0, 52, 120, 0.8);
    }
    div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"],
    div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] * {
        color: var(--ford-ink) !important;
    }
    div[data-testid="stChatMessage"]:has(svg) {
        background-color: var(--surface-soft) !important;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 12px;
    }
    .stTabs [data-baseweb="tab"] {
        height: 50px;
        background-color: var(--surface-soft);
        border: 1px solid var(--ford-line);
        border-radius: 8px;
        color: var(--ford-blue);
        padding: 0 20px;
        font-weight: 600;
    }
    .stTabs [aria-selected="true"] {
        background-color: var(--ford-blue) !important;
        color: #ffffff !important;
    }
    .stButton > button,
    .stDownloadButton > button,
    a[data-testid="stLinkButton"] {
        border-radius: 8px;
        border: 1px solid var(--ford-blue-2);
        color: var(--ford-blue);
        font-weight: 700;
    }
    .stButton > button[kind="primary"] {
        background: var(--ford-blue);
        border-color: var(--ford-blue);
        color: #ffffff;
    }
    @media (max-width: 720px) {
        .brand-strip {
            align-items: flex-start;
            flex-wrap: wrap;
        }
        .header-title {
            font-size: 1.65rem;
            line-height: 1.15;
        }
        .brand-ford {
            width: 160px;
        }
        .brand-taunus {
            width: 180px;
        }
        .brand-gt {
            width: 72px;
        }
    }
</style>
""", unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def load_catalog(catalog_path: str = "catalogo_taunus.json"):
    if not os.path.exists(catalog_path):
        return None
    try:
        with open(catalog_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        st.error(f"Error al leer el catálogo JSON: {e}")
        return None


@st.cache_data(show_spinner=False)
def load_markdown_manual(md_path: str = None):
    base_dir = Path(".")
    target_path = None

    if md_path and os.path.exists(md_path):
        target_path = Path(md_path)
    elif os.path.exists("ilide_info_ford_taunus_2_0_2_3_manual_de_taller_y_despiece_pr_e.ocr.md"):
        target_path = Path("ilide_info_ford_taunus_2_0_2_3_manual_de_taller_y_despiece_pr_e.ocr.md")
    elif os.path.exists("texto_base.md"):
        target_path = Path("texto_base.md")
    else:
        mds = [f for f in base_dir.glob("*.md") if f.name not in ["README.md", "walkthrough.md", "implementation_plan.md", "instrucciones scraper.md"]]
        if mds:
            target_path = mds[0]

    if target_path and target_path.exists():
        try:
            with open(target_path, "r", encoding="utf-8", errors="ignore") as f:
                return target_path.name, f.read()
        except Exception as e:
            st.error(f"Error leyendo {target_path}: {e}")
            return None, ""
    return None, ""


@st.cache_data(show_spinner=False)
def load_market_stock(stock_path: str = "stock_mercado.json"):
    if not os.path.exists(stock_path):
        return None
    try:
        with open(stock_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        st.error(f"Error al leer stock_mercado.json: {e}")
        return None


def search_market_matches(part_name: str, stock_data: list, threshold: int = 55, limit: int = 6):
    if not stock_data or not part_name:
        return []

    clean_query = part_name.lower().replace("ford", "").replace("taunus", "").strip()

    matches = []
    for item in stock_data:
        title = item.get("nombre_publicacion", "")
        score = fuzz.token_set_ratio(clean_query, title.lower())
        if score >= threshold:
            item_copy = dict(item)
            item_copy["score"] = score
            matches.append(item_copy)

    matches.sort(key=lambda x: x["score"], reverse=True)
    return matches[:limit]


def retrieve_relevant_markdown_sections(query: str, md_text: str, max_chars: int = 6000) -> str:
    if not md_text or not query:
        return ""

    terms = [t.lower() for t in re.findall(r'\w+', query) if len(t) > 3 and t.lower() not in ["ford", "taunus", "como", "para", "donde"]]
    if not terms:
        terms = [query.lower()]

    sections = re.split(r'(?=\n##?\s+P[aá]gina|\n#\s+)', md_text)
    scored_sections = []

    for sec in sections:
        sec_lower = sec.lower()
        score = sum(sec_lower.count(term) for term in terms)
        if score > 0:
            scored_sections.append((score, sec.strip()))

    scored_sections.sort(key=lambda x: x[0], reverse=True)
    selected_texts = [sec for _, sec in scored_sections[:3]]

    result = "\n\n---\n\n".join(selected_texts)
    if len(result) > max_chars:
        result = result[:max_chars] + "\n... [Texto adicional omitido por longitud]"

    return result


def get_groq_client(api_key: str):
    try:
        from groq import Groq
        return Groq(api_key=api_key)
    except ImportError:
        from openai import OpenAI
        return OpenAI(api_key=api_key, base_url="https://api.groq.com/openai/v1")


def main():
    ford_logo = asset_data_url("Ford_logo_flat.svg")
    taunus_logo = asset_data_url("logo_taunus.gif")
    gt_logo = asset_data_url("logo_gt.png")
    st.markdown("""
    <div class="header-card">
        <div class="brand-strip">
            <img class="brand-ford" src="{ford_logo}" alt="Ford">
            <img class="brand-taunus" src="{taunus_logo}" alt="Taunus">
            <img class="brand-gt" src="{gt_logo}" alt="GT">
        </div>
        <div class="header-copy">
            <div class="header-title">Manual RAG Multimodal & Cotizador Ford Taunus</div>
            <div class="header-subtitle">Base técnica unificada con manual OCR, catálogo de piezas y cotizaciones de mercado.</div>
        </div>
    </div>
    """.format(ford_logo=ford_logo, taunus_logo=taunus_logo, gt_logo=gt_logo), unsafe_allow_html=True)

    # Sidebar: Configuración de IA y Carga de Bases
    with st.sidebar:
        st.header("⚙️ Motor de IA")
        provider = st.radio(
            "Selecciona el Proveedor:",
            options=["Groq (Ultra Veloz / Recomendado)", "Google Gemini"],
            index=0
        )

        st.markdown("---")

        if "Groq" in provider:
            groq_env = os.getenv("GROQ_API_KEY", "")
            if groq_env:
                st.success("🔑 GROQ_API_KEY activa")
                active_key = groq_env
            else:
                user_key = st.text_input("Ingresa tu Groq API Key (gsk_...):", type="password", key="groq_key")
                active_key = user_key if user_key else ""
            engine_type = "groq"
        else:
            gemini_env = os.getenv("GEMINI_API_KEY", "")
            if gemini_env:
                st.success("🔑 GEMINI_API_KEY activa")
                active_key = gemini_env
            else:
                user_key = st.text_input("Ingresa tu Gemini API Key:", type="password", key="gemini_key")
                active_key = user_key if user_key else ""
            engine_type = "gemini"

        st.markdown("---")
        st.header("📦 Bases de Datos")

        md_name, md_text = load_markdown_manual()
        if md_text:
            st.success(f"📝 Manual OCR (`{md_name}`): **{len(md_text)//1024} KB**")
        else:
            st.warning("⚠️ No se encontró archivo Markdown OCR")

        catalog_file = st.text_input("Catálogo Piezas (JSON):", value="catalogo_taunus.json")
        catalog_data = load_catalog(catalog_file)
        if catalog_data:
            st.success(f"📘 Catálogo JSON: **{len(catalog_data)} piezas**")
        else:
            st.warning(f"⚠️ No se encontró '{catalog_file}'")

        stock_file = st.text_input("Stock Mercado (JSON):", value="stock_mercado.json")
        stock_data = load_market_stock(stock_file)
        if stock_data:
            st.success(f"🛒 Mercado: **{len(stock_data)} ofertas**")
        else:
            st.warning(f"⚠️ No se encontró '{stock_file}'")

        if st.button("🔄 Actualizar Precios (Scraper)", help="Ejecuta scraper_precios.py para obtener precios en internet"):
            with st.spinner("🕷️ Ejecutando scraper_precios.py..."):
                try:
                    res = subprocess.run([sys.executable, "scraper_precios.py"], capture_output=True, text=True, timeout=120)
                    if res.returncode == 0:
                        st.cache_data.clear()
                        st.success("✅ ¡Precios de mercado actualizados exitosamente!")
                        st.rerun()
                    else:
                        st.error(f"Error al ejecutar scraper: {res.stderr[:200]}")
                except Exception as ex:
                    st.error(f"Excepción al ejecutar scraper: {ex}")

    if not active_key:
        st.info("👈 Por favor, ingresa tu **API Key** en la barra lateral para continuar.")
        return

    tab1, tab2, tab3 = st.tabs(["📷 Búsqueda Visual por Foto / Cámara", "💬 Consultas al Manual (Chatbot RAG)", "🛒 Buscador de Ofertas en Mercado"])

    # -------------------------------------------------------------------
    # PESTAÑA 1: Búsqueda Visual (Galería o Cámara en Vivo)
    # -------------------------------------------------------------------
    with tab1:
        st.subheader("🔍 Identificación Visual y Cotización de Repuestos")
        st.markdown("Toma una foto en directo desde tu teléfono o sube una imagen de la galería de tu celular.")

        input_mode = st.radio("Método de captura:", ["📸 Usar Cámara del Celular / Laptop", "📁 Cargar Archivo de Galería"], horizontal=True)

        image_input = None
        if "Cámara" in input_mode:
            image_input = st.camera_input("Toma la foto del repuesto físico:")
        else:
            image_input = st.file_uploader("Sube la foto del repuesto:", type=["jpg", "jpeg", "png", "webp"])

        col1, col2 = st.columns([1, 1])

        if image_input is not None:
            image = Image.open(image_input)
            with col1:
                st.image(image, caption="Fotografía a analizar", use_column_width=True)

            with col2:
                if st.button("🔎 Analizar e Identificar Pieza", type="primary", use_container_width=True):
                    with st.spinner("🧠 Analizando geometría física con IA..."):
                        try:
                            catalog_context_str = build_catalog_context(
                                catalog_data,
                                "repuesto pieza componente ford taunus",
                                limit=30,
                                max_chars=6_000,
                            )
                            system_prompt_vision = "Eres un experto mecánico. Compara la foto con la base del Ford Taunus. Identifica código, nombre exacto de la pieza, página del manual y responde con la estructura requerida."

                            prompt_text = f"""Índice compacto de piezas Taunus:
```text
{catalog_context_str}
```

Analiza la imagen adjunta y responde indicando:
1. Nombre exacto de la pieza.
2. Código de parte.
3. Página del manual.
4. Explicación de coincidencia física.
"""

                            if engine_type == "groq":
                                client = get_groq_client(active_key)
                                data_url = image_to_base64_data_url(image)
                                response = client.chat.completions.create(
                                    model=GROQ_VISION_MODEL,
                                    messages=[
                                        {"role": "system", "content": system_prompt_vision},
                                        {
                                            "role": "user",
                                            "content": [
                                                {"type": "text", "text": prompt_text},
                                                {"type": "image_url", "image_url": {"url": data_url}}
                                            ]
                                        }
                                    ],
                                    temperature=0.2
                                )
                                result_text = response.choices[0].message.content
                            else:
                                import google.generativeai as genai
                                genai.configure(api_key=active_key)
                                with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp:
                                    image.convert("RGB").save(tmp.name, format="JPEG")
                                    tmp_path = tmp.name

                                uploaded_ref = genai.upload_file(path=tmp_path)
                                model = genai.GenerativeModel("gemini-1.5-flash", system_instruction=system_prompt_vision)
                                response = model.generate_content([uploaded_ref, prompt_text])
                                result_text = response.text
                                try:
                                    genai.delete_file(uploaded_ref.name)
                                    os.remove(tmp_path)
                                except Exception:
                                    pass

                            st.success("🎯 ¡Pieza Identificada en el Manual!")
                            st.markdown(result_text)

                            if stock_data:
                                st.markdown("---")
                                st.subheader("🛒 Disponibilidad y Cotizaciones en Mercado Actual")
                                search_term = result_text.splitlines()[0] if result_text else ""
                                market_matches = search_market_matches(search_term, stock_data, threshold=50, limit=5)

                                if market_matches:
                                    for item in market_matches:
                                        col_a, col_b = st.columns([3, 1])
                                        with col_a:
                                            st.markdown(f"**{item['nombre_publicacion']}**")
                                            st.markdown(f"<span class='provider-badge'>{item['proveedor']}</span> - Coincidencia: **{item['score']}%**", unsafe_allow_html=True)
                                        with col_b:
                                            st.markdown(f"<div class='market-price'>{item['precio']}</div>", unsafe_allow_html=True)
                                            if item.get("link"):
                                                st.link_button("🛒 Ver Oferta", item["link"], use_container_width=True)
                                else:
                                    st.info("ℹ️ No se encontraron ofertas exactas en el mercado actual para esta pieza.")

                        except Exception as err:
                            st.error(f"❌ Error durante el análisis: {err}")

    # -------------------------------------------------------------------
    # PESTAÑA 2: Chatbot Técnico RAG
    # -------------------------------------------------------------------
    with tab2:
        st.subheader("💬 Consultas Técnicas al Manual (RAG Multimodal)")
        st.markdown("Pregunta sobre procedimientos de taller, desarme, regulaciones (luz de válvulas, encendido, torques) o piezas del Taunus.")

        if "messages" not in st.session_state:
            st.session_state.messages = [
                {
                    "role": "assistant",
                    "content": "¡Hola! Soy tu asistente mecánico para el Ford Taunus. Dispongo del manual de despiece en JSON y de la transcripción técnica completa del manual de taller en Markdown. ¿Qué consulta tienes?"
                }
            ]

        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        if user_query := st.chat_input("Escribe tu pregunta (ej: ¿Cómo regular el distribuidor o luz de válvulas?)..."):
            st.session_state.messages.append({"role": "user", "content": user_query})
            with st.chat_message("user"):
                st.markdown(user_query)

            with st.chat_message("assistant"):
                with st.spinner("Buscando en el manual OCR y catálogo técnico..."):
                    try:
                        relevant_md_sections = retrieve_relevant_markdown_sections(user_query, md_text) if md_text else ""
                        catalog_context_str = build_catalog_context(
                            catalog_data,
                            user_query,
                            limit=35,
                            max_chars=8_000,
                        )

                        if not relevant_md_sections.strip():
                            answer = "No encontré esa información en el manual cargado. Probá reformular la consulta con términos del manual o una pieza específica."
                        else:
                            rag_prompt = build_grounded_rag_prompt(
                                relevant_md_sections,
                                catalog_context_str,
                                user_query,
                            )

                            if engine_type == "groq":
                                client = get_groq_client(active_key)
                                response = client.chat.completions.create(
                                    model=GROQ_CHAT_MODEL,
                                    messages=[
                                        {"role": "system", "content": GROUNDED_CHAT_SYSTEM_INSTRUCTION},
                                        {"role": "user", "content": rag_prompt}
                                    ],
                                    temperature=0.1
                                )
                                answer = response.choices[0].message.content
                            else:
                                import google.generativeai as genai
                                genai.configure(api_key=active_key)
                                model = genai.GenerativeModel("gemini-1.5-flash", system_instruction=GROUNDED_CHAT_SYSTEM_INSTRUCTION)
                                answer = model.generate_content(rag_prompt).text

                        st.markdown(answer)
                        st.session_state.messages.append({"role": "assistant", "content": answer})

                        if stock_data:
                            matches = search_market_matches(user_query, stock_data, threshold=55, limit=3)
                            if matches:
                                with st.expander("🛒 Cotizaciones Relacionadas en Mercado", expanded=True):
                                    for item in matches:
                                        c1, c2 = st.columns([3, 1])
                                        with c1:
                                            st.write(f"**{item['nombre_publicacion']}** ({item['proveedor']})")
                                        with c2:
                                            st.write(f"**{item['precio']}**")
                                            if item.get("link"):
                                                st.link_button("Ir a Tienda", item["link"])

                    except Exception as err:
                        error_msg = f"❌ Error: {err}"
                        st.error(error_msg)
                        st.session_state.messages.append({"role": "assistant", "content": error_msg})

    # -------------------------------------------------------------------
    # PESTAÑA 3: Buscador de Ofertas Mercado
    # -------------------------------------------------------------------
    with tab3:
        st.subheader("🛒 Buscador Directo en Stock de Mercado")
        st.markdown("Consulta y filtra precios de repuestos extraídos por el scraper en tiendas online (`stock_mercado.json`).")

        if not stock_data:
            st.info("ℹ️ No se ha cargado `stock_mercado.json`. Haz clic en '🔄 Actualizar Precios (Scraper)' en la barra lateral.")
        else:
            query = st.text_input("Buscar repuesto en tiendas (ej: Junta, Termostato, Cable, Emblema):", value="Termostato")

            col_p, col_f = st.columns([1, 2])
            with col_p:
                prov_filter = st.selectbox("Proveedor:", options=["Todos", "Juan y Juan", "Cirigliano Repuestos"])

            results = search_market_matches(query, stock_data, threshold=40, limit=20) if query else stock_data[:20]

            if prov_filter != "Todos":
                results = [r for r in results if r.get("proveedor") == prov_filter]

            st.write(f"Mostrando **{len(results)}** repuestos:")

            for prod in results:
                st.markdown(f"""
                <div class="market-card">
                    <div class="market-title">{prod['nombre_publicacion']}</div>
                    <div><span class="provider-badge">{prod['proveedor']}</span> | Precio: <span class="market-price">{prod['precio']}</span></div>
                </div>
                """, unsafe_allow_html=True)
                if prod.get("link"):
                    st.link_button("🛒 Ver en Tienda", prod["link"])
                st.markdown("---")


if __name__ == "__main__":
    main()
