# Box to Box factory: rules for anyone (or any AI) who works on this code

1. **Nothing is published without the owner's button in Telegram.** `ok:` only unlocks the YouTube buttons. Never call `youtube_upload.py` yourself.
2. **Never press Execute or Test Workflow in n8n.** It moves the Telegram webhook to test mode and the bot goes silent. Change `n8n/*.js`, run `python3 n8n/build_workflow.py`, test, then update the live workflow. n8n's Import from File drops the workflow settings, so check them there: time zone Africa/Cairo (or nine o'clock comes at another hour), and successful runs not saved (the Mac asks for news all day).
3. **No secrets in this repository.** The Mac's key lives in `~/.config/box-to-box/` (mode 600). The bot token lives in n8n Credentials. The real workflow file (`*.real.json`) holds the owner's chat id and the secret address, so it is never committed.
4. **Keep it apart from the tech factory.** Own bot, own workflow, own config folder, own YouTube token, own background service (`com.boxtobox.factory`).
5. **Every number in a script is measured or reported.** Plays: only numbers from the measured facts of that goal. Matches: scorer, minute and score come from Wikipedia's API, everything else from match reports whose quotes our own program found on at least two websites. The card asks him to watch the goal first. Topics (a way of playing, a manager, a role): every fact comes from articles that were checked the same way, two pages for a Short and three for the long video, and the board shows an example, never "this happened in that match". Positions are approximate, and the video says so.
6. **Render only with the official chrome-headless-shell.** A desktop Chrome drops frames into the video.
7. **His recordings are private.** `jobs/` and `out/` never leave this Mac except to his own Telegram chat and, after his button, to his own channel.
8. **New code reaches the Mac only through his "ركّبه" button** (`tools/update.py`), and only if `tests/test_factory.py` passes there. Put one plain Arabic paragraph about the change on top of `NEWS.txt`, then an empty line; he reads it on the button. Files in `episodes/` arrive every day without a question, so they hold data only. Every push to `main` is a release: a button that he has not pressed yet becomes old.
9. **AI only through his own signed-in tools** (`tools/auto/brain.py`: codex, claude, agy), never a paid API key. With the web they may only search and read; without it they get no tools at all. What they return is data: `writer.py`, `rebuild.py` and `stage.py` check it, and a script that fails five times is dropped. Mistakes of form (half a mark, two moments the wrong way round, a camera that has to step back) are repaired by `stage.py` itself, from the third answer on also at the price of a mark. What is not true always goes back to the writer. For topics the fact checker is told that the board shows one example (`topic.OK`).
10. Messages to the owner are short, plain Egyptian Arabic, with one thing to do.
11. **Analysts give us ideas, never words or pictures.** `tools/auto/watch.py` reads only what they hand out themselves: YouTube's and websites' feeds, Bluesky's public interface, and X's paid interface with the owner's own key and a daily limit. No scraping, no transcripts, no use of his logged-in accounts. When he sends the link of a post himself, `watch.look()` reads its title or words from the official embed interfaces (YouTube, X, TikTok) or from the page of a website. We tell the same topic in our own words, our own order and our own drawing. A topic is a hint for the research; every fact still needs two pages (rule 5), and the description names who talks about it.
12. **Checks may never start the real writer.** `tests/test_factory.py` also runs on his Mac before every update, with internet and with his AI tools. Everything that would search, write or publish is pretend there. A check must pass on any day of the week and with any set of episodes, or the update is taken back.
13. **Two folders on his Mac.** `~/box-to-box` is the live factory: read it, never edit, commit or pull there (after an edit the button refuses, after a commit no update is offered any more). Work in a second copy, `~/box-to-box-dev`. There is one engine: never start `tools/worker.py`, `tools/pair.py` or `install.sh` in the second copy, because two engines would take each other's messages.
14. **Never open http://localhost:8799/ for a check.** That page switches on his camera. Ask `/status` with curl.
15. **Real photos, never match footage.** `tools/photos.py` alone decides who gets one, without the AI: players through the link in their club's squad list, managers from the club's article, the main picture of that article, only from Wikimedia Commons and only CC0, public domain, CC BY or CC BY-SA. The wrong man is worse than no photo: when anything is unclear, big words stand there. A missing photo never stops an episode. Photos stay in `jobs/`, and the text under the video names photographer, licence and link, and says "cropped".

## What the owner asked for

