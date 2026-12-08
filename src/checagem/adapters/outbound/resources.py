"""Localização da base de conhecimento (casos, regras CLIPS, redes e protocolos)."""
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2]
PROJECT_ROOT = PACKAGE.parents[1]
DATA = PACKAGE / "data"
ACTIVE_SYNTHETIC = DATA / "sintetica_debate"
