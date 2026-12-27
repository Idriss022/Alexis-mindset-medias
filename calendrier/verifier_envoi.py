#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Preuve d'envoi du coupon du jour sur Telegram : dernière étape du flux « Coupon du jour sur Telegram ».

Une course verte ne prouve pas que le coupon est parti. Ce contrôle relit le message dans le canal public et compare son
contenu au coupon du jour. Une absence de preuve n'est JAMAIS une confirmation. Lecture seule : il n'envoie rien, n'écrit
rien et n'utilise aucun jeton.

État (titre de l'annotation)   Code  Course  Ce qui est prouvé
ENVOI CONFIRMÉ                 0     verte   le message est visible ET ses matchs et pronostics sont ceux du coupon du jour
RIEN À ENVOYER                 0     verte   aucun match assez fiable aujourd'hui
PAS ENCORE ENVOYÉ              0     verte   avant 06:40 à Douala : un nouvel essai est prévu (avertissement)
COUPON NON ENVOYÉ              1     ROUGE   refus de Telegram, ou aucun envoi enregistré
MESSAGE INTROUVABLE            1     ROUGE   Telegram répond, mais le message attendu n'est pas dans le canal
CONTENU DIFFÉRENT              1     ROUGE   le message est visible, mais ce n'est pas le coupon du jour
ENVOI NON VÉRIFIÉ              3     ROUGE   Telegram ou le journal est illisible après plusieurs lectures : on ne sait pas
Usage : python3 calendrier/verifier_envoi.py [--dossier DIR]
"""
import argparse
import datetime as dt
import hashlib
import html
import http.client
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telegram_coupon as T

# Heures de Douala (jamais UTC : entre minuit et 1 h à Douala, UTC est encore la veille).
DEBUT = dt.time(6, 2)           # premier envoi possible
A_L_HEURE = dt.time(6, 30)      # envoyé plus tard = signalé « en retard »
DERNIER_ESSAI = dt.time(6, 40)  # le dernier réveil du matin arrive à 06:43
PAUSES = (5, 10, 20, 40)        # secondes entre deux lectures de Telegram : 5 lectures au plus (le flux s'arrête à 6 min)
CANAL = T.CANAL.lstrip("@")
CONFIRME, RIEN, ATTENTE = "ENVOI CONFIRMÉ", "RIEN À ENVOYER", "PAS ENCORE ENVOYÉ"
NON_ENVOYE, INTROUVABLE, DIFFERENT, NON_VERIFIE = "COUPON NON ENVOYÉ", "MESSAGE INTROUVABLE", "CONTENU DIFFÉRENT", "ENVOI NON VÉRIFIÉ"
CODES = {CONFIRME: 0, RIEN: 0, ATTENTE: 0, NON_ENVOYE: 1, INTROUVABLE: 1, DIFFERENT: 1, NON_VERIFIE: 3}   # 2 = option inconnue (argparse)


def lire(url):
    """(page, "") si Telegram a vraiment répondu, sinon (None, raison)."""
    try:
        code, page = T.http(url)
    except (OSError, http.client.HTTPException) as err:
        return None, type(err).__name__
    if code != 200:
        return None, f"HTTP {code}"
    # Réponse attendue : un message, ou le refus explicite « Post not found ». Toute autre page ne prouve rien.
    return (page, "") if f'data-post="{CANAL}/' in page or "Post not found" in page else (None, "page inattendue")


def textes(page):
    """{numéro: texte visible} des messages d'une page publique de Telegram (sans les citations)."""
    blocs, trouves = page.split(f'data-post="{CANAL}/')[1:], {}
    for b in blocs:
        n, t = re.match(r"(\d+)\"", b), re.search(r'<div class="tgme_widget_message_text js-message_text"[^>]*>(.*?)</div>', b, re.S)
        if n:   # message sans texte (photo…) : texte vide, donc jamais pris pour le coupon
            trouves[int(n[1])] = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", t[1]))) if t else ""
    return trouves


def titre(jour):
    return f"COUPON DU JOUR — {T.jour_long(jour)}"


def lignes(texte):
    """Les matchs et les pronostics d'un message, dans l'ordre."""
    return [" ".join(x.split()) for x in texte.split("\n") if re.match(r"\d+\) |Pronostic : ", x)]


def attendu(coupon, jour, hockey):
    """Ces mêmes lignes d'après le coupon du jour, ou None si le fichier n'est pas (ou plus) celui de ce jour."""
    if not isinstance(coupon, dict) or coupon.get("jour") != jour:
        return None
    M = coupon.get("matchs")
    if not isinstance(M, list) or not M or not all(isinstance(m, dict) and T.valide(m) for m in M):
        return None
    return lignes("\n".join(f"{i}) {m['dom']} – {m['ext']}\nPronostic : {T.pari(m, hockey)} ({T.nb(m['p'] * 100, 0)} %)" for i, m in enumerate(M, 1)))


def conforme(texte, jour, voulu, empreinte):
    """True / False, ou None si rien ne permet de comparer. Le lendemain est préparé dès 23:47 : le coupon du jour n'est
    alors plus dans le fichier, et c'est l'empreinte du texte envoyé (gardée dans le journal) qui sert de référence."""
    if texte.split("\n")[0].strip() != titre(jour):
        return False
    if voulu:
        return lignes(texte) == voulu
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()[:16] == empreinte if empreinte else None


def chercher(url, choisir, juge, lire, pause):
    """Relit la page jusqu'à y trouver le message (choisir → son texte ou None). Rend (verdict, raison) :
    True conforme · False différent · None absent du canal · « ? » impossible à savoir."""
    verdict = "?", ""
    for attente in PAUSES + (None,):
        page, raison = lire(url)
        t = choisir(textes(page)) if page else None
        if t is not None:
            v = juge(t)
            return ("?", "coupon du jour illisible, contenu impossible à comparer") if v is None else (v, "")
        verdict = (None, "") if page else ("?", raison)
        if attente:
            pause(attente)
    return verdict


def juger(coupon, journal, maintenant, lire=lire, pause=time.sleep, hockey=frozenset()):
    """(état, phrase). CODES donne le code de sortie de chaque état."""
    local = maintenant.astimezone(T.DOUALA)
    auj, heure = local.date().isoformat(), local.time()
    if journal is None:
        return NON_VERIFIE, "journal des envois illisible : impossible de savoir si le coupon est parti"
    e = next((x for x in journal["envois"] if isinstance(x, dict) and x.get("jour") == auj), None)
    if e:
        etat, n, voulu = e.get("etat"), e.get("message_id"), attendu(coupon, auj, hockey)
        juge = lambda t: conforme(t, auj, voulu, e.get("empreinte"))
        if etat == "envoye":
            if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
                return NON_VERIFIE, f"le journal dit « envoyé » sans numéro de message ({n})"
            v, raison = chercher(f"https://t.me/{CANAL}/{n}?embed=1&mode=tme", lambda L: L.get(n), juge, lire, pause)
            if v is True:
                le = T.instant(e["le"]).astimezone(T.DOUALA)
                return CONFIRME, f"message {n} visible dans @{CANAL}, contenu identique au coupon du {auj}, parti à {le:%H:%M} (Douala)" + ("" if le.time() <= A_L_HEURE else " EN RETARD")
            if v is False:
                return DIFFERENT, f"le message {n} est visible dans @{CANAL}, mais ses matchs ou ses pronostics ne sont pas ceux du coupon du {auj}"
            if v is None:
                return INTROUVABLE, f"Telegram a donné le numéro {n}, mais ce message est introuvable dans @{CANAL} (supprimé ou jamais publié)"
            return NON_VERIFIE, f"Telegram a donné le numéro {n}, mais le message n'a pas pu être relu ({raison}) : à regarder dans @{CANAL}"
        # Refusé, réservé sans suite ou réponse jamais reçue : le canal tranche, jamais une supposition.
        etat = {"echec": "refusé par Telegram", "incertain": "réponse de Telegram perdue", "reserve": "réservé, sans résultat enregistré"}.get(etat, f"état inconnu « {etat} »")
        etat += f" ({e['motif']})" if e.get("motif") else ""
        v, raison = chercher(f"https://t.me/s/{CANAL}", lambda L: next((t for t in L.values() if t.split("\n")[0].strip() == titre(auj)), None), juge, lire, pause)
        if v is True:
            return CONFIRME, f"{etat}, mais le coupon du {auj} est visible dans @{CANAL} avec le bon contenu"
        if v is False:
            return DIFFERENT, f"{etat} ; un message du {auj} est visible dans @{CANAL}, mais ses matchs ou ses pronostics sont différents"
        if v is None:
            return NON_ENVOYE if e.get("etat") == "echec" else INTROUVABLE, f"coupon du {auj} {etat}, absent des derniers messages de @{CANAL}"
        return NON_VERIFIE, f"coupon du {auj} {etat}, et @{CANAL} n'a pas pu être relu ({raison}) : à regarder dans le canal"
    if heure < DEBUT:
        return ATTENTE, "trop tôt : l'envoi commence à 06:02 à Douala"
    c = coupon if isinstance(coupon, dict) else {}
    if c.get("jour") == auj and c.get("matchs") == []:
        return RIEN, f"aucun match assez fiable le {auj} : le site n'affiche aucun pronostic"
    try:
        T.coupon_du_jour(c, maintenant)
        motif = "le coupon pouvait partir, mais aucun envoi n'est enregistré"
    except T.Arret as err:
        motif = str(err)
    if heure < DERNIER_ESSAI and "rattrapage dépassé" not in motif:
        return ATTENTE, f"{motif} ; nouvel essai prévu avant 06:45 à Douala"
    return NON_ENVOYE, f"aucun envoi enregistré pour le {auj} : {motif}"


def charger(dossier, nom):
    try:
        with open(os.path.join(dossier, nom), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def main(argv=None, horloge=None, lire=lire, pause=time.sleep):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dossier", default=T.ICI)
    a = ap.parse_args(argv)
    try:
        comps = (charger(a.dossier, "matchs.json") or {}).get("competitions", [])
        hockey = {c.get("id") for c in comps if c.get("sport") == "hockey"} | {"del", "champions-hockey-league"}   # comme telegram_coupon.py
        etat, phrase = juger(charger(a.dossier, "coupon.json"), T.lire_journal(os.path.join(a.dossier, "telegram-envois.json")),
                             horloge() if horloge else dt.datetime.now(dt.timezone.utc), lire, pause, hockey)
    except Exception as err:   # contrôle en panne : on ne sait pas, donc jamais vert
        etat, phrase = NON_VERIFIE, f"le contrôle lui-même est en panne ({type(err).__name__}: {err})"
    marque = "error" if CODES[etat] else "warning" if etat == ATTENTE or phrase.endswith("EN RETARD") else "notice"
    print(f"::{marque} title={etat}::" + phrase.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"))
    return CODES[etat]


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    sys.exit(main())
