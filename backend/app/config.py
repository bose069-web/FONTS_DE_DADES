from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Conexión directa a Postgres de Supabase (usuario postgres). Ver .env.example.
    database_url: str = "postgresql://postgres:postgres@localhost:5432/fdd_dev"

    # Tokens de Supabase Auth. Con secreto -> HS256 (proyectos antiguos);
    # sin secreto -> claves públicas (JWKS) de SUPABASE_URL.
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    supabase_service_role_key: str = ""  # solo para invitar usuarios (POST /usuarios)
    jwt_audience: str = "authenticated"

    # IA local (regla 6). Vacío = el resumen lo escribe la plantilla de texto.
    ollama_url: str = ""
    modelo_resumen: str = "qwen3:8b"
    modelo_embedding: str = "bge-m3"
    umbral_departamento: float = 75.0

    # Dónde se guardan los archivos exportados (F8) y la carpeta que se sincroniza.
    almacen_dir: Path = Path("./almacen")
    version_git: str = ""

    # Los envíos no salen por correo de verdad mientras haya datos sintéticos.
    envio_modo: str = "simulado"


@lru_cache
def config() -> Config:
    return Config()
