"""Logos des équipes du calendrier et du coupon, en petites images WebP (96 px), dans calendrier/logos/.

Lancé par GitHub Actions après maj_calendrier.py et coupon_du_jour.py.

SOURCE AUTORISÉE : Wikimedia Commons seulement (fichiers sous licence libre ou du domaine public ; la marque reste
celle du club). L'adresse vient du champ teamIconUrl d'OpenLigaDB, ou de la table COMMONS ci-dessous (fichiers
vérifiés à la main). Toute autre adresse (site de ligue, Wikipédia hors Commons, hébergeur d'images, moteur de
recherche…) est REFUSÉE : le site affiche alors une icône neutre, jamais un logo approchant ou inventé.
Un logo déjà enregistré dont la réutilisation n'est pas établie (adresse hors Commons) N'EST PAS SUPPRIMÉ : son
fichier reste à sa place dans le dépôt (les anciennes versions du site et des scripts le retrouvent), il est inscrit
dans « archives » de logos/index.json (adresse d'origine, nom du fichier, empreinte SHA-256, date) et il sort du
manifeste public (listes « logos » et « logos_svg » de matchs.json et coupon.json) : le site affiche l'icône neutre.
Si un logo Commons arrive plus tard pour la même équipe, l'ancien fichier est d'abord déplacé dans logos/archive/.
Être sur Commons ne suffit pas : le fichier doit avoir été VÉRIFIÉ à la main (tables VERIFIES, COMMONS, CREDITS) et ne pas
figurer dans NON_ETABLIS. Sinon l'équipe garde ses initiales, et un logo déjà enregistré est archivé de la même façon.

Chaque logo est téléchargé UNE fois (index.json garde l'adresse d'origine) puis servi depuis le dépôt : le visiteur ne
contacte aucun site tiers. Les équipes sans logo sont réessayées tous les REESSAI jours (l'adresse de la source peut
changer) : la couverture se complète peu à peu, sans dépasser MAX_PAR_COURSE téléchargements ni DUREE_MAX secondes.
Pour retirer un logo à la demande d'un club : ajouter son numéro à "retires" dans logos/index.json (seul cas où un
fichier est effacé, archive comprise).
"""
import hashlib, io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
import maj_calendrier as CAL

