import io

from PIL import Image

from Backend.store import archive, job, path, tx


def test_images(home):
    with tx() as c:
        for fmt in ("PNG", "JPEG"):
            img = io.BytesIO()
            Image.new("RGB", (300, 150), "white").save(img, format=fmt)
            result = archive(c, "scan." + fmt.lower(), img.getvalue())
            rel = job(c, result["job"])["inputs"][0]
            original = path(rel)
            assert original.read_bytes() == img.getvalue()
            assert (original.parent / "1.png").exists()
            assert archive(c, "same." + fmt.lower(), img.getvalue())["duplicate"]
