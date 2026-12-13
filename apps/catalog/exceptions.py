from apps.core.exceptions import DomainError


class SkuAlreadyExists(DomainError):
    code = "SKU_ALREADY_EXISTS"
    message = "Another product already uses this SKU."
    http_status = 409


class SlugAlreadyExists(DomainError):
    code = "SLUG_ALREADY_EXISTS"
    message = "This slug is already in use. Send a different one."
    http_status = 409


class SlugRequired(DomainError):
    code = "SLUG_REQUIRED"
    message = "A slug could not be made from this name. Send one."
    http_status = 400


class CategoryCycle(DomainError):
    code = "CATEGORY_CYCLE"
    message = "A category cannot be placed under itself or under its own subcategory."
    http_status = 400


class CategoryTooDeep(DomainError):
    code = "CATEGORY_TOO_DEEP"
    message = "Only two levels are allowed: a category and its subcategories."
    http_status = 400
