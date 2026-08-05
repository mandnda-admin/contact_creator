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


def test_delete_creators_removes_creator_and_mails(tmp_path: Path):
    store = CreatorStore(tmp_path / "creators.csv", tmp_path / "mails.csv")
    a = ChannelCandidate(
        channel_id="a1",
        title="채널A",
        channel_url="https://youtube.com/@a",
        emails=["a@example.com"],
    )
    b = ChannelCandidate(
        channel_id="b1",
        title="채널B",
        channel_url="https://youtube.com/@b",
        emails=["b@example.com"],
    )
    store.record_sent_mail(a, subject="A1", body_vars={"x": "1"})
    store.record_sent_mail(b, subject="B1", body_vars={"x": "2"})
    store.record_sent_mail(a, subject="A2", body_vars={"x": "3"})

    removed = store.delete_creators(["a@example.com"])
    assert removed == 1
    creators = store.load_creators()
    assert len(creators) == 1
    assert creators[0].email == "b@example.com"
    assert store.load_mails(email="a@example.com") == []
    assert len(store.load_mails(email="b@example.com")) == 1


def test_opt_out_blocks_send_and_persists(tmp_path: Path):
    store = CreatorStore(tmp_path / "creators.csv", tmp_path / "mails.csv")
    channel = ChannelCandidate(
        channel_id="c1",
        title="특촬특급",
        channel_url="https://www.youtube.com/@tokusatsutokkyu",
        emails=["biz@example.com"],
    )
    store.record_sent_mail(channel, subject="첫 메일", body_vars={"x": "1"})
    assert store.is_opted_out("biz@example.com") is False

    updated = store.set_opt_out("biz@example.com", True)
    assert updated is not None
    assert updated.opt_out is True
    assert store.is_opted_out("biz@example.com") is True

    reloaded = store.load_creators()
    assert reloaded[0].opt_out is True

    try:
        store.record_sent_mail(channel, subject="차단되어야 함", body_vars={"x": "2"})
        assert False, "expected ValueError for opted-out creator"
    except ValueError as exc:
        assert "참여 거부" in str(exc)

    store.set_opt_out("biz@example.com", False)
    assert store.is_opted_out("biz@example.com") is False
    creator, mail = store.record_sent_mail(
        channel, subject="다시 발송", body_vars={"x": "3"}
    )
    assert creator.send_count == 2
    assert mail.subject == "다시 발송"


def test_concurrent_record_sent_mail_serializes(tmp_path: Path):
    import threading

    creators = tmp_path / "creators.csv"
    mails = tmp_path / "mails.csv"
    lock = tmp_path / "creators.lock"
    errors: list[BaseException] = []

    def worker(idx: int) -> None:
        try:
            store = CreatorStore(creators, mails, lock_path=lock)
            channel = ChannelCandidate(
                channel_id=f"c{idx}",
                title=f"채널{idx}",
                channel_url=f"https://youtube.com/@c{idx}",
                emails=[f"u{idx}@example.com"],
            )
            for n in range(5):
                store.record_sent_mail(
                    channel,
                    subject=f"mail-{idx}-{n}",
                    body_vars={"n": str(n)},
                )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    store = CreatorStore(creators, mails, lock_path=lock)
    loaded = store.load_creators()
    assert len(loaded) == 4
    assert all(c.send_count == 5 for c in loaded)
    assert len(store.load_mails()) == 20


def test_normalize_notion_id():
    from contact_creator.notion_sync import normalize_notion_id

    assert (
        normalize_notion_id("3b287a630d45808d8d87d452bd0fa6b9")
        == "3b287a63-0d45-808d-8d87-d452bd0fa6b9"
    )
