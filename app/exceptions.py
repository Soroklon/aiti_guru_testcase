"""Domain exceptions - deliberately thin; carry only what callers need."""


class PaymentServiceError(Exception):
    """Base class for all domain errors."""


class OrderNotFoundError(PaymentServiceError):
    def __init__(self, order_id: object) -> None:
        super().__init__(f"Order {order_id} not found")
        self.order_id = order_id


class PaymentNotFoundError(PaymentServiceError):
    def __init__(self, payment_id: object) -> None:
        super().__init__(f"Payment {payment_id} not found")
        self.payment_id = payment_id


class OrderAlreadyPaidError(PaymentServiceError):
    def __init__(self, order_id: object) -> None:
        super().__init__(f"Order {order_id} is already fully paid")
        self.order_id = order_id


class PaymentAmountExceedsOrderError(PaymentServiceError):
    def __init__(self, requested: object, available: object) -> None:
        super().__init__(
            f"Payment amount {requested} exceeds available order balance {available}"
        )
        self.requested = requested
        self.available = available


class PaymentNotRefundableError(PaymentServiceError):
    def __init__(self, payment_id: object, status: object) -> None:
        super().__init__(
            f"Payment {payment_id} cannot be refunded (current status: {status})"
        )
        self.payment_id = payment_id
        self.status = status


class RefundAmountExceedsPaymentError(PaymentServiceError):
    def __init__(self, requested: object, payment_amount: object) -> None:
        super().__init__(
            f"Refund amount {requested} exceeds payment amount {payment_amount}"
        )
        self.requested = requested
        self.payment_amount = payment_amount


class BankApiError(PaymentServiceError):
    """Raised when the bank API returns an error or is unreachable."""

    def __init__(self, message: str, retriable: bool = False) -> None:
        super().__init__(message)
        self.retriable = retriable


class BankPaymentNotFoundError(BankApiError):
    def __init__(self, bank_payment_id: str) -> None:
        super().__init__(f"Bank payment {bank_payment_id} not found", retriable=False)
        self.bank_payment_id = bank_payment_id
