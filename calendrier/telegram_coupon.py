#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coupon du jour d'alexismindset.com envoyé dans le canal Telegram d'Alexis, une fois par jour.

UNE SEULE SOURCE : le fichier calendrier/coupon.json EN LIGNE, celui que lit la page
https://alexismindset.com/coupon-du-jour. Le message reprend sa date, ses rencontres, ses pronostics, ses analyses et
le lien de la page. Rien n'est recalculé ni ajouté ici.

Règles (demande de Jean Marc, 23/12/2026) :
- envoi seulement si le coupon EN LIGNE est celui d'aujourd'hui (jour de Douala), visible depuis 2 minutes (6 h 02 à
  Douala : il est alors figé), identique à celui du dépôt, et si la page du site répond ; jamais un autre jour ;
- un seul message par jour : calendrier/telegram-envois.json garde la trace. Le jour est RÉSERVÉ (et enregistré dans
  le dépôt) AVANT l'envoi ; une relance ou une course en double ne renvoie donc rien ;
- rattrapage borné : si la course est en retard, l'envoi reste possible jusqu'à 30 minutes avant le premier coup
  d'envoi du coupon, le jour même seulement ; après, rien n'est envoyé (aucun envoi rétroactif) ;
- au moindre doute (jeton absent, autre robot que celui d'Alexis, autre canal, robot sans droit de publier, coupon
  illisible, réponse incertaine de Telegram) : rien n'est posté et la raison est écrite dans le journal ;
- le jeton n'est lu que dans la variable d'environnement TELEGRAM_BOT_TOKEN (secret du dépôt) ; il n'est jamais écrit.

Usage :
  python3 calendrier/telegram_coupon.py --simulation   contrôles et message écrits dans le journal, AUCUN envoi
  python3 calendrier/telegram_coupon.py --reserver     contrôles puis réservation du jour (aucun envoi)
  python3 calendrier/telegram_coupon.py --envoyer      envoi du jour réservé, puis résultat enregistré
Options : --maintenant AAAA-MM-JJTHH:MM:SSZ (simulation seulement), --dossier DIR.
"""
import argparse
import datetime as dt
import decimal
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
CANAL = "@coachMprono"                 # canal officiel d'Alexis (celui que le site indique)
ROBOT = "ALEXIiIS_BOT"                 # robot d'Alexis : tout autre robot est refusé
PAGE = "https://alexismindset.com/coupon-du-jour"
EN_LIGNE = "https://raw.githubusercontent.com/Idriss022/Alexis-mindset-medias/main/calendrier/coupon.json"
DOUALA = dt.timezone(dt.timedelta(hours=1))   # heure du Cameroun : UTC+1 toute l'année
STABLE = dt.timedelta(minutes=2)       # le coupon doit être visible depuis 2 min : aucun recalcul ne peut plus arriver
MARGE = dt.timedelta(minutes=30)       # dernier envoi possible : 30 min avant le premier coup d'envoi
RESERVE_MAX = dt.timedelta(minutes=20) # réservation sans résultat après ce délai : envoi incertain, jamais relancé
ESSAIS = 3                             # refus nets de Telegram tolérés par jour avant d'abandonner
GARDE = 90                             # jours gardés dans le journal des envois
PARIS = re.compile(r"^(1|2|1X|X2|mt0\.5|mt1X|mtX2|(?:plus|moins|dom|ext)\d\.5)$")   # mêmes paris que le site
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]


class Arret(Exception):
    """Rien à envoyer, ou envoi impossible sans risque : le motif est écrit dans le journal."""


class Blocage(Arret):
    """Accès manquant ou douteux (jeton, robot, canal, droits) : rien n'est posté et la course passe au rouge."""


