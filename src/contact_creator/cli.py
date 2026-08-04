from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.markup import escape as rich_escape
from rich.panel import Panel
from rich.table import Table

from contact_creator.accounts import load_accounts
from contact_creator.config import get_settings
from contact_creator.creator_store import CreatorStore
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
from contact_creator.review import (
    GeminiMailReviewer,
    format_review_for_console,
    format_review_html,
)
from contact_creator.summarizer import (
    DEFAULT_SUMMARY_PROMPT,
    GeminiSummarizer,
    VideoSummaryRequest,
)
from contact_creator.template_catalog import (
    load_catalog,
    parse_vars,
    render_template,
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


@app.command("list-templates")
def list_templates(
    catalog: Path = typer.Option(
        Path("templates/catalog.yaml"), "--catalog", help="템플릿 카탈로그 경로"
    ),
) -> None:
    """제목/본문 메일 템플릿 목록을 보여줍니다."""
    loaded = load_catalog(catalog)
    subject_table = Table(title="제목 템플릿")
    subject_table.add_column("ID")
    subject_table.add_column("이름")
    subject_table.add_column("공란")
    for item in loaded.subjects:
        subject_table.add_row(item.id, item.name, ", ".join(item.blanks) or "-")
    body_table = Table(title="본문 템플릿")
    body_table.add_column("ID")
    body_table.add_column("이름")
    body_table.add_column("공란")
    for item in loaded.bodies:
        body_table.add_row(item.id, item.name, ", ".join(item.blanks) or "-")
    console.print(subject_table)
    console.print(body_table)


@app.command("list-accounts")
def list_accounts(
    accounts_file: Path = typer.Option(
        Path("accounts.yaml"), "--accounts", help="SMTP 계정 YAML"
    ),
) -> None:
    """저장된 발송 메일 계정 목록을 보여줍니다."""
    book = load_accounts(accounts_file)
    table = Table(title=f"메일 계정 — {accounts_file}")
    table.add_column("ID")
    table.add_column("라벨")
    table.add_column("From")
    table.add_column("SMTP")
    for account in book.accounts:
        table.add_row(
            account.id,
            account.label or "-",
            f"{account.from_name} <{account.from_email}>",
            f"{account.smtp_host}:{account.smtp_port}",
        )
    console.print(table)


@app.command("compose")
def compose(
    input_csv: Path = typer.Option(
        ..., "--input", "-i", help="채널 CSV (search / search-content channels)"
    ),
    index: int = typer.Option(0, "--index", help="대상 채널 인덱스"),
    subject_id: str = typer.Option(
        ..., "--subject", help="제목 템플릿 ID (list-templates 참고)"
    ),
    body_id: str = typer.Option(
        ..., "--body", help="본문 템플릿 ID (list-templates 참고)"
    ),
    var: Optional[list[str]] = typer.Option(
        None, "--var", help="공란 값 key=value (여러 번 지정 가능)"
    ),
    catalog: Path = typer.Option(Path("templates/catalog.yaml"), "--catalog"),
    accounts_file: Path = typer.Option(Path("accounts.yaml"), "--accounts"),
    account_id: Optional[str] = typer.Option(
        None, "--account", help="발송 계정 ID (list-accounts 참고)"
    ),
    review: bool = typer.Option(
        True, "--review/--no-review", help="Gemini로 문법/문맥 검수"
    ),
    apply_review: bool = typer.Option(
        True,
        "--apply-review/--keep-original",
        help="검수 결과를 최종본에 반영 / 원문 유지",
    ),
    dry_run: Optional[bool] = typer.Option(
        None, "--dry-run/--real", help="미리보기만 / 실제 발송"
    ),
    via: str = typer.Option(
        "smtp",
        "--via",
        help="발송 경로: smtp | mailsuite (Gmail Draft + Chrome Mailsuite)",
    ),
    browser: bool = typer.Option(
        True,
        "--browser/--draft-only",
        help="mailsuite 경로에서 Chrome 자동화 여부",
    ),
    headed_fallback: bool = typer.Option(
        False,
        "--headed-fallback",
        help="CDP 실패 시 Chrome persistent profile 시도",
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="확인 없이 발송"),
    preview_html: Optional[Path] = typer.Option(
        None, "--preview-html", help="검수 하이라이트 HTML 저장 경로"
    ),
    save_draft: Optional[Path] = typer.Option(
        None, "--save-draft", help="최종 제목/본문 텍스트 저장"
    ),
    log_file: Path = typer.Option(Path("output/send_log.csv"), "--log"),
    creators_file: Path = typer.Option(
        Path("data/creators.csv"), "--creators", help="크리에이터 CSV"
    ),
    creator_mails_file: Path = typer.Option(
        Path("data/creator_mails.csv"),
        "--creator-mails",
        help="크리에이터 메일 이력 CSV",
    ),
) -> None:
    """템플릿 선택 → 공란 채우기 → (LLM 검수) → 계정 선택 발송."""
    settings = get_settings()
    channels = read_channels_csv(input_csv)
    if not channels:
        console.print("[yellow]CSV가 비어 있습니다.[/yellow]")
        raise typer.Exit(code=1)
    if index < 0 or index >= len(channels):
        console.print(f"[red]index 범위 오류: 0~{len(channels) - 1}[/red]")
        raise typer.Exit(code=1)

    channel = channels[index]
    if not channel.primary_email():
        console.print("[red]이 채널에는 이메일이 없습니다.[/red]")
        raise typer.Exit(code=1)

    loaded = load_catalog(catalog)
    subject_spec = loaded.get_subject(subject_id)
    body_spec = loaded.get_body(body_id)
    user_vars = parse_vars(var)

    context: dict[str, object] = {
        "channel_title": channel.title,
        "channel_url": channel.channel_url,
        "subscriber_count": channel.subscriber_count,
        "sender_name": settings.smtp_from_name,
        "sender_email": settings.smtp_from or settings.smtp_user,
        "brand_name": "",
        "pitch": "",
        "product_name": "",
        "offer": "",
        "deadline": "",
    }
    context.update(user_vars)

    # 계정 정보가 있으면 sender 기본값을 계정으로 맞춤
    account = None
    if account_id:
        account = load_accounts(accounts_file).get(account_id)
        context.setdefault("sender_name", account.from_name)
        context["sender_name"] = user_vars.get("sender_name", account.from_name)
        context["sender_email"] = user_vars.get("sender_email", account.from_email)

    try:
        subject = render_template(loaded.read_text(subject_spec), context)
        body = render_template(loaded.read_text(body_spec), context)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]템플릿 렌더 실패:[/red] {exc}")
        console.print(
            "필요한 공란을 --var key=value 로 채워 주세요. "
            f"제목 blanks={subject_spec.blanks}, 본문 blanks={body_spec.blanks}"
        )
        raise typer.Exit(code=1) from exc

    console.print(
        Panel(
            f"To: {channel.primary_email()}\n"
            f"Channel: {rich_escape(channel.title)}\n"
            f"Subject template: {subject_id}\n"
            f"Body template: {body_id}",
            title="초안 대상",
        )
    )
    console.rule("렌더된 초안")
    console.print(f"[bold]Subject:[/bold] {subject}")
    console.print(body)

    final_subject = subject
    final_body = body

    if review:
        api_key = settings.require_gemini_key()
        console.print(f"[cyan]Gemini 검수 중...[/cyan] model={settings.gemini_model}")
        reviewer = GeminiMailReviewer(api_key, model=settings.gemini_model)
        result = reviewer.review(subject, body)
        console.rule("검수 결과 (빨간=삭제, 초록=추가)")
        console.print(format_review_for_console(result), markup=True)
        if preview_html is None:
            preview_html = Path("output/mail_review_preview.html")
        preview_html.parent.mkdir(parents=True, exist_ok=True)
        preview_html.write_text(format_review_html(result), encoding="utf-8")
        console.print(f"[green]HTML 미리보기:[/green] {preview_html}")
        if apply_review:
            final_subject = result.revised_subject
            final_body = result.revised_body

    if save_draft is not None:
        save_draft.parent.mkdir(parents=True, exist_ok=True)
        save_draft.write_text(
            f"Subject: {final_subject}\n\n{final_body}\n",
            encoding="utf-8",
        )
        console.print(f"[green]초안 저장:[/green] {save_draft}")

    use_dry_run = settings.dry_run if dry_run is None else dry_run
    via_mode = via.strip().lower()
    if via_mode not in {"smtp", "mailsuite"}:
        console.print("[red]--via 는 smtp 또는 mailsuite 만 가능합니다.[/red]")
        raise typer.Exit(code=1)

    mode = "DRY-RUN" if use_dry_run else f"REAL ({via_mode})"
    console.print(f"[bold]발송 모드:[/bold] {mode}")
    if via_mode == "smtp" and account:
        console.print(
            f"[bold]계정:[/bold] {account.id} — {account.from_name} <{account.from_email}>"
        )
    elif via_mode == "smtp" and not use_dry_run:
        console.print("[yellow].env 기본 SMTP 계정으로 발송합니다.[/yellow]")
    elif via_mode == "mailsuite":
        from contact_creator.schedule_time import decide_send_schedule, format_schedule_ko
        from zoneinfo import ZoneInfo

        decision = decide_send_schedule(tz=ZoneInfo(settings.schedule_timezone))
        console.print(f"[bold]Mailsuite 일정:[/bold] {format_schedule_ko(decision)}")

    if not use_dry_run and not yes:
        prompt = (
            "Gmail 초안을 만들고 Mailsuite로 예약/발송할까요?"
            if via_mode == "mailsuite"
            else "이 내용으로 발송할까요?"
        )
        if not typer.confirm(prompt):
            console.print("취소되었습니다.")
            raise typer.Exit(code=0)

    if via_mode == "mailsuite":
        if use_dry_run:
            from contact_creator.schedule_time import (
                decide_send_schedule,
                format_schedule_ko,
            )
            from zoneinfo import ZoneInfo

            decision = decide_send_schedule(tz=ZoneInfo(settings.schedule_timezone))
            console.print(
                f"[green]DRY-RUN[/green] mailsuite 경로 — "
                f"{format_schedule_ko(decision)}"
            )
            return

        from contact_creator.push_gmail import push_to_gmail_mailsuite
        from contact_creator.schedule_time import format_schedule_ko

        try:
            pushed = push_to_gmail_mailsuite(
                to_email=channel.primary_email() or "",
                subject=final_subject,
                body=final_body,
                settings=settings,
                run_browser=browser,
                headed_fallback=headed_fallback,
            )
        except Exception as exc:  # noqa: BLE001
            console.print(f"[red]Mailsuite push 실패:[/red] {exc}")
            raise typer.Exit(code=1) from exc

        console.print(
            f"[green]Draft 생성[/green] {pushed.draft.open_url}\n"
            f"{format_schedule_ko(pushed.decision)}"
        )
        ok = False
        if pushed.schedule is not None:
            console.print(
                f"Mailsuite status={pushed.schedule.status} — {pushed.schedule.detail}"
            )
            ok = pushed.schedule.status in {"scheduled", "sent"}
            if not ok:
                console.print(Panel(pushed.manual_hint, title="수동 진행 가이드"))
        else:
            console.print(Panel(pushed.manual_hint, title="수동 진행 가이드"))

        if ok:
            store = CreatorStore(creators_file, creator_mails_file)
            stored_vars = {
                key: str(context.get(key, ""))
                for key in sorted(
                    set(user_vars) | set(subject_spec.blanks) | set(body_spec.blanks)
                )
            }
            creator, mail = store.record_sent_mail(
                channel,
                subject=final_subject,
                body_vars=stored_vars,
                subject_template=subject_id,
                body_template=body_id,
                account_id="gmail-mailsuite",
            )
            console.print(
                f"[green]크리에이터 저장:[/green] {creator.channel_title} "
                f"(send_count={creator.send_count}, mail_index={mail.index})"
            )
        return

    mailer = Mailer(settings)
    send_result = mailer.send_one(
        channel,
        subject=final_subject,
        body=final_body,
        dry_run=use_dry_run,
        account=account,
    )
    append_send_log(log_file, [send_result])
    console.print(
        f"[green]완료[/green] status={send_result.status} "
        f"to={send_result.email} detail={send_result.detail}"
    )

    if send_result.status == "sent":
        store = CreatorStore(creators_file, creator_mails_file)
        # 사용자 입력 var + 템플릿에 쓰인 주요 컨텍스트만 저장
        stored_vars = {
            key: str(context.get(key, ""))
            for key in sorted(
                set(user_vars)
                | set(subject_spec.blanks)
                | set(body_spec.blanks)
            )
        }
        creator, mail = store.record_sent_mail(
            channel,
            subject=final_subject,
            body_vars=stored_vars,
            subject_template=subject_id,
            body_template=body_id,
            account_id=account.id if account else "default",
        )
        console.print(
            f"[green]크리에이터 저장:[/green] {creator.channel_title} "
            f"(send_count={creator.send_count}, mail_index={mail.index}) → "
            f"{creators_file}"
        )


