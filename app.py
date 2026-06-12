import csv
import io
import os
import sqlite3
from datetime import datetime
from flask import Flask, jsonify, request, send_from_directory, Response

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH  = os.path.join(BASE_DIR, 'finance.db')


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute('''
            CREATE TABLE IF NOT EXISTS transactions (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                type        TEXT    NOT NULL,
                amount      REAL    NOT NULL,
                category    TEXT    NOT NULL,
                description TEXT    DEFAULT '',
                date        TEXT    NOT NULL,
                created_at  TEXT    NOT NULL
            )
        ''')
        conn.commit()


@app.route('/')
def index():
    return send_from_directory(BASE_DIR, 'index.html')

@app.route('/manifest.json')
def manifest():
    return send_from_directory(BASE_DIR, 'manifest.json')

@app.route('/sw.js')
def service_worker():
    resp = send_from_directory(BASE_DIR, 'sw.js')
    resp.headers['Content-Type']  = 'application/javascript'
    resp.headers['Cache-Control'] = 'no-cache'
    return resp

@app.route('/icon-<size>.png')
def icon(size):
    return send_from_directory(BASE_DIR, f'icon-{size}.png')


@app.route('/api/transactions', methods=['GET'])
def get_transactions():
    t     = request.args.get('type', 'all')
    month = request.args.get('month', '')
    q, p  = 'SELECT * FROM transactions WHERE 1=1', []
    if t != 'all':
        q += ' AND type=?'; p.append(t)
    if month:
        q += ' AND date LIKE ?'; p.append(f'{month}%')
    q += ' ORDER BY date DESC, id DESC'
    with get_db() as conn:
        rows = conn.execute(q, p).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route('/api/transactions', methods=['POST'])
def add_transaction():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({'error': 'Нет данных'}), 400
    try:
        amount = float(data.get('amount', 0))
        if amount <= 0:
            raise ValueError
    except (ValueError, TypeError):
        return jsonify({'error': 'Укажите сумму больше нуля'}), 400
    if not data.get('category'):
        return jsonify({'error': 'Выберите категорию'}), 400

    date       = data.get('date') or datetime.now().strftime('%Y-%m-%d')
    created_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    with get_db() as conn:
        cur = conn.execute(
            'INSERT INTO transactions (type,amount,category,description,date,created_at) VALUES (?,?,?,?,?,?)',
            (data['type'], amount, data['category'], data.get('description', ''), date, created_at)
        )
        conn.commit()
    return jsonify({'ok': True, 'id': cur.lastrowid}), 201


@app.route('/api/transactions/<int:tid>', methods=['DELETE'])
def delete_transaction(tid):
    with get_db() as conn:
        conn.execute('DELETE FROM transactions WHERE id=?', (tid,))
        conn.commit()
    return jsonify({'ok': True})


@app.route('/api/summary')
def get_summary():
    month = request.args.get('month', '')
    p, df = [], ''
    if month:
        df = 'AND date LIKE ?'; p.append(f'{month}%')

    with get_db() as conn:
        income  = conn.execute(f'SELECT COALESCE(SUM(amount),0) v FROM transactions WHERE type="income"  {df}', p).fetchone()['v']
        expense = conn.execute(f'SELECT COALESCE(SUM(amount),0) v FROM transactions WHERE type="expense" {df}', p).fetchone()['v']
        by_cat  = conn.execute(
            f'SELECT category, type, ROUND(SUM(amount),2) total FROM transactions WHERE 1=1 {df} GROUP BY category,type ORDER BY total DESC', p
        ).fetchall()
        monthly = conn.execute('''
            SELECT SUBSTR(date,1,7) month,
                   ROUND(SUM(CASE WHEN type="income"  THEN amount ELSE 0 END),2) income,
                   ROUND(SUM(CASE WHEN type="expense" THEN amount ELSE 0 END),2) expense
            FROM transactions GROUP BY month ORDER BY month DESC LIMIT 6
        ''').fetchall()

    return jsonify({
        'income':      round(income,  2),
        'expense':     round(expense, 2),
        'balance':     round(income - expense, 2),
        'by_category': [dict(r) for r in by_cat],
        'monthly':     list(reversed([dict(r) for r in monthly]))
    })


@app.route('/api/export')
def export_csv():
    month = request.args.get('month', '')
    q, p  = 'SELECT * FROM transactions WHERE 1=1', []
    if month:
        q += ' AND date LIKE ?'; p.append(f'{month}%')
    q += ' ORDER BY date DESC'
    with get_db() as conn:
        rows = conn.execute(q, p).fetchall()
    out = io.StringIO()
    w   = csv.writer(out)
    w.writerow(['ID', 'Тип', 'Сумма', 'Категория', 'Описание', 'Дата'])
    for r in rows:
        w.writerow([r['id'], 'Доход' if r['type'] == 'income' else 'Расход',
                    r['amount'], r['category'], r['description'], r['date']])
    filename = f'finance_{month or "all"}.csv'
    return Response(
        ('﻿' + out.getvalue()).encode('utf-8'),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename={filename}'}
    )


init_db()

if __name__ == '__main__':
    print('Финансы: http://localhost:5001')
    app.run(debug=True, port=5001)
