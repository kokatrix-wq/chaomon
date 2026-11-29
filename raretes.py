import os
import re
import csv
import json
import math
import random
from decimal import Decimal, ROUND_HALF_UP

# ==========================================
# CONFIGURATION
# ==========================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ARCHIVES_DIR = os.path.join(BASE_DIR, "archives")
CSV_FILE_PATH = os.path.join(BASE_DIR, "users.csv")
MYTH_FILE_PATH = os.path.join(BASE_DIR, "myth.txt")
CACHE_FILE_PATH = os.path.join(BASE_DIR, "cache.json")

# Objectifs de proportions visées sur les membres AVEC archive (Total = 100.0%)
PROPORTIONS_CIBLES = {
    "Commune": 0.378,     # 37.8%
    "Rare": 0.284,        # 28.4%
    "Épique": 0.241,      # 24.1%
    "Légendaire": 0.093,  # 9.3%
    "Mythique": 0.004     # 0.4%
}

# En dessous de ce seuil (en octets), un fichier MD existant est considéré comme très peu rempli -> Commune
SEUIL_PEU_REMPLI_OCTETS = 300

# Si False, conserve les raretés déjà attribuées dans users.csv et ne répartit que les membres vides.
# Si True, recalcule proprement toute la colonne Rareté pour garantir les pourcentages exacts.
RECALCULER_TOUTES_LES_RARETES = True


# ==========================================
# FONCTIONS UTILITAIRES
# ==========================================
def calculer_cle_fallback_id(fid: str) -> str:
    """Calcule la version tronquée/arrondie à 15 chiffres si un tableur a altéré l'ID."""
    if len(fid) > 15 and fid.isdigit():
        dec = Decimal(fid)
        facteur = Decimal(10) ** (len(fid) - 15)
        arrondi = str(int((dec / facteur).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * facteur))
        return arrondi.rstrip("0")
    return fid