@app.command("list-creators")
def list_creators(
    creators_file: Path = typer.Option(Path("data/creators.csv"), "--creators"),
    creator_mails_file: Path = typer.Option(
        Path("data/creator_mails.csv"), "--creator-mails"
    ),
    email: Optional[str] = typer.Option(
        None, "--email", help="특정 이메일 크리에이터의 메일 이력까지 표시"
    ),
) -> None:
    """저장된 크리에이터 목록과 (선택) 메일 발송 이력을 보여줍니다."""
    store = CreatorStore(creators_file, creator_mails_file)
    creators = store.load_creators()
    if not creators:
        console.print("[yellow]저장된 크리에이터가 없습니다.[/yellow]")
        raise typer.Exit(code=0)

    table = Table(title=f"크리에이터 {len(creators)}명 — {creators_file}")
    table.add_column("채널명")
    table.add_column("이메일")
    table.add_column("발송수", justify="right")
    table.add_column("채널 URL")
    table.add_column("최근 업데이트")
    filtered = creators
    if email:
        filtered = [c for c in creators if c.email.lower() == email.lower()]
        if not filtered:
            console.print(f"[yellow]이메일 없음:[/yellow] {email}")
            raise typer.Exit(code=1)
    for creator in filtered:
        table.add_row(
            creator.channel_title,
            creator.email,
            str(creator.send_count),
            creator.channel_url,
            creator.updated_at or "-",
        )
    console.print(table)

    if email:
        mails = store.load_mails(email=email)
        mail_table = Table(title=f"메일 이력 — {email}")
        mail_table.add_column("#", justify="right")
        mail_table.add_column("발송시각")
        mail_table.add_column("제목")
        mail_table.add_column("body vars")
        mail_table.add_column("템플릿")
        for mail in mails:
            mail_table.add_row(
                str(mail.index),
                mail.sent_at,
                mail.subject[:40],
                json.dumps(mail.body_vars, ensure_ascii=False),
                f"{mail.subject_template}/{mail.body_template}",
            )
        console.print(mail_table)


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


