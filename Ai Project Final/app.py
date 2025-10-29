from ai_logic import fuzzy_match

from flask import (
    Flask, render_template, request, redirect, url_for,
    session, jsonify, flash
)
from werkzeug.security import check_password_hash, generate_password_hash
from functools import wraps
from database import init_db, get_db
from datetime import datetime
import sqlite3
import re
import math
from collections import Counter
import difflib

# --- Configuration ---
app = Flask(__name__)
app.secret_key = 'your-secret-key-change-in-production'  # change before deployment

# Initialize DB (calls init_db if needed)
with app.app_context():
    init_db()

# -----------------------
# Small NLP / matching helpers (Local AI)
# -----------------------
# Explanation (for viva):
# - We implement a small, explainable NLP pipeline:
#   1. Tokenize, lowercase, remove stopwords/punctuation.
#   2. Compute term-frequency (TF) vectors for small texts (queries + names/descriptions).
#   3. Use cosine similarity between query TF vector and candidate texts to find best matches.
#   4. Use difflib.get_close_matches as a fallback for short exact-name-like queries.
#   5. Maintain minimal context (last restaurant or last dish) in session so follow-up questions can refer back.

STOP_WORDS = {
    'the','is','and','in','on','at','a','an','of','for','to','with','from','by','how','can','i','you',
    'show','list','find','where','get','menu','available','serve','serves','which','what','its','it','that',
    'please','me','we','us','they','their','this','those','these','rate','rating','price','cost'
}

def tokenize(text):
    text = text.lower()
    text = re.sub(r'[^a-z0-9\s]', ' ', text)
    tokens = [t for t in text.split() if t and t not in STOP_WORDS]
    return tokens

def tf_vector(tokens):
    # simple term-frequency vector (Counter)
    return Counter(tokens)

def cosine_sim(counter_a, counter_b):
    # cosine similarity between two Counter term-frequency vectors
    if not counter_a or not counter_b:
        return 0.0
    # dot product
    dot = 0.0
    for k, v in counter_a.items():
        dot += v * counter_b.get(k, 0)
    norm_a = math.sqrt(sum(v*v for v in counter_a.values()))
    norm_b = math.sqrt(sum(v*v for v in counter_b.values()))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)

def best_menu_matches(conn, query, limit=6, min_score=0.10):
    """
    Return list of (name, price, restaurant, score) for menu items similar to query.
    Uses TF-cosine similarity and difflib as fallback.
    """
    q_tokens = tokenize(query)
    q_vec = tf_vector(q_tokens)
    rows = conn.execute('''
        SELECT m.id, m.name, m.price, r.name as restaurant, r.id as restaurant_id
        FROM menu_items m
        JOIN restaurants r ON m.restaurant_id = r.id
        WHERE r.status = "active"
    ''').fetchall()

    scored = []
    # precompute vectors
    for r in rows:
        text = f"{r['name']}"
        vec = tf_vector(tokenize(text))
        score = cosine_sim(q_vec, vec)
        scored.append((r, score))

    # keep ones above threshold
    results = [(r['name'], r['price'], r['restaurant'], r['id'], score) for (r, score) in scored if score >= min_score]
    # if nothing found, try word-by-word loose match (lower threshold)
    if not results:
        # word-by-word check
        found = []
        words = q_tokens
        for w in words:
            res = conn.execute('''
                SELECT m.id, m.name, m.price, r.name as restaurant, r.id as restaurant_id
                FROM menu_items m
                JOIN restaurants r ON m.restaurant_id = r.id
                WHERE m.name LIKE ? AND r.status = "active"
            ''', (f'%{w}%',)).fetchall()
            for rr in res:
                found.append((rr['name'], rr['price'], rr['restaurant'], rr['id'], 0.05))
        results = found

    # As another fallback, use difflib on menu names
    if not results:
        names = [r['name'] for r in rows]
        close = difflib.get_close_matches(query, names, n=limit, cutoff=0.6)
        for c in close:
            rr = next(filter(lambda x: x['name']==c, rows))
            results.append((rr['name'], rr['price'], rr['restaurant'], rr['id'], 0.6))

    # sort by score descending and return unique menu ids
    results_sorted = sorted(results, key=lambda x: x[4], reverse=True)
    seen = set()
    final = []
    for name, price, resto, mid, score in results_sorted:
        if mid in seen: 
            continue
        seen.add(mid)
        final.append({'name': name, 'price': price, 'restaurant': resto, 'menu_id': mid, 'score': float(score)})
        if len(final) >= limit:
            break
    return final

