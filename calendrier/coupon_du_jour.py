"""Coupon du jour d'alexismindset.com : 4 matchs analysés chaque matin, visibles à 6 h (heure du Cameroun).

Publié tel quel dans calendrier/ du dépôt des médias, à côté de maj_calendrier.py ; lancé par GitHub Actions
(calendrier.yml) sans le PC. Bibliothèque standard seulement, aucune clé, aucun compte. Source : OpenLigaDB (ODbL 1.0).

Principe
- Modèle statistique : buts attendus = attaque de l'équipe × défense adverse × avantage du terrain (matchs récents
  plus lourds), puis loi de Poisson. Il ne connaît ni blessures, ni compositions, ni cotes de bookmaker.
- Sélection : 4 matchs différents, 4 types de pari différents, chacun entre P_MIN et P_MAX de probabilité.
- « Total pair » n'est jamais choisi : il passe une fois sur deux (50,3 % des 4 505 matchs testés), comme à pile ou face.
- « Les deux équipes marquent » est exclu : au test, le modèle le surestimait (68 % annoncés, 62 % réels).
- BILAN : mesuré par outils/backtest_coupon.py (chaque jour passé prédit avec les seuls matchs d'avant).
- Rien d'inventé : chaque chiffre affiché est calculé sur des résultats réels. Moins de 4 matchs fiables = moins de 4 matchs.

Horaire : le fichier peut être prêt des heures avant ; « publie » (05:00 UTC = 6 h à Douala) dit au site quand le montrer.
Avant cette heure, le coupon peut être recalculé ; après, il est FIGÉ (jamais corrigé après coup).
"""
import argparse, datetime as dt, json, math, os, sys
import maj_calendrier as CAL

VERSION = 1
HEURE_UTC = 5                        # 05:00 UTC = 6 h au Cameroun (UTC+1 toute l'année)
AVANCE = dt.timedelta(hours=8)       # le coupon du lendemain se prépare au plus tôt 8 h avant
NB, P_MIN, P_MAX = 4, 0.68, 0.80
JOURS_MAX = 4                        # jour sans assez de matchs : on complète avec les jours suivants, date affichée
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


def construire(client, precedent, maintenant):
    """Nouveau fichier, ou None s'il n'y a rien à publier. Lève RuntimeError si aucune ligue n'est lisible."""
    prec = precedent if isinstance(precedent, dict) and precedent.get("version") == VERSION else None
    publie = jour_cible(maintenant, CAL.lire_date(prec["publie"]) if prec else None)
    if publie is None:
        return None, ["coupon du jour déjà publié et figé : rien à faire"]
    visible = prec if prec and CAL.lire_date(prec["publie"]) < publie else (prec or {}).get("precedent")
    codes = {c[0]: (c[1], c[2], c[4]) for c in CAL.COMPETITIONS}
    s, journal, candidats, lues = CAL.saison(maintenant), [], [], 0
    deja = {m["id"]: m for m in (visible or {}).get("matchs", [])}
    for cid, nb_saisons in LIGUES.items():
        nom, sport, raccourcis = codes[cid]
        tous = {}
        for annee in range(s, s - nb_saisons, -1):
            try:
                brut = client.json(f"/getmatchdata/{raccourcis[0].format(s=annee)}/{annee}")
            except Exception as e:                      # noqa: BLE001 — une ligue en panne n'arrête pas les autres
                journal.append(f"{cid}/{annee} : {type(e).__name__}: {e}")
                if annee == s:
                    break
                continue
            for m in filter(None, (lire_match(x) for x in (brut if isinstance(brut, list) else []))):
                tous.setdefault(m["id"], m)
        joues = [m for m in tous.values() if m["r"] and m["debut"] < min(publie, maintenant)]
        # Trop de matchs passés sans résultat : la source n'est plus tenue à jour, on n'analyse pas dessus.
        recents = [m for m in tous.values() if publie - dt.timedelta(days=45) < m["debut"] < maintenant - dt.timedelta(hours=36)]
        if recents and sum(1 for m in recents if not m["r"]) > 0.2 * len(recents):
            journal.append(f"{cid} : résultats récents incomplets, ligue écartée"); continue
        if not joues:
            journal.append(f"{cid} : aucun résultat"); continue
        lues += 1
        modele = Modele(tuples(joues), publie.toordinal(), sport == "hockey")
        if not modele.ok:
            journal.append(f"{cid} : historique insuffisant"); continue
        n = 0
        for m in tous.values():
            j = (m["debut"] - publie).total_seconds() / 86400
            if m["r"] or not 0 <= j < JOURS_MAX or m["debut"] <= maintenant or (m["debut"].hour, m["debut"].minute) == (0, 0):
                continue
            if min(modele.n.get(m["h"], 0), modele.n.get(m["a"], 0)) < MIN_MATCHS:
                continue
            # Priorité : jour du coupon, puis matchs pas encore montrés hier, puis jour le plus proche.
            candidats.append(((int(j) > 0, m["id"] in deja, int(j)), modele.paris(m["h"], m["a"]), (m, cid, joues, modele)))
            n += 1
        journal.append(f"{cid} : {len(joues)} résultats lus, {n} matchs à analyser")
    if not lues:
        raise RuntimeError("aucune ligue lisible")
    pris = choisir(candidats)
    matchs = [{"id": m["id"], "c": cid, "debut": CAL.iso(m["debut"]), "dom": m["dom"], "ext": m["ext"],
               "dom_id": m["h"], "ext_id": m["a"], "pari": k, "p": round(p, 3), "cote_min": round(1 / p + 0.004, 2),
               "faits": faits(m, k, joues, modele)} for k, p, (m, cid, joues, modele) in pris]
    matchs.sort(key=lambda m: (m["debut"], m["id"]))
    journal.append(f"{len(matchs)} match(s) retenu(s) sur {len(candidats)} : " + ", ".join(f"{m['dom']}–{m['ext']} {m['pari']} {m['p']}" for m in matchs))
    if visible:
        visible = {k: visible[k] for k in ("jour", "publie", "matchs", "ensemble") if k in visible}
    listes = {k: prec[k] for k in ("logos", "logos_svg") if prec and isinstance(prec.get(k), list)}   # tenues par logos_equipes.py
    return {"version": VERSION, "jour": publie.date().isoformat(), "publie": CAL.iso(publie), "genere": CAL.iso(maintenant),
            "mention": CAL.SOURCE["mention"], "ensemble": round(math.prod(m["p"] for m in matchs), 3) if matchs else None,
            "bilan": BILAN, "matchs": matchs, "precedent": visible, **listes}, journal


def main(argv=None, client=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--sortie", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "coupon.json"))
    p.add_argument("--maintenant", help="instant de référence ISO (tests)")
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
        donnees, journal = construire(client or CAL.Client(), precedent, maintenant)
    except RuntimeError as e:
        print(f"ÉCHEC : {e}. Coupon précédent conservé tel quel.")
        return 2
    print("\n".join(journal))
    if donnees is None:
        return 0
    tmp = a.sortie + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(donnees, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    os.replace(tmp, a.sortie)
    print(f"Écrit : {a.sortie} (visible à partir de {donnees['publie']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
