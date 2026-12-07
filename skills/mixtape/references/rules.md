# Voice placement rules

These rules come from many listening sessions on real party mixes. Each one fixes something that sounded wrong.
Follow them by default. Break one only when the person asks for it, and say which rule you are breaking.

## The phrases

1. **Phrases that make sense and follow each other.** Tell a small story across the mix, one idea per track.
   A short phrase fits in one bar (about 1.9 s at 126 BPM). Past about 3.5 s it spills over the next musical event.
2. **Only the person's own words.** In an interview, keep the answers and skip the interviewer's questions.
3. **Different phrases in different mixes.** If you make several mixes from the same recording, give each mix its own
   slice of the recording and check by text at the end that no phrase is used twice. The same words cut twice under
   two numbers still count as a duplicate.
4. **Clean cuts.** End = end of the last word + 0.1 to 0.3 s. Clipped word endings are the most common mistake. Check
   every cut file by re-transcribing it (`transcribe.py --check`). A missing or different last word means you redo
   the cut with a wider window.

## Phrase over the music (`over`)

5. The voice is only heard if the music goes down under it: the music is ducked to 45 % with 0.15 s fades, the
   voice is raised (x1.4) and gets a light echo. Without this, people say "we can't hear what he says".
6. **Never over a sung part.** Use bars where nobody sings: intro, breaks, gaps between lines, outro. Find them on
   the vocals stem (`separate.py`), not by guessing. `check_levels.py` flags `SUNG` when a track has a `vocals` stem.

## Double call before a drop (`before_drop`)

7. The music stops on a whole beat, one beat before the phrase. Its last beat leaves in an echo: a dry cut sounds odd.
   The phrase is said in the gap. Then comes **a breath of about 1 s of silence** (2 beats), then the drop:
   "music, phrase, breath, boom".
8. A phrase that ends right on the drop gets its last word eaten. Keep `breath_beats: 2` unless the person asks
   for less on one drop. The same rule applies to any phrase said alone just before the music comes back (`break`).
9. Pick short, punchy phrases for drops, with one word that hits.

## Recall after the drop (`word`, `word2`)

10. The key word of the double-call phrase comes back 2 bars after the drop, with a lot of echo, on top of the drop.
11. When you can, recall in three steps: the whole phrase before the drop, the end of the phrase 2 bars after,
    then only the key word 2 bars later ("...to create real VALUE" → "real VALUE" → "VALUE").

## Chopped word (`chop`)

12. For a signature phrase, chop it on the beat ("Hap... Hap... Happy birthday"), on the drop or the finale.
    Use it once or twice per mix, not on every drop.

## Transitions between tracks

13. **Let the tracks play**: about 2 minutes each, with their drops. Not 45 seconds each.
14. **Loop transitions** (`loop_in`) for at least half of the transitions of a new mix. The transition lasts
    10 to 15 s (8 bars), no more. The incoming track rises little by little, continuously, looping 2 bars of a
    recognisable passage, stretched to the outgoing tempo without changing pitch. Its bass comes back halfway.
    The outgoing track fades out over the same 8 bars (`fade_out_bars: 8`, optionally `highpass: 200`). Then the loop
    stops and the new track plays on normally.
15. Rejected by listeners: a track that stops and then the next one starts; drum rolls; ping-pong between two
    tracks; a loop running 25-30 s with volume going up in steps and the tempo coming back in steps.
16. **Tempo gap above about 6 %**: do not layer the two tracks. Fade the outgoing one over 15 s (8 bars), then start
    the next one cleanly on its own beat.
17. **Never push the tempo of a sung track.** Even +2 % (132 → 135 BPM) on a sung track was judged awful: voices
    sound wrong. Keep a sung track at its own tempo, bring it in on 4 calm bars, no phrase in its build-up, and align
    the next track on it instead. Instrumental tracks tolerate a few percent.

## Editing one sung song with spoken phrases

When the person wants their friend's voice inside a single song with a singer:

18. **Keep the song whole and in order.** No short edit that alternates fragments. The result is longer than the
    original.
19. **Use the song's dead times first**: intro, pauses, breaks, ending (music ducked under the phrase).
20. **Not enough dead time? Create music**: an 8-bar interlude played on the instrumental stem (singer removed),
    inserted into the song, which then resumes exactly where it stopped. In the plan: a segment of the song track
    with `"file": "<instrumental stem>"` on its clip.
21. **An interlude goes after a "paragraph" of the singer**: end of a verse, a chorus, or at least a sung line,
    where they breathe. Cutting on the bar line is not enough: if the singer runs on or sings a pickup before the
    bar, you slice a word. Look on the vocals stem for the silence nearest to the end of a section, and put the
    interlude's entry **and** exit there. If there is no silence, move the interlude. The song must resume on the
    start of a sung line.
22. **In an interlude the voice talks almost non-stop** (`chain`, pauses ≤ 0.7 s). Never more than 1 s without the
    voice before the song resumes.
23. Before the last chorus: a strong phrase as a double call (cut, phrase, breath).
24. Lower the interlude instrumental if the music measured under the voice is above 0.08 (often x0.4 to x0.8).
    Aim for 0.04-0.07.

## Machine limits

- At most 2-3 voice separations at the same time, or the computer slows to a crawl.
- If you run several jobs in parallel, give each one its own work folder (no shared list file), and only stop your
  own processes.
