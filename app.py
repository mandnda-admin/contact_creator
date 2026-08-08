"""Contact Creator Streamlit GUI.

Run:
  streamlit run app.py
"""

from __future__ import annotations

import html
import json
import re
import secrets
from pathlib import Path

import streamlit as st

# from contact_creator.accounts import load_accounts  # SMTP 경로 재활성화 시 사용
# from contact_creator.mailer import Mailer  # SMTP 직접 발송 비활성화
from contact_creator.channel_lookup import (
    classify_channel_query,
    is_youtube_resolvable_url,
)
from contact_creator.config import get_settings
from contact_creator.creator_store import CreatorStore
from contact_creator.filters import apply_content_filters
from contact_creator.models import (
    ChannelCandidate,
    ChannelContentMatch,
    ContentSearchFilters,
    VideoMatch,
)
from contact_creator.diff_utils import highlight_changes_red
from contact_creator.review import GeminiMailReviewer
from contact_creator.schedule_time import decide_send_schedule, format_schedule_ko
from contact_creator.summarizer import GeminiSummarizer, VideoSummaryRequest
from contact_creator.template_catalog import load_catalog, render_template
from contact_creator.youtube_client import YouTubeClient
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
CATALOG_PATH = ROOT / "templates" / "catalog.yaml"
# ACCOUNTS_PATH = ROOT / "accounts.yaml"  # SMTP 경로 재활성화 시 사용
CREATORS_PATH = ROOT / "data" / "creators.csv"
CREATOR_MAILS_PATH = ROOT / "data" / "creator_mails.csv"


