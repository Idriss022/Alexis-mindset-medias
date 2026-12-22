"""Calendrier des matchs d'alexismindset.com : mise à jour automatique (GitHub Actions, sans le PC).

Le fichier vit à la racine du dépôt du site (lu aussi par calendrier_site.py et tests_calendrier.py) et une copie
identique est publiée dans le dépôt des médias d'Alexis (Idriss022/Alexis-mindset-medias), dossier calendrier/, où
.github/workflows/calendrier.yml le lance deux fois par jour. Écrit calendrier/matchs.json (à côté du script), lu par
la page Matchs, la page Compétitions et l'accueil.

Source : OpenLigaDB (https://www.openligadb.de), gratuite, sans clé ni compte, données sous licence ODbL 1.0
(usage commercial permis avec mention de la source). Conditions d'accès respectées : un seul appel central, peu
d'appels par jour, User-Agent identifiable, attente croissante sur 429/5xx, plafond de requêtes par exécution.
Les sources sans autorisation publique (ESPN, LiveScore, 365Scores…) ne sont pas utilisées.

Garanties :
- aucune invention : un match n'apparaît que si la source le donne ; score seulement si la source le donne ;
- contrôle de qualité par compétition (trop de matchs passés sans résultat → compétition écartée, signalée) ;
- dernières données fiables gardées par compétition si la source tombe (au plus 14 jours, puis retirées) ;
- dédoublonnage (identifiant de la source, puis compétition + date + équipes) ;
- reports : un changement de date d'un même match est conservé 7 jours (« ancien_debut ») ;
- échec total : le fichier précédent n'est pas touché, code de sortie 2 (le workflow passe au rouge).
Python 3.12, bibliothèque standard seulement.
Usage : python maj_calendrier.py [--sortie calendrier/matchs.json] [--maintenant 2026-12-22T03:00:00Z]
"""
from __future__ import annotations
import argparse, datetime as dt, json, os, random, sys, time, unicodedata, urllib.error, urllib.request

VERSION = 1
UA = "AlexisMindsetCalendrier/1.0 (+https://alexismindset.com/matchs)"
API = "https://api.openligadb.de"
MAX_REQUETES = 30            # plafond par exécution (13 compétitions × 1 appel, plus les essais)
DELAI = 20                   # secondes par requête
FENETRE_AVANT, FENETRE_APRES = 7, 45     # jours gardés avant / après aujourd'hui
SEUIL_INCOMPLET = 0.20       # part de matchs passés (> 36 h) sans résultat au-delà de laquelle on écarte la compétition
GARDE_JOURS = 14             # durée maximale de réutilisation des dernières données fiables d'une compétition
REPORT_JOURS = 7             # durée d'affichage d'un changement de date

# Compétitions suivies. id stable (utilisé par le site), nom officiel (décision C5 : non traduit), sport, zone,
# raccourcis OpenLigaDB essayés dans l'ordre ({s} = année de début de saison). Liste vérifiée le 22/12/2026 :
# seules les compétitions complètes et à jour dans la source sont gardées (DEL2, ucl2026, openfootball écartés).
COMPETITIONS = [
    ("bundesliga", "Bundesliga", "football", "de", ["bl1"]),
    ("2-bundesliga", "2. Bundesliga", "football", "de", ["bl2"]),
    ("3-liga", "3. Liga", "football", "de", ["bl3"]),
    ("dfb-pokal", "DFB-Pokal", "football", "de", ["dfb"]),
    ("frauen-bundesliga", "Frauen-Bundesliga", "football", "de", ["ffb1"]),
    ("premier-league", "Premier League", "football", "gb-eng", ["pl"]),
    ("eredivisie", "Eredivisie", "football", "nl", ["ere"]),
    ("champions-league", "UEFA Champions League", "football", "europe", ["ucl"]),
    ("europa-league", "UEFA Europa League", "football", "europe", ["uel{s}", "uel"]),
    ("conference-league", "UEFA Conference League", "football", "europe", ["uecl{s}", "uecl"]),
    ("nations-league", "UEFA Nations League", "football", "europe", ["nla", "unl"]),
    ("womens-champions-league", "UEFA Women's Champions League", "football", "europe", ["WCL"]),
    ("del", "DEL", "hockey", "de", ["del"]),
    ("champions-hockey-league", "Champions Hockey League", "hockey", "europe", ["CHL"]),
]
SOURCE = {"id": "openligadb", "nom": "OpenLigaDB", "url": "https://www.openligadb.de",
          "licence": "ODbL 1.0", "mention": "Données OpenLigaDB (www.openligadb.de), licence ODbL 1.0"}


class Plafond(Exception):
    pass


