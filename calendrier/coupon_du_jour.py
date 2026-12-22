"""Coupon du jour d'alexismindset.com : 4 matchs analysés chaque matin, visibles à 6 h (heure du Cameroun).

Publié tel quel dans calendrier/ du dépôt des médias, à côté de maj_calendrier.py ; lancé par GitHub Actions
(calendrier.yml) sans le PC. Bibliothèque standard seulement, aucune clé, aucun compte. Source : OpenLigaDB (ODbL 1.0).

Principe
- Modèle statistique : buts attendus = attaque de l'équipe × défense adverse × avantage du terrain (matchs récents
  plus lourds), puis loi de Poisson. Il ne connaît ni blessures, ni compositions, ni cotes de bookmaker.
- Sélection : 4 matchs différents, 4 types de pari différents, chacun entre P_MIN et P_MAX de probabilité.
  Un match déjà publié dans un coupon n'est jamais repris dans un autre.
- « Total pair » n'est jamais choisi : il passe une fois sur deux (50,3 % des 4 505 matchs testés), comme à pile ou face.
- « Les deux équipes marquent » est exclu : au test, le modèle le surestimait (68 % annoncés, 62 % réels).
- BILAN : mesuré par outils/backtest_coupon.py (chaque jour passé prédit avec les seuls matchs d'avant).
- Rien d'inventé : chaque chiffre affiché est calculé sur des résultats réels. Moins de 4 matchs fiables = moins de 4 matchs.

Horaire : le fichier peut être prêt des heures avant ; « publie » (05:00 UTC = 6 h à Douala) dit au site quand le montrer.
Avant cette heure, le coupon peut être recalculé ; après, il est FIGÉ (jamais corrigé après coup).

Transparence
- Affiches et horaires : relus à la source à chaque course (« verifie »). Seuls les matchs TERMINÉS avant le calcul
  servent au modèle (« donnees » de chaque pronostic) : rien de postérieur au coup d'envoi.
- « seuil » = 1 ÷ probabilité estimée : un repère calculé, PAS une cote de bookmaker. Aucune cote réelle n'est lue.
- « historique » : TOUS les coupons publiés (HISTORIQUE derniers), jamais triés. Chaque pronostic reçoit un état relu à
  la source : attente, reussi, rate ou annule (reporté d'au moins 24 h, disparu ou sans résultat après 72 h).
  Un état final ne change plus.
"""
import argparse, datetime as dt, json, math, os, sys
import maj_calendrier as CAL

VERSION = 1
HEURE_UTC = 5                        # 05:00 UTC = 6 h au Cameroun (UTC+1 toute l'année)
AVANCE = dt.timedelta(hours=8)       # le coupon du lendemain se prépare au plus tôt 8 h avant
NB, P_MIN, P_MAX = 4, 0.68, 0.80
JOURS_MAX = 4                        # jour sans assez de matchs : on complète avec les jours suivants, date affichée
HISTORIQUE = 60                      # coupons publiés gardés dans le fichier et montrés sur le site, réussis ou non
DELAI_RESULTAT = dt.timedelta(hours=72)   # toujours pas de résultat à la source : « annulé ou reporté »
REPORT = dt.timedelta(hours=24)      # coup d'envoi déplacé d'au moins 24 h : pronostic annulé (règle habituelle des paris)
FINALS = ("reussi", "rate", "annule")
MAX_CORRECTIONS = 5                  # traces gardées par pronostic (la première, puis les plus récentes)
FICHIER_DEPUIS = "mise-en-ligne.json"   # {"depuis": "AAAA-MM-JJTHH:MM:SSZ"} : instant de la mise en ligne publique du coupon
DEMI_VIE, PRIOR, TOURS, MIN_MATCHS = 300.0, 12.0, 12, 5
# Compétitions testées par le backtest (les autres n'ont pas assez d'historique dans la source) : id → saisons à lire.
LIGUES = {"bundesliga": 3, "2-bundesliga": 3, "3-liga": 3, "frauen-bundesliga": 1, "premier-league": 1,
          "eredivisie": 1, "champions-league": 2, "del": 3}
