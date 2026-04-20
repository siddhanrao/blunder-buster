import os
import chess
import chess.pgn
import chess.engine
import io
import json
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)

STOCKFISH_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "stockfish", "stockfish-ubuntu-x86-64-avx2"
)
ANALYSIS_DEPTH = 18
ANALYSIS_TIME = 0.5  # seconds per move


def classify_move(player_score, best_score, is_white):
    """Classify a move based on centipawn loss."""
    if player_score.is_mate() or best_score.is_mate():
        p = player_score.pov(is_white)
        b = best_score.pov(is_white)
        p_cp = p.score(mate_score=10000) if p else 0
        b_cp = b.score(mate_score=10000) if b else 0
    else:
        p_cp = player_score.pov(is_white).score() or 0
        b_cp = best_score.pov(is_white).score() or 0

    loss = b_cp - p_cp  # how many centipawns worse the played move is

    if loss <= 0:
        return "best", "#22c55e"
    elif loss <= 10:
        return "excellent", "#4ade80"
    elif loss <= 30:
        return "good", "#86efac"
    elif loss <= 80:
        return "inaccuracy", "#facc15"
    elif loss <= 150:
        return "mistake", "#f97316"
    else:
        return "blunder", "#ef4444"


def format_score(score, board):
    """Format a score for display."""
    pov = score.white()
    if pov.is_mate():
        mate_in = pov.mate()
        return f"M{mate_in}" if mate_in > 0 else f"M{mate_in}"
    cp = pov.score()
    if cp is None:
        return "0.00"
    return f"{cp / 100:+.2f}"


def explain_move(board, best_move, played_move, classification, best_score, played_score):
    """Generate a human-readable explanation of why the best move is better."""
    reasons = []
    best_san = board.san(best_move)
    played_san = board.san(played_move)
    turn = "White" if board.turn == chess.WHITE else "Black"

    if best_move == played_move:
        reasons.append(f"**{played_san}** is the best move in this position!")

        # Explain what makes it good
        board_copy = board.copy()
        board_copy.push(best_move)
        if board_copy.is_checkmate():
            reasons.append("This move delivers checkmate!")
        elif board_copy.is_check():
            reasons.append("This move gives check.")

        if board.is_capture(best_move):
            captured = board.piece_at(best_move.to_square)
            if captured:
                reasons.append(f"Captures the {chess.piece_name(captured.piece_type)}.")
        return " ".join(reasons)

    # The played move was not the best
    reasons.append(f"You played **{played_san}**, but the best move was **{best_san}**.")

    # Explain what best move achieves
    board_copy = board.copy()
    board_copy.push(best_move)

    if board_copy.is_checkmate():
        reasons.append(f"**{best_san}** delivers checkmate!")
        return " ".join(reasons)

    if board_copy.is_check():
        reasons.append(f"**{best_san}** gives check.")

    if board.is_capture(best_move):
        captured = board.piece_at(best_move.to_square)
        if captured:
            reasons.append(f"**{best_san}** captures the {chess.piece_name(captured.piece_type)}.")

    # Check if played move loses material
    if board.is_capture(played_move):
        pass  # played move captures, not necessarily bad
    else:
        board_after_played = board.copy()
        board_after_played.push(played_move)
        if board_after_played.is_check():
            pass
        elif classification in ("mistake", "blunder"):
            # Positional/tactical explanation
            is_white = board.turn == chess.WHITE
            b_cp = best_score.pov(is_white).score(mate_score=10000) or 0
            p_cp = played_score.pov(is_white).score(mate_score=10000) or 0
            loss = b_cp - p_cp
            reasons.append(f"This costs about {loss / 100:.1f} pawns worth of advantage.")

    # Check if best move involves promotion
    if best_move.promotion:
        promo_piece = chess.piece_name(best_move.promotion)
        reasons.append(f"**{best_san}** promotes to a {promo_piece}!")

    if classification == "inaccuracy":
        reasons.append("A small inaccuracy - the position is still manageable.")
    elif classification == "mistake":
        reasons.append("This is a significant mistake that shifts the evaluation.")
    elif classification == "blunder":
        reasons.append("This is a serious blunder!")

    return " ".join(reasons)


