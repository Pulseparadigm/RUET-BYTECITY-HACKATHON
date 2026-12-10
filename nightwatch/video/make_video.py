"""Build a narrated slide video: slides (Pillow) + Windows text-to-speech + ffmpeg.

Run from the nightwatch folder:  .venv\\Scripts\\python video\\make_video.py
Output: video\\nightwatch_explainer.mp4  (intermediate files in video\\build\\)
"""
import pathlib
import subprocess
import textwrap
import time

from PIL import Image, ImageDraw, ImageFont

HERE = pathlib.Path(__file__).parent
BUILD = HERE / "build"
OUT = HERE / "nightwatch_explainer.mp4"
W, H = 1280, 720
BG, FG, ACC, DIM, CODE_BG = (30, 18, 52), (245, 240, 250), (255, 92, 170), (190, 175, 215), (18, 10, 32)
FONTS = pathlib.Path("C:/Windows/Fonts")


def font(name, size):
    try:
        return ImageFont.truetype(str(FONTS / name), size)
    except OSError:
        return ImageFont.load_default()


F_TITLE, F_BODY, F_SMALL, F_CODE = font("segoeuib.ttf", 46), font("segoeui.ttf", 30), font("segoeui.ttf", 22), font("consola.ttf", 22)

SLIDES = [
    dict(title="NIGHT WATCH", sub="A real-time fraud rule engine  ·  Byte City AI Hackathon, Mission 01",
         bullets=[], say=(
             "Hi. This is Night Watch, our solution for Mission one of the Byte City AI Hackathon. "
             "In the next few minutes I will explain what we built, how it works, and how we tested it.")),
    dict(title="The problem", bullets=[
        "Every banking event goes through one API: POST /decide",
        "Fraud rules arrive as spoken English and change mid-night",
        "Events arrive late, twice, out of order, or never",
        "Balances, holds and freezes must stay exactly right",
        "One correct answer per event, within 8 seconds"], say=(
        "Night Watch is the bank's real-time rule engine. Every event of the night passes through one endpoint. "
        "The risk desk writes its fraud rules in plain English, and replaces them in the middle of the night. "
        "The network is messy, so events arrive late, twice, out of order, or not at all. "
        "And money is real, so every balance, hold and freeze must stay correct.")),
    dict(title="Architecture", code=[
        "app/main.py        routes, JSON errors",
        "app/validation.py  request schema  ->  400 codes",
        "app/session.py     ordering, ledger, holds, pipeline",
        "app/compiler.py    English rule text  ->  JSON rule",
        "app/features.py    built-in facts + 50 history features",
        "app/engine.py      operators, priority, stop"], say=(
        "The service is written in Python with FastAPI. Each night is one in-memory session. "
        "Validation returns the exact error codes from the spec. The session module keeps events in order and runs the bank. "
        "The compiler turns English rules into JSON rules. The features module computes facts from the night's history, "
        "and the engine evaluates the rules.")),
    dict(title="Putting the night back in order", bullets=[
        "A cursor per night: an event runs only when its seq is next",
        "seq 4 before seq 3?  4 waits for 3",
        "3 never comes?  give up after gap_timeout_ms (1500 ms)",
        "Duplicate  ->  the same stored answer",
        "Different payload  ->  409 PAYLOAD_MISMATCH",
        "Late copy of a skipped event  ->  409 STALE_SEQ"], say=(
        "Every night has a cursor. An event is processed only when its sequence number is next. "
        "If event four arrives before event three, four waits. If three never comes, a timer gives up after the gap timeout "
        "and the night moves on. A duplicate gets exactly the answer it got the first time. "
        "A different payload with the same number is rejected, and a late copy of a skipped event gets stale seq.")),
    dict(title="The decision pipeline", bullets=[
        "1  Money in: credit, APPROVE",
        "2  Frozen account: DECLINE  ACCOUNT_FROZEN",
        "3  Not enough money: DECLINE  INSUFFICIENT_FUNDS",
        "4  Rule engine: evaluate the live rules",
        "5  Analyst capacity used up: HOLD becomes APPROVE",
        "6  Freeze action  ·  7  Apply money, store the answer"], say=(
        "Money events follow the bank's seven steps. Incoming money is credited. A frozen account is declined, then "
        "insufficient funds, then the live rules are evaluated. A hold reserves the money, unless the analysts' capacity "
        "for that hour is already used, and then it becomes an approve. Declines can freeze the account. "
        "Analyst verdicts later release or capture held money, and a fraud verdict marks the payee as a fraudster.")),
    dict(title="From spoken English to an exact rule", code=[
        '"...SIM was swapped 60 minutes ago or less, and it\'s a',
        ' transfer to a payee they have never paid before ..."',
        "",
        '{"all": [',
        '  {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},',
        '  {"fact": "counterparty.is_new",  "op": "eq",  "value": true},',
        '  {"any": [ ... ]} ]}',
        "then: DECLINE, ACCOUNT_TAKEOVER, freeze, stop"], say=(
        "The hardest part is the rules. The desk speaks each rule following fixed conventions. Our compiler first pulls out "
        "the outcome: the decision, the reason, the freeze and the stop. Then it parses the and, or and not structure, "
        "and maps every phrase to a keyword of the table, using the time window, the event types and the key to pick "
        "the exact feature. Anything the table does not define becomes a missing fact, exactly as the spec requires.")),
    dict(title="Testing", bullets=[
        "Night 0 replayed end to end, including the out-of-order wave",
        "Both wordings of the Night 0 rule compile to the PDF's JSON",
        "Gaps, duplicates, stale events, every error code",
        "Holds, capacity, verdicts, freezes, internal transfers",
        "Result:  8 passed"], say=(
        "We replay the practice night end to end, including the wave where event four arrives before event three, "
        "and every response matches. Both wordings of the practice rule compile to exactly the JSON in the document. "
        "We also test gaps, duplicates, every error code, holds, capacity, verdicts, freezes and internal transfers. "
        "All tests pass.")),
    dict(title="Honest limits and choices", bullets=[
        "Hidden nights use new wording: some phrases may be missed",
        "  (they degrade to a missing fact, never a crash)",
        "Several rules match: the most severe decision wins",
        "Reason codes: only from rules with the winning decision",
        "One worker on purpose: each night lives in memory"], say=(
        "Some honest notes. The hidden nights use wording we have not seen, so some phrases may be missed. When that "
        "happens the rule reads a missing fact instead of crashing. Where the spec was silent, we chose that the most "
        "severe decision wins when several rules match, and we documented that choice.")),
    dict(title="Thank you", sub="Night Watch: ordered, idempotent, ledger-correct, rule-driven", bullets=[], say=(
        "That is Night Watch: ordered, idempotent, correct with money, and driven by the desk's own rules. "
        "Thank you for watching.")),
]


