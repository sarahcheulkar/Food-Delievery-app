import sqlite3
from werkzeug.security import generate_password_hash
from datetime import datetime, timedelta
import random

DATABASE = 'food_app.db'

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()
    
    # Create tables
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin', 'owner', 'customer'))
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS restaurants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            cuisine TEXT NOT NULL,
            rating REAL DEFAULT 0,
            image TEXT,
            owner_id INTEGER,
            status TEXT DEFAULT 'active' CHECK(status IN ('active', 'disabled')),
            FOREIGN KEY (owner_id) REFERENCES users(id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS menu_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            restaurant_id INTEGER,
            image TEXT,
            description TEXT,
            FOREIGN KEY (restaurant_id) REFERENCES restaurants(id) ON DELETE CASCADE
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            restaurant_id INTEGER,
            status TEXT DEFAULT 'Pending' CHECK(status IN ('Pending', 'Preparing', 'Out for Delivery', 'Delivered', 'Cancelled')),
            total REAL NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (restaurant_id) REFERENCES restaurants(id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER,
            menu_item_id INTEGER,
            quantity INTEGER NOT NULL,
            price REAL NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
            FOREIGN KEY (menu_item_id) REFERENCES menu_items(id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            restaurant_id INTEGER,
            rating INTEGER CHECK(rating >= 1 AND rating <= 5),
            comment TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (restaurant_id) REFERENCES restaurants(id) ON DELETE CASCADE
        )
    ''')
    
    conn.commit()
    
    # Check if data already exists
    cursor.execute('SELECT COUNT(*) FROM users')
    if cursor.fetchone()[0] == 0:
        populate_sample_data(conn)
    
    conn.close()

def populate_sample_data(conn):
    cursor = conn.cursor()
    
    # Admin user
    cursor.execute('''
        INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)
    ''', ('Admin User', 'admin@foodapp.com', generate_password_hash('admin123'), 'admin'))
    
    # Restaurant owners
    cursor.execute('''
        INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)
    ''', ('John Doe', 'john@restaurant.com', generate_password_hash('owner123'), 'owner'))
    owner1_id = cursor.lastrowid
    
    cursor.execute('''
        INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)
    ''', ('Jane Smith', 'jane@restaurant.com', generate_password_hash('owner123'), 'owner'))
    owner2_id = cursor.lastrowid
    
    # Sample customers
    customers = [
        ('Alice Johnson', 'alice@email.com'),
        ('Bob Williams', 'bob@email.com'),
        ('Charlie Brown', 'charlie@email.com'),
        ('Diana Prince', 'diana@email.com'),
        ('Eve Taylor', 'eve@email.com')
    ]
    
    customer_ids = []
    for name, email in customers:
        cursor.execute('''
            INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)
        ''', (name, email, generate_password_hash('customer123'), 'customer'))
        customer_ids.append(cursor.lastrowid)
    
    # Restaurants
    cursor.execute('''
        INSERT INTO restaurants (name, cuisine, rating, image, owner_id, status) 
        VALUES (?, ?, ?, ?, ?, ?)
    ''', ('Spice Junction', 'Indian', 4.5, 'https://images.unsplash.com/photo-1585937421612-70a008356fbe?w=400', owner1_id, 'active'))
    restaurant1_id = cursor.lastrowid
    
    cursor.execute('''
        INSERT INTO restaurants (name, cuisine, rating, image, owner_id, status) 
        VALUES (?, ?, ?, ?, ?, ?)
    ''', ('Pizza Paradise', 'Italian', 4.2, 'https://images.unsplash.com/photo-1513104890138-7c749659a591?w=400', owner2_id, 'active'))
    restaurant2_id = cursor.lastrowid
    
    # Menu items for Restaurant 1 (Indian)
    indian_items = [
        ('Butter Chicken', 12.99, 'https://images.unsplash.com/photo-1603894584373-5ac82b2ae398?w=300', 'Creamy tomato-based curry'),
        ('Paneer Tikka', 10.99, 'https://images.unsplash.com/photo-1567188040759-fb8a883dc6d8?w=300', 'Grilled cottage cheese'),
        ('Biryani', 13.99, 'https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?w=300', 'Aromatic rice dish'),
        ('Naan Bread', 2.99, 'https://images.unsplash.com/photo-1628840042765-356cda07504e?w=300', 'Freshly baked bread'),
        ('Dal Makhani', 9.99, 'https://images.unsplash.com/photo-1546833999-b9f581a1996d?w=300', 'Creamy black lentils'),
        ('Samosa', 4.99, 'https://images.unsplash.com/photo-1601050690597-df0568f70950?w=300', 'Crispy fried pastry')
    ]
    
    for name, price, img, desc in indian_items:
        cursor.execute('''
            INSERT INTO menu_items (name, price, restaurant_id, image, description) 
            VALUES (?, ?, ?, ?, ?)
        ''', (name, price, restaurant1_id, img, desc))
    
    # Menu items for Restaurant 2 (Italian)
    italian_items = [
        ('Margherita Pizza', 11.99, 'https://images.unsplash.com/photo-1574071318508-1cdbab80d002?w=300', 'Classic tomato and mozzarella'),
        ('Pepperoni Pizza', 13.99, 'https://images.unsplash.com/photo-1628840042765-356cda07504e?w=300', 'Spicy pepperoni slices'),
        ('Pasta Carbonara', 12.99, 'https://images.unsplash.com/photo-1612874742237-6526221588e3?w=300', 'Creamy bacon pasta'),
        ('Caesar Salad', 7.99, 'https://images.unsplash.com/photo-1546793665-c74683f339c1?w=300', 'Fresh romaine lettuce'),
        ('Tiramisu', 6.99, 'https://images.unsplash.com/photo-1571877227200-a0d98ea607e9?w=300', 'Classic Italian dessert'),
        ('Garlic Bread', 4.99, 'https://images.unsplash.com/photo-1573140401552-388e8f0b30d2?w=300', 'Crispy garlic toast')
    ]
    
    for name, price, img, desc in italian_items:
        cursor.execute('''
            INSERT INTO menu_items (name, price, restaurant_id, image, description) 
            VALUES (?, ?, ?, ?, ?)
        ''', (name, price, restaurant2_id, img, desc))
    
    # Sample orders
    statuses = ['Pending', 'Preparing', 'Out for Delivery', 'Delivered']
    for i in range(10):
        user_id = random.choice(customer_ids)
        restaurant_id = random.choice([restaurant1_id, restaurant2_id])
        status = random.choice(statuses)
        total = round(random.uniform(15, 50), 2)
        created_date = datetime.now() - timedelta(days=random.randint(0, 30))
        
        cursor.execute('''
            INSERT INTO orders (user_id, restaurant_id, status, total, created_at) 
            VALUES (?, ?, ?, ?, ?)
        ''', (user_id, restaurant_id, status, total, created_date))
        order_id = cursor.lastrowid
        
        # Add order items
        cursor.execute('SELECT id, price FROM menu_items WHERE restaurant_id = ?', (restaurant_id,))
        items = cursor.fetchall()
        num_items = random.randint(1, 3)
        for _ in range(num_items):
            item = random.choice(items)
            quantity = random.randint(1, 3)
            cursor.execute('''
                INSERT INTO order_items (order_id, menu_item_id, quantity, price) 
                VALUES (?, ?, ?, ?)
            ''', (order_id, item['id'], quantity, item['price']))
    
    # Sample reviews
    comments = [
        'Amazing food! Will order again.',
        'Fast delivery and hot food.',
        'Good taste but portions could be bigger.',
        'Excellent service and quality.',
        'Loved it! Best food ever.',
        'Not bad, decent experience.',
        'Really enjoyed the meal.'
    ]
    
    for _ in range(15):
        user_id = random.choice(customer_ids)
        restaurant_id = random.choice([restaurant1_id, restaurant2_id])
        rating = random.randint(3, 5)
        comment = random.choice(comments)
        created_date = datetime.now() - timedelta(days=random.randint(0, 30))
        
        cursor.execute('''
            INSERT INTO reviews (user_id, restaurant_id, rating, comment, created_at) 
            VALUES (?, ?, ?, ?, ?)
        ''', (user_id, restaurant_id, rating, comment, created_date))
    
    # Update restaurant ratings
    for restaurant_id in [restaurant1_id, restaurant2_id]:
        cursor.execute('''
            SELECT AVG(rating) as avg_rating FROM reviews WHERE restaurant_id = ?
        ''', (restaurant_id,))
        avg_rating = cursor.fetchone()['avg_rating']
        if avg_rating:
            cursor.execute('''
                UPDATE restaurants SET rating = ? WHERE id = ?
            ''', (round(avg_rating, 1), restaurant_id))
    
    conn.commit()