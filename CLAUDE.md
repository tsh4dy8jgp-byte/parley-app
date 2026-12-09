# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**Parley** — *from one narrator to a full cast.*

Parley turns text into speech with [edge-tts](https://pypi.org/project/edge-tts/) (Microsoft Edge neural voices, free, needs network). The project (`pyproject.toml` name `parley`) is one package, `src/parley`, with two engines as subpackages:

- **`parley`** is the Parley desktop app (customtkinter). It detects whether the text is narration or dialogue and calls the matching engine.
- **`parley.audiobook`** turns plain text into a single-voice MP3. It needs only edge-tts, not ffmpeg. CLI: `audiobook`.
- **`parley.dialog_tts`** renders role-tagged dialogue scripts (`[Role] text`) into multi-voice MP3s with subtitles and shadowing/slow variants. It also plays audio files the user supplies (`[sound Name]`, from a `sounds/` folder). It needs pydub and ffmpeg. CLI: `dialog-tts`.

edge-tts is pinned to an upstream commit in `pyproject.toml` (now `cb000db`, 7.4.2 plus later fixes). After changing the pin, run `pip install --upgrade -e ".[dialog,gui,dev]"` and update the commit in the README.

Every text file is read through `parley.readtext` (UTF-8, UTF-16 with a BOM, Windows-1252, then Latin-1), and role and sound names are Unicode (`script.ROLE_PATTERN`). The engines never import the app. `parley/__init__.py` is only a docstring, so importing `parley.dialog_tts` or `parley.audiobook` does not load Tk, and both CLIs work without the `gui` extra. A test in `test_parley.py` checks this in a subprocess. Inside `parley`, modules import the engines relatively (`from .dialog_tts.script import ...`). Tests import them as `parley.dialog_tts.*`.

The desktop app was called TTS Studio before. The old name now appears only in the migration code (`settings.migrate_legacy` and its tests), which moves the old config and cache folders, and in a note in the README.

The German course "Deutsch im Ohr" (lesson files, the `.src` → tagged converter, the prosody study) lives outside this repo. Book `.txt` inputs in the repo root and all `.mp3`/`.wav` outputs are gitignored. Keep them out of the repo.

`prompts/spoken-piece-interview.md` is a copy-paste prompt for chat assistants that interviews the user and then writes a tagged script. It restates the tag syntax (including `[sound Name]` and `@sounds`) and lists known voices, so update it when either changes. `tests/test_prompts.py` parses its ```` ```text ```` example.

## Commands

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dialog,gui,dev]"            # ffmpeg must also be on PATH (brew install ffmpeg)

python -m pytest -q                           # all tests (no network; ffmpeg required)
python -m pytest tests/test_script.py -q      # one file
python -m pytest tests/test_stitch.py -k shadow -q   # one test by name

# Run without installing (root launchers add src/ to sys.path)
python dialog_tts.py render tests/fixtures/lektion_02.tagged.txt --dry-run   # parse only, prints segment table
python dialog_tts.py render dialogue.tagged.txt -o out --srt --shadow --slow
python dialog_tts.py render "lessons/*.tagged.txt" -o out --srt   # quote the glob; the tool expands it
python dialog_tts.py render piece.tagged.txt --sounds music/ --dry-run   # [sound Name] files (default: sounds/ next to it)
python dialog_tts.py voices dialogue.tagged.txt                   # check mapped voices exist (network)
python parley.py                                                  # Parley desktop app (installed: parley)
audiobook -i book.txt -l en -o book.mp3                           # after pip install -e .
python packaging/build.py                                         # app for this OS -> dist/ (needs ".[gui,build]")
```

There is no linter config. `--dry-run` is the fastest way to check a tagged file, because the parser reports every problem before any TTS call.

The root launcher `parley.py` has the same name as the package. From the repo root, `python -c "import parley"` picks up the launcher, not the package, unless `src/` comes first on `sys.path`. The launchers and `tests/conftest.py` put it first. For the same reason `python -m parley.dialog_tts.cli` fails from the repo root, which is why the `dialog_tts.py` launcher exists. Keep it.

## Architecture

### dialog_tts pipeline (`parley/dialog_tts/render.py` ties it together)

1. **Parse** (`script.py`). `parse_text` collects *all* problems and raises one `ScriptError` with line numbers. Every `Utterance` has both `text`, which goes in the subtitles, and `speak`, which goes to TTS after the `@lexicon` / `lexicon.txt` / inline `{shown|spoken}` respellings. Keep the two separate. Segments are `Utterance`, `Pause` and `Sound` (`[sound Name opts]`, with `@sounds` defaults merged in; the tag wins per option). `_body_lines` handles comments and `@` blocks for both `parse_text` and `parse_narration` (plain prose with sound/pause lines, cut by a `split` callable into `Narrator` utterances). The parser never touches the file system.
2. **Sounds** (`sounds.py`). `attach_sounds(script, folder)` finds each name's file (`Name.*` by stem, case-insensitive, or the `@sounds` file), reads lengths with mutagen (no ffmpeg), checks `start`/`end`/fades against them, and raises one `ScriptError` or fills `script.sound_files`. `find_sounds` is the non-raising lookup the app lists. The CLI and the app call it after parsing, so `--dry-run` and the live check report missing files. `load_sound` decodes with ffmpeg directly (cut, downmix, resample), trims edge silence, levels to the speech target plus `volume` (capped at a −1 dBFS peak) and fades.
3. **Synthesize** (`tts.py`). Every unique `(speak, VoiceSpec)` pair across all scripts is synthesized once by `synth_all`. `CachedBackend` wraps `EdgeBackend`. A `Policy` on the backend decides how hard to try: `FAST` (Safe Mode off, the old behaviour: N parallel, 4 quick tries, the first failure stops the run) or `SAFE` (`policy_for(safe_mode, concurrency)`; the default in the app and both CLIs). SAFE: at most 2 parallel, 0.5 s between starts, a shared pause after 429/503, a per-request deadline, a cut-off check (`shortest_plausible`: 25 letters/digits per second, CJK/Hangul count double, scaled by rate; mutagen reads the length; the same short length twice is accepted), and `_synth_in_rounds`: failed lines wait for up to two more rounds (60 s, 120 s), a voice failing 2 lines in a row is skipped for the rest of a round, 4 failed lines in a row of any voice end the round. `SpeechRejected` (401/403, bad parameters) and an offline first round stop at once. Giving up raises `SynthesisFailed`; `render_scripts` fills its `where` with line numbers, and its first line is what the app's status bar shows. Before a round's pause, the `wait_listener` ContextVar hears `(seconds, lines, round, rounds)`; `jobs.Runner` sets it for its task (a `"waiting"` event), the CLIs print it. The design and the edge-tts issues behind it: `docs/superpowers/specs/2026-11-20-safe-mode-design.md`. Fake backends without a `policy` get the FAST path. `Communicate` is created with `max_retries=0`, so edge-tts never retries behind the policy's back. Its exceptions are classified in `tts.py`: `ConnectionClosedBeforeAudio` / `IncompleteAudio` (`dropped_early`) are retried and trigger the shared throttle pause like 429/503 (`is_throttled`). A plain `NoAudioReceived`, or an early close with code 1007 (what the service sends for a voice it doesn't know), is a refusal (`is_refused`): twice for one line raises `NoSpeechForText`, a `SpeechRejected`, in both modes, because it repeats every time. `tts_errors.describe_tts_error` turns all three into one short clause. The cache file is `<cache_dir>/<sha256 of text+voice+rate+pitch+volume>.mp3` and is written atomically. The `--slow` variant is re-synthesized at rate −20%, not time-stretched.
4. **Stitch** (`stitch.py`). Clips are decoded to 24 kHz mono 16-bit (48 kHz stereo, `HIFI`, when the script has sounds; speech-only output never changes) and trimmed of edge-tts padding. `role_gains` gives each role one gain toward −16 LUFS. `loudness.py` measures with ffmpeg `ebur128`, on a mono downmix, so stereo music and mono speech compare like for like. `plan_timeline` is pure: it takes the durations of the clips (utterances and sounds, in order) and produces both the audio layout and the subtitle cues, so subtitles match the audio exactly. A sound gets a change gap on both sides and no shadow gap. `assemble` joins raw PCM (bytes per ms come from the clips' format; 44.1 kHz would not give whole bytes), and `finalize` applies one gain capped at a −1 dBFS peak.
5. **Output**: MP3 (64k, or `music_bitrate` 128k with sounds), plus optional WAV/SRT/LRC (a sound's cue is `♪ caption`) and a per-line clips folder (speech only). The output stem is cut at the first dot, so `lektion_02.tagged.txt` becomes `lektion_02`. MP3 tags come from `RenderOptions.tags` (`mp3tags.Tags`, written with mutagen; defaults: artist and album "Parley", genre "Speech", title = file name, and " (shadow)" / " (slow)" is added to a custom title). The `audiobook` engine and both CLIs use the same module and options. In the app, artist and album are on the Standard tab and the rest is the Advanced "File info" card.

`Backend` is a Protocol (`fmt` + `async synth`). Tests use `FakeBackend` in `tests/conftest.py`, which returns WAV sine tones of 40 ms per character with a different loudness per voice.

### Voice resolution and precedence

- There is no built-in cast. Every role must be mapped by the file's `@voices` block or by the caller's `base_voices`, and an unmapped role is a parse error. (The German course's cast now lives in its own converter, outside this repo. `tests/fixtures/lektion_02.tagged.txt` is a copy of lesson 2 with its full `@voices` block, which the UI tests open.)
- CLI order, lowest to highest: `--voices` yaml < the file's `@voices` block.
- GUI order, lowest to highest: `Catalog.auto_cast` for the chosen language < the file's `@voices` < the Advanced tab. The Advanced tab is applied through the `adjust_voice` hook of `parse_text` (`jobs.speaker_adjuster`).
- A `lexicon.txt` next to a tagged file applies automatically. A file's own `@lexicon` entries win over it.
- Sound files: `--sounds DIR` (CLI) or Advanced → Sounds (`settings.sounds_dir`) wins; otherwise `sounds/` next to the tagged / opened file. Pasted text without a file and no chosen folder reports a problem.

### Parley desktop app (`parley`)

- `jobs.py` holds all logic that does not need a display: text detection, validation, casting, and running the engines. Tests cover it without Tk. `detect()` reuses the private `_TAG_LINE` / `_ROLE_NAME` regexes from `dialog_tts.script`, so a change to the tag syntax also changes how the GUI detects dialogue. `[sound …]` lines and `@sounds` don't make a text a dialogue; they fill `Detection.sounds`. Narration with sounds goes through `narration_script` (`parse_narration` + the audiobook chunker + `narrator_spec`) and `render_scripts` with the extra outputs off, so it writes one MP3 like plain narration but needs ffmpeg. `validate` fills `Check.sounds` for the Advanced → Sounds card and turns missing files into line problems.
- Several opened files are a batch (`Settings.one_file_each`, on by default): `app.batch` holds `jobs.BatchItem`s, the editor only shows a read-only preview, and `jobs.validate_batch` / `run_batch` check and render each file on its own with the shared settings, except `out_name` and `title`, which become the file's name (`item_settings`). Progress is `BATCH_STEPS` per file. `textfiles.load_each` reads the files separately, `load` joins them, and folders stand for the files inside. A dropped `.jpg` / `.png` sets `Settings.cover` (`COVER_EXTENSIONS` in `mp3tags`).
- `Runner` runs one coroutine on its own thread with its own event loop and posts `Event`s to a queue. Only the Tk main thread touches widgets, by polling that queue (`app._poll`).
- `settings.Settings` is a single dataclass persisted as JSON. `safe_mode` (default True, also for settings files saved before it existed) is the switch at the top of Advanced → Performance. `_coerce` drops values with the wrong type or an unknown choice. `model.Model` mirrors it as Tk variables. Files go in `~/.config/parley/` (override with the `PARLEY_HOME` env var), and the line cache is in `~/.cache/parley/`. On startup, `app.main()` calls `settings.migrate_legacy()` (unless `PARLEY_HOME` is set). It moves the TTS Studio folders over and never overwrites existing Parley ones. The tests construct `ParleyApp` directly, so they never trigger it.
- `catalog.py` loads the voice list from a cached copy of the last online fetch, or from a built-in offline fallback.
- The window icon is `src/parley/parley.ico`, declared as package data in `pyproject.toml`. Windows loads the `.ico` directly. Elsewhere, `ico_pngs` extracts the PNG images inside it for `iconphoto`.
- UI tests (`test_parley_ui.py`) are skipped when customtkinter or a display is missing.

### audiobook

`chunker.split_text` splits text into chunks of about 3000 characters, on paragraph, then sentence, then word boundaries. `builder` sends the chunks through `dialog_tts.tts` (`EdgeBackend` + `synth_all`, so Safe Mode applies) and concatenates the MP3 bytes directly without re-encoding. With `cache_dir` (CLI `--cache-dir`) it wraps the backend in `CachedBackend`, so a failed book only remakes the missing chunks. The app's `jobs.run_narration` always passes its cached backend (`make_backend`). It imports `dialog_tts.tts` inside the function, because `dialog_tts.voices` imports `audiobook.voices` and a module-level import would be circular. `chunker.speakable` (a letter or digit) is shared: a dialogue line without one is a parse error, and a narration chunk without one (`* * *`) is skipped.

### Packaged app (`packaging/`)

`build.py` downloads portable ffmpeg + ffprobe into `build/ffmpeg/` and runs PyInstaller with `parley.spec`. It then runs the built app's self-test with a bare PATH and writes a `.dmg` (macOS) or `.zip` (Windows) to `dist/`. PyInstaller cannot cross-compile, so `.github/workflows/build.yml` builds Windows x64, Apple Silicon and Intel Mac.

- `parley_entry.py` calls `parley.frozen.prepare()` before anything imports pydub. It puts the bundled `ffmpeg/` folder first on PATH, because pydub resolves ffmpeg/ffprobe through PATH. On Windows it also swaps in a `subprocess.Popen` that adds `CREATE_NO_WINDOW`, because `pydub.utils` binds `Popen` at import and a windowed exe would flash a console for every ffmpeg call. Keep `frozen.py` free of pydub/Tk imports at module level (`test_frozen.py` checks this).
- `Parley --self-test REPORT [--online]` runs `frozen.CHECKS` and writes one line per check. The checks cover the bundled ffmpeg, an mp3 encode/decode/loudness round trip, edge-tts + certifi, and Tk + tkdnd. `--online` also synthesizes one line.
- The customtkinter and tkinterdnd2 data come from pyinstaller-hooks-contrib hooks. PIL is excluded. On Windows, ffmpeg is added as data, not binaries, so that PyInstaller's DLL analysis does not put a second copy of its DLLs at the top level.

## Constraints

These come from measurements made for the German course (its `README.md` and `PROSODY_REPORT.md`, outside this repo).

- **edge-tts accepts no custom SSML.** Each request takes one voice plus rate, pitch and volume. There is no in-sentence emphasis, `<break>` or phonemes. `[emph]`, `fast`, `soft` and `loud` were deliberately left out after measurement. Do not add them back.
- **`*Multilingual*` voices guess the language of each line**, so they can mispronounce in any language, short lines especially (German suffers most). `audiobook.voices.multilingual_warning` is the single warning text. It is raised for dialogue roles (`duplicate_voice_warnings`, in the CLI and the app), for the app's narrator (`jobs.validate`) and by the `audiobook` CLI. Use it for any new place that picks a voice.
- Only two de-AT voices exist (Jonas, Ingrid). The other roles reuse de-DE voices and are told apart by prosody shifts.
- On Python 3.13+, pydub needs `audioop-lts`, which the `dialog` and `gui` extras install.
