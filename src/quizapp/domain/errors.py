class DomainError(Exception):
    pass


class InvalidQuizError(DomainError):
    pass


class InvalidAnswerError(DomainError):
    pass


class AttemptAlreadyCompletedError(DomainError):
    pass
