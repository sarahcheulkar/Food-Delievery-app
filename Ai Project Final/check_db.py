import sqlite3

conn = sqlite3.connect('food_app.db')
cursor = conn.cursor()

# Show all tables
print("Tables:")
cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
for table in cursor.fetchall():
    print(table)

print("\nRestaurants Table Info:")
cursor.execute("PRAGMA table_info(restaurants);")
for col in cursor.fetchall():
    print(col)

print("\nMenu Items Table Info:")
cursor.execute("PRAGMA table_info(menu_items);")
for col in cursor.fetchall():
    print(col)

conn.close()
