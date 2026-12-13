"""Audio format and native transcript range validation."""
import json
from ownwords.services import problem

DEVICE_TRANSCRIPT_CONFIDENCE_THRESHOLD = 0.60
MAX_DEVICE_TRANSCRIPT_RANGES = 512
MAX_DEVICE_TRANSCRIPT_RANGES_JSON = 32_768


def parse_device_transcript_ranges(raw: str, transcript: str) -> list[dict[str, int]] | None:
    try:
        items = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(items, list) or len(items) > MAX_DEVICE_TRANSCRIPT_RANGES:
        return None

    # iOS and JavaScript index text in UTF-16 code units. Reject offsets inside a surrogate pair.
    boundaries = {0}
    offset = 0
    for char in transcript:
        offset += 2 if ord(char) > 0xFFFF else 1
        boundaries.add(offset)

    spans = []
    for item in items:
        if not isinstance(item, dict) or set(item) != {'start', 'length'}:
            return None
        start, length = item['start'], item['length']
        if type(start) is not int or type(length) is not int or length <= 0:
            return None
        end = start + length
        if start not in boundaries or end not in boundaries:
            return None
        spans.append((start, end))

    merged = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return [{'start': start, 'length': end - start} for start, end in merged]


def detect_audio(header: bytes):
    if header.startswith(b'\x1aE\xdf\xa3'): return 'audio/webm', '.webm'
    if header.startswith(b'RIFF') and header[8:12] == b'WAVE': return 'audio/wav', '.wav'
    if header[4:8] == b'ftyp': return 'audio/mp4', '.m4a'
    if header.startswith(b'OggS'): return 'audio/ogg', '.ogg'
    if header.startswith(b'fLaC'): return 'audio/flac', '.flac'
    if header.startswith(b'ID3') or (len(header) > 1 and header[0] == 255 and header[1] & 224 == 224): return 'audio/mpeg', '.mp3'
    problem(415, 'UNSUPPORTED_AUDIO', '不支持或无法识别的音频，请使用 WebM、MP4/M4A、WAV、OGG、FLAC 或 MP3')


