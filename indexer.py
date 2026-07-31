#!/usr/bin/env python3
"""
indexer.py - Script ETL para indexar el Manual de Despiece del Ford Taunus.

Soporta procesar el PDF en bloques (chunks) de páginas, cruzar la información
con la transcripción Markdown y extraer el catálogo JSON utilizando:
1. Groq SDK nativo con manejo inteligente de límites TPM y fallback a llama-3.1-8b-instant
2. Google Gemini API (GEMINI_API_KEY)
"""

import os
import sys
import json
import time
import re
import warnings
import argparse
from pathlib import Path
from typing import List, Dict, Any, Optional

warnings.filterwarnings("ignore")

from dotenv import load_dotenv
from pypdf import PdfReader, PdfWriter

# Cargar variables de entorno desde .env
load_dotenv()

SYSTEM_PROMPT = """Eres un experto en mecánica de autos clásicos, específicamente del Ford Taunus (modelos 1970-1983). Se te adjunta la transcripción de texto e ilustraciones del manual de despiece.
Tu tarea es catalogar TODAS las piezas encontradas en el fragmento.
Devuelve ÚNICAMENTE un arreglo JSON válido con la siguiente estructura por cada pieza:
[
  {
    "codigo": "Número de parte",
    "nombre": "Nombre de la pieza",
    "pagina": "Número de página",
    "descripcion_visual": "Descripción exhaustiva de la geometría, forma, anclajes y aspecto físico para futura comparación fotográfica."
  }
]"""


def detect_input_files(pdf_arg: Optional[str] = None, md_arg: Optional[str] = None):
    base_dir = Path(".")

    pdf_path = None
    if pdf_arg and os.path.exists(pdf_arg):
        pdf_path = Path(pdf_arg)
    elif os.path.exists("manual_taunus.pdf"):
        pdf_path = Path("manual_taunus.pdf")
    else:
        pdfs = list(base_dir.glob("*.pdf"))
        if pdfs:
            pdf_path = pdfs[0]

    md_path = None
    if md_arg and os.path.exists(md_arg):
        md_path = Path(md_arg)
    elif os.path.exists("texto_base.md"):
        md_path = Path("texto_base.md")
    else:
        mds = [f for f in base_dir.glob("*.md") if f.name not in ["README.md", "walkthrough.md", "implementation_plan.md"]]
        if mds:
            md_path = mds[0]

    return pdf_path, md_path


def extract_markdown_section(md_content: str, start_page: int, end_page: int, max_chars: int = 25000) -> str:
    if not md_content:
        return ""

    lines = md_content.splitlines()
    extracted_lines = []
    current_page = None

    page_pattern = re.compile(r'^(?:#+|\*\*|--)?\s*(?:P[aá]gina|Page)\s+(\d+)', re.IGNORECASE)

    for line in lines:
        match = page_pattern.search(line)
        if match:
            current_page = int(match.group(1))

        if current_page is not None:
            if start_page <= current_page <= end_page:
                extracted_lines.append(line)
            elif current_page > end_page:
                break
        else:
            if start_page == 1:
                extracted_lines.append(line)

    result_text = "\n".join(extracted_lines).strip()
    if len(result_text) > max_chars:
        result_text = result_text[:max_chars] + "\n... [Texto truncado por límite de tokens]"

    return result_text if result_text else f"[Texto para páginas {start_page} a {end_page}]"


def split_pdf_into_chunks(pdf_path: Path, chunk_size: int = 5, temp_dir: Path = Path("./temp_chunks")) -> List[Dict[str, Any]]:
    temp_dir.mkdir(parents=True, exist_ok=True)
    reader = PdfReader(str(pdf_path))
    total_pages = len(reader.pages)

    chunks_info = []

    for start_idx in range(0, total_pages, chunk_size):
        end_idx = min(start_idx + chunk_size, total_pages)
        start_page_num = start_idx + 1
        end_page_num = end_idx

        writer = PdfWriter()
        for i in range(start_idx, end_idx):
            writer.add_page(reader.pages[i])

        chunk_filename = temp_dir / f"chunk_{start_page_num:04d}_to_{end_page_num:04d}.pdf"
        with open(chunk_filename, "wb") as f_out:
            writer.write(f_out)

        chunks_info.append({
            "filepath": chunk_filename,
            "start_page": start_page_num,
            "end_page": end_page_num,
            "page_count": end_idx - start_idx
        })

    return chunks_info


