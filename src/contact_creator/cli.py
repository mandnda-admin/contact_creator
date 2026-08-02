from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from contact_creator.config import get_settings
from contact_creator.filters import apply_filters
from contact_creator.mailer import (
    DEFAULT_BODY,
    DEFAULT_SUBJECT,
    Mailer,
    append_send_log,
    load_template_file,
    read_channels_csv,
    write_channels_csv,
)
from contact_creator.models import SearchFilters
from contact_creator.youtube_client import YouTubeClient

app = typer.Typer(
    add_completion=False,
    help="YouTube 채널 검색 → 조건 필터 → 컨택 이메일 발송",
)
console = Console()


def _parse_csv_list(value: Optional[str]) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def _print_channels(channels: list) -> None:
    table = Table(title=f"매칭 채널 {len(channels)}개")
    table.add_column("채널명")
    table.add_column("구독자", justify="right")
    table.add_column("국가")
    table.add_column("이메일")
    table.add_column("URL")
    for channel in channels:
        table.add_row(
            channel.title,
            f"{channel.subscriber_count:,}",
            channel.country or "-",
            channel.primary_email() or "-",
            channel.channel_url,
        )
    console.print(table)


@app.command("search")
def search(
    query: str = typer.Option(..., "--query", "-q", help="검색어 (예: 뷰티 리뷰)"),
    max_results: int = typer.Option(25, "--max-results", "-n", help="검색할 최대 채널 수"),
    min_subscribers: int = typer.Option(1000, "--min-subs", help="최소 구독자 수"),
    max_subscribers: Optional[int] = typer.Option(
        None, "--max-subs", help="최대 구독자 수"
    ),
    min_videos: int = typer.Option(0, "--min-videos", help="최소 영상 수"),
    countries: Optional[str] = typer.Option(
        None, "--countries", help="국가 코드 콤마 구분 (예: KR,US)"
    ),
    include_keywords: Optional[str] = typer.Option(
        None, "--include", help="소개글/제목에 포함되어야 할 키워드 콤마 구분"
    ),
    exclude_keywords: Optional[str] = typer.Option(
        None, "--exclude", help="제외할 키워드 콤마 구분"
    ),
    require_email: bool = typer.Option(
        True, "--require-email/--allow-no-email", help="이메일이 있는 채널만"
    ),
    region_code: Optional[str] = typer.Option(
        None, "--region", help="검색 지역 코드 (예: KR)"
    ),
    language: Optional[str] = typer.Option(
        None, "--lang", help="관련성 언어 코드 (예: ko)"
    ),
    output: Path = typer.Option(
        Path("output/channels.csv"), "--output", "-o", help="결과 CSV 경로"
    ),
) -> None:
    """조건에 맞는 YouTube 채널을 검색하고 CSV로 저장합니다."""
    settings = get_settings()
    api_key = settings.require_youtube_key()

    filters = SearchFilters(
        query=query,
        max_results=max_results,
        min_subscribers=min_subscribers,
        max_subscribers=max_subscribers,
        min_videos=min_videos,
        countries=_parse_csv_list(countries),
        include_keywords=_parse_csv_list(include_keywords),
        exclude_keywords=_parse_csv_list(exclude_keywords),
        require_email=require_email,
        region_code=region_code,
        relevance_language=language,
    )

    console.print(f"[cyan]검색 중...[/cyan] query={query!r}")
    client = YouTubeClient(api_key)
    raw = client.search_channels(filters)
    matched = apply_filters(raw, filters)

    write_channels_csv(output, matched)
    _print_channels(matched)
    console.print(
        f"[green]저장 완료:[/green] {output} "
        f"(검색 {len(raw)}개 → 필터 통과 {len(matched)}개)"
    )


