"""Configuración por variables de entorno (con valores por defecto para desarrollo local)."""

import os
from pathlib import Path

RAIZ_REPO = Path(__file__).resolve().parents[3]
DIR_ESQUEMA = RAIZ_REPO / "db" / "schema"
DIR_CATALOGOS = RAIZ_REPO / "db" / "seed"
DIR_VAR = Path(os.environ.get("FDD_VAR", RAIZ_REPO / "var"))

DATABASE_URL = os.environ.get("FDD_DATABASE_URL", "postgresql://fdd:fdd@localhost:5433/fdd")
OLLAMA_URL = os.environ.get("FDD_OLLAMA_URL", "http://localhost:11434")
EMBED_MODELO = os.environ.get("FDD_EMBED_MODELO", "bge-m3")
EMBED_DIM = int(os.environ.get("FDD_EMBED_DIM", "1024"))

# Enrutado: por debajo de este margen entre el primer y el segundo departamento, la
# propuesta queda sin departamento («revísala») y el usuario elige.
MARGEN_MINIMO = float(os.environ.get("FDD_MARGEN_MINIMO", "0.02"))
