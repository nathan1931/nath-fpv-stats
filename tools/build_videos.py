"""Construit data/videos.json : toutes les vidéos de nath-FPV sur YouTube, Instagram et TikTok,
avec un champ `groupe` qui rapproche la même vidéo publiée sur plusieurs réseaux.
Entrées : tools/raw_youtube.json (YouTube Data API), tools/raw_instagram.json (API Instagram), tools/raw_tiktok.json (vidIQ)."""
import json, re, unicodedata, difflib, datetime, sys, os

here = os.path.dirname(os.path.abspath(__file__))
# une liste par réseau : tools/raw_youtube.json, raw_instagram.json, raw_tiktok.json
raw = {}
for k in ('youtube', 'instagram', 'tiktok'):
    p = os.path.join(here, f'raw_{k}.json')
    raw[k] = json.load(open(p)) if os.path.exists(p) else []
raw['releve'] = datetime.date.today().isoformat()


def clean(t):
    t = re.sub(r'#\S+', '', t or '')
    t = ''.join(c for c in t if unicodedata.category(c)[0] in 'LNZP' or c in "'’")
    t = re.sub(r'\s+', ' ', t).strip(' -–—.,!?:;')
    return t


def key(t):
    t = unicodedata.normalize('NFKD', clean(t).lower())
    t = ''.join(c for c in t if c.isalnum() or c == ' ')
    return re.sub(r'\s+', ' ', t).strip()


def dur(iso):
    m = re.match(r'PT(?:(\d+)M)?(?:(\d+)S)?', iso or '')
    return (int(m.group(1) or 0) * 60 + int(m.group(2) or 0)) if m else None


rows = []
for v in raw.get('youtube', []):
    rows.append({'reseau': 'YouTube', 'id': v['videoId'], 'titre': clean(v['title']), 'date': v['publishedAt'][:10],
                 'vues': v.get('viewCount'), 'likes': v.get('likeCount'), 'commentaires': v.get('commentCount'),
                 'partages': None, 'duree': dur(v.get('duration')),
                 'lien': f"https://www.youtube.com/shorts/{v['videoId']}",
                 'miniature': f"https://i.ytimg.com/vi/{v['videoId']}/hqdefault.jpg"})
for p in raw.get('instagram', []):
    ins = {d['name']: d['values'][0]['value'] for d in p.get('insights', {}).get('data', [])}
    rows.append({'reseau': 'Instagram', 'id': p['id'], 'titre': clean(p.get('caption')), 'date': p['timestamp'][:10],
                 'vues': ins.get('views'), 'likes': ins.get('likes'), 'commentaires': ins.get('comments'),
                 'partages': ins.get('shares'), 'duree': None, 'lien': p['permalink'], 'miniature': None})
for t in raw.get('tiktok', []):
    rows.append({'reseau': 'TikTok', 'id': t['id'], 'titre': clean(t.get('title')),
                 'date': datetime.datetime.fromtimestamp(t['create_time'], datetime.timezone.utc).strftime('%Y-%m-%d'),
                 'vues': t.get('view_count'), 'likes': t.get('like_count'), 'commentaires': t.get('comment_count'),
                 'partages': t.get('share_count'), 'duree': t.get('duration'),
                 'lien': f"https://www.tiktok.com/@nath_fpv/video/{t['id']}", 'miniature': None})

# regroupement : même titre (approché) et dates à moins de 3 jours
groups = []
for r in sorted(rows, key=lambda r: r['date']):
    k = key(r['titre'])
    d = datetime.date.fromisoformat(r['date'])
    best = None
    for g in groups:
        if r['reseau'] in g['reseaux']:
            continue
        if abs((d - g['d']).days) <= 3 and (difflib.SequenceMatcher(None, k, g['k']).ratio() > 0.75 or (k and g['k'] and (k in g['k'] or g['k'] in k))):
            best = g; break
    if best is None:
        best = {'k': k, 'd': d, 'reseaux': set(), 'id': f"g{len(groups) + 1:03d}"}
        groups.append(best)
    best['reseaux'].add(r['reseau'])
    r['groupe'] = best['id']

rows.sort(key=lambda r: (r['date'], r['reseau']), reverse=True)
out = {'rows': rows, 'meta': [{'label': 'Source', 'value': 'vidIQ : vidiq_channel_videos (YouTube Shorts), vidiq_instagram_my_post_analytics (Reels), vidiq_tiktok_my_post_analytics. Vues, likes et commentaires depuis la publication.'},
                              {'label': 'Relevé', 'value': raw.get('releve', '')}]}
json.dump(out, open(os.path.join(here, '..', 'data', 'videos.json'), 'w'), ensure_ascii=False, indent=1)
print(len(rows), 'vidéos,', len(groups), 'groupes;', sum(1 for g in groups if len(g['reseaux']) > 1), 'publiées sur plusieurs réseaux')
