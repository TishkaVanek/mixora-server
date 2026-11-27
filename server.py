import os, urllib.request, urllib.parse, tempfile
from flask import Flask, request, jsonify, Response, send_from_directory
from yandex_music import Client
import yt_dlp

app = Flask(__name__, static_folder='.')
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def get_client(tok=''):
    t = (tok or os.environ.get('YM_TOKEN', '')).strip()
    return Client(t).init() if t else Client().init()

@app.route('/')
def index():
    return send_from_directory(BASE_DIR, 'index.html')

@app.route('/api/ping')
def ping():
    return jsonify({'ok': True})

def fmt_tracks(tracks):
    out = []
    for t in tracks:
        tr = getattr(t, 'track', t)
        if not tr or not getattr(tr, 'id', None):
            continue
        arts = ', '.join(a.name for a in (tr.artists or [])) or 'Неизвестен'
        cov = ('https://' + tr.cover_uri.replace('%%', '400x400')) if getattr(tr, 'cover_uri', None) else ''
        out.append({'id': str(tr.id), 'title': tr.title or 'Без названия', 'author': arts, 'thumb': cov})
    return out

@app.route('/api/wave')
def wave():
    try:
        c = get_client(request.args.get('token', ''))
        res = c.rotor_station_tracks('user:onyourwave')
        return jsonify(fmt_tracks(res.sequence if res else []))
    except Exception:
        return jsonify([])

@app.route('/api/radio/<tid>')
def track_radio(tid):
    try:
        if tid.startswith(('sc:', 'sp:')):
            return jsonify([])
        c = get_client(request.args.get('token', ''))
        res = c.rotor_station_tracks(f'track:{tid}')
        return jsonify(fmt_tracks(res.sequence if res else []))
    except Exception:
        return jsonify([])

@app.route('/api/artist/<aid>')
def artist_tracks(aid):
    try:
        c = get_client(request.args.get('token', ''))
        res = c.artists_tracks(aid, page_size=30)
        return jsonify(fmt_tracks(res.tracks if res else []))
    except Exception:
        return jsonify([])

@app.route('/api/likes')
def likes():
    try:
        c = get_client(request.args.get('token', ''))
        lk = c.users_likes_tracks()
        return jsonify(fmt_tracks(lk.fetch_tracks() if lk else []))
    except Exception:
        return jsonify([])

