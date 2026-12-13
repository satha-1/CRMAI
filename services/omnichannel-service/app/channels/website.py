from app.channels.base import CanonicalMessage


class WebsiteChatAdapter:
    code = "website"

    def validate_webhook(self, headers: dict, body: bytes) -> None:
        return None  # the widget is checked by its key, not by a signature

    def normalize_inbound(self, payload: dict) -> CanonicalMessage:
        session_id = str(payload["visitor_session_id"])
        client_id = payload.get("client_message_id")
        return CanonicalMessage(
            channel=self.code,
            external_identity=session_id,
            # Prefixed with the session, so one visitor's id can never match another visitor's message.
            external_message_id=f"{session_id}:{client_id}" if client_id else None,
            content=payload["content"],
        )
