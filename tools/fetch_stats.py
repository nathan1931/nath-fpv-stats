"""Relevé hebdomadaire GRATUIT de YouTube (YouTube Data API v3) et Instagram (API Instagram de Meta).
Lancé par GitHub Actions chaque vendredi soir (.github/workflows/releve.yml).

Variables d'environnement (secrets GitHub) :
  YT_API_KEY   clé API Google (YouTube Data API v3)
  IG_TOKEN     jeton longue durée de l'API Instagram (Instagram Login)
  YT_CHANNEL   id de la chaîne (par défaut celle de nath-FPV)

Met à jour data/historique.json, data/activite.json, tools/raw_youtube.json, tools/raw_instagram.json,
puis data/videos.json (via build_videos.py) et data/status.json. TikTok n'est pas touché ici.
"""
import json, os, sys, datetime, urllib.request, urllib.parse, subprocess
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data'); TOOLS = os.path.join(ROOT, 'tools')
NOW = datetime.datetime.now(ZoneInfo('Europe/Paris'))
TODAY = NOW.date().isoformat()
SATURDAY = (NOW.date() - datetime.timedelta(days=6)).isoformat()
CHANNEL = os.environ.get('YT_CHANNEL', 'UC-wIJ3NTuljAtD9yl-rSlqg')
status = {'maj': NOW.isoformat(timespec='minutes')}


def get(url, params):
    q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    with urllib.request.urlopen(f'{url}?{q}', timeout=30) as r:
        return json.load(r)


def load(name):
    p = os.path.join(DATA, name)
    return json.load(open(p)) if os.path.exists(p) else {'rows': [], 'meta': []}


def save(name, obj, folder=DATA):
    with open(os.path.join(folder, name), 'w') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


hist, act = load('historique.json'), load('activite.json')


def upsert(rows, row, keys):
    rows[:] = [r for r in rows if any(r.get(k) != row.get(k) for k in keys)]
    rows.append(row)


def previous(plateforme, field):
    prev = [r for r in hist['rows'] if r['plateforme'] == plateforme and r['date'] < TODAY and r.get(field) is not None]
    return max(prev, key=lambda r: r['date'])[field] if prev else None


def delta(now, before):
    return None if now is None or before is None else max(0, now - before)


# ---------------- YouTube ----------------
def youtube():
    key = os.environ.get('YT_API_KEY')
    if not key:
        return 'pas de clé YT_API_KEY'
    API = 'https://www.googleapis.com/youtube/v3/'
    ch = get(API + 'channels', {'part': 'statistics,contentDetails', 'id': CHANNEL, 'key': key})['items'][0]
    st = ch['statistics']
    uploads = ch['contentDetails']['relatedPlaylists']['uploads']
    ids, token = [], None
    while True:
        pl = get(API + 'playlistItems', {'part': 'contentDetails', 'playlistId': uploads, 'maxResults': 50, 'pageToken': token, 'key': key})
        ids += [i['contentDetails']['videoId'] for i in pl['items']]
        token = pl.get('nextPageToken')
        if not token:
            break
    vids = []
    for i in range(0, len(ids), 50):
        r = get(API + 'videos', {'part': 'snippet,statistics,contentDetails', 'id': ','.join(ids[i:i + 50]), 'key': key})
        for v in r['items']:
            s = v['statistics']
            vids.append({'videoId': v['id'], 'title': v['snippet']['title'], 'publishedAt': v['snippet']['publishedAt'],
                         'viewCount': int(s.get('viewCount', 0)), 'likeCount': int(s['likeCount']) if 'likeCount' in s else None,
                         'commentCount': int(s['commentCount']) if 'commentCount' in s else None,
                         'duration': v['contentDetails'].get('duration')})
    save('raw_youtube.json', vids, TOOLS)
    abonnes, vues = int(st.get('subscriberCount', 0)), int(st.get('viewCount', 0))
    likes = sum(v['likeCount'] or 0 for v in vids)
    coms = sum(v['commentCount'] or 0 for v in vids)
    pv, pl_, pc = previous('YouTube', 'vues_totales'), previous('YouTube', 'likes_totaux'), previous('YouTube', 'commentaires_totaux')
    upsert(hist['rows'], {'date': TODAY, 'plateforme': 'YouTube', 'abonnes': abonnes, 'vues_totales': vues, 'likes_totaux': likes,
                          'commentaires_totaux': coms, 'publications': int(st.get('videoCount', len(vids))), 'origine': 'relevé'}, ['date', 'plateforme'])
    if pv is not None:
        upsert(act['rows'], {'semaine': TODAY, 'plateforme': 'YouTube', 'vues': delta(vues, pv), 'likes': delta(likes, pl_),
                             'commentaires': delta(coms, pc), 'partages': None}, ['semaine', 'plateforme'])
    return 'ok'


