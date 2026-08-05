from __future__ import annotations

from pathlib import Path

import yaml
from jinja2 import Environment, StrictUndefined, meta
from pydantic import BaseModel, Field


class TemplateSpec(BaseModel):
    id: str
    name: str
    file: str
    blanks: list[str] = Field(default_factory=list)


class TemplateCatalog(BaseModel):
    subjects: list[TemplateSpec] = Field(default_factory=list)
    bodies: list[TemplateSpec] = Field(default_factory=list)
    root: Path = Path("templates")

    def get_subject(self, template_id: str) -> TemplateSpec:
        for item in self.subjects:
            if item.id == template_id:
                return item
        raise KeyError(f"제목 템플릿을 찾을 수 없습니다: {template_id}")

    def get_body(self, template_id: str) -> TemplateSpec:
        for item in self.bodies:
            if item.id == template_id:
                return item
        raise KeyError(f"본문 템플릿을 찾을 수 없습니다: {template_id}")

    def read_text(self, spec: TemplateSpec) -> str:
        path = self.root / spec.file
        if not path.exists():
            raise FileNotFoundError(f"템플릿 파일이 없습니다: {path}")
        return path.read_text(encoding="utf-8")


def load_catalog(path: Path = Path("templates/catalog.yaml")) -> TemplateCatalog:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    root = path.parent
    return TemplateCatalog(root=root, **data)


def discover_placeholders(template_text: str) -> set[str]:
    env = Environment(undefined=StrictUndefined)
    ast = env.parse(template_text)
    return set(meta.find_undeclared_variables(ast))


def render_template(template_text: str, context: dict[str, object]) -> str:
    return (
        Environment(undefined=StrictUndefined)
        .from_string(template_text)
        .render(**context)
        .strip()
    )


def parse_vars(items: list[str] | None) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in items or []:
        if "=" not in item:
            raise ValueError(f"--var 형식은 key=value 입니다: {item}")
        key, value = item.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"--var 키가 비어 있습니다: {item}")
        result[key] = value
    return result
