from flask import Flask, jsonify, request, render_template
import time
import threading
from datetime import datetime
import pytz
import os

app = Flask(__name__)
lock = threading.Lock()

# Game state
game_state = {
    "players": {"X": None, "O": None},
    "board": [""] * 9,
    "current_turn": "X",
    "winner": None,
    "last_activity": {"X": time.time(), "O": time.time()}
}

# Handle player joining
@app.route("/join", methods=["POST"])
def join():
    data = request.get_json()
    name = data.get("name")
    if not name:
        return jsonify({"success": False, "message": "Name is required"}), 400

    with lock:
        if name in game_state["players"].values():
            return jsonify({"success": False, "message": "Name already taken"}), 400

        if game_state["players"]["X"] is None:
            game_state["players"]["X"] = name
            game_state["last_activity"]["X"] = time.time()
            return jsonify({"success": True, "symbol": "X"})
        elif game_state["players"]["O"] is None:
            game_state["players"]["O"] = name
            game_state["last_activity"]["O"] = time.time()
            return jsonify({"success": True, "symbol": "O"})

    return jsonify({"success": False, "message": "Game is full"}), 400

# Handle player leaving
@app.route("/leave", methods=["POST"])
def leave():
    try:
        data = request.get_json()
        if not data:
            app.logger.error("Leave request missing data")
            return jsonify({"success": False, "message": "Missing data"}), 400

        symbol = data.get("symbol")
        if not symbol:
            app.logger.error("Leave request missing 'symbol' field.")
            return jsonify({"success": False, "message": "Missing symbol"}), 400
        
        if symbol not in game_state["players"]:
            app.logger.error(f"Leave failed: Invalid symbol '{symbol}'.")
            return jsonify({"success": False, "message": "Invalid player symbol"}), 400

        with lock:
            player_name = game_state["players"][symbol]
            if player_name is None:
                app.logger.error(f"Leave failed: Player {symbol} already left.")
                return jsonify({"success": False, "message": "Player already left"}), 400
            app.logger.info(f"Player {symbol} ({player_name}) left the game.")
            game_state["players"][symbol] = None
            game_state["last_activity"][symbol] = time.time()
            _reset_board()
        return jsonify({"success": True})
    
    except Exception as e:
        app.logger.error(f"Error in leave endpoint: {str(e)}")
        return jsonify({"success": False, "message": "Server error"}), 500

# Heartbeat endpoint
@app.route("/heartbeat", methods=["POST"])
def heartbeat():
    data = request.get_json()
    symbol = data.get("symbol")
    if symbol in game_state["last_activity"]:
        with lock:
            game_state["last_activity"][symbol] = time.time()
        return jsonify({"success": True})
    return jsonify({"success": False, "message": "Invalid symbol"}), 400

# Handle moves
@app.route("/make_move", methods=["POST"])
def make_move():
    data = request.get_json()
    symbol = data.get("symbol")
    index = data.get("index")

    if symbol not in ("X", "O") or not isinstance(index, int) or not (0 <= index <= 8):
        return jsonify({"success": False, "message": "Invalid input"}), 400

    with lock:
        if None in game_state["players"].values():
            return jsonify({"success": False, "message": "Waiting for both players"}), 400
        if game_state["winner"]:
            return jsonify({"success": False, "message": "Game already over"}), 400
        if game_state["current_turn"] != symbol:
            return jsonify({"success": False, "message": "Not your turn"}), 400
        if game_state["board"][index] != "":
            return jsonify({"success": False, "message": "Cell already taken"}), 400

        game_state["board"][index] = symbol
        game_state["last_activity"][symbol] = time.time()

        winner = check_winner()
        if winner:
            game_state["winner"] = winner
        elif "" not in game_state["board"]:
            game_state["winner"] = "draw"
        else:
            game_state["current_turn"] = "X" if symbol == "O" else "O"

    return jsonify({"success": True})

# Get game state
@app.route("/get_state", methods=["GET"])
def get_state():
    return jsonify(game_state)

# Internal board reset (no HTTP response)
def _reset_board():
    game_state["board"] = [""] * 9
    game_state["winner"] = None
    game_state["current_turn"] = "X"
    game_state["last_activity"] = {"X": time.time(), "O": time.time()}

# Reset game route
@app.route("/reset", methods=["POST"])
def reset_game():
    with lock:
        _reset_board()
    return jsonify({"success": True})

# Check for winner
def check_winner():
    win_conditions = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]
    for condition in win_conditions:
        a, b, c = condition
        if game_state["board"][a] == game_state["board"][b] == game_state["board"][c] != "":
            return game_state["board"][a]
    return None



# Inactivity check
def check_inactive_players():
    current_time = time.time()
    needs_reset = False
    with lock:
        for symbol in ["X", "O"]:
            player_name = game_state["players"][symbol]
            last_active = game_state["last_activity"][symbol]
            if player_name and current_time - last_active > 30:
                app.logger.info(f"Player {symbol} ({player_name}) disconnected due to inactivity.")
                game_state["players"][symbol] = None
                needs_reset = True
        if needs_reset:
            _reset_board()

# Background thread for inactivity checks
def periodic_check():
    while True:
        time.sleep(10)
        check_inactive_players()

threading.Thread(target=periodic_check, daemon=True).start()

# Main page
@app.route("/")
def index():
    return render_template("index.html")

messages = []

@app.route('/send_message', methods=['POST'])
def send_message():
    data = request.json
    sender = data.get('sender')
    message = data.get('message')

    if sender and message:
        current_time = datetime.now(pytz.timezone('Asia/Kolkata')).strftime("%I:%M %p")
        if len(messages) >= 200:
            messages.pop(0)
        messages.append({'sender': sender, 'message': message, 'time': current_time})
        return jsonify({'status': 'Message received'})
    
    return jsonify({'status': 'error', 'message': 'Invalid data'}), 400

@app.route('/get_messages', methods=['GET'])
def get_messages():
    return jsonify(messages)


if __name__ == '__main__':
    debug_mode = os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'
    app.run(host='127.0.0.1', port=5000, debug=debug_mode)
