"""Funkcje AI (notatki, role mówców) – lokalnie przez Ollamę, z wymiennym dostawcą."""
from .notes import Notes, make_notes, render_notes_text, role_names
from .providers import AIError, OllamaProvider, Provider, friendly_name, list_ollama_models

__all__ = [
    "AIError", "Notes", "OllamaProvider", "Provider", "friendly_name", "list_ollama_models",
    "make_notes", "render_notes_text", "role_names",
]