@app.command("gmail-auth")
def gmail_auth(
    client_secrets: Optional[Path] = typer.Option(
        None, "--client-secrets", help="OAuth Desktop client JSON"
    ),
    token_path: Optional[Path] = typer.Option(
        None, "--token", help="저장할 token JSON 경로"
    ),
) -> None:
    """Gmail Draft API용 OAuth 로그인 (최초 1회)."""
    settings = get_settings()
    from contact_creator.gmail_drafts import GmailDraftClient

    secrets = client_secrets or Path(settings.gmail_client_secrets)
    token = token_path or Path(settings.gmail_token_path)
    client = GmailDraftClient(client_secrets=secrets, token_path=token)
    creds = client.authorize(open_browser=True)
    console.print(
        Panel(
            f"인증 완료\nclient_secrets={secrets}\ntoken={token}\n"
            f"valid={creds.valid}",
            title="Gmail OAuth",
        )
    )


@app.command("schedule-preview")
def schedule_preview(
    when: Optional[str] = typer.Option(
        None,
        "--when",
        help="기준 시각 ISO (예: 2026-08-04T16:00:00). 생략 시 지금",
    ),
) -> None:
    """Mailsuite 예약 시각 규칙을 미리봅니다."""
    from zoneinfo import ZoneInfo

    from contact_creator.schedule_time import decide_send_schedule, format_schedule_ko

    settings = get_settings()
    tz = ZoneInfo(settings.schedule_timezone)
    now = datetime.now(tz) if not when else datetime.fromisoformat(when)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    decision = decide_send_schedule(now, tz=tz)
    console.print(f"[bold]기준:[/bold] {now.isoformat()}")
    console.print(f"[bold]결정:[/bold] {format_schedule_ko(decision)}")
    if decision.send_at:
        console.print(f"[bold]예약:[/bold] {decision.send_at.isoformat()}")


