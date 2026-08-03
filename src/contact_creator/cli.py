from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from contact_creator.config import get_settings
from contact_creator.filters import apply_content_filters, apply_filters
from contact_creator.mailer import (
    DEFAULT_BODY,
    DEFAULT_SUBJECT,
    Mailer,
    append_send_log,
    load_template_file,
    read_channels_csv,
    read_content_matches_csv,
    write_channels_csv,
    write_channels_from_content_csv,
    write_content_matches_csv,
)
from contact_creator.models import ChannelContentMatch, ContentSearchFilters, SearchFilters
from contact_creator.naming import default_content_output_paths
from contact_creator.summarizer import (
    DEFAULT_SUMMARY_PROMPT,
    GeminiSummarizer,
    VideoSummaryRequest,
)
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


def _print_content_matches(matches: list[ChannelContentMatch]) -> None:
    for index, match in enumerate(matches, start=1):
        channel = match.channel
        console.rule(
            f"[{index}] {channel.title}  |  구독자 {channel.subscriber_count:,}  |  "
            f"매칭 영상 {len(match.videos)}개"
        )
        console.print(f"채널: {channel.channel_url}")
        if channel.primary_email():
            console.print(f"이메일: {channel.primary_email()}")
        table = Table(show_header=True, header_style="bold")
        table.add_column("영상 제목")
        table.add_column("조회수", justify="right")
        table.add_column("게시일")
        table.add_column("링크")
        for video in match.videos:
            table.add_row(
                video.title,
                f"{video.view_count:,}",
                video.published_at[:10] if video.published_at else "-",
                video.video_url,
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


@app.command("search-content")
def search_content(
    keyword: str = typer.Option(
        ...,
        "--keyword",
        "-k",
        help="영상 제목/설명(자세히 보기)에서 찾을 키워드. 콤마로 여러 개 가능",
    ),
    months: int = typer.Option(
        3, "--months", "-m", help="최근 N개월 내 업로드된 영상만 (--days 미지정 시)"
    ),
    days: Optional[int] = typer.Option(
        None,
        "--days",
        "-d",
        help="최근 N일 내 업로드된 영상만 (지정 시 --months보다 우선)",
    ),
    min_views: int = typer.Option(
        10000, "--min-views", help="영상 최소 조회수 M"
    ),
    max_videos: int = typer.Option(
        50, "--max-videos", help="YouTube에서 가져올 후보 영상 최대 수"
    ),
    order: str = typer.Option(
        "viewCount",
        "--order",
        help="검색 정렬: date|rating|relevance|title|viewCount|videoCount",
    ),
    source: str = typer.Option(
        "search",
        "--source",
        help="후보 수집 방식: search(키워드 검색) | popular(지역 인기 차트)",
    ),
    require_all_keywords: bool = typer.Option(
        False,
        "--all-keywords/--any-keyword",
        help="여러 키워드일 때 전부 포함 / 하나라도 포함",
    ),
    query: str = typer.Option(
        "",
        "--query",
        "-q",
        help="(선택) 채널 검색용 보조 쿼리. 비우면 키워드를 사용",
    ),
    max_results: int = typer.Option(
        25, "--max-results", "-n", help="최종 결과에 포함할 최대 채널 수"
    ),
    min_subscribers: int = typer.Option(1000, "--min-subs", help="최소 구독자 수"),
    max_subscribers: Optional[int] = typer.Option(
        None, "--max-subs", help="최대 구독자 수"
    ),
    min_videos: int = typer.Option(0, "--min-videos", help="최소 영상 수"),
    countries: Optional[str] = typer.Option(
        None, "--countries", help="국가 코드 콤마 구분 (예: KR,US)"
    ),
    include_keywords: Optional[str] = typer.Option(
        None, "--include", help="채널 소개글/제목 포함 키워드 콤마 구분"
    ),
    exclude_keywords: Optional[str] = typer.Option(
        None, "--exclude", help="채널 소개글/제목 제외 키워드 콤마 구분"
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
    output: Optional[Path] = typer.Option(
        None,
        "--output",
        "-o",
        help="채널+영상 매칭 결과 CSV (미지정 시 timestamp_키워드_days_months_content.csv)",
    ),
    channels_output: Optional[Path] = typer.Option(
        None,
        "--channels-output",
        help="메일 발송용 채널 CSV (미지정 시 timestamp_키워드_days_months_channels.csv)",
    ),
) -> None:
    """최근 기간 영상 키워드·조회수 조건으로 유튜버와 콘텐츠를 찾습니다.

    기존 채널 필터(구독자/국가/이메일 등)는 그대로 적용됩니다.
    --days 가 있으면 --months 보다 우선합니다.
    --source popular 는 지역 인기(mostPopular) 차트에서 후보를 가져옵니다.
    """
    started_at = datetime.now()

    if days is not None and days < 1:
        console.print("[red]--days 는 1 이상이어야 합니다.[/red]")
        raise typer.Exit(code=1)
    if months < 1:
        console.print("[red]--months 는 1 이상이어야 합니다.[/red]")
        raise typer.Exit(code=1)
    if source not in {"search", "popular"}:
        console.print("[red]--source 는 search 또는 popular 여야 합니다.[/red]")
        raise typer.Exit(code=1)
    allowed_orders = {
        "date",
        "rating",
        "relevance",
        "title",
        "videoCount",
        "viewCount",
    }
    if order not in allowed_orders:
        console.print(
            f"[red]--order 는 {', '.join(sorted(allowed_orders))} 중 하나여야 합니다.[/red]"
        )
        raise typer.Exit(code=1)

    settings = get_settings()
    api_key = settings.require_youtube_key()
    content_keywords = _parse_csv_list(keyword)
    if not content_keywords:
        console.print("[red]키워드를 입력하세요.[/red]")
        raise typer.Exit(code=1)

    auto_content, auto_channels = default_content_output_paths(
        keyword=" ".join(content_keywords),
        days=days,
        months=months,
        started_at=started_at,
    )
    output_path = output or auto_content
    channels_output_path = channels_output or auto_channels

    filters = ContentSearchFilters(
        query=query or " ".join(content_keywords),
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
        content_keywords=content_keywords,
        months=months,
        days=days,
        min_video_views=min_views,
        max_videos=max_videos,
        require_all_keywords=require_all_keywords,
        order=order,
        source=source,
    )

    window = f"days={days}" if days is not None else f"months={months}"
    console.print(
        f"[cyan]콘텐츠 검색 중...[/cyan] "
        f"keywords={content_keywords!r}, {window}, min_views={min_views:,}, "
        f"source={source}, order={order}"
    )
    client = YouTubeClient(api_key)
    raw = client.search_content(filters)
    matched = apply_content_filters(raw, filters)[:max_results]

    write_content_matches_csv(output_path, matched)
    write_channels_from_content_csv(channels_output_path, matched)
    _print_content_matches(matched)

    video_count = sum(len(item.videos) for item in matched)
    console.print(
        f"[green]저장 완료:[/green] {output_path} "
        f"(채널 {len(matched)}개 / 영상 {video_count}개), "
        f"메일용 채널 CSV: {channels_output_path}"
    )


@app.command("list-content")
def list_content(
    input_csv: Path = typer.Option(
        ...,
        "--input",
        "-i",
        help="search-content 결과 CSV (*_content.csv)",
    ),
) -> None:
    """콘텐츠 검색 CSV의 영상 목록을 인덱스와 함께 보여줍니다."""
    rows = read_content_matches_csv(input_csv)
    if not rows:
        console.print("[yellow]CSV가 비어 있습니다.[/yellow]")
        raise typer.Exit(code=1)

    table = Table(title=f"콘텐츠 {len(rows)}개 — {input_csv}")
    table.add_column("#", justify="right")
    table.add_column("채널")
    table.add_column("조회수", justify="right")
    table.add_column("제목")
    table.add_column("링크")
    for index, row in enumerate(rows):
        views = int(row.get("video_view_count") or 0)
        table.add_row(
            str(index),
            row.get("channel_title") or "-",
            f"{views:,}",
            (row.get("video_title") or "")[:50],
            row.get("video_url") or "-",
        )
    console.print(table)
    console.print(
        "요약: [cyan]contact-creator summarize -i "
        f"{input_csv} --index N[/cyan]"
    )


@app.command("summarize")
def summarize(
    url: Optional[str] = typer.Option(
        None, "--url", "-u", help="요약할 YouTube 영상 URL"
    ),
    input_csv: Optional[Path] = typer.Option(
        None,
        "--input",
        "-i",
        help="search-content 결과 CSV (*_content.csv)",
    ),
    index: Optional[int] = typer.Option(
        None, "--index", help="CSV에서 고를 영상 인덱스 (list-content 참고)"
    ),
    metadata_only: bool = typer.Option(
        False,
        "--metadata-only",
        help="영상 분석 대신 제목/설명만으로 요약",
    ),
    prompt_file: Optional[Path] = typer.Option(
        None, "--prompt-file", help="커스텀 요약 프롬프트 파일"
    ),
    output: Optional[Path] = typer.Option(
        None, "--output", "-o", help="요약 결과 저장 경로 (txt)"
    ),
) -> None:
    """Gemini로 YouTube 영상 내용을 요약합니다.

    --url 또는 (--input + --index) 중 하나를 사용하세요.
    """
    if not url and (input_csv is None or index is None):
        console.print(
            "[red]--url 또는 (--input 과 --index)를 지정하세요. "
            "먼저 list-content로 인덱스를 확인하면 됩니다.[/red]"
        )
        raise typer.Exit(code=1)

    title = ""
    description = ""
    channel_title = ""
    video_url = url or ""

    if input_csv is not None and index is not None:
        rows = read_content_matches_csv(input_csv)
        if not rows:
            console.print("[yellow]CSV가 비어 있습니다.[/yellow]")
            raise typer.Exit(code=1)
        if index < 0 or index >= len(rows):
            console.print(f"[red]index 범위 오류: 0~{len(rows) - 1}[/red]")
            raise typer.Exit(code=1)
        row = rows[index]
        video_url = row.get("video_url") or ""
        title = row.get("video_title") or ""
        description = row.get("video_description") or ""
        channel_title = row.get("channel_title") or ""
        if not video_url:
            console.print("[red]선택한 행에 video_url이 없습니다.[/red]")
            raise typer.Exit(code=1)

    settings = get_settings()
    api_key = settings.require_gemini_key()
    prompt = load_template_file(prompt_file, DEFAULT_SUMMARY_PROMPT)

    console.print(f"[cyan]Gemini 요약 중...[/cyan] model={settings.gemini_model}")
    console.print(f"영상: {title or video_url}")
    if channel_title:
        console.print(f"채널: {channel_title}")

    summarizer = GeminiSummarizer(api_key, model=settings.gemini_model)
    result = summarizer.summarize(
        VideoSummaryRequest(
            video_url=video_url,
            title=title,
            description=description,
            channel_title=channel_title,
            prompt=prompt,
        ),
        prefer_video=not metadata_only,
    )

    console.rule(f"요약 ({result.mode})")
    console.print(result.summary)
    console.rule()

    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            f"URL: {result.video_url}\n"
            f"Model: {result.model}\n"
            f"Mode: {result.mode}\n"
            f"Title: {title}\n"
            f"Channel: {channel_title}\n\n"
            f"{result.summary}\n",
            encoding="utf-8",
        )
        console.print(f"[green]저장:[/green] {output}")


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
