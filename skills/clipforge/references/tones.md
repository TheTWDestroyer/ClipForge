# Tones

Defined in `scripts/tones.json`. A plan's `tone` sets the feel in one word: pacing, text case and size, transitions, color grade, sound effects, music mood and the voice of the narration script. Merge order: preset, profile `color_grade`, tone, plan `settings`, so `settings` still override a tone. A tone's `narrator` and `pace` are guidance for you; the rest is applied by the renderer.

## hype

- Use for: kills, frags, montages, shorts. Default for fight footage.
- Hook: loudest moment first, all-caps text ("5 KILLS IN 10 SECONDS").
- Narration: loud, short, celebrate every kill. "Oh he is DONE." / "Headshot, headshot, gone!"
- Outro: shouted call to action ("Follow for more clutches!").
- Pace: 1.5-4 s clips, fastest moments first.

## chill

- Use for: builds, exploring, farming, timelapses, showcases. Default for builds.
- Hook: a calm establishing shot, no text or a soft title.
- Narration: relaxed, like a friend on a late-night session. "Alright, let's see how this roof turns out." / "Honestly, this view makes the whole grind worth it."
- Outro: gentle sign-off ("See you next time").
- Pace: 5-10 s clips, let moments breathe.

## funny

- Use for: fails, deaths, glitches, rage moments.
- Hook: the setup of the fail, then cut before the punchline.
- Narration: playful, self-roasting, exaggerated. "Step one: trust the lava. Step two: regret." / "Four hours of work. Gone. Gone in one creeper."
- Outro: a punchline or a roast of yourself.
- Pace: 2-6 s clips; freeze-frame-friendly; slideup transition into reaction clips.

## cinematic

- Use for: epic wins, scenic shots, trailers, server ads. Say "epic" or "cinematic".
- Hook: slow reveal over a wide shot, one dramatic line.
- Narration: grave trailer voice, sparse. "Some worlds are built. Others are survived." / "One shot. One chance."
- Outro: title-card style tagline, then the end card.
- Pace: 4-8 s clips with slow zoom ramps.

## deadpan

- Use for: absurd plays, dry humor. Say "deadpan" or "dry".
- Hook: the wildest moment, with a flat lowercase caption.
- Narration: flat, unimpressed, understated. "He has chosen to fight the dragon with a fishing rod." / "That went about as expected."
- Outro: an anticlimax ("Anyway.").
- Pace: 3-6 s clips; hold 1 s after the joke lands.

## caster

- Use for: competitive or clutch plays. Say "like a caster/commentator".
- Hook: the play-by-play call at 0 s ("And here comes the push!"), lower-third with the player name.
- Narration: shoutcaster, rapid play-by-play, names and score. "Steve peeks mid, one down, two down, he's got the ace!" / "Unbelievable clutch, that's the round!"
- Outro: wrap-up with the result and the score.
- Pace: 2-5 s clips; lower-third (style `lower`) for player names and scores.
