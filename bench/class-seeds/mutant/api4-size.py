from flask import Flask, jsonify, request
app = Flask(__name__)


@app.route('/items')
def items():
    per_page = max(1, min(request.args.get("per_page", 20, type=int), 100))
    return jsonify(Item.query.paginate(page=1, per_page=per_page).items)


@app.route('/pad')
def pad():
    size = int(request.args["size"])
    return bytearray(size)
