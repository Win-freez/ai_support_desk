class ExceptionChatNotFound(LookupError):
    """Чат не существует или недоступен текущему пользователю."""


class ExceptionChatConflict(ValueError):
    """Текущее состояние чата не позволяет принять сообщение."""


class ExceptionRequestTooLarge(ValueError):
    """Сообщение или группа сообщений превышает доступный бюджет входных токенов."""


class ExceptionMemoryInvalid(ValueError):
    """Невозможно сформировать или проверить сводку и факты для памяти чата."""