ICI = os.path.dirname(os.path.abspath(__file__))
TAILLE, MAX_PAR_COURSE, MAX_OCTETS, MAX_SVG, PAUSE, DUREE_MAX = 96, 120, 4_000_000, 150_000, 2.0, 300
REESSAI = 7                          # jours avant de réessayer une équipe sans logo
# Numéro d'équipe OpenLigaDB → nom exact du fichier sur Wikimedia Commons (vérifié à la main, licence lue sur la page
# du fichier). Prioritaire sur l'adresse de la source. Fichiers trouvés par le logo officiel du club sur Wikidata
# (propriété P154), puis contrôlés un par un le 22/12/2026 (quatre autres trouvés par recherche directe sur Commons) : bon club, logo actuel (ni photo, ni ancien logo), fichier
# hébergé sur Commons, licence notée à droite. Une équipe féminine ou réserve porte l'écusson de son club.
# Un club absent d'ici n'a pas de logo libre connu : le site écrit ses initiales.
COMMONS = {
    16: "VfB Stuttgart 1893 Logo.svg",                 # VfB Stuttgart — domaine public
    54: "Hertha BSC Logo 2012.svg",                    # Hertha BSC — domaine public
    80: "1. FC Union Berlin Logo.svg",                 # 1. FC Union Berlin — domaine public
    87: "Borussia Mönchengladbach logo.svg",           # Borussia Mönchengladbach — domaine public
    115: "SpVgg Greuther Fürth 2017.svg",              # SpVgg Greuther Fürth — domaine public
    129: "VfL Bochum logo.svg",                        # VfL Bochum — domaine public
    175: "TSG Logo-Standard 4c.png",                   # TSG Hoffenheim — domaine public
    374: "Panathinaikos.svg",                          # Panathinaikos FC — domaine public
    377: "Feyenoord logo since 2009.svg",              # Feyenoord Rotterdam — domaine public
    727: "AZ Alkmaar.svg",                             # AZ Alkmaar — domaine public
    733: "FC Internazionale Milano 2021.svg",          # Inter Mailand — domaine public
    1066: "FC Thun Logo 2011.svg",                     # FC Thun — domaine public
    1208: "Logo GNK Dinamo Zagreb (2019).svg",         # Dinamo Zagreb — domaine public
    1279: "Wapen SC Cambuur.png",                      # SC Cambuur — CC BY-SA 4.0
    1484: "Viking Logo.png",                           # Viking — domaine public
    1770: "Feyenoord logo since 2009.svg",             # Feyenoord Rotterdam — domaine public
    1807: "Atalanta BC.png",                           # Atalanta Bergamo — domaine public
    1837: "BesiktasJK-Logo.svg",                       # Besiktas Istanbul — domaine public
    2331: "SSC Napoli 2024 (deep blue navy).svg",      # SSC Napoli — domaine public
    2491: "SK Sturm Graz.svg",                         # SK Sturm Graz — domaine public
    4199: "AC-Sparta-LOGO2021.svg",                    # Sparta Prag — domaine public
    4605: "Logo FC Lugano 2025.svg",                   # FC Lugano — domaine public
    4606: "Red Star Belgrade crest.svg",               # Roter Stern Belgrad — domaine public
    4828: "FK Jablonec logo.svg",                      # FK Jablonec — domaine public
    5250: "Ftclogo2020.png",                           # Ferencváros Budapest — domaine public
    6063: "FC Bayern München logo (2024).svg",         # FC Bayern München Frauen — domaine public
    6064: "TSG Logo-Standard 4c.png",                  # TSG 1899 Hoffenheim Frauen — domaine public
    6070: "VfL Wolfsburg logo 2026.svg",               # VfL Wolfsburg Frauen — domaine public
    6447: "1. FC Union Berlin Logo.svg",               # 1. FC Union Berlin Frauen — domaine public
    6978: "VfB Stuttgart 1893 Logo.svg",               # VfB Stuttgart Frauen — domaine public
    7082: "FCKairat logo.png",                         # FK Kairat — CC BY-SA 4.0
    7607: "HCFG logo.png",                             # Fribourg-Gottéron — domaine public
    7618: "Logo HC Davos.svg",                         # HC Davos — domaine public
    8811: "OFI Crete FC logo.svg",                     # OFI Kreta — domaine public
    8901: "FK Borac Banja Luka logo.png",              # Borac Banja Luka — domaine public
    8980: "Fortuna Sittard logo (PNG).png",            # Fortuna Sittard — CC BY-SA 4.0
    9002: "Juventus FC - logo black (Italy, 2020).svg", # Juventus FC (Women) — domaine public
    9007: "FC Internazionale Milano 2021.svg",         # Inter Milan (Women) — domaine public
    9012: "Oud-Heverlee Löwen.svg",                    # Oud-Heverlee Leuven (Women) — domaine public
}
# Fichiers de Wikimedia Commons VÉRIFIÉS le 22/12/2026 pour les adresses données par la source (OpenLigaDB) : présents sur
# Commons, classés « domaine public » (dessin simple, sous le seuil d'originalité ; la marque reste celle du club), sans
# demande de suppression. Un fichier de Commons absent d'ici, de COMMONS et de CREDITS n'est PAS affiché : initiales.
VERIFIES = frozenset((
    "1. FC Heidenheim 1846.svg",
    "1. FC Magdeburg.svg",
    "1. FC Nürnberg logo.svg",
    "Alemannia Aachen 2010.svg",
    "Arminia Bielefeld Logo 2021–.svg",
    "Borussia Dortmund logo.svg",
    "Brann logo.svg",
    "Calcio Como - logo (Italy, 2019-).svg",
    "Excelsior Rotterdam logo 2021.svg",
    "FC Ararat-Armenia logo.svg",
    "FC Groningen logo.svg",
    "FC Schalke 04 Logo.png",
    "FC Utrecht.svg",
    "FC Viktoria Köln 1904 Logo.svg",
    "Fc st pauli logo.svg",
    "Fortuna Düsseldorf.svg",
    "HNK Hajduk Split logo.svg",
    "Hamburger SV logo.svg",
    "Hannover 96 Logo.svg",
    "Holstein Kiel Logo.svg",
    "Inter d'Escaldes logo.png",
    "Jahn Regensburg logo2014.svg",
    "Karlsruher SC Logo 2.svg",
    "Lillestrøm SK logo.svg",
    "Logo 1 FC Kaiserslautern.svg",
    "Logo Energie Cottbus.svg",
    "Logo FC Bayern München (2002–2017).svg",
    "Logo Mainz 05.svg",
    "Logo SG Dynamo Dresden neu.svg",
    "Logo TSG Hoffenheim.svg",
    "Logo of AC Milan.svg",
    "Olympique de Marseille 2026 logo.svg",
    "PEC Zwolle logo.svg",
    "SC Fortuna Koeln Logo 2013–2019, 2026–.svg",
    "SC Paderborn 07 Logo.svg",
    "SC Verl Logo.svg",
    "SK Slovan Bratislava logo.svg",
    "SV Darmstadt 98 Logo.svg",
    "SV Elversberg Logo.svg",
    "SV Meppen Logo 2022.svg",
    "SV-Werder-Bremen-Logo.svg",
    "Servette FCCS logo.svg",
    "Svwaldhof.svg",
    "TSV Havelse logo.svg",
    "VfL Osnabrueck Logo 2021–.svg",
))
# Fichiers sous licence Creative Commons qui demande un crédit, avec permission du titulaire CONFIRMÉE sur Commons
# (ticket VRT). Nom du fichier → (équipe, auteur, licence). Le site en fait la liste « Crédits des logos ».
LICENCES_CC = {"CC BY-SA 4.0": "by-sa/4.0/", "CC BY-SA 3.0": "by-sa/3.0/", "CC BY-SA 3.0 DE": "by-sa/3.0/de/", "CC BY 4.0": "by/4.0/"}
CREDITS = {
    "1. FC Koeln Logo 2014–.svg": ("1. FC Köln", "1. FC Köln", "CC BY-SA 4.0"),
    "CSKA Sofia logo.svg": ("ZSKA Sofia", "cska.bg", "CC BY-SA 3.0"),
    "F.C. Hansa Rostock Logo.svg": ("Hansa Rostock", "Fußballclub Hansa Rostock e. V.", "CC BY-SA 3.0 DE"),
    "FCKairat logo.png": ("FK Kairat", "Жарас Жакыпбек", "CC BY-SA 4.0"),
    "Fortuna Sittard logo (PNG).png": ("Fortuna Sittard", "Fortuna Sittard B.V.", "CC BY-SA 4.0"),
    "Wapen SC Cambuur.png": ("SC Cambuur", "SC Cambuur", "CC BY-SA 4.0"),
    "Würzburger Kickers Logo.svg": ("Würzburger Kickers", "FC Würzburger Kickers AG", "CC BY-SA 3.0 DE"),
}
# Fichiers de Commons dont l'autorisation N'EST PAS ÉTABLIE (licence libre déclarée par un contributeur sans permission
# confirmée du club, ou demande de suppression ouverte) : jamais affichés, même si la source ou la table les donne.
# Un logo déjà enregistré depuis l'un d'eux est archivé (fichier gardé) et sort du manifeste public.
NON_ETABLIS = frozenset((
    "Escudo RC Celta de Vigo.svg",                   # Celta Vigo — CC BY-SA 3.0, dessin d'un contributeur, pas de permission du club
    "Galatasaray S.K. Logo 2026 5-stars.svg",        # Galatasaray — CC0 déclaré par un contributeur
    "Getafe CF Logo.png",                            # Getafe — CC BY-SA 4.0, source : site de presse
    "Go Ahead Eagles logo.svg",                      # Go Ahead Eagles — CC BY-SA 4.0, pris sur le site du club, sans permission confirmée
    "Jagiellonia Białystok Logo 1.png",              # Jagiellonia — CC0, auteur inconnu
    "NK Celje logo.png",                             # NK Celje — CC0 déclaré par un contributeur
    "Rot-Weiss Essen.png",                           # Rot-Weiss Essen — CC BY-SA 4.0 déclaré par un contributeur
    "SG Sonnenhof Großaspach logo.png",              # Sonnenhof Großaspach — GFDL déclarée par un contributeur
    "Slavia-symbol-nowordmark-RGB.png",              # Slavia Prag — CC BY-SA 4.0, pris sur le site du club, sans permission confirmée
    "USG.png",                                       # Union Saint-Gilloise — CC BY 4.0, demande de suppression ouverte
    "LASK-Logo 2023.svg",                            # LASK — demande de suppression ouverte
))


