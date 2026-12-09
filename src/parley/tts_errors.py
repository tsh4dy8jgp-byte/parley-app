"""User-facing diagnostics shared by the speech engines."""

from __future__ import annotations

from typing import Optional


class TTSError(RuntimeError):
    """Speech retries exhausted; safe to display without an exception traceback."""


def describe_tts_error(error: Optional[Exception]) -> str:
    """Explain HTTP 403 without displaying the service's token-bearing URL."""
    from aiohttp import ClientResponseError

    if isinstance(error, ClientResponseError) and error.status == 403:
        import edge_tts

        return (
            f"Microsoft rejected the speech request (HTTP 403; edge-tts {edge_tts.__version__}). "
            "Check that your system date and time are correct and that your network or proxy "
            "allows the Microsoft speech service. If this persists, update Parley; "
            "desktop apps need a rebuilt bundle to receive edge-tts fixes."
        )
    if isinstance(error, ClientResponseError):     # str() would include the token-bearing URL
        return f"HTTP {error.status}: {error.message}"
    short = _describe_edge_error(error)
    return short if short is not None else str(error)


def _describe_edge_error(error: Optional[Exception]) -> Optional[str]:
    """One short clause for edge-tts' own exceptions; their str() is several sentences and a link."""
    from edge_tts.exceptions import ConnectionClosedBeforeAudio, IncompleteAudio, NoAudioReceived

    code = getattr(error, "close_code", None)
    closed = f" (close code {code})" if code is not None else ""
    if isinstance(error, ConnectionClosedBeforeAudio):
        return f"the service closed the connection before sending audio{closed}"
    if isinstance(error, IncompleteAudio):
        return f"the service closed the connection partway through the audio{closed}"
    if isinstance(error, NoAudioReceived):
        return "the service finished without sending audio"
    return None
