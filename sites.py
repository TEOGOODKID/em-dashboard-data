# -*- coding: utf-8 -*-
"""Page « Sites web » : lecture des fichiers de Virginie (Google Drive, lecture seule) et calcul du résumé par site.
Les fichiers de Virginie ne sont JAMAIS modifiés : on les lit seulement. Le résumé (une ligne par site) est publié chiffré avec le reste.
Règles de couleur : celles de Virginie (24/11), à faire valider par elle."""
import json, os, datetime as dt, collections

DRIVE_FOLDER = "1nl5ntHdPeU_nuQgWoblO2ZeiDQ8SdlOh"      # dossier « donnees » de Virginie
NEEDED = ["historique", "leads_historique", "fiches_google", "clients_metiers", "conversion"]
EXCLURE = {'Aero Wash'}  # parti le 10/12, fin le 19/12 (décision de Virginie du 11/12)
D = lambda s: dt.date.fromisoformat(s[:10])
CLICS_SHEET = "1Y_YdlqJVbtz8aZhXFWKSz_hmZq05Kp46lx2TkeZOV78"      # compteur de clics « Appeler » des sites (onglet Clics) : lecture seule


def _dom(u):
    """adresse -> domaine nu (sans https, sans www, sans sc-domain:)."""
    u = (u or "").lower().replace("sc-domain:", "").replace("https://", "").replace("http://", "")
    return u.split("/")[0].replace("www.", "").strip()


def fetch_clics(token, sheet=CLICS_SHEET):
    """Lit le compteur de clics « Appeler » (Google Sheets, lecture seule). Retourne [(date, domaine, numéro)], lignes de test ignorées."""
    import requests
    r = requests.get(f"https://sheets.googleapis.com/v4/spreadsheets/{sheet}/values/Clics!A1:E5000",
                     headers={"Authorization": "Bearer " + token}, timeout=60)
    r.raise_for_status()
    out = []
    for row in (r.json().get("values") or [])[1:]:
        row = list(row) + [""] * (5 - len(row))
        if (row[4] or "").strip():                              # une remarque = ligne de test : on ignore
            continue
        try:
            d = dt.datetime.strptime(row[0].strip(), "%d/%m/%Y %H:%M:%S").date()
        except Exception:
            continue
        out.append((d, _dom(row[1]), str(row[3])))
    return out


def fiches_ln(pack, mapping, last_full):
    """Appels + itinéraires par semaine (lundi→dimanche, semaines complètes) depuis nos propres chiffres, par site.
    mapping = {site: [identifiant de fiche, ...]} ; retourne {site: [{'semaine_fin','appels','itineraires'}, ...]}."""
    base = dt.date.fromisoformat(pack["base"]); J = pack["jours"]
    idx_of = {f["id"]: f["idx"] for f in pack["fiches"]}
    out = {}
    first_mon = base + dt.timedelta(days=(7 - base.weekday()) % 7)             # première semaine entièrement dans la série
    nweeks = 0
    wk_end = []
    m = first_mon
    while m + dt.timedelta(days=6) <= last_full:
        wk_end.append(m + dt.timedelta(days=6)); m += dt.timedelta(days=7)
    for site, ids in mapping.items():
        ns = {idx_of[i] for i in ids if i in idx_of}
        if not ns: continue
        acc = {e: [0, 0] for e in wk_end}; tot = 0
        for n, d, v, c, a, i in zip(J["n"], J["d"], J["v"], J["c"], J["a"], J["i"]):
            if n not in ns: continue
            day = base + dt.timedelta(days=d); tot += (v or 0) + (c or 0) + (a or 0) + (i or 0)
            e = day + dt.timedelta(days=6 - day.weekday())
            if e in acc: acc[e][0] += a or 0; acc[e][1] += i or 0
        if tot: out[site] = [{'semaine_fin': e.isoformat(), 'appels': acc[e][0], 'itineraires': acc[e][1]} for e in wk_end]
    return out


