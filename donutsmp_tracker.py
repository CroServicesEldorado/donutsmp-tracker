import requests
import json
import time
import os
from bs4 import BeautifulSoup
from datetime import datetime

# --- CONFIGURATION ---
URL = "https://www.eldorado.gg/donutsmp-money/g/278"
HISTORY_FILE = "price_history.txt"
CHECK_INTERVAL = 600  # 10 minutes in seconds
# Use environment variable if available, otherwise fallback to the placeholder
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "YOUR_DISCORD_WEBHOOK_URL_HERE")
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
MOVE_ALERT_THRESHOLD = 5.0 # Notify if price moves >5% between checks

def get_eldorado_prices():
    """Scrapes the 3 lowest prices from Eldorado.gg using __NEXT_DATA__."""
    headers = {"User-Agent": USER_AGENT}
    try:
        response = requests.get(URL, headers=headers, timeout=15)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        script_tag = soup.find('script', id='__NEXT_DATA__')
        
        if not script_tag:
            print(f"[{datetime.now()}] Error: Could not find __NEXT_DATA__ script tag.")
            return []

        data = json.loads(script_tag.string)
        
        # Navigate to offers.
        try:
            offers = data['props']['pageProps']['offers']['results']
        except KeyError:
            try:
                offers = data['props']['pageProps']['initialState']['offers']['results']
            except KeyError:
                print(f"[{datetime.now()}] Error: Could not find offers in JSON structure.")
                return []

        # Extract prices
        prices = []
        for offer in offers:
            unit_price = offer.get('pricePerUnit', {}).get('amount')
            if unit_price is None:
                unit_price = offer.get('unitPrice')
            
            if unit_price is None:
                total_amount = offer.get('price', {}).get('amount')
                quantity = offer.get('quantity') or offer.get('minQuantity') or 1
                unit_price = total_amount / quantity if total_amount else None
            
            if unit_price:
                prices.append(float(unit_price))
            
            if len(prices) >= 3:
                break
                
        return sorted(prices)
    except Exception as e:
        print(f"[{datetime.now()}] Scrape Error: {e}")
        return []

def update_history(prices):
    """Saves the average of the 3 lowest prices to a local file."""
    if not prices:
        return None
    
    avg_current = sum(prices) / len(prices)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    with open(HISTORY_FILE, "a") as f:
        f.write(f"{timestamp},{avg_current}\n")
    
    return avg_current

def get_history_stats():
    """Calculates the historical average price."""
    if not os.path.exists(HISTORY_FILE):
        return None
    
    prices = []
    try:
        if os.path.getsize(HISTORY_FILE) == 0:
            return None
        with open(HISTORY_FILE, "r") as f:
            for line in f:
                parts = line.strip().split(',')
                if len(parts) == 2:
                    prices.append(float(parts[1]))
    except Exception as e:
        print(f"Error reading history: {e}")
        
    if not prices:
        return None
        
    return sum(prices) / len(prices)

def send_discord_alert(current_price, avg_history, percent_diff, signal_type, move_since_last=None):
    """Sends a formatted embed to Discord for Buy/Sell signals."""
    if DISCORD_WEBHOOK_URL == "YOUR_DISCORD_WEBHOOK_URL_HERE":
        return

    color = 0x00FF00 if signal_type == "BUY" else 0xFF0000
    title = "🟢 Buy Signal!" if signal_type == "BUY" else "🔴 Sell Signal!"
    
    description = f"Market price has moved by **{percent_diff:+.2f}%** relative to the historical average."
    if move_since_last is not None:
        description += f"\nChange since last check: **{move_since_last:+.2f}%**"

    payload = {
        "embeds": [{
            "title": title,
            "description": description,
            "color": color,
            "fields": [
                {"name": "Current Lowest Price", "value": f"${current_price:.4f}", "inline": True},
                {"name": "Historical Average", "value": f"${avg_history:.4f}", "inline": True},
                {"name": "Difference from Avg", "value": f"{percent_diff:+.2f}%", "inline": False}
            ],
            "footer": {"text": "DonutSMP Price Tracker • Eldorado.gg"},
            "timestamp": datetime.utcnow().isoformat()
        }]
    }
    
    try:
        requests.post(DISCORD_WEBHOOK_URL, json=payload, timeout=10)
    except Exception as e:
        print(f"Error sending Discord alert: {e}")

def send_movement_update(current_price, move_percent):
    """Sends a simple movement update to Discord."""
    if DISCORD_WEBHOOK_URL == "YOUR_DISCORD_WEBHOOK_URL_HERE":
        return

    direction = "Up 📈" if move_percent > 0 else "Down 📉"
    color = 0x3498DB # Blue for info
    
    payload = {
        "embeds": [{
            "title": f"Market Movement: {direction}",
            "description": f"The price has moved by **{move_percent:+.2f}%** since the last check.",
            "color": color,
            "fields": [
                {"name": "Current Price", "value": f"${current_price:.4f}", "inline": True}
            ],
            "footer": {"text": "DonutSMP Price Tracker • Eldorado.gg"},
            "timestamp": datetime.utcnow().isoformat()
        }]
    }
    
    try:
        requests.post(DISCORD_WEBHOOK_URL, json=payload, timeout=10)
    except Exception as e:
        print(f"Error sending Movement alert: {e}")

def main():
    print("Starting DonutSMP Price Tracker...")
    print(f"Checking every {CHECK_INTERVAL/60} minutes.")
    
    last_price = None
    
    while True:
        prices = get_eldorado_prices()
        
        if prices:
            current_lowest = prices[0]
            avg_history = get_history_stats()
            
            # Save to history
            update_history(prices)
            
            # Calculate movement since last check
            move_since_last = None
            if last_price is not None:
                move_since_last = ((current_lowest - last_price) / last_price) * 100
            
            status = f"Current: ${current_lowest:.4f}"
            if move_since_last is not None:
                status += f" ({move_since_last:+.2f}%)"
            
            status += f" | Lowest 3: {prices}"
            
            if avg_history:
                percent_diff = ((current_lowest - avg_history) / avg_history) * 100
                status += f" | Hist Avg: ${avg_history:.4f} | Diff: {percent_diff:+.2f}%"
                
                # Signal logic
                if percent_diff <= -10:
                    print(f"[{datetime.now()}] !!! BUY SIGNAL !!!")
                    send_discord_alert(current_lowest, avg_history, percent_diff, "BUY", move_since_last)
                elif percent_diff >= 10:
                    print(f"[{datetime.now()}] !!! SELL SIGNAL !!!")
                    send_discord_alert(current_lowest, avg_history, percent_diff, "SELL", move_since_last)
                elif move_since_last and abs(move_since_last) >= MOVE_ALERT_THRESHOLD:
                    print(f"[{datetime.now()}] Market Movement detected: {move_since_last:+.2f}%")
                    send_movement_update(current_lowest, move_since_last)
            else:
                status += " | Collecting history..."
            
            print(f"[{datetime.now()}] {status}")
            last_price = current_lowest
        else:
            print(f"[{datetime.now()}] Failed to fetch prices this check.")
            
        time.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    main()
