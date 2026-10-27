import requests

ICAO_PREFIX_MAP = {
    "6E": "IGO",   # IndiGo
    "AI": "AIC",   # Air India
    "IX": "AXB",   # Air India Express
    "QP": "AKJ",   # Akasa Air
    "SG": "SEJ",   # SpiceJet
    "UK": "VTI",   # Vistara
}

def scan_indian_airspace():
    url = "https://opensky-network.org/api/states/all"
    
    params = {
        "lamin": 8.0,
        "lomin": 68.0,
        "lamax": 35.0,
        "lomax": 97.0
    }

    print("Querying OpenSky Network for live traffic over India")
    try:
        response = requests.get(url, params=params, timeout=10)
        if response.status_code != 200:
            print(f"Failed with status: {response.status_code}")
            return

        data = response.json()
        states = data.get("states", [])
        print(f"Total live aircraft detected over Indian airspace: {len(states)}\n")

        print(f"{'CALLSIGN':<10} | {'COUNTRY':<12} | {'LATITUDE':<9} | {'LONGITUDE':<9} | {'ALT (FT)':<9} | {'SPEED (KM/H)'}")
        print("-" * 75)

        for s in states[:15]:  
            callsign = (s[1] or "").strip()
            country = s[2] or "Unknown"
            lon = round(s[5], 4) if s[5] is not None else "N/A"
            lat = round(s[6], 4) if s[6] is not None else "N/A"
            
            alt_ft = round(s[7] * 3.28084) if s[7] is not None else "N/A"
            
            speed_kmh = round(s[9] * 3.6) if s[9] is not None else "N/A"

            if callsign:
                print(f"{callsign:<10} | {country:<12} | {str(lat):<9} | {str(lon):<9} | {str(alt_ft):<9} | {str(speed_kmh)}")

    except Exception as e:
        print(f"Error fetching radar data: {e}")

if __name__ == "__main__":
    scan_indian_airspace()