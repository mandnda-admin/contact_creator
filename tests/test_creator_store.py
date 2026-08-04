from pathlib import Path

from contact_creator.creator_store import CreatorStore
from contact_creator.models import ChannelCandidate


def test_record_sent_mail_creates_creator_and_increments(tmp_path: Path):
    store = CreatorStore(tmp_path / "creators.csv", tmp_path / "mails.csv")
    channel = ChannelCandidate(
        channel_id="c1",
        title="특촬특급",
        channel_url="https://www.youtube.com/@tokusatsutokkyu",
        emails=["biz@example.com"],
    )

    creator1, mail1 = store.record_sent_mail(
        channel,
        subject="첫 메일",
        body_vars={"contents_blank1": "영상A", "contents_blank2": "참여형"},
        subject_template="custom_suggest",
        body_template="first_contact",
        account_id="main",
        sent_at="2026-08-04T08:00:00+09:00",
    )
    assert creator1.send_count == 1
    assert mail1.index == 0
    assert mail1.body_vars["contents_blank1"] == "영상A"

    creator2, mail2 = store.record_sent_mail(
        channel,
        subject="두 번째 메일",
        body_vars={"contents_blank1": "영상B"},
        subject_template="benefit_add",
        body_template="re_contact",
        account_id="main",
        sent_at="2026-08-04T09:00:00+09:00",
    )
    assert creator2.send_count == 2
    assert mail2.index == 1

    creators = store.load_creators()
    assert len(creators) == 1
    assert creators[0].email == "biz@example.com"
    assert creators[0].send_count == 2
    assert creators[0].channel_title == "특촬특급"

    mails = store.load_mails(email="biz@example.com")
    assert [m.index for m in mails] == [0, 1]
    assert mails[0].subject == "첫 메일"
    assert mails[1].body_vars["contents_blank1"] == "영상B"