@app.command("push-gmail")
def push_gmail(
    to_email: str = typer.Option(..., "--to", help="수신 메일"),
    subject: str = typer.Option(..., "--subject", help="제목"),
    body: str = typer.Option(..., "--body", help="본문 텍스트"),
    body_file: Optional[Path] = typer.Option(
        None, "--body-file", help="본문 파일 (지정 시 --body 대신 사용)"
    ),
    run_browser: bool = typer.Option(
        True,
        "--browser/--draft-only",
        help="Chrome+Mailsuite 자동화 / Draft만 생성",
    ),
    headed_fallback: bool = typer.Option(
        False,
        "--headed-fallback",
        help="CDP 실패 시 persistent Chrome 프로필로 시도",
    ),
    record_creator: bool = typer.Option(
        False, "--record-creator", help="creators.csv 에 기록"
    ),
    channel_title: str = typer.Option("", "--channel-title"),
    channel_id: str = typer.Option("", "--channel-id"),
    channel_url: str = typer.Option("", "--channel-url"),
) -> None:
    """Gmail 초안 생성 후 Mailsuite로 예약(또는 즉시 추적 발송)."""
    from contact_creator.push_gmail import push_to_gmail_mailsuite
    from contact_creator.schedule_time import format_schedule_ko

    settings = get_settings()
    text = body_file.read_text(encoding="utf-8") if body_file else body
    try:
        result = push_to_gmail_mailsuite(
            to_email=to_email,
            subject=subject,
            body=text,
            settings=settings,
            run_browser=run_browser,
            headed_fallback=headed_fallback,
        )
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]push-gmail 실패:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(
        Panel(
            f"To: {result.draft.to_email}\n"
            f"Subject: {result.draft.subject}\n"
            f"Draft ID: {result.draft.draft_id}\n"
            f"Open: {result.draft.open_url}\n"
            f"Schedule: {format_schedule_ko(result.decision)}",
            title="Gmail Draft",
        )
    )
    if result.schedule is not None:
        color = "green" if result.schedule.status in {"scheduled", "sent"} else "yellow"
        console.print(
            f"[{color}]Mailsuite: {result.schedule.status}[/{color}] — "
            f"{result.schedule.detail}"
        )
        if result.schedule.status == "failed":
            console.print(Panel(result.manual_hint, title="수동 진행 가이드"))
    else:
        console.print(Panel(result.manual_hint, title="수동 진행 가이드"))

    if record_creator and result.schedule and result.schedule.status in {
        "scheduled",
        "sent",
    }:
        from contact_creator.models import ChannelCandidate

        store = CreatorStore(Path("data/creators.csv"), Path("data/creator_mails.csv"))
        channel = ChannelCandidate(
            channel_id=channel_id or to_email,
            title=channel_title or to_email,
            channel_url=channel_url or "",
            emails=[to_email],
        )
        store.record_sent_mail(
            channel,
            subject=subject,
            body_vars={},
            subject_template="gmail-draft",
            body_template="mailsuite",
            account_id="gmail-mailsuite",
        )
        console.print("[green]크리에이터 이력에 기록했습니다.[/green]")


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
