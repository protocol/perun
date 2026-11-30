from flask import Flask, jsonify
from flask_login import login_required
app = Flask(__name__)


@app.route('/invoices/<int:invoice_id>')
@login_required
def show_invoice(invoice_id):
    invoice = Invoice.query.get(invoice_id)
    return jsonify(invoice.to_dict())


@app.route('/invoices/<int:invoice_id>', methods=['DELETE'])
@login_required
def delete_invoice(invoice_id):
    Invoice.query.filter_by(id=invoice_id).delete()
    return "", 204
