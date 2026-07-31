import base64
import unittest
from io import BytesIO

from PIL import Image

from context_builder import build_catalog_context
from media_utils import image_to_base64_data_url
from rag_prompts import GROUNDED_CHAT_SYSTEM_INSTRUCTION, build_grounded_rag_prompt


class CatalogContextTests(unittest.TestCase):
    def test_limits_catalog_context_when_catalog_is_large(self) -> None:
        catalog = [
            {
                "codigo": f"C{i}",
                "nombre": f"Junta tapa valvulas {i}",
                "pagina": str(i),
                "descripcion_visual": "pieza de sellado del motor " * 25,
            }
            for i in range(2408)
        ]

        result = build_catalog_context(catalog, "junta tapa valvulas", max_chars=6_000)

        self.assertLessEqual(len(result), 6_000)
        self.assertIn("C0", result)


class ImageEncodingTests(unittest.TestCase):
    def test_resizes_large_photo_before_encoding(self) -> None:
        image = Image.new("RGB", (3_000, 2_000), color="white")

        result = image_to_base64_data_url(image, max_side=1_024, quality=70)
        encoded_payload = result.split(",", 1)[1]
        decoded = BytesIO(base64.b64decode(encoded_payload))
        resized_image = Image.open(decoded)

        self.assertLessEqual(max(resized_image.size), 1_024)
        self.assertTrue(result.startswith("data:image/jpeg;base64,"))


class GroundedPromptTests(unittest.TestCase):
    def test_system_instruction_forbids_answering_without_manual_context(self) -> None:
        self.assertIn("SOLO", GROUNDED_CHAT_SYSTEM_INSTRUCTION)
        self.assertIn("No encontré esa información en el manual cargado.", GROUNDED_CHAT_SYSTEM_INSTRUCTION)
        self.assertIn("No completes datos con conocimiento general", GROUNDED_CHAT_SYSTEM_INSTRUCTION)

    def test_prompt_labels_manual_context_as_source(self) -> None:
        result = build_grounded_rag_prompt("Página 10: torque 4 kgm", "9.70 | Junta", "torque")

        self.assertIn("--- CONTEXTO DEL MANUAL ---", result)
        self.assertIn("Página 10: torque 4 kgm", result)
        self.assertIn("solo con base en el contexto anterior", result)


if __name__ == "__main__":
    unittest.main()
