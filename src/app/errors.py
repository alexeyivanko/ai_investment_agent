class AppError(Exception):
    """Ошибка бизнес-логики с HTTP-подобным кодом, как в документации функций."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message

    def __str__(self) -> str:
        return f"{self.status} {self.message}"


def bad_request(message: str) -> AppError:
    return AppError(400, message)


def not_found(message: str) -> AppError:
    return AppError(404, message)


def conflict(message: str) -> AppError:
    return AppError(409, message)


def unprocessable(message: str) -> AppError:
    return AppError(422, message)