def autorisee(url):
    """Vrai seulement pour un fichier de Wikimedia Commons (licence libre ou domaine public)."""
    u = urllib.parse.urlsplit((url or "").strip().replace("http://", "https://", 1))
    if u.scheme != "https":
        return False
    if u.netloc in ("upload.wikimedia.org", "thumb.wikimedia.org"):
        return u.path.startswith("/wikipedia/commons/")
    return u.netloc == "commons.wikimedia.org" and u.path.startswith("/wiki/Special:FilePath/")


def fichier(url):
    """Nom du fichier de Wikimedia Commons lu dans l'adresse (chaîne vide si ce n'en est pas une)."""
    p = urllib.parse.unquote(urllib.parse.urlsplit((url or "").strip()).path)
    if "/wiki/Special:FilePath/" in p:
        return p.split("/wiki/Special:FilePath/", 1)[1].replace("_", " ")
    m = re.match(r"/wikipedia/commons/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/([^/]+)", p)
    return m.group(1).replace("_", " ") if m else ""


def verifie(url):
    """Vrai si le fichier a été contrôlé à la main (tables ci-dessus) et que son autorisation est établie."""
    f = fichier(url)
    return bool(f) and f not in NON_ETABLIS and (f in VERIFIES or f in CREDITS or f in COMMONS.values())


