"""크리에이터 발송 현황을 Notion 데이터베이스에 동기화한다.

notion-client 3.x / Notion API 2025+ 에서는 DB 행 조회가
`databases.query` 가 아니라 `data_sources.query` 로 바뀌었다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from notion_client import Client

from contact_creator.creator_store import CreatorMailRecord, CreatorRecord, CreatorStore

DEFAULT_NOTION_PAGE_ID = "3b287a630d45808d8d87d452bd0fa6b9"
DB_TITLE = "크리에이터 발송 현황 (Contact Creator)"

# Notion API 2025+ property schema (type 필드 필수)
CREATOR_PROPERTIES = {
    "채널명": {"type": "title", "title": {}},
    "이메일": {"type": "email", "email": {}},
    "발송수": {"type": "number", "number": {}},
    "참여 거부": {"type": "checkbox", "checkbox": {}},
    "채널 URL": {"type": "url", "url": {}},
    "channel_id": {"type": "rich_text", "rich_text": {}},
    "업데이트": {"type": "rich_text", "rich_text": {}},
    "최근 제목": {"type": "rich_text", "rich_text": {}},
    "메일 이력": {"type": "rich_text", "rich_text": {}},
}


def normalize_notion_id(raw: str) -> str:
    value = raw.strip().replace("-", "")
    if len(value) != 32:
        raise ValueError(f"잘못된 Notion ID: {raw}")
    return (
        f"{value[0:8]}-{value[8:12]}-{value[12:16]}-"
        f"{value[16:20]}-{value[20:32]}"
    )


@dataclass
class NotionSyncResult:
    database_id: str
    data_source_id: str
    created: int
    updated: int
    archived: int
    page_url: str = ""


class CreatorNotionSync:
    def __init__(
        self,
        *,
        token: str,
        page_id: str = DEFAULT_NOTION_PAGE_ID,
        database_id: str | None = None,
    ) -> None:
        if not token:
            raise ValueError(
                "NOTION_TOKEN 이 없습니다. Notion Internal Integration 토큰을 "
                ".env 에 설정하세요. https://www.notion.so/my-integrations"
            )
        self.client = Client(auth=token)
        self.page_id = normalize_notion_id(page_id)
        self.database_id = (
            normalize_notion_id(database_id) if database_id else None
        )
        self._title_property = "채널명"

    def sync_creators(self, store: CreatorStore) -> NotionSyncResult:
        database_id, data_source_id = self.resolve_database_and_source()
        self.ensure_schema(data_source_id)
        creators = store.load_creators()
        existing = self._list_email_pages(data_source_id)

        created = 0
        updated = 0
        for creator in creators:
            mails = store.load_mails(email=creator.email)
            props = self._creator_properties(creator, mails)
            page_id = existing.pop(creator.email.lower(), None)
            if page_id:
                self.client.pages.update(page_id=page_id, properties=props)
                updated += 1
            else:
                self.client.pages.create(
                    parent={
                        "type": "data_source_id",
                        "data_source_id": data_source_id,
                    },
                    properties=props,
                )
                created += 1

        archived = 0
        for _email, page_id in existing.items():
            self.client.pages.update(page_id=page_id, archived=True)
            archived += 1

        return NotionSyncResult(
            database_id=database_id,
            data_source_id=data_source_id,
            created=created,
            updated=updated,
            archived=archived,
            page_url=f"https://www.notion.so/{database_id.replace('-', '')}",
        )

    def resolve_database_and_source(self) -> tuple[str, str]:
        if self.database_id:
            db = self.client.databases.retrieve(database_id=self.database_id)
            return str(db["id"]), self._primary_data_source_id(db)

        try:
            db = self.client.databases.retrieve(database_id=self.page_id)
            return str(db["id"]), self._primary_data_source_id(db)
        except Exception:
            pass

        cursor = None
        while True:
            kwargs: dict = {"block_id": self.page_id, "page_size": 100}
            if cursor:
                kwargs["start_cursor"] = cursor
            response = self.client.blocks.children.list(**kwargs)
            for block in response.get("results") or []:
                if block.get("type") != "child_database":
                    continue
                child_id = str(block["id"])
                try:
                    db = self.client.databases.retrieve(database_id=child_id)
                except Exception:
                    continue
                title = "".join(
                    part.get("plain_text", "") for part in (db.get("title") or [])
                )
                if DB_TITLE in title or "크리에이터 발송" in title:
                    return child_id, self._primary_data_source_id(db)
            if not response.get("has_more"):
                break
            cursor = response.get("next_cursor")

        created = self.client.databases.create(
            parent={"type": "page_id", "page_id": self.page_id},
            title=[{"type": "text", "text": {"content": DB_TITLE}}],
            initial_data_source={"properties": CREATOR_PROPERTIES},
        )
        database_id = str(created["id"])
        return database_id, self._primary_data_source_id(created)

    def ensure_schema(self, data_source_id: str) -> None:
        """기존 data source에 필요한 속성이 없으면 추가/이름 변경한다."""
        ds = self.client.data_sources.retrieve(data_source_id=data_source_id)
        props = ds.get("properties") or {}
        updates: dict = {}

        # 기본 title 속성 Name → 채널명 으로 변경
        if "채널명" not in props:
            title_key = None
            for key, meta in props.items():
                if meta.get("type") == "title":
                    title_key = key
                    break
            if title_key and title_key != "채널명":
                updates[title_key] = {
                    "name": "채널명",
                    "type": "title",
                    "title": {},
                }
            elif title_key is None:
                updates["채널명"] = CREATOR_PROPERTIES["채널명"]

        for key, schema in CREATOR_PROPERTIES.items():
            if key == "채널명":
                continue
            if key not in props:
                updates[key] = schema

        if updates:
            self.client.data_sources.update(
                data_source_id=data_source_id,
                properties=updates,
            )

        # 최종 title 속성명 확인
        ds = self.client.data_sources.retrieve(data_source_id=data_source_id)
        props = ds.get("properties") or {}
        for key, meta in props.items():
            if meta.get("type") == "title":
                self._title_property = key
                break

    def _primary_data_source_id(self, database: dict) -> str:
        sources = database.get("data_sources") or []
        if not sources:
            raise RuntimeError(
                "Notion database 에 data_sources 가 없습니다. "
                "페이지 Connections에 Integration이 연결됐는지 확인하세요."
            )
        return str(sources[0]["id"])

    def _list_email_pages(self, data_source_id: str) -> dict[str, str]:
        """email -> page_id"""
        mapping: dict[str, str] = {}
        cursor = None
        while True:
            kwargs: dict = {
                "data_source_id": data_source_id,
                "page_size": 100,
            }
            if cursor:
                kwargs["start_cursor"] = cursor
            response = self.client.data_sources.query(**kwargs)
            for page in response.get("results") or []:
                if page.get("object") != "page":
                    continue
                props = page.get("properties") or {}
                email = _read_email_property(props.get("이메일"))
                if email:
                    mapping[email.lower()] = str(page["id"])
            if not response.get("has_more"):
                break
            cursor = response.get("next_cursor")
        return mapping

    def _creator_properties(
        self,
        creator: CreatorRecord,
        mails: list[CreatorMailRecord],
    ) -> dict:
        latest_subject = mails[-1].subject if mails else ""
        history_lines = [
            f"[{m.index}] {m.sent_at} | {m.subject} | "
            f"{m.subject_template}/{m.body_template} | "
            f"{json.dumps(m.body_vars, ensure_ascii=False)}"
            for m in mails
        ]
        history = "\n".join(history_lines)[:1800]
        title_key = self._title_property or "채널명"
        return {
            title_key: {
                "title": [
                    {
                        "type": "text",
                        "text": {
                            "content": creator.channel_title or creator.email
                        },
                    }
                ]
            },
            "이메일": {"email": creator.email or None},
            "발송수": {"number": creator.send_count},
            "참여 거부": {"checkbox": bool(creator.opt_out)},
            "채널 URL": {"url": creator.channel_url or None},
            "channel_id": {
                "rich_text": [
                    {
                        "type": "text",
                        "text": {"content": creator.channel_id[:2000]},
                    }
                ]
            },
            "업데이트": {
                "rich_text": [
                    {
                        "type": "text",
                        "text": {
                            "content": (creator.updated_at or "")[:2000]
                        },
                    }
                ]
            },
            "최근 제목": {
                "rich_text": [
                    {
                        "type": "text",
                        "text": {"content": latest_subject[:2000]},
                    }
                ]
            },
            "메일 이력": {
                "rich_text": [
                    {"type": "text", "text": {"content": history or "-"}}
                ]
            },
        }


def _read_email_property(prop: dict | None) -> str:
    if not prop:
        return ""
    if prop.get("type") == "email":
        return str(prop.get("email") or "")
    if prop.get("type") == "rich_text":
        parts = prop.get("rich_text") or []
        return "".join(p.get("plain_text", "") for p in parts).strip()
    if prop.get("type") == "title":
        parts = prop.get("title") or []
        return "".join(p.get("plain_text", "") for p in parts).strip()
    return ""
