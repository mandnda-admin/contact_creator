"""Contact Creator Streamlit GUI.

Run:
  streamlit run app.py
"""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from contact_creator.accounts import load_accounts
from contact_creator.config import get_settings
from contact_creator.creator_store import CreatorStore
from contact_creator.filters import apply_content_filters
from contact_creator.mailer import Mailer
from contact_creator.models import (
    ChannelCandidate,
    ChannelContentMatch,
    ContentSearchFilters,
    VideoMatch,
)
from contact_creator.review import GeminiMailReviewer, format_review_html
from contact_creator.summarizer import GeminiSummarizer, VideoSummaryRequest
from contact_creator.template_catalog import load_catalog, render_template
from contact_creator.youtube_client import YouTubeClient

ROOT = Path(__file__).resolve().parent
CATALOG_PATH = ROOT / "templates" / "catalog.yaml"
ACCOUNTS_PATH = ROOT / "accounts.yaml"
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
        "last_send_status": "",
        "flow_source": "search",  # search | creators
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def get_youtube_client() -> YouTubeClient:
    settings = get_settings()
    return YouTubeClient(settings.require_youtube_key())


def video_label(match: ChannelContentMatch, video: VideoMatch) -> str:
    return (
        f"{match.channel.title} | {video.view_count:,}회 | "
        f"{video.title[:60]}"
    )


def go_compose_from_search(match: ChannelContentMatch, video: VideoMatch) -> None:
    st.session_state.selected_channel = match.channel
    st.session_state.selected_video = video
    st.session_state.flow_source = "search"
    st.session_state.page = "compose"
    st.session_state.draft_subject = ""
    st.session_state.draft_body = ""
    st.session_state.reviewed_subject = ""
    st.session_state.reviewed_body = ""
    st.session_state.review_html = ""


def go_compose_from_creator(channel: ChannelCandidate) -> None:
    st.session_state.selected_channel = channel
    st.session_state.selected_video = None
    st.session_state.summary_text = ""
    st.session_state.flow_source = "creators"
    st.session_state.page = "compose"
    st.session_state.draft_subject = ""
    st.session_state.draft_body = ""
    st.session_state.reviewed_subject = ""
    st.session_state.reviewed_body = ""
    st.session_state.review_html = ""


def page_search() -> None:
    st.header("콘텐츠로 유튜버 검색")
    st.caption("키워드 · 최근 N일 · 조회수 · 구독자 조건으로 영상을 찾고 요약한 뒤 메일을 작성합니다.")

    with st.form("search_form"):
        col1, col2, col3 = st.columns(3)
        with col1:
            keyword = st.text_input("키워드", value="스파이더맨")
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
        can_mail = bool(match.channel.primary_email())
        if st.button("메일 작성하기", disabled=not can_mail):
            if not can_mail:
                st.warning("이메일이 없는 채널입니다.")
            else:
                go_compose_from_search(match, video)
                st.rerun()

    if st.session_state.summary_text and st.session_state.selected_video == video:
        st.subheader(f"요약 ({st.session_state.summary_mode})")
        st.markdown(st.session_state.summary_text)


