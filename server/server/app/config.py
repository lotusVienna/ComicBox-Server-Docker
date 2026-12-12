from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="COMICBOX_", extra="ignore")
    library_root: Path = Path("/library")
    library_write_root: Path | None = None
    database_path: Path = Path("/data/comicbox-server.sqlite3")
    host: str = "0.0.0.0"
    port: int = 8780
    max_archive_entries: int = 20000

settings = Settings()
