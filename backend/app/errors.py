STATUS = {
    "DISH_NOT_FOUND": 404, "ITEM_NOT_IN_CART": 404, "ORDER_NOT_FOUND": 404,
    "CONFIRMATION_INVALID": 404, "INVALID_QUANTITY": 422, "UNSUPPORTED_ALLERGEN": 422,
}  # anything not listed here is a 409 (the request clashes with the current state)


class ServiceError(Exception):
    """A rule was broken. The code is stable, so an AI agent can react to it."""

    def __init__(self, code: str, message: str, **details):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details
        self.status = STATUS.get(code, 409)

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "details": self.details}
