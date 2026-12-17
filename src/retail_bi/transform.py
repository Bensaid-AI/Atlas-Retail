"""Nettoyage des données brutes d'Atlas Retail."""
from dataclasses import dataclass

import re
import unicodedata

import pandas as pd

from retail_bi.utils import timer
from retail_bi.validate import FACT_COLUMNS, check_schema

# Période autorisée par le cahier des charges : toute date hors de cet intervalle est rejetée
PERIOD = (pd.Timestamp("2025-01-01"), pd.Timestamp("2026-11-30"))
# Identifiants obligatoires sur chaque ligne de vente
ID_COLS = ["line_id", "order_id", "product_id", "customer_id", "store_id"]


# Regroupe tous les résultats du nettoyage dans un seul objet typé
@dataclass
class TransformResult:
    fact_sales: pd.DataFrame
    cancelled: pd.DataFrame
    rejected: pd.DataFrame
    duplicates: pd.DataFrame
    report: dict


def clean_name(name: str) -> str:
    """Nom de colonne : sans accents, en minuscules, séparateurs en « _ »."""
    name = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    """Uniformise les noms de colonnes, les textes et les identifiants."""
    # Copie de travail : les données d'origine ne sont jamais modifiées
    df = df.copy()
    # Noms de colonnes sans espaces et en minuscules (" Line_ID " -> "line_id")
    df.columns = [clean_name(c) for c in df.columns]
    # Textes : suppression des espaces au début et à la fin
    # Identifiants : majuscules ("p001" -> "P001") pour que les jointures fonctionnent
    for col in df.columns:
        if pd.api.types.is_string_dtype(df[col]) or df[col].dtype == object:
            df[col] = df[col].astype("string").str.strip()
        if col.endswith("_id"):
            df[col] = df[col].str.upper()
    # Statut en minuscules ("Completed" -> "completed")
    if "status" in df:
        df["status"] = df["status"].str.lower()
    # Catégorie écrite de façon uniforme ("ELECTRONICS" -> "Electronics")
    if "category" in df:
        df["category"] = df["category"].str.title()
    return df


def check_dimension(df: pd.DataFrame, key: str) -> None:
    """Arrête le traitement si une clé de dimension est vide ou répétée."""
    # Une clé vide ou répétée dans une dimension fausserait les jointures
    if df[key].isna().any() or df[key].duplicated().any():
        raise ValueError(f"Clé de dimension invalide : {key}")