- English videos with his own face and his own voice. The factory writes, he reads, the factory does the rest.
- Something new every day, and one long video (more than six minutes) a week, recorded in small parts.
- The kind of things that football analysis pages post: a kind of attack, a way of playing, a manager's idea, what one player does. Also goals of big matches, but never only goals. England, Spain, Germany and Italy.
- No copying: we look at what really happened and tell it in our own way.
- One fixed signature music, quiet under his voice. No click sounds.
- Scripts in short rows that are easy to read, and the script read aloud first, so he hears the tone.
- Everything through Telegram. He should never need a developer for a normal day.

## Map

| Part | Where |
|---|---|
| What an episode is (script, positions, what to show) | `episodes/*.json` |
| Recording to finished video | `tools/make_episode.py` → `listen.py` (finds the lines), `face.py` (lips, face clip), `timeline.py` (fits his words to the music), `sound.py`, `direct.py` (tells the board what to draw), `render.mjs` |
| The drawing | `src/Board.tsx` |
| Real photos: the big one of the first two seconds, the small ones when he says a name, or big words | `tools/photos.py`, kept in `jobs/photos/`. Who is seen on the board gets the photo at his name sign (and a sign, a ring and light when the script has none), everybody else near the words; the writer stores who is meant in `cast` |
| The engine on the Mac, the recording page | `tools/worker.py`, `tools/page.py`, `tools/recorder.html` |
| What the bot says | `tools/bot.py` |
| The voice that shows him the tone of a script | `tools/voice.py` (own process, files in `jobs/voice/`); it goes to Telegram once per script and to the recording page |
| The messenger | `n8n/` |
| Linking YouTube, uploading after his button | `tools/youtube_auth.py`, `tools/youtube_upload.py` |
| Episodes that write themselves | `tools/auto/supply.py` (the strongest thing of today: a topic of the pages or a goal) → `wiki.py` (results), `sources.py` (opens the pages), `writer.py` (prompts and checks), `match.py` (a goal), `topic.py` (a topic, short and long) |
| What the pages talk about | `tools/auto/watch.py`, first list in `watch.json`, his own changes in `jobs/watch/mine.json`; the bot side is `tools/analysts.py` |
| The long video of the week | `tools/auto/topic.py` writes it (one topic in five parts), or `tools/auto/long.py` when no topic has enough facts (five goals and the idea that connects them); both make seven parts and keep notes in `jobs/made/week-notes/`. `tools/auto/wide.py` directs it, `tools/weekly.py` is the bot side (the first finished part goes to him at once as a sample), `tools/join.py` puts the parts together. Look at one with `tools/plays/preview.py <part.json> out.jpg` |
| Drawing a goal or a piece of play from a description | `tools/auto/rebuild.py`, with the usual places of real teams in `shape.json` |
| Camera, timing and labels for a script | `tools/auto/stage.py` |
| Plays from open data | `library/` (measured goals), `tools/plays/week1.py` and `week2.py` (written by hand), preview with `tools/plays/preview.py` |
| How is it doing right now | http://localhost:8799/status on the Mac, and http://localhost:8799/status/<episode id> for one episode with its build log (add `/look` for a sheet of pictures; the first call starts drawing it). http://localhost:8799/status/refused has the last answers of the AI that the checks did not take, with the reasons |

## Working on it

```
# once: the second copy (macOS)
git clone https://github.com/abdelati88/boxtobox.git ~/box-to-box-dev && cd ~/box-to-box-dev
uv venv -q --python 3.12 .venv && uv pip install -q --python .venv/bin/python -r requirements-mac.txt
npm ci --no-audit --no-fund --loglevel=error && npx remotion browser ensure
cp -Rc ~/box-to-box/models models             # needed only to build from a real recording; takes no extra space
printf '.claude/\n*handoff*\n' >> .git/info/exclude

# the checks
.venv/bin/python tests/test_factory.py        # the whole conversation, without Telegram, and the self-writing part with a pretend AI. About a minute
.venv/bin/python tests/test_render.py --all   # one picture of every episode

# how is the live factory? Reads only
curl -s http://localhost:8799/status | python3 -m json.tool
tail -50 ~/Library/Logs/box-to-box.log
```

A change goes: branch → checks → `NEWS.txt` → pull request → merge into `main` → he writes "تحديث" in the bot and presses "ركّبه" → the checks run once more on his Mac → the engine starts the new version. Look at `version` in `/status` afterwards.
Changes only in `episodes/`, `n8n/`, `tests/` or in `.md` and `.txt` files raise no button; they come with the next update. The live workflow in n8n is changed by hand (rule 2).
