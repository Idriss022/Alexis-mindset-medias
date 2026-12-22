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
# du fichier). Prioritaire sur l'adresse de la source. Vide = seules les adresses Commons d'OpenLigaDB servent.
COMMONS = {}


def autorisee(url):
    """Vrai seulement pour un fichier de Wikimedia Commons (licence libre ou domaine public)."""
    u = urllib.parse.urlsplit((url or "").strip().replace("http://", "https://", 1))
    if u.scheme != "https":
        return False
    if u.netloc in ("upload.wikimedia.org", "thumb.wikimedia.org"):
        return u.path.startswith("/wikipedia/commons/")
    return u.netloc == "commons.wikimedia.org" and u.path.startswith("/wiki/Special:FilePath/")


def source(i, urls):
    """Adresse à utiliser pour l'équipe i : table COMMONS d'abord, sinon l'adresse de la source si elle est autorisée."""
    if int(i) in COMMONS:
        return "https://commons.wikimedia.org/wiki/Special:FilePath/" + COMMONS[int(i)].replace(" ", "_")
    u = urls.get(i) or ""
    return u if autorisee(u) else ""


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
    for i in [i for i, u in faits.items() if not (int(i) in COMMONS or autorisee(u))]:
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
    manquants = {i for i in voulus if i not in faits and int(i) not in retires and vieux(i)}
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
            if not u0:                                 # pas d'adresse, ou adresse hors Wikimedia Commons : icône neutre sur le site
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
    for fichier in (cal, os.path.join(dossier, "coupon.json")):
        d = lire(fichier)
        if d and (d.get("logos") != dispo or d.get("logos_svg") != dispo_svg):
            d["logos"], d["logos_svg"] = dispo, dispo_svg
            ecrire(fichier, (json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    dispo = dispo + dispo_svg
    print(f"{len(dispo)} logos disponibles (Wikimedia Commons), {len(voulus - {str(i) for i in dispo})} équipes avec icône neutre sur {len(voulus)}, {len(archives)} fichiers archivés hors manifeste")
    return 0


if __name__ == "__main__":
    sys.exit(main())
