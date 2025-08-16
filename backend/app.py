import os
import random
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import Flask, request, jsonify, g
import telegram

# =========================
# Конфигурация через ENV
# =========================
BOT_TOKEN     = os.environ['BO8419230255:AAGGA49gAqqCXqp40_5jHvGPu9W-DtezhLIT_TOKEN']             # токен бота из @BotFather
CHANNEL_ID    = os.environ['CHANNEL_ID']            # "-1001234567890" — ваш закрытый канал
ALLOWED_ORIG  = os.environ.get('ORIGIN', '*')       # домен фронта, например "https://your-webapp.example.com"
FRONTEND_URL  = os.environ.get('FRONTEND_URL', 'https://your-webapp.example.com/index.html')
DB_PATH       = os.environ.get('DB_PATH', 'app.db')

# Если хотите считать "сутки" в конкретной зоне (например, Europe/London),
# просто используйте timedelta и локальный сдвиг; по умолчанию — UTC:
TZ = timezone.utc

# Призы (важно: совпадают с фронтендом)
PRIZES = [
    '🎁 Подарок',
    '💎 Бриллиант',
    '🍀 Удача',
    '❌ Пусто',
    '🤑 Деньги',
    '🏆 Трофей'
]

bot = telegram.Bot(token=BOT_TOKEN)
app = Flask(__name__)

# =========================
# DB helpers
# =========================
def get_db():
    db = getattr(g, '_db', None)
    if db is None:
        db = g._db = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_db(e=None):
    if hasattr(g, '_db'):
        g._db.close()

def init_db():
    sql = """
    PRAGMA journal_mode = WAL;
    CREATE TABLE IF NOT EXISTS spins (
      id       INTEGER PRIMARY KEY,
      user_id  INTEGER NOT NULL,
      ts       TIMESTAMP NOT NULL
    );
    CREATE TABLE IF NOT EXISTS referrals (
      id           INTEGER PRIMARY KEY,
      referrer_id  INTEGER NOT NULL,
      referred_id  INTEGER NOT NULL,
      ts           TIMESTAMP NOT NULL,
      UNIQUE(referrer_id, referred_id)
    );
    """
    db = get_db()
    db.executescript(sql)
    db.commit()

with app.app_context():
    init_db()

# =========================
# Утилиты
# =========================
def utcnow():
    return datetime.now(tz=TZ)

def start_of_utc_day(dt):
    return datetime(dt.year, dt.month, dt.day, tzinfo=TZ)

def user_subscribed(user_id: int) -> bool:
    """
    Проверка подписки на закрытый канал.
    Бот должен быть участником/админом канала.
    """
    try:
        member = bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        return member.status not in ('left', 'kicked')
    except telegram.error.BadRequest:
        return False

def get_status_for(user_id: int):
    """
    Возвращает словарь статуса: attempts_left, bonus, spins_today, ref_link.
    - 1 базовая попытка в сутки
    - +1 за каждого реферала, который СПИНАНУЛ за последние 24ч
    """
    now = utcnow()
    today_start = start_of_utc_day(now)
    since_24h = now - timedelta(hours=24)

    db = get_db()

    spins_today = db.execute(
        "SELECT COUNT(*) AS cnt FROM spins WHERE user_id=? AND ts>=?",
        (user_id, today_start)
    ).fetchone()['cnt']

    bonus_24h = db.execute(
        "SELECT COUNT(*) AS cnt FROM referrals WHERE referrer_id=? AND ts>=?",
        (user_id, since_24h)
    ).fetchone()['cnt']

    attempts_left = max(0, 1 + bonus_24h - spins_today)
    ref_link = f"{FRONTEND_URL}?referrer_id={user_id}"

    return {
        'attempts_left': attempts_left,
        'bonus': bonus_24h,
        'spins_today': spins_today,
        'ref_link': ref_link
    }

# =========================
# API эндпоинты
# =========================

@app.route('/health', methods=['GET'])
def health():
    return jsonify({'ok': True})

@app.route('/check-subscribe', methods=['POST'])
def check_subscribe():
    data = request.get_json(force=True)
    user_id = int(data.get('user_id'))
    return jsonify({'subscribed': user_subscribed(user_id)})

@app.route('/status', methods=['POST'])
def status():
    data = request.get_json(force=True)
    user_id = int(data.get('user_id'))
    return jsonify(get_status_for(user_id))

@app.route('/submit-lead', methods=['POST'])
def submit_lead():
    """
    Точка «спин»:
    - проверка попыток
    - запись спина
    - запись реферала (если referrer_id передан и не равен user_id)
    - отправка лида в закрытый канал
    - выдача случайного приза
    """
    data = request.get_json(force=True)
    user_id     = int(data['user_id'])
    name        = data['name'].strip()
    contact     = data['contact'].strip()
    referrer_id = data.get('referrer_id')
    referrer_id = int(referrer_id) if referrer_id is not None else None

    st = get_status_for(user_id)
    if st['attempts_left'] <= 0:
        return jsonify({'error': 'На сегодня попыток больше нет.'}), 400

    now = utcnow()
    db = get_db()
    # 1) фиксируем спин
    db.execute("INSERT INTO spins(user_id, ts) VALUES (?,?)", (user_id, now))
    db.commit()

    # 2) если есть реферер — фиксируем, что он получил бонус за РЕАЛЬНЫЙ спин
    if referrer_id and referrer_id != user_id:
        try:
            db.execute(
                "INSERT INTO referrals(referrer_id, referred_id, ts) VALUES (?,?,?)",
                (referrer_id, user_id, now)
            )
            db.commit()
        except sqlite3.IntegrityError:
            # уже считали этого реферала ранее — игнорируем
            pass

    # 3) отправляем лид в закрытый канал
    text = (
        f"📥 *Новая заявка:*\\n"
        f"UserID: `{user_id}`\\n"
        f"Имя: {name}\\n"
        f"Контакт: {contact}"
    )
    bot.send_message(chat_id=CHANNEL_ID, text=text, parse_mode='Markdown')

    # 4) выдаём приз
    prize = random.choice(PRIZES)
    return jsonify({'prize': prize})

# =========================
# CORS
# =========================
@app.after_request
def add_cors(r):
    r.headers['Access-Control-Allow-Origin']  = ALLOWED_ORIG
    r.headers['Access-Control-Allow-Headers'] = 'Content-Type'
    r.headers['Access-Control-Allow-Methods'] = 'POST, GET, OPTIONS'
    return r

if __name__ == "__main__":
    # prod-сервер запускайте через gunicorn/uvicorn; это — dev.
    app.run(host='0.0.0.0', port=5000)