# Résultat de outils/backtest_coupon.py (voir la date) : montré aux visiteurs, réussites ET échecs compris.
BILAN = {"choix": 1812, "reussis": 1420, "coupons": 392, "complets": 148, "matchs": 4505, "du": "2023-09-15", "au": "2026-12-21"}


# ── Modèle ──
def poisson(l, n):
    p = [math.exp(-l)]
    for k in range(1, n + 1):
        p.append(p[-1] * l / k)
    return p


class Modele:
    """matchs : (jour ordinal, dom, ext, buts dom, buts ext, mi-temps dom, mi-temps ext) ; mi-temps = 1er tiers au hockey."""
    def __init__(s, matchs, t, hockey=False):
        s.h, W, H, A, MH, MA, s.n, L = hockey, 0, 0, 0, 0, 0, {}, []
        for m in matchs:
            w = 0.5 ** ((t - m[0]) / DEMI_VIE)
            L.append((w,) + m); W += w; H += w * m[3]; A += w * m[4]
            if m[5] is not None:
                MH += w * m[5]; MA += w * m[6]
            for e in (m[1], m[2]):
                s.n[e] = s.n.get(e, 0) + 1
        s.ok = W >= 20 and H > 0 and A > 0
        if not s.ok:
            return
        s.mh, s.ma, s.part = H / W, A / W, (MH + MA) / (H + A)
        s.a = {e: 1.0 for e in s.n}; s.d = dict(s.a)
        for _ in range(TOURS):
            bf, xf, bc, xc = ({e: 0.0 for e in s.n} for _ in range(4))
            for w, _j, h, a, gh, ga, *_r in L:
                bf[h] += w * gh; xf[h] += w * s.mh * s.d[a]; bf[a] += w * ga; xf[a] += w * s.ma * s.d[h]
                bc[h] += w * ga; xc[h] += w * s.ma * s.a[a]; bc[a] += w * gh; xc[a] += w * s.mh * s.a[h]
            m = PRIOR * (s.mh + s.ma) / 2          # équipe peu vue : ramenée vers la moyenne
            s.a = {e: (bf[e] + m) / (xf[e] + m) for e in s.n}
            s.d = {e: (bc[e] + m) / (xc[e] + m) for e in s.n}

    def buts(s, h, a):
        return s.mh * s.a[h] * s.d[a], s.ma * s.a[a] * s.d[h]

    def paris(s, h, a):
        """Probabilité de chaque pari proposé (temps réglementaire)."""
        lh, la = s.buts(h, a)
        N, r = (14, 0.0) if s.h else (10, -0.06)   # r : correction de Dixon-Coles des petits scores (football)
        ph, pa = poisson(lh, N), poisson(la, N)
        g = [[x * y for y in pa] for x in ph]
        g[0][0] *= 1 - lh * la * r; g[0][1] *= 1 + lh * r; g[1][0] *= 1 + la * r; g[1][1] *= 1 - r
        z = sum(map(sum, g))
        def S(f):
            return sum(g[i][j] for i in range(N + 1) for j in range(N + 1) if f(i, j)) / z
        v1, v2 = S(lambda i, j: i > j), S(lambda i, j: i < j)
        P = {"1": v1, "2": v2, "1X": 1 - v2, "X2": 1 - v1, "pair": S(lambda i, j: (i + j) % 2 == 0)}
        for x in (4, 5) if s.h else (1, 2):
            P[f"plus{x}.5"] = S(lambda i, j: i + j > x)
        for x in (6, 7) if s.h else (3, 4):
            P[f"moins{x}.5"] = S(lambda i, j: i + j <= x)
        k = 1 if s.h else 0
        P[f"dom{k}.5"], P[f"ext{k}.5"] = S(lambda i, j: i > k), S(lambda i, j: j > k)
        mh, ma = lh * s.part, la * s.part
        P["mt0.5"] = 1 - math.exp(-mh - ma)
        if not s.h:
            qh, qa = poisson(mh, 8), poisson(ma, 8)
            P["mt1X"] = sum(x * y for i, x in enumerate(qh) for j, y in enumerate(qa) if i >= j)
            P["mtX2"] = sum(x * y for i, x in enumerate(qh) for j, y in enumerate(qa) if j >= i)
        return P


