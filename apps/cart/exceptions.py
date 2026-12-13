from apps.core.exceptions import DomainError


class ProductUnavailable(DomainError):
    code = "PRODUCT_UNAVAILABLE"
    message = "This product is not available."
    http_status = 409


class CartItemNotFound(DomainError):
    code = "NOT_FOUND"
    message = "Not found."
    http_status = 404


class CouponNotFound(DomainError):
    code = "COUPON_NOT_FOUND"
    message = "There is no coupon with this code."
    http_status = 404


class CouponNotApplicable(DomainError):
    """Parent of every reason a real coupon cannot be used, so the cart can catch them all at once."""

    code = "COUPON_NOT_APPLICABLE"
    message = "This coupon cannot be used."
    http_status = 409


class CouponInactive(CouponNotApplicable):
    code = "COUPON_INACTIVE"
    message = "This coupon is no longer active."


class CouponNotYetValid(CouponNotApplicable):
    code = "COUPON_NOT_YET_VALID"
    message = "This coupon is not valid yet."


class CouponExpired(CouponNotApplicable):
    code = "COUPON_EXPIRED"
    message = "This coupon has expired."


class CouponUsageLimitReached(CouponNotApplicable):
    code = "COUPON_USAGE_LIMIT_REACHED"
    message = "This coupon has been used up."


class CouponUserLimitReached(CouponNotApplicable):
    code = "COUPON_USER_LIMIT_REACHED"
    message = "You have already used this coupon as often as allowed."


class CouponMinimumNotMet(CouponNotApplicable):
    code = "COUPON_MINIMUM_NOT_MET"
    message = "The cart total is too low for this coupon."


class CouponCodeAlreadyExists(DomainError):
    code = "COUPON_CODE_ALREADY_EXISTS"
    message = "Another coupon already uses this code."
    http_status = 409


class InvalidCouponRules(DomainError):
    code = "INVALID_COUPON_RULES"
    message = "The coupon's settings do not fit together."
    http_status = 400
