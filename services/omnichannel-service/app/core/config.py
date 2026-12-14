import uuid
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str
    jwt_public_key_path: Path
    # Must match the issuer in auth-service.
    jwt_issuer: str = "crmai-auth"
    # Memberships and permissions (ADR-012).
    business_service_url: str = "http://business-service:8000"
    # Names shown in the inbox: staff from auth-service, customers from crm-service.
    auth_service_url: str = "http://auth-service:8000"
    crm_service_url: str = "http://crm-service:8000"
    notification_service_url: str = "http://notification-service:8000"

    # Meta (WhatsApp Cloud API). Empty means WhatsApp is not connected; see docs/integrations/WHATSAPP-SETUP.md.
    meta_app_secret: str = ""
    meta_verify_token: str = ""
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    # shortcut: one WhatsApp number belongs to one company, set here; store numbers per company when more connect.
    whatsapp_organization_id: uuid.UUID | None = None
    graph_api_url: str = "https://graph.facebook.com/v21.0"

    @property
    def whatsapp_connected(self) -> bool:
        return bool(self.meta_app_secret and self.whatsapp_access_token and self.whatsapp_phone_number_id
                    and self.whatsapp_organization_id)


@lru_cache
def get_settings() -> Settings:
    return Settings()
