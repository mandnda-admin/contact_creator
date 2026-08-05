from __future__ import annotations

from dataclasses import dataclass

from google import genai
from google.genai import types


DEFAULT_SUMMARY_PROMPT = """당신은 유튜브 콘텐츠 분석가입니다.
아래 영상의 내용을 한국어로 요약해 주세요.

요약 형식:
1) 한 줄 요약
2) 핵심 포인트 3~5개 (불릿)
3) 영상에서 다루는 주제/제품/인물
4) 협업·마케팅 관점의 짧은 코멘트 (1~2문장)

사실만 쓰고, 영상에서 확인되지 않은 내용은 추측하지 마세요.
"""


@dataclass
class VideoSummaryRequest:
    video_url: str
    title: str = ""
    description: str = ""
    channel_title: str = ""
    prompt: str = DEFAULT_SUMMARY_PROMPT


@dataclass
class VideoSummaryResult:
    video_url: str
    model: str
    mode: str  # video | metadata
    summary: str


class GeminiSummarizer:
    def __init__(self, api_key: str, model: str = "gemini-flash-lite-latest") -> None:
        self.api_key = api_key
        self.model = model
        self._client = genai.Client(api_key=api_key)

    def summarize(
        self,
        request: VideoSummaryRequest,
        *,
        prefer_video: bool = True,
    ) -> VideoSummaryResult:
        """YouTube URL 기반 영상 요약을 생성한다.

        prefer_video=True 이면 Gemini의 YouTube URI 분석을 먼저 시도하고,
        실패 시 제목/설명 메타데이터 요약으로 폴백한다.
        """
        if prefer_video:
            try:
                return self._summarize_from_video(request)
            except Exception:
                return self._summarize_from_metadata(request)
        return self._summarize_from_metadata(request)

    def _summarize_from_video(self, request: VideoSummaryRequest) -> VideoSummaryResult:
        context = self._context_header(request)
        prompt = f"{request.prompt.strip()}\n\n{context}".strip()
        response = self._client.models.generate_content(
            model=self.model,
            contents=types.Content(
                parts=[
                    types.Part.from_uri(
                        file_uri=request.video_url,
                        mime_type="video/*",
                    ),
                    types.Part.from_text(text=prompt),
                ]
            ),
        )
        text = (response.text or "").strip()
        if not text:
            raise ValueError("Gemini가 빈 요약을 반환했습니다.")
        return VideoSummaryResult(
            video_url=request.video_url,
            model=self.model,
            mode="video",
            summary=text,
        )

    def _summarize_from_metadata(
        self, request: VideoSummaryRequest
    ) -> VideoSummaryResult:
        context = self._context_header(request)
        prompt = (
            f"{request.prompt.strip()}\n\n"
            f"{context}\n\n"
            "참고: 영상 원본에 직접 접근하지 못했으므로 "
            "제목과 설명(자세히 보기) 텍스트만으로 요약하세요. "
            "확인되지 않은 내용은 추측하지 마세요."
        ).strip()
        response = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
        )
        text = (response.text or "").strip()
        if not text:
            raise ValueError("Gemini가 빈 요약을 반환했습니다.")
        return VideoSummaryResult(
            video_url=request.video_url,
            model=self.model,
            mode="metadata",
            summary=text,
        )

    @staticmethod
    def _context_header(request: VideoSummaryRequest) -> str:
        lines = [f"영상 URL: {request.video_url}"]
        if request.channel_title:
            lines.append(f"채널: {request.channel_title}")
        if request.title:
            lines.append(f"제목: {request.title}")
        if request.description:
            lines.append(f"설명: {request.description[:2000]}")
        return "\n".join(lines)
