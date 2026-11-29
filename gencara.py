#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gencara.py - attribue une carte (attaque, vie, 2 passifs, 2 actifs) à chaque membre
de users.csv selon la rareté déjà inscrite dans le fichier, et écrit pouvoirs.txt.

    python gencara.py                           # applique le générateur à users.csv, sur place
    python gencara.py users.csv -o cartes.csv   # écrit dans un autre fichier
    python gencara.py --graine 7 --regenerer    # refait toutes les cartes avec une autre graine

Déroulement
  1. users.csv est lu ; le script compte les lignes (= membres Discord) et les raretés.
  2. Sept colonnes sont ajoutées après les colonnes existantes, qui ne sont pas modifiées :
     Attaque, Vie, Passif 1, Passif 2, Actif 1, Actif 2, Coût. Une cellule vide veut dire
     « pas de pouvoir » (Passif 2 vide = un seul passif, Actif 1 vide = aucun actif...).
     Coût = coût d'invocation en mana (de 1 à 10), calculé d'après la puissance de la
     carte et sa rareté (voir le point 6 du modèle).
  3. Les cartes déjà présentes dans le fichier, avec leur coût, sont conservées : relancer le
     script ne change rien, et seuls les nouveaux membres reçoivent une carte (--regenerer
     pour tout refaire, --recalculer-couts pour ne recalculer que les coûts). La carte d'un
     membre dépend de la graine et de son ID Discord, pas de sa place dans le fichier.
  4. pouvoirs.txt décrit chaque pouvoir présent : effet, coût, palier, nombre de cartes.
  5. Si cache.json se trouve à côté du fichier, il sert à recouper les raretés et reçoit une
     clé « pouvoirs_counts » ; le reste du fichier est conservé tel quel.
  Avant d'écraser users.csv, une copie users.csv.bak est faite (une seule fois).

ÉTUDE PRÉALABLE (ce qui change quand la rareté monte)
-----------------------------------------------------
Hearthstone, 4 706 serviteurs collectionnables (base HearthSim) :
    rareté       coût   ATK   PV   total   écart à 2*coût+1   longueur du texte
    commune      3,30  2,92  3,56   6,49        -1,11               58 car.
    rare         3,75  3,20  3,83   7,03        -1,46               73
    épique       4,68  3,71  4,47   8,18        -2,18               78
    légendaire   5,91  4,79  5,57  10,36        -2,46               85
  - La rareté monte avec le coût, donc avec les stats (+60 % entre commune et
    légendaire). Sans texte, une carte suit « total de stats = 2*coût + 1 »
    (test de la vanille) ; chaque capacité en retire (Provocation = 1 point).
  - Pas plus de mots-clés (cris de guerre et râles d'agonie compris) en haut de
    l'échelle : 0,8 à 0,9 par carte. Ce sont les effets qui s'allongent, se
    compliquent et deviennent plus rentables.
  - Capacité active de base : le pouvoir héroïque coûte 2 mana (71 cartes héros
    sur 72) ; les lieux (capacité réutilisable) coûtent 2,4 mana en commune et
    5,2 en légendaire.
Magic : la rareté indique la complexité, pas la qualité. Les communes contiennent
  le plus de créatures sans capacité, les rares ont plus d'effets que de mots-clés,
  les mythiques des effets inhabituels, puissants ou nombreux (planeswalkers).
  Stats sans capacité ≈ 2*coût (simple repère) ; un mot-clé courant vaut ≈ 1 mana.
  Une capacité activée s'écrit « coût : effet » ; le coût est du mana, l'engagement
  (une seule fois par tour), un sacrifice, des PV ou une défausse.

MODÈLE DU SCRIPT
----------------
1. Niveau (coût caché) de 1 à 10, tiré selon les coûts observés à Hearthstone
   pour la rareté.
2. Aptitudes : plus la rareté monte, plus il y en a et plus leur palier
   (1 = simple ... 5 = ultime) est élevé. Chacune vaut des « points de
   puissance » (1 point = 1 point de stats). Jamais deux fois le même pouvoir,
   ni deux pouvoirs de même famille ou incompatibles, sur une carte.
3. Puissance disponible = (2*niveau + 1) * prime de rareté.
   ATK + PV = puissance - valeur des aptitudes, borné par un plancher et un
   plafond propres à la rareté.
   Si les aptitudes sont trop chères pour le niveau tiré, le niveau remonte,
   comme le coût d'une carte. La prime croît avec la rareté (effets plus
   rentables, grosses créatures réservées aux raretés hautes). Elle est calibrée
   pour que la moyenne ATK+PV passe d'environ 6,5 (communes) à 12 (légendaires)
   et 20 (mythiques), soit un peu au-dessus de Hearthstone (6,5 -> 10,4) aux
   raretés hautes.
4. Le total est réparti entre ATK et PV selon un archétype (agressif, défensif,
   contrôle...), qui favorise aussi des aptitudes cohérentes entre elles.
5. Il n'y a pas deux cartes identiques (ATK, PV et aptitudes).
6. Coût d'invocation (colonne Coût). Le jeu a une seule ressource, qui augmente à chaque
   tour : 1 point de mana au tour 1, 2 au tour 2, etc. Une carte de coût N se joue donc au
   plus tôt au tour N. Le coût est recalculé d'après la carte finie, en inversant la formule
   du point 3 :
       coût = ((ATK + PV + valeur des pouvoirs) / (prime * ECHELLE_COUT) - 1) / 2,
       arrondi et borné de 1 à 10.
   Il suit donc la puissance (plus une carte est forte, plus elle coûte) et la rareté (à
   coût égal, une rare dispose de plus de puissance qu'une commune, une légendaire de plus
   encore). ECHELLE_COUT = 1,2 est calé sur Hearthstone : coûts moyens de 3,3 pour les
   communes et 3,7 pour les rares (Hearthstone : 3,30 et 3,75), un quart des cartes à 1 ou
   2 mana. À 1,0 (inverse exact), les pouvoirs sont facturés plein tarif et les coûts
   montent d'environ 1 mana (moyenne 4,7 au lieu de 3,8, 11 % de cartes à 1 ou 2 mana).
   Après un changement de ECHELLE_COUT, relancer avec --recalculer-couts.