def instant(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(dt.timezone.utc)


def iso(d):
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def nb(v, d=1):
    """Nombre à la française, arrondi comme sur le site (au plus proche, 5 vers le haut)."""
    q = decimal.Decimal(str(v)).quantize(decimal.Decimal(1).scaleb(-d), rounding=decimal.ROUND_HALF_UP)
    return f"{q:.{d}f}".replace(".", ",")


def jour_long(j):
    d = dt.date.fromisoformat(j)
    return f"{JOURS[d.weekday()]} {d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"


def http(url, donnees=None, delai=20):
    """Réponse (code, texte). Aucune exception pour un code d'erreur HTTP : le code est rendu."""
    corps = urllib.parse.urlencode(donnees).encode() if donnees is not None else None
    req = urllib.request.Request(url, data=corps, headers={"User-Agent": "coupon-telegram/1"})
    try:
        with urllib.request.urlopen(req, timeout=delai) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


# ── Le coupon : validation (mêmes règles que le site) et texte du message ──
def valide(m):
    try:
        return (isinstance(m.get("id"), str) and isinstance(m.get("dom"), str) and isinstance(m.get("ext"), str) and m["dom"] and m["ext"]
                and isinstance(m.get("pari"), str) and bool(PARIS.match(m["pari"])) and isinstance(m.get("p"), (int, float))
                and not isinstance(m["p"], bool) and 0.5 < m["p"] < 1 and instant(m["debut"]) is not None)
    except (ValueError, TypeError, AttributeError):
        return False


def coupon_du_jour(c, maintenant):
    """Liste des matchs du coupon s'il peut partir maintenant, sinon Arret(motif)."""
    if not isinstance(c, dict) or c.get("version") != 1 or not isinstance(c.get("matchs"), list):
        raise Arret("coupon en ligne illisible (format inattendu)")
    auj = maintenant.astimezone(DOUALA).date().isoformat()
    if c.get("jour") != auj:
        raise Arret(f"le coupon en ligne est celui du {c.get('jour')}, pas celui d'aujourd'hui ({auj}) : aucun envoi")
    try:
        publie = instant(c["publie"])
    except (KeyError, ValueError, TypeError, AttributeError):
        raise Arret("coupon en ligne sans heure de publication lisible")
    if maintenant < publie + STABLE:
        raise Arret(f"trop tôt : le coupon devient visible sur le site à {iso(publie)} (envoi 2 min après, une fois figé)")
    matchs = [m for m in c["matchs"] if isinstance(m, dict) and valide(m)]
    if len(matchs) != len(c["matchs"]):
        raise Arret("un match du coupon en ligne est illisible : aucun envoi partiel")
    if not matchs:
        raise Arret("aucun match assez fiable aujourd'hui : le site n'affiche aucun pronostic, rien à envoyer")
    limite = min(instant(m["debut"]) for m in matchs) - MARGE
    if maintenant > limite:
        raise Arret(f"rattrapage dépassé : dernier envoi possible à {iso(limite)} (30 min avant le premier coup d'envoi)")
    return matchs


def pari(m, hockey):
    k = m["pari"]
    n = float(re.sub(r"^\D+", "", k)) if re.search(r"\d", k) and k not in ("1", "2", "1X", "X2", "mt1X", "mtX2") else 0
    if k in ("1", "2"):
        return f"Victoire de {m['dom'] if k == '1' else m['ext']}"
    if k in ("1X", "X2"):
        return f"{m['dom'] if k == '1X' else m['ext']} gagne ou fait match nul"
    if k == "mt0.5":
        return "Au moins un but au premier tiers-temps" if m.get("c") in hockey else "Au moins un but en première mi-temps"
    if k in ("mt1X", "mtX2"):
        return f"{m['dom'] if k == 'mt1X' else m['ext']} ne perd pas la première mi-temps"
    if k.startswith("plus"):
        return f"Plus de {nb(n)} buts dans le match"
    if k.startswith("moins"):
        return f"Moins de {nb(n)} buts dans le match"
    eq, mini = (m["dom"] if k.startswith("dom") else m["ext"]), int(n + 0.5)
    return f"{eq} marque au moins un but" if mini == 1 else f"{eq} marque au moins {mini} buts"


def phrase(m, dites):
    """UNE phrase d'analyse, la même que sur le site (match.js, phrase()). Le type de pronostic décide de la phrase ; un
    chiffre qui contredit le pronostic passe en premier (« Attention : ») ; chiffres absents ou insuffisants : rien."""
    f, k, dom, ext, out = m.get("faits") or {}, m["pari"], m["dom"], m["ext"], []
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    duo = lambda v: isinstance(v, list) and len(v) == 2 and all(num(x) for x in v)
    u = lambda v: "buts" if v >= 2 else "but"
    D, E = f.get("dom") or {}, f.get("ext") or {}
    cote = 0 if re.match(r"^(1|1X|mt1X|dom.*)$", k) else 1 if re.match(r"^(2|X2|mtX2|ext.*)$", k) else -1
    assez = all(isinstance(x.get("n"), int) and x["n"] >= 5 for x in (D, E))
    ligne = float(re.sub(r"^\D+", "", k)) if re.match(r"^(dom|ext|plus|moins)", k) else 0
    mini = int(ligne + 0.5)
    at = f["attendus"] if duo(f.get("attendus")) and assez else None

    def forme():
        s = f.get("forme")
        if not (isinstance(s, list) and len(s) == 2 and all(isinstance(x, str) and re.fullmatch(r"[VND]{5}", x) for x in s)):
            return
        d = [x.count("D") for x in s]
        dire = lambda e, n: f"{e} n'a pas perdu" if n == 0 else f"{e} a perdu une fois" if n == 1 else f"{e} a perdu {n} fois"
        out.append(("forme", d[cote] > d[1 - cote] or d[cote] >= 3, f"Sur leurs 5 derniers matchs, {dire(dom, d[0])} et {dire(ext, d[1])}."))

    def attendus():
        if at:
            contre = at[cote] < mini if ligne else at[cote] < at[1 - cote] or (k in ("1", "2") and at[0] == at[1])
            out.append(("attendus", contre, f"Le calcul attend environ {nb(at[0])} {u(at[0])} pour {dom} et {nb(at[1])} pour {ext}."))

    def passe():
        a, b = D.get("passe"), E.get("passe")
        if duo(a) and duo(b) and a[1] >= 5 and b[1] >= 5:
            out.append(("passe", 2 * a[0] < a[1] or 2 * b[0] < b[1] or (a[0] + b[0]) / (a[1] + b[1]) < 0.6,
                        f"Derniers matchs : scénario vu {a[0]} fois sur {a[1]} pour {dom} à domicile, {b[0]} fois sur {b[1]} pour {ext} à l'extérieur."))

    def total():
        if at:
            s = at[0] + at[1]
            out.append(("total", s < mini if k.startswith("plus") else k.startswith("moins") and s > int(ligne), f"Le calcul attend environ {nb(s)} {u(s)} au total."))

    def attaque():
        x, y = (E, D) if cote else (D, E)
        if assez and num(x.get("marques")) and num(y.get("encaisses")):
            e, autre, ou, la = (ext, dom, "à l'extérieur", "à domicile") if cote else (dom, ext, "à domicile", "à l'extérieur")
            out.append(("att", x["marques"] < mini or y["encaisses"] < mini,
                        f"{e} marque {nb(x['marques'])} {u(x['marques'])} par match {ou}, {autre} en encaisse {nb(y['encaisses'])} {la}."))

    ordre = ((forme, attendus, passe) if k in ("1", "2", "1X", "X2") else (attaque, passe, attendus) if re.match(r"^(dom|ext)", k)
             else (passe, attendus) if cote >= 0 else (total, passe) if ligne else (passe, total))
    for x in ordre:
        x()
    if not out:
        return ""
    cle = lambda o: o[0] + (str(cote) if o[0] == "att" else "")
    contre = next((o for o in out if o[1]), None)
    choix = contre or next((o for o in out if cle(o) not in dites), out[0])
    dites.add(cle(choix))
    s = choix[2]
    if contre:
        s = "Attention : " + (s if s.startswith((dom, ext)) else s[0].lower() + s[1:])
    return re.sub(r"\.\.$", ".", s)


def message(c, matchs, noms, hockey):
    """Message court (demande de Jean Marc, 24/12/2026) : le match, le pronostic, une phrase d'analyse. Texte simple, sans
    mise en forme : aucun caractère de la source n'est interprété. Le détail des chiffres reste sur la page du site."""
    L, dites = [f"COUPON DU JOUR — {jour_long(c['jour'])}", ""], set()
    for i, m in enumerate(matchs, 1):
        h = instant(m["debut"]).astimezone(DOUALA)
        quand = h.strftime("%H:%M") + ("" if h.date().isoformat() == c["jour"] else f" le {h.day:02d}/{h.month:02d}")
        s = phrase(m, dites)
        L += [f"{i}) {m['dom']} – {m['ext']}", f"{noms.get(m.get('c'), m.get('c') or '')} · {quand}",
              f"Pronostic : {pari(m, hockey)} ({nb(m['p'] * 100, 0)} %)"] + ([s] if s else []) + [""]
    L += ["Heures du Cameroun. Calcul automatique, aucun gain garanti. 18+", f"Détails et résultats : {PAGE}"]
    if isinstance(c.get("mention"), str) and c["mention"]:
        L.append(c["mention"])
    texte = "\n".join(L)
    if len(texte) > 4000:   # limite de Telegram : 4096 caractères ; un message coupé ne part pas
        raise Arret(f"message trop long ({len(texte)} caractères) : aucun envoi tronqué")
    return texte


# ── Telegram ──
def tg(jeton, methode, **params):
    """(ok, résultat ou description, code HTTP). Lève OSError si la réponse n'est pas arrivée (issue incertaine)."""
    code, texte = http(f"https://api.telegram.org/bot{jeton}/{methode}", params)
    try:
        r = json.loads(texte)
    except ValueError:
        r = {}
    return bool(r.get("ok")), (r.get("result") if r.get("ok") else str(r.get("description") or f"HTTP {code}")), code


def controles(jeton):
    """Le robot est celui d'Alexis, le canal est le sien, le robot a le droit d'y publier. Sinon Arret(motif)."""
    if not jeton:
        raise Blocage("secret TELEGRAM_BOT_TOKEN absent du dépôt : le propriétaire doit l'ajouter lui-même (Settings > Secrets > Actions)")
    ok, moi, _ = tg(jeton, "getMe")
    if not ok:
        raise Blocage(f"jeton refusé par Telegram ({moi}) : secret périmé ou erroné")
    if str(moi.get("username", "")).lower() != ROBOT.lower():
        raise Blocage(f"le jeton appartient à @{moi.get('username')}, pas à @{ROBOT} : aucun envoi")
    ok, canal, _ = tg(jeton, "getChat", chat_id=CANAL)
    if not ok:
        raise Blocage(f"canal {CANAL} inaccessible pour le robot ({canal})")
    if canal.get("type") != "channel" or str(canal.get("username", "")).lower() != CANAL.lstrip("@").lower():
        raise Blocage(f"{CANAL} ne correspond pas à un canal public de ce nom (type {canal.get('type')}, @{canal.get('username')})")
    ok, membre, _ = tg(jeton, "getChatMember", chat_id=CANAL, user_id=moi["id"])
    if not ok:
        raise Blocage(f"droits du robot illisibles ({membre})")
    if not (membre.get("status") == "creator" or (membre.get("status") == "administrator" and membre.get("can_post_messages"))):
        raise Blocage(f"le robot n'a pas le droit de publier dans {CANAL} (statut {membre.get('status')}, publication {membre.get('can_post_messages')})")
    print(f"Robot : @{moi.get('username')} · canal : @{canal.get('username')} ({canal.get('title')}) · statut : {membre.get('status')}, droit de publier : oui")


# ── Journal des envois (anti-doublon) ──
def lire_journal(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and d.get("version") == 1 and isinstance(d.get("envois"), list) else None
    except FileNotFoundError:
        return {"version": 1, "canal": CANAL, "envois": []}
    except (ValueError, OSError):
        return None


def ecrire_journal(chemin, d):
    d["envois"] = sorted((e for e in d["envois"] if isinstance(e, dict) and isinstance(e.get("jour"), str)), key=lambda e: e["jour"])[-GARDE:]
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, chemin)


def deja(journal, jour, maintenant):
    """Motif pour ne pas (re)envoyer le coupon de ce jour, ou None si l'envoi reste permis."""
    e = next((x for x in journal["envois"] if x.get("jour") == jour), None)
    if not e:
        return None
    if e.get("etat") == "envoye":
        return f"déjà envoyé le {e.get('le')} (message {e.get('message_id')})"
    if e.get("etat") == "echec" and int(e.get("essais", 1)) < ESSAIS:
        return None   # refus net de Telegram : rien n'est parti, un nouvel essai est permis
    if e.get("etat") == "echec":
        return f"{ESSAIS} refus de Telegram aujourd'hui ({e.get('motif')}) : abandon pour ce jour"
    return f"envoi déjà réservé le {e.get('le')} sans résultat connu : issue incertaine, jamais relancé (éviter un doublon)"


def sortie_github(cle, valeur):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"{cle}={valeur}\n")


