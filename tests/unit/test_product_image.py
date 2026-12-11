from uuid import uuid4

import pytest
from sqlalchemy import CheckConstraint

from app.domain.product import PackagingType
from app.domain.product_image import (
    CameraPreset,
    DraftStatus,
    ImageArtifact,
    InvalidProductImageError,
    ProductImage,
    build_product_image_keys,
)
from app.models.product_image_draft import ProductImageDraft
from app.services.image_generation.prompts import (
    CAMERA_PRESET_PROMPTS,
    DEFAULT_MATERIAL_HINT,
    PACKAGING_MATERIAL_HINTS,
    build_generation_prompt,
    get_material_hint,
)


def _make_product_image(
    *,
    is_primary: bool = True,
    has_transparency: bool = True,
    original_mime_type: str = "image/png",
    alt_text: str | None = "Botella de Inca Kola de 500 ml",
    display_order: int = 0,
) -> ProductImage:
    product_id = uuid4()
    image_id = uuid4()
    ext = "png" if original_mime_type == "image/png" else "jpg"
    original_key, webp_key, thumb_key = build_product_image_keys(
        product_id=product_id,
        image_id=image_id,
        original_extension=ext,
    )
    return ProductImage(
        id=image_id,
        product_id=product_id,
        is_primary=is_primary,
        display_order=display_order,
        alt_text=alt_text,
        has_transparency=has_transparency,
        original_mime_type=original_mime_type,
        original=ImageArtifact(
            object_key=original_key,
            width=1600,
            height=1600,
            size_bytes=420_000,
        ),
        webp=ImageArtifact(
            object_key=webp_key,
            width=1200,
            height=1200,
            size_bytes=85_000,
        ),
        thumb=ImageArtifact(
            object_key=thumb_key,
            width=400,
            height=400,
            size_bytes=18_000,
        ),
    )


def test_build_product_image_keys_normalizes_extension() -> None:
    product_id = uuid4()
    image_id = uuid4()

    original_key, webp_key, thumb_key = build_product_image_keys(
        product_id, image_id, ".PNG"
    )

    assert original_key == f"products/{product_id}/{image_id}/original.png"
    assert webp_key == f"products/{product_id}/{image_id}/web.webp"
    assert thumb_key == f"products/{product_id}/{image_id}/thumb.webp"


def test_primary_image_does_not_require_transparency() -> None:
    image = _make_product_image(
        is_primary=True,
        has_transparency=False,
        original_mime_type="image/jpeg",
    )

    assert image.is_primary is True
    assert image.has_transparency is False
    assert image.original_mime_type == "image/jpeg"


def test_image_artifact_rejects_absolute_url() -> None:
    with pytest.raises(InvalidProductImageError):
        ImageArtifact(
            object_key="https://cdn.example.com/products/1/web.webp",
            width=1200,
            height=1200,
            size_bytes=50_000,
        )


def test_image_artifact_rejects_non_positive_dimensions() -> None:
    with pytest.raises(InvalidProductImageError):
        ImageArtifact(
            object_key="products/1/2/web.webp",
            width=0,
            height=1200,
            size_bytes=50_000,
        )


def test_product_image_rejects_unsupported_mime_type() -> None:
    with pytest.raises(InvalidProductImageError):
        _make_product_image(original_mime_type="image/gif")


def test_product_image_rejects_duplicate_object_keys() -> None:
    product_id = uuid4()
    duplicate_key = f"products/{product_id}/{uuid4()}/web.webp"

    with pytest.raises(InvalidProductImageError):
        ProductImage(
            product_id=product_id,
            original_mime_type="image/png",
            original=ImageArtifact(duplicate_key, 1000, 1000, 100_000),
            webp=ImageArtifact(duplicate_key, 1000, 1000, 50_000),
            thumb=ImageArtifact(
                f"products/{product_id}/x/thumb.webp", 400, 400, 10_000
            ),
        )


def test_product_image_mutations_update_fields() -> None:
    image = _make_product_image(is_primary=False, alt_text=None, display_order=1)

    image.mark_as_primary()
    image.set_alt_text("  Inca Kola 500 ml  ")
    image.set_display_order(0)

    assert image.is_primary is True
    assert image.alt_text == "Inca Kola 500 ml"
    assert image.display_order == 0

    image.unmark_as_primary()
    image.set_alt_text(None)
    assert image.is_primary is False
    assert image.alt_text is None


def test_all_packaging_types_have_material_hints_except_other() -> None:
    expected = set(PackagingType) - {PackagingType.OTHER}

    assert set(PACKAGING_MATERIAL_HINTS) == expected
    assert (
        get_material_hint(PackagingType.TUB)
        == PACKAGING_MATERIAL_HINTS[PackagingType.TUB]
    )
    assert get_material_hint("  tub ") == PACKAGING_MATERIAL_HINTS[PackagingType.TUB]
    assert get_material_hint(PackagingType.OTHER) == DEFAULT_MATERIAL_HINT
    assert get_material_hint("unknown") == DEFAULT_MATERIAL_HINT


def test_all_camera_presets_have_prompts() -> None:
    assert set(CAMERA_PRESET_PROMPTS) == set(CameraPreset)

    prompt = build_generation_prompt(
        CameraPreset.FRONT_SUBTLE_ELEVATION,
        packaging=PackagingType.CAN,
    )
    assert CAMERA_PRESET_PROMPTS[CameraPreset.FRONT_SUBTLE_ELEVATION] in prompt


def test_product_image_draft_constraints_match_domain_enums() -> None:
    constraints = {
        c.name: str(c.sqltext)
        for c in ProductImageDraft.__table__.constraints
        if isinstance(c, CheckConstraint)
    }

    expected_statuses = ", ".join(repr(status.value) for status in DraftStatus)
    expected_presets = ", ".join(repr(preset.value) for preset in CameraPreset)

    assert constraints["ck_product_image_drafts_status_valid"] == (
        f"status IN ({expected_statuses})"
    )
    assert constraints["ck_product_image_drafts_camera_preset_valid"] == (
        f"camera_preset IS NULL OR camera_preset IN ({expected_presets})"
    )
