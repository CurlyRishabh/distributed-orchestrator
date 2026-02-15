"""Gemini and Imagen image generation models."""
DEFAULT_IMAGE_MODEL = "gemini-2.5-flash-image"

# Gemini native image generation
GEMINI_IMAGE_MODELS = [
    "gemini-2.0-flash-exp-image-generation",
    "gemini-2.5-flash-image",
    "gemini-3-pro-image-preview",
]

# Imagen
IMAGEN_MODELS = [
    "imagen-4.0-generate-preview-06-06",
    "imagen-4.0-ultra-generate-preview-06-06",
    "imagen-4.0-generate-001",
    "imagen-4.0-ultra-generate-001",
    "imagen-4.0-fast-generate-001",
]

IMAGE_MODELS = GEMINI_IMAGE_MODELS + IMAGEN_MODELS
