from flask import Flask, jsonify, request
app = Flask(__name__)


@app.route('/items')
def items():
    per_page = max(1, min(request.args.get("per_page", 20, type=int), 100))
    return jsonify(Item.query.paginate(page=1, per_page=per_page).items)


@app.route('/pad')
def pad():
    n = int(request.args.get("n", 10))
    if n > 100:
        return "too big", 400
    return jsonify([0] * n)
