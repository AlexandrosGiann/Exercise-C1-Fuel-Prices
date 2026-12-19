from pathlib import Path
import sqlite3

PROJECT_FOLDER = Path(__file__).resolve().parent
if PROJECT_FOLDER.name.lower() in ("test scipts", "test scripts"):
    PROJECT_FOLDER = PROJECT_FOLDER.parent
DATA_FOLDER = PROJECT_FOLDER / "PT_prices"
DATABASE = DATA_FOLDER / "fuel_prices.db"

connection = sqlite3.connect(DATABASE)
cursor = connection.cursor()
counter = 0
for row in cursor.execute("SELECT * FROM fuel_prices"):
    print(row)
    counter += 1
print(counter)
connection.close()
