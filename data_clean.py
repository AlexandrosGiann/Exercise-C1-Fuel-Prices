def clean_dgeg_data(stations, collection_date, source):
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
            "source": source
        })
        station_ids.add(station_id)
    return sorted(cleaned, key=lambda row: row["price_eur_per_litre"])

def clean_apiaberta_data(stations, collection_date, source):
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
            "source": source
        })
