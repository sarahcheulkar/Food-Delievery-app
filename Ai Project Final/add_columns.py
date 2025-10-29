import sqlite3

db_name = 'food_app.db'   # or 'foodapp.db' — match the one in your app.py
print(f"Connecting to database: {db_name}")

conn = sqlite3.connect(db_name)
cursor = conn.cursor()

# Columns you want to add
columns = ['payment_method TEXT', 'payment_ref TEXT']

for col in columns:
    try:
        cursor.execute(f"ALTER TABLE orders ADD COLUMN {col};")
        print(f"✅ Added column: {col}")
    except Exception as e:
        print(f"⚠️ Could not add column {col}: {e}")

conn.commit()
conn.close()

print("🎉 Columns added successfully (or already exist).")