def verdict(pari, r):
    """Le pari est-il passé ? r = (buts dom, buts ext, mi-temps dom, mi-temps ext). None = impossible à dire."""
    h, a, mh, ma = r
    if pari in ("1", "2", "1X", "X2"):
        return {"1": h > a, "2": a > h, "1X": h >= a, "X2": a >= h}[pari]
    if pari == "pair":
        return (h + a) % 2 == 0
    if pari.startswith("mt"):
        if mh is None or ma is None:
            return None
        return {"mt0.5": mh + ma > 0, "mt1X": mh >= ma, "mtX2": ma >= mh}[pari]
    for debut, v in (("plus", h + a), ("dom", h), ("ext", a)):
        if pari.startswith(debut):
            return v > float(pari[len(debut):])
    if pari.startswith("moins"):
        return h + a < float(pari[5:])
    raise ValueError(pari)


def famille(pari):
    return ("victoire" if pari in ("1", "2") else "double" if pari in ("1X", "X2") else "mi-temps" if pari.startswith("mt")
            else "equipe" if pari[:3] in ("dom", "ext") else "plus" if pari.startswith("plus")
            else "moins" if pari.startswith("moins") else pari)


def choisir(candidats, nb=NB):
    """candidats : [(rang, paris{}, objet)] ; rang plus petit = prioritaire (jour du coupon d'abord).
    Rend [(pari, p, objet)] : un pari par match, une famille de pari une seule fois."""
    lignes = []
    for rang, paris, obj in candidats:
        ok = sorted(((p, k) for k, p in paris.items() if k != "pair" and P_MIN <= p <= P_MAX), reverse=True)
        if ok:
            lignes.append((rang, -ok[0][0], len(lignes), ok, obj))
    pris, familles = [], set()
    for _r, _p, _i, ok, obj in sorted(lignes, key=lambda x: x[:3]):
        for p, k in ok:
            if famille(k) not in familles:
                familles.add(famille(k)); pris.append((k, p, obj))
                break
        if len(pris) == nb:
            break
    return pris


# ── Données ──
def lire_match(m, hockey=False):
    """Match OpenLigaDB → dict interne, ou None s'il est illisible. r = résultat du temps réglementaire."""
    try:
        d = {"id": f"oldb-{int(m['matchID'])}", "debut": CAL.lire_date(m["matchDateTimeUTC"]),
             "h": int(m["team1"]["teamId"]), "a": int(m["team2"]["teamId"]),
             "dom": m["team1"]["teamName"].strip(), "ext": m["team2"]["teamName"].strip(), "r": None}
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if m.get("matchIsFinished"):
        res = sorted((x for x in m.get("matchResults") or [] if isinstance(x.get("pointsTeam1"), int)
                      and isinstance(x.get("pointsTeam2"), int)), key=lambda x: x.get("resultOrderID") or 0)
        fin = [x for x in res if x.get("resultTypeID") == 2]
        mt = [x for x in res if x.get("resultTypeID") == 1]
        if fin:
            d["r"] = (fin[0]["pointsTeam1"], fin[0]["pointsTeam2"],
                      mt[0]["pointsTeam1"] if mt else None, mt[0]["pointsTeam2"] if mt else None)
    return d


def tuples(matchs):
    return [(m["debut"].toordinal(), m["h"], m["a"], *m["r"]) for m in matchs if m["r"]]


