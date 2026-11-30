from flask import Flask, jsonify
from flask_login import current_user, login_required
app = Flask(__name__)


@app.route('/invoices/<int:invoice_id>')
@login_required
def show_invoice(invoice_id):
    invoice = Invoice.query.filter_by(id=invoice_id, owner_id=current_user.id).first_or_404()
    return jsonify(invoice.to_dict())


@app.route('/invoices/<int:invoice_id>', methods=['DELETE'])
@login_required
def delete_invoice(invoice_id):
    invoice = Invoice.query.get_or_404(invoice_id)
    if invoice.owner_id != current_user.id:
        return "", 403
    Invoice.query.filter_by(id=invoice_id, owner_id=current_user.id).delete()
    return "", 204