@app.command("send")
def send(
    input_csv: Path = typer.Option(
        Path("output/channels.csv"), "--input", "-i", help="채널 CSV 경로"
    ),
    brand_name: str = typer.Option(..., "--brand", help="브랜드/회사명"),
    pitch: str = typer.Option(
        ..., "--pitch", help="협업 제안 한 줄~짧은 문단"
    ),
    subject_file: Optional[Path] = typer.Option(
        None, "--subject-file", help="제목 Jinja 템플릿 파일"
    ),
    body_file: Optional[Path] = typer.Option(
        None, "--body-file", help="본문 Jinja 템플릿 파일"
    ),
    delay_seconds: float = typer.Option(
        2.0, "--delay", help="실제 발송 시 메일 간 대기(초)"
    ),
    limit: Optional[int] = typer.Option(None, "--limit", help="발송할 최대 건수"),
    yes: bool = typer.Option(False, "--yes", "-y", help="확인 없이 진행"),
    dry_run: Optional[bool] = typer.Option(
        None,
        "--dry-run/--real",
        help="미리보기만 / 실제 발송 (미지정 시 .env DRY_RUN)",
    ),
    log_file: Path = typer.Option(
        Path("output/send_log.csv"), "--log", help="발송 로그 CSV"
    ),
) -> None:
    """검색 결과 CSV의 채널들에게 컨택 메일을 보냅니다. 기본은 dry-run입니다."""
    settings = get_settings()
    channels = read_channels_csv(input_csv)
    channels = [c for c in channels if c.primary_email()]
    if limit is not None:
        channels = channels[:limit]

    if not channels:
        console.print("[yellow]이메일이 있는 채널이 없습니다.[/yellow]")
        raise typer.Exit(code=1)

    use_dry_run = settings.dry_run if dry_run is None else dry_run
    mode = "DRY-RUN (실제 발송 안 함)" if use_dry_run else "REAL SEND"
    console.print(f"[bold]모드:[/bold] {mode}")
    console.print(f"대상: {len(channels)}명 / 입력: {input_csv}")

    if not use_dry_run and not yes:
        confirmed = typer.confirm("정말 실제 이메일을 발송할까요?")
        if not confirmed:
            console.print("취소되었습니다.")
            raise typer.Exit(code=0)

    mailer = Mailer(settings)
    subject_template = load_template_file(subject_file, DEFAULT_SUBJECT)
    body_template = load_template_file(body_file, DEFAULT_BODY)

    # 미리보기 1건
    sample_subject, sample_body = mailer.render(
        channels[0],
        subject_template=subject_template,
        body_template=body_template,
        brand_name=brand_name,
        pitch=pitch,
    )
    console.rule("미리보기 (첫 번째 수신)")
    console.print(f"[bold]To:[/bold] {channels[0].primary_email()}")
    console.print(f"[bold]Subject:[/bold] {sample_subject}")
    console.print(sample_body)
    console.rule()

    results = mailer.send_many(
        channels,
        brand_name=brand_name,
        pitch=pitch,
        subject_template=subject_template,
        body_template=body_template,
        delay_seconds=delay_seconds,
        dry_run=use_dry_run,
    )
    append_send_log(log_file, results)

    sent = sum(1 for r in results if r.status == "sent")
    dry = sum(1 for r in results if r.status == "dry_run")
    skipped = sum(1 for r in results if r.status == "skipped")
    console.print(
        f"[green]완료[/green] sent={sent}, dry_run={dry}, skipped={skipped} → {log_file}"
    )


@app.command("preview-email")
def preview_email(
    input_csv: Path = typer.Option(Path("output/channels.csv"), "--input", "-i"),
    brand_name: str = typer.Option("샘플브랜드", "--brand"),
    pitch: str = typer.Option("제품 협찬 및 콘텐츠 협업을 제안드립니다.", "--pitch"),
    index: int = typer.Option(0, "--index", help="미리볼 채널 인덱스"),
    subject_file: Optional[Path] = typer.Option(None, "--subject-file"),
    body_file: Optional[Path] = typer.Option(None, "--body-file"),
) -> None:
    """특정 채널용 메일 내용을 미리봅니다."""
    settings = get_settings()
    channels = read_channels_csv(input_csv)
    if not channels:
        console.print("[yellow]CSV가 비어 있습니다.[/yellow]")
        raise typer.Exit(code=1)
    if index < 0 or index >= len(channels):
        console.print(f"[red]index 범위 오류: 0~{len(channels) - 1}[/red]")
        raise typer.Exit(code=1)

    channel = channels[index]
    mailer = Mailer(settings)
    subject, body = mailer.render(
        channel,
        subject_template=load_template_file(subject_file, DEFAULT_SUBJECT),
        body_template=load_template_file(body_file, DEFAULT_BODY),
        brand_name=brand_name,
        pitch=pitch,
    )
    console.print(f"[bold]Channel:[/bold] {channel.title}")
    console.print(f"[bold]To:[/bold] {channel.primary_email() or '(없음)'}")
    console.print(f"[bold]Subject:[/bold] {subject}")
    console.print()
    console.print(body)


if __name__ == "__main__":
    app()
