import base64
import unittest
from io import BytesIO

from PIL import Image

from context_builder import build_catalog_context
from media_utils import image_to_base64_data_url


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


if __name__ == "__main__":
    unittest.main()