def best_restaurant_matches(conn, query, limit=6, min_score=0.08):
    q_tokens = tokenize(query)
    q_vec = tf_vector(q_tokens)
    rows = conn.execute('SELECT id, name, cuisine, description, rating FROM restaurants WHERE status = "active"').fetchall()
    scored = []
    for r in rows:
        text = f"{r['name']} {r.get('cuisine','') or ''} {r.get('description','') or ''}"
        vec = tf_vector(tokenize(text))
        score = cosine_sim(q_vec, vec)
        scored.append((r, score))
    results = [ (r, score) for (r,score) in scored if score >= min_score ]
    # fallback difflib for short queries
    if not results:
        names = [r['name'] for r in rows]
        close = difflib.get_close_matches(query, names, n=limit, cutoff=0.6)
        for c in close:
            rr = next(filter(lambda x: x['name']==c, rows))
            results.append((rr, 0.6))
    results_sorted = sorted(results, key=lambda x: x[1], reverse=True)
    final = []
    for r, score in results_sorted[:limit]:
        final.append({'id': r['id'], 'name': r['name'], 'cuisine': r['cuisine'], 'rating': r['rating'], 'score': float(score)})
    return final

def intent_from_text(text):
    """
    Very small rule-based intent detector.
    Returns one of: 'show_restaurants', 'find_dish', 'restaurant_menu', 'ask_rating', 'greeting', 'unknown'
    """
    t = text.lower()
    if any(w in t for w in ('hi','hello','hey','hey there','good morning','good evening')):
        return 'greeting'
    if any(k in t for k in ('show restaurants','list restaurants','show places','list places','restaurants','places')):
        return 'show_restaurants'
    if any(k in t for k in ('where can i','where to get','where can we get','where can i get','find','get','serve','served','available')):
        # If message includes 'menu' or 'menu of' it's probably restaurant_menu
        if 'menu of' in t or 'menu for' in t or ('menu' in t and 'where' not in t):
            return 'restaurant_menu'
        return 'find_dish'
    if any(k in t for k in ('rating','rate','stars','best','top','highest')):
        return 'ask_rating'
    if 'menu' in t:
        return 'restaurant_menu'
    return 'unknown'