def main(argv=None, lire_en_ligne=None, page_ok=None, controler=None, envoyer=None, horloge=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--simulation", action="store_true")
    ap.add_argument("--reserver", action="store_true")
    ap.add_argument("--envoyer", action="store_true")
    ap.add_argument("--maintenant")
    ap.add_argument("--dossier", default=ICI)
    a = ap.parse_args(argv)
    if a.maintenant and not a.simulation:   # l'heure ne se choisit qu'en simulation : un vrai envoi suit l'heure réelle
        print("--maintenant n'est accepté qu'avec --simulation")
        return 2
    maintenant = horloge() if horloge else instant(a.maintenant) if a.maintenant else dt.datetime.now(dt.timezone.utc)
    controler = controler or controles
    jeton = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chemin = os.path.join(a.dossier, "telegram-envois.json")
    lire_en_ligne = lire_en_ligne or (lambda: http(EN_LIGNE + "?v=" + str(int(maintenant.timestamp()) // 60)))
    page_ok = page_ok or (lambda: http(PAGE)[0] == 200)
    envoyer = envoyer or (lambda texte: tg(jeton, "sendMessage", chat_id=CANAL, text=texte, disable_web_page_preview="true"))
    sortie_github("envoyer", "non")
    try:
        journal = lire_journal(chemin)
        if journal is None:
            raise Arret("journal des envois illisible : aucun envoi tant qu'il n'est pas réparé (éviter un doublon)")
        # 1. Le coupon réellement en ligne (même fichier que la page du site), puis la page elle-même.
        code, texte = lire_en_ligne()
        if code != 200:
            raise Arret(f"coupon en ligne illisible (HTTP {code})")
        try:
            coupon = json.loads(texte)
        except ValueError:
            raise Arret("coupon en ligne illisible (JSON invalide)")
        matchs = coupon_du_jour(coupon, maintenant)
        jour = coupon["jour"]
        # Le fichier du dépôt (dernière version) doit être le même que celui en ligne : sinon une mise à jour est en
        # cours de diffusion et le site pourrait afficher autre chose que le message. On attend la course suivante.
        try:
            with open(os.path.join(a.dossier, "coupon.json"), encoding="utf-8") as f:
                local = json.load(f)
        except (OSError, ValueError):
            raise Arret("coupon du dépôt illisible : aucun envoi")
        if any(local.get(k) != coupon.get(k) for k in ("jour", "publie", "matchs", "ensemble")):
            raise Arret("le coupon en ligne et celui du dépôt diffèrent (mise à jour en cours de diffusion) : envoi reporté à la course suivante")
        try:
            with open(os.path.join(a.dossier, "matchs.json"), encoding="utf-8") as f:
                comps = [c for c in json.load(f).get("competitions", []) if isinstance(c, dict)]
        except (OSError, ValueError):
            comps = []
        noms = {c.get("id"): str(c.get("nom") or c.get("id")) for c in comps}
        hockey = {c.get("id") for c in comps if c.get("sport") == "hockey"} | {"del", "champions-hockey-league"}
        msg = message(coupon, matchs, noms, hockey)
        empreinte = hashlib.sha256(msg.encode("utf-8")).hexdigest()[:16]

        if a.envoyer:   # second temps : le jour a été réservé et enregistré dans le dépôt par l'étape précédente
            e = next((x for x in journal["envois"] if x.get("jour") == jour), None)
            if not e or e.get("etat") != "reserve":
                raise Arret("aucune réservation en cours pour aujourd'hui : rien n'est envoyé")
            if maintenant - instant(e["le"]) > RESERVE_MAX:
                raise Arret("réservation trop ancienne : issue incertaine, rien n'est envoyé")
            try:
                ok, res, code = envoyer(msg)
            except OSError as err:   # réponse non reçue : le message est peut-être parti → jamais de second essai
                e.update(etat="incertain", motif=type(err).__name__)
                ecrire_journal(chemin, journal)
                print("Réponse de Telegram non reçue : envoi incertain, aucun nouvel essai aujourd'hui.")
                return 1
            if ok:
                e.update(etat="envoye", message_id=res.get("message_id"), le=iso(maintenant), empreinte=empreinte, matchs=len(matchs))
                e.pop("motif", None)
                ecrire_journal(chemin, journal)
                print(f"Coupon du {jour} envoyé dans {CANAL} : message {res.get('message_id')}, {len(matchs)} matchs.")
                return 0
            if code >= 500:          # panne côté Telegram : issue incertaine
                e.update(etat="incertain", motif=f"HTTP {code}")
            else:                    # refus net (droits, canal…) : rien n'est parti
                e.update(etat="echec", motif=str(res)[:120])
            ecrire_journal(chemin, journal)
            print(f"Telegram a répondu : {res} (HTTP {code}). Rien n'est confirmé envoyé.")
            return 1

        # Simulation et réservation : mêmes contrôles, dans le même ordre.
        if not page_ok():
            raise Arret(f"la page {PAGE} ne répond pas : aucun envoi tant que le coupon n'est pas confirmé en ligne")
        print(f"Coupon en ligne : {jour}, {len(matchs)} matchs, publié à {coupon['publie']} ; page du site : 200.")
        motif = deja(journal, jour, maintenant)
        if a.simulation:
            print("SIMULATION : aucun message n'est envoyé.")
            print("Anti-doublon : " + (motif or "aucun envoi enregistré pour ce jour"))
            print("----- message qui serait envoyé -----\n" + msg + "\n----- fin -----")
            controler(jeton)
            return 0
        if motif:
            raise Arret(motif)
        controler(jeton)
        if not a.reserver:
            raise Arret("préciser --simulation, --reserver ou --envoyer")
        avant = next((x for x in journal["envois"] if x.get("jour") == jour), None)
        journal["envois"] = [x for x in journal["envois"] if x.get("jour") != jour]
        # « course » rend chaque réservation unique : deux courses à la même seconde ne peuvent pas enregistrer la même.
        journal["envois"].append({"jour": jour, "etat": "reserve", "le": iso(maintenant), "essais": int((avant or {}).get("essais", 0)) + 1,
                                  "course": f"{os.environ.get('GITHUB_RUN_ID', 'local')}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}"})
        ecrire_journal(chemin, journal)
        sortie_github("envoyer", "oui")
        print(f"Coupon du {jour} : envoi réservé (anti-doublon), à enregistrer dans le dépôt avant l'envoi.")
        return 0
    except Arret as err:
        print(f"Aucun envoi : {err}")
        # Rouge (courriel de GitHub au propriétaire) : simulation arrêtée, envoi non confirmé, ou accès manquant.
        return 1 if a.simulation or a.envoyer or isinstance(err, Blocage) else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    sys.exit(main())