def draw(slide, path):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 8], fill=ACC)
    if not slide.get("bullets") and not slide.get("code"):
        d.text((W // 2, H // 2 - 40), slide["title"], font=font("segoeuib.ttf", 80), fill=FG, anchor="mm")
        d.text((W // 2, H // 2 + 40), slide.get("sub", ""), font=F_BODY, fill=DIM, anchor="mm")
    else:
        d.text((70, 60), slide["title"], font=F_TITLE, fill=FG)
        d.rectangle([70, 125, 190, 130], fill=ACC)
        y = 170
        for b in slide.get("bullets", []):
            indent = b.startswith("  ")
            x = 110 if indent else 70
            if not indent:
                d.ellipse([x, y + 14, x + 10, y + 24], fill=ACC)
            for line in textwrap.wrap(b.strip(), 70):
                d.text((x + 28, y), line, font=F_BODY, fill=DIM if indent else FG)
                y += 42
            y += 14
        if slide.get("code"):
            d.rounded_rectangle([70, 160, W - 70, 160 + 40 * len(slide["code"]) + 40], 14, fill=CODE_BG)
            for i, line in enumerate(slide["code"]):
                d.text((100, 180 + 40 * i), line, font=F_CODE, fill=FG)
    d.text((70, H - 40), "Night Watch  ·  RUET CSE Fest 2K27", font=F_SMALL, fill=DIM)
    im.save(path)


VOICE = "bn-BD-NabanitaNeural"   # Microsoft neural voice (online, via edge-tts); None = offline Windows voice
EDGE_TTS = pathlib.Path(__file__).resolve().parents[1] / ".venv" / "Scripts" / "edge-tts.exe"


def speak(text, out):
    """Write narration audio to `out`. Tries the online neural voice, falls back to Windows SAPI."""
    if VOICE and EDGE_TTS.exists():
        for _ in range(3):
            r = subprocess.run([str(EDGE_TTS), "--voice", VOICE, "--text", text, "--write-media", out],
                               capture_output=True)
            if r.returncode == 0 and pathlib.Path(out).stat().st_size > 1000:
                return
            time.sleep(2)
        print("online voice failed, using the Windows voice for this slide")
    _speak_sapi(text, out)


def _speak_sapi(text, wav):
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "try { $s.SelectVoice('Microsoft Zira Desktop') } catch {};"
        "$s.Rate = 0;"
        f"$s.SetOutputToWaveFile('{wav}');"
        f"$s.Speak([IO.File]::ReadAllText('{wav}.txt'));"
        "$s.Dispose()")
    pathlib.Path(f"{wav}.txt").write_text(text, encoding="utf-8")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)


def main():
    BUILD.mkdir(exist_ok=True)
    parts = []
    for i, s in enumerate(SLIDES):
        png, wav, mp4 = BUILD / f"s{i:02d}.png", BUILD / f"s{i:02d}.audio", BUILD / f"s{i:02d}.mp4"
        draw(s, png)
        speak(s["say"], str(wav.resolve()))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(png), "-i", str(wav),
                        "-af", "apad=pad_dur=0.8", "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                        "-r", "30", "-c:a", "aac", "-b:a", "160k", "-shortest", str(mp4)], check=True)
        parts.append(mp4)
        print("slide", i, "done")
    lst = BUILD / "list.txt"
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in parts), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(OUT)], check=True)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
