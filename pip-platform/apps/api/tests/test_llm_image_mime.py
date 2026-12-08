from pip_api.adapters import llm as llm_mod


def test_image_media_type_matches_actual_image_bytes():
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    jpeg_bytes = b"\xff\xd8\xff" + b"\x00" * 16

    assert llm_mod._image_media_type(png_bytes) == "image/png"
    assert llm_mod._image_media_type(jpeg_bytes) == "image/jpeg"