@app.route('/api/like', methods=['POST'])
def toggle_like():
    try:
        d = request.get_json(silent=True) or {}
        tid = str(d.get('id', ''))
        if not tid or tid.startswith(('sc:', 'sp:')):
            return jsonify({'ok': False})
        c = get_client(d.get('token', ''))
        if d.get('add', True):
            c.users_likes_tracks_add(tid)
        else:
            c.users_likes_tracks_remove(tid)
        return jsonify({'ok': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/playlists')
def playlists():
    try:
        c = get_client(request.args.get('token', ''))
        pls = c.users_playlists_list() or []
        return jsonify([{'uid': p.uid, 'kind': p.kind, 'title': p.title} for p in pls])
    except Exception:
        return jsonify([])

@app.route('/api/playlist/<uid>/<kind>')
def playlist_tracks(uid, kind):
    try:
        c = get_client(request.args.get('token', ''))
        pl = c.users_playlists(kind, uid)
        return jsonify(fmt_tracks(pl.tracks if pl else []))
    except Exception:
        return jsonify([])

@app.route('/api/search')
def search():
    q = request.args.get('q', '').strip()
    src = request.args.get('src', 'ym')
    if not q:
        return jsonify({'tracks': [], 'artists': [], 'playlists': []})
    try:
        if src in ('sc', 'sp'):
            pref = 'scsearch12:' if src == 'sc' else 'ytsearch12:'
            sq = f"{q} audio" if src == 'sp' else q
            with yt_dlp.YoutubeDL({'quiet': True, 'extract_flat': True}) as ydl:
                info = ydl.extract_info(f"{pref}{sq}", download=False)
                out = []
                for e in (info.get('entries') or []):
                    u = e.get('url') or e.get('webpage_url') or ''
                    if not u and e.get('id'):
                        u = f"https://youtube.com{e['id']}"
                    th = e.get('thumbnail') or (e.get('thumbnails')['url'] if e.get('thumbnails') else '')
                    out.append({'id': f"{src}:{u}", 'title': e.get('title', 'Трек'), 'author': e.get('uploader', 'SoundCloud' if src == 'sc' else 'Spotify'), 'thumb': th})
                return jsonify({'tracks': out, 'artists': [], 'playlists': []})
        c = get_client(request.args.get('token', ''))
        res = c.search(q, type_='all')
        if not res or not getattr(res, 'tracks', None):
            res = c.search(q, type_='track')
        trks = fmt_tracks(res.tracks.results if res and getattr(res, 'tracks', None) else [])
        arts, pls = [], []
        if res and getattr(res, 'artists', None) and res.artists.results:
            for a in res.artists.results[:6]:
                cov = ('https://' + a.cover.uri.replace('%%', '300x300')) if getattr(a, 'cover', None) and getattr(a.cover, 'uri', None) else ''
                arts.append({'id': str(a.id), 'name': a.name, 'thumb': cov})
        if res and getattr(res, 'playlists', None) and res.playlists.results:
            for p in res.playlists.results[:6]:
                cov = ('https://' + p.cover.uri.replace('%%', '300x300')) if getattr(p, 'cover', None) and getattr(p.cover, 'uri', None) else ''
                arts_owner = getattr(p.owner, 'login', '') if getattr(p, 'owner', None) else ''
                pls.append({'uid': str(p.uid), 'kind': str(p.kind), 'title': p.title, 'owner': arts_owner, 'thumb': cov})
        return jsonify({'tracks': trks, 'artists': arts, 'playlists': pls})
    except Exception as e:
        print("SEARCH ERROR:", e)
        return jsonify({'tracks': [], 'artists': [], 'playlists': []})

@app.route('/api/lyrics/<tid>')
def lyrics(tid):
    if tid.startswith(('sc:', 'sp:')):
        return jsonify({'text': 'Текст для этого источника недоступен.'})
    try:
        c = get_client(request.args.get('token', ''))
        lyr = c.tracks_lyrics(tid, format='LRC')
        txt = urllib.request.urlopen(lyr.download_url).read().decode('utf-8')
        return jsonify({'text': txt})
    except Exception:
        try:
            c = get_client(request.args.get('token', ''))
            lyr = c.tracks_lyrics(tid, format='TEXT')
            txt = urllib.request.urlopen(lyr.download_url).read().decode('utf-8')
            return jsonify({'text': txt})
        except Exception:
            return jsonify({'text': 'Текст для этого трека отсутствует.'})

@app.route('/api/audio')
def audio_stream():
    tid = request.args.get('id', '')
    try:
        if tid.startswith(('sc:', 'sp:')):
            query = tid[3:]
            tmp = os.path.join(tempfile.gettempdir(), 'mx_stream.mp3')
            if os.path.exists(tmp):
                os.remove(tmp)
            opts = {'quiet': True, 'format': 'bestaudio[ext=mp3]/bestaudio/best', 'outtmpl': tmp, 'no_warnings': True}
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(query, download=True)
                if 'entries' in info:
                    info = info['entries']
                with open(tmp, 'rb') as f:
                    data = f.read()
                hdr = {'Content-Disposition': f"attachment; filename*=UTF-8''{urllib.parse.quote(info.get('title', 'track') + '.mp3')}"} if request.args.get('dl') else {}
                return Response(data, content_type='audio/mpeg', headers=hdr)
        c = get_client(request.args.get('token', ''))
        track = next(iter(c.tracks(tid)))
        info = track.get_download_info(get_direct_links=True)
        best = max(info, key=lambda x: x.bitrate_in_kbps)
        req = urllib.request.urlopen(best.direct_link)
        hdr = {'Content-Disposition': f"attachment; filename*=UTF-8''{urllib.parse.quote(track.title + '.mp3')}"} if request.args.get('dl') else {}
        return Response(req.read(), content_type='audio/mpeg', headers=hdr)
    except Exception as ex:
        print("AUDIO ERROR:", ex)
        return jsonify({'error': str(ex)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
