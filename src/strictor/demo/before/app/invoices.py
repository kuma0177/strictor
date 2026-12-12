from app.db import db
from app.mail import mailer, render


def send_invoice_email(invoice_id: str) -> None:
    invoice = db.get_invoice(invoice_id)
    mailer.send(invoice.customer_email, render(invoice))