# ---------------- Instagram ----------------
def instagram():
    tok = os.environ.get('IG_TOKEN')
    if not tok:
        return 'pas de jeton IG_TOKEN'
    API = 'https://graph.instagram.com/v21.0/'
    # prolonge le jeton de 60 jours
    try:
        ref = get('https://graph.instagram.com/refresh_access_token', {'grant_type': 'ig_refresh_token', 'access_token': tok})
        exp = NOW + datetime.timedelta(seconds=int(ref.get('expires_in', 0)))
        status['instagram_jeton_expire'] = exp.date().isoformat()
        new = ref.get('access_token')
        if new and new != tok:
            if os.environ.get('GH_PAT'):
                subprocess.run(['gh', 'secret', 'set', 'IG_TOKEN', '--body', new], check=False,
                               env={**os.environ, 'GH_TOKEN': os.environ['GH_PAT']})
                status['instagram_jeton'] = 'renouvelé et enregistré'
            else:
                status['instagram_jeton'] = 'renouvelé mais pas enregistré (ajoute le secret GH_PAT)'
            tok = new
    except Exception as e:
        status['instagram_jeton'] = f'renouvellement impossible : {e}'
    me = get(API + 'me', {'fields': 'user_id,username,followers_count,media_count', 'access_token': tok})
    media, after = [], None
    while True:
        r = get(API + 'me/media', {'fields': 'id,caption,timestamp,permalink,media_type,media_product_type,like_count,comments_count',
                                   'limit': 50, 'after': after, 'access_token': tok})
        media += r.get('data', [])
        after = r.get('paging', {}).get('cursors', {}).get('after') if r.get('paging', {}).get('next') else None
        if not after:
            break
    posts = []
    for m in media:
        if m.get('media_type') != 'VIDEO' and m.get('media_product_type') != 'REELS':
            continue
        vals = {'likes': m.get('like_count'), 'comments': m.get('comments_count')}
        try:
            ins = get(API + f"{m['id']}/insights", {'metric': 'views,likes,comments,shares', 'access_token': tok})
            vals.update({d['name']: d['values'][0]['value'] for d in ins.get('data', [])})
        except Exception:
            pass
        posts.append({'id': m['id'], 'caption': m.get('caption'), 'timestamp': m['timestamp'], 'permalink': m['permalink'],
                      'insights': {'data': [{'name': k, 'values': [{'value': v}]} for k, v in vals.items() if v is not None]}})
    save('raw_instagram.json', posts, TOOLS)
    week = {}
    try:
        since = int(datetime.datetime.fromisoformat(SATURDAY).replace(tzinfo=ZoneInfo('Europe/Paris')).timestamp())
        r = get(API + 'me/insights', {'metric': 'views,likes,comments,shares', 'period': 'day', 'metric_type': 'total_value',
                                      'since': since, 'until': int(NOW.timestamp()), 'access_token': tok})
        week = {d['name']: d.get('total_value', {}).get('value') for d in r.get('data', [])}
    except Exception as e:
        status['instagram_semaine'] = f'stats de la semaine indisponibles : {e}'
    tot_views = sum(next((d['values'][0]['value'] for d in p['insights']['data'] if d['name'] == 'views'), 0) or 0 for p in posts)
    tot_likes = sum(next((d['values'][0]['value'] for d in p['insights']['data'] if d['name'] == 'likes'), 0) or 0 for p in posts)
    upsert(hist['rows'], {'date': TODAY, 'plateforme': 'Instagram', 'abonnes': me.get('followers_count'), 'vues_totales': tot_views,
                          'likes_totaux': tot_likes, 'publications': me.get('media_count'), 'origine': 'relevé'}, ['date', 'plateforme'])
    if week.get('views') is not None:
        upsert(act['rows'], {'semaine': TODAY, 'plateforme': 'Instagram', 'vues': week.get('views'), 'likes': week.get('likes'),
                             'commentaires': week.get('comments'), 'partages': week.get('shares')}, ['semaine', 'plateforme'])
    else:
        pv = previous('Instagram', 'vues_totales')
        if pv is not None:
            upsert(act['rows'], {'semaine': TODAY, 'plateforme': 'Instagram', 'vues': delta(tot_views, pv),
                                 'likes': delta(tot_likes, previous('Instagram', 'likes_totaux')), 'commentaires': None, 'partages': None},
                   ['semaine', 'plateforme'])
    return 'ok'


for name, fn in (('youtube', youtube), ('instagram', instagram)):
    try:
        status[name] = fn()
    except Exception as e:
        status[name] = f'erreur : {e}'
    print(name, status[name])

hist['rows'].sort(key=lambda r: (r['date'], r['plateforme']))
act['rows'].sort(key=lambda r: (r['semaine'], r['plateforme']))
save('historique.json', hist); save('activite.json', act); save('status.json', status)
subprocess.run([sys.executable, os.path.join(TOOLS, 'build_videos.py')], check=False)
if any(str(status.get(k, '')).startswith('erreur') for k in ('youtube', 'instagram')):
    sys.exit(1)
