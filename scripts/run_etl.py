"""Lance le pipeline ETL : extraction, puis nettoyage et validation."""
import runpy
from pathlib import Path

from retail_bi.extract import extract_all


def main() -> None:
    # 1. Extraction : crée un nouveau dossier dans data/raw/
    extract_all()

    # 2. Nettoyage, contrôle qualité et publication dans data/processed/
    #    (arrêt avec une erreur si le contrôle qualité échoue)
    script = Path(__file__).with_name("run_transform.py")
    runpy.run_path(str(script), run_name="__main__")

    # 3. Chargement dans DuckDB : à ajouter par le responsable de load.py


if __name__ == "__main__":
    main()