def faits(m, pari, joues, modele):
    """Chiffres réels montrés dans l'analyse (résultats de la source, temps réglementaire)."""
    joues = sorted((x for x in joues if x["debut"] < m["debut"]), key=lambda x: x["debut"], reverse=True)
    def forme(e):
        s = ""
        for x in [x for x in joues if e in (x["h"], x["a"])][:5]:
            pour, contre = (x["r"][0], x["r"][1]) if x["h"] == e else (x["r"][1], x["r"][0])
            s += "V" if pour > contre else "D" if pour < contre else "N"
        return s                      # du plus récent au plus ancien
    dom, ext = [x for x in joues if x["h"] == m["h"]][:10], [x for x in joues if x["a"] == m["a"]][:10]
    moy = lambda l, i: round(sum(x["r"][i] for x in l) / len(l), 1) if l else None
    def passe(l):
        v = [x for x in (verdict(pari, y["r"]) for y in l) if x is not None]
        return [sum(v), len(v)]
    duels = [x for x in joues if {x["h"], x["a"]} == {m["h"], m["a"]}][:5]
    bh, ba = modele.buts(m["h"], m["a"])
    return {"attendus": [round(bh, 1), round(ba, 1)], "forme": [forme(m["h"]), forme(m["a"])],
            "dom": {"n": len(dom), "marques": moy(dom, 0), "encaisses": moy(dom, 1), "passe": passe(dom)},
            "ext": {"n": len(ext), "marques": moy(ext, 1), "encaisses": moy(ext, 0), "passe": passe(ext)},
            "duels": [[CAL.iso(x["debut"])[:10], x["dom"], x["ext"], x["r"][0], x["r"][1]] for x in duels[:3]]}


def corriger(m, x, debut, maintenant):
    """Correction officielle : la source donne aujourd'hui, pour le même coup d'envoi, un autre résultat que celui
    enregistré. L'état et le score sont rectifiés ; l'ancien état reste dans « corrections », avec la date.
    Le pronostic lui-même (pari, probabilité) n'est jamais modifié. Sans nouveau résultat lisible, rien ne change."""
    if m.get("motif") == "reporte" or x is None or abs(x["debut"] - debut) >= REPORT or not x["r"] or not maintenant > x["debut"]:
        return
    v = verdict(m["pari"], x["r"])
    if v is None or ("reussi" if v else "rate", list(x["r"])) == (m["etat"], m.get("score")):
        return
    trace = {"le": CAL.iso(maintenant), "avant": {k: m[k] for k in ("etat", "score", "motif") if k in m}}
    liste = [c for c in m.get("corrections") or [] if isinstance(c, dict)] + [trace]
    m["corrections"] = liste[:1] + liste[1:][-(MAX_CORRECTIONS - 1):]       # la première (état d'origine) est toujours gardée
    m["etat"], m["score"] = ("reussi" if v else "rate"), list(x["r"])
    m.pop("motif", None)


def regler(m, source, lues, maintenant):
    """État d'un pronostic PUBLIÉ, relu à la source : attente, reussi, rate ou annule. Un état final ne change plus,
    sauf correction officielle du résultat par la source (voir corriger : trace datée, pronostic intact).
    source : {id: match lu aujourd'hui} ; lues : ligues lisibles aujourd'hui (ligue en panne = on ne conclut rien)."""
    if m.get("c") not in lues:
        if m.get("etat") not in FINALS:
            m["etat"] = "attente"
        return
    debut, x = CAL.lire_date(m["debut"]), source.get(m["id"])
    if m.get("etat") in FINALS:
        corriger(m, x, debut, maintenant)
        return
    m["etat"] = "attente"
    tard = maintenant > debut + DELAI_RESULTAT
    if x is None:
        if tard:
            m.update(etat="annule", motif="absent")
        return
    if abs(x["debut"] - debut) >= REPORT:
        m.update(etat="annule", motif="reporte"); m.pop("horaire", None)
        return
    if x["debut"] != debut:
        m["horaire"] = CAL.iso(x["debut"])          # petit décalage : l'heure exacte est montrée, le pronostic reste
    else:
        m.pop("horaire", None)
    v = verdict(m["pari"], x["r"]) if x["r"] and maintenant > x["debut"] else None
    if v is None:
        if tard:
            m.update(etat="annule", motif="sans_resultat")
        return
    m["etat"], m["score"] = ("reussi" if v else "rate"), list(x["r"])


