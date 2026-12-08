"""Núcleo do domínio: entidades e regras puras, sem bibliotecas externas."""
from .model import Case, Document, Gold, Opinion, TemporalReference, Verdict

__all__ = ["Case", "Document", "Gold", "Opinion", "TemporalReference", "Verdict"]
