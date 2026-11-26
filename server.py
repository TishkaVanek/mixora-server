from flask import Flask, request, jsonify, send_from_directory, Response
from yandex_music import Client
import urllib.request, urllib.parse, os, tempfile, yt_dlp

app = Flask(__name__, static_folder='.')
DEFAULT_TOKEN = 'y0__wgBEKzK7tIIGN74BiCKub76GTC9yu7SCGxVxc1Io_KduOdoYyVLLm0lZPdc'
clients = {}

def get_client(tok=None):
    t = (tok or DEFAULT_TOKEN).strip()
    if t not in clients:
        clients[t] = Client(t).init()
    return clients[t]

def fmt_tracks(items):
    res = []
    for it in items:
        t = it.track if hasattr(it, 'track') and it.track else it
        if not t or not getattr(t, 'id', None):
            continue
        art = ', '.join([a.name for a in t.artists]) if getattr(t, 'artists', None) else 'Artist'
        img = 'https://' + t.cover_uri.replace('%%', '400x400') if getattr(t, 'cover_uri', None) else ''
        res.append({'id': str(t.id), 'title': t.title, 'author': art, 'thumb': img})
    return res

def search_ytdlp(prefix, q, tag):
    opts = {'quiet': True, 'extract_flat': True, 'no_warnings': True, 'socket_timeout': 6}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"{prefix}:{q}", download=False)
        res = []
        for e in info.get('entries', []):
            if not e:
                continue
            thumbs = e.get('thumbnails') or []
            img = thumbs[-1].get('url', '') if thumbs else ''
            title = e.get('title', 'Track').replace(' - Topic', '')
            author = e.get('uploader', 'Artist').replace(' - Topic', '')
            link = e.get('webpage_url') or e.get('url') or f"{author} - {title}"
            res.append({'id': f"{tag}:{link}", 'title': title, 'author': author, 'thumb': img})
        return res

@app.route('/')
def index():
    return send_from_directory('.', 'index.html')

@app.route('/api/ping')
def ping():
    return jsonify({'ok': True})

@app.route('/api/account')
def account():
    try:
        c = get_client(request.args.get('token'))
        acc = c.me.account
        return jsonify({'name': acc.display_name or acc.login or 'User', 'login': acc.login})
    except Exception as ex:
        return jsonify({'error': str(ex)}), 400
@app.route('/api/search')
def search():
    q = request.args.get('q', '').strip()
    src = request.args.get('src', 'ym')
    if not q:
        return jsonify([])
    try:
        if src == 'sc':
            return jsonify(search_ytdlp('scsearch15', q, 'sc'))
        if src == 'sp':
            return jsonify(search_ytdlp('scsearch15', q + ' official', 'sp'))
        c = get_client(request.args.get('token'))
        s = c.search(q, type_='track')
        return jsonify(fmt_tracks(s.tracks.results[:20]) if s and s.tracks else [])
    except Exception as ex:
        print("SEARCH ERROR:", ex)
        return jsonify({'error': str(ex)}), 500

@app.route('/api/wave')
def wave():
    try:
        c = get_client(request.args.get('token'))
        st = c.rotor_station_tracks('user:onyourwave')
        return jsonify(fmt_tracks([s.track for s in st.sequence if getattr(s, 'track', None)]))
    except Exception as ex:
        return jsonify({'error': str(ex)}), 500

@app.route('/api/likes')
def likes():
    try:
        c = get_client(request.args.get('token'))
        lk = c.users_likes_tracks()
        return jsonify(fmt_tracks(lk.fetch_tracks()[:40]) if lk else [])
    except Exception as ex:
        return jsonify({'error': str(ex)}), 500

@app.route('/api/playlists')
def playlists():
    try:
        c = get_client(request.args.get('token'))
        pls = c.users_playlists_list()
        return jsonify([{'kind': p.kind, 'uid': p.owner.uid, 'title': p.title, 'count': p.track_count} for p in pls])
    except Exception as ex:
        return jsonify({'error': str(ex)}), 500

@app.route('/api/playlist/<int:uid>/<int:kind>')
def playlist_tracks(uid, kind):
    try:
        c = get_client(request.args.get('token'))
        pl = c.users_playlists(kind, uid)
        return jsonify(fmt_tracks(pl.tracks[:50]) if pl and pl.tracks else [])
    except Exception as ex:
        return jsonify({'error': str(ex)}), 500

@app.route('/api/lyrics/<path:tid>')
def lyrics(tid):
    if tid.startswith(('sc:', 'sp:')):
        return jsonify({'text': 'Текст доступен только для треков Яндекс Музыки.'})
    c = get_client(request.args.get('token'))
    for fmt in ('LRC', 'TEXT'):
        try:
            lyr = c.tracks_lyrics(tid, format=fmt) if fmt == 'LRC' else c.tracks_lyrics(tid)
            if lyr and getattr(lyr, 'download_url', None):
                txt = urllib.request.urlopen(lyr.download_url).read().decode('utf-8')
                return jsonify({'text': txt})
        except:
            pass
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
                    info = info['entries'][0]
            with open(tmp, 'rb') as f:
                data = f.read()
            hdr = {'Content-Disposition': f"attachment; filename*=UTF-8''{urllib.parse.quote(info.get('title','track') + '.mp3')}"} if request.args.get('dl') else {}
            return Response(data, content_type='audio/mpeg', headers=hdr)
        c = get_client(request.args.get('token'))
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

