name: sniper
on:
  schedule:
    - cron: "*/5 13-21 * * 1-5"
  workflow_dispatch:
permissions:
  contents: write
concurrency:
  group: sniper
jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install yfinance pandas matplotlib requests tzdata
      - run: python bot.py
        env:
          TELEGRAM_TOKEN: ${{ secrets.TELEGRAM_TOKEN }}
          CHAT_ID: ${{ secrets.CHAT_ID }}
      - name: save state
        run: |
          git config user.name bot
          git config user.email bot@users.noreply.github.com
          for f in state_pro.json signals.csv; do [ -f $f ] && git add $f; done
          git diff --cached --quiet || (git commit -m state && git pull --rebase && git push)
