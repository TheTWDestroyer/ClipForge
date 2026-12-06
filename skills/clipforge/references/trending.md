# Trending lookup (optional)

Use when the user says "trending style", "what's popular", "make it like what's trending" or "optimize for YouTube".
It reads what is popular on YouTube Gaming right now and turns it into choices for the plan. Trends are a guide, not a
promise: say plainly that views aren't guaranteed.

## Run it

```
PY SCRIPTS/trending.py --query "<game>"      # top videos of the last 14 days for that game (~101 quota units)
PY SCRIPTS/trending.py                       # most popular gaming videos in the region (1 unit)
```

Flags: `--region US` (default: config `youtube.region`), `--max 50`, `--json` (the summary as JSON, easiest to read),
`--refresh` (skip the 6 h cache). No key yet: the script prints the setup steps; show them and carry on without trends.

## Turn the summary into choices

Put these in the plan summary (step 7) so the user can accept or change them:

- **Length and preset**: use `median_duration_s` / `duration_buckets`. Under 1 min -> `short-highlight`; 1-3 min ->
  `short-highlight` at its 60 s cap or `trailer`; 3-10 min -> `montage` or `showcase` at that length; over 10 min ->
  `showcase` / `tutorial`.
- **Short or long**: `short_share` above 0.5 -> a Short (`shorts` format); below -> a landscape `youtube` video.
- **Hook text style** (`title`): `caps_share` high -> one CAPS word; `has_number_share` high -> a number
  ("5 kills in 10 seconds"); `question_share` high -> a question. Skip a style under about 0.2.
- **Titles**: suggest 3 in the dominant patterns, near `median_length` characters, using `top_words` / `top_tags` only
  when they are true for this footage.

## Get the free key

1. Open https://console.cloud.google.com and create a new project.
2. Enable "YouTube Data API v3" (APIs & Services > Library).
3. Credentials > Create credentials > API key.
4. Set the `YOUTUBE_API_KEY` environment variable, or `youtube.api_key` in `config.json`.

Quota is 10,000 units/day, free. A plain chart lookup costs 1 unit; a `--query` lookup about 101 (so about 99 per day).
Results are cached for 6 hours in `~/.clipforge/trending`; `--refresh` bypasses that.