def query_groq_with_fallback(groq_key: str, text_content: str) -> Optional[str]:
    """
    Intenta consultar a Groq con llama-3.3-70b-versatile. Si falla por TPM / 413, hace fallback a llama-3.1-8b-instant.
    """
    try:
        from groq import Groq
        client = Groq(api_key=groq_key)
    except ImportError:
        from openai import OpenAI
        client = OpenAI(api_key=groq_key, base_url="https://api.groq.com/openai/v1")

    models_to_try = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]

    for model_name in models_to_try:
        try:
            response = client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"Analiza esta sección del manual de Taunus y genera el arreglo JSON de piezas:\n\n{text_content}"}
                ],
                temperature=0.2,
                response_format={"type": "json_object"}
            )
            return response.choices[0].message.content
        except Exception as e:
            error_str = str(e)
            if ("413" in error_str or "Limit" in error_str or "rate_limit" in error_str) and model_name != models_to_try[-1]:
                print(f"   ⚠️ Límite alcanzado en {model_name}. Reintentando automáticamente con modelo liviano ({models_to_try[-1]})...")
                time.sleep(3)
                continue
            elif "429" in error_str or "TPM" in error_str:
                print("   ⏳ Límite de cuota TPM. Esperando 12 segundos antes de reintentar...")
                time.sleep(12)
                try:
                    response = client.chat.completions.create(
                        model="llama-3.1-8b-instant",
                        messages=[
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": f"Analiza esta sección del manual de Taunus y genera el arreglo JSON de piezas:\n\n{text_content}"}
                        ],
                        temperature=0.2,
                        response_format={"type": "json_object"}
                    )
                    return response.choices[0].message.content
                except Exception as ex2:
                    print(f"   ❌ Error reintentando Groq: {ex2}")
                    return None
            else:
                print(f"   ❌ Error en llamada a Groq ({model_name}): {e}")
                return None
    return None