"""

import argparse
import csv
import io
import json
import math
import os
import random
import re
import shutil
import sys
import unicodedata
from collections import Counter, defaultdict, namedtuple
from pathlib import Path

# ============================================================================
# 1. Raretés, colonnes, structures
# ============================================================================
RARETES = ["commune", "rare", "epique", "legendaire", "mythique"]      # du plus courant au plus rare
NOMS = {"commune": "commune", "rare": "rare", "epique": "épique",
        "legendaire": "légendaire", "mythique": "mythique"}
ABREV = {"commune": "C", "rare": "R", "epique": "É", "legendaire": "L", "mythique": "M"}
COLONNES_CARTE = ["Attaque", "Vie", "Passif 1", "Passif 2", "Actif 1", "Actif 2", "Coût"]
MAX_ESSAIS = 3000         # tirages maximum pour obtenir une carte inédite

# Coût d'invocation : ressource unique et croissante (N points de mana au tour N).
COUT_MIN, COUT_MAX = 1, 10
ECHELLE_COUT = 1.2        # calage sur Hearthstone (voir le point 6 du modèle) ; 1,0 = inverse exact du budget

Aptitude = namedtuple("Aptitude", "texte valeur palier tags poids groupe cout effet")
Carte = namedtuple("Carte", "rarete attaque vie passifs actifs cout")


def normaliser(texte):
    """Minuscules, sans accents : « Épique » -> « epique »."""
    sans_accents = "".join(c for c in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(c))
    return " ".join(sans_accents.lower().replace("_", " ").split())


ALIAS_RARETE = {normaliser(NOMS[r]): r for r in RARETES}


def palier_de(valeur):
    """Palier de complexité/puissance : 1 = simple ... 5 = ultime."""
    for palier, plafond in enumerate((2.0, 3.0, 4.5, 7.0), start=1):
        if valeur <= plafond:
            return palier
    return 5


def _pl(n, mot):
    return f"{n} {mot}{'s' if n > 1 else ''}"


def _arrondi(x):
    return int(math.floor(x + 0.5))


# ============================================================================
# 2. Aptitudes passives
#    valeur  = points de puissance (Provocation = 1 point, comme à Hearthstone)
#    groupe  = emplacement : une seule aptitude par groupe sur une carte
#    effet   = famille d'effet : pas deux fois le même effet sur une carte
# ============================================================================
def construire_passifs():
    liste = []

    def ajouter(texte, valeur, tags="", poids=1.0, groupe=None, effet=None):
        liste.append(Aptitude(texte, valeur, palier_de(valeur), frozenset(tags.split()),
                              poids, groupe or texte, 0, effet))

    # --- Mots-clés permanents (leur règle est dans REGLES_PASSIFS) ---------------
    ajouter("Provocation", 1.0, "defense", 4.0, "provocation")
    ajouter("Vol", 2.0, "evasion offense", 3.5, "aerien")
    ajouter("Portée", 1.0, "defense", 1.0, "aerien")
    ajouter("Initiative", 1.5, "offense", 2.0, "initiative")
    ajouter("Double initiative", 4.0, "offense", 1.0, "initiative")
    ajouter("Vigilance", 1.0, "offense defense", 1.5, "vigilance")
    ajouter("Piétinement", 1.0, "offense", 2.0, "pietinement")
    ajouter("Célérité", 2.0, "vitesse offense", 2.0, "vitesse")
    ajouter("Menace", 1.5, "evasion offense", 1.2, "menace")
    ajouter("Lien de vie", 2.0, "soin survie", 2.0, "lien")
    ajouter("Bouclier divin", 2.0, "survie defense", 2.0, "survie", "bouclier")
    ajouter("Régénération", 2.5, "survie defense", 1.0, "survie")
    ajouter("Indestructible", 5.0, "survie defense", 1.0, "survie", "immunite")
    ajouter("Immunité", 8.0, "survie defense", 0.5, "survie", "immunite")
    ajouter("Camouflage", 2.0, "evasion controle", 1.5, "camouflage")
    ajouter("Contact mortel", 2.5, "controle defense", 1.2, "contact")
    ajouter("Furie des vents", 3.0, "offense vitesse", 1.0, "furie")
    ajouter("Méga-furie des vents", 6.0, "offense", 0.6, "furie")
    ajouter("Insaisissable", 2.5, "defense", 1.0, "insaisissable")
    ajouter("Renaissance", 3.0, "survie", 1.0, "renaissance")
    ajouter("Défenseur", -1.5, "defense", 0.8, "defenseur")

    # --- Cri de guerre : effet à l'arrivée en jeu -------------------------------
    for n, v in {2: 1.0, 3: 1.5, 4: 2.0, 6: 3.0}.items():
        ajouter(f"Cri de guerre : Soigner {n} PV à une cible", v, "soin soutien", 1.0, "cdg", "soin")
    for n in range(1, 6):
        ajouter(f"Cri de guerre : Infliger {_pl(n, 'dégât')} à une cible", n + 0.5,
                "offense controle", 1.5 if n <= 2 else 1.0, "cdg", "degats")
    for n in (1, 2, 3):
        ajouter(f"Cri de guerre : Infliger {_pl(n, 'dégât')} à toutes les créatures ennemies",
                3 * n + 0.5, "controle", 0.8, "cdg", "degats_zone")
    for n, v in {1: 2.0, 2: 4.5, 3: 7.0}.items():
        ajouter(f"Cri de guerre : Piocher {_pl(n, 'carte')}", v, "pioche",
                2.0 if n == 1 else 1.0, "cdg", "pioche")
    for n in (1, 2, 3):
        ajouter(f"Cri de guerre : Donner +{n}/+{n} à une créature alliée", 2.0 * n,
                "soutien offense", 1.0, "cdg", "renfort")
    for n in range(1, 7):
        ajouter(f"Cri de guerre : Invoquer un jeton {n}/{n}", round(1.6 * n, 1), "soutien",
                1.2 if n <= 3 else 0.8, "cdg", "invocation")
    ajouter("Cri de guerre : Geler une créature ennemie", 1.5, "controle", 1.2, "cdg", "gel")
    ajouter("Cri de guerre : Réduire une créature au silence", 2.0, "controle", 1.0, "cdg", "dissipation")
    ajouter("Cri de guerre : Faire défausser 1 carte à l'adversaire", 2.5, "controle", 0.8, "cdg", "defausse")
    ajouter("Cri de guerre : Renvoyer une créature ennemie dans sa main", 3.0, "controle", 0.8, "cdg", "rappel")
    ajouter("Cri de guerre : Détruire une créature ennemie", 7.0, "controle", 0.8, "cdg", "destruction")
    ajouter("Cri de guerre : Prendre définitivement le contrôle d'une créature ennemie", 9.0, "controle", 0.5,
            "cdg", "vol_creature")
    ajouter("Cri de guerre : Détruire toutes les autres créatures", 10.0, "controle", 0.4, "cdg", "balayage")

    # --- Râle d'agonie : effet à la mort -----------------------------------------
    ajouter("Râle d'agonie : Piocher 1 carte", 1.6, "pioche", 2.0, "rale", "pioche")
    ajouter("Râle d'agonie : Piocher 2 cartes", 3.6, "pioche", 1.0, "rale", "pioche")
    for n in range(1, 6):
        ajouter(f"Râle d'agonie : Invoquer un jeton {n}/{n}", round(1.3 * n, 1), "soutien",
                1.5 if n <= 2 else 1.0, "rale", "invocation")
    for n in range(1, 6):
        ajouter(f"Râle d'agonie : Infliger {_pl(n, 'dégât')} à une créature ennemie aléatoire",
                round(0.8 * n + 0.4, 1), "offense controle", 1.0, "rale", "degats")
    ajouter("Râle d'agonie : Infliger 2 dégâts à toutes les créatures", 3.0, "controle", 0.8, "rale",
            "degats_zone")
    ajouter("Râle d'agonie : Détruire une créature ennemie aléatoire", 5.0, "controle", 0.6, "rale",
            "destruction")

    # --- Auras ------------------------------------------------------------------
    ajouter("Aura : Vos autres créatures gagnent +0/+1", 2.0, "soutien defense", 1.0, "aura", "renfort_zone")
    ajouter("Aura : Vos autres créatures gagnent +1/+0", 3.0, "soutien offense", 1.0, "aura", "renfort_zone")
    ajouter("Aura : Les créatures ennemies perdent 1 ATK", 4.0, "controle", 0.8, "aura", "affaiblissement")
    ajouter("Aura : Vos capacités actives coûtent 1 mana de moins", 3.5, "soutien", 0.8, "aura", "reduction")
    ajouter("Aura : Vos autres créatures gagnent +1/+1", 5.0, "soutien", 0.8, "aura", "renfort_zone")
    ajouter("Aura : Vos capacités actives coûtent 2 mana de moins", 6.5, "soutien", 0.5, "aura", "reduction")
    ajouter("Aura : Les créatures ennemies perdent 2 ATK", 7.0, "controle", 0.5, "aura", "affaiblissement")
    ajouter("Aura : Vos autres créatures gagnent Vol", 7.5, "soutien evasion", 0.4, "aura")
    ajouter("Aura : Vos autres créatures gagnent +2/+2", 9.0, "soutien", 0.4, "aura", "renfort_zone")

    # --- Déclencheurs ------------------------------------------------------------
    ajouter("Enragé : +2 ATK tant que cette créature est blessée", 1.5, "offense", 1.0, "declencheur")
    ajouter("Fin de votre tour : Soigner 2 PV à une créature alliée", 1.5, "soin soutien", 1.0,
            "declencheur", "soin")
    ajouter("Fin de votre tour : Invoquer un jeton 1/1", 3.0, "soutien", 1.0, "declencheur", "invocation")
    ajouter("Quand une autre créature alliée est détruite : Gagner +1/+1 définitivement", 3.0, "soutien", 1.0,
            "declencheur", "croissance")
    ajouter("Fin de votre tour : Gagner +1/+1 définitivement", 3.5, "offense survie", 1.0, "declencheur",
            "croissance")
    ajouter("Début de votre tour : Infliger 1 dégât à une créature ennemie aléatoire", 3.5,
            "controle", 1.0, "declencheur", "degats")
    ajouter("Quand elle attaque : Geler la cible", 2.0, "controle offense", 1.0, "attaque", "gel")
    ajouter("Quand elle détruit une créature : Se soigner entièrement", 2.5, "survie offense", 1.0,
            "attaque", "soin")
    ajouter("Quand elle attaque : Piocher 1 carte", 3.0, "pioche offense", 1.0, "attaque", "pioche")
    return liste


# ============================================================================
# 3. Aptitudes actives : « coût : fonction »
#    Chaque effet est décliné en variantes de coût :
#      J = juste (≈ 1 mana par point de puissance)    E = efficace (≈ 0,65 mana)
#      G = Engager (-1 mana, une fois par tour)       S = Sacrifier cette créature
#      P = Payer 2 PV (-2 mana)
#    valeur = 1 + k * puissance (+1 si efficace) : les effets rentables sont rares.
# ============================================================================
FAMILLES_ACTIVES = [
    # groupe, texte(n), {n: puissance}, étiquettes, variantes, k
    ("degats", lambda n: f"Infliger {_pl(n, 'dégât')} à une cible",
     {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6}, "offense controle", "JEG", 0.6),
    ("degats_zone", lambda n: f"Infliger {_pl(n, 'dégât')} à toutes les créatures ennemies",
     {1: 2.5, 2: 5, 3: 7.5, 4: 10}, "controle", "JES", 0.6),
    ("degats_face", lambda n: f"Infliger {_pl(n, 'dégât')} au héros adverse",
     {2: 1.6, 4: 3.2, 6: 4.8, 8: 6.4, 10: 8}, "offense", "JEP", 0.6),
    ("soin", lambda n: f"Soigner {n} PV à une créature alliée",
     {2: 1, 3: 1.5, 4: 2, 6: 3, 8: 4}, "soin defense", "JG", 0.6),
    ("soin_zone", lambda n: f"Soigner {n} PV à toutes vos créatures",
     {2: 2.5, 4: 5}, "soin soutien", "JG", 0.6),
    ("drain", lambda n: f"Voler {n} PV au héros adverse",
     {1: 1.2, 2: 2.4, 3: 3.6, 5: 6}, "soin offense", "JG", 0.6),
    ("pioche", lambda n: f"Piocher {_pl(n, 'carte')}",
     {1: 2, 2: 4.5, 3: 7}, "pioche", "JEGP", 0.6),
    ("renfort", lambda n: f"Donner +{n}/+{n} à une créature alliée jusqu'à la fin du tour",
     {1: 1, 2: 2, 3: 3, 4: 4}, "offense soutien", "JG", 0.6),
    ("renfort_zone", lambda n: f"Donner +{n}/+{n} à toutes vos créatures jusqu'à la fin du tour",
     {1: 3, 2: 6, 3: 9}, "offense soutien", "JE", 0.6),
    ("croissance", lambda n: f"Gagner +{n}/+{n} définitivement",
     {1: 2, 2: 4, 3: 6}, "offense survie", "JEGP", 0.6),
    ("invocation", lambda n: f"Invoquer un jeton {n}/{n}",
     {1: 1.2, 2: 2.4, 3: 3.6, 4: 4.8, 5: 6}, "soutien", "JEGP", 0.6),
    ("gel", lambda n: "Geler une créature ennemie (elle ne peut pas attaquer au prochain tour)",
     {None: 1.5}, "controle", "JEG", 0.6),
    ("dissipation", lambda n: "Réduire une créature au silence (elle perd ses capacités)",
     {None: 2}, "controle", "JG", 0.6),
    ("bouclier", lambda n: "Donner Bouclier divin à une créature alliée",
     {None: 2.5}, "defense survie", "JEG", 0.6),
    ("immunite", lambda n: "Devenir indestructible jusqu'à la fin du tour",
     {None: 2.5}, "survie defense", "JEG", 0.6),
    ("rappel", lambda n: "Renvoyer une créature ennemie dans sa main",
     {None: 2.5}, "controle", "JEG", 0.6),
    ("defausse", lambda n: f"Faire défausser {_pl(n, 'carte')} à l'adversaire",
     {1: 2.5, 2: 5}, "controle", "JE", 0.6),
    ("destruction_cond", lambda n: f"Détruire une créature ennemie dont l'ATK est de {n} ou moins",
     {2: 3, 4: 4.5, 6: 6}, "controle", "JE", 0.6),
    ("destruction", lambda n: "Détruire une créature ennemie",
     {None: 7}, "controle", "JEP", 0.6),
    ("controle", lambda n: "Prendre le contrôle d'une créature ennemie jusqu'à la fin du tour",
     {None: 5}, "controle", "JE", 0.6),
    ("vol_creature", lambda n: "Prendre définitivement le contrôle d'une créature ennemie",
     {None: 11}, "controle", "JE", 0.65),
    ("reanimation", lambda n: "Réanimer la dernière créature alliée détruite",
     {None: 6}, "soutien", "JE", 0.6),
    ("reanimation_masse", lambda n: "Réanimer toutes vos créatures détruites",
     {None: 12}, "soutien", "JE", 0.65),
    ("balayage", lambda n: "Détruire toutes les autres créatures",
     {None: 12}, "controle", "JE", 0.65),
]
# Familles qui partagent le même effet que certaines aptitudes passives (ou entre elles).
EFFET_ACTIF = {"degats_face": "degats", "soin_zone": "soin", "destruction_cond": "destruction",
               "reanimation_masse": "reanimation", "controle": "vol_creature"}


def construire_actifs():
    actifs = []

    def ajouter(cout, extra, fonction, valeur, tags, groupe):
        parties = ([f"{cout} mana"] if cout > 0 else []) + ([extra] if extra else [])
        actifs.append(Aptitude(" + ".join(parties) + " : " + fonction, valeur, palier_de(valeur),
                               frozenset(tags.split()), 1.0, groupe, cout,
                               EFFET_ACTIF.get(groupe, groupe)))

    for groupe, texte, puissances, tags, variantes, k in FAMILLES_ACTIVES:
        for n, p in puissances.items():
            fonction = texte(n)
            juste = max(1, min(10, _arrondi(p)))
            base = 1.0 + k * p
            for v in variantes:
                if v == "J":
                    ajouter(juste, None, fonction, base, tags, groupe)
                elif v == "E":
                    efficace = max(1, min(10, _arrondi(0.65 * p)))
                    if efficace < juste:
                        ajouter(efficace, None, fonction, base + 1.0, tags, groupe)
                elif v == "G":
                    ajouter(max(0, juste - 1), "Engager", fonction, base - 0.5, tags, groupe)
                elif v == "S":
                    ajouter(max(0, _arrondi(0.4 * p)), "Sacrifier cette créature", fonction,
                            0.5 + 0.35 * p, tags, groupe)
                elif v == "P":
                    ajouter(max(0, juste - 2), "Payer 2 PV", fonction, base - 0.3, tags, groupe)

    # Créatures-ressources (type Llanowar Elves) : Engager, sans mana.
    for n, v in ((1, 2.0), (2, 4.0)):
        actifs.append(Aptitude(f"Engager : Produire {n} mana", v, palier_de(v),
                               frozenset({"mana", "soutien"}), 1.0, "mana", 0, "mana"))
    return actifs


PASSIFS = construire_passifs()
ACTIFS = construire_actifs()
PASSIFS_PAR_PALIER = {p: [a for a in PASSIFS if a.palier == p] for p in range(1, 6)}
ACTIFS_PAR_PALIER = {p: [a for a in ACTIFS if a.palier == p] for p in range(1, 6)}
PAR_TEXTE = {a.texte: a for a in PASSIFS + ACTIFS}
assert len(PAR_TEXTE) == len(PASSIFS) + len(ACTIFS), "textes d'aptitudes en double dans le catalogue"

# Groupes incompatibles sur une même carte (en plus des doublons de groupe/d'effet).
CONFLITS = {frozenset(c) for c in [
    ("provocation", "camouflage"),
    ("defenseur", "vitesse"), ("defenseur", "furie"), ("defenseur", "pietinement"),
    ("defenseur", "menace"), ("defenseur", "vigilance"), ("defenseur", "attaque"),
]}

# ============================================================================
# 4. Effets décrits dans pouvoirs.txt
# ============================================================================
REGLES_PASSIFS = {
    "Provocation": "Les créatures ennemies doivent attaquer cette carte avant toute autre cible.",
    "Vol": "Ne peut être bloquée que par une créature qui a Vol ou Portée.",
    "Portée": "Peut bloquer les créatures qui ont Vol.",
    "Initiative": "Inflige ses dégâts de combat avant son adversaire : si elle le détruit, elle ne subit aucun dégât.",
    "Double initiative": "Inflige ses dégâts de combat deux fois : d'abord avant son adversaire, puis en même temps que lui.",
    "Vigilance": "Attaquer ne l'engage pas : elle reste disponible pour bloquer et pour ses pouvoirs « Engager ».",
    "Piétinement": "Si ses dégâts dépassent les PV de la créature qui la bloque, l'excédent est infligé au héros adverse.",
    "Célérité": "Peut attaquer dès le tour où elle est jouée.",
    "Menace": "Ne peut être bloquée que par deux créatures ou plus.",
    "Lien de vie": "Les dégâts qu'elle inflige soignent votre héros du même montant.",
    "Bouclier divin": "Ignore la première source de dégâts qu'elle subit, puis perd le Bouclier.",
    "Régénération": "Récupère tous ses PV à la fin de chaque tour.",
    "Indestructible": "Ne peut pas être détruite, ni par des dégâts, ni par un effet « Détruire ».",
    "Immunité": "Ne subit aucun dégât et ne peut pas être affectée négativement par les pouvoirs adverses.",
    "Camouflage": "L'adversaire ne peut pas la cibler tant qu'elle n'a pas attaqué.",
    "Contact mortel": "Toute créature blessée par elle est détruite.",
    "Furie des vents": "Peut attaquer deux fois par tour.",
    "Méga-furie des vents": "Peut attaquer trois fois par tour.",
    "Insaisissable": "Ne peut pas être ciblée par les pouvoirs de l'adversaire.",
    "Renaissance": "La première fois qu'elle est détruite, elle revient en jeu avec 1 PV (et perd Renaissance).",
    "Défenseur": "Ne peut pas attaquer (son ATK est toujours 0).",
    "Enragé : +2 ATK tant que cette créature est blessée": "Tant qu'il lui manque des PV, elle gagne +2 ATK.",
}
DECLENCHEURS = [
    ("Cri de guerre : ", "Quand la carte est jouée : "),
    ("Râle d'agonie : ", "Quand la carte est détruite : "),
    ("Aura : ", "Tant que la carte est en jeu : "),
    ("Fin de votre tour : ", "À la fin de chacun de vos tours : "),
    ("Début de votre tour : ", "Au début de chacun de vos tours : "),
    ("Quand elle attaque : ", "Chaque fois que la carte attaque : "),
    ("Quand elle détruit une créature : ", "Chaque fois que la carte détruit une créature : "),
    ("Quand une autre créature alliée est détruite : ", "Chaque fois qu'une autre de vos créatures est détruite : "),
]
COUTS = {"Engager": "Engager (la carte s'épuise : une seule utilisation par tour)",
         "Sacrifier cette créature": "Sacrifier cette créature (la carte est détruite)",
         "Payer 2 PV": "Payer 2 PV (votre héros perd 2 PV)"}
TITRES_ACTIFS = {
    "degats": "Dégâts à une cible", "degats_zone": "Dégâts de zone (toutes les créatures ennemies)",
    "degats_face": "Dégâts au héros adverse", "soin": "Soin d'une créature alliée",
    "soin_zone": "Soin de toutes vos créatures", "drain": "Drain de PV du héros adverse",
    "pioche": "Pioche", "renfort": "Renfort temporaire d'une créature",
    "renfort_zone": "Renfort temporaire de toutes vos créatures", "croissance": "Croissance permanente",
    "invocation": "Invocation de jetons", "gel": "Gel", "dissipation": "Silence (retrait des capacités)",
    "bouclier": "Bouclier divin accordé", "immunite": "Indestructibilité temporaire",
    "rappel": "Renvoi en main", "defausse": "Défausse de l'adversaire",
    "destruction_cond": "Destruction conditionnelle", "destruction": "Destruction",
    "controle": "Contrôle temporaire", "vol_creature": "Contrôle permanent",
    "reanimation": "Réanimation", "reanimation_masse": "Réanimation de masse",
    "balayage": "Balayage (détruit toutes les autres créatures)", "mana": "Production de mana",
    "hors_catalogue": "Pouvoirs hors catalogue",
}
CATEGORIES_PASSIFS = ["Mots-clés", "Cris de guerre", "Râles d'agonie", "Auras", "Autres déclencheurs",
                      "Hors catalogue"]
LEXIQUE = [
    ("Mana", "ressource unique du jeu : N points au tour N (1 au tour 1, 2 au tour 2, etc.). Elle paie le coût "
             "d'invocation des cartes et le coût des pouvoirs actifs ; une réduction de coût ne descend pas sous 0 mana."),
    ("Coût d'invocation", "mana à payer pour jouer la carte (colonne Coût, de 1 à 10) : une carte de coût N se joue au "
                          "plus tôt au tour N. Plus une carte est puissante (stats et pouvoirs), plus elle coûte ; à coût "
                          "égal, une carte rare dispose de plus de puissance qu'une commune."),
    ("Engager", "coût particulier : la carte s'épuise ; elle ne peut plus attaquer ni payer un autre coût « Engager » "
                "avant votre prochain tour (une utilisation par tour)."),
    ("Sacrifier cette créature", "coût particulier : la carte est détruite pour payer le coût."),
    ("Payer 2 PV", "coût particulier : votre héros perd 2 PV."),
    ("Héros", "le joueur lui-même ; ses PV sont ses points de vie."),
    ("Cible", "une créature ou un héros, au choix du joueur, sauf précision."),
    ("Jeton n/n", "créature supplémentaire de n ATK et n PV, sans capacité."),
    ("Durée", "un bonus ou un effet sans durée précisée est permanent ; « jusqu'à la fin du tour » le rend temporaire."),
    ("Détruire", "envoie la créature au cimetière, quels que soient ses PV (sans effet sur Indestructible et Immunité)."),
    ("Geler", "la cible ne peut pas attaquer à son prochain tour."),
    ("Réduire au silence", "la créature perd toutes ses capacités."),
    ("Réanimer", "remet en jeu une créature du cimetière avec ses stats d'origine."),
    ("Voler N PV", "le héros adverse perd N PV et le vôtre en gagne N."),
    ("Dégâts de zone", "infligés à chacune des créatures concernées."),
]


def categorie_passif(a):
    if a.groupe == "hors_catalogue":
        return "Hors catalogue"
    if a.texte.startswith("Cri de guerre"):
        return "Cris de guerre"
    if a.texte.startswith("Râle d'agonie"):
        return "Râles d'agonie"
    if a.texte.startswith("Aura"):
        return "Auras"
    return "Mots-clés" if " : " not in a.texte else "Autres déclencheurs"


def decrire_passif(a):
    if a.texte in REGLES_PASSIFS:
        return REGLES_PASSIFS[a.texte]
    for prefixe, explication in DECLENCHEURS:
        if a.texte.startswith(prefixe):
            effet = a.texte[len(prefixe):]
            return explication + effet[0].lower() + effet[1:] + "."
    return "Pouvoir absent du catalogue du script : aucune description disponible."


def decrire_actif(a):
    """Retourne (explication du coût, explication de l'effet)."""
    if " : " not in a.texte:
        return "?", "Pouvoir absent du catalogue du script : aucune description disponible."
    cout, fonction = a.texte.split(" : ", 1)
    morceaux = [COUTS.get(m, m) for m in cout.split(" + ")]
    return " + ".join(morceaux), fonction + "."


# ============================================================================
# 5. Profils par rareté (paramètres à ajuster pour changer l'équilibrage)
#    niveaux   : poids des niveaux 1..10 (coûts observés à Hearthstone, en %)
#    passifs / actifs : probabilité d'avoir 0, 1 ou 2 aptitudes
#    paliers_* : probabilité de chaque palier (1 simple ... 5 ultime)
#    prime     : multiplicateur de puissance à niveau égal
#    plancher / plafond : total ATK+PV minimal / maximal (les grosses créatures
#                         sont réservées aux raretés hautes, comme en Magic)
# ============================================================================
PROFILS = {
    "commune": dict(
        niveaux=[14.6, 22.9, 24.0, 16.6, 10.6, 5.5, 2.9, 1.5, 0.7, 0.6],
        passifs=[0.08, 0.74, 0.18], actifs=[0.87, 0.13, 0.00],
        paliers_passifs={1: 0.80, 2: 0.20}, paliers_actifs={1: 0.80, 2: 0.20},
        prime=1.00, plancher=2, plafond=16),
    "rare": dict(
        niveaux=[7.1, 17.8, 24.2, 23.0, 13.6, 7.3, 3.0, 2.7, 0.5, 0.8],
        passifs=[0.04, 0.62, 0.34], actifs=[0.62, 0.36, 0.02],
        paliers_passifs={1: 0.35, 2: 0.50, 3: 0.15}, paliers_actifs={1: 0.30, 2: 0.60, 3: 0.10},
        prime=1.20, plancher=3, plafond=20),
    "epique": dict(
        niveaux=[5.0, 11.7, 20.2, 19.1, 16.0, 8.3, 7.6, 4.3, 3.4, 4.3],
        passifs=[0.02, 0.43, 0.55], actifs=[0.38, 0.52, 0.10],
        paliers_passifs={2: 0.30, 3: 0.50, 4: 0.20}, paliers_actifs={2: 0.35, 3: 0.50, 4: 0.15},
        prime=1.30, plancher=4, plafond=24),
    "legendaire": dict(
        niveaux=[1.1, 4.3, 11.3, 14.5, 15.5, 15.1, 14.1, 11.9, 7.7, 4.4],
        passifs=[0.00, 0.15, 0.85], actifs=[0.08, 0.47, 0.45],
        paliers_passifs={3: 0.35, 4: 0.50, 5: 0.15}, paliers_actifs={3: 0.35, 4: 0.50, 5: 0.15},
        prime=1.80, plancher=5, plafond=28),
    "mythique": dict(
        niveaux=[0, 0, 0, 0, 0, 0, 0, 2, 3, 4],
        passifs=[0.00, 0.00, 1.00], actifs=[0.00, 0.00, 1.00],
        paliers_passifs={4: 0.40, 5: 0.60}, paliers_actifs={4: 0.30, 5: 0.70},
        prime=2.60, plancher=14, plafond=30),
}

# Archétypes : (poids, part moyenne de l'ATK dans le total, étiquettes favorisées)
ARCHETYPES = {
    "equilibre": (0.30, 0.46, ()),
    "agressif": (0.22, 0.58, ("offense", "vitesse", "evasion")),
    "defensif": (0.20, 0.33, ("defense", "survie", "soin")),
    "controle": (0.14, 0.44, ("controle", "evasion", "pioche")),
    "soutien": (0.14, 0.40, ("soutien", "soin", "pioche", "mana")),
}


# ============================================================================
# 6. Génération
# ============================================================================
def puissance_totale(c):
    """Puissance d'une carte : ATK + PV + valeur de ses pouvoirs."""
    return c.attaque + c.vie + sum(a.valeur for a in c.passifs + c.actifs)


def cout_pour(rarete, puissance):
    """Coût d'invocation : niveau L tel que (2*L + 1) * prime de la rareté = puissance (inverse du budget
    utilisé pour fixer les stats), arrondi et borné. Une carte de coût N se joue au plus tôt au tour N."""
    niveau = (puissance / (PROFILS[rarete]["prime"] * ECHELLE_COUT) - 1) / 2
    return max(COUT_MIN, min(COUT_MAX, _arrondi(niveau)))


def signature(attaque, vie, passifs, actifs):
    """Identité d'une carte : deux cartes de même signature sont identiques."""
    return (attaque, vie, tuple(sorted(a.texte for a in passifs)), tuple(sorted(a.texte for a in actifs)))


def compatible(candidate, deja):
    for b in deja:
        if candidate.groupe == b.groupe or frozenset((candidate.groupe, b.groupe)) in CONFLITS:
            return False
        if candidate.effet and candidate.effet == b.effet:
            return False
    return True


def tirer_aptitudes(rng, par_palier, n, poids_paliers, favorites, deja=()):
    """Tire n aptitudes compatibles entre elles (et avec `deja`) ; le palier suit poids_paliers."""
    choisies = []
    paliers, poids = list(poids_paliers), list(poids_paliers.values())
    for _ in range(n):
        palier = rng.choices(paliers, weights=poids)[0]
        for decalage in (0, 1, -1, 2, -2, 3, -3, 4, -4):   # palier voisin si le palier tiré est épuisé
            candidats = [a for a in par_palier.get(palier + decalage, ())
                         if compatible(a, list(deja) + choisies)]
            if candidats:
                w = [a.poids * (1 + 2 * len(a.tags & favorites)) for a in candidats]
                choisies.append(rng.choices(candidats, weights=w)[0])
                break
    return sorted(choisies, key=lambda a: (-a.valeur, a.texte))


def creer_carte(rng, rarete, vus, compteur):
    prof = PROFILS[rarete]
    noms_arch = list(ARCHETYPES)
    poids_arch = [ARCHETYPES[a][0] for a in noms_arch]
    for _ in range(MAX_ESSAIS):
        arche = rng.choices(noms_arch, weights=poids_arch)[0]
        _, part_atk, favorites = ARCHETYPES[arche]
        favorites = frozenset(favorites)
        n_pass = rng.choices((0, 1, 2), weights=prof["passifs"])[0]
        n_act = rng.choices((0, 1, 2), weights=prof["actifs"])[0]
        passifs = tirer_aptitudes(rng, PASSIFS_PAR_PALIER, n_pass, prof["paliers_passifs"], favorites)
        actifs = tirer_aptitudes(rng, ACTIFS_PAR_PALIER, n_act, prof["paliers_actifs"], favorites, passifs)
        if len(passifs) < n_pass or len(actifs) < n_act:     # combinaison impossible : on retire
            continue

        # Niveau (coût caché) : assez haut pour payer les aptitudes avec le plancher de stats.
        valeur = sum(a.valeur for a in passifs + actifs)
        niveau_min = max(1, math.ceil(((valeur + prof["plancher"]) / prof["prime"] - 1) / 2))
        poids_niv = [w if niv >= niveau_min else 0 for niv, w in enumerate(prof["niveaux"], start=1)]
        niveau = rng.choices(range(1, 11), weights=poids_niv)[0] if sum(poids_niv) else 10

        # Total de stats = puissance disponible (courbe « vanille » 2*niveau+1, fois la prime)
        # moins la valeur des aptitudes.
        puissance = (2 * niveau + 1) * prof["prime"]
        total = _arrondi(puissance - valeur) + rng.choice((-1, 0, 0, 0, 1))
        total = min(prof["plafond"], max(prof["plancher"], total))

        # Répartition ATK / PV selon l'archétype.
        part = min(0.85, max(0.0, rng.gauss(part_atk, 0.08)))
        attaque = min(total - 1, _arrondi(total * part))
        if any(a.groupe == "defenseur" for a in passifs):
            attaque = 0
        elif any(a.tags & {"offense", "vitesse"} for a in passifs):
            attaque = max(1, attaque)
        vie = total - attaque

        sig = signature(attaque, vie, passifs, actifs)
        if sig in vus:
            compteur["doublons_evites"] += 1
            continue
        vus.add(sig)
        return Carte(rarete, attaque, vie, passifs, actifs, cout_pour(rarete, attaque + vie + valeur))
    raise RuntimeError(f"impossible de trouver une carte inédite de rareté « {NOMS[rarete]} » après "
                       f"{MAX_ESSAIS} essais : il y a trop de cartes de cette rareté pour le catalogue "
                       f"de pouvoirs (élargissez FAMILLES_ACTIVES / construire_passifs).")


def generer_nouvelles(graine, demandes, vus, compteur):
    """demandes : liste de (index de ligne, rareté, identifiant du membre).
    Chaque carte a son propre tirage (graine + identifiant) : elle ne dépend pas de la place du membre
    dans le fichier. Les raretés hautes d'abord : ce sont elles qui ont le moins de choix."""
    par_rarete = {r: [] for r in RARETES}
    for i, rarete, ident in demandes:
        par_rarete[rarete].append((i, ident))
    cartes = {}
    for rarete in reversed(RARETES):
        for i, ident in par_rarete[rarete]:
            cartes[i] = creer_carte(random.Random(f"{graine}:{ident}"), rarete, vus, compteur)
    return cartes


# ============================================================================
# 7. Fichiers : users.csv, cache.json, pouvoirs.txt
# ============================================================================
def lire_csv(chemin):
    """Retourne (en-tête, [(n° de ligne, champs)], séparateur, fin de ligne, BOM)."""
    brut = Path(chemin).read_bytes()
    bom = brut.startswith(b"\xef\xbb\xbf")
    try:
        texte = brut.decode("utf-8-sig")
    except UnicodeDecodeError:
        sys.exit(f"{chemin} n'est pas encodé en UTF-8 : réenregistrez-le en UTF-8 puis relancez.")
    terminateur = "\r\n" if "\r\n" in texte else "\n"
    sep = max(",;\t|", key=texte.split("\n", 1)[0].count)
    lecteur = csv.reader(io.StringIO(texte, newline=""), delimiter=sep)
    lignes = [(lecteur.line_num, ligne) for ligne in lecteur if ligne]     # lignes vides ignorées
    if not lignes:
        sys.exit(f"{chemin} est vide.")
    return lignes[0][1], lignes[1:], sep, terminateur, bom


def ecrire_csv(chemin, entete, lignes, sep, terminateur, bom):
    chemin = Path(chemin)
    tmp = chemin.with_name(chemin.name + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig" if bom else "utf-8") as f:
        w = csv.writer(f, delimiter=sep, lineterminator=terminateur)
        w.writerow(entete)
        w.writerows(lignes)
    os.replace(tmp, chemin)


def aptitude_depuis_texte(texte, actif):
    """Retrouve l'aptitude du catalogue à partir de son texte ; sinon en fabrique une « hors catalogue »."""
    texte = texte.strip()
    if texte in PAR_TEXTE:
        return PAR_TEXTE[texte]
    m = re.match(r"^(\d+) mana", texte) if actif else None
    return Aptitude(texte, 0.0, 1, frozenset(), 1.0, "hors_catalogue", int(m.group(1)) if m else 0, None)


def carte_existante(ligne, idx, rarete, num, lire_cout=True):
    """Carte déjà inscrite dans la ligne, ou None si Attaque/Vie sont vides.
    Son coût vaut None s'il n'est pas (ou plus) à conserver : il sera alors calculé."""
    atk, vie = ligne[idx["Attaque"]].strip(), ligne[idx["Vie"]].strip()
    if not atk or not vie:
        return None
    try:
        atk, vie = int(atk), int(vie)
    except ValueError:
        sys.exit(f"ligne {num} : Attaque/Vie doivent être des nombres entiers (trouvé « {atk} » / « {vie} »).")
    passifs = [aptitude_depuis_texte(ligne[idx[c]], False) for c in ("Passif 1", "Passif 2") if ligne[idx[c]].strip()]
    actifs = [aptitude_depuis_texte(ligne[idx[c]], True) for c in ("Actif 1", "Actif 2") if ligne[idx[c]].strip()]
    cout, texte_cout = None, (ligne[idx["Coût"]].strip() if lire_cout else "")
    if texte_cout:
        try:
            cout = int(texte_cout)
        except ValueError:
            sys.exit(f"ligne {num} : Coût doit être un nombre entier (trouvé « {texte_cout} »).")
    return Carte(rarete, atk, vie, passifs, actifs, cout)


def lire_cache(chemin):
    """Retourne (contenu brut, dictionnaire) ou (None, None) si le fichier manque ou est illisible."""
    try:
        brut = Path(chemin).read_bytes().decode("utf-8")
        cache = json.loads(brut)
    except (OSError, ValueError):
        return None, None
    return (brut, cache) if isinstance(cache, dict) else (None, None)


def maj_cache(chemin, brut, cache, comptes):
    """Ajoute/actualise « pouvoirs_counts » en respectant le format du fichier (indentation, fins de ligne)."""
    nouveau = dict(sorted(comptes.items()))
    elements = list(cache.items())
    for i, (cle, _) in enumerate(elements):
        if cle == "pouvoirs_counts":
            elements[i] = (cle, nouveau)
            break
    else:
        pos = next((i for i, (cle, _) in enumerate(elements) if cle > "pouvoirs_counts"), len(elements))
        elements.insert(pos, ("pouvoirs_counts", nouveau))
    texte = json.dumps(dict(elements), indent=2, ensure_ascii=False)
    crlf = "\r\n" in brut
    if crlf:
        texte = texte.replace("\n", "\r\n")
    if brut.endswith("\n"):
        texte += "\r\n" if crlf else "\n"
    if texte == brut:
        return False
    with open(chemin, "w", newline="", encoding="utf-8") as f:
        f.write(texte)
    return True


# ============================================================================
# 8. Résumé et pouvoirs.txt
# ============================================================================
def fr(x, decimales=1):
    return f"{x:.{decimales}f}".replace(".", ",")


def moyenne(valeurs):
    valeurs = list(valeurs)
    return sum(valeurs) / len(valeurs) if valeurs else 0.0


def pearson(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(sxx * syy)


def lignes_resume(cartes):
    def nb(x, largeur, decimales=2):
        return fr(x, decimales).rjust(largeur)

    lignes = [f"{'rareté':<11}{'cartes':>8}{'ATK':>7}{'PV':>7}{'total':>8}{'coût':>7}{'passifs':>9}{'actifs':>8}"
              f"{'coût actifs':>13}{'puissance':>11}{'sans pouvoir':>14}"]
    blocs = {r: [c for c in cartes if c.rarete == r] for r in RARETES}
    for rarete in RARETES:
        bloc = blocs[rarete]
        if not bloc:
            continue
        cout_actifs = [a.cout for c in bloc for a in c.actifs]
        vides = 100 * sum(1 for c in bloc if not c.passifs and not c.actifs) / len(bloc)
        lignes.append(f"{NOMS[rarete]:<11}{len(bloc):>8}{nb(moyenne(c.attaque for c in bloc), 7)}"
                      f"{nb(moyenne(c.vie for c in bloc), 7)}{nb(moyenne(c.attaque + c.vie for c in bloc), 8)}"
                      f"{nb(moyenne(c.cout for c in bloc), 7)}"
                      f"{nb(moyenne(len(c.passifs) for c in bloc), 9)}{nb(moyenne(len(c.actifs) for c in bloc), 8)}"
                      f"{nb(moyenne(cout_actifs), 13)}{nb(moyenne(puissance_totale(c) for c in bloc), 11)}"
                      f"{(fr(vides) + ' %').rjust(14)}")

    plage = range(COUT_MIN, COUT_MAX + 1)
    lignes += ["", "Courbe de coûts (nombre de cartes par coût d'invocation, en mana)",
               f"{'coût':<11}" + "".join(f"{k:>6}" for k in plage)]
    hors_plage = 0
    for rarete in RARETES:
        if blocs[rarete]:
            compte = Counter(c.cout for c in blocs[rarete])
            hors_plage += sum(n for k, n in compte.items() if k not in plage)
            lignes.append(f"{NOMS[rarete]:<11}" + "".join(f"{compte[k]:>6}" for k in plage))
    if hors_plage:
        lignes.append(f"({hors_plage} cartes ont un coût hors de {COUT_MIN}-{COUT_MAX}, saisi à la main)")

    rang = {r: i for i, r in enumerate(RARETES)}
    x = [rang[c.rarete] for c in cartes]
    if len(set(x)) > 1:
        mesures = (("stats (ATK+PV)", [c.attaque + c.vie for c in cartes]),
                   ("nombre de pouvoirs", [len(c.passifs) + len(c.actifs) for c in cartes]),
                   ("puissance totale", [puissance_totale(c) for c in cartes]),
                   ("coût", [c.cout for c in cartes]))
        morceaux = []
        for nom, y in mesures:
            r = pearson(x, y)
            if r is not None:
                morceaux.append(f"{nom} r = {fr(r, 2)}")
        lignes += ["", "Corrélation de Pearson avec le rang de rareté : " + " ; ".join(morceaux)]
    r_global = pearson([puissance_totale(c) for c in cartes], [c.cout for c in cartes])
    if r_global is not None:
        par_rarete = []
        for rarete in RARETES:
            if len(blocs[rarete]) >= 10:
                r = pearson([puissance_totale(c) for c in blocs[rarete]], [c.cout for c in blocs[rarete]])
                if r is not None:
                    par_rarete.append(f"{NOMS[rarete]} {fr(r, 2)}")
        lignes.append(f"Coût et puissance : r = {fr(r_global, 2)} sur l'ensemble" +
                      (" ; à rareté égale : " + " · ".join(par_rarete) if par_rarete else ""))
    return lignes


def contenu_pouvoirs(cartes, source, graine):
    """Texte de pouvoirs.txt : tous les pouvoirs présents sur les cartes, avec leurs effets."""
    comptes_p, comptes_a = Counter(), Counter()
    rep = defaultdict(Counter)
    apt_p, apt_a = {}, {}
    for c in cartes:
        for a in c.passifs:
            comptes_p[a.texte] += 1; rep[a.texte][c.rarete] += 1; apt_p[a.texte] = a
        for a in c.actifs:
            comptes_a[a.texte] += 1; rep[a.texte][c.rarete] += 1; apt_a[a.texte] = a
    par_rarete = Counter(c.rarete for c in cartes)

    def detail(a, n):
        r = " ".join(f"{ABREV[k]}{rep[a.texte][k]}" for k in RARETES if rep[a.texte][k])
        return f"palier {a.palier} · valeur {fr(a.valeur)} · {n} carte{'s' if n > 1 else ''} ({r})"

    L = ["POUVOIRS DES CARTES", "=" * 19, "",
         f"Source : {source} - {len(cartes)} cartes ("
         + " · ".join(f"{par_rarete[r]} {NOMS[r]}s" for r in RARETES if par_rarete[r]) + ")",
         f"Généré par gencara.py (graine {graine}) : {len(apt_p)} pouvoirs passifs distincts (attribués "
         f"{sum(comptes_p.values())} fois) et {len(apt_a)} pouvoirs actifs distincts (attribués "
         f"{sum(comptes_a.values())} fois).",
         "", "Raretés : " + " · ".join(f"{ABREV[r]} {NOMS[r]}" for r in RARETES),
         "Palier : 1 simple · 2 courant · 3 avancé · 4 puissant · 5 ultime",
         "Valeur : coût du pouvoir en points de stats (1 point = 1 ATK ou 1 PV) ; plus elle est haute, plus le pouvoir "
         "est fort et plus il réduit les stats de la carte (une valeur négative est une contrainte : la carte gagne des stats).",
         "Entre parenthèses : nombre de cartes par rareté qui ont ce pouvoir.",
         "", "RÉSUMÉ PAR RARETÉ", "-" * 17] + lignes_resume(cartes) + ["", "LEXIQUE", "-" * 7]
    L += [f"  {terme} : {definition}" for terme, definition in LEXIQUE]

    titre_p = f"POUVOIRS PASSIFS ({len(apt_p)})"
    L += ["", "", titre_p, "=" * len(titre_p)]
    for categorie in CATEGORIES_PASSIFS:
        membres = sorted((a for a in apt_p.values() if categorie_passif(a) == categorie),
                         key=lambda a: (a.palier, a.valeur, a.texte))
        if not membres:
            continue
        L += ["", f"--- {categorie} ({len(membres)}) ---"]
        for a in membres:
            L += [f"• {a.texte}   [{detail(a, comptes_p[a.texte])}]", f"    Effet : {decrire_passif(a)}"]

    titre_a = f"POUVOIRS ACTIFS ({len(apt_a)})"
    L += ["", "", titre_a, "=" * len(titre_a),
          "Un pouvoir actif s'écrit « coût : fonction » ; le joueur le déclenche en payant son coût."]
    ordre = [g for g, *_ in FAMILLES_ACTIVES] + ["mana", "hors_catalogue"]
    familles = sorted({a.groupe for a in apt_a.values()}, key=lambda g: ordre.index(g) if g in ordre else len(ordre))
    for groupe in familles:
        membres = sorted((a for a in apt_a.values() if a.groupe == groupe), key=lambda a: (a.valeur, a.cout, a.texte))
        L += ["", f"--- {TITRES_ACTIFS.get(groupe, groupe)} ({len(membres)}) ---"]
        for a in membres:
            cout, effet = decrire_actif(a)
            L += [f"• {a.texte}   [{detail(a, comptes_a[a.texte])}]", f"    Coût : {cout}", f"    Effet : {effet}"]
    return L


# ============================================================================
# 9. Programme principal
# ============================================================================
def lire_arguments(argv):
    p = argparse.ArgumentParser(
        description="Attribue une carte (attaque, vie, passifs, actifs, coût d'invocation) à chaque ligne de "
                    "users.csv selon sa rareté, et écrit pouvoirs.txt.")
    p.add_argument("entree", nargs="?", default="users.csv", help="fichier CSV des membres (défaut : users.csv)")
    p.add_argument("-o", "--sortie", default=None,
                   help="CSV écrit (défaut : le fichier d'entrée, mis à jour sur place avec une copie .bak)")
    p.add_argument("--graine", type=int, default=42, help="graine aléatoire (défaut : 42)")
    p.add_argument("--regenerer", action="store_true",
                   help="refait toutes les cartes, même celles déjà présentes dans le fichier")
    p.add_argument("--recalculer-couts", action="store_true",
                   help="recalcule le coût de toutes les cartes sans toucher aux cartes elles-mêmes")
    p.add_argument("--pouvoirs", default=None, help="fichier des pouvoirs (défaut : pouvoirs.txt à côté du CSV écrit)")
    p.add_argument("--cache", default=None, help="cache.json à recouper et compléter (défaut : à côté du CSV lu)")
    p.add_argument("--sans-cache", action="store_true", help="ne lit ni ne modifie cache.json")
    return p.parse_args(argv)


def main(argv=None):
    for flux in (sys.stdout, sys.stderr):       # console non UTF-8 (Windows, redirections) : ne jamais planter
        try:
            flux.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    args = lire_arguments(argv)
    entree = Path(args.entree)
    if not entree.is_file():
        sys.exit(f"Fichier introuvable : {entree}")
    sortie = Path(args.sortie) if args.sortie else entree
    chemin_pouvoirs = Path(args.pouvoirs) if args.pouvoirs else sortie.with_name("pouvoirs.txt")
    chemin_cache = Path(args.cache) if args.cache else entree.with_name("cache.json")

    # --- 1. Lecture et comptage ------------------------------------------------
    entete, lignes, sep, terminateur, bom = lire_csv(entree)
    cles = [normaliser(h).replace(" ", "") for h in entete]
    if "rarete" not in cles:
        sys.exit(f"Colonne « Rareté » introuvable dans {entree.name} (colonnes : {', '.join(entete)}).")
    idx_rarete = cles.index("rarete")
    idx_id = next((cles.index(c) for c in ("iddiscord", "id") if c in cles), None)
    nb_colonnes_origine = len(entete)

    for num, ligne in lignes:
        if len(ligne) > nb_colonnes_origine:
            sys.exit(f"ligne {num} : {len(ligne)} champs pour {nb_colonnes_origine} colonnes.")
    libelles = Counter(ligne[idx_rarete].strip() if len(ligne) > idx_rarete else "" for _, ligne in lignes)
    raretes, inconnues = [], []
    for num, ligne in lignes:
        valeur = ligne[idx_rarete] if len(ligne) > idx_rarete else ""
        cle = ALIAS_RARETE.get(normaliser(valeur))
        raretes.append(cle)
        if cle is None:
            inconnues.append((num, valeur))
    if inconnues:
        details = "\n".join(f"  ligne {n} : « {v} »" for n, v in inconnues[:10])
        sys.exit(f"Raretés inconnues dans {entree.name} ({len(inconnues)} lignes ; attendues : "
                 f"{', '.join(n.capitalize() for n in NOMS.values())}) :\n{details}")
    ids = [ligne[idx_id].strip() for _, ligne in lignes] if idx_id is not None else []
    print(f"{entree.name} : {len(lignes)} lignes de données = {len(lignes)} membres Discord"
          + (f" ({len(set(ids))} identifiants distincts)" if ids else ""))
    rang_rarete = {r: i for i, r in enumerate(RARETES)}
    par_rang = sorted(libelles.items(), key=lambda kv: rang_rarete[ALIAS_RARETE[normaliser(kv[0])]])
    print("Raretés lues dans le fichier : " + " · ".join(f"{k} {v}" for k, v in par_rang))
    if ids and len(set(ids)) < len(ids):
        print(f"Attention : {len(ids) - len(set(ids))} identifiants en double : les membres concernés recevront quand "
              f"même chacun une carte distincte.")

    # --- 2. cache.json : recoupement des raretés -------------------------------
    brut_cache, cache = (None, None) if args.sans_cache else lire_cache(chemin_cache)
    if cache is not None:
        attendu = cache.get("raretes_counts")
        if isinstance(attendu, dict):
            if {k: v for k, v in attendu.items() if v} == dict(libelles):
                print(f"{chemin_cache.name} : raretes_counts identique aux raretés du fichier.")
            else:
                print(f"Attention : {chemin_cache.name} : raretes_counts ({dict(attendu)}) diffère des raretés du fichier "
                      f"({dict(libelles)}) ; c'est le fichier CSV qui fait foi.")
    elif not args.sans_cache:
        print(f"{chemin_cache.name} : absent ou illisible, ignoré.")

    # --- 3. Colonnes de carte, cartes existantes -----------------------------
    idx = {}
    for nom in COLONNES_CARTE:
        cle = normaliser(nom).replace(" ", "")
        if cle not in cles:
            entete.append(nom)
            cles.append(cle)
        idx[nom] = cles.index(cle)
    entete_modifie = len(entete) != nb_colonnes_origine
    for _, ligne in lignes:
        ligne += [""] * (len(entete) - len(ligne))

    existantes, vus, compteur = {}, set(), Counter()
    if not args.regenerer:
        for i, ((num, ligne), rarete) in enumerate(zip(lignes, raretes)):
            carte = carte_existante(ligne, idx, rarete, num, lire_cout=not args.recalculer_couts)
            if carte:
                existantes[i] = carte
                vus.add(signature(carte.attaque, carte.vie, carte.passifs, carte.actifs))

    # --- 4. Génération pour les lignes sans carte -------------------------------
    demandes = [(i, rarete, ids[i] if ids and ids[i] else f"ligne{lignes[i][0]}")
                for i, rarete in enumerate(raretes) if i not in existantes]
    try:
        nouvelles = generer_nouvelles(args.graine, demandes, vus, compteur)
    except RuntimeError as erreur:
        sys.exit(f"Erreur : {erreur}")
    for i, carte in nouvelles.items():
        textes = [carte.passifs[k].texte if k < len(carte.passifs) else "" for k in range(2)] + \
                 [carte.actifs[k].texte if k < len(carte.actifs) else "" for k in range(2)]
        for nom, valeur in zip(COLONNES_CARTE, [str(carte.attaque), str(carte.vie)] + textes + [str(carte.cout)]):
            lignes[i][1][idx[nom]] = valeur

    # --- 5. Coût d'invocation des cartes déjà présentes ------------------------------
    # Un coût déjà écrit est conservé ; un coût absent (ou --recalculer-couts) est calculé d'après la carte.
    couts_calcules = 0
    for i, carte in list(existantes.items()):
        if carte.cout is None:
            carte = carte._replace(cout=cout_pour(carte.rarete, puissance_totale(carte)))
            existantes[i] = carte
            if lignes[i][1][idx["Coût"]].strip() != str(carte.cout):
                lignes[i][1][idx["Coût"]] = str(carte.cout)
                couts_calcules += 1
    cartes = [existantes[i] if i in existantes else nouvelles[i] for i in range(len(lignes))]

    doublons = sum(1 for n in Counter(signature(c.attaque, c.vie, c.passifs, c.actifs) for c in cartes).values() if n > 1)
    for c in cartes:
        if c.attaque < 0 or c.vie < 1 or len(c.passifs) > 2 or len(c.actifs) > 2:
            sys.exit("Erreur interne : carte invalide.")

    # --- 6. Écriture ----------------------------------------------------------
    ecrit = []
    if nouvelles or couts_calcules or entete_modifie or sortie != entree:
        if sortie == entree:
            copie = entree.with_name(entree.name + ".bak")
            if not copie.exists():
                shutil.copy2(entree, copie)
                ecrit.append(f"copie de sauvegarde {copie.name}")
        ecrire_csv(sortie, entete, [ligne for _, ligne in lignes], sep, terminateur, bom)
        ecrit.append(sortie.name)
    texte_pouvoirs = terminateur.join(contenu_pouvoirs(cartes, sortie.name, args.graine)) + terminateur
    with open(chemin_pouvoirs, "w", newline="", encoding="utf-8") as f:
        f.write(texte_pouvoirs)
    ecrit.append(chemin_pouvoirs.name)
    if cache is not None:
        comptes = Counter(a.texte for c in cartes for a in c.passifs + c.actifs)
        if maj_cache(chemin_cache, brut_cache, cache, comptes):
            ecrit.append(f"{chemin_cache.name} (clé pouvoirs_counts)")

    # --- 7. Résumé --------------------------------------------------------------
    print(f"\nCartes : {len(existantes)} déjà présentes (conservées), {len(nouvelles)} générées "
          f"(graine {args.graine} ; {compteur['doublons_evites']} tirages écartés car déjà existants).")
    print(f"Coûts d'invocation : {len(nouvelles) + couts_calcules} calculés d'après la puissance et la rareté, "
          f"{len(existantes) - couts_calcules} conservés.")
    if doublons:
        print(f"Attention : {doublons} cartes en double déjà présentes dans le fichier (conservées telles quelles).")
    print()
    print("\n".join(lignes_resume(cartes)))
    print("\nFichiers écrits : " + ", ".join(ecrit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
