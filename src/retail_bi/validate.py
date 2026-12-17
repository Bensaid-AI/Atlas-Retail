"""Contrôle qualité (quality gate).

Politique :
- colonne obligatoire absente ou clé de dimension invalide : arrêt immédiat ;
- taux de rejet supérieur à MAX_REJECT_RATE : pas de publication ;
- tout contrôle critique en échec : pas de publication.
"""
import json
from pathlib import Path

import pandas as pd

# Seuil maximal de lignes rejetées : 0.05 = 5 % des lignes brutes
MAX_REJECT_RATE = 0.05  # choix d'équipe, à justifier dans le rapport

# Colonnes obligatoires de chaque source
REQUIRED = {
    "sales": {"line_id", "order_id", "order_date", "product_id", "customer_id",
              "store_id", "quantity", "unit_price_mad", "discount_rate", "status"},
    "products": {"product_id", "product_name", "category", "unit_cost_mad"},
    "customers": {"customer_id", "customer_name", "segment", "city"},
    "stores": {"store_id", "store_name", "city", "region"},
}


# Colonnes exactes de fact_sales (section 04 du cahier des charges)
FACT_COLUMNS = ["line_id", "order_id", "date_id", "product_id", "customer_id",
                "store_id", "quantity", "unit_price_mad", "discount_rate",
                "unit_cost_mad", "net_revenue", "cost", "gross_profit"]
KEY_COLUMNS = ["line_id", "order_id", "date_id", "product_id", "customer_id", "store_id"]
DATE_ID_RANGE = (20250101, 20261130)  # période du cahier des charges


def _clean(name: str) -> str:
    # Même règle que clean_name() de transform.py (copiée pour éviter un import circulaire)
    import re, unicodedata
    name = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


class ValidationError(Exception):
    """Erreur critique de validation."""


class QualityGateError(ValidationError):
    """Un contrôle critique a échoué : la publication est interdite."""


# Contrôle AVANT le nettoyage : la structure des données est-elle correcte ?
def check_schema(tables: dict[str, pd.DataFrame]) -> None:
    for name, df in tables.items():
        # Colonnes attendues - colonnes présentes (sans espaces ni majuscules)
        missing = REQUIRED[name] - {_clean(c) for c in df.columns}
        if missing:
            raise ValidationError(f"{name} : colonnes manquantes {sorted(missing)}")


# Contrôles APRÈS le nettoyage : le résultat est-il fiable ?
def quality_checks(fact: pd.DataFrame, report: dict, products: pd.DataFrame,
                   customers: pd.DataFrame, stores: pd.DataFrame) -> dict[str, bool]:
    """Retourne le résultat de chaque contrôle critique (True = réussi)."""
    # Montants en centimes entiers : comparaison sans imprécision des float
    def cents(col: str) -> pd.Series:
        return (fact[col] * 100).round().astype("int64")

    # Les quatre catégories dans lesquelles une ligne brute peut finir
    parts = ["accepted", "cancelled", "duplicates_removed", "rejected"]

    dims = [("product_id", products), ("customer_id", customers), ("store_id", stores)]
    is_num = pd.api.types.is_numeric_dtype
    # Coût unitaire de la dimension, aligné sur chaque ligne de fait
    dim_cost = products.assign(product_id=products["product_id"].str.strip().str.upper()
                               ).set_index("product_id")["unit_cost_mad"]
    expected_cost = fact["product_id"].map(dim_cost)

    return {
        # Schéma et complétude
        "colonnes_fait_completes": all(c in fact.columns for c in FACT_COLUMNS),
        "cles_non_nulles": bool(fact[KEY_COLUMNS].notna().all().all()),
        "types_explicites": bool(
            pd.api.types.is_integer_dtype(fact["quantity"])
            and pd.api.types.is_integer_dtype(fact["date_id"])
            and all(is_num(fact[c]) for c in ["unit_price_mad", "discount_rate",
                    "unit_cost_mad", "net_revenue", "cost", "gross_profit"])
        ),
        # Unicité des clés de dimension
        "cles_dimensions_uniques": all(
            bool(dim[k].notna().all() and dim[k].is_unique) for k, dim in dims
        ),
        # Validité métier
        "validite_metier": bool(
            (fact["quantity"] > 0).all() and (fact["unit_price_mad"] >= 0).all()
            and fact["discount_rate"].between(0, 1).all()
            and (fact["unit_cost_mad"] >= 0).all()
            and fact["date_id"].between(*DATE_ID_RANGE).all()
        ),
        # Le coût unitaire du fait est celui de la dimension (conservé par transaction)
        "cout_unitaire_conserve": bool(
            ((fact["unit_cost_mad"] * 100).round() == (expected_cost * 100).round()).all()
            and (cents("cost") == (fact["quantity"] * (fact["unit_cost_mad"] * 100).round()
                                   ).astype("int64")).all()
        ),
        "faits_non_vides": len(fact) > 0,
        "line_id_uniques": bool(fact["line_id"].is_unique),
        "cles_etrangeres": all(
            bool(fact[key].isin(dim[key].str.strip().str.upper()).all())
            for key, dim in [("product_id", products), ("customer_id", customers),
                             ("store_id", stores)]
        ),
        "reconciliation_lignes": sum(report[p] for p in parts) == report["raw"],
        "coherence_financiere": bool(
            (cents("net_revenue") - cents("cost") == cents("gross_profit")).all()
        ),
        "totaux_reconcilies": bool(
            len(fact) == report["accepted"]
            and cents("net_revenue").sum() - cents("cost").sum() == cents("gross_profit").sum()
        ),
        # max(..., 1) évite une division par zéro
        "taux_de_rejet_acceptable": report["rejected"] / max(report["raw"], 1) <= MAX_REJECT_RATE,
    }


# Sauvegarde le rapport qualité dans un fichier JSON lisible par une machine
def save_quality_report(report: dict, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


# Blocage : lève une erreur si au moins un contrôle critique a échoué.
# L'appelant ne doit publier l'entrepôt que si cette fonction ne lève rien.
def enforce_quality_gate(checks: dict[str, bool]) -> None:
    failed = sorted(name for name, ok in checks.items() if not ok)
    if failed:
        raise QualityGateError(f"Publication bloquée, contrôles en échec : {failed}")
