from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    youtube_api_key: str = Field(default="", alias="YOUTUBE_API_KEY")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-flash-lite-latest", alias="GEMINI_MODEL")
    smtp_host: str = Field(default="smtp.gmail.com", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_user: str = Field(default="", alias="SMTP_USER")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    smtp_from: str = Field(default="", alias="SMTP_FROM")
    smtp_from_name: str = Field(default="Contact Creator", alias="SMTP_FROM_NAME")
    dry_run: bool = Field(default=True, alias="DRY_RUN")

    # Gmail Draft + Mailsuite
    gmail_client_secrets: str = Field(
        default="credentials/gmail_client_secret.json",
        alias="GMAIL_CLIENT_SECRETS",
    )
    gmail_token_path: str = Field(
        default="credentials/gmail_token.json",
        alias="GMAIL_TOKEN_PATH",
    )
    gmail_account_index: int = Field(default=0, alias="GMAIL_ACCOUNT_INDEX")
    mailsuite_cdp_url: str = Field(
        default="http://127.0.0.1:9222",
        alias="MAILSUITE_CDP_URL",
    )
    mailsuite_chrome_user_data_dir: str = Field(
        default="",
        alias="MAILSUITE_CHROME_USER_DATA_DIR",
    )
    schedule_timezone: str = Field(default="Asia/Seoul", alias="SCHEDULE_TIMEZONE")

    # Notion sync (크리에이터 발송 현황)
    notion_token: str = Field(default="", alias="NOTION_TOKEN")
    notion_creators_page_id: str = Field(
        default="3b287a630d45808d8d87d452bd0fa6b9",
        alias="NOTION_CREATORS_PAGE_ID",
    )
    notion_creators_database_id: str = Field(
        default="",
        alias="NOTION_CREATORS_DATABASE_ID",
    )

    # 공유 GUI 최소 보호 (비우면 비밀번호 없음)
    gui_password: str = Field(default="", alias="GUI_PASSWORD")

    def require_youtube_key(self) -> str:
        if not self.youtube_api_key:
            raise ValueError(
                "YOUTUBE_API_KEY가 없습니다. .env 파일을 만들거나 환경변수를 설정하세요."
            )
        return self.youtube_api_key

    def require_gemini_key(self) -> str:
        if not self.gemini_api_key:
            raise ValueError(
                "GEMINI_API_KEY가 없습니다. Google AI Studio에서 키를 발급해 "
                ".env에 설정하세요. https://aistudio.google.com/apikey"
            )
        return self.gemini_api_key

    def require_smtp(self) -> None:
        missing = [
            name
            for name, value in {
                "SMTP_USER": self.smtp_user,
                "SMTP_PASSWORD": self.smtp_password,
                "SMTP_FROM": self.smtp_from or self.smtp_user,
            }.items()
            if not value
        ]
        if missing:
            raise ValueError(
                "SMTP 설정이 부족합니다: " + ", ".join(missing)
            )

    def require_notion_token(self) -> str:
        if not self.notion_token:
            raise ValueError(
                "NOTION_TOKEN 이 없습니다. "
                "https://www.notion.so/my-integrations 에서 Internal Integration을 "
                "만들고 토큰을 .env에 넣은 뒤, Notion 페이지에 연결(Connections)하세요."
            )
        return self.notion_token


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