def run_indexer(pdf_file: Optional[str] = None,
                md_file: Optional[str] = None,
                output_json: str = "catalogo_taunus.json",
                chunk_size: int = 5,
                provider: str = "auto",
                sleep_between_chunks: float = 3.0):
    groq_key = os.getenv("GROQ_API_KEY")
    gemini_key = os.getenv("GEMINI_API_KEY")

    selected_provider = provider.lower()
    if selected_provider == "auto":
        if groq_key:
            selected_provider = "groq"
        elif gemini_key:
            selected_provider = "gemini"
        else:
            print("❌ ERROR: No se encontró GROQ_API_KEY ni GEMINI_API_KEY válidas en tu archivo .env")
            sys.exit(1)

    print(f"🤖 Proveedor de IA seleccionado: {selected_provider.upper()}")

    pdf_path, md_path = detect_input_files(pdf_file, md_file)
    if not pdf_path or not pdf_path.exists():
        print("❌ ERROR: No se encontró el archivo PDF del manual.")
        sys.exit(1)

    print(f"📄 PDF identificado: {pdf_path}")

    md_content = ""
    if md_path and md_path.exists():
        print(f"📝 Markdown identificado: {md_path}")
        with open(md_path, "r", encoding="utf-8", errors="ignore") as f:
            md_content = f.read()

    print(f"✂️ Dividiendo PDF en bloques optimizados de {chunk_size} páginas para respetar límites TPM...")
    temp_dir = Path("./temp_chunks")
    chunks = split_pdf_into_chunks(pdf_path, chunk_size=chunk_size, temp_dir=temp_dir)
    print(f"✅ Se generaron {len(chunks)} bloques.")

    catalogo_piezas = []
    output_path = Path(output_json)
    if output_path.exists():
        try:
            with open(output_path, "r", encoding="utf-8") as f:
                catalogo_piezas = json.load(f)
            print(f"📦 Catálogo previo cargado con {len(catalogo_piezas)} piezas catalogadas.")
        except Exception:
            catalogo_piezas = []

    for idx, chunk in enumerate(chunks, start=1):
        print(f"\n🔄 [Bloque {idx}/{len(chunks)}] Páginas {chunk['start_page']} a {chunk['end_page']}...")
        chunk_pdf_file = chunk["filepath"]
        text_context = extract_markdown_section(md_content, chunk['start_page'], chunk['end_page'])

        raw_response = None

        if selected_provider == "groq":
            print("   ⚡ Procesando con Groq...")
            raw_response = query_groq_with_fallback(groq_key, text_context)
        else:
            import google.generativeai as genai
            print("   🧠 Procesando con Gemini...")
            genai.configure(api_key=gemini_key)
            uploaded_file = None
            try:
                uploaded_file = genai.upload_file(path=str(chunk_pdf_file))
                model = genai.GenerativeModel("gemini-1.5-pro", system_instruction=SYSTEM_PROMPT)
                config = genai.GenerationConfig(response_mime_type="application/json")
                raw_response = model.generate_content([uploaded_file, f"\n--- TEXTO ---\n{text_context}\n\nExtrae JSON piezas."], generation_config=config).text
            except Exception as e:
                print(f"   ❌ Error con la API de Gemini: {e}")
                break
            finally:
                if uploaded_file:
                    try:
                        genai.delete_file(uploaded_file.name)
                    except Exception:
                        pass

        if raw_response:
            try:
                clean_json = raw_response.strip()
                if clean_json.startswith("```json"):
                    clean_json = clean_json[7:]
                if clean_json.startswith("```"):
                    clean_json = clean_json[3:]
                if clean_json.endswith("```"):
                    clean_json = clean_json[:-3]

                data = json.loads(clean_json.strip())
                if isinstance(data, list):
                    catalogo_piezas.extend(data)
                    print(f"   ✨ Se agregaron {len(data)} piezas.")
                elif isinstance(data, dict):
                    items = data.get("piezas", data.get("items", [data]))
                    if isinstance(items, list):
                        catalogo_piezas.extend(items)
                        print(f"   ✨ Se agregaron {len(items)} piezas.")
            except Exception as e:
                print(f"   ⚠️ Error al parsear JSON devuelto: {e}")

        with open(output_path, "w", encoding="utf-8") as f_out:
            json.dump(catalogo_piezas, f_out, ensure_ascii=False, indent=2)
        print(f"   💾 Guardado en '{output_path.name}' (Total acumulado: {len(catalogo_piezas)} piezas).")

        if chunk_pdf_file.exists():
            try:
                os.remove(chunk_pdf_file)
            except Exception:
                pass

        time.sleep(sleep_between_chunks)

    try:
        temp_dir.rmdir()
    except Exception:
        pass

    print(f"\n🎉 Indexación completada: {len(catalogo_piezas)} piezas catalogadas en '{output_path}'.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Script ETL de indexación para manual Ford Taunus")
    parser.add_argument("--pdf", type=str, default=None)
    parser.add_argument("--md", type=str, default=None)
    parser.add_argument("--output", type=str, default="catalogo_taunus.json")
    parser.add_argument("--chunk-size", type=int, default=5)
    parser.add_argument("--provider", type=str, default="auto", choices=["auto", "groq", "gemini"])

    args = parser.parse_args()

    run_indexer(
        pdf_file=args.pdf,
        md_file=args.md,
        output_json=args.output,
        chunk_size=args.chunk_size,
        provider=args.provider
    )