def analyze_game(pgn_text):
    """Analyze a full game from PGN text."""
    pgn_io = io.StringIO(pgn_text)
    game = chess.pgn.read_game(pgn_io)

    if game is None:
        return {"error": "Could not parse PGN. Please check the format."}

    # Extract game info
    headers = dict(game.headers)
    # Detect termination reason
    termination = headers.get("Termination", "")
    if not termination:
        # Walk to the end of the game to detect checkmate/stalemate
        end_board = game.board()
        for node in game.mainline():
            end_board.push(node.move)
        if end_board.is_checkmate():
            termination = "checkmate"
        elif end_board.is_stalemate():
            termination = "stalemate"
        elif end_board.is_insufficient_material():
            termination = "insufficient material"
        elif end_board.can_claim_threefold_repetition():
            termination = "threefold repetition"
        elif end_board.can_claim_fifty_moves():
            termination = "50-move rule"

    game_info = {
        "white": headers.get("White", "Unknown"),
        "black": headers.get("Black", "Unknown"),
        "result": headers.get("Result", "*"),
        "event": headers.get("Event", ""),
        "date": headers.get("Date", ""),
        "whiteElo": headers.get("WhiteElo", "?"),
        "blackElo": headers.get("BlackElo", "?"),
        "opening": headers.get("Opening", headers.get("ECO", "")),
        "termination": termination,
    }

    moves_analysis = []
    board = game.board()
    engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)
    engine.configure({"Threads": 2, "Hash": 128})

    try:
        move_number = 1
        for node in game.mainline():
            move = node.move
            is_white = board.turn == chess.WHITE

            # Analyze position BEFORE the move to find best move
            info_best = engine.analyse(board, chess.engine.Limit(
                depth=ANALYSIS_DEPTH, time=ANALYSIS_TIME
            ))
            best_move = info_best.get("pv", [move])[0]
            best_score = info_best["score"]

            # Now play the actual move and get its evaluation
            played_san = board.san(move)

            if best_move == move:
                played_score = best_score
            else:
                # Analyze the position after the played move
                board.push(move)
                info_played = engine.analyse(board, chess.engine.Limit(
                    depth=ANALYSIS_DEPTH, time=ANALYSIS_TIME
                ))
                played_score = info_played["score"]
                board.pop()

            classification, color = classify_move(played_score, best_score, is_white)

            explanation = explain_move(
                board, best_move, move, classification, best_score, played_score
            )

            best_san = board.san(best_move)

            # Get UCI strings for board highlighting
            played_uci = move.uci()
            best_uci = best_move.uci()

            # Get FEN after the move is played
            board.push(move)
            fen_after = board.fen()
            board.pop()

            move_data = {
                "moveNumber": move_number if is_white else move_number,
                "side": "white" if is_white else "black",
                "played": played_san,
                "best": best_san,
                "isBest": best_move == move,
                "classification": classification,
                "classificationColor": color,
                "evalAfter": format_score(played_score, board),
                "bestEval": format_score(best_score, board),
                "explanation": explanation,
                "fen": board.fen(),
                "fenAfter": fen_after,
                "playedUci": played_uci,
                "bestUci": best_uci,
            }
            moves_analysis.append(move_data)

            board.push(move)
            if not is_white:
                move_number += 1

    finally:
        engine.quit()

    # Calculate accuracy stats
    white_moves = [m for m in moves_analysis if m["side"] == "white"]
    black_moves = [m for m in moves_analysis if m["side"] == "black"]

    def count_classifications(moves):
        counts = {}
        for m in moves:
            c = m["classification"]
            counts[c] = counts.get(c, 0) + 1
        return counts

    stats = {
        "white": count_classifications(white_moves),
        "black": count_classifications(black_moves),
        "totalMoves": len(moves_analysis),
    }

    return {
        "gameInfo": game_info,
        "moves": moves_analysis,
        "stats": stats,
    }


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/analyze", methods=["POST"])
def analyze():
    data = request.get_json()
    pgn_text = data.get("pgn", "")
    if not pgn_text.strip():
        return jsonify({"error": "Please provide a PGN."})
    result = analyze_game(pgn_text)
    return jsonify(result)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