def charger_ids_myth(myth_path: str) -> tuple[set[str], set[str]]:
    """
    Lit myth.txt et retourne :
    - L'ensemble des IDs Discord exacts
    - L'ensemble des clés fallback (au cas où l'ID dans users.csv a été tronqué)
    Tous ces membres recevront OBLIGATOIREMENT la rareté 'Mythique'.
    """
    if not os.path.exists(myth_path):
        with open(myth_path, "w", encoding="utf-8") as f:
            f.write("# Insérez ici les ID Discord (un par ligne) réservés à la rareté Mythique\n")
        return set(), set()

    exact_ids = set()
    fallback_ids = set()
    with open(myth_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.split("#")[0].strip()
            for token in re.findall(r"\d+", line):
                exact_ids.add(token)
                fallback_ids.add(calculer_cle_fallback_id(token))
    return exact_ids, fallback_ids


def indexer_tailles_archives(archives_dir: str) -> tuple[dict[str, int], dict[str, int]]:
    """
    Retourne deux dictionnaires {user_id: taille_en_octets} pour tous les fichiers MD[ID].txt.
    Le second dictionnaire permet de retrouver la taille même si l'ID du CSV a perdu ses zéros de fin.
    """
    exact_sizes = {}
    fallback_sizes = {}

    if not os.path.exists(archives_dir):
        return exact_sizes, fallback_sizes

    for fname in os.listdir(archives_dir):
        m = re.match(r"^MD(\d+)\.txt$", fname)
        if not m:
            continue
        fid = m.group(1)
        fpath = os.path.join(archives_dir, fname)
        size = os.path.getsize(fpath)
        exact_sizes[fid] = size
        fallback_sizes[calculer_cle_fallback_id(fid)] = size

    return exact_sizes, fallback_sizes


def calculer_quotas_exacts(total_membres: int, min_mythiques: int = 0) -> dict[str, int]:
    """
    Calcule le nombre exact de cartes par catégorie de rareté via la méthode du plus fort reste
    (Hare-Niemeyer) pour que la somme tombe exactement sur `total_membres`.
    Garantit au minimum `min_mythiques` places en Mythique pour honorer myth.txt.
    """
    if total_membres <= 0:
        return {cat: 0 for cat in PROPORTIONS_CIBLES}

    quotas_bruts = {cat: total_membres * prop for cat, prop in PROPORTIONS_CIBLES.items()}
    quotas_entiers = {cat: int(math.floor(val)) for cat, val in quotas_bruts.items()}
    restes = sorted(
        PROPORTIONS_CIBLES.keys(),
        key=lambda cat: quotas_bruts[cat] - quotas_entiers[cat],
        reverse=True
    )

    manquants = total_membres - sum(quotas_entiers.values())
    for i in range(manquants):
        quotas_entiers[restes[i]] += 1

    # Garantir au moins 1 Mythique s'il y a plus de 150 membres avec archive
    cible_min_myth = max(min_mythiques, 1 if total_membres >= 150 else 0)

    # Si le nombre de membres dans myth.txt dépasse le quota de 0.4%, on augmente le quota Mythique
    if quotas_entiers["Mythique"] < cible_min_myth:
        diff = cible_min_myth - quotas_entiers["Mythique"]
        quotas_entiers["Mythique"] = cible_min_myth
        # On compense sur Commune (ou les catégories inférieures) pour garder un total exact
        for cat_comp in ["Commune", "Rare", "Épique", "Légendaire"]:
            pris = min(diff, quotas_entiers[cat_comp])
            quotas_entiers[cat_comp] -= pris
            diff -= pris
            if diff == 0:
                break

    return quotas_entiers


def mettre_a_jour_cache_raretes(raretes_counts: dict[str, int]):
    """Met à jour le compteur de raretés dans cache.json sans écraser le cache des créatures."""
    cache = {
        "creatures_counts": {},
        "noms_propres_utilises": [],
        "raretes_counts": raretes_counts
    }
    if os.path.exists(CACHE_FILE_PATH):
        try:
            with open(CACHE_FILE_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                cache["creatures_counts"] = loaded.get("creatures_counts", {})
                cache["noms_propres_utilises"] = loaded.get("noms_propres_utilises", [])
        except Exception:
            pass

    cache["raretes_counts"] = raretes_counts
    with open(CACHE_FILE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


# ==========================================
# ALGORITHME D'ATTRIBUTION DES RARETÉS
# ==========================================
def attribuer_raretes():
    if not os.path.exists(CSV_FILE_PATH):
        print(f"❌ Fichier '{CSV_FILE_PATH}' introuvable.")
        return

    with open(CSV_FILE_PATH, mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        if "Rareté" not in fieldnames:
            fieldnames.append("Rareté")
        rows = [{col: (r.get(col) or "").strip() for col in fieldnames} for r in reader]

    total_membres = len(rows)
    if total_membres == 0:
        print("⚠️ Aucun membre dans users.csv.")
        return

    myth_exact_ids, myth_fallback_ids = charger_ids_myth(MYTH_FILE_PATH)
    exact_sizes, fallback_sizes = indexer_tailles_archives(ARCHIVES_DIR)

    # ------------------------------------------------------------------
    # PRÉ-ÉTAPE : Décompte des membres AVEC archive vs membres FANTÔMES
    #             et repérage des membres de myth.txt
    # ------------------------------------------------------------------
    tailles_membres = {}
    indices_avec_archive = []
    indices_fantomes = []
    indices_myth_tous = []

    for idx, row in enumerate(rows):
        uid = row["ID Discord"]
        uid_clean = uid.rstrip("0") if len(uid) < 17 else uid
        est_myth = (uid in myth_exact_ids) or (uid_clean in myth_fallback_ids)

        if est_myth:
            indices_myth_tous.append(idx)

        if uid in exact_sizes:
            tailles_membres[idx] = exact_sizes[uid]
            indices_avec_archive.append(idx)
        elif uid in fallback_sizes:
            tailles_membres[idx] = fallback_sizes[uid]
            indices_avec_archive.append(idx)
        else:
            tailles_membres[idx] = 0
            indices_fantomes.append(idx)

    nb_avec_archive = len(indices_avec_archive)
    nb_fantomes = len(indices_fantomes)

    # Nombre de membres myth.txt qui possèdent une archive
    indices_myth_archives = [idx for idx in indices_myth_tous if idx in set(indices_avec_archive)]

    # Les quotas sont calculés sur les membres avec archive, en garantissant au moins
    # autant de places Mythiques qu'il y a de membres myth.txt
    quotas_restants = calculer_quotas_exacts(nb_avec_archive, min_mythiques=len(indices_myth_archives))
    quotas_initiaux = dict(quotas_restants)

    attributions = {}  # {row_idx: "Rareté"}

    # 1. ÉTAPE 1 : Tous les membres de myth.txt reçoivent OBLIGATOIREMENT "Mythique"
    for idx in indices_myth_tous:
        attributions[idx] = "Mythique"
        if idx in indices_myth_archives and quotas_restants["Mythique"] > 0:
            quotas_restants["Mythique"] -= 1

    # Si on ne recalcule pas tout, on déduit les raretés déjà présentes (hors myth.txt déjà traités)
    if not RECALCULER_TOUTES_LES_RARETES:
        for idx in indices_avec_archive:
            if idx in attributions:
                continue
            r_existante = rows[idx].get("Rareté", "")
            if r_existante in quotas_restants:
                attributions[idx] = r_existante
                if quotas_restants[r_existante] > 0:
                    quotas_restants[r_existante] -= 1

    # 2. ÉTAPE 2 : Membres avec archive dont le fichier MD est très peu rempli (< SEUIL_PEU_REMPLI_OCTETS) -> Commune
    indices_peu_remplis = [
        idx for idx in indices_avec_archive
        if idx not in attributions and tailles_membres[idx] < SEUIL_PEU_REMPLI_OCTETS
    ]
    random.shuffle(indices_peu_remplis)

    for idx in indices_peu_remplis:
        if quotas_restants["Commune"] > 0:
            attributions[idx] = "Commune"
            quotas_restants["Commune"] -= 1
        elif quotas_restants["Rare"] > 0:
            attributions[idx] = "Rare"
            quotas_restants["Rare"] -= 1
        else:
            for cat in ["Épique", "Légendaire", "Mythique"]:
                if quotas_restants[cat] > 0:
                    attributions[idx] = cat
                    quotas_restants[cat] -= 1
                    break

    # 3. ÉTAPE 3 : Algorithme pondéré par la participation pour les membres actifs restants (avec archive)
    indices_actifs = [idx for idx in indices_avec_archive if idx not in attributions]
    indices_actifs.sort(key=lambda idx: tailles_membres[idx])
    nb_actifs = len(indices_actifs)

    centres_affinite = {
        "Commune": 0.15,
        "Rare": 0.42,
        "Épique": 0.72,
        "Légendaire": 0.92,
        "Mythique": 0.99
    }
    largeur_dispersion = {
        "Commune": 0.28,
        "Rare": 0.25,
        "Épique": 0.22,
        "Légendaire": 0.16,
        "Mythique": 0.08
    }

    for rang_inverse, idx in enumerate(reversed(indices_actifs)):
        rang = nb_actifs - 1 - rang_inverse
        percentile = (rang / (nb_actifs - 1)) if nb_actifs > 1 else 0.5

        categories_dispo = [cat for cat, q in quotas_restants.items() if q > 0]
        if not categories_dispo:
            attributions[idx] = "Commune"
            continue

        poids = []
        for cat in categories_dispo:
            centre = centres_affinite[cat]
            sigma = largeur_dispersion[cat]
            affinite = math.exp(-((percentile - centre) ** 2) / (2 * (sigma ** 2)))
            poids.append(quotas_restants[cat] * affinite)

        choix = random.choices(categories_dispo, weights=poids, k=1)[0]
        attributions[idx] = choix
        quotas_restants[choix] -= 1

    # Comptage sur les membres AVEC archive
    compteur_archives = {"Commune": 0, "Rare": 0, "Épique": 0, "Légendaire": 0, "Mythique": 0}
    for idx in indices_avec_archive:
        r = attributions.get(idx, "Commune")
        compteur_archives[r] = compteur_archives.get(r, 0) + 1

    # 4. ÉTAPE 4 : Attribution de la rareté "Commune" aux membres "fantômes" (sauf s'ils sont dans myth.txt)
    for idx in indices_fantomes:
        if idx not in attributions:
            attributions[idx] = "Commune"

    # Application finale dans rows et comptage global (archives + fantômes)
    compteur_final_global = {"Commune": 0, "Rare": 0, "Épique": 0, "Légendaire": 0, "Mythique": 0}
    for idx, row in enumerate(rows):
        r = attributions.get(idx, "Commune")
        row["Rareté"] = r
        compteur_final_global[r] = compteur_final_global.get(r, 0) + 1

    # Sauvegarde dans users.csv
    with open(CSV_FILE_PATH, mode="w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    # Sauvegarde dans cache.json
    mettre_a_jour_cache_raretes(compteur_final_global)

    # Affichage du bilan de vérification
    print("=" * 78)
    print("✅ ATTRIBUTION DES RARETÉS TERMINÉE (users.csv & cache.json mis à jour)")
    print("=" * 78)
    print(f"Membres détectés dans myth.txt         : {len(myth_exact_ids)} (attribués Mythique : {len(indices_myth_tous)})")
    print(f"Total des membres dans users.csv       : {total_membres}")
    print(f" ├─ Membres AVEC fichier archive       : {nb_avec_archive} (base du calcul des quotas)")
    print(f" └─ Membres FANTÔMES (sans archive)    : {nb_fantomes} (-> Commune d'office)\n")

    print(f"{'Catégorie':<12} | {'Archives':<10} | {'Quota cible':<12} | {'% (Archives)':<14} | {'Objectif':<8} | {'Total CSV'}")
    print("-" * 78)
    for cat, obj in PROPORTIONS_CIBLES.items():
        nb_arch = compteur_archives[cat]
        cible = quotas_initiaux[cat]
        pct_arch = (nb_arch / nb_avec_archive * 100) if nb_avec_archive > 0 else 0.0
        pct_obj = obj * 100
        nb_tot = compteur_final_global[cat]
        print(f"{cat:<12} | {nb_arch:<10} | {cible:<12} | {pct_arch:>6.2f}%        | {pct_obj:>5.1f}%   | {nb_tot}")
    print("=" * 78)


if __name__ == "__main__":
    attribuer_raretes()