CHAMPS_LEGERS = ("id", "c", "debut", "dom", "ext", "dom_id", "ext_id", "pari", "p", "etat", "score", "horaire", "motif", "corrections")


def leger(c):
    """Coupon publié tel qu'il entre dans l'historique : les pronostics, sans les phrases d'analyse."""
    return {"jour": c["jour"], "publie": c["publie"],
            "matchs": [{k: m[k] for k in CHAMPS_LEGERS if k in m} for m in c["matchs"] if isinstance(m, dict) and "id" in m and "pari" in m]}


def coupon_lisible(c):
    try:
        return isinstance(c["matchs"], list) and bool(dt.date.fromisoformat(c["jour"])) and bool(CAL.lire_date(c["publie"]))
    except (KeyError, TypeError, ValueError):
        return False


def jour_cible(maintenant, dernier):
    """Instant de publication (06:00 Douala) du coupon à calculer, ou None s'il n'y a rien à faire.
    Le coupon déjà visible est figé ; celui qui n'est pas encore visible peut être recalculé."""
    p = maintenant.replace(hour=HEURE_UTC, minute=0, second=0, microsecond=0)
    if p > maintenant:
        p -= dt.timedelta(days=1)
    if dernier is None or dernier < p:
        # Rattrapage : seulement s'il reste du temps avant le coupon suivant.
        if maintenant < p + dt.timedelta(days=1) - AVANCE:
            return p
    suivant = p + dt.timedelta(days=1)
    return suivant if maintenant >= suivant - AVANCE else None