def fetch_donnees(token, folder=DRIVE_FOLDER):
    """Télécharge les fichiers JSON du dossier de Virginie. Lecture seule (jeton drive.readonly)."""
    import requests
    h = {"Authorization": "Bearer " + token}
    r = requests.get("https://www.googleapis.com/drive/v3/files", headers=h, timeout=60, params={
        "q": f"'{folder}' in parents and trashed=false", "fields": "files(id,name)", "pageSize": 100,
        "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})
    r.raise_for_status()
    ids = {f["name"][:-5]: f["id"] for f in r.json().get("files", []) if f["name"].endswith(".json")}
    manque = [n for n in NEEDED if n not in ids]
    if manque:
        raise RuntimeError("fichiers introuvables dans le dossier : " + ", ".join(manque))
    out = {}
    for n in NEEDED:
        g = requests.get(f"https://www.googleapis.com/drive/v3/files/{ids[n]}", headers=h, params={"alt": "media", "supportsAllDrives": "true"}, timeout=120)
        g.raise_for_status()
        out[n] = json.loads(g.content.decode("utf-8-sig"))
    return out


def build(data, ln=None, clics=None):
    """data = les fichiers de Virginie déjà lus : {nom_sans_extension: contenu JSON}.
    ln = nos propres chiffres de fiche par site (fiches_ln) ; clics = clics « Appeler » du site (fetch_clics)."""
    hist, leads, fiches = data['historique'], data['leads_historique'], data['fiches_google']
    clients, conv = data['clients_metiers'], {c['site']: c for c in data['conversion']}
    weeks = sorted({r['semaine'] for r in hist})
    ref = D(weeks[-1])                                                     # « semaine » = date de FIN de semaine : les données s'arrêtent là
    by_site = collections.defaultdict(dict)
    for r in hist: by_site[r['site']][r['semaine']] = r
    lead_by = collections.defaultdict(list)
    for r in leads: lead_by[r['site']].append(r)
    for v in lead_by.values(): v.sort(key=lambda r: r['releve'])
    fi_by = collections.defaultdict(list)
    for r in fiches:
        if r['complete']: fi_by[r['site']].append(r)
    for v in fi_by.values(): v.sort(key=lambda r: r['semaine_fin'])
    for site_, rows_ in (ln or {}).items():                              # nos propres chiffres remplacent la copie de Virginie (qui s'arrête au 15/11)
        fi_by[site_] = rows_
    dom_site = {}
    for r in hist:
        if r.get('url') and _dom(r['url']) and r['site'] not in dom_site.values(): dom_site.setdefault(_dom(r['url']), r['site'])
    cl_by = collections.defaultdict(list)
    for d_, dom_, num_ in (clics or []):
        if dom_ in dom_site: cl_by[dom_site[dom_]].append(d_)
    out = []
    for c in clients:
        if not c.get('suivi', True) or c['metier'] in ('Agence', 'Non relié') or c['site'] in EXCLURE: continue
        s = c['site']; w = by_site.get(s, {})
        ser = [w.get(k) for k in weeks[-12:]]
        def sm(keys, f): return sum((w[k][f] or 0) for k in keys if k in w)
        a, b = weeks[-4:], weeks[-8:-4]
        row = {'site': s, 'metier': c['metier'], 'google': bool(w), 'logo': None,
               'url': next((r['url'] for r in w.values() if r.get('url')), None),
               'clics': sm(a, 'clics'), 'clics_av': sm(b, 'clics'), 'impr': sm(a, 'impressions'), 'impr_av': sm(b, 'impressions'),
               'visiteurs': sm(a, 'visiteurs'), 'visiteurs_av': sm(b, 'visiteurs'),
               'courbe': [(x['clics'] if x else 0) for x in ser]}
        pos = [(w[k]['position'], w[k]['impressions']) for k in a if k in w and w[k]['position'] and w[k]['impressions']]
        row['position'] = round(sum(p * i for p, i in pos) / sum(i for _, i in pos), 1) if pos else None
        # formulaires (relevés du lundi) -----------------------------------------------------
        L = lead_by.get(s, []); forms = None; jours_forms = None; rythme = None; age = None; mel = None
        if L:
            last = L[-1]; mel = last.get('mise_en_ligne'); rythme = last.get('leads_mois')
            lim = D(last['releve']) - dt.timedelta(days=45)
            base_r = next((r for r in reversed(L) if D(r['releve']) <= lim), L[0])
            if base_r is not last:
                forms = last['leads'] - base_r['leads']; jours_forms = (D(last['releve']) - D(base_r['releve'])).days
            elif mel and (D(last['releve']) - D(mel)).days < 45:         # un seul relevé et site en ligne depuis moins de 45 jours : on prend « leads » tel quel
                forms = last['leads']; jours_forms = (D(last['releve']) - D(mel)).days
            else: forms = 0; jours_forms = 0
            row['releve'] = last['releve']; row['commentaire'] = last.get('commentaire')
            if mel: age = (D(last['releve']) - D(mel)).days
        row.update(forms=forms, jours_forms=jours_forms, forms_mois=rythme, mise_en_ligne=mel, age=age)
        # fiche Google (semaines complètes seulement) ----------------------------------------
        F = fi_by.get(s, []); fiche_ok = False; fi6 = fi4 = prev12 = None; fin = None
        if F:
            fin = F[-1]['semaine_fin']; fiche_ok = (ref - D(fin)).days <= 28
            dem = [r['appels'] + r['itineraires'] for r in F]
            fi6, fi4, prev12 = sum(dem[-6:]), sum(dem[-4:]), (sum(dem[-16:-4]) / max(1, len(dem[-16:-4])) * 4 if len(dem) > 4 else None)
        cl = cl_by.get(s, []); today_ = dt.date.today()
        cl45 = sum(1 for d_ in cl if (today_ - d_).days < 45) if clics is not None else None
        row.update(appels_site=cl45)
        row.update(fiche_suivie=bool(F), fiche_a_jour=fiche_ok, fiche_fin=fin, fiche_6s=fi6, fiche_4s=fi4)
        # couleur (règles du 24/11 transcrites ; à faire valider par Virginie) --------------
        forms_ok = forms is not None
        cv = conv.get(s)
        row['conversion'] = cv['taux'] if cv and cv.get('fiable') else None
        col, why = 'vert', ''
        if not forms_ok and not fiche_ok:
            col, why = 'gris', 'Ni formulaires comptés, ni fiche à jour'
        else:
            dem_tot = (forms or 0) + (cl45 or 0) + (fi6 or 0 if fiche_ok else 0)
            young = age is not None and age < 45
            if dem_tot == 0 and not young and bool(F) and not fiche_ok:
                col, why = 'orange', '0 formulaire en 45 jours ; fiche Google pas à jour (' + fin[8:10] + '/' + fin[5:7] + ') : à vérifier'
            elif dem_tot == 0 and not young:
                col, why = 'rouge', 'Aucune demande depuis ' + ('6 semaines (fiche) et ' if fiche_ok else '') + '45 jours (formulaires)'
            elif ((forms_ok and (forms or 0) == 0 and jours_forms and jours_forms >= 30 and not young) or (fiche_ok and fi4 == 0 and not young)) :
                col, why = 'orange', 'Aucune demande depuis 1 mois'
            elif fiche_ok and prev12 and prev12 >= 4 and fi4 < prev12 / 2:
                col, why = 'orange', 'Moitié moins de demandes que d’habitude (fiche)'
            elif forms_ok and rythme and rythme >= 2 and jours_forms and (forms or 0) / jours_forms * 30 < rythme / 2:
                col, why = 'orange', 'Moitié moins de formulaires que d’habitude'
            elif young and dem_tot == 0:
                col, why = 'vert', 'Site récent (moins de 45 jours)'
        row.update(couleur=col, raison=why)
        out.append(row)
    ordre = {'rouge': 0, 'orange': 1, 'gris': 2, 'vert': 3}
    out.sort(key=lambda r: (ordre[r['couleur']], r['site'].lower()))
    res = {'maj': ref.isoformat(), 'semaines': weeks[-12:], 'sites': out, 'source': 'Données de Virginie (collecte du lundi) ; fiches Google : nos chiffres'}
    if clics:
        res['clics_depuis'] = min(d_ for d_, _, _ in clics).isoformat()
    return res


def fetch_and_build(token, pack=None, mapping_file="sites_fiches.json"):
    donnees = fetch_donnees(token)
    ln = None
    if pack and os.path.exists(mapping_file):
        with open(mapping_file, encoding="utf-8") as fh:
            ln = fiches_ln(pack, json.load(fh), dt.date.fromisoformat(pack["last_full"]))
    try:
        clics = fetch_clics(token)
    except Exception as e:                                        # feuille pas encore partagée : on continue sans
        print("Compteur de clics « Appeler » illisible :", str(e)[:120], flush=True); clics = None
    d = build(donnees, ln, clics)
    d["lu_le"] = dt.date.today().isoformat()
    return d