def source(i, urls):
    """Adresse à utiliser pour l'équipe i : table COMMONS d'abord, sinon l'adresse de la source si elle est autorisée et vérifiée."""
    if int(i) in COMMONS:
        u = "https://commons.wikimedia.org/wiki/Special:FilePath/" + COMMONS[int(i)].replace(" ", "_")
        return u if verifie(u) else ""
    u = urls.get(i) or ""
    return u if autorisee(u) and verifie(u) else ""


def adresse(url):
    """Vignette PNG de 250 px pour Wikimedia (les SVG n'y sont pas lisibles par Pillow) ; sinon l'adresse telle quelle."""
    url = (url or "").strip().replace("http://", "https://", 1)
    if not url.startswith("https://"):
        return []
    url = urllib.parse.quote(url, safe=":/?&=%+,;@()!*'~$")      # lettres accentuées et tirets longs des noms de fichiers
    if url.startswith("https://commons.wikimedia.org/wiki/Special:FilePath/"):
        return [url.split("?")[0] + "?width=250"]
    m = re.match(r"https://(?:upload|thumb)\.wikimedia\.org/wikipedia/([a-z-]+)/(?:thumb/)?([0-9a-f]/[0-9a-f]{2})/([^/?]+)", url)
    if m:
        base = f"https://upload.wikimedia.org/wikipedia/{m[1]}"
        png = m[3] + (".png" if m[3].lower().endswith(".svg") else "")
        return [f"{base}/thumb/{m[2]}/{m[3]}/250px-{png}"] + ([] if m[3].lower().endswith(".svg") else [f"{base}/{m[2]}/{m[3]}"])
    return [url]


def telecharger(url):
    r = urllib.request.Request(url, headers={"User-Agent": CAL.UA, "Accept": "image/png,image/webp,image/jpeg,image/gif"})
    with urllib.request.urlopen(r, timeout=20) as f:
        return f.read(MAX_OCTETS + 1)


def svg_sur(octets):
    """Un logo SVG est gardé tel quel (affiché dans <img> : aucun script ne s'y exécute) s'il est petit et autonome."""
    t = octets[:400].lstrip(b"\xef\xbb\xbf \r\n\t").lower()
    if not (t.startswith(b"<svg") or (t.startswith(b"<?xml") and b"<svg" in octets[:2000].lower())):
        return False
    bas = octets.lower()
    return len(octets) <= MAX_SVG and not any(x in bas for x in (b"<script", b"<foreignobject", b"javascript:", b'href="http', b"href='http", b"@import"))


