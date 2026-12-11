"""Plantillas y ensamblado determinista de prompts para el Paso B del pipeline de imágenes."""

from collections.abc import Sequence
from typing import Literal

from app.domain.product import PackagingType

CameraPreset = Literal[
    "front_subtle_elevation",
    "front_minimal",
    "keep_original_angle",
]

# Pistas exclusivamente de materialidad y textura: no fijan ángulo de cámara ni inventan tapas.
PACKAGING_MATERIAL_HINTS: dict[PackagingType, str] = {
    PackagingType.CAN: "brushed tinplate rims, realistic metal sheen, and satin printed label",
    PackagingType.PET_BOTTLE: (
        "translucent PET plastic sheen, natural liquid depth and refraction, "
        "and crisp label adhesion"
    ),
    PackagingType.GLASS_BOTTLE: (
        "authentic glass reflections, liquid transparency, and realistic studio highlights"
    ),
    PackagingType.BAG: (
        "flexible laminated foil/plastic with natural subtle crinkles, soft sheen, "
        "and heat-sealed edges"
    ),
    PackagingType.BOX: (
        "rigid paperboard with crisp folded edges and subtle matte or satin "
        "cardboard texture"
    ),
    PackagingType.CARTON: (
        "laminated beverage paperboard with clean corner creases and soft studio sheen"
    ),
    PackagingType.JAR: (
        "realistic glass or rigid plastic body with authentic lid texture "
        "and crisp highlights"
    ),
    PackagingType.TUB: (
        "molded food-grade plastic container with subtle satin sheen and crisp lid rim"
    ),
    PackagingType.POUCH: (
        "flexible stand-up pouch with natural laminated sheen and soft structural folds"
    ),
}

DEFAULT_MATERIAL_HINT = (
    "realistic real-world surface textures matching the packaging in the input image"
)

CAMERA_PRESET_PROMPTS: dict[CameraPreset, str] = {
    "front_subtle_elevation": (
        "Shoot straight-on (0 degrees horizontal) from a subtle elevated hero angle "
        "(6 to 10 degrees above eye level) so the top edge or closure is naturally "
        "visible in realistic 3D perspective without distorting the front label."
    ),
    "front_minimal": (
        "Shoot straight-on (0 degrees horizontal) with minimal vertical elevation "
        "(0 to 3 degrees). Add realistic studio lighting, cylindrical or dimensional "
        "volume, and tactile material texture without inventing any unseen top lid or "
        "closure mechanism."
    ),
    "keep_original_angle": (
        "Preserve the exact camera angle and perspective of the input product photo "
        "while elevating lighting, material realism, and lens sharpness to commercial "
        "studio quality."
    ),
}


def get_material_hint(packaging: PackagingType | str | None) -> str:
    """Resuelve la pista de materialidad para un código `packaging` con fallback neutro."""
    if not packaging:
        return DEFAULT_MATERIAL_HINT
    if isinstance(packaging, PackagingType):
        return PACKAGING_MATERIAL_HINTS.get(packaging, DEFAULT_MATERIAL_HINT)
    try:
        resolved = PackagingType(packaging.strip().lower())
    except ValueError:
        return DEFAULT_MATERIAL_HINT
    return PACKAGING_MATERIAL_HINTS.get(resolved, DEFAULT_MATERIAL_HINT)


def build_generation_prompt(
    camera_preset: CameraPreset,
    *,
    packaging: PackagingType | str | None = None,
    has_top_reference: bool = False,
    net_content: str | None = None,
    warnings: Sequence[str] | None = None,
    extra_instructions: str | None = None,
) -> str:
    """Ensambla el prompt de 5 bloques para generar la fotografía de estudio en el Paso B."""
    sections: list[str] = []

    # 1. Roles explícitos de imágenes
    if has_top_reference:
        sections.append(
            "Transform the product in Image 1 into a realistic, high-end commercial "
            "studio product photograph. Use Image 1 as the strict source for brand, "
            "label, colors, illustrations, and proportions. Use Image 2 ONLY as the "
            "strict reference for the real top lid or closure geometry."
        )
    else:
        sections.append(
            "Transform the product in the input image into a realistic, high-end "
            "commercial studio product photograph with natural depth and tactile "
            "material realism."
        )

    # 2. Bloque de cámara del preset elegido + iluminación uniforme de estudio
    sections.append(
        f"Camera and lighting: {CAMERA_PRESET_PROMPTS[camera_preset]} "
        "Use soft, even commercial studio softbox lighting with natural vertical "
        "specular highlights, smooth shadow roll-off, and crisp photographic lens "
        "sharpness (not a flat vector or CGI render)."
    )

    # 3. Pista de materialidad según packaging
    material_hint = get_material_hint(packaging)
    sections.append(f"Material realism: render authentic {material_hint}.")

    # 4. Restricciones estrictas de fidelidad
    product_source = (
        "the original product in Image 1"
        if has_top_reference
        else "the original product"
    )
    fidelity_parts = [
        (
            "Strict product fidelity: preserve 100% verbatim every visual element from "
            f"{product_source} — exact brand logo, illustrations, mascots, color palette, "
            "proportions, net content weight/volume, regulatory warning octagons (if "
            "present), and ALL small Spanish text including accents and punctuation. "
            "Do not invent, alter, translate, blur, or misspell any text or graphic."
        ),
    ]
    if net_content:
        fidelity_parts.append(
            f'Must preserve exact net content text "{net_content.strip()}" verbatim.'
        )
    if warnings:
        formatted_warnings = ", ".join(
            f'"{item.strip()}"' for item in warnings if item.strip()
        )
        if formatted_warnings:
            fidelity_parts.append(
                f"Must preserve exact regulatory warning labels verbatim: {formatted_warnings}."
            )
    sections.append(" ".join(fidelity_parts))

    # 5. Regla de aislamiento transparente
    sections.append(
        "Background and composition: isolate ONLY the product centered cleanly on a "
        "100% transparent background (clean alpha channel, no color fringing, no halo, "
        "no colored backdrop, no floor reflection, and no long cast shadow)."
    )

    if extra_instructions and extra_instructions.strip():
        sections.append(f"Additional instructions: {extra_instructions.strip()}")

    return "\n\n".join(sections)
