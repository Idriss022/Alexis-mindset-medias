"""Logos des équipes du calendrier et du coupon, en petites images WebP (96 px), dans calendrier/logos/.

Lancé par GitHub Actions après maj_calendrier.py et coupon_du_jour.py. Adresses des logos : champ teamIconUrl
d'OpenLigaDB. Chaque logo est téléchargé UNE fois (index.json garde l'adresse d'origine) puis servi depuis le dépôt :
le visiteur ne contacte aucun site tiers. Les logos restent la propriété des clubs ; ils ne servent qu'à identifier
les équipes. Pour en retirer un : ajouter son numéro à "retires" dans logos/index.json (il ne sera plus repris).
Pas de logo dans la source = initiales affichées par le site, jamais un autre logo.
"""
import io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
import maj_calendrier as CAL

ICI = os.path.dirname(os.path.abspath(__file__))
TAILLE, MAX_PAR_COURSE, MAX_OCTETS, MAX_SVG, PAUSE, DUREE_MAX = 96, 120, 4_000_000, 150_000, 2.0, 300


def adresse(url):
    """Vignette PNG de 250 px pour Wikimedia (les SVG n'y sont pas lisibles par Pillow) ; sinon l'adresse telle quelle."""
    url = (url or "").strip().replace("http://", "https://", 1)
    if not url.startswith("https://"):
        return []
    url = urllib.parse.quote(url, safe=":/?&=%+,;@()!*'~$")      # lettres accentuées et tirets longs des noms de fichiers
    if url.startswith("https://commons.wikimedia.org/wiki/Special:FilePath/"):
        return [url.split("?")[0] + "?width=250"]
    m = re.match(r"https://upload\.wikimedia\.org/wikipedia/([a-z-]+)/(?:thumb/)?([0-9a-f]/[0-9a-f]{2})/([^/?]+)", url)
    if m:
        base = f"https://upload.wikimedia.org/wikipedia/{m[1]}"
        png = m[3] + (".png" if m[3].lower().endswith(".svg") else "")
        return [f"{base}/thumb/{m[2]}/{m[3]}/250px-{png}"] + ([] if m[3].lower().endswith(".svg") else [f"{base}/{m[2]}/{m[3]}"])
    if url.startswith("https://img.uefa.com/") and "/32x32/" in url:
        return [url.replace("/32x32/", "/100x100/"), url]            # image plus grande quand elle existe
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
    faits, retires, echecs = index.get("logos", {}), set(index.get("retires", [])), index.get("echecs", {})
    svgs = set(index.get("svg", []))
    # Équipes utiles : celles des matchs publiés. Adresses relues seulement s'il manque un logo jamais essayé.
    voulus = {str(m[k]) for m in donnees.get("matchs", []) for k in ("dom_id", "ext_id") if isinstance(m.get(k), int)}
    manquants = {i for i in voulus if i not in faits and int(i) not in retires and echecs.get(i, 0) < 3}
    if manquants:
        client, urls, s = client or CAL.Client(), {}, CAL.saison(CAL.lire_date(donnees["verifie"]))
        for c in donnees["competitions"]:
            if not c.get("code_source") or not any(str(m.get(k)) in manquants for m in donnees["matchs"] if m["c"] == c["id"] for k in ("dom_id", "ext_id")):
                continue
            try:
                for m in client.json(f"/getmatchdata/{c['code_source']}/{s}"):
                    for t in (m["team1"], m["team2"]):
                        urls.setdefault(str(t["teamId"]), t.get("teamIconUrl") or "")
            except Exception as e:                     # noqa: BLE001
                print(f"{c['id']} : {type(e).__name__}: {e}")
        bloques = set()                                # hôtes qui demandent de ralentir (429) : on y revient à la prochaine course
        fin = time.monotonic() + DUREE_MAX             # durée limitée : le reste est pris à la course suivante
        for i in sorted(manquants, key=int)[:MAX_PAR_COURSE]:
            if time.monotonic() > fin:
                break
            essais = [u for u in adresse(urls.get(i)) if urllib.parse.urlsplit(u).netloc not in bloques]
            if not essais and adresse(urls.get(i)):
                continue                               # hôte en pause : ni échec ni nouvel essai maintenant
            for u in essais:
                try:
                    octets = prendre(u)
                    if svg_sur(octets):
                        ecrire(os.path.join(logos, f"{i}.svg"), octets); svgs.add(int(i))
                    else:
                        ecrire(os.path.join(logos, f"{i}.webp"), vignette(octets)); svgs.discard(int(i))
                    faits[i] = u; echecs.pop(i, None)
                    break
                except urllib.error.HTTPError as e:
                    print(f"logo {i} : HTTP {e.code} ({u})")
                    if e.code == 429:
                        bloques.add(urllib.parse.urlsplit(u).netloc); break
                except Exception as e:                 # noqa: BLE001 — logo illisible : initiales sur le site
                    print(f"logo {i} : {type(e).__name__}: {str(e)[:80]} ({u})")
                finally:
                    dormir(PAUSE)
            else:
                echecs[i] = echecs.get(i, 0) + 1
        ecrire(chemin, jsonb({"logos": faits, "svg": sorted(svgs), "retires": sorted(retires), "echecs": echecs}))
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
    print(f"{len(dispo)} logos disponibles, {len(voulus - {str(i) for i in dispo})} équipes sans logo sur {len(voulus)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
