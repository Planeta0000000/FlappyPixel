#!/usr/bin/env python3
"""Минимальный сервер таблицы рекордов. Только стандартная библиотека Python 3.8+.

Запуск:   python3 leaderboard_server.py            (порт 8080)
          python3 leaderboard_server.py 9000       (свой порт)
Данные:   leaderboard.json рядом со скриптом.

GET  /top?playerId=ID         -> {"top":[{"name","score","skinId","isMe"}...10], "rank", "total", "best"}
POST /submit  {"playerId","name","score","skinId"}  -> тот же ответ

Хранится лучший счёт каждого игрока. Проверок на читерство нет: клиент присылает счёт сам.
Для курсовой этого хватает, для публикации нужна авторизация и проверка результатов на сервере.
"""
import json, os, re, sys, threading, tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

DB_PATH = os.path.join(os.environ.get('DATA_DIR', os.path.dirname(os.path.abspath(__file__))), 'leaderboard.json')LOCK = threading.Lock()
MAX_BODY = 2048
MAX_SCORE = 1_000_000
ID_RE = re.compile(r'^[A-Za-z0-9\-]{8,64}$')
SKIN_RE = re.compile(r'^[A-Za-z0-9_\-]{0,40}$')


def load():
    try:
        with open(DB_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(db):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(DB_PATH), suffix='.tmp')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(db, f, ensure_ascii=False)
    os.replace(tmp, DB_PATH)


def clean_name(raw):
    if not isinstance(raw, str):
        return ''
    s = ''.join(ch for ch in raw if ch.isalnum() or ch in ' _-')
    return ' '.join(s.split())[:10]


def snapshot(db, pid):
    ranked = sorted(db.items(), key=lambda kv: (-kv[1]['score'], kv[1].get('t', 0)))
    top = [{'name': v['name'], 'score': v['score'], 'skinId': v.get('skinId', ''), 'isMe': k == pid}
           for k, v in ranked[:10]]
    rank = 0
    for i, (k, _) in enumerate(ranked):
        if k == pid:
            rank = i + 1
            break
    return {'top': top, 'rank': rank, 'total': len(ranked), 'best': db.get(pid, {}).get('score', 0)}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path != '/top':
            return self._send(404, {'error': 'not found'})
        pid = parse_qs(u.query).get('playerId', [''])[0]
        if pid and not ID_RE.match(pid):
            return self._send(400, {'error': 'bad playerId'})
        with LOCK:
            self._send(200, snapshot(load(), pid))

    def do_POST(self):
        if urlparse(self.path).path != '/submit':
            return self._send(404, {'error': 'not found'})
        try:
            n = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            n = 0
        if n <= 0 or n > MAX_BODY:
            return self._send(400, {'error': 'bad size'})
        try:
            req = json.loads(self.rfile.read(n).decode('utf-8'))
            pid = req['playerId']; score = req['score']
        except (ValueError, KeyError, TypeError):
            return self._send(400, {'error': 'bad json'})
        name = clean_name(req.get('name'))
        skin = req.get('skinId', '')
        if not isinstance(pid, str) or not ID_RE.match(pid):
            return self._send(400, {'error': 'bad playerId'})
        if isinstance(score, bool) or not isinstance(score, int) or score < 1 or score > MAX_SCORE:
            return self._send(400, {'error': 'bad score'})
        if not name:
            return self._send(400, {'error': 'bad name'})
        if not isinstance(skin, str) or not SKIN_RE.match(skin):
            skin = ''
        with LOCK:
            db = load()
            cur = db.get(pid)
            if cur is None or score > cur['score']:
                import time
                db[pid] = {'name': name, 'score': score, 'skinId': skin, 't': time.time()}
            else:
                cur['name'] = name
                if skin:
                    cur['skinId'] = skin
            save(db)
            self._send(200, snapshot(db, pid))

    def log_message(self, fmt, *args):
        sys.stderr.write('%s - %s\n' % (self.address_string(), fmt % args))


if __name__ == '__main__':
   port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get('PORT', '8080'))
    print('Сервер рекордов на порту %d, база: %s' % (port, DB_PATH))
    ThreadingHTTPServer(('0.0.0.0', port), Handler).serve_forever()