def page_compose() -> None:
    st.header("메일 작성 · 검토 · 발송")
    channel: ChannelCandidate | None = st.session_state.selected_channel
    if channel is None:
        st.warning("먼저 콘텐츠 또는 크리에이터를 선택하세요.")
        if st.button("검색으로 이동"):
            st.session_state.page = "search"
            st.rerun()
        return

    video: VideoMatch | None = st.session_state.selected_video
    st.markdown(f"**수신:** `{channel.primary_email()}` · **채널:** {channel.title}")
    if video:
        st.markdown(f"**관련 영상:** [{video.title}]({video.video_url})")
    if st.session_state.summary_text:
        with st.expander("영상 요약 다시 보기"):
            st.markdown(st.session_state.summary_text)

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

    blank_keys = sorted(set(subject_spec.blanks) | set(body_spec.blanks))
    st.subheader("공란(var) 입력")
    vars_input: dict[str, str] = {}
    if not blank_keys:
        st.caption("이 템플릿에는 추가 공란이 없습니다. (채널명은 자동 삽입)")
    for key in blank_keys:
        default = st.session_state.compose_vars.get(key, "")
        vars_input[key] = st.text_input(key, value=default, key=f"var_{key}")

    settings = get_settings()
    context: dict[str, object] = {
        "channel_title": channel.title,
        "channel_url": channel.channel_url,
        "subscriber_count": channel.subscriber_count,
        "sender_name": settings.smtp_from_name,
        "sender_email": settings.smtp_from or settings.smtp_user,
    }
    context.update(vars_input)

    if st.button("초안 생성", type="primary"):
        try:
            subject = render_template(catalog.read_text(subject_spec), context)
            body = render_template(catalog.read_text(body_spec), context)
            st.session_state.draft_subject = subject
            st.session_state.draft_body = body
            st.session_state.compose_vars = vars_input
            st.session_state.compose_subject_id = subject_spec.id
            st.session_state.compose_body_id = body_spec.id
            st.session_state.reviewed_subject = subject
            st.session_state.reviewed_body = body
            st.session_state.review_html = ""
            st.success("초안이 생성되었습니다.")
        except Exception as exc:  # noqa: BLE001
            st.error(f"템플릿 렌더 실패: {exc}")

    if st.session_state.draft_subject:
        st.subheader("초안")
        st.text_input("제목(초안)", value=st.session_state.draft_subject, disabled=True)
        st.text_area("본문(초안)", value=st.session_state.draft_body, height=220, disabled=True)

        if st.button("검토하기"):
            try:
                reviewer = GeminiMailReviewer(
                    settings.require_gemini_key(), model=settings.gemini_model
                )
                with st.spinner("Gemini 검수 중..."):
                    result = reviewer.review(
                        st.session_state.draft_subject,
                        st.session_state.draft_body,
                    )
                st.session_state.reviewed_subject = result.revised_subject
                st.session_state.reviewed_body = result.revised_body
                st.session_state.review_html = format_review_html(result)
                st.session_state["final_subject_input"] = result.revised_subject
                st.session_state["final_body_input"] = result.revised_body
                st.success("검수 완료. 아래에서 수정본을 확인하고 편집할 수 있습니다.")
            except Exception as exc:  # noqa: BLE001
                st.error(f"검수 실패: {exc}")

        if st.session_state.review_html:
            st.subheader("검수 하이라이트")
            st.components.v1.html(st.session_state.review_html, height=420, scrolling=True)

        st.subheader("최종 수정본 (발송 전 편집 가능)")
        final_subject = st.text_input(
            "최종 제목",
            value=st.session_state.reviewed_subject or st.session_state.draft_subject,
            key="final_subject_input",
        )
        final_body = st.text_area(
            "최종 본문",
            value=st.session_state.reviewed_body or st.session_state.draft_body,
            height=260,
            key="final_body_input",
        )

        st.subheader("발송")
        account_id = None
        account = None
        if ACCOUNTS_PATH.exists():
            book = load_accounts(ACCOUNTS_PATH)
            account_labels = {
                f"{a.label or a.id} <{a.from_email}>": a for a in book.accounts
            }
            picked = st.selectbox("발송 계정", list(account_labels.keys()))
            account = account_labels[picked]
            account_id = account.id
        else:
            st.warning("accounts.yaml 이 없습니다. .env 기본 SMTP로 발송을 시도합니다.")

        dry_run = st.checkbox("Dry-run (실제 발송 안 함)", value=False)
        if st.button("발송", type="primary"):
            try:
                mailer = Mailer(settings)
                result = mailer.send_one(
                    channel,
                    subject=final_subject,
                    body=final_body,
                    dry_run=dry_run,
                    account=account,
                )
                st.session_state.last_send_status = result.status
                if result.status == "sent":
                    store = CreatorStore(CREATORS_PATH, CREATOR_MAILS_PATH)
                    stored_vars = {
                        key: str(context.get(key, ""))
                        for key in sorted(
                            set(vars_input)
                            | set(subject_spec.blanks)
                            | set(body_spec.blanks)
                        )
                    }
                    creator, mail = store.record_sent_mail(
                        channel,
                        subject=final_subject,
                        body_vars=stored_vars,
                        subject_template=st.session_state.compose_subject_id
                        or subject_spec.id,
                        body_template=st.session_state.compose_body_id or body_spec.id,
                        account_id=account_id or "default",
                    )
                    st.success(
                        f"발송 완료 · 크리에이터 저장 "
                        f"(send_count={creator.send_count}, mail_index={mail.index})"
                    )
                    st.session_state.page = "creators"
                    st.rerun()
                elif result.status == "dry_run":
                    st.info(f"Dry-run 완료: {result.detail}")
                else:
                    st.warning(f"상태: {result.status} / {result.detail}")
            except Exception as exc:  # noqa: BLE001
                st.error(f"발송 실패: {exc}")


def page_creators() -> None:
    st.header("크리에이터 발송 현황")
    st.caption("발송된 크리에이터를 선택해 추가 메일을 작성·발송할 수 있습니다. (Flow 2)")

    store = CreatorStore(CREATORS_PATH, CREATOR_MAILS_PATH)
    creators = store.load_creators()
    if not creators:
        st.info("아직 저장된 크리에이터가 없습니다. 메일 발송 후 여기에 나타납니다.")
        return

    rows = [
        {
            "채널명": c.channel_title,
            "이메일": c.email,
            "발송수": c.send_count,
            "채널 URL": c.channel_url,
            "업데이트": c.updated_at,
            "channel_id": c.channel_id,
        }
        for c in creators
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)

    labels = [f"{c.channel_title} <{c.email}> (발송 {c.send_count})" for c in creators]
    picked = st.selectbox("크리에이터 선택", labels)
    creator = creators[labels.index(picked)]

    st.markdown(f"**채널:** [{creator.channel_title}]({creator.channel_url})")
    st.markdown(f"**이메일:** `{creator.email}` · 발송수 **{creator.send_count}**")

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

    if st.button("이 크리에이터에게 메일 작성", type="primary"):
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

    st.sidebar.title("Contact Creator")
    st.sidebar.caption("유튜버 검색 · 요약 · 메일 발송")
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

    if st.session_state.page == "search":
        page_search()
    elif st.session_state.page == "compose":
        page_compose()
    else:
        page_creators()


if __name__ == "__main__":
    main()