def init_state() -> None:
    defaults = {
        "page": "search",
        "search_matches": [],
        "selected_video": None,
        "selected_channel": None,
        "summary_text": "",
        "summary_mode": "",
        "draft_subject": "",
        "draft_body": "",
        "reviewed_subject": "",
        "reviewed_body": "",
        "review_html": "",
        "compose_vars": {},
        "compose_subject_id": "",
        "compose_body_id": "",
        "compose_recipient_email": "",
        "compose_channel_title": "",
        "polish_field_html": {},  # field_key -> red highlight html (persists across edits)
        "last_send_status": "",
        "flow_source": "search",  # search | creators | compose_lookup
        "gui_authenticated": False,
        "compose_channel_query": "",
        "compose_channel_candidates": [],
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def require_gui_auth() -> bool:
    """GUI_PASSWORD 가 설정돼 있으면 세션당 비밀번호 입력을 요구한다.

    비어 있으면(로컬 개발) 통과. 팀 공유 시 .env 에 GUI_PASSWORD 를 넣는다.
    """
    password = (get_settings().gui_password or "").strip()
    if not password:
        return True
    if st.session_state.get("gui_authenticated"):
        return True

    st.title("Contact Creator")
    st.caption("팀 공유 GUI — 비밀번호를 입력하세요.")
    entered = st.text_input("비밀번호", type="password", key="gui_password_input")
    if st.button("입장", type="primary"):
        # compare_digest 는 길이 다르면 예외가 날 수 있어 먼저 길이 확인
        if len(entered) == len(password) and secrets.compare_digest(
            entered, password
        ):
            st.session_state.gui_authenticated = True
            st.rerun()
        st.error("비밀번호가 올바르지 않습니다.")
    return False


def get_youtube_client() -> YouTubeClient:
    settings = get_settings()
    return YouTubeClient(settings.require_youtube_key())


def video_label(match: ChannelContentMatch, video: VideoMatch) -> str:
    return (
        f"{match.channel.title} | {video.view_count:,}회 | "
        f"{video.title[:60]}"
    )


def _reset_compose_draft_state() -> None:
    st.session_state.draft_subject = ""
    st.session_state.draft_body = ""
    st.session_state.reviewed_subject = ""
    st.session_state.reviewed_body = ""
    st.session_state.review_html = ""
    st.session_state.polish_field_html = {}
    st.session_state.pop("_pending_polish", None)
    for key in list(st.session_state.keys()):
        key_str = str(key)
        if key_str.startswith("final_") or key_str.startswith("compose_var_"):
            del st.session_state[key]


def go_compose_from_search(match: ChannelContentMatch, video: VideoMatch) -> None:
    st.session_state.selected_channel = match.channel
    st.session_state.selected_video = video
    st.session_state.flow_source = "search"
    st.session_state.page = "compose"
    st.session_state.compose_recipient_email = match.channel.primary_email() or ""
    st.session_state.compose_channel_title = match.channel.title
    st.session_state.compose_vars = {}
    _reset_compose_draft_state()


def go_compose_from_creator(channel: ChannelCandidate) -> None:
    st.session_state.selected_channel = channel
    st.session_state.selected_video = None
    st.session_state.summary_text = ""
    st.session_state.flow_source = "creators"
    st.session_state.page = "compose"
    st.session_state.compose_recipient_email = channel.primary_email() or ""
    st.session_state.compose_channel_title = channel.title
    st.session_state.compose_vars = {}
    _reset_compose_draft_state()


def select_channel_on_compose(channel: ChannelCandidate) -> None:
    """메일 작성 페이지에서 채널 검색으로 대상을 확정한다."""
    st.session_state.selected_channel = channel
    st.session_state.selected_video = None
    st.session_state.summary_text = ""
    st.session_state.flow_source = "compose_lookup"
    st.session_state.compose_recipient_email = channel.primary_email() or ""
    st.session_state.compose_channel_title = channel.title
    st.session_state.compose_vars = {}
    st.session_state.compose_channel_candidates = []
    _reset_compose_draft_state()


def _channel_option_label(channel: ChannelCandidate) -> str:
    email = channel.primary_email() or "이메일 없음"
    return (
        f"{channel.title} | 구독자 {channel.subscriber_count:,} | {email}"
    )


def render_compose_channel_picker() -> None:
    """채널 미선택 시: 채널명/URL 검색 UI."""
    st.subheader("크리에이터 찾기")
    st.caption(
        "채널명 또는 유튜브 채널 URL을 입력해 검색한 뒤 메일 작성을 시작합니다. "
        "콘텐츠 검색·크리에이터 현황에서 넘어온 경우에도 여기서 다시 고를 수 있습니다."
    )

    st.text_input(
        "채널명/URL",
        key="compose_channel_query",
        placeholder="예: 채널명 또는 https://www.youtube.com/@handle",
        help="유튜브 채널/영상 URL이면 연결된 채널 정보를 가져와 메일 작성을 시작합니다.",
    )
    query_text = str(st.session_state.get("compose_channel_query") or "").strip()
    can_search = bool(query_text)
    query_kind = classify_channel_query(query_text).kind if can_search else ""

    if can_search and is_youtube_resolvable_url(query_text):
        if query_kind == "video_id":
            st.caption("유튜브 영상 URL로 인식됩니다. 해당 영상의 채널 정보를 조회합니다.")
        else:
            st.caption("유튜브 채널 URL로 인식됩니다. 해당 채널을 직접 조회합니다.")
    elif can_search and query_kind == "invalid_url":
        st.caption("유튜브 채널/영상 URL이 아닙니다. 올바른 유튜브 URL 또는 채널명을 입력하세요.")
    elif can_search:
        st.caption("텍스트로 채널을 검색합니다. 결과가 여러 개면 아래에서 선택하세요.")

    search_clicked = st.button(
        "검색",
        type="primary",
        disabled=not can_search,
    )

    if search_clicked:
        if query_kind == "invalid_url":
            st.error(
                "입력한 URL이 유튜브 채널과 연결되지 않습니다. "
                "채널 URL(@핸들, /channel/…) 또는 영상 URL을 입력하세요."
            )
            return
        try:
            client = get_youtube_client()
            with st.spinner("채널 정보 조회 중..."):
                found = client.lookup_channels(query_text, max_results=20)
            st.session_state.compose_channel_candidates = found
            if not found:
                if is_youtube_resolvable_url(query_text):
                    st.warning(
                        "해당 유튜브 URL에서 채널을 찾지 못했습니다. "
                        "URL이 올바른지 확인해 주세요."
                    )
                else:
                    st.warning("검색 결과가 없습니다. 다른 채널명/URL을 입력해 보세요.")
            elif len(found) == 1:
                select_channel_on_compose(found[0])
                st.success(f"채널 선택: {found[0].title}")
                st.rerun()
            else:
                st.success(f"채널 {len(found)}개를 찾았습니다. 아래에서 선택하세요.")
        except Exception as exc:  # noqa: BLE001
            st.error(f"채널 검색 실패: {exc}")
            return

    candidates: list[ChannelCandidate] = list(
        st.session_state.get("compose_channel_candidates") or []
    )
    if len(candidates) > 1:
        labels = [_channel_option_label(c) for c in candidates]
        choice = st.selectbox("채널 선택", labels, key="compose_channel_pick_label")
        picked = next(
            c for c, label in zip(candidates, labels, strict=True) if label == choice
        )
        st.markdown(f"**채널:** [{picked.title}]({picked.channel_url})")
        st.markdown(
            f"구독자 {picked.subscriber_count:,} · "
            f"이메일 `{picked.primary_email() or '없음'}`"
        )
        if st.button("이 채널로 메일 작성", type="primary"):
            select_channel_on_compose(picked)
            st.rerun()


def page_search() -> None:
    st.header("콘텐츠로 유튜버 검색")
    st.caption("키워드 · 최근 N일 · 조회수 · 구독자 조건으로 영상을 찾고 요약한 뒤 메일을 작성합니다.")

    with st.form("search_form"):
        col1, col2, col3 = st.columns(3)
        with col1:
            keyword = st.text_input("키워드", value="")
            days = st.number_input("최근 N일", min_value=1, value=3, step=1)
        with col2:
            min_views = st.number_input("최소 조회수", min_value=0, value=1000, step=1000)
            min_subs = st.number_input("최소 구독자", min_value=0, value=2000, step=1000)
        with col3:
            countries = st.text_input("국가 코드", value="KR")
            lang = st.text_input("언어", value="ko")
            allow_no_email = st.checkbox("이메일 없는 채널 포함", value=True)
        max_videos = st.slider("후보 영상 수", 10, 50, 30)
        submitted = st.form_submit_button("검색", type="primary")

    if submitted:
        if not keyword.strip():
            st.error("키워드를 입력하세요.")
            return
        try:
            client = get_youtube_client()
            filters = ContentSearchFilters(
                query=keyword.strip(),
                content_keywords=[k.strip() for k in keyword.split(",") if k.strip()],
                days=int(days),
                months=3,
                min_video_views=int(min_views),
                max_videos=int(max_videos),
                min_subscribers=int(min_subs),
                countries=[c.strip() for c in countries.split(",") if c.strip()],
                relevance_language=lang or None,
                region_code=(countries.split(",")[0].strip() if countries else None),
                require_email=not allow_no_email,
            )
            with st.spinner("YouTube 검색 중..."):
                raw = client.search_content(filters)
                matched = apply_content_filters(raw, filters)
            st.session_state.search_matches = matched
            st.success(f"채널 {len(matched)}개 / 영상 {sum(len(m.videos) for m in matched)}개")
        except Exception as exc:  # noqa: BLE001
            st.error(f"검색 실패: {exc}")
            return

    matches: list[ChannelContentMatch] = st.session_state.search_matches
    if not matches:
        st.info("검색을 실행하면 결과가 여기에 표시됩니다.")
        return

    options: list[tuple[str, ChannelContentMatch, VideoMatch]] = []
    for match in matches:
        for video in match.videos:
            options.append((video_label(match, video), match, video))

    labels = [item[0] for item in options]
    choice = st.selectbox("콘텐츠 선택", labels, index=0)
    selected = next(item for item in options if item[0] == choice)
    _, match, video = selected

    st.markdown(f"**채널:** [{match.channel.title}]({match.channel.channel_url})")
    st.markdown(
        f"구독자 {match.channel.subscriber_count:,} · "
        f"이메일 `{match.channel.primary_email() or '없음'}`"
    )
    st.markdown(f"**영상:** [{video.title}]({video.video_url})")
    st.caption(f"조회수 {video.view_count:,} · 게시일 {video.published_at[:10]}")

    c1, c2 = st.columns(2)
    with c1:
        if st.button("Gemini 영상 요약", type="primary"):
            try:
                settings = get_settings()
                summarizer = GeminiSummarizer(
                    settings.require_gemini_key(), model=settings.gemini_model
                )
                with st.spinner("Gemini 요약 중..."):
                    result = summarizer.summarize(
                        VideoSummaryRequest(
                            video_url=video.video_url,
                            title=video.title,
                            description=video.description,
                            channel_title=match.channel.title,
                        ),
                        prefer_video=True,
                    )
                st.session_state.summary_text = result.summary
                st.session_state.summary_mode = result.mode
                st.session_state.selected_channel = match.channel
                st.session_state.selected_video = video
            except Exception as exc:  # noqa: BLE001
                st.error(f"요약 실패: {exc}")
    with c2:
        # 이메일이 없어도 작성 화면에서 직접 입력 가능
        if st.button("메일 작성하기"):
            go_compose_from_search(match, video)
            st.rerun()

    if st.session_state.summary_text and st.session_state.selected_video == video:
        st.subheader(f"요약 ({st.session_state.summary_mode})")
        st.markdown(st.session_state.summary_text)


def _growing_area_height(text: str, *, min_height: int = 68, max_height: int = 360) -> int:
    """한 줄 기본, 내용이 늘면 아래로 확장되는 textarea 높이."""
    content = text or ""
    newline_lines = content.count("\n") + 1
    wrap_lines = max(1, (len(content) + 48) // 49)
    line_count = max(newline_lines, wrap_lines, 1)
    return min(max_height, max(min_height, 40 + line_count * 28))


_VAR_TOKEN_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")


def _split_template_segments(template_text: str) -> list[tuple[str, str]]:
    """템플릿을 (text|var, value) 세그먼트로 나눈다."""
    segments: list[tuple[str, str]] = []
    cursor = 0
    for match in _VAR_TOKEN_RE.finditer(template_text):
        if match.start() > cursor:
            segments.append(("text", template_text[cursor : match.start()]))
        segments.append(("var", match.group(1)))
        cursor = match.end()
    if cursor < len(template_text):
        segments.append(("text", template_text[cursor:]))
    return segments


def _polish_html_block(field_key: str) -> None:
    """다듬기로 저장된 붉은색 하이라이트를 표시한다. 이후 편집해도 유지된다."""
    polish_map: dict = st.session_state.get("polish_field_html") or {}
    marked = polish_map.get(field_key)
    if not marked:
        return
    st.markdown(
        f"<div style='white-space:pre-wrap;line-height:1.5;margin:0.1rem 0 0.55rem;"
        f"padding:0.45rem 0.65rem;border-left:3px solid #f87171;"
        f"background:#111827;color:#e5e7eb;border-radius:6px;"
        f"font-size:0.92rem;'>{marked}</div>",
        unsafe_allow_html=True,
    )


def _var_widget_key(var_name: str) -> str:
    return f"compose_var_{var_name}"


def _render_inline_template(
    *,
    title: str,
    template_text: str,
    blank_keys: set[str],
    context: dict[str, object],
    collected_vars: dict[str, str],
) -> None:
    """미리보기 본문 안에 공란 edit box를 인라인으로 배치한다."""
    st.markdown(f"**{title}**")
    with st.container(border=True):
        for _index, (kind, value) in enumerate(_split_template_segments(template_text)):
            if kind == "text":
                if not value:
                    continue
                st.markdown(
                    f"<div style='white-space:pre-wrap;line-height:1.55;"
                    f"color:#1f2937;margin:0.15rem 0;'>{html.escape(value)}</div>",
                    unsafe_allow_html=True,
                )
                continue

            var_name = value
            if var_name in blank_keys:
                widget_key = _var_widget_key(var_name)
                if widget_key not in st.session_state:
                    st.session_state[widget_key] = st.session_state.compose_vars.get(
                        var_name, ""
                    )
                current = str(st.session_state.get(widget_key, ""))
                st.text_area(
                    f"✎ {var_name}",
                    key=widget_key,
                    height=_growing_area_height(current),
                    placeholder=f"{var_name} 입력",
                    label_visibility="collapsed",
                    help=f"공란: {var_name}",
                )
                collected_vars[var_name] = str(st.session_state.get(widget_key, ""))
                _polish_html_block(var_name)
            else:
                filled = str(context.get(var_name, ""))
                st.markdown(
                    f"<div style='white-space:pre-wrap;line-height:1.55;"
                    f"font-weight:600;color:#111827;margin:0.15rem 0;'>"
                    f"{html.escape(filled)}</div>",
                    unsafe_allow_html=True,
                )


def _apply_pending_polish() -> None:
    """위젯 생성 전에 다듬기 결과(공란 값)를 session_state에 반영한다."""
    pending = st.session_state.pop("_pending_polish", None)
    if not pending:
        return
    for var_name, value in (pending.get("vars") or {}).items():
        st.session_state[_var_widget_key(var_name)] = value
        st.session_state.compose_vars[var_name] = value
    if "polish_field_html" in pending:
        st.session_state.polish_field_html = pending["polish_field_html"]
    st.session_state._polish_flash = True


def page_compose() -> None:
    st.header("메일 작성 · 검토 · 발송")
    _apply_pending_polish()
    if st.session_state.pop("_polish_flash", False):
        st.success("다듬기 완료. 변경된 공란은 붉은색으로 표시됩니다.")

    channel: ChannelCandidate | None = st.session_state.selected_channel
    if channel is None:
        render_compose_channel_picker()
        return

    video: VideoMatch | None = st.session_state.selected_video
    if video:
        st.markdown(f"**관련 영상:** [{video.title}]({video.video_url})")
    if st.session_state.summary_text:
        with st.expander("영상 요약 다시 보기"):
            st.markdown(st.session_state.summary_text)

    change_cols = st.columns([3, 1])
    with change_cols[0]:
        st.caption(
            f"선택된 채널: [{channel.title}]({channel.channel_url}) · "
            f"구독자 {channel.subscriber_count:,}"
        )
    with change_cols[1]:
        if st.button("채널 다시 찾기", use_container_width=True):
            st.session_state.selected_channel = None
            st.session_state.selected_video = None
            st.session_state.summary_text = ""
            st.session_state.compose_channel_candidates = []
            st.session_state.compose_channel_query = ""
            _reset_compose_draft_state()
            st.rerun()

    st.subheader("수신 정보")
    st.caption("검색 결과에서 가져온 기본값을 그대로 쓰거나, 직접 수정할 수 있습니다.")
    ec1, ec2 = st.columns(2)
    with ec1:
        st.text_input(
            "수신 메일",
            key="compose_recipient_email",
            placeholder="creator@example.com",
            help="기본값은 채널에서 추출된 메일 주소입니다.",
        )
    with ec2:
        st.text_input(
            "채널명",
            key="compose_channel_title",
            placeholder="채널명",
            help="기본값은 조회된 채널명입니다.",
        )

    catalog = load_catalog(CATALOG_PATH)
    subject_options = {f"{s.name} ({s.id})": s for s in catalog.subjects}
    body_options = {f"{b.name} ({b.id})": b for b in catalog.bodies}

    sc1, sc2 = st.columns(2)
    with sc1:
        subject_label = st.selectbox("제목 템플릿", list(subject_options.keys()))
        subject_spec = subject_options[subject_label]
    with sc2:
        body_label = st.selectbox("본문 템플릿", list(body_options.keys()))
        body_spec = body_options[body_label]

    blank_keys = set(subject_spec.blanks) | set(body_spec.blanks)
    settings = get_settings()
    channel_title = str(st.session_state.get("compose_channel_title") or channel.title)
    context: dict[str, object] = {
        "channel_title": channel_title,
        "channel_url": channel.channel_url,
        "subscriber_count": channel.subscriber_count,
        "sender_name": settings.smtp_from_name,
        "sender_email": settings.smtp_from or settings.smtp_user,
    }

    subject_tpl = catalog.read_text(subject_spec)
    body_tpl = catalog.read_text(body_spec)
    vars_input: dict[str, str] = {}

    st.subheader("메일 제목 및 내용 입력")
    st.caption(
        "템플릿 안에 공란(var) 입력란이 표시됩니다. "
        "「다듬기」는 사용자가 입력한 공란만 교정하며, 변경된 구간은 붉은색으로 표시됩니다."
    )

    _render_inline_template(
        title="제목",
        template_text=subject_tpl,
        blank_keys=blank_keys,
        context=context,
        collected_vars=vars_input,
    )
    st.markdown("")
    _render_inline_template(
        title="본문",
        template_text=body_tpl,
        blank_keys=blank_keys,
        context=context,
        collected_vars=vars_input,
    )

    context.update(vars_input)
    st.session_state.compose_vars = dict(vars_input)
    st.session_state.compose_subject_id = subject_spec.id
    st.session_state.compose_body_id = body_spec.id

    missing = [k for k in sorted(blank_keys) if not str(vars_input.get(k, "")).strip()]
    if missing:
        st.warning("아직 비어 있는 공란: " + ", ".join(missing))
    elif blank_keys:
        st.success("모든 공란이 입력되었습니다.")

    try:
        rendered_subject = render_template(subject_tpl, context)
        rendered_body = render_template(body_tpl, context)
    except Exception as exc:  # noqa: BLE001
        st.error(f"템플릿 렌더 실패: {exc}")
        return

    st.divider()
    st.subheader("다듬기 · 발송")

    # 기본 발송 경로: Gmail Draft + Mailsuite
    # SMTP 직접 발송은 당분간 비활성화
    # send_via = st.radio(... smtp ...)

    decision = decide_send_schedule(tz=ZoneInfo(settings.schedule_timezone))
    st.info(f"예약 규칙: {format_schedule_ko(decision)}")
    st.caption(
        "Gmail Draft를 만든 뒤, 로컬 Chrome의 MailSuite로 예약/발송합니다. "
        "① Chrome 모두 종료 → ② Chrome디버그.bat (MailSuite : detected 확인) → "
        "③ 열린 Gmail에 MailSuite 아이콘 확인 → ④ 자동화 ON 후 발송."
    )
    # Cloud Agent 등에서는 기본 OFF, 개인 PC Streamlit은 기본 ON
    _default_browser = True
    try:
        import os

        if os.environ.get("CURSOR_AGENT") or os.environ.get("CI"):
            _default_browser = False
    except Exception:  # noqa: BLE001
        _default_browser = True
    run_browser = st.checkbox(
        "Chrome 자동화로 Mailsuite 예약까지 실행 (로컬 Streamlit에서만 가능)",
        value=_default_browser,
        help=(
            "로컬에서 streamlit/시작_GUI 를 실행하고 Chrome디버그.bat 으로 "
            "Chrome(9222)을 켠 뒤 사용하세요. Cloud Agent에서는 끄세요."
        ),
    )
    headed_fallback = False
    if run_browser:
        headed_fallback = st.checkbox(
            "CDP 실패 시 headed Chrome fallback",
            value=False,
        )

    recipient_preview = str(
        st.session_state.get("compose_recipient_email") or ""
    ).strip()
    creator_store = CreatorStore(CREATORS_PATH, CREATOR_MAILS_PATH)
    opted_out = bool(
        recipient_preview and creator_store.is_opted_out(recipient_preview)
    )
    send_label = "참여 거부 크리에이터" if opted_out else "Gmail로 보내기"

    action_cols = st.columns([1, 1, 3])
    with action_cols[0]:
        polish_clicked = st.button(
            "다듬기",
            use_container_width=True,
            help="사용자가 입력한 공란 텍스트만 LLM이 검수해 오타·문맥을 자동 수정합니다.",
        )
    with action_cols[1]:
        send_clicked = st.button(
            send_label,
            type="primary",
            use_container_width=True,
            disabled=bool(missing) or opted_out,
        )
    if opted_out:
        st.warning(
            "이 수신 메일은 참여 거부로 표시되어 발송할 수 없습니다. "
            "크리에이터 현황에서 체크를 해제한 뒤 다시 시도하세요."
        )

    if polish_clicked:
        filled_vars = {
            key: value
            for key, value in vars_input.items()
            if str(value).strip()
        }
        if not filled_vars:
            st.warning("다듬을 공란 입력이 없습니다. 공란을 입력한 뒤 다시 시도하세요.")
        else:
            try:
                reviewer = GeminiMailReviewer(
                    settings.require_gemini_key(), model=settings.gemini_model
                )
                with st.spinner("Gemini가 공란 입력을 다듬는 중..."):
                    revised_vars = reviewer.polish_blanks(filled_vars)

                next_polish: dict[str, str] = {
                    key: value
                    for key, value in (
                        st.session_state.get("polish_field_html") or {}
                    ).items()
                    if not str(key).startswith("__")
                    and key != "channel_title"
                }
                pending_vars: dict[str, str] = {}

                for var_name, old_value in filled_vars.items():
                    new_value = revised_vars.get(var_name, old_value)
                    if new_value != old_value:
                        next_polish[var_name] = highlight_changes_red(
                            old_value, new_value
                        )
                        pending_vars[var_name] = new_value

                st.session_state._pending_polish = {
                    "vars": pending_vars,
                    "polish_field_html": next_polish,
                }
                if not pending_vars:
                    st.info("수정할 내용이 없습니다. 공란 입력이 이미 자연스럽습니다.")
                else:
                    st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"다듬기 실패: {exc}")

    if send_clicked:
        recipient = str(st.session_state.get("compose_recipient_email") or "").strip()
        if not recipient:
            st.error("수신 메일을 입력하세요.")
            return
        if CreatorStore(CREATORS_PATH, CREATOR_MAILS_PATH).is_opted_out(recipient):
            st.error(
                f"참여 거부 크리에이터에게는 메일을 발송할 수 없습니다: {recipient}"
            )
            return

        send_channel = channel.model_copy(
            update={
                "title": channel_title,
                "emails": [recipient],
            }
        )

        # --- Mailsuite 발송 (default) ---
        try:
            from contact_creator.push_gmail import push_to_gmail_mailsuite

            with st.spinner("Gmail 초안 생성 및 Mailsuite 처리 중..."):
                pushed = push_to_gmail_mailsuite(
                    to_email=recipient,
                    subject=rendered_subject,
                    body=rendered_body,
                    settings=settings,
                    run_browser=run_browser,
                    headed_fallback=headed_fallback,
                )
            st.success("Gmail 초안이 생성되었습니다.")
            st.markdown(f"[초안 열기 (로컬 Chrome)]({pushed.draft.open_url})")
            st.caption(format_schedule_ko(pushed.decision))
            ok = False
            if pushed.schedule is not None:
                if pushed.schedule.status in {"scheduled", "sent"}:
                    st.success(
                        f"Mailsuite {pushed.schedule.status}: {pushed.schedule.detail}"
                    )
                    ok = True
                else:
                    st.warning(
                        "Chrome 자동화는 실패했지만 초안은 이미 만들어졌습니다. "
                        "아래 링크로 로컬 Chrome에서 열어 MailSuite로 예약하세요."
                    )
                    st.code(pushed.manual_hint)
            else:
                st.info(
                    "로컬 Chrome에서 초안을 연 뒤 "
                    "Send ▼ → Mailsuite schedule send 로 예약하세요."
                )
                st.code(pushed.manual_hint)

            # Draft 생성만으로도 발송 준비 완료로 간주해 이력 저장
            if ok or not run_browser or (
                pushed.schedule is not None and pushed.schedule.status == "failed"
            ):
                store = CreatorStore(CREATORS_PATH, CREATOR_MAILS_PATH)
                stored_vars = {
                    key: str(context.get(key, ""))
                    for key in sorted(
                        set(vars_input)
                        | set(subject_spec.blanks)
                        | set(body_spec.blanks)
                    )
                }
                status_label = (
                    pushed.schedule.status
                    if pushed.schedule and pushed.schedule.status in {"scheduled", "sent"}
                    else "draft"
                )
                creator, mail = store.record_sent_mail(
                    send_channel,
                    subject=rendered_subject,
                    body_vars=stored_vars,
                    subject_template=subject_spec.id,
                    body_template=body_spec.id,
                    account_id="gmail-mailsuite",
                )
                st.session_state.last_send_status = status_label
                st.success(
                    f"크리에이터 저장 "
                    f"(send_count={creator.send_count}, mail_index={mail.index})"
                )
                if ok:
                    st.session_state.page = "creators"
                    st.rerun()
        except Exception as exc:  # noqa: BLE001
            from contact_creator.gmail_drafts import ManualAuthRequired

            if isinstance(exc, ManualAuthRequired):
                st.error(
                    "Gmail 인증이 필요합니다. "
                    "개인 PC에서는 `Gmail인증.bat`(또는 `./scripts/gmail-auth.sh`)을 "
                    "먼저 실행해 브라우저에서 로그인해 주세요."
                )
                st.markdown(f"[Google 로그인 열기]({exc.auth_url})")
                st.code(
                    "Windows: Gmail인증.bat\n"
                    "Mac/Linux: ./scripts/gmail-auth.sh\n"
                    "수동 완료: contact-creator gmail-auth --code <코드>"
                )
            else:
                st.error(f"Gmail/Mailsuite 처리 실패: {exc}")

        # --- SMTP 직접 발송 (비활성화) ---
        # try:
        #     mailer = Mailer(settings)
        #     result = mailer.send_one(
        #         send_channel,
        #         subject=rendered_subject,
        #         body=rendered_body,
        #         dry_run=dry_run,
        #         account=account,
        #     )
        #     ...
        # except Exception as exc:
        #     st.error(f"발송 실패: {exc}")


def page_creators() -> None:
    st.header("크리에이터 발송 현황")
    st.caption(
        "발송된 크리에이터를 선택해 추가 메일 작성·삭제하거나, Notion DB로 동기화할 수 있습니다."
    )

    store = CreatorStore(CREATORS_PATH, CREATOR_MAILS_PATH)
    creators = store.load_creators()

    sync_col, _ = st.columns([1, 3])
    with sync_col:
        sync_clicked = st.button("Notion에 동기화", use_container_width=True)

    if sync_clicked:
        try:
            from contact_creator.notion_sync import CreatorNotionSync

            settings = get_settings()
            syncer = CreatorNotionSync(
                token=settings.require_notion_token(),
                page_id=settings.notion_creators_page_id,
                database_id=settings.notion_creators_database_id or None,
            )
            with st.spinner("Notion DB에 발송 현황을 올리는 중..."):
                result = syncer.sync_creators(store)
            st.success(
                f"Notion 동기화 완료 — 생성 {result.created} / 갱신 {result.updated} "
                f"/ 보관 {result.archived}"
            )
            if result.page_url:
                st.markdown(f"[Notion DB 열기]({result.page_url})")
        except Exception as exc:  # noqa: BLE001
            st.error(f"Notion 동기화 실패: {exc}")

    if not creators:
        st.info("아직 저장된 크리에이터가 없습니다. 메일 발송 후 여기에 나타납니다.")
        return

    st.subheader("레코드")
    header = st.columns([2.2, 2.4, 0.7, 1.0, 2.2, 1.8])
    header[0].markdown("**채널명**")
    header[1].markdown("**이메일**")
    header[2].markdown("**발송수**")
    header[3].markdown("**참여 거부**")
    header[4].markdown("**채널 URL**")
    header[5].markdown("**업데이트**")

    opt_out_changed = False
    for c in creators:
        cols = st.columns([2.2, 2.4, 0.7, 1.0, 2.2, 1.8])
        cols[0].write(c.channel_title or "-")
        cols[1].write(c.email)
        cols[2].write(str(c.send_count))
        new_opt_out = cols[3].checkbox(
            "참여 거부",
            value=bool(c.opt_out),
            key=f"creator_opt_out_{c.email}",
            label_visibility="collapsed",
        )
        if c.channel_url:
            cols[4].markdown(f"[링크]({c.channel_url})")
        else:
            cols[4].write("-")
        cols[5].caption(c.updated_at or "-")
        if bool(new_opt_out) != bool(c.opt_out):
            store.set_opt_out(c.email, bool(new_opt_out))
            opt_out_changed = True
    if opt_out_changed:
        st.rerun()

    st.subheader("레코드 삭제")
    delete_labels = {
        f"{c.channel_title} <{c.email}> (발송 {c.send_count})": c.email
        for c in creators
    }
    selected_delete = st.multiselect(
        "삭제할 크리에이터 선택",
        options=list(delete_labels.keys()),
        help="선택한 크리에이터와 해당 메일 이력이 CSV에서 삭제됩니다.",
    )
    if st.button("선택 항목 삭제", type="secondary", disabled=not selected_delete):
        emails = [delete_labels[label] for label in selected_delete]
        removed = store.delete_creators(emails)
        st.success(f"{removed}개 크리에이터 레코드를 삭제했습니다.")
        st.rerun()

    st.divider()
    labels = [f"{c.channel_title} <{c.email}> (발송 {c.send_count})" for c in creators]
    picked = st.selectbox("크리에이터 선택", labels)
    creator = creators[labels.index(picked)]

    st.markdown(f"**채널:** [{creator.channel_title}]({creator.channel_url})")
    st.markdown(f"**이메일:** `{creator.email}` · 발송수 **{creator.send_count}**")
    if creator.opt_out:
        st.warning("참여 거부된 크리에이터입니다. 메일 발송이 차단됩니다.")

    mails = store.load_mails(email=creator.email)
    if mails:
        st.subheader("메일 이력")
        st.dataframe(
            [
                {
                    "index": m.index,
                    "발송시각": m.sent_at,
                    "제목": m.subject,
                    "body_vars": json.dumps(m.body_vars, ensure_ascii=False),
                    "템플릿": f"{m.subject_template}/{m.body_template}",
                }
                for m in mails
            ],
            use_container_width=True,
            hide_index=True,
        )

    compose_disabled = bool(creator.opt_out)
    if st.button(
        "참여 거부 크리에이터" if compose_disabled else "이 크리에이터에게 메일 작성",
        type="primary",
        disabled=compose_disabled,
    ):
        channel = ChannelCandidate(
            channel_id=creator.channel_id,
            title=creator.channel_title,
            channel_url=creator.channel_url,
            emails=[creator.email],
        )
        go_compose_from_creator(channel)
        st.rerun()


def main() -> None:
    st.set_page_config(
        page_title="Contact Creator",
        page_icon="📬",
        layout="wide",
    )
    init_state()
    if not require_gui_auth():
        return

    settings = get_settings()
    password_enabled = bool((settings.gui_password or "").strip())

    st.sidebar.title("Contact Creator")
    st.sidebar.caption("유튜버 검색 · 요약 · 메일 발송")
    if password_enabled:
        st.sidebar.caption("공유 모드 · 공용 Gmail/데이터")
    nav = st.sidebar.radio(
        "메뉴",
        options=["search", "compose", "creators"],
        format_func=lambda x: {
            "search": "1) 콘텐츠 검색",
            "compose": "2) 메일 작성/발송",
            "creators": "3) 크리에이터 현황",
        }[x],
        index=["search", "compose", "creators"].index(st.session_state.page)
        if st.session_state.page in {"search", "compose", "creators"}
        else 0,
    )
    if nav != st.session_state.page:
        st.session_state.page = nav

    st.sidebar.divider()
    st.sidebar.markdown("`.env` · `accounts.yaml` 필요")
    if st.session_state.last_send_status:
        st.sidebar.caption(f"최근 발송: {st.session_state.last_send_status}")
    if password_enabled and st.sidebar.button("로그아웃"):
        st.session_state.gui_authenticated = False
        st.rerun()

    if st.session_state.page == "search":
        page_search()
    elif st.session_state.page == "compose":
        page_compose()
    else:
        page_creators()


if __name__ == "__main__":
    main()