def construire(client, precedent, maintenant, depuis=None):
    """Fichier à écrire. Lève RuntimeError si aucune ligue n'est lisible (le fichier précédent est alors gardé).
    Le coupon déjà visible n'est jamais recalculé ; son état (et celui des coupons précédents) est relu à la source.
    depuis : instant de la mise en ligne publique. L'HISTORIQUE PUBLIC ne contient que les coupons dont l'heure de
    publication est égale ou postérieure à cet instant (donc réellement montrés aux visiteurs dès leur publication).
    Sans cet instant, l'historique reste vide : aucun coupon d'essai ou d'avant la mise en ligne n'y entre."""
    prec = precedent if isinstance(precedent, dict) and precedent.get("version") == VERSION and coupon_lisible(precedent) else None
    prec = json.loads(json.dumps(prec))                 # copie : le fichier lu n'est jamais modifié en mémoire
    publie = jour_cible(maintenant, CAL.lire_date(prec["publie"]) if prec else None)
    # Coupon montré avant 6 h (« precedent ») : l'ancien coupon du jour quand on en calcule un nouveau, sinon inchangé.
    visible = prec if prec and publie and CAL.lire_date(prec["publie"]) < publie else (prec or {}).get("precedent")
    codes = {c[0]: (c[1], c[2], c[4]) for c in CAL.COMPETITIONS}
    s, journal, candidats, source, lues, exploitables = CAL.saison(maintenant), [], [], {}, set(), 0
    # Coupons déjà visibles (historique) : un match déjà publié n'est JAMAIS repris dans un autre coupon, sinon le même
    # résultat serait compté plusieurs fois dans l'historique.
    publies = {}
    for c in list((prec or {}).get("historique") or []) + [(prec or {}).get("precedent"), prec]:
        if isinstance(c, dict) and coupon_lisible(c) and CAL.lire_date(c["publie"]) <= maintenant and c["jour"] not in publies:
            publies[c["jour"]] = leger(c)
    deja = {m["id"] for c in publies.values() for m in c["matchs"]}
    borne = min(publie, maintenant) if publie else maintenant
    for cid, nb_saisons in LIGUES.items():
        nom, sport, raccourcis = codes[cid]
        tous, ok = {}, False
        for annee in range(s, s - nb_saisons, -1):
            try:
                brut = client.json(f"/getmatchdata/{raccourcis[0].format(s=annee)}/{annee}")
            except Exception as e:                      # noqa: BLE001 — une ligue en panne n'arrête pas les autres
                journal.append(f"{cid}/{annee} : {type(e).__name__}: {e}")
                if annee == s:
                    break
                continue
            ok = ok or annee == s
            for m in filter(None, (lire_match(x) for x in (brut if isinstance(brut, list) else []))):
                tous.setdefault(m["id"], m)
        if not ok:
            continue
        lues.add(cid); source.update(tous)
        if publie is None:
            continue
        # Le modèle ne voit que des matchs TERMINÉS avant le calcul (et avant l'heure de publication).
        joues = [m for m in tous.values() if m["r"] and m["debut"] < borne]
        # Trop de matchs passés sans résultat : la source n'est plus tenue à jour, on n'analyse pas dessus.
        recents = [m for m in tous.values() if publie - dt.timedelta(days=45) < m["debut"] < maintenant - dt.timedelta(hours=36)]
        if recents and sum(1 for m in recents if not m["r"]) > 0.2 * len(recents):
            journal.append(f"{cid} : résultats récents incomplets, ligue écartée"); continue
        if not joues:
            journal.append(f"{cid} : aucun résultat"); continue
        exploitables += 1
        modele = Modele(tuples(joues), publie.toordinal(), sport == "hockey")
        if not modele.ok:
            journal.append(f"{cid} : historique insuffisant"); continue
        n = 0
        for m in tous.values():
            j = (m["debut"] - publie).total_seconds() / 86400
            if m["r"] or not 0 <= j < JOURS_MAX or m["debut"] <= maintenant or (m["debut"].hour, m["debut"].minute) == (0, 0):
                continue
            if m["id"] in deja or min(modele.n.get(m["h"], 0), modele.n.get(m["a"], 0)) < MIN_MATCHS:
                continue
            # Priorité : matchs du jour du coupon, puis jour le plus proche.
            candidats.append(((int(j) > 0, int(j)), modele.paris(m["h"], m["a"]), (m, cid, joues, modele)))
            n += 1
        journal.append(f"{cid} : {len(joues)} résultats lus, {n} matchs à analyser")
    if not lues or (publie and not exploitables):       # source en panne ou plus tenue à jour : on garde le fichier précédent
        raise RuntimeError("aucune ligue lisible")

    # Historique : tous les coupons déjà visibles, sans tri ; état de chaque pronostic relu à la source.
    avant = json.dumps(publies, sort_keys=True)
    for c in publies.values():
        for m in c["matchs"]:
            regler(m, source, lues, maintenant)
    etats = {}
    for c in publies.values():
        for m in c["matchs"]:
            etats[m["etat"]] = etats.get(m["etat"], 0) + 1
    journal.append("coupons publiés : " + str(len(publies)) + " · pronostics : " + (", ".join(f"{k} {v}" for k, v in sorted(etats.items())) or "aucun")
                   + (" (états mis à jour)" if json.dumps(publies, sort_keys=True) != avant else ""))

    if publie is None:
        journal.append("coupon du jour déjà publié et figé : pronostics inchangés, états relus à la source")
        courant = {k: prec[k] for k in ("jour", "publie", "genere", "ensemble", "matchs") if k in prec}
    else:
        pris = choisir(candidats)
        matchs = []
        for k, p, (m, cid, joues, modele) in pris:
            assert all(x["debut"] < m["debut"] for x in joues), "donnée postérieure au coup d'envoi"
            matchs.append({"id": m["id"], "c": cid, "debut": CAL.iso(m["debut"]), "dom": m["dom"], "ext": m["ext"],
                           "dom_id": m["h"], "ext_id": m["a"], "pari": k, "p": round(p, 3), "seuil": round(1 / p + 0.004, 2),
                           "donnees": {"resultats": len(joues), "au": CAL.iso(max(x["debut"] for x in joues))},
                           "faits": faits(m, k, joues, modele)})
        matchs.sort(key=lambda m: (m["debut"], m["id"]))
        journal.append(f"{len(matchs)} match(s) retenu(s) sur {len(candidats)} : " + ", ".join(f"{m['dom']}–{m['ext']} {m['pari']} {m['p']}" for m in matchs))
        courant = {"jour": publie.date().isoformat(), "publie": CAL.iso(publie), "genere": CAL.iso(maintenant),
                   "ensemble": round(math.prod(m["p"] for m in matchs), 3) if matchs else None, "matchs": matchs}
    if visible:
        visible = {k: visible[k] for k in ("jour", "publie", "matchs", "ensemble") if k in visible}
    # Les coupons affichés (du jour, de la veille) reçoivent l'état de leurs pronostics, tenu dans l'historique.
    for c in (courant, visible):
        suivi = {m["id"]: m for m in publies.get((c or {}).get("jour"), {}).get("matchs", [])} if c and CAL.lire_date(c["publie"]) <= maintenant else {}
        for m in (c or {}).get("matchs", []):
            for k in ("etat", "score", "horaire", "motif", "corrections"):
                m.pop(k, None)
                if k in suivi.get(m.get("id"), {}):
                    m[k] = suivi[m["id"]][k]
    historique = sorted((c for c in publies.values() if depuis and CAL.lire_date(c["publie"]) >= depuis), key=lambda c: c["jour"], reverse=True)[:HISTORIQUE]
    journal.append(f"historique public : ouvert depuis {CAL.iso(depuis)}, {len(historique)} coupon(s)" if depuis
                   else f"historique public : pas encore ouvert ({FICHIER_DEPUIS} absent), aucun coupon compté")
    listes = {k: prec[k] for k in ("logos", "logos_svg") if prec and isinstance(prec.get(k), list)}   # tenues par logos_equipes.py
    return {"version": VERSION, **courant, "verifie": CAL.iso(maintenant), "mention": CAL.SOURCE["mention"], "bilan": BILAN,
            "precedent": visible, "historique_depuis": CAL.iso(depuis) if depuis else None, "historique": historique, **listes}, journal