# -----------------------
# Helpers / Decorators
# -----------------------
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login to continue', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def role_required(role):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('login'))
            if session.get('role') != role:
                flash('Unauthorized access', 'error')
                return redirect(url_for('index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def _init_cart():
    if 'cart' not in session:
        session['cart'] = []
        session.modified = True

# Utility to format INR in templates if needed
@app.template_filter('inr')
def format_inr(value):
    try:
        return "₹{:.2f}".format(float(value))
    except:
        return value

# Context processor to expose small bits to all templates (cart count, chat enabled)
@app.context_processor
def inject_globals():
    cart = session.get('cart', [])
    cart_count = sum(int(c.get('quantity', 0)) for c in cart) if cart else 0
    return {
        'cart_count': cart_count,
        'chat_enabled': True,            # templates can use this to decide whether to show chat button
        'chat_url': url_for('chat')
    }

# -----------------------
# Auth & Home
# -----------------------
@app.route('/')
def index():
    conn = get_db()
    restaurants = conn.execute('SELECT * FROM restaurants WHERE status = "active"').fetchall()
    conn.close()
    return render_template('index.html', restaurants=restaurants)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        role = request.form.get('role', 'customer')

        conn = get_db()
        try:
            conn.execute(
                'INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)',
                (name, email, generate_password_hash(password), role)
            )
            conn.commit()
            flash('Registration successful! Please login.', 'success')
            return redirect(url_for('login'))
        except Exception:
            flash('Email already exists or error occurred', 'error')
        finally:
            conn.close()

    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        conn = get_db()
        user = conn.execute('SELECT * FROM users WHERE email = ?', (email,)).fetchone()
        conn.close()

        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['name'] = user['name']
            session['role'] = user['role']

            if user['role'] == 'admin':
                return redirect(url_for('admin_dashboard'))
            elif user['role'] == 'owner':
                return redirect(url_for('owner_dashboard'))
            else:
                return redirect(url_for('index'))
        else:
            flash('Invalid credentials', 'error')

    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

# -----------------------
# Customer & Restaurant
# -----------------------
@app.route('/restaurant/<int:id>')
def restaurant(id):
    conn = get_db()
    restaurant = conn.execute('SELECT * FROM restaurants WHERE id = ?', (id,)).fetchone()
    menu_items = conn.execute('SELECT * FROM menu_items WHERE restaurant_id = ?', (id,)).fetchall()
    reviews = conn.execute('''
        SELECT r.*, u.name as user_name
        FROM reviews r
        JOIN users u ON r.user_id = u.id
        WHERE r.restaurant_id = ?
        ORDER BY r.created_at DESC
    ''', (id,)).fetchall()
    conn.close()
    return render_template('restaurant.html', restaurant=restaurant, menu_items=menu_items, reviews=reviews)

@app.route('/cart')
@login_required
def cart():
    return render_template('cart.html')

# Checkout creates order rows (same behavior you had)
@app.route('/checkout', methods=['POST'])
@login_required
def checkout():
    data = request.get_json()
    cart_items = data.get('items', [])
    restaurant_id = data.get('restaurant_id')
    total = data.get('total', 0)

    if not cart_items:
        return jsonify({'success': False, 'message': 'Cart is empty'})

    conn = get_db()
    cursor = conn.cursor()

    try:
        cursor.execute('''
            INSERT INTO orders (user_id, restaurant_id, status, total, created_at)
            VALUES (?, ?, ?, ?, ?)
        ''', (session['user_id'], restaurant_id, 'Pending', total, datetime.utcnow()))
        order_id = cursor.lastrowid

        for item in cart_items:
            cursor.execute('''
                INSERT INTO order_items (order_id, menu_item_id, quantity, price)
                VALUES (?, ?, ?, ?)
            ''', (order_id, item['id'], item['quantity'], item['price']))

        conn.commit()
        return jsonify({'success': True, 'order_id': order_id})
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': str(e)})
    finally:
        conn.close()

@app.route('/orders')
@login_required
def orders():
    conn = get_db()
    user_orders = conn.execute('''
        SELECT o.*, r.name as restaurant_name, r.image as restaurant_image
        FROM orders o
        JOIN restaurants r ON o.restaurant_id = r.id
        WHERE o.user_id = ?
        ORDER BY o.created_at DESC
    ''', (session['user_id'],)).fetchall()
    conn.close()
    return render_template('order.html', orders=user_orders)

@app.route('/order/<int:id>')
@login_required
def order_detail(id):
    conn = get_db()
    order = conn.execute('''
        SELECT o.*, r.name as restaurant_name
        FROM orders o
        JOIN restaurants r ON o.restaurant_id = r.id
        WHERE o.id = ? AND o.user_id = ?
    ''', (id, session['user_id'])).fetchone()

    if not order:
        flash('Order not found', 'error')
        return redirect(url_for('orders'))

    order_items = conn.execute('''
        SELECT oi.*, mi.name, mi.image
        FROM order_items oi
        JOIN menu_items mi ON oi.menu_item_id = mi.id
        WHERE oi.order_id = ?
    ''', (id,)).fetchall()
    conn.close()
    return render_template('order_detail.html', order=order, items=order_items)

# Reviews
@app.route('/review/<int:restaurant_id>', methods=['POST'])
@login_required
def add_review(restaurant_id):
    rating = request.form.get('rating', type=int)
    comment = request.form.get('comment')

    conn = get_db()
    cursor = conn.cursor()

    try:
        cursor.execute('''
            INSERT INTO reviews (user_id, restaurant_id, rating, comment, created_at)
            VALUES (?, ?, ?, ?, ?)
        ''', (session['user_id'], restaurant_id, rating, comment, datetime.utcnow()))

        cursor.execute('SELECT AVG(rating) as avg_rating FROM reviews WHERE restaurant_id = ?', (restaurant_id,))
        avg_rating = cursor.fetchone()['avg_rating'] or 0

        cursor.execute('UPDATE restaurants SET rating = ? WHERE id = ?', (round(avg_rating, 1), restaurant_id))
        conn.commit()
        flash('Review added successfully', 'success')
    except Exception:
        conn.rollback()
        flash('Error adding review', 'error')
    finally:
        conn.close()

    return redirect(url_for('restaurant', id=restaurant_id))

# Search API (keeps your previous behavior)
@app.route('/api/search')
def search():
    query = request.args.get('q', '')
    cuisine = request.args.get('cuisine', '')
    min_rating = request.args.get('rating', type=float, default=0)

    conn = get_db()
    sql = 'SELECT * FROM restaurants WHERE status = "active"'
    params = []

    if query:
        sql += ' AND name LIKE ?'
        params.append(f'%{query}%')

    if cuisine:
        sql += ' AND cuisine = ?'
        params.append(cuisine)

    if min_rating > 0:
        sql += ' AND rating >= ?'
        params.append(min_rating)

    restaurants = conn.execute(sql, params).fetchall()
    conn.close()

    return jsonify([dict(r) for r in restaurants])

# -----------------------
# Owner / Admin routes (kept; minimal changes)
# -----------------------
@app.route('/owner/dashboard')
@role_required('owner')
def owner_dashboard():
    conn = get_db()
    restaurants = conn.execute('SELECT * FROM restaurants WHERE owner_id = ?', (session['user_id'],)).fetchall()
    orders = conn.execute('''
        SELECT o.*, r.name as restaurant_name, u.name as customer_name
        FROM orders o
        JOIN restaurants r ON o.restaurant_id = r.id
        JOIN users u ON o.user_id = u.id
        WHERE r.owner_id = ?
        ORDER BY o.created_at DESC
        LIMIT 20
    ''', (session['user_id'],)).fetchall()
    conn.close()
    return render_template('owner_dashboard.html', restaurants=restaurants, orders=orders)

@app.route('/owner/restaurant/add', methods=['POST'])
@role_required('owner')
def add_restaurant():
    name = request.form['name']
    cuisine = request.form['cuisine']
    image = request.form['image']
    conn = get_db()
    conn.execute('INSERT INTO restaurants (name, cuisine, image, owner_id) VALUES (?, ?, ?, ?)',
                 (name, cuisine, image, session['user_id']))
    conn.commit()
    conn.close()
    flash('Restaurant added successfully', 'success')
    return redirect(url_for('owner_dashboard'))

@app.route('/owner/menu/<int:restaurant_id>')
@role_required('owner')
def manage_menu(restaurant_id):
    conn = get_db()
    restaurant = conn.execute('SELECT * FROM restaurants WHERE id = ? AND owner_id = ?', (restaurant_id, session['user_id'])).fetchone()
    if not restaurant:
        flash('Restaurant not found', 'error')
        return redirect(url_for('owner_dashboard'))
    menu_items = conn.execute('SELECT * FROM menu_items WHERE restaurant_id = ?', (restaurant_id,)).fetchall()
    conn.close()
    return render_template('manage_menu.html', restaurant=restaurant, menu_items=menu_items)

@app.route('/owner/menu/add', methods=['POST'])
@role_required('owner')
def add_menu_item():
    restaurant_id = request.form['restaurant_id']
    name = request.form['name']
    price = request.form['price']
    description = request.form.get('description', '')
    image = request.form.get('image', '')
    conn = get_db()
    restaurant = conn.execute('SELECT * FROM restaurants WHERE id = ? AND owner_id = ?', (restaurant_id, session['user_id'])).fetchone()
    if restaurant:
        conn.execute('INSERT INTO menu_items (name, price, restaurant_id, image, description) VALUES (?, ?, ?, ?, ?)',
                     (name, price, restaurant_id, image, description))
        conn.commit()
        flash('Menu item added successfully', 'success')
    else:
        flash('Unauthorized', 'error')
    conn.close()
    return redirect(url_for('manage_menu', restaurant_id=restaurant_id))

@app.route('/owner/menu/delete/<int:id>', methods=['POST'])
@role_required('owner')
def delete_menu_item(id):
    conn = get_db()
    item = conn.execute('''
        SELECT mi.*, r.owner_id
        FROM menu_items mi
        JOIN restaurants r ON mi.restaurant_id = r.id
        WHERE mi.id = ?
    ''', (id,)).fetchone()
    if item and item['owner_id'] == session['user_id']:
        conn.execute('DELETE FROM menu_items WHERE id = ?', (id,))
        conn.commit()
        flash('Menu item deleted', 'success')
    else:
        flash('Unauthorized', 'error')
    conn.close()
    return redirect(request.referrer or url_for('owner_dashboard'))

@app.route('/owner/order/update/<int:id>', methods=['POST'])
@role_required('owner')
def update_order_status(id):
    status = request.form.get('status')
    conn = get_db()
    order = conn.execute('''
        SELECT o.* FROM orders o
        JOIN restaurants r ON o.restaurant_id = r.id
        WHERE o.id = ? AND r.owner_id = ?
    ''', (id, session['user_id'])).fetchone()
    if order:
        conn.execute('UPDATE orders SET status = ? WHERE id = ?', (status, id))
        conn.commit()
        flash('Order status updated', 'success')
    else:
        flash('Unauthorized', 'error')
    conn.close()
    return redirect(url_for('owner_dashboard'))

# Analytics kept as-is
@app.route('/owner/analytics')
@role_required('owner')
def owner_analytics():
    conn = get_db()
    restaurants = conn.execute('SELECT id, name FROM restaurants WHERE owner_id = ?', (session['user_id'],)).fetchall()
    restaurant_ids = [r['id'] for r in restaurants]
    if not restaurant_ids:
        conn.close()
        return render_template('analytics.html', stats={})
    revenue = conn.execute('''
        SELECT SUM(total) as total_revenue 
        FROM orders o 
        JOIN restaurants r ON o.restaurant_id = r.id 
        WHERE r.owner_id = ?
    ''', (session['user_id'],)).fetchone()
    total_orders = conn.execute('''
        SELECT COUNT(*) as count 
        FROM orders o 
        JOIN restaurants r ON o.restaurant_id = r.id 
        WHERE r.owner_id = ?
    ''', (session['user_id'],)).fetchone()
    top_dishes = conn.execute('''
        SELECT mi.name, SUM(oi.quantity) as total_sold
        FROM order_items oi
        JOIN menu_items mi ON oi.menu_item_id = mi.id
        JOIN orders o ON oi.order_id = o.id
        JOIN restaurants r ON o.restaurant_id = r.id
        WHERE r.owner_id = ?
        GROUP BY mi.id
        ORDER BY total_sold DESC
        LIMIT 5
    ''', (session['user_id'],)).fetchall()
    daily_orders = conn.execute('''
        SELECT DATE(created_at) as date, COUNT(*) as count
        FROM orders o
        JOIN restaurants r ON o.restaurant_id = r.id
        WHERE r.owner_id = ?
        GROUP BY DATE(created_at)
        ORDER BY date DESC
        LIMIT 7
    ''', (session['user_id'],)).fetchall()
    conn.close()
    stats = {
        'revenue': revenue['total_revenue'] or 0,
        'orders': total_orders['count'] or 0,
        'top_dishes': top_dishes,
        'daily_orders': list(reversed(daily_orders))
    }
    return render_template('analytics.html', stats=stats)

# -----------------------
# Admin routes (kept)
# -----------------------
@app.route('/admin/dashboard')
@role_required('admin')
def admin_dashboard():
    conn = get_db()
    total_users = conn.execute('SELECT COUNT(*) as count FROM users').fetchone()
    total_restaurants = conn.execute('SELECT COUNT(*) as count FROM restaurants').fetchone()
    total_orders = conn.execute('SELECT COUNT(*) as count FROM orders').fetchone()
    total_revenue = conn.execute('SELECT SUM(total) as sum FROM orders').fetchone()
    restaurants = conn.execute('''
        SELECT r.*, u.name as owner_name 
        FROM restaurants r 
        JOIN users u ON r.owner_id = u.id
    ''').fetchall()
    recent_orders = conn.execute('''
        SELECT o.*, u.name as customer_name, r.name as restaurant_name
        FROM orders o
        JOIN users u ON o.user_id = u.id
        JOIN restaurants r ON o.restaurant_id = r.id
        ORDER BY o.created_at DESC
        LIMIT 10
    ''').fetchall()
    conn.close()
    stats = {
        'users': total_users['count'],
        'restaurants': total_restaurants['count'],
        'orders': total_orders['count'],
        'revenue': total_revenue['sum'] or 0
    }
    return render_template('admin_dashboard.html', stats=stats, restaurants=restaurants, orders=recent_orders)

@app.route('/admin/restaurant/toggle/<int:id>', methods=['POST'])
@role_required('admin')
def toggle_restaurant(id):
    conn = get_db()
    restaurant = conn.execute('SELECT status FROM restaurants WHERE id = ?', (id,)).fetchone()
    if restaurant:
        new_status = 'disabled' if restaurant['status'] == 'active' else 'active'
        conn.execute('UPDATE restaurants SET status = ? WHERE id = ?', (new_status, id))
        conn.commit()
        flash(f'Restaurant {new_status}', 'success')
    conn.close()
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/users')
@role_required('admin')
def admin_users():
    conn = get_db()
    users = conn.execute('SELECT * FROM users ORDER BY id DESC').fetchall()
    conn.close()
    return render_template('admin_users.html', users=users)

@app.route('/admin/reviews')
@role_required('admin')
def admin_reviews():
    conn = get_db()
    reviews = conn.execute('''
        SELECT r.*, u.name as user_name, res.name as restaurant_name
        FROM reviews r
        JOIN users u ON r.user_id = u.id
        JOIN restaurants res ON r.restaurant_id = res.id
        ORDER BY r.created_at DESC
    ''').fetchall()
    conn.close()
    return render_template('admin_reviews.html', reviews=reviews)

@app.route('/admin/review/delete/<int:id>', methods=['POST'])
@role_required('admin')
def delete_review(id):
    conn = get_db()
    review = conn.execute('SELECT restaurant_id FROM reviews WHERE id = ?', (id,)).fetchone()
    if review:
        restaurant_id = review['restaurant_id']
        conn.execute('DELETE FROM reviews WHERE id = ?', (id,))
        conn.commit()
        avg_rating = conn.execute('SELECT AVG(rating) as avg_rating FROM reviews WHERE restaurant_id = ?', (restaurant_id,)).fetchone()
        if avg_rating['avg_rating']:
            conn.execute('UPDATE restaurants SET rating = ? WHERE id = ?', (round(avg_rating['avg_rating'], 1), restaurant_id))
        else:
            conn.execute('UPDATE restaurants SET rating = 0 WHERE id = ?', (restaurant_id,))
        conn.commit()
        flash('Review deleted', 'success')
    conn.close()
    return redirect(url_for('admin_reviews'))

# -----------------------
# Session-based Cart endpoints (client interacts via JS)
# -----------------------
@app.route('/add_to_cart', methods=['POST'])
def add_to_cart():
    _init_cart()
    data = request.get_json() or {}
    item_id = data.get('id')
    name = data.get('name')
    price = float(data.get('price') or 0)
    image = data.get('image')
    restaurant_id = int(data.get('restaurant_id'))
    quantity = int(data.get('quantity', 1))

    cart = session.get('cart', [])
    # If items from different restaurant, clear existing (UX choice)
    if cart and any(ci.get('restaurant_id') != restaurant_id for ci in cart):
        cart = []

    found = False
    for ci in cart:
        if str(ci['id']) == str(item_id):
            ci['quantity'] += quantity
            found = True
            break
    if not found:
        cart.append({'id': item_id, 'name': name, 'price': price, 'image': image, 'restaurant_id': restaurant_id, 'quantity': quantity})

    session['cart'] = cart
    session.modified = True
    return jsonify({'success': True, 'cart': cart})

@app.route('/cart_data')
def cart_data():
    _init_cart()
    cart = session.get('cart', [])
    total = sum(float(item['price']) * int(item['quantity']) for item in cart)
    return jsonify({'cart': cart, 'total': total})

@app.route('/update_cart', methods=['POST'])
def update_cart():
    _init_cart()
    data = request.get_json() or {}
    item_id = data.get('id')
    quantity = int(data.get('quantity', 0))
    cart = session.get('cart', [])
    new_cart = []
    for ci in cart:
        if str(ci['id']) == str(item_id):
            if quantity > 0:
                ci['quantity'] = quantity
                new_cart.append(ci)
            else:
                # remove item
                pass
        else:
            new_cart.append(ci)
    session['cart'] = new_cart
    session.modified = True
    total = sum(float(item['price']) * int(item['quantity']) for item in new_cart)
    return jsonify({'success': True, 'cart': new_cart, 'total': total})

@app.route('/clear_cart', methods=['POST'])
def clear_cart():
    session.pop('cart', None)
    session.modified = True
    return jsonify({'success': True})

# -----------------------
# Payment routes
# -----------------------
@app.route('/payment/<int:order_id>')
@login_required
def payment_page(order_id):
    conn = get_db()
    order = conn.execute('SELECT * FROM orders WHERE id = ? AND user_id = ?', (order_id, session['user_id'])).fetchone()
    conn.close()
    if not order:
        flash('Order not found', 'error')
        return redirect(url_for('orders'))
    return render_template('payment.html', order=order)

@app.route('/process_payment/<int:order_id>', methods=['POST'])
@login_required
def process_payment(order_id):
    upi_id = request.form.get('upi_id', '').strip()
    payer_name = request.form.get('payer_name', '').strip()
    txn_ref = request.form.get('txn_ref', '').strip() or f"TXN{datetime.utcnow().strftime('%Y%m%d%H%M%S')}"
    if not upi_id or '@' not in upi_id:
        flash('Please enter a valid UPI ID (e.g. name@bank)', 'error')
        return redirect(url_for('payment_page', order_id=order_id))

    conn = get_db()
    try:
        conn.execute('UPDATE orders SET status = ?, payment_method = ?, payment_ref = ? WHERE id = ? AND user_id = ?',
                     ('Paid', 'UPI', txn_ref, order_id, session['user_id']))
        conn.commit()
    except Exception as e:
        conn.rollback()
        flash('Payment processing failed: ' + str(e), 'error')
        return redirect(url_for('payment_page', order_id=order_id))
    finally:
        conn.close()

    session.pop('cart', None)
    session.modified = True
    return redirect(url_for('payment_success', order_id=order_id))

@app.route('/payment-success/<int:order_id>')
@login_required
def payment_success(order_id):
    conn = get_db()
    order = conn.execute('SELECT * FROM orders WHERE id = ? AND user_id = ?', (order_id, session['user_id'])).fetchone()
    order_items = conn.execute('SELECT oi.*, mi.name FROM order_items oi JOIN menu_items mi ON oi.menu_item_id = mi.id WHERE oi.order_id = ?', (order_id,)).fetchall()
    conn.close()
    return render_template('success.html', order=order, items=order_items)

# -----------------------
# Chat / Assistant (reads from DB dynamically)  <-- upgraded for local-AI
# -----------------------
@app.route('/chat')
def chat():
    # simple page render; ensure you have templates/chat.html
    return render_template('chat.html')

@app.route('/chat_query', methods=['POST'])
def chat_query():
    """
    Upgraded local-AI chat endpoint:
    - detects intent
    - queries DB using fuzzy / semantic matching helpers above
    - updates simple session['chat_context'] for follow-ups
    - returns JSON with 'reply' text
    """
    user_msg = request.json.get('message', '').strip()
    if not user_msg:
        return jsonify({'reply': "Hey — please type a question about restaurants or dishes."})

    # initialize chat context in session
    if 'chat_context' not in session:
        session['chat_context'] = {}   # will hold last_restaurant_id, last_dish_id, last_query_text
    context = session['chat_context']

    conn = get_db()


    # quick intent detection
    intent = intent_from_text(user_msg)

    # handle intents
    try:
        if intent == 'greeting':
            reply = "Hi 👋! I can help you find restaurants, dishes or menus. Try: 'Show restaurants', 'Where can I get pizza?', or 'Menu of Italiano'."

        elif intent == 'show_restaurants':
            rows = conn.execute('SELECT id, name, cuisine, rating FROM restaurants WHERE status = "active" ORDER BY rating DESC LIMIT 20').fetchall()
            if not rows:
                reply = "I couldn't find any active restaurants right now."
            else:
                lines = [f"🍴 {r['name']} — {r['cuisine']} (⭐ {r['rating']})" for r in rows]
                reply = "Here are our restaurants (top first):\n" + "\n".join(lines)
            # no context change

        elif intent == 'find_dish':
            # search menus intelligently
            matches = best_menu_matches(conn, user_msg, limit=8)
            if matches:
                # store last dish context (take top match)
                top = matches[0]
                context['last_dish_id'] = top['menu_id']
                context['last_dish_name'] = top['name']
                context['last_query_text'] = user_msg
                session['chat_context'] = context

                lines = [f"🍽️ {m['name']} at {m['restaurant']} — ₹{float(m['price']):.2f}" for m in matches]
                reply = "I found these:\n" + "\n".join(lines)
            else:
                reply = "I couldn't find a matching dish. Try a different name (e.g. 'butter chicken' or 'veg pizza')."

        elif intent == 'restaurant_menu':
            # Try extract restaurant name candidate
            # Remove words like "menu of" and query DB for restaurant
            candidate = user_msg.replace('menu of', '').replace('menu for', '').replace('menu', '').strip()
            candidate = candidate or user_msg
            # find restaurants
            restos = best_restaurant_matches(conn, candidate, limit=5)
            if restos:
                # pick top
                top = restos[0]
                rid = top['id']
                context['last_restaurant_id'] = rid
                context['last_restaurant_name'] = top['name']
                context['last_query_text'] = user_msg
                session['chat_context'] = context

                rows = conn.execute('SELECT name, price FROM menu_items WHERE restaurant_id = ? LIMIT 15', (rid,)).fetchall()
                if rows:
                    lines = [f"{r['name']} — ₹{float(r['price']):.2f}" for r in rows]
                    reply = f"Menu for {top['name']}:\n" + "\n".join(lines)
                else:
                    reply = f"{top['name']} has no menu items listed."
            else:
                reply = "I couldn't find that restaurant. Try part of the name (e.g. 'Italiano', 'Food Express')."

        elif intent == 'ask_rating':
            # If user asked "best" or "top", show top restaurants
            if any(k in user_msg.lower() for k in ('best', 'top', 'highest', 'recommend')):
                topn = conn.execute('SELECT name, cuisine, rating FROM restaurants WHERE status = "active" ORDER BY rating DESC LIMIT 5').fetchall()
                if topn:
                    reply = "Top rated restaurants:\n" + "\n".join([f"{r['name']} — {r['cuisine']} (⭐{r['rating']})" for r in topn])
                else:
                    reply = "No restaurants found."
            else:
                # If context has last_restaurant or last_dish, answer rating for it
                if context.get('last_restaurant_id'):
                    r = conn.execute('SELECT name, rating FROM restaurants WHERE id = ?', (context['last_restaurant_id'],)).fetchone()
                    if r:
                        reply = f"{r['name']} has an average rating of ⭐ {r['rating']}."
                    else:
                        reply = "I couldn't find that restaurant's rating."
                elif context.get('last_dish_name'):
                    # find rating of restaurants serving that dish (if any)
                    dish = context['last_dish_name']
                    rows = conn.execute('''
                        SELECT r.name, r.rating
                        FROM menu_items m
                        JOIN restaurants r ON m.restaurant_id = r.id
                        WHERE m.name LIKE ? AND r.status = "active"
                        ORDER BY r.rating DESC LIMIT 5
                    ''', (f'%{dish}%',)).fetchall()
                    if rows:
                        reply = "Ratings for restaurants serving " + dish + ":\n" + "\n".join([f"{rr['name']} — ⭐ {rr['rating']}" for rr in rows])
                    else:
                        reply = f"I couldn't find restaurants serving {dish} to show ratings."
                else:
                    reply = "Do you want top-rated restaurants or the rating of a specific restaurant / dish?"

        else:
            # UNKNOWN or fallback: try best-effort search
            # 1) look for an exact restaurant name
            restos = best_restaurant_matches(conn, user_msg, limit=4)
            if restos:
                top = restos[0]
                context['last_restaurant_id'] = top['id']
                context['last_restaurant_name'] = top['name']
                session['chat_context'] = context
                # show short summary + sample menu
                rows = conn.execute('SELECT name, price FROM menu_items WHERE restaurant_id = ? LIMIT 6', (top['id'],)).fetchall()
                menu_lines = [f"{r['name']} — ₹{float(r['price']):.2f}" for r in rows]
                reply = f"{top['name']} ({top['cuisine']}) — ⭐ {top['rating']}\nSample menu:\n" + ("\n".join(menu_lines) if menu_lines else "No menu listed.")
            else:
                # try dish fuzzy match
                matches = best_menu_matches(conn, user_msg, limit=6)
                if matches:
                    top = matches[0]
                    context['last_dish_id'] = top['menu_id']
                    context['last_dish_name'] = top['name']
                    session['chat_context'] = context
                    lines = [f"🍽️ {m['name']} at {m['restaurant']} — ₹{float(m['price']):.2f}" for m in matches]
                    reply = "I found these dishes:\n" + "\n".join(lines)
                else:
                    reply = ("I can help find restaurants, menus and dishes. Examples:\n"
                             "• 'Show restaurants'\n"
                             "• 'Where can I get pizza?'\n"
                             "• 'Menu of <restaurant name>'\n"
                             "If you mention a restaurant or dish name, I'll search for it.")
    finally:
        conn.close()

    return jsonify({'reply': reply})

# -----------------------
# Run
# -----------------------
if __name__ == '__main__':
    app.run(debug=True, port=5000)
