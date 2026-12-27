#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Preuve d'envoi du coupon du jour sur Telegram : dernière étape du flux « Coupon du jour sur Telegram ».

Une course verte ne prouve pas que le coupon est parti (elle est verte aussi quand il n'y avait plus rien à faire). Ce
contrôle passe la course au ROUGE (GitHub prévient alors par courriel) tant que l'envoi du jour n'est pas confirmé.

Envoi confirmé : le journal contient le numéro de message rendu par Telegram ET la page publique de ce message
(t.me/<canal>/<numéro>) montre bien le coupon d'aujourd'hui. Lecture seule : ce script n'envoie rien, n'écrit rien et
n'utilise aucun jeton.

Rouge : aucun envoi après 06:40 à Douala ou rattrapage dépassé, refus de Telegram, issue incertaine, message introuvable.
Vert  : envoi confirmé ; aucun match à publier aujourd'hui ; trop tôt, ou nouvel essai prévu avant 06:40 (écrit en clair).
Usage : python3 calendrier/verifier_envoi.py [--dossier DIR]
"""
import argparse
import datetime as dt
import html
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telegram_coupon as T

DEBUT = dt.time(5, 2)           # UTC : 06:02 à Douala, premier envoi possible
DERNIER_ESSAI = dt.time(5, 40)  # UTC : 06:40 à Douala ; le dernier réveil du matin arrive à 06:43
A_L_HEURE = dt.time(5, 30)      # UTC : envoyé après 06:30 à Douala = signalé « en retard »
CANAL = T.CANAL.lstrip("@")
CONFIRME, RIEN, ATTENTE, ALERTE = "ENVOI CONFIRMÉ", "RIEN À ENVOYER", "PAS ENCORE ENVOYÉ", "ENVOI NON CONFIRMÉ"


def lire(url):
    """Texte d'une page publique de Telegram, ou None si elle n'a pas pu être lue."""
    try:
        code, page = T.http(url)
    except OSError:
        return None
    return html.unescape(page) if code == 200 and "tgme_widget_message" in page else None


def titre(jour):
    return f"COUPON DU JOUR — {T.jour_long(jour)}"


def juger(coupon, journal, maintenant, lire=lire, pause=time.sleep):
    """(état, phrase). Seul ALERTE passe la course au rouge."""
    utc = maintenant.astimezone(dt.timezone.utc)
    auj = maintenant.astimezone(T.DOUALA).date().isoformat()
    if journal is None:
        return ALERTE, "journal des envois illisible"
    e = next((x for x in journal["envois"] if x.get("jour") == auj), None)
    if e and e.get("etat") == "envoye":
        n = e.get("message_id")
        if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
            return ALERTE, f"le journal dit « envoyé » sans numéro de message ({n})"
        page = None
        for essai in range(3):   # la page publique peut suivre l'envoi de quelques secondes
            page = lire(f"https://t.me/{CANAL}/{n}?embed=1&mode=tme")
            if page and f'data-post="{CANAL}/{n}"' in page and titre(auj) in page:
                le = T.instant(e["le"])
                retard = "" if le.time() <= A_L_HEURE else " EN RETARD"
                return CONFIRME, f"message {n} visible dans @{CANAL}, parti à {le.astimezone(T.DOUALA):%H:%M} (Douala){retard}"
            if essai < 2:
                pause(10)
        if page is None:
            return CONFIRME, f"Telegram a donné le numéro {n}, mais sa page publique n'a pas pu être lue (à regarder dans le canal)"
        return ALERTE, f"le message {n} n'est pas visible dans @{CANAL}, ou ce n'est pas le coupon du {auj}"
    if e:   # réservé, refusé ou réponse jamais reçue : la page publique du canal tranche
        page = lire(f"https://t.me/s/{CANAL}")
        if page and titre(auj) in page:
            return CONFIRME, f"réponse de Telegram non reçue (« {e.get('etat')} »), mais le coupon du {auj} est visible dans @{CANAL}"
        return ALERTE, f"coupon du {auj} : état « {e.get('etat')} » ({e.get('motif') or 'aucune réponse enregistrée'})"
    if utc.time() < DEBUT:
        return ATTENTE, "trop tôt : l'envoi commence à 06:02 à Douala"
    c = coupon if isinstance(coupon, dict) else {}
    if c.get("jour") == auj and c.get("matchs") == []:
        return RIEN, f"aucun match assez fiable le {auj} : le site n'affiche aucun pronostic"
    try:
        T.coupon_du_jour(c, maintenant)
        motif = "le coupon pouvait partir, mais aucun envoi n'est enregistré"
    except T.Arret as err:
        motif = str(err)
    if utc.time() < DERNIER_ESSAI and "rattrapage dépassé" not in motif:
        return ATTENTE, f"{motif} ; nouvel essai prévu avant 06:45 à Douala"
    return ALERTE, f"aucun envoi enregistré pour le {auj} : {motif}"


def main(argv=None, horloge=None, lire=lire, pause=time.sleep):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dossier", default=T.ICI)
    a = ap.parse_args(argv)
    try:
        with open(os.path.join(a.dossier, "coupon.json"), encoding="utf-8") as f:
            coupon = json.load(f)
    except (OSError, ValueError):
        coupon = None
    etat, phrase = juger(coupon, T.lire_journal(os.path.join(a.dossier, "telegram-envois.json")),
                         horloge() if horloge else dt.datetime.now(dt.timezone.utc), lire, pause)
    marque = "error" if etat == ALERTE else "warning" if etat == ATTENTE or "EN RETARD" in phrase or "à regarder" in phrase else "notice"
    print(f"::{marque} title={etat}::{phrase}")
    return 1 if etat == ALERTE else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    sys.exit(main())
