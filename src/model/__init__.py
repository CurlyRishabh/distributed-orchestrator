"""Model abstraction and provider implementations (e.g. Gemini)."""
from src.model.base import BaseLLM
from src.model.gemini import GeminiLLM, get_model_for_task

__all__ = ["BaseLLM", "GeminiLLM", "get_model_for_task"]