def lire_depuis(texte, dossier):
    """Instant de la mise en ligne publique : option --depuis, sinon fichier mise-en-ligne.json. Illisible ou absent = None."""
    try:
        if not texte:
            with open(os.path.join(dossier, FICHIER_DEPUIS), encoding="utf-8") as f:
                texte = json.load(f)["depuis"]
        return CAL.lire_date(texte)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def main(argv=None, client=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--sortie", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "coupon.json"))
    p.add_argument("--maintenant", help="instant de référence ISO (tests)")
    p.add_argument("--depuis", help=f"instant ISO de la mise en ligne publique (sinon lu dans {FICHIER_DEPUIS}, à côté du fichier de sortie)")
    a = p.parse_args(argv)
    maintenant = CAL.lire_date(a.maintenant) if a.maintenant else dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    precedent = None
    if os.path.exists(a.sortie):
        try:
            with open(a.sortie, encoding="utf-8") as f:
                precedent = json.load(f)
        except (OSError, ValueError):
            print("Coupon précédent illisible : il sera remplacé seulement si le calcul réussit.")
    try:
        donnees, journal = construire(client or CAL.Client(), precedent, maintenant, lire_depuis(a.depuis, os.path.dirname(os.path.abspath(a.sortie))))
    except RuntimeError as e:
        print(f"ÉCHEC : {e}. Coupon précédent conservé tel quel.")
        return 2
    print("\n".join(journal))
    tmp = a.sortie + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(donnees, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    os.replace(tmp, a.sortie)
    print(f"Écrit : {a.sortie} (visible à partir de {donnees['publie']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