def vignette(octets):
    from PIL import Image
    if len(octets) > MAX_OCTETS:
        raise ValueError("image trop lourde")
    im = Image.open(io.BytesIO(octets)).convert("RGBA")
    boite = im.getchannel("A").getbbox()          # marges transparentes retirées : tous les logos ont la même taille à l'écran
    if boite:
        im = im.crop(boite)
    k = TAILLE / max(im.size)                     # même taille pour tous : les petites images (32 px) sont agrandies
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    fond = Image.new("RGBA", (TAILLE, TAILLE), (0, 0, 0, 0))
    fond.paste(im, ((TAILLE - im.width) // 2, (TAILLE - im.height) // 2))
    s = io.BytesIO(); fond.save(s, "WEBP", quality=86, method=6)
    return s.getvalue()


def ecrire(chemin, octets):
    with open(chemin + ".tmp", "wb") as f:
        f.write(octets)
    os.replace(chemin + ".tmp", chemin)


def jsonb(d):
    return (json.dumps(d, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")


def main(dossier=ICI, client=None, prendre=telecharger, dormir=time.sleep):
    logos = os.path.join(dossier, "logos"); os.makedirs(logos, exist_ok=True)
    chemin, cal = os.path.join(logos, "index.json"), os.path.join(dossier, "matchs.json")
    lire = lambda p: json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    index, donnees = lire(chemin), lire(cal)
    faits, retires, svgs = dict(index.get("logos", {})), set(index.get("retires", [])), set(index.get("svg", []))
    essais = {i: e for i, e in (index.get("essais") or {}).items() if isinstance(e, dict) and isinstance(e.get("le"), str)}
    try:
        jour = CAL.lire_date(donnees["verifie"]).date()
    except (KeyError, TypeError, ValueError):
        jour = __import__("datetime").date.today()
    archives = {i: a for i, a in (index.get("archives") or {}).items() if isinstance(a, dict) and isinstance(a.get("fichier"), str)}
    etat = lambda: jsonb({"logos": faits, "svg": sorted(svgs), "retires": sorted(retires), "essais": essais, "archives": archives})
    avant = etat()
    # Retrait demandé par un club (liste « retires ») : seul cas où les fichiers sont effacés, archive comprise.
    for i in [i for i in set(faits) | set(archives) if int(i) in retires]:
        for f in [f"{i}.webp", f"{i}.svg", archives.get(i, {}).get("fichier", "")]:
            f = os.path.join(logos, *f.split("/")) if f else ""
            if f and os.path.isfile(f):
                os.remove(f)
        faits.pop(i, None); archives.pop(i, None); svgs.discard(int(i))
        print(f"logo {i} : retiré à la demande (fichier effacé)")
    # Logo dont la réutilisation n'est pas établie (adresse hors Wikimedia Commons) : fichier CONSERVÉ à sa place, inscrit
    # dans « archives » avec son empreinte, et sorti du manifeste public. Rien n'est supprimé.
    for i in [i for i, u in faits.items() if not ((int(i) in COMMONS or autorisee(u)) and verifie(u))]:
        nom = f"{i}.svg" if int(i) in svgs else f"{i}.webp"
        f = os.path.join(logos, nom)
        if os.path.isfile(f):
            archives[i] = {"source": faits[i], "fichier": nom, "sha256": hashlib.sha256(open(f, "rb").read()).hexdigest(),
                           "le": jour.isoformat(), "motif": "reutilisation non etablie"}
        del faits[i]; svgs.discard(int(i))
        print(f"logo {i} : archivé (réutilisation non établie), hors du manifeste public")
    def mettre_de_cote(i):
        """Avant d'écrire un nouveau logo pour une équipe archivée : l'ancien fichier part dans logos/archive/."""
        a = archives.get(i)
        if a and "/" not in a["fichier"] and os.path.isfile(os.path.join(logos, a["fichier"])):
            os.makedirs(os.path.join(logos, "archive"), exist_ok=True)
            os.replace(os.path.join(logos, a["fichier"]), os.path.join(logos, "archive", a["fichier"]))
            a["fichier"] = "archive/" + a["fichier"]
    def vieux(i):
        try:
            return (jour - __import__("datetime").date.fromisoformat(essais[i]["le"])).days >= REESSAI
        except (KeyError, ValueError):
            return True
    # Équipes utiles : celles des matchs publiés. Adresses relues seulement s'il manque un logo à (ré)essayer.
    voulus = {str(m[k]) for m in donnees.get("matchs", []) for k in ("dom_id", "ext_id") if isinstance(m.get(k), int)}
    # Une équipe qui vient d'entrer dans la table COMMONS n'attend pas REESSAI jours (son dernier essai n'avait pas d'adresse).
    nouveau = lambda i: int(i) in COMMONS and essais.get(i, {}).get("motif") == "source"
    manquants = {i for i in voulus if i not in faits and int(i) not in retires and (vieux(i) or nouveau(i))}
    if manquants:
        client, urls, s = client or CAL.Client(), {}, CAL.saison(CAL.lire_date(donnees["verifie"]))
        for c in donnees["competitions"]:
            if not c.get("code_source") or not any(str(m.get(k)) in manquants and int(m.get(k)) not in COMMONS for m in donnees["matchs"] if m["c"] == c["id"] for k in ("dom_id", "ext_id")):
                continue
            try:
                for m in client.json(f"/getmatchdata/{c['code_source']}/{s}"):
                    for t in (m["team1"], m["team2"]):
                        urls.setdefault(str(t["teamId"]), t.get("teamIconUrl") or "")
            except Exception as e:                     # noqa: BLE001
                print(f"{c['id']} : {type(e).__name__}: {e}")
        bloques = set()                                # hôtes qui demandent de ralentir (429) : on y revient à la prochaine course
        fin, pris = time.monotonic() + DUREE_MAX, 0    # durée limitée : le reste est pris à la course suivante
        for i in sorted(manquants, key=int):
            u0 = source(i, urls)
            if not u0:                                 # pas d'adresse, adresse hors Wikimedia Commons ou fichier non vérifié : initiales sur le site
                if autorisee(urls.get(i) or ""):
                    f = fichier(urls[i])
                    print(f"logo {i} : " + ("autorisation non établie, initiales" if f in NON_ETABLIS else "fichier de Commons à vérifier avant affichage") + f" ({f})")
                essais[i] = {"le": jour.isoformat(), "motif": "source"}
                continue
            if pris >= MAX_PAR_COURSE or time.monotonic() > fin:
                continue                               # plafond de la course : repris à la suivante
            essais_url = [u for u in adresse(u0) if urllib.parse.urlsplit(u).netloc not in bloques]
            if not essais_url:
                continue                               # hôte en pause : ni échec ni nouvel essai maintenant
            pris += 1
            for u in essais_url:
                try:
                    octets = prendre(u)
                    mettre_de_cote(i)
                    if svg_sur(octets):
                        ecrire(os.path.join(logos, f"{i}.svg"), octets); svgs.add(int(i))
                    else:
                        ecrire(os.path.join(logos, f"{i}.webp"), vignette(octets)); svgs.discard(int(i))
                    faits[i] = u0; essais.pop(i, None)
                    break
                except urllib.error.HTTPError as e:
                    print(f"logo {i} : HTTP {e.code} ({u})")
                    if e.code == 429:
                        bloques.add(urllib.parse.urlsplit(u).netloc); break
                except Exception as e:                 # noqa: BLE001 — logo illisible : icône neutre sur le site
                    print(f"logo {i} : {type(e).__name__}: {str(e)[:80]} ({u})")
                finally:
                    dormir(PAUSE)
            else:
                essais[i] = {"le": jour.isoformat(), "motif": "echec"}
    apres = etat()
    if apres != avant or not os.path.exists(chemin):
        ecrire(chemin, apres)
    ok = lambda i, ext: int(i) not in retires and os.path.exists(os.path.join(logos, f"{i}.{ext}"))
    dispo = sorted(int(i) for i in faits if int(i) not in svgs and ok(i, "webp"))
    dispo_svg = sorted(i for i in svgs if ok(i, "svg"))
    # Les deux fichiers lus par le site reçoivent la liste des logos réellement présents (rien d'autre n'y est modifié).
    for cible in (cal, os.path.join(dossier, "coupon.json")):
        d = lire(cible)
        if d and (d.get("logos") != dispo or d.get("logos_svg") != dispo_svg):
            d["logos"], d["logos_svg"] = dispo, dispo_svg
            ecrire(cible, (json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    dispo = dispo + dispo_svg
    print(f"{len(dispo)} logos disponibles (Wikimedia Commons), {len(voulus - {str(i) for i in dispo})} équipes avec icône neutre sur {len(voulus)}, {len(archives)} fichiers archivés hors manifeste")
    return 0


if __name__ == "__main__":
    sys.exit(main())
