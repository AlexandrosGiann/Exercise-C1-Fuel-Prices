from datetime import datetime, timezone
from math import isfinite
import sqlite3
import json
import csv
from urllib.parse import urlencode
from urllib.request import urlopen
from pathlib import Path
import sys
import os
import tkinter as tk
from tkinter import ttk


# DGEG: official fuel prices website in Portugal
SOURCES = ["https://precoscombustiveis.dgeg.gov.pt/",
           "https://api.apiaberta.pt/"
]
API_URL = [SOURCES[0] + "api/PrecoComb/PesquisarPostos",
           SOURCES[1] + "v1/fuel/stations"
]
params = [{
            "idsTiposComb": 3201,
            "idDistrito": 6,
            "idsMunicipios": 75,
            "qtdPorPagina": 10,
            "pagina": 1,
        },
          {
        "fuel": "gasoline_95",
        "district": "Coimbra",
        "municipality":"Coimbra",
        "limit":10,
        "page":1
}
]

conds = [["pagina", "resultado", "Id", ["resultado", 0, "Quantidade"]],
         ["page", "data", "station_id", ["meta", -1, "total"]]
]

DISTRICT_ID = 6
MUNICIPALITY_ID = 75
FUEL_ID = 3201
REGION = "Coimbra"
FUEL_TYPE = "Gasolina simples 95"

PROJECT_FOLDER = Path(__file__).resolve().parent
if PROJECT_FOLDER.name.lower() in ("test scipts", "test scripts"):
    PROJECT_FOLDER = PROJECT_FOLDER.parent
DATA_FOLDER = PROJECT_FOLDER / "PT_prices"
DATABASE = DATA_FOLDER / "fuel_prices.db"
CSV_FILE = DATA_FOLDER / "fuel_prices.csv"
JSON_FILE = DATA_FOLDER / "fuel_prices.json"

FIELDS = (
    "station_id", "station_name", "brand", "country", "district",
    "municipality", "address", "latitude", "longitude", "fuel_type",
    "price_eur_per_litre", "price_last_updated", "collection_date",
    "collection_method", "source", "collection_day", "is_latest_snapshot"
)

# ==============================
# SEND REQUEST
# ==============================

def request_page(source_index, params):
    # Prefer requests, as in the other project scripts. The standard library
    # also supports the same HTTPS request if requests is not installed.
    try:
        import requests
    except ImportError:
        requests = None
    if requests is None:
        with urlopen(API_URL[source_index] + "?" + urlencode(params), timeout=30) as response:
            return json.load(response)
    response = requests.get(API_URL[source_index], params=params, timeout=30)
    response.raise_for_status()
    return response.json()


# ==============================
# RETRIEVE FUEL PRICES
# ==============================

def get_fuel_prices(source_index):
    stations = []
    seen_pages = set()
    parms = params.copy()[source_index]
    parms[conds[source_index][0]] = 1
    while True:
        data = request_page(source_index, parms)
        if source_index == 0:
            if not data.get("status"):
                raise ValueError(f"DGEG API error: {data.get('mensagem')}") # Kept for debugging
        rows = data.get(conds[source_index][1])
        if not isinstance(rows, list):
            raise ValueError("Unexpected response format.")
        if not rows:
            if stations:
                raise ValueError("Returned an incomplete collection.")
            return stations

        page_ids = tuple(row[conds[source_index][2]] for row in rows)
        if page_ids in seen_pages:
            raise ValueError("Returned a repeated page.")
        seen_pages.add(page_ids)
        stations.extend(rows)
        if conds[source_index][3][1] > -1:
            total = data[conds[source_index][3][0]][conds[source_index][3][1]][conds[source_index][3][2]]
        else:
            total = data[conds[source_index][3][0]][conds[source_index][3][2]]
        total = int(total)
        if len(stations) >= total:
            return stations
        parms[conds[source_index][0]] += 1

# ==============================
# CREATE DATABASE
# ==============================