class Client:
    """Requêtes HTTP avec plafond, délai, attente croissante sur 429/5xx et léger décalage (jitter)."""
    def __init__(self, maxi=MAX_REQUETES, pause=1.0, ouvrir=None, dormir=time.sleep):
        self.maxi, self.n, self.pause, self.dormir = maxi, 0, pause, dormir
        self.ouvrir = ouvrir or (lambda url: urllib.request.urlopen(
            urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=DELAI))

    def json(self, chemin):
        for essai in range(3):
            if self.n >= self.maxi:
                raise Plafond(f"plafond de {self.maxi} requêtes atteint")
            self.n += 1
            if self.n > 1:
                self.dormir(self.pause + random.random() * 0.5)
            try:
                with self.ouvrir(API + chemin) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code == 429 or e.code >= 500:
                    if essai < 2: self.dormir(5 * 2 ** essai)   # 5 s puis 10 s, pas d'attente après le dernier essai
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if essai < 2: self.dormir(5 * 2 ** essai)
        raise ConnectionError(f"source injoignable : {chemin}")


def iso(d: dt.datetime) -> str:
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def lire_date(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(dt.timezone.utc)


def saison(maintenant: dt.datetime) -> int:
    """Année de début de la saison en cours (OpenLigaDB : 2026 = saison 2026/27)."""
    return maintenant.year if maintenant.month >= 7 else maintenant.year - 1


def cle(*parts) -> str:
    t = "|".join(str(p) for p in parts)
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return " ".join(t.split())


def resultat(m: dict):
    """Score final si la source le donne (type « Endergebnis » ou dernier résultat d'un match terminé), sinon None."""
    res = [r for r in (m.get("matchResults") or []) if isinstance(r, dict)
           and isinstance(r.get("pointsTeam1"), int) and isinstance(r.get("pointsTeam2"), int)]
    if not res:
        return None
    fin = [r for r in res if r.get("resultTypeID") == 2] or sorted(res, key=lambda r: r.get("resultOrderID") or 0)[-1:]
    return [fin[0]["pointsTeam1"], fin[0]["pointsTeam2"]]


def normaliser(brut: list, comp_id: str, maintenant: dt.datetime) -> tuple[list, dict]:
    """Matchs OpenLigaDB → format du site. Renvoie (matchs, contrôle de qualité)."""
    matchs, passes, sans_resultat = [], 0, 0
    for m in brut if isinstance(brut, list) else []:
        try:
            debut = lire_date(m["matchDateTimeUTC"])
            dom, ext = m["team1"]["teamName"].strip(), m["team2"]["teamName"].strip()
            mid = int(m["matchID"])
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if not dom or not ext:
            continue
        fini = bool(m.get("matchIsFinished"))
        score = resultat(m) if fini else None
        if debut < maintenant - dt.timedelta(hours=36):
            passes += 1
            if not (fini and score):
                sans_resultat += 1
        if fini and score:
            statut = "termine"
        elif fini:
            statut = "termine_sans_score"
        elif debut <= maintenant:
            statut = "a_confirmer"      # coup d'envoi passé, aucun résultat dans la source : jamais inventé
        else:
            statut = "prevu"
        # Heure exactement 00:00 UTC : très souvent une heure provisoire dans la source → « heure à confirmer ».
        heure_sure = not (debut.hour == 0 and debut.minute == 0)
        matchs.append({"id": f"oldb-{mid}", "c": comp_id, "debut": iso(debut), "heure_sure": heure_sure,
                       "dom": dom, "ext": ext, "dom_id": m["team1"].get("teamId"), "ext_id": m["team2"].get("teamId"),
                       "statut": statut, "score": score,
                       "journee": (m.get("group") or {}).get("groupName") or ""})
    controle = {"total": len(matchs), "passes": passes, "sans_resultat": sans_resultat,
                "incomplet": passes > 0 and sans_resultat / passes > SEUIL_INCOMPLET}
    return matchs, controle


def dedoublonner(matchs: list) -> list:
    vus_id, vus_cle, sortie = set(), set(), []
    for m in sorted(matchs, key=lambda x: (x["debut"], x["c"], x["dom"])):
        k = cle(m["c"], m["debut"][:10], m["dom"], m["ext"])
        if m["id"] in vus_id or k in vus_cle:
            continue
        vus_id.add(m["id"]); vus_cle.add(k); sortie.append(m)
    return sortie


def construire(client: Client, precedent: dict | None, maintenant: dt.datetime) -> tuple[dict, list]:
    """Calcule le nouveau fichier. Renvoie (données, journal)."""
    s = saison(maintenant)
    debut_fen = (maintenant - dt.timedelta(days=FENETRE_AVANT)).replace(hour=0, minute=0, second=0, microsecond=0)
    fin_fen = (maintenant + dt.timedelta(days=FENETRE_APRES)).replace(hour=23, minute=59, second=59, microsecond=0)
    prec_comp = {c["id"]: c for c in (precedent or {}).get("competitions", []) if isinstance(c, dict) and "id" in c}
    prec_matchs = [m for m in (precedent or {}).get("matchs", []) if isinstance(m, dict) and "id" in m]
    prec_par_id = {m["id"]: m for m in prec_matchs}
    journal, comps, tous = [], [], []
    for cid, nom, sport, zone, raccourcis in COMPETITIONS:
        info = {"id": cid, "nom": nom, "sport": sport, "zone": zone, "source": SOURCE["id"]}
        matchs, controle, erreur = None, None, None
        for r in raccourcis:
            code = r.format(s=s)
            try:
                brut = client.json(f"/getmatchdata/{code}/{s}")
            except Plafond as e:
                erreur = str(e); break
            except Exception as e:                       # noqa: BLE001 — une source en panne n'arrête pas les autres
                erreur = f"{type(e).__name__}: {e}"; continue
            m, c = normaliser(brut, cid, maintenant)
            if m:
                matchs, controle, erreur = m, c, None
                info["code_source"] = code
                break
            erreur = f"aucun match pour {code}/{s}"
        if matchs is not None and controle["incomplet"]:
            erreur = f"données incomplètes ({controle['sans_resultat']}/{controle['passes']} matchs passés sans résultat)"
            matchs = None
        if matchs is None:
            ancien = prec_comp.get(cid)
            if ancien and ancien.get("etat") in ("ok", "ancien") and ancien.get("verifie") and \
                    maintenant - lire_date(ancien["verifie"]) <= dt.timedelta(days=GARDE_JOURS):
                garde = [m for m in prec_matchs if m.get("c") == cid]
                info.update(etat="ancien", verifie=ancien["verifie"], erreur=erreur,
                            code_source=ancien.get("code_source"))
                tous.extend(garde)
                journal.append(f"{cid} : source en échec ({erreur}) → dernières données fiables du {ancien['verifie']} gardées")
            else:
                info.update(etat="indisponible", verifie=None, erreur=erreur)
                journal.append(f"{cid} : indisponible ({erreur})")
            comps.append(info)
            continue
        # Reports : même identifiant, nouvelle date → ancienne date gardée 7 jours.
        for m in matchs:
            p = prec_par_id.get(m["id"])
            if p and p.get("debut") and p["debut"] != m["debut"] and \
                    abs(lire_date(p["debut"]) - lire_date(m["debut"])) >= dt.timedelta(hours=1):
                m["ancien_debut"], m["modifie_le"] = p["debut"], iso(maintenant)
            elif p and p.get("ancien_debut") and p.get("modifie_le") and \
                    maintenant - lire_date(p["modifie_le"]) <= dt.timedelta(days=REPORT_JOURS) and p["ancien_debut"] != m["debut"]:
                m["ancien_debut"], m["modifie_le"] = p["ancien_debut"], p["modifie_le"]
        futurs = sorted(m["debut"] for m in matchs if lire_date(m["debut"]) > maintenant)
        joues = sorted(m["debut"] for m in matchs if m["statut"] == "termine")
        dans = [m for m in matchs if debut_fen <= lire_date(m["debut"]) <= fin_fen]
        info.update(etat="ok", verifie=iso(maintenant), saison=s, matchs_saison=controle["total"],
                    a_venir=len(futurs), prochain=futurs[0] if futurs else None,
                    dernier_resultat=joues[-1] if joues else None)
        tous.extend(dans)
        journal.append(f"{cid} : {len(dans)} matchs dans la fenêtre, {len(futurs)} à venir dans la saison ({info.get('code_source')})")
        comps.append(info)
    tous = [m for m in dedoublonner(tous)
            if debut_fen <= lire_date(m["debut"]) <= fin_fen]
    for c in comps:
        c["n"] = sum(1 for m in tous if m["c"] == c["id"])
    # Logos déjà téléchargés par logos_equipes.py (qui tourne juste après) : liste gardée d'une mise à jour à l'autre.
    # Listes des logos disponibles (tenues par logos_equipes.py) : reportées telles quelles d'une course à l'autre.
    logos, logos_svg = ([i for i in (precedent or {}).get(k, []) if isinstance(i, int)] for k in ("logos", "logos_svg"))
    donnees = {"version": VERSION, "verifie": iso(maintenant), "logos": logos, "logos_svg": logos_svg,
               "fenetre": {"debut": iso(debut_fen), "fin": iso(fin_fen)},
               "sources": [SOURCE], "mention": SOURCE["mention"],
               "requetes": client.n, "competitions": comps, "matchs": tous}
    return donnees, journal


def main(argv=None, client=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--sortie", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "matchs.json"))
    p.add_argument("--maintenant", help="instant de référence ISO (tests)")
    a = p.parse_args(argv)
    maintenant = lire_date(a.maintenant) if a.maintenant else dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    precedent = None
    if os.path.exists(a.sortie):
        try:
            with open(a.sortie, encoding="utf-8") as f:
                precedent = json.load(f)
        except (OSError, ValueError):
            print("Fichier précédent illisible : il sera remplacé seulement si la mise à jour réussit.")
    donnees, journal = construire(client or Client(), precedent, maintenant)
    print("\n".join(journal))
    ok = [c for c in donnees["competitions"] if c["etat"] == "ok"]
    print(f"{len(ok)}/{len(COMPETITIONS)} compétitions à jour, {len(donnees['matchs'])} matchs, {donnees['requetes']} requêtes")
    if not ok:
        print("ÉCHEC : aucune compétition mise à jour, fichier précédent conservé tel quel.")
        return 2
    tmp = a.sortie + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(donnees, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    os.replace(tmp, a.sortie)
    print(f"Écrit : {a.sortie}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
