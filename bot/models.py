# Copyright 2025 Brigham Young University. All rights reserved.


class Request:
    def __init__(self, action: str, args: list[str], requester_id: str,
                 trigger_id: str = "") -> None:
        self.action: str = action
        self.args: list[str] = args
        self.requester_id: str = requester_id
        self.trigger_id: str = trigger_id


class Response:
    def __init__(self, text: str) -> None:
        self.text: str = text


class ChannelResponse(Response):
    response_type = "in_channel"

    def __init__(self, text: str) -> None:
        self.text: str = text


class PrivateResponse(Response):
    def __init__(self, text: str) -> None:
        super().__init__(text)
