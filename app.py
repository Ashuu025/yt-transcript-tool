from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from youtube_transcript_api import YouTubeTranscriptApi
from deep_translator import GoogleTranslator
import re

app = FastAPI(title="YouTube Transcript & Translator API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class Req(BaseModel):
    url: str
    target_lang: str = "original"
    preserve_verbatim: bool = True


def extract_video_id(url: str) -> str:
    patterns = [
        r"(?:v=|\/)([0-9A-Za-z_-]{11}).*",
        r"youtu\.be\/([0-9A-Za-z_-]{11})",
        r"shorts\/([0-9A-Za-z_-]{11})",
    ]
    for p in patterns:
        m = re.search(p, url)
        if m:
            return m.group(1)
    if re.fullmatch(r"[0-9A-Za-z_-]{11}", url.strip()):
        return url.strip()
    return ""


@app.get("/")
def health():
    return {"status": "ok", "service": "YouTube Transcript & Translator"}


@app.post("/api/transcript")
def get_transcript(req: Req):
    vid = extract_video_id(req.url)
    if not vid:
        raise HTTPException(status_code=400, detail="Invalid YouTube URL")

    try:
        api = YouTubeTranscriptApi()
        transcript_list = api.list(vid)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Captions not available: {e}")

    available_langs = [t.language_code for t in transcript_list]
    chosen = None
    translated_via = "original"

    if req.target_lang == "original":
        chosen = next(iter(transcript_list))
    else:
        try:
            chosen = transcript_list.find_transcript([req.target_lang])
            translated_via = "native_caption"
        except Exception:
            base = next(iter(transcript_list))
            try:
                chosen = base.translate(req.target_lang)
                translated_via = "youtube_translate"
            except Exception:
                chosen = base
                translated_via = "fallback_translator"

    raw = chosen.fetch()
    segments = []
    for item in raw:
        text = item.text if hasattr(item, "text") else item["text"]
        start = item.start if hasattr(item, "start") else item["start"]
        dur = item.duration if hasattr(item, "duration") else item["duration"]
        if not req.preserve_verbatim:
            text = re.sub(r"\s+", " ", text).strip()
        segments.append(
            {"start": round(start, 2), "duration": round(dur, 2), "text": text}
        )

    if translated_via == "fallback_translator" and req.target_lang != "original":
        translator = GoogleTranslator(source="auto", target=req.target_lang)
        for seg in segments:
            try:
                seg["text"] = translator.translate(seg["text"])
            except Exception:
                pass

    return {
        "video_id": vid,
        "available_languages": available_langs,
        "output_language": (
            req.target_lang if req.target_lang != "original" else chosen.language_code
        ),
        "source_mode": translated_via,
        "segments": segments,
    }
