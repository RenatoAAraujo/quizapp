class ApplicationError(Exception):
    pass


class NotFoundError(ApplicationError):
    pass


class ForbiddenError(ApplicationError):
    pass


class ConflictError(ApplicationError):
    pass


class InvalidCredentialsError(ApplicationError):
    pass


class InvalidPageError(ApplicationError):
    pass


class InvalidTokenError(ApplicationError):
    pass
