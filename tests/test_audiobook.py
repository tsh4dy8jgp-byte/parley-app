import asyncio

from parley.audiobook import cli


def test_cli_warns_about_a_multilingual_voice(tmp_path, monkeypatch, capsys):
    async def build(text, voice, output, **kwargs):
        output.write_bytes(b"mp3")
        return output

    monkeypatch.setattr(cli, "build_audiobook", build)
    book = tmp_path / "book.txt"
    book.write_text("Hello.", encoding="utf-8")
    for voice, warned in [("en-US-AndrewMultilingualNeural", True), ("en-US-AvaNeural", False)]:
        args = cli.build_parser().parse_args(["-i", str(book), "--voice", voice, "-o", str(tmp_path / "b.mp3")])
        asyncio.run(cli.run(args))
        assert ("multilingual voice" in capsys.readouterr().err) == warned


def test_cli_warns_that_sound_lines_are_read_as_text(tmp_path, monkeypatch, capsys):
    async def build(text, voice, output, **kwargs):
        output.write_bytes(b"mp3")
        return output

    monkeypatch.setattr(cli, "build_audiobook", build)
    book = tmp_path / "book.txt"
    for text, warned in [("Hello.\n[sound Anthem1 fade_in=2]\nBye.", True), ("Hello [sound] there.", False)]:
        book.write_text(text, encoding="utf-8")
        args = cli.build_parser().parse_args(["-i", str(book), "--voice", "en-US-AvaNeural", "-o",
                                              str(tmp_path / "b.mp3")])
        asyncio.run(cli.run(args))
        assert ("[sound Name] lines" in capsys.readouterr().err) == warned


def test_a_cached_book_only_makes_the_missing_chunks(tmp_path, monkeypatch):
    from parley.audiobook import builder
    from parley.dialog_tts import tts

    calls = []

    class Edge:
        fmt = "mp3"
        policy = tts.FAST

        def __init__(self, policy):
            pass

        async def synth(self, text, spec):
            calls.append(text)
            return b"mp3:" + text.encode()

    monkeypatch.setattr(tts, "EdgeBackend", Edge)
    text = "First part of the book.\n\nSecond part of the book."
    for _ in range(2):
        asyncio.run(builder.build_audiobook(text, "en-US-AvaNeural", tmp_path / "b.mp3", max_chars=30,
                                            cache_dir=tmp_path / "cache"))
    assert len(calls) == 2                              # the second run came from the cache
    assert (tmp_path / "b.mp3").read_bytes() == b"mp3:First part of the book.mp3:Second part of the book."


def test_cli_passes_the_cache_folder(tmp_path, monkeypatch):
    seen = {}

    async def build(text, voice, output, **kwargs):
        seen.update(kwargs)
        output.write_bytes(b"mp3")
        return output

    monkeypatch.setattr(cli, "build_audiobook", build)
    book = tmp_path / "book.txt"
    book.write_text("Hello.", encoding="utf-8")
    base = ["-i", str(book), "--voice", "en-US-AvaNeural", "-o", str(tmp_path / "b.mp3")]
    asyncio.run(cli.run(cli.build_parser().parse_args(base)))
    assert seen["cache_dir"] is None
    asyncio.run(cli.run(cli.build_parser().parse_args(base + ["--cache-dir", str(tmp_path / "c")])))
    assert seen["cache_dir"] == tmp_path / "c"