@timer
def transform(sales: pd.DataFrame, products: pd.DataFrame,
              customers: pd.DataFrame, stores: pd.DataFrame) -> TransformResult:
    # Arrêt immédiat si une colonne obligatoire manque
    check_schema({"sales": sales, "products": products,
                  "customers": customers, "stores": stores})
    # Normalisation des quatre tables avant toute comparaison
    sales, products = normalize(sales), normalize(products)
    customers, stores = normalize(customers), normalize(stores)
    # Vérification des clés des trois dimensions
    check_dimension(products, "product_id")
    check_dimension(customers, "customer_id")
    check_dimension(stores, "store_id")
    # Un coût absent ou négatif rendrait la marge fausse : arrêt
    if not (products["unit_cost_mad"] >= 0).all():
        raise ValueError("Coût produit manquant ou négatif")
    # Nombre de lignes au départ, utilisé pour la réconciliation finale
    raw_count = len(sales)

    # 1. Typage (une valeur illisible devient manquante)
    sales["order_date"] = pd.to_datetime(sales["order_date"], format="%Y-%m-%d", errors="coerce")
    for col in ["quantity", "unit_price_mad", "discount_rate"]:
        sales[col] = pd.to_numeric(sales[col], errors="coerce")

    # 2. Doublons exacts : on garde la première occurrence
    # Ligne identique sur toutes les colonnes. Les copies sont mises de côté, pas effacées
    is_dup = sales.duplicated()
    duplicates, sales = sales[is_dup], sales[~is_dup].copy()

    # 3. Règles de rejet (True = ligne fautive)
    rules = {
        # Un des identifiants est vide
        "identifiant_manquant": sales[ID_COLS].isna().any(axis=1),
        # Même line_id avec un contenu différent : toutes les versions sont rejetées (keep=False)
        "line_id_en_conflit": sales["line_id"].duplicated(keep=False),
        # Date vide, illisible ou hors période
        "date_invalide": ~sales["order_date"].between(*PERIOD),
        # La quantité doit être un entier strictement positif (ni 0, ni -1, ni 2.5)
        "quantite_invalide": ~((sales["quantity"] > 0) & (sales["quantity"] % 1 == 0)),
        # Le prix doit être présent et positif ou nul
        "prix_invalide": ~(sales["unit_price_mad"] >= 0),
        # La remise doit être comprise entre 0 et 1 (1.5 est rejeté)
        "remise_invalide": ~sales["discount_rate"].between(0, 1),
        # Seuls deux statuts sont acceptés
        "statut_invalide": ~sales["status"].isin(["completed", "cancelled"]),
        # Références orphelines : l'identifiant n'existe pas dans la dimension
        "produit_inconnu": ~sales["product_id"].isin(products["product_id"]),
        "client_inconnu": ~sales["customer_id"].isin(customers["customer_id"]),
        "magasin_inconnu": ~sales["store_id"].isin(stores["store_id"]),
    }
    # Chaque ligne cumule ses motifs de rejet ; une chaîne vide signifie qu'elle est valide
    reasons = pd.Series("", index=sales.index)
    for name, mask in rules.items():
        reasons += mask.fillna(True).astype(bool).map({True: name + ";", False: ""})

    # 4. Cohérence des commandes, sur les lignes encore valides
    valid = sales[reasons == ""]
    # Les lignes d'une même commande doivent partager date, client, magasin et statut
    header = ["order_date", "customer_id", "store_id", "status"]
    nunique = valid.groupby("order_id")[header].nunique()
    bad_orders = nunique[(nunique > 1).any(axis=1)].index
    reasons[(reasons == "") & sales["order_id"].isin(bad_orders)] = "commande_incoherente;"

    # Quarantaine : les lignes rejetées sont conservées avec leur motif
    rejected = sales[reasons != ""].assign(rejection_reason=reasons[reasons != ""].str.rstrip(";"))
    # Les lignes valides se répartissent en annulées (suivies à part) et terminées (faits)
    accepted = sales[reasons == ""]
    cancelled = accepted[accepted["status"] == "cancelled"]
    fact = accepted[accepted["status"] == "completed"]

    # 5. Coût au moment de la transaction, puis calculs en centimes entiers
    # Ajout du coût unitaire ; many_to_one garantit que la jointure ne duplique aucune ligne
    fact = fact.merge(products[["product_id", "unit_cost_mad"]], on="product_id",
                      how="left", validate="many_to_one")
    # Conversion en entiers : prix et coût en centimes, remise en points de base (10 % = 1000)
    qty = fact["quantity"].astype("int64")
    price_c = (fact["unit_price_mad"] * 100).round().astype("int64")
    cost_c = (fact["unit_cost_mad"] * 100).round().astype("int64")
    discount_bp = (fact["discount_rate"] * 10_000).round().astype("int64")
    # Arrondi au centime le plus proche (moitié vers le haut)
    net_c = (qty * price_c * (10_000 - discount_bp) + 5_000) // 10_000
    total_cost_c = qty * cost_c
    # Ajout de la clé de date (AAAAMMJJ) et retour des montants en MAD
    fact = fact.assign(
        quantity=qty,
        date_id=fact["order_date"].dt.strftime("%Y%m%d").astype("int64"),
        net_revenue=net_c / 100,
        cost=total_cost_c / 100,
        gross_profit=(net_c - total_cost_c) / 100,
    )

    # Colonnes exactes de fact_sales, dans l'ordre du cahier des charges
    fact = fact[FACT_COLUMNS].reset_index(drop=True)

    # 6. Réconciliation : chaque ligne brute est comptée une seule fois
    report = {
        "raw": raw_count,
        "accepted": len(fact),
        "cancelled": len(cancelled),
        "duplicates_removed": len(duplicates),
        "rejected": len(rejected),
        "rejection_reasons": {
            k: int(v) for k, v in
            rejected["rejection_reason"].str.split(";").explode().value_counts().items()
        },
    }
    # Si la somme des catégories diffère du total brut, des lignes ont été perdues : arrêt
    total = sum(report[k] for k in ["accepted", "cancelled", "duplicates_removed", "rejected"])
    if total != raw_count:
        raise ValueError(f"Réconciliation impossible : {total} != {raw_count}")
    return TransformResult(fact, cancelled, rejected, duplicates, report)
