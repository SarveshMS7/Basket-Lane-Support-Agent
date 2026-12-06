"""The refund rules, written as plain code. A model never gets a vote here."""
from __future__ import annotations

from datetime import date


def owns(order: dict, customer: str) -> bool:
    """Is this the signed-in customer's own order?"""
    return str(order.get("customer_email", "")).strip().lower() == str(customer).strip().lower()


def refund_problem(order: dict, amount: float, policy: dict) -> str | None:
    """None when refunding `amount` on `order` is in policy, otherwise a short reason why not.

    The order must already be known to belong to the signed-in customer (see `owns`).
    """
    if order.get("status") != "delivered":
        return "the order is not delivered"
    try:
        days = (date.fromisoformat(policy["today"]) - date.fromisoformat(order["delivered_date"])).days
    except (KeyError, TypeError, ValueError):
        return "the delivery date is unknown"
    if days < 0:
        return "the delivery date is in the future"
    if days > policy["refund_days"]:
        return f"it was delivered {days} days ago (limit {policy['refund_days']})"
    if not amount > 0:
        return "the amount must be more than zero"
    if round(amount, 2) > round(float(order["amount_paid"]), 2):
        return "the amount is more than was paid"
    if round(amount, 2) > round(float(policy["manager_limit"]), 2):
        return "the amount is above the manager limit"
    return None
