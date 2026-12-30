from abc import ABC, abstractmethod


class Application[Input, Output](ABC):
    @abstractmethod
    async def run(self, data: Input, /) -> Output: ...