def create_database(cursor):
    # One row per station, fuel type and collection timestamp.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS fuel_prices (
            station_id INTEGER NOT NULL,
            station_name TEXT NOT NULL,
            brand TEXT NOT NULL,
            country TEXT NOT NULL,
            district TEXT NOT NULL,
            municipality TEXT NOT NULL,
            address TEXT NOT NULL,
            latitude REAL,
            longitude REAL,
            fuel_type TEXT NOT NULL,
            price_eur_per_litre REAL NOT NULL CHECK (price_eur_per_litre > 0),
            price_last_updated TEXT NOT NULL,
            collection_date TEXT NOT NULL,
            collection_method TEXT NOT NULL,
            source TEXT NOT NULL,
            collection_day TEXT NOT NULL,
            is_latest_snapshot INTEGER NOT NULL,
            PRIMARY KEY (station_id, fuel_type, collection_date)
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_collection_date
        ON fuel_prices (collection_date)
    """)




# ==============================
# CLEAN DATA
# ==============================

def clean_dgeg_data(stations, collection_date):
    cleaned = []
    station_ids = set()
    for station in stations:
        try:
            station_id = int(station["Id"])
            name = station["Nome"].strip()
            brand = station["Marca"].strip().upper()
            municipality = station["Municipio"].strip()
            district = station["Distrito"].strip()
            fuel = station["Combustivel"].strip()
            address = station["Morada"].strip()
            updated = station["DataAtualizacao"].strip()
            datetime.fromisoformat(updated)
            price = float(station["Preco"].replace("€", "").strip().replace(",", "."))
            if not all([station_id > 0, name, brand, address, updated]):
                continue
            if municipality.casefold() != REGION.casefold() or district.casefold() != REGION.casefold():
                continue
            if fuel.casefold() != FUEL_TYPE.casefold():
                continue
            if not isfinite(price) or price <= 0 or station_id in station_ids:
                continue
        except (KeyError, ValueError, TypeError, AttributeError):
            continue

        # A missing location does not invalidate the station price.
        try:
            latitude = float(station["Latitude"])
            longitude = float(station["Longitude"])
            if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                raise ValueError("Invalid coordinates.")
        except (KeyError, ValueError, TypeError):
            latitude = longitude = None

        cleaned.append({
            "station_id": station_id,
            "station_name": name,
            "brand": brand,
            "country": "Portugal",
            "district": district,
            "municipality": municipality,
            "address": address,
            "latitude": latitude,
            "longitude": longitude,
            "fuel_type": fuel,
            "price_eur_per_litre": price,
            "price_last_updated": updated,
            "collection_date": collection_date,
            "collection_method": "api",
            "source": SOURCES[0],
            "collection_day": collection_date[:10],
            "is_latest_snapshot": 1
        })
        station_ids.add(station_id)
    return sorted(cleaned, key=lambda row: row["price_eur_per_litre"])

def clean_apiaberta_data(stations, collection_date):
    
    cleaned = []
    for station in stations:
        cleaned.append({
            "station_id": station["station_id"],
            "station_name": station["name"],
            "brand": station["brand"],
            "country": "Portugal",
            "district": station["district"],
            "municipality": station["municipality"],
            "address": station["address"],
            "latitude": station["location"]["lat"],
            "longitude": station["location"]["lng"],
            "fuel_type": station["fuel_name"],
            "price_eur_per_litre": station["price_eur"],
            "price_last_updated": station["updated_at"],
            "collection_date": collection_date,
            "collection_method": "api",
            "source": SOURCES[1],
            "collection_day": collection_date[:10],
            "is_latest_snapshot": 1
        })
    return cleaned

cleaning_functions = [clean_dgeg_data, clean_apiaberta_data]

class FuelPrices:
    def __init__(self):
        self.ind = 0
        self.indVar = None
        self.stations = []
        self.min_price = 0
        self.max_price = 0
        self.prices_difference = 0
        self.prices_average = 0
        self.collection_date = ""
        # ==== export ====
        self.export_sqlite = False
        self.export_json = False
        self.export_csv = False
        # ====
        self.final = []
        # ==== Labels ====
        self.labels = []
        self.checkboxes = []

    def calculate(self):
        self.collection_date = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        self.stations = cleaning_functions[self.ind](get_fuel_prices(self.ind), self.collection_date)
        self.min_price = min(self.stations, key=lambda x: x["price_eur_per_litre"])["price_eur_per_litre"]
        self.max_price = max(self.stations, key=lambda x: x["price_eur_per_litre"])["price_eur_per_litre"]
        # self.min_price = self.stations[0]["price_eur_per_litre"]
        # self.max_price = self.stations[-1]["price_eur_per_litre"]
        self.prices_difference = self.max_price - self.min_price
        self.prices_average = sum([s["price_eur_per_litre"] for s in self.stations]) / len(self.stations)
        if os.path.exists(CSV_FILE):
            with open(CSV_FILE, 'r', encoding="utf-8-sig") as f:
                self.final = [cr for cr in csv.DictReader(f)]
                self.final.extend(self.stations)
                for f in self.final:
                    f["is_latest_snapshot"] = 1 if self.collection_date == f["collection_date"] else 0
        elif os.path.exists(JSON_FILE):
            with open(JSON_FILE, 'r', encoding="utf-8-sig") as f:
                self.final = json.load(f)
                self.final.extend(self.stations)
                for f in self.final:
                    f["is_latest_snapshot"] = 1 if self.collection_date == f["collection_date"] else 0
        elif os.path.exists(DATABASE):
            connection = sqlite3.connect(DATABASE)
            cursor = connection.cursor()
            cursor.execute(f"SELECT * FROM fuel_prices")
            rows = cursor.fetchall()
            self.final = [dict(zip(FIELDS, row)) for row in rows]
            self.final.extend(self.stations)
            for f in self.final:
                f["is_latest_snapshot"] = 1 if self.collection_date == f["collection_date"] else 0
            connection.close()
        else:
            self.final = self.stations.copy()

    def tkCalculate(self):
        for label in self.labels:
            label.destroy()
        self.labels = []
        self.calculate()
        self.labels.append(tk.Label(wn,
                             text=f"Min: {self.min_price}",
                             font=("Consolas", 12),
                             bg="black",
                             fg="light green"
    ))
        self.labels.append(tk.Label(wn,
                             text=f"Max: {self.max_price}",
                             font=("Consolas", 12),
                             bg="black",
                             fg="light green"
    ))
        self.labels.append(tk.Label(wn,
                             text=f"Average: {self.prices_average}",
                             font=("Consolas", 12),
                             bg="black",
                             fg="light green"
    ))
        self.labels.append(tk.Label(wn,
                             text=f"Prices difference: {self.prices_difference}",
                             font=("Consolas", 12),
                             bg="black",
                             fg="light green"
    ))
        self.labels.append(tk.Label(wn,
                             text=f"Savings when buying 50 litres: {self.prices_difference * 50}",
                             font=("Consolas", 12),
                             bg="black",
                             fg="light green"
    ))
        counter = 0
        for label in self.labels:
            label.place(x=10, y=80 + 26 * counter)
            counter += 1
        self.csv_var = tk.BooleanVar(value=self.export_csv)
        self.json_var = tk.BooleanVar(value=self.export_json)
        self.sqlite_var = tk.BooleanVar(value=self.export_sqlite)
        checkboxCSV = tk.Checkbutton(
            wn,
            text="CSV",
            variable=self.csv_var,
            command=self.update_exports
        )
        checkboxCSV.place(x=10, y=250)

        checkboxJSON = tk.Checkbutton(
            wn,
            text="JSON",
            variable=self.json_var,
            command=self.update_exports
        )
        checkboxJSON.place(x=10, y=276)

        checkboxSQLite = tk.Checkbutton(
            wn,
            text="SQLite",
            variable=self.sqlite_var,
            command=self.update_exports
        )
        checkboxSQLite.place(x=10, y=302)
        export_button = tk.Button(wn,
                  text="Export",
                  command=self.exportResults,
                  bg="black",
                  fg="light green"
        )
        export_button.place(x=10, y=400)

    def update_exports(self):
        self.export_csv = self.csv_var.get()
        self.export_json = self.json_var.get()
        self.export_sqlite = self.sqlite_var.get()
    
    def exportCSV(self):
        with open(CSV_FILE, 'w', encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, FIELDS)
            writer.writeheader()
            writer.writerows(self.final)
    
    def exportJSON(self):
        with open(JSON_FILE, 'w') as f:
            json.dump(self.final, f, indent=4)

    def exportSQLite(self):
        connection = sqlite3.connect(DATABASE)
        cursor = connection.cursor()
        create_database(cursor)
        params = [tuple(row[field] for field in FIELDS) for row in self.final]
        cursor.executemany("INSERT INTO fuel_prices VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (station_id, fuel_type, collection_date) DO UPDATE SET is_latest_snapshot = excluded.is_latest_snapshot", params)
        connection.commit()
        connection.close()

    def exportResults(self):
        if self.export_sqlite:
            self.exportSQLite()
        if self.export_json:
            self.exportJSON()
        if self.export_csv:
            self.exportCSV()

    def updateInd(self):
        self.ind = self.indVar.get()

    def setTkRadioButtons(self):
        self.indVar = tk.IntVar()
        source1RB = tk.Radiobutton(wn, text="https://precoscombustiveis.dgeg.gov.pt", command=self.updateInd, variable=self.indVar, value=0)
        source1RB.place(x=200, y=30)
        source1RB = tk.Radiobutton(wn, text="https://api.apiaberta.pt/", command=self.updateInd, variable=self.indVar, value=1)
        source1RB.place(x=200, y=60)

if __name__ == '__main__':
    directory = Path(DATA_FOLDER)
    directory.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 1:
        if len(sys.argv) == 2 and (sys.argv[1] == "-h" or sys.argv[1] == "help" or sys.argv == "?"):
            print("""Arguments:
        -h or help or ?: Shows help on how to use the program.
        -i: selects index of source, default 0
        -e: selects format for exporting the data, currently CSV, JSON and SQLite3
    """)
        fuel_prices = FuelPrices()
        for i in range(len(sys.argv)):
            if sys.argv[i] == "-i":
                fuel_prices.ind = int(sys.argv[i+1])
            if sys.argv[i] == "-e":
                if sys.argv[i+1].lower() == "json":
                    fuel_prices.export_json = True
                if sys.argv[i+1].lower() == "csv":
                    fuel_prices.export_csv = True
                if sys.argv[i+1].lower() == "sqlite" or sys.argv[i+1].lower() == "sqlite3":
                    fuel_prices.export_sqlite = True
        fuel_prices.calculate()
        print("Min: " + str(fuel_prices.min_price))
        print("Max: " + str(fuel_prices.max_price))
        print("Average: " + str(fuel_prices.prices_average))
        print("Difference:" + str(fuel_prices.prices_difference))
        print("Savings when buying 50 litres:"+ str(fuel_prices.prices_difference * 50))
        fuel_prices.exportResults()
        
    else:
        wn = tk.Tk()
        wn.geometry("750x500")
        wn.title("Fuel prices")
        wn.configure(bg="black")
        wn.update()
        fuel_prices = FuelPrices()
        district_label = tk.Label(wn,
                             text="District: Coimbra",
                             font=("Consolas", 12),
                             bg="black",
                             fg="light green"
    )
        district_label.place(x=10, y=10)
        municipality_label = tk.Label(wn,
                             text="Municipality: Coimbra",
                             font=("Consolas", 12),
                             bg="black",
                             fg="light green"
        )
        municipality_label.place(x=200, y=10)
        calculate_button = tk.Button(wn,
                  text="Calculate",
                  command=fuel_prices.tkCalculate,
                  bg="black",
                  fg="light green"
        )
        calculate_button.place(x=10, y=50)
        fuel_prices.setTkRadioButtons()
        wn.mainloop()
        # print(json.dumps(cleaning_functions[ind](get_fuel_prices(ind)), indent=4))
    #for i in range(len(SOURCES)):
        #print(json.dumps(cleaning_functions[i](get_fuel_prices(i)), indent=4))
